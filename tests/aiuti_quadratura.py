"""Aiuti comuni ai test della quadratura. Solo dati sintetici.

``caso_quadra()``: ``caso_titoli`` con in piu' un titolo esente (parte esente del fondo), e un riscontro confermato per
ogni rigo, per gli eredi e per il decesso, tutti coerenti con la pratica. I valori attesi sono calcolati a mano qui."""
import copy

from telematico_casi import CF_ANNA, CF_DEFUNTO, CF_LUCA, _titolo, caso_titoli

CF_TERZO = "VRDPLA60A01H501X"      # codice sintetico (non verificato: nei confronti conta solo l'uguaglianza)

#: Totali EE del caso, calcolati a mano: immobili 126000 + 15000; titoli 10000 + 6000 + 4000; altri beni 20000;
#: passivo 2000 + 30000.
EE_QUADRA = {"TotaleValoreImmobili": "141000", "TotaleValoreTitoli": "20000", "TotaleValoreAltriBeni": "20000",
             "TotaleAttivo": "181000", "TotalePassivo": "32000", "TotaleValoreAsseEreditarioNetto": "149000"}


def dati_quadra() -> dict:
    d = caso_titoli()
    d["beni"].append(_titolo("b_btp00001", "3", "Quota esente del fondo: titoli di Stato (sintetico)", "4000"))
    return d


def riscontro(rid, tipo, contenuto, righe=(), *, stato="confermato", allegato="al_doc00001", pagina=1, documento="documento.pdf"):
    return {"id": rid, "tipo": tipo, "contenuto": contenuto, "righe": list(righe), "stato": stato, "allegato_id": allegato,
            "pagina": pagina, "estratto": "", "documento": documento}


def riscontri_quadra() -> list[dict]:
    uno = {"num": 1, "den": 1}
    return [
        riscontro("ri_conto", "saldo_rapporto", {"istituto": "Banca Esempio", "rapporto": "c/c 123", "data": "2025-03-10",
                                                  "saldo": "20000.00", "quota": uno}, ["beni[b_conto001]"]),
        riscontro("ri_azioni", "titolo", {"descrizione": "Azioni Alfa", "valore_imponibile": "10000.00", "quota": uno},
                  ["beni[b_azioni01]"]),
        riscontro("ri_fondo", "titolo", {"descrizione": "Fondo comune", "valore_imponibile": "6000.00", "valore_esente": "4000.00",
                                         "totale": "10000.00", "quota": uno}, ["beni[b_fondo001]", "beni[b_btp00001]"]),
        riscontro("ri_casa", "intestazione_immobile", {"catasto": "F", "comune": "Roma", "foglio": "100", "particella": "200",
                  "subalterno": "3", "intestatari": [{"nome": "ROSSI MARIO", "codice_fiscale": CF_DEFUNTO, "diritto": "1",
                                                      "quota": uno}]}, ["beni[b_casa0001]"]),
        riscontro("ri_terreno", "intestazione_immobile", {"catasto": "T", "comune": "Roma", "foglio": "10", "particella": "20",
                  "intestatari": [{"nome": "ROSSI MARIO", "codice_fiscale": CF_DEFUNTO, "diritto": "proprieta", "quota": "50/100"},
                                  {"nome": "VERDI PAOLA", "codice_fiscale": CF_TERZO, "diritto": "proprieta", "quota": "1/2"}]},
                  ["beni[b_terr0001]"]),
        riscontro("ri_mediche", "passivita", {"creditore": "Clinica Esempio", "importo": "2000.00", "quota": uno},
                  ["passivita[ps_medic01]"]),
        riscontro("ri_mutuo", "passivita", {"creditore": "Banca Esempio", "importo": "30000.00", "quota": uno},
                  ["passivita[ps_mutuo01]"]),
        riscontro("ri_eredi", "eredi", {"origine": "atto_notorio", "elenco": [
            {"cognome": "Rossi", "nome": "Anna", "codice_fiscale": CF_ANNA},
            {"cognome": "ROSSI", "nome": "luca", "codice_fiscale": CF_LUCA}]}),
        riscontro("ri_decesso", "decesso", {"cognome": "Rossi", "nome": "Mario", "codice_fiscale": CF_DEFUNTO,
                                            "data_nascita": "1940-01-01", "data_decesso": "2025-03-10", "comune_decesso": "ROMA"}),
    ]


def caso_quadra():
    return dati_quadra(), riscontri_quadra(), dict(EE_QUADRA)


def cambia(riscontri, rid, **campi):
    """Copia dei riscontri con i campi del contenuto di ``rid`` cambiati (``righe=`` e ``stato=`` cambiano il riscontro)."""
    out = copy.deepcopy(riscontri)
    r = next(x for x in out if x["id"] == rid)
    for k, v in campi.items():
        if k in ("righe", "stato", "allegato_id"):
            r[k] = v
        else:
            r["contenuto"][k] = v
    return out


def codici_aperti(q) -> set:
    return {v["codice"] for v in q["punti_aperti"]}


def codici_non_verificati(q) -> set:
    return {v["codice"] for v in q["non_verificato"]}
