"""Aggiornamento dell'archivio fra versioni del programma e copie di sicurezza (11/12/2026). Dati sintetici.

Si simula una versione 2 dello schema con un passo che aggiunge una chiave al JSON di ogni pratica: e' il caso tipico di un
cambiamento del formato dei dati."""
import json
import sqlite3

import pytest

from successioni import archivio as AR
from successioni import backup_archivio as BK
from successioni.servizio import Servizio


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def _passo_1_2(c):
    for pid, dati in c.execute("SELECT id, dati FROM pratiche").fetchall():
        d = json.loads(dati)
        d.setdefault("opzioni", {})["formato_prova"] = 2
        c.execute("UPDATE pratiche SET dati=? WHERE id=?", (json.dumps(d), pid))


def _versione_2(monkeypatch, passo=_passo_1_2):
    monkeypatch.setattr(AR, "SCHEMA_VERSIONE", 2)
    monkeypatch.setattr(BK, "SCHEMA_VERSIONE", 2)
    monkeypatch.setattr(AR, "MIGRAZIONI", {1: passo})


def _user_version(base):
    return AR.versione_db(base / "archivio.sqlite3")


def test_apertura_di_un_archivio_vecchio_lo_aggiorna_dopo_una_copia(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)
    sv2 = Servizio(AR.Archivio(base))
    assert _user_version(base) == 2
    assert sv2.leggi(pid)["dati"]["opzioni"]["formato_prova"] == 2
    copie = [b for b in BK.elenco(sv2.arch) if "prima-migrazione-1-2" in b["nome"]]
    assert len(copie) == 1
    assert AR.versione_db(BK.cartella_backup(sv2.arch) / copie[0]["nome"] / "archivio.sqlite3") == 1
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
    assert _user_version(base) == 1
    c = sqlite3.connect(base / "archivio.sqlite3")
    assert c.execute("SELECT titolo FROM pratiche WHERE id=?", (pid,)).fetchone()[0] == "Successione prova"
    c.close()


def test_manca_il_passo(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    AR.Archivio(base)
    AR.chiudi_connessioni(base)
    monkeypatch.setattr(AR, "SCHEMA_VERSIONE", 2)
    monkeypatch.setattr(BK, "SCHEMA_VERSIONE", 2)
    monkeypatch.setattr(AR, "MIGRAZIONI", {})
    with pytest.raises(RuntimeError, match="manca il passo"):
        AR.Archivio(base)
    assert _user_version(base) == 1


def test_ripristino_di_una_copia_di_una_versione_precedente(tmp_path, monkeypatch):
    base = tmp_path / "dati"
    sv = Servizio(AR.Archivio(base))
    pid = sv.crea_pratica("Successione prova")["pratica_id"]
    copia = BK.crea(sv.arch, "prova")
    AR.chiudi_connessioni(base)
    _versione_2(monkeypatch)
    nuova = AR.Archivio(tmp_path / "nuova")
    esito = nuova.ripristina(copia["percorso"])
    assert esito["aggiornato_da_schema"] == 1 and _user_version(tmp_path / "nuova") == 2
    assert Servizio(nuova).leggi(pid)["dati"]["opzioni"]["formato_prova"] == 2


def test_copia_automatica_all_avvio_una_volta_al_giorno(tmp_path):
    arch = AR.Archivio(tmp_path / "dati")
    primo = BK.automatico_se_serve(arch, "avvio", eta_minima_s=20 * 3600)
    secondo = BK.automatico_se_serve(arch, "avvio", eta_minima_s=20 * 3600)
    assert primo["eseguito"] is True and secondo["eseguito"] is False and secondo["motivo"] == "backup automatico recente"
