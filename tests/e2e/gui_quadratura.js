"use strict";
// Quadratura (12/12/2026), dati SINTETICI: riscontro aggiunto dai Documenti di lavoro e collegato a un rigo; sezione «Quadratura»
// in File e invio prima di «Genera il file telematico», chiusa, con esito e conteggi; aperta elenca differenze, punti aperti e
// non verificato, ogni voce con «Vai al dato» e «Apri il documento»; riga chiusa «Riscontri» in fondo alla scheda della riga
// (nessun segno sui campi); conferma di un riscontro proposto da Claude; soglia nelle Impostazioni; prospetto in PDF.
// La proposta di Claude la registra tests/e2e/proponi_riscontro.py con lo stesso Servizio (canale mcp): qui si prova il rifiuto.
// Uso: node gui_quadratura.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const C = require("./conferme");
const { pdfSintetico } = require("./gui_fonti");
const ESTRATTO = "Saldo alla data del decesso euro 18.450,37";

async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  await C.sempre(page, "accept");
  await page.setViewportSize({ width: 1700, height: 1000 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema && S.pratiche.length);

  // una pratica di prova con un bene del quadro ER (conto, altro bene) con un valore
  const scelta = await page.evaluate(async () => {
    for (const p of S.pratiche) {
      const id = p.pratica_id || p.id; const d = (await api("/api/pratiche/" + id)).dati;
      const b = (d.beni || []).find(x => typeof x.valore === "string" && x.valore && ["disponibilita_finanziaria", "altro"].includes(x.tipo));
      if (b) return { pid: id, bene: b.id, valore: b.valore };
    }
    return null;
  });
  assert.ok(scelta, "una pratica di prova con un bene del quadro ER con valore");
  const rigo = "beni[" + scelta.bene + "]";
  await page.evaluate(id => apri(id, "AN"), scelta.pid);
  await page.waitForFunction(() => S.Q && S.Q.quadratura && S.R);
  const improntaPrima = await page.evaluate(async id => (await api("/api/pratiche/" + id)).impronta_dichiarativa, scelta.pid);

  // File e invio: la sezione «Quadratura» sta prima di «Genera il file telematico», chiusa, e dice che non c'e' nulla da confrontare
  await page.evaluate(() => vaiFile());
  await page.waitForSelector("#quadraturaFile[data-esito]");
  const ordine = await page.evaluate(() => { const t = [...document.querySelectorAll("#fileContenuto > section")].map(s => s.id || s.querySelector("h2").textContent);
    return { q: t.indexOf("quadraturaFile"), genera: t.findIndex(x => /Genera il file telematico/.test(x)), controlli: t.indexOf("controlliFile") }; });
  assert.ok(ordine.controlli < ordine.q && ordine.q < ordine.genera, "Quadratura fra i Controlli e «Genera il file telematico»: " + JSON.stringify(ordine));
  assert.equal(await page.getAttribute("#quadraturaFile", "data-esito"), "nessun_confronto");
  assert.equal(await page.evaluate(() => $("#quadraturaDettagli").open), false, "la quadratura parte chiusa");
  assert.match(await page.textContent("#quadraturaDettagli > summary"), /^Quadratura · Nessun confronto con i documenti · \d+ non verificat[oi]$/);

  // Documenti di lavoro: carico un documento e aggiungo un riscontro (saldo del rapporto) collegato al rigo
  await page.evaluate(() => { S.sel = "EG"; S.riga = null; render(); });
  await page.waitForSelector("#fileLavoro");
  await page.setInputFiles("#fileLavoro", { name: "sussistenza_banca.pdf", mimeType: "application/pdf", buffer: Buffer.from(pdfSintetico(["Banca sintetica di prova", ESTRATTO]), "latin1") });
  await page.locator("#documentiLavoro button", { hasText: "Aggiungi documento di lavoro" }).click();
  await page.waitForFunction(() => /sussistenza_banca/.test(($("#documentiLavoro") || {}).textContent || ""));
  await page.waitForSelector("#riscontriDocumenti #riscontroNuovo");
  assert.match(await page.textContent("#riscontriDocumenti"), /non fanno parte della dichiarazione/);
  await page.click("#riscontroNuovo > summary");
  await page.selectOption("#riscTipo", "saldo_rapporto");
  await page.selectOption("#riscDoc", { label: "sussistenza_banca.pdf" });
  await page.fill("#riscPag", "2"); await page.fill("#riscEstr", ESTRATTO);
  await page.fill('#riscCampi [data-campo="saldo"]', "18450.37"); await page.fill('#riscCampi [data-campo="quota"]', "1/1");
  await page.selectOption("#riscRighe", [rigo]);
  await page.click("#riscAggiungi");
  await page.waitForSelector('#riscontriDocumenti li[data-stato="confermato"]');
  assert.match(await page.textContent('#riscontriDocumenti li[data-stato="confermato"]'), /Saldo di un rapporto.*sussistenza_banca\.pdf.*pag\. 2.*18450\.37/);
  // un importo scritto con la virgola e' rifiutato con un messaggio, senza registrare nulla
  await page.evaluate(() => { $("#riscontroNuovo").open = true; });
  await page.selectOption("#riscTipo", "saldo_rapporto"); await page.selectOption("#riscDoc", { label: "sussistenza_banca.pdf" });
  await page.fill('#riscCampi [data-campo="saldo"]', "18450,37"); await page.fill('#riscCampi [data-campo="quota"]', "1/1");
  await page.click("#riscAggiungi"); await page.waitForFunction(() => /punto/.test(($("#msg") || document.body).textContent));
  assert.equal(await page.locator("#riscontriDocumenti li[data-riscontro]").count(), 1);

  // un riscontro proposto da Claude (canale mcp, inserito qui dal servizio di prova) compare «da confermare» con Conferma e Rifiuta
  const aid = await page.evaluate(async pid => (await api("/api/pratiche/" + pid + "/documenti-lavoro")).find(x => /sussistenza_banca/.test(x.nome)).id, scelta.pid);
  const proposto = execFileSync(process.env.SUCCESSIONI_PYTHON || "python", [path.join(__dirname, "proponi_riscontro.py"), scelta.pid, aid], { encoding: "utf-8" }).trim();
  assert.match(proposto, /^ri_/);
  await page.evaluate(() => aggiornaFonti());
  const voceProp = page.locator('#riscontriDocumenti li[data-riscontro="' + proposto + '"]');
  await voceProp.waitFor(); assert.equal(await voceProp.getAttribute("data-stato"), "proposto");
  assert.match(await voceProp.textContent(), /proposto da assistente/);

  // File e invio: ora la quadratura ha un confronto; con il valore dichiarato diverso dal documento c'e' una differenza
  await page.evaluate(() => vaiFile());
  await page.waitForSelector("#quadraturaFile[data-esito]");
  const q1 = await page.evaluate(id => api("/api/pratiche/" + id + "/quadratura"), scelta.pid);
  const atteso = Math.floor(18450.37 + 0.5);
  const esitoAtteso = Number(scelta.valore) === atteso ? "quadra_con_punti_aperti" : Math.abs(Number(scelta.valore) - 18450.37) < 1 ? "quadra_con_punti_aperti" : "non_quadra";
  assert.equal(q1.esito, esitoAtteso); assert.equal(await page.getAttribute("#quadraturaFile", "data-esito"), esitoAtteso);
  assert.match(await page.textContent("#quadraturaDettagli > summary"), /^Quadratura · .+ · \d+ confront[oi]/);
  await page.click("#quadraturaDettagli > summary");
  const aperto = page.locator('#quadraturaDettagli li[data-codice="RISCONTRO_DA_CONFERMARE"]');
  await aperto.waitFor(); assert.match(await page.textContent("#quadraturaDettagli"), /Punti aperti/);
  assert.match(await page.textContent("#quadraturaDettagli"), /Non verificato/);
  assert.match(await page.textContent("#quadraturaFile"), /non corregge nulla/);

  // «Apri il documento»: la finestra mostra il documento alla pagina con l'estratto evidenziato
  const voceSaldo = page.locator('#quadraturaDettagli li[data-regola="Q1"]').first();
  await voceSaldo.waitFor();
  assert.match(await voceSaldo.textContent(), /18450\.37/);
  await voceSaldo.locator("button", { hasText: "Apri il documento" }).click();
  await page.waitForSelector("#dRiscontro[open] mark.fonte-estratto");
  assert.equal((await page.textContent("#dRiscontro mark.fonte-estratto")).replace(/\s+/g, " ").trim(), ESTRATTO);
  assert.match(await page.getAttribute("#dRiscontro .fonte-pdf", "src"), /\/file#page=2$/);
  await page.click("#dRiscontro .anteprima-barra .pil"); await page.waitForSelector("#dRiscontro", { state: "detached" });

  // «Vai al dato»: porta alla scheda del rigo; in fondo la riga chiusa «Riscontri», nessun segno sui campi
  await page.locator('#quadraturaDettagli li[data-regola="Q1"]').first().locator("button", { hasText: "Vai al dato" }).click();
  await page.waitForSelector("#riscontriRiga");
  assert.equal(await page.evaluate(() => S.riga), "e:beni:" + scelta.bene);
  assert.equal(await page.evaluate(() => $("#riscontriRiga").open), false, "la riga «Riscontri» parte chiusa");
  assert.match(await page.textContent("#riscontriRiga > summary"), /^Riscontri · 1 confermato$/);
  assert.equal(await page.locator(".segno-fonte, .con-fonte, .segno-riscontro").count(), 0, "nessun segno accanto ai campi");
  await page.click("#riscontriRiga > summary");
  assert.match(await page.textContent("#riscontriRiga"), /sussistenza_banca\.pdf.*pag\. 2/);

  // porto il valore del rigo a quello del documento arrotondato: il confronto quadra; la proposta resta un punto aperto
  const campo = page.locator('[data-path="' + rigo + '.valore"]');
  await campo.fill(String(atteso)); await campo.dispatchEvent("change");
  const salvato = page.waitForResponse(r => r.url().includes("/aggiorna") && r.request().method() === "POST");
  await page.keyboard.press("Control+s"); await salvato;
  await page.waitForFunction(() => /Salvato/.test($("#msg").textContent) && !nMod() && !S.writeBusy);
  const q2 = await page.evaluate(id => api("/api/pratiche/" + id + "/quadratura"), scelta.pid);
  assert.equal(q2.confronti.find(v => v.regola === "Q1").esito, "quadra");
  assert.equal(q2.esito, "quadra_con_punti_aperti");

  // Controlli: una riga «Quadratura» che porta alla sezione di File e invio
  await page.click("#bControlla"); await page.waitForSelector("#quadraturaControlli");
  assert.match(await page.textContent("#quadraturaControlli"), /1 riscontro confermato, 1 da confermare/);
  await page.click("#quadraturaControlli button"); await page.waitForSelector("#quadraturaFile[data-esito]");

  // rifiuto la proposta dai Documenti di lavoro: la quadratura quadra
  await page.evaluate(() => { S.sel = "EG"; S.riga = null; render(); });
  await voceProp.waitFor();
  await voceProp.locator("button", { hasText: "Rifiuta" }).click();
  await page.waitForFunction(id => !document.querySelector('#riscontriDocumenti > ul li[data-riscontro="' + id + '"]'), proposto);
  await page.evaluate(() => vaiFile());
  await page.waitForSelector('#quadraturaFile[data-esito="quadra"]');
  assert.match(await page.textContent("#quadraturaDettagli > summary"), /^Quadratura · Quadra · \d+ confront[oi]/);

  // soglia nelle Impostazioni e prospetto in PDF
  await page.click("#bImpost"); await page.waitForSelector("#imp[open] #pref_quadratura_soglia_centesimi");
  assert.equal(await page.inputValue("#pref_quadratura_soglia_centesimi"), "100");
  await page.click("#iChiudi");
  const pdf = await page.evaluate(async id => { const r = await fetch("/api/pratiche/" + id + "/quadratura/prospetto.pdf"); return { ok: r.ok, tipo: r.headers.get("content-type"), n: (await r.arrayBuffer()).byteLength }; }, scelta.pid);
  assert.ok(pdf.ok && pdf.tipo === "application/pdf" && pdf.n > 1000, JSON.stringify(pdf));
  assert.ok(await page.locator("#quadraturaFile button", { hasText: "Prospetto di quadratura" }).count());

  // la dichiarazione e' cambiata solo per la modifica del valore fatta di proposito
  const improntaDopo = await page.evaluate(async id => (await api("/api/pratiche/" + id)).impronta_dichiarativa, scelta.pid);
  assert.equal(improntaDopo === improntaPrima, String(atteso) === scelta.valore, "riscontri e quadratura non toccano l'impronta");

  assert.deepEqual(errori, []);
  return { esito: "passato", ambito: "GUI locale, dati sintetici", pratica: scelta.pid };
}
module.exports = { run };
if (require.main === module) (async () => {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ headless: true });
  try { console.log(JSON.stringify(await run(await browser.newPage(), process.argv[2]))); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
