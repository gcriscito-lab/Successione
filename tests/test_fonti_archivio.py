"""Fonti e documenti di lavoro nelle operazioni sull'archivio: eliminazione della pratica, copia di sicurezza e ripristino,
copia anonima, sostituzione dell'originale con il PDF/A. Dati sintetici."""
import pytest

from aiuti_fonti import SALDO, documento, pratica
from successioni import backup_archivio as BK
from successioni.anonimizza import copia_anonima
from successioni.archivio import SCHEMA_VERSIONE, Archivio
from successioni.errori import NonTrovato
from successioni.integrita import verifica_copia
from successioni.servizio import Servizio
from telematico_casi import caso_completo
from test_allegati_eg import gs_ok

P_VALORE = "beni[b_conto001].valore"


@pytest.fixture(autouse=True)
def _isola(monkeypatch, tmp_path):
    monkeypatch.setenv("SUCCESSIONI_CONFIG", str(tmp_path / "cfg" / "configurazione.json"))
    monkeypatch.setenv("SUCCESSIONI_BACKUP", str(tmp_path / "backup"))


def con_fonte(tmp_path):
    s, pid = pratica(tmp_path, caso_completo)
    aid = documento(s, pid, tmp_path)
    s.testo_pagina(aid, 1)
    s.proponi_fonti(pid, [{"percorso": P_VALORE, "allegato_id": aid, "pagina": 2, "estratto": SALDO}], autore="dott. Prova")
    return s, pid, aid


def conta(s, tabella):
    with s.arch.lettura() as c:
        return c.execute(f"SELECT COUNT(*) FROM {tabella}").fetchone()[0]


def test_eliminare_la_pratica_elimina_fonti_testo_e_documenti_di_lavoro(tmp_path):
    s, pid, aid = con_fonte(tmp_path)
    altra, _ = s.crea_pratica("Altra pratica")["pratica_id"], None
    assert conta(s, "fonti") == 1 and conta(s, "documenti_pagine") == 2
    with s.arch.lettura() as c:
        f = s.arch.base / c.execute("SELECT percorso FROM allegati WHERE id=?", (aid,)).fetchone()["percorso"]
    r = s.elimina_pratica(pid, s.leggi(pid)["titolo"])
    assert r["eliminata"]
    assert conta(s, "fonti") == 0 and conta(s, "documenti_pagine") == 0 and conta(s, "allegati") == 0
    assert not f.exists()
    with pytest.raises(NonTrovato):
        s.fonti_pratica(pid)
    assert s.leggi(altra)["revisione"] == 1


def test_copia_di_sicurezza_e_ripristino_conservano_fonti_e_documenti(tmp_path):
    s, pid, aid = con_fonte(tmp_path)
    copia = BK.crea(s.arch, "prova")
    verifica_copia(BK.cartella_backup(s.arch) / copia["nome"], SCHEMA_VERSIONE)
    nuovo = Archivio(tmp_path / "ripristinato")
    nuovo.ripristina(copia["percorso"])
    r = Servizio(nuovo)
    f = r.fonti_pratica(pid)
    assert f["campi"][P_VALORE]["stato"] == "confermata"
    assert f["fonti"][0]["documento"] == "lettera_banca.pdf" and f["fonti"][0]["confermata_da"] == "dott. Prova"
    assert r.testo_pagina(aid, 2)["testo"] == SALDO
    assert [d["id"] for d in r.documenti_lavoro(pid)] == [aid]
    assert r.leggi(pid) == s.leggi(pid)
    assert s.backup_archivio("prova2")["verificato"] is True


def test_copia_anonima_e_duplicato_non_portano_fonti_ne_documenti(tmp_path):
    s, pid, _ = con_fonte(tmp_path)
    for nuova in (copia_anonima(s, pid)["pratica_id"], s.duplica_pratica(pid)["pratica_id"]):
        assert s.fonti_pratica(nuova)["fonti"] == [] and s.documenti_lavoro(nuova) == []
        assert s.fonti_pratica(nuova)["riepilogo"]["confermata"] == 0
    assert "fonti" in " ".join(s.duplica_pratica(pid)["non_copiati"])
    assert conta(s, "fonti") == 1


@gs_ok
def test_le_fonti_seguono_il_pdfa_che_sostituisce_l_originale(tmp_path):
    s, pid, aid = con_fonte(tmp_path)
    s.imposta_uso_allegato(aid, "eg")
    s.aggiorna(pid, 1, [{"op": "upsert", "coll": "documenti_ref", "id": "dr_prova0001", "campi": {"allegato_id": aid, "tipo_eg": "AltriDocumenti"}}])
    r = s.prepara_pdfa(aid)
    nuovo = r["derivato"]["allegato_id"]
    ids = [a["id"] for a in s.elenca_allegati(pid)]
    f = s.fonti_pratica(pid)["fonti"][0]
    if aid not in ids:                    # originale sostituito: la fonte ora cita il PDF/A, stessa pagina
        assert f["allegato_id"] == nuovo and f["pagina"] == 2 and f["stato"] == "confermata"
    else:                                 # conversione con avvisi di rischio: l'originale resta e la fonte pure
        assert f["allegato_id"] == aid
    assert conta(s, "fonti") == 1
