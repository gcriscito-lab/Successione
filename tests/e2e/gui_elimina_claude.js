"use strict";
// 11/12/2026, dati SINTETICI: stato di Claude (MCP) nella barra di stato, da /api/info, con clic che apre le Impostazioni;
// «Elimina la pratica…» in fondo al menu Operazioni, con conferma riscrivendo il titolo (pulsante attivo solo se coincide),
// ritorno alla pagina iniziale e pratica sparita dall'archivio.
// Uso: node gui_elimina_claude.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  page.on("dialog", d => d.dismiss());   // nessun confirm() atteso: se compare, la prova lo rifiuta
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema && STUDIO.claude);
  // stato di Claude: coincide con /api/info e porta alla sezione «Operatività e sicurezza»
  const info = await page.evaluate(() => api("/api/info"));
  const claude = page.locator("#sb button.claude");
  assert.equal(await claude.textContent(), info.claude.sola_lettura ? "Claude: sola lettura" : "Claude: può modificare");
  assert.equal(await claude.getAttribute("data-sola-lettura"), String(info.claude.sola_lettura));
  assert.match(await claude.getAttribute("title"), /Impostazioni/);
  await claude.click();
  await page.waitForFunction(() => $("#imp").open);
  await page.click("#iChiudi");
  await page.waitForFunction(() => !$("#imp").open);

  // pratica sintetica da eliminare
  const titolo = "Elimina e2e Prova";
  const pid = await page.evaluate(async t => (await post("/api/pratiche", { titolo: t, iniziali: [{ op: "upsert", coll: "persone",
    id: "p_elime2e001", campi: { ruolo: "defunto", cognome: "ELIMINA", nome: "PROVA" } }] })).pratica_id, titolo);
  await page.evaluate(async id => { await caricaPratiche(); await apri(id); }, pid);
  await page.waitForFunction(id => S.P && S.P.pratica_id === id && S.Q, pid);
  assert.equal(await page.locator("#sb button.claude").count(), 1, "stato di Claude anche con la pratica aperta");

  // voce in fondo al menu Operazioni di un quadro a tabella (come «Duplica la pratica…»), in rosso
  await page.evaluate(() => scegliQuadro("EA"));
  await page.click("details.operazioni > summary");
  const voci = await page.$$eval("details.operazioni .menu-op button span:first-child", v => v.map(x => x.textContent));
  assert.equal(voci[voci.length - 1], "Elimina la pratica…");
  await page.locator("details.operazioni .menu-op button", { hasText: "Elimina la pratica…" }).click();
  await page.waitForSelector("#dElimina[open]");
  const ok = page.locator("#dElimina button.pil");
  assert.equal(await ok.isDisabled(), true, "pulsante spento finché il titolo non coincide");
  await page.fill("#elimTitolo", "Elimina e2e");
  assert.equal(await ok.isDisabled(), true);
  // Annulla: si chiude senza la domanda sui dati inseriti, la pratica resta
  await page.locator("#dElimina button", { hasText: "Annulla" }).click();
  await page.waitForFunction(() => !document.querySelector("#dElimina[open]"));
  assert.equal(await page.evaluate(() => S.P && S.P.pratica_id), pid);

  // riepilogo dal server (GET .../elimina, simulato): avviso sulle prove d'invio e blocco con un invio senza esito
  const apriElimina = async () => {
    await page.click("details.operazioni > summary");
    await page.locator("details.operazioni .menu-op button", { hasText: "Elimina la pratica…" }).click();
    await page.waitForSelector("#dElimina[open]");
  };
  const simula = risposta => page.route("**/api/pratiche/*/elimina", r => r.request().method() === "GET"
    ? r.fulfill({ json: { pratica_id: pid, titolo, allegati: 2, lavorazioni: 1, prove_di_invio: {}, avviso: null, invio_non_concluso: [], ...risposta } }) : r.continue());
  await simula({ avviso: "Questa pratica risulta trasmessa: si cancellano anche ricevute e protocollo.", invio_non_concluso: ["job_x"] });
  await apriElimina();
  assert.match(await page.textContent("#elimAvviso"), /risulta trasmessa/);
  assert.match(await page.textContent("#elimBloccata"), /invio senza esito/);
  assert.match(await page.textContent("#elimConteggi"), /2 allegati e 1 registrazione/);
  assert.equal(await page.locator("#elimTitolo").isDisabled(), true);
  assert.equal(await ok.isDisabled(), true);
  await page.locator("#dElimina button", { hasText: "Annulla" }).click();
  await page.unroute("**/api/pratiche/*/elimina");
  await simula({ avviso: "Avviso di prova." });
  await apriElimina();
  assert.equal(await page.locator("#elimBloccata").count(), 0);
  await page.fill("#elimTitolo", titolo);
  assert.equal(await ok.isDisabled(), false, "con il solo avviso si puo' confermare");
  await page.locator("#dElimina button", { hasText: "Annulla" }).click();
  await page.unroute("**/api/pratiche/*/elimina");
  await page.waitForFunction(() => !document.querySelector("#dElimina[open]"));

  await page.click("details.operazioni > summary");
  await page.locator("details.operazioni .menu-op button", { hasText: "Elimina la pratica…" }).click();
  await page.waitForSelector("#dElimina[open]");
  await page.fill("#elimTitolo", "  " + titolo + " ");
  assert.equal(await ok.isDisabled(), false);
  await ok.click();
  await page.waitForFunction(() => !S.P && /eliminata/.test($("#msg").textContent));
  const testo = await page.textContent("#msg");
  assert.match(testo, /Pratica «Elimina e2e Prova» eliminata/);
  assert.match(testo, /copie di sicurezza/);
  assert.equal(await page.evaluate(id => S.pratiche.some(p => p.id === id), pid), false);
  const stato = await page.evaluate(async id => (await rete("/api/pratiche/" + id)).status, pid);
  assert.equal(stato, 404);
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
