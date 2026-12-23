"""Interchange OTIO / EDL / FCPXML avec rapport de pertes obligatoire.

Audit étape 10 §3 : OTIO = format d'échange principal ; EDL et FCPXML
perdent des choses (une seule piste vidéo en EDL, transitions et
générateurs en FCPXML) et ce rapport doit **toujours** être montré à
l'utilisateur et à l'IA, jamais exporté en silence. Chaque fonction
retourne donc un :class:`InterchangeResult` portant le contenu, le
rapport de pertes (liste, possiblement vide) et le SHA-256 du contenu.

Entrée : une timeline au format bundle YourCut
(``{id, name, clips: [{id, asset, track, start_ticks, source_in_ticks,
duration_ticks, speed, effects, transition_in?}]}``), temps en ticks
entiers (``TICKS_PER_SECOND`` du bundle), plus les assets référencés
(``{id: {paths, kind, name?, reel?, probe?}}``) et des captions
optionnelles. Aucune dépendance externe : l'OTIO est émis en JSON
conforme aux schémas OpenTimelineIO (Timeline.1, Stack.1, Track.1,
Clip.2, Gap.1, RationalTime.1, TimeRange.1, ExternalReference.1,
MissingReference.1, LinearTimeWarp.1, Marker.2).

Non prouvé ici (à ne pas prétendre) : ouverture dans Premiere/Resolve/
Final Cut, round-trip import. Voir README du paquet.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any, Mapping, Optional, Sequence
from xml.etree import ElementTree as ET

TICKS_PER_SECOND = 254_016_000_000  # aligné sur yourcut.core.bundle

__all__ = [
    "TICKS_PER_SECOND", "InterchangeError", "LossEntry",
    "InterchangeResult", "export_otio", "export_edl", "export_fcpxml",
    "export_interchange",
]


class InterchangeError(Exception):
    code = "interchange_error"

    def __init__(self, message: str, code: str = "invalid_timeline"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LossEntry:
    """Une perte (ou préservation non native) signalée, jamais silencieuse."""
    code: str
    severity: str  # "loss" | "warning" | "info"
    message: str
    clip_id: Optional[str] = None
    track: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class InterchangeResult:
    format: str  # "otio" | "edl" | "fcpxml"
    content: str
    report: tuple[LossEntry, ...] = field(default_factory=tuple)

    @property
    def sha256(self) -> str:
        return "sha256:" + hashlib.sha256(self.content.encode()).hexdigest()

    @property
    def has_losses(self) -> bool:
        return any(e.severity == "loss" for e in self.report)

    def to_dict(self) -> dict:
        return {"format": self.format, "content": self.content,
                "report": [e.to_dict() for e in self.report],
                "sha256": self.sha256}


# --------------------------------------------------------------------------
# Validation / normalisation de l'entrée
# --------------------------------------------------------------------------

def _fps(value: Any) -> Fraction:
    if isinstance(value, Fraction):
        fps = value
    elif isinstance(value, dict):
        fps = Fraction(int(value["num"]), int(value["den"]))
    elif isinstance(value, (tuple, list)) and len(value) == 2:
        fps = Fraction(int(value[0]), int(value[1]))
    elif isinstance(value, int) and not isinstance(value, bool):
        fps = Fraction(value)
    else:
        raise InterchangeError(f"fps rationnel requis, reçu {value!r}")
    if fps <= 0:
        raise InterchangeError("fps > 0 requis")
    return fps


def _speed(clip: Mapping) -> Fraction:
    raw = clip.get("speed", 1)
    if isinstance(raw, dict):
        speed = Fraction(int(raw["num"]), int(raw["den"]))
    elif isinstance(raw, int) and not isinstance(raw, bool):
        speed = Fraction(raw)
    elif isinstance(raw, float):
        speed = Fraction(raw).limit_denominator(10_000)
    else:
        raise InterchangeError(f"clip {clip.get('id')}: speed invalide")
    if speed <= 0:
        raise InterchangeError(f"clip {clip.get('id')}: speed > 0 requis")
    return speed


def _tracks(timeline: Mapping) -> dict[str, list[dict]]:
    if not isinstance(timeline, Mapping):
        raise InterchangeError("timeline: objet requis")
    clips = timeline.get("clips", [])
    if not isinstance(clips, list):
        raise InterchangeError("timeline.clips: liste requise")
    tracks: dict[str, list[dict]] = {}
    seen: set[str] = set()
    for clip in clips:
        if not isinstance(clip, dict):
            raise InterchangeError("clip: objet requis")
        cid, track = clip.get("id"), clip.get("track")
        if not isinstance(cid, str) or not cid or cid in seen:
            raise InterchangeError(f"clip id unique requis: {cid!r}")
        seen.add(cid)
        if not isinstance(track, str) or not track:
            raise InterchangeError(f"clip {cid}: track requis")
        for name in ("start_ticks", "source_in_ticks"):
            v = clip.get(name)
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                raise InterchangeError(f"clip {cid}: {name} entier ≥ 0 requis")
        dur = clip.get("duration_ticks")
        if not isinstance(dur, int) or isinstance(dur, bool) or dur <= 0:
            raise InterchangeError(f"clip {cid}: duration_ticks entier > 0 requis")
        _speed(clip)  # valide
        tracks.setdefault(track, []).append(clip)
    for track, items in tracks.items():
        items.sort(key=lambda c: (c["start_ticks"], c["id"]))
        for prev, cur in zip(items, items[1:]):
            if cur["start_ticks"] < prev["start_ticks"] + prev["duration_ticks"]:
                raise InterchangeError(
                    f"piste {track}: clips {prev['id']} et {cur['id']} "
                    "se chevauchent")
    return tracks


def _track_order(tracks: Mapping[str, list]) -> list[str]:
    def key(track: str):
        kind = track[:1].upper()
        return ({"V": 0, "A": 1}.get(kind, 2), track)
    return sorted(tracks, key=key)


def _kind(track: str) -> str:
    return "Audio" if track[:1].upper() == "A" else "Video"


def _frames(ticks: int, fps: Fraction) -> Fraction:
    return Fraction(ticks * fps.numerator, TICKS_PER_SECOND * fps.denominator)


def _num(value: Fraction):
    return value.numerator if value.denominator == 1 else float(value)


def _asset(assets: Mapping, clip: Mapping) -> Optional[Mapping]:
    asset_id = clip.get("asset")
    if isinstance(asset_id, str) and asset_id in assets:
        return assets[asset_id]
    return None


def _effects_loss(report, clip, fmt: str) -> None:
    effects = clip.get("effects") or []
    if effects:
        report.append(LossEntry(
            "effects_dropped", "loss",
            f"{fmt} ne transporte pas les effets {list(effects)} du clip "
            f"{clip['id']} (rendu à refaire dans le logiciel cible).",
            clip["id"], clip["track"]))


def _captions_loss(report, captions, fmt: str) -> None:
    for cap in captions or []:
        cues = cap.get("cues") or []
        if cues:
            report.append(LossEntry(
                "captions_dropped", "loss",
                f"{fmt} ne transporte pas les {len(cues)} cues "
                f"{cap.get('language', '?')} ; exporter un sidecar SRT/VTT.",
                None, cap.get("track_id")))


# --------------------------------------------------------------------------
# OTIO (JSON)
# --------------------------------------------------------------------------

def _rt(ticks: int, fps: Fraction) -> dict:
    return {"OTIO_SCHEMA": "RationalTime.1",
            "rate": _num(fps), "value": _num(_frames(ticks, fps))}


def _range(start_ticks: int, dur_ticks: int, fps: Fraction) -> dict:
    return {"OTIO_SCHEMA": "TimeRange.1",
            "start_time": _rt(start_ticks, fps),
            "duration": _rt(dur_ticks, fps)}


def export_otio(timeline: Mapping, assets: Optional[Mapping] = None,
                fps: Any = Fraction(30), captions: Optional[Sequence] = None,
                ) -> InterchangeResult:
    """OTIO JSON : toutes les pistes, gaps explicites, vitesse en
    LinearTimeWarp, effets préservés en metadata (signalés en info),
    captions en markers du stack (signalées en info)."""
    assets = assets or {}
    fps = _fps(fps)
    tracks = _tracks(timeline)
    report: list[LossEntry] = []
    otio_tracks = []
    for track in _track_order(tracks):
        children, cursor = [], 0
        for clip in tracks[track]:
            if clip["start_ticks"] > cursor:
                children.append({
                    "OTIO_SCHEMA": "Gap.1", "name": "",
                    "source_range": _range(
                        0, clip["start_ticks"] - cursor, fps),
                    "effects": [], "markers": [], "metadata": {}})
            asset = _asset(assets, clip)
            paths = (asset or {}).get("paths") or []
            if paths:
                reference: dict[str, Any] = {
                    "OTIO_SCHEMA": "ExternalReference.1",
                    "target_url": str(paths[0]), "metadata": {}}
                probe_dur = ((asset or {}).get("probe") or {}).get(
                    "duration_ticks")
                if isinstance(probe_dur, int) and probe_dur > 0:
                    reference["available_range"] = _range(0, probe_dur, fps)
            else:
                reference = {"OTIO_SCHEMA": "MissingReference.1",
                             "name": str(clip.get("asset") or clip["id"]),
                             "metadata": {}}
                report.append(LossEntry(
                    "media_missing", "warning",
                    f"clip {clip['id']}: média introuvable, "
                    "MissingReference émis.", clip["id"], track))
            effects = []
            speed = _speed(clip)
            if speed != 1:
                effects.append({
                    "OTIO_SCHEMA": "LinearTimeWarp.1", "name": "speed",
                    "effect_name": "LinearTimeWarp",
                    "time_scalar": _num(speed), "metadata": {}})
            if clip.get("effects"):
                report.append(LossEntry(
                    "effects_in_metadata", "info",
                    f"clip {clip['id']}: effets {list(clip['effects'])} "
                    "préservés en metadata yourcut, non interprétés par "
                    "les lecteurs OTIO standards.", clip["id"], track))
            children.append({
                "OTIO_SCHEMA": "Clip.2", "name": str(clip["id"]),
                "source_range": _range(clip["source_in_ticks"],
                                       clip["duration_ticks"], fps),
                "media_references": {"DEFAULT_MEDIA": reference},
                "active_media_reference_key": "DEFAULT_MEDIA",
                "effects": effects, "markers": [],
                "metadata": {"yourcut": {
                    "clip_id": clip["id"], "track": track,
                    "asset": clip.get("asset"),
                    "effects": list(clip.get("effects") or []),
                    "start_ticks": clip["start_ticks"]}}})
            cursor = clip["start_ticks"] + clip["duration_ticks"]
        otio_tracks.append({
            "OTIO_SCHEMA": "Track.1", "name": track, "kind": _kind(track),
            "children": children, "effects": [], "markers": [],
            "metadata": {"yourcut": {"track": track}}})
    markers = []
    for cap in captions or []:
        for cue in cap.get("cues") or []:
            markers.append({
                "OTIO_SCHEMA": "Marker.2",
                "name": str(cue.get("text", ""))[:120],
                "color": "GREEN",
                "marked_range": _range(
                    cue["start_ticks"],
                    cue["end_ticks"] - cue["start_ticks"], fps),
                "metadata": {"yourcut": {
                    "caption_language": cap.get("language"),
                    "cue_id": cue.get("id")}}})
        if cap.get("cues"):
            report.append(LossEntry(
                "captions_as_markers", "info",
                f"{len(cap['cues'])} cues {cap.get('language', '?')} "
                "exportées en markers OTIO, pas en piste de sous-titres.",
                None, cap.get("track_id")))
    doc = {
        "OTIO_SCHEMA": "Timeline.1",
        "name": str(timeline.get("name") or timeline.get("id") or "YourCut"),
        "global_start_time": _rt(0, fps),
        "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "tracks",
                   "children": otio_tracks, "effects": [],
                   "markers": markers,
                   "metadata": {"yourcut": {
                       "timeline_id": timeline.get("id"),
                       "ticks_per_second": TICKS_PER_SECOND}}},
        "metadata": {"yourcut": {"generator": "yourcut.export"}},
    }
    content = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=False)
    return InterchangeResult("otio", content + "\n", tuple(report))


# --------------------------------------------------------------------------
# EDL (CMX 3600)
# --------------------------------------------------------------------------

def _timecode(ticks: int, fps: Fraction) -> str:
    rate = round(float(fps))
    if rate <= 0:
        raise InterchangeError("fps trop bas pour un timecode EDL")
    total = round(float(_frames(ticks, fps)))
    frames, total = total % rate, total // rate
    seconds, total = total % 60, total // 60
    minutes, hours = total % 60, total // 60
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frames:02d}"


def _reel(asset: Optional[Mapping], clip: Mapping, report) -> str:
    raw = str((asset or {}).get("reel") or (asset or {}).get("name") or "")
    reel = re.sub(r"[^A-Z0-9]", "", raw.upper())[:8]
    if reel:
        return reel
    report.append(LossEntry(
        "synthetic_reel", "warning",
        f"clip {clip['id']}: pas de reel source, reel synthétique AX "
        "(relink manuel dans le logiciel cible).", clip["id"], clip["track"]))
    return "AX"


def export_edl(timeline: Mapping, assets: Optional[Mapping] = None,
               fps: Any = Fraction(30), captions: Optional[Sequence] = None,
               ) -> InterchangeResult:
    """EDL CMX 3600 : une seule piste vidéo (la première, V1), comme
    prouvé sur FilmCraft. Tout le reste est dans le rapport de pertes."""
    assets = assets or {}
    fps = _fps(fps)
    tracks = _tracks(timeline)
    report: list[LossEntry] = []
    video = [t for t in _track_order(tracks) if _kind(t) == "Video"]
    primary = video[0] if video else None
    for track in _track_order(tracks):
        if track != primary:
            report.append(LossEntry(
                "track_dropped", "loss",
                f"EDL ne garde qu'une piste vidéo ({primary}) ; la piste "
                f"{track} ({len(tracks[track])} clips) n'est pas exportée.",
                None, track))
    title = re.sub(r"[^\w .-]", "", str(
        timeline.get("name") or timeline.get("id") or "YourCut"))[:64]
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME", ""]
    event = 0
    for clip in tracks.get(primary, []):
        event += 1
        transition = clip.get("transition_in") or {}
        ttype = transition.get("type", "cut") if isinstance(
            transition, dict) else "cut"
        if ttype == "dissolve":
            dur = transition.get("duration_ticks") or clip["duration_ticks"]
            code = f"D {int(round(float(_frames(dur, fps)))):03d}"
        else:
            code = "C"
            if ttype != "cut":
                report.append(LossEntry(
                    "transition_dropped", "loss",
                    f"clip {clip['id']}: transition {ttype!r} remplacée "
                    "par une coupe franche en EDL.", clip["id"], primary))
        src_in = clip["source_in_ticks"]
        src_out = src_in + clip["duration_ticks"]
        rec_in = clip["start_ticks"]
        rec_out = rec_in + clip["duration_ticks"]
        lines.append(
            f"{event:03d}  {_reel(_asset(assets, clip), clip, report):<8} "
            f"V     {code:<8} {_timecode(src_in, fps)} "
            f"{_timecode(src_out, fps)} {_timecode(rec_in, fps)} "
            f"{_timecode(rec_out, fps)}")
        lines.append(f"* FROM CLIP NAME: {clip['id']}")
        _effects_loss(report, clip, "EDL")
        if _speed(clip) != 1:
            report.append(LossEntry(
                "speed_dropped", "loss",
                f"clip {clip['id']}: vitesse {_speed(clip)} non "
                "transportée en EDL (durées source = durées timeline).",
                clip["id"], primary))
    _captions_loss(report, captions, "EDL")
    return InterchangeResult("edl", "\n".join(lines) + "\n", tuple(report))


# --------------------------------------------------------------------------
# FCPXML
# --------------------------------------------------------------------------

def _fcptime(ticks: int) -> str:
    seconds = Fraction(ticks, TICKS_PER_SECOND)
    if seconds.denominator == 1:
        return f"{seconds.numerator}s"
    return f"{seconds.numerator}/{seconds.denominator}s"


def export_fcpxml(timeline: Mapping, assets: Optional[Mapping] = None,
                  fps: Any = Fraction(30),
                  captions: Optional[Sequence] = None,
                  width: int = 1920, height: int = 1080,
                  ) -> InterchangeResult:
    """FCPXML 1.11 : piste vidéo principale en storyline, autres pistes
    en clips connectés (lane ±), générateurs/effets/captions/vitesse
    signalés dans le rapport de pertes."""
    assets = assets or {}
    fps = _fps(fps)
    tracks = _tracks(timeline)
    report: list[LossEntry] = []
    order = _track_order(tracks)
    video = [t for t in order if _kind(t) == "Video"]
    primary = video[0] if video else None
    total = max((c["start_ticks"] + c["duration_ticks"]
                 for items in tracks.values() for c in items), default=0)

    root = ET.Element("fcpxml", {"version": "1.11"})
    resources = ET.SubElement(root, "resources")
    frame_dur = Fraction(fps.denominator, fps.numerator)
    ET.SubElement(resources, "format", {
        "id": "r1", "name": f"FFVideoFormat{height}p{round(float(fps))}",
        "frameDuration": f"{frame_dur.numerator}/{frame_dur.denominator}s",
        "width": str(width), "height": str(height)})
    asset_ids: dict[str, str] = {}
    for i, (asset_id, asset) in enumerate(sorted(assets.items()), start=2):
        paths = (asset or {}).get("paths") or []
        if not paths:
            continue
        rid = f"r{i}"
        asset_ids[asset_id] = rid
        probe_dur = ((asset or {}).get("probe") or {}).get("duration_ticks")
        el = ET.SubElement(resources, "asset", {
            "id": rid, "name": str((asset or {}).get("name") or asset_id),
            "start": "0s",
            "duration": _fcptime(probe_dur) if isinstance(
                probe_dur, int) and probe_dur > 0 else _fcptime(total),
            "hasVideo": "1" if (asset or {}).get("kind") != "audio" else "0",
            "hasAudio": "1", "format": "r1",
            "audioSources": "1", "audioChannels": "2",
            "audioRate": "48000"})
        ET.SubElement(el, "media-rep", {
            "kind": "original-media", "src": str(paths[0])})

    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", {
        "name": str(timeline.get("name") or "YourCut")})
    project = ET.SubElement(event, "project", {
        "name": str(timeline.get("name") or timeline.get("id") or "YourCut")})
    sequence = ET.SubElement(project, "sequence", {
        "format": "r1", "duration": _fcptime(total),
        "tcStart": "0s", "tcFormat": "NDF",
        "audioLayout": "stereo", "audioRate": "48k"})
    spine = ET.SubElement(sequence, "spine")

    def emit(parent, clip, lane: Optional[int]) -> None:
        asset_id = clip.get("asset")
        _effects_loss(report, clip, "FCPXML")
        if _speed(clip) != 1:
            report.append(LossEntry(
                "speed_dropped", "loss",
                f"clip {clip['id']}: vitesse {_speed(clip)} non "
                "transportée en FCPXML (pas de timeMap émis).",
                clip["id"], clip["track"]))
        transition = clip.get("transition_in") or {}
        if isinstance(transition, dict) and transition.get("type") not in (
                None, "cut"):
            report.append(LossEntry(
                "transition_dropped", "loss",
                f"clip {clip['id']}: transition "
                f"{transition.get('type')!r} non émise en FCPXML.",
                clip["id"], clip["track"]))
        attrs = {"offset": _fcptime(clip["start_ticks"]),
                 "name": str(clip["id"]),
                 "start": _fcptime(clip["source_in_ticks"]),
                 "duration": _fcptime(clip["duration_ticks"])}
        if lane is not None:
            attrs["lane"] = str(lane)
        if isinstance(asset_id, str) and asset_id in asset_ids:
            attrs["ref"] = asset_ids[asset_id]
            ET.SubElement(parent, "asset-clip", attrs)
        else:
            report.append(LossEntry(
                "generator_dropped", "loss",
                f"clip {clip['id']}: générateur/sans média, remplacé par "
                "un gap en FCPXML.", clip["id"], clip["track"]))
            gap = {"offset": attrs["offset"], "name": attrs["name"],
                   "start": "0s", "duration": attrs["duration"]}
            if lane is not None:
                gap["lane"] = str(lane)
            ET.SubElement(parent, "gap", gap)

    cursor = 0
    for clip in tracks.get(primary, []):
        if clip["start_ticks"] > cursor:
            ET.SubElement(spine, "gap", {
                "offset": _fcptime(cursor), "name": "Gap", "start": "0s",
                "duration": _fcptime(clip["start_ticks"] - cursor)})
        emit(spine, clip, None)
        cursor = clip["start_ticks"] + clip["duration_ticks"]
    lane = 0
    for track in order:
        if track == primary:
            continue
        lane += 1
        signed = lane if _kind(track) == "Video" else -lane
        for clip in tracks[track]:
            emit(spine, clip, signed)
    _captions_loss(report, captions, "FCPXML")
    ET.indent(root)
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<!DOCTYPE fcpxml>\n'
               + ET.tostring(root, encoding="unicode") + "\n")
    return InterchangeResult("fcpxml", content, tuple(report))


_FORMATS = {"otio": export_otio, "edl": export_edl, "fcpxml": export_fcpxml}


def export_interchange(fmt: str, timeline: Mapping, **kwargs,
                       ) -> InterchangeResult:
    """Point d'entrée unique (futur outil ``yourcut.export_interchange``) :
    le rapport de pertes fait partie du retour, toujours."""
    # AAF/OMF sont des formats connus mais binaires (conteneur CFB) :
    # refus typé honnête, pas « format inconnu ». Aucun format ouvert
    # ici ; le pont vers l'écrivain libre craft-aaf (FilmCraft) reste
    # un chantier séparé (conversion de modèle + canal binaire).
    if isinstance(fmt, str) and fmt.lower() in ("aaf", "omf"):
        raise InterchangeError(
            f"format {fmt.lower()!r} connu mais non branché : binaire "
            "CFB, pipeline actuel texte (otio|edl|fcpxml) ; écrivain "
            "libre craft-aaf présent côté FilmCraft, pont à faire. "
            "Aucun fichier exporté.",
            code="binary_format_unsupported")
    try:
        fn = _FORMATS[fmt]
    except KeyError:
        raise InterchangeError(
            f"format inconnu: {fmt!r} (otio|edl|fcpxml)",
            code="unknown_format") from None
    return fn(timeline, **kwargs)
