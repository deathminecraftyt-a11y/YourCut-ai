"""Contrat pur « filigrane opt-in » — simulation, aucun rendu réel.

Règles fondatrices (licence YourCut, matrice 1320 #884/#885) :
- par défaut AUCUN filigrane ; l'export sans filigrane reste la norme ;
- un filigrane n'existe que s'il est choisi explicitement par
  l'utilisateur (``origin="user_opt_in"``, consentement explicite),
  jamais imposé par YourCut/Quantum, jamais par défaut ;
- l'IA peut *proposer* (``proposed_by="ai"``) mais ne peut pas
  consentir à la place de l'utilisateur ;
- position, taille et opacité sont bornées en entiers (pourcentages),
  aucun flottant n'est accepté (pas de NaN/infini à gérer) ;
- aperçu obligatoire lié à l'empreinte du payload figé avant toute
  confirmation ; refus fail-closed sur tout champ inconnu ou ambigu.

Ce module ne dessine rien, n'appelle ni FFmpeg ni Craft, ne lit aucun
fichier et n'expose aucun chemin : un éventuel exécuteur injecté ne
reçoit que des identifiants et le payload figé. Le contenu visuel d'un
asset utilisateur n'est pas vérifiable en logique pure : le contrat
exige une attestation explicite, il ne prétend pas l'avoir inspecté.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata

SCHEMA = "yourcut.watermark-sim/1"

ANCHORS = (
    "top_left", "top_center", "top_right",
    "middle_left", "center", "middle_right",
    "bottom_left", "bottom_center", "bottom_right",
)

# Bornes (entiers uniquement, pourcentages sauf mention contraire).
FRAME_W_MIN, FRAME_W_MAX = 144, 7680
FRAME_H_MIN, FRAME_H_MAX = 144, 4320
DURATION_MS_MIN, DURATION_MS_MAX = 500, 4 * 60 * 60 * 1000
OPACITY_PCT_MIN, OPACITY_PCT_MAX = 5, 85
MARGIN_PCT_MIN, MARGIN_PCT_MAX = 2, 25
WIDTH_PCT_MIN, WIDTH_PCT_MAX = 5, 40
HEIGHT_PCT_MAX = 40          # hauteur dérivée de la boîte, % du cadre
AREA_PCT_MAX = 20            # surface de la boîte, % du cadre
ASPECT_MILLI_MIN, ASPECT_MILLI_MAX = 250, 8000   # largeur/hauteur x 1000
ROTATION_DEG_MIN, ROTATION_DEG_MAX = -30, 30
TEXT_LEN_MAX = 64
TIMING_MIN_MS = 500

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
# Texte : pas de caractères d'injection (balises ASS/SRT/HTML, chemins).
_TEXT_FORBIDDEN = set("{}\\<>/|\"'`\n\r\t")
# Marques interdites dans un filigrane (jamais imposées, et ce prototype
# les refuse même « volontaires » pour garder la règle vérifiable).
_FORBIDDEN_BRANDS = ("yourcut", "quantum", "nlox")

_TOP_KEYS = {"schema", "video_asset_id", "frame", "watermark"}
_FRAME_KEYS = {"width", "height", "duration_ms"}
_WM_KEYS = {"enabled", "proposed_by", "origin", "imposed", "consent",
            "source", "placement", "timing", "rotation_deg"}
_CONSENT_KEYS = {"explicit", "actor"}
_SOURCE_ASSET_KEYS = {"kind", "asset_id", "user_owned",
                      "contains_yourcut_branding"}
_SOURCE_TEXT_KEYS = {"kind", "text"}
_PLACEMENT_KEYS = {"anchor", "margin_x_pct", "margin_y_pct", "width_pct",
                   "opacity_pct", "aspect_ratio_milli"}
_TIMING_KEYS = {"start_ms", "end_ms"}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# Homoglyphes courants (cyrillique/grec) ramenés à leur sosie latin,
# sinon « YоurCut » avec un о cyrillique contournerait l'anti-marque.
_CONFUSABLES = str.maketrans({
    "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x",
    "у": "y", "к": "k", "м": "m", "н": "h", "т": "t", "в": "b",
    "А": "A", "Е": "E", "О": "O", "Р": "P", "С": "C", "Х": "X",
    "У": "Y", "К": "K", "М": "M", "Н": "H", "Т": "T", "В": "B",
    "ο": "o", "α": "a", "ε": "e", "ρ": "p", "τ": "t", "υ": "u",
    "χ": "x", "κ": "k", "ν": "v", "ι": "i",
})


def _brand_normalized(text: str) -> str:
    """Normalise pour détecter « Your Cut », « Y0UR-CUT », accents…"""
    decomposed = unicodedata.normalize("NFKD", text.translate(_CONFUSABLES))
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    lowered = ascii_only.lower()
    leet = (lowered.replace("0", "o").replace("1", "i").replace("3", "e")
            .replace("4", "a").replace("5", "s").replace("7", "t")
            .replace("@", "a"))
    return re.sub(r"[^a-z0-9]", "", leet)


def _contains_brand(text: str) -> bool:
    norm = _brand_normalized(text)
    return any(b in norm for b in _FORBIDDEN_BRANDS)


def _check_keys(obj, allowed, prefix, errors):
    if not isinstance(obj, dict):
        errors.append(f"{prefix}_not_object")
        return False
    for k in obj:
        if k not in allowed:
            errors.append(f"{prefix}_unknown_field:{k}")
    for k in allowed:
        if k not in obj:
            errors.append(f"{prefix}_missing_field:{k}")
    return not any(e.startswith(prefix) for e in errors)


def _bounded_int(obj, key, lo, hi, prefix, errors):
    v = obj.get(key)
    if not _is_int(v):
        errors.append(f"{prefix}_{key}_not_int")
        return None
    if not lo <= v <= hi:
        errors.append(f"{prefix}_{key}_out_of_bounds:{lo}..{hi}")
        return None
    return v


def compute_box(frame_w, frame_h, placement):
    """Boîte pixel déterministe (arrondis entiers, jamais de flottant)."""
    w = max(1, frame_w * placement["width_pct"] // 100)
    h = max(1, w * 1000 // placement["aspect_ratio_milli"])
    mx = frame_w * placement["margin_x_pct"] // 100
    my = frame_h * placement["margin_y_pct"] // 100
    anchor = placement["anchor"]
    if anchor.endswith("_left"):
        x = mx
    elif anchor.endswith("_right"):
        x = frame_w - mx - w
    else:  # *_center ou center
        x = (frame_w - w) // 2
    if anchor.startswith("top_"):
        y = my
    elif anchor.startswith("bottom_"):
        y = frame_h - my - h
    else:  # middle_* ou center
        y = (frame_h - h) // 2
    return {"x": x, "y": y, "width": w, "height": h}


def validate_request(payload) -> dict:
    """Rapport {ok, mode, errors, flags, required_acks, box}.

    ``mode`` : "none" (aucun filigrane, défaut licite) ou "watermark".
    Erreurs = refus fail-closed. Flags = signalements ; ceux listés
    dans ``required_acks`` exigent un accusé explicite à la confirmation.
    """
    errors: list[str] = []
    flags: list[str] = []
    required_acks: list[str] = []
    box = None

    def report(mode):
        return {"ok": not errors, "mode": mode, "errors": errors,
                "flags": flags, "required_acks": required_acks, "box": box}

    if not isinstance(payload, dict):
        errors.append("payload_not_object")
        return report("none")
    _check_keys(payload, _TOP_KEYS, "payload", errors)
    if payload.get("schema") != SCHEMA:
        errors.append("schema_mismatch")
    vid = payload.get("video_asset_id")
    if not isinstance(vid, str) or not _ID_RE.match(vid):
        errors.append("video_asset_id_invalid")

    frame = payload.get("frame")
    frame_w = frame_h = duration = None
    if _check_keys(frame, _FRAME_KEYS, "frame", errors) or isinstance(frame, dict):
        if isinstance(frame, dict):
            frame_w = _bounded_int(frame, "width", FRAME_W_MIN, FRAME_W_MAX,
                                   "frame", errors)
            frame_h = _bounded_int(frame, "height", FRAME_H_MIN, FRAME_H_MAX,
                                   "frame", errors)
            duration = _bounded_int(frame, "duration_ms", DURATION_MS_MIN,
                                    DURATION_MS_MAX, "frame", errors)

    wm = payload.get("watermark")
    # Défaut licite : absent de filigrane, ou désactivé sans ambiguïté.
    if wm is None or wm == {"enabled": False}:
        if errors:
            return report("none")
        flags.append("no_watermark_default")
        return report("none")
    if not isinstance(wm, dict):
        errors.append("watermark_not_object_or_null")
        return report("watermark")
    if wm.get("enabled") is False:
        errors.append("watermark_disabled_with_extra_fields_ambiguous")
        return report("watermark")
    _check_keys(wm, _WM_KEYS, "watermark", errors)
    if wm.get("enabled") is not True:
        errors.append("watermark_enabled_not_true")
    # Jamais imposé, jamais par défaut : opt-in utilisateur seulement.
    if wm.get("origin") != "user_opt_in":
        errors.append("origin_not_user_opt_in")
    if wm.get("imposed") is not False:
        errors.append("imposed_not_explicitly_false")
    if wm.get("proposed_by") not in ("user", "ai"):
        errors.append("proposed_by_invalid")
    consent = wm.get("consent")
    if isinstance(consent, dict):
        _check_keys(consent, _CONSENT_KEYS, "consent", errors)
        if consent.get("explicit") is not True:
            errors.append("consent_not_explicit")
        if consent.get("actor") != "user":
            errors.append("consent_actor_not_user")
    else:
        errors.append("consent_not_object")
    if wm.get("proposed_by") == "ai":
        flags.append("ai_proposed_user_consent_required")

    source = wm.get("source")
    if not isinstance(source, dict):
        errors.append("source_not_object")
    elif source.get("kind") == "user_asset":
        _check_keys(source, _SOURCE_ASSET_KEYS, "source", errors)
        aid = source.get("asset_id")
        if not isinstance(aid, str) or not _ID_RE.match(aid):
            errors.append("source_asset_id_invalid")
        elif _contains_brand(aid):
            errors.append("source_asset_id_branding_forbidden")
        if source.get("user_owned") is not True:
            errors.append("source_not_attested_user_owned")
        if source.get("contains_yourcut_branding") is not False:
            errors.append("source_branding_not_attested_absent")
        flags.append("asset_content_not_inspected_attestation_only")
    elif source.get("kind") == "user_text":
        _check_keys(source, _SOURCE_TEXT_KEYS, "source", errors)
        text = source.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append("source_text_empty")
        else:
            if len(text) > TEXT_LEN_MAX:
                errors.append("source_text_too_long")
            if text != unicodedata.normalize("NFC", text):
                errors.append("source_text_not_nfc")
            if any(unicodedata.category(c).startswith("C") for c in text):
                errors.append("source_text_control_chars")
            if any(c in _TEXT_FORBIDDEN for c in text):
                errors.append("source_text_forbidden_chars")
            if _contains_brand(text):
                errors.append("source_text_branding_forbidden")
    else:
        errors.append("source_kind_not_user_asset_or_user_text")

    placement = wm.get("placement")
    placement_ok = False
    if isinstance(placement, dict):
        _check_keys(placement, _PLACEMENT_KEYS, "placement", errors)
        if placement.get("anchor") not in ANCHORS:
            errors.append("placement_anchor_invalid")
        _bounded_int(placement, "margin_x_pct", MARGIN_PCT_MIN,
                     MARGIN_PCT_MAX, "placement", errors)
        _bounded_int(placement, "margin_y_pct", MARGIN_PCT_MIN,
                     MARGIN_PCT_MAX, "placement", errors)
        _bounded_int(placement, "width_pct", WIDTH_PCT_MIN, WIDTH_PCT_MAX,
                     "placement", errors)
        _bounded_int(placement, "opacity_pct", OPACITY_PCT_MIN,
                     OPACITY_PCT_MAX, "placement", errors)
        _bounded_int(placement, "aspect_ratio_milli", ASPECT_MILLI_MIN,
                     ASPECT_MILLI_MAX, "placement", errors)
        placement_ok = not any(e.startswith("placement") for e in errors)
    else:
        errors.append("placement_not_object")

    _bounded_int(wm, "rotation_deg", ROTATION_DEG_MIN, ROTATION_DEG_MAX,
                 "watermark", errors)
    if _is_int(wm.get("rotation_deg")) and wm["rotation_deg"] != 0:
        flags.append("rotated_watermark_bbox_not_computed")
        required_acks.append("rotated_watermark_bbox_not_computed")

    timing = wm.get("timing")
    if isinstance(timing, dict):
        _check_keys(timing, _TIMING_KEYS, "timing", errors)
        start = _bounded_int(timing, "start_ms", 0, DURATION_MS_MAX,
                             "timing", errors)
        end = _bounded_int(timing, "end_ms", 0, DURATION_MS_MAX,
                           "timing", errors)
        if start is not None and end is not None:
            if end - start < TIMING_MIN_MS:
                errors.append("timing_too_short_or_unordered")
            if duration is not None and end > duration:
                errors.append("timing_beyond_duration")
            if duration is not None and start == 0 and end == duration:
                flags.append("watermark_full_duration")
                required_acks.append("watermark_full_duration")
    else:
        errors.append("timing_not_object")

    if placement_ok and frame_w and frame_h:
        box = compute_box(frame_w, frame_h, placement)
        if (box["x"] < 0 or box["y"] < 0
                or box["x"] + box["width"] > frame_w
                or box["y"] + box["height"] > frame_h):
            errors.append("box_outside_frame")
        if box["height"] * 100 > frame_h * HEIGHT_PCT_MAX:
            errors.append("box_height_over_40pct_frame")
        if box["width"] * box["height"] * 100 > frame_w * frame_h * AREA_PCT_MAX:
            errors.append("box_area_over_20pct_frame")
        if placement["anchor"] == "center":
            flags.append("center_occlusion")
            required_acks.append("center_occlusion")
        if placement["opacity_pct"] > 60:
            flags.append("high_opacity_over_60pct")
            required_acks.append("high_opacity_over_60pct")
        if placement["opacity_pct"] < 10:
            flags.append("low_opacity_under_10pct")
            required_acks.append("low_opacity_under_10pct")
        if placement["width_pct"] > 25:
            flags.append("large_watermark_over_25pct_width")
            required_acks.append("large_watermark_over_25pct_width")

    return report("watermark")


def payload_hash(payload) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class WatermarkSim:
    """Aperçu obligatoire -> confirmation idempotente -> exécution simulée.

    Aucun chemin de création de job sans aperçu, par construction.
    L'exécuteur injecté simule le rendu futur ; ce module ne rend rien.
    """

    def __init__(self):
        self._previews = {}
        self._jobs = {}
        self._by_key = {}

    def request_preview(self, payload) -> dict:
        report = validate_request(payload)
        if not report["ok"]:
            return {"ok": False, "errors": report["errors"],
                    "flags": report["flags"]}
        frozen = copy.deepcopy(payload)
        digest = payload_hash(frozen)
        preview_id = "wmprev_" + digest[:16]
        existing = self._previews.get(preview_id)
        if existing is not None and existing["hash"] != digest:
            return {"ok": False, "errors": ["preview_id_collision"]}
        if preview_id not in self._previews:
            self._previews[preview_id] = {
                "payload": frozen, "hash": digest, "report": report,
                "confirmed_job_id": None,
            }
        return {"ok": True, "preview_id": preview_id, "payload_hash": digest,
                "mode": report["mode"], "box": report["box"],
                "flags": list(report["flags"]),
                "required_acks": list(report["required_acks"])}

    def confirm(self, preview_id, idempotency_key, ack_flags=()) -> dict:
        if not isinstance(preview_id, str) or preview_id not in self._previews:
            return {"ok": False, "errors": ["preview_unknown"]}
        if not isinstance(idempotency_key, str) or not _ID_RE.match(idempotency_key):
            return {"ok": False, "errors": ["idempotency_key_invalid"]}
        # Une chaîne n'est pas une liste d'accusés (pas de sous-chaîne).
        if isinstance(ack_flags, (str, bytes)) or not isinstance(
                ack_flags, (list, tuple)):
            return {"ok": False, "errors": ["ack_flags_not_list"]}
        if any(not isinstance(a, str) for a in ack_flags):
            return {"ok": False, "errors": ["ack_flags_not_strings"]}
        if len(set(ack_flags)) != len(ack_flags):
            return {"ok": False, "errors": ["ack_flags_duplicated"]}

        preview = self._previews[preview_id]
        required = set(preview["report"]["required_acks"])
        if set(ack_flags) - required:
            return {"ok": False, "errors": ["ack_flags_unknown"]}
        if required - set(ack_flags):
            return {"ok": False, "errors": ["flag_ack_required"]}

        existing = self._by_key.get(idempotency_key)
        if existing is not None:
            job = self._jobs[existing]
            if job["preview_id"] != preview_id:
                return {"ok": False, "errors": ["idempotency_conflict"]}
            return {"ok": True, "job_id": existing, "replayed": True,
                    "status": job["status"]}
        if preview["confirmed_job_id"] is not None:
            return {"ok": False, "errors": ["preview_already_confirmed"]}

        job_id = "wmjob_" + hashlib.sha256(
            (preview_id + "|" + idempotency_key).encode()).hexdigest()[:16]
        self._jobs[job_id] = {
            "preview_id": preview_id, "status": "confirmed",
            "output_asset_id": None, "render_count": 0, "error": None,
        }
        self._by_key[idempotency_key] = job_id
        preview["confirmed_job_id"] = job_id
        return {"ok": True, "job_id": job_id, "replayed": False,
                "status": "confirmed"}

    def run(self, job_id, executor) -> dict:
        if not isinstance(job_id, str) or job_id not in self._jobs:
            return {"ok": False, "errors": ["job_unknown"]}
        job = self._jobs[job_id]
        if job["status"] == "done":
            return {"ok": True, "job_id": job_id, "status": "done",
                    "output_asset_id": job["output_asset_id"],
                    "render_count": job["render_count"], "replayed": True}
        if job["status"] == "failed":
            return {"ok": False, "errors": ["job_failed_retry_required"],
                    "status": "failed"}
        if not callable(executor):
            return {"ok": False, "errors": ["executor_not_callable"]}
        preview = self._previews[job["preview_id"]]
        if payload_hash(preview["payload"]) != preview["hash"]:
            job["status"] = "failed"
            job["error"] = "payload_tampered"
            return {"ok": False, "errors": ["payload_tampered"],
                    "status": "failed"}
        job["render_count"] += 1
        try:
            output = executor({
                "job_id": job_id,
                "video_asset_id": preview["payload"]["video_asset_id"],
                "payload_hash": preview["hash"],
                "mode": preview["report"]["mode"],
                "box": copy.deepcopy(preview["report"]["box"]),
                "payload": copy.deepcopy(preview["payload"]),
            })
        except Exception as exc:  # échec déclaré, jamais de retry silencieux
            job["status"] = "failed"
            job["error"] = f"executor_failed:{type(exc).__name__}"
            return {"ok": False, "errors": [job["error"]], "status": "failed"}
        if not isinstance(output, str) or not _ID_RE.match(output):
            job["status"] = "failed"
            job["error"] = "executor_output_not_asset_id"
            return {"ok": False, "errors": [job["error"]], "status": "failed"}
        job["status"] = "done"
        job["output_asset_id"] = output
        return {"ok": True, "job_id": job_id, "status": "done",
                "output_asset_id": output,
                "render_count": job["render_count"], "replayed": False}

    def retry(self, job_id) -> dict:
        if not isinstance(job_id, str) or job_id not in self._jobs:
            return {"ok": False, "errors": ["job_unknown"]}
        job = self._jobs[job_id]
        if job["status"] != "failed":
            return {"ok": False, "errors": ["job_not_failed"]}
        if job["error"] == "payload_tampered":
            return {"ok": False, "errors": ["payload_tampered_not_retryable"]}
        job["status"] = "confirmed"
        job["error"] = None
        return {"ok": True, "job_id": job_id, "status": "confirmed"}
