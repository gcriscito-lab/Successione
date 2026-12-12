"use strict";
// 11/12/2026, richiesta dell'utente: invio della dichiarazione dal programma con Entratel-Multifile e le credenziali Entratel.
// DOPPIO DI TEST: archivio sintetico e Multifile finto (prepara_multifile.py, multifile_finto.py) su un server proprio,
// porta 8827, con dati e configurazione temporanei. Nessun invio reale: il protocollo e' quello scritto dal finto.
// Uso: node gui_invio_multifile.js   (SUCCESSIONI_PYTHON = python con le dipendenze; PYTHONPATH impostato qui)
const assert = require("node:assert/strict");
const { spawn, execFileSync } = require("node:child_process");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const http = require("node:http");
const { chromium } = require("playwright");
const { ok } = require("./verifiche");

const RADICE = path.resolve(__dirname, "..", "..");
const PY = process.env.SUCCESSIONI_PYTHON || "python";
const PORTA = 8827;

function risponde(url) {
  return new Promise(r => { const q = http.get(url, res => { res.resume(); r(true); }); q.on("error", () => r(false)); q.setTimeout(2000, () => { q.destroy(); r(false); }); });
}
async function attendiServer(url, secondi = 60) {
  const fine = Date.now() + secondi * 1000;
  while (Date.now() < fine) { if (await risponde(url)) return; await new Promise(r => setTimeout(r, 300)); }
  throw new Error("il server di prova non risponde sulla porta " + PORTA);
}

async function run(page, info) {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  await page.setViewportSize({ width: 1910, height: 1000 });
  await page.goto(`http://127.0.0.1:${PORTA}/?t=t0k`);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema && S.pratiche.length);
  await page.evaluate(id => apri(id, "AN"), info.pid);
  await page.waitForFunction(() => S.P);

  // 1. altri file nelle cartelle di Multifile: niente pulsante, il motivo e' scritto
  const altro = path.join(info.lav, "file_da_inviare", "ALTRA_DICHIARAZIONE.ccf");
  fs.writeFileSync(altro, "altro");
  await page.evaluate(() => vaiFile());
  await page.waitForSelector("#multifile_non_pronto");
  ok(await page.locator("#invia_multifile").count() === 0, "con altri file in Multifile il pulsante d'invio non c'è");
  ok((await page.textContent("#multifile_non_pronto")).includes("ALTRA_DICHIARAZIONE.ccf"), "la nota dice quale file blocca l'invio");
  fs.unlinkSync(altro);

  // 2. cartelle pulite: pulsante, domanda di conferma con il cursore su «Annulla»; «Annulla» non invia nulla
  await page.evaluate(() => vaiFile());
  await page.waitForSelector("#invia_multifile");
  const nota = await page.textContent("#invioPratica");
  ok(!nota.includes("il programma non trasmette nulla"), "la nota non dice più che il programma non trasmette");
  await page.click("#invia_multifile");
  await page.waitForSelector("#dConferma[open]");
  ok((await page.textContent("#dConfermaT")).trim() === "Invio all'Agenzia delle Entrate", "titolo della domanda");
  ok(await page.evaluate(() => document.activeElement && document.activeElement.dataset.risposta === "no"), "il cursore parte da «Annulla»");
  ok((await page.textContent("[data-risposta=si]")).trim() === "Invia all'Agenzia", "il pulsante dice l'azione");
  ok((await page.textContent("#dConfermaTesto")).includes("password dell'ambiente di sicurezza"), "spiega dove si scrive la password");
  await page.click("[data-risposta=no]");
  await page.waitForFunction(() => !document.getElementById("dConferma"));
  ok(fs.readdirSync(path.join(info.lav, "file_da_autenticare")).length === 0, "con «Annulla» nessun file va a Multifile");

  // 3. invio: Multifile (finto) autentica e invia, il protocollo compare nel messaggio e nella scheda
  await page.click("#invia_multifile");
  await page.waitForSelector("#dConferma[open]");
  await page.click("[data-risposta=si]");
  await page.waitForFunction(() => /protocollo 26121200000000999/.test(document.getElementById("msg").textContent), null, { timeout: 90000 });
  ok(true, "messaggio con il protocollo assegnato");
  await page.waitForFunction(() => /Entratel-Multifile · 26121200000000999/.test((document.getElementById("invioPratica") || {}).textContent || ""), null, { timeout: 15000 });
  ok(true, "la scheda mostra il tentativo con Entratel-Multifile e il protocollo");
  ok(await page.locator("#invia_multifile").count() === 0, "dopo l'invio il pulsante non c'è più");
  const inviati = fs.readdirSync(path.join(info.lav, "file_inviati"));
  ok(inviati.length === 1 && inviati[0].endsWith(".ccf"), "un solo file inviato da Multifile");
  ok(fs.readdirSync(path.join(info.lav, "file_da_inviare")).length === 0, "nessun file lasciato da inviare");
  assert.deepEqual(errori, [], "nessun errore nella pagina");
  return { inviati };
}

(async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "succ_mf_e2e_"));
  const envPy = { ...process.env, PYTHONPATH: path.join(RADICE, "src") };
  let srv = null, browser = null, esito = 1;
  try {
    const info = JSON.parse(execFileSync(PY, [path.join(__dirname, "prepara_multifile.py"), dir], { env: envPy, encoding: "utf-8" }));
    srv = spawn(PY, ["-c", `import uvicorn; from successioni.web import crea_app; uvicorn.run(crea_app(token="t0k", porta=${PORTA}), host="127.0.0.1", port=${PORTA}, log_level="warning")`],
      { env: { ...envPy, SUCCESSIONI_DATA: path.join(dir, "dati"), SUCCESSIONI_CONFIG: path.join(dir, "configurazione.json"), SUCCESSIONI_ENTRATEL_MULTIFILE: info.mf }, stdio: "inherit" });
    await attendiServer(`http://127.0.0.1:${PORTA}/`);
    browser = await chromium.launch({ headless: true });
    console.log(JSON.stringify(await run(await browser.newPage(), info)));
    esito = 0;
  } catch (e) {
    console.error(e);
  } finally {
    if (browser) await browser.close();
    if (srv) { srv.kill(); await new Promise(r => setTimeout(r, 500)); }
    try { fs.rmSync(dir, { recursive: true, force: true }); } catch (_) { /* cartella temporanea */ }
    process.exit(esito);
  }
})();
