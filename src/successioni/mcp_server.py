"""Server MCP (stdio). Strumenti delimitati con schemi chiari; nessuna shell/SQL/lettura arbitraria.

Usa lo stesso Servizio e lo stesso archivio dell'interfaccia: lo stato vive nel file di archivio,
non nel processo del client. Le credenziali non transitano da qui.
"""
from __future__ import annotations

import functools
import sqlite3
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__, pdfa, schema as S
from .errori import DatiNonValidi, ErroreServizio
from .servizio import VERSIONE_REGOLE, Servizio

COPERTURA_NON_DISPONIBILE = [
    "copertura completa di tutti i casi SUC13", "verifica visiva della stampa del modello su tutti i quadri e gli allegati EG", "collaudo operativo completo",
    "acquisizione catastale Entratel", "invio automatico e download autenticato delle ricevute",
]


# Classificazione degli strumenti, in UN solo posto. Con la preferenza «Claude in sola lettura» (Impostazioni -> Operativita' e
# sicurezza; variabile SUCCESSIONI_MCP_SOLA_LETTURA=1) si eseguono solo gli strumenti di lettura. Fail-closed: uno strumento non
# elencato in STRUMENTI_LETTURA e' trattato come scrittura; un test verifica che ogni strumento registrato sia classificato.
# invio_stato e stato_elaborati restano di lettura ma possono allineare lo stato di una copia d'invio (obsoleta, esito finale
# di un tentativo): in sola lettura girano in consultazione (Archivio.sessione_letture) e quegli aggiornamenti si annullano.
STRUMENTI_LETTURA = frozenset({
    "capacita", "schema_dati", "elenca_pratiche", "leggi_pratica", "revisioni_pratica", "differenze_pratica",
    "verifica_pratica", "stato_quadri", "stato_elaborati", "invio_stato", "decodifica_codice_fiscale",
    "file_in_ingresso", "elenca_allegati", "diagnosi", "valori_catastali", "brogliaccio", "stima_imposte",
    "codice_comune", "tabelle_calcolo", "visura_stato", "quote_griglia", "agevolazioni_guidate",
    "documenti_lavoro", "testo_pagina", "fonti_pratica", "riscontri_pratica", "quadratura",
})
STRUMENTI_SCRITTURA = frozenset({
    "crea_pratica", "aggiorna_pratica", "esporta_xml", "controllo_ufficiale", "registra_esito_controllo", "backup_archivio", "stampa_modello",
    "invio_prepara", "importa_xml_telematico", "acquisisci_allegato", "prepara_pdfa", "suddividi_allegato",
    "riordina_allegati", "genera_albero_genealogico", "visura_carica", "visura_applica", "duplica_pratica",
    "quote_salva", "agevolazione_applica", "proponi_fonti", "proponi_riscontri",
})
MESSAGGIO_SOLA_LETTURA = ("Claude è in sola lettura: modifica disattivata nelle Impostazioni → Operatività e sicurezza. "
                          "Lo strumento non è stato eseguito e nulla è stato modificato.")


def _pagina(righe: list, limit: int, offset: int) -> dict:
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    parte = righe[offset:offset + limit]
    fine = offset + len(parte)
    return {"totale": len(righe), "offset": offset, "elementi": parte,
            "has_more": fine < len(righe), "next_offset": fine if fine < len(righe) else None}


def costruisci(servizio: Servizio | None = None) -> MCPServer:
    sv = servizio or Servizio()
    mcp = MCPServer("successioni", version=__version__, instructions=(
        "Compilazione di dichiarazioni di successione. Leggi sempre la pratica per ottenere la revisione, "
        "poi modifica con aggiorna_pratica passando revisione_attesa e una chiave_richiesta univoca. "
        "Importi come stringhe decimali con punto; quote come {num, den}. Usa {stato: da_confermare|assente|zero|"
        "non_applicabile} quando il dato non e' noto. I risultati di verifica_pratica sono controlli interni, "
        "non il controllo ufficiale dell'Agenzia."))

    def stato_sola_lettura() -> tuple[bool, str | None]:
        """(sola lettura?, motivo). Fail-closed: un file di configurazione che esiste ma non si legge o non e' valido vale
        sola lettura (i predefiniti permetterebbero la scrittura)."""
        from . import impostazioni
        st = impostazioni.stato_claude(sv.arch.base)     # stessa regola mostrata dall'interfaccia (/api/info, «claude»)
        return st["sola_lettura"], st["motivo"]

    def protetto(fn):
        scrittura = fn.__name__ not in STRUMENTI_LETTURA          # fail-closed: non classificato = scrittura

        @functools.wraps(fn)
        def w(*a, **k):
            attiva, motivo = stato_sola_lettura()
            if scrittura and attiva:
                raise ToolError("SOLA_LETTURA: " + MESSAGGIO_SOLA_LETTURA + (f" Motivo: {motivo}." if motivo else ""))
            try:
                # Una sola connessione di lettura per la chiamata, chiusa alla fine (a riposo nessun file aperto). In sola
                # lettura gli strumenti di lettura girano in CONSULTAZIONE: gli aggiornamenti interni dello stato (copia
                # d'invio diventata obsoleta, esito finale di un tentativo: invio_stato, stato_elaborati) si vedono nel
                # risultato ma vengono annullati, e l'archivio non cambia.
                with sv.arch.sessione_letture(consultazione=attiva):
                    return fn(*a, **k)
            except ErroreServizio as e:
                raise ToolError(f"{e.codice}: {e.messaggio} | {e.asdict()}") from None
            except sqlite3.OperationalError as e:
                if "locked" in str(e).lower() or "busy" in str(e).lower():
                    raise ToolError("ARCHIVIO_OCCUPATO: l'archivio e' occupato da un'altra operazione (interfaccia, backup): "
                                    "lo strumento non e' stato completato; riprovare tra qualche secondo.") from None
                raise ToolError(f"ARCHIVIO_NON_DISPONIBILE: archivio non accessibile ({str(e)[:200]}); eseguire diagnosi.") from None
            except OSError as e:
                raise ToolError(f"ERRORE_FILE: operazione su file non riuscita ({e.strerror or type(e).__name__}"
                                f"{': ' + str(e.filename) if getattr(e, 'filename', None) else ''}); file in uso in un altro "
                                "programma o cartella non accessibile.") from None
        return w

    LETTURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    SCRITTURA = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    LOCALE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)

    def tool(fn=None, *, ann=None):
        """Registra con prefisso di servizio (successioni_*) e annotazioni (suggerimenti, non garanzie di sicurezza).
        Senza `ann` l'annotazione deriva dalla classificazione: lettura solo se lo strumento e' in STRUMENTI_LETTURA."""
        def reg(f):
            a = ann or (LETTURA if f.__name__ in STRUMENTI_LETTURA else LOCALE)
            return mcp.tool(name="successioni_" + f.__name__, annotations=a)(protetto(f))
        return reg(fn) if fn else reg

    @tool
    def capacita() -> dict[str, Any]:
        """Versione, funzioni disponibili e casi non ancora coperti (da leggere prima di iniziare). 'sola_lettura' dice se gli
        strumenti di scrittura sono disattivati e 'motivo_sola_lettura' perche' (preferenza, variabile d'ambiente o file di
        configurazione illeggibile/non valido)."""
        attiva, motivo = stato_sola_lettura()
        return {"versione_applicazione": __version__, "versione_regole": VERSIONE_REGOLE,
                "funzioni": ["pratiche", "soggetti/beni/devoluzioni/passivita", "revisioni e differenze",
                             "allegati e conversione PDF/A", "verifica interna", "export XML nel perimetro coperto",
                             "controllo ufficiale locale se configurato",
                             "fonte dei dati e quadratura con i riscontri documentali (proposte da confermare)"],
                "non_disponibile": COPERTURA_NON_DISPONIBILE,
                "strumenti_pdfa": {"ghostscript": bool(pdfa.trova_gs()), "veraPDF": bool(pdfa.trova_verapdf())},
                "cartella_ingresso": str(sv.cartella_ingresso), "sola_lettura": attiva, "motivo_sola_lettura": motivo}

    @tool
    def schema_dati() -> dict[str, Any]:
        """Collezioni, campi e tipi ammessi (str, cf, data, quota, importo, enum, ref)."""
        return {"collezioni": S.COLLEZIONI, "aiuti_campi": S.AIUTI, "sezioni": list(S.SEZIONI),
                "stati_dato": ["assente", "zero", "non_applicabile", "da_confermare"],
                "operazioni": {"upsert": "{op, coll, id?, campi}", "remove": "{op, coll, id}",
                               "set": "{op, sezione, campi}"},
                "nota": "codici di diritto/qualifica provvisori fino al legame con gli XSD"}

    @tool
    def elenca_pratiche(limit: int = 50, offset: int = 0) -> dict:
        """Pratiche presenti con revisione corrente (paginato: limit, offset; has_more/next_offset nel risultato)."""
        return _pagina(sv.elenca(), limit, offset)

    @tool(ann=SCRITTURA)
    def crea_pratica(titolo: str, chiave_richiesta: str) -> dict:
        """Crea una pratica. Ripetere con la stessa chiave non crea duplicati."""
        return sv.crea_pratica(titolo, chiave=chiave_richiesta, autore="assistente", canale="mcp")

    @tool
    def leggi_pratica(pratica_id: str, revisione: int | None = None) -> dict:
        """Dati completi e revisione. Con 'revisione' legge una versione precedente."""
        return sv.leggi(pratica_id, revisione)

    # puo' rimuovere elementi (op 'remove'): distruttivo per la revisione corrente, ma ogni revisione resta nella storia
    @tool(ann=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
    def aggiorna_pratica(pratica_id: str, revisione_attesa: int, operazioni: list[dict], chiave_richiesta: str) -> dict:
        """Applica in modo atomico una lista di operazioni. Conflitto di revisione = nessuna modifica. Con op 'remove' toglie
        elementi dalla pratica: e' una modifica distruttiva della revisione corrente, ma le revisioni precedenti restano
        conservate (revisioni_pratica, leggi_pratica con 'revisione') e si possono confrontare o ripristinare. Con op 'ordina'
        ({op: 'ordina', coll, ids}) si cambia l'ordine delle righe di una collezione: 'ids' elenca tutte le righe nel nuovo ordine.
        Fonte del dato (facoltativa): in un'operazione upsert, o set della sezione opzioni, la chiave 'fonti' indica per ciascun
        campo il documento da cui viene: {"fonti": {"valore": {"allegato_id": "al_...", "pagina": 2, "estratto": "saldo al
        12/03/2026 euro 18.450,00"}}}; la chiave "*" vale per la riga intera. La fonte nasce 'proposta': la conferma il
        professionista nell'interfaccia. Senza 'fonti' la modifica resta valida (dato senza fonte). Le fonti non fanno parte
        della dichiarazione e non cambiano il file."""
        return sv.aggiorna(pratica_id, revisione_attesa, operazioni, chiave=chiave_richiesta,
                           autore="assistente", canale="mcp")

    @tool
    def revisioni_pratica(pratica_id: str, limit: int = 50, offset: int = 0) -> dict:
        """Cronologia delle revisioni (autore, canale, sommario), paginata."""
        return _pagina(sv.revisioni(pratica_id), limit, offset)

    @tool
    def differenze_pratica(pratica_id: str, da_revisione: int, a_revisione: int) -> list[str]:
        """Differenze tra due revisioni."""
        return sv.differenze(pratica_id, da_revisione, a_revisione)

    @tool
    def verifica_pratica(pratica_id: str) -> dict:
        """Controlli interni di forma e coerenza con percorso del dato; NON e' il controllo ufficiale."""
        return sv.verifica(pratica_id)

    @tool
    def stato_quadri(pratica_id: str) -> dict:
        """Stato di ogni quadro (vuoto, compilato, rilievi, non supportato, non selezionato) con i rilievi e il quadro di appartenenza. Dice se la pratica è finalizzabile nel perimetro supportato; non è il controllo ufficiale."""
        return sv.quadri(pratica_id)

    @tool
    def valori_catastali(pratica_id: str) -> dict:
        """Valore catastale proposto per ogni fabbricato e terreno: minimo non soggetto a rettifica (rendita +5% o reddito dominicale +25%, per il moltiplicatore della categoria, per la quota del defunto), con formula, fonti e il confronto con il valore dichiarato. Non modifica la pratica: per usarlo aggiornare beni.valore con aggiorna_pratica."""
        return sv.valori_catastali(pratica_id)

    @tool
    def brogliaccio(pratica_id: str) -> dict:
        """Brogliaccio di lavoro: beni con dati catastali, diritto, quota e valore; quote per bene con la somma (completa, manca, supera 1/1); beni attribuiti a ogni soggetto. Dati come inseriti, nessun calcolo d'imposta. Stessi dati del CSV e della pagina stampabile dell'interfaccia."""
        return sv.brogliaccio(pratica_id)

    @tool
    def tabelle_calcolo() -> dict:
        """Tabelle applicate dai calcoli del programma (aliquote e franchigie dell'imposta di successione, imposte ipotecaria e catastale, tasse e bolli del quadro EF, moltiplicatori catastali, coefficienti dell'usufrutto), ciascuna con fonte e decorrenza. Lette dai moduli di calcolo: sono i valori effettivamente usati, non una norma interpretata."""
        from .tabelle import NOTA, tabelle
        return {"tabelle": tabelle(), "nota": NOTA}

    @tool(ann=LOCALE)
    def esporta_xml(pratica_id: str, cf_fornitore: str | None = None, scopo: str = "completo") -> dict:
        """Genera XML SUC13 con gli allegati della pratica. Profilo in opzioni.fornitore: cf, tipo (1/10), impegno_codice (1/2), data_impegno (AAAA-MM-GG). Restituisce anche avvisi. Scopo completo: nessun file se mancano dati/casi; bozza_tecnica: file di prova incompleto. La validita XSD non prova PDF/A, conformita fiscale universale o accettazione ufficiale. Non invia nulla."""
        return sv.esporta(pratica_id, cf_fornitore=cf_fornitore, scopo=scopo)

    @tool
    def stato_elaborati(pratica_id: str) -> dict:
        """Stati separati di dati, file XML, validazione di schema, controllo ufficiale e trasmissione. Un esito diventa 'obsoleto' se cambia il dichiarato; una nota interna non lo invalida."""
        return sv.stato_elaborati(pratica_id)

    @tool(ann=LOCALE)
    def controllo_ufficiale(pratica_id: str) -> dict:
        """Esegue in locale il controllo ufficiale SUC13 sul file esportato aggiornato (se Java e componenti sono configurati; altrimenti passaggio manuale tracciato, esito da_collaudare). È un controllo locale: non sostituisce la verifica con i servizi dell'Agenzia e non trasmette nulla."""
        return sv.controllo_ufficiale_pratica(pratica_id)

    @tool
    def diagnosi() -> dict:
        """Diagnosi dell'ambiente in sola lettura: cartella dei dati, Java, componente di controllo SUC13 (con versione installata e confronto con quella provata), Ghostscript, veraPDF, Desktop Telematico, Entratel-Multifile, backup e collegamento di Claude. Ogni voce e' ok, avviso, errore o info, con il rimedio. Non esegue nulla dell'Agenzia."""
        from . import strumenti
        return strumenti.diagnosi(sv.arch)

    @tool(ann=LOCALE)
    def backup_archivio() -> dict:
        """Crea e verifica una copia di sicurezza dell'archivio (pratiche, allegati, file generati) nella cartella dei backup. Da fare prima di generare il file definitivo o di modifiche importanti. Restituisce percorso e dimensione; non cancella nulla."""
        return sv.backup_archivio("mcp")

    @tool(ann=LOCALE)
    def stampa_modello(pratica_id: str) -> dict:
        """Genera in locale il PDF del modello ministeriale compilato dallo stesso XML del file telematico completo e aggiornato, con il codice di stampa del componente ufficiale SUC13 (richiede Java e componente configurati). Restituisce pagine e impronta; il file si scarica dall'interfaccia. Prova locale: non e' una verifica con l'Agenzia ne' una firma; la fedelta' visiva va controllata per i quadri usati."""
        return sv.stampa_modello(pratica_id)

    @tool(ann=LOCALE)
    def invio_prepara(pratica_id: str, chiave_richiesta: str) -> dict:
        """Prepara la copia congelata per l'invio (file XML completo e aggiornato + controllo ufficiale). NON trasmette nulla e NON conferma: la conferma e la trasmissione si danno solo nell'interfaccia dell'app, dal professionista."""
        return sv.invio_prepara(pratica_id, chiave=chiave_richiesta)

    @tool
    def invio_stato(pratica_id: str) -> dict:
        """Copie congelate della pratica con stato, tentativi e prossimo passo richiesto. Una trasmissione in modalita' simulata non e' un invio all'Agenzia."""
        return sv.invio_stato(pratica_id)

    @tool
    def decodifica_codice_fiscale(codice_fiscale: str, ruolo: str | None = None) -> dict:
        """Dati anagrafici ricavabili da un codice fiscale di persona fisica (sesso, data di nascita, comune e provincia se le tabelle del componente SUC13 sono configurate), con controllo del carattere di controllo. E' un suggerimento da verificare: il secolo non e' nel codice e viene dedotto (ruolo 'defunto' per il defunto)."""
        from .codice_fiscale import decodifica
        return decodifica(codice_fiscale, ruolo=ruolo)

    @tool
    def codice_comune(nome: str, provincia: str | None = None) -> dict:
        """Codice catastale di un comune dal nome (ed eventualmente dalla sigla della provincia), dalle tabelle del componente SUC13 configurato. Esito: trovato (codice, nome, provincia), ambiguo (candidati: indicare la provincia), non_trovato o tabelle_assenti. Non modifica la pratica: per usarlo aggiornare beni.codice_comune con aggiorna_pratica."""
        from .codice_fiscale import cerca_codice_comune
        return cerca_codice_comune(nome, provincia)

    @tool
    def stima_imposte(data_decesso: str, eredi: list, immobili: list | None = None,
                      altri_beni: list | None = None, passivita: list | None = None,
                      circoscrizioni: int = 1) -> dict:
        """Calcolatrice rapida: STIMA delle imposte (successione per erede con franchigia e aliquota, ipotecaria, catastale, tassa ipotecaria, bollo) senza creare ne' modificare pratiche. Usa i motori di calcolo del programma su una pratica sintetica in memoria. eredi: [{grado (codice GradoParentela, es. '01' coniuge, '02' figlio, '10' fratello), quota ('1/2', facoltativa: senza quote si usano quelle di legge), disabile (bool)}]; immobili: [{tipo 'fabbricato'|'terreno', valore, oppure rendita + categoria (es. 'A/2') o reddito_dominicale per il valore catastale, prima_casa (bool), quota_defunto}]; altri_beni: [{tipo 'CR'|'AB'|'DN', valore}]; passivita: [{tipo (codice 1-12, predefinito 12 «altre passivita'»), importo, per i tipi 3/4/5/7 anche immobile o altro_bene: numero (da 1) del bene di riferimento; il mutuo (3) solo su un immobile}]. Importi con centesimi arrotondati all'euro per la stima. I casi non coperti tornano in 'non_stimabile' con il motivo. Non sostituisce la dichiarazione ne' il controllo ufficiale."""
        from .calcolatrice import stima
        return stima({"data_decesso": data_decesso, "eredi": eredi, "immobili": immobili or [], "altri_beni": altri_beni or [],
                      "passivita": passivita or [], "circoscrizioni": circoscrizioni})

    @tool
    def file_in_ingresso() -> list[str]:
        """File che l'utente ha messo nella cartella d'ingresso e che possono essere acquisiti."""
        return sorted(p.name for p in sv.cartella_ingresso.iterdir() if p.is_file())

    @tool(ann=LOCALE)
    def importa_xml_telematico(nome_file: str, titolo: str | None = None, chiave_richiesta: str | None = None) -> dict:
        """Crea una nuova pratica da XML SUC13 nella cartella d'ingresso. Rifiuta campi non conservabili; non invia.
        Con 'chiave_richiesta' (consigliata) ripetere la chiamata, per esempio dopo un timeout, restituisce la stessa
        pratica ('ripetuta': true) invece di crearne un'altra; la stessa chiave con un file o titolo diverso e' un errore."""
        p = (sv.cartella_ingresso / nome_file).resolve()
        if not p.is_relative_to(sv.cartella_ingresso.resolve()) or not p.is_file() or p.stat().st_size > 60_000_000:
            raise DatiNonValidi("file non disponibile nella cartella d'ingresso o oltre 60 MB (stesso limite dell'interfaccia)")
        return sv.importa_xml_telematico(p.read_bytes(), titolo=titolo, autore="assistente", canale="mcp",
                                         chiave=chiave_richiesta)

    @tool(ann=SCRITTURA)
    def duplica_pratica(pratica_id: str, titolo: str | None = None, chiave_richiesta: str | None = None) -> dict:
        """Crea una nuova pratica con gli stessi dati di quella indicata (per una sostitutiva o un caso simile), con l'origine
        dei dati conservata. Allegati e documenti EG, preventivo, file generati, controlli e invii non si copiano."""
        return sv.duplica_pratica(pratica_id, titolo, chiave=chiave_richiesta, autore="assistente", canale="mcp")

    @tool(ann=SCRITTURA)
    def visura_carica(pratica_id: str, nome_file: str) -> dict:
        """Legge il PDF delle «Risultanze catastali» di Entratel (ricerca per soggetto, salvato dal browser) messo nella
        cartella d'ingresso: conserva l'originale e restituisce gli immobili letti con la proposta per la pratica. Non scrive
        nella pratica. Piu' PDF (fabbricati, terreni, altre province) si sommano nella stessa pratica."""
        p = (sv.cartella_ingresso / nome_file).resolve()
        if not p.is_relative_to(sv.cartella_ingresso.resolve()) or not p.is_file() or p.stat().st_size > 20_000_000:
            raise DatiNonValidi("file non disponibile nella cartella d'ingresso o oltre 20 MB")
        return sv.visura_carica(pratica_id, p.read_bytes(), nome=p.name)

    @tool
    def visura_stato(pratica_id: str) -> dict:
        """Immobili letti dalle visure caricate nella pratica, con l'esito per ciascuno (nuovi, aggiornati, invariati, conflitti)
        e le segnalazioni (situazione da verificare alla data del decesso, limiti della ricerca). Nessuna scrittura."""
        return sv.visura_stato(pratica_id)

    @tool(ann=SCRITTURA)
    def visura_applica(pratica_id: str, revisione_attesa: int, chiavi_immobili: list[str],
                       chiave_richiesta: str | None = None) -> dict:
        """Aggiunge alla pratica gli immobili scelti fra quelli di visura_stato (campo 'chiave'), con origine «acquisito». I
        dati inseriti o confermati dall'utente non vengono sovrascritti. Leggere prima la pratica per la revisione."""
        return sv.visura_applica(pratica_id, revisione_attesa, chiavi_immobili, chiave=chiave_richiesta, canale="mcp")

    @tool
    def quote_griglia(pratica_id: str) -> dict:
        """Quote di devoluzione in griglia: una riga per bene e diritto, una colonna per erede o legatario, con la somma di
        riga (completa a 1/1) e l'agevolazione di ogni cella. Stessi dati del quadro DV. Nessuna scrittura."""
        return sv.quote_griglia(pratica_id)

    @tool(ann=SCRITTURA)
    def quote_salva(pratica_id: str, revisione_attesa: int, celle: list[dict], chiave_richiesta: str | None = None) -> dict:
        """Scrive piu' quote in una volta. Ogni cella: {bene_id, persona_id, diritto (es. '1'), quota ('1/3' o {num, den})};
        quota vuota o '0' toglie la riga di devoluzione, una cella nuova la crea. Una sola revisione per tutte le celle."""
        return sv.quote_salva(pratica_id, revisione_attesa, celle, chiave=chiave_richiesta, autore="assistente", canale="mcp")

    @tool
    def agevolazioni_guidate(pratica_id: str) -> dict:
        """Codici di agevolazione proposti (con i quadri in cui l'esportazione li supporta) e, per ogni bene, i beneficiari
        con l'agevolazione gia' indicata. Nessuna scrittura."""
        return sv.agevolazioni_guidate(pratica_id)

    @tool(ann=SCRITTURA)
    def agevolazione_applica(pratica_id: str, revisione_attesa: int, codice: str | None, beni: list[str], persone: list[str],
                             chiave_richiesta: str | None = None) -> dict:
        """Scrive il codice di agevolazione (vuoto per toglierlo) sulle righe di devoluzione dei beni e dei soggetti scelti.
        Non crea righe: le coppie senza devoluzione tornano in 'senza_devoluzione'. I controlli restano all'esportazione."""
        return sv.agevolazione_applica(pratica_id, revisione_attesa, codice, beni, persone, chiave=chiave_richiesta,
                                       autore="assistente", canale="mcp")

    @tool(ann=SCRITTURA)
    def registra_esito_controllo(pratica_id: str, file_dgn: str, file_log_schema: str, file_wri: str | None = None,
                                 conferma_associazione: bool = False) -> dict:
        """Chiude il controllo ufficiale eseguito A MANO con il programma dell'Agenzia: legge dalla cartella d'ingresso i file
        originali prodotti (.dgn, _logSchema.xml, .wri facoltativo) e li associa al file corrente della pratica. Vale solo se il
        controllo e' in attesa del diagnostico (stato_elaborati: controllo_ufficiale.stato_job = 'attesa_diagnostico'). Non e'
        una verifica dell'Agenzia: registra l'esito che il professionista ha ottenuto sul proprio computer."""
        def leggi(nome):
            if not nome:
                return None
            p = (sv.cartella_ingresso / nome).resolve()
            if not p.is_relative_to(sv.cartella_ingresso.resolve()) or not p.is_file() or p.stat().st_size > 20_000_000:
                raise DatiNonValidi(f"file «{nome}» non disponibile nella cartella d'ingresso o oltre 20 MB")
            return p.read_bytes()
        return sv.registra_diagnostico_controllo(pratica_id, dgn=leggi(file_dgn), log_schema=leggi(file_log_schema),
                                                 wri=leggi(file_wri), conferma_associazione=conferma_associazione)

    @tool(ann=SCRITTURA)
    def acquisisci_allegato(pratica_id: str, nome_file: str, tipo_eg: str | None = None,
                            finalita: str | None = None, persona_id: str | None = None,
                            chiave_richiesta: str | None = None, uso: str = "eg") -> dict:
        """Acquisisce un file della cartella d'ingresso come originale; tipo e finalita' li indica il chiamante.
        uso 'eg' (predefinito): documento per il quadro EG; uso 'lavoro': documento di lavoro (lettera della banca, estratto
        conto, appunto) che resta nella pratica come fonte dei dati e non entra mai nel file (senza tipo_eg).
        Idempotente: se la pratica ha gia' un originale con lo stesso contenuto (impronta), nome, tipo, finalita' e persona,
        restituisce quello ('gia_presente': true) senza duplicarlo. Con 'chiave_richiesta' una ripetizione restituisce la
        stessa risposta ('ripetuta': true); la stessa chiave con argomenti diversi e' un errore."""
        return sv.acquisisci_da_ingresso(pratica_id, nome_file, tipo_eg=tipo_eg, finalita=finalita,
                                         persona_id=persona_id, chiave=chiave_richiesta, riusa_identico=True, uso=uso)

    # puo' rimuovere l'originale (sostituisci_originale=True): distruttivo; una seconda chiamata riusa il PDF/A gia' creato
    @tool(ann=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
    def prepara_pdfa(allegato_id: str) -> dict:
        """Crea il derivato PDF/A-1b dell'originale e lo valida. 'conforme' solo con veraPDF; altrimenti 'non_verificato'.
        Una seconda chiamata sullo stesso originale restituisce il PDF/A gia' creato (nessun doppione). Senza avvisi di rischio i
        righi del quadro EG passano al PDF/A e l'originale viene rimosso; con firma o testo/aspetto divergenti l'originale resta."""
        return sv.prepara_pdfa(allegato_id, sostituisci_originale=True, canale="mcp")

    @tool(ann=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
    def riordina_allegati(pratica_id: str) -> dict:
        """Toglie i doppioni degli allegati: una sola versione PDF/A per documento, righi EG spostati sul PDF/A, originali
        gia' convertiti rimossi."""
        return sv.riordina_allegati(pratica_id, canale="mcp")

    # puo' scollegare dal rigo EG6 un albero caricato a mano (solo con sostituisci_manuale) ed elimina alberi GENERATI non piu' usati
    @tool(ann=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False))
    def genera_albero_genealogico(pratica_id: str, sostituisci_manuale: bool = False, forza: bool = False) -> dict:
        """Genera dai dati della pratica l'albero genealogico (quadro EG, rigo EG6): defunto, coniuge, discendenti, ascendenti e
        collaterali con nome, cognome, luogo e data di nascita e grado di parentela (Fascicolo I p. PDF 6), rappresentati premorti
        o rinunciatari, data di redazione e dichiarante. Il PDF viene convertito in PDF/A e collegato all'unico rigo EG6. Non
        inventa dati: quelli mancanti sono scritti come tali e restituiti in 'mancanti'. Con dati invariati restituisce
        'gia_aggiornato' (salvo forza=true). Se il rigo EG6 contiene un albero caricato a mano risponde 'conferma_richiesta':
        chiedere all'utente prima di ripetere con sostituisci_manuale=true (il file manuale resta fra i documenti, non si cancella)."""
        return sv.genera_albero_genealogico(pratica_id, sostituisci_manuale=sostituisci_manuale, forza=forza, canale="mcp")

    @tool(ann=LOCALE)
    def suddividi_allegato(allegato_id: str, limite_byte: int | None = None) -> dict:
        """Riduce o suddivide un allegato oltre il limite (5 MB per file secondo le specifiche): registra le parti come derivati, l'originale resta invariato. Le parti sono rivalidate e nessuna pagina viene persa."""
        return sv.suddividi_allegato(allegato_id, limite_byte)

    @tool
    def elenca_allegati(pratica_id: str) -> list[dict]:
        """Originali e derivati con analisi e rapporto."""
        return sv.elenca_allegati(pratica_id)

    @tool
    def documenti_lavoro(pratica_id: str) -> list[dict]:
        """Documenti di lavoro della pratica (non allegati alla dichiarazione, mai nel file XML): nome, stato del testo
        (disponibile, parziale, assente, non_leggibile; numero di pagine) e quante fonti li citano. Anche i documenti del
        quadro EG (elenca_allegati) si possono citare come fonte."""
        return sv.documenti_lavoro(pratica_id)

    @tool
    def testo_pagina(allegato_id: str, pagina: int) -> dict:
        """Testo di una pagina di un documento della pratica (di lavoro o del quadro EG), letto in locale. 'metodo': testo
        (dal PDF), ocr, nessuno (scansione senza OCR: testo vuoto con avviso). Serve a indicare la fonte di un dato con
        pagina ed estratto; il programma non estrae dati dal documento."""
        from . import impostazioni
        if not impostazioni.preferenze(sv.arch.base).get("mcp_testo_documenti", True):
            raise DatiNonValidi("la lettura del testo dei documenti da parte di Claude e' disattivata nelle Impostazioni "
                                "(Operativita' e sicurezza)")
        return sv.testo_pagina(allegato_id, pagina)

    @tool
    def fonti_pratica(pratica_id: str, stato: str | None = None, quadro: str | None = None) -> dict:
        """Registro delle fonti della pratica: per ogni dato il documento, la pagina, l'estratto, chi l'ha proposto e lo stato
        (proposta, confermata, da_riconfermare se il valore e' cambiato dopo la conferma, rifiutata, superata). 'riepilogo' e
        'senza_fonte' dicono quali dati non hanno ancora una fonte. Filtri facoltativi: stato, quadro (es. 'EB'). Il registro
        e' di lavoro: non fa parte della dichiarazione."""
        return sv.fonti_pratica(pratica_id, stato, quadro)

    @tool(ann=SCRITTURA)
    def proponi_fonti(pratica_id: str, fonti: list[dict], chiave_richiesta: str) -> dict:
        """Propone la fonte di dati GIA' presenti, senza modificarli: fonti = [{percorso, allegato_id, pagina, estratto}], con
        percorso come 'beni[b_xxx].valore' (un campo), 'beni[b_xxx]' (riga intera) o 'opzioni....'. L'estratto e' breve (al
        massimo 300 caratteri) e riporta le parole del documento. La pratica non cambia (stessa revisione, stesso file). Le
        fonti nascono 'proposta': conferma e rifiuto sono del professionista nell'interfaccia, non di Claude."""
        return sv.proponi_fonti(pratica_id, fonti, chiave=chiave_richiesta, autore="assistente", canale="mcp")

    @tool
    def riscontri_pratica(pratica_id: str, stato: str | None = None, tipo: str | None = None) -> dict:
        """Registro dei riscontri documentali della pratica: i fatti letti nei documenti (saldo di un rapporto, titolo,
        intestazione di un immobile, passivita', valore di un bene, eredi, decesso) con documento, pagina, estratto, righi
        collegati e stato (proposto, confermato, rifiutato, superato). 'tipi' elenca per ogni tipo i campi ammessi, quelli
        obbligatori e i quadri dei righi a cui si collega: leggilo prima di proporre. Filtri facoltativi: stato, tipo. Il
        registro e' di lavoro: non fa parte della dichiarazione."""
        return sv.riscontri_pratica(pratica_id, stato, tipo)

    @tool
    def quadratura(pratica_id: str) -> dict:
        """Quadratura prima dell'invio: confronta i dati della pratica con i riscontri documentali CONFERMATI. 'esito':
        quadra, quadra_con_punti_aperti, non_quadra, nessun_confronto. 'confronti' = confronti eseguiti (esito quadra,
        arrotondamento, sostanziale) con valore del documento, valore atteso, valore dichiarato, differenza, percorso del
        dato, documento e pagina; 'punti_aperti' = differenze sostanziali, documenti discordi, riscontri senza rigo o da
        confermare; 'non_verificato' = righi senza riscontro o confronti senza un termine. Una differenza sotto la soglia
        (soglia_centesimi, per ogni importo arrotondato) e' un arrotondamento. Sola lettura: non corregge nulla e non
        calcola imposte."""
        return sv.quadratura(pratica_id)

    @tool(ann=SCRITTURA)
    def proponi_riscontri(pratica_id: str, riscontri: list[dict], chiave_richiesta: str) -> dict:
        """Propone riscontri documentali: riscontri = [{tipo, allegato_id, pagina, estratto, contenuto, righe}]. 'contenuto'
        ha i campi del tipo (vedi riscontri_pratica, 'tipi'): importi come stringhe decimali con punto, quote come {num, den},
        date aaaa-mm-gg; riporta cio' che e' scritto nel documento, senza calcoli (la quota di cointestazione e' quella che
        il documento indica). 'righe' = righi che dichiarano quel fatto, per esempio ["beni[b_xxx]"] (lista vuota se non
        lo sai; eredi e decesso non hanno righi). L'estratto e' breve (al massimo 300 caratteri). La pratica non cambia
        (stessa revisione, stesso file). I riscontri nascono 'proposto': conferma, rifiuto, correzione e collegamento ai
        righi sono del professionista nell'interfaccia; finche' non sono confermati non entrano nella quadratura."""
        return sv.proponi_riscontri(pratica_id, riscontri, chiave=chiave_richiesta, autore="assistente", canale="mcp")

    return mcp


def main():
    costruisci().run("stdio")


if __name__ == "__main__":
    main()
