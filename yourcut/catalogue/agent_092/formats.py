"""Agent 092 catalogue (ids 801-809): formats, resolutions, captions scale.

Pure logic only: no shell, no path, no encode. Skills applied:
- captions: separate clip, same size/fps/frame count as the film, font
  3.2% of frame height, capitals centred at 71.5% height, max width 68%,
  Shorts safe zone (right 16%, bottom 25%, top 8%) checked at 1.06 pop.
- evidence-based-completion: a preset in a catalogue is not proof; an
  export is only "proven" with a probe matching expected dims/codecs.
"""
from __future__ import annotations

# 16:9 delivery resolutions. 6K = 6144x3456 (other 6K rasters exist;
# the label alone is ambiguous, hence explicit dims everywhere).
RESOLUTIONS = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "1440p": (2560, 1440),
    "4k": (3840, 2160),
    "5k": (5120, 2880),
    "6k": (6144, 3456),
}
# Presets actually present in the repo at audit time (2026-12-21):
# yourcut/engines/ffmpeg/presets.py + yourcut/export/presets.py.
# 720p exists only as a Blender title resolution, not an export preset.
EXISTING_EXPORT_PRESETS = {
    "1080p": ("youtube-1080p", "hevc-1080p", "yourcut-youtube-1080p"),
    "4k": ("youtube-4k", "hevc-4k", "av1-4k", "yourcut-youtube-4k"),
}
MLT_PROFILE_MAX = (7680, 4320)  # yourcut/engines/mlt/interchange.py cap
RENDER_SCHEMA_MAX = 16384        # yourcut.render_create width/height max


def _norm(label: str) -> str:
    key = str(label).strip().lower().replace(" ", "")
    if key not in RESOLUTIONS:
        raise ValueError(f"unknown resolution label: {label!r}")
    return key


def caption_geometry(width: int, height: int) -> dict:
    """Captions-skill geometry scaled to any delivery raster."""
    if width <= 0 or height <= 0:
        raise ValueError("positive dimensions required")
    font_px = round(0.032 * height)
    return {
        "separate_clip": True, "burned_in": False,
        "same_size_fps_frames_as_film": True,
        "font_px": font_px,
        "y_centre_px": round(0.715 * height),
        "max_width_px": round(0.68 * width),
        # Ink top/bottom at the 1.06 pop peak, vs Shorts safe zone.
        "ink_top_frac": round(0.715 - 0.016 * 1.06, 4),
        "ink_bottom_frac": round(0.715 + 0.016 * 1.06, 4),
        "safe_zone_ok": (0.715 + 0.016 * 1.06) < 0.75
                        and (0.715 - 0.016 * 1.06) > 0.08
                        and 0.68 < 0.84,
    }


def export_plan(label: str, *, source_width: int, source_height: int,
                fps: float = 30.0) -> dict:
    key = _norm(label)
    width, height = RESOLUTIONS[key]
    if source_width <= 0 or source_height <= 0 or fps <= 0:
        raise ValueError("positive source dimensions and fps required")
    presets = EXISTING_EXPORT_PRESETS.get(key, ())
    return {
        "label": key, "width": width, "height": height, "fps": fps,
        "even_dimensions": width % 2 == 0 and height % 2 == 0,
        "upscale": width > source_width or height > source_height,
        "upscale_factor": round(max(width / source_width,
                                     height / source_height), 3),
        "existing_presets": list(presets),
        # Preset coded != export proven: render_create is not wired.
        "status": "codee_non_prouvee" if presets else "a_creer",
        "caption": caption_geometry(width, height),
        "proof_required": ["ffprobe_width", "ffprobe_height",
                           "ffprobe_video_codec", "ffprobe_audio_codec",
                           "frame_count", "sha256"],
    }


def import_assessment(width: int, height: int) -> dict:
    """High-resolution import (803): tier, proxy advice, hard caps."""
    if width <= 0 or height <= 0:
        raise ValueError("positive dimensions required")
    megapixels = round(width * height / 1e6, 2)
    tier = ("6k+" if width >= 6144 else "5k" if width >= 5120 else
            "4k" if width >= 3840 else "1440p" if width >= 2560 else
            "1080p" if width >= 1920 else "sd_hd")
    return {
        "width": width, "height": height, "megapixels": megapixels,
        "tier": tier,
        "proxy_recommended": width >= 3840,
        "exceeds_mlt_profile_cap": (width > MLT_PROFILE_MAX[0]
                                    or height > MLT_PROFILE_MAX[1]),
        "exceeds_render_schema": (width > RENDER_SCHEMA_MAX
                                  or height > RENDER_SCHEMA_MAX),
    }


def audio_format_plan(codec: str, *, channels: int = 2,
                      licence_acknowledged: bool = False,
                      engine_available: bool = False) -> dict:
    """E-AC-3 (801) vs Dolby Atmos (802): decode/encode/licence gates."""
    name = (str(codec).strip().lower().replace("-", "")
            .replace("_", "").replace(" ", ""))
    if channels <= 0:
        raise ValueError("positive channel count required")
    if name == "eac3":
        # FilmCraft decoder coded (AC3_DECODER=True); no YourCut preset
        # wires an E-AC-3 encoder, so encode stays unproven.
        return {"codec": "e-ac-3", "decode": "codee_non_prouvee",
                "encode": "a_creer_preset", "channels": channels,
                "status": "codee_non_prouvee",
                "proof_required": ["ffprobe_audio_codec=eac3",
                                   "channel_layout", "decode_roundtrip"]}
    if name in ("dolbyatmos", "atmos"):
        blocked = not (licence_acknowledged and engine_available)
        return {"codec": "dolby-atmos", "channels": channels,
                "channel_format_hint": "Atmos714" if channels == 12 else None,
                "status": "materiel_cloud_licence" if blocked else "a_creer",
                "blocked_reason": ("licence Dolby + moteur Atmos absents"
                                   if blocked else None),
                "proof_required": ["licence", "atmos_master_probe",
                                   "renderer_downmix_check"]}
    raise ValueError(f"unknown audio codec: {codec!r}")


def evidence_gate(probe: dict | None, *, label: str,
                  video_codec: str | None = None,
                  audio_codec: str | None = None) -> dict:
    """Evidence-based completion: no matching probe -> not proven."""
    width, height = RESOLUTIONS[_norm(label)]
    if not isinstance(probe, dict) or not probe:
        return {"proven": False, "missing": ["probe"],
                "status": "codee_non_prouvee"}
    missing = []
    if probe.get("width") != width:
        missing.append("width")
    if probe.get("height") != height:
        missing.append("height")
    if video_codec and probe.get("video_codec") != video_codec:
        missing.append("video_codec")
    if audio_codec and probe.get("audio_codec") != audio_codec:
        missing.append("audio_codec")
    if not probe.get("sha256"):
        missing.append("sha256")
    return {"proven": not missing, "missing": missing,
            "status": "disponible_prouvee_ia" if not missing
                      else "codee_non_prouvee"}
