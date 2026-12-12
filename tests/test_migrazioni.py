"""Aggiornamento dell'archivio fra versioni del programma e copie di sicurezza (11/12/2026). Dati sintetici.

Si simula la versione SUCCESSIVA a quella corrente dello schema (V -> V+1) con un passo che aggiunge una chiave al JSON di ogni
pratica: e' il caso tipico di un cambiamento del formato dei dati. Fino alla 0.5.0 lo schema corrente era 1 e qui si simulava il
passo 1 -> 2; dal 12/12/2026 quel passo esiste davvero (fonte del dato, tests/test_migrazioni_schema2.py) e la simulazione parte
dalla versione corrente, qualunque sia."""
import json
import sqlite3

import pytest

from successioni import archivio as AR
from successioni import backup_archivio as BK
from successioni.servizio import Servizio


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


V = AR.SCHEMA_VERSIONE                 # versione corrente (vera) dello schema
PASSI_VERI = dict(AR.MIGRAZIONI)


def _passo_1_2(c):
    for pid, dati in c.execute("SELECT id, dati FROM pratiche").fetchall():
        d = json.loads(dati)
        d.setdefault("opzioni", {})["formato_prova"] = 2
        c.execute("UPDATE pratiche SET dati=? WHERE id=?", (json.dumps(d), pid))


def _versione_2(monkeypatch, passo=_passo_1_2):
    monkeypatch.setattr(AR, "SCHEMA_VERSIONE", V + 1)
    monkeypatch.setattr(BK, "SCHEMA_VERSIONE", V + 1)
    monkeypatch.setattr(AR, "MIGRAZIONI", {**PASSI_VERI, V: passo})


def _user_version(base):
    return AR.versione_db(base / "archivio.sqlite3")


def test_apertura_di_un_archivio_vecchio_lo_aggiorna_dopo_una_copia(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)
    sv2 = Servizio(AR.Archivio(base))
    assert _user_version(base) == V + 1
    assert sv2.leggi(pid)["dati"]["opzioni"]["formato_prova"] == 2
    copie = [b for b in BK.elenco(sv2.arch) if f"prima-migrazione-{V}-{V + 1}" in b["nome"]]
    assert len(copie) == 1
    assert AR.versione_db(BK.cartella_backup(sv2.arch) / copie[0]["nome"] / "archivio.sqlite3") == V
    AR.chiudi_connessioni(base)
    Servizio(AR.Archivio(base))             # riapertura: nessun altro aggiornamento ne' copia
    assert len([b for b in BK.elenco(sv2.arch) if "prima-migrazione" in b["nome"]]) == 1


def test_un_passo_che_fallisce_lascia_l_archivio_com_era(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    AR.chiudi_connessioni(base)

    def rotto(c):
        c.execute("UPDATE pratiche SET titolo='cambiato'")
        raise ValueError("passo sintetico guasto")
    _versione_2(monkeypatch, rotto)
    with pytest.raises(RuntimeError, match="archivio non modificato"):
        AR.Archivio(base)
    assert _user_version(base) == V
    c = sqlite3.connect(base / "archivio.sqlite3")
    assert c.execute("SELECT titolo FROM pratiche WHERE id=?", (pid,)).fetchone()[0] == "Successione prova"
    c.close()


def test_manca_il_passo(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    AR.Archivio(base)
    AR.chiudi_connessioni(base)
    monkeypatch.setattr(AR, "SCHEMA_VERSIONE", V + 1)
    monkeypatch.setattr(BK, "SCHEMA_VERSIONE", V + 1)
    monkeypatch.setattr(AR, "MIGRAZIONI", dict(PASSI_VERI))
    with pytest.raises(RuntimeError, match="manca il passo"):
        AR.Archivio(base)
    assert _user_version(base) == V


def test_ripristino_di_una_copia_di_una_versione_precedente(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    copia = BK.crea(sv.arch, "prova")
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)
    nuova = AR.Archivio(tmp_path / "nuova")
    esito = nuova.ripristina(copia["percorso"])
    assert esito["aggiornato_da_schema"] == V and _user_version(tmp_path / "nuova") == V + 1
    assert Servizio(nuova).leggi(pid)["dati"]["opzioni"]["formato_prova"] == 2


def test_copia_automatica_all_avvio_una_volta_al_giorno(tmp_path):
    arch = AR.Archivio(tmp_path / "dati")
    primo = BK.automatico_se_serve(arch, "avvio", eta_minima_s=20 * 3600)
    secondo = BK.automatico_se_serve(arch, "avvio", eta_minima_s=20 * 3600)
    assert primo["eseguito"] is True and secondo["eseguito"] is False and secondo["motivo"] == "backup automatico recente"


# ---------------------------------------------------------------- revisione indipendente 11/12/2026 (altra sessione)
def test_copia_fallita_perche_un_altro_processo_ha_gia_aggiornato(tmp_path, monkeypatch):
    """GUI e server MCP aprono insieme l'archivio subito dopo un aggiornamento del programma: il secondo trova la versione
    vecchia, ma mentre fa la copia il primo ha gia' aggiornato (la copia non e' piu' alla versione di partenza, oppure ha lo
    stesso nome). Non deve fallire: rilegge la versione e prosegue."""
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)

    def crea_mentre_l_altro_aggiorna(arch, *a, **k):
        con = sqlite3.connect(base / "archivio.sqlite3")          # l'altro processo: aggiorna e registra
        with con:
            _passo_1_2(con)
            con.execute(f"PRAGMA user_version={V + 1}")
        con.close()
        from successioni.errori import DatiNonValidi
        raise DatiNonValidi("backup gia' esistente con lo stesso nome: riprova fra un secondo")
    monkeypatch.setattr(BK, "crea", crea_mentre_l_altro_aggiorna)
    sv2 = Servizio(AR.Archivio(base))
    assert _user_version(base) == V + 1 and sv2.leggi(pid)["dati"]["opzioni"]["formato_prova"] == 2


def test_copie_prima_della_migrazione_con_nome_diverso_per_processo(tmp_path, monkeypatch):
    import os
    base = tmp_path / "dati"
    Servizio(AR.Archivio(base)).crea_pratica("Successione prova")
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)
    sv2 = Servizio(AR.Archivio(base))
    nomi = [b["nome"] for b in BK.elenco(sv2.arch) if "prima-migrazione" in b["nome"]]
    assert len(nomi) == 1 and nomi[0].endswith(f"-p{os.getpid()}")


def test_passo_con_executescript_segnalato_senza_nascondere_l_errore(tmp_path, monkeypatch):
    """executescript fa un COMMIT implicito: la transazione unica non c'e' piu'. L'errore deve dirlo (e indicare la copia),
    non diventare «cannot rollback - no transaction is active»."""
    base = tmp_path / "dati"
    Servizio(AR.Archivio(base)).crea_pratica("Successione prova")
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch, passo=lambda c: c.executescript("CREATE TABLE prova_passo(x);"))
    with pytest.raises(RuntimeError) as e:
        AR.Archivio(base)
    msg = str(e.value)
    assert "executescript" in msg and "copia di sicurezza" in msg and "cannot rollback" not in msg
