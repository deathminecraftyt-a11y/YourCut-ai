"""Contrat simulé « scopes couleur pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA reçoit pour juger un étalonnage SANS image
libre. La sortie est exclusivement des agrégats bornés et de taille
fixe (histogramme 32 bins, waveform <= 64 colonnes, vectorscope
16 secteurs x 4 anneaux) : aucun pixel n'est réémis, la taille de la
réponse ne dépend pas du nombre de pixels d'entrée (plafonné).

Règles fail-closed :
- espace couleur déclaré obligatoire, dans un ensemble fermé
  (inconnu/absent = refus, jamais de défaut implicite) ;
- point de mesure obligatoire (source/pre_lut/post_lut/display) ;
- LUT référencée uniquement par hash SHA-256 + licence vérifiée
  d'une liste fermée (aucun chemin, aucun contenu de LUT) ;
- toute valeur NaN/Inf, booléenne, non numérique ou hors bornes
  physiques dures = refus de toute la demande (pas de pixel ignoré).

Calculs de référence sur pixels synthétiques : luma = coefficients
des primaires déclarées, U = B-Y, V = R-Y (référence simplifiée,
pas un vectorscope broadcast étalonné). Aucun OCIO/ACES réel ici :
les noms d'espaces sont des étiquettes du contrat, pas des
transformations. Voir docs/catalogue/color-scope-contract-sim.md.
"""

from __future__ import annotations

import math
import re

SCHEMA = "yourcut.color-scopes/1"
COMPARE_SCHEMA = "yourcut.color-scopes-compare/1"

MAX_WIDTH = 256
MAX_HEIGHT = 256
MAX_PIXELS = 16384
HIST_BINS = 32
WAVEFORM_MAX_COLUMNS = 64
VECTOR_SECTORS = 16
VECTOR_RINGS = 4
# Bornes physiques dures : au-delà, la donnée est absurde, pas "HDR".
HARD_MIN = -4.0
HARD_MAX = 16.0
CHANGED_THRESHOLD = 0.01

# Ensemble fermé. range = plage nominale (histogramme/clipping) ;
# les valeurs finies hors plage sont comptées under/over, pas refusées.
COLOR_SPACES = {
    "srgb": {"range": (0.0, 1.0), "luma": (0.2126, 0.7152, 0.0722)},
    "rec709": {"range": (0.0, 1.0), "luma": (0.2126, 0.7152, 0.0722)},
    "linear_rec709": {"range": (0.0, 1.0), "luma": (0.2126, 0.7152, 0.0722)},
    "rec2020_pq": {"range": (0.0, 1.0), "luma": (0.2627, 0.6780, 0.0593)},
    "acescg": {"range": (0.0, 1.0), "luma": (0.2722, 0.6741, 0.0537)},
    "aces2065_1": {"range": (0.0, 1.0), "luma": (0.3439, 0.7282, -0.0721)},
}

MEASUREMENT_POINTS = ("source", "pre_lut", "post_lut", "display")

# Licences LUT acceptées par le contrat. "proprietary-licensed" exige
# en plus une attribution nommant le concédant (voir validate_lut).
LUT_LICENCES = ("CC0-1.0", "MIT", "Apache-2.0", "BSD-3-Clause",
                "proprietary-licensed")

_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_REQUEST_KEYS = {"schema", "width", "height", "color_space",
                 "measurement_point", "pixels", "lut"}
_LUT_KEYS = {"sha256", "licence", "licence_verified", "attribution",
             "strength"}


class ScopeContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ScopeContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


def _finite_number(value, code, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse(code, f"{what}: nombre attendu, reçu {type(value).__name__}")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        _refuse(code, f"{what}: valeur non représentable")
    if not math.isfinite(number):
        _refuse("nan_or_inf", f"{what}: NaN/Inf refusé")
    return number


def validate_lut(lut):
    """Valide un descripteur LUT (hash + licence), ou None si absent.

    Aucun chemin ni contenu : une LUT non licenciée ou non vérifiée
    est refusée, pas dégradée en « sans LUT ».
    """
    if lut is None:
        return None
    if not isinstance(lut, dict):
        _refuse("lut_invalid", "lut: objet ou null attendu")
    unknown = set(lut) - _LUT_KEYS
    if unknown:
        _refuse("unknown_keys", f"lut: clés inconnues {sorted(unknown)}")
    sha = lut.get("sha256")
    if not isinstance(sha, str) or not _HASH_RE.match(sha):
        _refuse("lut_hash_invalid", "lut.sha256: 64 hexadécimaux attendus")
    licence = lut.get("licence")
    if licence not in LUT_LICENCES:
        _refuse("lut_unlicensed", f"lut.licence inconnue/non acceptée: {licence!r}")
    if lut.get("licence_verified") is not True:
        _refuse("lut_unlicensed", "lut: licence non vérifiée (licence_verified != true)")
    attribution = lut.get("attribution")
    if attribution is not None and (
            not isinstance(attribution, str) or len(attribution) > 200
            or any(ord(c) < 32 for c in attribution)):
        _refuse("lut_unlicensed", "lut.attribution: texte borné attendu")
    if licence != "CC0-1.0" and not (attribution and attribution.strip()):
        _refuse("lut_unlicensed",
                "lut.attribution: obligatoire hors CC0-1.0")
    attribution = attribution.strip() if attribution else None
    strength = _finite_number(lut.get("strength", 1.0), "lut_invalid",
                               "lut.strength")
    if not 0.0 <= strength <= 1.0:
        _refuse("lut_invalid", "lut.strength hors [0, 1]")
    return {"sha256": sha.lower(), "licence": licence,
            "licence_verified": True, "attribution": attribution,
            "strength": _round(strength)}


def _validate_request(request):
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        _refuse("unknown_keys", f"clés inconnues {sorted(unknown)}")
    if request.get("schema") != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    space = request.get("color_space")
    if space is None or (isinstance(space, str) and not space.strip()):
        _refuse("missing_color_space", "color_space déclaré obligatoire")
    if not isinstance(space, str) or space not in COLOR_SPACES:
        _refuse("unknown_color_space", f"espace couleur inconnu: {space!r}")
    point = request.get("measurement_point")
    if point not in MEASUREMENT_POINTS:
        _refuse("invalid_measurement_point",
                f"measurement_point doit être dans {MEASUREMENT_POINTS}")
    width, height = request.get("width"), request.get("height")
    for name, dim, cap in (("width", width, MAX_WIDTH),
                           ("height", height, MAX_HEIGHT)):
        if isinstance(dim, bool) or not isinstance(dim, int) or not 1 <= dim <= cap:
            _refuse("dimensions_invalid", f"{name}: entier dans [1, {cap}]")
    if width * height > MAX_PIXELS:
        _refuse("too_many_pixels", f"{width}x{height} > {MAX_PIXELS} pixels")
    pixels = request.get("pixels")
    if not isinstance(pixels, (list, tuple)) or len(pixels) != width * height:
        _refuse("pixels_invalid",
                f"pixels: exactement {width * height} triplets attendus")
    clean = []
    for i, pixel in enumerate(pixels):
        if not isinstance(pixel, (list, tuple)) or len(pixel) != 3:
            _refuse("pixels_invalid", f"pixel {i}: triplet RGB attendu")
        rgb = []
        for channel in pixel:
            value = _finite_number(channel, "pixels_invalid", f"pixel {i}")
            if not HARD_MIN <= value <= HARD_MAX:
                _refuse("value_out_of_hard_range",
                        f"pixel {i}: {value} hors [{HARD_MIN}, {HARD_MAX}]")
            rgb.append(value)
        clean.append(tuple(rgb))
    return {"width": width, "height": height, "color_space": space,
            "measurement_point": point, "pixels": clean,
            "lut": validate_lut(request.get("lut"))}


def _bin_index(value, lo, hi):
    if value < lo:
        return -1
    if value > hi:
        return HIST_BINS
    if value == hi:
        return HIST_BINS - 1
    return int((value - lo) / (hi - lo) * HIST_BINS)


def _ring_index(saturation):
    if saturation < 0.05:
        return -1  # centre (quasi neutre)
    if saturation < 0.2:
        return 0
    if saturation < 0.4:
        return 1
    if saturation < 0.7:
        return 2
    return 3


def _analyze(valid):
    spec = COLOR_SPACES[valid["color_space"]]
    lo, hi = spec["range"]
    kr, kg, kb = spec["luma"]
    pixels, width = valid["pixels"], valid["width"]
    n = len(pixels)

    hist = {name: [0] * HIST_BINS for name in ("r", "g", "b", "luma")}
    under = {name: 0 for name in hist}
    over = {name: 0 for name in hist}
    columns = min(width, WAVEFORM_MAX_COLUMNS)
    wave = [{"min": None, "max": None, "sum": 0.0, "count": 0}
            for _ in range(columns)]
    grid = [[0] * VECTOR_RINGS for _ in range(VECTOR_SECTORS)]
    centre = 0
    sum_rgb = [0.0, 0.0, 0.0]
    sum_luma = sum_u = sum_v = sum_sat = 0.0
    max_sat = 0.0
    clipped_low = clipped_high = out_of_range = 0

    for i, (r, g, b) in enumerate(pixels):
        y = kr * r + kg * g + kb * b
        for name, value in (("r", r), ("g", g), ("b", b), ("luma", y)):
            idx = _bin_index(value, lo, hi)
            if idx < 0:
                under[name] += 1
            elif idx >= HIST_BINS:
                over[name] += 1
            else:
                hist[name][idx] += 1
        col = wave[(i % width) * columns // width]
        pct = (y - lo) / (hi - lo) * 100.0
        col["min"] = pct if col["min"] is None else min(col["min"], pct)
        col["max"] = pct if col["max"] is None else max(col["max"], pct)
        col["sum"] += pct
        col["count"] += 1
        u, v = b - y, r - y
        sat = math.hypot(u, v)
        ring = _ring_index(sat)
        if ring < 0:
            centre += 1
        else:
            sector = int((math.degrees(math.atan2(v, u)) % 360.0)
                         / 360.0 * VECTOR_SECTORS) % VECTOR_SECTORS
            grid[sector][ring] += 1
        for j, value in enumerate((r, g, b)):
            sum_rgb[j] += value
        sum_luma += y
        sum_u += u
        sum_v += v
        sum_sat += sat
        max_sat = max(max_sat, sat)
        if min(r, g, b) <= lo:
            clipped_low += 1
        if max(r, g, b) >= hi:
            clipped_high += 1
        if min(r, g, b) < lo or max(r, g, b) > hi:
            out_of_range += 1

    def fractions(counts):
        return [_round(c / n) for c in counts]

    return {
        "schema": SCHEMA,
        "color_space": valid["color_space"],
        "measurement_point": valid["measurement_point"],
        "width": valid["width"],
        "height": valid["height"],
        "lut": valid["lut"],
        "summary": {
            "mean_rgb": [_round(s / n) for s in sum_rgb],
            "mean_luma": _round(sum_luma / n),
            "clipped_low_pct": _round(clipped_low / n * 100.0, 3),
            "clipped_high_pct": _round(clipped_high / n * 100.0, 3),
            "out_of_range_pct": _round(out_of_range / n * 100.0, 3),
        },
        "histogram": {
            "bins": HIST_BINS,
            "range": [lo, hi],
            **{name: fractions(hist[name]) for name in hist},
            "under": {name: _round(under[name] / n) for name in hist},
            "over": {name: _round(over[name] / n) for name in hist},
        },
        "waveform": {
            "columns": columns,
            "unit": "luma_percent_of_nominal_range",
            "luma_min_pct": [_round(c["min"], 3) for c in wave],
            "luma_max_pct": [_round(c["max"], 3) for c in wave],
            "luma_mean_pct": [_round(c["sum"] / c["count"], 3) for c in wave],
        },
        "vectorscope": {
            "sectors": VECTOR_SECTORS,
            "rings": VECTOR_RINGS,
            "grid_fractions": [fractions(row) for row in grid],
            "centre_fraction": _round(centre / n),
            "centroid_u": _round(sum_u / n),
            "centroid_v": _round(sum_v / n),
            "mean_saturation": _round(sum_sat / n),
            "max_saturation": _round(max_sat),
        },
    }


def analyze_scopes(request):
    """Scopes bornés d'une image synthétique déclarée. Voir module."""
    return _analyze(_validate_request(request))


def compare_before_after(before_request, after_request):
    """Comparaison chiffrée avant/après, mêmes dimensions/espace/point.

    Seule la LUT (hash/licence) et les pixels peuvent différer :
    comparer deux espaces ou deux points de mesure est refusé, car
    l'écart mesurerait alors le contrat, pas l'étalonnage.
    """
    before = _validate_request(before_request)
    after = _validate_request(after_request)
    if (before["width"], before["height"]) != (after["width"], after["height"]):
        _refuse("dimension_mismatch", "avant/après: dimensions différentes")
    if before["color_space"] != after["color_space"]:
        _refuse("color_space_mismatch", "avant/après: espaces différents")
    if before["measurement_point"] != after["measurement_point"]:
        _refuse("measurement_point_mismatch",
                "avant/après: points de mesure différents")
    a, b = _analyze(before), _analyze(after)
    n = len(before["pixels"])
    sum_abs = max_abs = 0.0
    changed = 0
    for pa, pb in zip(before["pixels"], after["pixels"]):
        deltas = [abs(x - y) for x, y in zip(pa, pb)]
        sum_abs += sum(deltas)
        max_abs = max(max_abs, max(deltas))
        if max(deltas) > CHANGED_THRESHOLD:
            changed += 1
    hist_l1 = sum(abs(x - y) for x, y in zip(
        a["histogram"]["luma"], b["histogram"]["luma"])) / 2.0
    return {
        "schema": COMPARE_SCHEMA,
        "color_space": before["color_space"],
        "measurement_point": before["measurement_point"],
        "width": before["width"],
        "height": before["height"],
        "lut_before": before["lut"]["sha256"] if before["lut"] else None,
        "lut_after": after["lut"]["sha256"] if after["lut"] else None,
        "delta_mean_luma": _round(b["summary"]["mean_luma"]
                                  - a["summary"]["mean_luma"]),
        "delta_mean_rgb": [_round(y - x) for x, y in zip(
            a["summary"]["mean_rgb"], b["summary"]["mean_rgb"])],
        "mean_abs_delta": _round(sum_abs / (3 * n)),
        "max_abs_delta": _round(max_abs),
        "changed_pixel_pct": _round(changed / n * 100.0, 3),
        "changed_threshold": CHANGED_THRESHOLD,
        "histogram_luma_l1": _round(hist_l1),
        "delta_clipped_high_pct": _round(
            b["summary"]["clipped_high_pct"]
            - a["summary"]["clipped_high_pct"], 3),
        "delta_clipped_low_pct": _round(
            b["summary"]["clipped_low_pct"]
            - a["summary"]["clipped_low_pct"], 3),
        "vectorscope_centroid_shift": _round(math.hypot(
            b["vectorscope"]["centroid_u"] - a["vectorscope"]["centroid_u"],
            b["vectorscope"]["centroid_v"] - a["vectorscope"]["centroid_v"])),
        "delta_mean_saturation": _round(
            b["vectorscope"]["mean_saturation"]
            - a["vectorscope"]["mean_saturation"]),
        "before": a["summary"],
        "after": b["summary"],
    }
