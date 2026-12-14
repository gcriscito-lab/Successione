"""Registro dei riscontri documentali nel Servizio: tipi e campi, controlli, conferma, rifiuto, correzione, collegamento ai
righi, idempotenza, eliminazioni, copia di sicurezza. Dati sintetici."""
import pytest

from aiuti_fonti import SALDO, documento, pratica
from successioni import backup_archivio as BK
from successioni import impostazioni
from successioni.anonimizza import copia_anonima
from successioni.archivio import SCHEMA_VERSIONE, Archivio
from successioni.errori import ChiaveRiutilizzata, DatiNonValidi, NonTrovato
from successioni.integrita import verifica_copia
from successioni.servizio import Servizio
from telematico_casi import CF_DEFUNTO, caso_titoli
from test_allegati_eg import gs_ok


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


@pytest.fixture
def caso(tmp_path):
    s, pid = pratica(tmp_path, caso_titoli)
    return s, pid, documento(s, pid, tmp_path)


def saldo(aid, **kw):
    return {"tipo": "saldo_rapporto", "allegato_id": aid, "pagina": 2, "estratto": SALDO,
            "contenuto": {"istituto": "Banca di prova", "saldo": "20000.00", "quota": "1/1"}, "righe": ["beni[b_conto001]"], **kw}


def conta(s, tabella="riscontri"):
    with s.arch.lettura() as c:
        return c.execute(f"SELECT COUNT(*) FROM {tabella}").fetchone()[0]


def rifiutato(s, pid, voce, pezzo):
    with pytest.raises(DatiNonValidi) as e:
        s.proponi_riscontri(pid, [voce])
    assert pezzo in e.value.messaggio, e.value.messaggio
    assert conta(s) == 0


def test_dal_professionista_nasce_confermato_e_si_rilegge(caso):
    s, pid, aid = caso
    r = s.proponi_riscontri(pid, [saldo(aid)], autore="dott. Prova")
    assert r["revisione"] == 1 and r["riscontri"][0]["stato"] == "confermato" and r["riscontri"][0]["estratto_trovato"] is True
    reg = s.riscontri_pratica(pid)
    v = reg["riscontri"][0]
    assert v["id"] == r["riscontri"][0]["riscontro_id"] and v["tipo"] == "saldo_rapporto" and v["stato"] == "confermato"
    assert v["contenuto"] == {"istituto": "Banca di prova", "saldo": "20000.00", "quota": {"num": 1, "den": 1}}
    assert v["righe"] == [{"percorso": "beni[b_conto001]", "quadro": "ER", "esiste": True, "etichetta": v["righe"][0]["etichetta"]}]
    assert "Conto corrente" in v["righe"][0]["etichetta"]
    assert (v["documento"], v["pagina"], v["estratto"], v["confermato_da"]) == ("lettera_banca.pdf", 2, SALDO, "dott. Prova")
    assert reg["riepilogo"] == {"proposto": 0, "confermato": 1, "rifiutato": 0, "superato": 0}
    assert set(reg["tipi"]) == {"saldo_rapporto", "titolo", "intestazione_immobile", "passivita", "valore_bene", "eredi", "decesso"}
    assert reg["tipi"]["saldo_rapporto"]["obbligatori"] == ["saldo", "quota"] and reg["tipi"]["eredi"]["quadri"] == []


def test_da_claude_nasce_proposto_e_claude_non_conferma_ne_collega(caso):
    s, pid, aid = caso
    r = s.proponi_riscontri(pid, [saldo(aid)], autore="assistente", canale="mcp", chiave="k-1")
    rid = r["riscontri"][0]["riscontro_id"]
    assert r["riscontri"][0]["stato"] == "proposto" and "professionista" in r["nota"]
    for op in (lambda: s.conferma_riscontri(pid, [rid], canale="mcp"), lambda: s.rifiuta_riscontri(pid, [rid], canale="mcp"),
               lambda: s.collega_riscontro(pid, rid, [], canale="mcp"),
               lambda: s.proponi_riscontri(pid, [saldo(aid, sostituisce=rid)], canale="mcp")):
        with pytest.raises(DatiNonValidi):
            op()
    assert s.riscontri_pratica(pid)["riscontri"][0]["stato"] == "proposto"
    assert s.conferma_riscontri(pid, [rid], autore="dott. Prova")["riscontri"] == [rid]
    v = s.riscontri_pratica(pid, stato="confermato")["riscontri"][0]
    assert (v["autore"], v["canale"], v["confermato_da"]) == ("assistente", "mcp", "dott. Prova")
    assert s.riscontri_pratica(pid, stato="proposto")["riscontri"] == []
    assert s.riscontri_pratica(pid, tipo="eredi")["riscontri"] == []


def test_idempotenza_con_la_chiave(caso):
    s, pid, aid = caso
    a = s.proponi_riscontri(pid, [saldo(aid)], canale="mcp", chiave="k-1")
    b = s.proponi_riscontri(pid, [saldo(aid)], canale="mcp", chiave="k-1")
    assert b["ripetuta"] and b["riscontri"] == a["riscontri"] and conta(s) == 1
    with pytest.raises(ChiaveRiutilizzata):
        s.proponi_riscontri(pid, [saldo(aid, pagina=1)], canale="mcp", chiave="k-1")


def test_rifiuto_e_correzione_lasciano_la_traccia(caso):
    s, pid, aid = caso
    r1 = s.proponi_riscontri(pid, [saldo(aid)])["riscontri"][0]["riscontro_id"]
    c = saldo(aid, sostituisce=r1)
    c["contenuto"]["saldo"] = "20500.00"
    r2 = s.proponi_riscontri(pid, [c])["riscontri"][0]["riscontro_id"]
    stati = {v["id"]: v["stato"] for v in s.riscontri_pratica(pid)["riscontri"]}
    assert stati == {r1: "superato", r2: "confermato"}
    assert s.rifiuta_riscontri(pid, [r2])["riscontri"] == [r2]
    assert s.riscontri_pratica(pid)["riepilogo"] == {"proposto": 0, "confermato": 0, "rifiutato": 1, "superato": 1}
    assert s.conferma_riscontri(pid, [r1])["saltate"][0]["riscontro_id"] == r1      # un superato non torna confermato
    with pytest.raises(NonTrovato):
        s.conferma_riscontri(pid, ["ri_inesistente"])


def test_controlli_su_tipo_campi_e_valori(caso):
    s, pid, aid = caso
    rifiutato(s, pid, saldo(aid, tipo="inventato"), "tipo")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "20000.00"}}, "quota")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "20000,00", "quota": "1/1"}}, "saldo")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": 20000.0, "quota": "1/1"}}, "saldo")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "-5", "quota": "1/1"}}, "saldo")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "1", "quota": "3/2"}}, "quota")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "1", "quota": "1/1", "iban": "x"}}, "iban")
    rifiutato(s, pid, {**saldo(aid), "contenuto": {"saldo": "1", "quota": "1/1", "data": "10/03/2025"}}, "data")
    rifiutato(s, pid, {"tipo": "eredi", "allegato_id": aid, "pagina": 1, "contenuto": {"elenco": []}}, "elenco")
    rifiutato(s, pid, {"tipo": "eredi", "allegato_id": aid, "pagina": 1, "contenuto": {"elenco": [{"nome": "Anna"}]}}, "cognome")
    rifiutato(s, pid, {"tipo": "intestazione_immobile", "allegato_id": aid, "pagina": 1, "righe": ["beni[b_casa0001]"],
                       "contenuto": {"intestatari": [{"quota": "1/1"}]}}, "intestatari")
    rifiutato(s, pid, {"tipo": "decesso", "allegato_id": aid, "pagina": 1, "contenuto": {}}, "almeno")


def test_controlli_su_documento_pagina_ed_estratto(caso, tmp_path):
    s, pid, aid = caso
    rifiutato(s, pid, saldo(aid, pagina=9), "pagina")
    rifiutato(s, pid, saldo(aid, pagina=0), "pagina")
    rifiutato(s, pid, saldo(aid, estratto="x" * 301), "estratto")
    pid2 = s.crea_pratica("Altra")["pratica_id"]
    aid2 = documento(s, pid2, tmp_path, nome="altro.pdf")
    rifiutato(s, pid, saldo(aid2), "altra pratica")
    with pytest.raises(NonTrovato):
        s.proponi_riscontri(pid, [saldo("al_inesistente")])
    r = s.proponi_riscontri(pid, [saldo(aid, estratto="parole che non ci sono")])
    assert r["riscontri"][0]["estratto_trovato"] is False


def test_controlli_sui_righi_collegati(caso):
    s, pid, aid = caso
    rifiutato(s, pid, saldo(aid, righe=["beni[b_inesistente]"]), "non esiste")
    rifiutato(s, pid, saldo(aid, righe=["beni[b_casa0001]"]), "quadro")                  # un saldo non si collega a un fabbricato
    rifiutato(s, pid, saldo(aid, righe=["persone[p_anna0001]"]), "rigo")
    rifiutato(s, pid, saldo(aid, righe="beni[b_conto001]"), "righe")
    rifiutato(s, pid, {"tipo": "intestazione_immobile", "allegato_id": aid, "pagina": 1,
                       "righe": ["beni[b_casa0001]", "beni[b_terr0001]"],
                       "contenuto": {"intestatari": [{"codice_fiscale": CF_DEFUNTO, "quota": "1/1"}]}}, "un solo")
    rifiutato(s, pid, {"tipo": "decesso", "allegato_id": aid, "pagina": 1, "righe": ["beni[b_conto001]"],
                       "contenuto": {"data_decesso": "2025-03-10"}}, "non si collega")
    ok = s.proponi_riscontri(pid, [saldo(aid, righe=[]), saldo(aid, righe=["passivita[ps_mutuo01]"]),
                                   {"tipo": "titolo", "allegato_id": aid, "pagina": 1, "righe": ["beni[b_azioni01]", "beni[b_fondo001]"],
                                    "contenuto": {"valore_imponibile": "16000", "quota": {"num": 1, "den": 1}}}])
    assert len(ok["riscontri"]) == 3


def test_collega_riscontro_e_rigo_eliminato(caso):
    s, pid, aid = caso
    rid = s.proponi_riscontri(pid, [saldo(aid, righe=[])])["riscontri"][0]["riscontro_id"]
    with pytest.raises(DatiNonValidi):
        s.collega_riscontro(pid, rid, ["beni[b_casa0001]"])
    assert s.collega_riscontro(pid, rid, ["beni[b_conto001]"])["righe"] == ["beni[b_conto001]"]
    dev = [d["id"] for d in s.leggi(pid)["dati"]["devoluzioni"] if d["bene_id"] == "b_conto001"]
    s.aggiorna(pid, 1, [{"op": "remove", "coll": "devoluzioni", "id": x} for x in dev] + [{"op": "remove", "coll": "beni", "id": "b_conto001"}])
    v = s.riscontri_pratica(pid)["riscontri"][0]
    assert v["stato"] == "confermato" and v["righe"][0]["esiste"] is False and v["righe"][0]["etichetta"] == "riga eliminata"
    assert conta(s) == 1


def test_documento_citato_da_un_riscontro_non_si_elimina_finche_e_citato(caso):
    s, pid, aid = caso
    rid = s.proponi_riscontri(pid, [saldo(aid)])["riscontri"][0]["riscontro_id"]
    with pytest.raises(DatiNonValidi) as e:
        s.elimina_allegato(aid)
    assert "riscontr" in e.value.messaggio
    s.rifiuta_riscontri(pid, [rid])
    s.elimina_allegato(aid)
    assert conta(s) == 0 and s.riscontri_pratica(pid)["riscontri"] == []


def test_eliminare_la_pratica_elimina_i_riscontri(caso):
    s, pid, aid = caso
    s.proponi_riscontri(pid, [saldo(aid)])
    assert s.elimina_pratica(pid, s.leggi(pid)["titolo"])["eliminata"] and conta(s) == 0
    with pytest.raises(NonTrovato):
        s.riscontri_pratica(pid)


def test_copia_di_sicurezza_ripristino_duplicato_e_copia_anonima(caso, tmp_path):
    s, pid, aid = caso
    s.proponi_riscontri(pid, [saldo(aid)], autore="dott. Prova")
    copia = BK.crea(s.arch, "prova")
    verifica_copia(BK.cartella_backup(s.arch) / copia["nome"], SCHEMA_VERSIONE)
    nuovo = Archivio(tmp_path / "ripristinato")
    nuovo.ripristina(copia["percorso"])
    assert Servizio(nuovo).riscontri_pratica(pid)["riscontri"] == s.riscontri_pratica(pid)["riscontri"]
    for altra in (copia_anonima(s, pid)["pratica_id"], s.duplica_pratica(pid)["pratica_id"]):
        assert s.riscontri_pratica(altra)["riscontri"] == []
    assert "riscontri" in " ".join(s.duplica_pratica(pid)["non_copiati"])


@gs_ok
def test_i_riscontri_seguono_il_pdfa_che_sostituisce_l_originale(caso):
    s, pid, aid = caso
    s.proponi_riscontri(pid, [saldo(aid)])
    s.imposta_uso_allegato(aid, "eg")
    s.aggiorna(pid, 1, [{"op": "upsert", "coll": "documenti_ref", "id": "dr_prova0001", "campi": {"allegato_id": aid, "tipo_eg": "AltriDocumenti"}}])
    nuovo = s.prepara_pdfa(aid)["derivato"]["allegato_id"]
    v = s.riscontri_pratica(pid)["riscontri"][0]
    assert v["allegato_id"] == (nuovo if aid not in [a["id"] for a in s.elenca_allegati(pid)] else aid) and v["pagina"] == 2


def test_quadratura_del_servizio_usa_registro_file_e_soglia(caso):
    s, pid, aid = caso
    q = s.quadratura(pid)
    assert q["esito"] == "nessun_confronto" and q["pratica_id"] == pid and q["revisione"] == 1
    assert q["impronta_dichiarativa"] == s.leggi(pid)["impronta_dichiarativa"]
    ee = {v["rigo_ee"]: v for v in q["confronti"] if v["regola"] == "Q3"}
    assert ee["EE1"]["valore_dichiarato"] == "141000" and ee["EE8"]["esito"] == "quadra"       # totali del file, tutti uguali
    assert all(v["esito"] == "quadra" for v in ee.values())
    cattivo = saldo(aid)
    cattivo["contenuto"]["saldo"] = "20000.60"
    s.proponi_riscontri(pid, [cattivo])
    q = s.quadratura(pid)
    v = next(x for x in q["confronti"] if x["regola"] == "Q1")
    assert v["esito"] == "arrotondamento" and v["etichetta"] and v["documento"] == "lettera_banca.pdf" and v["pagina"] == 2
    assert q["soglia_centesimi"] == 100 and q["esito"] == "quadra"
    impostazioni.salva({}, preferenze_nuove={"quadratura_soglia_centesimi": 50})
    q = s.quadratura(pid)
    assert q["soglia_centesimi"] == 50 and q["esito"] == "non_quadra" and q["punti_aperti"][0]["codice"] == "VALORE_DIVERSO_DAL_DOCUMENTO"
    with pytest.raises(DatiNonValidi):
        impostazioni.salva({}, preferenze_nuove={"quadratura_soglia_centesimi": 0})


def test_quadratura_con_file_non_calcolabile_non_fallisce(tmp_path):
    s = Servizio(Archivio(tmp_path / "dati"))
    pid = s.crea_pratica("Vuota")["pratica_id"]
    q = s.quadratura(pid)
    assert q["esito"] == "nessun_confronto" and [v["codice"] for v in q["non_verificato"]] == ["EE_NON_CALCOLABILE"]
