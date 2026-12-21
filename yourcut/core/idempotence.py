"""Idempotence et garde de révision du noyau YourCut.

Sémantique (docs/taches20/t14-a.md §8-9, t14-b.md §5) :

- Toute écriture exige une clé d'idempotence fournie par l'appelant,
  unique par ``(project_id, actor_id)``. La même clé dans un autre
  projet ou pour un autre acteur est une autre clé : pas de collision.
- Même clé + même requête (même ``request_hash`` canonique) déjà
  commitée : le résultat stocké est renvoyé, l'opération n'est **pas**
  réexécutée, et la révision n'est **pas** re-contrôlée (un retry après
  timeout doit réussir même si le projet a avancé depuis).
- Même clé + requête différente : ``IdempotencyConflict``, zéro écriture.
- Même clé + transaction préparée non résolue (restaurée depuis le
  journal après crash) : ``OutcomeUnknown``, jamais un succès deviné.
- Écriture nouvelle : ``expected_revision`` **et** ``expected_state_hash``
  sont vérifiés contre la tête courante, sous verrou par projet, juste
  avant l'exécution. Deux écrivains sur la même révision : un seul gagne.

Limites assumées :

- Ce module est l'index en mémoire ; la durabilité vient du journal
  (``export_records`` / ``restore_records`` permettent de le reconstruire
  au redémarrage). La clé brute n'est jamais stockée ni exportée, seul
  son hash l'est.
- Si l'opération lève une exception, rien n'est stocké et un retry
  réexécute : l'appelant ne doit donc lever qu'en cas d'échec **connu**
  non commité. En revanche, si l'opération **a retourné** puis que la
  journalisation du résultat échoue (résultat non-JSON, callable
  ``result_revision`` fautif), l'entrée passe ``prepared`` : retry =
  ``OutcomeUnknown``, jamais une réexécution devinée. Résolution par
  ``record_committed`` (reprise journal).
- L'opération doit renvoyer une valeur JSON (dict/list/str/nombre/bool/
  None) : c'est ce qui sera journalisé et rejoué à l'identique.
- Le verrou est intra-processus. Entre processus, le verrou fichier du
  projet et le journal restent la protection (t14-a §9.1).
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

__all__ = [
    "ExecutionOutcome",
    "HeadState",
    "IdempotenceError",
    "IdempotencyConflict",
    "IdempotencyStore",
    "InvalidResult",
    "MissingIdempotencyKey",
    "OutcomeUnknown",
    "RevisionConflict",
    "StateHashMismatch",
    "canonical_json",
    "check_expected_head",
    "compute_request_hash",
    "compute_state_hash",
    "idempotency_key_hash",
]

MAX_KEY_LENGTH = 255
MAX_ID_LENGTH = 128
MAX_REQUEST_BYTES = 10_000_000  # limite de lot t14-a §12
_MAX_DEPTH = 100
_MAX_INT_BITS = 4096
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


# ---------------------------------------------------------------- erreurs


class IdempotenceError(Exception):
    """Base des erreurs typées ; ``code`` est stable pour l'API/MCP."""

    code = "idempotence_error"


class MissingIdempotencyKey(IdempotenceError, ValueError):
    code = "idempotency_key_required"


class IdempotencyConflict(IdempotenceError):
    code = "idempotency_conflict"

    def __init__(self, project_id: str, actor_id: str) -> None:
        super().__init__(
            "clé d'idempotence déjà utilisée avec une requête différente "
            f"(projet={project_id!r}, acteur={actor_id!r})"
        )
        self.project_id = project_id
        self.actor_id = actor_id


class OutcomeUnknown(IdempotenceError):
    code = "outcome_unknown"

    def __init__(self, project_id: str, actor_id: str) -> None:
        super().__init__(
            "transaction préparée non résolue pour cette clé : reprise "
            f"journal requise avant tout retry (projet={project_id!r}, "
            f"acteur={actor_id!r})"
        )
        self.project_id = project_id
        self.actor_id = actor_id


class RevisionConflict(IdempotenceError):
    code = "revision_conflict"

    def __init__(self, expected_revision: int, current_revision: int,
                 current_state_hash: str) -> None:
        super().__init__(
            f"révision attendue {expected_revision}, révision courante "
            f"{current_revision} : replanifier sur la tête courante"
        )
        self.expected_revision = expected_revision
        self.current_revision = current_revision
        self.current_state_hash = current_state_hash


class StateHashMismatch(IdempotenceError):
    code = "state_hash_mismatch"

    def __init__(self, expected_state_hash: str, current_revision: int,
                 current_state_hash: str) -> None:
        super().__init__(
            "state_hash attendu différent de la tête courante "
            f"(révision {current_revision}) : replanifier"
        )
        self.expected_state_hash = expected_state_hash
        self.current_revision = current_revision
        self.current_state_hash = current_state_hash


class InvalidResult(IdempotenceError, ValueError):
    code = "invalid_result"


# ------------------------------------------------------- JSON canonique


def _validate_json(value: Any, depth: int, path: str) -> Any:
    """Rejette tout ce que JSON ne représente pas exactement.

    Sans ce contrôle, ``json.dumps`` convertirait en silence les clés
    entières en chaînes et les tuples en listes : deux requêtes
    différentes pourraient partager le même hash. Retourne une copie
    normalisée (``-0.0`` -> ``0.0``).
    """
    if depth > _MAX_DEPTH:
        raise ValueError(f"valeur trop profondément imbriquée à {path}")
    if value is None or isinstance(value, bool) or isinstance(value, str):
        return value
    if isinstance(value, int):
        if value.bit_length() > _MAX_INT_BITS:
            raise ValueError(f"entier démesuré à {path}")
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"nombre non fini (NaN/inf) à {path}")
        return 0.0 if value == 0 else value
    if isinstance(value, list):
        return [_validate_json(v, depth + 1, f"{path}[{i}]")
                for i, v in enumerate(value)]
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError(f"clé non-chaîne {k!r} à {path}")
            out[k] = _validate_json(v, depth + 1, f"{path}.{k}")
        return out
    raise ValueError(
        f"type non-JSON {type(value).__name__} à {path} : "
        "dict/list/str/int/float/bool/None uniquement"
    )


def canonical_json(value: Any) -> str:
    """JSON canonique : clés triées, séparateurs fixes, UTF-8 direct.

    Même valeur logique -> mêmes octets -> même hash, y compris après
    un aller-retour sérialisation (t14-b, concurrence n°7).
    """
    normalized = _validate_json(value, 0, "$")
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def _hash_canonical(domain: str, value: Any) -> str:
    payload = domain.encode("utf-8") + b"\x00" + canonical_json(value).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def compute_request_hash(request: Any) -> str:
    """Hash de la requête normalisée (opérations, base, plan, scope...).

    L'appelant met dans ``request`` tout ce qui change le résultat ;
    tout ce qui n'y est pas ne distingue pas deux requêtes.
    """
    text = canonical_json(request)
    if len(text.encode("utf-8")) > MAX_REQUEST_BYTES:
        raise ValueError(f"requête > {MAX_REQUEST_BYTES} octets canoniques")
    payload = b"yourcut-request-v1\x00" + text.encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def compute_state_hash(state: Any) -> str:
    """Hash d'état logique (projection sémantique fournie par l'appelant)."""
    return _hash_canonical("yourcut-state-v1", state)


def idempotency_key_hash(project_id: str, actor_id: str, key: str) -> str:
    """Hash de clé scopé projet/acteur : la clé brute n'est pas journalisée."""
    _validate_id("project_id", project_id)
    _validate_id("actor_id", actor_id)
    _validate_key(key)
    return _hash_canonical("yourcut-idempotency-key-v1",
                           [project_id, actor_id, key])


# ------------------------------------------------------------ validation


def _validate_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} obligatoire (chaîne non vide)")
    if len(value) > MAX_ID_LENGTH:
        raise ValueError(f"{name} > {MAX_ID_LENGTH} caractères")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        raise ValueError(f"{name} contient un caractère de contrôle")
    return value


def _validate_key(key: Any) -> str:
    if key is None or (isinstance(key, str) and not key.strip()):
        raise MissingIdempotencyKey(
            "clé d'idempotence obligatoire pour toute écriture")
    if not isinstance(key, str):
        raise MissingIdempotencyKey(
            f"clé d'idempotence : chaîne requise, reçu {type(key).__name__}")
    if len(key) > MAX_KEY_LENGTH:
        raise ValueError(f"clé d'idempotence > {MAX_KEY_LENGTH} caractères")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in key):
        raise ValueError("clé d'idempotence contient un caractère de contrôle")
    return key


def _validate_revision(name: str, value: Any) -> int:
    # bool est un int en Python : True ne doit pas valoir révision 1.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} : entier requis, reçu {value!r}")
    if value < 0:
        raise ValueError(f"{name} négative : {value}")
    return value


def _validate_hash(name: str, value: Any) -> str:
    if not isinstance(value, str) or not _HASH_RE.match(value):
        raise ValueError(f"{name} : format 'sha256:<64 hex>' requis, reçu {value!r}")
    return value


# --------------------------------------------------------- tête / révision


@dataclass(frozen=True)
class HeadState:
    """Tête courante d'un projet : révision monotone + hash d'état."""

    revision: int
    state_hash: str

    def __post_init__(self) -> None:
        _validate_revision("revision", self.revision)
        _validate_hash("state_hash", self.state_hash)


def check_expected_head(head: HeadState, *, expected_revision: int,
                        expected_state_hash: str) -> None:
    """Refuse une écriture sur base périmée. Zéro écriture en cas d'écart.

    La révision est contrôlée d'abord : si les deux diffèrent, l'erreur
    est ``RevisionConflict`` et porte la tête courante pour replanifier.
    """
    if not isinstance(head, HeadState):
        raise ValueError(f"head : HeadState requis, reçu {type(head).__name__}")
    _validate_revision("expected_revision", expected_revision)
    _validate_hash("expected_state_hash", expected_state_hash)
    if expected_revision != head.revision:
        raise RevisionConflict(expected_revision, head.revision, head.state_hash)
    if expected_state_hash != head.state_hash:
        raise StateHashMismatch(expected_state_hash, head.revision, head.state_hash)


# ----------------------------------------------------------------- store


@dataclass(frozen=True)
class ExecutionOutcome:
    result: Any
    replayed: bool  # True = résultat stocké renvoyé, rien réexécuté
    request_hash: str
    result_revision: Optional[int] = None


@dataclass
class _Entry:
    request_hash: str
    status: str  # "in_flight" | "prepared" | "committed"
    result_json: Optional[str] = None
    result_revision: Optional[int] = None


_Scope = Tuple[str, str, str]  # (project_id, actor_id, key_hash)


class IdempotencyStore:
    """Index d'idempotence scopé (projet, acteur), sûr entre threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: Dict[_Scope, _Entry] = {}
        self._project_locks: Dict[str, threading.Lock] = {}
        self._project_owners: Dict[str, int] = {}

    # -- interne -----------------------------------------------------

    def _scope(self, project_id: Any, actor_id: Any, key: Any) -> _Scope:
        _validate_id("project_id", project_id)
        _validate_id("actor_id", actor_id)
        return (project_id, actor_id,
                idempotency_key_hash(project_id, actor_id, key))

    def _project_lock(self, project_id: str) -> threading.Lock:
        with self._lock:
            return self._project_locks.setdefault(project_id, threading.Lock())

    def _replay_or_raise(self, scope: _Scope, entry: _Entry,
                         request_hash: str) -> Optional[ExecutionOutcome]:
        """None si l'appelant doit attendre/exécuter, sinon rejeu ou erreur."""
        if entry.request_hash != request_hash:
            raise IdempotencyConflict(scope[0], scope[1])
        if entry.status == "prepared":
            raise OutcomeUnknown(scope[0], scope[1])
        if entry.status == "committed":
            # Copie fraîche à chaque rejeu : muter le résultat renvoyé
            # ne doit jamais contaminer le résultat stocké.
            return ExecutionOutcome(
                result=json.loads(entry.result_json),
                replayed=True,
                request_hash=request_hash,
                result_revision=entry.result_revision,
            )
        return None  # in_flight : attendre le verrou projet puis relire

    # -- API ----------------------------------------------------------

    def lookup(self, project_id: str, actor_id: str, idempotency_key: str,
                request: Any) -> Optional[ExecutionOutcome]:
        """Résultat stocké si la clé est commitée, None si inconnue.

        Lève ``IdempotencyConflict`` / ``OutcomeUnknown`` comme execute().
        Ne bloque jamais derrière une écriture en cours.
        """
        scope = self._scope(project_id, actor_id, idempotency_key)
        request_hash = compute_request_hash(request)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is None or entry.status == "in_flight":
                if entry is not None and entry.request_hash != request_hash:
                    raise IdempotencyConflict(scope[0], scope[1])
                return None
            return self._replay_or_raise(scope, entry, request_hash)

    def execute(
        self,
        project_id: str,
        actor_id: str,
        idempotency_key: str,
        request: Any,
        operation: Callable[[], Any],
        *,
        expected_revision: Optional[int] = None,
        expected_state_hash: Optional[str] = None,
        head: Union[HeadState, Callable[[], HeadState], None] = None,
        result_revision: Union[int, Callable[[Any], int], None] = None,
    ) -> ExecutionOutcome:
        """Exécute ``operation`` une seule fois par (projet, acteur, clé).

        ``head`` : tête courante, ou callable relu sous verrou projet
        juste avant l'exécution (jamais relu lors d'un rejeu).
        ``expected_revision`` et ``expected_state_hash`` vont ensemble
        et exigent ``head`` ; sans eux, aucune garde de révision.
        ``result_revision`` : révision produite, ou callable pur
        ``result -> révision``.
        """
        scope = self._scope(project_id, actor_id, idempotency_key)
        request_hash = compute_request_hash(request)
        if not callable(operation):
            raise ValueError("operation : callable requis")
        if (expected_revision is None) != (expected_state_hash is None):
            raise ValueError(
                "expected_revision et expected_state_hash vont ensemble")
        if expected_revision is not None:
            _validate_revision("expected_revision", expected_revision)
            _validate_hash("expected_state_hash", expected_state_hash)
            if head is None:
                raise ValueError("head requis pour vérifier la révision attendue")
        elif head is not None:
            raise ValueError("head fourni sans expected_revision/state_hash")
        if result_revision is not None and not callable(result_revision):
            _validate_revision("result_revision", result_revision)

        # Chemin rapide : rejeu/conflit sans attendre le verrou projet.
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.status != "in_flight":
                outcome = self._replay_or_raise(scope, entry, request_hash)
                if outcome is not None:
                    return outcome
            elif entry is not None and entry.request_hash != request_hash:
                raise IdempotencyConflict(scope[0], scope[1])
            if self._project_owners.get(project_id) == threading.get_ident():
                raise IdempotenceError(
                    "écriture réentrante sur le même projet interdite "
                    "(l'opération ne doit pas rappeler execute())")

        project_lock = self._project_lock(project_id)
        with project_lock:
            with self._lock:
                self._project_owners[project_id] = threading.get_ident()
                entry = self._entries.get(scope)
                if entry is not None:
                    outcome = self._replay_or_raise(scope, entry, request_hash)
                    if outcome is not None:
                        self._project_owners.pop(project_id, None)
                        return outcome
                    # in_flight résiduel impossible sous verrou projet
                    # (le propriétaire l'aurait nettoyé) : ne pas deviner.
                    self._project_owners.pop(project_id, None)
                    raise OutcomeUnknown(scope[0], scope[1])
                entry = _Entry(request_hash=request_hash, status="in_flight")
                self._entries[scope] = entry
            operation_returned = False
            try:
                if expected_revision is not None:
                    current = head() if callable(head) else head
                    check_expected_head(
                        current,
                        expected_revision=expected_revision,
                        expected_state_hash=expected_state_hash,
                    )
                result = operation()
                operation_returned = True
                try:
                    result_json = canonical_json(result)
                except ValueError as exc:
                    raise InvalidResult(
                        f"résultat non-JSON, non journalisable : {exc}") from exc
                revision = (result_revision(result)
                            if callable(result_revision) else result_revision)
                if revision is not None:
                    _validate_revision("result_revision", revision)
            except BaseException:
                with self._lock:
                    if self._entries.get(scope) is entry:
                        if operation_returned:
                            # L'opération a pu commiter : issue inconnue,
                            # la clé reste bloquée jusqu'à record_committed.
                            entry.status = "prepared"
                        else:
                            # Échec connu non commité : libérer la clé.
                            del self._entries[scope]
                raise
            finally:
                with self._lock:
                    self._project_owners.pop(project_id, None)
            with self._lock:
                entry.status = "committed"
                entry.result_json = result_json
                entry.result_revision = revision
            return ExecutionOutcome(
                result=json.loads(result_json),
                replayed=False,
                request_hash=request_hash,
                result_revision=revision,
            )

    def record_committed(self, project_id: str, actor_id: str,
                         idempotency_key: str, request: Any, result: Any,
                         *, result_revision: Optional[int] = None
                         ) -> ExecutionOutcome:
        """Enregistre un commit découvert par la reprise journal.

        Résout une entrée ``prepared`` ; idempotent si déjà commité avec
        la même requête ; conflit si la clé porte une autre requête.
        N'exécute rien.
        """
        scope = self._scope(project_id, actor_id, idempotency_key)
        request_hash = compute_request_hash(request)
        if result_revision is not None:
            _validate_revision("result_revision", result_revision)
        try:
            result_json = canonical_json(result)
        except ValueError as exc:
            raise InvalidResult(f"résultat non-JSON : {exc}") from exc
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.status == "committed":
                outcome = self._replay_or_raise(scope, entry, request_hash)
                assert outcome is not None
                if entry.result_json != result_json or (
                        result_revision is not None
                        and entry.result_revision is not None
                        and entry.result_revision != result_revision):
                    raise IdempotencyConflict(scope[0], scope[1])
                return outcome
            if entry is not None and entry.request_hash != request_hash:
                raise IdempotencyConflict(scope[0], scope[1])
            if entry is not None and entry.status == "in_flight":
                raise OutcomeUnknown(scope[0], scope[1])
            self._entries[scope] = _Entry(
                request_hash=request_hash, status="committed",
                result_json=result_json, result_revision=result_revision)
        return ExecutionOutcome(result=json.loads(result_json), replayed=False,
                                request_hash=request_hash,
                                result_revision=result_revision)

    # -- persistance (reconstruction depuis le journal) ---------------

    def export_records(self) -> List[Dict[str, Any]]:
        """Enregistrements journalisables (hash de clé, jamais la clé brute).

        Les entrées en cours d'exécution ne sont pas exportées : seul le
        journal sait si elles ont commité.
        """
        with self._lock:
            return [
                {
                    "project_id": project_id,
                    "actor_id": actor_id,
                    "idempotency_key_hash": key_hash,
                    "request_hash": entry.request_hash,
                    "status": entry.status,
                    "result": (json.loads(entry.result_json)
                               if entry.result_json is not None else None),
                    "result_revision": entry.result_revision,
                }
                for (project_id, actor_id, key_hash), entry
                in sorted(self._entries.items())
                if entry.status != "in_flight"
            ]

    def restore_records(self, records: List[Dict[str, Any]]) -> None:
        """Reconstruit l'index depuis le journal (redémarrage).

        Refuse les doublons contradictoires et les enregistrements
        invalides plutôt que de deviner. À appeler sur un store neuf,
        avant toute écriture.
        """
        prepared: Dict[_Scope, _Entry] = {}
        for i, record in enumerate(records):
            if not isinstance(record, dict):
                raise ValueError(f"record[{i}] : dict requis")
            try:
                project_id = _validate_id("project_id", record["project_id"])
                actor_id = _validate_id("actor_id", record["actor_id"])
                key_hash = _validate_hash("idempotency_key_hash",
                                          record["idempotency_key_hash"])
                request_hash = _validate_hash("request_hash",
                                              record["request_hash"])
                status = record["status"]
            except KeyError as exc:
                raise ValueError(f"record[{i}] : champ manquant {exc}") from exc
            if status not in ("prepared", "committed"):
                raise ValueError(f"record[{i}] : status invalide {status!r}")
            result_revision = record.get("result_revision")
            if result_revision is not None:
                _validate_revision("result_revision", result_revision)
            result_json = None
            if status == "committed":
                if "result" not in record:
                    raise ValueError(f"record[{i}] : résultat manquant")
                result_json = canonical_json(record["result"])
            scope = (project_id, actor_id, key_hash)
            entry = _Entry(request_hash=request_hash, status=status,
                           result_json=result_json,
                           result_revision=result_revision)
            existing = prepared.get(scope)
            if existing is not None and existing != entry:
                # Progression journal légitime : prepared puis committed
                # avec la même requête. Tout le reste (downgrade, autre
                # requête, autre résultat) est contradictoire.
                if not (existing.status == "prepared"
                        and entry.status == "committed"
                        and existing.request_hash == entry.request_hash):
                    raise ValueError(
                        f"record[{i}] : doublon contradictoire pour la même clé")
            if existing is None or entry.status == "committed":
                prepared[scope] = entry
        with self._lock:
            if self._entries:
                raise ValueError("restore_records sur un store non vide")
            self._entries.update(prepared)
