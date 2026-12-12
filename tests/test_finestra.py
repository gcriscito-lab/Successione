"""Finestra propria di Successioni (WebView2 tramite pywebview, 11/12/2026): scripts/windows/finestra.py e avviatore.

Le prove senza finestra girano sempre. Quelle che aprono una finestra vera (pochi secondi sullo schermo) girano solo su
Windows con WebView2 e pywebview, e solo con SUCCESSIONI_TEST_FINESTRA=1: in un giro normale non compare nessuna finestra.
"""
import ctypes
import importlib
import json
import os
import socket
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parents[1]
WIN = RADICE / "scripts" / "windows"
sys.path.insert(0, str(WIN))
sys.path.insert(0, str(RADICE / "packaging"))
F = importlib.import_module("finestra")
A = importlib.import_module("avvia_successioni")

finestra_vera = pytest.mark.skipif(
    os.environ.get("SUCCESSIONI_TEST_FINESTRA") != "1" or F.motivo_non_disponibile() is not None,
    reason="apre una finestra vera: impostare SUCCESSIONI_TEST_FINESTRA=1 (Windows con WebView2 e pywebview)")


# --------------------------------------------------------------------------------------------- senza finestra
def test_domanda_alla_chiusura():
    assert F._testo_chiusura(None) is None and F._testo_chiusura({}) is None
    assert F._testo_chiusura({"modifiche": 0, "salvataggio": False}) is None
    assert F._testo_chiusura({"modifiche": "x"}) is None
    assert "una modifica non salvata" in F._testo_chiusura({"modifiche": 1})
    assert "3 modifiche non salvate" in F._testo_chiusura({"modifiche": 3})
    assert "salvataggio" in F._testo_chiusura({"modifiche": 0, "salvataggio": True})


def test_misura_minima_non_supera_lo_schermo():
    assert F.misura_minima((1920, 1032)) == F.MISURA_MINIMA == (1280, 680)
    assert F.misura_minima((1097, 577)) == (1097, 577)       # 1920x1080 al 175%
    assert F.misura_minima((1366, 728)) == (1280, 680)
    assert F.misura_minima(()) == F.MISURA_MINIMA            # area non disponibile


def test_handle_inesistente_non_porta_davanti_nulla():
    assert F.finestra_viva(0, 0) is False
    assert F.porta_in_primo_piano(0, os.getpid()) is False


def test_senza_webview2_si_dice_perche(monkeypatch):
    monkeypatch.setattr(F, "versione_webview2", lambda: None)
    if sys.platform == "win32":
        assert "WebView2" in F.motivo_non_disponibile()
    else:
        assert "Windows" in F.motivo_non_disponibile()


@pytest.mark.parametrize("argomenti,attesa", [(["gui"], "finestra"), (["gui", "--browser"], "browser"),
                                              (["gui", "--no-browser"], "nessuna"), ([], "finestra")])
def test_modo_di_apertura_dagli_argomenti(monkeypatch, argomenti, attesa):
    visto = {}
    monkeypatch.setattr(A, "fissa_file_configurazione", lambda env=None: "")
    monkeypatch.setattr(A, "prepara_ambiente", lambda env=None, windows=None: {})
    monkeypatch.setattr(A, "avvia_gui", lambda porta, apertura: visto.setdefault("apertura", apertura) and 0)
    A.main(argomenti)
    assert visto["apertura"] == attesa


@pytest.fixture
def avviatore_finto(monkeypatch, tmp_path):
    """Avviatore con una sessione gia' attiva (nessun server vero): si osserva solo cosa apre."""
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "configurazione.json"))
    monkeypatch.setattr(A, "cartella_dati", lambda: tmp_path / "dati")
    aperto = {"browser": [], "finestra": [], "davanti": []}
    monkeypatch.setattr(A, "_apri_nel_browser", lambda url: aperto["browser"].append(url))
    monkeypatch.setattr(F, "apri", lambda url, **k: aperto["finestra"].append(url))
    return aperto


def test_senza_finestra_disponibile_si_apre_il_browser(monkeypatch, avviatore_finto, capsys):
    monkeypatch.setattr(F, "motivo_non_disponibile", lambda: "manca il componente di prova")
    monkeypatch.setattr(A, "sessione_attiva", lambda base: {"porta": 8799, "token": "tok", "pid": 1})
    assert A.avvia_gui(None, "finestra") == 0
    assert avviatore_finto["browser"] == ["http://127.0.0.1:8799/?t=tok"] and avviatore_finto["finestra"] == []
    assert "si usa il browser" in capsys.readouterr().out


def test_seconda_apertura_porta_davanti_la_finestra_esistente(monkeypatch, avviatore_finto):
    monkeypatch.setattr(F, "motivo_non_disponibile", lambda: None)
    monkeypatch.setattr(A, "sessione_attiva", lambda base: {"porta": 8799, "token": "tok", "pid": 4321, "hwnd": 777})
    monkeypatch.setattr(F, "porta_in_primo_piano", lambda h, p: avviatore_finto["davanti"].append((h, p)) or True)
    assert A.avvia_gui(None, "finestra") == 0
    assert avviatore_finto["davanti"] == [(777, 4321)]
    assert avviatore_finto["finestra"] == [] and avviatore_finto["browser"] == []


def test_seconda_apertura_senza_finestra_viva_ne_apre_una_sullo_stesso_server(monkeypatch, avviatore_finto):
    monkeypatch.setattr(F, "motivo_non_disponibile", lambda: None)
    monkeypatch.setattr(A, "sessione_attiva", lambda base: {"porta": 8799, "token": "tok", "pid": 4321})
    monkeypatch.setattr(F, "porta_in_primo_piano", lambda h, p: False)
    assert A.avvia_gui(None, "finestra") == 0
    assert avviatore_finto["finestra"] == ["http://127.0.0.1:8799/?t=tok"] and avviatore_finto["browser"] == []


# --------------------------------------------------------------------------------------------- finestra vera
WM_CLOSE, WM_COMMAND, IDOK, IDCANCEL = 0x0010, 0x0111, 1, 2


def _porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _dialoghi_del_processo(pid: int) -> list[tuple[int, str, list[str]]]:
    import ctypes.wintypes as W
    u = ctypes.windll.user32
    out = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        p = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(p))
        cls = ctypes.create_unicode_buffer(64)
        u.GetClassNameW(h, cls, 64)
        if p.value == pid and cls.value == "#32770" and u.IsWindowVisible(h):
            tit = ctypes.create_unicode_buffer(200)
            u.GetWindowTextW(h, tit, 200)
            testi = []

            @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
            def figli(c, _):
                b = ctypes.create_unicode_buffer(400)
                u.GetWindowTextW(c, b, 400)
                if b.value:
                    testi.append(b.value)
                return True
            u.EnumChildWindows(h, figli, 0)
            out.append((h, tit.value, testi))
        return True
    u.EnumWindows(cb, 0)
    return out


def _aspetta(cond, secondi=30, passo=0.2):
    fine = time.time() + secondi
    while time.time() < fine:
        v = cond()
        if v:
            return v
        time.sleep(passo)
    return None


def _env(tmp_path, base):
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUCCESSIONI_")}
    env.update(SUCCESSIONI_DATA=str(base), SUCCESSIONI_CONFIG=str(tmp_path / "configurazione.json"),
               PYTHONPATH=str(RADICE / "src"))
    return env


@finestra_vera
def test_finestra_vera_avvio_seconda_apertura_e_chiusura(tmp_path):
    base = tmp_path / "dati"
    env = _env(tmp_path, base)
    porta = _porta_libera()
    p = subprocess.Popen([sys.executable, "-s", str(WIN / "avvia_successioni.py"), "gui", "--porta", str(porta)], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        def sessione_con_finestra():
            try:
                s = json.loads((base / A.NOME_SESSIONE).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return s if s.get("hwnd") else None
        s = _aspetta(sessione_con_finestra, 60)
        assert s and s["apertura"] == "finestra" and s["porta"] == porta
        u = ctypes.windll.user32
        h = ctypes.c_void_p(s["hwnd"])
        titolo = ctypes.create_unicode_buffer(100)
        u.GetWindowTextW(h, titolo, 100)
        assert titolo.value == "Successioni" and u.IsWindowVisible(h)
        # misura minima (R3): ridotta a 600x400 resta della misura minima (pixel logici: questo processo non gestisce i DPI)
        u.ShowWindow(h, 9)                                   # SW_RESTORE
        u.MoveWindow(h, 0, 0, 600, 400, True)
        r = ctypes.wintypes.RECT()
        u.GetWindowRect(h, ctypes.byref(r))
        mw, mh = F.misura_minima()
        assert r.right - r.left >= mw - 2 and r.bottom - r.top >= mh - 2, (r.right - r.left, r.bottom - r.top, mw, mh)
        # secondo avvio (doppio clic sul collegamento): nessun secondo programma, torna subito
        t0 = time.time()
        r = subprocess.run([sys.executable, "-s", str(WIN / "avvia_successioni.py"), "gui"], env=env,
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and "gia' aperto" in r.stdout and time.time() - t0 < 30
        # chiusura con la X: senza modifiche non chiede nulla, il server si ferma, la sessione sparisce
        u.PostMessageW(h, WM_CLOSE, 0, 0)
        p.wait(timeout=30)
        assert p.returncode == 0 and not (base / A.NOME_SESSIONE).exists()
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=15)


@finestra_vera
def test_finestra_vera_chiede_conferma_con_modifiche_non_salvate(tmp_path):
    pagina = tmp_path / "pagina.html"
    pagina.write_text("<!doctype html><meta charset=utf-8><title>prova</title><p>prova</p><script>"
                      "window.successioniStatoChiusura = () => ({modifiche: 2, salvataggio: false});</script>",
                      encoding="utf-8")
    figlio = tmp_path / "apri.py"
    figlio.write_text(textwrap.dedent(f"""
        import json, sys
        from pathlib import Path
        sys.path.insert(0, {str(WIN)!r})
        import finestra as F
        F.apri(Path({str(pagina)!r}).as_uri(), cartella_profilo=Path({str(tmp_path / 'profilo')!r}),
               al_mostrata=lambda h: Path({str(tmp_path / 'hwnd.txt')!r}).write_text(str(h)))
        print("chiusa")
    """), encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(figlio)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        hwnd = int(_aspetta(lambda: (tmp_path / "hwnd.txt").exists() and (tmp_path / "hwnd.txt").read_text(), 60))
        time.sleep(2)                                        # pagina caricata
        u = ctypes.windll.user32
        # il processo della finestra (con la venv di Windows sys.executable e' un lanciatore che avvia un processo figlio)
        pid_finestra = ctypes.c_ulong(0)
        u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(pid_finestra))
        u.PostMessageW(ctypes.c_void_p(hwnd), WM_CLOSE, 0, 0)
        d = _aspetta(lambda: _dialoghi_del_processo(pid_finestra.value), 20)
        assert d and d[0][1] == "Successioni" and any("2 modifiche non salvate" in t for t in d[0][2])
        u.PostMessageW(ctypes.c_void_p(d[0][0]), WM_COMMAND, IDCANCEL, 0)       # Annulla: resta aperta
        time.sleep(1.5)
        assert p.poll() is None and u.IsWindow(ctypes.c_void_p(hwnd))
        u.PostMessageW(ctypes.c_void_p(hwnd), WM_CLOSE, 0, 0)
        d = _aspetta(lambda: _dialoghi_del_processo(pid_finestra.value), 20)
        assert d
        u.PostMessageW(ctypes.c_void_p(d[0][0]), WM_COMMAND, IDOK, 0)           # OK: si chiude
        out, _ = p.communicate(timeout=30)
        assert p.returncode == 0 and "chiusa" in out
    finally:
        if p.poll() is None:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, timeout=15)


# --------------------------------------------------------------------------------------------- diagnosi e pacchetto
def test_diagnosi_della_finestra(monkeypatch):
    D = importlib.import_module("diagnosi")
    assert D.controlla_finestra(False) is None                       # fuori da Windows nessuna voce
    monkeypatch.setattr(F, "versione_webview2", lambda: None)
    monkeypatch.setattr(F, "motivo_non_disponibile", lambda: "manca il componente Microsoft Edge WebView2 Runtime")
    v = D.controlla_finestra(True)
    assert v["nome"] == "finestra" and v["stato"] == "mancante" and "browser" in v["dettaglio"]
    assert "WebView2" in v["rimedio"] and "finestra" not in D.INDISPENSABILI


def test_pacchetto_contiene_la_finestra():
    PKG = importlib.import_module("costruisci_pacchetto")
    assert "finestra.py" in PKG.SCRIPT_APP and "successioni.ico" in PKG.FILE_APP
    assert all((WIN / n).exists() for n in PKG.SCRIPT_APP + PKG.FILE_APP)
    assert {"webview", "pythonnet", "clr_loader", "proxy_tools", "bottle"} <= set(PKG.MODULI_ATTESI)
    lock = {PKG.normalizza(w["nome"]): w for w in PKG.leggi_lock()}
    for nome in ("pywebview", "pythonnet", "clr-loader", "proxy-tools", "bottle", "typing-extensions", "cffi"):
        assert nome in lock, nome
    # proxy_tools non ha wheel su PyPI: quella costruita qui deve avere l'impronta del lock
    locale = PKG.WHEEL_LOCALI / "proxy_tools-0.1.0-py3-none-any.whl"
    assert PKG.sha256_file(locale) == lock["proxy-tools"]["sha256"]


def test_collegamento_apre_la_finestra_senza_console():
    t = (WIN / "installa.ps1").read_text(encoding="ascii")
    assert r"'python\pythonw.exe'" in t and "'app\\avvia_successioni.py') + '\" gui'" in t
    assert r"'app\successioni.ico') + ',0'" in t


def test_avviatore_trova_finestra_anche_senza_la_sua_cartella_in_sys_path():
    """Python incorporato del pacchetto (file python313._pth): la cartella dello script NON entra in sys.path. Trovato
    installando il pacchetto il 2026-12-11 («No module named 'finestra'», e nessun messaggio a video). -P lo riproduce."""
    codice = ("import runpy, sys\n"
              f"assert {str(WIN)!r} not in sys.path\n"
              f"runpy.run_path({str(WIN / 'avvia_successioni.py')!r}, run_name='prova')\n"
              "import finestra\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("SUCCESSIONI_")}
    env["PYTHONPATH"] = str(RADICE / "src")
    r = subprocess.run([sys.executable, "-P", "-s", "-c", codice], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]
