"""Prototype inbox proof-file — logique pure, bornée, fail-closed.

Simulation catalogue (zone ``proof_inbox_sim``), **aucun câblage produit,
aucun commit/push/MCP, aucun mint** : ce module ne signe rien, ne contient
ni clé ni fonction d'émission, et ne vérifie aucune signature lui-même.
La vérification cryptographique est **injectée** (``verifier``) ; sans elle,
tout est refusé. Le format d'enveloppe est un domaine de simulation
(``yourcut.proof_inbox.sim.v1``), pas le format de preuve produit
(``yourcut.approval.v1``, voir ``approval_verifier_v2``) : une enveloppe
acceptée ici n'est utilisable nulle part ailleurs.

Objet : la couche d'admission *avant* le vérificateur, quand une preuve
arrive comme fichier déposé dans une inbox. Contrôles, dans l'ordre :

1. **Déclarations présentes** : vérificateur de signature injecté ET
   registre anti-rejeu déclaré, sinon refus sans même parser.
2. **Nom de fichier** borné, sans traversée de chemin.
3. **Taille** : ``bytes`` uniquement, 1..8192 octets, contrôlée *avant*
   tout décodage/parsing.
4. **Schéma strict** : UTF-8 sans BOM, JSON sans clés dupliquées ni
   constantes NaN/Infinity, ensemble de clés exact, types stricts
   (``type(v) is int``, booléen refusé), charsets ASCII bornés.
5. **Liaison plan+hash** : ``plan_id`` et ``plan_hash``
   (``sha256:<64 hex minuscules>``) comparés à la liaison attendue
   (elle-même validée) en temps constant.
6. **Expiration** : horloge injectée, ``exp`` exclusif, TTL ≤ 600 s,
   ``iat`` futur toléré jusqu'à 30 s de skew, pas au-delà.
7. **Anti-rejeu déclaré** : lecture du registre avant signature,
   marquage seulement *après* signature valide (un refus ne brûle
   jamais l'identifiant d'une preuve légitime), re-contrôle atomique
   au marquage. Registre plein = refus, jamais d'éviction d'entrées
   non expirées.
8. **Signature** : déléguée au vérificateur injecté sur des octets
   canoniques déterministes ; seul ``True`` exact accepte, toute
   exception ou valeur « truthy » refuse.

**Aucun secret journalisé** : aucun ``logging`` ici ; les résultats ne
portent que des codes statiques, la taille et des empreintes tronquées.
Ni les octets bruts, ni la signature, ni les valeurs des champs, ni le
nom de fichier n'apparaissent dans ``repr``/``log_line()``. Le code
détaillé est interne ; ``public_code`` écrase tout refus en ``refused``
pour ne pas offrir d'oracle à l'émetteur du fichier.

Toute anomalie = refus codé (:class:`IntakeResult` ``accepted=False``),
jamais d'exception propagée depuis ``intake``/``intake_batch``.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional, Sequence

__all__ = [
    "MAX_FILE_BYTES", "MAX_BATCH_ENTRIES", "MAX_BATCH_BYTES",
    "MAX_TTL_SECONDS", "CLOCK_SKEW_SECONDS",
    "RefusalCode", "ExpectedBinding", "InboxEntry", "IntakeResult",
    "BoundedReplayRegistry", "ProofInbox", "canonical_bytes",
]

# Bornes : constantes décidées du prototype (alignées sur le vérificateur
# v2 pour la taille de preuve et le TTL write-path), pas des exemples.
MAX_FILE_BYTES = 8192
MAX_BATCH_ENTRIES = 32
MAX_BATCH_BYTES = 65536
MAX_TTL_SECONDS = 600
CLOCK_SKEW_SECONDS = 30
REPLAY_CAPACITY_DEFAULT = 1024
REPLAY_CAPACITY_MAX = 10000
_EPOCH_MAX = 4102444800  # 2100-01-01, borne de sanity des horodatages

_KIND = "yourcut.proof_inbox.sim.v1"
_DOMAIN = b"yourcut.proof_inbox.sim.v1\n"
_KEYS = frozenset({
    "v", "kind", "proof_id", "plan_id", "plan_hash",
    "issued_at", "expires_at", "kid", "signature",
})
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}$")
_KID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_SIG_RE = re.compile(r"^[0-9a-f]{128}$")  # 64 octets hex, forme seulement
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.proof\.json$")


class RefusalCode(str, Enum):
    """Codes internes stables ; messages statiques, sans valeur dedans."""

    ACCEPTED = "accepted"
    VERIFIER_NOT_DECLARED = "verifier_not_declared"
    REPLAY_NOT_DECLARED = "replay_not_declared"
    CLOCK_INVALID = "clock_invalid"
    EXPECTED_BINDING_INVALID = "expected_binding_invalid"
    NAME_INVALID = "name_invalid"
    NAME_DUPLICATE = "name_duplicate"
    NOT_BYTES = "not_bytes"
    EMPTY = "empty"
    TOO_LARGE = "too_large"
    BATCH_TOO_LARGE = "batch_too_large"
    BATCH_INVALID = "batch_invalid"
    ENCODING_INVALID = "encoding_invalid"
    JSON_INVALID = "json_invalid"
    DUPLICATE_KEYS = "duplicate_keys"
    SCHEMA_INVALID = "schema_invalid"
    BINDING_MISMATCH = "binding_mismatch"
    EXPIRED = "expired"
    NOT_YET_VALID = "not_yet_valid"
    TTL_TOO_LONG = "ttl_too_long"
    REPLAY = "replay"
    REPLAY_STORE_FULL = "replay_store_full"
    REPLAY_STORE_UNAVAILABLE = "replay_store_unavailable"
    SIGNATURE_UNVERIFIED = "signature_unverified"


@dataclass(frozen=True)
class ExpectedBinding:
    """Liaison attendue, fournie par l'appelant (plan figé)."""

    plan_id: str
    plan_hash: str  # "sha256:<64 hex minuscules>"


@dataclass(frozen=True)
class InboxEntry:
    """Un fichier déposé, déjà lu en mémoire par l'appelant.

    Ce prototype ne touche pas au système de fichiers : l'appelant futur
    devra borner la lecture elle-même (ne jamais lire un fichier inbox
    entier sans limite avant de passer les octets ici).
    """

    name: str
    data: bytes = field(repr=False)


@dataclass(frozen=True)
class IntakeResult:
    """Résultat d'admission ; sûr à journaliser via :meth:`log_line`."""

    accepted: bool
    code: RefusalCode
    size: int = 0
    # Empreintes tronquées seulement ; jamais d'identifiant/valeur en clair.
    proof_fingerprint: str = "-"
    name_fingerprint: str = "-"
    # Identifiant accepté, pour l'appelant uniquement ; hors repr/logs.
    proof_id: Optional[str] = field(default=None, repr=False)

    @property
    def public_code(self) -> str:
        """Surface externe : aucun oracle sur la raison du refus."""
        return "accepted" if self.accepted else "refused"

    def log_line(self) -> str:
        return (
            f"proof_inbox code={self.code.value} size={self.size} "
            f"proof={self.proof_fingerprint} name={self.name_fingerprint}"
        )


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()[:12]


def _is_int(value: Any) -> bool:
    return type(value) is int  # bool est une sous-classe : refusé


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ID_RE.match(value))


def _valid_hash(value: Any) -> bool:
    return isinstance(value, str) and bool(_HASH_RE.match(value))


def canonical_bytes(fields: dict) -> bytes:
    """Octets canoniques signés (simulation) : champs hors signature.

    JSON trié, séparateurs fixes, ASCII : déterministe pour l'ensemble
    de clés exact du schéma. Ne signe rien ; sert d'entrée au
    vérificateur injecté.
    """
    if not isinstance(fields, dict) or set(fields) != _KEYS:
        raise ValueError("schéma exact requis")
    payload = {k: fields[k] for k in sorted(_KEYS - {"signature"})}
    return _DOMAIN + json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")


class BoundedReplayRegistry:
    """Registre anti-rejeu en mémoire, borné, pour la simulation.

    Déclaré par l'appelant : ce prototype ne persiste rien. Plein
    d'entrées non expirées = refus (``REPLAY_STORE_FULL``), jamais
    d'éviction silencieuse qui rouvrirait une fenêtre de rejeu. Les
    entrées expirées sont purgées : leur preuve serait de toute façon
    refusée par l'expiration. Thread-safe (verrou) pour le marquage.
    """

    def __init__(self, capacity: int = REPLAY_CAPACITY_DEFAULT) -> None:
        if not _is_int(capacity) or not 1 <= capacity <= REPLAY_CAPACITY_MAX:
            raise ValueError("capacity hors bornes")
        self._capacity = capacity
        self._seen: dict[str, int] = {}  # proof_id -> expires_at
        self._lock = threading.Lock()

    def peek(self, proof_id: str, now: int) -> bool:
        """Présent et non expiré à ``now`` (purge paresseuse)."""
        with self._lock:
            exp = self._seen.get(proof_id)
            if exp is None:
                return False
            if exp <= now:
                del self._seen[proof_id]
                return False
            return True

    def check_and_mark(
        self, proof_id: str, expires_at: int, now: int
    ) -> Optional[RefusalCode]:
        """``None`` si marqué ; sinon le code de refus. Atomique."""
        with self._lock:
            if proof_id in self._seen:
                return RefusalCode.REPLAY
            expired = [k for k, exp in self._seen.items() if exp <= now]
            for key in expired:
                del self._seen[key]
            if len(self._seen) >= self._capacity:
                return RefusalCode.REPLAY_STORE_FULL
            self._seen[proof_id] = expires_at
            return None

    def __len__(self) -> int:
        with self._lock:
            return len(self._seen)


# Contrat du vérificateur injecté : (octets canoniques, signature hex,
# kid) -> True exact si la signature est valide. Aucune implémentation
# réelle ici ; les tests utilisent un stub TEST ONLY.
SignatureVerifier = Callable[[bytes, str, str], bool]


class ProofInbox:
    """Admission bornée de proof-files ; refus par défaut.

    ``verifier=None`` ou ``replay_registry=None`` ne lève pas : chaque
    admission est refusée avec le code correspondant (fail-closed
    testable, aucune acceptation par oubli de câblage).
    """

    def __init__(
        self,
        verifier: Optional[SignatureVerifier] = None,
        replay_registry: Optional[Any] = None,
        max_file_bytes: int = MAX_FILE_BYTES,
    ) -> None:
        if not _is_int(max_file_bytes) or not 1 <= max_file_bytes <= MAX_FILE_BYTES:
            raise ValueError("max_file_bytes hors bornes")
        self._verifier = verifier
        self._registry = replay_registry
        self._max_file_bytes = max_file_bytes

    # -- interne ------------------------------------------------------

    @staticmethod
    def _refuse(code: RefusalCode, size: int = 0,
                name_fp: str = "-", proof_fp: str = "-") -> IntakeResult:
        return IntakeResult(False, code, size, proof_fp, name_fp, None)

    def _registry_ready(self) -> bool:
        reg = self._registry
        return (
            reg is not None
            and callable(getattr(reg, "peek", None))
            and callable(getattr(reg, "check_and_mark", None))
        )

    # -- admission unitaire -------------------------------------------

    def intake(
        self, entry: Any, expected: Any, now: Any
    ) -> IntakeResult:
        # 1. Déclarations : sans vérificateur ni anti-rejeu, on ne parse
        #    même pas des octets non fiables.
        if not callable(self._verifier):
            return self._refuse(RefusalCode.VERIFIER_NOT_DECLARED)
        if not self._registry_ready():
            return self._refuse(RefusalCode.REPLAY_NOT_DECLARED)
        if not _is_int(now) or not 0 <= now <= _EPOCH_MAX:
            return self._refuse(RefusalCode.CLOCK_INVALID)
        if (
            not isinstance(expected, ExpectedBinding)
            or not _valid_id(expected.plan_id)
            or not _valid_hash(expected.plan_hash)
        ):
            return self._refuse(RefusalCode.EXPECTED_BINDING_INVALID)

        # 2. Nom : borné, aucun séparateur de chemin, pas de "..".
        name = getattr(entry, "name", None)
        data = getattr(entry, "data", None)
        if (
            not isinstance(name, str)
            or ".." in name
            or not _NAME_RE.match(name)
        ):
            return self._refuse(RefusalCode.NAME_INVALID)
        name_fp = _fingerprint(name)

        # 3. Taille avant tout décodage. bytes exact : bytearray et
        #    memoryview refusés (contrat simple, pas de mutation surprise).
        if type(data) is not bytes:
            return self._refuse(RefusalCode.NOT_BYTES, name_fp=name_fp)
        size = len(data)
        if size == 0:
            return self._refuse(RefusalCode.EMPTY, size, name_fp)
        if size > self._max_file_bytes:
            return self._refuse(RefusalCode.TOO_LARGE, size, name_fp)

        # 4. Décodage + JSON strict.
        if data.startswith(b"\xef\xbb\xbf") or b"\x00" in data:
            return self._refuse(RefusalCode.ENCODING_INVALID, size, name_fp)
        try:
            text = data.decode("utf-8", "strict")
        except UnicodeDecodeError:
            return self._refuse(RefusalCode.ENCODING_INVALID, size, name_fp)
        if text.endswith("\n"):
            text = text[:-1]
        if not text or text != text.strip():
            return self._refuse(RefusalCode.JSON_INVALID, size, name_fp)

        def no_duplicates(pairs: list) -> dict:
            obj: dict[str, Any] = {}
            for key, value in pairs:
                if key in obj:
                    raise ValueError("duplicate")
                obj[key] = value
            return obj

        def no_constants(_value: str) -> Any:
            raise ValueError("constant")

        try:
            doc = json.loads(
                text,
                object_pairs_hook=no_duplicates,
                parse_constant=no_constants,
            )
        except ValueError as exc:
            code = (
                RefusalCode.DUPLICATE_KEYS
                if str(exc) == "duplicate"
                else RefusalCode.JSON_INVALID
            )
            return self._refuse(code, size, name_fp)
        except RecursionError:
            return self._refuse(RefusalCode.JSON_INVALID, size, name_fp)

        # 5. Schéma exact, types stricts, aucune valeur imbriquée tolérée
        #    (chaque champ est scalaire et typé ci-dessous).
        if not isinstance(doc, dict) or set(doc) != _KEYS:
            return self._refuse(RefusalCode.SCHEMA_INVALID, size, name_fp)
        if (
            not _is_int(doc["v"]) or doc["v"] != 1
            or doc["kind"] != _KIND
            or not _valid_id(doc["proof_id"])
            or not _valid_id(doc["plan_id"])
            or not _valid_hash(doc["plan_hash"])
            or not _is_int(doc["issued_at"])
            or not _is_int(doc["expires_at"])
            or not isinstance(doc["kid"], str)
            or not _KID_RE.match(doc["kid"])
            or not isinstance(doc["signature"], str)
            or not _SIG_RE.match(doc["signature"])
        ):
            return self._refuse(RefusalCode.SCHEMA_INVALID, size, name_fp)
        proof_fp = _fingerprint(doc["proof_id"])
        iat, exp = doc["issued_at"], doc["expires_at"]
        if not 0 < iat < exp <= _EPOCH_MAX:
            return self._refuse(
                RefusalCode.SCHEMA_INVALID, size, name_fp, proof_fp)

        # 6. Liaison plan+hash, temps constant.
        if not (
            hmac.compare_digest(doc["plan_id"], expected.plan_id)
            and hmac.compare_digest(doc["plan_hash"], expected.plan_hash)
        ):
            return self._refuse(
                RefusalCode.BINDING_MISMATCH, size, name_fp, proof_fp)

        # 7. Expiration : exp exclusif, TTL borné, skew futur borné.
        if exp - iat > MAX_TTL_SECONDS:
            return self._refuse(
                RefusalCode.TTL_TOO_LONG, size, name_fp, proof_fp)
        if now >= exp:
            return self._refuse(RefusalCode.EXPIRED, size, name_fp, proof_fp)
        if iat > now + CLOCK_SKEW_SECONDS:
            return self._refuse(
                RefusalCode.NOT_YET_VALID, size, name_fp, proof_fp)

        # 8. Anti-rejeu : lecture seule avant signature (ne brûle rien).
        try:
            already = self._registry.peek(doc["proof_id"], now)
        except Exception:
            return self._refuse(
                RefusalCode.REPLAY_STORE_UNAVAILABLE, size, name_fp, proof_fp)
        if already is not False:
            # True, ou valeur non booléenne d'un registre défectueux.
            code = (
                RefusalCode.REPLAY if already is True
                else RefusalCode.REPLAY_STORE_UNAVAILABLE
            )
            return self._refuse(code, size, name_fp, proof_fp)

        # 9. Signature déléguée ; seul True exact accepte.
        try:
            verdict = self._verifier(
                canonical_bytes(doc), doc["signature"], doc["kid"])
        except Exception:
            return self._refuse(
                RefusalCode.SIGNATURE_UNVERIFIED, size, name_fp, proof_fp)
        if verdict is not True:
            return self._refuse(
                RefusalCode.SIGNATURE_UNVERIFIED, size, name_fp, proof_fp)

        # 10. Marquage atomique après signature ; re-contrôle du rejeu
        #     (course entre deux admissions du même fichier).
        try:
            mark = self._registry.check_and_mark(doc["proof_id"], exp, now)
        except Exception:
            return self._refuse(
                RefusalCode.REPLAY_STORE_UNAVAILABLE, size, name_fp, proof_fp)
        if mark is not None:
            code = (
                mark if isinstance(mark, RefusalCode)
                else RefusalCode.REPLAY_STORE_UNAVAILABLE
            )
            return self._refuse(code, size, name_fp, proof_fp)

        return IntakeResult(
            True, RefusalCode.ACCEPTED, size, proof_fp, name_fp,
            doc["proof_id"],
        )

    # -- admission en lot ---------------------------------------------

    def intake_batch(
        self, entries: Any, expected: Any, now: Any
    ) -> tuple[IntakeResult, ...]:
        """Lot borné : pré-contrôles avant tout marquage.

        Lot trop grand (nombre ou octets totaux) = refus global sans
        traiter ni marquer aucune entrée. Sinon traitement séquentiel
        déterministe ; nom dupliqué dans le lot refusé dès la 2e
        occurrence ; même preuve sous deux noms = rejeu à la 2e.
        """
        if not isinstance(entries, (list, tuple)):
            return (self._refuse(RefusalCode.BATCH_INVALID),)
        if len(entries) > MAX_BATCH_ENTRIES:
            return tuple(
                self._refuse(RefusalCode.BATCH_TOO_LARGE) for _ in entries)
        total = sum(
            len(e.data) for e in entries
            if type(getattr(e, "data", None)) is bytes
        )
        if total > MAX_BATCH_BYTES:
            return tuple(
                self._refuse(RefusalCode.BATCH_TOO_LARGE) for _ in entries)

        results: list[IntakeResult] = []
        seen_names: set[str] = set()
        for entry in entries:
            name = getattr(entry, "name", None)
            if isinstance(name, str) and name in seen_names:
                data = getattr(entry, "data", None)
                size = len(data) if type(data) is bytes else 0
                results.append(self._refuse(
                    RefusalCode.NAME_DUPLICATE, size, _fingerprint(name)))
                continue
            if isinstance(name, str):
                seen_names.add(name)
            results.append(self.intake(entry, expected, now))
        return tuple(results)
