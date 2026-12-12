# Proposta: dichiarazione con la prova (fonte di ogni dato)

Data: 2026-12-11. FASE 1: solo analisi, nessun codice scritto. Ramo `fonte-del-dato`, worktree
`.claude/worktrees/fonte-del-dato`, creati da `550d9d7` (ramo `claude/successioni-dichiarazioni-app-fhcwbe`).
In attesa di approvazione.

Questa funzione non introduce regole fiscali o civilistiche: nessuna voce nuova nel registro dei dubbi.

## 1. Dove la descrizione di partenza non coincide con il codice

| # | Nel prompt | Nel sorgente |
|---|---|---|
| 1 | «migrazione come le migrazioni già presenti» | Non ci sono migrazioni vere. `archivio.py`: `SCHEMA_VERSIONE = 1`, `MIGRAZIONI = {}`. Esiste solo il meccanismo (`_aggiorna_schema`: copia di sicurezza, transazione unica) provato in `tests/test_migrazioni.py` con un passo simulato. Questa sarebbe la prima migrazione reale. |
| 2 | «archivio della versione 0.5.0» | L'archivio 0.5.0 ha lo schema 1, lo stesso di oggi. Il test costruirà un archivio con il DDL dello schema 1 congelato nel test. |
| 3 | «oggi gli allegati servono al quadro EG» | Il modello permette già allegati fuori dall'XML: `elaborati._allegati_export` passa all'esportazione solo quelli citati in `documenti_ref`; `tipo_eg` è facoltativo. Però un allegato non collegato è trattato come «file non usato», e `prepara_pdfa`/`riordina_allegati` possono sostituire l'originale con il PDF/A, cambiandone l'identificativo. |
| 4 | «prospetto in PDF su carta intestata» | Le stampe su carta intestata (`carta_intestata.pagina`: prospetto cliente, brogliaccio, preventivo) sono pagine HTML con il pulsante «Stampa o salva in PDF». L'unico PDF vero è il fascicolo (`fascicolo.py`, reportlab + pypdf). Per entrare nel fascicolo serve un PDF vero. |
| 5 | «segno di stato accanto a ogni campo» | Oggi l'interfaccia non mostra nulla per campo. I dati hanno `_origine` per campo (`valori.ORIGINI`: inserito, acquisito, proposto_assistente, calcolato, confermato), ma nessuna funzione scrive `confermato` (lo legge solo `collegamenti/catasto.py`, per non sovrascrivere i dati con la visura) e nell'interfaccia l'origine compare solo in `procedura.js`. Lo stato della fonte resta distinto da `_origine`. |
| 6 | «registro dei dubbi in docs/regole/» | Non c'è un registro unico: c'è solo `dubbio_arrotondamento.md`. Qui non serve. |
| 7 | «ramo principale» | Non esistono `main` o `master`. Considero principale `claude/successioni-dichiarazioni-app-fhcwbe`. Il ramo `versione-0.6` punta allo stesso commit. |
| 8 | OCR con Tesseract | Su questo PC Tesseract non è installato: l'OCR vero resterà `da_collaudare`. |
| 9 | `docs/CONTRATTI_MODULI.md` | `servizio.py`, `archivio.py`, `mcp_server.py`, `web.py`, `schema.py` sono riservati al coordinatore. Questo lavoro li tocca: lo faccio in quel ruolo, nel worktree. |

## 2. Che cosa esiste già e si riusa

| Serve per | File e funzione |
|---|---|
| Deposito dei documenti | tabella `allegati`, `AllegatiMixin.acquisisci_file`, `acquisisci_da_ingresso`, `elenca_allegati`, `file_allegato` |
| Fuori dall'XML | `ElaboratiMixin._allegati_export` (solo `documenti_ref`); `servizio.impronta_dichiarativa` (solo collezioni e `opzioni`) |
| Testo per pagina dei PDF | `documenti/dimensioni.testo_pagine` (pdftotext se presente, altrimenti pypdf, già dipendenza) |
| Immagine di una pagina | `documenti/anteprima.py` (Ghostscript, già richiesto per il PDF/A) |
| Strumenti esterni facoltativi | `impostazioni.VOCI` e `strumenti.diagnosi` (come qpdf: `info` se manca) |
| Migrazione con copia | `Archivio._aggiorna_schema`, `backup_archivio.crea`, `integrita.verifica_copia` |
| Indirizzo di un campo | il `percorso` dei rilievi (`beni[b_x].valore`, `opzioni.fornitore.cf`), già usato da «Vai al dato» (`ispettore.js`, `vaiA`) e da `quadri.quadro_per_percorso` |
| Numero di rigo ministeriale | `EsitoExport.mappa` di `telematico/esporta.py` (id interno → quadro, modulo, rigo) |
| Sola lettura di Claude | `mcp_server.STRUMENTI_LETTURA` / `STRUMENTI_SCRITTURA`, decoratore `protetto`, `tests/test_mcp_sola_lettura.py` |
| Idempotenza | tabella `richieste`, `Servizio._richiesta` |
| Voci nei Controlli | `Servizio.quadri`, `rimedi.rimedio`, `ispettore.js` |
| Anteprima interna | `anteprima(url, titolo)` in `guida.js` |
| Carta intestata nel PDF | `carta_intestata.dati_studio`, `righe_studio`; disegno come `fascicolo._copertina` |
| Casi sintetici | `tests/telematico_casi.py` (`caso_completo`, `caso_titoli`, `caso_testamento`, …) |

## 3. Modello dati proposto

Scelta: tabelle nuove, non la sezione `note` della pratica. Motivo: ogni revisione salva l'intero JSON della pratica;
fonti e testo delle pagine dentro `note` gonfierebbero ogni revisione, e ogni conferma creerebbe una revisione e un
conflitto con chi sta compilando. Con le tabelle la pratica non viene toccata: XML, impronta e numero di revisione
restano uguali per costruzione.

Schema 2, passo `MIGRAZIONI[1]` (solo `c.execute`):

```
ALTER TABLE allegati ADD COLUMN uso TEXT NOT NULL DEFAULT 'eg';      -- 'eg' | 'lavoro'

CREATE TABLE documenti_pagine(
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  testo TEXT NOT NULL, metodo TEXT NOT NULL,                         -- testo | ocr | nessuno
  ts TEXT NOT NULL, PRIMARY KEY(allegato_id, pagina));

CREATE TABLE fonti(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id),
  percorso TEXT NOT NULL,                                            -- campo, o riga intera (vedi domanda 2)
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  estratto TEXT NOT NULL, estratto_trovato INTEGER,                  -- l'estratto compare nel testo della pagina?
  autore TEXT NOT NULL, canale TEXT NOT NULL, creata TEXT NOT NULL,
  stato TEXT NOT NULL,                                               -- proposta | confermata | rifiutata | superata
  valore TEXT, valore_impronta TEXT,                                 -- valore del campo alla conferma
  confermata_da TEXT, confermata_il TEXT);
```

Regole:

- **Documento di lavoro**: allegato con `uso = 'lavoro'`. Non è proposto per la conversione PDF/A, non compare tra i
  «file non usati», non può essere collegato a un rigo EG finché resta di lavoro. Un allegato EG può comunque fare
  da fonte (per esempio il certificato di morte).
- **Da riconfermare** non è uno stato salvato: si calcola alla lettura confrontando `valore_impronta` con il valore
  attuale del campo. Vale così per ogni strada che cambia il dato (modifica, griglia delle quote, visura, ripristino di
  una revisione), senza agganci in ognuna. Se il valore torna quello confermato, la fonte torna confermata.
- **Stato del campo**: confermata (almeno una fonte confermata e valida), da riconfermare, proposta, senza fonte.
- Riga eliminata dalla pratica: le sue fonti restano nel registro come «riga eliminata» e non contano.
- PDF/A che sostituisce l'originale: fonti e pagine passano al derivato nella stessa transazione (la conversione
  garantisce già lo stesso numero di pagine).
- Eliminare un documento citato da una fonte: rifiutato, con l'elenco dei dati che lo citano (come per i righi EG).
- `duplica_pratica` e copia anonima non copiano documenti di lavoro e fonti (come già per gli allegati).
- `elimina_pratica` cancella anche pagine e fonti.

Campi che contano per «Dati senza fonte»: i campi valorizzati delle righe dei quadri attivi e i campi di
`opzioni.telematico` mostrati nelle maschere. Esclusi: identificativi, riferimenti (`ref:`), campi con origine
`calcolato`, stati del dato (`assente`, `non_applicabile`, …), dati interni come `data_visura`.

## 4. Testo per pagina e OCR

- PDF con testo: `testo_pagine`, alla prima richiesta, poi letto da `documenti_pagine`.
- Scansioni, TIFF e foto: Tesseract facoltativo, chiamato come programma esterno (nessuna dipendenza Python nuova,
  nessuna rete). Nuova voce `SUCCESSIONI_TESSERACT` in Impostazioni → Strumenti e percorsi e nella Diagnosi, con la
  verifica della lingua italiana (`--list-langs`). Le pagine dei PDF si convertono in immagine con Ghostscript.
- L'OCR parte solo dal pulsante «Leggi il testo (OCR)» nell'interfaccia, non dagli strumenti MCP di lettura.
- Senza OCR: il documento si apre e si cita lo stesso (pagina ed estratto scritti a mano); il programma dice
  «testo non disponibile: OCR non installato».

## 5. Servizio, API e MCP

Nuovo modulo `fonti.py` con `FontiMixin` aggiunto a `Servizio`. Interfaccia e MCP chiamano gli stessi metodi.

| Metodo del Servizio | API web | Strumento MCP | Tipo |
|---|---|---|---|
| `documenti_lavoro(pid)` | `GET …/documenti-lavoro` | `documenti_lavoro` | lettura |
| `testo_pagina(aid, n)` | `GET /api/allegati/{aid}/pagine/{n}` | `testo_pagina` | lettura |
| `immagine_pagina(aid, n)` | `GET /api/allegati/{aid}/pagine/{n}.png` | — | lettura |
| `leggi_testo_ocr(aid)` | `POST /api/allegati/{aid}/ocr` | — | solo interfaccia |
| `fonti_pratica(pid, stato?, quadro?)` | `GET …/fonti` | `fonti_pratica` | lettura |
| `proponi_fonti(pid, fonti, chiave)` | `POST …/fonti` | `proponi_fonti` | scrittura |
| `conferma_fonti(ids)`, `rifiuta_fonti(ids)`, `conferma_fonti_quadro(pid, quadro)` | `POST …/fonti/conferma`, `…/rifiuta` | — | solo interfaccia |
| `prospetto_fonti(pid)` | `GET …/dati-e-fonti.pdf` | — | lettura |

- `aggiorna` (e quindi `aggiorna_pratica`): ogni operazione `upsert` o `set` accetta la chiave facoltativa
  `fonti: {campo: {allegato_id, pagina, estratto}}`, scritta nella stessa transazione della modifica. Senza fonte la
  modifica resta valida.
- `acquisisci_file` e `acquisisci_allegato`: nuovo parametro `uso` (`eg` predefinito, `lavoro`).
- Da MCP una fonte nasce sempre `proposta`, autore `assistente`. Da interfaccia nasce `confermata` (la inserisce il
  professionista). Conferma e rifiuto rifiutano il canale `mcp` anche a livello di Servizio.
- `proponi_fonti` va in `STRUMENTI_SCRITTURA`: in sola lettura risponde `SOLA_LETTURA`.
- Controlli alla scrittura: documento della stessa pratica, pagina esistente, estratto fino a 300 caratteri. Se il
  testo della pagina è disponibile si registra se l'estratto vi compare (`estratto_trovato`): non blocca, ma una
  proposta con estratto non trovato è segnalata.
- `Servizio.quadri` restituisce una chiave nuova `fonti` (senza fonte, da confermare, per quadro), separata da
  rilievi e avvisi: `esito` e `finalizzabile` non cambiano.
- Preferenza `fonti_bloccano` (spenta): se accesa, «Genera file» con scopo completo è rifiutato finché restano dati
  senza fonte confermata, e la voce compare in `da_sistemare_file`. La bozza tecnica resta possibile.

## 6. Schermate toccate

- **Campi** (`quadri.js`: `campoInput`, `campoStrutturato`; `frontespizio.js`): segno di stato accanto al campo,
  con testo alternativo, non solo colore. Preferenza per nasconderlo.
- **Pannello della fonte** (nuovo `fonti.js`): a sinistra la pagina del documento (PDF alla pagina, o immagine per le
  scansioni), a destra il testo della pagina con l'estratto evidenziato, valore del campo, autore e data, pulsanti
  Conferma e Rifiuta, «Aggiungi fonte».
- **Documenti**: sezione «Documenti di lavoro» distinta dagli allegati EG, con trascinamento e stato del testo.
- **Controlli** (`ispettore.js`): voci «Dati senza fonte» e «Fonti da confermare», raggruppate per rigo, con
  «Vai al dato».
- **Quadro**: «Conferma le fonti del quadro» con riepilogo prima della conferma.
- **Operazioni / File e invio**: «Dati e fonti (PDF)».
- **Impostazioni**: Tesseract, segno accanto ai campi, `fonti_bloccano`.

## 7. Stampa «Dati e fonti»

PDF vero (reportlab) con la testata dello studio, come la copertina del fascicolo. Per ogni quadro compilato e per
ogni rigo (numero ministeriale da `EsitoExport.mappa`; ordine interno se il file non è calcolabile): dato, valore,
documento, pagina, estratto, stato, chi ha confermato e quando. I dati senza fonte sono elencati, non omessi.
Nel fascicolo entra dopo il modello ministeriale (vedi domanda 4).

## 8. Test (scritti prima del codice)

| File | Che cosa prova |
|---|---|
| `tests/test_migrazioni_schema2.py` | archivio schema 1 (0.5.0) con pratica e allegato → schema 2, copia di sicurezza alla versione 1, dati intatti, `uso = 'eg'`; passo che fallisce lascia l'archivio com'era; ripristino di una copia schema 1 |
| `tests/test_fonti_invarianza.py` | su `caso_completo`, `caso_titoli`, `caso_testamento`: XML byte per byte, `impronta_dichiarativa` e revisione uguali prima e dopo documenti di lavoro, testo, fonti proposte, confermate, rifiutate; uguali anche con `fonti_bloccano` |
| `tests/test_fonti_servizio.py` | più fonti per campo; conferma; valore cambiato → da riconfermare; valore ripristinato → confermata; riga eliminata; documento di altra pratica o pagina inesistente rifiutati; conferma di gruppo; idempotenza con chiave |
| `tests/test_fonti_copertura.py` | pratica sintetica completa: ogni campo dichiarato riceve una fonte da Servizio e da MCP; nessun campo escluso per errore |
| `tests/test_documenti_lavoro.py` | fuori da XML, fascicolo EG, «file non usati» e conversione PDF/A; eliminazione rifiutata se citato; fonti che seguono il PDF/A |
| `tests/test_testo_pagine.py` | testo per pagina da PDF sintetico; scansione senza OCR → `nessuno` con messaggio; OCR con programma finto; test vero saltato se Tesseract manca |
| `tests/test_mcp_fonti.py` | strumenti di lettura; `proponi_fonti` e `aggiorna_pratica` con fonti in sola lettura → `SOLA_LETTURA`; nessuno strumento di conferma; ogni strumento classificato |
| `tests/test_prospetto_fonti.py` | il PDF elenca tutti i righi dei quadri compilati; testata dello studio |
| `tests/test_eliminazione.py`, `test_installazione_backup.py` (estesi) | eliminazione, backup, ripristino e verifica della copia con le tabelle nuove |
| `tests/e2e/gui_fonti.js` | segno accanto al campo, pannello, Conferma e Rifiuta, voci nei Controlli con «Vai al dato», conferma di quadro |

A fine lavoro: suite Python completa, `tests/e2e`, XML di prova valido sull'XSD. Il file non cambia, quindi il
controllo ufficiale locale non è necessario: lo dimostra il confronto byte per byte.

## 9. Rischi

1. **Rumore**: una pratica ha centinaia di campi. Senza fonti di riga (domanda 2) «Dati senza fonte» diventa illeggibile.
2. **Evidenza sul documento**: l'estratto si evidenzia nel testo della pagina, non sul PDF o sulla scansione
   (servirebbero le coordinate). Per le scansioni senza OCR si apre solo la pagina.
3. **Riservatezza**: `testo_pagina` dà a Claude il contenuto dei documenti (estratti bancari). È lo scopo della
   funzione, ma è un allargamento rispetto a oggi (domanda 5).
4. **OCR**: qualità variabile, tempi lunghi su documenti grandi, non collaudabile qui.
5. **Prima migrazione reale**: tocca tutti gli archivi esistenti; un archivio schema 2 non si apre più con la 0.5.0
   (messaggio già previsto: «archivio creato da una versione più recente»).
6. **Conversione PDF/A in corso**: il passaggio delle fonti al derivato deve stare nella transazione che cancella
   l'originale.
7. **Tempo di caricamento**: lo stato delle fonti si calcola a ogni apertura della pratica; da misurare.

## 10. Domande

1. Tabelle nuove (schema 2) invece della sezione `note`: confermi?
2. Fonte di riga: una fonte può coprire un intero rigo (per esempio la visura per tutti i dati catastali di un
   fabbricato), valida per i campi senza fonte propria? Tu hai chiesto la fonte per campo; senza questa aggiunta ogni
   campo va citato uno per uno.
3. «Rifiuta»: la proposta resta nel registro come `rifiutata` (traccia di che cosa ha proposto Claude) oppure si cancella?
4. Il prospetto «Dati e fonti» entra nel fascicolo per il cliente sempre, a scelta, o resta solo nel fascicolo dello studio?
5. Claude può leggere il testo di tutti i documenti della pratica, o solo dei documenti di lavoro, o serve una
   preferenza separata?
6. Fonte inserita dal professionista nell'interfaccia: nasce già confermata (proposta mia) o va confermata a parte?
7. Visure caricate con «Carica visura»: oggi stanno tra le lavorazioni del catasto, non tra gli allegati. Le registro
   anche come documenti di lavoro e propongo la fonte di riga per gli immobili acquisiti? Lo farei come passo
   successivo, non in questo lavoro.
8. Formati dei documenti di lavoro: PDF, TIFF, JPG e PNG bastano?
