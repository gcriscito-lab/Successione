"""Prospetto «Dati e fonti» per il fascicolo dello studio: per ogni rigo dei quadri compilati il valore dichiarato, il
documento e la pagina da cui viene, chi ha confermato la fonte e quando.

Documento di lavoro: non fa parte della dichiarazione, non calcola nulla e non modifica la pratica. Il numero di modulo e di
rigo e' quello che il programma assegna generando il file (stessa mappa dell'esportazione, in bozza); se il file non e'
calcolabile il rigo resta senza numero. PDF vero (reportlab), su carta intestata dello studio, come il fascicolo.
"""
from __future__ import annotations

import io
from datetime import date

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from . import fonti as F
from . import quadri as Q
from .etichette import etichetta
from .fascicolo import GRIGIO, INCHIOSTRO, OCRA, VERDE, VERDE_CHIARO, _a_capo, _data_it, _defunto, _taglia

STATI = {"confermata": "confermata", "da_riconfermare": "da riconfermare", "proposta": "proposta, da confermare",
         "senza_fonte": "senza fonte"}
_PRECEDENZA = ("confermata", "da_riconfermare", "proposta")


def _mappa_righi(sv, pid: str, dati: dict) -> dict:
    try:
        from .telematico.esporta import ContestoExport, esporta_xml
        ctx = sv._contesto_bozza(dati)
        if ctx is None:
            return {}
        cf, tipo, imp, dimp = ctx
        es = esporta_xml(dati, ContestoExport(cf_fornitore=cf, tipo_fornitore=tipo, scopo="bozza_tecnica",
                                              allegati=sv._allegati_export(pid, dati),
                                              impegno_codice=imp if tipo == "10" else None,
                                              data_impegno=dimp if tipo == "10" else None))
        return es.mappa or {}
    except Exception:       # il prospetto si stampa comunque: i righi restano senza numero
        return {}


def prospetto(sv, pid: str) -> dict:
    """Dati del prospetto: quadri compilati -> righi -> campi con valore, fonte e stato."""
    pratica = sv.leggi(pid)
    dati = pratica["dati"]
    registro = sv.fonti_pratica(pid)
    per_percorso: dict[str, list[dict]] = {}
    for f in registro["fonti"]:
        if f["stato"] in _PRECEDENZA:
            per_percorso.setdefault(f["percorso"], []).append(f)

    def migliore(percorso: str):
        voci = per_percorso.get(percorso, [])
        for st in _PRECEDENZA:
            scelte = [v for v in voci if v["stato"] == st]
            if scelte:
                return scelte[-1]
        return None
    mappa = _mappa_righi(sv, pid, dati)
    nomi = {q["id"]: q.get("titolo") or q.get("nome") or q["id"] for q in Q.QUADRI}
    righe: dict[str, dict] = {}
    ordine: list[str] = []
    for cd in F.campi_dichiarati(dati):
        r = righe.get(cd["riga"])
        if r is None:
            m = mappa.get(cd["id"]) or {}
            r = righe[cd["riga"]] = {"riga": cd["riga"], "quadro": cd["quadro"], "modulo": m.get("modulo"), "rigo": m.get("rigo"),
                                     "descrizione": F.etichetta_riga(dati, cd["riga"]), "campi": []}
            ordine.append(cd["riga"])
        f = migliore(cd["percorso"])
        di_riga = False
        if f is None:
            f = migliore(cd["riga"])
            di_riga = f is not None
        r["campi"].append({
            "percorso": cd["percorso"], "etichetta": etichetta(cd["coll"], cd["campo"], cd["quadro"]),
            "valore": F._testo_valore(cd["valore"]), "stato": f["stato"] if f else "senza_fonte", "di_riga": di_riga,
            "documento": f["documento"] if f else None, "pagina": f["pagina"] if f else None,
            "estratto": f["estratto"] if f else None, "proposta_da": f["autore"] if f else None,
            "confermata_da": f["confermata_da"] if f else None, "confermata_il": f["confermata_il"] if f else None})
    quadri = []
    for q in Q.QUADRI:
        rr = [righe[k] for k in ordine if righe[k]["quadro"] == q["id"]]
        if rr:
            rr.sort(key=lambda x: (x["modulo"] or 10**6, x["rigo"] or 10**6))
            quadri.append({"quadro": q["id"], "titolo": nomi[q["id"]], "righi": rr})
    return {"pratica_id": pid, "titolo": pratica["titolo"], "revisione": pratica["revisione"], "quadri": quadri,
            "riepilogo": registro["riepilogo"], "ha_fonti": any(v["stato"] in _PRECEDENZA for v in registro["fonti"]),
            "ambito": "documento di lavoro dello studio: non fa parte della dichiarazione"}


def prospetto_pdf(sv, pid: str, oggi: date | None = None) -> bytes:
    from reportlab.lib.colors import HexColor
    from . import carta_intestata as CI
    p = prospetto(sv, pid)
    dati = sv.leggi(pid)["dati"]
    studio = CI.righe_studio(CI.dati_studio(getattr(getattr(sv, "arch", None), "base", None)))
    oggi = oggi or date.today()
    larg, alt = landscape(A4)
    sx, dx = 14 * mm, larg - 14 * mm
    # colonne: dato, valore, documento, pag., estratto, stato e conferma
    col = [sx, sx + 48 * mm, sx + 96 * mm, sx + 150 * mm, sx + 162 * mm, sx + 222 * mm, dx]
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(larg, alt))
    c.setTitle(f"Dati e fonti - {p['titolo']}")
    c.setAuthor(studio[0] if studio else "Successioni")
    stato = {"n": 0, "y": 0.0}

    def piede():
        stato["n"] += 1
        c.setFillColor(HexColor(GRIGIO))
        c.setFont("Helvetica", 8)
        c.drawString(sx, 9 * mm, _taglia(c, " – ".join(x for x in ((studio or [""])[0], "Dati e fonti", p["titolo"]) if x),
                                         "Helvetica", 8, dx - sx - 30 * mm))
        c.drawRightString(dx, 9 * mm, f"pag. {stato['n']}")

    def intestazione_colonne():
        y = stato["y"]
        c.setFillColor(HexColor(VERDE_CHIARO))
        c.rect(sx, y - 2 * mm, dx - sx, 6 * mm, stroke=0, fill=1)
        c.setFillColor(HexColor(INCHIOSTRO))
        c.setFont("Helvetica-Bold", 8)
        for x, t in zip(col, ("Dato", "Valore dichiarato", "Documento", "Pag.", "Estratto", "Fonte: stato, chi e quando")):
            c.drawString(x + 1 * mm, y, t)
        stato["y"] = y - 7 * mm

    def nuova_pagina(prima: bool = False):
        if not prima:
            piede()
            c.showPage()
        y = alt - 14 * mm
        if prima:
            if studio:
                c.setFillColor(HexColor(OCRA))
                c.rect(sx - 4 * mm, y - 6 * mm, 1.4 * mm, 10 * mm, stroke=0, fill=1)
                c.setFillColor(HexColor(INCHIOSTRO))
                c.setFont("Helvetica-Bold", 11)
                c.drawString(sx, y, studio[0])
                c.setFont("Helvetica", 8)
                c.drawString(sx, y - 4.5 * mm, _taglia(c, " – ".join(studio[1:]), "Helvetica", 8, dx - sx - 90 * mm))
            df = _defunto(dati)
            c.setFillColor(HexColor(VERDE))
            c.setFont("Helvetica-Bold", 15)
            c.drawRightString(dx, y, "Dati e fonti")
            c.setFillColor(HexColor(INCHIOSTRO))
            c.setFont("Helvetica", 9)
            c.drawRightString(dx, y - 5 * mm, _taglia(c, (f"Successione di {df['nome']}" if df["nome"] else p["titolo"])
                                                      + (f" – C.F. {df['cf']}" if df["cf"] else ""), "Helvetica", 9, 120 * mm))
            y -= 11 * mm
            c.setStrokeColor(HexColor(VERDE))
            c.setLineWidth(0.8)
            c.line(sx, y, dx, y)
            y -= 6 * mm
            r = p["riepilogo"]
            c.setFont("Helvetica", 8.5)
            c.setFillColor(HexColor(GRIGIO))
            c.drawString(sx, y, f"Stampato il {oggi.strftime('%d/%m/%Y')} – revisione {p['revisione']} della pratica – {r['dati']} dati: "
                                f"{r['confermata']} con fonte confermata, {r['da_riconfermare']} da riconfermare, {r['proposta']} con fonte "
                                f"proposta, {r['senza_fonte']} senza fonte. Documento di lavoro dello studio: non fa parte della dichiarazione.")
            y -= 8 * mm
        stato["y"] = y
        intestazione_colonne()

    def spazio(mm_necessari: float):
        if stato["y"] - mm_necessari * mm < 16 * mm:
            nuova_pagina()

    nuova_pagina(prima=True)
    if not p["quadri"]:
        c.setFont("Helvetica", 10)
        c.setFillColor(HexColor(GRIGIO))
        c.drawString(sx, stato["y"], "Nessun quadro compilato.")
    for q in p["quadri"]:
        spazio(18)
        c.setFillColor(HexColor(VERDE))
        c.setFont("Helvetica-Bold", 11)
        c.drawString(sx, stato["y"], _taglia(c, f"Quadro {q['quadro']} – {q['titolo']}" if q["titolo"] != q["quadro"] else f"Quadro {q['quadro']}",
                                             "Helvetica-Bold", 11, dx - sx))
        stato["y"] -= 6 * mm
        for r in q["righi"]:
            spazio(12)
            num = (f"Modulo {r['modulo']}, rigo {q['quadro']}{r['rigo']}" if r["rigo"] else "Rigo senza numero (file non calcolabile)")
            c.setFillColor(HexColor(INCHIOSTRO))
            c.setFont("Helvetica-Bold", 8.5)
            c.drawString(sx, stato["y"], _taglia(c, f"{num} – {r['descrizione']}", "Helvetica-Bold", 8.5, dx - sx))
            stato["y"] -= 4.6 * mm
            for f in r["campi"]:
                conferma = STATI[f["stato"]]
                if f["stato"] in ("confermata", "da_riconfermare") and f["confermata_da"]:
                    conferma += f" da {f['confermata_da']} il {_data_it(str(f['confermata_il'] or '')[:10])}"
                elif f["stato"] == "proposta" and f["proposta_da"]:
                    conferma += f" (da {f['proposta_da']})"
                if f["di_riga"]:
                    conferma += " – fonte del rigo"
                celle = [f["etichetta"], f["valore"], f["documento"] or "—", str(f["pagina"] or "—"), f["estratto"] or "", conferma]
                righe_celle = [_a_capo(c, str(t), "Helvetica", 7.5, col[i + 1] - col[i] - 2 * mm)[:4] or [""] for i, t in enumerate(celle)]
                h = max(len(x) for x in righe_celle)
                spazio(h * 3.4 + 2)
                c.setFont("Helvetica", 7.5)
                c.setFillColor(HexColor(OCRA if f["stato"] != "confermata" else INCHIOSTRO))
                for i, linee in enumerate(righe_celle):
                    c.setFillColor(HexColor(INCHIOSTRO if i < 5 or f["stato"] == "confermata" else OCRA))
                    for k, linea in enumerate(linee):
                        c.drawString(col[i] + 1 * mm, stato["y"] - k * 3.4 * mm, linea)
                stato["y"] -= h * 3.4 * mm + 1 * mm
                c.setStrokeColor(HexColor("#D9DEDC"))
                c.setLineWidth(0.3)
                c.line(sx, stato["y"] + 2.2 * mm, dx, stato["y"] + 2.2 * mm)
            stato["y"] -= 2 * mm
    piede()
    c.showPage()
    c.save()
    return out.getvalue()
