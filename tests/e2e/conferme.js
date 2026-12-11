"use strict";
// 11/12/2026: il programma chiede conferma con una finestra propria (#dConferma, app.js conferma()) invece di confirm().
// Queste funzioni rispondono come facevano page.once("dialog") / page.on("dialog") con i riquadri del browser; il gestore
// riceve un oggetto con la stessa forma (message(), type(), accept(), dismiss()).
//   const c = await C.una(page, d => { testo = d.message(); d.dismiss(); });  ...azione...  await c.fatta;
//   await C.sempre(page, d => d.accept());
const STATO = new WeakMap();

function osserva() {
  if (window.__e2eConferme) return; window.__e2eConferme = true;
  const visti = new WeakSet();
  const guarda = () => {
    const d = document.getElementById("dConferma");
    if (!d || !d.open || visti.has(d)) return;
    visti.add(d);
    const testo = (d.querySelector("#dConfermaTesto") || {}).textContent || "";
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
  const fatta = risposta.then(async testo => { await page.waitForFunction(() => !document.getElementById("dConferma")); return testo; });
  return { fatta };
}

/* Risponde a tutte le conferme (dopo quelle in coda con ``una``). */
async function sempre(page, gestore) {
  const s = await prepara(page); s.sempre = gestore;
}

module.exports = { una, sempre };
