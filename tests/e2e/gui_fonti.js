"use strict";
// Fonte del dato (12/12/2026), dati SINTETICI: riga «Fonti» in fondo alla scheda (nessun segno sui campi), finestra con il documento alla pagina e l'estratto
// evidenziato, «Collega e conferma», «da riconfermare» dopo una modifica del valore, voci nei Controlli con «Vai al dato»,
// conferma di gruppo per quadro, documenti di lavoro nella pagina dei documenti, stampa «Dati e fonti».
// La proposta fatta da Claude (stato «proposta») non passa dall'interfaccia: e' provata in tests/test_mcp_fonti.py.
// Uso: node gui_fonti.js [url]  (server sintetico: tests/e2e/server.py, porta 8813)
const assert = require("node:assert/strict");
const C = require("./conferme");
const ESTRATTO = "Saldo alla data del decesso euro 18.450,00";

function pdfSintetico(righe) {
  // PDF minimo con testo vero (una pagina per riga), costruito a mano con la tabella degli oggetti corretta
  const ogg = []; const kids = righe.map((_, i) => (4 + i * 2) + " 0 R").join(" ");
  ogg.push("<< /Type /Catalog /Pages 2 0 R >>");
  ogg.push("<< /Type /Pages /Kids [" + kids + "] /Count " + righe.length + " >>");
  ogg.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
  righe.forEach((t, i) => {
    const flusso = "BT /F1 12 Tf 72 760 Td (" + t.replace(/[()\\]/g, "\\$&") + ") Tj ET";
    ogg.push("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents " + (5 + i * 2) + " 0 R >>");
    ogg.push("<< /Length " + flusso.length + " >>\nstream\n" + flusso + "\nendstream");
  });
  let out = "%PDF-1.4\n"; const pos = [];
  ogg.forEach((o, i) => { pos.push(out.length); out += (i + 1) + " 0 obj\n" + o + "\nendobj\n"; });
  const xref = out.length;
  out += "xref\n0 " + (ogg.length + 1) + "\n0000000000 65535 f \n" + pos.map(p => String(p).padStart(10, "0") + " 00000 n \n").join("");
  out += "trailer\n<< /Size " + (ogg.length + 1) + " /Root 1 0 R >>\nstartxref\n" + xref + "\n%%EOF\n";
  return out;
}

async function run(page, url = "http://127.0.0.1:8813/?t=t0k") {
  const errori = []; page.on("pageerror", e => errori.push(String(e)));
  await C.sempre(page, "accept");
  await page.setViewportSize({ width: 1700, height: 1000 });
  await page.goto(url);
  await page.waitForFunction(() => typeof S !== "undefined" && S.schema && S.pratiche.length);

  // una pratica di prova con un bene che ha un valore
  const scelta = await page.evaluate(async () => {
    for (const p of S.pratiche) {
      const id = p.pratica_id || p.id; const d = (await api("/api/pratiche/" + id)).dati;
      const b = (d.beni || []).find(x => typeof x.valore === "string" && x.valore);
      if (b) return { pid: id, bene: b.id };
    }
    return null;
  });
  assert.ok(scelta, "una pratica di prova con un bene con valore");
  const percorso = "beni[" + scelta.bene + "].valore";
  await page.evaluate(id => apri(id, "AN"), scelta.pid);
  await page.waitForFunction(() => S.Q && S.Q.fonti && S.F && S.F.campi);
  const xmlPrima = await page.evaluate(async id => (await api("/api/pratiche/" + id)).impronta_dichiarativa, scelta.pid);
  const quadro = await page.evaluate(p => { const r = (S.Q.fonti.senza_fonte || []).find(x => x.campi.some(c => c.percorso === p)); return r && r.quadro; }, percorso);
  assert.ok(quadro, "il valore del bene e' fra i dati senza fonte");

  // scheda della riga: nessun segno sui campi, una sola riga «Fonti» in fondo (chiusa); aperta, elenca i dati con lo stato
  await page.evaluate(v => vaiA(v), { quadro, percorso });
  const voce = page.locator('#fontiRiga li[data-fonte="' + percorso + '"]');
  await voce.waitFor({ state: "attached" });
  assert.equal(await page.locator(".segno-fonte, .con-fonte").count(), 0, "nessun segno accanto ai campi");
  assert.equal(await page.evaluate(() => $("#fontiRiga").open), false, "la riga «Fonti» parte chiusa");
  assert.match(await page.textContent("#fontiRiga > summary"), /^Fonti · 0 su \d+ dati? con fonte$/);
  assert.equal(await voce.getAttribute("data-stato"), "senza_fonte");
  await page.click("#fontiRiga > summary");
  assert.match(await voce.textContent(), /Senza fonte/);
  const segno = voce.locator("button");

  // finestra della fonte: carico un documento di lavoro, vedo la pagina, collego e confermo
  await segno.click(); await page.waitForSelector("#dFonte[open] #fonteFile");
  assert.match(await page.textContent("#dFonte .fonte-lato"), /non ha ancora una fonte/);
  await page.setInputFiles("#fonteFile", { name: "lettera_banca.pdf", mimeType: "application/pdf", buffer: Buffer.from(pdfSintetico(["Banca sintetica di prova", ESTRATTO]), "latin1") });
  await page.waitForFunction(() => $("#fonteDoc") && $("#fonteDoc").value && /lettera_banca/.test($("#fonteDoc").selectedOptions[0].textContent));
  await page.fill("#fonteEstr", ESTRATTO); await page.fill("#fontePag", "2"); await page.dispatchEvent("#fontePag", "change");
  await page.waitForSelector("#dFonte mark.fonte-estratto");
  assert.equal((await page.textContent("#dFonte mark.fonte-estratto")).replace(/\s+/g, " ").trim(), ESTRATTO, "estratto evidenziato nel testo della pagina");
  assert.match(await page.getAttribute("#dFonte .fonte-pdf", "src"), /\/file#page=2$/);
  await page.click("#fonteCollega");
  await page.waitForSelector('#dFonte .fonte-scheda[data-stato="confermata"]');
  assert.match(await page.textContent("#dFonte .fonte-scheda"), /lettera_banca\.pdf.*pag\. 2/);
  await page.click("#dFonte .anteprima-barra .pil"); await page.waitForSelector("#dFonte", { state: "detached" });
  await page.waitForFunction(p => { const s = document.querySelector('#fontiRiga li[data-fonte="' + p + '"]'); return s && s.dataset.stato === "confermata"; }, percorso);
  assert.match(await page.textContent("#fontiRiga > summary"), /^Fonti · 1 su \d+ dati? con fonte$/);

  // il valore cambia dopo la conferma: il segno diventa «da riconfermare» e i Controlli lo elencano con «Vai al dato»
  const campo = page.locator('[data-path="' + percorso + '"]');
  await campo.fill("77777"); await campo.dispatchEvent("change");
  const salvato = page.waitForResponse(r => r.url().includes("/aggiorna") && r.request().method() === "POST");
  await page.keyboard.press("Control+s"); await salvato;
  await page.waitForFunction(p => S.F && S.F.campi[p] && S.F.campi[p].stato === "da_riconfermare", percorso);
  await page.evaluate(v => vaiA(v), { quadro, percorso });
  assert.equal(await page.locator('#fontiRiga li[data-fonte="' + percorso + '"]').getAttribute("data-stato"), "da_riconfermare");
  assert.match(await page.textContent("#fontiRiga > summary"), /1 da confermare/);
  assert.equal(await page.evaluate(() => $("#fontiRiga").open), true, "con una fonte da confermare la riga «Fonti» si apre da sola");
  await page.click("#bControlla"); await page.waitForSelector("#fontiControlli[open]");
  const ctl = await page.textContent("#fontiControlli");
  assert.match(ctl, /Fonti da confermare \(1\)/); assert.match(ctl, /Dati senza fonte \(\d+\)/); assert.match(ctl, /valore cambiato dopo la conferma/);
  assert.ok(await page.locator("#fontiControlli .lk", { hasText: "Vai al dato" }).count() >= 2, "ogni voce ha «Vai al dato»");
  assert.match(await page.textContent("#fontiControlli"), /non fa parte della dichiarazione/);

  // conferma di gruppo per quadro
  await page.click('#fontiControlli [data-conferma-quadro="' + quadro + '"]');
  await page.waitForFunction(p => S.F && S.F.campi[p] && S.F.campi[p].stato === "confermata", percorso);
  await page.waitForFunction(() => S.Q.fonti.da_confermare.length === 0);

  // «Vai al dato» da una voce senza fonte porta al campo
  await page.click("#bControlla"); await page.waitForSelector("#fontiControlli");
  await page.evaluate(() => { S.fontiAperte = true; render(); });
  await page.locator("#fontiControlli h4", { hasText: "Dati senza fonte" }).waitFor();
  // ogni dato senza fonte e' un collegamento che apre la finestra della fonte (serve per i dati generali, che non hanno scheda di riga)
  await page.locator("#fontiControlli [data-collega]").first().click();
  await page.waitForSelector("#dFonte[open] #fonteCollega"); await page.click("#dFonte .anteprima-barra .pil");
  await page.waitForSelector("#dFonte", { state: "detached" });
  await page.locator("#fontiControlli h4:has-text('Dati senza fonte') + ul > li > .lk", { hasText: "Vai al dato" }).first().click();
  await page.waitForTimeout(400);

  // «Togli»: la fonte esce dal conto e il dato torna senza fonte
  await page.evaluate(v => vaiA(v), { quadro, percorso });
  await page.evaluate(() => { $("#fontiRiga").open = true; });
  await page.locator('#fontiRiga li[data-fonte="' + percorso + '"] button').click(); await page.waitForSelector("#dFonte[open] .fonte-scheda");
  await page.locator("#dFonte .fonte-scheda button", { hasText: "Togli" }).click();
  await page.waitForFunction(p => S.F && S.F.campi[p] && S.F.campi[p].stato === "senza_fonte", percorso);
  await page.waitForSelector("#dFonte .fonte-passate");
  await page.click("#dFonte .anteprima-barra .pil");

  // documenti di lavoro nella pagina dei documenti; non compaiono fra i file «non usati» del quadro EG
  await page.evaluate(() => { S.sel = "EG"; S.riga = null; render(); });
  await page.waitForSelector("#documentiLavoro li");
  assert.match(await page.textContent("#documentiLavoro"), /lettera_banca\.pdf.*2 pagine, testo leggibile/);
  assert.match(await page.textContent("#documentiLavoro"), /non entrano nel file/);
  const altrove = await page.evaluate(() => [...document.querySelectorAll("#vista section.grp:not(#documentiLavoro):not(#riscontriDocumenti)")].some(s => /lettera_banca/.test(s.textContent)));
  assert.equal(altrove, false, "il documento di lavoro non e' fra i file del quadro EG");

  // prospetto in PDF e dichiarazione invariata (a parte il valore cambiato di proposito)
  const pdf = await page.evaluate(async id => { const r = await fetch("/api/pratiche/" + id + "/fonti/prospetto.pdf"); return { ok: r.ok, tipo: r.headers.get("content-type"), n: (await r.arrayBuffer()).byteLength }; }, scelta.pid);
  assert.ok(pdf.ok && pdf.tipo === "application/pdf" && pdf.n > 1000, JSON.stringify(pdf));
  assert.notEqual(await page.evaluate(async id => (await api("/api/pratiche/" + id)).impronta_dichiarativa, scelta.pid), xmlPrima, "solo la modifica del valore cambia l'impronta");

  // Impostazioni: le due preferenze nuove, il blocco spento di partenza
  await page.click("#bImpost"); await page.waitForSelector("#imp[open] #pref_fonti_bloccano");
  assert.equal(await page.isChecked("#pref_fonti_bloccano"), false);
  assert.equal(await page.isChecked("#pref_mcp_testo_documenti"), true);
  assert.match(await page.textContent("#impCorpo"), /Tesseract/);
  await page.click("#iChiudi");

  assert.deepEqual(errori, []);
  return { esito: "passato", ambito: "GUI locale, dati sintetici", pratica: scelta.pid };
}
module.exports = { run, pdfSintetico };
if (require.main === module) (async () => {
  const { chromium } = require("playwright");
  const browser = await chromium.launch({ headless: true });
  try { console.log(JSON.stringify(await run(await browser.newPage(), process.argv[2]))); }
  finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
