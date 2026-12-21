"""Pure-logic export plan validation (agent 097, ids 845-853).

No rendering, no shell, no paths: projects/media are referenced by id only.
The validated plan is what typed yourcut.export_* / yourcut.render_* AI tools
would hand to yourcut/export presets + yourcut/engines/ffmpeg (closed preset
catalogues today; custom profiles 848 and consolidated media 846 do not exist
in the engine yet, this module only validates their plan shape).
"""
import math
import re
from fractions import Fraction

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

# 847 - mirrors yourcut/export/presets.py (7) + engines/ffmpeg/presets.py ids.
PRESET_IDS = (
    "yourcut-youtube-1080p", "yourcut-youtube-4k", "yourcut-shorts",
    "yourcut-tiktok", "yourcut-reels", "yourcut-master-prores",
    "yourcut-apercu-rapide", "shorts-1080x1920", "youtube-1080p",
    "youtube-4k", "av1-libre", "hevc-1080p", "hevc-4k",
    "hevc-shorts-1080x1920", "av1-shorts-1080x1920", "av1-4k",
    "proxy-540p", "audio-wav",
)
# 849/850 - codec -> containers it may legally be muxed into here.
CODEC_CONTAINERS = {
    "h264": ("mp4", "mov", "mkv"),
    "hevc": ("mp4", "mov", "mkv"),
    "av1": ("mp4", "mkv", "webm"),
    "prores_422_hq": ("mov",),
    "vp9": ("webm", "mkv"),
    "none": ("wav", "mp3", "m4a"),  # audio-only export
}
AUDIO_CODECS = {"aac": ("mp4", "mov", "mkv", "m4a"), "libopus": ("mkv", "webm"),
                "pcm_s16le": ("wav", "mov", "mkv"), "pcm_s24le": ("wav", "mov")}
FPS_ALLOWED = (Fraction(24000, 1001), Fraction(24), Fraction(25),
               Fraction(30000, 1001), Fraction(30), Fraction(50),
               Fraction(60000, 1001), Fraction(60), Fraction(120))


def _id(value, field):
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} must be a safe id (id only, no path)")
    return value


def _num(value, field, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    v = float(value)
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{field} out of range [{lo}, {hi}]")
    return v


def validate_preset(preset_id):
    """847 - predefined profile: closed catalogue, unknown id refused."""
    if preset_id not in PRESET_IDS:
        raise ValueError(f"unknown preset {preset_id!r} (closed catalogue)")
    return {"preset_id": preset_id, "custom": False}


def validate_custom_profile(profile):
    """848-853 - custom profile: codec/container/resolution/fps/bitrate."""
    if not isinstance(profile, dict):
        raise ValueError("profile must be an object")
    unknown = set(profile) - {"profile_id", "video_codec", "audio_codec",
                              "container", "width", "height", "fps_num",
                              "fps_den", "video_bitrate_mbps",
                              "audio_bitrate_kbps"}
    if unknown:
        raise ValueError(f"unknown profile fields: {sorted(unknown)}")
    codec, container = profile.get("video_codec"), profile.get("container")
    if codec not in CODEC_CONTAINERS:
        raise ValueError(f"video_codec must be one of {sorted(CODEC_CONTAINERS)}")
    if container not in CODEC_CONTAINERS[codec]:
        raise ValueError(f"container {container!r} incompatible with {codec} "
                         f"(allowed {CODEC_CONTAINERS[codec]})")
    audio = profile.get("audio_codec", "aac" if codec != "none" else "pcm_s16le")
    if audio not in AUDIO_CODECS or container not in AUDIO_CODECS[audio]:
        raise ValueError(f"audio_codec {audio!r} incompatible with {container}")
    out = {"profile_id": _id(profile.get("profile_id"), "profile_id"),
           "custom": True, "video_codec": codec, "audio_codec": audio,
           "container": container}
    if codec == "none":
        if any(k in profile for k in ("width", "height", "fps_num")):
            raise ValueError("audio-only profile takes no video geometry")
        out.update(width=None, height=None, fps=None, video_bitrate_mbps=None)
    else:
        w, h = profile.get("width"), profile.get("height")
        for name, v in (("width", w), ("height", h)):
            if isinstance(v, bool) or not isinstance(v, int) or not 16 <= v <= 16384:
                raise ValueError(f"{name} must be an int in [16, 16384]")
            if codec in ("h264", "hevc", "av1", "vp9") and v % 2:
                raise ValueError(f"{name} must be even for {codec} (4:2:0)")
        fps = Fraction(int(profile.get("fps_num", 30)),
                       int(profile.get("fps_den", 1)))
        if fps not in FPS_ALLOWED:
            raise ValueError(f"fps {float(fps):.3f} not in allowed set")
        # ProRes is intra-only: bitrate is derived, never user-set.
        if codec == "prores_422_hq":
            if profile.get("video_bitrate_mbps") is not None:
                raise ValueError("prores_422_hq bitrate is derived, not settable")
            vbr = None
        else:
            vbr = _num(profile.get("video_bitrate_mbps"), "video_bitrate_mbps",
                       0.1, 400.0)
        out.update(width=w, height=h, fps=[fps.numerator, fps.denominator],
                   video_bitrate_mbps=vbr)
    abr = profile.get("audio_bitrate_kbps")
    if audio.startswith("pcm_"):
        if abr is not None:
            raise ValueError("PCM audio bitrate is derived, not settable")
    else:
        abr = int(_num(abr, "audio_bitrate_kbps", 32, 512))
    out["audio_bitrate_kbps"] = abr
    return out


def estimate_size_mb(profile, duration_s):
    """853 - size estimate from bitrates; None when bitrate is derived."""
    d = _num(duration_s, "duration_s", 0.01, 86400)
    if profile.get("video_bitrate_mbps") is None and profile.get("video_codec") != "none":
        return None
    mbps = (profile.get("video_bitrate_mbps") or 0) + \
        (profile.get("audio_bitrate_kbps") or 0) / 1000.0
    return round(mbps * d / 8.0, 3)


def validate_project_export(plan):
    """845 - full project export: manifest of ids, deduped, no paths."""
    if not isinstance(plan, dict):
        raise ValueError("plan must be an object")
    unknown = set(plan) - {"project_id", "include_media", "include_history",
                           "include_previews", "asset_ids", "format"}
    if unknown:
        raise ValueError(f"unknown export fields: {sorted(unknown)}")
    fmt = plan.get("format", "bundle")
    if fmt not in ("bundle", "otio", "edl", "fcpxml"):
        raise ValueError("format must be bundle|otio|edl|fcpxml")
    assets = plan.get("asset_ids", [])
    if not isinstance(assets, list) or len(assets) > 10000:
        raise ValueError("asset_ids must be a list of at most 10000 ids")
    ids = [_id(a, "asset_id") for a in assets]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate asset_ids in export manifest")
    include_media = bool(plan.get("include_media", True))
    if fmt != "bundle" and include_media:
        raise ValueError("interchange formats reference media, they do not embed it")
    return {"project_id": _id(plan.get("project_id"), "project_id"),
            "format": fmt, "include_media": include_media,
            "include_history": bool(plan.get("include_history", False)),
            "include_previews": bool(plan.get("include_previews", False)),
            "asset_ids": ids, "asset_count": len(ids)}


def validate_consolidated_media(plan):
    """846 - consolidated media: used ranges + handles, overlaps merged."""
    if not isinstance(plan, dict) or not isinstance(plan.get("clips"), list) \
            or not plan["clips"]:
        raise ValueError("clips must be a non-empty list")
    handles = _num(plan.get("handles_s", 1.0), "handles_s", 0, 60)
    by_asset = {}
    for clip in plan["clips"]:
        if not isinstance(clip, dict) or set(clip) - {"asset_id", "in_s", "out_s"}:
            raise ValueError("clip must be {asset_id, in_s, out_s}")
        a = _id(clip.get("asset_id"), "asset_id")
        lo = max(0.0, _num(clip.get("in_s"), "in_s", 0, 86400) - handles)
        hi = _num(clip.get("out_s"), "out_s", 0, 86400) + handles
        if hi <= lo:
            raise ValueError("out_s must exceed in_s")
        by_asset.setdefault(a, []).append((lo, hi))
    segments = []
    for asset_id in sorted(by_asset):
        merged = []
        for lo, hi in sorted(by_asset[asset_id]):
            if merged and lo <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
            else:
                merged.append((lo, hi))
        segments += [{"asset_id": asset_id, "in_s": round(lo, 3),
                      "out_s": round(hi, 3)} for lo, hi in merged]
    return {"handles_s": handles, "segments": segments,
            "segment_count": len(segments),
            "total_media_s": round(sum(s["out_s"] - s["in_s"] for s in segments), 3)}


def validate_export_plan(plan):
    """845-853 - preset XOR custom profile, plus optional project/media."""
    if not isinstance(plan, dict):
        raise ValueError("plan must be an object")
    has_preset, has_custom = "preset_id" in plan, "custom_profile" in plan
    if has_preset == has_custom:
        raise ValueError("exactly one of preset_id / custom_profile required")
    profile = validate_preset(plan["preset_id"]) if has_preset \
        else validate_custom_profile(plan["custom_profile"])
    out = {"profile": profile}
    if "duration_s" in plan and not has_preset:
        out["estimated_size_mb"] = estimate_size_mb(profile, plan["duration_s"])
    if "project_export" in plan:
        out["project_export"] = validate_project_export(plan["project_export"])
    if "consolidated_media" in plan:
        out["consolidated_media"] = validate_consolidated_media(
            plan["consolidated_media"])
    return out
