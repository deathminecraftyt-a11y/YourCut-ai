"""Chemin d'écriture MCP YourCut : plan réel, approbation, apply journalisé.

Vague 5. Ce module branche enfin l'écriture timeline sur le noyau
existant, sans toucher ``server.py`` (le câblage MCP viendra après) :

- ``WritePath.plan_preview`` est **réel** : les opérations typées de
  ``yourcut.core.operations`` sont appliquées à sec sur une copie de
  l'état courant (lot atomique, chevauchements et sémantique vérifiés),
  puis ``yourcut.core.plan.PlanStore`` calcule diff + hash sur l'état
  de base, l'état proposé exact et les opérations encodées. Un aperçu
  ne modifie ni l'état, ni la révision, ni le journal.
- **Approbation authentifiée par registre, jamais par paramètre** :
  ``approve()`` exige une assertion signée liée au ``plan_hash`` exact
  (produit réel : Ed25519 clé appareil hors-ligne, voir
  ``yourcut.mcp.approval``, vérifiée via le callback
  ``approval_verifier(claims, proof)`` injecté par ``agent_loop`` ;
  jeton HMAC ``mint_approval_proof`` conservé pour les tests/serveur)
  liée au ``plan_id`` + ``plan_hash`` + projet + approbateur +
  niveau/outil/cible/acteur + expiration + ``jti`` anti-rejeu
  **durable** (restauré depuis le journal ``plan_approved`` au
  redémarrage). Publication/clonage : aucun scope ici, fermés. Un ``approver_id`` déclaratif seul
  ne prouve rien ; sans vérificateur configuré, refus fail-closed.
  Approbateur distinct de l'acteur qui a demandé le plan. Aucun argument de ``apply()`` ne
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
entiers), or ``core.operations`` porte ``gain_db``/``intensity`` et
la ``value`` des keyframes en flottants. La forme de plan encode
donc ces champs en milli-entiers (``gain_db_milli``,
``intensity_milli``, ``value_milli``), dans les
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
Les plans en attente vivent en mémoire, mais la demande déposée sur
disque (``.yourcut-mcp/pending/``) permet de les réhydrater après
redémarrage (``restore_pending_plan``, P1-6 : hash recalculé sur
l'état courant, jamais le fichier cru tel quel) ; l'approbation
signée et son anti-rejeu durable restent exigés avant tout apply.
Seuls les commits et leurs clés d'idempotence survivent sans limite
de temps ; un plan restauré garde son expiration d'origine (10 min).

Les messages d'erreur ne contiennent ni chemin, ni clé brute, ni
état ; seul le ``code`` typé est stable.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import secrets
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
    mask_value_from_milli,
    mask_value_to_milli,
)
from yourcut.core.plan import PlanError, PlanPreview, PlanStore, canonical_json
from yourcut.core.terminal_text import has_terminal_controls
from yourcut.mcp.craft_plan_mapping import (
    FLOAT_PARAMS as _FLOAT_PARAMS, operations_hash)
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key

__all__ = [
    "Approval",
    "ApprovalRegistry",
    "WritePath",
    "WritePathError",
    "encode_operations",
    "mint_approval_proof",
    "parse_operations",
    "project_state_for_plan",
]

_MAX_SUMMARY_CHARS = 500  # aligné sur le schéma yourcut.plan_preview
_MAX_ID_CHARS = 128
_MAX_UNDO_DEPTH = 50  # piles undo/redo bornées (états journalisés)
_MAX_ACTIVE_PLANS = 32  # plafond de plans en attente par WritePath
_APPROVAL_LEVELS = frozenset({"plan", "enhanced"})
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
            # Candidates 356+357 : value couleur ("#RRGGBB") ou objet
            # masque n'est pas un flottant, aucun milli à vérifier ici.
            if name in op.params and isinstance(
                    op.params[name], (int, float)):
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
            if name == "value" and isinstance(value, dict):
                # Candidate 357 : masque objet en milli, sans flottant.
                params["value_mask_milli"] = mask_value_to_milli(value)
            elif name in _FLOAT_PARAMS and isinstance(
                    value, (int, float)):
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
            if name == "value_mask_milli":
                try:
                    params["value"] = mask_value_from_milli(value)
                except ValueError:
                    raise WritePathError(
                        "journal_inconsistent",
                        "opérations journalisées illisibles") from None
            elif name in _MILLI_PARAMS:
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

    ``gain_db``/``intensity`` et la ``value`` des keyframes deviennent
    des milli-entiers ; tout autre flottant (ou type non canonique)
    est refusé par ``canonical_json``. Les sections optionnelles
    vides (``transitions``/``texts``/``keyframes``) sont normalisées
    absentes : absence = vide, le hash ne dépend pas de la forme.
    Ne mute pas l'état d'origine.
    """
    projected = copy.deepcopy(dict(state))
    for section in ("transitions", "texts", "effect_presets"):
        if projected.get(section) == {}:
            projected.pop(section)
    try:
        for clip in projected.get("clips", {}).values():
            if isinstance(clip, dict) and "gain_db" in clip:
                clip["gain_db_milli"] = _to_milli(
                    "gain_db", clip.pop("gain_db"))
        for effect in projected.get("effects", {}).values():
            if not isinstance(effect, dict):
                continue
            if "intensity" in effect:
                effect["intensity_milli"] = _to_milli(
                    "intensity", effect.pop("intensity"))
            params = effect.get("params")
            if isinstance(params, dict):
                for name in list(params):
                    if isinstance(params[name], float):
                        params[name + "_milli"] = _to_milli(
                            name, params.pop(name))
            frames = effect.get("keyframes")
            if frames == {}:
                effect.pop("keyframes")
            elif isinstance(frames, dict):
                for frame in frames.values():
                    if isinstance(frame, dict) and "value" in frame:
                        value = frame.pop("value")
                        if frame.get("property") == "color":
                            # Hash de plan : color_rgb couvre la
                            # couleur, sans flottant (356).
                            frame["color_rgb"] = [
                                int(value[1:3], 16),
                                int(value[3:5], 16),
                                int(value[5:7], 16)]
                        elif isinstance(value, dict):
                            frame["value_mask_milli"] = \
                                mask_value_to_milli(value)
                        else:
                            frame["value_milli"] = _to_milli(
                                "value", value)
        # Vague 36 : préréglages d'effets, flottants en milli.
        for preset in projected.get("effect_presets", {}).values():
            if not isinstance(preset, dict):
                continue
            if "intensity" in preset:
                preset["intensity_milli"] = _to_milli(
                    "intensity", preset.pop("intensity"))
            pparams = preset.get("params")
            if isinstance(pparams, dict):
                for name in list(pparams):
                    if isinstance(pparams[name], float):
                        pparams[name + "_milli"] = _to_milli(
                            name, pparams.pop(name))
        # Vague 26 : flottants texte (opacity/pop_*/glow_strength)
        # en milli-entiers comme les params d'effet ; avant, un
        # titre avec glow rendait l'état non canonique et
        # refusait tout plan suivant.
        # Lot wave2-x02 : flottants des pistes spéciales en milli.
        for track in projected.get("tracks", {}).values():
            if isinstance(track, dict):
                for name in list(track):
                    if isinstance(track[name], float):
                        track[name + "_milli"] = _to_milli(
                            name, track.pop(name))
        for text in projected.get("texts", {}).values():
            if isinstance(text, dict):
                for name in list(text):
                    if isinstance(text[name], float):
                        text[name + "_milli"] = _to_milli(
                            name, text.pop(name))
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


def _projection_hash_matches(state: Mapping[str, Any], expected: Any) -> bool:
    """Hash de projection, avec migrations tâche 8b et vitesse.

    Les journaux écrits avant ``source_in_ms`` (tâche 8b) puis avant
    ``speed`` rationnelle (``clip.set_speed``, 2026-12-22) ont un
    ``proposed_state_hash`` calculé sans ces champs : le rejeu actuel
    les dérive des opérations journalisées, donc on accepte aussi le
    hash des projections privées de ``source_in_ms`` et/ou d'un
    ``speed`` valant 1/1 (seule valeur possible avant le champ ; un
    ``speed`` != 1 reste lié par le hash). Tout le reste de l'état
    reste lié ; un écart réel refuse toujours.
    """
    projected = project_state_for_plan(state)
    if _projection_hash(projected) == expected:
        return True
    for strip_source_in, strip_speed in ((True, False), (False, True),
                                         (True, True)):
        legacy = copy.deepcopy(projected)
        for clip in legacy.get("clips", {}).values():
            if not isinstance(clip, dict):
                continue
            if strip_source_in:
                clip.pop("source_in_ms", None)
            if strip_speed and clip.get("speed") == {"num": 1,
                                                     "den": 1}:
                clip.pop("speed", None)
        if _projection_hash(legacy) == expected:
            return True
    return False



# ---------------------------------------------------------------------------
# Preuve d'approbation authentifiée (audit 1709a71)
# ---------------------------------------------------------------------------

_APPROVAL_SCOPE = "yourcut.mcp.write_path.approve"
# Publication/clonage fermés pour l'approbation hors-ligne (P0-3) :
# aucun outil de ce type ne consomme une assertion clé appareil.
# Fermés hors-ligne : publication plateforme réelle et clonage.
# Liste exacte (revue critic-loop 2026-12-22) : l'ancien test par
# sous-chaîne "publish" fermait aussi publish_metadata_generate
# (gabarit local, aucune plateforme) pourtant branché en approbation
# renforcée — il refusait donc toujours via le serveur réel.
# publish_list/publish_metric_get (lecture) et
# publish_metadata_generate (local) ne sont pas fermés ;
# publish_create/update/cancel le restent (step-up en ligne requis,
# voir yourcut.mcp.publish_tools).
_CLOSED_TOOLS = frozenset({
    "yourcut.voice_generate", "voice_generate",
    "yourcut.publish", "publish",
    "yourcut.publish_create", "publish_create",
    "yourcut.publish_update", "publish_update",
    "yourcut.publish_cancel", "publish_cancel",
    "yourcut.voice_clone", "voice_clone",
})


def _tool_closed(tool: Any) -> bool:
    return isinstance(tool, str) and (
        tool in _CLOSED_TOOLS or "clone" in tool
        or "clonage" in tool)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _approval_key_bytes(key: Any) -> bytes:
    raw = key.encode("utf-8") if isinstance(key, str) else key
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 16:
        raise WritePathError(
            "approval_unverified",
            "clé d'approbation absente ou trop courte (>= 16 octets)")
    return bytes(raw)


def mint_approval_proof(key: Any, *, plan_id: str, plan_hash: str,
                        project_id: str, approver_id: str,
                        expires_at: datetime,
                        approval_level: str = "plan",
                        tool: Optional[str] = None,
                        nonce: Optional[str] = None) -> str:
    """Jeton HMAC d'approbation, à émettre côté humain/serveur seulement.

    Lie scope, plan/hash/projet exacts, approbateur, niveau, outil,
    expiration et nonce. La clé ne doit jamais être exposée à l'agent
    qui demande le plan."""
    if expires_at.tzinfo is None:
        raise WritePathError("invalid_argument",
                             "expires_at sans fuseau horaire refusé")
    claims = {"v": 1, "scope": _APPROVAL_SCOPE, "plan_id": plan_id,
              "plan_hash": plan_hash, "project_id": project_id,
              "approver_id": approver_id,
              "approval_level": approval_level, "tool": tool,
              "expires_at": int(expires_at.timestamp()),
              "exp": int(expires_at.timestamp()),
              "sub": approver_id, "decision": "approve",
              "nonce": nonce or secrets.token_urlsafe(24)}
    claims["jti"] = claims["nonce"]
    body = _b64(canonical_json(claims))
    sig = hmac.new(_approval_key_bytes(key), body.encode("ascii"),
                   hashlib.sha256).digest()
    return f"{body}.{_b64(sig)}"

# ---------------------------------------------------------------------------
# Registre d'approbations (côté serveur/utilisateur, jamais un paramètre)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Approval:
    """Approbation liée : niveau, outil, cible, hash exact, approbateur.

    Une approbation de niveau ``plan`` ne satisfait jamais un outil
    ``enhanced``, et une approbation enregistrée pour un outil ne se
    consomme pas via un autre.
    """

    plan_id: str
    plan_hash: str
    project_id: str
    approver_id: str
    approved_at: datetime
    expires_at: datetime
    approval_level: str = "plan"
    tool: Optional[str] = None
    target: Optional[dict] = None
    nonce: Optional[str] = None
    jti: Optional[str] = None
    proof: Optional[str] = None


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
    approval_level: str = "plan"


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
        approval_key: Any = None,
        approval_verifier: Optional[Callable] = None,
    ) -> None:
        # Sans clé ni vérificateur, approve() refuse tout (fail-closed) :
        # un approver_id déclaratif n'est pas une preuve.
        self._approval_key = (_approval_key_bytes(approval_key)
                              if approval_key is not None else None)
        self._approval_verifier = approval_verifier
        self._used_approval_nonces: set[str] = set()
        self._journal = journal if isinstance(journal, Journal) \
            else Journal(journal)
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._plans = PlanStore(clock=self._clock,
                                max_plans=_MAX_ACTIVE_PLANS)
        self.approvals = ApprovalRegistry()
        self._idempotence = IdempotencyStore()
        self._lock = threading.RLock()
        self._projects: dict[str, _Project] = {}
        self._pending: dict[str, _PendingPlan] = {}
        self._tombstones: dict[str, dict] = {}  # plan_id -> statut final
        self._poisoned: set[str] = set()
        # Piles undo/redo au niveau WritePath (états documentaires),
        # journalisées à chaque déplacement pour survivre au redémarrage.
        self._undo_stack: dict[str, list[dict]] = {}
        self._redo_stack: dict[str, list[dict]] = {}
        # Rejeu undo/redo par clé d'idempotence (hash de clé -> résultat),
        # reconstruit depuis le journal : un retry après crash ne
        # ré-exécute jamais un second undo.
        self._history_keys: dict[str, dict] = {}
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
            elif record["type"] == "event" \
                    and kind in ("history_undo", "history_redo"):
                self._restore_history_move(payload)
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
            elif record["type"] == "event" \
                    and kind == "plan_approved":
                # Anti-rejeu durable : le jti/nonce d'une approbation
                # journalisée reste brûlé après redémarrage, même si
                # le plan, lui, ne survit pas.
                for field in ("jti", "nonce"):
                    value = payload.get(field)
                    if isinstance(value, str) and value:
                        self._used_approval_nonces.add(value)
            # Révocations journalisées : audit seulement, les plans
            # ne survivent pas au redémarrage.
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
        self._undo_stack[project_id] = []
        self._redo_stack[project_id] = []

    def _restore_history_move(self, payload: Mapping[str, Any]) -> None:
        try:
            project_id = _check_id("project_id", payload["project_id"])
            revision = _check_revision("revision", payload["revision"])
            history = self._make_history(payload["state"])
            undo_stack = [self._make_history(s).state
                          for s in payload["undo_stack"]]
            redo_stack = [self._make_history(s).state
                          for s in payload["redo_stack"]]
        except (KeyError, TypeError, WritePathError) as exc:
            raise WritePathError(
                "journal_inconsistent",
                "déplacement d'historique journalisé illisible") from exc
        project = self._projects.get(project_id)
        if project is None or revision != project.revision + 1:
            raise WritePathError(
                "journal_inconsistent",
                "déplacement d'historique hors séquence de révision")
        project.history = history
        project.revision_offset = revision
        self._undo_stack[project_id] = undo_stack[-_MAX_UNDO_DEPTH:]
        self._redo_stack[project_id] = redo_stack[-_MAX_UNDO_DEPTH:]
        key_hash = payload.get("idempotency_key_hash")
        result = payload.get("result")
        if isinstance(key_hash, str) and isinstance(result, Mapping):
            self._history_keys[key_hash] = {
                "project_id": project_id,
                "action": "undo" if payload.get("kind") == "history_undo"
                          else "redo",
                "result": dict(result),
            }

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
        base_state = project.history.state
        try:
            project.history.apply_batch(
                prepared.get("label") or "restauration", operations)
        except OperationsError as exc:
            raise WritePathError(
                "journal_inconsistent",
                "transaction commitée non rejouable") from exc
        if project.revision != result.get("result_revision") \
                or not _projection_hash_matches(
                    project.history.state,
                    prepared.get("proposed_state_hash")):
            raise WritePathError(
                "journal_inconsistent",
                "état reconstruit différent de l'état commité")
        pid = prepared["project_id"]
        self._undo_stack.setdefault(pid, []).append(base_state)
        del self._undo_stack[pid][:-_MAX_UNDO_DEPTH]
        self._redo_stack[pid] = []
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

    def journal_stamp(self):
        """Empreinte du journal (détection d'écriture inter-processus)."""
        return self._journal.stamp()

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
            self._undo_stack[project_id] = []
            self._redo_stack[project_id] = []
            return self.project_state(project_id)

    def has_project(self, project_id: str) -> bool:
        with self._lock:
            return project_id in self._projects

    def is_pending_plan(self, plan_id: Any) -> bool:
        with self._lock:
            return isinstance(plan_id, str) and plan_id in self._pending

    def is_consumed_plan(self, plan_id: Any) -> bool:
        with self._lock:
            return isinstance(plan_id, str) \
                and plan_id in self._tombstones

    def stack_peek(self, project_id: str) -> dict[str, Optional[dict]]:
        """Sommet des piles undo/redo (copies), pour réconciliation."""
        with self._lock:
            undo = self._undo_stack.get(project_id, [])
            redo = self._redo_stack.get(project_id, [])
            return {"undo": copy.deepcopy(undo[-1]) if undo else None,
                    "redo": copy.deepcopy(redo[-1]) if redo else None}

    def undo_depth(self, project_id: str) -> dict[str, int]:
        with self._lock:
            return {"undo": len(self._undo_stack.get(project_id, [])),
                    "redo": len(self._redo_stack.get(project_id, []))}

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
        actor_id: str,
        summary: Optional[str] = None,
        approval_level: str = "plan",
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
                or len(summary) > _MAX_SUMMARY_CHARS
                or has_terminal_controls(summary)):
            raise _invalid(
                f"summary : chaîne de {_MAX_SUMMARY_CHARS} max, sans "
                "caractère de contrôle/bidi, attendue")
        if approval_level not in _APPROVAL_LEVELS:
            raise _invalid("approval_level inconnu")
        ops = parse_operations(operations)
        encoded = encode_operations(ops)
        # Le résumé est hors hash et fourni par l'IA : il ne devient
        # jamais le libellé journalisé/historique (présentation
        # trompeuse), seulement un champ étiqueté non fiable.
        label = f"Montage MCP ({len(ops)} opération(s))"
        with self._lock:
            # Purge des tombstones anciens (borne mémoire, comme
            # PlanStore : expiré + 1 h de grâce pour le code honnête).
            now = self._now()
            self._purge_expired(now)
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
                approval_level=approval_level,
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
                "approval_level": approval_level,
                # operations_hash : lie le contenu exact des opérations
            # à la cible signée par l'assertion (gate Craft 3c) ;
            # altérer les opérations après approbation casse le hash.
            "target": {"project_id": project_id,
                           "base_revision": preview.base_revision,
                           "result_revision": preview.result_revision,
                           "operations_hash": operations_hash(encoded)},
            })
            return result

    def restore_pending_plan(
        self,
        *,
        plan_id: str,
        plan_hash: str,
        project_id: str,
        base_revision: int,
        result_revision: int,
        actor_id: str,
        approval_level: str,
        encoded_operations: Any,
        created_at: datetime,
        expires_at: datetime,
        expected_diff: Any = None,
        summary: Optional[str] = None,
    ) -> bool:
        """Réhydrate un plan persisté sur disque (P1-6).

        Le fichier déposé (``.yourcut-mcp/pending/``) n'est jamais cru
        tel quel : les opérations encodées sont décodées puis
        ré-encodées à l'identique, rejouées à sec sur l'état courant
        (révision de base exacte exigée), et le ``plan_hash`` est
        recalculé sur base + proposé + opérations par
        ``PlanStore.restore_plan`` — toute altération du fichier
        (opérations, hash, révisions, fenêtre de vie) refuse. Le
        diff figé montré à l'humain, s'il est fourni, doit égaler le
        diff recalculé. L'approbation, elle, reste à ingérer par
        l'appelant (assertion signée, anti-rejeu durable) : restaurer
        un plan ne l'approuve jamais. Retourne False si le plan était
        déjà en attente en mémoire (contenu identique vérifié).
        """
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        if actor_id.startswith("user:"):
            raise WritePathError(
                "plan_not_approved",
                "acteur du plan persisté non IA : refusé")
        base_revision = _check_revision("base_revision", base_revision)
        result_revision = _check_revision(
            "result_revision", result_revision)
        if result_revision != base_revision + 1:
            raise WritePathError(
                "plan_hash_mismatch",
                "révisions du plan persisté incohérentes : refusé")
        if approval_level not in _APPROVAL_LEVELS:
            raise WritePathError(
                "plan_not_approved",
                "niveau d'approbation du plan persisté invalide")
        if summary is not None and (
                not isinstance(summary, str)
                or len(summary) > _MAX_SUMMARY_CHARS
                or has_terminal_controls(summary)):
            summary = None  # hors hash, non fiable : ignoré si illisible
        with self._lock:
            now = self._now()
            self._purge_expired(now)
            existing = self._pending.get(plan_id) \
                if isinstance(plan_id, str) else None
            if existing is not None:
                if existing.preview.plan_hash != plan_hash \
                        or existing.preview.project_id != project_id \
                        or existing.actor_id != actor_id:
                    raise WritePathError(
                        "plan_hash_mismatch",
                        "plan déjà connu avec un autre contenu : refusé")
                return False
            tombstone = self._tombstones.get(plan_id) \
                if isinstance(plan_id, str) else None
            if tombstone is not None:
                raise WritePathError(
                    "plan_consumed", "plan déjà appliqué ou consommé")
            project = self._check_writable(project_id)
            if base_revision != project.revision:
                raise WritePathError(
                    "revision_conflict",
                    "révision de base du plan persisté périmée : "
                    "relire le projet et re-planifier")
            try:
                ops = _decode_operations(encoded_operations)
                encoded = encode_operations(ops)
                if canonical_json(encoded) != canonical_json(
                        encoded_operations):
                    raise WritePathError(
                        "plan_hash_mismatch",
                        "opérations persistées non canoniques : refusé")
            except WritePathError as exc:
                if exc.code == "plan_hash_mismatch":
                    raise
                raise WritePathError(
                    "plan_hash_mismatch",
                    "opérations persistées illisibles : refusé") from exc
            except PlanError as exc:
                raise WritePathError(
                    "plan_hash_mismatch",
                    "opérations persistées illisibles : refusé") from exc
            label = f"Montage MCP ({len(ops)} opération(s))"
            clone = AtomicHistory(project.history.state)
            try:
                clone.apply_batch(label, ops)
            except OperationsError as exc:
                raise WritePathError(
                    "plan_hash_mismatch",
                    "opérations persistées inapplicables sur l'état "
                    "de base : refusé") from exc
            proposed_projection = project_state_for_plan(clone.state)
            try:
                preview = self._plans.restore_plan(
                    plan_id, plan_hash, project_id, base_revision,
                    project_state_for_plan(project.history.state),
                    proposed_projection, operations=encoded,
                    created_at=created_at, expires_at=expires_at,
                    summary=summary)
            except PlanError as exc:
                # Enregistrement altéré (fenêtre, forme) : même refus
                # que le hash qui ne correspond plus au contenu.
                code = "plan_hash_mismatch" \
                    if exc.code == "invalid_plan" else exc.code
                raise WritePathError(code, str(exc)) from exc
            if expected_diff is not None:
                try:
                    diff_ok = canonical_json(expected_diff) == \
                        canonical_json(dict(preview.diff))
                except PlanError:
                    diff_ok = False
                if not diff_ok:
                    # Le diff montré à l'humain n'est pas celui du
                    # contenu hashé : rollback complet, rien en attente.
                    self._plans.discard_plan(plan_id)
                    raise WritePathError(
                        "plan_hash_mismatch",
                        "diff persisté différent du diff recalculé : "
                        "refusé")
            self._pending[preview.plan_id] = _PendingPlan(
                preview=preview,
                actor_id=actor_id,
                label=label,
                approval_level=approval_level,
                operations=ops,
                encoded_operations=encoded,
                proposed_projection=proposed_projection,
                proposed_hash=_projection_hash(proposed_projection),
            )
            return True

    def _purge_expired(self, now: datetime) -> None:
        """Plans/approbations expirés retirés (borne mémoire)."""
        expired = [pid for pid, pending in self._pending.items()
                   if now >= pending.preview.expires_at]
        for pid in expired:
            del self._pending[pid]
            self.approvals.consume(pid)

    # -- approbation (côté humain/serveur uniquement) ----------------------

    def _verify_approval_proof(self, proof: Any, *, plan_id: str,
                               plan_hash: str, project_id: str,
                               approver_id: str, approval_level: str,
                               tool: Optional[str], now: datetime,
                               deadline: datetime,
                               actor_id: Optional[str] = None,
                               target: Optional[dict] = None) -> dict:
        """Assertion signée valide ou ``approval_unverified``.

        Deux formes, un seul contrat : assertion produit Ed25519
        (``sub``/``exp``/``jti``/``actor_id``/``target``/``decision``,
        vérifiée par le callback injecté sous l'épingle appareil) et
        jeton HMAC de test/serveur (``approver_id``/``expires_at``/
        ``nonce``). Tout champ présent est vérifié ; l'identité vient
        du signé, jamais du paramètre. Retourne les claims normalisés
        (``jti`` et ``exp`` toujours présents).
        """
        if _tool_closed(tool):
            raise WritePathError(
                "approval_scope_closed",
                "publication/clonage fermés pour l'approbation "
                "hors-ligne : refus")
        if self._approval_key is None and self._approval_verifier is None:
            raise WritePathError(
                "approval_unverified",
                "aucun vérificateur d'approbation configuré : refus")
        try:
            body, sig = str(proof).split(".", 1)
            claims = json.loads(_unb64(body))
        except Exception:
            raise WritePathError(
                "approval_unverified",
                "preuve d'approbation illisible : refus") from None
        if self._approval_verifier is not None:
            try:
                ok = self._approval_verifier(claims, proof) is True
            except Exception:
                ok = False
        else:
            expected = hmac.new(self._approval_key, body.encode("ascii"),
                                hashlib.sha256).digest()
            try:
                ok = hmac.compare_digest(expected, _unb64(sig))
            except Exception:
                ok = False
        if not ok or not isinstance(claims, dict):
            raise WritePathError(
                "approval_unverified",
                "signature d'approbation invalide : refus")
        c = claims
        jti = c.get("jti", c.get("nonce"))
        expires = c.get("exp", c.get("expires_at"))
        signed_approver = c.get("sub", c.get("approver_id"))
        # L'assertion produit lie l'outil d'origine (plan_preview) ;
        # le registre lie l'outil consommateur à l'ingestion. Toute
        # autre valeur d'outil signée est un détournement : refus.
        tool_ok = c.get("tool") == tool or (
            c.get("tool") == "yourcut.plan_preview"
            and not _tool_closed(tool))
        if (c.get("v") != 1 or isinstance(c.get("v"), bool)
                or c.get("scope") != _APPROVAL_SCOPE
                or c.get("plan_id") != plan_id
                or c.get("plan_hash") != plan_hash
                or c.get("project_id") != project_id
                or signed_approver != approver_id
                or ("sub" in c and "approver_id" in c
                    and c["sub"] != c["approver_id"])
                or c.get("approval_level") != approval_level
                or not tool_ok or _tool_closed(c.get("tool"))
                or ("decision" in c and c["decision"] != "approve")
                or ("actor_id" in c and actor_id is not None
                    and c["actor_id"] != actor_id)
                or ("target" in c and target is not None
                    and c["target"] != target)
                or ("iss" in c and c["iss"] not in (
                    "yourcut.device",
                    "https://quantum-mcp-nlox.vercel.app"))
                or ("aud" in c and c["aud"] != "yourcut")
                or ("jti" in c and "nonce" in c
                    and c["jti"] != c["nonce"])
                or ("exp" in c and "expires_at" in c
                    and c["exp"] != c["expires_at"])
                or not isinstance(jti, str)
                or not 8 <= len(jti) <= 128
                or any(unicodedata.category(ch).startswith("C")
                       for ch in jti)
                or isinstance(expires, bool)
                or not isinstance(expires, int)
                or not now.timestamp() < expires <= deadline.timestamp()
                or ("iat" in c and (
                    isinstance(c["iat"], bool)
                    or not isinstance(c["iat"], int)
                    or c["iat"] > now.timestamp() + 30
                    or expires - c["iat"] > 600))):
            raise WritePathError(
                "approval_unverified",
                "preuve d'approbation invalide, expirée ou liée à un "
                "autre plan/projet/approbateur : refus")
        normalized = dict(c)
        normalized["jti"] = jti
        normalized["nonce"] = jti
        normalized["exp"] = expires
        normalized["expires_at"] = expires
        return normalized

    def approve(
        self,
        plan_id: str,
        plan_hash: str,
        *,
        approver_id: str,
        approval_level: Optional[str] = None,
        tool: Optional[str] = None,
        proof: Optional[str] = None,
    ) -> dict:
        """Enregistre l'approbation humaine authentifiée du plan exact.

        À n'appeler que depuis l'interface utilisateur / le serveur,
        jamais depuis un outil MCP : ``proof`` doit vérifier sous la
        clé/le vérificateur configurés (``approver_id`` seul ne prouve
        rien), l'approbateur doit différer de l'acteur du plan, le
        hash doit être celui de l'aperçu, nonce à usage unique.
        Journalisé pour audit (nonce, jamais la preuve ni la clé).
        """
        approver_id = _check_id("approver_id", approver_id)
        if not approver_id.startswith("user:") \
                or len(approver_id) <= len("user:"):
            # L'identité d'approbation vient de la session locale
            # (``user:<session>``), jamais d'une chaîne libre déclarée
            # par l'appelant.
            raise WritePathError(
                "approval_refused",
                "identité d'approbateur non locale refusée")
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
            if approval_level is not None \
                    and approval_level != pending.approval_level:
                raise WritePathError(
                    "approval_refused",
                    "niveau d'approbation différent du niveau requis "
                    "par le plan : rien approuvé")
            now = self._now()
            if now >= pending.preview.expires_at:
                raise WritePathError(
                    "plan_expired", "plan expiré, refaire un aperçu")
            target = {
                "project_id": pending.preview.project_id,
                "base_revision": pending.preview.base_revision,
                "result_revision": pending.preview.result_revision,
                # Même liaison contenu que l'aperçu déposé : les
                # claims signés doivent porter ce hash exact.
                "operations_hash": operations_hash(
                    pending.encoded_operations),
            }
            claims = self._verify_approval_proof(
                proof, plan_id=plan_id, plan_hash=plan_hash,
                project_id=pending.preview.project_id,
                approver_id=approver_id,
                approval_level=pending.approval_level, tool=tool,
                now=now, deadline=pending.preview.expires_at,
                actor_id=pending.actor_id, target=target)
            if claims["jti"] in self._used_approval_nonces:
                raise WritePathError(
                    "approval_replay",
                    "jti d'approbation déjà utilisé : rejeu refusé "
                    "(anti-rejeu durable)")
            existing = self.approvals.get(plan_id)
            if existing is not None:
                if existing.approver_id == approver_id:
                    # Double-clic avec preuve fraîche : idempotent,
                    # jti consommé, pas de second journal.
                    self._used_approval_nonces.add(claims["jti"])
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
                approval_level=pending.approval_level,
                tool=tool,
                target=target,
                nonce=claims["jti"],
                jti=claims["jti"],
                proof=proof,
            )
            try:
                self._journal.append_event({
                    "kind": "plan_approved",
                    "plan_id": plan_id,
                    "plan_hash": plan_hash,
                    "project_id": approval.project_id,
                    "approver_id": approver_id,
                    "approval_level": approval.approval_level,
                    "tool": tool,
                    "target": target,
                    "nonce": claims["jti"],
                    "jti": claims["jti"],
                    "proof_expires_at": claims["exp"],
                    "approved_at": now.isoformat(),
                })
            except Exception as exc:
                raise WritePathError(
                    "journal_error",
                    "journal indisponible, approbation non enregistrée"
                ) from exc
            self._used_approval_nonces.add(claims["jti"])
            self.approvals._add(approval)
            return {
                "plan_id": plan_id,
                "plan_hash": plan_hash,
                "project_id": approval.project_id,
                "approver_id": approver_id,
                "approval_level": approval.approval_level,
                "tool": approval.tool,
                "target": approval.target,
                "approved_at": now.isoformat(),
                "expires_at": approval.expires_at.isoformat(),
                "jti": approval.jti,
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
            "approval_level": approval.approval_level,
            "tool": approval.tool,
            "target": approval.target,
            "approved_at": approval.approved_at.isoformat(),
            "expires_at": approval.expires_at.isoformat(),
            "jti": approval.jti,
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
        actor_id: str,
        tool: Optional[str] = None,
        approval_level: Optional[str] = None,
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
        if _tool_closed(tool):
            raise WritePathError(
                "approval_scope_closed",
                "publication/clonage fermés pour l'approbation "
                "hors-ligne : refus")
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
                # Même clé + même plan déjà commité, opérations
                # reconstruites différemment par l'outil appelant
                # (ex. color_update créer vs remplacer) : le hash du
                # plan lie les opérations approuvées, le rejeu du
                # résultat stocké n'a aucun effet nouveau.
                stored = self._committed_result_for_key(
                    project_id, actor_id, idempotency_key)
                if stored is not None \
                        and stored.get("plan_id") == plan_id \
                        and stored.get("plan_hash") == plan_hash \
                        and stored.get("project_id") == project_id:
                    result = dict(stored)
                    result["replayed"] = True
                    return result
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
            approval = self.approvals.check(plan_id, plan_hash, now)
            if approval is None:
                raise WritePathError(
                    "plan_not_approved",
                    "écriture refusée sans approbation explicite de "
                    "l'utilisateur sur ce plan exact ; rien modifié")
            if approval_level is not None \
                    and approval.approval_level != approval_level:
                raise WritePathError(
                    "plan_not_approved",
                    "approbation de niveau insuffisant pour cet outil "
                    ": rien modifié")
            if tool is not None and approval.tool is not None \
                    and approval.tool != tool:
                raise WritePathError(
                    "plan_not_approved",
                    "approbation enregistrée pour un autre outil : "
                    "rien modifié")
            # Re-vérification authentifiée : une entrée de registre
            # forgée en mémoire sans preuve valide ne s'applique pas.
            try:
                self._verify_approval_proof(
                    approval.proof, plan_id=plan_id, plan_hash=plan_hash,
                    project_id=project_id,
                    approver_id=approval.approver_id,
                    approval_level=approval.approval_level,
                    tool=approval.tool, now=now,
                    deadline=pending.preview.expires_at,
                    actor_id=pending.actor_id, target=approval.target)
            except WritePathError as exc:
                raise WritePathError(
                    "plan_not_approved",
                    "approbation non authentifiée : rien modifié") from exc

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

    def _committed_result_for_key(self, project_id: str, actor_id: str,
                                  idempotency_key: str) -> Optional[dict]:
        try:
            key_hash = idempotency_key_hash(
                project_id, actor_id, idempotency_key)
        except Exception:
            return None
        for record in self._idempotence.export_records():
            if record.get("idempotency_key_hash") == key_hash \
                    and record.get("status") == "committed" \
                    and isinstance(record.get("result"), Mapping):
                return dict(record["result"])
        return None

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
        base_state = project.history.state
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
        pid = preview.project_id
        self._undo_stack.setdefault(pid, []).append(base_state)
        del self._undo_stack[pid][:-_MAX_UNDO_DEPTH]
        self._redo_stack[pid] = []
        return result

    # -- undo / redo journalisés (côté serveur, après approbation) --------

    def undo(self, project_id: str, *, actor_id: str,
             idempotency_key: Optional[str] = None) -> dict:
        """Annule le dernier lot commité ; révision monotone (+1).

        À n'appeler que côté serveur après approbation humaine (même
        règle que ``approve``) : ce n'est pas un outil MCP direct.
        Journalisé avant mutation mémoire : échec journal = rien ne
        bouge ; l'état et les piles survivent au redémarrage.
        """
        return self._history_move("history_undo", project_id, actor_id,
                                  idempotency_key)

    def redo(self, project_id: str, *, actor_id: str,
             idempotency_key: Optional[str] = None) -> dict:
        """Refait le dernier lot annulé ; même contrat que ``undo``."""
        return self._history_move("history_redo", project_id, actor_id,
                                  idempotency_key)

    def history_replay(self, project_id: str, action: str,
                       actor_id: str,
                       idempotency_key: Optional[str]) -> Optional[dict]:
        """Résultat stocké d'un undo/redo déjà journalisé, ou None.

        Même clé réutilisée pour une autre action/projet :
        ``idempotency_conflict``. Survit au redémarrage (journal).
        """
        if not idempotency_key:
            return None
        key_hash = idempotency_key_hash(
            project_id, actor_id, f"history:{idempotency_key}")
        with self._lock:
            entry = self._history_keys.get(key_hash)
            if entry is None:
                return None
            if entry["project_id"] != project_id \
                    or entry["action"] != action:
                raise WritePathError(
                    "idempotency_conflict",
                    "même idempotency_key, autre action d'historique : "
                    "refusé, rien réexécuté")
            result = dict(entry["result"])
            result["replayed"] = True
            return result

    def _history_move(self, kind: str, project_id: str,
                      actor_id: str,
                      idempotency_key: Optional[str] = None) -> dict:
        project_id = _check_id("project_id", project_id)
        actor_id = _check_id("actor_id", actor_id)
        action = "undo" if kind == "history_undo" else "redo"
        replay = self.history_replay(project_id, action, actor_id,
                                     idempotency_key)
        if replay is not None:
            return replay
        with self._lock:
            project = self._check_writable(project_id)
            source = self._undo_stack if kind == "history_undo" \
                else self._redo_stack
            target = self._redo_stack if kind == "history_undo" \
                else self._undo_stack
            stack = source.setdefault(project_id, [])
            if not stack:
                raise WritePathError(
                    "undo_unavailable" if kind == "history_undo"
                    else "redo_unavailable",
                    "aucun lot à annuler" if kind == "history_undo"
                    else "aucun lot à refaire")
            current_state = project.history.state
            new_state = copy.deepcopy(stack[-1])
            new_source = copy.deepcopy(stack[:-1])
            new_target = copy.deepcopy(
                target.setdefault(project_id, [])) + [current_state]
            del new_target[:-_MAX_UNDO_DEPTH]
            new_revision = project.revision + 1
            undo_stack = new_source if kind == "history_undo" \
                else new_target
            redo_stack = new_target if kind == "history_undo" \
                else new_source
            result = {
                "project_id": project_id,
                "action": action,
                "result_revision": new_revision,
                "state_hash": _projection_hash(
                    project_state_for_plan(new_state)),
                "undo_depth": len(undo_stack),
                "redo_depth": len(redo_stack),
                "replayed": False,
            }
            key_hash = idempotency_key_hash(
                project_id, actor_id,
                f"history:{idempotency_key}") if idempotency_key else None
            try:
                self._journal.append_event({
                    "kind": kind,
                    "project_id": project_id,
                    "actor_id": actor_id,
                    "state": new_state,
                    "revision": new_revision,
                    "undo_stack": undo_stack,
                    "redo_stack": redo_stack,
                    "idempotency_key_hash": key_hash,
                    "result": result,
                })
            except Exception as exc:
                raise WritePathError(
                    "journal_error",
                    "journal indisponible : historique inchangé") from exc
            project.history = self._make_history(new_state)
            project.revision_offset = new_revision
            self._undo_stack[project_id] = undo_stack
            self._redo_stack[project_id] = redo_stack
            if key_hash is not None:
                self._history_keys[key_hash] = {
                    "project_id": project_id, "action": action,
                    "result": dict(result),
                }
            return result
