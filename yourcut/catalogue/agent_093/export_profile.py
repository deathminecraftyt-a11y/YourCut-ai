"""Agent 93 (810-818) : validation pure d'un profil d'export résolution/FPS.

Aucun rendu, aucun shell, aucun chemin libre : produit le plan typé destiné à
``yourcut.render_create`` (schéma MCP existant : width/height 16..16384,
fps_num/fps_den 1..1000, moteur non branché à ce jour).

Angle video-sound-design : à 48 kHz, les FPS standard donnent un nombre
entier d'échantillons audio par image (sync exacte) ; un FPS personnalisé
non diviseur crée une dérive d'arrondi à signaler, jamais à masquer.
Critic-loop : booléens rejetés (sous-classe d'int), clés inconnues rejetées,
dimensions impaires rejetées pour les codecs 4:2:0, charge relative chiffrée
plutôt qu'une promesse de débit/qualité.
"""
from __future__ import annotations

from fractions import Fraction
from math import gcd

__all__ = ["RESOLUTION_PRESETS", "STANDARD_FPS", "validate_resolution",
           "validate_fps", "validate_export_profile"]

RESOLUTION_PRESETS = {
    "720p": (1280, 720), "1080p": (1920, 1080), "1440p": (2560, 1440),
    "4k": (3840, 2160), "5k": (5120, 2880), "6k": (6144, 3456),
    "8k": (7680, 4320),
}
STANDARD_FPS = (24, 25, 30, 50, 60, 120)
BROADCAST_FPS = {Fraction(24000, 1001): "23.976", Fraction(30000, 1001): "29.97",
                 Fraction(60000, 1001): "59.94", Fraction(120000, 1001): "119.88"}
CODECS_420 = {"h264", "h265"}          # dimensions paires requises
CODECS = CODECS_420 | {"prores_422_hq", "vp9", "av1"}
AUDIO_SAMPLE_RATE = 48000
MAX_SIDE, MIN_SIDE = 16384, 16         # bornes du schéma render_create
MAX_FPS = Fraction(240)


def _int(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise ValueError(f"{name}: entier {lo}..{hi} requis, reçu {value!r}")
    return value


def validate_resolution(width, height, codec="h264"):
    if codec not in CODECS:
        raise ValueError(f"codec inconnu: {codec!r}")
    width = _int("width", width, MIN_SIDE, MAX_SIDE)
    height = _int("height", height, MIN_SIDE, MAX_SIDE)
    if codec in CODECS_420 and (width % 2 or height % 2):
        raise ValueError(f"{codec} 4:2:0 exige des dimensions paires, "
                         f"reçu {width}x{height}")
    g = gcd(width, height)
    preset = next((k for k, v in RESOLUTION_PRESETS.items()
                   if v == (width, height)), None)
    warnings = []
    if width * height > 7680 * 4320:
        warnings.append("au-delà de 8K : aucun preset ni preuve moteur")
    return {"width": width, "height": height, "preset": preset,
            "custom": preset is None, "megapixels": round(width * height / 1e6, 3),
            "aspect": f"{width // g}:{height // g}", "warnings": warnings}


def validate_fps(num, den=1):
    num = _int("fps_num", num, 1, 100000)
    den = _int("fps_den", den, 1, 100000)
    fps = Fraction(num, den)
    if fps > MAX_FPS:
        raise ValueError(f"fps {float(fps):.3f} > {float(MAX_FPS):.0f} non supporté")
    kind = ("standard" if fps.denominator == 1 and fps.numerator in STANDARD_FPS
            else "broadcast" if fps in BROADCAST_FPS else "custom")
    samples = Fraction(AUDIO_SAMPLE_RATE) / fps
    warnings = []
    if fps.numerator > 1000 or fps.denominator > 1000:
        # Limite réelle trouvée en test : render_create plafonne à 1000,
        # donc 24000/1001 (23.976) y est inexprimable aujourd'hui.
        warnings.append("inexprimable dans render_create actuel "
                        "(fps_num/fps_den max 1000) : relever le plafond")
    if samples.denominator != 1:
        warnings.append(
            f"{float(samples):.2f} échantillons audio/image à 48 kHz : "
            "sync non entière, dérive d'arrondi à compenser au mixage")
    return {"fps_num": fps.numerator, "fps_den": fps.denominator,
            "fps": round(float(fps), 3), "kind": kind,
            "frame_duration_ms": round(1000 / float(fps), 3),
            "audio_samples_per_frame_48k": (samples.numerator
                                            if samples.denominator == 1
                                            else round(float(samples), 2)),
            "audio_sync_exact": samples.denominator == 1,
            "warnings": warnings}


def validate_export_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError("profil: objet requis")
    unknown = set(profile) - {"preset", "width", "height", "fps_num",
                              "fps_den", "codec"}
    if unknown:
        raise ValueError(f"clés inconnues rejetées: {sorted(unknown)}")
    codec = profile.get("codec", "h264")
    if "preset" in profile:
        if "width" in profile or "height" in profile:
            raise ValueError("preset et dimensions personnalisées exclusifs")
        if profile["preset"] not in RESOLUTION_PRESETS:
            raise ValueError(f"preset inconnu: {profile['preset']!r} "
                             f"(choix: {sorted(RESOLUTION_PRESETS)})")
        width, height = RESOLUTION_PRESETS[profile["preset"]]
    elif "width" in profile and "height" in profile:
        width, height = profile["width"], profile["height"]
    else:
        raise ValueError("preset ou width+height requis")
    res = validate_resolution(width, height, codec)
    fps = validate_fps(profile.get("fps_num", 30), profile.get("fps_den", 1))
    # Charge relative honnête vs 1080p30 (pas une promesse de débit).
    load = (width * height * float(Fraction(fps["fps_num"], fps["fps_den"]))
            ) / (1920 * 1080 * 30)
    warnings = res.pop("warnings") + fps.pop("warnings")
    if load >= 16:
        warnings.append(f"charge ~{load:.0f}x un export 1080p30 : "
                        "temps de rendu et stockage à prévoir")
    return {"tool": "yourcut.render_create", "codec": codec,
            "resolution": res, "fps": fps,
            "relative_load_vs_1080p30": round(load, 2),
            "warnings": warnings,
            "render_params": {"width": width, "height": height,
                              "fps_num": fps["fps_num"],
                              "fps_den": fps["fps_den"]}}
