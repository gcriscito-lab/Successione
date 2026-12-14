"""I riscontri documentali e la quadratura NON fanno parte della dichiarazione: stesso file XML byte per byte, stessa
impronta dichiarativa e stessa revisione, con e senza. Tre casi sintetici, piu' il file completo con gli allegati EG."""
import pytest

from aiuti_fonti import SALDO, documento, pratica
from telematico_casi import CF_ANNA, CF_DEFUNTO, caso_completo, caso_testamento, caso_titoli
from test_correzioni_codex import pratica_con_allegati
from test_fonti_invarianza import xml_di


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def lavora_con_i_riscontri(s, pid, tmp_path):
    """Riscontri proposti da Claude e inseriti dal professionista, conferma, rifiuto, correzione (superato), collegamento,
    lettura del registro, quadratura e prospetto."""
    aid = documento(s, pid, tmp_path)
    base = {"allegato_id": aid, "pagina": 2, "estratto": SALDO}
    r = s.proponi_riscontri(pid, [
        {**base, "tipo": "saldo_rapporto", "contenuto": {"saldo": "20000.37", "quota": "1/1"}, "righe": ["beni[b_conto001]"]},
        {**base, "tipo": "decesso", "contenuto": {"data_decesso": "2025-03-11", "codice_fiscale": CF_DEFUNTO}},
        {**base, "tipo": "eredi", "contenuto": {"elenco": [{"cognome": "Rossi", "nome": "Anna", "codice_fiscale": CF_ANNA}]}},
    ], autore="assistente", canale="mcp", chiave="inv-q-1")["riscontri"]
    ids = [x["riscontro_id"] for x in r]
    s.conferma_riscontri(pid, ids[:2])
    s.rifiuta_riscontri(pid, ids[2:])
    nuovo = s.proponi_riscontri(pid, [{**base, "tipo": "saldo_rapporto", "contenuto": {"saldo": "19000", "quota": "1/2"},
                                       "righe": [], "sostituisce": ids[0]},
                                      {**base, "tipo": "intestazione_immobile", "righe": ["beni[b_casa0001]"],
                                       "contenuto": {"intestatari": [{"nome": "ALTRI", "codice_fiscale": CF_ANNA, "quota": "1/1"}]}}])
    s.collega_riscontro(pid, nuovo["riscontri"][0]["riscontro_id"], ["beni[b_conto001]"])
    reg = s.riscontri_pratica(pid)["riepilogo"]
    assert reg == {"proposto": 0, "confermato": 3, "rifiutato": 1, "superato": 1}
    q = s.quadratura(pid)
    assert q["esito"] == "non_quadra" and q["riepilogo"]["sostanziale"] >= 3
    assert s.prospetto_quadratura_pdf(pid)[:5] == b"%PDF-"
    return q


@pytest.mark.parametrize("caso", [caso_completo, caso_titoli, caso_testamento])
def test_stesso_xml_stessa_impronta_stessa_revisione(tmp_path, caso):
    s, pid = pratica(tmp_path, caso)
    prima = s.leggi(pid)
    xml_prima, r1 = xml_di(s, pid, "bozza_tecnica")
    q = lavora_con_i_riscontri(s, pid, tmp_path)
    dopo = s.leggi(pid)
    xml_dopo, r2 = xml_di(s, pid, "bozza_tecnica")
    assert xml_dopo == xml_prima and r2["xml_sha256"] == r1["xml_sha256"]
    assert dopo["impronta_dichiarativa"] == prima["impronta_dichiarativa"] == q["impronta_dichiarativa"]
    assert dopo["revisione"] == prima["revisione"] == q["revisione"] and dopo["dati"] == prima["dati"]
    assert len(s.revisioni(pid)) == prima["revisione"]
    assert "riscontr" not in str(dopo["dati"])


def test_file_completo_con_allegati_eg_invariato_e_valido(tmp_path):
    s, pid = pratica_con_allegati(tmp_path)
    xml_prima, r1 = xml_di(s, pid, "completo")
    stato_prima = s.stato_elaborati(pid)
    quadri_prima = s.quadri(pid)
    lavora_con_i_riscontri(s, pid, tmp_path)
    xml_dopo, r2 = xml_di(s, pid, "completo")
    assert xml_dopo == xml_prima and r1["completo"] and r2["completo"]
    assert r1["xsd_errori"] == [] and r2["xsd_errori"] == []          # valido sullo schema di fonti/ prima e dopo
    assert b"lettera_banca" not in xml_dopo and b"riscontr" not in xml_dopo.lower()
    assert s.stato_elaborati(pid)["dati"] == stato_prima["dati"]
    assert s.quadri(pid)["per_il_file"] == quadri_prima["per_il_file"]      # la quadratura non blocca e non aggiunge rilievi
    assert s.esporta(pid)["completo"]
