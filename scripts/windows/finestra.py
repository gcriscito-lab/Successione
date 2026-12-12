"""Finestra propria di Successioni su Windows (dal 11/12/2026).

L'interfaccia locale (server su 127.0.0.1, la stessa che si apre nel browser) si apre in una finestra del programma, con
titolo e icona di Successioni, senza barra degli indirizzi ne' schede. Il motore e' WebView2 di Microsoft (lo stesso di Edge,
gia' presente in Windows 11 e distribuito con gli aggiornamenti di Windows 10), usato tramite pywebview (licenza BSD-3).
Se manca qualcosa, ``motivo_non_disponibile`` lo dice e l'avviatore ripiega sul browser.

Comportamento della finestra:
- profilo del motore in una cartella propria (``cartella_profilo``): localStorage dell'interfaccia (aspetto, ultima pratica
  aperta, vista delle devoluzioni) resta fra un avvio e l'altro; i cookie di sessione cambiano comunque a ogni avvio;
- scarichi di file (XML, PDF, CSV, copie): finestra «Salva con nome» che parte dalla cartella Download;
- link verso siti esterni (es. servizi telematici dell'Agenzia) nel browser di sistema;
- conferme della pagina: finestre <dialog> dell'interfaccia (``conferma()`` in static/app.js, dal 2026-12-11), non i
  dialoghi del motore; vedi ``_ritocca_motore``;
- tasto destro (copia, incolla), Ctrl+F, Ctrl+P e zoom attivi come nel browser; strumenti per sviluppatori spenti;
- chiusura: se l'interfaccia segnala modifiche non salvate o un salvataggio in corso (``window.successioniStatoChiusura()``,
  contratto con static/), chiede conferma prima di chiudere;
- una sola finestra: l'avviatore registra handle e pid nel file di sessione e un secondo avvio la porta in primo piano.

Solo libreria standard al caricamento: ``webview`` (pywebview) e .NET si importano solo quando si apre la finestra.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from pathlib import Path
from typing import Callable

TITOLO = "Successioni"
#: identificativo per la barra delle applicazioni (raggruppamento, icona, aggiunta alla barra); stesso valore nel collegamento
ID_APPLICAZIONE = "Successioni.Dichiarazioni"
#: chiave di registro del runtime WebView2 (documentazione Microsoft, «Detect if a WebView2 Runtime is already installed»)
CHIAVE_WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
#: funzione esposta da static/ (aggancio per la chiusura): {modifiche: n, salvataggio: bool} oppure assente
JS_STATO_CHIUSURA = "window.successioniStatoChiusura ? window.successioniStatoChiusura() : null"
ATTESA_STATO_S = 3.0
#: misura minima della finestra in pixel logici (0.6, revisione grafica R3 dell'11/12/2026): sotto 1280 di larghezza la barra
#: del quadro va su due righe e le colonne si sovrappongono. Ridotta all'area di lavoro dello schermo (``misura_minima``).
MISURA_MINIMA = (1280, 680)

log = logging.getLogger("successioni.finestra")


# --------------------------------------------------------------------------------------------- disponibilita'
def versione_webview2() -> str | None:
    """Versione del runtime WebView2 installato (per il computer o per l'utente), None se manca."""
    if sys.platform != "win32":
        return None
    import winreg
    for radice, percorso in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + CHIAVE_WEBVIEW2),
                             (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + CHIAVE_WEBVIEW2),
                             (winreg.HKEY_CURRENT_USER, "Software\\" + CHIAVE_WEBVIEW2)):
        try:
            with winreg.OpenKey(radice, percorso) as k:
                v = str(winreg.QueryValueEx(k, "pv")[0] or "")
        except OSError:
            continue
        if v and v != "0.0.0.0":
            return v
    return None


def motivo_non_disponibile() -> str | None:
    """None se la finestra propria si puo' aprire; altrimenti il motivo, in italiano, per il log e per l'utente."""
    if sys.platform != "win32":
        return "la finestra propria esiste solo su Windows"
    if versione_webview2() is None:
        return "manca il componente Microsoft Edge WebView2 Runtime (gratuito, si installa dal sito Microsoft)"
    try:
        import webview  # noqa: F401
    except Exception as e:  # ImportError, errori di .NET/pythonnet
        return f"componente della finestra non utilizzabile ({type(e).__name__}: {e})"
    return None


# --------------------------------------------------------------------------------------------- Win32
def imposta_id_applicazione() -> None:
    """La finestra si raggruppa sotto Successioni (non sotto Python) nella barra delle applicazioni."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ID_APPLICAZIONE)
    except Exception:
        pass


def finestra_viva(hwnd: int, pid: int) -> bool:
    """La finestra ``hwnd`` esiste ancora ed e' del processo ``pid`` (gli handle si riusano: il pid evita sorprese)."""
    if sys.platform != "win32" or not hwnd or not pid:
        return False
    u = ctypes.windll.user32
    h = ctypes.c_void_p(int(hwnd))
    if not u.IsWindow(h):
        return False
    proprietario = ctypes.c_ulong(0)
    u.GetWindowThreadProcessId(h, ctypes.byref(proprietario))
    return proprietario.value == int(pid)


def porta_in_primo_piano(hwnd: int, pid: int) -> bool:
    """Ripristina (se ridotta a icona) e porta davanti la finestra gia' aperta. False se non c'e' piu'."""
    if not finestra_viva(hwnd, pid):
        return False
    u = ctypes.windll.user32
    h = ctypes.c_void_p(int(hwnd))
    try:
        u.AllowSetForegroundWindow(ctypes.c_ulong(int(pid)))
    except Exception:
        pass
    if u.IsIconic(h):
        u.ShowWindow(h, 9)            # SW_RESTORE
    else:
        u.ShowWindow(h, 5)            # SW_SHOW
    u.SetForegroundWindow(h)
    return True


def misura_minima(area: tuple[int, int] | None = None) -> tuple[int, int]:
    """``MISURA_MINIMA`` ridotta all'area di lavoro dello schermo principale (pixel logici, senza barra delle applicazioni):
    pywebview moltiplica la misura minima per il fattore di scala, e con uno zoom alto (es. 1920x1080 al 175% = 1097x617
    logici) una misura fissa farebbe una finestra piu' grande dello schermo. ``area`` serve alle prove."""
    if area is None:
        area = _area_di_lavoro()
    if not area:
        return MISURA_MINIMA
    return min(MISURA_MINIMA[0], area[0]), min(MISURA_MINIMA[1], area[1])


def _area_di_lavoro() -> tuple[int, int] | None:
    """Area di lavoro dello schermo principale in pixel logici, oppure None. SPI_GETWORKAREA e GetDpiForSystem sono coerenti
    fra loro: un processo che non gestisce i DPI riceve area virtualizzata e 96, uno che li gestisce area fisica e DPI reali."""
    try:
        class Rett(ctypes.Structure):
            _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]
        r = Rett()
        u = ctypes.windll.user32
        if not u.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0):     # SPI_GETWORKAREA
            return None
        dpi = u.GetDpiForSystem() or 96
        return (r.r - r.l) * 96 // dpi, (r.b - r.t) * 96 // dpi
    except Exception:                          # Windows senza GetDpiForSystem (prima di 10 1607) o fuori da Windows
        return None


def messaggio(testo: str, *, errore: bool = False, conferma: bool = False) -> bool:
    """Messaggio nativo di Windows senza dipendenze (anche quando la finestra non si puo' aprire). Con ``conferma``
    restituisce True se l'utente sceglie OK."""
    if sys.platform != "win32":
        print(testo)
        return True
    stile = (0x1 if conferma else 0x0) | (0x10 if errore else 0x40) | 0x10000     # OKCANCEL | ICON | SETFOREGROUND
    return ctypes.windll.user32.MessageBoxW(None, testo, TITOLO, stile) == 1


# --------------------------------------------------------------------------------------------- finestra
def _testo_chiusura(stato) -> str | None:
    """Domanda da fare prima di chiudere, oppure None se si puo' chiudere senza chiedere."""
    if not isinstance(stato, dict):
        return None
    try:
        n = int(stato.get("modifiche") or 0)
    except (TypeError, ValueError):
        n = 0
    if stato.get("salvataggio"):
        return "Un salvataggio è ancora in corso.\n\nChiudere comunque Successioni?"
    if n == 1:
        return "C'è una modifica non salvata.\n\nChiudere comunque Successioni? La modifica andrà persa."
    if n > 1:
        return f"Ci sono {n} modifiche non salvate.\n\nChiudere comunque Successioni? Le modifiche andranno perse."
    return None


def _ui(form, funzione) -> None:
    """Esegue ``funzione`` nel thread dell'interfaccia di Windows (WinForms)."""
    from System import Func, Type  # type: ignore
    form.Invoke(Func[Type](funzione))


def _ritocca_motore(window) -> None:
    """Impostazioni di WebView2 che pywebview non espone: menu del tasto destro (copia, incolla) e tasti del browser (Ctrl+F,
    Ctrl+P, zoom) attivi; strumenti per sviluppatori spenti.

    I dialoghi predefiniti del motore restano accesi, senza gestore Python. Provato il 2026-12-11: spegnendoli per mostrarli
    con il titolo «Successioni», il gestore ScriptDialogOpening agganciato da Python non veniva chiamato e confirm()
    risultava ACCETTATO senza che l'utente vedesse nulla; una conferma accettata da sola e' inaccettabile (es. eliminazioni).
    Da b1c270f le domande di conferma sono finestre <dialog> della pagina (``conferma()`` in static/app.js), senza
    l'intestazione «127.0.0.1:<porta>». Del motore resta il beforeunload, che nella finestra non scatta: la chiusura passa
    da ``window.successioniStatoChiusura()`` e dalla domanda di ``apri`` (``verifica_e_chiudi``)."""
    form = window.native
    if form is None or getattr(form, "webview", None) is None:
        return

    def applica():
        core = form.webview.CoreWebView2
        if core is None:
            return None
        s = core.Settings
        s.AreDefaultContextMenusEnabled = True
        s.AreBrowserAcceleratorKeysEnabled = True
        s.AreDevToolsEnabled = False
        return None
    try:
        _ui(form, applica)
    except Exception:
        log.exception("impostazioni della finestra non applicate (si continua con quelle predefinite)")


def apri(url: str, *, cartella_profilo: Path, icona: Path | None = None,
         al_mostrata: Callable[[int], None] | None = None, debug: bool = False) -> None:
    """Apre la finestra su ``url`` e ritorna quando l'utente la chiude. Va chiamata dal thread principale."""
    import webview

    imposta_id_applicazione()
    webview.settings["ALLOW_DOWNLOADS"] = True                 # «Salva con nome» dalla cartella Download
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # siti esterni nel browser di sistema
    cartella_profilo = Path(cartella_profilo)
    cartella_profilo.mkdir(parents=True, exist_ok=True)
    window = webview.create_window(TITOLO, url, width=1280, height=860, min_size=misura_minima(), maximized=True,
                                   text_select=True, zoomable=True, background_color="#FFFFFF")
    stato = {"consenti": False, "in_verifica": False, "ritoccata": False}

    def verifica_e_chiudi():
        try:
            esito: dict = {}

            def leggi():
                try:
                    esito["v"] = window.evaluate_js(JS_STATO_CHIUSURA)
                except Exception:
                    esito["v"] = None
            t = threading.Thread(target=leggi, daemon=True)
            t.start()
            t.join(ATTESA_STATO_S)                 # pagina bloccata: si chiude comunque, senza aspettare all'infinito
            domanda = _testo_chiusura(esito.get("v"))
            if domanda and not window.create_confirmation_dialog(TITOLO, domanda):
                return
            stato["consenti"] = True
            window.destroy()
        finally:
            stato["in_verifica"] = False

    def chiusura():
        # Evento sincrono nel thread dell'interfaccia: qui non si puo' attendere la pagina (evaluate_js si bloccherebbe).
        # Si annulla la prima chiusura, si verifica in un thread e, se va bene, si chiude davvero (consenti=True).
        if stato["consenti"]:
            return True
        if not stato["in_verifica"]:
            stato["in_verifica"] = True
            threading.Thread(target=verifica_e_chiudi, daemon=True).start()
        return False

    def caricata():
        if not stato["ritoccata"]:
            stato["ritoccata"] = True
            _ritocca_motore(window)

    def mostrata():
        if al_mostrata is not None:
            try:
                al_mostrata(int(window.native.Handle.ToInt64()))
            except Exception:
                log.exception("handle della finestra non registrato")

    window.events.closing += chiusura
    window.events.loaded += caricata
    window.events.shown += mostrata
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(cartella_profilo),
                  icon=str(icona) if icona and Path(icona).is_file() else None, debug=debug)
