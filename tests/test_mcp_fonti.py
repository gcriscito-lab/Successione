"""Strumenti MCP della fonte del dato: lettura sempre possibile, scrittura rifiutata in sola lettura, Claude propone soltanto."""
import shutil

import pytest

from aiuti_fonti import SALDO, documento, pdf_testo, pratica
from successioni import impostazioni
from successioni.mcp_server import STRUMENTI_LETTURA, STRUMENTI_SCRITTURA
from telematico_casi import caso_completo
from test_mcp_sola_lettura import chiama, dati, imposta


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.delenv("SUCCESSIONI_MCP_SOLA_LETTURA", raising=False)
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


@pytest.fixture
def caso(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    return s, pid, documento(s, pid, tmp_path)


def errore(sv, nome, args):
    try:
        r = chiama(sv, nome, args)
    except Exception as e:      # il client puo' sollevare invece di restituire isError
        return str(e)
    assert r.is_error, r
    return r.content[0].text


def test_classificazione():
    assert {"documenti_lavoro", "testo_pagina", "fonti_pratica"} <= STRUMENTI_LETTURA
    assert "proponi_fonti" in STRUMENTI_SCRITTURA
    assert not {"conferma_fonti", "rifiuta_fonti", "conferma_fonti_quadro"} & (STRUMENTI_LETTURA | STRUMENTI_SCRITTURA)


def test_in_sola_lettura_si_legge_e_non_si_scrive(caso):
    s, pid, aid = caso
    imposta(True)
    doc = dati(chiama(s, "documenti_lavoro", {"pratica_id": pid}))
    assert doc[0]["id"] == aid and doc[0]["testo"]["stato"] == "disponibile"
    assert dati(chiama(s, "testo_pagina", {"allegato_id": aid, "pagina": 2}))["testo"] == SALDO
    f = dati(chiama(s, "fonti_pratica", {"pratica_id": pid}))
    assert f["fonti"] == [] and f["riepilogo"]["senza_fonte"] > 0
    voce = {"percorso": "beni[b_conto001].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}
    assert "SOLA_LETTURA" in errore(s, "proponi_fonti", {"pratica_id": pid, "fonti": [voce], "chiave_richiesta": "f-1"})
    assert "SOLA_LETTURA" in errore(s, "aggiorna_pratica", {
        "pratica_id": pid, "revisione_attesa": 1, "chiave_richiesta": "f-2",
        "operazioni": [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "1.00"}, "fonti": {"valore": voce}}]})
    assert "SOLA_LETTURA" in errore(s, "acquisisci_allegato", {"pratica_id": pid, "nome_file": "x.pdf", "uso": "lavoro"})
    assert s.fonti_pratica(pid)["fonti"] == [] and s.leggi(pid)["revisione"] == 1


def test_con_la_scrittura_accesa_claude_propone_e_non_conferma(caso, tmp_path):
    s, pid, aid = caso
    imposta(False)
    voce = {"percorso": "beni[b_conto001].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}
    r = dati(chiama(s, "proponi_fonti", {"pratica_id": pid, "fonti": [voce], "chiave_richiesta": "f-1"}))
    assert r["fonti"][0]["stato"] == "proposta" and r["revisione"] == 1
    r = dati(chiama(s, "aggiorna_pratica", {
        "pratica_id": pid, "revisione_attesa": 1, "chiave_richiesta": "f-2",
        "operazioni": [{"op": "upsert", "coll": "beni", "id": "b_terr0001", "campi": {"valore": "1234.00"},
                        "fonti": {"valore": {"allegato_id": aid, "pagina": 1, "estratto": ""}}}]}))
    assert r["revisione"] == 2 and r["fonti"][0]["stato"] == "proposta"
    r = dati(chiama(s, "aggiorna_pratica", {
        "pratica_id": pid, "revisione_attesa": 2, "chiave_richiesta": "f-3",
        "operazioni": [{"op": "upsert", "coll": "beni", "id": "b_terr0001", "campi": {"valore": "1235.00"}}]}))
    assert r["revisione"] == 3 and "fonti" not in r           # senza fonte la modifica resta valida
    f = dati(chiama(s, "fonti_pratica", {"pratica_id": pid, "stato": "proposta"}))
    assert {v["autore"] for v in f["fonti"]} == {"assistente"} and len(f["fonti"]) == 2
    assert all(v["confermata_da"] is None for v in f["fonti"])
    pdf_testo(tmp_path / "estratto.pdf", ["Estratto sintetico"])
    shutil.copy(tmp_path / "estratto.pdf", s.cartella_ingresso / "estratto.pdf")
    a = dati(chiama(s, "acquisisci_allegato", {"pratica_id": pid, "nome_file": "estratto.pdf", "uso": "lavoro"}))
    assert a["uso"] == "lavoro" and len(dati(chiama(s, "documenti_lavoro", {"pratica_id": pid}))) == 2


def test_lettura_del_testo_disattivabile(caso):
    s, pid, aid = caso
    impostazioni.salva({}, preferenze_nuove={"mcp_testo_documenti": False})
    assert "disattivata" in errore(s, "testo_pagina", {"allegato_id": aid, "pagina": 1})
    assert dati(chiama(s, "documenti_lavoro", {"pratica_id": pid}))[0]["id"] == aid
    assert s.testo_pagina(aid, 2)["testo"] == SALDO           # l'interfaccia legge comunque
