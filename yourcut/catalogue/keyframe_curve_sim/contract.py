"""Contrat simulé « keyframes / courbes pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA envoie pour animer une propriété et ce
qu'elle reçoit en aperçu, AVANT tout branchement moteur (FilmCraft /
EffectCraft / MLT). Aucune frame n'est produite : seulement des
échantillons numériques bornés, calculés exactement.

Choix de contrat (fail-closed, rien d'implicite) :

- **Temps rationnels** : chaque instant est ``{"num": int, "den": int}``
  en secondes, ``den`` dans [1, 1000000] (couvre 1001/30000 s,
  l'audio 1/96000 s), instant dans [0, 86400] s.
  Les flottants sont refusés (pas d'arrondi silencieux d'un 29.97 fps
  en 29.970000000000002) : 30000/1001 s s'écrit exactement.
- **Valeurs rationnelles** aussi : ``{"num", "den"}``, bornées par la
  propriété déclarée. L'interpolation polynomiale ci-dessous est donc
  exacte en ``fractions.Fraction`` de bout en bout ; le décimal de
  l'aperçu n'est qu'un affichage arrondi, jamais la source de vérité.
- **Propriété déclarée obligatoire**, ensemble fermé avec bornes et
  unité (inconnue/absente = refus, pas de propriété par défaut).
- **Interpolation bornée** : modes fermés ``hold``, ``linear``,
  ``ease_in_quad``, ``ease_out_quad``, ``ease_in_cubic``,
  ``ease_out_cubic``, ``ease_in_out_cubic`` (smoothstep 3u²-2u³).
  Chaque easing est monotone sur [0, 1] et y reste dans [0, 1] :
  la valeur interpolée est donc toujours entre les deux keyframes du
  segment, donc dans les bornes de la propriété. Aucun overshoot
  possible par construction (pas de Bézier à poignées libres en v1 :
  voir le document, c'est un non-vérifié assumé, pas un oubli).
- **Ordre explicite** : keyframes et échantillons strictement
  croissants, doublons refusés. On ne trie pas en silence : une IA
  qui envoie un ordre faux doit le savoir.
- **Extrapolation déclarée obligatoire** : ``refuse`` (tout
  échantillon hors [premier, dernier] keyframe refuse la demande
  entière) ou ``hold_endpoints`` (valeur du keyframe extrême).
  Aucun défaut.
- **Tailles bornées** : ≤ 64 keyframes, ≤ 128 échantillons ; la
  réponse est donc de taille bornée indépendante de toute timeline.
- Schéma fermé : clés inconnues, booléens (sous-classe de ``int`` en
  Python), chaînes, flottants, entiers démesurés = refus avec code
  stable. Le dernier keyframe porte ``interpolation_to_next: "none"``
  et lui seul : un mode sortant sur le dernier, ou ``"none"`` au
  milieu, est incohérent et refusé.

Voir docs/catalogue/keyframe-curve-sim.md.
"""

from __future__ import annotations

import bisect
from fractions import Fraction

SCHEMA = "yourcut.keyframe-curve/1"
PREVIEW_SCHEMA = "yourcut.keyframe-curve-preview/1"

MAX_KEYFRAMES = 64
MAX_SAMPLES = 128
MAX_DENOMINATOR = 1_000_000
MAX_NUMERATOR = 10**12  # garde anti-entiers démesurés, avant Fraction
MAX_TIME_SECONDS = Fraction(86_400)  # 24 h

# Ensemble fermé : bornes rationnelles exactes + unité. Une valeur hors
# bornes est refusée, jamais écrêtée en silence.
PROPERTIES = {
    "opacity": {"min": Fraction(0), "max": Fraction(1), "unit": "ratio"},
    "scale": {"min": Fraction(1, 100), "max": Fraction(10), "unit": "ratio"},
    "position_x_px": {"min": Fraction(-10_000), "max": Fraction(10_000),
                      "unit": "px"},
    "position_y_px": {"min": Fraction(-10_000), "max": Fraction(10_000),
                      "unit": "px"},
    "rotation_deg": {"min": Fraction(-3_600), "max": Fraction(3_600),
                     "unit": "deg"},
    "volume_db": {"min": Fraction(-60), "max": Fraction(12), "unit": "dB"},
    "blur_px": {"min": Fraction(0), "max": Fraction(200), "unit": "px"},
    "speed_ratio": {"min": Fraction(0), "max": Fraction(8), "unit": "ratio"},
}

INTERPOLATIONS = (
    "hold", "linear",
    "ease_in_quad", "ease_out_quad",
    "ease_in_cubic", "ease_out_cubic", "ease_in_out_cubic",
)
EXTRAPOLATIONS = ("refuse", "hold_endpoints")

_REQUEST_KEYS = {"schema", "property", "extrapolation", "keyframes",
                 "sample_times"}
_KEYFRAME_KEYS = {"time", "value", "interpolation_to_next"}
_RATIONAL_KEYS = {"num", "den"}


class KeyframeCurveError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise KeyframeCurveError(code, message)


def _check_closed(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        # sorted(map(str, ...)) : des clés non-texte ne doivent pas
        # planter le refus lui-même.
        _refuse("unknown_keys",
                f"{what}: clés inconnues {sorted(map(str, unknown))}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés manquantes {sorted(missing)}")


def _rational(obj, what):
    """{"num": int, "den": int} -> Fraction réduite, ou refus.

    Flottants, booléens, chaînes, dénominateur nul/négatif/démesuré :
    tout est refusé, rien n'est converti en silence.
    """
    _check_closed(obj, _RATIONAL_KEYS, what)
    num, den = obj["num"], obj["den"]
    for name, part in (("num", num), ("den", den)):
        if isinstance(part, bool) or not isinstance(part, int):
            _refuse("rational_invalid",
                    f"{what}.{name}: entier attendu, "
                    f"reçu {type(part).__name__}")
        if abs(part) > MAX_NUMERATOR:
            _refuse("rational_invalid", f"{what}.{name}: entier démesuré")
    if not 1 <= den <= MAX_DENOMINATOR:
        _refuse("rational_invalid",
                f"{what}.den: dans [1, {MAX_DENOMINATOR}] attendu")
    return Fraction(num, den)


def _time(obj, what):
    moment = _rational(obj, what)
    if not Fraction(0) <= moment <= MAX_TIME_SECONDS:
        _refuse("time_out_of_range",
                f"{what}: instant hors [0, 86400] s")
    return moment


def _ease(mode, u):
    """Easing polynomial exact : u dans [0,1] -> [0,1], monotone."""
    if mode == "hold":
        return Fraction(0)
    if mode == "linear":
        return u
    if mode == "ease_in_quad":
        return u * u
    if mode == "ease_out_quad":
        return 1 - (1 - u) * (1 - u)
    if mode == "ease_in_cubic":
        return u * u * u
    if mode == "ease_out_cubic":
        return 1 - (1 - u) ** 3
    if mode == "ease_in_out_cubic":
        return u * u * (3 - 2 * u)
    # Inatteignable après validation ; refus plutôt que défaut.
    _refuse("interpolation_unknown", f"mode inconnu: {mode!r}")


def _validate_request(request):
    _check_closed(request, _REQUEST_KEYS, "demande")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")

    prop = request["property"]
    if prop is None or (isinstance(prop, str) and not prop.strip()):
        _refuse("missing_property", "property déclarée obligatoire")
    if not isinstance(prop, str) or prop not in PROPERTIES:
        _refuse("unknown_property", f"propriété inconnue: {prop!r}")
    spec = PROPERTIES[prop]

    extrapolation = request["extrapolation"]
    if extrapolation not in EXTRAPOLATIONS:
        _refuse("extrapolation_invalid",
                f"extrapolation doit être dans {EXTRAPOLATIONS} "
                "(aucun défaut implicite)")

    raw_keyframes = request["keyframes"]
    if not isinstance(raw_keyframes, list) or not raw_keyframes:
        _refuse("keyframes_invalid", "keyframes: liste non vide attendue")
    if len(raw_keyframes) > MAX_KEYFRAMES:
        _refuse("too_many_keyframes",
                f"{len(raw_keyframes)} keyframes > {MAX_KEYFRAMES}")
    keyframes = []
    for i, raw in enumerate(raw_keyframes):
        _check_closed(raw, _KEYFRAME_KEYS, f"keyframes[{i}]")
        moment = _time(raw["time"], f"keyframes[{i}].time")
        value = _rational(raw["value"], f"keyframes[{i}].value")
        if not spec["min"] <= value <= spec["max"]:
            _refuse("value_out_of_range",
                    f"keyframes[{i}].value hors "
                    f"[{spec['min']}, {spec['max']}] pour {prop} "
                    "(refusé, pas écrêté)")
        mode = raw["interpolation_to_next"]
        last = i == len(raw_keyframes) - 1
        if last and mode != "none":
            _refuse("interpolation_invalid",
                    "dernier keyframe: interpolation_to_next doit "
                    "valoir 'none'")
        if not last and mode not in INTERPOLATIONS:
            _refuse("interpolation_unknown",
                    f"keyframes[{i}].interpolation_to_next inconnu: "
                    f"{mode!r} (attendu dans {INTERPOLATIONS})")
        if keyframes and moment <= keyframes[-1]["time"]:
            _refuse("keyframes_not_increasing",
                    f"keyframes[{i}].time non strictement croissant "
                    "(doublon ou désordre : refusé, pas trié)")
        keyframes.append({"time": moment, "value": value, "mode": mode})

    raw_samples = request["sample_times"]
    if not isinstance(raw_samples, list) or not raw_samples:
        _refuse("samples_invalid", "sample_times: liste non vide attendue")
    if len(raw_samples) > MAX_SAMPLES:
        _refuse("too_many_samples",
                f"{len(raw_samples)} échantillons > {MAX_SAMPLES}")
    samples = []
    for i, raw in enumerate(raw_samples):
        moment = _time(raw, f"sample_times[{i}]")
        if samples and moment <= samples[-1]:
            _refuse("samples_not_increasing",
                    f"sample_times[{i}] non strictement croissant")
        samples.append(moment)
    if extrapolation == "refuse" and (
            samples[0] < keyframes[0]["time"]
            or samples[-1] > keyframes[-1]["time"]):
        _refuse("sample_out_of_range",
                "échantillon hors [premier, dernier] keyframe et "
                "extrapolation='refuse' : demande entière refusée")

    return {"property": prop, "spec": spec,
            "extrapolation": extrapolation,
            "keyframes": keyframes, "samples": samples}


def _as_rational(fraction):
    return {"num": fraction.numerator, "den": fraction.denominator}


def _decimal(fraction):
    result = round(float(fraction), 6)
    return 0.0 if result == 0 else result  # normalise -0.0


def preview_curve(request):
    """Aperçu échantillonné exact d'une courbe déclarée. Voir module.

    Ne mute pas la demande. Sortie JSON-sérialisable, taille bornée
    (≤ 128 échantillons), aucun rendu, aucune frame.
    """
    valid = _validate_request(request)
    keyframes = valid["keyframes"]
    times = [kf["time"] for kf in keyframes]

    samples = []
    for moment in valid["samples"]:
        if moment < times[0] or moment > times[-1]:
            # Seulement possible en hold_endpoints (refuse a déjà rejeté).
            endpoint = keyframes[0] if moment < times[0] else keyframes[-1]
            value, segment, mode = endpoint["value"], None, "hold_endpoint"
        elif moment == times[-1]:
            value = keyframes[-1]["value"]
            segment, mode = len(keyframes) - 1, "keyframe"
        else:
            segment = bisect.bisect_right(times, moment) - 1
            left, right = keyframes[segment], keyframes[segment + 1]
            u = (moment - left["time"]) / (right["time"] - left["time"])
            mode = left["mode"]
            value = left["value"] + (right["value"] - left["value"]) \
                * _ease(mode, u)
        samples.append({
            "time": _as_rational(moment),
            "value": _as_rational(value),
            "value_decimal": _decimal(value),
            "segment_index": segment,
            "interpolation": mode,
        })

    values = [kf["value"] for kf in keyframes]
    return {
        "schema": PREVIEW_SCHEMA,
        "property": valid["property"],
        "unit": valid["spec"]["unit"],
        "bounds": {"min": _as_rational(valid["spec"]["min"]),
                   "max": _as_rational(valid["spec"]["max"])},
        "extrapolation": valid["extrapolation"],
        "keyframe_count": len(keyframes),
        # Exact par construction : l'interpolation reste entre les
        # endpoints de chaque segment, donc les extrêmes de la courbe
        # entière sont des valeurs de keyframes.
        "curve_value_min": _as_rational(min(values)),
        "curve_value_max": _as_rational(max(values)),
        "samples": samples,
    }


def describe_properties():
    """Catalogue fermé des propriétés, pour l'appelant IA."""
    return {
        name: {"min": _as_rational(spec["min"]),
               "max": _as_rational(spec["max"]),
               "unit": spec["unit"]}
        for name, spec in sorted(PROPERTIES.items())
    }
