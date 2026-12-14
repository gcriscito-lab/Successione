"""Quadratura: soglie e arrotondamenti. Una differenza sotto la soglia (un euro per importo arrotondato) non e' mai
«sostanziale», qualunque criterio abbia usato chi ha compilato. Dati sintetici, valori calcolati a mano."""
from decimal import Decimal
from fractions import Fraction

import pytest

from aiuti_quadratura import cambia, caso_quadra, dati_quadra, riscontri_quadra
from successioni import quadratura as Q
from successioni.telematico import formati as F
from successioni.telematico import quadri_efgh as EF


def conto(valore_rigo, saldo, quota, soglia=100, quota_rigo=None):
    """Esito del confronto Q1 sul conto corrente: rigo con ``valore_rigo`` e possesso uguale alla quota del documento."""
    d = dati_quadra()
    b = next(x for x in d["beni"] if x["id"] == "b_conto001")
    b["valore"], b["quota_defunto"] = valore_rigo, quota_rigo or quota
    q = Q.confronta(d, cambia(riscontri_quadra(), "ri_conto", saldo=saldo, quota=quota), None, soglia_centesimi=soglia,
                    motivo_ee="non calcolabile")
    return next(v for v in q["confronti"] if v["regola"] == "Q1" and v["percorso"] == "beni[b_conto001]"), q


def test_arrotonda_euro_e_la_regola_dei_righi_ef():
    for cent in range(0, 501):
        d = Decimal(cent) / 100
        assert F.arrotonda_euro(d) == EF.arrotonda_euro(d) == F.arrotonda_euro(Fraction(cent, 100)), cent
    assert (F.arrotonda_euro(Fraction(1, 2)), F.arrotonda_euro(Fraction(49, 100)), F.arrotonda_euro(Fraction(3, 2))) == (1, 0, 2)
    assert F.arrotonda_euro(Fraction(18450370, 300)) == 61501          # 61501,2333...


def test_un_terzo_di_un_saldo_con_i_centesimi():
    # 18450,37 / 3 = 6150,1233...: atteso 6150
    v, q = conto("6150", "18450.37", "1/3")
    assert v["esito"] == "quadra" and v["valore_atteso"] == "6150.12" and q["punti_aperti"] == []
    v, q = conto("6151", "18450.37", "1/3")                         # chi arrotonda sempre per eccesso
    assert v["esito"] == "arrotondamento" and v["codice"] == "VALORE_DIVERSO_DAL_DOCUMENTO" and v["differenza"] == "0.88"
    assert q["punti_aperti"] == [] and q["riepilogo"]["arrotondamento"] == 1 and q["riepilogo"]["sostanziale"] == 0
    assert q["esito"] == "quadra"


def test_troncamento_e_mezzo_euro():
    assert conto("101", "100.50", "1/1")[0]["esito"] == "quadra"            # 50 centesimi: per eccesso
    assert conto("100", "100.50", "1/1")[0]["esito"] == "arrotondamento"    # chi tronca
    assert conto("100", "100.99", "1/1")[0]["esito"] == "arrotondamento"    # troncamento, 99 centesimi sotto
    assert conto("100", "100.49", "1/1")[0]["esito"] == "quadra"


def test_dalla_soglia_in_su_e_sostanziale_e_la_soglia_si_cambia():
    v, q = conto("6149", "18450.37", "1/3")                         # 1,12 sotto
    assert v["esito"] == "sostanziale" and q["esito"] == "non_quadra"
    assert conto("6149", "18450.37", "1/3", soglia=200)[0]["esito"] == "arrotondamento"
    assert conto("102", "101.00", "1/1")[0]["esito"] == "sostanziale"       # esattamente un euro: non e' un arrotondamento
    assert conto("6151", "18450.37", "1/3", soglia=50)[0]["esito"] == "sostanziale"
    assert q["soglia_centesimi"] == 100


def test_quote_equivalenti_sono_uguali():
    v, q = conto("10000", "20000.00", "50/100", quota_rigo={"num": 1, "den": 2})
    assert v["esito"] == "quadra" and not [x for x in q["punti_aperti"] if x["codice"] == "QUOTA_DIVERSA_DAL_DOCUMENTO"]


def test_titolo_su_due_righi_tolleranza_per_ogni_rigo():
    # fondo: imponibile 6000,60 ed esente 4000,60, quota 1/1; righi 6001 e 4001 (attesi 6001 e 4001)
    r = cambia(riscontri_quadra(), "ri_fondo", valore_imponibile="6000.60", valore_esente="4000.60", totale="10001.20")
    d, _, _ = caso_quadra()
    for bid, val in (("b_fondo001", "6001"), ("b_btp00001", "4001")):
        next(x for x in d["beni"] if x["id"] == bid)["valore"] = val
    q = Q.confronta(d, r, None, motivo_ee="non calcolabile")
    assert q["punti_aperti"] == [] and all(v["esito"] == "quadra" for v in q["confronti"] if v["regola"] == "Q2")
    for bid, val in (("b_fondo001", "6000"), ("b_btp00001", "4000")):       # chi tronca entrambe le parti
        next(x for x in d["beni"] if x["id"] == bid)["valore"] = val
    q = Q.confronta(d, r, None, motivo_ee="non calcolabile")
    assert q["punti_aperti"] == [] and q["riepilogo"]["arrotondamento"] == 2 and q["esito"] == "quadra"


def test_un_riscontro_su_due_righi_tollera_un_arrotondamento_per_rigo():
    # un saldo di 1001,00 dichiarato su due righi (500,50 ciascuno arrotondato a 501): somma 1002, atteso 1001
    d = dati_quadra()
    b = next(x for x in d["beni"] if x["id"] == "b_conto001")
    b["valore"] = "501"
    d["beni"].append({**b, "id": "b_conto002"})
    r = cambia(riscontri_quadra(), "ri_conto", saldo="1001.00", righe=["beni[b_conto001]", "beni[b_conto002]"])
    q = Q.confronta(d, r, None, motivo_ee="non calcolabile")
    v = next(x for x in q["confronti"] if x["regola"] == "Q1" and x["riscontro_id"] == "ri_conto")
    assert v["esito"] == "arrotondamento" and v["valore_dichiarato"] == "1002" and q["punti_aperti"] == []


def test_caso_con_soli_arrotondamenti_nessuna_sostanziale():
    d = dati_quadra()
    for bid, val in (("b_conto001", "6151"), ("b_azioni01", "3333")):
        next(x for x in d["beni"] if x["id"] == bid).update(valore=val, quota_defunto="1/3")
    next(x for x in d["passivita"] if x["id"] == "ps_medic01")["importo"] = "667"
    d["opzioni"]["telematico"]["passivita"]["ps_medic01"]["possesso"] = "1/3"
    r = cambia(riscontri_quadra(), "ri_conto", saldo="18450.37", quota="1/3")          # 6150,12 -> 6151 (eccesso)
    r = cambia(r, "ri_azioni", valore_imponibile="10000.00", quota="1/3")              # 3333,33 -> 3333 (quadra)
    r = cambia(r, "ri_mediche", importo="2000.50", quota="1/3")                        # 666,83 -> 667 (quadra)
    q = Q.confronta(d, r, None, motivo_ee="non calcolabile")
    assert q["riepilogo"]["sostanziale"] == 0 and q["punti_aperti"] == [] and q["esito"] == "quadra"
    assert q["riepilogo"]["arrotondamento"] == 1


@pytest.mark.parametrize("soglia", [0, 501, "100", 1.5, None])
def test_soglia_fuori_intervallo_rifiutata(soglia):
    with pytest.raises(ValueError):
        Q.confronta(dati_quadra(), [], None, soglia_centesimi=soglia)
