"""Contrat simulé « transitions IA » — logique pure, aucun rendu.

But : définir ce qu'une IA envoie pour déclarer une transition entre
deux clips et ce qu'elle reçoit en aperçu, AVANT tout branchement
moteur (FilmCraft / EffectCraft / MLT). Aucune frame n'est produite :
seulement des poids de mélange exacts échantillonnés. Il n'existe
volontairement AUCUNE fonction d'application : la seule opération
est ``preview_transition`` — l'aperçu n'est pas une option, c'est le
contrat entier (aperçu obligatoire).

Choix de contrat (fail-closed, rien d'implicite) :

- **Types fermés** : ``crossfade``, ``fade_black``, ``fade_white``,
  ``wipe``, ``slide``, ``zoom``. Tout autre nom (``glitch``,
  ``Crossfade``, un preset importé…) est refusé, jamais approximé
  par le type le plus proche. La coupe franche n'est pas une
  transition : elle n'a pas de durée, elle n'entre pas ici.
- **Durée rationnelle bornée** : ``{"num": int, "den": int}`` en
  secondes, ``den`` dans [1, 1000000] (couvre 1001/30000 s), durée
  dans (0, 10] s. Flottants refusés : 30000/1001 fps s'écrit en
  rationnel exact, pas en 0.0333667 arrondi en silence. Zéro,
  négatif ou > 10 s = refus, jamais écrêté.
- **Alignement déclaré obligatoire** : ``center`` (moitié sur la
  queue du clip gauche, moitié sur la tête du droit),
  ``end_at_cut`` (toute la durée avant la coupe, sur le gauche),
  ``start_at_cut`` (toute après, sur le droit). Aucun défaut.
- **Poignées (handles) vérifiées exactement** : l'appelant déclare
  la matière disponible ``left_handle`` / ``right_handle``
  (rationnels, [0, 86400] s). Si l'alignement exige plus que la
  poignée déclarée, refus entier ``insufficient_handle`` — on ne
  raccourcit pas la transition en silence pour la faire tenir.
- **Direction et douceur cohérentes avec le type** : ``direction``
  toujours déclarée ; ``wipe``/``slide`` exigent une cardinale
  (``left``/``right``/``up``/``down``), les autres types exigent
  ``"none"``. ``softness`` (rationnel [0, 1]) n'a de sens que pour
  ``wipe`` : non nul ailleurs = refus, pas ignoré en silence.
- **Easing fermé**, monotone sur [0, 1] à image dans [0, 1] :
  ``linear``, ``ease_in_quad``, ``ease_out_quad``,
  ``ease_in_cubic``, ``ease_out_cubic``, ``ease_in_out_cubic``
  (smoothstep 3u²−2u³). Pas de ``hold`` : une transition figée puis
  sautante n'est pas une transition. Le progrès adouci reste donc
  dans [0, 1] par construction.
- **Aperçu obligatoire et complet** : ``sample_offsets`` (≤ 64,
  rationnels strictement croissants dans [0, durée]) doit inclure
  EXACTEMENT le début (0) et la fin (durée). Un aperçu qui ne montre
  ni l'état initial ni l'état final est refusé
  (``preview_endpoints_missing``) : l'IA ne peut pas valider ce
  qu'elle n'a pas vu aux deux bouts.
- **Poids exacts, somme 1** : chaque échantillon rapporte
  ``left_weight`` + ``right_weight`` + ``matte_weight`` = 1 en
  ``fractions.Fraction`` exact. Pour ``crossfade``/``wipe``/
  ``slide``/``zoom``, le poids droit est le progrès adouci (mélange
  ou couverture abstraite — pas un pixel) et le cache vaut 0. Pour
  ``fade_black``/``fade_white``, deux phases : sortie vers le cache
  (``matte`` = ``black``/``white``) sur la première moitié du
  progrès adouci, entrée depuis le cache sur la seconde ; au milieu
  exact, cache = 1, les deux clips valent 0.
- **Clips identifiés** : ``left_clip_id`` / ``right_clip_id``,
  chaînes bornées [A-Za-z0-9._-]{1,64}, distinctes (une transition
  d'un clip vers lui-même est refusée). Aucun chemin, aucun espace.
- Schéma fermé : clés inconnues (y compris ``render`` ou une clé
  non-texte), clés manquantes, booléens (sous-classe de ``int``),
  chaînes à la place de nombres, entiers démesurés = refus avec
  code stable. La demande n'est pas mutée ; la sortie est
  déterministe et JSON-sérialisable, de taille bornée.

Voir docs/catalogue/transition-sim.md.
"""

from __future__ import annotations

import re
from fractions import Fraction

SCHEMA = "yourcut.transition/1"
PREVIEW_SCHEMA = "yourcut.transition-preview/1"

MAX_SAMPLES = 64
MAX_DENOMINATOR = 1_000_000
MAX_NUMERATOR = 10**12  # garde anti-entiers démesurés, avant Fraction
MAX_DURATION_SECONDS = Fraction(10)
MAX_HANDLE_SECONDS = Fraction(86_400)  # 24 h

# Ensemble fermé des types. "direction": "cardinal" exige une
# direction, "none" l'interdit ; "matte" nomme le cache des fondus
# en deux phases ; "softness" dit si la douceur de bord a un sens.
TRANSITION_TYPES = {
    "crossfade": {"direction": "none", "matte": "none",
                  "softness": False},
    "fade_black": {"direction": "none", "matte": "black",
                   "softness": False},
    "fade_white": {"direction": "none", "matte": "white",
                   "softness": False},
    "wipe": {"direction": "cardinal", "matte": "none",
             "softness": True},
    "slide": {"direction": "cardinal", "matte": "none",
              "softness": False},
    "zoom": {"direction": "none", "matte": "none",
             "softness": False},
}

ALIGNMENTS = ("center", "end_at_cut", "start_at_cut")
DIRECTIONS = ("none", "left", "right", "up", "down")
EASINGS = (
    "linear",
    "ease_in_quad", "ease_out_quad",
    "ease_in_cubic", "ease_out_cubic", "ease_in_out_cubic",
)

# fullmatch et non ^...$ : en Python, $ laisse passer un "\n" final.
_CLIP_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")

_REQUEST_KEYS = {
    "schema", "transition_type", "left_clip_id", "right_clip_id",
    "duration", "alignment", "easing", "direction", "softness",
    "left_handle", "right_handle", "sample_offsets",
}
_RATIONAL_KEYS = {"num", "den"}


class TransitionError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise TransitionError(code, message)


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


def _clip_id(obj, what):
    if not isinstance(obj, str) or not _CLIP_ID_RE.fullmatch(obj):
        _refuse("clip_id_invalid",
                f"{what}: identifiant [A-Za-z0-9._-]{{1,64}} attendu, "
                f"reçu {obj!r}")
    return obj


def _ease(mode, u):
    """Easing polynomial exact : u dans [0,1] -> [0,1], monotone."""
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
    _refuse("easing_unknown", f"easing inconnu: {mode!r}")


def _required_handles(duration, alignment):
    """Matière exigée de chaque côté, exacte selon l'alignement."""
    if alignment == "center":
        half = duration / 2
        return half, half
    if alignment == "end_at_cut":
        return duration, Fraction(0)
    if alignment == "start_at_cut":
        return Fraction(0), duration
    _refuse("alignment_invalid", f"alignement inconnu: {alignment!r}")


def _weights(spec, q):
    """(gauche, droit, cache) pour un progrès adouci q dans [0,1].

    Somme exactement 1 dans tous les cas. Fondus cache : deux
    phases linéaires en q, cache plein au milieu exact.
    """
    if spec["matte"] == "none":
        return 1 - q, q, Fraction(0)
    half = Fraction(1, 2)
    if q <= half:
        return 1 - 2 * q, Fraction(0), 2 * q
    return Fraction(0), 2 * q - 1, 2 - 2 * q


def _validate_request(request):
    _check_closed(request, _REQUEST_KEYS, "demande")
    if request["schema"] != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")

    ttype = request["transition_type"]
    if ttype is None or (isinstance(ttype, str) and not ttype.strip()):
        _refuse("missing_transition_type",
                "transition_type déclaré obligatoire")
    if not isinstance(ttype, str) or ttype not in TRANSITION_TYPES:
        _refuse("unknown_transition_type",
                f"type inconnu: {ttype!r} "
                f"(attendu dans {sorted(TRANSITION_TYPES)})")
    spec = TRANSITION_TYPES[ttype]

    left_id = _clip_id(request["left_clip_id"], "left_clip_id")
    right_id = _clip_id(request["right_clip_id"], "right_clip_id")
    if left_id == right_id:
        _refuse("same_clip",
                "transition d'un clip vers lui-même refusée")

    duration = _rational(request["duration"], "duration")
    if not Fraction(0) < duration <= MAX_DURATION_SECONDS:
        _refuse("duration_out_of_range",
                f"duration hors (0, {MAX_DURATION_SECONDS}] s "
                "(refusée, pas écrêtée)")

    alignment = request["alignment"]
    if alignment not in ALIGNMENTS:
        _refuse("alignment_invalid",
                f"alignment doit être dans {ALIGNMENTS} "
                "(aucun défaut implicite)")

    easing = request["easing"]
    if easing not in EASINGS:
        _refuse("easing_unknown",
                f"easing doit être dans {EASINGS} "
                "(aucun défaut implicite)")

    direction = request["direction"]
    if direction not in DIRECTIONS:
        _refuse("direction_invalid",
                f"direction doit être dans {DIRECTIONS}")
    if spec["direction"] == "cardinal" and direction == "none":
        _refuse("direction_required",
                f"{ttype} exige une direction cardinale")
    if spec["direction"] == "none" and direction != "none":
        _refuse("direction_forbidden",
                f"{ttype} n'a pas de direction: 'none' attendu")

    softness = _rational(request["softness"], "softness")
    if not Fraction(0) <= softness <= Fraction(1):
        _refuse("softness_out_of_range", "softness hors [0, 1]")
    if not spec["softness"] and softness != 0:
        _refuse("softness_forbidden",
                f"softness sans sens pour {ttype}: 0 attendu "
                "(refusé, pas ignoré)")

    handles = {}
    for side in ("left_handle", "right_handle"):
        handle = _rational(request[side], side)
        if not Fraction(0) <= handle <= MAX_HANDLE_SECONDS:
            _refuse("handle_out_of_range",
                    f"{side} hors [0, 86400] s")
        handles[side] = handle

    required_left, required_right = _required_handles(duration,
                                                      alignment)
    if required_left > handles["left_handle"]:
        _refuse("insufficient_handle",
                f"left_handle {handles['left_handle']} s < "
                f"{required_left} s exigés par {alignment} "
                "(transition refusée, pas raccourcie)")
    if required_right > handles["right_handle"]:
        _refuse("insufficient_handle",
                f"right_handle {handles['right_handle']} s < "
                f"{required_right} s exigés par {alignment} "
                "(transition refusée, pas raccourcie)")

    raw_samples = request["sample_offsets"]
    if not isinstance(raw_samples, list) or not raw_samples:
        _refuse("samples_invalid",
                "sample_offsets: liste non vide attendue "
                "(aperçu obligatoire)")
    if len(raw_samples) > MAX_SAMPLES:
        _refuse("too_many_samples",
                f"{len(raw_samples)} échantillons > {MAX_SAMPLES}")
    samples = []
    for i, raw in enumerate(raw_samples):
        offset = _rational(raw, f"sample_offsets[{i}]")
        if not Fraction(0) <= offset <= duration:
            _refuse("sample_out_of_range",
                    f"sample_offsets[{i}] hors [0, durée]")
        if samples and offset <= samples[-1]:
            _refuse("samples_not_increasing",
                    f"sample_offsets[{i}] non strictement croissant")
        samples.append(offset)
    if samples[0] != 0 or samples[-1] != duration:
        _refuse("preview_endpoints_missing",
                "l'aperçu doit inclure exactement 0 et la durée "
                "(états initial et final obligatoires)")

    return {
        "transition_type": ttype, "spec": spec,
        "left_clip_id": left_id, "right_clip_id": right_id,
        "duration": duration, "alignment": alignment,
        "easing": easing, "direction": direction,
        "softness": softness,
        "left_handle": handles["left_handle"],
        "right_handle": handles["right_handle"],
        "required_left": required_left,
        "required_right": required_right,
        "samples": samples,
    }


def _as_rational(fraction):
    return {"num": fraction.numerator, "den": fraction.denominator}


def _decimal(fraction):
    result = round(float(fraction), 6)
    return 0.0 if result == 0 else result  # normalise -0.0


def preview_transition(request):
    """Aperçu échantillonné exact d'une transition déclarée.

    Seule opération du contrat : aucun rendu, aucune application,
    aucune frame. Ne mute pas la demande. Sortie JSON-sérialisable,
    taille bornée (≤ 64 échantillons). Voir le docstring du module.
    """
    valid = _validate_request(request)
    duration = valid["duration"]

    samples = []
    for offset in valid["samples"]:
        progress = offset / duration
        eased = _ease(valid["easing"], progress)
        left_w, right_w, matte_w = _weights(valid["spec"], eased)
        samples.append({
            "offset": _as_rational(offset),
            "progress": _as_rational(progress),
            "progress_eased": _as_rational(eased),
            "left_weight": _as_rational(left_w),
            "right_weight": _as_rational(right_w),
            "matte_weight": _as_rational(matte_w),
            "left_weight_decimal": _decimal(left_w),
            "right_weight_decimal": _decimal(right_w),
            "matte_weight_decimal": _decimal(matte_w),
        })

    return {
        "schema": PREVIEW_SCHEMA,
        "transition_type": valid["transition_type"],
        "left_clip_id": valid["left_clip_id"],
        "right_clip_id": valid["right_clip_id"],
        "duration": _as_rational(duration),
        "alignment": valid["alignment"],
        "easing": valid["easing"],
        "direction": valid["direction"],
        "softness": _as_rational(valid["softness"]),
        "matte": valid["spec"]["matte"],
        "required_left_handle": _as_rational(valid["required_left"]),
        "required_right_handle": _as_rational(valid["required_right"]),
        "remaining_left_handle": _as_rational(
            valid["left_handle"] - valid["required_left"]),
        "remaining_right_handle": _as_rational(
            valid["right_handle"] - valid["required_right"]),
        "samples": samples,
    }


def describe_transition_types():
    """Catalogue fermé des types, pour l'appelant IA."""
    return {
        name: {"direction": spec["direction"], "matte": spec["matte"],
               "softness": spec["softness"]}
        for name, spec in sorted(TRANSITION_TYPES.items())
    }
