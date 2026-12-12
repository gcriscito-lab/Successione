"""«Prossime azioni» della pagina iniziale: per ogni pratica le cinque tappe (dati, file, controllo, invio, ricevute), la
prossima cosa da fare con il punto dell'interfaccia in cui farla, e il termine di presentazione.

Usa solo gli stati gia' calcolati dal programma (verifica, elaborati, esportazione, invio, ricevute): nessuna regola nuova.
Il termine e' di dodici mesi dalla decorrenza indicata nel frontespizio (``presentatore.data_decorrenza``, se presente e non
anteriore al decesso) oppure, in mancanza, dalla data del decesso, come la pagina iniziale.

Lo stato si calcola per TUTTE le pratiche e solo dopo si scelgono le piu' urgenti da mostrare: una pratica ferma da tempo
ma vicina al termine non sparisce. Il motivo che impedisce di generare il file (operazione piu' costosa: una generazione di
prova senza salvare nulla) si calcola solo per le pratiche mostrate.

Versione 0.6 (11/12/2026): lo stato di ogni pratica (circa 0,2 s: verifica dei dati e stato degli elaborati) si salva nella
tabella ``stato_pratiche`` e si ricalcola solo quando cambia cio' da cui dipende (``_impronte``: revisione dei dati,
lavorazioni come file, controlli, copie, invii e ricevute, allegati; versione del programma e delle regole). Per le pratiche
ancora da lavorare vale anche il giorno: verifica ed esportazione guardano la data di oggi (termine superato, date future).
Le pratiche completate o archiviate non dipendono dal giorno. Il termine si ricalcola sempre.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
import uuid
from datetime import date
from pathlib import Path

TAPPE = ("dati", "file", "controllo", "invio", "ricevute")
NOMI = {"dati": "Dati", "file": "File", "controllo": "Controllo", "invio": "Invio", "ricevute": "Ricevute"}


def _data(v) -> date | None:
    try:
        return date.fromisoformat(v) if isinstance(v, str) and v else None
    except ValueError:
        return None


def _termine(decesso: str | None, oggi: date, decorrenza: str | None = None) -> dict | None:
    d, dec = _data(decesso), _data(decorrenza)
    base = "decesso"
    if dec is not None and (d is None or dec >= d):     # una decorrenza anteriore al decesso non vale (frontespizio.py)
        d, base = dec, "decorrenza"
    if d is None:
        return None
    try:
        t = d.replace(year=d.year + 1)
    except ValueError:              # 29 febbraio
        t = d.replace(year=d.year + 1, day=28)
    return {"data": t.isoformat(), "giorni": (t - oggi).days, "base": base, "dal": d.isoformat()}


def _decorrenza(dati: dict) -> str | None:
    from .telematico import supplemento as SUP
    v = SUP.presentatore_sup(dati).get("data_decorrenza")
    return v if isinstance(v, str) else None


def termine_pratica(sv, pratica_id: str, oggi: date | None = None) -> dict:
    """Termine di presentazione della pratica aperta (frontespizio): stessa regola della pagina iniziale (``_termine``, dodici
    mesi dal decesso o dalla decorrenza indicata), letta dai dati correnti della pratica."""
    p = sv.leggi(pratica_id)
    dati = p["dati"]
    decesso = next((x.get("data_decesso") for x in dati.get("persone", []) if x.get("ruolo") == "defunto"), None)
    return {"revisione": p["revisione"],
            "termine": _termine(decesso if isinstance(decesso, str) else None, oggi or date.today(), _decorrenza(dati))}


def _dove(dati: dict, percorso: str | None) -> dict:
    """Punto dell'interfaccia per un percorso di errore dell'esportazione (``quadro[EG].X`` oppure un campo dei dati)."""
    if not percorso:
        return {"sel": "FILE"}
    m = re.match(r"^quadro\[([A-Z]{2})\]", percorso)
    if m:
        return {"sel": m.group(1)}
    if percorso.startswith("opzioni.fornitore"):
        return {"sel": "FILE"}
    from . import quadri as Q
    try:
        return {"sel": Q.quadro_per_percorso(dati, percorso) or "AN", "percorso": percorso}
    except Exception:
        return {"sel": "AN", "percorso": percorso}


def _motivi_export(ris: dict) -> list[dict]:
    """Motivi bloccanti di un risultato di esportazione (errori, quadri mancanti, parti non supportate), nell'ordine."""
    out = [{"messaggio": e.get("messaggio"), "percorso": e.get("percorso")} for e in ris.get("errori") or []]
    out += [{"messaggio": e.get("messaggio"), "percorso": e.get("percorso")} for e in ris.get("quadri_mancanti") or []]
    out += [{"messaggio": "parte non supportata dal programma: " + str(x), "percorso": None} for x in ris.get("non_supportato") or []]
    return [m for m in out if m["messaggio"]]


def motivi_file(sv, pid: str, dati: dict, export: dict) -> list[dict]:
    """Perche' il file telematico completo non si puo' generare ora; lista vuota se si puo'.

    Usa l'ultima esportazione se e' della versione corrente dei dati, altrimenti una generazione di prova identica a
    ``esporta`` (stessi allegati e fornitore) che non salva file ne' job."""
    forn = (dati.get("opzioni") or {}).get("fornitore") or {}
    cf = str(forn.get("cf") or "").strip().upper()
    if not cf:
        return [{"messaggio": "manca il codice fiscale del fornitore (intermediario o dichiarante): indicalo nel profilo",
                 "percorso": "opzioni.fornitore.cf"}]
    if export.get("stato") == "aggiornato":
        from .elaborati import TIPO_EXPORT
        j = sv._job_ultimo(TIPO_EXPORT, pid)
        if j and j["input"].get("scopo", "completo") == "completo":
            return _motivi_export(j["risultato"])
    from .telematico.esporta import ContestoExport, esporta_xml
    try:
        es = esporta_xml(dati, ContestoExport(cf_fornitore=cf, tipo_fornitore=str(forn.get("tipo") or "1"), scopo="completo",
                                              allegati=sv._allegati_export(pid, dati),
                                              impegno_codice=forn.get("impegno_codice"), data_impegno=forn.get("data_impegno")))
    except Exception as e:                  # es. allegato alterato: e' esso stesso il motivo (ma puo' essere passeggero)
        return [{"messaggio": str(e), "percorso": None, "passeggero": True}]
    if es.xml is not None and es.completo:
        return []
    return _motivi_export({"errori": [e.asdict() for e in es.errori], "quadri_mancanti": [e.asdict() for e in es.quadri_mancanti],
                           "non_supportato": list(es.non_supportato)})


def _azione_file(sv, pid: str, dati: dict, ex: dict) -> dict:
    try:
        motivi = motivi_file(sv, pid, dati, ex)
    except Exception as e:
        motivi = [{"messaggio": f"stato del file non calcolabile: {e}", "percorso": None, "passeggero": True}]
    if motivi:
        m = motivi[0]
        out = {"testo": "Il file non si può ancora generare: " + m["messaggio"], "altri": len(motivi) - 1,
               "livello": "problema", "dove": _dove(dati, m["percorso"])}
        if m.get("passeggero"):
            out["_passeggero"] = True       # errore di calcolo, non un dato: non si salva (cruscotto._stati)
        return out
    return {"testo": "Dati cambiati: rigenera il file telematico" if ex.get("stato") == "obsoleto" else "Genera il file telematico",
            "dove": {"sel": "FILE"}}


def _azione_invio(tr: dict) -> dict:
    st = tr.get("stato")
    if st in ("non_preparata", None):
        testo, livello = "Prepara la copia e inviala con Desktop Telematico", None
    elif tr.get("modalita") == "simulata":
        testo, livello = "Solo prova simulata: prepara la copia reale e inviala con Desktop Telematico", None
    elif st == "preparata":
        testo, livello = "Copia preparata: conferma e invia", None
    elif st == "confermata":
        testo, livello = "Copia confermata: inviala con Desktop Telematico e registra l'esito", None
    elif st == "in_invio":
        testo, livello = "Invio in corso o in attesa: registra l'esito dell'invio", None
    elif st == "rifiutata":
        testo, livello = "Invio rifiutato: correggi i dati e prepara di nuovo la copia", "problema"
    elif st == "obsoleta":
        testo, livello = "Copia superata (dati cambiati o copia sostituita): prepara di nuovo la copia", "problema"
    else:
        testo, livello = "Controlla lo stato dell'invio", None
    a = {"testo": testo, "dove": {"sel": "FILE"}}
    if livello:
        a["livello"] = livello
    return a


def _esito_negativo(ric: dict) -> str | None:
    """Ricevute successive alla registrazione con esito da gestire (Fascicolo I, p. PDF 5): pagamento negativo, volture
    parziali o negative, documenti contraddittori."""
    pag = str((ric or {}).get("pagamento") or "")
    vol = str((ric or {}).get("volture") or "")
    if pag == "negativo":
        return "Pagamento con esito negativo: verifica l'addebito e versa le imposte dovute"
    if pag.startswith("contraddittorio"):
        return "Ricevute di pagamento contraddittorie: controlla i documenti registrati"
    if vol in ("parziali", "negative"):
        return f"Volture {vol}: verifica la ricevuta e presenta le volture mancanti"
    if vol.startswith("contraddittorio"):
        return "Ricevute delle volture contraddittorie: controlla i documenti registrati"
    return None


def _azione_ricevute(ric: dict) -> dict:
    neg = _esito_negativo(ric)
    if neg and str((ric or {}).get("registrazione") or "").startswith("registrat"):
        return {"testo": neg, "livello": "problema", "dove": {"sel": "FILE"}}
    reg = str((ric or {}).get("registrazione") or "attesa")
    if reg.startswith("scartat"):
        return {"testo": "Dichiarazione scartata: leggi i motivi nella ricevuta, correggi e prepara di nuovo", "livello": "problema",
                "dove": {"sel": "FILE"}}
    if reg.startswith("contraddittorio"):
        return {"testo": "Ricevute di registrazione contraddittorie: controlla i documenti registrati", "livello": "problema",
                "dove": {"sel": "FILE"}}
    return {"testo": "Ricevuta di registrazione attesa", "dove": {"sel": "FILE"}}


def stato_pratica(sv, p: dict, oggi: date) -> dict:
    pid = p["id"]
    out = {"pratica_id": pid, "titolo": p["titolo"], "aggiornata": p.get("aggiornata"), "termine": _termine(p.get("data_decesso"), oggi),
           "tappe": {}, "azione": None, "errore": None}
    try:
        st = sv.stato_elaborati(pid)
        q = sv.quadri(pid)
        dati = sv.leggi(pid)["dati"]
    except Exception as e:                 # il cruscotto non deve mai bloccare la pagina iniziale
        out["errore"] = str(e)
        out["azione"] = {"testo": "Apri la pratica per verificarne lo stato", "dove": {"sel": "AN"}}
        try:
            out["cerca"] = testo_ricerca(sv.leggi(pid)["dati"])
        except Exception:
            out["cerca"] = str(p.get("titolo") or "").lower()
        return out
    try:
        out["termine"] = _termine(p.get("data_decesso"), oggi, _decorrenza(dati))
    except Exception:
        out["_passeggero"] = True
    ex, ct, tr = st["export"], st["controllo_ufficiale"], st["trasmissione"]
    rilievi = q.get("rilievi") or []
    fatto = {
        "dati": not rilievi,
        "file": ex.get("stato") == "aggiornato" and bool(ex.get("completo")),
        "controllo": ct.get("stato") == "positivo",
        "invio": tr.get("stato") in ("trasmessa", "trasmesso") and tr.get("modalita") != "simulata",
        "ricevute": False,
    }
    ric = {}
    if fatto["invio"]:
        try:
            inv = sv.invio_stato(pid)
            copie = inv.get("copie") or []
            copia = next((x for x in copie if x.get("job_id") == inv.get("copia_attiva")), copie[0] if copie else {})
            tid = (copia.get("dettaglio") or {}).get("tentativo_corrente")
            ric = sv.ricevute_stato(pid, tid) if tid else {}
            fatto["ricevute"] = (str(ric.get("registrazione", "")).startswith(("ricevut", "positiv", "registrat"))
                                 and not _esito_negativo(ric))
            out["ricevute"] = {k: ric.get(k) for k in ("registrazione", "pagamento", "volture")}
        except Exception:
            out["_passeggero"] = True        # stato delle ricevute non letto: si ricalcola alla prossima apertura
    corrente = next((t for t in TAPPE if not fatto[t]), None)
    out["_decorrenza"] = _decorrenza_sicura(dati)
    out["cerca"] = testo_ricerca(dati)
    out["tappe"] = {t: ("fatto" if fatto[t] else "corrente" if t == corrente else "da_fare") for t in TAPPE}
    out["completata"] = corrente is None
    if corrente == "dati":
        r = rilievi[0]
        altri = len(rilievi) - 1
        testo = str(r.get("messaggio") or "Completa i dati")
        out["azione"] = {"testo": testo[:1].upper() + testo[1:], "altri": altri, "codice": r.get("codice"),
                         "dove": {"sel": r.get("quadro") or "AN", "percorso": r.get("percorso")}}
    elif corrente == "file":
        # il motivo bloccante si calcola dopo, solo per le pratiche mostrate (cruscotto)
        out["azione"] = {"testo": "Genera il file telematico", "dove": {"sel": "FILE"}}
        out["_file_export"] = ex
    elif corrente == "controllo":
        testo = ("Carica l'esito del controllo eseguito a mano" if ct.get("stato_job") == "attesa_diagnostico"
                 else "Controllo ufficiale con rilievi: correggi e ripeti" if ct.get("stato") == "negativo"
                 else "Esegui il controllo ufficiale")
        out["azione"] = {"testo": testo, "dove": {"sel": "FILE"}}
        if ct.get("stato") == "negativo":
            out["azione"]["livello"] = "problema"
    elif corrente == "invio":
        out["azione"] = _azione_invio(tr)
    elif corrente == "ricevute":
        out["azione"] = _azione_ricevute(ric)
    else:
        out["azione"] = {"testo": "Pratica completata", "dove": {"sel": "FILE"}}
    if (out["azione"] or {}).get("livello") == "problema":
        out["tappe"][corrente] = "problema"
    return out


def _completa_file(sv, v: dict) -> bool:
    """Motivo per cui il file non si genera, per una pratica ferma alla tappa «file»; True se l'ha calcolato ora."""
    if "_file_export" not in v:
        return False
    ex = v.pop("_file_export")
    try:
        dati = sv.leggi(v["pratica_id"])["dati"]
    except Exception:                       # es. pratica eliminata nel frattempo: la pagina iniziale si carica lo stesso
        v["_passeggero"] = True
        v["azione"] = {"testo": "Apri la pratica per verificarne lo stato", "dove": {"sel": "AN"}}
        return False
    v["azione"] = _azione_file(sv, v["pratica_id"], dati, ex)
    if v["azione"].pop("_passeggero", False):
        v["_passeggero"] = True
    if v["azione"].get("livello") == "problema":
        v["tappe"]["file"] = "problema"
    return True


def _decorrenza_sicura(dati: dict) -> str | None:
    try:
        return _decorrenza(dati)
    except Exception:
        return None


def testo_ricerca(dati: dict) -> str:
    """Testo per la ricerca della pagina iniziale (0.6): cognome, nome e codice fiscale di ogni persona della pratica (defunto,
    eredi e altri soggetti), in minuscolo e separati da spazi."""
    parti = []
    for x in dati.get("persone") or []:
        if isinstance(x, dict):
            parti += [str(x.get(k) or "").strip() for k in ("cognome", "nome", "codice_fiscale")]
    return " ".join(s for s in parti if s).lower()


#: Formato di cio' che si salva in ``stato_pratiche``: cambiarlo quando cambia cio' che ``stato_pratica`` restituisce, cosi'
#: gli stati salvati da una versione precedente si ricalcolano.
FORMATO_STATO = "1"
_BLOCCHI: dict[str, threading.Lock] = {}
_BLOCCHI_GUARDIA = threading.Lock()


def _blocco(sv) -> threading.Lock:
    """Un calcolo alla volta per archivio (pagina iniziale ed eventuale preparazione all'avvio): il secondo aspetta e trova
    gli stati gia' salvati, invece di rifare lo stesso lavoro."""
    k = str(Path(sv.arch.db_path).resolve())
    with _BLOCCHI_GUARDIA:
        return _BLOCCHI.setdefault(k, threading.Lock())


def _globale(sv) -> str:
    """Parte della chiave comune a tutte le pratiche: formato, versioni del programma e delle regole, e le impostazioni che
    cambiano i rilievi (preferenze, per esempio ``visura_blocca``) o i dati proposti (profilo dello studio)."""
    from . import __version__, impostazioni
    from .versioni import VERSIONE_REGOLE
    try:
        imp = json.dumps([impostazioni.preferenze(sv.arch.base), impostazioni.profilo_studio(sv.arch.base)], sort_keys=True,
                         ensure_ascii=False, default=str)
    except Exception:                       # impostazioni non leggibili: chiave che non coincide mai, si ricalcola
        imp = "illeggibili " + uuid.uuid4().hex
    return f"{FORMATO_STATO}|{__version__}|{VERSIONE_REGOLE}|{hashlib.sha256(imp.encode('utf-8')).hexdigest()[:16]}"


def _impronte(c) -> dict[str, str]:
    """Impronta, per pratica, di cio' da cui dipende il suo stato: revisione dei dati; lavorazioni (file, controlli, stampe,
    copie, invii, ricevute, visure: stato, risultato, errore, ora); allegati. Una lettura per tabella. Tutte le lavorazioni di
    una pratica portano il suo id (anche quelle degli adattatori, per esempio il controllo ufficiale)."""
    acc: dict[str, "hashlib._Hash"] = {}

    def agg(pid, *parti):
        h = acc.get(pid)
        if h is None:
            h = acc[pid] = hashlib.sha256()
        h.update("\x1f".join("" if x is None else str(x) for x in parti).encode("utf-8") + b"\x1e")
    for r in c.execute("SELECT id, revisione FROM pratiche"):
        agg(r[0], "p", r[1])
    for r in c.execute("SELECT pratica_id, id, tipo, stato, risultato, errore, aggiornato FROM job WHERE pratica_id IS NOT NULL "
                       "ORDER BY pratica_id, id"):
        agg(*r[:1], "j", *r[1:])
    for r in c.execute("SELECT pratica_id, id, sha256, ruolo, origine_id, tipo_eg, finalita, persona_id, ts FROM allegati "
                       "ORDER BY pratica_id, id"):
        agg(*r[:1], "a", *r[1:])
    return {k: h.hexdigest() for k, h in acc.items()}


def _salva_stati(sv, nuovi: dict[str, tuple[str, dict]]) -> None:
    """Salva gli stati calcolati. E' solo una scorciatoia: se l'archivio e' occupato (o in sola consultazione) si rinuncia."""
    if not nuovi:
        return
    from .errori import ora
    try:
        with sv.arch.transazione() as c:
            presenti = {r[0] for r in c.execute("SELECT id FROM pratiche")}
            c.executemany("INSERT OR REPLACE INTO stato_pratiche VALUES(?,?,?,?)",
                          [(pid, chiave, json.dumps({k: x for k, x in v.items() if k != "_chiave"}, ensure_ascii=False), ora())
                           for pid, (chiave, v) in nuovi.items() if pid in presenti])
    except sqlite3.Error:
        pass


def _stati(sv, elenco: list[dict], oggi: date, limite: int, salvare: bool = True) -> list[dict]:
    """Stato di ogni pratica dell'elenco: quello salvato se ancora valido, altrimenti calcolato (e salvato se ``salvare``).
    Restituisce voci con i campi interni («_...»), ordinate: da lavorare per termine, poi completate, poi archiviate."""
    impronte, salvati = {}, {}
    if salvare:
        def leggi():
            with sv.arch.lettura() as c:
                return _impronte(c), {r[0]: (r[1], r[2]) for r in c.execute("SELECT pratica_id, chiave, stato FROM stato_pratiche")}
        try:
            impronte, salvati = leggi()
        except sqlite3.OperationalError as e:      # archivio ripristinato da un altro processo: tabelle 0.6 mancanti
            if not sv.arch.manca_tabella(e):
                raise
            sv.arch.assicura_aggiuntive()
            impronte, salvati = leggi()
    glob, giorno = (_globale(sv) if salvare else ""), oggi.isoformat()
    voci, nuovi = [], {}
    for p in elenco:
        chiave = glob + "|" + impronte.get(p["id"], "")
        v = None
        s = salvati.get(p["id"])
        if s is not None and s[0] == chiave:
            try:
                v = json.loads(s[1])
            except ValueError:
                v = None
            if v is not None and not (v.get("completata") or p.get("archiviata") or v.get("_giorno") == giorno):
                v = None                                  # da lavorare: vale solo per il giorno in cui e' stato calcolato
        if v is None:
            v = stato_pratica(sv, p, oggi)
            v["_giorno"] = giorno
            if not v.get("errore") and not v.get("_passeggero"):   # un errore puo' essere passeggero: non si salva
                nuovi[p["id"]] = (chiave, v)
        v.update(pratica_id=p["id"], titolo=p["titolo"], aggiornata=p.get("aggiornata"), archiviata=p.get("archiviata"),
                 termine=_termine(p.get("data_decesso"), oggi, v.get("_decorrenza")))
        v["_chiave"] = chiave
        voci.append(v)
    # prima le pratiche da lavorare con il termine piu' vicino; poi le complete; in fondo le archiviate. La scelta delle
    # pratiche per cui calcolare il motivo del file avviene DOPO l'ordinamento.
    voci.sort(key=lambda v: (bool(v.get("archiviata")), bool(v.get("completata")), (v["termine"] or {}).get("giorni", 10**6)))
    for v in voci[:limite]:
        if not v.get("archiviata") and _completa_file(sv, v) and not v.get("errore") and not v.get("_passeggero"):
            nuovi[v["pratica_id"]] = (v["_chiave"], v)
        elif v.get("_passeggero"):
            nuovi.pop(v["pratica_id"], None)              # appena calcolata ma con un errore di calcolo: non si salva
    if salvare:
        _salva_stati(sv, nuovi)
    return voci


def _pubblica(v: dict) -> dict:
    """Voce per l'interfaccia: senza i campi interni; se il motivo del file non e' stato calcolato, un invito ad aprirla."""
    out = {k: x for k, x in v.items() if not k.startswith("_")}
    if "_file_export" in v:
        out["azione"] = {"testo": "Apri la pratica e verifica se il file telematico si puo' generare", "dove": {"sel": "FILE"}}
    return out


def cruscotto(sv, limite: int = 12, oggi: date | None = None, tutte: bool = False) -> dict:
    """Stato delle pratiche, le piu' urgenti prima. ``tutte``: la pagina iniziale mostra ogni pratica in un solo elenco; il motivo
    preciso per cui il file non si genera (calcolo piu' costoso) resta solo per le prime ``limite``. Ogni voce ha anche
    ``cerca`` (testo per la ricerca: nomi e codici fiscali delle persone) e ``archiviata`` (data o None)."""
    oggi = oggi or date.today()
    if getattr(sv, "arch", None) is None:          # servizio ridotto (prove): niente stati salvati
        voci = [_pubblica(v) for v in _stati(sv, sv.elenca(), oggi, limite, salvare=False)]
    else:
        with _blocco(sv), sv.arch.sessione_letture():
            voci = [_pubblica(v) for v in _stati(sv, sv.elenca(), oggi, limite)]
    mostrate, nascoste = voci[:limite], voci[limite:]
    if tutte:
        mostrate, nascoste = voci, []
    return {"oggi": oggi.isoformat(), "tappe": [{"id": t, "nome": NOMI[t]} for t in TAPPE], "pratiche": mostrate,
            "totale": len(voci), "altre": len(nascoste),
            "altre_da_lavorare": sum(1 for v in nascoste if not v.get("completata") and not v.get("archiviata")),
            "nota": "Termine: dodici mesi dalla decorrenza indicata nel frontespizio o, se manca, dalla data del decesso."}


STATI_TAPPA = {"fatto": "fatto", "corrente": "in corso", "da_fare": "da fare", "problema": "problema"}


def _it(iso: str | None) -> str:
    d = _data((iso or "")[:10])
    return d.strftime("%d/%m/%Y") if d else ""


def csv_elenco(sv, oggi: date | None = None) -> str:
    """Elenco di tutte le pratiche per Excel (versione 0.4): stesso ordine e stessi stati della pagina iniziale. Separatore «;»,
    UTF-8 con BOM, celle protette dalle formule come nel brogliaccio."""
    import csv
    import io
    from .brogliaccio import _cella
    c = cruscotto(sv, oggi=oggi, tutte=True)
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    colonne = ["Pratica", "Data di riferimento del termine", "Termine di presentazione", "Giorni al termine", "Stato",
               *[NOMI[t] for t in TAPPE], "Prossima azione", "Ultima modifica"]
    w.writerow(colonne)
    for v in c["pratiche"]:
        t = v.get("termine") or {}
        giorni = "" if t.get("giorni") is None else str(int(t["giorni"]))   # numero intero: resta numero anche se negativo
        w.writerow([giorni if i == 3 else _cella("", x) for i, x in enumerate((
            v["titolo"], _it(t.get("dal")), _it(t.get("data")), giorni,
            "completata" if v.get("completata") else "da lavorare",
            *[STATI_TAPPA.get((v.get("tappe") or {}).get(k), "") for k in TAPPE],
            (v.get("azione") or {}).get("testo", ""), _it(v.get("aggiornata"))))])
    return "﻿" + out.getvalue()
