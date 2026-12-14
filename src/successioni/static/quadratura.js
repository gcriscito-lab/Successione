"use strict";
/* Quadratura: riscontri documentali (fatti letti nei documenti, con documento, pagina ed estratto) e confronto con i righi.
   Il registro dei riscontri e' fuori dalla dichiarazione (server: quadratura_servizio.py): nulla di quanto si fa qui cambia i
   dati della pratica ne' il file. Il programma non corregge nulla: mostra le differenze, con «Vai al dato» e «Apri il
   documento». Claude puo' solo proporre un riscontro: si conferma qui. Nessun segno accanto ai campi: una riga chiusa in
   fondo alla scheda, una nei Controlli, una sezione chiusa in File e invio. */
const NOMI_ESITO_QUADRATURA = { quadra: "Quadra", quadra_con_punti_aperti: "Quadra con punti aperti", non_quadra: "Non quadra",
  nessun_confronto: "Nessun confronto con i documenti" };
const NOMI_STATO_RISCONTRO = { proposto: "da confermare", confermato: "confermato", rifiutato: "rifiutato", superato: "superato" };
const NOMI_CAMPO_RISCONTRO = { istituto: "Istituto", rapporto: "Rapporto (numero o IBAN)", data: "Data di riferimento", saldo: "Saldo (euro)",
  competenze: "Competenze maturate (euro)", quota: "Quota del defunto (es. 1/2)", intestatari: "Intestatari", descrizione: "Descrizione",
  codice: "Codice (ISIN o altro)", quantita: "Quantità", valore_imponibile: "Valore imponibile (euro)", valore_esente: "Valore esente (euro)",
  totale: "Totale (euro)", catasto: "Catasto", comune: "Comune", sezione: "Sezione", foglio: "Foglio", particella: "Particella",
  subalterno: "Subalterno", creditore: "Creditore", importo: "Importo (euro)", valore: "Valore (euro)", origine: "Da quale atto",
  elenco: "Eredi e legatari", cognome: "Cognome", nome: "Nome", codice_fiscale: "Codice fiscale", data_nascita: "Data di nascita",
  data_decesso: "Data del decesso", comune_decesso: "Comune del decesso", diritto: "Diritto" };
const nomeCampoRiscontro = k => NOMI_CAMPO_RISCONTRO[k] || k;
const plur = (n, uno, molti) => n + " " + (n === 1 ? uno : molti);

async function caricaRiscontri(id) {
  id = id || (S.P && S.P.pratica_id);
  try { S.R = id ? await api("/api/pratiche/" + id + "/riscontri") : null; } catch (_) { S.R = null; }
}
function riscontriAttivi() { return ((S.R && S.R.riscontri) || []).filter(r => ["proposto", "confermato"].includes(r.stato)); }
/* Il fatto in una riga di testo: «Saldo (euro) 18450.37 · Quota del defunto 1/1». */
function valoreRiscontro(v) {
  if (Array.isArray(v)) return v.map(x => Object.keys(x).map(j => valoreRiscontro(x[j])).join(" ")).join("; ");
  return v && typeof v === "object" ? v.num + "/" + v.den : /^\d{4}-\d{2}-\d{2}$/.test(v) ? dataIt(v) : String(v);
}
function testoContenutoRiscontro(c) { return Object.keys(c).map(k => nomeCampoRiscontro(k).replace(/ \(.*\)$/, "") + " " + valoreRiscontro(c[k])).join(" · "); }
function righeCollegabili(tipo) {
  const quadri = ((S.R && S.R.tipi[tipo]) || {}).quadri || [], out = [];
  for (const coll of ["beni", "passivita"]) for (const e of (S.P.dati[coll] || [])) {
    const q = quadroDiEntita(coll, e); if (!quadri.includes(q)) continue;
    let nome = ""; try { nome = etichetta(coll, e); } catch (_) { nome = e.id; }
    out.push({ percorso: coll + "[" + e.id + "]", testo: q + " – " + nome });
  }
  return out;
}
async function dopoRiscontri() { await aggiornaFonti(); }

/* Finestra del riscontro: il documento alla pagina con l'estratto evidenziato e, a lato, il fatto letto e i righi collegati. */
async function apriRiscontro(rid) {
  if (!S.P) return;
  const pid = S.P.pratica_id;
  const vecchio = document.getElementById("dRiscontro"); if (vecchio) vecchio.remove();
  const visore = h("div", { class: "fonte-visore" }), testoBox = h("div", { class: "fonte-testo" }), lato = h("div", { class: "fonte-lato" });
  const d = h("dialog", { id: "dRiscontro", class: "anteprima fonte-dlg", "aria-label": "Riscontro documentale" },
    h("div", { class: "anteprima-barra" }, h("h2", {}, "Riscontro documentale"), h("span", { class: "sp" }),
      h("button", { type: "button", class: "pil", onclick: () => d.close() }, "Chiudi")),
    h("div", { class: "fonte-corpo" }, h("div", { class: "fonte-doc" }, visore, testoBox), lato));
  d.addEventListener("close", () => d.remove());
  document.body.append(d); d.showModal();
  const disegna = () => {
    const r = ((S.R && S.R.riscontri) || []).find(x => x.id === rid);
    if (!r) { lato.replaceChildren(h("p", { class: "mut" }, "Il riscontro non c'è più.")); return null; }
    const azione = (testo, url, classe) => h("button", { type: "button", class: classe || "gh", onclick: async ev => {
      ev.target.disabled = true;
      try { await post("/api/pratiche/" + pid + "/riscontri/" + url, { riscontri: [r.id] }); await dopoRiscontri(); disegna(); } catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, testo);
    lato.replaceChildren(h("h3", {}, r.etichetta_tipo),
      h("div", { class: "fonte-scheda", "data-stato": r.stato === "confermato" ? "confermata" : r.stato },
        h("div", { class: "fonte-titolo" }, h("b", {}, r.documento || "documento"), " — pag. " + r.pagina, h("span", { class: "pz " + (r.stato === "confermato" ? "ok" : "am") }, NOMI_STATO_RISCONTRO[r.stato] || r.stato)),
        r.estratto ? h("blockquote", {}, r.estratto) : null,
        h("dl", { class: "riscontro-fatto" }, Object.keys(r.contenuto).flatMap(k => [h("dt", {}, nomeCampoRiscontro(k)), h("dd", {}, valoreRiscontro(r.contenuto[k]))])),
        h("div", { class: "mut piccolo" }, (r.canale === "mcp" ? "Proposto da " : "Indicato da ") + r.autore + " il " + dataIt(String(r.creata).slice(0, 10)) +
          (r.confermato_da ? "; confermato da " + r.confermato_da + " il " + dataIt(String(r.confermato_il).slice(0, 10)) : "") + "."),
        h("p", { class: "mut piccolo" }, r.righe.length ? "Righi collegati: " + r.righe.map(x => (x.quadro || "") + " " + x.etichetta + (x.esiste ? "" : " (il rigo non c'è più)")).join("; ") + "."
          : (S.R.tipi[r.tipo] || {}).quadri.length ? "Non collegato a un rigo." : "Si confronta con i dati generali della pratica."),
        h("div", { class: "barra" }, r.stato === "proposto" ? azione("Conferma", "conferma", "pil") : null,
          ["proposto", "confermato"].includes(r.stato) ? azione(r.stato === "proposto" ? "Rifiuta" : "Togli", "rifiuta") : null,
          r.righe.filter(x => x.esiste && x.quadro).slice(0, 1).map(x => h("button", { type: "button", class: "gh", onclick: () => { d.close(); vaiA(x); } }, "Vai al dato")))),
      h("p", { class: "mut piccolo" }, "Il riscontro resta nello studio: non fa parte della dichiarazione e non cambia il file. Per correggerlo, toglilo e aggiungine uno nuovo dai documenti di lavoro."));
    return r;
  };
  if (!S.R) await caricaRiscontri(pid);
  const r = disegna();
  if (r && r.allegato_id) mostraPaginaDocumento(visore, testoBox, pid, r.allegato_id, r.pagina, r.estratto);
}

/* Scheda della riga: una sola riga «Riscontri» in fondo, chiusa; c'e' solo se la riga ha riscontri. */
function boxRiscontriRiga(q, r) {
  if (!r.e || !["beni", "passivita"].includes(q.coll)) return null;
  const base = q.coll + "[" + r.e.id + "]", voci = riscontriAttivi().filter(x => x.righe.some(y => y.percorso === base));
  if (!voci.length) return null;
  const conf = voci.filter(x => x.stato === "confermato").length, prop = voci.length - conf;
  const d = h("details", { class: "gruppo-opzionale fonti-riga", id: "riscontriRiga" },
    h("summary", {}, "Riscontri · " + [conf ? plur(conf, "confermato", "confermati") : "", prop ? prop + " da confermare" : ""].filter(Boolean).join(" · ")));
  if (S.riscontriRigaAperta === base) d.open = true;
  d.addEventListener("toggle", () => { S.riscontriRigaAperta = d.open ? base : null; });
  d.append(h("p", { class: "mut" }, "Fatti letti nei documenti che questo rigo dichiara. Il confronto è nella Quadratura, in File e invio."),
    h("ul", { class: "fonti-riga-elenco" }, voci.map(x => h("li", { "data-riscontro": x.id, "data-stato": x.stato },
      h("span", { class: "nome" }, (x.documento || "documento") + ", pag. " + x.pagina + " — " + testoContenutoRiscontro(x.contenuto)),
      h("span", { class: "stato " + (x.stato === "confermato" ? "ok" : "am") }, NOMI_STATO_RISCONTRO[x.stato]),
      h("button", { type: "button", class: "lk", onclick: () => apriRiscontro(x.id) }, "Apri")))));
  return d;
}

/* Controlli: le righe dei registri dello studio (fonti dei dati e quadratura), sotto i rilievi. */
function sezioniRegistriControlli() {
  const f = document.createDocumentFragment();
  for (const x of [sezioneFontiControlli(), rigaQuadraturaControlli()]) if (x) f.append(x);
  return f.childNodes.length ? f : null;
}
function rigaQuadraturaControlli() {
  const n = S.Q && S.Q.quadratura && S.Q.quadratura.riscontri; if (!n || !(n.confermato + n.proposto)) return null;
  return h("p", { class: "fonti-controlli quadratura-controlli", id: "quadraturaControlli" }, h("b", {}, "Quadratura con i documenti: "),
    plur(n.confermato, "riscontro confermato", "riscontri confermati") + (n.proposto ? ", " + n.proposto + " da confermare" : "") + ". ",
    h("button", { type: "button", class: "lk", onclick: () => { S.quadraturaAperta = true; vaiFile(); } }, "Apri la quadratura"));
}

/* File e invio: sezione chiusa prima di «Genera il file telematico». Non blocca nulla: e' un controllo dello studio. */
function sezioneQuadraturaFile(pid) {
  const corpo = h("div", { class: "quadratura-corpo" }, h("p", { class: "mut" }, "Confronto in corso…"));
  const sez = h("section", { class: "grp quadratura-file", id: "quadraturaFile" }, corpo);
  const voce = (v, senzaRimedio) => {
    const r = v.riscontro_id && ((S.R && S.R.riscontri) || []).find(x => x.id === v.riscontro_id);
    const numeri = v.valore_documento || v.valore_atteso || v.valore_dichiarato
      ? " — documento " + (v.valore_documento || "—") + ", atteso " + (v.valore_atteso || "—") + ", dichiarato " + (v.valore_dichiarato || "—") + (v.differenza ? ", differenza " + v.differenza : "") : "";
    return h("li", { "data-codice": v.codice, "data-regola": v.regola, "data-esito": v.esito },
      h("span", {}, v.quadro ? h("span", { class: "mut" }, (v.rigo_ee || v.quadro) + " · ") : null, h("b", {}, v.etichetta || v.descrizione || ""), v.etichetta || v.descrizione ? ": " : "", v.messaggio,
        v.esito === "quadra" || v.esito === "non_verificabile" ? "" : numeri, v.documento ? h("span", { class: "mut" }, " (" + v.documento + ", pag. " + v.pagina + ")") : null,
        v.rimedio && v.esito !== "quadra" && senzaRimedio !== true ? h("span", { class: "mut rimedio" }, " " + v.rimedio) : null),
      h("span", {}, r ? h("button", { type: "button", class: "lk", onclick: () => apriRiscontro(r.id) }, "Apri il documento") : null, " ",
        v.quadro && v.percorso && v.quadro !== "EE" ? h("button", { type: "button", class: "lk", onclick: () => vaiA(v) }, "Vai al dato") : null));
  };
  const elenco = (titolo, voci, id) => voci.length ? [h("h3", {}, titolo + " (" + voci.length + ")"), h("ul", { class: "avvisi-elenco", id }, voci.map(v => voce(v)))] : [];
  (async () => {
    let q;
    try { if (!S.R) await caricaRiscontri(pid); q = await api("/api/pratiche/" + pid + "/quadratura"); }
    catch (e) { corpo.replaceChildren(h("p", { class: "err e" }, "Quadratura non calcolata. " + e.message)); return; }
    if (!sez.isConnected) return;
    const r = q.riepilogo, diff = q.confronti.filter(v => v.esito !== "quadra"), ok = q.confronti.filter(v => v.esito === "quadra");
    const aperti = q.punti_aperti.filter(v => v.esito === "aperto");
    const parti = ["Quadratura", NOMI_ESITO_QUADRATURA[q.esito] || q.esito];
    if (q.esito !== "nessun_confronto") parti.push(plur(r.confronti, "confronto", "confronti") + (diff.length ? ", " + plur(diff.length, "differenza", "differenze") : ""));
    if (aperti.length) parti.push(plur(aperti.length, "punto aperto", "punti aperti"));
    if (r.non_verificato) parti.push(plur(r.non_verificato, "non verificato", "non verificati"));
    const d = h("details", { id: "quadraturaDettagli", class: "quadratura-dettagli" }, h("summary", {}, parti.join(" · ")));
    if (S.quadraturaAperta) d.open = true;
    d.addEventListener("toggle", () => { S.quadraturaAperta = d.open; });
    d.append(h("p", { class: "mut" }, "Confronta i righi con i fatti letti nei documenti e confermati dal professionista (" + plur(q.riscontri.confermato, "riscontro confermato", "riscontri confermati") +
        (q.riscontri.proposto ? ", " + q.riscontri.proposto + " da confermare" : "") + "). Il programma non corregge nulla e non ricalcola le imposte; la quadratura non blocca la generazione del file. " +
        "Tolleranza dell'arrotondamento: " + (q.soglia_centesimi / 100).toFixed(2).replace(".", ",") + " euro per ogni importo arrotondato."),
      ...elenco("Differenze", diff, "quadraturaDifferenze"), ...elenco("Punti aperti", aperti, "quadraturaAperti"),
      ...(q.non_verificato.length ? [h("details", { class: "quadratura-altro" }, h("summary", {}, "Non verificato (" + q.non_verificato.length + ")"),
        h("p", { class: "mut piccolo" }, "Righi e dati senza un riscontro confermato: non sono errori. Se hai il documento che li prova, caricalo fra i documenti di lavoro e aggiungi un riscontro."),
        h("ul", { class: "avvisi-elenco", id: "quadraturaNonVerificato" }, q.non_verificato.map(v => voce(v, true))))] : []),
      ...(ok.length ? [h("details", { class: "quadratura-altro" }, h("summary", {}, "Confronti che quadrano (" + ok.length + ")"),
        h("ul", { class: "avvisi-elenco", id: "quadraturaQuadrano" }, ok.map(v => voce(v))))] : []),
      !q.riscontri.confermato && !q.riscontri.proposto ? h("p", { class: "mut" }, "Per confrontare, aggiungi un riscontro dai documenti di lavoro (pagina dei documenti, quadro EG).") : null,
      h("div", { class: "barra" }, h("button", { type: "button", class: "gh", onclick: () => anteprima("/api/pratiche/" + pid + "/quadratura/prospetto.pdf", "Prospetto di quadratura") }, "Prospetto di quadratura (PDF)"),
        h("button", { type: "button", class: "gh", onclick: () => { S.sel = "EG"; S.riga = null; render(); } }, "Riscontri e documenti di lavoro")));
    corpo.replaceChildren(d);
    sez.dataset.esito = q.esito;
  })();
  return sez;
}

/* Pagina dei documenti: registro dei riscontri, sotto i documenti di lavoro. */
async function sezioneRiscontriDocumenti(pid) {
  await caricaRiscontri(pid);
  let docs = [];
  try { docs = await api("/api/pratiche/" + pid + "/allegati"); } catch (_) { docs = []; }
  const R = S.R || { riscontri: [], tipi: {}, campi_persona: {}, campi_intestatario: {} };
  const attivi = R.riscontri.filter(r => ["proposto", "confermato"].includes(r.stato)), passati = R.riscontri.filter(r => !attivi.includes(r));
  const azione = (testo, url, corpo, classe) => h("button", { type: "button", class: classe || "gh", onclick: async ev => {
    ev.target.disabled = true;
    try { await post("/api/pratiche/" + pid + "/riscontri/" + url, corpo); await dopoRiscontri(); } catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, testo);
  const riga = r => {
    const li = h("li", { "data-riscontro": r.id, "data-stato": r.stato }, h("span", {}, h("b", {}, r.etichetta_tipo), " — " + (r.documento || "documento") + ", pag. " + r.pagina + " — " + testoContenutoRiscontro(r.contenuto) +
        " — " + (r.righe.length ? "collegato a " + r.righe.map(x => (x.quadro || "") + " " + x.etichetta).join("; ") : (R.tipi[r.tipo] || { quadri: [] }).quadri.length ? "non collegato a un rigo" : "dati generali") +
        " — " + (r.stato === "proposto" ? "proposto da " + r.autore + ", da confermare" : NOMI_STATO_RISCONTRO[r.stato]) + " "),
      h("button", { type: "button", class: "gh", onclick: () => apriRiscontro(r.id) }, "Apri"));
    if (r.stato === "proposto") li.append(azione("Conferma", "conferma", { riscontri: [r.id] }, "pil"));
    if (["proposto", "confermato"].includes(r.stato)) {
      li.append(azione(r.stato === "proposto" ? "Rifiuta" : "Togli", "rifiuta", { riscontri: [r.id] }));
      const scelte = righeCollegabili(r.tipo);
      if (scelte.length) {
        const sel = h("select", { multiple: true, size: Math.min(6, Math.max(3, scelte.length)), "aria-label": "Righi che dichiarano questo fatto" },
          scelte.map(x => h("option", { value: x.percorso, selected: r.righe.some(y => y.percorso === x.percorso) }, x.testo)));
        li.append(h("details", { class: "riscontro-collega" }, h("summary", {}, "Collega ai righi"), sel,
          h("button", { type: "button", class: "gh", onclick: async ev => {
            ev.target.disabled = true;
            try { await post("/api/pratiche/" + pid + "/riscontri/collega", { riscontro_id: r.id, righe: [...sel.selectedOptions].map(o => o.value) }); msg("Righi collegati.", "o"); await dopoRiscontri(); }
            catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, "Salva i righi"),
          h("button", { type: "button", class: "gh", onclick: async () => { try { await post("/api/pratiche/" + pid + "/riscontri/collega", { riscontro_id: r.id, righe: [] }); await dopoRiscontri(); } catch (e) { msg(e.message, "e"); } } }, "Nessun rigo")));
      }
    }
    return li;
  };
  // nuovo riscontro
  const tipo = h("select", { id: "riscTipo", "aria-label": "Che cosa dice il documento" }, h("option", { value: "" }, "Che cosa dice il documento…"),
    Object.keys(R.tipi).map(t => h("option", { value: t }, R.tipi[t].etichetta)));
  const doc = h("select", { id: "riscDoc", "aria-label": "Documento" }, h("option", { value: "" }, "Documento…"), docs.map(x => h("option", { value: x.id }, x.nome)));
  const pag = h("input", { id: "riscPag", type: "number", min: "1", value: "1", "aria-label": "Pagina" });
  const estr = h("textarea", { id: "riscEstr", rows: 2, maxlength: 300, "aria-label": "Estratto", placeholder: "Parole del documento che contengono il dato (facoltativo, al massimo 300 caratteri)" });
  const campi = h("div", { id: "riscCampi", class: "riscontro-campi" }), righe = h("select", { id: "riscRighe", "aria-label": "Righi che dichiarano questo fatto" });
  const boxRighe = h("div", { class: "rg", hidden: true }, h("label", { for: "riscRighe" }, "Righi che dichiarano questo fatto (facoltativo: si può collegare dopo)"), righe);
  const ordine = c => Object.keys(c).map(k => nomeCampoRiscontro(k).replace(/ \(.*\)$/, "").toLowerCase()).join("; ");
  const disegnaCampi = () => {
    const spec = R.tipi[tipo.value]; campi.replaceChildren(); boxRighe.hidden = true;
    if (!spec) return;
    for (const k of Object.keys(spec.campi)) {
      const kind = spec.campi[k], id = "risc_" + k, elenco = kind === "persone" || kind === "intestatari";
      const el = elenco ? h("textarea", { id, rows: 3, "data-campo": k, "data-kind": kind, placeholder: "Una persona per riga: " + ordine(kind === "persone" ? R.campi_persona : R.campi_intestatario) })
        : h("input", { id, type: kind === "data" ? "date" : "text", "data-campo": k, "data-kind": kind, inputmode: kind === "importo" ? "decimal" : null,
            placeholder: kind === "importo" ? "es. 1234.50" : kind === "quota" ? "es. 1/2" : "" });
      campi.append(h("div", { class: "rg" }, h("label", { for: id }, nomeCampoRiscontro(k) + (spec.obbligatori.includes(k) ? " *" : "")), el));
    }
    const scelte = righeCollegabili(tipo.value);
    righe.multiple = !spec.un_solo_rigo; righe.size = spec.un_solo_rigo ? 1 : Math.min(6, Math.max(3, scelte.length));
    righe.replaceChildren(...(spec.un_solo_rigo ? [h("option", { value: "" }, "Nessun rigo")] : []), ...scelte.map(x => h("option", { value: x.percorso }, x.testo)));
    boxRighe.hidden = !spec.quadri.length;
  };
  tipo.addEventListener("change", disegnaCampi);
  const leggiContenuto = () => {
    const out = {};
    for (const el of campi.querySelectorAll("[data-campo]")) {
      const v = el.value.trim(); if (!v) continue;
      const kind = el.dataset.kind;
      if (kind === "persone" || kind === "intestatari") {
        const nomi = Object.keys(kind === "persone" ? R.campi_persona : R.campi_intestatario);
        out[el.dataset.campo] = v.split(/\n+/).map(l => l.trim()).filter(Boolean).map(l => { const o = {}; l.split(";").forEach((x, i) => { if (nomi[i] && x.trim()) o[nomi[i]] = x.trim(); }); return o; });
      } else out[el.dataset.campo] = v;
    }
    return out;
  };
  const nuovo = h("details", { id: "riscontroNuovo", class: "gruppo-opzionale riscontro-nuovo" }, h("summary", {}, "Aggiungi un riscontro"),
    docs.length ? null : h("p", { class: "nota stretta" }, "Carica prima il documento (fra i documenti di lavoro, qui sopra): il riscontro cita documento e pagina."),
    h("div", { class: "rg" }, h("label", { for: "riscTipo" }, "Tipo"), tipo), h("div", { class: "rg" }, h("label", { for: "riscDoc" }, "Documento"), doc),
    h("div", { class: "rg" }, h("label", { for: "riscPag" }, "Pagina"), pag), h("div", { class: "rg" }, h("label", { for: "riscEstr" }, "Estratto"), estr),
    campi, boxRighe,
    h("p", { class: "mut piccolo" }, "Importi con il punto per i decimali, come sono scritti nel documento e senza arrotondarli. La quota è quella del defunto: il programma non la deduce dal documento."),
    h("div", { class: "barra" }, h("button", { type: "button", class: "pil", id: "riscAggiungi", onclick: async ev => {
      if (!tipo.value) return msg("Scegli che cosa dice il documento.", "e");
      if (!doc.value) return msg("Scegli il documento.", "e");
      ev.target.disabled = true;
      try {
        await post("/api/pratiche/" + pid + "/riscontri", { riscontri: [{ tipo: tipo.value, allegato_id: doc.value, pagina: parseInt(pag.value, 10) || 1, estratto: estr.value,
          contenuto: leggiContenuto(), righe: [...righe.selectedOptions].map(o => o.value).filter(Boolean) }] });
        msg("Riscontro aggiunto e confermato.", "o"); await dopoRiscontri();
      } catch (e) { msg(e.message, "e"); ev.target.disabled = false; } } }, "Aggiungi e conferma")));
  return h("section", { class: "grp documenti-lavoro riscontri-documenti", id: "riscontriDocumenti" }, h("h2", {}, "Riscontri documentali (" + attivi.length + ")"),
    h("p", { class: "mut dentro-testo" }, "Fatti letti nei documenti (saldo di un conto, intestazione di un immobile, eredi…), con documento e pagina, collegati ai righi che li dichiarano. " +
      "Servono alla quadratura, in File e invio. Restano nello studio: non fanno parte della dichiarazione e non entrano nel file."),
    attivi.length ? h("ul", { class: "elenco-azioni" }, attivi.map(riga)) : null, nuovo,
    passati.length ? h("details", { class: "gruppo-opzionale" }, h("summary", {}, "Riscontri rifiutati o superati (" + passati.length + ")"), h("ul", { class: "elenco-azioni" }, passati.map(riga))) : null);
}
