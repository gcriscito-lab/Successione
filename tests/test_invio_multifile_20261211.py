"""Invio con Entratel-Multifile dal programma (richiesta dell'utente dell'11/12/2026).

NESSUN INVIO REALE: Multifile e' sostituito da un DOPPIO DI TEST (``MultifileFinto``) che crea i file come li descrive il
manuale ufficiale v1.1.1 (cartelle pp. 9-12, .ccf p. 16, file di esito pp. 38, 42, 58-60) e non trasmette nulla. Queste
prove verificano il comportamento del programma intorno a Multifile, non l'interoperabilita' con l'Agenzia: il primo
invio vero lo fa il professionista su una pratica effettiva autorizzata.
"""
import builtins
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import successioni.collegamenti.invio as I
from successioni.archivio import Archivio
from successioni.collegamenti.base import ConfermaNonValida, DepositoArtefatti, Esito, RegistroJob, ReinvioNonAmmesso
from successioni.collegamenti.multifile import BLOCCO, CARTELLE, TrasportoMultifile, cartella_lavoro, esegui_in_console
from successioni.errori import DatiNonValidi
from successioni.servizio import Servizio

FIX = Path(I.__file__).parent / "fixture" / "controllo_reale_20261101"
DCM = b"DCM SINTETICO: file controllato di prova, non prodotto dal componente ufficiale"


def installa_multifile_finto(base: Path) -> Path:
    mf = base / "Entratel-Multifile"
    (mf / "prog").mkdir(parents=True)
    for n in ("runAutentica", "runInvio"):
        (mf / "prog" / (n + (".bat" if os.name == "nt" else ".sh"))).write_text("rem doppio di test\n")
    for c in CARTELLE.values():
        (mf / "Entratel_MF_cartelle" / c).mkdir(parents=True)
    (mf / "config").mkdir()
    (mf / "config" / "invioMF.cfg").write_text("CONTENUTO CHE IL PROGRAMMA NON DEVE LEGGERE\n")
    return mf


def ora_esi(delta: timedelta = timedelta(0)) -> str:
    return (datetime.now() + delta).strftime("%d%m%Y%H%M%S")


class MultifileFinto:
    """DOPPIO DI TEST dei comandi runAutentica/runInvio: produce .ccf, sposta i file inviati e scrive il .esi."""

    def __init__(self, mf: Path, *, autentica="00", invio="00", protocollo="26121112000012345", scade=None,
                 senza_esito=None, intruso=None):
        self.mf, self.autentica, self.invio, self.protocollo = mf, autentica, invio, protocollo
        self.scade, self.senza_esito, self.intruso = scade, senza_esito, intruso
        self.chiamate = []
        self.lav = cartella_lavoro(mf)

    def __call__(self, cmd: Path, cwd: Path, attesa: float, termina: bool) -> int:
        self.chiamate.append(cmd.stem)
        assert cwd == self.mf / "prog"
        assert (self.lav / BLOCCO).is_file(), "il blocco dell'invio c'e' mentre Multifile lavora"
        if self.scade == cmd.stem:
            raise TimeoutError(f"{cmd.name}: scaduto (doppio di test)")
        if self.intruso:   # un altro file compare nelle cartelle mentre Multifile lavora (invio a mano in parallelo)
            (self.lav / "file_da_inviare" / self.intruso).write_bytes(b"altro")
        righe = []
        if cmd.stem == "runAutentica":
            for p in sorted((self.lav / "file_da_autenticare").iterdir()):
                if self.autentica == "00":
                    (self.lav / "file_da_inviare" / (p.stem + ".ccf")).write_bytes(b"CCF " + p.read_bytes())
                righe.append({"tipoOperazione": "AUTENTICA", "resultCode": self.autentica, "startDate": ora_esi(),
                              "endDate": ora_esi(), "fileName": p.name, "versioneApplicazione": "1.7.6"})
        else:
            for p in sorted((self.lav / "file_da_inviare").glob("*.ccf")):
                riga = {"tipoOperazione": "INVIO", "resultCode": self.invio, "startDate": ora_esi(), "endDate": ora_esi(),
                        "fileName": p.name, "versioneApplicazione": "1.7.6"}
                if self.invio == "00":
                    p.replace(self.lav / "file_inviati" / p.name)
                    riga["protocollo"] = self.protocollo
                righe.append(riga)
        if self.senza_esito != cmd.stem:
            scrivi_esi(self.lav, righe)
        return 0


def scrivi_esi(lav: Path, righe: list[dict], *, vecchio: bool = False) -> Path:
    p = lav / "file_esiti" / f"esito_{datetime.now().strftime('%d%m%Y_%H%M%S')}_{time.perf_counter_ns()}.esi"
    p.write_text("\n".join(json.dumps(r) for r in righe), encoding="utf-8")
    if vecchio:
        t = time.time() - 3 * 86400
        os.utime(p, (t, t))
    return p


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    arch = Archivio(tmp_path / "dati")
    sv = Servizio(arch)
    pid = sv.crea_pratica("Invio Multifile", iniziali=[
        {"op": "upsert", "coll": "persone", "id": "p_def00001", "campi": {"cognome": "ROSSI", "ruolo": "defunto"}}])["pratica_id"]
    xml = tmp_path / "SUC13_prova.xml"
    xml.write_bytes((FIX / "frontespizio.xml").read_bytes())
    mf = installa_multifile_finto(tmp_path)
    monkeypatch.setenv("SUCCESSIONI_ENTRATEL_MULTIFILE", str(mf))
    sv._assestamento_multifile = 0
    return {"arch": arch, "sv": sv, "pid": pid, "xml": xml, "mf": mf, "lav": cartella_lavoro(mf)}


def copia_confermata(ctx, *, con_dcm=True) -> tuple[str, str]:
    """Copia congelata e confermata, con un controllo ufficiale FINTO (riga creata nel registro dal test) che porta il .dcm."""
    from successioni.collegamenti.base import sha256_file
    d = ctx["sv"].leggi(ctx["pid"])
    art = [DepositoArtefatti(ctx["arch"]).salva_bytes(DCM, "ctl.dcm", "file_controllato_dcm")] if con_dcm else []
    ctl, _ = RegistroJob(ctx["arch"]).crea("controllo_ufficiale", ctx["pid"], {
        "xml_sha256": sha256_file(ctx["xml"]), "impronta_dichiarativa": d["impronta_dichiarativa"], "doppio_di_test": True},
        stato="completato", risultato={"esito": "passato", "stato_controllo": "positivo", "artefatti": art})
    ad = I.InvioAdattatore(ctx["arch"])
    c = ad.prepara(ctx["pid"], elaborati=[{"percorso": ctx["xml"], "ruolo": "telematico"}], importi={"totale": "0.00"},
                   profilo={"cf": "AAAAAA00A00A000A"}, controllo_job_id=ctl["job_id"])
    ad.conferma(c.job_id, impronta_mostrata=c.dettaglio["impronta_conferma"], utente="professionista")
    return c.job_id, ctl["job_id"]


def file_in(lav: Path, cartella: str) -> list[str]:
    return sorted(p.name for p in (lav / cartella).iterdir())


# --------------------------------------------------------------------------------------------- percorso completo
def test_invio_con_multifile_registra_il_protocollo(ctx):
    cid, ctl = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-1", modalita="multifile")
    assert finto.chiamate == ["runAutentica", "runInvio"]
    assert r["stato"] == "trasmesso" and r["dettaglio"]["protocollo"] == "26121112000012345"
    assert r["dettaglio"]["via"] == "multifile" and r["esito"] == Esito.PASSATO.value
    assert "protocollo 26121112000012345" in r["avvertenza"]
    assert r["dettaglio"]["prova"]["metodo"] == "file .esi di Entratel-Multifile"
    # il file consegnato a Multifile e' il .dcm del controllo, con il nome che la riconciliazione riconosce
    assert file_in(ctx["lav"], "file_inviati") == [ctl.lower() + ".ccf"]
    assert (ctx["lav"] / "file_inviati" / (ctl.lower() + ".ccf")).read_bytes() == b"CCF " + DCM
    assert file_in(ctx["lav"], "file_da_autenticare") == [] and file_in(ctx["lav"], "file_da_inviare") == []
    assert not (ctx["lav"] / BLOCCO).exists()   # il blocco si toglie a fine invio
    st = ctx["sv"].invio_stato(ctx["pid"])
    assert st["elenco_copie"][0]["stato"] == "trasmessa" and st["elenco_copie"][0]["protocollo"] == "26121112000012345"
    # la stessa richiesta ripetuta non rilancia Multifile
    ctx["sv"].invio_trasmetti(cid, "k-mf-1", modalita="multifile")
    assert finto.chiamate == ["runAutentica", "runInvio"]


def test_altri_file_nelle_cartelle_fermano_tutto_prima_di_registrare(ctx):
    cid, _ = copia_confermata(ctx)
    (ctx["lav"] / "file_da_inviare" / "ALTRA_DICHIARAZIONE.ccf").write_bytes(b"altro")
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    st = ctx["sv"].invio_multifile_stato()
    assert st["disponibile"] is False and "ALTRA_DICHIARAZIONE.ccf" in st["motivo"]
    with pytest.raises(DatiNonValidi, match="altri file"):
        ctx["sv"].invio_trasmetti(cid, "k-mf-2", modalita="multifile")
    assert finto.chiamate == []
    copia = ctx["sv"].invio_copia(cid)
    assert copia["stato"] == "confermata" and copia["dettaglio"]["tentativi"] == []
    assert file_in(ctx["lav"], "file_da_inviare") == ["ALTRA_DICHIARAZIONE.ccf"]


def test_autenticazione_non_riuscita_non_avvia_l_invio(ctx):
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], autentica="11")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-3", modalita="multifile")
    assert finto.chiamate == ["runAutentica"]
    assert r["stato"] == "non_trasmesso" and "resultCode 11" in r["dettaglio"]["motivazione"]
    assert r["dettaglio"]["prova"]["fase"] == "autenticazione"
    assert file_in(ctx["lav"], "file_da_autenticare") == [] and file_in(ctx["lav"], "file_da_inviare") == []
    assert ctx["sv"].invio_copia(cid)["stato"] == "confermata"   # nuovo tentativo esplicito possibile
    finto2 = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    r2 = ctx["sv"].invio_trasmetti(cid, "k-mf-3b", modalita="multifile")
    assert r2["stato"] == "trasmesso" and finto2.chiamate == ["runAutentica", "runInvio"]


def test_autenticazione_scaduta_e_cartelle_pulite_non_trasmesso(ctx):
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], scade="runAutentica")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-4b", modalita="multifile")
    assert r["stato"] == "non_trasmesso" and "autenticazione non conclusa" in r["dettaglio"]["motivazione"]
    assert finto.chiamate == ["runAutentica"] and not (ctx["lav"] / BLOCCO).exists()


def test_autenticazione_senza_esito_resta_incerta(ctx):
    """Il comando torna senza esito: Multifile puo' essere ancora al lavoro. Non si dichiara «non trasmesso»."""
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], senza_esito="runAutentica")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-4", modalita="multifile")
    assert finto.chiamate == ["runAutentica"]
    assert r["stato"] == "esito_incerto" and "non ha registrato l'esito" in r["azione_richiesta"]
    assert ctx["sv"].invio_copia(cid)["stato"] == "in_invio"
    assert file_in(ctx["lav"], "file_da_inviare") == []   # il .ccf prodotto senza esito non resta pronto a partire


def test_file_rimasti_nelle_cartelle_rendono_incerto(ctx):
    """Autenticazione negativa ma un file e' comparso fra quelli da inviare: potrebbe partire con il prossimo invio."""
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], autentica="11", intruso="ALTRO.ccf")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-11", modalita="multifile")
    assert finto.chiamate == ["runAutentica"]
    assert r["stato"] == "esito_incerto" and "ALTRO.ccf" in r["azione_richiesta"]
    # autenticazione riuscita ma un altro file fra quelli da inviare: l'invio non parte, resta incerto
    (ctx["lav"] / "file_da_inviare" / "ALTRO.ccf").unlink()
    cid2 = ctx["sv"].invio_copia(cid)["job_id"]
    assert cid2 == cid


def test_intruso_dopo_l_autenticazione_ferma_l_invio(ctx):
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], intruso="ALTRO.ccf")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-12", modalita="multifile")
    assert finto.chiamate == ["runAutentica"]   # runInvio non lanciato: ALTRO.ccf partirebbe insieme
    assert r["stato"] == "esito_incerto" and "ALTRO.ccf" in r["azione_richiesta"]
    assert file_in(ctx["lav"], "file_inviati") == []


def test_un_invio_alla_volta(ctx):
    cid, _ = copia_confermata(ctx)
    (ctx["lav"] / BLOCCO).write_text("invio in corso da un altro programma")
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    st = ctx["sv"].invio_multifile_stato()
    assert st["disponibile"] is False and "in corso" in st["motivo"]
    with pytest.raises(DatiNonValidi, match="in corso"):
        ctx["sv"].invio_trasmetti(cid, "k-mf-13", modalita="multifile")
    assert finto.chiamate == [] and ctx["sv"].invio_copia(cid)["dettaglio"]["tentativi"] == []
    # un blocco rimasto da un programma chiuso a meta' (piu' vecchio della durata massima) non ferma per sempre
    t = time.time() - 3 * 3600
    os.utime(ctx["lav"] / BLOCCO, (t, t))
    assert ctx["sv"].invio_trasmetti(cid, "k-mf-13b", modalita="multifile")["stato"] == "trasmesso"
    assert not (ctx["lav"] / BLOCCO).exists()


def test_invio_negativo_resta_incerto_e_non_si_reinvia(ctx):
    cid, _ = copia_confermata(ctx)
    ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], invio="05")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-5", modalita="multifile")
    assert r["stato"] == "esito_incerto" and "resultCode 05" in r["azione_richiesta"]
    assert ctx["sv"].invio_copia(cid)["stato"] == "in_invio"
    # il .ccf non inviato non resta pronto a partire con il prossimo invio di Multifile
    assert file_in(ctx["lav"], "file_da_inviare") == [] and "tolto" in r["azione_richiesta"]
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    with pytest.raises(ReinvioNonAmmesso):
        ctx["sv"].invio_trasmetti(cid, "k-mf-5b", modalita="multifile")
    assert finto.chiamate == []


def test_invio_scaduto_poi_esito_riletto_da_multifile(ctx):
    cid, ctl = copia_confermata(ctx)
    ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], scade="runInvio")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-6", modalita="multifile")
    assert r["stato"] == "esito_incerto" and "NON reinviare" in r["azione_richiesta"]
    tid = r["job_id"]
    assert ctx["sv"].invio_stato(ctx["pid"])["tentativo_aperto"]["via"] == "multifile"
    # piu' tardi Multifile completa l'invio e scrive il suo esito: «Rileggi gli esiti di Multifile»
    scrivi_esi(ctx["lav"], [{"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "endDate": ora_esi(),
                             "fileName": ctl.lower() + ".ccf", "versioneApplicazione": "1.7.6", "protocollo": "26121299999"}])
    r2 = ctx["sv"].invio_riconcilia(tid)
    assert r2["stato"] == "trasmesso" and r2["dettaglio"]["protocollo"] == "26121299999"


def test_esito_vecchio_o_di_un_altro_file_non_vale(ctx):
    cid, ctl = copia_confermata(ctx)
    scrivi_esi(ctx["lav"], [{"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(-timedelta(days=3)),
                             "endDate": ora_esi(-timedelta(days=3)), "fileName": ctl.lower() + ".ccf",
                             "protocollo": "VECCHIO0001"}], vecchio=True)
    ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], senza_esito="runInvio")
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-7", modalita="multifile")
    assert r["stato"] == "esito_incerto"
    scrivi_esi(ctx["lav"], [{"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "endDate": ora_esi(),
                             "fileName": "ALTRO_FILE.ccf", "protocollo": "ALTRUI0001"}])
    r2 = ctx["sv"].invio_riconcilia(r["job_id"])
    assert r2["stato"] == "esito_incerto" and not r2["dettaglio"].get("protocollo")
    motivi = {c["motivo_scarto"] for c in r2["dettaglio"]["candidati"]}
    assert any("precedente" in m for m in motivi) and any("non riferibile" in m for m in motivi)


def test_rileggendo_valgono_solo_le_righe_del_file_consegnato(ctx):
    """Con l'invio fatto dal programma vale solo il nome «ctl_…»: una riga di un'altra pratica inviata a mano con il nome
    generico copia_congelata non deve dare a questa pratica il protocollo altrui."""
    cid, ctl = copia_confermata(ctx)
    ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"], scade="runInvio")
    tid = ctx["sv"].invio_trasmetti(cid, "k-mf-14", modalita="multifile")["job_id"]
    scrivi_esi(ctx["lav"], [{"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "fileName": "copia_congelata.ccf",
                             "protocollo": "ALTRA_PRATICA_1"},
                            {"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "fileName": "successione_rev1.ccf",
                             "protocollo": "ALTRA_PRATICA_2"}])
    r = ctx["sv"].invio_riconcilia(tid)
    assert r["stato"] == "esito_incerto" and not r["dettaglio"].get("protocollo")
    # due righe diverse per il nostro file: non si sceglie
    scrivi_esi(ctx["lav"], [{"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "fileName": ctl.lower() + ".ccf",
                             "protocollo": "P1"},
                            {"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora_esi(), "fileName": ctl.lower() + ".ccf",
                             "protocollo": "P2"}])
    r = ctx["sv"].invio_riconcilia(tid)
    assert r["stato"] == "esito_incerto" and not r["dettaglio"].get("protocollo")
    assert {c["protocollo"] for c in r["dettaglio"]["candidati"]} == {"P1", "P2"}


# --------------------------------------------------------------------------------------------- limiti e sicurezza
def test_solo_dall_interfaccia_e_con_il_file_controllato(ctx):
    cid, _ = copia_confermata(ctx)
    finto = ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    with pytest.raises(ConfermaNonValida, match="solo dall'interfaccia"):
        ctx["sv"].invio_trasmetti(cid, "k-mf-8", modalita="multifile", canale="mcp")
    ctx2_cid, _ = copia_confermata(ctx, con_dcm=False)
    with pytest.raises(DatiNonValidi, match="file controllato"):
        ctx["sv"].invio_trasmetti(ctx2_cid, "k-mf-8b", modalita="multifile")
    assert finto.chiamate == []


def test_non_legge_i_file_di_configurazione(ctx, monkeypatch):
    """Le credenziali stanno nei .cfg di Multifile: il programma non li apre mai."""
    cid, _ = copia_confermata(ctx)
    aperti = []
    vero_open, vero_rb, vero_rt = builtins.open, Path.read_bytes, Path.read_text

    def spia_open(f, *a, **k):
        aperti.append(str(f))
        return vero_open(f, *a, **k)

    monkeypatch.setattr(builtins, "open", spia_open)
    monkeypatch.setattr(Path, "read_bytes", lambda self: (aperti.append(str(self)), vero_rb(self))[1])
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (aperti.append(str(self)), vero_rt(self, *a, **k))[1])
    ctx["sv"]._esecutore_multifile = MultifileFinto(ctx["mf"])
    ctx["sv"].invio_multifile_stato()
    assert ctx["sv"].invio_trasmetti(cid, "k-mf-9", modalita="multifile")["stato"] == "trasmesso"
    assert not [p for p in aperti if p.lower().endswith(".cfg")]


def test_stato_di_multifile(ctx, monkeypatch, tmp_path):
    st = ctx["sv"].invio_multifile_stato()
    assert st["disponibile"] is True and st["motivo"] == "pronto" and st["cartelle"]["esiti"].endswith("file_esiti")
    assert "v1.1.1" in st["fonte"]
    (comando := ctx["mf"] / "prog" / ("runInvio" + (".bat" if os.name == "nt" else ".sh"))).unlink()
    assert "runInvio" in ctx["sv"].invio_multifile_stato()["motivo"]
    monkeypatch.setenv("SUCCESSIONI_ENTRATEL_MULTIFILE", str(tmp_path / "inesistente"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profilo"))
    for v in ("SystemDrive", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        monkeypatch.delenv(v, raising=False)
    assert ctx["sv"].invio_multifile_stato()["disponibile"] is False
    assert comando.name.startswith("runInvio")


@pytest.mark.skipif(os.name != "nt", reason="comandi .bat di Windows")
def test_comandi_bat_lanciati_davvero(ctx, tmp_path, monkeypatch):
    """I .bat del doppio di test chiamano uno script Python: prova il lancio vero del processo e l'attesa della fine, con
    Multifile in una cartella con spazi e parentesi come «C:\\Program Files (x86)»."""
    import shutil
    nuova = tmp_path / "Program Files (x86)" / "Entratel-Multifile"
    shutil.move(str(ctx["mf"]), str(nuova))
    ctx["mf"], ctx["lav"] = nuova, cartella_lavoro(nuova)
    monkeypatch.setenv("SUCCESSIONI_ENTRATEL_MULTIFILE", str(nuova))
    cid, ctl = copia_confermata(ctx)
    script = tmp_path / "finto_mf.py"
    script.write_text(
        "import json, sys, pathlib, datetime\n"
        "op, lav = sys.argv[1], pathlib.Path(sys.argv[2])\n"
        "ora = datetime.datetime.now().strftime('%d%m%Y%H%M%S')\n"
        "righe = []\n"
        "if op == 'autentica':\n"
        "    for p in (lav / 'file_da_autenticare').iterdir():\n"
        "        (lav / 'file_da_inviare' / (p.stem + '.ccf')).write_bytes(b'CCF')\n"
        "        righe.append({'tipoOperazione': 'AUTENTICA', 'resultCode': '00', 'startDate': ora, 'fileName': p.name})\n"
        "else:\n"
        "    for p in (lav / 'file_da_inviare').glob('*.ccf'):\n"
        "        p.replace(lav / 'file_inviati' / p.name)\n"
        "        righe.append({'tipoOperazione': 'INVIO', 'resultCode': '00', 'startDate': ora, 'fileName': p.name,\n"
        "                      'protocollo': '26121200000000777'})\n"
        "(lav / 'file_esiti' / ('esito_' + op + '_' + ora + '.esi')).write_text('\\n'.join(json.dumps(r) for r in righe))\n",
        encoding="utf-8")
    lav = ctx["lav"]
    for nome, op in (("runAutentica", "autentica"), ("runInvio", "invio")):
        (ctx["mf"] / "prog" / f"{nome}.bat").write_text(f'@echo off\r\n"{sys.executable}" "{script}" {op} "{lav}"\r\n')
    ctx["sv"]._esecutore_multifile = lambda c, w, a, t: esegui_in_console(c, w, a, t, visibile=False)
    r = ctx["sv"].invio_trasmetti(cid, "k-mf-10", modalita="multifile")
    assert r["stato"] == "trasmesso" and r["dettaglio"]["protocollo"] == "26121200000000777"
    assert file_in(lav, "file_inviati") == [ctl.lower() + ".ccf"]


def test_trasporto_senza_dcm_serve_solo_a_rileggere(ctx):
    tr = TrasportoMultifile(ctx["mf"])
    with pytest.raises(DatiNonValidi, match="file controllato"):
        tr.verifica_pronto()
    assert tr.consulta({}).tipo == "sconosciuto"
