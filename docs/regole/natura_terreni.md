# Natura dei terreni (quadri EB ed EL)

**Fonti**: Fascicolo I p. PDF 21 («Natura»: codice dalla tabella «Codici natura - terreni»; per i fabbricati in corso di
costruzione non accatastati i dati del terreno con la lettera C) e p. PDF 67 (Allegato 3); XSD `reg:CodiciNatura_Terreni`
(F bene futuro, EU ente urbano, C fabbricato in corso di costruzione, R fabbricato rurale, LE lotto edificabile, PF porzione di
bene futuro, T terreno); annotazioni di `fornituraSUC13_v1.xsd` su `QuadroEB`, `Valore`, `RedditoDominicale` e `QuotaValore`.

**Regole applicate dall'11/12/2026**
- Tutte le nature usano lo stesso rigo del terreno (superficie, reddito dominicale, possesso, diritto, tipologia, valore).
- Natura R (fabbricato rurale) con un valore proprio: come le altre.
- Natura R **senza** valore proprio (compreso nel valore del terreno): le fonti chiedono Valore assente, reddito dominicale
  obbligatorio, almeno un rigo con natura T e valori quota assenti. Non ancora gestito: il file non si genera e il motivo lo dice.
- Valore catastale (art. 34 c. 5 TUS, `valore_catastale.py`): calcolato solo per T e R non edificabili, come prima.
- Quadro EF con soli terreni non edificabili (`ef_terreni_e_minimo.md`): il criterio resta la tipologia 3; con nature C e R su
  tipologia 3 il controllo ufficiale locale accetta il calcolo.

**Prova**: `tests/test_casi_bloccati_20261211.py`. Nature C, LE, EU, R, F, PF esportate. C (tipologia 3), LE, R ed EU
positive al controllo ufficiale SUC13 2.3.1 eseguito in locale (dati sintetici).
