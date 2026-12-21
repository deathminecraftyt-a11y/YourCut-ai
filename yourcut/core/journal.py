"""Journal durable YourCut : append-only, chaîné par hash, WAL.

Chaque ligne JSONL : {seq, type, tx, payload, prev_hash, event_hash}.
Types : tx.prepared / tx.committed / tx.aborted / event.
Commit = append + fsync fichier + fsync dossier avant réponse.
Rejeu : une transaction prepared sans committed/aborted est rapportée
comme inconnue (jamais devinée), queue tronquée distinguée d'une
corruption au milieu (chaîne cassée = lecture seule, JournalCorrupt).

Concurrence inter-processus (P0 boucle agent) : tout accès (lecture
initiale, récupération de queue, append) se fait sous verrou fichier
exclusif (``flock`` POSIX / ``msvcrt.locking`` Windows) sur
``<journal>.lock``. Avant chaque append, l'état est relu si le fichier
a changé depuis la dernière lecture (un autre processus a pu écrire) :
seq et chaîne de hash ne bifurquent jamais. Une queue tronquée
(crash mi-append, dernière ligne sans ``\\n`` final — même si le JSON
semble complet, le commit n'a pas été fsyncé jusqu'au bout) est
**tronquée physiquement** sous verrou à l'ouverture/au refresh, puis
signalée par ``tail_truncated`` : aucun append ne vient se coller
derrière des octets partiels. Une corruption au milieu reste fatale.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import stat
import threading
from contextlib import contextmanager
from pathlib import Path

try:
    from . import durability
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        import durability  # type: ignore
    except ImportError:
        import importlib.util as _ilu_d
        import sys as _sys_d
        _spec_d = _ilu_d.spec_from_file_location(
            "_yourcut_core_durability",
            Path(__file__).resolve().parent / "durability.py")
        durability = _ilu_d.module_from_spec(_spec_d)
        _sys_d.modules.setdefault(_spec_d.name, durability)
        _spec_d.loader.exec_module(durability)

try:  # POSIX
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]
try:  # Windows
    import msvcrt
except ImportError:  # pragma: no cover - POSIX
    msvcrt = None  # type: ignore[assignment]

ZERO_HASH = "sha256:" + "0" * 64
_TYPES = {"tx.prepared", "tx.committed", "tx.aborted", "event"}
_FIELDS = ("seq", "type", "tx", "payload", "prev_hash", "event_hash")


class JournalError(Exception):
    code = "journal_error"


class JournalCorrupt(JournalError):
    code = "journal_corrupt"


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _no_duplicates(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("clé JSON dupliquée")
        obj[key] = value
    return obj


def _event_hash(record: dict) -> str:
    body = {k: record[k] for k in ("seq", "type", "tx", "payload", "prev_hash")}
    return "sha256:" + hashlib.sha256(_canonical(body)).hexdigest()


def _fsync_dir(path: Path) -> None:
    """Fsync du dossier du journal et de son parent (entrée de
    ``history/`` dans la racine du bundle) après append/troncature.

    Un échec E/S propage en ``JournalError`` : le commit est visible
    mais sa durabilité coupure n'est pas prouvée, jamais un succès
    silencieux. Support sans fsync de dossier : toléré (voir
    ``durability``), l'atomicité de l'append subsiste.
    """
    try:
        durability.fsync_chain(path, stop=path.parent)
    except OSError as exc:
        raise JournalError(
            "fsync du dossier du journal échoué : durabilité du "
            "commit non prouvée, relire le journal") from exc


_LOCK_STATE = threading.local()


def _lock_key(lock_path: Path) -> str:
    try:
        return str(lock_path.parent.resolve() / lock_path.name)
    except OSError:
        return str(lock_path.absolute())


@contextmanager
def file_lock(lock_path: Path):
    """Verrou inter-processus exclusif (bloquant) sur ``lock_path``.

    Réutilisable par la boucle agent (un seul écrivain par racine).
    Sans primitive OS disponible, échoue fermé plutôt que simuler.

    Réentrant pour le même thread (un ``save_bundle`` sous un verrou
    projet déjà tenu par l'appelant ne deadlocke pas ; un autre thread
    ou processus attend toujours). Après acquisition, l'inode du chemin
    est revérifié : si le fichier de verrou a été remplacé pendant
    l'attente, le flock porterait sur un inode orphelin pendant qu'un
    autre écrivain tient le nouvel inode — on relâche et on réessaie
    sur le fichier courant. Le fichier de verrou n'est jamais supprimé
    par ce module (le supprimer rouvrirait cette fenêtre).
    """
    lock_path = Path(lock_path)
    try:
        durability.ensure_dir(lock_path.parent)
    except OSError as exc:
        raise JournalError(
            "dossier du verrou non créable durablement") from exc
    key = _lock_key(lock_path)
    held = getattr(_LOCK_STATE, "held", None)
    if held is None:
        held = _LOCK_STATE.held = {}
    if held.get(key, 0) > 0:
        held[key] += 1
        try:
            yield
        finally:
            held[key] -= 1
        return
    if fcntl is None and msvcrt is None:  # pragma: no cover
        raise JournalError(
            "aucun verrou inter-processus disponible sur cette "
            "plateforme : journal refusé plutôt que non protégé")
    fd = None
    for _attempt in range(100):
        # Un lien symbolique pré-planté ne doit pas faire verrouiller (ni,
        # sous Windows, écrire un octet dans) un fichier hors du projet.
        try:
            if stat.S_ISLNK(os.lstat(lock_path).st_mode):
                raise JournalError("fichier de verrou symbolique refusé")
        except FileNotFoundError:
            pass
        fd = os.open(lock_path,
                     os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0),
                     0o600)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise JournalError("fichier de verrou non régulier refusé")
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:  # pragma: no cover - Windows
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        try:
            current = os.lstat(lock_path)
        except OSError:
            current = None
        mine = os.fstat(fd)
        if current is not None and stat.S_ISREG(current.st_mode) \
                and (current.st_dev, current.st_ino) \
                == (mine.st_dev, mine.st_ino):
            break  # le flock porte bien sur le fichier du chemin
        # Remplacé/supprimé pendant l'attente : relâcher et réessayer.
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
        else:  # pragma: no cover - Windows
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)
        fd = None
    if fd is None:
        raise JournalError(
            "fichier de verrou remplacé en boucle : refus plutôt que "
            "deux écrivains simultanés")
    held[key] = 1
    try:
        yield
    finally:
        held.pop(key, None)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_UN)
            elif msvcrt is not None:  # pragma: no cover - Windows
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(fd)


def _validate_payload(payload) -> None:
    """Payload JSON exact : sans cela, ``json.dumps`` convertirait les
    clés entières en chaînes et l'état en mémoire divergerait du rejeu."""
    stack = [(payload, 0)]
    while stack:
        value, depth = stack.pop()
        if depth > 100:
            raise JournalError("payload journal trop profondément imbriqué")
        if value is None or isinstance(value, (bool, str)):
            if isinstance(value, str):
                try:
                    value.encode("utf-8")
                except UnicodeEncodeError:
                    raise JournalError("payload journal : chaîne non UTF-8") from None
            continue
        if isinstance(value, int):
            continue
        if isinstance(value, float):
            if not math.isfinite(value):
                raise JournalError("payload journal : nombre non fini")
            continue
        if isinstance(value, list):
            stack.extend((v, depth + 1) for v in value)
            continue
        if isinstance(value, dict):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise JournalError("payload journal : clé non-chaîne")
                stack.append((item, depth + 1))
            continue
        raise JournalError(
            f"payload journal : type non-JSON {type(value).__name__}")


def _validate_tx(tx) -> str:
    if not isinstance(tx, str) or not tx.strip() or len(tx) > 128 \
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in tx):
        raise JournalError("identifiant de transaction invalide")
    return tx


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.parent.is_symlink():
            raise JournalCorrupt(
                "dossier parent du journal symbolique refusé")
        if self.path.parent.name == "history":
            # Disposition bundle <projet>/history/journal.jsonl : écrire
            # pendant l'échange de migration perdrait l'événement.
            bundle_root = self.path.parent.parent
            name = bundle_root.absolute().name
            for suffix in (".migration.json", ".migration.lock"):
                sibling = bundle_root.parent / f".{name}{suffix}"
                if sibling.is_symlink() or sibling.exists():
                    raise JournalCorrupt(
                        "migration du bundle en cours ou interrompue : "
                        "recover_bundle d'abord")
        try:
            durability.ensure_dir(self.path.parent)
        except OSError as exc:
            raise JournalCorrupt(
                "dossier du journal non créable durablement") from exc
        if self.path.parent.is_symlink():
            raise JournalCorrupt(
                "dossier parent du journal symbolique refusé")
        self._lock_path = self.path.with_name(self.path.name + ".lock")
        self._lock = threading.Lock()
        with file_lock(self._lock_path):
            self._records, self.tail_truncated = self._read_and_recover()
            self._stamp = self._file_stamp()
        self._sync_head()

    # -- interne ---------------------------------------------------------

    def _sync_head(self) -> None:
        self._seq = self._records[-1]["seq"] if self._records else 0
        self._head = (self._records[-1]["event_hash"]
                      if self._records else ZERO_HASH)

    def _file_stamp(self):
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return (stat.st_ino, stat.st_size, stat.st_mtime_ns)

    def _read_and_recover(self):
        """Lit et valide la chaîne ; tronque physiquement une queue
        partielle. À appeler sous ``file_lock`` uniquement.

        Retourne ``(records, tail_truncated)``. Corruption au milieu
        (ligne complète invalide, seq/hash cassés) : JournalCorrupt,
        fichier intact.
        """
        try:
            info = os.lstat(self.path)
        except FileNotFoundError:
            return [], False
        if not stat.S_ISREG(info.st_mode):
            # Lien symbolique, FIFO, dossier : jamais suivis/lus (un FIFO
            # bloquerait, un lien écrirait hors du projet à l'append).
            raise JournalCorrupt("journal non régulier ou symbolique refusé")
        fd = os.open(self.path,
                     os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise JournalCorrupt("journal non régulier refusé")
            chunks = []
            while True:
                chunk = os.read(fd, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(fd)
        if not raw:
            return [], False
        complete = raw.endswith(b"\n")
        lines = raw.split(b"\n")
        if complete:
            lines.pop()  # segment vide après le \n final
        records = []
        prev = ZERO_HASH
        valid_bytes = 0
        for i, line in enumerate(lines):
            is_tail = i == len(lines) - 1 and not complete
            try:
                rec = json.loads(line.decode("utf-8"),
                                 object_pairs_hook=_no_duplicates)
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                rec = None
            valid = (
                isinstance(rec, dict)
                and set(rec) == set(_FIELDS)
                and type(rec.get("seq")) is int
                and rec.get("seq") == i + 1
                and rec.get("type") in _TYPES
                and ((rec.get("type") == "event" and rec.get("tx") is None)
                     or (rec.get("type") != "event"
                         and isinstance(rec.get("tx"), str)
                         and bool(rec["tx"].strip())
                         and len(rec["tx"]) <= 128))
                and rec.get("prev_hash") == prev
                and isinstance(rec.get("event_hash"), str)
                and rec["event_hash"] == _event_hash(rec))
            if is_tail:
                # Dernière ligne sans \n : commit non terminé, même si
                # le JSON paraît complet. Jamais comptée, toujours
                # tronquée pour que l'append suivant reparte propre.
                self._truncate_to(valid_bytes)
                return records, True
            if not valid:
                raise JournalCorrupt(
                    f"chaîne de hash cassée ligne {i + 1}")
            prev = rec["event_hash"]
            records.append(rec)
            valid_bytes += len(line) + 1
        return records, False

    def _truncate_to(self, size: int) -> None:
        fd = os.open(self.path,
                     os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise JournalCorrupt("journal non régulier refusé")
            os.ftruncate(fd, size)
            durability.fsync_fd(fd)
        finally:
            os.close(fd)
        _fsync_dir(self.path.parent)

    def _refresh_locked(self) -> None:
        """Relit systématiquement sous ``file_lock``.

        L'empreinte (inode, taille, mtime) peut collisionner après un
        remplacement de même taille dans la même résolution d'horloge :
        s'y fier bifurquerait la chaîne. La relecture complète est le
        prix de la correction WAL (journal borné par le projet)."""
        records, truncated = self._read_and_recover()
        self._records = records
        self.tail_truncated = self.tail_truncated or truncated
        self._sync_head()
        self._stamp = self._file_stamp()

    def _tx_states(self) -> dict:
        states = {}
        for rec in self._records:
            if rec["type"] == "tx.prepared":
                states.setdefault(rec["tx"], "prepared")
            elif rec["type"] in ("tx.committed", "tx.aborted"):
                if states.get(rec["tx"]) in (None, "prepared"):
                    states[rec["tx"]] = rec["type"][3:]
        return states

    def _append(self, type_: str, tx, payload) -> dict:
        _validate_payload(payload)
        if type_ == "event":
            if tx is not None:
                raise JournalError("un événement ne porte pas de tx")
        else:
            _validate_tx(tx)
        with self._lock, file_lock(self._lock_path):
            self._refresh_locked()
            if type_ != "event":
                state = self._tx_states().get(tx)
                if type_ == "tx.prepared" and state is not None:
                    raise JournalError(
                        "transaction déjà connue : réutilisation refusée")
                if type_ in ("tx.committed", "tx.aborted") \
                        and state != "prepared":
                    raise JournalError(
                        "transaction non préparée ou déjà terminée : "
                        "commit/abort refusé plutôt que deviné")
            rec = {"seq": self._seq + 1, "type": type_, "tx": tx,
                   "payload": copy.deepcopy(payload),
                   "prev_hash": self._head}
            rec["event_hash"] = _event_hash(rec)
            line = _canonical(rec) + b"\n"
            fd = os.open(
                self.path,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT
                | getattr(os, "O_NOFOLLOW", 0), 0o600)
            try:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise JournalCorrupt("journal non régulier refusé")
                view = memoryview(line)
                while view:
                    view = view[os.write(fd, view):]
                durability.fsync_fd(fd)
            finally:
                os.close(fd)
            _fsync_dir(self.path.parent)
            self._seq = rec["seq"]
            self._head = rec["event_hash"]
            self._records.append(rec)
            self._stamp = self._file_stamp()
            return copy.deepcopy(rec)

    # -- API ---------------------------------------------------------------

    def append_event(self, payload) -> dict:
        return self._append("event", None, payload)

    def prepare(self, payload, tx: str | None = None) -> str:
        import uuid
        if tx is None:
            tx = uuid.uuid4().hex
        self._append("tx.prepared", tx, payload)
        return tx

    def commit(self, tx: str, payload=None) -> dict:
        return self._append("tx.committed", tx,
                            {} if payload is None else payload)

    def abort(self, tx: str, reason: str = "") -> dict:
        return self._append("tx.aborted", tx, {"reason": reason})

    def stamp(self):
        """Empreinte (inode, taille, mtime) du fichier, ou None.

        Permet à l'appelant de détecter une écriture d'un autre
        processus et de reconstruire son état plutôt que diverger.
        """
        return self._file_stamp()

    def records(self):
        with self._lock, file_lock(self._lock_path):
            self._refresh_locked()
            return copy.deepcopy(self._records)

    def replay(self) -> dict:
        """État reconstruit : transactions commitées, avortées, inconnues."""
        with self._lock, file_lock(self._lock_path):
            self._refresh_locked()
            records = copy.deepcopy(self._records)
            head, seq, truncated = self._head, self._seq, \
                self.tail_truncated
        prepared, committed, aborted = {}, {}, set()
        events = []
        terminal = set()
        for rec in records:
            if rec["type"] == "tx.prepared":
                if rec["tx"] not in terminal:
                    prepared.setdefault(rec["tx"], rec["payload"])
            elif rec["type"] == "tx.committed":
                if rec["tx"] not in terminal:
                    terminal.add(rec["tx"])
                    committed[rec["tx"]] = prepared.pop(
                        rec["tx"], rec["payload"])
            elif rec["type"] == "tx.aborted":
                if rec["tx"] not in terminal:
                    terminal.add(rec["tx"])
                    aborted.add(rec["tx"])
                    prepared.pop(rec["tx"], None)
            else:
                events.append(rec["payload"])
        return {"committed": committed, "aborted": sorted(aborted),
                "unknown": prepared, "events": events,
                "head_hash": head, "seq": seq,
                "tail_truncated": truncated}
