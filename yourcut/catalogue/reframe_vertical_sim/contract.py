"""Contrat pur « reframe vertical IA » (simulation) — YourCut AI by Quantum.

Aucune I/O, aucun moteur, aucune détection réelle : ce module fige le
contrat qu'un reframe IA (source quelconque -> Shorts 1080x1920) devra
respecter avant branchement FFmpeg/Craft.

Décisions de contrat (détail : ``docs/catalogue/reframe-vertical-sim.md``) :

- sortie **exactement** 1080x1920, crop d'aspect 9:16 (tolérance 1 px
  d'arrondi, dimensions paires pour les encodeurs) ;
- **jamais de letterbox silencieux** : ``mode="letterbox"``/``"blur_pad"``
  sans ``letterbox_explicit_ack=True`` est un refus ; avec ack, c'est un
  flag à acquitter à l'aperçu ;
- sujet borné par la **zone sûre captions** (mêmes constantes que
  ``captions_burnin_sim`` : côtés 173 px, haut 154 px, bande captions
  1152-1440 px) : centre du sujet dedans, bas du sujet signalé s'il
  passe sous les captions — jamais en silence, erreur en mode strict ;
- keyframes crop **monotones en temps** (strictement croissants) et à
  **vitesse de panoramique bornée** (anti-jitter) ;
- refus fail-closed : crop hors image, NaN/Inf partout, sujet perdu
  sans politique explicite (``on_lost``), sujet plus large que le crop
  (on refuse plutôt que letterboxer en douce) ;
- **aperçu avant/après obligatoire** : le job n'applique qu'avec le
  hash de l'aperçu et l'acquittement de **tous** les flags.
"""
from __future__ import annotations

import hashlib
import json
import math

SCHEMA = "yourcut.reframe-vertical-sim/1"

TARGET_W, TARGET_H = 1080, 1920
# Zone sûre Shorts, alignée captions_burnin_sim (mêmes constantes).
SAFE_SIDE_PX = math.ceil(0.16 * TARGET_W)      # 173
SAFE_TOP_PX = math.ceil(0.08 * TARGET_H)       # 154
CAPTION_BAND_TOP_PX = int(0.60 * TARGET_H)     # 1152
CAPTION_BAND_BOTTOM_PX = int(0.75 * TARGET_H)  # 1440 (bas UI Shorts)

MIN_SOURCE_PX, MAX_SOURCE_PX = 144, 7680
MAX_KEYFRAMES = 3600
MAX_TRACK_END_MS = 180_000                     # Shorts <= 3 min
CONFIDENCE_MIN = 0.35                          # en dessous : sujet perdu
CONFIDENCE_LOW = 0.60                          # en dessous : signalé
# Vitesse max du crop : une largeur de crop par seconde (anti-jitter).
MAX_PAN_CROP_WIDTHS_PER_S = 1.0
ASPECT_TOLERANCE = 16                          # |w*16 - h*9| <= 16 (~1 px)

MODES = {"crop", "letterbox", "blur_pad"}
LOST_POLICIES = {"hold_last", "center", "fail"}

_REQUEST_FIELDS = {"schema", "source", "mode", "letterbox_explicit_ack",
                   "on_lost", "require_safe_zone", "detections"}
_SOURCE_FIELDS = {"width", "height"}
_DETECTION_FIELDS = {"t_ms", "present", "confidence", "subject"}
_SUBJECT_FIELDS = {"x", "y", "w", "h"}
_PLAN_FIELDS = {"schema", "source", "target", "mode", "crop_size",
                "keyframes", "flags"}
_KEYFRAME_FIELDS = {"t_ms", "crop", "subject_out"}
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


def crop_size(src_w: int, src_h: int) -> tuple[int, int]:
    """Plus grand crop 9:16 pair tenant dans la source (jamais de pad)."""
    if src_w * 16 >= src_h * 9:                # source plus large que 9:16
        crop_h = src_h - (src_h % 2)
        crop_w = round(crop_h * 9 / 16)
    else:                                      # source plus étroite
        crop_w = src_w - (src_w % 2)
        crop_h = round(crop_w * 16 / 9)
    crop_w -= crop_w % 2
    crop_h -= crop_h % 2
    return max(crop_w, 2), max(crop_h, 2)


def _err(errors, code, where):
    errors.append({"code": code, "where": where})


def validate_request(req) -> dict:
    """Rapport {ok, errors[], flags[]} — collecte, ne lève pas.

    Erreurs = refus fail-closed ; flags = signalements explicites
    (letterbox acquitté, basse confiance…) jamais silencieux.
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

    src = req.get("source")
    src_w = src_h = None
    if not isinstance(src, dict) or set(src) - _SOURCE_FIELDS:
        _err(errors, "source_invalid", "$.source")
    else:
        src_w, src_h = src.get("width"), src.get("height")
        for name, v in (("width", src_w), ("height", src_h)):
            if not _is_int(v) or not MIN_SOURCE_PX <= v <= MAX_SOURCE_PX:
                _err(errors, "source_dimension_invalid", f"$.source.{name}")
                src_w = src_h = None

    mode = req.get("mode", "crop")
    if mode not in MODES:
        _err(errors, "mode_unknown", "$.mode")
    elif mode != "crop":
        if req.get("letterbox_explicit_ack") is not True:
            _err(errors, "letterbox_silent_refused", "$.mode")
        else:
            flags.append({"code": "letterbox_explicit_acknowledged",
                          "where": "$.mode"})
    if "letterbox_explicit_ack" in req and \
            not isinstance(req["letterbox_explicit_ack"], bool):
        _err(errors, "ack_not_bool", "$.letterbox_explicit_ack")
    if "require_safe_zone" in req and \
            not isinstance(req["require_safe_zone"], bool):
        _err(errors, "require_safe_zone_not_bool", "$.require_safe_zone")
    on_lost = req.get("on_lost")
    if on_lost is not None and on_lost not in LOST_POLICIES:
        _err(errors, "on_lost_unknown", "$.on_lost")

    dets = req.get("detections")
    if not isinstance(dets, list) or not dets:
        _err(errors, "detections_empty", "$.detections")
        dets = []
    if len(dets) > MAX_KEYFRAMES:
        _err(errors, "too_many_detections", "$.detections")

    prev_t = None
    any_lost = False
    for i, d in enumerate(dets):
        where = f"$.detections[{i}]"
        if not isinstance(d, dict) or set(d) - _DETECTION_FIELDS:
            _err(errors, "detection_invalid", where)
            continue
        t = d.get("t_ms")
        if not _is_int(t) or t < 0 or t > MAX_TRACK_END_MS:
            _err(errors, "t_ms_invalid", f"{where}.t_ms")
        elif prev_t is not None and t <= prev_t:
            _err(errors, "time_not_strictly_increasing", f"{where}.t_ms")
        else:
            prev_t = t
        present = d.get("present")
        if not isinstance(present, bool):
            _err(errors, "present_not_bool", f"{where}.present")
            continue
        conf = d.get("confidence")
        if not _is_num(conf) or not 0.0 <= conf <= 1.0:
            _err(errors, "confidence_invalid", f"{where}.confidence")
            conf = None
        subj = d.get("subject")
        lost = (not present) or (conf is not None and conf < CONFIDENCE_MIN)
        if lost:
            any_lost = True
            if subj is not None:
                _err(errors, "lost_subject_must_be_null", f"{where}.subject")
            flags.append({"code": "subject_lost", "where": where})
            continue
        if conf is not None and conf < CONFIDENCE_LOW:
            flags.append({"code": "low_confidence", "where": where})
        if not isinstance(subj, dict) or set(subj) - _SUBJECT_FIELDS:
            _err(errors, "subject_invalid", f"{where}.subject")
            continue
        vals = [subj.get(k) for k in ("x", "y", "w", "h")]
        if not all(_is_num(v) for v in vals):
            _err(errors, "subject_not_finite_number", f"{where}.subject")
            continue
        x, y, w, h = (float(v) for v in vals)
        if w <= 0 or h <= 0:
            _err(errors, "subject_degenerate", f"{where}.subject")
        if src_w is not None and (x < 0 or y < 0 or x + w > src_w
                                  or y + h > src_h):
            _err(errors, "subject_outside_source", f"{where}.subject")
        if src_w is not None and mode == "crop":
            cw, ch = crop_size(src_w, src_h)
            if w > cw or h > ch:
                _err(errors, "subject_larger_than_crop_refuse_letterbox",
                     f"{where}.subject")

    if any_lost and on_lost is None:
        _err(errors, "subject_lost_without_policy", "$.on_lost")
    if any_lost and on_lost == "fail":
        _err(errors, "subject_lost_policy_fail", "$.on_lost")
    return {"ok": not errors, "errors": errors, "flags": flags}


def _clamp(v, lo, hi):
    return min(max(v, lo), hi)


def plan_reframe(req) -> dict:
    """Plan de crop déterministe, ou ContractError (premier refus).

    Le crop est centré sur le sujet, borné dans l'image (clamp signalé),
    à vitesse de panoramique limitée (limitation signalée). Le sujet
    projeté en 1080x1920 est contrôlé contre la zone sûre captions.
    """
    report = validate_request(req)
    if not report["ok"]:
        first = report["errors"][0]
        raise ContractError(first["code"],
                            f"reframe refusé : {first['code']} ({first['where']})")
    src_w, src_h = req["source"]["width"], req["source"]["height"]
    mode = req.get("mode", "crop")
    on_lost = req.get("on_lost")
    strict = req.get("require_safe_zone") is True
    flags = list(report["flags"])
    cw, ch = crop_size(src_w, src_h)
    scale = TARGET_W / cw
    max_pan_px_s = MAX_PAN_CROP_WIDTHS_PER_S * cw

    keyframes = []
    prev_crop = None
    prev_t = None
    for i, d in enumerate(req["detections"]):
        where = f"$.detections[{i}]"
        t = d["t_ms"]
        lost = (not d["present"]) or d["confidence"] < CONFIDENCE_MIN
        if lost:
            if on_lost == "hold_last":
                if prev_crop is None:
                    raise ContractError(
                        "subject_lost_at_start_no_hold",
                        "sujet perdu au premier keyframe : rien à tenir")
                crop_x, crop_y = prev_crop
                flags.append({"code": "lost_subject_hold_last", "where": where})
            else:  # center (fail déjà refusé en validation)
                crop_x, crop_y = (src_w - cw) / 2, (src_h - ch) / 2
                flags.append({"code": "lost_subject_centered", "where": where})
            subject_out = None
        else:
            s = d["subject"]
            cx, cy = s["x"] + s["w"] / 2, s["y"] + s["h"] / 2
            want_x, want_y = cx - cw / 2, cy - ch / 2
            crop_x = _clamp(want_x, 0.0, src_w - cw)
            crop_y = _clamp(want_y, 0.0, src_h - ch)
            # Clamp signalé seulement sur un axe où le crop peut bouger :
            # si le crop remplit la dimension, il n'y a aucun choix perdu.
            if (cw < src_w and crop_x != want_x) or \
                    (ch < src_h and crop_y != want_y):
                flags.append({"code": "crop_clamped_to_image", "where": where})
            subject_out = {
                "x": round((s["x"] - crop_x) * scale, 2),
                "y": round((s["y"] - crop_y) * scale, 2),
                "w": round(s["w"] * scale, 2),
                "h": round(s["h"] * scale, 2),
            }
        # Limitation de vitesse (anti-jitter), jamais silencieuse.
        if prev_crop is not None and prev_t is not None:
            dt_s = (t - prev_t) / 1000.0
            for axis in (0, 1):
                cur = (crop_x, crop_y)[axis]
                delta = cur - prev_crop[axis]
                limit = max_pan_px_s * dt_s
                if abs(delta) > limit:
                    limited = prev_crop[axis] + math.copysign(limit, delta)
                    if axis == 0:
                        crop_x = limited
                    else:
                        crop_y = limited
                    flags.append({"code": "pan_velocity_limited",
                                  "where": where})
            if subject_out is not None:  # reprojeter après limitation
                s = d["subject"]
                subject_out = {
                    "x": round((s["x"] - crop_x) * scale, 2),
                    "y": round((s["y"] - crop_y) * scale, 2),
                    "w": round(s["w"] * scale, 2),
                    "h": round(s["h"] * scale, 2),
                }
        if subject_out is not None:
            _check_safe_zone(subject_out, where, flags, strict)
        keyframes.append({
            "t_ms": t,
            "crop": {"x": round(crop_x, 2), "y": round(crop_y, 2),
                     "w": cw, "h": ch},
            "subject_out": subject_out,
        })
        prev_crop, prev_t = (crop_x, crop_y), t

    plan = {
        "schema": SCHEMA,
        "source": {"width": src_w, "height": src_h},
        "target": {"width": TARGET_W, "height": TARGET_H},
        "mode": mode,
        "crop_size": {"w": cw, "h": ch},
        "keyframes": keyframes,
        "flags": flags,
    }
    check = validate_plan(plan)
    if not check["ok"]:
        first = check["errors"][0]
        raise ContractError(first["code"],
                            f"plan interne invalide : {first['code']}")
    return plan


def _check_safe_zone(subject_out, where, flags, strict):
    cx = subject_out["x"] + subject_out["w"] / 2
    cy = subject_out["y"] + subject_out["h"] / 2
    bottom = subject_out["y"] + subject_out["h"]
    problems = []
    if not SAFE_SIDE_PX <= cx <= TARGET_W - SAFE_SIDE_PX:
        problems.append("subject_center_outside_safe_sides")
    if cy < SAFE_TOP_PX:
        problems.append("subject_center_above_safe_top")
    if cy > CAPTION_BAND_TOP_PX:
        problems.append("subject_center_in_caption_band")
    elif bottom > CAPTION_BAND_TOP_PX:
        problems.append("subject_under_captions")
    if bottom > CAPTION_BAND_BOTTOM_PX:
        problems.append("subject_below_caption_band")
    for code in problems:
        if strict:
            raise ContractError(code, f"zone sûre violée : {code} ({where})")
        flags.append({"code": code, "where": where})


def validate_plan(plan) -> dict:
    """Valide un plan (venu du planificateur ou d'ailleurs) — refus nets.

    Crop hors image, NaN, aspect non 9:16, temps non monotones,
    vitesse excessive, taille de crop changeante : erreurs.
    """
    errors: list[dict] = []
    if not isinstance(plan, dict) or set(plan) - _PLAN_FIELDS:
        return {"ok": False, "errors": [{"code": "plan_invalid",
                                         "where": "$"}]}
    if plan.get("schema") != SCHEMA:
        _err(errors, "schema_mismatch", "$.schema")
    src = plan.get("source") or {}
    src_w, src_h = src.get("width"), src.get("height")
    if not (_is_int(src_w) and _is_int(src_h)):
        _err(errors, "source_dimension_invalid", "$.source")
        return {"ok": False, "errors": errors}
    if plan.get("target") != {"width": TARGET_W, "height": TARGET_H}:
        _err(errors, "target_not_1080x1920", "$.target")
    mode = plan.get("mode", "crop")
    if mode not in MODES:
        _err(errors, "mode_unknown", "$.mode")
    elif mode != "crop" and not any(
            f.get("code") == "letterbox_explicit_acknowledged"
            for f in (plan.get("flags") or []) if isinstance(f, dict)):
        _err(errors, "letterbox_silent_refused", "$.mode")

    kfs = plan.get("keyframes")
    if not isinstance(kfs, list) or not kfs:
        _err(errors, "keyframes_empty", "$.keyframes")
        return {"ok": False, "errors": errors}
    prev_t = prev_crop = None
    size = None
    for i, kf in enumerate(kfs):
        where = f"$.keyframes[{i}]"
        if not isinstance(kf, dict) or set(kf) - _KEYFRAME_FIELDS:
            _err(errors, "keyframe_invalid", where)
            continue
        t = kf.get("t_ms")
        if not _is_int(t) or t < 0 or t > MAX_TRACK_END_MS:
            _err(errors, "t_ms_invalid", f"{where}.t_ms")
        elif prev_t is not None and t <= prev_t:
            _err(errors, "time_not_strictly_increasing", f"{where}.t_ms")
        crop = kf.get("crop")
        if not isinstance(crop, dict) or set(crop) - _CROP_FIELDS:
            _err(errors, "crop_invalid", f"{where}.crop")
            continue
        vals = [crop.get(k) for k in ("x", "y", "w", "h")]
        if not all(_is_num(v) for v in vals):
            _err(errors, "crop_not_finite_number", f"{where}.crop")
            continue
        x, y, w, h = (float(v) for v in vals)
        if w <= 0 or h <= 0 or int(w) % 2 or int(h) % 2 or w != int(w) \
                or h != int(h):
            _err(errors, "crop_size_not_even_int", f"{where}.crop")
        if abs(w * 16 - h * 9) > ASPECT_TOLERANCE:
            _err(errors, "crop_aspect_not_9_16", f"{where}.crop")
        if x < 0 or y < 0 or x + w > src_w or y + h > src_h:
            _err(errors, "crop_outside_image", f"{where}.crop")
        if size is None:
            size = (w, h)
        elif (w, h) != size:
            _err(errors, "crop_size_changes", f"{where}.crop")
        if prev_crop is not None and _is_int(t) and prev_t is not None \
                and t > prev_t:
            dt_s = (t - prev_t) / 1000.0
            limit = MAX_PAN_CROP_WIDTHS_PER_S * w * dt_s
            if abs(x - prev_crop[0]) > limit + 1e-9 or \
                    abs(y - prev_crop[1]) > limit + 1e-9:
                _err(errors, "crop_velocity_excessive", f"{where}.crop")
        subj = kf.get("subject_out")
        if subj is not None:
            if not isinstance(subj, dict) or set(subj) - _SUBJECT_FIELDS \
                    or not all(_is_num(subj.get(k)) for k in _SUBJECT_FIELDS):
                _err(errors, "subject_out_not_finite_number",
                     f"{where}.subject_out")
        if _is_int(t):
            prev_t, prev_crop = t, (x, y)
    return {"ok": not errors, "errors": errors}


def build_preview(plan: dict) -> dict:
    """Aperçu avant/après déterministe + hash canonique.

    ``before`` = source + rects crop ; ``after`` = 1080x1920 + sujet
    projeté + zone sûre + bande captions. Aucun pixel : descripteur
    que le rendu réel devra matérialiser (non vérifié ici).
    """
    check = validate_plan(plan)
    if not check["ok"]:
        first = check["errors"][0]
        raise ContractError(first["code"],
                            f"aperçu refusé : {first['code']}")
    preview = {
        "schema": SCHEMA,
        "before": {
            "width": plan["source"]["width"],
            "height": plan["source"]["height"],
            "crop_rects": [dict(kf["crop"], t_ms=kf["t_ms"])
                           for kf in plan["keyframes"]],
        },
        "after": {
            "width": TARGET_W,
            "height": TARGET_H,
            "mode": plan["mode"],
            "safe_zone": {"x": SAFE_SIDE_PX, "y": SAFE_TOP_PX,
                          "w": TARGET_W - 2 * SAFE_SIDE_PX,
                          "h": CAPTION_BAND_TOP_PX - SAFE_TOP_PX},
            "caption_band": {"x": 0, "y": CAPTION_BAND_TOP_PX,
                             "w": TARGET_W,
                             "h": CAPTION_BAND_BOTTOM_PX - CAPTION_BAND_TOP_PX},
            "subject_rects": [dict(kf["subject_out"], t_ms=kf["t_ms"])
                              if kf.get("subject_out") else
                              {"t_ms": kf["t_ms"], "subject_out": None}
                              for kf in plan["keyframes"]],
        },
        "flag_codes": sorted({f["code"] for f in (plan.get("flags") or [])
                              if isinstance(f, dict) and "code" in f}),
    }
    canonical = json.dumps(preview, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    preview["hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return preview


class ReframeJobSim:
    """Job simulé : aperçu obligatoire, flags acquittés, apply idempotent."""

    def __init__(self, req):
        self.plan = plan_reframe(req)
        self.preview = build_preview(self.plan)
        self._receipt = None

    def apply(self, preview_hash: str, ack_flag_codes) -> dict:
        if not isinstance(preview_hash, str) or \
                preview_hash != self.preview["hash"]:
            raise ContractError("preview_hash_mismatch",
                                "apply sans l'aperçu exact refusé")
        ack = set(ack_flag_codes or [])
        missing = [c for c in self.preview["flag_codes"] if c not in ack]
        if missing:
            raise ContractError(
                "flags_not_acknowledged",
                "flags non acquittés : " + ", ".join(missing))
        if self._receipt is None:
            self._receipt = {
                "applied": True,
                "preview_hash": preview_hash,
                "keyframes": len(self.plan["keyframes"]),
                "target": dict(self.plan["target"]),
                "mode": self.plan["mode"],
                "rendered": False,   # simulation : aucun pixel produit
            }
        return dict(self._receipt)
