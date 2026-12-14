"""Dichiarazione sostitutiva da una pratica con un allegato DERIVATO (PDF/A di un originale, ``origine_id``): prova mancante
segnalata dalla revisione della 0.6 (12/12/2026). ``Servizio.prepara_sostitutiva`` copia le righe degli allegati con id
nuovi: il derivato copiato deve puntare all'originale COPIATO (non a quello della pratica di partenza), il rigo EG deve citare
il derivato copiato, i file del deposito restano condivisi e l'eliminazione di una pratica non tocca quelli dell'altra.
Dati sintetici, nessun invio."""
import hashlib

import pytest

from successioni.archivio import Archivio
from successioni.servizio import Servizio
from test_pdfa import crea_pdf, gs_ok


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))
    monkeypatch.delenv("SUCCESSIONI_CONFIG", raising=False)


def _con_derivato(tmp_path, reale: bool):
    """Pratica con un originale e il suo derivato; il rigo EG cita il derivato (come dopo «sostituisci l'originale»).
    ``reale``: derivato creato dalla conversione vera (Ghostscript); altrimenti registrato come la conversione lo registra."""
    sv = Servizio(Archivio(tmp_path / "d"))
    pid = sv.crea_pratica("Successione Derivati")["pratica_id"]
    crea_pdf(sv.cartella_ingresso / "albero.pdf", 1)
    orig = sv.acquisisci_da_ingresso(pid, "albero.pdf", tipo_eg="AlberoGenealogico")["allegato_id"]
    if reale:
        der = sv.prepara_pdfa(orig)["derivato"]["allegato_id"]
    else:
        f = tmp_path / "albero_pdfa.pdf"
        crea_pdf(f, 2)                                   # contenuto diverso: impronta e file propri
        with sv.arch.transazione() as c:
            der = sv._registra(c, pid, "albero_pdfa.pdf", f, "derivato", orig, "AlberoGenealogico", None, None,
                               {"esito": "leggibile", "pagine": 2}, {"conversione": {"livello": "1b"}})["allegato_id"]
    rev = sv.leggi(pid)["revisione"]
    sv.aggiorna(pid, rev, [{"op": "upsert", "coll": "documenti_ref", "id": "dr_albero1",
                            "campi": {"allegato_id": der, "tipo_eg": "AlberoGenealogico"}}])
    return sv, pid, orig, der


def _righe(sv, pid):
    with sv.arch.lettura() as c:
        return {r["id"]: dict(r) for r in c.execute("SELECT * FROM allegati WHERE pratica_id=?", (pid,))}


def _verifica_copia_derivato(sv, pid, orig, der):
    prima = _righe(sv, pid)
    r = sv.prepara_sostitutiva(pid, "2")
    nuova = r["pratica_id"]
    assert r["allegati_copiati"] == 2
    copie = _righe(sv, nuova)
    assert not set(copie) & set(prima), "id nuovi per le righe copiate"
    o2 = next(x for x in copie.values() if x["ruolo"] == "originale")
    d2 = next(x for x in copie.values() if x["ruolo"] == "derivato")
    # il derivato copiato discende dall'originale COPIATO
    assert d2["origine_id"] == o2["id"] != orig
    for nuovo, vecchio in ((o2, prima[orig]), (d2, prima[der])):
        assert (nuovo["sha256"], nuovo["percorso"], nuovo["bytes"], nuovo["uso"]) == \
               (vecchio["sha256"], vecchio["percorso"], vecchio["bytes"], vecchio["uso"])   # stesso file, nessuna copia su disco
    # il rigo EG della nuova pratica cita il derivato copiato; la pratica di partenza non cambia
    assert [x["allegato_id"] for x in sv.leggi(nuova)["dati"]["documenti_ref"]] == [d2["id"]]
    assert [x["allegato_id"] for x in sv.leggi(pid)["dati"]["documenti_ref"]] == [der]
    assert _righe(sv, pid) == prima
    # il programma ritrova il derivato a partire dall'originale copiato
    trovato, rap = sv._derivato_esistente(o2["id"])
    assert trovato["id"] == d2["id"] and "conversione" in rap
    assert sorted((x["ruolo"], x["id"]) for x in sv.elenca_allegati(nuova)) == [("derivato", d2["id"]), ("originale", o2["id"])]
    return nuova, o2, d2


def _file_integro(sv, riga) -> bool:
    f = sv.arch.base / riga["percorso"]
    return f.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == riga["sha256"]


def _eliminazioni_indipendenti(sv, pid, nuova, o2, d2):
    # eliminata la pratica di partenza, i file servono ancora alla sostitutiva: restano integri
    r = sv.elimina_pratica(pid, sv.leggi(pid)["titolo"], backup=False)
    assert r["file_cancellati"] == 0
    assert _file_integro(sv, o2) and _file_integro(sv, d2)
    assert sv.backup_archivio("prova")["verificato"] is True           # copia verificata: nessun riferimento rotto
    # eliminata anche la sostitutiva, i file non servono piu' a nessuno
    r = sv.elimina_pratica(nuova, sv.leggi(nuova)["titolo"], backup=False)
    assert r["file_cancellati"] == 2
    assert not (sv.arch.base / o2["percorso"]).exists() and not (sv.arch.base / d2["percorso"]).exists()


def test_sostitutiva_con_derivato_registrato(tmp_path):
    sv, pid, orig, der = _con_derivato(tmp_path, reale=False)
    nuova, o2, d2 = _verifica_copia_derivato(sv, pid, orig, der)
    _eliminazioni_indipendenti(sv, pid, nuova, o2, d2)


@gs_ok
def test_sostitutiva_con_derivato_pdfa_vero(tmp_path):
    sv, pid, orig, der = _con_derivato(tmp_path, reale=True)
    nuova, o2, d2 = _verifica_copia_derivato(sv, pid, orig, der)
    # una nuova conversione dell'originale copiato non crea un doppione: restituisce il derivato copiato
    r = sv.prepara_pdfa(o2["id"])
    assert r.get("gia_convertito") and r["derivato"]["allegato_id"] == d2["id"]
    assert len(sv.elenca_allegati(nuova)) == 2
    _eliminazioni_indipendenti(sv, pid, nuova, o2, d2)


def test_eliminare_prima_la_sostitutiva_lascia_i_file_alla_partenza(tmp_path):
    sv, pid, orig, der = _con_derivato(tmp_path, reale=False)
    prima = _righe(sv, pid)
    nuova = sv.prepara_sostitutiva(pid)["pratica_id"]
    assert sv.elimina_pratica(nuova, sv.leggi(nuova)["titolo"], backup=False)["file_cancellati"] == 0
    assert _righe(sv, pid) == prima and all(_file_integro(sv, r) for r in prima.values())
