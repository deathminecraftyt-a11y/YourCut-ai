"""Prototype CAS durable d'approbation — simulation, non câblé.

Comble le trou laissé par ``approval_resolver_sim`` : son
``SimulatedExecutor`` tient relecture + revalidation + effet sous un
verrou **intra-processus** seulement. Ici, la même chaîne est tenue
sous ``flock`` **inter-processus** sur un fichier temporaire, avec
révision d'état durable — le contrat que le lot d'intégration devra
reprendre côté produit (cf. ``docs/catalogue/approval-cas-sim.md``).

Modèle (repris de ``jti_store_v2/durable.py`` et de la transition CAS
de ``jobs_idempotence_v2``) :

- **État durable authentifié** : instantané JSON canonique (clés
  triées, séparateurs ``(",", ":")``, ``ensure_ascii=False``,
  ``allow_nan=False``) + MAC HMAC-SHA256 sous clé injectée (≥ 32
  octets, sous-clés séparées MAC/``key_id``, clé jamais sérialisée).
  Écriture atomique (temporaire même répertoire ``0o600``, fsync,
  ``os.replace``, fsync répertoire). ``create()`` explicite refuse
  l'existant, ``open()`` refuse l'absent : jamais de repartie à vide
  silencieuse qui rouvrirait l'exécution.
- **Révision CAS** : ``revision`` avance à chaque mutation d'état ou
  de scopes accordés ; ``generation`` avance à chaque écriture
  persistée (ancre anti-rollback si l'appelant la conserve ailleurs,
  ``min_generation``). ``prepare()`` résout la décision sur
  l'instantané relu sous verrou et la lie à la révision courante.
- **Revalidation + effet atomiques** : ``execute()`` prend le verrou
  inter-processus, **relit le disque**, puis dans le même verrou :
  anti-rejeu (hash liant déjà exécuté), revalidation complète du
  résolveur (scope révoqué, niveau réévalué, hash changé = refus),
  égalité de révision CAS, effet de l'appelant, enregistrement de
  l'exécution persisté avant de relâcher le verrou. Aucun autre
  processus ne peut s'intercaler entre revalidation et effet, et la
  même décision ne s'exécute qu'une fois, même après redémarrage.
- **Fail-closed** : lien symbolique, permissions > ``0o600``,
  propriétaire différent, MAC invalide, clés JSON dupliquées, types
  incohérents, capacité d'exécutions pleine (jamais d'éviction, qui
  rouvrirait le rejeu) : refus typé, fichier intact, effet non lancé.

Limites assumées (simulation) : POSIX uniquement ; l'effet est un
callable de l'appelant exécuté sous verrou — un crash entre l'effet
réel et le fsync laisse une fenêtre d'incertitude, d'où la clé
d'idempotence (le hash liant) passée à l'effet, comme le
``send_uncertain`` des jobs ; rollback vers un ancien instantané
authentique indétectable sans ``min_generation`` ; qui peut écrire le
répertoire peut supprimer le fichier (détecté, pas empêché).
L'exécution simulée ne vaut pas approbation : aucun mint, aucune
preuve signée, ``approved`` reste faux. Aucun import produit
(``yourcut.mcp``/``yourcut.core``), aucun câblage.
"""
from __future__ import annotations

import copy
import fcntl
import hashlib
import hmac
import json
import math
import os
import re
import stat
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from yourcut.catalogue.approval_resolver_sim.resolver import (
    CallDecision, ResolverRefusal, revalidate_before_execute, resolve_call,
)
from yourcut.catalogue.approval_scopes.inscription import (
    SCOPE_FULL, SCOPE_READ, SCOPE_WRITE,
)

CAS_SIM_VERSION = "approval-cas-sim/1"
DEFAULT_MAX_EXECUTIONS = 10_000

_GRANTABLE_SCOPES = frozenset({SCOPE_READ, SCOPE_WRITE, SCOPE_FULL})
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_SNAPSHOT_BYTES = 1_048_576
_MAX_STATE_BYTES = 65_536
_SNAPSHOT_KEYS = frozenset({
    "version", "key_id", "generation", "revision", "state",
    "granted_scopes", "executions", "mac",
})
_EXECUTION_KEYS = frozenset({
    "tool", "approval_level", "revision", "generation", "effect_result",
})


class CasRefusal(Exception):
    """Refus fail-closed codé ; ``static_ceiling`` repris du résolveur."""

    def __init__(self, code: str, *, static_ceiling: str | None = None):
        super().__init__(code)
        self.code = code
        self.static_ceiling = static_ceiling


def _refuse(code: str, **kw: Any) -> CasRefusal:
    return CasRefusal(code, **kw)


@dataclass(frozen=True)
class PreparedApproval:
    """Décision dry-run liée à la révision durable au moment du prepare."""

    decision: CallDecision
    store_revision: int

    @property
    def approved(self) -> bool:
        return False  # simulation : préparer n'approuve rien


@dataclass(frozen=True)
class ExecutionReceipt:
    """Trace d'une exécution simulée unique, persistée avant acquittement."""

    binding_hash: str
    tool: str
    approval_level: str
    revision: int
    generation: int
    effect_result: Any = None

    @property
    def idempotency_key(self) -> str:
        return self.binding_hash

    @property
    def approved(self) -> bool:
        return False  # aucune preuve d'approbation n'est émise ici

    @property
    def simulated(self) -> bool:
        return True


@dataclass(frozen=True)
class CasSnapshot:
    revision: int
    generation: int
    state: dict
    granted_scopes: frozenset
    executed_count: int


# -- validation / sérialisation canonique ------------------------------------


def _check_key(key: Any) -> bytes:
    if not isinstance(key, (bytes, bytearray)) or len(key) < 32:
        raise _refuse("invalid_argument")
    return bytes(key)


def _subkey(key: bytes, purpose: bytes) -> bytes:
    return hmac.new(key, b"approval-cas-sim/" + purpose,
                    hashlib.sha256).digest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def _check_json_value(value: Any, *, depth: int = 0) -> None:
    """JSON strict : pas de tuple/clé non-chaîne/NaN silencieusement convertis."""
    if depth > 32:
        raise _refuse("invalid_argument")
    if value is None or isinstance(value, (bool, str)):
        return
    if isinstance(value, int):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise _refuse("invalid_argument")
        return
    if isinstance(value, list):
        for item in value:
            _check_json_value(item, depth=depth + 1)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise _refuse("invalid_argument")
            _check_json_value(v, depth=depth + 1)
        return
    raise _refuse("invalid_argument")


def _check_state(state: Any) -> dict:
    if not isinstance(state, dict):
        raise _refuse("invalid_argument")
    _check_json_value(state)
    if len(_canonical(state)) > _MAX_STATE_BYTES:
        raise _refuse("invalid_argument")
    return copy.deepcopy(state)


def _check_scopes(scopes: Any) -> list:
    if isinstance(scopes, (str, bytes)) or scopes is None:
        raise _refuse("invalid_argument")
    try:
        items = list(scopes)
    except TypeError:
        raise _refuse("invalid_argument") from None
    for scope in items:
        if not isinstance(scope, str) or scope not in _GRANTABLE_SCOPES:
            raise _refuse("unknown_or_wildcard_scope")
    return sorted(set(items))


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


class CasStore:
    """Magasin CAS simulé sur fichier, clé injectée, aucun secret réel."""

    def __init__(self, path: Path, key: bytes, *, max_executions: int,
                 min_generation: int | None) -> None:
        self._path = path
        self._mac_key = _subkey(key, b"mac")
        self._key_id = _subkey(key, b"key-id").hex()[:16]
        self._max_executions = max_executions
        self._min_generation = min_generation
        self._thread_lock = threading.Lock()

    # -- construction : création explicite vs ouverture fail-closed ---------

    @classmethod
    def create(cls, path: Any, key: Any, *, state: Any,
               granted_scopes: Any,
               max_executions: int = DEFAULT_MAX_EXECUTIONS) -> "CasStore":
        store = cls._prepare(path, key, max_executions, None)
        snapshot = {
            "version": CAS_SIM_VERSION,
            "key_id": store._key_id,
            "generation": 1,
            "revision": 0,
            "state": _check_state(state),
            "granted_scopes": _check_scopes(granted_scopes),
            "executions": {},
        }
        with store._thread_lock, store._locked():
            if os.path.lexists(store._path):
                raise _refuse("cas_store_exists")
            store._persist_locked(snapshot, create_only=True)
        return store

    @classmethod
    def open(cls, path: Any, key: Any, *,
             max_executions: int = DEFAULT_MAX_EXECUTIONS,
             min_generation: Any = None) -> "CasStore":
        store = cls._prepare(path, key, max_executions, min_generation)
        with store._thread_lock, store._locked():
            store._reload_locked()  # absent/corrompu = refus dès l'ouverture
        return store

    @classmethod
    def _prepare(cls, path: Any, key: Any, max_executions: Any,
                 min_generation: Any) -> "CasStore":
        key = _check_key(key)
        if not isinstance(path, (str, os.PathLike)):
            raise _refuse("invalid_argument")
        path = Path(path)
        if not path.parent.is_dir():
            raise _refuse("cas_store_io")
        if not _is_int(max_executions) or max_executions < 1:
            raise _refuse("invalid_argument")
        if min_generation is not None and (
                not _is_int(min_generation) or min_generation < 0):
            raise _refuse("invalid_argument")
        return cls(path, key, max_executions=max_executions,
                   min_generation=min_generation)

    def __repr__(self) -> str:
        return f"CasStore(path={self._path.name!r})"

    @property
    def path(self) -> Path:
        return self._path

    # -- lecture --------------------------------------------------------------

    def snapshot(self) -> CasSnapshot:
        with self._thread_lock, self._locked():
            snap = self._reload_locked()
        return CasSnapshot(
            revision=snap["revision"], generation=snap["generation"],
            state=copy.deepcopy(snap["state"]),
            granted_scopes=frozenset(snap["granted_scopes"]),
            executed_count=len(snap["executions"]))

    # -- mutations d'état / scopes (acteur concurrent simulé) ----------------

    def set_state(self, state: Any) -> int:
        """Remplace l'état et avance la révision, même à contenu égal."""
        checked = _check_state(state)
        return self._mutate(lambda snap: snap.__setitem__("state", checked))

    def grant_scope(self, scope: Any) -> int:
        if not isinstance(scope, str) or scope not in _GRANTABLE_SCOPES:
            raise _refuse("unknown_or_wildcard_scope")

        def apply(snap: dict) -> bool:
            if scope in snap["granted_scopes"]:
                return False
            snap["granted_scopes"] = sorted(
                set(snap["granted_scopes"]) | {scope})
            return True

        return self._mutate(apply)

    def revoke_scope(self, scope: Any) -> int:
        if not isinstance(scope, str) or scope not in _GRANTABLE_SCOPES:
            raise _refuse("unknown_or_wildcard_scope")

        def apply(snap: dict) -> bool:
            if scope not in snap["granted_scopes"]:
                return False
            snap["granted_scopes"] = sorted(
                set(snap["granted_scopes"]) - {scope})
            return True

        return self._mutate(apply)

    def _mutate(self, apply: Callable[[dict], Any]) -> int:
        """Relecture sous verrou -> mutation -> persistance, révision +1.

        ``apply`` rendant ``False`` = aucun changement : rien n'est
        persisté, la révision ne bouge pas (grant/révocation idempotents).
        """
        with self._thread_lock, self._locked():
            snap = self._reload_locked()
            if apply(snap) is False:
                return snap["revision"]
            snap["revision"] += 1
            snap["generation"] += 1
            self._persist_locked(snap)
            return snap["revision"]

    # -- prepare / execute -----------------------------------------------------

    def prepare(self, tool: Any, arguments: Any, plan: Any) -> PreparedApproval:
        """Résout la décision sur l'instantané courant relu sous verrou."""
        with self._thread_lock, self._locked():
            snap = self._reload_locked()
            decision = self._resolve(
                lambda: resolve_call(tool, snap["granted_scopes"],
                                     arguments, snap["state"], plan))
            return PreparedApproval(decision=decision,
                                    store_revision=snap["revision"])

    def execute(self, prepared: Any, arguments: Any, plan: Any,
                effect: Callable[[CallDecision, str], Any]) -> ExecutionReceipt:
        """Revalidation + effet + enregistrement, atomiques inter-processus.

        Ordre sous ``flock``, après relecture du disque : anti-rejeu,
        revalidation du résolveur sur l'état/scopes **courants**
        (scope révoqué, niveau, hash), égalité de révision CAS, effet,
        persistance de l'exécution. Tout refus laisse l'effet non lancé
        et le fichier intact. Ne pas rappeler le magasin depuis
        ``effect`` (verrou non réentrant, simulation). Si ``effect``
        lève, rien n'est enregistré : nouvel essai possible. Si son
        résultat n'est pas du JSON strict, l'exécution est quand même
        brûlée et persistée (l'effet a eu lieu) puis refusée.
        """
        if not isinstance(prepared, PreparedApproval) \
                or not _is_int(prepared.store_revision) \
                or prepared.store_revision < 0 \
                or not isinstance(prepared.decision, CallDecision):
            raise _refuse("invalid_prepared_approval")
        if not callable(effect):
            raise _refuse("effect_must_be_callable")
        decision = prepared.decision
        with self._thread_lock, self._locked():
            snap = self._reload_locked()
            if decision.binding_hash in snap["executions"]:
                raise _refuse("already_executed",
                              static_ceiling=decision.static_ceiling)
            fresh = self._resolve(lambda: revalidate_before_execute(
                decision, snap["granted_scopes"], arguments,
                snap["state"], plan))
            if snap["revision"] != prepared.store_revision:
                # État/scopes ont bougé sans changer niveau ni hash
                # (ex. réécriture à contenu égal, scope ré-accordé) :
                # le CAS refuse quand même, re-prepare exigé.
                raise _refuse("state_revision_changed",
                              static_ceiling=decision.static_ceiling)
            if len(snap["executions"]) >= self._max_executions:
                raise _refuse("cas_store_capacity",
                              static_ceiling=decision.static_ceiling)
            result = effect(fresh, fresh.binding_hash)
            try:
                _check_json_value(result)
                if len(_canonical(result)) > _MAX_STATE_BYTES:
                    raise _refuse("invalid_argument")
                stored_result = copy.deepcopy(result)
                result_ok = True
            except CasRefusal:
                stored_result, result_ok = None, False
            snap["generation"] += 1
            snap["executions"][fresh.binding_hash] = {
                "tool": fresh.tool,
                "approval_level": fresh.approval_level,
                "revision": snap["revision"],
                "generation": snap["generation"],
                "effect_result": stored_result,
            }
            self._persist_locked(snap)
            if not result_ok:
                raise _refuse("effect_result_not_json_execution_burned",
                              static_ceiling=decision.static_ceiling)
            return ExecutionReceipt(
                binding_hash=fresh.binding_hash, tool=fresh.tool,
                approval_level=fresh.approval_level,
                revision=snap["revision"], generation=snap["generation"],
                effect_result=stored_result)

    @staticmethod
    def _resolve(fn: Callable[[], CallDecision]) -> CallDecision:
        try:
            return fn()
        except ResolverRefusal as exc:
            raise _refuse(exc.code,
                          static_ceiling=exc.static_ceiling) from None

    # -- verrou inter-processus -------------------------------------------------

    @contextmanager
    def _locked(self) -> Iterator[None]:
        lock_path = self._path.with_name(self._path.name + ".lock")
        flags = os.O_CREAT | os.O_RDWR
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(lock_path, flags, 0o600)
        except OSError:
            raise _refuse("cas_store_io") from None
        try:
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    # -- lecture stricte / écriture atomique -------------------------------------

    def _mac(self, snapshot: dict) -> str:
        body = {k: v for k, v in snapshot.items() if k != "mac"}
        return hmac.new(self._mac_key, _canonical(body),
                        hashlib.sha256).hexdigest()

    def _reload_locked(self) -> dict:
        if os.path.islink(self._path):
            raise _refuse("cas_store_integrity")
        flags = os.O_RDONLY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(self._path, flags)
        except FileNotFoundError:
            raise _refuse("cas_store_missing") from None
        except OSError:
            raise _refuse("cas_store_io") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise _refuse("cas_store_integrity")
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise _refuse("cas_store_permissions")
            if hasattr(os, "getuid") and info.st_uid != os.getuid():
                raise _refuse("cas_store_permissions")
            if info.st_size > _MAX_SNAPSHOT_BYTES:
                raise _refuse("cas_store_corrupt")
            chunks, remaining = [], _MAX_SNAPSHOT_BYTES + 1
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
            raise _refuse("cas_store_corrupt")
        return self._parse(raw)

    def _parse(self, raw: bytes) -> dict:
        def no_duplicates(pairs: list) -> dict:
            obj = {}
            for k, v in pairs:
                if k in obj:
                    raise _refuse("cas_store_corrupt")
                obj[k] = v
            return obj

        try:
            snap = json.loads(raw.decode("utf-8"),
                              object_pairs_hook=no_duplicates)
        except CasRefusal:
            raise
        except (UnicodeDecodeError, ValueError):
            raise _refuse("cas_store_corrupt") from None
        if not isinstance(snap, dict) or set(snap) != _SNAPSHOT_KEYS:
            raise _refuse("cas_store_corrupt")
        if snap["version"] != CAS_SIM_VERSION:
            raise _refuse("cas_store_corrupt")
        if snap["key_id"] != self._key_id:
            raise _refuse("cas_store_key_mismatch")
        if not isinstance(snap["mac"], str) or not hmac.compare_digest(
                snap["mac"], self._mac(snap)):
            raise _refuse("cas_store_integrity")
        # MAC valide : cohérence de types quand même (défense en profondeur,
        # un instantané authentique mais incohérent ferme le chemin).
        if not _is_int(snap["generation"]) or snap["generation"] < 1 \
                or not _is_int(snap["revision"]) or snap["revision"] < 0 \
                or not isinstance(snap["state"], dict) \
                or not isinstance(snap["executions"], dict):
            raise _refuse("cas_store_corrupt")
        try:
            _check_state(snap["state"])
            scopes = _check_scopes(snap["granted_scopes"])
        except CasRefusal:
            raise _refuse("cas_store_corrupt") from None
        if scopes != snap["granted_scopes"]:
            raise _refuse("cas_store_corrupt")
        if len(snap["executions"]) > self._max_executions:
            raise _refuse("cas_store_corrupt")
        for binding_hash, record in snap["executions"].items():
            if not _HASH_RE.match(binding_hash) \
                    or not isinstance(record, dict) \
                    or set(record) != _EXECUTION_KEYS \
                    or not isinstance(record["tool"], str) \
                    or record["approval_level"] not in (
                        "none", "plan", "enhanced") \
                    or not _is_int(record["revision"]) \
                    or not _is_int(record["generation"]):
                raise _refuse("cas_store_corrupt")
            try:
                _check_json_value(record["effect_result"])
            except CasRefusal:
                raise _refuse("cas_store_corrupt") from None
        if self._min_generation is not None \
                and snap["generation"] < self._min_generation:
            raise _refuse("cas_store_rollback")
        return snap

    def _persist_locked(self, snapshot: dict, *,
                        create_only: bool = False) -> None:
        snapshot["mac"] = self._mac(snapshot)
        data = _canonical(snapshot)
        if len(data) > _MAX_SNAPSHOT_BYTES:
            raise _refuse("cas_store_capacity")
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
                    raise _refuse("cas_store_exists") from None
                os.unlink(tmp_path)
            else:
                os.replace(tmp_path, self._path)
            dir_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except CasRefusal:
            raise
        except OSError:
            raise _refuse("cas_store_io") from None
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass  # déjà remplacé/liée : rien à nettoyer
