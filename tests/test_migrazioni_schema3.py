"""Aggiornamento dell'archivio allo schema 3 (registro dei riscontri documentali, quadratura). Dati sintetici.
Il DDL dello schema 2 e' congelato qui: e' quello della 0.6.0 (etichetta v0.6.0). L'archivio 0.5.0 (schema 1) arriva
dal test dello schema 2 e fa due passi in fila."""
import hashlib
import json
import sqlite3

import pytest

from successioni import archivio as AR
from successioni import backup_archivio as BK
from successioni.servizio import Servizio, nuovi_dati
from test_migrazioni_schema2 import DDL_V1, archivio_050

DDL_V2 = DDL_V1.replace("analisi TEXT, rapporto TEXT, ts TEXT NOT NULL);",
                        "analisi TEXT, rapporto TEXT, ts TEXT NOT NULL,\n"
                        "  uso TEXT NOT NULL DEFAULT 'eg' CHECK(uso IN ('eg','lavoro')));") + """
CREATE TABLE documenti_pagine(
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  testo TEXT NOT NULL, metodo TEXT NOT NULL CHECK(metodo IN ('testo','ocr','nessuno')), ts TEXT NOT NULL,
  PRIMARY KEY(allegato_id, pagina));
CREATE TABLE fonti(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id), percorso TEXT NOT NULL,
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  estratto TEXT NOT NULL, estratto_trovato INTEGER,
  autore TEXT NOT NULL, canale TEXT NOT NULL, creata TEXT NOT NULL,
  stato TEXT NOT NULL CHECK(stato IN ('proposta','confermata','rifiutata','superata')),
  valore TEXT, valore_impronta TEXT, confermata_da TEXT, confermata_il TEXT);
CREATE INDEX fonti_pratica ON fonti(pratica_id, percorso);
CREATE INDEX fonti_allegato ON fonti(allegato_id);
"""
T = "2026-12-12T10:00:00+00:00"
PID, AID, FID = "pr_seizero0001", "al_seizero0001", "fo_seizero0001"


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def archivio_060(base):
    """Archivio come lo lascia la 0.6.0: schema 2, una pratica, un documento di lavoro con il testo di una pagina, una fonte."""
    contenuto = b"%PDF-1.4 lettera sintetica della banca"
    h = hashlib.sha256(contenuto).hexdigest()
    (base / "allegati" / h[:2]).mkdir(parents=True)
    (base / "allegati" / h[:2] / h).write_bytes(contenuto)
    dati = nuovi_dati()
    dati["persone"].append({"id": "p_defunto01", "_origine": {"cognome": "inserito"}, "cognome": "PROVA", "ruolo": "defunto"})
    c = sqlite3.connect(base / "archivio.sqlite3")
    assert "uso TEXT" in DDL_V2
    for stmt in filter(None, (s.strip() for s in DDL_V2.split(";"))):
        c.execute(stmt)
    c.execute("INSERT INTO pratiche VALUES(?,?,?,?,?,?)", (PID, "Pratica 0.6.0", T, T, 1, json.dumps(dati)))
    c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)", (PID, 1, T, "utente", "gui", None, "pratica creata", json.dumps(dati)))
    c.execute("INSERT INTO allegati VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (AID, PID, "lettera.pdf", h, len(contenuto), f"allegati/{h[:2]}/{h}", "originale", None, None, None, None,
               json.dumps({"esito": "leggibile", "pagine": 1}), None, T, "lavoro"))
    c.execute("INSERT INTO documenti_pagine VALUES(?,?,?,?,?)", (AID, 1, "Saldo euro 100,00", "testo", T))
    c.execute("INSERT INTO fonti VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              (FID, PID, "persone[p_defunto01].cognome", AID, 1, "PROVA", 0, "utente", "gui", T, "confermata",
               json.dumps("PROVA"), "x", "utente", T))
    c.execute("PRAGMA user_version=2")
    c.commit()
    c.close()


def colonne(base, tabelle=("allegati", "documenti_pagine", "fonti", "riscontri")):
    c = sqlite3.connect(base / "archivio.sqlite3")
    try:
        return {t: [(r[1], r[2], r[3]) for r in c.execute(f"PRAGMA table_info({t})")] for t in tabelle}
    finally:
        c.close()


def test_lo_schema_corrente_e_il_3_con_i_passi_dall_1_e_dal_2():
    assert AR.SCHEMA_VERSIONE == 3
    assert {1, 2} <= set(AR.MIGRAZIONI)


def test_archivio_060_si_aggiorna_con_copia_e_dati_intatti(tmp_path):
    base = tmp_path / "dati"
    base.mkdir()
    archivio_060(base)
    sv = Servizio(AR.Archivio(base))
    assert AR.versione_db(base / "archivio.sqlite3") == 3
    p = sv.leggi(PID)
    assert p["titolo"] == "Pratica 0.6.0" and p["revisione"] == 1 and p["dati"]["persone"][0]["cognome"] == "PROVA"
    assert [d["id"] for d in sv.documenti_lavoro(PID)] == [AID]
    assert [f["id"] for f in sv.fonti_pratica(PID)["fonti"]] == [FID]
    with sv.arch.lettura() as c:
        assert c.execute("SELECT COUNT(*) FROM riscontri").fetchone()[0] == 0
        assert c.execute("SELECT testo FROM documenti_pagine").fetchone()[0] == "Saldo euro 100,00"
    copie = [b for b in BK.elenco(sv.arch) if "prima-migrazione-2-3" in b["nome"]]
    assert len(copie) == 1
    assert AR.versione_db(BK.cartella_backup(sv.arch) / copie[0]["nome"] / "archivio.sqlite3") == 2
    AR.chiudi_connessioni(base)
    Servizio(AR.Archivio(base))                             # riapertura: nessun altro aggiornamento ne' copia
    assert len([b for b in BK.elenco(sv.arch) if "prima-migrazione" in b["nome"]]) == 1


def test_archivio_050_arriva_allo_schema_3_in_due_passi(tmp_path):
    base = tmp_path / "dati"
    pid, aid = archivio_050(base)
    sv = Servizio(AR.Archivio(base))
    assert AR.versione_db(base / "archivio.sqlite3") == 3
    assert sv.leggi(pid)["titolo"] == "Pratica 0.5.0"
    assert sv.elenca_allegati(pid)[0]["uso"] == "eg"
    with sv.arch.lettura() as c:
        assert c.execute("SELECT COUNT(*) FROM fonti").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM riscontri").fetchone()[0] == 0
    copie = [b for b in BK.elenco(sv.arch) if "prima-migrazione-1-3" in b["nome"]]
    assert len(copie) == 1
    assert AR.versione_db(BK.cartella_backup(sv.arch) / copie[0]["nome"] / "archivio.sqlite3") == 1


def test_nuovo_aggiornato_dalla_060_e_dalla_050_hanno_le_stesse_colonne(tmp_path):
    v2, v1, nuovo = tmp_path / "v2", tmp_path / "v1", tmp_path / "nuovo"
    v2.mkdir()
    archivio_060(v2)
    archivio_050(v1)
    for b in (v2, v1, nuovo):
        AR.Archivio(b)
    assert colonne(nuovo)["riscontri"]                      # la tabella esiste e ha colonne
    assert colonne(v2) == colonne(nuovo) == colonne(v1)


def test_passo_che_fallisce_lascia_l_archivio_com_era(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    base.mkdir()
    archivio_060(base)

    def rotto(c):
        c.execute("CREATE TABLE riscontri(id TEXT PRIMARY KEY)")
        raise ValueError("passo interrotto (prova)")
    monkeypatch.setitem(AR.MIGRAZIONI, 2, rotto)
    with pytest.raises(RuntimeError, match="archivio non modificato"):
        AR.Archivio(base)
    AR.chiudi_connessioni(base)
    assert AR.versione_db(base / "archivio.sqlite3") == 2
    c = sqlite3.connect(base / "archivio.sqlite3")
    try:
        assert not c.execute("SELECT name FROM sqlite_master WHERE name='riscontri'").fetchone()
        assert c.execute("SELECT COUNT(*) FROM fonti").fetchone()[0] == 1
    finally:
        c.close()


def test_dopo_l_aggiornamento_copia_e_verifica_funzionano(tmp_path):
    base = tmp_path / "dati"
    base.mkdir()
    archivio_060(base)
    sv = Servizio(AR.Archivio(base))
    assert sv.aggiorna(PID, 1, [{"op": "upsert", "coll": "persone", "id": "p_defunto01", "campi": {"nome": "MARIO"}}])["revisione"] == 2
    assert sv.backup_archivio("prova")["verificato"] is True
