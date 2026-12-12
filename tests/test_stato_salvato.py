"""Pagina iniziale della versione 0.6 (11/12/2026): stato delle pratiche salvato e ricalcolato solo quando serve, ricerca per
nomi e codici fiscali, pratiche archiviate. Dati sintetici."""
import sqlite3
from datetime import date

import pytest
from starlette.testclient import TestClient

from successioni import archivio as AR
from successioni import cruscotto as C
from successioni.archivio import Archivio
from successioni.errori import NonTrovato
from successioni.servizio import Servizio
from successioni.web import crea_app
from test_correzioni_codex import pratica_con_allegati

OGGI = date(2026, 11, 7)


def _sv(tmp_path):
    return Servizio(Archivio(tmp_path / "dati"))


def _pratica(sv, titolo, cognome="ROSSI", cf="RSSMRA40A01H501K"):
    return sv.crea_pratica(titolo, iniziali=[{"op": "upsert", "coll": "persone", "id": "p_defunto1", "campi": {
        "ruolo": "defunto", "cognome": cognome, "nome": "Mario", "codice_fiscale": cf, "data_decesso": "2026-03-14"}}])["pratica_id"]


@pytest.fixture
def conta(monkeypatch):
    """Conta i calcoli veri dello stato (``stato_pratica``) per pratica."""
    chiamate = []
    originale = C.stato_pratica

    def contato(sv, p, oggi):
        chiamate.append(p["id"])
        return originale(sv, p, oggi)
    monkeypatch.setattr(C, "stato_pratica", contato)
    return chiamate


def test_seconda_apertura_non_ricalcola(tmp_path, conta):
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    primo = C.cruscotto(sv, oggi=OGGI, tutte=True)
    assert sorted(conta) == sorted([a, b])
    conta.clear()
    secondo = C.cruscotto(sv, oggi=OGGI, tutte=True)
    assert conta == []
    assert primo["pratiche"] == secondo["pratiche"]


def test_si_ricalcola_solo_la_pratica_cambiata(tmp_path, conta):
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    C.cruscotto(sv, oggi=OGGI)
    conta.clear()
    sv.aggiorna(a, sv.leggi(a)["revisione"], [{"op": "set", "sezione": "opzioni", "campi": {"tipo_dichiarazione": "originaria"}}])
    C.cruscotto(sv, oggi=OGGI)
    assert conta == [a]


def test_un_lavoro_sulla_pratica_la_fa_ricalcolare(tmp_path, conta):
    """File, controlli, invii e ricevute cambiano lo stato senza cambiare la revisione dei dati."""
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    C.cruscotto(sv, oggi=OGGI)
    conta.clear()
    with sv.arch.transazione() as c:
        c.execute("INSERT INTO job VALUES('j1','prova',?,'creato','{}','{}',NULL,'2026-11-07T10:00:00+00:00',"
                  "'2026-11-07T10:00:00+00:00')", (b,))
    C.cruscotto(sv, oggi=OGGI)
    assert conta == [b]
    conta.clear()
    with sv.arch.transazione() as c:        # stesso secondo, risultato diverso: conta il contenuto, non solo l'ora
        c.execute("UPDATE job SET risultato='{\"esito\": \"negativo\"}' WHERE id='j1'")
    C.cruscotto(sv, oggi=OGGI)
    assert conta == [b]


def test_da_lavorare_si_ricalcola_il_giorno_dopo_completate_e_archiviate_no(tmp_path, conta, monkeypatch):
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    sv.archivia_pratica(b)
    C.cruscotto(sv, oggi=OGGI)
    conta.clear()
    C.cruscotto(sv, oggi=date(2026, 11, 8))
    assert conta == [a]                     # la archiviata non dipende dal giorno


def test_il_termine_si_aggiorna_anche_con_lo_stato_salvato(tmp_path):
    sv = _sv(tmp_path)
    _pratica(sv, "A")
    g1 = C.cruscotto(sv, oggi=OGGI)["pratiche"][0]["termine"]["giorni"]
    g2 = C.cruscotto(sv, oggi=date(2026, 11, 17))["pratiche"][0]["termine"]["giorni"]
    assert g1 - g2 == 10


def test_nuova_versione_del_programma_ricalcola(tmp_path, conta, monkeypatch):
    sv = _sv(tmp_path)
    _pratica(sv, "A")
    C.cruscotto(sv, oggi=OGGI)
    conta.clear()
    monkeypatch.setattr(C, "FORMATO_STATO", "prova")
    C.cruscotto(sv, oggi=OGGI)
    assert len(conta) == 1


def test_ricerca_per_nome_e_codice_fiscale(tmp_path):
    sv = _sv(tmp_path)
    _pratica(sv, "Pratica di studio 12", cognome="BIANCHI", cf="BNCMRA40A01H501X")
    v = C.cruscotto(sv, oggi=OGGI)["pratiche"][0]
    assert "bianchi" in v["cerca"] and "mario" in v["cerca"] and "bncmra40a01h501x" in v["cerca"]


def test_archiviare_non_cambia_la_pratica_e_si_puo_annullare(tmp_path):
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    rev = sv.leggi(a)["revisione"]
    r = sv.archivia_pratica(a)
    assert r["archiviata"]
    assert sv.archivia_pratica(a)["archiviata"] == r["archiviata"]       # ripetere non cambia la data
    assert sv.leggi(a)["revisione"] == rev
    assert next(p for p in sv.elenca() if p["id"] == a)["archiviata"] == r["archiviata"]
    c = C.cruscotto(sv, oggi=OGGI, tutte=True)
    assert [v["pratica_id"] for v in c["pratiche"]][-1] == a                # in fondo all'elenco
    assert sv.archivia_pratica(a, False)["archiviata"] is None
    assert all(p["archiviata"] is None for p in sv.elenca())
    with pytest.raises(NonTrovato):
        sv.archivia_pratica("pr_inesistente")


def test_eliminare_una_pratica_archiviata_e_con_stato_salvato(tmp_path):
    sv = _sv(tmp_path)
    a = _pratica(sv, "Da eliminare")
    C.cruscotto(sv, oggi=OGGI)
    sv.archivia_pratica(a)
    sv.elimina_pratica(a, "Da eliminare", backup=False)
    with sv.arch.lettura() as c:
        assert c.execute("SELECT COUNT(*) FROM stato_pratiche").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM pratiche_archiviate").fetchone()[0] == 0


def test_archivio_della_versione_0_5_riceve_le_tabelle_nuove(tmp_path):
    base = tmp_path / "dati"
    sv = Servizio(Archivio(base))
    pid = _pratica(sv, "Vecchia")
    AR.chiudi_connessioni(base)
    c = sqlite3.connect(base / "archivio.sqlite3")
    c.execute("DROP TABLE stato_pratiche")
    c.execute("DROP TABLE pratiche_archiviate")
    c.commit()
    c.close()
    sv2 = Servizio(Archivio(base))
    assert AR.versione_db(base / "archivio.sqlite3") == AR.SCHEMA_VERSIONE    # nessun cambio di schema
    assert C.cruscotto(sv2, oggi=OGGI)["pratiche"][0]["pratica_id"] == pid
    sv2.archivia_pratica(pid)


def test_stato_salvato_non_scrivibile_non_blocca(tmp_path, monkeypatch):
    sv = _sv(tmp_path)
    _pratica(sv, "A")

    def occupato(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(sv.arch, "transazione", occupato)
    assert C.cruscotto(sv, oggi=OGGI)["totale"] == 1


def test_rotta_web_archivia(tmp_path):
    sv = _sv(tmp_path)
    a = _pratica(sv, "A")
    cl = TestClient(crea_app(sv, token="t", ammetti_host_di_prova=True))
    r = cl.post(f"/api/pratiche/{a}/archivia?t=t", json={"archiviata": True})
    assert r.status_code == 200 and r.json()["archiviata"]
    c = cl.get("/api/cruscotto?tutte=1&t=t").json()
    assert c["pratiche"][0]["archiviata"] and "rossi" in c["pratiche"][0]["cerca"]
    assert cl.post(f"/api/pratiche/{a}/archivia?t=t", json={"archiviata": False}).json()["archiviata"] is None
    assert cl.post("/api/pratiche/pr_x/archivia?t=t", json={}).status_code == 404
    assert cl.post(f"/api/pratiche/{a}/archivia?t=t", json={"archiviata": "si"}).status_code == 422


def test_cambio_delle_preferenze_ricalcola(tmp_path, conta, monkeypatch):
    from successioni import impostazioni as IMP
    sv = _sv(tmp_path)
    _pratica(sv, "A")
    C.cruscotto(sv, oggi=OGGI)
    conta.clear()
    originale = IMP.preferenze
    monkeypatch.setattr(IMP, "preferenze", lambda *a, **k: {**originale(*a, **k), "visura_blocca": True})
    C.cruscotto(sv, oggi=OGGI)
    assert len(conta) == 1


def _al_file(tmp_path):
    sv, pid = pratica_con_allegati(tmp_path)
    v = C.cruscotto(sv, oggi=OGGI)["pratiche"][0]
    assert v["tappe"]["dati"] == "fatto" and v["tappe"]["file"] in ("corrente", "problema"), v["tappe"]
    return sv, pid


def test_errore_passeggero_non_si_salva(tmp_path, conta, monkeypatch):
    sv, pid = _al_file(tmp_path)
    conta.clear()
    originale = C.motivi_file

    def occupato(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(C, "motivi_file", occupato)
    sv.aggiorna(pid, sv.leggi(pid)["revisione"], [{"op": "set", "sezione": "opzioni", "campi": {"tipo_dichiarazione": "originaria"}}])
    assert "non calcolabile" in C.cruscotto(sv, oggi=OGGI)["pratiche"][0]["azione"]["testo"]
    monkeypatch.setattr(C, "motivi_file", originale)
    conta.clear()
    assert "non calcolabile" not in C.cruscotto(sv, oggi=OGGI)["pratiche"][0]["azione"]["testo"]
    assert conta == [pid]                                    # ricalcolata: lo stato con l'errore non era stato salvato


def test_pratica_eliminata_durante_il_calcolo(tmp_path, monkeypatch):
    sv, pid = _al_file(tmp_path)
    sv.aggiorna(pid, sv.leggi(pid)["revisione"], [{"op": "set", "sezione": "opzioni", "campi": {"tipo_dichiarazione": "originaria"}}])
    calcolata = []
    originale_stato, originale_leggi = C.stato_pratica, sv.leggi
    monkeypatch.setattr(C, "stato_pratica", lambda *a: (calcolata.append(1), originale_stato(*a))[1])

    def leggi(p_id, *a, **k):
        if calcolata:
            raise NonTrovato("pratica inesistente")
        return originale_leggi(p_id, *a, **k)
    monkeypatch.setattr(sv, "leggi", leggi)
    c = C.cruscotto(sv, oggi=OGGI)
    assert c["totale"] == 1 and c["pratiche"][0]["azione"]["testo"].startswith("Apri la pratica")


def test_voce_con_errore_ha_la_ricerca(tmp_path, monkeypatch):
    sv = _sv(tmp_path)
    _pratica(sv, "A")

    def guasto(*a, **k):
        raise RuntimeError("guasto")
    monkeypatch.setattr(sv, "quadri", guasto)
    v = C.cruscotto(sv, oggi=OGGI)["pratiche"][0]
    assert v["errore"] and "rossi" in v["cerca"]


def test_archiviate_non_contano_fra_le_altre_da_lavorare(tmp_path):
    sv = _sv(tmp_path)
    a, b = _pratica(sv, "A"), _pratica(sv, "B")
    sv.archivia_pratica(b)
    c = C.cruscotto(sv, oggi=OGGI, limite=1)
    assert c["altre"] == 1 and c["altre_da_lavorare"] == 0


def test_tabelle_tolte_da_un_altro_processo_si_ricreano(tmp_path):
    """Come dopo il ripristino di una copia 0.5 fatto da un altro processo mentre questo e' aperto sulla stessa cartella."""
    sv = _sv(tmp_path)
    pid = _pratica(sv, "A")
    c = sqlite3.connect(sv.arch.db_path)
    c.execute("DROP TABLE stato_pratiche")
    c.execute("DROP TABLE pratiche_archiviate")
    c.commit()
    c.close()
    assert sv.elenca()[0]["id"] == pid
    assert C.cruscotto(sv, oggi=OGGI)["totale"] == 1
    sv.archivia_pratica(pid)
