"""Eliminazione definitiva di una pratica (revisione «mercato», punto privacy, 11/12/2026).

Toglie dall'archivio tutto cio' che appartiene alla pratica: dati e cronologia delle revisioni, chiavi delle richieste, documenti
allegati, lavorazioni (export, controlli, copie d'invio, ricevute, visure) con i loro file, file generati in ``elaborati/<id>`` e
cartelle di lavoro dei controlli. I file del deposito condiviso (cartella ``allegati``, per impronta) si cancellano solo se nessun
altro allegato o lavorazione li usa (stessa regola di ``AllegatiMixin._impronta_in_uso``).

Protezioni:
- conferma con il titolo esatto della pratica;
- rifiutata se c'e' un tentativo d'invio non concluso (in trasmissione, esito incerto, in attesa dell'invio manuale): l'esito va
  prima registrato, altrimenti si perderebbe la traccia di una dichiarazione forse gia' trasmessa;
- prima si fa una copia di sicurezza dell'archivio (``backup_archivio.crea``): un errore si recupera da li'. La pratica resta
  quindi nelle copie di sicurezza esistenti finche' non vengono eliminate: lo dice il risultato.
- il controllo sull'invio non concluso si ripete DENTRO la transazione che cancella: la copia dura secondi e nel frattempo un
  altro processo (Claude, ``invio_prepara``) puo' aprire un tentativo d'invio per la stessa pratica;
- i file del deposito si cancellano solo DOPO il COMMIT, in una seconda transazione che blocca le altre scritture mentre verifica
  che nessuno li usi: se il COMMIT fallisce la pratica resta intera, documenti compresi (al peggio resta un file orfano, innocuo).
(Revisione indipendente dell'11/12/2026.)
Solo interfaccia: non e' esposta al server MCP.
"""
from __future__ import annotations

import json
import shutil

from .errori import DatiNonValidi

#: stati del tentativo d'invio che bloccano l'eliminazione (collegamenti/invio.py)
STATI_INVIO_APERTI = ("creato", "in_trasmissione", "esito_incerto", "attesa_invio_manuale")


def _impronte(testo: str | None) -> set[str]:
    """Impronte (sha256) dei descrittori di artefatto contenuti nel JSON di una lavorazione."""
    out: set[str] = set()

    def visita(o):
        if isinstance(o, dict):
            h = o.get("sha256")
            if isinstance(h, str) and len(h) == 64:
                out.add(h)
            for v in o.values():
                visita(v)
        elif isinstance(o, list):
            for v in o:
                visita(v)
    try:
        visita(json.loads(testo) if testo else None)
    except ValueError:
        pass
    return out


class EliminazioneMixin:
    @staticmethod
    def _blocca_se_invio_aperto(c, pratica_id: str) -> None:
        from .collegamenti import invio as INV
        aperti = [dict(r) for r in c.execute(
            "SELECT id, stato FROM job WHERE pratica_id=? AND tipo=?", (pratica_id, INV.TIPO_TENTATIVO))
            if r["stato"] in STATI_INVIO_APERTI]
        if aperti:
            raise DatiNonValidi("c'e' un invio non concluso per questa pratica: registra prima l'esito (protocollo, file .esi o "
                                "invio non avvenuto) in «File e invio», poi elimina", tentativi=[a["id"] for a in aperti])

    def anteprima_eliminazione(self, pratica_id: str) -> dict:
        """Cosa si perderebbe eliminando la pratica, da mostrare PRIMA della conferma (revisione 11/12/2026). Se la pratica
        risulta trasmessa (tentativo «trasmesso», copia «trasmessa» o ricevuta SUC13 acquisita) l'eliminazione cancella anche
        protocollo, ricevute e copia d'invio conservata: ``avviso`` lo dice. ``invio_non_concluso``: l'eliminazione sarebbe
        rifiutata finche' non si registra l'esito."""
        from .collegamenti import invio as INV
        p = self.leggi(pratica_id)
        with self.arch.lettura() as c:
            job = [dict(r) for r in c.execute("SELECT id, tipo, stato FROM job WHERE pratica_id=?", (pratica_id,))]
            n_allegati = c.execute("SELECT COUNT(*) FROM allegati WHERE pratica_id=?", (pratica_id,)).fetchone()[0]
        prove = {"tentativi_trasmessi": sum(1 for j in job if j["tipo"] == INV.TIPO_TENTATIVO and j["stato"] == INV.TRASMESSO),
                 "copie_trasmesse": sum(1 for j in job if j["tipo"] == INV.TIPO_COPIA and j["stato"] == INV.TRASMESSA),
                 "ricevute": sum(1 for j in job if j["tipo"] == INV.TIPO_RICEVUTA)}
        aperti = [j["id"] for j in job if j["tipo"] == INV.TIPO_TENTATIVO and j["stato"] in STATI_INVIO_APERTI]
        avviso = None
        if any(prove.values()):
            avviso = ("La pratica risulta trasmessa: eliminandola si cancellano anche il protocollo, le ricevute e la copia "
                      "d'invio conservata. Restano solo nelle copie di sicurezza, finche' non le elimini.")
        return {"pratica_id": pratica_id, "titolo": p["titolo"], "allegati": n_allegati, "lavorazioni": len(job),
                "prove_di_invio": prove, "invio_non_concluso": aperti, "avviso": avviso}

    def elimina_pratica(self, pratica_id: str, conferma: str, *, canale: str = "gui", backup: bool = True) -> dict:
        p = self.leggi(pratica_id)
        if not isinstance(conferma, str) or conferma.strip() != str(p["titolo"]).strip():
            raise DatiNonValidi("per eliminare la pratica scrivi esattamente il suo titolo", titolo_atteso=p["titolo"])
        with self.arch.lettura() as c:
            self._blocca_se_invio_aperto(c, pratica_id)      # subito, prima di una copia che puo' durare
        copia = None
        if backup:
            from . import backup_archivio as BK
            copia = BK.crea(self.arch, "prima-di-eliminare")
        file_cancellati = 0
        with self.arch.transazione() as c:
            self._blocca_se_invio_aperto(c, pratica_id)      # di nuovo, sotto il blocco di scrittura: vale questo
            allegati = [dict(r) for r in c.execute("SELECT * FROM allegati WHERE pratica_id=?", (pratica_id,))]
            job = [dict(r) for r in c.execute("SELECT id, input, risultato, errore FROM job WHERE pratica_id=?", (pratica_id,))]
            impronte = {a["sha256"]: a["percorso"] for a in allegati}
            for j in job:
                for h in _impronte(j["input"]) | _impronte(j["risultato"]) | _impronte(j["errore"]):
                    impronte.setdefault(h, None)
            c.execute("DELETE FROM job WHERE pratica_id=?", (pratica_id,))
            c.execute("DELETE FROM riscontri WHERE pratica_id=?", (pratica_id,))  # riscontri documentali (quadratura)
            c.execute("DELETE FROM fonti WHERE pratica_id=?", (pratica_id,))      # registro delle fonti e testo delle pagine
            c.execute("DELETE FROM documenti_pagine WHERE allegato_id IN (SELECT id FROM allegati WHERE pratica_id=?)",
                      (pratica_id,))
            c.execute("DELETE FROM allegati WHERE pratica_id=?", (pratica_id,))
            c.execute("DELETE FROM richieste WHERE pratica_id=?", (pratica_id,))
            c.execute("DELETE FROM revisioni WHERE pratica_id=?", (pratica_id,))
            c.execute("DELETE FROM pratiche WHERE id=?", (pratica_id,))
        # righe cancellate e registrate (COMMIT riuscito): ora i file non piu' usati. La transazione tiene fermi gli altri
        # scrittori mentre si verifica che nessun allegato o lavorazione li usi.
        with self.arch.transazione() as c:
            for h, percorso in impronte.items():
                if self._impronta_in_uso(c, h):
                    continue                       # serve ancora a un'altra pratica (stesso documento in due pratiche)
                f = self.arch.base / percorso if percorso else self.arch.percorso_allegato(h)
                if f.is_file() and f.name == h:
                    f.unlink()
                    file_cancellati += 1
        cartelle = [self.arch.base / "elaborati" / pratica_id]
        lavoro = self.arch.base / "lavoro" / "controlli"
        if lavoro.is_dir():
            cartelle += [d for d in lavoro.iterdir() if d.is_dir() and any(d.name.startswith(j["id"] + "-") for j in job)]
        rimaste = []
        for d in cartelle:
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
                if d.exists():
                    rimaste.append(str(d))
        return {"pratica_id": pratica_id, "eliminata": True, "titolo": p["titolo"], "allegati": len(allegati),
                "lavorazioni": len(job), "file_cancellati": file_cancellati, "cartelle_non_rimosse": rimaste,
                "backup": (copia or {}).get("percorso") if isinstance(copia, dict) else None,
                "nota": "La pratica resta nelle copie di sicurezza (compresa quella appena fatta) finche' non le elimini."}
