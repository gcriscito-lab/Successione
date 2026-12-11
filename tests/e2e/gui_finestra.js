"use strict";
// 11/12/2026, dati SINTETICI: interfaccia nella finestra del programma (WebView2, simulata con window.chrome.webview).
// - window.successioniStatoChiusura(): sincrona, {modifiche, salvataggio} sulla pagina iniziale e con una pratica aperta;
// - un file lasciato fuori da una zona di caricamento non apre il file al posto del programma (drop annullato, messaggio);
//   dentro la zona «Aggiungi un documento» il file finisce nel campo come prima;
// - anteprima: «Apri in una nuova scheda» solo nel browser, non nella finestra.
// Uso: node gui_finestra.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
const lascia = (sel, nome) => (([s, n]) => {
  const dt = new DataTransfer(); dt.items.add(new File(["%PDF-1.4 prova"], n, { type: "application/pdf" }));
  const el = document.querySelector(s);
  const ev = new DragEvent("drop", { dataTransfer: dt, bubbles: true, cancelable: true }); el.dispatchEvent(ev);
  return ev.defaultPrevented;
});
async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  page.on("dialog", d => d.dismiss());
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema);
  // stato per la chiusura: pagina iniziale
  assert.deepEqual(await page.evaluate(() => window.successioniStatoChiusura()), { modifiche: 0, salvataggio: false });
  assert.equal(await page.evaluate(() => IN_FINESTRA), false, "nel browser normale non e' la finestra del programma");

  // file lasciato sulla pagina iniziale (nessuna zona): annullato, con messaggio
  assert.equal(await page.evaluate(lascia(), ["#vista", "fuori.pdf"]), true, "drop fuori zona annullato");
  assert.match(await page.textContent("#msg"), /File non caricato/);

  // pratica aperta: modifiche contate come per il beforeunload
  const pid = await page.evaluate(async () => (await post("/api/pratiche", { titolo: "Finestra e2e", iniziali: [{ op: "upsert", coll: "persone",
    id: "p_fines00001", campi: { ruolo: "defunto", cognome: "FINESTRA", nome: "PROVA" } }] })).pratica_id);
  await page.evaluate(async id => { await caricaPratiche(); await apri(id); }, pid);
  await page.waitForFunction(id => S.P && S.P.pratica_id === id && S.Q, pid);
  await page.fill("#vista input[id$='cognome'], #vista [data-campo='cognome'] input", "FINESTRAX").catch(async () => {
    await page.evaluate(() => S.dirty.set("prova", {}));   // ripiego se il campo cambia nome: stessa mappa del beforeunload
  });
  await page.evaluate(() => { const a = document.activeElement; if (a && a.blur) a.blur(); });
  const st = await page.evaluate(() => window.successioniStatoChiusura());
  assert.ok(st.modifiche >= 1 && st.salvataggio === false, JSON.stringify(st));

  // zona «Aggiungi un documento» (quadro EG): il file va nel campo e nulla si carica da solo
  await page.evaluate(() => { S.dirty.clear(); S.nuove.clear(); scegliQuadro("EG"); });
  await page.waitForSelector("section.allegati input[type=file]");
  assert.equal(await page.evaluate(lascia(), ["section.allegati", "dentro.pdf"]), true);
  assert.equal(await page.evaluate(() => document.querySelector("section.allegati input[type=file]").files[0].name), "dentro.pdf");

  // anteprima nel browser: «Apri in una nuova scheda» presente
  await page.evaluate(() => anteprima("/api/guida/fascicolo1.pdf#page=1", "Prova"));
  assert.equal(await page.locator("#dAnteprima a", { hasText: "Apri in una nuova scheda" }).count(), 1);
  await page.evaluate(() => document.getElementById("dAnteprima").close());

  // stessa pagina come nella finestra del programma: niente «nuova scheda»
  const ctx = await page.context().browser().newContext();   // contesto a parte: il token dell'indirizzo crea il suo cookie
  const p2 = await ctx.newPage(); p2.on("pageerror", e => errori.push(String(e)));
  await p2.addInitScript(() => { window.chrome = window.chrome || {}; window.chrome.webview = { postMessage() {} }; });
  await p2.setViewportSize({ width: 1600, height: 900 });
  await p2.goto(url);
  await p2.waitForFunction(() => typeof S !== "undefined" && S.schema);
  assert.equal(await p2.evaluate(() => IN_FINESTRA), true);
  await p2.evaluate(() => anteprima("/api/guida/fascicolo1.pdf#page=1", "Prova"));
  assert.equal(await p2.locator("#dAnteprima a", { hasText: "Apri in una nuova scheda" }).count(), 0);
  assert.equal(await p2.locator("#dAnteprima button", { hasText: "Chiudi" }).count(), 1);
  await ctx.close();

  await page.evaluate(async id => { await post("/api/pratiche/" + id + "/elimina", { conferma: "Finestra e2e" }); }, pid);
  assert.deepEqual(errori, []);
  return { esito: "passato", ambito: "GUI locale, dati sintetici (finestra simulata)" };
}
module.exports = { run };
if (require.main === module) (async () => {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ headless: true });
  try { console.log(JSON.stringify(await run(await browser.newPage(), process.argv[2]))); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
