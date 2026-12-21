"""Contrat simulé « roues couleur lift/gamma/gain pour IA » — logique pure.

But : définir ce qu'une IA envoie pour régler les trois roues
chromatiques (lift = ombres, gamma = tons moyens, gain = hautes
lumières, fonctionnalité 441 du catalogue) et ce qu'elle reçoit en
aperçu AVANT tout rendu : paramètres normalisés, triplets RGB
effectifs dérivés et avertissements bornés. Aucun pixel n'entre ni
ne sort, aucun moteur n'est appelé : l'aperçu décrit les paramètres,
il ne prouve rien sur une image rendue.

Paramètres (tous obligatoires, aucun défaut implicite) :
- chaque roue : x, y ∈ [-1, 1] avec x²+y² ≤ 1 (position dans le
  disque de la roue ; la magnitude est la saturation du déplacement,
  l'angle la teinte), luma ∈ [-1, 1] (curseur de luminosité associé) ;
- strength ∈ [0, 1] : force globale appliquée aux trois roues ;
- color_space déclaré, ensemble fermé (mêmes étiquettes que le
  contrat scopes) : les triplets dérivés n'ont de sens que dans
  l'espace déclaré, inconnu/absent = refus.

Dérivation de référence (simplifiée, pas le rendu FilmCraft) :
direction RGB opponent de la teinte θ : (cos θ, cos(θ-120°),
cos(θ+120°)) — somme nulle, θ=0 pousse le rouge. Pour chaque canal,
s = strength × (direction × magnitude + luma) / 2 ∈ [-1, 1], puis
lift → offset = s/2 ∈ [-0.5, 0.5], gamma → exposant = 2^(-s)
∈ [0.5, 2], gain → multiplicateur = 2^s ∈ [0.5, 2]. Neutre
(x=y=luma=0 ou strength=0) = identité exacte (0 / 1 / 1).

Refus fail-closed : schéma fermé, clés inconnues, roue ou champ
manquant, booléen/chaîne/NaN/Inf, hors bornes, position hors du
disque — toute la demande est refusée, jamais clampée en silence.
Voir docs/catalogue/color-wheels-sim.md.
"""

from __future__ import annotations

import math

SCHEMA = "yourcut.color-wheels/1"
DIFF_SCHEMA = "yourcut.color-wheels-diff/1"

WHEELS = ("lift", "gamma", "gain")
# Rôle tonal de chaque roue, pour l'aperçu lu par l'IA.
WHEEL_ROLES = {"lift": "shadows", "gamma": "midtones", "gain": "highlights"}

# Mêmes étiquettes fermées que color_scope_contract_sim : étiquettes
# du contrat, pas des transformations OCIO/ACES réelles.
COLOR_SPACES = ("srgb", "rec709", "linear_rec709", "rec2020_pq",
                "acescg", "aces2065_1")

XY_MIN, XY_MAX = -1.0, 1.0
LUMA_MIN, LUMA_MAX = -1.0, 1.0
STRENGTH_MIN, STRENGTH_MAX = 0.0, 1.0
DISK_TOLERANCE = 1e-9
# Seuils d'avertissement de l'aperçu (déterministes, liste bornée).
AT_LIMIT = 0.99
STRONG_EXPONENT = (2.0 / 3.0, 1.5)  # hors [2/3, 1.5] = gamma fort
STRONG_GAIN = (2.0 / 3.0, 1.5)
STRONG_LIFT = 0.4

_REQUEST_KEYS = {"schema", "color_space", "strength", "wheels"}
_WHEEL_KEYS = {"x", "y", "luma"}


class WheelsContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise WheelsContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


def _sorted_keys(keys):
    # Clés de types mixtes possibles (demande hostile) : trier par repr
    # pour refuser proprement au lieu de planter sur sorted().
    return sorted(keys, key=repr)


def _finite_number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse("not_a_number",
                f"{what}: nombre attendu, reçu {type(value).__name__}")
    try:
        number = float(value)
    except (OverflowError, ValueError):
        _refuse("not_a_number", f"{what}: valeur non représentable")
    if not math.isfinite(number):
        _refuse("nan_or_inf", f"{what}: NaN/Inf refusé")
    return number


def _bounded(value, lo, hi, what):
    number = _finite_number(value, what)
    if not lo <= number <= hi:
        _refuse("out_of_bounds", f"{what}: {number} hors [{lo}, {hi}]")
    return number


def _validate_color_space(space):
    if space is None or (isinstance(space, str) and not space.strip()):
        _refuse("missing_color_space", "color_space déclaré obligatoire")
    if not isinstance(space, str) or space not in COLOR_SPACES:
        _refuse("unknown_color_space", f"espace couleur inconnu: {space!r}")
    return space


def _validate_wheel(name, wheel):
    if not isinstance(wheel, dict):
        _refuse("wheel_invalid", f"wheels.{name}: objet attendu")
    unknown = set(wheel) - _WHEEL_KEYS
    if unknown:
        _refuse("unknown_keys",
                f"wheels.{name}: clés inconnues {_sorted_keys(unknown)}")
    missing = _WHEEL_KEYS - set(wheel)
    if missing:
        _refuse("wheel_incomplete",
                f"wheels.{name}: champs manquants {_sorted_keys(missing)} "
                "(aucun défaut implicite)")
    x = _bounded(wheel["x"], XY_MIN, XY_MAX, f"wheels.{name}.x")
    y = _bounded(wheel["y"], XY_MIN, XY_MAX, f"wheels.{name}.y")
    luma = _bounded(wheel["luma"], LUMA_MIN, LUMA_MAX,
                    f"wheels.{name}.luma")
    if x * x + y * y > 1.0 + DISK_TOLERANCE:
        _refuse("outside_wheel_disk",
                f"wheels.{name}: x²+y² = {x * x + y * y:.6f} > 1 "
                "(position hors du disque, pas de clamp silencieux)")
    return {"x": x, "y": y, "luma": luma}


def validate_wheels(request):
    """Valide et normalise une demande roues. Refus en bloc si invalide."""
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        _refuse("unknown_keys", f"clés inconnues {_sorted_keys(unknown)}")
    if request.get("schema") != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    space = _validate_color_space(request.get("color_space"))
    if "strength" not in request:
        _refuse("strength_missing",
                "strength obligatoire (aucun défaut implicite)")
    strength = _bounded(request["strength"], STRENGTH_MIN, STRENGTH_MAX,
                         "strength")
    wheels = request.get("wheels")
    if not isinstance(wheels, dict):
        _refuse("wheels_invalid", "wheels: objet attendu")
    unknown = set(wheels) - set(WHEELS)
    if unknown:
        _refuse("unknown_keys", f"wheels: clés inconnues {_sorted_keys(unknown)}")
    missing = set(WHEELS) - set(wheels)
    if missing:
        _refuse("wheel_missing",
                f"roues manquantes {_sorted_keys(missing)} "
                "(lift, gamma et gain toutes obligatoires)")
    return {
        "schema": SCHEMA,
        "color_space": space,
        "strength": _round(strength),
        "wheels": {name: {k: _round(v) for k, v in
                          _validate_wheel(name, wheels[name]).items()}
                   for name in WHEELS},
    }


def neutral_wheels(color_space):
    """Demande neutre (identité) dans l'espace déclaré, strength 1."""
    return validate_wheels({
        "schema": SCHEMA,
        "color_space": color_space,
        "strength": 1.0,
        "wheels": {name: {"x": 0.0, "y": 0.0, "luma": 0.0}
                   for name in WHEELS},
    })


def _direction(theta):
    third = 2.0 * math.pi / 3.0
    return (math.cos(theta), math.cos(theta - third),
            math.cos(theta + third))


def _wheel_preview(name, wheel, strength):
    x, y, luma = wheel["x"], wheel["y"], wheel["luma"]
    magnitude = math.hypot(x, y)
    hue_deg = math.degrees(math.atan2(y, x)) % 360.0 if magnitude > 0 else None
    if hue_deg is not None and _round(hue_deg, 3) >= 360.0:
        hue_deg = 0.0  # 359,99994 arrondi à 360,0 : ramener dans [0, 360)
    direction = _direction(math.radians(hue_deg)) if hue_deg is not None \
        else (0.0, 0.0, 0.0)
    # s ∈ [-1, 1] par canal : moyenne force-pondérée du déplacement
    # chromatique et du curseur luma (voir en-tête du module).
    s = [strength * (d * magnitude + luma) / 2.0 for d in direction]
    if name == "lift":
        effective = {"offset_rgb": [_round(v / 2.0) for v in s]}
    elif name == "gamma":
        effective = {"exponent_rgb": [_round(2.0 ** (-v)) for v in s]}
    else:
        effective = {"multiplier_rgb": [_round(2.0 ** v) for v in s]}
    return {
        "role": WHEEL_ROLES[name],
        "x": x, "y": y, "luma": luma,
        "magnitude": _round(magnitude),
        "hue_deg": _round(hue_deg, 3) if hue_deg is not None else None,
        "rgb_direction": [_round(d) for d in direction],
        "effective": effective,
    }


def _warnings(valid, previews):
    warnings = []
    if valid["strength"] == 0.0:
        warnings.append("strength_zero_identity")
    for name in WHEELS:
        wheel = valid["wheels"][name]
        preview = previews[name]
        if preview["magnitude"] >= AT_LIMIT:
            warnings.append(f"{name}_at_disk_edge")
        if abs(wheel["luma"]) >= AT_LIMIT:
            warnings.append(f"{name}_luma_at_limit")
        eff = next(iter(preview["effective"].values()))
        if name == "lift" and max(abs(v) for v in eff) >= STRONG_LIFT:
            warnings.append("lift_strong_offset")
        if name == "gamma" and (min(eff) < STRONG_EXPONENT[0]
                                or max(eff) > STRONG_EXPONENT[1]):
            warnings.append("gamma_strong_exponent")
        if name == "gain" and (min(eff) < STRONG_GAIN[0]
                               or max(eff) > STRONG_GAIN[1]):
            warnings.append("gain_strong_multiplier")
    return warnings


def preview_wheels(request):
    """Aperçu paramètres : normalisés + triplets effectifs + avertissements.

    Aucun rendu : les triplets sont la dérivation de référence du
    contrat (voir en-tête), pas la sortie du moteur FilmCraft.
    """
    valid = validate_wheels(request)
    previews = {name: _wheel_preview(name, valid["wheels"][name],
                                     valid["strength"])
                for name in WHEELS}
    identity = valid["strength"] == 0.0 or all(
        w["x"] == 0.0 and w["y"] == 0.0 and w["luma"] == 0.0
        for w in valid["wheels"].values())
    return {
        "schema": SCHEMA,
        "color_space": valid["color_space"],
        "strength": valid["strength"],
        "identity": identity,
        "wheels": previews,
        "warnings": _warnings(valid, previews),
        "rendered": False,
    }


def diff_wheels(before_request, after_request):
    """Écart de paramètres avant/après, même espace couleur exigé.

    Comparer deux espaces est refusé : l'écart mesurerait alors le
    contrat, pas le réglage. Sortie bornée : deltas x/y/luma par roue,
    distance de déplacement, deltas des triplets effectifs.
    """
    before = validate_wheels(before_request)
    after = validate_wheels(after_request)
    if before["color_space"] != after["color_space"]:
        _refuse("color_space_mismatch",
                "avant/après: espaces couleur différents")
    pb = preview_wheels(before)
    pa = preview_wheels(after)
    wheels = {}
    for name in WHEELS:
        wb, wa = before["wheels"][name], after["wheels"][name]
        eb = next(iter(pb["wheels"][name]["effective"].values()))
        ea = next(iter(pa["wheels"][name]["effective"].values()))
        wheels[name] = {
            "delta_x": _round(wa["x"] - wb["x"]),
            "delta_y": _round(wa["y"] - wb["y"]),
            "delta_luma": _round(wa["luma"] - wb["luma"]),
            "move_distance": _round(math.hypot(wa["x"] - wb["x"],
                                               wa["y"] - wb["y"])),
            "delta_effective_rgb": [_round(a - b) for a, b in zip(ea, eb)],
        }
    changed = (before["strength"] != after["strength"]
               or any(w["delta_x"] or w["delta_y"] or w["delta_luma"]
                      for w in wheels.values()))
    return {
        "schema": DIFF_SCHEMA,
        "color_space": before["color_space"],
        "delta_strength": _round(after["strength"] - before["strength"]),
        "changed": changed,
        "identity_before": pb["identity"],
        "identity_after": pa["identity"],
        "wheels": wheels,
        "rendered": False,
    }
