"""Archivio e Entratel-Multifile FINTI per gui_invio_multifile.js (11/12/2026). Nessun invio reale.

Uso: python tests/e2e/prepara_multifile.py <cartella vuota>   (PYTHONPATH=src)
Crea in <cartella>:
- dati/: una pratica sintetica con una copia congelata e confermata, legata a un controllo ufficiale FINTO (riga scritta nel
  registro, non prodotta dal componente ufficiale) che porta un file controllato .dcm sintetico;
- Entratel-Multifile/: cartelle del manuale v1.1.1 (pp. 9-12) e prog/runAutentica.bat, prog/runInvio.bat che chiamano
  multifile_finto.py: producono .ccf, spostano i file «inviati» e scrivono i file di esito .esi. Non trasmettono nulla.
Stampa {"pid", "cid", "mf", "lav"} in JSON.
"""
import json
import os
import sys
from pathlib import Path

from successioni.archivio import Archivio
from successioni.collegamenti import invio as I
from successioni.collegamenti.base import DepositoArtefatti, RegistroJob, sha256_file
from successioni.collegamenti.multifile import CARTELLE
from successioni.servizio import Servizio

FIX = Path(I.__file__).parent / "fixture" / "controllo_reale_20261101"


def main(cartella: Path) -> dict:
    arch = Archivio(cartella / "dati")
    sv = Servizio(arch)
    pid = sv.crea_pratica("Prova invio con Multifile (sintetica)", iniziali=[
        {"op": "upsert", "coll": "persone", "id": "p_def00001", "campi": {"cognome": "ROSSI", "nome": "MARIO",
                                                                          "ruolo": "defunto"}}])["pratica_id"]
    xml = cartella / "SUC13_sintetico.xml"
    xml.write_bytes((FIX / "frontespizio.xml").read_bytes())
    d = sv.leggi(pid)
    dcm = DepositoArtefatti(arch).salva_bytes(b"DCM SINTETICO per la prova dell'interfaccia", "ctl.dcm", "file_controllato_dcm")
    ctl, _ = RegistroJob(arch).crea("controllo_ufficiale", pid, {
        "xml_sha256": sha256_file(xml), "impronta_dichiarativa": d["impronta_dichiarativa"], "doppio_di_test": True},
        stato="completato", risultato={"esito": "passato", "stato_controllo": "positivo", "artefatti": [dcm]})
    ad = I.InvioAdattatore(arch)
    c = ad.prepara(pid, elaborati=[{"percorso": xml, "ruolo": "telematico"}], importi={"totale": "0.00"},
                   profilo={"cf": "AAAAAA00A00A000A"}, controllo_job_id=ctl["job_id"])
    ad.conferma(c.job_id, impronta_mostrata=c.dettaglio["impronta_conferma"], utente="professionista")

    mf = cartella / "Entratel-Multifile"
    lav = mf / "Entratel_MF_cartelle"
    for v in CARTELLE.values():
        (lav / v).mkdir(parents=True, exist_ok=True)
    (mf / "prog").mkdir(parents=True, exist_ok=True)
    finto = Path(__file__).with_name("multifile_finto.py")
    for nome, op in (("runAutentica", "autentica"), ("runInvio", "invio")):
        if os.name == "nt":
            (mf / "prog" / f"{nome}.bat").write_text(f'@echo off\r\n"{sys.executable}" "{finto}" {op} "{lav}"\r\n')
        else:
            (mf / "prog" / f"{nome}.sh").write_text(f'"{sys.executable}" "{finto}" {op} "{lav}"\n')
    return {"pid": pid, "cid": c.job_id, "mf": str(mf), "lav": str(lav)}


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]))))
