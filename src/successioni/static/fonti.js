"use strict";
/* Fonte del dato: segno accanto a ogni campo, finestra con il documento alla pagina e l'estratto evidenziato, Conferma e
   Rifiuta, voci nei Controlli, documenti di lavoro. Il registro delle fonti e' fuori dalla dichiarazione (server: fonti.py):
   nulla di quanto si fa qui cambia i dati della pratica ne' il file. Claude puo' solo proporre: si conferma qui. */
const SEGNI_FONTE = {
  confermata: ["✓", "Fonte confermata"], proposta: ["?", "Fonte proposta, da confermare"],
  da_riconfermare: ["!", "Fonte da riconfermare: il valore è cambiato dopo la conferma"], senza_fonte: ["○", "Senza fonte"] };
const NOMI_STATO_FONTE = { confermata: "confermata", proposta: "proposta, da confermare", da_riconfermare: "da riconfermare",
  rifiutata: "rifiutata", superata: "superata", riga_eliminata: "il dato non c'è più" };

async function caricaFonti(id) {
  id = id || (S.P && S.P.pratica_id);
  try { S.F = id ? await api("/api/pratiche/" + id + "/fonti") : null; } catch (_) { S.F = null; }
  await caricaRiscontri(id);                                  // registro dei riscontri (quadratura.js): si aggiorna insieme alle fonti
}
async function aggiornaFonti() {
  const pid = S.P.pratica_id;
  await caricaFonti(pid);
  try { S.Q = await api("/api/pratiche/" + pid + "/quadri"); } catch (_) { /* resta lo stato di prima */ }
  render();
}
/* Scheda della riga: una sola riga «Fonti» in fondo, chiusa. Aperta, elenca i dati salvati della riga con lo stato della fonte e
   «Apri». Sui campi non c'e' nessun segno (scelta del professionista, 12/12/2026: la scheda resta com'era). */
function boxFontiRiga(q, r) {
  const campi = S.F && S.F.campi; if (!campi || !r.e) return null;
  const base = q.coll + "[" + r.e.id + "]", voci = Object.keys(campi).filter(p => p.startsWith(base + "."));
  if (!voci.length) return null;
  const conta = st => voci.filter(p => campi[p].stato === st).length;
  const conf = conta("confermata"), daConf = conta("proposta") + conta("da_riconfermare");
  const d = h("details", { class: "gruppo-opzionale fonti-riga", id: "fontiRiga", "data-aperta": base },
    h("summary", {}, "Fonti · " + conf + " su " + voci.length + (voci.length === 1 ? " dato" : " dati") + " con fonte" + (daConf ? " · " + daConf + " da confermare" : "")));
  if (daConf || S.fontiRigaAperta === base) d.open = true;
  d.addEventListener("toggle", () => { S.fontiRigaAperta = d.open ? base : null; });
  d.append(h("p", { class: "mut" }, "Documento e pagina da cui viene ogni dato. Registro dello studio: non entra nella dichiarazione."),
    h("ul", { class: "fonti-riga-elenco" }, voci.map(p => { const c = campi[p];
      return h("li", { "data-fonte": p, "data-stato": c.stato }, h("span", { class: "nome" }, lbl(q.coll, p.slice(base.length + 1))),
        h("span", { class: "stato" + (c.stato === "confermata" ? " ok" : c.stato === "senza_fonte" ? " mut" : " am") }, (SEGNI_FONTE[c.stato] || SEGNI_FONTE.senza_fonte)[1].split(":")[0] + (c.di_riga ? " (della riga)" : "")),
        h("button", { type: "button", class: "lk", onclick: () => apriFonte(p) }, c.stato === "senza_fonte" ? "Collega" : "Apri")); })),
    h("button", { type: "button", class: "gh", onclick: () => apriFonte(base) }, "Fonte per tutta la riga"));
  return d;
}
function datoDaPercorso(percorso) {
  const m = String(percorso).match(/^([a-z_]+)\[([^\]]+)\](?:\.([a-z0-9_]+))?$/);
  if (!m || !S.P) return { titolo: percorso, valore: "" };
  const riga = (S.P.dati[m[1]] || []).find(e => e.id === m[2]);
  let nome = ""; try { nome = riga ? etichetta(m[1], riga) : ""; } catch (_) { nome = ""; }
  if (!m[3]) return { titolo: (nome || "Riga") + " (riga intera)", valore: "" };
  const v = riga ? riga[m[3]] : undefined;
  const testo = v === undefined || v === null ? "" : typeof v === "object" ? (v.num && v.den ? v.num + "/" + v.den : v.stato ? "[" + v.stato + "]" : JSON.stringify(v)) : String(v);
  return { titolo: lbl(m[1], m[3]) + (nome ? " — " + nome : ""), valore: testo, riga: m[1] + "[" + m[2] + "]" };
}
/* Testo della pagina con l'estratto evidenziato (ricerca che non guarda spazi e maiuscole). */
function testoEvidenziato(testo, estratto) {
  const box = h("div", { class: "fonte-testo-pagina" });
  const pulito = s => s.replace(/\s+/g, "").toLowerCase();
  const ago = pulito(estratto || "");
  if (!ago) { box.textContent = testo; return { box, trovato: null }; }
  const mappa = []; let compatto = "";
  for (let i = 0; i < testo.length; i++) if (!/\s/.test(testo[i])) { mappa.push(i); compatto += testo[i].toLowerCase(); }
  const dove = compatto.indexOf(ago);
  if (dove < 0) { box.textContent = testo; return { box, trovato: false }; }
  const da = mappa[dove], a = mappa[dove + ago.length - 1] + 1;
  const segno = h("mark", { class: "fonte-estratto" }, testo.slice(da, a));
  box.append(testo.slice(0, da), segno, testo.slice(a));
  setTimeout(() => segno.scrollIntoView({ block: "center" }), 50);
  return { box, trovato: true };
}
/* Mostra un documento della pratica alla pagina indicata (PDF o immagine) e, sotto, il testo della pagina con l'estratto
   evidenziato. La usano la finestra della fonte e quella del riscontro (quadratura.js). */
async function mostraPaginaDocumento(visore, testoBox, pid, aid, pagina, estratto) {
  let info;
  try { info = await api("/api/allegati/" + aid + "/testo"); } catch (e) { visore.replaceChildren(h("p", { class: "err e" }, e.message)); return; }
  pagina = Math.max(1, Math.min(pagina || 1, info.pagine || 1));
  visore.replaceChildren(info.tipo === "pdf"
    ? h("iframe", { class: "fonte-pdf", title: info.nome + ", pagina " + pagina, src: "/api/allegati/" + aid + "/file#page=" + pagina })
    : info.tipo === "immagine" ? h("img", { class: "fonte-img", alt: info.nome + ", pagina " + pagina, src: "/api/allegati/" + aid + "/pagina/" + pagina + ".png" })
      : h("p", { class: "mut" }, "Il file «" + info.nome + "» non è un PDF né un'immagine: è conservato nella pratica ma non si può mostrare qui."));
  testoBox.replaceChildren(h("h3", {}, info.nome + " — pagina " + pagina + " di " + (info.pagine || "?")));
  if (!info.pagine) return;
  let t;
  try { t = await api("/api/allegati/" + aid + "/testo?pagina=" + pagina); } catch (e) { testoBox.append(h("p", { class: "mut" }, e.message)); return; }
  if (t.metodo === "nessuno") {
    testoBox.append(h("p", { class: "nota stretta", "data-testo": "assente" }, "Testo non disponibile per questa pagina (scansione o foto). Il documento resta consultabile: indica pagina ed estratto leggendo dal documento."),
      info.ocr_disponibile ? h("button", { type: "button", class: "gh", onclick: async ev => {
        ev.target.disabled = true; ev.target.textContent = "Lettura in corso…";
        try { const r = await api("/api/allegati/" + aid + "/testo", { method: "POST" }); msg(r.lette ? "Testo letto per " + r.lette + (r.lette === 1 ? " pagina." : " pagine.") : "Nessun testo riconosciuto.", r.lette ? "o" : "e"); await caricaFonti(pid); await mostraPaginaDocumento(visore, testoBox, pid, aid, pagina, estratto); }
        catch (e) { msg(e.message, "e"); ev.target.disabled = false; ev.target.textContent = "Leggi il testo (OCR)"; } } }, "Leggi il testo (OCR)")
        : h("p", { class: "mut piccolo" }, "La lettura automatica delle scansioni (OCR) non è installata: vedi Impostazioni → Strumenti e percorsi, voce Tesseract."));
    return;
  }
  const ev = testoEvidenziato(t.testo, estratto);
  if (ev.trovato === false) testoBox.append(h("p", { class: "nota stretta", "data-estratto": "non-trovato" }, "L'estratto non è stato trovato nel testo di questa pagina: controlla sul documento prima di confermare."));
  testoBox.append(h("p", { class: "mut piccolo" }, "Testo della pagina" + (t.metodo === "ocr" ? " (letto con OCR: può contenere errori)" : "") + ":"), ev.box);
}
async function apriFonte(percorso) {
  if (!S.P) return;
  if (nMod()) return msg("Salva prima le modifiche in corso: la fonte si collega al dato salvato.", "e");
  const pid = S.P.pratica_id;
  const vecchio = document.getElementById("dFonte"); if (vecchio) vecchio.remove();
  const dato = datoDaPercorso(percorso);
  const visore = h("div", { class: "fonte-visore" }, h("p", { class: "mut" }, "Scegli una fonte o un documento per vederlo qui."));
  const testoBox = h("div", { class: "fonte-testo" });
  const lato = h("div", { class: "fonte-lato" });
  const d = h("dialog", { id: "dFonte", class: "anteprima fonte-dlg", "aria-label": "Fonte del dato: " + dato.titolo },
    h("div", { class: "anteprima-barra" }, h("h2", {}, "Fonte del dato: " + dato.titolo + (dato.valore ? " = " + dato.valore : "")), h("span", { class: "sp" }),
      h("button", { type: "button", class: "pil", onclick: () => d.close() }, "Chiudi")),
    h("div", { class: "fonte-corpo" }, h("div", { class: "fonte-doc" }, visore, testoBox), lato));
  d.addEventListener("close", () => d.remove());
  document.body.append(d); d.showModal();
  let documenti = [];
  const mostra = (aid, pagina, estratto) => mostraPaginaDocumento(visore, testoBox, pid, aid, pagina, estratto);
  const disegnaLato = async () => {
    await caricaFonti(pid);
    try { documenti = await api("/api/pratiche/" + pid + "/allegati"); } catch (_) { documenti = []; }
    const tutte = ((S.F && S.F.fonti) || []).filter(f => f.percorso === percorso || (dato.riga && f.percorso === dato.riga));
    const attive = tutte.filter(f => ["proposta", "confermata", "da_riconfermare"].includes(f.stato));
    const passate = tutte.filter(f => !attive.includes(f));
    const azione = (testo, url, corpo, classe) => h("button", { type: "button", class: classe || "gh", onclick: async ev => {
      ev.target.disabled = true;
      try { await post(url, corpo); await disegnaLato(); aggiornaFonti(); } catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, testo);
    const scheda = f => h("li", { class: "fonte-scheda", "data-stato": f.stato, "data-fonte-id": f.id },
      h("div", { class: "fonte-titolo" }, h("b", {}, f.documento), " — pag. " + f.pagina, h("span", { class: "pz " + (f.stato === "confermata" ? "ok" : "am") }, NOMI_STATO_FONTE[f.stato] || f.stato)),
      f.estratto ? h("blockquote", {}, f.estratto) : null,
      h("div", { class: "mut piccolo" }, (f.di_riga && f.percorso !== percorso ? "Fonte dell'intera riga. " : "") + "Indicata da " + f.autore + " il " + dataIt(String(f.creata).slice(0, 10)) +
        (f.confermata_da ? "; confermata da " + f.confermata_da + " il " + dataIt(String(f.confermata_il).slice(0, 10)) + " per il valore «" + (f.valore_alla_conferma || "") + "»" : "") +
        (f.stato === "da_riconfermare" ? ". Ora il valore è «" + (f.valore_attuale || "") + "»" : "") + "."),
      h("div", { class: "barra" }, h("button", { type: "button", class: "gh", onclick: () => mostra(f.allegato_id, f.pagina, f.estratto) }, "Mostra nel documento"),
        ["proposta", "da_riconfermare"].includes(f.stato) ? azione(f.stato === "proposta" ? "Conferma" : "Conferma per il valore attuale", "/api/pratiche/" + pid + "/fonti/conferma", { fonti: [f.id] }, "pil") : null,
        ["proposta", "confermata", "da_riconfermare"].includes(f.stato) ? azione(f.stato === "proposta" ? "Rifiuta" : "Togli", "/api/pratiche/" + pid + "/fonti/rifiuta", { fonti: [f.id] }) : null));
    // nuova fonte
    const sel = h("select", { id: "fonteDoc", "aria-label": "Documento" }, h("option", { value: "" }, "Documento…"),
      documenti.map(x => h("option", { value: x.id }, x.nome + (x.uso === "lavoro" ? " (di lavoro)" : " (quadro EG)"))));
    const pag = h("input", { id: "fontePag", type: "number", min: "1", value: "1", "aria-label": "Pagina" });
    const estr = h("textarea", { id: "fonteEstr", rows: 3, maxlength: 300, "aria-label": "Estratto", placeholder: "Parole del documento che contengono il dato (facoltativo, al massimo 300 caratteri)" });
    const vedi = () => { if (sel.value) mostra(sel.value, parseInt(pag.value, 10) || 1, estr.value); };
    sel.addEventListener("change", vedi); pag.addEventListener("change", vedi);
    const carica = h("input", { type: "file", id: "fonteFile", "aria-label": "Nuovo documento di lavoro", accept: ".pdf,.tif,.tiff,.jpg,.jpeg,.png" });
    carica.addEventListener("change", async () => {
      const f = carica.files[0]; if (!f) return;
      const fd = new FormData(); fd.append("file", f); fd.append("uso", "lavoro");
      try { const al = await api("/api/pratiche/" + pid + "/allegati", { method: "POST", body: fd }); await disegnaLato(); const s2 = $("#fonteDoc"); s2.value = al.allegato_id; mostra(al.allegato_id, 1, ""); msg("Documento di lavoro aggiunto: non entra nella dichiarazione.", "o"); }
      catch (e) { msg(e.message, "e"); }
    });
    lato.replaceChildren(
      h("h3", {}, attive.length ? "Fonti di questo dato" : "Questo dato non ha ancora una fonte"),
      attive.length ? h("ul", { class: "fonte-elenco" }, attive.map(scheda)) : h("p", { class: "mut" }, "Collega qui sotto il documento e la pagina da cui viene."),
      h("section", { class: "fonte-nuova" }, h("h3", {}, "Collega una fonte"),
        h("div", { class: "rg" }, h("label", { for: "fonteDoc" }, "Documento"), sel),
        h("div", { class: "rg" }, h("label", { for: "fontePag" }, "Pagina"), pag),
        h("div", { class: "rg" }, h("label", { for: "fonteEstr" }, "Estratto"), estr),
        h("div", { class: "barra" }, h("button", { type: "button", class: "pil", id: "fonteCollega", onclick: async ev => {
          if (!sel.value) return msg("Scegli il documento.", "e");
          ev.target.disabled = true;
          try { await post("/api/pratiche/" + pid + "/fonti", { fonti: [{ percorso, allegato_id: sel.value, pagina: parseInt(pag.value, 10) || 1, estratto: estr.value }] });
            msg("Fonte collegata e confermata.", "o"); await disegnaLato(); aggiornaFonti(); }
          catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, "Collega e conferma"),
          dato.riga ? h("button", { type: "button", class: "gh", title: "La fonte vale per tutti i dati della riga che non ne hanno una propria", onclick: async ev => {
            if (!sel.value) return msg("Scegli il documento.", "e");
            ev.target.disabled = true;
            try { await post("/api/pratiche/" + pid + "/fonti", { fonti: [{ percorso: dato.riga, allegato_id: sel.value, pagina: parseInt(pag.value, 10) || 1, estratto: estr.value }] });
              msg("Fonte collegata a tutta la riga.", "o"); await disegnaLato(); aggiornaFonti(); }
            catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, "Vale per tutta la riga") : null),
        h("div", { class: "rg" }, h("label", { for: "fonteFile" }, "Oppure aggiungi un documento di lavoro (lettera della banca, estratto conto…)"), carica),
        h("p", { class: "mut piccolo" }, "Le fonti e i documenti di lavoro restano nello studio: non fanno parte della dichiarazione e non cambiano il file.")),
      passate.length ? h("details", { class: "fonte-passate" }, h("summary", {}, "Fonti rifiutate o superate (" + passate.length + ")"), h("ul", { class: "fonte-elenco" }, passate.map(scheda))) : null);
    return attive;
  };
  const attive = await disegnaLato();
  const prima = attive.find(f => f.stato !== "confermata") || attive[0];
  if (prima) mostra(prima.allegato_id, prima.pagina, prima.estratto);
}
/* Controlli: «Fonti da confermare» e «Dati senza fonte», ciascuna voce con «Vai al dato»; conferma di gruppo per quadro. */
function sezioneFontiControlli() {
  const f = S.Q && S.Q.fonti; if (!f || !f.riepilogo || !f.riepilogo.dati) return null;
  const pid = S.P.pratica_id, r = f.riepilogo;
  const daConf = f.da_confermare || [], senza = f.senza_fonte || [];
  const sez = h("details", { class: "fonti-controlli", id: "fontiControlli" },
    h("summary", {}, h("b", {}, "Fonti dei dati: "), r.confermata + " su " + r.dati + " dati con fonte confermata" +
      (daConf.length ? ", " + daConf.length + " da confermare" : "") + (r.senza_fonte ? ", " + r.senza_fonte + " senza fonte" : "")));
  if (daConf.length || S.fontiAperte) sez.open = true;       // resta aperto se l'utente l'ha aperto (i ridisegni non lo richiudono)
  sez.addEventListener("toggle", () => { S.fontiAperte = sez.open; });
  sez.append(h("p", { class: "mut piccolo" }, "Registro di lavoro dello studio: non fa parte della dichiarazione e non cambia il file."));
  if (daConf.length) {
    const perQ = new Map();
    for (const x of daConf) { if (!perQ.has(x.quadro)) perQ.set(x.quadro, []); perQ.get(x.quadro).push(x); }
    sez.append(h("h4", {}, "Fonti da confermare (" + daConf.length + ")"));
    for (const [q, voci] of perQ) {
      sez.append(h("div", { class: "fonti-gruppo" }, h("span", { class: "sigla" }, q),
        h("button", { type: "button", class: "gh", "data-conferma-quadro": q, onclick: async ev => {
          if (!(await conferma("Confermare le " + voci.length + " fonti del quadro " + q + " per i valori attuali? Controlla prima i documenti.", { titolo: "Conferma le fonti del quadro " + q, si: "Conferma tutte" }))) return;
          ev.target.disabled = true;
          try { const z = await post("/api/pratiche/" + pid + "/fonti/conferma", { quadro: q }); msg("Confermate " + z.fonti.length + " fonti del quadro " + q + ".", "o"); await aggiornaFonti(); }
          catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, "Conferma tutte le fonti del quadro " + q)),
        h("ul", { class: "avvisi-elenco" }, voci.map(x => h("li", {}, h("span", {}, x.descrizione + " — " + x.documento + ", pag. " + x.pagina + (x.stato === "da_riconfermare" ? " (valore cambiato dopo la conferma)" : " (proposta da " + x.autore + ")")),
          h("span", {}, h("button", { type: "button", class: "lk", onclick: () => apriFonte(x.percorso) }, "Apri la fonte"), " ",
            h("button", { type: "button", class: "lk", onclick: () => vaiA(x) }, "Vai al dato"))))));
    }
  }
  if (senza.length) {
    sez.append(h("h4", {}, "Dati senza fonte (" + r.senza_fonte + ")"),
      h("ul", { class: "avvisi-elenco" }, senza.map(x => h("li", {}, h("span", {}, h("span", { class: "sigla" }, x.quadro), " " + x.descrizione + ": ",
        x.campi.flatMap((c, i) => [i ? ", " : "", h("button", { type: "button", class: "lk", title: "Collega una fonte a questo dato", "data-collega": c.percorso, onclick: () => apriFonte(c.percorso) }, c.etichetta)]).filter(Boolean)),
        h("button", { type: "button", class: "lk", onclick: () => vaiA(x) }, "Vai al dato")))));
  }
  sez.append(h("div", { class: "barra" }, h("button", { type: "button", class: "gh", onclick: () => anteprima("/api/pratiche/" + pid + "/fonti/prospetto.pdf", "Dati e fonti") }, "Stampa «Dati e fonti»")));
  return sez;
}
/* Documenti di lavoro (nella pagina dei documenti): non si allegano alla dichiarazione, servono da fonte dei dati. */
async function sezioneDocumentiLavoro(pid) {
  let docs = [];
  try { docs = await api("/api/pratiche/" + pid + "/documenti-lavoro"); } catch (e) { return h("section", { class: "grp" }, h("h2", {}, "Documenti di lavoro"), h("p", { class: "err e" }, e.message)); }
  const file = h("input", { type: "file", id: "fileLavoro", "aria-label": "Documento di lavoro da caricare", accept: ".pdf,.tif,.tiff,.jpg,.jpeg,.png" });
  const NOMI_TESTO = { disponibile: "testo leggibile", parziale: "testo solo in parte", assente: "senza testo (scansione)", non_leggibile: "formato non leggibile" };
  return h("section", { class: "grp documenti-lavoro", id: "documentiLavoro" }, h("h2", {}, "Documenti di lavoro (" + docs.length + ")"),
    h("p", { class: "mut dentro-testo" }, "Lettere delle banche, estratti conto, atti e appunti da cui vengono i dati. Restano nella pratica, non si allegano alla dichiarazione e non entrano nel file."),
    h("div", { class: "barra dentro" }, file, h("button", { class: "pil", type: "button", onclick: async () => {
      const f = file.files[0]; if (!f) return msg("Scegli un file.", "e");
      const fd = new FormData(); fd.append("file", f); fd.append("uso", "lavoro");
      try { await api("/api/pratiche/" + pid + "/allegati", { method: "POST", body: fd }); msg("Documento di lavoro aggiunto.", "o"); renderVista(); } catch (e) { msg(e.message, "e"); } } }, "Aggiungi documento di lavoro")),
    docs.length ? h("ul", { class: "elenco-azioni" }, docs.map(x => h("li", {}, h("span", {}, x.nome + " — " + (x.testo.pagine || 0) + (x.testo.pagine === 1 ? " pagina, " : " pagine, ") + (NOMI_TESTO[x.testo.stato] || x.testo.stato) +
        (x.fonti ? ", citato da " + x.fonti + (x.fonti === 1 ? " fonte" : " fonti") : "") + " "),
      /\.pdf$/i.test(x.nome) ? h("button", { class: "gh", type: "button", onclick: () => anteprima("/api/allegati/" + x.id + "/file", x.nome) }, "Apri") : null,
      h("button", { class: "gh", type: "button", title: "Diventa un documento da allegare al quadro EG", onclick: async () => {
        try { await post("/api/allegati/" + x.id + "/uso", { uso: "eg" }); msg("Ora il documento si può collegare a un rigo del quadro EG.", "o"); renderVista(); } catch (e) { msg(e.message, "e"); } } }, "Usa come allegato"),
      h("button", { class: "gh", type: "button", onclick: async () => {
        if (!(await conferma("Eliminare il documento di lavoro «" + x.nome + "»?", { titolo: "Elimina il documento", si: "Elimina", pericolo: true }))) return;
        try { await api("/api/allegati/" + x.id + "/elimina", { method: "POST" }); msg("Documento eliminato.", "o"); renderVista(); } catch (e) { msg(e.message, "e"); } } }, "Elimina")))) : null);
}
