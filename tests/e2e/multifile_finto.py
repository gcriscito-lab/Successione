"""DOPPIO DI TEST di Entratel-Multifile (runAutentica / runInvio), per le prove dell'interfaccia. NON trasmette nulla.

Uso: multifile_finto.py autentica|invio <cartella Entratel_MF_cartelle>
Imita i file descritti dal manuale v1.1.1: .ccf con lo stesso nome del .dcm (p. 16), file inviati spostati in
file_inviati (p. 42), una riga JSON per file nel file di esito esito_GGMMAAAA_hhmmss.esi (pp. 58-60).
"""
import json
import sys
import time
from datetime import datetime
from pathlib import Path

op, lav = sys.argv[1], Path(sys.argv[2])
ora = datetime.now().strftime("%d%m%Y%H%M%S")
righe = []
if op == "autentica":
    for p in sorted((lav / "file_da_autenticare").iterdir()):
        (lav / "file_da_inviare" / (p.stem + ".ccf")).write_bytes(b"CCF SINTETICO " + p.read_bytes())
        righe.append({"tipoOperazione": "AUTENTICA", "resultCode": "00", "startDate": ora, "endDate": ora,
                      "fileName": p.name, "versioneApplicazione": "doppio di test"})
else:
    for p in sorted((lav / "file_da_inviare").glob("*.ccf")):
        p.replace(lav / "file_inviati" / p.name)
        righe.append({"tipoOperazione": "INVIO", "resultCode": "00", "startDate": ora, "endDate": ora, "fileName": p.name,
                      "versioneApplicazione": "doppio di test", "protocollo": "26121200000000999"})
nome = f"esito_{datetime.now().strftime('%d%m%Y_%H%M%S')}_{time.perf_counter_ns()}.esi"
(lav / "file_esiti" / nome).write_text("\n".join(json.dumps(r) for r in righe), encoding="utf-8")
