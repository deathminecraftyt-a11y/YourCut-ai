"""Chemin d'écriture MCP YourCut : plan réel, approbation, apply journalisé.

Vague 5. Ce module branche enfin l'écriture timeline sur le noyau
existant, sans toucher ``server.py`` (le câblage MCP viendra après) :

- ``WritePath.plan_preview`` est **réel** : les opérations typées de
  ``yourcut.core.operations`` sont appliquées à sec sur une copie de
  l'état courant (lot atomique, chevauchements et sémantique vérifiés),
  puis ``yourcut.core.plan.PlanStore`` calcule diff + hash sur l'état
  de base, l'état proposé exact et les opérations encodées. Un aperçu
  ne modifie ni l'état, ni la révision, ni le journal.
- **Approbation par registre, jamais par paramètre** : ``approve()``
  est un appel côté serveur/utilisateur (interface humaine), lié au
  ``plan_id`` + ``plan_hash`` exacts, avec un approbateur distinct de
  l'acteur qui a demandé le plan. Aucun argument de ``apply()`` ne
  peut déclarer une approbation ; sans entrée au registre, ``apply``
  refuse (``plan_not_approved``) sans consommer le plan, sans brûler
  la clé d'idempotence et sans rien écrire. ``approve()`` ne doit
  **jamais** être exposé comme outil MCP.
- ``WritePath.apply`` est idempotent (``yourcut.core.idempotence``)
  et journalisé (``yourcut.core.journal``) : ``tx.prepared`` (fsync)
  → lot atomique (un seul pas d'undo dans ``AtomicHistory``) →
  ``tx.committed`` (fsync) → réponse. Même clé + même requête déjà
  commitée : résultat stocké renvoyé, rien réexécuté, révision non
  re-contrôlée — y compris après redémarrage, l'état et l'index
  d'idempotence étant reconstruits depuis le journal. Même clé +
  requête différente : ``idempotency_conflict``. Transaction préparée
  non résolue retrouvée au redémarrage : ``outcome_unknown``, jamais
  un succès deviné.
- Échecs après consommation du plan (journal, lot) : fail-closed, le
  plan et l'approbation sont consommés, un nouvel aperçu + une
  nouvelle approbation sont requis ; la clé d'idempotence, elle,
  reste réutilisable puisqu'aucun commit n'a eu lieu. Si le commit
  journal échoue **après** mutation en mémoire, le projet est
  « empoisonné » dans ce processus (écritures refusées
  ``outcome_unknown``) : l'état mémoire a divergé du journal, seul un
  redémarrage — qui reconstruit l'état depuis les transactions
  commitées — resynchronise.

Flottants : ``core.plan`` refuse les flottants (temps en ticks
entiers), or ``core.operations`` porte ``gain_db``/``intensity`` en
flottants. La forme de plan encode donc ces deux champs en
milli-entiers (``gain_db_milli``, ``intensity_milli``), dans les
opérations **et** dans la projection d'état hachée. Une valeur à plus
de 3 décimales est refusée plutôt qu'arrondie en silence :
l'approbation porte sur la valeur exacte qui sera appliquée. Tout
autre flottant dans l'état est refusé par la canonicalisation du plan.

Périmètre assumé : seules les opérations documentaires du catalogue
``core.operations`` (timeline/captions/effets). Import, rendu, voix,
export (approbation renforcée) ne passent pas par ici. L'état projet
est celui d'``AtomicHistory`` (``clips``/``captions``/``effects``),
enregistré via ``register_project`` et persisté par le journal de ce
module ; le raccord au format bundle reste au câblage serveur.
Journal dédié recommandé (les enregistrements étrangers sont ignorés
à la relecture, mais un journal par projet/serveur reste plus lisible).
Les plans et approbations sont en mémoire : après redémarrage, un
plan non appliqué est perdu (nouvel aperçu requis), seuls les commits
et leurs clés d'idempotence survivent.

Les messages d'erreur ne contiennent ni chemin, ni clé brute, ni
état ; seul le ``code`` typé est stable.
"""

from __future__ import annotations

import copy
import hashlib
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence, Union

from yourcut.core.idempotence import (
    IdempotenceError,
    IdempotencyStore,
    compute_request_hash,
    idempotency_key_hash,
)
from yourcut.core.journal import Journal
from yourcut.core.operations import (
    AtomicHistory,
    Operation,
    OperationsError,
)
from yourcut.core.plan import PlanError, PlanPreview, PlanStore, canonical_json
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key

__all__ = [
    "Approval",
    "ApprovalRegistry",
    "WritePath",
    "WritePathError",
    "encode_operations",
    "parse_operations",
    "project_state_for_plan",
]

_MAX_SUMMARY_CHARS = 500  # aligné sur le schéma yourcut.plan_preview
_MAX_LABEL_CHARS = 200    # borne AtomicHistory.apply_batch
_MAX_ID_CHARS = 128
_FLOAT_PARAMS = {"gain_db": "gain_db_milli", "intensity": "intensity_milli"}
_MILLI_PARAMS = {v: k for k, v in _FLOAT_PARAMS.items()}


class WritePathError(Exception):
    """Refus typé du chemin d'écriture. ``code`` est le contrat stable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


def _invalid(message: str) -> WritePathError:
    return WritePathError("invalid_argument", message)


def _check_id(name: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{name} obligatoire (chaîne non vide)")
    if len(value) > _MAX_ID_CHARS:
        raise _invalid(f"{name} trop long (>{_MAX_ID_CHARS})")
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        raise _invalid(f"{name} contient un caractère de contrôle")
    return value


def _check_revision(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _invalid(f"{name} doit être un entier >= 0")
    return value


def _to_milli(name: str, value: float) -> int:
    milli = round(value * 1000)
    if abs(value * 1000 - milli) > 1e-9:
        raise _invalid(
            f"{name} : 3 décimales maximum (valeur exacte approuvable)")
    return milli


# ---------------------------------------------------------------------------
# Opérations : forme MCP {"op": kind, "params": {...}} <-> Operation typée
# ---------------------------------------------------------------------------


def parse_operations(raw: Any) -> tuple[Operation, ...]:
    """Valide la forme MCP des opérations contre le catalogue fermé.

    Chaque opération est exactement ``{"op": <kind>, "params": {...}}``
    (``params`` optionnel si vide) ou une ``Operation`` déjà typée.
    Tout champ libre — chemin, commande, auto-approbation — est refusé
    ici ou par le catalogue, avant tout aperçu.
    """
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Sequence):
        raise _invalid("operations doit être une liste")
    if not raw:
        raise _invalid("operations vide refusé")
    if len(raw) > 1000:
        raise WritePathError(
            "operation_limit_exceeded", "lot trop grand (> 1000)")
    ops: list[Operation] = []
    for index, item in enumerate(raw):
        if isinstance(item, Operation):
            op = item
        elif isinstance(item, Mapping):
            if set(item) - {"op", "params"}:
                raise _invalid(
                    f"opération {index} : champs autorisés op/params")
            params = item.get("params", {})
            if not isinstance(params, Mapping):
                raise _invalid(f"opération {index} : params objet attendu")
            # Garde avant le catalogue (voir aussi le contrôle après
            # construction, pour les Operation déjà typées).
            if is_raw_dispatch_name(item.get("op")) \
                    or raw_argument_key(params) is not None:
                raise _invalid(
                    f"opération {index} : exécution brute refusée "
                    "(profil YourCut, allowlist typée uniquement)")
            try:
                op = Operation(item.get("op"), dict(params))
            except OperationsError as exc:
                raise WritePathError(exc.code, exc.message) from exc
        else:
            raise _invalid(f"opération {index} : objet attendu")
        # Garde allowlist (guard.py) : op brute (shell.run, command_run,
        # ui_*) et clé d'exécution brute imbriquée refusées ici, avant
        # le catalogue — même si celui-ci était un jour élargi par erreur.
        if is_raw_dispatch_name(op.kind) \
                or raw_argument_key(op.params) is not None:
            raise _invalid(
                f"opération {index} : exécution brute refusée "
                "(profil YourCut, allowlist typée uniquement)")
        # Précision exacte des flottants, vérifiée dès l'aperçu.
        for name in _FLOAT_PARAMS:
            if name in op.params:
                _to_milli(name, op.params[name])
        ops.append(op)
    return tuple(ops)


def encode_operations(operations: Sequence[Operation]) -> list[dict]:
    """Forme de plan des opérations : flottants en milli-entiers.

    C'est cette forme — sans flottant, sans champ libre — qui entre
    dans le hash du plan et dans le journal.
    """
    encoded = []
    for op in operations:
        params = {}
        for name, value in sorted(op.params.items()):
            if name in _FLOAT_PARAMS:
                params[_FLOAT_PARAMS[name]] = _to_milli(name, value)
            else:
                params[name] = value
        encoded.append({"op": op.kind, "params": params})
    return encoded


def _decode_operations(encoded: Any) -> tuple[Operation, ...]:
    """Inverse d'``encode_operations`` (relecture du journal)."""
    if not isinstance(encoded, list) or not encoded:
        raise WritePathError("journal_inconsistent",
                             "opérations journalisées illisibles")
    raw = []
    for item in encoded:
        if not isinstance(item, Mapping) or not isinstance(
                item.get("params"), Mapping):
            raise WritePathError("journal_inconsistent",
                                 "opérations journalisées illisibles")
        params = {}
        for name, value in item["params"].items():
            if name in _MILLI_PARAMS:
                if isinstance(value, bool) or not isinstance(value, int):
                    raise WritePathError(
                        "journal_inconsistent",
                        "opérations journalisées illisibles")
                params[_MILLI_PARAMS[name]] = value / 1000
            else:
                params[name] = value
        raw.append({"op": item.get("op"), "params": params})
    try:
        return parse_operations(raw)
    except WritePathError as exc:
        raise WritePathError(
            "journal_inconsistent",
            "opérations journalisées illisibles") from exc


def project_state_for_plan(state: Mapping[str, Any]) -> dict:
    """Projection sans flottant de l'état, pour le hash de plan.

    ``gain_db``/``intensity`` deviennent des milli-entiers ; tout autre
    flottant (ou type non canonique) est refusé par ``canonical_json``.
    Ne mute pas l'état d'origine.
    """
    projected = copy.deepcopy(dict(state))
    try:
        for clip in projected.get("clips", {}).values():
            if isinstance(clip, dict) and "gain_db" in clip:
                clip["gain_db_milli"] = _to_milli(
                    "gain_db", clip.pop("gain_db"))
        for effect in projected.get("effects", {}).values():
            if isinstance(effect, dict) and "intensity" in effect:
                effect["intensity_milli"] = _to_milli(
                    "intensity", effect.pop("intensity"))
    except WritePathError:
        raise
    except (AttributeError, TypeError) as exc:
        raise WritePathError(
            "invalid_state", "état projet illisible") from exc
    try:
        canonical_json(projected)
    except PlanError as exc:
        raise WritePathError(
            "invalid_state",
            "état projet non canonique (flottant ou type refusé)") from exc
    return projected


def _projection_hash(projected: Mapping[str, Any]) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(projected)).hexdigest()


# ---------------------------------------------------------------------------
# Registre d'approbations (côté serveur/utilisateur, jamais un paramètre)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Approval:
    plan_id: str
    plan_hash: str
    project_id: str
    approver_id: str
    approved_at: datetime
    expires_at: datetime


class ApprovalRegistry:
    """Approbations explicites de plans exacts, à usage unique.

    Rempli uniquement via ``WritePath.approve`` (appel humain côté
    serveur). Une approbation est liée au hash exact, expire avec le
    plan, et est consommée par l'application. Elle ne se déclare pas
    en paramètre d'un appel d'écriture.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._approvals: dict[str, Approval] = {}

    def _add(self, approval: Approval) -> None:
        with self._lock:
            self._approvals[approval.plan_id] = approval

    def get(self, plan_id: str) -> Optional[Approval]:
        with self._lock:
            return self._approvals.get(plan_id)

    def check(self, plan_id: str, plan_hash: str,
              now: datetime) -> Optional[Approval]:
        """Approbation valide pour ce plan exact, ou ``None``."""
        approval = self.get(plan_id)
        if approval is None or approval.plan_hash != plan_hash:
            return None
        if now >= approval.expires_at:
            return None
        return approval

    def consume(self, plan_id: str) -> Optional[Approval]:
        with self._lock:
            return self._approvals.pop(plan_id, None)

    def revoke(self, plan_id: str) -> Optional[Approval]:
        return self.consume(plan_id)


# ---------------------------------------------------------------------------
# WritePath
# ---------------------------------------------------------------------------


@dataclass
class _Project:
    history: AtomicHistory
    revision_offset: int  # révision externe = offset + history.revision

    @property
    def revision(self) -> int:
        return self.revision_offset + self.history.revision


@dataclass
class _PendingPlan:
    preview: PlanPreview
    actor_id: str
    label: str
    operations: tuple[Operation, ...]
    encoded_operations: list[dict]
    proposed_projection: dict
    proposed_hash: str


class WritePath:
    """Écriture timeline approuvée, idempotente et journalisée.

    ``journal`` (instance ``Journal`` ou chemin) est obligatoire :
    aucune écriture non journalisée ne sort de ce module. À la
    construction, le journal est relu : projets, état commité et
    index d'idempotence sont reconstruits ; une incohérence fait
    échouer la construction (fail-closed) plutôt que deviner.
    """

    def __init__(
        self,
        journal: Union[Journal, str, Path],
        *,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._journal = journal if isinstance(journal, Journal) \
            else Journal(journal)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._plans = PlanStore(clock=self._clock)
        self.approvals = ApprovalRegistry()
        self._idempotence = IdempotencyStore()
        self._lock = threading.RLock()
        self._projects: dict[str, _Project] = {}
        self._pending: dict[str, _PendingPlan] = {}
        self._tombstones: dict[str, dict] = {}  # plan_id -> statut final
        self._poisoned: set[str] = set()
        self._restore_from_journal()

    # -- horloge -------------------------------------------------------

    def _now(self) -> datetime:
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise WritePathError(
                "invalid_argument", "horloge sans fuseau horaire refusée")
        return now

    # -- relecture du journal -------------------------------------------

    def _restore_from_journal(self) -> None:
        prepared: dict[str, dict] = {}
        idempotence_records: list[dict] = []
        for record in self._journal.records():
            payload = record.get("payload")
            if not isinstance(payload, Mapping):
                continue
            kind = payload.get("kind")
            if record["type"] == "event" and kind == "project_registered":
                self._restore_project(payload)
            elif record["type"] == "tx.prepared" \
                    and kind == "timeline_apply":
                prepared[record["tx"]] = dict(payload)
            elif record["type"] == "tx.committed" \
                    and record["tx"] in prepared:
                self._restore_commit(
                    prepared.pop(record["tx"]), payload,
                    idempotence_records)
            elif record["type"] == "tx.aborted":
                prepared.pop(record["tx"], None)
            # Approbations/révocations journalisées : audit seulement,
            # les plans ne survivent pas au redémarrage.
        # Préparées non résolues : outcome_unknown pour leur clé,
        # jamais un rejeu deviné (le projet reste utilisable avec un
        # nouveau plan/clé : l'état reconstruit est celui du journal).
        for payload in prepared.values():
            try:
                idempotence_records.append({
                    "project_id": payload["project_id"],
                    "actor_id": payload["actor_id"],
                    "idempotency_key_hash": payload["idempotency_key_hash"],
                    "request_hash": payload["request_hash"],
                    "status": "prepared",
                    "result": None,
                    "result_revision": None,
                })
            except KeyError as exc:
                raise WritePathError(
                    "journal_inconsistent",
                    "transaction préparée journalisée illisible") from exc
        if idempotence_records:
            try:
                self._idempotence.restore_records(idempotence_records)
            except ValueError as exc:
                raise WritePathError(
                    "journal_inconsistent",
                    "index d'idempotence journalisé incohérent") from exc

    def _restore_project(self, payload: Mapping[str, Any]) -> None:
        try:
            project_id = _check_id("project_id", payload["project_id"])
            revision = _check_revision("revision", payload["revision"])
            state = payload["initial_state"]
        except (KeyError, WritePathError) as exc:
            raise WritePathError(
                "journal_inconsistent",
                "enregistrement de projet journalisé illisible") from exc
        if project_id in self._projects:
            raise WritePathError(
                "journal_inconsistent",
                "projet enregistré deux fois dans le journal")
        self._projects[project_id] = _Project(
            history=self._make_history(state), revision_offset=revision)

    def _restore_commit(self, prepared: dict, commit_payload: Any,
                        idempotence_records: list[dict]) -> None:
        result = commit_payload.get("result") \
            if isinstance(commit_payload, Mapping) else None
        project = self._projects.get(prepared.get("project_id"))
        if project is None or not isinstance(result, Mapping):
            raise WritePathError(
                "journal_inconsistent",
                "transaction commitée sans projet ou sans résultat")
        operations = _decode_operations(prepared.get("operations"))
        try:
            project.history.apply_batch(
                prepared.get("label") or "restauration", operations)
        except OperationsError as exc:
            raise WritePathError(
                "journal_inconsistent",
                "transaction commitée non rejouable") from exc
        if project.revision != result.get("result_revision") \
                or _projection_hash(project_state_for_plan(
                    project.history.state)) != prepared.get(
                        "proposed_state_hash"):
            raise WritePathError(
                "journal_inconsistent",
                "état reconstruit différent de l'état commité")
        try:
            idempotence_records.append({
                "project_id": prepared["project_id"],
                "actor_id": prepared["actor_id"],
                "idempotency_key_hash": prepared["idempotency_key_hash"],
                "request_hash": prepared["request_hash"],
                "status": "committed",
                "result": dict(result),
                "result_revision": result["result_revision"],
            })
        except KeyError as exc:
            raise WritePathError(
                "journal_inconsistent",
                "transaction commitée journalisée illisible") from exc

    @staticmethod
    def _make_history(state: Any) -> AtomicHistory:
        if state is not None and not isinstance(state, Mapping):
            raise WritePathError("invalid_state", "état initial objet attendu")
        try:
            history = AtomicHistory(state)
        except OperationsError as exc:
            raise WritePathError("invalid_state", exc.message) from exc
        project_state_for_plan(history.state)  # projection canonique exigée
        return history

    # -- projets ---------------------------------------------------------

    def register_project(
        self,
        project_id: str,
        initial_state: Optional[Mapping[str, Any]] = None,
        *,
        revision: int = 0,
    ) -> dict:
        """Enregistre un projet (journalisé) ; doublon refusé.

        ``revision`` est la révision externe de l'état initial (ex.
        révision du bundle) ; chaque apply commité l'incrémente de 1.
        """
        project_id = _check_id("project_id", project_id)
        revision = _check_revision("revision", revision)
        with self._lock:
            if project_id in self._projects:
                raise WritePathError(
                    "project_exists", "projet déjà enregistré")
            history = self._make_history(initial_state)
            try:
                self._journal.append_event({
                    "kind": "project_registered",
                    "project_id": project_id,
                    "revision": revision,
                    "initial_state": history.state,
                })
            except Exception as exc:
                raise WritePathError(
                    "journal_error",
                    "journal indisponible, projet non enregistré") from exc
            self._projects[project_id] = _Project(history, revision)
            return self.project_state(project_id)

    def project_state(self, project_id: str) -> dict:
        """État courant (copie), révision externe et hash de projection."""
        project_id = _check_id("project_id", project_id)
        with self._lock:
            project = self._project(project_id)
            state = project.history.state
            return {
                "project_id": project_id,
                "revision": project.revision,
                "state": state,
                "state_hash": _projection_hash(
                    project_state_for_plan(state)),
                "poisoned": project_id in self._poisoned,
            }

    def _project(self, project_id: str) -> _Project:
        project = self._projects.get(project_id)
        if project is None:
            raise WritePathError("project_not_found", "projet inconnu")
        return project

    def _check_writable(self, project_id: str) -> _Project:
        project = self._project(project_id)
        if project_id in self._poisoned:
            raise WritePathError(
                "outcome_unknown",
                "projet en état inconnu après échec de commit : "
                "redémarrage/réconciliation requis avant d'écrire")
        return project

    # -- plan_preview réel ------------------------------------------------

    def plan_preview(
        self,
        project_id: str,
        expected_revision: int,
        operations: Any,
        *,
        actor_id: str = "mcp-client",
        summary: Optional[str] = None,
    ) -> dict:
        """Aperçu réel : dry-run atomique + diff/hash, zéro mutation.

        Refuse base périmée (``revision_conflict``), opération hors
        catalogue ou sémantiquement impossible, et plan sans
        changement. Le plan créé n'est **pas** approuvé : voir
        ``approve``.
        """
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        expected_revision = _check_revision(
            "expected_revision", expected_revision)
        if summary is not None and (
                not isinstance(summary, str)
                or len(summary) > _MAX_SUMMARY_CHARS):
            raise _invalid(
                f"summary : chaîne de {_MAX_SUMMARY_CHARS} max attendue")
        ops = parse_operations(operations)
        encoded = encode_operations(ops)
        label = summary.strip() if summary and summary.strip() \
            and len(summary.strip()) <= _MAX_LABEL_CHARS else \
            f"Montage MCP ({len(ops)} opération(s))"
        with self._lock:
            # Purge des tombstones anciens (borne mémoire, comme
            # PlanStore : expiré + 1 h de grâce pour le code honnête).
            now = self._now()
            self._tombstones = {
                pid: tomb for pid, tomb in self._tombstones.items()
                if now.timestamp() <= tomb["expires_at"].timestamp() + 3600
            }
            project = self._check_writable(project_id)
            if expected_revision != project.revision:
                raise WritePathError(
                    "revision_conflict",
                    "révision de base périmée : relire le projet "
                    "et re-planifier")
            current_state = project.history.state
            # Dry-run réel sur une copie : même sémantique atomique
            # que l'apply, sans toucher l'historique du projet.
            clone = AtomicHistory(current_state)
            try:
                clone.apply_batch(label, ops)
            except OperationsError as exc:
                raise WritePathError(exc.code, exc.message) from exc
            proposed_projection = project_state_for_plan(clone.state)
            try:
                preview = self._plans.plan_preview(
                    project_id,
                    project.revision,
                    project_state_for_plan(current_state),
                    proposed_projection,
                    operations=encoded,
                    summary=summary,
                )
            except PlanError as exc:
                raise WritePathError(exc.code, str(exc)) from exc
            self._pending[preview.plan_id] = _PendingPlan(
                preview=preview,
                actor_id=actor_id,
                label=label,
                operations=ops,
                encoded_operations=encoded,
                proposed_projection=proposed_projection,
                proposed_hash=_projection_hash(proposed_projection),
            )
            result = preview.to_dict()
            result.update({
                "operations": copy.deepcopy(encoded),
                "operation_count": len(ops),
                "approval_required": True,
                "approved": False,
            })
            return result

    # -- approbation (côté humain/serveur uniquement) ----------------------

    def approve(
        self,
        plan_id: str,
        plan_hash: str,
        *,
        approver_id: str,
    ) -> dict:
        """Enregistre l'approbation humaine du plan exact.

        À n'appeler que depuis l'interface utilisateur / le serveur,
        jamais depuis un outil MCP : l'approbateur doit différer de
        l'acteur ayant demandé le plan (pas d'auto-approbation), le
        hash doit être celui de l'aperçu, et le plan ne doit pas être
        expiré. Journalisé pour audit (sans secret).
        """
        approver_id = _check_id("approver_id", approver_id)
        with self._lock:
            pending = self._pending.get(plan_id) \
                if isinstance(plan_id, str) else None
            if pending is None:
                raise WritePathError(
                    "plan_not_found", "plan inconnu ou déjà consommé")
            if plan_hash != pending.preview.plan_hash:
                raise WritePathError(
                    "plan_hash_mismatch",
                    "hash différent du plan présenté : rien approuvé")
            if approver_id == pending.actor_id:
                raise WritePathError(
                    "approval_refused",
                    "auto-approbation refusée : l'approbateur doit "
                    "différer de l'acteur du plan")
            now = self._now()
            if now >= pending.preview.expires_at:
                raise WritePathError(
                    "plan_expired", "plan expiré, refaire un aperçu")
            existing = self.approvals.get(plan_id)
            if existing is not None:
                if existing.approver_id == approver_id:
                    # Double-clic de l'interface : idempotent, pas de
                    # second enregistrement au journal.
                    return self.approval_status(plan_id)
                raise WritePathError(
                    "approval_exists",
                    "plan déjà approuvé par un autre approbateur")
            approval = Approval(
                plan_id=plan_id,
                plan_hash=plan_hash,
                project_id=pending.preview.project_id,
                approver_id=approver_id,
                approved_at=now,
                expires_at=pending.preview.expires_at,
            )
            try:
                self._journal.append_event({
                    "kind": "plan_approved",
                    "plan_id": plan_id,
                    "plan_hash": plan_hash,
                    "project_id": approval.project_id,
                    "approver_id": approver_id,
                    "approved_at": now.isoformat(),
                })
            except Exception as exc:
                raise WritePathError(
                    "journal_error",
                    "journal indisponible, approbation non enregistrée"
                ) from exc
            self.approvals._add(approval)
            return {
                "plan_id": plan_id,
                "plan_hash": plan_hash,
                "project_id": approval.project_id,
                "approver_id": approver_id,
                "approved_at": now.isoformat(),
                "expires_at": approval.expires_at.isoformat(),
            }

    def revoke_approval(self, plan_id: str, *, approver_id: str) -> dict:
        """Révoque une approbation avant application (côté humain)."""
        approver_id = _check_id("approver_id", approver_id)
        with self._lock:
            if not isinstance(plan_id, str) \
                    or self.approvals.get(plan_id) is None:
                raise WritePathError(
                    "approval_not_found", "aucune approbation à révoquer")
            try:
                self._journal.append_event({
                    "kind": "plan_approval_revoked",
                    "plan_id": plan_id,
                    "approver_id": approver_id,
                })
            except Exception as exc:
                raise WritePathError(
                    "journal_error",
                    "journal indisponible, révocation non enregistrée"
                ) from exc
            self.approvals.revoke(plan_id)
            return {"plan_id": plan_id, "revoked": True}

    def approval_status(self, plan_id: str) -> Optional[dict]:
        """État d'approbation d'un plan (pour l'interface), ou None."""
        approval = self.approvals.get(plan_id) \
            if isinstance(plan_id, str) else None
        if approval is None:
            return None
        return {
            "plan_id": approval.plan_id,
            "plan_hash": approval.plan_hash,
            "project_id": approval.project_id,
            "approver_id": approval.approver_id,
            "approved_at": approval.approved_at.isoformat(),
            "expires_at": approval.expires_at.isoformat(),
        }

    # -- apply idempotent journalisé ---------------------------------------

    def apply(
        self,
        project_id: str,
        plan_id: str,
        plan_hash: str,
        expected_revision: int,
        operations: Any,
        *,
        idempotency_key: str,
        actor_id: str = "mcp-client",
    ) -> dict:
        """Applique le plan approuvé, une seule fois, journalisé.

        Ordre : rejeu idempotent d'abord (une requête déjà commitée
        renvoie son résultat même si plan/approbation sont consommés),
        puis approbation du registre (absente = refus sans aucun
        effet), puis vérification du plan (hash/révision/état/expiry,
        usage unique), journal prepare → lot atomique → journal
        commit.
        """
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        expected_revision = _check_revision(
            "expected_revision", expected_revision)
        if not isinstance(plan_id, str) or not plan_id:
            raise WritePathError("plan_not_found", "plan introuvable")
        if not isinstance(plan_hash, str) or not plan_hash:
            raise WritePathError(
                "plan_hash_mismatch", "hash de plan invalide")
        ops = parse_operations(operations)
        encoded = encode_operations(ops)
        request = {
            "kind": "timeline_apply_operations",
            "project_id": project_id,
            "plan_id": plan_id,
            "plan_hash": plan_hash,
            "expected_revision": expected_revision,
            "operations": encoded,
        }
        with self._lock:
            # 1. Rejeu / conflit d'idempotence, avant toute autre
            #    vérification : un retry après timeout doit réussir
            #    même si le projet a avancé et le plan est consommé.
            try:
                replay = self._idempotence.lookup(
                    project_id, actor_id, idempotency_key, request)
            except IdempotenceError as exc:
                raise WritePathError(exc.code, str(exc)) from exc
            except ValueError as exc:
                raise _invalid(str(exc)) from exc
            if replay is not None:
                result = dict(replay.result)
                result["replayed"] = True
                return result

            project = self._check_writable(project_id)

            # 2. Approbation du registre : sans elle, refus sans
            #    consommer le plan ni brûler la clé.
            pending = self._pending.get(plan_id)
            if pending is None:
                tombstone = self._tombstones.get(plan_id)
                if tombstone is not None \
                        and tombstone["plan_hash"] == plan_hash \
                        and tombstone["project_id"] == project_id:
                    raise WritePathError(
                        "plan_consumed", "plan déjà appliqué ou consommé")
                raise WritePathError(
                    "plan_not_approved",
                    "aucun plan approuvé connu pour cet identifiant : "
                    "présenter un plan et obtenir l'approbation "
                    "explicite de l'utilisateur")
            if actor_id != pending.actor_id:
                # Le plan est lié à l'acteur qui l'a demandé : un autre
                # acteur ne récolte pas l'approbation obtenue.
                raise WritePathError(
                    "plan_not_approved",
                    "plan demandé par un autre acteur : refusé")
            if pending.preview.project_id != project_id \
                    or plan_hash != pending.preview.plan_hash:
                raise WritePathError(
                    "plan_hash_mismatch",
                    "les opérations ne correspondent pas au plan approuvé")
            now = self._now()
            if now >= pending.preview.expires_at:
                raise WritePathError(
                    "plan_expired", "plan expiré, refaire un aperçu")
            if self.approvals.check(plan_id, plan_hash, now) is None:
                raise WritePathError(
                    "plan_not_approved",
                    "écriture refusée sans approbation explicite de "
                    "l'utilisateur sur ce plan exact ; rien modifié")

            # 3. Exécution unique sous idempotence. Le plan est
            #    consommé par PlanStore avant tout effet ; tout échec
            #    ensuite est fail-closed (nouvel aperçu requis).
            def operation() -> dict:
                return self._execute_apply(
                    project, pending, plan_hash, expected_revision,
                    encoded, actor_id, idempotency_key, request)

            try:
                outcome = self._idempotence.execute(
                    project_id, actor_id, idempotency_key, request,
                    operation,
                    result_revision=lambda result: result["result_revision"],
                )
            except WritePathError:
                raise
            except IdempotenceError as exc:
                raise WritePathError(exc.code, str(exc)) from exc
            except ValueError as exc:
                raise _invalid(str(exc)) from exc
            result = dict(outcome.result)
            result["replayed"] = outcome.replayed
            return result

    def _execute_apply(
        self,
        project: _Project,
        pending: _PendingPlan,
        plan_hash: str,
        expected_revision: int,
        encoded: list[dict],
        actor_id: str,
        idempotency_key: str,
        request: dict,
    ) -> dict:
        preview = pending.preview
        # Vérification + consommation atomiques du plan (hash recalculé
        # sur les opérations présentées, révision et état de base).
        try:
            plan_result = self._plans.apply(
                preview.plan_id,
                project_id=preview.project_id,
                plan_hash=plan_hash,
                expected_revision=expected_revision,
                current_revision=project.revision,
                current_state=project_state_for_plan(project.history.state),
                proposed_state=pending.proposed_projection,
                operations=encoded,
            )
        except PlanError as exc:
            # Refus avant consommation : plan et approbation restent
            # valables jusqu'à expiration.
            raise WritePathError(exc.code, str(exc)) from exc

        # Plan consommé : approbation consommée avec lui, quoi qu'il
        # arrive ensuite (fail-closed).
        self.approvals.consume(preview.plan_id)
        self._pending.pop(preview.plan_id, None)
        self._tombstones[preview.plan_id] = {
            "plan_hash": preview.plan_hash,
            "project_id": preview.project_id,
            "status": "consumed",
            "expires_at": preview.expires_at,
        }

        payload = {
            "kind": "timeline_apply",
            "project_id": preview.project_id,
            "actor_id": actor_id,
            "plan_id": preview.plan_id,
            "plan_hash": preview.plan_hash,
            "base_revision": preview.base_revision,
            "result_revision": preview.result_revision,
            "label": pending.label,
            "operations": pending.encoded_operations,
            "proposed_state_hash": pending.proposed_hash,
            "idempotency_key_hash": idempotency_key_hash(
                preview.project_id, actor_id, idempotency_key),
            # request_hash recalculé par l'index à la relecture via
            # restore_records : on journalise celui de la requête.
            "request_hash": compute_request_hash(request),
        }
        try:
            tx = self._journal.prepare(payload)
        except Exception as exc:
            raise WritePathError(
                "journal_error",
                "journal indisponible avant écriture : rien modifié, "
                "nouvel aperçu requis") from exc
        try:
            batch = project.history.apply_batch(
                pending.label,
                pending.operations,
                expected_head_id=project.history.head_id,
                expected_revision=project.history.revision,
            )
        except OperationsError as exc:
            # Lot atomique annulé ; clore la transaction au journal.
            try:
                self._journal.abort(tx, exc.code)
            except Exception:
                self._poisoned.add(preview.project_id)
                raise WritePathError(
                    "outcome_unknown",
                    "échec du lot et du journal : état inconnu") from exc
            raise WritePathError(exc.code, exc.message) from exc

        if project.revision != preview.result_revision \
                or _projection_hash(project_state_for_plan(
                    project.history.state)) != pending.proposed_hash:
            # Ne devrait pas arriver (dry-run + base revérifiée) :
            # divergence mémoire/journal = inconnu, jamais deviné.
            self._poisoned.add(preview.project_id)
            raise WritePathError(
                "outcome_unknown",
                "état appliqué différent du plan approuvé : "
                "réconciliation requise")

        result = {
            "project_id": preview.project_id,
            "plan_id": preview.plan_id,
            "plan_hash": preview.plan_hash,
            "base_revision": preview.base_revision,
            "result_revision": preview.result_revision,
            "state_id": batch.state_id,
            "operation_count": batch.operation_count,
            "journal_tx": tx,
            "applied_at": plan_result.applied_at.isoformat(),
            "replayed": False,
        }
        try:
            self._journal.commit(tx, {"result": result})
        except Exception as exc:
            self._poisoned.add(preview.project_id)
            raise WritePathError(
                "outcome_unknown",
                "commit journal échoué après application : résultat "
                "inconnu, redémarrage/réconciliation requis") from exc
        return result
