"""Invio reale della dichiarazione con Entratel-Multifile, lo strumento ufficiale dell'Agenzia delle Entrate.

Richiesta dell'utente (11/12/2026): «io voglio che l'utente con le sue credenziali entratel possa inviare dichiarazione
di successione direttamente dal programma». Desktop Telematico non offre comandi richiamabili da un altro programma;
Entratel-Multifile si', per autenticazione e invio «batch».

Fonte: manuale ufficiale «Istruzioni Entratel-Multifile» v1.1.1, 61 pp., sha256
cd11f3324a6cbe55adc2f619f34951adc6db144c6792643bb222dde9f83ef713 (vedi MULTIFILE in invio.py). Il prodotto corrente e'
la versione 1.7.6 del 01/10/2026: comandi, cartelle e file di esito restano DA COLLAUDARE sulla versione installata.

Catena (manuale pp. 15-24, 37-43, 58-60):
1. il file controllato (.dcm), prodotto dal controllo ufficiale SUC13 sullo stesso XML della copia congelata, si copia
   in ``file_da_autenticare``;
2. ``prog/runAutentica.bat``: firma, compressione e cifratura con l'ambiente di sicurezza (UTEF.P12, UTEC.P12) -> file
   ``.ccf`` con lo stesso nome in ``file_da_inviare``; riga AUTENTICA nel file ``file_esiti/esito_GGMMAAAA_hhmmss.esi``;
3. ``prog/runInvio.bat``: trasmissione dei ``.ccf`` con utente, password e PIN Entratel -> file in ``file_inviati``,
   riga INVIO con il protocollo nel ``.esi`` (p. 60: ``resultCode`` «00» positivo, ``protocollo``).

Credenziali: le gestisce SOLO Multifile. Utente, password e PIN si impostano nel suo pannello «Invio» (pp. 22-24, li
salva Multifile in config/invioMF.cfg); la password dell'ambiente di sicurezza si indica all'autenticazione (p. 18).
Questo modulo non legge, non copia e non registra i file ``.cfg``, non chiede e non riceve credenziali: lancia i comandi
di Multifile in una finestra propria, dove l'utente risponde se lo strumento chiede qualcosa.

Multifile elabora TUTTI i file delle sue cartelle (invio «massivo», pp. 4 e 41): prima di ogni comando si verifica che
le cartelle non contengano altri file da autenticare o da inviare, altrimenti ci si ferma senza autenticare ne' inviare.

Esiti restituiti all'adattatore (``InvioAdattatore.trasmetti``):
- autenticazione non riuscita, senza esito o con altri file presenti: ``runInvio`` non e' stato lanciato, quindi il
  file non e' partito -> ``non_trasmesso`` con la prova; i file di questa pratica vengono tolti dalle cartelle;
- dopo ``runInvio``: ``incerto`` con il testo dei ``.esi`` nuovi come evidenza; l'adattatore li valuta con le regole di
  abbinamento gia' usate per la riconciliazione (nome fra quelli noti, data successiva al tentativo, protocollo non gia'
  associato). Senza una riga abbinata l'esito resta incerto e si riconcilia: mai un secondo invio automatico.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..errori import DatiNonValidi, ora
from .invio import RispostaInvio, _base_nome, leggi_esi

FONTE = ("Istruzioni Entratel-Multifile v1.1.1 (sha256 cd11f3324a6cbe55adc2f619f34951adc6db144c6792643bb222dde9f83ef713), "
         "pp. 9-12, 15-24, 37-43, 58-60; versione corrente 1.7.6 del 01/10/2026 da collaudare")
CARTELLE = {"da_autenticare": "file_da_autenticare", "da_inviare": "file_da_inviare", "esiti": "file_esiti",
            "inviati": "file_inviati"}
ATTESA_AUTENTICA = 20 * 60   # secondi: l'utente puo' dover scrivere la password dell'ambiente di sicurezza
ATTESA_INVIO = 20 * 60
ASSESTAMENTO = 3.0           # secondi dopo la chiusura di un comando prima di ricontrollare le cartelle
BLOCCO = "successioni_invio_in_corso.lock"   # in Entratel_MF_cartelle: un invio alla volta, anche fra due programmi aperti
_BLOCCO_PROCESSO = threading.Lock()
MAX_ESI = 2_000_000          # byte letti dai .esi in una volta

# (comando, cartella di lavoro, attesa massima in secondi, termina se scade) -> codice di uscita; TimeoutError se scade
Esecutore = Callable[[Path, Path, float, bool], int]


def comando(base: Path, nome: str) -> Path:
    return base / "prog" / (nome + (".bat" if os.name == "nt" else ".sh"))


def cartella_lavoro(base: Path) -> Path | None:
    """Cartella ``Entratel_MF_cartelle`` (pp. 9-10): sotto la cartella d'installazione o sotto ``prog``."""
    for c in (base / "Entratel_MF_cartelle", base / "prog" / "Entratel_MF_cartelle"):
        if c.is_dir():
            return c
    return None


class ProcessoNonChiuso(TimeoutError):
    """Il comando e' scaduto e non e' stato possibile chiuderlo: puo' ancora produrre o spostare file."""


def esegui_in_console(cmd: Path, cwd: Path, attesa: float, termina: bool, *, visibile: bool = True) -> int:
    """Lancia un comando di Multifile e ne attende la fine. Con ``visibile`` (Windows) in una console propria: cio' che
    Multifile chiede (per esempio la password dell'ambiente di sicurezza) l'utente lo scrive li', non nel programma."""
    if os.name == "nt":
        # stringa, non lista: con /s e le virgolette doppie cmd.exe accetta percorsi con parentesi, & e spazi
        # (es. «C:\Program Files (x86)\...»); con la lista toglieva le virgolette e lanciava «C:\Program»
        args = f'cmd.exe /s /c ""{cmd}""'
        flag = subprocess.CREATE_NEW_CONSOLE if visibile else subprocess.CREATE_NO_WINDOW
    else:
        args, flag = ["/bin/sh", str(cmd)], 0
    muto = {} if visibile else {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    p = subprocess.Popen(args, cwd=str(cwd), creationflags=flag, **muto)
    try:
        return p.wait(timeout=attesa)
    except subprocess.TimeoutExpired:
        if termina:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
            else:
                p.kill()
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                raise ProcessoNonChiuso(f"{cmd.name} non e' terminato entro {int(attesa // 60)} minuti e non e' stato "
                                        "possibile chiuderlo") from None
        raise TimeoutError(f"{cmd.name} non e' terminato entro {int(attesa // 60)} minuti") from None


@dataclass
class StatoMultifile:
    disponibile: bool
    cartella: str | None
    motivo: str
    cartelle: dict

    def asdict(self) -> dict:
        return {"disponibile": self.disponibile, "cartella": self.cartella, "motivo": self.motivo,
                "cartelle": self.cartelle, "fonte": FONTE}


class TrasportoMultifile:
    """Trasporto reale e automatico: autentica e invia con i comandi di Entratel-Multifile installato sul PC.

    ``dcm``/``nome_base``: file controllato della copia congelata e nome con cui lo si consegna (il ``job_id`` del
    controllo ufficiale: e' fra i nomi che la riconciliazione riconosce nel ``.esi``). Senza ``dcm`` il trasporto serve
    solo a rileggere gli esiti (``consulta``)."""

    reale = True
    automatico = True
    via = "multifile"

    def __init__(self, cartella: str | Path, *, dcm: bytes | None = None, nome_base: str | None = None,
                 esecutore: Esecutore | None = None, attesa_autentica: float = ATTESA_AUTENTICA,
                 attesa_invio: float = ATTESA_INVIO, assestamento: float = ASSESTAMENTO):
        self.base = Path(cartella)
        self.dcm = dcm
        self.nome_base = _base_nome(nome_base or "") or None
        self.esegui = esecutore or esegui_in_console
        self.attesa_autentica = attesa_autentica
        self.attesa_invio = attesa_invio
        self.assestamento = assestamento

    # ------------------------------------------------------------------ verifiche
    def cartelle(self) -> dict[str, Path]:
        lav = cartella_lavoro(self.base)
        if lav is None:
            raise DatiNonValidi("cartella Entratel_MF_cartelle non trovata nell'installazione di Entratel-Multifile",
                                cartella=str(self.base))
        return {k: lav / v for k, v in CARTELLE.items()}

    def _bloccato(self, w: dict[str, Path]) -> bool:
        if _BLOCCO_PROCESSO.locked():
            return True
        try:
            return time.time() - (w["esiti"].parent / BLOCCO).stat().st_mtime <= self.attesa_autentica + self.attesa_invio + 300
        except OSError:
            return False

    def stato(self, *, ignora_blocco: bool = False) -> StatoMultifile:
        """Pronto all'invio? Non lancia nulla e non apre i file di configurazione."""
        try:
            w = self.cartelle()
        except DatiNonValidi as e:
            return StatoMultifile(False, str(self.base), e.messaggio, {})
        if not ignora_blocco and self._bloccato(w):
            return StatoMultifile(False, str(self.base), "e' in corso un altro invio con Entratel-Multifile da questo "
                                  "programma: attendi che finisca", {k: str(v) for k, v in w.items()})
        mancano = [n for n in ("runAutentica", "runInvio") if not comando(self.base, n).is_file()]
        if mancano:
            return StatoMultifile(False, str(self.base), "mancano i comandi " + ", ".join(
                comando(self.base, n).name for n in mancano) + " nella cartella prog", {})
        assenti = [str(p) for p in w.values() if not p.is_dir()]
        if assenti:
            return StatoMultifile(False, str(self.base), "cartelle di lavoro mancanti: " + ", ".join(assenti), {})
        estranei = self.estranei(w)
        motivo = ("pronto" if not estranei else "nelle cartelle di Multifile ci sono altri file che verrebbero autenticati "
                  "o inviati insieme a questa dichiarazione: " + ", ".join(estranei[:5])
                  + (" e altri" if len(estranei) > 5 else "") + ". Controlla in Multifile a quale dichiarazione "
                  "appartengono e toglili da quelle cartelle prima di riprovare. Un file con nome «ctl_…» l'ha preparato "
                  "questo programma: non inviarlo a mano, rileggi gli esiti di Multifile nella pratica.")
        return StatoMultifile(not estranei, str(self.base), motivo, {k: str(v) for k, v in w.items()})

    def estranei(self, w: dict[str, Path]) -> list[str]:
        """File che Multifile elaborerebbe insieme al nostro: qualunque file in file_da_autenticare e in file_da_inviare."""
        out = []
        for k in ("da_autenticare", "da_inviare"):
            if w[k].is_dir():
                out += [str(p) for p in sorted(w[k].iterdir()) if p.is_file()]
        return out

    def verifica_pronto(self, *, ignora_blocco: bool = False) -> None:
        if not self.dcm or not self.nome_base:
            raise DatiNonValidi("manca il file controllato (.dcm) della copia da inviare")
        s = self.stato(ignora_blocco=ignora_blocco)
        if not s.disponibile:
            raise DatiNonValidi("Entratel-Multifile non e' pronto per l'invio: " + s.motivo, cartella=s.cartella)

    # ------------------------------------------------------------------ esiti
    @staticmethod
    def _esi_dopo(cartella: Path, dopo: float) -> str:
        """Testo dei .esi modificati da ``dopo`` (epoch, 2 s di margine), in ordine di data; oltre MAX_ESI byte restano i
        piu' recenti."""
        if not cartella.is_dir():
            return ""
        nuovi = sorted((p for p in cartella.glob("*.esi") if p.is_file() and p.stat().st_mtime >= dopo - 2),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        testo, letti = [], 0
        for p in nuovi:
            if letti >= MAX_ESI:
                break
            b = p.read_bytes()[: MAX_ESI - letti]
            letti += len(b)
            testo.append(b.decode("utf-8", "replace"))
        return "\n".join(reversed(testo))

    def _righe(self, testo: str, operazione: str, nome_base: str) -> list[dict]:
        return [r for r in leggi_esi(testo) if str(r.get("tipoOperazione", "")).upper() == operazione
                and _base_nome(str(r.get("fileName", ""))) == nome_base]

    @staticmethod
    def _togli(*percorsi: Path) -> list[str]:
        """Toglie i file del programma; chi chiama ricontrolla le cartelle (``_residui``): un file non tolto non va ignorato."""
        tolti = []
        for p in percorsi:
            try:
                if p.is_file():
                    p.unlink()
                    tolti.append(p.name)
            except OSError:
                pass
        return tolti

    def _residui(self, w: dict[str, Path], n: str) -> list[str]:
        """Dopo un'autenticazione non conclusa: file rimasti o comparsi che Multifile potrebbe ancora inviare, e il nostro
        .ccf gia' fra gli inviati. Si attende ``assestamento`` secondi: un processo appena chiuso puo' ancora scrivere."""
        if self.assestamento:
            time.sleep(self.assestamento)
        out = self.estranei(w)
        if (w["inviati"] / f"{n}.ccf").exists():
            out.append(str(w["inviati"] / f"{n}.ccf"))
        return out

    def _chiudi_prima_dell_invio(self, w: dict[str, Path], n: str, perche: str, prova: dict) -> RispostaInvio:
        """runInvio non e' stato lanciato. «Non trasmesso» (la copia torna inviabile) SOLO se le cartelle di Multifile sono
        tornate pulite; altrimenti incerto, perche' un file rimasto potrebbe partire con il prossimo invio di Multifile."""
        tolti = self._togli(w["da_autenticare"] / f"{n}.dcm", w["da_inviare"] / f"{n}.ccf")
        residui = self._residui(w, n)
        if residui:
            return RispostaInvio("incerto", motivo=(
                perche + ". Il programma non ha lanciato l'invio, ma nelle cartelle di Multifile sono rimasti file che "
                "potrebbero partire con il prossimo invio: " + ", ".join(residui[:5]) + ". NON reinviare: controlla in "
                "Multifile, togli i file di questa pratica (nome «" + n + "») e registra «invio non avvenuto» indicando "
                "dove l'hai verificato, oppure rileggi gli esiti di Multifile."))
        return self._non_partito(perche + ". L'invio non e' stato avviato.", {**prova, "file_tolti": tolti})

    def _blocca(self, w: dict[str, Path]) -> Path:
        """Un invio alla volta con questa installazione di Multifile: blocco nel processo e file di blocco nella cartella
        di lavoro (vale anche per un secondo programma aperto). Un blocco piu' vecchio della durata massima di un invio e'
        di un programma chiuso a meta': si sostituisce."""
        if not _BLOCCO_PROCESSO.acquire(blocking=False):
            raise DatiNonValidi("e' gia' in corso un invio con Entratel-Multifile da questo programma: attendi che finisca")
        blocco = w["esiti"].parent / BLOCCO
        try:
            try:
                if time.time() - blocco.stat().st_mtime > self.attesa_autentica + self.attesa_invio + 300:
                    blocco.unlink()
            except FileNotFoundError:
                pass
            with open(blocco, "x", encoding="utf-8") as f:
                f.write(f"invio in corso dal programma Successioni (processo {os.getpid()}, {ora()})\n")
        except FileExistsError:
            _BLOCCO_PROCESSO.release()
            raise DatiNonValidi("e' gia' in corso un invio con Entratel-Multifile da un altro programma Successioni aperto "
                                f"(file {blocco}): attendi che finisca") from None
        except OSError as e:
            _BLOCCO_PROCESSO.release()
            raise DatiNonValidi(f"impossibile scrivere nella cartella di Multifile ({e})") from None
        return blocco

    @staticmethod
    def _sblocca(blocco: Path) -> None:
        try:
            blocco.unlink()
        except OSError:
            pass
        _BLOCCO_PROCESSO.release()

    # ------------------------------------------------------------------ trasporto
    def trasmetti(self, file: bytes, nome: str, metadati: dict) -> RispostaInvio:
        """Autentica e invia, un invio alla volta. ``non_trasmesso`` solo se runInvio non e' stato lanciato E le cartelle di
        Multifile sono tornate pulite; ogni dubbio resta ``incerto`` (niente reinvio senza verifica)."""
        n = self.nome_base
        try:
            self.verifica_pronto()
            w = self.cartelle()
            blocco = self._blocca(w)
        except (DatiNonValidi, OSError) as e:
            motivo = getattr(e, "messaggio", None) or f"{type(e).__name__}: {e}"
            return self._non_partito(f"Multifile non avviato: {motivo}", {"fase": "preparazione"})
        try:
            return self._trasmetti_bloccato(w, n)
        finally:
            self._sblocca(blocco)

    def _trasmetti_bloccato(self, w: dict[str, Path], n: str) -> RispostaInvio:
        dcm_p, ccf_p = w["da_autenticare"] / f"{n}.dcm", w["da_inviare"] / f"{n}.ccf"
        try:
            self.verifica_pronto(ignora_blocco=True)   # di nuovo, con il blocco preso: le cartelle devono essere ancora vuote
            with open(dcm_p, "xb") as f:   # mai sovrascrivere: se esiste gia' qualcosa con questo nome ci si ferma
                f.write(self.dcm)
        except (DatiNonValidi, OSError) as e:
            motivo = getattr(e, "messaggio", None) or f"{type(e).__name__}: {e}"
            return self._non_partito(f"Multifile non avviato: {motivo}", {"fase": "preparazione"})
        t0 = time.time()
        try:
            codice = self.esegui(comando(self.base, "runAutentica"), self.base / "prog", self.attesa_autentica, True)
        except ProcessoNonChiuso as e:
            return RispostaInvio("incerto", motivo=f"{e}: puo' ancora produrre il file da inviare. NON reinviare: chiudi "
                                 "Multifile, controlla le sue cartelle e registra l'esito.")
        except (TimeoutError, OSError) as e:
            return self._chiudi_prima_dell_invio(w, n, f"autenticazione non conclusa ({e})", {"fase": "autenticazione"})
        testo = self._esi_dopo(w["esiti"], t0)
        aut = self._righe(testo, "AUTENTICA", n)
        ultima = aut[-1] if aut else None
        if ultima is None:
            # il comando e' terminato senza esito: Multifile puo' essere ancora al lavoro (comando che ritorna subito)
            self._togli(dcm_p, ccf_p)
            residui = self._residui(w, n)
            return RispostaInvio("incerto", motivo=(
                f"Multifile non ha registrato l'esito dell'autenticazione di questo file (codice {codice}): puo' essere "
                "ancora al lavoro o non essere partito (vedi il log di Multifile). Il programma non ha lanciato l'invio. "
                + ("Nelle sue cartelle ci sono: " + ", ".join(residui[:5]) + ". " if residui else "")
                + "NON reinviare: controlla in Multifile e, se il file «" + n + "» non e' stato inviato, togli i suoi file e "
                "registra «invio non avvenuto» indicando dove l'hai verificato."))
        if ultima.get("resultCode") != "00" or not ccf_p.is_file():
            perche = (f"autenticazione non riuscita (resultCode {ultima.get('resultCode')}): vedi il log di Multifile"
                      if ultima.get("resultCode") != "00"
                      else "dopo l'autenticazione manca il file .ccf nella cartella dei file da inviare")
            return self._chiudi_prima_dell_invio(w, n, perche, {"fase": "autenticazione", "codice_uscita": codice,
                                                                "riga": ultima})
        self._togli(dcm_p)   # autenticato: il .dcm non deve ripartire in un'altra autenticazione
        altri = [p.name for p in w["da_inviare"].iterdir() if p.is_file() and p != ccf_p]
        if dcm_p.exists():
            altri.append(str(dcm_p))
        if altri:
            return self._chiudi_prima_dell_invio(
                w, n, "nelle cartelle di Multifile sono comparsi altri file (" + ", ".join(altri[:5]) + "): l'invio non "
                "e' stato avviato per non trasmetterli insieme a questa dichiarazione", {"fase": "prima dell'invio"})
        t1 = time.time()
        try:
            codice = self.esegui(comando(self.base, "runInvio"), self.base / "prog", self.attesa_invio, False)
        except (TimeoutError, OSError) as e:
            # runInvio puo' essere ancora al lavoro: il .ccf non si tocca (lo sta trasmettendo o lo ha gia' spostato)
            return RispostaInvio("incerto", motivo=f"runInvio: {e}. Il file puo' essere partito: NON reinviare, "
                                 "rileggi gli esiti di Multifile o riconcilia.",
                                 evidenze={"esi": self._esi_dopo(w["esiti"], t1)} if w["esiti"].is_dir() else None)
        # runInvio e' terminato: se il .ccf di questa pratica e' ancora fra i file da inviare lo si toglie, perche' un
        # successivo invio di altre dichiarazioni con Multifile non lo trasmetta di nuovo senza che nessuno lo sappia
        tolti = self._togli(ccf_p)
        return RispostaInvio("incerto", motivo=f"runInvio terminato (codice {codice}) senza un esito INVIO abbinabile a "
                             "questo file nei file di esito di Multifile: NON reinviare, verifica e riconcilia."
                             + (" Il file .ccf rimasto fra i file da inviare e' stato tolto: Multifile non lo trasmettera' "
                                "insieme ad altri file." if tolti else ""),
                             evidenze={"esi": self._esi_dopo(w["esiti"], t1)})

    @staticmethod
    def _non_partito(motivo: str, prova: dict) -> RispostaInvio:
        return RispostaInvio("non_trasmesso", motivo=motivo, prova={
            "metodo": "Entratel-Multifile: invio non avviato dal programma (runInvio non lanciato)", "ts": ora(), **prova})

    def consulta(self, riferimento: dict) -> RispostaInvio:
        """Rilegge i file di esito di Multifile (tutti i .esi recenti): l'adattatore abbina solo righe riferibili al tentativo."""
        try:
            w = self.cartelle()
        except DatiNonValidi as e:
            return RispostaInvio("sconosciuto", motivo="esiti di Multifile non leggibili: " + e.messaggio)
        testo = self._esi_dopo(w["esiti"], 0) if w["esiti"].is_dir() else ""
        if not testo.strip():
            return RispostaInvio("sconosciuto", motivo="nessun file di esito di Multifile da rileggere")
        return RispostaInvio("sconosciuto", motivo="nessuna riga INVIO dei file di esito di Multifile e' riferibile "
                             "con certezza a questo invio: verifica e riconcilia con il protocollo", evidenze={"esi": testo})
