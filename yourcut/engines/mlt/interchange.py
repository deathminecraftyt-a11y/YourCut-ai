"""Timeline JSON (simple) -> MLT XML interchange, with an explicit loss report.

Pure Python stdlib. Nothing here links to or copies MLT/melt: this module only
* writes MLT XML text (a documented interchange format), and
* hands that file to the external ``melt`` binary as a separate process
  (see runner.py). MLT's GPL modules therefore stay in their own process,
  exactly like the FFmpeg engine next door.

Supported timeline JSON (version 1)::

    {
      "version": 1,
      "title": "demo",
      "profile": {"width": 1280, "height": 720, "fps_num": 30, "fps_den": 1},
      "tracks": [                       # tracks[0] is the BOTTOM track
        {"id": "V1", "kind": "video", "clips": [
          {"id": "c1", "start_frame": 0, "in_frame": 0, "out_frame": 29,
           "source": {"kind": "file", "path": "/media/a.mp4"}},
          {"id": "c2", "start_frame": 30, "in_frame": 0, "out_frame": 29,
           "source": {"kind": "color", "color": "#1D4ED8"}, "gain_db": -6}
        ]},
        {"id": "A1", "kind": "audio", "clips": [
          {"id": "c3", "start_frame": 0, "in_frame": 0, "out_frame": 59,
           "source": {"kind": "tone", "frequency_hz": 440}}
        ]}
      ]
    }

Frame numbers are integers; ``out_frame`` is inclusive (MLT convention).
Anything this interchange cannot represent faithfully is NOT silently
dropped: it is recorded in the LossReport (code, severity, JSON path,
detail) and the timing of the timeline is preserved with placeholders
where a clip cannot be represented at all.
"""
from __future__ import annotations

import json
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

SCHEMA_VERSION = 1
GENERATOR = "yourcut-mlt-interchange/1"

_SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")
_NAMED_COLORS = {
    "black", "white", "red", "green", "blue", "yellow", "cyan", "magenta",
    "gray", "grey", "orange", "purple", "pink", "brown", "transparent",
}
_TOP_KEYS = {"version", "title", "profile", "tracks"}
_PROFILE_KEYS = {"width", "height", "fps_num", "fps_den"}
_TRACK_KEYS = {"id", "kind", "name", "clips", "muted", "hidden"}
_CLIP_KEYS = {
    "id", "name", "source", "start_frame", "in_frame", "out_frame",
    "gain_db", "muted", "opacity", "speed", "effects",
    "transition_in", "transition_out",
}
_SOURCE_KEYS = {
    "file": {"kind", "path"},
    "color": {"kind", "color"},
    "tone": {"kind", "frequency_hz"},
    "silence": {"kind"},
    "text": {"kind", "text"},
}
GAIN_MIN_DB, GAIN_MAX_DB = -60.0, 24.0


# ---------------------------------------------------------------- loss report
@dataclass(frozen=True)
class LossEntry:
    code: str
    severity: str  # "info" | "minor" | "major"
    path: str      # JSON path, e.g. tracks[0].clips[1].effects[0]
    detail: str

    def to_dict(self) -> dict:
        return {"code": self.code, "severity": self.severity,
                "path": self.path, "detail": self.detail}


@dataclass
class LossReport:
    entries: list = field(default_factory=list)

    def add(self, code: str, severity: str, path: str, detail: str) -> None:
        self.entries.append(LossEntry(code, severity, path, detail))

    @property
    def has_major(self) -> bool:
        return any(e.severity == "major" for e in self.entries)

    def codes(self) -> list:
        return [e.code for e in self.entries]

    def to_dict(self) -> dict:
        return {
            "generator": GENERATOR,
            "lossless": not self.entries,
            "counts": {s: sum(1 for e in self.entries if e.severity == s)
                       for s in ("info", "minor", "major")},
            "entries": [e.to_dict() for e in self.entries],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"


# ------------------------------------------------------------------- model
@dataclass(frozen=True)
class Profile:
    width: int
    height: int
    fps_num: int
    fps_den: int

    @property
    def fps(self) -> float:
        return self.fps_num / self.fps_den


@dataclass(frozen=True)
class Clip:
    id: str
    name: str
    source_kind: str        # file | color | tone | silence | placeholder
    resource: str           # path / color / frequency, MLT-ready
    start_frame: int
    in_frame: int
    out_frame: int
    gain_db: float = 0.0
    muted: bool = False

    @property
    def duration_frames(self) -> int:
        return self.out_frame - self.in_frame + 1

    @property
    def end_frame(self) -> int:  # exclusive, on the timeline
        return self.start_frame + self.duration_frames


@dataclass(frozen=True)
class Track:
    id: str
    kind: str               # video | audio
    name: str
    clips: tuple = ()
    hidden: bool = False


@dataclass(frozen=True)
class Timeline:
    title: str
    profile: Profile
    tracks: tuple = ()

    @property
    def total_frames(self) -> int:
        ends = [c.end_frame for t in self.tracks for c in t.clips]
        return max(ends) if ends else 0


# ------------------------------------------------------------------ parsing
def _require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError(msg)


def _int_field(obj: dict, key: str, path: str, *, minimum: int) -> int:
    value = obj.get(key)
    _require(isinstance(value, int) and not isinstance(value, bool),
             f"{path}.{key} must be an integer")
    _require(value >= minimum, f"{path}.{key} must be >= {minimum}")
    return value


def _unknown_keys(obj: dict, known: set, path: str, loss: LossReport) -> None:
    for key in sorted(set(obj) - known):
        loss.add("unsupported_key", "minor", f"{path}.{key}",
                 f"key {key!r} is not represented in MLT interchange v1")


def _sanitize_id(raw, fallback: str, path: str, loss: LossReport) -> str:
    if isinstance(raw, str) and _SAFE_ID.match(raw):
        return raw
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", str(raw))[:64] if raw else ""
    if not cleaned or not re.match(r"^[A-Za-z_]", cleaned):
        cleaned = fallback
    loss.add("id_sanitized", "info", path,
             f"id {raw!r} rewritten to {cleaned!r} for MLT XML")
    return cleaned


def _parse_source(src, path: str, loss: LossReport, check_files: bool):
    """Return (source_kind, resource, muted_by_source)."""
    _require(isinstance(src, dict), f"{path} must be an object")
    kind = src.get("kind")
    _require(isinstance(kind, str) and kind, f"{path}.kind is required")
    if kind in _SOURCE_KEYS:
        _unknown_keys(src, _SOURCE_KEYS[kind], path, loss)
    if kind == "file":
        p = src.get("path")
        _require(isinstance(p, str) and p.strip(), f"{path}.path is required")
        if check_files and not Path(p).is_file():
            loss.add("missing_file", "major", f"{path}.path",
                     "source file not found at generation time; "
                     "melt will fail or show black for this clip")
        return "file", p, False
    if kind == "color":
        color = src.get("color")
        _require(isinstance(color, str) and
                 (_HEX_COLOR.match(color) or color.lower() in _NAMED_COLORS),
                 f"{path}.color must be #RRGGBB or a basic color name")
        return "color", color, False
    if kind == "tone":
        freq = src.get("frequency_hz")
        _require(isinstance(freq, (int, float)) and not isinstance(freq, bool)
                 and 20 <= float(freq) <= 20000,
                 f"{path}.frequency_hz must be within 20..20000")
        return "tone", str(int(freq)) if float(freq).is_integer() else str(freq), False
    if kind == "silence":
        return "silence", "black", True
    if kind == "text":
        loss.add("text_placeholder", "major", path,
                 "text/title clips are not generated by interchange v1; "
                 "replaced by black, timing preserved")
        return "placeholder", "black", True
    loss.add("unknown_source_placeholder", "major", path,
             f"source kind {kind!r} is not supported; replaced by black, "
             "timing preserved")
    return "placeholder", "black", True


def _parse_clip(raw, path: str, track_muted: bool, loss: LossReport,
                check_files: bool) -> Clip:
    _require(isinstance(raw, dict), f"{path} must be an object")
    _unknown_keys(raw, _CLIP_KEYS, path, loss)
    clip_id = _sanitize_id(raw.get("id"), "clip", f"{path}.id", loss)
    start = _int_field(raw, "start_frame", path, minimum=0)
    in_f = _int_field(raw, "in_frame", path, minimum=0)
    out_f = _int_field(raw, "out_frame", path, minimum=0)
    _require(out_f >= in_f, f"{path}.out_frame must be >= in_frame")
    kind, resource, src_muted = _parse_source(
        raw.get("source"), f"{path}.source", loss, check_files)

    gain = raw.get("gain_db", 0.0)
    _require(isinstance(gain, (int, float)) and not isinstance(gain, bool)
             and math.isfinite(float(gain)), f"{path}.gain_db must be a number")
    gain = float(gain)
    muted = bool(raw.get("muted", False)) or track_muted or src_muted

    effects = raw.get("effects", [])
    _require(isinstance(effects, list), f"{path}.effects must be a list")
    for i, eff in enumerate(effects):
        epath = f"{path}.effects[{i}]"
        ekind = eff.get("kind") if isinstance(eff, dict) else eff
        if ekind == "gain" and isinstance(eff, dict) \
                and isinstance(eff.get("gain_db"), (int, float)):
            gain += float(eff["gain_db"])
        elif ekind == "mute":
            muted = True
        else:
            loss.add("unsupported_effect", "major", epath,
                     f"effect {ekind!r} is not mapped to an MLT filter "
                     "by interchange v1 and was dropped")
    if not (GAIN_MIN_DB <= gain <= GAIN_MAX_DB):
        clamped = min(max(gain, GAIN_MIN_DB), GAIN_MAX_DB)
        loss.add("gain_clamped", "minor", f"{path}.gain_db",
                 f"gain {gain:g} dB clamped to {clamped:g} dB")
        gain = clamped

    opacity = raw.get("opacity", 1.0)
    if opacity != 1.0:
        loss.add("opacity_not_applied", "major", f"{path}.opacity",
                 f"opacity {opacity!r} is not applied by interchange v1; "
                 "clip is fully opaque in the MLT output")
    speed = raw.get("speed", 1.0)
    if speed != 1.0:
        loss.add("speed_not_applied", "major", f"{path}.speed",
                 f"speed {speed!r} is not applied by interchange v1; "
                 "clip plays at 1.0x, timeline timing unchanged")
    for key in ("transition_in", "transition_out"):
        if raw.get(key):
            loss.add("unsupported_transition", "major", f"{path}.{key}",
                     f"{key} {raw[key]!r} is not generated by interchange "
                     "v1; hard cut in the MLT output")
    name = raw.get("name") if isinstance(raw.get("name"), str) else clip_id
    return Clip(id=clip_id, name=name, source_kind=kind, resource=resource,
                start_frame=start, in_frame=in_f, out_frame=out_f,
                gain_db=gain, muted=muted)


def parse_timeline(data, *, check_files: bool = False):
    """Validate timeline JSON (dict) -> (Timeline, LossReport).

    Structural problems raise ValueError; representational losses are
    collected in the report instead of raising.
    """
    loss = LossReport()
    _require(isinstance(data, dict), "timeline must be a JSON object")
    _unknown_keys(data, _TOP_KEYS, "$", loss)
    version = data.get("version", SCHEMA_VERSION)
    _require(version == SCHEMA_VERSION,
             f"unsupported timeline version {version!r} (expected 1)")

    prof = data.get("profile")
    _require(isinstance(prof, dict), "$.profile must be an object")
    _unknown_keys(prof, _PROFILE_KEYS, "$.profile", loss)
    width = _int_field(prof, "width", "$.profile", minimum=16)
    height = _int_field(prof, "height", "$.profile", minimum=16)
    fps_num = _int_field(prof, "fps_num", "$.profile", minimum=1)
    fps_den = _int_field(prof, "fps_den", "$.profile", minimum=1)
    _require(width <= 7680 and height <= 4320, "profile exceeds 7680x4320")
    _require(1 <= fps_num / fps_den <= 120, "profile fps must be within 1..120")
    profile = Profile(width, height, fps_num, fps_den)

    raw_tracks = data.get("tracks")
    _require(isinstance(raw_tracks, list) and raw_tracks,
             "$.tracks must be a non-empty list")
    tracks, seen_clip_ids = [], set()
    for ti, raw_track in enumerate(raw_tracks):
        tpath = f"tracks[{ti}]"
        _require(isinstance(raw_track, dict), f"{tpath} must be an object")
        _unknown_keys(raw_track, _TRACK_KEYS, tpath, loss)
        kind = raw_track.get("kind", "video")
        _require(kind in ("video", "audio"),
                 f"{tpath}.kind must be 'video' or 'audio'")
        track_id = _sanitize_id(raw_track.get("id"), f"track{ti}",
                                f"{tpath}.id", loss)
        hidden = bool(raw_track.get("hidden", False))
        if hidden:
            loss.add("hidden_track_skipped", "major", tpath,
                     "hidden track rendered as blank; its clips are kept "
                     "out of the MLT output")
        raw_clips = raw_track.get("clips", [])
        _require(isinstance(raw_clips, list), f"{tpath}.clips must be a list")
        clips = []
        for ci, raw_clip in enumerate(raw_clips):
            clip = _parse_clip(raw_clip, f"{tpath}.clips[{ci}]",
                               bool(raw_track.get("muted", False)),
                               loss, check_files)
            if clip.id in seen_clip_ids:
                loss.add("duplicate_clip_id", "minor",
                         f"{tpath}.clips[{ci}].id",
                         f"duplicate clip id {clip.id!r}; MLT producer ids "
                         "are made unique with a suffix")
            seen_clip_ids.add(clip.id)
            clips.append(clip)
        clips.sort(key=lambda c: c.start_frame)
        for prev, nxt in zip(clips, clips[1:]):
            _require(nxt.start_frame >= prev.end_frame,
                     f"{tpath}: clips {prev.id!r} and {nxt.id!r} overlap; "
                     "overlaps on one track are rejected, not guessed")
        name = raw_track.get("name") if isinstance(raw_track.get("name"), str) \
            else track_id
        tracks.append(Track(id=track_id, kind=kind, name=name,
                            clips=tuple(clips), hidden=hidden))
    timeline = Timeline(title=str(data.get("title") or "YourCut timeline"),
                        profile=profile, tracks=tuple(tracks))
    _require(timeline.total_frames > 0, "timeline has no clips / zero duration")
    return timeline, loss


# -------------------------------------------------------------- XML writing
def _prop(parent: ET.Element, name: str, value) -> None:
    el = ET.SubElement(parent, "property", {"name": name})
    el.text = str(value)


_MLT_SERVICE = {"file": "avformat-novalidate", "color": "color",
                "tone": "tone", "silence": "color", "placeholder": "color"}


def _producer_id(clip: Clip, index: int, used: set) -> str:
    base = f"producer_{clip.id}"
    pid, n = base, 2
    while pid in used:
        pid = f"{base}_{n}"
        n += 1
    used.add(pid)
    return pid


def timeline_to_mlt_xml(data, *, check_files: bool = False):
    """Timeline dict (or parsed Timeline) -> (mlt_xml_str, LossReport).

    Deterministic: same input, byte-identical output. Positions are integer
    frame numbers (exact, no timecode rounding).
    """
    if isinstance(data, Timeline):
        timeline, loss = data, LossReport()
    else:
        timeline, loss = parse_timeline(data, check_files=check_files)
    p, total = timeline.profile, timeline.total_frames
    aspect = Fraction(p.width, p.height)

    root = ET.Element("mlt", {
        "LC_NUMERIC": "C", "version": "7.0.0", "producer": "timeline",
        "title": timeline.title,
    })
    ET.SubElement(root, "profile", {
        "description": "yourcut", "width": str(p.width),
        "height": str(p.height), "progressive": "1",
        "sample_aspect_num": "1", "sample_aspect_den": "1",
        "display_aspect_num": str(aspect.numerator),
        "display_aspect_den": str(aspect.denominator),
        "frame_rate_num": str(p.fps_num), "frame_rate_den": str(p.fps_den),
        "colorspace": "709",
    })

    # Background: opaque black under everything, silent.
    bg = ET.SubElement(root, "producer",
                       {"id": "background", "in": "0", "out": str(total - 1)})
    _prop(bg, "length", total)
    _prop(bg, "eof", "pause")
    _prop(bg, "resource", "black")
    _prop(bg, "mlt_service", "color")
    bg_playlist = ET.SubElement(root, "playlist", {"id": "playlist_background"})
    ET.SubElement(bg_playlist, "entry", {
        "producer": "background", "in": "0", "out": str(total - 1)})

    used_ids = {"background"}
    playlist_ids = []
    for ti, track in enumerate(timeline.tracks):
        playlist_id = f"playlist_{ti}_{track.id}"
        playlist_ids.append(playlist_id)
        # Producers first (MLT allows any order, this stays readable).
        producer_ids = {}
        if not track.hidden:
            for ci, clip in enumerate(track.clips):
                pid = _producer_id(clip, ci, used_ids)
                producer_ids[ci] = pid
                prod = ET.SubElement(root, "producer", {
                    "id": pid, "in": str(clip.in_frame),
                    "out": str(clip.out_frame)})
                _prop(prod, "length", clip.out_frame + 1)
                _prop(prod, "eof", "pause")
                _prop(prod, "resource", clip.resource)
                if clip.source_kind == "tone":
                    # MLT's tone producer reads the "frequency" property
                    # (default 1000 Hz), not "resource" — proven by a real
                    # melt render measuring 1000 Hz for a 440 Hz clip
                    # (2026-12-21) before this property was emitted.
                    _prop(prod, "frequency", clip.resource)
                _prop(prod, "mlt_service", _MLT_SERVICE[clip.source_kind])
                _prop(prod, "yourcut:clip_id", clip.id)
                _prop(prod, "yourcut:name", clip.name)
                _prop(prod, "yourcut:source_kind", clip.source_kind)
                if clip.muted and clip.source_kind == "file":
                    _prop(prod, "audio_index", -1)
                if clip.gain_db != 0.0 and not clip.muted:
                    filt = ET.SubElement(prod, "filter", {
                        "id": f"{pid}_gain", "in": str(clip.in_frame),
                        "out": str(clip.out_frame)})
                    _prop(filt, "mlt_service", "volume")
                    _prop(filt, "window", 75)
                    _prop(filt, "max_gain", f"{GAIN_MAX_DB:g}dB")
                    _prop(filt, "level", f"{clip.gain_db:g}dB")
        playlist = ET.SubElement(root, "playlist", {"id": playlist_id})
        _prop(playlist, "yourcut:track_id", track.id)
        _prop(playlist, "yourcut:track_kind", track.kind)
        cursor = 0
        if not track.hidden:
            for ci, clip in enumerate(track.clips):
                if clip.start_frame > cursor:
                    ET.SubElement(playlist, "blank",
                                  {"length": str(clip.start_frame - cursor)})
                ET.SubElement(playlist, "entry", {
                    "producer": producer_ids[ci],
                    "in": str(clip.in_frame), "out": str(clip.out_frame)})
                cursor = clip.end_frame
        if cursor < total:
            ET.SubElement(playlist, "blank", {"length": str(total - cursor)})

    tractor = ET.SubElement(root, "tractor", {
        "id": "timeline", "in": "0", "out": str(total - 1),
        "title": timeline.title})
    _prop(tractor, "yourcut:generator", GENERATOR)
    ET.SubElement(tractor, "track",
                  {"producer": "playlist_background", "hide": "audio"})
    for track, playlist_id in zip(timeline.tracks, playlist_ids):
        attrs = {"producer": playlist_id}
        if track.kind == "audio":
            attrs["hide"] = "video"  # never paint over the video tracks
        ET.SubElement(tractor, "track", attrs)
    # Audio: mix every track over the accumulated result (a_track=0).
    # Video: composite each video track over the accumulated result.
    for ti, track in enumerate(timeline.tracks):
        b_track = ti + 1  # +1 for the background track
        mix = ET.SubElement(tractor, "transition",
                            {"id": f"transition_mix_{b_track}"})
        _prop(mix, "a_track", 0)
        _prop(mix, "b_track", b_track)
        _prop(mix, "mlt_service", "mix")
        _prop(mix, "always_active", 1)
        _prop(mix, "sum", 1)
        if track.kind == "video" and not track.hidden:
            comp = ET.SubElement(tractor, "transition",
                                 {"id": f"transition_composite_{b_track}"})
            _prop(comp, "a_track", 0)
            _prop(comp, "b_track", b_track)
            _prop(comp, "mlt_service", "composite")
            _prop(comp, "always_active", 1)
            _prop(comp, "distort", 0)
            _prop(comp, "fill", 1)

    ET.indent(root, space="  ")
    xml = ET.tostring(root, encoding="unicode", xml_declaration=False)
    return '<?xml version="1.0" standalone="no"?>\n' + xml + "\n", loss


def write_mlt(data, mlt_path, *, loss_path=None, check_files: bool = False):
    """Write .mlt XML (and optionally the loss report JSON). Returns report."""
    xml, loss = timeline_to_mlt_xml(data, check_files=check_files)
    Path(mlt_path).write_text(xml, encoding="utf-8")
    if loss_path is not None:
        Path(loss_path).write_text(loss.to_json(), encoding="utf-8")
    return loss


# ------------------------------------------------------------- XML checking
def validate_mlt_xml(xml: str) -> dict:
    """Structural validation usable without melt: well-formed XML, profile,
    every entry/track reference resolves, in<=out, playlists cover the
    tractor duration. Raises ValueError on any problem."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ValueError(f"MLT XML is not well-formed: {exc}") from exc
    _require(root.tag == "mlt", "root element must be <mlt>")
    profile = root.find("profile")
    _require(profile is not None, "missing <profile>")
    for attr in ("width", "height", "frame_rate_num", "frame_rate_den"):
        _require(profile.get(attr, "").isdigit() and int(profile.get(attr)) > 0,
                 f"profile {attr} must be a positive integer")
    producers = {el.get("id") for el in root.findall("producer")}
    playlists = {el.get("id"): el for el in root.findall("playlist")}
    _require(producers and playlists, "need at least one producer and playlist")
    tractor = root.find("tractor[@id='timeline']")
    _require(tractor is not None, "missing tractor#timeline")
    _require(root.get("producer") == "timeline",
             "root producer attribute must point at the timeline tractor")
    total = int(tractor.get("out")) - int(tractor.get("in")) + 1
    _require(total > 0, "tractor duration must be positive")
    entries = 0
    for playlist in playlists.values():
        covered = 0
        for child in playlist:
            if child.tag == "blank":
                covered += int(child.get("length"))
            elif child.tag == "entry":
                entries += 1
                _require(child.get("producer") in producers,
                         f"entry references unknown producer "
                         f"{child.get('producer')!r}")
                _require(int(child.get("in")) <= int(child.get("out")),
                         "entry in must be <= out")
                covered += int(child.get("out")) - int(child.get("in")) + 1
        _require(covered == total,
                 f"playlist {playlist.get('id')!r} covers {covered} frames, "
                 f"tractor is {total}")
    for track in tractor.findall("track"):
        _require(track.get("producer") in playlists,
                 f"tractor track references unknown playlist "
                 f"{track.get('producer')!r}")
    return {
        "width": int(profile.get("width")), "height": int(profile.get("height")),
        "fps_num": int(profile.get("frame_rate_num")),
        "fps_den": int(profile.get("frame_rate_den")),
        "total_frames": total, "producers": len(producers),
        "playlists": len(playlists), "entries": entries,
        "transitions": len(tractor.findall("transition")),
    }


def synthetic_timeline() -> dict:
    """1 second, 320x180@30: royal-blue color clip + 440 Hz tone track."""
    return {
        "version": 1, "title": "yourcut-mlt-synthetic-1s",
        "profile": {"width": 320, "height": 180, "fps_num": 30, "fps_den": 1},
        "tracks": [
            {"id": "V1", "kind": "video", "clips": [
                {"id": "blue", "start_frame": 0, "in_frame": 0, "out_frame": 29,
                 "source": {"kind": "color", "color": "#1D4ED8"}}]},
            {"id": "A1", "kind": "audio", "clips": [
                {"id": "tone", "start_frame": 0, "in_frame": 0, "out_frame": 29,
                 "source": {"kind": "tone", "frequency_hz": 440},
                 "gain_db": -12}]},
        ],
    }
