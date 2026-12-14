"""Strumenti MCP e API web della quadratura: lettura sempre possibile, proposta rifiutata in sola lettura, Claude propone
soltanto (nessuno strumento di conferma, rifiuto o collegamento); stesso esito da Servizio, MCP e API. Dati sintetici."""
import pytest
from starlette.testclient import TestClient

from aiuti_fonti import SALDO, documento, pratica
from successioni.mcp_server import STRUMENTI_LETTURA, STRUMENTI_SCRITTURA
from successioni.web import crea_app
from telematico_casi import caso_completo
from test_mcp_fonti import errore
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


def voce(aid, saldo="25000.00"):
    return {"tipo": "saldo_rapporto", "allegato_id": aid, "pagina": 2, "estratto": SALDO,
            "contenuto": {"saldo": saldo, "quota": "1/1"}, "righe": ["beni[b_conto001]"]}


def senza_ora(q):
    return {k: v for k, v in q.items() if k != "calcolata_il"}


def test_classificazione():
    assert {"quadratura", "riscontri_pratica"} <= STRUMENTI_LETTURA
    assert "proponi_riscontri" in STRUMENTI_SCRITTURA
    assert not {"conferma_riscontri", "rifiuta_riscontri", "collega_riscontro"} & (STRUMENTI_LETTURA | STRUMENTI_SCRITTURA)


def test_in_sola_lettura_si_legge_e_non_si_propone(caso):
    s, pid, aid = caso
    imposta(True)
    q = dati(chiama(s, "quadratura", {"pratica_id": pid}))
    assert q["esito"] == "nessun_confronto" and q["riepilogo"]["non_verificato"] > 0
    reg = dati(chiama(s, "riscontri_pratica", {"pratica_id": pid}))
    assert reg["riscontri"] == [] and "saldo_rapporto" in reg["tipi"]
    assert "SOLA_LETTURA" in errore(s, "proponi_riscontri", {"pratica_id": pid, "riscontri": [voce(aid)], "chiave_richiesta": "q-1"})
    assert s.riscontri_pratica(pid)["riscontri"] == [] and s.leggi(pid)["revisione"] == 1


def test_con_la_scrittura_accesa_claude_propone_e_la_quadratura_cambia_solo_dopo_la_conferma(caso):
    s, pid, aid = caso
    imposta(False)
    r = dati(chiama(s, "proponi_riscontri", {"pratica_id": pid, "riscontri": [voce(aid)], "chiave_richiesta": "q-1"}))
    rid = r["riscontri"][0]["riscontro_id"]
    assert r["riscontri"][0]["stato"] == "proposto" and r["revisione"] == 1
    reg = dati(chiama(s, "riscontri_pratica", {"pratica_id": pid, "stato": "proposto"}))
    assert reg["riscontri"][0]["autore"] == "assistente" and reg["riscontri"][0]["confermato_da"] is None
    q = dati(chiama(s, "quadratura", {"pratica_id": pid}))
    assert q["esito"] == "quadra_con_punti_aperti" and [v["codice"] for v in q["punti_aperti"]] == ["RISCONTRO_DA_CONFERMARE"]
    assert "campo non previsto" in errore(s, "proponi_riscontri", {"pratica_id": pid, "chiave_richiesta": "q-2", "riscontri": [
        {**voce(aid), "contenuto": {"saldo": "1", "quota": "1/1", "inventato": "x"}}]})
    s.conferma_riscontri(pid, [rid], autore="dott. Prova")              # solo il professionista, dall'interfaccia
    q = dati(chiama(s, "quadratura", {"pratica_id": pid}))
    assert q["esito"] == "non_quadra" and q["punti_aperti"][0]["codice"] == "VALORE_DIVERSO_DAL_DOCUMENTO"
    assert senza_ora(q) == senza_ora(s.quadratura(pid))                 # stesso oggetto del Servizio
    assert s.leggi(pid)["revisione"] == 1


def test_api_web(caso):
    s, pid, aid = caso
    with TestClient(crea_app(s, token="sintetico", ammetti_host_di_prova=True)) as cl:
        def get(u):
            return cl.get(u + ("&" if "?" in u else "?") + "t=sintetico")

        def post(u, **kw):
            return cl.post(u + "?t=sintetico", **kw)
        r = post(f"/api/pratiche/{pid}/riscontri", json={"riscontri": [voce(aid)]})
        assert r.status_code == 200 and r.json()["riscontri"][0]["stato"] == "confermato"
        rid = r.json()["riscontri"][0]["riscontro_id"]
        assert get(f"/api/pratiche/{pid}/riscontri?stato=confermato&tipo=saldo_rapporto").json()["riscontri"][0]["id"] == rid
        q = get(f"/api/pratiche/{pid}/quadratura").json()
        assert q["esito"] == "non_quadra" and senza_ora(q) == senza_ora(s.quadratura(pid))
        assert post(f"/api/pratiche/{pid}/riscontri/collega", json={"riscontro_id": rid, "righe": []}).json()["righe"] == []
        assert get(f"/api/pratiche/{pid}/quadratura").json()["punti_aperti"][0]["codice"] == "RISCONTRO_SENZA_RIGO"
        assert post(f"/api/pratiche/{pid}/riscontri/rifiuta", json={"riscontri": [rid]}).json()["riscontri"] == [rid]
        s.proponi_riscontri(pid, [voce(aid, "20000")], autore="assistente", canale="mcp")
        prop = get(f"/api/pratiche/{pid}/riscontri?stato=proposto").json()["riscontri"][0]["id"]
        assert post(f"/api/pratiche/{pid}/riscontri/conferma", json={"riscontri": [prop]}).json()["riscontri"] == [prop]
        assert get(f"/api/pratiche/{pid}/quadratura").json()["esito"] == "quadra"
        r = get(f"/api/pratiche/{pid}/quadratura/prospetto.pdf")
        assert r.status_code == 200 and r.content[:5] == b"%PDF-" and r.headers["content-type"] == "application/pdf"
        assert post(f"/api/pratiche/{pid}/riscontri", json={"riscontri": [{**voce(aid), "pagina": 99}]}).status_code == 422
        assert get("/api/pratiche/pr_inesistente/quadratura").status_code == 404
        assert cl.get(f"/api/pratiche/{pid}/quadratura").status_code in (401, 403)     # senza token
        q = get(f"/api/pratiche/{pid}/quadri").json()
        assert q["quadratura"]["riscontri"] == {"proposto": 0, "confermato": 1, "rifiutato": 1, "superato": 0}
