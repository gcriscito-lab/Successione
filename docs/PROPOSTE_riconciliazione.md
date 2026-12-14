# Proposta: riconciliazione prima dell'invio (quadratura)

Data: 2026-12-12. FASE 1: solo analisi, nessun codice scritto. Ramo `riconciliazione`, worktree
`.claude/worktrees/riconciliazione`, creati da `v0.6.0` (`5870e75`). In attesa di approvazione.

Presupposto verificato: la funzione «fonte del dato» è nel ramo principale (`fonti.py`, `documenti/testo.py`,
`prospetto_fonti.py`, archivio con `SCHEMA_VERSIONE = 2`, strumenti MCP `documenti_lavoro`, `testo_pagina`,
`fonti_pratica`, `proponi_fonti`). `python scripts/verifica_materiali.py`: 23 fonti verificate.

La funzione confronta numeri e nomi già presenti in pratica e documenti. Non introduce regole di calcolo delle imposte.
Le poche regole di compilazione su cui i confronti si appoggiano sono elencate al §4 con file e pagina; ciò che le
fonti non dicono è al §4.3 e resta fuori.

## 1. Dove la descrizione di partenza non coincide con il codice

| # | Nel prompt | Nel sorgente |
|---|---|---|
| 1 | «la regola di arrotondamento all'euro per rigo è quella già usata per il file» | Il file **non arrotonda** i valori dei righi: `telematico/formati.euro_intero` rifiuta un valore con i centesimi («l'arrotondamento spetta a chi determina il valore»). Gli arrotondamenti che il programma fa sono due: il «valore quota» al centesimo (`formati.frazione_a_centesimi`, per eccesso da mezzo centesimo) e le somme dei valori quota all'euro nei righi EF1, EF4, EF9 (`quadri_efgh._somma_in_euro`, per difetto sotto 50 centesimi e per eccesso da 50, come dicono le annotazioni XSD dei righi EF; confermato dal controllo ufficiale locale, `docs/regole/dubbio_arrotondamento.md` §7). Per il «Valore» dei righi il Fascicolo dice solo «arrotondata all'unità di euro», senza criterio (§4.3). Proposta al §5. |
| 2 | «somma dei righi di un quadro contro il totale EE corrispondente» | I totali EE non si inseriscono: li calcola il programma dagli stessi righi (`telematico/esporta.py`, mostrati da `ElaboratiMixin.anteprima_quadri` e `riepilogo_ee_eh.righi_ee`). Il confronto, fatto sui dati della pratica, quadra sempre. Proposta al §6 (regola Q3) e domanda 2. |
| 3 | «intestatari e quote da visura» | Il lettore delle visure (`collegamenti/visura_pdf.py`) legge la titolarità **del solo soggetto cercato** (il defunto: diritto e quota), non gli altri intestatari. Inoltre le visure caricate con «Carica visura» stanno fra le lavorazioni del catasto, non fra gli allegati: non hanno un `allegato_id` da citare (era la domanda 7 della proposta «fonte del dato», rinviata). Domanda 4. |
| 4 | «strumento MCP di sola lettura "quadratura"» | Basta per leggere l'esito. Ma il punto 1 chiede che Claude inserisca riscontri «come proposte»: serve anche uno strumento che scrive (`proponi_riscontri`), soggetto a `SOLA_LETTURA`, più uno di lettura dei riscontri. |
| 5 | «scheda "Quadratura" in File e invio» | «File e invio» non ha schede: è una pagina con «Controlli della pratica» in cima e cinque passi numerati (`ispettore.js`: 1 Fornitore, 2 Genera il file telematico, 3 Controllo ufficiale, 4 Stampa e rileggi, 5 Invio e ricevute). La quadratura diventa una sezione fra i Controlli e il passo 2. |
| 6 | «sul modello di qualita.py e rimedi.py» | `qualita.avvisi(dati)` è una funzione pura sui soli dati della pratica e restituisce `schema.Errore`; `rimedi.RIMEDI` associa codice e testo. La quadratura ha bisogno anche di riscontri e totali EE: stessa forma (funzione pura, codici, rimedi in `RIMEDI`), con più ingressi. |
| 7 | «parte imponibile più parte esente» di un titolo | Nel tracciato `Valore` e `ValoreEsente` si escludono sullo stesso rigo (XSD `PossessoEO_Type`; `docs/MATRICE_COPERTURA.md`, riga EO): un titolo misto sta su due righi. Il confronto va quindi fatto fra **un** riscontro e **più** righi. |
| 8 | «migrazione … test che apre un archivio della versione 0.5.0» | La 0.5.0 ha lo schema 1, la 0.6.0 lo schema 2. Questa è la seconda migrazione vera (2→3). I test apriranno sia un archivio 0.6.0 (schema 2) sia uno 0.5.0 (schema 1, due passi in fila). |
| 9 | «registro dei dubbi in docs/regole/» | Non c'è un registro unico: c'è `dubbio_arrotondamento.md`. Il dubbio del §4.3 va lì, come §9. |
| 10 | «prospetto che il professionista firma idealmente» | Il programma non ha firme né «prese visione». Domanda 7. |

## 2. Che cosa esiste già e si riusa

| Serve per | File e funzione |
|---|---|
| Documento, pagina, estratto di un fatto | `FontiMixin._prepara_fonti` (documento della stessa pratica, pagina esistente, estratto fino a 300 caratteri, `estratto_trovato`), `_pagine`, `testo_pagina` |
| Proposta di Claude, conferma del professionista | canale `mcp` → solo proposta; `_solo_professionista`; `_cambia_stato_fonti` come modello |
| Indirizzo di un rigo | `percorso` `beni[b_x]`, `passivita[ps_x]`, `persone[p_x]`; `fonti.risolvi`, `fonti.etichetta_riga`, `quadri.quadro_di`, `quadri.quadro_per_percorso` |
| «Vai al dato», «Apri il documento» | `vaiA` (`ispettore.js`), finestra della fonte `apriFonte` (`fonti.js`: pagina del documento ed estratto evidenziato) |
| Codici e rimedi | `schema.Errore`, `rimedi.RIMEDI`, `rimedi.rimedio` |
| Importi e quote esatti | `valori.parse_importo` (Decimal), `valori.parse_quota` (Fraction) |
| Totali EE come nel file | `ElaboratiMixin.anteprima_quadri`, `riepilogo_ee_eh.RIGHI_EE` (quali quadri alimentano ogni rigo) |
| Numero di modulo e rigo | `EsitoExport.mappa`, già usata da `prospetto_fonti._mappa_righi` |
| Sola lettura di Claude | `mcp_server.STRUMENTI_LETTURA` / `STRUMENTI_SCRITTURA`, decoratore `protetto` |
| Idempotenza | tabella `richieste`, `Servizio._richiesta` |
| Migrazione con copia | `Archivio._aggiorna_schema`, `MIGRAZIONI`, `backup_archivio.crea`, `integrita.verifica_copia` |
| PDF su carta intestata e fascicolo | `prospetto_fonti.prospetto_pdf` (reportlab) come modello; `fascicolo._documenti` |
| Preferenze | `impostazioni.PREFERENZE_DEFAULT`, `INTERVALLI_PREFERENZE` |
| Eliminazione e PDF/A | `eliminazione.py`, `AllegatiMixin._cancella_riga` (le fonti seguono il PDF/A che sostituisce l'originale) |
| Casi sintetici | `tests/telematico_casi.py`, `tests/aiuti_fonti.py`, `tests/test_fonti_invarianza.py` |

## 3. Modello dati proposto

Una tabella nuova, fuori dal JSON della pratica come `fonti`: niente entra in `dati`, nell'impronta, nelle revisioni,
nell'XML. Schema 3, passo `MIGRAZIONI[2]` (solo `c.execute`), copia `prima-migrazione-2-3`.

```
CREATE TABLE riscontri(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id),
  tipo TEXT NOT NULL,                                   -- vedi tabella dei tipi
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  estratto TEXT NOT NULL, estratto_trovato INTEGER,
  contenuto TEXT NOT NULL,                              -- JSON: i campi del tipo
  righe TEXT NOT NULL,                                  -- JSON: righi collegati, es. ["beni[b_x]"]; [] = nessuno
  autore TEXT NOT NULL, canale TEXT NOT NULL, creata TEXT NOT NULL,
  stato TEXT NOT NULL CHECK(stato IN ('proposto','confermato','rifiutato','superato')),
  confermato_da TEXT, confermato_il TEXT);
```

Regole del registro:

- Da MCP un riscontro nasce `proposto`; dall'interfaccia nasce `confermato` (lo inserisce il professionista), come le fonti.
  Conferma, rifiuto e collegamento ai righi sono solo dell'interfaccia.
- Correggere un riscontro confermato ne crea uno nuovo e lascia il vecchio `superato` (resta la traccia).
- Non serve «da riconfermare»: il riscontro descrive il documento, che non cambia quando cambia la pratica. Il confronto
  si rifà a ogni lettura con i dati attuali.
- Solo i riscontri `confermato` entrano nei confronti. Quelli `proposto` compaiono fra i punti aperti.
- Rigo eliminato dalla pratica: il riscontro resta e risulta «senza rigo» (regola Q8).
- PDF/A che sostituisce l'originale, eliminazione di un documento citato, eliminazione della pratica, verifica della
  copia: stesse regole delle fonti. `duplica_pratica`, copia anonima e sostitutiva non copiano i riscontri.

Tipi di riscontro proposti, dopo la lettura dei quadri coperti (importi come stringhe decimali, quote `{num, den}`):

| Tipo | Campi del fatto | Si collega a | Documento tipico |
|---|---|---|---|
| `saldo_rapporto` | istituto, identificativo del rapporto, data, saldo, competenze maturate (facoltativo), quota del defunto, intestatari (testo) | righi ER (e ED tipo 4 se il saldo è passivo) | dichiarazione di sussistenza della banca o delle Poste |
| `titolo` | descrizione, codice (facoltativo), quantità, data, valore imponibile, valore esente, totale, quota del defunto | uno o più righi EO | attestazione dell'intermediario |
| `intestazione_immobile` | catasto, comune, sezione, foglio, particella, subalterno; intestatari: nome, codice fiscale, diritto, quota | un rigo EB, EC, EL o EM | visura catastale |
| `passivita` | creditore, descrizione, data, importo, quota del defunto | un rigo ED | certificato della banca, fattura, atto |
| `valore_bene` | descrizione, data, valore, quota del defunto | righi EN, EP, EQ, ER non bancari | bilancio, inventario, perizia |
| `eredi` | origine (atto notorio, testamento, altro); elenco: cognome, nome, codice fiscale e data di nascita se presenti, quota se indicata | nessun rigo: si confronta con EA e devoluzioni | dichiarazione sostitutiva, testamento |
| `decesso` | cognome, nome, codice fiscale, data di nascita, data e comune del decesso | il defunto | certificato di morte, atto notorio |

## 4. Fonti dei confronti

### 4.1 Regole di compilazione su cui i confronti si appoggiano

| Confronto | Fonte |
|---|---|
| Valore del rigo = base imponibile riferita al diritto e alla quota del defunto, arrotondata all'unità di euro | `Succ_FASCICOLO_I_Nov_23.pdf` pp. PDF 22 (EB), 30 (EC), 34 (ER); `Succ_FASCICOLO_II_Nov_23.pdf` pp. PDF 4, 7 (EL, EM), 9 (EN), 11 (EO), 14 (EP), 16 (EQ) |
| Conto corrente: dati dalle attestazioni degli istituti, «saldo creditore alla data del decesso», intestato o cointestato; possesso del defunto in frazione | Fascicolo I p. PDF 33 |
| Crediti fruttiferi: importo con gli interessi maturati | Fascicolo I p. PDF 34 |
| Titoli: quantità, valore, «Valore esente» come valore o quota parte esente | Fascicolo II pp. PDF 10-13; XSD `fornituraSUC13_v1.xsd`, `PossessoEO_Type` |
| Passività: valore riferito alla quota del defunto, arrotondato all'unità di euro; saldi passivi dei conti | Fascicolo I pp. PDF 37-38 |
| Dati catastali, possesso e codice diritto dalla visura; il diritto «in genere corrisponde a quello indicato nella visura» | Fascicolo I pp. PDF 20-21 (EB), 28-29 (EC), 67 (Allegato 4) |
| Discordanza fra intestatario in catasto e defunto: quadro EI | Fascicolo I p. PDF 9 |
| EE: ogni rigo è il totale dei quadri indicati; EE6 = somma da EE1 a EE5 | Fascicolo I p. PDF 39; XSD, annotazioni di `QuadroEE` |
| Arrotondamento all'euro: per difetto sotto 50 centesimi, per eccesso da 50 | XSD, annotazioni dei righi EF (`ImpostaProporzionale_Imposta` e altri); `docs/regole/dubbio_arrotondamento.md` §7 |
| Eredi, legatari e stato di famiglia risultano da albero genealogico e dichiarazione sostitutiva | Fascicolo I pp. PDF 6, 49 |

### 4.2 Che cosa il programma non deduce

Tutto ciò che serve al confronto è scritto nel riscontro da chi legge il documento. In particolare la quota di
cointestazione è quella indicata nel riscontro: il programma non presume parti uguali fra cointestatari.

### 4.3 Che cosa le fonti non dicono (resta fuori, da registrare in `dubbio_arrotondamento.md` §9)

- Il criterio di arrotondamento del «Valore» dei righi (le fonti lo danno solo per i righi EF). Conseguenza: una
  differenza sotto l'euro non è mai trattata come errore (§5).
- Come trattare gli assegni all'incasso nei quattro giorni prima del decesso nei saldi passivi (Fascicolo I p. PDF 37
  li nomina, senza un calcolo): nessun ricalcolo; il riscontro riporta il saldo che il professionista ritiene corretto.
- Il valore degli immobili non si confronta con un documento: è una base imponibile determinata dal professionista
  (il confronto con il minimo catastale esiste già, `valore_catastale.py`). Degli immobili si confrontano solo
  intestatari, diritto e quota.

## 5. Soglie e arrotondamenti

Tre esiti per ogni confronto di importi, più uno per i confronti non eseguibili:

| Esito | Quando |
|---|---|
| quadra | il valore del rigo è uguale al valore atteso arrotondato all'euro |
| differenza di arrotondamento | non è uguale, ma dista dal valore atteso esatto meno della soglia (predefinita 1,00 euro per ogni importo arrotondato) |
| differenza sostanziale | dista dalla soglia in su |
| non verificabile | manca un termine: riscontro non confermato, rigo senza valore o «da confermare», rigo senza riscontro |

Come si evitano i falsi allarmi:

1. Il valore atteso si calcola in frazioni esatte (`Fraction`): saldo più competenze, per la quota. Nessun numero in
   virgola mobile, nessun arrotondamento intermedio.
2. Si arrotonda una volta sola, alla fine, con il criterio delle annotazioni XSD (difetto sotto 50 centesimi, eccesso
   da 50). È lo stesso di `quadri_efgh._somma_in_euro`: una funzione unica in `telematico/formati.py`, con un test che
   la confronta con `_somma_in_euro` su una griglia di valori. Il codice dell'esportazione non viene toccato.
3. Chi ha arrotondato con un altro criterio (troncamento, sempre per eccesso) resta entro un euro dal valore esatto:
   con la soglia a 1,00 esce «differenza di arrotondamento», mai «sostanziale».
4. Nei confronti con più addendi arrotondati (titolo su due righi, somme) la tolleranza è la soglia per il numero di
   addendi: ogni rigo può portare il proprio arrotondamento.
5. Le quote si confrontano come frazioni ridotte: 1/2 e 50/100 sono uguali.
6. La soglia è una preferenza (`quadratura_soglia_centesimi`, predefinita 100, da 1 a 500), in Impostazioni.
   Il prospetto stampa la soglia usata.

Nomi e codici: confronto senza distinzione fra maiuscole e minuscole, spazi ripetuti e accenti. Le persone si
abbinano per codice fiscale; senza codice fiscale per cognome, nome e data di nascita. Un nome scritto in modo diverso
con lo stesso codice fiscale è segnalato a parte, non come persona mancante.

## 6. Regole di confronto

Nuovo modulo `quadratura.py`, funzione pura `confronta(dati, riscontri, righi_ee, soglia)`. Ogni voce ha codice,
descrizione, esito, valori messi a confronto, `percorso` (per «Vai al dato»), documento e pagina (per «Apri il
documento»), rimedio in `rimedi.RIMEDI`. Le regole sono indipendenti: una differenza fa scattare un solo codice.

| # | Regola | Codici | Che cosa confronta |
|---|---|---|---|
| Q1 | Saldo per quota contro valore del rigo | `VALORE_DIVERSO_DAL_DOCUMENTO` | (saldo + competenze) × quota del riscontro contro `valore` del rigo (ER, EN, EP, EQ) o `importo` (ED) |
| Q1b | Quota del documento contro possesso del rigo | `QUOTA_DIVERSA_DAL_DOCUMENTO` | quota del riscontro contro `quota_defunto` (beni) o `possesso` (passività) |
| Q2 | Titolo: parti contro totale | `TITOLO_PARTI_DIVERSE_DAL_TOTALE`, `TITOLO_DIVERSO_DAL_DOCUMENTO` | nel riscontro: imponibile + esente contro totale; poi, per quota, parte imponibile contro i righi con valore imponibile e parte esente contro i righi esenti |
| Q3 | Somma dei righi contro EE | `SOMMA_DIVERSA_DA_EE` | somma dei valori dei righi dei quadri che alimentano EE1-EE5 ed EE7 contro i totali del file; EE6 ed EE8 ricalcolati |
| Q4 | Intestazione dell'immobile | `DEFUNTO_NON_INTESTATARIO`, `POSSESSO_DIVERSO_DALLA_VISURA`, `DIRITTO_DIVERSO_DALLA_VISURA` | fra gli intestatari del riscontro quello con il codice fiscale del defunto: quota contro `quota_defunto`, diritto contro `diritto` |
| Q5 | Eredi | `EREDE_NON_IN_EA`, `SOGGETTO_EA_NON_NEI_DOCUMENTI`, `DEVOLUZIONE_A_SOGGETTO_NON_NEI_DOCUMENTI`, `NOME_DIVERSO_DAL_DOCUMENTO` | elenco del riscontro `eredi` contro i soggetti del quadro EA e contro chi riceve nelle devoluzioni |
| Q6 | Dati del defunto | `DECESSO_DIVERSO_DAL_DOCUMENTO`, `ANAGRAFICA_DEFUNTO_DIVERSA` | riscontro `decesso` contro defunto e frontespizio (data e comune del decesso; cognome, nome, codice fiscale, nascita) |
| Q7 | Stesso fatto in due documenti | `DOCUMENTI_DISCORDI` | due riscontri confermati dello stesso tipo, collegati allo stesso rigo (o entrambi `eredi`, o entrambi `decesso`), tratti da documenti diversi, con valori diversi |
| Q8 | Corrispondenze mancanti | `RISCONTRO_SENZA_RIGO`, `RIGO_SENZA_RISCONTRO` | riscontro confermato non collegato a un rigo esistente; rigo dei quadri attivi senza riscontro confermato |

Note:

- Q3 quadra sempre finché il programma somma bene (§1, punto 2). Lo propongo come riga stampata del prospetto e come
  rete di sicurezza: la somma è rifatta da codice separato dall'esportazione, con le esclusioni scritte nelle
  annotazioni XSD (bene con agevolazione A fuori da EE1; EE3 = valore + valore esente) dichiarate nella riga. Se il
  file non è calcolabile la riga è «non verificabile» con il motivo.
- `DEFUNTO_NON_INTESTATARIO` rimanda alla casella «discordanza dati intestatario»: la ricostruzione dei passaggi è il
  prompt 3, qui c'è solo la segnalazione.
- `RIGO_SENZA_RISCONTRO` va in «Cosa non è stato possibile verificare», non fra le differenze (domanda 3).
- Nessuna correzione automatica: il programma non scrive mai nella pratica da qui.

Esito complessivo: **Quadra** (nessuna differenza sostanziale, nessun punto aperto), **Quadra con punti aperti**,
**Non quadra** (almeno una differenza sostanziale). Non blocca «Genera file» (domanda 6).

## 7. Servizio, API e MCP

Nuovo `QuadraturaMixin` (in `quadratura_servizio.py`) aggiunto a `Servizio`. Interfaccia e MCP chiamano gli stessi metodi.

| Metodo del Servizio | API web | Strumento MCP | Tipo |
|---|---|---|---|
| `riscontri_pratica(pid, stato?, tipo?)` | `GET P/riscontri` | `riscontri_pratica` | lettura |
| `proponi_riscontri(pid, riscontri, chiave)` | `POST P/riscontri` | `proponi_riscontri` | scrittura (`SOLA_LETTURA` rispettata) |
| `conferma_riscontri`, `rifiuta_riscontri`, `collega_riscontro` | `POST P/riscontri/conferma`, `/rifiuta`, `/collega` | — | solo interfaccia |
| `quadratura(pid)` | `GET P/quadratura` | `quadratura` | lettura |
| prospetto di quadratura | `GET P/quadratura/prospetto.pdf` | — | lettura |

- `proponi_riscontri` controlla: tipo ammesso, campi del tipo, importi e quote validi, documento della stessa
  pratica, pagina esistente, estratto fino a 300 caratteri, righi collegati esistenti e del quadro giusto per il tipo.
- `riscontri_pratica` restituisce anche lo schema dei tipi (campi obbligatori e facoltativi), così Claude sa che cosa
  proporre senza indovinare.
- `quadratura` restituisce: esito, riepilogo per esito, elenco dei confronti, punti aperti, non verificabili,
  revisione, impronta dichiarativa, soglia usata. Stesso oggetto per interfaccia, MCP e PDF.
- `Servizio.quadri()` non cambia: la quadratura richiede i totali EE (un'esportazione di prova) e si calcola solo
  quando la si apre, non a ogni caricamento della pratica.
- Nuovi rimedi in `rimedi.RIMEDI` per i codici del §6. `eliminazione.py`, `integrita.py`, `allegati.py`: tabella nuova.

## 8. Schermate toccate

Nel rispetto della scelta già presa: nessun segno accanto ai campi, informazioni in righe chiuse.

- **File e invio** (`ispettore.js`, nuovo `quadratura.js`): sezione «Quadratura» fra «Controlli della pratica» e il
  passo 2. Chiusa mostra una riga: esito e conteggi («Quadratura · 12 confronti, 1 differenza, 3 non verificati»).
  Aperta mostra tre elenchi (Differenze, Punti aperti, Non verificato), ogni voce con i due valori, «Vai al dato» e
  «Apri il documento», e il pulsante «Prospetto di quadratura (PDF)».
- **Documenti di lavoro** (`fonti.js`, `sezioneDocumentiLavoro`): per ogni documento «Riscontri» con «Aggiungi
  riscontro» (modulo secondo il tipo, pagina ed estratto, rigo a cui collegarlo) e, per le proposte di Claude,
  «Conferma» e «Rifiuta».
- **Scheda della riga**: sotto la riga «Fonti» una seconda riga chiusa «Riscontri · 1, quadra».
- **Controlli**: una riga chiusa «Quadratura» che porta alla sezione di File e invio.
- **Impostazioni**: soglia dell'arrotondamento.
- **Operazioni / fascicolo**: «Prospetto di quadratura (PDF)».

## 9. Stampa «Prospetto di quadratura»

Nuovo `prospetto_quadratura.py`, PDF vero (reportlab) su carta intestata, come «Dati e fonti». Struttura:

1. **Esito**: una riga con l'esito complessivo, data, revisione della pratica, soglia usata.
2. **Quadrature eseguite**: per ogni confronto rigo (modulo e numero se il file è calcolabile), documento e pagina,
   valore del documento, valore atteso, valore dichiarato, differenza, esito.
3. **Punti aperti**: differenze sostanziali, documenti discordi, riscontri senza rigo, riscontri da confermare.
4. **Cosa non è stato possibile verificare**: righi senza riscontro, confronti senza un termine, con il motivo.

Entra nel fascicolo dopo «Dati e fonti», se la pratica ha riscontri.

## 10. Test (scritti prima del codice)

| File | Che cosa prova |
|---|---|
| `tests/test_migrazioni_schema3.py` | archivio 0.6.0 (schema 2, DDL congelato nel test) con pratica, allegato e fonte → schema 3, copia `prima-migrazione-2-3`, dati intatti; archivio 0.5.0 (schema 1) → 3 in due passi; passo che fallisce lascia l'archivio com'era |
| `tests/test_quadratura_invarianza.py` | su `caso_completo`, `caso_titoli`, `caso_testamento`: XML byte per byte, impronta e revisione uguali prima e dopo riscontri proposti, confermati, rifiutati, superati e dopo il calcolo della quadratura |
| `tests/test_quadratura_regole.py` | caso sintetico che quadra per intero; un caso negativo per ogni codice del §6, che fa scattare quello e solo quello; valori attesi calcolati a mano nel test |
| `tests/test_quadratura_arrotondamenti.py` | caso con sole differenze di arrotondamento (terzi, troncamento, eccesso): nessuna sostanziale; soglia cambiata; titolo su due righi; funzione di arrotondamento uguale a `_somma_in_euro` |
| `tests/test_riscontri_servizio.py` | tipi e campi; documento di altra pratica, pagina inesistente, rigo del quadro sbagliato rifiutati; conferma, rifiuto, correzione (superato); rigo eliminato; idempotenza; PDF/A; eliminazione |
| `tests/test_mcp_quadratura.py` | `quadratura` e `riscontri_pratica` in lettura; `proponi_riscontri` in sola lettura → `SOLA_LETTURA`; nessuno strumento di conferma; ogni strumento classificato; stesso esito di API e Servizio |
| `tests/test_prospetto_quadratura.py` | le quattro sezioni, testata dello studio, tutti i confronti presenti |
| `tests/e2e/gui_quadratura.js` | sezione in File e invio prima di «Genera file», «Vai al dato», «Apri il documento», aggiunta e conferma di un riscontro |

A fine lavoro: suite Python completa, `tests/e2e`, XML di prova valido sull'XSD. Il file non cambia: il controllo
ufficiale locale non serve, lo dimostra il confronto byte per byte.

## 11. Rischi

1. **Doppio inserimento**: il riscontro ripete documento, pagina ed estratto della fonte. Senza un aiuto (domanda 5)
   il professionista scrive due volte.
2. **Rumore**: finché i riscontri sono pochi, quasi tutti i righi risultano «non verificati». Per questo stanno in un
   elenco a parte e non contano come differenze.
3. **Q3 sembra una verifica e non lo è**: confronta il programma con se stesso. Va detto nel prospetto.
4. **Visure**: senza la domanda 4 il confronto degli intestatari dipende da riscontri scritti a mano.
5. **Nomi**: senza codice fiscale l'abbinamento delle persone è meno sicuro; i casi dubbi escono come punti aperti.
6. **Seconda migrazione**: un archivio con schema 3 non si apre più con la 0.6.0 (messaggio già previsto).
7. **Tempo**: la quadratura genera il file di prova per leggere EE; da misurare su una pratica grande.
8. **Collegamento al rigo**: è manuale. Un riscontro collegato al rigo sbagliato produce una differenza vera in apparenza.

## 12. Domande

1. Tabella nuova `riscontri` (schema 3) e sette tipi del §3: confermi? Ne manca qualcuno che usi nelle verifiche?
2. Somma dei righi contro EE: va bene come al §6 (somma rifatta e stampata, sapendo che quadra sempre), oppure
   intendevi altro, per esempio il totale dei documenti contro EE?
3. Rigo senza riscontro: in «Cosa non è stato possibile verificare» (proposta mia) o fra i punti aperti?
4. Visure: registro anche le visure di «Carica visura» come documenti di lavoro e propongo dal lettore un riscontro
   `intestazione_immobile` per il solo defunto, da confermare? Oppure solo riscontri inseriti a mano o da Claude?
5. Fonti e riscontri: nella finestra della fonte aggiungo «Crea riscontro da questa fonte» (documento, pagina ed
   estratto già compilati)? E alla conferma di un riscontro vuoi che la stessa citazione diventi fonte del valore?
6. La quadratura non blocca «Genera file» (proposta mia). Vuoi un'opzione nelle Impostazioni, spenta di partenza, come
   per le fonti?
7. Firma: basta una riga in fondo al PDF «Verificato da … il …» da firmare a mano, o vuoi registrare nel programma
   chi ha visto la quadratura e quando?
8. Soglia predefinita 1,00 euro per importo arrotondato: va bene?
9. Riscontro inserito dal professionista: nasce già confermato, come le fonti?

## 13. Fase 2: scelte adottate (2026-12-12)

Il committente ha approvato la proposta («Approvo, procedi») senza rispondere alle domande del §12. Per ciascuna è stata
adottata la scelta proposta nel documento:

1. Tabella `riscontri` (schema 3) e i sette tipi del §3.
2. Somma dei righi contro EE come al §6: riga ricalcolata, che normalmente quadra.
3. Rigo senza riscontro: in «Cosa non è stato possibile verificare», non fra i punti aperti.
4. Visure: nessun collegamento con «Carica visura»; solo riscontri inseriti a mano o proposti da Claude. **Non fatto.**
5. «Crea riscontro da questa fonte» e fonte automatica alla conferma di un riscontro: **non fatti**.
6. La quadratura non blocca «Genera file»; nessuna opzione di blocco.
7. Firma: riga «Verificato da … il … firma …» in fondo al PDF, da firmare a mano.
8. Soglia predefinita 1,00 euro (100 centesimi, da 1 a 500) per ogni importo arrotondato.
9. Il riscontro inserito dal professionista nasce confermato.

Scostamenti dalla proposta:
- Quarto esito complessivo `nessun_confronto`, quando oltre alla somma dei righi contro EE non c'è alcun confronto con un
  documento (per non scrivere «Quadra» su una pratica senza riscontri).
- Codici in più: `RISCONTRO_DA_CONFERMARE`, `VALORE_DEL_RIGO_MANCANTE`, `EE_NON_CALCOLABILE`.
- I «non verificati» non cambiano l'esito.
- Interfaccia: un riscontro non si modifica (si toglie e se ne aggiunge uno nuovo); il prospetto si apre da File e invio,
  non c'è una voce nel menu Operazioni.
