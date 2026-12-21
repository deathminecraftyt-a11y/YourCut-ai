"""Prototype pur « contrat export GIF/WebP animé IA » — simulation.

Contrat jugé avant tout encodage : une demande d'image animée (GIF ou
WebP animé) est validée contre des bornes fermées (dimensions, fps,
durée, images, pixels-images, estimation haute) et contre la source
déclarée (pas d'upscale, pas d'images inventées, pas au-delà de la
source). Si tout passe, un **aperçu** est produit : nombre d'images,
délai par image quantifié au format, boucle, estimation de taille en
intervalle (jamais un point), avertissements et étapes descriptives du
plan moteur. Sinon, refus **fail-closed** : raisons stables, aucun
aperçu, aucun plan partiel, aucune dégradation silencieuse.

Aucune E/S, aucun processus, aucune commande construite, aucun
encodage réel : les étapes du plan sont du texte descriptif pour le
moteur séparé futur (palette 2 passes GIF, etc.), pas des arguments.
L'estimation est une heuristique de simulation non mesurée.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

FORMATS = ("gif", "webp")
DITHERS = ("none", "bayer", "floyd_steinberg", "sierra")

# Bornes par format (politique de simulation ; GIF = caps matrice 1320
# id 835 : 960 px / 30 fps / 30 s ; WebP plus large mais borné aussi).
_LIMITS = {
    "gif": {"max_dim": 960, "max_fps": 30.0, "max_duration_s": 30.0,
            "max_frames": 900},
    "webp": {"max_dim": 1280, "max_fps": 60.0, "max_duration_s": 60.0,
             "max_frames": 1800},
}
MIN_DIM = 16
MIN_FPS = 1.0
MIN_DURATION_S = 0.1
MAX_ASPECT = 4.0               # largeur/hauteur dans [1/4, 4]
MAX_PIXEL_FRAMES = 250_000_000  # borne combinée taille x durée x fps
MAX_LOOP_COUNT = 100           # 0 = boucle infinie
MAX_ESTIMATE_BYTES = 50_000_000  # borne haute d'estimation, dure
MIN_MAX_BYTES = 10_000

_KEYS = frozenset({
    "format", "output_label", "width", "height", "fps", "start_s",
    "duration_s", "loop_count", "alpha", "palette_colors", "dither",
    "quality", "lossless", "max_bytes", "source",
})
_SOURCE_KEYS = frozenset({"width", "height", "fps", "duration_s"})
# Chemins/commandes/audio libres : refusés comme toute clé inconnue.
_FORBIDDEN_KEYS = frozenset({
    "path", "output_path", "command", "ffmpeg_args", "filter",
    "filter_complex", "url", "audio_codec", "audio_bitrate_kbps",
})
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")  # 1..64, pas un chemin

# Presets fermés proposables à une IA (copies défensives via list_presets).
_PRESETS = {
    "gif-apercu-480": {"format": "gif", "width": 480, "height": 270,
                       "fps": 15, "palette_colors": 128,
                       "dither": "bayer", "loop_count": 0},
    "gif-720": {"format": "gif", "width": 720, "height": 405, "fps": 20,
                "palette_colors": 256, "dither": "floyd_steinberg",
                "loop_count": 0},
    "webp-sticker-512": {"format": "webp", "width": 512, "height": 512,
                         "fps": 24, "quality": 80, "lossless": False,
                         "loop_count": 0},
    "webp-720": {"format": "webp", "width": 1280, "height": 720,
                 "fps": 30, "quality": 75, "lossless": False,
                 "loop_count": 0},
}


@dataclass(frozen=True)
class AnimatedPreview:
    format: str
    extension: str              # ".gif" / ".webp"
    output_label: str
    width: int
    height: int
    fps_requested: float
    frame_delay: int            # GIF : centisecondes ; WebP : millisecondes
    frame_delay_unit: str       # "cs" / "ms"
    effective_fps: float        # après quantification du délai au format
    start_s: float
    duration_s: float
    frame_count: int
    loop_count: int             # 0 = infini
    infinite_loop: bool
    alpha: bool
    estimated_bytes: tuple      # (bas, haut), jamais un point
    pixel_frames: int
    warnings: tuple
    plan_steps: tuple           # descriptif moteur, aucune commande


@dataclass(frozen=True)
class AnimatedExportResult:
    ok: bool
    reasons: tuple              # codes stables, vide si ok
    preview: AnimatedPreview | None  # None si refus (fail-closed)


def list_presets() -> dict:
    """Presets fermés (copie défensive : muter le retour ne change rien)."""
    return {name: dict(spec) for name, spec in _PRESETS.items()}


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value) -> bool:
    return (isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value))


def _estimate(fmt, width, height, frames, alpha, palette_colors,
              quality, lossless):
    """Intervalle heuristique non mesuré, en octets (bas, haut)."""
    pixel_frames = width * height * frames
    if fmt == "gif":
        color_factor = math.log2(palette_colors) / 8.0  # 2..256 -> .125..1
        low_bpp, high_bpp = 0.04 * color_factor, 0.40 * color_factor
        overhead = (32, 128)     # par image
        header = 1024
        alpha_factor = 1.05 if alpha else 1.0
    elif lossless:
        low_bpp, high_bpp = 0.25, 1.20
        overhead, header = (64, 256), 2048
        alpha_factor = 1.15 if alpha else 1.0
    else:
        q_factor = 0.3 + 0.7 * quality / 100.0
        low_bpp, high_bpp = 0.015 * q_factor, 0.18 * q_factor
        overhead, header = (64, 256), 2048
        alpha_factor = 1.15 if alpha else 1.0
    low = header + frames * overhead[0] + pixel_frames * low_bpp * alpha_factor
    high = header + frames * overhead[1] + pixel_frames * high_bpp * alpha_factor
    return int(math.floor(low)), int(math.ceil(high))


def plan_animated_export(request) -> AnimatedExportResult:
    """Juge une demande d'export animé ; aperçu si ok, refus sinon.

    Ne lève jamais sur entrée hostile : tout refus est typé par codes.
    """
    reasons = []

    def refuse(code):
        if code not in reasons:
            reasons.append(code)

    if not isinstance(request, dict):
        return AnimatedExportResult(False, ("request_not_object",), None)
    for key in request:
        if not isinstance(key, str):
            refuse("key_not_string")
        elif key in _FORBIDDEN_KEYS:
            refuse(f"forbidden_key:{key}")
        elif key not in _KEYS:
            refuse(f"unknown_key:{key}")
    for key in sorted(_KEYS - set(request)):
        refuse(f"missing_key:{key}")
    if reasons:
        return AnimatedExportResult(False, tuple(reasons), None)

    fmt = request["format"]
    if fmt not in FORMATS:
        refuse("format_not_closed")
    label = request["output_label"]
    if not isinstance(label, str) or not _SLUG_RE.match(label):
        refuse("output_label_not_slug")

    width, height = request["width"], request["height"]
    for name, value in (("width", width), ("height", height)):
        if not _is_int(value):
            refuse(f"{name}_not_int")
        elif value < MIN_DIM:
            refuse(f"{name}_below_min")
    fps, start_s = request["fps"], request["start_s"]
    duration_s = request["duration_s"]
    if not _is_number(fps) or fps < MIN_FPS:
        refuse("fps_out_of_bounds")
    if not _is_number(start_s) or start_s < 0:
        refuse("start_s_out_of_bounds")
    if not _is_number(duration_s) or duration_s < MIN_DURATION_S:
        refuse("duration_s_out_of_bounds")
    loop_count = request["loop_count"]
    if not _is_int(loop_count) or not 0 <= loop_count <= MAX_LOOP_COUNT:
        refuse("loop_count_out_of_bounds")
    alpha = request["alpha"]
    if not isinstance(alpha, bool):
        refuse("alpha_not_bool")
    max_bytes = request["max_bytes"]
    if max_bytes is not None and (
            not _is_int(max_bytes)
            or not MIN_MAX_BYTES <= max_bytes <= MAX_ESTIMATE_BYTES):
        refuse("max_bytes_out_of_bounds")

    # Champs spécifiques au format : requis dans le sien, None sinon.
    palette, dither = request["palette_colors"], request["dither"]
    quality, lossless = request["quality"], request["lossless"]
    if fmt == "gif":
        if not _is_int(palette) or not 2 <= palette <= 256:
            refuse("palette_colors_out_of_bounds")
        if dither not in DITHERS:
            refuse("dither_not_closed")
        if quality is not None:
            refuse("field_not_applicable:quality")
        if lossless is not None:
            refuse("field_not_applicable:lossless")
    elif fmt == "webp":
        if not _is_int(quality) or not 0 <= quality <= 100:
            refuse("quality_out_of_bounds")
        if not isinstance(lossless, bool):
            refuse("lossless_not_bool")
        if palette is not None:
            refuse("field_not_applicable:palette_colors")
        if dither is not None:
            refuse("field_not_applicable:dither")

    # Source déclarée : fermée, bornée, jamais un chemin.
    source = request["source"]
    src = {}
    if not isinstance(source, dict):
        refuse("source_not_object")
    else:
        for key in source:
            if key not in _SOURCE_KEYS:
                refuse(f"source_unknown_key:{key}")
        for key in sorted(_SOURCE_KEYS - set(source)):
            refuse(f"source_missing_key:{key}")
        if _is_int(source.get("width")) and source["width"] >= MIN_DIM:
            src["width"] = source["width"]
        else:
            refuse("source_width_out_of_bounds")
        if _is_int(source.get("height")) and source["height"] >= MIN_DIM:
            src["height"] = source["height"]
        else:
            refuse("source_height_out_of_bounds")
        if _is_number(source.get("fps")) and source["fps"] >= MIN_FPS:
            src["fps"] = float(source["fps"])
        else:
            refuse("source_fps_out_of_bounds")
        if _is_number(source.get("duration_s")) and source["duration_s"] > 0:
            src["duration_s"] = float(source["duration_s"])
        else:
            refuse("source_duration_s_out_of_bounds")

    if reasons:
        return AnimatedExportResult(False, tuple(reasons), None)

    # Bornes du format + cohérence avec la source (fail-closed).
    limits = _LIMITS[fmt]
    if width > limits["max_dim"]:
        refuse("width_above_format_cap")
    if height > limits["max_dim"]:
        refuse("height_above_format_cap")
    if fps > limits["max_fps"]:
        refuse("fps_above_format_cap")
    if duration_s > limits["max_duration_s"]:
        refuse("duration_above_format_cap")
    aspect = width / height
    if aspect > MAX_ASPECT or aspect < 1.0 / MAX_ASPECT:
        refuse("aspect_ratio_out_of_bounds")
    if width > src["width"] or height > src["height"]:
        refuse("upscale_refused")
    if fps > src["fps"]:
        refuse("fps_above_source")
    if start_s + duration_s > src["duration_s"]:
        refuse("range_beyond_source")

    frame_count = math.ceil(duration_s * fps)
    if frame_count > limits["max_frames"]:
        refuse("frame_count_above_cap")
    pixel_frames = width * height * frame_count
    if pixel_frames > MAX_PIXEL_FRAMES:
        refuse("pixel_frames_above_cap")
    if reasons:
        return AnimatedExportResult(False, tuple(reasons), None)

    estimate = _estimate(fmt, width, height, frame_count, alpha,
                         palette, quality, lossless)
    if estimate[1] > MAX_ESTIMATE_BYTES:
        refuse("estimate_above_hard_cap")
    if max_bytes is not None and estimate[1] > max_bytes:
        refuse("estimate_exceeds_max_bytes")
    if reasons:
        return AnimatedExportResult(False, tuple(reasons), None)

    # Délai par image quantifié au format (GIF : centisecondes, min 2 cs
    # avant clamp navigateur ; WebP : millisecondes, min 1 ms).
    if fmt == "gif":
        delay, unit = max(2, round(100.0 / fps)), "cs"
        effective_fps = 100.0 / delay
    else:
        delay, unit = max(1, round(1000.0 / fps)), "ms"
        effective_fps = 1000.0 / delay

    warnings = []
    if loop_count == 0:
        warnings.append("infinite_loop")
    if abs(effective_fps - fps) / fps > 0.01:
        warnings.append("fps_quantized_by_frame_delay")
    if fmt == "gif" and alpha:
        warnings.append("gif_alpha_is_1bit")
    if fmt == "webp" and lossless:
        warnings.append("webp_lossless_large_estimate")
    if estimate[1] > 10_000_000:
        warnings.append("estimate_high_above_10mb")

    if fmt == "gif":
        steps = ("extraire les images de la plage source",
                 "palette globale 2 passes (moteur séparé)",
                 f"quantifier {palette} couleurs, dither {dither}",
                 "assembler boucle et délais centisecondes",
                 "QA: relire images/délais/boucle, taille réelle vs aperçu")
    else:
        mode = "sans perte" if lossless else f"qualité {quality}"
        steps = ("extraire les images de la plage source",
                 f"encoder WebP animé {mode} (moteur séparé)",
                 "assembler boucle et délais millisecondes",
                 "QA: relire images/délais/boucle, taille réelle vs aperçu")

    preview = AnimatedPreview(
        format=fmt, extension=f".{fmt}", output_label=label,
        width=width, height=height, fps_requested=float(fps),
        frame_delay=delay, frame_delay_unit=unit,
        effective_fps=round(effective_fps, 3),
        start_s=float(start_s), duration_s=float(duration_s),
        frame_count=frame_count, loop_count=loop_count,
        infinite_loop=loop_count == 0, alpha=alpha,
        estimated_bytes=estimate, pixel_frames=pixel_frames,
        warnings=tuple(warnings), plan_steps=steps)
    return AnimatedExportResult(True, (), preview)
