"""Registra nel deposito sintetico del server tests/e2e/server.py un riscontro proposto dal canale MCP (come farebbe Claude),
per provare nell'interfaccia la conferma e il rifiuto. Uso: python proponi_riscontro.py <pratica_id> <allegato_id>"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from successioni.archivio import Archivio
from successioni.servizio import Servizio

pid, aid = sys.argv[1:3]
r = Servizio(Archivio(ROOT / "build/gui_fix_data")).proponi_riscontri(pid, [{
    "tipo": "decesso", "allegato_id": aid, "pagina": 1, "estratto": "Banca sintetica",
    "contenuto": {"data_decesso": "1999-01-01"}, "righe": []}], autore="assistente", canale="mcp")
print(r["riscontri"][0]["riscontro_id"])
