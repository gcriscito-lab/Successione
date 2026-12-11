"""Versioni registrate con ogni esportazione, per ricostruire con quali regole e specifiche e' stato prodotto un file."""
from __future__ import annotations

from . import __version__

# Aggiornare a ogni modifica delle regole fiscali o del tracciato; la data e' quella dell'ultima modifica verificata.
# 2026-12-11 (versione 0.5.0): pertinenze della prima casa a 110 (9/11, docs/regole/valore_catastale.md) e tre casi del file
# telematico (11/12: natura dei terreni, valore quota delle passivita', prima casa nel quadro EM; docs/regole/natura_terreni.md,
# dubbio_arrotondamento.md par. 8, prima_casa.md), provati con il controllo ufficiale SUC13 eseguito in locale su dati sintetici.
VERSIONE_REGOLE = "2026-12-11"


def versioni() -> dict:
    from .telematico import fonti as FO
    return {"applicazione": __version__, "regole": VERSIONE_REGOLE, "specifiche_suc": FO.VERSIONE_SPECIFICHE,
            "modulo_esportazione": FO.VERSIONE_MODULO}
