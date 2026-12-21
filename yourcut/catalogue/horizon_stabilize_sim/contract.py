"""Contrat pur « stabilisation horizon IA » (simulation) — YourCut AI.

Aucune I/O, aucun moteur, aucune détection réelle : ce module fige le
contrat qu'une stabilisation d'horizon IA (angle détecté par keyframe ->
rotation corrective + crop sûr) devra respecter avant branchement
FFmpeg/Craft. Il ne rend aucun pixel.

Convention de signe (à confirmer contre le moteur réel, voir doc) :
coordonnées image, y vers le bas. ``angle_deg`` > 0 = l'horizon descend
de gauche à droite ; la correction appliquée vaut ``-angle_deg``.

Décisions de contrat (détail : ``docs/catalogue/horizon-stabilize-sim.md``) :

- **angle borné, jamais clampé en silence** : |angle| > ``max_angle_deg``
  (défaut 12°, plafond dur 30°) = refus ; |angle| > 45° = sortie
  détecteur invalide, refus distinct. On ne replie pas modulo 180°.
- **crop sûr sans coins noirs** : plus grand rectangle centré, même
  aspect que la source, inscrit dans l'image tournée ; dimensions
  paires. Taille **constante** sur tout le plan (calée sur la pire
  correction, anti « zoom pumping »), jamais de changement d'aspect.
- **perte de champ bornée** : échelle de crop < ``min_crop_scale``
  (défaut 0,70) ou upscale de sortie > ``max_upscale`` (défaut 1,45)
  = refus, pas de zoom silencieux.
- horizon perdu (absent ou confiance < 0,35) : politique ``on_lost``
  obligatoire (``hold_last`` / ``zero`` / ``fail``), toujours signalé.
- vitesse angulaire bornée entre keyframes (anti-jitter) ; le
  planificateur limite et signale, un plan externe trop rapide est
  refusé. Résidu après correction signalé, refus si ``require_level``.
- **aperçu avant/après obligatoire** : le job n'applique qu'avec le
  hash exact de l'aperçu et l'acquittement de **tous** les flags.
"""
from __future__ import annotations

import hashlib
import json
import math

SCHEMA = "yourcut.horizon-stabilize-sim/1"
PLAN_SCHEMA = "yourcut.horizon-stabilize-plan/1"

MIN_SOURCE_PX, MAX_SOURCE_PX = 144, 7680
MAX_KEYFRAMES = 3600
MAX_TRACK_END_MS = 3_600_000                   # piste <= 1 h
CONFIDENCE_MIN = 0.35                          # en dessous : horizon perdu
CONFIDENCE_LOW = 0.60                          # en dessous : signalé
DETECTOR_ANGLE_LIMIT_DEG = 45.0                # au-delà : détecteur invalide
DEFAULT_MAX_ANGLE_DEG = 12.0
HARD_MAX_ANGLE_DEG = 30.0                      # plafond dur, non négociable
DEFAULT_MIN_CROP_SCALE = 0.70
MIN_CROP_SCALE_FLOOR = 0.40                    # config plus permissive refusée
DEFAULT_MAX_UPSCALE = 1.45
MAX_UPSCALE_CEILING = 2.0
DEFAULT_MAX_ANGULAR_VELOCITY_DEG_S = 6.0
MAX_ANGULAR_VELOCITY_CEILING = 30.0
DEADBAND_DEG = 0.2                             # |angle| <= : déjà droit
RESIDUAL_TOLERANCE_DEG = 0.5
UPSCALE_FLAG_THRESHOLD = 1.05
_EPS = 1e-9

LOST_POLICIES = {"hold_last", "zero", "fail"}

_REQUEST_FIELDS = {"schema", "source", "max_angle_deg", "min_crop_scale",
                   "max_upscale", "max_angular_velocity_deg_s", "on_lost",
                   "require_level", "detections"}
_SOURCE_FIELDS = {"width", "height"}
_DETECTION_FIELDS = {"t_ms", "present", "confidence", "angle_deg"}
_PLAN_FIELDS = {"schema", "source", "target", "limits", "require_level",
                "crop_size", "upscale_factor", "keyframes", "flags"}
_LIMIT_FIELDS = {"max_angle_deg", "min_crop_scale", "max_upscale",
                 "max_angular_velocity_deg_s"}
_KEYFRAME_FIELDS = {"t_ms", "detected_angle_deg", "correction_deg",
                    "residual_deg", "crop"}
_CROP_FIELDS = {"x", "y", "w", "h"}


class ContractError(ValueError):
    """Refus bloquant. ``code`` stable, jamais d'écho de la valeur fautive."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _err(errors, code, where):
    errors.append({"code": code, "where": where})


def safe_crop_scale(src_w: int, src_h: int, angle_deg: float) -> float:
    """Échelle du plus grand crop centré, même aspect, sans coin noir.

    Les coins (±sW/2, ±sH/2) du crop doivent rester dans l'image tournée
    de ``angle_deg`` : s(W·cos+H·sin) <= W et s(W·sin+H·cos) <= H.
    """
    if not (_is_int(src_w) and _is_int(src_h) and src_w > 0 and src_h > 0
            and _is_num(angle_deg)):
        raise ContractError("geometry_input_invalid",
                            "dimensions entières > 0 et angle fini requis")
    a = math.radians(abs(angle_deg))
    cos_a, sin_a = math.cos(a), math.sin(a)
    return min(src_w / (src_w * cos_a + src_h * sin_a),
               src_h / (src_w * sin_a + src_h * cos_a))


def safe_crop_size(src_w: int, src_h: int, angle_deg: float) -> tuple[int, int]:
    """Crop sûr en pixels, dimensions paires (encodeurs), jamais au-delà
    de l'échelle exacte : on arrondit vers le bas, pas au plus proche."""
    s = safe_crop_scale(src_w, src_h, angle_deg)
    crop_w = int(s * src_w)
    crop_h = int(s * src_h)
    crop_w -= crop_w % 2
    crop_h -= crop_h % 2
    return max(crop_w, 2), max(crop_h, 2)


def _parse_limits(raw: dict, errors: list, where: str) -> dict:
    """Limites effectives (défauts appliqués) ; config hors bornes = erreur."""
    limits = {
        "max_angle_deg": DEFAULT_MAX_ANGLE_DEG,
        "min_crop_scale": DEFAULT_MIN_CROP_SCALE,
        "max_upscale": DEFAULT_MAX_UPSCALE,
        "max_angular_velocity_deg_s": DEFAULT_MAX_ANGULAR_VELOCITY_DEG_S,
    }
    bounds = {
        "max_angle_deg": (0.0, HARD_MAX_ANGLE_DEG, False),
        "min_crop_scale": (MIN_CROP_SCALE_FLOOR, 1.0, True),
        "max_upscale": (1.0, MAX_UPSCALE_CEILING, True),
        "max_angular_velocity_deg_s": (0.0, MAX_ANGULAR_VELOCITY_CEILING,
                                       False),
    }
    for name, (lo, hi, lo_inclusive) in bounds.items():
        if name not in raw:
            continue
        v = raw[name]
        ok = _is_num(v) and v <= hi and (v >= lo if lo_inclusive else v > lo)
        if not ok:
            _err(errors, "limit_out_of_bounds", f"{where}.{name}")
        else:
            limits[name] = float(v)
    return limits


def _parse_source(raw, errors: list, where: str):
    if not isinstance(raw, dict) or set(raw) - _SOURCE_FIELDS:
        _err(errors, "source_invalid", where)
        return None, None
    w, h = raw.get("width"), raw.get("height")
    for name, v in (("width", w), ("height", h)):
        if not _is_int(v) or not (MIN_SOURCE_PX <= v <= MAX_SOURCE_PX):
            _err(errors, "source_dimension_invalid", f"{where}.{name}")
    if not (_is_int(w) and _is_int(h)):
        return None, None
    return w, h


def _is_lost(det: dict) -> bool:
    return det.get("present") is not True or (
        _is_num(det.get("confidence"))
        and det["confidence"] < CONFIDENCE_MIN)


def validate_request(req) -> dict:
    """Rapport {ok, errors[], flags[]} — collecte, ne lève pas.

    Erreurs = refus fail-closed ; flags = signalements explicites
    (basse confiance, horizon perdu, deadband…) jamais silencieux.
    """
    errors: list[dict] = []
    flags: list[dict] = []
    if not isinstance(req, dict):
        return {"ok": False, "errors": [{"code": "request_not_object",
                                         "where": "$"}], "flags": []}
    for k in sorted(set(req) - _REQUEST_FIELDS):
        _err(errors, "unknown_field", f"$.{k}")
    if req.get("schema") != SCHEMA:
        _err(errors, "schema_mismatch", "$.schema")
    src_w, src_h = _parse_source(req.get("source"), errors, "$.source")
    limits = _parse_limits(req, errors, "$")

    on_lost = req.get("on_lost")
    if on_lost is not None and on_lost not in LOST_POLICIES:
        _err(errors, "on_lost_invalid", "$.on_lost")
    require_level = req.get("require_level", False)
    if not isinstance(require_level, bool):
        _err(errors, "require_level_invalid", "$.require_level")
        require_level = False

    dets = req.get("detections")
    if not isinstance(dets, list) or not dets:
        _err(errors, "detections_empty", "$.detections")
        dets = []
    elif len(dets) > MAX_KEYFRAMES:
        _err(errors, "too_many_keyframes", "$.detections")

    prev_t = None
    worst_angle = 0.0
    any_lost = False
    for i, det in enumerate(dets):
        where = f"$.detections[{i}]"
        if not isinstance(det, dict):
            _err(errors, "detection_not_object", where)
            continue
        for k in sorted(set(det) - _DETECTION_FIELDS):
            _err(errors, "unknown_field", f"{where}.{k}")
        t = det.get("t_ms")
        if not _is_int(t) or t < 0 or t > MAX_TRACK_END_MS:
            _err(errors, "t_ms_invalid", f"{where}.t_ms")
        elif prev_t is not None and t <= prev_t:
            _err(errors, "t_ms_not_strictly_increasing", f"{where}.t_ms")
        else:
            prev_t = t
        present = det.get("present")
        if not isinstance(present, bool):
            _err(errors, "present_invalid", f"{where}.present")
            continue
        conf = det.get("confidence")
        if not _is_num(conf) or not (0.0 <= conf <= 1.0):
            _err(errors, "confidence_invalid", f"{where}.confidence")
            continue
        angle = det.get("angle_deg")
        if _is_lost(det):
            any_lost = True
            _err(flags, "horizon_lost", where)
            if angle is not None:
                _err(errors, "lost_angle_must_be_null", f"{where}.angle_deg")
            if i == 0 and on_lost == "hold_last":
                _err(errors, "horizon_lost_at_start_no_hold", where)
            continue
        if conf < CONFIDENCE_LOW:
            _err(flags, "low_confidence", where)
        if not _is_num(angle):
            _err(errors, "angle_not_finite_number", f"{where}.angle_deg")
            continue
        if abs(angle) > DETECTOR_ANGLE_LIMIT_DEG:
            _err(errors, "angle_detector_out_of_range", f"{where}.angle_deg")
            continue
        if abs(angle) > limits["max_angle_deg"]:
            _err(errors, "angle_exceeds_bound", f"{where}.angle_deg")
            continue
        if abs(angle) <= DEADBAND_DEG:
            _err(flags, "within_deadband", where)
        elif abs(angle) > 0.9 * limits["max_angle_deg"]:
            _err(flags, "angle_near_bound", where)
        worst_angle = max(worst_angle, abs(angle))

    if any_lost:
        if on_lost is None:
            _err(errors, "horizon_lost_without_policy", "$.on_lost")
        elif on_lost == "fail":
            _err(errors, "horizon_lost_fail_policy", "$.on_lost")

    # Perte de champ : évaluée sur la pire correction demandée.
    if src_w and src_h and not errors:
        crop_w, _ = safe_crop_size(src_w, src_h, worst_angle)
        scale = crop_w / src_w
        if scale < limits["min_crop_scale"] - _EPS:
            _err(errors, "crop_scale_below_min", "$.min_crop_scale")
        if src_w / crop_w > limits["max_upscale"] + _EPS:
            _err(errors, "upscale_exceeds_max", "$.max_upscale")
        elif src_w / crop_w > UPSCALE_FLAG_THRESHOLD:
            _err(flags, "upscale_significant", "$.max_upscale")

    return {"ok": not errors, "errors": errors, "flags": flags}


def plan_stabilize(req) -> dict:
    """Plan déterministe ou ``ContractError`` (premier refus).

    Correction = -angle (deadband -> 0), vitesse angulaire limitée et
    signalée, crop constant calé sur la pire correction du plan.
    """
    report = validate_request(req)
    if not report["ok"]:
        first = report["errors"][0]
        raise ContractError(first["code"],
                            f"requête refusée : {first['code']} "
                            f"({first['where']})")
    src_w, src_h = req["source"]["width"], req["source"]["height"]
    limits = _parse_limits(req, [], "$")
    on_lost = req.get("on_lost")
    flags = list(report["flags"])

    keyframes = []
    prev_t = prev_correction = None
    scales = []
    for i, det in enumerate(req["detections"]):
        where = f"$.detections[{i}]"
        lost = _is_lost(det)
        if lost:
            desired = prev_correction if on_lost == "hold_last" else 0.0
            _err(flags, f"lost_horizon_{on_lost}", where)
        elif abs(det["angle_deg"]) <= DEADBAND_DEG:
            desired = 0.0
        else:
            desired = -float(det["angle_deg"])
        correction = desired
        if prev_t is not None:
            max_delta = (limits["max_angular_velocity_deg_s"]
                         * (det["t_ms"] - prev_t) / 1000.0)
            delta = desired - prev_correction
            if abs(delta) > max_delta + _EPS:
                correction = prev_correction + math.copysign(max_delta, delta)
                _err(flags, "angular_velocity_limited", where)
        detected = None if lost else float(det["angle_deg"])
        residual = None if lost else detected + correction
        if residual is not None and abs(residual) > RESIDUAL_TOLERANCE_DEG:
            if req.get("require_level", False):
                raise ContractError(
                    "residual_excessive",
                    f"résidu > {RESIDUAL_TOLERANCE_DEG}° à {where} "
                    "avec require_level")
            _err(flags, "residual_excessive", where)
        if (detected is not None
                and abs(residual) > abs(detected) + _EPS):
            _err(flags, "correction_worsens_horizon", where)
        scales.append(safe_crop_scale(src_w, src_h, correction))
        keyframes.append({
            "t_ms": det["t_ms"],
            "detected_angle_deg": (None if detected is None
                                   else round(detected, 6)),
            "correction_deg": round(correction, 6),
            "residual_deg": None if residual is None else round(residual, 6),
        })
        prev_t, prev_correction = det["t_ms"], correction

    worst_correction = max(abs(k["correction_deg"]) for k in keyframes)
    crop_w, crop_h = safe_crop_size(src_w, src_h, worst_correction)
    if max(scales) - min(scales) > 0.001:
        _err(flags, "crop_unified_to_worst_angle", "$.keyframes")
    crop = {"x": (src_w - crop_w) // 2, "y": (src_h - crop_h) // 2,
            "w": crop_w, "h": crop_h}
    for kf in keyframes:
        kf["crop"] = dict(crop)

    return {
        "schema": PLAN_SCHEMA,
        "source": {"width": src_w, "height": src_h},
        "target": {"width": src_w, "height": src_h},
        "limits": limits,
        "require_level": bool(req.get("require_level", False)),
        "crop_size": {"w": crop_w, "h": crop_h},
        "upscale_factor": round(src_w / crop_w, 6),
        "keyframes": keyframes,
        "flags": flags,
    }


def validate_plan(plan) -> dict:
    """Re-valide un plan (externe ou produit ici) : refus fail-closed.

    Un crop plus grand que le crop sûr de sa correction = coins noirs
    potentiels : refus, jamais de pad silencieux.
    """
    errors: list[dict] = []
    flags: list[dict] = []
    if not isinstance(plan, dict):
        return {"ok": False, "errors": [{"code": "plan_not_object",
                                         "where": "$"}], "flags": []}
    for k in sorted(set(plan) - _PLAN_FIELDS):
        _err(errors, "unknown_field", f"$.{k}")
    if plan.get("schema") != PLAN_SCHEMA:
        _err(errors, "schema_mismatch", "$.schema")
    src_w, src_h = _parse_source(plan.get("source"), errors, "$.source")
    tgt_w, tgt_h = _parse_source(plan.get("target"), errors, "$.target")
    if src_w and tgt_w and (tgt_w, tgt_h) != (src_w, src_h):
        _err(errors, "target_must_equal_source", "$.target")
    raw_limits = plan.get("limits")
    if not isinstance(raw_limits, dict) or set(raw_limits) != _LIMIT_FIELDS:
        _err(errors, "limits_invalid", "$.limits")
        raw_limits = {}
    limits = _parse_limits(raw_limits, errors, "$.limits")
    require_level = plan.get("require_level", False)
    if not isinstance(require_level, bool):
        _err(errors, "require_level_invalid", "$.require_level")
        require_level = False

    crop_size = plan.get("crop_size")
    crop_w = crop_h = None
    if not isinstance(crop_size, dict) or set(crop_size) - {"w", "h"}:
        _err(errors, "crop_size_invalid", "$.crop_size")
    else:
        crop_w, crop_h = crop_size.get("w"), crop_size.get("h")
        if not (_is_int(crop_w) and _is_int(crop_h)
                and crop_w >= 2 and crop_h >= 2
                and crop_w % 2 == 0 and crop_h % 2 == 0):
            _err(errors, "crop_size_invalid", "$.crop_size")
            crop_w = crop_h = None
    if crop_w and src_w:
        if crop_w > src_w or crop_h > src_h:
            _err(errors, "crop_outside_image", "$.crop_size")
        if abs(crop_w * src_h - crop_h * src_w) > max(src_w, src_h):
            _err(errors, "crop_aspect_mismatch", "$.crop_size")
        if crop_w / src_w < limits["min_crop_scale"] - _EPS:
            _err(errors, "crop_scale_below_min", "$.crop_size")
        if src_w / crop_w > limits["max_upscale"] + _EPS:
            _err(errors, "upscale_exceeds_max", "$.crop_size")
    upscale = plan.get("upscale_factor")
    if not _is_num(upscale) or upscale < 1.0:
        _err(errors, "upscale_factor_invalid", "$.upscale_factor")
    elif crop_w and src_w and abs(upscale - src_w / crop_w) > 1e-4:
        _err(errors, "upscale_factor_inconsistent", "$.upscale_factor")

    plan_flags = plan.get("flags")
    if (not isinstance(plan_flags, list)
            or any(not isinstance(f, dict)
                   or not isinstance(f.get("code"), str)
                   for f in plan_flags)):
        _err(errors, "flags_invalid", "$.flags")

    kfs = plan.get("keyframes")
    if not isinstance(kfs, list) or not kfs:
        _err(errors, "keyframes_empty", "$.keyframes")
        kfs = []
    elif len(kfs) > MAX_KEYFRAMES:
        _err(errors, "too_many_keyframes", "$.keyframes")
    prev_t = prev_correction = None
    for i, kf in enumerate(kfs):
        where = f"$.keyframes[{i}]"
        if not isinstance(kf, dict):
            _err(errors, "keyframe_not_object", where)
            continue
        for k in sorted(set(kf) - _KEYFRAME_FIELDS):
            _err(errors, "unknown_field", f"{where}.{k}")
        t = kf.get("t_ms")
        if not _is_int(t) or t < 0 or t > MAX_TRACK_END_MS:
            _err(errors, "t_ms_invalid", f"{where}.t_ms")
            t = None
        elif prev_t is not None and t <= prev_t:
            _err(errors, "t_ms_not_strictly_increasing", f"{where}.t_ms")
        correction = kf.get("correction_deg")
        if not _is_num(correction):
            _err(errors, "correction_not_finite_number",
                 f"{where}.correction_deg")
            correction = None
        elif abs(correction) > limits["max_angle_deg"] + _EPS:
            _err(errors, "correction_exceeds_bound",
                 f"{where}.correction_deg")
        if (t is not None and correction is not None
                and prev_t is not None and prev_correction is not None
                and t > prev_t):
            velocity = abs(correction - prev_correction) / (
                (t - prev_t) / 1000.0)
            if velocity > limits["max_angular_velocity_deg_s"] + 1e-6:
                _err(errors, "angular_velocity_excessive", where)
        detected = kf.get("detected_angle_deg")
        residual = kf.get("residual_deg")
        if detected is None:
            if residual is not None:
                _err(errors, "residual_must_be_null_when_lost",
                     f"{where}.residual_deg")
        elif not _is_num(detected):
            _err(errors, "detected_not_finite_number",
                 f"{where}.detected_angle_deg")
        elif abs(detected) > DETECTOR_ANGLE_LIMIT_DEG:
            _err(errors, "angle_detector_out_of_range",
                 f"{where}.detected_angle_deg")
        elif correction is not None:
            if not _is_num(residual) or abs(
                    residual - (detected + correction)) > 1e-4:
                _err(errors, "residual_inconsistent", f"{where}.residual_deg")
            elif abs(residual) > RESIDUAL_TOLERANCE_DEG:
                if require_level:
                    _err(errors, "residual_excessive", where)
                else:
                    _err(flags, "residual_excessive", where)
            if _is_num(residual) and abs(residual) > abs(detected) + _EPS:
                _err(flags, "correction_worsens_horizon", where)
        crop = kf.get("crop")
        if not isinstance(crop, dict) or set(crop) - _CROP_FIELDS:
            _err(errors, "crop_invalid", f"{where}.crop")
        elif crop_w and src_w:
            if (crop.get("w"), crop.get("h")) != (crop_w, crop_h):
                _err(errors, "crop_size_changes", f"{where}.crop")
            if (crop.get("x"), crop.get("y")) != (
                    (src_w - crop_w) // 2, (src_h - crop_h) // 2):
                _err(errors, "crop_not_centered", f"{where}.crop")
            if correction is not None:
                s = safe_crop_scale(src_w, src_h, correction)
                if (crop_w > s * src_w + 1e-6
                        or crop_h > s * src_h + 1e-6):
                    _err(errors, "crop_not_safe_for_angle", f"{where}.crop")
        if t is not None:
            prev_t = t
        if correction is not None:
            prev_correction = correction

    return {"ok": not errors, "errors": errors, "flags": flags}


def _horizon_segment(src_w: int, src_h: int, angle_deg: float) -> dict:
    """Segment d'horizon centré, clippé au cadre (aperçu avant)."""
    a = math.radians(angle_deg)
    dx, dy = math.cos(a), math.sin(a)
    half = src_w / 2 / abs(dx)
    if abs(dy) > _EPS:
        half = min(half, src_h / 2 / abs(dy))
    cx, cy = src_w / 2, src_h / 2
    return {"x1": round(cx - half * dx, 3), "y1": round(cy - half * dy, 3),
            "x2": round(cx + half * dx, 3), "y2": round(cy + half * dy, 3)}


def build_preview(req, plan) -> dict:
    """Aperçu avant/après déterministe + hash SHA-256 du JSON canonique."""
    report = validate_request(req)
    if not report["ok"]:
        raise ContractError(report["errors"][0]["code"],
                            "aperçu refusé : requête invalide")
    plan_report = validate_plan(plan)
    if not plan_report["ok"]:
        raise ContractError(plan_report["errors"][0]["code"],
                            "aperçu refusé : plan invalide")
    if (plan["source"] != req["source"]
            or len(plan["keyframes"]) != len(req["detections"])
            or any(kf["t_ms"] != det["t_ms"] for kf, det in zip(
                plan["keyframes"], req["detections"]))):
        raise ContractError("plan_request_mismatch",
                            "le plan ne correspond pas à la requête")
    src_w, src_h = req["source"]["width"], req["source"]["height"]
    preview = {
        "schema": SCHEMA,
        "before": {
            "source": dict(req["source"]),
            "horizon_lines": [
                {"t_ms": kf["t_ms"],
                 "line": (None if kf["detected_angle_deg"] is None else
                          _horizon_segment(src_w, src_h,
                                           kf["detected_angle_deg"]))}
                for kf in plan["keyframes"]],
        },
        "after": {
            "target": dict(plan["target"]),
            "crop": dict(plan["keyframes"][0]["crop"]),
            "crop_size": dict(plan["crop_size"]),
            "upscale_factor": plan["upscale_factor"],
            "horizon_y": src_h / 2,
            "corrections_deg": [kf["correction_deg"]
                                for kf in plan["keyframes"]],
            "residuals_deg": [kf["residual_deg"]
                              for kf in plan["keyframes"]],
        },
        "flag_codes": sorted({f["code"] for f in plan["flags"]}),
    }
    canonical = json.dumps(preview, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    preview["preview_hash"] = hashlib.sha256(
        canonical.encode("utf-8")).hexdigest()
    return preview


class HorizonJobSim:
    """Job simulé : n'applique qu'avec hash exact + flags acquittés."""

    def __init__(self, req):
        self.plan = plan_stabilize(req)
        self.preview = build_preview(req, self.plan)
        self._receipt = None

    def apply(self, preview_hash, acknowledged_flag_codes) -> dict:
        if preview_hash != self.preview["preview_hash"]:
            raise ContractError("preview_hash_mismatch",
                                "hash d'aperçu différent : refus")
        if not isinstance(acknowledged_flag_codes, (list, tuple, set)):
            raise ContractError("flags_not_acknowledged",
                                "acquittement = liste de codes de flags")
        acked = set(acknowledged_flag_codes)
        if not set(self.preview["flag_codes"]) <= acked:
            raise ContractError("flags_not_acknowledged",
                                "tous les flags doivent être acquittés")
        if self._receipt is None:
            self._receipt = {
                "applied": True,
                "rendered": False,       # simulation : aucun pixel produit
                "preview_hash": self.preview["preview_hash"],
                "keyframes": len(self.plan["keyframes"]),
                "crop_size": dict(self.plan["crop_size"]),
                "upscale_factor": self.plan["upscale_factor"],
            }
        return dict(self._receipt)
