"""Aiuti comuni ai test della fonte del dato. Solo dati sintetici."""
from pypdf import PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from successioni.archivio import Archivio
from successioni.servizio import Servizio
from test_elaborati import ops_da_caso

SALDO = "Saldo del conto corrente alla data del decesso: euro 18.450,00"


def pdf_testo(percorso, pagine):
    """PDF sintetico con una riga di testo per pagina."""
    c = canvas.Canvas(str(percorso), pagesize=A4)
    for t in pagine:
        c.setFont("Helvetica", 12)
        c.drawString(72, 760, t)
        c.showPage()
    c.save()
    return percorso


def pdf_senza_testo(percorso, pagine=1):
    w = PdfWriter()
    for _ in range(pagine):
        w.add_blank_page(width=595, height=842)
    with open(percorso, "wb") as f:
        w.write(f)
    return percorso


def pratica(tmp_path, caso, nome="dati"):
    s = Servizio(Archivio(tmp_path / nome))
    d = caso()
    d["documenti_ref"] = []
    pid = s.crea_pratica("Caso sintetico", iniziali=ops_da_caso(d))["pratica_id"]
    return s, pid


def documento(s, pid, tmp_path, nome="lettera_banca.pdf", pagine=("Banca di prova - filiale sintetica", SALDO)):
    return s.acquisisci_file(pid, pdf_testo(tmp_path / nome, pagine), uso="lavoro")["allegato_id"]
