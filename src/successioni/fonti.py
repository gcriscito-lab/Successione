"""Fonte del dato: ogni dato della pratica puo' rimandare al documento e alla pagina da cui viene.

Tutto cio' che sta qui e' FUORI dalla dichiarazione: documenti di lavoro (allegati con ``uso='lavoro'``), testo per pagina
(tabella ``documenti_pagine``) e registro delle fonti (tabella ``fonti``) non fanno parte del JSON della pratica, quindi non
entrano nel file XML, nell'impronta dichiarativa ne' nelle revisioni (``tests/test_fonti_invarianza.py``).

Indirizzo di un dato (``percorso``), nella stessa forma dei rilievi e di «Vai al dato»:
- ``beni[b_xxx].valore``: un campo di una riga;
- ``beni[b_xxx]``: la riga intera (fonte di riga: vale per i campi della riga che non hanno una fonte propria);
- ``opzioni.telematico.dichiarazione.stato_civile``: un dato delle opzioni (i tratti ``nome[chiave]`` sono ammessi).

Stati salvati di una fonte: proposta, confermata, rifiutata, superata. «Da riconfermare» NON e' salvato: una fonte confermata
lo diventa quando il valore attuale del dato e' diverso da quello che aveva alla conferma (qualunque strada l'abbia cambiato:
modifica, griglia delle quote, visura, ripristino di una revisione) e torna confermata se il valore torna quello.

Chi puo' fare che cosa: Claude (canale ``mcp``) puo' solo proporre; conferma e rifiuto sono del professionista
nell'interfaccia. Il programma non estrae dati dai documenti: conserva e mostra le fonti.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid

from . import quadri as Q
from . import schema as S
from . import valori as V
from .errori import DatiNonValidi, NonTrovato, ora

MAX_ESTRATTO = 300
COLLEZIONI_CON_FONTE = ("persone", "beni", "devoluzioni", "passivita")
#: campi che non sono fatti letti in un documento: classificazioni del programma e dati interni
CAMPI_ESCLUSI = {("persone", "ruolo"), ("beni", "tipo"), ("beni", "data_visura"), ("beni", "sistema_tavolare")}
_RE_RIGA = re.compile(r"^(persone|beni|devoluzioni|passivita|documenti_ref)\[([a-z0-9_]+)\](?:\.([a-z0-9_]+))?$")
_RE_TRATTO = re.compile(r"^([^\[\].]+)(?:\[([^\[\]]+)\])?$")
STATI_APERTI = ("proposta", "da_riconfermare")


def impronta_valore(v) -> str:
    return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def risolvi(dati: dict, percorso: str) -> tuple[bool, object]:
    """(esiste?, valore) del dato indicato da ``percorso`` nei dati della pratica."""
    if not isinstance(percorso, str):
        return False, None
    m = _RE_RIGA.match(percorso)
    if m:
        coll, eid, campo = m.groups()
        riga = next((e for e in dati.get(coll, []) if e.get("id") == eid), None)
        if riga is None:
            return False, None
        if campo is None:
            return True, {k: v for k, v in riga.items() if k != "_origine"}
        return (True, riga[campo]) if campo in riga else (False, None)
    if not percorso.startswith("opzioni."):
        return False, None
    nodo: object = dati
    for tratto in percorso.split("."):
        mt = _RE_TRATTO.match(tratto)
        if not mt:
            return False, None
        for chiave in filter(lambda x: x is not None, mt.groups()):
            if not isinstance(nodo, dict) or chiave not in nodo:
                return False, None
            nodo = nodo[chiave]
    return True, nodo


def riga_di(percorso: str) -> str | None:
    """``beni[b_x].valore`` -> ``beni[b_x]``; None se il percorso non e' di una riga."""
    m = _RE_RIGA.match(percorso or "")
    return f"{m.group(1)}[{m.group(2)}]" if m else None


def campi_dichiarati(dati: dict) -> list[dict]:
    """I dati che contano per «senza fonte»: campi valorizzati delle righe dei quadri attivi. Esclusi identificativi,
    riferimenti ad altre righe, campi calcolati dal programma, stati del dato (assente, non applicabile...) e i campi di
    ``CAMPI_ESCLUSI``. I dati di ``opzioni`` possono ricevere una fonte ma non entrano in questo conteggio."""
    att = Q.attivi(dati)
    out = []
    for coll in COLLEZIONI_CON_FONTE:
        tipi = S.COLLEZIONI[coll]
        for e in dati.get(coll, []):
            quadro = Q.quadro_di(coll, e)
            if quadro not in att:
                continue
            origini = e.get("_origine") or {}
            for k, v in e.items():
                if k in ("id", "_origine") or (coll, k) in CAMPI_ESCLUSI or tipi.get(k, "").startswith("ref:"):
                    continue
                if origini.get(k) == "calcolato" or V.e_stato(v) or v in (None, ""):
                    continue
                out.append({"percorso": f"{coll}[{e['id']}].{k}", "riga": f"{coll}[{e['id']}]", "coll": coll, "id": e["id"],
                            "campo": k, "quadro": quadro, "valore": v})
    return out


def _testo_valore(v) -> str:
    if isinstance(v, dict) and {"num", "den"} <= set(v):
        return f"{v['num']}/{v['den']}"
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False, sort_keys=True)
    return str(v)


def _norm(t: str) -> str:
    return "".join(str(t).split()).casefold()


def etichetta_riga(dati: dict, riga: str) -> str:
    """Nome leggibile di una riga (per i Controlli e il prospetto)."""
    m = _RE_RIGA.match(riga)
    if not m:
        return riga
    coll, eid, _ = m.groups()
    e = next((x for x in dati.get(coll, []) if x.get("id") == eid), None)
    if e is None:
        return "riga eliminata"

    def persona(p):
        return " ".join(str(p.get(k) or "") for k in ("cognome", "nome")).strip() or "soggetto senza nome"

    def bene(b):
        cat = " ".join(f"{n} {b[k]}" for k, n in (("foglio", "fg."), ("particella", "part."), ("subalterno", "sub.")) if b.get(k))
        return " — ".join(x for x in (str(b.get("descrizione") or b.get("indirizzo") or b.get("comune") or "").strip(), cat) if x) or "bene"
    if coll == "persone":
        return persona(e)
    if coll == "beni":
        return bene(e)
    if coll == "passivita":
        return str(e.get("descrizione") or "passività")
    if coll == "devoluzioni":
        b = next((x for x in dati.get("beni", []) if x.get("id") == e.get("bene_id")), None)
        p = next((x for x in dati.get("persone", []) if x.get("id") == e.get("persona_id")), None)
        return f"{bene(b) if b else 'bene'} → {persona(p) if p else 'soggetto'}"
    return riga


class FontiMixin:
    # ------------------------------------------------------------------ documenti di lavoro e testo per pagina
    def _pagine(self, allegato_id: str) -> list[dict]:
        """Pagine del documento con il testo (lette una volta e conservate in ``documenti_pagine``)."""
        with self.arch.lettura() as c:
            righe = [dict(r) for r in c.execute(
                "SELECT pagina, testo, metodo FROM documenti_pagine WHERE allegato_id=? ORDER BY pagina", (allegato_id,))]
        if righe:
            return righe
        r = self._riga_allegato(allegato_id)
        f = self.arch.base / r["percorso"]
        if not f.is_file():
            raise NonTrovato("file del documento assente dal deposito", allegato_id=allegato_id)
        from .documenti import testo as T
        pagine = T.estrai(f)
        if pagine:
            t = ora()
            with self.arch.transazione() as c:
                if c.execute("SELECT 1 FROM allegati WHERE id=?", (allegato_id,)).fetchone():
                    c.executemany("INSERT OR IGNORE INTO documenti_pagine VALUES(?,?,?,?,?)",
                                  [(allegato_id, p["pagina"], p["testo"], p["metodo"], t) for p in pagine])
        return pagine

    @staticmethod
    def _sintesi_testo(pagine: list[dict]) -> dict:
        con = sum(1 for p in pagine if p["metodo"] != "nessuno")
        stato = "non_leggibile" if not pagine else "disponibile" if con == len(pagine) else "parziale" if con else "assente"
        return {"pagine": len(pagine), "pagine_con_testo": con, "stato": stato,
                "ocr": any(p["metodo"] == "ocr" for p in pagine)}

    def documenti_lavoro(self, pratica_id: str) -> list[dict]:
        """Documenti di lavoro della pratica (non si allegano alla dichiarazione e non entrano nel file XML), con lo stato
        del testo e il numero di dati che li citano come fonte."""
        self.leggi(pratica_id)
        with self.arch.lettura() as c:
            righe = [dict(r) for r in c.execute(
                "SELECT id, nome, bytes, sha256, ruolo, finalita, ts FROM allegati WHERE pratica_id=? AND uso='lavoro' ORDER BY ts",
                (pratica_id,))]
            citazioni = {r["allegato_id"]: r["n"] for r in c.execute(
                "SELECT allegato_id, COUNT(*) AS n FROM fonti WHERE pratica_id=? AND stato IN ('proposta','confermata') "
                "GROUP BY allegato_id", (pratica_id,))}
        for d in righe:
            d["testo"] = self._sintesi_testo(self._pagine(d["id"]))
            d["fonti"] = citazioni.get(d["id"], 0)
        return righe

    def imposta_uso_allegato(self, allegato_id: str, uso: str, *, canale: str = "gui") -> dict:
        """Cambia l'uso di un documento: ``lavoro`` (fuori dalla dichiarazione) o ``eg`` (da allegare). Un documento citato
        da un rigo del quadro EG non puo' diventare di lavoro."""
        if uso not in self.USI_ALLEGATO:
            raise DatiNonValidi("uso del documento non ammesso", ammessi=list(self.USI_ALLEGATO))
        r = self._riga_allegato(allegato_id)
        with self.arch.transazione() as c:
            if uso == "lavoro":
                usi = self._usi_in(c, allegato_id, r["pratica_id"])
                if usi:
                    raise DatiNonValidi("il documento e' usato nel quadro EG: togli prima il rigo", allegato_id=allegato_id,
                                        righi=[u["id"] for u in usi])
            c.execute("UPDATE allegati SET uso=?, tipo_eg=CASE WHEN ?='lavoro' THEN NULL ELSE tipo_eg END WHERE id=? OR origine_id=?",
                      (uso, uso, allegato_id, allegato_id))
        return {"allegato_id": allegato_id, "uso": uso}

    def testo_documento(self, allegato_id: str) -> dict:
        """Stato del testo di un documento, pagina per pagina (senza il testo), e disponibilita' dell'OCR."""
        from .documenti import testo as T
        r = self._riga_allegato(allegato_id)
        pagine = self._pagine(allegato_id)
        ocr = T.stato_ocr()
        out = {"allegato_id": allegato_id, "nome": r["nome"], "uso": r["uso"], **self._sintesi_testo(pagine),
               "pagine_dettaglio": [{"pagina": p["pagina"], "metodo": p["metodo"], "caratteri": len(p["testo"])} for p in pagine],
               "ocr_disponibile": ocr["disponibile"], "tipo": T.tipo_file(self.arch.base / r["percorso"])}
        if out["stato"] in ("assente", "parziale"):
            out["avviso"] = ("alcune pagine non hanno testo (scansione o foto): " +
                             ("usa «Leggi il testo (OCR)» nell'interfaccia" if ocr["disponibile"] else
                              "l'OCR non e' installato; il documento resta consultabile e citabile indicando pagina ed estratto a mano"))
        elif out["stato"] == "non_leggibile":
            out["avviso"] = "il file non e' un PDF ne' un'immagine leggibile: resta conservato, senza testo"
        return out

    def testo_pagina(self, allegato_id: str, pagina: int) -> dict:
        """Testo di una pagina di un documento della pratica. ``metodo``: testo (dal PDF), ocr, nessuno (pagina senza testo)."""
        r = self._riga_allegato(allegato_id)
        pagine = self._pagine(allegato_id)
        p = next((x for x in pagine if x["pagina"] == pagina), None)
        if p is None:
            raise NonTrovato(f"il documento ha {len(pagine)} pagine: la pagina {pagina} non esiste", allegato_id=allegato_id,
                             pagine=len(pagine))
        out = {"allegato_id": allegato_id, "pratica_id": r["pratica_id"], "nome": r["nome"], "pagina": pagina,
               "pagine": len(pagine), "metodo": p["metodo"], "testo": p["testo"]}
        if p["metodo"] == "nessuno":
            out["avviso"] = "testo non disponibile per questa pagina (scansione o foto senza OCR)"
        return out

    def leggi_testo_ocr(self, allegato_id: str) -> dict:
        """Legge con l'OCR (Tesseract, facoltativo) le pagine senza testo. Solo dall'interfaccia: puo' durare."""
        from .documenti import testo as T
        r = self._riga_allegato(allegato_id)
        pagine = self._pagine(allegato_id)
        mancanti = [p["pagina"] for p in pagine if p["metodo"] == "nessuno"]
        if not mancanti:
            return {**self.testo_documento(allegato_id), "lette": 0}
        try:
            letti = T.ocr(self.arch.base / r["percorso"], mancanti)
        except T.OcrNonDisponibile as e:
            raise DatiNonValidi(f"OCR non disponibile: {e}", allegato_id=allegato_id) from None
        letti = {n: t for n, t in letti.items() if len("".join(t.split())) >= T.MINIMO_TESTO}
        t = ora()
        with self.arch.transazione() as c:
            c.executemany("UPDATE documenti_pagine SET testo=?, metodo='ocr', ts=? WHERE allegato_id=? AND pagina=? AND metodo='nessuno'",
                          [(testo, t, allegato_id, n) for n, testo in letti.items()])
            # l'estratto delle fonti gia' registrate su quelle pagine ora si puo' cercare nel testo
            for f in c.execute("SELECT id, pagina, estratto FROM fonti WHERE allegato_id=?", (allegato_id,)).fetchall():
                if f["pagina"] in letti:
                    c.execute("UPDATE fonti SET estratto_trovato=? WHERE id=?",
                              (1 if _norm(f["estratto"]) in _norm(letti[f["pagina"]]) else 0, f["id"]))
        return {**self.testo_documento(allegato_id), "lette": len(letti)}

    def immagine_pagina(self, allegato_id: str, pagina: int) -> bytes:
        """PNG di una pagina di un documento che non e' un PDF (TIFF, JPG, PNG), per l'interfaccia."""
        from .documenti import testo as T
        r = self._riga_allegato(allegato_id)
        f = self.arch.base / r["percorso"]
        if not f.is_file() or T.tipo_file(f) != "immagine":
            raise NonTrovato("immagine della pagina non disponibile", allegato_id=allegato_id)
        try:
            return T.png_pagina(f, int(pagina))
        except (EOFError, OSError, ValueError):
            raise NonTrovato("pagina inesistente", allegato_id=allegato_id, pagina=pagina) from None

    # ------------------------------------------------------------------ registro delle fonti: lettura
    def fonti_pratica(self, pratica_id: str, stato: str | None = None, quadro: str | None = None) -> dict:
        """Registro delle fonti della pratica e stato di ogni dato: confermata, da_riconfermare, proposta, senza_fonte.
        ``stato`` e ``quadro`` filtrano l'elenco ``fonti`` (il riepilogo resta dell'intera pratica)."""
        p = self.leggi(pratica_id)
        dati = p["dati"]
        with self.arch.lettura() as c:
            righe = [dict(r) for r in c.execute(
                "SELECT f.*, a.nome AS documento FROM fonti f JOIN allegati a ON a.id=f.allegato_id "
                "WHERE f.pratica_id=? ORDER BY f.rowid", (pratica_id,))]
        per_percorso: dict[str, list[dict]] = {}
        fonti = []
        for f in righe:
            esiste, val = risolvi(dati, f["percorso"])
            eff = f["stato"]
            if f["stato"] in ("proposta", "confermata") and not esiste:
                eff = "riga_eliminata"
            elif f["stato"] == "confermata" and impronta_valore(val) != f["valore_impronta"]:
                eff = "da_riconfermare"
            riga = riga_di(f["percorso"])
            voce = {"id": f["id"], "percorso": f["percorso"], "riga": riga, "di_riga": riga == f["percorso"],
                    "quadro": Q.quadro_per_percorso(dati, f["percorso"]) if riga else "AN",
                    "allegato_id": f["allegato_id"], "documento": f["documento"], "pagina": f["pagina"],
                    "estratto": f["estratto"],
                    "estratto_trovato": None if f["estratto_trovato"] is None else bool(f["estratto_trovato"]),
                    "autore": f["autore"], "canale": f["canale"], "creata": f["creata"], "stato": eff,
                    "stato_salvato": f["stato"], "valore_alla_conferma": f["valore"],
                    "valore_attuale": _testo_valore(val) if esiste else None,
                    "confermata_da": f["confermata_da"], "confermata_il": f["confermata_il"]}
            fonti.append(voce)
            if eff in ("proposta", "confermata", "da_riconfermare"):
                per_percorso.setdefault(f["percorso"], []).append(voce)

        def stato_di(percorso: str) -> str | None:
            stati = {v["stato"] for v in per_percorso.get(percorso, [])}
            return next((s for s in ("confermata", "da_riconfermare", "proposta") if s in stati), None)
        campi, per_quadro, senza = {}, {}, []
        conteggio = {"dati": 0, "confermata": 0, "da_riconfermare": 0, "proposta": 0, "senza_fonte": 0}
        for cd in campi_dichiarati(dati):
            proprio = stato_di(cd["percorso"])
            di_riga = proprio is None
            st = proprio or stato_di(cd["riga"]) or "senza_fonte"
            campi[cd["percorso"]] = {"stato": st, "di_riga": di_riga and st != "senza_fonte"}
            q = per_quadro.setdefault(cd["quadro"], {"dati": 0, "confermata": 0, "da_riconfermare": 0, "proposta": 0, "senza_fonte": 0})
            for cont in (conteggio, q):
                cont["dati"] += 1
                cont[st] += 1
            if st == "senza_fonte":
                senza.append(cd)
        # «Dati senza fonte» raggruppati per riga: una voce per rigo, con i campi mancanti
        gruppi: dict[str, dict] = {}
        from .etichette import etichetta as etichetta_campo
        for cd in senza:
            g = gruppi.setdefault(cd["riga"], {"riga": cd["riga"], "quadro": cd["quadro"], "percorso": cd["percorso"],
                                               "descrizione": etichetta_riga(dati, cd["riga"]), "campi": []})
            g["campi"].append({"percorso": cd["percorso"], "campo": cd["campo"],
                               "etichetta": etichetta_campo(cd["coll"], cd["campo"], cd["quadro"])})
        da_confermare = [{"fonte_id": v["id"], "percorso": v["percorso"], "quadro": v["quadro"], "stato": v["stato"],
                          "descrizione": etichetta_riga(dati, v["riga"]) if v["riga"] else v["percorso"],
                          "documento": v["documento"], "pagina": v["pagina"], "autore": v["autore"]}
                         for v in fonti if v["stato"] in STATI_APERTI]
        elenco = [v for v in fonti if (stato is None or v["stato"] == stato) and (quadro is None or v["quadro"] == quadro)]
        return {"pratica_id": pratica_id, "revisione": p["revisione"], "fonti": elenco, "campi": campi,
                "righe": {r: stato_di(r) for r in {v["riga"] for v in fonti if v["di_riga"]}},
                "riepilogo": conteggio, "per_quadro": per_quadro, "senza_fonte": list(gruppi.values()),
                "da_confermare": da_confermare,
                "ambito": "registro di lavoro dello studio: non fa parte della dichiarazione e non cambia il file"}

    def fonti_sintesi(self, pratica_id: str) -> dict:
        """Parte del registro che serve al pannello Controlli (``Servizio.quadri``)."""
        f = self.fonti_pratica(pratica_id)
        return {k: f[k] for k in ("riepilogo", "per_quadro", "senza_fonte", "da_confermare")}

    # ------------------------------------------------------------------ registro delle fonti: scrittura
    def _prepara_fonti(self, pratica_id: str, voci: list) -> list[dict]:
        """Controlli che non richiedono i dati della pratica (documento, pagina, estratto), PRIMA della transazione di
        scrittura: la lettura del testo delle pagine apre una propria transazione."""
        if not isinstance(voci, (list, tuple)):
            raise DatiNonValidi("fonti: attesa una lista di oggetti {percorso, allegato_id, pagina, estratto}")
        out = []
        for i, v in enumerate(voci):
            if not isinstance(v, dict):
                raise DatiNonValidi(f"fonte {i}: atteso un oggetto {{percorso, allegato_id, pagina, estratto}}")
            aid, pagina, estratto = v.get("allegato_id"), v.get("pagina"), v.get("estratto", "")
            if not isinstance(aid, str) or not aid:
                raise DatiNonValidi(f"fonte {i}: manca il documento (allegato_id)")
            if isinstance(pagina, bool) or not isinstance(pagina, int) or pagina < 1:
                raise DatiNonValidi(f"fonte {i}: la pagina deve essere un numero intero da 1 in su")
            if not isinstance(estratto, str):
                raise DatiNonValidi(f"fonte {i}: l'estratto deve essere un testo")
            estratto = " ".join(estratto.split())
            if len(estratto) > MAX_ESTRATTO:
                raise DatiNonValidi(f"fonte {i}: estratto troppo lungo (massimo {MAX_ESTRATTO} caratteri): riporta solo le "
                                    "parole che contengono il dato")
            r = self._riga_allegato(aid)
            if r["pratica_id"] != pratica_id:
                raise DatiNonValidi(f"fonte {i}: il documento appartiene a un'altra pratica", allegato_id=aid)
            pagine = self._pagine(aid)
            if pagine and pagina > len(pagine):
                raise DatiNonValidi(f"fonte {i}: il documento «{r['nome']}» ha {len(pagine)} pagine: la pagina {pagina} non esiste",
                                    allegato_id=aid, pagine=len(pagine))
            pg = next((x for x in pagine if x["pagina"] == pagina), None)
            trovato = None
            if pg is not None and pg["metodo"] != "nessuno" and estratto:
                trovato = 1 if _norm(estratto) in _norm(pg["testo"]) else 0
            out.append({**v, "allegato_id": aid, "pagina": pagina, "estratto": estratto, "estratto_trovato": trovato})
        return out

    @staticmethod
    def _supera_precedenti(c, pratica_id: str, percorso: str, impronta: str, tranne: str) -> None:
        """Le fonti confermate dello stesso dato con un valore diverso da quello appena confermato diventano «superate»."""
        c.execute("UPDATE fonti SET stato='superata' WHERE pratica_id=? AND percorso=? AND stato='confermata' "
                  "AND valore_impronta<>? AND id<>?", (pratica_id, percorso, impronta, tranne))

    def _scrivi_fonti(self, c, pratica_id: str, dati: dict, voci: list[dict], autore: str, canale: str) -> list[dict]:
        """Registra le fonti (gia' passate da ``_prepara_fonti``) nella transazione ``c``. Da Claude (``mcp``) nascono
        «proposta»; dall'interfaccia nascono «confermata» (le inserisce il professionista)."""
        out = []
        for i, v in enumerate(voci):
            percorso = v.get("percorso")
            esiste, val = risolvi(dati, percorso)
            if not esiste:
                raise DatiNonValidi(f"fonte {i}: il dato «{percorso}» non esiste nella pratica o non e' valorizzato: una fonte si "
                                    "collega a un dato presente (per esempio beni[b_xxx].valore, oppure beni[b_xxx] per la riga intera)",
                                    percorso=percorso)
            if not c.execute("SELECT 1 FROM allegati WHERE id=? AND pratica_id=?", (v["allegato_id"], pratica_id)).fetchone():
                raise NonTrovato(f"fonte {i}: documento inesistente (eliminato nel frattempo)", allegato_id=v["allegato_id"])
            fid, t = "fo_" + uuid.uuid4().hex[:12], ora()
            confermata = canale != "mcp"
            impr = impronta_valore(val)
            c.execute("INSERT INTO fonti VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (fid, pratica_id, percorso, v["allegato_id"], v["pagina"], v["estratto"], v["estratto_trovato"],
                       autore, canale, t, "confermata" if confermata else "proposta",
                       _testo_valore(val) if confermata else None, impr if confermata else None,
                       autore if confermata else None, t if confermata else None))
            if confermata:
                self._supera_precedenti(c, pratica_id, percorso, impr, fid)
            out.append({"fonte_id": fid, "percorso": percorso, "stato": "confermata" if confermata else "proposta",
                        "estratto_trovato": None if v["estratto_trovato"] is None else bool(v["estratto_trovato"])})
        return out

    def proponi_fonti(self, pratica_id: str, fonti: list, *, chiave: str | None = None, autore: str = "utente",
                      canale: str = "gui") -> dict:
        """Collega una fonte (documento, pagina, estratto) a uno o piu' dati GIA' presenti, senza modificarli. La pratica
        non cambia: stessa revisione, stesso file. Per indicare la fonte insieme a una modifica usare ``aggiorna`` con la
        chiave ``fonti`` nell'operazione."""
        self._canale(canale)
        voci = self._prepara_fonti(pratica_id, fonti)
        if not voci:
            raise DatiNonValidi("nessuna fonte indicata")
        impr = hashlib.sha256(json.dumps({"p": pratica_id, "f": fonti}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.arch.transazione() as c:
            if chiave:
                prec = self._richiesta(c, chiave, "proponi_fonti", impr)
                if prec is not None:
                    return {**prec, "ripetuta": True}
            p = c.execute("SELECT dati, revisione FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            registrate = self._scrivi_fonti(c, pratica_id, json.loads(p["dati"]), voci, autore, canale)
            risp = {"pratica_id": pratica_id, "revisione": p["revisione"], "fonti": registrate,
                    "nota": ("fonti proposte: le conferma il professionista nell'interfaccia" if canale == "mcp" else None)}
            if chiave:
                c.execute("INSERT INTO richieste VALUES(?,?,?,?,?,?)",
                          (chiave, pratica_id, "proponi_fonti", impr, json.dumps(risp), ora()))
            return risp

    @staticmethod
    def _solo_professionista(canale: str) -> None:
        if canale == "mcp":
            raise DatiNonValidi("conferma e rifiuto delle fonti sono riservati al professionista, nell'interfaccia del programma")

    def _cambia_stato_fonti(self, pratica_id: str, ids: list, nuovo: str, autore: str, canale: str) -> dict:
        self._canale(canale)
        self._solo_professionista(canale)
        if not isinstance(ids, (list, tuple)) or not ids or not all(isinstance(x, str) for x in ids):
            raise DatiNonValidi("indicare almeno una fonte")
        fatte, saltate = [], []
        with self.arch.transazione() as c:
            p = c.execute("SELECT dati FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            dati = json.loads(p["dati"])
            for fid in ids:
                f = c.execute("SELECT * FROM fonti WHERE id=? AND pratica_id=?", (fid, pratica_id)).fetchone()
                if f is None:
                    raise NonTrovato("fonte inesistente", fonte_id=fid)
                if f["stato"] not in ("proposta", "confermata"):
                    saltate.append({"fonte_id": fid, "motivo": f"fonte gia' {f['stato']}"})
                    continue
                if nuovo == "rifiutata":
                    c.execute("UPDATE fonti SET stato='rifiutata' WHERE id=?", (fid,))
                    fatte.append(fid)
                    continue
                esiste, val = risolvi(dati, f["percorso"])
                if not esiste:
                    saltate.append({"fonte_id": fid, "motivo": "il dato non c'e' piu' nella pratica"})
                    continue
                impr, t = impronta_valore(val), ora()
                c.execute("UPDATE fonti SET stato='confermata', valore=?, valore_impronta=?, confermata_da=?, confermata_il=? WHERE id=?",
                          (_testo_valore(val), impr, autore, t, fid))
                self._supera_precedenti(c, pratica_id, f["percorso"], impr, fid)
                fatte.append(fid)
        return {"pratica_id": pratica_id, "stato": nuovo, "fonti": fatte, "saltate": saltate}

    def conferma_fonti(self, pratica_id: str, ids: list, *, autore: str = "utente", canale: str = "gui") -> dict:
        """Il professionista conferma le fonti indicate (proposte o da riconfermare) per il valore attuale del dato."""
        return self._cambia_stato_fonti(pratica_id, ids, "confermata", autore, canale)

    def rifiuta_fonti(self, pratica_id: str, ids: list, *, autore: str = "utente", canale: str = "gui") -> dict:
        """Il professionista rifiuta le fonti indicate: restano nel registro come «rifiutata» e non contano piu'."""
        return self._cambia_stato_fonti(pratica_id, ids, "rifiutata", autore, canale)

    def conferma_fonti_quadro(self, pratica_id: str, quadro: str, *, autore: str = "utente", canale: str = "gui") -> dict:
        """Conferma di gruppo: tutte le fonti proposte o da riconfermare dei dati di un quadro."""
        self._solo_professionista(canale)
        ids = [v["id"] for v in self.fonti_pratica(pratica_id)["fonti"] if v["quadro"] == quadro and v["stato"] in STATI_APERTI]
        if not ids:
            return {"pratica_id": pratica_id, "stato": "confermata", "fonti": [], "saltate": [], "quadro": quadro}
        return {**self.conferma_fonti(pratica_id, ids, autore=autore, canale=canale), "quadro": quadro}

    def prospetto_fonti(self, pratica_id: str) -> dict:
        """Dati del prospetto «Dati e fonti» (il PDF e' in ``prospetto_fonti.prospetto_pdf``)."""
        from .prospetto_fonti import prospetto
        return prospetto(self, pratica_id)

    # ------------------------------------------------------------------ blocco facoltativo della generazione del file
    def fonti_mancanti_per_il_file(self, pratica_id: str) -> list[dict]:
        """Voci per «Da sistemare» quando la preferenza ``fonti_bloccano`` e' accesa (spenta di partenza): dati senza fonte
        confermata. Vuoto se la preferenza e' spenta."""
        from . import impostazioni
        if not impostazioni.preferenze(self.arch.base).get("fonti_bloccano"):
            return []
        f = self.fonti_pratica(pratica_id)
        out = []
        r = f["riepilogo"]
        if r["senza_fonte"]:
            primo = f["senza_fonte"][0]
            out.append({"codice": "DATI_SENZA_FONTE", "percorso": primo["percorso"], "quadro": primo["quadro"],
                        "messaggio": f"{r['senza_fonte']} dati senza fonte: collega a ciascuno il documento da cui viene "
                                     "(blocco scelto nelle Impostazioni)"})
        if f["da_confermare"]:
            primo = f["da_confermare"][0]
            out.append({"codice": "FONTI_DA_CONFERMARE", "percorso": primo["percorso"], "quadro": primo["quadro"],
                        "messaggio": f"{len(f['da_confermare'])} fonti da confermare (blocco scelto nelle Impostazioni)"})
        return out
