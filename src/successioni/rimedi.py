"""Rimedio per ogni rilievo dei controlli interni: dice dove intervenire e con quale comando.

Il testo non contiene regole fiscali: indica solo il quadro, la scheda o il comando da usare. Le regole restano nei
controlli che producono il rilievo (schema.py, quadri.py, telematico/). Un codice non elencato non ha rimedio (None):
l'interfaccia mostra soltanto il messaggio del controllo.
"""
from __future__ import annotations

import re

_DATO_NON_NOTO = "Per un dato non noto scrivi «?» (da confermare), «assente», «zero» o «non applicabile»."

RIMEDI: dict[str, str] = {
    "CF_MANCANTE": "Apri il soggetto nel quadro {quadro} e inserisci il codice fiscale. " + _DATO_NON_NOTO,
    "DEFUNTO_NON_UNICO": "Nel quadro AN deve esserci un solo soggetto con ruolo «defunto»: inseriscilo se manca, "
                         "oppure correggi il ruolo dei soggetti in piu'.",
    "DEVOLUZIONI_ECCEDENTI": "Nel quadro DV riduci le quote delle righe di questo bene e diritto: insieme non possono "
                             "superare 1/1. La somma per bene si vede nella scheda del bene.",
    "DEVOLUZIONI_INCOMPLETE": "Nel quadro DV aggiungi la riga dell'erede o legatario mancante, oppure correggi le quote "
                              "fino a 1/1. La somma per bene si vede nella scheda del bene.",
    "IDENTIFICATIVI_CATASTALI_INCOMPLETI": "Nella scheda dell'immobile (quadro {quadro}) indica foglio e particella come "
                                           "risultano dalla visura.",
    "VALORE_NON_VALIDO": "Correggi il campo indicato nel quadro {quadro}. " + _DATO_NON_NOTO,
    "DATO_MANCANTE": "Compila il campo indicato nel quadro {quadro}.",
    "CAMPO_SCONOSCIUTO": "Il campo non fa parte dello schema della pratica: toglilo con aggiorna_pratica (operazione "
                         "remove) dal client MCP che lo ha scritto.",
    "VISURA_SENZA_DATA": "Nella scheda dell'immobile (quadro {quadro}) indica la data della visura catastale usata.",
    "VISURA_VECCHIA": "Scarica una visura catastale aggiornata, controlla i dati dell'immobile e aggiorna la data della "
                      "visura nella scheda (quadro {quadro}). Il limite in giorni si cambia in Impostazioni.",
    "QUADRO_NON_SUPPORTATO": "Se il quadro {quadro} non serve, deselezionalo dalla sua pagina. Se serve, la dichiarazione "
                             "va completata con un altro strumento: il programma conserva la bozza.",
    "DATI_IN_QUADRO_NON_ATTIVO": "Seleziona il quadro {quadro} se quei dati vanno dichiarati, altrimenti elimina le righe "
                                 "dal quadro.",
    "ALLEGATO_OBBLIGATORIO_MANCANTE": "Nel quadro EG, riquadro «Aggiungi un documento», carica il file e scegli il rigo indicato "
                                      "nel messaggio: viene convertito in PDF/A. Per l'albero genealogico (rigo EG6) puoi "
                                      "anche usare «Genera albero genealogico dai dati».",
    "ALLEGATO_NON_CONFORME": "Nel quadro EG premi «Converti in PDF/A» accanto al documento, poi rigenera il file.",
    "QUADRO_OBBLIGATORIO_NON_SUPPORTATO": "Compila i dati da cui il programma genera il quadro {quadro} (vedi il "
                                          "messaggio); se il caso non e' supportato la dichiarazione va completata con un "
                                          "altro strumento.",
    "VALORE_SOTTO_CATASTALE": "Nella scheda dell'immobile (quadro {quadro}) controlla il valore: «Usa il valore catastale» "
                              "inserisce il minimo proposto, altrimenti resta il valore indicato da te.",
    # avvisi di qualita' dei dati (qualita.py)
    "SPAZI_ANOMALI": "Riscrivi il campo nel quadro {quadro} senza spazi doppi, iniziali o finali.",
    "CF_CONTROLLO_ERRATO": "Ricopia il codice fiscale dal documento o dalla tessera sanitaria (quadro {quadro}).",
    "CF_INCOERENTE": "Controlla sul documento quale dato e' giusto e correggi il codice fiscale o il campo indicato "
                     "(quadro {quadro}).",
    "CF_DUPLICATO": "Lo stesso soggetto e' inserito due volte: elimina la riga in piu' nel quadro {quadro} e collega le sue "
                    "devoluzioni alla riga che resta.",
    "NATO_DOPO_IL_DECESSO": "Controlla la data di nascita nel quadro {quadro}; se e' corretta (concepito) l'avviso si puo' "
                            "ignorare.",
    "DATE_INCOERENTI": "Controlla data di nascita e data del decesso del defunto nel quadro AN.",
    "PROVINCIA_INCOERENTE": "Correggi la provincia o il codice comune nella scheda dell'immobile (quadro {quadro}).",
    "QUOTE_DI_LEGGE_NON_VERIFICATE": "Indica nel quadro DV le quote di ciascun erede come risultano dalla devoluzione: "
                                     "il programma non le ricava per questa configurazione di eredi.",
    "DEVOLUZIONE_MANCANTE": "Nel quadro DV indica chi riceve il bene (erede o legatario) e con quale quota; per più beni "
                            "insieme usa la vista «Griglia» del quadro DV.",
    "SOGGETTO_SENZA_DEVOLUZIONE": "Nel quadro DV indica almeno un bene che questo soggetto riceve, con la sua quota.",
}


def _importo_it(intero: str, decimali: str) -> str:
    """«1234» e «5» -> «1.234,5» (scrittura italiana dell'importo citato nel messaggio)."""
    segno, cifre = ("-", intero[1:]) if intero.startswith("-") else ("", intero)
    gruppi = []
    while len(cifre) > 3:
        gruppi.insert(0, cifre[-3:])
        cifre = cifre[:-3]
    return segno + ".".join([cifre, *gruppi]) + "," + decimali


#: messaggi dei controlli del file riscritti per il professionista (richiesta dell'11/12/2026: «avvisi leggibili»). Il senso
#: resta quello del controllo che li produce (telematico/): cambia solo la forma, senza nomi di tipi del tracciato o di
#: strutture interne. Un messaggio che non corrisponde resta com'e'.
_LEGGIBILI: list[tuple[re.Pattern, object]] = [
    (re.compile(r"^dato obbligatorio$"), "da compilare"),
    (re.compile(r"(-?\d+)\.(\d+): il tracciato ammette solo euro interi \(DatoNP_Type\); indicare il valore gia' "
                r"arrotondato all'unita' di euro come chiedono le istruzioni"),
     lambda m: f"ha i centesimi ({_importo_it(m.group(1), m.group(2))}). Nel file vanno euro interi: scrivilo arrotondato "
               "all'unità di euro, come chiedono le istruzioni"),
    (re.compile(r"(-?\d+): DatoNP_Type ammette solo interi >= 1 \(un importo nullo non si indica\)"),
     lambda m: f"{m.group(1)}: nel file vanno importi di almeno 1 euro (un importo nullo non si indica)"),
    (re.compile(r"^attesa lista di \{persona_id, quota\}$"),
     "manca l'elenco di chi sostiene il debito: con «Aggiungi ripartizione» indica ogni erede e la sua quota"),
    (re.compile(r"^in presenza del quadro EA la sezione devoluzione deve essere compilata$"),
     "manca a chi va il bene: indica chi lo riceve (erede o legatario) e con quale quota"),
    (re.compile(r"^manca il dichiarante \(ruolo 'presentatore' o riferimento "
                r"opzioni\.telematico\.dichiarazione\.presentatore\.persona_id\)$"),
     "manca il dichiarante: compila «Anagrafica del presentatore» (dati generali)"),
    (re.compile(r"^la casella firma del dichiarante deve essere confermata esplicitamente \(true\)$"),
     "spunta «firma del dichiarante» (dati generali, sezione «Firme, attestazione e volture»)"),
    # codice fiscale: il riferimento al componente ufficiale da cui viene la regola resta nella documentazione, non a video
    (re.compile(r"^([A-Z0-9]{16}): carattere di controllo errato \(atteso ([A-Z])\)"),
     lambda m: f"{m.group(1)}: il carattere di controllo non torna (con i primi 15 caratteri sarebbe «{m.group(2)}»): "
               "ricopia il codice dal documento"),
    (re.compile(r"\s+-\s+[\w.]+\.jar\b.*$", re.S), ""),
    (re.compile(r"^opzioni\.telematico\.dichiarazione\.[a-z_.]+:\s*"), ""),
    (re.compile(r"\(la legge estera non e' ancora mappata\)"), "(la legge estera non è ancora gestita dal programma)"),
    (re.compile(r"\s*\([A-Za-z]+_Type\)"), ""),
]


def leggibile(messaggio: str) -> str:
    """Messaggio di un controllo del file in parole semplici (vedi ``_LEGGIBILI``)."""
    m = str(messaggio or "")
    for patt, sost in _LEGGIBILI:
        m = patt.sub(sost, m)
    return m


def rimedio(codice: str, quadro: str | None) -> str | None:
    """Testo del rimedio per il codice del rilievo, con il quadro in cui intervenire."""
    t = RIMEDI.get(codice)
    if t is None:
        return None
    return t.format(quadro=quadro or "AN")
