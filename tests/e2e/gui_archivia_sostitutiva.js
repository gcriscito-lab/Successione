"use strict";
// Pulsanti della 0.6 (12/12/2026), dati SINTETICI: archiviare una pratica e riportarla fra le attive (pagina iniziale, filtro
// «Archiviate», menu Operazioni, «File e invio») e preparare la dichiarazione sostitutiva con il riepilogo di cio' che il
// programma ha compilato, di cio' che resta da compilare e degli allegati copiati. Nessun invio: la pratica di partenza non ha
// invii, quindi i righi EF6 ed EF12 risultano da compilare.
// Uso: node gui_archivia_sostitutiva.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema);
  const titolo = "Archivio e2e " + Math.random().toString(36).slice(2, 8).toUpperCase();   // unico: la prova si puo' ripetere
  const pid = await page.evaluate(async titolo => {
    const id = (await post("/api/pratiche", { titolo, iniziali: [{ op: "upsert", coll: "persone", id: "p_arcsost01",
      campi: { ruolo: "defunto", cognome: "ARCHIVIOEDUE", nome: "BIANCA", data_decesso: "2026-02-10" } }] })).pratica_id;
    // estremi di registrazione come dopo l'attestazione conservata (dati di fantasia)
    await post("/api/pratiche/" + id + "/aggiorna", { revisione_attesa: 1, chiave: crypto.randomUUID(), operazioni: [{ op: "set", sezione: "note",
      campi: { registrazione: { volume: "88888", numero: "654321", anno: "2026", fonte: "attestazione di prova" } } }] });
    const fd = new FormData(); fd.append("file", new File(["%PDF-1.4 prova"], "documento-prova.pdf", { type: "application/pdf" }));
    await api("/api/pratiche/" + id + "/allegati", { method: "POST", body: fd });
    await caricaPratiche(); return id;
  }, titolo);
  const righe = () => page.$$eval("#elencoPratiche tbody tr", t => t.map(x => x.dataset.pratica));
  await page.fill("#homeFiltri input[type=search]", "");
  await page.waitForSelector(`#elencoPratiche tr[data-pratica="${pid}"]`);

  // 1. dentro la pratica, «File e invio»: sezione «Dopo la presentazione» con i due comandi
  await page.click(`#elencoPratiche tr[data-pratica="${pid}"] .apri-pratica`);
  await page.waitForFunction(id => S.P && S.P.pratica_id === id, pid);
  await page.click("#navFile");
  await page.waitForSelector("#dopoPresentazione #bArchivia");
  assert.match(await page.textContent("#dopoPresentazione"), /non ha registrato un invio vero/);
  assert.equal(await page.textContent("#bArchivia"), "Archivia la pratica");
  await page.click("#bArchivia");
  await page.waitForFunction(() => /archiviata/.test(document.querySelector("#msg").textContent));
  await page.waitForSelector("#praticaArchiviata");
  assert.equal(await page.textContent("#bArchivia"), "Riporta fra le pratiche attive");
  const revDopo = await page.evaluate(() => S.P.revisione);
  assert.equal(revDopo, 2, "archiviare non crea una revisione nuova");

  // 2. pagina iniziale: fuori da «Tutte», dentro «Archiviate»; con un testo cercato compare anche in «Tutte», segnata
  await page.click("#bHome");
  await page.waitForFunction(() => !S.P && document.querySelector("#homeFiltri .chip"));   // l'elenco puo' essere vuoto (archivio nuovo)
  await page.fill("#homeFiltri input[type=search]", "");
  assert.equal((await righe()).includes(pid), false, "l'archiviata non sta fra le pratiche attive");
  assert.match(await page.textContent("#homeIntro"), /\d+ archiviat[ae]/);
  const chip = page.locator("#homeFiltri .chip", { hasText: "Archiviate" });
  await chip.click();
  assert.equal(await chip.getAttribute("aria-pressed"), "true");
  assert.ok((await righe()).includes(pid), "nel filtro «Archiviate»");
  const riga = page.locator(`#elencoPratiche tr[data-pratica="${pid}"]`);
  assert.match(await riga.getAttribute("class"), /archiviata/);
  assert.match(await riga.locator(".dett").textContent(), /Archiviata il \d{2}\/\d{2}\/\d{4}/);
  await page.locator("#homeFiltri .chip", { hasText: "Tutte" }).click();
  await page.fill("#homeFiltri input[type=search]", titolo);   // con un testo cercato compare anche fra le attive
  assert.deepEqual(await righe(), [pid]);
  // riportata fra le attive dalla riga
  await page.click(`#elencoPratiche tr[data-pratica="${pid}"] .azione-archivio`);
  await page.waitForFunction(id => { const p = S.pratiche.find(x => x.id === id); return p && !p.archiviata; }, pid);
  await page.waitForFunction(id => { const r = document.querySelector(`#elencoPratiche tr[data-pratica="${id}"]`); return r && !r.classList.contains("archiviata"); }, pid);
  await page.fill("#homeFiltri input[type=search]", "");
  assert.ok((await righe()).includes(pid), "di nuovo fra le attive");

  // 3. sostitutiva dal menu Operazioni di un quadro con tabella (EA): finestra, codice 2, riepilogo, apertura della nuova pratica
  // apertura completa (apri() sceglie il quadro AN alla fine) prima di passare al quadro EA
  await page.evaluate(async id => { await apri(id); msg(""); scegliQuadro("EA"); }, pid);
  await page.click("details.operazioni > summary");
  assert.ok(await page.locator(".menu-op button", { hasText: "Archivia la pratica" }).count(), "archiviazione anche nel menu");
  await page.locator(".menu-op button", { hasText: "Prepara la dichiarazione sostitutiva" }).click();
  await page.waitForSelector("#dSostitutiva[open]");
  assert.equal(await page.inputValue("#sostTitolo"), "Sostitutiva di " + titolo);
  await page.selectOption("#sostCodice", "3");
  assert.equal(await page.isVisible("#sostNota3"), true, "avviso sul codice 3");
  await page.selectOption("#sostCodice", "2");
  assert.equal(await page.isVisible("#sostNota3"), false);
  await page.click("#dSostitutiva button.pil");
  await page.waitForSelector("#dSostEsito[open]");
  const esito = await page.textContent("#dSostEsito");
  assert.ok(esito.includes("Nuova pratica «Sostitutiva di " + titolo + "»"), esito);
  assert.match(esito, /1 allegato copiato/);
  const compilati = await page.$$eval(".sost-compilati li", l => l.map(x => x.textContent));
  assert.ok(compilati.some(t => /^Tipo di dichiarazione: sostitutiva/.test(t)), compilati.join(" | "));
  assert.ok(compilati.some(t => /Tipo di sostitutiva \(codice\): 2/.test(t)));
  assert.ok(compilati.some(t => /Prima dichiarazione: volume: 88888.*Fonte: note di registrazione.*attestazione di prova/.test(t)));
  const daComp = await page.$$eval(".sost-da-compilare li", l => l.map(x => x.textContent));
  assert.ok(daComp.some(t => /già versata \(EF6\): Rigo EF6: nessun invio registrato/.test(t)), daComp.join(" | "));
  assert.ok(daComp.some(t => /EF18bis col\. 3/.test(t)));
  assert.equal(await page.locator(".sost-riferimenti").count(), 0, "nessun riferimento senza invio");
  await page.click("#sostApri");
  await page.waitForFunction(id => S.P && S.P.pratica_id !== id && /^Sostitutiva di/.test(S.P.titolo), pid);
  const nuova = await page.evaluate(() => ({ tipo: S.P.dati.opzioni.tipo_dichiarazione, d: S.P.dati.opzioni.telematico.dichiarazione, id: S.P.pratica_id }));
  assert.equal(nuova.tipo, "sostitutiva");
  assert.equal(nuova.d.codice_sostitutiva, "2"); assert.equal(nuova.d.prima_numero, "654321");
  // la pratica di partenza non e' cambiata
  const partenza = await page.evaluate(async id => (await api("/api/pratiche/" + id)).dati.opzioni.tipo_dichiarazione || "originaria", pid);
  assert.equal(partenza, "originaria");

  // pulizia: entrambe archiviate, per non pesare sulle altre prove
  await page.evaluate(async ids => { for (const id of ids) await post("/api/pratiche/" + id + "/archivia", { archiviata: true }); }, [pid, nuova.id]);
  await page.click("#bHome");
  await page.waitForFunction(() => !S.P && document.querySelector("#homeFiltri .chip"));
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
