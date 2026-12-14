"""«Prospetto di quadratura» per il fascicolo dello studio: esito, quadrature eseguite, punti aperti, cosa non è stato
possibile verificare.

Documento di lavoro: non fa parte della dichiarazione, non ricalcola le imposte e non modifica la pratica. Stampa lo stesso
oggetto che vedono l'interfaccia e Claude (``Servizio.quadratura``). Il numero di modulo e di rigo e' quello che il
programma assegna generando il file (stessa mappa di «Dati e fonti»); se il file non e' calcolabile il rigo resta senza
numero. PDF vero (reportlab), su carta intestata dello studio.
"""
from __future__ import annotations

import io
from datetime import date

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .fascicolo import GRIGIO, INCHIOSTRO, OCRA, VERDE, VERDE_CHIARO, _a_capo, _defunto, _taglia
from .prospetto_fonti import _mappa_righi

ESITI = {"quadra": "Quadra", "quadra_con_punti_aperti": "Quadra con punti aperti", "non_quadra": "Non quadra",
         "nessun_confronto": "Nessun confronto eseguito"}
ESITI_VOCE = {"quadra": "quadra", "arrotondamento": "differenza di arrotondamento", "sostanziale": "differenza sostanziale",
              "aperto": "punto aperto", "non_verificabile": "non verificato"}
ROSSO = "#9B2C2C"


def _euro_it(centesimi: int) -> str:
    return f"{centesimi // 100},{centesimi % 100:02d} euro"


def prospetto_pdf(sv, pid: str, oggi: date | None = None) -> bytes:
    from reportlab.lib.colors import HexColor
    from . import carta_intestata as CI
    q = sv.quadratura(pid)
    dati = sv.leggi(pid)["dati"]
    mappa = _mappa_righi(sv, pid, dati)
    studio = CI.righe_studio(CI.dati_studio(getattr(getattr(sv, "arch", None), "base", None)))
    oggi = oggi or date.today()
    larg, alt = landscape(A4)
    sx, dx = 14 * mm, larg - 14 * mm
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=(larg, alt))
    c.setTitle(f"Prospetto di quadratura - {q['titolo']}")
    c.setAuthor(studio[0] if studio else "Successioni")
    st = {"n": 0, "y": 0.0}

    def rigo(v: dict) -> str:
        """Dove sta il dato: quadro, modulo e rigo (se il file e' calcolabile) e nome della riga."""
        p = v.get("percorso") or ""
        eid = p[p.index("[") + 1:p.index("]")] if "[" in p and "]" in p else None
        m = mappa.get(eid) or {}
        dove = v.get("rigo_ee") or (f"{v['quadro']}{m['rigo']} mod. {m['modulo']}" if m.get("rigo") else v.get("quadro") or "")
        return " – ".join(x for x in (dove, v.get("etichetta")) if x) or "—"

    def documento(v: dict) -> str:
        if not v.get("documento") and not v.get("allegato_id"):
            return "—"
        return f"{v.get('documento') or 'documento'}, pag. {v.get('pagina')}"

    def piede():
        st["n"] += 1
        c.setFillColor(HexColor(GRIGIO))
        c.setFont("Helvetica", 8)
        c.drawString(sx, 9 * mm, _taglia(c, " – ".join(x for x in ((studio or [""])[0], "Prospetto di quadratura", q["titolo"]) if x),
                                         "Helvetica", 8, dx - sx - 30 * mm))
        c.drawRightString(dx, 9 * mm, f"pag. {st['n']}")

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
                c.drawString(sx, y - 4.5 * mm, _taglia(c, " – ".join(studio[1:]), "Helvetica", 8, dx - sx - 100 * mm))
            df = _defunto(dati)
            c.setFillColor(HexColor(VERDE))
            c.setFont("Helvetica-Bold", 15)
            c.drawRightString(dx, y, "Prospetto di quadratura")
            c.setFillColor(HexColor(INCHIOSTRO))
            c.setFont("Helvetica", 9)
            c.drawRightString(dx, y - 5 * mm, _taglia(c, (f"Successione di {df['nome']}" if df["nome"] else q["titolo"])
                                                      + (f" – C.F. {df['cf']}" if df["cf"] else ""), "Helvetica", 9, 120 * mm))
            y -= 11 * mm
            c.setStrokeColor(HexColor(VERDE))
            c.setLineWidth(0.8)
            c.line(sx, y, dx, y)
            y -= 7 * mm
        st["y"] = y

    def spazio(mm_necessari: float):
        if st["y"] - mm_necessari * mm < 16 * mm:
            nuova_pagina()

    def titolo(t: str):
        spazio(16)
        st["y"] -= 2 * mm
        c.setFillColor(HexColor(VERDE))
        c.setFont("Helvetica-Bold", 11)
        c.drawString(sx, st["y"], t)
        st["y"] -= 6 * mm

    def paragrafo(t: str, *, font="Helvetica", dim=8.5, colore=GRIGIO):
        for linea in _a_capo(c, t, font, dim, dx - sx):
            spazio(5)
            c.setFillColor(HexColor(colore))
            c.setFont(font, dim)
            c.drawString(sx, st["y"], linea)
            st["y"] -= 4.2 * mm

    def tabella(colonne: list[tuple[str, float]], righe: list[tuple[list[str], str]]):
        """``colonne``: (titolo, larghezza in mm); ``righe``: (celle, colore dell'ultima cella)."""
        xs = [sx]
        for _, w in colonne:
            xs.append(xs[-1] + w * mm)

        def testata():
            spazio(12)
            c.setFillColor(HexColor(VERDE_CHIARO))
            c.rect(sx, st["y"] - 2 * mm, dx - sx, 6 * mm, stroke=0, fill=1)
            c.setFillColor(HexColor(INCHIOSTRO))
            c.setFont("Helvetica-Bold", 8)
            for x, (t, _) in zip(xs, colonne):
                c.drawString(x + 1 * mm, st["y"], t)
            st["y"] -= 7 * mm
        testata()
        for celle, colore in righe:
            linee = [_a_capo(c, str(t if t not in (None, "") else "—"), "Helvetica", 7.5, colonne[i][1] * mm - 2 * mm)[:5] or ["—"]
                     for i, t in enumerate(celle)]
            h = max(len(x) for x in linee)
            if st["y"] - (h * 3.4 + 2) * mm < 16 * mm:
                nuova_pagina()
                testata()
            c.setFont("Helvetica", 7.5)
            for i, ll in enumerate(linee):
                c.setFillColor(HexColor(colore if i == len(linee) - 1 else INCHIOSTRO))
                for k, linea in enumerate(ll):
                    c.drawString(xs[i] + 1 * mm, st["y"] - k * 3.4 * mm, linea)
            st["y"] -= h * 3.4 * mm + 1 * mm
            c.setStrokeColor(HexColor("#D9DEDC"))
            c.setLineWidth(0.3)
            c.line(sx, st["y"] + 2.2 * mm, dx, st["y"] + 2.2 * mm)
        st["y"] -= 2 * mm

    r = q["riepilogo"]
    nuova_pagina(prima=True)

    # ---------------------------------------------------------------- 1. Esito
    titolo("1. Esito")
    c.setFillColor(HexColor({"quadra": VERDE, "non_quadra": ROSSO}.get(q["esito"], OCRA)))
    c.setFont("Helvetica-Bold", 13)
    c.drawString(sx, st["y"], ESITI.get(q["esito"], q["esito"]))
    st["y"] -= 6.5 * mm
    paragrafo(f"{r['confronti']} confronti eseguiti: {r['quadra']} quadrano, {r['arrotondamento']} con differenza di arrotondamento, "
              f"{r['sostanziale']} con differenza sostanziale. Punti aperti: {r['punti_aperti']}. Non verificati: {r['non_verificato']}.",
              colore=INCHIOSTRO, dim=9)
    n = q["riscontri"]
    paragrafo(f"Stampato il {oggi.strftime('%d/%m/%Y')} – revisione {q['revisione']} della pratica – riscontri documentali: "
              f"{n['confermato']} confermati, {n['proposto']} proposti da confermare – soglia dell'arrotondamento: "
              f"{_euro_it(q['soglia_centesimi'])} per ogni importo arrotondato.")
    paragrafo("Che cosa dice questo prospetto: i dati della pratica coincidono, o no, con i fatti letti nei documenti e "
              "confermati dal professionista. Non ricalcola le imposte e non corregge nulla. I totali del quadro EE sono "
              "calcolati dal programma dagli stessi righi: quel confronto verifica la somma, non i valori. Documento di lavoro "
              "dello studio: non fa parte della dichiarazione.")

    # ---------------------------------------------------------------- 2. Quadrature eseguite
    titolo("2. Quadrature eseguite")
    if not q["confronti"]:
        paragrafo("Nessun confronto eseguito: la pratica non ha riscontri documentali confermati.")
    else:
        colori = {"quadra": INCHIOSTRO, "arrotondamento": OCRA, "sostanziale": ROSSO}
        tabella([("Rigo", 60), ("Documento e pagina", 44), ("Valore documento", 32), ("Valore atteso", 24), ("Dichiarato", 30),
                 ("Differenza", 20), ("Esito", 59)],
                [([rigo(v), documento(v), v.get("valore_documento"), v.get("valore_atteso"), v.get("valore_dichiarato"),
                   v.get("differenza"), ESITI_VOCE[v["esito"]] + " – " + v["messaggio"]],
                  colori[v["esito"]]) for v in q["confronti"]])

    # ---------------------------------------------------------------- 3. Punti aperti
    titolo("3. Punti aperti")
    if not q["punti_aperti"]:
        paragrafo("Nessun punto aperto.")
    else:
        tabella([("Punto", 58), ("Rigo", 58), ("Documento e pagina", 44), ("Che cosa risulta", 109)],
                [([v.get("descrizione") or v["codice"], rigo(v), documento(v), v["messaggio"]],
                  ROSSO if v["esito"] == "sostanziale" else OCRA) for v in q["punti_aperti"]])

    # ---------------------------------------------------------------- 4. Non verificato
    titolo("4. Cosa non è stato possibile verificare")
    if not q["non_verificato"]:
        paragrafo("Tutti i righi dei quadri compilati hanno un riscontro documentale confermato.")
    else:
        tabella([("Rigo", 80), ("Motivo", 62), ("Dettaglio", 127)],
                [([rigo(v), v.get("descrizione") or v["codice"], v["messaggio"]], GRIGIO) for v in q["non_verificato"]])

    spazio(22)
    st["y"] -= 8 * mm
    c.setFillColor(HexColor(INCHIOSTRO))
    c.setFont("Helvetica", 9)
    c.drawString(sx, st["y"], "Verificato da ______________________________   il ______________   firma ______________________________")
    piede()
    c.showPage()
    c.save()
    return out.getvalue()
