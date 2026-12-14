"""Prospetto di quadratura: PDF su carta intestata con le quattro sezioni (Esito, Quadrature eseguite, Punti aperti, Cosa
non è stato possibile verificare) e nel fascicolo se la pratica ha riscontri. Dati sintetici."""
import io

import pytest
from pypdf import PdfReader

from aiuti_fonti import SALDO, documento, pratica
from successioni import impostazioni
from successioni.fascicolo import fascicolo
from successioni.prospetto_quadratura import prospetto_pdf
from telematico_casi import CF_DEFUNTO, caso_completo


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def leggi_pdf(pdf: bytes) -> str:
    return " ".join("\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages).split())


def con_riscontri(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    aid = documento(s, pid, tmp_path)
    base = {"allegato_id": aid, "pagina": 2, "estratto": SALDO}
    s.proponi_riscontri(pid, [
        {**base, "tipo": "saldo_rapporto", "contenuto": {"saldo": "20000.60", "quota": "1/1"}, "righe": ["beni[b_conto001]"]},
        {**base, "tipo": "passivita", "contenuto": {"importo": "2500.00", "quota": "1/1"}, "righe": ["passivita[ps_medic01]"]},
        {**base, "tipo": "decesso", "pagina": 1, "contenuto": {"data_decesso": "2025-03-10", "codice_fiscale": CF_DEFUNTO}},
        {**base, "tipo": "valore_bene", "contenuto": {"descrizione": "Quadro", "valore": "900", "quota": "1/1"}, "righe": []},
    ], autore="dott. Prova")
    s.proponi_riscontri(pid, [{**base, "tipo": "passivita", "contenuto": {"importo": "30000", "quota": "1/1"},
                               "righe": ["passivita[ps_mutuo01]"]}], autore="assistente", canale="mcp")
    return s, pid


def test_le_quattro_sezioni_su_carta_intestata(tmp_path):
    s, pid = con_riscontri(tmp_path)
    impostazioni.salva({}, intestazione={"nome": "Studio Sintetico Prova", "indirizzo": "Via di Prova 1"})
    q = s.quadratura(pid)
    pdf = prospetto_pdf(s, pid)
    assert pdf[:5] == b"%PDF-" and s.prospetto_quadratura_pdf(pid)[:5] == b"%PDF-"
    t = leggi_pdf(pdf)
    for atteso in ("Studio Sintetico Prova", "Prospetto di quadratura", "Rossi", "1. Esito", "Non quadra",
                   "2. Quadrature eseguite", "3. Punti aperti", "4. Cosa non è stato possibile verificare",
                   "lettera_banca.pdf", "pag. 2", "20000.60", "differenza di arrotondamento", "-500.00",
                   "Riscontro non collegato a un rigo", "Riscontro proposto, da confermare", "Nessun riscontro documentale",
                   "soglia", "1,00 euro", f"revisione {q['revisione']}", "non fa parte della dichiarazione",
                   "Non ricalcola le imposte", "Verificato da", "EE1", "Totale valore immobili"):
        assert atteso in t, atteso
    assert t.index("1. Esito") < t.index("2. Quadrature eseguite") < t.index("3. Punti aperti") < t.index("4. Cosa non")


def test_ogni_confronto_e_ogni_punto_aperto_compaiono(tmp_path):
    s, pid = con_riscontri(tmp_path)
    q = s.quadratura(pid)
    t = leggi_pdf(prospetto_pdf(s, pid))
    assert f"{q['riepilogo']['confronti']} confronti" in t
    for v in q["confronti"]:
        if v["regola"] == "Q3":
            assert v["rigo_ee"] in t
    rigo_conto = next(v for v in q["confronti"] if v["regola"] == "Q1" and v["percorso"] == "beni[b_conto001]")
    assert "ER" in t and rigo_conto["valore_atteso"] in t
    assert t.count("Nessun riscontro documentale") >= 1 and "Valore del rigo diverso dal documento" in t


def test_senza_riscontri_si_stampa_e_dice_che_non_c_e_nulla_da_confrontare(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    t = leggi_pdf(prospetto_pdf(s, pid))
    assert "Nessun confronto eseguito" in t and "Nessun punto aperto" in t and "4. Cosa non è stato possibile verificare" in t


def test_nel_fascicolo_solo_se_ci_sono_riscontri(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    _, indice = fascicolo(s, pid)
    assert not [t for t, _ in indice["documenti"] if t.startswith("Prospetto di quadratura")]
    s2, pid2 = con_riscontri(tmp_path / "b")
    pdf, indice = fascicolo(s2, pid2)
    titoli = [t for t, _ in indice["documenti"]]
    assert [t for t in titoli if t.startswith("Prospetto di quadratura")]
    assert "Punti aperti" in leggi_pdf(pdf)
