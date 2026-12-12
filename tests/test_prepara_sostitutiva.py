"""Preparazione della dichiarazione sostitutiva (0.6, 11/12/2026): estremi dalla registrazione, righi EF6 ed EF12 dai righi EF8
ed EF14 del file REALMENTE trasmesso (Fascicolo I pp. PDF 41 e 44), allegati copiati. Dati e invii sintetici: nessun invio
reale, i job dell'invio sono scritti direttamente nell'archivio di prova."""
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent))
from test_correzioni_codex import pratica_con_allegati  # noqa: E402
from successioni.archivio import Archivio  # noqa: E402
from successioni.collegamenti.invio import TIPO_COPIA, TIPO_TENTATIVO, InvioAdattatore  # noqa: E402
from successioni.errori import DatiNonValidi  # noqa: E402
from successioni.servizio import Servizio  # noqa: E402
from successioni.telematico import sostitutiva as SO  # noqa: E402
from successioni.web import crea_app  # noqa: E402

XML = (Path(__file__).parent / "fixture_telematico/controllo_20261101/a10_positivo.xml").read_bytes()   # EF8 2820, EF14 1410
P = "opzioni.telematico.dichiarazione."
REG = {"volume": "88888", "numero": "123456", "anno": "2026", "data_presentazione": "01/10/2026", "fonte": "attestazione «a.pdf»"}


def _pratica(tmp_path, registrazione=REG):
    sv = Servizio(Archivio(tmp_path / "dati"))
    pid = sv.crea_pratica("Successione Rossi", iniziali=[{"op": "upsert", "coll": "persone", "id": "p_defunto1", "campi": {
        "ruolo": "defunto", "cognome": "ROSSI", "nome": "Mario", "data_decesso": "2026-03-14"}}])["pratica_id"]
    note = {"preventivo": {"totale": "100.00"}}
    if registrazione:
        note["registrazione"] = registrazione
    sv.aggiorna(pid, 1, [{"op": "set", "sezione": "note", "campi": note}])
    return sv, pid


def _trasmessa(sv, pid, xml=XML, modalita="manuale", protocollo="26100112345678901"):
    """Copia congelata con un tentativo «trasmesso» (come dopo un invio riuscito), senza alcun trasporto."""
    ad = InvioAdattatore(sv.arch)
    a = ad.deposito.salva_bytes(xml, "dichiarazione.xml", "telematico")
    p = sv.leggi(pid)
    copia, _ = ad.job.crea(TIPO_COPIA, pid, {"manifest": [{"ruolo": "telematico"}], "revisione": p["revisione"],
                                             "impronta_dichiarativa": p["impronta_dichiarativa"]},
                           stato="trasmessa", risultato={"artefatti": [a]})
    t, _ = ad.job.crea(TIPO_TENTATIVO, pid, {"modalita": modalita, "copia_id": copia["job_id"]}, stato="trasmesso",
                       risultato={"protocollo": protocollo})
    ad.job.annota(copia["job_id"], {"tentativi": [t["job_id"]]})
    return t["job_id"]


def _campi(r):
    return {x["campo"]: x for x in r["compilati"]}, {x["campo"]: x["motivo"] for x in r["da_compilare"]}


def test_sostitutiva_dal_file_trasmesso(tmp_path):
    sv, pid = _pratica(tmp_path)
    _trasmessa(sv, pid)
    prima = sv.leggi(pid)
    r = sv.prepara_sostitutiva(pid, "2")
    comp, manca = _campi(r)
    d = sv.leggi(r["pratica_id"])["dati"]
    dich = d["opzioni"]["telematico"]["dichiarazione"]
    assert d["opzioni"]["tipo_dichiarazione"] == "sostitutiva"
    assert {k: dich.get(k) for k in ("codice_sostitutiva", "prima_anno", "prima_volume", "prima_numero",
                                     "ipotecaria_versata", "catastale_versata")} == {
        "codice_sostitutiva": "2", "prima_anno": "2026", "prima_volume": "88888", "prima_numero": "123456",
        "ipotecaria_versata": "2820", "catastale_versata": "1410"}
    assert "successione_versata" not in dich and P + "successione_versata" in manca
    assert "EF8" in comp[P + "ipotecaria_versata"]["fonte"] and "p. PDF 41" in comp[P + "ipotecaria_versata"]["fonte"]
    assert "EF14" in comp[P + "catastale_versata"]["fonte"] and "p. PDF 44" in comp[P + "catastale_versata"]["fonte"]
    assert "attestazione «a.pdf»" in comp[P + "prima_numero"]["fonte"]
    assert r["riferimenti"]["invio"]["protocollo"] == "26100112345678901" and "avviso" not in r["riferimenti"]["invio"]
    assert "pagamento non confermato" in r["riferimenti"]["ricevute"]["avviso"]          # nessuna ricevuta di pagamento
    assert "registrazione" not in d["note"] and "preventivo" not in d["note"]
    assert SO.leggi(d)[1] == []                                     # nessun rilievo sugli estremi o sugli importi
    assert sv.leggi(pid) == prima                                   # la pratica di partenza non cambia


def test_un_invio_simulato_non_vale(tmp_path):
    sv, pid = _pratica(tmp_path)
    _trasmessa(sv, pid, modalita="simulata")
    comp, manca = _campi(sv.prepara_sostitutiva(pid, "1"))
    assert P + "ipotecaria_versata" not in comp and "nessun invio" in manca[P + "ipotecaria_versata"]
    assert "invio" not in sv.prepara_sostitutiva(pid, "1")["riferimenti"]


def test_se_la_trasmessa_era_gia_sostitutiva_gli_importi_si_verificano_a_mano(tmp_path):
    sv, pid = _pratica(tmp_path)
    xml = XML.replace(b"<suc:PrimaDichiarazione>1</suc:PrimaDichiarazione>",
                      b"<suc:DichiarazioneSostitutiva>2</suc:DichiarazioneSostitutiva>")
    assert xml != XML
    _trasmessa(sv, pid, xml=xml)
    comp, manca = _campi(sv.prepara_sostitutiva(pid, "2"))
    assert P + "ipotecaria_versata" not in comp and P + "catastale_versata" not in comp
    assert "TUTTE le dichiarazioni precedenti" in manca[P + "catastale_versata"]


def test_codice_3_senza_imposte_e_codice_non_ammesso(tmp_path):
    sv, pid = _pratica(tmp_path)
    _trasmessa(sv, pid)
    r = sv.prepara_sostitutiva(pid, "3")
    dich = sv.leggi(r["pratica_id"])["dati"]["opzioni"]["telematico"]["dichiarazione"]
    assert "ipotecaria_versata" not in dich and not any("versata" in x["campo"] for x in r["da_compilare"])
    with pytest.raises(DatiNonValidi):
        sv.prepara_sostitutiva(pid, "4")


def test_senza_registrazione_ne_codice_si_dice_cosa_manca(tmp_path):
    sv, pid = _pratica(tmp_path, registrazione=None)
    r = sv.prepara_sostitutiva(pid)
    _, manca = _campi(r)
    assert {P + k for k in ("codice_sostitutiva", "prima_anno", "prima_volume", "prima_numero")} <= set(manca)
    assert r["titolo"] == "Sostitutiva di Successione Rossi"


def test_allegati_copiati_e_indipendenti(tmp_path):
    sv, pid = pratica_con_allegati(tmp_path)
    vecchi = sv.leggi(pid)["dati"]["documenti_ref"]
    assert vecchi
    r = sv.prepara_sostitutiva(pid, "2")
    nuovo = r["pratica_id"]
    with sv.arch.lettura() as c:
        n_vecchi = c.execute("SELECT COUNT(*) FROM allegati WHERE pratica_id=?", (pid,)).fetchone()[0]
        ids_nuovi = {x["id"] for x in c.execute("SELECT id FROM allegati WHERE pratica_id=?", (nuovo,))}
    assert r["allegati_copiati"] == n_vecchi == len(ids_nuovi)
    refs = sv.leggi(nuovo)["dati"]["documenti_ref"]
    assert len(refs) == len(vecchi) and all(x["allegato_id"] in ids_nuovi for x in refs)
    sv.elimina_pratica(pid, sv.leggi(pid)["titolo"], backup=False)
    with sv.arch.lettura() as c:
        percorsi = [x["percorso"] for x in c.execute("SELECT percorso FROM allegati WHERE pratica_id=?", (nuovo,))]
    assert percorsi and all((sv.arch.base / x).exists() for x in percorsi)


def test_rotta_web_e_richiesta_ripetuta(tmp_path):
    sv, pid = _pratica(tmp_path)
    cl = TestClient(crea_app(sv, token="t", ammetti_host_di_prova=True))
    r1 = cl.post(f"/api/pratiche/{pid}/sostitutiva?t=t", json={"codice": "1", "chiave": "sost-1"})
    assert r1.status_code == 200, r1.text
    r2 = cl.post(f"/api/pratiche/{pid}/sostitutiva?t=t", json={"codice": "1", "chiave": "sost-1"}).json()
    assert r2["pratica_id"] == r1.json()["pratica_id"] and r2["ripetuta"]
    assert cl.post(f"/api/pratiche/{pid}/sostitutiva?t=t", json={"codice": "9"}).status_code == 422
    assert cl.post("/api/pratiche/pr_x/sostitutiva?t=t", json={}).status_code == 404


def test_pagamento_negativo_niente_imposte_gia_versate(tmp_path):
    sv, pid = _pratica(tmp_path)
    tid = _trasmessa(sv, pid)
    sv.ricevuta_acquisisci(pid, tid, b"%PDF-1.4 ricevuta sintetica", nome="pagamento.pdf", tipo="pagamento", esito="negativo")
    r = sv.prepara_sostitutiva(pid, "2")
    comp, manca = _campi(r)
    assert P + "ipotecaria_versata" not in comp and "pagamento negativo" in manca[P + "ipotecaria_versata"]
    assert r["riferimenti"]["ricevute"]["pagamento"] == "negativo"


def test_avviso_solo_se_cambiano_i_dati_dichiarati(tmp_path):
    sv, pid = _pratica(tmp_path, registrazione=None)
    _trasmessa(sv, pid)
    # estremi di registrazione acquisiti DOPO l'invio (nuova revisione, solo note): nessun avviso
    sv.aggiorna(pid, sv.leggi(pid)["revisione"], [{"op": "set", "sezione": "note", "campi": {"registrazione": REG}}])
    assert "avviso" not in sv.prepara_sostitutiva(pid, "2")["riferimenti"]["invio"]
    sv.aggiorna(pid, sv.leggi(pid)["revisione"], [{"op": "upsert", "coll": "persone", "id": "p_defunto1",
                                                     "campi": {"nome": "Mariano"}}])
    assert "cambiati dopo l'invio" in sv.prepara_sostitutiva(pid, "2")["riferimenti"]["invio"]["avviso"]
