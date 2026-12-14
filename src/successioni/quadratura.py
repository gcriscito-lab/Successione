"""Quadratura: confronto fra i dati della pratica e i fatti letti nei documenti (riscontri).

``confronta`` e' una funzione pura: riceve i dati della pratica, i riscontri del registro e i totali del quadro EE come li
scriverebbe il file, e restituisce l'elenco dei confronti. Non scrive nulla, non corregge nulla e non calcola imposte.

Regole di compilazione su cui i confronti si appoggiano (docs/PROPOSTE_riconciliazione.md §4):
- Valore del rigo = base imponibile riferita alla quota del defunto, arrotondata all'unita' di euro: Fascicolo I pp. PDF 22
  (EB), 30 (EC), 34 (ER), 37-38 (ED); Fascicolo II pp. PDF 9 (EN), 11 (EO), 14 (EP), 16 (EQ).
- Conti: «saldo creditore alla data del decesso», intestato o cointestato, dalle attestazioni degli istituti (Fascicolo I
  p. PDF 33); crediti fruttiferi con gli interessi maturati (p. PDF 34).
- Titoli: Valore e ValoreEsente si escludono sullo stesso rigo (XSD PossessoEO_Type): un titolo con una parte esente sta su
  piu' righi.
- Possesso e codice diritto degli immobili dalla visura (Fascicolo I pp. PDF 20-21, 28-29); discordanza fra intestatario in
  catasto e defunto: quadro EI (p. PDF 9).
- Quadro EE: ogni rigo e' il totale dei quadri indicati, EE6 = EE1+...+EE5, EE8 = EE6 - EE7 (Fascicolo I p. PDF 39; annotazioni
  XSD di QuadroEE: EE1 al netto dei beni con agevolazione A e dei beni aziendali).
- Arrotondamento all'euro: per difetto sotto 50 centesimi, per eccesso da 50 (annotazioni XSD dei righi EF). Per il «Valore»
  dei righi le fonti non danno il criterio (docs/regole/dubbio_arrotondamento.md §9): per questo una differenza sotto la
  soglia non e' mai «sostanziale».

Il programma non deduce nulla dal documento: la quota di cointestazione e' quella scritta nel riscontro.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from . import quadri as QD
from . import rimedi
from . import valori as V
from .riepilogo_ee_eh import RIGHI_EE
from .telematico import formati as F
from .telematico import supplemento as SUP

SOGLIA_PREDEFINITA = 100          # centesimi per ogni importo arrotondato
SOGLIA_MIN, SOGLIA_MAX = 1, 500

QUADRI_IMMOBILI = ("EB", "EC", "EL", "EM")

#: tipo di riscontro -> campi del fatto (kind: str | data | importo | quota | persone | intestatari), obbligatori, quadri dei
#: righi a cui si collega (() = nessun rigo), etichetta.
TIPI: dict[str, dict] = {
    "saldo_rapporto": {
        "etichetta": "Saldo di un rapporto (conto, deposito, libretto)",
        "campi": {"istituto": "str", "rapporto": "str", "data": "data", "saldo": "importo", "competenze": "importo",
                  "quota": "quota", "intestatari": "str"},
        "obbligatori": ("saldo", "quota"), "quadri": ("ER", "ED")},
    "titolo": {
        "etichetta": "Titolo, quota o fondo",
        "campi": {"descrizione": "str", "codice": "str", "quantita": "str", "data": "data", "valore_imponibile": "importo",
                  "valore_esente": "importo", "totale": "importo", "quota": "quota"},
        "obbligatori": ("valore_imponibile", "quota"), "quadri": ("EO",)},
    "intestazione_immobile": {
        "etichetta": "Intestazione di un immobile (visura)",
        "campi": {"catasto": "str", "comune": "str", "sezione": "str", "foglio": "str", "particella": "str", "subalterno": "str",
                  "intestatari": "intestatari"},
        "obbligatori": ("intestatari",), "quadri": QUADRI_IMMOBILI, "un_solo_rigo": True},
    "passivita": {
        "etichetta": "Passività",
        "campi": {"creditore": "str", "descrizione": "str", "data": "data", "importo": "importo", "quota": "quota"},
        "obbligatori": ("importo", "quota"), "quadri": ("ED",)},
    "valore_bene": {
        "etichetta": "Valore di un altro bene",
        "campi": {"descrizione": "str", "data": "data", "valore": "importo", "quota": "quota"},
        "obbligatori": ("valore", "quota"), "quadri": ("EN", "EP", "EQ", "ER")},
    "eredi": {
        "etichetta": "Eredi e legatari",
        "campi": {"origine": "str", "elenco": "persone"},
        "obbligatori": ("elenco",), "quadri": ()},
    "decesso": {
        "etichetta": "Dati del defunto e del decesso",
        "campi": {"cognome": "str", "nome": "str", "codice_fiscale": "str", "data_nascita": "data", "data_decesso": "data",
                  "comune_decesso": "str"},
        "obbligatori": (), "quadri": ()},
}
CAMPI_PERSONA = {"cognome": "str", "nome": "str", "codice_fiscale": "str", "data_nascita": "data", "quota": "quota"}
CAMPI_INTESTATARIO = {"nome": "str", "codice_fiscale": "str", "diritto": "str", "quota": "quota"}

#: codice -> descrizione breve (per l'interfaccia e il prospetto)
CODICI: dict[str, str] = {
    "VALORE_DIVERSO_DAL_DOCUMENTO": "Valore del rigo diverso dal documento",
    "QUOTA_DIVERSA_DAL_DOCUMENTO": "Quota del defunto diversa dal documento",
    "TITOLO_PARTI_DIVERSE_DAL_TOTALE": "Titolo: parte imponibile più parte esente diverse dal totale",
    "TITOLO_DIVERSO_DAL_DOCUMENTO": "Titolo: valore del rigo diverso dal documento",
    "SOMMA_DIVERSA_DA_EE": "Somma dei righi diversa dal totale del quadro EE",
    "DEFUNTO_NON_INTESTATARIO": "Il defunto non è fra gli intestatari della visura",
    "POSSESSO_DIVERSO_DALLA_VISURA": "Quota di possesso diversa dalla visura",
    "DIRITTO_DIVERSO_DALLA_VISURA": "Diritto diverso dalla visura",
    "EREDE_NON_IN_EA": "Erede o legatario dei documenti non presente nel quadro EA",
    "SOGGETTO_EA_NON_NEI_DOCUMENTI": "Soggetto del quadro EA non presente nei documenti",
    "DEVOLUZIONE_A_SOGGETTO_NON_NEI_DOCUMENTI": "Devoluzione a un soggetto non presente nei documenti",
    "NOME_DIVERSO_DAL_DOCUMENTO": "Nome scritto in modo diverso dal documento",
    "DECESSO_DIVERSO_DAL_DOCUMENTO": "Data o luogo del decesso diversi dal documento",
    "ANAGRAFICA_DEFUNTO_DIVERSA": "Dati anagrafici del defunto diversi dal documento",
    "DOCUMENTI_DISCORDI": "Due documenti riportano lo stesso fatto in modo diverso",
    "RISCONTRO_SENZA_RIGO": "Riscontro non collegato a un rigo",
    "RISCONTRO_DA_CONFERMARE": "Riscontro proposto, da confermare",
    "RIGO_SENZA_RISCONTRO": "Nessun riscontro documentale",
    "VALORE_DEL_RIGO_MANCANTE": "Dato della pratica mancante o da confermare",
    "EE_NON_CALCOLABILE": "Totali del quadro EE non calcolabili",
}

_RE_RIGA = re.compile(r"^(beni|passivita)\[([^\]\[]+)\]$")


# ---------------------------------------------------------------------------------------------------------------- valori
def _importo(v) -> Fraction | None:
    if v in (None, "") or V.e_stato(v):
        return None
    try:
        return Fraction(V.parse_importo(v))
    except (V.ValoreNonValido, ValueError):
        return None


def _quota(v) -> Fraction | None:
    if v in (None, "") or V.e_stato(v):
        return None
    try:
        n, d = F.quota_grezza(v)
        return Fraction(n, d)
    except (F.ValoreXml, V.ValoreNonValido, ValueError, ZeroDivisionError, TypeError):
        return None


def _euro(f: Fraction | None) -> str | None:
    """Importo con due decimali (per la lettura: il confronto usa la frazione esatta)."""
    if f is None:
        return None
    return str((Decimal(f.numerator) / Decimal(f.denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _intero(f: Fraction) -> str:
    return str(f.numerator) if f.denominator == 1 else _euro(f)


def _fr(q: Fraction | None) -> str | None:
    return None if q is None else f"{q.numerator}/{q.denominator}"


def _norm(t) -> str:
    """Confronto dei nomi: senza maiuscole/minuscole, accenti, apostrofi e spazi ripetuti."""
    s = unicodedata.normalize("NFKD", str(t or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).upper().replace("'", " ").replace("’", " ")
    return " ".join(s.split())


def _cf(t) -> str:
    return "".join(str(t or "").split()).upper()


def _flag(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "si", "true")


def _diritto(v) -> str | None:
    """Codice del diritto sugli immobili (enumerazione XSD CodiciDirittoImmobili_Type, con le descrizioni come alias)."""
    if v in (None, "") or V.e_stato(v):
        return None
    try:
        from .telematico.esporta import codice_enum
        return codice_enum(v, "CodiciDirittoImmobili_Type", alias_descrizione=True)
    except Exception:
        return None


def esito_importo(atteso: Fraction, dichiarato: Fraction, soglia_centesimi: int, addendi: int = 1) -> str:
    """quadra | arrotondamento | sostanziale. ``atteso`` e' il valore esatto del documento (per la quota); ``dichiarato`` la
    somma dei righi. Quadra se e' uguale all'atteso arrotondato all'euro; e' un arrotondamento se dista dall'atteso esatto
    meno della soglia per ogni importo arrotondato (``addendi``)."""
    if dichiarato == atteso or dichiarato == F.arrotonda_euro(atteso):
        return "quadra"
    return "arrotondamento" if abs(dichiarato - atteso) < Fraction(soglia_centesimi * max(addendi, 1), 100) else "sostanziale"


# ---------------------------------------------------------------------------------------------------------------- confronto
class _Lavoro:
    def __init__(self, dati: dict, soglia: int):
        self.d = dati
        self.soglia = soglia
        self.voci: list[dict] = []
        self.attivi = QD.attivi(dati)
        self.righe: dict[str, tuple[str, dict, str]] = {}          # percorso -> (collezione, entita', quadro)
        for coll in ("beni", "passivita"):
            for e in dati.get(coll, []) or []:
                q = QD.quadro_di(coll, e)
                if q in self.attivi:
                    self.righe[f"{coll}[{e['id']}]"] = (coll, e, q)
        persone = dati.get("persone", []) or []
        self.defunto = next((p for p in persone if p.get("ruolo") == "defunto"), None)
        self.ea = [p for p in persone if p.get("ruolo") in ("erede", "legatario")]

    def attr(self, coll: str, e: dict, campo: str):
        return SUP.attr(self.d, coll, e, campo)

    def voce(self, regola: str, esito: str, messaggio: str, *, codice: str | None = None, percorso: str | None = None,
             quadro: str | None = None, r: dict | None = None, documento=None, atteso=None, dichiarato=None, differenza=None,
             **altro) -> dict:
        if percorso and quadro is None:
            quadro = self.righe[percorso][2] if percorso in self.righe else ("AN" if percorso.startswith("persone[") and
                                                                              self.defunto and percorso.startswith(f"persone[{self.defunto['id']}]") else
                                                                              "EA" if percorso.startswith("persone") else None)
        v = {"regola": regola, "codice": None if esito == "quadra" else codice, "esito": esito, "messaggio": messaggio,
             "descrizione": CODICI.get(codice) if codice and esito != "quadra" else None,
             "percorso": percorso, "quadro": quadro,
             "riscontro_id": r["id"] if r else None, "tipo": r["tipo"] if r else None,
             "allegato_id": r.get("allegato_id") if r else None, "pagina": r.get("pagina") if r else None,
             "documento": r.get("documento") if r else None,
             "valore_documento": documento, "valore_atteso": atteso, "valore_dichiarato": dichiarato, "differenza": differenza,
             "rimedio": rimedi.rimedio(codice, quadro) if codice and esito != "quadra" else None, **altro}
        self.voci.append(v)
        return v

    # ------------------------------------------------------------------------------------------------ righi
    def valore_rigo(self, percorso: str) -> Fraction | None:
        coll, e, _ = self.righe[percorso]
        return _importo(e.get("valore") if coll == "beni" else e.get("importo"))

    def quota_rigo(self, percorso: str) -> Fraction | None:
        coll, e, _ = self.righe[percorso]
        return _quota(e.get("quota_defunto") if coll == "beni" else self.attr("passivita", e, "possesso"))

    def esente(self, percorso: str) -> bool:
        coll, e, _ = self.righe[percorso]
        return coll == "beni" and (str(e.get("tipo_titolo") or "").strip() == "3" or _flag(self.attr("beni", e, "valore_esente")))

    def importo_contro_righi(self, regola: str, codice: str, r: dict, righe: list[str], base: Fraction, quota: Fraction,
                             che_cosa: str) -> None:
        """``base`` x ``quota`` contro la somma dei valori dei righi collegati."""
        atteso = base * quota
        valori = [self.valore_rigo(p) for p in righe]
        if not righe:
            if atteso:
                self.voce(regola, "sostanziale", f"{che_cosa}: il documento riporta {_euro(base)} euro ma nessun rigo collegato "
                          "lo dichiara", codice=codice, r=r, documento=_euro(base), atteso=_euro(atteso), dichiarato="0",
                          differenza=_euro(-atteso))
            return
        if any(v is None for v in valori):
            p = righe[valori.index(None)]
            self.voce(regola, "non_verificabile", f"{che_cosa}: il valore del rigo manca o è da confermare, confronto non eseguito",
                      codice="VALORE_DEL_RIGO_MANCANTE", percorso=p, r=r, documento=_euro(base), atteso=_euro(atteso))
            return
        dichiarato = sum(valori, Fraction(0))
        esito = esito_importo(atteso, dichiarato, self.soglia, len(righe))
        diff = dichiarato - atteso
        testo = {"quadra": f"{che_cosa}: il valore dichiarato corrisponde al documento",
                 "arrotondamento": f"{che_cosa}: differenza di arrotondamento di {_euro(diff)} euro fra il valore dichiarato "
                                   f"({_intero(dichiarato)}) e quello del documento per la quota ({_euro(atteso)})",
                 "sostanziale": f"{che_cosa}: il valore dichiarato ({_intero(dichiarato)}) è diverso da quello del documento per "
                                f"la quota ({_euro(atteso)}): differenza {_euro(diff)} euro"}[esito]
        self.voce(regola, esito, testo, codice=codice, percorso=righe[0], r=r, documento=_euro(base), atteso=_euro(atteso),
                  dichiarato=_intero(dichiarato), differenza=_euro(diff), righe=list(righe), quota=_fr(quota))

    def quota_contro_righi(self, r: dict, righe: list[str], quota: Fraction) -> bool:
        """Q1b. True se la quota del documento e' quella di tutti i righi collegati (solo allora si confronta il valore)."""
        uguale = True
        for p in righe:
            if self.righe[p][0] == "passivita" and str(self.attr("passivita", self.righe[p][1], "tipo") or "").strip() == "11":
                continue                 # legati e oneri: il possesso non si indica (annotazione XSD Possesso di ED)
            q = self.quota_rigo(p)
            if q is None:
                self.voce("Q1b", "non_verificabile", "la quota del defunto nel rigo manca o è da confermare, confronto non eseguito",
                          codice="VALORE_DEL_RIGO_MANCANTE", percorso=p, r=r, documento=_fr(quota))
                uguale = False
            elif q != quota:
                self.voce("Q1b", "sostanziale", f"la quota del defunto nel rigo ({_fr(q)}) è diversa da quella del documento "
                          f"({_fr(quota)}); il valore non è stato confrontato", codice="QUOTA_DIVERSA_DAL_DOCUMENTO", percorso=p,
                          r=r, documento=_fr(quota), dichiarato=_fr(q))
                uguale = False
            else:
                self.voce("Q1b", "quadra", "la quota del defunto corrisponde al documento", percorso=p, r=r,
                          documento=_fr(quota), dichiarato=_fr(q))
        return uguale

    # ------------------------------------------------------------------------------------------------ regole per tipo
    def q1(self, r: dict, righe: list[str]) -> None:
        c = r["contenuto"]
        campo = {"saldo_rapporto": "saldo", "passivita": "importo", "valore_bene": "valore"}[r["tipo"]]
        base, quota = _importo(c.get(campo)), _quota(c.get("quota"))
        if base is None or quota is None:
            self.voce("Q1", "non_verificabile", "nel riscontro manca l'importo o la quota", codice="VALORE_DEL_RIGO_MANCANTE",
                      percorso=righe[0], r=r)
            return
        base += _importo(c.get("competenze")) or 0
        if self.quota_contro_righi(r, righe, quota):
            self.importo_contro_righi("Q1", "VALORE_DIVERSO_DAL_DOCUMENTO", r, righe, base, quota,
                                      {"saldo_rapporto": "saldo del rapporto", "passivita": "passività", "valore_bene": "valore del bene"}[r["tipo"]])

    def q2(self, r: dict, righe: list[str]) -> None:
        c = r["contenuto"]
        imp, es, tot, quota = (_importo(c.get("valore_imponibile")), _importo(c.get("valore_esente")) or Fraction(0),
                               _importo(c.get("totale")), _quota(c.get("quota")))
        if imp is None or quota is None:
            self.voce("Q2", "non_verificabile", "nel riscontro manca il valore o la quota", codice="VALORE_DEL_RIGO_MANCANTE",
                      percorso=righe[0], r=r)
            return
        if tot is not None:
            esito = esito_importo(tot, imp + es, self.soglia)
            if esito != "quadra" and (imp + es) != tot:
                esito = esito if esito == "sostanziale" else "arrotondamento"
            self.voce("Q2", "quadra" if imp + es == tot else esito,
                      "titolo: parte imponibile più parte esente uguali al totale del documento" if imp + es == tot else
                      f"titolo: parte imponibile ({_euro(imp)}) più parte esente ({_euro(es)}) fanno {_euro(imp + es)}, il documento "
                      f"riporta un totale di {_euro(tot)}", codice="TITOLO_PARTI_DIVERSE_DAL_TOTALE", percorso=righe[0], r=r,
                      documento=_euro(tot), atteso=_euro(tot), dichiarato=_euro(imp + es), differenza=_euro(imp + es - tot))
        if not self.quota_contro_righi(r, righe, quota):
            return
        esenti = [p for p in righe if self.esente(p)]
        imponibili = [p for p in righe if p not in esenti]
        if imp or imponibili:
            self.importo_contro_righi("Q2", "TITOLO_DIVERSO_DAL_DOCUMENTO", r, imponibili, imp, quota, "titolo, parte imponibile")
        if es or esenti:
            self.importo_contro_righi("Q2", "TITOLO_DIVERSO_DAL_DOCUMENTO", r, esenti, es, quota, "titolo, parte esente")

    def q4(self, r: dict, righe: list[str]) -> None:
        p = righe[0]
        bene = self.righe[p][1]
        cf = _cf((self.defunto or {}).get("codice_fiscale"))
        if not cf:
            self.voce("Q4", "non_verificabile", "manca il codice fiscale del defunto: intestazione non confrontata",
                      codice="VALORE_DEL_RIGO_MANCANTE", percorso=p, r=r)
            return
        mio = next((i for i in r["contenuto"].get("intestatari") or [] if _cf(i.get("codice_fiscale")) == cf), None)
        if mio is None:
            if _flag(self.attr("beni", bene, "discordanza_intestatario")):
                self.voce("Q4", "quadra", "il defunto non è fra gli intestatari della visura: discordanza già dichiarata nella "
                          "scheda dell'immobile (quadro EI)", percorso=p, r=r)
            else:
                self.voce("Q4", "sostanziale", "il defunto non è fra gli intestatari indicati nella visura",
                          codice="DEFUNTO_NON_INTESTATARIO", percorso=p, r=r)
            return
        qd, qr = _quota(mio.get("quota")), _quota(bene.get("quota_defunto"))
        if qd is not None:
            if qr is None:
                self.voce("Q4", "non_verificabile", "la quota di possesso del rigo manca o è da confermare",
                          codice="VALORE_DEL_RIGO_MANCANTE", percorso=p, r=r, documento=_fr(qd))
            else:
                self.voce("Q4", "quadra" if qd == qr else "sostanziale",
                          "la quota di possesso corrisponde alla visura" if qd == qr else
                          f"la quota di possesso del rigo ({_fr(qr)}) è diversa da quella della visura ({_fr(qd)})",
                          codice="POSSESSO_DIVERSO_DALLA_VISURA", percorso=p, r=r, documento=_fr(qd), dichiarato=_fr(qr))
        if mio.get("diritto") not in (None, ""):
            dd, dr = _diritto(mio.get("diritto")), _diritto(bene.get("diritto"))
            if dr is None:
                self.voce("Q4", "non_verificabile", "il diritto del rigo manca o non è un codice riconosciuto: confronto non "
                          "eseguito", codice="VALORE_DEL_RIGO_MANCANTE", percorso=p, r=r, documento=str(mio.get("diritto")))
            elif dd is None:        # diritto che non e' fra i codici ammessi per il defunto (es. usufrutto): non puo' coincidere
                self.voce("Q4", "sostanziale", f"il diritto della visura («{mio.get('diritto')}») non corrisponde al codice "
                          f"diritto del rigo ({dr})", codice="DIRITTO_DIVERSO_DALLA_VISURA", percorso=p, r=r,
                          documento=str(mio.get("diritto")), dichiarato=dr)
            else:
                self.voce("Q4", "quadra" if dd == dr else "sostanziale",
                          "il diritto corrisponde alla visura" if dd == dr else
                          f"il diritto del rigo (codice {dr}) è diverso da quello della visura (codice {dd})",
                          codice="DIRITTO_DIVERSO_DALLA_VISURA", percorso=p, r=r, documento=dd, dichiarato=dr)

    def q5(self, eredi: list[dict]) -> None:
        if not eredi:
            return
        trovati: set[str] = set()
        for r in eredi:
            for x in r["contenuto"].get("elenco") or []:
                nome_doc = _norm(f"{x.get('cognome') or ''} {x.get('nome') or ''}")
                cf = _cf(x.get("codice_fiscale"))
                p = next((p for p in self.ea if cf and _cf(p.get("codice_fiscale")) == cf), None)
                per_cf = p is not None
                if p is None:
                    p = next((p for p in self.ea if _norm(f"{p.get('cognome') or ''} {p.get('nome') or ''}") == nome_doc
                              and not (cf and _cf(p.get("codice_fiscale")))
                              and (not x.get("data_nascita") or not p.get("data_nascita") or V.e_stato(p.get("data_nascita"))
                                   or str(x["data_nascita"]) == str(p["data_nascita"]))), None)
                if p is None:
                    self.voce("Q5", "sostanziale", f"{nome_doc or cf}: indicato nel documento, non è fra i soggetti del quadro EA",
                              codice="EREDE_NON_IN_EA", percorso="persone", quadro="EA", r=r, documento=nome_doc or cf)
                    continue
                trovati.add(p["id"])
                nome_pr = _norm(f"{p.get('cognome') or ''} {p.get('nome') or ''}")
                if per_cf and nome_doc and nome_doc != nome_pr:
                    self.voce("Q5", "sostanziale", f"stesso codice fiscale, nome diverso: nel documento «{nome_doc}», nel quadro "
                              f"EA «{nome_pr}»", codice="NOME_DIVERSO_DAL_DOCUMENTO", percorso=f"persone[{p['id']}]", quadro="EA",
                              r=r, documento=nome_doc, dichiarato=nome_pr)
                else:
                    self.voce("Q5", "quadra", f"{nome_pr}: presente nel documento e nel quadro EA", percorso=f"persone[{p['id']}]",
                              quadro="EA", r=r, documento=nome_doc, dichiarato=nome_pr)
        riceve = {x.get("persona_id") for x in self.d.get("devoluzioni", []) or []}
        for p in self.ea:
            if p["id"] in trovati:
                continue
            nome = _norm(f"{p.get('cognome') or ''} {p.get('nome') or ''}")
            if p["id"] in riceve:
                self.voce("Q5", "sostanziale", f"{nome}: riceve beni nelle devoluzioni ma non è fra gli eredi e legatari indicati "
                          "nei documenti", codice="DEVOLUZIONE_A_SOGGETTO_NON_NEI_DOCUMENTI", percorso=f"persone[{p['id']}]",
                          quadro="EA", r=eredi[0], dichiarato=nome)
            else:
                self.voce("Q5", "sostanziale", f"{nome}: è nel quadro EA ma non fra gli eredi e legatari indicati nei documenti",
                          codice="SOGGETTO_EA_NON_NEI_DOCUMENTI", percorso=f"persone[{p['id']}]", quadro="EA", r=eredi[0],
                          dichiarato=nome)

    def q6(self, r: dict) -> None:
        d, c = self.defunto, r["contenuto"]
        if d is None:
            self.voce("Q6", "non_verificabile", "nella pratica manca il defunto", codice="VALORE_DEL_RIGO_MANCANTE", r=r)
            return
        gruppi = (("DECESSO_DIVERSO_DAL_DOCUMENTO", (("data_decesso", "data del decesso", str), ("comune_decesso", "comune del decesso", _norm))),
                  ("ANAGRAFICA_DEFUNTO_DIVERSA", (("cognome", "cognome", _norm), ("nome", "nome", _norm),
                                                  ("codice_fiscale", "codice fiscale", _cf), ("data_nascita", "data di nascita", str))))
        for codice, campi in gruppi:
            for campo, nome, norma in campi:
                doc = c.get(campo)
                if doc in (None, ""):
                    continue
                pr = self.attr("persone", d, campo)
                perc = f"persone[{d['id']}].{campo}"
                if pr in (None, "") or V.e_stato(pr):
                    self.voce("Q6", "non_verificabile", f"{nome}: nella pratica manca o è da confermare",
                              codice="VALORE_DEL_RIGO_MANCANTE", percorso=perc, quadro="AN", r=r, documento=str(doc))
                    continue
                uguale = norma(doc) == norma(pr)
                self.voce("Q6", "quadra" if uguale else "sostanziale",
                          f"{nome}: corrisponde al documento" if uguale else
                          f"{nome}: nella pratica «{pr}», nel documento «{doc}»", codice=codice, percorso=perc, quadro="AN", r=r,
                          documento=str(doc), dichiarato=str(pr))

    # ------------------------------------------------------------------------------------------------ Q7
    def chiave(self, r: dict):
        """Il fatto riportato dal riscontro, in forma confrontabile (per riconoscere due documenti discordi)."""
        c = r["contenuto"]
        t = r["tipo"]
        if t == "saldo_rapporto":
            return ((_importo(c.get("saldo")) or 0) + (_importo(c.get("competenze")) or 0), _quota(c.get("quota")))
        if t == "passivita":
            return (_importo(c.get("importo")), _quota(c.get("quota")))
        if t == "valore_bene":
            return (_importo(c.get("valore")), _quota(c.get("quota")))
        if t == "titolo":
            return (_importo(c.get("valore_imponibile")), _importo(c.get("valore_esente")) or 0, _quota(c.get("quota")))
        if t == "intestazione_immobile":
            return frozenset((_cf(i.get("codice_fiscale")) or _norm(i.get("nome")), _quota(i.get("quota")), _diritto(i.get("diritto")))
                             for i in c.get("intestatari") or [])
        if t == "eredi":
            return frozenset(_cf(x.get("codice_fiscale")) or _norm(f"{x.get('cognome') or ''} {x.get('nome') or ''}")
                             for x in c.get("elenco") or [])
        return None

    def discordi(self, confermati: list[dict], righe_di: dict[str, list[str]]) -> set[str]:
        """Riscontri (id) che riportano lo stesso fatto in modo diverso da un altro documento: una voce per gruppo."""
        fuori: set[str] = set()
        gruppi: dict[tuple, list[dict]] = {}
        for r in confermati:
            if r["tipo"] == "eredi":
                gruppi.setdefault(("eredi", _norm(r["contenuto"].get("origine"))), []).append(r)
            elif r["tipo"] != "decesso":
                for p in righe_di[r["id"]]:
                    gruppi.setdefault((r["tipo"], p), []).append(r)
        for (tipo, p), gruppo in gruppi.items():
            if len({r["allegato_id"] for r in gruppo}) < 2 or len({self.chiave(r) for r in gruppo}) < 2:
                continue
            if all(r["id"] in fuori for r in gruppo):
                continue
            fuori |= {r["id"] for r in gruppo}
            nomi = ", ".join(sorted({str(r.get("documento") or r["allegato_id"]) for r in gruppo}))
            self.voce("Q7", "sostanziale", f"i documenti {nomi} riportano lo stesso fatto in modo diverso: stabilisci quale vale "
                      "e rifiuta l'altro riscontro; nel frattempo il rigo non è stato confrontato", codice="DOCUMENTI_DISCORDI",
                      percorso=None if tipo == "eredi" else p, quadro="EA" if tipo == "eredi" else None, r=gruppo[0],
                      riscontri=[r["id"] for r in gruppo])
        decessi = [r for r in confermati if r["tipo"] == "decesso"]
        for campo in TIPI["decesso"]["campi"]:
            con = [r for r in decessi if r["contenuto"].get(campo) not in (None, "")]
            norma = _cf if campo == "codice_fiscale" else _norm
            if len({r["allegato_id"] for r in con}) > 1 and len({norma(r["contenuto"][campo]) for r in con}) > 1 \
                    and not all(r["id"] in fuori for r in con):
                fuori |= {r["id"] for r in con}
                self.voce("Q7", "sostanziale", f"i documenti riportano in modo diverso il dato «{campo.replace('_', ' ')}» del "
                          "defunto: stabilisci quale vale e rifiuta l'altro riscontro", codice="DOCUMENTI_DISCORDI",
                          percorso=f"persone[{self.defunto['id']}]" if self.defunto else None, quadro="AN", r=con[0],
                          riscontri=[r["id"] for r in con])
        return fuori

    # ------------------------------------------------------------------------------------------------ Q3
    def q3(self, totali_ee: dict | None, motivo: str | None) -> None:
        if totali_ee is None:
            self.voce("Q3", "non_verificabile", "somma dei righi contro il quadro EE non eseguita: " +
                      (motivo or "i totali del quadro EE non sono calcolabili"), codice="EE_NON_CALCOLABILE", quadro="EE")
            return
        ee = {k: Fraction(int(str(v).strip())) for k, v in totali_ee.items() if re.fullmatch(r"\s*-?\d+\s*", str(v))}
        con_a = {x.get("bene_id") for x in self.d.get("devoluzioni", []) or []
                 if str(self.attr("devoluzioni", x, "agevolazioni") or "").strip().upper() == "A"}
        for rigo, campo, testo, quadri_rigo in RIGHI_EE:
            file = ee.get(campo, Fraction(0))
            if quadri_rigo:
                valori, mancante = [], None
                for p, (coll, e, q) in self.righe.items():
                    if q not in quadri_rigo:
                        continue
                    if rigo == "EE1" and (e["id"] in con_a or _flag(self.attr("beni", e, "bene_aziendale"))):
                        continue                    # annotazione XSD TotaleValoreImmobili: al netto di agevolazione A e beni aziendali
                    v = self.valore_rigo(p)
                    if v is None:
                        mancante = p
                        break
                    valori.append(v)
                if mancante:
                    self.voce("Q3", "non_verificabile", f"{rigo} ({testo}): un rigo non ha il valore, somma non confrontata",
                              codice="VALORE_DEL_RIGO_MANCANTE", percorso=mancante, rigo_ee=rigo)
                    continue
                somma = sum(valori, Fraction(0))
                origine = "somma dei righi " + ", ".join(quadri_rigo)
            elif rigo == "EE6":
                somma = sum((ee.get(c, Fraction(0)) for _, c, _, q in RIGHI_EE[:5]), Fraction(0))
                origine = "somma dei righi da EE1 a EE5"
            else:
                somma = ee.get("TotaleAttivo", Fraction(0)) - ee.get("TotalePassivo", Fraction(0))
                origine = "differenza fra EE6 ed EE7"
            if not somma and not file:
                continue
            uguale = somma == file
            self.voce("Q3", "quadra" if uguale else "sostanziale",
                      f"{rigo} ({testo}): {origine} uguale al totale del file" if uguale else
                      f"{rigo} ({testo}): {origine} = {_intero(somma)}, nel file {_intero(file)}",
                      codice="SOMMA_DIVERSA_DA_EE", quadro="EE", atteso=_intero(somma), dichiarato=_intero(file),
                      differenza=_euro(file - somma), rigo_ee=rigo, testo_ee=testo)


def controlla_soglia(soglia_centesimi) -> int:
    if isinstance(soglia_centesimi, bool) or not isinstance(soglia_centesimi, int) \
            or not SOGLIA_MIN <= soglia_centesimi <= SOGLIA_MAX:
        raise ValueError(f"soglia dell'arrotondamento non valida: un numero intero di centesimi fra {SOGLIA_MIN} e {SOGLIA_MAX}")
    return soglia_centesimi


def confronta(dati: dict, riscontri: list[dict], totali_ee: dict | None = None, soglia_centesimi=SOGLIA_PREDEFINITA, *,
              motivo_ee: str | None = None) -> dict:
    """Confronti fra la pratica e i riscontri. ``riscontri``: righe del registro ({id, tipo, stato, contenuto, righe,
    allegato_id, pagina, documento}); entrano nei confronti solo quelli confermati. ``totali_ee``: elemento XSD -> valore del
    quadro EE come nel file, oppure None con ``motivo_ee`` se il file non e' calcolabile."""
    x = _Lavoro(dati, controlla_soglia(soglia_centesimi))
    confermati = [r for r in riscontri if r.get("stato") == "confermato" and r.get("tipo") in TIPI]
    for r in riscontri:
        if r.get("stato") == "proposto":
            x.voce("Q8", "aperto", f"riscontro proposto ({TIPI.get(r.get('tipo'), {}).get('etichetta', r.get('tipo'))}): finché "
                   "non è confermato non entra nei confronti", codice="RISCONTRO_DA_CONFERMARE",
                   percorso=next((p for p in r.get("righe") or [] if p in x.righe), None), r=r)
    righe_di = {r["id"]: [p for p in dict.fromkeys(r.get("righe") or []) if p in x.righe and x.righe[p][2] in TIPI[r["tipo"]]["quadri"]]
                for r in confermati}
    fuori = x.discordi(confermati, righe_di)
    coperti: set[str] = set()
    for r in confermati:
        tipo, righe = r["tipo"], righe_di[r["id"]]
        if not TIPI[tipo]["quadri"]:
            continue
        if not righe:
            x.voce("Q8", "aperto", f"riscontro confermato ({TIPI[tipo]['etichetta']}) non collegato a un rigo della pratica: "
                   "collegalo, oppure il bene non è stato dichiarato", codice="RISCONTRO_SENZA_RIGO", r=r)
            continue
        coperti |= set(righe)
        if r["id"] in fuori:
            continue
        if tipo == "titolo":
            x.q2(r, righe)
        elif tipo == "intestazione_immobile":
            x.q4(r, righe)
        else:
            x.q1(r, righe)
    x.q5([r for r in confermati if r["tipo"] == "eredi" and r["id"] not in fuori])
    for r in confermati:
        if r["tipo"] == "decesso" and r["id"] not in fuori:
            x.q6(r)
    x.q3(totali_ee, motivo_ee)
    for p, (coll, e, q) in x.righe.items():
        if p not in coperti:
            x.voce("Q8", "non_verificabile", "nessun riscontro documentale confermato per questo rigo",
                   codice="RIGO_SENZA_RISCONTRO", percorso=p)
    if x.defunto is not None and not any(r["tipo"] == "decesso" for r in confermati):
        x.voce("Q8", "non_verificabile", "dati del defunto e del decesso: nessun riscontro documentale confermato",
               codice="RIGO_SENZA_RISCONTRO", percorso=f"persone[{x.defunto['id']}]", quadro="AN")
    if x.ea and not any(r["tipo"] == "eredi" for r in confermati):
        x.voce("Q8", "non_verificabile", "eredi e legatari (quadro EA): nessun riscontro documentale confermato",
               codice="RIGO_SENZA_RISCONTRO", percorso="persone", quadro="EA")
    confronti = [v for v in x.voci if v["esito"] in ("quadra", "arrotondamento", "sostanziale")]
    aperti = [v for v in x.voci if v["esito"] in ("sostanziale", "aperto")]
    non_ver = [v for v in x.voci if v["esito"] == "non_verificabile"]
    conta = lambda e: sum(1 for v in confronti if v["esito"] == e)      # noqa: E731
    esito = ("non_quadra" if conta("sostanziale") else "quadra_con_punti_aperti" if aperti else
             "nessun_confronto" if not [v for v in confronti if v["regola"] != "Q3"] else "quadra")
    return {"esito": esito,
            "riepilogo": {"confronti": len(confronti), "quadra": conta("quadra"), "arrotondamento": conta("arrotondamento"),
                          "sostanziale": conta("sostanziale"), "punti_aperti": len(aperti), "non_verificato": len(non_ver)},
            "confronti": confronti, "punti_aperti": aperti, "non_verificato": non_ver, "soglia_centesimi": x.soglia}
