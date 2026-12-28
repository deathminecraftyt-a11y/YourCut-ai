"""Lot 39 vague max50 (2026-12-27) — stockage/production, aucun nouvel outil.

IDs a_creer prouvés par appels MCP réels sur des outils existants
étendus (jamais un nouvel outil, jamais d'envoi externe) :

- Médias/stockage : 1201 partagés, 1202 bibliothèques centralisées,
  1203 volumes, 1204 déplacement automatique, 1205 relocalisation,
  1206 archivage, 1216 historique de localisation, 1217 sync
  bibliothèques — via ``yourcut.media_organize`` (action=…),
  ``yourcut.project_snapshot`` (destination=archive),
  ``yourcut.asset_list`` (filtres shared_with/library_id/volume_id).
- 1254 corrections automatiques réversibles (media_organize
  action=qa_correction_apply/revert, avant/après persistés).
- Production : 1262 idées, 1263 scripts, 1264 storyboards,
  1267 personnages, 1268 lieux, 1269 ressources, 1270 tâches,
  1271 checklist, 1283 coûts, 1284 crédits IA — via
  ``yourcut.comment_create/list/update`` (kind + fields typés) ;
  1273 workflows, 1275 intros, 1277 transitions, 1278 animations
  réutilisables — via ``yourcut.template_unified_list/apply/
  montage_create`` ; 1274 réutilisation de projets, 1289 séries,
  1290 duplication + remplacement médias — via
  ``yourcut.project_create`` étendu.
- 1281 temps de montage (media_organize action=time_log),
  1282 estimation temps de rendu calibrée mesurée
  (``yourcut.render_estimate_time`` calibrate=true, benchmark
  ffmpeg local borné).
- Intégrations locales sans réseau : 1292 Illustrator
  (``asset_import`` bridge=illustrator, SVG éditable pdftocairo),
  1295 Media Encoder (``render_batch_create``
  encoder=media_encoder, file d'attente dossier surveillé),
  1298 Pro Tools / 1299 Logic Pro (``audio_bounce_create``
  handoff_target=…, stems WAV + manifeste), 1301 Cinema 4D /
  1302 Unreal / 1311 gestion de projet / 1313 DAM / 1314
  production (``export_interchange`` format=… package d'échange
  local + sync bidirectionnelle confinée media_organize
  action=dam_sync/production_sync), 1318 sync bibliothèque
  externe (dossier configuré par l'hôte, aucun réseau),
  1320 marketplace templates (``marketplace_item_list``
  type=modele + installation via ``template_montage_create``
  marketplace_item_id), 1323 Lottie dans la timeline
  (``lottie_import`` timeline_render=true, renderer local
  formes/solides + clip timeline + WebM ffmpeg).

Limites honnêtes : aucun compte/cloud/réseau ; volumes et
bibliothèques sont des dossiers locaux confinés sous la racine
configurée par l'hôte (ou la racine des bundles), le média déplacé
vers un volume garde un lien/cache dans le bundle pour le rendu ;
les packages Cinema4D/Unreal/Pro Tools/Logic/Media Encoder sont
des packages d'échange locaux (manifeste + médias/stems/file),
pas les formats propriétaires natifs ni un envoi vers ces apps ;
le renderer Lottie couvre calques solides/formes et transforms
animés, pas expressions/masques/images/texte vectoriel.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import math
import os
import re
import secrets
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.core.read_tools import TICKS_PER_SECOND
from yourcut.mcp.registry_tools import CanonicalToolError, _find_bundle

__all__ = ["ProductionToolError", "is_lot39_call",
           "validate_production", "call_production",
           "PRODUCTION_KINDS", "MEDIA_ACTIONS", "WORKFLOWS",
           "REUSE_TEMPLATES"]

_LOCK = threading.Lock()
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_\-]{0,63}$")
_SHA_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$")
_MEDIA_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".mp3", ".wav",
               ".flac", ".ogg", ".m4a", ".png", ".jpg", ".jpeg",
               ".gif", ".webp"}
_EXT_KIND = {".mp4": "video", ".mov": "video", ".webm": "video",
             ".mkv": "video", ".mp3": "audio", ".wav": "audio",
             ".flac": "audio", ".ogg": "audio", ".m4a": "audio",
             ".png": "image", ".jpg": "image", ".jpeg": "image",
             ".gif": "image", ".webp": "image"}

PRODUCTION_KINDS = ("idea", "script", "storyboard", "character",
                    "location", "resource", "task", "checklist",
                    "cost", "ai_credit")
MEDIA_ACTIONS = ("share_set", "library_create", "library_add",
                 "library_sync", "volume_create", "volume_assign",
                 "auto_move", "relocalise", "location_history",
                 "qa_correction_apply", "qa_correction_revert",
                 "time_log", "dam_sync", "production_sync",
                 "external_library_sync",
                 # wave3-lot19 1311/1312 : syncs locales confinées
                 # gestion de projet / collaboration, aucun réseau.
                 "project_mgmt_sync", "collab_sync",
                 # wave5 archives 1207-1224 + AAF 1136
                 "archive_open", "archive_restore",
                 "archive_compress", "media_lifecycle",
                 "libraries_manage", "backup_incremental",
                 "backup_differential",
                 "backup_restore_selective", "project_migrate",
                 "project_transfer", "collect_dependencies",
                 "aaf_conform",
                 # wave6 INTEGRATIONS2 : adaptateurs locaux
                 # JSON/CSV + dossier synchronisé confiné.
                 "voice_provider_package",
                 "publish_service_package", "publish_automation",
                 "cloud_folder_sync")
HANDOFF_FORMATS = ("cinema4d", "unreal", "project_mgmt", "dam",
                   "production",
                   # wave2-z08 : fallback local honnête
                   # 1145/1146/1300, jamais conforme cinéma
                   # ni Blender (voir wave2_z08.py).
                   "dcp_local", "imf_local", "blender_local",
                   # wave2-z15 1293 : pont local After Effects.
                   "after_effects",
                   # wave6 HANDOFF 1294-1299 : paquets d'échange
                   # formats ouverts relus/validés (handoff_wave6),
                   # cinema4d/unreal 1301/1302 enrichis idem.
                   "audition", "media_encoder", "fusion",
                   "fairlight", "pro_tools", "logic_pro")
REUSE_KINDS = ("intro", "outro", "transition", "animation",
               "workflow")

WORKFLOWS = [
    {"id": "wf-short-quotidien", "name": "Workflow short quotidien",
     "kind": "workflow", "mode": "capcut",
     "steps": [
         {"title": "Idée + accroche", "mode": "capcut",
          "duration": 2, "task": "Valider l'accroche en 2 s"},
         {"title": "Tournage / rushs", "mode": "montage",
          "duration": 5, "task": "Importer les rushs"},
         {"title": "Sous-titres karaoké", "mode": "capcut",
          "duration": 5, "task": "Relire les cues"},
         {"title": "Export 9:16", "mode": "montage",
          "duration": 1, "task": "QA avant publication"}]},
    {"id": "wf-tutoriel-long", "name": "Workflow tutoriel long",
     "kind": "workflow", "mode": "montage",
     "steps": [
         {"title": "Script", "mode": "montage", "duration": 3,
          "task": "Script relu"},
         {"title": "Storyboard", "mode": "animation",
          "duration": 4, "task": "Plans validés"},
         {"title": "Montage chapitres", "mode": "montage",
          "duration": 30, "task": "Chapitres posés"},
         {"title": "Mixage voix/musique", "mode": "sound",
          "duration": 10, "task": "LUFS vérifié"},
         {"title": "Export + miniature", "mode": "photo",
          "duration": 4, "task": "Miniature lisible"}]},
    {"id": "wf-podcast-video", "name": "Workflow podcast vidéo",
     "kind": "workflow", "mode": "sound",
     "steps": [
         {"title": "Enregistrement", "mode": "sound",
          "duration": 60, "task": "Niveaux vérifiés"},
         {"title": "Multicam", "mode": "montage", "duration": 60,
          "task": "Angles synchronisés"},
         {"title": "Extraits shorts", "mode": "capcut",
          "duration": 5, "task": "3 extraits choisis"}]},
]

REUSE_TEMPLATES = [
    {"id": "reuse-intro-royale", "kind": "intro", "mode": "montage",
     "name": "Intro royale réutilisable", "text": "Nouvelle vidéo",
     "duration": 3, "params": {"transition": "fondu",
                               "color": "#1d4ed8"}},
    {"id": "reuse-intro-short", "kind": "intro", "mode": "capcut",
     "name": "Intro short accroche", "text": "Attends la fin…",
     "duration": 2, "params": {"ratio": "9:16",
                               "captionStyle": "karaoke"}},
    {"id": "reuse-outro-abonne", "kind": "outro", "mode": "capcut",
     "name": "Outro abonnement", "text": "Abonne-toi !",
     "duration": 3, "params": {"transition": "fondu",
                               "ratio": "9:16"}},
    {"id": "reuse-transition-fondu", "kind": "transition",
     "mode": "montage", "name": "Transition fondu 12 images",
     "text": "", "duration": 0.5,
     "params": {"transition": "fondu", "transition_frames": 12}},
    {"id": "reuse-transition-zoom", "kind": "transition",
     "mode": "motion", "name": "Transition zoom élastique",
     "text": "", "duration": 0.6,
     "params": {"transition": "zoom", "easing": "elastic"}},
    {"id": "reuse-animation-logo", "kind": "animation",
     "mode": "motion", "name": "Animation logo pop",
     "text": "YourCut", "duration": 2.5,
     "params": {"effect": "glow", "easing": "elastic",
                "keyframes": [
                    {"time": 0, "x": -180, "y": 60, "scale": 0.4,
                     "opacity": 0, "rotation": -18,
                     "easing": "elastic"},
                    {"time": 2.5, "x": 0, "y": 0, "scale": 1,
                     "opacity": 1, "rotation": 0,
                     "easing": "smooth"}]}},
    {"id": "reuse-animation-titre", "kind": "animation",
     "mode": "animation", "name": "Animation titre royal",
     "text": "QUANTUM PRÉSENTE", "duration": 3.5,
     "params": {"color": "#93c5fd", "easing": "spring",
                "scale": 1.15}},
]


class ProductionToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _bad(message: str) -> ProductionToolError:
    return ProductionToolError("invalid_argument", message)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write_text(path: Path, text: str) -> None:
    # Confinement : écriture tmp + os.replace, jamais write_text
    # direct sur la destination (qui suivrait un symlink planté
    # vers un fichier hors root). os.replace remplace le symlink
    # lui-même, sa cible externe reste intacte. Le tmp symlinké
    # est refusé pour la même raison.
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if tmp.is_symlink():
        raise _bad(f"Fichier temporaire symbolique refusé : "
                   f"{tmp.name}.")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_json(path: Path, payload: Any) -> None:
    _atomic_write_text(
        path, json.dumps(payload, ensure_ascii=False, indent=1,
                         sort_keys=True) + "\n")


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _check_id(value: Any, key: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise _bad(f"{key} : identifiant borné requis.")
    return value


def _check_slug(value: Any, key: str) -> str:
    if not isinstance(value, str) or not _SLUG_RE.match(value):
        raise _bad(f"{key} : identifiant simple [a-z0-9_-] requis "
                   "(jamais un chemin).")
    return value


def _check_text(value: Any, key: str, maxi: int = 4000,
                mini: int = 1) -> str:
    if not isinstance(value, str) or not mini <= len(value.strip()) <= maxi:
        raise _bad(f"{key} : texte de {mini} à {maxi} caractères.")
    return value.strip() if mini else value[:maxi]


def _check_int(value: Any, key: str, mini: int, maxi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not mini <= value <= maxi:
        raise _bad(f"{key} : entier de {mini} à {maxi}.")
    return value


def _check_num(value: Any, key: str, mini: float,
               maxi: float) -> float:
    if isinstance(value, bool) \
            or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not mini <= value <= maxi:
        raise _bad(f"{key} : nombre de {mini} à {maxi}.")
    return float(value)


# ---------------------------------------------------------------------------
# Bundle / état production persisté dans le document
# ---------------------------------------------------------------------------

def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    try:
        return _find_bundle(Path(root), project_id)
    except CanonicalToolError as exc:
        raise ProductionToolError(exc.code, exc.message_fr) from None


def _check_revision(doc: Mapping[str, Any],
                    params: Mapping[str, Any]) -> None:
    if params.get("expected_revision") is not None \
            and doc.get("revision") != params["expected_revision"]:
        raise ProductionToolError(
            "revision_conflict",
            f"Révision du projet {doc.get('revision')!r} différente "
            f"de expected_revision {params['expected_revision']} : "
            "relire le projet puis réessayer.")


def _production(doc: dict) -> dict:
    prod = doc.get("production")
    if not isinstance(prod, dict):
        prod = {}
        doc["production"] = prod
    for key, default in (("libraries", []), ("volumes", []),
                         ("time_log", []), ("corrections", []),
                         ("sync", {}), ("archived", None)):
        prod.setdefault(key, copy.deepcopy(default))
    return prod


def _save_doc(bundle: Path, doc: dict, label: str) -> int:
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
            "id": f"op_lot39_{secrets.token_hex(4)}",
            "revision_after": new_revision, "label": label,
            "created_at": _now_iso()})
    _atomic_write_json(bundle / "yourcut.json", doc)
    return new_revision


def _asset(doc: dict, asset_id: str) -> dict:
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict) and a.get("id") == asset_id),
                 None)
    if asset is None:
        raise ProductionToolError(
            "asset_not_found", f"Média introuvable : {asset_id}.")
    return asset


def _storage(asset: dict) -> dict:
    storage = asset.get("storage")
    if not isinstance(storage, dict):
        storage = {}
        asset["storage"] = storage
    storage.setdefault("shared_with", [])
    storage.setdefault("visibility", "private")
    storage.setdefault("library_ids", [])
    storage.setdefault("volume_id", None)
    storage.setdefault("location_history", [])
    return storage


def _asset_file(bundle: Path, asset: dict) -> Optional[Path]:
    for relative in asset.get("paths") or []:
        if not isinstance(relative, str) or not relative \
                or Path(relative).is_absolute() \
                or ".." in Path(relative).parts:
            continue
        candidate = bundle / relative
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _asset_sha(asset: dict, path: Optional[Path] = None) -> Optional[str]:
    declared = asset.get("sha256")
    if isinstance(declared, str):
        match = _SHA_RE.match(declared)
        if match:
            return match.group(1)
    return _sha256_file(path) if path is not None else None


def _record_location(asset: dict, *, source: str, target: str,
                     reason: str) -> None:
    storage = _storage(asset)
    storage["location_history"].append({
        "at": _now_iso(), "from": source, "to": target,
        "reason": reason})
    storage["location_history"] = \
        storage["location_history"][-100:]
    storage["primary_location"] = target


# ---------------------------------------------------------------------------
# Racines confinées (bibliothèques / volumes / DAM / sync / archive)
# ---------------------------------------------------------------------------

def _confined_root(root: Path, env: str, dirname: str) -> Path:
    raw = os.environ.get(env, "").strip()
    base = Path(raw) if raw else Path(root) / dirname
    if base.is_symlink():
        raise ProductionToolError(
            "destination_not_configured",
            f"Racine {dirname} symbolique : refusée.")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _library_dir(root: Path, library_id: str) -> Path:
    base = _confined_root(root, "YOURCUT_MEDIA_LIBRARIES_ROOT",
                          ".yourcut-libraries")
    path = base / _check_slug(library_id, "library_id")
    if path.is_symlink():
        raise ProductionToolError("invalid_argument",
                                  "Bibliothèque symbolique refusée.")
    return path


def _volume_dir(root: Path, volume_id: str) -> Path:
    base = _confined_root(root, "YOURCUT_MEDIA_VOLUMES_ROOT",
                          ".yourcut-volumes")
    path = base / _check_slug(volume_id, "volume_id")
    if path.is_symlink():
        raise ProductionToolError("invalid_argument",
                                  "Volume symbolique refusé.")
    return path


_SYNC_DIRNAMES = {"dam": ".yourcut-dam",
                  "project_mgmt": ".yourcut-project-mgmt",
                  "collab": ".yourcut-collab",
                  "production": ".yourcut-production-sync"}
_SYNC_MANIFEST_NAMES = {"dam": "dam-manifest.json",
                        "project_mgmt": "tasks.json",
                        "collab": "collab.json",
                        "production": "production.json"}


def _sync_dir(root: Path, kind: str, sync_id: str) -> Path:
    dirname = _SYNC_DIRNAMES.get(kind, ".yourcut-production-sync")
    base = Path(root) / dirname
    if base.is_symlink():
        raise ProductionToolError("invalid_argument",
                                  "Dossier de sync symbolique refusé.")
    base.mkdir(parents=True, exist_ok=True)
    path = base / _check_slug(sync_id, f"{kind}_id")
    if path.is_symlink():
        raise ProductionToolError("invalid_argument",
                                  "Dossier de sync symbolique refusé.")
    return path


def _copy_verified(source: Path, target: Path,
                   expected_sha: Optional[str]) -> str:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and not target.is_symlink():
        sha = _sha256_file(target)
        if expected_sha is None or sha == expected_sha:
            return sha
        raise ProductionToolError(
            "hash_conflict",
            "Fichier déjà présent avec un autre contenu : "
            "refusé plutôt qu'écrasé.")
    tmp = target.with_suffix(target.suffix + ".tmp")
    shutil.copyfile(source, tmp)
    sha = _sha256_file(tmp)
    if expected_sha is not None and sha != expected_sha:
        tmp.unlink(missing_ok=True)
        raise ProductionToolError(
            "asset_hash_mismatch",
            "Hash du média différent du hash déclaré : refusé.")
    os.replace(tmp, target)
    return sha


def _manifest(path: Path) -> dict:
    data = _load_json(path, {})
    return data if isinstance(data, dict) else {}


def _sync_manifest(path: Path) -> dict:
    # Lecture confinée des 4 syncs : un manifeste symlinké vers
    # un fichier hors root est refusé, jamais lu ni importé.
    if path.is_symlink():
        raise _bad(f"Manifeste de sync symbolique refusé : "
                   f"{path.name}.")
    return _manifest(path)


# ---------------------------------------------------------------------------
# Routage lot 39 (outils existants étendus seulement)
# ---------------------------------------------------------------------------

def is_lot39_call(name: str, args: Mapping[str, Any]) -> bool:
    if name == "yourcut.media_organize":
        return args.get("action") in MEDIA_ACTIONS
    if name == "yourcut.comment_create":
        return args.get("kind") in PRODUCTION_KINDS \
            or args.get("fields") is not None \
            or args.get("status") is not None
    if name == "yourcut.comment_update":
        return args.get("fields") is not None \
            or args.get("status") is not None
    if name == "yourcut.comment_list":
        return args.get("kind") in PRODUCTION_KINDS
    if name == "yourcut.marketplace_item_list":
        return args.get("type") in ("modele", "template")
    if name == "yourcut.template_unified_list":
        return args.get("kind") in REUSE_KINDS
    if name in ("yourcut.template_apply",
                "yourcut.template_montage_create"):
        return any(args.get(k) is not None for k in
                   ("workflow_id", "marketplace_item_id",
                    "reuse_clip_id", "reuse_template_id",
                    "series_episodes"))
    if name == "yourcut.project_create":
        return any(args.get(k) is not None for k in
                   ("reuse_from_project_id", "series_episodes",
                    "media_replacements", "restore_archive_id"))
    if name == "yourcut.project_snapshot":
        return args.get("destination") == "archive"
    if name == "yourcut.export_interchange":
        return args.get("format") in HANDOFF_FORMATS
    if name == "yourcut.lottie_import":
        return args.get("timeline_render") is True
    if name == "yourcut.asset_import":
        return args.get("bridge") in ("illustrator",
                                      "photoshop")
    if name == "yourcut.render_batch_create":
        return args.get("encoder") == "media_encoder"
    if name == "yourcut.audio_bounce_create":
        return args.get("handoff_target") in ("pro_tools",
                                              "logic_pro")
    if name == "yourcut.render_estimate_time":
        return args.get("calibrate") is True
    return False


_ALLOWED = {
    "yourcut.media_organize": {
        "project_id", "asset_id", "action", "shared_with",
        "visibility", "library_id", "library_name", "volume_id",
        "volume_name", "quota_bytes", "rule_kind", "rule_folder",
        "correction_kind", "correction_id", "minutes", "activity",
        "session_id", "dam_id", "production_id",
        "project_mgmt_id", "collab_id",
        "external_library_id", "direction",
        "archive_id", "backup_id", "aaf_id", "asset_ids", "paths",
        "conflict_policy", "retention_days", "archive_after_days",
        "integration_id", "entries", "enabled", "horizon_days",
        "purge_after_days", "purge", "operation",
        "target_library_id", "label", "expected_revision",
        "idempotency_key", "approval_request_id"},
    "yourcut.comment_create": {
        "project_id", "author_id", "text", "kind", "category",
        "priority", "target_type", "target_id", "at_ms", "fields",
        "status", "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.comment_update": {
        "project_id", "comment_id", "text", "resolved", "fields",
        "status", "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.comment_list": {"project_id", "limit", "resolved",
                             "kind"},
    "yourcut.marketplace_item_list": {"type", "query", "limit"},
    "yourcut.template_unified_list": {"mode", "kind"},
    "yourcut.template_apply": {
        "template_id", "title", "text", "duration", "params",
        "workflow_id", "marketplace_item_id", "reuse_clip_id",
        "reuse_template_id"},
    "yourcut.template_montage_create": {
        "template_id", "title", "text", "duration", "params",
        "workflow_id", "marketplace_item_id", "reuse_clip_id",
        "reuse_template_id", "series_episodes", "episode_titles",
        "idempotency_key", "approval_request_id"},
    "yourcut.project_create": {
        "name", "width", "height", "fps_num", "fps_den", "language",
        "reuse_from_project_id", "series_episodes",
        "episode_titles", "media_replacements",
        "restore_archive_id", "expected_revision",
        "idempotency_key", "approval_request_id"},
    "yourcut.project_snapshot": {
        "project_id", "label", "destination", "destination_id",
        "lock_holder_id", "restore_archive_id",
        "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.export_interchange": {
        "project_id", "format", "timeline_id",
        "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.lottie_import": {
        "project_id", "asset_id", "sha256", "timeline_render",
        "track", "start_ms", "width", "height", "fps",
        "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.asset_import": {
        "project_id", "asset_id", "kind", "sha256", "audio_only",
        "assets", "origin", "source_url", "font_licence",
        "lock_holder_id", "bridge", "expected_revision",
        "idempotency_key", "approval_request_id"},
    "yourcut.render_batch_create": {
        "project_id", "items", "encoder", "expected_revision",
        "idempotency_key", "approval_request_id"},
    "yourcut.audio_bounce_create": {
        "project_id", "mode", "format", "bit_depth",
        "loudness_preset", "normalize", "start_s", "end_s",
        "handoff_target", "expected_revision", "idempotency_key",
        "approval_request_id"},
    "yourcut.render_estimate_time": {
        "preset_id", "duration_ms", "project_id", "width",
        "height", "fps", "calibrate", "sample_seconds"},
}


def validate_production(root: Path, name: str,
                        args: Mapping[str, Any]) -> dict:
    """Validation métier complète avant demande d'approbation."""
    root = Path(root)
    allowed = _ALLOWED.get(name)
    if allowed is None:
        raise ProductionToolError("unknown_tool",
                                  f"Outil inconnu : {name}")
    unknown = sorted(set(args) - allowed)
    if unknown:
        raise _bad(f"Paramètre(s) non autorisé(s) pour {name} : "
                   + ", ".join(unknown))
    clean = {k: copy.deepcopy(v) for k, v in args.items()
             if k != "approval_request_id"}
    validator = _VALIDATORS.get(name)
    if validator is not None:
        validator(root, clean)
    return clean


def call_production(root: Path, name: str,
                    params: Mapping[str, Any]) -> dict:
    root = Path(root)
    handler = _HANDLERS.get(name)
    if handler is None:
        raise ProductionToolError("unknown_tool",
                                  f"Outil inconnu : {name}")
    with _LOCK:
        return handler(root, dict(params))


def _require_project_args(root: Path, clean: dict,
                          *, revision: bool = True) -> tuple[Path, dict]:
    project_id = _check_id(clean.get("project_id"), "project_id")
    bundle, doc = _bundle(root, project_id)
    if revision:
        if clean.get("expected_revision") is None:
            raise _bad("expected_revision requis.")
        _check_int(clean["expected_revision"],
                   "expected_revision", 0, 10 ** 9)
        _check_revision(doc, clean)
    return bundle, doc


# ---------------------------------------------------------------------------
# media_organize étendu : stockage / sync / corrections / temps
# ---------------------------------------------------------------------------

def _validate_media(root: Path, clean: dict) -> None:
    bundle, doc = _require_project_args(root, clean)
    action = clean.get("action")
    if action not in MEDIA_ACTIONS:
        raise _bad("action lot 39 inconnue.")
    from yourcut.mcp.archives_wave5 import ARCHIVE_ACTIONS
    if action in ARCHIVE_ACTIONS:
        from yourcut.mcp.archives_wave5 import (
            ArchiveError, validate_archive_action)
        try:
            validate_archive_action(root, bundle, doc, clean)
        except ArchiveError as exc:
            raise ProductionToolError(
                exc.code, exc.message_fr) from None
        return
    from yourcut.mcp.integrations_wave6 import INTEGRATION_ACTIONS
    if action in INTEGRATION_ACTIONS:
        from yourcut.mcp.integrations_wave6 import (
            IntegrationError, validate_integration_action)
        try:
            validate_integration_action(root, bundle, doc, clean)
        except IntegrationError as exc:
            raise ProductionToolError(
                exc.code, exc.message_fr) from None
        return
    needs_asset = action in ("share_set", "library_add",
                             "volume_assign", "relocalise",
                             "location_history")
    if needs_asset:
        _asset(doc, _check_id(clean.get("asset_id"), "asset_id"))
    if action == "share_set":
        shared = clean.get("shared_with")
        if not isinstance(shared, list) or len(shared) > 50:
            raise _bad("shared_with : liste de 50 maximum "
                       "[{member_id, role}].")
        for entry in shared:
            if not isinstance(entry, dict) \
                    or set(entry) - {"member_id", "role"}:
                raise _bad("shared_with[] : {member_id, role}.")
            _check_id(entry.get("member_id"), "member_id")
            if entry.get("role") not in ("viewer", "commenter",
                                         "editor", "admin"):
                raise _bad("role : viewer/commenter/editor/admin.")
        if clean.get("visibility") not in (None, "private",
                                           "project", "shared"):
            raise _bad("visibility : private/project/shared.")
    if action in ("library_create", "library_add", "library_sync"):
        _check_slug(clean.get("library_id"), "library_id")
        if action == "library_create":
            _check_text(clean.get("library_name"), "library_name",
                        120)
        elif not (_library_dir(root, clean["library_id"])
                  / "library.json").is_file():
            raise ProductionToolError(
                "library_not_found",
                f"Bibliothèque inconnue : {clean['library_id']}. "
                "La créer avec action=library_create.")
    if action in ("volume_create", "volume_assign", "auto_move"):
        _check_slug(clean.get("volume_id"), "volume_id")
        if action == "volume_create":
            _check_text(clean.get("volume_name"), "volume_name", 120)
            if clean.get("quota_bytes") is not None:
                _check_int(clean["quota_bytes"], "quota_bytes",
                           1024, 10 ** 13)
        elif not (_volume_dir(root, clean["volume_id"])
                  / "volume.json").is_file():
            raise ProductionToolError(
                "volume_not_found",
                f"Volume inconnu : {clean['volume_id']}. "
                "Le créer avec action=volume_create.")
    if action == "auto_move":
        if clean.get("rule_kind") not in (None, "video", "audio",
                                          "image", "texte", "lut",
                                          "police"):
            raise _bad("rule_kind : type de média ou absent.")
        if clean.get("rule_folder") is not None:
            _check_text(clean["rule_folder"], "rule_folder", 120)
    if action == "qa_correction_apply":
        if clean.get("correction_kind") not in (
                "trim_metadata", "clamp_ratings",
                "relink_missing_by_hash", "clear_stale_proxy",
                "all"):
            raise _bad("correction_kind : trim_metadata, "
                       "clamp_ratings, relink_missing_by_hash, "
                       "clear_stale_proxy ou all.")
    if action == "qa_correction_revert":
        _check_id(clean.get("correction_id"), "correction_id")
        prod = doc.get("production") or {}
        if not any(c.get("correction_id") == clean["correction_id"]
                   and not c.get("reverted")
                   for c in prod.get("corrections") or []
                   if isinstance(c, dict)):
            raise ProductionToolError(
                "correction_not_found",
                "Correction inconnue ou déjà annulée : "
                f"{clean['correction_id']}.")
    if action == "time_log":
        _check_num(clean.get("minutes"), "minutes", 0.1, 100000)
        if clean.get("activity") is not None:
            _check_text(clean["activity"], "activity", 120)
        if clean.get("session_id") is not None:
            _check_id(clean["session_id"], "session_id")
    if action in ("dam_sync", "production_sync",
                  "project_mgmt_sync", "collab_sync"):
        key = {"dam_sync": "dam_id",
               "production_sync": "production_id",
               "project_mgmt_sync": "project_mgmt_id",
               "collab_sync": "collab_id"}[action]
        _check_slug(clean.get(key), key)
        if clean.get("direction") not in (None, "both", "export",
                                          "import"):
            raise _bad("direction : both/export/import.")
        # Confinement avant approbation : dossier ou manifeste
        # de sync symlinké refusé, rien n'est lu ni écrit.
        kind = {"dam_sync": "dam",
                "production_sync": "production",
                "project_mgmt_sync": "project_mgmt",
                "collab_sync": "collab"}[action]
        directory = root / _SYNC_DIRNAMES[kind] / clean[key]
        manifest_name = _SYNC_MANIFEST_NAMES[kind]
        if directory.parent.is_symlink() \
                or directory.is_symlink() \
                or (directory / manifest_name).is_symlink():
            raise _bad("Dossier ou manifeste de sync symbolique "
                       "refusé (confinement).")
    if action == "external_library_sync":
        _check_slug(clean.get("external_library_id"),
                    "external_library_id")
        _external_library_dir(root, clean["external_library_id"])


def _external_library_dir(root: Path, external_id: str) -> Path:
    raw = os.environ.get("YOURCUT_EXTERNAL_LIBRARY_ROOT", "").strip()
    if not raw:
        raise ProductionToolError(
            "destination_not_configured",
            "Bibliothèque externe : aucune racine configurée par "
            "l'utilisateur sur l'appareil "
            "(YOURCUT_EXTERNAL_LIBRARY_ROOT) ; rien n'est lu ni "
            "écrit, aucune approbation n'est demandée. Aucun "
            "réseau n'est utilisé.")
    base = Path(raw)
    if not base.is_dir() or base.is_symlink():
        raise ProductionToolError(
            "destination_not_configured",
            "Bibliothèque externe configurée introuvable ou "
            "symbolique ; rien n'est lu ni écrit.")
    path = base / _check_slug(external_id, "external_library_id")
    if path.is_symlink():
        raise _bad("Bibliothèque externe symbolique refusée.")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _library_manifest(root: Path, library_id: str) -> tuple[Path, dict]:
    directory = _library_dir(root, library_id)
    manifest = _manifest(directory / "library.json")
    manifest.setdefault("library_id", library_id)
    manifest.setdefault("assets", {})
    return directory, manifest


def _volume_manifest(root: Path, volume_id: str) -> tuple[Path, dict]:
    directory = _volume_dir(root, volume_id)
    manifest = _manifest(directory / "volume.json")
    manifest.setdefault("volume_id", volume_id)
    manifest.setdefault("assets", {})
    return directory, manifest


def _export_asset_to(directory: Path, manifest: dict, bundle: Path,
                     asset: dict) -> Optional[dict]:
    source = _asset_file(bundle, asset)
    if source is None:
        return None
    # Hash réel du fichier exporté (un .ai Illustrator exporte son
    # raster PNG, dont le hash diffère du hash déclaré de l'asset).
    sha = _sha256_file(source)
    ext = source.suffix.lower() if source.suffix else ".bin"
    target = directory / "media" / f"{sha}{ext}"
    _copy_verified(source, target, sha)
    entry = {"asset_id": asset.get("id"), "kind": asset.get("kind"),
             "display_name": asset.get("display_name"),
             "sha256": sha,
             "declared_sha256": _asset_sha(asset),
             "size_bytes": target.stat().st_size,
             "file": target.name,
             "organization": copy.deepcopy(
                 asset.get("organization") or {})}
    manifest.setdefault("assets", {})[str(asset.get("id"))] = entry
    return entry


def _import_manifest_assets(root: Path, bundle: Path, doc: dict,
                            directory: Path, manifest: dict,
                            source_label: str) -> dict:
    imported, conflicts = [], []
    existing = {str(a.get("id")): a for a in doc.get("assets") or []
                if isinstance(a, dict)}
    by_sha = {}
    for asset in existing.values():
        sha = _asset_sha(asset, _asset_file(bundle, asset))
        if sha:
            by_sha[sha] = asset
    for entry in (manifest.get("assets") or {}).values():
        if not isinstance(entry, dict):
            continue
        sha = entry.get("sha256")
        asset_id = entry.get("asset_id")
        if not isinstance(sha, str) or not _SHA_RE.match(sha):
            continue
        if sha in by_sha:
            continue
        if asset_id in existing:
            conflicts.append({"asset_id": asset_id,
                              "reason": "même id, autre contenu"})
            continue
        source = directory / "media" / str(entry.get("file") or "")
        if not source.is_file() or source.is_symlink() \
                or _sha256_file(source) != sha:
            conflicts.append({"asset_id": asset_id,
                              "reason": "fichier absent ou altéré"})
            continue
        ext = source.suffix.lower() or ".bin"
        relative = f"media/{sha}{ext}"
        _copy_verified(source, bundle / relative, sha)
        new_id = asset_id if isinstance(asset_id, str) \
            and _ID_RE.match(asset_id) else f"asset_{sha[:16]}"
        asset = {"id": new_id, "kind": entry.get("kind") or "image",
                 "display_name": entry.get("display_name") or new_id,
                 "imported_at": _now_iso(), "sha256": sha,
                 "paths": [relative],
                 "organization": copy.deepcopy(
                     entry.get("organization") or {}),
                 "probe": {"source": source_label}}
        _record_location(asset, source=source_label,
                         target="bundle", reason="sync import")
        doc.setdefault("assets", []).append(asset)
        existing[new_id] = asset
        by_sha[sha] = asset
        imported.append(new_id)
    return {"imported": imported, "conflicts": conflicts}


def _move_asset_to_volume(root: Path, bundle: Path, asset: dict,
                          volume_id: str) -> dict:
    directory, manifest = _volume_manifest(root, volume_id)
    source = _asset_file(bundle, asset)
    if source is None:
        return {"asset_id": asset.get("id"), "moved": False,
                "reason": "média hors ligne"}
    sha = _sha256_file(source)
    ext = source.suffix.lower() or ".bin"
    target = directory / "media" / f"{sha}{ext}"
    quota = manifest.get("quota_bytes")
    if isinstance(quota, int) and not target.is_file():
        used = sum(int(e.get("size_bytes") or 0)
                   for e in (manifest.get("assets") or {}).values()
                   if isinstance(e, dict))
        if used + source.stat().st_size > quota:
            raise ProductionToolError(
                "volume_quota_exceeded",
                f"Volume {volume_id} : quota dépassé "
                f"({used} + {source.stat().st_size} > {quota}).")
    _copy_verified(source, target, sha)
    # Déplacement réel vers le volume ; le bundle garde un lien dur
    # (même inode) ou une copie cache pour que le rendu existant,
    # confiné au bundle, continue de fonctionner.
    cache_mode = "hardlink"
    try:
        if source.resolve() != target.resolve():
            source.unlink()
            os.link(target, source)
    except OSError:
        cache_mode = "copy_cache"
        if not source.is_file():
            shutil.copyfile(target, source)
    entry = {"asset_id": asset.get("id"), "kind": asset.get("kind"),
             "display_name": asset.get("display_name"),
             "sha256": sha, "size_bytes": target.stat().st_size,
             "file": target.name}
    manifest.setdefault("assets", {})[str(asset.get("id"))] = entry
    _atomic_write_json(directory / "volume.json", manifest)
    storage = _storage(asset)
    previous = storage.get("volume_id")
    storage["volume_id"] = volume_id
    _record_location(asset,
                     source=f"volume:{previous}" if previous
                     else "bundle",
                     target=f"volume:{volume_id}",
                     reason="déplacement automatique/manuel")
    return {"asset_id": asset.get("id"), "moved": True,
            "volume_id": volume_id, "sha256": sha,
            "size_bytes": target.stat().st_size,
            "bundle_cache": cache_mode}


def _find_by_hash(root: Path, bundle: Path, doc: dict,
                  sha: str) -> Optional[tuple[Path, str]]:
    candidates: list[tuple[Path, str]] = []
    media = bundle / "media"
    if media.is_dir():
        candidates += [(p, "bundle") for p in media.iterdir()
                       if p.is_file()]
    for base, label in (
            (_confined_root(root, "YOURCUT_MEDIA_VOLUMES_ROOT",
                            ".yourcut-volumes"), "volume"),
            (_confined_root(root, "YOURCUT_MEDIA_LIBRARIES_ROOT",
                            ".yourcut-libraries"), "library"),
            (Path(root) / ".yourcut-dam", "dam")):
        if base.is_dir():
            for sub in sorted(base.iterdir()):
                media_dir = sub / "media"
                if media_dir.is_dir() and not sub.is_symlink():
                    candidates += [(p, f"{label}:{sub.name}")
                                   for p in media_dir.iterdir()
                                   if p.is_file()
                                   and not p.is_symlink()]
    for path, label in candidates:
        if path.name.startswith(sha) or _sha256_file(path) == sha:
            if _sha256_file(path) == sha:
                return path, label
    return None


def _call_media(root: Path, params: dict) -> dict:
    _validate_media(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    action = params["action"]
    prod = _production(doc)
    result: dict[str, Any] = {"project_id": params["project_id"],
                              "action": action}
    label = f"Lot 39 {action}"

    if action == "share_set":
        asset = _asset(doc, params["asset_id"])
        storage = _storage(asset)
        storage["shared_with"] = copy.deepcopy(params["shared_with"])
        storage["visibility"] = params.get("visibility") or (
            "shared" if params["shared_with"] else "private")
        result.update(asset_id=asset["id"],
                      shared_with=storage["shared_with"],
                      visibility=storage["visibility"],
                      message_fr="Partage du média persisté ; "
                                 "filtrer avec asset_list "
                                 "shared_with=<member_id>.")
    elif action == "library_create":
        directory = _library_dir(root, params["library_id"])
        directory.mkdir(parents=True, exist_ok=True)
        manifest = _manifest(directory / "library.json")
        manifest.update(library_id=params["library_id"],
                        name=params["library_name"],
                        created_at=manifest.get("created_at")
                        or _now_iso())
        manifest.setdefault("assets", {})
        _atomic_write_json(directory / "library.json", manifest)
        if params["library_id"] not in prod["libraries"]:
            prod["libraries"].append(params["library_id"])
        result.update(library_id=params["library_id"],
                      name=params["library_name"],
                      assets=len(manifest["assets"]))
    elif action == "library_add":
        asset = _asset(doc, params["asset_id"])
        directory, manifest = _library_manifest(
            root, params["library_id"])
        entry = _export_asset_to(directory, manifest, bundle, asset)
        if entry is None:
            raise ProductionToolError(
                "asset_offline",
                "Média hors ligne : impossible à ajouter à la "
                "bibliothèque centralisée.")
        _atomic_write_json(directory / "library.json", manifest)
        storage = _storage(asset)
        if params["library_id"] not in storage["library_ids"]:
            storage["library_ids"].append(params["library_id"])
        _record_location(asset, source="bundle",
                         target=f"library:{params['library_id']}",
                         reason="ajout bibliothèque centralisée")
        if params["library_id"] not in prod["libraries"]:
            prod["libraries"].append(params["library_id"])
        result.update(asset_id=asset["id"],
                      library_id=params["library_id"], entry=entry)
    elif action == "library_sync":
        directory, manifest = _library_manifest(
            root, params["library_id"])
        imported = _import_manifest_assets(
            root, bundle, doc, directory, manifest,
            f"library:{params['library_id']}")
        exported = []
        for asset in doc.get("assets") or []:
            if isinstance(asset, dict):
                entry = _export_asset_to(directory, manifest,
                                         bundle, asset)
                if entry:
                    exported.append(entry["asset_id"])
                    storage = _storage(asset)
                    if params["library_id"] not in \
                            storage["library_ids"]:
                        storage["library_ids"].append(
                            params["library_id"])
        manifest["synced_at"] = _now_iso()
        _atomic_write_json(directory / "library.json", manifest)
        if params["library_id"] not in prod["libraries"]:
            prod["libraries"].append(params["library_id"])
        result.update(library_id=params["library_id"],
                      exported=exported, **imported,
                      total_library_assets=len(
                          manifest.get("assets") or {}))
    elif action == "volume_create":
        directory = _volume_dir(root, params["volume_id"])
        directory.mkdir(parents=True, exist_ok=True)
        manifest = _manifest(directory / "volume.json")
        manifest.update(volume_id=params["volume_id"],
                        name=params["volume_name"],
                        quota_bytes=params.get("quota_bytes"),
                        created_at=manifest.get("created_at")
                        or _now_iso())
        manifest.setdefault("assets", {})
        _atomic_write_json(directory / "volume.json", manifest)
        if params["volume_id"] not in prod["volumes"]:
            prod["volumes"].append(params["volume_id"])
        result.update(volume_id=params["volume_id"],
                      name=params["volume_name"],
                      quota_bytes=params.get("quota_bytes"),
                      assets=len(manifest["assets"]))
    elif action == "volume_assign":
        asset = _asset(doc, params["asset_id"])
        result.update(_move_asset_to_volume(
            root, bundle, asset, params["volume_id"]))
        if params["volume_id"] not in prod["volumes"]:
            prod["volumes"].append(params["volume_id"])
    elif action == "auto_move":
        moved, skipped = [], []
        for asset in doc.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            if params.get("rule_kind") and \
                    asset.get("kind") != params["rule_kind"]:
                continue
            if params.get("rule_folder"):
                folder = (asset.get("organization") or {}).get(
                    "folder")
                if folder != params["rule_folder"]:
                    continue
            if _storage(asset).get("volume_id") == \
                    params["volume_id"]:
                skipped.append(asset.get("id"))
                continue
            outcome = _move_asset_to_volume(
                root, bundle, asset, params["volume_id"])
            (moved if outcome["moved"] else skipped).append(
                outcome["asset_id"])
        if params["volume_id"] not in prod["volumes"]:
            prod["volumes"].append(params["volume_id"])
        result.update(volume_id=params["volume_id"], moved=moved,
                      skipped=skipped,
                      rule={"kind": params.get("rule_kind"),
                            "folder": params.get("rule_folder")})
    elif action == "relocalise":
        asset = _asset(doc, params["asset_id"])
        current = _asset_file(bundle, asset)
        sha = _asset_sha(asset, current)
        if current is not None and sha \
                and _sha256_file(current) == sha:
            result.update(asset_id=asset["id"], online=True,
                          relocalised=False, sha256=sha,
                          message_fr="Média déjà en ligne, hash "
                                     "vérifié.")
        else:
            if not sha:
                raise ProductionToolError(
                    "asset_offline",
                    "Média hors ligne sans hash déclaré : "
                    "relocalisation impossible sans inventer.")
            found = _find_by_hash(root, bundle, doc, sha)
            if found is None:
                raise ProductionToolError(
                    "asset_offline",
                    "Média introuvable dans le bundle, les volumes, "
                    "les bibliothèques et le DAM (recherche par "
                    "hash) : toujours hors ligne.")
            source, source_label = found
            ext = source.suffix.lower() or ".bin"
            relative = f"media/{sha}{ext}"
            _copy_verified(source, bundle / relative, sha)
            paths = [relative] + [p for p in asset.get("paths") or []
                                  if p != relative]
            asset["paths"] = paths
            _record_location(asset, source=source_label,
                             target="bundle",
                             reason="relocalisation par hash")
            result.update(asset_id=asset["id"], online=True,
                          relocalised=True, sha256=sha,
                          found_in=source_label)
    elif action == "location_history":
        asset = _asset(doc, params["asset_id"])
        storage = _storage(asset)
        result.update(asset_id=asset["id"],
                      online=_asset_file(bundle, asset) is not None,
                      volume_id=storage.get("volume_id"),
                      library_ids=storage.get("library_ids"),
                      primary_location=storage.get(
                          "primary_location"),
                      location_history=storage.get(
                          "location_history") or [])
    elif action == "time_log":
        entry = {"at": _now_iso(), "minutes": params["minutes"],
                 "activity": params.get("activity") or "montage",
                 "session_id": params.get("session_id")}
        prod["time_log"].append(entry)
        total = sum(float(e.get("minutes") or 0)
                    for e in prod["time_log"]
                    if isinstance(e, dict))
        result.update(entry=entry, total_minutes=total,
                      total_hours=round(total / 60, 3),
                      sessions=len(prod["time_log"]))
    elif action == "qa_correction_apply":
        result.update(_qa_correction_apply(root, bundle, doc,
                                           params))
    elif action == "qa_correction_revert":
        result.update(_qa_correction_revert(doc, params))
    elif action == "dam_sync":
        result.update(_dam_sync(root, bundle, doc, params))
    elif action == "production_sync":
        result.update(_production_sync(root, params))
    elif action == "project_mgmt_sync":
        result.update(_project_mgmt_sync(root, params))
    elif action == "collab_sync":
        result.update(_collab_sync(root, params))
    elif action in ("archive_open", "archive_restore",
                    "archive_compress", "media_lifecycle",
                    "libraries_manage", "backup_incremental",
                    "backup_differential",
                    "backup_restore_selective", "project_migrate",
                    "project_transfer", "collect_dependencies",
                    "aaf_conform"):
        from yourcut.mcp.archives_wave5 import (
            ArchiveError, call_archive_action)
        try:
            result.update(call_archive_action(
                root, bundle, doc, params))
        except ArchiveError as exc:
            raise ProductionToolError(
                exc.code, exc.message_fr) from None
    elif action in ("voice_provider_package",
                    "publish_service_package", "publish_automation",
                    "cloud_folder_sync"):
        from yourcut.mcp.integrations_wave6 import (
            IntegrationError, call_integration_action)
        try:
            result.update(call_integration_action(
                root, bundle, doc, params))
        except IntegrationError as exc:
            raise ProductionToolError(
                exc.code, exc.message_fr) from None
    elif action == "external_library_sync":
        result.update(_external_library_sync(root, bundle, doc,
                                             params))
    result["revision"] = _save_doc(bundle, doc, label)
    return result


def _qa_correction_apply(root: Path, bundle: Path, doc: dict,
                         params: dict) -> dict:
    kind = params["correction_kind"]
    kinds = ("trim_metadata", "clamp_ratings",
             "relink_missing_by_hash", "clear_stale_proxy") \
        if kind == "all" else (kind,)
    changes = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        before = {"organization": copy.deepcopy(
                      asset.get("organization")),
                  "paths": copy.deepcopy(asset.get("paths")),
                  "proxy": copy.deepcopy(asset.get("proxy"))}
        applied = []
        org = asset.get("organization")
        if "trim_metadata" in kinds and isinstance(org, dict):
            for key in ("collections", "tags"):
                values = org.get(key)
                if isinstance(values, list):
                    cleaned, seen = [], set()
                    for value in values:
                        if isinstance(value, str) \
                                and value.strip() \
                                and value.strip().casefold() \
                                not in seen:
                            seen.add(value.strip().casefold())
                            cleaned.append(value.strip())
                    if cleaned != values:
                        org[key] = cleaned
                        applied.append(f"{key} nettoyé")
            for key in ("folder", "note"):
                value = org.get(key)
                if isinstance(value, str) and value != value.strip():
                    org[key] = value.strip() or None \
                        if key == "folder" else value.strip()
                    applied.append(f"{key} espaces retirés")
        if "clamp_ratings" in kinds and isinstance(org, dict):
            rating = org.get("rating")
            if isinstance(rating, (int, float)) \
                    and not isinstance(rating, bool) \
                    and not 0 <= rating <= 5:
                org["rating"] = max(0, min(5, int(round(rating))))
                applied.append("rating borné 0..5")
        if "clear_stale_proxy" in kinds \
                and isinstance(asset.get("proxy"), dict):
            proxy_path = asset["proxy"].get("path")
            candidate = bundle / proxy_path \
                if isinstance(proxy_path, str) \
                and ".." not in Path(proxy_path).parts else None
            if candidate is None or not candidate.is_file():
                asset.pop("proxy", None)
                applied.append("proxy périmé retiré")
        if "relink_missing_by_hash" in kinds \
                and _asset_file(bundle, asset) is None:
            sha = _asset_sha(asset)
            found = _find_by_hash(root, bundle, doc, sha) \
                if sha else None
            if found is not None:
                source, source_label = found
                relative = f"media/{sha}" \
                    f"{source.suffix.lower() or '.bin'}"
                _copy_verified(source, bundle / relative, sha)
                asset["paths"] = [relative] + [
                    p for p in asset.get("paths") or []
                    if p != relative]
                _record_location(asset, source=source_label,
                                 target="bundle",
                                 reason="correction relink")
                applied.append(f"relocalisé depuis {source_label}")
        if applied:
            changes.append({
                "asset_id": asset.get("id"), "applied": applied,
                "before": before,
                "after": {"organization": copy.deepcopy(
                              asset.get("organization")),
                          "paths": copy.deepcopy(asset.get("paths")),
                          "proxy": copy.deepcopy(
                              asset.get("proxy"))}})
    correction = {"correction_id": _new_id("correction"),
                  "kind": kind, "at": _now_iso(),
                  "changes": changes, "reverted": False}
    _production(doc)["corrections"].append(correction)
    return {"correction_id": correction["correction_id"],
            "correction_kind": kind,
            "assets_corrected": len(changes),
            "changes": [{"asset_id": c["asset_id"],
                         "applied": c["applied"]}
                        for c in changes],
            "reversible": True,
            "message_fr": "Corrections appliquées avec avant/"
                          "après persistés ; annuler avec "
                          "action=qa_correction_revert + "
                          "correction_id."}


def _qa_correction_revert(doc: dict, params: dict) -> dict:
    prod = _production(doc)
    correction = next(
        c for c in prod["corrections"]
        if isinstance(c, dict)
        and c.get("correction_id") == params["correction_id"])
    restored = []
    for change in correction.get("changes") or []:
        asset = next((a for a in doc.get("assets") or []
                      if isinstance(a, dict)
                      and a.get("id") == change.get("asset_id")),
                     None)
        if asset is None:
            continue
        before = change.get("before") or {}
        for key in ("organization", "paths", "proxy"):
            if before.get(key) is None:
                asset.pop(key, None)
            else:
                asset[key] = copy.deepcopy(before[key])
        restored.append(asset.get("id"))
    correction["reverted"] = True
    correction["reverted_at"] = _now_iso()
    return {"correction_id": params["correction_id"],
            "reverted": True, "assets_restored": restored,
            "message_fr": "État avant correction restauré "
                          "(les fichiers recopiés restent sur "
                          "disque, aucun média supprimé)."}


def _dam_sync(root: Path, bundle: Path, doc: dict,
              params: dict) -> dict:
    directory = _sync_dir(root, "dam", params["dam_id"])
    directory.mkdir(parents=True, exist_ok=True)
    manifest = _sync_manifest(directory / "dam-manifest.json")
    manifest.setdefault("dam_id", params["dam_id"])
    manifest.setdefault("assets", {})
    direction = params.get("direction") or "both"
    imported_meta, exported = [], []
    if direction in ("both", "import"):
        for asset in doc.get("assets") or []:
            if not isinstance(asset, dict):
                continue
            entry = (manifest.get("assets") or {}).get(
                str(asset.get("id")))
            asset_file = _asset_file(bundle, asset)
            if isinstance(entry, dict) \
                    and isinstance(entry.get("organization"), dict) \
                    and entry.get("sha256") in (
                        _asset_sha(asset),
                        _sha256_file(asset_file)
                        if asset_file else None):
                if asset.get("organization") != \
                        entry["organization"]:
                    asset["organization"] = copy.deepcopy(
                        entry["organization"])
                    imported_meta.append(asset.get("id"))
        imported = _import_manifest_assets(
            root, bundle, doc, directory, manifest,
            f"dam:{params['dam_id']}")
    else:
        imported = {"imported": [], "conflicts": []}
    if direction in ("both", "export"):
        for asset in doc.get("assets") or []:
            if isinstance(asset, dict):
                entry = _export_asset_to(directory, manifest,
                                         bundle, asset)
                if entry:
                    exported.append(entry["asset_id"])
        manifest["synced_at"] = _now_iso()
        manifest["project_id"] = params["project_id"]
        _atomic_write_json(directory / "dam-manifest.json", manifest)
    _production(doc)["sync"]["dam"] = {
        "dam_id": params["dam_id"], "at": _now_iso(),
        "direction": direction}
    return {"dam_id": params["dam_id"], "direction": direction,
            "metadata_imported": imported_meta,
            "exported": exported, **imported,
            "total_dam_assets": len(manifest.get("assets") or {}),
            "note_fr": "Sync DAM locale confinée (manifeste + "
                       "médias par hash), aucun réseau."}


def _production_board(root: Path, project_id: str) -> tuple[dict, dict]:
    from yourcut.mcp.extra_tools import (_load_store,
                                        _project_entry)
    store = _load_store(root)
    return store, _project_entry(store, project_id)


def _production_sync(root: Path, params: dict) -> dict:
    from yourcut.mcp.extra_tools import _save_store
    directory = _sync_dir(root, "production",
                          params["production_id"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "production.json"
    remote = _sync_manifest(path)
    remote_entries = remote.get("entries") \
        if isinstance(remote.get("entries"), list) else []
    direction = params.get("direction") or "both"
    store, entry = _production_board(root, params["project_id"])
    local = {c["comment_id"]: c for c in entry["comments"]
             if isinstance(c, dict) and c.get("comment_id")}
    imported, conflicts = [], []
    if direction in ("both", "import"):
        for item in remote_entries:
            if not isinstance(item, dict) \
                    or not item.get("comment_id"):
                continue
            current = local.get(item["comment_id"])
            if current is None:
                entry["comments"].append(copy.deepcopy(item))
                local[item["comment_id"]] = item
                imported.append(item["comment_id"])
            elif int(item.get("updated_at") or 0) > \
                    int(current.get("updated_at") or 0):
                current.update(copy.deepcopy(item))
                imported.append(item["comment_id"])
            elif item != current:
                conflicts.append(item["comment_id"])
        _save_store(root, store)
    exported = 0
    if direction in ("both", "export"):
        entries = [copy.deepcopy(c) for c in entry["comments"]
                   if isinstance(c, dict)]
        _atomic_write_json(path, {
            "format": "yourcut.production-sync/1",
            "production_id": params["production_id"],
            "project_id": params["project_id"],
            "synced_at": _now_iso(), "entries": entries})
        exported = len(entries)
    return {"production_id": params["production_id"],
            "direction": direction, "imported": imported,
            "conflicts": conflicts, "exported_entries": exported,
            "note_fr": "Sync production locale confinée "
                       "(board idées/scripts/tâches…), aucun "
                       "réseau ; plus récent gagne, conflits "
                       "listés."}


# -- wave3-lot19 1311/1312 : syncs locales confinées ------------------
# Fallback honnête : aucun compte/outil externe (Notion, Trello,
# Asana, Slack...) n'est contacté, aucun réseau. Le dossier de sync
# confiné sous la racine des bundles joue le rôle d'échange : un
# outil externe ou l'utilisateur peut y éditer tasks.json /
# collab.json, la sync réimporte (plus récent gagne, conflits
# listés, entrées bornées et validées).

_MGMT_STATUS = {"todo": "a_faire", "in_progress": "en_cours",
                "review": "en_revue", "done": "termine",
                "blocked": "bloque", "a_faire": "a_faire",
                "en_cours": "en_cours", "en_revue": "en_revue",
                "termine": "termine", "bloque": "bloque"}


def _project_mgmt_sync(root: Path, params: dict) -> dict:
    """1311 : tâches <-> dossier de gestion de projet local."""
    from yourcut.mcp.extra_tools import _save_store
    directory = _sync_dir(root, "project_mgmt",
                          params["project_mgmt_id"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "tasks.json"
    remote = _sync_manifest(path)
    remote_tasks = remote.get("tasks") \
        if isinstance(remote.get("tasks"), list) else []
    direction = params.get("direction") or "both"
    store, entry = _production_board(root, params["project_id"])
    local = {c["comment_id"]: c for c in entry["comments"]
             if isinstance(c, dict) and c.get("comment_id")
             and c.get("kind") == "task"}
    imported, conflicts = [], []
    if direction in ("both", "import"):
        for item in remote_tasks[:500]:
            if not isinstance(item, dict):
                continue
            task_id = item.get("id")
            title = item.get("title")
            status = _MGMT_STATUS.get(item.get("status"))
            if not isinstance(task_id, str) \
                    or not _ID_RE.match(task_id) \
                    or not isinstance(title, str) \
                    or not 1 <= len(title) <= 4000 \
                    or status is None:
                conflicts.append(str(task_id)[:64])
                continue
            updated = item.get("updated_at")
            updated = int(updated) if isinstance(
                updated, (int, float)) \
                and not isinstance(updated, bool) else 0
            assignee = item.get("assignee")
            fields = {"assignee": assignee} if isinstance(
                assignee, str) and _ID_RE.match(assignee) else {}
            current = local.get(task_id)
            if current is None:
                entry["comments"].append({
                    "comment_id": task_id, "kind": "task",
                    "text": title, "author_id": "project_mgmt_sync",
                    "fields": fields, "status": status,
                    "resolved": status == "termine",
                    "created_at": updated or int(time.time()),
                    "updated_at": updated or int(time.time())})
                imported.append(task_id)
            elif updated > int(current.get("updated_at") or 0):
                current.update(text=title, status=status,
                               fields={**(current.get("fields")
                                          or {}), **fields},
                               resolved=status == "termine",
                               updated_at=updated)
                imported.append(task_id)
            elif title != current.get("text") \
                    or status != current.get("status"):
                conflicts.append(task_id)
        _save_store(root, store)
    exported = 0
    if direction in ("both", "export"):
        tasks = []
        for c in entry["comments"]:
            if not isinstance(c, dict) or c.get("kind") != "task":
                continue
            fields = c.get("fields") or {}
            tasks.append({
                "id": c.get("comment_id"), "title": c.get("text"),
                "status": c.get("status") or "a_faire",
                "assignee": fields.get("assignee"),
                "due": fields.get("due"),
                "priority": c.get("priority"),
                "updated_at": c.get("updated_at")})
        _atomic_write_json(path, {
            "format": "yourcut.project-mgmt-sync/1",
            "project_mgmt_id": params["project_mgmt_id"],
            "project_id": params["project_id"],
            "synced_at": _now_iso(), "tasks": tasks})
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "title", "status", "assignee",
                         "due", "priority"])
        for task in tasks:
            writer.writerow([task["id"], task["title"],
                             task["status"], task["assignee"],
                             task["due"], task["priority"]])
        _atomic_write_text(directory / "tasks.csv",
                           buffer.getvalue())
        exported = len(tasks)
    return {"project_mgmt_id": params["project_mgmt_id"],
            "direction": direction, "imported": imported,
            "conflicts": conflicts, "exported_tasks": exported,
            "tasks_file": "tasks.json", "csv_file": "tasks.csv",
            "network_used": False, "external_account": False,
            "note_fr": "Sync gestion de projet locale confinée "
                       "(tasks.json + tasks.csv, statuts "
                       "todo/in_progress/review/done/blocked "
                       "mappés), aucun réseau ni compte externe ; "
                       "plus récent gagne, conflits listés."}


def _collab_sync(root: Path, params: dict) -> dict:
    """1312 : membres/rôles + commentaires <-> dossier collab."""
    from yourcut.mcp.extra_tools import _save_store
    directory = _sync_dir(root, "collab", params["collab_id"])
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "collab.json"
    remote = _sync_manifest(path)
    direction = params.get("direction") or "both"
    store, entry = _production_board(root, params["project_id"])
    imported_members, imported_comments, conflicts = [], [], []
    if direction in ("both", "import"):
        members = remote.get("members") \
            if isinstance(remote.get("members"), dict) else {}
        for member_id, member in list(members.items())[:200]:
            if not isinstance(member, dict) \
                    or not isinstance(member_id, str) \
                    or not _ID_RE.match(member_id) \
                    or member.get("role") not in (
                        "viewer", "commenter", "editor", "admin"):
                conflicts.append(str(member_id)[:64])
                continue
            current = entry["members"].get(member_id) or {}
            display = str(member.get("display_name")
                          or member_id)[:120]
            if current.get("role") != member["role"] \
                    or (current.get("display_name")
                        or member_id) != display:
                entry["members"][member_id] = {
                    "role": member["role"],
                    "display_name": display,
                    "updated_at": int(time.time())}
                imported_members.append(member_id)
        comments = remote.get("comments") \
            if isinstance(remote.get("comments"), list) else []
        local = {c["comment_id"]: c for c in entry["comments"]
                 if isinstance(c, dict) and c.get("comment_id")}
        for item in comments[:500]:
            if not isinstance(item, dict):
                continue
            comment_id, text = item.get("comment_id"), \
                item.get("text")
            if not isinstance(comment_id, str) \
                    or not _ID_RE.match(comment_id) \
                    or not isinstance(text, str) \
                    or not 1 <= len(text) <= 4000:
                conflicts.append(str(comment_id)[:64])
                continue
            updated = item.get("updated_at")
            updated = int(updated) if isinstance(
                updated, (int, float)) \
                and not isinstance(updated, bool) else 0
            current = local.get(comment_id)
            if current is None:
                entry["comments"].append({
                    "comment_id": comment_id,
                    "kind": item.get("kind") if item.get(
                        "kind") in PRODUCTION_KINDS else "comment",
                    "text": text,
                    "author_id": item.get("author_id")
                    if isinstance(item.get("author_id"), str)
                    and _ID_RE.match(item["author_id"])
                    else "collab_sync",
                    "fields": {}, "status": None,
                    "resolved": bool(item.get("resolved")),
                    "created_at": updated or int(time.time()),
                    "updated_at": updated or int(time.time())})
                imported_comments.append(comment_id)
            elif updated > int(current.get("updated_at") or 0) \
                    and text != current.get("text"):
                current.update(text=text, updated_at=updated)
                imported_comments.append(comment_id)
            elif text != current.get("text"):
                conflicts.append(comment_id)
        _save_store(root, store)
    exported_members = exported_comments = 0
    if direction in ("both", "export"):
        members = {mid: {"member_id": mid, **m} for mid, m in
                   entry["members"].items()
                   if isinstance(m, dict)}
        comments = [copy.deepcopy(c) for c in entry["comments"]
                    if isinstance(c, dict)]
        _atomic_write_json(path, {
            "format": "yourcut.collab-sync/1",
            "collab_id": params["collab_id"],
            "project_id": params["project_id"],
            "synced_at": _now_iso(), "members": members,
            "comments": comments})
        exported_members, exported_comments = len(members), \
            len(comments)
    return {"collab_id": params["collab_id"],
            "direction": direction,
            "imported_members": imported_members,
            "imported_comments": imported_comments,
            "conflicts": conflicts,
            "exported_members": exported_members,
            "exported_comments": exported_comments,
            "network_used": False, "external_account": False,
            "note_fr": "Sync collaboration locale confinée "
                       "(membres/rôles + commentaires), aucun "
                       "outil externe contacté, aucun réseau ; "
                       "relire via collab_member_list / "
                       "comment_list."}



def _external_library_sync(root: Path, bundle: Path, doc: dict,
                           params: dict) -> dict:
    directory = _external_library_dir(
        root, params["external_library_id"])
    manifest_path = directory / "yourcut-library.json"
    manifest = _manifest(manifest_path)
    manifest.setdefault("assets", {})
    # Scan du dossier externe configuré par l'hôte (fichiers média
    # seulement, borné, jamais de symlink suivi).
    scanned = []
    for path in sorted(directory.iterdir()):
        if len(scanned) >= 200:
            break
        if path.is_file() and not path.is_symlink() \
                and path.suffix.lower() in _MEDIA_EXTS:
            sha = _sha256_file(path)
            asset_id = f"asset_{sha[:16]}"
            manifest["assets"].setdefault(asset_id, {
                "asset_id": asset_id,
                "kind": _EXT_KIND[path.suffix.lower()],
                "display_name": path.name, "sha256": sha,
                "size_bytes": path.stat().st_size,
                "file": path.name, "organization": {}})
            scanned.append(path.name)
    media_dir = directory / "media"
    media_dir.mkdir(exist_ok=True)
    # Import depuis la racine externe (fichiers à plat) : adapter le
    # manifeste au format media/ attendu par l'import commun.
    import_manifest = {"assets": {}}
    for asset_id, entry in (manifest.get("assets") or {}).items():
        if isinstance(entry, dict) and entry.get("file"):
            source = directory / entry["file"]
            if source.is_file() and not source.is_symlink():
                target = media_dir / entry["file"]
                if not target.is_file():
                    _copy_verified(source, target,
                                   entry.get("sha256"))
                import_manifest["assets"][asset_id] = entry
    imported = _import_manifest_assets(
        root, bundle, doc, directory, import_manifest,
        f"external-library:{params['external_library_id']}")
    exported = []
    for asset in doc.get("assets") or []:
        if isinstance(asset, dict):
            entry = _export_asset_to(directory, manifest, bundle,
                                     asset)
            if entry:
                exported.append(entry["asset_id"])
    manifest["synced_at"] = _now_iso()
    _atomic_write_json(manifest_path, manifest)
    return {"external_library_id": params["external_library_id"],
            "scanned_files": scanned, "exported": exported,
            **imported,
            "note_fr": "Bibliothèque externe = dossier local "
                       "configuré par l'hôte ; aucun réseau, "
                       "aucun envoi."}


# ---------------------------------------------------------------------------
# Production board via comment_* (idées/scripts/storyboards/…)
# ---------------------------------------------------------------------------

_FIELD_RULES = {
    "idea": {"hook": str, "format": str, "target_duration_s": (int, float)},
    "script": {"scene_count": int, "version": (int, str)},
    "storyboard": {"shots": list},
    "character": {"role": str, "description": str},
    "location": {"location_type": str, "description": str},
    "resource": {"resource_type": str, "quantity": (int, float)},
    "task": {"assignee": str, "due": str},
    "checklist": {"items": list},
    "cost": {"amount": (int, float), "currency": str,
             "category": str},
    "ai_credit": {"provider": str, "credits": (int, float)},
}
_STATUSES = ("a_faire", "en_cours", "fait", "bloque", "annule")


def _validate_fields(kind: str, fields: Any) -> dict:
    if fields is None:
        fields = {}
    if not isinstance(fields, dict) or len(fields) > 30:
        raise _bad("fields : objet de 30 clés maximum.")
    try:
        encoded = json.dumps(fields, ensure_ascii=False,
                             allow_nan=False)
    except (TypeError, ValueError):
        raise _bad("fields : JSON simple requis.") from None
    if len(encoded.encode()) > 20000:
        raise _bad("fields : 20 Kio maximum.")
    for key, value in fields.items():
        if not isinstance(key, str) \
                or not re.match(r"^[a-z][a-z0-9_]{0,40}$", key):
            raise _bad(f"fields.{key} : clé simple requise.")
        if isinstance(value, str) and len(value) > 2000:
            raise _bad(f"fields.{key} : texte trop long.")
    rules = _FIELD_RULES.get(kind) or {}
    for key, types in rules.items():
        if key in fields and not isinstance(fields[key], types):
            raise _bad(f"fields.{key} : type invalide pour "
                       f"kind={kind}.")
    if kind == "storyboard" and "shots" in fields:
        shots = fields["shots"]
        if not isinstance(shots, list) or not 1 <= len(shots) <= 100:
            raise _bad("fields.shots : 1 à 100 plans.")
        for shot in shots:
            if not isinstance(shot, dict) \
                    or not isinstance(shot.get("description"), str):
                raise _bad("fields.shots[] : {description, "
                           "duration_s?}.")
    if kind == "checklist" and "items" in fields:
        items = fields["items"]
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise _bad("fields.items : 1 à 100 éléments.")
        for item in items:
            if not isinstance(item, dict) \
                    or not isinstance(item.get("label"), str) \
                    or not isinstance(item.get("done", False), bool):
                raise _bad("fields.items[] : {label, done}.")
    if kind == "cost" and "amount" in fields:
        _check_num(fields["amount"], "fields.amount", 0, 10 ** 9)
        if "currency" in fields and not re.match(
                r"^[A-Z]{3}$", str(fields["currency"])):
            raise _bad("fields.currency : code ISO 3 lettres.")
    if kind == "ai_credit" and "credits" in fields:
        _check_num(fields["credits"], "fields.credits", 0, 10 ** 9)
    return copy.deepcopy(fields)


def _validate_comment_create(root: Path, clean: dict) -> None:
    _require_project_args(root, clean)
    _check_id(clean.get("author_id"), "author_id")
    _check_text(clean.get("text"), "text", 4000)
    kind = clean.get("kind") or "comment"
    if kind not in PRODUCTION_KINDS and kind not in (
            "comment", "production_note"):
        raise _bad("kind production inconnu.")
    clean["fields"] = _validate_fields(kind, clean.get("fields"))
    if clean.get("status") is not None \
            and clean["status"] not in _STATUSES:
        raise _bad(f"status : {'/'.join(_STATUSES)}.")


def _call_comment_create(root: Path, params: dict) -> dict:
    from yourcut.mcp.extra_tools import (_load_store, _new_id,
                                        _now, _project_entry,
                                        _save_store)
    _validate_comment_create(root, params)
    store = _load_store(root)
    entry = _project_entry(store, params["project_id"])
    kind = params.get("kind") or "comment"
    comment = {
        "comment_id": _new_id(kind), "kind": kind,
        "category": params.get("category"),
        "priority": params.get("priority") or "normale",
        "author_id": params["author_id"], "text": params["text"],
        "target_type": params.get("target_type") or "project",
        "target_id": params.get("target_id"),
        "at_ms": params.get("at_ms"), "resolved": False,
        "fields": params.get("fields") or {},
        "status": params.get("status") or (
            "a_faire" if kind in ("task", "checklist") else None),
        "created_at": _now(), "updated_at": _now()}
    entry["comments"].append(comment)
    _save_store(root, store)
    return {"project_id": params["project_id"], **comment,
            "message_fr": f"Entrée production kind={kind} "
                          "persistée ; relire via comment_list "
                          f"kind={kind}."}


def _validate_comment_update(root: Path, clean: dict) -> None:
    _require_project_args(root, clean)
    _check_id(clean.get("comment_id"), "comment_id")
    if clean.get("status") is not None \
            and clean["status"] not in _STATUSES:
        raise _bad(f"status : {'/'.join(_STATUSES)}.")
    if clean.get("fields") is not None:
        _validate_fields("task", clean["fields"]) \
            if False else _validate_fields_generic(clean["fields"])
    if clean.get("text") is None and clean.get("resolved") is None \
            and clean.get("fields") is None \
            and clean.get("status") is None:
        raise _bad("Rien à modifier : text/resolved/fields/status.")


def _validate_fields_generic(fields: Any) -> dict:
    # Validation générique (le kind exact est revérifié à
    # l'exécution contre l'entrée existante).
    if not isinstance(fields, dict):
        raise _bad("fields : objet requis.")
    return _validate_fields("__generic__", fields)


def _call_comment_update(root: Path, params: dict) -> dict:
    from yourcut.mcp.extra_tools import (_load_store, _now,
                                        _project_entry,
                                        _save_store)
    _validate_comment_update(root, params)
    store = _load_store(root)
    entry = _project_entry(store, params["project_id"])
    for comment in entry["comments"]:
        if comment.get("comment_id") == params["comment_id"]:
            if params.get("fields") is not None:
                merged = {**(comment.get("fields") or {}),
                          **_validate_fields(
                              comment.get("kind") or "task",
                              params["fields"])}
                comment["fields"] = merged
            if params.get("text") is not None:
                comment["text"] = params["text"]
            if params.get("status") is not None:
                comment["status"] = params["status"]
                if params["status"] == "fait":
                    comment["resolved"] = True
                elif params["status"] in ("a_faire", "en_cours"):
                    comment["resolved"] = False
            if params.get("resolved") is not None:
                comment["resolved"] = bool(params["resolved"])
            comment["updated_at"] = _now()
            _save_store(root, store)
            return {"project_id": params["project_id"], **comment}
    raise ProductionToolError(
        "comment_not_found",
        f"Entrée introuvable : {params['comment_id']}")


def _validate_comment_list(root: Path, clean: dict) -> None:
    _require_project_args(root, clean, revision=False)
    if clean.get("kind") not in PRODUCTION_KINDS:
        raise _bad("kind production requis.")


def _call_comment_list(root: Path, params: dict) -> dict:
    _validate_comment_list(root, params)
    _store, entry = _production_board(root, params["project_id"])
    items = [c for c in reversed(entry["comments"])
             if isinstance(c, dict)
             and c.get("kind") == params["kind"]]
    if params.get("resolved") is not None:
        items = [c for c in items
                 if c.get("resolved") is bool(params["resolved"])]
    limit = params.get("limit") or 50
    summary: dict[str, Any] = {"total": len(items)}
    if params["kind"] == "cost":
        totals: dict[str, float] = {}
        for item in items:
            fields = item.get("fields") or {}
            currency = fields.get("currency") or "EUR"
            totals[currency] = totals.get(currency, 0.0) \
                + float(fields.get("amount") or 0)
        summary["cost_totals"] = totals
    if params["kind"] == "ai_credit":
        summary["credits_total"] = sum(
            float((i.get("fields") or {}).get("credits") or 0)
            for i in items)
        by_provider: dict[str, float] = {}
        for item in items:
            fields = item.get("fields") or {}
            provider = fields.get("provider") or "inconnu"
            by_provider[provider] = by_provider.get(provider, 0.0) \
                + float(fields.get("credits") or 0)
        summary["credits_by_provider"] = by_provider
    if params["kind"] == "task":
        by_status: dict[str, int] = {}
        for item in items:
            status = item.get("status") or "a_faire"
            by_status[status] = by_status.get(status, 0) + 1
        summary["tasks_by_status"] = by_status
    if params["kind"] == "checklist":
        done = total = 0
        for item in items:
            for sub in (item.get("fields") or {}).get("items") or []:
                total += 1
                done += 1 if sub.get("done") else 0
        summary["checklist_done"] = done
        summary["checklist_total"] = total
    return {"project_id": params["project_id"],
            "kind": params["kind"],
            "comments": items[:limit], "total": len(items),
            "summary": summary}


# ---------------------------------------------------------------------------
# Templates réutilisables / workflows / marketplace templates
# ---------------------------------------------------------------------------

def _validate_marketplace_list(root: Path, clean: dict) -> None:
    if clean.get("type") not in ("modele", "template"):
        raise _bad("type=modele requis (marketplace templates).")


def _call_marketplace_list(root: Path, params: dict) -> dict:
    from yourcut.community import Catalogue
    _validate_marketplace_list(root, params)
    catalogue = Catalogue(root)
    items = catalogue.parcourir(type_="modele",
                                recherche=params.get("query"))
    installed = catalogue.installes()
    for item in items:
        item["installed"] = item.get("id") in installed
        item["kind"] = "template"
    limit = params.get("limit") or 50
    return {"items": items[:limit], "total": len(items),
            "type": "modele",
            "note_fr": "Marketplace de templates du catalogue "
                       "local ; installer via "
                       "template_montage_create "
                       "marketplace_item_id=<id> (approbation "
                       "renforcée, aucun envoi externe)."}


def _validate_template_list(root: Path, clean: dict) -> None:
    if clean.get("kind") not in REUSE_KINDS:
        raise _bad("kind : intro/outro/transition/animation/"
                   "workflow.")


def _call_template_list(root: Path, params: dict) -> dict:
    _validate_template_list(root, params)
    kind = params["kind"]
    if kind == "workflow":
        templates = [copy.deepcopy(w) for w in WORKFLOWS]
    else:
        templates = [copy.deepcopy(t) for t in REUSE_TEMPLATES
                     if t["kind"] == kind]
    if params.get("mode"):
        templates = [t for t in templates
                     if t.get("mode") == params["mode"]]
    return {"templates": templates, "total": len(templates),
            "kind": kind}


def _reuse_template(template_id: str) -> dict:
    template = next((t for t in REUSE_TEMPLATES
                     if t["id"] == template_id), None)
    if template is None:
        raise ProductionToolError(
            "template_not_found",
            f"Template réutilisable inconnu : {template_id}. "
            "Voir template_unified_list kind=intro/outro/"
            "transition/animation.")
    return template


def _workflow(workflow_id: str) -> dict:
    workflow = next((w for w in WORKFLOWS
                     if w["id"] == workflow_id), None)
    if workflow is None:
        raise ProductionToolError(
            "template_not_found",
            f"Workflow inconnu : {workflow_id}. Voir "
            "template_unified_list kind=workflow.")
    return workflow


def _marketplace_template(root: Path, item_id: str) -> dict:
    from yourcut.community import Catalogue, Refus
    try:
        item = Catalogue(root).obtenir(item_id)
    except Refus as exc:
        raise ProductionToolError(
            getattr(exc, "code", "introuvable"), str(exc)) from None
    if item.get("type") != "modele" or item.get("statut") != "publie":
        raise ProductionToolError(
            "template_not_found",
            f"Ajout marketplace {item_id} : pas un template "
            "publié (type=modele requis).")
    return item


def _validate_template_use(root: Path, clean: dict,
                           *, write: bool) -> None:
    chosen = [k for k in ("workflow_id", "marketplace_item_id",
                          "reuse_clip_id", "reuse_template_id")
              if clean.get(k) is not None]
    if len(chosen) != 1:
        raise _bad("Donne exactement un de workflow_id, "
                   "marketplace_item_id, reuse_clip_id, "
                   "reuse_template_id.")
    if clean.get("workflow_id"):
        _workflow(clean["workflow_id"])
    if clean.get("reuse_template_id"):
        _reuse_template(clean["reuse_template_id"])
    if clean.get("marketplace_item_id"):
        _marketplace_template(root, clean["marketplace_item_id"])
    if clean.get("reuse_clip_id"):
        from yourcut.mcp.modes_tools import _load_project
        project = _load_project(root)
        if not any(c.get("id") == clean["reuse_clip_id"]
                   for c in project["clips"]):
            raise ProductionToolError(
                "clip_not_found",
                f"Clip à réutiliser introuvable : "
                f"{clean['reuse_clip_id']}. Voir "
                "project_unified_get.")
    if clean.get("series_episodes") is not None:
        _check_int(clean["series_episodes"], "series_episodes",
                   1, 20)
        titles = clean.get("episode_titles")
        if titles is not None and (not isinstance(titles, list)
                                   or len(titles) > 20
                                   or not all(isinstance(t, str)
                                              and len(t) <= 200
                                              for t in titles)):
            raise _bad("episode_titles : liste de titres courts.")


def _template_draft(root: Path, params: dict) -> tuple[dict, dict]:
    if params.get("workflow_id"):
        workflow = _workflow(params["workflow_id"])
        return workflow, {
            "title": params.get("title") or workflow["name"],
            "kind": "workflow", "steps": workflow["steps"],
            "duration": sum(s["duration"]
                            for s in workflow["steps"]),
            "sourceMode": workflow["mode"]}
    if params.get("reuse_template_id"):
        template = _reuse_template(params["reuse_template_id"])
        return template, {
            "title": params.get("title") or template["name"],
            "text": params.get("text") or template["text"],
            "kind": template["kind"],
            "duration": params.get("duration")
            or template["duration"],
            "params": {**template["params"],
                       **(params.get("params") or {})},
            "sourceMode": template["mode"]}
    if params.get("marketplace_item_id"):
        item = _marketplace_template(root,
                                     params["marketplace_item_id"])
        payload = item.get("payload") or {}
        parametres = payload.get("parametres") or {}
        values = {k: v.get("valeur") for k, v in parametres.items()
                  if isinstance(v, dict)}
        return item, {
            "title": params.get("title") or item["titre"],
            "text": params.get("text") or item.get("description")
            or "",
            "kind": "marketplace_template",
            "duration": params.get("duration")
            or values.get("duration") or 3,
            "params": {**values, **(params.get("params") or {})},
            "sourceMode": values.get("mode") or "montage"}
    # reuse_clip_id : réutiliser un clip existant (intro/outro/
    # transition/animation selon ses params).
    from yourcut.mcp.modes_tools import _load_project
    project = _load_project(root)
    clip = next(c for c in project["clips"]
                if c.get("id") == params["reuse_clip_id"])
    return clip, {
        "title": params.get("title") or clip.get("title"),
        "text": params.get("text") or clip.get("text") or "",
        "kind": "reuse_clip",
        "duration": params.get("duration")
        or clip.get("duration") or 3,
        "params": {**(clip.get("params") or {}),
                   **(params.get("params") or {})},
        "sourceMode": clip.get("sourceMode") or "montage",
        "reused_clip_id": clip["id"]}


def _call_template_apply(root: Path, params: dict) -> dict:
    _validate_template_use(root, params, write=False)
    template, draft = _template_draft(root, params)
    return {"template": template, "draft": draft, "saved": False,
            "message_fr": "Brouillon réutilisable prêt ; "
                          "template_montage_create l'ajoute au "
                          "Montage."}


def _call_template_montage(root: Path, params: dict) -> dict:
    from yourcut.communaute.ajouts import empreinte
    from yourcut.community import Catalogue, Refus
    from yourcut.mcp.modes_tools import (_add_clip, _load_project,
                                         _save_project)
    _validate_template_use(root, params, write=True)
    template, draft = _template_draft(root, params)
    installed = None
    if params.get("marketplace_item_id"):
        try:
            installed = Catalogue(root).installer(
                params["marketplace_item_id"], empreinte(template))
        except Refus as exc:
            raise ProductionToolError(
                getattr(exc, "code", "introuvable"),
                str(exc)) from None
    project = _load_project(root)
    episodes = params.get("series_episodes") or 1
    titles = params.get("episode_titles") or []
    clips = []
    if draft.get("kind") == "workflow":
        for episode in range(episodes):
            suffix = f" — ép. {episode + 1}" if episodes > 1 else ""
            for step in draft["steps"]:
                clips.append(_add_clip(project, {
                    "title": step["title"] + suffix,
                    "text": step["task"], "type": "scene",
                    "duration": step["duration"],
                    "source_mode": step["mode"],
                    "params": {"workflow_id": template["id"],
                               "workflow_step": step["title"],
                               "episode": episode + 1}}))
        project.setdefault("workflows", []).append({
            "workflow_id": template["id"], "at": _now_iso(),
            "episodes": episodes,
            "checklist": [{"label": s["task"], "done": False}
                          for s in draft["steps"]]})
    else:
        for episode in range(episodes):
            title = titles[episode] if episode < len(titles) \
                else draft["title"] + (
                    f" — ép. {episode + 1}" if episodes > 1 else "")
            clips.append(_add_clip(project, {
                "title": title, "text": draft.get("text") or "",
                "duration": draft["duration"],
                "source_mode": draft["sourceMode"],
                "params": draft.get("params") or {}}))
    project["activeMode"] = "montage"
    project["revision"] = project.get("revision", 0) + 1
    _save_project(root, project)
    return {"template": template, "clips": clips,
            "clip": clips[0] if clips else None,
            "episodes": episodes, "installed": installed,
            "active_mode": "montage",
            "revision": project["revision"],
            "message_fr": "Réutilisation ajoutée au Montage "
                          "central (clips éditables)."}


# ---------------------------------------------------------------------------
# project_create étendu : réutilisation / série / remplacement / archive
# ---------------------------------------------------------------------------

def _validate_project_create(root: Path, clean: dict) -> None:
    _check_text(clean.get("name"), "name", 200)
    if clean.get("expected_revision") not in (None, 0):
        raise _bad("project_create : expected_revision doit "
                   "valoir 0.")
    if clean.get("reuse_from_project_id"):
        _bundle(root, _check_id(clean["reuse_from_project_id"],
                                "reuse_from_project_id"))
    if clean.get("series_episodes") is not None:
        _check_int(clean["series_episodes"], "series_episodes",
                   1, 20)
        if not clean.get("reuse_from_project_id"):
            raise _bad("series_episodes exige "
                       "reuse_from_project_id (modèle de série).")
    titles = clean.get("episode_titles")
    if titles is not None and (not isinstance(titles, list)
                               or len(titles) > 20
                               or not all(isinstance(t, str)
                                          and 1 <= len(t) <= 200
                                          for t in titles)):
        raise _bad("episode_titles : liste de titres courts.")
    replacements = clean.get("media_replacements")
    if replacements is not None:
        if not clean.get("reuse_from_project_id"):
            raise _bad("media_replacements exige "
                       "reuse_from_project_id.")
        if not isinstance(replacements, dict) \
                or not 1 <= len(replacements) <= 100:
            raise _bad("media_replacements : objet "
                       "{ancien_asset_id: nouvel_asset_id}.")
        _bundle_path, doc = _bundle(
            root, clean["reuse_from_project_id"])
        ids = {str(a.get("id")) for a in doc.get("assets") or []
               if isinstance(a, dict)}
        for old, new in replacements.items():
            _check_id(old, "media_replacements clé")
            _check_id(new, "media_replacements valeur")
            if old not in ids or new not in ids:
                raise ProductionToolError(
                    "asset_not_found",
                    f"Remplacement {old} -> {new} : les deux "
                    "médias doivent exister dans le projet modèle.")
            if old == new:
                raise _bad("media_replacements : ancien et nouveau "
                           "identiques.")
    if clean.get("restore_archive_id"):
        archive = _archive_dir(root, clean["restore_archive_id"])
        if not (archive / "archive-manifest.json").is_file():
            raise ProductionToolError(
                "archive_not_found",
                f"Archive inconnue : {clean['restore_archive_id']}.")


def _archive_dir(root: Path, archive_id: str) -> Path:
    base = Path(root) / ".yourcut-archive"
    if base.is_symlink():
        raise _bad("Dossier d'archive symbolique refusé.")
    base.mkdir(parents=True, exist_ok=True)
    return base / _check_slug(archive_id, "archive_id")


def _copy_bundle(source: Path, target: Path) -> dict:
    entries = {}
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if any(part in (".yourcut-mcp", "__pycache__")
               for part in rel.parts):
            continue
        if path.is_symlink():
            raise ProductionToolError(
                "invalid_bundle",
                "Bundle avec lien symbolique : copie refusée.")
        if path.is_dir():
            continue
        if not path.is_file():
            continue
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        sha = _sha256_file(dest)
        if sha != _sha256_file(path):
            raise ProductionToolError(
                "copy_verify_failed",
                "Copie altérée (hash différent) : abandonnée.")
        entries[rel.as_posix()] = {
            "sha256": sha, "size_bytes": dest.stat().st_size}
    return entries


def _duplicate_project(root: Path, source_id: str, name: str,
                       replacements: Optional[dict]) -> dict:
    source_bundle, source_doc = _bundle(root, source_id)
    slug = re.sub(r"[^a-z0-9]+", "-",
                  name.lower().encode("ascii", "ignore")
                  .decode("ascii")).strip("-")[:40] or "projet"
    target = root / f"{slug}-{secrets.token_hex(4)}.yourcut"
    while target.exists():
        target = root / f"{slug}-{secrets.token_hex(4)}.yourcut"
    tmp = Path(tempfile.mkdtemp(dir=str(root), prefix=".dup-"))
    try:
        entries = _copy_bundle(source_bundle, tmp)
        doc = json.loads((tmp / "yourcut.json").read_text(
            encoding="utf-8"))
        new_project_id = "yc_" + secrets.token_hex(10)
        doc["project_id"] = new_project_id
        doc["name"] = name
        doc["revision"] = 0
        prod = _production(doc)
        prod["reused_from"] = source_id
        prod["archived"] = None
        replaced_clips = 0
        if replacements:
            for timeline in doc.get("timelines") or []:
                if not isinstance(timeline, dict):
                    continue
                for clip in timeline.get("clips") or []:
                    if isinstance(clip, dict) \
                            and clip.get("asset") in replacements:
                        clip["asset"] = replacements[clip["asset"]]
                        replaced_clips += 1
            used = {clip.get("asset")
                    for timeline in doc.get("timelines") or []
                    if isinstance(timeline, dict)
                    for clip in timeline.get("clips") or []
                    if isinstance(clip, dict)}
            doc["assets"] = [
                a for a in doc.get("assets") or []
                if not (isinstance(a, dict)
                        and a.get("id") in replacements
                        and a.get("id") not in used)]
            prod["media_replacements"] = dict(replacements)
        history = doc.get("history")
        if isinstance(history, dict):
            history.setdefault("operations", []).append({
                "id": f"op_reuse_{secrets.token_hex(4)}",
                "revision_after": 0,
                "label": f"Réutilisation du projet {source_id}",
                "created_at": _now_iso()})
        _atomic_write_json(tmp / "yourcut.json", doc)
        os.replace(tmp, target)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"project_id": new_project_id, "name": name,
            "revision": 0, "reused_from": source_id,
            "files_copied": len(entries),
            "media_replacements": replacements or {},
            "clips_replaced": replaced_clips if replacements else 0,
            "settings": doc.get("settings")}


def _call_project_create(root: Path, params: dict) -> dict:
    _validate_project_create(root, params)
    if params.get("restore_archive_id"):
        archive = _archive_dir(root, params["restore_archive_id"])
        manifest = _manifest(archive / "archive-manifest.json")
        source_id = manifest.get("project_id")
        # Restaurer = dupliquer le bundle archivé sous un nouvel id
        # (l'archive reste intacte, réversible).
        staged = root / f".restore-{secrets.token_hex(4)}.yourcut"
        try:
            _copy_bundle(archive / "bundle", staged)
            doc = json.loads((staged / "yourcut.json").read_text(
                encoding="utf-8"))
            doc["project_id"] = "yc_" + secrets.token_hex(10)
            doc["name"] = params["name"]
            doc["revision"] = 0
            _production(doc)["archived"] = None
            _production(doc)["restored_from_archive"] = \
                params["restore_archive_id"]
            _atomic_write_json(staged / "yourcut.json", doc)
            slug = re.sub(r"[^a-z0-9]+", "-",
                          params["name"].lower()).strip("-")[:40] \
                or "projet"
            target = root / f"{slug}-{secrets.token_hex(4)}.yourcut"
            os.replace(staged, target)
        except BaseException:
            shutil.rmtree(staged, ignore_errors=True)
            raise
        return {"project_id": doc["project_id"],
                "name": params["name"], "revision": 0,
                "restored_from_archive":
                    params["restore_archive_id"],
                "archived_project_id": source_id,
                "message_fr": "Archive restaurée comme nouveau "
                              "projet ; l'archive reste intacte."}
    episodes = params.get("series_episodes") or 1
    titles = params.get("episode_titles") or []
    projects = []
    for index in range(episodes):
        name = titles[index] if index < len(titles) else \
            params["name"] + (f" — ép. {index + 1}"
                              if episodes > 1 else "")
        projects.append(_duplicate_project(
            root, params["reuse_from_project_id"], name,
            params.get("media_replacements")))
    result = dict(projects[0])
    result["projects"] = projects
    result["episodes"] = episodes
    result["message_fr"] = (
        f"{episodes} projet(s) créé(s) par réutilisation du "
        "modèle (médias copiés et vérifiés par hash"
        + (", remplacements médias appliqués aux clips"
           if params.get("media_replacements") else "")
        + ").")
    return result


def _validate_snapshot_archive(root: Path, clean: dict) -> None:
    _require_project_args(root, clean)
    _check_id(clean.get("label"), "label")
    if clean.get("destination") != "archive":
        raise _bad("destination=archive requis.")


def _call_snapshot_archive(root: Path, params: dict) -> dict:
    _validate_snapshot_archive(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    archive_id = re.sub(r"[^a-z0-9_\-]", "-",
                        f"{params['project_id']}-{params['label']}"
                        f"-rev{doc.get('revision')}".lower())[:64]
    archive = _archive_dir(root, archive_id)
    if archive.exists():
        manifest = _manifest(archive / "archive-manifest.json")
        return {"project_id": params["project_id"],
                "archive_id": archive_id, "replayed": True,
                "files": len(manifest.get("files") or {}),
                "message_fr": "Archive déjà présente à cette "
                              "révision : aucun écrasement."}
    tmp = Path(tempfile.mkdtemp(dir=str(archive.parent),
                                prefix=".archive-"))
    try:
        entries = _copy_bundle(bundle, tmp / "bundle")
        manifest = {"format": "yourcut.archive/1",
                    "archive_id": archive_id,
                    "project_id": params["project_id"],
                    "label": params["label"],
                    "revision": doc.get("revision"),
                    "created_at": _now_iso(), "files": entries,
                    "total_bytes": sum(
                        e["size_bytes"] for e in entries.values())}
        manifest["manifest_sha256"] = hashlib.sha256(json.dumps(
            {k: v for k, v in manifest.items()
             if k != "created_at"}, sort_keys=True).encode()
        ).hexdigest()
        _atomic_write_json(tmp / "archive-manifest.json", manifest)
        os.replace(tmp, archive)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    prod = _production(doc)
    prod["archived"] = {"archive_id": archive_id,
                        "label": params["label"],
                        "at": _now_iso(),
                        "revision": doc.get("revision")}
    revision = _save_doc(bundle, doc,
                         f"Archivage projet {params['label']}")
    return {"project_id": params["project_id"],
            "archive_id": archive_id, "replayed": False,
            "files": len(entries),
            "total_bytes": manifest["total_bytes"],
            "manifest_sha256": manifest["manifest_sha256"],
            "revision": revision,
            "message_fr": "Projet terminé archivé (copie "
                          "vérifiée par hash + manifeste) ; "
                          "restaurer avec project_create "
                          "restore_archive_id=<archive_id>."}


# ---------------------------------------------------------------------------
# Packages d'échange locaux (Cinema4D/Unreal/gestion/DAM/production)
# ---------------------------------------------------------------------------

def _referenced_media(bundle: Path, doc: dict,
                      timeline_id=None) -> list:
    timelines = doc.get("timelines") or []
    if timeline_id:
        timelines = [t for t in timelines
                     if isinstance(t, dict)
                     and t.get("id") == timeline_id]
    referenced = {clip.get("asset")
                  for timeline in timelines
                  if isinstance(timeline, dict)
                  for clip in timeline.get("clips") or []
                  if isinstance(clip, dict)}
    if not referenced:
        return []
    media = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict) \
                or asset.get("id") not in referenced:
            continue
        source = _asset_file(bundle, asset)
        if source is None or len(media) >= 50:
            continue
        media.append({"asset_id": asset.get("id"),
                      "kind": asset.get("kind"),
                      "source": source})
    return media


def _wave6_media(bundle: Path, doc: dict, timeline_id=None) -> list:
    """Médias du paquet wave6 : référencés par la timeline, sinon
    tous les médias présents (stems/séquence exigent le fichier)."""
    timelines = doc.get("timelines") or []
    if timeline_id:
        timelines = [t for t in timelines
                     if isinstance(t, dict)
                     and t.get("id") == timeline_id]
    referenced = {(clip.get("asset") or clip.get("asset_id"))
                  for timeline in timelines
                  if isinstance(timeline, dict)
                  for clip in timeline.get("clips") or []
                  if isinstance(clip, dict)}
    media = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        if referenced and asset.get("id") not in referenced:
            continue
        source = _asset_file(bundle, asset)
        if source is None or len(media) >= 50:
            continue
        media.append({"asset_id": asset.get("id"),
                      "kind": asset.get("kind"),
                      "display_name": asset.get("display_name"),
                      "source": source})
    return media


def _validate_export_handoff(root: Path, clean: dict) -> None:
    bundle, doc = _require_project_args(root, clean)
    if clean.get("format") not in HANDOFF_FORMATS:
        raise _bad("format handoff inconnu.")
    from yourcut.mcp.handoff_wave6 import (
        TARGETS as _W6_TARGETS, HandoffError, validate_requirements)
    if clean.get("format") in _W6_TARGETS:
        try:
            validate_requirements(
                clean["format"],
                _wave6_media(bundle, doc, clean.get("timeline_id")))
        except HandoffError as exc:
            raise ProductionToolError(exc.code, exc.message_fr) \
                from None
    if clean.get("format") in ("dcp_local", "imf_local") \
            and not _referenced_media(
                bundle, doc, clean.get("timeline_id")):
        raise ProductionToolError(
            "asset_not_found",
            "Aucun média de timeline présent dans le bundle : "
            "package DCP/IMF local sans essence refusé avant "
            "approbation.")


def _call_z08_export(root: Path, bundle: Path, doc: dict,
                     params: dict) -> dict:
    """wave2-z08 : 1145/1146 package local, 1300 scène locale."""
    from yourcut.mcp.wave2_z08 import (
        build_blender_local_package, build_cinema_local_package)
    fmt = params["format"]
    package_id = f"{fmt}_{secrets.token_hex(8)}"
    try:
        if fmt == "blender_local":
            store = _load_json(root / ".yourcut-scene3d.json", {})
            scene = {}
            if isinstance(store, dict):
                scene = (store.get("projects") or {}).get(
                    params["project_id"]) or {}
            result = build_blender_local_package(
                bundle, doc, scene, package_id)
        else:
            settings = doc.get("settings") or {}
            fps_doc = settings.get("fps") or {}
            fps = (fps_doc.get("num", 24)
                   / max(1, fps_doc.get("den", 1))) \
                if isinstance(fps_doc, dict) else 24
            end_ticks = 0
            for timeline in doc.get("timelines") or []:
                if not isinstance(timeline, dict):
                    continue
                if params.get("timeline_id") and \
                        timeline.get("id") != params["timeline_id"]:
                    continue
                for clip in timeline.get("clips") or []:
                    if isinstance(clip, dict):
                        end_ticks = max(
                            end_ticks,
                            (clip.get("start_ticks") or 0)
                            + (clip.get("duration_ticks") or 0))
            result = build_cinema_local_package(
                bundle, doc, fmt, package_id,
                _referenced_media(bundle, doc,
                                  params.get("timeline_id")),
                end_ticks / TICKS_PER_SECOND or 1.0, float(fps))
    except ValueError as exc:
        raise ProductionToolError(
            "export_verify_failed", str(exc)) from None
    return {"project_id": params["project_id"], **result}


def _call_export_handoff(root: Path, params: dict) -> dict:
    _validate_export_handoff(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    fmt = params["format"]
    if fmt in ("dcp_local", "imf_local", "blender_local"):
        return _call_z08_export(root, bundle, doc, params)
    from yourcut.mcp.handoff_wave6 import TARGETS as _W6_TARGETS
    if fmt in _W6_TARGETS:
        # wave6 HANDOFF 1294-1299/1301/1302 : paquet formats
        # ouverts généré puis relu/validé par mesure.
        from yourcut.mcp.handoff_wave6 import (
            HandoffError, build_package)
        timelines = doc.get("timelines") or []
        if params.get("timeline_id"):
            timelines = [t for t in timelines
                         if isinstance(t, dict)
                         and t.get("id") == params["timeline_id"]]
        package_id = f"{fmt}_{secrets.token_hex(8)}"
        try:
            result = build_package(
                fmt, bundle, doc, timelines,
                _wave6_media(bundle, doc, params.get("timeline_id")),
                bundle / "exports" / package_id, package_id)
        except HandoffError as exc:
            raise ProductionToolError(exc.code, exc.message_fr) \
                from None
        return {"project_id": params["project_id"], **result}
    package_id = f"{fmt}_{secrets.token_hex(8)}"
    package = bundle / "exports" / package_id
    package.mkdir(parents=True, exist_ok=False)
    timelines = doc.get("timelines") or []
    if params.get("timeline_id"):
        timelines = [t for t in timelines
                     if isinstance(t, dict)
                     and t.get("id") == params["timeline_id"]]
    referenced = {clip.get("asset")
                  for timeline in timelines
                  if isinstance(timeline, dict)
                  for clip in timeline.get("clips") or []
                  if isinstance(clip, dict)}
    media_entries, total = [], 0
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict) \
                or (referenced and asset.get("id")
                    not in referenced):
            continue
        source = _asset_file(bundle, asset)
        if source is None or len(media_entries) >= 50:
            continue
        sha = _sha256_file(source)
        target = package / "media" / f"{sha}{source.suffix.lower()}"
        _copy_verified(source, target, sha)
        media_entries.append({
            "asset_id": asset.get("id"), "kind": asset.get("kind"),
            "display_name": asset.get("display_name"),
            "sha256": sha, "declared_sha256": _asset_sha(asset),
            "file": f"media/{target.name}",
            "size_bytes": target.stat().st_size})
        total += target.stat().st_size
    _store, board = _production_board(root, params["project_id"])
    tasks = [c for c in board["comments"]
             if isinstance(c, dict) and c.get("kind") in (
                 "task", "checklist", "idea", "script",
                 "storyboard", "character", "location",
                 "resource")]
    scene3d = _load_json(root / ".yourcut-scene3d.json", {})
    manifest = {
        "format": f"yourcut.handoff.{fmt}/1",
        "package_id": package_id, "project_id": params["project_id"],
        "project_name": doc.get("name"),
        "revision": doc.get("revision"),
        "settings": doc.get("settings"),
        "timelines": timelines, "media": media_entries,
        "production_entries": tasks,
        "scene3d": (scene3d.get("projects") or {}).get(
            params["project_id"]) if isinstance(scene3d, dict)
        else None,
        "created_at": _now_iso(),
        "note_fr": "Package d'échange local YourCut : manifeste "
                   "JSON + médias par hash. Pas un fichier "
                   "propriétaire natif, aucun envoi externe."}
    _atomic_write_json(package / "manifest.json", manifest)
    files = [{"file": "manifest.json",
              "sha256": _sha256_file(package / "manifest.json"),
              "size_bytes": (package / "manifest.json").stat()
              .st_size}]
    if fmt == "project_mgmt":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "kind", "title", "status",
                         "assignee", "due", "priority"])
        for task in tasks:
            fields = task.get("fields") or {}
            writer.writerow([task.get("comment_id"),
                             task.get("kind"), task.get("text"),
                             task.get("status"),
                             fields.get("assignee"),
                             fields.get("due"),
                             task.get("priority")])
        (package / "tasks.csv").write_text(buffer.getvalue(),
                                           encoding="utf-8")
        files.append({"file": "tasks.csv",
                      "sha256": _sha256_file(package / "tasks.csv"),
                      "size_bytes": (package / "tasks.csv").stat()
                      .st_size})
    after_effects = None
    if fmt == "after_effects":
        # 1293 wave2-z15 : pont local manifeste + JSX + SRT,
        # pas un .aep, Adobe jamais lancé.
        from yourcut.mcp.local_fallback_z15 import (
            after_effects_bridge)
        bridge = after_effects_bridge(doc, timelines,
                                      media_entries)
        (package / "after-effects-bridge.jsx").write_text(
            bridge["jsx"], encoding="utf-8")
        files.append({
            "file": "after-effects-bridge.jsx",
            "sha256": _sha256_file(
                package / "after-effects-bridge.jsx"),
            "size_bytes": (package
                           / "after-effects-bridge.jsx").stat()
            .st_size})
        if bridge["srt"]:
            (package / "captions.srt").write_text(
                bridge["srt"], encoding="utf-8")
            files.append({
                "file": "captions.srt",
                "sha256": _sha256_file(package / "captions.srt"),
                "size_bytes": (package / "captions.srt").stat()
                .st_size})
        after_effects = {
            "matrix_id": 1293, "fallback": "local",
            "aep_file": False, "adobe_app_launched": False,
            "dynamic_link": False,
            "compositions": bridge["compositions"],
            "layers": bridge["layers"],
            "captions": bridge["captions"],
            "jsx_file": "after-effects-bridge.jsx",
            "note_fr": ("Package pont local : manifeste + JSX "
                        "ExtendScript + SRT séparé. Pas un "
                        "fichier .aep, application Adobe jamais "
                        "lancée, pas de Dynamic Link ; exécution "
                        "du JSX manuelle par l'utilisateur "
                        "licencié, non prouvée dans After "
                        "Effects réel.")}
    readme = {
        "after_effects": "Pont YourCut local (1293) : ce "
                         "package n'est pas un fichier .aep. "
                         "Dans After Effects licencié, File > "
                         "Scripts > Run Script File > "
                         "after-effects-bridge.jsx recrée la "
                         "composition et importe media/ ; "
                         "captions.srt reste séparé, jamais "
                         "brûlé. Aucun Dynamic Link.",
        "cinema4d": "Importer les médias et reconstruire la "
                    "scène depuis manifest.json (timelines, "
                    "clips, scene3d).",
        "unreal": "Importer les médias dans le Content Browser "
                  "et la séquence depuis manifest.json.",
        "project_mgmt": "Importer tasks.csv dans l'outil de "
                        "gestion de projet (colonnes id/kind/"
                        "title/status/assignee/due).",
        "dam": "Ingérer manifest.json + media/ dans le DAM "
               "(hash SHA-256 par média).",
        "production": "Manifeste de production complet "
                      "(entrées board + timelines + médias).",
    }[fmt]
    (package / "README.txt").write_text(readme + "\n",
                                        encoding="utf-8")
    files.append({"file": "README.txt",
                  "sha256": _sha256_file(package / "README.txt"),
                  "size_bytes": (package / "README.txt").stat()
                  .st_size})
    return {"project_id": params["project_id"], "format": fmt,
            "package_id": package_id, "files": files,
            "media": media_entries, "media_total_bytes": total,
            "production_entries": len(tasks),
            **({"after_effects": after_effects}
               if after_effects else {}),
            "message_fr": "Package d'échange local écrit dans "
                          "le bundle (exports/), hash vérifiés ; "
                          "aucun envoi externe."}


# ---------------------------------------------------------------------------
# Media Encoder (file locale) / Pro Tools / Logic Pro (stems)
# ---------------------------------------------------------------------------

def _validate_render_batch(root: Path, clean: dict) -> None:
    _require_project_args(root, clean)
    items = clean.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 8:
        raise _bad("items : 1 à 8 rendus.")
    for item in items:
        if not isinstance(item, dict) \
                or not isinstance(item.get("preset_id"), str):
            raise _bad("items[] : preset_id requis.")


_AME_PRESETS = {"yourcut-shorts": "H.264 - Match Source - "
                "High bitrate (9:16)",
                "shorts-1080x1920-30": "H.264 - Match Source - "
                "High bitrate (9:16)",
                "yourcut-youtube-1080p": "YouTube 1080p Full HD",
                "youtube-1080p": "YouTube 1080p Full HD",
                "yourcut-youtube-4k": "YouTube 2160p 4K Ultra HD",
                "youtube-4k": "YouTube 2160p 4K Ultra HD",
                "yourcut-youtube-8k": "YouTube 4320p 8K Ultra HD",
                "youtube-8k": "YouTube 4320p 8K Ultra HD"}


def _call_render_batch(root: Path, params: dict) -> dict:
    _validate_render_batch(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    queue_id = f"ame_{secrets.token_hex(8)}"
    queue_dir = bundle / "exports" / "media-encoder-queue"
    queue_dir.mkdir(parents=True, exist_ok=True)
    jobs = []
    for index, item in enumerate(params["items"]):
        jobs.append({
            "job_id": f"{queue_id}-{index + 1}",
            "preset_id": item["preset_id"],
            "ame_preset": _AME_PRESETS.get(
                item["preset_id"],
                "H.264 - Match Source - High bitrate"),
            "timeline_id": item.get("timeline_id"),
            "width": item.get("width"), "height": item.get("height"),
            "status": "queued"})
    manifest = {"format": "yourcut.media-encoder-queue/1",
                "queue_id": queue_id,
                "project_id": params["project_id"],
                "revision": doc.get("revision"),
                "created_at": _now_iso(), "jobs": jobs,
                "note_fr": "File d'attente dossier surveillé "
                           "locale ; Adobe Media Encoder n'est "
                           "ni lancé ni contacté."}
    target = queue_dir / f"{queue_id}.json"
    _atomic_write_json(target, manifest)
    return {"project_id": params["project_id"],
            "encoder": "media_encoder", "queue_id": queue_id,
            "jobs": jobs, "total": len(jobs),
            "queue_file_sha256": _sha256_file(target),
            "message_fr": "File Media Encoder locale écrite "
                          "(dossier surveillé du bundle) ; aucun "
                          "envoi Adobe."}


def _validate_audio_handoff(root: Path, clean: dict) -> None:
    _bundle_path, doc = _require_project_args(root, clean)
    if clean.get("handoff_target") not in ("pro_tools",
                                           "logic_pro"):
        raise _bad("handoff_target : pro_tools/logic_pro.")
    if not any(isinstance(a, dict) and a.get("kind") == "audio"
               for a in doc.get("assets") or []):
        raise ProductionToolError(
            "asset_not_found",
            "Aucun média audio dans le projet : stems impossibles.")


def _call_audio_handoff(root: Path, params: dict) -> dict:
    _validate_audio_handoff(root, params)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise ProductionToolError(
            "write_not_available",
            "ffmpeg introuvable : stems non produits.")
    target_name = params["handoff_target"]
    package_id = f"{target_name}_{secrets.token_hex(8)}"
    package = bundle / "exports" / package_id
    (package / "stems").mkdir(parents=True, exist_ok=False)
    clips_by_asset: dict[str, list] = {}
    for timeline in doc.get("timelines") or []:
        if isinstance(timeline, dict):
            for clip in timeline.get("clips") or []:
                if isinstance(clip, dict) and clip.get("asset"):
                    clips_by_asset.setdefault(
                        clip["asset"], []).append({
                            "clip_id": clip.get("id"),
                            "track": clip.get("track"),
                            "start_s": (clip.get("start_ticks") or 0)
                            / TICKS_PER_SECOND})
    stems = []
    for asset in doc.get("assets") or []:
        if not isinstance(asset, dict) \
                or asset.get("kind") != "audio":
            continue
        source = _asset_file(bundle, asset)
        if source is None:
            continue
        stem = package / "stems" / f"{asset['id']}.wav"
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-i", str(source),
             "-vn", "-ar", "48000", "-ac", "2",
             "-c:a", "pcm_s24le", str(stem)],
            capture_output=True, text=True, timeout=300,
            check=False)
        if proc.returncode != 0 or not stem.is_file():
            raise ProductionToolError(
                "engine_failed",
                f"Stem {asset['id']} : transcodage ffmpeg "
                "échoué, package abandonné.")
        stems.append({"asset_id": asset["id"],
                      "display_name": asset.get("display_name"),
                      "file": f"stems/{stem.name}",
                      "sha256": _sha256_file(stem),
                      "size_bytes": stem.stat().st_size,
                      "sample_rate": 48000, "bit_depth": 24,
                      "clips": clips_by_asset.get(asset["id"], [])})
    manifest = {"format": f"yourcut.handoff.{target_name}/1",
                "package_id": package_id,
                "project_id": params["project_id"],
                "revision": doc.get("revision"),
                "stems": stems, "created_at": _now_iso(),
                "note_fr": "Stems WAV 48 kHz/24 bits + manifeste "
                           "de session (pistes, positions). Pas "
                           "une session propriétaire native, "
                           "aucun envoi externe."}
    _atomic_write_json(package / "session-manifest.json", manifest)
    return {"project_id": params["project_id"],
            "handoff_target": target_name,
            "package_id": package_id, "stems": stems,
            "total": len(stems),
            "message_fr": "Package audio local écrit dans le "
                          "bundle (exports/) : stems WAV vérifiés "
                          "par hash."}


# ---------------------------------------------------------------------------
# Illustrator bridge (SVG éditable) / Photoshop PSD local (1291)
# / estimation calibrée
# ---------------------------------------------------------------------------

def _call_photoshop_bridge(root: Path, params: dict,
                           validated: dict) -> dict:
    """1291 : composite importé + calques PSD parsés localement.

    Photoshop n'est ni lancé ni contacté ; smart objects,
    texte et effets ne sont pas décodés (rapport de pertes).
    """
    from yourcut.core.assets import AssetRegistry
    from yourcut.mcp.agent_loop import INBOX_DIRNAME
    from yourcut.mcp.asset_import import (AssetImportError,
                                          execute_import)
    from yourcut.mcp.wave2_z08 import parse_psd_layers
    registry = AssetRegistry(root / INBOX_DIRNAME
                             / "asset-registry")
    source = registry.resolve_for_engine(
        params["asset_id"], project_id=params["project_id"])
    try:
        parsed = parse_psd_layers(Path(source).read_bytes())
    except (OSError, ValueError) as exc:
        raise ProductionToolError(
            "asset_undecodable",
            f"PSD illisible localement : {exc}") from None
    try:
        result = execute_import(root, validated)
    except AssetImportError as exc:
        raise ProductionToolError(exc.code, exc.message_fr) \
            from None
    bundle, doc = _bundle(root, params["project_id"])
    out_dir = bundle / "exports" / "photoshop"
    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / f"{params['asset_id']}_composite.png"
    with tempfile.TemporaryDirectory(prefix="yc-psd-") as tmp:
        staged = Path(tmp) / "composite.png"
        proc = subprocess.run(
            [shutil.which("ffmpeg"), "-v", "error", "-y",
             "-i", str(source), "-frames:v", "1", str(staged)],
            capture_output=True, text=True, timeout=120,
            check=False)
        if proc.returncode != 0 or not staged.is_file() \
                or staged.read_bytes()[:8] \
                != b"\x89PNG\r\n\x1a\n":
            raise ProductionToolError(
                "engine_failed",
                "Composite PSD non décodable par ffmpeg ; "
                "import conservé, pont PSD non publié.")
        shutil.copyfile(staged, png_path)
    pertes = [
        "smart objects, texte éditable et effets de calque "
        "non décodés (métadonnées de calques seulement)",
        "pixels par calque non extraits : composite aplati "
        "PNG + nom/bornes/opacité/visibilité/blend par calque",
        "Photoshop non lancé, aucun envoi Adobe",
    ]
    layers_payload = {
        "format": "yourcut.photoshop-psd-local/1",
        "matrice_id": 1291, "asset_id": params["asset_id"],
        "width": parsed["width"], "height": parsed["height"],
        "channels": parsed["channels"], "depth": parsed["depth"],
        "color_mode": parsed["color_mode"],
        "layers": parsed["layers"], "pertes_fr": pertes,
        "photoshop_lance": False, "created_at": _now_iso()}
    layers_path = out_dir / f"{params['asset_id']}_layers.json"
    _atomic_write_json(layers_path, layers_payload)
    bridge = {
        "matrice_id": 1291, "photoshop_lance": False,
        "width": parsed["width"], "height": parsed["height"],
        "layers": parsed["layers"],
        "layers_file": f"exports/photoshop/{layers_path.name}",
        "layers_sha256": _sha256_file(layers_path),
        "composite_file":
            f"exports/photoshop/{png_path.name}",
        "composite_sha256": _sha256_file(png_path),
        "composite_size_bytes": png_path.stat().st_size,
        "pertes_fr": pertes,
        "note_fr": "Pont PSD local : composite PNG décodé "
                   "par ffmpeg + calques parsés dans le "
                   "bundle ; aller-retour par fichier local, "
                   "Photoshop non lancé."}
    asset = _asset(doc, params["asset_id"])
    _storage(asset)["photoshop_bridge"] = {
        k: bridge[k] for k in
        ("layers_file", "layers_sha256", "composite_file",
         "composite_sha256", "composite_size_bytes")}
    _storage(asset)["photoshop_bridge"]["at"] = _now_iso()
    _atomic_write_json(bundle / "yourcut.json", doc)
    result["photoshop_bridge"] = bridge
    return result


def _validate_asset_import_bridge(root: Path, clean: dict) -> dict:
    from yourcut.mcp.asset_import import (AssetImportError,
                                          validate_import)
    bridge = clean.get("bridge")
    if clean.get("assets") is not None:
        raise _bad(f"bridge={bridge} : un seul asset à la fois.")
    try:
        validated = validate_import(root, {
            k: v for k, v in clean.items() if k != "bridge"})
    except AssetImportError as exc:
        raise ProductionToolError(exc.code, exc.message_fr) from None
    from yourcut.core.assets import AssetRegistry
    from yourcut.mcp.agent_loop import INBOX_DIRNAME
    registry = AssetRegistry(root / INBOX_DIRNAME / "asset-registry")
    try:
        asset = registry.get(clean["asset_id"],
                             project_id=clean["project_id"])
    except Exception:
        raise ProductionToolError(
            "asset_not_found",
            f"Asset {bridge} non déposé pour ce projet.") \
            from None
    expected = "illustrator" if bridge == "illustrator" else "psd"
    if asset.format != expected:
        raise ProductionToolError(
            "asset_kind_mismatch",
            f"bridge={bridge} exige un fichier {expected} "
            f"(format déposé : {asset.format}).")
    if bridge == "illustrator" \
            and shutil.which("pdftocairo") is None:
        raise ProductionToolError(
            "write_not_available",
            "pdftocairo introuvable : pont SVG Illustrator non "
            "branché ici, rien n'est importé.")
    if bridge == "photoshop":
        if shutil.which("ffmpeg") is None:
            raise ProductionToolError(
                "write_not_available",
                "ffmpeg introuvable : composite PSD non "
                "décodable ici, rien n'est importé.")
        from yourcut.mcp.wave2_z08 import parse_psd_layers
        source = registry.resolve_for_engine(
            clean["asset_id"], project_id=clean["project_id"])
        if Path(source).stat().st_size > 256 * 1024 * 1024:
            raise _bad("PSD de plus de 256 Mio : pont local "
                       "refusé par borne.")
        try:
            parse_psd_layers(Path(source).read_bytes())
        except (OSError, ValueError) as exc:
            raise ProductionToolError(
                "asset_undecodable",
                f"PSD illisible localement : {exc}") from None
    return validated


def _call_asset_import_bridge(root: Path, params: dict) -> dict:
    from yourcut.core.assets import AssetRegistry
    from yourcut.mcp.agent_loop import INBOX_DIRNAME
    from yourcut.mcp.asset_import import (AssetImportError,
                                          execute_import)
    validated = _validate_asset_import_bridge(root, dict(params))
    if params.get("bridge") == "photoshop":
        return _call_photoshop_bridge(root, params, validated)
    try:
        result = execute_import(root, validated)
    except AssetImportError as exc:
        raise ProductionToolError(exc.code, exc.message_fr) from None
    registry = AssetRegistry(root / INBOX_DIRNAME / "asset-registry")
    source = registry.resolve_for_engine(
        params["asset_id"], project_id=params["project_id"])
    bundle, doc = _bundle(root, params["project_id"])
    out_dir = bundle / "exports" / "illustrator"
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / f"{params['asset_id']}.svg"
    with tempfile.TemporaryDirectory(prefix="yc-ai-svg-") as tmp:
        staged = Path(tmp) / "page.svg"
        proc = subprocess.run(
            [shutil.which("pdftocairo"), "-svg", "-f", "1",
             "-l", "1", str(source), str(staged)],
            capture_output=True, text=True, timeout=120,
            check=False)
        if proc.returncode != 0 or not staged.is_file() \
                or b"<svg" not in staged.read_bytes()[:4096]:
            raise ProductionToolError(
                "engine_failed",
                "Conversion SVG Illustrator échouée ; import "
                "raster conservé, pont SVG non publié.")
        shutil.copyfile(staged, svg_path)
    svg_sha = _sha256_file(svg_path)
    asset = _asset(doc, params["asset_id"])
    _storage(asset)["illustrator_bridge"] = {
        "svg_file": f"exports/illustrator/{svg_path.name}",
        "svg_sha256": svg_sha,
        "svg_size_bytes": svg_path.stat().st_size,
        "at": _now_iso()}
    _atomic_write_json(bundle / "yourcut.json", doc)
    result["illustrator_bridge"] = {
        "svg_sha256": svg_sha,
        "svg_size_bytes": svg_path.stat().st_size,
        "editable": True,
        "note_fr": "SVG éditable (page 1) écrit dans le bundle "
                   "à côté du raster timeline ; aller-retour "
                   "Illustrator par fichier local, aucun "
                   "envoi Adobe."}
    return result


def _validate_estimate(root: Path, clean: dict) -> None:
    if not isinstance(clean.get("preset_id"), str):
        raise _bad("preset_id requis.")
    if (clean.get("duration_ms") is None) == \
            (clean.get("project_id") is None):
        raise _bad("duration_ms ou project_id, exactement un.")
    if clean.get("sample_seconds") is not None:
        _check_num(clean["sample_seconds"], "sample_seconds",
                   0.5, 10)
    if shutil.which("ffmpeg") is None:
        raise ProductionToolError(
            "write_not_available",
            "ffmpeg introuvable : calibration mesurée impossible, "
            "estimation non calibrée via l'appel sans calibrate.")


def _call_estimate(root: Path, params: dict) -> dict:
    _validate_estimate(root, params)
    from yourcut.core.read_tools import ReadTools
    from yourcut.mcp.registry_tools import _resolve_preset
    try:
        preset = _resolve_preset(root, params["preset_id"])
    except Exception as exc:
        raise ProductionToolError(
            getattr(exc, "code", "invalid_argument"),
            getattr(exc, "message_fr", str(exc))) from None
    if params.get("duration_ms") is not None:
        duration_s = params["duration_ms"] / 1000
        source = "duration_ms"
    else:
        timeline = ReadTools(root).timeline_get(
            {"project_id": params["project_id"]})
        duration_s = float(timeline["duration_s"])
        source = "timeline du projet"
    width = params.get("width") or getattr(preset, "width", 1920)
    height = params.get("height") or getattr(preset, "height", 1080)
    fps = float(params.get("fps") or 30)
    sample_s = float(params.get("sample_seconds") or 2)
    # Benchmark réel borné : encodage testsrc à la résolution du
    # preset (plafonnée 1280x720 pour rester rapide), chronométré.
    bench_w = min(int(width), 1280)
    bench_h = min(int(height), 720)
    bench_w -= bench_w % 2
    bench_h -= bench_h % 2
    started = time.perf_counter()
    proc = subprocess.run(
        [shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi",
         "-i", f"testsrc=size={bench_w}x{bench_h}:rate={fps:g}"
               f":duration={sample_s:g}",
         "-c:v", "mpeg4", "-q:v", "5", "-f", "null", "-"],
        capture_output=True, text=True, timeout=120, check=False)
    elapsed = max(time.perf_counter() - started, 0.001)
    if proc.returncode != 0:
        raise ProductionToolError(
            "engine_failed",
            "Benchmark ffmpeg échoué : calibration abandonnée.")
    bench_mpix_frames = bench_w * bench_h / 1e6 * fps * sample_s
    throughput = bench_mpix_frames / elapsed
    target_mpix_frames = width * height / 1e6 * fps * duration_s
    passes = getattr(preset, "passes", 1)
    estimate = target_mpix_frames / throughput * passes
    return {"preset_id": preset.id, "duration_s": duration_s,
            "duration_source": source, "width": width,
            "height": height, "fps": fps, "passes": passes,
            "calibrated": True,
            "benchmark": {"width": bench_w, "height": bench_h,
                          "sample_seconds": sample_s,
                          "elapsed_seconds": round(elapsed, 3),
                          "megapixel_frames_per_second":
                              round(throughput, 2),
                          "encoder": "mpeg4 (proxy de mesure)"},
            "estimated_seconds_min": round(estimate * 0.7, 1),
            "estimated_seconds_max": round(estimate * 1.6, 1),
            "estimated_seconds": round(estimate, 1),
            "assumptions_fr": [
                "calibration mesurée sur cet appareil (benchmark "
                "ffmpeg borné, chronométré)",
                "effets/décodage source non modélisés : "
                "intervalle x0,7 à x1,6 autour de l'estimation"]}


# ---------------------------------------------------------------------------
# Lottie timeline : renderer local formes/solides + clip + WebM
# ---------------------------------------------------------------------------

def _validate_lottie_timeline(root: Path, clean: dict) -> dict:
    _require_project_args(root, clean)
    _check_id(clean.get("asset_id"), "asset_id")
    if not _SHA_RE.match(str(clean.get("sha256") or "")):
        raise _bad("sha256 : 64 hexadécimaux requis.")
    if clean.get("track") not in (None, "V1", "V2", "V3"):
        raise _bad("track : V1/V2/V3.")
    if clean.get("start_ms") is not None:
        _check_int(clean["start_ms"], "start_ms", 0, 86400000)
    for key, maxi in (("width", 1920), ("height", 1920),
                      ("fps", 60)):
        if clean.get(key) is not None:
            _check_int(clean[key], key, 16 if key != "fps" else 1,
                       maxi)
    from yourcut.core.assets import AssetError, AssetRegistry
    from yourcut.mcp.agent_loop import INBOX_DIRNAME
    registry = AssetRegistry(root / INBOX_DIRNAME / "asset-registry")
    try:
        asset = registry.get(clean["asset_id"],
                             project_id=clean["project_id"])
    except AssetError:
        raise ProductionToolError(
            "asset_not_found",
            "Asset Lottie non déposé pour ce projet (CLI locale : "
            "yourcut import deposit --kind lottie).") from None
    if asset.kind != "lottie":
        raise ProductionToolError(
            "asset_kind_mismatch",
            f"Asset déposé en kind {asset.kind!r}, 'lottie' "
            "requis.")
    if asset.sha256 != _SHA_RE.match(clean["sha256"]).group(1):
        raise ProductionToolError(
            "asset_hash_mismatch",
            "Hash déclaré différent du contenu déposé : refusé.")
    return clean


def _lottie_document(source: Path) -> dict:
    data = source.read_bytes()
    if data.startswith(b"PK\x03\x04"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = [n for n in archive.namelist()
                     if n.endswith(".json")
                     and "manifest" not in n.lower()]
            if not names:
                raise ProductionToolError(
                    "asset_undecodable",
                    "dotLottie sans animation JSON lisible.")
            data = archive.read(sorted(names)[0])
    try:
        doc = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ProductionToolError(
            "asset_undecodable",
            "Lottie JSON illisible.") from None
    if not isinstance(doc, dict) \
            or not isinstance(doc.get("layers"), list):
        raise ProductionToolError(
            "asset_undecodable",
            "Lottie sans calques (layers) : rendu refusé.")
    return doc


def _lottie_value(prop: Any, frame: float, default: Any) -> Any:
    if not isinstance(prop, dict):
        return default
    value = prop.get("k", default)
    if prop.get("a") and isinstance(value, list) and value \
            and isinstance(value[0], dict) and "t" in value[0]:
        keys = sorted(value, key=lambda k: k.get("t", 0))
        if frame <= keys[0]["t"]:
            return keys[0].get("s", default)
        for prev, nxt in zip(keys, keys[1:]):
            if prev["t"] <= frame <= nxt["t"]:
                start = prev.get("s", default)
                end = prev.get("e", nxt.get("s", default))
                if prev.get("h"):
                    return start
                span = max(nxt["t"] - prev["t"], 1e-9)
                ratio = (frame - prev["t"]) / span
                if isinstance(start, list) \
                        and isinstance(end, list):
                    return [s + (e - s) * ratio
                            for s, e in zip(start, end)]
                if isinstance(start, (int, float)) \
                        and isinstance(end, (int, float)):
                    return start + (end - start) * ratio
                return start
        return keys[-1].get("s", default)
    return value


def _png_bytes(width: int, height: int,
               pixels: bytearray) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data \
            + struct.pack(">I", zlib.crc32(kind + data)
                          & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + bytes(
        pixels[y * width * 4:(y + 1) * width * 4])
        for y in range(height))
    return b"\x89PNG\r\n\x1a\n" \
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                     8, 6, 0, 0, 0)) \
        + chunk(b"IDAT", zlib.compress(raw, 6)) \
        + chunk(b"IEND", b"")


def _blend(pixels: bytearray, width: int, height: int,
           x: int, y: int, rgba: tuple) -> None:
    if not (0 <= x < width and 0 <= y < height):
        return
    index = (y * width + x) * 4
    alpha = rgba[3] / 255
    for channel in range(3):
        pixels[index + channel] = int(
            rgba[channel] * alpha
            + pixels[index + channel] * (1 - alpha))
    pixels[index + 3] = max(pixels[index + 3], rgba[3])


def _render_lottie_frame(doc: dict, frame: float, width: int,
                         height: int) -> tuple[bytes, dict]:
    comp_w = float(doc.get("w") or width)
    comp_h = float(doc.get("h") or height)
    scale_x, scale_y = width / comp_w, height / comp_h
    pixels = bytearray(width * height * 4)
    drawn = {"solids": 0, "shapes": 0, "skipped": 0}
    for layer in reversed(doc.get("layers") or []):
        if not isinstance(layer, dict):
            continue
        if not (float(layer.get("ip", 0)) <= frame
                < float(layer.get("op", 10 ** 9))):
            continue
        transform = layer.get("ks") or {}
        opacity = _lottie_value(transform.get("o"), frame, 100)
        if isinstance(opacity, list):
            opacity = opacity[0] if opacity else 100
        alpha = max(0, min(255, int(float(opacity) / 100 * 255)))
        position = _lottie_value(transform.get("p"), frame,
                                 [comp_w / 2, comp_h / 2])
        scale = _lottie_value(transform.get("s"), frame, [100, 100])
        rotation = _lottie_value(transform.get("r"), frame, 0)
        if isinstance(rotation, list):
            rotation = rotation[0] if rotation else 0
        cx = float(position[0]) * scale_x if len(position) > 0 \
            else width / 2
        cy = float(position[1]) * scale_y if len(position) > 1 \
            else height / 2
        sx = float(scale[0]) / 100 if len(scale) > 0 else 1
        sy = float(scale[1]) / 100 if len(scale) > 1 else sx
        angle = math.radians(float(rotation))
        cos_a, sin_a = math.cos(angle), math.sin(angle)

        def place(local_x: float, local_y: float):
            rx = local_x * cos_a - local_y * sin_a
            ry = local_x * sin_a + local_y * cos_a
            return cx + rx * scale_x, cy + ry * scale_y

        def fill_rect(w: float, h: float, rgba: tuple):
            steps_x = max(1, int(w * scale_x * sx))
            steps_y = max(1, int(h * scale_y * sy))
            for iy in range(steps_y):
                for ix in range(steps_x):
                    local_x = (ix / max(steps_x - 1, 1) - 0.5) \
                        * w * sx
                    local_y = (iy / max(steps_y - 1, 1) - 0.5) \
                        * h * sy
                    px, py = place(local_x, local_y)
                    _blend(pixels, width, height, int(px), int(py),
                           rgba)

        def fill_ellipse(w: float, h: float, rgba: tuple):
            steps_x = max(1, int(w * scale_x * sx))
            steps_y = max(1, int(h * scale_y * sy))
            for iy in range(steps_y):
                for ix in range(steps_x):
                    nx = ix / max(steps_x - 1, 1) * 2 - 1
                    ny = iy / max(steps_y - 1, 1) * 2 - 1
                    if nx * nx + ny * ny <= 1:
                        px, py = place(nx * w / 2 * sx,
                                       ny * h / 2 * sy)
                        _blend(pixels, width, height, int(px),
                               int(py), rgba)

        layer_type = layer.get("ty")
        if layer_type == 1:  # solid
            color = str(layer.get("sc") or "#000000").lstrip("#")
            try:
                rgb = tuple(int(color[i:i + 2], 16)
                            for i in (0, 2, 4))
            except ValueError:
                rgb = (0, 0, 0)
            fill_rect(float(layer.get("sw") or comp_w),
                      float(layer.get("sh") or comp_h),
                      (*rgb, alpha))
            drawn["solids"] += 1
        elif layer_type == 4:  # shape
            shapes = layer.get("shapes") or []

            def walk(items, fill_rgba, draw=True):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    kind = item.get("ty")
                    if kind == "gr":
                        walk(item.get("it") or [], fill_rgba,
                             draw=draw)
                    elif kind == "fl":
                        color = _lottie_value(item.get("c"), frame,
                                              [0, 0, 0, 1])
                        fill_alpha = _lottie_value(
                            item.get("o"), frame, 100)
                        if isinstance(fill_alpha, list):
                            fill_alpha = fill_alpha[0]
                        rgba = tuple(
                            max(0, min(255, int(float(c) * 255)))
                            for c in list(color)[:3]) + (
                            int(alpha * float(fill_alpha) / 100),)
                        # Le fill s'applique aux formes du groupe
                        # déjà parcourues : second passage ci-dessous.
                        fill_rgba.append(rgba)
                    elif kind in ("rc", "el") and draw:
                        size = _lottie_value(item.get("s"), frame,
                                             [100, 100])
                        rgba = fill_rgba[-1] if fill_rgba \
                            else (255, 255, 255, alpha)
                        if kind == "rc":
                            fill_rect(float(size[0]),
                                      float(size[1]), rgba)
                        else:
                            fill_ellipse(float(size[0]),
                                         float(size[1]), rgba)
                        drawn["shapes"] += 1
                    elif draw:
                        drawn["skipped"] += 1

            # Deux passages : collecter le fill (souvent après
            # la forme dans le groupe) puis dessiner.
            fills: list = []
            walk(shapes, fills, draw=False)
            walk(shapes, fills, draw=True)
        else:
            drawn["skipped"] += 1
    non_transparent = sum(
        1 for i in range(3, len(pixels), 4) if pixels[i] > 0)
    stats = {**drawn,
             "non_transparent_ratio": round(
                 non_transparent / max(width * height, 1), 4)}
    return _png_bytes(width, height, pixels), stats


def _call_lottie_timeline(root: Path, params: dict) -> dict:
    _validate_lottie_timeline(root, params)
    from yourcut.core.assets import AssetRegistry
    from yourcut.mcp.agent_loop import INBOX_DIRNAME
    registry = AssetRegistry(root / INBOX_DIRNAME / "asset-registry")
    source = registry.resolve_for_engine(
        params["asset_id"], project_id=params["project_id"])
    doc_lottie = _lottie_document(source)
    bundle, doc = _bundle(root, params["project_id"])
    _check_revision(doc, params)
    fps = int(params.get("fps") or doc_lottie.get("fr") or 30)
    fps = max(1, min(60, fps))
    in_frame = float(doc_lottie.get("ip") or 0)
    out_frame = float(doc_lottie.get("op") or in_frame + fps)
    duration_s = max((out_frame - in_frame)
                     / float(doc_lottie.get("fr") or fps), 0.1)
    duration_s = min(duration_s, 30)
    width = int(params.get("width") or doc_lottie.get("w") or 640)
    height = int(params.get("height") or doc_lottie.get("h")
                 or 360)
    width = max(16, min(1280, width - width % 2))
    height = max(16, min(1280, height - height % 2))
    frames = max(1, int(round(duration_s * fps)))
    render_id = f"lottie_{secrets.token_hex(8)}"
    exports = bundle / "exports"
    exports.mkdir(parents=True, exist_ok=True)
    frame_hashes, stats_first, stats_last = [], None, None
    with tempfile.TemporaryDirectory(prefix="yc-lottie-") as tmp:
        for index in range(frames):
            frame_no = in_frame + index / fps \
                * float(doc_lottie.get("fr") or fps)
            png, stats = _render_lottie_frame(
                doc_lottie, frame_no, width, height)
            (Path(tmp) / f"frame_{index:05d}.png").write_bytes(png)
            frame_hashes.append(hashlib.sha256(png).hexdigest())
            stats_first = stats_first or stats
            stats_last = stats
        webm = exports / f"{render_id}.webm"
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise ProductionToolError(
                "write_not_available",
                "ffmpeg introuvable : rendu Lottie timeline "
                "abandonné.")
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-framerate", str(fps),
             "-i", str(Path(tmp) / "frame_%05d.png"),
             "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
             "-b:v", "0", "-crf", "30", str(webm)],
            capture_output=True, text=True, timeout=300,
            check=False)
        if proc.returncode != 0 or not webm.is_file():
            # Repli VP8 sans alpha si VP9 alpha indisponible.
            proc = subprocess.run(
                [ffmpeg, "-v", "error", "-y", "-framerate",
                 str(fps), "-i",
                 str(Path(tmp) / "frame_%05d.png"),
                 "-c:v", "libvpx", "-pix_fmt", "yuv420p",
                 "-b:v", "1M", str(webm)],
                capture_output=True, text=True, timeout=300,
                check=False)
        if proc.returncode != 0 or not webm.is_file() \
                or webm.stat().st_size == 0:
            webm.unlink(missing_ok=True)
            raise ProductionToolError(
                "engine_failed",
                "Encodage WebM Lottie échoué ; rien n'est posé "
                "sur la timeline.")
    webm_sha = _sha256_file(webm)
    media_relative = f"media/{webm_sha}.webm"
    _copy_verified(webm, bundle / media_relative, webm_sha)
    asset_id = f"asset_lottie_{webm_sha[:16]}"
    if not any(isinstance(a, dict) and a.get("id") == asset_id
               for a in doc.get("assets") or []):
        doc.setdefault("assets", []).append({
            "id": asset_id, "kind": "video",
            "display_name": f"Lottie {params['asset_id']}",
            "imported_at": _now_iso(), "sha256": webm_sha,
            "paths": [media_relative],
            "probe": {"source": "lottie_timeline_render",
                      "width": width, "height": height,
                      "fps": fps, "duration_s": duration_s,
                      "frames": frames,
                      "lottie_asset_id": params["asset_id"]}})
    timelines = doc.get("timelines") or []
    if not timelines:
        timelines = [{"id": "tl_1", "name": "Principal",
                      "clips": []}]
        doc["timelines"] = timelines
    timeline = timelines[0]
    track = params.get("track") or "V2"
    start_ms = params.get("start_ms")
    if start_ms is None:
        ends = [(c.get("start_ticks") or 0)
                + (c.get("duration_ticks") or 0)
                for c in timeline.get("clips") or []
                if isinstance(c, dict) and c.get("track") == track]
        start_ticks = max(ends) if ends else 0
    else:
        start_ticks = int(start_ms / 1000 * TICKS_PER_SECOND)
    clip = {"id": f"clip_lottie_{secrets.token_hex(6)}",
            "asset": asset_id, "track": track,
            "start_ticks": start_ticks,
            "duration_ticks": int(duration_s * TICKS_PER_SECOND),
            "source_in_ticks": 0,
            "params": {"lottie_asset_id": params["asset_id"],
                       "render_id": render_id}}
    timeline.setdefault("clips", []).append(clip)
    revision = _save_doc(bundle, doc,
                         "Rendu Lottie posé sur la timeline")
    return {"project_id": params["project_id"],
            "lottie_asset_id": params["asset_id"],
            "render_id": render_id, "asset_id": asset_id,
            "clip_id": clip["id"], "timeline_id": timeline.get("id"),
            "track": track, "width": width, "height": height,
            "fps": fps, "frames": frames,
            "duration_s": duration_s,
            "webm_sha256": webm_sha,
            "webm_size_bytes": webm.stat().st_size,
            "frame_first_sha256": frame_hashes[0],
            "frame_last_sha256": frame_hashes[-1],
            "frames_differ": len(set(frame_hashes)) > 1,
            "stats_first": stats_first, "stats_last": stats_last,
            "revision": revision,
            "message_fr": "Composition Lottie rendue localement "
                          "(formes/solides, transforms animés) et "
                          "posée comme clip vidéo sur la "
                          "timeline ; relire via timeline_get. "
                          "Expressions/masques/images/texte non "
                          "rendus (comptés skipped)."}


_VALIDATORS = {
    "yourcut.media_organize": _validate_media,
    "yourcut.comment_create": _validate_comment_create,
    "yourcut.comment_update": _validate_comment_update,
    "yourcut.comment_list": _validate_comment_list,
    "yourcut.marketplace_item_list": _validate_marketplace_list,
    "yourcut.template_unified_list": _validate_template_list,
    "yourcut.template_apply": lambda r, c: _validate_template_use(
        r, c, write=False),
    "yourcut.template_montage_create":
        lambda r, c: _validate_template_use(r, c, write=True),
    "yourcut.project_create": _validate_project_create,
    "yourcut.project_snapshot": _validate_snapshot_archive,
    "yourcut.export_interchange": _validate_export_handoff,
    "yourcut.lottie_import": _validate_lottie_timeline,
    "yourcut.asset_import": _validate_asset_import_bridge,
    "yourcut.render_batch_create": _validate_render_batch,
    "yourcut.audio_bounce_create": _validate_audio_handoff,
    "yourcut.render_estimate_time": _validate_estimate,
}

_HANDLERS = {
    "yourcut.media_organize": _call_media,
    "yourcut.comment_create": _call_comment_create,
    "yourcut.comment_update": _call_comment_update,
    "yourcut.comment_list": _call_comment_list,
    "yourcut.marketplace_item_list": _call_marketplace_list,
    "yourcut.template_unified_list": _call_template_list,
    "yourcut.template_apply": _call_template_apply,
    "yourcut.template_montage_create": _call_template_montage,
    "yourcut.project_create": _call_project_create,
    "yourcut.project_snapshot": _call_snapshot_archive,
    "yourcut.export_interchange": _call_export_handoff,
    "yourcut.lottie_import": _call_lottie_timeline,
    "yourcut.asset_import": _call_asset_import_bridge,
    "yourcut.render_batch_create": _call_render_batch,
    "yourcut.audio_bounce_create": _call_audio_handoff,
    "yourcut.render_estimate_time": _call_estimate,
}
