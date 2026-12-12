"""Servizio applicativo: unico punto di accesso per GUI e MCP."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import uuid

from . import quadri as Q
from . import schema as S
from . import valori as V
from .albero_genealogico import AlberoGenealogicoMixin
from .allegati import AllegatiMixin
from .elaborati import ElaboratiMixin
from .eliminazione import EliminazioneMixin
from .fonti import FontiMixin
from .invio_servizio import InvioMixin
from .visura_servizio import VisuraMixin
from .quote_griglia import QuoteGrigliaMixin
from .ricevute_cartella import RicevuteCartellaMixin
from .archivio import Archivio
from .errori import (ChiaveRiutilizzata, ConflittoRevisione, DatiNonValidi, ErroreServizio,  # noqa: F401
                     NonTrovato, ora)

from .versioni import VERSIONE_REGOLE  # noqa: E402,F401
CANALI = ("gui", "mcp", "cli")


def _impronta(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def nuovi_dati() -> dict:
    return {**{c: [] for c in S.COLLEZIONI}, "opzioni": {}, "note": {}}


def impronta_dichiarativa(dati: dict) -> str:
    """Impronta dei soli dati che incidono sul dichiarato.

    Esclude note interne e metadati di origine; ignora l'ordine delle righe. Serve a decidere
    se un esito (calcolo/controllo) resta valido dopo una modifica (prova A16).
    """
    out = {}
    for coll in S.COLLEZIONI:
        righe = []
        for e in dati.get(coll, []):
            righe.append({k: v for k, v in e.items() if k != "_origine"})
        out[coll] = sorted(righe, key=lambda r: r["id"])
    out["opzioni"] = dati.get("opzioni", {})
    return _impronta(out)


def diff_dati(a: dict, b: dict) -> list[str]:
    righe: list[str] = []
    for coll in S.COLLEZIONI:
        ea = {e["id"]: e for e in a.get(coll, [])}
        eb = {e["id"]: e for e in b.get(coll, [])}
        for i in eb.keys() - ea.keys():
            righe.append(f"+ {coll}[{i}]")
        for i in ea.keys() - eb.keys():
            righe.append(f"- {coll}[{i}]")
        for i in ea.keys() & eb.keys():
            for k in sorted((ea[i].keys() | eb[i].keys()) - {"_origine"}):
                if ea[i].get(k) != eb[i].get(k):
                    righe.append(f"~ {coll}[{i}].{k}: {ea[i].get(k)!r} -> {eb[i].get(k)!r}")
    for sez in ("opzioni", "note"):
        for k in sorted(a.get(sez, {}).keys() | b.get(sez, {}).keys()):
            if a.get(sez, {}).get(k) != b.get(sez, {}).get(k):
                righe.append(f"~ {sez}.{k}")
    return righe


ID_VALIDO = re.compile(r"^[a-z]{1,4}_[a-z0-9]{4,32}$")
PREFISSI = {"persone": "p", "beni": "b", "devoluzioni": "d", "passivita": "ps", "documenti_ref": "dr"}


class Servizio(AllegatiMixin, AlberoGenealogicoMixin, ElaboratiMixin, InvioMixin, VisuraMixin, RicevuteCartellaMixin,
               QuoteGrigliaMixin, EliminazioneMixin, FontiMixin):
    def __init__(self, archivio: Archivio | None = None):
        self.arch = archivio or Archivio()

    # ---------------------------------------------------------------- pratiche
    def crea_pratica(self, titolo: str, *, chiave: str | None = None, autore="utente", canale="gui",
                     iniziali: list[dict] | None = None, _operazione: str = "crea_pratica") -> dict:
        """Crea la pratica; con `iniziali` applica nella stessa transazione le operazioni di partenza (creazione guidata)."""
        self._canale(canale)
        impr = _impronta({"titolo": titolo, "iniziali": iniziali or []})
        with self.arch.transazione() as c:
            if chiave:
                prec = self._richiesta(c, chiave, _operazione, impr)
                if prec is not None:
                    return {**prec, "ripetuta": True}
            pid = "pr_" + uuid.uuid4().hex[:12]
            dati = nuovi_dati()
            origine = "proposto_assistente" if canale == "mcp" else "inserito"
            for i, op in enumerate(iniziali or []):
                self._applica(dati, op, origine, canale, i)
            from . import impostazioni
            profilo = impostazioni.profilo_studio(self.arch.base)
            if profilo and not (dati.get("opzioni") or {}).get("fornitore"):
                dati.setdefault("opzioni", {})["fornitore"] = dict(profilo)      # predefinito dello studio, modificabile per pratica
            errori = S.valida_forma(dati)
            if errori:
                raise DatiNonValidi("dati iniziali non validi: pratica non creata", errori=[e.asdict() for e in errori])
            t = ora()
            c.execute("INSERT INTO pratiche VALUES(?,?,?,?,?,?)", (pid, titolo, t, t, 1, json.dumps(dati)))
            c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)",
                      (pid, 1, t, autore, canale, chiave, "pratica creata", json.dumps(dati)))
            risp = {"pratica_id": pid, "revisione": 1, "titolo": titolo}
            if chiave:
                c.execute("INSERT INTO richieste VALUES(?,?,?,?,?,?)",
                          (chiave, pid, _operazione, impr, json.dumps(risp), t))
            return risp

    def importa_xml_telematico(self, xml: bytes, *, titolo: str | None = None, autore="utente", canale="gui",
                               chiave: str | None = None) -> dict:
        """Crea una pratica a partire da un file telematico SUC13 (vedi `telematico/importa.py`): solo i dati che
        l'esportazione sa riprodurre; il resto e' nell'elenco `non_importato`. I dati restano da verificare.

        Con `chiave` l'importazione e' idempotente come `crea_pratica`: ripetere con la stessa chiave e lo stesso file (e
        titolo) restituisce la pratica gia' creata (`ripetuta`); la stessa chiave con un contenuto diverso e' rifiutata."""
        from .telematico.importa import XmlNonImportabile, importa_xml
        try:
            letto = importa_xml(xml)
        except XmlNonImportabile as e:
            raise DatiNonValidi(f"file non importabile: {e}") from None
        r = self.crea_pratica(titolo or letto["titolo"], autore=autore, canale=canale, iniziali=letto["operazioni"],
                              chiave=chiave, _operazione="importa_xml_telematico")
        return {**r, "importato": letto["importato"], "non_importato": letto["non_importato"], "avvisi": letto["avvisi"]}

    def elenca(self) -> list[dict]:
        # data del decesso del defunto (se indicata): serve all'interfaccia per mostrare il termine di presentazione
        def decesso(dati: str):
            try:
                p = next((x for x in json.loads(dati).get("persone", []) if x.get("ruolo") == "defunto"), {})
            except (ValueError, AttributeError):
                return None
            v = p.get("data_decesso")
            return v if isinstance(v, str) else None
        with self.arch.lettura() as c:
            return [{**{k: r[k] for k in ("id", "titolo", "creata", "aggiornata", "revisione")}, "data_decesso": decesso(r["dati"])}
                    for r in c.execute("SELECT id, titolo, creata, aggiornata, revisione, dati FROM pratiche ORDER BY aggiornata DESC")]

    def leggi(self, pratica_id: str, revisione: int | None = None) -> dict:
        with self.arch.lettura() as c:
            p = c.execute("SELECT * FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            if revisione is None or revisione == p["revisione"]:
                dati, rev = json.loads(p["dati"]), p["revisione"]
            else:
                r = c.execute("SELECT dati FROM revisioni WHERE pratica_id=? AND n=?", (pratica_id, revisione)).fetchone()
                if not r:
                    raise NonTrovato("revisione inesistente", pratica_id=pratica_id, revisione=revisione)
                dati, rev = json.loads(r["dati"]), revisione
            return {"pratica_id": pratica_id, "titolo": p["titolo"], "revisione": rev,
                    "revisione_corrente": p["revisione"], "dati": dati,
                    "impronta_dichiarativa": impronta_dichiarativa(dati)}

    def duplica_pratica(self, pratica_id: str, titolo: str | None = None, *, chiave: str | None = None, autore="utente",
                        canale="gui") -> dict:
        """Nuova pratica con gli stessi dati (per una dichiarazione sostitutiva o un caso simile), con l'origine di ogni dato
        conservata. Non si copiano: allegati e documenti del quadro EG (appartengono alla pratica di partenza), preventivo e
        parcella, file generati, controlli e invii."""
        self._canale(canale)
        p = self.leggi(pratica_id)
        dati = copy.deepcopy(p["dati"])
        dati["documenti_ref"] = []
        note = dati.get("note") if isinstance(dati.get("note"), dict) else {}
        note.pop("preventivo", None)
        titolo = (titolo or "").strip() or f"Copia di {p['titolo']}"
        impr = _impronta({"duplica": pratica_id, "revisione": p["revisione"], "titolo": titolo})
        with self.arch.transazione() as c:
            if chiave:
                prec = self._richiesta(c, chiave, "duplica_pratica", impr)
                if prec is not None:
                    return {**prec, "ripetuta": True}
            errori = S.valida_forma(dati)
            if errori:
                raise DatiNonValidi("dati della pratica di partenza non validi: copia non creata",
                                    errori=[e.asdict() for e in errori])
            pid = "pr_" + uuid.uuid4().hex[:12]
            t = ora()
            c.execute("INSERT INTO pratiche VALUES(?,?,?,?,?,?)", (pid, titolo, t, t, 1, json.dumps(dati)))
            c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)",
                      (pid, 1, t, autore, canale, chiave, f"copia della pratica {pratica_id} (revisione {p['revisione']})",
                       json.dumps(dati)))
            risp = {"pratica_id": pid, "revisione": 1, "titolo": titolo, "da": pratica_id,
                    "non_copiati": ["allegati e documenti del quadro EG", "documenti di lavoro e fonti dei dati", "preventivo e parcella",
                                    "file generati, controlli e invii"]}
            if chiave:
                c.execute("INSERT INTO richieste VALUES(?,?,?,?,?,?)", (chiave, pid, "duplica_pratica", impr, json.dumps(risp), t))
            return risp

    def ordina_beni(self, pratica_id: str, revisione_attesa: int, quadro: str, *, chiave: str | None = None,
                    canale: str = "gui") -> dict:
        """Ordina gli immobili di un quadro per comune, sezione, foglio, particella e subalterno (numeri in ordine numerico);
        le righe degli altri quadri restano dove sono."""
        p = self.leggi(pratica_id)
        beni = p["dati"].get("beni", [])
        pos = [i for i, b in enumerate(beni) if Q.quadro_di("beni", b) == quadro]
        if not pos:
            raise DatiNonValidi(f"nessun bene nel quadro {quadro}")

        def chiave_ordine(b):
            def num(v):
                s = str(v or "").strip()
                return (0, int(s), "") if s.isdigit() else (1, 0, s.upper())
            return (str(b.get("comune") or b.get("codice_comune") or "").upper(), str(b.get("sezione") or "").upper(),
                    num(b.get("foglio")), num(b.get("particella")), num(b.get("subalterno")))
        ordinati = sorted((beni[i] for i in pos), key=chiave_ordine)
        nuovi = list(beni)
        for i, b in zip(pos, ordinati):
            nuovi[i] = b
        return self.aggiorna(pratica_id, revisione_attesa, [{"op": "ordina", "coll": "beni", "ids": [b["id"] for b in nuovi]}],
                             chiave=chiave, canale=canale)

    def revisioni(self, pratica_id: str) -> list[dict]:
        with self.arch.lettura() as c:
            return [dict(r) for r in c.execute(
                "SELECT n, ts, autore, canale, chiave, sommario FROM revisioni WHERE pratica_id=? ORDER BY n",
                (pratica_id,))]

    def differenze(self, pratica_id: str, da: int, a: int) -> list[str]:
        return diff_dati(self.leggi(pratica_id, da)["dati"], self.leggi(pratica_id, a)["dati"])

    # --------------------------------------------------------------- scrittura
    def aggiorna(self, pratica_id: str, revisione_attesa: int, operazioni: list[dict], *,
                 chiave: str | None = None, autore="utente", canale="gui",
                 origine: str | None = None) -> dict:
        self._canale(canale)
        origine = origine or ("proposto_assistente" if canale == "mcp" else "inserito")
        if origine not in V.ORIGINI:
            raise DatiNonValidi("origine non ammessa", ammesse=list(V.ORIGINI))
        if not isinstance(operazioni, (list, tuple)):
            raise DatiNonValidi("operazioni: attesa una lista di oggetti {op, ...}")
        impr = _impronta({"p": pratica_id, "r": revisione_attesa, "o": operazioni})
        # fonte dei dati indicata insieme alla modifica (facoltativa): {"fonti": {campo: {allegato_id, pagina, estratto}}}
        # nell'operazione; la chiave "*" indica la riga intera. Le fonti stanno fuori dai dati della pratica (fonti.py).
        fonti_op: list[tuple[int, str]] = []
        fonti_voci: list[dict] = []
        for i, op in enumerate(operazioni):
            f = op.get("fonti") if isinstance(op, dict) else None
            if f is None:
                continue
            if not isinstance(f, dict) or op.get("op") not in ("upsert", "set") or (op.get("op") == "set" and op.get("sezione") != "opzioni"):
                raise DatiNonValidi(f"operazione {i}: 'fonti' e' un oggetto {{campo: {{allegato_id, pagina, estratto}}}} e si usa "
                                    "con upsert (campi di una riga) o con set della sezione opzioni")
            for campo, voce in f.items():
                if not isinstance(voce, dict):
                    raise DatiNonValidi(f"operazione {i}: la fonte del campo '{campo}' deve essere un oggetto {{allegato_id, pagina, estratto}}")
                fonti_op.append((i, campo))
                fonti_voci.append(voce)
        if fonti_voci:
            fonti_voci = self._prepara_fonti(pratica_id, fonti_voci)
        with self.arch.transazione() as c:
            if chiave:
                prec = self._richiesta(c, chiave, "aggiorna", impr)
                if prec is not None:
                    return {**prec, "ripetuta": True}
            p = c.execute("SELECT * FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            if p["revisione"] != revisione_attesa:
                succ = [dict(r) for r in c.execute(
                    "SELECT n, ts, autore, canale, sommario FROM revisioni WHERE pratica_id=? AND n>? ORDER BY n",
                    (pratica_id, revisione_attesa))]
                raise ConflittoRevisione(
                    f"la pratica e' alla revisione {p['revisione']}, attesa {revisione_attesa}: rileggere e riapplicare",
                    revisione_corrente=p["revisione"], revisione_attesa=revisione_attesa, modifiche_successive=succ)
            vecchi = json.loads(p["dati"])
            nuovi = copy.deepcopy(vecchi)
            id_op = {}
            for i, op in enumerate(operazioni):
                id_op[i] = self._applica(nuovi, op, origine, canale, i)
            errori = S.valida_forma(nuovi)
            # allegati dei righi EG: esistenti e della stessa pratica (letti nella stessa transazione, cosi' una
            # cancellazione concorrente non lascia righi collegati a un allegato inesistente)
            errori += self._errori_allegati_ref(c, pratica_id, nuovi, solo_cambiati=vecchi)
            if errori:
                raise DatiNonValidi("dati non validi: nessuna modifica applicata",
                                    errori=[e.asdict() for e in errori])
            n = p["revisione"] + 1
            t = ora()
            sommario = "; ".join(diff_dati(vecchi, nuovi)[:20]) or "nessuna variazione"
            c.execute("UPDATE pratiche SET dati=?, revisione=?, aggiornata=? WHERE id=?",
                      (json.dumps(nuovi), n, t, pratica_id))
            c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)",
                      (pratica_id, n, t, autore, canale, chiave, sommario, json.dumps(nuovi)))
            risp = {"pratica_id": pratica_id, "revisione": n, "sommario": sommario}
            if fonti_voci:
                voci = []
                for (i, campo), voce in zip(fonti_op, fonti_voci):
                    op = operazioni[i]
                    if op["op"] == "set":
                        percorso = f"opzioni.{campo}"
                    else:
                        percorso = f"{op['coll']}[{id_op[i]}]" + ("" if campo == "*" else f".{campo}")
                    voci.append({**voce, "percorso": percorso})
                risp["fonti"] = self._scrivi_fonti(c, pratica_id, nuovi, voci, autore, canale)
            if chiave:
                c.execute("INSERT INTO richieste VALUES(?,?,?,?,?,?)",
                          (chiave, pratica_id, "aggiorna", impr, json.dumps(risp), t))
            return risp

    def ripristina_revisione(self, pratica_id: str, revisione_attesa: int, a_revisione: int, *,
                             autore="utente", canale="gui") -> dict:
        """Ripristino non distruttivo: crea una nuova revisione con i dati di quella richiesta."""
        self._canale(canale)
        snap = self.leggi(pratica_id, a_revisione)["dati"]
        errori = S.valida_forma(snap)          # le regole di forma possono essere cambiate dopo quella revisione
        if errori:
            raise DatiNonValidi(f"i dati della revisione {a_revisione} non superano i controlli di forma attuali: "
                                "nessun ripristino applicato", errori=[e.asdict() for e in errori])
        with self.arch.transazione() as c:
            p = c.execute("SELECT revisione FROM pratiche WHERE id=?", (pratica_id,)).fetchone()
            if not p:
                raise NonTrovato("pratica inesistente", pratica_id=pratica_id)
            if p["revisione"] != revisione_attesa:
                raise ConflittoRevisione("revisione obsoleta", revisione_corrente=p["revisione"],
                                         revisione_attesa=revisione_attesa)
            n, t = p["revisione"] + 1, ora()
            c.execute("UPDATE pratiche SET dati=?, revisione=?, aggiornata=? WHERE id=?",
                      (json.dumps(snap), n, t, pratica_id))
            c.execute("INSERT INTO revisioni VALUES(?,?,?,?,?,?,?,?)",
                      (pratica_id, n, t, autore, canale, None, f"ripristino dei dati della revisione {a_revisione}",
                       json.dumps(snap)))
            return {"pratica_id": pratica_id, "revisione": n}

    # ----------------------------------------------------------------- verifica
    def verifica(self, pratica_id: str) -> dict:
        d = self.leggi(pratica_id)
        errori = S.valida_forma(d["dati"]) + S.controlli_coerenza(d["dati"]) + Q.rilievi_quadri(d["dati"])
        with self.arch.lettura() as c:
            errori += self._errori_allegati_ref(c, pratica_id, d["dati"])
        from . import impostazioni
        pref = impostazioni.preferenze(self.arch.base)
        visure = Q.rilievi_visure(d["dati"], pref["avviso_visura_giorni"])
        avvisi = []
        if pref["visura_blocca"]:
            errori = errori + visure          # visura vecchia o senza data: rilievo bloccante
        else:
            avvisi = [x.asdict() for x in visure]   # solo avviso: non impedisce la finalizzazione
        from . import valore_catastale as VC
        avvisi += VC.avvisi(d["dati"], Q.attivi(d["dati"]))   # valore sotto il minimo catastale: solo avviso
        from . import qualita as QA
        avvisi += [x.asdict() for x in QA.avvisi(d["dati"])]  # qualita' dei dati anagrafici e catastali: solo avvisi
        from . import rimedi as RM

        def con_rimedio(x: dict) -> dict:   # dove intervenire e con quale comando (docs/ANALISI_REPLICA_2026-11-07.md, voce 19)
            q = Q.quadro_per_percorso(d["dati"], x.get("percorso") or "")
            return {**x, "quadro": x.get("quadro") or q, "rimedio": RM.rimedio(x.get("codice", ""), q)}
        avvisi = [con_rimedio(x) for x in avvisi]
        blocchi = []
        e = self._job_ultimo("esporta_xml", pratica_id)
        if not (e and e["input"].get("impronta_dichiarativa") == d["impronta_dichiarativa"] and e["risultato"].get("completo")):
            blocchi.append({"codice": "FILE_XML_COMPLETO_NON_DISPONIBILE",
                            "messaggio": "il file XML completo non e' stato generato per i dati attuali: mancano quadri o casi non supportati, "
                                         "oppure l'esportazione non e' stata eseguita dopo l'ultima modifica"})
        return {"pratica_id": pratica_id, "revisione": d["revisione"],
                "impronta_dichiarativa": d["impronta_dichiarativa"],
                "versione_regole": VERSIONE_REGOLE,
                "ambito": "controlli interni di forma e coerenza; NON e' il controllo ufficiale",
                "esito": "ok" if not errori else "rilievi", "finalizzabile": not errori and not blocchi,
                "blocchi_finalizzazione": blocchi, "rilievi": [con_rimedio(x.asdict()) for x in errori], "avvisi": avvisi}

    def brogliaccio(self, pratica_id: str) -> dict:
        """Brogliaccio di lavoro: beni, quote per bene e soggetti, con i dati come inseriti (nessun calcolo d'imposta)."""
        from . import brogliaccio as BR
        d = self.leggi(pratica_id)
        return {"pratica_id": pratica_id, "revisione": d["revisione"], **BR.righe(d["dati"]),
                "ambito": "documento di lavoro dello studio: dati come inseriti, nessun calcolo d'imposta"}

    def valori_catastali(self, pratica_id: str) -> dict:
        """Valore catastale proposto per ogni fabbricato e terreno (minimo non rettificabile), con formula e fonti."""
        from . import valore_catastale as VC
        d = self.leggi(pratica_id)
        return {"pratica_id": pratica_id, "revisione": d["revisione"], "beni": VC.calcola_pratica(d["dati"]),
                "ambito": "proposta del programma: il valore dichiarato resta quello inserito dal professionista"}

    def quadri(self, pratica_id: str) -> dict:
        """Stato di ciascun quadro (vuoto/compilato/rilievi/non supportato/inattivo) e rilievi per il pannello controlli."""
        v = self.verifica(pratica_id)
        d = self.leggi(pratica_id)
        rilievi = [{**r, "quadro": Q.quadro_per_percorso(d["dati"], r["percorso"])} for r in v["rilievi"]]
        # cio' che blocca «Genera file» e non e' gia' un rilievo: un solo elenco nei Controlli (revisione del 14/11/2026)
        from . import rimedi as RM
        gia = {(r.get("percorso"), r.get("codice")) for r in rilievi} | {(r.get("percorso"), r.get("messaggio")) for r in rilievi}
        per_il_file = []
        for x in self.da_sistemare_file(pratica_id, d["dati"]):
            if (x["percorso"], x["codice"]) in gia or (x["percorso"], x["messaggio"]) in gia:
                continue
            mq = re.match(r"quadro\[([A-Z]{2})", x["percorso"])
            q = x.get("quadro") or (mq.group(1) if mq else Q.quadro_per_percorso(d["dati"], x["percorso"]) if x["percorso"] else "FILE")
            # testo per il professionista (11/12/2026): niente tipi del tracciato o strutture interne nel messaggio
            per_il_file.append({**x, "messaggio": RM.leggibile(x["messaggio"]), "quadro": q, "rimedio": RM.rimedio(x["codice"], q)})
        return {"pratica_id": pratica_id, "revisione": d["revisione"], "quadri": Q.stato_quadri(d["dati"], v["rilievi"]),
                "esito": v["esito"], "finalizzabile": v["finalizzabile"], "blocchi_finalizzazione": v["blocchi_finalizzazione"],
                "rilievi": rilievi, "avvisi": v["avvisi"], "per_il_file": per_il_file,
                # fonti dei dati: registro di lavoro, non incide su esito e finalizzabile (fonti.py)
                "fonti": self.fonti_sintesi(pratica_id),
                "ambito": v["ambito"]}

    # ------------------------------------------------------------------ interni
    @staticmethod
    def _errori_allegati_ref(c, pratica_id: str, dati: dict, *, solo_cambiati: dict | None = None) -> list:
        """``documenti_ref.allegato_id`` deve indicare un allegato esistente della STESSA pratica.

        Con ``solo_cambiati`` (i dati prima della modifica) si controllano solo i righi nuovi o con allegato cambiato:
        una modifica di altro tipo non e' bloccata da un riferimento gia' presente (lo segnala ``verifica``)."""
        prima = {}
        if solo_cambiati is not None:
            prima = {r.get("id"): r.get("allegato_id") for r in solo_cambiati.get("documenti_ref", []) if isinstance(r, dict)}
        err = []
        for r in dati.get("documenti_ref", []):
            aid = r.get("allegato_id") if isinstance(r, dict) else None
            if aid in (None, "") or not isinstance(aid, str) or V.e_stato(aid):
                continue
            if solo_cambiati is not None and r.get("id") in prima and prima[r.get("id")] == aid:
                continue
            perc = f"documenti_ref[{r.get('id')}].allegato_id"
            a = c.execute("SELECT pratica_id, uso FROM allegati WHERE id=?", (aid,)).fetchone()
            if a is not None and a["pratica_id"] == pratica_id and a["uso"] == "lavoro":
                err.append(S.Errore("ALLEGATO_DI_LAVORO", perc,
                                    "il documento e' un documento di lavoro e non si allega alla dichiarazione: per usarlo nel "
                                    "quadro EG cambiane prima l'uso in «documento da allegare»"))
            elif a is None:
                err.append(S.Errore("ALLEGATO_INESISTENTE", perc,
                                    f"l'allegato {aid!r} non esiste (eliminato o identificativo errato): sceglierne uno "
                                    "fra i file della pratica"))
            elif a["pratica_id"] != pratica_id:
                err.append(S.Errore("ALLEGATO_DI_ALTRA_PRATICA", perc,
                                    f"l'allegato {aid!r} appartiene a un'altra pratica ({a['pratica_id']}): acquisire il "
                                    "file in questa pratica e collegare quello"))
        return err

    @staticmethod
    def _canale(canale):
        if canale not in CANALI:
            raise DatiNonValidi("canale non ammesso", ammessi=list(CANALI))

    @staticmethod
    def _richiesta(c, chiave, operazione, impr):
        r = c.execute("SELECT * FROM richieste WHERE chiave=?", (chiave,)).fetchone()
        if not r:
            return None
        if r["operazione"] != operazione or r["impronta"] != impr:
            raise ChiaveRiutilizzata("chiave di richiesta gia' usata con un contenuto diverso", chiave=chiave)
        return json.loads(r["risposta"])

    @staticmethod
    def _applica(dati: dict, op: dict, origine: str, canale: str, i: int):
        if not isinstance(op, dict):
            raise DatiNonValidi(f"operazione {i}: attesa un oggetto {{op, ...}}, ricevuto {type(op).__name__}")
        tipo = op.get("op")
        if op.get("campi") is not None and not isinstance(op.get("campi"), dict):
            raise DatiNonValidi(f"operazione {i}: 'campi' deve essere un oggetto")
        if tipo in ("upsert", "remove"):
            coll = op.get("coll")
            if coll not in S.COLLEZIONI:
                raise DatiNonValidi(f"operazione {i}: collezione sconosciuta", ammesse=list(S.COLLEZIONI))
            righe = dati.setdefault(coll, [])
            eid = op.get("id")
            if tipo == "remove":
                if not any(e["id"] == eid for e in righe):
                    raise NonTrovato(f"operazione {i}: elemento inesistente", coll=coll, id=eid)
                dati[coll] = [e for e in righe if e["id"] != eid]
                supplementi = dati.get("opzioni", {}).get("telematico", {}).get(coll, {})
                if isinstance(supplementi, dict):
                    supplementi.pop(eid, None)
                return
            if eid is None:
                eid = f"{PREFISSI[coll]}_{uuid.uuid4().hex[:8]}"
            elif not ID_VALIDO.match(eid):
                raise DatiNonValidi(f"operazione {i}: identificativo {eid!r} non valido: formato atteso da 1 a 4 lettere minuscole, "
                                  "un trattino basso e da 4 a 32 caratteri tra lettere minuscole e cifre (esempio p_a1b2c3d4)", id=eid)
            elemento = next((e for e in righe if e["id"] == eid), None)
            if elemento is None:
                elemento = {"id": eid, "_origine": {}}
                righe.append(elemento)
            for k, v in (op.get("campi") or {}).items():
                if k == "id" or k.startswith("_"):
                    raise DatiNonValidi(f"operazione {i}: il campo '{k}' e' riservato e non modificabile (identificativo e metadati di origine)", campo=k)
                if canale == "mcp" and elemento["_origine"].get(k) == "calcolato":
                    raise DatiNonValidi(f"operazione {i}: campo calcolato non modificabile da MCP", campo=k)
                if v is None:
                    elemento.pop(k, None)
                    elemento["_origine"].pop(k, None)
                else:
                    elemento[k] = v
                    elemento["_origine"][k] = origine
            return eid
        elif tipo == "set":
            sez = op.get("sezione")
            if sez not in S.SEZIONI:
                raise DatiNonValidi(f"operazione {i}: sezione sconosciuta", ammesse=list(S.SEZIONI))
            for k, v in (op.get("campi") or {}).items():
                if v is None:
                    dati.setdefault(sez, {}).pop(k, None)
                else:
                    dati.setdefault(sez, {})[k] = v
        elif tipo == "ordina":
            # nuovo ordine delle righe di una collezione (sposta su/giu', ordina per comune e foglio): conta nei moduli
            coll = op.get("coll")
            if coll not in S.COLLEZIONI:
                raise DatiNonValidi(f"operazione {i}: collezione sconosciuta", ammesse=list(S.COLLEZIONI))
            ids, righe = op.get("ids"), dati.get(coll, [])
            if not isinstance(ids, list) or sorted(map(str, ids)) != sorted(e["id"] for e in righe):
                raise DatiNonValidi(f"operazione {i}: 'ids' deve elencare una sola volta tutte le righe di {coll}", coll=coll)
            per_id = {e["id"]: e for e in righe}
            dati[coll] = [per_id[x] for x in ids]
        else:
            raise DatiNonValidi(f"operazione {i}: 'op' deve essere upsert, remove, set o ordina")
