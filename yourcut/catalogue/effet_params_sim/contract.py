"""Contrat paramètres d'effet IA — prototype pur, logique seule, fail-closed.

Ce que l'IA envoie pour régler un effet (forme proche du catalogue
d'effets v2 : ``id``, ``gpu``, ``params`` typés), et ce qu'elle reçoit
en retour : un aperçu avant/après chiffré, **avant** tout rendu.

Aucune E/S, aucun registre réel lu, aucun rendu, aucun outil MCP
exposé (le MCP reste la dernière étape). Le descripteur d'effet est
injecté par l'appelant ; ce module ne prouve rien sur le registre
EffectCraft réel (308 effets) ni sur un moteur de rendu.

Règles centrales :

- **Aucun clamp, aucun snap, aucun arrondi silencieux.** Une valeur
  hors bornes, hors pas (``step``) ou d'unité différente refuse
  **toute** la demande (atomique : aucun résultat partiel). L'IA
  corrige et renvoie ; le contrat ne « répare » jamais.
- **Paramètres typés, bornés, avec unité déclarée.** Types fermés :
  ``number``, ``integer``, ``boolean``, ``enum``, ``color``,
  ``point``. Unités fermées (``UNITS``) ; ``number``/``integer``/
  ``point`` exigent ``min < max`` finis et un défaut dans les bornes ;
  ``color`` est bornée [0, 1] par canal, unité ``ratio``. Les valeurs
  numériques envoyées par l'IA portent leur unité explicitement :
  ``{"value": 12.5, "unit": "px"}`` — une unité absente ou différente
  de celle déclarée est refusée, jamais convertie.
- **Refus explicites** (``EffetParamsError.code`` stable) : NaN/±Inf
  partout (bornes, défaut, pas, valeurs, composantes), paramètre
  inconnu, clés inconnues (schéma fermé), booléen pris pour un
  nombre, chaîne prise pour un nombre, et **effet GPU sans repli
  déclaré** (``gpu_without_fallback``) : un effet GPU n'est
  présentable à l'IA que si son descripteur déclare un repli
  (``cpu``, ``reduced_quality_cpu`` ou ``proxy``). ``"none"`` n'est
  pas un repli.
- **Aperçu avant/après** : ``preview`` résout l'état courant
  (défauts inclus), applique le patch proposé, et rend l'avant,
  l'après et la liste des changements (delta pour les numériques).
  C'est un aperçu **de paramètres**, pas une image : aucun pixel,
  aucune promesse visuelle.
- **Budget de réponse borné** : toute réponse sérialisée en JSON
  compact doit tenir dans ``MAX_RESPONSE_BYTES``, vérifié à
  l'exécution (refus ``response_budget_exceeded``, jamais de
  troncature silencieuse). Au pire cas numérique (64 paramètres tous
  changés) l'aperçu tient dans le budget, mesuré par les tests ; un
  descripteur chargé en options d'enum peut le dépasser et est alors
  refusé tel quel, à charge pour l'intégration de paginer.
"""
from __future__ import annotations

import json
import math
import re
from decimal import Decimal
from fractions import Fraction

__all__ = [
    "SCHEMA", "UNITS", "PARAM_TYPES", "FALLBACK_KINDS",
    "MAX_RESPONSE_BYTES", "MAX_PARAMS", "MAX_OPTIONS",
    "EffetParamsError", "describe_effect", "validate_params", "preview",
]

SCHEMA = "yourcut.effect-params/1"

UNITS = frozenset({
    "none", "percent", "ratio", "px", "deg", "seconds", "frames",
    "hz", "db", "count",
})
PARAM_TYPES = frozenset({
    "number", "integer", "boolean", "enum", "color", "point",
})
# Types dont la valeur IA porte une unité explicite {"value", "unit"}.
_UNIT_VALUE_TYPES = frozenset({"number", "integer", "color", "point"})
FALLBACK_KINDS = frozenset({"cpu", "reduced_quality_cpu", "proxy"})

MAX_RESPONSE_BYTES = 16 * 1024
MAX_PARAMS = 64
MAX_OPTIONS = 32
MAX_OPTION_LEN = 24
MAX_EFFECT_ID_LEN = 64
MAX_PARAM_ID_LEN = 32
MAX_REASON_LEN = 120
# Magnitude refusée avant toute conversion Decimal/Fraction : un entier
# géant (10**10000) ne doit coûter ni CPU ni mémoire.
MAX_NUMBER_ABS = 10 ** 15

_EFFECT_ID = re.compile(r"^ec\.[a-z0-9_]+\.[a-z0-9_]+$")
_PARAM_ID = re.compile(r"^[a-z][a-z0-9_]*$")

_EFFECT_KEYS = frozenset({"id", "gpu", "fallback", "params"})
_PARAM_KEYS = frozenset(
    {"id", "type", "min", "max", "default", "unit", "step", "options"})
_FALLBACK_KEYS = frozenset({"kind", "reason"})
_VALUE_KEYS = frozenset({"value", "unit"})


class EffetParamsError(ValueError):
    """Refus du contrat, avec ``code`` stable et ``param`` borné."""

    def __init__(self, code, message, param=None):
        super().__init__(message)
        self.code = code
        self.param = param


def _err(code, message, param=None):
    raise EffetParamsError(code, message, param)


def _check_closed_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _err("type_mismatch", f"{what} doit être un objet")
    for key in obj:
        if not isinstance(key, str) or key not in allowed:
            _err("unknown_keys", f"clé inconnue dans {what}")


def _finite_number(value, what, param=None):
    """Nombre JSON-like fini et borné en magnitude, sinon refus.

    Les booléens et les chaînes ne sont pas des nombres ici.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _err("type_mismatch", f"{what} doit être un nombre", param)
    if isinstance(value, float) and not math.isfinite(value):
        _err("nan_or_inf", f"{what} est NaN ou infini", param)
    if abs(value) > MAX_NUMBER_ABS:
        _err("out_of_range", f"{what} dépasse la magnitude admise", param)
    return value


def _norm(value):
    """-0.0 -> 0.0 ; les entiers restent des entiers."""
    if isinstance(value, float) and value == 0.0:
        return 0.0
    return value


def _clean_text(value, max_len):
    return (isinstance(value, str) and 0 < len(value) <= max_len
            and all(0x20 <= ord(c) and not 0xD800 <= ord(c) <= 0xDFFF
                     for c in value))


def _validate_fallback(effect):
    """Repli déclaré, obligatoire et réel pour un effet GPU."""
    gpu = effect.get("gpu")
    if not isinstance(gpu, bool):
        _err("type_mismatch", "gpu doit être un booléen")
    fallback = effect.get("fallback")
    if fallback is None:
        if gpu:
            _err("gpu_without_fallback",
                 "effet GPU sans repli déclaré : refusé")
        return None
    _check_closed_keys(fallback, _FALLBACK_KEYS, "fallback")
    kind = fallback.get("kind")
    if kind == "none" or kind not in FALLBACK_KINDS:
        if gpu:
            _err("gpu_without_fallback",
                 "effet GPU sans repli réel déclaré : refusé")
        _err("invalid_fallback", "kind de repli inconnu")
    reason = fallback.get("reason")
    if reason is not None and not _clean_text(reason, MAX_REASON_LEN):
        _err("invalid_fallback", "reason de repli invalide ou trop longue")
    out = {"kind": kind}
    if reason is not None:
        out["reason"] = reason
    return out


def _validate_param_spec(spec):
    _check_closed_keys(spec, _PARAM_KEYS, "paramètre")
    pid = spec.get("id")
    if (not isinstance(pid, str) or len(pid) > MAX_PARAM_ID_LEN
            or not _PARAM_ID.match(pid)):
        _err("invalid_param_id", "identifiant de paramètre invalide")
    ptype = spec.get("type")
    if ptype not in PARAM_TYPES:
        _err("unknown_param_type", "type de paramètre inconnu", pid)
    unit = spec.get("unit", "none")
    if unit not in UNITS:
        _err("unknown_unit", "unité déclarée inconnue", pid)
    if "default" not in spec:
        _err("missing_default", "défaut obligatoire", pid)

    out = {"id": pid, "type": ptype, "unit": unit}
    if ptype in ("number", "integer", "point"):
        if "min" not in spec or "max" not in spec:
            _err("unbounded_param",
                 "min et max obligatoires (paramètre borné)", pid)
        lo = _finite_number(spec["min"], "min", pid)
        hi = _finite_number(spec["max"], "max", pid)
        if not lo < hi:
            _err("invalid_bounds", "min doit être strictement < max", pid)
        if ptype == "integer" and (
                int(lo) != lo or int(hi) != hi):
            _err("invalid_bounds",
                 "bornes entières obligatoires pour integer", pid)
        out["min"], out["max"] = _norm(lo), _norm(hi)
        if "step" in spec:
            step = _finite_number(spec["step"], "step", pid)
            if step <= 0 or (ptype == "integer" and int(step) != step):
                _err("invalid_step",
                     "step > 0 (entier pour integer)", pid)
            out["step"] = _norm(step)
    elif "min" in spec or "max" in spec or "step" in spec:
        _err("unknown_keys",
             "min/max/step interdits pour ce type", pid)

    if ptype == "enum":
        options = spec.get("options")
        if (not isinstance(options, list) or not options
                or len(options) > MAX_OPTIONS
                or any(not _clean_text(o, MAX_OPTION_LEN)
                       for o in options)
                or len(set(options)) != len(options)):
            _err("invalid_options", "options d'enum invalides", pid)
        out["options"] = list(options)
    elif "options" in spec:
        _err("unknown_keys", "options réservé au type enum", pid)

    if ptype == "color" and unit != "ratio":
        _err("unknown_unit", "color exige l'unité ratio", pid)
    if ptype in ("boolean", "enum") and unit != "none":
        _err("unknown_unit", "ce type exige l'unité none", pid)

    # Le défaut doit lui-même passer la validation de valeur.
    out["default"] = _validate_value(out, _wrap_default(out, spec["default"]))
    return out


def _wrap_default(spec, default):
    if spec["type"] in _UNIT_VALUE_TYPES:
        return {"value": default, "unit": spec["unit"]}
    return default


def _validate_effect(effect):
    _check_closed_keys(effect, _EFFECT_KEYS, "effet")
    eid = effect.get("id")
    if (not isinstance(eid, str) or len(eid) > MAX_EFFECT_ID_LEN
            or not _EFFECT_ID.match(eid)):
        _err("invalid_effect_id", "identifiant d'effet invalide")
    fallback = _validate_fallback(effect)
    params = effect.get("params")
    if not isinstance(params, list) or len(params) > MAX_PARAMS:
        _err("invalid_params", "params doit être une liste bornée")
    specs = []
    seen = set()
    for raw in params:
        spec = _validate_param_spec(raw)
        if spec["id"] in seen:
            _err("duplicate_param", "paramètre en double", spec["id"])
        seen.add(spec["id"])
        specs.append(spec)
    return {"id": eid, "gpu": effect["gpu"], "fallback": fallback,
            "params": specs}


def _check_step(spec, value, pid):
    """Valeur sur la grille min + k*step, exactement. Aucun snap."""
    if "step" not in spec:
        return
    ratio = ((Fraction(Decimal(str(value)))
              - Fraction(Decimal(str(spec["min"]))))
             / Fraction(Decimal(str(spec["step"]))))
    if ratio.denominator != 1:
        _err("off_step", "valeur hors pas déclaré (aucun snap)", pid)


def _check_bounds(spec, value, pid):
    if value < spec["min"] or value > spec["max"]:
        _err("out_of_range",
             "valeur hors bornes déclarées (aucun clamp)", pid)


def _validate_value(spec, raw):
    """Valide une valeur IA contre son paramètre ; rend la valeur nue."""
    pid, ptype = spec["id"], spec["type"]
    if ptype in _UNIT_VALUE_TYPES:
        _check_closed_keys(raw, _VALUE_KEYS, "valeur")
        if set(raw) != _VALUE_KEYS:
            _err("missing_unit",
                 "valeur numérique sans unité explicite", pid)
        if raw["unit"] != spec["unit"]:
            _err("unit_mismatch",
                 "unité différente de celle déclarée (aucune conversion)",
                 pid)
        value = raw["value"]
    else:
        value = raw

    if ptype == "boolean":
        if not isinstance(value, bool):
            _err("type_mismatch", "booléen attendu", pid)
        return value
    if ptype == "enum":
        if not isinstance(value, str) or value not in spec["options"]:
            _err("invalid_option", "option d'enum inconnue", pid)
        return value
    if ptype == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            _err("type_mismatch", "entier attendu (pas de float)", pid)
        _finite_number(value, "valeur", pid)
        _check_bounds(spec, value, pid)
        _check_step(spec, value, pid)
        return value
    if ptype == "number":
        _finite_number(value, "valeur", pid)
        _check_bounds(spec, value, pid)
        _check_step(spec, value, pid)
        return _norm(value)
    if ptype == "color":
        return _validate_components(spec, value, 3, 0.0, 1.0)
    # point
    return _validate_components(
        spec, value, 2, spec["min"], spec["max"])


def _validate_components(spec, value, count, lo, hi):
    pid = spec["id"]
    if not isinstance(value, (list, tuple)) or len(value) != count:
        _err("type_mismatch", f"{count} composantes attendues", pid)
    out = []
    for component in value:
        _finite_number(component, "composante", pid)
        if component < lo or component > hi:
            _err("out_of_range",
                 "composante hors bornes (aucun clamp)", pid)
        if spec["type"] == "point":
            _check_step(spec, component, pid)
        out.append(_norm(component))
    return out


def _resolve(effect, values, what):
    """État complet résolu (défauts inclus), refus atomique."""
    if not isinstance(values, dict) or len(values) > MAX_PARAMS:
        _err("type_mismatch", f"{what} doit être un objet borné")
    by_id = {s["id"]: s for s in effect["params"]}
    for key in values:
        if not isinstance(key, str) or key not in by_id:
            # Ne jamais recopier la clé inconnue (non bornée) en sortie.
            _err("unknown_param", "paramètre inconnu pour cet effet")
    resolved = {}
    for spec in effect["params"]:
        if spec["id"] in values:
            resolved[spec["id"]] = _validate_value(spec, values[spec["id"]])
        else:
            default = spec["default"]
            resolved[spec["id"]] = (
                list(default) if isinstance(default, list) else default)
    return resolved


def _bounded(response):
    """Budget de réponse : mesuré, jamais tronqué en silence.

    ``response_bytes`` se compte lui-même : la taille annoncée est la
    taille sérialisée exacte (JSON compact, pire des deux encodages
    ``ensure_ascii`` False/True).
    """
    response["response_bytes"] = 0
    for _ in range(4):  # converge dès que le nombre de chiffres se fixe
        size = max(
            len(json.dumps(response, ensure_ascii=ascii_only,
                           separators=(",", ":")).encode(
                               "ascii" if ascii_only else "utf-8"))
            for ascii_only in (False, True))
        if size == response["response_bytes"]:
            break
        response["response_bytes"] = size
    if response["response_bytes"] > MAX_RESPONSE_BYTES:
        _err("response_budget_exceeded",
             "réponse au-dessus du budget d'octets")
    return response


def describe_effect(effect):
    """Descripteur borné présenté à l'IA (refuse un GPU sans repli)."""
    valid = _validate_effect(effect)
    return _bounded({
        "schema": SCHEMA,
        "effect_id": valid["id"],
        "gpu": valid["gpu"],
        "fallback": valid["fallback"],
        "params": valid["params"],
    })


def validate_params(effect, values):
    """Valide un jeu de valeurs ; rend l'état résolu complet.

    Refus atomique : une seule valeur invalide (NaN, hors bornes,
    paramètre inconnu…) refuse tout, rien n'est clampé ni partiel.
    """
    valid = _validate_effect(effect)
    resolved = _resolve(valid, values, "values")
    return _bounded({
        "schema": SCHEMA,
        "effect_id": valid["id"],
        "gpu": valid["gpu"],
        "fallback": valid["fallback"],
        "values": resolved,
    })


def preview(effect, current, proposed):
    """Aperçu avant/après de paramètres (aucun rendu, aucun pixel).

    ``current`` : état courant (partiel accepté, défauts inclus).
    ``proposed`` : patch partiel appliqué sur l'état courant résolu.
    Rend avant, après, changements dans l'ordre du descripteur
    (delta pour number/integer, delta par composante pour
    color/point) et ``noop`` si rien ne change.
    """
    valid = _validate_effect(effect)
    before = _resolve(valid, current, "current")
    if not isinstance(proposed, dict) or len(proposed) > MAX_PARAMS:
        _err("type_mismatch", "proposed doit être un objet borné")
    by_id = {s["id"]: s for s in valid["params"]}
    for key in proposed:
        if not isinstance(key, str) or key not in by_id:
            _err("unknown_param", "paramètre inconnu pour cet effet")
    after = {k: (list(v) if isinstance(v, list) else v)
             for k, v in before.items()}
    for spec in valid["params"]:
        if spec["id"] in proposed:
            after[spec["id"]] = _validate_value(
                spec, proposed[spec["id"]])

    changes = []
    for spec in valid["params"]:
        pid = spec["id"]
        if before[pid] == after[pid]:
            continue
        change = {"param": pid, "unit": spec["unit"],
                  "before": before[pid], "after": after[pid]}
        if spec["type"] in ("number", "integer"):
            change["delta"] = _norm(after[pid] - before[pid])
        elif spec["type"] in ("color", "point"):
            change["delta"] = [
                _norm(a - b) for a, b in zip(after[pid], before[pid])]
        changes.append(change)

    return _bounded({
        "schema": SCHEMA,
        "effect_id": valid["id"],
        "gpu": valid["gpu"],
        "fallback": valid["fallback"],
        "before": before,
        "after": after,
        "changes": changes,
        "noop": not changes,
        "preview_kind": "parameters_only_no_render",
    })
