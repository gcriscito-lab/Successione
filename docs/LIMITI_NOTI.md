# Successioni: cosa fa e cosa non fa ancora (versione 0.6)

Pagina per chi valuta il programma prima di usarlo o di acquistarlo. Riassume `docs/MATRICE_COPERTURA.md` (il dettaglio con
fonti e prove) senza aggiungere regole: dove questa pagina e la matrice non coincidono, vale la matrice. Aggiornata il
13/12/2026.

## Come si comporta con un caso non gestito

Il programma non produce mai un file telematico parziale presentandolo come completo. Se la pratica richiede un caso che non
gestisce, l'esportazione viene bloccata con il motivo, e la pratica resta salvata come bozza. Si puo' produrre una «bozza
tecnica» dichiaratamente incompleta, che non va trasmessa.

## Che cosa vuol dire «provato»

| Livello | Significato |
|---|---|
| Collaudato con l'Agenzia | Accettato dai servizi dell'Agenzia delle Entrate. **Oggi nessuna voce e' a questo livello.** |
| Controllo locale | Il file supera il controllo ufficiale SUC13 eseguito sul PC, su casi di prova. Non e' un invio. |
| Prove interne | Coperto dalle prove automatiche del programma e dallo schema XSD. |

## Da collaudare sul campo (servono una pratica vera e le credenziali dello studio)

- Controllo con Desktop Telematico su una pratica reale.
- Primo invio con Entratel-Multifile e lettura delle ricevute vere.
- Acquisizione catastale tramite Entratel.
- Dichiarazione sostitutiva di una pratica realmente registrata.
- OCR dei documenti con Tesseract.

Finche' queste prove mancano, il programma prepara e controlla il file; la trasmissione resta sotto la responsabilita' del
professionista, che verifica il file con gli strumenti dell'Agenzia.

## Casi che bloccano l'esportazione (elenco non completo: vedi la matrice)

Soggetti e cariche
- Trust (soggetto tipo 5) e trustee (carica 9); Stato come erede (tipo 36).
- Stesso soggetto su piu' righi quando l'imposta dipende dall'ordine delle quote.

Quote e diritti
- Devoluzione per legge oltre i fratelli e loro discendenti; rappresentazione degli ascendenti.
- Accrescimento per rinuncia: le quote di legge si applicano ai soli beneficiari.
- Usufrutto e nuda proprieta': solo per decessi dal 2025 e con devoluzione per testamento (o legge estera); altri diritti
  diversi dalla piena proprieta' non sono gestiti.

Beni
- Fabbricato rurale senza valore proprio; graffati, rendita proposta e immobili aziendali nei beni tavolari (EM).
- Comuni tavolari fuori da BZ, TN, GO, TS: indicazione manuale.
- Passivita' collegata a un titolo esente; titoli con parte esente e parte imponibile sullo stesso rigo.
- Piu' navi o aeromobili nel quadro EH.
- Prima casa: codici Y e Z senza P; diritto di abitazione su EM, A/11, F/3.
- Riduzioni art. 25: le combinazioni elencate in `docs/regole/riduzioni_art25.md` §7.

Imposte e pagamenti
- Imposta di successione calcolata solo per successioni dal 1° gennaio 2025; dal 3/10/2006 al 2024 il file si produce
  senza calcolo dell'imposta di successione (la liquida l'ufficio); prima del 3/10/2006 il file non si produce.
- Dichiarazioni tardive con imposta dovuta: servono sanzioni e interessi indicati dal professionista; nessun ravvedimento
  calcolato dal programma.
- Modello F24 non compilato.
- Dichiarazione integrativa (codice 3): il file contiene solo il frontespizio e il quadro EG; non si calcolano imposte.

## Dubbi aperti dichiarati

- Arrotondamento al centesimo in alcuni passaggi del calcolo (detrazione per imposta pagata all'estero e riduzioni):
  `docs/regole/dubbio_arrotondamento.md`. Il valore intero e' confermato dal controllo locale; il centesimo no.
- Stampa del modello ministeriale: controllati a vista frontespizio, EA, EB, EC, ER, ED, EE, EF, EG, EH; gli altri quadri e
  le pagine con piu' moduli sono da verificare.
- Limite di 40 MB della fornitura: stimato localmente; il calcolo del canale reale e' da collaudare.

## Quadratura con i documenti

- Confronta la pratica solo con i riscontri inseriti a mano o proposti da Claude e confermati: il programma non legge i
  dati dai documenti. Le visure caricate con «Carica visura» non diventano riscontri da sole.
- Il criterio di arrotondamento all'euro del «Valore» dei righi non e' nelle fonti: una differenza entro la tolleranza
  (1,00 euro per importo, modificabile) e' solo «di arrotondamento» (`docs/regole/dubbio_arrotondamento.md` §9).
- Il valore degli immobili non si confronta con un documento: degli immobili si confrontano intestatari, diritto e quota.
- La quadratura non blocca la generazione del file e non e' un controllo dell'Agenzia.
- Un riscontro non si modifica dall'interfaccia: si toglie e se ne aggiunge uno nuovo.

## Fuori dal programma

- Nessuna intelligenza artificiale interna: un assistente esterno (Claude) puo' lavorare sulle pratiche tramite MCP, ma
  ogni conferma resta al professionista.
- Un solo PC, un operatore alla volta; nessun archivio in rete.
- Volture separate e Modello 4 completo non compresi.
