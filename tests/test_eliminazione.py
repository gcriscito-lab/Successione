"""Eliminazione definitiva di una pratica (privacy, 11/12/2026). Dati sintetici."""
import json

import pytest
from starlette.testclient import TestClient

import telematico_casi as T
from successioni import anonimizza as AN
from successioni.archivio import Archivio
from successioni.errori import DatiNonValidi, NonTrovato
from successioni.servizio import Servizio
from successioni.web import crea_app
from test_pdfa import crea_pdf


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "conf.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def _pratica(sv, titolo, pdf_nome):
    pid = sv.crea_pratica(titolo, iniziali=AN.operazioni(T.caso_completo()))["pratica_id"]
    a = sv.acquisisci_da_ingresso(pid, pdf_nome)
    return pid, a["allegato_id"]


def test_elimina_tutto_e_conserva_i_file_condivisi(tmp_path):
    sv = Servizio(Archivio(tmp_path / "d"))
    crea_pdf(sv.cartella_ingresso / "comune.pdf", 1)
    crea_pdf(sv.cartella_ingresso / "solo_a.pdf", 2)
    pa, _ = _pratica(sv, "Successione A", "comune.pdf")
    a2 = sv.acquisisci_da_ingresso(pa, "solo_a.pdf")["allegato_id"]
    pb, b1 = _pratica(sv, "Successione B", "comune.pdf")     # stesso documento in due pratiche: un solo file nel deposito
    elab = sv.arch.base / "elaborati" / pa
    elab.mkdir(parents=True)
    (elab / "export.xml").write_text("<x/>", encoding="utf-8")
    with sv.arch.lettura() as c:
        file_a2 = sv.arch.base / c.execute("SELECT percorso FROM allegati WHERE id=?", (a2,)).fetchone()["percorso"]
        file_comune = sv.arch.base / c.execute("SELECT percorso FROM allegati WHERE id=?", (b1,)).fetchone()["percorso"]
    with pytest.raises(DatiNonValidi, match="titolo"):
        sv.elimina_pratica(pa, "Successione")
    r = sv.elimina_pratica(pa, "  Successione A ")
    assert r["eliminata"] and r["allegati"] == 2 and r["file_cancellati"] == 1 and r["backup"]
    with pytest.raises(NonTrovato):
        sv.leggi(pa)
    with sv.arch.lettura() as c:
        for tab, col in (("pratiche", "id"), ("revisioni", "pratica_id"), ("allegati", "pratica_id"), ("job", "pratica_id")):
            assert c.execute(f"SELECT COUNT(*) FROM {tab} WHERE {col}=?", (pa,)).fetchone()[0] == 0, tab
    assert not file_a2.exists() and file_comune.exists() and not elab.exists()
    assert sv.leggi(pb)["revisione"] >= 1 and [p["id"] for p in sv.elenca()] == [pb]
    # la copia di sicurezza fatta prima contiene ancora la pratica
    assert (tmp_path / "backup").is_dir() and any((tmp_path / "backup").iterdir())


def test_invio_non_concluso_blocca(tmp_path):
    sv = Servizio(Archivio(tmp_path / "d"))
    pid = sv.crea_pratica("Successione C", iniziali=AN.operazioni(T.caso_completo()))["pratica_id"]
    with sv.arch.transazione() as c:
        c.execute("INSERT INTO job(id, tipo, pratica_id, stato, input, creato, aggiornato) VALUES(?,?,?,?,?,?,?)",
                  ("job_tentativo1", "invio_tentativo", pid, "attesa_invio_manuale", json.dumps({}), "2026-12-11", "2026-12-11"))
    with pytest.raises(DatiNonValidi, match="invio non concluso"):
        sv.elimina_pratica(pid, "Successione C", backup=False)
    assert sv.leggi(pid)["titolo"] == "Successione C"


def test_api_web(tmp_path):
    sv = Servizio(Archivio(tmp_path / "d"))
    pid = sv.crea_pratica("Successione D")["pratica_id"]
    cl = TestClient(crea_app(sv, token="tok", ammetti_host_di_prova=True), base_url="http://testserver")
    cl.get("/", params={"t": "tok"})
    r = cl.post(f"/api/pratiche/{pid}/elimina", json={"conferma": "altro"})
    assert r.status_code == 422 and "titolo" in r.json()["messaggio"]
    r = cl.post(f"/api/pratiche/{pid}/elimina", json={"conferma": "Successione D"})
    assert r.status_code == 200 and r.json()["eliminata"] is True
    assert cl.get(f"/api/pratiche/{pid}").status_code == 404


# ---------------------------------------------------------------- revisione indipendente 11/12/2026 (altra sessione)
def test_invio_nato_durante_la_copia_blocca_ancora(tmp_path, monkeypatch):
    """La guardia sull'invio non concluso va ripetuta dentro la transazione che cancella: la copia di sicurezza dura secondi e
    nel frattempo Claude (invio_prepara) puo' creare un tentativo d'invio per la stessa pratica."""
    from successioni import backup_archivio as BK
    sv = Servizio(Archivio(tmp_path / "d"))
    pid = sv.crea_pratica("Successione E", iniziali=AN.operazioni(T.caso_completo()))["pratica_id"]
    originale = BK.crea

    def crea_con_invio_concorrente(arch, *a, **k):
        with arch.transazione() as c:
            c.execute("INSERT INTO job(id, tipo, pratica_id, stato, input, creato, aggiornato) VALUES(?,?,?,?,?,?,?)",
                      ("job_tentativo2", "invio_tentativo", pid, "attesa_invio_manuale", "{}", "2026-12-11", "2026-12-11"))
        return originale(arch, *a, **k)
    monkeypatch.setattr(BK, "crea", crea_con_invio_concorrente)
    with pytest.raises(DatiNonValidi, match="invio non concluso"):
        sv.elimina_pratica(pid, "Successione E")
    assert sv.leggi(pid)["titolo"] == "Successione E"
    with sv.arch.lettura() as c:
        assert c.execute("SELECT stato FROM job WHERE id='job_tentativo2'").fetchone()["stato"] == "attesa_invio_manuale"


def test_commit_fallito_non_cancella_i_file(tmp_path, monkeypatch):
    """I file del deposito si cancellano solo DOPO il COMMIT: se la transazione fallisce la pratica resta intera, file compresi."""
    import contextlib
    sv = Servizio(Archivio(tmp_path / "d"))
    crea_pdf(sv.cartella_ingresso / "doc.pdf", 1)
    pid, aid = _pratica(sv, "Successione F", "doc.pdf")
    with sv.arch.lettura() as c:
        f = sv.arch.base / c.execute("SELECT percorso FROM allegati WHERE id=?", (aid,)).fetchone()["percorso"]
    vera = sv.arch.transazione

    @contextlib.contextmanager
    def transazione_che_fallisce_al_commit():
        with vera() as c:
            yield c
            raise OSError("disco pieno al COMMIT (simulato)")   # dopo il corpo, prima del COMMIT: tutto torna indietro
    monkeypatch.setattr(sv.arch, "transazione", transazione_che_fallisce_al_commit)
    with pytest.raises(OSError, match="disco pieno"):
        sv.elimina_pratica(pid, "Successione F", backup=False)
    monkeypatch.setattr(sv.arch, "transazione", vera)
    assert sv.leggi(pid)["titolo"] == "Successione F"
    assert f.is_file(), "il documento della pratica non deve sparire se la cancellazione non e' stata registrata"


def test_anteprima_avvisa_se_la_pratica_e_trasmessa(tmp_path):
    sv = Servizio(Archivio(tmp_path / "d"))
    pid = sv.crea_pratica("Successione G", iniziali=AN.operazioni(T.caso_completo()))["pratica_id"]
    a = sv.anteprima_eliminazione(pid)
    assert a["avviso"] is None and a["invio_non_concluso"] == [] and not any(a["prove_di_invio"].values())
    with sv.arch.transazione() as c:
        c.execute("INSERT INTO job(id, tipo, pratica_id, stato, input, creato, aggiornato) VALUES(?,?,?,?,?,?,?)",
                  ("job_tentativo3", "invio_tentativo", pid, "trasmesso", "{}", "2026-12-11", "2026-12-11"))
    cl = TestClient(crea_app(sv, token="tok", ammetti_host_di_prova=True), base_url="http://testserver")
    cl.get("/", params={"t": "tok"})
    r = cl.get(f"/api/pratiche/{pid}/elimina")
    assert r.status_code == 200
    j = r.json()
    assert j["prove_di_invio"]["tentativi_trasmessi"] == 1 and "protocollo" in j["avviso"] and j["titolo"] == "Successione G"
    assert sv.leggi(pid)["titolo"] == "Successione G"          # l'anteprima non cancella nulla
