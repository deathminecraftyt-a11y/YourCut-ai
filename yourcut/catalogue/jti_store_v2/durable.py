"""Durabilité fichier du magasin ``jti`` v2 (prototype, non câblé).

Modèle production du §3 du prototype v1, réellement exercé ici sur
fichier temporaire par les tests :

- **écriture atomique + fsync** : fichier temporaire dans le même
  répertoire (``0o600``), ``fsync`` du fichier, ``os.replace``,
  ``fsync`` du répertoire — la consommation n'est acquittée qu'après
  durabilité, donc un crash après ``consume()`` ne rouvre pas le rejeu.
- **verrou inter-processus** : ``flock`` exclusif sur ``<fichier>.lock``
  pendant relecture → mutation → écriture. Chaque mutation **relit**
  l'instantané du disque sous verrou : deux processus ne peuvent pas
  consommer le même ``jti`` (prouvé par test multi-processus), et une
  révocation posée par l'autre processus est vue.
- **premier démarrage explicite** (F2) : ``create()`` refuse si le
  fichier existe, ``open()`` refuse s'il est absent
  (``jti_store_missing``) — jamais de magasin vide silencieux après
  effacement. Combiné au MAC (``store.py``), effacer ou forger
  l'instantané ferme le chemin au lieu d'ouvrir le rejeu.
- **fail-closed** : lien symbolique, permissions > ``0o600``,
  propriétaire différent, fichier trop gros, MAC invalide : refus
  typé, fichier laissé intact.
- Un refus métier qui a purgé des expirés persiste quand même la purge
  (génération avancée) avant de lever : l'état disque reste la vérité.
- Si l'écriture échoue après ``os.replace`` (fsync répertoire), le
  ``jti`` peut être brûlé sur disque alors que l'appelant voit une
  erreur ``jti_store_io`` : direction sûre (fail-closed), nouvelle
  approbation requise, jamais de rejeu.

Limites assumées : POSIX uniquement (``fcntl``/``flock``/permissions),
rollback vers un ancien instantané authentique indétectable sans ancre
externe (``min_generation``), pas de rotation de clé, répertoire
parent supposé de confiance (qui peut écrire le répertoire peut
supprimer le fichier — détecté par ``jti_store_missing``, pas empêché).
"""
from __future__ import annotations

import fcntl
import os
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, TypeVar

from .store import (
    DEFAULT_MAX_RECORDS, DEFAULT_MAX_SESSION_REVOKE_SECONDS, JtiError,
    JtiStoreV2, _MAX_SNAPSHOT_BYTES, _check_key, _err,
)

T = TypeVar("T")


class DurableJtiStore:
    """Magasin ``jti`` v2 sur fichier, clé injectée, aucun secret réel."""

    def __init__(self, path: Path, key: bytes, *, max_records: int,
                 max_session_revoke_seconds: int,
                 min_generation: Optional[int]) -> None:
        self._path = path
        self._key = key
        self._max_records = max_records
        self._max_session_revoke = max_session_revoke_seconds
        self._min_generation = min_generation
        self._thread_lock = threading.Lock()
        self._cache: Optional[JtiStoreV2] = None

    # -- construction : création explicite vs ouverture fail-closed ---------

    @classmethod
    def create(cls, path: Any, key: Any, *,
               max_records: int = DEFAULT_MAX_RECORDS,
               max_session_revoke_seconds: int =
               DEFAULT_MAX_SESSION_REVOKE_SECONDS) -> "DurableJtiStore":
        """Premier démarrage : crée un magasin vide authentifié.

        Refuse si le fichier (ou un lien) existe déjà : réinitialiser
        un magasin existant rouvrirait le rejeu, ce n'est jamais un
        effet de bord silencieux.
        """
        store = cls._prepare(path, key, max_records,
                             max_session_revoke_seconds, None)
        with store._locked():
            if os.path.lexists(store._path):
                raise _err("jti_store_exists",
                           "magasin déjà présent : création refusée")
            fresh = JtiStoreV2(
                store._key, max_records=store._max_records,
                max_session_revoke_seconds=store._max_session_revoke)
            store._persist_locked(fresh, create_only=True)
            store._cache = fresh
        return store

    @classmethod
    def open(cls, path: Any, key: Any, *,
             max_records: int = DEFAULT_MAX_RECORDS,
             max_session_revoke_seconds: int =
             DEFAULT_MAX_SESSION_REVOKE_SECONDS,
             min_generation: Any = None) -> "DurableJtiStore":
        """Ouvre un magasin existant ; absent/corrompu = refus typé."""
        store = cls._prepare(path, key, max_records,
                             max_session_revoke_seconds, min_generation)
        with store._locked():
            store._cache = store._reload_locked()
        return store

    @classmethod
    def _prepare(cls, path: Any, key: Any, max_records: int,
                 max_session_revoke_seconds: int,
                 min_generation: Any) -> "DurableJtiStore":
        key = _check_key(key)
        if not isinstance(path, (str, os.PathLike)):
            raise _err("invalid_argument", "chemin de magasin invalide")
        path = Path(path)
        if not path.parent.is_dir():
            raise _err("jti_store_io",
                       "répertoire parent du magasin absent")
        # Valide aussi les limites via le constructeur du magasin pur.
        JtiStoreV2(key, max_records=max_records,
                   max_session_revoke_seconds=max_session_revoke_seconds)
        if min_generation is not None and (
                isinstance(min_generation, bool)
                or not isinstance(min_generation, int)
                or min_generation < 0):
            raise _err("invalid_argument", "min_generation invalide")
        return cls(path, key, max_records=max_records,
                   max_session_revoke_seconds=max_session_revoke_seconds,
                   min_generation=min_generation)

    def __repr__(self) -> str:
        generation = self._cache.generation if self._cache else None
        return (f"DurableJtiStore(path={self._path.name!r}, "
                f"generation={generation})")

    @property
    def path(self) -> Path:
        return self._path

    @property
    def generation(self) -> int:
        with self._thread_lock, self._locked():
            self._cache = self._reload_locked()
            return self._cache.generation

    def binding_fingerprint(self, **kw: Any) -> str:
        with self._thread_lock:
            assert self._cache is not None
            return self._cache.binding_fingerprint(**kw)

    def to_json(self) -> str:
        """Instantané courant relu du disque (authentifié, sans secret)."""
        with self._thread_lock, self._locked():
            self._cache = self._reload_locked()
            return self._cache.to_json()

    # -- opérations métier : relecture sous verrou, puis persistance --------

    def consume(self, *args: Any, **kw: Any):
        return self._mutate(lambda s: s.consume(*args, **kw))

    def revoke(self, *args: Any, **kw: Any):
        return self._mutate(lambda s: s.revoke(*args, **kw))

    def revoke_session(self, *args: Any, **kw: Any):
        return self._mutate(lambda s: s.revoke_session(*args, **kw))

    def purge(self, now: Any) -> int:
        return self._mutate(lambda s: s.purge(now))

    def verify_consumed(self, *args: Any, **kw: Any):
        """Relecture systématique : une révocation posée par un autre
        processus est vue, un fichier altéré ferme le chemin."""
        with self._thread_lock, self._locked():
            self._cache = self._reload_locked()
            return self._cache.verify_consumed(*args, **kw)

    def _mutate(self, fn: Callable[[JtiStoreV2], T]) -> T:
        with self._thread_lock, self._locked():
            fresh = self._reload_locked()
            generation_before = fresh.generation
            try:
                result = fn(fresh)
            except JtiError:
                # Purge éventuelle déjà appliquée : la persister pour
                # que le disque reste la vérité, puis refuser.
                if fresh.generation != generation_before:
                    self._persist_locked(fresh)
                    self._cache = fresh
                raise
            if fresh.generation != generation_before:
                # Acquittement seulement après écriture durable.
                self._persist_locked(fresh)
            self._cache = fresh
            return result

    # -- verrou inter-processus ----------------------------------------------

    @contextmanager
    def _locked(self) -> Iterator[None]:
        lock_path = self._path.with_name(self._path.name + ".lock")
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(lock_path, flags, 0o600)
        except OSError:
            raise _err("jti_store_io",
                       "verrou du magasin inaccessible") from None
        try:
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    # -- lecture stricte / écriture atomique ----------------------------------

    def _reload_locked(self) -> JtiStoreV2:
        if os.path.islink(self._path):
            raise _err("jti_store_integrity",
                       "magasin en lien symbolique : refus")
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(self._path, flags)
        except FileNotFoundError:
            raise _err("jti_store_missing",
                       "magasin absent : jamais de repartie à vide "
                       "silencieuse") from None
        except OSError:
            raise _err("jti_store_io",
                       "magasin illisible") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise _err("jti_store_integrity",
                           "magasin non régulier : refus")
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise _err("jti_store_permissions",
                           "permissions du magasin trop larges "
                           "(0o600 requis)")
            if hasattr(os, "getuid") and info.st_uid != os.getuid():
                raise _err("jti_store_permissions",
                           "propriétaire du magasin inattendu")
            if info.st_size > _MAX_SNAPSHOT_BYTES:
                raise _err("jti_store_corrupt", "magasin trop gros")
            chunks = []
            remaining = _MAX_SNAPSHOT_BYTES + 1
            while remaining > 0:
                chunk = os.read(fd, min(65536, remaining))
                if not chunk:
                    break
                chunks.append(chunk)
                remaining -= len(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(fd)
        if len(raw) > _MAX_SNAPSHOT_BYTES:
            raise _err("jti_store_corrupt", "magasin trop gros")
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise _err("jti_store_corrupt",
                       "magasin non UTF-8") from None
        return JtiStoreV2.from_json(
            text, key=self._key, max_records=self._max_records,
            max_session_revoke_seconds=self._max_session_revoke,
            min_generation=self._min_generation)

    def _persist_locked(self, store: JtiStoreV2, *,
                        create_only: bool = False) -> None:
        data = store.to_json().encode("utf-8")
        directory = self._path.parent
        fd, tmp_name = tempfile.mkstemp(
            dir=directory, prefix=f".{self._path.name}.", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            if create_only:
                try:
                    os.link(tmp_path, self._path)  # échoue si existe
                except FileExistsError:
                    raise _err("jti_store_exists",
                               "magasin déjà présent : création "
                               "refusée") from None
                os.unlink(tmp_path)
            else:
                os.replace(tmp_path, self._path)
            self._fsync_dir(directory)
        except JtiError:
            raise
        except OSError:
            raise _err("jti_store_io",
                       "écriture durable du magasin échouée") from None
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass  # déjà remplacé/liée : rien à nettoyer

    @staticmethod
    def _fsync_dir(directory: Path) -> None:
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
