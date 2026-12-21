"""Contrat déclaratif « analyse netteté/flou et exposition IA ».

Prototype logique pure : aucun pixel n'est lu, aucune mesure réelle
n'est prétendue. L'hôte déclare des métriques déjà calculées ailleurs
(score de netteté, luminance moyenne, percentiles, fractions écrêtées
noir/blanc, niveau de bruit) ; ce module vérifie leur cohérence,
calcule des agrégats exacts et un verdict de revue, puis propose des
recommandations de revue humaine. Rien n'est corrigé, supprimé ni
publié : la sortie est une proposition seulement.

Confiance : les métriques sont « déclaré non vérifié ». Un verdict
revendiqué par l'appelant n'est jamais cru : il est recalculé, et un
désaccord est refusé (``claimed_verdict_mismatch``).

Exactitude : toutes les métriques et tous les seuils sont des
rationnels exacts dans [0, 1], écrits ``"num/den"`` (ou l'entier
strict 0/1). Les flottants sont refusés partout : aucune décision ne
dépend d'un arrondi binaire. Les sorties rationnelles sont des
chaînes canoniques réduites ``"num/den"`` ; aucun flottant n'est émis.

Fail-closed : champs inconnus, chemins, demandes de correction ou de
suppression automatique, booléens déguisés, fractions hors [0, 1],
percentiles incohérents, échantillons dupliqués ou non monotones,
dimensions incohérentes : refus nommé, aucun résultat partiel.

Les seuils des profils sont provisoires et à calibrer sur de vrais
médias avant tout branchement produit. Voir
docs/catalogue/sharpness-exposure-sim.md.
"""

from __future__ import annotations

import json
import re
from fractions import Fraction

SCHEMA = "yourcut.sharpness-exposure/1"

# Bornes anti-abus.
MAX_SAMPLES = 512
MAX_ASSET_ID_LENGTH = 64
MAX_LABEL_LENGTH = 80
MAX_STRING_LENGTH = 256
MAX_JSON_BYTES = 262144
MAX_NODES = 20000
MAX_DEPTH = 8
MAX_WARNINGS = 16
MAX_RECOMMENDATIONS = 8
MAX_WARNING_INDICES = 20
MIN_DIMENSION = 16
MAX_DIMENSION = 16384
MAX_PIXELS = 67108864
MAX_ASPECT_RATIO = 32
MAX_FRAME_COUNT = 10000000
MAX_SAMPLE_INDEX = 9999999
MAX_RATIONAL_PART = 1000000
MIN_VIDEO_SAMPLES_FOR_COVERAGE = 3

ASSET_KINDS = ("image", "video")
VERDICTS = ("safe", "uncertain", "unsafe")

# Paires espace couleur / gamma déclarées cohérentes (étiquettes du
# contrat, aucune transformation réelle).
COLOR_GAMMA_PAIRS = {
    "srgb": ("srgb",),
    "rec709": ("gamma22", "gamma24"),
    "rec2020_pq": ("pq",),
    "rec2020_hlg": ("hlg",),
    "acescg": ("linear",),
    "linear_srgb": ("linear",),
}
COLOR_SPACES = tuple(COLOR_GAMMA_PAIRS)
GAMMAS = ("srgb", "gamma22", "gamma24", "pq", "hlg", "linear")

# Profils fermés, seuils provisoires à calibrer (voir doc).
PROFILES = {
    "standard_review": {
        "sharpness_min": Fraction(2, 5),
        "luminance_min": Fraction(3, 20),
        "luminance_max": Fraction(17, 20),
        "clip_black_max": Fraction(1, 20),
        "clip_white_max": Fraction(1, 20),
        "noise_max": Fraction(3, 10),
        "max_flagged_fraction": Fraction(1, 4),
    },
    "strict_review": {
        "sharpness_min": Fraction(3, 5),
        "luminance_min": Fraction(1, 5),
        "luminance_max": Fraction(4, 5),
        "clip_black_max": Fraction(1, 50),
        "clip_white_max": Fraction(1, 50),
        "noise_max": Fraction(1, 5),
        "max_flagged_fraction": Fraction(1, 10),
    },
    "lenient_review": {
        "sharpness_min": Fraction(1, 4),
        "luminance_min": Fraction(1, 10),
        "luminance_max": Fraction(9, 10),
        "clip_black_max": Fraction(1, 10),
        "clip_white_max": Fraction(1, 10),
        "noise_max": Fraction(9, 20),
        "max_flagged_fraction": Fraction(1, 2),
    },
}

_THRESHOLD_KEYS = {
    "sharpness_min", "luminance_min", "luminance_max",
    "clip_black_max", "clip_white_max", "noise_max",
    "max_flagged_fraction",
}
_REQUEST_KEYS = {"schema", "asset", "samples", "profile", "thresholds",
                 "claimed_verdict"}
_ASSET_KEYS = {"asset_id", "kind", "width", "height", "color_space",
               "gamma", "label", "frame_count"}
_SAMPLE_KEYS = {"index", "sharpness", "mean_luminance",
                "luminance_p05", "luminance_p50", "luminance_p95",
                "clip_black_fraction", "clip_white_fraction",
                "noise_level"}
_METRIC_KEYS = ("sharpness", "mean_luminance", "luminance_p05",
                "luminance_p50", "luminance_p95", "clip_black_fraction",
                "clip_white_fraction", "noise_level")

_ASSET_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_RATIONAL_RE = re.compile(r"^(0|[1-9][0-9]{0,6})(?:/([1-9][0-9]{0,6}))?$")
_KEY_TOKEN_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")

# Jetons de clé interdits : chemins et actions automatiques. La
# découpe en jetons évite les faux positifs ("profile" contient
# "file" mais reste un seul jeton légitime).
_FORBIDDEN_KEY_TOKENS = {
    "path", "url", "uri", "file", "delete", "deletion", "remove",
    "erase", "destroy", "overwrite", "publish", "upload", "execute",
    "command", "shell", "correct", "correction", "apply",
    "autocorrect",
}
_PATH_KEY_TOKENS = {"path", "url", "uri", "file"}

# Seuils internes des avertissements doux (provisoires, documentés).
_LOW_DYNAMIC_RANGE = Fraction(1, 20)
_LUMINANCE_SKEW = Fraction(2, 5)


class SharpnessExposureError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise SharpnessExposureError(code, message)


def _fmt(value: Fraction) -> str:
    """Rationnel canonique réduit, toujours ``num/den``."""
    return f"{value.numerator}/{value.denominator}"


def _prescan(node, depth, counter):
    """Types JSON stricts, bornes, clés interdites. Aucun flottant,
    aucun booléen (le contrat n'a aucun champ booléen en entrée)."""
    counter[0] += 1
    if counter[0] > MAX_NODES:
        _refuse("request_too_large", f"plus de {MAX_NODES} noeuds")
    if depth > MAX_DEPTH:
        _refuse("request_too_deep", f"profondeur > {MAX_DEPTH}")
    if isinstance(node, bool):
        _refuse("boolean_not_allowed",
                "aucun booléen accepté (booléen déguisé en nombre ?)")
    if isinstance(node, float):
        _refuse("float_not_allowed",
                "flottant refusé : rationnel exact \"num/den\" attendu")
    if node is None:
        return
    if isinstance(node, int):
        # Borne avant toute sérialisation : un entier géant ferait
        # échouer json.dumps hors contrat (ValueError non nommé).
        if abs(node) > 10 ** 12:
            _refuse("integer_out_of_range", "entier hors bornes du contrat")
        return
    if isinstance(node, str):
        if len(node) > MAX_STRING_LENGTH:
            _refuse("string_too_long",
                    f"chaîne > {MAX_STRING_LENGTH} caractères")
        if any(ord(c) < 32 or ord(c) == 127
               or 0xD800 <= ord(c) <= 0xDFFF for c in node):
            _refuse("string_invalid",
                    "caractère de contrôle ou surrogate refusé")
        return
    if isinstance(node, list):
        for item in node:
            _prescan(item, depth + 1, counter)
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("key_invalid", "clés de type chaîne uniquement")
            tokens = {t.lower() for t in _KEY_TOKEN_RE.findall(key)}
            bad = tokens & _FORBIDDEN_KEY_TOKENS
            if bad:
                if bad & _PATH_KEY_TOKENS:
                    _refuse("path_not_allowed",
                            f"clé {key!r} : aucun chemin/URL accepté")
                _refuse("forbidden_action",
                        f"clé {key!r} : aucune action automatique "
                        "(correction/suppression/publication) acceptée")
            _prescan(value, depth + 1, counter)
        return
    _refuse("type_not_allowed",
            f"type {type(node).__name__} refusé : JSON strict attendu")


def _check_keys(obj, allowed, required, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")
    missing = required - set(obj)
    if missing:
        _refuse("missing_keys", f"{what}: clés manquantes {sorted(missing)}")


def _strict_int(value, code, what, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse(code, f"{what}: entier strict attendu")
    if not lo <= value <= hi:
        _refuse(code, f"{what}: hors [{lo}, {hi}]")
    return value


def _rational(value, what):
    """Rationnel exact dans [0, 1] : entier 0/1 ou chaîne num/den."""
    if isinstance(value, bool):
        _refuse("boolean_not_allowed", f"{what}: booléen refusé")
    if isinstance(value, int):
        if value not in (0, 1):
            _refuse("metric_out_of_range",
                    f"{what}: entier {value} hors [0, 1] ; "
                    "utiliser \"num/den\"")
        return Fraction(value)
    if isinstance(value, str):
        match = _RATIONAL_RE.match(value)
        if not match:
            _refuse("metric_invalid",
                    f"{what}: rationnel \"num/den\" attendu, "
                    f"reçu {value!r}")
        num = int(match.group(1))
        den = int(match.group(2)) if match.group(2) else 1
        if num > MAX_RATIONAL_PART or den > MAX_RATIONAL_PART:
            _refuse("metric_invalid",
                    f"{what}: numérateur/dénominateur > "
                    f"{MAX_RATIONAL_PART}")
        if num > den:
            _refuse("metric_out_of_range", f"{what}: {value} hors [0, 1]")
        return Fraction(num, den)
    _refuse("metric_invalid",
            f"{what}: rationnel \"num/den\" attendu, "
            f"reçu {type(value).__name__}")


def _validate_asset(asset):
    _check_keys(asset, _ASSET_KEYS,
                {"asset_id", "kind", "width", "height", "color_space",
                 "gamma"}, "asset")
    asset_id = asset["asset_id"]
    if (not isinstance(asset_id, str)
            or not _ASSET_ID_RE.match(asset_id)
            or ".." in asset_id):
        _refuse("asset_id_invalid",
                "asset_id: identifiant opaque "
                "[A-Za-z0-9][A-Za-z0-9._-]{0,63}, sans chemin")
    kind = asset["kind"]
    if kind not in ASSET_KINDS:
        _refuse("kind_invalid", f"kind doit être dans {ASSET_KINDS}")
    width = _strict_int(asset["width"], "dimensions_invalid", "width",
                        MIN_DIMENSION, MAX_DIMENSION)
    height = _strict_int(asset["height"], "dimensions_invalid", "height",
                         MIN_DIMENSION, MAX_DIMENSION)
    if width * height > MAX_PIXELS:
        _refuse("dimensions_invalid",
                f"{width}x{height} > {MAX_PIXELS} pixels déclarés")
    if max(width, height) > MAX_ASPECT_RATIO * min(width, height):
        _refuse("dimensions_invalid",
                f"rapport d'aspect {width}x{height} > "
                f"{MAX_ASPECT_RATIO}:1")
    space = asset["color_space"]
    if space not in COLOR_GAMMA_PAIRS:
        _refuse("unknown_color_space", f"espace couleur inconnu: {space!r}")
    gamma = asset["gamma"]
    if gamma not in GAMMAS:
        _refuse("unknown_gamma", f"gamma inconnu: {gamma!r}")
    if gamma not in COLOR_GAMMA_PAIRS[space]:
        _refuse("color_gamma_incoherent",
                f"{space} incompatible avec gamma {gamma}")
    label = asset.get("label")
    if label is not None:
        if (not isinstance(label, str) or not label.strip()
                or len(label) > MAX_LABEL_LENGTH
                or "/" in label or "\\" in label or ".." in label
                or label.strip().startswith("~")):
            _refuse("label_invalid",
                    f"label: texte borné <= {MAX_LABEL_LENGTH}, "
                    "sans chemin")
        label = label.strip()
    frame_count = asset.get("frame_count")
    if frame_count is not None:
        frame_count = _strict_int(frame_count, "frame_count_invalid",
                                  "frame_count", 1, MAX_FRAME_COUNT)
        if kind == "image" and frame_count != 1:
            _refuse("frame_count_invalid",
                    "image: frame_count doit valoir 1 si déclaré")
    return {"asset_id": asset_id, "kind": kind, "width": width,
            "height": height, "color_space": space, "gamma": gamma,
            "label": label, "frame_count": frame_count}


def _validate_sample(sample, position):
    what = f"samples[{position}]"
    _check_keys(sample, _SAMPLE_KEYS, _SAMPLE_KEYS, what)
    index = _strict_int(sample["index"], "sample_index_invalid",
                        f"{what}.index", 0, MAX_SAMPLE_INDEX)
    metrics = {key: _rational(sample[key], f"{what}.{key}")
               for key in _METRIC_KEYS}
    p05 = metrics["luminance_p05"]
    p50 = metrics["luminance_p50"]
    p95 = metrics["luminance_p95"]
    if not p05 <= p50 <= p95:
        _refuse("percentiles_incoherent",
                f"{what}: p05 <= p50 <= p95 exigé")
    clip_black = metrics["clip_black_fraction"]
    clip_white = metrics["clip_white_fraction"]
    if clip_black + clip_white > 1:
        _refuse("clipping_incoherent",
                f"{what}: fractions écrêtées noir+blanc > 1")
    mean = metrics["mean_luminance"]
    # Cohérences d'extrémité : une moyenne 0/1 ou un écrêtage total
    # force toutes les luminances déclarées.
    if mean == 0 and not (p05 == p50 == p95 == 0 and clip_black == 1):
        _refuse("metrics_incoherent",
                f"{what}: luminance moyenne 0 mais percentiles/"
                "écrêtage noir incohérents")
    if mean == 1 and not (p05 == p50 == p95 == 1 and clip_white == 1):
        _refuse("metrics_incoherent",
                f"{what}: luminance moyenne 1 mais percentiles/"
                "écrêtage blanc incohérents")
    if clip_black == 1 and not (mean == 0 and p95 == 0):
        _refuse("metrics_incoherent",
                f"{what}: écrêtage noir total mais luminance non nulle")
    if clip_white == 1 and not (mean == 1 and p05 == 1):
        _refuse("metrics_incoherent",
                f"{what}: écrêtage blanc total mais luminance < 1")
    # Bornes exactes : les pixels écrêtés noir contribuent 0, les
    # écrêtés blanc contribuent 1, les autres sont dans [0, 1].
    if not clip_white <= mean <= 1 - clip_black:
        _refuse("metrics_incoherent",
                f"{what}: luminance moyenne hors "
                "[clip_white, 1 - clip_black]")
    # Un écrêtage majoritaire force la médiane (et p95/p05 au-delà
    # de 19/20), quelle que soit la définition de percentile.
    if clip_black > Fraction(1, 2) and p50 != 0:
        _refuse("metrics_incoherent",
                f"{what}: écrêtage noir majoritaire mais p50 != 0")
    if clip_white > Fraction(1, 2) and p50 != 1:
        _refuse("metrics_incoherent",
                f"{what}: écrêtage blanc majoritaire mais p50 != 1")
    if clip_black > Fraction(19, 20) and p95 != 0:
        _refuse("metrics_incoherent",
                f"{what}: écrêtage noir > 19/20 mais p95 != 0")
    if clip_white > Fraction(19, 20) and p05 != 1:
        _refuse("metrics_incoherent",
                f"{what}: écrêtage blanc > 19/20 mais p05 != 1")
    return {"index": index, **metrics}


def _validate_thresholds(raw):
    _check_keys(raw, _THRESHOLD_KEYS, _THRESHOLD_KEYS, "thresholds")
    t = {key: _rational(raw[key], f"thresholds.{key}")
         for key in _THRESHOLD_KEYS}
    bounds = {
        # (min exclusif?, max exclusif?) encodés par comparaisons.
        "sharpness_min": (Fraction(0), Fraction(1)),
        "luminance_min": (Fraction(0), Fraction(1)),
        "luminance_max": (Fraction(0), Fraction(1)),
        "clip_black_max": (Fraction(0), Fraction(1)),
        "clip_white_max": (Fraction(0), Fraction(1)),
        "noise_max": (Fraction(0), Fraction(1)),
        "max_flagged_fraction": (Fraction(0), Fraction(1)),
    }
    for key, (lo, hi) in bounds.items():
        value = t[key]
        # Bornes ouvertes : un seuil à 0 ou 1 rendrait le critère
        # toujours vrai ou toujours faux, donc trompeur.
        if key in ("clip_black_max", "clip_white_max"):
            ok = lo <= value < hi
        elif key == "max_flagged_fraction":
            ok = lo <= value < hi
        elif key == "sharpness_min":
            ok = lo < value <= hi
        else:
            ok = lo < value < hi
        if not ok:
            _refuse("threshold_out_of_range",
                    f"thresholds.{key}={_fmt(value)} hors bornes utiles")
    if not t["luminance_min"] < t["luminance_max"]:
        _refuse("thresholds_incoherent",
                "luminance_min doit être < luminance_max")
    return t


def _validate_request(request):
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    _prescan(request, 0, [0])
    encoded = json.dumps(request, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_JSON_BYTES:
        _refuse("request_too_large",
                f"JSON > {MAX_JSON_BYTES} octets")
    _check_keys(request, _REQUEST_KEYS,
                {"schema", "asset", "samples"}, "demande")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    asset = _validate_asset(request["asset"])

    profile = request.get("profile")
    raw_thresholds = request.get("thresholds")
    if (profile is None) == (raw_thresholds is None):
        _refuse("profile_or_thresholds_required",
                "exactement un de profile / thresholds")
    if profile is not None:
        if profile not in PROFILES:
            _refuse("unknown_profile",
                    f"profil inconnu: {profile!r} ; "
                    f"profils fermés: {sorted(PROFILES)}")
        thresholds = dict(PROFILES[profile])
    else:
        thresholds = _validate_thresholds(raw_thresholds)

    claimed = request.get("claimed_verdict")
    if claimed is not None and claimed not in VERDICTS:
        _refuse("claimed_verdict_invalid",
                f"claimed_verdict doit être dans {VERDICTS}")

    samples_raw = request["samples"]
    if not isinstance(samples_raw, list) or not samples_raw:
        _refuse("samples_invalid", "samples: liste non vide attendue")
    if len(samples_raw) > MAX_SAMPLES:
        _refuse("too_many_samples",
                f"{len(samples_raw)} échantillons > {MAX_SAMPLES}")
    if asset["kind"] == "image" and len(samples_raw) != 1:
        _refuse("sample_count_invalid",
                "image: exactement 1 échantillon déclaré")
    if (asset["frame_count"] is not None
            and len(samples_raw) > asset["frame_count"]):
        _refuse("sample_count_invalid",
                "plus d'échantillons que de frames déclarées")
    samples = [_validate_sample(s, i) for i, s in enumerate(samples_raw)]
    if asset["kind"] == "image" and samples[0]["index"] != 0:
        _refuse("sample_index_invalid",
                "image: l'unique échantillon doit porter l'index 0")
    for prev, cur in zip(samples, samples[1:]):
        if cur["index"] == prev["index"]:
            _refuse("duplicate_sample_index",
                    f"index d'échantillon dupliqué: {cur['index']}")
        if cur["index"] < prev["index"]:
            _refuse("sample_index_not_monotonic",
                    "index d'échantillons strictement croissants exigés")
    if asset["frame_count"] is not None:
        for sample in samples:
            if sample["index"] >= asset["frame_count"]:
                _refuse("sample_index_out_of_range",
                        f"index {sample['index']} >= frame_count "
                        f"{asset['frame_count']}")
    return {"asset": asset, "samples": samples, "profile": profile,
            "thresholds": thresholds, "claimed_verdict": claimed}


def _sample_flags(sample, t):
    """Drapeaux fermés d'un échantillon + sévérité exacte.

    Sévérité = somme des dépassements rationnels des seuils (plus les
    dépassements doux dynamique/skew). Un échantillon est « dur »
    (hard) si un critère dépasse la moitié du chemin vers l'extrême.
    """
    flags = []
    severity = Fraction(0)
    hard = False

    if sample["sharpness"] < t["sharpness_min"]:
        flags.append("blurry")
        severity += t["sharpness_min"] - sample["sharpness"]
        hard = hard or sample["sharpness"] < t["sharpness_min"] / 2
    mean = sample["mean_luminance"]
    if mean < t["luminance_min"]:
        flags.append("underexposed")
        severity += t["luminance_min"] - mean
        hard = hard or mean < t["luminance_min"] / 2
    elif mean > t["luminance_max"]:
        flags.append("overexposed")
        severity += mean - t["luminance_max"]
        hard = hard or mean > (1 + t["luminance_max"]) / 2
    for key, flag, limit_key in (
            ("clip_black_fraction", "black_clipping", "clip_black_max"),
            ("clip_white_fraction", "white_clipping", "clip_white_max"),
            ("noise_level", "noisy", "noise_max")):
        if sample[key] > t[limit_key]:
            flags.append(flag)
            severity += sample[key] - t[limit_key]
            hard = hard or sample[key] >= (1 + t[limit_key]) / 2

    soft = []
    spread = sample["luminance_p95"] - sample["luminance_p05"]
    if spread < _LOW_DYNAMIC_RANGE:
        soft.append("low_dynamic_range")
        severity += _LOW_DYNAMIC_RANGE - spread
    skew = abs(mean - sample["luminance_p50"])
    if skew > _LUMINANCE_SKEW:
        soft.append("luminance_skew")
        severity += skew - _LUMINANCE_SKEW
    return sorted(flags), sorted(soft), severity, hard


def _aggregate(values):
    # Pas de moyenne : la somme de 512 rationnels à dénominateurs
    # premiers distincts ferait exploser le dénominateur exact
    # (sortie énorme, calcul coûteux). Min/médiane/max restent exacts
    # et bornés par les dénominateurs d'entrée.
    ordered = sorted(values)
    n = len(ordered)
    if n % 2:
        median = ordered[n // 2]
    else:
        median = (ordered[n // 2 - 1] + ordered[n // 2]) / 2
    return {"min": _fmt(ordered[0]), "median": _fmt(median),
            "max": _fmt(ordered[-1])}


_FLAG_TO_WARNING = {
    "blurry": "blurry_samples",
    "underexposed": "underexposed_samples",
    "overexposed": "overexposed_samples",
    "black_clipping": "black_clipping_samples",
    "white_clipping": "white_clipping_samples",
    "noisy": "noisy_samples",
}
_WARNING_TO_RECOMMENDATIONS = {
    "blurry_samples": ("verify_focus",),
    "underexposed_samples": ("verify_exposure",),
    "overexposed_samples": ("verify_exposure",),
    "black_clipping_samples": ("check_source_clipping",
                               "verify_exposure"),
    "white_clipping_samples": ("check_source_clipping",
                               "verify_exposure"),
    "noisy_samples": ("check_source_noise",),
    "low_dynamic_range": ("verify_exposure",),
    "luminance_skew": ("verify_exposure",),
    "insufficient_sample_coverage": ("provide_more_declared_samples",),
    "hard_failure_samples": ("consider_alternative_source",),
    "flagged_fraction_exceeded": ("consider_alternative_source",),
}


def _warning(code, indices):
    indices = sorted(indices)
    return {"code": code,
            "sample_count": len(indices),
            "sample_indices": indices[:MAX_WARNING_INDICES],
            "sample_indices_total": len(indices),
            "truncated": len(indices) > MAX_WARNING_INDICES}


def analyze_sharpness_exposure(request):
    """Verdict de revue calculé sur métriques déclarées seulement.

    Ne mute pas ``request`` ; deux appels identiques donnent des
    résultats égaux et indépendants. Voir le docstring du module.
    """
    valid = _validate_request(request)
    asset, samples, t = valid["asset"], valid["samples"], valid["thresholds"]
    n = len(samples)

    per_sample = []
    for sample in samples:
        flags, soft, severity, hard = _sample_flags(sample, t)
        per_sample.append({"sample": sample, "flags": flags,
                           "soft": soft, "severity": severity,
                           "hard": hard})

    flagged = [p for p in per_sample if p["flags"]]
    flagged_fraction = Fraction(len(flagged), n)
    hard_indices = [p["sample"]["index"] for p in per_sample if p["hard"]]
    # Une proportion ne peut pas être établie par un seul échantillon :
    # un échantillon unique modérément signalé reste "uncertain".
    fraction_exceeded = (len(flagged) >= 2
                         and flagged_fraction > t["max_flagged_fraction"])

    warnings_by_code = {}
    for p in per_sample:
        for flag in p["flags"]:
            code = _FLAG_TO_WARNING[flag]
            warnings_by_code.setdefault(code, []).append(
                p["sample"]["index"])
        for soft in p["soft"]:
            warnings_by_code.setdefault(soft, []).append(
                p["sample"]["index"])
    if asset["kind"] == "video" and n < MIN_VIDEO_SAMPLES_FOR_COVERAGE:
        warnings_by_code["insufficient_sample_coverage"] = [
            s["index"] for s in samples]
    if hard_indices:
        warnings_by_code["hard_failure_samples"] = hard_indices
    if fraction_exceeded:
        warnings_by_code["flagged_fraction_exceeded"] = [
            p["sample"]["index"] for p in flagged]
    warnings = [_warning(code, warnings_by_code[code])
                for code in sorted(warnings_by_code)][:MAX_WARNINGS]

    if hard_indices or fraction_exceeded:
        verdict = "unsafe"
    elif warnings:
        verdict = "uncertain"
    else:
        verdict = "safe"

    claimed = valid["claimed_verdict"]
    if claimed is not None and claimed != verdict:
        _refuse("claimed_verdict_mismatch",
                f"verdict revendiqué {claimed!r} contredit par les "
                f"métriques déclarées (calculé: {verdict!r}) ; "
                "aucun résultat partiel émis")

    criteria = {}
    for flag, threshold_key in (
            ("blurry", "sharpness_min"),
            ("underexposed", "luminance_min"),
            ("overexposed", "luminance_max"),
            ("black_clipping", "clip_black_max"),
            ("white_clipping", "clip_white_max"),
            ("noisy", "noise_max")):
        count = sum(1 for p in per_sample if flag in p["flags"])
        criteria[flag] = {
            "threshold": _fmt(t[threshold_key]),
            "flagged_count": count,
            "flagged_fraction": _fmt(Fraction(count, n)),
        }

    # Pire échantillon : plus de drapeaux, puis sévérité exacte la
    # plus grande, puis plus petit index (itération croissante, >).
    worst = per_sample[0]
    for p in per_sample[1:]:
        if (len(p["flags"]), p["severity"]) > (
                len(worst["flags"]), worst["severity"]):
            worst = p

    recommendation_codes = set()
    for warning in warnings:
        recommendation_codes.update(
            _WARNING_TO_RECOMMENDATIONS.get(warning["code"], ()))
    if verdict in ("uncertain", "unsafe"):
        recommendation_codes.add("human_review_required")
    if verdict == "unsafe":
        recommendation_codes.add("consider_alternative_source")
    recommendations = [
        {"code": code, "applied": False}
        for code in sorted(recommendation_codes)][:MAX_RECOMMENDATIONS]

    return {
        "schema": SCHEMA,
        "asset_id": asset["asset_id"],
        "kind": asset["kind"],
        "label": asset["label"],
        "width": asset["width"],
        "height": asset["height"],
        "color_space": asset["color_space"],
        "gamma": asset["gamma"],
        "frame_count": asset["frame_count"],
        "sample_count": n,
        "profile": valid["profile"],
        "thresholds": {key: _fmt(t[key]) for key in sorted(t)},
        # Confiance explicite : rien n'a été mesuré ici.
        "trust": "declared_unverified",
        "trust_label_fr": "déclaré non vérifié",
        "measurement": "none_declared_metrics_only",
        "verdict": verdict,
        "verdict_source": "computed_from_declared_metrics",
        "claimed_verdict": claimed,
        "flagged_sample_count": len(flagged),
        "flagged_fraction": _fmt(flagged_fraction),
        "aggregates": {
            key: _aggregate([s[key] for s in samples])
            for key in sorted(_METRIC_KEYS)
        },
        "criteria": {key: criteria[key] for key in sorted(criteria)},
        "worst_sample": {
            "index": worst["sample"]["index"],
            "flags": list(worst["flags"]),
            "soft_warnings": list(worst["soft"]),
            "severity": _fmt(worst["severity"]),
            "hard_failure": worst["hard"],
            "metrics": {key: _fmt(worst["sample"][key])
                        for key in sorted(_METRIC_KEYS)},
        },
        "warnings": warnings,
        "warnings_total": len(warnings_by_code),
        "warnings_truncated": len(warnings_by_code) > MAX_WARNINGS,
        "recommendations": recommendations,
        "recommendations_total": len(recommendation_codes),
        "recommendations_truncated":
            len(recommendation_codes) > MAX_RECOMMENDATIONS,
        # Proposition seulement : jamais appliqué, jamais supprimé.
        "proposal_only": True,
        "automatic_actions": [],
        "asset_designated_for_deletion": False,
        "future_correction_requirements": [
            "exact_plan", "preview", "human_approval"],
    }
