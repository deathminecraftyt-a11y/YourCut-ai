"""Scopes MCP Quantum pour YourCut et modèle de consentement (tâche 31).

Contrat (docs/taches20/t16-a.md lot 1,
docs/audit-craft/etape8-mcp-scopes-guide.md §1-2) :

- un seul MCP Quantum, une seule page d'auth : ``yourcut`` s'ajoute à
  l'énumération des services existants, sans nouveau mécanisme ;
- ``quantum:yourcut:read`` lit projets/timelines/assets/aperçus/QA,
  ``quantum:yourcut:write`` modifie et rend et **inclut read**,
  ``quantum:full`` inclut yourcut (et les autres services) ;
- ``tools/list`` est filtré par scopes : sans le scope requis, un outil
  ``yourcut.*`` n'est ni listé ni appelable (défaut = refus) ;
- consentement : Tout accepter / Tout refuser / Choisir (par service,
  lecture ou écriture), jamais au-delà des scopes demandés ;
- **scope ≠ approbation** : un scope accordé, même ``quantum:full``, ne
  vaut jamais approbation d'une écriture. Toute écriture exige en plus
  l'approbation explicite de l'utilisateur sur le plan exact
  (``plan_preview`` + hash, couche plan) ; import, rendu et génération
  de voix exigent une approbation renforcée distincte. Ce module ne
  connaît aucun champ « approuvé » qu'une IA pourrait se donner.

Ce module est pur : aucun réseau, aucun compte, aucun secret. Il classe
les outils ``yourcut.*`` enregistrés (lecture de base + canoniques
lecture et music_analyze hors cœur ; ``plan_preview`` en scope
write, écritures de base, canoniques écriture en approbation
renforcée signée et ``clip_speed_set``/``text_update`` en
approbation de plan — l'approbation des kinds sensibles est
enforced par le gestionnaire de jobs, pas par le scope) et refuse
tout outil ``yourcut.*`` inconnu plutôt que de le laisser passer
sans scope.
Les 4 canoniques publish_* sont dans cette table (34/34 branchés,
2026-12-22) : ``publish_create`` = paquet local approuvé renforcé
(aucun envoi), ``publish_metric_get`` lecture et
``publish_update``/``publish_cancel`` écriture renforcée refusent
``connector_unavailable`` sans connecteur hôte + step-up en ligne.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional

from yourcut.mcp.guard import is_raw_dispatch_name

__all__ = [
    "APPROVAL_ENHANCED",
    "APPROVAL_NONE",
    "APPROVAL_PLAN",
    "CONSENT_ALL",
    "CONSENT_CHOOSE",
    "CONSENT_LABELS_FR",
    "CONSENT_REFUSE",
    "SCOPE_FULL",
    "SCOPE_READ",
    "SCOPE_WRITE",
    "SERVICES",
    "PUBLISH_APPROVAL_SCOPE",
    "PUBLISH_TOOL_APPROVAL",
    "PUBLISH_TOOL_SCOPES",
    "TOOL_APPROVAL",
    "TOOL_SCOPES",
    "AccessDecision",
    "ConsentChoice",
    "InsufficientScope",
    "ScopeError",
    "UnknownToolError",
    "authorize_tool",
    "consent_options",
    "expand_scopes",
    "filter_tools_list",
    "has_scope",
    "parse_scope",
    "required_scope",
    "resolve_consent",
    "validate_scopes",
]

SCOPE_READ = "quantum:yourcut:read"
SCOPE_WRITE = "quantum:yourcut:write"
SCOPE_FULL = "quantum:full"

# Énumération des services du MCP Quantum (t16-a lot 1) : yourcut rejoint
# les services existants, même page d'auth, même écran de consentement.
SERVICES = ("hub", "releases", "chat", "wiki", "search", "ecosystem",
            "yourcut")
_ACCESSES = ("read", "write")

_SCOPE_RE = re.compile(r"^quantum:([a-z][a-z0-9_]*):(read|write)$")
_TOOL_RE = re.compile(r"^yourcut\.[a-z][a-z0-9_]*$")

# Libellés FR de l'écran de consentement. YourCut : libellés imposés par
# t16-a/étape 8 §1. Les autres services suivent le même gabarit.
CONSENT_LABELS_FR: Mapping[str, Mapping[str, str]] = MappingProxyType({
    "hub": MappingProxyType({
        "read": "Hub Quantum — lire vos skills",
        "write": "Hub Quantum — modifier vos skills"}),
    "releases": MappingProxyType({
        "read": "Releases Quantum — lire les versions",
        "write": "Releases Quantum — publier des versions"}),
    "chat": MappingProxyType({
        "read": "Quantum AI — lire vos conversations",
        "write": "Quantum AI — écrire dans vos conversations"}),
    "wiki": MappingProxyType({
        "read": "Wiki-AI — lire vos articles",
        "write": "Wiki-AI — modifier vos articles"}),
    "search": MappingProxyType({
        "read": "Quantum Search — lire vos données de navigation",
        "write": "Quantum Search — modifier vos données de navigation"}),
    "ecosystem": MappingProxyType({
        "read": "Écosystème Quantum — lire l'état des services",
        "write": "Écosystème Quantum — modifier l'état des services"}),
    "yourcut": MappingProxyType({
        "read": "YourCut AI — lire vos projets de montage",
        "write": "YourCut AI — modifier et rendre vos projets de montage"}),
})

# Niveaux d'approbation, indépendants du scope (scope ≠ approbation).
APPROVAL_NONE = "none"          # lecture, plan_preview (dry-run)
APPROVAL_PLAN = "plan"          # écriture : plan exact approuvé + hash
APPROVAL_ENHANCED = "enhanced"  # approbation distincte et nommée en plus

_READ_TOOLS = (
    "yourcut.project_list", "yourcut.project_get", "yourcut.timeline_get",
    "yourcut.asset_list", "yourcut.asset_probe", "yourcut.effect_catalog",
    "yourcut.transition_catalog", "yourcut.history_list",
    "yourcut.render_status", "yourcut.qa_report", "yourcut.preview_frame",
    "yourcut.preview_contact_sheet", "yourcut.audio_waveform",
    "yourcut.captions_get", "yourcut.job_status", "yourcut.job_list",
)
# Canoniques branchés vagues 1+2+3 (tâche 6, registry_tools.BRANCHED) :
# lecture = approbation aucune ; écriture vague 2 = approbation
# renforcée signée (génération/rendu, comme render_create). Tout
# ajout exige adaptateur réel + schéma typé + test par outil +
# entrée registre « branche ».
_CANONICAL_READ_TOOLS = (
    "yourcut.template_list", "yourcut.preset_list",
    "yourcut.qa_catalog_list", "yourcut.qa_check",
    "yourcut.qa_file_check", "yourcut.render_estimate_size",
    "yourcut.render_estimate_time", "yourcut.export_preview",
    "yourcut.lut_list", "yourcut.lut_diff_get",
    "yourcut.color_scope_list", "yourcut.audio_meter_list",
    "yourcut.publish_list", "yourcut.publish_metric_get",
    "yourcut.music_analyze",  # hors cœur I, lecture seule
    # P0-3 QA (hors cœur I, lecture ; planche = cache QA local seul).
    "yourcut.qa_sync", "yourcut.qa_freeze_check",
    "yourcut.qa_contact_sheet_generate",
    "yourcut.asset_scene_list",  # P2-9 hors cœur I, lecture seule
    # SoundCraft DAW (2026-12-23), lecture.
    "yourcut.audio_session_get", "yourcut.audio_plugin_list",
    "yourcut.audio_command_list",
    # Texte (vague 2, hors cœur texte), lecture, approbation aucune.
    "yourcut.text_list", "yourcut.text_get",
    # Proxies natifs bundle (L15), lecture.
    "yourcut.asset_proxy_status",
    # Multicam L16, lecture, approbation aucune.
    "yourcut.multicam_get",
)
_CANONICAL_WRITE_TOOLS = (
    "yourcut.audio_ducking_create",
    "yourcut.audio_dialogue_restore_create",
    "yourcut.audio_normalize_create", "yourcut.thumbnail_generate",
    "yourcut.render_batch_create",
    # Vague 4 (2026-12-22) : approbation renforcée signée.
    "yourcut.lut_apply", "yourcut.color_match_apply",
    "yourcut.template_render_create", "yourcut.interchange_import",
    "yourcut.preset_create", "yourcut.preset_delete",
    "yourcut.publish_metadata_generate",
    "yourcut.captions_generate", "yourcut.voice_synthesize",
    # Écritures de plan (opérations core), pas renforcées.
    "yourcut.clip_speed_set", "yourcut.text_update",
    # File de jobs : write sans approbation, comme job_cancel.
    "yourcut.job_priority_set",
    # Publication P1-10 A : paquet local (create) + refus sans
    # connecteur (update/cancel), approbation renforcée.
    "yourcut.publish_create", "yourcut.publish_update",
    "yourcut.publish_cancel",
    # SoundCraft DAW (2026-12-23) : approbation renforcée.
    "yourcut.audio_session_create",
    "yourcut.audio_session_update",
    "yourcut.audio_bounce_create",
    # Proxies natifs bundle (L15) : coût CPU + bascule de lecture,
    # approbation renforcée (via _CANONICAL_ENHANCED_TOOLS).
    "yourcut.asset_proxy_create", "yourcut.asset_proxy_toggle",
    # Multicam L16 : sync CPU + écriture timeline, renforcée.
    "yourcut.multicam_create",
)
_CANONICAL_PLAN_TOOLS = frozenset({
    "yourcut.clip_speed_set", "yourcut.text_update"})
_CANONICAL_JOB_TOOLS = frozenset({"yourcut.job_priority_set"})
_CANONICAL_ENHANCED_TOOLS = frozenset(
    t for t in _CANONICAL_WRITE_TOOLS
    if t not in _CANONICAL_PLAN_TOOLS
    and t not in _CANONICAL_JOB_TOOLS)
# plan_preview ne modifie rien mais exige write : un client lecture seule
# ne fabrique pas de plans approuvables (précédent chat.message_draft).
_WRITE_TOOLS = (
    "yourcut.plan_preview", "yourcut.project_create",
    "yourcut.asset_import", "yourcut.timeline_apply_operations",
    "yourcut.clip_split", "yourcut.clip_trim", "yourcut.clip_move",
    "yourcut.transition_set", "yourcut.effect_add",
    "yourcut.effect_update", "yourcut.keyframe_set",
    "yourcut.audio_mix_update", "yourcut.captions_update",
    "yourcut.color_update", "yourcut.voice_generate",
    "yourcut.render_create", "yourcut.export_interchange",
    "yourcut.lottie_import", "yourcut.lottie_export",
    "yourcut.history_undo", "yourcut.history_redo",
    "yourcut.project_snapshot", "yourcut.job_start",
    "yourcut.job_cancel",
)
# Audit MCP unique 2026-12-26 : 17 candidats hors cœur + 8 surfaces
# CLI branchés (extra_tools). Lectures sans approbation, écritures en
# approbation renforcée (voir _ENHANCED_TOOLS).
_EXTRA_READ_TOOLS = (
    "yourcut.collab_member_list", "yourcut.collab_permission_check",
    "yourcut.comment_list", "yourcut.share_link_list",
    "yourcut.marketplace_item_list", "yourcut.plugin_list",
    "yourcut.system_capability_list",
    "yourcut.integration_account_list",
    "yourcut.community_item_list", "yourcut.community_item_get",
    "yourcut.asset_deposit_list", "yourcut.asset_credit_get",
    "yourcut.asset_proof_get", "yourcut.stock_search",
    "yourcut.source_catalog_list",
    # Lot21 automatisation : journal en lecture.
    "yourcut.automation_log_list",
    # Lot 12 lectures (420/480).
    "yourcut.text_preset_list", "yourcut.color_grade_version_list",
)
_EXTRA_WRITE_TOOLS = (
    "yourcut.collab_member_update", "yourcut.comment_create",
    "yourcut.comment_update", "yourcut.share_link_create",
    "yourcut.share_link_revoke", "yourcut.collab_lock_acquire",
    "yourcut.collab_lock_release", "yourcut.collab_review_create",
    "yourcut.collab_review_decide", "yourcut.stock_import_create",
    # Lot21 automatisation : écritures persistées, renforcées.
    "yourcut.shortcuts_validate", "yourcut.automation_organize_plan",
    "yourcut.automation_backup_policy",
    "yourcut.automation_recurring_create",
    "yourcut.automation_trigger_create",
    "yourcut.automation_workflow_validate",
    # Lot 12 écritures renforcées (420,479,480,482,484,491).
    "yourcut.text_preset_save", "yourcut.color_correction_track",
    "yourcut.color_grade_versions", "yourcut.audio_voice_record",
    "yourcut.audio_multitrack_record", "yourcut.audio_video_sync",
)
# 7 modes unifiés (2026-12-26, modes_tools) : lectures du projet
# unifié sans approbation, écritures en approbation renforcée.
_MODES_READ_TOOLS = (
    "yourcut.mode_list", "yourcut.project_unified_get",
    "yourcut.template_unified_list", "yourcut.template_apply",
    "yourcut.export_format_list",
)
_MODES_WRITE_TOOLS = (
    "yourcut.mode_set", "yourcut.clip_create",
    "yourcut.clip_update", "yourcut.clip_delete",
    "yourcut.template_montage_create",
)
# Organisation médias + analyse timeline (2026-12-27, media_tools) :
# analyse en lecture, organisation en approbation renforcée.
_MEDIAS_READ_TOOLS = ("yourcut.timeline_analyze",
                      "yourcut.library_list")
_MEDIAS_WRITE_TOOLS = ("yourcut.media_organize",)
# Espace de travail (2026-12-27, workspace_tools) : lecture de
# l'état persistant, écriture en approbation renforcée.
_WORKSPACE_READ_TOOLS = ("yourcut.workspace_get",)
_WORKSPACE_WRITE_TOOLS = ("yourcut.workspace_set",)
# Timeline sync/multicam lot06 : écriture approuvée renforcée.
_TIMELINE_SYNC_WRITE_TOOLS = ("yourcut.timeline_sync_update",)
# Transcription/monitoring wave50 lot13 : approbation renforcée.
_TRANSCRIPT_WRITE_TOOLS = ("yourcut.transcript_update",)
# Scene 3D + DNxHD/DNxHR (lot 18, 2026-12-27, scene3d_tools) :
# etat en lecture, reglages/rendu/exports en approbation renforcee.
_SCENE3D_READ_TOOLS = ("yourcut.scene3d_scene_get",)
# Interpolation d'images (wave5 interp649, IDs 649/650) :
# rendu ffmpeg, approbation renforcée.
_INTERPOLATION_WRITE_TOOLS = (
    "yourcut.frame_interpolation_create",
    "yourcut.inbetween_frame_generate")
_SCENE3D_WRITE_TOOLS = (
    "yourcut.scene3d_rotation_set", "yourcut.scene3d_position_set", "yourcut.scene3d_scale_set", "yourcut.scene3d_material_set", "yourcut.scene3d_texture_set", "yourcut.scene3d_light_set", "yourcut.scene3d_camera_set", "yourcut.scene3d_shadows_set", "yourcut.scene3d_reflections_set", "yourcut.scene3d_dof_set", "yourcut.scene3d_camera_animation_set", "yourcut.scene3d_object_animation_set", "yourcut.scene3d_character_animation_set", "yourcut.scene3d_particles_set", "yourcut.scene3d_render_create", "yourcut.format_dnxhd_export", "yourcut.format_dnxhr_export")

# Approbation renforcée séparée (étape 8 §4.3) : import de fichiers,
# rendu (envoi de médias possible), génération/clonage de voix,
# export/publication, création de projet (aligné sur le niveau le plus
# strict de yourcut/core/semantic.toml pour les outils communs). Un
# « oui » au montage ne vaut pas « oui » à ces actions.
_ENHANCED_TOOLS = frozenset({
    "yourcut.asset_import", "yourcut.render_create",
    "yourcut.voice_generate", "yourcut.export_interchange",
    "yourcut.lottie_import", "yourcut.lottie_export",
    "yourcut.project_create",
    # Canoniques écriture vagues 2+4 : génération/rendu média.
    # clip_speed_set/text_update restent en plan, comme clip_split.
    *_CANONICAL_ENHANCED_TOOLS,
    # Écritures extra_tools (collab/partage/stock) : renforcée.
    *_EXTRA_WRITE_TOOLS,
    # Écritures modes_tools (projet unifié 7 modes) : renforcée.
    *_MODES_WRITE_TOOLS,
    # Écriture media_tools (organisation persistée) : renforcée.
    *_MEDIAS_WRITE_TOOLS,
    # Écriture workspace_tools (état persistant) : renforcée.
    *_WORKSPACE_WRITE_TOOLS,
    *_TIMELINE_SYNC_WRITE_TOOLS,
    *_TRANSCRIPT_WRITE_TOOLS,
    # Ecritures scene3d_tools (scene/rendu/DNx) : renforcee.
    *_SCENE3D_WRITE_TOOLS,
    # Ecritures interpolation_tools (rendu ffmpeg) : renforcée.
    *_INTERPOLATION_WRITE_TOOLS,
})

TOOL_SCOPES: Mapping[str, str] = MappingProxyType({
    **{name: SCOPE_READ for name in _READ_TOOLS},
    **{name: SCOPE_READ for name in _CANONICAL_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _WRITE_TOOLS},
    **{name: SCOPE_WRITE for name in _CANONICAL_WRITE_TOOLS},
    **{name: SCOPE_READ for name in _EXTRA_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _EXTRA_WRITE_TOOLS},
    **{name: SCOPE_READ for name in _MODES_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _MODES_WRITE_TOOLS},
    **{name: SCOPE_READ for name in _MEDIAS_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _MEDIAS_WRITE_TOOLS},
    **{name: SCOPE_READ for name in _WORKSPACE_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _WORKSPACE_WRITE_TOOLS},
    **{name: SCOPE_WRITE for name in _TIMELINE_SYNC_WRITE_TOOLS},
    **{name: SCOPE_WRITE for name in _TRANSCRIPT_WRITE_TOOLS},
    **{name: SCOPE_READ for name in _SCENE3D_READ_TOOLS},
    **{name: SCOPE_WRITE for name in _SCENE3D_WRITE_TOOLS},
    **{name: SCOPE_WRITE for name in _INTERPOLATION_WRITE_TOOLS},
})
# job_start/job_cancel : scope write, pas d'approbation de plan au
# niveau outil — les kinds de jobs sensibles (voix/rendu) sont refusés
# sans plan approuvé par le gestionnaire de jobs (fail-closed), et
# annuler un job arrête du travail, n'en crée pas.
_NO_PLAN_WRITE_TOOLS = frozenset({
    "yourcut.plan_preview", "yourcut.job_start", "yourcut.job_cancel",
    # Réordonner sa file locale : aucun projet muté, réversible en
    # file, comme annuler un job. Scope write exigé.
    "yourcut.job_priority_set",
})
# Publication plateforme : scopes/approbation des 4 publish_*,
# alignés sur TOOL_SCOPES/TOOL_APPROVAL ci-dessous (branchés en
# paquet local + refus sans connecteur). L'envoi direct reste
# fermé : connecteur hôte + approbation step-up en ligne
# (yourcut.publish.approve, fermé hors-ligne) requis, cœur prêt
# dans publish_tools.py. Écritures = renforcée distincte,
# métrique = lecture sans approbation.
PUBLISH_TOOL_SCOPES: Mapping[str, str] = MappingProxyType({
    "yourcut.publish_create": SCOPE_WRITE,
    "yourcut.publish_metric_get": SCOPE_READ,
    "yourcut.publish_update": SCOPE_WRITE,
    "yourcut.publish_cancel": SCOPE_WRITE,
})
PUBLISH_TOOL_APPROVAL: Mapping[str, str] = MappingProxyType({
    "yourcut.publish_create": APPROVAL_ENHANCED,
    "yourcut.publish_metric_get": APPROVAL_NONE,
    "yourcut.publish_update": APPROVAL_ENHANCED,
    "yourcut.publish_cancel": APPROVAL_ENHANCED,
})
PUBLISH_APPROVAL_SCOPE = "yourcut.publish.approve"

TOOL_APPROVAL: Mapping[str, str] = MappingProxyType({
    name: (APPROVAL_NONE if scope == SCOPE_READ
           or name in _NO_PLAN_WRITE_TOOLS
           else APPROVAL_ENHANCED if name in _ENHANCED_TOOLS
           else APPROVAL_PLAN)
    for name, scope in TOOL_SCOPES.items()
})


class ScopeError(ValueError):
    """Scope invalide ou inconnu. ``code`` est stable, sans secret."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": str(self)}


class UnknownToolError(ScopeError):
    """Outil ``yourcut.*`` absent de la table : refusé, jamais listé."""

    def __init__(self, name: Any) -> None:
        super().__init__(
            "unknown_tool",
            "Outil YourCut inconnu, refusé par défaut : %r" % (name,))
        self.tool = name


class InsufficientScope(ScopeError):
    """Scope manquant, nommé explicitement (étape 8 §5)."""

    def __init__(self, missing_scope: str, tool: Optional[str] = None) -> None:
        where = " pour %s" % tool if tool else ""
        super().__init__(
            "insufficient_scope",
            "Scope manquant%s : %s. Reconnectez-vous en accordant ce "
            "scope ; le scope seul ne vaudra pas approbation d'écriture."
            % (where, missing_scope))
        self.missing_scope = missing_scope
        self.tool = tool

    def to_dict(self) -> dict[str, str]:
        data = super().to_dict()
        data["missing_scope"] = self.missing_scope
        if self.tool:
            data["tool"] = self.tool
        return data


def parse_scope(scope: Any) -> tuple[Optional[str], str]:
    """Valide un scope, retourne ``(service, accès)``.

    ``quantum:full`` → ``(None, "full")``. Tout le reste — service
    inconnu, accès inconnu, joker, casse différente, type non str — est
    refusé : pas d'interprétation bienveillante d'un scope.
    """
    if scope == SCOPE_FULL:
        return None, "full"
    if not isinstance(scope, str):
        raise ScopeError("invalid_scope", "Scope invalide : %r" % (scope,))
    match = _SCOPE_RE.match(scope)
    if not match or match.group(1) not in SERVICES:
        raise ScopeError("unknown_scope", "Scope inconnu refusé : %r"
                         % (scope,))
    return match.group(1), match.group(2)


def validate_scopes(scopes: Iterable[Any]) -> frozenset:
    """Valide et déduplique un ensemble de scopes demandés/accordés."""
    if isinstance(scopes, (str, bytes)) or scopes is None:
        raise ScopeError("invalid_scope",
                         "Scopes attendus en liste, pas en chaîne unique.")
    validated = set()
    for scope in scopes:
        parse_scope(scope)
        validated.add(scope)
    return frozenset(validated)


def expand_scopes(granted: Iterable[Any]) -> frozenset:
    """Scopes effectifs : write inclut read, full inclut tout.

    L'expansion ne sert qu'à vérifier ; les scopes accordés d'origine
    restent la référence pour le consentement et l'audit.
    """
    effective = set(validate_scopes(granted))
    if SCOPE_FULL in effective:
        for service in SERVICES:
            effective.add("quantum:%s:read" % service)
            effective.add("quantum:%s:write" % service)
    for scope in list(effective):
        service, access = parse_scope(scope)
        if access == "write":
            effective.add("quantum:%s:read" % service)
    return frozenset(effective)


def has_scope(granted: Iterable[Any], required: str) -> bool:
    """Vrai si ``required`` est couvert par les scopes accordés."""
    parse_scope(required)
    if required == SCOPE_FULL:
        return SCOPE_FULL in validate_scopes(granted)
    return required in expand_scopes(granted)


def required_scope(tool_name: Any) -> Optional[str]:
    """Scope requis d'un outil ``yourcut.*`` ; ``None`` hors YourCut.

    Un nom ``yourcut.*`` inconnu lève :class:`UnknownToolError` — un
    nouvel outil non classé ne doit jamais apparaître sans scope.
    """
    if not isinstance(tool_name, str) or not tool_name.startswith("yourcut."):
        return None
    if not _TOOL_RE.match(tool_name) or tool_name not in TOOL_SCOPES:
        raise UnknownToolError(tool_name)
    return TOOL_SCOPES[tool_name]


@dataclass(frozen=True)
class AccessDecision:
    """Résultat d'un contrôle de scope pour un outil YourCut.

    ``approval_required`` est indépendant du scope : même avec
    ``quantum:full``, une écriture reste soumise à l'approbation
    explicite du plan exact (ou renforcée). ``scope_grants_approval``
    est toujours faux, par construction.
    """

    tool: str
    required_scope: str
    approval_level: str

    @property
    def approval_required(self) -> bool:
        return self.approval_level != APPROVAL_NONE

    @property
    def scope_grants_approval(self) -> bool:
        return False


def authorize_tool(tool_name: Any, granted: Iterable[Any]) -> AccessDecision:
    """Autorise (côté scope) un appel d'outil YourCut, ou refuse typé.

    Ne prouve ni l'approbation utilisateur, ni le plan/hash/révision :
    ces vérifications appartiennent à la couche plan, après le scope
    (ordre étape 8 §4.1 : scope → plan → hash → révision).
    """
    # Garde allowlist (guard.py) : le brut est refusé même avec
    # quantum:full, avant toute lecture de la table des scopes.
    if is_raw_dispatch_name(tool_name):
        raise UnknownToolError(tool_name)
    scope = required_scope(tool_name)
    if scope is None:
        raise UnknownToolError(tool_name)
    if not has_scope(granted, scope):
        raise InsufficientScope(scope, tool_name)
    return AccessDecision(tool=tool_name, required_scope=scope,
                          approval_level=TOOL_APPROVAL[tool_name])


def filter_tools_list(tools: Iterable[Mapping[str, Any]],
                      granted: Iterable[Any]) -> list:
    """Filtre ``tools/list`` selon les scopes accordés.

    - Outil ``yourcut.*`` connu : listé seulement si son scope de table
      est couvert. Si le descripteur déclare un scope différent de la
      table (tentative de rétrograder une écriture en lecture), l'outil
      est masqué : la table fait foi, pas le descripteur.
    - Outil ``yourcut.*`` inconnu : masqué (défaut = refus).
    - Autre outil déclarant un ``scope`` : listé si couvert ; scope
      déclaré invalide → masqué.
    - Autre outil sans scope déclaré (ex. ``ecosystem.guide``) : listé,
      son contrôle relève du serveur MCP existant, pas de ce module.
    """
    effective = expand_scopes(granted)
    full = SCOPE_FULL in effective
    visible = []
    for tool in tools:
        name = tool.get("name") if isinstance(tool, Mapping) else None
        # Garde allowlist : un outil brut n'est jamais listé, même
        # étranger sans scope déclaré (qui serait sinon visible) ou
        # avec un scope couvert. Listé ou non, authorize_tool refuse.
        if is_raw_dispatch_name(name):
            continue
        if isinstance(name, str) and name.startswith("yourcut."):
            try:
                scope = required_scope(name)
            except UnknownToolError:
                continue
            declared = tool.get("scope")
            if declared is not None and declared != scope:
                continue
            if scope in effective:
                visible.append(tool)
            continue
        declared = tool.get("scope") if isinstance(tool, Mapping) else None
        if declared is None:
            visible.append(tool)
            continue
        try:
            parse_scope(declared)
        except ScopeError:
            continue
        if declared == SCOPE_FULL:
            if full:
                visible.append(tool)
        elif declared in effective:
            visible.append(tool)
    return visible


# --- Consentement : Tout accepter / Tout refuser / Choisir ---------------

CONSENT_ALL = "all"
CONSENT_REFUSE = "refuse"
CONSENT_CHOOSE = "choose"
_CONSENT_MODES = frozenset({CONSENT_ALL, CONSENT_REFUSE, CONSENT_CHOOSE})
_SELECTIONS = frozenset({"none", "read", "write"})


@dataclass(frozen=True)
class ConsentChoice:
    """Choix de l'utilisateur sur l'écran de consentement Quantum.

    ``mode`` : ``all`` (Tout accepter), ``refuse`` (Tout refuser) ou
    ``choose`` (Choisir). En mode ``choose``, ``selections`` associe un
    service à ``none``/``read``/``write`` ; un service absent vaut
    ``none``. Aucun mode ne peut accorder plus que demandé.
    """

    mode: str
    selections: Mapping[str, str] = field(default_factory=dict)


def consent_options(requested: Iterable[Any]) -> list:
    """Modèle d'écran de consentement pour les scopes demandés.

    Une entrée par service demandé (dans l'ordre de ``SERVICES``), avec
    libellés FR et accès demandés. ``quantum:full`` demandé se déplie en
    tous les services en écriture : l'utilisateur voit ce qu'il accorde,
    service par service, avant de choisir Tout/Choisir/Refuser.
    """
    requested_set = validate_scopes(requested)
    full = SCOPE_FULL in requested_set
    options = []
    for service in SERVICES:
        read = full or "quantum:%s:read" % service in requested_set
        write = full or "quantum:%s:write" % service in requested_set
        if not (read or write):
            continue
        options.append({
            "service": service,
            "label_read_fr": CONSENT_LABELS_FR[service]["read"],
            "label_write_fr": CONSENT_LABELS_FR[service]["write"],
            "read_requested": read or write,  # write inclut read
            "write_requested": write,
        })
    return options


def resolve_consent(requested: Iterable[Any],
                    choice: ConsentChoice) -> frozenset:
    """Scopes accordés résultant du choix, jamais au-delà du demandé.

    - ``all`` : exactement les scopes demandés (``quantum:full`` reste
      ``quantum:full`` si c'est ce qui était demandé et accepté).
    - ``refuse`` : aucun scope.
    - ``choose`` : par service, au plus l'accès demandé (demander read
      et choisir write accorde read) ; ``quantum:full`` demandé puis
      choix par service accorde les scopes par service choisis, jamais
      ``full`` en douce. Sélection pour un service inconnu ou non
      demandé : refusée, pas ignorée silencieusement.
    """
    requested_set = validate_scopes(requested)
    if not isinstance(choice, ConsentChoice) or choice.mode not in _CONSENT_MODES:
        raise ScopeError("invalid_consent",
                         "Mode de consentement invalide : %r"
                         % (getattr(choice, "mode", choice),))
    if choice.mode == CONSENT_REFUSE:
        return frozenset()
    if choice.mode == CONSENT_ALL:
        if choice.selections:
            raise ScopeError(
                "invalid_consent",
                "Tout accepter ne prend pas de sélection par service.")
        return requested_set

    options = {entry["service"]: entry
               for entry in consent_options(requested_set)}
    granted = set()
    for service, selection in dict(choice.selections).items():
        if service not in SERVICES:
            raise ScopeError("unknown_scope",
                             "Service inconnu au consentement : %r"
                             % (service,))
        if selection not in _SELECTIONS:
            raise ScopeError("invalid_consent",
                             "Sélection invalide pour %s : %r"
                             % (service, selection))
        if selection == "none":
            continue
        entry = options.get(service)
        if entry is None:
            raise ScopeError(
                "invalid_consent",
                "Service %s non demandé : impossible à accorder." % service)
        if selection == "write" and entry["write_requested"]:
            granted.add("quantum:%s:write" % service)
        elif entry["read_requested"]:
            # write choisi mais seul read demandé : on accorde read,
            # jamais plus que demandé.
            granted.add("quantum:%s:read" % service)
    return frozenset(granted)
