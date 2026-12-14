"""Archivio unico: SQLite (WAL) + allegati content-addressed nella stessa cartella dati.

Piu' processi (GUI, server MCP) aprono lo STESSO file: stato, revisioni e job vivono qui,
non nel processo del client. Ogni scrittura e' una transazione IMMEDIATE.
"""
from __future__ import annotations

import os
import sqlite3
import threading
import weakref
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSIONE = 3

#: Tabelle dello schema 2 (fonte del dato): testo delle pagine dei documenti e registro delle fonti. Stanno fuori dal JSON della
#: pratica: non entrano nell'XML, nell'impronta dichiarativa ne' nelle revisioni.
DDL_SCHEMA_2 = (
    """CREATE TABLE IF NOT EXISTS documenti_pagine(
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  testo TEXT NOT NULL, metodo TEXT NOT NULL CHECK(metodo IN ('testo','ocr','nessuno')), ts TEXT NOT NULL,
  PRIMARY KEY(allegato_id, pagina))""",
    """CREATE TABLE IF NOT EXISTS fonti(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id), percorso TEXT NOT NULL,
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  estratto TEXT NOT NULL, estratto_trovato INTEGER,
  autore TEXT NOT NULL, canale TEXT NOT NULL, creata TEXT NOT NULL,
  stato TEXT NOT NULL CHECK(stato IN ('proposta','confermata','rifiutata','superata')),
  valore TEXT, valore_impronta TEXT, confermata_da TEXT, confermata_il TEXT)""",
    "CREATE INDEX IF NOT EXISTS fonti_pratica ON fonti(pratica_id, percorso)",
    "CREATE INDEX IF NOT EXISTS fonti_allegato ON fonti(allegato_id)",
)


#: Tabella dello schema 3 (quadratura, 12/12/2026): registro dei riscontri documentali, cioe' i fatti letti nei documenti
#: (saldo di un rapporto, intestazione di un immobile, eredi...) da confrontare con la pratica. Come le fonti sta fuori dal
#: JSON della pratica: non entra nell'XML, nell'impronta dichiarativa ne' nelle revisioni. ``contenuto`` e ``righe`` sono JSON.
DDL_SCHEMA_3 = (
    """CREATE TABLE IF NOT EXISTS riscontri(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id), tipo TEXT NOT NULL,
  allegato_id TEXT NOT NULL REFERENCES allegati(id), pagina INTEGER NOT NULL,
  estratto TEXT NOT NULL, estratto_trovato INTEGER,
  contenuto TEXT NOT NULL, righe TEXT NOT NULL,
  autore TEXT NOT NULL, canale TEXT NOT NULL, creata TEXT NOT NULL,
  stato TEXT NOT NULL CHECK(stato IN ('proposto','confermato','rifiutato','superato')),
  confermato_da TEXT, confermato_il TEXT)""",
    "CREATE INDEX IF NOT EXISTS riscontri_pratica ON riscontri(pratica_id)",
    "CREATE INDEX IF NOT EXISTS riscontri_allegato ON riscontri(allegato_id)",
)


def _passo_2_3(c) -> None:
    """Schema 2 (0.6.0) -> 3: registro dei riscontri documentali. Nessun dato esistente viene modificato."""
    for stmt in DDL_SCHEMA_3:
        c.execute(stmt)


def _passo_1_2(c) -> None:
    """Schema 1 (fino alla 0.5.0) -> 2: uso dell'allegato ('eg' per quelli esistenti, 'lavoro' per i documenti che non si
    allegano alla dichiarazione), testo per pagina e registro delle fonti. Nessun dato esistente viene modificato."""
    c.execute("ALTER TABLE allegati ADD COLUMN uso TEXT NOT NULL DEFAULT 'eg' CHECK(uso IN ('eg','lavoro'))")
    for stmt in DDL_SCHEMA_2:
        c.execute(stmt)

#: Migrazioni dell'archivio (11/12/2026): chiave = versione di partenza, valore = funzione(c) che porta lo schema e i dati
#: (anche il JSON delle pratiche in ``pratiche.dati`` e ``revisioni.dati``) alla versione successiva, dentro la transazione
#: aperta da ``Archivio._aggiorna_schema``. Prima si fa una copia di sicurezza; un errore annulla tutto. Quando cambia il
#: formato dei dati: aumentare SCHEMA_VERSIONE e aggiungere qui il passo (con una prova in tests/test_migrazioni.py).
#: Nei passi usare SOLO ``c.execute``/``c.executemany``, MAI ``c.executescript``: fa un COMMIT implicito e la transazione unica
#: non c'e' piu' (aggiornamento a meta'); ``_aggiorna_schema`` lo riconosce e lo segnala indicando la copia di sicurezza.
MIGRAZIONI: dict = {1: _passo_1_2, 2: _passo_2_3}


def versione_db(percorso: Path | str) -> int:
    """Versione dello schema (PRAGMA user_version) di un file di archivio, letta senza modificarlo."""
    c = sqlite3.connect(Path(percorso).resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        return c.execute("PRAGMA user_version").fetchone()[0]
    finally:
        c.close()
NOME_CONFIGURAZIONE = "configurazione.json"

DDL = """
CREATE TABLE IF NOT EXISTS pratiche(
  id TEXT PRIMARY KEY, titolo TEXT NOT NULL, creata TEXT NOT NULL, aggiornata TEXT NOT NULL,
  revisione INTEGER NOT NULL, dati TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS revisioni(
  pratica_id TEXT NOT NULL REFERENCES pratiche(id), n INTEGER NOT NULL, ts TEXT NOT NULL,
  autore TEXT NOT NULL, canale TEXT NOT NULL, chiave TEXT, sommario TEXT NOT NULL, dati TEXT NOT NULL,
  PRIMARY KEY(pratica_id, n));
CREATE TABLE IF NOT EXISTS richieste(
  chiave TEXT PRIMARY KEY, pratica_id TEXT, operazione TEXT NOT NULL, impronta TEXT NOT NULL,
  risposta TEXT NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS allegati(
  id TEXT PRIMARY KEY, pratica_id TEXT NOT NULL REFERENCES pratiche(id), nome TEXT NOT NULL,
  sha256 TEXT NOT NULL, bytes INTEGER NOT NULL, percorso TEXT NOT NULL,
  ruolo TEXT NOT NULL CHECK(ruolo IN ('originale','derivato')), origine_id TEXT,
  tipo_eg TEXT, finalita TEXT, persona_id TEXT, analisi TEXT, rapporto TEXT, ts TEXT NOT NULL,
  uso TEXT NOT NULL DEFAULT 'eg' CHECK(uso IN ('eg','lavoro')));
CREATE TABLE IF NOT EXISTS job(
  id TEXT PRIMARY KEY, tipo TEXT NOT NULL, pratica_id TEXT, stato TEXT NOT NULL,
  input TEXT, risultato TEXT, errore TEXT, creato TEXT NOT NULL, aggiornato TEXT NOT NULL);
"""

#: Tabelle aggiunte nella versione 0.6 (11/12/2026) SENZA cambiare SCHEMA_VERSIONE: non toccano il formato dei dati esistenti,
#: da sole non impedirebbero a un programma 0.5 di aprire l'archivio e la cancellazione di una pratica le svuota da sola (ON
#: DELETE CASCADE). Si creano all'apertura se mancano. ATTENZIONE (12/12/2026): la stessa versione porta lo schema a 2 con la
#: fonte del dato (``_passo_1_2``), e un programma 0.5 rifiuta un archivio con schema 2: per tornare alla 0.5 si ripristina la
#: copia di sicurezza ``prima-migrazione-1-2``.
#: - ``pratiche_archiviate``: pratiche messe da parte dal professionista (pagina iniziale); non e' un dato della dichiarazione:
#:   archiviare non crea revisioni e non rende superati file, controlli o invii.
#: - ``stato_pratiche``: stato della pagina iniziale gia' calcolato (``cruscotto``), con la chiave di cio' da cui dipende;
#:   solo una scorciatoia, si puo' svuotare in ogni momento.
DDL_AGGIUNTIVE = """
CREATE TABLE IF NOT EXISTS pratiche_archiviate(
  pratica_id TEXT PRIMARY KEY REFERENCES pratiche(id) ON DELETE CASCADE, ts TEXT NOT NULL, autore TEXT NOT NULL,
  canale TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stato_pratiche(
  pratica_id TEXT PRIMARY KEY REFERENCES pratiche(id) ON DELETE CASCADE, chiave TEXT NOT NULL, stato TEXT NOT NULL,
  ts TEXT NOT NULL);
"""
TABELLE_AGGIUNTIVE = ("pratiche_archiviate", "stato_pratiche")


def cartella_dati() -> Path:
    env = os.environ.get("SUCCESSIONI_DATA")
    if env:
        return Path(env)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Successioni"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "successioni"


_ISTANZE: "weakref.WeakSet[Archivio]" = weakref.WeakSet()


def chiudi_connessioni(base: Path | str | None = None) -> None:
    """Chiude le connessioni di sessione ancora aperte degli archivi aperti in questo processo (tutti, o quelli nella cartella
    ``base``): da chiamare prima di spostare, rinominare o cancellare la cartella dei dati."""
    radice = Path(base).resolve() if base else None
    for a in list(_ISTANZE):
        try:
            if radice is None or a.base.resolve() == radice or radice in a.base.resolve().parents:
                a.chiudi()
        except OSError:
            pass


class _StatoThread(threading.local):
    """Stato per thread della sessione di letture: connessione condivisa, profondita' e modalita' di consultazione."""
    c: sqlite3.Connection | None = None
    n: int = 0
    consultazione: bool = False
    punti: int = 0


class Archivio:
    #: limite del file WAL dopo un checkpoint (byte): un WAL cresciuto per una scrittura grande torna a questa misura
    LIMITE_WAL = 4 * 1024 * 1024

    def __init__(self, base: Path | str | None = None):
        self.base = Path(base) if base else cartella_dati()
        self.base.mkdir(parents=True, exist_ok=True)
        (self.base / "allegati").mkdir(exist_ok=True)
        self.db_path = self.base / "archivio.sqlite3"
        self._locale, self._aperte, self._aperte_lock = _StatoThread(), [], threading.Lock()
        _ISTANZE.add(self)
        self._migra()

    def _apri(self, condivisa: bool = False) -> sqlite3.Connection:
        # check_same_thread=False solo per le connessioni di sessione: chiudi() puo' chiuderle anche da un altro thread
        c = sqlite3.connect(self.db_path, timeout=10, isolation_level=None, check_same_thread=not condivisa)
        c.row_factory = sqlite3.Row
        # Il passaggio a WAL di un file nuovo puo' restituire "database is locked" senza attendere il busy_timeout se un
        # altro processo (GUI e MCP avviati insieme) lo sta facendo nello stesso istante: si riprova per un tempo limitato.
        for tentativo in range(100):
            try:
                c.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as e:
                if "locked" not in str(e) or tentativo == 99:
                    c.close()
                    raise
                time.sleep(0.05)
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=10000")
        c.execute(f"PRAGMA journal_size_limit={self.LIMITE_WAL}")
        # Il checkpoint alla chiusura resta ATTIVO: chiudendo l'ultima connessione (di qualunque processo) SQLite riporta
        # tutto nel file principale e rimuove il WAL. Cosi' una cartella dati chiusa e' autosufficiente (copiabile,
        # verificabile con immutable=1, ripristinabile) e a riposo nessun file del database resta aperto. Il costo
        # dell'apertura si paga una volta per operazione grazie a sessione_letture().
        return c

    def _migra(self):
        """Crea lo schema se manca. GUI e server MCP possono partire insieme su un archivio nuovo: la versione si rilegge
        DENTRO la transazione IMMEDIATE (chi arriva secondo aspetta il lock e trova lo schema gia' creato) e le tabelle
        si creano con IF NOT EXISTS."""
        c = self._apri()
        try:
            if c.execute("PRAGMA user_version").fetchone()[0] == 0:
                c.execute("BEGIN IMMEDIATE")
                try:
                    if c.execute("PRAGMA user_version").fetchone()[0] == 0:
                        for stmt in [*filter(None, (s.strip() for s in DDL.split(";"))), *DDL_SCHEMA_2, *DDL_SCHEMA_3]:
                            c.execute(stmt)
                        c.execute(f"PRAGMA user_version={SCHEMA_VERSIONE}")
                except BaseException:
                    c.execute("ROLLBACK")
                    raise
                c.execute("COMMIT")
            v = c.execute("PRAGMA user_version").fetchone()[0]
            if v > SCHEMA_VERSIONE:
                raise RuntimeError(f"archivio creato da una versione piu' recente (schema {v})")
            self._crea_aggiuntive(c)
        finally:
            c.close()
        if v < SCHEMA_VERSIONE:
            self._aggiorna_schema(v)

    @staticmethod
    def _crea_aggiuntive(c: sqlite3.Connection) -> None:
        """Crea le tabelle di ``DDL_AGGIUNTIVE`` che mancano (archivi delle versioni fino alla 0.5). Prima si guarda se ci sono:
        il lock di scrittura serve solo la prima volta."""
        presenti = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if set(TABELLE_AGGIUNTIVE) <= presenti:
            return
        c.execute("BEGIN IMMEDIATE")
        try:
            for stmt in filter(None, (s.strip() for s in DDL_AGGIUNTIVE.split(";"))):
                c.execute(stmt)
        except BaseException:
            c.execute("ROLLBACK")
            raise
        c.execute("COMMIT")

    def assicura_aggiuntive(self) -> None:
        """Crea le tabelle aggiuntive se mancano: dopo un ripristino (anche fatto da un altro processo mentre questo era aperto
        sulla stessa cartella) l'archivio puo' essere quello di una versione precedente."""
        c = self._apri()
        try:
            self._crea_aggiuntive(c)
        finally:
            c.close()

    @staticmethod
    def manca_tabella(e: Exception) -> bool:
        return isinstance(e, sqlite3.OperationalError) and "no such table" in str(e)

    def _aggiorna_schema(self, v_iniziale: int) -> None:
        """Porta un archivio di una versione precedente a SCHEMA_VERSIONE con i passi di MIGRAZIONI. Prima una copia di
        sicurezza (``backup_archivio.crea``, verificata alla versione di partenza); poi tutti i passi in una sola transazione
        IMMEDIATE, rileggendo la versione sotto il lock (GUI e MCP possono aprire l'archivio insieme). Un errore annulla tutto:
        l'archivio resta alla versione di partenza e il messaggio indica la copia."""
        from . import backup_archivio as BK
        from .errori import DatiNonValidi
        # Nome della copia diverso per processo (pid): GUI e server MCP possono aprire insieme l'archivio subito dopo un
        # aggiornamento del programma. Se la copia non riesce perche' nel frattempo un altro processo ha gia' aggiornato
        # (la copia non e' piu' alla versione di partenza), si prosegue: c'e' gia' la sua copia (revisione 11/12/2026).
        try:
            copia = BK.crea(self, f"prima-migrazione-{v_iniziale}-{SCHEMA_VERSIONE}-p{os.getpid()}", versione=v_iniziale)
        except DatiNonValidi:
            if versione_db(self.db_path) >= SCHEMA_VERSIONE:
                return
            raise
        c = self._apri()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                v = c.execute("PRAGMA user_version").fetchone()[0]
                while v < SCHEMA_VERSIONE:
                    passo = MIGRAZIONI.get(v)
                    if passo is None:
                        raise RuntimeError(f"manca il passo di aggiornamento dallo schema {v}")
                    passo(c)
                    if not c.in_transaction:
                        raise RuntimeError(f"il passo di aggiornamento dallo schema {v} ha chiuso la transazione (executescript "
                                           "o COMMIT esplicito): parte delle modifiche potrebbe essere gia' registrata")
                    v += 1
                    c.execute(f"PRAGMA user_version={v}")
            except BaseException as e:
                parziale = not c.in_transaction
                if c.in_transaction:
                    c.execute("ROLLBACK")
                stato = ("archivio forse aggiornato solo in parte: ripristinare la copia di sicurezza" if parziale
                         else "archivio non modificato, copia di sicurezza")
                raise RuntimeError(f"aggiornamento dell'archivio non riuscito ({e}): {stato} in {copia['percorso']}") from e
            c.execute("COMMIT")
        finally:
            c.close()

    @contextmanager
    def sessione_letture(self, consultazione: bool = False):
        """Una sola connessione di lettura per tutta un'operazione (una richiesta HTTP, una chiamata di strumento MCP),
        chiusa alla fine. Aprire e chiudere una connessione costa alcuni millisecondi su Windows, moltiplicati per decine di
        letture a ogni pagina; fuori dalle operazioni nessun file del database resta aperto. Le sessioni si annidano
        (contatore per thread: la connessione si chiude quando torna a zero). In autocommit ogni istruzione legge l'ultimo
        stato confermato, anche se scritto da un'altra connessione o da un altro processo.

        ``consultazione=True`` (strumenti MCP di lettura con «Claude in sola lettura»): le scritture interne
        (``transazione()``, per esempio l'allineamento dello stato di una copia d'invio) avvengono sulla stessa connessione,
        in una transazione ANNULLATA a fine sessione. Il risultato riflette lo stato aggiornato, l'archivio non cambia."""
        st = self._locale
        if st.n == 0:
            st.c, st.consultazione, st.punti = None, consultazione, 0     # connessione aperta alla prima lettura
        elif consultazione and not st.consultazione:
            raise RuntimeError("consultazione richiesta dentro una sessione ordinaria gia' aperta")
        st.n += 1
        try:
            yield self
        finally:
            st.n -= 1
            if st.n == 0:
                c, st.c, st.consultazione = st.c, None, False
                if c is not None:
                    self._chiudi_connessione(c)

    def _connessione_sessione(self) -> sqlite3.Connection:
        """Connessione della sessione in corso nel thread (aperta ora se serve, o riaperta se chiudi() l'ha chiusa)."""
        st = self._locale
        with self._aperte_lock:
            valida = st.c is not None and st.c in self._aperte
        if not valida:
            if st.c is not None and st.consultazione:
                raise sqlite3.OperationalError("connessione di consultazione chiusa durante l'operazione")
            st.c = self._apri(condivisa=True)
            with self._aperte_lock:
                self._aperte.append(st.c)
        return st.c

    def _chiudi_connessione(self, c: sqlite3.Connection) -> None:
        with self._aperte_lock:
            if c in self._aperte:
                self._aperte.remove(c)
        try:
            if c.in_transaction:          # consultazione (o lettura interrotta): nulla viene confermato
                c.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        try:
            c.close()
        except sqlite3.Error:
            pass

    @contextmanager
    def lettura(self):
        """Connessione di lettura: quella della sessione in corso nel thread, altrimenti una aperta e chiusa per l'occasione."""
        with self.sessione_letture():
            c = self._connessione_sessione()
            if c.in_transaction and not self._locale.consultazione:   # non dovrebbe accadere (solo letture)
                c.execute("ROLLBACK")
            yield c

    def chiudi(self) -> None:
        """Chiude le connessioni di sessione ancora aperte, anche di altri thread (per esempio prima di spostare o
        cancellare la cartella dei dati). A riposo non ce ne sono: le sessioni si chiudono da sole a fine operazione."""
        with self._aperte_lock:
            aperte, self._aperte = list(self._aperte), []
        for c in aperte:
            try:
                c.close()
            except sqlite3.Error:
                pass

    @contextmanager
    def transazione(self):
        """Scrittura atomica: tutto o niente. In una sessione di consultazione la scrittura resta provvisoria (annullata a
        fine sessione, vedi ``sessione_letture``)."""
        st = self._locale
        if st.n and st.consultazione:
            c = self._connessione_sessione()
            if not c.in_transaction:
                c.execute("BEGIN IMMEDIATE")
            st.punti += 1
            nome = f"consultazione_{st.punti}"
            c.execute(f"SAVEPOINT {nome}")
            try:
                yield c
            except BaseException:
                c.execute(f"ROLLBACK TO {nome}")
                c.execute(f"RELEASE {nome}")
                raise
            else:
                c.execute(f"RELEASE {nome}")
            return
        c = self._apri()
        try:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            else:
                c.execute("COMMIT")
        finally:
            c.close()

    def percorso_allegato(self, sha256: str) -> Path:
        d = self.base / "allegati" / sha256[:2]
        d.mkdir(parents=True, exist_ok=True)
        return d / sha256

    def backup(self, destinazione: Path | str) -> Path:
        """Copia coerente di database + allegati in una cartella (database via API di backup SQLite)."""
        import shutil
        dest = Path(destinazione)
        dest.mkdir(parents=True, exist_ok=True)
        src = self._apri()
        try:
            out = sqlite3.connect(dest / "archivio.sqlite3")
            try:
                src.backup(out)
            finally:
                out.close()
        finally:
            src.close()
        for cart in ("allegati", "elaborati"):          # file elaborati inclusi: lo stato dell'export li richiama
            if (self.base / cart).exists():
                shutil.copytree(self.base / cart, dest / cart, dirs_exist_ok=True)
        self._copia_configurazione(dest)
        return dest

    def _copia_configurazione(self, dest: Path) -> str:
        """Copia nel backup ``configurazione.json`` (profilo dello studio, preferenze come la sola lettura di Claude, aspetto,
        percorsi degli strumenti), FILTRATA con ``impostazioni.VOCI_BACKUP``: le chiavi non note e SUCCESSIONI_DATA restano
        fuori. Il file non contiene credenziali (``impostazioni.salva`` rifiuta chiavi non elencate); il filtro protegge
        anche da chiavi scritte a mano. Un file illeggibile non blocca il backup: si salta."""
        import json
        from . import impostazioni
        f = impostazioni.percorso_configurazione(self.base)
        if not f.is_file():
            return "assente"
        try:
            filtrato = impostazioni.contenuto_per_backup(json.loads(f.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError):
            filtrato = None
        if filtrato is None:
            return "non_valida"
        (dest / NOME_CONFIGURAZIONE).write_text(json.dumps(filtrato, ensure_ascii=False, indent=2), encoding="utf-8")
        return "copiata"

    def e_vuoto(self) -> bool:
        with self.lettura() as c:
            for tabella in ('pratiche', 'revisioni', 'richieste', 'allegati', 'job', 'documenti_pagine', 'fonti'):
                if c.execute(f"SELECT COUNT(*) FROM {tabella}").fetchone()[0]:
                    return False
        return not any(p.is_file() for cart in ("allegati", "elaborati") if (self.base / cart).exists()
                       for p in (self.base / cart).rglob("*"))

    def ripristina(self, sorgente: Path | str) -> dict:
        """Ripristina un backup (database, allegati, elaborati, configurazione) in questo archivio, che DEVE essere vuoto.

        Non sovrascrive mai dati esistenti: per ripristinare su un archivio in uso, usare una cartella dati nuova. La
        destinazione puo' contenere solo le voci che il programma crea da solo (``VOCI_AUTOMATICHE``, cartelle senza file).
        La configurazione del backup va in ``<destinazione>/configurazione.json``, salvo che ne esista gia' una (conservata).
        Se il programma usa un file indicato da SUCCESSIONI_CONFIG (avviatore Windows), quello non viene toccato: la copia
        ripristinata resta nella cartella dati come riferimento. Esito: ``{'configurazione': assente | ripristinata |
        conservata_destinazione | non_valida_ignorata}``."""
        import shutil
        import tempfile
        from .errori import RipristinoNonAmmesso
        from .integrita import verifica_copia
        sorg = Path(sorgente).resolve()
        esito = {'configurazione': 'assente'}
        if not (sorg / "archivio.sqlite3").is_file():
            raise RipristinoNonAmmesso("la cartella indicata non contiene un backup (manca archivio.sqlite3)", sorgente=str(sorg))
        if not self.e_vuoto():
            raise RipristinoNonAmmesso("l'archivio di destinazione contiene gia' dati: ripristina in una cartella dati nuova", destinazione=str(self.base))
        estranei = self._estranei()
        if estranei:
            raise RipristinoNonAmmesso('la destinazione contiene altri file o cartelle: usare una cartella dati nuova',
                                       voci=estranei)
        try:
            v_sorg = versione_db(sorg / "archivio.sqlite3")   # 11/12/2026: anche copie di versioni precedenti
            if v_sorg > SCHEMA_VERSIONE:
                raise ValueError(f"la copia e' di una versione piu' recente del programma (schema {v_sorg})")
            verifica_copia(sorg, v_sorg)
            base = self.base.resolve()
            # Tutti i target della preparazione e degli spostamenti sono figli del
            # medesimo parent esplicitamente risolto (anche su Windows).
            parent = base.parent
            with tempfile.TemporaryDirectory(prefix='.successioni-ripristino-', dir=parent) as tmp:
                stage = Path(tmp).resolve() / 'dati'
                precedente = Path(tmp).resolve() / 'precedente-vuoto'
                if not stage.is_relative_to(parent) or not precedente.is_relative_to(parent) or base == parent:
                    raise RipristinoNonAmmesso('destinazione di ripristino non valida')
                stage.mkdir()
                shutil.copyfile(sorg / 'archivio.sqlite3', stage / 'archivio.sqlite3')
                for cart in ('allegati', 'elaborati'):
                    if (sorg / cart).exists():
                        shutil.copytree(sorg / cart, stage / cart)
                verifica_copia(stage, v_sorg)
                if not self.e_vuoto():
                    raise RipristinoNonAmmesso('la destinazione e’ stata popolata durante la preparazione')
                if self._estranei():
                    raise RipristinoNonAmmesso('altri file aggiunti alla destinazione durante la preparazione')
                # configurazione: si conserva quella gia' presente nella destinazione (mai sovrascritta); altrimenti si
                # ripristina quella del backup, rifiltrata
                if (base / NOME_CONFIGURAZIONE).is_file():
                    shutil.copyfile(base / NOME_CONFIGURAZIONE, stage / NOME_CONFIGURAZIONE)
                    esito['configurazione'] = 'conservata_destinazione'
                elif (sorg / NOME_CONFIGURAZIONE).is_file():
                    esito['configurazione'] = self._ripristina_configurazione(sorg / NOME_CONFIGURAZIONE,
                                                                              stage / NOME_CONFIGURAZIONE)
                if (base / 'ingresso').is_dir():
                    (stage / 'ingresso').mkdir(exist_ok=True)
                # Il ripristino richiede una destinazione nuova, senza client aperti.
                # Se la preparazione fallisce, il database originale non e' mai toccato.
                chiudi_connessioni(base)    # le letture riusate tengono aperto il file: su Windows impedirebbero lo spostamento
                base.rename(precedente)
                try:
                    stage.rename(base)
                except BaseException:
                    precedente.rename(base)
                    raise
        except (OSError, ValueError, sqlite3.Error) as e:
            raise RipristinoNonAmmesso(f'backup non ripristinato: {e}') from e
        if v_sorg < SCHEMA_VERSIONE:          # copia di una versione precedente: si aggiorna subito, con le stesse garanzie
            self._aggiorna_schema(v_sorg)
            esito['aggiornato_da_schema'] = v_sorg
        self.assicura_aggiuntive()            # copia di una 0.5: tabelle aggiunte nella 0.6 (senza cambio di schema)
        return esito

    #: voci create da sole dal programma, ammesse nella destinazione di un ripristino: ``allegati``/``elaborati`` e
    #: ``ingresso`` solo se senza file (``e_vuoto`` e ``_estranei`` lo controllano); ``configurazione.json`` (impostazioni
    #: salvate nella nuova cartella) e' ammessa e viene conservata.
    VOCI_AUTOMATICHE = frozenset({'archivio.sqlite3', 'archivio.sqlite3-wal', 'archivio.sqlite3-shm', 'allegati',
                                  'elaborati', 'ingresso', NOME_CONFIGURAZIONE})

    def _estranei(self) -> list[str]:
        """Voci della cartella dati che impediscono il ripristino (vuoto = nessuna)."""
        out = []
        for p in self.base.iterdir():
            if p.name not in self.VOCI_AUTOMATICHE:
                out.append(p.name)
            elif p.name == 'ingresso' and (not p.is_dir() or any(x.is_file() for x in p.rglob('*'))):
                out.append(p.name)
            elif p.name == NOME_CONFIGURAZIONE and not p.is_file():
                out.append(p.name)
        return out

    @staticmethod
    def _ripristina_configurazione(sorgente: Path, dest: Path) -> str:
        import json
        from . import impostazioni
        try:
            filtrato = impostazioni.contenuto_per_backup(json.loads(sorgente.read_text(encoding='utf-8-sig')))
        except (OSError, ValueError):
            filtrato = None
        if filtrato is None:
            return 'non_valida_ignorata'
        dest.write_text(json.dumps(filtrato, ensure_ascii=False, indent=2), encoding='utf-8')
        return 'ripristinata'
