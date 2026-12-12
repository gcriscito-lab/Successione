"""Dichiarazione sostitutiva (codici 1 e 2 della casella «dichiarazione sostitutiva» del frontespizio).

Fonti (nessuna regola ricavata dalla memoria):
- XSD ``fornituraSUC13_v1.xsd``: ``Frontespizio/TipoDichiarazione`` (scelta fra ``PrimaDichiarazione`` e
  ``DichiarazioneSostitutiva`` + ``EstremiPrimaDichiarazione``), tipo ``DichiarazioneSostitutiva`` (1, 2, 3),
  ``EstremiPrimaDichiarazione_Type`` (Anno non inferiore al 2014, Volume al massimo 5 cifre, Numero al massimo 6 cifre),
  annotazioni di ``DataDecesso`` (anno <= anno della prima dichiarazione), ``ImpostaIpotecariaVersata``,
  ``ImpostaCatastaleVersata``, ``ImpostaCalcolata/ImpostaVersata``, ``Circoscrizioni_Numero``.
- Fascicolo I (Nov 2023): p. PDF 11-12 (tipo di dichiarazione, codici 1/2/3, «sostituisce integralmente la precedente»),
  p. PDF 13 (estremi della prima dichiarazione), pp. PDF 41-47 (righi EF6 p. 41, EF8 p. 42, EF12 ed EF14 p. 44, EF15, EF16, EF18bis col. 3 p. 47).

Perimetro: codici 1, 2 e 3. Con il codice 3 (integrativa con sola documentazione) il file contiene solo frontespizio e quadro EG
(`e_integrativa` e `frontespizio.riduci_per_integrativa`); il calcolo dell'imposta non si applica.
I dati specifici stanno in ``opzioni.telematico.dichiarazione``::

    codice_sostitutiva   "1" (nuova trascrizione e voltura) | "2" (senza nuova trascrizione) | "3" (integrativa: solo frontespizio ed EG)
    prima_anno, prima_volume, prima_numero          estremi di registrazione della dichiarazione sostituita
                         (volume: 88888 o 88889)
    ipotecaria_versata   EF6  (rigo EF8 della dichiarazione sostituita), euro interi
    catastale_versata    EF12 (rigo EF14 della dichiarazione sostituita), euro interi
    successione_versata  EF18bis col. 3 (imposta di successione gia' versata), euro interi
    circoscrizioni_nuove (facoltativo, solo codice 1) numero di circoscrizioni delle nuove trascrizioni; senza: tutte
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .. import valori as V
from . import supplemento as SUP

CHIAVI_SOSTITUTIVA = ("codice_sostitutiva", "prima_anno", "prima_volume", "prima_numero",
                      "ipotecaria_versata", "catastale_versata", "successione_versata", "circoscrizioni_nuove")
FONTE_TIPO = "fornituraSUC13_v1.xsd Frontespizio/TipoDichiarazione; Fascicolo I p. PDF 11-12"
FONTE_ESTREMI = "fornituraSUC13_v1.xsd EstremiPrimaDichiarazione_Type; Fascicolo I p. PDF 13"
FONTE_VERSATE = "Fascicolo I pp. PDF 41-47 (righi EF6 p. 41, EF12 p. 44, EF18bis col. 3 p. 47); annotazioni XSD ...Versata"
VOLUMI_TELEMATICI = ("88888", "88889")
_PERC = "opzioni.telematico.dichiarazione."


@dataclass(frozen=True)
class Sostitutiva:
    codice: str                 # "1" | "2"
    anno: str
    volume: str
    numero: str
    ipotecaria_versata: int
    catastale_versata: int
    successione_versata: int
    circoscrizioni_nuove: int | None = None   # solo codice 1: circoscrizioni delle nuove trascrizioni (default: tutte)


def e_sostitutiva(dati: dict) -> bool:
    return ((dati.get("opzioni") or {}).get("tipo_dichiarazione") or "originaria") != "originaria"


def e_integrativa(dati: dict) -> bool:
    """Codice 3: dichiarazione integrativa con sola presentazione di documentazione (solo frontespizio e quadro EG)."""
    return ((dati.get("opzioni") or {}).get("tipo_dichiarazione") == "sostitutiva"
            and str(SUP.dich(dati, "codice_sostitutiva") or "") == "3")


def _intero(dati: dict, chiave: str, errori: list) -> int:
    v = SUP.dich(dati, chiave)
    if v in (None, ""):
        return 0
    try:
        d = V.parse_importo(v)
    except V.ValoreNonValido as e:
        errori.append(("VALORE_NON_VALIDO", _PERC + chiave, str(e), FONTE_VERSATE))
        return 0
    if d < 0 or d != d.to_integral_value():
        errori.append(("VALORE_NON_VALIDO", _PERC + chiave, f"{d}: indicare euro interi non negativi (tracciato DatoNP_Type)",
                       FONTE_VERSATE))
        return 0
    return int(d)


def leggi(dati: dict, data_decesso: date | None = None) -> tuple[Sostitutiva | None, list[tuple[str, str, str, str]]]:
    """(configurazione, errori). Errori come tuple (codice, percorso, messaggio, fonte). ``None`` se non e' una sostitutiva
    o se i dati sono inutilizzabili."""
    if not e_sostitutiva(dati):
        return None, []
    tipo = (dati.get("opzioni") or {}).get("tipo_dichiarazione")
    err: list[tuple[str, str, str, str]] = []
    if tipo != "sostitutiva":
        return None, [("VALORE_NON_VALIDO", "opzioni.tipo_dichiarazione", f"tipo di dichiarazione {tipo!r} non ammesso "
                       "(originaria | sostitutiva)", FONTE_TIPO)]
    cod = SUP.dich(dati, "codice_sostitutiva")
    if cod in (None, ""):
        return None, [("DATO_MANCANTE", _PERC + "codice_sostitutiva", "dichiarazione sostitutiva: indicare il codice 1 "
                       "(nuova trascrizione e voltura) o 2 (senza nuova trascrizione)", FONTE_TIPO)]
    cod = str(cod)
    if cod not in ("1", "2", "3"):
        return None, [("VALORE_NON_VALIDO", _PERC + "codice_sostitutiva", f"codice {cod!r} non ammesso (1, 2 o 3)", FONTE_TIPO)]
    anno, vol, num = (str(SUP.dich(dati, k) or "").strip() for k in ("prima_anno", "prima_volume", "prima_numero"))
    for k, v in (("prima_anno", anno), ("prima_volume", vol), ("prima_numero", num)):
        if not v:
            err.append(("DATO_MANCANTE", _PERC + k, "dichiarazione sostitutiva: indicare anno, volume e numero della "
                        "dichiarazione che si sostituisce", FONTE_ESTREMI))
    if anno and (not re.fullmatch(r"(18|19|20)\d{2}", anno) or int(anno) < 2014):
        err.append(("VALORE_NON_VALIDO", _PERC + "prima_anno", f"anno {anno!r}: quattro cifre, non inferiore al 2014",
                    FONTE_ESTREMI))
    elif anno and data_decesso and data_decesso.year > int(anno):
        err.append(("VALORE_NON_VALIDO", _PERC + "prima_anno", f"l'anno del decesso ({data_decesso.year}) deve essere "
                    f"minore o uguale all'anno della prima dichiarazione ({anno})", "annotazione XSD DataDecesso"))
    if vol and vol not in VOLUMI_TELEMATICI:
        err.append(("VALORE_NON_VALIDO", _PERC + "prima_volume", f"volume {vol!r}: la sostitutiva riguarda una dichiarazione "
                    "inviata con il modello telematico, il cui volume e' 88888 o 88889 (annotazione XSD; il controllo "
                    "ufficiale locale 2.3.1 scarta ogni altro valore, prova del 2026-11-05)", FONTE_ESTREMI))
    if num and not re.fullmatch(r"[0-9]{1,6}", num):
        err.append(("VALORE_NON_VALIDO", _PERC + "prima_numero", f"numero {num!r}: solo cifre, al massimo 6 (DatoTL_Type)",
                    FONTE_ESTREMI))
    versate = [_intero(dati, k, err) for k in ("ipotecaria_versata", "catastale_versata", "successione_versata")]
    if cod == "3" and any(versate):
        err.append(("VALORE_NON_VALIDO", _PERC + "ipotecaria_versata", "con il codice 3 (integrativa con sola documentazione) non si "
                    "liquidano imposte: le imposte gia' versate non si indicano", FONTE_TIPO))
    nuove = None
    if SUP.dich(dati, "circoscrizioni_nuove") not in (None, ""):
        nuove = _intero(dati, "circoscrizioni_nuove", err)
        if nuove < 1 or cod != "1":
            err.append(("VALORE_NON_VALIDO", _PERC + "circoscrizioni_nuove", "campo ammesso solo con il codice 1 e con valore "
                        "almeno 1 (Fascicolo I pp. PDF 45-46)", FONTE_VERSATE))
    if err:
        return None, err
    return Sostitutiva(cod, anno, vol, num, *versate, circoscrizioni_nuove=nuove), []


FONTE_EF6 = "Fascicolo I p. PDF 41 (rigo EF6: imposta ipotecaria gia' versata = rigo EF8 della dichiarazione che si sostituisce)"
FONTE_EF12 = ("Fascicolo I p. PDF 44 (rigo EF12: imposta catastale gia' versata nelle precedenti dichiarazioni = rigo EF14 della "
              "dichiarazione che si sostituisce)")


def dati_dichiarazione_trasmessa(xml: bytes) -> dict:
    """Righi del file telematico di una dichiarazione gia' trasmessa che servono alla sua sostitutiva (0.6, 11/12/2026).

    Restituisce ``{"sostitutiva": bool, "dichiarazioni": n, "ef8": str|None, "ef14": str|None, "ef18bis": {...}}``:
    EF8 = ``QuadroEF/SezioneI_ImpostaIpotecaria/ImpostaIpotecariaDaVersare``, EF14 =
    ``QuadroEF/SezioneII_ImpostaCatastale/ImpostaCatastaleDaVersare`` (gli stessi elementi che scrive l'esportazione, quadri_efgh);
    ``ef18bis`` = ``SezioneVBis_ImpostaSuccessione/ImpostaCalcolata`` (solo come riferimento). ``None`` = rigo non presente nel
    file. Lettura senza entita' esterne ne' rete (come l'importazione)."""
    from lxml import etree
    radice = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))

    def nome(e) -> str:
        return etree.QName(e).localname if isinstance(e.tag, str) else ""

    def figlio(e, n):
        return next((f for f in (e if e is not None else []) if nome(f) == n), None)

    def testo(e):
        return (e.text or "").strip() if e is not None and (e.text or "").strip() else None

    quadri = [e for e in radice.iter() if nome(e) == "QuadroEF"]
    ef = quadri[0] if len(quadri) == 1 else None
    ic = figlio(figlio(ef, "SezioneVBis_ImpostaSuccessione"), "ImpostaCalcolata")
    return {"sostitutiva": any(nome(e) == "DichiarazioneSostitutiva" for e in radice.iter()),
            "dichiarazioni": sum(1 for e in radice.iter() if nome(e) == "Frontespizio"),
            "quadri_ef": len(quadri),
            "ef8": testo(figlio(figlio(ef, "SezioneI_ImpostaIpotecaria"), "ImpostaIpotecariaDaVersare")),
            "ef14": testo(figlio(figlio(ef, "SezioneII_ImpostaCatastale"), "ImpostaCatastaleDaVersare")),
            "ef18bis": {nome(f): testo(f) for f in (ic if ic is not None else []) if nome(f)}}


def tipo_dichiarazione_xml(s: Sostitutiva | None) -> dict:
    """Parte iniziale di ``Frontespizio/TipoDichiarazione`` (prima di ``Devoluzione``)."""
    if s is None:
        return {"PrimaDichiarazione": "1"}
    return {"DichiarazioneSostitutiva": s.codice,
            "EstremiPrimaDichiarazione": {"Anno": s.anno, "Volume": s.volume, "Numero": s.numero}}


def rilievi(dati: dict) -> list[tuple[str, str, str, str]]:
    """Controlli di coerenza dei dati inseriti (usati anche dalla verifica della pratica)."""
    dec = None
    for p in dati.get("persone", []):
        if p.get("ruolo") == "defunto" and isinstance(p.get("data_decesso"), str):
            try:
                dec = date.fromisoformat(p["data_decesso"])
            except ValueError:
                dec = None
    return leggi(dati, dec)[1]


def netto(dovuto: Decimal | int, versato: int) -> Decimal:
    """Differenza non negativa fra imposta dovuta e gia' versata (righi EF8/EF14: «non puo' essere negativo»)."""
    d = Decimal(dovuto) - Decimal(versato)
    return d if d > 0 else Decimal(0)
