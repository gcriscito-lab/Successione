"""Prospetto «Dati e fonti»: tutti i righi dei quadri compilati, in PDF su carta intestata, e nel fascicolo se ci sono fonti.
API web delle fonti."""
import io

import pytest
from pypdf import PdfReader
from starlette.testclient import TestClient

from aiuti_fonti import SALDO, documento, pratica
from successioni import fonti as F
from successioni import impostazioni
from successioni.fascicolo import fascicolo
from successioni.prospetto_fonti import prospetto_pdf
from successioni.web import crea_app
from telematico_casi import caso_completo, caso_titoli


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def leggi_pdf(pdf: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)


@pytest.mark.parametrize("caso", [caso_completo, caso_titoli])
def test_prospetto_elenca_tutti_i_righi_dei_quadri_compilati(tmp_path, caso):
    s, pid = pratica(tmp_path, caso)
    aid = documento(s, pid, tmp_path)
    dati = s.leggi(pid)["dati"]
    bene = dati["beni"][0]["id"]
    s.proponi_fonti(pid, [{"percorso": f"beni[{bene}].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}], autore="dott. Prova")
    p = s.prospetto_fonti(pid)
    attese = {c["riga"] for c in F.campi_dichiarati(dati)}
    nel_prospetto = {r["riga"] for q in p["quadri"] for r in q["righi"]}
    assert nel_prospetto == attese and len(attese) >= 5
    from successioni import quadri as Q
    for coll in ("persone", "beni", "devoluzioni", "passivita"):          # ogni riga dei quadri attivi c'e'
        for e in dati.get(coll, []):
            if Q.quadro_di(coll, e) in Q.attivi(dati):
                assert f"{coll}[{e['id']}]" in nel_prospetto, (coll, e["id"])
    campo = next(c for q in p["quadri"] for r in q["righi"] for c in r["campi"] if c["percorso"] == f"beni[{bene}].valore")
    assert campo["stato"] == "confermata" and campo["documento"] == "lettera_banca.pdf" and campo["pagina"] == 2
    assert campo["confermata_da"] == "dott. Prova" and campo["confermata_il"]
    con_numero = [r for q in p["quadri"] for r in q["righi"] if r["rigo"]]
    assert con_numero, "i righi hanno il numero assegnato dall'esportazione"


def test_pdf_su_carta_intestata(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    impostazioni.salva({}, intestazione={"nome": "Studio Sintetico Prova", "indirizzo": "Via di Prova 1"})
    aid = documento(s, pid, tmp_path)
    s.proponi_fonti(pid, [{"percorso": "beni[b_conto001].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}], autore="dott. Prova")
    pdf = prospetto_pdf(s, pid)
    assert pdf[:5] == b"%PDF-"
    t = leggi_pdf(pdf)
    for atteso in ("Studio Sintetico Prova", "Dati e fonti", "lettera_banca.pdf", "confermata da dott. Prova", "senza fonte",
                   "non fa parte della dichiarazione", "Quadro EB", "Rossi"):
        assert atteso in t, atteso


def test_nel_fascicolo_solo_se_ci_sono_fonti(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    _, indice = fascicolo(s, pid)
    assert not [t for t, _ in indice["documenti"] if t.startswith("Dati e fonti")]
    aid = documento(s, pid, tmp_path)
    s.proponi_fonti(pid, [{"percorso": "beni[b_conto001].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}])
    pdf, indice = fascicolo(s, pid)
    assert [t for t, _ in indice["documenti"] if t.startswith("Dati e fonti")]
    assert "lettera_banca.pdf" in leggi_pdf(pdf)
    assert not [t for t, _ in indice["documenti"] if "lettera" in t.lower()]      # il documento di lavoro non entra nel fascicolo


def test_api_web(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    with TestClient(crea_app(s, token="sintetico", ammetti_host_di_prova=True)) as cl:
        def get(u):
            return cl.get(u + ("&" if "?" in u else "?") + "t=sintetico")

        def post(u, **kw):
            return cl.post(u + "?t=sintetico", **kw)
        from aiuti_fonti import pdf_testo
        f = pdf_testo(tmp_path / "lettera.pdf", ["Banca sintetica", SALDO])
        r = post(f"/api/pratiche/{pid}/allegati", files={"file": ("lettera.pdf", f.read_bytes(), "application/pdf")}, data={"uso": "lavoro"})
        assert r.status_code == 200, r.text
        aid = r.json()["allegato_id"]
        assert get(f"/api/pratiche/{pid}/documenti-lavoro").json()[0]["id"] == aid
        assert get(f"/api/allegati/{aid}/testo?pagina=2").json()["testo"] == SALDO
        assert get(f"/api/allegati/{aid}/testo").json()["stato"] == "disponibile"
        assert get(f"/api/allegati/{aid}/testo?pagina=7").status_code == 404
        voce = {"percorso": "beni[b_conto001].valore", "allegato_id": aid, "pagina": 2, "estratto": SALDO}
        r = post(f"/api/pratiche/{pid}/fonti", json={"fonti": [voce]})
        assert r.status_code == 200 and r.json()["fonti"][0]["stato"] == "confermata"
        fid = r.json()["fonti"][0]["fonte_id"]
        r = post(f"/api/pratiche/{pid}/aggiorna", json={"revisione_attesa": 1, "operazioni": [
            {"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "3.00"}}]})
        assert r.status_code == 200
        reg = get(f"/api/pratiche/{pid}/fonti").json()
        assert reg["campi"]["beni[b_conto001].valore"]["stato"] == "da_riconfermare"
        q = get(f"/api/pratiche/{pid}/quadri").json()
        assert q["fonti"]["da_confermare"][0]["fonte_id"] == fid and q["fonti"]["senza_fonte"]
        assert post(f"/api/pratiche/{pid}/fonti/conferma", json={"fonti": [fid]}).json()["fonti"] == [fid]
        assert get(f"/api/pratiche/{pid}/fonti?stato=confermata").json()["fonti"][0]["id"] == fid
        s.proponi_fonti(pid, [{**voce, "percorso": "beni[b_casa0001]"}], autore="assistente", canale="mcp")
        quadro = next(v["quadro"] for v in get(f"/api/pratiche/{pid}/fonti").json()["fonti"] if v["percorso"] == "beni[b_casa0001]")
        assert len(post(f"/api/pratiche/{pid}/fonti/conferma", json={"quadro": quadro}).json()["fonti"]) == 1
        assert post(f"/api/pratiche/{pid}/fonti/rifiuta", json={"fonti": [fid]}).json()["fonti"] == [fid]
        r = get(f"/api/pratiche/{pid}/fonti/prospetto.pdf")
        assert r.status_code == 200 and r.content[:5] == b"%PDF-" and r.headers["content-type"] == "application/pdf"
        assert post(f"/api/pratiche/{pid}/fonti", json={"fonti": [{**voce, "pagina": 99}]}).status_code == 422
        assert post(f"/api/allegati/{aid}/uso", json={"uso": "eg"}).json()["uso"] == "eg"
        assert get(f"/api/pratiche/{pid}/documenti-lavoro").json() == []
        assert post(f"/api/allegati/{aid}/testo").json()["lette"] == 0        # niente da leggere con l'OCR: tutto ha gia' testo
        assert cl.get(f"/api/pratiche/{pid}/fonti").status_code in (401, 403)     # senza token
