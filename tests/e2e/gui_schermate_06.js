"use strict";
// Schermate della 0.6 (13/12/2026), dati SINTETICI: menu «Azioni» sulla riga della pagina iniziale (Duplica, Elimina: F12),
// caselle del frontespizio in Dati generali (F1), testi corretti sulla sostitutiva codice 3 (F7a), pannello della riga con
// intestazione e comandi fissi (G1), titolo breve dei quadri degli immobili (G2), scadenza breve (G3), blocchi del file in
// rosso nella barra di stato (G6), griglia delle quote a 1366 px (G8), importi con i separatori (G9), etichette intere (G10).
// Uso: node gui_schermate_06.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  await page.setViewportSize({ width: 1910, height: 1000 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema);
  const titolo = "Schermate e2e " + Math.random().toString(36).slice(2, 8).toUpperCase();   // unico: la prova si puo' ripetere
  const pid = await page.evaluate(async titolo => {
    const id = (await post("/api/pratiche", { titolo, iniziali: [
      { op: "upsert", coll: "persone", id: "p_sch06def1", campi: { ruolo: "defunto", cognome: "SCHERMATE", nome: "PROVA", data_decesso: "2026-05-10" } },
      { op: "upsert", coll: "persone", id: "p_sch06ere1", campi: { ruolo: "erede", cognome: "SCHERMATE", nome: "ANNA" } },
      { op: "upsert", coll: "persone", id: "p_sch06ere2", campi: { ruolo: "erede", cognome: "SCHERMATE", nome: "LUCA" } },
      { op: "upsert", coll: "beni", id: "b_sch06fab1", campi: { tipo: "fabbricato", comune: "Roma", foglio: "100", particella: "200",
        categoria: "A/2", rendita: "1000.00", diritto: "1", quota_defunto: "1/1", valore: "126000" } }] })).pratica_id;
    await caricaPratiche(); return id;
  }, titolo);
  await page.fill("#homeFiltri input[type=search]", "");
  const riga = `#elencoPratiche tr[data-pratica="${pid}"]`;
  await page.waitForSelector(riga);

  // F12: menu «Azioni» in fondo alla riga; il menu aperto non e' tagliato dalla tabella
  await page.click(`${riga} .menu-riga > summary`);
  const voci = await page.$$eval(`${riga} .menu-riga[open] .menu-op button`, l => l.map(b => b.textContent));
  assert.deepEqual(voci, ["Duplica la pratica…", "Elimina la pratica…"]);
  assert.equal(await page.$eval("table.tab-pratiche", t => getComputedStyle(t).overflow), "visible", "con il menu aperto la tabella non taglia");
  // l'elenco si ridisegna da solo (stato delle pratiche dal server): il menu aperto e il cursore restano
  await page.focus(`${riga} .menu-riga[open] button:has-text("Elimina")`);
  await page.evaluate(() => renderHome());
  assert.equal(await page.$eval(`${riga} .menu-riga`, d => d.open), true, "il ridisegno non chiude il menu");
  assert.equal(await page.evaluate(() => document.activeElement.textContent), "Elimina la pratica…", "il cursore resta sulla voce");
  await page.keyboard.press("Escape");
  assert.equal(await page.$eval(`${riga} .menu-riga`, d => d.open), false, "Esc chiude il menu");
  // Duplica dalla riga: si resta sulla pagina iniziale e la copia compare nell'elenco
  await page.click(`${riga} .menu-riga > summary`);
  await page.click(`${riga} .menu-riga[open] button:has-text("Duplica")`);
  await page.waitForSelector("#dDuplica[open] #dupTitolo");
  assert.equal(await page.inputValue("#dupTitolo"), "Copia di " + titolo);
  // 13/12/2026 (rilascio 0.6.1): su un PC carico lo stato dal server arriva dopo l'apertura del menu e ridisegnava l'elenco,
  // chiudendolo. Qui la risposta di /api/cruscotto e' ritardata apposta per riprodurlo sempre.
  let ritardate = 0;
  await page.route("**/api/cruscotto*", async r => { ritardate++; await new Promise(x => setTimeout(x, 1500)); await r.continue(); });
  await page.click("#dDuplica[open] button.pil");
  await page.waitForFunction(t => S.pratiche.some(p => p.titolo === "Copia di " + t), titolo);
  assert.equal(await page.evaluate(() => S.P), null, "dalla pagina iniziale la copia non si apre");
  const copia = await page.evaluate(t => S.pratiche.find(p => p.titolo === "Copia di " + t).id, titolo);
  // Elimina dalla riga: si conferma scrivendo il titolo, la copia sparisce
  const rigaCopia = `#elencoPratiche tr[data-pratica="${copia}"]`;
  await page.waitForSelector(rigaCopia);
  await page.click(`${rigaCopia} .menu-riga > summary`);
  await page.waitForTimeout(2000);                     // nel frattempo arriva lo stato ritardato e l'elenco si ridisegna
  assert.ok(ritardate > 0, "la risposta ritardata c'e' stata");
  await page.unroute("**/api/cruscotto*");
  await page.click(`${rigaCopia} .menu-riga[open] button:has-text("Elimina")`, { timeout: 5000 });
  await page.waitForSelector("#dElimina[open] #elimTitolo");
  assert.match(await page.textContent("#dElimina"), new RegExp("«Copia di " + titolo + "»"));
  await page.fill("#elimTitolo", "Copia di " + titolo);
  await page.click("#dElimina[open] button.pil");
  await page.waitForFunction(id => !S.pratiche.some(p => p.id === id), copia);
  assert.equal(await page.locator(rigaCopia).count(), 0);

  // F1 e F7a: caselle del frontespizio in Dati generali e nota sulla sostitutiva
  await page.click(`${riga} .apri-pratica`);
  await page.waitForFunction(id => S.P && S.P.pratica_id === id && S.Q, pid);
  await page.evaluate(() => scegliQuadro("AN"));
  await page.waitForSelector("#casiFrontespizio");
  assert.match(await page.textContent("#casiFrontespizio > summary"), /Legge straniera.*beneficio d'inventario.*residenza estera/);
  assert.doesNotMatch(await page.textContent("#vista"), /il codice 3, solo documentazione, no/);
  await page.evaluate(() => salvaOps([{ op: "set", sezione: "opzioni", campi: { tipo_dichiarazione: "sostitutiva" } }]));
  await page.waitForSelector("#notaSostitutiva");
  assert.match(await page.textContent("#notaSostitutiva"), /Codice 3 .*solo il frontespizio e il quadro EG/);
  assert.doesNotMatch(await page.textContent("#vista"), /non è ancora disponibile/);
  await page.evaluate(() => salvaOps([{ op: "set", sezione: "opzioni", campi: { tipo_dichiarazione: "originaria" } }]));
  await page.waitForFunction(() => !document.getElementById("notaSostitutiva"));

  // G3: scadenza breve accanto al nome, la frase intera nel suggerimento
  await page.waitForFunction(() => !document.getElementById("terminePratica").hidden);
  assert.match(await page.textContent("#terminePratica"), /^(Entro il \d\d\/\d\d\/\d{4} · \d+ gg|Scade oggi|Termine scaduto da \d+ giorn[oi])$/);

  // G2: titolo breve del quadro EC con il nome ufficiale sotto
  await page.evaluate(() => scegliQuadro("EC"));
  await page.waitForSelector(".testa-quadro h1 .titolo-breve");
  assert.equal(await page.textContent(".testa-quadro h1 .nome-ufficiale"), "Attivo ereditario catasto fabbricati");
  assert.match(await page.textContent(".testa-quadro h1 .titolo-breve"), /^Fabbricati/);

  // G1, G9, G10: pannello della riga
  await page.click("#vista tbody tr[data-key]");
  await page.waitForSelector(".ins .ins-testa .chiudi-ins");
  assert.equal(await page.inputValue('.ins input[name="valore"]'), "126.000", "importo con il separatore delle migliaia");
  assert.equal(await page.inputValue('.ins input[name="rendita"]'), "1.000,00");
  // togliere una cifra da «126.000» da' «12600», non «126.00» (= 126 euro): alla prima modifica i separatori spariscono
  await page.focus('.ins input[name="valore"]');
  assert.equal(await page.evaluate(() => nMod()), 0, "entrare nel campo non e' una modifica");
  await page.keyboard.press("End"); await page.keyboard.press("Backspace");
  assert.equal(await page.inputValue('.ins input[name="valore"]'), "12600");
  assert.equal(await page.evaluate(() => S.dirty.get("e:beni:b_sch06fab1").campi.valore), "12600");
  await page.fill('.ins input[name="valore"]', "130500");
  await page.focus('.ins input[name="rendita"]');
  assert.equal(await page.inputValue('.ins input[name="valore"]'), "130.500");
  assert.equal(await page.inputValue('.ins input[name="rendita"]'), "1.000,00", "entrare nel campo non cambia il testo");
  await page.click(".ins .az button.pil");                      // Salva
  await page.waitForFunction(() => nMod() === 0 && !S.writeBusy);
  assert.equal(await page.evaluate(() => S.P.dati.beni.find(b => b.id === "b_sch06fab1").valore), "130500");
  // sovrascrivere un campo che mostra «130.500»: il testo selezionato si sostituisce (prima si aggiungeva in coda)
  assert.equal(await page.inputValue('.ins input[name="valore"]'), "130.500");
  await page.fill('.ins input[name="valore"]', "126.000");
  assert.equal(await page.evaluate(() => S.dirty.get("e:beni:b_sch06fab1").campi.valore), "126000");
  await page.click(".ins .az button.pil");
  await page.waitForFunction(() => nMod() === 0 && !S.writeBusy && S.P.dati.beni.find(b => b.id === "b_sch06fab1").valore === "126000");
  await page.waitForFunction(() => /rendita 1\.000,00 × 1,05/.test(document.querySelector(".ins").textContent));
  assert.match(await page.textContent(".ins"), /= 126\.000 euro/);   // valore catastale: non dipende dal valore dichiarato
  const tagliate = await page.$$eval(".ins label", l => l.filter(x => x.offsetParent && x.scrollWidth > x.clientWidth + 1).map(x => x.textContent));
  assert.deepEqual(tagliate, [], "nessuna etichetta tagliata nel pannello");
  const pos = await page.$eval(".ins", ins => {
    ins.scrollTop = ins.scrollHeight;   // in fondo: l'intestazione resta in alto
    const a = ins.getBoundingClientRect(), t = ins.querySelector(".ins-testa").getBoundingClientRect();
    ins.scrollTop = 0;                  // in cima: «Salva» resta in basso
    const z = ins.querySelector(".az").getBoundingClientRect();
    return { lungo: ins.scrollHeight > ins.clientHeight, testa: Math.abs(t.top - a.top) <= 2, az: Math.abs(z.bottom - a.bottom) <= 2 };
  });
  if (pos.lungo) { assert.ok(pos.testa, "titolo e «Chiudi» restano in alto"); assert.ok(pos.az, "«Salva» resta in basso"); }

  // G6: i punti da sistemare per il file sono in rosso, diversi dagli avvisi (ambra)
  await page.evaluate(() => scegliQuadro("AN"));
  const blocco = await page.$("#sbBlocchi");
  if (blocco) {
    const [cBlocco, cEr] = await page.evaluate(() => { const p = document.createElement("span"); p.style.color = "var(--er)"; document.body.append(p);
      const r = [getComputedStyle(document.getElementById("sbBlocchi")).color, getComputedStyle(p).color]; p.remove(); return r; });
    assert.equal(cBlocco, cEr, "colore dei blocchi del file");
    assert.ok(!(await blocco.evaluate(b => b.classList.contains("am"))));
  }

  // G8: a 1366 px la griglia delle quote sta nel riquadro, «Esito» compreso
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.evaluate(() => scegliQuadro("DV"));
  await page.click(".seg-vista >> text=Griglia delle quote");
  await page.waitForSelector(".tab-griglia tbody tr");
  const g = await page.$eval(".tab-griglia", t => ({ tab: t.getBoundingClientRect().right, box: t.parentElement.getBoundingClientRect().right,
    esito: t.querySelector("thead th:last-child").getBoundingClientRect().right }));
  assert.ok(g.esito <= g.box + 1 && g.tab <= g.box + 1, "colonna «Esito» visibile senza scorrere: " + JSON.stringify(g));

  // pulizia: archiviata, per non pesare sulle altre prove
  await page.evaluate(async id => post("/api/pratiche/" + id + "/archivia", { archiviata: true }), pid);
  await page.click("#bHome");
  assert.deepEqual(errori, []);
  return { esito: "passato", ambito: "GUI locale, dati sintetici" };
}
module.exports = { run };
if (require.main === module) (async () => {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ headless: true });
  try { console.log(JSON.stringify(await run(await browser.newPage(), process.argv[2]))); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
