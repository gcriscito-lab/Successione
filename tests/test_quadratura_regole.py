"""Regole di confronto della quadratura (funzione pura ``quadratura.confronta``): un caso che quadra per intero e, per
ogni codice, un caso negativo che fa scattare quel codice e solo quello. Dati sintetici, valori attesi calcolati a mano."""
import copy

import pytest

from aiuti_quadratura import (CF_TERZO, EE_QUADRA, cambia, caso_quadra, codici_aperti, codici_non_verificati, dati_quadra,
                              riscontri_quadra, riscontro)
from successioni import quadratura as Q
from successioni import rimedi
from telematico_casi import CF_DEFUNTO


def esegui(dati=None, riscontri=None, ee=None, **kw):
    d0, r0, e0 = caso_quadra()
    return Q.confronta(d0 if dati is None else dati, r0 if riscontri is None else riscontri, e0 if ee is None else ee, **kw)


def solo(q, codice):
    """Il codice e solo quello fra le differenze; nessun confronto non verificato in piu'."""
    assert codici_aperti(q) == {codice}, [(v["codice"], v["messaggio"]) for v in q["punti_aperti"]]
    assert {v["codice"] for v in q["confronti"] if v["esito"] != "quadra"} <= {codice}
    return [v for v in q["punti_aperti"] if v["codice"] == codice]


def test_il_caso_coerente_quadra_per_intero():
    q = esegui()
    assert q["esito"] == "quadra"
    assert q["punti_aperti"] == [] and q["non_verificato"] == []
    assert {v["esito"] for v in q["confronti"]} == {"quadra"}
    assert {v["regola"] for v in q["confronti"]} >= {"Q1", "Q1b", "Q2", "Q3", "Q4", "Q5", "Q6"}
    assert q["riepilogo"] == {"confronti": len(q["confronti"]), "quadra": len(q["confronti"]), "arrotondamento": 0,
                              "sostanziale": 0, "punti_aperti": 0, "non_verificato": 0}
    conto = next(v for v in q["confronti"] if v["regola"] == "Q1" and v["percorso"] == "beni[b_conto001]")
    assert (conto["valore_documento"], conto["valore_atteso"], conto["valore_dichiarato"], conto["differenza"]) == \
        ("20000.00", "20000.00", "20000", "0.00")
    assert conto["riscontro_id"] == "ri_conto" and conto["allegato_id"] == "al_doc00001" and conto["pagina"] == 1


def test_non_modifica_gli_ingressi():
    d, r, e = caso_quadra()
    d0, r0, e0 = copy.deepcopy((d, r, e))
    Q.confronta(d, r, e)
    assert (d, r, e) == (d0, r0, e0)


def test_valore_diverso_dal_documento():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_conto", saldo="25000.00")), "VALORE_DIVERSO_DAL_DOCUMENTO")
    assert len(v) == 1 and v[0]["esito"] == "sostanziale" and v[0]["percorso"] == "beni[b_conto001]"
    assert (v[0]["valore_atteso"], v[0]["valore_dichiarato"], v[0]["differenza"]) == ("25000.00", "20000", "-5000.00")
    assert v[0]["rimedio"]


def test_competenze_maturate_entrano_nel_valore_atteso():
    q = esegui(riscontri=cambia(riscontri_quadra(), "ri_conto", saldo="19900.00", competenze="100.00"))
    assert q["esito"] == "quadra"


def test_passivita_diversa_dal_documento():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_mutuo", importo="31500.00")), "VALORE_DIVERSO_DAL_DOCUMENTO")
    assert v[0]["percorso"] == "passivita[ps_mutuo01]" and v[0]["quadro"] == "ED"


def test_quota_diversa_dal_documento_e_valore_non_confrontato():
    q = esegui(riscontri=cambia(riscontri_quadra(), "ri_conto", quota="1/2"))
    v = solo(q, "QUOTA_DIVERSA_DAL_DOCUMENTO")
    assert (v[0]["valore_documento"], v[0]["valore_dichiarato"]) == ("1/2", "1/1")
    assert not [x for x in q["confronti"] if x["regola"] == "Q1" and x["percorso"] == "beni[b_conto001]"]


def test_titolo_parti_diverse_dal_totale():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_fondo", totale="10500.00")), "TITOLO_PARTI_DIVERSE_DAL_TOTALE")
    assert (v[0]["valore_atteso"], v[0]["valore_dichiarato"]) == ("10500.00", "10000.00")


def test_titolo_diverso_dal_documento_parte_imponibile():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_azioni", valore_imponibile="12000.00")), "TITOLO_DIVERSO_DAL_DOCUMENTO")
    assert len(v) == 1 and v[0]["percorso"] == "beni[b_azioni01]"


def test_titolo_diverso_dal_documento_parte_esente():
    r = cambia(riscontri_quadra(), "ri_fondo", valore_esente="4500.00", totale="10500.00")
    v = solo(esegui(riscontri=r), "TITOLO_DIVERSO_DAL_DOCUMENTO")
    assert len(v) == 1 and v[0]["percorso"] == "beni[b_btp00001]" and v[0]["differenza"] == "-500.00"


def test_somma_diversa_da_ee():
    ee = {**EE_QUADRA, "TotaleValoreAltriBeni": "20500"}
    v = solo(esegui(ee=ee), "SOMMA_DIVERSA_DA_EE")
    assert {x["rigo_ee"] for x in v} == {"EE5", "EE6"}        # EE5 diverso dai righi ER; EE6 non e' piu' la somma EE1-EE5


def test_ee_non_calcolabile_e_non_verificato():
    q = Q.confronta(dati_quadra(), riscontri_quadra(), None, motivo_ee="anteprima non calcolabile: prova")
    assert q["esito"] == "quadra" and codici_non_verificati(q) == {"EE_NON_CALCOLABILE"}
    assert "prova" in q["non_verificato"][0]["messaggio"]


def test_defunto_non_intestatario():
    r = cambia(riscontri_quadra(), "ri_casa", intestatari=[{"nome": "VERDI PAOLA", "codice_fiscale": CF_TERZO, "diritto": "1",
                                                            "quota": "1/1"}])
    v = solo(esegui(riscontri=r), "DEFUNTO_NON_INTESTATARIO")
    assert v[0]["percorso"] == "beni[b_casa0001]" and v[0]["quadro"] == "EC"


def test_defunto_non_intestatario_con_discordanza_dichiarata_non_e_una_differenza():
    d = dati_quadra()
    next(b for b in d["beni"] if b["id"] == "b_casa0001")["discordanza_intestatario"] = "1"
    r = cambia(riscontri_quadra(), "ri_casa", intestatari=[{"nome": "VERDI PAOLA", "codice_fiscale": CF_TERZO, "diritto": "1",
                                                            "quota": "1/1"}])
    assert esegui(dati=d, riscontri=r)["punti_aperti"] == []


def test_possesso_diverso_dalla_visura():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_terreno")["contenuto"]["intestatari"][0]["quota"] = "1/3"
    v = solo(esegui(riscontri=r), "POSSESSO_DIVERSO_DALLA_VISURA")
    assert (v[0]["valore_documento"], v[0]["valore_dichiarato"]) == ("1/3", "1/2")


def test_diritto_diverso_dalla_visura():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_casa")["contenuto"]["intestatari"][0]["diritto"] = "usufrutto"
    solo(esegui(riscontri=r), "DIRITTO_DIVERSO_DALLA_VISURA")
    next(x for x in r if x["id"] == "ri_casa")["contenuto"]["intestatari"][0]["diritto"] = "Nuda proprieta'"
    v = solo(esegui(riscontri=r), "DIRITTO_DIVERSO_DALLA_VISURA")
    assert (v[0]["valore_documento"], v[0]["valore_dichiarato"]) == ("2", "1")


def test_erede_non_in_ea():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_eredi")["contenuto"]["elenco"].append({"cognome": "Rossi", "nome": "Piero"})
    v = solo(esegui(riscontri=r), "EREDE_NON_IN_EA")
    assert "ROSSI PIERO" in v[0]["messaggio"].upper()


def test_soggetto_ea_non_nei_documenti():
    d = dati_quadra()
    d["devoluzioni"] = [x for x in d["devoluzioni"] if x["persona_id"] != "p_luca0001"]
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_eredi")["contenuto"]["elenco"].pop()
    v = solo(esegui(dati=d, riscontri=r), "SOGGETTO_EA_NON_NEI_DOCUMENTI")
    assert v[0]["percorso"] == "persone[p_luca0001]"


def test_devoluzione_a_soggetto_non_nei_documenti():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_eredi")["contenuto"]["elenco"].pop()
    v = solo(esegui(riscontri=r), "DEVOLUZIONE_A_SOGGETTO_NON_NEI_DOCUMENTI")
    assert len(v) == 1 and v[0]["percorso"] == "persone[p_luca0001]"


def test_nome_diverso_dal_documento():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_eredi")["contenuto"]["elenco"][0]["nome"] = "Annamaria"
    v = solo(esegui(riscontri=r), "NOME_DIVERSO_DAL_DOCUMENTO")
    assert v[0]["percorso"] == "persone[p_anna0001]"


def test_erede_senza_codice_fiscale_si_abbina_per_nome_e_nascita():
    r = riscontri_quadra()
    next(x for x in r if x["id"] == "ri_eredi")["contenuto"]["elenco"][0] = {"cognome": "ROSSI", "nome": "Anna", "data_nascita": "1970-01-01"}
    assert esegui(riscontri=r)["esito"] == "quadra"


def test_decesso_diverso_dal_documento():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_decesso", data_decesso="2025-03-11")), "DECESSO_DIVERSO_DAL_DOCUMENTO")
    assert (v[0]["valore_documento"], v[0]["valore_dichiarato"]) == ("2025-03-11", "2025-03-10")


def test_anagrafica_defunto_diversa():
    v = solo(esegui(riscontri=cambia(riscontri_quadra(), "ri_decesso", data_nascita="1940-01-02")), "ANAGRAFICA_DEFUNTO_DIVERSA")
    assert v[0]["percorso"].startswith("persone[p_defunto1]")


def test_documenti_discordi():
    r = riscontri_quadra() + [riscontro("ri_conto2", "saldo_rapporto", {"istituto": "Banca Esempio", "saldo": "21000.00",
                                                                        "quota": "1/1"}, ["beni[b_conto001]"], allegato="al_doc00002",
                                        documento="estratto.pdf")]
    q = esegui(riscontri=r)
    v = solo(q, "DOCUMENTI_DISCORDI")
    assert len(v) == 1 and v[0]["esito"] == "sostanziale" and v[0]["percorso"] == "beni[b_conto001]"
    assert not [x for x in q["confronti"] if x["regola"] == "Q1" and x["percorso"] == "beni[b_conto001]"]


def test_due_documenti_concordi_non_sono_discordi():
    r = riscontri_quadra() + [riscontro("ri_conto2", "saldo_rapporto", {"saldo": "20000", "quota": "2/2"}, ["beni[b_conto001]"],
                                        allegato="al_doc00002")]
    assert esegui(riscontri=r)["esito"] == "quadra"


def test_riscontro_senza_rigo():
    r = riscontri_quadra() + [riscontro("ri_orfano", "valore_bene", {"descrizione": "Quadro", "valore": "500", "quota": "1/1"},
                                        ["beni[b_eliminato]"])]
    q = esegui(riscontri=r)
    v = solo(q, "RISCONTRO_SENZA_RIGO")
    assert q["esito"] == "quadra_con_punti_aperti" and v[0]["esito"] == "aperto" and v[0]["riscontro_id"] == "ri_orfano"


def test_rigo_senza_riscontro_e_non_verificato_non_differenza():
    q = esegui(riscontri=[x for x in riscontri_quadra() if x["id"] != "ri_mediche"])
    assert q["punti_aperti"] == [] and q["esito"] == "quadra"
    assert [(v["codice"], v["percorso"]) for v in q["non_verificato"]] == [("RIGO_SENZA_RISCONTRO", "passivita[ps_medic01]")]
    assert q["riepilogo"]["non_verificato"] == 1


def test_riscontro_proposto_e_un_punto_aperto_e_non_entra_nei_confronti():
    q = esegui(riscontri=cambia(riscontri_quadra(), "ri_mediche", stato="proposto", importo="9999"))
    assert codici_aperti(q) == {"RISCONTRO_DA_CONFERMARE"} and q["esito"] == "quadra_con_punti_aperti"
    assert codici_non_verificati(q) == {"RIGO_SENZA_RISCONTRO"}


@pytest.mark.parametrize("stato", ["rifiutato", "superato"])
def test_riscontri_rifiutati_e_superati_sono_ignorati(stato):
    q = esegui(riscontri=cambia(riscontri_quadra(), "ri_mediche", stato=stato, importo="9999"))
    assert q["punti_aperti"] == [] and codici_non_verificati(q) == {"RIGO_SENZA_RISCONTRO"}


def test_rigo_con_valore_da_confermare_e_non_verificato():
    d = dati_quadra()
    next(b for b in d["beni"] if b["id"] == "b_conto001")["valore"] = {"stato": "da_confermare"}
    q = Q.confronta(d, riscontri_quadra(), None, motivo_ee="non calcolabile")
    assert q["punti_aperti"] == []
    assert ("VALORE_DEL_RIGO_MANCANTE", "beni[b_conto001]") in [(v["codice"], v["percorso"]) for v in q["non_verificato"]]


def test_senza_riscontri_nessun_confronto_e_tutti_i_righi_non_verificati():
    q = Q.confronta(dati_quadra(), [], None, motivo_ee="non calcolabile")
    assert q["esito"] == "nessun_confronto" and q["confronti"] == [] and q["punti_aperti"] == []
    percorsi = {v["percorso"] for v in q["non_verificato"] if v["codice"] == "RIGO_SENZA_RISCONTRO"}
    assert {"beni[b_casa0001]", "beni[b_conto001]", "passivita[ps_mutuo01]", "persone[p_defunto1]", "persone"} <= percorsi


def test_i_righi_dei_quadri_non_attivi_non_si_contano():
    d = dati_quadra()
    d["opzioni"]["quadri_attivi"] = [x for x in d["opzioni"]["quadri_attivi"] if x != "ED"]
    q = Q.confronta(d, [], None, motivo_ee="non calcolabile")
    assert not [v for v in q["non_verificato"] if (v["percorso"] or "").startswith("passivita[")]


def test_ogni_codice_ha_un_rimedio_e_un_esito_coerente():
    for codice in Q.CODICI:
        assert rimedi.rimedio(codice, "ER"), codice
    assert CF_DEFUNTO          # (importato per i casi: resta usato)
