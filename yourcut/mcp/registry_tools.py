"""Adaptateurs des outils canoniques ``yourcut.*`` — vagues 1+2+3 + vitesse + vague 4 + publish_*.

Branche **34 des 34 canoniques** du registre gelé
(:mod:`yourcut.mcp.registry`, cœur 72 = 38 + 12 + 19 + 1 + 2) :

- vague 1 (8 lecture) : catalogue templates, presets de livraison,
  QA bundle/fichier, estimations de rendu, aperçu d'export ;
- vague 2 (tâche 6c, +7) : ``lut_list``/``lut_diff_get`` (lecture,
  assets LUT du bundle, parseur .cube borné) et 5 écritures adossées
  à des moteurs réels — ducking sidechain, restauration dialogue,
  normalisation loudnorm, miniature (extraction d'image), lot de
  rendus. **Aucune écriture ne s'exécute ici en direct** :
  :meth:`CanonicalTools.call` la refuse ``approval_required`` ; seul
  le serveur local l'exécute, via
  :func:`validate_write_params` (avant demande, paramètres exacts
  figés) puis :func:`execute_write` appelé comme exécuteur de
  l'action approuvée signée Ed25519 (tâche 3,
  ``agent_loop.execute_approved_action``, niveau renforcé). Assets
  résolus par ``asset_id`` dans le bundle, confinés, hash vérifié
  quand déclaré ; artefacts publiés dans ``<bundle>/exports/`` avec
  id + sha256, jamais de chemin renvoyé.

Vague 3 (lecture seule, mesures réelles, aucune mutation) :
``color_scope_list`` (scopes numériques mesurés sur une image
extraite en mémoire, jamais de fichier produit), ``audio_meter_list``
(mètres astats + loudness mesurés sur l'asset) et ``publish_list``
(état des publications lu au journal chaîné du bundle, événements
``publish.*`` de ``yourcut.export.publish`` ; publier reste refusé
sans connecteur plateforme).

``clip_speed_set`` (2026-12-22) est la première écriture canonique
de **plan** : opération core ``clip.set_speed`` (vitesse rationnelle
exacte, durée timeline inchangée, span source = durée × vitesse,
rendue par le moteur local) appliquée par le serveur local via
``plan_preview`` + approbation du plan exact, comme ``clip_split`` —
jamais en direct ici, jamais en approbation renforcée d'artefact.

Vague 4 (2026-12-22, +9 écritures approuvées signées) :
``lut_apply`` (ffmpeg lut3d, intensité mélangée), ``color_match_apply``
(correspondance moyenne/écart-type par canal mesurée, LUT .cube
générée puis appliquée), ``template_render_create`` (rendu PNG
statique état final du template validé, animation non rendue,
déclaré), ``interchange_import`` (parseurs bornés OTIO/EDL/FCPXML
vers timeline JSON normalisée en artefact, **non appliquée** à la
timeline du projet), ``preset_create``/``preset_delete`` (store de
presets utilisateur sous ``<root>/.yourcut-mcp/``, listés par
``preset_list`` et utilisables par ``render_estimate_*`` et le rendu
réel render_create/render_batch_create, empreinte figée à l'approbation), ``publish_metadata_generate``
(métadonnées déterministes par gabarit, aucune plateforme contactée,
aucune IA revendiquée), ``captions_generate`` (faster-whisper via
venv/poids provisionnés par l'hôte : ``YOURCUT_CAPTIONS_PYTHON`` /
``YOURCUT_CAPTIONS_MODEL_DIR``) et ``voice_synthesize`` (Kokoro voix
prédéfinies, provisionnement ``YOURCUT_KOKORO_PYTHON`` /
``YOURCUT_KOKORO_MODEL_DIR``, aucun clonage). Sans provisionnement,
captions/voix refusent ``engine_unavailable`` **avant** toute demande
d'approbation.

``text_update`` (2026-12-22) est la deuxième écriture canonique de
**plan** : opérations core ``text.set``/``text.remove`` (titre à
l'écran, template/position en enums fermés, section ``texts`` du
bundle portée par le pont agent_loop), appliquées via plan approuvé
comme ``clip_speed_set``. Rendu local : titres incrustés en
ASS/libass (``title_render``, style fermé, reveal pop/mot-par-mot
opt-in), relisibles via ``text_list``/``text_get`` (hors cœur texte,
vague 2) et ``timeline_get`` (section texts).

``job_priority_set`` (2026-12-22) est l'écriture canonique de
**file de jobs** : priorité entière -10..10 d'un job ``queued``
du store local (``yourcut.mcp.jobs``), ordre d'exécution réel
(priorité décroissante, FIFO à égalité), persistée avant retour.
Comme ``job_cancel``/``job_start`` : scope write, pas d'approbation
d'artefact/plan (aucun projet muté, réversible tant que le job est
en file ; le store local est mono-utilisateur, sans identité ni
projet par job). Le dispatch exige le ``JobManager`` vivant du
serveur local injecté ; sans lui, refus typé
``engine_unavailable``, jamais un fichier latéral que rien ne lit.
Depuis la CLI (processus attaché au store), le changement est relu
par le propriétaire avant le prochain choix de job.

Publication (2026-12-22, décision P1-10 A : paquet d'abord, envoi
par l'utilisateur) : les 4 derniers canoniques ``publish_*`` sont
branchés honnêtement sans connecteur plateforme ni step-up en
ligne. ``publish_create`` prépare un **paquet local** ZIP approuvé
signé renforcé (vidéo rendue + métadonnées exactes + manifest de
hash + miniature optionnelle, journal ``publish.package_prepared``,
``published=false`` : rien n'est envoyé, l'utilisateur téléverse
manuellement). ``publish_metric_get``/``publish_update``/
``publish_cancel`` visent une publication distante : sans
connecteur hôte injecté (cœur prêt ``yourcut.mcp.publish_tools``,
scope ``yourcut.publish.approve`` fermé hors-ligne), refus typé
``connector_unavailable`` **avant** toute approbation — jamais un
faux succès, jamais une métrique inventée.

Chaque outil branché a un schéma typé (entrée fermée
``additionalProperties: false``, énumérations fermées, bornes) validé
ici avant tout appel moteur. Le dispatch refuse en plus, via
:mod:`yourcut.mcp.guard`, tout nom brut (``command_run``, ``ui_*``…)
et toute clé d'argument brute imbriquée. Aucun alias du registre
n'est un outil ; aucun nom hors registre gelé n'est accepté.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.core.read_tools import ReadToolError, ReadTools
from yourcut.export.presets import get_preset, list_presets
from yourcut.mcp import registry
from yourcut.engines._confinement import reject_nested_manifest
from yourcut.mcp.guard import check_dispatch_name, check_no_raw_arguments
from yourcut.mcp.delivery_qc import DELIVERY_SCHEMA as _DELIVERY_SCHEMA
from yourcut.mcp.jobs_render import (
    RENDER_PRESET_IDS, RENDER_PRESET_PATTERN)

__all__ = [
    "CanonicalToolError", "CanonicalTools", "TOOL_SPECS",
    "BRANCHED", "READ_BRANCHED", "WRITE_BRANCHED",
    "PLAN_WRITE_BRANCHED", "JOB_WRITE_BRANCHED", "REFUSAL_REASONS",
    "CONNECTOR_WRITE_BRANCHED", "PUBLISH_CONNECTOR_REFUSALS",
    "tool_specs", "validate_write_params", "execute_write",
]

READ = registry.READ
WRITE = registry.WRITE

#: Canoniques lecture branchés (vagues 1+2+3).
READ_BRANCHED = (
    "template_list", "preset_list", "qa_catalog_list", "qa_check",
    "qa_file_check", "render_estimate_size", "render_estimate_time",
    "export_preview", "lut_list", "lut_diff_get",
    "color_scope_list", "audio_meter_list", "publish_list",
    "publish_metric_get",  # lecture distante : refus sans connecteur
    "music_analyze",  # hors cœur I (budget I ≤ 5), lecture
    # P0-3 QA sync/freeze/planche (hors cœur I), lecture.
    "qa_sync", "qa_freeze_check", "qa_contact_sheet_generate",
    "asset_scene_list",  # P2-9 hors cœur I (budget I ≤ 5), lecture
    # SoundCraft DAW (2026-12-23, hors cœur audio), lecture.
    "audio_session_get", "audio_plugin_list",
    "audio_command_list",
    # Texte (vague 2, hors cœur texte), lecture dédiée des titres.
    "text_list", "text_get",
    "asset_proxy_status",  # hors cœur proxy (L15), lecture
    # Multicam L16 (hors cœur multicam), relecture structure.
    "multicam_get",
)
#: Canoniques écriture branchés (vague 2) : exécution seulement via
#: l'action approuvée signée du serveur local, jamais en direct ici.
WRITE_BRANCHED = (
    "audio_ducking_create", "audio_dialogue_restore_create",
    "audio_normalize_create", "thumbnail_generate",
    "render_batch_create",
    # Vague 4 (2026-12-22) : moteurs/parseurs/stores réels ci-dessous.
    "lut_apply", "color_match_apply", "template_render_create",
    "interchange_import", "preset_create", "preset_delete",
    "publish_metadata_generate", "captions_generate",
    "voice_synthesize",
    # Publication P1-10 A : paquet local approuvé, aucun envoi.
    "publish_create",
    # SoundCraft DAW (2026-12-23) : session/édition/bounce.
    "audio_session_create", "audio_session_update",
    "audio_bounce_create",
    # Proxies natifs bundle (L15) : approbation renforcée signée.
    "asset_proxy_create", "asset_proxy_toggle",
    # Multicam L16 : sync audio + timeline aplatie approuvée.
    "multicam_create",
)
#: Écritures distantes branchées en refus explicite sans connecteur
#: hôte + step-up en ligne (jamais d'approbation demandée pour une
#: action impossible dans ce serveur local).
CONNECTOR_WRITE_BRANCHED = ("publish_update", "publish_cancel")
#: Écritures canoniques de plan branchées (2026-12-22) : exécutées
#: par le serveur local via plan approuvé (opérations core), pas ici.
PLAN_WRITE_BRANCHED = ("clip_speed_set", "text_update")
#: Écriture canonique de file de jobs branchée (2026-12-22) :
#: exécutée par le JobManager vivant du serveur local injecté ici,
#: scope write sans approbation d'artefact/plan (comme job_cancel).
JOB_WRITE_BRANCHED = ("job_priority_set",)
#: Les 34 canoniques branchés du cœur (doit égaler
#: ``registry.BRANCHES_CANONIQUES``, vérifié par test).
BRANCHED = (READ_BRANCHED + WRITE_BRANCHED + PLAN_WRITE_BRANCHED
            + JOB_WRITE_BRANCHED + CONNECTOR_WRITE_BRANCHED)
#: Dont hors cœur gelé 72 : music_analyze + 3 QA P0-3 (budget I), jamais comptés dans les 72 ni les canoniques du cœur.
HORS_COEUR_BRANCHED = ("music_analyze", "qa_sync", "qa_freeze_check",
                       "qa_contact_sheet_generate", "asset_scene_list",
                       "audio_session_get", "audio_plugin_list",
                       "audio_command_list", "audio_session_create",
                       "audio_session_update", "audio_bounce_create",
                       "text_list", "text_get",
                       "asset_proxy_status", "asset_proxy_create",
                       "asset_proxy_toggle",
                       "multicam_create", "multicam_get")

#: Aucun canonique du cœur ne reste non branché (34/34).
REFUSAL_REASONS: Mapping[str, str] = {}

#: Raison exacte du refus sans connecteur pour les 3 outils distants.
PUBLISH_CONNECTOR_REFUSALS: Mapping[str, str] = {
    "publish_metric_get": "aucun connecteur plateforme injecté "
                          "côté hôte dans ce serveur local : aucune "
                          "métrique sans compte connecté, aucune "
                          "valeur inventée (cœur prêt dans "
                          "yourcut.mcp.publish_tools)",
    "publish_update": "aucun connecteur plateforme injecté côté "
                      "hôte et approbation publication fermée "
                      "hors-ligne (scope yourcut.publish.approve, "
                      "step-up Quantum en ligne requis) : rien "
                      "n'est modifié à distance",
    "publish_cancel": "aucun connecteur plateforme injecté côté "
                      "hôte et approbation publication fermée "
                      "hors-ligne (scope yourcut.publish.approve, "
                      "step-up Quantum en ligne requis) : rien "
                      "n'est annulé à distance",
}

_PRESET_IDS = [p.id for p in list_presets()]
_QA_PRESET_IDS = ["podcast-audio", "shorts-1080x1920-30"]
# Lot36 (894-900) : plateformes de paquet local (aucun envoi).
_PLATFORMS = ["youtube", "youtube_shorts", "tiktok",
              "instagram", "instagram_reels",
              "facebook", "facebook_reels", "x", "linkedin",
              "vimeo", "twitch", "other"]
_ID = {"type": "string", "minLength": 1, "maxLength": 128,
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$"}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 200,
          "default": 50}
_DURATION_MS = {"type": "integer", "minimum": 1,
                "maximum": 24 * 3600 * 1000}
_DIM = {"type": "integer", "minimum": 16, "maximum": 7680}
_FPS = {"type": "number", "minimum": 1, "maximum": 240, "default": 30}


def _input(props: dict, required: list,
           any_of: Optional[list] = None) -> dict:
    schema = {"type": "object", "properties": props,
              "required": required, "additionalProperties": False}
    if any_of:
        schema["anyOf"] = copy.deepcopy(any_of)
    return schema


#: Source exactement une (music_analyze / asset_scene_list) : le
#: handler exige file XOR project_id+asset_id ; le schéma l'annonce
#: désormais lui-même (vague 2, intégrateur — le shim CLI agent 04
#: qui injectait cet anyOf côté CLI est retiré).
_ANYOF_SOURCE_EXACTEMENT_UNE = [
    {"required": ["file"],
     "not": {"anyOf": [{"required": ["project_id"]},
                       {"required": ["asset_id"]}]}},
    {"required": ["project_id", "asset_id"],
     "not": {"required": ["file"]}},
]


def _output(props: dict) -> dict:
    return {"type": "object", "properties": props,
            "additionalProperties": True}


def _spec(name: str, description: str, input_schema: dict,
          output_schema: dict, *, scope: str = READ,
          destructive: bool = False) -> dict:
    return {
        "name": f"yourcut.{name}",
        "description": description,
        "scope": scope,
        "annotations": {"readOnlyHint": scope == READ,
                        "destructiveHint": destructive,
                        "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": input_schema,
        "outputSchema": output_schema,
    }


# Écriture vague 2 : mêmes champs d'action approuvée que les actions
# de base (render_create…) — premier appel = demande déposée avec les
# paramètres exacts, réappel après approbation humaine signée hors
# MCP = exécution unique, rejeu par idempotency_key.
_ACTION_PROPS = {
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1,
                        "maxLength": 256},
    "approval_request_id": {"type": "string", "minLength": 1,
                            "maxLength": 128},
}
_ACTION_REQUIRED = ["expected_revision", "idempotency_key"]
_APPROVAL_NOTE = (" Approbation renforcée signée par "
                  "approval_request_id : premier appel = demande "
                  "déposée avec les paramètres exacts, réappel après "
                  "approbation humaine hors MCP = exécution unique "
                  "(artefact dans le bundle, id + sha256).")
# Écriture de plan (clip_speed_set) : mêmes champs que les outils de
# plan de base (clip_split…) — plan_preview avec l'opération
# clip.set_speed exacte, approbation hors MCP, puis cet outil.
_PLAN_PROPS = {
    "plan_id": {"type": "string", "minLength": 1, "maxLength": 256},
    "plan_hash": {"type": "string",
                  "pattern": r"^sha256:[0-9a-f]{64}$"},
    "expected_revision": {"type": "integer", "minimum": 0},
    "idempotency_key": {"type": "string", "minLength": 1,
                        "maxLength": 256},
}
_PLAN_REQUIRED = ["plan_id", "plan_hash", "expected_revision",
                  "idempotency_key"]
_SPEED_PART = {"type": "integer", "minimum": 1, "maximum": 1000}
_NUM = lambda lo, hi: {"type": "number", "minimum": lo, "maximum": hi}  # noqa: E731


_ESTIMATE_PROPS = {
    # Catalogue fermé ou preset utilisateur (preset_create) : existence
    # vérifiée à l'appel, id inconnu = invalid_argument typé.
    "preset_id": _ID,
    "duration_ms": _DURATION_MS,
    "project_id": _ID,
    "width": _DIM, "height": _DIM, "fps": _FPS,
}

TOOL_SPECS: list[dict[str, Any]] = [
    _spec("template_list",
          "Catalogue réel des templates motion Quantum (validé). "
          "Lot wave50-34 : library_kind liste une bibliothèque "
          "locale (compositions/logos/formes/icônes/stickers/"
          "illustrations/textures/fonds/cadres/masques/particules/"
          "bruitages/polices système/modèles 3D primitifs/"
          "personnages procéduraux), query filtre, project_id "
          "inclut les entrées utilisateur persistées du bundle. "
          "Procédural étiqueté, aucun asset tiers ni cloud.",
          _input({"category": {"type": "string",
                               "enum": ["lower-third", "outro",
                                        "title"]},
                  "library_kind": {"type": "string", "enum": [
                      "compositions", "logos", "shapes", "icons",
                      "stickers", "illustrations", "textures",
                      "backgrounds", "frames", "masks", "particles",
                      "sfx", "fonts", "models3d", "characters"]},
                  "query": {"type": "string", "maxLength": 80},
                  "project_id": _ID,
                  "limit": _LIMIT}, []),
          _output({"templates": {"type": "array"},
                   "library": {"type": "object"},
                   "total": {"type": "integer"}})),
    _spec("preset_list",
          "Les 13 presets de livraison fermés (yourcut.export, "
          "dont 5 plateforme wave6 publication) + "
          "presets utilisateur du store local (preset_create, "
          "source=user, conteneurs mp4/webm/mov/mkv/ogg/mxf, "
          "hevc/av1/theora + ac3/vorbis/opus lot wave45, "
          "bitrate_mode vbr/cbr + passes 1/2 + audio eac3 "
          "vague 14 relus tels quels) + profils master de "
          "livraison render_create delivery (broadcast "
          "MXF/DNxHR 1147, HDR HEVC Main10 1148, SDR ProRes "
          "1149, international 1150) et registre versionné des "
          "normes de diffusion (1151).",
          _input({"container": {"type": "string",
                                "enum": ["mp4", "webm", "mov",
                                         "mkv", "ogg", "mxf"]}}, []),
          _output({"presets": {"type": "array"},
                   "total": {"type": "integer"},
                   "delivery_profiles": {"type": "array"},
                   "delivery_standards": {"type": "object"}})),
    _spec("qa_catalog_list",
          "Presets QA et codes de contrôle réellement émis par "
          "yourcut.qa.analyze.",
          _input({}, []),
          _output({"presets": {"type": "array"},
                   "checks": {"type": "array"},
                   "delivery_standards": {"type": "object"},
                   "delivery_checks": {"type": "array"}})),
    _spec("qa_check",
          "Contrôles d'intégrité du bundle d'un projet (pas une "
          "analyse de rendu ; voir qa_file_check). Lot26 : "
          "subtitle_offscreen=true ajoute la détection des "
          "sous-titres hors écran / hors safe-zone sur les cues du "
          "projet (estimation bbox déclarée, pas d'OCR) ; "
          "export_gate=true ajoute la porte QC avant export "
          "(allowed/blockers, validation humaine requise si "
          "correction importante). Lot wave50-34 "
          "(lecture seule) : mode=suggestions (658, règles locales "
          "+ QA), mode=agents_orchestrate (665, agent_tasks rôles "
          "fermés, tri topologique par vagues, rien exécuté), "
          "mode=camera_metadata (699, asset_id, ffprobe champs "
          "fermés, absent=null). Lot wave3-lot08 : "
          "mode=agent_verification (664, agrège QA bundle + "
          "sous-titres hors écran + suggestions, verdict "
          "pass/warn/fail mesuré, rien appliqué) ; "
          "agents_orchestrate renforcé (665, matrix_id, "
          "approval_required par tâche d'écriture, "
          "verification_included/warning_fr, rien exécuté).",
          _input({"project_id": _ID,
                  "subtitle_offscreen": {"type": "boolean"},
                  "safe_zone_profile": {"type": "string",
                                        "enum": ["shorts",
                                                 "broadcast"]},
                  "export_gate": {"type": "boolean"},
                  "mode": {"type": "string", "enum": [
                      "bundle", "suggestions",
                      "agents_orchestrate", "camera_metadata",
                      "agent_verification"]},
                  "asset_id": _ID,
                  "agent_tasks": {
                      "type": "array", "maxItems": 32,
                      "items": {
                          "type": "object",
                          "properties": {
                              "task_id": _ID,
                              "role": {"type": "string", "enum": [
                                  "director", "editor", "colorist",
                                  "sound", "captions",
                                  "verification"]},
                              "depends_on": {
                                  "type": "array", "maxItems": 32,
                                  "items": _ID},
                              "summary_fr": {"type": "string",
                                             "maxLength": 300}},
                          "required": ["task_id", "role"],
                          "additionalProperties": False}}},
                 ["project_id"]),
          _output({"project_id": _ID,
                   "source": {"type": "string"},
                   "report": {"type": "object"},
                   "subtitle_offscreen": {"type": "object"},
                   "export_gate": {"type": "object"}})),
    _spec("qa_file_check",
          "Analyse QA réelle d'un fichier rendu confiné à la racine "
          "(ffprobe, noir/gel/silence, LUFS/true peak) + QC "
          "livraison optionnel mesuré : norme de diffusion "
          "(standard_id, 1151), niveaux vidéo signalstats "
          "(check_video_levels, 1152), coupures audio courtes "
          "(check_audio_dropouts, 1158), plages de couleurs "
          "légales BRNG (check_legal_color, 1160), métadonnées "
          "HDR10 relues + MaxCLL/MaxFALL remesurés "
          "(check_hdr10, 1166).",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "preset_id": {"type": "string",
                                "enum": _QA_PRESET_IDS,
                                "default": "shorts-1080x1920-30"},
                  "expected_duration_s": {"type": "number",
                                          "minimum": 0,
                                          "maximum": 86400},
                  "standard_id": {"type": "string",
                                  "enum": ["ebu_r128", "atsc_a85",
                                           "arib_tr_b32",
                                           "streaming_-14"]},
                  "check_video_levels": {"type": "boolean"},
                  "check_legal_color": {"type": "boolean"},
                  "check_audio_dropouts": {"type": "boolean"},
                  "check_hdr10": {"type": "boolean"}},
                 ["file"]),
          _output({"file": {"type": "string"},
                   "status": {"enum": ["pass", "warn", "fail"]},
                   "checks": {"type": "array"},
                   "delivery_qc": {"type": "object"}})),
    _spec("render_estimate_size",
          "Estimation de taille d'export depuis le débit du preset "
          "(duration_ms ou project_id, exactement un des deux).",
          _input(dict(_ESTIMATE_PROPS), ["preset_id"]),
          _output({"preset_id": {"type": "string"},
                   "estimated_bytes": {"type": "integer"},
                   "assumptions_fr": {"type": "array"}})),
    _spec("render_estimate_time",
          "Intervalle de temps de rendu estimé (duration_ms ou "
          "project_id, exactement un) ; calibrate=true = "
          "calibration mesurée par benchmark ffmpeg local borné "
          "(lot 39 id 1282), sinon modèle non calibré déclaré.",
          _input({**_ESTIMATE_PROPS,
                  "calibrate": {"type": "boolean"},
                  "sample_seconds": {"type": "number",
                                     "minimum": 0.5,
                                     "maximum": 10}},
                 ["preset_id"]),
          _output({"preset_id": {"type": "string"},
                   "estimated_seconds_min": {"type": "number"},
                   "estimated_seconds_max": {"type": "number"},
                   "calibrated": {"type": "boolean"}})),
    _spec("export_preview",
          "Aperçu d'export sans mutation : paramètres validés, "
          "preset, taille estimée, avertissements. Le rendu réel "
          "reste render_create approuvé.",
          _input({"project_id": _ID,
                  "preset_id": {"type": "string",
                                "pattern": RENDER_PRESET_PATTERN},
                  "timeline_id": _ID,
                  "width": _DIM, "height": _DIM,
                  "fps_num": {"type": "integer", "minimum": 1,
                              "maximum": 120120},
                  "fps_den": {"type": "integer", "minimum": 1,
                              "maximum": 1001},
                  "expected_revision": {"type": "integer",
                                        "minimum": 0},
                  "memory_budget_mb": {"type": "integer",
                                       "minimum": 64,
                                       "maximum": 65536}},
                 ["project_id", "preset_id"]),
          _output({"project_id": _ID,
                   "preset": {"type": "object"},
                   "estimated_bytes": {"type": ["integer", "null"]},
                   "memory_budget": {"type": "object"},
                   "estimate": {"type": "object"},
                   "warnings_fr": {"type": "array"}})),
    # -- vague 2 lecture : LUT du bundle -------------------------------
    _spec("lut_list",
          "LUT (.cube) présentes comme assets du projet : id, "
          "présence locale, hash déclaré, taille. Aucun catalogue "
          "global inventé : seuls les assets du bundle.",
          _input({"project_id": _ID, "limit": _LIMIT},
                 ["project_id"]),
          _output({"project_id": _ID, "luts": {"type": "array"},
                   "total": {"type": "integer"}})),
    _spec("lut_diff_get",
          "Différence mesurée entre deux LUT .cube du projet "
          "(lot26 : comparaison à un fichier de référence : "
          "asset_id_b = référence, reference_sha256 attendu et "
          "max_mean_delta donnent le verdict reference) "
          "(parseur borné : taille 3D, domaine, écart moyen/max par "
          "canal sur les entrées communes).",
          _input({"project_id": _ID, "asset_id_a": _ID,
                  "asset_id_b": _ID,
                  "reference_sha256": {
                      "type": "string",
                      "pattern": r"^(sha256:)?[0-9a-f]{64}$"},
                  "max_mean_delta": {"type": "number",
                                     "minimum": 0, "maximum": 2}},
                 ["project_id", "asset_id_a", "asset_id_b"]),
          _output({"project_id": _ID, "a": {"type": "object"},
                   "b": {"type": "object"},
                   "diff": {"type": "object"}})),
    # -- vague 3 lecture : scopes / mètres / publications --------------
    _spec("color_scope_list",
          "Scopes numériques mesurés sur une image d'un asset vidéo/"
          "image du projet à at_ms (extraction en mémoire, aucun "
          "fichier produit) : niveaux par canal, histogramme 32 "
          "cases, waveform/parade par colonnes, vectorscope "
          "(Cb/Cr, saturation, teintes), skin (détection de tons "
          "chair heuristique Cb/Cr : part de pixels, RGB moyen, "
          "pas détection de visage). Échantillon réduit à "
          "320 px de large, déclaré dans la réponse.",
          _input({"project_id": _ID, "asset_id": _ID,
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 24 * 3600 * 1000},
                  "columns": {"type": "integer", "minimum": 4,
                              "maximum": 32},
                  "scopes": {"type": "array", "minItems": 1,
                             "maxItems": 5,
                             "items": {"type": "string", "enum": [
                                 "histogram", "waveform", "parade",
                                 "vectorscope", "skin"]}},
                  "include_legal_range": {"type": "boolean"}},
                 ["project_id", "asset_id"]),
          _output({"project_id": _ID, "asset_id": _ID,
                   "at_ms": {"type": "integer"},
                   "sample": {"type": "object"},
                   "levels": {"type": "object"},
                   "scopes": {"type": "object"},
                   "alerts_fr": {"type": "array"}})),
    _spec("audio_meter_list",
          "Mètres audio mesurés sur un asset audio/vidéo du projet "
          "(fenêtre start_ms/duration_ms optionnelle) : pic et RMS "
          "par canal et global (ffmpeg astats), facteur de crête, "
          "DC offset, loudness intégrée LUFS / true peak / LRA "
          "(loudnorm mesurée). Lecture seule, aucun fichier produit ; "
          "silence = valeurs nulles déclarées, jamais inventées.",
          _input({"project_id": _ID, "asset_id": _ID,
                  "start_ms": {"type": "integer", "minimum": 0,
                               "maximum": 24 * 3600 * 1000},
                  "duration_ms": _DURATION_MS},
                 ["project_id", "asset_id"]),
          _output({"project_id": _ID, "asset_id": _ID,
                   "window": {"type": "object"},
                   "meters": {"type": "array"},
                   "loudness": {"type": ["object", "null"]}})),
    _spec("publish_list",
          "Publications du projet lues au journal chaîné du bundle "
          "(analysis=local : analyse locale 930, métriques "
          "plateforme null sans API ; analysis=tracking : suivi "
          "929 état/prochaine action/âge ; analysis=performance "
          "+ metrics_rows fournies : agrégats 930 CTR/temps "
          "moyen, api_connected=false) "
          "(événements publish.* de yourcut.export.publish) : un "
          "état par plan (preview/package_prepared/approved/"
          "started/done/failed…), plateforme, compte, titre, "
          "visibilité, url/id distant si publié, paquet local si "
          "préparé (published=false). Lot wave3-lot11 : "
          "view=preview (912 carte mesurée, preview_plan avant "
          "paquet ou plan_hash après), calendar (914), queue "
          "(915, at=instant), errors (917), retry (918, "
          "plan_hash+attempt), accounts (902/903 comptes/chaînes "
          "déclarés, connected=false). Wave6 publication : "
          "preview_plan accepte les mesures déclarées "
          "(format/width/height/fps/duration_s/video_codec/"
          "audio_codec/file_size) validées contre le paquet "
          "plateforme 891-900 ; queue + simulate_instants "
          "(≤24) simule la file locale, calendar ajoute les "
          "semaines ISO, retry + simulate_from simule la "
          "chronologie backoff — simulations locales, sent=false, "
          "aucun envoi. Lecture seule : aucun compte plateforme "
          "n'est contacté.",
          _input({"project_id": _ID, "limit": _LIMIT,
                  "analysis": {"type": "string",
                               "enum": ["local", "tracking",
                                        "performance"]},
                  "metrics_rows": {
                      "type": "array", "maxItems": 200,
                      "description": "Lignes de métriques "
                      "fournies par l'utilisateur (export "
                      "autorisé, 930) : {platform youtube|"
                      "tiktok|instagram, views, clicks, "
                      "watch_minutes} ; clicks>views refusé."},
                  "view": {"type": "string", "enum": [
                      "preview", "calendar", "queue", "errors",
                      "retry", "accounts"]},
                  "plan_hash": {"type": "string",
                                "minLength": 1,
                                "maxLength": 128},
                  "preview_plan": {
                      "type": "object",
                      "additionalProperties": False,
                      "properties": {
                          "platform": {"type": "string",
                                       "enum": list(_PLATFORMS)},
                          "platform_label": {
                              "type": "string",
                              "maxLength": 64},
                          "account_id": _ID,
                          "channel_id": _ID,
                          "channel_label": {
                              "type": "string",
                              "maxLength": 80},
                          "title": {"type": "string",
                                    "maxLength": 2200},
                          "description": {"type": "string",
                                          "maxLength": 5000},
                          "hashtags": {
                              "type": "array", "maxItems": 30,
                              "items": {"type": "string",
                                        "maxLength": 60}},
                          "visibility": {
                              "type": "string",
                              "enum": ["private", "unlisted",
                                       "public"]},
                          # Wave6 : mesures déclarées du plan
                          # (validées paquet plateforme 912).
                          "format": {"type": "string",
                                     "enum": ["mp4", "mov",
                                              "webm", "mkv"]},
                          "width": {"type": "integer",
                                    "minimum": 16,
                                    "maximum": 7680},
                          "height": {"type": "integer",
                                     "minimum": 16,
                                     "maximum": 7680},
                          "fps": {"type": "number",
                                  "minimum": 1,
                                  "maximum": 240},
                          "duration_s": {"type": "number",
                                         "minimum": 0,
                                         "maximum": 86400},
                          "file_size": {"type": "integer",
                                        "minimum": 0},
                          "video_codec": {"type": "string",
                                          "maxLength": 32},
                          "audio_codec": {"type": "string",
                                          "maxLength": 32}}},
                  "at": {"type": "string", "maxLength": 64},
                  "simulate_instants": {
                      "type": "array", "minItems": 1,
                      "maxItems": 24,
                      "items": {"type": "string",
                                "maxLength": 64}},
                  "simulate_from": {"type": "string",
                                    "maxLength": 64},
                  "attempt": {"type": "integer", "minimum": 1,
                              "maximum": 10},
                  "max_attempts": {"type": "integer",
                                   "minimum": 1,
                                   "maximum": 10},
                  "status": {"type": "string", "enum": [
                      "preview", "package_prepared", "approved",
                      "started", "done", "failed", "updated",
                      "update_failed", "cancelled",
                      "cancel_failed"]}},
                 ["project_id"]),
          _output({"project_id": _ID,
                   "publications": {"type": "array"},
                   "total": {"type": "integer"}})),
    # -- vague 2 écriture : moteurs réels, approbation signée ----------
    _spec("audio_ducking_create",
          "Mixage ducking sidechain réel (musique sous la voix, "
          "moteur ffmpeg du dépôt) + loudnorm mesurée, WAV publié "
          "dans le bundle avec mesures avant/après. Fenêtres de "
          "mesure sur la durée réelle : segment vocal détecté "
          "(RMS 100 ms) et fenêtre calme hors voix, ou fenêtres "
          "explicites voice_window_*/quiet_window_* ; measurements "
          "renvoie fenêtres utilisées, music_reduction_db (sous "
          "voix) et quiet_change_db (hors voix, ~0 = vrai "
          "sidechain). Artefact WAV détaché (exports/) : pas posé "
          "sur la timeline ni enregistré comme asset."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "voice_asset_id": _ID,
                  "music_asset_id": _ID,
                  "threshold": _NUM(0.001, 0.5),
                  "ratio": _NUM(1, 20),
                  "attack_ms": _NUM(0.1, 500),
                  "release_ms": _NUM(10, 3000),
                  "target_lufs": _NUM(-40, -5),
                  "true_peak_dbtp": _NUM(-9, 0),
                  "voice_window_start_s": _NUM(0, 3600),
                  "voice_window_duration_s": _NUM(0.1, 60),
                  "quiet_window_start_s": _NUM(0, 3600),
                  "quiet_window_duration_s": _NUM(0.1, 60),
                  **_ACTION_PROPS},
                 ["project_id", "voice_asset_id", "music_asset_id",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("audio_dialogue_restore_create",
          "Restauration dialogue réelle (separation_task="
          "restore_dialogue, défaut ; passe-haut, anti-hum "
          "50/60 Hz, déclick, réduction de bruit spectrale, "
          "limiteur, suppression du souffle debreath_strength "
          "0..1 par gate borné entre phrases ; moteur ffmpeg du "
          "dépôt), WAV publié dans le "
          "bundle avec mesures avant/après. Fenêtres bruit/voix "
          "détectées sur la durée réelle (ou explicites "
          "noise_window_*/voice_window_*) et renvoyées dans "
          "measurements. Artefact WAV détaché (exports/) : pas "
          "posé sur la timeline ni enregistré comme asset. "
          "Wave6 AUDIO-SEP : separation_task "
          "separate_voice_music (532), separate_instruments "
          "(533), extract_voice (534), extract_music (535), "
          "extract_sfx (536) ou separate_sources (653) = "
          "séparation locale réelle DSP non-IA (masque de "
          "Wiener mid/side voix centrée/musique large + HPSS "
          "bandes/percussif), stems WAV publiés dans exports/ "
          "avec mesures (centre, reconstruction, corrélation) ; "
          "separation_strength 0,5-2,5 (défaut 1,5) ; mono "
          "refusé pour les tâches centre ; pas un moteur IA "
          "type Demucs, limites dans measurements.warnings. "
          "register_stems_as_timeline_assets=true (défaut "
          "false, séparation seulement) enregistre aussi "
          "chaque stem comme asset audio du projet "
          "(media/stems/, révision +1, id renvoyé par stem) "
          "utilisable sur la timeline ; aucun clip posé "
          "automatiquement. "
          "speaker_identify (560) reste un refus typé "
          "engine_unavailable avant approbation."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "separation_task": {"type": "string", "enum": [
                      "restore_dialogue", "separate_voice_music",
                      "separate_instruments", "extract_voice",
                      "extract_music", "extract_sfx",
                      "separate_sources", "speaker_identify"]},
                  "separation_strength": _NUM(0.5, 2.5),
                  "register_stems_as_timeline_assets":
                      {"type": "boolean", "default": False},
                  "highpass_hz": _NUM(20, 150),
                  "hum_hz": {"type": "integer",
                             "enum": [0, 50, 60]},
                  "hum_harmonics": {"type": "integer", "minimum": 1,
                                    "maximum": 5},
                  "declick": {"type": "boolean"},
                  "noise_reduction_db": _NUM(0, 40),
                  "leveler": {"type": "boolean"},
                  "debreath_strength": _NUM(0, 1),
                  "noise_window_start_s": _NUM(0, 3600),
                  "noise_window_duration_s": _NUM(0.1, 60),
                  "voice_window_start_s": _NUM(0, 3600),
                  "voice_window_duration_s": _NUM(0.1, 60),
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("audio_normalize_create",
          "Normalisation loudness deux passes mesurée (loudnorm "
          "ffmpeg) d'un asset audio du projet vers target_lufs / "
          "true_peak_dbtp, WAV publié dans le bundle avec LUFS "
          "avant/après mesurés sur la durée réelle, warnings QA "
          "si sortie loin de la cible ou true peak au-dessus du "
          "plafond. Artefact WAV détaché (exports/) : pas posé "
          "sur la timeline ni enregistré comme asset."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "target_lufs": _NUM(-40, -5),
                  "true_peak_dbtp": _NUM(-9, 0),
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("thumbnail_generate",
          "Miniature extraite d'un asset vidéo du projet à at_ms "
          "(largeur bornée), publiée dans le bundle avec id + "
          "sha256. format png (défaut, moteur previews), jpeg "
          "(image fixe) ou gif (GIF animé depuis at_ms, "
          "duration_ms 100-10000 défaut 2000, fps 1-30 défaut 12, "
          "palette ffmpeg) — vague 12. Lot wave50-34 : "
          "camera_effect background_blur (670) / foreground_blur "
          "(671, mask_asset_id optionnel, sinon masque radial "
          "procédural déclaré, pas de segmentation) / travelling "
          "(675, direction, gif animé) / optical_zoom (676, "
          "zoom_factor, marge résolution mesurée) / "
          "sensor_simulation (689, sensor_profile générique) / "
          "film_borders (696, border_style) / cinematic_ratio "
          "(697, ratio + ratio_mode crop|pad) / "
          "anamorphic_desqueeze (698, desqueeze_factor/mode) / "
          "camera_profile (700, profil générique sans marque) ; "
          "rendu ffmpeg réel publié, dimensions mesurées. "
          "Lot wave3-lot08 : depth_of_field (669, zone de focus "
          "nette + hors-focus flouté, mask_asset_id = zone de "
          "focus déclarée, pas de carte de profondeur IA) / "
          "anamorphic (672, desqueeze_factor + streak "
          "horizontal bleu + bokeh ovale anisotrope, "
          "desqueeze appliqué aux pixels, wave6) / "
          "shoulder_sim (673, overscan oscillation lente) / "
          "handheld_sim (674, overscan tremblement rapide) / "
          "digital_zoom (677, zoom_factor, perte de résolution "
          "effective mesurée) / drone_sim (678, pullback "
          "échelle animée + direction) / pov_sim (679, "
          "panoramique + balancement + vignette) ; simulations "
          "étiquetées, pas de vrai mouvement de caméra. "
          # Lot wave2-x09 formats image (voir enum format).
          "Lot wave2-x09 : format apng animé (786, "
          "duration_ms/fps comme gif), tiff 16 bits (787), exr "
          "(790) / openexr (791, alias, artefact canonique exr) "
          "demi-flottant, encodeur FFmpeg système, mesures "
          "ffprobe+sniff dans measurements ; camera_effect "
          "seulement none avec ces formats."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 24 * 3600 * 1000},
                  "width": {"type": "integer", "minimum": 90,
                            "maximum": 2160},
                  "format": {"type": "string",
                             "enum": ["png", "jpeg", "gif", "apng", "tiff",
                                      "exr", "openexr"]},
                  "duration_ms": {"type": "integer",
                                  "minimum": 100,
                                  "maximum": 10000},
                  "fps": {"type": "integer", "minimum": 1,
                          "maximum": 30},
                  "camera_effect": {"type": "string", "enum": [
                      "none", "background_blur", "foreground_blur",
                      "travelling", "optical_zoom",
                      "sensor_simulation", "film_borders",
                      "cinematic_ratio", "anamorphic_desqueeze",
                      "camera_profile", "depth_of_field",
                      "anamorphic", "shoulder_sim",
                      "handheld_sim", "digital_zoom",
                      "drone_sim", "pov_sim"]},
                  "mask_asset_id": _ID,
                  "blur_radius": _NUM(1, 80),
                  "direction": {"type": "string", "enum": [
                      "right", "left", "up", "down"]},
                  "zoom_factor": _NUM(1.1, 8),
                  "sensor_profile": {"type": "string", "enum": [
                      "full_frame_clean", "aps_c", "micro43",
                      "smartphone_small", "high_iso"]},
                  "camera_profile": {"type": "string", "enum": [
                      "neutral_cinema", "warm_documentary",
                      "cool_tech", "vintage_film",
                      "high_contrast_bw"]},
                  "border_style": {"type": "string", "enum": [
                      "filmstrip", "letterbox", "pillarbox"]},
                  "cinematic_ratio": {"type": "string", "enum": [
                      "2.76", "2.39", "2.35", "1.85", "1.43",
                      "4:3", "9:16"]},
                  "ratio_mode": {"type": "string",
                                 "enum": ["crop", "pad"]},
                  "desqueeze_factor": {"type": "number",
                                       "enum": [1.25, 1.33, 1.5,
                                                1.8, 2.0]},
                  "desqueeze_mode": {"type": "string", "enum": [
                      "desqueeze", "squeeze"]},
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", "at_ms",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "at_s": {"type": "number"}}),
          scope=WRITE),
    _spec("render_batch_create",
          "Lot de rendus (1 à 8 presets du catalogue fermé ou "
          "utilisateur user-* de preset_create, mêmes "
          "paramètres que render_create par item) démarrés comme "
          "jobs persistants après une seule approbation renforcée "
          "portant sur le lot exact ; suivre chaque job avec "
          "job_status, annuler avec job_cancel. Lot wave50-48 : "
          "chaque item peut porter son propre project_id + "
          "expected_revision (868 rendu de plusieurs projets ; "
          "absent = projet du lot) et son timeline_id (869 "
          "plusieurs séquences), plus color_depth 8|10 (864), "
          "output_metadata allowlist title/comment/copyright "
          "(866) et ranges 1 à 8 zones (872/873) comme "
          "render_create ; combinaison codec/profondeur non "
          "rendable = refus typé color_depth_unsupported avant "
          "approbation, tout-ou-rien." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "items": {
                      "type": "array", "minItems": 1, "maxItems": 8,
                      "items": {
                          "type": "object",
                          "properties": {
                              "preset_id": {
                                  "type": "string",
                                  "pattern": RENDER_PRESET_PATTERN},
                              "timeline_id": _ID,
                              "width": _DIM, "height": _DIM,
                              "fps_num": {"type": "integer",
                                          "minimum": 1,
                                          "maximum": 120120},
                              "fps_den": {"type": "integer",
                                          "minimum": 1,
                                          "maximum": 1001},
                              "crf": {"type": "integer",
                                      "minimum": 12, "maximum": 32},
                              "include_before_after": {
                                  "type": "boolean"},
                              "memory_budget_mb": {
                                  "type": "integer",
                                  "minimum": 64,
                                  "maximum": 65536},
                              "subtitle_mode": {
                                  "type": "string", "enum": [
                                      "auto", "burned",
                                      "embedded", "none"]},
                              "watermark_text": {
                                  "type": "string",
                                  "minLength": 1, "maxLength": 40},
                              "range": {"type": "string",
                                        "enum": ["full",
                                                 "in_out"]},
                              "audio_only": {"type": "boolean"},
                              "audio_format": {
                                  "type": "string", "enum": [
                                      "mp3", "wav", "ogg",
                                      "flac", "m4a"]},
                              "priority": {"type": "integer",
                                           "minimum": -10,
                                           "maximum": 10},
                              "project_id": _ID,
                              "expected_revision": {
                                  "type": "integer",
                                  "minimum": 0},
                              "color_depth": {"type": "integer",
                                              "enum": [8, 10]},
                              "output_metadata": {
                                  "type": "object",
                                  "properties": {
                                      "title": {
                                          "type": "string",
                                          "minLength": 1,
                                          "maxLength": 200},
                                      "comment": {
                                          "type": "string",
                                          "minLength": 1,
                                          "maxLength": 200},
                                      "copyright": {
                                          "type": "string",
                                          "minLength": 1,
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
                                      "required": ["start_s",
                                                   "end_s"],
                                      "additionalProperties":
                                          False}},
                              "delivery": _DELIVERY_SCHEMA,
                              "encoder_preference": {
                                  "type": "string", "enum": [
                                      "cpu", "software", "gpu",
                                      "hardware"]},
                          },
                          "required": ["preset_id"],
                          "additionalProperties": False}},
                  "encoder": {"type": "string",
                              "enum": ["media_encoder"],
                              "description": "Lot 39 id 1295 : "
                              "file d'attente Media Encoder "
                              "locale (dossier surveillé), "
                              "aucun envoi Adobe."},
                  **_ACTION_PROPS},
                 ["project_id", "items", *_ACTION_REQUIRED]),
          _output({"project_id": _ID, "jobs": {"type": "array"},
                   "total": {"type": "integer"}}),
          scope=WRITE),


    # -- vague 4 écriture : LUT / couleur / template / interchange /
    #    presets utilisateur / métadonnées / captions / voix ---------
    _spec("lut_apply",
          "Applique une LUT .cube du projet (lut_asset_id) à un asset "
          "vidéo/image du projet (ffmpeg lut3d, intensity 0..1 "
          "mélangée à l'original), artefact MP4/PNG publié dans le "
          "bundle avec id + sha256. L'asset source n'est pas modifié."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "lut_asset_id": _ID,
                  "intensity": _NUM(0, 1),
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", "lut_asset_id",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("color_match_apply",
          "Correspondance couleur mesurée entre un asset et un asset "
          "de référence du projet : moyenne/écart-type par canal sur "
          "images échantillonnées à at_ms/reference_at_ms, transformée "
          "affine par canal (strength 0..1) matérialisée en LUT .cube "
          "puis appliquée (ffmpeg lut3d), artefact MP4/PNG + mesures "
          "avant/référence/après. Méthode statistique globale déclarée, "
          "pas un étalonnage perceptuel. Lot wave50-34 : mode=auto "
          "(654 correction automatique gray-world + exposition/"
          "contraste bornés, sans référence) ; mode=shot_match "
          "(655 correspondance des plans, reference_asset_id + "
          "reference_asset_ids optionnels jusqu'à 7 plans "
          "supplémentaires moyennés). Sans mode : shot_match si "
          "référence fournie, sinon auto."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "mode": {"type": "string",
                           "enum": ["auto", "shot_match"]},
                  "reference_asset_id": _ID,
                  "reference_asset_ids": {
                      "type": "array", "maxItems": 7,
                      "items": _ID},
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 24 * 3600 * 1000},
                  "reference_at_ms": {"type": "integer", "minimum": 0,
                                      "maximum": 24 * 3600 * 1000},
                  "strength": _NUM(0, 1),
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("template_render_create",
          "Rend un template motion du catalogue fermé (template_list) "
          "en PNG statique état final (formes + textes validés contre "
          "les props du template, format landscape_16_9/portrait_9_16/"
          "square_1_1) publié dans le bundle. L'animation ressort "
          "n'est pas rendue : image fixe déclarée. Lot wave50-34 : "
          "à la place de template_id, library_kind + "
          "library_item_id (voir template_list) rend/insert un "
          "élément de bibliothèque locale procédurale (PNG publié ; "
          "models3d ajoute l'OBJ primitif, characters le rig JSON) ; "
          "asset_id compose un logo/sticker utilisateur (placement/"
          "opacity) ; save_to_library + library_name persiste "
          "l'entrée dans le bundle (révision +1, relue par "
          "template_list) ; compositions acceptent "
          "composition_elements et rendent des plan_operations "
          "text.set à soumettre à plan_preview. Lot wave41 : "
          "template_id blender-title-3d-alpha / "
          "blender-lower-third-alpha = animation 3D (343) par "
          "Blender en processus séparé, séquence PNG alpha en zip, "
          "textes title/subtitle ; Blender absent = refus typé "
          "engine_unavailable non promouvable avant approbation. "
          "external_engine_action (à la place de template_id) = "
          "moteurs séparés 327 nodal, 330 remplacement, 331 "
          "suppression, 332 ajout d'objets, 335 profondeur, 341 "
          "personnage : paramètres validés, puis refus typé "
          "engine_unavailable non promouvable tant que le moteur "
          "local est absent (system_capability_list "
          "external_engines). Lot wave2-z06 fallback=local "
          "(65 model3d_import aperçu wireframe asset modele3d, "
          "76 media_convert WAV/image, 327 DAG pixels, 335 "
          "profondeur heuristique, 341 personnage 2D FK) : "
          "fallback pur stdlib réel, artefact + mesures, "
          "limites déclarées. "
          "external_engines). Lot wave2-z07 : "
          "external_engine_action.procedural_fallback=true = "
          "fallback local procédural réel pour 330 (élément fourni "
          "replacement_asset_id clippé au masque), 331 (diffusion "
          "harmonique sous masque, image fixe), 332 (composite "
          "insert_asset_id ou shape circle/star/arrow/heart + "
          "ombre procédurale, x/y/scale/opacity) et 343 "
          "animation_3d (rasterizer 3D logiciel, frames 2..48, "
          "séquence PNG zip) : pas de l'IA générative, aucun GPU/"
          "modèle externe, prompt seul refusé, limites mesurées "
          "dans measurements. "
          "Lot wave3-lot03 motion_action (à la place de "
          "template_id) : infographic_animated 378 / "
          "data_visualization 379 (bar/donut/line/pie/counter "
          "animés, frames PNG zip, géométrie mesurée), "
          "motion_template 380 (catalogue fermé rendu animé), "
          "import_after_effects 381 (.aepx XML / Lottie JSON "
          "parsés bornés jamais exécutés, .aep binaire = refus "
          "engine_unavailable ; wave6 import_mode=timeline = "
          "format ouvert Lottie/AE JSON/.aepx converti en "
          "timeline clips + frames rendues, borné promouvable), "
          "dynamic_link 382 (empreinte SHA-256 + catalogue de "
          "liens bundle, aucune app lancée ; wave6 watch_mode="
          "register/poll/status = watch polling confiné, aperçu "
          "régénéré versionné, borné promouvable), "
          "animation_library 383 "
          "(catalogue cherchable + preset appliqué animé), "
          "realtime_preview 384 (proxy CPU échelle réduite, "
          "ms/frame mesurés). Rendu local PIL déterministe."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "template_id": {"type": "string", "enum": [
                      "title-royal-center", "title-royal-chapter",
                      "lower-third-royal-glass",
                      "lower-third-royal-pill", "outro-royal-cta",
                      "outro-royal-credits",
                      "blender-title-3d-alpha",
                      "blender-lower-third-alpha"]},
                  "external_engine_action": {
                      "type": "object",
                      "properties": {
                          "action": {"type": "string", "enum": [
                              "model3d_import", "media_convert",
                              "composite_node_graph_apply",
                              "scene_element_replace",
                              "object_remove", "object_insert",
                              "depth_reconstruct",
                              "animation_character",
                              "animation_3d"]},
                          "fallback": {"type": "string",
                                       "enum": ["local"]},
                          "target": {"type": "object",
                                     "properties": {
                                         "format": {
                                             "type": "string",
                                             "enum": ["wav",
                                                      "png",
                                                      "ppm"]},
                                         "sample_rate_hz": {
                                             "type": "integer",
                                             "minimum": 4000,
                                             "maximum": 192000},
                                         "channels": {
                                             "type": "integer",
                                             "enum": [1, 2]}},
                                     "additionalProperties":
                                         False},
                          "character": {"type": "object",
                                        "properties": {
                                            "frames": {
                                                "type": "integer",
                                                "minimum": 1,
                                                "maximum": 120},
                                            "fps": {
                                                "type": "integer",
                                                "minimum": 1,
                                                "maximum": 60},
                                            "keyframes": {
                                                "type": "array",
                                                "maxItems": 64,
                                                "items": {
                                                    "type":
                                                        "object",
                                                    "properties": {
                                                        "frame": {
                                                            "type":
                                                                "integer",
                                                            "minimum":
                                                                0,
                                                            "maximum":
                                                                119},
                                                        "angles": {
                                                            "type":
                                                                "object",
                                                            "properties": {
                                                                "shoulder_r": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "elbow_r": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "shoulder_l": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "elbow_l": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "hip_r": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "knee_r": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "hip_l": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "knee_l": {"type": "number", "minimum": -180, "maximum": 180},
                                                                "neck": {"type": "number", "minimum": -180, "maximum": 180}},
                                                            "additionalProperties":
                                                                False}},
                                                    "required": [
                                                        "frame",
                                                        "angles"],
                                                    "additionalProperties":
                                                        False}}},
                                        "additionalProperties":
                                            False},
                          "asset_id": _ID,
                          "mask_asset_id": _ID,
                          "prompt": {"type": "string",
                                     "maxLength": 500},
                          # Lot wave2-z07 fallback procédural.
                          "procedural_fallback": {
                              "type": "boolean"},
                          "replacement_asset_id": _ID,
                          "insert_asset_id": _ID,
                          "shape": {"type": "string", "enum": [
                              "circle", "star", "arrow",
                              "heart"]},
                          "color": {"type": "string",
                                    "pattern":
                                    r"^#[0-9A-Fa-f]{6}$"},
                          "x": _NUM(0, 1), "y": _NUM(0, 1),
                          "scale": _NUM(0.05, 1),
                          "opacity": _NUM(0.05, 1),
                          "frames": {"type": "integer",
                                     "minimum": 2,
                                     "maximum": 48},
                          "nodes": {"type": "array", "maxItems": 64,
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "node_id": _ID,
                                            "kind": {
                                                "type": "string",
                                                "maxLength": 64},
                                            "asset_id": _ID,
                                            "color": {
                                                "type": "array",
                                                "items": {
                                                    "type":
                                                        "integer"},
                                                "minItems": 3,
                                                "maxItems": 3},
                                            "color2": {
                                                "type": "array",
                                                "items": {
                                                    "type":
                                                        "integer"},
                                                "minItems": 3,
                                                "maxItems": 3},
                                            "mode": {
                                                "type": "string",
                                                "enum": [
                                                    "normal",
                                                    "multiply",
                                                    "screen",
                                                    "add"]},
                                            "amount": {
                                                "type": "number",
                                                "minimum": -1,
                                                "maximum": 1}},
                                        "required": ["node_id"],
                                        "additionalProperties":
                                            False}},
                          "edges": {"type": "array",
                                    "maxItems": 128,
                                    "items": {
                                        "type": "object",
                                        "properties": {
                                            "from_node": _ID,
                                            "to_node": _ID},
                                        "required": ["from_node",
                                                     "to_node"],
                                        "additionalProperties":
                                            False}}},
                      "required": ["action"],
                      "additionalProperties": False},
                  "format": {"type": "string", "enum": [
                      "landscape_16_9", "portrait_9_16", "square_1_1"]},
                  "width": {"type": "integer", "minimum": 320,
                            "maximum": 3840},
                  "height": {"type": "integer", "minimum": 64,
                             "maximum": 3840},
                  "texts": {"type": "array", "maxItems": 12,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "name": _ID,
                                    "value": {"type": "string",
                                              "maxLength": 500}},
                                "required": ["name", "value"],
                                "additionalProperties": False}},
                  "library_kind": {"type": "string", "enum": [
                      "compositions", "logos", "shapes", "icons",
                      "stickers", "illustrations", "textures",
                      "backgrounds", "frames", "masks", "particles",
                      "sfx", "fonts", "models3d", "characters"]},
                  "library_item_id": _ID,
                  "seed": {"type": "integer", "minimum": 0,
                           "maximum": 999999999},
                  "primary_color": {"type": "string",
                                    "pattern": r"^#[0-9A-Fa-f]{6}$"},
                  "secondary_color": {"type": "string",
                                      "pattern": r"^#[0-9A-Fa-f]{6}$"},
                  "text": {"type": "string", "maxLength": 120},
                  "asset_id": _ID,
                  "placement": {"type": "string", "enum": [
                      "top_left", "top_right", "bottom_left",
                      "bottom_right", "center"]},
                  "opacity": _NUM(0.05, 1),
                  "save_to_library": {"type": "boolean"},
                  "library_name": {"type": "string",
                                   "minLength": 1, "maxLength": 80},
                  "motion_action": {
                      "type": "object",
                      "properties": {
                          "action": {"type": "string", "enum": [
                              "infographic_animated",
                              "data_visualization",
                              "motion_template",
                              "import_after_effects",
                              "dynamic_link",
                              "animation_library",
                              "realtime_preview"]},
                          "chart": {"type": "string", "enum": [
                              "bar", "donut", "line", "pie",
                              "counter"]},
                          "title": {"type": "string",
                                    "maxLength": 120},
                          "text": {"type": "string",
                                   "maxLength": 120},
                          "subtitle": {"type": "string",
                                       "maxLength": 120},
                          "series": {"type": "array",
                                     "maxItems": 12,
                                     "items": {
                                         "type": "object",
                                         "properties": {
                                             "label": {
                                                 "type": "string",
                                                 "maxLength": 40},
                                             "value": {
                                                 "type": "number"}},
                                         "required": ["label",
                                                      "value"],
                                         "additionalProperties":
                                             False}},
                          "frames": {"type": "integer",
                                     "minimum": 2,
                                     "maximum": 120},
                          "fps": {"type": "integer",
                                  "minimum": 1, "maximum": 60},
                          "template_id": {"type": "string",
                                          "maxLength": 64},
                          "accent": {"type": "string",
                                     "pattern":
                                     r"^#[0-9A-Fa-f]{6}$"},
                          "asset_id": _ID,
                          "app": {"type": "string", "enum": [
                              "blender", "gimp", "inkscape",
                              "kdenlive", "audacity",
                              "after_effects", "photoshop"]},
                          "query": {"type": "string",
                                    "maxLength": 40},
                          "category": {"type": "string", "enum": [
                              "entrance", "exit", "emphasis",
                              "text"]},
                          "preset_id": {"type": "string",
                                        "maxLength": 64},
                          "budget": {"type": "string", "enum": [
                              "draft", "balanced", "full"]},
                          "import_mode": {"type": "string",
                                          "enum": ["composition",
                                                   "timeline"]},
                          "watch_mode": {"type": "string",
                                         "enum": ["register",
                                                  "poll",
                                                  "status"]}},
                      "required": ["action"],
                      "additionalProperties": False},
                  "composition_elements": {
                      "type": "array", "maxItems": 24,
                      "items": {
                          "type": "object",
                          "properties": {
                              "kind": {"type": "string", "enum": [
                                  "text", "shape", "icon"]},
                              "text": {"type": "string",
                                       "maxLength": 120},
                              "x": _NUM(0, 1), "y": _NUM(0, 1),
                              "w": _NUM(0, 1), "h": _NUM(0, 1),
                              "color": {"type": "string",
                                        "pattern":
                                        r"^#[0-9A-Fa-f]{6}$"}},
                          "required": ["kind"],
                          "additionalProperties": False}},
                  **_ACTION_PROPS},
                 ["project_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("interchange_import",
          "Importe un fichier d'échange confiné à la racine locale "
          "(OTIO JSON, EDL CMX 3600, FCPXML ou AAF binaire CFB, ""parseurs bornés) en "
          "timeline JSON normalisée publiée comme artefact du bundle, "
          "avec pertes explicites. apply=false (défaut) : artefact "
          "seulement, timeline du projet inchangée. apply=true : la "
          "timeline importée est ajoutée comme NOUVELLE timeline du "
          "projet (révision +1, timeline existante intacte) sous la "
          "même approbation renforcée portant sur apply=true ; chaque "
          "média doit correspondre à un asset existant du bundle "
          "(id, chemin ou nom de fichier, correspondance unique), "
          "sinon refus typé avant approbation, rien n'est appliqué. "
          "Captions importées non appliquées (perte déclarée). "
          "conform=true ajoute le rapport de conformation : chaque "
          "clip importé classé matched/missing/ambiguous face aux "
          "assets du bundle (id, chemin ou nom unique), sans "
          "relink automatique des ambigus/absents. "
          "AAF (id 53) : composition de premier niveau parsée "
          "(pistes, clips, source_in, média par nom de locator à "
          "relinker), essence embarquée non extraite, transitions "
          "AAF déclarées en pertes. OMF refusé typé "
          "(interchange_binary_unsupported)."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "format": {"type": "string", "enum": [
                      "auto", "otio", "edl", "fcpxml", "aaf"]},
                  "fps": {"type": "integer",
                          "enum": [24, 25, 30, 50, 60]},
                  "apply": {"type": "boolean"},
                  "conform": {"type": "boolean"},
                  **_ACTION_PROPS},
                 ["project_id", "file", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "timeline": {"type": "object"},
                   "losses": {"type": "array"}}),
          scope=WRITE),
    _spec("preset_create",
          "Crée un preset de livraison utilisateur (id user-*, dérivé "
          "d'un preset du catalogue fermé, surcharges bornées dont "
          "container mp4/webm/mov/mkv/ogg + video_codec "
          "h264/hevc/av1/theora/vp9/vp8/prores_422_hq/mjpeg/"
          "dnxhd/dnxhr/mpeg2/mpeg4 + audio_codec "
          "aac/opus/vorbis/mp3/eac3/ac3/pcm_s16le/pcm_s24le en "
          "combinaison fermée compatible — webm exige vp9/vp8 + "
          "opus/vorbis, ogg exige theora + vorbis/opus, "
          "hevc/av1/theora en VBR qualité seulement "
          "(lots vague50 wave45 + audio/export 2026-12-27) ; "
          "bitrate_mode vbr/cbr + passes 1/2 vague 14 : cbr = débit "
          "constant strict au video_bitrate_mbps borné (b:v=minrate="
          "maxrate, bufsize 1 s, nal-hrd=cbr x264, refus prores), "
          "passes=2 = deux passes x264 réel exigeant cbr + h264, "
          "passlog confiné ; lot36 hdr_mode off/hdr10/hlg + "
          "max_cll_nits/max_fall_nits : HDR exige hevc Main10 "
          "10 bits BT.2020 PQ/HLG au rendu) dans le "
          "passlog confiné ; lot wave47 encodage 853 débit/"
          "854 CBR/855 VBR/861 multipasse/862 audio/863 "
          "audio_sample_rate_hz catalogue fermé 22050-96000, "
          "opus/mp3/eac3 max 48000, rendu -ar réel) dans le "
          "store local de la racine : listé par preset_list, utilisable "
          "par render_estimate_size/time, export_preview et le rendu "
          "réel (render_create/render_batch_create, résolution du "
          "store avant approbation et dans le job)." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "preset_id": {"type": "string",
                                "pattern": r"^user-[a-z0-9][a-z0-9_\-]{1,63}$"},
                  "name": {"type": "string", "minLength": 1,
                           "maxLength": 80},
                  "base_preset_id": {"type": "string",
                                     "enum": _PRESET_IDS},
                  "width": _DIM, "height": _DIM,
                  "video_bitrate_mbps": _NUM(0.5, 200),
                  "audio_bitrate_kbps": {"type": "integer",
                                         "minimum": 32,
                                         "maximum": 512},
                  "loudness_lufs": _NUM(-40, -5),
                  "true_peak_dbtp": _NUM(-9, 0),
                  "container": {"type": "string", "enum": [
                      "mp4", "webm", "mov", "mkv", "ogg"]},
                  "video_codec": {"type": "string", "enum": [
                      "h264", "hevc", "av1", "theora", "vp9",
                      "vp8", "prores_422_hq", "mjpeg", "dnxhd",
                      "dnxhr", "mpeg2", "mpeg4"]},
                  "audio_codec": {"type": "string", "enum": [
                      "aac", "opus", "vorbis", "mp3", "eac3",
                      "ac3", "pcm_s16le", "pcm_s24le"]},
                  "bitrate_mode": {"type": "string", "enum": [
                      "vbr", "cbr"]},
                  "passes": {"type": "integer", "enum": [1, 2]},
                  "hdr_mode": {"type": "string", "enum": [
                      "off", "hdr10", "hlg"]},
                  "max_cll_nits": {"type": "integer",
                                   "minimum": 1,
                                   "maximum": 10000},
                  "max_fall_nits": {"type": "integer",
                                    "minimum": 1,
                                    "maximum": 10000},
                  "audio_sample_rate_hz": {"type": "integer",
                                           "enum": [22050, 32000,
                                                    44100, 48000,
                                                    88200, 96000]},
                  **_ACTION_PROPS},
                 ["project_id", "preset_id", "name",
                  "base_preset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID, "preset": {"type": "object"}}),
          scope=WRITE),
    _spec("preset_delete",
          "Supprime un preset utilisateur du store local (id user-* "
          "uniquement ; le catalogue fermé est insupprimable)."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "preset_id": {"type": "string",
                                "pattern": r"^user-[a-z0-9][a-z0-9_\-]{1,63}$"},
                  **_ACTION_PROPS},
                 ["project_id", "preset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "deleted_preset_id": {"type": "string"}}),
          scope=WRITE),
    _spec("publish_metadata_generate",
          "Génère des métadonnées de publication (titres, description, "
          "hashtags, chapitres dérivés des clips de la timeline "
          "au format MM:SS Titre dans la description) par gabarit "
          "déterministe depuis le projet "
          "(nom, durée, captions) et topic/keywords fournis, artefact "
          "JSON du bundle. Aucune plateforme contactée, aucune IA "
          "revendiquée : texte à relire avant publish_create "
          "(paquet local, aucun envoi). "
          "Lot 33 IA locale (aucun nouvel outil) : avec ai_operation, "
          "exécute à la place une opération locale déterministe "
          "étiquetée (aucun cloud, aucun LLM) — voice_translate 607 "
          "(dictionnaire FR<->EN + voix flite locale), "
          "script_generate 610, scenario_generate 611, "
          "storyboard_generate 612, edit_from_prompt 614, "
          "edit_from_script 615 (nouvelle timeline persistée), "
          "motion_detect 628 (frame-diff ffmpeg), video_search 630 / "
          "audio_search 631 (lexical TF captions/tags), media_sort "
          "632, video_summarize 633 (extractif), "
          "highlights_extract 634, shorts_create 635 "
          "(platform=youtube) / reels_create 636 "
          "(platform=instagram) / tiktok_create 637 "
          "(platform=tiktok) rendus verticaux 9:16 locaux, aucun "
          "envoi. text = prompt/script/requête/synopsis selon "
          "l'opération ; asset_id/asset_ids ciblent les médias. "
          "Lot 43 moteur séparé (aucun nouvel outil) : "
          "face_detect 624 / people_recognize 625 / "
          "emotion_detect 626 / objects_detect 627 / "
          "actions_detect 629 / generative_fill 643 = refus typé "
          "separate_engine_unavailable non promouvable avant "
          "approbation (aucun moteur/poids vision local) ; "
          "background_remove 640 / rotoscope 641 / "
          "background_replace 644 = chromakey ffmpeg fond uni "
          "seulement (key_color ou coins mesurés, sinon même "
          "refus), object_remove 642 = delogo sur "
          "box_x/box_y/box_w/box_h, video_upscale 645 = lanczos "
          "+ cas scale_factor ; rendus locaux non-IA étiquetés "
          "matrix_promotable=false, background_color/asset_ids[0] "
          "= fond de remplacement. "
          "Lot wave6 GENERATION génération locale "
          "procédurale réelle (aucun nouvel outil, aucune IA "
          "cloud, aucun modèle) : video_generate_text 594 / "
          "image_generate 600 / animation_generate 601 scène "
          "interprétée par mots-clés FR/EN de text, animée, "
          "mouvement mesuré ; video_generate_image 595 vidéo "
          "Ken Burns zoom+pan mouvement mesuré ; "
          "video_generate_video 596 variante stylisée écart "
          "mesuré ; video_generate_complementary 597 B-roll "
          "à la palette dominante mesurée ; video_extend 598 "
          "extension boucle ping-pong jusqu'à duration_s "
          "mesurée ; ces 7 IDs matrix_promotable=true borné "
          "libellé génération locale procédurale pas IA "
          "cloud. old_video_restore 647 débruitage ffmpeg "
          "mesuré et colorize_bw 648 LUT locale restent "
          "matrix_promotable=false ; ai_lipsync_create 609 "
          "= refus typé non promouvable avant approbation "
          "(aucune synchronisation labiale réelle sans "
          "modèle visage local). Artefacts bundle mesurés, "
          "non-IA étiquetés, promotable_fallback_local=true. "
          "Lot wave2-z09 fallback local réel (aucun nouvel "
          "outil, aucun modèle) : audio_separate_voice_music "
          "532 / audio_separate_instruments 533 bandes+HPSS / "
          "audio_extract_voice 534 / audio_extract_music 535 / "
          "audio_extract_sfx 536 percussif / "
          "audio_separate_sources 653 séparation spectrale "
          "STFT stems WAV reconstruction mesurée, "
          "speaker_diarize_local 560 VAD+k-means sans "
          "template biométrique, captions_generate_local 569 "
          "SRT/VTT cues projet ou squelette VAD, "
          "captions_auto_local 570 squelette VAD horodaté, "
          "agent_captions_plan 663 plan+QA+SRT, "
          "ai_dubbing_create 608 dictionnaire FR->EN+flite "
          "mixé, face_candidates_local 624 régions peau "
          "annotées, objects_regions_local 627 régions "
          "saillantes, actions_activity_local 629 activité "
          "frame-diff, generative_fill_local 643 diffusion "
          "boîte box_* extérieur inchangé. Non-IA étiquetés, "
          "matrix_promotable=false ; 557/559/609/625/626 "
          "restent refus moteur séparé, 628 déjà prouvé. "
          "Lot wave6 agents (aucun nouvel outil, agents locaux "
          "déterministes non-LLM EXÉCUTÉS après approbation, "
          "résultat persisté + mesures relues) : "
          "agent_director_run 659 découpage 3 actes timeline "
          "persistée + storyboard, agent_editor_run 660 "
          "silences mesurés retirés timeline contiguë, "
          "agent_colorist_run 661 balance des blancs mesurée "
          "image corrigée + effet color persisté, "
          "agent_sound_design_run 662 gain RMS + SFX synthétisé "
          "mix WAV remesuré + piste SFX, "
          "agent_verification_run 664 contrôles fichiers/hash/"
          "timeline exécutés verdict + rapport artefact, "
          "agents_orchestrate_run 665 agent_tasks rôles fermés "
          "triés puis exécutés séquentiellement (agent_approval_"
          "mode=single défaut : une approbation pour la liste "
          "figée ; per_task optionnel : approved_agent_task_ids "
          "sélection exacte par tâche couverte par l'approbation "
          "signée, tâches non approuvées non exécutées "
          "skipped_not_approved, dépendance non approuvée "
          "refusée avant approbation ; captions 663 refusé). "
          "text = brief réalisateur optionnel."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "platform": {"type": "string",
                               "enum": list(_PLATFORMS)},
                  "topic": {"type": "string", "maxLength": 120},
                  "keywords": {"type": "array", "maxItems": 20,
                               "items": {"type": "string",
                                         "minLength": 1,
                                         "maxLength": 40}},
                  "language": {"type": "string",
                               "enum": ["fr", "en"]},
                  "ai_operation": {"type": "string", "enum": [
                      "voice_translate", "script_generate",
                      "scenario_generate", "storyboard_generate",
                      "edit_from_prompt", "edit_from_script",
                      "motion_detect", "video_search",
                      "audio_search", "media_sort",
                      "video_summarize", "highlights_extract",
                      "shorts_create", "reels_create",
                      "tiktok_create", "face_detect",
                      "people_recognize", "emotion_detect",
                      "objects_detect", "actions_detect",
                      "background_remove", "rotoscope",
                      "object_remove", "generative_fill",
                      "background_replace", "video_upscale",
                      "video_generate_text",
                      "video_generate_image",
                      "video_generate_video",
                      "video_generate_complementary",
                      "video_extend", "image_generate",
                      "animation_generate",
                      "old_video_restore", "colorize_bw",
                      "ai_lipsync_create",
                      "audio_separate_voice_music",
                      "audio_separate_instruments",
                      "audio_extract_voice",
                      "audio_extract_music",
                      "audio_extract_sfx",
                      "speaker_diarize_local",
                      "captions_generate_local",
                      "captions_auto_local",
                      "ai_dubbing_create",
                      "face_candidates_local",
                      "objects_regions_local",
                      "actions_activity_local",
                      "generative_fill_local",
                      "audio_separate_sources",
                      "agent_captions_plan",
                      "agent_director_run", "agent_editor_run",
                      "agent_colorist_run",
                      "agent_sound_design_run",
                      "agent_verification_run",
                      "agents_orchestrate_run"]},
                  "agent_tasks": {
                      "type": "array", "maxItems": 32,
                      "items": {
                          "type": "object",
                          "properties": {
                              "task_id": _ID,
                              "role": {"type": "string", "enum": [
                                  "director", "editor", "colorist",
                                  "sound", "captions",
                                  "verification"]},
                              "depends_on": {
                                  "type": "array", "maxItems": 32,
                                  "items": _ID},
                              "summary_fr": {"type": "string",
                                             "maxLength": 300}},
                          "required": ["task_id", "role"],
                          "additionalProperties": False}},
                  "agent_approval_mode": {
                      "type": "string",
                      "enum": ["single", "per_task"],
                      "default": "single"},
                  "approved_agent_task_ids": {
                      "type": "array", "maxItems": 32,
                      "items": _ID},
                  "asset_id": _ID,
                  "asset_ids": {"type": "array", "maxItems": 50,
                                "items": _ID},
                  "text": {"type": "string", "maxLength": 20000},
                  "duration_s": {"type": "number", "minimum": 0.5,
                                 "maximum": 3600},
                  "style": {"type": "string", "enum": [
                      "rapide", "calme", "dynamique",
                      "documentaire", "neutre"]},
                  "genre": {"type": "string", "enum": [
                      "drame", "comedie", "documentaire", "action",
                      "educatif"]},
                  "source_language": {"type": "string",
                                      "enum": ["fr", "en"]},
                  "target_language": {"type": "string",
                                      "enum": ["fr", "en"]},
                  "preserve_voice": {"type": "boolean"},
                  "limit": {"type": "integer", "minimum": 1,
                            "maximum": 50},
                  "start_s": {"type": "number", "minimum": 0,
                              "maximum": 86400},
                  "end_s": {"type": "number", "minimum": 0,
                            "maximum": 86400},
                  "width": {"type": "integer", "minimum": 144,
                            "maximum": 1080},
                  "height": {"type": "integer", "minimum": 256,
                             "maximum": 1920},
                  "threshold": {"type": "number", "minimum": 0.01,
                                "maximum": 0.95},
                  "key_color": {"type": "string",
                                "pattern": r"^#[0-9A-Fa-f]{6}$"},
                  "background_color": {
                      "type": "string",
                      "pattern": r"^#[0-9A-Fa-f]{6}$"},
                  "box_x": {"type": "integer", "minimum": 0,
                            "maximum": 7680},
                  "box_y": {"type": "integer", "minimum": 0,
                            "maximum": 4320},
                  "box_w": {"type": "integer", "minimum": 1,
                            "maximum": 7680},
                  "box_h": {"type": "integer", "minimum": 1,
                            "maximum": 4320},
                  "scale_factor": {"type": "number",
                                   "minimum": 1.1,
                                   "maximum": 4.0},
                  **_ACTION_PROPS},
                 ["project_id", "platform", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "metadata": {"type": "object"}}),
          scope=WRITE),
    _spec("captions_generate",
          "Transcrit un asset audio/vidéo du projet en captions "
          "(faster-whisper local, moteur engines/captions) : artefact "
          "JSON du bundle (spans + QA), rien n'est appliqué à la "
          "timeline. Wave42 task : transcribe (557), "
          "speech_recognize (559), captions_generate (569, défaut) "
          "ou captions_auto (570), même moteur séparé, résultat et "
          "artefact portent task/matrice_id/transcript. Exige le "
          "provisionnement hôte "
          "YOURCUT_CAPTIONS_PYTHON (venv faster-whisper) et poids "
          "locaux (YOURCUT_CAPTIONS_MODEL_DIR) : sans lui, refus "
          "engine_unavailable non promouvable avant toute "
          "approbation, rien n'est "
          "téléchargé. Modes lot wave50-15 (613/616/621/622, "
          "sans cloud) : mode=hesitations|repetitions analyse les "
          "words horodatés fournis ; mode=transcript_edit coupe "
          "les mots remove_word_indexes (+ hésitations/répétitions "
          "si demandés) ; mode=auto_edit coupe les silences "
          "mesurés (+ mots si fournis). Ces modes publient un "
          "artefact JSON avec plan_operations clip.add/"
          "caption.set à soumettre à plan_preview, rien appliqué. "
          "Lot wave41 (421) : script_asset_id optionnel = asset "
          "texte du script exact aligné sur les timestamps mot. "
          "Lot wave2-z06 : mode=text_sync_voice + script_text = "
          "fallback local enveloppe d'énergie WAV (asset audio "
          "WAV), mots + SRT mesurés, sans faster-whisper. "
          "Lot wave6 transcription (557/559/560/569/570/663/608/"
          "1305) : mode=supplied_transcript + transcript_segments "
          "fournis (start_ms/end_ms/text/speaker) = pipeline "
          "complet sans moteur ASR (aucun présent mesuré, rien "
          "installé/cloud) : transcript normalisé automatic=false, "
          "locuteurs agrégés sans biométrie (560), cues découpées "
          "SRT+VTT+QA (569/570), plan agent (663), doublage "
          "dictionnaire FR->EN + flite par segment si "
          "dubbing_target_language=en ou task=ai_dubbing (608), "
          "fournisseurs mesurés transcription_provider (1305 : "
          "supplied seul disponible, faster_whisper_local/"
          "whisper_cpp/vosk_local/external_byok refusés typés "
          "avant approbation si non provisionnés, aucune clé en "
          "paramètre). task étendue : speaker_identify, "
          "agent_captions, ai_dubbing, provider_integration "
          "(supplied_transcript seulement ; mode=captions "
          "automatique reste engine_unavailable non promu). "
          "matrix_promotable=false pour les 8 IDs."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "task": {"type": "string", "enum": [
                      "transcribe", "speech_recognize",
                      "speaker_identify", "captions_generate",
                      "captions_auto", "agent_captions",
                      "ai_dubbing", "provider_integration"]},
                  "script_asset_id": _ID,
                  "mode": {"type": "string", "enum": [
                      "captions", "auto_edit", "transcript_edit",
                      "hesitations", "repetitions",
                      "text_sync_voice", "supplied_transcript"]},
                  "transcription_provider": {
                      "type": "string", "enum": [
                          "supplied", "faster_whisper_local",
                          "whisper_cpp", "vosk_local",
                          "external_byok"]},
                  "transcript_segments": {
                      "type": "array", "maxItems": 2000,
                      "items": {"type": "object",
                                "properties": {
                                    "start_ms": {
                                        "type": "integer",
                                        "minimum": 0},
                                    "end_ms": {
                                        "type": "integer",
                                        "minimum": 1},
                                    "text": {"type": "string",
                                             "minLength": 1,
                                             "maxLength": 2000},
                                    "speaker": {
                                        "type": "string",
                                        "maxLength": 64}},
                                "required": ["start_ms", "end_ms",
                                             "text"],
                                "additionalProperties": False}},
                  "include_speaker_labels": {"type": "boolean"},
                  "max_chars_per_cue": {"type": "integer",
                                        "minimum": 20,
                                        "maximum": 120},
                  "dubbing_target_language": {
                      "type": "string", "enum": ["en"]},
                  "script_text": {"type": "string",
                                  "maxLength": 50000},
                  "words": {"type": "array", "maxItems": 5000,
                            "items": {"type": "object",
                                      "properties": {
                                          "word": {"type": "string",
                                                   "minLength": 1,
                                                   "maxLength": 80},
                                          "start_ms": {"type": "integer",
                                                       "minimum": 0},
                                          "end_ms": {"type": "integer",
                                                     "minimum": 1}},
                                      "required": ["word", "start_ms",
                                                   "end_ms"],
                                      "additionalProperties": False}},
                  "remove_word_indexes": {
                      "type": "array", "maxItems": 5000,
                      "items": {"type": "integer", "minimum": 0}},
                  "remove_hesitations": {"type": "boolean"},
                  "remove_repetitions": {"type": "boolean"},
                  "pause_threshold_ms": {"type": "integer",
                                         "minimum": 100,
                                         "maximum": 10000},
                  "track_id": _ID,
                  "noise_db": _NUM(-90, 0),
                  "min_silence_s": _NUM(0.05, 60),
                  "language": {"type": "string",
                               "pattern": r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$"},
                  "model": {"type": "string", "enum": [
                      "tiny", "base", "small", "medium", "large-v3"]},
                  "width": _DIM, "height": _DIM,
                  "fps": {"type": "integer", "minimum": 1,
                          "maximum": 240},
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "caption_count": {"type": "integer"},
                   "captions": {"type": "array"}}),
          scope=WRITE),
    _spec("voice_synthesize",
          "Synthétise une voix Kokoro prédéfinie du catalogue fermé "
          "(ff_siwis fr, af_heart/am_michael/am_adam en ; aucun "
          "clonage), WAV publié dans le bundle. Exige le "
          "provisionnement hôte YOURCUT_KOKORO_PYTHON + "
          "YOURCUT_KOKORO_MODEL_DIR (poids de l'utilisateur) : sans "
          "lui, refus engine_unavailable avant toute approbation. "
          "Lot wave50-15 (604/605) : engine=local_formant = voix "
          "formant locale ffmpeg/libflite (kal/kal16/awb/rms/slt, "
          "anglais seulement, aucun cloud) ; purpose=narration "
          "ajoute divulgation voix IA + segments ; "
          "engine=clone_authorized (606) exige "
          "reference_asset_id + voice_profile_id ; wave6 avec "
          "consent_asset_id (+source_asset_id) = porte "
          "d'autorisation liée au hash + mesure F0/spectrale, "
          "aucun audio cloné sans consentement signé vérifié "
          "par l'hôte et runner Pocket (absents : non promu). "
          "Sans consent_asset_id, refus honnête. task=ai_dubbing (608) : "
          "refus typé engine_unavailable, chaîne de doublage "
          "absente." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "task": {"type": "string", "enum": [
                      "synthesize", "ai_dubbing"]},
                  "asset_id": _ID,
                  "target_language": {"type": "string",
                                      "pattern":
                                      r"^[a-z]{2}(-[A-Z]{2})?$"},
                  "text": {"type": "string", "minLength": 1,
                           "maxLength": 10000},
                  "voice_id": {"type": "string", "enum": [
                      "ff_siwis", "af_heart", "am_michael",
                      "am_adam", "kal", "kal16", "awb", "rms",
                      "slt"]},
                  "engine": {"type": "string", "enum": [
                      "kokoro", "local_formant",
                      "clone_authorized"]},
                  "purpose": {"type": "string", "enum": [
                      "voice", "narration"]},
                  "reference_asset_id": _ID,
                  "voice_profile_id": _ID,
                  "consent_asset_id": _ID,
                  "source_asset_id": _ID,
                  "language": {"type": "string",
                               "pattern": r"^[a-z]{2}(-[A-Z]{2})?$"},
                  "speed": _NUM(0.5, 2),
                  **_ACTION_PROPS},
                 ["project_id", "text", "voice_id", "language",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),

    _spec("clip_speed_set",
          "Pose la vitesse constante rationnelle exacte d'un clip "
          "(opération clip.set_speed : speed_num/speed_den réduits, "
          "ratio borné [1/8, 8] ; durée timeline inchangée, span "
          "source consommé = duration_ms × vitesse, appliqué au "
          "rendu local setpts/atempo). Exige un plan approuvé par "
          "l'utilisateur (plan_preview avec l'opération "
          "clip.set_speed exacte, approbation hors MCP), puis "
          "plan_id/plan_hash/expected_revision/idempotency_key.",
          _input({"project_id": _ID, "clip_id": _ID,
                  "speed_num": _SPEED_PART, "speed_den": _SPEED_PART,
                  **_PLAN_PROPS},
                 ["project_id", "clip_id", "speed_num", "speed_den",
                  *_PLAN_REQUIRED]),
          _output({"project_id": _ID,
                   "result_revision": {"type": "integer"}}),
          scope=WRITE),
    _spec("text_update",
          "Crée/modifie (action=set : track_id, start_ms, end_ms, "
          "text, template_id/position/reveal word_by_word|pop "
          "optionnels en enums fermés, reveal_frames/opacity/pop_* "
          "bornés comme l'opération core) ou "
          "style borné vague 26 (letter_spacing_px 0..40, "
          "text_align left|center|right, text_color "
          "white|royal_blue|yellow|red|black, stroke_width_px/"
          "shadow_depth_px 0..12, glow_strength 0..1, rendu ASS "
          "par titre, aucune couleur libre), police/taille/"
          "graisse vague 27 (font_family sans|serif|mono, "
          "font_size_px 12..160, font_weight normal|bold, "
          "rendu ASS par titre), espacement des lignes/"
          "dégradé/reflet vague 28 (line_spacing_px 0..80, "
          "text_gradient off|royal_violet|sunset|gold, "
          "reflection_strength 0..1, rendu ASS ; non combinés "
          "au sélecteur mot par mot) ou "
          "retire (action=remove) un titre/texte à l'écran "
          "(opérations core text.set/text.remove, section texts du "
          "bundle ; chevauchement sur la même piste refusé). Exige "
          "un plan approuvé par l'utilisateur (plan_preview avec "
          "l'opération text.set/text.remove exacte, approbation hors "
          "MCP), puis plan_id/plan_hash/expected_revision/"
          "idempotency_key. Rendu local : titre incrusté "
          "(title_render, style fermé du template). Lot wave32 : "
          "translate_from/translate_to fr|en = traduction des "
          "titres par dictionnaire local fermé (424, aucun "
          "cloud, inconnu conservé/compté), spellcheck_mode "
          "report|fix (425), language fr|en.",
          _input({"project_id": _ID,
                  "action": {"type": "string",
                             "enum": ["set", "remove"]},
                  "text_id": _ID, "track_id": _ID,
                  "start_ms": {"type": "integer", "minimum": 0,
                               "maximum": 24 * 3600 * 1000},
                  "end_ms": {"type": "integer", "minimum": 0,
                             "maximum": 24 * 3600 * 1000},
                  "text": {"type": "string", "minLength": 1,
                           "maxLength": 500},
                  "template_id": {"type": "string", "enum": [
                      "title-royal-center", "title-royal-chapter",
                      "lower-third-royal-glass",
                      "lower-third-royal-pill", "outro-royal-cta",
                      "outro-royal-credits"]},
                  "position": {"type": "string", "enum": [
                      "center", "lower_third", "top"]},
                  # Vague 9 : reveal core branché au schéma
                  # (avant : refusé argument non autorisé alors que
                  # plan_preview/text.set l'acceptait).
                  "reveal": {"type": "string", "enum": [
                      "word_by_word", "pop"]},
                  "reveal_frames": {"type": "integer",
                                    "minimum": 1, "maximum": 120},
                  "opacity": _NUM(0, 1),
                  "pop_frames": {"type": "integer",
                                 "minimum": 1, "maximum": 120},
                  "pop_scale": _NUM(0.1, 2),
                  "pop_overshoot": _NUM(0, 0.5),
                  "pop_easing": {"type": "string", "enum": [
                      "linear", "ease_in", "ease_out",
                      "ease_in_out"]},
                  "letter_spacing_px": {"type": "integer",
                                        "minimum": 0,
                                        "maximum": 40},
                  "text_align": {"type": "string", "enum": [
                      "left", "center", "right"]},
                  "text_color": {"type": "string", "enum": [
                      "white", "royal_blue", "yellow", "red",
                      "black"]},
                  "stroke_width_px": {"type": "integer",
                                      "minimum": 0,
                                      "maximum": 12},
                  "shadow_depth_px": {"type": "integer",
                                      "minimum": 0,
                                      "maximum": 12},
                  "glow_strength": _NUM(0, 1),
                  "font_family": {"type": "string", "enum": [
                      "sans", "serif", "mono"]},
                  "font_size_px": {"type": "integer",
                                   "minimum": 12,
                                   "maximum": 160},
                  "font_weight": {"type": "string", "enum": [
                      "normal", "bold"]},
                  "line_spacing_px": {"type": "integer",
                                      "minimum": 0,
                                      "maximum": 80},
                  "text_gradient": {"type": "string", "enum": [
                      "off", "royal_violet", "sunset", "gold"]},
                  "reflection_strength": _NUM(0, 1),
                  "language": {"type": "string",
                               "enum": ["en", "fr"]},
                  "translate_from": {"type": "string",
                                     "enum": ["en", "fr"]},
                  "translate_to": {"type": "string",
                                   "enum": ["en", "fr"]},
                  "spellcheck_mode": {"type": "string",
                                      "enum": ["fix", "report"]},
                  **_PLAN_PROPS},
                 ["project_id", "action", "text_id", *_PLAN_REQUIRED]),
          _output({"project_id": _ID,
                   "result_revision": {"type": "integer"}}),
          scope=WRITE),
    _spec("job_priority_set",
          "Pose la priorité d'un job local en file (queued) : entier "
          "-10..10, plus haut = exécuté plus tôt, FIFO à priorité "
          "égale, aucun vieillissement automatique. Réordonne "
          "réellement la file du serveur local et persiste avant "
          "retour (previous_priority + queue_position renvoyés). "
          "Job en cours/terminé : refus typé job_not_queued, rien "
          "n'est simulé. Scope write, sans approbation d'artefact "
          "comme job_cancel ; suivre avec job_status/job_list "
          "(priority + queue_position).",
          _input({"job_id": {"type": "string",
                             "pattern": r"^job_[0-9a-f]{24}$"},
                  "priority": {"type": "integer", "minimum": -10,
                               "maximum": 10}},
                 ["job_id", "priority"]),
          _output({"job_id": {"type": "string"},
                   "status": {"type": "string"},
                   "priority": {"type": "integer"},
                   "previous_priority": {"type": "integer"},
                   "queue_position": {"type": ["integer", "null"]},
                   "queued_total": {"type": "integer"}}),
          scope=WRITE),
    # -- publication P1-10 A : paquet local + refus sans connecteur --
    _spec("publish_metric_get",
          "Métriques plateforme d'une publication distante "
          "(remote_id du journal). Sans connecteur plateforme "
          "injecté côté hôte dans ce serveur local : refus typé "
          "connector_unavailable, aucune métrique inventée, aucun "
          "compte contacté.",
          _input({"project_id": _ID,
                  "platform": {"type": "string",
                               "enum": list(_PLATFORMS)},
                  "account_id": _ID,
                  "remote_id": {"type": "string", "minLength": 1,
                                "maxLength": 256}},
                 ["project_id", "platform", "account_id",
                  "remote_id"]),
          _output({"project_id": _ID,
                   "metrics": {"type": "object"}})),
    _spec("publish_create",
          "Prépare un PAQUET LOCAL de publication (décision P1-10 A) : "
          "ZIP approuvé signé renforcé contenant la vidéo rendue "
          "(artifact_id, hash revérifié), metadata.json exact "
          "(plateforme/compte/titre/description/hashtags/visibilité/"
          "preset), manifest.json (plan_hash + sha256) et miniature "
          "optionnelle (thumbnail_artifact_id). NE PUBLIE RIEN : "
          "aucun connecteur plateforme n'est branché dans ce serveur "
          "local, aucun envoi réseau, statut package_prepared avec "
          "published=false ; l'utilisateur téléverse manuellement. "
          "L'envoi direct exigera connecteur hôte + step-up en ligne "
          "(yourcut.publish.approve, fermé hors-ligne). Wave6 "
          "publication 891-900 : paquet par plateforme (youtube, "
          "youtube_shorts, tiktok, instagram, instagram_reels, "
          "facebook, facebook_reels, x, linkedin, vimeo, twitch, "
          "other) avec preset dédié, format/dimensions/codecs/fps/"
          "durée mesurés ffprobe et métadonnées validés avant "
          "approbation (package_validation figé au paquet) ; "
          "refus typé si hors paquet, aucun recadrage silencieux."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  # Vague 9 : render_create rend render_<hex>,
                  # les autres artefacts art_<hex> ; les deux sont
                  # des vidéos rendues publiables en paquet local.
                  "artifact_id": {"type": "string",
                                  "pattern":
                                  r"^(art|render)_[0-9a-f]{24}$"},
                  "thumbnail_artifact_id": {
                      "type": "string",
                      "pattern": r"^art_[0-9a-f]{24}$"},
                  "platform": {"type": "string",
                               "enum": list(_PLATFORMS)},
                  # Lot wave3-lot11 : 900 autres plateformes
                  # (platform_label), 903 chaîne déclarée,
                  # 913 programmation locale (schedule_at,
                  # futur + fuseau, aucun envoi automatique).
                  "platform_label": {"type": "string",
                                     "minLength": 1,
                                     "maxLength": 64},
                  "account_id": _ID,
                  "channel_id": _ID,
                  "channel_label": {"type": "string",
                                    "minLength": 1,
                                    "maxLength": 80},
                  "schedule_at": {"type": "string",
                                  "minLength": 1,
                                  "maxLength": 64},
                  "title": {"type": "string", "minLength": 1,
                            "maxLength": 2200},
                  "description": {"type": "string",
                                  "maxLength": 5000},
                  "hashtags": {"type": "array", "maxItems": 30,
                               "items": {"type": "string",
                                         "minLength": 1,
                                         "maxLength": 60}},
                  "visibility": {"type": "string", "enum": [
                      "private", "unlisted", "public"]},
                  "preset_id": _ID,
                  **_ACTION_PROPS},
                 ["project_id", "artifact_id", "platform",
                  "account_id", "title", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "status": {"type": "string"},
                   "published": {"type": "boolean"},
                   "artifact": {"type": "object"},
                   "plan_hash": {"type": "string"},
                   "metadata": {"type": "object"}}),
          scope=WRITE),
    _spec("publish_update",
          "Modifierait les métadonnées d'une publication distante "
          "via un connecteur plateforme hôte + approbation step-up "
          "en ligne. Les deux sont absents de ce serveur local : "
          "refus typé connector_unavailable avant toute "
          "approbation, rien n'est modifié (le paquet local se "
          "reprépare avec publish_create).",
          _input({"project_id": _ID,
                  "platform": {"type": "string",
                               "enum": list(_PLATFORMS)},
                  "account_id": _ID,
                  "remote_id": {"type": "string", "minLength": 1,
                                "maxLength": 256},
                  "title": {"type": "string", "minLength": 1,
                            "maxLength": 200},
                  "description": {"type": "string",
                                  "maxLength": 5000},
                  "hashtags": {"type": "array", "maxItems": 30,
                               "items": {"type": "string",
                                         "minLength": 1,
                                         "maxLength": 60}},
                  "visibility": {"type": "string", "enum": [
                      "private", "unlisted", "public"]},
                  **_ACTION_PROPS},
                 ["project_id", "platform", "account_id",
                  "remote_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "status": {"type": "string"}}),
          scope=WRITE),
    _spec("publish_cancel",
          "Annulerait une publication distante via un connecteur "
          "plateforme hôte + approbation step-up en ligne. Les deux "
          "sont absents de ce serveur local : refus typé "
          "connector_unavailable avant toute approbation, rien "
          "n'est annulé à distance.",
          _input({"project_id": _ID,
                  "platform": {"type": "string",
                               "enum": list(_PLATFORMS)},
                  "account_id": _ID,
                  "remote_id": {"type": "string", "minLength": 1,
                                "maxLength": 256},
                  **_ACTION_PROPS},
                 ["project_id", "platform", "account_id",
                  "remote_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "status": {"type": "string"}}),
          scope=WRITE, destructive=True),
    _spec("music_analyze",
          "Analyse complète d'une musique pour IA, JSON compact "
          "économe en tokens : BPM, grille beats/downbeats, drop, "
          "accents, sections, énergie, waveform, loudness, "
          "puissance par beat/accent, band_power_top (parts "
          "d'énergie 6 bandes 20-10500 Hz + type kick/snare/hat/"
          "accent + conf, aligné accent_power_top), "
          "recommandations "
          "cuts/shakes (plus puissants seulement)/velocity/"
          "texte centre "
          "translucide et sfx large bande déjà présents dans le "
          "mix ([t,force,type,conf,dur_s], impact/boom/pop/"
          "whoosh/riser, distincts des beats, cuts inchangés ; "
          "sfx=false pour couper). Musique jamais modifiée ni "
          "envoyée. "
          "Exactement un de file (confiné racine) ou "
          "project_id+asset_id.",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "project_id": _ID, "asset_id": _ID,
                  "start_s": _NUM(0, 3600),
                  "duration_s": _NUM(0.5, 600),
                  "fps": _FPS,
                  "detail": {"type": "string",
                             "enum": ["compact", "full"]},
                  "max_accents": {"type": "integer", "minimum": 1,
                                  "maximum": 300},
                  "sfx": {"type": "boolean"},
                  "max_sfx": {"type": "integer", "minimum": 1,
                              "maximum": 100},
                  "max_shakes": {"type": "integer", "minimum": 0,
                                 "maximum": 100}},
                 [], any_of=_ANYOF_SOURCE_EXACTEMENT_UNE),
          _output({"schema": {"type": "string"},
                   "dur_s": {"type": "number"},
                   "bpm": {"type": "number"},
                   "bpm_conf": {"type": "number"},
                   "beats": {"type": "array"},
                   "downbeats": {"type": "array"},
                   "accents": {"type": "array"},
                   "beat_power": {"type": "array"},
                   "accent_power_top": {"type": "array"},
                   "band_power_top": {"type": "array"},
                   "band_legend": {"type": "string"},
                   "sfx": {"type": "array"},
                   "grid": {"type": "object"},
                   "loud": {"type": "object"},
                   "drop": {"type": ["object", "null"]},
                   "sections": {"type": "array"},
                   "rec": {"type": "object"},
                   "warn": {"type": "array"}})),
    _spec("qa_sync",
          "QA sync P0-3 : cuts planifiés vs grille beats (music_offset_s "
          "= temps musique à 0 timeline, demi-beats optionnels) et vs "
          "cuts réels détectés dans le rendu (render_file confiné "
          "racine, détection de scènes appariée au plus proche). "
          "Écarts ms/frames max/moyenne, verdict ±1 frame "
          "(tolerance_frames), détections extra rapportées. "
          "beats_s et/ou render_file requis. av_sync=true "
          "(render_file requis) : détection des erreurs de "
          "synchronisation A/V — offset médian audio-image et "
          "dérive ms/min mesurés (cuts vidéo vs débuts de sons), "
          "av_tolerance_ms borné 1..2000 (défaut 80).",
          _input({"planned_cuts_s": {"type": "array", "minItems": 1,
                                     "maxItems": 2000,
                                     "items": _NUM(0, 86400)},
                  "beats_s": {"type": "array", "minItems": 1,
                              "maxItems": 10000,
                              "items": _NUM(0, 86400)},
                  "render_file": {"type": "string", "minLength": 1,
                                  "maxLength": 512},
                  "fps": _FPS,
                  "music_offset_s": _NUM(-3600, 3600),
                  "include_half_beats": {"type": "boolean"},
                  "tolerance_frames": _NUM(0, 30),
                  "match_window_ms": _NUM(1, 5000),
                  "scene_threshold": _NUM(0.01, 0.99),
                  "crop_center_square": {"type": "boolean"},
                  "av_sync": {"type": "boolean"},
                  "av_tolerance_ms": _NUM(1, 2000)},
                 ["planned_cuts_s"]),
          _output({"schema": {"type": "string"},
                   "status": {"enum": ["pass", "warn", "fail"]},
                   "fps": {"type": "number"},
                   "planned_vs_beats": {"type": "object"},
                   "planned_vs_render": {"type": "object"},
                   "av_sync": {"type": "object"},
                   "warnings": {"type": "array"}})),
    _spec("qa_freeze_check",
          "freezedetect direct sur un fichier rendu confiné racine : "
          "intervalles gelés (noise_db, min_duration_s), statut "
          "pass si aucun gel. crop_center_square ignore letterbox.",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "noise_db": _NUM(-90, 0),
                  "min_duration_s": _NUM(0.05, 60),
                  "crop_center_square": {"type": "boolean"}},
                 ["file"]),
          _output({"schema": {"type": "string"},
                   "status": {"enum": ["pass", "warn"]},
                   "freeze_intervals": {"type": "array"},
                   "freeze_count": {"type": "integer"}})),
    _spec("qa_contact_sheet_generate",
          "Planche-contact d'un fichier rendu confiné racine "
          "(vignettes horodatées, plafond 60) pour prouver un edit "
          "sans sortir de YourCut. Artefact écrit dans le cache QA "
          "local .yourcut-qa/ seulement : aucun projet modifié, "
          "référence id + sha256, unverified obligatoire.",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "interval_s": _NUM(0.05, 3600),
                  "max_tiles": {"type": "integer", "minimum": 1,
                                "maximum": 60},
                  "columns": {"type": "integer", "minimum": 1,
                              "maximum": 12},
                  "tile_width": {"type": "integer", "minimum": 60,
                                 "maximum": 1080}},
                 ["file"]),
          _output({"schema": {"type": "string"},
                   "kind": {"type": "string"},
                   "sheet": {"type": "object"},
                   "tile_count": {"type": "integer"},
                   "timestamps_s": {"type": "array"}})),
    _spec("asset_scene_list",
          "Scènes et meilleurs segments animés d'un asset vidéo "
          "pour montage IA, JSON compact : cuts, durée, mouvement, "
          "freeze, texte/UI suspect, popup de fin exclu avec raison, "
          "meilleurs segments source_in/out classés par score. "
          "Source jamais modifiée ni envoyée. Exactement un de file "
          "(confiné racine) ou project_id+asset_id.",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "project_id": _ID, "asset_id": _ID,
                  "start_s": _NUM(0, 3600),
                  "duration_s": _NUM(0.5, 600),
                  "sample_fps": _NUM(2, 30),
                  "threshold": _NUM(0.05, 0.95),
                  "min_scene_len_s": _NUM(0.1, 10),
                  "min_usable_s": _NUM(0.1, 30),
                  "target_segment_s": _NUM(0.2, 30),
                  "ui_safety_s": _NUM(0, 5),
                  "include_ui_truncated": {"type": "boolean"},
                  "max_segments": {"type": "integer", "minimum": 1,
                                   "maximum": 300}},
                 [], any_of=_ANYOF_SOURCE_EXACTEMENT_UNE),
          _output({"schema": {"type": "string"},
                   "counts": {"type": "object"},
                   "scenes": {"type": "array"},
                   "best_segments": {"type": "array"},
                   "excluded": {"type": "array"}})),
    # -- Texte (vague 2, hors cœur texte) : lecture dédiée des titres.
    # Cœur unique choisi par l'intégrateur : filmcraft_text_ops
    # (validation par le parseur de rendu title_render) ; le cœur
    # text_caption_tools (agent 08) n'est pas branché pour ces noms.
    _spec("text_list",
          "Titres à l'écran du projet (section texts du bundle), "
          "lecture typée validée par le parseur de rendu "
          "(title_render) : id, piste, start/end ms, texte, position, "
          "template, reveal. Filtres track_id/position, pagination "
          "limit/truncated. Liste vide = total 0 honnête. Écriture "
          "par text_update (plan approuvé).",
          _input({"project_id": _ID, "track_id": _ID,
                  "position": {"type": "string",
                               "enum": ["center", "lower_third",
                                        "top"]},
                  "limit": _LIMIT},
                 ["project_id"]),
          _output({"project_id": _ID, "texts": {"type": "array"},
                   "total": {"type": "integer"},
                   "limit": {"type": "integer"},
                   "truncated": {"type": "boolean"}})),
    _spec("text_get",
          "Un titre à l'écran par text_id (même lecture typée "
          "validée rendu que text_list) ; absent = text_not_found "
          "typé, jamais un null muet.",
          _input({"project_id": _ID, "text_id": _ID},
                 ["project_id", "text_id"]),
          _output({"project_id": _ID, "text": {"type": "object"}})),
    # -- Multicam (L16, hors cœur multicam) : sync forme d'onde +
    # timeline aplatie bundle natif (pas le moteur FilmCraft,
    # aucun pont asset->ItemId : dit dans la description).
    _spec("multicam_create",
          "Crée une timeline multicam synchronisée depuis 2 à 9 "
          "assets vidéo du projet (angle 0 = référence) : "
          "method=audio mesure l'offset de chaque angle par "
          "corrélation d'enveloppe RMS du son commun (mesurée "
          "sur les 120 premières secondes, décalage ±30 s max, "
          "précision ±25 ms, score de fiabilité renvoyé, sync "
          "non fiable = "
          "refus typé), method=in suppose les angles déjà "
          "alignés au début. cuts=[{angle, at_ms}] pose les "
          "changements d'angle (first_angle au départ) ; le "
          "résultat est une NOUVELLE timeline aplatie V1 "
          "rendable par render_create (source_in synchronisés), "
          "structure conservée et relisible par multicam_get. "
          "audio_mode=switch : le son suit l'angle actif ; "
          "camera1 : son continu de l'angle 0 (V1 à -60 dB, "
          "borne du modèle, pas un silence exact). Ce n'est pas "
          "une structure multicam FilmCraft : coupes figées à "
          "la création, refaire l'appel pour changer d'angles. "
          "Approbation renforcée signée par approval_request_id "
          ": premier appel = demande déposée avec les "
          "paramètres exacts (sync déjà mesurée, refus avant "
          "demande si non fiable), réappel après approbation "
          "humaine hors MCP = exécution unique, révision +1.",
          _input({"project_id": _ID,
                  "asset_ids": {"type": "array", "minItems": 2,
                                "maxItems": 9, "items": _ID},
                  "method": {"type": "string",
                             "enum": ["audio", "in"]},
                  "name": {"type": "string", "minLength": 1,
                           "maxLength": 200},
                  "first_angle": {"type": "integer",
                                  "minimum": 0, "maximum": 8},
                  "cuts": {"type": "array", "maxItems": 200,
                           "items": {
                               "type": "object",
                               "properties": {
                                   "angle": {"type": "integer",
                                             "minimum": 0,
                                             "maximum": 8},
                                   "at_ms": {"type": "integer",
                                             "minimum": 1,
                                             "maximum": 86400000}},
                               "required": ["angle", "at_ms"],
                               "additionalProperties": False}},
                  "duration_ms": {"type": "integer",
                                  "minimum": 1,
                                  "maximum": 86400000},
                  "audio_mode": {"type": "string",
                                 "enum": ["switch", "camera1"]},
                  **_ACTION_PROPS},
                 ["project_id", "asset_ids", *_ACTION_REQUIRED]),
          _output({"project_id": _ID, "timeline_id": _ID,
                   "result_revision": {"type": "integer"},
                   "clip_count": {"type": "integer"},
                   "multicam": {"type": "object"}}),
          scope=WRITE),
    _spec("multicam_get",
          "Relit la structure multicam d'une timeline créée par "
          "multicam_create : angles (asset, lag_ms mesuré, "
          "source_in_ms, score de sync, nom/visible/muet édités "
          "par timeline_sync_update multicam_angle_update), "
          "segments/coupes, durée, mode audio ; at_ms optionnel "
          "renvoie l'angle actif à cet instant ; grid=true "
          "(163) ajoute la grille de prévisualisation des angles "
          "visibles à at_ms (cellules ligne/colonne, instant "
          "source synchronisé, angle actif, angles masqués listés "
          "à part), columns 1..4. Timeline sans multicam = "
          "multicam_not_found typé.",
          _input({"project_id": _ID, "timeline_id": _ID,
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 86400000},
                  "grid": {"type": "boolean"},
                  "columns": {"type": "integer", "minimum": 1,
                              "maximum": 4}},
                 ["project_id", "timeline_id"]),
          _output({"project_id": _ID,
                   "multicam": {"type": "object"},
                   "active_angle": {"type": "integer"},
                   "grid": {"type": "object"}})),
    # -- SoundCraft DAW (2026-12-23, hors cœur audio) : édition pro
    # musique/son pour IA, moteur craft/soundcraft confiné au bundle.
    _spec("audio_session_get",
          "Session audio SoundCraft du projet (pistes, clips, "
          "inserts dont bypass relu, sends, pan par piste, tempo, "
          "marqueurs) ou exists=false. Relecture MIDI : "
          "midi_clip_id (id de clip instrument/midi retourné ici) "
          "ajoute midi_notes{clip_id,notes[],analysis}, "
          "include_time_ops=true ajoute time_ops (tempos, meters, "
          "selection). Lecture seule, session jamais modifiée.",
          _input({"project_id": _ID,
                  "midi_clip_id": {"type": "integer",
                                   "minimum": 1,
                                   "maximum": 1000000},
                  "include_time_ops": {"type": "boolean"}},
                 ["project_id"]),
          _output({"project_id": _ID, "exists": {"type": "boolean"},
                   "session": {"type": "object"},
                   "midi_notes": {"type": "object"},
                   "time_ops": {"type": "object"}})),
    _spec("audio_plugin_list",
          "Catalogue des 32 plugins built-in SoundCraft (EQ, "
          "compresseur, gate, de-esser, reverb, delay, chorus, "
          "saturator, pitch, instruments synthé/batterie/sampler) "
          "avec chaque paramètre id/min/max/défaut/unité ; alias "
          "documenté limiter = maximizer (brickwall). Lecture.",
          _input({}, []),
          _output({"engine": {"type": "string"},
                   "plugins": {"type": "array"},
                   "aliases": {"type": "object"},
                   "total": {"type": "integer"}})),
    _spec("audio_command_list",
          "Catalogue complet du moteur SoundCraft (524 commandes, "
          "lecture) + opérations typées exécutables via "
          "audio_session_update. Aucun id libre n'est exécutable.",
          _input({"query": {"type": "string", "maxLength": 128},
                  "limit": _LIMIT}, []),
          _output({"engine": {"type": "string"},
                   "engine_commands_total": {"type": "integer"},
                   "engine_commands": {"type": "array"},
                   "typed_operations": {"type": "array"}})),
    _spec("audio_session_create",
          "Crée la session DAW SoundCraft du projet (multipiste, "
          "sample_rate/bit_depth). replace=true recrée et perd la "
          "session actuelle." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "name": {"type": "string", "minLength": 1,
                           "maxLength": 128},
                  "sample_rate": {"type": "integer",
                                  "enum": [44100, 48000, 88200, 96000]},
                  "bit_depth": {"type": "integer",
                                "enum": [16, 24, 32]},
                  "replace": {"type": "boolean"},
                  **_ACTION_PROPS},
                 ["project_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "session": {"type": "object"}}),
          scope=WRITE),
    _spec("audio_session_update",
          "Édition pro musique/son SoundCraft : lot ordonné "
          "d'opérations typées appliqué en une approbation. kinds: "
          "track_create{track_kind audio|aux|master|midi|instrument|"
          "vca|folder,name,format,instrument}, track_mix{track_id,"
          "volume_db,pan|pan_left+pan_right,mute,solo} (pan = "
          "balance stéréo/panner mono, pan_left/pan_right = panners "
          "explicites par canal, exclusifs de pan), "
          "track_input{track_id,input}, "
          "bus_create{name,format}, clip_import{asset_id,track_id,"
          "at_s}, clip_gain{clip_id,gain_db}, fade_create{clip_id,"
          "side in|out,length_samples,shape}, insert_create{"
          "track_id,slot,plugin_id,params}, insert_update{track_id,"
          "slot,params}, insert_delete{track_id,slot}, send_create{"
          "track_id,slot,bus,level_db,pre_fader}, send_update{"
          "track_id,slot,level_db}, automation_set{track_id,param,"
          "at_samples,value}, tempo_set{bpm,at_s}, marker_create{"
          "name,at_s}, midi_clip_create{track_id,start_samples,"
          "length_samples}, midi_note_create{clip_id,pitch,"
          "start_ticks,length_ticks,velocity,channel}, "
          "process_apply{process normalize|reverse|invert|gain|"
          "duplicate|time_stretch|pitch_shift|varispeed|speed_ramp|"
          "signal_generator|<plugin_id>,clip_id,params}, undo, redo, "
          "strip_update{track_id,volume_db,trim_db,pan,pan_index,mute,"
          "solo,solo_safe,phase_invert,automation_mode} (pan sans "
          "pan_index = balance stéréo/panner mono comme track_mix ; "
          "pan_index = canal explicite), "
          "insert_bypass{track_id,slot,bypass}, insert_move{track_id,"
          "from_slot,to_slot}, send_delete{track_id,slot}, "
          "automation_write_range{track_id,lane,value,start_samples,"
          "end_samples}, automation_clear{track_id,lane,"
          "start_samples,end_samples}, automation_ducking, "
          "midi_notes_create{clip_id,"
          "notes[]}, midi_step_pattern_create, midi_note_edit, "
          "midi_notes_delete/move/velocity{clip_id,indices}, "
          "midi_quantize{clip_ids,grid|grid_ticks,strength,swing}, "
          "midi_transpose{clip_ids,semitones}, "
          "midi_velocity_change{clip_ids,set|add|scale|min+max}, "
          "midi_duration_change{clip_ids,set_ticks|add_ticks|scale|"
          "legato_gap_ticks}, midi_remove_duplicates{clip_ids}, "
          "midi_split_notes{clip_ids,pitch_from,pitch_to,action "
          "select|split}, instrument_set/"
          "instrument_param_set/instrument_transfer, sampler_load{"
          "track_id,asset_id}, sampler_clear, meter_set, "
          "key_change_create, midi_import{asset_id}, "
          "ducking_automation_create{track_id,voice_track_id,"
          "amount_db}, midi_export{track_ids?} (artefact .mid "
          "confiné publié dans le bundle, id+sha256 dans artifacts, "
          "jamais de chemin de l'appelant). "
          "Ids piste/clip = ceux retournés par audio_session_get / "
          "engine_commands, jamais devinés." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "operations": {
                      "type": "array", "minItems": 1, "maxItems": 200,
                      "items": {
                          "type": "object",
                          "properties": {
                              "kind": {"type": "string",
                                       "enum": ["track_create", "track_mix", "track_input", "bus_create", "clip_import", "clip_gain", "fade_create", "insert_create", "insert_update", "insert_delete", "send_create", "send_update", "automation_set", "tempo_set", "marker_create", "midi_clip_create", "midi_note_create", "process_apply", "undo", "redo", "strip_update", "insert_bypass", "insert_move", "send_delete", "automation_write_range", "automation_clear", "automation_ducking", "midi_notes_create", "midi_step_pattern_create", "midi_note_edit", "midi_notes_delete", "midi_notes_move", "midi_notes_velocity", "midi_quantize", "midi_transpose", "midi_velocity_change", "midi_duration_change", "midi_remove_duplicates", "midi_split_notes", "instrument_set", "instrument_param_set", "instrument_transfer", "sampler_load", "sampler_clear", "meter_set", "key_change_create", "midi_import", "ducking_automation_create", "midi_export"],
                                       "description": "Type "
                                       "d'opération SoundCraft "
                                       "(catalogue fermé ; paramètres "
                                       "de chaque kind dans la "
                                       "description de l'outil)."},
                              "track_kind": {"type": "string",
                                             "maxLength": 32},
                              "name": {"type": "string",
                                       "maxLength": 128},
                              "format": {"type": "string",
                                         "maxLength": 32},
                              "instrument": {"type": "string",
                                             "maxLength": 64},
                              "track_id": {"type": "integer"},
                              "clip_id": {"type": "integer"},
                              "asset_id": _ID,
                              "volume_db": _NUM(-144, 12),
                              "pan": _NUM(-1, 1),
                              "pan_left": _NUM(-1, 1),
                              "pan_right": _NUM(-1, 1),
                              "mute": {"type": "boolean"},
                              "solo": {"type": "boolean"},
                              "input": {"type": "string",
                                        "maxLength": 128},
                              "bus": {"type": "string",
                                      "maxLength": 128},
                              "at_s": _NUM(0, 86400),
                              "gain_db": _NUM(-60, 36),
                              "side": {"type": "string",
                                       "maxLength": 8},
                              "length_samples": {"type": "integer"},
                              "start_samples": {"type": "integer"},
                              "end_samples": {"type": "integer"},
                              "shape": {"type": "string",
                                        "maxLength": 32},
                              "slot": {"type": "integer",
                                       "minimum": 0, "maximum": 9},
                              "plugin_id": {"type": "string",
                                            "maxLength": 64},
                              "params": {"type": "object",
                                         "additionalProperties": True},
                              "level_db": _NUM(-144, 12),
                              "pre_fader": {"type": "boolean"},
                              "param": {"type": "string",
                                        "maxLength": 64},
                              "at_samples": {"type": "integer"},
                              "value": _NUM(-144, 1000),
                              "bpm": _NUM(20, 400),
                              "pitch": {"type": "integer",
                                        "minimum": 0, "maximum": 127},
                              "start_ticks": {"type": "integer"},
                              "length_ticks": {"type": "integer"},
                              "velocity": {"type": "integer",
                                           "minimum": 1,
                                           "maximum": 127},
                              "channel": {"type": "integer",
                                          "minimum": 0,
                                          "maximum": 15},
                              "process": {"type": "string",
                                          "maxLength": 64},
                              "notes": {"type": "array",
                                        "maxItems": 512,
                                        "items": {"type": "object",
                                                  "additionalProperties": True}},
                              "steps": {"type": "array",
                                        "maxItems": 1024},
                              "velocities": {"type": "array",
                                             "maxItems": 1024},
                              "indices": {"type": "array",
                                          "maxItems": 4096,
                                          "items": {"type": "integer"}},
                              "clip_ids": {"type": "array",
                                           "maxItems": 256,
                                           "items": {"type": "integer"}},
                              "track_ids": {"type": "array",
                                            "maxItems": 256,
                                            "items": {"type": "integer"}},
                              "index": {"type": "integer"},
                              "ticks": {"type": "integer"},
                              "semitones": _NUM(-48, 48),
                              "set": _NUM(-100000, 100000),
                              "add": _NUM(-100000, 100000),
                              "values": {"type": "array",
                                         "maxItems": 4096},
                              "grid": {"type": "string",
                                       "maxLength": 32},
                              "grid_ticks": {"type": "integer"},
                              "scale": _NUM(0, 10),
                              "set_ticks": {"type": "integer"},
                              "add_ticks": {"type": "integer"},
                              "pitch_from": {"type": "integer"},
                              "pitch_to": {"type": "integer"},
                              "instrument_id": {"type": "string",
                                                "maxLength": 64},
                              "to_track_id": {"type": "integer"},
                              "copy": {"type": "boolean"},
                              "numerator": {"type": "integer"},
                              "denominator": {"type": "integer"},
                              "key": {"type": "string",
                                      "maxLength": 16},
                              "voice_track_id": {"type": "integer"},
                              "amount_db": _NUM(0, 24),
                              "attack_ms": _NUM(0, 5000),
                              "release_ms": _NUM(0, 10000),
                              "merge_gap_ms": _NUM(0, 10000),
                              "trim_db": _NUM(-24, 24),
                              "pan_index": {"type": "integer",
                                            "minimum": 0, "maximum": 1},
                              "solo_safe": {"type": "boolean"},
                              "phase_invert": {"type": "boolean"},
                              "automation_mode": {"type": "string",
                                                  "maxLength": 16},
                              "bypass": {"type": "boolean"},
                              "from_slot": {"type": "integer",
                                            "minimum": 0, "maximum": 9},
                              "to_slot": {"type": "integer",
                                          "minimum": 0, "maximum": 9},
                              "lane": {"type": "string",
                                       "maxLength": 64},
                              "points": {"type": "array",
                                         "maxItems": 4096,
                                         "items": {"type": "object",
                                                   "additionalProperties": True}},
                              "step_ticks": {"type": "integer"},
                              "repeat": {"type": "integer"},
                              "strength": _NUM(0, 100),
                              "swing": _NUM(0, 100),
                              "min": {"type": "integer",
                                      "minimum": 1, "maximum": 127},
                              "max": {"type": "integer",
                                      "minimum": 1, "maximum": 127},
                              "legato_gap_ticks": {"type": "integer"},
                              "action": {"type": "string",
                                         "enum": ["select", "split"]},
                          },
                          "required": ["kind"],
                          "additionalProperties": False}},
                  **_ACTION_PROPS},
                 ["project_id", "operations", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "operations_applied": {"type": "integer"},
                   "engine_commands": {"type": "array"},
                   "session": {"type": "object"},
                   "artifacts": {"type": "array"},
                   "message_fr": {"type": "string"}}),
          scope=WRITE),
    _spec("audio_bounce_create",
          "Bounce SoundCraft du mix ou des stems (wav/aiff/flac/mp3 "
          "— mp3 vague 13 : bounce moteur wav transcodé ffmpeg "
          "libmp3lame 320 kbps, bit_depth sans effet déclaré, "
          "loudness_preset shorts-youtube|podcast|broadcast-ebu-r128 "
          "= -14 LUFS Shorts/YouTube ; preset/normalize refusés en "
          "stems et ensemble, plage start_s/end_s <= 4 h), artefacts "
          "confinés publiés dans le bundle (artifacts[].file_name = "
          "« <session> - <piste>.<ext> » en stems, un par piste), "
          "measurements avec "
          "LUFS/true-peak moteur et verdict qa "
          "(pass/warn/fail/silent/unmeasured, BS.1770 ; fichier "
          "produit re-mesuré avant publication : "
          "qa.remeasured_file, qa.remeasured[], qa.comparison "
          "moteur vs re-mesure en mix). Lot wave50-15 (602/603) : "
          "source_kind=music|sfx génère localement sans "
          "SoundCraft ni cloud (synthèse procédurale déterministe "
          "seedée, WAV mesuré publié dans le bundle) ; "
          "music_style calm|energetic|cinematic|lofi, sfx_type "
          "whoosh|pop|impact|riser|click|notification, "
          "duration_s/bpm/seed bornés. Lot wave2-z10 (802) : "
          "source_kind=spatial spatialise un asset audio/vidéo "
          "du bundle en WAV 5.1 local mesuré par canal "
          "(spatial_azimuth_deg/elevation_deg/distance_m, "
          "jamais étiqueté Atmos) ; source_kind=atmos = refus "
          "typé licence/moteur avant approbation."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "mode": {"type": "string",
                           "enum": ["mix", "stems"]},
                  "format": {"type": "string",
                             "enum": ["wav", "aiff", "flac", "mp3"]},
                  "bit_depth": {"type": "integer",
                                "enum": [16, 24, 32]},
                  "loudness_preset": {
                      "type": "string",
                      "enum": ["shorts-youtube", "podcast",
                               "broadcast-ebu-r128"]},
                  "normalize": {"type": "boolean"},
                  "start_s": _NUM(0, 86400),
                  "end_s": _NUM(0, 86400),
                  "source_kind": {"type": "string", "enum": [
                      "session", "music", "sfx", "spatial",
                      "atmos"]},
                  "asset_id": _ID,
                  "spatial_azimuth_deg": _NUM(-180, 180),
                  "spatial_elevation_deg": _NUM(-60, 60),
                  "spatial_distance_m": _NUM(0.5, 20),
                  "music_style": {"type": "string", "enum": [
                      "calm", "energetic", "cinematic", "lofi"]},
                  "sfx_type": {"type": "string", "enum": [
                      "whoosh", "pop", "impact", "riser", "click",
                      "notification",
                      # Lot wave50-34 (719 bibliothèque bruitages)
                      "rain", "wind", "thunder", "beep", "applause",
                      "heartbeat"]},
                  "duration_s": _NUM(0.1, 120),
                  "bpm": {"type": "integer", "minimum": 40,
                          "maximum": 200},
                  "seed": {"type": "integer", "minimum": 0,
                           "maximum": 999999999},
                  "handoff_target": {"type": "string",
                                     "enum": ["pro_tools",
                                              "logic_pro"],
                                     "description": "Lot 39 "
                                     "1298/1299 : package "
                                     "stems WAV + manifeste de "
                                     "session local."},
                  **_ACTION_PROPS},
                 ["project_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifacts": {"type": "array"},
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    # -- Proxies natifs bundle (L15, hors cœur proxy) : patron
    # asset_import, moteur FFmpeg JobKind.PROXY, pas FilmCraft.
    _spec("asset_proxy_status",
          "État des paliers média d'un asset du projet : mode de "
          "lecture actif (proxy|original|hires), source réellement "
          "servie en lecture (source_used + raison de repli), "
          "original (en ligne, hash revérifié sur disque, "
          "dimensions), proxy présent/périmé/en ligne, hires lié "
          "(asset haute résolution, en ligne/hash/dimensions), "
          "jamais de chemin. export_source = hires en ligne sinon "
          "original, jamais le proxy ; export_blocked_offline dit "
          "si l'original est absent. Lecture seule. Plan de proxy adaptatif (986 : preset recommandé selon la source), décision de lecture auto (988 drop_rate/frames_measured).",
          _input({"project_id": _ID, "asset_id": _ID,
                  "drop_rate": _NUM(0, 1),
                  "frames_measured": {"type": "integer",
                                      "minimum": 0,
                                      "maximum": 1000000}},
                 ["project_id", "asset_id"]),
          _output({"project_id": _ID, "asset_id": _ID,
                   "mode_actif": {"type": "string"},
                   "source_used": {"type": "string"},
                   "proxy": {"type": ["object", "null"]},
                   "original": {"type": "object"}})),
    _spec("asset_proxy_create",
          "Crée le proxy de lecture d'un asset vidéo du projet "
          "(presets adaptatifs fermés 986 : proxy-360p 640x360, "
          "proxy-540p 960x540, proxy-720p 1280x720 — voir le plan "
          "d'asset_proxy_status ; transcode FFmpeg "
          "synchrone borné après approbation, publié dans le "
          "bundle par hash, relu par asset_proxy_status). Asset "
          "non vidéo/hors ligne/hash divergent = refus typé avant "
          "approbation. Rejeu même source+preset = already_created "
          "sans re-transcode. N'active pas le mode proxy "
          "(asset_proxy_toggle) et ne change jamais l'export, "
          "toujours en pleine résolution originale."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "preset": {"type": "string",
                             "enum": ["proxy-360p", "proxy-540p",
                                      "proxy-720p"]},
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", *_ACTION_REQUIRED]),
          _output({"project_id": _ID, "asset_id": _ID,
                   "preset": {"type": "string"},
                   "already_created": {"type": "boolean"},
                   "proxy": {"type": "object"}}),
          scope=WRITE),
    _spec("asset_proxy_toggle",
          "Bascule le mode de lecture du projet entre proxy "
          "(basse résolution, proxy non périmé), original (pleine "
          "résolution) et hires (palier haute résolution lié par "
          "media_organize hires_asset_id, repli original par asset "
          "sans hires en ligne). Bascule projet, pas par clip ; "
          "aucun fichier supprimé ; mode=proxy sans proxy "
          "utilisable = refus proxy_missing/proxy_stale, "
          "mode=hires sans hires en ligne = refus "
          "hires_missing/hires_offline. L'export part du hires ou "
          "de l'original, jamais du proxy, et auto (988 : "
          "réduction automatique de qualité selon "
          "drop_rate/frames_measured, résolu à l'écriture)."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "mode": {"type": "string",
                           "enum": ["proxy", "original", "hires",
                               "auto"]},
                  "drop_rate": _NUM(0, 1),
                  "frames_measured": {"type": "integer",
                                      "minimum": 0,
                                      "maximum": 1000000},
                  **_ACTION_PROPS},
                 ["project_id", "mode", *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "mode_actif": {"type": "string"},
                   "mode_precedent": {"type": "string"}}),
          scope=WRITE),
]


_SPEC_BY_NAME = {s["name"].removeprefix("yourcut."): s
                 for s in TOOL_SPECS}


def tool_specs() -> list[dict[str, Any]]:
    """Copie profonde des spécifications branchées (lecture + écritures)."""
    return copy.deepcopy(TOOL_SPECS)


class CanonicalToolError(Exception):
    """Refus/erreur typé : ``code`` stable + message FR honnête."""

    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> CanonicalToolError:
    return CanonicalToolError("invalid_argument", message)


def _validate_value(tool: str, key: str, value: Any, rule: dict) -> Any:
    kind = rule.get("type")
    if kind == "boolean" and not isinstance(value, bool):
        raise _invalid(f"{tool}.{key} : booléen requis")
    if kind == "integer" and (isinstance(value, bool)
                              or not isinstance(value, int)):
        raise _invalid(f"{tool}.{key} : entier requis")
    if kind == "number" and (isinstance(value, bool)
                             or not isinstance(value, (int, float))
                             or not math.isfinite(value)):
        raise _invalid(f"{tool}.{key} : nombre fini requis")
    if kind == "string" and not isinstance(value, str):
        raise _invalid(f"{tool}.{key} : chaîne requise")
    if kind == "array":
        if not isinstance(value, list):
            raise _invalid(f"{tool}.{key} : tableau requis")
        if len(value) < rule.get("minItems", 0) \
                or len(value) > rule.get("maxItems", 10 ** 9):
            raise _invalid(f"{tool}.{key} : taille hors bornes")
        item_rule = rule.get("items") or {}
        return [_validate_value(tool, f"{key}[{i}]", item, item_rule)
                for i, item in enumerate(value)]
    if kind == "object":
        if not isinstance(value, Mapping):
            raise _invalid(f"{tool}.{key} : objet requis")
        props = rule.get("properties") or {}
        if rule.get("additionalProperties") is True and not props:
            return dict(value)
        unknown = sorted(set(value) - set(props))
        if unknown:
            raise _invalid(f"{tool}.{key} : arguments non autorisés : "
                           + ", ".join(unknown))
        for req in rule.get("required") or []:
            if req not in value:
                raise _invalid(f"{tool}.{key} : argument requis "
                               f"manquant : {req}")
        return {k: _validate_value(tool, f"{key}.{k}", v, props[k])
                for k, v in value.items()}
    if "enum" in rule and value not in rule["enum"]:
        raise _invalid(f"{tool}.{key} : valeur hors catalogue fermé")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in rule and value < rule["minimum"]:
            raise _invalid(f"{tool}.{key} : sous le minimum")
        if "maximum" in rule and value > rule["maximum"]:
            raise _invalid(f"{tool}.{key} : au-dessus du maximum")
    if isinstance(value, str):
        if len(value) < rule.get("minLength", 0) \
                or len(value) > rule.get("maxLength", 10 ** 9):
            raise _invalid(f"{tool}.{key} : longueur hors bornes")
        pattern = rule.get("pattern")
        if pattern and not re.fullmatch(pattern, value):
            raise _invalid(f"{tool}.{key} : format invalide")
    return value


def _schema_branch_ok(branch: Mapping[str, Any],
                      args: Mapping[str, Any]) -> bool:
    """Sous-ensemble anyOf des specs : required / not / anyOf."""
    if any(key not in args for key in branch.get("required") or []):
        return False
    negation = branch.get("not")
    if negation is not None and _schema_branch_ok(negation, args):
        return False
    sub = branch.get("anyOf")
    if sub is not None and not any(
            _schema_branch_ok(b, args) for b in sub):
        return False
    return True


def _validate(tool: str, args: Mapping[str, Any]) -> dict:
    """Validation stricte du sous-ensemble JSON Schema des specs."""
    schema = _SPEC_BY_NAME[tool]["inputSchema"]
    props = schema["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise _invalid(f"{tool} : arguments non autorisés : "
                       + ", ".join(unknown))
    for key in schema["required"]:
        if key not in args:
            raise _invalid(f"{tool} : argument requis manquant : {key}")
    any_of = schema.get("anyOf")
    if any_of and not any(_schema_branch_ok(b, args) for b in any_of):
        raise _invalid(
            f"{tool} : exactement un de file ou project_id+asset_id "
            "requis (anyOf du schéma)")
    return {key: _validate_value(tool, key, value, props[key])
            for key, value in args.items()}


# Codes émis par yourcut.qa.analyze (vérifiés par test contre la
# source : aucun code inventé, aucun code réel oublié).
_QA_CHECKS = [
    ("unreadable", "Fichier introuvable ou illisible"),
    ("manifest_refused", "Playlist/manifest refusé (confinement)"),
    ("decode_error", "Erreur de décodage ffprobe/ffmpeg"),
    ("codec_mismatch", "Codec différent du preset QA"),
    ("resolution_mismatch", "Résolution différente du preset QA"),
    ("fps_mismatch", "FPS différent du preset QA"),
    ("audio_missing", "Piste audio absente"),
    ("audio_format", "Format audio (codec/canaux/sample rate) "
                     "différent du preset QA"),
    ("duration_mismatch", "Durée différente de celle attendue"),
    ("black_interval", "Intervalle noir détecté"),
    ("freeze_interval", "Intervalle gelé détecté"),
    ("leading_silence", "Silence en début de fichier"),
    ("silence", "Intervalle silencieux détecté"),
    ("loudness_off_target", "Loudness LUFS hors cible du preset"),
    ("true_peak", "True peak au-dessus du plafond du preset"),
    ("clipping", "Écrêtage audio détecté"),
]
# Lot wave24 : codes QC livraison (qa_file_check delivery_qc),
# séparés de _QA_CHECKS (codes réellement émis par qa.analyze).
_DELIVERY_QC_CHECKS = [
    ("delivery_standard", 1151, "Norme de diffusion (loudness/true "
                                "peak mesurés vs registre versionné)"),
    ("video_levels", 1152, "Niveaux vidéo (signalstats Y/U/V vs "
                           "plage légale par profondeur)"),
    ("audio_dropouts", 1158, "Coupures audio (silences intérieurs "
                             "courts, RMS par fenêtre)"),
    ("legal_color", 1160, "Plages de couleurs légales (BRNG + "
                          "métadonnées couleur déclarées)"),
    ("hdr10_metadata", 1166, "Métadonnées HDR10 (mastering display "
                             "+ MaxCLL/MaxFALL relus et remesurés)"),
]

# Débit ProRes 422 HQ de référence ~220 Mbit/s à 1920×1080@30,
# échelonné par pixels×fps. Hypothèse déclarée, pas une mesure.
_PRORES_REF_MBPS = 220.0
# Débit de calcul modèle (mégapixels-images/s), intervalle large :
# machine lente chargée → machine rapide. Non calibré sur l'appareil.
_THROUGHPUT = {"h264": (20.0, 100.0), "prores_422_hq": (80.0, 300.0),
               "hevc": (5.0, 40.0), "av1": (2.0, 20.0),
               "theora": (10.0, 60.0)}  # lot wave45, non calibré


# ---------------------------------------------------------------------------
# Vague 2 : bundle/assets confinés, LUT .cube, écritures approuvées
# ---------------------------------------------------------------------------

def _find_bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    """Bundle du projet sous la racine (jamais de chemin fourni)."""
    candidates = []
    if (root / "yourcut.json").is_file() and not root.is_symlink():
        candidates.append(root)
    elif root.is_dir():
        candidates = [c for c in sorted(root.iterdir())
                      if c.is_dir() and not c.is_symlink()
                      and (c / "yourcut.json").is_file()]
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) \
                and doc.get("format") == "yourcut.project" \
                and doc.get("project_id") == project_id:
            return bundle, doc
    raise CanonicalToolError(
        "project_not_found", f"Projet introuvable : {project_id}.")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_asset(bundle: Path, doc: dict, asset_id: str,
                   kinds: tuple) -> tuple[dict, str, Path]:
    """Asset du bundle par id : confiné, non-symlink, hash vérifié."""
    assets = doc.get("assets") if isinstance(doc.get("assets"), list) \
        else []
    asset = next((a for a in assets if isinstance(a, dict)
                  and a.get("id") == asset_id), None)
    if asset is None:
        raise CanonicalToolError(
            "asset_not_found", f"Asset introuvable : {asset_id}.")
    if asset.get("kind") not in kinds:
        raise CanonicalToolError(
            "asset_kind_mismatch",
            f"Asset {asset_id} de kind {asset.get('kind')!r}, "
            f"attendu : {'/'.join(kinds)}.")
    bundle_resolved = bundle.resolve()
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or not relative \
                or Path(relative).is_absolute():
            continue
        candidate = bundle / relative
        if candidate.is_symlink() or not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if bundle_resolved not in resolved.parents:
            continue
        declared = asset.get("sha256")
        if isinstance(declared, str) and declared:
            if _sha256_file(resolved) != \
                    declared.removeprefix("sha256:"):
                raise CanonicalToolError(
                    "asset_hash_mismatch",
                    f"Hash de l'asset {asset_id} différent du hash "
                    "déclaré dans le bundle : refusé.")
        try:
            reject_nested_manifest(resolved)
        except ValueError:
            raise CanonicalToolError(
                "asset_manifest_refused",
                f"Asset {asset_id} : playlist/manifest refusé "
                "(références imbriquées hors confinement).") from None
        return asset, resolved.relative_to(
            bundle_resolved).as_posix(), resolved
    raise CanonicalToolError(
        "asset_offline",
        f"Asset {asset_id} absent du bundle (hors ligne).")


def _resolve_export_artifact(bundle: Path, artifact_id: str,
                             formats: tuple) -> tuple[Path, str, str, int]:
    """Artefact rendu du bundle par id : sidecar + hash revérifiés.

    Retourne ``(chemin, format, sha256:…, taille)``. Confiné au
    bundle, symlink refusé, contenu changé depuis le rendu refusé.
    """
    exports = bundle / "exports"
    sidecar_path = exports / f"{artifact_id}.json"
    if not sidecar_path.is_file():
        # Artefacts JSON (lot 33) : sidecar décalé, voir
        # _publish_artifact.
        alt = exports / f"{artifact_id}.sidecar.json"
        if alt.is_file() and not alt.is_symlink():
            sidecar_path = alt
    if sidecar_path.is_symlink() or not sidecar_path.is_file():
        raise CanonicalToolError(
            "artifact_not_found",
            f"Artefact introuvable dans le bundle : {artifact_id} "
            "(rendre d'abord, préparer le paquet ensuite).")
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CanonicalToolError(
            "artifact_invalid",
            f"Sidecar d'artefact illisible : {artifact_id}.") from exc
    artifact = sidecar.get("artifact") \
        if isinstance(sidecar, dict) else None
    if not isinstance(artifact, dict) \
            or artifact.get("artifact_id") != artifact_id:
        raise CanonicalToolError(
            "artifact_invalid",
            f"Sidecar incohérent pour {artifact_id} : refusé.")
    # Artefacts _publish_artifact : format ; rendus render_create :
    # container + file_name interne au sidecar (vague 9).
    fmt = str(artifact.get("format")
              or artifact.get("container") or "").lower()
    if fmt not in formats:
        raise CanonicalToolError(
            "artifact_kind_mismatch",
            f"Artefact {artifact_id} au format {fmt!r} : attendu "
            f"{'/'.join(formats)}.")
    file_name = sidecar.get("file_name")
    if isinstance(file_name, str) and Path(file_name).name == file_name \
            and file_name.endswith(f".{fmt}"):
        path = exports / file_name
    else:
        path = exports / f"{artifact_id}.{fmt}"
    if path.is_symlink() or not path.is_file() \
            or bundle.resolve() not in path.resolve().parents:
        raise CanonicalToolError(
            "artifact_not_found",
            f"Fichier d'artefact absent ou hors bundle : "
            f"{artifact_id}.{fmt}.")
    digest = _sha256_file(path)
    size = path.stat().st_size
    if size == 0:
        raise CanonicalToolError(
            "artifact_invalid", "Artefact vide : rien à préparer.")
    declared = artifact.get("sha256")
    if not isinstance(declared, str) or declared.removeprefix(
            "sha256:") != digest:
        raise CanonicalToolError(
            "artifact_hash_mismatch",
            f"Hash de l'artefact {artifact_id} différent du "
            "sidecar : refusé (contenu changé depuis le rendu).")
    return path, fmt, "sha256:" + digest, size


def _probe(path: Path):
    from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
    engine = FfmpegEngine(path.parent, path.parent, {})
    try:
        return engine.probe(path)
    except FfmpegError as exc:
        raise CanonicalToolError(
            "media_unreadable",
            f"Média illisible par ffprobe : {exc}") from exc


def _explicit_window(params: dict, prefix: str,
                     duration_s: float, tool: str):
    """Fenêtre explicite ``<prefix>_window_start_s/duration_s`` ou None.

    Les deux paramètres vont ensemble et la fenêtre doit tenir dans
    la durée réelle de l'asset (contrôlé avant approbation ET avant
    exécution via ``_check_write``).
    """
    start = params.get(f"{prefix}_window_start_s")
    dur = params.get(f"{prefix}_window_duration_s")
    if start is None and dur is None:
        return None
    if start is None or dur is None:
        raise _invalid(
            f"{tool} : {prefix}_window_start_s et "
            f"{prefix}_window_duration_s requis ensemble")
    if start + dur > duration_s + 0.05:
        raise _invalid(
            f"{tool} : fenêtre {prefix} {start}-{start + dur:.3f} s "
            f"au-delà de la durée réelle de l'asset "
            f"({duration_s:.3f} s)")
    return (float(start), float(dur))


def _measure_windows(path: Path, duration_s: float) -> dict:
    """Fenêtres voix/calme détectées sur la durée réelle (agent-04).

    Remplace l'ancienne fenêtre codée en dur (0, 1 s). Échec de
    détection = fenêtres None + warning, jamais un faux (0, 1).
    """
    from yourcut.engines.ffmpeg.measure_windows import (
        detect_measure_windows)
    try:
        return detect_measure_windows(path, duration_s=duration_s)
    except ValueError as exc:
        return {"voice_window": None, "quiet_window": None,
                "voice_mean_db": None, "quiet_mean_db": None,
                "threshold_db": None, "voice_segments": 0,
                "duration_s": round(duration_s, 3),
                "warnings": [f"fenêtres de mesure non détectées : "
                             f"{exc}"]}


def _window_json(window):
    if window is None:
        return None
    return {"start_s": window[0], "duration_s": window[1],
            "end_s": round(window[0] + window[1], 3)}


def _check_revision(doc: dict, expected: int) -> None:
    if doc.get("revision") != expected:
        raise CanonicalToolError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {expected} : relire le projet "
            "et refaire la demande.")


# -- LUT .cube bornée -------------------------------------------------------

_LUT_MAX_BYTES = 32 * 1024 * 1024


def _parse_cube(path: Path) -> dict:
    if path.stat().st_size > _LUT_MAX_BYTES:
        raise CanonicalToolError(
            "lut_invalid", "Fichier .cube au-delà du plafond 32 Mio.")
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as exc:
        raise CanonicalToolError(
            "lut_invalid", "Fichier .cube illisible (UTF-8 attendu)."
        ) from exc
    size = None
    title = None
    domain_min, domain_max = [0.0] * 3, [1.0] * 3
    entries: list[tuple] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        keyword = parts[0].upper()
        if keyword == "TITLE":
            title = line[5:].strip().strip('"')[:200] or None
        elif keyword == "LUT_3D_SIZE":
            if len(parts) != 2 or not parts[1].isdigit() \
                    or not 2 <= int(parts[1]) <= 64:
                raise CanonicalToolError(
                    "lut_invalid", "LUT_3D_SIZE invalide (2..64).")
            size = int(parts[1])
        elif keyword in ("DOMAIN_MIN", "DOMAIN_MAX"):
            try:
                values = [float(v) for v in parts[1:4]]
            except ValueError:
                values = []
            if len(values) != 3 or not all(
                    math.isfinite(v) for v in values):
                raise CanonicalToolError(
                    "lut_invalid", f"{keyword} invalide.")
            if keyword == "DOMAIN_MIN":
                domain_min = values
            else:
                domain_max = values
        elif keyword.startswith("LUT_1D") or keyword == "LUT_3D_INPUT_RANGE":
            raise CanonicalToolError(
                "lut_invalid",
                f"{keyword} non supporté : seules les LUT 3D .cube "
                "sont lues par cet outil.")
        else:
            try:
                values = tuple(float(v) for v in parts)
            except ValueError:
                raise CanonicalToolError(
                    "lut_invalid",
                    f"Ligne .cube non reconnue : {line[:60]!r}.")
            if len(values) != 3 or not all(
                    math.isfinite(v) and -1.0 <= v <= 2.0
                    for v in values):
                raise CanonicalToolError(
                    "lut_invalid",
                    "Entrée .cube invalide (3 valeurs finies "
                    "entre -1 et 2 attendues).")
            entries.append(values)
            if len(entries) > 64 ** 3:
                raise CanonicalToolError(
                    "lut_invalid", "Trop d'entrées .cube.")
    if size is None:
        raise CanonicalToolError(
            "lut_invalid", "LUT_3D_SIZE absent : pas une LUT 3D .cube.")
    if len(entries) != size ** 3:
        raise CanonicalToolError(
            "lut_invalid",
            f"Entrées .cube : {len(entries)} au lieu de "
            f"{size}^3 = {size ** 3}.")
    return {"title": title, "size_3d": size,
            "domain_min": domain_min, "domain_max": domain_max,
            "entries": entries}



def _subtitle_offscreen(doc: dict, profile: str) -> dict:
    """1241 : bbox estimée de chaque cue vs canvas + safe-zone.

    Estimation déclarée (largeur moyenne de glyphe 0,58 x taille de
    police, style fermé de la cue ou défaut 3,2 % de la hauteur,
    ancre selon position/preset) : pas d'OCR ni de rendu incrusté,
    dit dans le résultat. Hors écran = bbox sort du canvas ;
    safe-zone shorts = reach<=68 %, haut>=8 %, bas<=75 % (mêmes
    seuils que captions_job.chunk) ; broadcast = 90/5/95.
    """
    settings = doc.get("settings") or {}
    width = settings.get("width") or 1080
    height = settings.get("height") or 1920
    if not isinstance(width, (int, float)) or width <= 0:
        width = 1080
    if not isinstance(height, (int, float)) or height <= 0:
        height = 1920
    limits = ({"max_reach_pct": 68.0, "min_top_pct": 8.0,
               "max_bottom_pct": 75.0} if profile == "shorts" else
              {"max_reach_pct": 90.0, "min_top_pct": 5.0,
               "max_bottom_pct": 95.0})
    cues_out = []
    for track in doc.get("captions") or []:
        if not isinstance(track, dict):
            continue
        for cue in track.get("cues") or []:
            if not isinstance(cue, dict) or not cue.get("text"):
                continue
            style = cue.get("style") or {}
            size = style.get("font_size_px")
            if isinstance(size, bool) or not isinstance(
                    size, (int, float)) or not 12 <= size <= 200:
                size = max(12.0, height * 0.032)
            lines = [ln for ln in str(cue["text"]).split("\n")
                     if ln.strip()] or [str(cue["text"])]
            if style.get("rewrap"):
                max_lines = style.get("max_lines")
                if isinstance(max_lines, int) and not isinstance(
                        max_lines, bool) and 1 <= max_lines <= 4:
                    total = len(" ".join(lines))
                    per = -(-total // max_lines)
                    lines = ["x" * per] * min(
                        max_lines, -(-total // per))
            longest = max(len(ln) for ln in lines)
            reach = longest * 0.58 * size / width * 100
            box_h = len(lines) * size * 1.2 / height * 100
            if style.get("style_preset") == "shorts-quantum":
                centre = 71.5
            elif style.get("position") == "top":
                centre = 8.0 + box_h / 2
            elif style.get("position") == "center":
                centre = 50.0
            else:
                centre = 92.0 - box_h / 2
            top, bottom = centre - box_h / 2, centre + box_h / 2
            offscreen = reach > 100 or top < 0 or bottom > 100
            safe = (reach <= limits["max_reach_pct"]
                    and top >= limits["min_top_pct"]
                    and bottom <= limits["max_bottom_pct"])
            cues_out.append({
                "cue_id": cue.get("id"), "track_id": track.get("id"),
                "text_preview": str(cue["text"])[:80],
                "lines": len(lines),
                "reach_pct": round(reach, 2),
                "top_pct": round(top, 2),
                "bottom_pct": round(bottom, 2),
                "offscreen": bool(offscreen), "safe_zone": bool(safe)})
    return {"profile": profile, "canvas": {"width": width,
                                           "height": height},
            "limits": limits, "cues": cues_out,
            "total": len(cues_out),
            "offscreen_count": sum(c["offscreen"] for c in cues_out),
            "outside_safe_zone_count": sum(
                not c["safe_zone"] for c in cues_out),
            "method_fr": "Estimation bbox depuis texte/style/canvas "
                         "(glyphe moyen 0,58 em) ; pas d'OCR, pas "
                         "de frame rendue analysée."}

def _lut_summary(parsed: dict, asset_id: str) -> dict:
    return {"asset_id": asset_id, "title": parsed["title"],
            "size_3d": parsed["size_3d"],
            "entries": len(parsed["entries"]),
            "domain_min": parsed["domain_min"],
            "domain_max": parsed["domain_max"]}


# -- écritures vague 2 : validation (avant demande) + exécution ------------

_WRITE_DEFAULTS = {
    "audio_ducking_create": {
        "threshold": 0.04, "ratio": 10.0, "attack_ms": 10.0,
        "release_ms": 300.0, "target_lufs": -14.0,
        "true_peak_dbtp": -1.0},
    "audio_dialogue_restore_create": {
        "separation_task": "restore_dialogue",
        "highpass_hz": 70.0, "hum_hz": 50, "hum_harmonics": 3,
        "declick": True, "noise_reduction_db": 18.0,
        "leveler": False, "debreath_strength": 0.0,
        "separation_strength": 1.5,
        "register_stems_as_timeline_assets": False},
    "audio_normalize_create": {"target_lufs": -14.0,
                               "true_peak_dbtp": -1.0},
    "thumbnail_generate": {"width": 1280, "format": "png",
                           "duration_ms": 2000, "fps": 12,
                           # Lot wave50-34 effets caméra.
                           "camera_effect": "none", "blur_radius": 18,
                           "direction": "right", "zoom_factor": 2.0,
                           "sensor_profile": "aps_c",
                           "camera_profile": "neutral_cinema",
                           "border_style": "filmstrip",
                           "cinematic_ratio": "2.39",
                           "ratio_mode": "crop",
                           "desqueeze_factor": 1.33,
                           "desqueeze_mode": "desqueeze"},
    "render_batch_create": {},
    "lut_apply": {"intensity": 1.0},
    "color_match_apply": {"at_ms": 0, "reference_at_ms": 0,
                          "strength": 1.0,
                          "reference_asset_ids": []},
    "template_render_create": {"format": "landscape_16_9",
                               "texts": [],
                               # Lot wave50-34 bibliothèque.
                               "seed": 1,
                               "primary_color": "#7C3AED",
                               "secondary_color": "#38BDF8",
                               "text": "", "placement": "bottom_right",
                               "opacity": 1.0,
                               "save_to_library": False,
                               "composition_elements": []},
    "interchange_import": {"format": "auto", "fps": 30,
                           "apply": False, "conform": False},
    "preset_create": {}, "preset_delete": {},
    "publish_metadata_generate": {"keywords": [], "language": "fr"},
    # mode/delivery figés par le serveur (jamais un argument MCP) :
    # l'approbation hors-ligne ne couvre que le paquet local.
    # Lot36 : preset_id/visibility absents = résolus par
    # plateforme dans _check_write (figés avant approbation).
    "publish_create": {"description": "", "hashtags": [],
                       "mode": "package_local",
                       "delivery": "manual_upload"},
    "captions_generate": {"task": "captions_generate",
                          "language": "fr", "model": "small",
                          "width": 1080, "height": 1920, "fps": 30,
                          "mode": "captions",
                          "pause_threshold_ms": 700,
                          "remove_hesitations": False,
                          "remove_repetitions": False,
                          "noise_db": -50.0, "min_silence_s": 0.8,
                          "transcription_provider": "supplied",
                          "include_speaker_labels": True,
                          "max_chars_per_cue": 84},
    "voice_synthesize": {"task": "synthesize", "speed": 1.0,
                         "engine": "kokoro", "purpose": "voice"},
    "audio_session_create": {"name": "Session YourCut",
                             "sample_rate": 48000, "bit_depth": 24,
                             "replace": False},
    "audio_session_update": {},
    "audio_bounce_create": {"mode": "mix", "format": "wav",
                            "bit_depth": 24, "normalize": False,
                            "source_kind": "session",
                            "music_style": "calm",
                            "sfx_type": "whoosh",
                            "duration_s": 8.0, "bpm": 90, "seed": 1,
                            "spatial_azimuth_deg": 0.0,
                            "spatial_elevation_deg": 0.0,
                            "spatial_distance_m": 2.0},
    "asset_proxy_create": {"preset": "proxy-540p"},
    "asset_proxy_toggle": {},
    # Multicam L16 : défauts figés dans le hash approuvé.
    "multicam_create": {"method": "audio", "name": "Multicam",
                        "first_angle": 0, "cuts": [],
                        "audio_mode": "switch"},
}


def _loudnorm_stats(path: Path) -> Optional[dict]:
    """Mesure loudnorm ffmpeg (LUFS/TP/LRA/thresh), None si silence."""
    from yourcut.engines._proc import ProcError, run_bounded
    try:
        proc = run_bounded(
            ["ffmpeg", "-hide_banner", "-nostdin",
             "-protocol_whitelist", "file", "-i", str(path), "-vn",
             "-map", "0:a:0", "-af", "loudnorm=print_format=json",
             "-f", "null", "-"], timeout_s=600)
    except (OSError, ProcError) as exc:
        raise CanonicalToolError(
            "engine_unavailable",
            f"Mesure loudness impossible (ffmpeg) : {exc}") from exc
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not match:
        return None
    stats = json.loads(match.group(0))
    values = {k: float(stats[k]) for k in
              ("input_i", "input_tp", "input_lra", "input_thresh")}
    if not all(math.isfinite(v) for v in values.values()) \
            or values["input_i"] <= -70:
        return None
    return values


def _batch_item_clean(project_id: str, expected_revision: int,
                      item: dict) -> tuple:
    """Item de lot validé : (params rendu propres, priority).

    ``priority`` = file de jobs (comme render_create), pas un
    paramètre du rendu : validée ici, retirée des params hashés du
    job, transmise au démarreur. Preset user-* : existence résolue
    par l'appelant (racine requise).
    """
    from yourcut.mcp.jobs import JobError
    from yourcut.mcp.jobs_render import validate_render_params
    item = dict(item)
    # Lot wave50-48 (868) : projet/révision propres à l'item,
    # défaut = projet du lot. La révision de chaque projet est
    # revérifiée par l'appelant avant approbation/exécution.
    project_id = item.pop("project_id", project_id)
    expected_revision = item.pop("expected_revision",
                                 expected_revision)
    priority = item.pop("priority", 0)
    if isinstance(priority, bool) or not isinstance(priority, int) \
            or not -10 <= priority <= 10:
        raise _invalid("render_batch_create : priority entier "
                       "entre -10 et 10")
    try:
        clean = validate_render_params({
            "project_id": project_id,
            "expected_revision": expected_revision, **item})
    except JobError as exc:
        raise CanonicalToolError(exc.code, exc.message) from exc
    return clean, priority


def _check_user_preset_exists(root: Path, preset_id: str):
    """user-* inconnu = refus AVANT demande d'approbation.

    Retourne l'empreinte du preset résolu (None catalogue) à figer
    dans les paramètres approuvés (agent 14, P1-1)."""
    from yourcut.mcp.jobs import JobError
    from yourcut.mcp.jobs_render import user_preset_sha256
    try:
        return user_preset_sha256(root, preset_id)
    except JobError as exc:
        raise CanonicalToolError(exc.code, exc.message) from exc


def _interchange_apply_plan(doc: dict, parsed: dict) -> list:
    """Correspondance médias importés -> assets existants du bundle.

    Retourne [(track_name, kind, [(clip, asset_id), ...]), ...].
    Refus typé ``interchange_media_unmatched`` si un média est
    absent, ambigu ou de durée nulle : application tout-ou-rien,
    jamais de clip perdu ni de média inventé. Correspondance par
    id d'asset, chemin relatif exact, ou nom de fichier unique.
    """
    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict) and isinstance(a.get("id"), str)]
    by_id = {a["id"]: a for a in assets}
    by_path: dict = {}
    by_name: dict = {}
    for asset in assets:
        for rel in asset.get("paths") or []:
            if isinstance(rel, str) and rel:
                by_path.setdefault(rel, []).append(asset["id"])
                by_name.setdefault(
                    rel.rsplit("/", 1)[-1], []).append(asset["id"])
        # Relink AAF/OTIO : le média importé est nommé par son nom
        # d'origine, l'asset du bundle par display_name (son chemin
        # bundle est content-addressed, jamais le nom d'origine).
        display = asset.get("display_name")
        if isinstance(display, str) and display:
            by_name.setdefault(
                display.rsplit("/", 1)[-1], []).append(asset["id"])
    plan, unmatched, ambiguous = [], [], []
    seen_tracks: dict = {}
    for track in parsed["timeline"].get("tracks") or []:
        track_name = str(track.get("name") or "")
        track_kind = str(track.get("kind") or "")
        if track_name:
            previous = seen_tracks.get(track_name)
            if previous is not None and previous != track_kind:
                raise CanonicalToolError(
                    "interchange_media_unmatched",
                    "interchange_import apply=true refusé : piste "
                    f"{track_name} dupliquée avec des kinds "
                    f"différents ({previous} / {track_kind}).")
            seen_tracks[track_name] = track_kind
        items = []
        for clip in track.get("clips") or []:
            media = clip.get("media")
            label = str(media or clip.get("name") or "?")[:120]
            speed = clip.get("speed")
            if not isinstance(clip.get("duration_ms"), int) \
                    or isinstance(clip.get("duration_ms"), bool) \
                    or clip["duration_ms"] <= 0 \
                    or not isinstance(clip.get("start_ms"), int) \
                    or isinstance(clip.get("start_ms"), bool) \
                    or clip["start_ms"] < 0 \
                    or (clip.get("source_in_ms") is not None and (
                        not isinstance(clip.get("source_in_ms"), int)
                        or isinstance(clip.get("source_in_ms"), bool)
                        or clip["source_in_ms"] < 0)) \
                    or (speed is not None and (
                        isinstance(speed, bool)
                        or not isinstance(speed, (int, float))
                        or not math.isfinite(speed)
                        or not 0 < speed <= 16)):
                unmatched.append(
                    f"{label} (durée/start/source_in/speed invalide)")
                continue
            candidates: list = []
            if isinstance(media, str) and media:
                normalized = media.replace("\\", "/")
                if normalized in by_id:
                    candidates = [normalized]
                elif normalized in by_path:
                    candidates = by_path[normalized]
                else:
                    base = normalized.rsplit("/", 1)[-1]
                    candidates = by_name.get(base, [])
            unique = sorted(set(candidates))
            if len(unique) == 1:
                items.append((clip, unique[0]))
            elif len(unique) > 1:
                ambiguous.append(label)
            else:
                unmatched.append(label)
        if items or (track.get("clips")):
            plan.append((str(track.get("name") or ""),
                         str(track.get("kind") or ""), items))
    if unmatched or ambiguous:
        parts = []
        if unmatched:
            parts.append("sans asset correspondant : "
                         + ", ".join(unmatched[:10]))
        if ambiguous:
            parts.append("correspondance ambiguë : "
                         + ", ".join(ambiguous[:10]))
        raise CanonicalToolError(
            "interchange_media_unmatched",
            "interchange_import apply=true refusé, rien appliqué ("
            + " ; ".join(parts)
            + "). Importer d'abord les médias comme assets du "
              "projet, ou apply=false pour l'artefact seul.")
    if not any(items for _n, _k, items in plan):
        raise CanonicalToolError(
            "interchange_media_unmatched",
            "interchange_import apply=true : aucun clip applicable.")
    return plan


def _conform_report(doc: dict, parsed: dict) -> dict:
    """Rapport de conformation (1136) sans relink automatique :
    chaque clip classé matched (asset unique), missing ou
    ambiguous, même correspondance que l'application (id, chemin
    relatif exact, nom de fichier unique). ready seulement si
    tout est matched ; les autres causes restent distinctes."""
    assets = [a for a in doc.get("assets") or []
              if isinstance(a, dict) and isinstance(a.get("id"), str)]
    by_id = {a["id"] for a in assets}
    by_path: dict = {}
    by_name: dict = {}
    for asset in assets:
        for rel in asset.get("paths") or []:
            if isinstance(rel, str) and rel:
                by_path.setdefault(rel, []).append(asset["id"])
                by_name.setdefault(
                    rel.rsplit("/", 1)[-1], []).append(asset["id"])
    rows = []
    for track in parsed["timeline"].get("tracks") or []:
        for clip in track.get("clips") or []:
            media = clip.get("media")
            label = str(media or clip.get("name") or "?")[:120]
            candidates: list = []
            if isinstance(media, str) and media:
                normalized = media.replace("\\", "/")
                if normalized in by_id:
                    candidates = [normalized]
                elif normalized in by_path:
                    candidates = by_path[normalized]
                else:
                    candidates = by_name.get(
                        normalized.rsplit("/", 1)[-1], [])
            unique = sorted(set(candidates))
            if len(unique) == 1:
                rows.append({"clip": label, "status": "matched",
                             "asset_id": unique[0]})
            elif len(unique) > 1:
                rows.append({"clip": label, "status": "ambiguous",
                             "candidates": unique})
            else:
                rows.append({"clip": label, "status": "missing",
                             "candidates": []})
    counts = {status: sum(1 for r in rows if r["status"] == status)
              for status in ("matched", "missing", "ambiguous")}
    return {"rows": rows, "counts": counts,
            "ready": bool(rows) and counts["matched"] == len(rows),
            "note_fr": "Conformation = classement seulement ; "
                       "missing/ambiguous ne sont jamais relinkés "
                       "automatiquement (apply=true les refuse)."}


def _apply_interchange(bundle: Path, doc: dict, parsed: dict,
                       params: dict) -> dict:
    """Ajoute la timeline importée comme nouvelle timeline du projet.

    Écriture par ``core.bundle.save_bundle`` (révision +1,
    parent_revision_hash, validation complète du document) : en cas
    de conflit ou de document invalide, rien n'est écrit.
    """
    plan = _interchange_apply_plan(doc, parsed)
    ticks_per_ms = 254_016_000_000 // 1000
    seed = json.dumps({"params": params, "parsed": parsed,
                       "revision": doc.get("revision")},
                      sort_keys=True, ensure_ascii=False)
    tag = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    existing_ids = {t.get("id") for t in doc.get("timelines") or []
                    if isinstance(t, dict)}
    timeline_id = f"tl_ix_{tag}"
    suffix = 2
    while timeline_id in existing_ids:
        timeline_id = f"tl_ix_{tag}_{suffix}"
        suffix += 1
    clips, video_n, audio_n, index = [], 0, 0, 0
    for track_name, kind, items in plan:
        if re.fullmatch(r"[VA][0-9]+", track_name or ""):
            track = track_name
        elif kind.lower().startswith("audio"):
            audio_n += 1
            track = f"A{audio_n}"
        else:
            video_n += 1
            track = f"V{video_n}"
        for clip, asset_id in items:
            index += 1
            speed = clip.get("speed")
            clips.append({
                "id": f"clip_ix_{tag}_{index}",
                "track": track, "asset": asset_id,
                "start_ticks": int(clip["start_ms"]) * ticks_per_ms,
                "source_in_ticks": int(
                    clip.get("source_in_ms") or 0) * ticks_per_ms,
                "duration_ticks": int(
                    clip["duration_ms"]) * ticks_per_ms,
                "speed": speed if isinstance(speed, (int, float))
                and not isinstance(speed, bool) and speed > 0 else 1,
                "effects": [], "gain_db": 0})
    new_doc = copy.deepcopy(doc)
    timelines = new_doc.get("timelines")
    if not isinstance(timelines, list):
        timelines = []
        new_doc["timelines"] = timelines
    timelines.append({
        "id": timeline_id,
        "name": str(parsed["timeline"].get("name")
                    or "Import interchange")[:200],
        "sequence_id": timeline_id, "clips": clips})
    from yourcut.core.bundle import BundleError, save_bundle
    try:
        written = save_bundle(bundle, new_doc)
    except BundleError as exc:
        raise CanonicalToolError(
            "interchange_apply_failed",
            "Application refusée, rien écrit : "
            f"{exc}") from exc
    return {"applied_timeline_id": timeline_id,
            "applied_clip_count": len(clips),
            "result_revision": written.get("revision")}


def _check_local_fallback(bundle, doc, action, matrix_id, assets):
    """Validation wave2-z06 avant approbation (contenu réel)."""
    from yourcut.mcp.local_fallback_z06 import (
        FallbackError, animate_character, composite_nodes,
        convert_media, depth_map)
    try:
        if matrix_id == 65:
            assets["fallback_source"] = _resolve_asset(
                bundle, doc, action["asset_id"], ("modele3d",))
            from yourcut.core.model3d import (
                Model3dError, parse_model3d)
            try:
                parse_model3d(
                    assets["fallback_source"][2].read_bytes())
            except Model3dError as exc:
                raise _invalid(str(exc)) from None
        elif matrix_id == 76:
            assets["fallback_source"] = _resolve_asset(
                bundle, doc, action["asset_id"],
                ("audio", "image"))
            convert_media(
                assets["fallback_source"][2].read_bytes(),
                action.get("target") or {})
        elif matrix_id == 327:
            composite_nodes(action.get("nodes") or [],
                            action.get("edges") or [], 64, 36)
        elif matrix_id == 335:
            assets["fallback_source"] = _resolve_asset(
                bundle, doc, action["asset_id"], ("image",))
            depth_map(assets["fallback_source"][2].read_bytes())
        elif matrix_id == 341:
            animate_character(action.get("character") or {},
                              320, 240)
    except FallbackError as exc:
        raise _invalid(str(exc)) from None


def _check_write(name: str, root: Path, params: dict) -> tuple:
    """Contrôles métier avant demande ET avant exécution (TOCTOU).

    Retourne ``(bundle, doc, assets)`` où assets mappe un rôle vers
    ``(asset, chemin_relatif, chemin_résolu)``.
    """
    bundle, doc = _find_bundle(root, params["project_id"])
    _check_revision(doc, params["expected_revision"])
    assets: dict[str, tuple] = {}
    if name == "audio_ducking_create":
        if params["voice_asset_id"] == params["music_asset_id"]:
            raise _invalid("audio_ducking_create : voix et musique "
                           "doivent être deux assets distincts")
        for role, key in (("voice", "voice_asset_id"),
                          ("music", "music_asset_id")):
            assets[role] = _resolve_asset(
                bundle, doc, params[key], ("audio", "video"))
            if not _probe(assets[role][2]).audio_codec:
                raise CanonicalToolError(
                    "media_unreadable",
                    f"Asset {role} sans piste audio.")
        # Fenêtres explicites bornées par la durée réelle des deux
        # assets (la mesure lit musique ET voix aux mêmes temps).
        bound = min(_probe(assets["voice"][2]).duration_s,
                    _probe(assets["music"][2]).duration_s)
        _explicit_window(params, "voice", bound, name)
        _explicit_window(params, "quiet", bound, name)
    elif name in ("audio_dialogue_restore_create",
                  "audio_normalize_create"):
        if name == "audio_dialogue_restore_create" and params.get(
                "separation_task", "restore_dialogue") == \
                "speaker_identify":
            # 560 locuteurs : moteur séparé absent, refus typé
            # avant approbation (wave42 inchangé pour 560).
            from yourcut.mcp.wave42_engines import refusal_message
            raise CanonicalToolError(
                "engine_unavailable",
                refusal_message(params["separation_task"]))
        if name == "audio_dialogue_restore_create" and params.get(
                "register_stems_as_timeline_assets") and params.get(
                "separation_task", "restore_dialogue") == \
                "restore_dialogue":
            # Amélioration bornée audiosep : l'enregistrement en
            # assets timeline ne vise que les stems de séparation,
            # refus typé avant approbation sinon.
            raise _invalid(
                "audio_dialogue_restore_create : "
                "register_stems_as_timeline_assets seulement "
                "avec une separation_task de séparation "
                "(532-536/653), pas restore_dialogue")
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("audio", "video"))
        if not _probe(assets["source"][2]).audio_codec:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste audio.")
        if name == "audio_dialogue_restore_create":
            # Wave6 AUDIO-SEP : tâches centre = stéréo requise,
            # refus typé avant approbation si mono.
            from yourcut.mcp.audiosep_wave6 import (
                STEREO_TASKS, audio_channels)
            if params.get("separation_task") in STEREO_TASKS \
                    and audio_channels(assets["source"][2]) < 2:
                raise CanonicalToolError(
                    "stereo_required",
                    "Séparation centre (532/534/535/653) : "
                    "source stéréo requise, asset mono refusé "
                    "avant approbation, rien n'a été produit.")
            bound = _probe(assets["source"][2]).duration_s
            _explicit_window(params, "noise", bound, name)
            _explicit_window(params, "voice", bound, name)
        if name == "audio_normalize_create" \
                and _loudnorm_stats(assets["source"][2]) is None:
            raise CanonicalToolError(
                "loudness_unmeasurable",
                "Loudness de l'asset non mesurable (silence ?) : "
                "normalisation impossible, aucune approbation "
                "demandée.")
    elif name == "thumbnail_generate":
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("video",))
        probe = _probe(assets["source"][2])
        if not probe.video_codec or not probe.width:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste vidéo.")
        if params["at_ms"] > probe.duration_s * 1000:
            raise _invalid(
                f"thumbnail_generate : at_ms {params['at_ms']} "
                f"au-delà de la durée de l'asset "
                f"({probe.duration_s:.3f} s)")
        # Lot wave2-x09 (786/787/790/791) : combinaison refusée
        # avant approbation, jamais un effet silencieusement ignoré.
        if params.get("format") in ("apng", "tiff", "exr",
                                    "openexr") and params.get(
                "camera_effect", "none") != "none":
            raise _invalid(
                "thumbnail_generate : format apng/tiff/exr/openexr "
                "seulement avec camera_effect=none")
        # Lot wave50-34 : masque utilisateur validé avant approbation.
        if params.get("mask_asset_id"):
            if params.get("camera_effect") not in (
                    "background_blur", "foreground_blur",
                    "depth_of_field"):
                raise _invalid(
                    "thumbnail_generate : mask_asset_id seulement "
                    "avec background_blur/foreground_blur/"
                    "depth_of_field")
            assets["mask"] = _resolve_asset(
                bundle, doc, params["mask_asset_id"],
                ("video", "image"))
            mask_probe = _probe(assets["mask"][2])
            if not mask_probe.video_codec or not mask_probe.width:
                raise CanonicalToolError(
                    "media_unreadable",
                    "Asset masque sans piste vidéo/image.")
    elif name == "render_batch_create":
        seen = set()
        for item in params["items"]:
            clean, _priority = _batch_item_clean(
                params["project_id"], params["expected_revision"],
                item)
            # 868/869 : chaque projet/séquence du lot est relu et
            # sa révision vérifiée avant approbation (tout-ou-
            # rien) ; profondeur vs codec du preset idem.
            if clean["project_id"] != params["project_id"] \
                    or clean["expected_revision"] != \
                    params["expected_revision"]:
                _item_bundle, _item_doc = _find_bundle(
                    root, clean["project_id"])
                _check_revision(_item_doc,
                                clean["expected_revision"])
            if clean.get("color_depth") is not None:
                from yourcut.mcp.jobs_render import (
                    color_depth_error, resolve_render_preset)
                _preset = resolve_render_preset(
                    root, clean["preset_id"])
                _depth_error = color_depth_error(
                    _preset.video_codec, clean["color_depth"])
                if _depth_error:
                    raise CanonicalToolError(
                        "color_depth_unsupported", _depth_error)
            fingerprint = _check_user_preset_exists(
                root, clean["preset_id"])
            if fingerprint is not None:
                frozen = item.get("preset_sha256")
                if frozen is None:
                    # Avant approbation : figer dans les params hashés.
                    item["preset_sha256"] = fingerprint
                elif frozen != fingerprint:
                    raise CanonicalToolError(
                        "preset_changed_since_approval",
                        "render_batch_create : le preset utilisateur "
                        f"{clean['preset_id']} a changé depuis "
                        "l'approbation, lot refusé.")
            key = json.dumps(item, sort_keys=True)
            if key in seen:
                raise _invalid("render_batch_create : item dupliqué "
                               "dans le lot")
            seen.add(key)
    elif name == "lut_apply":
        # Vague 5 : requête typée fermée effectcraft_color_ops
        # (ids opaques, asset != LUT, intensity bornée) avant
        # résolution/approbation.
        from yourcut.mcp.effectcraft_color_ops import (
            EffectcraftColorError, LutApplyRequest)
        try:
            LutApplyRequest(params["project_id"], params["asset_id"],
                            params["lut_asset_id"],
                            params.get("intensity", 1.0))
        except EffectcraftColorError as exc:
            raise CanonicalToolError(exc.code, str(exc)) from exc
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("video", "image"))
        assets["lut"] = _resolve_asset(
            bundle, doc, params["lut_asset_id"], ("lut",))
        _parse_cube(assets["lut"][2])
        probe = _probe(assets["source"][2])
        if not probe.video_codec or not probe.width:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste vidéo/image.")
    elif name == "color_match_apply":
        # Lot wave50-34 : mode auto (654, sans référence) ou
        # shot_match (655, 1 à 8 plans de référence). Mode inféré
        # et figé dans les params hashés avant approbation.
        references = []
        if params.get("reference_asset_id"):
            references.append(params["reference_asset_id"])
        for ref in params.get("reference_asset_ids") or []:
            if ref not in references:
                references.append(ref)
        params["reference_asset_ids"] = references[1:] \
            if references else []
        if references:
            params["reference_asset_id"] = references[0]
        params.setdefault(
            "mode", "shot_match" if references else "auto")
        if params["mode"] == "auto" and references:
            raise _invalid(
                "color_match_apply mode=auto : aucune référence "
                "(utiliser mode=shot_match pour correspondre "
                "à des plans)")
        if params["mode"] == "shot_match" and not references:
            raise _invalid(
                "color_match_apply mode=shot_match : "
                "reference_asset_id requis")
        if params["asset_id"] in references:
            raise _invalid("color_match_apply : source et référence "
                           "doivent être des assets distincts")
        if params["mode"] == "shot_match":
            from yourcut.mcp.effectcraft_color_ops import (
                ColorMatchRequest, EffectcraftColorError)
            try:
                ColorMatchRequest(
                    params["project_id"], params["asset_id"],
                    references[0], params.get("at_ms", 0),
                    params.get("reference_at_ms", 0),
                    params.get("strength", 1.0))
            except EffectcraftColorError as exc:
                raise CanonicalToolError(exc.code, str(exc)) from exc
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("video", "image"))
        roles = [("source", "at_ms")]
        for index, ref in enumerate(references):
            role = "reference" if index == 0 else f"reference_{index}"
            assets[role] = _resolve_asset(
                bundle, doc, ref, ("video", "image"))
            roles.append((role, "reference_at_ms"))
        for role, at_key in roles:
            probe = _probe(assets[role][2])
            if not probe.video_codec or not probe.width:
                raise CanonicalToolError(
                    "media_unreadable",
                    f"Asset {role} sans piste vidéo/image.")
            if assets[role][0].get("kind") == "image" \
                    and params[at_key]:
                raise _invalid(
                    f"color_match_apply : {at_key} doit valoir 0 "
                    f"pour un asset image ({role})")
            if assets[role][0].get("kind") == "video" \
                    and params[at_key] > probe.duration_s * 1000:
                raise _invalid(
                    f"color_match_apply : {at_key} au-delà de la "
                    f"durée de l'asset {role}")
    elif name == "template_render_create":
        _check_template_engine()
        if params.get("motion_action") is not None:
            # Lot wave3-lot03 : motion local 378-384, validé et
            # défauts figés avant approbation ; .aep binaire =
            # refus engine_unavailable avant approbation.
            if params.get("template_id") or \
                    params.get("library_kind") or \
                    params.get("external_engine_action"):
                raise _invalid(
                    "template_render_create : motion_action XOR "
                    "template_id/library_kind/"
                    "external_engine_action")
            from yourcut.mcp.motion_wave3_lot03 import (
                MotionError, validate_motion_action)
            try:
                clean = validate_motion_action(
                    params["motion_action"])
            except MotionError as exc:
                raise CanonicalToolError(exc.code,
                                         exc.message_fr) from None
            params["motion_action"] = clean
            if clean.get("asset_id"):
                if clean["action"] == "dynamic_link":
                    # Empreinte relue sur le fichier réel : le
                    # hash déclaré peut justement avoir changé,
                    # donc résolution confinée sans contrôle hash.
                    asset = next(
                        (a for a in doc.get("assets") or []
                         if isinstance(a, dict)
                         and a.get("id") == clean["asset_id"]),
                        None)
                    if asset is None:
                        raise CanonicalToolError(
                            "asset_not_found",
                            f"Asset introuvable : "
                            f"{clean['asset_id']}.")
                    resolved = None
                    for relative in asset.get("paths") or []:
                        if not isinstance(relative, str) \
                                or Path(relative).is_absolute():
                            continue
                        candidate = bundle / relative
                        if candidate.is_symlink() \
                                or not candidate.is_file():
                            continue
                        if bundle.resolve() in \
                                candidate.resolve().parents:
                            resolved = candidate.resolve()
                            break
                    if resolved is None:
                        raise CanonicalToolError(
                            "asset_file_missing",
                            "Fichier asset introuvable dans le "
                            "bundle (lien dynamique).")
                    assets["motion"] = (asset, "", resolved)
                else:
                    assets["motion"] = _resolve_asset(
                        bundle, doc, clean["asset_id"],
                        ("texte", "image", "video", "audio",
                         "preset", "lut", "captions"))
                    if assets["motion"][2].suffix.lower() == ".aep":
                        raise CanonicalToolError(
                            "engine_unavailable",
                            "import_after_effects : .aep binaire "
                            "propriétaire non parsé localement "
                            "(aucun moteur Adobe) ; exporter en "
                            ".aepx (XML) ou Lottie JSON depuis "
                            "After Effects puis réimporter. "
                            "Rien n'a été inventé.")
            else:
                assets["motion"] = ({"motion": True}, "", bundle)
        elif params.get("library_kind"):
            # Lot wave50-34 : élément de bibliothèque locale.
            from yourcut.mcp.ai_library_ops import (
                AiLibraryError, catalog_item_exists, saved_entry,
                validate_composition_elements)
            if params.get("template_id"):
                raise _invalid(
                    "template_render_create : template_id XOR "
                    "library_kind/library_item_id")
            if not params.get("library_item_id"):
                raise _invalid(
                    "template_render_create : library_item_id "
                    "requis avec library_kind (voir template_list)")
            if not catalog_item_exists(
                    params["library_kind"],
                    params["library_item_id"], doc):
                raise _invalid(
                    "template_render_create : élément de "
                    "bibliothèque inconnu "
                    f"{params['library_kind']}/"
                    f"{params['library_item_id']} (voir "
                    "template_list library_kind=...)")
            try:
                params["composition_elements"] = \
                    validate_composition_elements(
                        params.get("composition_elements"))
            except AiLibraryError as exc:
                raise _invalid(str(exc)) from exc
            if params["composition_elements"] and \
                    params["library_kind"] != "compositions":
                raise _invalid(
                    "template_render_create : "
                    "composition_elements seulement pour "
                    "library_kind=compositions")
            saved = saved_entry(doc, params["library_kind"],
                                params["library_item_id"])
            asset_id = params.get("asset_id") or (
                saved.get("asset_id") if saved else None)
            if asset_id:
                params["asset_id"] = asset_id
                assets["library_asset"] = _resolve_asset(
                    bundle, doc, asset_id, ("image", "video"))
                probe = _probe(assets["library_asset"][2])
                if not probe.video_codec or not probe.width:
                    raise CanonicalToolError(
                        "media_unreadable",
                        "Asset bibliothèque sans image/vidéo.")
            if params["library_item_id"] == "user-asset" \
                    and not asset_id:
                raise _invalid(
                    "template_render_create : user-asset exige "
                    "asset_id (logo/sticker déjà dans le projet, "
                    "aucun asset tiers)")
            if params.get("save_to_library") \
                    and not (params.get("library_name") or "").strip():
                raise _invalid(
                    "template_render_create : save_to_library "
                    "exige library_name")
            assets["template"] = ({"library": True}, "", bundle)
        elif params.get("external_engine_action") is not None:
            # Lot wave41 : moteurs séparés, refus typé avant
            # approbation, non promouvable, rien rendu/déposé.
            if params.get("template_id") is not None:
                raise _invalid(
                    "template_render_create : template_id XOR "
                    "external_engine_action, pas les deux")
            from yourcut.mcp.external_engines import (
                refusal_message, validate_action)
            action = params["external_engine_action"]
            try:
                matrix_id = validate_action(action)
            except ValueError as exc:
                raise _invalid(str(exc)) from None
            if action.get("fallback") == "local" and matrix_id \
                    in (65, 76, 327, 335, 341):
                # Lot wave2-z06 : fallback local pur stdlib,
                # validé avant approbation sur le contenu réel.
                _check_local_fallback(bundle, doc, action,
                                      matrix_id, assets)
            elif action.get("procedural_fallback"):
                # Lot wave2-z07 : fallback local procédural réel
                # (330/331/332/343), image fixe seulement, validé
                # et pré-volé AVANT approbation ; défauts figés
                # dans les params hashés approuvés.
                from yourcut.mcp.procedural_fallback_z07 import (
                    preflight, validate_fallback)
                try:
                    clean = validate_fallback(action, matrix_id)
                except ValueError as exc:
                    raise _invalid(str(exc)) from None
                params["external_engine_action"] = clean
                roles = {}
                for role, key in (
                        ("asset", "asset_id"),
                        ("mask", "mask_asset_id"),
                        ("replacement", "replacement_asset_id"),
                        ("insert", "insert_asset_id")):
                    if clean.get(key):
                        try:
                            entry = _resolve_asset(
                                bundle, doc, clean[key],
                                ("image",))
                        except CanonicalToolError as exc:
                            if exc.code == "asset_kind_mismatch":
                                raise _invalid(
                                    "procedural_fallback : "
                                    f"{key} doit être une image "
                                    "fixe ; vidéo non promue par "
                                    "ce fallback procédural"
                                ) from None
                            raise
                        roles[role] = entry
                        assets[f"fallback_{role}"] = entry
                try:
                    preflight(
                        clean, matrix_id,
                        {role: entry[2]
                         for role, entry in roles.items()})
                except ValueError as exc:
                    raise _invalid(str(exc)) from None
                if matrix_id == 343 and (
                        (params.get("width") or 640) > 960
                        or (params.get("height") or 0) > 960):
                    raise _invalid(
                        "animation_3d procédural : rasterizer "
                        "logiciel borné à 960 px par côté "
                        "(Python pur) ; réduire width/height ou "
                        "utiliser Blender (template blender-*)")
                assets["template"] = ({"fallback": matrix_id},
                                      "", bundle)
            else:
                for key in ("asset_id", "mask_asset_id"):
                    if action.get(key):
                        _resolve_asset(
                            bundle, doc, action[key],
                            ("video", "image", "audio"))
                raise CanonicalToolError(
                    "engine_unavailable",
                    refusal_message(matrix_id))
        elif not params.get("template_id"):
            raise _invalid(
                "template_render_create : template_id ou "
                "library_kind+library_item_id ou "
                "external_engine_action requis")
        elif params["template_id"].startswith("blender-"):
            # 343 animation 3D : Blender processus séparé.
            if params.get("save_to_library"):
                raise _invalid(
                    "template_render_create : save_to_library "
                    "seulement avec library_kind")
            from yourcut.mcp.external_engines import (
                detect, refusal_message)
            texts = {t["name"]: t["value"]
                     for t in params.get("texts") or []}
            if set(texts) - {"title", "subtitle"} \
                    or not str(texts.get("title") or "").strip() \
                    or len(texts.get("title") or "") > 60 \
                    or len(texts.get("subtitle") or "") > 80:
                raise _invalid(
                    "template_render_create Blender : textes "
                    "title (requis, 60 max) et subtitle "
                    "(optionnel, 80 max) seulement")
            if not detect(343)["promotable"]:
                raise CanonicalToolError(
                    "engine_unavailable", refusal_message(343))
            assets["template"] = (None, "", bundle)
        else:
            if params.get("save_to_library"):
                raise _invalid(
                    "template_render_create : save_to_library "
                    "seulement avec library_kind")
            template = _template_doc(params["template_id"])
            _template_texts(template, params.get("texts") or [])
            if params["format"] not in (template.get("formats")
                                        or {}):
                raise _invalid(
                    "template_render_create : format absent "
                    "du template")
            assets["template"] = (template, "", bundle)
    elif name == "interchange_import":
        path = _confined_root_file(root, params["file"])
        parsed = _parse_interchange(
            path, params["format"], params["fps"])
        if params.get("apply"):
            # Tout-ou-rien vérifié AVANT approbation (et re-vérifié
            # à l'exécution via ce même _check_write).
            _interchange_apply_plan(doc, parsed)
        assets["interchange"] = (parsed, params["file"], path)
    elif name == "preset_create":
        if params["preset_id"] in _PRESET_IDS:
            raise _invalid("preset_create : id du catalogue fermé "
                           "insupprimable/inécrasable")
        if bool(params.get("width")) != bool(params.get("height")):
            raise _invalid("preset_create : width et height vont "
                           "ensemble")
        from yourcut.mcp.jobs_render import (
            preset_codec_combo_error, preset_encoding_error,
            preset_hdr_error)
        _base = get_preset(params["base_preset_id"])
        _combo = preset_codec_combo_error(
            params.get("container") or _base.container,
            params.get("video_codec") or _base.video_codec,
            params.get("audio_codec") or _base.audio_codec)
        if _combo:
            raise _invalid(f"preset_create : {_combo}")
        _encoding = preset_encoding_error(
            params.get("video_codec") or _base.video_codec,
            params.get("bitrate_mode") or _base.bitrate_mode,
            params.get("passes") or _base.passes,
            params.get("video_bitrate_mbps")
            if params.get("video_bitrate_mbps") is not None
            else _base.video_bitrate_mbps)
        if _encoding:
            raise _invalid(f"preset_create : {_encoding}")
        _hdr = preset_hdr_error(
            params.get("container") or _base.container,
            params.get("video_codec") or _base.video_codec,
            params.get("hdr_mode") or "off",
            params.get("max_cll_nits") or 1000,
            params.get("max_fall_nits") or 400)
        if _hdr:
            raise _invalid(f"preset_create : {_hdr}")
        # Lot wave47 (862/863) : fréquence audio bornée par codec,
        # refusée avant approbation si non rendable.
        from yourcut.mcp.encoding_engines import (
            audio_sample_rate_error)
        _rate = audio_sample_rate_error(
            params.get("audio_codec") or _base.audio_codec,
            params.get("audio_sample_rate_hz")
            if params.get("audio_sample_rate_hz") is not None
            else _base.audio_sample_rate_hz)
        if _rate:
            raise _invalid(f"preset_create : {_rate}")
        existing = _load_user_presets(root)
        if any(p.get("id") == params["preset_id"] for p in existing):
            raise CanonicalToolError(
                "preset_already_exists",
                f"Preset utilisateur déjà existant : "
                f"{params['preset_id']} (supprimer d'abord).")
        if len(existing) >= _USER_PRESETS_MAX:
            raise CanonicalToolError(
                "preset_store_full",
                f"Store de presets utilisateur plein "
                f"({_USER_PRESETS_MAX}).")
    elif name == "preset_delete":
        if not any(p.get("id") == params["preset_id"]
                   for p in _load_user_presets(root)):
            raise CanonicalToolError(
                "preset_not_found",
                f"Preset utilisateur introuvable : "
                f"{params['preset_id']} (le catalogue fermé est "
                "insupprimable).")
    elif name == "publish_metadata_generate":
        if (params.get("agent_approval_mode") is not None
                or params.get("approved_agent_task_ids")
                is not None) and params.get("ai_operation") != \
                "agents_orchestrate_run":
            raise _invalid(
                "agent_approval_mode/approved_agent_task_ids : "
                "réservés à agents_orchestrate_run (665).")
        if params.get("ai_operation"):
            # Lots 33/43 : validation complète avant demande
            # (assets confinés/hash, moteurs locaux sondés) ;
            # choix dérivés figés (ai_frozen/separate_frozen).
            # Lot 43 : refus moteur séparé émis ici, avant toute
            # demande d'approbation.
            from yourcut.mcp.agents_wave6 import (
                OPERATIONS as _WAVE6_OPS)
            if params["ai_operation"] in _WAVE6_OPS:
                from yourcut.mcp.agents_wave6 import (
                    AgentWave6Error,
                    validate_operation as _validate_wave6)
                try:
                    assets.update(_validate_wave6(
                        params, doc,
                        lambda aid, kinds: _resolve_asset(
                            bundle, doc, aid, kinds),
                        _probe))
                except AgentWave6Error as exc:
                    raise CanonicalToolError(
                        exc.code, exc.message_fr) from exc
                return bundle, doc, assets
            from yourcut.mcp.local_fallback_wave2_z09 import (
                OPERATIONS as _Z09_OPS)
            if params["ai_operation"] in _Z09_OPS:
                from yourcut.mcp.local_fallback_wave2_z09 import (
                    LocalFallbackError as _Z09Error,
                    validate_operation as _validate_z09)
                try:
                    assets.update(_validate_z09(
                        params, doc,
                        lambda aid, kinds: _resolve_asset(
                            bundle, doc, aid, kinds),
                        _probe))
                except _Z09Error as exc:
                    raise CanonicalToolError(
                        exc.code, exc.message_fr) from exc
                return bundle, doc, assets
            from yourcut.mcp.moteur_separe_lot43 import (
                OPERATIONS as _SEPARATE_OPS)
            if params["ai_operation"] in _SEPARATE_OPS:
                from yourcut.mcp.moteur_separe_lot43 import (
                    SeparateEngineError,
                    validate_operation as _validate_separate)
                try:
                    assets.update(_validate_separate(
                        params, doc,
                        lambda aid, kinds: _resolve_asset(
                            bundle, doc, aid, kinds),
                        _probe))
                except SeparateEngineError as exc:
                    raise CanonicalToolError(
                        exc.code, exc.message_fr) from exc
                return bundle, doc, assets
            from yourcut.mcp.local_fallback_wave2_y02 import (
                OPERATIONS as _Y02_OPS)
            if params["ai_operation"] in _Y02_OPS:
                from yourcut.mcp.local_fallback_wave2_y02 import (
                    LocalFallbackError,
                    validate_operation as _validate_y02)
                try:
                    assets.update(_validate_y02(
                        params, doc,
                        lambda aid, kinds: _resolve_asset(
                            bundle, doc, aid, kinds),
                        _probe))
                except LocalFallbackError as exc:
                    raise CanonicalToolError(
                        exc.code, exc.message_fr) from exc
                return bundle, doc, assets
            from yourcut.mcp.ai_local_lot33 import (
                AiLocalError, validate_operation)
            try:
                assets.update(validate_operation(
                    params, doc,
                    lambda aid, kinds: _resolve_asset(
                        bundle, doc, aid, kinds),
                    _probe))
            except AiLocalError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            if "many" in assets:
                assets["probes"] = {
                    aid: _probe(entry[2])
                    for aid, entry in assets["many"].items()}
                assets["durations"] = {
                    aid: (info.duration_s or 0.0)
                    for aid, info in assets["probes"].items()}
        # sinon : projet/révision déjà contrôlés, gabarit pur
    elif name == "publish_create":
        if params.get("mode") != "package_local" \
                or params.get("delivery") != "manual_upload":
            raise CanonicalToolError(
                "connector_unavailable",
                "publish_create n'exécute localement que le paquet "
                "préparé (P1-10 A) ; l'envoi direct exige un "
                "connecteur hôte + step-up en ligne, absents ici.")
        if not params["title"].strip():
            raise _invalid("publish_create.title : vide refusé")
        params["hashtags"] = [h.lstrip("#").strip()
                              for h in params.get("hashtags") or []]
        if any(not h for h in params["hashtags"]):
            raise _invalid("publish_create.hashtags : vide refusé")
        # Lot wave3-lot11 (900/903/913) : extras fermés validés
        # avant approbation (libellés publics sans URL/secret,
        # programmation future avec fuseau, aucun envoi auto).
        from yourcut.mcp.publish_local_wave3_lot11 import (
            Lot11Error, validate_publish_extras)
        try:
            assets["publish_extras"] = validate_publish_extras(
                params)
        except Lot11Error as exc:
            raise _invalid(str(exc)) from None
        # Lot36 (894-900/920) : défauts par plateforme + pré-vol.
        from yourcut.mcp.publish_tools import (
            PLATFORM_PRESETS, PublishToolError,
            check_package_limits, package_platform_limits)
        _limits = package_platform_limits(params["platform"])
        if _limits is None:
            raise CanonicalToolError(
                "platform_limits_unverified",
                f"Plateforme {params['platform']!r} hors "
                "catalogue paquet : refusé avant approbation.")
        if not params.get("preset_id"):
            params["preset_id"] = PLATFORM_PRESETS[
                params["platform"]]
        if not params.get("visibility"):
            params["visibility"] = (
                "private" if "private" in _limits["visibilities"]
                else _limits["visibilities"][0])
        from yourcut.export.publish import PublishError, PublishRequest
        try:
            PublishRequest(
                platform=params["platform"],
                account=params["account_id"],
                title=params["title"],
                description=params.get("description") or "",
                hashtags=tuple(params["hashtags"]),
                visibility=params.get("visibility") or "private",
                preset_id=params.get("preset_id")
                or "yourcut-youtube-1080p",
                project_revision=str(params["expected_revision"]))
        except PublishError as exc:
            raise _invalid(str(exc)) from exc
        assets["video"] = _resolve_export_artifact(
            bundle, params["artifact_id"],
            ("mp4", "mov", "webm", "mkv"))
        # Pré-vol limites sur l'artefact réel mesuré (920).
        _vpath, _vfmt, _vhash, _vsize = assets["video"]
        # Artefact réel sondé ; repli sidecar du rendu, sinon
        # pré-vol métadonnées seul dit tel quel (compat artefacts
        # anciens, hash déjà revérifié ci-dessus).
        _dur = _width = _height = None
        _fps = _vcodec = _acodec = None
        _probed = True
        try:
            _probe_report = _probe(_vpath)
            _dur = _probe_report.duration_s
            _width, _height = (_probe_report.width,
                               _probe_report.height)
            _fps = _probe_report.fps
            _vcodec = _probe_report.video_codec
            _acodec = _probe_report.audio_codec
        except CanonicalToolError:
            _probed = False
            try:
                _sidecar = json.loads(
                    (bundle / "exports"
                     / f"{params['artifact_id']}.json").read_text(
                        encoding="utf-8"))
                _art = _sidecar.get("artifact") or {}
                _dur = _art.get("duration_s")
                _width, _height = _art.get("width"), _art.get(
                    "height")
            except (OSError, ValueError):
                pass
        try:
            assets["preflight"] = check_package_limits(
                params, duration_s=_dur,
                file_size=_vsize, width=_width, height=_height)
        except PublishToolError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) \
                from None
        assets["preflight"]["artifact"] = {
            "format": _vfmt,
            "duration_s": round(_dur, 3)
            if isinstance(_dur, (int, float)) else None,
            "width": _width, "height": _height,
            "fps": _fps, "video_codec": _vcodec,
            "audio_codec": _acodec,
            "file_size": _vsize, "probed": _probed}
        # Wave6 publication 891-900 : métadonnées + format/
        # dimensions/codecs/fps/durée mesurés validés contre le
        # paquet plateforme dédié, refus avant approbation.
        from yourcut.mcp.publish_wave6 import (
            Wave6Error, package_spec, validate_measured,
            validate_metadata)
        try:
            validate_metadata(params)
            _validation = validate_measured(
                params["platform"], {
                    "format": _vfmt, "width": _width,
                    "height": _height, "fps": _fps,
                    "duration_s": _dur, "video_codec": _vcodec,
                    "audio_codec": _acodec,
                    "file_size": _vsize})
        except Wave6Error as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) \
                from None
        if _validation["issues"]:
            raise CanonicalToolError(
                "platform_limit_exceeded",
                "Paquet " + params["platform"] + " refusé avant "
                "approbation : " + " ; ".join(
                    _validation["issues"])
                + ". Rien n'est préparé ni envoyé.")
        _validation["probed"] = _probed
        assets["package_validation"] = _validation
        assets["package_spec"] = package_spec(params["platform"])
        if not _probed:
            assets["preflight"]["warnings_fr"] = [
                "Artefact non sondable par ffprobe : pré-vol "
                "durée/ratio non mesurés (hash revérifié), "
                "vérifier le fichier avant téléversement."]
        if params.get("thumbnail_artifact_id"):
            if params["thumbnail_artifact_id"] == params["artifact_id"]:
                raise _invalid(
                    "publish_create : miniature et vidéo distinctes")
            assets["thumbnail"] = _resolve_export_artifact(
                bundle, params["thumbnail_artifact_id"],
                ("png", "jpg", "jpeg", "webp"))
    elif name in ("audio_session_create", "audio_session_update",
                  "audio_bounce_create"):
        from yourcut.mcp import soundcraft_tools as _sc
        if name == "audio_bounce_create":
            # Vague 5 : même validation bounce_qa qu'à l'exécution,
            # AVANT demande d'approbation (combinaisons ignorées par
            # le moteur et plage > 4 h refusées sans approbation).
            # Validation pure (aucun moteur requis) : elle passe donc
            # avant le contrôle de présence du binaire, pour que des
            # paramètres invalides soient refusés comme tels même sur
            # un appareil sans SoundCraft.
            from yourcut.mcp.soundcraft_bounce_qa import (
                BounceQaError, validate_bounce_request)
            try:
                validate_bounce_request({
                    k: params.get(k) for k in (
                        "mode", "format", "bit_depth",
                        "loudness_preset", "normalize",
                        "start_s", "end_s")})
            except BounceQaError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
        if name == "audio_bounce_create" and params.get(
                "source_kind") == "atmos":
            # Lot wave2-z10 (802) : licence/moteur Dolby absents,
            # refus typé avant approbation, jamais étiqueté Atmos.
            raise CanonicalToolError(
                "engine_unavailable",
                "Dolby Atmos (MATRICE 802) : aucun moteur ni "
                "licence Dolby branché localement, refus typé non "
                "promouvable, aucune approbation demandée. "
                "Fallback local réel mesuré : "
                "source_kind=spatial (WAV 5.1 par canal, sans "
                "objets ni canaux hauteur, jamais étiqueté Atmos).")
        if name == "audio_bounce_create" and params.get(
                "source_kind") == "spatial":
            if params.get("format") != "wav" \
                    or params.get("mode") != "mix" \
                    or params.get("loudness_preset") \
                    or params.get("normalize") \
                    or params.get("start_s") is not None \
                    or params.get("end_s") is not None \
                    or not params.get("asset_id"):
                raise _invalid(
                    "audio_bounce_create source_kind=spatial : "
                    "format=wav, mode=mix, asset_id requis, sans "
                    "loudness_preset/normalize/start_s/end_s")
            assets["source"] = _resolve_asset(
                bundle, doc, params["asset_id"], ("audio", "video"))
            if not _probe(assets["source"][2]).audio_codec:
                raise CanonicalToolError(
                    "media_unreadable", "Asset sans piste audio.")
            return bundle, doc, assets
        if name == "audio_bounce_create" and params.get(
                "source_kind") in ("music", "sfx"):
            # Lot wave50-15 (602/603) : génération locale, aucun
            # binaire SoundCraft requis ; combinaisons non
            # supportées refusées avant approbation.
            if params.get("format") != "wav" \
                    or params.get("mode") != "mix" \
                    or params.get("loudness_preset") \
                    or params.get("normalize") \
                    or params.get("start_s") is not None \
                    or params.get("end_s") is not None:
                raise _invalid(
                    "audio_bounce_create source_kind=music|sfx : "
                    "format=wav, mode=mix, sans loudness_preset/"
                    "normalize/start_s/end_s seulement")
            return bundle, doc, assets
        if _sc.find_binary() is None:
            raise CanonicalToolError(
                "engine_unavailable",
                "Moteur SoundCraft absent sur cet appareil : "
                "aucune approbation demandée pour une action "
                "impossible.")
        if name == "audio_session_update":
            try:
                _sc.validate_operations(params["operations"], bundle=bundle)
            except _sc.SoundcraftError as exc:
                raise CanonicalToolError(exc.code,
                                         exc.message_fr) from exc
            for op in params["operations"]:
                if op.get("kind") == "clip_import":
                    assets[op["asset_id"]] = _resolve_asset(
                        bundle, doc, op["asset_id"],
                        ("audio", "video"))
                elif op.get("kind") in ("sampler_load", "midi_import"):
                    assets[op["asset_id"]] = _resolve_asset(
                        bundle, doc, op["asset_id"],
                        ("audio", "video", "midi", "other"))
    elif name in ("asset_proxy_create", "asset_proxy_toggle"):
        # L15 : validation complète avant demande (asset vidéo en
        # ligne au hash exact / proxy utilisable pour mode=proxy),
        # re-vérifiée à l'exécution par ce même _check_write.
        from yourcut.mcp.asset_proxy import (
            ProxyError, validate_create, validate_toggle)
        try:
            if name == "asset_proxy_create":
                clean = validate_create(root, params)
                # Figer la source exacte dans les params approuvés :
                # un asset substitué après approbation fait refuser
                # l'exécution (validate_create recompare le hash).
                params["source_sha256"] = clean["source_sha256"]
            else:
                validate_toggle(root, params)
        except ProxyError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc
    elif name == "multicam_create":
        # Sync mesurée AVANT approbation (et re-mesurée avant
        # exécution) : sync non fiable / pas de recouvrement =
        # refus typé, aucune demande déposée pour rien.
        from yourcut.mcp.multicam_ops import (
            MulticamError, plan_multicam)
        angles = []
        for asset_id in params["asset_ids"]:
            _asset, _rel, path = _resolve_asset(
                bundle, doc, asset_id, ("video",))
            probe = _probe(path)
            angles.append({
                "asset_id": asset_id, "path": path,
                "duration_ms": int(probe.duration_s * 1000),
                "has_video": bool(probe.video_codec),
                "has_audio": bool(probe.audio_codec)})
        try:
            assets["multicam_plan"] = plan_multicam(angles, params)
        except MulticamError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
    elif name == "captions_generate":
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("audio", "video"))
        if params.get("script_asset_id"):
            # 421 : script exact aligné par le moteur séparé.
            assets["script"] = _resolve_asset(
                bundle, doc, params["script_asset_id"],
                ("captions", "texte", "text"))
        if params.get("mode") == "supplied_transcript":
            # Lot wave6 transcription : pipeline depuis segments
            # fournis, validé (fournisseur, bornes média mesurées,
            # ordre/locuteurs, flite si doublage) avant approbation.
            from yourcut.mcp.transcription_wave6 import (
                TranscriptionError, validate_supplied)
            probe = _probe(assets["source"][2])
            if not probe.audio_codec:
                raise CanonicalToolError(
                    "media_unreadable", "Asset sans piste audio.")
            try:
                validate_supplied(
                    params, int(round(probe.duration_s * 1000)))
            except TranscriptionError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            return bundle, doc, assets
        if params.get("mode", "captions") == "captions" and \
                params.get("task") not in (
                    "transcribe", "speech_recognize",
                    "captions_generate", "captions_auto"):
            # 560/663/608/1305 automatiques : moteur séparé absent.
            raise CanonicalToolError(
                "engine_unavailable",
                f"task={params.get('task')} automatique : moteur "
                f"séparé non provisionné sur cette machine "
                f"(aucun ASR local mesuré) ; utiliser "
                f"mode=supplied_transcript avec "
                f"transcript_segments fournis. Non promu, "
                f"aucun cloud.")
        if params.get("mode") == "text_sync_voice":
            # Lot wave2-z06 (421) : fallback local, WAV + script
            # exact validés avant approbation, aucun probe externe.
            from yourcut.mcp.local_fallback_z06 import (
                FallbackError, sync_text_voice)
            if assets["source"][0].get("kind") != "audio":
                raise _invalid("text_sync_voice : asset audio WAV "
                               "requis en fallback local")
            try:
                sync_text_voice(
                    assets["source"][2].read_bytes(),
                    params.get("script_text") or "")
            except FallbackError as exc:
                raise _invalid(str(exc)) from None
            return bundle, doc, assets
        if params.get("mode", "captions") == "captions":
            # Moteur séparé absent = refus engine_unavailable
            # avant tout probe média (421, non promouvable).
            _captions_provisioning(
                params.get("model") or "small",
                params.get("task") or "captions_generate")
        if not _probe(assets["source"][2]).audio_codec:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste audio.")
        if params.get("mode", "captions") == "captions":
            pass
        else:
            # Lot wave50-15 (613/616/621/622) : aucun modèle
            # requis, mots horodatés validés avant approbation.
            from yourcut.mcp.ai_generate_ops import (
                AiGenerateError, validate_words)
            if params["mode"] != "auto_edit" \
                    or params.get("words"):
                try:
                    validate_words(params.get("words"))
                except AiGenerateError as exc:
                    raise _invalid(str(exc)) from exc
            for idx in params.get("remove_word_indexes") or []:
                if idx >= len(params.get("words") or []):
                    raise _invalid(
                        "captions_generate : remove_word_indexes "
                        "hors des mots fournis")
            params.setdefault(
                "track_id",
                "A1" if assets["source"][0].get("kind") == "audio"
                else "V1")
    elif name == "voice_synthesize":
        if params.get("task", "synthesize") == "ai_dubbing":
            # Wave42 608 : chaîne doublage absente, refus typé
            # avant approbation (la TTS seule ne suffit pas).
            from yourcut.mcp.wave42_engines import refusal_message
            raise CanonicalToolError(
                "engine_unavailable", refusal_message("ai_dubbing"))
        if not params["text"].strip():
            raise _invalid("voice_synthesize : texte vide")
        if params.get("engine") == "local_formant":
            from yourcut.mcp.ai_generate_ops import (
                FLITE_VOICES, flite_available)
            if params["voice_id"] not in FLITE_VOICES:
                raise _invalid(
                    "voice_synthesize local_formant : voice_id "
                    "fermé kal/kal16/awb/rms/slt")
            if params["language"].split("-")[0] != "en":
                raise CanonicalToolError(
                    "engine_unavailable",
                    "Voix locale formant : anglais seulement "
                    "(libflite) ; pour le français, provisionner "
                    "Kokoro ff_siwis côté hôte. Aucun cloud.")
            if not flite_available():
                raise CanonicalToolError(
                    "engine_unavailable",
                    "libflite absent de ffmpeg sur cet appareil : "
                    "provisionner Kokoro côté hôte, aucun cloud.")
            return bundle, doc, assets
        if params.get("engine") == "clone_authorized":
            # 606 : jamais de consentement déclaré par l'IA.
            if not params.get("reference_asset_id") \
                    or not params.get("voice_profile_id"):
                raise _invalid(
                    "voice_synthesize clone_authorized : "
                    "reference_asset_id et voice_profile_id "
                    "requis")
            assets["reference"] = _resolve_asset(
                bundle, doc, params["reference_asset_id"],
                ("audio",))
            if params.get("consent_asset_id"):
                # Wave6 606 : porte + mesure, aucun audio cloné.
                assets["consent"] = _resolve_asset(
                    bundle, doc, params["consent_asset_id"],
                    ("texte", "preset", "captions"))
                if params.get("source_asset_id"):
                    assets["source"] = _resolve_asset(
                        bundle, doc, params["source_asset_id"],
                        ("audio",))
                from yourcut.mcp.voix_ae_wave6 import (
                    VoixAeError, validate_clone_consent)
                try:
                    assets["consent_info"] = validate_clone_consent(
                        assets["consent"][2], assets["reference"][2],
                        params["voice_profile_id"])
                except VoixAeError as exc:
                    raise CanonicalToolError(
                        exc.code, exc.message_fr) from None
                return bundle, doc, assets
            raise CanonicalToolError(
                "engine_unavailable",
                "Clonage vocal refusé honnêtement : il exige un "
                "consentement signé v3 lié au hash de la "
                "référence ET un runner Pocket, tous deux "
                "provisionnés par l'hôte hors MCP (absents ici). "
                "L'IA ne peut pas déclarer l'autorisation en "
                "paramètre ; aucun audio produit.")
        _voice_provisioning()
        from yourcut.engines.voice.catalog import get_kokoro_voice
        try:
            voice = get_kokoro_voice(params["voice_id"])
        except ValueError:
            raise _invalid("voice_synthesize : voice_id hors "
                           "catalogue Kokoro fermé") from None
        if voice.language != params["language"].split("-")[0]:
            raise _invalid("voice_synthesize : la langue ne "
                           "correspond pas à la voix Kokoro choisie")
        if not params["text"].strip():
            raise _invalid("voice_synthesize : texte vide")
    return bundle, doc, assets


def validate_write_params(name: str, root: str | Path,
                          args: Mapping[str, Any]) -> dict:
    """Paramètres exacts figés pour la demande d'approbation signée.

    Schéma fermé + défauts effectifs remplis (le hash approuvé couvre
    les valeurs réellement exécutées) + contrôles métier : aucune
    demande n'est déposée pour une action impossible.
    """
    short = name.removeprefix("yourcut.")
    if short not in WRITE_BRANCHED:
        raise CanonicalToolError(
            "tool_not_available",
            f"yourcut.{short} n'est pas une écriture canonique "
            "branchée.")
    clean = _validate(short, dict(args))
    params = {k: v for k, v in clean.items()
              if k not in ("approval_request_id", "idempotency_key")}
    for key, value in _WRITE_DEFAULTS[short].items():
        params.setdefault(key, value)
    _check_write(short, Path(root), params)
    return params


def _publish_artifact(bundle: Path, tool: str, params: dict,
                      produced: Path, kind: str, fmt: str,
                      measurements: dict) -> dict:
    """Publication atomique dans <bundle>/exports/, id + sha256."""
    digest = _sha256_file(produced)
    seed = json.dumps({"tool": tool, "params": params,
                       "sha256": digest}, sort_keys=True)
    artifact_id = "art_" + hashlib.sha256(
        seed.encode("utf-8")).hexdigest()[:24]
    exports = bundle / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    # Wave42 : fmt=json entrerait en collision avec le sidecar
    # <artifact_id>.json (le sidecar écrasait l'artefact, hash
    # déclaré ne correspondant plus au fichier). Le fichier réel
    # devient <artifact_id>.artifact.json, nommé par file_name au
    # sidecar (convention déjà lue par _resolve_export_artifact).
    file_name = (f"{artifact_id}.artifact.json" if fmt == "json"
                 else f"{artifact_id}.{fmt}")
    final = exports / file_name
    fd, tmp_name = tempfile.mkstemp(dir=exports, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as out, produced.open("rb") as src:
            shutil.copyfileobj(src, out)
        os.replace(tmp_name, final)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    artifact = {"artifact_id": artifact_id, "kind": kind,
                "format": fmt, "sha256": "sha256:" + digest,
                "size_bytes": final.stat().st_size}
    if fmt == "json":
        artifact["file_name"] = file_name
    sidecar = {"tool": f"yourcut.{tool}", "params": params,
               "artifact": artifact, "measurements": measurements}
    if fmt == "json":
        sidecar["file_name"] = file_name
    # Convention unique vague50 : artefact JSON en
    # {id}.artifact.json, sidecar toujours {id}.json (aucun
    # écrasement, hash annoncé = fichier relu).
    sidecar_name = f"{artifact_id}.json"
    (exports / sidecar_name).write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return artifact


def _register_stem_timeline_assets(bundle: Path, params: dict,
                                   stem_files: list,
                                   artifacts: list) -> tuple:
    """Enregistre les stems comme assets audio du projet.

    Amélioration bornée audiosep (optionnel, défaut non) : copie
    atomique vérifiée par hash sous ``media/stems/<sha256>.wav``,
    entrée ``assets[]`` kind audio/audio_only avec probe de
    provenance, révision +1. Aucun clip posé automatiquement :
    les assets sont utilisables sur la timeline (plan/asset_list),
    sans doublon audio surprise. Le document est relu sur disque
    et la révision revérifiée avant écriture (la séparation peut
    durer) ; conflit = refus typé, stems exports/ déjà publiés
    restent des artefacts détachés déclarés.
    Retourne ``(ids par nom de stem, nouvelle révision)``.
    """
    doc_path = bundle / "yourcut.json"
    try:
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CanonicalToolError(
            "project_unreadable",
            "Projet illisible avant enregistrement des stems : "
            f"{exc}") from None
    if not isinstance(doc, dict) \
            or doc.get("project_id") != params["project_id"]:
        raise CanonicalToolError(
            "project_not_found",
            "Projet incohérent avant enregistrement des stems.")
    _check_revision(doc, params["expected_revision"])
    stems_dir = bundle / "media" / "stems"
    stems_dir.mkdir(parents=True, exist_ok=True)
    if stems_dir.is_symlink():
        raise CanonicalToolError(
            "asset_offline",
            "Dossier media/stems symbolique refusé.")
    assets = doc.get("assets")
    if not isinstance(assets, list):
        assets = []
        doc["assets"] = assets
    by_id = {a.get("id"): a for a in assets
             if isinstance(a, dict)}
    ids = {}
    for (stem_name, stem_path, stats), artifact in zip(
            stem_files, artifacts):
        digest = artifact["sha256"].removeprefix("sha256:")
        if _sha256_file(stem_path) != digest:
            raise CanonicalToolError(
                "asset_hash_mismatch",
                f"Stem {stem_name} altéré avant enregistrement : "
                "refusé.")
        relative = f"media/stems/{digest}.wav"
        target = bundle / relative
        if target.is_symlink():
            raise CanonicalToolError(
                "asset_offline",
                f"Cible stem {stem_name} symbolique refusée.")
        if not target.is_file() or _sha256_file(target) != digest:
            fd, tmp_name = tempfile.mkstemp(
                dir=stems_dir, prefix=".tmp-stem-")
            try:
                with os.fdopen(fd, "wb") as out, \
                        stem_path.open("rb") as src:
                    shutil.copyfileobj(src, out)
                os.replace(tmp_name, target)
            except BaseException:
                Path(tmp_name).unlink(missing_ok=True)
                raise
        asset_id = f"asset_stem_{stem_name}_{digest[:16]}"
        entry = {
            "id": asset_id, "kind": "audio", "audio_only": True,
            "display_name": f"Stem {stem_name} "
                            f"({params['separation_task']})",
            "sha256": digest, "paths": [relative],
            "probe": {"source": "audiosep_wave6",
                      "separation_task":
                          params["separation_task"],
                      "stem": stem_name,
                      "source_asset_id": params["asset_id"],
                      "artifact_id": artifact["artifact_id"],
                      "sample_rate": 32000, "channels": 2,
                      **stats}}
        existing = by_id.get(asset_id)
        if existing is None:
            assets.append(entry)
            by_id[asset_id] = entry
        elif existing.get("sha256", "").removeprefix(
                "sha256:") != digest:
            raise CanonicalToolError(
                "asset_hash_mismatch",
                f"Asset stem {stem_name} déjà présent avec un "
                "autre hash : refusé.")
        else:
            existing.update(entry)
        ids[stem_name] = asset_id
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        and not isinstance(revision, bool) else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_audiosep_stems_{new_revision}",
            "revision_after": new_revision,
            "label": "Stems audiosep enregistrés comme assets "
                     "timeline",
            "created_at": datetime.now(timezone.utc).isoformat()})
    fd, tmp_name = tempfile.mkstemp(
        dir=bundle, prefix=".tmp-yourcut-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(doc, out, ensure_ascii=False, indent=1)
        os.replace(tmp_name, doc_path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    return ids, new_revision


def execute_write(name: str, root: str | Path, params: Mapping[str, Any],
                  *, render_starter: Optional[Callable] = None,
                  render_canceller: Optional[Callable] = None) -> dict:
    """Exécuteur d'une écriture canonique **déjà approuvée signée**.

    Appelé uniquement par le serveur local comme exécuteur de
    ``agent_loop.execute_approved_action`` (assertion Ed25519
    vérifiée, jti brûlé avant exécution). Re-contrôle révision et
    assets au moment d'exécuter. ``render_starter(clean_item, index)``
    démarre un job render approuvé (render_batch_create).
    """
    short = name.removeprefix("yourcut.")
    if short not in WRITE_BRANCHED:
        raise CanonicalToolError(
            "tool_not_available",
            f"yourcut.{short} n'est pas une écriture canonique "
            "branchée.")
    root = Path(root)
    params = dict(params)
    bundle, _doc, assets = _check_write(short, root, params)
    project_id = params["project_id"]

    if short == "render_batch_create":
        if render_starter is None:
            raise CanonicalToolError(
                "engine_unavailable",
                "render_batch_create : démarreur de jobs render "
                "absent côté serveur.")
        # Tous les items validés (preset user-* résolu) AVANT le
        # premier démarrage : un item invalide ne laisse aucun job.
        prepared = []
        for item in params["items"]:
            clean, priority = _batch_item_clean(
                project_id, params["expected_revision"], item)
            _check_user_preset_exists(root, clean["preset_id"])
            prepared.append((clean, priority))
        jobs = []
        for index, (clean, priority) in enumerate(prepared):
            try:
                jobs.append(render_starter(
                    {**clean, "priority": priority}, index))
            except Exception as exc:
                # Rollback partiel : annuler les jobs déjà démarrés
                # (best effort déclaré), rapporter lesquels, jamais
                # d'échec muet laissant des rendus orphelins.
                started_ids = [j.get("job_id") for j in jobs
                               if isinstance(j, dict)
                               and j.get("job_id")]
                # Vague 5 : classement honnête render_export_ops —
                # annulé seulement si statut cancelled prouvé ;
                # running/queued = demande, terminal = déjà fini
                # (résultat existant), le reste = à vérifier.
                from yourcut.mcp.render_export_ops import (
                    format_batch_partial_failure, rollback_started_jobs)
                rollback = rollback_started_jobs(
                    started_ids, render_canceller)
                code = getattr(exc, "code", "engine_failed")
                detail = getattr(exc, "message", None) \
                    or getattr(exc, "message_fr", None) or str(exc)
                raise CanonicalToolError(
                    "render_batch_partial_failure",
                    format_batch_partial_failure(
                        index=index, code=code, detail=detail,
                        started_ids=started_ids,
                        rollback=rollback)) from exc
        return {"project_id": project_id,
                "project_ids": sorted({
                    clean["project_id"]
                    for clean, _p in prepared}),
                "jobs": jobs,
                "total": len(jobs),
                "message_fr": "Lot de rendus démarré en jobs "
                              "persistants : suivre avec "
                              "yourcut.job_status, annuler avec "
                              "yourcut.job_cancel."}

    # -- vague 4 -----------------------------------------------------
    if short in ("lut_apply", "color_match_apply"):
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="grade-"))
        source_asset, _rel, source_path = assets["source"]
        kind = source_asset.get("kind")
        probe = _probe(source_path)
        if short == "lut_apply":
            parsed = _parse_cube(assets["lut"][2])
            produced = _apply_cube(
                source_path, assets["lut"][2], params["intensity"],
                work, kind, bool(probe.audio_codec))
            measurements = {
                "lut_asset_id": params["lut_asset_id"],
                "lut_title": parsed["title"],
                "lut_size_3d": parsed["size_3d"],
                "intensity": params["intensity"],
                "width": probe.width, "height": probe.height,
                "duration_s": probe.duration_s,
                "unverified": ["rendu couleur non comparé "
                               "perceptuellement"]}
            artifact_kind = "lut_applied"
        else:
            before = _sample_frame_stats(source_path, params["at_ms"])
            if params.get("mode") == "auto":
                # 654 : correction automatique sans référence.
                from yourcut.mcp.ai_library_ops import (
                    auto_color_affine)
                affine, auto_info = auto_color_affine(
                    before, params["strength"])
                reference = None
                reference_stats = []
            else:
                # 655 : correspondance des plans (moyenne des
                # statistiques de tous les plans de référence).
                ref_roles = [r for r in assets
                             if r == "reference"
                             or r.startswith("reference_")]
                reference_stats = [
                    _sample_frame_stats(
                        assets[role][2],
                        params["reference_at_ms"])
                    for role in sorted(ref_roles)]
                reference = {
                    "mean_rgb": [round(sum(
                        s["mean_rgb"][c] for s in reference_stats)
                        / len(reference_stats), 3)
                        for c in range(3)],
                    "std_rgb": [round(sum(
                        s["std_rgb"][c] for s in reference_stats)
                        / len(reference_stats), 3)
                        for c in range(3)],
                    "shots": len(reference_stats)}
                affine = []
                for channel in range(3):
                    gain = (reference["std_rgb"][channel]
                            / max(before["std_rgb"][channel], 1.0))
                    gain = min(4.0, max(0.25, gain))
                    offset = (reference["mean_rgb"][channel]
                              - gain * before["mean_rgb"][channel]
                              ) / 255.0
                    strength = params["strength"]
                    affine.append((1.0 + (gain - 1.0) * strength,
                                   offset * strength))
                auto_info = {}
            cube_path = work / "match.cube"
            _write_affine_cube(cube_path, affine)
            produced = _apply_cube(
                source_path, cube_path, 1.0, work, kind,
                bool(probe.audio_codec))
            after = _sample_frame_stats(produced, params["at_ms"])
            measurements = {
                "mode": params.get("mode"),
                "method": auto_info.get(
                    "method",
                    "moyenne/écart-type par canal (affine, "
                    "LUT .cube 17^3 générée)"),
                "strength": params["strength"],
                "before": before, "reference": reference,
                "reference_shots": reference_stats,
                "after": after,
                "neutral_spread_after": round(
                    max(after["mean_rgb"]) - min(after["mean_rgb"]),
                    3),
                "affine_gain_offset": [
                    [round(a, 6), round(b, 6)] for a, b in affine],
                **{k: v for k, v in auto_info.items()
                   if k not in ("method", "unverified")},
                "unverified": auto_info.get(
                    "unverified",
                    ["correspondance statistique globale, "
                     "pas un étalonnage perceptuel ni par zone"])}
            artifact_kind = ("color_auto_corrected"
                             if params.get("mode") == "auto"
                             else "color_matched")
        fmt = "mp4" if kind == "video" else "png"
        artifact = _publish_artifact(
            bundle, short, params, produced, artifact_kind, fmt,
            measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "template_render_create" and \
            params.get("motion_action"):
        # Lot wave3-lot03 : motion local 378-384, artefact réel.
        from yourcut.mcp.motion_wave3_lot03 import (
            MotionError, run_motion_action)
        clean = params["motion_action"]
        width = params.get("width") or 640
        height = params.get("height") or round(width * 9 / 16)
        if width * height > 4_000_000:
            raise _invalid("motion_action : canvas > 4 Mpx")
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="w3l03-"))
        asset_path = assets["motion"][2] \
            if clean.get("asset_id") else None
        try:
            produced, fmt, measurements = run_motion_action(
                clean, work, width=width, height=height,
                bundle=bundle, asset_path=asset_path)
        except MotionError as exc:
            raise CanonicalToolError(exc.code,
                                     exc.message_fr) from None
        artifact = _publish_artifact(
            bundle, short, params, produced,
            f"motion_{clean['action']}", fmt, measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "template_render_create" and (
            params.get("external_engine_action") or {}
            ).get("fallback") == "local":
        # Lot wave2-z06 : artefact réel du fallback local.
        from yourcut.mcp.local_fallback_z06 import (
            FallbackError, animate_character, composite_nodes,
            convert_media, depth_map, render_wireframe)
        action = params["external_engine_action"]
        width = params.get("width") or 640
        height = params.get("height") or round(width * 9 / 16)
        if width * height > 4_000_000:
            raise _invalid("fallback local : canvas > 4 Mpx")
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="z06-"))
        try:
            if action["action"] == "model3d_import":
                from yourcut.core.model3d import parse_model3d
                model = parse_model3d(
                    assets["fallback_source"][2].read_bytes())
                data, measurements = render_wireframe(
                    model, width, height)
                fmt, kind = "png", "model3d_preview"
            elif action["action"] == "media_convert":
                data, fmt, measurements = convert_media(
                    assets["fallback_source"][2].read_bytes(),
                    action.get("target") or {})
                kind = "media_converted"
            elif action["action"] == "composite_node_graph_apply":
                data, measurements = composite_nodes(
                    action.get("nodes") or [],
                    action.get("edges") or [], width, height)
                fmt, kind = "png", "composite_nodes"
            elif action["action"] == "depth_reconstruct":
                data, measurements = depth_map(
                    assets["fallback_source"][2].read_bytes())
                fmt, kind = "png", "depth_map"
            elif action["action"] == "animation_character":
                data, measurements = animate_character(
                    action.get("character") or {}, width, height)
                fmt, kind = "png", "character_animation"
            else:
                raise _invalid("fallback local : action hors lot "
                               "wave2-z06")
        except FallbackError as exc:
            raise _invalid(str(exc)) from None
        produced = work / f"fallback.{fmt}"
        produced.write_bytes(data)
        artifact = _publish_artifact(
            bundle, short, params, produced, kind, fmt,
            measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "template_render_create" and str(
            params.get("template_id") or "").startswith("blender-"):
        # 343 : séquence PNG alpha Blender (processus séparé,
        # template allowlisté) publiée en zip dans le bundle.
        # _check_write a déjà refusé si Blender est absent.
        from yourcut.engines.blender.engine import (
            BlenderEngine, BlenderError)
        from yourcut.engines.blender.types import BlenderJob
        jobs_root = root / ".yourcut-mcp" / "engine-jobs" / "blender"
        jobs_root.mkdir(parents=True, exist_ok=True)
        texts = {t["name"]: t["value"]
                 for t in params.get("texts") or []}
        resolution = {"landscape_16_9": "720p",
                      "portrait_9_16": "vertical-1080x1920",
                      "square_1_1": "square-1080"}[params["format"]]
        engine_template = params["template_id"].removeprefix(
            "blender-")
        try:
            result = BlenderEngine(jobs_root).run(BlenderJob(
                template_id=engine_template,
                title=texts["title"].strip(),
                subtitle=(texts.get("subtitle") or "").strip(),
                output_name="frames",
                resolution_id=resolution, frames=48, fps=30))
        except (BlenderError, ValueError) as exc:
            raise CanonicalToolError(
                "engine_failed",
                f"Animation 3D Blender échouée : {exc}") from exc
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="out-"))
        produced = work / "blender-frames.zip"
        with zipfile.ZipFile(produced, "w",
                             zipfile.ZIP_DEFLATED) as archive:
            for frame in result.frame_files:
                archive.write(frame, Path(frame).name)
        measurements = {
            "matrix_id": 343, "engine": "blender",
            "blender_version": result.blender_version,
            "template_id": result.template_id,
            "frames": result.frames, "width": result.width,
            "height": result.height,
            "alpha_min": result.alpha_min,
            "alpha_max": result.alpha_max,
            "duration_ms": result.duration_ms}
        artifact = _publish_artifact(
            bundle, short, params, produced, "animation_3d",
            "zip", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "template_render_create":
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="tpl-"))
        if (params.get("external_engine_action") or {}).get(
                "procedural_fallback"):
            # Lot wave2-z07 : fallback local procédural réel
            # (330/331/332/343), artefact + mesures pixel publiés.
            from yourcut.mcp.external_engines import (
                EXTERNAL_ACTIONS)
            from yourcut.mcp.procedural_fallback_z07 import (
                run_fallback)
            action = params["external_engine_action"]
            matrix_id = EXTERNAL_ACTIONS[action["action"]][0]
            paths = {
                role: assets[f"fallback_{role}"][2]
                for role in ("asset", "mask", "replacement",
                             "insert")
                if f"fallback_{role}" in assets}
            width = params.get("width") or 640
            height = params.get("height") or (
                round(width * 9 / 16)
                if params["format"] == "landscape_16_9" else
                round(width * 16 / 9)
                if params["format"] == "portrait_9_16" else width)
            try:
                produced, fmt, measurements = run_fallback(
                    action, matrix_id, paths, work,
                    width=width, height=height)
            except ValueError as exc:
                raise _invalid(str(exc)) from None
            artifact = _publish_artifact(
                bundle, short, params, produced,
                f"procedural_fallback_{matrix_id}", fmt,
                measurements)
            return {"project_id": project_id,
                    "artifact": artifact,
                    "measurements": measurements,
                    "params": params,
                    "note_fr": measurements["method_fr"] + " ; "
                    + measurements["limits_fr"]}
        if params.get("library_kind"):
            # Lot wave50-34 : bibliothèque locale procédurale.
            from yourcut.mcp.ai_library_ops import (
                AiLibraryError, composition_plan_operations,
                render_library_item, saved_entry)
            kind_lib = params["library_kind"]
            item_id = params["library_item_id"]
            saved = saved_entry(_doc, kind_lib, item_id)
            width = params.get("width") or 640
            height = params.get("height") or (
                round(width * 9 / 16)
                if params["format"] == "landscape_16_9" else
                round(width * 16 / 9)
                if params["format"] == "portrait_9_16" else width)
            asset_path = None
            if "library_asset" in assets:
                asset_path = assets["library_asset"][2]
                if assets["library_asset"][0].get("kind") == "video":
                    # Première frame extraite localement.
                    frame = work / "asset-frame.png"
                    from yourcut.engines._proc import (
                        ProcError, run_bounded)
                    try:
                        run_bounded(
                            ["ffmpeg", "-hide_banner", "-nostdin",
                             "-y", "-protocol_whitelist", "file",
                             "-i", str(asset_path),
                             "-frames:v", "1", str(frame)],
                            timeout_s=120)
                    except (OSError, ProcError) as exc:
                        raise CanonicalToolError(
                            "engine_failed",
                            f"Frame asset illisible : {exc}") from exc
                    asset_path = frame
            produced = work / "library.png"
            try:
                rendered = render_library_item(
                    kind_lib, item_id, produced, width=width,
                    height=height, seed=params["seed"],
                    primary=params["primary_color"],
                    secondary=params["secondary_color"],
                    text=params.get("text") or "",
                    asset_path=asset_path,
                    placement=params["placement"],
                    opacity=params["opacity"],
                    composition_elements=params.get(
                        "composition_elements"),
                    saved=saved)
            except AiLibraryError as exc:
                raise CanonicalToolError(exc.code, str(exc)) from exc
            measurements = rendered["measurements"]
            artifact = _publish_artifact(
                bundle, short, params, produced,
                f"library_{kind_lib}", "png", measurements)
            artifacts = [artifact]
            for file_name, content in (
                    rendered["extra_files"] or {}).items():
                extra_path = work / file_name
                extra_path.write_text(content, encoding="utf-8")
                # .json entrerait en collision avec le sidecar
                # <artifact_id>.json de _publish_artifact.
                fmt = ("rig.json" if file_name.endswith(".json")
                       else file_name.rsplit(".", 1)[-1])
                artifacts.append(_publish_artifact(
                    bundle, short, params, extra_path,
                    f"library_{kind_lib}_extra", fmt, measurements))
            result = {"project_id": project_id, "artifact": artifact,
                      "artifacts": artifacts,
                      "measurements": measurements,
                      "params": params}
            elements = params.get("composition_elements") or (
                (saved or {}).get("elements") if saved else [])
            if kind_lib == "compositions":
                result["plan_operations"] = \
                    composition_plan_operations(
                        elements, tag="libcomp")
                result["note_fr"] = (
                    "Composition rendue en PNG ; insertion timeline "
                    "via plan_operations -> yourcut.plan_preview + "
                    "approbation humaine (rien appliqué ici).")
            if params.get("save_to_library"):
                # Persistance bundle (révision +1) relue par
                # template_list library_kind + project_id.
                entry_id = "user-" + hashlib.sha256(json.dumps(
                    {"kind": kind_lib, "item": item_id,
                     "name": params["library_name"],
                     "asset": params.get("asset_id"),
                     "elements": elements,
                     "text": params.get("text")},
                    sort_keys=True).encode()).hexdigest()[:16]
                new_doc = copy.deepcopy(_doc)
                library = new_doc.get("library")
                if not isinstance(library, dict):
                    library = {}
                    new_doc["library"] = library
                entries = library.get(kind_lib)
                if not isinstance(entries, list):
                    entries = []
                    library[kind_lib] = entries
                entry = {"id": entry_id,
                         "name_fr": params["library_name"],
                         "base_item_id": item_id,
                         "asset_id": params.get("asset_id"),
                         "text": params.get("text") or "",
                         "elements": elements,
                         "placement": params["placement"],
                         "opacity": params["opacity"],
                         "artifact_id": artifact["artifact_id"]}
                entries[:] = [e for e in entries
                              if not (isinstance(e, dict)
                                      and e.get("id") == entry_id)]
                entries.append(entry)
                from yourcut.core.bundle import (
                    BundleError, save_bundle)
                try:
                    written = save_bundle(bundle, new_doc)
                except BundleError as exc:
                    raise CanonicalToolError(
                        "library_save_failed",
                        f"Sauvegarde bibliothèque refusée : {exc}"
                    ) from exc
                result["saved_library_entry"] = entry
                result["revision"] = written.get("revision")
                result["note_fr"] = (
                    "Entrée persistée dans le bundle : relue par "
                    "template_list library_kind="
                    f"{kind_lib} project_id={project_id} ; "
                    "révision projet +1.")
            return result
        template = assets["template"][0]
        values = _template_texts(template, params.get("texts") or [])
        produced = work / "template.png"
        measurements = _render_template_png(
            template, params["format"], params.get("width"),
            values, produced)
        artifact = _publish_artifact(
            bundle, short, params, produced, "template_render",
            "png", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "interchange_import":
        parsed = assets["interchange"][0]
        if params.get("conform"):
            parsed = {**parsed,
                      "conform": _conform_report(_doc, parsed)}
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="ix-"))
        produced = work / "timeline.json"
        produced.write_text(json.dumps(
            parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        # Appliquer AVANT de publier l'artefact : un échec d'apply
        # ne laisse alors rien d'écrit, message vrai (agent 14 P1-3).
        applied = None
        if params.get("apply"):
            applied = _apply_interchange(
                bundle, _doc, parsed, params)
        artifact = _publish_artifact(
            bundle, short, params, produced, "interchange_import",
            "json", {"clip_count": parsed["clip_count"],
                     "duration_ms": parsed["duration_ms"],
                     "source_format": parsed["source_format"]})
        result = {"project_id": project_id, "artifact": artifact,
                  "source_format": parsed["source_format"],
                  "timeline": parsed["timeline"],
                  "captions": parsed["captions"],
                  "losses": list(parsed["losses"]),
                  "clip_count": parsed["clip_count"],
                  "duration_ms": parsed["duration_ms"],
                  "applied_to_project_timeline": False,
                  "conform": parsed.get("conform"),
                  "note_fr": parsed["note_fr"], "params": params}
        if applied is not None:
            result.update(applied)
            result["applied_to_project_timeline"] = True
            if parsed["captions"]:
                result["losses"].append(
                    f"{len(parsed['captions'])} caption(s) "
                    "importée(s) non appliquée(s) au projet "
                    "(artefact seulement).")
            result["note_fr"] = (
                "Timeline importée ajoutée comme nouvelle timeline "
                f"{applied['applied_timeline_id']} "
                f"({applied['applied_clip_count']} clips, révision "
                f"{applied['result_revision']}) ; timelines "
                "existantes intactes. La rendre : render_create "
                "avec timeline_id="
                f"{applied['applied_timeline_id']}.")
        return result

    if short == "multicam_create":
        from yourcut.mcp.multicam_ops import (
            MulticamError, apply_multicam)
        try:
            result = apply_multicam(
                bundle, _doc, assets["multicam_plan"], params)
        except MulticamError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {"project_id": project_id, **result,
                "message_fr": "Timeline multicam synchronisée "
                              "créée (aplatie, rendable) : la "
                              "rendre avec render_create "
                              "timeline_id="
                              f"{result['timeline_id']}, relire "
                              "la structure avec multicam_get."}

    if short == "preset_create":
        base = get_preset(params["base_preset_id"])
        entry = base.to_dict()
        entry.update({"id": params["preset_id"],
                      "name": params["name"], "version": 1,
                      "source": "user",
                      "base_preset_id": params["base_preset_id"]})
        for key in ("width", "height", "video_bitrate_mbps",
                    "audio_bitrate_kbps", "loudness_lufs",
                    "true_peak_dbtp", "container", "video_codec",
                    "audio_codec", "bitrate_mode", "passes",
                    "hdr_mode", "max_cll_nits", "max_fall_nits",
                    "audio_sample_rate_hz"):
            if params.get(key) is not None:
                entry[key] = params[key]
        if entry.get("width"):
            entry["scale"] = None
        # Validation par le type fermé avant écriture du store.
        _resolve_preset_entry = dict(entry)
        from dataclasses import fields as _dc_fields
        from yourcut.export.presets import DeliveryPreset
        allowed = {f.name for f in _dc_fields(DeliveryPreset)}
        try:
            DeliveryPreset(**{k: v for k, v in
                              _resolve_preset_entry.items()
                              if k in allowed})
        except (TypeError, ValueError) as exc:
            raise _invalid(f"preset_create : preset invalide : "
                           f"{exc}") from exc
        existing = _load_user_presets(root)
        if any(p.get("id") == params["preset_id"] for p in existing):
            raise CanonicalToolError(
                "preset_already_exists",
                f"Preset utilisateur déjà existant : "
                f"{params['preset_id']}.")
        _save_user_presets(root, existing + [entry])
        return {"project_id": project_id, "preset": entry,
                "note_fr": "Preset utilisateur listé par preset_list "
                           "et utilisable par render_estimate_*, "
                           "export_preview, render_create et "
                           "render_batch_create.",
                "params": params}

    if short == "preset_delete":
        existing = _load_user_presets(root)
        kept = [p for p in existing
                if p.get("id") != params["preset_id"]]
        if len(kept) == len(existing):
            raise CanonicalToolError(
                "preset_not_found",
                f"Preset utilisateur introuvable : "
                f"{params['preset_id']}.")
        _save_user_presets(root, kept)
        return {"project_id": project_id,
                "deleted_preset_id": params["preset_id"],
                "params": params}

    if short == "publish_metadata_generate" \
            and params.get("ai_operation"):
        # Lots 33/43 locaux déterministes (aucun nouvel outil,
        # aucun cloud/LLM, aucune publication) : artefacts
        # bundle via _publish_artifact.
        from yourcut.mcp.local_fallback_wave2_z09 import (
            OPERATIONS as _Z09_OPS)
        from yourcut.mcp.moteur_separe_lot43 import (
            OPERATIONS as _SEPARATE_OPS)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        publish = lambda produced, kind, fmt, measurements: \
            _publish_artifact(bundle, short, params, produced,
                              kind, fmt, measurements)
        from yourcut.mcp.agents_wave6 import (
            OPERATIONS as _WAVE6_OPS)
        if params["ai_operation"] in _WAVE6_OPS:
            from yourcut.mcp.agents_wave6 import (
                AgentWave6Error,
                execute_operation as _execute_wave6)
            work = Path(tempfile.mkdtemp(dir=jobs_root,
                                         prefix="wave6-"))
            try:
                outcome = _execute_wave6(
                    params, bundle, _doc, assets, work, publish)
            except AgentWave6Error as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            return {"project_id": project_id, **outcome,
                    "params": params}
        if params["ai_operation"] in _Z09_OPS:
            from yourcut.mcp.local_fallback_wave2_z09 import (
                LocalFallbackError as _Z09Error,
                execute_operation as _execute_z09)
            work = Path(tempfile.mkdtemp(dir=jobs_root,
                                         prefix="z09-"))
            try:
                outcome = _execute_z09(
                    params, bundle, _doc, assets, work, publish)
            except _Z09Error as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            return {"project_id": project_id, **outcome,
                    "params": params}
        if params["ai_operation"] in _SEPARATE_OPS:
            from yourcut.mcp.moteur_separe_lot43 import (
                SeparateEngineError,
                execute_operation as _execute_separate)
            work = Path(tempfile.mkdtemp(dir=jobs_root,
                                         prefix="sep43-"))
            try:
                outcome = _execute_separate(
                    params, bundle, _doc, assets, work, publish)
            except SeparateEngineError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            return {"project_id": project_id, **outcome,
                    "params": params}
        from yourcut.mcp.local_fallback_wave2_y02 import (
            OPERATIONS as _Y02_OPS)
        if params["ai_operation"] in _Y02_OPS:
            from yourcut.mcp.local_fallback_wave2_y02 import (
                LocalFallbackError,
                execute_operation as _execute_y02)
            work = Path(tempfile.mkdtemp(dir=jobs_root,
                                         prefix="y02-"))
            try:
                outcome = _execute_y02(
                    params, bundle, _doc, assets, work, publish)
            except LocalFallbackError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            return {"project_id": project_id, **outcome,
                    "params": params}
        from yourcut.mcp.ai_local_lot33 import (
            AiLocalError, execute_operation)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="ai33-"))
        try:
            outcome = execute_operation(
                params, bundle, _doc, assets, work, publish)
        except AiLocalError as exc:
            raise CanonicalToolError(exc.code,
                                     exc.message_fr) from exc
        return {"project_id": project_id, **outcome,
                "params": params}

    if short == "publish_metadata_generate":
        metadata = _metadata_build(_doc, params)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="meta-"))
        produced = work / "metadata.json"
        produced.write_text(json.dumps(
            metadata, ensure_ascii=False, indent=2),
            encoding="utf-8")
        artifact = _publish_artifact(
            bundle, short, params, produced, "publish_metadata",
            "json", {"platform": params["platform"]})
        return {"project_id": project_id, "artifact": artifact,
                "metadata": metadata, "params": params}

    if short == "captions_generate" and params.get(
            "mode") == "supplied_transcript":
        # Lot wave6 transcription : artefacts JSON+SRT+VTT
        # (+ WAV doublé si demandé), hash relus, rien appliqué.
        from yourcut.mcp.transcription_wave6 import (
            TASK_IDS, TranscriptionError, build_pipeline,
            detect_providers, dub_supplied, render_srt,
            render_vtt, validate_supplied)
        duration_ms = int(round(
            _probe(assets["source"][2]).duration_s * 1000))
        try:
            segments = validate_supplied(params, duration_ms)
            pipeline = build_pipeline(
                segments,
                max_chars_per_cue=params["max_chars_per_cue"])
        except TranscriptionError as exc:
            raise CanonicalToolError(
                exc.code, exc.message_fr) from exc
        task = params.get("task") or "captions_generate"
        labels = bool(params.get("include_speaker_labels")) and \
            len(pipeline["speakers"]) > 1
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="wave6-transcription-"))
        result = {
            "schema": "yourcut.supplied-transcript/1",
            "task": task, "matrice_id": TASK_IDS[task],
            "matrix_ids": [557, 559, 560, 569, 570, 663, 608,
                           1305],
            "asset_id": params["asset_id"],
            "duration_ms": duration_ms,
            "language": params["language"],
            "provider": "supplied", "automatic": False,
            "matrix_promotable": False,
            "providers": detect_providers(params["model"]),
            "segments": segments, **pipeline,
            "limits_fr": [
                "Transcription fournie, pas automatique : aucun "
                "moteur ASR local présent/provisionné mesuré "
                "(faster-whisper/whisper.cpp/vosk absents), "
                "rien installé ni envoyé au cloud ; 557/559/"
                "569/570 automatiques non promus.",
                "Locuteurs = étiquettes fournies agrégées, "
                "aucune identification biométrique (560).",
                "Temps de mots interpolés estimés depuis les "
                "segments, pas mesurés sur la voix.",
                "Doublage éventuel : dictionnaire FR->EN borné "
                "+ voix flite prédéfinie, aucun clonage ni "
                "synchronisation labiale (608).",
                "Rien posé sur la timeline : relecture humaine "
                "puis plan approuvé (663)."]}
        dubbing = None
        dubbed_path = None
        if task == "ai_dubbing" or params.get(
                "dubbing_target_language"):
            try:
                dubbed_path, dubbing = dub_supplied(
                    assets["source"][2], segments, work,
                    duration_ms)
            except TranscriptionError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            result["dubbing"] = dubbing
        artifacts = []
        produced = work / "transcription_fournie.json"
        produced.write_text(json.dumps(
            result, ensure_ascii=False, indent=2),
            encoding="utf-8")
        artifact = _publish_artifact(
            bundle, short, params, produced,
            "supplied_transcript", "json",
            {"task": task, "matrice_id": TASK_IDS[task],
             "cues": pipeline["qa"]["cues"],
             "automatic": False})
        artifacts.append(artifact)
        for fmt, text, kind in (
                ("srt", render_srt(pipeline["cues"],
                                   speaker_labels=labels),
                 "supplied_captions_srt"),
                ("vtt", render_vtt(pipeline["cues"],
                                   speaker_labels=labels),
                 "supplied_captions_vtt")):
            path = work / f"sous_titres_fournis.{fmt}"
            path.write_text(text, encoding="utf-8")
            artifacts.append(_publish_artifact(
                bundle, short, params, path, kind, fmt,
                {"cues": pipeline["qa"]["cues"]}))
        if dubbed_path is not None:
            artifacts.append(_publish_artifact(
                bundle, short, params, dubbed_path,
                "supplied_dubbed_audio", "wav",
                {"duration_s": dubbing["output_duration_s"],
                 "rms": dubbing["output_rms"],
                 "coverage": dubbing[
                     "translation_coverage"]}))
        return {"project_id": project_id, "artifact": artifact,
                "artifacts": artifacts, **result,
                "caption_count": pipeline["qa"]["cues"],
                "captions": pipeline["cues"][:200],
                "params": params}

    if short == "captions_generate" and params.get(
            "mode") == "text_sync_voice":
        # Lot wave2-z06 (421) : artefact JSON mots + SRT mesurés.
        from yourcut.mcp.local_fallback_z06 import (
            FallbackError, sync_text_voice)
        try:
            words, srt, measurements = sync_text_voice(
                assets["source"][2].read_bytes(),
                params.get("script_text") or "")
        except FallbackError as exc:
            raise _invalid(str(exc)) from None
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="z06-sync-"))
        result = {"schema": "yourcut.text-sync-voice/1",
                  "asset_id": params["asset_id"],
                  "words": words, "srt": srt,
                  "measurements": measurements}
        produced = work / "text-sync.json"
        produced.write_text(json.dumps(
            result, ensure_ascii=False, indent=2),
            encoding="utf-8")
        artifact = _publish_artifact(
            bundle, short, params, produced, "text_sync_voice",
            "json", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "words": words, "srt": srt,
                "caption_count": len(words),
                "measurements": measurements, "params": params}

    if short == "captions_generate" and params.get(
            "mode", "captions") != "captions":
        # Lot wave50-15 (613/616/621/622) : artefact JSON plan/
        # rapport, rien appliqué à la timeline.
        from yourcut.mcp.ai_generate_ops import (
            AiGenerateError, build_edit_plan, detect_hesitations,
            detect_repetitions, validate_words)
        mode = params["mode"]
        duration_ms = int(round(
            _probe(assets["source"][2]).duration_s * 1000))
        words = validate_words(params["words"]) \
            if params.get("words") else []
        hesitations = detect_hesitations(
            words, pause_threshold_ms=params["pause_threshold_ms"]) \
            if words else []
        repetitions = detect_repetitions(words) if words else []
        result = {"schema": "yourcut.ai-edit/1", "mode": mode,
                  "asset_id": params["asset_id"],
                  "duration_ms": duration_ms}
        if mode in ("hesitations", "repetitions"):
            result["hesitations"] = hesitations
            result["repetitions"] = repetitions
            result["count"] = len(
                hesitations if mode == "hesitations"
                else repetitions)
        else:
            cuts = []
            if mode == "auto_edit":
                from yourcut.engines.silences import (
                    SilenceJob, SilenceParams, SilencesEngine,
                    SilencesError)
                try:
                    report = SilencesEngine(
                        bundle, {params["asset_id"]:
                                 assets["source"][1]}).run(
                        SilenceJob(params["asset_id"],
                                   SilenceParams(
                                       noise_db=params["noise_db"],
                                       min_silence_s=params[
                                           "min_silence_s"])))
                except SilencesError as exc:
                    raise CanonicalToolError(
                        "engine_failed",
                        f"Détection silences échouée : {exc}"
                    ) from exc
                cuts += [(int(p.start_s * 1000),
                          int(p.end_s * 1000))
                         for p in report.proposals]
                result["silence_proposals"] = [
                    p.to_dict() for p in report.proposals]
            remove_idx = set(params.get("remove_word_indexes")
                             or [])
            if params.get("remove_hesitations"):
                remove_idx |= {h["word_index"]
                               for h in hesitations
                               if h["kind"] == "filler"}
                cuts += [(h["start_ms"], h["end_ms"])
                         for h in hesitations
                         if h["kind"] == "pause"]
            if params.get("remove_repetitions"):
                for rep_ in repetitions:
                    remove_idx |= set(rep_["cut_word_indexes"])
            cuts += [(words[i]["start_ms"], words[i]["end_ms"])
                     for i in sorted(remove_idx)]
            try:
                plan = build_edit_plan(
                    asset_id=params["asset_id"],
                    track_id=params["track_id"],
                    duration_ms=duration_ms, cuts=cuts,
                    words=words, tag=mode)
            except AiGenerateError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            result.update(plan)
            result["hesitations"] = hesitations
            result["repetitions"] = repetitions
            result["removed_word_indexes"] = sorted(remove_idx)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="ai-edit-"))
        produced = work / "ai-edit.json"
        produced.write_text(json.dumps(
            result, ensure_ascii=False, indent=2),
            encoding="utf-8")
        # Format distinct du sidecar <id>.json (sinon écrasement).
        artifact = _publish_artifact(
            bundle, short, params, produced, f"ai_{mode}",
            "edit.json",
            {"mode": mode,
             "duration_after_ms": result.get(
                 "duration_after_ms")})
        return {"project_id": project_id, "artifact": artifact,
                **result, "params": params}

    if short == "captions_generate":
        task = params.get("task") or "captions_generate"
        python_bin, model_dir = _captions_provisioning(
            params["model"], task)
        from yourcut.engines.captions import (
            CaptionsEngine, CaptionsError, TranscribeJob)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs" / "captions"
        jobs_root.mkdir(parents=True, exist_ok=True)
        registry = {params["asset_id"]: assets["source"][1]}
        if params.get("script_asset_id"):
            registry[params["script_asset_id"]] = \
                assets["script"][1]
        engine = CaptionsEngine(
            bundle, jobs_root, registry,
            python_bin=python_bin, model_dir=model_dir)
        try:
            result = engine.transcribe(TranscribeJob(
                asset_id=params["asset_id"],
                language=params["language"], model=params["model"],
                width=params["width"], height=params["height"],
                fps=params["fps"],
                script_asset_id=params.get("script_asset_id")))
        except CaptionsError as exc:
            raise CanonicalToolError(
                "engine_failed",
                f"Transcription échouée : {exc}") from exc
        captions = [c.to_dict() for c in result.captions]
        from yourcut.mcp.wave42_engines import task_info
        matrice_id = task_info(task)["matrice_id"]
        transcript = " ".join(
            str(c.get("text") or "").strip()
            for c in captions).strip()
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="out-"))
        produced = work / "captions.json"
        produced.write_text(json.dumps(
            {"schema": "yourcut.captions.v1",
             "task": task, "matrice_id": matrice_id,
             "asset_id": params["asset_id"],
             "script_asset_id": params.get("script_asset_id"),
             "text_synced_to_voice": bool(
                 params.get("script_asset_id")),
             "language": params["language"],
             "model": params["model"], "captions": captions,
             "transcript": transcript,
             "qa": result.qa, "unverified": result.unverified},
            ensure_ascii=False, indent=2), encoding="utf-8")
        artifact = _publish_artifact(
            bundle, short, params, produced, "captions", "json",
            {"caption_count": len(captions), "task": task,
             "matrice_id": matrice_id})
        return {"project_id": project_id, "artifact": artifact,
                "task": task, "matrice_id": matrice_id,
                "transcript": transcript,
                "caption_count": len(captions),
                "captions": captions[:200],
                "captions_truncated": len(captions) > 200,
                "qa": result.qa, "unverified": result.unverified,
                "note_fr": "Captions en artefact seulement : "
                           "application à la timeline via plan "
                           "approuvé (captions_update).",
                "params": params}

    if short == "voice_synthesize" and params.get(
            "engine") == "clone_authorized":
        # Wave6 606 : mesure réelle, aucun audio cloné (non promu).
        from yourcut.mcp.voix_ae_wave6 import clone_gate_measure
        jobs_root = root / ".yourcut-mcp" / "engine-jobs" / "voice"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="clone-gate-"))
        produced, fmt, measurements = clone_gate_measure(
            assets.get("consent_info") or {},
            assets["reference"][2],
            assets["source"][2] if assets.get("source") else None,
            work)
        artifact = _publish_artifact(
            bundle, short, params, produced,
            "voice_clone_gate", fmt, measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "voice_synthesize" and params.get(
            "engine") == "local_formant":
        # Lot wave50-15 (604/605) : voix/narration locale flite.
        from yourcut.mcp.ai_generate_ops import (
            AiGenerateError, synthesize_voice_local)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs" / "voice"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="flite-"))
        produced = work / "voice.wav"
        try:
            measurements = synthesize_voice_local(
                produced, text=params["text"],
                voice=params["voice_id"], speed=params["speed"])
        except AiGenerateError as exc:
            raise CanonicalToolError(
                exc.code, exc.message_fr) from exc
        measurements.update({
            "purpose": params.get("purpose", "voice"),
            "language": params["language"],
            "character_count": len(params["text"]),
            "segments": [
                {"index": i, "text": seg.strip()}
                for i, seg in enumerate(
                    re.split(r"(?<=[.!?])\s+", params["text"]))
                if seg.strip()],
            "unverified": ["qualité/intelligibilité non écoutée "
                           "par un humain",
                           "voix formant anglaise, pas Kokoro"]})
        artifact = _publish_artifact(
            bundle, short, params, produced,
            "narration" if params.get("purpose") == "narration"
            else "voice", "wav", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}

    if short == "voice_synthesize":
        python_bin, model_dir = _voice_provisioning()
        from yourcut.engines.voice import (
            EngineKind, VoiceEngine, VoiceError, VoiceJob)
        from yourcut.engines.voice.runner import make_kokoro_runner
        jobs_root = root / ".yourcut-mcp" / "engine-jobs" / "voice"
        jobs_root.mkdir(parents=True, exist_ok=True)
        engine = VoiceEngine(
            bundle, jobs_root, {},
            model_dirs={EngineKind.KOKORO: model_dir},
            runner=make_kokoro_runner(python_bin))
        try:
            result = engine.run(VoiceJob(
                engine=EngineKind.KOKORO, text=params["text"],
                language=params["language"], output_name="voice",
                voice_id=params["voice_id"], speed=params["speed"]))
        except VoiceError as exc:
            raise CanonicalToolError(
                "engine_failed",
                f"Synthèse vocale échouée : {exc}") from exc
        measurements = {
            "voice_id": result.voice_id,
            "language": result.language,
            "character_count": result.character_count,
            "duration_s": result.duration_s,
            "sample_rate": result.sample_rate,
            "unverified": result.unverified}
        artifact = _publish_artifact(
            bundle, short, params, Path(result.output_path),
            "voice", "wav", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "measurements": measurements, "params": params}


    if short == "publish_create":
        # Paquet local P1-10 A : aucun envoi, aucun connecteur.
        from yourcut.core.journal import Journal, JournalError
        from yourcut.export.publish import (
            PublishRequest, compute_plan_hash)
        video_path, video_fmt, file_hash, file_size = assets["video"]
        request = PublishRequest(
            platform=params["platform"], account=params["account_id"],
            title=params["title"],
            description=params.get("description") or "",
            hashtags=tuple(params.get("hashtags") or []),
            visibility=params.get("visibility") or "private",
            preset_id=params.get("preset_id")
            or "yourcut-youtube-1080p",
            project_revision=str(params["expected_revision"]))
        plan_hash = compute_plan_hash(request, file_hash, file_size)
        # Lot wave3-lot11 (900/903/913) : extras revérifiés à
        # l'exécution sans re-exiger le futur (approbation tardive
        # = paquet dû en file, jamais un envoi automatique).
        from yourcut.mcp.publish_local_wave3_lot11 import (
            Lot11Error, validate_publish_extras)
        try:
            extras = assets.get("publish_extras") or \
                validate_publish_extras(
                    params, check_future=False)
        except Lot11Error as exc:
            raise _invalid(str(exc)) from None
        prepared_at = datetime.now(timezone.utc).isoformat()
        metadata = {
            "schema": "yourcut.publish-package/v1",
            "mode": "package_local", "delivery": "manual_upload",
            "published": False,
            "platform": params["platform"],
            "platform_label": extras["platform_label"],
            "account_id": params["account_id"],
            "channel_id": extras["channel_id"],
            "channel_label": extras["channel_label"],
            "schedule": extras["schedule"],
            "title": params["title"],
            "description": params.get("description") or "",
            "hashtags": list(params.get("hashtags") or []),
            "visibility": params.get("visibility") or "private",
            "preset_id": params.get("preset_id")
            or "yourcut-youtube-1080p",
            "project_id": project_id,
            "project_revision": params["expected_revision"],
            "source_artifact_id": params["artifact_id"],
            "thumbnail_artifact_id": params.get(
                "thumbnail_artifact_id"),
            "video_file": f"video.{video_fmt}",
            "file_sha256": file_hash, "file_size": file_size,
            "plan_hash": plan_hash, "prepared_at": prepared_at,
            # Lot36 (920) : pré-vol limites figé dans le paquet.
            "preflight": assets.get("preflight"),
            # Wave6 : paquet plateforme + validation mesurée.
            "package_spec": assets.get("package_spec"),
            "package_validation":
                assets.get("package_validation"),
            "limits_note_fr": "Bornes prudentes paquet local, "
                              "acceptation plateforme non "
                              "promise ; revérifier la doc "
                              "officielle avant envoi.",
        }
        journal = Journal(bundle / "history" / "journal.jsonl")
        try:
            journal.append_event({
                "kind": "publish.preview", "plan_hash": plan_hash,
                "file_sha256": file_hash, "file_size": file_size,
                "platform": params["platform"],
                "platform_label": extras["platform_label"],
                "account": params["account_id"],
                "channel_id": extras["channel_id"],
                "channel_label": extras["channel_label"],
                "schedule": extras["schedule"],
                "title": params["title"],
                "description": metadata["description"],
                "hashtags": metadata["hashtags"],
                "visibility": metadata["visibility"],
                "preset_id": metadata["preset_id"],
                "package_validation":
                    assets.get("package_validation"),
                "project_revision": str(
                    params["expected_revision"]),
                "artifact_id": params["artifact_id"],
                "created_at": prepared_at})
        except JournalError as exc:
            raise CanonicalToolError(
                "journal_corrupt",
                f"Journalisation impossible : {exc}. Paquet non "
                "préparé.") from exc
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="pkg-"))
        produced = work / "package.zip"
        readme = (
            "Paquet de publication YourCut — RIEN N'A ETE PUBLIE.\n"
            f"Plateforme visee : {params['platform']} "
            f"(compte {params['account_id']}).\n"
            "Televersez manuellement le fichier video avec les "
            "metadonnees de metadata.json, puis verifiez la "
            "visibilite sur la plateforme.\n")
        # ZIP stocké (vidéo déjà compressée), dates d'entrées
        # figées ; prepared_at dans metadata.json date le paquet.
        stamp = zipfile.ZipInfo("x", date_time=(1980, 1, 1, 0, 0, 0))
        def _entry(name):
            info = zipfile.ZipInfo(name, date_time=stamp.date_time)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o600 << 16
            return info
        with zipfile.ZipFile(produced, "w",
                             zipfile.ZIP_STORED) as archive:
            with video_path.open("rb") as src, archive.open(
                    _entry(f"video.{video_fmt}"), "w",
                    force_zip64=True) as dst:
                shutil.copyfileobj(src, dst)
            if "thumbnail" in assets:
                thumb_path, thumb_fmt, _h, _s = assets["thumbnail"]
                with thumb_path.open("rb") as src, archive.open(
                        _entry(f"thumbnail.{thumb_fmt}"), "w",
                        force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst)
            archive.writestr(_entry("metadata.json"), json.dumps(
                metadata, ensure_ascii=False, indent=2))
            archive.writestr(_entry("manifest.json"), json.dumps({
                "schema": "yourcut.publish-package-manifest/v1",
                "plan_hash": plan_hash, "published": False,
                "platform": params["platform"],
                "preflight_ok": bool(
                    (assets.get("preflight") or {}).get("ok")),
                "files": {
                    f"video.{video_fmt}": file_hash,
                    **({f"thumbnail.{assets['thumbnail'][1]}":
                        assets["thumbnail"][2]}
                       if "thumbnail" in assets else {})},
            }, ensure_ascii=False, indent=2))
            archive.writestr(_entry("LISEZ-MOI.txt"), readme)
        artifact = _publish_artifact(
            bundle, short, params, produced, "publish_package",
            "zip", {"platform": params["platform"],
                    "plan_hash": plan_hash, "published": False})
        try:
            journal.append_event({
                "kind": "publish.package_prepared",
                "plan_hash": plan_hash,
                "platform": params["platform"],
                "platform_label": extras["platform_label"],
                "account": params["account_id"],
                "channel_id": extras["channel_id"],
                "channel_label": extras["channel_label"],
                "schedule": extras["schedule"],
                "title": params["title"],
                "description": metadata["description"],
                "hashtags": metadata["hashtags"],
                "visibility": metadata["visibility"],
                "preset_id": metadata["preset_id"],
                "artifact_id": artifact["artifact_id"],
                "source_artifact_id": params["artifact_id"],
                "file_sha256": file_hash,
                "package_sha256": artifact["sha256"],
                "published": False, "delivery": "manual_upload",
                "prepared_at": prepared_at})
        except JournalError as exc:
            raise CanonicalToolError(
                "journal_corrupt",
                f"Paquet produit ({artifact['artifact_id']}) mais "
                f"journalisation impossible : {exc}. Rien n'a été "
                "publié.") from exc
        return {"project_id": project_id,
                "status": "package_prepared", "published": False,
                "platform": params["platform"],
                "account_id": params["account_id"],
                "artifact": artifact, "plan_hash": plan_hash,
                "source_artifact_id": params["artifact_id"],
                "file_sha256": file_hash, "metadata": metadata,
                "preflight": assets.get("preflight"),
                "package_spec": assets.get("package_spec"),
                "package_validation":
                    assets.get("package_validation"),
                "connector": {"status": "unavailable",
                              "code": "connector_unavailable"},
                "next_step_fr": "Rien n'a été publié : téléverser "
                                "manuellement la vidéo du paquet "
                                "avec metadata.json sur la "
                                "plateforme, puis vérifier la "
                                "visibilité.",
                "params": params}

    if short == "thumbnail_generate" \
            and params.get("camera_effect", "none") != "none":
        # Lot wave50-34 : effets caméra 670/671/675/676/689/696/
        # 697/698/700, rendu ffmpeg réel publié dans le bundle.
        from yourcut.mcp.ai_library_ops import (
            AiLibraryError, render_camera_effect)
        fmt = params["format"]
        source = assets["source"][2]
        probe = _probe(source)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="cam-"))
        try:
            produced = work / f"camera.{'jpg' if fmt == 'jpeg' else fmt}"
            try:
                measurements = render_camera_effect(
                    source, produced,
                    effect=params["camera_effect"], fmt=fmt,
                    at_ms=params["at_ms"], width=params["width"],
                    duration_ms=params["duration_ms"],
                    fps=params["fps"], source_w=probe.width,
                    source_h=probe.height,
                    source_duration_s=probe.duration_s,
                    params=params,
                    mask_path=(assets["mask"][2]
                               if "mask" in assets else None),
                    work=work)
            except AiLibraryError as exc:
                raise CanonicalToolError(exc.code, str(exc)) from exc
            artifact = _publish_artifact(
                bundle, short, params, produced,
                f"camera_{params['camera_effect']}",
                "jpg" if fmt == "jpeg" else fmt, measurements)
            artifact["format"] = fmt
            return {"project_id": project_id, "artifact": artifact,
                    "measurements": measurements,
                    "at_s": params["at_ms"] / 1000.0,
                    "clamped": False, "source": "asset",
                    "params": params}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    if short == "thumbnail_generate" \
            and params.get("format", "png") in (
                "apng", "tiff", "exr", "openexr"):
        # Lot wave2-x09 (786/787/790/791) : APNG animé, TIFF
        # 16 bits, EXR/OpenEXR demi-flottant via FFmpeg système
        # borné, mesures ffprobe+sniff, artefact publié id+sha256.
        from yourcut.mcp.image_formats_x09 import (
            IMAGE_FORMATS_X09, ImageFormatX09Error,
            render_image_format_x09)
        fmt = params["format"]
        _mid, canonical, ext, _codec, _sniff, _anim = \
            IMAGE_FORMATS_X09[fmt]
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="imgx09-"))
        try:
            produced = work / f"thumbnail.{ext}"
            try:
                measurements = render_image_format_x09(
                    assets["source"][2], produced, fmt=fmt,
                    at_ms=params["at_ms"], width=params["width"],
                    duration_ms=params["duration_ms"],
                    fps=params["fps"])
            except ImageFormatX09Error as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
            artifact = _publish_artifact(
                bundle, short, params, produced, "thumbnail",
                ext, measurements)
            artifact["format"] = canonical
            return {"project_id": project_id, "artifact": artifact,
                    "measurements": measurements,
                    "at_s": params["at_ms"] / 1000.0,
                    "clamped": False, "source": "asset"}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    if short == "thumbnail_generate" \
            and params.get("format", "png") in ("jpeg", "gif"):
        # Vague 12 : JPEG fixe / GIF animé réels via ffmpeg borné,
        # artefact publié id+sha256 comme les autres écritures.
        from yourcut.engines._proc import ProcError, run_bounded
        fmt = params["format"]
        source = assets["source"][2]
        at_s = params["at_ms"] / 1000.0
        width = params["width"]
        work = Path(tempfile.mkdtemp(
            dir=root / ".yourcut-mcp" / "engine-jobs"
            if (root / ".yourcut-mcp" / "engine-jobs").is_dir()
            else None, prefix="thumb-"))
        try:
            if fmt == "jpeg":
                produced = work / "thumbnail.jpg"
                argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
                        "-protocol_whitelist", "file",
                        "-ss", f"{at_s:.3f}", "-i", str(source),
                        "-frames:v", "1", "-vf",
                        f"scale={width}:-2", "-q:v", "3",
                        str(produced)]
                measurements = {"at_s": at_s, "width": width}
            else:
                produced = work / "thumbnail.gif"
                duration_s = params["duration_ms"] / 1000.0
                fps = params["fps"]
                graph = (
                    f"fps={fps},scale={width}:-2:flags=lanczos,"
                    "split[s0][s1];[s0]palettegen=max_colors=256[p];"
                    "[s1][p]paletteuse=dither=bayer")
                argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
                        "-protocol_whitelist", "file",
                        "-ss", f"{at_s:.3f}", "-t",
                        f"{duration_s:.3f}", "-i", str(source),
                        "-filter_complex", graph, "-loop", "0",
                        str(produced)]
                measurements = {"at_s": at_s, "width": width,
                                "duration_s": duration_s,
                                "fps": fps}
            try:
                run_bounded(argv, timeout_s=300)
            except (OSError, ProcError) as exc:
                raise CanonicalToolError(
                    "engine_failed",
                    f"Miniature {fmt} échouée : {exc}") from exc
            if not produced.is_file() or produced.stat().st_size == 0:
                raise CanonicalToolError(
                    "engine_failed",
                    f"Miniature {fmt} : aucun fichier produit.")
            artifact = _publish_artifact(
                bundle, short, params, produced, "thumbnail",
                "jpg" if fmt == "jpeg" else "gif", measurements)
            artifact["format"] = fmt
            return {"project_id": project_id, "artifact": artifact,
                    "at_s": at_s, "clamped": False,
                    "source": "asset"}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    if short == "thumbnail_generate":
        from yourcut.mcp.previews import PreviewError, Previews
        exports = bundle / "exports"
        try:
            bundle_preview = Previews(exports).preview_frame(
                str(assets["source"][2]),
                at_s=params["at_ms"] / 1000.0,
                width=params["width"])
        except PreviewError as exc:
            raise CanonicalToolError(
                "engine_failed", f"Miniature échouée : {exc}") from exc
        result = bundle_preview.result
        frame = result["frame"]
        artifact = {"artifact_id": frame["id"], "kind": "thumbnail",
                    "format": "png",
                    "sha256": "sha256:" + frame["sha256"],
                    "size_bytes": frame["bytes"],
                    "width": frame["width"],
                    "height": frame["height"]}
        return {"project_id": project_id, "artifact": artifact,
                "at_s": result["at_s"], "clamped": result["clamped"],
                "source": result["source"]}

    # Proxies natifs bundle (L15) : transcode/bascule post-approbation.
    if short in ("asset_proxy_create", "asset_proxy_toggle"):
        from yourcut.mcp.asset_proxy import (
            ProxyError, execute_create, execute_toggle)
        try:
            if short == "asset_proxy_create":
                return execute_create(root, params)
            return execute_toggle(root, params)
        except ProxyError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    # Lot wave2-z10 (802) : audio spatial 5.1 local mesuré.
    if short == "audio_bounce_create" and params.get(
            "source_kind") == "spatial":
        from yourcut.mcp.wave2_z10_fallbacks import (
            FallbackError, spatialize_51)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="spatial-"))
        produced = work / "spatial-5_1.wav"
        try:
            measurements = spatialize_51(
                assets["source"][2], produced,
                float(params["spatial_azimuth_deg"]),
                float(params["spatial_elevation_deg"]),
                float(params["spatial_distance_m"]),
                float(params["duration_s"]))
        except FallbackError as exc:
            raise CanonicalToolError(exc.code,
                                     exc.message_fr) from None
        measurements["source_asset_id"] = params["asset_id"]
        artifact = _publish_artifact(
            bundle, short, params, produced, "spatial_audio_5_1",
            "wav", measurements)
        return {"project_id": project_id, "artifact": artifact,
                "artifacts": [artifact],
                "measurements": measurements,
                "message_fr": "Audio spatial 5.1 local mesuré "
                              "publié dans le bundle (exports/) ; "
                              "ce n'est pas Dolby Atmos (802 non "
                              "promouvable en Atmos).",
                "params": params}

    # Lot wave50-15 (602/603) : musique/bruitages locaux.
    if short == "audio_bounce_create" and params.get(
            "source_kind") in ("music", "sfx"):
        from yourcut.mcp.ai_generate_ops import (
            synthesize_music, synthesize_sfx)
        jobs_root = root / ".yourcut-mcp" / "engine-jobs"
        jobs_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(dir=jobs_root,
                                     prefix="ai-audio-"))
        produced = work / f"{params['source_kind']}.wav"
        if params["source_kind"] == "music":
            measurements = synthesize_music(
                produced, style=params["music_style"],
                duration_s=params["duration_s"],
                bpm=params["bpm"], seed=params["seed"],
                bit_depth=params["bit_depth"])
            kind = "generated_music"
        else:
            measurements = synthesize_sfx(
                produced, sfx_type=params["sfx_type"],
                duration_s=params["duration_s"],
                seed=params["seed"],
                bit_depth=params["bit_depth"])
            kind = "generated_sfx"
        artifact = _publish_artifact(
            bundle, short, params, produced, kind, "wav",
            measurements)
        return {"project_id": project_id, "artifact": artifact,
                "artifacts": [artifact],
                "measurements": measurements,
                "message_fr": "Audio généré localement publié "
                              "dans le bundle (exports/) : "
                              "poser sur la timeline via "
                              "asset_import/plan approuvé.",
                "params": params}

    # SoundCraft DAW : session/édition pro/bounce (2026-12-23).
    if short in ("audio_session_create", "audio_session_update",
                 "audio_bounce_create"):
        from yourcut.mcp import soundcraft_tools as _sc
        try:
            if short == "audio_session_create":
                result = _sc.create_session(
                    bundle, name=params["name"],
                    sample_rate=params["sample_rate"],
                    bit_depth=params["bit_depth"],
                    replace=bool(params["replace"]))
                return {"project_id": project_id, **result}
            if short == "audio_session_update":
                asset_paths = {aid: entry[2]
                               for aid, entry in assets.items()}
                # midi_export : destination confinée interne, puis
                # publication bundle (id+sha256, jamais de chemin).
                jobs_root = root / ".yourcut-mcp" / "engine-jobs"
                jobs_root.mkdir(parents=True, exist_ok=True)
                export_dir = Path(tempfile.mkdtemp(
                    dir=jobs_root, prefix="midi-export-"))
                try:
                    result = _sc.apply_operations(
                        bundle, params["operations"], asset_paths,
                        midi_export_dir=export_dir)
                    produced = [Path(p) for p in
                                result.pop("midi_export_files", [])]
                    if produced:
                        result["artifacts"] = [
                            _publish_artifact(
                                bundle, short, params, path,
                                "midi_export", "mid",
                                {"file_name": path.name})
                            for path in produced]
                finally:
                    shutil.rmtree(export_dir, ignore_errors=True)
                return {"project_id": project_id, **result}
            jobs_root = root / ".yourcut-mcp" / "engine-jobs"
            jobs_root.mkdir(parents=True, exist_ok=True)
            work = Path(tempfile.mkdtemp(dir=jobs_root,
                                         prefix="bounce-"))
            bounced = _sc.bounce(
                bundle, mode=params["mode"], fmt=params["format"],
                bit_depth=params["bit_depth"],
                loudness_preset=params.get("loudness_preset"),
                normalize=bool(params["normalize"]),
                start_s=params.get("start_s"),
                end_s=params.get("end_s"), work_dir=work)
            # file_name dans la réponse (pas seulement le sidecar) :
            # en stems, l'IA doit savoir quel artefact est quelle
            # piste (« <session> - <piste>.wav »), sinon 3 artefacts
            # anonymes inutilisables (cycle 6, stems réels).
            artifacts = [
                {**_publish_artifact(
                    bundle, short, params, produced, "audio_bounce",
                    produced.suffix.lstrip(".").lower(),
                    {"mode": params["mode"],
                     "file_name": produced.name,
                     **bounced["result"]}),
                 "file_name": produced.name}
                for produced in bounced["files"]]
            return {"project_id": project_id, "artifacts": artifacts,
                    "measurements": bounced["result"],
                    "message_fr": "Bounce SoundCraft publié dans le "
                                  "bundle (exports/)."}
        except _sc.SoundcraftError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    # Moteurs audio ffmpeg : ducking / dialogue / normalisation.
    jobs_root = root / ".yourcut-mcp" / "engine-jobs"
    jobs_root.mkdir(parents=True, exist_ok=True)
    from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
    try:
        if short == "audio_ducking_create":
            from yourcut.engines.ffmpeg.ducking import (
                DuckingJob, DuckingMixer, DuckingParams)
            engine = FfmpegEngine(
                bundle, jobs_root,
                {params["voice_asset_id"]: assets["voice"][1],
                 params["music_asset_id"]: assets["music"][1]})
            # Fenêtres sur la durée réelle (agent-04) : segment
            # vocal détecté + fenêtre calme, ou explicites bornées
            # (déjà validées par _check_write). Plus jamais (0, 1 s).
            voice_dur = _probe(assets["voice"][2]).duration_s
            music_dur = _probe(assets["music"][2]).duration_s
            bound = min(voice_dur, music_dur)
            detected = _measure_windows(assets["voice"][2],
                                        voice_dur)
            voice_window = _explicit_window(
                params, "voice", bound, short) \
                or detected["voice_window"]
            quiet_window = _explicit_window(
                params, "quiet", bound, short) \
                or detected["quiet_window"]
            window_warnings = list(detected["warnings"])
            if voice_window is None:
                # Voix silencieuse/non détectée : mesurer sur la
                # durée réelle commune et le dire, pas inventer
                # une fenêtre voix.
                voice_window = (0.0, round(min(bound, 60.0), 3))
                window_warnings.append(
                    "aucun segment vocal détecté : réduction "
                    "mesurée sur la durée commune, ducking non "
                    "prouvé")
            elif voice_window[0] + voice_window[1] > bound:
                voice_window = (voice_window[0], round(
                    max(0.1, bound - voice_window[0]), 3))
                window_warnings.append(
                    "fenêtre voix bornée à la durée de la musique")
            if quiet_window is not None and \
                    quiet_window[0] + quiet_window[1] > bound:
                quiet_window = None
                window_warnings.append(
                    "fenêtre calme hors durée musique : "
                    "quiet_change_db indisponible")
            result = DuckingMixer(engine).run(DuckingJob(
                voice_asset_id=params["voice_asset_id"],
                music_asset_id=params["music_asset_id"],
                output_name="ducking",
                params=DuckingParams(**{
                    k: params[k] for k in
                    ("threshold", "ratio", "attack_ms", "release_ms",
                     "target_lufs", "true_peak_dbtp")}),
                voice_window=voice_window,
                quiet_window=quiet_window))
            produced = Path(result.output_path)
            measurements = {
                "music_lufs": result.music_lufs,
                "voice_lufs": result.voice_lufs,
                "unducked_mix_lufs": result.unducked_mix_lufs,
                "ducked_mix_lufs": result.ducked_mix_lufs,
                "final_lufs": result.final_lufs,
                "final_true_peak_dbtp": result.final_true_peak_dbtp,
                "voice_window": _window_json(voice_window),
                "quiet_window": _window_json(quiet_window),
                "voice_duration_s": round(voice_dur, 3),
                "music_duration_s": round(music_dur, 3),
                "output_duration_s": round(
                    result.probe.duration_s, 3),
                "music_rms_voice_window_db":
                    result.music_rms_voice_window_db,
                "ducked_music_rms_voice_window_db":
                    result.ducked_music_rms_voice_window_db,
                "music_reduction_db": result.music_reduction_db,
                "music_rms_quiet_window_db":
                    result.music_rms_quiet_window_db,
                "ducked_music_rms_quiet_window_db":
                    result.ducked_music_rms_quiet_window_db,
                "quiet_change_db": result.quiet_change_db,
                "detached_artifact": True,
                "attached_to_timeline": False,
                "elapsed_ms": result.duration_ms,  # calcul, pas durée média
                "warnings": window_warnings + result.warnings,
                "unverified": result.unverified}
            kind = "audio_ducking"
        elif short == "audio_dialogue_restore_create" and \
                params.get("separation_task",
                           "restore_dialogue") != \
                "restore_dialogue":
            # Wave6 AUDIO-SEP 532-536/653 : séparation DSP locale
            # réelle (audiosep_wave6), stems WAV publiés un par
            # un dans exports/, mesures centre/reconstruction.
            from yourcut.mcp.audiosep_wave6 import (
                SeparationError, separate)
            work = Path(tempfile.mkdtemp(
                dir=jobs_root, prefix="audiosep-"))
            try:
                stem_files, measurements = separate(
                    assets["source"][2],
                    params["separation_task"], work,
                    strength=params.get(
                        "separation_strength", 1.5))
            except SeparationError as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from None
            artifacts = []
            stem_entries = []
            for stem_name, stem_path, stats in stem_files:
                artifact = _publish_artifact(
                    bundle, short, params, stem_path,
                    f"audio_stem_{stem_name}", "wav",
                    {**measurements, "stem": stem_name,
                     **stats})
                artifacts.append(artifact)
                stem_entries.append(
                    {"name": stem_name,
                     "artifact_id": artifact["artifact_id"],
                     "sha256": artifact["sha256"],
                     "timeline_asset_id": None, **stats})
            # Optionnel (défaut non) : stems aussi enregistrés
            # comme assets audio du projet, utilisables sur la
            # timeline ; aucun clip posé automatiquement.
            register = bool(params.get(
                "register_stems_as_timeline_assets"))
            timeline_asset_ids = []
            revision = params["expected_revision"]
            if register:
                ids, revision = _register_stem_timeline_assets(
                    bundle, params, stem_files, artifacts)
                for entry in stem_entries:
                    entry["timeline_asset_id"] = ids[entry["name"]]
                timeline_asset_ids = [ids[e["name"]]
                                      for e in stem_entries]
            measurements = {
                **measurements, "stems": stem_entries,
                "registered_as_timeline_assets": register,
                "timeline_asset_ids": timeline_asset_ids,
                "attached_to_timeline": False}
            return {"project_id": project_id,
                    "artifact": artifacts[0],
                    "artifacts": artifacts,
                    "measurements": measurements,
                    "revision": revision,
                    "params": params}
        elif short == "audio_dialogue_restore_create":
            from yourcut.engines.ffmpeg.dialogue import (
                DialogueJob, DialogueParams, DialogueRestorer)
            engine = FfmpegEngine(
                bundle, jobs_root,
                {params["asset_id"]: assets["source"][1]})
            # Même correction durée réelle : bruit mesuré dans la
            # fenêtre calme détectée, voix dans le segment vocal.
            source_dur = _probe(assets["source"][2]).duration_s
            detected = _measure_windows(assets["source"][2],
                                        source_dur)
            noise_window = _explicit_window(
                params, "noise", source_dur, short) \
                or detected["quiet_window"]
            voice_window = _explicit_window(
                params, "voice", source_dur, short) \
                or detected["voice_window"]
            window_warnings = list(detected["warnings"])
            if noise_window is None:
                noise_window = (0.0, round(
                    min(source_dur, 60.0), 3))
                window_warnings.append(
                    "aucune fenêtre calme détectée : bruit mesuré "
                    "sur la durée réelle, réduction non isolée")
            result = DialogueRestorer(engine).run(DialogueJob(
                asset_id=params["asset_id"],
                output_name="dialogue",
                params=DialogueParams(**{
                    k: params[k] for k in
                    ("highpass_hz", "hum_hz", "hum_harmonics",
                     "declick", "noise_reduction_db", "leveler",
                     "debreath_strength")}),
                noise_window=noise_window,
                voice_window=voice_window))
            produced = Path(result.output_path)
            measurements = {
                "input_lufs": result.input_lufs,
                "output_lufs": result.output_lufs,
                "noise_window": _window_json(noise_window),
                "voice_window": _window_json(voice_window),
                "source_duration_s": round(source_dur, 3),
                "output_duration_s": round(
                    result.probe.duration_s, 3),
                "noise_reduction_db": result.noise_reduction_db,
                "voice_change_db": result.voice_change_db,
                "hum_reduction_db": result.hum_reduction_db,
                "output_peak_db": result.output_peak_db,
                "leveler_gain_db": result.leveler_gain_db,
                "detached_artifact": True,
                "attached_to_timeline": False,
                "elapsed_ms": result.duration_ms,  # calcul, pas durée média
                "warnings": window_warnings + result.warnings,
                "unverified": result.unverified}
            kind = "audio_dialogue_restore"
        else:  # audio_normalize_create
            produced, measurements = _run_normalize(
                assets["source"][2], params, jobs_root)
            kind = "audio_normalize"
    except FfmpegError as exc:
        raise CanonicalToolError(
            "engine_failed", f"Moteur audio échoué : {exc}") from exc
    artifact = _publish_artifact(bundle, short, params, produced,
                                 kind, "wav", measurements)
    return {"project_id": project_id, "artifact": artifact,
            "measurements": measurements, "params": params}


def _run_normalize(source: Path, params: dict,
                   jobs_root: Path) -> tuple[Path, dict]:
    """Loudnorm deux passes mesurée, WAV 48 kHz publié ensuite."""
    from yourcut.engines._proc import ProcError, run_bounded
    before = _loudnorm_stats(source)
    if before is None:
        raise CanonicalToolError(
            "loudness_unmeasurable",
            "Loudness non mesurable (silence ?) : normalisation "
            "refusée.")
    work = Path(tempfile.mkdtemp(dir=jobs_root, prefix="normalize-"))
    produced = work / "normalized.wav"
    loudnorm = (
        f"loudnorm=I={params['target_lufs']}:"
        f"TP={params['true_peak_dbtp']}:LRA=11:"
        f"measured_I={before['input_i']}:"
        f"measured_TP={before['input_tp']}:"
        f"measured_LRA={before['input_lra']}:"
        f"measured_thresh={before['input_thresh']}:"
        "linear=true,aresample=48000")
    try:
        proc = run_bounded(
            ["ffmpeg", "-hide_banner", "-nostdin", "-y",
             "-protocol_whitelist", "file", "-i", str(source),
             "-map_metadata", "-1", "-map", "0:a:0", "-vn",
             "-af", loudnorm, "-c:a", "pcm_s16le", str(produced)],
            timeout_s=600)
    except (OSError, ProcError) as exc:
        raise CanonicalToolError(
            "engine_failed",
            f"Normalisation échouée (ffmpeg) : {exc}") from exc
    if proc.returncode != 0 or not produced.is_file() \
            or produced.stat().st_size == 0:
        raise CanonicalToolError(
            "engine_failed", "Normalisation échouée : sortie vide.")
    after = _loudnorm_stats(produced)
    # Porte QA de sortie (agent-04 P2) : comme le ducking, une
    # sortie loin de la cible ou au-dessus du plafond TP est dite
    # explicitement au lieu d'être renvoyée en silence.
    warnings = []
    if after is None:
        warnings.append("loudness de sortie non mesurable")
    else:
        if abs(after["input_i"] - params["target_lufs"]) > 1.0:
            warnings.append(
                f"QA normalisation : LUFS de sortie "
                f"{after['input_i']:.2f} à plus de 1 LU de la "
                f"cible {params['target_lufs']}")
        if after["input_tp"] > params["true_peak_dbtp"] + 0.3:
            warnings.append(
                f"QA normalisation : true peak de sortie "
                f"{after['input_tp']:.2f} dBTP au-dessus du "
                f"plafond {params['true_peak_dbtp']} + 0,3")
    measurements = {
        "input_lufs": before["input_i"],
        "input_true_peak_dbtp": before["input_tp"],
        "target_lufs": params["target_lufs"],
        "target_true_peak_dbtp": params["true_peak_dbtp"],
        "output_lufs": after["input_i"] if after else None,
        "output_true_peak_dbtp": after["input_tp"] if after else None,
        "source_duration_s": round(_probe(source).duration_s, 3),
        "output_duration_s": round(_probe(produced).duration_s, 3),
        "detached_artifact": True,
        "attached_to_timeline": False,
        "warnings": warnings,
        "unverified": ["qualité perceptuelle non comparée"]}
    return produced, measurements



# -- vague 4 : presets utilisateur, LUT/couleur, template, interchange,
#    métadonnées, captions/voix provisionnées -------------------------

_USER_PRESETS_MAX = 100
_INTERCHANGE_MAX_BYTES = 16 * 1024 * 1024


def _user_presets_path(root: Path) -> Path:
    return Path(root) / ".yourcut-mcp" / "user-presets.json"


def _load_user_presets(root: Path) -> list:
    path = _user_presets_path(root)
    if not path.is_file() or path.is_symlink():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CanonicalToolError(
            "preset_store_corrupt",
            f"Store de presets utilisateur illisible : {exc}") from exc
    presets = doc.get("presets") if isinstance(doc, dict) else None
    if not isinstance(presets, list) or len(presets) > _USER_PRESETS_MAX \
            or not all(isinstance(p, dict) and isinstance(
                p.get("id"), str) for p in presets):
        raise CanonicalToolError(
            "preset_store_corrupt",
            "Store de presets utilisateur incohérent : refusé.")
    return presets


def _save_user_presets(root: Path, presets: list) -> None:
    path = _user_presets_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"schema": "yourcut.user-presets.v1",
                       "presets": presets}, fh,
                      ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _resolve_preset(root: Path, preset_id: str):
    """Preset du catalogue fermé ou du store utilisateur, sinon refus."""
    try:
        return get_preset(preset_id)
    except (ValueError, KeyError):
        pass
    for entry in _load_user_presets(root):
        if entry.get("id") == preset_id:
            from dataclasses import fields as _dc_fields
            from yourcut.export.presets import DeliveryPreset
            allowed = {f.name for f in _dc_fields(DeliveryPreset)}
            try:
                return DeliveryPreset(**{
                    k: v for k, v in entry.items() if k in allowed})
            except (TypeError, ValueError) as exc:
                raise CanonicalToolError(
                    "preset_store_corrupt",
                    f"Preset utilisateur {preset_id} invalide : {exc}"
                ) from exc
    raise _invalid(f"preset_id inconnu (catalogue fermé et store "
                   f"utilisateur) : {preset_id}")


def _sample_frame_stats(path: Path, at_ms: int) -> dict:
    """Moyenne/écart-type par canal sur image échantillonnée 160 px."""
    probe = _probe(path)
    if not probe.video_codec or not probe.width or not probe.height:
        raise CanonicalToolError(
            "media_unreadable", "Asset sans piste vidéo/image.")
    width = min(160, probe.width)
    height = max(2, round(probe.height * width / probe.width))
    from yourcut.engines._proc import ProcError, run_bounded
    cmd = ["ffmpeg", "-hide_banner", "-nostdin",
           "-protocol_whitelist", "file"]
    if at_ms:
        cmd += ["-ss", f"{at_ms / 1000.0:.3f}"]
    cmd += ["-i", str(path), "-frames:v", "1", "-an",
            "-vf", f"scale={width}:{height}",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    try:
        proc = run_bounded(cmd, timeout_s=120, binary=True,
                           max_stdout_bytes=width * height * 3 + 1024)
    except (OSError, ProcError) as exc:
        raise CanonicalToolError(
            "engine_unavailable",
            f"Extraction d'image impossible (ffmpeg) : {exc}") from exc
    raw = proc.stdout if isinstance(proc.stdout, bytes) else b""
    if proc.returncode != 0 or len(raw) < width * height * 3:
        raise CanonicalToolError(
            "media_unreadable", "Image non extractible (ffmpeg).")
    count = width * height
    means, stds = [], []
    for channel in range(3):
        values = raw[channel:count * 3:3]
        mean = sum(values) / count
        var = sum((v - mean) ** 2 for v in values) / count
        means.append(round(mean, 3))
        stds.append(round(math.sqrt(var), 3))
    return {"mean_rgb": means, "std_rgb": stds,
            "sample_width": width, "sample_height": height}


def _write_affine_cube(path: Path, affine: list, size: int = 17) -> None:
    lines = ['TITLE "YourCut color match"', f"LUT_3D_SIZE {size}",
             "DOMAIN_MIN 0 0 0", "DOMAIN_MAX 1 1 1"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                out = []
                for channel, value in enumerate((r, g, b)):
                    a, offset = affine[channel]
                    out.append(min(1.0, max(
                        0.0, a * (value / (size - 1)) + offset)))
                lines.append(f"{out[0]:.6f} {out[1]:.6f} {out[2]:.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _apply_cube(source: Path, cube: Path, intensity: float,
                work: Path, kind: str, has_audio: bool) -> Path:
    """ffmpeg lut3d (mélangé si intensity<1), MP4 vidéo / PNG image."""
    from yourcut.engines._proc import ProcError, run_bounded
    shutil.copyfile(cube, work / "apply.cube")
    if intensity >= 1.0:
        vf = "lut3d=file=apply.cube"
    else:
        vf = (f"split[a][b];[b]lut3d=file=apply.cube[lut];"
              f"[a][lut]blend=all_mode=normal:"
              f"all_opacity={intensity:.6f}")
    produced = work / ("graded.mp4" if kind == "video"
                       else "graded.png")
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
           "-protocol_whitelist", "file", "-i", str(source),
           "-map_metadata", "-1", "-vf", vf]
    if kind == "video":
        cmd += ["-map", "0:v:0"]
        if has_audio:
            cmd += ["-map", "0:a:0", "-c:a", "copy"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast",
                "-crf", "18", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart"]
    else:
        cmd += ["-frames:v", "1"]
    cmd.append(str(produced))
    try:
        proc = run_bounded(cmd, timeout_s=1800, cwd=work)
    except (OSError, ProcError) as exc:
        raise CanonicalToolError(
            "engine_failed", f"Application LUT échouée : {exc}") from exc
    if proc.returncode != 0 or not produced.is_file() \
            or produced.stat().st_size == 0:
        raise CanonicalToolError(
            "engine_failed", "Application LUT échouée : sortie vide.")
    return produced


def _template_doc(template_id: str) -> dict:
    from yourcut.templates.catalogue import (
        CatalogueError, build_catalogue)
    try:
        catalogue = build_catalogue()
    except CatalogueError as exc:
        raise CanonicalToolError("catalogue_unavailable",
                                 str(exc)) from exc
    if template_id not in {t["id"] for t in catalogue["templates"]}:
        raise _invalid(f"template_id hors catalogue fermé : "
                       f"{template_id}")
    templates_dir = Path(__file__).resolve().parents[1] / "templates"
    index = json.loads((templates_dir / "index.json").read_text(
        encoding="utf-8"))
    entry = next(e for e in index["templates"]
                 if e["id"] == template_id)
    doc = json.loads((templates_dir / entry["file"]).read_text(
        encoding="utf-8"))
    if doc.get("id") != template_id or not doc.get("elements"):
        raise CanonicalToolError(
            "catalogue_unavailable",
            f"Template {template_id} incohérent : refusé.")
    return doc


def _template_texts(doc: dict, texts: list) -> dict:
    props = {p["name"]: p for p in doc.get("props") or []}
    values = {name: str(p.get("default") or "")
              for name, p in props.items()}
    for item in texts or []:
        name, value = item["name"], item["value"]
        if name not in props:
            raise _invalid(f"template_render_create : prop inconnue "
                           f"{name} (props : {sorted(props)})")
        if len(value) > int(props[name].get("max_chars") or 500):
            raise _invalid(
                f"template_render_create : {name} dépasse "
                f"max_chars={props[name].get('max_chars')}")
        values[name] = value
    for name, prop in props.items():
        if prop.get("required") and not values.get(name, "").strip():
            raise _invalid(f"template_render_create : prop requise "
                           f"vide : {name}")
    return values


def _font_path(bold: bool) -> Optional[Path]:
    names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf",
              "NotoSans-Bold.ttf"] if bold else
             ["DejaVuSans.ttf", "LiberationSans-Regular.ttf",
              "NotoSans-Regular.ttf"])
    for base in ("/usr/share/fonts/truetype/dejavu",
                 "/usr/share/fonts/truetype/liberation",
                 "/usr/share/fonts/truetype/noto",
                 "/usr/share/fonts"):
        for name in names:
            candidate = Path(base) / name
            if candidate.is_file():
                return candidate
    return None


def _check_template_engine() -> None:
    try:
        import PIL.Image  # noqa: F401
    except ImportError as exc:
        raise CanonicalToolError(
            "engine_unavailable",
            "Rendu template indisponible : Pillow non installé côté "
            "serveur local, aucune approbation demandée.") from exc
    if _font_path(False) is None:
        raise CanonicalToolError(
            "engine_unavailable",
            "Rendu template indisponible : aucune police système "
            "trouvée, aucune approbation demandée.")


def _parse_color(value, tokens: dict, default=(0, 0, 0, 255)):
    raw = tokens.get(value, value) if isinstance(value, str) else value
    if not isinstance(raw, str):
        return default
    raw = raw.strip()
    if raw.startswith("#") and len(raw) in (7, 9):
        try:
            rgb = tuple(int(raw[i:i + 2], 16) for i in (1, 3, 5))
            alpha = int(raw[7:9], 16) if len(raw) == 9 else 255
            return (*rgb, alpha)
        except ValueError:
            return default
    match = re.fullmatch(
        r"rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)", raw)
    if match:
        alpha = float(match.group(4)) if match.group(4) else 1.0
        return (int(match.group(1)), int(match.group(2)),
                int(match.group(3)), round(255 * alpha))
    return default


def _render_template_png(doc: dict, fmt: str, width: Optional[int],
                         values: dict, produced: Path) -> dict:
    _check_template_engine()
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    canvas = (doc.get("formats") or {}).get(fmt, {}).get("canvas_px")
    if not canvas:
        raise _invalid(f"template_render_create : format {fmt} "
                       "absent du template")
    base_w, base_h = int(canvas[0]), int(canvas[1])
    out_w = int(width or base_w)
    out_h = max(2, round(base_h * out_w / base_w))
    tokens = (doc.get("theme") or {}).get("tokens") or {}
    scale = min(out_w, out_h) / 1080.0
    image = Image.new("RGBA", (out_w, out_h),
                      _parse_color("bg", tokens, (6, 10, 20, 255)))
    draw = ImageDraw.Draw(image, "RGBA")
    for element in doc["elements"]:
        layout = (element.get("layouts") or {}).get(fmt)
        if not layout:
            continue
        x, y = layout["x"] * out_w, layout["y"] * out_h
        w, h = layout["w"] * out_w, layout["h"] * out_h
        style = element.get("style") or {}
        if element.get("kind") == "shape":
            if element.get("role") == "background":
                top = _parse_color(style.get("fill"), tokens)
                bottom = _parse_color(style.get("gradient_to"),
                                      tokens, top)
                for row in range(out_h):
                    ratio = row / max(1, out_h - 1)
                    draw.line(
                        [(0, row), (out_w, row)],
                        fill=tuple(round(top[i] + (bottom[i] - top[i])
                                         * ratio)
                                   for i in range(3)) + (255,))
                orbs = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                orb_draw = ImageDraw.Draw(orbs)
                for idx, token in enumerate(style.get("orbs") or []):
                    cx = out_w * (0.18 + 0.32 * idx)
                    cy = out_h * (0.22 + 0.18 * idx)
                    radius = min(out_w, out_h) * 0.28
                    color = _parse_color(token, tokens)
                    orb_draw.ellipse(
                        [cx - radius, cy - radius, cx + radius,
                         cy + radius], fill=(*color[:3], 70))
                image.alpha_composite(orbs.filter(
                    ImageFilter.GaussianBlur(
                        max(8, int(style.get("orb_blur_px", 60)
                                   * scale)))))
                draw = ImageDraw.Draw(image, "RGBA")
                continue
            fill = _parse_color(style.get("fill"), tokens,
                                (0, 0, 0, 0))
            border = _parse_color(style.get("border"), tokens,
                                  (0, 0, 0, 0))
            radius = min(int(style.get("radius_px", 0) * scale),
                         max(0, int(min(w, h) / 2) - 1))
            if radius <= 0 or min(w, h) < 8:
                draw.rectangle([x, y, x + w, y + h], fill=fill,
                               outline=border if border[3] else None)
            else:
                draw.rounded_rectangle(
                    [x, y, x + w, y + h], radius=radius,
                    fill=fill,
                    outline=border if border[3] else None,
                    width=max(1, int(style.get("border_width_px", 1)
                                     * scale)))
        elif element.get("kind") == "text":
            text = values.get(element.get("prop") or "",
                              element.get("fixed_text") or "")
            if not str(text).strip():
                continue
            text = str(text)
            if style.get("uppercase"):
                text = text.upper()
            size = max(10, int(style.get("font_size_px_1080", 40)
                               * scale))
            bold = int(style.get("font_weight", 500)) >= 600
            font_file = _font_path(bold) or _font_path(False)
            align = style.get("align", "left")
            color = _parse_color(style.get("color"), tokens,
                                 (248, 250, 252, 255))
            # Réduction jusqu'à tenir dans la boîte (jamais de débord).
            while size > 10:
                font = ImageFont.truetype(str(font_file), size)
                words, lines, current = text.split(), [], ""
                for word in words:
                    trial = f"{current} {word}".strip()
                    if draw.textlength(trial, font=font) <= w \
                            or not current:
                        current = trial
                    else:
                        lines.append(current)
                        current = word
                if current:
                    lines.append(current)
                line_h = size * float(style.get("line_height", 1.2))
                if len(lines) * line_h <= h * 1.15 and all(
                        draw.textlength(line, font=font) <= w
                        for line in lines):
                    break
                size = int(size * 0.9)
            font = ImageFont.truetype(str(font_file), size)
            line_h = size * float(style.get("line_height", 1.2))
            ty = y + max(0.0, (h - len(lines) * line_h) / 2)
            for line in lines:
                line_w = draw.textlength(line, font=font)
                tx = (x + (w - line_w) / 2 if align == "center"
                      else x + w - line_w if align == "right" else x)
                draw.text((tx, ty), line, font=font, fill=color)
                ty += line_h
    image.convert("RGB").save(produced, format="PNG")
    return {"template_id": doc["id"], "format": fmt,
            "width": out_w, "height": out_h,
            "texts": values,
            "animation_rendered": False,
            "note_fr": "PNG statique état final : formes et textes "
                       "du template validé, animation ressort et "
                       "flou d'arrière-plan non rendus."}


def _confined_root_file(root: Path, file: str) -> Path:
    root_resolved = Path(root).resolve()
    candidate = Path(root) / file
    if candidate.is_symlink():
        raise CanonicalToolError(
            "path_refused", "Lien symbolique refusé (confinement).")
    resolved = candidate.resolve()
    if root_resolved not in resolved.parents \
            or not resolved.is_file():
        raise CanonicalToolError(
            "path_refused",
            "Fichier introuvable ou hors de la racine locale : "
            "refusé.")
    if resolved.stat().st_size > _INTERCHANGE_MAX_BYTES:
        raise CanonicalToolError(
            "interchange_invalid",
            "Fichier d'échange au-delà du plafond 16 Mio.")
    return resolved


def _rt_ms(value) -> Optional[int]:
    if not isinstance(value, Mapping):
        return None
    rate = value.get("rate")
    ticks = value.get("value")
    if not isinstance(rate, (int, float)) or not rate \
            or not isinstance(ticks, (int, float)):
        return None
    return round(1000 * float(ticks) / float(rate))


def _parse_otio(doc: dict) -> tuple:
    tracks, losses, captions = [], [], []
    stack = doc.get("tracks") or {}
    for marker in stack.get("markers") or []:
        rng = marker.get("marked_range") or {}
        start = _rt_ms(rng.get("start_time")) or 0
        duration = _rt_ms(rng.get("duration")) or 0
        captions.append({"start_ms": start,
                         "end_ms": start + duration,
                         "text": str(marker.get("name") or "")[:500]})
    for track in stack.get("children") or []:
        clips, cursor = [], 0
        for child in track.get("children") or []:
            schema = str(child.get("OTIO_SCHEMA") or "")
            rng = child.get("source_range") or {}
            duration = _rt_ms(rng.get("duration")) or 0
            if schema.startswith("Gap"):
                cursor += duration
                continue
            if not schema.startswith("Clip"):
                losses.append(f"élément OTIO ignoré : {schema}")
                continue
            refs = child.get("media_references") or {}
            ref = refs.get(child.get("active_media_reference_key")
                           or "DEFAULT_MEDIA") or {}
            media = ref.get("target_url") or ref.get("name")
            speed = 1.0
            for effect in child.get("effects") or []:
                if effect.get("effect_name") == "LinearTimeWarp":
                    speed = float(effect.get("time_scalar") or 1.0)
                else:
                    losses.append(
                        f"effet OTIO non importé : "
                        f"{effect.get('effect_name')}")
            clips.append({
                "name": str(child.get("name") or "")[:200],
                "media": str(media)[:500] if media else None,
                "start_ms": cursor, "duration_ms": duration,
                "source_in_ms": _rt_ms(rng.get("start_time")) or 0,
                "speed": speed})
            cursor += duration
            if len(clips) > 10000:
                raise CanonicalToolError(
                    "interchange_invalid", "Plus de 10000 clips.")
        tracks.append({"name": str(track.get("name") or "")[:200],
                       "kind": str(track.get("kind") or ""),
                       "clips": clips})
    return ({"name": str(doc.get("name") or "Import OTIO")[:200],
             "tracks": tracks}, captions, losses)


def _parse_edl(text: str, fps: int) -> tuple:
    clips, losses = [], []
    title = "Import EDL"
    pattern = re.compile(
        r"^(\d+)\s+(\S+)\s+([A-Za-z0-9]+)\s+(\S+)\s+"
        r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+"
        r"(\d{2}:\d{2}:\d{2}[:;]\d{2})\s+(\d{2}:\d{2}:\d{2}[:;]\d{2})")

    def tc_ms(tc: str) -> int:
        parts = re.split(r"[:;]", tc)
        h, m, sec, frames = (int(p) for p in parts)
        return round(1000 * (h * 3600 + m * 60 + sec
                             + frames / fps))

    for line in text.splitlines():
        line = line.strip()
        if line.upper().startswith("TITLE:"):
            title = line[6:].strip()[:200] or title
            continue
        match = pattern.match(line)
        if not match:
            if line and not line.startswith("*") \
                    and not line.upper().startswith("FCM:") \
                    and len(losses) < 100:
                losses.append(f"ligne EDL non importée : {line[:80]}")
            continue
        _event, reel, track, transition, src_in, src_out, \
            rec_in, rec_out = match.groups()
        if transition.upper() not in ("C", "CUT"):
            losses.append(f"transition EDL {transition} non importée "
                          f"(clip {reel} importé en coupe)")
        clips.append({
            "name": reel, "media": reel, "track": track,
            "start_ms": tc_ms(rec_in),
            "duration_ms": max(0, tc_ms(rec_out) - tc_ms(rec_in)),
            "source_in_ms": tc_ms(src_in), "speed": 1.0})
        if len(clips) > 10000:
            raise CanonicalToolError(
                "interchange_invalid", "Plus de 10000 clips.")
    if not clips:
        raise CanonicalToolError(
            "interchange_invalid",
            "Aucun événement EDL CMX 3600 reconnu.")
    by_track: dict = {}
    for clip in clips:
        by_track.setdefault(clip.pop("track"), []).append(clip)
    tracks = [{"name": name, "kind": "", "clips": items}
              for name, items in by_track.items()]
    return {"name": title, "tracks": tracks}, [], losses


def _fcpxml_ms(value) -> int:
    if not value:
        return 0
    match = re.fullmatch(r"(?:(\d+)/(\d+)|(\d+(?:\.\d+)?))s",
                         str(value).strip())
    if not match:
        return 0
    if match.group(1):
        return round(1000 * int(match.group(1))
                     / int(match.group(2)))
    return round(1000 * float(match.group(3)))


def _parse_fcpxml(text: str) -> tuple:
    import xml.etree.ElementTree as ET
    # Vague 6 : l'export FCPXML maison émet le DOCTYPE standard
    # « <!DOCTYPE fcpxml> » que l'import refusait (aller-retour
    # cassé, prouvé par harnais). On accepte ce DOCTYPE nu exact
    # (retiré avant parse) et on refuse toujours ENTITY, les
    # sous-ensembles internes « [ » et les DTD externes
    # SYSTEM/PUBLIC (XXE/billion-laughs).
    if "<!ENTITY" in text:
        raise CanonicalToolError(
            "interchange_invalid",
            "FCPXML avec ENTITY refusé (parseur borné).")
    doctype = re.search(r"<!DOCTYPE[^>]*>", text)
    if doctype:
        decl = doctype.group(0)
        if "[" in decl or "SYSTEM" in decl or "PUBLIC" in decl:
            raise CanonicalToolError(
                "interchange_invalid",
                "FCPXML avec DOCTYPE à sous-ensemble/DTD externe "
                "refusé (parseur borné).")
        text = text[:doctype.start()] + text[doctype.end():]
    try:
        root_el = ET.fromstring(text)
    except ET.ParseError as exc:
        raise CanonicalToolError(
            "interchange_invalid", f"FCPXML illisible : {exc}") from exc
    assets = {}
    for asset in root_el.iter("asset"):
        src = asset.get("src")
        if asset.get("id") and src:
            assets[asset.get("id")] = src
    clips, losses = [], []
    for clip in root_el.iter("asset-clip"):
        clips.append({
            "name": str(clip.get("name") or "")[:200],
            "media": assets.get(clip.get("ref")),
            "start_ms": _fcpxml_ms(clip.get("offset")),
            "duration_ms": _fcpxml_ms(clip.get("duration")),
            "source_in_ms": _fcpxml_ms(clip.get("start")),
            "speed": 1.0})
        if len(clips) > 10000:
            raise CanonicalToolError(
                "interchange_invalid", "Plus de 10000 clips.")
    if not clips:
        raise CanonicalToolError(
            "interchange_invalid",
            "Aucun asset-clip FCPXML reconnu.")
    project = root_el.find(".//project")
    name = project.get("name") if project is not None else None
    return ({"name": str(name or "Import FCPXML")[:200],
             "tracks": [{"name": "spine", "kind": "Video",
                         "clips": clips}]}, [], losses)


def _parse_interchange(path: Path, fmt: str, fps: int) -> dict:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise CanonicalToolError(
            "interchange_invalid",
            f"Fichier d'échange illisible : {exc}") from exc
    if len(raw) > _INTERCHANGE_MAX_BYTES:
        raise CanonicalToolError(
            "interchange_invalid",
            "Fichier d'échange au-delà du plafond 16 Mio.")
    # AAF (id 53) : conteneur CFB parsé par core.aaf_import (borné,
    # stdlib) avant tout décodage texte. OMF reste refusé typé.
    suffix = path.suffix.lower()
    if (isinstance(fmt, str) and fmt.lower() == "omf") \
            or suffix in (".omf", ".omfi"):
        raise CanonicalToolError(
            "interchange_binary_unsupported",
            "Fichier OMF binaire (conteneur CFB) reconnu mais "
            "import non branché : aucun clip importé. Alternatives "
            "prouvées : AAF, OTIO, EDL, FCPXML.")
    if raw[:8] == bytes.fromhex("d0cf11e0a1b11ae1") \
            or (isinstance(fmt, str) and fmt.lower() == "aaf") \
            or suffix == ".aaf":
        from yourcut.core.aaf_import import AafImportError, parse_aaf
        try:
            parsed = parse_aaf(raw)
        except AafImportError as exc:
            raise CanonicalToolError(
                "interchange_invalid", str(exc)) from None
        return {"schema": "yourcut.interchange-import.v1",
                "source_format": "aaf",
                "timeline": {"name": parsed["name"],
                             "tracks": parsed["tracks"]},
                "captions": [], "losses": parsed["losses"],
                "clip_count": parsed["clip_count"],
                "duration_ms": parsed["duration_ms"],
                "mob_count": parsed["mob_count"],
                "applied_to_project_timeline": False,
                "note_fr": "Timeline AAF normalisée en artefact "
                           "seulement : médias référencés par nom "
                           "de locator, aucun clip appliqué au "
                           "projet (apply=true pour relinker sur "
                           "les assets existants)."}
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CanonicalToolError(
            "interchange_invalid",
            f"Fichier d'échange illisible (UTF-8 attendu) : {exc}"
        ) from exc
    detected = fmt
    if detected == "auto":
        suffix = path.suffix.lower()
        if suffix in (".otio", ".json"):
            detected = "otio"
        elif suffix == ".edl":
            detected = "edl"
        elif suffix in (".fcpxml", ".xml"):
            detected = "fcpxml"
        elif text.lstrip().startswith("{"):
            detected = "otio"
        elif "<fcpxml" in text[:2000]:
            detected = "fcpxml"
        else:
            detected = "edl"
    try:
        if detected == "otio":
            doc = json.loads(text)
            if not isinstance(doc, dict) or not str(
                    doc.get("OTIO_SCHEMA") or "").startswith("Timeline"):
                raise CanonicalToolError(
                    "interchange_invalid",
                    "OTIO : Timeline.1 attendu à la racine.")
            timeline, captions, losses = _parse_otio(doc)
        elif detected == "edl":
            timeline, captions, losses = _parse_edl(text, fps)
        elif detected == "fcpxml":
            timeline, captions, losses = _parse_fcpxml(text)
        else:
            # Jamais de FCPXML par défaut : un format inconnu est
            # refusé typé, pas parsé comme autre chose.
            raise CanonicalToolError(
                "interchange_invalid",
                f"Format d'échange inconnu : {detected!r} "
                "(auto|otio|edl|fcpxml)")
    except (ValueError, UnicodeDecodeError) as exc:
        raise CanonicalToolError(
            "interchange_invalid",
            f"Fichier d'échange illisible : {exc}") from exc
    total_clips = sum(len(t["clips"]) for t in timeline["tracks"])
    if total_clips == 0:
        raise CanonicalToolError(
            "interchange_invalid", "Aucun clip importable reconnu.")
    duration = max(
        (c["start_ms"] + c["duration_ms"]
         for t in timeline["tracks"] for c in t["clips"]),
        default=0)
    return {"schema": "yourcut.interchange-import.v1",
            "source_format": detected, "timeline": timeline,
            "captions": captions, "losses": losses[:100],
            "clip_count": total_clips, "duration_ms": duration,
            "applied_to_project_timeline": False,
            "note_fr": "Timeline normalisée en artefact seulement : "
                       "médias référencés par nom/URL d'origine, "
                       "aucun clip appliqué au projet."}


def _slug_tag(value: str) -> str:
    import unicodedata
    folded = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(c for c in folded
                         if not unicodedata.combining(c))
    return re.sub(r"[^A-Za-z0-9]", "", ascii_only)


_PLATFORM_TITLE_MAX = {"youtube": 100,
                       "youtube_shorts": 100, "tiktok": 2200,
                       "instagram": 2200, "instagram_reels": 2200,
                       "x": 280, "facebook": 255,
                       "facebook_reels": 255, "linkedin": 200,
                       "vimeo": 128, "twitch": 140, "other": 200}


def _metadata_build(doc: dict, params: dict) -> dict:
    platform = params["platform"]
    language = params.get("language", "fr")
    topic = (params.get("topic") or "").strip()
    project_name = str(doc.get("name") or params["project_id"])
    base_title = topic or project_name
    timelines = doc.get("timelines") if isinstance(
        doc.get("timelines"), list) else []
    clip_count = sum(len(t.get("clips") or []) for t in timelines
                     if isinstance(t, dict))
    caption_texts = []
    for entry in doc.get("captions") or []:
        if isinstance(entry, dict):
            if entry.get("text"):
                caption_texts.append(str(entry["text"]))
            for cue in entry.get("cues") or []:
                if isinstance(cue, dict) and cue.get("text"):
                    caption_texts.append(str(cue["text"]))
    excerpt = " ".join(caption_texts)[:280].strip()
    if language == "en":
        titles = [base_title, f"{base_title} — full video",
                  f"Watch: {base_title}"]
        description = (f"{base_title}\n\nEdited with YourCut AI "
                       f"by Quantum.")
    else:
        titles = [base_title, f"{base_title} — vidéo complète",
                  f"À voir : {base_title}"]
        description = (f"{base_title}\n\nMontage réalisé avec "
                       f"YourCut AI by Quantum.")
    if excerpt:
        description += f"\n\n{excerpt}"
    limit = _PLATFORM_TITLE_MAX[platform]
    titles = list(dict.fromkeys(t[:limit] for t in titles))
    tags = []
    for keyword in list(params.get("keywords") or []) + \
            ([topic] if topic else []):
        tag = _slug_tag(keyword)
        if tag and tag.lower() not in {t.lower() for t in tags}:
            tags.append(tag)
    hashtags = ["#" + t for t in tags[:15]]
    # Chapitres (vague 12, candidate matrice 909) : dérivés des
    # clips de la première timeline (début réel en ticks, titre =
    # nom d'asset sinon id de clip), format YouTube "MM:SS Titre"
    # ajouté à la description ; aucun chapitre inventé sans clip.
    chapters = []
    asset_names = {a.get("id"): a.get("name")
                   for a in doc.get("assets") or []
                   if isinstance(a, dict)}
    first_timeline = next((t for t in timelines
                           if isinstance(t, dict)
                           and t.get("clips")), None)
    if first_timeline:
        clips = [c for c in first_timeline.get("clips") or []
                 if isinstance(c, dict)
                 and isinstance(c.get("start_ticks"), int)]
        for clip in sorted(clips,
                           key=lambda c: c["start_ticks"]):
            start_s = clip["start_ticks"] / 254_016_000_000
            title = str(asset_names.get(clip.get("asset_id"))
                        or clip.get("id") or "Chapitre")[:80]
            chapters.append({"start_s": round(start_s, 3),
                             "title": title})
    if chapters:
        lines = []
        for chapter in chapters:
            total = int(chapter["start_s"])
            stamp = (f"{total // 3600:02d}:"
                     f"{total % 3600 // 60:02d}:{total % 60:02d}"
                     if total >= 3600 else
                     f"{total // 60:02d}:{total % 60:02d}")
            lines.append(f"{stamp} {chapter['title']}")
        description += "\n\n" + "\n".join(lines)
    if hashtags:
        description += "\n\n" + " ".join(hashtags)
    return {"platform": platform, "language": language,
            "titles": titles, "description": description,
            "hashtags": hashtags, "clip_count": clip_count,
            "chapters": chapters,
            "method": "gabarit déterministe local (aucune IA, "
                      "aucune plateforme contactée)",
            "note_fr": "Métadonnées à relire et adapter avant "
                       "publish_create (paquet local, aucun envoi)."}


def _captions_provisioning(model: str = "small",
                           task: str = "captions_generate") -> tuple:
    """Provisionnement hôte obligatoire (L9) : venv + model_dir +
    snapshot du modèle demandé présents, sinon refus
    engine_unavailable nommant le modèle, avant approbation.
    Rien n'est téléchargé. Wave42 : le refus porte l'ID MATRICE
    de la tâche (557/559/569/570) et ``non_promotable``."""
    python_bin = os.environ.get("YOURCUT_CAPTIONS_PYTHON")
    model_dir = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR")
    from yourcut.mcp.wave42_engines import refusal_message
    if not python_bin or not Path(python_bin).is_file() \
            or not model_dir or not Path(model_dir).is_dir():
        raise CanonicalToolError(
            "engine_unavailable", refusal_message(task, model))
    from yourcut.engines.captions.engine import (
        whisper_snapshot_present)
    if not whisper_snapshot_present(model_dir, model):
        raise CanonicalToolError(
            "engine_unavailable", refusal_message(task, model))
    return python_bin, model_dir

def _voice_provisioning() -> tuple:
    python_bin = os.environ.get("YOURCUT_KOKORO_PYTHON")
    model_dir = os.environ.get("YOURCUT_KOKORO_MODEL_DIR")
    if not python_bin or not Path(python_bin).is_file() \
            or not model_dir or not Path(model_dir).is_dir():
        raise CanonicalToolError(
            "engine_unavailable",
            "voice_synthesize non provisionné côté serveur local : "
            "définir YOURCUT_KOKORO_PYTHON (python avec kokoro-onnx) "
            "et YOURCUT_KOKORO_MODEL_DIR (dossier contenant "
            "kokoro-v1.0.onnx + voices-v1.0.bin, poids de "
            "l'utilisateur), puis relancer le serveur. Rien n'est "
            "téléchargé, aucune approbation demandée.")
    for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        if not (Path(model_dir) / name).is_file():
            raise CanonicalToolError(
                "engine_unavailable",
                f"Poids Kokoro absent du dossier provisionné : "
                f"{name}.")
    return python_bin, model_dir


# -- vague 3 lecture : scopes numériques, mètres, journal publish ----

def _scopes_from_rgb(project_id, asset_id, at_ms, width, height, raw,
                     columns, scopes, include_legal_range=False):
    """Scopes mesurés sur l'échantillon RGB24 (formules déclarées).

    Luma Rec.709, Cb/Cr BT.601 depuis RGB 8 bits, histogramme 32
    cases, waveform/parade par colonnes de l'échantillon réduit.
    Aucune alerte inventée : seuils sur les valeurs mesurées.
    """
    count = width * height
    channels = ([], [], [])
    luma = []
    hist = {name: [0] * 32 for name in ("r", "g", "b", "y")}
    col_y = [[255, 0, 0, 0] for _ in range(columns)]  # min,max,sum,n
    col_rgb = [[[0, 0] for _ in range(3)] for _ in range(columns)]
    hue_bins = [0.0] * 12
    sat_sum = sat_max = cb_sum = cr_sum = 0.0
    # Vague 20 : tons chair heuristiques (même masque Cb/Cr que
    # la correction de peau color_update : cr 138..178,
    # cb 82..132 BT.601 ; heuristique couleur déclarée, pas une
    # détection de visage).
    skin_n = 0
    skin_rgb = [0, 0, 0]
    skin_cb = skin_cr = 0.0
    clipped_black = clipped_white = 0
    legal_out = 0  # 1160 : Y hors 16-235 ou Cb/Cr hors 16-240
    for i in range(count):
        r, g, b = raw[3 * i], raw[3 * i + 1], raw[3 * i + 2]
        y = 0.2126 * r + 0.7152 * g + 0.0722 * b
        for idx, value in enumerate((r, g, b)):
            channels[idx].append(value)
            hist["rgb"[idx]][min(value // 8, 31)] += 1
        luma.append(y)
        hist["y"][min(int(y) // 8, 31)] += 1
        col = min((i % width) * columns // width, columns - 1)
        cell = col_y[col]
        cell[0] = min(cell[0], y)
        cell[1] = max(cell[1], y)
        cell[2] += y
        cell[3] += 1
        for idx, value in enumerate((r, g, b)):
            col_rgb[col][idx][0] += value
            col_rgb[col][idx][1] += 1
        cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
        cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
        cb_sum += cb
        cr_sum += cr
        if 138 <= cr <= 178 and 82 <= cb <= 132:
            skin_n += 1
            skin_rgb[0] += r
            skin_rgb[1] += g
            skin_rgb[2] += b
            skin_cb += cb
            skin_cr += cr
        if not (16 <= y <= 235 and 16 <= cb <= 240
                and 16 <= cr <= 240):
            legal_out += 1
        sat = math.hypot(cb - 128, cr - 128)
        sat_sum += sat
        sat_max = max(sat_max, sat)
        if sat > 8:
            hue = math.degrees(math.atan2(cr - 128, cb - 128)) % 360
            hue_bins[int(hue // 30) % 12] += sat
        if r <= 2 and g <= 2 and b <= 2:
            clipped_black += 1
        if r >= 253 and g >= 253 and b >= 253:
            clipped_white += 1

    def stats(values):
        return {"min": round(min(values), 2),
                "max": round(max(values), 2),
                "mean": round(sum(values) / len(values), 2)}

    levels = {name: stats(channels[idx])
              for idx, name in enumerate(("r", "g", "b"))}
    levels["y"] = stats(luma)
    levels["clipped_black_percent"] = round(
        100 * clipped_black / count, 3)
    levels["clipped_white_percent"] = round(
        100 * clipped_white / count, 3)
    out_scopes = {}
    wanted = list(dict.fromkeys(scopes))
    if "histogram" in wanted:
        out_scopes["histogram"] = {
            "bins": 32, "bin_width": 8,
            "percent": {name: [round(100 * n / count, 3)
                               for n in bins]
                        for name, bins in hist.items()}}
    if "waveform" in wanted:
        out_scopes["waveform"] = {
            "columns": columns, "unit": "percent_luma_rec709",
            "min": [round(100 * c[0] / 255, 2) for c in col_y],
            "max": [round(100 * c[1] / 255, 2) for c in col_y],
            "mean": [round(100 * (c[2] / c[3]) / 255, 2)
                     for c in col_y]}
    if "parade" in wanted:
        out_scopes["parade"] = {
            "columns": columns, "unit": "mean_0_255",
            **{name: [round(col_rgb[c][idx][0] / col_rgb[c][idx][1], 2)
                      for c in range(columns)]
               for idx, name in enumerate(("r", "g", "b"))}}
    if "vectorscope" in wanted:
        total_hue = sum(hue_bins)
        out_scopes["vectorscope"] = {
            "formula": "Cb/Cr BT.601 depuis RGB 8 bits",
            "cb_mean": round(cb_sum / count, 2),
            "cr_mean": round(cr_sum / count, 2),
            "saturation_mean": round(sat_sum / count, 2),
            "saturation_max": round(sat_max, 2),
            "hue_bins_30deg_percent": [
                round(100 * n / total_hue, 2) if total_hue else 0.0
                for n in hue_bins]}
    if "skin" in wanted:
        out_scopes["skin"] = {
            "formula": "masque heuristique Cb/Cr BT.601 "
                       "(cr 138..178, cb 82..132), pas détection "
                       "de visage",
            "skin_percent": round(100 * skin_n / count, 3),
            "skin_pixels": skin_n,
            "mean_rgb": ([round(v / skin_n, 2) for v in skin_rgb]
                         if skin_n else None),
            "cb_mean": (round(skin_cb / skin_n, 2)
                        if skin_n else None),
            "cr_mean": (round(skin_cr / skin_n, 2)
                        if skin_n else None)}
    alerts = []
    if levels["clipped_white_percent"] > 1:
        alerts.append(
            f"Hautes lumières écrêtées : "
            f"{levels['clipped_white_percent']} % de pixels ≥ 253.")
    if levels["clipped_black_percent"] > 1:
        alerts.append(
            f"Noirs bouchés : {levels['clipped_black_percent']} % "
            "de pixels ≤ 2.")
    if not alerts:
        alerts.append("Aucun écrêtage noir/blanc > 1 % mesuré sur "
                      "l'échantillon (ne prouve pas l'étalonnage).")
    result = {"project_id": project_id, "asset_id": asset_id,
            "at_ms": at_ms,
            "sample": {"width": width, "height": height,
                       "pixels": count,
                       "note_fr": "Échantillon réduit à 320 px de "
                                  "large max, image extraite en "
                                  "mémoire, aucun fichier produit."},
            "levels": levels, "scopes": out_scopes,
            "alerts_fr": alerts}
    if include_legal_range:
        ratio = legal_out / count if count else 0.0
        result["legal_range"] = {
            "feature_id": 1160,
            "limits_8bit": {"y": [16, 235], "cb_cr": [16, 240]},
            "out_of_range_percent": round(100 * ratio, 4),
            "out_of_range_ratio": round(ratio, 6),
            "max_out_of_range_ratio": 0.001,
            "legal": ratio <= 0.001,
            "note_fr": "Mesuré sur l'échantillon RGB réduit "
                       "(Y Rec.709, Cb/Cr BT.601) ; le verdict "
                       "fichier complet est qa_file_check "
                       "check_legal_color (BRNG signalstats)."}
    return result


_ASTATS_KEYS = {
    "Peak level dB": "peak_level_db",
    "RMS level dB": "rms_level_db",
    "RMS peak dB": "rms_peak_db",
    "DC offset": "dc_offset",
}


def _parse_astats(stderr: str) -> list[dict]:
    """Sections Channel/Overall du résumé astats (dernière passe).

    ``-inf`` devient ``None`` déclaré (silence), jamais un nombre.
    """
    sections: dict[str, dict] = {}
    current = None
    for line in stderr.splitlines():
        match = re.search(r"(?:Channel:\s*(\d+)|Overall)\s*$", line)
        if match:
            label = match.group(1)
            current = "overall" if label is None else int(label)
            sections[current] = {"channel": current}
            continue
        if current is None:
            continue
        for label, key in _ASTATS_KEYS.items():
            match = re.search(
                re.escape(label) + r":\s*(-?[\d.]+|-inf)\s*$", line)
            if match:
                raw = match.group(1)
                sections[current][key] = (
                    None if raw == "-inf" else float(raw))
    ordered = [sections[k] for k in sorted(
        (k for k in sections if k != "overall"))]
    if "overall" in sections:
        ordered.append(sections["overall"])
    return [s for s in ordered if len(s) > 1]


def _loudnorm_stats_window(path: Path, window: list) -> Optional[dict]:
    """Loudnorm mesurée sur la fenêtre (même contrat que whole-file)."""
    if not window:
        return _loudnorm_stats(path)
    from yourcut.engines._proc import ProcError, run_bounded
    try:
        proc = run_bounded(
            ["ffmpeg", "-hide_banner", "-nostdin",
             "-protocol_whitelist", "file", "-i", str(path),
             *window, "-vn", "-map", "0:a:0",
             "-af", "loudnorm=print_format=json",
             "-f", "null", "-"], timeout_s=600)
    except (OSError, ProcError) as exc:
        raise CanonicalToolError(
            "engine_unavailable",
            f"Mesure loudness impossible (ffmpeg) : {exc}") from exc
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
    if not match:
        return None
    stats = json.loads(match.group(0))
    values = {k: float(stats[k]) for k in
              ("input_i", "input_tp", "input_lra", "input_thresh")}
    if not all(math.isfinite(v) for v in values.values()) \
            or values["input_i"] <= -70:
        return None
    return values



class CanonicalTools:
    """Dispatch des canoniques branchés sur une racine de bundles."""

    def __init__(self, root: str | Path, *, job_manager: Any = None):
        self.root = Path(root)
        # JobManager vivant du serveur local (job_priority_set) ;
        # absent = refus typé, jamais d'exécution sur un store mort.
        self._job_manager = job_manager

    # -- dispatch ---------------------------------------------------

    def call(self, name: str,
             args: Optional[Mapping[str, Any]] = None) -> dict:
        if not isinstance(name, str) or not name:
            raise _invalid("nom d'outil : chaîne requise")
        if args is not None and not isinstance(args, Mapping):
            raise _invalid("arguments : objet requis")
        args = dict(args or {})
        # Garde brut d'abord (command_run, ui_*, clés brutes).
        check_dispatch_name(name)
        check_no_raw_arguments(args)
        short = name.removeprefix("yourcut.")
        if short in registry.ALIAS:
            raise CanonicalToolError(
                "tool_not_available",
                f"Alias jamais exposé ; outil canonique : "
                f"yourcut.{registry.ALIAS[short][0]}.")
        entry = next((e for e in registry.ENTREES if e.nom == short),
                     None)
        if entry is None or (not entry.coeur
                             and short not in HORS_COEUR_BRANCHED):
            raise CanonicalToolError(
                "tool_not_available",
                "Nom hors cœur gelé 72 et hors cœur branché : refusé.")
        if entry.zone == "base":
            raise CanonicalToolError(
                "tool_not_available",
                "Outil de base servi par le serveur local, pas par "
                "les adaptateurs canoniques.")
        if short not in BRANCHED:
            raise CanonicalToolError(
                "tool_not_available",
                f"yourcut.{short} non branché : "
                + REFUSAL_REASONS.get(short, "vague ultérieure") + ".")
        clean = _validate(short, args)
        if short in CONNECTOR_WRITE_BRANCHED:
            # Refus explicite sans connecteur, avant toute
            # approbation : schéma + projet + révision contrôlés,
            # aucun effet, aucune demande déposée.
            bundle, doc = _find_bundle(self.root, clean["project_id"])
            _check_revision(doc, clean["expected_revision"])
            if short == "publish_update" and not any(
                    k in clean for k in ("title", "description",
                                         "hashtags", "visibility")):
                raise _invalid(
                    "publish_update : au moins un champ à modifier "
                    "(title/description/hashtags/visibility)")
            raise CanonicalToolError(
                "connector_unavailable",
                f"yourcut.{short} refusé : "
                + PUBLISH_CONNECTOR_REFUSALS[short] + ".")
        if short in PLAN_WRITE_BRANCHED:
            # Jamais d'exécution directe : plan approuvé via le
            # serveur local, comme clip_split.
            raise CanonicalToolError(
                "approval_required",
                f"yourcut.{short} est une écriture de plan : elle "
                "passe par le serveur local (plan_preview avec "
                "l'opération core exacte, approbation humaine hors "
                "MCP, puis plan_id/plan_hash). "
                "Rien n'a été exécuté.")
        if short in JOB_WRITE_BRANCHED:
            return self._job_priority_set(clean)
        if short in WRITE_BRANCHED:
            # Jamais d'exécution directe : seule l'action approuvée
            # signée du serveur local exécute (tâche 3).
            raise CanonicalToolError(
                "approval_required",
                f"yourcut.{short} est une écriture : elle passe par "
                "le serveur local avec approbation renforcée signée "
                "(premier appel = demande déposée, approbation "
                "humaine hors MCP, réappel avec "
                "approval_request_id). Rien n'a été exécuté.")
        handler: Callable[[dict], dict] = getattr(self, f"_{short}")
        return handler(clean)

    # -- file de jobs ----------------------------------------------------

    def _job_priority_set(self, args: dict) -> dict:
        if self._job_manager is None:
            raise CanonicalToolError(
                "engine_unavailable",
                "yourcut.job_priority_set exige le gestionnaire de "
                "jobs vivant du serveur local ; cet appel n'y est "
                "pas branché. Rien n'a été modifié.")
        from yourcut.mcp.jobs import JobError
        try:
            return self._job_manager.set_priority(
                args["job_id"], args["priority"])
        except JobError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc

    # -- catalogues ---------------------------------------------------

    def _template_list(self, args: dict) -> dict:
        from yourcut.templates.catalogue import (
            CatalogueError, build_catalogue)
        try:
            catalogue = build_catalogue()
        except CatalogueError as exc:
            raise CanonicalToolError("catalogue_unavailable",
                                     str(exc)) from exc
        entries = catalogue["templates"]
        if args.get("category"):
            entries = [t for t in entries
                       if t["category"] == args["category"]]
        limit = args.get("limit", 50)
        page = [{
            "id": t["id"], "name_fr": t["name_fr"],
            "category": t["category"],
            "description_fr": t["description_fr"],
            "version": t["version"],
            "duration_s_default": t["duration_s_default"],
            "formats": [f["id"] for f in t["formats"]],
            "props": [p["name"] for p in t["props"]],
        } for t in entries[:limit]]
        result = {"templates": page, "total": len(entries),
                  "limit": limit, "truncated": len(entries) > limit,
                  "source": catalogue["schema"]}
        if args.get("library_kind"):
            # Lot wave50-34 : bibliothèque locale + entrées bundle.
            from yourcut.mcp.ai_library_ops import (
                AiLibraryError, library_catalog)
            doc = None
            if args.get("project_id"):
                _bundle, doc = _find_bundle(
                    self.root, args["project_id"])
            try:
                result["library"] = library_catalog(
                    args["library_kind"], query=args.get("query"),
                    doc=doc, limit=limit)
            except AiLibraryError as exc:
                raise _invalid(str(exc)) from exc
        return result

    def _preset_list(self, args: dict) -> dict:
        presets = [{**p.to_dict(), "source": "catalogue"}
                   for p in list_presets()]
        presets += _load_user_presets(self.root)
        if args.get("container"):
            presets = [p for p in presets
                       if p.get("container") == args["container"]]
        from yourcut.mcp.delivery_qc import (
            DELIVERY_PROFILES, STANDARDS, STANDARDS_VERSION)
        return {"presets": presets, "total": len(presets),
                "delivery_profiles": DELIVERY_PROFILES,
                "delivery_standards": {
                    "version": STANDARDS_VERSION,
                    "standards": STANDARDS},
                "note_fr": "Catalogue fermé (source=catalogue) + "
                           "presets utilisateur du store local "
                           "(source=user, preset_create) ; masters "
                           "de livraison via render_create "
                           "delivery.kind (broadcast/hdr/sdr/"
                           "international), norme du registre "
                           "delivery_standards."}

    # -- LUT du bundle (vague 2 lecture) --------------------------------

    def _lut_list(self, args: dict) -> dict:
        bundle, doc = _find_bundle(self.root, args["project_id"])
        assets = doc.get("assets") if isinstance(
            doc.get("assets"), list) else []
        luts = []
        for asset in assets:
            if not isinstance(asset, dict) \
                    or asset.get("kind") != "lut":
                continue
            online, size = False, None
            for relative in asset.get("paths") or []:
                if not isinstance(relative, str) \
                        or Path(relative).is_absolute():
                    continue
                candidate = bundle / relative
                if candidate.is_symlink() \
                        or not candidate.is_file():
                    continue
                if bundle.resolve() not in \
                        candidate.resolve().parents:
                    continue
                online, size = True, candidate.stat().st_size
                break
            luts.append({"asset_id": asset.get("id"),
                         "online": online, "size_bytes": size,
                         "sha256": asset.get("sha256")})
        limit = args.get("limit", 50)
        return {"project_id": args["project_id"],
                "luts": luts[:limit], "total": len(luts),
                "limit": limit, "truncated": len(luts) > limit,
                "note_fr": "Seules les LUT assets du projet ; "
                           "aucun catalogue global."}

    def _lut_diff_get(self, args: dict) -> dict:
        bundle, doc = _find_bundle(self.root, args["project_id"])
        parsed = {}
        for role, key in (("a", "asset_id_a"), ("b", "asset_id_b")):
            _asset, _rel, path = _resolve_asset(
                bundle, doc, args[key], ("lut",))
            parsed[role] = _parse_cube(path)
        a, b = parsed["a"], parsed["b"]
        if a["size_3d"] != b["size_3d"]:
            diff = {"comparable": False,
                    "reason_fr": "Tailles 3D différentes "
                                 f"({a['size_3d']} vs {b['size_3d']}) : "
                                 "écart par entrée non calculé."}
        else:
            sums = [0.0, 0.0, 0.0]
            maxs = [0.0, 0.0, 0.0]
            identical = 0
            for ea, eb in zip(a["entries"], b["entries"]):
                if ea == eb:
                    identical += 1
                for channel in range(3):
                    delta = abs(ea[channel] - eb[channel])
                    sums[channel] += delta
                    maxs[channel] = max(maxs[channel], delta)
            count = len(a["entries"])
            diff = {
                "comparable": True, "entries_compared": count,
                "entries_identical": identical,
                "mean_abs_delta_rgb": [round(s / count, 6)
                                       for s in sums],
                "max_abs_delta_rgb": [round(m, 6) for m in maxs],
                "domain_equal": a["domain_min"] == b["domain_min"]
                and a["domain_max"] == b["domain_max"]}
        result = {"project_id": args["project_id"],
                  "a": _lut_summary(a, args["asset_id_a"]),
                  "b": _lut_summary(b, args["asset_id_b"]),
                  "diff": diff}
        # Lot26 (1255) : comparaison avec un fichier de référence.
        # asset_id_b est la référence ; hash attendu et/ou seuil
        # d'écart moyen donnent un verdict explicite, jamais deviné.
        if args.get("reference_sha256") or \
                args.get("max_mean_delta") is not None:
            _asset_b, _rel_b, path_b = _resolve_asset(
                bundle, doc, args["asset_id_b"], ("lut",))
            actual = _sha256_file(path_b)
            expected = (args.get("reference_sha256") or "") \
                .removeprefix("sha256:") or None
            hash_match = None if expected is None \
                else actual == expected
            mean_delta = None
            if diff.get("comparable"):
                mean_delta = round(
                    sum(diff["mean_abs_delta_rgb"]) / 3, 6)
            within = None
            if args.get("max_mean_delta") is not None:
                within = bool(mean_delta is not None and
                              mean_delta <= args["max_mean_delta"])
            checks = [c for c in (hash_match, within)
                      if c is not None]
            result["reference"] = {
                "reference_asset_id": args["asset_id_b"],
                "reference_sha256_actual": actual,
                "reference_sha256_expected": expected,
                "hash_match": hash_match,
                "mean_abs_delta": mean_delta,
                "max_mean_delta": args.get("max_mean_delta"),
                "within_tolerance": within,
                "verdict": "pass" if checks and all(checks)
                else "fail",
                "note_fr": "Référence = asset_id_b du bundle ; "
                           "hash relu sur le fichier confiné."}
        return result

    # -- vague 3 lecture : scopes / mètres / publications --------------

    def _color_scope_list(self, args: dict) -> dict:
        bundle, doc = _find_bundle(self.root, args["project_id"])
        asset, _rel, path = _resolve_asset(
            bundle, doc, args["asset_id"], ("video", "image"))
        at_ms = args.get("at_ms", 0)
        if asset.get("kind") == "image" and at_ms:
            raise _invalid("color_scope_list : at_ms doit valoir 0 "
                           "pour un asset image")
        probe = _probe(path)
        if not probe.video_codec or not probe.width or not probe.height:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste vidéo/image.")
        if asset.get("kind") == "video" \
                and at_ms > probe.duration_s * 1000:
            raise _invalid(
                f"color_scope_list : at_ms {at_ms} au-delà de la "
                f"durée de l'asset ({probe.duration_s:.3f} s)")
        width = min(320, probe.width)
        height = max(2, round(probe.height * width / probe.width))
        from yourcut.engines._proc import ProcError, run_bounded
        cmd = ["ffmpeg", "-hide_banner", "-nostdin",
               "-protocol_whitelist", "file"]
        if at_ms:
            cmd += ["-ss", f"{at_ms / 1000.0:.3f}"]
        cmd += ["-i", str(path), "-frames:v", "1", "-an",
                "-vf", f"scale={width}:{height}",
                "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        try:
            proc = run_bounded(
                cmd, timeout_s=120, binary=True,
                max_stdout_bytes=width * height * 3 + 1024)
        except (OSError, ProcError) as exc:
            raise CanonicalToolError(
                "engine_unavailable",
                f"Extraction d'image impossible (ffmpeg) : {exc}"
            ) from exc
        raw = proc.stdout if isinstance(proc.stdout, bytes) else b""
        if proc.returncode != 0 or len(raw) < width * height * 3:
            raise CanonicalToolError(
                "media_unreadable",
                "Image non extractible à at_ms (ffmpeg).")
        raw = raw[:width * height * 3]
        return _scopes_from_rgb(
            args["project_id"], args["asset_id"], at_ms,
            width, height, raw, args.get("columns", 16),
            args.get("scopes") or
            ["histogram", "waveform", "parade", "vectorscope"],
            include_legal_range=bool(
                args.get("include_legal_range")))

    # -- Texte lecture (vague 2, hors cœur texte) ------------------
    # Cœur unique : filmcraft_text_ops (parseur de rendu). Le cœur
    # text_caption_tools.text_list_from_doc n'est pas branché.

    def _text_list(self, args: dict) -> dict:
        from yourcut.mcp.filmcraft_text_ops import (
            TextOpsError, texts_get)
        _bundle, doc = _find_bundle(self.root, args["project_id"])
        try:
            result = texts_get(
                doc, track_id=args.get("track_id"),
                position=args.get("position"),
                limit=args.get("limit", 50))
        except TextOpsError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {"project_id": args["project_id"], **result}

    def _text_get(self, args: dict) -> dict:
        from yourcut.mcp.filmcraft_text_ops import (
            TextOpsError, text_get)
        _bundle, doc = _find_bundle(self.root, args["project_id"])
        try:
            item = text_get(doc, args["text_id"])
        except TextOpsError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {"project_id": args["project_id"], "text": item}

    # -- Proxies lecture (L15) ------------------------------------

    def _asset_proxy_status(self, args: dict) -> dict:
        from yourcut.mcp.asset_proxy import ProxyError, proxy_status
        try:
            return proxy_status(
                self.root, args["project_id"], args["asset_id"],
                drop_rate=args.get("drop_rate"),
                frames_measured=args.get("frames_measured"))
        except ProxyError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    # -- Multicam lecture (L16) -----------------------------------

    def _multicam_get(self, args: dict) -> dict:
        from yourcut.mcp.multicam_ops import (
            MulticamError, multicam_get)
        _bundle, doc = _find_bundle(self.root, args["project_id"])
        try:
            result = multicam_get(doc, args["timeline_id"],
                                  args.get("at_ms"),
                                  grid=args.get("grid") is True,
                                  columns=args.get("columns"))
        except MulticamError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {"project_id": args["project_id"], **result}

    # -- SoundCraft DAW lecture (2026-12-23) ----------------------

    def _audio_session_get(self, args: dict) -> dict:
        from yourcut.mcp import soundcraft_tools as _sc
        bundle, _doc = _find_bundle(self.root, args["project_id"])
        try:
            return {"project_id": args["project_id"],
                    **_sc.inspect_session(
                        bundle,
                        midi_clip_id=args.get("midi_clip_id"),
                        include_time_ops=args.get(
                            "include_time_ops", False))}
        except _sc.SoundcraftError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    def _audio_plugin_list(self, args: dict) -> dict:
        from yourcut.mcp import soundcraft_tools as _sc
        try:
            return _sc.plugin_catalog(self.root)
        except _sc.SoundcraftError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    def _audio_command_list(self, args: dict) -> dict:
        from yourcut.mcp import soundcraft_tools as _sc
        try:
            return _sc.command_catalog(
                self.root, query=args.get("query") or "",
                limit=args.get("limit", 50))
        except _sc.SoundcraftError as exc:
            raise CanonicalToolError(exc.code, exc.message_fr) from exc

    def _audio_meter_list(self, args: dict) -> dict:
        bundle, doc = _find_bundle(self.root, args["project_id"])
        _asset, _rel, path = _resolve_asset(
            bundle, doc, args["asset_id"], ("audio", "video"))
        probe = _probe(path)
        if not probe.audio_codec:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste audio.")
        start_ms = args.get("start_ms", 0)
        duration_ms = args.get("duration_ms")
        if start_ms > probe.duration_s * 1000:
            raise _invalid(
                f"audio_meter_list : start_ms {start_ms} au-delà de "
                f"la durée de l'asset ({probe.duration_s:.3f} s)")
        window = []
        if start_ms:
            window += ["-ss", f"{start_ms / 1000.0:.3f}"]
        if duration_ms:
            window += ["-t", f"{duration_ms / 1000.0:.3f}"]
        from yourcut.engines._proc import ProcError, run_bounded
        try:
            proc = run_bounded(
                ["ffmpeg", "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file", "-i", str(path),
                 *window, "-vn", "-map", "0:a:0",
                 "-af", "astats=metadata=1:reset=0",
                 "-f", "null", "-"], timeout_s=600)
        except (OSError, ProcError) as exc:
            raise CanonicalToolError(
                "engine_unavailable",
                f"Mesure audio impossible (ffmpeg) : {exc}") from exc
        if proc.returncode != 0:
            raise CanonicalToolError(
                "media_unreadable",
                "Mesure astats échouée sur l'asset (ffmpeg).")
        sections = _parse_astats(proc.stderr)
        if not sections:
            raise CanonicalToolError(
                "media_unreadable",
                "Aucun mètre astats émis pour l'asset.")
        loudness = _loudnorm_stats_window(path, window)
        meters = []
        for section in sections:
            channel = section["channel"]
            for name, key, unit in (
                    ("peak_dbfs", "peak_level_db", "dBFS"),
                    ("rms_dbfs", "rms_level_db", "dBFS"),
                    ("rms_peak_dbfs", "rms_peak_db", "dBFS"),
                    ("dc_offset", "dc_offset", "ratio")):
                if key in section:
                    meters.append({"name": name, "channel": channel,
                                   "value": section[key],
                                   "unit": unit})
            peak, rms = section.get("peak_level_db"), \
                section.get("rms_level_db")
            if peak is not None and rms is not None:
                meters.append({
                    "name": "crest_factor_db", "channel": channel,
                    "value": round(peak - rms, 3), "unit": "dB"})
        if loudness is not None:
            meters += [
                {"name": "integrated_lufs", "channel": "overall",
                 "value": loudness["input_i"], "unit": "LUFS"},
                {"name": "true_peak_dbtp", "channel": "overall",
                 "value": loudness["input_tp"], "unit": "dBTP"},
                {"name": "loudness_range_lu", "channel": "overall",
                 "value": loudness["input_lra"], "unit": "LU"}]
        return {
            "project_id": args["project_id"],
            "asset_id": args["asset_id"],
            "window": {"start_ms": start_ms,
                       "duration_ms": duration_ms,
                       "asset_duration_s": probe.duration_s},
            "meters": meters,
            "loudness": loudness,
            "note_fr": ("Mesures ffmpeg astats/loudnorm sur la "
                        "fenêtre demandée ; valeur null = -inf "
                        "(silence), jamais remplacée."
                        if loudness is not None else
                        "Loudness non mesurable (silence probable) : "
                        "seuls les mètres astats sont rendus."),
        }

    def _publish_metric_get(self, args: dict) -> dict:
        _find_bundle(self.root, args["project_id"])
        raise CanonicalToolError(
            "connector_unavailable",
            "yourcut.publish_metric_get refusé : "
            + PUBLISH_CONNECTOR_REFUSALS["publish_metric_get"] + ".")

    def _publish_list(self, args: dict) -> dict:
        bundle, _doc = _find_bundle(self.root, args["project_id"])
        journal_path = bundle / "history" / "journal.jsonl"
        plans: dict[str, dict] = {}
        order: list[str] = []
        records: list = []
        if journal_path.is_file() and not journal_path.is_symlink():
            from yourcut.core.journal import Journal, JournalError
            try:
                records = Journal(journal_path).records()
            except JournalError as exc:
                raise CanonicalToolError(
                    "journal_corrupt",
                    f"Journal du bundle illisible : {exc}") from exc
            for record in records:
                payload = record.get("payload") or {}
                kind = payload.get("kind")
                if record.get("type") != "event" \
                        or not isinstance(kind, str) \
                        or not kind.startswith("publish."):
                    continue
                plan_hash = payload.get("plan_hash")
                if not isinstance(plan_hash, str) or not plan_hash:
                    continue
                entry = plans.get(plan_hash)
                if entry is None:
                    entry = {"plan_hash": plan_hash, "status": None,
                             "events": []}
                    plans[plan_hash] = entry
                    order.append(plan_hash)
                status = kind.removeprefix("publish.")
                entry["events"].append(status)
                entry["status"] = status
                # Champs publics du plan/résultat seulement : jamais
                # la preuve d'approbation ni le nonce du journal.
                for key in ("platform", "platform_label",
                            "account", "channel_id",
                            "channel_label", "schedule", "title",
                            "description", "hashtags",
                            "visibility", "preset_id",
                            "project_revision", "file_sha256",
                            "file_size", "created_at", "approved_at",
                            "started_at", "published_at", "failed_at",
                            "prepared_at", "artifact_id",
                            "source_artifact_id", "package_sha256",
                            "published", "delivery",
                            "package_validation",
                            "url", "remote_id", "error"):
                    if payload.get(key) is not None:
                        # 917 (wave3-lot11) : erreur assainie dès
                        # la lecture, jamais de secret réémis.
                        if key == "error":
                            from yourcut.mcp.\
                                publish_local_wave3_lot11 import (
                                    sanitize_error)
                            entry[key] = sanitize_error(
                                payload[key])
                        else:
                            entry[key] = payload[key]
        publications = [plans[h] for h in reversed(order)]
        if args.get("status"):
            publications = [p for p in publications
                            if p["status"] == args["status"]]
        limit = args.get("limit", 50)
        analysis = None
        if args.get("analysis") == "local":
            # 930 (wave2-z13) : analyse LOCALE du journal, sans
            # compte ni réseau. Les métriques plateforme restent
            # null : jamais inventées sans API autorisée.
            by_status: dict[str, int] = {}
            by_platform: dict[str, int] = {}
            package_bytes = 0
            for pub in publications:
                status = str(pub.get("status") or "inconnu")
                by_status[status] = by_status.get(status, 0) + 1
                platform = str(pub.get("platform") or "inconnue")
                by_platform[platform] = \
                    by_platform.get(platform, 0) + 1
                if isinstance(pub.get("file_size"), int):
                    package_bytes += pub["file_size"]
            analysis = {
                "source": "local_journal",
                "network_used": False,
                "account_required": False,
                "total_publications": len(publications),
                "by_status": by_status,
                "by_platform": by_platform,
                "local_packages_prepared":
                    by_status.get("package_prepared", 0),
                "published_done": by_status.get("done", 0),
                "package_bytes_total": package_bytes,
                "platform_metrics_available": False,
                "platform_metrics": None,
                "note_fr": "Analyse locale du journal des "
                           "publications (statuts, plateformes, "
                           "paquets préparés). Aucune API "
                           "plateforme contactée : vues/likes/"
                           "commentaires indisponibles sans "
                           "compte autorisé, jamais inventés.",
            }
        extra = {}
        if args.get("analysis") == "tracking":  # 929 lot12
            import time as _time
            from yourcut.mcp.wave3_lot12 import tracking
            extra["tracking"] = tracking(
                publications, int(_time.time()))
        if args.get("analysis") == "performance":  # 930 lot12
            from yourcut.mcp.wave3_lot12 import (
                Lot12Error, performance)
            try:
                extra["performance"] = performance(
                    args.get("metrics_rows"))
            except Lot12Error as exc:
                raise CanonicalToolError(
                    exc.code, exc.message_fr) from exc
        # Lot wave3-lot11 (902/903/912/914/915/917/918) : vues
        # locales lues au journal, aucun réseau ni envoi.
        view_payload: dict = {}
        if args.get("view"):
            from yourcut.mcp import publish_local_wave3_lot11 \
                as lot11
            try:
                if args["view"] == "preview":
                    if args.get("preview_plan"):
                        card = lot11.preview_card(
                            args["preview_plan"])
                    else:
                        entry = next(
                            (p for p in publications
                             if not args.get("plan_hash")
                             or p["plan_hash"]
                             == args["plan_hash"]), None)
                        if entry is None:
                            raise lot11.Lot11Error(
                                "invalid_argument",
                                "view=preview : aucun plan "
                                "correspondant au journal ; "
                                "fournir preview_plan ou un "
                                "plan_hash existant.")
                        card = lot11.preview_card(entry)
                    view_payload = {"preview": card}
                elif args["view"] == "calendar":
                    from yourcut.mcp.publish_wave6 import \
                        calendar_weeks
                    _cal = lot11.calendar_view(publications)
                    _cal.update(calendar_weeks(publications))
                    view_payload = {"calendar": _cal}
                elif args["view"] == "queue":
                    view_payload = {"queue": lot11.queue_view(
                        publications, args.get("at"))}
                    if args.get("simulate_instants"):
                        from yourcut.mcp.publish_wave6 import \
                            Wave6Error, queue_simulation
                        try:
                            view_payload["queue_simulation"] = \
                                queue_simulation(
                                    publications,
                                    args["simulate_instants"])
                        except Wave6Error as exc:
                            raise _invalid(
                                str(exc)) from None
                elif args["view"] == "errors":
                    view_payload = {"errors_view":
                                    lot11.errors_view(
                                        publications)}
                elif args["view"] == "accounts":
                    view_payload = {"accounts_view":
                                    lot11.accounts_view(
                                        publications)}
                elif args["view"] == "retry":
                    view_payload = {"retry": lot11.retry_view(
                        records, args.get("plan_hash"),
                        args.get("attempt", 1),
                        args.get("max_attempts", 3))}
                    if args.get("simulate_from"):
                        from yourcut.mcp.publish_wave6 import \
                            Wave6Error, retry_simulation
                        try:
                            view_payload["retry_simulation"] = \
                                retry_simulation(
                                    records,
                                    args.get("plan_hash"),
                                    args.get("max_attempts", 3),
                                    args["simulate_from"])
                        except Wave6Error as exc:
                            raise _invalid(
                                str(exc)) from None
            except lot11.Lot11Error as exc:
                raise _invalid(str(exc)) from None
        return {"project_id": args["project_id"],
                "publications": publications[:limit],
                **({"analysis": analysis} if analysis else {}),
                **extra,
                **view_payload,
                "total": len(publications), "limit": limit,
                "truncated": len(publications) > limit,
                "note_fr": "Lu au journal chaîné du bundle "
                           "(publish.*) ; aucune plateforme "
                           "contactée. package_prepared = paquet "
                           "local prêt, published=false, envoi "
                           "manuel par l'utilisateur."}


    def _qa_catalog_list(self, args: dict) -> dict:
        from yourcut.qa.analyze import PRESET_DIR, load_preset
        from yourcut.qa.runner import QaError
        presets = []
        for file in sorted(os.listdir(PRESET_DIR)):
            if not file.endswith(".json"):
                continue
            try:
                presets.append(load_preset(file[:-5]))
            except QaError as exc:
                raise CanonicalToolError(
                    "catalogue_unavailable",
                    f"Preset QA illisible : {file}") from exc
        from yourcut.mcp.delivery_qc import (
            STANDARDS, STANDARDS_VERSION)
        return {"presets": presets,
                "checks": [{"code": code, "description_fr": desc}
                           for code, desc in _QA_CHECKS],
                "delivery_standards": {
                    "version": STANDARDS_VERSION,
                    "standards": STANDARDS},
                "delivery_checks": [
                    {"code": code, "feature_id": fid,
                     "description_fr": desc}
                    for code, fid, desc in _DELIVERY_QC_CHECKS],
                "severities": ["ok", "warn", "fail"]}

    # -- QA -----------------------------------------------------------

    def _qa_check(self, args: dict) -> dict:
        mode = args.get("mode", "bundle")
        if mode != "bundle":
            # Lot wave50-34 (658/665/699), lecture seule.
            from yourcut.mcp.ai_library_ops import (
                AiLibraryError, agent_verification,
                camera_metadata, improvement_suggestions,
                orchestrate_agents)
            bundle, doc = _find_bundle(self.root, args["project_id"])
            try:
                if mode == "suggestions":
                    try:
                        qa = ReadTools(self.root).qa_report(
                            {"project_id": args["project_id"]})
                    except ReadToolError:
                        qa = None
                    return {"project_id": args["project_id"],
                            "mode": mode,
                            **improvement_suggestions(doc, qa)}
                if mode == "agent_verification":
                    # 664 wave3-lot08 : agrégat lecture seule.
                    try:
                        qa = ReadTools(self.root).qa_report(
                            {"project_id": args["project_id"]})
                    except ReadToolError:
                        qa = None
                    return {"project_id": args["project_id"],
                            "mode": mode,
                            **agent_verification(
                                doc, qa,
                                _subtitle_offscreen(
                                    doc, args.get(
                                        "safe_zone_profile")
                                    or "shorts"))}
                if mode == "agents_orchestrate":
                    return {"project_id": args["project_id"],
                            "mode": mode,
                            **orchestrate_agents(
                                args.get("agent_tasks"))}
                # camera_metadata
                if not args.get("asset_id"):
                    raise _invalid(
                        "qa_check mode=camera_metadata : asset_id "
                        "requis")
                _asset, _rel, path = _resolve_asset(
                    bundle, doc, args["asset_id"],
                    ("video", "image", "audio"))
                return {"project_id": args["project_id"],
                        "mode": mode, "asset_id": args["asset_id"],
                        **camera_metadata(path)}
            except AiLibraryError as exc:
                raise CanonicalToolError(exc.code, str(exc)) from exc
        try:
            result = ReadTools(self.root).qa_report(
                {"project_id": args["project_id"]})
        except ReadToolError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        result = dict(result)
        if result.get("source") == "bundle_checks":
            result["note_fr"] = ("Contrôles d'intégrité du bundle, "
                                 "pas une analyse de rendu ; pour un "
                                 "fichier rendu : qa_file_check.")
        # Lot26 (1241/1256/1258) : sous-titres hors écran + porte
        # QC avant export, sur les cues réelles du bundle.
        if args.get("subtitle_offscreen") or args.get("export_gate"):
            _bundle, doc = _find_bundle(self.root,
                                        args["project_id"])
            offscreen = _subtitle_offscreen(
                doc, args.get("safe_zone_profile") or "shorts")
            result["subtitle_offscreen"] = offscreen
            if args.get("export_gate"):
                report = result.get("report") or {}
                checks = report.get("checks") or [] \
                    if isinstance(report, dict) else []
                blockers = [
                    {"code": c.get("code"), "severity": "fail",
                     "detail_fr": c.get("detail")}
                    for c in checks if isinstance(c, dict)
                    and c.get("severity") == "fail"]
                warnings = [
                    {"code": c.get("code"), "severity": "warn",
                     "detail_fr": c.get("detail")}
                    for c in checks if isinstance(c, dict)
                    and c.get("severity") == "warn"]
                for cue in offscreen["cues"]:
                    if cue["offscreen"]:
                        blockers.append({
                            "code": "subtitle_offscreen",
                            "severity": "fail", "cue_id": cue["cue_id"],
                            "detail_fr": "Sous-titre hors écran "
                                         "(bbox estimée)."})
                    elif not cue["safe_zone"]:
                        warnings.append({
                            "code": "subtitle_outside_safe_zone",
                            "severity": "warn", "cue_id": cue["cue_id"],
                            "detail_fr": "Sous-titre hors safe-zone."})
                result["export_gate"] = {
                    "allowed": not blockers,
                    "blockers": blockers, "warnings": warnings,
                    # 1258 : toute correction d'un bloqueur est
                    # importante -> validation humaine obligatoire
                    # (collab_review_create kind=qa_correction,
                    # décision approuvée hors MCP) avant application.
                    "human_validation_required": bool(blockers),
                    "human_validation_tool":
                        "yourcut.collab_review_create",
                    "note_fr": "Porte QC locale avant export ; "
                               "allowed=false bloque l'export "
                               "jusqu'à correction validée par un "
                               "humain, rien n'est corrigé ici."}
        return result

    def _qa_file_check(self, args: dict) -> dict:
        from yourcut.qa.analyze import analyze
        root = self.root.resolve()
        candidate = (root / args["file"])
        if candidate.is_symlink():
            raise CanonicalToolError(
                "path_refused", "Lien symbolique refusé (confinement).")
        resolved = candidate.resolve()
        if root not in resolved.parents:
            raise CanonicalToolError(
                "path_refused",
                "Fichier hors de la racine locale : refusé.")
        report = analyze(
            str(resolved),
            preset_id=args.get("preset_id", "shorts-1080x1920-30"),
            expected_duration_s=args.get("expected_duration_s"))
        wanted = tuple(
            name for name, flag in (
                ("video_levels", "check_video_levels"),
                ("legal_color", "check_legal_color"),
                ("audio_dropouts", "check_audio_dropouts"),
                ("hdr10", "check_hdr10"))
            if args.get(flag))
        if args.get("standard_id") or wanted:
            from yourcut.mcp.delivery_qc import delivery_qc_report
            loudness = report.get("loudness") or {}
            report["delivery_qc"] = delivery_qc_report(
                resolved, standard_id=args.get("standard_id"),
                loudness_lufs=loudness.get("integrated_lufs"),
                true_peak_dbtp=loudness.get("true_peak_dbtp"),
                checks=wanted)
        return {"file": resolved.name, **report}

    def _music_analyze(self, args: dict) -> dict:
        from yourcut.engines.music import (MusicAnalyzeError,
                                           analyze_music)
        has_file = "file" in args
        has_asset = "project_id" in args or "asset_id" in args
        if has_file == has_asset or (has_asset and not (
                "project_id" in args and "asset_id" in args)):
            raise _invalid("music_analyze : exactement un de file ou "
                           "project_id+asset_id requis")
        if has_file:
            root = self.root.resolve()
            candidate = root / args["file"]
            if candidate.is_symlink():
                raise CanonicalToolError(
                    "path_refused", "Lien symbolique refusé.")
            resolved = candidate.resolve()
            if root not in resolved.parents:
                raise CanonicalToolError(
                    "path_refused",
                    "Fichier hors de la racine locale : refusé.")
            path, source = resolved, {"file": resolved.name}
        else:
            bundle, doc = _find_bundle(self.root, args["project_id"])
            _asset, _rel, path = _resolve_asset(
                bundle, doc, args["asset_id"],
                ("audio", "music", "video"))
            source = {"project_id": args["project_id"],
                      "asset_id": args["asset_id"]}
        try:
            result = analyze_music(
                path, start_s=float(args.get("start_s", 0)),
                duration_s=args.get("duration_s"),
                fps=float(args.get("fps", 30)),
                detail=args.get("detail", "compact"),
                max_accents=int(args.get("max_accents", 80)),
                sfx=args.get("sfx", True),
                max_sfx=int(args.get("max_sfx", 24)),
                max_shakes=args.get("max_shakes"))
        except MusicAnalyzeError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        # Bandes kick/snare/hat (agent-04 P1) : module séparé,
        # analyze.py (sécurité agent 5) non touché. Échec =
        # band_power_top vide + warn, jamais de type inventé.
        from yourcut.engines.music.bands import enrich_result
        enrich_result(result, path,
                      start_s=float(args.get("start_s", 0)),
                      duration_s=args.get("duration_s"))
        return {**source, **result}

    # -- QA sync P0-3 (hors cœur I, lecture) ---------------------------

    def _confined_file(self, relative: str) -> Path:
        root = self.root.resolve()
        candidate = root / relative
        if candidate.is_symlink():
            raise CanonicalToolError(
                "path_refused", "Lien symbolique refusé.")
        resolved = candidate.resolve()
        if root not in resolved.parents:
            raise CanonicalToolError(
                "path_refused",
                "Fichier hors de la racine locale : refusé.")
        return resolved

    def _asset_scene_list(self, args: dict) -> dict:
        from yourcut.engines.scenes.analyze import (
            ScenesAnalyzeError, analyze_scenes)
        has_file = "file" in args
        has_asset = "project_id" in args or "asset_id" in args
        if has_file == has_asset or (has_asset and not (
                "project_id" in args and "asset_id" in args)):
            raise _invalid("asset_scene_list : exactement un de file "
                           "ou project_id+asset_id requis")
        if has_file:
            root = self.root.resolve()
            candidate = root / args["file"]
            if candidate.is_symlink():
                raise CanonicalToolError(
                    "path_refused", "Lien symbolique refusé.")
            resolved = candidate.resolve()
            if root not in resolved.parents:
                raise CanonicalToolError(
                    "path_refused",
                    "Fichier hors de la racine locale : refusé.")
            path, source = resolved, {"file": resolved.name}
        else:
            bundle, doc = _find_bundle(self.root, args["project_id"])
            _asset, _rel, path = _resolve_asset(
                bundle, doc, args["asset_id"], ("video",))
            source = {"project_id": args["project_id"],
                      "asset_id": args["asset_id"]}
        try:
            result = analyze_scenes(
                path, start_s=float(args.get("start_s", 0)),
                duration_s=args.get("duration_s"),
                sample_fps=float(args.get("sample_fps", 10)),
                threshold=float(args.get("threshold", 0.35)),
                min_scene_len_s=float(args.get("min_scene_len_s", 0.5)),
                min_usable_s=float(args.get("min_usable_s", 0.5)),
                target_segment_s=float(
                    args.get("target_segment_s", 1.5)),
                ui_safety_s=float(args.get("ui_safety_s", 0.3)),
                include_ui_truncated=bool(
                    args.get("include_ui_truncated", False)),
                max_segments=int(args.get("max_segments", 60)))
        except ScenesAnalyzeError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {**source, **result}

    def _qa_sync(self, args: dict) -> dict:
        from yourcut.qa.sync import QaSyncError, qa_sync
        render = (self._confined_file(args["render_file"])
                  if "render_file" in args else None)
        try:
            return qa_sync(
                args["planned_cuts_s"],
                beats_s=args.get("beats_s"),
                render_path=render,
                fps=args.get("fps"),
                music_offset_s=float(args.get("music_offset_s", 0)),
                include_half_beats=bool(
                    args.get("include_half_beats", False)),
                tolerance_frames=float(
                    args.get("tolerance_frames", 1)),
                match_window_ms=float(
                    args.get("match_window_ms", 100)),
                scene_threshold=float(
                    args.get("scene_threshold", 0.15)),
                crop_center_square=bool(
                    args.get("crop_center_square", False)),
                av_sync=bool(args.get("av_sync", False)),
                av_tolerance_ms=float(
                    args.get("av_tolerance_ms", 80)))
        except QaSyncError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc

    def _qa_freeze_check(self, args: dict) -> dict:
        from yourcut.qa.sync import QaSyncError, freeze_check
        try:
            return freeze_check(
                self._confined_file(args["file"]),
                noise_db=float(args.get("noise_db", -50)),
                min_duration_s=float(args.get("min_duration_s", 0.4)),
                crop_center_square=bool(
                    args.get("crop_center_square", False)))
        except QaSyncError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc

    def _qa_contact_sheet_generate(self, args: dict) -> dict:
        from yourcut.qa.sync import QaSyncError, contact_sheet
        try:
            result = contact_sheet(
                self._confined_file(args["file"]),
                self.root / ".yourcut-qa" / "contact-sheets",
                interval_s=float(args.get("interval_s", 1)),
                max_tiles=int(args.get("max_tiles", 60)),
                columns=args.get("columns"),
                tile_width=int(args.get("tile_width", 270)))
            result["artifact_relpath"] = (
                ".yourcut-qa/contact-sheets/"
                + result["artifact_file"])
            return result
        except QaSyncError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc

    # -- estimations ----------------------------------------------------

    def _duration_s(self, tool: str, args: dict) -> tuple[float, str]:
        has_ms = "duration_ms" in args
        has_project = "project_id" in args
        if has_ms == has_project:
            raise _invalid(f"{tool} : exactement un de duration_ms / "
                           "project_id requis")
        if has_ms:
            return args["duration_ms"] / 1000.0, "duration_ms"
        try:
            timeline = ReadTools(self.root).timeline_get(
                {"project_id": args["project_id"]})
        except ReadToolError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        duration = float(timeline["duration_s"])
        if duration <= 0:
            raise CanonicalToolError(
                "estimate_unavailable",
                "Timeline vide : aucune durée à estimer.")
        return duration, "timeline du projet"

    def _dims(self, preset, args: dict) -> tuple[int, int]:
        if bool(args.get("width")) != bool(args.get("height")):
            raise _invalid("width et height vont ensemble")
        width = args.get("width") or preset.width
        height = args.get("height") or preset.height
        if not width or not height:
            raise CanonicalToolError(
                "estimate_unavailable",
                f"Preset {preset.id} sans dimensions fixes : "
                "width et height requis pour estimer.")
        return int(width), int(height)

    def _size_bytes(self, preset, duration_s: float,
                    args: dict) -> tuple[int, list[str]]:
        assumptions = [
            "débit cible du preset, pas un CRF mesuré : le fichier "
            "réel varie avec le contenu",
            "surcoût conteneur estimé à 2 %",
        ]
        if preset.video_bitrate_mbps is not None:
            video_bps = preset.video_bitrate_mbps * 1e6
        else:
            width, height = self._dims(preset, args)
            fps = float(args.get("fps", 30))
            video_bps = _PRORES_REF_MBPS * 1e6 * (
                width * height * fps) / (1920 * 1080 * 30)
            assumptions.append(
                "codec intra sans débit cible : référence ProRes "
                "422 HQ ~220 Mbit/s à 1080p30 échelonnée par "
                "pixels×fps (hypothèse déclarée)")
        if preset.audio_bitrate_kbps is not None:
            audio_bps = preset.audio_bitrate_kbps * 1e3
        else:  # PCM : sample_rate × profondeur × 2 canaux supposés
            audio_bps = preset.audio_sample_rate_hz * \
                (preset.audio_bit_depth or 16) * 2
            assumptions.append("audio PCM stéréo supposé")
        total_bps = video_bps + audio_bps
        return int(total_bps / 8 * duration_s * 1.02), assumptions

    def _render_estimate_size(self, args: dict) -> dict:
        preset = _resolve_preset(self.root, args["preset_id"])
        duration_s, source = self._duration_s(
            "render_estimate_size", args)
        estimated, assumptions = self._size_bytes(
            preset, duration_s, args)
        if getattr(preset, "bitrate_mode", "vbr") == "cbr":
            assumptions.append(
                "CBR strict : taille proche du débit constant "
                "cible (écart mesuré au rendu, QA deviation_pct)")
        return {"preset_id": preset.id, "duration_s": duration_s,
                "duration_source": source,
                "estimated_bytes": estimated,
                "bitrate_mode": getattr(preset, "bitrate_mode",
                                        "vbr"),
                "passes": getattr(preset, "passes", 1),
                "assumptions_fr": assumptions}

    def _render_estimate_time(self, args: dict) -> dict:
        preset = _resolve_preset(self.root, args["preset_id"])
        duration_s, source = self._duration_s(
            "render_estimate_time", args)
        width, height = self._dims(preset, args)
        fps = float(args.get("fps", 30))
        megapixel_frames = width * height / 1e6 * fps * duration_s
        slow, fast = _THROUGHPUT.get(preset.video_codec, (20.0, 100.0))
        passes = getattr(preset, "passes", 1)
        return {
            "preset_id": preset.id, "duration_s": duration_s,
            "duration_source": source,
            "width": width, "height": height, "fps": fps,
            "bitrate_mode": getattr(preset, "bitrate_mode", "vbr"),
            "passes": passes,
            "estimated_seconds_min": round(
                megapixel_frames / fast * passes, 1),
            "estimated_seconds_max": round(
                megapixel_frames / slow * passes, 1),
            "calibrated": False,
            "assumptions_fr": [
                "modèle megapixels-images/s non calibré sur "
                "l'appareil : intervalle large, pas une promesse",
                "effets, décodage source et disque non modélisés",
            ] + (["passes=2 : estimation doublée (deux passes "
                   "x264 réel)"] if passes == 2 else []),
        }

    def _export_preview(self, args: dict) -> dict:
        from yourcut.mcp.jobs import JobError
        from yourcut.mcp.jobs_render import validate_render_params
        try:
            timeline = ReadTools(self.root).timeline_get(
                {"project_id": args["project_id"],
                 **({"timeline_id": args["timeline_id"]}
                    if "timeline_id" in args else {})})
        except ReadToolError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        params = {k: args[k] for k in
                  ("project_id", "preset_id", "timeline_id", "width",
                   "height", "fps_num", "fps_den",
                   "expected_revision", "memory_budget_mb")
                  if k in args}
        # Aperçu : révision courante injectée si non fournie (le
        # rendu approuvé, lui, exigera celle du plan figé).
        params.setdefault("expected_revision",
                          timeline.get("revision") or 0)
        try:
            clean = validate_render_params(params)
        except JobError as exc:
            raise CanonicalToolError(exc.code, str(exc)) from exc
        from yourcut.mcp.jobs import JobError as _JobError
        from yourcut.mcp.jobs_render import resolve_render_preset
        try:
            preset = resolve_render_preset(
                self.root, clean["preset_id"])
        except _JobError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        duration_s = float(timeline["duration_s"])
        warnings = [
            "Aperçu seulement : aucun rendu lancé, aucune mutation.",
            *(["expected_revision différente de la révision "
               "courante du projet."]
              if clean["expected_revision"] != timeline.get("revision")
              else []),
            "Le rendu réel passe par render_create avec "
            "approbation renforcée du contenu exact.",
        ]
        if preset.qa_required:
            warnings.append("Rapport QA obligatoire après export "
                            "(preset).")
        if preset.subtitles == "sidecar_srt":
            warnings.append("Sous-titres en fichier SRT séparé.")
        if preset.fps_policy == "sequence":
            warnings.append("FPS de la séquence conservé, jamais "
                            "forcé en silence.")
        estimated: Optional[int] = None
        if duration_s > 0:
            try:
                estimated, _ = self._size_bytes(
                    preset, duration_s,
                    {"width": clean.get("width"),
                     "height": clean.get("height")})
            except CanonicalToolError:
                warnings.append("Taille non estimable sans "
                                "dimensions (preset à échelle).")
        else:
            warnings.append("Timeline vide : taille non estimée.")
        # Avertissement budget mémoire AVANT rendu (§8) : clips ×
        # effets contre RAM disponible, mode segments annoncé ici,
        # pas découvert après un OOM à 57 %.
        from yourcut.mcp.render_budget import (estimate_seconds,
                                               plan_render_budget)
        clips_page = timeline.get("clips") or []
        video_clips = [c for c in clips_page
                       if str(c.get("track", "V"))[:1].upper() != "A"]
        effect_count = sum(len(c.get("effects") or [])
                           for c in clips_page)
        width = clean.get("width") or preset.width or 1920
        height = clean.get("height") or preset.height or 1080
        budget = plan_render_budget(
            width=width, height=height,
            segment_count=max(1, len(video_clips)),
            effect_kinds=["color"] * effect_count,
            memory_budget_mb=clean.get("memory_budget_mb"))
        warnings.extend(budget.warnings_fr)
        if len(clips_page) >= 100:
            warnings.append(
                "Estimation mémoire sur les 100 premiers clips "
                "seulement (page timeline) : plancher.")
        estimate = estimate_seconds(
            width=width, height=height, fps=30.0,
            duration_s=duration_s, effect_count=effect_count,
            segment_count=max(1, len(video_clips)),
            threads=budget.threads)
        return {"project_id": clean["project_id"],
                "params_valides": clean,
                "preset": preset.to_dict(),
                "duration_s": duration_s,
                "estimated_bytes": estimated,
                "memory_budget": budget.public(),
                "estimate": estimate,
                "warnings_fr": warnings}
