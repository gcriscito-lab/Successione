"""Registro delle fonti: proposta, conferma, rifiuto, «da riconfermare» quando il valore cambia, documenti di lavoro, testo."""
import pytest

from aiuti_fonti import SALDO, documento, pdf_senza_testo, pratica
from successioni.errori import ChiaveRiutilizzata, DatiNonValidi, NonTrovato
from successioni import fonti as F
from telematico_casi import caso_completo

P_VALORE = "beni[b_conto001].valore"


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))
    monkeypatch.delenv("SUCCESSIONI_TESSERACT", raising=False)


@pytest.fixture
def caso(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    return s, pid, documento(s, pid, tmp_path)


def fonte(aid, percorso=P_VALORE, pagina=2, estratto=SALDO):
    return {"percorso": percorso, "allegato_id": aid, "pagina": pagina, "estratto": estratto}


def stato(s, pid, percorso=P_VALORE):
    return s.fonti_pratica(pid)["campi"][percorso]["stato"]


def test_proposta_di_claude_poi_conferma_del_professionista(caso):
    s, pid, aid = caso
    assert stato(s, pid) == "senza_fonte"
    r = s.proponi_fonti(pid, [fonte(aid)], autore="assistente", canale="mcp", chiave="k1")
    assert r["fonti"][0]["stato"] == "proposta" and r["fonti"][0]["estratto_trovato"] is True
    assert s.proponi_fonti(pid, [fonte(aid)], autore="assistente", canale="mcp", chiave="k1")["ripetuta"] is True
    with pytest.raises(ChiaveRiutilizzata):
        s.proponi_fonti(pid, [fonte(aid, pagina=1)], autore="assistente", canale="mcp", chiave="k1")
    assert stato(s, pid) == "proposta"
    f = s.fonti_pratica(pid)
    assert len(f["fonti"]) == 1 and f["da_confermare"][0]["percorso"] == P_VALORE
    with pytest.raises(DatiNonValidi):                       # Claude non conferma e non rifiuta
        s.conferma_fonti(pid, [r["fonti"][0]["fonte_id"]], canale="mcp")
    with pytest.raises(DatiNonValidi):
        s.rifiuta_fonti(pid, [r["fonti"][0]["fonte_id"]], canale="mcp")
    with pytest.raises(DatiNonValidi):
        s.conferma_fonti_quadro(pid, "ER", canale="mcp")
    s.conferma_fonti(pid, [r["fonti"][0]["fonte_id"]], autore="dott. Prova")
    v = s.fonti_pratica(pid)["fonti"][0]
    assert v["stato"] == "confermata" and v["confermata_da"] == "dott. Prova" and v["confermata_il"]
    assert v["autore"] == "assistente" and v["documento"] == "lettera_banca.pdf" and v["pagina"] == 2
    assert not s.fonti_pratica(pid)["da_confermare"]


def test_valore_cambiato_dopo_la_conferma_diventa_da_riconfermare(caso):
    s, pid, aid = caso
    s.proponi_fonti(pid, [fonte(aid)])                       # dall'interfaccia nasce confermata
    assert stato(s, pid) == "confermata"
    vecchio = s.leggi(pid)["dati"]["beni"][2]["valore"]
    s.aggiorna(pid, 1, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "99999.00"}}])
    assert stato(s, pid) == "da_riconfermare"
    f = s.fonti_pratica(pid)
    assert f["da_confermare"][0]["stato"] == "da_riconfermare" and f["riepilogo"]["da_riconfermare"] == 1
    s.aggiorna(pid, 2, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": vecchio}}])
    assert stato(s, pid) == "confermata"                    # il valore e' tornato quello confermato
    s.aggiorna(pid, 3, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "99999.00"}}])
    s.conferma_fonti(pid, [f["fonti"][0]["id"]])
    assert stato(s, pid) == "confermata"
    s.ripristina_revisione(pid, 4, 1)                        # anche un ripristino cambia il valore
    assert stato(s, pid) == "da_riconfermare"


def test_piu_fonti_per_dato_e_fonte_superata(caso, tmp_path):
    s, pid, aid = caso
    altro = documento(s, pid, tmp_path, "estratto_conto.pdf", ("Estratto conto sintetico", "saldo 20.000,00"))
    s.proponi_fonti(pid, [fonte(aid), fonte(altro, estratto="saldo 20.000,00")])
    assert [v["stato"] for v in s.fonti_pratica(pid)["fonti"]] == ["confermata", "confermata"]
    s.aggiorna(pid, 1, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "20000.00"},
                         "fonti": {"valore": {"allegato_id": altro, "pagina": 2, "estratto": "saldo 20.000,00"}}}])
    stati = [v["stato"] for v in s.fonti_pratica(pid)["fonti"]]
    assert stati == ["superata", "superata", "confermata"] and stato(s, pid) == "confermata"


def test_rifiutata_resta_nel_registro_e_non_conta(caso):
    s, pid, aid = caso
    r = s.proponi_fonti(pid, [fonte(aid)], autore="assistente", canale="mcp")
    s.rifiuta_fonti(pid, [r["fonti"][0]["fonte_id"]])
    assert stato(s, pid) == "senza_fonte"
    assert s.fonti_pratica(pid, stato="rifiutata")["fonti"][0]["stato"] == "rifiutata"
    assert s.conferma_fonti(pid, [r["fonti"][0]["fonte_id"]])["saltate"]


def test_fonte_di_riga_e_conferma_di_gruppo_per_quadro(caso):
    s, pid, aid = caso
    s.proponi_fonti(pid, [fonte(aid, "beni[b_casa0001]", 1, ""), fonte(aid, "beni[b_terr0001].foglio", 1, "")],
                    autore="assistente", canale="mcp")
    f = s.fonti_pratica(pid)
    assert f["campi"]["beni[b_casa0001].foglio"] == {"stato": "proposta", "di_riga": True}
    assert f["campi"]["beni[b_terr0001].foglio"] == {"stato": "proposta", "di_riga": False}
    q_casa = next(v["quadro"] for v in f["fonti"] if v["percorso"] == "beni[b_casa0001]")
    r = s.conferma_fonti_quadro(pid, q_casa)
    assert len(r["fonti"]) == 1
    f = s.fonti_pratica(pid)
    assert f["campi"]["beni[b_casa0001].foglio"]["stato"] == "confermata"
    assert f["campi"]["beni[b_terr0001].foglio"]["stato"] == "proposta"
    assert f["per_quadro"][q_casa]["senza_fonte"] == 0


def test_aggiorna_con_fonte_e_senza(caso):
    s, pid, aid = caso
    r = s.aggiorna(pid, 1, [{"op": "upsert", "coll": "passivita", "campi": {"descrizione": "Spese funerarie", "importo": "1000.00", "tipo": "12"},
                             "fonti": {"importo": {"allegato_id": aid, "pagina": 1, "estratto": "fattura"}, "*": {"allegato_id": aid, "pagina": 1, "estratto": ""}}}],
                   autore="assistente", canale="mcp", chiave="agg-1")
    assert [x["stato"] for x in r["fonti"]] == ["proposta", "proposta"]
    assert r["fonti"][0]["percorso"].startswith("passivita[ps_") and r["fonti"][0]["percorso"].endswith(".importo")
    assert s.aggiorna(pid, 1, [{"op": "upsert", "coll": "passivita", "campi": {"descrizione": "Spese funerarie", "importo": "1000.00", "tipo": "12"},
                                "fonti": {"importo": {"allegato_id": aid, "pagina": 1, "estratto": "fattura"}, "*": {"allegato_id": aid, "pagina": 1, "estratto": ""}}}],
                      autore="assistente", canale="mcp", chiave="agg-1")["ripetuta"] is True
    assert len(s.fonti_pratica(pid)["fonti"]) == 2
    r2 = s.aggiorna(pid, 2, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "5.00"}}], canale="mcp")
    assert "fonti" not in r2 and stato(s, pid) == "senza_fonte"          # senza fonte la modifica resta valida
    r3 = s.aggiorna(pid, 3, [{"op": "set", "sezione": "opzioni", "campi": {"prova_fonte": "x"},
                              "fonti": {"prova_fonte": {"allegato_id": aid, "pagina": 1, "estratto": ""}}}])
    assert r3["fonti"][0]["percorso"] == "opzioni.prova_fonte" and r3["fonti"][0]["stato"] == "confermata"


def test_fonte_non_valida_non_applica_nemmeno_la_modifica(caso):
    s, pid, aid = caso
    for cattiva in ({"allegato_id": "al_inesistente", "pagina": 1, "estratto": ""}, {"allegato_id": aid, "pagina": 9, "estratto": ""},
                    {"allegato_id": aid, "pagina": 0, "estratto": ""}, {"allegato_id": aid, "pagina": 1, "estratto": "x" * 301}):
        with pytest.raises((DatiNonValidi, NonTrovato)):
            s.aggiorna(pid, 1, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "7.00"}, "fonti": {"valore": cattiva}}])
    with pytest.raises(DatiNonValidi):
        s.aggiorna(pid, 1, [{"op": "upsert", "coll": "beni", "id": "b_conto001", "campi": {"valore": "7.00"},
                             "fonti": {"campo_assente": {"allegato_id": aid, "pagina": 1, "estratto": ""}}}])
    with pytest.raises(DatiNonValidi):
        s.aggiorna(pid, 1, [{"op": "remove", "coll": "beni", "id": "b_conto001", "fonti": {}}])
    assert s.leggi(pid)["revisione"] == 1 and not s.fonti_pratica(pid)["fonti"]
    with pytest.raises(DatiNonValidi):
        s.proponi_fonti(pid, [fonte(aid, "beni[b_nonesiste].valore")])
    altra, pid2 = pratica(caso[0].arch.base.parent, caso_completo, "altra")
    with pytest.raises(NonTrovato):
        altra.proponi_fonti(pid2, [fonte(aid)])


def test_documento_di_un_altra_pratica_rifiutato(caso):
    s, pid, aid = caso
    pid2 = s.crea_pratica("Altra")["pratica_id"]
    s.aggiorna(pid2, 1, [{"op": "upsert", "coll": "persone", "id": "p_altra001", "campi": {"cognome": "Verdi"}}])
    with pytest.raises(DatiNonValidi) as e:
        s.proponi_fonti(pid2, [fonte(aid, "persone[p_altra001].cognome", 1, "")])
    assert "altra pratica" in e.value.messaggio


def test_documenti_di_lavoro_fuori_dal_quadro_eg(caso, tmp_path):
    s, pid, aid = caso
    d = s.documenti_lavoro(pid)
    assert [x["id"] for x in d] == [aid] and d[0]["testo"] == {"pagine": 2, "pagine_con_testo": 2, "stato": "disponibile", "ocr": False}
    assert next(a for a in s.elenca_allegati(pid) if a["id"] == aid)["uso"] == "lavoro"
    with pytest.raises(DatiNonValidi) as e:                  # un documento di lavoro non si collega a un rigo EG
        s.aggiorna(pid, 1, [{"op": "upsert", "coll": "documenti_ref", "campi": {"allegato_id": aid, "tipo_eg": "AltriDocumenti"}}])
    assert e.value.dettagli["errori"][0]["codice"] == "ALLEGATO_DI_LAVORO"
    with pytest.raises(DatiNonValidi):
        s.acquisisci_file(pid, tmp_path / "lettera_banca.pdf", uso="lavoro", tipo_eg="AltriDocumenti")
    with pytest.raises(DatiNonValidi):
        s.acquisisci_file(pid, tmp_path / "lettera_banca.pdf", uso="altro")
    s.imposta_uso_allegato(aid, "eg")
    assert s.documenti_lavoro(pid) == []
    s.aggiorna(pid, 1, [{"op": "upsert", "coll": "documenti_ref", "id": "dr_prova0001", "campi": {"allegato_id": aid, "tipo_eg": "AltriDocumenti"}}])
    with pytest.raises(DatiNonValidi):                       # usato nel quadro EG: non torna di lavoro
        s.imposta_uso_allegato(aid, "lavoro")


def test_documento_citato_non_si_elimina_e_le_fonti_seguono_la_pratica(caso):
    s, pid, aid = caso
    r = s.proponi_fonti(pid, [fonte(aid)], autore="assistente", canale="mcp")
    with pytest.raises(DatiNonValidi) as e:
        s.elimina_allegato(aid)
    assert e.value.dettagli["dati"] == [P_VALORE]
    s.rifiuta_fonti(pid, [r["fonti"][0]["fonte_id"]])
    s.elimina_allegato(aid)                                  # non piu' citato: si elimina con fonti rifiutate e testo
    with s.arch.lettura() as c:
        assert c.execute("SELECT COUNT(*) FROM fonti").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM documenti_pagine").fetchone()[0] == 0


def test_riga_eliminata_e_copia_della_pratica(caso):
    s, pid, aid = caso
    s.proponi_fonti(pid, [fonte(aid, "passivita[ps_inesistente]")]) if False else None
    s.proponi_fonti(pid, [fonte(aid)])
    copia = s.duplica_pratica(pid)["pratica_id"]
    assert s.fonti_pratica(copia)["fonti"] == [] and s.documenti_lavoro(copia) == []
    d = s.leggi(pid)["dati"]
    ops = [{"op": "remove", "coll": "devoluzioni", "id": x["id"]} for x in d["devoluzioni"] if x["bene_id"] == "b_conto001"]
    s.aggiorna(pid, 1, ops + [{"op": "remove", "coll": "beni", "id": "b_conto001"}])
    f = s.fonti_pratica(pid)
    assert f["fonti"][0]["stato"] == "riga_eliminata" and P_VALORE not in f["campi"] and not f["da_confermare"]
    s.elimina_pratica(pid, conferma=s.leggi(pid)["titolo"]) if False else None


def test_testo_per_pagina_e_scansione_senza_ocr(caso, tmp_path):
    s, pid, aid = caso
    t = s.testo_pagina(aid, 2)
    assert t["testo"] == SALDO and t["metodo"] == "testo" and t["pagine"] == 2
    with pytest.raises(NonTrovato):
        s.testo_pagina(aid, 3)
    scan = s.acquisisci_file(pid, pdf_senza_testo(tmp_path / "scansione.pdf", 2), uso="lavoro")["allegato_id"]
    t = s.testo_pagina(scan, 1)
    assert t["testo"] == "" and t["metodo"] == "nessuno" and "non disponibile" in t["avviso"]
    doc = s.testo_documento(scan)
    assert doc["stato"] == "assente" and doc["pagine"] == 2
    r = s.proponi_fonti(pid, [fonte(scan, pagina=2, estratto="letto a mano")])     # citabile anche senza testo
    assert r["fonti"][0]["estratto_trovato"] is None
    r = s.proponi_fonti(pid, [fonte(aid, estratto="parole che nel documento non ci sono")], autore="assistente", canale="mcp")
    assert r["fonti"][0]["estratto_trovato"] is False        # segnalato, non rifiutato


def test_ocr_assente_dichiarato_e_ocr_presente_simulato(caso, tmp_path, monkeypatch):
    from successioni.documenti import testo as T
    s, pid, _ = caso
    scan = s.acquisisci_file(pid, pdf_senza_testo(tmp_path / "scansione.pdf"), uso="lavoro")["allegato_id"]
    monkeypatch.setattr(T, "trova_tesseract", lambda: None)
    assert T.stato_ocr()["disponibile"] is False and s.testo_documento(scan)["ocr_disponibile"] is False
    with pytest.raises(DatiNonValidi) as e:
        s.leggi_testo_ocr(scan)
    assert "OCR non disponibile" in e.value.messaggio
    f = s.proponi_fonti(pid, [fonte(scan, pagina=1, estratto="euro 18.450,00")])["fonti"][0]
    monkeypatch.setattr(T, "ocr", lambda percorso, pagine: {n: "Saldo euro 18.450,00 al decesso" for n in pagine})   # OCR simulato
    r = s.leggi_testo_ocr(scan)
    assert r["lette"] == 1 and r["stato"] == "disponibile" and r["ocr"] is True
    assert s.testo_pagina(scan, 1)["metodo"] == "ocr"
    assert next(v for v in s.fonti_pratica(pid)["fonti"] if v["id"] == f["fonte_id"])["estratto_trovato"] is True


def test_immagini_come_documenti_di_lavoro(caso, tmp_path):
    from PIL import Image
    s, pid, _ = caso
    for nome, formato in (("foto.jpg", "JPEG"), ("foto.png", "PNG"), ("scan.tif", "TIFF")):
        Image.new("RGB", (60, 80), "white").save(tmp_path / nome, formato)
        aid = s.acquisisci_file(pid, tmp_path / nome, uso="lavoro")["allegato_id"]
        assert s.testo_documento(aid)["pagine"] == 1 and s.testo_documento(aid)["tipo"] == "immagine"
        assert s.immagine_pagina(aid, 1)[:8] == b"\x89PNG\r\n\x1a\n"
        s.proponi_fonti(pid, [fonte(aid, pagina=1, estratto="")])


def test_ogni_campo_dichiarato_puo_ricevere_una_fonte(caso):
    """Copertura: ogni campo valorizzato dei quadri compilati accetta una fonte da interfaccia e da MCP e risulta coperto."""
    s, pid, aid = caso
    campi = F.campi_dichiarati(s.leggi(pid)["dati"])
    assert len(campi) > 30 and {c["coll"] for c in campi} >= {"persone", "beni", "devoluzioni"}
    meta = len(campi) // 2
    r1 = s.proponi_fonti(pid, [fonte(aid, c["percorso"], 1, "") for c in campi[:meta]], canale="gui")
    r2 = s.proponi_fonti(pid, [fonte(aid, c["percorso"], 1, "") for c in campi[meta:]], autore="assistente", canale="mcp")
    assert len(r1["fonti"]) + len(r2["fonti"]) == len(campi)
    f = s.fonti_pratica(pid)
    assert f["riepilogo"] == {"dati": len(campi), "confermata": meta, "da_riconfermare": 0, "proposta": len(campi) - meta, "senza_fonte": 0}
    assert f["senza_fonte"] == []
    assert s.quadri(pid)["fonti"]["riepilogo"]["senza_fonte"] == 0


def test_controlli_elencano_i_dati_senza_fonte_senza_cambiare_l_esito(caso):
    s, pid, aid = caso
    q = s.quadri(pid)
    v = s.verifica(pid)
    assert q["esito"] == v["esito"] and q["finalizzabile"] == v["finalizzabile"]
    senza = q["fonti"]["senza_fonte"]
    assert senza and all(x["percorso"] and x["quadro"] and x["campi"] for x in senza)
    assert any(x["riga"] == "beni[b_conto001]" for x in senza)
    assert "fonti" not in v                                  # la verifica della dichiarazione non parla di fonti
