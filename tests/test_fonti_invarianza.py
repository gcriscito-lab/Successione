"""Le fonti dei dati, i documenti di lavoro e il testo delle pagine NON fanno parte della dichiarazione: stesso file XML byte
per byte, stessa impronta dichiarativa e stessa revisione, con e senza. Casi sintetici."""
import pytest

from aiuti_fonti import SALDO, documento, pratica
from successioni import impostazioni
from telematico_casi import CF_ANNA, caso_completo, caso_testamento, caso_titoli
from test_correzioni_codex import pratica_con_allegati


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def xml_di(s, pid, scopo):
    r = s.esporta(pid, cf_fornitore=CF_ANNA, scopo=scopo)
    assert r["generato"], r
    return (s.arch.base / r["percorso"]).read_bytes(), r


def lavora_con_le_fonti(s, pid, tmp_path):
    """Documento di lavoro, testo delle pagine, fonti proposte da Claude e dall'interfaccia, conferma, rifiuto."""
    d = s.leggi(pid)["dati"]
    aid = documento(s, pid, tmp_path)
    assert s.testo_pagina(aid, 2)["testo"] == SALDO
    bene, persona = d["beni"][0]["id"], d["persone"][0]["id"]
    r = s.proponi_fonti(pid, [{"percorso": f"beni[{bene}].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO},
                              {"percorso": f"persone[{persona}]", "allegato_id": aid, "pagina": 1, "estratto": ""}],
                        autore="assistente", canale="mcp", chiave="inv-1")
    s.conferma_fonti(pid, [r["fonti"][0]["fonte_id"]])
    s.rifiuta_fonti(pid, [r["fonti"][1]["fonte_id"]])
    s.proponi_fonti(pid, [{"percorso": f"persone[{persona}].cognome", "allegato_id": aid, "pagina": 1, "estratto": "x"}])
    s.prospetto_fonti(pid)
    f = s.fonti_pratica(pid)
    assert f["riepilogo"]["confermata"] >= 2
    return aid


@pytest.mark.parametrize("caso", [caso_completo, caso_titoli, caso_testamento])
def test_stesso_xml_stessa_impronta_stessa_revisione(tmp_path, caso):
    s, pid = pratica(tmp_path, caso)
    prima = s.leggi(pid)
    xml_prima, r1 = xml_di(s, pid, "bozza_tecnica")
    lavora_con_le_fonti(s, pid, tmp_path)
    dopo = s.leggi(pid)
    xml_dopo, r2 = xml_di(s, pid, "bozza_tecnica")
    assert xml_dopo == xml_prima
    assert r2["xml_sha256"] == r1["xml_sha256"]
    assert dopo["impronta_dichiarativa"] == prima["impronta_dichiarativa"]
    assert dopo["revisione"] == prima["revisione"] and dopo["dati"] == prima["dati"]
    assert len(s.revisioni(pid)) == len([1 for _ in range(prima["revisione"])])


def test_file_completo_con_allegati_eg_invariato(tmp_path):
    s, pid = pratica_con_allegati(tmp_path)
    xml_prima, r1 = xml_di(s, pid, "completo")
    assert r1["completo"]
    stato_prima = s.stato_elaborati(pid)
    aid = lavora_con_le_fonti(s, pid, tmp_path)
    xml_dopo, r2 = xml_di(s, pid, "completo")
    assert xml_dopo == xml_prima and r2["completo"]
    assert r1["xsd_errori"] == [] and r2["xsd_errori"] == []          # valido sullo schema di fonti/ prima e dopo
    assert aid.encode() not in xml_dopo and b"lettera_banca" not in xml_dopo
    assert s.stato_elaborati(pid)["dati"] == stato_prima["dati"]


def test_modifica_con_fonte_cambia_il_file_come_la_stessa_modifica_senza_fonte(tmp_path):
    a, pa = pratica(tmp_path, caso_completo, "a")
    b, pb = pratica(tmp_path, caso_completo, "b")
    aid = documento(a, pa, tmp_path)
    op = {"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "18450.00"}}
    ra = a.aggiorna(pa, 1, [{**op, "fonti": {"valore": {"allegato_id": aid, "pagina": 2, "estratto": SALDO}}}])
    rb = b.aggiorna(pb, 1, [op])
    assert ra["revisione"] == rb["revisione"] == 2 and ra["sommario"] == rb["sommario"]
    assert a.leggi(pa)["dati"] == b.leggi(pb)["dati"]
    assert xml_di(a, pa, "bozza_tecnica")[0] == xml_di(b, pb, "bozza_tecnica")[0]
    assert "fonti" not in str(a.leggi(pa)["dati"])


def test_blocco_facoltativo_spento_di_partenza_e_acceso_dalle_impostazioni(tmp_path):
    s, pid = pratica_con_allegati(tmp_path)
    assert impostazioni.preferenze(s.arch.base)["fonti_bloccano"] is False
    assert s.esporta(pid)["completo"]                     # dati senza fonte: il file si genera
    assert not [x for x in s.quadri(pid)["per_il_file"] if x["codice"] == "DATI_SENZA_FONTE"]
    impostazioni.salva({}, preferenze_nuove={"fonti_bloccano": True})
    from successioni.errori import DatiNonValidi
    with pytest.raises(DatiNonValidi) as e:
        s.esporta(pid)
    assert "senza fonte" in e.value.messaggio
    assert [x for x in s.quadri(pid)["per_il_file"] if x["codice"] == "DATI_SENZA_FONTE"]
    assert s.esporta(pid, scopo="bozza_tecnica")["generato"]      # la bozza tecnica non e' bloccata
