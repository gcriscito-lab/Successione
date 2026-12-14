"""Registro dei riscontri documentali e quadratura, nel Servizio (stessi metodi per interfaccia e MCP).

Un riscontro e' un fatto letto in un documento della pratica (saldo di un rapporto, intestazione di un immobile, eredi...),
con documento, pagina ed estratto, collegato ai righi che lo dichiarano. Sta nella tabella ``riscontri``, FUORI dalla
dichiarazione: non entra nel JSON della pratica, nel file XML, nell'impronta dichiarativa ne' nelle revisioni
(``tests/test_quadratura_invarianza.py``).

Stati: proposto, confermato, rifiutato, superato. Claude (canale ``mcp``) puo' solo proporre; conferma, rifiuto, correzione
e collegamento ai righi sono del professionista nell'interfaccia. Nei confronti (``quadratura.confronta``) entrano solo i
riscontri confermati. Il programma non estrae dati dai documenti e non corregge la pratica.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid

from . import fonti as FT
from . import quadratura as Q
from . import quadri as QD
from . import valori as V
from .errori import DatiNonValidi, NonTrovato, ora

STATI = ("proposto", "confermato", "rifiutato", "superato")
_RE_RIGA = re.compile(r"^(beni|passivita)\[([a-z0-9_]+)\]$")
_RE_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_TESTO = 200


def _valore(kind: str, v, dove: str):
    """Valore di un campo del riscontro, controllato e in forma normale (importi stringa decimale, quote {num, den})."""
    if kind == "importo":
        try:
            d = V.parse_importo(v)
        except V.ValoreNonValido as e:
            raise DatiNonValidi(f"{dove}: {e}") from None
        if d < 0:
            raise DatiNonValidi(f"{dove}: importo negativo non ammesso (un saldo passivo si registra come passività)")
        return str(v).strip()
    if kind == "quota":
        try:
            f = V.parse_quota(v)
        except V.ValoreNonValido as e:
            raise DatiNonValidi(f"{dove}: {e}") from None
        if f <= 0:
            raise DatiNonValidi(f"{dove}: la quota deve essere maggiore di zero")
        return {"num": f.numerator, "den": f.denominator}
    if kind == "data":
        from datetime import date
        try:
            if not isinstance(v, str) or not _RE_DATA.match(v):
                raise ValueError
            date.fromisoformat(v)
        except ValueError:
            raise DatiNonValidi(f"{dove}: data non valida, indicarla come aaaa-mm-gg (esempio 2025-03-10)") from None
        return v
    if not isinstance(v, str) or not v.strip():
        raise DatiNonValidi(f"{dove}: atteso un testo")
    v = " ".join(v.split())
    if len(v) > MAX_TESTO:
        raise DatiNonValidi(f"{dove}: testo troppo lungo (massimo {MAX_TESTO} caratteri)")
    return v


def _elenco(v, campi: dict, dove: str, serve: tuple, nome: str) -> list[dict]:
    if not isinstance(v, list) or not v:
        raise DatiNonValidi(f"{dove}: indicare almeno una voce in «{nome}»")
    out = []
    for j, x in enumerate(v):
        if not isinstance(x, dict):
            raise DatiNonValidi(f"{dove}: «{nome}» voce {j + 1}: atteso un oggetto con {', '.join(campi)}")
        sconosciuti = sorted(set(x) - set(campi))
        if sconosciuti:
            raise DatiNonValidi(f"{dove}: «{nome}» voce {j + 1}: campo non previsto «{sconosciuti[0]}»", ammessi=list(campi))
        riga = {k: _valore(campi[k], x[k], f"{dove}: «{nome}» voce {j + 1}, {k}") for k in campi if x.get(k) not in (None, "")}
        if not any(k in riga for k in serve):
            raise DatiNonValidi(f"{dove}: «{nome}» voce {j + 1}: indicare {' o '.join(serve)}")
        out.append(riga)
    return out


def valida_contenuto(tipo: str, contenuto, dove: str) -> dict:
    """Campi del fatto secondo il tipo (``quadratura.TIPI``): solo campi previsti, obbligatori presenti, valori validi."""
    spec = Q.TIPI.get(tipo)
    if spec is None:
        raise DatiNonValidi(f"{dove}: tipo di riscontro non ammesso «{tipo}»", ammessi=list(Q.TIPI))
    if not isinstance(contenuto, dict):
        raise DatiNonValidi(f"{dove}: «contenuto» deve essere un oggetto con i campi del tipo {tipo}", campi=list(spec["campi"]))
    sconosciuti = sorted(set(contenuto) - set(spec["campi"]))
    if sconosciuti:
        raise DatiNonValidi(f"{dove}: campo non previsto per il tipo {tipo}: «{sconosciuti[0]}»", ammessi=list(spec["campi"]))
    out = {}
    for k, kind in spec["campi"].items():
        v = contenuto.get(k)
        if v in (None, "") and not (kind in ("persone", "intestatari") and k in contenuto):
            continue
        if kind == "persone":
            out[k] = _elenco(v, Q.CAMPI_PERSONA, dove, ("cognome",), k)
        elif kind == "intestatari":
            out[k] = _elenco(v, Q.CAMPI_INTESTATARIO, dove, ("codice_fiscale", "nome"), k)
        else:
            out[k] = _valore(kind, v, f"{dove}: {k}")
    mancanti = [k for k in spec["obbligatori"] if k not in out]
    if mancanti:
        raise DatiNonValidi(f"{dove}: per il tipo {tipo} manca «{mancanti[0]}»", obbligatori=list(spec["obbligatori"]))
    if not out:
        raise DatiNonValidi(f"{dove}: indicare almeno un dato letto nel documento")
    return out


def valida_righe(tipo: str, righe, dati: dict, dove: str) -> list[str]:
    """Righi collegati: esistenti, del quadro giusto per il tipo, senza ripetizioni."""
    spec = Q.TIPI[tipo]
    if righe is None:
        righe = []
    if not isinstance(righe, list) or not all(isinstance(x, str) for x in righe):
        raise DatiNonValidi(f"{dove}: «righe» deve essere una lista di righi, per esempio [\"beni[b_xxx]\"]")
    righe = list(dict.fromkeys(righe))
    if righe and not spec["quadri"]:
        raise DatiNonValidi(f"{dove}: un riscontro di tipo {tipo} non si collega a un rigo (si confronta con il quadro EA o "
                            "con i dati del defunto)")
    if spec.get("un_solo_rigo") and len(righe) > 1:
        raise DatiNonValidi(f"{dove}: un riscontro di tipo {tipo} si collega a un solo rigo")
    for p in righe:
        m = _RE_RIGA.match(p)
        if not m:
            raise DatiNonValidi(f"{dove}: «{p}» non è un rigo di beni o passività (esempi: beni[b_xxx], passivita[ps_xxx])")
        coll, eid = m.groups()
        e = next((x for x in dati.get(coll, []) or [] if x.get("id") == eid), None)
        if e is None:
            raise DatiNonValidi(f"{dove}: il rigo «{p}» non esiste nella pratica", percorso=p)
        q = QD.quadro_di(coll, e)
        if q not in spec["quadri"]:
            raise DatiNonValidi(f"{dove}: il rigo «{p}» è del quadro {q}: un riscontro di tipo {tipo} si collega ai quadri "
                                f"{', '.join(spec['quadri'])}", percorso=p, quadro=q)
    return righe


class QuadraturaMixin:
    # ------------------------------------------------------------------------------------------------ registro
    def _righe_riscontri(self, pratica_id: str) -> tuple[dict, list[dict]]:
        """(pratica, righe del registro in ordine di inserimento) con contenuto e righe gia' letti dal JSON."""
        d = self.leggi(pratica_id)
        with self.arch.lettura() as c:
            righe = [dict(r) for r in c.execute(
                "SELECT r.*, a.nome AS documento FROM riscontri r LEFT JOIN allegati a ON a.id=r.allegato_id "
                "WHERE r.pratica_id=? ORDER BY r.creata, r.rowid", (pratica_id,))]
        for r in righe:
            r["contenuto"], r["righe"] = json.loads(r["contenuto"]), json.loads(r["righe"])
        return d, righe

    def riscontri_pratica(self, pratica_id: str, stato: str | None = None, tipo: str | None = None) -> dict:
        """Registro dei riscontri della pratica, con lo schema dei tipi (campi di ogni tipo e quadri a cui si collega)."""
        if stato is not None and stato not in STATI:
            raise DatiNonValidi("stato non ammesso", ammessi=list(STATI))
        if tipo is not None and tipo not in Q.TIPI:
            raise DatiNonValidi("tipo di riscontro non ammesso", ammessi=list(Q.TIPI))
        d, righe = self._righe_riscontri(pratica_id)
        dati = d["dati"]
        riepilogo = {s: sum(1 for r in righe if r["stato"] == s) for s in STATI}
        out = []
        for r in righe:
            if (stato and r["stato"] != stato) or (tipo and r["tipo"] != tipo):
                continue
            collegati = []
            for p in r["righe"]:
                esiste, _ = FT.risolvi(dati, p)
                collegati.append({"percorso": p, "quadro": QD.quadro_per_percorso(dati, p) if esiste else None, "esiste": esiste,
                                  "etichetta": FT.etichetta_riga(dati, p)})
            out.append({"id": r["id"], "tipo": r["tipo"], "etichetta_tipo": Q.TIPI.get(r["tipo"], {}).get("etichetta", r["tipo"]),
                        "stato": r["stato"], "contenuto": r["contenuto"], "righe": collegati,
                        "allegato_id": r["allegato_id"], "documento": r["documento"], "pagina": r["pagina"],
                        "estratto": r["estratto"],
                        "estratto_trovato": None if r["estratto_trovato"] is None else bool(r["estratto_trovato"]),
                        "autore": r["autore"], "canale": r["canale"], "creata": r["creata"],
                        "confermato_da": r["confermato_da"], "confermato_il": r["confermato_il"]})
        tipi = {t: {"etichetta": s["etichetta"], "campi": dict(s["campi"]), "obbligatori": list(s["obbligatori"]),
                    "quadri": list(s["quadri"]), "un_solo_rigo": bool(s.get("un_solo_rigo"))} for t, s in Q.TIPI.items()}
        return {"pratica_id": pratica_id, "revisione": d["revisione"], "riscontri": out, "riepilogo": riepilogo, "tipi": tipi,
                "campi_persona": dict(Q.CAMPI_PERSONA), "campi_intestatario": dict(Q.CAMPI_INTESTATARIO)}

    @staticmethod
    def _solo_professionista_riscontri(canale: str) -> None:
        if canale == "mcp":
            raise DatiNonValidi("conferma, rifiuto, correzione e collegamento dei riscontri sono riservati al professionista, "
                                "nell'interfaccia del programma")

    def proponi_riscontri(self, pratica_id: str, riscontri: list, *, chiave: str | None = None, autore: str = "utente",
                          canale: str = "gui") -> dict:
        """Registra uno o piu' riscontri: [{tipo, allegato_id, pagina, estratto, contenuto, righe, sostituisce?}]. La pratica
        non cambia (stessa revisione, stesso file). Da Claude (``mcp``) nascono «proposto»; dall'interfaccia nascono
        «confermato». ``sostituisce`` (solo interfaccia): il riscontro indicato diventa «superato» (correzione)."""
        self._canale(canale)
        if not isinstance(riscontri, (list, tuple)) or not riscontri:
            raise DatiNonValidi("riscontri: attesa una lista di oggetti {tipo, allegato_id, pagina, estratto, contenuto, righe}")
        for i, v in enumerate(riscontri):
            if not isinstance(v, dict):
                raise DatiNonValidi(f"riscontro {i}: atteso un oggetto {{tipo, allegato_id, pagina, estratto, contenuto, righe}}")
            sconosciuti = sorted(set(v) - {"tipo", "allegato_id", "pagina", "estratto", "contenuto", "righe", "sostituisce"})
            if sconosciuti:
                raise DatiNonValidi(f"riscontro {i}: chiave non prevista «{sconosciuti[0]}»")
            if v.get("sostituisce") is not None:
                self._solo_professionista_riscontri(canale)
        voci = self._prepara_fonti(pratica_id, [{**v, "percorso": None} for v in riscontri])     # documento, pagina, estratto
        impr = hashlib.sha256(json.dumps({"p": pratica_id, "r": riscontri}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.arch.transazione() as c:
            if chiave:
                prec = self._richiesta(c, chiave, "proponi_riscontri", impr)
                if prec is not None:
                    return {**prec, "ripetuta": True}
            p = c.execute("SELECT dati, revisione FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            dati = json.loads(p["dati"])
            registrati = []
            for i, v in enumerate(voci):
                dove = f"riscontro {i}"
                tipo = v.get("tipo")
                contenuto = valida_contenuto(tipo, v.get("contenuto"), dove)
                righe = valida_righe(tipo, v.get("righe"), dati, dove)
                if not c.execute("SELECT 1 FROM allegati WHERE id=? AND pratica_id=?", (v["allegato_id"], pratica_id)).fetchone():
                    raise NonTrovato(f"{dove}: documento inesistente (eliminato nel frattempo)", allegato_id=v["allegato_id"])
                rid, t = "ri_" + uuid.uuid4().hex[:12], ora()
                confermato = canale != "mcp"
                if v.get("sostituisce") is not None:
                    vecchio = c.execute("SELECT stato FROM riscontri WHERE id=? AND pratica_id=?",
                                        (v["sostituisce"], pratica_id)).fetchone()
                    if vecchio is None:
                        raise NonTrovato(f"{dove}: il riscontro da sostituire non esiste", riscontro_id=v["sostituisce"])
                    c.execute("UPDATE riscontri SET stato='superato' WHERE id=?", (v["sostituisce"],))
                c.execute("INSERT INTO riscontri VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (rid, pratica_id, tipo, v["allegato_id"], v["pagina"], v["estratto"], v["estratto_trovato"],
                           json.dumps(contenuto, ensure_ascii=False, sort_keys=True), json.dumps(righe), autore, canale, t,
                           "confermato" if confermato else "proposto", autore if confermato else None, t if confermato else None))
                registrati.append({"riscontro_id": rid, "tipo": tipo, "stato": "confermato" if confermato else "proposto",
                                   "estratto_trovato": None if v["estratto_trovato"] is None else bool(v["estratto_trovato"])})
            risp = {"pratica_id": pratica_id, "revisione": p["revisione"], "riscontri": registrati,
                    "nota": ("riscontri proposti: li conferma il professionista nell'interfaccia; finché non sono confermati "
                             "non entrano nella quadratura" if canale == "mcp" else None)}
            if chiave:
                c.execute("INSERT INTO richieste VALUES(?,?,?,?,?,?)",
                          (chiave, pratica_id, "proponi_riscontri", impr, json.dumps(risp), ora()))
            return risp

    def _cambia_stato_riscontri(self, pratica_id: str, ids: list, nuovo: str, autore: str, canale: str) -> dict:
        self._canale(canale)
        self._solo_professionista_riscontri(canale)
        if not isinstance(ids, (list, tuple)) or not ids or not all(isinstance(x, str) for x in ids):
            raise DatiNonValidi("indicare almeno un riscontro")
        fatti, saltati = [], []
        with self.arch.transazione() as c:
            if not c.execute("SELECT 1 FROM pratiche WHERE id=?", (pratica_id,)).fetchone():
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            for rid in ids:
                r = c.execute("SELECT stato FROM riscontri WHERE id=? AND pratica_id=?", (rid, pratica_id)).fetchone()
                if r is None:
                    raise NonTrovato("riscontro inesistente", riscontro_id=rid)
                if r["stato"] not in ("proposto", "confermato") or r["stato"] == nuovo:
                    saltati.append({"riscontro_id": rid, "motivo": f"riscontro già {r['stato']}"})
                    continue
                if nuovo == "confermato":
                    c.execute("UPDATE riscontri SET stato='confermato', confermato_da=?, confermato_il=? WHERE id=?",
                              (autore, ora(), rid))
                else:
                    c.execute("UPDATE riscontri SET stato='rifiutato' WHERE id=?", (rid,))
                fatti.append(rid)
        return {"pratica_id": pratica_id, "stato": nuovo, "riscontri": fatti, "saltate": saltati}

    def conferma_riscontri(self, pratica_id: str, ids: list, *, autore: str = "utente", canale: str = "gui") -> dict:
        """Il professionista conferma i riscontri proposti: da quel momento entrano nella quadratura."""
        return self._cambia_stato_riscontri(pratica_id, ids, "confermato", autore, canale)

    def rifiuta_riscontri(self, pratica_id: str, ids: list, *, autore: str = "utente", canale: str = "gui") -> dict:
        """Il professionista rifiuta i riscontri indicati: restano nel registro come «rifiutato» e non contano piu'."""
        return self._cambia_stato_riscontri(pratica_id, ids, "rifiutato", autore, canale)

    def collega_riscontro(self, pratica_id: str, riscontro_id: str, righe: list, *, autore: str = "utente",
                          canale: str = "gui") -> dict:
        """Il professionista indica i righi che dichiarano il fatto del riscontro (lista vuota = nessuno)."""
        self._canale(canale)
        self._solo_professionista_riscontri(canale)
        with self.arch.transazione() as c:
            p = c.execute("SELECT dati FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            r = c.execute("SELECT tipo, stato FROM riscontri WHERE id=? AND pratica_id=?", (riscontro_id, pratica_id)).fetchone()
            if r is None:
                raise NonTrovato("riscontro inesistente", riscontro_id=riscontro_id)
            if r["stato"] not in ("proposto", "confermato"):
                raise DatiNonValidi(f"il riscontro è {r['stato']}: non si collega più")
            nuove = valida_righe(r["tipo"], righe, json.loads(p["dati"]), "riscontro")
            c.execute("UPDATE riscontri SET righe=? WHERE id=?", (json.dumps(nuove), riscontro_id))
        return {"pratica_id": pratica_id, "riscontro_id": riscontro_id, "righe": nuove}

    # ------------------------------------------------------------------------------------------------ quadratura
    def quadratura_sintesi(self, pratica_id: str) -> dict:
        """Solo i conteggi del registro, per il pannello Controlli (``Servizio.quadri``). I confronti NON si calcolano qui:
        richiedono i totali del quadro EE (un'esportazione di prova) e si fanno quando si apre la quadratura."""
        with self.arch.lettura() as c:
            n = dict(c.execute("SELECT stato, COUNT(*) FROM riscontri WHERE pratica_id=? GROUP BY stato", (pratica_id,)).fetchall())
        return {"riscontri": {s: n.get(s, 0) for s in STATI}}

    def quadratura(self, pratica_id: str) -> dict:
        """Confronti fra la pratica e i riscontri confermati (``quadratura.confronta``), con i totali del quadro EE come li
        scriverebbe il file. Sola lettura: non modifica la pratica ne' il registro."""
        from . import impostazioni
        d, righe = self._righe_riscontri(pratica_id)
        dati = d["dati"]
        soglia = impostazioni.preferenze(self.arch.base).get("quadratura_soglia_centesimi", Q.SOGLIA_PREDEFINITA)
        ant = self.anteprima_quadri(pratica_id)
        totali, motivo = {x["campo"]: x["valore"] for x in ant.get("ee") or []}, None
        if not totali and ant.get("errori"):
            totali, motivo = None, "; ".join(str(e) for e in ant["errori"][:2])
        q = Q.confronta(dati, righe, totali, soglia, motivo_ee=motivo)
        for v in q["confronti"] + q["non_verificato"] + [x for x in q["punti_aperti"] if x["esito"] == "aperto"]:
            v["etichetta"] = (FT.etichetta_riga(dati, v["percorso"]) if v.get("percorso") and "[" in v["percorso"] else
                              (v.get("testo_ee") or "Quadro EE") if v["regola"] == "Q3" else "Eredi e legatari" if v.get("percorso") == "persone" else None)
        return {"pratica_id": pratica_id, "titolo": d["titolo"], "revisione": d["revisione"],
                "impronta_dichiarativa": d["impronta_dichiarativa"], "calcolata_il": ora(),
                "riscontri": {s: sum(1 for r in righe if r["stato"] == s) for s in STATI}, **q}

    def prospetto_quadratura_pdf(self, pratica_id: str) -> bytes:
        """PDF «Prospetto di quadratura» (``prospetto_quadratura.prospetto_pdf``)."""
        from .prospetto_quadratura import prospetto_pdf
        return prospetto_pdf(self, pratica_id)
