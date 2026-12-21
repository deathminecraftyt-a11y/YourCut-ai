"""Adaptateurs des outils canoniques ``yourcut.*`` — vagues 1+2+3 + vitesse.

Branche **19 des 34 canoniques** du registre gelé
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

Les 15 canoniques restants restent **non branchés** et reçoivent un
refus typé honnête ``tool_not_available`` avec la raison exacte,
jamais un faux succès, jamais une demande d'approbation pour une
action impossible.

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
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

from yourcut.core.read_tools import ReadToolError, ReadTools
from yourcut.export.presets import get_preset, list_presets
from yourcut.mcp import registry
from yourcut.mcp.guard import check_dispatch_name, check_no_raw_arguments
from yourcut.mcp.jobs_render import RENDER_PRESET_IDS

__all__ = [
    "CanonicalToolError", "CanonicalTools", "TOOL_SPECS",
    "BRANCHED", "READ_BRANCHED", "WRITE_BRANCHED",
    "PLAN_WRITE_BRANCHED", "REFUSAL_REASONS",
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
    "music_analyze",  # hors cœur I (budget I ≤ 4), lecture
)
#: Canoniques écriture branchés (vague 2) : exécution seulement via
#: l'action approuvée signée du serveur local, jamais en direct ici.
WRITE_BRANCHED = (
    "audio_ducking_create", "audio_dialogue_restore_create",
    "audio_normalize_create", "thumbnail_generate",
    "render_batch_create",
)
#: Écriture canonique de plan branchée (2026-12-22) : exécutée par
#: le serveur local via plan approuvé (opération core), pas ici.
PLAN_WRITE_BRANCHED = ("clip_speed_set",)
#: Les 19 canoniques branchés du cœur (doit égaler
#: ``registry.BRANCHES_CANONIQUES``, vérifié par test).
BRANCHED = READ_BRANCHED + WRITE_BRANCHED + PLAN_WRITE_BRANCHED
#: Dont hors cœur gelé 72 : music_analyze (budget I), jamais compté
#: dans les 72 ni dans les 19 canoniques du cœur.
HORS_COEUR_BRANCHED = ("music_analyze",)

#: Raison exacte du refus pour chacun des 15 canoniques restants.
REFUSAL_REASONS: Mapping[str, str] = {
    "text_update": "aucun objet texte/titre éditable dans l'état "
                   "du projet : le catalogue fermé core.operations "
                   "n'a que caption.set/remove pour du texte (les "
                   "sous-titres passent par captions_update, outil "
                   "de base) ; aucun kind text/title",
    "lut_apply": "aucun moteur d'application de LUT au rendu ; "
                 "lut_list/lut_diff_get (lecture) sont branchés",
    "color_match_apply": "aucun moteur de correspondance couleur "
                         "entre plans dans le dépôt",
    "template_render_create": "catalogue templates sans moteur de "
                              "rendu branché (template_list seul)",
    "interchange_import": "aucun parseur d'import OTIO/EDL/FCPXML "
                          "branché (l'export existe : "
                          "export_interchange)",
    "preset_create": "aucun store de presets utilisateur ; le "
                     "catalogue de livraison est fermé (preset_list)",
    "preset_delete": "aucun store de presets utilisateur ; le "
                     "catalogue de livraison est fermé (preset_list)",
    "job_priority_set": "le store de jobs ne porte pas de priorité "
                        "(yourcut.mcp.jobs, hors zone tâche 6)",
    "publish_create": "aucun connecteur plateforme injecté dans le "
                      "serveur local (export.publish.publish exige "
                      "un publisher, absent = refus) ; publish_list "
                      "(lecture du journal) est branché, publier ne "
                      "l'est pas",
    "publish_metric_get": "aucune métrique plateforme sans compte "
                          "connecté",
    "publish_update": "aucun compte plateforme connecté",
    "publish_cancel": "aucun compte plateforme connecté",
    "publish_metadata_generate": "dépend du store de publications, absent",
    "captions_generate": "moteur présent (engines/captions, "
                         "faster-whisper) mais venv dédié et poids "
                         "Whisper non provisionnés côté serveur "
                         "local : l'outil refuserait toujours, "
                         "donc non branché plutôt que sur-vendu",
    "voice_synthesize": "moteurs voix présents (engines/voice) "
                        "mais poids/consentement non provisionnés "
                        "côté serveur local ; voice_generate de "
                        "base couvre déjà Kokoro en approbation "
                        "renforcée",
}

_PRESET_IDS = [p.id for p in list_presets()]
_QA_PRESET_IDS = ["podcast-audio", "shorts-1080x1920-30"]
_ID = {"type": "string", "minLength": 1, "maxLength": 128,
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$"}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 200,
          "default": 50}
_DURATION_MS = {"type": "integer", "minimum": 1,
                "maximum": 24 * 3600 * 1000}
_DIM = {"type": "integer", "minimum": 16, "maximum": 7680}
_FPS = {"type": "number", "minimum": 1, "maximum": 240, "default": 30}


def _input(props: dict, required: list) -> dict:
    return {"type": "object", "properties": props,
            "required": required, "additionalProperties": False}


def _output(props: dict) -> dict:
    return {"type": "object", "properties": props,
            "additionalProperties": True}


def _spec(name: str, description: str, input_schema: dict,
          output_schema: dict, *, scope: str = READ) -> dict:
    return {
        "name": f"yourcut.{name}",
        "description": description,
        "scope": scope,
        "annotations": {"readOnlyHint": scope == READ,
                        "destructiveHint": False,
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
    "preset_id": {"type": "string", "enum": _PRESET_IDS},
    "duration_ms": _DURATION_MS,
    "project_id": _ID,
    "width": _DIM, "height": _DIM, "fps": _FPS,
}

TOOL_SPECS: list[dict[str, Any]] = [
    _spec("template_list",
          "Catalogue réel des templates motion Quantum (validé).",
          _input({"category": {"type": "string",
                               "enum": ["lower-third", "outro",
                                        "title"]},
                  "limit": _LIMIT}, []),
          _output({"templates": {"type": "array"},
                   "total": {"type": "integer"}})),
    _spec("preset_list",
          "Les 7 presets de livraison fermés (yourcut.export).",
          _input({"container": {"type": "string",
                                "enum": ["mp4", "mov"]}}, []),
          _output({"presets": {"type": "array"},
                   "total": {"type": "integer"}})),
    _spec("qa_catalog_list",
          "Presets QA et codes de contrôle réellement émis par "
          "yourcut.qa.analyze.",
          _input({}, []),
          _output({"presets": {"type": "array"},
                   "checks": {"type": "array"}})),
    _spec("qa_check",
          "Contrôles d'intégrité du bundle d'un projet (pas une "
          "analyse de rendu ; voir qa_file_check).",
          _input({"project_id": _ID}, ["project_id"]),
          _output({"project_id": _ID,
                   "source": {"type": "string"},
                   "report": {"type": "object"}})),
    _spec("qa_file_check",
          "Analyse QA réelle d'un fichier rendu confiné à la racine "
          "(ffprobe, noir/gel/silence, LUFS/true peak).",
          _input({"file": {"type": "string", "minLength": 1,
                           "maxLength": 512},
                  "preset_id": {"type": "string",
                                "enum": _QA_PRESET_IDS,
                                "default": "shorts-1080x1920-30"},
                  "expected_duration_s": {"type": "number",
                                          "minimum": 0,
                                          "maximum": 86400}},
                 ["file"]),
          _output({"file": {"type": "string"},
                   "status": {"enum": ["pass", "warn", "fail"]},
                   "checks": {"type": "array"}})),
    _spec("render_estimate_size",
          "Estimation de taille d'export depuis le débit du preset "
          "(duration_ms ou project_id, exactement un des deux).",
          _input(dict(_ESTIMATE_PROPS), ["preset_id"]),
          _output({"preset_id": {"type": "string"},
                   "estimated_bytes": {"type": "integer"},
                   "assumptions_fr": {"type": "array"}})),
    _spec("render_estimate_time",
          "Intervalle de temps de rendu estimé, modèle non calibré "
          "déclaré (duration_ms ou project_id, exactement un).",
          _input(dict(_ESTIMATE_PROPS), ["preset_id"]),
          _output({"preset_id": {"type": "string"},
                   "estimated_seconds_min": {"type": "number"},
                   "estimated_seconds_max": {"type": "number"},
                   "calibrated": {"type": "boolean"}})),
    _spec("export_preview",
          "Aperçu d'export sans mutation : paramètres validés, "
          "preset, taille estimée, avertissements. Le rendu réel "
          "reste render_create approuvé.",
          _input({"project_id": _ID,
                  "preset_id": {"type": "string", "enum": _PRESET_IDS},
                  "timeline_id": _ID,
                  "width": _DIM, "height": _DIM,
                  "fps_num": {"type": "integer", "minimum": 1,
                              "maximum": 240000},
                  "fps_den": {"type": "integer", "minimum": 1,
                              "maximum": 1001},
                  "expected_revision": {"type": "integer",
                                        "minimum": 0}},
                 ["project_id", "preset_id"]),
          _output({"project_id": _ID,
                   "preset": {"type": "object"},
                   "estimated_bytes": {"type": ["integer", "null"]},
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
          "(parseur borné : taille 3D, domaine, écart moyen/max par "
          "canal sur les entrées communes).",
          _input({"project_id": _ID, "asset_id_a": _ID,
                  "asset_id_b": _ID},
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
          "(Cb/Cr, saturation, teintes). Échantillon réduit à "
          "320 px de large, déclaré dans la réponse.",
          _input({"project_id": _ID, "asset_id": _ID,
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 24 * 3600 * 1000},
                  "columns": {"type": "integer", "minimum": 4,
                              "maximum": 32},
                  "scopes": {"type": "array", "minItems": 1,
                             "maxItems": 4,
                             "items": {"type": "string", "enum": [
                                 "histogram", "waveform", "parade",
                                 "vectorscope"]}}},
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
          "(événements publish.* de yourcut.export.publish) : un "
          "état par plan (preview/approved/started/done/failed), "
          "plateforme, compte, titre, visibilité, url/id distant si "
          "publié. Lecture seule : aucun compte plateforme n'est "
          "contacté, publier reste non branché (publish_create).",
          _input({"project_id": _ID, "limit": _LIMIT,
                  "status": {"type": "string", "enum": [
                      "preview", "approved", "started", "done",
                      "failed"]}},
                 ["project_id"]),
          _output({"project_id": _ID,
                   "publications": {"type": "array"},
                   "total": {"type": "integer"}})),
    # -- vague 2 écriture : moteurs réels, approbation signée ----------
    _spec("audio_ducking_create",
          "Mixage ducking sidechain réel (musique sous la voix, "
          "moteur ffmpeg du dépôt) + loudnorm mesurée, WAV publié "
          "dans le bundle avec mesures avant/après."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "voice_asset_id": _ID,
                  "music_asset_id": _ID,
                  "threshold": _NUM(0.001, 0.5),
                  "ratio": _NUM(1, 20),
                  "attack_ms": _NUM(0.1, 500),
                  "release_ms": _NUM(10, 3000),
                  "target_lufs": _NUM(-40, -5),
                  "true_peak_dbtp": _NUM(-9, 0),
                  **_ACTION_PROPS},
                 ["project_id", "voice_asset_id", "music_asset_id",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "measurements": {"type": "object"}}),
          scope=WRITE),
    _spec("audio_dialogue_restore_create",
          "Restauration dialogue réelle (passe-haut, anti-hum "
          "50/60 Hz, déclick, réduction de bruit spectrale, "
          "limiteur ; moteur ffmpeg du dépôt), WAV publié dans le "
          "bundle avec mesures avant/après." + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "highpass_hz": _NUM(20, 150),
                  "hum_hz": {"type": "integer",
                             "enum": [0, 50, 60]},
                  "hum_harmonics": {"type": "integer", "minimum": 1,
                                    "maximum": 5},
                  "declick": {"type": "boolean"},
                  "noise_reduction_db": _NUM(0, 40),
                  "leveler": {"type": "boolean"},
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
          "avant/après mesurés." + _APPROVAL_NOTE,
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
          "Miniature PNG extraite d'un asset vidéo du projet à "
          "at_ms (moteur previews du dépôt, largeur bornée), "
          "publiée dans le bundle avec id + sha256."
          + _APPROVAL_NOTE,
          _input({"project_id": _ID, "asset_id": _ID,
                  "at_ms": {"type": "integer", "minimum": 0,
                            "maximum": 24 * 3600 * 1000},
                  "width": {"type": "integer", "minimum": 90,
                            "maximum": 2160},
                  **_ACTION_PROPS},
                 ["project_id", "asset_id", "at_ms",
                  *_ACTION_REQUIRED]),
          _output({"project_id": _ID,
                   "artifact": {"type": "object"},
                   "at_s": {"type": "number"}}),
          scope=WRITE),
    _spec("render_batch_create",
          "Lot de rendus (1 à 8 presets du catalogue fermé, mêmes "
          "paramètres que render_create par item) démarrés comme "
          "jobs persistants après une seule approbation renforcée "
          "portant sur le lot exact ; suivre chaque job avec "
          "job_status, annuler avec job_cancel." + _APPROVAL_NOTE,
          _input({"project_id": _ID,
                  "items": {
                      "type": "array", "minItems": 1, "maxItems": 8,
                      "items": {
                          "type": "object",
                          "properties": {
                              "preset_id": {
                                  "type": "string",
                                  "enum": list(RENDER_PRESET_IDS)},
                              "timeline_id": _ID,
                              "width": _DIM, "height": _DIM,
                              "fps_num": {"type": "integer",
                                          "minimum": 1,
                                          "maximum": 1000},
                              "fps_den": {"type": "integer",
                                          "minimum": 1,
                                          "maximum": 1000},
                              "crf": {"type": "integer",
                                      "minimum": 12, "maximum": 32},
                              "include_before_after": {
                                  "type": "boolean"},
                          },
                          "required": ["preset_id"],
                          "additionalProperties": False}},
                  **_ACTION_PROPS},
                 ["project_id", "items", *_ACTION_REQUIRED]),
          _output({"project_id": _ID, "jobs": {"type": "array"},
                   "total": {"type": "integer"}}),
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
    _spec("music_analyze",
          "Analyse complète d'une musique pour IA, JSON compact "
          "économe en tokens : BPM, grille beats/downbeats, drop, "
          "accents, sections, énergie, waveform, loudness et "
          "recommandations cuts/shakes/velocity/texte centre "
          "translucide. Musique jamais modifiée ni envoyée. "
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
                                  "maximum": 300}},
                 []),
          _output({"schema": {"type": "string"},
                   "bpm": {"type": "number"},
                   "beats": {"type": "array"},
                   "accents": {"type": "array"},
                   "drop": {"type": ["object", "null"]},
                   "sections": {"type": "array"},
                   "rec": {"type": "object"}})),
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

# Débit ProRes 422 HQ de référence ~220 Mbit/s à 1920×1080@30,
# échelonné par pixels×fps. Hypothèse déclarée, pas une mesure.
_PRORES_REF_MBPS = 220.0
# Débit de calcul modèle (mégapixels-images/s), intervalle large :
# machine lente chargée → machine rapide. Non calibré sur l'appareil.
_THROUGHPUT = {"h264": (20.0, 100.0), "prores_422_hq": (80.0, 300.0)}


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
        return asset, resolved.relative_to(
            bundle_resolved).as_posix(), resolved
    raise CanonicalToolError(
        "asset_offline",
        f"Asset {asset_id} absent du bundle (hors ligne).")


def _probe(path: Path):
    from yourcut.engines.ffmpeg.engine import FfmpegEngine, FfmpegError
    engine = FfmpegEngine(path.parent, path.parent, {})
    try:
        return engine.probe(path)
    except FfmpegError as exc:
        raise CanonicalToolError(
            "media_unreadable",
            f"Média illisible par ffprobe : {exc}") from exc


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
        "highpass_hz": 70.0, "hum_hz": 50, "hum_harmonics": 3,
        "declick": True, "noise_reduction_db": 18.0,
        "leveler": False},
    "audio_normalize_create": {"target_lufs": -14.0,
                               "true_peak_dbtp": -1.0},
    "thumbnail_generate": {"width": 1280},
    "render_batch_create": {},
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
    elif name in ("audio_dialogue_restore_create",
                  "audio_normalize_create"):
        assets["source"] = _resolve_asset(
            bundle, doc, params["asset_id"], ("audio", "video"))
        if not _probe(assets["source"][2]).audio_codec:
            raise CanonicalToolError(
                "media_unreadable", "Asset sans piste audio.")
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
    elif name == "render_batch_create":
        from yourcut.mcp.jobs import JobError
        from yourcut.mcp.jobs_render import validate_render_params
        seen = set()
        for item in params["items"]:
            try:
                validate_render_params({
                    "project_id": params["project_id"],
                    "expected_revision": params["expected_revision"],
                    **item})
            except JobError as exc:
                raise CanonicalToolError(exc.code, exc.message) from exc
            key = json.dumps(item, sort_keys=True)
            if key in seen:
                raise _invalid("render_batch_create : item dupliqué "
                               "dans le lot")
            seen.add(key)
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
    final = exports / f"{artifact_id}.{fmt}"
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
    sidecar = {"tool": f"yourcut.{tool}", "params": params,
               "artifact": artifact, "measurements": measurements}
    (exports / f"{artifact_id}.json").write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return artifact


def execute_write(name: str, root: str | Path, params: Mapping[str, Any],
                  *, render_starter: Optional[Callable] = None) -> dict:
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
        from yourcut.mcp.jobs_render import validate_render_params
        jobs = []
        for index, item in enumerate(params["items"]):
            clean = validate_render_params({
                "project_id": project_id,
                "expected_revision": params["expected_revision"],
                **item})
            jobs.append(render_starter(clean, index))
        return {"project_id": project_id, "jobs": jobs,
                "total": len(jobs),
                "message_fr": "Lot de rendus démarré en jobs "
                              "persistants : suivre avec "
                              "yourcut.job_status, annuler avec "
                              "yourcut.job_cancel."}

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
            window = min(1.0, _probe(assets["voice"][2]).duration_s)
            result = DuckingMixer(engine).run(DuckingJob(
                voice_asset_id=params["voice_asset_id"],
                music_asset_id=params["music_asset_id"],
                output_name="ducking",
                params=DuckingParams(**{
                    k: params[k] for k in
                    ("threshold", "ratio", "attack_ms", "release_ms",
                     "target_lufs", "true_peak_dbtp")}),
                voice_window=(0.0, max(window, 0.1))))
            produced = Path(result.output_path)
            measurements = {
                "music_lufs": result.music_lufs,
                "voice_lufs": result.voice_lufs,
                "unducked_mix_lufs": result.unducked_mix_lufs,
                "ducked_mix_lufs": result.ducked_mix_lufs,
                "final_lufs": result.final_lufs,
                "final_true_peak_dbtp": result.final_true_peak_dbtp,
                "music_reduction_db": result.music_reduction_db,
                "duration_ms": result.duration_ms,
                "warnings": result.warnings,
                "unverified": result.unverified}
            kind = "audio_ducking"
        elif short == "audio_dialogue_restore_create":
            from yourcut.engines.ffmpeg.dialogue import (
                DialogueJob, DialogueParams, DialogueRestorer)
            engine = FfmpegEngine(
                bundle, jobs_root,
                {params["asset_id"]: assets["source"][1]})
            window = min(1.0, _probe(assets["source"][2]).duration_s)
            result = DialogueRestorer(engine).run(DialogueJob(
                asset_id=params["asset_id"],
                output_name="dialogue",
                params=DialogueParams(**{
                    k: params[k] for k in
                    ("highpass_hz", "hum_hz", "hum_harmonics",
                     "declick", "noise_reduction_db", "leveler")}),
                noise_window=(0.0, max(window, 0.1))))
            produced = Path(result.output_path)
            measurements = {
                "input_lufs": result.input_lufs,
                "output_lufs": result.output_lufs,
                "noise_reduction_db": result.noise_reduction_db,
                "voice_change_db": result.voice_change_db,
                "hum_reduction_db": result.hum_reduction_db,
                "output_peak_db": result.output_peak_db,
                "leveler_gain_db": result.leveler_gain_db,
                "duration_ms": result.duration_ms,
                "warnings": result.warnings,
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
    measurements = {
        "input_lufs": before["input_i"],
        "input_true_peak_dbtp": before["input_tp"],
        "target_lufs": params["target_lufs"],
        "target_true_peak_dbtp": params["true_peak_dbtp"],
        "output_lufs": after["input_i"] if after else None,
        "output_true_peak_dbtp": after["input_tp"] if after else None,
        "warnings": ([] if after else
                     ["loudness de sortie non mesurable"]),
        "unverified": ["qualité perceptuelle non comparée"]}
    return produced, measurements


# -- vague 3 lecture : scopes numériques, mètres, journal publish ----

def _scopes_from_rgb(project_id, asset_id, at_ms, width, height, raw,
                     columns, scopes):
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
    clipped_black = clipped_white = 0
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
    return {"project_id": project_id, "asset_id": asset_id,
            "at_ms": at_ms,
            "sample": {"width": width, "height": height,
                       "pixels": count,
                       "note_fr": "Échantillon réduit à 320 px de "
                                  "large max, image extraite en "
                                  "mémoire, aucun fichier produit."},
            "levels": levels, "scopes": out_scopes,
            "alerts_fr": alerts}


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

    def __init__(self, root: str | Path):
        self.root = Path(root)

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
                "Nom hors cœur gelé 72 et hors budget I branché : refusé.")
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
        if short in PLAN_WRITE_BRANCHED:
            # Jamais d'exécution directe : plan approuvé via le
            # serveur local, comme clip_split.
            raise CanonicalToolError(
                "approval_required",
                f"yourcut.{short} est une écriture de plan : elle "
                "passe par le serveur local (plan_preview avec "
                "l'opération clip.set_speed exacte, approbation "
                "humaine hors MCP, puis plan_id/plan_hash). "
                "Rien n'a été exécuté.")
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
        return {"templates": page, "total": len(entries),
                "limit": limit, "truncated": len(entries) > limit,
                "source": catalogue["schema"]}

    def _preset_list(self, args: dict) -> dict:
        presets = list_presets()
        if args.get("container"):
            presets = [p for p in presets
                       if p.container == args["container"]]
        return {"presets": [p.to_dict() for p in presets],
                "total": len(presets)}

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
        return {"project_id": args["project_id"],
                "a": _lut_summary(a, args["asset_id_a"]),
                "b": _lut_summary(b, args["asset_id_b"]),
                "diff": diff}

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
            ["histogram", "waveform", "parade", "vectorscope"])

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

    def _publish_list(self, args: dict) -> dict:
        bundle, _doc = _find_bundle(self.root, args["project_id"])
        journal_path = bundle / "history" / "journal.jsonl"
        plans: dict[str, dict] = {}
        order: list[str] = []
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
                for key in ("platform", "account", "title",
                            "visibility", "preset_id",
                            "project_revision", "file_sha256",
                            "file_size", "created_at", "approved_at",
                            "started_at", "published_at", "failed_at",
                            "url", "remote_id", "error"):
                    if payload.get(key) is not None:
                        entry[key] = payload[key]
        publications = [plans[h] for h in reversed(order)]
        if args.get("status"):
            publications = [p for p in publications
                            if p["status"] == args["status"]]
        limit = args.get("limit", 50)
        return {"project_id": args["project_id"],
                "publications": publications[:limit],
                "total": len(publications), "limit": limit,
                "truncated": len(publications) > limit,
                "note_fr": "Lu au journal chaîné du bundle "
                           "(publish.*) ; aucune plateforme "
                           "contactée, publish_create non branché."}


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
        return {"presets": presets,
                "checks": [{"code": code, "description_fr": desc}
                           for code, desc in _QA_CHECKS],
                "severities": ["ok", "warn", "fail"]}

    # -- QA -----------------------------------------------------------

    def _qa_check(self, args: dict) -> dict:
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
                max_accents=int(args.get("max_accents", 80)))
        except MusicAnalyzeError as exc:
            raise CanonicalToolError(exc.code, exc.message) from exc
        return {**source, **result}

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
        preset = get_preset(args["preset_id"])
        duration_s, source = self._duration_s(
            "render_estimate_size", args)
        estimated, assumptions = self._size_bytes(
            preset, duration_s, args)
        return {"preset_id": preset.id, "duration_s": duration_s,
                "duration_source": source,
                "estimated_bytes": estimated,
                "assumptions_fr": assumptions}

    def _render_estimate_time(self, args: dict) -> dict:
        preset = get_preset(args["preset_id"])
        duration_s, source = self._duration_s(
            "render_estimate_time", args)
        width, height = self._dims(preset, args)
        fps = float(args.get("fps", 30))
        megapixel_frames = width * height / 1e6 * fps * duration_s
        slow, fast = _THROUGHPUT.get(preset.video_codec, (20.0, 100.0))
        return {
            "preset_id": preset.id, "duration_s": duration_s,
            "duration_source": source,
            "width": width, "height": height, "fps": fps,
            "estimated_seconds_min": round(megapixel_frames / fast, 1),
            "estimated_seconds_max": round(megapixel_frames / slow, 1),
            "calibrated": False,
            "assumptions_fr": [
                "modèle megapixels-images/s non calibré sur "
                "l'appareil : intervalle large, pas une promesse",
                "effets, décodage source et disque non modélisés",
            ],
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
                   "expected_revision") if k in args}
        # Aperçu : révision courante injectée si non fournie (le
        # rendu approuvé, lui, exigera celle du plan figé).
        params.setdefault("expected_revision",
                          timeline.get("revision") or 0)
        try:
            clean = validate_render_params(params)
        except JobError as exc:
            raise CanonicalToolError(exc.code, str(exc)) from exc
        preset = get_preset(clean["preset_id"])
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
        return {"project_id": clean["project_id"],
                "params_valides": clean,
                "preset": preset.to_dict(),
                "duration_s": duration_s,
                "estimated_bytes": estimated,
                "warnings_fr": warnings}
