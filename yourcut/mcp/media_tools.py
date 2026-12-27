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

Même patron que ``extra_tools``/``modes_tools`` : validation métier
complète avant dépôt de la demande d'approbation, exécution unique
après approbation humaine locale, rejeu par ``idempotency_key``.
Aucun chemin libre en entrée ni en sortie.
"""
from __future__ import annotations

import copy
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from yourcut.core.read_tools import (
    TICKS_PER_SECOND, ReadToolError, ReadTools, asset_display_name,
    asset_organization)
from yourcut.mcp.asset_import import _atomic_write_json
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
        "personnalisé. Seuls les champs fournis changent ; "
        "folder/collections/tags/note à vide effacent. Relu par les "
        "filtres de yourcut.asset_list. Écriture approuvée.",
        SCOPE_WRITE,
        {"project_id": _PROJECT, "asset_id": _ASSET,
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
         "expected_revision": _REVISION,
         "idempotency_key": _IDEM,
         "approval_request_id": _APPROVAL},
        ["project_id", "asset_id", "expected_revision",
         "idempotency_key"]),
    _spec(
        "yourcut.timeline_analyze",
        "Analyse une timeline : timecode de chaque clip (fps du "
        "projet), informations de clip, espaces vides par piste, "
        "chevauchements sur une même piste, clips audio/vidéo du "
        "même média hors synchronisation, médias absents ou hors "
        "ligne. Lecture seule, rien n'est modifié.",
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
                     "Nombre maximum de clips détaillés renvoyés.")},
        ["project_id"], read_only=True),
]
MEDIA_READ_TOOLS = ("yourcut.timeline_analyze",)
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


def _validate_organize(root: Path, args: Mapping[str, Any]) -> dict:
    bundle = _bundle(root, str(args["project_id"]))
    _asset(bundle, str(args["asset_id"]))
    revision = bundle.doc.get("revision")
    if args["expected_revision"] != revision:
        raise MediaToolError(
            "revision_conflict",
            f"Révision attendue {args['expected_revision']}, "
            f"révision actuelle {revision} : relis le projet "
            "(yourcut.project_get) puis réessaie.")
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
    if not changes:
        raise MediaToolError(
            "invalid_argument",
            "Rien à organiser : donne au moins un de folder, "
            "collections, tags, favorite, note, rating, "
            "custom_order.")
    return {"project_id": args["project_id"],
            "asset_id": args["asset_id"],
            "expected_revision": args["expected_revision"],
            "changes": changes}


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
    if name == "yourcut.media_organize":
        clean = _validate_organize(Path(root), args)
        clean["idempotency_key"] = args["idempotency_key"]
        return clean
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
    return {"project_id": args["project_id"],
            "timeline_id": args.get("timeline_id"),
            "sync_tolerance_ms": tolerance, "limit": limit}


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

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
        org.update(params["changes"])
        asset["organization"] = org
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
                         + ", ".join(sorted(params["changes"])),
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        _atomic_write_json(bundle.root / "yourcut.json", doc)
        return {"project_id": bundle.project_id,
                "asset_id": params["asset_id"],
                "display_name": asset_display_name(asset),
                "organization": org,
                "revision": new_revision,
                "message_fr": "Média organisé : visible via les "
                              "filtres de yourcut.asset_list."}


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
        "summary_fr": (
            f"{len(infos)} clip(s), {len(gaps)} espace(s) vide(s), "
            f"{len(overlaps)} chevauchement(s), "
            f"{len(out_of_sync)} hors synchronisation, "
            f"{len(issues)} problème(s) de média."),
    }


def call_media(root: Path, name: str,
               params: Mapping[str, Any]) -> dict:
    if name == "yourcut.media_organize":
        return _execute_organize(Path(root), params)
    if name == "yourcut.timeline_analyze":
        return _analyze(Path(root), params)
    raise MediaToolError("unknown_tool", f"Outil inconnu : {name}")
