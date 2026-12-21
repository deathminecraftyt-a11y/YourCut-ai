"""Contrat simulé « courbes couleur pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA envoie pour régler des courbes RGB et ce
qu'elle reçoit en aperçu, AVANT tout branchement moteur (matrice 1320,
lignes 439 « Courbes RGB » et 440 « Courbes de luminance » : codées
côté FilmCraft, non prouvées côté IA). Aucun pixel n'est lu ni produit :
l'aperçu est un échantillonnage borné de la fonction de transfert et,
en option, la transformation de sondes RGB synthétiques plafonnées.

Contrat borné et monotone :
- canaux dans un ensemble fermé : master, red, green, blue ;
- par canal, 2 à 16 points {x, y} avec x, y dans [0, 1], premier
  x = 0 et dernier x = 1 (domaine ancré : aucune extrapolation),
  x strictement croissant avec écart minimal 1/255 (un pas 8 bits),
  y non décroissant (courbe monotone : jamais d'inversion de tons) ;
- interpolation cubique monotone de Fritsch-Carlson : passe par les
  points, ne dépasse jamais les y des extrémités d'un segment ;
- ordre de composition déclaré : master d'abord, puis le canal.

Règles fail-closed : schéma fermé, espace couleur déclaré obligatoire
(même ensemble fermé que le contrat scopes), toute valeur NaN/Inf,
booléenne, non numérique, hors [0, 1], tout point dupliqué, toute
descente en y = refus de toute la demande avec code stable. Rien
n'est corrigé, trié, écrêté ni remplacé par un défaut en silence.

Voir docs/catalogue/color-curves-sim.md.
"""

from __future__ import annotations

import math

SCHEMA = "yourcut.color-curves/1"
PREVIEW_SCHEMA = "yourcut.color-curves-preview/1"
INTERPOLATION = "monotone_cubic"

CHANNELS = ("master", "red", "green", "blue")
# Même ensemble fermé que color_scope_contract_sim : les noms sont des
# étiquettes du contrat (dans quel espace la courbe s'applique), pas
# des transformations OCIO/ACES.
COLOR_SPACES = ("srgb", "rec709", "linear_rec709", "rec2020_pq",
                "acescg", "aces2065_1")

MIN_POINTS = 2
MAX_POINTS = 16
MIN_X_GAP = 1.0 / 255.0
DEFAULT_SAMPLE_COUNT = 17
MIN_SAMPLE_COUNT = 2
MAX_SAMPLE_COUNT = 65
MAX_PROBES = 32

_REQUEST_KEYS = {"schema", "color_space", "interpolation", "channels",
                 "sample_count", "probes"}
_POINT_KEYS = {"x", "y"}


class CurveContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise CurveContractError(code, message)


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


def _unit_number(value, code, what):
    number = _finite_number(value, code, what)
    if number < 0.0 or number > 1.0:
        _refuse(code, f"{what}: {number} hors [0, 1]")
    return number


def _validate_points(raw, channel):
    """Valide les points d'un canal, retourne [(x, y), ...] normalisés."""
    what = f"channels.{channel}"
    if not isinstance(raw, list):
        _refuse("points_invalid", f"{what}: liste de points attendue")
    if len(raw) < MIN_POINTS:
        _refuse("too_few_points",
                f"{what}: {len(raw)} point(s), minimum {MIN_POINTS}")
    if len(raw) > MAX_POINTS:
        _refuse("too_many_points",
                f"{what}: {len(raw)} points, maximum {MAX_POINTS}")
    points = []
    for index, raw_point in enumerate(raw):
        pwhat = f"{what}[{index}]"
        if not isinstance(raw_point, dict):
            _refuse("point_invalid", f"{pwhat}: objet {{x, y}} attendu")
        unknown = set(raw_point) - _POINT_KEYS
        if unknown:
            _refuse("unknown_keys", f"{pwhat}: clés inconnues {sorted(unknown)}")
        if set(raw_point) != _POINT_KEYS:
            _refuse("point_invalid", f"{pwhat}: x et y obligatoires")
        x = _unit_number(raw_point["x"], "x_out_of_range", f"{pwhat}.x")
        y = _unit_number(raw_point["y"], "y_out_of_range", f"{pwhat}.y")
        points.append((x, y))
    if points[0][0] != 0.0 or points[-1][0] != 1.0:
        _refuse("endpoints_not_anchored",
                f"{what}: premier x = 0 et dernier x = 1 obligatoires "
                f"(reçu {points[0][0]} … {points[-1][0]})")
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x1 <= x0:
            _refuse("x_not_increasing",
                    f"{what}: x doit croître strictement ({x0} puis {x1})")
        # Tolérance 1e-12 : un écart exactement 1/255 calculé en
        # flottant (0,5 + 1/255 − 0,5) tombe un epsilon sous le seuil.
        if x1 - x0 < MIN_X_GAP - 1e-12:
            _refuse("x_gap_too_small",
                    f"{what}: écart x {x1 - x0:.6f} < 1/255 entre "
                    f"{x0} et {x1}")
        if y1 < y0:
            _refuse("y_not_monotone",
                    f"{what}: y ne doit jamais descendre ({y0} puis {y1})")
    return points


def _validate_probes(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        _refuse("probes_invalid", "probes: liste de triplets RGB attendue")
    if len(raw) > MAX_PROBES:
        _refuse("too_many_probes",
                f"probes: {len(raw)} sondes, maximum {MAX_PROBES}")
    probes = []
    for index, raw_probe in enumerate(raw):
        if not isinstance(raw_probe, list) or len(raw_probe) != 3:
            _refuse("probes_invalid",
                    f"probes[{index}]: triplet [r, g, b] attendu")
        probes.append(tuple(
            _unit_number(value, "probe_out_of_range",
                         f"probes[{index}][{component}]")
            for component, value in enumerate(raw_probe)))
    return probes


def validate_curves(request):
    """Valide une demande de courbes, retourne la forme normalisée.

    Ne mute pas l'entrée. Tout écart au contrat lève CurveContractError
    avec un code stable ; rien n'est réparé en silence.
    """
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        _refuse("unknown_keys", f"clés inconnues {sorted(unknown)}")
    if request.get("schema") != SCHEMA:
        _refuse("schema_mismatch",
                f"schema: {SCHEMA!r} attendu, reçu {request.get('schema')!r}")
    color_space = request.get("color_space")
    if color_space is None:
        _refuse("missing_color_space",
                "color_space obligatoire : aucun défaut implicite")
    if color_space not in COLOR_SPACES:
        _refuse("unknown_color_space",
                f"color_space inconnu: {color_space!r} "
                f"(ensemble fermé {list(COLOR_SPACES)})")
    interpolation = request.get("interpolation", INTERPOLATION)
    if interpolation != INTERPOLATION:
        _refuse("unsupported_interpolation",
                f"interpolation {interpolation!r} non supportée : "
                f"seul {INTERPOLATION!r} est au contrat")
    raw_channels = request.get("channels")
    if not isinstance(raw_channels, dict) or not raw_channels:
        _refuse("missing_channels",
                "channels: objet non vide attendu (au moins un canal)")
    unknown_channels = set(raw_channels) - set(CHANNELS)
    if unknown_channels:
        _refuse("unknown_channel",
                f"canaux inconnus {sorted(unknown_channels)} "
                f"(ensemble fermé {list(CHANNELS)})")
    channels = {name: _validate_points(raw_channels[name], name)
                for name in CHANNELS if name in raw_channels}
    sample_count = request.get("sample_count", DEFAULT_SAMPLE_COUNT)
    if isinstance(sample_count, bool) or not isinstance(sample_count, int):
        _refuse("sample_count_invalid",
                "sample_count: entier attendu")
    if not MIN_SAMPLE_COUNT <= sample_count <= MAX_SAMPLE_COUNT:
        _refuse("sample_count_invalid",
                f"sample_count {sample_count} hors "
                f"[{MIN_SAMPLE_COUNT}, {MAX_SAMPLE_COUNT}]")
    return {
        "color_space": color_space,
        "channels": channels,
        "sample_count": sample_count,
        "probes": _validate_probes(request.get("probes")),
    }


def _derivatives(points):
    """Dérivées Fritsch-Carlson garantissant la monotonie du cubique."""
    secants = [(y1 - y0) / (x1 - x0)
               for (x0, y0), (x1, y1) in zip(points, points[1:])]
    derivatives = [secants[0]]
    derivatives.extend((a + b) / 2.0
                       for a, b in zip(secants, secants[1:]))
    derivatives.append(secants[-1])
    for index, secant in enumerate(secants):
        if secant == 0.0:
            derivatives[index] = 0.0
            derivatives[index + 1] = 0.0
            continue
        alpha = derivatives[index] / secant
        beta = derivatives[index + 1] / secant
        norm = alpha * alpha + beta * beta
        if norm > 9.0:
            tau = 3.0 / math.sqrt(norm)
            derivatives[index] = tau * alpha * secant
            derivatives[index + 1] = tau * beta * secant
    return derivatives


def _evaluate(points, derivatives, x):
    """Évalue le cubique monotone en x ∈ [0, 1] (déjà validé)."""
    for index in range(len(points) - 1):
        x0, y0 = points[index]
        x1, y1 = points[index + 1]
        if x <= x1 or index == len(points) - 2:
            h = x1 - x0
            t = (x - x0) / h
            t2 = t * t
            t3 = t2 * t
            return ((2 * t3 - 3 * t2 + 1) * y0
                    + (t3 - 2 * t2 + t) * h * derivatives[index]
                    + (-2 * t3 + 3 * t2) * y1
                    + (t3 - t2) * h * derivatives[index + 1])
    raise AssertionError("inatteignable : domaine ancré [0, 1]")


def evaluate_curve(points, x):
    """Évalue une courbe validée (liste de dicts {x, y}) en x ∈ [0, 1].

    Même validation fail-closed que le contrat complet : une courbe
    non monotone ou non ancrée est refusée, jamais évaluée.
    """
    validated = _validate_points(points, "curve")
    value = _unit_number(x, "x_out_of_range", "x")
    return _evaluate(validated, _derivatives(validated), value)


def _channel_preview(points, sample_count):
    derivatives = _derivatives(points)
    samples = []
    for step in range(sample_count):
        x = step / (sample_count - 1)
        samples.append([_round(x),
                        _round(_evaluate(points, derivatives, x))])
    secants = [(y1 - y0) / (x1 - x0)
               for (x0, y0), (x1, y1) in zip(points, points[1:])]
    return {
        "points": [[_round(x), _round(y)] for x, y in points],
        "samples": samples,
        "stats": {
            "point_count": len(points),
            "min_segment_slope": _round(min(secants)),
            "max_segment_slope": _round(max(secants)),
            "identity_max_deviation": _round(
                max(abs(y - x) for x, y in points)),
            "lifts_black": points[0][1] > 0.0,
            "crushes_white": points[-1][1] < 1.0,
            "is_identity": all(y == x for x, y in points),
        },
    }


def preview_curves(request):
    """Aperçu borné d'une demande de courbes, sans aucun rendu.

    Retourne, par canal demandé, les points normalisés, un
    échantillonnage régulier de la fonction de transfert
    (sample_count ∈ [2, 65], défaut 17) et des statistiques ; plus,
    si des sondes RGB sont fournies (≤ 32), leur transformation
    composée master → canal (canal absent = identité pour ce canal).
    La taille de la sortie est bornée indépendamment de l'entrée.
    """
    valid = validate_curves(request)
    channels = valid["channels"]
    prepared = {name: (points, _derivatives(points))
                for name, points in channels.items()}
    result = {
        "schema": PREVIEW_SCHEMA,
        "color_space": valid["color_space"],
        "interpolation": INTERPOLATION,
        "composition_order": ["master", "channel"],
        "channels": {name: _channel_preview(points, valid["sample_count"])
                     for name, points in channels.items()},
    }
    if valid["probes"]:
        probes = []
        for probe in valid["probes"]:
            transformed = []
            for component, channel in enumerate(("red", "green", "blue")):
                value = probe[component]
                if "master" in prepared:
                    points, derivatives = prepared["master"]
                    value = _evaluate(points, derivatives, value)
                if channel in prepared:
                    points, derivatives = prepared[channel]
                    value = _evaluate(points, derivatives, value)
                transformed.append(_round(value))
            probes.append({
                "in": [_round(value) for value in probe],
                "out": transformed,
            })
        result["probes"] = probes
    return result
