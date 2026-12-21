"""Pure-logic video codec/format plans (agent 089, ids 775-783).

No rendering, no shell, no paths, no free-form codec strings: the caller
picks a closed feature id + direction + container/profile and gets a
validated plan a typed ``yourcut.format_*`` AI tool would hand to
FilmCraft (Craft), MLT, or a separate FFmpeg engine process.

Honesty encoded here (see docs/catalogue/agents/agent-89.json):
ProRes RAW / CineForm / MPEG-4 Part 2 are ``a_creer`` in Craft;
DNxHD/DNxHR/MPEG-2/WebM/VP8/VP9 are coded (decode and/or a preset)
but not proven end-to-end through a YourCut AI tool.

UI hints follow quantum-royal-glass-style (royal blue #1D4ED8 light /
#3B82F6 dark, glass surface, WCAG text) and motion-design-premium
(staggered entrances 8-16 ms steps, never linear, reduced-motion off).
"""
import math
import re

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

# feature_id -> closed descriptor
CODECS = {
    775: {"key": "prores_raw", "name": "ProRes RAW", "status": "a_creer",
          "import": "ffmpeg_separate_decode_only", "export": None,
          "containers": ("mov",), "profiles": ("raw", "raw_hq"),
          "alpha": False, "bit_depths": (12,), "chroma": ("444",)},
    776: {"key": "dnxhd", "name": "DNxHD", "status": "codee_non_prouvee",
          "import": "filmcraft_vc3_decoder", "export": "ffmpeg_separate",
          "containers": ("mov", "mxf"), "profiles": ("lb", "sq", "hq", "hqx"),
          "alpha": False, "bit_depths": (8, 10), "chroma": ("422",)},
    777: {"key": "dnxhr", "name": "DNxHR", "status": "codee_non_prouvee",
          "import": "filmcraft_vc3_decoder", "export": "filmcraft_format_dnxhr",
          "containers": ("mov", "mxf"),
          "profiles": ("lb", "sq", "hq", "hqx", "444"),
          "alpha": True, "bit_depths": (8, 10, 12), "chroma": ("422", "444")},
    778: {"key": "cineform", "name": "CineForm", "status": "a_creer",
          "import": "ffmpeg_separate_cfhd", "export": "ffmpeg_separate_cfhd",
          "containers": ("mov", "avi"), "profiles": ("low", "medium", "high", "filmscan"),
          "alpha": True, "bit_depths": (8, 10, 12), "chroma": ("422", "444")},
    779: {"key": "mpeg2", "name": "MPEG-2", "status": "codee_non_prouvee",
          "import": "filmcraft_mpeg2_decoder", "export": "ffmpeg_separate",
          "containers": ("mpg", "ts", "m2ts", "mxf", "vob"),
          "profiles": ("mp_ml", "422p_hl", "hp_hl"),
          "alpha": False, "bit_depths": (8,), "chroma": ("420", "422")},
    780: {"key": "mpeg4_part2", "name": "MPEG-4", "status": "a_creer",
          "import": "ffmpeg_separate", "export": "ffmpeg_separate",
          "containers": ("mp4", "avi", "mov"),
          "profiles": ("simple", "advanced_simple"),
          "alpha": False, "bit_depths": (8,), "chroma": ("420",)},
    781: {"key": "webm", "name": "WebM", "status": "codee_non_prouvee",
          "import": "filmcraft_mkv_webm_source", "export": "mlt_webm_vp9_preset",
          "containers": ("webm",), "profiles": ("vp8", "vp9", "av1"),
          "alpha": True, "bit_depths": (8, 10, 12), "chroma": ("420", "422", "444")},
    782: {"key": "vp8", "name": "VP8", "status": "codee_non_prouvee",
          "import": "filmcraft_vp8_decoder", "export": "ffmpeg_separate_libvpx",
          "containers": ("webm", "mkv"), "profiles": ("0",),
          "alpha": True, "bit_depths": (8,), "chroma": ("420",)},
    783: {"key": "vp9", "name": "VP9", "status": "codee_non_prouvee",
          "import": "filmcraft_vp9_decoder", "export": "mlt_libvpx_vp9",
          "containers": ("webm", "mkv", "mp4"),
          "profiles": ("0", "1", "2", "3"),
          "alpha": True, "bit_depths": (8, 10, 12), "chroma": ("420", "422", "444")},
}

# VP9 profile -> (bit_depths, chroma)
_VP9 = {"0": ((8,), ("420",)), "1": ((8,), ("420", "422", "444")),
        "2": ((10, 12), ("420",)), "3": ((10, 12), ("420", "422", "444"))}


def _safe_id(value, field):
    if not isinstance(value, str) or not _ID.match(value):
        raise ValueError(f"{field} must be a safe id (asset_id/project_id only)")
    return value


def badge_ui(index=0, theme="light", reduced_motion=False):
    """Quantum royal-glass badge + motion-premium stagger for a format row."""
    if theme not in ("light", "dark"):
        raise ValueError("theme must be light|dark")
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index <= 64:
        raise ValueError("index must be an integer 0..64")
    return {
        "accent": "#1D4ED8" if theme == "light" else "#3B82F6",
        "text": "#0F172A" if theme == "light" else "#F8FAFC",
        "glass": "rgba(255,255,255,0.52)" if theme == "light" else "rgba(15,23,42,0.48)",
        "backdrop_blur_px": 16,
        "radius_px": 14,
        # motion-design-premium: staggered, spring-like, never linear;
        # quantum-royal-glass: cut entirely under prefers-reduced-motion.
        "enter_delay_ms": 0 if reduced_motion else index * 12,
        "enter_easing": "none" if reduced_motion else "cubic-bezier(0.22,1,0.36,1)",
        "mascot": False,
    }


def plan_codec(feature_id, direction, container, profile=None, *,
               project_id="project", asset_id=None, width=None, height=None,
               fps=None, alpha=False, bit_depth=None, chroma=None,
               theme="light", reduced_motion=False, index=0):
    """Validate one import/export plan for ids 775-783. Raises ValueError."""
    if feature_id not in CODECS:
        raise ValueError(f"feature_id must be one of {sorted(CODECS)}")
    c = CODECS[feature_id]
    if direction not in ("import", "export"):
        raise ValueError("direction must be import|export")
    engine = c[direction]
    if engine is None:
        raise ValueError(
            f"{c['name']} {direction} is not available (decode-only / licensed); "
            "transcode to a master codec instead")
    if container not in c["containers"]:
        raise ValueError(f"{c['name']} container must be one of {c['containers']}")
    profile = profile if profile is not None else c["profiles"][0]
    if profile not in c["profiles"]:
        raise ValueError(f"{c['name']} profile must be one of {c['profiles']}")
    if not isinstance(alpha, bool):
        raise ValueError("alpha must be boolean")
    if alpha and not c["alpha"]:
        raise ValueError(f"{c['name']} does not carry alpha")
    if feature_id == 777 and alpha and profile != "444":
        raise ValueError("DNxHR alpha requires the 444 profile")
    if feature_id == 783 and alpha and profile != "0":
        raise ValueError("VP9 alpha requires profile 0")
    if feature_id == 781 and alpha and profile == "av1":
        raise ValueError("WebM alpha requires vp8/vp9 in this plan")

    bit_depths, chromas = c["bit_depths"], c["chroma"]
    if feature_id == 783:
        bit_depths, chromas = _VP9[profile]
    if feature_id == 781 and profile == "vp8":
        bit_depths, chromas = (8,), ("420",)
    bit_depth = bit_depth if bit_depth is not None else bit_depths[0]
    chroma = chroma if chroma is not None else chromas[0]
    if bit_depth not in bit_depths:
        raise ValueError(f"{c['name']} bit_depth must be one of {bit_depths}")
    if chroma not in chromas:
        raise ValueError(f"{c['name']} chroma must be one of {chromas}")
    if feature_id == 777 and profile == "444" and chroma != "444":
        raise ValueError("DNxHR 444 profile requires 444 chroma")
    if feature_id == 776 and (width, height) != (None, None):
        # DNxHD is HD-raster only; DNxHR (777) is the resolution-free one.
        if not (width and height and width <= 1920 and height <= 1080):
            raise ValueError("DNxHD is limited to HD rasters (<=1920x1080); use DNxHR")
    for field, v, hi in (("width", width, 16384), ("height", height, 16384)):
        if v is not None and (isinstance(v, bool) or not isinstance(v, int)
                              or not 16 <= v <= hi or v % 2):
            raise ValueError(f"{field} must be an even integer 16..{hi}")
    if fps is not None and (isinstance(fps, bool)
                            or not isinstance(fps, (int, float))
                            or not math.isfinite(fps) or not 1 <= fps <= 240):
        raise ValueError("fps must be a number 1..240")

    warnings = []
    if c["status"] == "a_creer":
        warnings.append("a_creer: no Craft support; separate FFmpeg engine only, "
                        "not proven in YourCut")
    elif c["status"] == "codee_non_prouvee":
        warnings.append("codee_non_prouvee: coded in Craft/preset, not proven "
                        "end-to-end via a YourCut AI tool")
    if feature_id == 780:
        warnings.append("MPEG-4 Part 2 only; H.264/MPEG-4 AVC is a different codec")
    if feature_id == 775:
        warnings.append("import is decode/transcode-to-proxy only; no RAW re-export")
    return {
        "feature_id": feature_id, "codec": c["key"], "name": c["name"],
        "status": c["status"], "direction": direction, "engine": engine,
        "container": container, "profile": profile, "alpha": alpha,
        "bit_depth": bit_depth, "chroma": chroma,
        "width": width, "height": height, "fps": fps,
        "project_id": _safe_id(project_id, "project_id"),
        "asset_id": _safe_id(asset_id, "asset_id") if asset_id else None,
        "approval": "write: approval of exact plan" if direction == "export"
                    else "read: probe by asset_id only",
        "no_free_shell": True, "warnings": warnings,
        "ui": badge_ui(index=index, theme=theme, reduced_motion=reduced_motion),
    }
