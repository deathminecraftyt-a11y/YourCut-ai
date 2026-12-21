"""Snapshots nommés adressés par contenu pour un bundle projet YourCut.

Design : docs/taches20/t14-a.md (§5 stockage, §7 restauration/purge) et
t14-b.md (snapshot pré-lot restaurable, restauration = nouvelle révision).

Disposition sur disque, sous ``<projet>/history/`` :

    head.json                              manifeste courant (remplacé atomiquement)
    lock                                   verrou consultatif inter-processus
    blobs/sha256/ab/cdef...                payloads, adressés par leur sha256
    snapshots/manifests/sha256/ab/cdef.json  manifestes de snapshot, id = sha256
                                             du manifeste canonique
    snapshots/named/<nom>.json             pointeur nom -> snapshot_id

Invariants :

- Un blob/manifeste n'est jamais modifié en place : écriture dans un fichier
  temporaire du même dossier, ``fsync``, ``os.replace``, ``fsync`` du dossier.
  ``head.json`` suit le même protocole et n'est remplacé qu'en dernier :
  c'est le point de commit. Un crash avant laisse l'ancien head intact.
- Le contenu est vérifié par hash à chaque lecture ; un snapshot corrompu
  ou manquant lève une erreur typée, jamais une réparation silencieuse.
- Restaurer ne réécrit pas l'historique : ``head.json`` avance d'une
  révision, pointe sur le snapshot source et nomme ``restored_from``.
  L'ancien head reste référencé (``previous_snapshot_id``) et restaurable.
- Le GC est prudent par défaut : ``dry_run=True``, âge minimal, manifests
  récents conservés, et il refuse de tourner si une racine (head ou snapshot
  nommé) est illisible — on ne supprime jamais à l'aveugle.

Ce module ne connaît que des payloads opaques (``bytes`` ou JSON canonique) ;
les documents natifs des moteurs restent la responsabilité des adaptateurs.
Aucun secret ni chemin absolu n'est écrit dans les manifestes ou ``head.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Optional, Union

try:
    from .journal import JournalError, file_lock
except ImportError:  # module chargé par fichier / top-level (tests)
    try:
        from journal import JournalError, file_lock  # type: ignore
    except ImportError:
        import importlib.util as _ilu
        import sys as _sys
        _spec = _ilu.spec_from_file_location(
            "_yourcut_core_journal",
            Path(__file__).resolve().parent / "journal.py")
        _journal = _ilu.module_from_spec(_spec)
        _sys.modules.setdefault(_spec.name, _journal)
        _spec.loader.exec_module(_journal)
        JournalError, file_lock = _journal.JournalError, _journal.file_lock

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

__all__ = [
    "GcReport",
    "HeadInfo",
    "InvalidSnapshotName",
    "NoHead",
    "RevisionConflict",
    "SnapshotCorrupt",
    "SnapshotError",
    "SnapshotInfo",
    "SnapshotNameExists",
    "SnapshotNotFound",
    "SnapshotStore",
    "canonical_json",
    "content_hash",
]

SCHEMA_VERSION = 1
_HASH_PREFIX = "sha256:"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RESERVED_NAMES = {"head", "lock", "tmp", "named", "manifests", "blobs"}
_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{prefix}{i}" for prefix in ("com", "lpt") for i in range(1, 10)}
Payload = Union[bytes, bytearray, memoryview, Mapping[str, Any], list]


# --------------------------------------------------------------------------- #
# Erreurs typées (codes stables alignés sur t14-a §11)
# --------------------------------------------------------------------------- #
class SnapshotError(Exception):
    code = "snapshot_error"


class InvalidSnapshotName(SnapshotError, ValueError):
    code = "snapshot_name_invalid"


class SnapshotNotFound(SnapshotError):
    code = "snapshot_missing"


class SnapshotCorrupt(SnapshotError):
    code = "snapshot_corrupt"


class SnapshotNameExists(SnapshotError):
    code = "snapshot_name_exists"


class NoHead(SnapshotError):
    code = "snapshot_no_head"


class RevisionConflict(SnapshotError):
    code = "revision_conflict"

    def __init__(self, expected: int, current: int) -> None:
        super().__init__(
            f"révision attendue {expected}, révision courante {current} ; "
            "relire head et replanifier"
        )
        self.expected_revision = expected
        self.current_revision = current


# --------------------------------------------------------------------------- #
# Types publics
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class SnapshotInfo:
    snapshot_id: str  # "sha256:<hex>" du manifeste canonique
    name: Optional[str]
    payload_hash: str  # "sha256:<hex>" du payload
    payload_kind: str  # "bytes" | "json"
    size: int
    revision: Optional[int]  # révision du head au moment de la création
    parent_snapshot_id: Optional[str]
    metadata: Mapping[str, Any] = field(default_factory=dict)
    created_at: Optional[str] = None  # horodatage du pointeur nommé, si nommé


@dataclass(frozen=True)
class HeadInfo:
    revision: int
    snapshot_id: str
    payload_hash: str
    name: Optional[str]
    updated_at: str
    restored_from: Optional[str] = None
    previous_snapshot_id: Optional[str] = None


@dataclass(frozen=True)
class GcReport:
    dry_run: bool
    candidates: tuple  # chemins relatifs à history/, éligibles à suppression
    deleted: tuple  # effectivement supprimés (vide en dry-run)
    kept_referenced: int  # fichiers conservés car référencés par une racine
    skipped_young: int  # non référencés mais plus jeunes que l'âge minimal
    skipped_unknown: tuple  # illisibles/inconnus/liens : jamais supprimés


# --------------------------------------------------------------------------- #
# Utilitaires canoniques
# --------------------------------------------------------------------------- #
def canonical_json(obj: Any) -> bytes:
    """JSON canonique : mêmes octets pour le même contenu logique.

    Clés triées, séparateurs compacts, NaN/Infinity refusés. C'est la base
    du hash stable exigé par t14-b (concurrence §7).
    """
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def content_hash(data: bytes) -> str:
    return _HASH_PREFIX + hashlib.sha256(data).hexdigest()


def _hex_of(hash_value: str) -> str:
    hex_part = hash_value[len(_HASH_PREFIX):] if hash_value.startswith(_HASH_PREFIX) else hash_value
    if not _HEX64.match(hex_part):
        raise SnapshotCorrupt(f"hash malformé : {hash_value!r}")
    return hex_part


def _validate_name(name: str) -> str:
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise InvalidSnapshotName(
            f"nom de snapshot invalide : {name!r} "
            "(1-64 caractères [A-Za-z0-9._-], commence par alphanumérique)"
        )
    if ".." in name or name.endswith(".") or name.lower() in _RESERVED_NAMES \
            or name.split(".", 1)[0].lower() in _WINDOWS_RESERVED:
        raise InvalidSnapshotName(f"nom de snapshot réservé ou ambigu : {name!r}")
    return name


def _validate_json_exact(value, label: str) -> None:
    """JSON exact : sans cela json.dumps convertirait clés entières en
    chaînes et tuples en listes, et le manifeste relu divergerait de
    l'info retournée à la création. Refus typé, rien n'est écrit."""
    import math
    stack = [(value, 0)]
    while stack:
        node, depth = stack.pop()
        if depth > 64:
            raise SnapshotError(f"{label} trop profondément imbriqué")
        if node is None or isinstance(node, (bool, str)):
            if isinstance(node, str):
                try:
                    node.encode("utf-8")
                except UnicodeEncodeError:
                    raise SnapshotError(f"{label} : chaîne non UTF-8") from None
            continue
        if isinstance(node, int):
            continue
        if isinstance(node, float):
            if not math.isfinite(node):
                raise SnapshotError(f"{label} : nombre non fini")
            continue
        if isinstance(node, list):
            stack.extend((v, depth + 1) for v in node)
            continue
        if isinstance(node, dict):
            for key, item in node.items():
                if not isinstance(key, str):
                    raise SnapshotError(f"{label} : clé non-chaîne")
                stack.append((item, depth + 1))
            continue
        raise SnapshotError(
            f"{label} : type non-JSON exact {type(node).__name__}")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _fsync_dir(path: Path) -> None:
    """Fsync d'un dossier ; un échec E/S lève ``SnapshotError``.

    Certains stockages (Windows, cloud, carte SD) ne savent pas
    fsyncer un dossier : toléré par ``durability`` (l'atomicité du
    rename subsiste, la durabilité coupure non). Un vrai échec E/S
    après un replace ne doit en revanche jamais passer pour un
    commit durable.
    """
    try:
        durability.fsync_dir(path)
    except OSError as exc:
        raise SnapshotError(
            "fsync de dossier snapshot échoué : durabilité du "
            "commit non prouvée") from exc


def _fsync_chain(path: Path, stop: Path) -> None:
    """Fsync de ``path`` jusqu'à ``stop`` inclus (entrées des dossiers
    shards/intermédiaires), erreurs typées comme ``_fsync_dir``."""
    try:
        durability.fsync_chain(path, stop=stop)
    except OSError as exc:
        raise SnapshotError(
            "fsync de dossier snapshot échoué : durabilité du "
            "commit non prouvée") from exc


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
class SnapshotStore:
    """Snapshots d'un bundle projet. ``project_root`` est la racine du
    bundle ; tout vit sous ``<project_root>/history/`` (t14-a §5).
    """

    def __init__(
        self,
        project_root: Union[str, os.PathLike],
        *,
        clock: Callable[[], str] = _utc_now,
    ) -> None:
        if Path(project_root).is_symlink():
            raise SnapshotCorrupt("racine du projet symbolique refusée")
        self._project_root = Path(project_root)
        self._history = Path(project_root) / "history"
        self._blobs = self._history / "blobs" / "sha256"
        self._manifests = self._history / "snapshots" / "manifests" / "sha256"
        self._named = self._history / "snapshots" / "named"
        self._head_path = self._history / "head.json"
        self._lock_path = self._history / "lock"
        self._clock = clock
        self._mutex = threading.Lock()
        self._check_no_migration()
        self._ensure_internal_dirs()

    # -- chemins ---------------------------------------------------------- #
    def _blob_path(self, payload_hash: str) -> Path:
        hex_part = _hex_of(payload_hash)
        return self._blobs / hex_part[:2] / hex_part[2:]

    def _manifest_path(self, snapshot_id: str) -> Path:
        hex_part = _hex_of(snapshot_id)
        return self._manifests / hex_part[:2] / (hex_part[2:] + ".json")

    def _named_path(self, name: str) -> Path:
        return self._named / (_validate_name(name) + ".json")

    # -- dossiers internes : jamais de lien symbolique traversé ---------- #
    def _check_internal(self, path: Path) -> None:
        """Refuse tout composant symbolique entre history/ et ``path``."""
        try:
            rel = path.relative_to(self._history)
        except ValueError:
            raise SnapshotCorrupt("chemin hors history refusé") from None
        cursor = self._history
        for part in (".",) + rel.parts:
            if part != ".":
                cursor = cursor / part
            try:
                info = os.lstat(cursor)
            except FileNotFoundError:
                return  # absent : l'appelant décide (création ou NotFound)
            if stat.S_ISLNK(info.st_mode):
                raise SnapshotCorrupt(
                    f"composant symbolique refusé dans history : {part}")

    def _ensure_internal_dirs(self) -> None:
        if self._project_root.is_symlink():
            raise SnapshotCorrupt("racine du projet symbolique refusée")
        for directory in (self._history, self._history / "blobs",
                          self._blobs, self._history / "snapshots",
                          self._history / "snapshots" / "manifests",
                          self._manifests, self._named):
            self._check_internal(directory)
            try:
                durability.ensure_dir(directory)
            except OSError as exc:
                raise SnapshotCorrupt(
                    "dossier interne non créable durablement") from exc
            self._check_internal(directory)
            if not directory.is_dir():
                raise SnapshotCorrupt("dossier interne non régulier refusé")
        # Entrées history/ dans la racine et de la racine dans son
        # parent : sans cela un head pourtant fsyncé peut perdre tout
        # son sous-arbre à la coupure.
        _fsync_chain(self._history, self._project_root.parent)

    def _read_regular(self, path: Path) -> bytes:
        self._check_internal(path)
        try:
            fd = os.open(path, os.O_RDONLY
                         | getattr(os, "O_NOFOLLOW", 0)
                         | getattr(os, "O_NONBLOCK", 0))
        except FileNotFoundError:
            raise
        except OSError as exc:
            raise SnapshotCorrupt(f"fichier illisible : {path.name}") from exc
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise SnapshotCorrupt(f"fichier non régulier : {path.name}")
            chunks = []
            while True:
                chunk = os.read(fd, 1024 * 1024)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def _check_no_migration(self) -> None:
        """Écrire pendant l'échange de bundle d'une migration perdrait
        le snapshot dans l'ancien bundle (backup) : refus fail-closed."""
        name = self._project_root.absolute().name
        for suffix in (".migration.json", ".migration.lock"):
            sibling = self._project_root.parent / f".{name}{suffix}"
            if sibling.is_symlink() or sibling.exists():
                raise SnapshotCorrupt(
                    "migration du bundle en cours ou interrompue : "
                    "recover_bundle d'abord")

    # -- verrou ----------------------------------------------------------- #
    @contextmanager
    def _locked(self) -> Iterator[None]:
        """Mutex du processus + verrou fichier inter-processus (POSIX
        flock / Windows msvcrt via journal.file_lock) : un seul écrivain
        à la fois, head relu sous verrou (t14-a §9.1). Les lectures simples
        ne prennent pas le verrou : ``os.replace`` leur donne l'ancien ou le
        nouveau head, jamais un état partiel.
        """
        with self._mutex:
            self._check_no_migration()
            self._ensure_internal_dirs()
            try:
                with file_lock(self._lock_path):
                    yield
            except JournalError as exc:
                raise SnapshotCorrupt(f"verrou snapshot refusé : {exc}") from None

    # -- écriture atomique ------------------------------------------------- #
    def _atomic_write(self, path: Path, data: bytes) -> None:
        self._check_internal(path.parent)
        try:
            durability.ensure_dir(path.parent)
        except OSError as exc:
            raise SnapshotError(
                "dossier snapshot non créable durablement") from exc
        self._check_internal(path.parent)
        if path.is_symlink():
            raise SnapshotCorrupt(f"cible symbolique refusée : {path.name}")
        tmp = path.parent / f".{path.name}.tmp-{uuid.uuid4().hex}"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                durability.fsync_fd(handle.fileno())
            self._check_internal(path.parent)
            if path.is_symlink():
                raise SnapshotCorrupt(
                    f"cible symbolique refusée : {path.name}")
            os.replace(tmp, path)
        except BaseException:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise
        # Entrée publiée + entrées des dossiers shards jusqu'à
        # history/ : head ne doit jamais référencer un blob/manifeste
        # dont le dossier peut disparaître à la coupure.
        _fsync_chain(path.parent, self._history)

    def _write_blob(self, data: bytes) -> str:
        payload_hash = content_hash(data)
        path = self._blob_path(payload_hash)
        if path.is_symlink():
            raise SnapshotCorrupt("blob symbolique refusé")
        if path.is_file():
            if content_hash(self._read_regular(path)) == payload_hash:
                # Dédupliqué (mtime préservé pour le GC), mais head va
                # le référencer : confirmer l'entrée du blob et de
                # son shard avant le commit, même s'il préexistait
                # sans fsync (ancienne version, copie externe).
                _fsync_chain(path.parent, self._history)
                return payload_hash
            # Fichier présent mais corrompu à l'adresse du hash : on le
            # remplace atomiquement par le contenu prouvé.
        self._atomic_write(path, data)
        return payload_hash

    # -- payload ------------------------------------------------------------ #
    @staticmethod
    def _encode_payload(payload: Payload) -> tuple:
        if isinstance(payload, (bytes, bytearray, memoryview)):
            return bytes(payload), "bytes"
        if isinstance(payload, (Mapping, list)):
            _validate_json_exact(payload, "payload")
            return canonical_json(payload), "json"
        raise TypeError(
            "payload attendu : bytes ou objet/liste JSON, "
            f"reçu {type(payload).__name__}"
        )

    def _read_blob_verified(self, payload_hash: str) -> bytes:
        path = self._blob_path(payload_hash)
        if path.is_symlink():
            raise SnapshotCorrupt(f"blob symbolique refusé : {payload_hash}")
        if not path.is_file():
            raise SnapshotNotFound(f"blob absent pour {payload_hash}")
        data = self._read_regular(path)
        if content_hash(data) != payload_hash:
            raise SnapshotCorrupt(f"blob corrompu : contenu != {payload_hash}")
        return data

    # -- manifestes --------------------------------------------------------- #
    def _manifest_info(
        self,
        *,
        payload_hash: str,
        payload_kind: str,
        size: int,
        name: Optional[str],
        revision: Optional[int],
        parent_snapshot_id: Optional[str],
        metadata: Mapping[str, Any],
    ) -> SnapshotInfo:
        manifest = {
            "schema": SCHEMA_VERSION,
            "name": name,
            "payload_hash": payload_hash,
            "payload_kind": payload_kind,
            "size": size,
            "revision": revision,
            "parent_snapshot_id": parent_snapshot_id,
            "metadata": dict(metadata),
        }
        _validate_json_exact(dict(metadata), "metadata")
        raw = canonical_json(manifest)
        snapshot_id = content_hash(raw)
        return SnapshotInfo(
            snapshot_id=snapshot_id,
            name=name,
            payload_hash=payload_hash,
            payload_kind=payload_kind,
            size=size,
            revision=revision,
            parent_snapshot_id=parent_snapshot_id,
            metadata=dict(metadata),
        )

    def _write_manifest(self, info: SnapshotInfo) -> SnapshotInfo:
        manifest = {
            "schema": SCHEMA_VERSION,
            "name": info.name,
            "payload_hash": info.payload_hash,
            "payload_kind": info.payload_kind,
            "size": info.size,
            "revision": info.revision,
            "parent_snapshot_id": info.parent_snapshot_id,
            "metadata": dict(info.metadata),
        }
        raw = canonical_json(manifest)
        assert content_hash(raw) == info.snapshot_id
        path = self._manifest_path(info.snapshot_id)
        if path.is_symlink():
            raise SnapshotCorrupt("manifeste symbolique refusé")
        if path.is_file() and self._read_regular(path) == raw:
            _fsync_chain(path.parent, self._history)  # dédup, cf. blob
        else:
            self._atomic_write(path, raw)
        return info

    def _read_manifest(self, snapshot_id: str, *, name: Optional[str] = None,
                       created_at: Optional[str] = None) -> SnapshotInfo:
        path = self._manifest_path(snapshot_id)
        if path.is_symlink():
            raise SnapshotCorrupt(f"manifeste symbolique refusé : {snapshot_id}")
        if not path.is_file():
            raise SnapshotNotFound(f"manifeste absent pour {snapshot_id}")
        raw = self._read_regular(path)
        if content_hash(raw) != snapshot_id:
            raise SnapshotCorrupt(f"manifeste corrompu : contenu != {snapshot_id}")
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SnapshotCorrupt(f"manifeste illisible {snapshot_id} : {exc}") from exc
        if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA_VERSION:
            raise SnapshotCorrupt(f"manifeste de schéma inconnu : {snapshot_id}")
        if set(manifest) != {"schema", "name", "payload_hash",
                             "payload_kind", "size", "revision",
                             "parent_snapshot_id", "metadata"}:
            raise SnapshotCorrupt(f"manifeste champs invalides : {snapshot_id}")
        # Champs stricts : un manifeste auto-cohérent mais absurde
        # (kind inconnu, taille booléenne, parent malformé) est corrompu.
        payload_hash = manifest.get("payload_hash")
        parent = manifest.get("parent_snapshot_id")
        revision = manifest.get("revision")
        metadata = manifest.get("metadata")
        if not (isinstance(payload_hash, str)
                and payload_hash.startswith(_HASH_PREFIX)
                and _HEX64.match(payload_hash[len(_HASH_PREFIX):])):
            raise SnapshotCorrupt(f"manifeste payload_hash invalide {snapshot_id}")
        if manifest.get("payload_kind") not in ("bytes", "json"):
            raise SnapshotCorrupt(f"manifeste payload_kind invalide {snapshot_id}")
        if type(manifest.get("size")) is not int or manifest["size"] < 0:
            raise SnapshotCorrupt(f"manifeste size invalide {snapshot_id}")
        if revision is not None and (type(revision) is not int or revision < 1):
            raise SnapshotCorrupt(f"manifeste revision invalide {snapshot_id}")
        if parent is not None and not (
                isinstance(parent, str)
                and parent.startswith(_HASH_PREFIX)
                and _HEX64.match(parent[len(_HASH_PREFIX):])):
            raise SnapshotCorrupt(f"manifeste parent invalide {snapshot_id}")
        if not isinstance(metadata, dict):
            raise SnapshotCorrupt(f"manifeste metadata invalide {snapshot_id}")
        if manifest.get("name") is not None:
            try:
                _validate_name(manifest["name"])
            except InvalidSnapshotName:
                raise SnapshotCorrupt(
                    f"manifeste name invalide {snapshot_id}") from None
        return SnapshotInfo(
            snapshot_id=snapshot_id,
            name=name if name is not None else manifest.get("name"),
            payload_hash=payload_hash,
            payload_kind=manifest["payload_kind"],
            size=manifest["size"],
            revision=revision,
            parent_snapshot_id=parent,
            metadata=metadata,
            created_at=created_at,
        )

    # -- head --------------------------------------------------------------- #
    def head(self) -> Optional[HeadInfo]:
        """Head courant, ou ``None`` si aucun commit. Un head illisible lève
        ``SnapshotCorrupt`` : mode récupération, jamais d'écrasement aveugle.
        """
        if self._head_path.is_symlink():
            raise SnapshotCorrupt("head.json symbolique refusé")
        if not self._head_path.is_file():
            return None
        try:
            data = json.loads(self._read_regular(self._head_path).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SnapshotCorrupt(f"head.json illisible : {exc}") from exc
        if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION:
            raise SnapshotCorrupt("head.json de schéma inconnu")

        def _hash_or_none(value):
            return value is None or (
                isinstance(value, str)
                and value.startswith(_HASH_PREFIX)
                and _HEX64.match(value[len(_HASH_PREFIX):]))

        if type(data.get("revision")) is not int or data["revision"] < 1 \
                or not _hash_or_none(data.get("snapshot_id")) \
                or data.get("snapshot_id") is None \
                or not _hash_or_none(data.get("payload_hash")) \
                or data.get("payload_hash") is None \
                or not _hash_or_none(data.get("restored_from")) \
                or not _hash_or_none(data.get("previous_snapshot_id")) \
                or not isinstance(data.get("updated_at"), str):
            raise SnapshotCorrupt("head.json incomplet ou invalide")
        if data.get("name") is not None:
            try:
                _validate_name(data["name"])
            except InvalidSnapshotName:
                raise SnapshotCorrupt("head.json name invalide") from None
        return HeadInfo(
            revision=data["revision"],
            snapshot_id=data["snapshot_id"],
            payload_hash=data["payload_hash"],
            name=data.get("name"),
            updated_at=data["updated_at"],
            restored_from=data.get("restored_from"),
            previous_snapshot_id=data.get("previous_snapshot_id"),
        )

    def _write_head(self, info: HeadInfo) -> None:
        raw = canonical_json({
            "schema": SCHEMA_VERSION,
            "revision": info.revision,
            "snapshot_id": info.snapshot_id,
            "payload_hash": info.payload_hash,
            "name": info.name,
            "updated_at": info.updated_at,
            "restored_from": info.restored_from,
            "previous_snapshot_id": info.previous_snapshot_id,
        })
        self._atomic_write(self._head_path, raw)

    def _check_revision(self, expected: Optional[int], current: Optional[HeadInfo]) -> None:
        if expected is None:
            return
        current_revision = current.revision if current else 0
        if expected != current_revision:
            raise RevisionConflict(expected, current_revision)

    # -- pointeurs nommés --------------------------------------------------- #
    def _read_named_pointer(self, name: str) -> dict:
        path = self._named_path(name)
        if path.is_symlink():
            raise SnapshotCorrupt(f"pointeur nommé symbolique refusé : {name!r}")
        if not path.is_file():
            raise SnapshotNotFound(f"snapshot nommé introuvable : {name!r}")
        try:
            data = json.loads(self._read_regular(path).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SnapshotCorrupt(f"pointeur nommé illisible {name!r} : {exc}") from exc
        snapshot_id = data.get("snapshot_id") if isinstance(data, dict) else None
        if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION \
                or data.get("name") != name \
                or not (isinstance(snapshot_id, str)
                        and snapshot_id.startswith(_HASH_PREFIX)
                        and _HEX64.match(snapshot_id[len(_HASH_PREFIX):])):
            raise SnapshotCorrupt(f"pointeur nommé invalide : {name!r}")
        return data

    def _write_named_pointer(self, info: SnapshotInfo) -> None:
        raw = canonical_json({
            "schema": SCHEMA_VERSION,
            "name": info.name,
            "snapshot_id": info.snapshot_id,
            "payload_hash": info.payload_hash,
            "created_at": self._clock(),
        })
        self._atomic_write(self._named_path(info.name), raw)  # type: ignore[arg-type]

    def _sweep_stale_tmps_locked(self) -> None:
        """Temporaires d'écriture atomique orphelins d'un crash (kill -9
        entre écriture du temp et ``os.replace``). À n'appeler que sous
        le verrou snapshot : tout écrivain le tient pendant son écriture,
        un temp présent est donc orphelin. Hors GC : un ``gc(dry_run)``
        ne doit rien supprimer. Sans balayage, N crashs accumulent N
        temporaires (le GC ne passe qu'après sa fenêtre de grâce)."""
        swept_dirs = set()
        for current, dirs, files in os.walk(self._history):
            dirs[:] = [d for d in dirs
                       if not (Path(current) / d).is_symlink()]
            for name in files:
                if name.startswith(".") and ".tmp-" in name:
                    path = Path(current) / name
                    if not path.is_symlink() and path.is_file():
                        try:
                            path.unlink()
                            swept_dirs.add(path.parent)
                        except OSError:
                            pass
        for directory in swept_dirs:
            # Au mieux : un temporaire ressuscité sera rebalayé.
            try:
                durability.fsync_dir(directory)
            except OSError:
                pass

    def _head_named_info(self, name: Optional[str] = None):
        """Info du snapshot nommé porté par head, ou ``None``.

        Crash entre l'écriture de head (point de commit) et celle du
        pointeur nommé : head nomme un snapshot dont le pointeur
        n'existe pas encore. Le manifeste, écrit avant head, prouve le
        contenu ; le nom reste donc lisible/restaurable sans réécrire
        pendant une lecture."""
        try:
            head = self.head()
        except SnapshotError:
            return None
        if head is None or head.name is None \
                or (name is not None and head.name != name):
            return None
        try:
            info = self._read_manifest(head.snapshot_id, name=head.name)
        except SnapshotError:
            return None
        if info.payload_hash != head.payload_hash:
            return None
        return info

    def _reconcile_head_named_pointer_locked(self) -> None:
        """Persiste le pointeur nommé manquant après un crash post-head.

        Seulement si le pointeur est absent : un pointeur existant
        (repointé explicitement depuis) n'est jamais écrasé, un pointeur
        corrompu reste fail-closed. À appeler sous le verrou."""
        info = self._head_named_info()
        if info is None:
            return
        try:
            self._read_named_pointer(info.name)  # type: ignore[arg-type]
        except SnapshotNotFound:
            self._write_named_pointer(info)
        except SnapshotError:
            pass

    def _check_name_case_collision(self, name: str) -> None:
        """``Base`` et ``base`` sont le même fichier sur Windows/macOS :
        créer le second repointerait le premier en silence là-bas."""
        if not self._named.is_dir():
            return
        for path in self._named.glob("*.json"):
            existing = path.name[: -len(".json")]
            if existing != name and existing.casefold() == name.casefold():
                raise SnapshotNameExists(
                    f"le snapshot {existing!r} existe déjà (casse "
                    "différente, même fichier sur Windows/macOS)")

    def _resolve(self, name_or_id: str) -> SnapshotInfo:
        if isinstance(name_or_id, str) and (
            name_or_id.startswith(_HASH_PREFIX) or _HEX64.match(name_or_id)
        ):
            snapshot_id = name_or_id if name_or_id.startswith(_HASH_PREFIX) \
                else _HASH_PREFIX + name_or_id
            return self._read_manifest(snapshot_id)
        try:
            pointer = self._read_named_pointer(name_or_id)
        except SnapshotNotFound:
            # Crash après head, avant pointeur : head fait foi.
            info = self._head_named_info(name_or_id)
            if info is not None:
                return info
            raise
        return self._read_manifest(
            pointer["snapshot_id"], name=name_or_id,
            created_at=pointer.get("created_at"),
        )

    # ------------------------------------------------------------------ #
    # API publique
    # ------------------------------------------------------------------ #
    def commit(
        self,
        payload: Payload,
        *,
        name: Optional[str] = None,
        metadata: Optional[Mapping[str, Any]] = None,
        expected_revision: Optional[int] = None,
    ) -> HeadInfo:
        """Nouvel état : blob + manifeste (+ pointeur nommé), puis head
        atomique en révision+1. ``expected_revision`` refuse l'écriture sur
        une base périmée (concurrence humain/IA, t14-b §5).
        """
        if name is not None:
            _validate_name(name)
        data, kind = self._encode_payload(payload)
        with self._locked():
            self._sweep_stale_tmps_locked()
            self._reconcile_head_named_pointer_locked()
            if name is not None:
                self._check_name_case_collision(name)
            current = self.head()
            self._check_revision(expected_revision, current)
            revision = (current.revision if current else 0) + 1
            payload_hash = content_hash(data)
            info = self._manifest_info(
                payload_hash=payload_hash, payload_kind=kind, size=len(data),
                name=name, revision=revision,
                parent_snapshot_id=current.snapshot_id if current else None,
                metadata=metadata or {},
            )
            if name is not None:
                # Même règle que create_snapshot : un nom existant pointant
                # ailleurs n'est jamais repointé en silence par un commit.
                try:
                    existing = self._read_named_pointer(name)
                except SnapshotNotFound:
                    existing = None
                if existing is not None \
                        and existing.get("payload_hash") != payload_hash:
                    raise SnapshotNameExists(
                        f"le snapshot {name!r} existe déjà avec un autre "
                        "contenu ; commit refusé, head inchangé")
            self._write_blob(data)
            info = self._write_manifest(info)
            head = HeadInfo(
                revision=revision, snapshot_id=info.snapshot_id,
                payload_hash=payload_hash, name=name, updated_at=self._clock(),
                previous_snapshot_id=current.snapshot_id if current else None,
            )
            # head d'abord : c'est le point de commit. Le pointeur nommé
            # ne bouge qu'après, un crash avant head ne repointage rien.
            self._write_head(head)
            if name is not None and (
                    existing is None
                    or existing["snapshot_id"] != info.snapshot_id):
                self._write_named_pointer(info)
            return head

    def create_snapshot(
        self,
        name: str,
        payload: Optional[Payload] = None,
        *,
        metadata: Optional[Mapping[str, Any]] = None,
        overwrite: bool = False,
    ) -> SnapshotInfo:
        """Snapshot nommé sans déplacer head. Sans ``payload``, photographie
        le head courant (snapshot pré-lot de t14-b). Un nom existant pointant
        un autre contenu est refusé sauf ``overwrite=True`` explicite ; le
        même contenu est idempotent.
        """
        _validate_name(name)
        with self._locked():
            self._sweep_stale_tmps_locked()
            self._reconcile_head_named_pointer_locked()
            self._check_name_case_collision(name)
            current = self.head()
            if payload is None:
                if current is None:
                    raise NoHead("aucun head à photographier : commit d'abord")
                data = self._read_blob_verified(current.payload_hash)
                source = self._read_manifest(current.snapshot_id)
                kind = source.payload_kind
                revision = current.revision
                parent = current.snapshot_id
            else:
                data, kind = self._encode_payload(payload)
                revision = current.revision if current else None
                parent = current.snapshot_id if current else None
            info = self._manifest_info(
                payload_hash=content_hash(data), payload_kind=kind,
                size=len(data), name=name, revision=revision,
                parent_snapshot_id=parent, metadata=metadata or {},
            )
            try:
                existing = self._read_named_pointer(name)
            except SnapshotNotFound:
                existing = None
            if existing is not None and existing["snapshot_id"] != info.snapshot_id \
                    and not overwrite:
                raise SnapshotNameExists(
                    f"le snapshot {name!r} existe déjà avec un autre contenu ; "
                    "overwrite=True pour le repointer (l'ancien reste adressable)"
                )
            self._write_blob(data)
            self._write_manifest(info)
            if existing is None or existing["snapshot_id"] != info.snapshot_id:
                self._write_named_pointer(info)
            return self._resolve(name)

    def get_snapshot(self, name_or_id: str) -> SnapshotInfo:
        return self._resolve(name_or_id)

    def list_snapshots(self) -> list:
        """Snapshots nommés, triés par nom. Un pointeur corrompu lève :
        mieux vaut un rapport explicite qu'une liste silencieusement fausse.
        """
        infos = []
        for path in sorted(self._named.glob("*.json")):
            if path.is_symlink():
                raise SnapshotCorrupt(f"pointeur nommé est un lien : {path.name}")
            infos.append(self._resolve(path.name[: -len(".json")]))
        head_info = self._head_named_info()
        if head_info is not None and all(
                info.name != head_info.name for info in infos):
            infos.append(head_info)  # pointeur perdu dans un crash post-head
            infos.sort(key=lambda info: info.name or "")
        return infos

    def read_payload(self, name_or_id: Optional[str] = None) -> bytes:
        """Octets vérifiés du snapshot demandé, ou du head par défaut."""
        if name_or_id is None:
            current = self.head()
            if current is None:
                raise NoHead("aucun head : rien à lire")
            return self._read_blob_verified(current.payload_hash)
        return self._read_blob_verified(self._resolve(name_or_id).payload_hash)

    def read_json(self, name_or_id: Optional[str] = None) -> Any:
        return json.loads(self.read_payload(name_or_id).decode("utf-8"))

    def restore(
        self,
        name_or_id: str,
        *,
        expected_revision: Optional[int] = None,
    ) -> HeadInfo:
        """Restauration = nouvelle révision (t14-a invariant 8).

        Le payload source est vérifié par hash avant de bouger head ; head
        avance de 1 même si le contenu restauré égale le contenu courant,
        et l'ancien état reste restaurable via ``previous_snapshot_id``.
        """
        with self._locked():
            self._sweep_stale_tmps_locked()
            self._reconcile_head_named_pointer_locked()
            current = self.head()
            self._check_revision(expected_revision, current)
            info = self._resolve(name_or_id)
            self._read_blob_verified(info.payload_hash)  # refuse si corrompu
            head = HeadInfo(
                revision=(current.revision if current else 0) + 1,
                snapshot_id=info.snapshot_id,
                payload_hash=info.payload_hash,
                name=info.name,
                updated_at=self._clock(),
                restored_from=info.snapshot_id,
                previous_snapshot_id=current.snapshot_id if current else None,
            )
            self._write_head(head)
            return head

    def verify(self, name_or_id: Optional[str] = None) -> SnapshotInfo:
        """Vérifie manifeste + payload (head par défaut) et renvoie l'info."""
        if name_or_id is None:
            current = self.head()
            if current is None:
                raise NoHead("aucun head à vérifier")
            info = self._read_manifest(current.snapshot_id, name=current.name)
        else:
            info = self._resolve(name_or_id)
        data = self._read_blob_verified(info.payload_hash)
        if len(data) != info.size:
            raise SnapshotCorrupt(
                f"taille incohérente pour {info.snapshot_id} : "
                f"{len(data)} != {info.size}"
            )
        return info

    # -- GC prudent -------------------------------------------------------- #
    def gc(
        self,
        *,
        dry_run: bool = True,
        min_age_seconds: float = 7 * 24 * 3600,
        keep_recent: int = 20,
        now: Optional[float] = None,
    ) -> GcReport:
        """Collecte les blobs/manifestes non référencés, prudemment.

        Racines jamais collectées : head, snapshots nommés, et les
        ``keep_recent`` manifestes les plus récents. Un fichier plus jeune
        que ``min_age_seconds`` n'est jamais supprimé (fenêtre de grâce pour
        un commit en cours dans un autre processus). Fichiers inconnus,
        illisibles ou liens symboliques : conservés et rapportés. Si une
        racine est corrompue/absente, le GC refuse de tourner.
        """
        if min_age_seconds < 0 or keep_recent < 0:
            raise ValueError("min_age_seconds et keep_recent doivent être >= 0")
        cutoff = (time.time() if now is None else now) - min_age_seconds
        with self._locked():
            root_manifests: set = set()
            root_payloads: set = set()

            current = self.head()  # corrompu -> SnapshotCorrupt, GC refusé
            if current is not None:
                info = self._read_manifest(current.snapshot_id)  # absent -> refus
                self._read_blob_verified(info.payload_hash)
                root_manifests.add(info.snapshot_id)
                root_payloads.add(info.payload_hash)
                if current.previous_snapshot_id:
                    root_manifests.add(current.previous_snapshot_id)
            for named in self.list_snapshots():  # corrompu -> refus
                self._read_blob_verified(named.payload_hash)
                root_manifests.add(named.snapshot_id)
                root_payloads.add(named.payload_hash)

            # Inventaire des manifestes valides ; les illisibles sont gardés.
            skipped_unknown: list = []
            candidates: list = []
            kept_referenced = 0
            skipped_young = 0
            manifests: list = []  # (snapshot_id, payload_hash, path, mtime)
            for path in self._scan_hash_files(self._manifests, ".json"):
                if self._is_stale_tmp(path):
                    skipped_young += self._classify_tmp(
                        path, cutoff, candidates, skipped_unknown)
                    continue
                rel = self._rel(path)
                snapshot_id = self._id_from_path(path, ".json")
                if snapshot_id is None or path.is_symlink():
                    skipped_unknown.append(rel)
                    continue
                try:
                    info = self._read_manifest(snapshot_id)
                except SnapshotError:
                    skipped_unknown.append(rel)
                    continue
                manifests.append((snapshot_id, info.payload_hash, path,
                                  path.stat().st_mtime))
            for snapshot_id, payload_hash, _path, _mtime in sorted(
                manifests, key=lambda item: (-item[3], item[0])
            )[:keep_recent]:
                root_manifests.add(snapshot_id)
                root_payloads.add(payload_hash)
            # Chaîne des parents des racines : restaurer un ancêtre par id
            # doit rester possible, le GC ne casse pas l'historique.
            by_id = {sid: (ph, path, mtime)
                     for sid, ph, path, mtime in manifests}
            queue = list(root_manifests)
            while queue:
                sid = queue.pop()
                if sid not in by_id:
                    continue
                root_payloads.add(by_id[sid][0])
                try:
                    parent = self._read_manifest(sid).parent_snapshot_id
                except SnapshotError:
                    parent = None
                if parent and parent not in root_manifests:
                    root_manifests.add(parent)
                    queue.append(parent)

            young_payloads: set = set()
            for snapshot_id, payload_hash, path, mtime in manifests:
                if snapshot_id in root_manifests:
                    kept_referenced += 1
                elif mtime > cutoff:
                    skipped_young += 1
                    # Manifeste jeune conservé : son blob (souvent vieux,
                    # dédup préserve le mtime) ne doit pas être collecté
                    # sous lui, sinon manifeste pendant illisible.
                    young_payloads.add(payload_hash)
                else:
                    candidates.append(path)

            for path in self._scan_hash_files(self._blobs, ""):
                if self._is_stale_tmp(path):
                    skipped_young += self._classify_tmp(
                        path, cutoff, candidates, skipped_unknown)
                    continue
                rel = self._rel(path)
                payload_hash = self._id_from_path(path, "")
                if payload_hash is None or path.is_symlink():
                    skipped_unknown.append(rel)
                    continue
                if payload_hash in root_payloads:
                    kept_referenced += 1
                elif payload_hash in young_payloads:
                    skipped_young += 1
                elif path.stat().st_mtime > cutoff:
                    skipped_young += 1
                else:
                    candidates.append(path)

            # Temporaires d'écriture atomique abandonnés (crash), même grâce.
            for directory in (self._history, self._named):
                for path in directory.glob(".*.tmp-*"):
                    if path.is_symlink() or not path.is_file():
                        skipped_unknown.append(self._rel(path))
                    elif path.stat().st_mtime > cutoff:
                        skipped_young += 1
                    else:
                        candidates.append(path)

            candidate_rels = tuple(sorted(self._rel(p) for p in candidates))
            deleted: list = []
            if not dry_run:
                for path in candidates:
                    try:
                        path.unlink()
                    except FileNotFoundError:
                        continue
                    deleted.append(self._rel(path))
                    _fsync_dir(path.parent)
            return GcReport(
                dry_run=dry_run,
                candidates=candidate_rels,
                deleted=tuple(sorted(deleted)),
                kept_referenced=kept_referenced,
                skipped_young=skipped_young,
                skipped_unknown=tuple(sorted(skipped_unknown)),
            )

    # -- helpers GC ---------------------------------------------------------- #
    @staticmethod
    def _is_stale_tmp(path: Path) -> bool:
        return path.name.startswith(".") and ".tmp-" in path.name

    def _classify_tmp(self, path, cutoff, candidates, skipped_unknown) -> int:
        """1 si temporaire jeune conservé, 0 sinon (candidat ou inconnu)."""
        if path.is_symlink() or not path.is_file():
            skipped_unknown.append(self._rel(path))
            return 0
        if path.stat().st_mtime > cutoff:
            return 1
        candidates.append(path)
        return 0

    def _rel(self, path: Path) -> str:
        return path.relative_to(self._history).as_posix()

    @staticmethod
    def _scan_hash_files(root: Path, suffix: str) -> list:
        found = []
        if not root.is_dir():
            return found
        for shard in sorted(root.iterdir()):
            if shard.is_symlink() or not shard.is_dir():
                if shard.is_file() or shard.is_symlink():
                    found.append(shard)
                continue
            for path in sorted(shard.iterdir()):
                if path.is_file() or path.is_symlink():
                    found.append(path)
        return found

    @staticmethod
    def _id_from_path(path: Path, suffix: str) -> Optional[str]:
        name = path.name[: -len(suffix)] if suffix else path.name
        hex_part = path.parent.name + name
        if len(path.parent.name) == 2 and _HEX64.match(hex_part):
            return _HASH_PREFIX + hex_part
        return None
