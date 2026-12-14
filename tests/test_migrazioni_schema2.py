"""Aggiornamento di un archivio della versione 0.5.0 (schema 1) allo schema 2: documenti di lavoro, testo delle pagine e
registro delle fonti. Dati sintetici. Il DDL dello schema 1 e' congelato qui: e' quello della 0.5.0 (etichetta v0.5.0)."""
import hashlib
import json
import sqlite3

import pytest

from successioni import archivio as AR
from successioni import backup_archivio as BK
from successioni.servizio import Servizio, nuovi_dati

DDL_V1 = """
CREATE TABLE pratiche(
  id TEXT PRIMARY KEY, titolo TEXT NOT NULL, creata TEXT NOT NULL, aggiornata TEXT NOT NULL,
  revisione INTEGER NOT NULL, dati TEXT NOT NULL);
CREATE TABLE revisioni(
  pratica_id TEXT NOT NULL REFERENCES pratiche(id), n INTEGER NOT NULL, ts TEXT NOT NULL,
  autore TEXT NOT NULL, canale TEXT NOT NULL, chiave TEXT, sommario TEXT NOT NULL, dati TEXT NOT NULL,
  PRIMARY KEY(pratica_id, n));
CREATE TABLE richieste(
  chiave TEXT PRIMARY KEY, pratica_id TEXT, operazione TEXT NOT NULL, impronta TEXT NOT NULL,
  risposta TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE allegati(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id), nome TEXT NOT NULL,
  sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, percorso TEXT NOT NULL,
  ruolo TEXT NOT NULL CHECK(ruolo IN ('originale','derivato')), origine_id TEXT,
  tipo_eg TEXT, finalita TEXT, persona_id TEXT, analisi TEXT, rapporto TEXT, ts TEXT NOT NULL);
CREATE TABLE job(
  id TEXT PRIMARY KEY, tipo TEXT NOT NULL, pratica_id TEXT, stato TEXT NOT NULL,
  input TEXT, risultato TEXT, errore TEXT, creato TEXT NOT NULL, aggiornato TEXT NOT NULL);
"""
T = "2026-12-11T10:00:00+00:00"


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def archivio_050(base):
    """Archivio come lo lascia la 0.5.0: schema 1, una pratica con un allegato nel deposito."""
    contenuto = b"%PDF-1.4 documento sintetico"
    h = hashlib.sha256(contenuto).hexdigest()
    (base / "allegati" / h[:2]).mkdir(parents=True)
    (base / "allegati" / h[:2] / h).write_bytes(contenuto)
    dati = nuovi_dati()
    dati["persone"].append({"id": "p_defunto01", "_origine": {"cognome": "inserito"}, "cognome": "PROVA", "ruolo": "defunto"})
    c = sqlite3.connect(base / "archivio.sqlite3")
    for stmt in filter(None, (s.strip() for s in DDL_V1.split(";"))):
        c.execute(stmt)
    c.execute("INSERT INTO pratiche VALUES(?,?,?,?,?,?)", ("pr_vecchia00001", "Pratica 0.5.0", T, T, 1, json.dumps(dati)))
    c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)",
              ("pr_vecchia00001", 1, T, "utente", "gui", None, "pratica creata", json.dumps(dati)))
    c.execute("INSERT INTO allegati VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
              ("al_vecchio00001", "pr_vecchia00001", "certificato.pdf", h, len(contenuto), f"allegati/{h[:2]}/{h}",
               "originale", None, "CertificatoMorte", None, None, json.dumps({"esito": "leggibile", "pagine": 1}), None, T))
    c.execute("PRAGMA user_version=1")
    c.commit()
    c.close()
    return "pr_vecchia00001", "al_vecchio00001"


def test_lo_schema_corrente_ha_il_passo_dal_1():
    assert AR.SCHEMA_VERSIONE >= 2          # dallo schema 3 (riscontri) l'archivio 0.5.0 fa due passi: test_migrazioni_schema3
    assert 1 in AR.MIGRAZIONI


def test_archivio_050_si_aggiorna_con_copia_e_dati_intatti(tmp_path):
    base = tmp_path / "dati"
    pid, aid = archivio_050(base)
    sv = Servizio(AR.Archivio(base))
    assert AR.versione_db(base / "archivio.sqlite3") == AR.SCHEMA_VERSIONE
    p = sv.leggi(pid)
    assert p["titolo"] == "Pratica 0.5.0" and p["revisione"] == 1
    assert p["dati"]["persone"][0]["cognome"] == "PROVA"
    allegati = sv.elenca_allegati(pid)
    assert [a["id"] for a in allegati] == [aid]
    assert allegati[0]["uso"] == "eg"                       # gli allegati esistenti restano documenti del quadro EG
    with sv.arch.lettura() as c:
        assert c.execute("SELECT COUNT(*) FROM fonti").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM documenti_pagine").fetchone()[0] == 0
    copie = [b for b in BK.elenco(sv.arch) if f"prima-migrazione-1-{AR.SCHEMA_VERSIONE}" in b["nome"]]
    assert len(copie) == 1
    assert AR.versione_db(BK.cartella_backup(sv.arch) / copie[0]["nome"] / "archivio.sqlite3") == 1
    AR.chiudi_connessioni(base)
    Servizio(AR.Archivio(base))                             # riapertura: nessun altro aggiornamento ne' copia
    assert len([b for b in BK.elenco(sv.arch) if "prima-migrazione" in b["nome"]]) == 1


def test_archivio_nuovo_e_archivio_aggiornato_hanno_le_stesse_colonne(tmp_path):
    vecchio, nuovo = tmp_path / "vecchio", tmp_path / "nuovo"
    archivio_050(vecchio)
    AR.Archivio(vecchio)
    AR.Archivio(nuovo)

    def colonne(base):
        c = sqlite3.connect(base / "archivio.sqlite3")
        try:
            return {t: [(r[1], r[2], r[3]) for r in c.execute(f"PRAGMA table_info({t})")]
                    for t in ("allegati", "documenti_pagine", "fonti")}
        finally:
            c.close()
    assert colonne(vecchio) == colonne(nuovo)


def test_dopo_l_aggiornamento_si_lavora_normalmente(tmp_path):
    base = tmp_path / "dati"
    pid, _ = archivio_050(base)
    sv = Servizio(AR.Archivio(base))
    r = sv.aggiorna(pid, 1, [{"op": "upsert", "coll": "persone", "id": "p_defunto01", "campi": {"nome": "MARIO"}}])
    assert r["revisione"] == 2
    f = tmp_path / "lettera.pdf"
    f.write_bytes(b"%PDF-1.4 lettera della banca")
    a = sv.acquisisci_file(pid, f, uso="lavoro")
    assert [d["id"] for d in sv.documenti_lavoro(pid)] == [a["allegato_id"]]
    assert sv.backup_archivio("prova")["verificato"] is True


def test_ripristino_di_una_copia_050_la_aggiorna(tmp_path):
    sorg = tmp_path / "copia050"
    pid, _ = archivio_050(sorg)
    dest = AR.Archivio(tmp_path / "nuova")
    esito = dest.ripristina(sorg)
    assert esito.get("aggiornato_da_schema") == 1
    assert AR.versione_db(tmp_path / "nuova" / "archivio.sqlite3") == AR.SCHEMA_VERSIONE
    assert Servizio(AR.Archivio(tmp_path / "nuova")).leggi(pid)["titolo"] == "Pratica 0.5.0"
