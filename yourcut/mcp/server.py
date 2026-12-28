"""Serveur MCP local YourCut — stdio JSON-RPC, boucle agent IA locale.

Transport : **stdio uniquement**, JSON-RPC 2.0 délimité par lignes.
Aucune exposition réseau : ce module n'importe ni socket, ni HTTP, et
n'écoute sur aucun port. stdout ne porte que le protocole ; tout
diagnostic va sur stderr, sans arguments ni chemins. Ce serveur est
le MCP **local** ; le déploiement ``yourcut.*`` dans le MCP Quantum
unique reste la toute dernière étape, hors de ce module.

Méthodes : ``initialize``, ``notifications/initialized``, ``ping``,
``tools/list``, ``tools/call``. Tout le reste reçoit ``-32601``.

Scopes (configuration serveur au lancement, jamais par le client) :
``quantum:yourcut:read`` (35 outils : 16 de base + 19 canoniques/
hors cœur lecture dont music_analyze + 3 QA P0-3), ``quantum:yourcut:write``
(42 outils d'écriture, inclut read : 77 listés),
``quantum:full``. Défaut : lecture seule. Scope inconnu = lancement
refusé (fail-closed). Les 4 canoniques publish_* sont branchés
honnêtement (34/34) : ``publish_create`` prépare un paquet local
approuvé (P1-10 A, ``published=false``, aucun envoi),
``publish_metric_get``/``publish_update``/``publish_cancel``
refusent ``connector_unavailable`` sans connecteur hôte + step-up
en ligne, avant toute approbation — jamais un faux succès. Les
écritures canoniques n'exécutent que via l'action approuvée signée renforcée
(``approval_request_id``, tâche 3), paramètres exacts figés après
validation métier (assets confinés, révision) — aucun contournement.

Boucle agent (``yourcut.mcp.agent_loop``) :

1. ``yourcut.plan_preview`` réel : diff + hash, zéro mutation, demande
   d'approbation déposée localement.
2. L'utilisateur approuve **hors MCP** (interface YourCut ou CLI
   ``python3 -m yourcut.mcp.approve``) ; aucun outil MCP n'approuve,
   aucun paramètre ne déclare une approbation.
3. Outil d'écriture avec ``plan_id``/``plan_hash``/
   ``expected_revision``/``idempotency_key`` : application
   journalisée, idempotente, bundle réécrit. Réessayer avant
   approbation ne consomme rien.
4. undo/redo/snapshot/création : même canal d'approbation par
   ``approval_request_id``. Jobs longs : ``job_start`` →
   ``job_status`` (progression) → ``job_cancel`` coopératif.

Schémas métier complets pour les 85 outils enregistrés (le schéma des opérations
est généré depuis le catalogue fermé ``core.operations`` et validé
côté serveur). Rendu (``render_create`` : job persistant kind
``render``, CRF recommandé, QA loudness/débit, avant/après) et export
d'échange (``export_interchange`` OTIO/EDL/FCPXML/SRT/VTT + rapport
de pertes) sont branchés, en approbation renforcée par
``approval_request_id`` (paramètres exacts figés dans la demande).
``asset_import`` est branché sur le registre confiné du noyau
(dépôt utilisateur via la CLI locale ``yourcut import deposit``,
puis enregistrement en approbation renforcée signée, paramètres
exacts validés avant la demande). ``transition_set``,
``keyframe_set`` (base) et ``text_update`` (canonique, 34/34 avec publish_*) sont
branchés en plan approuvé sur les opérations core
transition.set/keyframe.set/text.set/text.remove, état porté
par le bundle et relu par ``timeline_get`` (transitions/effets/
textes) ; le rendu local les applique (transitions en xfade
FFmpeg depuis ``601e5ba``, titres incrustés, keyframes animés —
refus explicites déclarés dans les descriptions, ex.
``dip_to_color`` legacy sans couleur).

Registre gelé (``yourcut.mcp.registry``, cœur 72) branché ici :
chaque spec candidate (lecture, jobs, canoniques, écriture, médias
``adapters_media.TOOL_SPECS``) passe une porte d'enregistrement —
nom absent du registre, canonique non enregistré ou scope divergent
= jamais listé, appel refusé typé ``tool_not_in_registry`` (alias de
migration inclus, avec la cible canonique). Les specs de base qui
échoueraient à la porte font échouer le démarrage (fail-closed).
Sur les 7 outils médias, seul ``voice_generate`` est au registre ;
les 6 autres (captions/silences/scènes) restent refusés tant que le
registre gelé et la table des scopes ne les accueillent pas — les
exposer ici contournerait le gel. ``voice_generate`` (Kokoro, voix
prédéfinies, aucun clonage) est routé vers l'adaptateur média en
approbation renforcée par ``approval_request_id`` ; sans
provisionnement hôte (adaptateur injecté ou
``YOURCUT_KOKORO_MODEL_DIR``) le refus est ``write_not_available``
sans demande d'approbation, et le canal d'approbation hors-ligne
reste fermé à la voix (P0-3, ``approval_scope_closed`` côté
``agent_loop``) tant que Kokoro n'y est pas distingué du clonage.
Les jobs sont persistés dans
``<root>/.yourcut-mcp/jobs.json`` (redémarrage = historique relu,
job interrompu signalé, jamais relancé en silence).

Usage :

.. code-block:: text

    python3 -m yourcut.mcp.server --root <dossier des bundles>
    python3 -m yourcut.mcp.server --root <dossier> \\
        --scope quantum:yourcut:write
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import secrets
import sys
from pathlib import Path
from typing import Any, BinaryIO, Iterable, Mapping, Optional

from yourcut.core.operations import CATALOG as _OPERATION_CATALOG
from yourcut.core.operations import KEYFRAME_VALUE_BOUNDS as _KF_BOUNDS
from yourcut.core.operations import TEXT_TEMPLATES as _TEXT_TEMPLATES
from yourcut.core.operations import EFFECT_KINDS as _CORE_EFFECTS
from yourcut.core.operations import (
    EFFECT_PARAM_SPECS as _CORE_EFFECT_SPECS,
    EFFECT_PRESETS as _CORE_EFFECT_PRESETS)
from yourcut.core.operations import TRANSITION_KINDS as _CORE_TRANSITIONS
from yourcut.core.read_tools import ReadToolError, ReadTools, tool_specs
from yourcut.mcp.agent_loop import AgentLoop, AgentLoopError
from yourcut.mcp.guard import is_raw_dispatch_name, raw_argument_key
from yourcut.mcp.jobs import JobError, JobManager
from yourcut.mcp.jobs_render import (
    RENDER_PRESET_IDS,
    RENDER_PRESET_PATTERN,
    register_render_job,
    validate_export_params,
    validate_render_params,
)
from yourcut.mcp.delivery_qc import DELIVERY_SCHEMA as _DELIVERY_SCHEMA
from yourcut.mcp import registry as _registry
from yourcut.mcp.adapters_media import (
    TOOL_SPECS as _MEDIA_CANDIDATE_SPECS,
)
from yourcut.mcp.adapters_media import AdapterRefusal as _AdapterRefusal
from yourcut.mcp.registry_tools import (
    PLAN_WRITE_BRANCHED,
    REFUSAL_REASONS,
    WRITE_BRANCHED,
    CanonicalToolError,
    CanonicalTools,
    execute_write,
    validate_write_params,
)
from yourcut.mcp.registry_tools import (
    tool_specs as _canonical_tool_specs,
)
from yourcut.mcp.write_path import WritePathError, parse_operations
from yourcut.mcp.extra_tools import (
    EXTRA_TOOL_SPECS, ExtraToolError, call_extra, project_lock_state,
    validate_extra)
from yourcut.mcp.modes_tools import (
    MODES_TOOL_SPECS, ModesToolError, call_modes, validate_modes)
from yourcut.mcp.media_tools import (
    MEDIA_ORGANIZE_TOOL_SPECS, MediaToolError, call_media,
    validate_media)
from yourcut.mcp.workspace_tools import (
    WORKSPACE_TOOL_SPECS, WorkspaceToolError, call_workspace,
    validate_workspace)
from yourcut.mcp.timeline_sync_tools import (
    TIMELINE_SYNC_TOOL_SPECS, TimelineSyncError,
    call_timeline_sync, validate_timeline_sync)
from yourcut.mcp.transcript_tools import (
    TRANSCRIPT_TOOL_SPECS, TranscriptToolError, call_transcript,
    validate_transcript)
from yourcut.mcp.scene3d_tools import (
    SCENE3D_TOOL_SPECS, Scene3dToolError, call_scene3d,
    validate_scene3d)
from yourcut.mcp.interpolation_tools import (
    INTERPOLATION_TOOL_SPECS, InterpolationToolError,
    call_interpolation, validate_interpolation)
from yourcut.mcp.scopes import (
    SCOPE_FULL,
    SCOPE_READ,
    SCOPE_WRITE,
    InsufficientScope,
    authorize_tool,
    expand_scopes,
    filter_tools_list,
    has_scope,
    validate_scopes,
)

__all__ = [
    "SCOPE_READ",
    "SCOPE_WRITE",
    "SCOPE_FULL",
    "PROTOCOL_VERSIONS",
    "WRITE_TOOL_SPECS",
    "JOB_READ_SPECS",
    "CANONICAL_TOOL_SPECS",
    "EXTRA_TOOL_SPECS",
    "MODES_TOOL_SPECS",
    "MEDIA_ORGANIZE_TOOL_SPECS",
    "WORKSPACE_TOOL_SPECS",
    "TIMELINE_SYNC_TOOL_SPECS",
    "TRANSCRIPT_TOOL_SPECS",
    "SCENE3D_TOOL_SPECS",
    "INTERPOLATION_TOOL_SPECS",
    "MEDIA_TOOL_SPECS",
    "MEDIA_REFUSED_BY_REGISTRY",
    "expand_scopes",
    "McpServer",
    "main",
]

SERVER_NAME = "yourcut-mcp-local"
SERVER_VERSION = "0.2.0"
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

_MAX_LINE_BYTES = 1_048_576  # 1 Mio par message, borne anti-abus locale
_MAX_MS = 24 * 3600 * 1000

_ERR_PARSE = -32700
_ERR_INVALID_REQUEST = -32600
_ERR_METHOD_NOT_FOUND = -32601
_ERR_INVALID_PARAMS = -32602
_ERR_INTERNAL = -32603
_ERR_NOT_INITIALIZED = -32002

# ---------------------------------------------------------------------------
# Schémas métier (non vides, validés côté serveur par _validate_args)
# ---------------------------------------------------------------------------

_ID_SCHEMA = {"type": "string",
              "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_MS_SCHEMA = {"type": "integer", "minimum": 0, "maximum": _MAX_MS}
_DURATION_SCHEMA = {"type": "integer", "minimum": 1, "maximum": _MAX_MS}
_GAIN_SCHEMA = {"type": "number", "minimum": -60, "maximum": 12}
_INTENSITY_SCHEMA = {"type": "number", "minimum": 0, "maximum": 1}
_TEXT_SCHEMA = {"type": "string", "minLength": 1, "maxLength": 500}
# Candidate 357 : valeur masque circulaire animé (objet fermé,
# bornes = core.operations.parse_mask_value ; radius > 0 et
# radius+expansion > 0,01 enforced par le core, pas le schéma).
_MASK_VALUE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["cx", "cy", "radius"],
    "properties": {
        "cx": {"type": "number", "minimum": 0, "maximum": 1},
        "cy": {"type": "number", "minimum": 0, "maximum": 1},
        "radius": {"type": "number", "minimum": 0, "maximum": 0.75},
        "feather": {"type": "number", "minimum": 0, "maximum": 0.5},
        "opacity": {"type": "number", "minimum": 0, "maximum": 1},
        "expansion": {"type": "number", "minimum": -0.25,
                      "maximum": 0.25},
        "mode": {"type": "string", "enum": ["add", "subtract"]}}}
_LANGUAGE_SCHEMA = {"type": "string",
                    "pattern": r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$"}
_EFFECT_KINDS = sorted(_CORE_EFFECTS)
def _effect_fine_props() -> dict[str, Any]:
    """Schéma MCP des paramètres fins, dérivé de la source unique
    core.operations.EFFECT_PARAM_SPECS/EFFECT_PRESETS (lot B) :
    tout nouveau paramètre posable apparaît ici sans duplication.
    Bornes par kind enforced par le core (l'enveloppe publiée est
    l'union des bornes des kinds portant le champ)."""
    props: dict[str, Any] = {
        "preset": {"type": "string",
                   "enum": sorted(_CORE_EFFECT_PRESETS)}}
    for spec in _CORE_EFFECT_SPECS.values():
        for field_name, bound in spec.items():
            if bound == "shape_path":
                # 339 : path borné M/L/Z, validé par le core à la
                # pose (grammaire fermée, coordonnées [0,1]).
                schema = {"type": "string", "minLength": 1,
                          "maxLength": 4096}
            elif bound in ("color_nodes", "custom_space"):
                # Lot wave32 : chaînes bornées validées par le
                # core (DAG de nœuds / primaires xy).
                schema = {"type": "string", "minLength": 1,
                          "maxLength": 1024}
            elif bound == "bool":
                schema = {"type": "boolean"}
            elif bound == "asset_id":
                # z12 243 : identifiant d'asset du bundle, jamais
                # un chemin libre (confinement au rendu).
                schema = dict(_ID_SCHEMA)
            elif bound == "shape_fill":
                schema = {"type": "string",
                          "pattern": r"^#[0-9a-fA-F]{6}$"}
            elif isinstance(bound, frozenset):
                schema = {"type": "string", "enum": sorted(bound)}
            elif field_name in ("seed", "fade_in_ms", "fade_out_ms"):
                schema = {"type": "integer",
                          "minimum": bound[0], "maximum": bound[1]}
            else:
                # Le plan canonique encode les paramètres fins en
                # milli-entiers (write_path.project_state_for_plan) :
                # >3 décimales = refus plan_preview. Le schéma le
                # déclare au lieu de promettre un number libre.
                schema = {"type": "number", "multipleOf": 0.001,
                          "minimum": bound[0], "maximum": bound[1]}
            existing = props.get(field_name)
            if existing is None:
                props[field_name] = schema
            elif "minimum" in schema:
                existing["minimum"] = min(existing["minimum"],
                                          schema["minimum"])
                existing["maximum"] = max(existing["maximum"],
                                          schema["maximum"])
    return props


_EFFECT_FINE_PROPS = _effect_fine_props()
# Paramètres fins du kind color (color_update) : dérivés de la spec
# core, jamais recopiés — une recopie manuelle a perdu les 6
# paramètres vague 39 en silence dans le dispatch (no-op).
_COLOR_FINE_KEYS = tuple(_CORE_EFFECT_SPECS["color"])
# Vague 5 : presets typés EffectCraft (effectcraft_typed_ops) posables
# via effect_add/effect_update, expansés en paramètres explicites
# dans l'opération du plan. shake_gros exclu : non validé par Nlox,
# paramètres explicites seulement (voir effect_catalog.typed_ops).
_TYPED_PRESETS = ("shake_petit", "shake_moyen", "punch_drop",
                  "punch_petit", "velocity_u", "reframe_fond_flou")
_TYPED_PRESET_SCHEMA = {"type": "string", "enum": list(_TYPED_PRESETS)}
_TRANSITION_KINDS = ["cut", "crossfade", "fade_to_black",
                     "fade_to_white", "dip_to_color", "wipe", "slide",
                     "zoom"]
_PLAN_PROPS = {
    "plan_id": {"type": "string", "minLength": 1, "maxLength": 256},
    "plan_hash": {"type": "string", "pattern": r"^sha256:[0-9a-f]{64}$"},
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 256},
}
_PLAN_REQUIRED = ["plan_id", "plan_hash", "expected_revision",
                  "idempotency_key"]
_ACTION_PROPS = {
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 256},
    "approval_request_id": {"type": "string", "minLength": 1,
                            "maxLength": 128},
}

# Un schéma par type logique du catalogue core.operations : tout
# nouveau type logique core sans entrée ici casse le démarrage
# (KeyError) plutôt que de publier un schéma faux — transitions/
# titres/keyframes ajoutés le 2026-12-22.
_LOGICAL_SCHEMAS = {
    "id": _ID_SCHEMA,
    "ms": _MS_SCHEMA,
    "duration_ms": _DURATION_SCHEMA,
    "gain_db": _GAIN_SCHEMA,
    "intensity": _INTENSITY_SCHEMA,
    "effect_kind": {"type": "string", "enum": _EFFECT_KINDS},
    "text": _TEXT_SCHEMA,
    "speed_part": {"type": "integer", "minimum": 1, "maximum": 1000},
    "dimension": {"type": "integer", "minimum": 16,
                  "maximum": 7680},
    "fps_part": {"type": "integer", "minimum": 1,
                 "maximum": 100000},
    "mask_shape": {"type": "string", "enum": ["circle"]},
    "transition_kind": {"type": "string",
                        "enum": sorted(_CORE_TRANSITIONS)},
    "direction": {"type": "string",
                  "enum": ["left", "right", "up", "down"]},
    "transition_color": {"type": "string",
                         "pattern": r"^#[0-9A-Fa-f]{6}$"},
    "keyframe_property": {"type": "string",
                          "enum": sorted(_KF_BOUNDS) + ["color", "mask"]},
    # Bornes fines par propriété enforced par core (value_milli /
    # value_mask_milli) ; le schéma publie l'enveloppe globale.
    # Candidates 356+357 : nombre (propriétés numériques), couleur
    # #RRGGBB / [R,G,B] (property=color) ou objet masque fermé
    # (property=mask) ; croisement enforced en core.
    "keyframe_value": {"anyOf": [
        {"type": "number", "minimum": -360, "maximum": 360},
        {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
        {"type": "array", "minItems": 3, "maxItems": 3,
         "items": {"type": "integer", "minimum": 0, "maximum": 255}},
        _MASK_VALUE_SCHEMA]},
    "interpolation": {"type": "string",
                      "enum": ["linear", "hold", "bezier",
                               "ease_in", "ease_out", "ease_in_out"]},
    "position": {"type": "string",
                 "enum": ["center", "lower_third", "top"]},
    "template_id": {"type": "string",
                    "enum": sorted(_TEXT_TEMPLATES)},
    # Paramètres fins d'effets (P0-4) ; bornes fines par kind en core.
    "effect_preset": {"type": "string", "enum": [
        "nlox_shake_medium", "nlox_shake_small", "nlox_punch_drop",
        "nlox_punch_small", "nlox_velocity_u", "nlox_reframe_blur"]},
    "amplitude_px": {"type": "number", "minimum": 0.5, "maximum": 120},
    "frequency_hz": {"type": "number", "minimum": 1, "maximum": 30},
    "decay": {"type": "number", "minimum": 0, "maximum": 30},
    "seed": {"type": "integer", "minimum": 0, "maximum": 999999},
    "peak_pct": {"type": "number", "minimum": 0.5, "maximum": 150},
    "speed_factor": {"type": "number", "minimum": 0.125, "maximum": 4},
    "velocity_curve_kind": {"type": "string", "enum": [
        "linear", "u", "ease_in", "ease_out", "ease_in_out"]},
    "reframe_mode": {"type": "string",
                     "enum": ["fill", "blur_fill"]},
    # Vague2 agent-09 : fond miroir reframe + gamma couleur.
    "bg_style": {"type": "string", "enum": ["cover", "mirror"]},
    "gamma": {"type": "number", "minimum": 0.1, "maximum": 3},
    "blur_sigma": {"type": "number", "minimum": 1, "maximum": 100},
    "focal": {"type": "number", "minimum": 0, "maximum": 1},
    # Lot B : types logiques des paramètres fins des 9 effets rendus.
    "blur_radius": {"type": "number", "minimum": 0, "maximum": 50},
    "angle_deg": {"type": "number", "minimum": -15, "maximum": 15},
    "directional_angle_deg": {"type": "number", "minimum": 0,
                              "maximum": 90},
    "signed_unit": {"type": "number", "minimum": -1, "maximum": 1},
    "saturation_amount": {"type": "number", "minimum": 0,
                          "maximum": 3},
    "scale_factor": {"type": "number", "minimum": 0.05,
                     "maximum": 4},
    "target_lufs": {"type": "number", "minimum": -40,
                    "maximum": -6},
    "chroma_color": {"type": "string",
                     "enum": ["blue", "green", "magenta"]},
    "bool": {"type": "boolean"},
    # 339 shape_morph : path borné validé par le core à la pose.
    "shape_path": {"type": "string", "minLength": 1,
                   "maxLength": 4096},
    "shape_fill": {"type": "string",
                   "pattern": r"^#[0-9a-fA-F]{6}$"},
    "shape_easing": {"type": "string", "enum": [
        "ease_in_out", "ease_in", "ease_out", "hold"]},
    # Lot wave09 compositing.
    "element_shape": {"type": "string",
                      "enum": ["cube", "pyramid"]},
    "element_turns": {"type": "number", "minimum": 0,
                      "maximum": 4},
    # Union wave07 scale_position + wave09 layer_blend ;
    # validation stricte par kind côté core.
    "blend_mode": {"type": "string", "enum": [
        "add", "addition", "darken", "difference", "exclusion",
        "lighten", "multiply", "normal", "off", "overlay",
        "screen", "softlight", "subtract"]},
    "effect_order": {"type": "integer", "minimum": 0,
                     "maximum": 999},
    "reveal": {"type": "string",
               "enum": ["word_by_word", "pop"]},
    "frames": {"type": "integer", "minimum": 1, "maximum": 120},
    # Titre pop sans fondu (reveal="pop") : échelle de départ,
    # overshoot au-delà de 1, easing fermé.
    "pop_scale": {"type": "number", "minimum": 0.1, "maximum": 2},
    "pop_overshoot": {"type": "number", "minimum": 0,
                      "maximum": 0.5},
    "pop_easing": {"type": "string", "enum": [
        "linear", "ease_in", "ease_out", "ease_in_out"]},
    # Vague 26 : style de texte borné (text.set).
    "letter_spacing_px": {"type": "integer", "minimum": 0,
                          "maximum": 40},
    "text_align": {"type": "string",
                   "enum": ["left", "center", "right"]},
    "text_color": {"type": "string", "enum": [
        "white", "royal_blue", "yellow", "red", "black"]},
    "stroke_width_px": {"type": "integer", "minimum": 0,
                        "maximum": 12},
    "shadow_depth_px": {"type": "integer", "minimum": 0,
                        "maximum": 12},
    # Vague 27 : police/taille/graisse bornées (text.set).
    "font_family": {"type": "string",
                    "enum": ["sans", "serif", "mono"]},
    "font_size_px": {"type": "integer", "minimum": 12,
                     "maximum": 160},
    "font_weight": {"type": "string",
                    "enum": ["normal", "bold"]},
    # Vague 28 : espacement lignes/dégradé texte bornés.
    "line_spacing_px": {"type": "integer", "minimum": 0,
                        "maximum": 80},
    "text_gradient": {"type": "string", "enum": [
        "off", "royal_violet", "sunset", "gold"]},
    # Vague 12 : netteté + style sous-titres fermé.
    "sharpen_amount": {"type": "number", "minimum": 0,
                       "maximum": 2},
    "caption_font": {"type": "string",
                     "enum": ["mono", "sans", "serif"]},
    "caption_font_size_px": {"type": "integer", "minimum": 12,
                             "maximum": 200},
    "caption_style_preset": {"type": "string",
                             "enum": ["broadcast",
                                      "shorts-quantum"]},
    "caption_color": {"type": "string", "enum": [
        "black", "blue", "cyan", "green", "magenta", "red",
        "white", "yellow"]},
    "caption_background": {"type": "string",
                           "enum": ["black", "none", "white"]},
    "caption_position": {"type": "string",
                         "enum": ["bottom", "center", "top"]},
    "caption_max_lines": {"type": "integer", "minimum": 1,
                          "maximum": 4},
    # Vague 18 : famille de la correction secondaire (enum fermé).
    "selective_range": {"type": "string", "enum": [
        "reds", "yellows", "greens", "cyans", "blues", "magentas",
        "whites", "neutrals", "blacks"]},
    # Vague 19 : famille HSL (sélection/isolation, enum fermé).
    "hsl_range": {"type": "string", "enum": [
        "reds", "yellows", "greens", "cyans", "blues", "magentas"]},
    # Vague 23 : tone mapping + masque colorimétrique (enums fermés).
    "tone_map": {"type": "string", "enum": [
        "reinhard", "hable", "mobius"]},
    "color_mask_mode": {"type": "string", "enum": [
        "off", "white_black", "color_gray"]},
    # Vague 24 : espace colorimétrique + livraison HDR/SDR.
    "color_space_convert": {"type": "string", "enum": [
        "off", "bt601_to_bt709", "bt709_to_bt2020",
        "bt2020_to_bt709"]},
    "hdr_delivery": {"type": "string", "enum": ["off", "pq", "hlg"]},
    "sdr_delivery": {"type": "string", "enum": [
        "off", "from_pq", "from_hlg"]},
    # Vague 25 : pellicule (look/grain/scintillement/fuite).
    "film_look": {"type": "string", "enum": [
        "off", "warm_stock", "cool_stock", "noir_stock"]},
    "film_grain_mode": {"type": "string", "enum": ["mono", "color"]},
    "light_leak_side": {"type": "string", "enum": [
        "left", "right", "top"]},
    "camera_lens_profile": {"type": "string", "enum": [
        "wide_24", "standard_50", "tele_135", "anamorphic"]},
    # Lot wave32 : types logiques fermés.
    "text_language": {"type": "string", "enum": ["en", "fr"]},
    "check_mode": {"type": "string", "enum": ["fix", "report"]},
    "caption_animation": {"type": "string", "enum": [
        "fade", "none", "pop", "rise"]},
    "clip_role": {"type": "string", "enum": ["cutaway", "normal"]},
    "aces_pipeline": {"type": "string", "enum": [
        "aces_cg", "aces_filmic", "off"]},
    "pitch_cents": {"type": "integer", "minimum": -1200,
                    "maximum": 1200},
    "hz": {"type": "number", "minimum": 20, "maximum": 20000},
    "bpm": {"type": "number", "minimum": 40, "maximum": 240},
    "color_nodes": {"type": "string", "minLength": 1,
                    "maxLength": 1024},
    "custom_space": {"type": "string", "minLength": 1,
                     "maxLength": 256},
    # Lot wave07 : transformation scale_position 209-221.
    "transform_angle_deg": {"type": "number", "minimum": -180,
                            "maximum": 180},
    "warp_mode": {"type": "string", "enum": [
        "off", "twirl", "wave", "lens", "bulge"]},
    "pip_corner": {"type": "string", "enum": [
        "top_left", "top_right", "bottom_left", "bottom_right"]},
    "split_mode": {"type": "string", "enum": [
        "off", "vertical", "horizontal"]},
    # 686 lot wave44 : stabilisation avancée vidstab.
    "stabilize_smoothing": {"type": "number", "minimum": 0,
                            "maximum": 100},
    "stabilize_shakiness": {"type": "number", "minimum": 1,
                            "maximum": 10},
    "stabilize_accuracy": {"type": "number", "minimum": 1,
                           "maximum": 15},
    "stabilize_zoom_pct": {"type": "number", "minimum": -10,
                           "maximum": 20},
    "stabilize_crop_mode": {"type": "string",
                            "enum": ["black", "keep"]},
    # Lot timeline ops (2026-12-27).
    "signed_ms": {"type": "integer", "minimum": -86400000,
                  "maximum": 86400000},
    "snap_threshold_ms": {"type": "integer", "minimum": 1,
                          "maximum": 5000},
    "marker_color": {"type": "string", "enum": [
        "blue", "green", "orange", "red", "violet", "white",
        "yellow"]},
    "marker_kind": {"type": "string",
                    "enum": ["chapter", "note", "sync"]},
    # Lot wave2 x04 : optique 224/225/226/227, sujet 232.
    "rs_skew_px": {"type": "number", "minimum": -64,
                   "maximum": 64},
    "lens_profile": {"type": "string", "enum": [
        "smartphone_wide", "standard_zoom_wide", "tele_mild",
        "wide_action"]},
    "reposition_zoom": {"type": "number", "minimum": 1,
                        "maximum": 3},
    # Lot wave2 z12 : flou de profondeur 243.
    "depth_range": {"type": "number", "minimum": 0.05,
                    "maximum": 1},
    "depth_max_sigma": {"type": "number", "minimum": 0.5,
                        "maximum": 30},
}


def _operation_schema() -> dict[str, Any]:
    """Schéma d'une opération, généré du catalogue fermé (source unique)."""
    variants = []
    for kind in sorted(_OPERATION_CATALOG):
        spec = _OPERATION_CATALOG[kind]
        props = {name: copy.deepcopy(_LOGICAL_SCHEMAS[logical])
                 for name, logical in
                 {**spec["required"], **spec["optional"]}.items()}
        variants.append({
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": [kind]},
                "params": {
                    "type": "object",
                    "properties": props,
                    "required": sorted(spec["required"]),
                    "additionalProperties": False,
                },
            },
            "required": ["op", "params"] if spec["required"] else ["op"],
            "additionalProperties": False,
        })
    return {"oneOf": variants}


_OPERATIONS_SCHEMA = {
    "type": "array", "minItems": 1, "maxItems": 1000,
    "items": _operation_schema(),
    "description": "Opérations typées {op, params} du catalogue fermé "
                   "YourCut (clip.add/set_speed/split/trim/move/remove, "
                   "audio.set_gain, caption.set/remove, "
                   "effect.add/remove). Temps en millisecondes entières.",
}


def _spec(name: str, description: str, scope: str, *,
          idempotent: bool, read_only: bool = False,
          destructive: bool = False,
          properties: Mapping[str, Any],
          required: list[str]) -> dict[str, Any]:
    # Annotations honnêtes : destructiveHint=true dès qu'un appel peut
    # supprimer/remplacer un état existant ; idempotentHint=true
    # seulement si le même appel (même idempotency_key) est rejoué
    # sans effet nouveau.
    return {
        "name": name,
        "description": description,
        "scope": scope,
        "annotations": {
            "readOnlyHint": read_only,
            "destructiveHint": destructive,
            "idempotentHint": idempotent,
            "openWorldHint": False,
        },
        "inputSchema": {
            "type": "object",
            "properties": copy.deepcopy(dict(properties)),
            "required": list(required),
            "additionalProperties": False,
        },
        "outputSchema": {"type": "object", "additionalProperties": True},
    }


def _plan_spec(name: str, description: str, *, idempotent: bool,
               destructive: bool = True,
               properties: Mapping[str, Any],
               required: list[str]) -> dict[str, Any]:
    """Outil d'écriture lié à un plan approuvé (project_id + métier + plan).

    Tous les outils de plan exigent une idempotency_key et rejouent le
    résultat stocké à clé égale : idempotentHint=true pour les outils
    branchés. destructiveHint=true par défaut (mutation d'un état
    existant), sauf ajout pur explicite.
    """
    props = {"project_id": _ID_SCHEMA, **properties, **_PLAN_PROPS}
    return _spec(name, description, SCOPE_WRITE, idempotent=idempotent,
                 destructive=destructive,
                 properties=props,
                 required=["project_id", *required, *_PLAN_REQUIRED])


def _action_spec(name: str, description: str, *,
                 properties: Mapping[str, Any],
                 required: list[str],
                 project: bool = True,
                 destructive: bool = False) -> dict[str, Any]:
    """Action approuvée par approval_request_id (hors opérations de plan).

    Idempotente par clé : rejeu du résultat stocké, y compris undo/
    redo (journalisés par clé) et snapshot/création (rejeu détecté).
    """
    props = {**({"project_id": _ID_SCHEMA} if project else {}),
             **properties, **_ACTION_PROPS}
    req = [*([ "project_id"] if project else []), *required,
           "expected_revision", "idempotency_key"]
    return _spec(name, description, SCOPE_WRITE, idempotent=True,
                 destructive=destructive,
                 properties=props, required=req)


_PLAN_NOTE = (" Exige un plan approuvé par l'utilisateur (plan_preview "
              "avec les mêmes opérations, approbation hors MCP), puis "
              "plan_id/plan_hash/expected_revision/idempotency_key.")
_NOT_WIRED_NOTE = (" Moteur non branché dans ce serveur local : refus "
                   "typé write_not_available, rien n'est exécuté.")

# Propriétés métier voice_generate = celles de l'adaptateur média
# (source unique, pas de dérive de schéma entre les deux specs) ;
# le serveur y ajoute project_id + le canal d'approbation renforcée.
_VOICE_MEDIA_SPEC = next(
    spec for spec in _MEDIA_CANDIDATE_SPECS
    if spec["name"] == "yourcut.voice_generate")
_VOICE_PROPS = copy.deepcopy(
    _VOICE_MEDIA_SPEC["inputSchema"]["properties"])

WRITE_TOOL_SPECS: list[dict[str, Any]] = [
    _spec(
        "yourcut.plan_preview",
        "Prépare un plan d'écriture réel (diff + hash d'approbation) et "
        "dépose la demande d'approbation locale (effet de bord : "
        "chaque appel crée un nouveau plan). summary_fr est hors hash, "
        "non approuvé. "
        "L'utilisateur approuve hors MCP, puis l'outil d'écriture est "
        "appelé avec le même lot d'opérations.",
        SCOPE_WRITE, idempotent=False, read_only=False,
        properties={
            "project_id": _ID_SCHEMA,
            "expected_revision": {"type": "integer", "minimum": 0},
            "operations": _OPERATIONS_SCHEMA,
            "summary_fr": {"type": "string", "maxLength": 500},
        },
        required=["project_id", "expected_revision", "operations"]),
    _action_spec(
        "yourcut.project_create",
        "Crée un projet YourCut (bundle local). Approbation renforcée "
        "par approval_request_id : premier appel = demande déposée, "
        "réappel après approbation humaine = création unique. "
        "expected_revision doit valoir 0. Lot 39 : "
        "reuse_from_project_id duplique un projet modèle "
        "(réutilisation, id 1274), series_episodes + episode_titles "
        "crée une série (1289), media_replacements remplace les "
        "médias des clips à la duplication (1290), "
        "restore_archive_id restaure une archive (1206). "
        "Lot wave2 x01 id 12 : import_id importe un projet "
        "existant (export_id de project_snapshot "
        "destination=export ou archive déposée par "
        "l'utilisateur sur l'appareil) après quarantaine et "
        "validation, ouvert dans la liste des projets.",
        project=False,
        properties={
            "name": {"type": "string", "minLength": 1, "maxLength": 200},
            "reuse_from_project_id": _ID_SCHEMA,
            "series_episodes": {"type": "integer", "minimum": 1,
                                "maximum": 20},
            "episode_titles": {"type": "array", "maxItems": 20,
                               "items": {"type": "string",
                                         "maxLength": 200}},
            "media_replacements": {"type": "object",
                                   "description": "Objet "
                                   "{ancien_asset_id: "
                                   "nouvel_asset_id}, les deux "
                                   "dans le projet modèle."},
            "restore_archive_id": {"type": "string",
                                   "pattern": r"^[a-z0-9][a-z0-9_\-]{0,63}$"},
            "import_id": {"type": "string",
                          "pattern": r"^[a-z0-9][a-z0-9_\-]{0,63}$",
                          "description": "Import de projet "
                          "existant (id 12) : export_id ou "
                          "archive déposée, jamais un chemin."},
            "width": {"type": "integer", "minimum": 16, "maximum": 16384},
            "height": {"type": "integer", "minimum": 16, "maximum": 16384},
            "fps_num": {"type": "integer", "minimum": 1,
                        "maximum": 120120},
            "fps_den": {"type": "integer", "minimum": 1,
                        "maximum": 1001},
            "language": _LANGUAGE_SCHEMA,
        },
        required=["name"]),
    _action_spec(
        "yourcut.asset_import",
        "Enregistre dans le projet un asset déjà déposé par "
        "l'utilisateur dans le registre confiné (CLI locale : "
        "yourcut import deposit), par asset_id, kind et sha256 "
        "exacts (jamais de chemin ni d'URL libre). Approbation "
        "renforcée par approval_request_id : premier appel = "
        "demande déposée avec les paramètres exacts validés "
        "(dépôt, kind et hash vérifiés avant), réappel après "
        "approbation humaine hors MCP = enregistrement unique "
        "(média copié dans le bundle, visible via asset_list). "
        "Probe/décodage vérifiés dès le dépôt ; asset non décodable "
        "refusé typé asset_undecodable avant toute demande "
        "d'approbation ; ffprobe absent = signalé non bloquant. "
        "kind=texte : SRT/WebVTT, sous-titres ASS et transcription "
        "horodatée (texte [HH:MM:SS.mmm] ou JSON words/segments), "
        "parsés en entier dès le dépôt (résumé des cues et pertes "
        "rapportées, sans le texte). "
        "kind=transition (id 63) : preset JSON "
        "yourcut.transition/1 validé, fusionné au catalogue "
        "transition_catalog du projet. kind=modele (id 64) : "
        "modèle graphique JSON yourcut.graphic-template/1 validé "
        "(jamais .mogrt), aperçu PNG rendu dans le bundle. "
        "kind=plugin (lot wave2-z14 ids 62/290/291) : manifeste "
        "déclaratif JSON yourcut.declarative-plugin/1 validé fermé "
        "(compatibilité third_party/vst_video/openfx, effets fermés "
        "bornés, licence + droits déclarés), catalogue plugins du "
        "bundle ; jamais de binaire .vst/.vst3/.aex/.ofx ni de code "
        "tiers chargé, exécution déclarative mesurée via "
        "yourcut.plugin_list declarative_run. "
        "Séquence d'images (id 48) : kind=image + "
        "sequence_asset_ids (images déposées dans l'ordre, "
        "asset_id = première) + sequence_fps : assemblée en asset "
        "vidéo, trous de numérotation rapportés. Couleur "
        "dominante mesurée à l'import (recherche asset_list). "
        "auto_proxy=true (vidéo seulement) : proxy 540p créé "
        "automatiquement dans la même approbation et réglage "
        "projet proxy_auto_on_import activé pour les imports "
        "suivants ; auto_proxy=false le désactive ; absent = "
        "réglage projet relu (voir asset_proxy_status). "
        "Lot 29 : assets=[{asset_id,kind,sha256}] import multiple "
        "tout-ou-rien 1..100 (plusieurs vidéos, glisser-déposer "
        "origin=drag_drop déposé en confiné par l'UI, classé par "
        "contenu) ; kind=image format Illustrator .ai PDF "
        "rasterisé borné 2048px (jamais PostScript/EPS) ; "
        "kind=police TTF/OTF/WOFF/WOFF2 avec licence déclarée "
        "(font_licence ou preuve rights) ; source_url https "
        "publique anti-SSRF sans aucun réseau : le fichier doit "
        "déjà être déposé en confiné avec une preuve rights "
        "portant exactement cette URL, sinon refus typé.",
        properties={
            "asset_id": _ID_SCHEMA,
            "kind": {"type": "string",
                     "enum": ["video", "audio", "image", "texte",
                              "lut", "police", "transition",
                              "modele", "modele3d",
                              "plugin"]},
            "sha256": {"type": "string",
                       "pattern": r"^(sha256:)?[0-9a-f]{64}$"},
            # Son seul depuis un mp4 (P1-7) : kind=audio, piste
            # audio verrouillée, image interdite.
            "audio_only": {"type": "boolean"},
            # Id 48 : séquence d'images déposées (kind=image,
            # asset_id = première), assemblée en vidéo du projet.
            "sequence_asset_ids": {
                "type": "array", "minItems": 2, "maxItems": 1000,
                "items": _ID_SCHEMA,
                "description": "Séquence d'images (id 48) : ids des "
                               "images déposées dans l'ordre, "
                               "asset_id = première."},
            "sequence_fps": {"type": "integer", "minimum": 1,
                             "maximum": 120, "default": 30,
                             "description": "Images par seconde de "
                                            "la séquence assemblée."},
            "auto_proxy": {"type": "boolean",
                           "description":
                           "Créer le proxy 540p automatiquement "
                           "à l'import (vidéo seulement) et "
                           "activer/désactiver le réglage projet "
                           "pour les imports suivants."},
            "assets": {
                "type": "array", "minItems": 1, "maxItems": 100,
                "description": "Lot tout-ou-rien d'assets déposés "
                               "[{asset_id, kind, sha256, "
                               "audio_only?}] (import multiple / "
                               "glisser-déposer). Exclusif avec "
                               "asset_id/kind/sha256.",
                "items": {"type": "object"}},
            "origin": {"type": "string",
                       "enum": ["deposit", "drag_drop", "url",
                                "phone", "camera",
                                "cloud_download"],
                       "description": "Origine : deposit (défaut), "
                                      "drag_drop (déposé par "
                                      "glisser-déposer UI en "
                                      "confiné), url (provenance "
                                      "source_url, zéro réseau), "
                                      "phone/camera/cloud_download "
                                      "(66/67/69 : fichier déjà "
                                      "transféré/téléchargé par "
                                      "l'utilisateur et déposé en "
                                      "confiné, aucun accès "
                                      "appareil ni cloud)."},
            "source_url": {"type": "string", "maxLength": 2048,
                           "description": "URL https publique de "
                                          "provenance, confrontée "
                                          "à la preuve rights du "
                                          "dépôt confiné. Aucun "
                                          "téléchargement."},
            "font_licence": {"type": "string", "maxLength": 200,
                             "description": "Licence déclarée de "
                                            "la police "
                                            "(kind=police), si pas "
                                            "de preuve rights au "
                                            "dépôt."},
            "lock_holder_id": _ID_SCHEMA,
            "bridge": {"type": "string",
                       "enum": ["illustrator", "photoshop"],
                       "description": "Lot 39 id 1292 : pont "
                       "Illustrator, SVG éditable page 1 écrit "
                       "dans le bundle à côté du raster. "
                       "wave2-z08 id 1291 : bridge=photoshop, "
                       "pont PSD local (composite PNG ffmpeg + "
                       "calques parsés nom/bornes/opacité/"
                       "visibilité/blend + rapport de pertes ; "
                       "Photoshop non lancé, smart objects/"
                       "texte/effets non décodés)."},
        },
        required=[]),
    _plan_spec(
        "yourcut.timeline_apply_operations",
        "Applique un lot atomique d'opérations de timeline (un seul "
        "pas d'undo). Vague 36 : effect.reorder (effect_order "
        "0..999), effect.set_enabled (effect_enabled booléen), "
        "effect.preset_save (preset_id + effect_id, copie dans "
        "le projet) et effect.preset_apply (preset_id + "
        "effect_id + clip_id ; plusieurs applies dans un lot = "
        "application multi-clips atomique). Lot wave32 (599) : "
        "clip.add clip_role=cutaway + cutaway_of=<clip principal> "
        "sur piste supérieure = plan de coupe (image remplacée "
        "sur l'intervalle, audio principal conservé au rendu). "
        "Lot wave09 compositing réel : clip.add sur V2/V3… "
        "superposé à V1 = calque composité au rendu (321/328, "
        "opacity = alpha du calque, scale_position = PiP "
        "transparent, chroma_key/matte_* = alpha) ; clip.add "
        "precomp_id (+ precomp_parent_id) = précomposition "
        "aplatie/imbriquée (322/323, profondeur ≤ 4, cycle "
        "refusé). Lot timeline "
        "2026-12-27 : clip.duplicate (défaut adjacent = "
        "répétition, effets copiés), timeline.close_gaps, "
        "timeline.set_magnetic + clip.snap (seuil 1-5000 ms, "
        "bords/marqueurs/tête/in-out), track.set_state "
        "(locked = garde d'opération, enabled=false/hidden = "
        "exclu du rendu), clip.link/unlink/synchronize "
        "(déplacement/trim du partenaire lié), marker.set/"
        "remove (color/kind note|chapter|sync/comment), "
        "timeline.set_in_out, timeline.set_playhead/"
        "step_playhead, timeline.set_loop (reboucle la tête), "
        "timeline.select + timeline.move_selected, "
        "clip.set_reverse (reverse/areverse au rendu). "
        "Lot wave2-x02 : effect_track.add (122) / "
        "adjustment_track.add (123, kinds de réglage) / "
        "mask_track.set (124, cercle) / composition_track.set "
        "(125, opacité de la piste cible) posés sur une plage "
        "et consommés au rendu sur les clips recouverts "
        "(découpe aux bornes) ; sequence.create/set_settings/"
        "add_clip/nest (130-133, résolutions et fps propres, "
        "anti-cycle), timeline.flatten_nested (129), "
        "timeline.drop_place (134, snap grille + "
        "anti-chevauchement). Relisible via timeline_get "
        "(tracks_state/markers/timeline_settings/"
        "selected_clip_ids/sequences)." + _PLAN_NOTE,
        idempotent=True,
        properties={"operations": _OPERATIONS_SCHEMA},
        required=["operations"]),
    _plan_spec(
        "yourcut.clip_split",
        "Coupe un clip en deux à at_ms (opération clip.split ; le "
        "segment droit garde l'offset source exact de la coupe)."
        + _PLAN_NOTE,
        idempotent=True,
        properties={"clip_id": _ID_SCHEMA, "new_clip_id": _ID_SCHEMA,
                    "at_ms": _MS_SCHEMA},
        required=["clip_id", "new_clip_id", "at_ms"]),
    _plan_spec(
        "yourcut.clip_trim",
        "Raccourcit/allonge un clip (clip.trim ; start_ms, "
        "duration_ms et/ou source_in_ms — source_in_ms avance le "
        "point d'entrée dans le média, ex. trim de tête). "
        "source_duration_ms pose la borne du média source (depuis "
        "asset_probe) : allonger au-delà est alors refusé."
        + _PLAN_NOTE,
        idempotent=True,
        properties={"clip_id": _ID_SCHEMA, "start_ms": _MS_SCHEMA,
                    "duration_ms": _DURATION_SCHEMA,
                    "source_in_ms": _MS_SCHEMA,
                    "source_duration_ms": _DURATION_SCHEMA},
        required=["clip_id"]),
    _plan_spec(
        "yourcut.clip_move",
        "Déplace un clip sur une piste à start_ms (clip.move)."
        + _PLAN_NOTE,
        idempotent=True,
        properties={"clip_id": _ID_SCHEMA, "track_id": _ID_SCHEMA,
                    "start_ms": _MS_SCHEMA},
        required=["clip_id", "track_id", "start_ms"]),
    _plan_spec(
        "yourcut.transition_set",
        "Pose/modifie (upsert par transition_id) une transition "
        "entre deux clips adjacents de la même piste "
        "(transition.set ; direction requise ssi wipe/slide, "
        "color #RRGGBB requise ssi dip_to_color, cut "
        "=> duration_ms 0, durée ≤ plus petit clip). Relisible "
        "ensuite via timeline_get (section transitions). Rendu "
        "local : appliquée en xfade FFmpeg (fenêtre centrée sur "
        "le cut, durée de timeline préservée, handles = frames "
        "clonées, fondu audio symétrique) pour crossfade, "
        "fade_to_black, fade_to_white, wipe/slide, zoom et "
        "dip_to_color (fondu vers color au cut, deux demi-fondus "
        "xfade fade via une source couleur unie) ; dip_to_color "
        "legacy sans color, clips non "
        "adjacents ou durée invalide = coupe franche + warning "
        "et transitions.refused dans le résultat du rendu, "
        "jamais une perte silencieuse."
        + _PLAN_NOTE,
        idempotent=True,
        properties={
            "transition_id": _ID_SCHEMA,
            "clip_id": _ID_SCHEMA, "next_clip_id": _ID_SCHEMA,
            "transition_kind": {"type": "string",
                                "enum": _TRANSITION_KINDS},
            "duration_ms": _MS_SCHEMA,
            "direction": {"type": "string",
                          "enum": ["left", "right", "up", "down"]},
            "color": {"type": "string",
                      "pattern": r"^#[0-9A-Fa-f]{6}$"},
        },
        required=["transition_id", "clip_id", "next_clip_id",
                  "transition_kind", "duration_ms"]),
    _plan_spec(
        "yourcut.effect_add",
        "Ajoute un effet du catalogue à un clip (effect.add). "
        "Paramètres fins valides uniquement pour le kind qui les "
        "déclare (voir effect_catalog) : combinaison invalide "
        "refusée au plan_preview, jamais appliquée. "
        "typed_preset (shake_petit/shake_moyen/punch_drop/"
        "punch_petit/velocity_u/reframe_fond_flou, voir "
        "effect_catalog.typed_presets pour l'expansion exacte à "
        "mettre dans le plan_preview) expansé en paramètres "
        "explicites ; incompatible avec preset/paramètres fins. "
        "Vague 36 : effect_order 0..999 (ordre d'empilement, "
        "absent = 500 au tri) et effect_enabled booléen "
        "(désactivé = conservé mais non rendu). "
        "339 Animation de formes (option B, aucun nouvel outil) : "
        "effect_kind=shape_morph + shape_path_from/shape_path_to "
        "(paths bornés M/L/Z absolus, coordonnées [0,1], 3..64 "
        "sommets), shape_fill #RRGGBB, shape_easing "
        "ease_in_out/ease_in/ease_out/hold (jamais linéaire), "
        "shape_opacity 0..1 ; morph sur la durée du clip, "
        "rastérisé en overlay au rendu local. "
        "Lot wave07, kind scale_position : ancrage anchor_x/y, "
        "pivot pivot_x/y + transform_rotation_deg, déformation "
        "warp_mode/warp_strength, perspective perspective_h/v, "
        "correction perspective_correct_h/v (manuelle), 3D "
        "rotate_3d_x/y_deg, fusion blend_mode/blend_opacity "
        "(calque supérieur = copie miroir), PIP pip_scale/"
        "pip_corner/pip_margin (même clip), écran partagé "
        "split_mode/split_ratio (même clip des deux côtés). "
        "686 lot wave44, kind stabilize_advanced : stabilisation "
        "avancée vidstab deux passes au rendu (stabilize_smoothing "
        "0..100, stabilize_shakiness 1..10, stabilize_accuracy "
        "1..15, stabilize_zoom_pct -10..20, stabilize_crop_mode "
        "black/keep) ; vitesse 1, effet vidéo en tête, clip "
        "≤ 120 s, sinon refus typé au rendu. "
        "Lot wave09 compositing (aucun nouvel outil) : "
        "matte_person/matte_object (319/320 détourage clé chroma "
        "-> alpha + despill, matte_color green/blue/magenta, "
        "matte_similarity/blend/feather 0..1 ; fond uniforme "
        "requis, pas de modèle SAM ; à poser sur un clip V2+ "
        "au-dessus du fond), element_3d (333 cube/pyramid "
        "procédural en rotation, element_size/turns/x/y, "
        "element_color #RRGGBB, ombre portée ; pas d'import "
        "glTF), camera_track (334 seed_x/y/w/h template suivi, "
        "marqueur épinglé au point ; translation mesurée, pas "
        "de solve 3D), precompose (322/323 group_opacity du "
        "groupe precomp_id aplati), layer_blend (329 "
        "blend_mode normal/screen/multiply/overlay/addition + "
        "blend_opacity, clip V2+ fusionné à la base). "
        "Lot wave2 x04 (aucun nouvel outil) : "
        "rolling_shutter_repair (224, rs_skew_px -64..64 "
        "inclinaison haut-bas redressée par décalage par ligne), "
        "lens_distortion_correct (225, lens_k1/k2 -0,5..0,5, "
        "lens_cx/cy), lens_profile_correct (226, lens_profile "
        "wide_action/smartphone_wide/standard_zoom_wide/tele_mild "
        "profils génériques intégrés, pas de base constructeur, "
        "lens_profile_strength), lens_defisheye (227, "
        "fisheye_strength 0..1 modèle radial inverse), "
        "subject_reposition (232, seed_x/y/w/h boîte sujet "
        "fournie ou subject_detect_auto détection simple locale "
        "sur fond quasi uniforme + reposition_zoom 1..3, crop "
        "recentré), rolling_shutter_repair rs_estimate_auto "
        "estime l'inclinaison localement (224). "
        "Lot wave2 z12 (aucun nouvel outil) : depth_blur (243 "
        "flou de profondeur, depth_asset_id asset image du "
        "bundle portant la carte de profondeur requis, "
        "depth_focus/depth_range/depth_max_sigma, flou variable "
        "par niveaux gblur masqués par la carte ; carte fournie, "
        "aucune estimation de profondeur IA prétendue)."
        + _PLAN_NOTE,
        idempotent=True, destructive=False,
        properties={
            "effect_id": _ID_SCHEMA, "clip_id": _ID_SCHEMA,
            "effect_kind": {"type": "string", "enum": _EFFECT_KINDS},
            "intensity": _INTENSITY_SCHEMA,
            "typed_preset": _TYPED_PRESET_SCHEMA,
            "effect_order": {"type": "integer", "minimum": 0,
                             "maximum": 999},
            "effect_enabled": {"type": "boolean"},
            **_EFFECT_FINE_PROPS,
        },
        required=["effect_id", "clip_id", "effect_kind", "intensity"]),
    _plan_spec(
        "yourcut.effect_update",
        "Modifie un effet existant (paramètres fins valides "
        "uniquement pour le kind qui les déclare, voir "
        "effect_catalog ; typed_preset comme effect_add, expansion "
        "exacte dans effect_catalog.typed_presets ; lot atomique "
        "effect.remove + effect.add du même effect_id ; le "
        "plan_preview doit porter ces deux opérations). "
        "Vague 36 : effect_order 0..999 et effect_enabled "
        "booléen (absents = valeurs existantes conservées)."
        + _PLAN_NOTE,
        idempotent=True,
        properties={
            "effect_id": _ID_SCHEMA, "clip_id": _ID_SCHEMA,
            "effect_kind": {"type": "string", "enum": _EFFECT_KINDS},
            "intensity": _INTENSITY_SCHEMA,
            "typed_preset": _TYPED_PRESET_SCHEMA,
            "effect_order": {"type": "integer", "minimum": 0,
                             "maximum": 999},
            "effect_enabled": {"type": "boolean"},
            **_EFFECT_FINE_PROPS,
        },
        required=["effect_id", "clip_id", "effect_kind", "intensity"]),
    _plan_spec(
        "yourcut.keyframe_set",
        "Pose/modifie (upsert par propriété+at_ms relatif au début "
        "du clip) une image-clé sur une propriété d'effet "
        "(keyframe.set ; value bornée par propriété, 3 décimales "
        "max). Rendu local : scale/rotation/opacity animés "
        "(x/y = fraction du canvas) ; property=color = teinte "
        "multiplicative animée, value #RRGGBB ou [R,G,B] entiers "
        "0..255, interpolation sRGB, défaut ease_in_out (blanc -> "
        "couleur, noir inchangé, pas une colorisation) ; "
        "property=mask = masque circulaire animé à valeur objet "
        "{cx, cy, radius, feather, opacity, expansion, mode "
        "add/subtract} posée par l'appelant (centre fraction du "
        "canvas, rayon/feather/expansion fraction de min(W,H), "
        "extérieur noir en add, défaut ease_in_out, mode constant "
        "sur la piste ; path arbitraire non branché, refusé) ; "
        "intensity/gain_db = refus dès la pose (core), pas au rendu."
        + _PLAN_NOTE,
        idempotent=True,
        properties={
            "effect_id": _ID_SCHEMA, "clip_id": _ID_SCHEMA,
            "property": {"type": "string",
                         "enum": ["opacity", "scale", "x", "y",
                                  "rotation", "gain_db", "intensity",
                                  "color", "mask"]},
            "at_ms": _MS_SCHEMA,
            "value": {"anyOf": [
                {"type": "number"},
                {"type": "string", "pattern": "^#[0-9a-fA-F]{6}$"},
                {"type": "array", "minItems": 3, "maxItems": 3,
                 "items": {"type": "integer", "minimum": 0,
                           "maximum": 255}},
                _MASK_VALUE_SCHEMA]},
            "interpolation": {"type": "string",
                              "enum": ["linear", "hold", "bezier",
                                       "ease_in", "ease_out", "ease_in_out"]},
        },
        required=["effect_id", "clip_id", "property", "at_ms", "value"]),
    _plan_spec(
        "yourcut.audio_mix_update",
        "Modifie le gain audio d'un clip en dB (audio.set_gain). "
        "Lot wave32 : correction de tonalité (519) par "
        "pitch_cents -1200..1200 OU pitch_detected_hz -> "
        "pitch_target_hz, pitch_strength 0..1 (cents effectifs "
        "portés par le clip, rendu asetrate/atempo durée "
        "conservée, formants décalés déclarés) ; synchronisation "
        "musique (538) music_bpm -> music_target_bpm 40..240 + "
        "music_offset_ms (ratio tempo porté par le clip, rendu "
        "atempo dans le créneau du clip)."
        + _PLAN_NOTE,
        idempotent=True,
        properties={"clip_id": _ID_SCHEMA, "gain_db": _GAIN_SCHEMA,
                    "pitch_cents": {"type": "integer",
                                    "minimum": -1200,
                                    "maximum": 1200},
                    "pitch_detected_hz": {"type": "number",
                                          "minimum": 20,
                                          "maximum": 20000},
                    "pitch_target_hz": {"type": "number",
                                        "minimum": 20,
                                        "maximum": 20000},
                    "pitch_strength": _INTENSITY_SCHEMA,
                    "music_bpm": {"type": "number", "minimum": 40,
                                  "maximum": 240},
                    "music_target_bpm": {"type": "number",
                                         "minimum": 40,
                                         "maximum": 240},
                    "music_offset_ms": _MS_SCHEMA},
        required=["clip_id", "gain_db"]),
    _plan_spec(
        "yourcut.captions_update",
        "Crée/modifie (action=set : start_ms, end_ms, text) ou retire "
        "(action=remove) un sous-titre (caption.set/remove). Style "
        "optionnel fermé (vague 12) : font_family sans/serif/mono, "
        "font_size_px 12-200, text_color et background_color "
        "none/black/white nommés, position bottom/center/top, "
        "style_preset fermé shorts-quantum/broadcast (L9 : le "
        "preset pose les défauts ASS du skill captions, tout champ "
        "de style explicite écrase le défaut correspondant ; "
        "shorts-quantum force majuscules et ancre 71,5 %, position "
        "ignoré), "
        "max_lines 1-4 + rewrap booléen (vague 13 : rewrap=true "
        "redécoupe le texte affiché en au plus max_lines lignes "
        "équilibrées, défaut 2, au burn-in et aux exports "
        "SRT/VTT/ASS, texte stocké inchangé) ; "
        "rendu au burn-in ASS et transporté par l'export ASS "
        "(export_interchange format=ass), absent = défauts. "
        "Lot wave32 : translate_from/translate_to fr|en = "
        "traduction automatique LOCALE par dictionnaire fermé "
        "(572, aucun cloud, mot hors dictionnaire conservé et "
        "compté translation_unknown_count), spellcheck_mode/"
        "linguistic_mode report|fix (425/586, compteurs portés "
        "dans le style), language fr|en, caption_dynamic "
        "mot à mot surligné (576), caption_animation "
        "none|fade|pop|rise (577), caption_karaoke remplissage "
        "mot à mot ASS (579) ; timings de mots proportionnels "
        "aux caractères, déclarés."
        + _PLAN_NOTE,
        idempotent=True,
        properties={
            "action": {"type": "string", "enum": ["set", "remove"]},
            "caption_id": _ID_SCHEMA,
            "start_ms": _MS_SCHEMA,
            "end_ms": _MS_SCHEMA,
            "text": _TEXT_SCHEMA,
            "font_family": {"type": "string",
                            "enum": ["mono", "sans", "serif"]},
            "font_size_px": {"type": "integer", "minimum": 12,
                             "maximum": 200},
            "text_color": {"type": "string", "enum": [
                "black", "blue", "cyan", "green", "magenta", "red",
                "white", "yellow"]},
            "background_color": {"type": "string",
                                 "enum": ["black", "none", "white"]},
            "position": {"type": "string",
                         "enum": ["bottom", "center", "top"]},
            "max_lines": {"type": "integer", "minimum": 1,
                          "maximum": 4},
            "rewrap": {"type": "boolean"},
            "style_preset": {"type": "string",
                             "enum": ["broadcast",
                                      "shorts-quantum"]},
            "language": {"type": "string", "enum": ["en", "fr"]},
            "translate_from": {"type": "string",
                               "enum": ["en", "fr"]},
            "translate_to": {"type": "string",
                             "enum": ["en", "fr"]},
            "spellcheck_mode": {"type": "string",
                                "enum": ["fix", "report"]},
            "linguistic_mode": {"type": "string",
                                "enum": ["fix", "report"]},
            "caption_animation": {"type": "string", "enum": [
                "fade", "none", "pop", "rise"]},
            "caption_dynamic": {"type": "boolean"},
            "caption_karaoke": {"type": "boolean"},
        },
        required=["action", "caption_id"]),
    _plan_spec(
        "yourcut.color_update",
        "Étalonnage couleur d'un clip (effet color créé ou remplacé "
        "en lot atomique). Sans paramètre fin : intensity 0..1 "
        "legacy (saturation 1+intensity, contraste couplé). Avec "
        "paramètres fins (brightness/contrast -1..1, "
        "saturation_amount 0..3, temperature -1 froid..+1 chaud, "
        "tint -1 vert..+1 magenta, gamma 0,1..3, vibrance -1..1 "
        "saturation sélective, shadows/midtones/highlights -1..1 "
        "tons foncés/moyens/clairs, roues chromatiques "
        "wheel_shadows/midtones/highlights_red/green/blue -1..1, "
        "correction secondaire selective_range (enum fermé "
        "reds/yellows/greens/cyans/blues/magentas/whites/"
        "neutrals/blacks) + selective_cyan/magenta/yellow/black "
        "-1..1, sélection par couleur HSL hsl_range (enum fermé "
        "reds/yellows/greens/cyans/blues/magentas) + "
        "hsl_hue_shift/hsl_saturation_shift/hsl_intensity_shift "
        "-1..1 dans la sélection seule, isolation isolate_range "
        "(même enum, autres familles désaturées), plage de "
        "luminance luma_min/luma_max 0..1 + luma_shift -1..1 "
        "dans la plage seule, correction de peau skin_strength "
        "0..1 + skin_warmth -1..1 (masque tons chair heuristique "
        "Cb/Cr, pas détection de visage), bruit chromatique "
        "chroma_denoise 0..1, bruit temporel temporal_denoise "
        "0..1, netteté sélective selective_sharpen 0..1 limitée "
        "à sharpen_range, tone mapping tone_map "
        "reinhard/hable/mobius + tone_map_strength 0..1, masque "
        "colorimétrique color_mask_mode off/white_black/"
        "color_gray + color_mask_range, conversion d'espace "
        "color_space_convert off/bt601_to_bt709/bt709_to_bt2020/"
        "bt2020_to_bt709, livraison HDR hdr_delivery off/pq/hlg "
        "(zscale BT.2020 PQ/HLG, rendu timeline 8 bits déclaré, "
        "pas un master HDR 10 bits certifié), livraison SDR "
        "sdr_delivery off/from_pq/from_hlg vers BT.709, jamais "
        "HDR et SDR simultanés, simulation pellicule film_look "
        "off/warm_stock/cool_stock/noir_stock (simulation "
        "déclarée, pas une émulation de stock certifiée), grain "
        "film_grain_strength 0..1 + film_grain_mode mono/color, "
        "scintillement film_flicker_strength 0..1, fuite de "
        "lumière light_leak_strength 0..1 + light_leak_side "
        "left/right/top, halation halation_strength 0..1 "
        "(halo chaud hautes lumières) et bloom "
        "cinématographique bloom_strength 0..1 (halo neutre), "
        "vignettage vignette_strength 0..1 (coins assombris), "
        "caméra 680-690 : panoramique camera_pan_strength "
        "-1..1, tilt camera_tilt_strength -1..1, dolly zoom "
        "dolly_zoom_strength 0..1 (approx. 2D déclarée), "
        "hyperlapse hyperlapse_strength 0..1 (saut de frames, "
        "durée raccourcie), déflou de mouvement "
        "motion_deblur_strength 0..1, simulation objectif "
        "lens_simulation_strength 0..1 + camera_lens_profile "
        "wide_24/standard_50/tele_135/anamorphic, "
        "distorsion distortion_strength -1..1, aberration "
        "chromatique chromatic_aberration_strength 0..1, glow "
        "effect_glow_strength 0..1, pixelisation "
        "pixelate_strength 0..1, mosaïque mosaic_strength 0..1, "
        "flou directionnel directional_blur_strength 0..1 + "
        "directional_blur_angle_deg 0..90, flou radial "
        "radial_blur_strength 0..1, réduction du bruit vidéo "
        "video_denoise_strength 0..1, bruit numérique "
        "digital_noise_strength 0..1, flou de mouvement "
        "motion_blur_strength 0..1, lens flare "
        "lens_flare_strength 0..1, glitch glitch_strength "
        "0..1, VHS vhs_strength 0..1, écho visuel "
        "visual_echo_strength 0..1, effets de lumière "
        "light_effects_strength 0..1, particules "
        "particles_strength 0..1, étincelles "
        "sparks_strength 0..1, pluie rain_strength 0..1, "
        "neige snow_strength 0..1, fumée smoke_strength "
        "0..1, feu fire_strength 0..1, brouillard "
        "fog_strength 0..1, éclairs lightning_strength "
        "0..1, ondulations ripples_strength 0..1, "
        "déformation liquide liquid_strength 0..1, rétro "
        "retro_strength 0..1, déformation de visage "
        "face_warp_strength 0..1 (renflement central, "
        "aucune détection prétendue), réflexion "
        "mirror_reflection_strength 0..1, profondeur "
        "depth_strength 0..1, caméra camera_strength "
        "0..1, mouvement motion_effect_strength 0..1, "
        "masque circulaire mask_circle_radius 0..1 "
        "(extérieur noir), masque elliptique "
        "mask_ellipse_rx/mask_ellipse_ry 0..1 ensemble, "
        "masque polygonal mask_polygon_radius 0..1 + "
        "mask_polygon_sides 0..1 (3..12 côtés), masque "
        "Bézier approché mask_bezier_strength 0..1 (courbe "
        "fermée lisse déclarée, aucune poignée prétendue), "
        "masque animé mask_animated_strength 0..1 (rayon "
        "pulsant), masques multiples mask_multi_radius 0..1 "
        "(deux cercles union), contours progressifs "
        "mask_feather_strength 0..1, inversion de masque "
        "mask_invert_strength 0..1, pack d'effets pro "
        "effect_pack_strength 0..1 (bundle vignette/chaud/"
        "contraste déclaré), masque main levée "
        "mask_freehand_strength 0..1 (contour irrégulier "
        "déclaré), suivi de masque mask_track_strength 0..1 "
        "(centre en trajectoire), rotoscopie manuelle "
        "mask_roto_strength 0..1 (rayon par paliers), luma "
        "key luma_key_strength 0..1 (seuil luminance), canal "
        "alpha alpha_channel_strength 0..1 (vue alpha), "
        "compositing multicouche composite_multilayer_strength "
        "0..1 (bandes de calques geq déclarées), précomposition "
        "precompose_strength 0..1 (encadré geq déclaré), "
        "compositions imbriquées nested_composition_strength "
        "0..1 (encadrés geq emboîtés déclarés), compositing "
        "par calques layer_composite_strength 0..1 (colonnes "
        "de calques geq déclarées), fusion de vidéos "
        "video_merge_strength 0..1 (moitié inversée geq "
        "déclarée), animation d'images "
        "image_animation_strength 0..1 (fenêtre mobile geq "
        "déclarée)) "
        ": les autres "
        "restent neutres et intensity est alors ignorée. "
        "Lot wave32 : color_nodes graphe DAG sérialisé "
        "n1:brightness=0.2;n2:contrast=0.3<n1 (450, kinds "
        "brightness/contrast/saturation/gamma/temperature/tint/"
        "vibrance, entrées multiples fusionnées par moyenne "
        "déclarée), aces_pipeline off|aces_filmic|aces_cg + "
        "aces_strength (460, courbe filmique ACES approchée, "
        "pas un OCIO certifié), custom_space "
        "nom:rx,ry;gx,gy;bx,by;wx,wy;gamma (462, matrice "
        "RP177 vers sRGB au rendu). "
        "Pas de LUT timeline : yourcut.lut_apply "
        "produit un artefact à réimporter." + _PLAN_NOTE,
        idempotent=True,
        properties={"effect_id": _ID_SCHEMA, "clip_id": _ID_SCHEMA,
                    "intensity": _INTENSITY_SCHEMA,
                    **{k: _EFFECT_FINE_PROPS[k] for k in _COLOR_FINE_KEYS}},
        required=["effect_id", "clip_id", "intensity"]),
    _action_spec(
        "yourcut.voice_generate",
        "Génère une voix Kokoro locale (voix prédéfinie du catalogue "
        "fermé, poids externes provisionnés par l'hôte ; aucun "
        "clonage par cet outil). Approbation renforcée par "
        "approval_request_id, comme render_create : premier appel = "
        "demande déposée avec les paramètres exacts, réappel après "
        "approbation humaine hors MCP = génération unique (rejeu par "
        "idempotency_key). Sans provisionnement hôte, refus typé "
        "write_not_available sans demande d'approbation.",
        properties=_VOICE_PROPS,
        required=["text", "voice_id", "language"]),
    _action_spec(
        "yourcut.render_create",
        "Lance un rendu vidéo local de la timeline (preset du "
        "catalogue fermé ou utilisateur user-* de preset_create, "
        "CRF recommandé par défaut ou crf borné "
        "12-32, loudnorm deux passes, QA loudness/débit/décodage, "
        "aperçu avant/après sauf include_before_after=false). "
        "Approbation renforcée par approval_request_id : premier "
        "appel = demande déposée avec les paramètres exacts, réappel "
        "après approbation humaine hors MCP = job persistant "
        "démarré (suivre avec job_status, annuler avec job_cancel). "
        "delivery optionnel : master broadcast MXF/DNxHR, HDR "
        "HEVC Main10 PQ/HLG + HDR10 mesuré/fourni, SDR ProRes "
        "tone-map explicite, ou versions internationales par "
        "locale, avec QC livraison mesuré (norme, niveaux, "
        "coupures, plage légale). Lot wave47 encodage "
        "(852,853,854,855,856,858,859,860,861,862,863) : "
        "fps_num/fps_den (852), crf (856), encoder_preference "
        "cpu/software = libx264 local (858/860), gpu/hardware "
        "= refus typé engine_unavailable non promouvable avant "
        "approbation (859/857 lot wave2-z10, aucun encodeur "
        "matériel branché, fallback CPU mesuré) ; "
        "débit/CBR/VBR/multipasse/audio via preset_create. "
        "L'artefact est publié dans le bundle (exports/) seulement "
        "après QA structurelle ; le résultat donne id + hash, "
        "jamais de chemin. Lot36 : profil user-* HDR "
        "(preset_create hdr_mode=hdr10/hlg + hevc) = export HEVC "
        "10 bits BT.2020 PQ/HLG avec mastering/MaxCLL et QA tags ; "
        "checkpoint_segments=true force le rendu par segments "
        "checkpointés (reprise après interruption : relancer les "
        "mêmes paramètres réutilise les segments finis, hash "
        "vérifié). "
        "Lot wave50-48 : color_depth 8|10 "
        "(864, pix_fmt prouvé ffprobe ; combinaison codec/"
        "profondeur non rendable = refus typé "
        "color_depth_unsupported avant approbation), "
        "output_metadata allowlist title/comment/copyright "
        "(866, aucune métadonnée source recopiée), ranges "
        "1 à 8 zones {start_s,end_s} triées sans chevauchement "
        "(872 rendu partiel / 873 zones sélectionnées, sortie "
        "concaténée, calcul interne complet déclaré). "
        "Lot 2026-12-27 : subtitle_mode "
        "auto/burned (incrustés)/embedded (flux mov_text/srt/"
        "webvtt intégré)/none, watermark_text 1-40 caractères "
        "(filigrane haut-droite semi-transparent), range "
        "full/in_out (zone timeline.set_in_out), audio_only + "
        "audio_format mp3/wav/ogg/flac/m4a (export audio seule), "
        "chapitres depuis les marqueurs kind=chapter.",
        properties={
            "preset_id": {"type": "string",
                          "pattern": RENDER_PRESET_PATTERN},
            "timeline_id": _ID_SCHEMA,
            "width": {"type": "integer", "minimum": 16, "maximum": 7680},
            "height": {"type": "integer", "minimum": 16, "maximum": 7680},
            "fps_num": {"type": "integer", "minimum": 1,
                        "maximum": 120120},
            "fps_den": {"type": "integer", "minimum": 1,
                        "maximum": 1001},
            "crf": {"type": "integer", "minimum": 12, "maximum": 32},
            "include_before_after": {"type": "boolean"},
            "memory_budget_mb": {"type": "integer", "minimum": 64,
                                 "maximum": 65536},
            "subtitle_mode": {"type": "string", "enum": [
                "auto", "burned", "embedded", "none"]},
            "watermark_text": {"type": "string", "minLength": 1,
                               "maxLength": 40},
            "range": {"type": "string",
                      "enum": ["full", "in_out"]},
            "audio_only": {"type": "boolean"},
            "audio_format": {"type": "string", "enum": [
                "mp3", "wav", "ogg", "flac", "m4a"]},
            "priority": {"type": "integer", "minimum": -10,
                         "maximum": 10},
            "checkpoint_segments": {"type": "boolean"},
            "color_depth": {"type": "integer", "enum": [8, 10]},
            "output_metadata": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1,
                              "maxLength": 200},
                    "comment": {"type": "string", "minLength": 1,
                                "maxLength": 200},
                    "copyright": {"type": "string", "minLength": 1,
                                  "maxLength": 200}},
                "additionalProperties": False},
            "ranges": {
                "type": "array", "minItems": 1, "maxItems": 8,
                "items": {
                    "type": "object",
                    "properties": {
                        "start_s": {"type": "number",
                                    "minimum": 0},
                        "end_s": {"type": "number",
                                  "minimum": 0}},
                    "required": ["start_s", "end_s"],
                    "additionalProperties": False}},
            "delivery": _DELIVERY_SCHEMA,
            "encoder_preference": {"type": "string", "enum": [
                "cpu", "software", "gpu", "hardware"]},
        },
        required=["preset_id"]),
    _action_spec(
        "yourcut.export_interchange",
        "Exporte un fichier d'échange (OTIO/EDL/FCPXML/SRT/VTT/ASS/"
        "AAF/projet complet ZIP, mp4_subtitles = rendu MP4 + "
        "piste sous-titres intégrée mov_text vérifiée ffprobe "
        "(lot wave32 590) ; lot 39 : cinema4d/unreal/"
        "project_mgmt/dam/production = package d'échange local "
        "manifeste+médias, aucun envoi ; wave2-z08 : "
        "dcp_local/imf_local = structure DCP/IMF locale "
        "ASSETMAP/CPL/PKL XML + hash revérifiés, essence codec "
        "d'origine, NON conforme cinéma (pas JPEG2000-XYZ/KDM/"
        "validateur), blender_local = scène 3D locale "
        "OBJ/MTL/JSON + PNG, Blender non lancé, aucun .blend ; "
        "wave2-z15 1293 : after_effects = pont local "
        "manifeste+JSX ExtendScript+SRT, pas un .aep, "
        "Adobe jamais lancé ; wave6 HANDOFF "
        "1294 audition/1295 media_encoder/1296 fusion/"
        "1297 fairlight/1298 pro_tools/1299 logic_pro + "
        "1301 cinema4d/1302 unreal enrichis = paquet "
        "d'échange en formats ouverts (xmeml XML, EDL "
        "CMX3600, OTIO, FCPXML, stems WAV 48kHz/24bits, "
        "preset .epr XML + dossier surveillé, .comp Fusion, "
        "CFB/OLE2 AAF-like, USD ASCII + séquence PNG) "
        "généré puis relu/validé par mesure, logiciel "
        "propriétaire jamais lancé ni prouvé ouvert, "
        "pas de Dynamic Link) "
        "dans le bundle (exports/), avec rapport de pertes "
        "obligatoire dans le résultat (id + hash, jamais de chemin "
        "ni de contenu). ASS transporte le style fermé des "
        "sous-titres (captions_update) ; SRT/VTT texte seul. "
        "Lot26 handoff_target=audition/fusion/fairlight : "
        "manifeste de remise local (pistes/gains/pertes, "
        "ouverture manuelle, stems non générés, aucun envoi). "
        "Lot36 consolidate_media=true (+ handle_ms 0..5000) : "
        "paquet ZIP local de médias consolidés (plages utilisées "
        "+ handles, fusion des chevauchements, yourcut.json "
        "relinké réimportable, manifeste hash) à côté du fichier "
        "d'échange. Approbation renforcée par "
        "approval_request_id, comme render_create.",
        properties={
            "format": {"type": "string",
                       "enum": ["otio", "edl", "fcpxml", "srt", "vtt",
                                "ass", "mp4_subtitles", "aaf",
                                "project", "cinema4d", "unreal",
                                "project_mgmt", "dam",
                                "production", "dcp_local",
                                "imf_local", "blender_local",
                                "after_effects",
                                "audition", "media_encoder",
                                "fusion", "fairlight",
                                "pro_tools", "logic_pro"]},
            "timeline_id": _ID_SCHEMA,
            "handoff_target": {"type": "string",
                               "enum": ["audition", "fusion",
                                        "fairlight"]},
            "consolidate_media": {"type": "boolean"},
            "handle_ms": {"type": "integer", "minimum": 0,
                          "maximum": 5000},
        },
        required=["format"]),
    _action_spec(
        "yourcut.lottie_import",
        "Importe une animation Lottie (.json ou .lottie dotLottie) "
        "déjà déposée par l'utilisateur (CLI locale : yourcut "
        "import deposit --kind lottie, contenu sondé), par asset_id "
        "et sha256 exacts (jamais de chemin ni d'URL libre), dans "
        "le projet EffectCraft du bundle via le moteur réel "
        "file.importLottie. Approbation renforcée par "
        "approval_request_id : premier appel = demande déposée "
        "après validation complète (dépôt, kind, hash, moteur "
        "présent), réappel après approbation humaine = import "
        "unique. Retourne comp_id opaque, items_count et warnings "
        "moteur. Lot 39 id 1323 : timeline_render=true rend la "
        "composition localement (formes/solides, transforms "
        "animés) en WebM et la pose comme clip sur la timeline "
        "(track/start_ms/width/height/fps optionnels), sans "
        "moteur EffectCraft. wave3-lot19 1321 : local=true "
        "importe le .json/.lottie déposé dans le bundle (asset "
        "animation + métadonnées mesurées, bundle_asset_id "
        "retourné), sans moteur.",
        properties={
            "asset_id": _ID_SCHEMA,
            "sha256": {"type": "string",
                       "pattern": r"^(sha256:)?[0-9a-f]{64}$"},
            "timeline_render": {"type": "boolean"},
            "local": {"type": "boolean"},
            "track": {"type": "string",
                      "enum": ["V1", "V2", "V3"]},
            "start_ms": {"type": "integer", "minimum": 0,
                         "maximum": 86400000},
            "width": {"type": "integer", "minimum": 16,
                      "maximum": 1920},
            "height": {"type": "integer", "minimum": 16,
                       "maximum": 1920},
            "fps": {"type": "integer", "minimum": 1,
                    "maximum": 60},
        },
        required=["asset_id", "sha256"]),
    _action_spec(
        "yourcut.lottie_export",
        "Exporte une composition du projet EffectCraft du bundle "
        "en Lottie JSON (format=json) ou dotLottie (format=lottie) "
        "dans exports/ via le moteur réel file.exportLottie ; "
        "comp_id opaque de lottie_import, absent = composition "
        "active. Approbation renforcée par approval_request_id. "
        "Retourne export_id, format, bytes, sha256 et warnings "
        "(pertes non exprimables), jamais de chemin ni de contenu, "
        "jamais d'écrasement. wave3-lot19 1322 : local=true + "
        "bundle_asset_id (de lottie_import local=true) réexporte "
        "en JSON ou dotLottie mesuré et relu, sans moteur.",
        properties={
            "comp_id": {"type": "string",
                        "pattern": r"^comp_[0-9]{1,18}$"},
            "format": {"type": "string",
                       "enum": ["json", "lottie"]},
            "include_expressions": {"type": "boolean"},
            "text_as_shapes": {"type": "boolean"},
            "local": {"type": "boolean"},
            "bundle_asset_id": _ID_SCHEMA,
        },
        required=["format"]),
    _action_spec(
        "yourcut.history_undo",
        "Annule le dernier lot appliqué (révision monotone). "
        "Approbation par approval_request_id, comme project_create.",
        properties={}, required=[], destructive=True),
    _action_spec(
        "yourcut.history_redo",
        "Refait le dernier lot annulé. Approbation par "
        "approval_request_id.",
        properties={}, required=[], destructive=True),
    _action_spec(
        "yourcut.project_snapshot",
        "Crée un instantané nommé du projet (copie du document "
        "maître, jamais d'écrasement). destination=external + "
        "destination_id opaque = sauvegarde externe du bundle "
        "entier (manifeste SHA-256 vérifié) vers la destination "
        "configurée par l'utilisateur sur l'appareil, jamais un "
        "chemin donné par l'IA ; non configurée = refus typé "
        "avant approbation. Lot 39 id 1206 : destination=archive "
        "archive le projet terminé (copie vérifiée + manifeste, "
        "restaurable via project_create restore_archive_id). "
        "Lot wave2 x01 id 13 : destination=export exporte le "
        "projet en archive zip vérifiée (manifeste SHA-256) "
        "dans le registre d'exports de l'appareil, rend "
        "export_id importable via project_create import_id. "
        "Approbation par approval_request_id.",
        properties={
            "label": _ID_SCHEMA,
            "destination": {"type": "string",
                            "enum": ["local", "external",
                                     "archive", "export"]},
            "destination_id": _ID_SCHEMA,
            "lock_holder_id": _ID_SCHEMA,
        }, required=["label"]),
    _spec(
        "yourcut.job_start",
        "Démarre un job local long (kind allowlisté par le serveur, "
        "ex. qa_report) sans bloquer l'appel ; suivre avec job_status, "
        "annuler avec job_cancel, réordonner la file avec "
        "job_priority_set (priority initiale optionnelle -10..10, "
        "défaut 0). Jobs persistés (store local relu "
        "au redémarrage). Les kinds à approbation renforcée (render) "
        "sont refusés ici : passer par l'outil dédié approuvé "
        "(render_create).",
        SCOPE_WRITE, idempotent=True,
        properties={
            "kind": {"type": "string",
                     "enum": ["qa_report", "render"],
                     "description": "Type de job : qa_report = rapport "
                                    "QA du projet (params.project_id) ; "
                                    "render = rendu, refusé ici car "
                                    "approbation renforcée requise "
                                    "(passer par yourcut.render_create)."},
            "params": {"type": "object",
                       "description": "Paramètres du job selon kind : "
                                      "qa_report exige project_id "
                                      "(render_id/report_id optionnels) ; "
                                      "render (refusé ici, voir "
                                      "render_create) accepte project_id, "
                                      "preset_id, expected_revision et les "
                                      "options de rendu ci-dessous.",
                       "properties": {
                           "project_id": _ID_SCHEMA,
                           "render_id": _ID_SCHEMA,
                           "report_id": _ID_SCHEMA,
                           "preset_id": _ID_SCHEMA,
                           "timeline_id": _ID_SCHEMA,
                           "expected_revision": {
                               "type": "integer", "minimum": 0,
                               "description": "Révision attendue du "
                                              "projet (render)."},
                           "width": {"type": "integer", "minimum": 16,
                                     "maximum": 7680,
                                     "description": "Largeur paire du "
                                                    "rendu (avec "
                                                    "height)."},
                           "height": {"type": "integer", "minimum": 16,
                                      "maximum": 7680,
                                      "description": "Hauteur paire du "
                                                     "rendu (avec "
                                                     "width)."},
                           "fps_num": {"type": "integer", "minimum": 1,
                                       "maximum": 120120,
                                       "description": "Numérateur des "
                                                      "images/seconde "
                                                      "(avec fps_den)."},
                           "fps_den": {"type": "integer", "minimum": 1,
                                       "maximum": 1001,
                                       "description": "Dénominateur des "
                                                      "images/seconde "
                                                      "(avec fps_num)."},
                           "crf": {"type": "integer", "minimum": 12,
                                   "maximum": 32,
                                   "description": "Qualité vidéo CRF "
                                                  "12..32 (render)."},
                           "include_before_after": {
                               "type": "boolean",
                               "description": "Inclure l'aperçu "
                                              "avant/après (render, "
                                              "défaut vrai)."},
                           "memory_budget_mb": {
                               "type": "integer", "minimum": 64,
                               "maximum": 65536,
                               "description": "Plafond mémoire du "
                                              "rendu en Mio."},
                           "preset_sha256": {
                               "type": "string",
                               "pattern": "^[0-9a-f]{64}$",
                               "description": "Empreinte SHA-256 du "
                                              "preset (render)."},
                           "color_depth": {"type": "integer",
                                           "enum": [8, 10]},
                           "output_metadata": {
                               "type": "object",
                               "properties": {
                                   "title": {"type": "string",
                                             "maxLength": 200},
                                   "comment": {"type": "string",
                                               "maxLength": 200},
                                   "copyright": {
                                       "type": "string",
                                       "maxLength": 200}},
                               "additionalProperties": False},
                           "ranges": {
                               "type": "array", "minItems": 1,
                               "maxItems": 8,
                               "items": {
                                   "type": "object",
                                   "properties": {
                                       "start_s": {
                                           "type": "number",
                                           "minimum": 0},
                                       "end_s": {
                                           "type": "number",
                                           "minimum": 0}},
                                   "required": ["start_s", "end_s"],
                                   "additionalProperties": False}}},
                       "additionalProperties": False},
            "idempotency_key": {"type": "string", "minLength": 1,
                                "maxLength": 256},
            "priority": {"type": "integer", "minimum": -10,
                         "maximum": 10},
        },
        required=["kind", "idempotency_key"]),
    _spec(
        "yourcut.job_cancel",
        "Annule un job (coopératif : en file = jamais démarré, en "
        "cours = arrêt au prochain point de contrôle, aucun résultat "
        "partiel publié).",
        SCOPE_WRITE, idempotent=True, destructive=True,
        properties={"job_id": _ID_SCHEMA}, required=["job_id"]),
]

JOB_READ_SPECS: list[dict[str, Any]] = [
    _spec(
        "yourcut.job_status",
        "État d'un job local : statut, progression 0..1, message, "
        "eta_s honnête (extrapolée si progression mesurable, sinon "
        "null + eta_basis), résultat ou erreur typée.",
        SCOPE_READ, idempotent=True, read_only=True,
        properties={"job_id": _ID_SCHEMA}, required=["job_id"]),
    _spec(
        "yourcut.job_list",
        "Liste les jobs locaux récents et les kinds disponibles.",
        SCOPE_READ, idempotent=True, read_only=True,
        properties={"limit": {"type": "integer", "minimum": 1,
                              "maximum": 200}},
        required=[]),
]

# Canoniques branchés vagues 1+2+3+4 + vitesse + titres +
# job_priority_set + publish_* (34/34) : specs typées des
# adaptateurs registry_tools, scopes alignés dans
# scopes._CANONICAL_READ/WRITE_TOOLS (lecture + écriture approuvée
# signée renforcée dont publish_create en paquet local +
# clip_speed_set/text_update en plan approuvé + job_priority_set
# en file de jobs + publish_update/cancel en refus explicite sans
# connecteur, avant approbation).
CANONICAL_TOOL_SPECS: list[dict[str, Any]] = _canonical_tool_specs()
_CANONICAL_WRITE = frozenset(f"yourcut.{n}" for n in WRITE_BRANCHED)
_CANONICAL_PLAN = frozenset(
    f"yourcut.{n}" for n in PLAN_WRITE_BRANCHED)

# ---------------------------------------------------------------------------
# Porte du registre gelé (registry.py) : aucun outil hors registre.
# ---------------------------------------------------------------------------

_REGISTRY_BY_NAME = {entry.nom_complet: entry
                     for entry in _registry.ENTREES}


def _registry_refusal_reason(spec: Mapping[str, Any]) -> Optional[str]:
    """``None`` si la spec peut s'enregistrer, sinon la raison exacte.

    Enregistrable = nom présent au registre gelé, statut enregistré
    (``branche`` ou ``declare_non_branche``) et scope de la spec égal
    au scope du registre. Un alias de migration n'est jamais un outil.
    """
    name = spec.get("name")
    if not isinstance(name, str) or not name.startswith("yourcut."):
        return "nom hors préfixe yourcut."
    court = name.removeprefix("yourcut.")
    if court in _registry.ALIAS:
        return ("alias de migration, jamais exposé au MCP "
                f"(cible : yourcut.{_registry.ALIAS[court][0]})")
    entry = _REGISTRY_BY_NAME.get(name)
    if entry is None:
        return "absent du registre gelé (cœur 72)"
    if not entry.registered:
        return f"canonique non enregistré (statut {entry.statut})"
    if spec.get("scope") != entry.scope:
        return (f"scope divergent du registre "
                f"({spec.get('scope')} != {entry.scope})")
    return None


def _gate_specs(specs: Iterable[dict[str, Any]], *,
                strict: bool) -> tuple[list[dict[str, Any]],
                                        dict[str, str]]:
    """Filtre des specs candidates par la porte du registre.

    ``strict=True`` (specs du serveur lui-même) : tout refus est un
    bug de câblage, le démarrage échoue (fail-closed) plutôt que
    d'exposer ou de masquer en silence. ``strict=False`` (candidats
    externes, médias) : les refusés sont rapportés, jamais listés.
    """
    accepted: list[dict[str, Any]] = []
    refused: dict[str, str] = {}
    for spec in specs:
        reason = _registry_refusal_reason(spec)
        if reason is None:
            accepted.append(spec)
        else:
            refused[str(spec.get("name"))] = reason
    if strict and refused:
        raise RuntimeError(
            "specs serveur hors registre gelé, démarrage refusé : "
            + "; ".join(f"{n} ({r})" for n, r in sorted(refused.items())))
    return accepted, refused


# Les specs du serveur (lecture, jobs, canoniques, écriture) doivent
# toutes passer la porte ; sinon le serveur ne démarre pas.
_gate_specs(list(tool_specs()) + JOB_READ_SPECS + CANONICAL_TOOL_SPECS
            + WRITE_TOOL_SPECS + EXTRA_TOOL_SPECS + MODES_TOOL_SPECS
            + MEDIA_ORGANIZE_TOOL_SPECS + WORKSPACE_TOOL_SPECS
            + TIMELINE_SYNC_TOOL_SPECS + TRANSCRIPT_TOOL_SPECS
            + SCENE3D_TOOL_SPECS + INTERPOLATION_TOOL_SPECS,
            strict=True)

# Enregistrement des adaptateurs médias : les 7 specs candidates
# passent la même porte. Seul voice_generate est au registre (déjà
# publié ci-dessus avec le canal d'approbation renforcée, schéma
# métier repris de l'adaptateur) ; les 6 autres sont refusés par le
# gel — jamais listés, appel refusé typé tool_not_in_registry —
# jusqu'à une décision d'accueil au registre + table des scopes.
MEDIA_TOOL_SPECS: list[dict[str, Any]] = list(_MEDIA_CANDIDATE_SPECS)
_MEDIA_ACCEPTED, MEDIA_REFUSED_BY_REGISTRY = _gate_specs(
    MEDIA_TOOL_SPECS, strict=False)
_MEDIA_REFUSED_BY_NAME = {
    spec["name"]: spec for spec in MEDIA_TOOL_SPECS
    if spec["name"] in MEDIA_REFUSED_BY_REGISTRY
}

_WRITE_BY_NAME = {spec["name"]: spec for spec in WRITE_TOOL_SPECS}
_JOB_READ_BY_NAME = {spec["name"]: spec for spec in JOB_READ_SPECS}
_READ_BY_NAME = {spec["name"]: spec for spec in tool_specs()}
_CANONICAL_BY_NAME = {spec["name"]: spec for spec in CANONICAL_TOOL_SPECS}
_EXTRA_BY_NAME = {spec["name"]: spec for spec in EXTRA_TOOL_SPECS}
_MODES_BY_NAME = {spec["name"]: spec for spec in MODES_TOOL_SPECS}
_MEDIA_ORG_BY_NAME = {spec["name"]: spec
                      for spec in MEDIA_ORGANIZE_TOOL_SPECS}
_WORKSPACE_BY_NAME = {spec["name"]: spec
                      for spec in WORKSPACE_TOOL_SPECS}
_TIMELINE_SYNC_BY_NAME = {spec["name"]: spec
                          for spec in TIMELINE_SYNC_TOOL_SPECS}
_TRANSCRIPT_BY_NAME = {spec["name"]: spec
                       for spec in TRANSCRIPT_TOOL_SPECS}
_SCENE3D_BY_NAME = {spec["name"]: spec
                    for spec in SCENE3D_TOOL_SPECS}
_INTERPOLATION_BY_NAME = {spec["name"]: spec
                          for spec in INTERPOLATION_TOOL_SPECS}
# Canoniques non branchés : aucun (34/34, REFUSAL_REASONS vide).
# Le mécanisme reste pour tout futur canonique gelé avant son
# adaptateur : scope du registre d'abord, refus typé ensuite.
_UNAVAILABLE_SCOPES = {
    entry.nom_complet: entry.scope
    for entry in _registry.ENTREES if entry.nom in REFUSAL_REASONS
}

# Outils d'écriture réellement branchés sur un plan approuvé.
_PLAN_TOOLS = frozenset({
    "yourcut.timeline_apply_operations", "yourcut.clip_split",
    "yourcut.clip_trim", "yourcut.clip_move", "yourcut.transition_set",
    "yourcut.effect_add", "yourcut.effect_update",
    "yourcut.keyframe_set", "yourcut.audio_mix_update",
    "yourcut.captions_update", "yourcut.color_update",
})
# Déclarés + schémas complets, moteurs non branchés : aucun outil
# de base dans ce cas depuis le 2026-12-22 (transition_set et
# keyframe_set branchés sur les opérations core transition.set /
# keyframe.set en plan approuvé ; asset_import et voice_generate
# routés en approbation renforcée). Le mécanisme reste pour tout
# futur outil déclaré avant son moteur : refus typé honnête.
_NOT_WIRED: dict[str, str] = {}
_ACTION_TOOLS = frozenset({
    "yourcut.project_create", "yourcut.history_undo",
    "yourcut.history_redo", "yourcut.project_snapshot",
    "yourcut.render_create", "yourcut.export_interchange",
    "yourcut.asset_import", "yourcut.lottie_import",
    "yourcut.lottie_export",
})

_FORBIDDEN_ARG_KEYS = {
    "approved", "approval", "consent", "user_approved",
    "path", "command", "shell", "url", "filtergraph",
}


def _public_spec(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": spec["name"],
        "description": spec["description"],
        "inputSchema": copy.deepcopy(spec["inputSchema"]),
        "outputSchema": copy.deepcopy(spec["outputSchema"]),
        "annotations": dict(spec["annotations"]),
        "_meta": {"quantum/scope": spec["scope"]},
    }


class _ToolRefusal(Exception):
    """Refus typé d'un appel d'outil (résultat isError)."""

    def __init__(self, code: str, message: str, **extra: Any):
        super().__init__(message)
        self.payload: dict[str, Any] = {"code": code, "message": message,
                                        **extra}


def _validate_args(spec: Mapping[str, Any], arguments: Mapping[str, Any],
                   *, skip_required: Iterable[str] = ()) -> None:
    """Valide les arguments contre le schéma publié (sous-ensemble JSON).

    Le schéma annoncé est le schéma enforced : types, bornes, motifs,
    énumérations, longueurs. Les opérations imbriquées sont validées
    par le catalogue typé (WritePath), pas ici.
    """
    schema = spec["inputSchema"]
    props = schema["properties"]
    skip = set(skip_required)
    missing = [key for key in schema["required"]
               if key not in skip and arguments.get(key) is None]
    if missing:
        raise _ToolRefusal(
            "invalid_argument",
            f"Argument(s) requis manquant(s) pour {spec['name']} : "
            f"{', '.join(missing)}.")
    for key, value in arguments.items():
        prop = props.get(key)
        if prop is None or value is None:
            continue
        _validate_value(spec["name"], key, value, prop)
    # Vague 24 : livraison HDR et SDR simultanées = contradiction,
    # refusée avant approbation (color_update/effect_*).
    if arguments.get("hdr_delivery", "off") != "off" \
            and arguments.get("sdr_delivery", "off") != "off":
        raise _ToolRefusal(
            "invalid_argument",
            f"{spec['name']} : hdr_delivery et sdr_delivery "
            "simultanés, livraison contradictoire refusée.")


def _validate_value(tool: str, key: str, value: Any,
                    prop: Mapping[str, Any]) -> None:
    def bad(why: str) -> _ToolRefusal:
        return _ToolRefusal("invalid_argument",
                            f"{tool} : {key} {why}.")
    if "anyOf" in prop:
        # Une alternative doit valider entièrement (ex. value
        # nombre ou objet masque 357) ; sinon refus avec la
        # première raison, jamais d'acceptation partielle.
        first = None
        for alternative in prop["anyOf"]:
            try:
                _validate_value(tool, key, value, alternative)
                return
            except _ToolRefusal as exc:
                if first is None:
                    first = exc
        raise first
    kind = prop.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise bad("doit être une chaîne")
        if "minLength" in prop and len(value) < prop["minLength"]:
            raise bad("trop court")
        if "maxLength" in prop and len(value) > prop["maxLength"]:
            raise bad("trop long")
        if "pattern" in prop and not re.match(prop["pattern"], value):
            raise bad("format invalide")
        if "enum" in prop and value not in prop["enum"]:
            raise bad(f"valeur hors {prop['enum']}")
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise bad("doit être un entier")
        if "minimum" in prop and value < prop["minimum"]:
            raise bad(f"< {prop['minimum']}")
        if "maximum" in prop and value > prop["maximum"]:
            raise bad(f"> {prop['maximum']}")
    elif kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise bad("doit être un nombre fini")
        if "minimum" in prop and value < prop["minimum"]:
            raise bad(f"< {prop['minimum']}")
        if "maximum" in prop and value > prop["maximum"]:
            raise bad(f"> {prop['maximum']}")
    elif kind == "array":
        if not isinstance(value, list):
            raise bad("doit être une liste")
        if "minItems" in prop and len(value) < prop["minItems"]:
            raise bad("liste trop courte")
        if "maxItems" in prop and len(value) > prop["maxItems"]:
            raise bad("liste trop longue")
    elif kind == "object":
        if not isinstance(value, dict):
            raise bad("doit être un objet")
        nested = prop.get("properties") or {}
        if nested or prop.get("additionalProperties") is False:
            unknown = sorted(set(value) - set(nested))
            if unknown and prop.get("additionalProperties") is False:
                raise bad(f"champs inconnus {unknown}")
            for req in prop.get("required") or []:
                if value.get(req) is None:
                    raise bad(f"champ {req} requis")
            for sub_key, sub_value in value.items():
                if sub_key in nested and sub_value is not None:
                    _validate_value(tool, f"{key}.{sub_key}",
                                    sub_value, nested[sub_key])
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise bad("doit être un booléen")


class McpServer:
    """Serveur MCP local sur un dossier de bundles, scopes au lancement."""

    def __init__(self, root: str | Path,
                 scopes: Iterable[str] = (SCOPE_READ,), *,
                 job_handlers: Optional[Mapping[str, Any]] = None,
                 media_adapters: Optional[Any] = None):
        self.root = Path(root)
        self._read_tools = ReadTools(root)
        self.granted_scopes = validate_scopes(
            [scope.strip() for scope in scopes if scope.strip()])
        self.scopes = expand_scopes(self.granted_scopes)
        self._initialized = False
        # Acteur de session unique, jamais un défaut partagé ni un
        # paramètre : remplacé par le nom du client MCP à initialize
        # s'il est fourni, sinon cette identité éphémère.
        self._actor_id = f"mcp:session-{secrets.token_hex(6)}"
        self._agent_loop: Optional[AgentLoop] = None
        # Adaptateurs médias injectés par l'hôte (jamais par le
        # client MCP) ; à défaut, construction paresseuse depuis le
        # provisionnement d'environnement, voir _media_adapters().
        self._media_adapters = media_adapters
        self._media_adapters_built = media_adapters is not None
        # Activation différée dans tous les scopes : construire le
        # serveur (lecture seule comprise) ne crée ni .yourcut-mcp ni
        # verrou ; la première soumission/persistance/mutation active.
        self._jobs = JobManager(
            store_path=self.root / ".yourcut-mcp" / "jobs.json",
            defer_store_activation=True)
        self._register_default_jobs()
        self._render_engine = register_render_job(self._jobs, self.root)
        # Lot wave2 x01 (IDs 4/5) : worker d'enregistrement
        # automatique en arrière-plan. Ne crée aucun fichier tant
        # qu'aucun projet n'est configuré (autosave_configure).
        from yourcut.mcp.project_lifecycle import AutosaveWorker
        self._autosave_worker = AutosaveWorker(self.root)
        for kind, handler in (job_handlers or {}).items():
            if isinstance(handler, tuple):
                self._jobs.register(kind, handler[0],
                                    approval_level=handler[1])
            else:
                self._jobs.register(kind, handler)

    # -- jobs par défaut : QA réel sur le bundle ------------------------------

    def _register_default_jobs(self) -> None:
        def validate(params: Mapping[str, Any]) -> dict[str, Any]:
            allowed = {"project_id", "render_id", "report_id"}
            unknown = sorted(set(params) - allowed)
            if unknown:
                raise JobError("invalid_argument",
                               "params qa_report non autorisés : "
                               + ", ".join(unknown))
            project_id = params.get("project_id")
            if not isinstance(project_id, str) \
                    or not re.match(_ID_SCHEMA["pattern"], project_id):
                raise JobError("invalid_argument",
                               "project_id requis pour qa_report")
            return dict(params)

        def qa_handler(ctx, params):
            ctx.progress(0.1, "Lecture du bundle…")
            ctx.progress(0.5, "Contrôles QA du bundle…")
            try:
                result = self._read_tools.call("yourcut.qa_report",
                                               dict(params))
            except ReadToolError as exc:
                raise JobError(exc.code, exc.message) from exc
            ctx.progress(0.9, "Rapport QA prêt.")
            return result

        self._jobs.register("qa_report", qa_handler, validate=validate)

    @property
    def agent_loop(self) -> AgentLoop:
        if self._agent_loop is None:
            self._agent_loop = AgentLoop(self.root,
                                         actor_id=self._actor_id)
        return self._agent_loop

    @property
    def jobs(self) -> JobManager:
        return self._jobs

    def approve_plan(self, plan_id: str, *,
                     expected_hash: str) -> dict:
        """Approbation par l'interface humaine embarquée (jamais MCP).

        Identité dérivée de la session locale, aucun paramètre
        d'identité ; ``expected_hash`` = hash du plan exact affiché
        à l'humain, revérifié avant signature (fail-closed).
        """
        return self.agent_loop.approve_plan(
            plan_id, expected_hash=expected_hash)

    def close(self) -> None:
        self._autosave_worker.close()
        self._jobs.close()

    # -- outils visibles ---------------------------------------------------

    def _visible_specs(self) -> list[dict[str, Any]]:
        all_specs = (list(_READ_BY_NAME.values()) + JOB_READ_SPECS
                     + CANONICAL_TOOL_SPECS + WRITE_TOOL_SPECS
                     + EXTRA_TOOL_SPECS + MODES_TOOL_SPECS
                     + MEDIA_ORGANIZE_TOOL_SPECS
                     + WORKSPACE_TOOL_SPECS
                     + TIMELINE_SYNC_TOOL_SPECS
                     + TRANSCRIPT_TOOL_SPECS
                     + SCENE3D_TOOL_SPECS
                     + INTERPOLATION_TOOL_SPECS)
        # Porte du registre en défense en profondeur : même si une
        # spec hors registre entrait dans une liste ci-dessus, elle
        # ne serait jamais listée (les médias refusés n'y sont pas).
        gated, _refused = _gate_specs(all_specs, strict=False)
        return filter_tools_list(gated, self.granted_scopes)

    # -- dispatch JSON-RPC ---------------------------------------------------

    def handle(self, message: Any) -> Optional[dict[str, Any]]:
        if not isinstance(message, dict):
            return self._error(None, _ERR_INVALID_REQUEST,
                               "Requête JSON-RPC objet attendue "
                               "(les lots/batch ne sont pas acceptés).")
        msg_id = message.get("id")
        is_notification = "id" not in message
        if isinstance(msg_id, bool) or not isinstance(
                msg_id, (str, int, type(None))):
            return self._error(None, _ERR_INVALID_REQUEST,
                               "id JSON-RPC invalide.")
        if message.get("jsonrpc") != "2.0" \
                or not isinstance(message.get("method"), str):
            if is_notification:
                return None
            return self._error(msg_id, _ERR_INVALID_REQUEST,
                               "Requête JSON-RPC 2.0 avec method attendue.")
        method = message["method"]
        params = message.get("params")
        if params is not None and not isinstance(params, dict):
            if is_notification:
                return None
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "params objet attendu.")
        params = params or {}
        if is_notification:
            return None
        if method == "ping":
            return self._result(msg_id, {})
        if method == "initialize":
            return self._initialize(msg_id, params)
        if not self._initialized:
            return self._error(msg_id, _ERR_NOT_INITIALIZED,
                               "initialize requis avant tout autre appel.")
        if method == "tools/list":
            return self._tools_list(msg_id, params)
        if method == "tools/call":
            return self._tools_call(msg_id, params)
        return self._error(msg_id, _ERR_METHOD_NOT_FOUND,
                           f"Méthode inconnue : {method}.")

    @staticmethod
    def _result(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": result}

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id,
                "error": {"code": code, "message": message}}

    def _initialize(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        if self._initialized:
            return self._error(msg_id, _ERR_INVALID_REQUEST,
                               "initialize déjà effectué pour cette session.")
        requested = params.get("protocolVersion")
        if not isinstance(requested, str) or not requested:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "protocolVersion (chaîne) requis.")
        version = requested if requested in PROTOCOL_VERSIONS \
            else PROTOCOL_VERSIONS[0]
        # Acteur = nom du client MCP (assaini) s'il est fourni, sinon
        # identité de session unique. Les scopes du client restent
        # ignorés (configuration serveur).
        client = params.get("clientInfo")
        if isinstance(client, dict):
            name = client.get("name")
            if isinstance(name, str):
                cleaned = re.sub(r"[^A-Za-z0-9_.\-:]", "-",
                                 name.strip())[:64].strip("-")
                if cleaned:
                    self._actor_id = f"mcp:{cleaned}"
        self._initialized = True
        return self._result(msg_id, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
            "instructions": (
                "Serveur MCP local YourCut (stdio, aucun réseau). "
                "Boucle agent : lire (project_list/timeline_get/"
                "captions_get), préparer yourcut.plan_preview "
                "(diff + hash, zéro mutation), demander à "
                "l'utilisateur d'approuver hors MCP (interface "
                "YourCut ou CLI locale d'approbation), puis appeler "
                "l'outil d'écriture avec plan_id, plan_hash, "
                "expected_revision et idempotency_key. Réessayer "
                "avant approbation ne consomme rien. undo/redo/"
                "snapshot/création passent par approval_request_id. "
                "Jobs longs : job_start, job_status (progression), "
                "job_cancel. Un hash fourni par l'appelant ne vaut "
                "jamais approbation."),
        })

    def _tools_list(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        if params.get("cursor") is not None:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "Pagination par curseur non supportée : "
                               "la liste complète tient en une réponse.")
        return self._result(msg_id, {
            "tools": [_public_spec(spec) for spec in self._visible_specs()],
        })

    # -- tools/call -----------------------------------------------------------

    def _tools_call(self, msg_id: Any,
                    params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments", {})
        if not isinstance(name, str) or not name:
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "name (chaîne) requis.")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "arguments objet attendu.")
        if is_raw_dispatch_name(name):
            return self._error(msg_id, _ERR_INVALID_PARAMS,
                               "Outil refusé : exécution brute interdite "
                               "dans le profil YourCut.")
        # Verrouillage du projet (lot 29, id 34) : un verrou
        # persistant scope=project refuse toute écriture MCP du
        # projet par un autre détenteur, avant toute approbation.
        # Lectures et libération du verrou restent possibles.
        if name not in ("yourcut.collab_lock_acquire",
                        "yourcut.collab_lock_release"):
            from yourcut.mcp.scopes import TOOL_SCOPES
            project_id = arguments.get("project_id")
            if (TOOL_SCOPES.get(name) == SCOPE_WRITE
                    and isinstance(project_id, str)):
                lock = project_lock_state(self.root, project_id)
                actor = (arguments.get("lock_holder_id")
                         or arguments.get("holder_id")
                         or arguments.get("author_id"))
                if lock is not None and actor != lock["holder_id"]:
                    return self._tool_error(msg_id, _ToolRefusal(
                        "project_locked",
                        f"Projet verrouillé par {lock['holder_id']}"
                        + (f" ({lock['reason']})"
                           if lock.get("reason") else "")
                        + " : écriture refusée jusqu'à libération "
                          "du verrou (yourcut.collab_lock_release "
                          "par le détenteur)."))
        # Lot wave2 x01 (cycle de vie projet, aucun nouvel
        # outil) : autosave/recovery/delete via workspace_*,
        # export via project_snapshot, import via project_create.
        from yourcut.mcp.project_lifecycle import is_lifecycle_call
        if is_lifecycle_call(name, arguments):
            return self._call_lifecycle(msg_id, name, arguments)
        # Lot 39 (stockage/production, aucun nouvel outil) :
        # paramètres étendus sur outils existants, routés vers
        # production_tools ; tout le reste garde son chemin.
        from yourcut.mcp.production_tools import is_lot39_call
        if is_lot39_call(name, arguments):
            return self._call_production(msg_id, name, arguments)
        if name in _READ_BY_NAME or name in _JOB_READ_BY_NAME:
            return self._call_read(msg_id, name, arguments)
        if name in _EXTRA_BY_NAME:
            return self._call_extra(msg_id, name, arguments)
        if name in _MODES_BY_NAME:
            return self._call_modes(msg_id, name, arguments)
        if name in _MEDIA_ORG_BY_NAME:
            return self._call_media_org(msg_id, name, arguments)
        if name in _WORKSPACE_BY_NAME:
            return self._call_workspace(msg_id, name, arguments)
        if name in _TIMELINE_SYNC_BY_NAME:
            return self._call_timeline_sync(msg_id, name, arguments)
        if name in _TRANSCRIPT_BY_NAME:
            return self._call_transcript(msg_id, name, arguments)
        if name in _SCENE3D_BY_NAME:
            return self._call_scene3d(msg_id, name, arguments)
        if name in _INTERPOLATION_BY_NAME:
            return self._call_interpolation(msg_id, name, arguments)
        if name in _CANONICAL_BY_NAME:
            return self._call_canonical(msg_id, name, arguments)
        if name in _UNAVAILABLE_SCOPES:
            return self._call_canonical_unavailable(
                msg_id, name, arguments)
        if name in _WRITE_BY_NAME:
            return self._call_write(msg_id, name, arguments)
        if name in _MEDIA_REFUSED_BY_NAME:
            return self._call_media_refused(msg_id, name)
        if name.startswith("yourcut."):
            # Hors registre gelé (inconnu ou alias de migration) :
            # refus typé, jamais d'exécution ni de demande
            # d'approbation. Le brut reste refusé plus haut (-32602).
            court = name.removeprefix("yourcut.")
            if court in _registry.ALIAS:
                reason = ("alias de migration, jamais un outil MCP "
                          f"(cible canonique : "
                          f"yourcut.{_registry.ALIAS[court][0]})")
            else:
                reason = "absent du registre gelé (cœur 72)"
            return self._tool_error(msg_id, _ToolRefusal(
                "tool_not_in_registry",
                f"{name} refusé : {reason}. Aucun outil hors "
                "registre n'est exécuté par ce serveur."))
        return self._error(msg_id, _ERR_INVALID_PARAMS,
                           f"Outil inconnu : {name}.")

    def _tool_result(self, msg_id: Any, payload: dict[str, Any],
                     *, is_error: bool) -> dict[str, Any]:
        return self._result(msg_id, {
            "content": [{
                "type": "text",
                "text": json.dumps(payload, ensure_ascii=False,
                                   separators=(",", ":"), allow_nan=False),
            }],
            "structuredContent": payload,
            "isError": is_error,
        })

    def _tool_error(self, msg_id: Any, refusal: _ToolRefusal) -> dict[str, Any]:
        return self._tool_result(msg_id, {"error": refusal.payload},
                                 is_error=True)

    # -- lot 39 stockage/production (production_tools) -----------------------

    _PRODUCTION_READ_TOOLS = frozenset({
        "yourcut.comment_list", "yourcut.marketplace_item_list",
        "yourcut.template_unified_list", "yourcut.template_apply",
        "yourcut.render_estimate_time"})

    def _call_lifecycle(self, msg_id: Any, name: str,
                        arguments: dict[str, Any]
                        ) -> dict[str, Any]:
        """Cycle de vie projet wave2 x01 : lecture directe ;
        écriture en approbation renforcée signée, validation
        complète avant dépôt, rejeu par ``idempotency_key`` —
        même patron que production/workspace. Aucun nouvel outil."""
        from yourcut.mcp.project_lifecycle import (
            LIFECYCLE_READ, LifecycleError, call_lifecycle,
            validate_lifecycle)
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_lifecycle(self.root, name, arguments)
            if name in LIFECYCLE_READ:
                payload = call_lifecycle(
                    self.root, name, params,
                    worker_running=self._autosave_worker.running)
            else:
                if not arguments.get("idempotency_key"):
                    raise _ToolRefusal(
                        "invalid_argument",
                        "idempotency_key requis pour cette "
                        "écriture.")
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_lifecycle(
                        self.root, name, params,
                        worker_running=(
                            self._autosave_worker.running)),
                    tool=name,
                    approval_level=decision.approval_level)
        except _ToolRefusal as refusal:
            return self._tool_error(msg_id, refusal)
        except LifecycleError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_production(self, msg_id: Any, name: str,
                         arguments: dict[str, Any]
                         ) -> dict[str, Any]:
        """Outils existants étendus lot 39 : lecture directe ;
        écriture en approbation renforcée signée, validation
        complète avant dépôt, rejeu par ``idempotency_key`` —
        même patron que extra/modes/médias. Aucun nouvel outil."""
        from yourcut.mcp.production_tools import (
            ProductionToolError, call_production,
            validate_production)
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_production(self.root, name, arguments)
            if name in self._PRODUCTION_READ_TOOLS:
                payload = call_production(self.root, name, params)
            else:
                if not arguments.get("idempotency_key"):
                    raise _ToolRefusal(
                        "invalid_argument",
                        "idempotency_key requis pour cette "
                        "écriture.")
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_production(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except _ToolRefusal as refusal:
            return self._tool_error(msg_id, refusal)
        except ProductionToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_read(self, msg_id: Any, name: str,
                   arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                "Argument d'exécution brute refusé."))
        try:
            if name in _JOB_READ_BY_NAME:
                _validate_args(_JOB_READ_BY_NAME[name], arguments)
                if name == "yourcut.job_status":
                    payload = self._jobs.status(arguments["job_id"])
                    # Lot36 (874 reprise) : un job render échoué/
                    # annulé dit comment reprendre (mêmes params,
                    # checkpoint réutilisé), jamais un redémarrage
                    # muet depuis zéro.
                    if payload.get("kind") == "render" and \
                            payload.get("status") in (
                                "failed", "cancelled",
                                "interrupted"):
                        payload["resume"] = {
                            "available": True,
                            "via_fr": "Relancer render_create "
                                      "avec exactement les mêmes "
                                      "paramètres (nouvelle "
                                      "idempotency_key) : les "
                                      "segments checkpointés sont "
                                      "réutilisés après vérification "
                                      "hash, seuls les segments "
                                      "manquants sont rendus.",
                            "checkpoint_segments_recommended":
                                True}
                else:
                    payload = self._jobs.list(
                        limit=arguments.get("limit", 50))
            else:
                payload = self._read_tools.call(name, arguments)
                if name == "yourcut.asset_probe":
                    # Lot36 (825 VFR) : verdict mesuré live sur les
                    # deltas PTS du fichier confiné (le probe stocké
                    # peut dater d'avant l'analyse). Hors ligne :
                    # frame_rate=null dit, jamais deviné.
                    from yourcut.mcp.asset_import import (
                        probe_asset_frame_rate)
                    live = probe_asset_frame_rate(
                        self.root, arguments.get("project_id"),
                        arguments.get("asset_id"))
                    payload["frame_rate"] = live
                    if live is None:
                        payload["frame_rate_note_fr"] = (
                            "Asset hors ligne : verdict VFR/CFR "
                            "non mesurable, probe stocké seul.")
                if name == "yourcut.effect_catalog":
                    # Vague 5 : catalogues typés EffectCraft servis
                    # par l'outil existant (CLI = même serveur, donc
                    # parité automatique). shake_gros = explicite
                    # seulement ; Lumetri/reframe autonome = gaps
                    # nommés dans color_ops, jamais promis.
                    from yourcut.mcp.effectcraft_color_ops import (
                        catalog as _color_catalog)
                    from yourcut.mcp.effectcraft_typed_ops import (
                        TYPED_OPS_CATALOG, preset as _typed_preset)
                    payload["typed_ops"] = copy.deepcopy(
                        TYPED_OPS_CATALOG)
                    payload["typed_presets"] = {
                        preset_name: {
                            "effect_kind": _typed_preset(
                                preset_name).kind,
                            "params": _typed_preset(
                                preset_name).to_params()}
                        for preset_name in _TYPED_PRESETS}
                    payload["typed_presets_explicit_only"] = {
                        "shake_gros": {
                            "effect_kind": "shake",
                            "params": _typed_preset(
                                "shake_gros").to_params(),
                            "note_fr": "Non validé par Nlox : poser "
                                       "ces paramètres explicites "
                                       "via effect_add, pas de "
                                       "typed_preset."}}
                    payload["color_ops"] = _color_catalog()
        except _ToolRefusal as refusal:
            return self._tool_error(msg_id, refusal)
        except JobError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message))
        except ReadToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- outils extra (collab/marketplace/CLI, audit 2026-12-26) -------------

    def _call_extra(self, msg_id: Any, name: str,
                    arguments: dict[str, Any]) -> dict[str, Any]:
        """Lecture directe ; écriture en approbation renforcée signée.

        Validation métier complète avant dépôt de la demande, puis
        exécution unique après approbation humaine locale
        (``approval_request_id``), rejeu par ``idempotency_key`` —
        même patron que les écritures canoniques.
        """
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_extra(self.root, name, arguments)
            spec = _EXTRA_BY_NAME[name]
            if spec["scope"] == SCOPE_READ:
                payload = call_extra(self.root, name, params)
            else:
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_extra(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except ExtraToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- outils modes unifiés 7 modes (modes_tools, 2026-12-26) -------------

    def _call_modes(self, msg_id: Any, name: str,
                    arguments: dict[str, Any]) -> dict[str, Any]:
        """Projet unifié 7 modes : lecture directe ; écriture en
        approbation renforcée signée, validation complète avant
        dépôt de la demande, rejeu par ``idempotency_key`` — même
        patron que les outils extra."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_modes(self.root, name, arguments)
            spec = _MODES_BY_NAME[name]
            if spec["scope"] == SCOPE_READ:
                payload = call_modes(self.root, name, params)
            else:
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_modes(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except ModesToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- médias/timeline (media_tools, 2026-12-27) ---------------------------

    def _call_media_org(self, msg_id: Any, name: str,
                        arguments: dict[str, Any]) -> dict[str, Any]:
        """Organisation médias + analyse timeline : lecture directe ;
        écriture en approbation renforcée signée, validation
        complète avant dépôt, rejeu par ``idempotency_key`` — même
        patron que les outils extra/modes."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_media(self.root, name, arguments)
            spec = _MEDIA_ORG_BY_NAME[name]
            if spec["scope"] == SCOPE_READ:
                payload = call_media(self.root, name, params)
            else:
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_media(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except MediaToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_workspace(self, msg_id: Any, name: str,
                        arguments: dict[str, Any]) -> dict[str, Any]:
        """Espace de travail (workspace_tools) : lecture directe ;
        écriture en approbation renforcée signée, validation
        complète avant dépôt, rejeu par ``idempotency_key`` — même
        patron que les outils extra/modes."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_workspace(self.root, name, arguments)
            spec = _WORKSPACE_BY_NAME[name]
            if spec["scope"] == SCOPE_READ:
                payload = call_workspace(self.root, name, params)
            else:
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_workspace(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except WorkspaceToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_timeline_sync(self, msg_id, name, arguments):
        """Écriture approuvée renforcée, validation complète avant
        dépôt, rejeu par idempotency_key — patron media_tools."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_timeline_sync(self.root, name, arguments)
            payload = self.agent_loop.execute_approved_action(
                name.removeprefix("yourcut."), params,
                approval_request_id=arguments.get(
                    "approval_request_id"),
                idempotency_key=arguments["idempotency_key"],
                executor=lambda: call_timeline_sync(
                    self.root, name, params),
                tool=name,
                approval_level=decision.approval_level)
        except TimelineSyncError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _call_transcript(self, msg_id: Any, name: str,
                         arguments: dict[str, Any]) -> dict[str, Any]:
        """Même patron que médias : validation complète avant dépôt,
        exécution unique après approbation renforcée signée, rejeu
        par ``idempotency_key``."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_transcript(self.root, name, arguments)
            payload = self.agent_loop.execute_approved_action(
                name.removeprefix("yourcut."), params,
                approval_request_id=arguments.get(
                    "approval_request_id"),
                idempotency_key=arguments["idempotency_key"],
                executor=lambda: call_transcript(
                    self.root, name, params),
                tool=name,
                approval_level=decision.approval_level)
        except TranscriptToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- canoniques branchés (lecture+écriture approuvée) ----------------------


    # -- scene 3D + DNx (scene3d_tools, lot 18 2026-12-27) -------------------

    def _call_scene3d(self, msg_id: Any, name: str,
                      arguments: dict[str, Any]) -> dict[str, Any]:
        """Scene 3D/DNx : lecture directe ; ecriture en approbation
        renforcee signee, validation complete avant depot, rejeu
        par ``idempotency_key`` — meme patron que extra/modes/medias."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_scene3d(self.root, name, arguments)
            spec = _SCENE3D_BY_NAME[name]
            if spec["scope"] == SCOPE_READ:
                payload = call_scene3d(self.root, name, params)
            else:
                payload = self.agent_loop.execute_approved_action(
                    name.removeprefix("yourcut."), params,
                    approval_request_id=arguments.get(
                        "approval_request_id"),
                    idempotency_key=arguments["idempotency_key"],
                    executor=lambda: call_scene3d(
                        self.root, name, params),
                    tool=name,
                    approval_level=decision.approval_level)
        except Scene3dToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- interpolation d'images 649/650 (interpolation_tools) -----------

    def _call_interpolation(self, msg_id: Any, name: str,
                            arguments: dict[str, Any]
                            ) -> dict[str, Any]:
        """649/650 : écriture en approbation renforcée signée,
        validation complète (source sondée) avant dépôt, rejeu
        par ``idempotency_key`` — même patron que scene3d."""
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        try:
            params = validate_interpolation(
                self.root, name, arguments)
            payload = self.agent_loop.execute_approved_action(
                name.removeprefix("yourcut."), params,
                approval_request_id=arguments.get(
                    "approval_request_id"),
                idempotency_key=arguments["idempotency_key"],
                executor=lambda: call_interpolation(
                    self.root, name, params),
                tool=name,
                approval_level=decision.approval_level)
        except InterpolationToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    # -- canoniques branchés (lecture+écriture approuvée) ----------------------


    def _call_canonical(self, msg_id: Any, name: str,
                        arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "raw_command_refused",
                "Argument d'exécution brute refusé."))
        try:
            if name in _CANONICAL_PLAN:
                payload = self._apply_plan_tool(
                    name, arguments, decision,
                    _CANONICAL_BY_NAME[name])
            elif name in _CANONICAL_WRITE:
                payload = self._dispatch_canonical_write(
                    name, arguments, decision)
            else:
                payload = CanonicalTools(
                    self.root, job_manager=self._jobs).call(
                    name, arguments)
        except _ToolRefusal as refusal:
            return self._tool_error(msg_id, refusal)
        except CanonicalToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except JobError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _dispatch_canonical_write(self, name: str,
                                  arguments: dict[str, Any],
                                  decision: Any) -> dict[str, Any]:
        """Écriture canonique vague 2 : approbation signée seulement.

        Validation métier complète avant de déposer la demande (jamais
        d'approbation demandée pour une action impossible), paramètres
        exacts figés dans la demande, exécution unique après
        assertion Ed25519 vérifiée par agent_loop (tâche 3), rejeu
        par idempotency_key.
        """
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            raise _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre.")
        params = validate_write_params(name, self.root, arguments)
        action = name.removeprefix("yourcut.")

        def executor() -> dict[str, Any]:
            return execute_write(
                name, self.root, params,
                render_starter=lambda clean, index:
                self._start_render_job(
                    {k: v for k, v in clean.items()
                     if k != "priority"},
                    {**arguments,
                     "priority": clean.get("priority", 0)},
                    suffix=f":{index}"),
                render_canceller=lambda job_id:
                self._jobs.cancel(job_id))

        return self.agent_loop.execute_approved_action(
            action, params,
            approval_request_id=arguments.get("approval_request_id"),
            idempotency_key=arguments["idempotency_key"],
            executor=executor, tool=name,
            approval_level=decision.approval_level)

    def _call_canonical_unavailable(
            self, msg_id: Any, name: str,
            arguments: dict[str, Any]) -> dict[str, Any]:
        """Canonique non branché (aucun à ce jour) : refus typé.

        Scope du registre contrôlé d'abord (un client lecture seule
        ne sonde pas les écritures) ; ensuite le dispatch canonique
        rend ``tool_not_available`` + raison exacte, sans exécuter
        ni déposer de demande d'approbation.
        """
        required = _UNAVAILABLE_SCOPES[name]
        if not has_scope(self.granted_scopes, required):
            exc = InsufficientScope(required, name)
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        try:
            CanonicalTools(self.root).call(name, arguments)
        except CanonicalToolError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message_fr))
        except Exception as exc:  # garde brute du dispatch canonique
            code = getattr(exc, "code", "internal_error")
            message = getattr(exc, "message", None) \
                or "Erreur interne du serveur local."
            if code == "internal_error":
                print(f"yourcut-mcp: erreur interne "
                      f"{type(exc).__name__}", file=sys.stderr)
            return self._tool_error(
                msg_id, _ToolRefusal(code, message))
        return self._tool_error(msg_id, _ToolRefusal(  # pragma: no cover
            "tool_not_available",
            f"{name} non branché dans ce serveur local."))

    def _call_media_refused(self, msg_id: Any,
                            name: str) -> dict[str, Any]:
        """Outil média candidat refusé par la porte du registre.

        Scope déclaré de la spec contrôlé d'abord (un client lecture
        seule ne sonde pas les écritures), puis refus typé
        ``tool_not_in_registry`` avec la raison exacte du gel.
        L'adaptateur n'est jamais appelé.
        """
        required = _MEDIA_REFUSED_BY_NAME[name]["scope"]
        if not has_scope(self.granted_scopes, required):
            exc = InsufficientScope(required, name)
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        return self._tool_error(msg_id, _ToolRefusal(
            "tool_not_in_registry",
            f"{name} refusé : "
            f"{MEDIA_REFUSED_BY_REGISTRY[name]}. L'adaptateur média "
            "existe mais l'outil n'est pas accueilli au registre "
            "gelé ni à la table des scopes ; rien n'a été exécuté, "
            "aucune approbation n'est demandée."))

    # -- écriture ---------------------------------------------------------------

    def _call_write(self, msg_id: Any, name: str,
                    arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            decision = authorize_tool(name, self.granted_scopes)
        except InsufficientScope as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, str(exc), missing_scope=exc.missing_scope))
        forbidden = sorted(set(arguments) & _FORBIDDEN_ARG_KEYS)
        if forbidden:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) interdit(s) : {', '.join(forbidden)}. "
                "L'approbation ne se déclare pas en paramètre."))
        spec = _WRITE_BY_NAME[name]
        allowed = set(spec["inputSchema"]["properties"])
        unknown = sorted(set(arguments) - allowed)
        if unknown:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                f"Argument(s) non autorisé(s) pour {name} : "
                f"{', '.join(unknown)}."))
        if raw_argument_key(arguments) is not None:
            return self._tool_error(msg_id, _ToolRefusal(
                "invalid_argument",
                "Argument d'exécution brute refusé, y compris imbriqué."))
        try:
            payload = self._dispatch_write(name, arguments, decision)
        except _ToolRefusal as refusal:
            return self._tool_error(msg_id, refusal)
        except AgentLoopError as exc:
            return self._tool_error(msg_id, _ToolRefusal(
                exc.code, exc.message, **exc.extra))
        except JobError as exc:
            return self._tool_error(
                msg_id, _ToolRefusal(exc.code, exc.message))
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            return self._tool_error(msg_id, _ToolRefusal(
                "internal_error", "Erreur interne du serveur local."))
        return self._tool_result(msg_id, payload, is_error=False)

    def _media_adapters_or_none(self) -> Optional[Any]:
        """Adaptateurs médias provisionnés par l'hôte, sinon ``None``.

        Injection constructeur (hôte embarqué/tests) ou environnement
        du lancement : ``YOURCUT_KOKORO_MODEL_DIR`` (poids Kokoro de
        l'utilisateur, jamais bundlés) et ``YOURCUT_KOKORO_PYTHON``
        optionnel. Aucun paramètre MCP ne provisionne quoi que ce
        soit. Construction paresseuse, une seule fois.
        """
        if self._media_adapters_built:
            return self._media_adapters
        self._media_adapters_built = True
        model_dir = os.environ.get("YOURCUT_KOKORO_MODEL_DIR")
        if not model_dir or not Path(model_dir).is_dir():
            return None
        from yourcut.mcp.adapters_media import build_media_adapters
        base = self.root / ".yourcut-mcp"
        try:
            self._media_adapters = build_media_adapters(
                assets_root=base / "media-assets",
                jobs_root=base / "media-jobs",
                registry={},
                kokoro_python=os.environ.get("YOURCUT_KOKORO_PYTHON"),
                kokoro_model_dir=model_dir)
        except Exception as exc:
            # Provisionnement invalide : refus typé en amont
            # (write_not_available), jamais un internal_error opaque.
            print(f"yourcut-mcp: provisionnement média refusé "
                  f"({type(exc).__name__})", file=sys.stderr)
            return None
        return self._media_adapters

    def _dispatch_voice_generate(self, arguments: dict[str, Any],
                                 decision: Any) -> dict[str, Any]:
        """Voix Kokoro via l'adaptateur média, approbation renforcée.

        Validation complète avant toute demande (schéma publié,
        catalogue de voix fermé, langue de la voix) : jamais
        d'approbation demandée pour une action impossible. Sans
        provisionnement hôte, refus ``write_not_available``. Avec
        provisionnement, l'exécution passe par l'action approuvée
        signée (``approval_request_id``, paramètres exacts figés,
        rejeu par idempotency_key) ; le canal hors-ligne reste
        fermé à la voix (P0-3) tant qu'``agent_loop`` ne distingue
        pas Kokoro du clonage, ce qui rend alors
        ``approval_scope_closed`` sans rien exécuter ni déposer.
        Le résultat ne contient jamais de chemin local.
        """
        spec = _WRITE_BY_NAME["yourcut.voice_generate"]
        _validate_args(spec, arguments)
        from yourcut.engines.voice.catalog import get_kokoro_voice
        try:
            voice = get_kokoro_voice(arguments["voice_id"])
        except ValueError:
            raise _ToolRefusal(
                "invalid_argument",
                "voice_generate : voice_id hors catalogue Kokoro "
                "fermé.") from None
        if voice.language != arguments["language"].split("-")[0]:
            raise _ToolRefusal(
                "invalid_argument",
                "voice_generate : la langue ne correspond pas à la "
                "voix Kokoro choisie.")
        adapters = self._media_adapters_or_none()
        if adapters is None:
            raise _ToolRefusal(
                "write_not_available",
                "yourcut.voice_generate : runner voix Kokoro non "
                "provisionné par l'hôte. Provisionnement : définir "
                "YOURCUT_KOKORO_MODEL_DIR (dossier contenant "
                "kokoro-v1.0.onnx + voices-v1.0.bin, poids de "
                "l'utilisateur) et YOURCUT_KOKORO_PYTHON (python "
                "avec kokoro-onnx) au lancement du serveur, ou "
                "injecter l'adaptateur média. Rien n'est téléchargé, "
                "rien n'a été généré, aucune approbation n'est "
                "demandée pour une action impossible. Alternative "
                "branchée : voice_synthesize (même provisionnement, "
                "artefact bundle).",
                approval_level=decision.approval_level)
        business = {key: arguments[key] for key in _VOICE_PROPS
                    if key in arguments}
        params = {"project_id": arguments["project_id"],
                  "expected_revision": arguments["expected_revision"],
                  **business}

        def executor() -> dict[str, Any]:
            try:
                payload = adapters.handle(
                    "yourcut.voice_generate", dict(business))
            except _AdapterRefusal as exc:
                raise _ToolRefusal(
                    exc.payload.get("code", "engine_refusal"),
                    exc.payload.get("message", "Refus du moteur "
                                               "voix.")) from None
            payload = dict(payload)
            output_path = payload.pop("output_path", None)
            if output_path:
                # Jamais de chemin local dans un résultat MCP :
                # nom de fichier seul, hash déjà fourni.
                payload["output_file"] = Path(str(output_path)).name
            payload.setdefault(
                "output_name", business.get("output_name", "voix"))
            return payload

        return self.agent_loop.execute_approved_action(
            "voice_generate", params,
            approval_request_id=arguments.get("approval_request_id"),
            idempotency_key=arguments["idempotency_key"],
            executor=executor, tool="yourcut.voice_generate",
            approval_level=decision.approval_level)

    def _dispatch_write(self, name: str, arguments: dict[str, Any],
                        decision: Any) -> dict[str, Any]:
        spec = _WRITE_BY_NAME[name]
        if name == "yourcut.plan_preview":
            _validate_args(spec, arguments)
            return self.agent_loop.plan_preview(
                arguments["project_id"], arguments["expected_revision"],
                arguments["operations"],
                summary=arguments.get("summary_fr"),
                approval_level="plan")
        if name in ("yourcut.job_start", "yourcut.job_cancel"):
            _validate_args(spec, arguments)
            if name == "yourcut.job_start":
                return self._jobs.start(
                    arguments["kind"], arguments.get("params") or {},
                    idempotency_key=arguments["idempotency_key"],
                    priority=arguments.get("priority", 0))
            return self._jobs.cancel(arguments["job_id"])
        if name == "yourcut.voice_generate":
            return self._dispatch_voice_generate(arguments, decision)
        if name in _NOT_WIRED:
            _validate_args(spec, arguments, skip_required=_PLAN_REQUIRED)
            raise _ToolRefusal(
                "write_not_available",
                f"{name} : {_NOT_WIRED[name]} n'est pas branché dans "
                "ce serveur local. Rien n'a été modifié, aucune "
                "approbation n'est demandée pour une action impossible.",
                approval_level=decision.approval_level)
        if name in _ACTION_TOOLS:
            _validate_args(spec, arguments)
            return self._dispatch_action(name, arguments, decision)
        # Outils liés à un plan approuvé.
        return self._apply_plan_tool(name, arguments, decision, spec)

    def _apply_plan_tool(self, name: str, arguments: dict[str, Any],
                         decision: Any,
                         spec: Mapping[str, Any]) -> dict[str, Any]:
        """Écriture de plan approuvé (base ou canoniques de plan)."""
        allowed = set(spec["inputSchema"]["properties"])
        unknown = sorted(set(arguments) - allowed)
        if unknown:
            raise _ToolRefusal(
                "invalid_argument",
                f"Argument(s) non autorisé(s) pour {name} : "
                f"{', '.join(unknown)}.")
        _validate_args(spec, arguments, skip_required=_PLAN_REQUIRED)
        self._check_plan_fields(arguments, decision)
        operations = self._operations_for(name, arguments)
        if name == "yourcut.timeline_apply_operations":
            # Lot illisible + plan inconnu : plan_not_approved (pas
            # d'oracle sur le catalogue pour un plan forgé). Lot
            # lisible : WritePath tranche (rejeu idempotent après
            # redémarrage, ou plan_not_approved).
            try:
                parse_operations(operations)
            except WritePathError as exc:
                if not self.agent_loop.is_pending_or_consumed(
                        arguments["project_id"], arguments["plan_id"]):
                    raise _ToolRefusal(
                        "plan_not_approved",
                        "Écriture refusée : aucun plan approuvé connu "
                        "de ce serveur local pour cet identifiant. "
                        "Présenter un plan (plan_preview) et obtenir "
                        "l'approbation explicite de l'utilisateur. "
                        "Rien n'a été modifié.",
                        approval_level=decision.approval_level) from exc
                raise _ToolRefusal(exc.code, exc.message) from exc
        return self.agent_loop.apply_plan(
            arguments["project_id"], arguments["plan_id"],
            arguments["plan_hash"], arguments["expected_revision"],
            operations, idempotency_key=arguments["idempotency_key"],
            label=f"Montage MCP ({name})", tool=name,
            approval_level=decision.approval_level)

    def _check_plan_fields(self, arguments: Mapping[str, Any],
                           decision: Any) -> None:
        missing = [key for key in _PLAN_REQUIRED
                   if arguments.get(key) in (None, "")]
        malformed = []
        plan_hash = arguments.get("plan_hash")
        if "plan_hash" not in missing and not (
                isinstance(plan_hash, str)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", plan_hash)):
            malformed.append("plan_hash")
        revision = arguments.get("expected_revision")
        if "expected_revision" not in missing and (
                isinstance(revision, bool)
                or not isinstance(revision, int) or revision < 0):
            malformed.append("expected_revision")
        for key in ("plan_id", "idempotency_key"):
            if key not in missing and not isinstance(
                    arguments.get(key), str):
                malformed.append(key)
        if missing or malformed:
            raise _ToolRefusal(
                "plan_approval_required",
                "Écriture refusée sans plan approuvé : présenter un "
                "plan (plan_preview), obtenir l'approbation explicite "
                "de l'utilisateur hors MCP, puis appeler avec "
                "plan_id, plan_hash, expected_revision et "
                "idempotency_key.",
                missing=missing, malformed=malformed,
                approval_level=decision.approval_level)

    def _typed_preset_params(self, arguments: Mapping[str, Any],
                             kind: str) -> dict[str, Any] | None:
        """Expansion typed_preset (vague 5) ou None si absent.

        Refus typés : kind incompatible, ou preset/paramètres fins
        fournis en plus (ambigu : l'expansion doit être l'opération
        exacte du plan approuvé, rien d'autre).
        """
        name = arguments.get("typed_preset")
        if name is None:
            return None
        from yourcut.mcp.effectcraft_typed_ops import (
            EffectTypedError, preset as _typed_preset)
        conflicts = [k for k in _EFFECT_FINE_PROPS
                     if arguments.get(k) is not None]
        if conflicts:
            raise _ToolRefusal(
                "invalid_argument",
                "typed_preset incompatible avec preset/paramètres "
                "fins fournis en plus : " + ", ".join(conflicts)
                + " (expansion exacte seule, voir "
                "effect_catalog.typed_presets).")
        try:
            typed = _typed_preset(name)
        except EffectTypedError as exc:
            raise _ToolRefusal("invalid_argument", str(exc)) from exc
        if typed.kind != kind:
            raise _ToolRefusal(
                "invalid_argument",
                f"typed_preset {name} est pour {typed.kind}, "
                f"pas {kind}.")
        return typed.to_params()

    def _operations_for(self, name: str,
                        arguments: Mapping[str, Any]) -> list[dict]:
        """Opérations typées reconstruites depuis les paramètres métier.

        Le hash du plan approuvé porte sur ces opérations exactes :
        tout écart avec le plan_preview est refusé par WritePath.
        """
        a = arguments
        if name == "yourcut.timeline_apply_operations":
            return a["operations"]
        if name == "yourcut.clip_split":
            return [{"op": "clip.split", "params": {
                "clip_id": a["clip_id"], "new_clip_id": a["new_clip_id"],
                "at_ms": a["at_ms"]}}]
        if name == "yourcut.clip_speed_set":
            return [{"op": "clip.set_speed", "params": {
                "clip_id": a["clip_id"], "speed_num": a["speed_num"],
                "speed_den": a["speed_den"]}}]
        if name == "yourcut.clip_trim":
            params = {"clip_id": a["clip_id"]}
            for key in ("start_ms", "duration_ms", "source_in_ms",
                        "source_duration_ms"):
                if a.get(key) is not None:
                    params[key] = a[key]
            if len(params) == 1:
                raise _ToolRefusal(
                    "invalid_argument",
                    "clip_trim : start_ms, duration_ms, "
                    "source_in_ms et/ou source_duration_ms requis.")
            return [{"op": "clip.trim", "params": params}]
        if name == "yourcut.clip_move":
            return [{"op": "clip.move", "params": {
                "clip_id": a["clip_id"], "track_id": a["track_id"],
                "start_ms": a["start_ms"]}}]
        if name == "yourcut.effect_add":
            params = {
                "effect_id": a["effect_id"], "clip_id": a["clip_id"],
                "effect_kind": a["effect_kind"],
                "intensity": a["intensity"]}
            typed = self._typed_preset_params(a, a["effect_kind"])
            if typed is not None:
                params.update(typed)
            else:
                for key in _EFFECT_FINE_PROPS:
                    if a.get(key) is not None:
                        params[key] = a[key]
            for key in ("effect_order", "effect_enabled"):
                if a.get(key) is not None:
                    params[key] = a[key]
            return [{"op": "effect.add", "params": params}]
        if name in ("yourcut.effect_update", "yourcut.color_update"):
            kind = a["effect_kind"] if name == "yourcut.effect_update" \
                else "color"
            state = self.agent_loop.current_state(
                a["project_id"])["state"]
            exists = a["effect_id"] in state["effects"]
            if name == "yourcut.effect_update" and not exists:
                raise _ToolRefusal(
                    "invalid_argument",
                    f"effet inconnu : {a['effect_id']} "
                    "(utiliser effect_add pour le créer).")
            add_params = {
                "effect_id": a["effect_id"], "clip_id": a["clip_id"],
                "effect_kind": kind, "intensity": a["intensity"]}
            fine_keys = _EFFECT_FINE_PROPS \
                if name == "yourcut.effect_update" \
                else _COLOR_FINE_KEYS
            typed = (self._typed_preset_params(a, kind)
                     if name == "yourcut.effect_update" else None)
            if typed is not None:
                add_params.update(typed)
            else:
                for key in fine_keys:
                    if a.get(key) is not None:
                        add_params[key] = a[key]
            if typed is None and not any(k in add_params
                       for k in fine_keys) and exists \
                    and state["effects"][a["effect_id"]].get(
                        "effect_kind") == kind:
                # Aucun paramètre fin fourni : conserver ceux de
                # l'effet existant, jamais les perdre en silence
                # lors d'un simple changement d'intensité.
                for key, value in (state["effects"][
                        a["effect_id"]].get("params")
                        or {}).items():
                    if key in fine_keys:
                        add_params[key] = value
            if name == "yourcut.effect_update":
                for key, state_key in (
                        ("effect_order", "order"),
                        ("effect_enabled", "enabled")):
                    if a.get(key) is not None:
                        add_params[key] = a[key]
                    elif exists and state_key in state[
                            "effects"][a["effect_id"]]:
                        add_params[key] = state["effects"][
                            a["effect_id"]][state_key]
            add = {"op": "effect.add", "params": add_params}
            if exists:
                ops = [{"op": "effect.remove",
                        "params": {"effect_id": a["effect_id"]}}, add]
                # effect.remove cascade les keyframes : les reposer
                # dans le même lot, jamais les perdre en silence
                # lors d'un simple changement d'intensité/kind.
                frames = state["effects"][a["effect_id"]].get(
                    "keyframes") or {}
                for frame in sorted(
                        frames.values(),
                        key=lambda f: (f["property"], f["at_ms"])):
                    ops.append({"op": "keyframe.set", "params": {
                        "effect_id": a["effect_id"],
                        "clip_id": a["clip_id"],
                        "property": frame["property"],
                        "at_ms": frame["at_ms"],
                        "value": frame["value"],
                        "interpolation": frame.get(
                            "interpolation", "linear")}})
                return ops
            return [add]
        if name == "yourcut.audio_mix_update":
            params = {"clip_id": a["clip_id"],
                      "gain_db": a["gain_db"]}
            for key in ("pitch_cents", "pitch_detected_hz",
                        "pitch_target_hz", "pitch_strength",
                        "music_bpm", "music_target_bpm",
                        "music_offset_ms"):
                if a.get(key) is not None:
                    params[key] = a[key]
            return [{"op": "audio.set_gain", "params": params}]
        if name == "yourcut.transition_set":
            params = {"transition_id": a["transition_id"],
                      "from_clip_id": a["clip_id"],
                      "to_clip_id": a["next_clip_id"],
                      "transition_kind": a["transition_kind"],
                      "duration_ms": a["duration_ms"]}
            if a.get("direction") is not None:
                params["direction"] = a["direction"]
            if a.get("color") is not None:
                params["color"] = a["color"]
            return [{"op": "transition.set", "params": params}]
        if name == "yourcut.keyframe_set":
            params = {"effect_id": a["effect_id"],
                      "clip_id": a["clip_id"],
                      "property": a["property"], "at_ms": a["at_ms"],
                      "value": a["value"]}
            if a.get("interpolation") is not None:
                params["interpolation"] = a["interpolation"]
            return [{"op": "keyframe.set", "params": params}]
        if name == "yourcut.text_update":
            if a["action"] == "remove":
                return [{"op": "text.remove",
                         "params": {"text_id": a["text_id"]}}]
            missing = [key for key in ("track_id", "start_ms",
                                       "end_ms", "text")
                       if a.get(key) is None]
            if missing:
                raise _ToolRefusal(
                    "invalid_argument",
                    "text_update action=set : "
                    + ", ".join(missing) + " requis.")
            if a["end_ms"] <= a["start_ms"]:
                raise _ToolRefusal(
                    "invalid_argument",
                    "text_update : end_ms doit dépasser start_ms.")
            params = {"text_id": a["text_id"],
                      "track_id": a["track_id"],
                      "start_ms": a["start_ms"],
                      "end_ms": a["end_ms"], "text": a["text"]}
            # Vague 9 : reveal/pop branchés (schéma + mapping plan,
            # sinon plan_hash_mismatch sur text.set avec reveal).
            for key in ("template_id", "position", "reveal",
                        "reveal_frames", "opacity", "pop_frames",
                        "pop_scale", "pop_overshoot", "pop_easing",
                        "letter_spacing_px", "text_align",
                        "text_color", "stroke_width_px",
                        "shadow_depth_px", "glow_strength",
                        "font_family", "font_size_px",
                        "font_weight", "line_spacing_px",
                        "text_gradient", "reflection_strength",
                        "language", "translate_from",
                        "translate_to", "spellcheck_mode"):
                if a.get(key) is not None:
                    params[key] = a[key]
            return [{"op": "text.set", "params": params}]
        if name == "yourcut.captions_update":
            if a["action"] == "remove":
                return [{"op": "caption.remove",
                         "params": {"caption_id": a["caption_id"]}}]
            missing = [key for key in ("start_ms", "end_ms", "text")
                       if a.get(key) is None]
            if missing:
                raise _ToolRefusal(
                    "invalid_argument",
                    "captions_update action=set : "
                    + ", ".join(missing) + " requis.")
            if a["end_ms"] <= a["start_ms"]:
                raise _ToolRefusal(
                    "invalid_argument",
                    "captions_update : end_ms doit dépasser start_ms.")
            params = {"caption_id": a["caption_id"],
                      "start_ms": a["start_ms"],
                      "end_ms": a["end_ms"], "text": a["text"]}
            for key in ("font_family", "font_size_px", "text_color",
                        "background_color", "position", "max_lines",
                        "rewrap", "style_preset", "language",
                        "translate_from", "translate_to",
                        "spellcheck_mode", "linguistic_mode",
                        "caption_animation", "caption_dynamic",
                        "caption_karaoke"):
                if a.get(key) is not None:
                    params[key] = a[key]
            return [{"op": "caption.set", "params": params}]
        raise _ToolRefusal(  # pragma: no cover - dispatch fermé
            "write_not_available", f"{name} non branché.")

    def _start_render_job(self, clean: dict[str, Any],
                          arguments: Mapping[str, Any],
                          suffix: str = "") -> dict[str, Any]:
        """Après approbation renforcée vérifiée : job render persistant.

        La clé d'idempotence du job dérive de celle de l'action (et
        de l'index dans un lot render_batch_create) : un rejeu de
        l'action renvoie le résultat stocké sans relancer, et même
        sans ce rejeu le job serait le même.
        """
        job = self._jobs.start_approved(
            "render", clean,
            idempotency_key="render:" + arguments["idempotency_key"]
            + suffix,
            approval_ref=arguments.get("approval_request_id")
            or "approved-action",
            priority=arguments.get("priority", 0))
        return {
            "project_id": clean["project_id"],
            "preset_id": clean["preset_id"],
            "job_id": job["job_id"],
            "render_id": "render_" + job["job_id"].removeprefix("job_"),
            "status": job["status"],
            "progress": job["progress"],
            "priority": job.get("priority", 0),
            "queue_position": job.get("queue_position"),
            "queued_total": job.get("queued_total"),
            "message_fr": "Rendu démarré en job persistant : suivre "
                          "avec yourcut.job_status, annuler avec "
                          "yourcut.job_cancel.",
            "replayed": job.get("replayed", False),
        }

    def _dispatch_action(self, name: str,
                         arguments: dict[str, Any],
                         decision: Any) -> dict[str, Any]:
        loop = self.agent_loop
        action = name.removeprefix("yourcut.")
        params = {key: value for key, value in arguments.items()
                  if key not in ("idempotency_key",
                                 "approval_request_id")}
        if name == "yourcut.project_create":
            # Pas de projet existant : expected_revision doit valoir 0.
            if arguments["expected_revision"] != 0:
                raise _ToolRefusal(
                    "invalid_argument",
                    "project_create : expected_revision doit valoir 0.")
            executor = lambda: loop.create_project(  # noqa: E731
                params, idempotency_key=arguments["idempotency_key"])
        elif name in ("yourcut.history_undo", "yourcut.history_redo"):
            move = loop.undo if name.endswith("undo") else loop.redo
            executor = lambda: move(  # noqa: E731
                arguments["project_id"], arguments["expected_revision"],
                idempotency_key=arguments["idempotency_key"])
        elif name == "yourcut.render_create":
            # Validation statique avant de déposer la demande : ne
            # jamais demander une approbation pour des paramètres
            # invalides. L'exécuteur (après approbation) démarre le
            # job persistant ; la validation bundle/révision se fait
            # dans le job, état du moment.
            # priority = file de jobs, pas contenu approuvé du rendu
            # (comme job_start) : hors params validés/hashés.
            params.pop("priority", None)
            clean = validate_render_params(params)
            # Preset user-* inconnu : refus avant de déposer une
            # demande d'approbation pour un rendu impossible.
            from yourcut.mcp.jobs_render import user_preset_sha256
            # Empreinte figée dans les params approuvés : un store
            # modifié après approbation fait refuser le job
            # (preset_changed_since_approval, agent 14 P1-1).
            if clean.get("color_depth") is not None:
                from yourcut.mcp.jobs_render import (
                    color_depth_error, resolve_render_preset)
                _preset = resolve_render_preset(
                    self.root, clean["preset_id"])
                _depth_error = color_depth_error(
                    _preset.video_codec, clean["color_depth"])
                if _depth_error:
                    raise _ToolRefusal(
                        "color_depth_unsupported", _depth_error)
            fingerprint = user_preset_sha256(
                self.root, clean["preset_id"])
            if fingerprint is not None:
                clean["preset_sha256"] = fingerprint
            params = clean
            executor = lambda: self._start_render_job(  # noqa: E731
                clean, arguments)
        elif name == "yourcut.export_interchange":
            clean = validate_export_params(params)
            params = clean
            executor = lambda: self._render_engine.export(clean)  # noqa: E731
        elif name == "yourcut.asset_import":
            # Validation complète avant de déposer la demande :
            # jamais d'approbation demandée pour un asset non
            # déposé, un kind/hash divergent ou kind=police.
            from yourcut.mcp.asset_import import (
                AssetImportError, execute_import, validate_import)
            try:
                clean = validate_import(self.root, params)
            except AssetImportError as exc:
                raise _ToolRefusal(
                    exc.code, exc.message_fr,
                    approval_level=decision.approval_level) from None
            params = clean

            def executor() -> dict[str, Any]:
                try:
                    return execute_import(self.root, clean)
                except AssetImportError as exc:
                    raise _ToolRefusal(
                        exc.code, exc.message_fr,
                        approval_level=decision.approval_level) from None
        elif name in ("yourcut.lottie_import",
                      "yourcut.lottie_export"):
            # Validation complete avant demande (depot/kind/hash ou
            # projet EffectCraft present, moteur present) : jamais
            # d'approbation pour une action impossible.
            from yourcut.mcp.lottie_tools import (
                LottieToolError, execute_lottie_export,
                execute_lottie_import, validate_lottie_export,
                validate_lottie_import)
            validate = (validate_lottie_import
                        if name.endswith("import")
                        else validate_lottie_export)
            execute = (execute_lottie_import
                       if name.endswith("import")
                       else execute_lottie_export)
            try:
                clean = validate(self.root, params)
            except LottieToolError as exc:
                raise _ToolRefusal(
                    exc.code, exc.message_fr,
                    approval_level=decision.approval_level) from None
            params = clean

            def executor() -> dict[str, Any]:
                try:
                    return execute(self.root, clean)
                except LottieToolError as exc:
                    raise _ToolRefusal(
                        exc.code, exc.message_fr,
                        approval_level=decision.approval_level) from None
        else:  # project_snapshot (+ sauvegarde externe lot 29)
            if arguments.get("destination") == "external":
                from yourcut.mcp.project_backup import (
                    BackupError, execute_external_backup,
                    validate_external_backup)
                try:
                    clean = validate_external_backup(
                        self.root, params)
                except BackupError as exc:
                    raise _ToolRefusal(
                        exc.code, exc.message_fr,
                        approval_level=decision.approval_level) from None
                params = clean

                def executor() -> dict[str, Any]:
                    try:
                        return execute_external_backup(
                            self.root, clean)
                    except BackupError as exc:
                        raise _ToolRefusal(
                            exc.code, exc.message_fr,
                            approval_level=decision.approval_level
                        ) from None
            elif arguments.get("destination_id") is not None:
                raise _ToolRefusal(
                    "invalid_argument",
                    "destination_id exige destination=external.")
            else:
                params.pop("destination", None)
                params.pop("lock_holder_id", None)
                executor = lambda: loop.snapshot(  # noqa: E731
                    arguments["project_id"], arguments["label"],
                    arguments["expected_revision"])
        return loop.execute_approved_action(
            action, params,
            approval_request_id=arguments.get("approval_request_id"),
            idempotency_key=arguments["idempotency_key"],
            executor=executor, tool=name,
            approval_level=decision.approval_level)

    # -- boucle stdio -----------------------------------------------------------

    def serve(self, stdin: BinaryIO, stdout: BinaryIO) -> int:
        while True:
            line = _read_bounded_line(stdin)
            if line is None:
                return 0
            if not line.strip():
                continue
            response = self._handle_line(line)
            if response is None:
                continue
            try:
                data = json.dumps(response, ensure_ascii=False,
                                  separators=(",", ":"),
                                  allow_nan=False).encode("utf-8") + b"\n"
            except (TypeError, ValueError):
                data = json.dumps(
                    self._error(response.get("id"), _ERR_INTERNAL,
                                "Réponse non sérialisable."),
                    separators=(",", ":")).encode("utf-8") + b"\n"
            try:
                stdout.write(data)
                stdout.flush()
            except BrokenPipeError:
                return 0

    def _handle_line(self, line: bytes) -> Optional[dict[str, Any]]:
        if len(line) > _MAX_LINE_BYTES:
            return self._error(None, _ERR_INVALID_REQUEST,
                               "Message trop volumineux (1 Mio max).")
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return self._error(None, _ERR_PARSE, "JSON invalide.")
        try:
            return self.handle(message)
        except Exception as exc:
            print(f"yourcut-mcp: erreur interne {type(exc).__name__}",
                  file=sys.stderr)
            msg_id = message.get("id") if isinstance(message, dict) else None
            if isinstance(msg_id, bool) or not isinstance(
                    msg_id, (str, int, type(None))):
                msg_id = None
            return self._error(msg_id, _ERR_INTERNAL,
                               "Erreur interne du serveur local.")


def _read_bounded_line(stdin: BinaryIO) -> Optional[bytes]:
    chunk = stdin.readline(_MAX_LINE_BYTES + 2)
    if not chunk:
        return None
    if len(chunk) > _MAX_LINE_BYTES + 1 and not chunk.endswith(b"\n"):
        while True:
            rest = stdin.readline(65536)
            if not rest or rest.endswith(b"\n"):
                break
    return chunk


def _parse_scopes(values: Optional[list[str]]) -> list[str]:
    scopes: list[str] = []
    for value in values or []:
        scopes.extend(part for part in value.split(","))
    return scopes


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="yourcut-mcp-local",
        description="Serveur MCP local YourCut (stdio uniquement, "
                    "aucune exposition réseau).")
    parser.add_argument(
        "--root", default=os.environ.get("YOURCUT_ROOT", "."),
        help="Dossier des bundles *.yourcut (défaut : $YOURCUT_ROOT ou .)")
    parser.add_argument(
        "--scope", action="append", default=None, metavar="SCOPE",
        help="Scope accordé au lancement (répétable, virgules acceptées) : "
             "quantum:yourcut:read, quantum:yourcut:write ou quantum:full. "
             "Défaut : $YOURCUT_MCP_SCOPES, sinon lecture seule. "
             "--scope \"\" : aucun scope.")
    args = parser.parse_args(argv)

    if args.scope is not None:
        raw_scopes = _parse_scopes(args.scope)
    elif os.environ.get("YOURCUT_MCP_SCOPES") is not None:
        raw_scopes = _parse_scopes([os.environ["YOURCUT_MCP_SCOPES"]])
    else:
        raw_scopes = [SCOPE_READ]
    try:
        server = McpServer(args.root, raw_scopes)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        return server.serve(sys.stdin.buffer, sys.stdout.buffer)
    finally:
        server.close()


if __name__ == "__main__":
    raise SystemExit(main())
