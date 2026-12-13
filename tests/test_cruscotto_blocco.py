"""Lucchetto fra il calcolo all'avvio e la pagina iniziale (``cruscotto._blocco``): prova mancante segnalata dalla revisione
della 0.6 (12/12/2026). L'avviatore (``scripts/windows/avvia_successioni.py``) calcola lo stato delle pratiche in un thread
mentre si apre la finestra, con un suo ``Servizio``; la pagina iniziale chiede ``/api/cruscotto`` con il ``Servizio`` del
server web. Se arriva mentre il primo calcolo e' in corso deve ASPETTARLO e usare gli stati salvati, non rifare lo stesso
lavoro; un errore del calcolo all'avvio non deve bloccarla. Dati sintetici."""
import os
import sys
import threading
import time

import pytest
from starlette.testclient import TestClient

from successioni import cruscotto as C
from successioni.archivio import Archivio
from successioni.servizio import Servizio
from successioni.web import crea_app

N = 3


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))
    monkeypatch.delenv("SUCCESSIONI_CONFIG", raising=False)


def _archivio(tmp_path):
    base = tmp_path / "dati"
    sv = Servizio(Archivio(base))
    for i in range(N):
        sv.crea_pratica(f"Successione Blocco {i}", iniziali=[{"op": "upsert", "coll": "persone", "id": f"p_blocco{i:05d}",
                        "campi": {"ruolo": "defunto", "cognome": f"BLOCCO{i}", "data_decesso": "2026-05-0" + str(i + 1)}}])
    return base


class _Freno:
    """Sostituisce ``cruscotto.stato_pratica``: conta i calcoli e, finche' ``aperto`` non e' impostato, ferma quelli del
    thread dell'avvio (per tenere il lucchetto mentre arriva la richiesta della pagina iniziale)."""
    def __init__(self, monkeypatch, errore=False):
        self.originale, self.errore = C.stato_pratica, errore
        self.calcoli, self.dentro, self.aperto = [], threading.Event(), threading.Event()
        monkeypatch.setattr(C, "stato_pratica", self)

    def altri(self) -> int:
        """Calcoli fatti fuori dal thread dell'avvio (la richiesta web gira in un thread del server, con un altro nome)."""
        return sum(1 for n in self.calcoli if n != "prepara-pagina-iniziale")

    def __call__(self, sv, p, oggi):
        self.calcoli.append(threading.current_thread().name)
        if threading.current_thread().name == "prepara-pagina-iniziale":
            self.dentro.set()
            assert self.aperto.wait(20), "il test non ha riaperto il freno"
            if self.errore:
                raise RuntimeError("guasto simulato nel calcolo all'avvio")
        return self.originale(sv, p, oggi)


def _avvio(base, esito):
    """Come ``_prepara_pagina_iniziale`` dell'avviatore: Servizio proprio, tutte le pratiche, errore solo registrato."""
    def corpo():
        try:
            esito["totale"] = C.cruscotto(Servizio(Archivio(base)), tutte=True)["totale"]
        except Exception as e:
            esito["errore"] = e
    t = threading.Thread(target=corpo, name="prepara-pagina-iniziale", daemon=True)
    t.start()
    return t


def _pagina_iniziale(base, esito):
    """Richiesta della pagina iniziale al server web (altro Servizio, altro oggetto Archivio sulla stessa cartella)."""
    def corpo():
        cl = TestClient(crea_app(Servizio(Archivio(base)), token="tk", porta=8765), base_url="http://127.0.0.1:8765",
                        follow_redirects=False)
        cl.get("/", params={"t": "tk"})
        r = cl.get("/api/cruscotto", params={"tutte": "1"})
        esito["status"], esito["json"], esito["fine"] = r.status_code, r.json(), time.monotonic()
    t = threading.Thread(target=corpo, name="pagina-iniziale", daemon=True)
    t.start()
    return t


def test_la_pagina_iniziale_aspetta_il_calcolo_dell_avvio_e_non_lo_rifa(tmp_path, monkeypatch):
    base = _archivio(tmp_path)
    freno = _Freno(monkeypatch)
    avvio, pagina = {}, {}
    ta = _avvio(base, avvio)
    assert freno.dentro.wait(20), "il calcolo all'avvio non e' partito"
    tp = _pagina_iniziale(base, pagina)
    time.sleep(0.5)
    assert tp.is_alive() and "status" not in pagina, "la pagina iniziale deve aspettare il calcolo in corso"
    assert freno.altri() == 0, "mentre aspetta non calcola nulla per conto suo"
    aperto = time.monotonic()
    freno.aperto.set()
    ta.join(30); tp.join(30)
    assert not ta.is_alive() and not tp.is_alive()
    assert avvio == {"totale": N}
    assert pagina["status"] == 200 and pagina["fine"] >= aperto
    # gli stati li ha calcolati solo l'avvio (una volta per pratica); la pagina iniziale li ha letti salvati
    assert freno.calcoli.count("prepara-pagina-iniziale") == N
    assert freno.altri() == 0
    assert sorted(v["titolo"] for v in pagina["json"]["pratiche"]) == [f"Successione Blocco {i}" for i in range(N)]
    assert all(v["tappe"]["dati"] in ("corrente", "fatto", "problema") for v in pagina["json"]["pratiche"])


def test_errore_del_calcolo_all_avvio_non_blocca_la_pagina_iniziale(tmp_path, monkeypatch):
    base = _archivio(tmp_path)
    freno = _Freno(monkeypatch, errore=True)
    avvio, pagina = {}, {}
    ta = _avvio(base, avvio)
    assert freno.dentro.wait(20)
    tp = _pagina_iniziale(base, pagina)
    time.sleep(0.3)
    freno.aperto.set()
    ta.join(30); tp.join(30)
    assert isinstance(avvio.get("errore"), RuntimeError)          # l'avviatore lo scrive solo nel log
    assert pagina["status"] == 200 and pagina["json"]["totale"] == N
    assert freno.altri() == N, "lucchetto rilasciato: la pagina iniziale calcola da se'"


def test_stesso_lucchetto_per_la_stessa_cartella_scritta_in_modi_diversi(tmp_path, monkeypatch):
    base = _archivio(tmp_path)
    monkeypatch.chdir(tmp_path)
    modi = [base, os.path.relpath(base), str(base / ".." / base.name)]
    if sys.platform == "win32":
        modi.append(str(base).upper())                            # su Windows maiuscole e minuscole sono la stessa cartella
    lucchetti = {id(C._blocco(Servizio(Archivio(m)))) for m in modi}
    assert len(lucchetti) == 1
    altra = tmp_path / "altra"
    assert C._blocco(Servizio(Archivio(altra))) is not C._blocco(Servizio(Archivio(base)))   # archivi diversi non si aspettano
