"""Contrat simulé « tone mapping HDR -> SDR pour IA » — logique pure.

But : définir ce qu'une IA déclare et reçoit pour préparer une
livraison SDR depuis une source HDR, SANS rendu réel. L'entrée est
une grille de pixels synthétiques encodés (plafonnée) plus une
déclaration complète et fermée : espace source PQ ou HLG, transfert,
pics en nits, métadonnées, cible SDR, opérateur et paramètres
explicites bornés. La sortie est un aperçu scopes borné (agrégats,
histogrammes 32 bins, waveform <= 64 colonnes, échantillons de
courbe à points fixes) : aucun pixel n'est réémis.

Fail-closed, aucun défaut implicite :
- espace/transfert source et cible obligatoires, ensembles fermés,
  cohérence espace<->transfert vérifiée (PQ != HLG, jamais deviné) ;
- cible obligatoirement SDR (Rec.709/BT.1886 ou sRGB) ;
- opérateur dans un ensemble fermé, compatibilité avec le transfert
  vérifiée (ex. bt2390 refusé sur HLG, hlg_ootf refusé sur PQ) ;
- tous les paramètres explicites et bornés ; un paramètre
  inapplicable à l'opérateur (knee hors bt2390) est refusé, pas
  ignoré ;
- métadonnées cohérentes ou refus : PQ exige le pic mastering,
  HLG refuse les métadonnées statiques HDR10 (mastering/MaxCLL/
  MaxFALL doivent être null), MaxFALL <= MaxCLL <= pic déclaré ;
- NaN/Inf, booléens, chaînes, clés inconnues, valeurs encodées
  hors [0, 1] : refus de toute la demande.

Mathématiques de référence (simplifiées, NON conformes broadcast) :
décodage PQ ST 2084 et inverse OETF HLG par canal, courbes
d'opérateurs ancrées sur le blanc de référence déclaré
(Reinhard/exponentielle BT.2446-A simulée exactes à l'ancre,
BT.2390 simulé = segment linéaire + épaule exponentielle en
domaine PQ normalisé (comme l'EETF réel, sans y prétendre),
ACES fitted simulé résolu par bissection, HLG OOTF = gamma
système approché puis Reinhard), matrice Rec.2020 -> Rec.709
approchée, politique gamut clip ou désaturation douce préservant
la luma. Aucun moteur (FilmCraft/FFmpeg/OCIO) n'est appelé.
Voir docs/catalogue/hdr-tonemap-sim.md.
"""

from __future__ import annotations

import math

SCHEMA = "yourcut.hdr-tonemap/1"

MAX_WIDTH = 256
MAX_HEIGHT = 256
MAX_PIXELS = 16384
HIST_BINS = 32
WAVEFORM_MAX_COLUMNS = 64

# Ensembles fermés. transfer = transfert obligatoirement déclaré et
# cohérent ; luma = coefficients des primaires.
SOURCE_SPACES = {
    "rec2020_pq": {"transfer": "pq", "luma": (0.2627, 0.6780, 0.0593)},
    "rec2020_hlg": {"transfer": "hlg", "luma": (0.2627, 0.6780, 0.0593)},
}
TARGET_SPACES = {
    "rec709": {"transfer": "bt1886", "luma": (0.2126, 0.7152, 0.0722)},
    "srgb": {"transfer": "srgb", "luma": (0.2126, 0.7152, 0.0722)},
}
# Compatibilité opérateur <-> transfert source (choix du contrat,
# pas une norme) : un opérateur incompatible est refusé.
OPERATORS = {
    "bt2390": ("pq",),
    "bt2446_a": ("pq",),
    "reinhard": ("pq", "hlg"),
    "aces_fitted": ("pq", "hlg"),
    "hlg_ootf": ("hlg",),
}
GAMUT_POLICIES = ("clip", "soft_desaturate")

# Bornes des paramètres (toutes inclusives, toutes explicites).
BOUNDS = {
    "source_peak_nits": (100.0, 10000.0),
    "mastering_peak_nits": (100.0, 10000.0),
    "maxcll_nits": (0.0, 10000.0),
    "maxfall_nits": (0.0, 10000.0),
    "reference_white_nits": (50.0, 500.0),
    "target_peak_nits": (80.0, 400.0),
    "exposure_ev": (-4.0, 4.0),
    "target_white_level": (0.5, 0.95),
    "knee": (0.5, 0.98),
    "black_lift": (0.0, 0.1),
    "saturation": (0.0, 1.5),
}

# Matrice linéaire Rec.2020 -> Rec.709 approchée (prototype).
_MATRIX_2020_TO_709 = (
    (1.6605, -0.5876, -0.0728),
    (-0.1246, 1.1329, -0.0083),
    (-0.0182, -0.1006, 1.1187),
)

# Points fixes d'échantillonnage de la courbe (nits d'entrée).
CURVE_SAMPLE_NITS = (0.0, 1.0, 10.0, 50.0, 100.0, 203.0, 400.0,
                     1000.0, 2000.0, 4000.0, 10000.0)

_REQUEST_KEYS = {"schema", "width", "height", "pixels",
                 "source", "target", "tonemap"}
_SOURCE_KEYS = {"color_space", "transfer", "peak_nits",
                "mastering_peak_nits", "maxcll_nits", "maxfall_nits",
                "reference_white_nits"}
_TARGET_KEYS = {"color_space", "transfer", "peak_nits"}
_TONEMAP_KEYS = {"operator", "exposure_ev", "target_white_level",
                 "knee", "black_lift", "saturation",
                 "gamut_clip_policy"}

# Constantes ST 2084 (PQ) et ARIB STD-B67 (HLG).
_PQ_M1 = 2610.0 / 16384.0
_PQ_M2 = 2523.0 / 4096.0 * 128.0
_PQ_C1 = 3424.0 / 4096.0
_PQ_C2 = 2413.0 / 4096.0 * 32.0
_PQ_C3 = 2392.0 / 4096.0 * 32.0
_HLG_A = 0.17883277
_HLG_B = 1.0 - 4.0 * _HLG_A
_HLG_C = 0.5 - _HLG_A * math.log(4.0 * _HLG_A)


class TonemapContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise TonemapContractError(code, message)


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


def _bounded(value, name, what):
    number = _finite_number(value, "parameter_invalid", what)
    lo, hi = BOUNDS[name]
    if not lo <= number <= hi:
        _refuse("parameter_out_of_bounds",
                f"{what}: {number} hors [{lo}, {hi}]")
    return number


def _check_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_parameter",
                f"{what}: clés manquantes {sorted(missing)} "
                "(aucun défaut implicite)")


def pq_decode_nits(code):
    """Code PQ [0,1] -> luminance absolue en nits (ST 2084)."""
    if code <= 0.0:
        return 0.0
    powered = code ** (1.0 / _PQ_M2)
    numerator = max(powered - _PQ_C1, 0.0)
    denominator = _PQ_C2 - _PQ_C3 * powered
    return 10000.0 * (numerator / denominator) ** (1.0 / _PQ_M1)


def pq_encode_nits(nits):
    """Luminance en nits -> code PQ [0,1] (inverse de pq_decode_nits)."""
    if nits <= 0.0:
        return 0.0
    y = (min(nits, 10000.0) / 10000.0) ** _PQ_M1
    return ((_PQ_C1 + _PQ_C2 * y) / (1.0 + _PQ_C3 * y)) ** _PQ_M2


def hlg_decode_scene(code):
    """Code HLG [0,1] -> lumière de scène normalisée (inverse OETF)."""
    if code <= 0.5:
        return code * code / 3.0
    return (math.exp((code - _HLG_C) / _HLG_A) + _HLG_B) / 12.0


def _validate_source(source):
    _check_keys(source, _SOURCE_KEYS, "source")
    space = source["color_space"]
    if space is None or (isinstance(space, str) and not space.strip()):
        _refuse("missing_source_space", "source.color_space obligatoire")
    if not isinstance(space, str) or space not in SOURCE_SPACES:
        _refuse("unknown_source_space",
                f"source.color_space inconnu/non HDR: {space!r} "
                f"(fermé: {sorted(SOURCE_SPACES)})")
    transfer = source["transfer"]
    expected = SOURCE_SPACES[space]["transfer"]
    if transfer != expected:
        _refuse("transfer_mismatch",
                f"source.transfer {transfer!r} incohérent avec "
                f"{space!r} (attendu {expected!r}); jamais deviné")
    peak = _bounded(source["peak_nits"], "source_peak_nits",
                    "source.peak_nits")
    reference = _bounded(source["reference_white_nits"],
                         "reference_white_nits",
                         "source.reference_white_nits")
    if reference >= peak:
        _refuse("anchor_invalid",
                "source.reference_white_nits doit être < peak_nits")
    mastering = source["mastering_peak_nits"]
    maxcll = source["maxcll_nits"]
    maxfall = source["maxfall_nits"]
    if transfer == "hlg":
        # HLG ne porte pas de métadonnées statiques HDR10 : les
        # déclarer serait une incohérence, pas une information.
        for name, value in (("mastering_peak_nits", mastering),
                            ("maxcll_nits", maxcll),
                            ("maxfall_nits", maxfall)):
            if value is not None:
                _refuse("metadata_not_applicable",
                        f"source.{name}: doit être null en HLG")
        mastering = maxcll = maxfall = None
    else:
        if mastering is None:
            _refuse("metadata_missing",
                    "source.mastering_peak_nits obligatoire en PQ")
        mastering = _bounded(mastering, "mastering_peak_nits",
                             "source.mastering_peak_nits")
        if maxcll is not None:
            maxcll = _bounded(maxcll, "maxcll_nits", "source.maxcll_nits")
            if maxcll > peak:
                _refuse("metadata_inconsistent",
                        "source.maxcll_nits > peak_nits déclaré")
        if maxfall is not None:
            if maxcll is None:
                _refuse("metadata_inconsistent",
                        "source.maxfall_nits sans maxcll_nits")
            maxfall = _bounded(maxfall, "maxfall_nits",
                               "source.maxfall_nits")
            if maxfall > maxcll:
                _refuse("metadata_inconsistent",
                        "source.maxfall_nits > maxcll_nits")
    return {"color_space": space, "transfer": transfer,
            "peak_nits": peak, "mastering_peak_nits": mastering,
            "maxcll_nits": maxcll, "maxfall_nits": maxfall,
            "reference_white_nits": reference}


def _validate_target(target, source_peak):
    _check_keys(target, _TARGET_KEYS, "target")
    space = target["color_space"]
    if space is None or (isinstance(space, str) and not space.strip()):
        _refuse("missing_target_space", "target.color_space obligatoire")
    if not isinstance(space, str) or space not in TARGET_SPACES:
        _refuse("target_not_sdr",
                f"target.color_space {space!r}: cible SDR fermée "
                f"{sorted(TARGET_SPACES)} exigée")
    expected = TARGET_SPACES[space]["transfer"]
    if target["transfer"] != expected:
        _refuse("transfer_mismatch",
                f"target.transfer {target['transfer']!r} incohérent "
                f"avec {space!r} (attendu {expected!r})")
    peak = _bounded(target["peak_nits"], "target_peak_nits",
                    "target.peak_nits")
    if peak >= source_peak:
        _refuse("target_peak_not_lower",
                "target.peak_nits doit être < source.peak_nits "
                "(sinon ce n'est pas un tone mapping HDR->SDR)")
    return {"color_space": space, "transfer": expected,
            "peak_nits": peak}


def _validate_tonemap(tonemap, source):
    _check_keys(tonemap, _TONEMAP_KEYS, "tonemap")
    operator = tonemap["operator"]
    if not isinstance(operator, str) or operator not in OPERATORS:
        _refuse("unknown_operator",
                f"tonemap.operator inconnu: {operator!r} "
                f"(fermé: {sorted(OPERATORS)})")
    if source["transfer"] not in OPERATORS[operator]:
        _refuse("incompatible_operator",
                f"opérateur {operator!r} incompatible avec le "
                f"transfert {source['transfer']!r} "
                f"(acceptés: {OPERATORS[operator]})")
    params = {
        "operator": operator,
        "exposure_ev": _bounded(tonemap["exposure_ev"], "exposure_ev",
                                "tonemap.exposure_ev"),
        "target_white_level": _bounded(
            tonemap["target_white_level"], "target_white_level",
            "tonemap.target_white_level"),
        "black_lift": _bounded(tonemap["black_lift"], "black_lift",
                               "tonemap.black_lift"),
        "saturation": _bounded(tonemap["saturation"], "saturation",
                               "tonemap.saturation"),
    }
    knee = tonemap["knee"]
    if operator == "bt2390":
        if knee is None:
            _refuse("missing_parameter",
                    "tonemap.knee obligatoire pour bt2390")
        knee = _bounded(knee, "knee", "tonemap.knee")
        if knee < params["target_white_level"]:
            _refuse("anchor_invalid",
                    "tonemap.knee doit être >= target_white_level "
                    "(l'ancre blanc de référence est sur le segment "
                    "linéaire)")
    elif knee is not None:
        _refuse("inapplicable_parameter",
                f"tonemap.knee inapplicable à {operator!r}: "
                "déclarer null, jamais ignoré en silence")
    params["knee"] = knee
    policy = tonemap["gamut_clip_policy"]
    if policy not in GAMUT_POLICIES:
        _refuse("unknown_gamut_policy",
                f"tonemap.gamut_clip_policy {policy!r} hors "
                f"{GAMUT_POLICIES}")
    params["gamut_clip_policy"] = policy
    # Ancre : fraction du pic source du blanc de référence, SANS
    # exposition. L'exposition déplace l'entrée par rapport à cette
    # ancre fixe (sinon elle s'annulerait exactement) ; l'écart
    # d'ancre résultant est rapporté dans la sortie.
    anchor_t = source["reference_white_nits"] / source["peak_nits"]
    if operator == "aces_fitted" and anchor_t >= params["target_white_level"]:
        _refuse("anchor_invalid",
                "aces_fitted: blanc de référence exposé déjà au-dessus "
                "du niveau cible, ancre impossible")
    if operator == "bt2390":
        # Domaine PQ normalisé (voir _curve_level) : le knee doit
        # être atteint avant le pic source déclaré.
        anchor_u = (pq_encode_nits(source["reference_white_nits"])
                    / pq_encode_nits(source["peak_nits"]))
        if anchor_u * knee / params["target_white_level"] >= 1.0:
            _refuse("anchor_invalid",
                    "bt2390: knee inatteignable avant le pic source "
                    "(réduire reference_white_nits ou knee, ou "
                    "augmenter target_white_level)")
    params["_anchor_t"] = anchor_t
    if operator == "aces_fitted":
        # Échelle résolue une seule fois (pas par pixel) : bissection
        # pour aces(anchor_t*s)/aces(s) == target_white_level.
        lo, hi = 1e-9, 1e7
        for _ in range(80):
            mid = math.sqrt(lo * hi)
            if _aces_approx(anchor_t * mid) / _aces_approx(mid) \
                    < params["target_white_level"]:
                lo = mid
            else:
                hi = mid
        params["_aces_scale"] = math.sqrt(lo * hi)
    return params


def _validate_request(request):
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    _check_keys(request, _REQUEST_KEYS, "demande")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    source = _validate_source(request["source"])
    target = _validate_target(request["target"], source["peak_nits"])
    params = _validate_tonemap(request["tonemap"], source)
    width, height = request["width"], request["height"]
    for name, dim, cap in (("width", width, MAX_WIDTH),
                           ("height", height, MAX_HEIGHT)):
        if isinstance(dim, bool) or not isinstance(dim, int) \
                or not 1 <= dim <= cap:
            _refuse("dimensions_invalid", f"{name}: entier dans [1, {cap}]")
    if width * height > MAX_PIXELS:
        _refuse("too_many_pixels", f"{width}x{height} > {MAX_PIXELS} pixels")
    pixels = request["pixels"]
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
            if not 0.0 <= value <= 1.0:
                _refuse("value_out_of_hard_range",
                        f"pixel {i}: code encodé {value} hors [0, 1]")
            rgb.append(value)
        clean.append(tuple(rgb))
    return {"width": width, "height": height, "pixels": clean,
            "source": source, "target": target, "params": params}


def _aces_approx(x):
    return min(1.0, max(0.0, x * (2.51 * x + 0.03)
                        / (x * (2.43 * x + 0.59) + 0.14)))


def _curve_level(t, params, source):
    """Niveau cible normalisé [0,1] pour t = luma exposée / pic source.

    t peut dépasser 1 (pixel au-dessus du pic déclaré) : toutes les
    courbes restent monotones et bornées par 1.
    """
    if t <= 0.0:
        return 0.0
    operator = params["operator"]
    anchor_t = params["_anchor_t"]
    level = params["target_white_level"]
    if operator == "hlg_ootf":
        gamma = 1.2 + 0.42 * math.log10(source["peak_nits"] / 1000.0)
        t = t ** gamma
        anchor_t = anchor_t ** gamma
        operator = "reinhard"
    if operator == "reinhard":
        k = anchor_t * (1.0 - level) / level
        return t / (t + k)
    if operator == "bt2446_a":
        c = -math.log(1.0 - level) / anchor_t
        return 1.0 - math.exp(-c * t)
    if operator == "bt2390":
        # Comme l'EETF BT.2390 réel, la courbe vit en domaine PQ
        # normalisé par le pic déclaré : en domaine linéaire, une
        # ancre 203 nits -> 0.75 écraserait tout dès ~400 nits.
        peak_pq = pq_encode_nits(source["peak_nits"])
        u = pq_encode_nits(t * source["peak_nits"]) / peak_pq
        anchor_u = pq_encode_nits(
            source["reference_white_nits"]) / peak_pq
        knee = params["knee"]
        knee_u = anchor_u * knee / level
        slope = level / anchor_u
        if u <= knee_u:
            return slope * u
        return 1.0 - (1.0 - knee) * math.exp(
            -slope * (u - knee_u) / (1.0 - knee))
    # aces_fitted : échelle pré-résolue à la validation (bissection).
    scale = params["_aces_scale"]
    return min(1.0, _aces_approx(t * scale) / _aces_approx(scale))


def _encode_target(value, transfer):
    value = min(1.0, max(0.0, value))
    if transfer == "bt1886":
        return value ** (1.0 / 2.4)
    if value <= 0.0031308:
        return 12.92 * value
    return 1.055 * value ** (1.0 / 2.4) - 0.055


def _percentile(sorted_values, pct):
    if not sorted_values:
        return 0.0
    index = min(len(sorted_values) - 1,
                max(0, math.ceil(pct / 100.0 * len(sorted_values)) - 1))
    return sorted_values[index]


def preview_tonemap(request):
    """Aperçu scopes borné d'un tone mapping déclaré. Voir module."""
    valid = _validate_request(request)
    source, target, params = valid["source"], valid["target"], valid["params"]
    pixels, width = valid["pixels"], valid["width"]
    n = len(pixels)
    src_luma = SOURCE_SPACES[source["color_space"]]["luma"]
    tgt_luma = TARGET_SPACES[target["color_space"]]["luma"]
    exposure = 2.0 ** params["exposure_ev"]

    hist_before = [0] * HIST_BINS
    hist_after = [0] * HIST_BINS
    columns = min(width, WAVEFORM_MAX_COLUMNS)
    wave_before_max = [0.0] * columns
    wave_after = [{"min": None, "max": None, "sum": 0.0, "count": 0}
                  for _ in range(columns)]
    luma_nits_all = []
    encoded_luma_all = []
    sum_nits = sum_encoded = 0.0
    over_peak = over_reference = 0
    out_of_gamut = gamut_touched = clipped_channels = 0
    clipped_low = clipped_high = 0

    for i, encoded in enumerate(pixels):
        if source["transfer"] == "pq":
            linear_nits = [pq_decode_nits(c) for c in encoded]
        else:
            linear_nits = [hlg_decode_scene(c) * source["peak_nits"]
                           for c in encoded]
        y_nits = sum(k * v for k, v in zip(src_luma, linear_nits))
        luma_nits_all.append(y_nits)
        sum_nits += y_nits
        # Tolérance relative 1e-9 : un pixel exactement au pic/blanc
        # de référence ne doit pas basculer sur du bruit flottant.
        if y_nits > source["peak_nits"] * (1.0 + 1e-9):
            over_peak += 1
        if y_nits > source["reference_white_nits"] * (1.0 + 1e-9):
            over_reference += 1
        pq_code = pq_encode_nits(y_nits)
        hist_before[min(HIST_BINS - 1, int(pq_code * HIST_BINS))] += 1
        col_index = (i % width) * columns // width
        wave_before_max[col_index] = max(wave_before_max[col_index],
                                         pq_code * 100.0)

        level = _curve_level(y_nits / source["peak_nits"] * exposure,
                             params, source)
        lift = params["black_lift"]
        level = lift + (1.0 - lift) * level
        if y_nits > 0.0:
            scale = level / (y_nits / source["peak_nits"])
            linear = [v / source["peak_nits"] * scale
                      for v in linear_nits]
        else:
            linear = [level, level, level]
        rgb = [sum(m * v for m, v in zip(row, linear))
               for row in _MATRIX_2020_TO_709]
        saturation = params["saturation"]
        # Le lift est déjà inclus dans level : ne pas le réappliquer
        # aux canaux (un gris neutre doit rester exactement à level).
        rgb = [level + (c - level) * saturation for c in rgb]
        if min(rgb) < 0.0 or max(rgb) > 1.0:
            out_of_gamut += 1
            if params["gamut_clip_policy"] == "soft_desaturate":
                factor = 1.0
                for c in rgb:
                    if c > 1.0 and c > level:
                        factor = min(factor, (1.0 - level) / (c - level))
                    elif c < 0.0 and c < level:
                        factor = min(factor, level / (level - c))
                rgb = [level + (c - level) * max(0.0, factor)
                       for c in rgb]
                gamut_touched += 1
            else:
                clipped_channels += sum(1 for c in rgb
                                        if c < 0.0 or c > 1.0)
                gamut_touched += 1
                rgb = [min(1.0, max(0.0, c)) for c in rgb]
        encoded_rgb = [_encode_target(c, target["transfer"]) for c in rgb]
        y_encoded = sum(k * v for k, v in zip(tgt_luma, encoded_rgb))
        encoded_luma_all.append(y_encoded)
        sum_encoded += y_encoded
        hist_after[min(HIST_BINS - 1, int(y_encoded * HIST_BINS))] += 1
        if min(encoded_rgb) <= 0.0:
            clipped_low += 1
        if max(encoded_rgb) >= 1.0:
            clipped_high += 1
        col = wave_after[col_index]
        pct = y_encoded * 100.0
        col["min"] = pct if col["min"] is None else min(col["min"], pct)
        col["max"] = pct if col["max"] is None else max(col["max"], pct)
        col["sum"] += pct
        col["count"] += 1

    curve = []
    for nits in CURVE_SAMPLE_NITS:
        level = _curve_level(nits / source["peak_nits"] * exposure,
                             params, source)
        lift = params["black_lift"]
        level = lift + (1.0 - lift) * level
        curve.append({
            "input_nits": nits,
            "output_level": _round(level),
            "output_nits_equiv": _round(level * target["peak_nits"], 3),
        })
    # Niveau réel à l'ancre, lift inclus : c'est lui que l'IA compare
    # au niveau déclaré (un lift > 0 décale l'ancre, signalé).
    anchor_level = params["black_lift"] + (1.0 - params["black_lift"]) \
        * _curve_level(params["_anchor_t"] * exposure, params, source)
    anchor_error = anchor_level - params["target_white_level"]

    warnings = []
    if over_peak:
        warnings.append("pixels_over_declared_peak")
    if out_of_gamut:
        warnings.append("out_of_gamut_after_matrix")
    if clipped_high / n > 0.05:
        warnings.append("highlight_clipping_over_5pct")
    if abs(anchor_error) > 0.02:
        warnings.append("anchor_error_over_0_02")

    sorted_nits = sorted(luma_nits_all)
    sorted_encoded = sorted(encoded_luma_all)
    public_params = {k: v for k, v in params.items()
                     if not k.startswith("_")}
    return {
        "schema": SCHEMA,
        "source": {k: (_round(v, 3) if isinstance(v, float) else v)
                   for k, v in source.items()},
        "target": {k: (_round(v, 3) if isinstance(v, float) else v)
                   for k, v in target.items()},
        "tonemap": public_params,
        "width": width,
        "height": valid["height"],
        "curve_samples": curve,
        "anchor": {
            "reference_white_nits": _round(
                source["reference_white_nits"], 3),
            "target_white_level_declared": params["target_white_level"],
            "target_white_level_actual": _round(anchor_level),
            "error": _round(anchor_error),
        },
        "scopes_before": {
            "unit": "luma_nits_and_pq_code",
            "mean_luma_nits": _round(sum_nits / n, 3),
            "p95_luma_nits": _round(_percentile(sorted_nits, 95), 3),
            "p99_luma_nits": _round(_percentile(sorted_nits, 99), 3),
            "max_luma_nits": _round(sorted_nits[-1], 3),
            "over_declared_peak_pct": _round(over_peak / n * 100.0, 3),
            "over_reference_white_pct": _round(
                over_reference / n * 100.0, 3),
            "histogram_pq_code": {
                "bins": HIST_BINS,
                "luma_fractions": [_round(c / n) for c in hist_before],
            },
            "waveform_pq_code_max_pct": [
                _round(v, 3) for v in wave_before_max],
        },
        "scopes_after": {
            "unit": "encoded_sdr_luma",
            "mean_encoded_luma": _round(sum_encoded / n),
            "p95_encoded_luma": _round(_percentile(sorted_encoded, 95)),
            "max_encoded_luma": _round(sorted_encoded[-1]),
            "clipped_low_pct": _round(clipped_low / n * 100.0, 3),
            "clipped_high_pct": _round(clipped_high / n * 100.0, 3),
            "out_of_gamut_pct": _round(out_of_gamut / n * 100.0, 3),
            "gamut_touched_pct": _round(gamut_touched / n * 100.0, 3),
            "clipped_channel_count": clipped_channels,
            "histogram_encoded_luma": {
                "bins": HIST_BINS,
                "luma_fractions": [_round(c / n) for c in hist_after],
            },
            "waveform_columns": columns,
            "waveform_luma_min_pct": [_round(c["min"], 3)
                                      for c in wave_after],
            "waveform_luma_max_pct": [_round(c["max"], 3)
                                      for c in wave_after],
            "waveform_luma_mean_pct": [
                _round(c["sum"] / c["count"], 3) for c in wave_after],
        },
        "warnings": warnings,
    }
