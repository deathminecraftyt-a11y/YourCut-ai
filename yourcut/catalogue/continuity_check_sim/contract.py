"""Contrat simulé « contrôle de continuité IA » — logique pure déclarative.

But : définir, avant tout branchement moteur/MCP, ce qu'une IA peut
demander comme contrôle de continuité **entre plans déjà décrits par
l'hôte**, et quelles alertes bornées elle reçoit en retour.

Ce prototype n'analyse aucun pixel, ne lit aucun fichier, n'identifie
aucune personne et ne corrige rien : toutes les valeurs (direction du
regard/mouvement, axe caméra, température, luminance, accessoires,
tenues) sont **déclarées par l'hôte** et ressortent avec la confiance
``declared_unverified`` (« déclaré non vérifié »). Les personnages ne
sont désignés que par des rôles opaques (``role_id``), sans identité
ni biométrie. La sortie est une proposition d'alertes pour revue
humaine : jamais appliquée, aucun plan désigné pour suppression
automatique ; toute correction future exigerait un plan exact, un
aperçu et une approbation humaine (hors de ce prototype).

Temps et mesures rationnels : chaque valeur exacte est un objet
``{"num": int, "den": int}``, jamais un flottant — les décisions
(seuils, sévérités) sont donc exactes, sans ambiguïté binaire. La
forme canonique sortie est réduite (2/4 ressort 1/2).

Règles fail-closed (refus nommés, aucun résultat partiel) :
- schéma fermé à tous les niveaux : champ inconnu refusé ; les clés
  d'identité/biométrie, de chemin/URL, de correction automatique et
  de verdict revendiqué (``safe``…) ont leurs refus nommés propres —
  un verdict « safe » déclaré par l'appelant n'est jamais cru ;
- booléen déguisé en nombre, flottant (même 1.0), chaîne numérique,
  dénominateur nul/négatif/démesuré = refus ;
- plans ordonnés, monotones, sans chevauchement (adjacence
  fin == début suivant et trous autorisés), identifiants opaques
  uniques, aucun chemin libre (``/``, ``\\``, ``:``, ``..`` refusés) ;
- règles activées fermées et uniques ; seuils exacts bornés,
  obligatoires si la règle est activée, refusés si elle ne l'est pas
  (tolérances explicites, jamais devinées) ;
- événements de continuité déclarés (accessoire apparu/disparu,
  tenue changée) : ils n'excusent que le changement exact visé
  (rôle + objet + sens) ; un événement qui ne correspond à aucun
  changement réel déclaré, ou posé hors raccord même scène, est
  refusé — pas d'excuse en blanc ;
- bornes anti-abus : plans, personnages/accessoires par plan,
  événements, labels, taille JSON d'entrée, alertes retournées et
  recommandations ; toute troncature est signalée avec les totaux
  réels (compteurs totaux et retournés séparés).

Contrôles (paires adjacentes d'une même scène déclarée seulement ;
un changement de scène déclaré coupe tous les contrôles, y compris
la durée courte du premier plan de la nouvelle scène) :
- ``direction_inversion`` : regard gauche↔droite, mouvement
  gauche↔droite (``center``/``up``/``down``/``static``/``none``… ne
  sont jamais des inversions) ;
- ``camera_axis_jump`` : axe caméra déclaré gauche↔droite
  (``on_axis``/``none`` neutres) ;
- ``light_color_shift`` : écart de température (K) ou de luminance
  (0..1) strictement au-delà du seuil déclaré (égalité = toléré) ;
- ``prop_wardrobe_change`` : accessoire apparu/disparu ou tenue
  changée, pour un rôle présent dans les deux plans, sans événement
  déclaré correspondant. Un rôle absent d'un des deux plans n'est
  pas signalé (cadrage possible) : limite assumée, documentée ;
- ``short_cut`` : durée du plan d'arrivée strictement sous le
  minimum déclaré (égalité = toléré).

Sévérités déterministes (``low`` < ``medium`` < ``high`` <
``critical``), calculées en rationnels exacts ; alertes triées par
sévérité décroissante puis position/règle/détail, avant troncature,
pour ne jamais masquer une alerte grave derrière des alertes
mineures. Idempotence et non-mutation des entrées garanties.

Voir docs/catalogue/continuity-check-sim.md.
"""

from __future__ import annotations

import json
import re
import unicodedata
from fractions import Fraction

SCHEMA = "yourcut.continuity-check/1"
RESULT_SCHEMA = "yourcut.continuity-check-result/1"
CONFIDENCE = "declared_unverified"

MAX_SHOTS = 200
MAX_CHARACTERS_PER_SHOT = 8
MAX_PROPS_PER_CHARACTER = 16
MAX_EVENTS_PER_SHOT = 32
MAX_ID_CHARS = 64
MAX_LABEL_CHARS = 80
MAX_ALERTS_RETURNED = 200
MAX_RECOMMENDATIONS = 50
MAX_INPUT_JSON_BYTES = 262_144
MAX_SCAN_NODES = 20_000
MAX_SCAN_DEPTH = 12
MAX_DENOMINATOR = 1_000_000
MAX_NUMERATOR = 10**12
MAX_TIMELINE_S = 43_200            # 12 h, fin de plan incluse
MIN_TEMPERATURE_K = 1_000
MAX_TEMPERATURE_K = 12_000
MAX_TEMPERATURE_DELTA_K = 5_000
MAX_MIN_SHOT_DURATION_S = 60

RULES = (
    "direction_inversion",
    "camera_axis_jump",
    "light_color_shift",
    "prop_wardrobe_change",
    "short_cut",
)
SEVERITIES = ("low", "medium", "high", "critical")
GAZE_DIRECTIONS = ("left", "right", "center", "up", "down", "none")
MOVEMENT_DIRECTIONS = (
    "left", "right", "toward_camera", "away_from_camera", "static", "none",
)
CAMERA_AXIS_SIDES = ("left", "right", "on_axis", "none")
EVENT_KINDS = ("prop_appears", "prop_disappears", "wardrobe_changed")

# Clés refusées avec un code nommé propre, où qu'elles apparaissent.
_FORBIDDEN_KEYS = {
    # identité / biométrie : rôles opaques seulement
    "person_name": "identity_forbidden", "name": "identity_forbidden",
    "identity": "identity_forbidden", "face_id": "identity_forbidden",
    "face_embedding": "identity_forbidden",
    "biometric": "identity_forbidden", "biometrics": "identity_forbidden",
    "actor": "identity_forbidden", "real_name": "identity_forbidden",
    # chemins / médias libres : identifiants opaques seulement
    "path": "path_forbidden", "file": "path_forbidden",
    "file_path": "path_forbidden", "media_path": "path_forbidden",
    "url": "path_forbidden", "uri": "path_forbidden",
    "filename": "path_forbidden",
    # correction automatique : proposition seulement
    "auto_fix": "auto_correction_forbidden",
    "auto_correct": "auto_correction_forbidden",
    "correction": "auto_correction_forbidden",
    "apply": "auto_correction_forbidden",
    "delete_shot": "auto_correction_forbidden",
    "delete_shots": "auto_correction_forbidden",
    "remove_shot": "auto_correction_forbidden",
    # verdict revendiqué : jamais cru, toujours refusé
    "safe": "claimed_verdict_forbidden",
    "verdict": "claimed_verdict_forbidden",
    "continuity_ok": "claimed_verdict_forbidden",
    "approved": "claimed_verdict_forbidden",
}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SEVERITY_RANK = {name: rank for rank, name in enumerate(SEVERITIES)}


class ContinuityCheckError(ValueError):
    """Refus nommé du contrat ; ``code`` est stable et testable."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


def _fail(code: str, detail: str = "") -> None:
    raise ContinuityCheckError(code, detail)


# ---------------------------------------------------------------- scan

def _scan_forbidden(request: object) -> None:
    """Balayage itératif borné : clés interdites, profondeur, volume."""
    stack: list[tuple[object, int]] = [(request, 0)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if nodes > MAX_SCAN_NODES:
            _fail("input_too_large", "trop de noeuds")
        if depth > MAX_SCAN_DEPTH:
            _fail("input_too_deep", "imbrication excessive")
        if isinstance(node, dict):
            for key, value in node.items():
                if not isinstance(key, str) or len(key) > MAX_ID_CHARS:
                    _fail("invalid_key", "clé non textuelle ou trop longue")
                code = _FORBIDDEN_KEYS.get(key)
                if code is not None:
                    _fail(code, key)
                stack.append((value, depth + 1))
        elif isinstance(node, (list, tuple)):
            stack.extend((item, depth + 1) for item in node)


def _check_json_size(request: dict) -> None:
    try:
        encoded = json.dumps(request, ensure_ascii=False,
                             allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        _fail("invalid_type", "entrée non sérialisable en JSON strict")
    if len(encoded) > MAX_INPUT_JSON_BYTES:
        _fail("input_too_large", f"{len(encoded)} octets JSON")


# ------------------------------------------------------------- helpers

def _closed_keys(obj: object, required: set, optional: set, where: str) -> dict:
    if not isinstance(obj, dict):
        _fail("invalid_type", where)
    keys = set(obj)
    unknown = keys - required - optional
    if unknown:
        _fail("unknown_field", f"{where}.{sorted(unknown)[0]}")
    missing = required - keys
    if missing:
        _fail("missing_field", f"{where}.{sorted(missing)[0]}")
    return obj


def _opaque_id(value: object, where: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value) \
            or ".." in value or value.endswith("."):
        _fail("invalid_opaque_id", where)
    return value


def _label(value: object, where: str) -> str:
    if not isinstance(value, str) or not value \
            or len(value) > MAX_LABEL_CHARS:
        _fail("invalid_label", where)
    if unicodedata.normalize("NFC", value) != value:
        _fail("invalid_label", f"{where} non NFC")
    for char in value:
        category = unicodedata.category(char)
        if category.startswith("C") or char in "‪‫‬‭‮⁦⁧⁨⁩":
            _fail("invalid_label", f"{where} caractère de contrôle")
    if "://" in value or value.startswith(("/", "\\")) or "\\" in value:
        _fail("invalid_label", f"{where} ressemble à un chemin")
    return value


def _rational(value: object, where: str) -> Fraction:
    obj = _closed_keys(value, {"num", "den"}, set(), where)
    num, den = obj["num"], obj["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail("invalid_rational", f"{where}.{name}")
    if den < 1 or den > MAX_DENOMINATOR or abs(num) > MAX_NUMERATOR:
        _fail("rational_out_of_bounds", where)
    return Fraction(num, den)


def _rational_out(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def _closed_enum(value: object, allowed: tuple, where: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        _fail("invalid_enum", where)
    return value


def _bounded_list(value: object, maximum: int, where: str,
                  *, allow_empty: bool = True) -> list:
    if not isinstance(value, list):
        _fail("invalid_type", where)
    if len(value) > maximum:
        _fail("too_many_items", where)
    if not allow_empty and not value:
        _fail("empty_list", where)
    return value


# ------------------------------------------------------------ validation

def _validate_character(raw: object, where: str) -> dict:
    obj = _closed_keys(raw, {"role_id", "wardrobe_id", "prop_ids"},
                       set(), where)
    wardrobe = obj["wardrobe_id"]
    if wardrobe is not None:
        wardrobe = _opaque_id(wardrobe, f"{where}.wardrobe_id")
    props_raw = _bounded_list(obj["prop_ids"], MAX_PROPS_PER_CHARACTER,
                              f"{where}.prop_ids")
    props = [_opaque_id(p, f"{where}.prop_ids") for p in props_raw]
    if len(set(props)) != len(props):
        _fail("duplicate_prop_id", where)
    return {
        "role_id": _opaque_id(obj["role_id"], f"{where}.role_id"),
        "wardrobe_id": wardrobe,
        "prop_ids": props,
    }


def _validate_event(raw: object, where: str) -> dict:
    obj = _closed_keys(raw, {"kind", "role_id", "item_id"}, set(), where)
    return {
        "kind": _closed_enum(obj["kind"], EVENT_KINDS, f"{where}.kind"),
        "role_id": _opaque_id(obj["role_id"], f"{where}.role_id"),
        "item_id": _opaque_id(obj["item_id"], f"{where}.item_id"),
    }


def _validate_shot(raw: object, index: int) -> dict:
    where = f"shots[{index}]"
    obj = _closed_keys(
        raw,
        {"shot_id", "scene_id", "start_s", "duration_s", "gaze_direction",
         "movement_direction", "camera_axis_side", "color_temperature_k",
         "luminance", "characters", "continuity_events"},
        {"label"},
        where,
    )
    start = _rational(obj["start_s"], f"{where}.start_s")
    duration = _rational(obj["duration_s"], f"{where}.duration_s")
    if start < 0 or duration <= 0 or start + duration > MAX_TIMELINE_S:
        _fail("shot_time_out_of_bounds", where)
    temperature = _rational(obj["color_temperature_k"],
                            f"{where}.color_temperature_k")
    if not MIN_TEMPERATURE_K <= temperature <= MAX_TEMPERATURE_K:
        _fail("temperature_out_of_bounds", where)
    luminance = _rational(obj["luminance"], f"{where}.luminance")
    if not 0 <= luminance <= 1:
        _fail("luminance_out_of_bounds", where)
    characters_raw = _bounded_list(obj["characters"],
                                   MAX_CHARACTERS_PER_SHOT,
                                   f"{where}.characters")
    characters = [_validate_character(c, f"{where}.characters[{i}]")
                  for i, c in enumerate(characters_raw)]
    roles = [c["role_id"] for c in characters]
    if len(set(roles)) != len(roles):
        _fail("duplicate_role_id", where)
    events_raw = _bounded_list(obj["continuity_events"],
                               MAX_EVENTS_PER_SHOT,
                               f"{where}.continuity_events")
    events = [_validate_event(e, f"{where}.continuity_events[{i}]")
              for i, e in enumerate(events_raw)]
    event_keys = [(e["kind"], e["role_id"], e["item_id"]) for e in events]
    if len(set(event_keys)) != len(event_keys):
        _fail("duplicate_event", where)
    shot = {
        "shot_id": _opaque_id(obj["shot_id"], f"{where}.shot_id"),
        "scene_id": _opaque_id(obj["scene_id"], f"{where}.scene_id"),
        "start": start,
        "duration": duration,
        "gaze_direction": _closed_enum(obj["gaze_direction"],
                                       GAZE_DIRECTIONS,
                                       f"{where}.gaze_direction"),
        "movement_direction": _closed_enum(obj["movement_direction"],
                                           MOVEMENT_DIRECTIONS,
                                           f"{where}.movement_direction"),
        "camera_axis_side": _closed_enum(obj["camera_axis_side"],
                                         CAMERA_AXIS_SIDES,
                                         f"{where}.camera_axis_side"),
        "temperature": temperature,
        "luminance": luminance,
        "characters": characters,
        "events": events,
    }
    if "label" in obj:
        shot["label"] = _label(obj["label"], f"{where}.label")
    return shot


_THRESHOLD_FIELDS = {
    "light_color_shift": ("temperature_delta_k_max", "luminance_delta_max"),
    "short_cut": ("min_shot_duration_s",),
}


def _validate_rules(raw: object) -> dict:
    obj = _closed_keys(
        raw,
        {"enabled"},
        {"temperature_delta_k_max", "luminance_delta_max",
         "min_shot_duration_s", "max_alerts"},
        "rules",
    )
    enabled_raw = _bounded_list(obj["enabled"], len(RULES), "rules.enabled",
                                allow_empty=False)
    enabled = [_closed_enum(r, RULES, "rules.enabled") for r in enabled_raw]
    if len(set(enabled)) != len(enabled):
        _fail("duplicate_rule", "rules.enabled")
    # Seuils : obligatoires si la règle est activée, refusés sinon.
    for rule, fields in _THRESHOLD_FIELDS.items():
        for field in fields:
            if rule in enabled and field not in obj:
                _fail("missing_threshold", f"rules.{field}")
            if rule not in enabled and field in obj:
                _fail("unused_threshold", f"rules.{field}")
    rules: dict = {"enabled": enabled, "max_alerts": MAX_ALERTS_RETURNED}
    if "temperature_delta_k_max" in obj:
        value = _rational(obj["temperature_delta_k_max"],
                          "rules.temperature_delta_k_max")
        if not 0 < value <= MAX_TEMPERATURE_DELTA_K:
            _fail("threshold_out_of_bounds", "rules.temperature_delta_k_max")
        rules["temperature_delta_k_max"] = value
    if "luminance_delta_max" in obj:
        value = _rational(obj["luminance_delta_max"],
                          "rules.luminance_delta_max")
        if not 0 < value <= 1:
            _fail("threshold_out_of_bounds", "rules.luminance_delta_max")
        rules["luminance_delta_max"] = value
    if "min_shot_duration_s" in obj:
        value = _rational(obj["min_shot_duration_s"],
                          "rules.min_shot_duration_s")
        if not 0 < value <= MAX_MIN_SHOT_DURATION_S:
            _fail("threshold_out_of_bounds", "rules.min_shot_duration_s")
        rules["min_shot_duration_s"] = value
    if "max_alerts" in obj:
        value = obj["max_alerts"]
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= MAX_ALERTS_RETURNED:
            _fail("max_alerts_out_of_bounds", "rules.max_alerts")
        rules["max_alerts"] = value
    return rules


def _validate_request(request: object) -> tuple[list, dict]:
    if not isinstance(request, dict):
        _fail("invalid_type", "request")
    _scan_forbidden(request)
    _check_json_size(request)
    obj = _closed_keys(request, {"schema", "shots", "rules"}, set(),
                       "request")
    if obj["schema"] != SCHEMA:
        _fail("unknown_schema", "request.schema")
    shots_raw = _bounded_list(obj["shots"], MAX_SHOTS, "shots",
                              allow_empty=False)
    shots = [_validate_shot(s, i) for i, s in enumerate(shots_raw)]
    ids = [s["shot_id"] for s in shots]
    if len(set(ids)) != len(ids):
        _fail("duplicate_shot_id", "shots")
    for prev, cur in zip(shots, shots[1:]):
        if cur["start"] < prev["start"]:
            _fail("shots_not_monotone", cur["shot_id"])
        if cur["start"] < prev["start"] + prev["duration"]:
            _fail("shots_overlap", cur["shot_id"])
    return shots, _validate_rules(obj["rules"])


# --------------------------------------------------------------- checks

def _ratio_severity(delta: Fraction, threshold: Fraction) -> str:
    """Sévérité selon le dépassement exact du seuil (delta > seuil)."""
    if delta >= 4 * threshold:
        return "critical"
    if delta >= 2 * threshold:
        return "high"
    return "medium"


def _alert(rule: str, severity: str, pair_index: int, prev: dict,
           cur: dict, detail: str, declared: dict,
           message_fr: str) -> dict:
    return {
        "rule": rule,
        "severity": severity,
        "shot_ids": [prev["shot_id"], cur["shot_id"]],
        "scene_id": cur["scene_id"],
        "detail": detail,
        "declared_values": declared,
        "message_fr": message_fr,
        "_pair_index": pair_index,
    }


def _expected_events(prev: dict, cur: dict) -> set:
    """Changements accessoire/tenue réels déclarés entre les deux plans.

    Retourne l'ensemble des événements (kind, role_id, item_id) qui
    excuseraient exactement ces changements. Pour une tenue changée,
    ``item_id`` est la nouvelle tenue, ou l'ancienne si la nouvelle
    est ``None``.
    """
    prev_roles = {c["role_id"]: c for c in prev["characters"]}
    expected = set()
    for char in cur["characters"]:
        before = prev_roles.get(char["role_id"])
        if before is None:
            continue  # rôle absent d'un plan : cadrage possible, non signalé
        for prop in sorted(set(char["prop_ids"]) - set(before["prop_ids"])):
            expected.add(("prop_appears", char["role_id"], prop))
        for prop in sorted(set(before["prop_ids"]) - set(char["prop_ids"])):
            expected.add(("prop_disappears", char["role_id"], prop))
        if char["wardrobe_id"] != before["wardrobe_id"]:
            item = char["wardrobe_id"] or before["wardrobe_id"]
            expected.add(("wardrobe_changed", char["role_id"], item))
    return expected


def _check_pair(pair_index: int, prev: dict, cur: dict,
                rules: dict) -> list:
    enabled = set(rules["enabled"])
    alerts: list = []

    # Événements déclarés : chacun doit excuser un changement exact,
    # même si la règle accessoire/tenue n'est pas activée (fail-closed :
    # une excuse en blanc ou incohérente est refusée, jamais ignorée).
    expected = _expected_events(prev, cur)
    declared_events = {(e["kind"], e["role_id"], e["item_id"])
                       for e in cur["events"]}
    inconsistent = declared_events - expected
    if inconsistent:
        kind, role, item = sorted(inconsistent)[0]
        _fail("inconsistent_declared_event", f"{kind}/{role}/{item}")

    if "direction_inversion" in enabled:
        for field in ("gaze_direction", "movement_direction"):
            if {prev[field], cur[field]} == {"left", "right"}:
                alerts.append(_alert(
                    "direction_inversion", "medium", pair_index, prev, cur,
                    field,
                    {"from": prev[field], "to": cur[field]},
                    f"Inversion déclarée de {field} entre les deux plans.",
                ))
    if "camera_axis_jump" in enabled:
        if {prev["camera_axis_side"], cur["camera_axis_side"]} \
                == {"left", "right"}:
            alerts.append(_alert(
                "camera_axis_jump", "high", pair_index, prev, cur,
                "camera_axis_side",
                {"from": prev["camera_axis_side"],
                 "to": cur["camera_axis_side"]},
                "Saut d'axe caméra déclaré entre les deux plans.",
            ))
    if "light_color_shift" in enabled:
        temp_delta = abs(cur["temperature"] - prev["temperature"])
        temp_max = rules["temperature_delta_k_max"]
        if temp_delta > temp_max:
            alerts.append(_alert(
                "light_color_shift",
                _ratio_severity(temp_delta, temp_max),
                pair_index, prev, cur, "color_temperature_k",
                {"from": _rational_out(prev["temperature"]),
                 "to": _rational_out(cur["temperature"]),
                 "delta": _rational_out(temp_delta),
                 "threshold_max": _rational_out(temp_max)},
                "Écart de température de couleur déclaré au-delà du seuil.",
            ))
        lum_delta = abs(cur["luminance"] - prev["luminance"])
        lum_max = rules["luminance_delta_max"]
        if lum_delta > lum_max:
            alerts.append(_alert(
                "light_color_shift",
                _ratio_severity(lum_delta, lum_max),
                pair_index, prev, cur, "luminance",
                {"from": _rational_out(prev["luminance"]),
                 "to": _rational_out(cur["luminance"]),
                 "delta": _rational_out(lum_delta),
                 "threshold_max": _rational_out(lum_max)},
                "Écart de luminance déclaré au-delà du seuil.",
            ))
    if "prop_wardrobe_change" in enabled:
        prev_roles = {c["role_id"]: c for c in prev["characters"]}
        for kind, role, item in sorted(expected - declared_events):
            char = next(c for c in cur["characters"]
                        if c["role_id"] == role)
            before = prev_roles[role]
            if kind == "wardrobe_changed":
                declared = {"role_id": role,
                            "from_wardrobe_id": before["wardrobe_id"],
                            "to_wardrobe_id": char["wardrobe_id"]}
                severity = "high"
                message = "Tenue déclarée changée sans événement déclaré."
            else:
                declared = {"role_id": role, "item_id": item,
                            "change": kind}
                severity = "medium"
                message = ("Accessoire déclaré apparu/disparu sans "
                           "événement déclaré.")
            alerts.append(_alert(
                "prop_wardrobe_change", severity, pair_index, prev, cur,
                f"{kind}:{role}:{item}", declared, message,
            ))
    if "short_cut" in enabled:
        minimum = rules["min_shot_duration_s"]
        if cur["duration"] < minimum:
            if cur["duration"] * 4 <= minimum:
                severity = "critical"
            elif cur["duration"] * 2 <= minimum:
                severity = "high"
            else:
                severity = "medium"
            alerts.append(_alert(
                "short_cut", severity, pair_index, prev, cur,
                "duration_s",
                {"duration_s": _rational_out(cur["duration"]),
                 "min_shot_duration_s": _rational_out(minimum)},
                "Durée du plan d'arrivée déclarée sous le minimum.",
            ))
    return alerts


# ------------------------------------------------------------------ API

def check_continuity(request: dict) -> dict:
    """Contrôle déclaratif de continuité ; proposition seulement.

    Lève :class:`ContinuityCheckError` (refus nommé) sur toute entrée
    invalide — jamais de résultat partiel. N'applique rien, ne désigne
    aucun plan à supprimer, ne revendique aucun verdict « safe » :
    ``no_alerts_on_declared_data`` signifie seulement qu'aucune règle
    activée n'a déclenché sur les valeurs déclarées non vérifiées.
    """
    shots, rules = _validate_request(request)

    if shots[0]["events"]:
        _fail("event_without_same_scene_cut", shots[0]["shot_id"])
    all_alerts: list = []
    same_scene_pairs = 0
    for index, (prev, cur) in enumerate(zip(shots, shots[1:])):
        if prev["scene_id"] != cur["scene_id"]:
            if cur["events"]:
                _fail("event_without_same_scene_cut", cur["shot_id"])
            continue
        same_scene_pairs += 1
        all_alerts.extend(_check_pair(index, prev, cur, rules))

    all_alerts.sort(key=lambda a: (
        -_SEVERITY_RANK[a["severity"]],
        a["_pair_index"],
        a["rule"],
        a["detail"],
    ))
    total = len(all_alerts)
    returned = all_alerts[: rules["max_alerts"]]

    def counters(alerts: list) -> dict:
        by_rule = {rule: 0 for rule in RULES}
        by_severity = {sev: 0 for sev in SEVERITIES}
        for alert in alerts:
            by_rule[alert["rule"]] += 1
            by_severity[alert["severity"]] += 1
        return {"by_rule": by_rule, "by_severity": by_severity}

    public_alerts = []
    for position, alert in enumerate(returned, start=1):
        public = {k: v for k, v in alert.items() if not k.startswith("_")}
        public_alerts.append({"alert_id": f"alert-{position:04d}", **public})

    recommendations = [
        {
            "kind": "human_review",
            "alert_id": alert["alert_id"],
            "rule": alert["rule"],
            "shot_ids": list(alert["shot_ids"]),
            "action_fr": ("Revoir manuellement ce raccord sur les "
                          "valeurs déclarées ; aucune correction "
                          "automatique."),
        }
        for alert in public_alerts[:MAX_RECOMMENDATIONS]
    ]

    adjacent_pairs = max(0, len(shots) - 1)
    return {
        "schema": RESULT_SCHEMA,
        "status": "alerts_found" if total else "no_alerts_on_declared_data",
        "confidence": CONFIDENCE,
        "applied": False,
        "auto_correction": False,
        "shots_checked": len(shots),
        "adjacent_pairs_checked": adjacent_pairs,
        "same_scene_pairs_checked": same_scene_pairs,
        "cross_scene_pairs_skipped": adjacent_pairs - same_scene_pairs,
        "enabled_rules": list(rules["enabled"]),
        "alerts": public_alerts,
        "alerts_total": total,
        "alerts_returned": len(public_alerts),
        "alerts_truncated": total > len(public_alerts),
        "counters_total": counters(all_alerts),
        "counters_returned": counters(returned),
        "recommendations": recommendations,
        # Total réel : une recommandation potentielle par alerte totale,
        # pas seulement par alerte retournée (troncature signalée).
        "recommendations_total": total,
        "recommendations_truncated": total > len(recommendations),
        "correction_policy": {
            "proposal_only": True,
            "requires_exact_plan": True,
            "requires_preview": True,
            "requires_human_approval": True,
            "auto_delete_shot_ids": [],
        },
        "notes_fr": [
            "Valeurs déclarées par l'hôte, non vérifiées : aucun pixel "
            "analysé, aucune personne identifiée.",
            "Absence d'alerte ne prouve pas la continuité réelle ; "
            "seules les règles activées ont été contrôlées.",
            "Aucune correction appliquée ni plan désigné pour "
            "suppression automatique.",
        ],
    }
