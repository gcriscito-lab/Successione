"""Percorso di invio della pratica: copia congelata, conferma nell'app, trasmissione, riconciliazione.

Tre modalita':
- ``simulata``: servizio fittizio locale (``TrasportoSimulato``) per PROVARE il percorso completo (anche rete interrotta e
  riconciliazione). L'esito e' sempre ``simulazione``: non dimostra nulla sull'Agenzia. Sulla copia reale la prova e' un
  tentativo separato (``prove``): la copia resta ``confermata`` e l'invio reale resta possibile.
- ``manuale``: il programma non invia; restituisce le istruzioni per l'invio con gli strumenti ufficiali (Desktop Telematico /
  Entratel) e registra poi il protocollo con la riconciliazione. L'esito resta ``da_collaudare``.
- ``multifile`` (11/12/2026, richiesta dell'utente: «io voglio che l'utente con le sue credenziali entratel possa inviare
  dichiarazione di successione direttamente dal programma»): INVIO REALE con Entratel-Multifile installato e configurato
  sul PC (``collegamenti/multifile.py``): file controllato della copia -> runAutentica -> runInvio -> protocollo dal .esi.
  Solo dall'interfaccia (canale ``gui``). Le credenziali restano in Multifile: il programma non le legge.

La conferma della trasmissione si da' solo dall'interfaccia (canale ``gui``), mai da MCP: l'adattatore lo impone.
Credenziali e certificati non passano di qui.
"""
from __future__ import annotations

from .errori import ConflittoRevisione, DatiNonValidi

MODALITA = ("simulata", "manuale", "multifile")


class InvioMixin:
    def _adattatore_invio(self, modalita: str):
        from .collegamenti.invio import InvioAdattatore, TrasportoSimulato
        if modalita not in MODALITA:
            raise DatiNonValidi("modalita' non ammessa", ammesse=list(MODALITA))
        if modalita == "simulata":
            if getattr(self, "_trasporto_simulato", None) is None:   # lato 'server' fittizio: vive quanto il servizio
                self._trasporto_simulato = TrasportoSimulato()
            return InvioAdattatore(self.arch, self._trasporto_simulato)
        if modalita == "multifile":
            return InvioAdattatore(self.arch, self._trasporto_multifile())
        return InvioAdattatore(self.arch)

    # ------------------------------------------------------------------ Entratel-Multifile
    def _trasporto_multifile(self, copia_id: str | None = None):
        """Trasporto di Multifile per la cartella impostata o rilevata. Con ``copia_id`` porta il file controllato (.dcm)
        della copia: quello prodotto dal controllo ufficiale associato, sullo stesso XML congelato."""
        from . import strumenti
        from .collegamenti.multifile import TrasportoMultifile
        cartella = strumenti.multifile()["cartella"]
        if not cartella:
            raise DatiNonValidi("Entratel-Multifile non trovato: installalo e indica la sua cartella in Impostazioni -> "
                                "Strumenti e percorsi")
        dcm = nome = None
        if copia_id:
            dcm, nome = self._dcm_della_copia(copia_id)
        return TrasportoMultifile(cartella, dcm=dcm, nome_base=nome,
                                  esecutore=getattr(self, "_esecutore_multifile", None),
                                  assestamento=getattr(self, "_assestamento_multifile", 3.0))   # i test lo azzerano

    def _dcm_della_copia(self, copia_id: str) -> tuple[bytes, str]:
        from .collegamenti.base import DepositoArtefatti, RegistroJob
        from .collegamenti.controllo import TIPO_JOB
        from .collegamenti.invio import TIPO_COPIA
        reg = RegistroJob(self.arch)
        c = reg.leggi(copia_id, TIPO_COPIA)
        ctl_id = c["input"].get("controllo_job_id")
        tel = next((m for m in c["input"]["manifest"] if m["ruolo"] == "telematico"), None)
        if not ctl_id or tel is None:
            raise DatiNonValidi("la copia non ha un controllo ufficiale associato: serve per l'invio con Multifile")
        ctl = reg.leggi(ctl_id, TIPO_JOB)
        if ctl["input"].get("xml_sha256") != tel["sha256"]:
            raise DatiNonValidi("il controllo ufficiale associato riguarda un file diverso dalla copia congelata")
        art = next((a for a in ctl["risultato"].get("artefatti", []) if a.get("ruolo") == "file_controllato_dcm"), None)
        if art is None:
            raise DatiNonValidi("il controllo ufficiale non ha prodotto il file controllato (.dcm), che Multifile autentica: "
                                "esegui il controllo ufficiale dal programma con Java e il componente SUC13, poi prepara di "
                                "nuovo la copia")
        return DepositoArtefatti(self.arch).leggi(art), ctl_id

    def invio_multifile_stato(self) -> dict:
        """Multifile pronto per l'invio dal programma? Non lancia nulla e non apre i file di configurazione."""
        from . import strumenti
        from .collegamenti.multifile import TrasportoMultifile
        cartella = strumenti.multifile()["cartella"]
        if not cartella:
            return {"disponibile": False, "cartella": None, "cartelle": {},
                    "motivo": "Entratel-Multifile non trovato: installalo e indica la sua cartella in Impostazioni"}
        return TrasportoMultifile(cartella).stato().asdict()

    @staticmethod
    def _copia_json(r) -> dict:
        d = r.asdict()
        d["artefatti"] = [{k: a.get(k) for k in ("ruolo", "nome", "sha256", "bytes")} for a in d.get("artefatti", [])]
        d["job_id"], d["stato"] = d["dettaglio"].get("job_id"), d["dettaglio"].get("stato")
        return d

    def invio_prepara(self, pratica_id: str, *, chiave: str | None = None) -> dict:
        """Congela il file XML completo e aggiornato con il controllo ufficiale associato. Non trasmette nulla."""
        from .elaborati import TIPO_CONTROLLO
        st = self.stato_elaborati(pratica_id)
        exp = st["export"]
        if exp.get("stato") != "aggiornato" or not exp.get("generato") or not exp.get("completo") or not exp.get("percorso"):
            raise DatiNonValidi("serve un file XML completo e aggiornato: genera il file (scopo completo) prima di preparare "
                                "l'invio", stato_export=exp.get("stato"), completo=exp.get("completo"))
        c = self._job_ultimo(TIPO_CONTROLLO, pratica_id)
        controllo = None
        if c and c["input"].get("xml_sha256") == exp.get("xml_sha256"):
            controllo = c["risultato"].get("job_adattatore")
        d = self.leggi(pratica_id)
        if d["impronta_dichiarativa"] != st["impronta_dichiarativa"]:
            raise ConflittoRevisione("la pratica e' cambiata: rigenerare gli elaborati")
        forn = (d["dati"].get("opzioni", {}) or {}).get("fornitore", {}) or {}
        profilo = {k: forn[k] for k in ("cf", "tipo", "impegno_codice", "data_impegno") if forn.get(k)}
        from lxml import etree
        from .telematico.fonti import NS_SUC, NS_TM
        xml, _ = self.file_export(pratica_id, exp["job_id"])
        root = etree.fromstring(xml, etree.XMLParser(resolve_entities=False, no_network=True))
        importi = {"totale_da_versare": root.findtext(f'.//{{{NS_SUC}}}Frontespizio/{{{NS_SUC}}}ImportoDaVersare', '0').replace(',', '.')}
        profilo["cf"] = root.findtext(f'.//{{{NS_TM}}}CodiceFiscaleFornitore')
        r = self._adattatore_invio("manuale").prepara(
            pratica_id, elaborati=[{"percorso": str(self.arch.base / exp["percorso"]), "ruolo": "telematico"}],
            importi=importi, profilo=profilo, controllo_job_id=controllo, revisione=d["revisione"], chiave=chiave,
            aspettative={"addebito": bool(root.find(f'.//{{{NS_SUC}}}Versamento') is not None)})
        return self._copia_json(r)

    def invio_copia(self, copia_id: str) -> dict:
        return self._copia_json(self._adattatore_invio("manuale").verifica_validita(copia_id))

    def invio_conferma(self, copia_id: str, impronta_mostrata: str, *, utente: str = "utente", canale: str = "gui") -> dict:
        """Conferma della specifica copia: ammessa solo dal canale 'gui'."""
        return self._copia_json(self._adattatore_invio("manuale").conferma(
            copia_id, impronta_mostrata=impronta_mostrata, utente=utente, canale=canale))

    def invio_trasmetti(self, copia_id: str, chiave_richiesta: str, *, modalita: str = "simulata", canale: str = "gui") -> dict:
        """Trasmette la copia confermata: ``simulata`` (servizio fittizio), ``manuale`` (istruzioni, nessun invio) o
        ``multifile`` (invio reale con Entratel-Multifile, solo dall'interfaccia)."""
        if modalita == "multifile":
            from .collegamenti.base import ConfermaNonValida
            if canale != "gui":
                raise ConfermaNonValida("l'invio all'Agenzia con Entratel-Multifile si avvia solo dall'interfaccia del "
                                        "programma, non da " + canale)
            from .collegamenti.invio import InvioAdattatore
            tr = self._trasporto_multifile(copia_id)
            if self.invio_copia(copia_id)["stato"] == "confermata":
                # prima di registrare il tentativo: se Multifile non e' pronto non si scrive nulla. Con la copia in un
                # altro stato decide l'adattatore (stessa richiesta ripetuta, invio gia' avviato: nessun nuovo invio)
                tr.verifica_pronto()
            r = InvioAdattatore(self.arch, tr).trasmetti(copia_id, chiave_richiesta=chiave_richiesta, canale=canale)
        else:
            r = self._adattatore_invio(modalita).trasmetti(copia_id, chiave_richiesta=chiave_richiesta, canale=canale)
        out = r.asdict()
        out["job_id"], out["stato"] = out["dettaglio"].get("job_id"), out["dettaglio"].get("stato")
        out["modalita"] = modalita
        out["prova"] = bool(out["dettaglio"].get("prova_simulata"))
        if modalita == "simulata":
            out["avvertenza"] = ("PROVA SIMULATA: nessun file e' stato inviato all'Agenzia delle Entrate; la copia confermata "
                                 "resta disponibile per l'invio reale.")
        elif modalita == "multifile":
            out["avvertenza"] = {"trasmesso": "Inviata all'Agenzia delle Entrate con Entratel-Multifile: protocollo "
                                 + str(out["dettaglio"].get("protocollo") or ""),
                                 "non_trasmesso": "Il file NON e' partito: " + str(out["dettaglio"].get("motivazione") or ""),
                                 }.get(out["stato"], "Esito dell'invio non certo: NON reinviare. "
                                       + str(out["dettaglio"].get("errore_rete") or out.get("azione_richiesta") or "")
                                       .replace("Esito incerto: NON reinviare. ", "", 1))
        else:
            out["avvertenza"] = ("Il programma NON ha trasmesso nulla: segui le istruzioni, poi registra l'esito con la "
                                 "riconciliazione.")
        return out

    def invio_riconcilia(self, tentativo_id: str, evidenze: dict | None = None, *, modalita: str | None = None) -> dict:
        ad = self._adattatore_invio("manuale")
        t = ad.job.leggi(tentativo_id, "invio_tentativo")
        registrata = ad._modalita_tentativo(t)
        if modalita is not None and modalita != registrata:
            raise DatiNonValidi("modalita' diversa da quella del tentativo")
        modalita = registrata
        if t["input"].get("via") == "multifile" and not evidenze:
            # senza evidenze si rileggono i file di esito di Multifile (le regole di abbinamento restano dell'adattatore)
            r = self._adattatore_invio("multifile").riconcilia(tentativo_id)
        else:
            r = self._adattatore_invio(modalita).riconcilia(tentativo_id, evidenze=evidenze)
        out = r.asdict()
        out["job_id"], out["stato"] = out["dettaglio"].get("job_id"), out["dettaglio"].get("stato")
        out["modalita"] = modalita
        return out

    def invio_stato(self, pratica_id: str) -> dict:
        """Tutte le copie congelate della pratica (dal piu' recente), ognuna con il proprio stato e i tentativi.

        `copia_attiva`: la copia con un invio non concluso o gia' trasmessa (quella da mostrare anche se non e' la piu'
        recente); `tentativo_aperto`: il suo tentativo da riconciliare (creato, in trasmissione, in attesa dell'invio
        manuale, esito incerto), altrimenti None; `elenco_copie`: riepilogo compatto di ogni copia."""
        from .collegamenti.invio import DA_RICONCILIARE, IN_INVIO, TIPO_COPIA
        ad = self._adattatore_invio("manuale")
        copie = []
        for j in reversed(ad.job.elenca(TIPO_COPIA, pratica_id)):
            for tid in j["risultato"].get("tentativi", []):
                ad._recupera_finale(ad.job.leggi(tid, "invio_tentativo"))
            copia = self._copia_json(ad.verifica_validita(j["job_id"]))
            copia["tentativi"] = [ad.leggi_tentativo(tid).asdict() for tid in copia["dettaglio"].get("tentativi", [])]
            # prove simulate: elenco separato, non sono tentativi della copia reale
            copia["prove"] = [ad.leggi_tentativo(tid).asdict() for tid in copia["dettaglio"].get("prove", [])]
            copie.append(copia)
        aperta, t = ad.invio_aperto(pratica_id)
        tentativo_aperto = None
        if aperta is not None and aperta["stato"] == IN_INVIO:
            stato_t = t["stato"] if t else None
            tentativo_aperto = {"job_id": t["job_id"] if t else None, "stato": stato_t, "copia_id": aperta["job_id"],
                                "da_riconciliare": stato_t in DA_RICONCILIARE,
                                "modalita": ad._modalita_tentativo(t) if t else None,
                                "via": t["input"].get("via") if t else None}
        elenco = []
        for c in copie:
            d = c["dettaglio"]
            corr = next((x for x in c["tentativi"] if x["dettaglio"].get("job_id") == d.get("tentativo_corrente")), None)
            elenco.append({"copia_id": c["job_id"], "stato": c["stato"], "revisione": d.get("revisione"),
                           "tentativo_corrente": d.get("tentativo_corrente"),
                           "stato_tentativo": corr["dettaglio"].get("stato") if corr else None,
                           "protocollo": corr["dettaglio"].get("protocollo") if corr else None,
                           "attiva": aperta is not None and c["job_id"] == aperta["job_id"]})
        return {"pratica_id": pratica_id, "copie": copie,
                "copia_attiva": aperta["job_id"] if aperta is not None else None,
                "tentativo_aperto": tentativo_aperto, "elenco_copie": elenco,
                "multifile": self.invio_multifile_stato()}

    def ricevuta_acquisisci(self, pratica_id: str, tentativo_id: str, contenuto: bytes, *, nome: str,
                           tipo: str, esito: str | None = None) -> dict:
        """Conserva l'originale associandolo al protocollo preciso, mai per ordine d'arrivo."""
        self.leggi(pratica_id)
        ad = self._adattatore_invio("manuale")
        t = ad.job.leggi(tentativo_id, "invio_tentativo")
        if t["pratica_id"] != pratica_id or t["stato"] != "trasmesso" or not t["risultato"].get("protocollo"):
            raise DatiNonValidi("serve un tentativo trasmesso della stessa pratica con protocollo registrato")
        if not contenuto or len(contenuto) > 20_000_000:
            raise DatiNonValidi("ricevuta vuota o oltre 20 MB")
        ad = self._adattatore_invio(ad._modalita_tentativo(t))
        return ad.associa(protocollo=t["risultato"]["protocollo"], tipo=tipo, contenuto=contenuto,
                          nome=nome, esito=esito, pratica_id=pratica_id).asdict()

    def ricevute_stato(self, pratica_id: str, tentativo_id: str) -> dict:
        ad = self._adattatore_invio("manuale")
        t = ad.job.leggi(tentativo_id, "invio_tentativo")
        if t["pratica_id"] != pratica_id or not t["risultato"].get("protocollo"):
            raise DatiNonValidi("tentativo senza protocollo o appartenente a un'altra pratica")
        ad = self._adattatore_invio(ad._modalita_tentativo(t))
        return ad.stato_esiti(t["risultato"]["protocollo"], pratica_id=pratica_id)
