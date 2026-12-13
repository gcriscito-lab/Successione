"""Genera, con il codice VERO della versione 0.5.0, la copia di sicurezza usata da ``tests/test_ripristino_copia_050.py``.

Va eseguito con la 0.5.0 sul percorso di importazione, NON con la versione corrente. Dalla radice del repository:

    git archive v0.5.0 src tests/test_pdfa.py | tar -x -C <cartella>/v050
    set PYTHONPATH=<cartella>/v050/src;<cartella>/v050/tests
    set SUCCESSIONI_DATA=<cartella>/dati  &  set SUCCESSIONI_CONFIG=<cartella>/configurazione.json
    python tests/fixture_copia_050/genera_con_050.py <cartella>/lavoro <cartella>/uscita

Dati SINTETICI (nomi e codici di fantasia). Serve Ghostscript per il derivato PDF/A. In ``<cartella>/uscita`` resta una
cartella ``AAAAMMGG-HHMMSS-manuale`` fatta da ``backup_archivio.crea`` della 0.5.0: si copia in
``tests/fixture_copia_050/copia`` (il nome con la data non serve alla prova)."""
import json
import os
import sys
from pathlib import Path

import successioni
from successioni import backup_archivio as BK
from successioni.archivio import SCHEMA_VERSIONE, Archivio
from successioni.servizio import Servizio
from test_pdfa import crea_pdf

assert successioni.__version__ == "0.5.0" and SCHEMA_VERSIONE == 1, "eseguire con il codice della 0.5.0"
lavoro, uscita = Path(sys.argv[1]), Path(sys.argv[2])
os.environ["SUCCESSIONI_BACKUP"] = str(uscita)
sv = Servizio(Archivio(lavoro / "dati"))

# pratica 1: defunto ed erede, un documento del quadro EG con il suo derivato PDF/A citato dal rigo EG, file generato
p1 = sv.crea_pratica("Successione Copia050 Uno", iniziali=[
    {"op": "upsert", "coll": "persone", "id": "p_c050def01", "campi": {
        "ruolo": "defunto", "cognome": "COPIACINQUE", "nome": "ALDO", "data_decesso": "2026-03-14"}},
    {"op": "upsert", "coll": "persone", "id": "p_c050ere01", "campi": {
        "ruolo": "erede", "cognome": "COPIACINQUE", "nome": "BRUNA"}}])["pratica_id"]
crea_pdf(sv.cartella_ingresso / "albero.pdf", 1)
orig = sv.acquisisci_da_ingresso(p1, "albero.pdf", tipo_eg="AlberoGenealogico")["allegato_id"]
der = sv.prepara_pdfa(orig)["derivato"]["allegato_id"]
sv.aggiorna(p1, sv.leggi(p1)["revisione"], [{"op": "upsert", "coll": "documenti_ref", "id": "dr_c050alb1",
                                             "campi": {"allegato_id": der, "tipo_eg": "AlberoGenealogico"}}])
esp = sv.esporta(p1, cf_fornitore="RSSNNA70A41H501J", tipo_fornitore="1", scopo="bozza_tecnica")   # CF sintetico (telematico_casi)

# pratica 2: solo il defunto
p2 = sv.crea_pratica("Successione Copia050 Due", iniziali=[
    {"op": "upsert", "coll": "persone", "id": "p_c050def02", "campi": {
        "ruolo": "defunto", "cognome": "COPIACINQUEDUE", "nome": "CARLO", "data_decesso": "2026-01-20"}}])["pratica_id"]

copia = BK.crea(sv.arch, "manuale")
print(json.dumps({"versione": successioni.__version__, "pratiche": [p1, p2], "originale": orig, "derivato": der,
                  "esportazione": {k: esp.get(k) for k in ("generato", "completo", "job_id")}, "copia": copia},
                 ensure_ascii=False, indent=1))
