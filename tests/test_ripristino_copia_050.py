"""Ripristino VERO di una copia di sicurezza della 0.5 (schema 1) nella 0.6: prova mancante segnalata dalla revisione della 0.6
(12/12/2026). La copia in ``tests/fixture_copia_050/copia`` l'ha fatta il codice della 0.5.0 (``genera_con_050.py``): due
pratiche sintetiche, un documento del quadro EG con il suo derivato PDF/A, un'esportazione registrata. Il ripristino passa dal
comando ``successioni ripristina`` in un processo a parte, come lo farebbe lo studio; poi la 0.6 apre l'archivio e ci lavora
(pagina iniziale, archiviazione, documenti di lavoro, sostitutiva, nuova copia). Dati sintetici, nessun invio."""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from successioni import archivio as AR
from successioni import backup_archivio as BK
from successioni import cruscotto as C
from successioni.integrita import verifica_copia
from successioni.servizio import Servizio

FIXTURE = Path(__file__).parent / "fixture_copia_050"
ORIGINE = json.loads((FIXTURE / "origine.json").read_text(encoding="utf-8"))
SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))
    monkeypatch.delenv("SUCCESSIONI_CONFIG", raising=False)


@pytest.fixture
def copia(tmp_path):
    """La copia della 0.5.0 in una cartella temporanea (la fixture del repository non si tocca mai)."""
    dest = tmp_path / "20261213-105818-manuale"
    shutil.copytree(FIXTURE / "copia", dest)
    return dest


def _impronte(cartella: Path) -> dict[str, str]:
    return {p.relative_to(cartella).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(cartella.rglob("*")) if p.is_file()}


def _ripristina_da_comando(copia: Path, destinazione: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    """``successioni ripristina <copia> --destinazione <cartella>`` in un processo a parte, con il codice di questo repository."""
    env = {**os.environ, "PYTHONPATH": str(SRC), "SUCCESSIONI_BACKUP": str(tmp_path / "backup"),
           "SUCCESSIONI_DATA": str(tmp_path / "dati-non-usati"), "PYTHONIOENCODING": "utf-8"}
    env.pop("SUCCESSIONI_CONFIG", None)
    return subprocess.run([sys.executable, "-c", "import sys; from successioni.cli import main; sys.exit(main(sys.argv[1:]))",
                           "ripristina", str(copia), "--destinazione", str(destinazione)],
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)


def test_la_copia_e_davvero_della_050():
    assert ORIGINE["versione"] == "0.5.0" and ORIGINE["schema"] == 1
    assert AR.versione_db(FIXTURE / "copia" / "archivio.sqlite3") == 1
    verifica_copia(FIXTURE / "copia", 1)                       # integra: database, riferimenti e impronte dei file


def test_ripristino_da_comando_e_lavoro_con_la_06(copia, tmp_path):
    prima = _impronte(copia)
    dest = tmp_path / "Successioni-ripristinato"
    r = _ripristina_da_comando(copia, dest, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Backup ripristinato" in r.stdout
    # la copia non cambia: resta alla 0.5 e si puo' ripristinare ancora (anche con la 0.5)
    assert _impronte(copia) == prima and AR.versione_db(copia / "archivio.sqlite3") == 1
    # l'archivio ripristinato e' gia' alla versione corrente (2 nella 0.6, 3 con la quadratura), con la copia «prima della
    # migrazione» alla versione di partenza
    assert AR.versione_db(dest / "archivio.sqlite3") == AR.SCHEMA_VERSIONE >= 2
    sv = Servizio(AR.Archivio(dest))
    pm = [b for b in BK.elenco(sv.arch) if f"prima-migrazione-1-{AR.SCHEMA_VERSIONE}" in b["nome"]]
    assert len(pm) == 1 and AR.versione_db(BK.cartella_backup(sv.arch) / pm[0]["nome"] / "archivio.sqlite3") == 1

    # pratiche, revisioni e allegati come nella 0.5
    p1, p2 = ORIGINE["pratiche"]
    elenco = {p["id"]: p for p in sv.elenca()}
    assert set(elenco) == {p1, p2} and all(p["archiviata"] is None for p in elenco.values())
    assert elenco[p1]["titolo"] == "Successione Copia050 Uno"
    assert [x["cognome"] for x in sv.leggi(p1)["dati"]["persone"]] == ["COPIACINQUE", "COPIACINQUE"]
    assert len(sv.revisioni(p1)) == 2
    allegati = {a["id"]: a for a in sv.elenca_allegati(p1)}
    assert set(allegati) == {ORIGINE["originale"], ORIGINE["derivato"]}
    assert allegati[ORIGINE["derivato"]]["origine_id"] == ORIGINE["originale"]
    assert all(a["uso"] == "eg" for a in allegati.values())   # colonna nuova della 0.6: i vecchi allegati restano del quadro EG
    for a in allegati.values():
        f = dest / a["percorso"]
        assert hashlib.sha256(f.read_bytes()).hexdigest() == a["sha256"]
    assert [d["allegato_id"] for d in sv.leggi(p1)["dati"]["documenti_ref"]] == [ORIGINE["derivato"]]

    # pagina iniziale: stato calcolato e salvato nelle tabelle nuove della 0.6
    c = C.cruscotto(sv, tutte=True)
    assert c["totale"] == 2 and {v["pratica_id"] for v in c["pratiche"]} == {p1, p2}
    with sv.arch.lettura() as cn:
        assert cn.execute("SELECT COUNT(*) FROM stato_pratiche").fetchone()[0] == 2
    # archiviazione (0.6): va in fondo e non conta fra le da lavorare
    assert sv.archivia_pratica(p2)["archiviata"]
    c = C.cruscotto(sv, tutte=True)
    assert c["pratiche"][-1]["pratica_id"] == p2 and c["pratiche"][-1]["archiviata"]
    # documento di lavoro (0.6) e sostitutiva (0.6) con l'allegato derivato della 0.5
    lettera = tmp_path / "lettera.pdf"
    lettera.write_bytes(b"%PDF-1.4 lettera sintetica della banca")
    dl = sv.acquisisci_file(p1, lettera, uso="lavoro")
    assert [d["id"] for d in sv.documenti_lavoro(p1)] == [dl["allegato_id"]]
    s = sv.prepara_sostitutiva(p1, "2")
    assert s["allegati_copiati"] == 3
    nuovi = {a["id"]: a for a in sv.elenca_allegati(s["pratica_id"])}
    o2 = next(a for a in nuovi.values() if a["ruolo"] == "originale" and a["uso"] == "eg")
    d2 = next(a for a in nuovi.values() if a["ruolo"] == "derivato")
    assert d2["origine_id"] == o2["id"]
    # una nuova copia di sicurezza della 0.6 e' integra
    assert sv.backup_archivio("dopo-ripristino")["verificato"] is True


def test_ripristino_su_una_cartella_con_dati_e_rifiutato(copia, tmp_path):
    dest = tmp_path / "in-uso"
    sv = Servizio(AR.Archivio(dest))
    pid = sv.crea_pratica("Pratica gia' presente")["pratica_id"]
    AR.chiudi_connessioni(dest)
    prima = _impronte(dest)
    r = _ripristina_da_comando(copia, dest, tmp_path)
    assert r.returncode == 2 and "Ripristino non eseguito" in r.stderr
    assert "contiene gia' dati" in r.stderr
    assert _impronte(dest) == prima                         # nulla e' stato toccato
    assert [p["id"] for p in Servizio(AR.Archivio(dest)).elenca()] == [pid]


def test_copia_050_alterata_non_si_ripristina(copia, tmp_path):
    f = next(p for p in (copia / "allegati").rglob("*") if p.is_file())
    f.write_bytes(f.read_bytes() + b"x")                    # un byte in piu': dimensione diversa da quella registrata
    dest = tmp_path / "nuova"
    r = _ripristina_da_comando(copia, dest, tmp_path)
    assert r.returncode == 2 and "alterata" in r.stderr
    assert not (dest / "archivio.sqlite3").exists() or AR.Archivio(dest).e_vuoto()
    # nessuna tabella in piu' e nessuna migrazione sulla copia
    con = sqlite3.connect(copia / "archivio.sqlite3")
    try:
        assert con.execute("PRAGMA user_version").fetchone()[0] == 1
    finally:
        con.close()


def test_ripristino_mentre_la_06_e_aperta_sulla_cartella_vuota(copia, tmp_path):
    """La 0.6 aperta su una cartella dati nuova (pagina iniziale gia' mostrata) e il ripristino fatto da un altro processo:
    lo stesso Servizio, senza riavvio, vede le pratiche ripristinate e la pagina iniziale si calcola sulle tabelle nuove."""
    dest = tmp_path / "aperta"
    sv = Servizio(AR.Archivio(dest))
    assert sv.elenca() == [] and C.cruscotto(sv, tutte=True)["totale"] == 0
    r = _ripristina_da_comando(copia, dest, tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert {p["id"] for p in sv.elenca()} == set(ORIGINE["pratiche"])
    assert C.cruscotto(sv, tutte=True)["totale"] == 2
    assert sv.archivia_pratica(ORIGINE["pratiche"][1])["archiviata"]
