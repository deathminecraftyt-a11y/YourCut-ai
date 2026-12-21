"""Contrat pur « analyse mouvement caméra IA » (simulation) — YourCut AI.

Aucune I/O, aucun moteur, aucun pixel : l'hôte déclare des segments de
mouvement caméra déjà décrits (pan/tilt/roll/dolly/zoom/shake, types
fermés), avec amplitudes/vitesses rationnelles exactes et confiance
déclarée. Ce module valide fail-closed, calcule des statistiques exactes
(``Fraction``) et produit une **proposition de revue seulement** :
``applied`` vaut toujours ``False``, aucune correction automatique,
aucune stabilisation, jamais.

Décisions de contrat (détail : ``docs/catalogue/camera-motion-sim.md``) :

- entrée JSON-like stricte : seuls dict/list/str/int sont admis ;
  flottants (même ``1.0``), booléens déguisés, ``None``, tuples et
  types non-plats sont refusés nommément — aucune ambiguïté numérique ;
- aucun chemin libre, aucun champ de correction automatique, aucun
  secret : clés et valeurs d'allure chemin refusées avant structure ;
- segments bornés, ordonnés, sans chevauchement ni doublon, dans la
  durée déclarée ; amplitudes/vitesses rationnelles bornées par type ;
- vitesse déclarée (pic) incohérente avec la moyenne amplitude/durée
  (hors shake) = refus, pas un avertissement silencieux ;
- sortie bornée : avertissements/actions/listés plafonnés avec
  troncature signalée (total + booléen), hash canonique stable,
  fonction pure idempotente et sans mutation de l'entrée.
"""
from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

SCHEMA = "yourcut.camera-motion-sim/1"
RESULT_SCHEMA = "yourcut.camera-motion-sim-result/1"

MAX_DURATION_MS = 3_600_000          # piste déclarée <= 1 h
MAX_SEGMENTS = 512
MAX_WARNINGS = 64
MAX_ACTIONS = 64
MAX_LISTED_IDS = 128
MAX_ERRORS = 64
_MAX_NODES = 20_000                  # budget de scan anti-abus
_MAX_DEPTH = 6
_MAX_STRING = 128
_MAX_INT = 10 ** 12                  # tout entier au-delà : refus
_MAX_RATIONAL_NUM = 10 ** 9
_MAX_RATIONAL_DEN = 10 ** 6

MOTION_TYPES = ("pan", "tilt", "roll", "dolly", "zoom", "shake")

DIRECTIONS = {
    "pan": ("left", "right"),
    "tilt": ("up", "down"),
    "roll": ("clockwise", "counterclockwise"),
    "dolly": ("in", "out"),
    "zoom": ("in", "out"),
    "shake": ("multi",),
}
# Signe pour l'amplitude nette (shake : pas de signe, net = None).
_DIRECTION_SIGN = {
    "right": 1, "left": -1, "up": 1, "down": -1,
    "clockwise": 1, "counterclockwise": -1, "in": 1, "out": -1,
}
_OPPOSITE = {
    "left": "right", "right": "left", "up": "down", "down": "up",
    "clockwise": "counterclockwise", "counterclockwise": "clockwise",
    "in": "out", "out": "in",
}

UNITS = {
    "pan": ("deg", "deg_per_s"),
    "tilt": ("deg", "deg_per_s"),
    "roll": ("deg", "deg_per_s"),
    "dolly": ("m", "m_per_s"),
    "zoom": ("ratio", "ratio_per_s"),
    "shake": ("deg", "deg_per_s"),
}
AMPLITUDE_BOUNDS = {
    "pan": Fraction(180), "tilt": Fraction(180), "roll": Fraction(90),
    "dolly": Fraction(100), "zoom": Fraction(8), "shake": Fraction(15),
}
SPEED_BOUNDS = {
    "pan": Fraction(120), "tilt": Fraction(120), "roll": Fraction(90),
    "dolly": Fraction(10), "zoom": Fraction(4), "shake": Fraction(60),
}

DEFAULT_SHAKE_SPEED_THRESHOLD = Fraction(10)     # deg/s, strictement au-delà
DEFAULT_LOW_CONFIDENCE_THRESHOLD = Fraction(1, 2)
_NEAR_BOUND = Fraction(9, 10)
_SPIKE_RATIO = Fraction(4)
_RAPID_REVERSAL_GAP_MS = 250
_LONG_GAP_MS = 10_000

_TOP_FIELDS = {"schema", "duration_ms", "segments",
               "shake_speed_threshold", "low_confidence_threshold"}
_SEGMENT_FIELDS = {"id", "type", "start_ms", "end_ms", "direction",
                   "amplitude", "speed", "confidence"}
_RATIONAL_FIELDS = {"num", "den"}

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# Clés normalisées (minuscules, alphanumériques seuls) interdites partout.
_PATH_KEYS = {"path", "filepath", "sourcepath", "mediapath", "inputpath",
              "outputpath", "url", "uri", "filename", "file", "source",
              "media", "directory", "folder"}
_AUTO_KEYS = {"autocorrect", "autocorrection", "autostabilize",
              "autostabilise", "stabilize", "stabilise", "correction",
              "correct", "apply", "autoapply", "applied"}
_SECRET_KEYS = {"secret", "token", "password", "apikey", "credential",
                "credentials", "privatekey"}


class ContractError(ValueError):
    """Refus bloquant. ``code`` stable, jamais d'écho de la valeur fautive."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _frac_str(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


class _Errors:
    """Collecteur d'erreurs borné : total réel + troncature signalée."""

    def __init__(self):
        self.items = []
        self.total = 0

    def add(self, code, where):
        self.total += 1
        if len(self.items) < MAX_ERRORS:
            self.items.append({"code": code, "where": where})

    @property
    def truncated(self):
        return self.total > len(self.items)

    def report(self):
        return {"ok": self.total == 0, "errors": self.items,
                "errors_total": self.total,
                "errors_truncated": self.truncated}


def _safe_where_key(key) -> str:
    # Ne jamais ré-échoer une clé d'allure chemin/secret dans les erreurs.
    if isinstance(key, str) and _SAFE_KEY_RE.match(key):
        return key
    return "<field>"


def _normalized_key(key: str) -> str:
    return "".join(ch for ch in key.lower() if ch.isalnum())


def _looks_like_path(value: str) -> bool:
    if "/" in value or "\\" in value or "\x00" in value:
        return True
    if value.startswith("~") or value in (".", ".."):
        return True
    if len(value) >= 2 and value[1] == ":" and value[0].isalpha():
        return True
    return False


def _scan_plain(request, errors: _Errors):
    """Scan itératif anti-abus : types plats, chemins, auto-correction,
    secrets, flottants, booléens, cycles, profondeur et volume bornés."""
    stack = [(request, "$", 0, frozenset())]
    nodes = 0
    while stack:
        value, where, depth, ancestors = stack.pop()
        nodes += 1
        if nodes > _MAX_NODES:
            errors.add("input_too_large", "$")
            return
        if depth > _MAX_DEPTH:
            errors.add("input_too_deep", where)
            continue
        if isinstance(value, bool):
            errors.add("boolean_not_allowed", where)
        elif isinstance(value, float):
            errors.add("float_not_allowed", where)
        elif value is None:
            errors.add("null_not_allowed", where)
        elif _is_int(value):
            if abs(value) > _MAX_INT:
                errors.add("integer_out_of_bounds", where)
        elif isinstance(value, str):
            if len(value) > _MAX_STRING:
                errors.add("string_too_long", where)
            elif where != "$.schema" and _looks_like_path(value):
                errors.add("path_value_forbidden", where)
        elif isinstance(value, (dict, list)):
            if id(value) in ancestors:
                errors.add("cyclic_input", where)
                continue
            child_ancestors = ancestors | {id(value)}
            if isinstance(value, dict):
                for key in reversed(list(value.keys())):
                    child_where = f"{where}.{_safe_where_key(key)}"
                    if not isinstance(key, str):
                        errors.add("field_name_invalid", where)
                        continue
                    if len(key) > 64:
                        errors.add("field_name_invalid", where)
                        continue
                    normalized = _normalized_key(key)
                    if normalized in _PATH_KEYS:
                        errors.add("path_field_forbidden", child_where)
                    elif normalized in _AUTO_KEYS:
                        errors.add("auto_correction_forbidden", child_where)
                    elif normalized in _SECRET_KEYS:
                        errors.add("secret_field_forbidden", child_where)
                    stack.append((value[key], child_where, depth + 1,
                                  child_ancestors))
            else:
                for index in range(len(value) - 1, -1, -1):
                    stack.append((value[index], f"{where}[{index}]",
                                  depth + 1, child_ancestors))
        else:
            errors.add("non_plain_type", where)


def _parse_rational(value, where, errors: _Errors):
    """Rationnel {num, den} strict -> Fraction, ou None si refusé."""
    if not isinstance(value, dict):
        errors.add("rational_invalid", where)
        return None
    for key in value:
        if key not in _RATIONAL_FIELDS:
            errors.add("unknown_field", f"{where}.{_safe_where_key(key)}")
    if "num" not in value or "den" not in value:
        errors.add("rational_invalid", where)
        return None
    num, den = value["num"], value["den"]
    if not _is_int(num) or not _is_int(den):
        errors.add("rational_invalid", where)
        return None
    if den <= 0 or abs(num) > _MAX_RATIONAL_NUM or den > _MAX_RATIONAL_DEN:
        errors.add("rational_out_of_bounds", where)
        return None
    return Fraction(num, den)


def _validate(request):
    """Retourne (errors, parsed|None). Ne mute jamais l'entrée."""
    errors = _Errors()
    _scan_plain(request, errors)
    if not isinstance(request, dict):
        errors.add("request_not_object", "$")
        return errors, None

    for key in request:
        if isinstance(key, str) and key not in _TOP_FIELDS:
            # Les clés interdites ont déjà leur code nommé au scan ; on
            # n'ajoute unknown_field que pour les autres.
            normalized = _normalized_key(key)
            if normalized not in (_PATH_KEYS | _AUTO_KEYS | _SECRET_KEYS):
                errors.add("unknown_field", f"$.{_safe_where_key(key)}")
    if request.get("schema") != SCHEMA:
        errors.add("schema_invalid", "$.schema")

    duration_ms = request.get("duration_ms")
    if not _is_int(duration_ms) or not (1 <= duration_ms <= MAX_DURATION_MS):
        errors.add("duration_out_of_bounds", "$.duration_ms")
        duration_ms = None

    shake_threshold = DEFAULT_SHAKE_SPEED_THRESHOLD
    if "shake_speed_threshold" in request:
        parsed = _parse_rational(request["shake_speed_threshold"],
                                 "$.shake_speed_threshold", errors)
        if parsed is not None:
            if not (Fraction(0) < parsed <= SPEED_BOUNDS["shake"]):
                errors.add("shake_threshold_out_of_bounds",
                           "$.shake_speed_threshold")
            else:
                shake_threshold = parsed
    low_conf_threshold = DEFAULT_LOW_CONFIDENCE_THRESHOLD
    if "low_confidence_threshold" in request:
        parsed = _parse_rational(request["low_confidence_threshold"],
                                 "$.low_confidence_threshold", errors)
        if parsed is not None:
            if not (Fraction(0) <= parsed <= Fraction(1)):
                errors.add("low_confidence_threshold_out_of_bounds",
                           "$.low_confidence_threshold")
            else:
                low_conf_threshold = parsed

    raw_segments = request.get("segments")
    if not isinstance(raw_segments, list):
        errors.add("segments_invalid", "$.segments")
        return errors, None
    if len(raw_segments) == 0:
        errors.add("segments_empty", "$.segments")
        return errors, None
    if len(raw_segments) > MAX_SEGMENTS:
        errors.add("segments_too_many", "$.segments")
        return errors, None

    segments = []
    seen_ids = set()
    seen_shapes = set()
    previous = None
    for index, raw in enumerate(raw_segments):
        where = f"$.segments[{index}]"
        if not isinstance(raw, dict):
            errors.add("segment_not_object", where)
            previous = None
            continue
        for key in raw:
            if isinstance(key, str) and key not in _SEGMENT_FIELDS:
                normalized = _normalized_key(key)
                if normalized not in (_PATH_KEYS | _AUTO_KEYS | _SECRET_KEYS):
                    errors.add("unknown_field",
                               f"{where}.{_safe_where_key(key)}")
        missing = _SEGMENT_FIELDS - set(raw.keys())
        if missing:
            errors.add("segment_field_missing", where)
            previous = None
            continue

        seg_id = raw["id"]
        if not isinstance(seg_id, str) or not _ID_RE.match(seg_id):
            errors.add("segment_id_invalid", f"{where}.id")
            seg_id = None
        elif seg_id in seen_ids:
            errors.add("duplicate_segment_id", f"{where}.id")
        else:
            seen_ids.add(seg_id)

        motion_type = raw["type"]
        if not isinstance(motion_type, str) or motion_type not in DIRECTIONS:
            errors.add("motion_type_unknown", f"{where}.type")
            motion_type = None

        direction = raw["direction"]
        if motion_type is not None and direction not in DIRECTIONS[motion_type]:
            errors.add("direction_invalid_for_type", f"{where}.direction")
            direction = None
        elif not isinstance(direction, str):
            errors.add("direction_invalid_for_type", f"{where}.direction")
            direction = None

        start_ms, end_ms = raw["start_ms"], raw["end_ms"]
        times_ok = _is_int(start_ms) and _is_int(end_ms)
        if not times_ok:
            errors.add("segment_time_invalid", where)
        else:
            if end_ms <= start_ms:
                errors.add("segment_duration_invalid", where)
                times_ok = False
            if duration_ms is not None and (start_ms < 0
                                            or end_ms > duration_ms):
                errors.add("segment_out_of_duration", where)
                times_ok = False
            elif start_ms < 0:
                errors.add("segment_out_of_duration", where)
                times_ok = False

        amplitude = _parse_rational(raw["amplitude"], f"{where}.amplitude",
                                    errors)
        speed = _parse_rational(raw["speed"], f"{where}.speed", errors)
        confidence = _parse_rational(raw["confidence"],
                                     f"{where}.confidence", errors)
        if amplitude is not None and motion_type is not None:
            if not (Fraction(0) < amplitude
                    <= AMPLITUDE_BOUNDS[motion_type]):
                errors.add("amplitude_out_of_bounds", f"{where}.amplitude")
                amplitude = None
        if speed is not None and motion_type is not None:
            if not (Fraction(0) < speed <= SPEED_BOUNDS[motion_type]):
                errors.add("speed_out_of_bounds", f"{where}.speed")
                speed = None
        if confidence is not None:
            if not (Fraction(0) <= confidence <= Fraction(1)):
                errors.add("confidence_out_of_bounds", f"{where}.confidence")
                confidence = None

        mean_speed = None
        if (times_ok and amplitude is not None and motion_type != "shake"):
            mean_speed = amplitude * 1000 / (end_ms - start_ms)
            if speed is not None and speed < mean_speed:
                errors.add("declared_speed_below_mean", f"{where}.speed")

        if times_ok and motion_type is not None and direction is not None:
            shape = (motion_type, start_ms, end_ms, direction)
            if shape in seen_shapes:
                errors.add("duplicate_segment", where)
            else:
                seen_shapes.add(shape)
            if previous is not None:
                prev_start, prev_end = previous
                if start_ms < prev_start:
                    errors.add("segments_not_ordered", where)
                if start_ms < prev_end:
                    errors.add("segment_overlap", where)
            previous = (start_ms, end_ms)
        else:
            previous = None

        segments.append({
            "id": seg_id, "type": motion_type, "direction": direction,
            "start_ms": start_ms if _is_int(start_ms) else None,
            "end_ms": end_ms if _is_int(end_ms) else None,
            "amplitude": amplitude, "speed": speed,
            "confidence": confidence, "mean_speed": mean_speed,
        })

    if errors.total:
        return errors, None
    return errors, {
        "duration_ms": duration_ms,
        "shake_threshold": shake_threshold,
        "low_conf_threshold": low_conf_threshold,
        "segments": segments,
    }


def validate_request(request) -> dict:
    """Rapport {ok, errors[], errors_total, errors_truncated}, sans crash
    sur entrée hostile et sans mutation."""
    errors, _ = _validate(request)
    return errors.report()


def _median(values):
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def analyze_camera_motion(request) -> dict:
    """Statistiques exactes + proposition de revue (jamais appliquée).

    Lève ContractError (code du premier refus) si la déclaration est
    invalide. Fonction pure : idempotente, entrée jamais mutée.
    """
    errors, parsed = _validate(request)
    if parsed is None:
        first = errors.items[0]["code"] if errors.items else "invalid_request"
        raise ContractError(first, f"déclaration refusée : {first}")

    duration_ms = parsed["duration_ms"]
    shake_threshold = parsed["shake_threshold"]
    low_conf_threshold = parsed["low_conf_threshold"]
    segments = parsed["segments"]

    covered_ms = sum(s["end_ms"] - s["start_ms"] for s in segments)
    gaps = []
    cursor = 0
    for seg in segments:
        if seg["start_ms"] > cursor:
            gaps.append(seg["start_ms"] - cursor)
        cursor = max(cursor, seg["end_ms"])
    if cursor < duration_ms:
        gaps.append(duration_ms - cursor)

    duration_by_type = {t: 0 for t in MOTION_TYPES}
    count_by_type = {t: 0 for t in MOTION_TYPES}
    gross_by_type = {t: Fraction(0) for t in MOTION_TYPES}
    net_by_type = {t: Fraction(0) for t in MOTION_TYPES}
    speeds_by_type = {t: [] for t in MOTION_TYPES}
    for seg in segments:
        motion_type = seg["type"]
        duration_by_type[motion_type] += seg["end_ms"] - seg["start_ms"]
        count_by_type[motion_type] += 1
        gross_by_type[motion_type] += seg["amplitude"]
        if motion_type != "shake":
            net_by_type[motion_type] += (
                _DIRECTION_SIGN[seg["direction"]] * seg["amplitude"])
        speeds_by_type[motion_type].append(seg["speed"])

    speed_by_type = {}
    for motion_type in MOTION_TYPES:
        speeds = speeds_by_type[motion_type]
        speed_by_type[motion_type] = {
            "unit": UNITS[motion_type][1],
            "max": _frac_str(max(speeds)) if speeds else None,
            "median": _frac_str(_median(speeds)) if speeds else None,
        }

    confidences = [s["confidence"] for s in segments]
    low_ids = [s["id"] for s in segments
               if s["confidence"] < low_conf_threshold]
    shake_above = [s for s in segments if s["type"] == "shake"
                   and s["speed"] > shake_threshold]
    shake_above_ms = sum(s["end_ms"] - s["start_ms"] for s in shake_above)

    direction_changes = []
    rapid_reversals = set()
    for prev, seg in zip(segments, segments[1:]):
        if (prev["type"] == seg["type"] and prev["type"] != "shake"
                and _OPPOSITE.get(prev["direction"]) == seg["direction"]):
            gap_ms = seg["start_ms"] - prev["end_ms"]
            direction_changes.append({
                "from_segment_id": prev["id"], "to_segment_id": seg["id"],
                "type": seg["type"], "from_direction": prev["direction"],
                "to_direction": seg["direction"], "gap_ms": gap_ms,
            })
            if gap_ms < _RAPID_REVERSAL_GAP_MS:
                rapid_reversals.add(seg["id"])

    warnings = []

    def warn(code, segment_id, value=None):
        entry = {"code": code, "segment_id": segment_id}
        if value is not None:
            entry["value"] = value
        warnings.append(entry)

    for seg in segments:
        if seg["confidence"] == 0:
            warn("zero_confidence_segment", seg["id"])
        elif seg["confidence"] < low_conf_threshold:
            warn("low_confidence_segment", seg["id"],
                 _frac_str(seg["confidence"]))
        if seg["type"] == "shake" and seg["speed"] > shake_threshold:
            warn("shake_above_threshold", seg["id"], _frac_str(seg["speed"]))
        if seg["speed"] >= _NEAR_BOUND * SPEED_BOUNDS[seg["type"]]:
            warn("speed_near_bound", seg["id"], _frac_str(seg["speed"]))
        if seg["amplitude"] >= _NEAR_BOUND * AMPLITUDE_BOUNDS[seg["type"]]:
            warn("amplitude_near_bound", seg["id"],
                 _frac_str(seg["amplitude"]))
        if (seg["mean_speed"] is not None
                and seg["speed"] > _SPIKE_RATIO * seg["mean_speed"]):
            warn("speed_spike_ratio_high", seg["id"],
                 _frac_str(seg["speed"] / seg["mean_speed"]))
        if seg["id"] in rapid_reversals:
            warn("rapid_direction_reversal", seg["id"])
    for gap in gaps:
        if gap > _LONG_GAP_MS:
            warn("long_uncovered_gap", None, str(gap))
    if covered_ms * 2 < duration_ms:
        warn("coverage_low", None, _frac_str(Fraction(covered_ms,
                                                     duration_ms)))

    if shake_above and (shake_above_ms * 4 >= covered_ms or any(
            s["speed"] >= 2 * shake_threshold for s in shake_above)):
        verdict = "excessive_shake_review"
    elif warnings:
        verdict = "review_recommended"
    else:
        verdict = "no_review_flag"

    actions = []
    seen_actions = set()

    def propose(action, segment_id):
        key = (action, segment_id)
        if key not in seen_actions:
            seen_actions.add(key)
            actions.append({"action": action, "segment_id": segment_id})

    for entry in warnings:
        code, segment_id = entry["code"], entry["segment_id"]
        if code == "shake_above_threshold":
            propose("review_shake_segment", segment_id)
        elif code in ("low_confidence_segment", "zero_confidence_segment"):
            propose("confirm_segment_declaration", segment_id)
        elif code == "rapid_direction_reversal":
            propose("review_direction_reversal", segment_id)
        elif code in ("coverage_low", "long_uncovered_gap"):
            propose("confirm_uncovered_intervals", None)
        elif code in ("speed_near_bound", "amplitude_near_bound",
                      "speed_spike_ratio_high"):
            propose("review_extreme_motion_segment", segment_id)
    if not actions:
        actions = [{"action": "no_action_proposed", "segment_id": None}]

    result = {
        "schema": RESULT_SCHEMA,
        "input_schema": SCHEMA,
        "proposal_only": True,
        "applied": False,
        "auto_correction": False,
        "duration_ms": duration_ms,
        "segment_count": len(segments),
        "covered_ms": covered_ms,
        "uncovered_ms": duration_ms - covered_ms,
        "coverage_ratio": _frac_str(Fraction(covered_ms, duration_ms)),
        "gap_count": len(gaps),
        "largest_gap_ms": max(gaps) if gaps else 0,
        "duration_by_type_ms": duration_by_type,
        "count_by_type": count_by_type,
        "amplitude_gross_by_type": {
            t: _frac_str(gross_by_type[t]) for t in MOTION_TYPES},
        "amplitude_net_by_type": {
            t: (None if t == "shake" else _frac_str(net_by_type[t]))
            for t in MOTION_TYPES},
        "amplitude_unit_by_type": {t: UNITS[t][0] for t in MOTION_TYPES},
        "speed_by_type": speed_by_type,
        "confidence": {
            "min": _frac_str(min(confidences)),
            "median": _frac_str(_median(confidences)),
            "low_threshold": _frac_str(low_conf_threshold),
            "low_count": len(low_ids),
            "low_segment_ids": low_ids[:MAX_LISTED_IDS],
            "low_segment_ids_truncated": len(low_ids) > MAX_LISTED_IDS,
        },
        "shake": {
            "threshold_speed": _frac_str(shake_threshold),
            "above_count": len(shake_above),
            "above_duration_ms": shake_above_ms,
            "above_segment_ids": [s["id"] for s in shake_above][
                :MAX_LISTED_IDS],
            "above_segment_ids_truncated": len(shake_above) > MAX_LISTED_IDS,
        },
        "direction_changes": {
            "count": len(direction_changes),
            "items": direction_changes[:MAX_LISTED_IDS],
            "items_truncated": len(direction_changes) > MAX_LISTED_IDS,
        },
        "warnings": warnings[:MAX_WARNINGS],
        "warnings_total": len(warnings),
        "warnings_truncated": len(warnings) > MAX_WARNINGS,
        "verdict": verdict,
        "proposal": {
            "kind": "review_only",
            "applied": False,
            "auto_correction": False,
            "actions": actions[:MAX_ACTIONS],
            "actions_total": len(actions),
            "actions_truncated": len(actions) > MAX_ACTIONS,
        },
        "segments": [{
            "id": seg["id"], "type": seg["type"],
            "start_ms": seg["start_ms"], "end_ms": seg["end_ms"],
            "duration_ms": seg["end_ms"] - seg["start_ms"],
            "direction": seg["direction"],
            "amplitude": _frac_str(seg["amplitude"]),
            "speed": _frac_str(seg["speed"]),
            "mean_speed": (_frac_str(seg["mean_speed"])
                           if seg["mean_speed"] is not None else None),
            "confidence": _frac_str(seg["confidence"]),
        } for seg in segments],
    }
    canonical = json.dumps(result, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    result["proposal_hash"] = hashlib.sha256(
        canonical.encode("utf-8")).hexdigest()
    return result
