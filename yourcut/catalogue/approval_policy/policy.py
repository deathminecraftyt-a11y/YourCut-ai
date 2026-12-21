"""Prototype résolveur de politique d'approbation — logique pure, fail-closed.

Source : docs/catalogue/qa-plan-corrections-qa-qa-bde.md §5 (résolveur),
plan-agent-loop-approbation.md (niveaux plan/enhanced, jamais de mint ici),
synthese-integration-v2.md (critère : envoi externe / visibilité publique /
destruction = renforcée).

Non câblé : aucun import du code produit, aucune émission de preuve, aucun
réseau, aucun secret. Le niveau est fonction de (outil, arguments, état
cible) — jamais du seul nom d'outil pour les outils discriminés. Tout cas
inconnu, incomplet ou ambigu est REFUSÉ (PolicyRefusal), jamais rétrogradé.

Jokers : `automation_rule_*` / `project_archive_*` ne sont pas des motifs
acceptés. Seuls les noms concrets énumérés dans DECLARED_POLICIES existent ;
un nom à joker ou non énuméré est refusé.
"""
from __future__ import annotations

import hashlib
import json
import math
import threading
from dataclasses import dataclass
from typing import Any, Callable, Mapping

POLICY_VERSION = "approval-policy/1"
LEVELS = ("none", "plan", "enhanced")
_LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}
_DOMAIN = b"yourcut.approval_policy.v1\n"
_SECRET_MARKERS = ("token", "password", "secret", "api_key", "apikey", "credential")
_MAX_QA_FILE_BYTES = 8 * 1024**3  # borne prototype du parseur qa_file_check


class PolicyRefusal(Exception):
    """Refus fail-closed, codé, sans donnée sensible dans le message."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Decision:
    tool: str
    level: str  # none | plan | enhanced
    policy_version: str
    binding_hash: str  # sha256 liant outil+niveau+arguments+état+plan+version
    reasons: tuple[str, ...]
    state_revision: int | None


# ---------------------------------------------------------------- canonique
def _canonical(value: Any, path: str = "$") -> Any:
    """Forme canonique JSON stricte ; tout type non prévu = refus."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise PolicyRefusal("non_finite_number")
        return value
    if isinstance(value, list):
        return [_canonical(v, path) for v in value]
    if isinstance(value, Mapping):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str) or not k:
                raise PolicyRefusal("invalid_key")
            if any(m in k.lower() for m in _SECRET_MARKERS):
                raise PolicyRefusal("secret_in_arguments")
            out[k] = _canonical(v, path)
        return out
    raise PolicyRefusal("unsupported_type")


def _hash(payload: Mapping[str, Any]) -> str:
    body = json.dumps(
        _canonical(dict(payload)), sort_keys=True, separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(_DOMAIN + body).hexdigest()


# ---------------------------------------------------------------- helpers
def _req_str(m: Mapping, key: str) -> str:
    v = m.get(key)
    if not isinstance(v, str) or not v.strip():
        raise PolicyRefusal(f"missing_{key}")
    return v


def _opt_bool(m: Mapping, key: str) -> bool | None:
    v = m.get(key)
    if v is None:
        return None
    if not isinstance(v, bool):
        raise PolicyRefusal(f"invalid_{key}")
    return v


def _revision(state: Mapping, *, required: bool) -> int | None:
    v = state.get("revision")
    if v is None:
        if required:
            raise PolicyRefusal("missing_state_revision")
        return None
    if not isinstance(v, int) or isinstance(v, bool) or v < 0:
        raise PolicyRefusal("invalid_state_revision")
    return v


def _max_level(*levels: str) -> str:
    return max(levels, key=_LEVEL_RANK.__getitem__)


# ---------------------------------------------------------------- politiques
# Chaque fonction retourne (niveau, raisons) ou lève PolicyRefusal.
_Policy = Callable[[Mapping, Mapping], tuple[str, tuple[str, ...]]]


def _publish_create(args: Mapping, state: Mapping):
    _req_str(args, "platform"); _req_str(args, "account_id"); _req_str(args, "render_id")
    visibility = args.get("visibility")
    if visibility not in ("draft", "private", "unlisted", "public"):
        raise PolicyRefusal("missing_or_invalid_visibility")
    schedule = args.get("schedule_at")
    if schedule is not None and not isinstance(schedule, str):
        raise PolicyRefusal("invalid_schedule_at")
    if visibility in ("unlisted", "public"):
        return "enhanced", ("external_visibility",)
    if schedule:  # brouillon/programmé privé : exposition future déjà décidée
        return "enhanced", ("scheduled_future_exposure",)
    return "plan", ("private_draft_no_external_send",)


def _publish_update(args: Mapping, state: Mapping):
    _req_str(args, "publish_id")
    _revision(state, required=True)
    current = state.get("current_visibility")
    if current not in ("draft", "private", "unlisted", "public", "scheduled"):
        raise PolicyRefusal("unknown_current_visibility")
    target = args.get("visibility", current)
    if target not in ("draft", "private", "unlisted", "public", "scheduled"):
        raise PolicyRefusal("invalid_visibility")
    if current in ("unlisted", "public", "scheduled"):
        return "enhanced", ("already_exposed",)
    if target in ("unlisted", "public", "scheduled") or args.get("schedule_at"):
        return "enhanced", ("transition_creates_exposure",)
    return "plan", ("private_draft_metadata_only",)


def _publish_cancel(args: Mapping, state: Mapping):
    _req_str(args, "publish_id"); _revision(state, required=True)
    return "enhanced", ("external_destruction",)


def _model_generation(args: Mapping, state: Mapping):
    """thumbnail_generate / publish_metadata_generate : consentement + coût."""
    source = args.get("model_source", state.get("model_source"))
    if source not in ("local_installed", "local_download_on_demand", "external"):
        raise PolicyRefusal("unknown_model_source")
    cost = args.get("estimated_cost_cents", state.get("estimated_cost_cents"))
    if cost is not None and (not isinstance(cost, int) or isinstance(cost, bool) or cost < 0):
        raise PolicyRefusal("invalid_cost")
    if source == "local_installed":
        if cost not in (None, 0):
            raise PolicyRefusal("local_model_with_cost")
        return "plan", ("local_installed_model",)
    # Téléchargé à la volée = source externe, pas « local » (QA §5.4).
    if _opt_bool(state, "provider_consented") is not True:
        raise PolicyRefusal("provider_not_consented")
    if cost is None:
        raise PolicyRefusal("cost_unknown")
    cap = state.get("cost_cap_cents")
    if not isinstance(cap, int) or isinstance(cap, bool) or cap < 0:
        raise PolicyRefusal("cost_cap_unknown")
    if cost > cap:
        raise PolicyRefusal("cost_over_cap")
    return "enhanced", ("external_model_or_download", "consented_within_cap")


def _job_priority_set(args: Mapping, state: Mapping):
    _req_str(args, "job_id")
    actor = _req_str(state, "actor_id")
    owner = _req_str(state, "job_owner_id")
    job_project = _req_str(state, "job_project_id")
    current_project = _req_str(state, "current_project_id")
    members = state.get("actor_project_ids")
    if not isinstance(members, list) or not all(isinstance(x, str) for x in members):
        raise PolicyRefusal("membership_unknown")
    if job_project not in members:
        raise PolicyRefusal("not_project_member")
    if owner == actor and job_project == current_project:
        return "plan", ("own_job_current_project",)
    return "enhanced", ("other_owner_or_project",)


def _qa_file_check(args: Mapping, state: Mapping):
    if any(k in args for k in ("path", "url", "file_ref", "file_path")):
        raise PolicyRefusal("raw_path_or_url_refused")
    _req_str(args, "asset_id")
    if _req_str(state, "asset_project_id") != _req_str(state, "project_id"):
        raise PolicyRefusal("asset_not_in_project")
    # Asset remplacé entre import et contrôle : l'empreinte doit correspondre.
    if _req_str(args, "expected_asset_hash") != _req_str(state, "asset_hash"):
        raise PolicyRefusal("asset_replaced_since_import")
    size = state.get("file_size_bytes")
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        raise PolicyRefusal("file_size_unknown")
    if size > _MAX_QA_FILE_BYTES:
        raise PolicyRefusal("file_too_large_for_parser")
    return "none", ("project_asset_hash_bound_bounded_parse",)


def _template_apply(args: Mapping, state: Mapping):
    _req_str(args, "template_id")
    # Le critère « source externe » porte sur la DÉFINITION du template.
    definition = state.get("template_definition")
    if not isinstance(definition, Mapping):
        raise PolicyRefusal("template_definition_unknown")
    _req_str(definition, "definition_hash")
    source = definition.get("source")
    if source not in ("internal", "external", "url"):
        raise PolicyRefusal("template_source_unknown")
    refs = definition.get("external_refs", [])
    if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs):
        raise PolicyRefusal("invalid_external_refs")
    level, reasons = "plan", ["internal_template"]
    if source != "internal" or refs:
        if _opt_bool(state, "template_source_consented") is not True:
            raise PolicyRefusal("template_source_not_consented")
        level, reasons = "enhanced", ["template_embeds_external_source"]
    if args.get("destination") == "external":
        level = _max_level(level, "enhanced"); reasons.append("external_destination")
    elif args.get("destination") not in (None, "internal"):
        raise PolicyRefusal("invalid_destination")
    return level, tuple(reasons)


_AUTOMATION_ACTIONS = {
    "render_create": "plan", "template_apply": "plan", "export_create": "plan",
    "publish_create": "enhanced", "publish_cancel": "enhanced",
    "project_archive_create": "enhanced", "share_link_create": "enhanced",
}


def _automation_rule_create(args: Mapping, state: Mapping):
    actions = args.get("actions")
    if not isinstance(actions, list) or not actions:
        raise PolicyRefusal("missing_rule_actions")
    level = "plan"
    for action in actions:
        if action not in _AUTOMATION_ACTIONS:  # action inconnue/joker = refus
            raise PolicyRefusal("unknown_rule_action")
        level = _max_level(level, _AUTOMATION_ACTIONS[action])
    return level, ("rule_level_is_max_of_actions",)


def _project_archive_create(args: Mapping, state: Mapping):
    dest = args.get("destination")
    if dest == "internal":
        return "plan", ("internal_archive",)
    if dest == "external":
        return "enhanced", ("external_archive_destination",)
    raise PolicyRefusal("missing_or_invalid_destination")


def _project_archive_restore(args: Mapping, state: Mapping):
    _req_str(args, "archive_id"); _revision(state, required=True)
    return "enhanced", ("restore_overwrites_state",)


def _read_only(args: Mapping, state: Mapping):
    return "none", ("read_only",)


# Registre de CODE nom concret -> fonction. Aucun motif, aucun joker.
POLICIES: dict[str, _Policy] = {
    "publish_create": _publish_create,
    "publish_update": _publish_update,
    "publish_cancel": _publish_cancel,
    "publish_list": _read_only,
    "thumbnail_generate": _model_generation,
    "publish_metadata_generate": _model_generation,
    "job_priority_set": _job_priority_set,
    "qa_file_check": _qa_file_check,
    "template_apply": _template_apply,
    "template_list": _read_only,
    "automation_rule_create": _automation_rule_create,
    "automation_rule_list": _read_only,
    "automation_rule_check": _read_only,
    "project_archive_create": _project_archive_create,
    "project_archive_list": _read_only,
    "project_archive_restore": _project_archive_restore,
}

# Déclaration (ce qu'un registre JSON porterait) : doit égaler le code.
DECLARED_POLICIES: dict[str, str] = {name: POLICY_VERSION for name in POLICIES}


def validate_registry(declared: Mapping[str, str] | None = None) -> None:
    """Échec si déclaré sans implémentation, implémenté sans déclaration,
    version divergente, ou nom à joker des deux côtés (QA §5.1/§5.5)."""
    declared = DECLARED_POLICIES if declared is None else declared
    for name in list(declared) + list(POLICIES):
        if not isinstance(name, str) or "*" in name or "?" in name:
            raise PolicyRefusal("wildcard_tool_name")
    if set(declared) != set(POLICIES):
        raise PolicyRefusal("registry_declared_implemented_mismatch")
    if any(v != POLICY_VERSION for v in declared.values()):
        raise PolicyRefusal("registry_version_mismatch")


def resolve(tool: Any, arguments: Any, state: Any, plan: Any) -> Decision:
    """(outil, arguments, état, plan) -> Decision, ou PolicyRefusal.

    Le hash lie outil + niveau + arguments + état + plan + version de
    politique : deux états différents au même niveau donnent deux hash
    différents (QA §5.2) — une approbation ne vaut que pour ce hash.
    """
    validate_registry()
    if not isinstance(tool, str) or "*" in tool or "?" in tool:
        raise PolicyRefusal("wildcard_tool_name")
    policy = POLICIES.get(tool)
    if policy is None:
        raise PolicyRefusal("unknown_tool_not_enumerated")
    if not isinstance(arguments, Mapping) or not isinstance(state, Mapping):
        raise PolicyRefusal("arguments_and_state_required")
    if not isinstance(plan, Mapping) or not isinstance(plan.get("plan_id"), str) \
            or not plan["plan_id"].strip():
        raise PolicyRefusal("plan_required")
    args_c, state_c, plan_c = _canonical(dict(arguments)), _canonical(dict(state)), _canonical(dict(plan))
    level, reasons = policy(args_c, state_c)
    if level not in LEVELS:
        raise PolicyRefusal("invalid_level")
    revision = _revision(state_c, required=False)
    binding = _hash({
        "policy_version": POLICY_VERSION, "tool": tool, "level": level,
        "arguments": args_c, "state": state_c, "plan": plan_c,
    })
    return Decision(tool, level, POLICY_VERSION, binding, tuple(reasons), revision)


# ------------------------------------------------- réévaluation atomique (simulée)
class SimulatedRevisionStore:
    """Simulation CAS : l'état vit derrière un verrou, révision monotone.

    Ferme la fenêtre réévaluation→envoi (QA §5.3) dans la simulation :
    réévaluation, comparaison du hash et transition ont lieu sous le même
    verrou ; un `publish_update` concurrent ne peut pas s'intercaler.
    Ce n'est PAS le magasin réel (lot d'intégration), seulement le contrat.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: dict[str, tuple[int, dict]] = {}

    def put(self, key: str, state: Mapping) -> int:
        with self._lock:
            rev = self._items.get(key, (-1, {}))[0] + 1
            self._items[key] = (rev, dict(_canonical(dict(state)), revision=rev))
            return rev

    def snapshot(self, key: str) -> dict:
        with self._lock:
            if key not in self._items:
                raise PolicyRefusal("state_not_found")
            return dict(self._items[key][1])

    def execute_if_unchanged(self, decision: Decision, key: str,
                             arguments: Mapping, plan: Mapping,
                             transition: Callable[[dict], Mapping]) -> Decision:
        """Réévalue sur l'état COURANT et transitionne atomiquement.

        Refus sans aucune mutation si : révision changée, niveau réévalué
        différent, ou hash différent de la décision approuvée. L'effet
        (`transition`) n'est appelé qu'après ces contrôles, sous verrou ;
        s'il lève, rien n'est muté.
        """
        with self._lock:
            if key not in self._items:
                raise PolicyRefusal("state_not_found")
            rev, current = self._items[key]
            if decision.state_revision is not None and decision.state_revision != rev:
                raise PolicyRefusal("state_revision_changed")
            fresh = resolve(decision.tool, arguments, current, plan)
            if fresh.level != decision.level:
                raise PolicyRefusal("level_changed_on_reevaluation")
            if fresh.binding_hash != decision.binding_hash:
                raise PolicyRefusal("binding_hash_changed")
            new_state = transition(dict(current))  # peut lever : rien muté
            if not isinstance(new_state, Mapping):
                raise PolicyRefusal("invalid_transition_result")
            new_rev = rev + 1
            self._items[key] = (new_rev, dict(_canonical(dict(new_state)), revision=new_rev))
            return fresh
