"""Pure-logic export plan validation (agent 096, ids 837-844).

No rendering, no shell, no free paths: outputs are named by a safe stem and
referenced by project/timeline/track ids only. The validated plan is what a
typed yourcut.export_* AI tool would hand to FilmCraft/SoundCraft or to
yourcut/export after approval of the exact plan. QA fields follow the
in-this-town-qa-video skill: check duration/resolution/audio/no unintended
black frame, and list honestly what stays unverified.
"""
import math
import re

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_STEM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

STILL_FORMATS = ("png", "jpeg", "tiff", "bmp")
SEQUENCE_FORMATS = ("png", "tiff", "bmp", "jpg", "tga", "dpx", "exr")
SUBTITLE_FORMATS = ("srt", "vtt")
AUDIO_FORMATS = ("wav", "aiff", "flac", "mp3")
XML_FORMATS = ("fcpxml", "fcp7xml", "mlt")
# kind -> (feature_id, ai_tool, allowed formats, known losses)
KINDS = {
    "still": (837, "yourcut.export_still", STILL_FORMATS, ()),
    "image_sequence": (838, "yourcut.export_image_sequence",
                       SEQUENCE_FORMATS, ()),
    "subtitles": (839, "yourcut.export_subtitles", SUBTITLE_FORMATS,
                  ("styles/positions lost in srt",)),
    "audio_tracks": (840, "yourcut.export_audio_tracks", AUDIO_FORMATS,
                     ("video dropped",)),
    "stems": (841, "yourcut.export_stems", ("wav", "aiff", "flac"),
              ("bus effects baked per stem",)),
    "xml": (842, "yourcut.export_interchange", XML_FORMATS,
            ("effects/generators in metadata or dropped",)),
    "aaf": (843, "yourcut.export_interchange", ("aaf",),
            ("gains/fades/inserts may be lost",)),
    "edl": (844, "yourcut.export_interchange", ("edl",),
            ("single video track", "transitions become cuts",
             "captions dropped")),
}
QA_CHECKS = ("duration", "resolution", "audio_present",
             "no_unintended_black_frame", "phone_readable")


def _id(value, field):
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} must be a safe id")
    return value


def _num(value, field, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{field} out of range [{lo}, {hi}]")
    return v


def sequence_filename(stem, index, count, fmt):
    """838 - numbered still name, padding grows with the frame count."""
    if not isinstance(stem, str) or not _STEM.match(stem):
        raise ValueError("stem must be a safe name (no path)")
    if fmt not in SEQUENCE_FORMATS:
        raise ValueError(f"unknown sequence format {fmt!r}")
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError("count must be a positive int")
    if not isinstance(index, int) or isinstance(index, bool) \
            or not 0 <= index < count:
        raise ValueError("index out of range")
    width = max(4, len(str(count - 1)))
    return f"{stem}{index:0{width}d}.{fmt}"


def _timestamp(seconds, comma):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    sep = "," if comma else "."
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def render_subtitles(cues, fmt="srt"):
    """839 - pure SRT/VTT rendering; cues sorted, non-overlapping, sanitized
    so cue text cannot forge a new cue (no blank lines / '-->' inside)."""
    if fmt not in SUBTITLE_FORMATS:
        raise ValueError(f"unknown subtitle format {fmt!r}")
    if not cues:
        raise ValueError("at least one cue required")
    cleaned, prev_end = [], 0.0
    for cue in cues:
        start = _num(cue["start_s"], "start_s", 0, 86400)
        end = _num(cue["end_s"], "end_s", 0, 86400)
        if end <= start or start < prev_end:
            raise ValueError("cues must be ordered, non-overlapping, end>start")
        text = " ".join(str(cue["text"]).replace("-->", "->").split())
        if not text:
            raise ValueError("cue text must not be empty")
        cleaned.append((start, end, text))
        prev_end = end
    if fmt == "srt":
        return "\n\n".join(
            f"{i}\n{_timestamp(a, True)} --> {_timestamp(b, True)}\n{t}"
            for i, (a, b, t) in enumerate(cleaned, 1)) + "\n"
    return "WEBVTT\n\n" + "\n\n".join(
        f"{_timestamp(a, False)} --> {_timestamp(b, False)}\n{t}"
        for a, b, t in cleaned) + "\n"


def plan_export(kind, *, project_id, timeline_id, stem, fmt,
                at_s=None, frame_count=None, track_ids=None,
                sample_rate_hz=48000, bit_depth=24):
    """Validate one export request (837-844) and return the typed plan.

    track_ids is required for audio_tracks/stems (one output per track/bus,
    duplicates refused). Still needs at_s; image_sequence needs frame_count.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown export kind {kind!r}")
    feature_id, ai_tool, formats, losses = KINDS[kind]
    if fmt not in formats:
        raise ValueError(f"format {fmt!r} not allowed for {kind} {formats}")
    if not isinstance(stem, str) or not _STEM.match(stem):
        raise ValueError("stem must be a safe name (no path)")
    plan = {
        "feature_id": feature_id, "kind": kind, "ai_tool": ai_tool,
        "project_id": _id(project_id, "project_id"),
        "timeline_id": _id(timeline_id, "timeline_id"),
        "format": fmt, "approval": "write: approval of exact plan",
        "loss_report": list(losses), "qa_checks": list(QA_CHECKS),
        "unverified_until_rendered": True,
    }
    if kind == "still":
        plan["at_s"] = _num(at_s, "at_s", 0, 86400)
        plan["outputs"] = [f"{stem}.{fmt}"]
    elif kind == "image_sequence":
        if not isinstance(frame_count, int) \
                or isinstance(frame_count, bool) or not 1 <= frame_count <= 10**7:
            raise ValueError("frame_count must be an int in [1, 10^7]")
        plan["frame_count"] = frame_count
        plan["outputs"] = [sequence_filename(stem, 0, frame_count, fmt),
                           sequence_filename(stem, frame_count - 1,
                                             frame_count, fmt)]
    elif kind in ("audio_tracks", "stems"):
        if not track_ids:
            raise ValueError(f"{kind} requires track_ids")
        ids = [_id(t, "track_id") for t in track_ids]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate track_ids refused")
        if sample_rate_hz not in (44100, 48000, 96000):
            raise ValueError("sample_rate_hz must be 44100|48000|96000")
        if bit_depth not in (16, 24, 32):
            raise ValueError("bit_depth must be 16|24|32")
        plan.update(sample_rate_hz=sample_rate_hz, bit_depth=bit_depth,
                    track_ids=ids,
                    outputs=[f"{stem}_{t}.{fmt}" for t in ids])
    else:  # subtitles / xml / aaf / edl: single sidecar/interchange file
        ext = {"fcpxml": "fcpxml", "fcp7xml": "xml", "mlt": "mlt"}.get(fmt, fmt)
        plan["outputs"] = [f"{stem}.{ext}"]
    return plan
