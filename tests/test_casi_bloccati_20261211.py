"""Casi frequenti che bloccavano il file telematico (revisione «pronto per il mercato», 11/12/2026). Dati SINTETICI.

1. Terreni (EB/EL) con natura diversa da T: Allegato 3 «Codici natura - terreni» (F, EU, C, R, LE, PF, T; XSD
   reg:CodiciNatura_Terreni); per tutte la struttura del rigo e' la stessa. Eccezione: R (fabbricato rurale) senza un valore
   proprio, che richiede regole proprie (annotazioni XSD di QuadroEB, Valore, RedditoDominicale, QuotaValore): spiegata, non
   esportata.
2. Passivita' ripartita con valore quota non intero (es. 10.000 x 1/3): arrotondato al centesimo come i valori quota dei beni
   (QuotaValore e' cm:DatoVP_Type; tolleranza dell'annotazione: 1%, massimo 100 euro). docs/regole/dubbio_arrotondamento.md §8.
3. Prima casa (P, X) su fabbricati tavolari (EM): annotazioni XSD «quadri EC, EM» e Sezione II del quadro EH con i dati del
   quadro EM.

Ogni caso e' accettato dal controllo ufficiale SUC13 2.3.1 eseguito in locale (test java); per la prima casa nel quadro EM il
controllo respinge un immobile del quadro EH diverso da quello del quadro EM (3004/3330), quindi verifica davvero i dati.
"""
from __future__ import annotations

import copy
from decimal import Decimal

import pytest
from lxml import etree

from successioni.telematico.esporta import _Export, esporta_xml
from telematico_casi import PRIMA_CASA_DICH, caso_tavolare, contesto_caso_a10
from test_ef_soli_terreni import solo_terreni
from test_quote_non_intere import caso_tre_eredi_sostitutiva
from test_telematico_controllo import NS, _esegui, _motivo_salto
from test_telematico_prima_casa import CTX

D = "/tm:Messaggio/tm:Contenuto/suc:Fornitura/suc:Dichiarazione"
java = pytest.mark.skipif(_motivo_salto() is not None, reason=_motivo_salto() or "")


def _x(xml: bytes, xp: str) -> list[str]:
    return etree.fromstring(xml).xpath(xp, namespaces=NS)


def _completo(es):
    assert es.completo, ([e.messaggio for e in es.errori], es.non_supportato, [m.messaggio for m in es.quadri_mancanti])
    return es


# ------------------------------------------------------------------------------------------------ 1. natura dei terreni
def terreno(natura: str, tipologia: str, valore: str = "100000") -> dict:
    d = solo_terreni(valore, None, tipologia)
    d["opzioni"]["telematico"]["beni"]["b_terr0001"]["natura"] = natura
    return d


@pytest.mark.parametrize("natura,tipologia", [("C", "3"), ("LE", "1"), ("EU", "1"), ("R", "3"), ("F", "1"), ("PF", "1")])
def test_natura_diversa_da_t_esportata(natura, tipologia):
    es = _completo(esporta_xml(terreno(natura, tipologia), contesto_caso_a10()))
    assert _x(es.xml, D + "/suc:QuadroEB//reg:Natura/text()") == [natura]
    assert not [m for m in es.non_supportato if "natura" in m]


def test_fabbricato_rurale_senza_valore_spiega_il_motivo():
    d = terreno("R", "3")
    del next(b for b in d["beni"] if b["id"] == "b_terr0001")["valore"]
    es = esporta_xml(d, contesto_caso_a10())
    assert es.xml is None
    assert any("fabbricato rurale (natura R) senza un valore proprio" in m for m in es.non_supportato), es.non_supportato
    assert not any("DatoNP_Type" in e.messaggio for e in es.errori)        # nessun messaggio tecnico al suo posto


@java
@pytest.mark.java
@pytest.mark.parametrize("natura,tipologia", [("C", "3"), ("LE", "1"), ("R", "3"), ("EU", "1")])
def test_natura_controllo_ufficiale_locale(tmp_path, natura, tipologia):
    es = _completo(esporta_xml(terreno(natura, tipologia), contesto_caso_a10()))
    stato, dgn, wri, _ = _esegui(es.xml, tmp_path, rapporto=False)
    assert stato == "positivo", (dgn["diagnostici"], wri[:900])


# ------------------------------------------------------------------------------------------------ 2. passivita' in quote
def mutuo(importo: str) -> dict:
    d = caso_tre_eredi_sostitutiva()                 # mutuo ripartito 1/3 fra tre figli
    next(p for p in d["passivita"] if p["id"] == "ps_mutuo01")["importo"] = importo
    return d


def _qv_mutuo(es) -> list[str]:
    return _x(es.xml, D + "/suc:QuadroED//suc:Ripartizione/suc:Quota/suc:QuotaValore/text()")[-3:]


def test_passivita_in_terzi_arrotondata_al_centesimo():
    es = _completo(esporta_xml(mutuo("10000"), CTX))
    assert _qv_mutuo(es) == ["3333,33"] * 3
    avv = [a.messaggio for a in es.avvisi if a.codice == "ARROTONDAMENTO_VALORE_QUOTA" and "passivita" in a.messaggio]
    assert len(avv) == 1 and "10000 x 1/3 = 3333,33" in avv[0], avv                 # un solo avviso per passivita'
    assert not any("non intero" in m for m in es.non_supportato)


def test_passivita_esatta_senza_avviso():
    es = _completo(esporta_xml(mutuo("30000"), CTX))
    assert _qv_mutuo(es) == ["10000,00"] * 3
    assert not [a for a in es.avvisi if a.codice == "ARROTONDAMENTO_VALORE_QUOTA" and "passivita" in a.messaggio]


class _Finto:
    """Quanto basta di _Export per la ripartizione di una passivita' fra sette soggetti."""

    def __init__(self, n: int):
        self.d = {"opzioni": {"telematico": {}}}
        self.pos_ea = {f"p{i}": (1, i + 1) for i in range(n)}
        self.quote_legge, self.quota_passivo, self.errori, self.avvisi = None, {}, [], []

    def usa(self, *a):
        pass

    def err(self, codice, percorso, messaggio, fonte):
        self.errori.append((codice, messaggio))

    def avv(self, codice, percorso, messaggio, fonte):
        self.avvisi.append((codice, messaggio))


def test_scostamento_oltre_la_tolleranza_bloccato_con_motivo():
    """1 euro fra sette soggetti a 1/7: 0,14 x 7 = 0,98, scostamento del 2% (tolleranza 1%)."""
    x = _Finto(7)
    p = {"id": "ps_x", "ripartizione": [{"persona_id": f"p{i}", "quota": "1/7"} for i in range(7)]}
    assert _Export.ripartizione_ed(x, p, "1", "1", "passivita[ps_x]", "QuadroED/Modulo/Passivita") is None
    assert x.errori and x.errori[0][0] == "REGOLA_QUOTA_VALORE" and "0,98" in x.errori[0][1]
    x = _Finto(7)
    out = _Export.ripartizione_ed(x, dict(p, id="ps_y"), "1", "700", "passivita[ps_y]", "QuadroED/Modulo/Passivita")
    assert out and [r["Quota"]["QuotaValore"] for r in out["Ripartizione"]] == ["100,00"] * 7 and not x.errori


@java
@pytest.mark.java
@pytest.mark.parametrize("importo", ["10000", "10001", "7"])
def test_passivita_controllo_ufficiale_locale(tmp_path, importo):
    es = _completo(esporta_xml(mutuo(importo), CTX))
    stato, dgn, wri, _ = _esegui(es.xml, tmp_path, rapporto=False)
    assert stato == "positivo", (dgn["diagnostici"], wri[:900])


# ------------------------------------------------------------------------------------------------ 3. prima casa nel quadro EM
def prima_casa_em(pertinenza: bool = False) -> dict:
    d = caso_tavolare()                                  # fabbricato A/2 a Bolzano (EM) devoluto a Anna e Luca per meta'
    tel = d["opzioni"]["telematico"]
    tel.setdefault("devoluzioni", {})["d_fabbtanna"] = {"agevolazioni": "P"}
    tel["dichiarazione"]["prima_casa"] = dict(PRIMA_CASA_DICH)
    if pertinenza:
        b = copy.deepcopy(next(x for x in d["beni"] if x["id"] == "b_fabbtav1"))
        b.update(id="b_garatav", subalterno="3", categoria="C/6", rendita="80.00", valore="15000", consistenza="18",
                 partita_tavolare="5679")
        d["beni"].append(b)
        for pid, suf in (("p_anna0001", "anna"), ("p_luca0001", "luca")):
            d["devoluzioni"].append({"id": f"d_garat{suf}", "_origine": {}, "bene_id": "b_garatav", "persona_id": pid,
                                     "quota": {"num": 1, "den": 2}, "diritto": "1"})
        tel["devoluzioni"]["d_garatanna"] = {"agevolazioni": "X"}
    return d


@pytest.mark.parametrize("pertinenza,ef4", [(False, ["1", "90000", "200"]), (True, ["1", "105000", "200"])])
def test_prima_casa_nel_quadro_em(pertinenza, ef4):
    es = _completo(esporta_xml(prima_casa_em(pertinenza), contesto_caso_a10()))
    sez = D + "/suc:QuadroEH//suc:SezioneII_AgevPrimaCasa"
    assert _x(es.xml, sez + "/suc:ImmobilePrincipale/suc:Luogo/suc:CodiceComune/text()") == ["A952"]
    assert _x(es.xml, sez + "/suc:ImmobilePrincipale/suc:DatiCatastali/reg:Particella/text()") == ["400"]
    assert len(_x(es.xml, sez + "/suc:Pertinenza")) == (1 if pertinenza else 0)
    assert _x(es.xml, D + "/suc:QuadroEF/suc:SezioneI_ImpostaIpotecaria/suc:PrimaCasa/*/text()") == ef4
    assert _x(es.xml, D + "/suc:QuadroEM//suc:Agevolazioni/text()") == (["P", "X"] if pertinenza else ["P"])


def test_menu_propone_la_prima_casa_anche_nel_quadro_em():
    from successioni import schema as S
    from successioni.quote_griglia import _quadri_per_codice
    for c in ("P", "X", "Z"):
        assert S.QUADRI_AGEVOLAZIONI[c] == ("EC", "EM") and _quadri_per_codice()[c] == ("EC", "EM")


@java
@pytest.mark.java
@pytest.mark.parametrize("pertinenza", [False, True])
def test_prima_casa_em_controllo_ufficiale_locale(tmp_path, pertinenza):
    es = _completo(esporta_xml(prima_casa_em(pertinenza), contesto_caso_a10()))
    stato, dgn, wri, _ = _esegui(es.xml, tmp_path, rapporto=False)
    assert stato == "positivo", (dgn["diagnostici"], wri[:900])


@java
@pytest.mark.java
def test_prima_casa_em_controllo_respinge_immobile_diverso(tmp_path):
    """Riprova che il controllo confronta il quadro EH con il quadro EM: particella 401 invece di 400 -> scarto."""
    xml = _completo(esporta_xml(prima_casa_em(), contesto_caso_a10())).xml.decode("utf-8")
    i, j = xml.index("<suc:ImmobilePrincipale>"), xml.index("</suc:ImmobilePrincipale>")
    alterato = xml[i:j].replace("<reg:Particella>400<", "<reg:Particella>401<")
    stato, dgn, _, _ = _esegui((xml[:i] + alterato + xml[j:]).encode("utf-8"), tmp_path, rapporto=False)
    assert stato == "negativo" and {"3004", "3330"} <= {x["codice"] for x in dgn["diagnostici"]}, dgn["diagnostici"]
