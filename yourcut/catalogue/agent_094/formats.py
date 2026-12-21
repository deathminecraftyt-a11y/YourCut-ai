"""Logique pure agent 94 — ratios, VFR/CFR, timecode (features 819-827).

Aucune I/O, aucun moteur. Sert de spécification testée à brancher sur
yourcut.project_create / render_create (width/height 16..16384 dans
yourcut/mcp/server.py) et sur le probe (avg_frame_rate seul aujourd'hui).

Cause racine (root-cause-debugger) des écarts constatés :
- VFR indétectable : previews.py/qa/analyze.py ne lisent que
  avg_frame_rate, jamais r_frame_rate ni les deltas PTS ; un flux VFR
  et un flux CFR de même moyenne sont donc indiscernables.
- Timecode qui dérive à 29,97 : export/interchange.py::_timecode
  arrondit fps (round(float(fps))) et émet "FCM: NON-DROP FRAME" ;
  à 30000/1001 l'erreur atteint ~3,6 s/heure. Le drop-frame ci-dessous
  est la correction de référence, non encore branchée.
Motion (motion-design-premium) : zones sûres connues seulement pour
16:9/9:16/1:1 (yourcut/templates/README.md) ; padding 7-9 % et texte
secondaire >= 40 px en 1080p, mis à l'échelle par la hauteur.
"""
from fractions import Fraction
from math import gcd

MIN_DIM, MAX_DIM = 16, 16384  # bornes du schéma MCP existant

PRESETS = {  # ratio -> dimensions canoniques paires, ratio exact
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "21:9": (2520, 1080),
}
SAFE_ZONE_KNOWN = {"16:9", "9:16", "1:1"}  # templates/README.md


def _check_dim(v, name):
    if not isinstance(v, int) or isinstance(v, bool) or not MIN_DIM <= v <= MAX_DIM:
        raise ValueError(f"{name} hors [{MIN_DIM},{MAX_DIM}]: {v!r}")
    return v


def parse_ratio(text):
    """'16:9' -> Fraction(16,9). Refuse zéro/négatif/non-entier."""
    if not isinstance(text, str) or text.count(":") != 1:
        raise ValueError(f"ratio invalide: {text!r}")
    a, b = text.split(":")
    try:
        a, b = int(a), int(b)
    except ValueError:
        raise ValueError(f"ratio invalide: {text!r}") from None
    if a <= 0 or b <= 0:
        raise ValueError(f"ratio invalide: {text!r}")
    return Fraction(a, b)


def ratio_label(width, height):
    _check_dim(width, "width"); _check_dim(height, "height")
    g = gcd(width, height)
    return f"{width // g}:{height // g}"


_PRESET_BY_FRACTION = {Fraction(w, h): label
                       for label, (w, h) in PRESETS.items()}


def classify_dimensions(width, height):
    """Preset exact (21:9 se réduit en 7:3 : canoniser par fraction),
    sinon personnalisé avec le ratio réduit."""
    label = ratio_label(width, height)
    preset = _PRESET_BY_FRACTION.get(Fraction(width, height))
    return {"ratio": preset or label, "preset": preset,
            "custom": preset is None,
            "safe_zone_known": preset in SAFE_ZONE_KNOWN,
            "even": width % 2 == 0 and height % 2 == 0}


def dimensions_for_ratio(ratio_text, *, height=None, width=None):
    """Dimensions paires exactes pour un ratio (preset ou personnalisé).

    Exactement un de width/height, ou aucun (canonique si preset).
    Lève si le résultat exact n'est pas entier/pair ou hors bornes :
    jamais d'arrondi silencieux qui changerait le ratio.
    """
    r = parse_ratio(ratio_text)
    if width is not None and height is not None:
        raise ValueError("width et height exclusifs")
    if width is None and height is None:
        if ratio_text in PRESETS:
            return PRESETS[ratio_text]
        # plus petit multiple pair exact, hauteur >= 1080 si possible
        scale = 2
        while r.denominator * scale < 1080 and r.numerator * scale <= MAX_DIM:
            scale += 2
        width, height = r.numerator * scale, r.denominator * scale
    elif width is not None:
        _check_dim(width, "width")
        h = Fraction(width, 1) / r
        if h.denominator != 1:
            raise ValueError(f"{width} incompatible avec {ratio_text} exact")
        height = int(h)
    else:
        _check_dim(height, "height")
        w = Fraction(height, 1) * r
        if w.denominator != 1:
            raise ValueError(f"{height} incompatible avec {ratio_text} exact")
        width = int(w)
    _check_dim(width, "width"); _check_dim(height, "height")
    if width % 2 or height % 2:
        raise ValueError("dimensions impaires refusées (codecs 4:2:0)")
    return width, height


def motion_min_text_px(height):
    """Texte secondaire lisible téléphone : >=40 px à 1080 de haut."""
    _check_dim(height, "height")
    return max(12, round(40 * height / 1080))


def classify_frame_rate(avg_fps, r_fps=None, pts_deltas_s=None, tol=0.01):
    """'cfr' | 'vfr' | 'indetermine'. Ne conclut jamais sur la seule moyenne.

    Preuve forte : deltas PTS. Indice : r_frame_rate != avg_frame_rate.
    Sans l'un ni l'autre -> indetermine (état actuel du probe YourCut).
    """
    avg = Fraction(avg_fps)
    if avg <= 0:
        raise ValueError("avg_fps doit être > 0")
    if pts_deltas_s:
        deltas = [float(d) for d in pts_deltas_s]
        if any(d <= 0 for d in deltas):
            raise ValueError("delta PTS <= 0")
        mean = sum(deltas) / len(deltas)
        spread = (max(deltas) - min(deltas)) / mean
        return "vfr" if spread > tol else "cfr"
    if r_fps is not None:
        r = Fraction(r_fps)
        if r <= 0:
            raise ValueError("r_fps doit être > 0")
        return "vfr" if abs(float(r - avg)) / float(avg) > tol else "cfr"
    return "indetermine"


def cfr_normalization_plan(avg_fps, target_fps=None):
    """Plan (non exécuté) de conversion VFR -> CFR à fps rationnel exact."""
    avg = Fraction(avg_fps)
    target = Fraction(target_fps) if target_fps else avg.limit_denominator(1001)
    if target <= 0:
        raise ValueError("target_fps doit être > 0")
    return {"target_fps": {"num": target.numerator, "den": target.denominator},
            "ffmpeg_args": ["-fps_mode", "cfr", "-r",
                            f"{target.numerator}/{target.denominator}"],
            "executed": False}


_DF_RATES = {Fraction(30000, 1001): 2, Fraction(60000, 1001): 4}


def format_timecode(frames, fps, *, drop_frame=False):
    """HH:MM:SS:FF (non-drop) ou HH:MM:SS;FF (drop-frame 29,97/59,94)."""
    fps = Fraction(fps)
    if not isinstance(frames, int) or frames < 0 or fps <= 0:
        raise ValueError("frames >= 0 et fps > 0 requis")
    if drop_frame:
        if fps not in _DF_RATES:
            raise ValueError("drop-frame seulement 30000/1001 ou 60000/1001")
        drop = _DF_RATES[fps]
        nominal = round(float(fps))
        per_min = nominal * 60 - drop
        per_10min = nominal * 600 - drop * 9
        d, rem = divmod(frames, per_10min)
        # Réinjecter les numéros sautés, puis décomposer au nominal.
        adjusted = frames + drop * 9 * d
        if rem >= nominal * 60:
            adjusted += drop * (1 + (rem - nominal * 60) // per_min)
        f, total = adjusted % nominal, adjusted // nominal
        s, total = total % 60, total // 60
        m, h = total % 60, total // 60
        return f"{h:02d}:{m:02d}:{s:02d};{f:02d}"
    nominal = round(float(fps))
    if nominal <= 0:
        raise ValueError("fps trop bas pour un timecode")
    f, total = frames % nominal, frames // nominal
    s, total = total % 60, total // 60
    m, h = total % 60, total // 60
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def parse_timecode(text, fps):
    """Inverse de format_timecode ; ';' avant FF = drop-frame."""
    fps = Fraction(fps)
    if not isinstance(text, str) or len(text) != 11 or text[2] != ":" or text[5] != ":":
        raise ValueError(f"timecode invalide: {text!r}")
    drop_frame = text[8] == ";"
    if text[8] not in ":;":
        raise ValueError(f"timecode invalide: {text!r}")
    try:
        h, m, s, f = (int(text[0:2]), int(text[3:5]),
                      int(text[6:8]), int(text[9:11]))
    except ValueError:
        raise ValueError(f"timecode invalide: {text!r}") from None
    nominal = round(float(fps))
    if m >= 60 or s >= 60 or f >= nominal:
        raise ValueError(f"timecode hors plage: {text!r}")
    total_min = h * 60 + m
    if drop_frame:
        if fps not in _DF_RATES:
            raise ValueError("drop-frame seulement 30000/1001 ou 60000/1001")
        drop = _DF_RATES[fps]
        if m % 10 != 0 and s == 0 and f < drop:
            raise ValueError(f"timecode drop-frame inexistant: {text!r}")
        return (total_min * nominal * 60 + s * nominal + f
                - drop * (total_min - total_min // 10))
    return ((h * 60 + m) * 60 + s) * nominal + f
