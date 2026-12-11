"""Richiesta dell'11/12/2026 «dai alert leggibili»: l'elenco «Da sistemare prima di generare il file» (per_il_file) dice
in parole semplici che cosa manca, senza tipi del tracciato (DatoNP_Type), strutture interne ({persona_id, quota},
opzioni.telematico...) o riferimenti ai componenti ufficiali (checkCF_PIVA.jar). Le regole non cambiano: cambia solo il
testo mostrato (rimedi.leggibile). Dati SINTETICI."""
from decimal import Decimal

import pytest

from successioni import rimedi as R
from successioni.telematico import formati as F
from telematico_casi import caso_completo

TECNICI = ("DatoNP_Type", "_Type", "attesa lista", "{persona_id", ".jar", "opzioni.telematico", "(true)", "javap")


def _messaggio(fn, *a):
    with pytest.raises(F.ValoreXml) as e:
        fn(*a)
    return str(e.value)


def test_importo_con_centesimi_in_parole_semplici():
    m = R.leggibile(_messaggio(F.euro_intero, Decimal("1234567.5")))
    assert m.startswith("ha i centesimi (1.234.567,5).") and "euro interi" in m and "unità di euro" in m
    assert R.leggibile(_messaggio(F.euro_intero, "63.04")).startswith("ha i centesimi (63,04).")
    zero = R.leggibile(_messaggio(F.euro_intero, "0"))
    assert "DatoNP_Type" not in zero and "almeno 1 euro" in zero


def test_testi_noti_riscritti_e_testi_ignoti_invariati():
    assert R.leggibile("dato obbligatorio") == "da compilare"
    assert R.leggibile("dato obbligatorio con il quadro EN (rigo EH9)") == "dato obbligatorio con il quadro EN (rigo EH9)"
    assert R.leggibile("attesa lista di {persona_id, quota}").startswith("manca l'elenco di chi sostiene il debito")
    assert R.leggibile("in presenza del quadro EA la sezione devoluzione deve essere compilata").startswith("manca a chi va il bene")
    assert R.leggibile("testo qualsiasi") == "testo qualsiasi"
    assert R.leggibile(None) == ""


def test_rimedi_nuovi():
    assert "quadro DV" in R.rimedio("DEVOLUZIONE_MANCANTE", "EO") and "Griglia" in R.rimedio("DEVOLUZIONE_MANCANTE", "EO")
    assert "quadro DV" in R.rimedio("SOGGETTO_SENZA_DEVOLUZIONE", "EA")


def _servizio(tmp_path):
    from successioni.archivio import Archivio
    from successioni.servizio import Servizio
    return Servizio(Archivio(tmp_path / "dati"))


def test_elenco_per_il_file_senza_termini_tecnici(tmp_path):
    """Pratica sintetica con i casi della richiesta: bene senza devoluzione, passivita' con centesimi e ripartizione vuota,
    codice fiscale con il carattere di controllo sbagliato, dichiarante e firma mancanti."""
    from test_elaborati import ops_da_caso
    d = caso_completo()
    d["devoluzioni"] = [x for x in d["devoluzioni"] if x["bene_id"] != "b_conto001"]
    mutuo = next(p for p in d["passivita"] if p["id"] == "ps_mutuo01")
    mutuo["importo"] = "63.04"
    tel = d.setdefault("opzioni", {}).setdefault("telematico", {})
    tel.setdefault("passivita", {}).setdefault("ps_mutuo01", {})["ripartizione"] = []
    tel.get("passivita", {}).get("ps_mutuo01", {}).pop("persona_id", None)
    mutuo.pop("persona_id", None)
    dich = tel.setdefault("dichiarazione", {})
    dich.pop("firma_dichiarante", None)
    anna = next(p for p in d["persone"] if p["id"] == "p_anna0001")
    cf = anna["codice_fiscale"]
    anna["codice_fiscale"] = cf[:15] + ("A" if cf[15] != "A" else "B")
    sv = _servizio(tmp_path)
    pid = sv.crea_pratica("Avvisi leggibili", iniziali=ops_da_caso(d))["pratica_id"]
    voci = sv.quadri(pid)["per_il_file"]
    assert voci, "la pratica sintetica deve avere punti da sistemare"
    for x in voci:
        assert not any(t in x["messaggio"] for t in TECNICI), x
    per_codice = {}
    for x in voci:
        per_codice.setdefault(x["codice"], []).append(x)
    dev = next(x for x in per_codice.get("DEVOLUZIONE_MANCANTE", []) if x["percorso"] == "beni[b_conto001]")
    assert dev["messaggio"].startswith("manca a chi va il bene") and "quadro DV" in dev["rimedio"]
    imp = next(x for x in voci if x["percorso"].endswith("[ps_mutuo01].importo"))
    assert imp["messaggio"].startswith("ha i centesimi (63,04)")
    rip = next(x for x in voci if x["percorso"].endswith("[ps_mutuo01].ripartizione"))
    assert rip["messaggio"].startswith("manca l'elenco di chi sostiene il debito")
