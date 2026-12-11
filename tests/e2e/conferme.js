"use strict";
// 11/12/2026: il programma chiede conferma con una finestra propria (#dConferma, app.js conferma()) invece di confirm().
// Queste funzioni rispondono come facevano page.once("dialog") / page.on("dialog") con i riquadri del browser; il gestore
// riceve un oggetto con la stessa forma (message(), type(), accept(), dismiss()).
//   const c = await C.una(page, d => { testo = d.message(); d.dismiss(); });  ...azione...  await c.fatta;
//   await C.sempre(page, "accept");                    // risposta fissa data nella pagina, senza attese
//   await C.sempre(page, d => { ...; d.accept(); });   // risposta decisa dalla prova (arriva dopo l'azione)
const STATO = new WeakMap();

function osserva() {
  if (window.__e2eConferme) return; window.__e2eConferme = true;
  const visti = new WeakSet();
  const guarda = () => {
    const d = document.getElementById("dConferma");
    if (!d || !d.open || visti.has(d)) return;
    visti.add(d);
    const testo = (d.querySelector("#dConfermaTesto") || {}).textContent || "";
    // risposta fissa (C.sempre con "accept"/"dismiss") e nessuna risposta in coda: subito, nella pagina, come confirm()
    if (window.__e2eRispostaFissa && !(window.__e2eInCoda > 0)) {
      d.querySelector(window.__e2eRispostaFissa === "accept" ? "[data-risposta=si]" : "[data-risposta=no]").click();
      return;
    }
    if (window.__e2eInCoda > 0) window.__e2eInCoda--;
    window.__e2eRispostaConferma(testo).then(r => {
      if (r === null || !d.open) return;
      const b = d.querySelector(r ? "[data-risposta=si]" : "[data-risposta=no]"); if (b) b.click();
    });
  };
  new MutationObserver(guarda).observe(document, { childList: true, subtree: true, attributes: true, attributeFilter: ["open"] });
}

async function prepara(page) {
  let s = STATO.get(page); if (s) return s;
  s = { sempre: null, coda: [] }; STATO.set(page, s);
  await page.exposeFunction("__e2eRispostaConferma", async testo => {
    const voce = s.coda.shift(), gestore = voce ? voce.gestore : s.sempre;
    if (!gestore) return null;   // nessuna risposta prevista: la finestra resta aperta e la prova se ne accorge
    let r = null;
    const finto = { message: () => testo, type: () => "confirm", defaultValue: () => "",
      accept: () => { r = true; return Promise.resolve(); }, dismiss: () => { r = false; return Promise.resolve(); } };
    await gestore(finto);
    if (voce) voce.risolvi(testo);
    return r;
  });
  await page.addInitScript(osserva);
  await page.evaluate(osserva).catch(() => {});   // pagina gia' caricata
  return s;
}

/* Risponde alla prossima conferma; ``fatta`` si risolve con il testo quando la finestra si e' chiusa. */
async function una(page, gestore) {
  const s = await prepara(page);
  let risolvi; const risposta = new Promise(r => { risolvi = r; });
  s.coda.push({ gestore, risolvi });
  await page.evaluate(() => { window.__e2eInCoda = (window.__e2eInCoda || 0) + 1; });
  const fatta = risposta.then(async testo => { await page.waitForFunction(() => !document.getElementById("dConferma")); return testo; });
  return { fatta };
}

/* Risponde a tutte le conferme (dopo quelle in coda con ``una``): "accept"/"dismiss" subito nella pagina, oppure con un
   gestore come page.on("dialog"). */
async function sempre(page, gestore) {
  const s = await prepara(page);
  if (gestore === "accept" || gestore === "dismiss") {
    s.sempre = null;
    await page.addInitScript(r => { window.__e2eRispostaFissa = r; }, gestore);
    await page.evaluate(r => { window.__e2eRispostaFissa = r; }, gestore).catch(() => {});
    return;
  }
  s.sempre = gestore;
}

module.exports = { una, sempre };
