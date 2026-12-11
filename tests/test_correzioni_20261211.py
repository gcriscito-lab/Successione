"""Correzioni dalla revisione «pronto per il mercato» del 10/12/2026 (prova d'uso di un nuovo studio). Dati SINTETICI.

1. Senza Ghostscript l'albero genealogico si genera lo stesso (PDF non convertito, con il motivo) invece di «Internal Server
   Error»; il programma mancante e' un errore di servizio con messaggio per l'utente, anche via web.
2. La consistenza si scrive con la virgola come gli importi («5,5» -> «5.5» nella pratica).
3. Le istruzioni dell'invio reale hanno i passi numerati senza salti e dicono quale file usare in Desktop Telematico.
4. I rimedi per gli allegati rimandano al quadro EG, dove si caricano davvero.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from successioni import pdfa, rimedi, strumenti
from successioni.errori import ErroreServizio
from successioni.web import crea_app
from test_albero_genealogico import OGGI, _eg6, _pratica

STATIC = Path(__file__).resolve().parents[1] / "src" / "successioni" / "static"


def _senza_ghostscript(monkeypatch):
    monkeypatch.setattr(pdfa, "trova_gs", lambda: None)


# ------------------------------------------------------------------------------------------- 1. Ghostscript mancante
def test_programma_mancante_e_errore_di_servizio():
    e = pdfa.StrumentoMancante(pdfa.MANCA_GS)
    assert isinstance(e, ErroreServizio) and isinstance(e, RuntimeError)
    assert e.asdict()["codice"] == "STRUMENTO_MANCANTE" and "Impostazioni" in e.messaggio and "SUCCESSIONI_GS" not in e.messaggio


def test_conversione_senza_ghostscript_dice_cosa_manca(tmp_path, monkeypatch):
    _senza_ghostscript(monkeypatch)
    with pytest.raises(pdfa.StrumentoMancante, match="Manca Ghostscript"):
        pdfa.converti_in_pdfa(tmp_path / "a.pdf", tmp_path / "b.pdf")


def test_albero_senza_ghostscript_si_genera_e_spiega(tmp_path, monkeypatch):
    _senza_ghostscript(monkeypatch)
    sv, pid = _pratica(tmp_path)
    r = sv.genera_albero_genealogico(pid, oggi=OGGI)
    assert r["esito"] == "generato" and r["pdfa"] is False
    assert "Manca Ghostscript" in r["pdfa_motivo"]
    assert any("Manca Ghostscript" in a and "convertilo prima dell'invio" in a for a in r["avvisi"])
    assert [x["allegato_id"] for x in _eg6(sv, pid)] == [r["allegato_id"]]          # il rigo EG6 e' collegato comunque
    dati, _ = sv.file_allegato(r["allegato_id"])
    assert dati[:5] == b"%PDF-"


def test_web_albero_senza_ghostscript_nessun_errore_interno(tmp_path, monkeypatch):
    _senza_ghostscript(monkeypatch)
    sv, pid = _pratica(tmp_path)
    c = TestClient(crea_app(sv, token="tk", ammetti_host_di_prova=True), raise_server_exceptions=False)
    r = c.post(f"/api/pratiche/{pid}/albero-genealogico", headers={"x-successioni-token": "tk"}, json={})
    assert r.status_code == 200 and r.json()["esito"] == "generato" and "Manca Ghostscript" in r.json()["pdfa_motivo"]


def test_prepara_pdfa_senza_ghostscript_lascia_l_originale(tmp_path, monkeypatch):
    from test_pdfa import crea_pdf
    sv, pid = _pratica(tmp_path)
    crea_pdf(sv.cartella_ingresso / "documento.pdf", 1)
    a = sv.acquisisci_da_ingresso(pid, "documento.pdf", tipo_eg="AlberoGenealogico")
    _senza_ghostscript(monkeypatch)
    r = sv.prepara_pdfa(a["allegato_id"])
    assert r["esito"] == "strumento_mancante" and r["derivato"] is None and "Manca Ghostscript" in r["dettaglio"]
    assert a["allegato_id"] in {x["id"] for x in sv.elenca_allegati(pid)}


def test_interfaccia_mostra_il_motivo_dell_albero_non_convertito():
    js = (STATIC / "frontespizio.js").read_text(encoding="utf-8")
    assert "r.pdfa_motivo" in js


# ------------------------------------------------------------------------------------------- 2. consistenza con la virgola
def _funzioni_js(testo: str, nomi: list[str]) -> str:
    """Definizioni di primo livello: una costante fino al «;» di fine riga, una funzione su una riga sola oppure fino alla «}»
    in colonna 0."""
    out = []
    for n in nomi:
        i = re.search(r"^(?:const|function) " + re.escape(n) + r"\b", testo, re.M).start()
        prima = testo[i:testo.index("\n", i)]
        if prima.startswith("const") or prima.rstrip().endswith("}"):
            out.append(prima)
        else:
            out.append(testo[i:testo.index("\n}\n", i) + 3])
    return "\n".join(out)


@pytest.mark.skipif(not shutil.which("node"), reason="Node non disponibile")
def test_consistenza_con_la_virgola():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    codice = _funzioni_js(app, ["dataIt", "dataIso", "STATI_DATO", "importoIt", "DECIMALI_TESTO", "tipoCampo", "mostra", "leggi"])
    prova = codice + """
const k = tipoCampo("beni", "consistenza", "str");
console.log(JSON.stringify([k, leggi(k, "5,5"), leggi(k, "5.5"), leggi(k, "120"), mostra(k, "5.5"), mostra(k, "7"),
  tipoCampo("beni", "descrizione", "str"), leggi("str", "5,5"), tipoCampo("beni", "consistenza", "importo")]));
"""
    r = subprocess.run(["node", "-e", prova], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout) == ["decimale", "5.5", "5.5", "120", "5,5", "7", "str", "5,5", "importo"]


def test_campi_e_tabelle_usano_il_tipo_dell_interfaccia():
    q = (STATIC / "quadri.js").read_text(encoding="utf-8")
    assert "kind = tipoCampo(coll, campo, kind);" in q                       # scheda della riga
    assert "const kind = tipoCampo(q.coll, c, campi[c]);" in q              # celle della tabella
    assert "leggi(tipoCampo(q.coll, cols[j]," in q                          # righe incollate


# ------------------------------------------------------------------------------------------- 3. istruzioni dell'invio
def _numeri(testo: str) -> list[int]:
    return [int(m) for m in re.findall(r"^(\d+)\. ", testo, re.M)]


def test_istruzioni_invio_numerate_senza_salti(tmp_path, monkeypatch):
    monkeypatch.delenv("SUCCESSIONI_ENTRATEL_MULTIFILE", raising=False)
    monkeypatch.setattr(strumenti, "multifile", lambda: {"cartella": None, "origine": None})
    t = strumenti.istruzioni_invio("copia.xml", "abc123")
    assert _numeri(t) == [1, 2, 3]
    assert "«copia.xml»" in t and "Scarica la copia congelata" in t and "abc123" in t
    mf = tmp_path / "mf"
    (mf / "prog").mkdir(parents=True)
    monkeypatch.setattr(strumenti, "multifile", lambda: {"cartella": str(mf), "origine": "impostazione"})
    t = strumenti.istruzioni_invio("copia.xml")
    assert _numeri(t) == [1, 2, 3, 4] and "runAutentica.bat" in t


def test_pulsante_invio_reale_dice_cosa_fa_e_chiede_conferma():
    js = (STATIC / "ispettore.js").read_text(encoding="utf-8")
    assert "Istruzioni per l'invio reale" not in js
    i = js.index("Avvia l'invio reale con Desktop Telematico")
    blocco = js[js.rindex("avvia_invio_reale", 0, i):i]
    assert "await conferma(" in blocco and 'modalita: "manuale"' in blocco


# ------------------------------------------------------------------------------------------- 4. allegati nel quadro EG
def test_rimedi_allegati_portano_al_quadro_eg():
    for codice in ("ALLEGATO_OBBLIGATORIO_MANCANTE", "ALLEGATO_NON_CONFORME"):
        t = rimedi.rimedio(codice, "EG")
        assert "quadro EG" in t and "File e invio" not in t, codice
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "Allegati nel quadro EG" in html
