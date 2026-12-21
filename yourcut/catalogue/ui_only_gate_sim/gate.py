"""Prototype — garde ``ui_only`` collaboration / marketplace, SIMULÉ.

Logique pure, non câblée : rien ici n'est importé par le serveur MCP,
aucun outil n'est enregistré, aucun ``tools/list`` réel n'est lu.
Voir ``docs/catalogue/ui-only-gate-sim.md``.

Règles simulées (sources : ``plan-lots-hk.md`` lots J/K,
``decisions-nlox-v3.md`` P1-4, P1-9, P1-10, P1-11 — décisions
**non prises** à la date du prototype) :

1. Familles collaboration (``collab_*``, ``comment_*``,
   ``share_link_*``, ``presence_*``) et marketplace/plugins
   (``marketplace_*``, ``plugin_*``) **absentes de ``tools/list``**
   tant que la décision correspondante (P1-9 / P1-11) n'est pas
   prise, et toujours absentes en option A (``ui_only``) pour la
   collaboration comme pour l'installation.
2. Lectures marketplace (liste fermée : ``marketplace_item_list``,
   ``plugin_list``) visibles seulement si décision prise (A ou B),
   opt-in explicite et noms gelés (étape 0).
3. Installation par l'IA interdite sauf conjonction complète :
   P1-11 = B, opt-in, noms gelés, système de signature prêt,
   sandbox prête, programme licences vérifié, identité et
   approbation signée prêtes, signature de
   **cet** artefact vérifiée, licence de **cet** artefact vérifiée,
   présence humaine (approbation renforcée). Un seul manque = refus.
   L'installation humaine en UI (chemin A) exige signature et
   licence de l'artefact ; un artefact non signé/altéré est refusé
   pour tout acteur.
4. Partage et publication exigent une présence humaine explicite.
   L'envoi de publication exige en plus l'acteur humain UI
   (P1-10 A : l'IA prépare le paquet, l'utilisateur envoie) ;
   ``publish_prepare`` reste ouvert à l'IA.
5. Collaboration IA (option B) seulement après identité (P0-8),
   approbation signée (P0-3) et cloud (P1-4 = B), et seulement
   pour des noms explicitement enregistrés au gel — aucun nom
   collab n'est inventé ici, l'ensemble par défaut est vide.

Fail-closed partout : état par défaut = tout fermé ; booléens
stricts (``1``, ``"true"``, ``"yes"`` refusés, seul ``True`` vaut
vrai) ; clés inconnues refusées dans les mappings ; action, acteur
ou outil inconnu = refus ; nom non canonique = refus ; doublon
dans ``tools/list`` = refus. Les ``reasons`` sont un diagnostic
**interne** (ils décrivent l'état des prérequis) : ne pas les
exposer tels quels à un tiers (oracle).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

_NAME_RE = re.compile(r"(?:yourcut\.)?[a-z][a-z0-9_]*\Z")

COLLAB_PREFIXES = ("collab_", "comment_", "share_link_", "presence_")
MARKETPLACE_PREFIXES = ("marketplace_", "plugin_")

#: Seules lectures marketplace connues du plan de registre (lot K).
MARKETPLACE_READ_TOOLS = frozenset({"marketplace_item_list", "plugin_list"})
#: Écritures marketplace/plugins : jamais côté IA en option A.
MARKETPLACE_WRITE_TOOLS = frozenset({
    "marketplace_item_install", "plugin_install",
    "plugin_update", "plugin_remove",
})

_ACTORS = frozenset({"ai_mcp", "human_ui"})
_ACTIONS = frozenset({
    "marketplace_read", "marketplace_install", "plugin_install",
    "plugin_update", "plugin_remove",
    "share_link_create", "collab_comment_create",
    "publish_prepare", "publish_send",
})
_INSTALL_ACTIONS = frozenset({
    "marketplace_install", "plugin_install",
    "plugin_update", "plugin_remove",
})
_BOOL_STATE_FIELDS = (
    "marketplace_opt_in", "names_frozen", "identity_ready",
    "signed_approval_ready", "cloud_ready", "signature_system_ready",
    "sandbox_ready", "licences_programme_verified",
)
_BOOL_REQUEST_FIELDS = (
    "human_present", "artefact_signature_verified",
    "artefact_licence_verified",
)


class GateRefusal(Exception):
    """Entrée structurellement invalide : refus fail-closed codé."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Decision:
    """Verdict du validateur. ``allowed`` seul fait foi."""

    allowed: bool
    code: str
    reasons: tuple = ()

    def __bool__(self) -> bool:  # évite ``if decision:`` trompeur
        return self.allowed


def _refuse(code: str, reasons: Iterable[str] = ()) -> Decision:
    return Decision(False, code, tuple(reasons))


def _allow(code: str = "allowed") -> Decision:
    return Decision(True, code, ())


def _check_bool(name: str, value: Any) -> None:
    if type(value) is not bool:
        raise GateRefusal(f"invalid_bool:{name}")


def _check_decision(name: str, value: Any) -> None:
    if value is not None and value not in ("A", "B"):
        raise GateRefusal(f"invalid_decision:{name}")


def bare_name(tool: Any) -> Optional[str]:
    """Nom canonique sans préfixe ``yourcut.``, ou ``None`` si invalide."""
    if not isinstance(tool, str) or not _NAME_RE.fullmatch(tool):
        return None
    return tool[len("yourcut."):] if tool.startswith("yourcut.") else tool


def family_of(tool: Any) -> Optional[str]:
    """``collab`` / ``marketplace`` / ``None`` (hors périmètre/invalide)."""
    name = bare_name(tool)
    if name is None:
        return None
    if name.startswith(COLLAB_PREFIXES):
        return "collab"
    if name.startswith(MARKETPLACE_PREFIXES):
        return "marketplace"
    return None


@dataclass(frozen=True)
class GateState:
    """État des décisions et prérequis. Défaut = tout fermé.

    ``p1_9`` / ``p1_11`` : ``None`` (non prise), ``"A"`` (``ui_only``)
    ou ``"B"`` (opt-in renforcé). ``collab_registered_tools`` : noms
    collab gelés/enregistrés explicitement ; vide par défaut, donc
    aucun outil collab visible même en B sans gel explicite.
    """

    p1_9: Optional[str] = None
    p1_11: Optional[str] = None
    marketplace_opt_in: bool = False
    names_frozen: bool = False
    identity_ready: bool = False
    signed_approval_ready: bool = False
    cloud_ready: bool = False
    signature_system_ready: bool = False
    sandbox_ready: bool = False
    licences_programme_verified: bool = False
    collab_registered_tools: frozenset = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        _check_decision("p1_9", self.p1_9)
        _check_decision("p1_11", self.p1_11)
        for name in _BOOL_STATE_FIELDS:
            _check_bool(name, getattr(self, name))
        tools = self.collab_registered_tools
        if not isinstance(tools, (frozenset, set, tuple, list)):
            raise GateRefusal("invalid_collab_registered_tools")
        normalized = set()
        for tool in tools:
            name = bare_name(tool)
            if name is None or family_of(name) != "collab":
                raise GateRefusal("invalid_collab_registered_tools")
            normalized.add(name)
        object.__setattr__(
            self, "collab_registered_tools", frozenset(normalized))

    @classmethod
    def from_mapping(cls, data: Any) -> "GateState":
        """Construit depuis un mapping non fiable, clés fermées."""
        if not isinstance(data, Mapping):
            raise GateRefusal("invalid_state")
        allowed = {"p1_9", "p1_11", "collab_registered_tools",
                   *_BOOL_STATE_FIELDS}
        unknown = set(data) - allowed
        if unknown:
            raise GateRefusal("unknown_state_key")
        return cls(**dict(data))


@dataclass(frozen=True)
class GateRequest:
    """Une action demandée. Défauts = aucune preuve fournie."""

    action: str
    actor: str
    tool: Optional[str] = None
    human_present: bool = False
    artefact_signature_verified: bool = False
    artefact_licence_verified: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.action, str) or self.action not in _ACTIONS:
            raise GateRefusal("unknown_action")
        if not isinstance(self.actor, str) or self.actor not in _ACTORS:
            raise GateRefusal("unknown_actor")
        for name in _BOOL_REQUEST_FIELDS:
            _check_bool(name, getattr(self, name))
        if self.tool is not None and bare_name(self.tool) is None:
            raise GateRefusal("invalid_tool_name")

    @classmethod
    def from_mapping(cls, data: Any) -> "GateRequest":
        if not isinstance(data, Mapping):
            raise GateRefusal("invalid_request")
        allowed = {"action", "actor", "tool", *_BOOL_REQUEST_FIELDS}
        if set(data) - allowed:
            raise GateRefusal("unknown_request_key")
        if "action" not in data or "actor" not in data:
            raise GateRefusal("missing_request_field")
        return cls(**dict(data))


def _collab_missing(state: GateState) -> list:
    missing = []
    if state.p1_9 is None:
        missing.append("decision_p1_9_pending")
    elif state.p1_9 != "B":
        missing.append("collab_ui_only")
    if not state.names_frozen:
        missing.append("names_not_frozen")
    if not state.identity_ready:
        missing.append("identity_not_ready")
    if not state.signed_approval_ready:
        missing.append("signed_approval_not_ready")
    if not state.cloud_ready:
        missing.append("cloud_not_ready")
    return missing


def _marketplace_read_missing(state: GateState) -> list:
    missing = []
    if state.p1_11 is None:
        missing.append("decision_p1_11_pending")
    if not state.marketplace_opt_in:
        missing.append("marketplace_opt_in_missing")
    if not state.names_frozen:
        missing.append("names_not_frozen")
    return missing


def _marketplace_write_missing(state: GateState) -> list:
    missing = []
    if state.p1_11 is None:
        missing.append("decision_p1_11_pending")
    elif state.p1_11 != "B":
        missing.append("marketplace_install_ui_only")
    if not state.marketplace_opt_in:
        missing.append("marketplace_opt_in_missing")
    if not state.names_frozen:
        missing.append("names_not_frozen")
    if not state.signature_system_ready:
        missing.append("signature_system_not_ready")
    if not state.sandbox_ready:
        missing.append("sandbox_not_ready")
    if not state.licences_programme_verified:
        missing.append("licences_not_verified")
    # Approbation renforcée (option B) : identité + approbation signée.
    if not state.identity_ready:
        missing.append("identity_not_ready")
    if not state.signed_approval_ready:
        missing.append("signed_approval_not_ready")
    return missing


def tool_visibility(tool: Any, state: GateState) -> Decision:
    """Cet outil peut-il apparaître dans ``tools/list`` (côté IA) ?"""
    if not isinstance(state, GateState):
        return _refuse("invalid_state")
    name = bare_name(tool)
    if name is None:
        return _refuse("invalid_tool_name")
    family = family_of(name)
    if family is None:
        return _allow("out_of_scope")
    if family == "collab":
        missing = _collab_missing(state)
        if name not in state.collab_registered_tools:
            missing.append("collab_tool_not_registered")
        if missing:
            return _refuse("collab_tool_hidden", missing)
        return _allow()
    # marketplace / plugins : liste fermée, tout autre nom refusé.
    if name in MARKETPLACE_READ_TOOLS:
        missing = _marketplace_read_missing(state)
        if missing:
            return _refuse("marketplace_read_hidden", missing)
        return _allow()
    if name in MARKETPLACE_WRITE_TOOLS:
        missing = _marketplace_write_missing(state)
        if missing:
            return _refuse("marketplace_write_hidden", missing)
        return _allow()
    return _refuse("unknown_marketplace_tool")


def visible_tools(tools: Any, state: GateState) -> tuple:
    """Filtre défensif pour l'exposition : ne garde que l'autorisé.

    Entrée non itérable ou état invalide = tuple vide (fail-closed).
    Les doublons autorisés ne sont gardés qu'une fois.
    """
    if not isinstance(state, GateState):
        return ()
    if isinstance(tools, (str, bytes)) or not isinstance(tools, Iterable):
        return ()
    kept, seen = [], set()
    for tool in tools:
        name = bare_name(tool)
        if name is None or name in seen:
            continue
        if tool_visibility(tool, state).allowed:
            kept.append(tool)
            seen.add(name)
    return tuple(kept)


def validate_tools_list(tools: Any, state: GateState) -> Decision:
    """Audit d'un ``tools/list`` : refuse si un outil interdit y figure.

    Contrairement à ``visible_tools`` (filtre), ceci détecte la fuite
    au lieu de la masquer. Doublons et entrées invalides = refus.
    """
    if not isinstance(state, GateState):
        return _refuse("invalid_state")
    if isinstance(tools, (str, bytes)) or not isinstance(tools, Iterable):
        return _refuse("invalid_tools_list")
    seen, offenders = set(), []
    for tool in tools:
        name = bare_name(tool)
        if name is None:
            offenders.append("invalid_tool_name")
            continue
        if name in seen:
            offenders.append(f"duplicate:{name}")
            continue
        seen.add(name)
        verdict = tool_visibility(tool, state)
        if not verdict.allowed:
            offenders.append(f"{name}:{verdict.code}")
    if offenders:
        return _refuse("tools_list_leak", offenders)
    return _allow()


def authorize(request: Any, state: GateState) -> Decision:
    """Autorise ou refuse une action. Ne lève jamais : refus codé."""
    if not isinstance(state, GateState):
        return _refuse("invalid_state")
    if isinstance(request, Mapping):
        try:
            request = GateRequest.from_mapping(request)
        except GateRefusal as exc:
            return _refuse(exc.code)
    if not isinstance(request, GateRequest):
        return _refuse("invalid_request")

    action, actor = request.action, request.actor

    if action == "publish_prepare":
        return _allow()  # P1-10 A : préparer un paquet, pas envoyer.

    if action == "publish_send":
        missing = []
        if not request.human_present:
            missing.append("human_presence_required")
        if actor != "human_ui":
            missing.append("publish_requires_human_actor")
        if missing:
            return _refuse("publish_refused", missing)
        return _allow()

    if action == "marketplace_read":
        tool = request.tool
        if tool is not None and bare_name(tool) not in \
                MARKETPLACE_READ_TOOLS:
            return _refuse("marketplace_read_refused",
                           ["read_tool_not_in_closed_list"])
        if actor == "human_ui":
            return _allow()  # catalogue UI : chemin ui_only.
        if tool is None:
            return _refuse("marketplace_read_refused",
                           ["read_tool_not_in_closed_list"])
        verdict = tool_visibility(tool, state)
        if not verdict.allowed:
            return _refuse("marketplace_read_refused", verdict.reasons)
        return _allow()

    if action in _INSTALL_ACTIONS:
        # Liaison action <-> outil : pas d'installation sous un autre nom.
        if request.tool is not None and bare_name(request.tool) != action:
            return _refuse("install_refused", ["tool_action_mismatch"])
        # Artefact non signé ou licence non vérifiée : refus pour tous.
        missing = []
        if not request.artefact_signature_verified:
            missing.append("artefact_signature_not_verified")
        if not request.artefact_licence_verified:
            missing.append("artefact_licence_not_verified")
        if actor == "human_ui":
            if not request.human_present:
                missing.append("human_presence_required")
            if missing:
                return _refuse("install_refused", missing)
            return _allow()  # installation humaine UI (chemin A).
        missing = _marketplace_write_missing(state) + missing
        if not request.human_present:
            missing.append("human_presence_required")
        if missing:
            return _refuse("ai_install_refused", missing)
        return _allow()

    if action in ("share_link_create", "collab_comment_create"):
        if action == "share_link_create" and request.tool is not None \
                and bare_name(request.tool) != "share_link_create":
            return _refuse("collab_refused", ["tool_action_mismatch"])
        missing = []
        if action == "share_link_create" and not request.human_present:
            missing.append("human_presence_required")
        if actor == "human_ui" and not request.human_present:
            missing.append("human_presence_required")
        if actor == "human_ui":
            # Lien partagé live : hébergement + sessions réelles, sinon
            # UI construite mais live fermé (lots J, P1-4 A).
            if not state.cloud_ready:
                missing.append("cloud_not_ready")
            if not state.identity_ready:
                missing.append("identity_not_ready")
        else:
            missing += _collab_missing(state)
            tool = request.tool or (
                "share_link_create" if action == "share_link_create"
                else None)
            if tool is None or bare_name(tool) not in \
                    state.collab_registered_tools:
                missing.append("collab_tool_not_registered")
        if missing:
            return _refuse("collab_refused", missing)
        return _allow()

    return _refuse("unknown_action")  # inatteignable, fail-closed.
