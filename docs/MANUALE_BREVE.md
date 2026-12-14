# Manuale breve

Stato: **pronto per una prima pratica reale sotto supervisione del professionista**, nel perimetro descritto in `docs/GUIDA_PRIMA_PRATICA_REALE.md` (decesso dal 2025, devoluzione per legge, immobili in un comune). Le prove sono locali su dati sintetici: nessuna con i servizi dell'Agenzia. Il programma non trasmette nulla.
Ogni comando qui sotto è stato verificato con `successioni --help`.

## Avvio
- `successioni gui` apre l'interfaccia nel browser, su un indirizzo locale con un codice (token) personale. Opzioni: `--porta`, `--no-browser`.
- `successioni mcp` avvia il collegamento per l'assistente Claude (vedi `docs/CONFIGURAZIONE_MCP.md`).

## Dove sono i dati
Nella cartella indicata dalla variabile `SUCCESSIONI_DATA`. Per provare il programma usa una cartella separata con **dati inventati**, mai dati reali dello studio.

## Lavorare nell'interfaccia
- Procedura guidata per una nuova pratica; i quadri (EA, EB, EC…) sono nella colonna a sinistra.
- Al centro la tabella dei dati, a destra l'ispettore con tre schede: *Dati*, *Controlli*, *Cronologia*.
- In basso la barra di stato: revisione, salvataggio, rilievi, stato del controllo ufficiale.
- Ogni modifica crea una nuova revisione. Se due persone (o l'assistente e tu) modificano la stessa pratica, la seconda modifica viene respinta con un conflitto e va riapplicata sulla revisione aggiornata.
- Le parole d'esito: **simulazione** (solo logica, dati inventati), **controllo locale** (componenti ufficiali eseguiti sul tuo PC), **verifica ufficiale** (servizi dell'Agenzia: non ancora disponibile).

## Allegati e PDF/A
- `successioni converti-pdfa` converte un PDF in PDF/A-1b e riporta l'esito. Serve Ghostscript.
- Senza veraPDF l'esito è sempre «non verificato», mai «conforme». Con Ghostscript 10.08.0 e veraPDF 1.30.3 (profilo PDF/A-1b) installati e configurati (`SUCCESSIONI_GS`, `SUCCESSIONI_VERAPDF`, `SUCCESSIONI_ICC`) il collaudo sul corpus sintetico passa; non è la verifica ufficiale (servizio CIVIS dell'Agenzia).
- Gli allegati oltre 5 MB si possono suddividere dalla scheda File.

## Invio
Nella scheda File, sezione «Invio»:
1. **Prepara invio**: congela il file XML completo con il controllo ufficiale locale positivo (servono entrambi).
2. Controlla impronta, file e fornitore, spunta la verifica e **Conferma questa copia**. La conferma si dà solo nell'app, mai dall'assistente.
3. **Invia in PROVA (simulata)**: usa un servizio fittizio locale. Non trasmette nulla all'Agenzia delle Entrate e serve solo a provare il percorso (anche rete interrotta e riconciliazione).
4. **Invia all'Agenzia con Entratel-Multifile…** (11/12/2026): con Entratel-Multifile installato e configurato (ambiente di sicurezza; utente, password e PIN Entratel nel suo pannello «Invio») il programma autentica e invia la copia confermata e registra il protocollo. Conferma richiesta; la password dell'ambiente di sicurezza si scrive nella finestra di Multifile; le credenziali restano in Multifile. Le cartelle di Multifile devono essere vuote (altrimenti il pulsante non compare e la nota dice quali file ci sono). Esito incerto: niente reinvio, **Rileggi gli esiti di Multifile**. **Da collaudare** con l'Agenzia.
5. **Avvia l'invio reale con Desktop Telematico…**: il programma non trasmette, registra il tentativo e mostra i passi. Invia il file con Desktop Telematico / Entratel (credenziali nello strumento ufficiale) e registra poi l'esito con la riconciliazione.
Un file non si invia due volte: dopo un tentativo, anche incerto, si riconcilia invece di reinviare. Se cambi i dati della pratica, la copia diventa obsoleta.

## Backup e ripristino
- **Dall'interfaccia:** Impostazioni → Backup → «Crea backup ora» (copia verificata di pratiche, allegati e file generati). Prima di ogni «Genera file» il programma
  fa anche una copia automatica (al massimo una ogni 30 minuti, ne conserva le ultime 10). Claude puo' farlo con lo strumento `successioni_backup_archivio`.
- **Dove:** `SUCCESSIONI_BACKUP` (Impostazioni → Strumenti e percorsi) oppure, se vuota, accanto alla cartella dei dati. Per proteggerti da un guasto del disco imposta
  una cartella su un'altra unita' o su un disco esterno. Se il backup automatico non riesce, il programma lo segnala ma non blocca il lavoro.
- **Profilo dello studio:** Impostazioni → Profilo dello studio (codice fiscale, tipo di fornitore, impegno a trasmettere): proposto in ogni nuova pratica.
- **Operatività e sicurezza (Impostazioni):** pulizia automatica dei file temporanei e di lavoro (copie di XML e uscite dei controlli; non tocca pratiche, allegati, file
  generati ne' backup; pulsante «Pulisci ora»); avviso se la **visura catastale** di un immobile ha piu' di 90 giorni o manca la data (il Fascicolo chiede visure di non piu'
  di tre mesi), con opzione per trasformarlo in blocco della finalizzazione; **Claude in sola lettura** (puo' leggere pratiche e controlli ma non modificare nulla; vale subito).
  Per ogni immobile indica la «Data della visura catastale»: e' un dato interno, non va nell'XML.
- **Personalizzazione (Impostazioni → Aspetto):** tema, carattere, dimensione e spaziatura, **colore di accento**, **densita' delle tabelle**, **contrasto alto**, **animazioni ridotte**,
  nome dello studio in intestazione, **quadri proposti nelle nuove pratiche** e se all'avvio riaprire l'ultima pratica. Le preferenze restano sul computer, nel file di configurazione.
- **Diagnosi (Impostazioni → Diagnosi):** pulsante «Esegui diagnosi» (equivale a `Diagnosi.cmd`): cartella dei dati, Java, componente di controllo SUC13 con la sua
  **versione installata** (letta dal JAR) e **avviso se e' piu' vecchia di quella provata** (2.3.1 dell'11/03/2026; avvisa anche se e' piu' recente), Ghostscript, veraPDF,
  Desktop Telematico, Entratel-Multifile, ultimo backup e collegamento di Claude (anche la coerenza della cartella dati). Ogni voce ha il rimedio. Claude puo' usarla con
  `successioni_diagnosi` (anche in sola lettura).
- **Desktop Telematico ed Entratel-Multifile (Impostazioni → Strumenti e percorsi):** il programma li cerca nelle posizioni consuete (es. `C:\DesktopTelematico\DesktopTelematico`)
  o usi il percorso indicato. Con i percorsi, «Avvia l'invio reale con Desktop Telematico…» riporta i passi con i percorsi esatti (eseguibile di Desktop Telematico; cartelle e `.bat` di Multifile).
  Il programma non legge credenziali, certificati ne' i `.cfg` di Multifile.
- **Barra di stato:** mostra sempre l'archivio in uso; la scheda File mostra le versioni (programma, regole, specifiche, controllo) con cui e' stato generato il file.
- `successioni backup <cartella>` copia database e allegati.
- `successioni ripristina <backup> --destinazione <cartella nuova>` ripristina solo in una cartella nuova: non sovrascrive mai dati esistenti.

## Fonte dei dati e documenti di lavoro
- In fondo alla scheda di ogni riga, la riga «Fonti» dice quanti dati hanno una fonte; aperta, elenca i dati con lo stato: senza fonte, proposta da confermare, confermata, da riconfermare (il valore è cambiato dopo la conferma). «Apri» o «Collega» apre la finestra della fonte: documento alla pagina, estratto evidenziato nel testo, «Conferma», «Rifiuta», «Collega una fonte». Sui campi non c'è nessun segno. Per i dati generali si parte dall'elenco nei Controlli.
- I **documenti di lavoro** (lettere delle banche, estratti conto, atti) si aggiungono dalla finestra della fonte o dalla pagina dei documenti (quadro EG). Non si allegano alla dichiarazione e non entrano nel file. Un documento citato da una fonte non si può eliminare finché la fonte è in uso.
- Claude (MCP) può leggere documenti e testo delle pagine e **proporre** una fonte; non può confermarla. In sola lettura non propone. Impostazioni > Preferenze: «Claude può leggere il testo dei documenti» e «I dati senza fonte confermata bloccano la generazione del file» (spenta di partenza).
- Scheda *Controlli* > «Fonti dei dati»: fonti da confermare e dati senza fonte, con «Vai al dato», conferma di tutte le fonti di un quadro e stampa «Dati e fonti» (anche nel fascicolo).
- Scansioni e foto: il testo si legge solo se sul PC è installato Tesseract (facoltativo, percorso in Impostazioni). Senza, il documento si vede e pagina ed estratto si indicano a mano.
- Le fonti sono un registro dello studio: non cambiano la dichiarazione, le imposte né il file. Il programma non estrae i dati dai documenti.

## Quadratura con i documenti
- Un **riscontro** è ciò che un documento dice: saldo di un conto, titolo o fondo, intestazione di un immobile, passività, valore di un altro bene, eredi e legatari, dati del defunto. Si aggiunge dalla pagina dei documenti (quadro EG), sezione «Riscontri documentali»: tipo, documento, pagina, estratto, i dati letti e i righi che li dichiarano. Importi con il punto e senza arrotondarli; la quota del defunto la indichi tu.
- *File e invio* > «Quadratura» (chiusa, prima di «Genera il file telematico»): esito e, aperta, differenze, punti aperti, non verificato e confronti che quadrano, con «Vai al dato» e «Apri il documento». Una differenza entro la tolleranza (Impostazioni, 1,00 euro per importo) è «di arrotondamento».
- Il programma non corregge nulla e la quadratura non blocca il file. I totali del quadro EE sono calcolati dagli stessi righi: quel confronto verifica la somma, non i valori.
- Claude (MCP) può proporre un riscontro; lo confermi tu. Finché non è confermato non entra nei confronti.
- «Prospetto di quadratura (PDF)»: da firmare, anche nel fascicolo. Riscontri e quadratura restano nello studio: non cambiano dichiarazione, imposte né file.

## Cosa il programma NON fa
- Non usa ne' conserva credenziali: l'invio reale passa da Entratel-Multifile (credenziali nella sua configurazione) o da Desktop Telematico. «Invia in PROVA (simulata)» non trasmette nulla.
- Quadri o casi non coperti: rinunce, trust, beni esteri, agevolazioni diverse da prima casa e art. 25, rappresentanti di legatari, testamento estero. Testamento con eredi e legatari persone fisiche: supportato (controllo locale su dati sintetici). Selezionarli blocca la finalizzazione.
- La dichiarazione sostitutiva è gestita per i codici 1 e 2 (indica estremi della prima dichiarazione, con volume 88888 o 88889, e le imposte già versate); il codice 3 (solo documentazione) non è supportato. Restano esclusi rimborsi, tardive con imposta aggiuntiva e sanzioni.
- I dati strutturati hanno una maschera nell'interfaccia: superficie, ripartizione, estremi di trascrizione/registrazione nell'ispettore del bene o della passività; dati della dichiarazione (stato civile, presentatore, versamento, testamento) e «Agevolazione prima casa (Sezione II del quadro EH)» nel frontespizio; codice P/X/Z nell'ispettore della riga di devoluzione (scheda DV); tipo di titolo, con «esente» (valore in ValoreEsente), nell'ispettore del quadro EO. Gli aiuti e i valori ammessi stanno in `schema.STRUTTURATI` e riportano solo le fonti di `docs/regole/prima_casa.md` e dell'XSD. Resta solo da MCP o API la rateazione (`pagamento_rateale`, non supportata).
- Stampa del modello ministeriale: disponibile (pulsante «Stampa modello ministeriale» nella vista File) se Java e il componente di controllo sono configurati; è una prova locale con il codice di stampa dell'Agenzia, da controllare prima di usarla. Gli allegati EG compaiono come flag, non come pagine.
- Nessun esito locale autorizza l'uso su una pratica reale.

Fonti: `docs/archivio/BETA_DA_REVISIONARE.md`, `docs/archivio/RISPOSTA_ALLA_REVISIONE.md`, `docs/archivio/COLLAUDO_WINDOWS_CODEX_20261102.md`.

## Compilazione dal codice fiscale
Scrivendo un codice fiscale di persona fisica (16 caratteri) nella procedura guidata, nelle schede del defunto e del presentatore o nella riga di un erede, il programma compila **solo i campi ancora vuoti**: data di nascita, sesso, comune e provincia di nascita (il comune dalle tabelle del componente di controllo SUC13, se configurato; altrimenti resta il codice catastale e un avviso). Il secolo non è nel codice fiscale: viene dedotto e, se ambiguo, segnalato. È un suggerimento: verifica sempre i dati. Un carattere di controllo errato viene segnalato senza bloccare. Anche l'assistente può usarlo: strumento `successioni_decodifica_codice_fiscale`.

## Riprendere una successione da un file XML

Il pulsante **Importa XML** crea una nuova pratica da un file telematico SUC13 (`.xml`, `.suc` in formato XML), per esempio uno esportato da questo programma. Si importano frontespizio, eredi (EA), terreni (EB), fabbricati (EC), passività (ED) e disponibilità finanziarie (ER). Gli altri quadri sono elencati nel messaggio finale come da reinserire; EE ed EF si ricalcolano. Gli allegati (EG) vanno riacquisiti. I dati letti vanno verificati: l'importazione non è un controllo ufficiale.

I file `.diz` del compilatore ministeriale **non** sono importabili: contengono oggetti dell'interfaccia del compilatore e serve un campione sintetico prodotto dal compilatore per scrivere un lettore affidabile.

## Impostazioni

Il pulsante **Impostazioni** mostra i percorsi degli strumenti esterni e se sono stati trovati: Java e cartella del controllo SUC13 (per il controllo ufficiale locale), Ghostscript, veraPDF, qpdf e profilo colore (per i PDF/A), cartella delle fonti e tempo massimo del controllo. Per la cartella del controllo si vede quanti JAR richiesti mancano.

Il salvataggio è tutto o niente: se un percorso non esiste non si scrive nulla. Il valore vale subito e viene scritto nel file di configurazione indicato in cima alla finestra, lo stesso letto all'avvio dal lanciatore (una variabile d'ambiente esterna con lo stesso nome prevale sul file). Lasciando vuoto un campo l'impostazione si rimuove. La cartella dei dati si vede ma si cambia solo con la variabile `SUCCESSIONI_DATA`, per non nascondere le pratiche esistenti. Qui non si salvano password, certificati né credenziali.
