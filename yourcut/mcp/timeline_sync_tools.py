"""Timeline sync/multicam (vague max50 lot06, IDs 150-162).

Un seul outil d'écriture approuvée ``yourcut.timeline_sync_update``
(plafond registre 130, 129 déjà exposés) couvrant, sur le bundle
natif YourCut :

- 150 déplacement magnétique : ``snap_set`` (état persisté
  ``timeline.snap``) + ``snap_clip`` (déplacement aimanté au bord
  de clip/playhead le plus proche dans le seuil, refus si snap off
  ou aucun bord dans le seuil) ;
- 152 verrouillage / 153 désactivation des pistes :
  ``track_lock_set`` / ``track_enabled_set``, état persisté
  ``timeline.tracks[]`` (locked, sync_lock, enabled, muted, solo),
  relu par ``timeline_get`` ; une piste verrouillée refuse toute
  édition de clip de cet outil (``track_locked``) ;
- 155 liaison audio-vidéo : ``clip_link``/``clip_unlink``
  (``link_group`` partagé ; snap/sync déplacent tout le groupe) ;
- 157 synchronisation audio-vidéo + 158 timecode + 159 forme
  d'onde : ``clip_synchronize`` method in|out|marker|timecode|
  waveform. Timecode lu sur le clip (``timecode_ms``) ou l'asset
  (``probe.timecode_ms``), jamais inventé ; waveform = enveloppe
  RMS + corrélation de ``multicam_ops`` (score < seuil = refus) ;
- 160 synchronisation multicaméra : déjà ``multicam_create``
  (method=audio|in) ; 161 montage multicaméra ``multicam_edit``
  (nouvelles coupes) et 162 changement d'angle
  ``multicam_switch_angle`` (coupe à ``at_ms`` vers ``angle``)
  réécrivent la timeline aplatie + la section ``multicam``,
  relues par ``multicam_get``/``timeline_get``.

Lot wave2-x03 (IDs 163,164,166,174-180, aucun nouvel outil) :
164 ``multicam_angle_update`` (nom/visible/muet par angle ; masqué
= hors grille 163 et refusé en switch/edit, muet = clips aplatis
de l'angle à -60 dB) ; 166 ``clip_compound_create`` (clips
sélectionnés -> section ``compounds`` + clip composé dans la
timeline, expansé au rendu par jobs_render) ; 174
``playhead_shortcut`` (flèches/Home/End/i/o/m fermés, état
``timeline_settings`` en ticks + marqueurs, formes du bundle) ;
175 ``timeline_zoom_set`` / 176 ``timeline_scroll_set`` / 177
``timeline_scroll_vertical`` / 178 ``timeline_fit`` (état
``timeline.view`` persisté, bornes et fenêtre visible mesurées,
relu par ``timeline_get``) ; 179 ``timeline_thumbnails``
(miniatures PNG réelles par clip vidéo dans ``previews/``,
dimensions/hash mesurés, génération seulement à l'exécution
approuvée, jamais au dry-run). 163 = ``multicam_get grid`` et
180 = ``audio_waveform`` existant, prouvés dans le même lot.

Limites honnêtes : pas de structure FilmCraft (timeline aplatie
bundle natif, comme multicam_create) ; ``enabled/muted/solo``
sont persistés et relus mais le rendu local ne les honore pas
encore ; le verrou est appliqué par cet outil, pas encore par
toutes les opérations core. Validation complète (dry-run sur
copie) avant demande d'approbation, révision revérifiée à
l'exécution, aucun chemin libre en entrée/sortie.
"""
from __future__ import annotations

import copy
import hashlib
import shutil
import struct
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from yourcut.core.read_tools import TICKS_PER_SECOND, ReadToolError, ReadTools
from yourcut.mcp.asset_import import _atomic_write_json
from yourcut.mcp.scopes import SCOPE_WRITE

__all__ = ["TIMELINE_SYNC_TOOL_SPECS", "TimelineSyncError",
           "call_timeline_sync", "validate_timeline_sync"]

MS = TICKS_PER_SECOND // 1000
_LOCK = threading.Lock()
_ID = {"type": "string", "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_ACTIONS = ["snap_set", "snap_clip", "track_lock_set",
            "track_enabled_set", "clip_link", "clip_unlink",
            "clip_synchronize", "multicam_edit",
            "multicam_switch_angle",
            # Lot wave2-x03 (164,166,174-179).
            "multicam_angle_update", "clip_compound_create",
            "playhead_shortcut", "timeline_zoom_set",
            "timeline_scroll_set", "timeline_scroll_vertical",
            "timeline_fit", "timeline_thumbnails"]


class TimelineSyncError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code, self.message_fr = code, message_fr


def _p(schema, description):
    return {**schema, "description": description}


def _spec():
    props = {
        "project_id": _p(_ID, "Identifiant du projet (yourcut.project_list)."),
        "timeline_id": _p(_ID, "Timeline visée (défaut : la première)."),
        "action": _p({"type": "string", "enum": _ACTIONS},
                     "snap_set/snap_clip (magnétique), track_lock_set, "
                     "track_enabled_set, clip_link/clip_unlink, "
                     "clip_synchronize, multicam_edit, "
                     "multicam_switch_angle, multicam_angle_update "
                     "(164), clip_compound_create (166), "
                     "playhead_shortcut (174), timeline_zoom_set "
                     "(175), timeline_scroll_set (176), "
                     "timeline_scroll_vertical (177), timeline_fit "
                     "(178), timeline_thumbnails (179)."),
        "enabled": _p({"type": "boolean"},
                      "snap_set/track_enabled_set : activer ou non."),
        "threshold_ms": _p({"type": "integer", "minimum": 0,
                            "maximum": 5000},
                           "Seuil magnétique en ms (défaut 250)."),
        "track": _p({"type": "string", "minLength": 1, "maxLength": 16},
                    "Piste visée, ex. V1 ou A1."),
        "locked": _p({"type": "boolean"}, "Verrouiller la piste."),
        "sync_lock": _p({"type": "boolean"},
                        "Verrou de synchronisation de la piste."),
        "muted": _p({"type": "boolean"}, "Piste muette."),
        "solo": _p({"type": "boolean"}, "Piste en solo."),
        "clip_ids": _p({"type": "array", "maxItems": 50, "items": _ID},
                       "Clips visés (liaison, sync, snap_clip : le premier)."),
        "reference_clip_id": _p(_ID, "Clip de référence pour la synchronisation."),
        "method": _p({"type": "string",
                      "enum": ["in", "out", "marker", "timecode", "waveform"]},
                     "Méthode de synchronisation."),
        "at_ms": _p({"type": "integer", "minimum": 0, "maximum": 86400000},
                    "Position demandée (snap_clip) ou instant de coupe "
                    "(multicam_switch_angle), en ms."),
        "angle": _p({"type": "integer", "minimum": 0, "maximum": 15},
                    "Angle multicaméra visé (0 = première caméra)."),
        "cuts": _p({"type": "array", "maxItems": 200, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["angle", "at_ms"], "properties": {
                "angle": {"type": "integer", "minimum": 0, "maximum": 15},
                "at_ms": {"type": "integer", "minimum": 1,
                          "maximum": 86400000}}}},
            "Coupes multicam complètes [{angle, at_ms}] (multicam_edit)."),
        "first_angle": _p({"type": "integer", "minimum": 0, "maximum": 15},
                          "Angle actif au début (multicam_edit, défaut actuel)."),
        "marker_ms": _p({"type": "integer", "minimum": 0, "maximum": 86400000},
                        "Marqueur dans le clip cible, ms depuis son début."),
        "reference_marker_ms": _p(
            {"type": "integer", "minimum": 0, "maximum": 86400000},
            "Marqueur dans le clip de référence, ms depuis son début."),
        "ignore_hours": _p({"type": "boolean"},
                           "Timecode : ignorer les heures."),
        "offset_frames": _p({"type": "integer", "minimum": -100000,
                             "maximum": 100000},
                            "Timecode : décalage ajouté, en images."),
        # Lot wave2-x03.
        "name": _p({"type": "string", "minLength": 1,
                    "maxLength": 200},
                   "Nom (angle multicam 164, clip composé 166)."),
        "visible": _p({"type": "boolean"},
                      "Angle visible dans la grille (164)."),
        "key": _p({"type": "string",
                   "enum": ["ArrowLeft", "ArrowRight", "Home",
                            "End", "i", "o", "m"]},
                  "Raccourci fermé (174) : flèches = 1 image, "
                  "Home/End, i/o = repères, m = marqueur."),
        "repeat": _p({"type": "integer", "minimum": 1,
                      "maximum": 100},
                     "Répétitions du raccourci flèche (défaut 1)."),
        "zoom_px_per_sec": _p({"type": "number", "minimum": 1,
                               "maximum": 1000},
                              "Zoom timeline en px/seconde (175)."),
        "viewport_width_px": _p({"type": "integer", "minimum": 100,
                                 "maximum": 10000},
                                "Largeur visible en px (175/178)."),
        "scroll_ms": _p({"type": "integer", "minimum": 0,
                         "maximum": 86400000},
                        "Défilement horizontal demandé, ms (176)."),
        "center_playhead": _p({"type": "boolean"},
                              "Centrer la fenêtre sur la tête de "
                              "lecture (176)."),
        "first_track_index": _p({"type": "integer", "minimum": 0,
                                 "maximum": 1000},
                                "Première piste visible (177)."),
        "viewport_tracks": _p({"type": "integer", "minimum": 1,
                               "maximum": 50},
                              "Nombre de pistes visibles (177)."),
        "expected_revision": _p({"type": "integer", "minimum": 0},
                                "Révision actuelle du projet."),
        "idempotency_key": _p({"type": "string", "minLength": 1,
                               "maxLength": 256},
                              "Clé unique de cette écriture."),
        "approval_request_id": _p({"type": "string", "minLength": 1,
                                   "maxLength": 128},
                                  "Demande d'approbation reçue au premier appel."),
    }
    return [{
        "name": "yourcut.timeline_sync_update",
        "description": (
            "Timeline sync/multicam : déplacement magnétique (snap), "
            "verrouillage et désactivation des pistes, liaison "
            "audio-vidéo, synchronisation de clips (in/out/marqueur/"
            "timecode/forme d'onde), montage multicaméra, changement "
            "et édition d'angle (nom/visible/muet), clip composé, "
            "raccourcis de tête de lecture, zoom/défilements/"
            "ajustement de la vue timeline et miniatures. État "
            "persisté au bundle, relu par timeline_get et "
            "multicam_get. Écriture approuvée."),
        "scope": SCOPE_WRITE,
        "annotations": {"readOnlyHint": False, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": props,
                        "required": ["project_id", "action",
                                     "expected_revision",
                                     "idempotency_key"],
                        "additionalProperties": False},
        "outputSchema": {"type": "object", "additionalProperties": True},
    }]


TIMELINE_SYNC_TOOL_SPECS = _spec()
_PROPS = TIMELINE_SYNC_TOOL_SPECS[0]["inputSchema"]["properties"]


def _bad(msg):
    return TimelineSyncError("invalid_argument", msg)


def _bundle(root, project_id):
    try:
        return ReadTools(root)._project(project_id)
    except ReadToolError as exc:
        raise TimelineSyncError(exc.code, exc.message) from exc


def _timeline(doc, timeline_id):
    timelines = [t for t in doc.get("timelines") or []
                 if isinstance(t, dict)]
    if not timelines:
        raise TimelineSyncError("timeline_not_found",
                                "Aucune timeline dans le projet.")
    tl = next((t for t in timelines if t.get("id") == timeline_id),
              None) if timeline_id else timelines[0]
    if tl is None:
        raise TimelineSyncError("timeline_not_found",
                                f"Timeline introuvable : {timeline_id}.")
    return tl


def _clips(tl):
    return [c for c in tl.get("clips") or [] if isinstance(c, dict)]


def _clip(tl, clip_id):
    clip = next((c for c in _clips(tl) if c.get("id") == clip_id), None)
    if clip is None:
        raise TimelineSyncError("clip_not_found",
                                f"Clip introuvable : {clip_id}.")
    return clip


def _track_state(tl, track):
    states = tl.get("tracks")
    if not isinstance(states, list):
        states = tl["tracks"] = []
    state = next((s for s in states if isinstance(s, dict)
                  and s.get("track") == track), None)
    if state is None:
        state = {"track": track, "locked": False, "sync_lock": False,
                 "enabled": True, "muted": False, "solo": False}
        states.append(state)
    return state


def _check_unlocked(tl, clips):
    for clip in clips:
        if _track_state(tl, str(clip.get("track", "?")))["locked"]:
            raise TimelineSyncError(
                "track_locked",
                f"Piste {clip.get('track')} verrouillée : clip "
                f"{clip.get('id')} non modifiable (déverrouiller "
                "d'abord avec track_lock_set).")


def _group(tl, clip):
    group = clip.get("link_group")
    if not group:
        return [clip]
    return [c for c in _clips(tl) if c.get("link_group") == group]


def _move(tl, clip, new_start_ticks):
    """Déplace le clip et son groupe lié du même delta."""
    delta = int(new_start_ticks) - int(clip.get("start_ticks") or 0)
    members = _group(tl, clip)
    _check_unlocked(tl, members)
    for member in members:
        if int(member.get("start_ticks") or 0) + delta < 0:
            raise _bad("Déplacement avant le début de la timeline refusé.")
    for member in members:
        member["start_ticks"] = int(member.get("start_ticks") or 0) + delta
    return delta, [m.get("id") for m in members]


def _fps(doc):
    settings = doc.get("settings") if isinstance(doc, dict) else None
    fps = settings.get("fps") if isinstance(settings, dict) else None
    if isinstance(fps, dict) and fps.get("num") and fps.get("den"):
        return fps["num"] / fps["den"]
    return float(fps) if isinstance(fps, (int, float)) and fps > 0 else 30.0


def _asset_path(bundle, doc, asset_id):
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict) and a.get("id") == asset_id), None)
    if asset is None:
        raise TimelineSyncError("asset_not_found",
                                f"Média introuvable : {asset_id}.")
    for relative in asset.get("paths") or []:
        path = bundle.inside(relative)
        if path is not None and path.is_file() and not path.is_symlink():
            return asset, path
    raise TimelineSyncError("asset_offline",
                            f"Média hors ligne : {asset_id}.")


def _timecode_ms(doc, clip):
    if isinstance(clip.get("timecode_ms"), (int, float)):
        return float(clip["timecode_ms"])
    asset = next((a for a in doc.get("assets") or []
                  if isinstance(a, dict)
                  and a.get("id") == clip.get("asset")), None)
    probe = (asset or {}).get("probe") or {}
    if isinstance(probe.get("timecode_ms"), (int, float)):
        return float(probe["timecode_ms"])
    raise TimelineSyncError(
        "timecode_missing",
        f"Aucun timecode source pour le clip {clip.get('id')} "
        "(timecode_ms absent du clip et de l'asset) : rien inventé.")


def _synchronize(bundle, doc, tl, args):
    ref = _clip(tl, args["reference_clip_id"])
    targets = [_clip(tl, cid) for cid in args["clip_ids"]]
    if ref in targets:
        raise _bad("Le clip de référence ne peut pas être une cible.")
    method = args["method"]
    detail = {"method": method, "reference_clip_id": ref["id"]}
    for target in targets:
        start = int(target.get("start_ticks") or 0)
        if method == "in":
            new_start = int(ref.get("start_ticks") or 0)
        elif method == "out":
            new_start = (int(ref.get("start_ticks") or 0)
                         + int(ref.get("duration_ticks") or 0)
                         - int(target.get("duration_ticks") or 0))
        elif method == "marker":
            new_start = (int(ref.get("start_ticks") or 0)
                         + args["reference_marker_ms"] * MS
                         - args["marker_ms"] * MS)
        elif method == "timecode":
            tc_ref = _timecode_ms(doc, ref) \
                + (ref.get("source_in_ticks") or 0) / MS
            tc_tgt = _timecode_ms(doc, target) \
                + (target.get("source_in_ticks") or 0) / MS
            if args.get("ignore_hours"):
                tc_ref %= 3_600_000
                tc_tgt %= 3_600_000
            offset_ms = args.get("offset_frames", 0) / _fps(doc) * 1000
            new_start = int(ref.get("start_ticks") or 0) + round(
                (tc_ref - tc_tgt + offset_ms) * MS)
            detail.update({"reference_timecode_ms": tc_ref,
                           "target_timecode_ms": tc_tgt,
                           "offset_ms": offset_ms})
        else:  # waveform
            from yourcut.mcp.multicam_ops import (
                MulticamError, SYNC_SCORE_MIN, audio_envelope,
                waveform_lag)
            try:
                _, ref_path = _asset_path(bundle, doc, ref.get("asset"))
                _, tgt_path = _asset_path(bundle, doc, target.get("asset"))
                result = waveform_lag(audio_envelope(ref_path),
                                      audio_envelope(tgt_path))
            except MulticamError as exc:
                raise TimelineSyncError(exc.code, exc.message) from exc
            if result["score"] < SYNC_SCORE_MIN:
                raise TimelineSyncError(
                    "multicam_sync_unreliable",
                    f"Sync forme d'onde non fiable (score "
                    f"{result['score']:.3f} < {SYNC_SCORE_MIN}) : refus.")
            # lag>0 : même événement plus tard dans la cible.
            new_start = (int(ref.get("start_ticks") or 0)
                         - int(ref.get("source_in_ticks") or 0)
                         + int(target.get("source_in_ticks") or 0)
                         - result["lag_ms"] * MS)
            detail.update({"lag_ms": result["lag_ms"],
                           "sync_score": result["score"]})
        delta, moved = _move(tl, target, new_start)
        detail.setdefault("moved", []).append(
            {"clip_id": target["id"], "delta_ms": delta / MS,
             "new_start_ms": (start + delta) / MS, "group": moved})
    return detail


def _multicam_entry(doc, tl):
    section = doc.get("multicam") if isinstance(
        doc.get("multicam"), list) else []
    entry = next((e for e in section if isinstance(e, dict)
                  and e.get("timeline_id") == tl.get("id")), None)
    if entry is None:
        raise TimelineSyncError(
            "multicam_not_found",
            f"Aucun multicam pour la timeline {tl.get('id')} "
            "(créer d'abord avec multicam_create).")
    return entry


def _rebuild_multicam(tl, entry, segments, revision):
    _check_unlocked(tl, [c for c in _clips(tl)
                         if "multicam_angle" in c])
    kept = [c for c in _clips(tl) if "multicam_angle" not in c
            and not str(c.get("id", "")).endswith("_audio")]
    camera1 = entry.get("audio_mode") == "camera1"
    clips = []
    for i, seg in enumerate(segments, 1):
        angle = entry["angles"][seg["angle"]]
        clips.append({
            "id": f"clip_mc_edit_{revision}_{i}", "track": "V1",
            "asset": angle["asset_id"],
            "start_ticks": seg["start_ms"] * MS,
            "source_in_ticks": (angle["source_in_ms"]
                                + seg["start_ms"]) * MS,
            "duration_ticks": seg["duration_ms"] * MS,
            "speed": 1, "effects": [],
            "gain_db": -60 if camera1 else 0,
            "multicam_angle": seg["angle"]})
    if camera1:
        ref = entry["angles"][0]
        clips.append({
            "id": f"clip_mc_edit_{revision}_audio", "track": "A1",
            "asset": ref["asset_id"], "start_ticks": 0,
            "source_in_ticks": ref["source_in_ms"] * MS,
            "duration_ticks": entry["duration_ms"] * MS,
            "speed": 1, "effects": [], "gain_db": 0})
    tl["clips"] = kept + clips
    entry["segments"] = segments
    entry["note_fr"] = ("Timeline multicam aplatie bundle natif "
                        "(pas une structure FilmCraft) : coupes "
                        "éditables via multicam_edit/"
                        "multicam_switch_angle.")
    return {"timeline_id": tl["id"], "segments": segments,
            "clip_count": len(clips)}


def _segments_from_cuts(entry, first_angle, cuts):
    duration = int(entry["duration_ms"])
    n_angles = len(entry["angles"])
    if not 0 <= first_angle < n_angles:
        raise _bad("first_angle hors des angles du multicam.")
    segments, cursor, active = [], 0, first_angle
    for cut in cuts:
        angle, at_ms = cut["angle"], cut["at_ms"]
        if not 0 <= angle < n_angles:
            raise _bad("Coupe vers un angle inconnu.")
        if not cursor < at_ms < duration:
            raise _bad("Coupes strictement croissantes dans "
                       "(0, duration_ms) requises.")
        if angle == active:
            raise _bad("Coupe vers l'angle déjà actif refusée.")
        segments.append({"angle": active, "start_ms": cursor,
                         "duration_ms": at_ms - cursor})
        cursor, active = at_ms, angle
    segments.append({"angle": active, "start_ms": cursor,
                     "duration_ms": duration - cursor})
    return segments


def _duration_ms(tl):
    return max(
        (int(c.get("start_ticks") or 0)
         + int(c.get("duration_ticks") or 0)) // MS
        for c in _clips(tl)) if _clips(tl) else 0


def _view(tl):
    view = tl.get("view")
    if not isinstance(view, dict):
        view = tl["view"] = {}
    return view


def _visible_ms(view):
    zoom = view.get("zoom_px_per_sec")
    width = view.get("viewport_width_px")
    if isinstance(zoom, (int, float)) and zoom > 0 \
            and isinstance(width, (int, float)) and width > 0:
        return int(round(width / zoom * 1000))
    return None


def _clamp_scroll(tl, view, wanted_ms):
    visible = _visible_ms(view)
    maximum = max(0, _duration_ms(tl) - visible) \
        if visible is not None else _duration_ms(tl)
    applied = min(max(0, int(wanted_ms)), maximum)
    view["scroll_ms"] = applied
    return applied, applied != int(wanted_ms)


def _track_names(tl):
    names = {str(c.get("track")) for c in _clips(tl)}
    names |= {str(s.get("track")) for s in tl.get("tracks") or []
              if isinstance(s, dict) and s.get("track")}
    return sorted(names)


def _hidden_angles(entry):
    return {a["angle"] for a in entry.get("angles") or []
            if isinstance(a, dict)
            and a.get("visible", True) is False}


def _thumbnails(bundle, doc, tl, args, execute):
    """179 : miniatures PNG réelles par clip vidéo (previews/).

    Dry-run (``execute=False``) : plan seulement, aucun fichier.
    Exécution approuvée : extraction ffmpeg confinée par clip à
    son milieu, PNG mesuré (dimensions IHDR, taille, sha256),
    écriture par staging puis renommage ; clips audio/composés/
    hors ligne listés en ``skipped`` avec raison, jamais inventés.
    """
    view = _view(tl)
    if args.get("enabled") is False:
        thumbs = view.get("thumbnails") \
            if isinstance(view.get("thumbnails"), dict) else {}
        thumbs["enabled"] = False
        view["thumbnails"] = thumbs
        return {"enabled": False,
                "items": thumbs.get("items") or []}
    planned, skipped = [], []
    for clip in sorted(_clips(tl), key=lambda c: (
            str(c.get("track")), int(c.get("start_ticks") or 0))):
        track = str(clip.get("track") or "")
        if clip.get("kind") == "compound":
            skipped.append({"clip_id": clip.get("id"),
                            "reason": "clip composé : miniature "
                                      "des clips internes non "
                                      "générée"})
            continue
        if track[:1].upper() == "A":
            skipped.append({"clip_id": clip.get("id"),
                            "reason": "piste audio"})
            continue
        try:
            _asset, path = _asset_path(bundle, doc, clip.get("asset"))
        except TimelineSyncError as exc:
            skipped.append({"clip_id": clip.get("id"),
                            "reason": exc.message_fr})
            continue
        at_ms = (int(clip.get("source_in_ticks") or 0)
                 + int(clip.get("duration_ticks") or 0) // 2) // MS
        planned.append({"clip_id": clip["id"], "path": path,
                        "at_ms": at_ms,
                        "file": f"previews/thumbnail_"
                                f"{clip['id']}.png"})
    if not planned:
        raise TimelineSyncError(
            "thumbnails_unavailable",
            "Aucun clip vidéo en ligne : miniatures impossibles, "
            "rien généré.")
    if not execute:
        return {"enabled": True, "planned": [
            {"clip_id": p["clip_id"], "at_ms": p["at_ms"],
             "file": p["file"]} for p in planned],
            "skipped": skipped}
    if shutil.which("ffmpeg") is None:
        raise TimelineSyncError(
            "engine_unavailable",
            "ffmpeg absent : miniatures impossibles.")
    previews = bundle.root / "previews"
    if previews.is_symlink():
        raise TimelineSyncError(
            "invalid_bundle",
            "previews/ est un lien symbolique : refus.")
    previews.mkdir(exist_ok=True)
    staging = previews / f".thumbnails_tmp_{doc.get('revision')}"
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir()
    from yourcut.engines._proc import ProcError, run_bounded
    items = []
    try:
        for plan in planned:
            target = staging / Path(plan["file"]).name
            try:
                proc = run_bounded(
                    ["ffmpeg", "-hide_banner", "-nostdin",
                     "-protocol_whitelist", "file",
                     "-ss", f"{plan['at_ms'] / 1000:.3f}",
                     "-i", str(plan["path"]),
                     "-frames:v", "1",
                     "-vf", "scale='min(160,iw)':-2",
                     "-y", str(target)],
                    timeout_s=60, binary=True,
                    max_stdout_bytes=65536)
            except (OSError, ProcError) as exc:
                raise TimelineSyncError(
                    "engine_unavailable",
                    f"Miniature {plan['clip_id']} impossible : "
                    f"{exc}") from exc
            raw = target.read_bytes() if target.is_file() else b""
            if proc.returncode != 0 or len(raw) < 24 \
                    or raw[:8] != b"\x89PNG\r\n\x1a\n":
                raise TimelineSyncError(
                    "media_unreadable",
                    f"Miniature {plan['clip_id']} illisible : "
                    "rien persisté.")
            width, height = struct.unpack(">II", raw[16:24])
            items.append({
                "clip_id": plan["clip_id"], "file": plan["file"],
                "at_ms": plan["at_ms"], "width": width,
                "height": height, "size_bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest()})
        for plan in planned:
            (staging / Path(plan["file"]).name).replace(
                bundle.root / plan["file"])
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    view["thumbnails"] = {"enabled": True, "items": items}
    return {"enabled": True, "items": items, "skipped": skipped}



def _apply(bundle, doc, args, execute=False):
    """Applique l'action sur ``doc`` (copie) ; retourne le détail.

    ``execute`` distingue l'exécution approuvée du dry-run de
    validation : seule la génération de miniatures (179) écrit
    des fichiers, et seulement en exécution.
    """
    tl = _timeline(doc, args.get("timeline_id"))
    action = args["action"]
    if action == "snap_set":
        snap = {"enabled": bool(args["enabled"]),
                "threshold_ms": args.get("threshold_ms", 250)}
        tl["snap"] = snap
        return {"snap": snap}
    if action == "snap_clip":
        snap = tl.get("snap") if isinstance(tl.get("snap"), dict) else {}
        if not snap.get("enabled"):
            raise TimelineSyncError(
                "snap_disabled",
                "Déplacement magnétique désactivé : snap_set "
                "enabled=true d'abord.")
        clip = _clip(tl, args["clip_ids"][0])
        threshold = int(snap.get("threshold_ms", 250))
        wanted = args["at_ms"]
        edges = {0}
        for other in _clips(tl):
            if other is clip or other.get("link_group") \
                    and other.get("link_group") == clip.get("link_group"):
                continue
            start = int(other.get("start_ticks") or 0) // MS
            edges.add(start)
            edges.add(start + int(other.get("duration_ticks") or 0) // MS)
        nearest = min(edges, key=lambda e: abs(e - wanted))
        if abs(nearest - wanted) > threshold:
            raise TimelineSyncError(
                "snap_no_edge",
                f"Aucun bord de clip à moins de {threshold} ms de "
                f"{wanted} ms (plus proche : {nearest} ms) : "
                "rien déplacé.")
        delta, moved = _move(tl, clip, nearest * MS)
        return {"clip_id": clip["id"], "requested_ms": wanted,
                "snapped_ms": nearest, "delta_ms": delta / MS,
                "group": moved}
    if action in ("track_lock_set", "track_enabled_set"):
        track = args["track"]
        if track not in {str(c.get("track")) for c in _clips(tl)} \
                and not any(s.get("track") == track
                            for s in tl.get("tracks") or []
                            if isinstance(s, dict)):
            raise TimelineSyncError("track_not_found",
                                    f"Piste introuvable : {track}.")
        state = _track_state(tl, track)
        keys = ("locked", "sync_lock") if action == "track_lock_set" \
            else ("enabled", "muted", "solo")
        changed = {k: args[k] for k in keys if k in args}
        if not changed:
            raise _bad(f"{action} : donner au moins un de "
                       + ", ".join(keys) + ".")
        state.update(changed)
        return {"track_state": dict(state)}
    if action in ("clip_link", "clip_unlink"):
        clips = [_clip(tl, cid) for cid in args["clip_ids"]]
        if action == "clip_link":
            if len(clips) < 2:
                raise _bad("clip_link : au moins 2 clips.")
            _check_unlocked(tl, clips)
            group = "link_" + "_".join(sorted(c["id"] for c in clips))[:80]
            for clip in clips:
                clip["link_group"] = group
            return {"link_group": group,
                    "clip_ids": [c["id"] for c in clips]}
        _check_unlocked(tl, clips)
        for clip in clips:
            clip.pop("link_group", None)
        return {"unlinked": [c["id"] for c in clips]}
    if action == "clip_synchronize":
        return _synchronize(bundle, doc, tl, args)
    if action in ("multicam_edit", "multicam_switch_angle"):
        entry = _multicam_entry(doc, tl)
        if action == "multicam_edit":
            first = args.get("first_angle",
                             entry["segments"][0]["angle"])
            segments = _segments_from_cuts(
                entry, first, args.get("cuts") or [])
        else:
            at_ms, angle = args["at_ms"], args["angle"]
            if not 0 < at_ms < int(entry["duration_ms"]):
                raise _bad("at_ms hors de la durée du multicam.")
            if not 0 <= angle < len(entry["angles"]):
                raise _bad("Angle inconnu.")
            cuts = [{"angle": s["angle"], "at_ms": s["start_ms"]}
                    for s in entry["segments"][1:]
                    if s["start_ms"] != at_ms]
            cuts.append({"angle": angle, "at_ms": at_ms})
            cuts.sort(key=lambda c: c["at_ms"])
            # Retirer les coupes devenues redondantes (même angle
            # que le segment précédent après insertion).
            first = entry["segments"][0]["angle"] \
                if at_ms > 0 else angle
            cleaned, active = [], first
            for cut in cuts:
                if cut["angle"] != active:
                    cleaned.append(cut)
                    active = cut["angle"]
            if not cleaned or cleaned[-1]["at_ms"] != at_ms \
                    and angle == next(
                        s["angle"] for s in entry["segments"]
                        if s["start_ms"] <= at_ms
                        < s["start_ms"] + s["duration_ms"]):
                raise _bad("Angle déjà actif à cet instant.")
            segments = _segments_from_cuts(entry, first, cleaned)
        hidden = _hidden_angles(entry)
        used = {s["angle"] for s in segments}
        if used & hidden:
            raise TimelineSyncError(
                "angle_hidden",
                f"Angle(s) masqué(s) {sorted(used & hidden)} : "
                "réafficher avec multicam_angle_update visible=true "
                "avant de couper dessus.")
        return _rebuild_multicam(tl, entry, segments,
                                 doc.get("revision"))
    if action == "multicam_angle_update":
        entry = _multicam_entry(doc, tl)
        angle_index = args["angle"]
        if not 0 <= angle_index < len(entry["angles"]):
            raise _bad("Angle inconnu.")
        changed = {k: args[k] for k in ("name", "visible", "muted")
                   if k in args}
        if not changed:
            raise _bad("multicam_angle_update : donner au moins "
                       "un de name, visible, muted.")
        angle = entry["angles"][angle_index]
        angle.update(changed)
        gains = {}
        if "muted" in changed:
            camera1 = entry.get("audio_mode") == "camera1"
            for clip in _clips(tl):
                if clip.get("multicam_angle") == angle_index:
                    clip["gain_db"] = -60 if (
                        changed["muted"] or camera1) else 0
                    gains[clip["id"]] = clip["gain_db"]
        return {"angle": dict(angle), "clip_gains_db": gains}
    if action == "clip_compound_create":
        clip_ids = args["clip_ids"]
        if len(clip_ids) < 2 or len(set(clip_ids)) != len(clip_ids):
            raise _bad("clip_compound_create : au moins 2 clips "
                       "distincts requis.")
        selected = [_clip(tl, cid) for cid in clip_ids]
        _check_unlocked(tl, selected)
        if any(c.get("kind") == "compound" for c in selected):
            raise _bad("clip_compound_create : un clip composé "
                       "dans la sélection n'est pas imbriqué ici "
                       "(compound de compound non branché).")
        start = min(int(c.get("start_ticks") or 0)
                    for c in selected)
        end = max(int(c.get("start_ticks") or 0)
                  + int(c.get("duration_ticks") or 0)
                  for c in selected)
        revision = doc.get("revision")
        compounds = doc.get("compounds")
        if not isinstance(compounds, list):
            compounds = doc["compounds"] = []
        compound_id = f"compound_{revision}_{len(compounds) + 1}"
        nested = []
        for clip in sorted(selected, key=lambda c: (
                int(c.get("start_ticks") or 0), str(c.get("id")))):
            inner = copy.deepcopy(clip)
            inner["start_ticks"] = int(
                clip.get("start_ticks") or 0) - start
            nested.append(inner)
        name = args.get("name") or "Clip composé"
        compounds.append({
            "id": compound_id, "name": name,
            "parent_timeline_id": tl.get("id"),
            "duration_ms": (end - start) // MS, "clips": nested})
        first = min(selected, key=lambda c: (
            int(c.get("start_ticks") or 0), str(c.get("id"))))
        compound_clip = {
            "id": f"clip_{compound_id}", "kind": "compound",
            "compound_timeline_id": compound_id,
            "asset": compound_id, "name": name,
            "track": first.get("track"), "start_ticks": start,
            "source_in_ticks": 0, "duration_ticks": end - start,
            "speed": 1, "effects": [], "gain_db": 0}
        tl["clips"] = [c for c in _clips(tl)
                       if c.get("id") not in set(clip_ids)] \
            + [compound_clip]
        return {"compound_id": compound_id,
                "clip_id": compound_clip["id"], "name": name,
                "duration_ms": (end - start) // MS,
                "nested_clip_count": len(nested),
                "nested_clip_ids": [c["id"] for c in nested]}
    if action == "playhead_shortcut":
        settings = tl.get("timeline_settings")
        if not isinstance(settings, dict):
            settings = tl["timeline_settings"] = {}
        duration = _duration_ms(tl)
        playhead = int(settings.get("playhead_ticks") or 0) // MS
        key = args["key"]
        detail = {"key": key}
        if key in ("ArrowLeft", "ArrowRight"):
            step = round(args.get("repeat", 1)
                         * 1000 / _fps(doc))
            playhead += step if key == "ArrowRight" else -step
            playhead = min(max(0, playhead), duration)
        elif key == "Home":
            playhead = 0
        elif key == "End":
            playhead = duration
        elif key in ("i", "o"):
            field = "in_ticks" if key == "i" else "out_ticks"
            other = settings.get(
                "out_ticks" if key == "i" else "in_ticks")
            if isinstance(other, int) and (
                    key == "i" and playhead * MS >= other
                    or key == "o" and playhead * MS <= other):
                raise _bad(f"Repère {key} à {playhead} ms "
                           "incompatible avec l'autre repère "
                           "(in < out requis).")
            settings[field] = playhead * MS
            detail[field[:-6] + "_ms"] = playhead
        elif key == "m":
            markers = tl.get("markers")
            if not isinstance(markers, list):
                markers = tl["markers"] = []
            marker_id = f"marker_shortcut_{playhead}"
            if not any(m.get("id") == marker_id
                       for m in markers if isinstance(m, dict)):
                markers.append({"id": marker_id,
                                "at_ticks": playhead * MS,
                                "color": "yellow", "kind": "note"})
                markers.sort(key=lambda m: (
                    int(m.get("at_ticks") or 0),
                    str(m.get("id"))))
            detail["marker"] = {"id": marker_id, "at_ms": playhead}
        settings["playhead_ticks"] = playhead * MS
        detail["playhead_ms"] = playhead
        detail["duration_ms"] = duration
        return detail
    if action == "timeline_zoom_set":
        view = _view(tl)
        view["zoom_px_per_sec"] = args["zoom_px_per_sec"]
        if args.get("viewport_width_px") is not None:
            view["viewport_width_px"] = args["viewport_width_px"]
        applied, clamped = _clamp_scroll(
            tl, view, view.get("scroll_ms") or 0)
        return {"view": dict(view),
                "visible_duration_ms": _visible_ms(view),
                "scroll_ms": applied, "scroll_clamped": clamped}
    if action == "timeline_scroll_set":
        view = _view(tl)
        if args.get("center_playhead"):
            settings = tl.get("timeline_settings") \
                if isinstance(tl.get("timeline_settings"), dict) \
                else {}
            playhead = int(
                settings.get("playhead_ticks") or 0) // MS
            visible = _visible_ms(view) or 0
            wanted = playhead - visible // 2
        elif args.get("scroll_ms") is not None:
            wanted = args["scroll_ms"]
        else:
            raise _bad("timeline_scroll_set : scroll_ms ou "
                       "center_playhead=true requis.")
        applied, clamped = _clamp_scroll(tl, view, wanted)
        return {"view": dict(view), "requested_scroll_ms": wanted,
                "applied_scroll_ms": applied, "clamped": clamped,
                "visible_duration_ms": _visible_ms(view)}
    if action == "timeline_scroll_vertical":
        view = _view(tl)
        tracks = _track_names(tl)
        if not tracks:
            raise TimelineSyncError(
                "track_not_found", "Aucune piste dans la timeline.")
        if args.get("viewport_tracks") is not None:
            view["viewport_tracks"] = args["viewport_tracks"]
        wanted = args["first_track_index"]
        applied = min(max(0, wanted), len(tracks) - 1)
        view["first_track_index"] = applied
        view["first_track"] = tracks[applied]
        count = view.get("viewport_tracks") or len(tracks)
        return {"view": dict(view), "tracks": tracks,
                "requested_first_track_index": wanted,
                "applied_first_track_index": applied,
                "clamped": applied != wanted,
                "visible_tracks": tracks[applied:applied + count]}
    if action == "timeline_fit":
        duration = _duration_ms(tl)
        if duration <= 0:
            raise _bad("timeline_fit : timeline vide.")
        view = _view(tl)
        width = args["viewport_width_px"]
        zoom = min(1000.0, max(1.0, width / (duration / 1000)))
        view.update({"zoom_px_per_sec": round(zoom, 3),
                     "viewport_width_px": width, "scroll_ms": 0,
                     "first_track_index": 0})
        tracks = _track_names(tl)
        if tracks:
            view["first_track"] = tracks[0]
        return {"view": dict(view), "duration_ms": duration,
                "visible_duration_ms": _visible_ms(view),
                "fits": zoom * duration / 1000 <= width + 0.001}
    if action == "timeline_thumbnails":
        return _thumbnails(bundle, doc, tl, args, execute)
    raise _bad(f"Action inconnue : {action}")


_REQUIRED = {
    "snap_set": ["enabled"], "snap_clip": ["clip_ids", "at_ms"],
    "track_lock_set": ["track"], "track_enabled_set": ["track"],
    "clip_link": ["clip_ids"], "clip_unlink": ["clip_ids"],
    "clip_synchronize": ["clip_ids", "reference_clip_id", "method"],
    "multicam_edit": [], "multicam_switch_angle": ["at_ms", "angle"],
    "multicam_angle_update": ["angle"],
    "clip_compound_create": ["clip_ids"],
    "playhead_shortcut": ["key"],
    "timeline_zoom_set": ["zoom_px_per_sec"],
    "timeline_scroll_set": [],
    "timeline_scroll_vertical": ["first_track_index"],
    "timeline_fit": ["viewport_width_px"],
    "timeline_thumbnails": ["enabled"],
}


def validate_timeline_sync(root, name, args):
    if name != "yourcut.timeline_sync_update":
        raise TimelineSyncError("unknown_tool", f"Outil inconnu : {name}")
    unknown = sorted(set(args) - set(_PROPS))
    if unknown:
        raise _bad("Paramètre(s) non autorisé(s) : " + ", ".join(unknown))
    for req in ("project_id", "action", "expected_revision",
                "idempotency_key"):
        if args.get(req) is None:
            raise _bad(f"Paramètre requis manquant : {req}")
    if args["action"] not in _ACTIONS:
        raise _bad(f"action invalide : {args['action']}")
    for req in _REQUIRED[args["action"]]:
        if args.get(req) is None:
            raise _bad(f"{args['action']} : paramètre requis {req}.")
    if args["action"] == "clip_synchronize" \
            and args["method"] == "marker" and (
                args.get("marker_ms") is None
                or args.get("reference_marker_ms") is None):
        raise _bad("method=marker : marker_ms et "
                   "reference_marker_ms requis.")
    bundle = _bundle(Path(root), str(args["project_id"]))
    if args["expected_revision"] != bundle.doc.get("revision"):
        raise TimelineSyncError(
            "revision_conflict",
            f"Révision attendue {args['expected_revision']}, "
            f"actuelle {bundle.doc.get('revision')} : relis le projet.")
    clean = {k: copy.deepcopy(v) for k, v in args.items()
             if k != "approval_request_id"}
    _apply(bundle, copy.deepcopy(bundle.doc), clean)  # dry-run complet
    return clean


def call_timeline_sync(root, name, params):
    if name != "yourcut.timeline_sync_update":
        raise TimelineSyncError("unknown_tool", f"Outil inconnu : {name}")
    with _LOCK:
        bundle = _bundle(Path(root), str(params["project_id"]))
        if params["expected_revision"] != bundle.doc.get("revision"):
            raise TimelineSyncError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis puis réessaie.")
        doc = copy.deepcopy(bundle.doc)
        detail = _apply(bundle, doc, params, execute=True)
        revision = doc.get("revision")
        new_revision = revision + 1 if isinstance(revision, int) else revision
        doc["revision"] = new_revision
        history = doc.get("history")
        if isinstance(history, dict):
            ops = history.get("operations")
            if not isinstance(ops, list):
                ops = history["operations"] = []
            ops.append({
                "id": f"op_tl_sync_{params['action']}_{new_revision}",
                "revision_after": new_revision,
                "label": f"Timeline sync {params['action']}",
                "created_at": datetime.now(timezone.utc).isoformat()})
        _atomic_write_json(bundle.root / "yourcut.json", doc)
        tl = _timeline(doc, params.get("timeline_id"))
        return {"project_id": bundle.project_id,
                "timeline_id": tl.get("id"),
                "action": params["action"], "revision": new_revision,
                "detail": detail,
                "state": {"snap": tl.get("snap"),
                          "tracks": tl.get("tracks") or [],
                          "view": tl.get("view") or {}},
                "message_fr": "État persisté : relis avec "
                              "yourcut.timeline_get (snap/pistes/"
                              "clips/vue/composés) et "
                              "yourcut.multicam_get si multicam."}
