"""``plan_preview`` / approbation par hash — noyau YourCut (tâche 28, vague 3).

Contrat (docs/audit-craft/etape8-mcp-scopes-guide.md §3-5,
docs/taches20/t16-a.md lot 3-4, t16-b.md failles F-02/F-03/F-04/F-06/F-08) :

- ``PlanStore.plan_preview`` ne modifie aucun projet : il valide le plan,
  calcule un diff déterministe et un hash SHA-256 sur la forme canonique de
  ``{schema, project_id, base_revision, base_state, proposed_state,
  operations}`` — le résumé et la présentation ne sont **pas** dans le hash
  (l'approbation porte sur l'action exacte, pas sur son résumé).
- Un plan invalide ne produit pas de hash (``PlanError`` typée).
- Expiration 10 minutes, usage unique : après application ou expiration,
  un nouveau ``plan_preview`` est obligatoire.
- Diff tronqué (plus de ``_MAX_DIFF_CHANGES`` changements) : plan refusé
  (``diff_truncated``) — un approbateur ne signe pas ce qu'il ne peut pas
  voir en entier. Le résumé, hors hash, est étiqueté non fiable
  (``summary_trusted=false``) partout où il est présenté.
- ``PlanStore.apply`` revérifie, sous le même verrou que la consommation du
  plan (pas de fenêtre TOCTOU) : plan existant, non expiré, non consommé,
  ``project_id`` identique, hash recalculé sur l'état proposé fourni égal au
  ``plan_hash`` approuvé, ``expected_revision`` = révision de base =
  révision courante, et état courant identique à l'état de base du plan
  (même révision mais état muté = conflit).
- Le hash prouve l'identité du plan, pas le consentement humain (F-02) :
  l'approbation explicite reste portée par l'appelant ; ici, expiration,
  usage unique et liaison à la révision/état bornent la fenêtre d'abus.

Forme canonique (F-03, schéma versionné ``yourcut.plan/v1``) : JSON UTF-8,
clés triées, chaînes normalisées NFC, séparateurs compacts. Seuls ``None``,
``bool``, ``int``, ``str``, ``list``/``tuple`` et ``dict`` à clés ``str``
sont acceptés. Les flottants sont refusés — les temps doivent être des
ticks/rationnels entiers — ainsi que tout type inconnu et toute clé en
double après normalisation NFC. Bornes anti-abus (F-06) : profondeur,
nombre de nœuds, taille canonique, nombre d'opérations et de plans actifs.

Les messages d'erreur ne contiennent ni état, ni chemin, ni valeur du plan
(F-08) ; seul le ``code`` typé est stable.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Optional, Sequence

__all__ = [
    "PLAN_SCHEMA",
    "PLAN_TTL_SECONDS",
    "PlanError",
    "PlanPreview",
    "ApplyResult",
    "PlanStore",
    "canonicalize",
    "canonical_json",
    "compute_plan_hash",
    "diff_states",
]

PLAN_SCHEMA = "yourcut.plan/v1"
PLAN_TTL_SECONDS = 600  # 10 minutes, jamais davantage.

_MAX_DEPTH = 32
_MAX_NODES = 100_000
_MAX_CANONICAL_BYTES = 1_048_576
_MAX_STRING_CHARS = 100_000
_MAX_OPERATIONS = 1_000
_MAX_DIFF_CHANGES = 1_000
_MAX_PROJECT_ID_CHARS = 128
_DEFAULT_MAX_PLANS = 64  # plafond actif bas : anti-DoS mémoire
_TOMBSTONE_GRACE = timedelta(hours=1)

# F-01 : jamais de commande/chemin libre ni d'auto-approbation dans un plan.
_FORBIDDEN_OPERATION_KEYS = frozenset(
    {
        "approved",
        "command",
        "command_run",
        "file_path",
        "filtergraph",
        "path",
        "shell",
    }
)


class PlanError(Exception):
    """Refus typé du mécanisme de plan. ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _invalid(message: str) -> PlanError:
    return PlanError("invalid_plan", message)


# ---------------------------------------------------------------------------
# Forme canonique
# ---------------------------------------------------------------------------


def canonicalize(value: Any) -> Any:
    """Copie normalisée et détachée de ``value``, ou ``PlanError``.

    Refuse flottants, types inconnus, clés non-``str`` et doublons après
    normalisation NFC. ``tuple`` devient ``list`` ; ``bool`` reste distinct
    de ``int`` (``true`` ≠ ``1`` en JSON).
    """
    counter = [0]

    def walk(node: Any, depth: int) -> Any:
        counter[0] += 1
        if counter[0] > _MAX_NODES:
            raise _invalid("plan trop volumineux")
        if depth > _MAX_DEPTH:
            raise _invalid("plan trop profond")
        if node is None or isinstance(node, bool):
            return node
        if isinstance(node, int):
            return node
        if isinstance(node, float):
            raise _invalid(
                "nombre flottant refusé : utiliser des ticks entiers"
            )
        if isinstance(node, str):
            if len(node) > _MAX_STRING_CHARS:
                raise _invalid("chaîne trop longue dans le plan")
            return unicodedata.normalize("NFC", node)
        if isinstance(node, (list, tuple)):
            return [walk(item, depth + 1) for item in node]
        if isinstance(node, dict):
            out: dict[str, Any] = {}
            for key, item in node.items():
                if not isinstance(key, str):
                    raise _invalid("clé non textuelle dans le plan")
                norm_key = unicodedata.normalize("NFC", key)
                if norm_key in out:
                    raise _invalid("clé en double après normalisation")
                out[norm_key] = walk(item, depth + 1)
            return out
        raise _invalid("type non autorisé dans le plan")

    return walk(value, 0)


def canonical_json(value: Any) -> bytes:
    """Octets JSON canoniques de ``value`` (clés triées, NFC, compact)."""
    text = json.dumps(
        canonicalize(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    data = text.encode("utf-8")
    if len(data) > _MAX_CANONICAL_BYTES:
        raise _invalid("plan trop volumineux")
    return data


def _validate_project_id(project_id: Any) -> str:
    if not isinstance(project_id, str):
        raise _invalid("project_id doit être une chaîne")
    project_id = unicodedata.normalize("NFC", project_id)
    if not project_id or len(project_id) > _MAX_PROJECT_ID_CHARS:
        raise _invalid("project_id vide ou trop long")
    if any(unicodedata.category(ch).startswith("C") for ch in project_id):
        raise _invalid("project_id contient un caractère de contrôle")
    return project_id


def _validate_revision(revision: Any, name: str) -> int:
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise _invalid(f"{name} doit être un entier")
    if revision < 0:
        raise _invalid(f"{name} doit être >= 0")
    return revision


def _validate_operations(operations: Optional[Sequence[Any]]) -> list:
    if operations is None:
        return []
    if isinstance(operations, (str, bytes)) or not isinstance(
        operations, Sequence
    ):
        raise _invalid("operations doit être une liste")
    if len(operations) > _MAX_OPERATIONS:
        raise _invalid("trop d'opérations dans le plan")
    normalized = canonicalize(list(operations))

    def scan(node: Any) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                if key in _FORBIDDEN_OPERATION_KEYS:
                    raise _invalid(f"champ interdit dans une opération : {key}")
                scan(item)
        elif isinstance(node, list):
            for item in node:
                scan(item)

    for operation in normalized:
        if not isinstance(operation, dict):
            raise _invalid("chaque opération doit être un objet")
        op = operation.get("op")
        if not isinstance(op, str) or not op:
            raise _invalid("chaque opération exige un champ 'op' non vide")
        scan(operation)
    return normalized


def _plan_payload(
    project_id: str,
    base_revision: int,
    base_state: Any,
    proposed_state: Any,
    operations: list,
) -> dict:
    return {
        "schema": PLAN_SCHEMA,
        "project_id": project_id,
        "base_revision": base_revision,
        "base_state": base_state,
        "proposed_state": proposed_state,
        "operations": operations,
    }


def compute_plan_hash(
    project_id: str,
    base_revision: int,
    base_state: Any,
    proposed_state: Any,
    operations: Optional[Sequence[Any]] = None,
) -> str:
    """Hash ``sha256:<hex>`` liant projet, révision, états et opérations."""
    payload = _plan_payload(
        _validate_project_id(project_id),
        _validate_revision(base_revision, "base_revision"),
        canonicalize(base_state),
        canonicalize(proposed_state),
        _validate_operations(operations),
    )
    digest = hashlib.sha256(canonical_json(payload)).hexdigest()
    return f"sha256:{digest}"


# ---------------------------------------------------------------------------
# Diff déterministe
# ---------------------------------------------------------------------------


def diff_states(before: Any, after: Any) -> dict:
    """Diff structurel déterministe entre deux états canoniques.

    ``changes`` : liste triée de ``{path, kind, before?, after?}`` où
    ``path`` est une liste de segments (clés ``str`` ou index ``int``),
    ``kind`` ∈ ``added``/``removed``/``changed``. Plafonné à
    ``_MAX_DIFF_CHANGES`` entrées (``truncated`` le signale) ; les compteurs
    restent exacts.
    """
    before = canonicalize(before)
    after = canonicalize(after)
    changes: list[dict] = []
    counts = {"added": 0, "removed": 0, "changed": 0}

    def record(path: list, kind: str, old: Any = None, new: Any = None) -> None:
        counts[kind] += 1
        if len(changes) < _MAX_DIFF_CHANGES:
            entry: dict[str, Any] = {"path": list(path), "kind": kind}
            if kind != "added":
                entry["before"] = old
            if kind != "removed":
                entry["after"] = new
            changes.append(entry)

    def walk(path: list, old: Any, new: Any) -> None:
        if type(old) is not type(new):
            # Types canoniques distincts = JSON distinct (1 ≠ true malgré
            # l'égalité Python) : toujours un changement.
            record(path, "changed", old, new)
            return
        if isinstance(old, dict):
            for key in sorted(set(old) | set(new)):
                if key not in old:
                    record(path + [key], "added", new=new[key])
                elif key not in new:
                    record(path + [key], "removed", old=old[key])
                else:
                    walk(path + [key], old[key], new[key])
        elif isinstance(old, list):
            common = min(len(old), len(new))
            for index in range(common):
                walk(path + [index], old[index], new[index])
            for index in range(common, len(old)):
                record(path + [index], "removed", old=old[index])
            for index in range(common, len(new)):
                record(path + [index], "added", new=new[index])
        elif old != new:
            record(path, "changed", old, new)

    walk([], before, after)
    return {
        "changes": changes,
        "added": counts["added"],
        "removed": counts["removed"],
        "changed": counts["changed"],
        "truncated": sum(counts.values()) > len(changes),
    }


# ---------------------------------------------------------------------------
# Plans : preview, expiration, usage unique, apply vérifié
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlanPreview:
    plan_id: str
    plan_hash: str
    project_id: str
    base_revision: int
    result_revision: int
    diff: Mapping[str, Any]
    created_at: datetime
    expires_at: datetime
    summary: Optional[str] = None  # présentation seulement, hors hash

    def to_dict(self) -> dict:
        return {
            "plan_id": self.plan_id,
            "plan_hash": self.plan_hash,
            "project_id": self.project_id,
            "base_revision": self.base_revision,
            "result_revision": self.result_revision,
            "diff": canonicalize(dict(self.diff)),
            "created_at": self.created_at.isoformat(),
            "expires_at": self.expires_at.isoformat(),
            "summary": self.summary,
            # Hors hash, fourni par l'appelant : jamais une preuve de
            # ce qui sera appliqué, jamais approuvé avec le plan.
            "summary_trusted": False,
            "summary_in_plan_hash": False,
        }


@dataclass(frozen=True)
class ApplyResult:
    plan_id: str
    plan_hash: str
    project_id: str
    base_revision: int
    result_revision: int
    proposed_state: Any
    diff: Mapping[str, Any]
    applied_at: datetime


@dataclass
class _StoredPlan:
    preview: PlanPreview
    base_state: Any
    proposed_state: Any
    operations: list
    consumed: bool = field(default=False)


class PlanStore:
    """Registre en mémoire des plans approuvables (un par processus/projet).

    ``clock`` injectable pour les tests ; doit renvoyer un ``datetime``
    conscient du fuseau. ``ttl_seconds`` ne peut pas dépasser 600 s.
    """

    def __init__(
        self,
        clock: Optional[Callable[[], datetime]] = None,
        ttl_seconds: int = PLAN_TTL_SECONDS,
        max_plans: int = _DEFAULT_MAX_PLANS,
    ) -> None:
        if (
            isinstance(ttl_seconds, bool)
            or not isinstance(ttl_seconds, int)
            or not 0 < ttl_seconds <= PLAN_TTL_SECONDS
        ):
            raise ValueError("ttl_seconds doit être entre 1 et 600")
        if isinstance(max_plans, bool) or not isinstance(max_plans, int) \
                or not 1 <= max_plans <= 1024:
            raise ValueError("max_plans doit être un entier entre 1 et 1024")
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._ttl = timedelta(seconds=ttl_seconds)
        self._max_plans = max_plans
        self._plans: dict[str, _StoredPlan] = {}
        self._lock = threading.RLock()

    def _now(self) -> datetime:
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise PlanError(
                "invalid_plan", "horloge sans fuseau horaire refusée"
            )
        return now

    def _purge_old_tombstones(self, now: datetime) -> None:
        # Les plans expirés/consommés restent connus un temps pour répondre
        # plan_expired/plan_consumed plutôt que plan_not_found (F-08 : pas
        # d'oracle, mais un code honnête pour le détenteur du plan_id).
        stale = [
            plan_id
            for plan_id, stored in self._plans.items()
            if now > stored.preview.expires_at + _TOMBSTONE_GRACE
        ]
        for plan_id in stale:
            del self._plans[plan_id]

    def plan_preview(
        self,
        project_id: str,
        base_revision: int,
        current_state: Any,
        proposed_state: Any,
        operations: Optional[Sequence[Any]] = None,
        summary: Optional[str] = None,
    ) -> PlanPreview:
        """Valide un plan et renvoie diff + hash. Ne modifie rien.

        ``current_state`` est l'état lu à ``base_revision`` ;
        ``proposed_state`` l'état exact après application. Un plan sans
        changement (diff vide) est refusé : rien à approuver.
        """
        project_id = _validate_project_id(project_id)
        base_revision = _validate_revision(base_revision, "base_revision")
        base_state = canonicalize(current_state)
        new_state = canonicalize(proposed_state)
        ops = _validate_operations(operations)
        if summary is not None and not isinstance(summary, str):
            raise _invalid("summary doit être une chaîne")
        diff = diff_states(base_state, new_state)
        if not (diff["added"] or diff["removed"] or diff["changed"]):
            raise _invalid("plan sans changement refusé")
        if diff["truncated"]:
            raise PlanError(
                "diff_truncated",
                "diff trop grand pour être montré en entier : plan "
                "refusé, découper en lots plus petits")
        plan_hash = compute_plan_hash(
            project_id, base_revision, base_state, new_state, ops
        )
        with self._lock:
            now = self._now()
            self._purge_old_tombstones(now)
            active = sum(
                1
                for stored in self._plans.values()
                if not stored.consumed and now < stored.preview.expires_at
            )
            if active >= self._max_plans:
                raise PlanError(
                    "too_many_plans", "trop de plans actifs, réessayer plus tard"
                )
            # Préfixe plan_ : un token_urlsafe nu peut commencer
            # par "-" (1/64) et casse alors la CLI d'approbation
            # documentée (argparse le lit comme une option) —
            # bug prouvé vague 7, approbation impossible.
            plan_id = "plan_" + secrets.token_urlsafe(24)
            while plan_id in self._plans:  # collision pratiquement impossible
                plan_id = "plan_" + secrets.token_urlsafe(24)
            preview = PlanPreview(
                plan_id=plan_id,
                plan_hash=plan_hash,
                project_id=project_id,
                base_revision=base_revision,
                result_revision=base_revision + 1,
                diff=diff,
                created_at=now,
                expires_at=now + self._ttl,
                summary=summary,
            )
            self._plans[plan_id] = _StoredPlan(
                preview=preview,
                base_state=base_state,
                proposed_state=new_state,
                operations=ops,
            )
            return preview

    def restore_plan(
        self,
        plan_id: str,
        plan_hash: str,
        project_id: str,
        base_revision: int,
        current_state: Any,
        proposed_state: Any,
        operations: Optional[Sequence[Any]] = None,
        *,
        created_at: datetime,
        expires_at: datetime,
        summary: Optional[str] = None,
    ) -> PlanPreview:
        """Réhydrate un plan persisté sur disque (P1-6, inter-processus).

        Le disque n'est jamais cru : le hash est **recalculé** sur
        l'état de base courant, l'état proposé et les opérations
        relus, et doit égaler ``plan_hash`` en comparaison constante.
        Fenêtre de vie bornée comme à la création (création pas dans
        le futur au-delà de la tolérance d'horloge, durée <= TTL,
        non expiré) : un enregistrement forgé ne prolonge pas un
        plan. Plan déjà connu : même contenu = retour idempotent,
        consommé = ``plan_consumed``, contenu différent = refus.
        """
        if not isinstance(plan_id, str) or not 8 <= len(plan_id) <= 128 \
                or any(not (ch.isalnum() or ch in "_-")
                       for ch in plan_id):
            raise PlanError("plan_not_found", "plan introuvable")
        if not isinstance(plan_hash, str):
            raise PlanError("plan_hash_mismatch", "hash de plan invalide")
        project_id = _validate_project_id(project_id)
        base_revision = _validate_revision(base_revision, "base_revision")
        for moment in (created_at, expires_at):
            if not isinstance(moment, datetime) or moment.tzinfo is None:
                raise _invalid("dates du plan sans fuseau horaire refusées")
        if summary is not None and not isinstance(summary, str):
            raise _invalid("summary doit être une chaîne")
        base_state = canonicalize(current_state)
        new_state = canonicalize(proposed_state)
        ops = _validate_operations(operations)
        diff = diff_states(base_state, new_state)
        if not (diff["added"] or diff["removed"] or diff["changed"]):
            raise _invalid("plan sans changement refusé")
        if diff["truncated"]:
            raise PlanError(
                "diff_truncated",
                "diff trop grand pour être montré en entier : plan "
                "refusé, découper en lots plus petits")
        recomputed = compute_plan_hash(
            project_id, base_revision, base_state, new_state, ops)
        if not hmac.compare_digest(recomputed, plan_hash):
            raise PlanError(
                "plan_hash_mismatch",
                "plan persisté différent de son hash : refusé")
        with self._lock:
            now = self._now()
            if now >= expires_at:
                raise PlanError(
                    "plan_expired", "plan expiré, refaire un aperçu")
            if created_at > now + timedelta(seconds=30) \
                    or expires_at <= created_at \
                    or expires_at - created_at > self._ttl:
                raise _invalid(
                    "fenêtre de vie du plan persisté invalide : refusé")
            existing = self._plans.get(plan_id)
            if existing is not None:
                if existing.consumed:
                    raise PlanError(
                        "plan_consumed", "plan déjà appliqué")
                if existing.preview.plan_hash != plan_hash \
                        or existing.preview.project_id != project_id:
                    raise PlanError(
                        "plan_hash_mismatch",
                        "plan déjà connu avec un autre contenu : refusé")
                return existing.preview
            self._purge_old_tombstones(now)
            active = sum(
                1
                for stored in self._plans.values()
                if not stored.consumed and now < stored.preview.expires_at
            )
            if active >= self._max_plans:
                raise PlanError(
                    "too_many_plans", "trop de plans actifs, réessayer plus tard"
                )
            preview = PlanPreview(
                plan_id=plan_id,
                plan_hash=plan_hash,
                project_id=project_id,
                base_revision=base_revision,
                result_revision=base_revision + 1,
                diff=diff,
                created_at=created_at,
                expires_at=expires_at,
                summary=summary,
            )
            self._plans[plan_id] = _StoredPlan(
                preview=preview,
                base_state=base_state,
                proposed_state=new_state,
                operations=ops,
            )
            return preview

    def discard_plan(self, plan_id: str) -> None:
        """Retire un plan non consommé (rollback d'une restauration)."""
        with self._lock:
            stored = self._plans.get(plan_id)
            if stored is not None and not stored.consumed:
                del self._plans[plan_id]

    def apply(
        self,
        plan_id: str,
        *,
        project_id: str,
        plan_hash: str,
        expected_revision: int,
        current_revision: int,
        current_state: Any,
        proposed_state: Any,
        operations: Optional[Sequence[Any]] = None,
        apply_fn: Optional[Callable[[Any], None]] = None,
    ) -> ApplyResult:
        """Vérifie puis consomme le plan (usage unique), atomiquement.

        Ordre de vérification (etape8 §4.1) : plan existant → non consommé
        → non expiré → projet → hash recalculé sur l'état proposé fourni →
        révision attendue/courante → état courant inchangé. Tout refus typé
        laisse le plan utilisable (sauf expiré/consommé, définitifs).

        Si ``apply_fn`` est fourni, il est appelé sous le verrou avec une
        copie détachée de l'état proposé, **après** consommation : si elle
        lève, le plan reste consommé (fail-closed, nouveau preview requis)
        et l'exception se propage. Sans ``apply_fn``, l'appelant persiste
        ``result.proposed_state`` à ``result.result_revision`` lui-même —
        la fenêtre entre vérification et persistance est alors la sienne.
        """
        expected_revision = _validate_revision(
            expected_revision, "expected_revision"
        )
        current_revision = _validate_revision(
            current_revision, "current_revision"
        )
        project_id = _validate_project_id(project_id)
        if not isinstance(plan_id, str) or not plan_id:
            raise PlanError("plan_not_found", "plan introuvable")
        if not isinstance(plan_hash, str):
            raise PlanError("plan_hash_mismatch", "hash de plan invalide")
        new_state = canonicalize(proposed_state)
        ops = _validate_operations(operations)
        live_state = canonicalize(current_state)

        with self._lock:
            stored = self._plans.get(plan_id)
            if stored is None:
                raise PlanError("plan_not_found", "plan introuvable")
            preview = stored.preview
            if stored.consumed:
                raise PlanError("plan_consumed", "plan déjà appliqué")
            now = self._now()
            if now >= preview.expires_at:
                raise PlanError("plan_expired", "plan expiré, refaire un aperçu")
            if project_id != preview.project_id:
                raise PlanError(
                    "plan_hash_mismatch", "plan d'un autre projet refusé"
                )
            recomputed = compute_plan_hash(
                preview.project_id,
                preview.base_revision,
                stored.base_state,
                new_state,
                ops,
            )
            if not hmac.compare_digest(recomputed, plan_hash) or not (
                hmac.compare_digest(preview.plan_hash, plan_hash)
            ):
                raise PlanError(
                    "plan_hash_mismatch",
                    "les opérations ne correspondent pas au plan approuvé",
                )
            if (
                expected_revision != preview.base_revision
                or current_revision != preview.base_revision
            ):
                raise PlanError(
                    "revision_conflict",
                    "projet modifié entre-temps, relire et re-planifier",
                )
            if canonical_json(live_state) != canonical_json(stored.base_state):
                raise PlanError(
                    "revision_conflict",
                    "état du projet modifié entre-temps, relire et re-planifier",
                )
            # Consommation avant tout effet : un rejeu, même concurrent ou
            # après échec de apply_fn, reçoit plan_consumed.
            stored.consumed = True
            result = ApplyResult(
                plan_id=preview.plan_id,
                plan_hash=preview.plan_hash,
                project_id=preview.project_id,
                base_revision=preview.base_revision,
                result_revision=preview.result_revision,
                proposed_state=canonicalize(stored.proposed_state),
                diff=canonicalize(dict(preview.diff)),
                applied_at=now,
            )
            if apply_fn is not None:
                apply_fn(canonicalize(stored.proposed_state))
            return result
