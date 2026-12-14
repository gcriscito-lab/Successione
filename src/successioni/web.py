"""Interfaccia locale: API JSON + pagina unica. Solo 127.0.0.1, token di sessione, controllo Host/Origin."""
from __future__ import annotations

import asyncio
import secrets
import os
import sqlite3
import tempfile
import threading
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from . import __version__, pdfa, quadri as Q, schema as S
from .errori import DatiNonValidi, ErroreServizio, NonTrovato
from .servizio import Servizio

STATIC = Path(__file__).parent / "static"
TIPI = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".svg": "image/svg+xml", ".woff2": "font/woff2"}


# Limiti di dimensione dei corpi in ingresso, verificati leggendo a blocchi (il corpo non viene caricato tutto prima del controllo).
# - allegati (documenti del quadro EG, scansioni comprese): 100 MB per caricamento; il programma poi li converte, riduce o
#   suddivide per il limite telematico di 5 MB per file;
# - import di un file telematico SUC13: 60 MB (i file reali con allegati EG arrivano a 24 MB; gli allegati non si importano,
#   ma il file va letto per intero);
# - ricevute dell'Agenzia: 20 MB (stesso limite del servizio).
LIMITE_ALLEGATO = 100 * 1024 * 1024
LIMITE_IMPORT_XML = 60 * 1024 * 1024
LIMITE_RICEVUTA = 20_000_000
_CARATTERI_VIETATI = set(':*?"<>|/\\') | {chr(i) for i in range(32)}
_NOMI_RISERVATI = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class RichiestaRifiutata(Exception):
    """Richiesta respinta prima di arrivare al servizio (dimensione, nome di file), con stato HTTP e messaggio per l'utente."""

    def __init__(self, stato: int, codice: str, messaggio: str):
        super().__init__(messaggio)
        self.stato, self.codice, self.messaggio = stato, codice, messaggio


def nome_file_valido(nome: str | None) -> str:
    """Nome del file caricato, senza cartelle; rifiuta nomi vuoti o non validi per Windows (anche «x.pdf:ads», flusso NTFS)."""
    nome = (nome or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not nome.strip(" ."):
        raise RichiestaRifiutata(400, "NOME_FILE_NON_VALIDO", "nome del file mancante: scegli di nuovo il file da caricare")
    vietati = sorted({c for c in nome if c in _CARATTERI_VIETATI})
    if vietati:
        leggibili = " ".join(c if ord(c) >= 32 else "carattere di controllo" for c in vietati)
        raise RichiestaRifiutata(400, "NOME_FILE_NON_VALIDO", f"il nome del file contiene caratteri non ammessi da Windows ({leggibili}): "
                                 "rinomina il file e riprova")
    if nome.endswith((" ", ".")) or nome.split(".", 1)[0].strip().upper() in _NOMI_RISERVATI:
        raise RichiestaRifiutata(400, "NOME_FILE_NON_VALIDO", "nome del file non ammesso da Windows (nome riservato o finale con "
                                 "punto o spazio): rinomina il file e riprova")
    return nome


def _troppo_grande(massimo: int, cosa: str) -> RichiestaRifiutata:
    return RichiestaRifiutata(413, "FILE_TROPPO_GRANDE", f"{cosa} troppo grande: il limite e' {massimo // (1024 * 1024)} MB")


def _controlla_lunghezza(request: Request, massimo: int, cosa: str):
    try:
        dichiarata = int(request.headers.get("content-length") or 0)
    except ValueError:
        raise RichiestaRifiutata(400, "RICHIESTA_NON_VALIDA", "intestazione Content-Length non valida") from None
    if dichiarata > massimo:
        raise _troppo_grande(massimo, cosa)


async def corpo_limitato(request: Request, massimo: int, cosa: str) -> bytes:
    """Legge il corpo a blocchi e si ferma appena supera `massimo`."""
    _controlla_lunghezza(request, massimo, cosa)
    parti, n = [], 0
    async for blocco in request.stream():
        n += len(blocco)
        if n > massimo:
            raise _troppo_grande(massimo, cosa)
        parti.append(blocco)
    return b"".join(parti)


def richiesta_limitata(request: Request, massimo: int, cosa: str) -> Request:
    """Stessa richiesta, ma la ricezione del corpo (anche durante l'analisi multipart) si interrompe oltre `massimo`."""
    _controlla_lunghezza(request, massimo, cosa)
    ricevuti = 0

    async def receive():
        nonlocal ricevuti
        m = await request.receive()
        if m.get("type") == "http.request":
            ricevuti += len(m.get("body", b""))
            if ricevuti > massimo:
                raise _troppo_grande(massimo, cosa)
        return m
    return Request(request.scope, receive)


_CICLI = threading.local()


async def _attendi(ricevi):
    return await ricevi()


def errore_archivio(e: sqlite3.OperationalError) -> JSONResponse:
    """Errore di SQLite come errore di servizio comprensibile: archivio occupato (503, riprovabile) o non disponibile."""
    testo = str(e).lower()
    if "locked" in testo or "busy" in testo:
        return JSONResponse({"codice": "ARCHIVIO_OCCUPATO", "messaggio": "L'archivio e' occupato da un'altra operazione (per "
                             "esempio Claude, un backup o un'altra finestra): l'operazione non e' stata completata. Riprova "
                             "tra qualche secondo."}, status_code=503, headers={"Retry-After": "5"})
    return JSONResponse({"codice": "ARCHIVIO_NON_DISPONIBILE", "messaggio": "L'archivio non e' accessibile in questo "
                         f"momento ({str(e)[:200]}): controlla che la cartella dei dati sia raggiungibile e riprova; se il "
                         "problema resta, esegui la Diagnosi."}, status_code=503)


def errore_file(e: OSError) -> JSONResponse:
    """Errore del sistema operativo su un file (aperto in un altro programma, disco pieno, cartella non accessibile)."""
    dove = f" ({e.filename})" if getattr(e, "filename", None) else ""
    causa = e.strerror or type(e).__name__
    if isinstance(e, PermissionError):
        return JSONResponse({"codice": "FILE_IN_USO", "messaggio": f"Un file necessario e' in uso o non accessibile{dove}: "
                             f"{causa}. Chiudi il programma che lo tiene aperto (per esempio il lettore PDF) e riprova."},
                            status_code=409)
    return JSONResponse({"codice": "ERRORE_FILE", "messaggio": f"Operazione su file non riuscita{dove}: {causa}. Controlla "
                         "lo spazio su disco e la cartella dei dati, poi riprova."}, status_code=503)


class IntestazioniSicurezza:
    """Le pagine del programma si possono incorporare solo in se stesse (anteprima interna dei documenti, versione 0.4): un sito
    esterno aperto nello stesso browser non puo' mostrarle in un riquadro per far cliccare l'utente a sua insaputa."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def invia(messaggio):
            if messaggio["type"] == "http.response.start":
                messaggio["headers"] = [*messaggio.get("headers", []), (b"x-frame-options", b"SAMEORIGIN"),
                                        (b"content-security-policy", b"frame-ancestors 'self'")]
            await send(messaggio)
        await self.app(scope, receive, invia)


def strutturati_completi() -> dict:
    """Campi a scelta guidata: i codici ufficiali generati dagli XSD (`codici.py`) e, con precedenza, le voci scritte a mano."""
    from . import codici
    return {**codici.strutturati(), **S.STRUTTURATI}


def crea_app(servizio: Servizio | None = None, token: str | None = None, porta: int = 8765,
             ammetti_host_di_prova: bool = False) -> Starlette:
    sv = servizio or Servizio()
    token = token or secrets.token_urlsafe(24)
    host_ok = {f"127.0.0.1:{porta}", f"localhost:{porta}"} | ({"testserver"} if ammetti_host_di_prova else set())

    # Il cookie porta il numero di porta: due interfacce aperte (es. archivio di prova 8765 e reale 8766) non si sovrascrivono
    # il cookie a vicenda (i cookie valgono per 127.0.0.1 a prescindere dalla porta).
    cookie = f"successioni_{porta}"

    def token_valido(request: Request, query_ammessa: bool = False) -> bool:
        if secrets.compare_digest(request.cookies.get(cookie, ""), token):
            return True
        if secrets.compare_digest(request.headers.get("x-successioni-token", ""), token):
            return True
        # Token nell'indirizzo (?t=): solo sulla pagina principale (che imposta il cookie e reindirizza) e su /api/info, letto dal
        # lanciatore per sapere se la sessione e' attiva. Con l'host di prova di TestClient («testserver», mai usato da un browser
        # reale) resta accettato ovunque per le prove automatiche.
        if query_ammessa or (ammetti_host_di_prova and request.headers.get("host") == "testserver"):
            return secrets.compare_digest(request.query_params.get("t", ""), token)
        return False

    def controllo(request: Request, query_ammessa: bool = False):
        if request.headers.get("host", "") not in host_ok:
            return JSONResponse({"codice": "HOST_NON_AMMESSO"}, status_code=403)
        if not token_valido(request, query_ammessa):
            return JSONResponse({"codice": "NON_AUTORIZZATO", "messaggio": "sessione non valida: chiudi e riapri "
                                 "Successioni"}, status_code=401)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and origin.split("://", 1)[-1] not in host_ok:
                return JSONResponse({"codice": "ORIGINE_NON_AMMESSA"}, status_code=403)
        return None

    def api(fn, query_ammessa: bool = False):
        async def w(request: Request):
            if (r := controllo(request, query_ammessa)) is not None:
                return r
            try:
                return await in_thread(fn, request)
            except RichiestaRifiutata as e:
                return JSONResponse({"codice": e.codice, "messaggio": e.messaggio}, status_code=e.stato)
            except NonTrovato as e:
                return JSONResponse(e.asdict(), status_code=404)
            except ErroreServizio as e:
                return JSONResponse(e.asdict(), status_code=409 if e.codice == "CONFLITTO_REVISIONE" else 422)
            except (ValueError, KeyError, TypeError, AttributeError) as e:   # JSON malformato, campo mancante o di tipo errato
                return JSONResponse({"codice": "RICHIESTA_NON_VALIDA", "messaggio": "richiesta non valida: " + (str(e) or type(e).__name__)[:200]}, status_code=422)
            except sqlite3.OperationalError as e:
                return errore_archivio(e)
            except OSError as e:
                return errore_file(e)
        return w

    async def in_thread(fn, request: Request):
        """Esegue l'endpoint (async, ma con chiamate sincrone al servizio: Ghostscript, Java, backup, PDF/A, SQLite) in un
        thread di lavoro, con un proprio ciclo di eventi: il ciclo principale resta libero e le altre richieste
        dell'interfaccia non aspettano. La lettura del corpo della richiesta (anche a blocchi, con i limiti di dimensione)
        passa dal ciclo principale; tutta l'operazione usa una sola connessione di lettura (``sessione_letture``)."""
        principale = asyncio.get_running_loop()
        originale = request.receive

        async def ricevi():
            return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(_attendi(originale), principale))

        def esegui():
            with sv.arch.sessione_letture():
                if (ciclo := getattr(_CICLI, "runner", None)) is None:   # un ciclo per thread di lavoro, riusato (~3 ms)
                    ciclo = _CICLI.runner = asyncio.Runner()
                out = ciclo.run(fn(Request(request.scope, ricevi)))
                return out if hasattr(out, "status_code") else JSONResponse(out)
        return await run_in_threadpool(esegui)

    def imposta_cookie(resp):
        resp.set_cookie(cookie, token, httponly=True, samesite="strict", path="/")
        return resp

    async def home(request: Request):
        if request.headers.get("host", "") not in host_ok:
            return JSONResponse({"codice": "HOST_NON_AMMESSO"}, status_code=403)
        if "t" in request.query_params:
            # il token dell'indirizzo diventa cookie e sparisce dalla barra degli indirizzi e dalla cronologia
            if not (secrets.compare_digest(request.query_params.get("t", ""), token) or token_valido(request)):
                return pagina_non_autorizzata()
            return imposta_cookie(RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"}))
        if not token_valido(request):
            return pagina_non_autorizzata()
        resp = HTMLResponse((STATIC / "index.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})
        return imposta_cookie(resp)

    def pagina_non_autorizzata():
        return HTMLResponse("<!doctype html><meta charset=utf-8><title>Successioni</title><p>Sessione non valida o scaduta. "
                            "Chiudi e riapri <b>Successioni</b> dal collegamento sul Desktop o dal menu Start: "
                            "si aprira' da solo l'indirizzo corretto.</p>", status_code=401)

    async def statico(request: Request):
        if (r := controllo(request)) is not None:
            return r
        nome = request.path_params["nome"]
        radice = STATIC.resolve()
        f = (radice / nome).resolve()
        if ("/" in nome or "\\" in nome or ":" in nome or nome.startswith(".")
                or f.parent != radice or f.suffix not in TIPI or not f.is_file()):
            return JSONResponse({"codice": "NON_TROVATO"}, status_code=404)
        return Response(f.read_bytes(), media_type=TIPI[f.suffix], headers={"Cache-Control": "no-store"})

    @api
    async def quadri(request):
        return sv.quadri(request.path_params["pid"])

    async def info(request):
        from .versioni import versioni
        from . import impostazioni
        return {"versione": __version__, "versioni": versioni(), "archivio": str(sv.arch.base), "pid": os.getpid(),
                "pdfa": {"ghostscript": bool(pdfa.trova_gs()), "veraPDF": bool(pdfa.trova_verapdf())},
                "claude": impostazioni.stato_claude(sv.arch.base)}   # 11/12/2026: indicatore «Claude: sola lettura / puo' modificare»
    info = api(info, query_ammessa=True)   # il lanciatore verifica la sessione con /api/info?t=...

    @api
    async def cruscotto_api(request):
        from . import cruscotto
        return cruscotto.cruscotto(sv, tutte=request.query_params.get("tutte") == "1")   # pagina iniziale: tutte le pratiche

    @api
    async def guida_api(request):
        from . import guida
        return guida.elenco()

    @api
    async def guida_documento(request):
        from . import guida
        from urllib.parse import quote
        dati = guida.file_documento(request.path_params["doc"])
        return Response(dati, media_type="application/pdf", headers={
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(request.path_params["doc"] + ".pdf"), "Cache-Control": "no-store"})

    @api
    async def informazioni_api(request):
        from . import guida
        return guida.informazioni(sv.arch)

    @api
    async def schema_(request):
        from .collegamenti.invio import TIPI_RICEVUTA
        from . import codici, etichette as E
        return {**E.per_api(), "collezioni": S.COLLEZIONI, "quadri": Q.QUADRI, "predefiniti": list(Q.PREDEFINITI), "aiuti": {**S.AIUTI, **S.AIUTI_INTERFACCIA},
                "strutturati": strutturati_completi(), "suggerimenti": codici.suggerimenti(), "tipi_ricevuta": TIPI_RICEVUTA,
                "province_tavolari": list(Q.PROVINCE_TAVOLARI)}

    @api
    async def elenca(request):
        return sv.elenca()

    @api
    async def crea(request):
        b = await request.json()
        return sv.crea_pratica(b["titolo"], chiave=b.get("chiave"), iniziali=b.get("iniziali"))

    @api
    async def leggi(request):
        rev = request.query_params.get("revisione")
        return sv.leggi(request.path_params["pid"], int(rev) if rev else None)

    @api
    async def aggiorna(request):
        b = await request.json()
        return sv.aggiorna(request.path_params["pid"], b["revisione_attesa"], b["operazioni"],
                           chiave=b.get("chiave"), autore="utente", canale="gui")

    @api
    async def revisioni(request):
        return sv.revisioni(request.path_params["pid"])

    @api
    async def differenze(request):
        q = request.query_params
        return sv.differenze(request.path_params["pid"], int(q["da"]), int(q["a"]))

    @api
    async def ripristina(request):
        b = await request.json()
        return sv.ripristina_revisione(request.path_params["pid"], b["revisione_attesa"], b["a_revisione"])

    @api
    async def verifica(request):
        return sv.verifica(request.path_params["pid"])

    @api
    async def allegati(request):
        return sv.elenca_allegati(request.path_params["pid"])

    @api
    async def carica(request):
        form = await richiesta_limitata(request, LIMITE_ALLEGATO, "documento").form()
        try:
            f = form.get("file")
            if f is None or isinstance(f, str):
                raise RichiestaRifiutata(400, "FILE_MANCANTE", "nessun file nella richiesta: scegli il file da caricare")
            nome = nome_file_valido(f.filename)
            with tempfile.TemporaryDirectory() as t:
                p = Path(t) / nome
                with p.open("wb") as out:
                    while blocco := await f.read(1024 * 1024):
                        out.write(blocco)
                if p.stat().st_size == 0:
                    raise RichiestaRifiutata(400, "FILE_VUOTO", f"il file «{nome}» e' vuoto")
                return sv.acquisisci_file(request.path_params["pid"], p, tipo_eg=form.get("tipo_eg") or None,
                                          finalita=form.get("finalita") or None, nome=nome, uso=form.get("uso") or "eg")
        finally:
            await form.close()

    @api
    async def esporta(request):
        b = await request.json() if (await request.body()) else {}
        return sv.esporta(request.path_params["pid"], cf_fornitore=b.get("cf_fornitore"), scopo=b.get("scopo", "completo"))

    @api
    async def elaborati(request):
        return sv.stato_elaborati(request.path_params["pid"])

    @api
    async def scarica_xml(request):
        xml, j = sv.file_export(request.path_params["pid"], request.query_params.get("job"))
        return Response(xml, media_type="application/xml", headers={"Content-Disposition":
                        f'attachment; filename="successione_rev{j["input"]["revisione"]}{"" if j["risultato"].get("completo") else "_bozza"}.xml"', "Cache-Control": "no-store"})

    @api
    async def stampa(request):
        from .stampa import prospetto
        pid = request.path_params["pid"]
        xml, j = sv.file_export(pid, request.query_params.get("job"))
        r = j["risultato"]
        return HTMLResponse(prospetto(xml, titolo=sv.leggi(pid)["titolo"], revisione=j["input"]["revisione"],
                                     sha256=r["xml_sha256"], completo=r["completo"]), headers={"Cache-Control": "no-store"})

    @api
    async def prospetto_cliente_api(request):
        """Riepilogo stampabile per gli eredi, letto dall'ultimo file generato (stessi importi della dichiarazione)."""
        from . import carta_intestata
        from .prospetto_cliente import html as prospetto_html
        pid = request.path_params["pid"]
        xml, j = sv.file_export(pid)
        stato = sv.stato_elaborati(pid)["export"]
        studio = carta_intestata.dati_studio(sv.arch.base)
        return HTMLResponse(prospetto_html(xml, titolo=sv.leggi(pid)["titolo"], studio=studio, revisione=j["input"]["revisione"],
                                           completo=bool(j["risultato"].get("completo")), obsoleto=stato.get("stato") == "obsoleto"),
                            headers={"Cache-Control": "no-store"})

    @api
    async def brogliaccio_csv(request):
        """Brogliaccio dei beni e delle quote in CSV per Excel (voce 23 dell'analisi del 07/11/2026)."""
        from . import brogliaccio as BR
        d = sv.leggi(request.path_params["pid"])
        return Response(BR.csv_testo(d["dati"]).encode("utf-8"), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="brogliaccio_rev{d["revisione"]}.csv"', "Cache-Control": "no-store"})

    @api
    async def brogliaccio_html(request):
        from . import brogliaccio as BR
        d = sv.leggi(request.path_params["pid"])
        from . import carta_intestata
        return HTMLResponse(BR.html(d["dati"], titolo=d["titolo"], revisione=d["revisione"],
                                    studio=carta_intestata.dati_studio(sv.arch.base)), headers={"Cache-Control": "no-store"})

    @api
    async def diagnosi_api(request):
        from . import strumenti
        return strumenti.diagnosi(sv.arch)

    @api
    async def pulizia_api(request):
        from . import pulizia
        return pulizia.pulisci(sv.arch.base, forzata=True)

    @api
    async def backup_crea(request):
        return sv.backup_archivio("manuale")

    @api
    async def backup_elenco(request):
        return sv.elenco_backup()

    @api
    async def scarica_dcm(request):
        from urllib.parse import quote
        dcm, m = sv.file_controllato_dcm(request.path_params["pid"])
        return Response(dcm, media_type="application/octet-stream", headers={"Content-Disposition":
                        "attachment; filename*=UTF-8''" + quote(m["nome"] or "file_controllato.dcm", safe=""),
                        "Cache-Control": "no-store"})

    @api
    async def stampa_modello_api(request):
        return sv.stampa_modello(request.path_params["pid"])

    @api
    async def scarica_stampa_modello(request):
        pdf, j = sv.file_stampa_modello(request.path_params["pid"])
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition":
                        f'inline; filename="modello_successione_{j["id"]}.pdf"', "Cache-Control": "no-store"})

    @api
    async def elenco_csv(request):
        from datetime import date as _date
        from . import cruscotto as CRU
        testo = CRU.csv_elenco(sv)
        return Response(testo.encode("utf-8"), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="elenco_pratiche_{_date.today().isoformat()}.csv"', "Cache-Control": "no-store"})

    @api
    async def copia_anonima_api(request):
        from .anonimizza import copia_anonima
        b = await corpo(request)
        return copia_anonima(sv, request.path_params["pid"], chiave=b.get("chiave"))

    @api
    async def preventivo_api(request):
        from . import carta_intestata
        from .preventivo import html as prev_html
        studio = carta_intestata.dati_studio(sv.arch.base)
        testo = prev_html(sv, request.path_params["pid"], request.query_params.get("tipo", "preventivo"), studio)
        return HTMLResponse(testo, headers={"Cache-Control": "no-store"})

    @api
    async def tabelle_api(request):
        from .tabelle import NOTA, tabelle
        return {"tabelle": tabelle(), "nota": NOTA}

    @api
    async def fascicolo_api(request):
        from .fascicolo import fascicolo
        pdf, _ = fascicolo(sv, request.path_params["pid"])
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition":
                        'inline; filename="fascicolo_cliente.pdf"', "Cache-Control": "no-store"})

    @api
    async def scarica_copia(request):
        from .collegamenti.base import DepositoArtefatti
        ad = sv._adattatore_invio("manuale")
        j = ad.job.leggi(request.path_params["cid"], "invio_copia")
        a = next((a for a, m in zip(j["risultato"]["artefatti"], j["input"]["manifest"]) if m["ruolo"] == "telematico"), None)
        if a is None:
            raise NonTrovato("la copia non contiene il file telematico")
        return Response(DepositoArtefatti(sv.arch).leggi(a), media_type="application/xml",
                        headers={"Content-Disposition": 'attachment; filename="copia_congelata.xml"', "Cache-Control": "no-store"})

    @api
    async def controllo_ufficiale_api(request):
        return sv.controllo_ufficiale_pratica(request.path_params["pid"])

    @api
    async def diagnostico_controllo(request):
        """Esito del controllo eseguito a mano con il programma dell'Agenzia: .dgn, _logSchema.xml e .wri (facoltativo)."""
        form = await richiesta_limitata(request, 3 * LIMITE_RICEVUTA, "esito del controllo").form()
        try:
            async def leggi(campo, obbligatorio=True):
                f = form.get(campo)
                if f is None or isinstance(f, str):
                    if obbligatorio:
                        raise RichiestaRifiutata(400, "FILE_MANCANTE", f"manca il file «{campo}» dell'esito del controllo")
                    return None
                nome_file_valido(f.filename)
                return await f.read()
            return sv.registra_diagnostico_controllo(
                request.path_params["pid"], dgn=await leggi("dgn"), log_schema=await leggi("log_schema"),
                wri=await leggi("wri", False), conferma_associazione=form.get("conferma_associazione") in ("1", "true", "on"))
        finally:
            await form.close()

    @api
    async def suddividi(request):
        return sv.suddividi_allegato(request.path_params["aid"])

    @api
    async def converti(request):
        return sv.prepara_pdfa(request.path_params["aid"], sostituisci_originale=True)

    @api
    async def elimina_allegato_api(request):
        return sv.elimina_allegato(request.path_params["aid"])

    @api
    async def albero_stato(request):
        return sv.stato_albero_genealogico(request.path_params["pid"])

    @api
    async def albero_genera(request):
        b = await request.json() if (await request.body()) else {}
        return sv.genera_albero_genealogico(request.path_params["pid"], sostituisci_manuale=b.get("sostituisci_manuale") is True,
                                            forza=b.get("forza") is True)

    @api
    async def file_allegato_api(request):
        """Anteprima di un allegato (PDF o TIFF) nel browser; solo lettura dal deposito della pratica."""
        dati, r = sv.file_allegato(request.path_params["aid"])
        tipo = "application/pdf" if dati[:5] == b"%PDF-" else "image/tiff" if dati[:4] in (b"II*\x00", b"MM\x00*") else "application/octet-stream"
        nome = "".join(ch if ch.isascii() and (ch.isalnum() or ch in "._-") else "_" for ch in (r.get("nome") or "")) or "allegato"
        return Response(dati, media_type=tipo, headers={"Content-Disposition": f'inline; filename="{nome}"',
                                                        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    # ---------------------------------------------------------------- fonte del dato (fonti.py)
    @api
    async def documenti_lavoro_api(request):
        return sv.documenti_lavoro(request.path_params["pid"])

    @api
    async def fonti_api(request):
        pid = request.path_params["pid"]
        if request.method == "GET":
            q = request.query_params
            return sv.fonti_pratica(pid, q.get("stato") or None, q.get("quadro") or None)
        b = await request.json()
        return sv.proponi_fonti(pid, b["fonti"], chiave=b.get("chiave"), autore="utente", canale="gui")

    @api
    async def fonti_conferma_api(request):
        b = await request.json()
        if b.get("quadro"):
            return sv.conferma_fonti_quadro(request.path_params["pid"], b["quadro"])
        return sv.conferma_fonti(request.path_params["pid"], b["fonti"])

    @api
    async def fonti_rifiuta_api(request):
        b = await request.json()
        return sv.rifiuta_fonti(request.path_params["pid"], b["fonti"])

    @api
    async def fonti_prospetto_api(request):
        from .prospetto_fonti import prospetto_pdf
        pdf = prospetto_pdf(sv, request.path_params["pid"])
        return Response(pdf, media_type="application/pdf", headers={
            "Content-Disposition": 'inline; filename="dati_e_fonti.pdf"', "Cache-Control": "no-store"})

    # ---------------------------------------------------------------- quadratura (quadratura_servizio.py)
    @api
    async def riscontri_api(request):
        pid = request.path_params["pid"]
        if request.method == "GET":
            q = request.query_params
            return sv.riscontri_pratica(pid, q.get("stato") or None, q.get("tipo") or None)
        b = await request.json()
        return sv.proponi_riscontri(pid, b["riscontri"], chiave=b.get("chiave"), autore="utente", canale="gui")

    @api
    async def riscontri_conferma_api(request):
        b = await request.json()
        return sv.conferma_riscontri(request.path_params["pid"], b["riscontri"])

    @api
    async def riscontri_rifiuta_api(request):
        b = await request.json()
        return sv.rifiuta_riscontri(request.path_params["pid"], b["riscontri"])

    @api
    async def riscontri_collega_api(request):
        b = await request.json()
        return sv.collega_riscontro(request.path_params["pid"], b["riscontro_id"], b["righe"])

    @api
    async def quadratura_api(request):
        return sv.quadratura(request.path_params["pid"])

    @api
    async def quadratura_prospetto_api(request):
        pdf = sv.prospetto_quadratura_pdf(request.path_params["pid"])
        return Response(pdf, media_type="application/pdf", headers={
            "Content-Disposition": 'inline; filename="prospetto_di_quadratura.pdf"', "Cache-Control": "no-store"})

    @api
    async def allegato_testo_api(request):
        aid = request.path_params["aid"]
        if request.method == "POST":                 # lettura con l'OCR delle pagine senza testo (solo dall'interfaccia)
            return sv.leggi_testo_ocr(aid)
        q = request.query_params.get("pagina")
        return sv.testo_pagina(aid, int(q)) if q else sv.testo_documento(aid)

    @api
    async def allegato_pagina_png_api(request):
        png = sv.immagine_pagina(request.path_params["aid"], int(request.path_params["n"]))
        return Response(png, media_type="image/png", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @api
    async def allegato_uso_api(request):
        b = await request.json()
        return sv.imposta_uso_allegato(request.path_params["aid"], b["uso"])

    @api
    async def riordina_allegati_api(request):
        return sv.riordina_allegati(request.path_params["pid"])

    @api
    async def valori_catastali_api(request):
        return sv.valori_catastali(request.path_params["pid"])

    @api
    async def anteprima_quadri_api(request):
        return sv.anteprima_quadri(request.path_params["pid"])

    @api
    async def importa(request):
        dati = await corpo_limitato(request, LIMITE_IMPORT_XML, "file da importare")
        if not dati:
            raise ValueError("file vuoto")
        return sv.importa_xml_telematico(dati, titolo=request.query_params.get("titolo") or None)

    @api
    async def impostazioni_leggi(request):
        from . import impostazioni
        return impostazioni.stato()

    @api
    async def impostazioni_salva(request):
        from . import impostazioni
        b = await request.json()
        return impostazioni.salva(b.get("modifiche", {}), interfaccia=b.get("interfaccia"), profilo=b.get("profilo"),
                                   preferenze_nuove=b.get("preferenze"), intestazione=b.get("intestazione"))

    async def corpo(request):
        return await request.json() if (await request.body()) else {}

    @api
    async def calcolatrice_api(request):
        # calcolatrice rapida: stima su una pratica sintetica in memoria, nessuna scrittura nell'archivio
        import json
        from . import calcolatrice
        b = json.loads(await corpo_limitato(request, 200_000, "dati della calcolatrice") or b"{}")
        if not isinstance(b, dict):
            raise DatiNonValidi("i dati della calcolatrice devono essere un oggetto con data del decesso, eredi e beni")
        if b.get("azione") == "pratica_iniziale":
            return calcolatrice.pratica_iniziale(b)
        return calcolatrice.stima(b)

    @api
    async def codice_comune_api(request):
        """Codice catastale dal nome del comune (tabelle del componente SUC13 configurato), per la scheda dell'immobile."""
        from .codice_fiscale import cerca_codice_comune
        return cerca_codice_comune(request.query_params.get("nome", ""), request.query_params.get("provincia"))

    @api
    async def cf_decodifica(request):
        from .codice_fiscale import decodifica
        return decodifica(request.query_params.get("cf", ""), ruolo=request.query_params.get("ruolo"))

    @api
    async def invio_stato(request):
        return sv.invio_stato(request.path_params["pid"])

    @api
    async def invio_prepara(request):
        b = await corpo(request)
        return sv.invio_prepara(request.path_params["pid"], chiave=b.get("chiave_richiesta"))

    @api
    async def invio_conferma(request):
        b = await corpo(request)
        return sv.invio_conferma(request.path_params["cid"], str(b.get("impronta", "")), utente=str(b.get("utente") or "utente"),
                                 canale="gui")

    @api
    async def invio_trasmetti(request):
        b = await corpo(request)
        return sv.invio_trasmetti(request.path_params["cid"], str(b.get("chiave_richiesta", "")),
                                  modalita=b.get("modalita", "simulata"), canale="gui")

    @api
    async def invio_riconcilia(request):
        b = await corpo(request)
        return sv.invio_riconcilia(request.path_params["tid"], b.get("evidenze"), modalita=b.get("modalita"))

    @api
    async def ricevute(request):
        pid, tid = request.path_params["pid"], request.path_params["tid"]
        if request.method == "GET":
            return sv.ricevute_stato(pid, tid)
        q = request.query_params
        nome = nome_file_valido(q.get("nome") or "ricevuta")
        return sv.ricevuta_acquisisci(pid, tid, await corpo_limitato(request, LIMITE_RICEVUTA, "ricevuta"), nome=nome,
                                     tipo=q["tipo"], esito=q.get("esito") or None)

    @api
    async def visure(request):
        """Immobili dalla visura: GET stato e proposta; POST il PDF delle Risultanze catastali (corpo grezzo, ?nome=)."""
        pid = request.path_params["pid"]
        if request.method == "GET":
            return sv.visura_stato(pid)
        nome = nome_file_valido(request.query_params.get("nome") or "visura.pdf")
        return sv.visura_carica(pid, await corpo_limitato(request, LIMITE_RICEVUTA, "visura"), nome=nome)

    @api
    async def rubrica_api(request):
        """Rubrica dello studio: GET le voci; POST {voci} sostituisce l'intera rubrica."""
        from . import impostazioni
        if request.method == "GET":
            return {"voci": impostazioni.rubrica(sv.arch.base)}
        b = await request.json() if (await request.body()) else {}
        return {"voci": impostazioni.salva_rubrica(b.get("voci", []))}

    @api
    async def ricevute_cartella_api(request):
        """Documenti della successione nella cartella dei download (solo i nomi da documento dell'Agenzia vengono aperti)."""
        return sv.ricevute_cerca(request.query_params.get("cartella") or None)

    @api
    async def ricevuta_da_cartella_api(request):
        b = await request.json() if (await request.body()) else {}
        return sv.ricevuta_da_cartella(request.path_params["pid"], str(b.get("file") or ""), cartella=b.get("cartella") or None,
                                       tipo=b.get("tipo") or None)

    @api
    async def elimina_anteprima_api(request):
        # revisione 11/12/2026: cosa si perde (invio concluso: protocollo e ricevute), da mostrare prima della conferma
        return sv.anteprima_eliminazione(request.path_params["pid"])

    @api
    async def elimina_pratica_api(request):
        # 11/12/2026: eliminazione definitiva (privacy), solo dall'interfaccia; corpo {"conferma": "<titolo esatto>"}
        b = await request.json() if (await request.body()) else {}
        return sv.elimina_pratica(request.path_params["pid"], b.get("conferma"))

    @api
    async def duplica_api(request):
        b = await request.json() if (await request.body()) else {}
        return sv.duplica_pratica(request.path_params["pid"], b.get("titolo"), chiave=b.get("chiave"))

    @api
    async def archivia_api(request):
        # 0.6: {"archiviata": true|false}; non cambia i dati ne' la revisione (Servizio.archivia_pratica)
        b = await request.json() if (await request.body()) else {}
        return sv.archivia_pratica(request.path_params["pid"], b.get("archiviata", True))

    @api
    async def sostitutiva_api(request):
        # 0.6: {"codice"?: "1"|"2"|"3", "titolo"?, "chiave"?}; nuova pratica (Servizio.prepara_sostitutiva)
        b = await request.json() if (await request.body()) else {}
        return sv.prepara_sostitutiva(request.path_params["pid"], b.get("codice"), b.get("titolo"), chiave=b.get("chiave"))

    @api
    async def ordina_beni_api(request):
        b = await request.json() if (await request.body()) else {}
        return sv.ordina_beni(request.path_params["pid"], int(b.get("revisione_attesa", -1)), str(b.get("quadro") or ""),
                              chiave=b.get("chiave"))

    @api
    async def termine_api(request):
        from . import cruscotto
        return cruscotto.termine_pratica(sv, request.path_params["pid"])

    @api
    async def quote_griglia_api(request):
        import json
        pid = request.path_params["pid"]
        if request.method == "GET":
            return sv.quote_griglia(pid)
        b = json.loads(await corpo_limitato(request, 2_000_000, "griglia delle quote") or b"{}")
        return sv.quote_salva(pid, int(b.get("revisione_attesa", -1)), b.get("celle"), chiave=b.get("chiave"))

    @api
    async def agevolazioni_guidate_api(request):
        import json
        pid = request.path_params["pid"]
        if request.method == "GET":
            return sv.agevolazioni_guidate(pid)
        b = json.loads(await corpo_limitato(request, 200_000, "agevolazione") or b"{}")
        return sv.agevolazione_applica(pid, int(b.get("revisione_attesa", -1)), b.get("codice"), b.get("beni") or [],
                                       b.get("persone") or [], chiave=b.get("chiave"))

    @api
    async def visure_applica(request):
        import json
        b = json.loads(await corpo_limitato(request, 200_000, "scelta degli immobili") or b"{}")
        return sv.visura_applica(request.path_params["pid"], int(b.get("revisione_attesa", -1)), b.get("selezione") or [],
                                 chiave=b.get("chiave"))

    @api
    async def ricevuta_file(request):
        from .collegamenti.base import DepositoArtefatti
        pid, tid = request.path_params["pid"], request.path_params["tid"]
        stato = sv.ricevute_stato(pid, tid)
        if not any(d["job_id"] == request.path_params["rid"] for d in stato["documenti"]):
            raise NonTrovato("ricevuta non appartenente al protocollo")
        j = sv._adattatore_invio("manuale").job.leggi(request.path_params["rid"], "ricevuta_suc13")
        a = j["risultato"]["artefatti"][0]
        from urllib.parse import quote
        return Response(DepositoArtefatti(sv.arch).leggi(a), media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(a["nome"], safe=""),
                                 "Cache-Control": "no-store"})

    P = "/api/pratiche/{pid}"
    import threading
    from .pulizia import pulisci_silenziosa
    threading.Thread(target=pulisci_silenziosa, args=(sv.arch.base,), daemon=True, name="pulizia-avvio").start()
    return Starlette(middleware=[Middleware(IntestazioniSicurezza)], routes=[
        Route("/api/codice-fiscale", cf_decodifica), Route("/api/codice-comune", codice_comune_api), Route("/api/calcolatrice", calcolatrice_api, methods=["POST"]), Route("/api/importa", importa, methods=["POST"]),
        Route("/api/ricevute-cartella", ricevute_cartella_api), Route("/api/rubrica", rubrica_api, methods=["GET", "POST"]), Route("/api/pulizia", pulizia_api, methods=["POST"]), Route("/api/diagnosi", diagnosi_api, methods=["POST"]), Route("/api/backup", backup_elenco), Route("/api/backup", backup_crea, methods=["POST"]),
        Route("/api/impostazioni", impostazioni_leggi), Route("/api/impostazioni", impostazioni_salva, methods=["POST"]),
        Route(P + "/invio", invio_stato), Route(P + "/invio/prepara", invio_prepara, methods=["POST"]),
        Route(P + "/ricevute/{tid}", ricevute, methods=["GET", "POST"]),
        Route(P + "/ricevute/{tid}/file/{rid}", ricevuta_file),
        Route("/api/invio/{cid}/conferma", invio_conferma, methods=["POST"]),
        Route("/api/invio/{cid}/file", scarica_copia),
        Route("/api/invio/{cid}/trasmetti", invio_trasmetti, methods=["POST"]),
        Route("/api/invio/tentativi/{tid}/riconcilia", invio_riconcilia, methods=["POST"]),
        Route("/", home), Route("/static/{nome}", statico), Route("/api/guida", guida_api), Route("/api/cruscotto", cruscotto_api), Route("/api/guida/{doc}.pdf", guida_documento), Route("/api/informazioni", informazioni_api), Route("/api/tabelle", tabelle_api),
        Route("/api/info", info), Route("/favicon.ico", lambda richiesta: Response((STATIC / "logo.svg").read_bytes(), media_type="image/svg+xml")),
        Route("/api/pratiche/{pid}/quadri", quadri), Route("/api/schema", schema_),
        Route("/api/pratiche.csv", elenco_csv), Route("/api/pratiche", elenca), Route("/api/pratiche", crea, methods=["POST"]),
        Route(P, leggi), Route(P + "/aggiorna", aggiorna, methods=["POST"]),
        Route(P + "/revisioni", revisioni), Route(P + "/differenze", differenze),
        Route(P + "/ripristina", ripristina, methods=["POST"]),
        Route(P + "/esporta", esporta, methods=["POST"]), Route(P + "/elaborati", elaborati),
        Route(P + "/file.xml", scarica_xml), Route(P + "/stampa", stampa), Route(P + "/prospetto-cliente", prospetto_cliente_api),
        Route(P + "/brogliaccio.csv", brogliaccio_csv), Route(P + "/brogliaccio", brogliaccio_html),Route(P + "/stampa-modello", stampa_modello_api, methods=["POST"]),
        Route(P + "/stampa-modello.pdf", scarica_stampa_modello), Route(P + "/fascicolo.pdf", fascicolo_api), Route(P + "/copia-anonima", copia_anonima_api, methods=["POST"]), Route(P + "/preventivo", preventivo_api), Route(P + "/file.dcm", scarica_dcm),
        Route(P + "/controllo-ufficiale", controllo_ufficiale_api, methods=["POST"]),
        Route(P + "/controllo-ufficiale/diagnostico", diagnostico_controllo, methods=["POST"]), Route(P + "/verifica", verifica),
        Route(P + "/allegati", allegati), Route(P + "/allegati", carica, methods=["POST"]),
        Route(P + "/duplica", duplica_api, methods=["POST"]), Route(P + "/elimina", elimina_pratica_api, methods=["POST"]),
        Route(P + "/archivia", archivia_api, methods=["POST"]), Route(P + "/sostitutiva", sostitutiva_api, methods=["POST"]),
        Route(P + "/elimina", elimina_anteprima_api, methods=["GET"]),
        Route(P + "/ricevute/da-cartella", ricevuta_da_cartella_api, methods=["POST"]), Route(P + "/ordina-beni", ordina_beni_api, methods=["POST"]),
        Route(P + "/quote-griglia", quote_griglia_api, methods=["GET", "POST"]), Route(P + "/termine", termine_api),
        Route(P + "/agevolazioni-guidate", agevolazioni_guidate_api, methods=["GET", "POST"]),
        Route(P + "/visure", visure, methods=["GET", "POST"]), Route(P + "/visure/applica", visure_applica, methods=["POST"]),
        Route("/api/allegati/{aid}/pdfa", converti, methods=["POST"]),
        Route("/api/allegati/{aid}/elimina", elimina_allegato_api, methods=["POST"]),
        Route(P + "/allegati/riordina", riordina_allegati_api, methods=["POST"]),
        Route(P + "/albero-genealogico", albero_stato), Route(P + "/albero-genealogico", albero_genera, methods=["POST"]),
        Route("/api/allegati/{aid}/file", file_allegato_api),
        Route(P + "/documenti-lavoro", documenti_lavoro_api), Route(P + "/fonti", fonti_api, methods=["GET", "POST"]),
        Route(P + "/fonti/conferma", fonti_conferma_api, methods=["POST"]), Route(P + "/fonti/rifiuta", fonti_rifiuta_api, methods=["POST"]),
        Route(P + "/fonti/prospetto.pdf", fonti_prospetto_api),
        Route(P + "/riscontri", riscontri_api, methods=["GET", "POST"]),
        Route(P + "/riscontri/conferma", riscontri_conferma_api, methods=["POST"]),
        Route(P + "/riscontri/rifiuta", riscontri_rifiuta_api, methods=["POST"]),
        Route(P + "/riscontri/collega", riscontri_collega_api, methods=["POST"]),
        Route(P + "/quadratura", quadratura_api), Route(P + "/quadratura/prospetto.pdf", quadratura_prospetto_api),
        Route("/api/allegati/{aid}/testo", allegato_testo_api, methods=["GET", "POST"]),
        Route("/api/allegati/{aid}/pagina/{n}.png", allegato_pagina_png_api),
        Route("/api/allegati/{aid}/uso", allegato_uso_api, methods=["POST"]),
        Route(P + "/anteprima-quadri", anteprima_quadri_api),
        Route(P + "/valori-catastali", valori_catastali_api),
        Route("/api/allegati/{aid}/suddividi", suddividi, methods=["POST"]),
    ])


def avvia(porta: int = 8765, apri_browser: bool = True):
    import threading
    import webbrowser
    import uvicorn
    token = secrets.token_urlsafe(24)
    app = crea_app(token=token, porta=porta)
    url = f"http://127.0.0.1:{porta}/?t={token}"
    print(f"Successioni: {url}")
    if apri_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=porta, log_level="warning", use_colors=False)
