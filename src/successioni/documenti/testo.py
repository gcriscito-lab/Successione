"""Testo per pagina dei documenti della pratica (fonte del dato).

- PDF con testo: ``dimensioni.testo_pagine`` (pdftotext se presente, altrimenti pypdf): tutto in locale.
- Scansioni (PDF senza testo), TIFF, JPG e PNG: OCR FACOLTATIVO con Tesseract, programma esterno indicato in
  ``SUCCESSIONI_TESSERACT`` o trovato nel PATH. Se manca, il documento resta consultabile e le pagine hanno metodo
  ``nessuno``: lo dice chi chiama. Nessuna rete, nessuna dipendenza Python in piu'.

Il programma conserva e mostra il testo: non ne estrae dati.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ENV_TESSERACT = "SUCCESSIONI_TESSERACT"
LINGUA = "ita"
DPI_OCR = 200
#: sotto questa soglia di caratteri non bianchi una pagina di PDF si considera senza testo (scansione)
MINIMO_TESTO = 8
MASSIMO_PAGINE = 400


class OcrNonDisponibile(Exception):
    """Tesseract (o la lingua italiana, o Ghostscript per i PDF) non c'e': il messaggio dice che cosa manca."""


def tipo_file(percorso: Path | str) -> str:
    """``pdf`` | ``immagine`` | ``altro``, dai primi byte (mai dall'estensione)."""
    with open(percorso, "rb") as f:
        testa = f.read(12)
    if testa[:5] == b"%PDF-":
        return "pdf"
    if testa[:4] in (b"II*\x00", b"MM\x00*") or testa[:3] == b"\xff\xd8\xff" or testa[:8] == b"\x89PNG\r\n\x1a\n":
        return "immagine"
    return "altro"


def _fotogrammi(percorso: Path | str) -> int:
    from PIL import Image
    with Image.open(percorso) as im:
        return int(getattr(im, "n_frames", 1))


def estrai(percorso: Path | str) -> list[dict]:
    """Una voce per pagina: ``{pagina, testo, metodo}`` con metodo ``testo`` (letto dal PDF) o ``nessuno`` (pagina senza
    testo: scansione o immagine). Un file che non e' PDF ne' immagine, o non leggibile, da' un elenco vuoto."""
    tipo = tipo_file(percorso)
    try:
        if tipo == "pdf":
            from .dimensioni import testo_pagine
            pagine = testo_pagine(percorso)[:MASSIMO_PAGINE]
            return [{"pagina": i, "testo": t.strip() if len("".join(t.split())) >= MINIMO_TESTO else "",
                     "metodo": "testo" if len("".join(t.split())) >= MINIMO_TESTO else "nessuno"}
                    for i, t in enumerate(pagine, 1)]
        if tipo == "immagine":
            return [{"pagina": i, "testo": "", "metodo": "nessuno"} for i in range(1, min(_fotogrammi(percorso), MASSIMO_PAGINE) + 1)]
    except Exception:
        return []
    return []


def trova_tesseract() -> str | None:
    v = os.environ.get(ENV_TESSERACT)
    if v and (Path(v).is_file() or shutil.which(v)):
        return v
    return shutil.which("tesseract")


def lingue(exe: str | None = None) -> list[str]:
    exe = exe or trova_tesseract()
    if not exe:
        return []
    try:
        pr = subprocess.run([exe, "--list-langs"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    righe = (pr.stdout + b"\n" + pr.stderr).decode("utf-8", "replace").splitlines()
    return sorted({r.strip() for r in righe if r.strip() and " " not in r.strip() and ":" not in r})


def stato_ocr() -> dict:
    """Per Impostazioni e Diagnosi: ``{disponibile, eseguibile, lingua_italiana, dettaglio}``."""
    exe = trova_tesseract()
    if not exe:
        return {"disponibile": False, "eseguibile": None, "lingua_italiana": False,
                "dettaglio": "Tesseract non trovato: scansioni e foto restano consultabili, senza testo ricercabile"}
    ita = LINGUA in lingue(exe)
    return {"disponibile": ita, "eseguibile": exe, "lingua_italiana": ita,
            "dettaglio": f"in uso: {exe}" if ita else f"in uso: {exe}, ma manca la lingua italiana («{LINGUA}»): installala con Tesseract"}


def _immagini_pagine(percorso: Path, cartella: Path, pagine: list[int]) -> dict[int, Path]:
    """Immagine PNG di ciascuna pagina richiesta (PDF: Ghostscript; immagine: fotogramma con Pillow)."""
    out: dict[int, Path] = {}
    if tipo_file(percorso) == "pdf":
        from ..pdfa import trova_gs
        gs = trova_gs()
        if not gs:
            raise OcrNonDisponibile("per leggere con l'OCR le pagine di un PDF serve Ghostscript (Impostazioni → Strumenti e percorsi)")
        for n in pagine:
            dst = cartella / f"p{n:04d}.png"
            pr = subprocess.run([gs, "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE", "-sDEVICE=png16m", f"-r{DPI_OCR}",
                                 f"-dFirstPage={n}", f"-dLastPage={n}", f"-sOutputFile={dst}", str(percorso)],
                                capture_output=True, timeout=300)
            if pr.returncode == 0 and dst.is_file():
                out[n] = dst
        return out
    from PIL import Image
    with Image.open(percorso) as im:
        for n in pagine:
            im.seek(n - 1)
            dst = cartella / f"p{n:04d}.png"
            im.convert("RGB").save(dst, "PNG")
            out[n] = dst
    return out


def ocr(percorso: Path | str, pagine: list[int]) -> dict[int, str]:
    """Testo delle pagine indicate letto con Tesseract (lingua italiana). ``OcrNonDisponibile`` se manca lo strumento."""
    st = stato_ocr()
    if not st["disponibile"]:
        raise OcrNonDisponibile(st["dettaglio"])
    out: dict[int, str] = {}
    with tempfile.TemporaryDirectory() as t:
        for n, img in _immagini_pagine(Path(percorso), Path(t), pagine).items():
            try:
                pr = subprocess.run([st["eseguibile"], str(img), "stdout", "-l", LINGUA], capture_output=True, timeout=300)
            except (OSError, subprocess.SubprocessError):
                continue
            if pr.returncode == 0:
                out[n] = pr.stdout.decode("utf-8", "replace").strip()
    return out


def png_pagina(percorso: Path | str, pagina: int) -> bytes:
    """Immagine PNG di una pagina di un documento che non e' un PDF (TIFF, JPG, PNG), per mostrarla nell'interfaccia."""
    import io
    from PIL import Image
    with Image.open(percorso) as im:
        im.seek(pagina - 1)
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "PNG")
        return buf.getvalue()
