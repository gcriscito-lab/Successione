# Dichiarazione sostitutiva (codici 1, 2 e 3)

Implementazione: `src/successioni/telematico/sostitutiva.py`; prove: `tests/test_sostitutiva.py`, `tests/test_sostitutiva_vbis.py`, `tests/test_prepara_sostitutiva.py`; codice 3: `docs/regole/frontespizio.md`.

## Fonti
- `fornituraSUC13_v1.xsd`: `Frontespizio/TipoDichiarazione` (scelta `PrimaDichiarazione` | `DichiarazioneSostitutiva` + `EstremiPrimaDichiarazione`), annotazioni di `DataDecesso`, `ImpostaIpotecariaVersata`, `ImpostaCatastaleVersata`, `ImpostaCalcolata/ImpostaVersata`, `Circoscrizioni_Numero`.
- Fascicolo I (Nov 2023), pp. PDF 11-13 (tipo di dichiarazione, codici 1/2/3, estremi) e 41-47: rigo EF6 a p. 41 («rigo EF8 della dichiarazione che si intende sostituire»), EF8 a p. 42, EF12 ed EF14 a p. 44 (EF12: imposta catastale gia' versata «nelle precedenti dichiarazioni», «rigo EF14 della dichiarazione che si intende sostituire»), EF15 ed EF16 a pp. 44-46, EF18bis col. 3 a p. 47.

## Regole applicate
- La sostitutiva sostituisce integralmente la precedente: contiene tutti i quadri, non solo le modifiche.
- Estremi della prima dichiarazione: anno >= 2014 e >= anno del decesso; **volume 88888 o 88889** (annotazione XSD; il controllo ufficiale locale scarta ogni altro valore); numero di sole cifre, al massimo 6.
- EF6 / EF12 / EF18bis col. 3: imposte gia' versate (euro interi).
- Codice 1: l'imposta ipotecaria e catastale da versare, se dovuta, non e' inferiore a 200 euro; sezioni III e IV (circoscrizioni delle nuove trascrizioni) compilate.
- Codice 2: sezioni III e IV non compilate.
- Codice 3 (integrativa con sola documentazione): il file contiene solo frontespizio e quadro EG; niente calcolo dell'imposta e niente imposte gia' versate (`e_integrativa`, `frontespizio.riduci_per_integrativa`).
- Imposta di successione (V-bis): ricalcolata su tutti i dati della dichiarazione; da versare = imposta - gia' versata (zero se <= 10 euro).

## Campi (`opzioni.telematico.dichiarazione`)
`codice_sostitutiva` (1|2|3), `prima_anno`, `prima_volume`, `prima_numero`, `ipotecaria_versata`, `catastale_versata`, `successione_versata`; con `opzioni.tipo_dichiarazione = "sostitutiva"`.

## Preparazione dalla pratica gia' presentata (dalla 0.6)
`Servizio.prepara_sostitutiva` (`POST /api/pratiche/{pid}/sostitutiva`) crea una NUOVA pratica dalla pratica gia' presentata;
quella di partenza non cambia. Ogni valore compilato riporta la sua fonte; cio' che manca o e' incerto e' elencato con il motivo.
- Estremi della dichiarazione sostituita (anno, volume, numero): dalle note di registrazione della pratica di partenza, cioe'
  dall'attestazione di avvenuta presentazione acquisita.
- EF6 ed EF12: dai righi EF8 (`ImpostaIpotecariaDaVersare`) ed EF14 (`ImpostaCatastaleDaVersare`) del file telematico
  realmente trasmesso (tentativo «trasmesso» con protocollo, modalita' diversa da «simulata»), letto dall'archivio.
- Non si compilano: EF18bis col. 3 (imposta «effettivamente gia' pagata»: e' un pagamento, non un dato della dichiarazione);
  EF6 ed EF12 se la dichiarazione trasmessa era gia' una sostitutiva (il rigo EF12 somma le imposte versate «nelle precedenti
  dichiarazioni»: da verificare a mano); EF6 ed EF12 con il codice 3.
- Allegati e documenti del quadro EG: copiati (stessi file, righe nuove); preventivo e note di registrazione: no.

## Limiti
- Imposta gia' versata superiore alla riliquidata: nel file si indica l'imposta riliquidata e l'avviso
  `ECCEDENZA_IMPOSTA_VERSATA_DA_RIMBORSARE` indica l'eccedenza da chiedere a rimborso all'ufficio (Fascicolo I p. PDF 47).
- Tardive con imposta aggiuntiva: sanzioni e interessi DICHIARATI dal professionista nella Sezione VI, non calcolati (`docs/regole/pagamenti_crediti.md`, par. 3).
- Immobili in piu' comuni: coperti (vedi `telematico/conservatorie.py`); con il codice 1 il campo facoltativo `circoscrizioni_nuove` limita le circoscrizioni alle nuove trascrizioni (default: tutte).

## Evidenza
Controllo ufficiale SUC13 2.3.1 eseguito in locale il 2026-11-05: esito positivo per i codici 1 e 2 su dati sintetici (codice 3: vedi `docs/regole/frontespizio.md`). La preparazione dalla pratica gia' presentata e' provata solo con invii sintetici scritti nell'archivio di prova. Non e' un invio ne' una verifica con l'Agenzia.
