"""Organisation des médias + analyse de timeline (lots 2026-12-27).

Contexte : Mahmoudi a demandé de continuer la vérification YourCut
pour que chaque fonctionnalité soit utilisable via le MCP Quantum
unique. Ces deux outils branchent les lots préparés :

- ``yourcut.media_organize`` (écriture approuvée renforcée) :
  classement par dossiers (id 96), collections (97), étiquettes
  personnalisées (98), favoris (99), notes par média (100),
  évaluation par étoiles (101) et tri personnalisé (102). Persisté
  dans le bundle (``asset["organization"]`` de ``yourcut.json``,
  écriture atomique, révision +1, opération d'historique), relu par
  les filtres de ``yourcut.asset_list``.
- ``yourcut.timeline_analyze`` (lecture) : affichage du timecode
  (181), informations de clip (182), détection des espaces vides
  (183), des chevauchements (185) et des clips hors synchronisation
  (186 : même média posé en vidéo et en audio avec un décalage
  d'alignement, définition exacte dans le résultat).
- Lot wave04 (ids 106, 112, 113, 114 ; aucun nouvel outil, plafond
  registre inchangé) : ``media_organize`` gagne ``action`` =
  ``audio_playback`` (106 : segment audio décodé en WAV PCM dans
  ``previews/playback/<playback_id>.wav``, source proxy/original
  selon ``proxy_mode`` — consommateur réel de 107/109),
  ``temp_cleanup`` (112 : suppression confinée des temporaires du
  bundle), ``collect`` (114 : copie de tous les médias + manifeste
  hashé) et ``consolidate`` (113 : médias utilisés dédupliqués +
  handles par clip dans le manifeste, fichiers entiers copiés).

Même patron que ``extra_tools``/``modes_tools`` : validation métier
complète avant dépôt de la demande d'approbation, exécution unique
après approbation humaine locale, rejeu par ``idempotency_key``.
Aucun chemin libre en entrée ni en sortie.

Lot bibliothèque 2026-12-27 (ids 721,725,729-735) : un seul outil
lecture ajouté, ``yourcut.library_list`` (130e, plafond dur atteint),
sections voix/scènes animées/packs/licences/crédits/recherche
ressources/aperçu/favoris-collections ; import/export de packs
graphiques branchés sur l'écriture approuvée existante
``yourcut.media_organize`` (champ ``graphic_pack``), persistés au
bundle (manifeste JSON + zip d'export déterministe, sha256).
"""
from __future__ import annotations

import array
import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import wave
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.read_tools import (
    TICKS_PER_SECOND, ReadToolError, ReadTools, _fold,
    asset_display_name, asset_metadata, asset_organization)
from yourcut.mcp.animation_sample import (
    AnimationSampleError, sample_animation,
    validate_animation_sample)
from yourcut.mcp.asset_import import _atomic_write_json
from yourcut.mcp.production_ops import (
    ProductionError, normalize_production_patch, production_view,
    validate_production_query)
from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["MEDIA_ORGANIZE_TOOL_SPECS", "MediaToolError", "call_media",
           "validate_media", "MEDIA_READ_TOOLS", "MEDIA_WRITE_TOOLS"]

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()


class MediaToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, scope, properties, required, *,
          read_only=False):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_PROJECT = _p(_ID, "Identifiant du projet YourCut "
                   "(voir yourcut.project_list).")
_ASSET = _p(_ID, "Identifiant du média (voir yourcut.asset_list).")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement la "
           "même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au premier "
               "appel ; réappelle avec les mêmes paramètres après "
               "approbation humaine dans YourCut.")
_REVISION = _p({"type": "integer", "minimum": 0},
               "Révision actuelle du projet (voir "
               "yourcut.project_get) ; si elle a changé, l'appel "
               "est refusé et il faut relire.")
_STR_LIST = {"type": "array", "maxItems": 50,
             "items": {"type": "string", "minLength": 1,
                       "maxLength": 80}}

MEDIA_ORGANIZE_TOOL_SPECS = [
    _spec(
        "yourcut.media_organize",
        "Organise un média du projet : dossier, collections, "
        "étiquettes, favori, note, étoiles (0 à 5), ordre "
        "personnalisé, métadonnées de production (titre, client, "
        "réalisateur, date/lieu de tournage, droits) et éditoriales "
        "(scène, plan, prise, description, log note, mots-clés), "
        "et lien vers un média haute résolution (hires_asset_id, "
        "palier hires relu par asset_proxy_status, bascule "
        "asset_proxy_toggle mode=hires). Seuls les champs fournis "
        "changent ; folder/collections/tags/note à vide effacent, "
        "un champ métadonnée vide efface ce champ. Relu par "
        "yourcut.asset_list (metadata_query) et asset_probe. "
        "Écriture approuvée. "
        "Gère les médias du projet (écriture approuvée renforcée). "
        "action=organize (défaut) : dossier, collections, étiquettes, "
        "favori, note, étoiles (0 à 5), ordre personnalisé d'un média "
        "(asset_id requis), relu par yourcut.asset_list. "
        "action=audio_playback : lecture audio directe d'un média "
        "(asset_id, start_ms, duration_ms) — segment décodé en WAV "
        "PCM 48 kHz stéréo dans previews/playback/<playback_id>.wav "
        "du bundle, prêt à jouer par l'interface ; la source suit "
        "proxy_mode (proxy si frais/en ligne, sinon original + "
        "raison), l'export reste toujours original. "
        "action=temp_cleanup : supprime les fichiers temporaires "
        "confinés du bundle (tmp/temp/.tmp, previews/tmp, *.tmp à la "
        "racine) plus vieux que older_than_days ; jamais media/, "
        "proxies/ ni yourcut.json. action=collect : copie tous les "
        "médias (exclude_unused, include_proxies) dans "
        "collected/<label>/ + manifest.json vérifié par hash. "
        "action=consolidate : copie les seuls médias utilisés, "
        "dédupliqués par hash, dans consolidated/<label>/ + "
        "manifeste avec handles_ms par clip (fichiers entiers, pas "
        "de trim/transcode). Aucun chemin libre en entrée/sortie. "
        "Avec production : modèles de projet (genre + "
        "genre_options), journal de tournage, script Fountain "
        "dépouillé, prises, archive vérifiée par empreinte, "
        "supports/bandes, LUT de monitoring jamais gravée, "
        "pistes audio internationales, variantes censurées/"
        "non censurées, état immersif 360/VR/stéréo/audio "
        "spatial — persisté dans le bundle, relu par "
        "yourcut.timeline_analyze production. Ou import/export "
        "d'un pack graphique (graphic_pack, sans asset_id). "
        "Lot 39 stockage/production (action=share_set, "
        "library_create/add/sync, volume_create/assign, "
        "auto_move, relocalise, location_history, "
        "qa_correction_apply/revert, time_log, dam_sync, "
        "production_sync, external_library_sync) : "
        "synchronisations locales confinées sans réseau.",
        SCOPE_WRITE,
        {"project_id": _PROJECT, "asset_id": _ASSET,
         "action": _p(
             {"type": "string",
              "enum": ["organize", "audio_playback", "temp_cleanup",
                       "collect", "consolidate", "share_set",
                       "library_create", "library_add",
                       "library_sync", "volume_create",
                       "volume_assign", "auto_move", "relocalise",
                       "location_history", "qa_correction_apply",
                       "qa_correction_revert", "time_log",
                       "dam_sync", "production_sync",
                       "external_library_sync"],
              "default": "organize"},
             "Action médias : organize, audio_playback, "
             "temp_cleanup, collect ou consolidate."),
         "start_ms": _p({"type": "integer", "minimum": 0,
                         "maximum": 3600000, "default": 0},
                        "Début du segment audio à lire (ms)."),
         "duration_ms": _p({"type": "integer", "minimum": 100,
                            "maximum": 60000, "default": 10000},
                           "Durée du segment audio décodé (ms, "
                           "100 à 60000)."),
         "older_than_days": _p(
             {"type": "integer", "minimum": 0, "maximum": 3650,
              "default": 7},
             "Nettoyage : âge minimum des temporaires supprimés "
             "(0 = tous les temporaires confinés)."),
         "label": _p(_ID, "Nom du dossier collect/consolidate "
                          "(défaut : nom de l'action) ; jamais "
                          "d'écrasement d'un manifeste différent."),
         "exclude_unused": _p({"type": "boolean", "default": False},
                              "collect : exclure les médias "
                              "inutilisés dans les clips."),
         "include_proxies": _p({"type": "boolean", "default": False},
                               "collect/consolidate : copier aussi "
                               "les proxies frais et en ligne."),
         "handles_ms": _p({"type": "integer", "minimum": 0,
                           "maximum": 10000, "default": 1000},
                          "consolidate : marge avant/après chaque "
                          "clip consignée au manifeste (ms)."),
         "shared_with": _p({"type": "array", "maxItems": 50,
                            "items": {"type": "object"}},
                           "Partage du média [{member_id, role "
                           "viewer/commenter/editor/admin}]."),
         "visibility": _p({"type": "string",
                           "enum": ["private", "project",
                                    "shared"]},
                          "Visibilité du média partagé."),
         "library_id": _p({"type": "string", "maxLength": 64},
                          "Bibliothèque centralisée (id simple)."),
         "library_name": _p({"type": "string", "maxLength": 120},
                            "Nom de la bibliothèque à créer."),
         "volume_id": _p({"type": "string", "maxLength": 64},
                         "Volume de stockage (id simple)."),
         "volume_name": _p({"type": "string", "maxLength": 120},
                           "Nom du volume à créer."),
         "quota_bytes": _p({"type": "integer", "minimum": 1024},
                           "Quota du volume en octets."),
         "rule_kind": _p({"type": "string",
                          "enum": ["video", "audio", "image",
                                   "texte", "lut", "police"]},
                         "Déplacement auto : type de média visé."),
         "rule_folder": _p({"type": "string", "maxLength": 120},
                           "Déplacement auto : dossier visé."),
         "correction_kind": _p({"type": "string", "enum": [
             "trim_metadata", "clamp_ratings",
             "relink_missing_by_hash", "clear_stale_proxy",
             "all"]}, "Correction automatique réversible."),
         "correction_id": _p(_ID, "Correction à annuler."),
         "minutes": _p({"type": "number", "minimum": 0.1,
                        "maximum": 100000},
                       "Temps de montage à journaliser (minutes)."),
         "activity": _p({"type": "string", "maxLength": 120},
                        "Activité de montage journalisée."),
         "session_id": _p(_ID, "Session de montage."),
         "dam_id": _p({"type": "string", "maxLength": 64},
                      "DAM local confiné à synchroniser."),
         "production_id": _p({"type": "string", "maxLength": 64},
                             "Production locale à synchroniser."),
         "external_library_id": _p(
             {"type": "string", "maxLength": 64},
             "Bibliothèque externe (dossier hôte configuré)."),
         "direction": _p({"type": "string",
                          "enum": ["both", "export", "import"]},
                         "Sens de synchronisation."),
         "folder": _p({"type": ["string", "null"], "maxLength": 120},
                      "Dossier de classement (null ou vide = "
                      "retirer du dossier)."),
         "collections": _p(_STR_LIST,
                           "Collections du média (liste complète, "
                           "remplace l'ancienne ; [] = aucune)."),
         "tags": _p(_STR_LIST,
                    "Étiquettes personnalisées (liste complète ; "
                    "[] = aucune)."),
         "favorite": _p({"type": "boolean"},
                        "true = favori, false = retirer des favoris."),
         "note": _p({"type": "string", "maxLength": 2000},
                    "Note libre sur ce média (vide = effacer)."),
         "rating": _p({"type": "integer", "minimum": 0, "maximum": 5},
                      "Évaluation en étoiles, de 0 à 5."),
         "custom_order": _p({"type": ["integer", "null"],
                             "minimum": -1000000, "maximum": 1000000},
                            "Position dans le tri personnalisé "
                            "(null = pas de position)."),
         "production_metadata": _p(
             {"type": "object", "additionalProperties": False,
              "properties": {k: {"type": "string", "maxLength": 500}
                             for k in ("production_title", "client",
                                       "director", "shoot_date",
                                       "location", "rights")}},
             "Métadonnées de production (fusionnées ; chaîne vide "
             "= effacer le champ) : production_title, client, "
             "director, shoot_date, location, rights."),
         "editorial_metadata": _p(
             {"type": "object", "additionalProperties": False,
              "properties": {
                  **{k: {"type": "string", "maxLength": 500}
                     for k in ("scene", "shot", "description",
                               "log_note")},
                  "take": {"type": "integer", "minimum": 0,
                           "maximum": 100000},
                  "keywords": _STR_LIST}},
             "Métadonnées éditoriales (fusionnées ; chaîne vide = "
             "effacer) : scene, shot, take, description, log_note, "
             "keywords."),
         "hires_asset_id": _p(
             {"type": ["string", "null"],
              "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"},
             "Asset haute résolution lié à cet original (palier "
             "hires, dimensions >= original mesurées) ; null = "
             "retirer le lien."),
         "production": _p(
             {"type": "object"},
             "Production du projet (remplace par clé) : {genre: "
             "long_metrage|documentaire|serie|publicite|"
             "clip_musical|emission_tv|journal_tv|sport|spectacle|"
             "multicam, genre_options:{season,episode,"
             "duration_target_s,loudness_lufs,fps,ratio,tempo_bpm,"
             "scorebug:{home,away,home_score,away_score,clock_s},"
             "replay_markers_ms,stage_angles,sources,declinaisons}, "
             "shooting_log:[{scene,shot,take_no,status:"
             "ok|circled|reject|ng|hold,asset_id,note,camera,"
             "lens_mm}], script_text (Fountain INT./EXT.), "
             "takes:[{scene,shot,take_no,status,asset_id,rating,"
             "peak_dbfs,note}], archive:{support_id,asset_ids} "
             "(empreintes revérifiées sur fichiers), "
             "supports:[{support_id,kind:lto|disk|nas|tape|cloud|"
             "ssd,label,location,last_verified_at}], "
             "monitoring_lut:{target,lut_name|asset_id .cube,"
             "bypass,intensity}, intl_audio:[{track,language,"
             "role:full|me|dialogue|dub|commentary|described}], "
             "variants:[{variant_id,kind:censored|uncensored|"
             "broadcast|online,cuts:[{start_ms,end_ms,reason}]}], "
             "immersive:{projection,layout,fov_deg,yaw_deg,"
             "pitch_deg,roll_deg,title,overlay,camera_keyframes,"
             "spatial_audio,ambisonic,stereo,vr_target}}."),
         "graphic_pack": _p(
             {"type": "object", "additionalProperties": False,
              "properties": {
                  "action": {"type": "string",
                             "enum": ["import", "export"]},
                  "pack_id": _ID,
                  "name": {"type": "string", "maxLength": 120},
                  "version": {"type": "string", "maxLength": 32},
                  "author": {"type": "string", "maxLength": 200},
                  "licence": {"type": "string", "maxLength": 200},
                  "credit": {"type": "string", "maxLength": 500},
                  "asset_ids": {"type": "array", "maxItems": 100,
                                "items": _ID}},
              "required": ["action", "pack_id"]},
             "Pack graphique (729 import / 730 export), exclusif de "
             "l'organisation d'un média : import exige name, author, "
             "licence et asset_ids de médias déjà dans le projet ; "
             "export écrit le zip du pack dans le bundle et renvoie "
             "son sha256."),
         "expected_revision": _REVISION,
         "idempotency_key": _IDEM,
         "approval_request_id": _APPROVAL},
        ["project_id", "expected_revision", "idempotency_key"]),
    _spec(
        "yourcut.timeline_analyze",
        "Analyse une timeline : timecode de chaque clip (fps du "
        "projet), informations de clip, espaces vides par piste, "
        "chevauchements sur une même piste, clips audio/vidéo du "
        "même média hors synchronisation, médias absents ou hors "
        "ligne. Avec animation_sample : valeurs d'animation "
        "échantillonnées aux temps demandés (couleur, masque, "
        "lumière, profondeur, procédural, expression, script "
        "déclaratif, particules, physique). Avec production : "
        "modèles de genre, journal/script/prises/meilleures "
        "prises, sync rushes forme d'onde réelle, décodage LTC, "
        "timecode externe et enregistreurs/dérive, conformation "
        "EDL/XML en plan, porte de diffusion go/no-go, catalogue "
        "médias, classification/prévisualisation 360, caméra "
        "virtuelle, métadonnées spatiales. Lecture seule, rien "
        "n'est modifié.",
        SCOPE_READ,
        {"project_id": _PROJECT,
         "timeline_id": _p(_ID, "Timeline à analyser (défaut : la "
                                "première du projet)."),
         "sync_tolerance_ms": _p(
             {"type": "integer", "minimum": 0, "maximum": 5000,
              "default": 40},
             "Décalage audio/vidéo toléré en millisecondes avant "
             "de signaler un clip hors synchronisation."),
         "limit": _p({"type": "integer", "minimum": 1,
                      "maximum": 500, "default": 200},
                     "Nombre maximum de clips détaillés renvoyés."),
         "animation_sample": _p(
             {"type": "object", "additionalProperties": False,
              "required": ["kind", "times_ms"],
              "properties": {
                  "kind": {"type": "string", "enum": [
                      "color", "mask", "light", "depth",
                      "procedural", "expression", "script",
                      "particles", "physics"]},
                  "times_ms": {"type": "array", "minItems": 1,
                               "maxItems": 32},
                  "keyframes": {"type": "array", "minItems": 1,
                                "maxItems": 64},
                  "procedural": {"type": "object"},
                  "expression": {"type": "string",
                                 "minLength": 1, "maxLength": 500},
                  "steps": {"type": "array", "minItems": 1,
                            "maxItems": 8},
                  "particles": {"type": "object"},
                  "physics": {"type": "object"}}},
             "Animation à échantillonner : kind + times_ms (1 à 32 "
             "temps en ms). color/mask/light/depth : keyframes "
             "[{at_ms, value, interpolation}] (couleur #RRGGBB, "
             "masque {cx,cy,radius,feather,opacity,expansion,mode}, "
             "lumière {intensity,color,cone_deg,x,y}, profondeur "
             "{z,focus_z} ou nombre z). procedural : {waveform "
             "sine/noise/bounce/pulse, amplitude, frequency_hz, "
             "seed, offset}. expression : formule sûre en time/t/"
             "frame (sin, cos, clamp, lerp…). script : steps "
             "[{property, expression}] déclaratifs. particles : "
             "{count, seed, gravity, spread, life_ms, origin_x, "
             "origin_y}. physics : {x, y, vx, vy, gravity, "
             "restitution, radius, bounds}. Résultat dans "
             "animation_sample.samples, une valeur par temps."),
         "production": _p(
             {"type": "object"},
             "Requête production (lecture) : {view: all|genre|"
             "shooting_log|script|takes|best_takes|archive|"
             "supports|monitoring_lut|intl_audio|variants|"
             "immersive|catalogue|broadcast_gate|conform|sync, "
             "sync_asset_ids:[asset_id, ...] (sync rushes forme "
             "d'onde réelle), sync_sources:[{asset_id,recorder_id,"
             "source_tc_ms,drift_ppm,duration_ms}] (timecode "
             "externe + enregistreurs), ltc_asset_id + ltc_fps "
             "(décodage LTC réel), conform_format: edl|xml + "
             "conform_text (plan de conformation), "
             "broadcast_gate:{loudness_lufs,true_peak_dbtp,"
             "duration_s}, catalogue_query, immersive_asset_id "
             "(classification 360), camera_at_ms (caméra "
             "virtuelle interpolée), spatial_metadata:true "
             "(XML GSpherical)}. Résultat dans production.")},
        ["project_id"], read_only=True),
    _spec(
        "yourcut.library_list",
        "Bibliothèque YourCut en lecture : voix prédéfinies et "
        "licences des poids (721), scènes animées du catalogue "
        "motion validé (725), packs graphiques du projet (729/730), "
        "rapport licences (731), crédits/attributions (732), "
        "recherche de ressources par nom/type/étiquettes/collections/"
        "auteur/licence (733), aperçu d'une ressource (734, "
        "section=preview + asset_id), favoris et collections (735 ; "
        "écriture via yourcut.media_organize). project_id requis "
        "sauf voices/animated_scenes. Lecture seule.",
        SCOPE_READ,
        {"section": _p(
             {"type": "string",
              "enum": ["voices", "animated_scenes", "graphic_packs",
                       "licences", "credits", "resources", "preview",
                       "favorites"]},
             "Section de la bibliothèque à lister."),
         "project_id": _PROJECT,
         "query": _p({"type": "string", "maxLength": 200},
                     "Recherche partielle sans accents ni casse "
                     "(optionnel)."),
         "asset_id": _ASSET,
         "limit": _p({"type": "integer", "minimum": 1,
                      "maximum": 500, "default": 200},
                     "Nombre maximum d'entrées renvoyées.")},
        ["section"], read_only=True),
]
MEDIA_READ_TOOLS = ("yourcut.timeline_analyze",
                    "yourcut.library_list")
MEDIA_WRITE_TOOLS = ("yourcut.media_organize",)
_BY_NAME = {s["name"]: s for s in MEDIA_ORGANIZE_TOOL_SPECS}
_ORG_FIELDS = ("folder", "collections", "tags", "favorite", "note",
               "rating", "custom_order")


# ---------------------------------------------------------------------------
# Bundle (même découverte que ReadTools, aucun chemin exposé)
# ---------------------------------------------------------------------------

def _bundle(root: Path, project_id: str):
    try:
        return ReadTools(root)._project(project_id)
    except ReadToolError as exc:
        raise MediaToolError(exc.code, exc.message) from exc


def _asset(bundle, asset_id: str) -> dict[str, Any]:
    asset = next((a for a in bundle.section("assets")
                  if a.get("id") == asset_id), None)
    if asset is None:
        raise MediaToolError(
            "asset_not_found", f"Média introuvable : {asset_id}.")
    return asset


def _clean_str_list(value: Any, key: str) -> list[str]:
    if not isinstance(value, list) or len(value) > 50:
        raise MediaToolError(
            "invalid_argument", f"{key} : liste de 50 maximum.")
    out: list[str] = []
    seen: set[str] = set()
    for entry in value:
        if not isinstance(entry, str) or not entry.strip() \
                or len(entry.strip()) > 80:
            raise MediaToolError(
                "invalid_argument",
                f"{key} : chaînes courtes non vides attendues.")
        cleaned = entry.strip()
        if cleaned.casefold() not in seen:
            seen.add(cleaned.casefold())
            out.append(cleaned)
    return out


_PROD_FIELDS = ("production_title", "client", "director",
                "shoot_date", "location", "rights")
_EDIT_STR_FIELDS = ("scene", "shot", "description", "log_note")


def _clean_metadata(value: Any, kind: str) -> dict:
    """Schéma fermé production/éditorial (ids 1142/1144)."""
    if not isinstance(value, dict) or not value:
        raise MediaToolError(
            "invalid_argument",
            f"{kind}_metadata : objet non vide attendu.")
    allowed = _PROD_FIELDS if kind == "production" else \
        _EDIT_STR_FIELDS + ("take", "keywords")
    unknown = sorted(set(value) - set(allowed))
    if unknown:
        raise MediaToolError(
            "invalid_argument",
            f"{kind}_metadata : champ(s) refusé(s) "
            + ", ".join(unknown)
            + f" (autorisés : {', '.join(allowed)}).")
    out: dict[str, Any] = {}
    for key, item in value.items():
        if key == "take":
            if isinstance(item, bool) or not isinstance(item, int) \
                    or not 0 <= item <= 100000:
                raise MediaToolError(
                    "invalid_argument", "take : entier >= 0.")
            out[key] = item
        elif key == "keywords":
            out[key] = _clean_str_list(item, "keywords")
        else:
            if not isinstance(item, str) or len(item) > 500:
                raise MediaToolError(
                    "invalid_argument",
                    f"{key} : texte de 500 maximum.")
            out[key] = item.strip()
    return out


def _validate_hires(bundle, asset: dict, hires_id: Any):
    """Palier hires (1139) : asset existant, vidéo, dimensions
    mesurées >= original ; sinon refus typé, aucun lien inventé."""
    if hires_id is None:
        return None
    if not isinstance(hires_id, str) or not hires_id:
        raise MediaToolError(
            "invalid_argument", "hires_asset_id : id ou null.")
    if hires_id == asset.get("id"):
        raise MediaToolError(
            "hires_invalid",
            "Un média ne peut pas être son propre hires.")
    target = _asset(bundle, hires_id)
    if target.get("kind") != "video" or target.get("audio_only"):
        raise MediaToolError(
            "hires_invalid",
            "Le palier hires doit être un asset vidéo.")
    def _dims(a):
        probe = a.get("probe") if isinstance(a.get("probe"), dict) \
            else {}
        w, h = probe.get("width"), probe.get("height")
        return (w, h) if isinstance(w, (int, float)) \
            and isinstance(h, (int, float)) and w > 0 and h > 0 \
            else None
    orig, hires = _dims(asset), _dims(target)
    if orig is None or hires is None:
        raise MediaToolError(
            "hires_unmeasured",
            "Dimensions non mesurées (probe absent) : lien hires "
            "refusé plutôt que deviné.")
    if hires[0] * hires[1] < orig[0] * orig[1]:
        raise MediaToolError(
            "hires_invalid",
            f"Hires {int(hires[0])}x{int(hires[1])} plus petit que "
            f"l'original {int(orig[0])}x{int(orig[1])} : refusé.")
    return hires_id
_PACK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")


def _validate_pack(bundle, pack: Any) -> dict:
    if not isinstance(pack, dict):
        raise MediaToolError("invalid_argument",
                             "graphic_pack : objet attendu.")
    action, pack_id = pack.get("action"), pack.get("pack_id")
    if action not in ("import", "export") or not isinstance(
            pack_id, str) or not _PACK_ID_RE.match(pack_id):
        raise MediaToolError(
            "invalid_argument",
            "graphic_pack : action import|export et pack_id court "
            "attendus.")
    if action == "export":
        packs = bundle.doc.get("graphic_packs")
        if not any(isinstance(x, dict) and x.get("pack_id") == pack_id
                   for x in packs or []):
            raise MediaToolError(
                "pack_not_found",
                f"Pack graphique introuvable : {pack_id}. "
                "Voir yourcut.library_list section=graphic_packs.")
        return {"action": action, "pack_id": pack_id}
    clean = {"action": action, "pack_id": pack_id}
    for key, max_len in (("name", 120), ("author", 200),
                         ("licence", 200)):
        value = pack.get(key)
        if not isinstance(value, str) or not value.strip() \
                or len(value.strip()) > max_len:
            raise MediaToolError(
                "invalid_argument",
                f"graphic_pack.{key} : texte court requis "
                "(provenance/licence du pack).")
        clean[key] = value.strip()
    for key, max_len in (("version", 32), ("credit", 500)):
        value = pack.get(key)
        if value is not None:
            if not isinstance(value, str) or len(value) > max_len:
                raise MediaToolError(
                    "invalid_argument",
                    f"graphic_pack.{key} : texte court attendu.")
            clean[key] = value.strip() or None
    asset_ids = pack.get("asset_ids")
    if not isinstance(asset_ids, list) or not 1 <= len(asset_ids) <= 100:
        raise MediaToolError(
            "invalid_argument",
            "graphic_pack.asset_ids : 1 à 100 médias du projet.")
    seen = []
    for asset_id in asset_ids:
        if not isinstance(asset_id, str) or asset_id in seen:
            raise MediaToolError(
                "invalid_argument",
                "graphic_pack.asset_ids : identifiants uniques.")
        _asset(bundle, asset_id)  # asset_not_found typé
        seen.append(asset_id)
    clean["asset_ids"] = seen
    return clean


def _validate_organize(root: Path, args: Mapping[str, Any]) -> dict:
    bundle = _bundle(root, str(args["project_id"]))
    revision = bundle.doc.get("revision")
    if args["expected_revision"] != revision:
        raise MediaToolError(
            "revision_conflict",
            f"Révision attendue {args['expected_revision']}, "
            f"révision actuelle {revision} : relis le projet "
            "(yourcut.project_get) puis réessaie.")
    if "graphic_pack" in args:
        if any(k in args for k in _ORG_FIELDS):
            raise MediaToolError(
                "invalid_argument",
                "graphic_pack est exclusif des champs d'organisation.")
        return {"project_id": args["project_id"],
                "expected_revision": args["expected_revision"],
                "graphic_pack": _validate_pack(
                    bundle, args["graphic_pack"])}
    if not args.get("asset_id"):
        raise MediaToolError(
            "invalid_argument",
            "asset_id requis pour organiser un média "
            "(ou graphic_pack pour un pack).")
    asset = _asset(bundle, str(args["asset_id"]))
    changes: dict[str, Any] = {}
    if "folder" in args:
        folder = args["folder"]
        if folder is not None and (not isinstance(folder, str)
                                   or len(folder) > 120):
            raise MediaToolError(
                "invalid_argument", "folder : chaîne courte ou null.")
        changes["folder"] = folder.strip() \
            if isinstance(folder, str) and folder.strip() else None
    for key in ("collections", "tags"):
        if key in args:
            changes[key] = _clean_str_list(args[key], key)
    if "favorite" in args:
        if not isinstance(args["favorite"], bool):
            raise MediaToolError(
                "invalid_argument", "favorite : booléen attendu.")
        changes["favorite"] = args["favorite"]
    if "note" in args:
        if not isinstance(args["note"], str) \
                or len(args["note"]) > 2000:
            raise MediaToolError(
                "invalid_argument", "note : texte de 2000 maximum.")
        changes["note"] = args["note"]
    if "rating" in args:
        rating = args["rating"]
        if isinstance(rating, bool) or not isinstance(rating, int) \
                or not 0 <= rating <= 5:
            raise MediaToolError(
                "invalid_argument", "rating : entier de 0 à 5.")
        changes["rating"] = rating
    if "custom_order" in args:
        order = args["custom_order"]
        if order is not None and (isinstance(order, bool)
                                  or not isinstance(order, int)
                                  or not -1000000 <= order <= 1000000):
            raise MediaToolError(
                "invalid_argument",
                "custom_order : entier borné ou null.")
        changes["custom_order"] = order
    metadata: dict[str, dict] = {}
    for kind in ("production", "editorial"):
        key = f"{kind}_metadata"
        if key in args:
            metadata[kind] = _clean_metadata(args[key], kind)
    hires = _validate_hires(bundle, asset, args["hires_asset_id"]) \
        if "hires_asset_id" in args else ...
    production = None
    if args.get("production") is not None:
        try:
            production = normalize_production_patch(
                args["production"],
                assets=bundle.section("assets"),
                bundle_root=bundle.root)
        except ProductionError as exc:
            raise MediaToolError(exc.code, exc.message_fr) from None
    if not changes and not metadata and hires is ... \
            and production is None:
        raise MediaToolError(
            "invalid_argument",
            "Rien à organiser : donne au moins un de folder, "
            "collections, tags, favorite, note, rating, "
            "custom_order, production_metadata, "
            "editorial_metadata, hires_asset_id, production.")
    clean = {"project_id": args["project_id"],
             "asset_id": args["asset_id"],
             "expected_revision": args["expected_revision"],
             "changes": changes, "metadata": metadata,
             "production": production}
    if hires is not ...:
        clean["hires_asset_id"] = hires
    return clean


# ---------------------------------------------------------------------------
# Lot wave04 : lecture audio (106), nettoyage (112), consolidation
# (113), collecte (114) — actions de media_organize, aucun nouvel outil.
# ---------------------------------------------------------------------------

_WAVE04_ACTIONS = ("audio_playback", "temp_cleanup", "collect",
                   "consolidate")
_MEDIA_ACTIONS = ("share_set", "library_create", "library_add",
                  "library_sync", "volume_create", "volume_assign",
                  "auto_move", "relocalise", "location_history",
                  "qa_correction_apply", "qa_correction_revert",
                  "time_log", "dam_sync", "production_sync",
                  "external_library_sync")
_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
_TEMP_DIRS = ("tmp", "temp", ".tmp", "previews/tmp", "cache/tmp")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _int_arg(args: Mapping[str, Any], key: str, default: int,
             lo: int, hi: int) -> int:
    value = args.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise MediaToolError(
            "invalid_argument", f"{key} : entier de {lo} à {hi}.")
    return value


def _bool_arg(args: Mapping[str, Any], key: str) -> bool:
    value = args.get(key, False)
    if not isinstance(value, bool):
        raise MediaToolError(
            "invalid_argument", f"{key} : booléen attendu.")
    return value


def _confined(bundle, relative: Any) -> Optional[Path]:
    if not isinstance(relative, str) or not relative:
        return None
    raw = bundle.root / relative
    if raw.is_symlink():
        return None
    resolved = bundle.inside(relative)
    if resolved is None or not resolved.is_file():
        return None
    return resolved


def _original(bundle, asset: dict) -> Optional[Path]:
    for relative in asset.get("paths") or []:
        path = _confined(bundle, relative)
        if path is not None:
            return path
    return None


def _playback_source(bundle, asset: dict):
    """(fichier, source_used, raison) : proxy seulement si mode
    proxy + proxy frais et en ligne (même règle qu'asset_probe)."""
    from yourcut.mcp.asset_proxy import _proxy_record, _source_used
    record = _proxy_record(bundle.root, bundle.doc, asset)
    used, reason = _source_used(bundle.doc, record)
    if used == "proxy":
        proxy = asset.get("proxy") or {}
        path = _confined(bundle, proxy.get("path"))
        if path is not None:
            return path, "proxy", None
        return _original(bundle, asset), "original", "proxy_offline"
    return _original(bundle, asset), "original", reason


def _probe_audio(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise MediaToolError(
            "engine_unavailable",
            "ffprobe absent sur l'hôte : lecture audio impossible, "
            "aucune approbation n'est demandée.")
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0",
             "-show_entries",
             "stream=codec_name,sample_rate,channels:"
             "format=duration",
             "-of", "json", str(path)],
            check=True, capture_output=True, text=True, timeout=60)
        data = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise MediaToolError(
            "media_unreadable",
            f"Média illisible par ffprobe : {exc}") from None
    streams = data.get("streams") or []
    if not streams:
        raise MediaToolError(
            "audio_unavailable",
            "Aucune piste audio dans ce média : lecture audio "
            "directe impossible, rien n'est décodé.")
    stream = streams[0]
    try:
        duration_s = float((data.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        duration_s = None
    return {"codec": stream.get("codec_name"),
            "sample_rate": stream.get("sample_rate"),
            "channels": stream.get("channels"),
            "duration_s": duration_s}


def _clips(bundle) -> list[dict]:
    clips = []
    for timeline in bundle.section("timelines"):
        for clip in timeline.get("clips") or []:
            if isinstance(clip, dict) and clip.get("asset"):
                clips.append(clip)
    return clips


def _selection(bundle, action: str,
               exclude_unused: bool) -> list[dict]:
    assets = bundle.section("assets")
    if action == "consolidate" or exclude_unused:
        used = {str(c["asset"]) for c in _clips(bundle)}
        assets = [a for a in assets if str(a.get("id")) in used]
    return sorted(assets, key=lambda a: str(a.get("id")))


def _ext(path: Path) -> str:
    ext = path.suffix.lower()
    return ext if re.match(r"^\.[a-z0-9]{2,5}$", ext) else ".bin"


def _manifest_core(bundle, action: str, label: str,
                   assets: list[dict], include_proxies: bool,
                   handles_ms: int) -> dict:
    """Manifeste déterministe (hors date) : base du contrôle
    anti-écrasement et de la vérification par hash."""
    from yourcut.mcp.asset_proxy import _proxy_record
    entries, seen = [], {}
    for asset in assets:
        source = _original(bundle, asset)
        sha = _sha256(source) if source else None
        proxy_entry = None
        if include_proxies:
            record = _proxy_record(bundle.root, bundle.doc, asset)
            if record and not record["stale"] and record["online"]:
                proxy_entry = {
                    "preset": record["preset"],
                    "sha256": record["sha256"],
                    "stored_as": f"proxies/{record['sha256']}.mp4"}
        if action == "consolidate" and sha in seen:
            seen[sha]["asset_ids"].append(asset.get("id"))
            continue
        entry = {
            "asset_id": asset.get("id"),
            "kind": asset.get("kind"),
            "sha256": sha,
            "size_bytes": source.stat().st_size if source else None,
            "stored_as": f"media/{sha}{_ext(source)}" if source
                         else None,
            "proxy": proxy_entry,
        }
        if action == "consolidate":
            entry["asset_ids"] = [asset.get("id")]
            seen[sha] = entry
        entries.append(entry)
    core = {
        "format": "yourcut.media_manifest", "version": 1,
        "action": action, "label": label,
        "project_id": bundle.project_id,
        "revision": bundle.doc.get("revision"),
        "include_proxies": include_proxies,
        "assets": entries,
        "assets_total": len(assets),
        "files_total": len(entries),
        "bytes_total": sum(e["size_bytes"] or 0 for e in entries),
    }
    if action == "consolidate":
        core["handles_ms"] = handles_ms
        core["clips"] = [{
            "clip_id": c.get("id"), "asset_id": c.get("asset"),
            "source_in_ms": round(
                (c.get("source_in_ticks") or 0)
                / TICKS_PER_SECOND * 1000),
            "source_out_ms": round(
                ((c.get("source_in_ticks") or 0)
                 + (c.get("duration_ticks") or 0))
                / TICKS_PER_SECOND * 1000),
            "handles_ms": handles_ms,
        } for c in sorted(_clips(bundle),
                          key=lambda c: str(c.get("id")))]
        for clip in core["clips"]:
            clip["consolidated_in_ms"] = max(
                0, clip["source_in_ms"] - handles_ms)
            clip["consolidated_out_ms"] = (
                clip["source_out_ms"] + handles_ms)
    return core


def _dest(bundle, action: str, label: str) -> Path:
    folder = "collected" if action == "collect" else "consolidated"
    parent = bundle.root / folder
    if parent.is_symlink() or (parent / label).is_symlink():
        raise MediaToolError(
            "invalid_bundle",
            f"Dossier {folder} du bundle symbolique : refusé.")
    return parent / label


def _check_dest(bundle, action: str, label: str, core: dict) -> bool:
    """True si déjà fait à l'identique ; refus si manifeste autre."""
    manifest = _dest(bundle, action, label) / "manifest.json"
    if not manifest.is_file():
        return False
    try:
        existing = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        existing = None
    if isinstance(existing, dict) and all(
            existing.get(k) == v for k, v in core.items()):
        return True
    raise MediaToolError(
        "label_conflict",
        f"Le dossier {action}/{label} existe déjà avec un autre "
        "contenu : choisir un autre label, rien n'est écrasé.")


def _temp_candidates(bundle, older_than_days: int):
    cutoff = time.time() - older_than_days * 86400
    candidates, kept = [], 0
    roots = [bundle.root / d for d in _TEMP_DIRS]
    files: list[Path] = []
    for root in roots:
        if root.is_dir() and not root.is_symlink():
            files += [p for p in root.rglob("*") if p.is_file()]
    files += [p for p in bundle.root.glob("*.tmp") if p.is_file()]
    for path in sorted(set(files)):
        if path.is_symlink() or path.name == "yourcut.json":
            continue
        try:
            path.resolve().relative_to(bundle.root.resolve())
            stat = path.stat()
        except (OSError, ValueError):
            continue
        if stat.st_mtime <= cutoff:
            candidates.append((path, stat.st_size))
        else:
            kept += 1
    return candidates, kept


def _validate_wave04(root: Path, args: Mapping[str, Any]) -> dict:
    action = args.get("action", "organize")
    bundle = _bundle(root, str(args["project_id"]))
    if args["expected_revision"] != bundle.doc.get("revision"):
        raise MediaToolError(
            "revision_conflict",
            f"Révision attendue {args['expected_revision']}, "
            f"révision actuelle {bundle.doc.get('revision')} : "
            "relis le projet puis réessaie.")
    clean = {"project_id": args["project_id"], "action": action,
             "expected_revision": args["expected_revision"]}
    if action == "audio_playback":
        if not args.get("asset_id"):
            raise MediaToolError(
                "invalid_argument",
                "asset_id requis pour action=audio_playback.")
        asset = _asset(bundle, str(args["asset_id"]))
        if asset.get("kind") not in ("audio", "video"):
            raise MediaToolError(
                "audio_unavailable",
                f"Média de kind {asset.get('kind')!r} : pas de "
                "lecture audio directe.")
        source, _used, _reason = _playback_source(bundle, asset)
        if source is None:
            raise MediaToolError(
                "asset_offline",
                "Média absent du bundle (hors ligne) : lecture "
                "impossible, aucune approbation n'est demandée.")
        probe = _probe_audio(source)
        start_ms = _int_arg(args, "start_ms", 0, 0, 3600000)
        if probe["duration_s"] is not None \
                and start_ms >= probe["duration_s"] * 1000:
            raise MediaToolError(
                "invalid_argument",
                f"start_ms {start_ms} au-delà de la durée du "
                f"média ({round(probe['duration_s'] * 1000)} ms).")
        clean.update({
            "asset_id": args["asset_id"], "start_ms": start_ms,
            "duration_ms": _int_arg(args, "duration_ms", 10000,
                                    100, 60000)})
    elif action == "temp_cleanup":
        clean["older_than_days"] = _int_arg(
            args, "older_than_days", 7, 0, 3650)
    elif action in ("collect", "consolidate"):
        label = args.get("label") or action
        if not isinstance(label, str) or not _LABEL_RE.match(label):
            raise MediaToolError(
                "invalid_argument",
                "label : identifiant court [A-Za-z0-9_.-] requis.")
        exclude_unused = _bool_arg(args, "exclude_unused")
        include_proxies = _bool_arg(args, "include_proxies")
        handles_ms = _int_arg(args, "handles_ms", 1000, 0, 10000)
        assets = _selection(bundle, action, exclude_unused)
        if not assets:
            raise MediaToolError(
                "no_media",
                "Aucun média à " + ("consolider (aucun clip ne "
                "référence de média)." if action == "consolidate"
                else "collecter dans ce projet."))
        for asset in assets:
            source = _original(bundle, asset)
            if source is None:
                raise MediaToolError(
                    "asset_offline",
                    f"Média {asset.get('id')} hors ligne : "
                    f"{action} refusé plutôt que partiel.")
            declared = str(asset.get("sha256") or "").removeprefix(
                "sha256:")
            if declared and _sha256(source) != declared:
                raise MediaToolError(
                    "asset_hash_mismatch",
                    f"Hash du média {asset.get('id')} différent du "
                    "hash déclaré : refusé plutôt que copié.")
        core = _manifest_core(bundle, action, label, assets,
                              include_proxies, handles_ms)
        _check_dest(bundle, action, label, core)
        clean.update({"label": label,
                      "exclude_unused": exclude_unused,
                      "include_proxies": include_proxies,
                      "handles_ms": handles_ms})
    return clean




# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def validate_media(root: Path, name: str,
                   args: Mapping[str, Any]) -> dict:
    """Valide complètement ; retourne les paramètres figés à exécuter."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise MediaToolError("unknown_tool", f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise MediaToolError(
            "invalid_argument",
            f"Paramètre(s) non autorisé(s) pour {name} : "
            + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            raise MediaToolError(
                "invalid_argument",
                f"Paramètre requis manquant pour {name} : {req}")
    if name == "yourcut.media_organize" \
            and args.get("action") in _MEDIA_ACTIONS:
        from yourcut.mcp.production_tools import (
            ProductionToolError, validate_production)
        try:
            return validate_production(Path(root), name, args)
        except ProductionToolError as exc:
            raise MediaToolError(exc.code, exc.message_fr) from None
    if name == "yourcut.media_organize":
        action = args.get("action", "organize")
        if action not in ("organize", *_WAVE04_ACTIONS):
            raise MediaToolError(
                "invalid_argument", f"action inconnue : {action!r}.")
        clean = (_validate_wave04(Path(root), args)
                 if action in _WAVE04_ACTIONS
                 else _validate_organize(Path(root), args))
        clean["idempotency_key"] = args["idempotency_key"]
        return clean
    if name == "yourcut.library_list":
        section = args["section"]
        if section not in ("voices", "animated_scenes") \
                and not args.get("project_id"):
            raise MediaToolError(
                "invalid_argument",
                f"project_id requis pour la section {section}.")
        if section == "preview" and not args.get("asset_id"):
            raise MediaToolError(
                "invalid_argument",
                "asset_id requis pour section=preview.")
        if args.get("project_id"):
            bundle = _bundle(Path(root), str(args["project_id"]))
            if args.get("asset_id"):
                _asset(bundle, str(args["asset_id"]))
        query = args.get("query")
        if query is not None and (not isinstance(query, str)
                                  or len(query) > 200):
            raise MediaToolError("invalid_argument",
                                 "query : texte court attendu.")
        limit = args.get("limit", 200)
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or not 1 <= limit <= 500:
            raise MediaToolError("invalid_argument",
                                 "limit : entier de 1 à 500.")
        return {"section": section,
                "project_id": args.get("project_id"),
                "query": query, "asset_id": args.get("asset_id"),
                "limit": limit}
    # timeline_analyze : validation légère, lecture directe ensuite.
    _bundle(Path(root), str(args["project_id"]))
    tolerance = args.get("sync_tolerance_ms", 40)
    if isinstance(tolerance, bool) or not isinstance(tolerance, int) \
            or not 0 <= tolerance <= 5000:
        raise MediaToolError(
            "invalid_argument",
            "sync_tolerance_ms : entier de 0 à 5000.")
    limit = args.get("limit", 200)
    if isinstance(limit, bool) or not isinstance(limit, int) \
            or not 1 <= limit <= 500:
        raise MediaToolError(
            "invalid_argument", "limit : entier de 1 à 500.")
    clean = {"project_id": args["project_id"],
             "timeline_id": args.get("timeline_id"),
             "sync_tolerance_ms": tolerance, "limit": limit}
    if args.get("animation_sample") is not None:
        clean["animation_sample"] = args["animation_sample"]
    if args.get("production") is not None:
        clean["production"] = args["production"]
    return clean


def _execute_organize(root: Path, params: Mapping[str, Any]) -> dict:
    with _LOCK:
        bundle = _bundle(root, str(params["project_id"]))
        # Re-contrôle à l'exécution : la révision a pu bouger entre
        # la demande d'approbation et l'approbation humaine.
        if params["expected_revision"] != bundle.doc.get("revision"):
            raise MediaToolError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis "
                "(yourcut.project_get) puis réessaie.")
        doc = copy.deepcopy(bundle.doc)
        asset = next((a for a in doc.get("assets") or []
                      if isinstance(a, dict)
                      and a.get("id") == params["asset_id"]), None)
        if asset is None:
            raise MediaToolError(
                "asset_not_found",
                f"Média introuvable : {params['asset_id']}.")
        org = asset_organization(asset)
        org.update(params.get("changes") or {})
        asset["organization"] = org
        meta = asset_metadata(asset)
        for kind, fields in (params.get("metadata") or {}).items():
            for key, value in fields.items():
                if value == "" or value == []:
                    meta[kind].pop(key, None)
                else:
                    meta[kind][key] = value
        asset["metadata"] = meta
        if "hires_asset_id" in params:
            tiers = asset.get("media_tiers") \
                if isinstance(asset.get("media_tiers"), dict) else {}
            if params["hires_asset_id"] is None:
                tiers.pop("hires_asset_id", None)
            else:
                tiers["hires_asset_id"] = params["hires_asset_id"]
            asset["media_tiers"] = tiers
        production = params.get("production")
        if production:
            stored = doc.get("production")
            if not isinstance(stored, dict):
                stored = {}
            stored.update(copy.deepcopy(production))
            doc["production"] = stored
        revision = doc.get("revision")
        new_revision = revision + 1 if isinstance(revision, int) \
            else revision
        doc["revision"] = new_revision
        history = doc.get("history")
        if isinstance(history, dict):
            operations = history.get("operations")
            if not isinstance(operations, list):
                operations = []
                history["operations"] = operations
            operations.append({
                "id": f"op_organize_{params['asset_id'][-12:]}_"
                      f"{new_revision}",
                "revision_after": new_revision,
                "label": f"Organisation média {params['asset_id']} : "
                         + ", ".join(sorted(
                             list(params.get("changes") or {})
                             + (["production"] if params.get(
                                 "production") else []))),
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        _atomic_write_json(bundle.root / "yourcut.json", doc)
        return {"project_id": bundle.project_id,
                "asset_id": params["asset_id"],
                "display_name": asset_display_name(asset),
                "organization": org,
                "metadata": asset["metadata"],
                "media_tiers": asset.get("media_tiers") or {},
                "production": doc.get("production"),
                "revision": new_revision,
                "message_fr": "Média organisé : visible via les "
                              "filtres de yourcut.asset_list "
                              "(metadata_query) et asset_probe."}


def _fps(bundle) -> tuple[float, str]:
    settings = bundle.doc.get("settings") \
        if isinstance(bundle.doc, dict) else None
    fps = settings.get("fps") if isinstance(settings, dict) else None
    if isinstance(fps, dict):
        num, den = fps.get("num"), fps.get("den")
        if isinstance(num, (int, float)) and isinstance(den, (int, float)) \
                and num > 0 and den > 0:
            return num / den, "réglages du projet"
    if isinstance(fps, (int, float)) and fps > 0:
        return float(fps), "réglages du projet"
    return 30.0, "défaut 30 (fps absent des réglages)"


def _timecode(ticks: int, fps: float) -> str:
    total_frames = round(ticks / TICKS_PER_SECOND * fps)
    frames = int(total_frames % round(fps)) if fps >= 1 else 0
    total_seconds = int(total_frames // round(fps)) if fps >= 1 else 0
    hours, rem = divmod(total_seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


def _ticks(value: Any) -> int:
    return int(value) if isinstance(value, (int, float)) \
        and not isinstance(value, bool) and value > 0 else 0


def _analyze(root: Path, params: Mapping[str, Any]) -> dict:
    bundle = _bundle(root, str(params["project_id"]))
    timelines = bundle.section("timelines")
    if not timelines:
        raise MediaToolError(
            "timeline_not_found",
            f"Aucune timeline dans le projet {bundle.project_id}.")
    wanted = params.get("timeline_id")
    timeline = next((t for t in timelines if t.get("id") == wanted),
                    None) if wanted else timelines[0]
    if timeline is None:
        raise MediaToolError(
            "timeline_not_found", f"Timeline introuvable : {wanted}.")
    fps, fps_source = _fps(bundle)
    assets = {str(a.get("id")): a for a in bundle.section("assets")}
    read = ReadTools(root)
    clips = sorted(
        (c for c in timeline.get("clips") or [] if isinstance(c, dict)),
        key=lambda c: (str(c.get("track", "")),
                       _ticks(c.get("start_ticks")),
                       str(c.get("id", ""))))
    infos, issues = [], []
    by_track: dict[str, list[dict]] = {}
    for clip in clips:
        start = _ticks(clip.get("start_ticks"))
        duration = _ticks(clip.get("duration_ticks"))
        end = start + duration
        asset_id = clip.get("asset")
        asset = assets.get(str(asset_id)) if asset_id else None
        online = read._asset_online(bundle, asset) if asset else None
        info = {
            "clip_id": clip.get("id"), "asset_id": asset_id,
            "display_name": asset_display_name(asset) if asset else None,
            "track": clip.get("track"),
            "start_ticks": start, "end_ticks": end,
            "duration_ticks": duration,
            "start_s": start / TICKS_PER_SECOND,
            "end_s": end / TICKS_PER_SECOND,
            "duration_s": duration / TICKS_PER_SECOND,
            "start_timecode": _timecode(start, fps),
            "end_timecode": _timecode(end, fps),
            "asset_online": online,
        }
        infos.append(info)
        by_track.setdefault(str(clip.get("track", "?")), []).append(
            {**info, "_clip": clip})
        if asset_id and asset is None:
            issues.append({"kind": "asset_missing",
                           "clip_id": clip.get("id"),
                           "asset_id": asset_id,
                           "message_fr": "Le clip référence un "
                                         "média absent du projet."})
        elif asset is not None and online is False:
            issues.append({"kind": "asset_offline",
                           "clip_id": clip.get("id"),
                           "asset_id": asset_id,
                           "message_fr": "Média hors ligne : "
                                         "fichier absent du bundle."})
        if duration == 0:
            issues.append({"kind": "clip_empty",
                           "clip_id": clip.get("id"),
                           "message_fr": "Clip de durée nulle."})
    gaps, overlaps = [], []
    for track, track_clips in sorted(by_track.items()):
        ordered = sorted(track_clips,
                         key=lambda c: (c["start_ticks"],
                                        str(c["clip_id"])))
        if ordered and ordered[0]["start_ticks"] > 0:
            gaps.append({
                "track": track, "kind": "leading",
                "from_ticks": 0,
                "to_ticks": ordered[0]["start_ticks"],
                "duration_s": ordered[0]["start_ticks"]
                              / TICKS_PER_SECOND,
                "from_timecode": _timecode(0, fps),
                "to_timecode": ordered[0]["start_timecode"],
                "before_clip_id": ordered[0]["clip_id"]})
        for prev, nxt in zip(ordered, ordered[1:]):
            if nxt["start_ticks"] > prev["end_ticks"]:
                gaps.append({
                    "track": track, "kind": "between",
                    "from_ticks": prev["end_ticks"],
                    "to_ticks": nxt["start_ticks"],
                    "duration_s": (nxt["start_ticks"]
                                   - prev["end_ticks"])
                                  / TICKS_PER_SECOND,
                    "from_timecode": prev["end_timecode"],
                    "to_timecode": nxt["start_timecode"],
                    "after_clip_id": prev["clip_id"],
                    "before_clip_id": nxt["clip_id"]})
            elif nxt["start_ticks"] < prev["end_ticks"]:
                overlaps.append({
                    "track": track,
                    "clip_ids": [prev["clip_id"], nxt["clip_id"]],
                    "overlap_s": (prev["end_ticks"]
                                  - nxt["start_ticks"])
                                 / TICKS_PER_SECOND,
                    "from_timecode": nxt["start_timecode"],
                    "to_timecode": prev["end_timecode"]})
    # Hors synchronisation : même média posé sur une piste vidéo et
    # une piste audio ; alignement = début timeline - point d'entrée
    # source (source_in_ticks/in_ticks si présents, sinon 0). Un
    # écart d'alignement au-delà de la tolérance = désynchronisé.
    def _align(clip: dict) -> int:
        source_in = _ticks(clip.get("source_in_ticks")
                           or clip.get("in_ticks"))
        return _ticks(clip.get("start_ticks")) - source_in

    def _is_audio(clip: dict) -> bool:
        track = str(clip.get("track", "")).upper()
        asset = assets.get(str(clip.get("asset"))) or {}
        return track.startswith("A") or asset.get("kind") == "audio" \
            or asset.get("audio_only") is True

    tolerance_ticks = int(params["sync_tolerance_ms"] / 1000
                          * TICKS_PER_SECOND)
    out_of_sync = []
    by_asset: dict[str, list[dict]] = {}
    for clip in clips:
        if clip.get("asset"):
            by_asset.setdefault(str(clip["asset"]), []).append(clip)
    for asset_id, asset_clips in sorted(by_asset.items()):
        videos = [c for c in asset_clips if not _is_audio(c)]
        audios = [c for c in asset_clips if _is_audio(c)]
        for video in videos:
            for audio in audios:
                offset = _align(audio) - _align(video)
                if abs(offset) > tolerance_ticks:
                    out_of_sync.append({
                        "asset_id": asset_id,
                        "video_clip_id": video.get("id"),
                        "audio_clip_id": audio.get("id"),
                        "offset_ms": round(
                            offset / TICKS_PER_SECOND * 1000, 3),
                        "message_fr": "L'audio du même média est "
                                      "décalé par rapport à la "
                                      "vidéo."})
    duration = max((i["end_ticks"] for i in infos), default=0)
    limit = params["limit"]
    return {
        "project_id": bundle.project_id,
        "revision": bundle.doc.get("revision"),
        "timeline_id": timeline.get("id"),
        "name": timeline.get("name"),
        "fps": fps, "fps_source": fps_source,
        "duration_ticks": duration,
        "duration_s": duration / TICKS_PER_SECOND,
        "duration_timecode": _timecode(duration, fps),
        "tracks": [{"track": t, "clips": len(c)}
                   for t, c in sorted(by_track.items())],
        "clips": infos[:limit],
        "clips_total": len(infos),
        "clips_truncated": len(infos) > limit,
        "gaps": gaps, "overlaps": overlaps,
        "out_of_sync": out_of_sync,
        "sync_definition_fr": "Même média en vidéo et en audio : "
                              "écart d'alignement (début - point "
                              "d'entrée source) au-delà de "
                              f"{params['sync_tolerance_ms']} ms.",
        "issues": issues,
        **({"animation_sample": _sample_or_refuse(
            params["animation_sample"])}
           if params.get("animation_sample") else {}),
        **({"production": _production_or_refuse(
            bundle, params["production"], clips, issues,
            duration / TICKS_PER_SECOND, fps)}
           if params.get("production") else {}),
        "summary_fr": (
            f"{len(infos)} clip(s), {len(gaps)} espace(s) vide(s), "
            f"{len(overlaps)} chevauchement(s), "
            f"{len(out_of_sync)} hors synchronisation, "
            f"{len(issues)} problème(s) de média."),
    }


def _copy_verified(source: Path, dest: Path, sha: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        raise MediaToolError(
            "invalid_bundle", "Destination symbolique : refusée.")
    if dest.is_file():
        if _sha256(dest) != sha:
            raise MediaToolError(
                "asset_hash_mismatch",
                "Fichier déjà présent avec un autre hash : "
                "refusé plutôt qu'écrasé.")
        return
    fd, tmp_name = tempfile.mkstemp(
        dir=str(dest.parent), prefix=".copy-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as out, source.open("rb") as inp:
            shutil.copyfileobj(inp, out, length=1 << 20)
            out.flush()
            os.fsync(out.fileno())
        if _sha256(Path(tmp_name)) != sha:
            raise MediaToolError(
                "asset_hash_mismatch",
                "Copie altérée (hash différent) : refusée.")
        try:
            os.link(tmp_name, dest)
        except FileExistsError:
            if _sha256(dest) != sha:
                raise MediaToolError(
                    "asset_hash_mismatch",
                    "Destination apparue avec un autre hash : "
                    "refusée.") from None
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass


def _execute_playback(bundle, params: Mapping[str, Any]) -> dict:
    asset = _asset(bundle, str(params["asset_id"]))
    source, used, reason = _playback_source(bundle, asset)
    if source is None:
        raise MediaToolError(
            "asset_offline", "Média hors ligne : lecture impossible.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise MediaToolError(
            "engine_unavailable", "ffmpeg absent sur l'hôte.")
    out_dir = bundle.root / "previews" / "playback"
    if out_dir.is_symlink() or out_dir.parent.is_symlink():
        raise MediaToolError(
            "invalid_bundle", "Dossier previews symbolique : refusé.")
    out_dir.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(out_dir), prefix=".playback-", suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(
            [ffmpeg, "-v", "error", "-nostdin", "-y",
             "-ss", f"{params['start_ms'] / 1000:.3f}",
             "-i", str(source),
             "-t", f"{params['duration_ms'] / 1000:.3f}",
             "-vn", "-ac", "2", "-ar", "48000",
             "-c:a", "pcm_s16le", tmp_name],
            check=True, capture_output=True, text=True, timeout=180)
        with wave.open(tmp_name, "rb") as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
            channels, width = wav.getnchannels(), wav.getsampwidth()
            raw = wav.readframes(frames)
        if frames == 0 or width != 2:
            raise MediaToolError(
                "audio_unavailable",
                "Segment décodé vide : rien à jouer.")
        samples = array.array("h")
        samples.frombytes(raw[:len(raw) - len(raw) % 2])
        peak = max((abs(s) for s in samples), default=0)
        rms = math.sqrt(
            sum(s * s for s in samples) / len(samples)) if samples \
            else 0.0
        playback_id = _sha256(Path(tmp_name))
        _copy_verified(Path(tmp_name),
                       out_dir / f"{playback_id}.wav", playback_id)
    except subprocess.SubprocessError as exc:
        raise MediaToolError(
            "engine_failed",
            f"Décodage audio échoué : {exc}") from None
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return {
        "project_id": bundle.project_id, "action": "audio_playback",
        "asset_id": params["asset_id"],
        "revision": bundle.doc.get("revision"),
        "playback_id": playback_id, "format": "wav",
        "codec": "pcm_s16le", "sample_rate": rate,
        "channels": channels,
        "duration_ms": round(frames / rate * 1000),
        "start_ms": params["start_ms"],
        "requested_duration_ms": params["duration_ms"],
        "size_bytes": (out_dir / f"{playback_id}.wav").stat().st_size,
        "sha256": playback_id,
        "source_used": used, "source_fallback_reason": reason,
        "export_toujours_original": True,
        "peak_dbfs": round(20 * math.log10(peak / 32768), 2)
                     if peak else None,
        "rms_dbfs": round(20 * math.log10(rms / 32768), 2)
                    if rms else None,
        "bundle_storage": "previews/playback/<playback_id>.wav",
        "message_fr": "Segment audio décodé et prêt à jouer par "
                      "l'interface (WAV PCM dans le bundle) ; "
                      "source " + used + ".",
    }


def _execute_cleanup(bundle, params: Mapping[str, Any]) -> dict:
    candidates, kept = _temp_candidates(
        bundle, params["older_than_days"])
    deleted, freed = 0, 0
    for path, size in candidates:
        # Re-contrôle juste avant suppression : confiné, pas symlink.
        if path.is_symlink() or not path.is_file():
            continue
        try:
            path.resolve().relative_to(bundle.root.resolve())
        except (OSError, ValueError):
            continue
        path.unlink()
        deleted += 1
        freed += size
    for rel in _TEMP_DIRS:
        folder = bundle.root / rel
        if folder.is_dir() and not folder.is_symlink():
            for sub in sorted(
                    (p for p in folder.rglob("*") if p.is_dir()),
                    key=lambda p: len(p.parts), reverse=True):
                try:
                    sub.rmdir()
                except OSError:
                    pass
            try:
                folder.rmdir()
            except OSError:
                pass
    return {
        "project_id": bundle.project_id, "action": "temp_cleanup",
        "revision": bundle.doc.get("revision"),
        "older_than_days": params["older_than_days"],
        "deleted_files": deleted, "bytes_freed": freed,
        "kept_recent_files": kept,
        "scope_fr": "Temporaires confinés du bundle seulement "
                    "(tmp/temp/.tmp, previews/tmp, cache/tmp, "
                    "*.tmp racine) ; media/, proxies/ et "
                    "yourcut.json jamais touchés.",
        "message_fr": f"{deleted} fichier(s) temporaire(s) "
                      f"supprimé(s), {freed} octet(s) libéré(s).",
    }


def _execute_collect(bundle, params: Mapping[str, Any]) -> dict:
    action, label = params["action"], params["label"]
    assets = _selection(bundle, action, params["exclude_unused"])
    core = _manifest_core(bundle, action, label, assets,
                          params["include_proxies"],
                          params["handles_ms"])
    already = _check_dest(bundle, action, label, core)
    dest = _dest(bundle, action, label)
    if not already:
        by_id = {str(a.get("id")): a for a in assets}
        for entry in core["assets"]:
            asset = by_id[str(entry["asset_id"])]
            _copy_verified(_original(bundle, asset),
                           dest / entry["stored_as"], entry["sha256"])
            if entry["proxy"]:
                proxy_path = _confined(
                    bundle, (asset.get("proxy") or {}).get("path"))
                _copy_verified(proxy_path,
                               dest / entry["proxy"]["stored_as"],
                               entry["proxy"]["sha256"])
        manifest = {**core, "created_at": datetime.now(
            timezone.utc).isoformat()}
        dest.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(dest / "manifest.json", manifest)
    manifest_sha = _sha256(dest / "manifest.json")
    # Vérification finale : chaque fichier du manifeste re-hashé.
    for entry in core["assets"]:
        if _sha256(dest / entry["stored_as"]) != entry["sha256"]:
            raise MediaToolError(
                "asset_hash_mismatch",
                "Vérification du manifeste échouée après copie.")
        if entry["proxy"] and _sha256(
                dest / entry["proxy"]["stored_as"]) \
                != entry["proxy"]["sha256"]:
            raise MediaToolError(
                "asset_hash_mismatch",
                "Vérification proxy du manifeste échouée.")
    return {
        "project_id": bundle.project_id, "action": action,
        "label": label, "revision": bundle.doc.get("revision"),
        "already_done": already,
        "assets_total": core["assets_total"],
        "files_total": core["files_total"],
        "bytes_total": core["bytes_total"],
        "proxies_copied": sum(1 for e in core["assets"]
                              if e["proxy"]),
        "manifest_sha256": manifest_sha,
        "manifest_verified": True,
        "assets": core["assets"],
        **({"clips": core["clips"],
            "handles_ms": core["handles_ms"]}
           if action == "consolidate" else {}),
        "bundle_storage": (
            "collected/<label>/manifest.json" if action == "collect"
            else "consolidated/<label>/manifest.json"),
        "limites_fr": (
            "Fichiers entiers copiés (handles consignés au "
            "manifeste, aucun trim ni transcode) ; les chemins du "
            "projet ne sont pas réécrits."
            if action == "consolidate" else
            "Copie dans le bundle géré serveur ; les chemins du "
            "projet ne sont pas réécrits."),
        "message_fr": (
            f"{core['assets_total']} média(s), "
            f"{core['files_total']} fichier(s) vérifié(s) par hash "
            f"dans le manifeste {action}/{label}."),
    }


def _execute_wave04(root: Path, params: Mapping[str, Any]) -> dict:
    with _LOCK:
        bundle = _bundle(root, str(params["project_id"]))
        if params["expected_revision"] != bundle.doc.get("revision"):
            raise MediaToolError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis "
                "(yourcut.project_get) puis réessaie.")
        if params["action"] == "audio_playback":
            return _execute_playback(bundle, params)
        if params["action"] == "temp_cleanup":
            return _execute_cleanup(bundle, params)
        return _execute_collect(bundle, params)


# ---------------------------------------------------------------------------
# Bibliothèque (721,725,729-735) : library_list + packs graphiques
# ---------------------------------------------------------------------------

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _asset_file(bundle, asset) -> Path | None:
    for relative in asset.get("paths") or []:
        path = bundle.inside(relative)
        if path is not None and path.is_file() \
                and not path.is_symlink():
            return path
    return None


def _pack_items(bundle, pack) -> list[dict]:
    items = []
    for asset_id in pack.get("asset_ids") or []:
        asset = _asset(bundle, asset_id)
        path = _asset_file(bundle, asset)
        items.append({
            "asset_id": asset_id,
            "display_name": asset_display_name(asset),
            "kind": asset.get("kind"),
            "online": path is not None,
            "size_bytes": path.stat().st_size if path else None,
            "sha256": _sha256_file(path) if path
                      else asset.get("sha256"),
            "rights": asset.get("rights")
                      if isinstance(asset.get("rights"), dict)
                      else None,
            "_path": path,
        })
    return items


def _bump(doc, label: str):
    revision = doc.get("revision")
    new_revision = revision + 1 if isinstance(revision, int) \
        else revision
    doc["revision"] = new_revision
    history = doc.get("history")
    if isinstance(history, dict):
        operations = history.get("operations")
        if not isinstance(operations, list):
            operations = []
            history["operations"] = operations
        operations.append({
            "id": f"op_library_{new_revision}",
            "revision_after": new_revision, "label": label,
            "created_at": datetime.now(timezone.utc).isoformat()})
    return new_revision


def _execute_pack(root: Path, params: Mapping[str, Any]) -> dict:
    with _LOCK:
        bundle = _bundle(root, str(params["project_id"]))
        if params["expected_revision"] != bundle.doc.get("revision"):
            raise MediaToolError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis "
                "(yourcut.project_get) puis réessaie.")
        pack = dict(params["graphic_pack"])
        doc = copy.deepcopy(bundle.doc)
        packs = doc.get("graphic_packs")
        if not isinstance(packs, list):
            packs = []
            doc["graphic_packs"] = packs
        if pack["action"] == "import":
            items = [{k: v for k, v in item.items() if k != "_path"}
                     for item in _pack_items(bundle, pack)]
            record = {**pack, "items": items,
                      "imported_at": datetime.now(
                          timezone.utc).isoformat()}
            record.pop("action", None)
            manifest = {"schema": "yourcut.graphic-pack/1", **record}
            pack_dir = bundle.root / "library" / "graphic-packs"
            pack_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write_json(
                pack_dir / f"{pack['pack_id']}.json", manifest)
            packs[:] = [x for x in packs if not (
                isinstance(x, dict)
                and x.get("pack_id") == pack["pack_id"])] + [record]
            new_revision = _bump(
                doc, f"Import pack graphique {pack['pack_id']}")
            _atomic_write_json(bundle.root / "yourcut.json", doc)
            return {"project_id": bundle.project_id,
                    "graphic_pack": record, "revision": new_revision,
                    "message_fr": "Pack graphique importé et persisté "
                                  "au bundle ; visible via "
                                  "yourcut.library_list "
                                  "section=graphic_packs."}
        # export : zip déterministe manifeste + fichiers confinés
        record = next((x for x in packs if isinstance(x, dict)
                       and x.get("pack_id") == pack["pack_id"]), None)
        if record is None:
            raise MediaToolError(
                "pack_not_found",
                f"Pack graphique introuvable : {pack['pack_id']}.")
        items = _pack_items(bundle, record)
        missing = [i["asset_id"] for i in items if not i["online"]]
        if missing:
            raise MediaToolError(
                "pack_item_offline",
                "Export refusé, fichier(s) absent(s) du bundle : "
                + ", ".join(missing))
        export_dir = bundle.root / "exports" / "graphic-packs"
        export_dir.mkdir(parents=True, exist_ok=True)
        produced = export_dir / f"{pack['pack_id']}.zip"
        tmp = produced.with_suffix(".zip.tmp")
        manifest = {"schema": "yourcut.graphic-pack/1",
                    **{k: v for k, v in record.items()},
                    "items": [{k: v for k, v in i.items()
                               if k != "_path"} for i in items]}
        stamp = zipfile.ZipInfo("x", date_time=(1980, 1, 1, 0, 0, 0))
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as archive:
            info = zipfile.ZipInfo("manifest.json",
                                   date_time=stamp.date_time)
            archive.writestr(info, json.dumps(
                manifest, ensure_ascii=False, indent=2,
                sort_keys=True))
            for item in items:
                suffix = item["_path"].suffix.lower()[:10]
                info = zipfile.ZipInfo(
                    f"files/{item['asset_id']}{suffix}",
                    date_time=stamp.date_time)
                archive.writestr(info, item["_path"].read_bytes())
        tmp.replace(produced)
        export = {"file_name": produced.name,
                  "sha256": _sha256_file(produced),
                  "size_bytes": produced.stat().st_size,
                  "items": len(items),
                  "exported_at": datetime.now(
                      timezone.utc).isoformat()}
        record["last_export"] = export
        new_revision = _bump(
            doc, f"Export pack graphique {pack['pack_id']}")
        _atomic_write_json(bundle.root / "yourcut.json", doc)
        return {"project_id": bundle.project_id,
                "pack_id": pack["pack_id"], "export": export,
                "revision": new_revision,
                "message_fr": "Pack graphique exporté dans le bundle "
                              "(zip manifeste + fichiers, sha256 "
                              "ci-dessus) ; réimportable via "
                              "graphic_pack action=import."}


def _production_or_refuse(bundle, query, clips, issues,
                          duration_s, fps) -> dict:
    assets = bundle.section("assets")

    def asset_path(asset_id):
        asset = next((a for a in assets
                      if str(a.get("id")) == str(asset_id)), None)
        if asset is None:
            return None
        for rel in asset.get("paths") or []:
            candidate = bundle.root / str(rel)
            try:
                candidate.resolve().relative_to(
                    bundle.root.resolve())
            except ValueError:
                continue
            if candidate.is_file() and not candidate.is_symlink():
                return candidate
        return None

    try:
        return production_view(
            doc=bundle.doc, query=query, assets=assets,
            timeline_clips=clips, issues=issues,
            duration_s=duration_s, fps=fps, asset_path=asset_path)
    except ProductionError as exc:
        raise MediaToolError(exc.code, exc.message_fr) from None


def _sample_or_refuse(clean: Mapping[str, Any]) -> dict:
    try:
        return sample_animation(validate_animation_sample(clean))
    except AnimationSampleError as exc:
        raise MediaToolError(exc.code, exc.message_fr) from None


def _match(query, *values) -> bool:
    if not query:
        return True
    needle = _fold(query)
    return any(needle in _fold(str(v)) for v in values if v)


def _library(root: Path, params: Mapping[str, Any]) -> dict:
    section, query, limit = (params["section"], params.get("query"),
                             params["limit"])
    if section == "voices":
        from yourcut.engines.voice.catalog import (
            KOKORO_VOICES, MODEL_SPECS)
        voices = [{"voice_id": v.voice_id, "language": v.language,
                   "label": v.label, "engine": "kokoro",
                   "weights_bundled": False,
                   "synthesis_tool": "yourcut.voice_synthesize"}
                  for v in KOKORO_VOICES.values()
                  if _match(query, v.voice_id, v.language, v.label)]
        return {"section": section, "voices": voices[:limit],
                "total": len(voices),
                "models": [{"engine": str(spec.engine),
                            "weights_bundled": spec.weights_bundled,
                            "expected_files": list(
                                spec.expected_files),
                            "licence_note": spec.licence_note}
                           for spec in MODEL_SPECS.values()],
                "note_fr": "Poids jamais embarqués ni téléchargés : "
                           "fournis par l'hôte sous licence amont."}
    if section == "animated_scenes":
        from yourcut.templates.catalogue import (
            CatalogueError, build_catalogue)
        try:
            catalogue = build_catalogue()
        except CatalogueError as exc:
            raise MediaToolError("catalogue_unavailable",
                                 str(exc)) from None
        scenes = [{"id": t["id"], "kind": "animated_scene",
                   "name_fr": t["name_fr"], "category": t["category"],
                   "description_fr": t["description_fr"],
                   "version": t["version"],
                   "duration_s_default": t["duration_s_default"],
                   "formats": [f["id"] for f in t["formats"]],
                   "props": [p["name"] for p in t["props"]],
                   "preview": {"elements": len(
                       (t.get("preview") or {}).get(
                           "elements") or [])},
                   "render_tool": "yourcut.template_render_create"}
                  for t in catalogue["templates"]
                  if _match(query, t["id"], t["name_fr"],
                            t["category"])]
        return {"section": section, "animated_scenes": scenes[:limit],
                "total": len(scenes), "source": catalogue["schema"]}
    bundle = _bundle(root, str(params["project_id"]))
    assets = bundle.section("assets")
    if section == "graphic_packs":
        packs = [x for x in bundle.doc.get("graphic_packs") or []
                 if isinstance(x, dict)
                 and _match(query, x.get("pack_id"), x.get("name"),
                            x.get("author"), x.get("licence"))]
        return {"section": section, "project_id": bundle.project_id,
                "graphic_packs": packs[:limit], "total": len(packs)}
    if section in ("licences", "credits"):
        from yourcut.core.rights import credits_block, proof_export
        proof = proof_export(bundle.project_id, assets)
        if section == "credits":
            return {"section": section,
                    "project_id": bundle.project_id,
                    "credits_block": credits_block(assets),
                    "attributions": [
                        {"asset_id": a["asset_id"],
                         "credit": a["credit"],
                         "author": a["author"],
                         "licence": a["licence"]}
                        for a in proof["assets"] if a["credit"]
                        or a["attribution_required"]][:limit]}
        entries = [a for a in proof["assets"]
                   if _match(query, a["asset_id"], a["licence"],
                             a["author"], a["source"])]
        return {"section": section, "project_id": bundle.project_id,
                "licences": entries[:limit], "total": len(entries),
                "proof_complete": sum(
                    1 for a in entries if a["proof_complete"]),
                "proof_incomplete": sum(
                    1 for a in entries if not a["proof_complete"])}
    if section == "preview":
        asset = _asset(bundle, str(params["asset_id"]))
        path = _asset_file(bundle, asset)
        stored = None
        previews_dir = bundle.inside("previews")
        if previews_dir is not None and previews_dir.is_dir():
            for candidate in sorted(previews_dir.iterdir()):
                if candidate.is_file() \
                        and not candidate.is_symlink() \
                        and str(asset.get("id")) in candidate.stem:
                    stored = candidate
                    break
        preview = None
        if stored is not None:
            preview = {"source": "stored_preview",
                       "file_name": stored.name,
                       "sha256": _sha256_file(stored),
                       "size_bytes": stored.stat().st_size}
        elif path is not None and asset.get("kind") == "image":
            preview = {"source": "asset_image",
                       "file_name": path.name,
                       "sha256": _sha256_file(path),
                       "size_bytes": path.stat().st_size}
        return {"section": section, "project_id": bundle.project_id,
                "asset_id": asset.get("id"),
                "display_name": asset_display_name(asset),
                "kind": asset.get("kind"), "online": path is not None,
                "probe": asset.get("probe")
                         if isinstance(asset.get("probe"), dict)
                         else None,
                "preview": preview,
                "preview_available": preview is not None,
                "note_fr": None if preview else
                "Aucun aperçu stocké ni image directe : la lecture "
                "ne rend pas d'image (voir yourcut.preview_frame "
                "pour la timeline)."}
    # resources (733) / favorites (735)
    items, collections = [], {}
    for asset in assets:
        org = asset_organization(asset)
        rights = asset.get("rights") \
            if isinstance(asset.get("rights"), dict) else {}
        for name in org["collections"]:
            collections.setdefault(name, []).append(asset.get("id"))
        if section == "favorites" and not (
                org["favorite"] or org["collections"]):
            continue
        if not _match(query, asset.get("id"),
                      asset_display_name(asset), asset.get("kind"),
                      org["folder"], org["note"],
                      " ".join(org["tags"]),
                      " ".join(org["collections"]),
                      rights.get("author"), rights.get("licence"),
                      rights.get("credit")):
            continue
        items.append({
            "asset_id": asset.get("id"),
            "display_name": asset_display_name(asset),
            "kind": asset.get("kind"),
            "online": _asset_file(bundle, asset) is not None,
            "organization": org,
            "author": rights.get("author"),
            "licence": rights.get("licence")})
    result = {"section": section, "project_id": bundle.project_id,
              "resources": items[:limit], "total": len(items)}
    if section == "favorites":
        result["collections"] = [
            {"name": name, "asset_ids": ids}
            for name, ids in sorted(collections.items())]
        result["note_fr"] = ("Écriture favoris/collections via "
                             "yourcut.media_organize (approuvée).")
    return result


def call_media(root: Path, name: str,
               params: Mapping[str, Any]) -> dict:
    if name == "yourcut.media_organize" \
            and params.get("action") in _MEDIA_ACTIONS:
        from yourcut.mcp.production_tools import (
            ProductionToolError, call_production)
        try:
            return call_production(Path(root), name, params)
        except ProductionToolError as exc:
            raise MediaToolError(exc.code, exc.message_fr) from None
    if name == "yourcut.media_organize":
        if params.get("action") in _WAVE04_ACTIONS:
            return _execute_wave04(Path(root), params)
        if "graphic_pack" in params:
            return _execute_pack(Path(root), params)
        return _execute_organize(Path(root), params)
    if name == "yourcut.timeline_analyze":
        return _analyze(Path(root), params)
    if name == "yourcut.library_list":
        return _library(Path(root), params)
    raise MediaToolError("unknown_tool", f"Outil inconnu : {name}")
