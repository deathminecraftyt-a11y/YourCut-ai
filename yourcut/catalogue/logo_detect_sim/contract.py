"""Contrat simulé « détection de logos IA » — logique pure.

Catalogue 1320 : aucune ligne dédiée « détection de logos » (plus
proches : 627 détection des objets, 708 bibliothèque de logos). Ce
prototype borne le sous-cas logo sans inventer de ligne : produire
des **boîtes bornées étiquetées**, rien d'autre.

Aucun modèle, aucun média lu, aucun outil MCP (MCP = dernière étape),
aucun asset/template/embedding de logo tiers embarqué ou accepté.
Les « candidats » sont **simulés** (fournis par l'appelant, comme la
sortie brute d'un futur moteur séparé libre, licence à vérifier hors
périmètre). Anti-dérive reconnaissance de marques ouverte :
l'appelant **déclare** la liste fermée des étiquettes cherchées
(≤ 16 slugs) ; un candidat hors liste est refusé en bloc, jamais
filtré silencieusement. Base de droits déclarée obligatoire, et
``replace_own`` exige ``own_logo``/``licensed``.

Flux en deux temps, même instance : ``create_preview`` (aperçu des
boîtes retenues + stats) puis ``build_apply_plan`` (aperçu revu,
source/params/consentement/étiquettes identiques, usage unique).
Le résultat est un *plan* seulement : aucune détection réelle.
Refus fail-closed partout : jamais de troncature/clipping/correction.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.logo-detect/1"
PREVIEW_SCHEMA = "yourcut.logo-detect-preview/1"
PLAN_SCHEMA = "yourcut.logo-detect-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_CANDIDATES = 512
MAX_KEPT_TOTAL = 256
MAX_DECLARED_LABELS = 16

MIN_CONFIDENCE_RANGE = (0.50, 0.99)
MAX_LOGOS_PER_FRAME_RANGE = (1, 32)
MIN_BOX_SIZE_RANGE = (0.005, 0.25)   # un watermark est petit
IOU_THRESHOLD_RANGE = (0.30, 0.90)
APPLY_MAX_BOX_AREA = 0.80
LARGE_BOX_AREA_WARNING = 0.50

PURPOSES = ("blur", "remove", "replace_own", "qc_presence",
            "compliance_review")
RIGHTS_BASES = ("own_logo", "licensed", "editorial_review",
                "privacy_blur")
# Toute clé d'asset/template de marque, où qu'elle apparaisse, est un
# refus explicite : ce contrat ne transporte aucun logo tiers.
FORBIDDEN_ASSET_KEYS = frozenset({
    "embedding", "embeddings", "template", "logo_asset", "asset",
    "image", "image_url", "url", "path", "file", "trademark_owner",
    "owner", "brand_id", "descriptor", "feature_vector",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "declared_labels", "params", "consent",
                 "candidates_origin", "candidates"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "declared_labels",
               "params", "consent"}
_PARAM_KEYS = {"min_confidence", "max_logos_per_frame", "min_box_size",
               "iou_threshold"}
_CONSENT_KEYS = {"granted", "purpose", "scope", "rights_basis",
                 "retention"}
_CANDIDATE_KEYS = {"frame", "label", "box", "confidence"}
_BOX_KEYS = {"x", "y", "width", "height"}


class LogoDetectContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise LogoDetectContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result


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


def _check_closed_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés obligatoires manquantes {sorted(missing)}")


def _scan_forbidden(obj, path="demande", depth=0):
    if depth > 32:
        _refuse("request_invalid", f"{path}: imbrication trop profonde")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_ASSET_KEYS:
                _refuse("logo_asset_forbidden",
                        f"{path}.{key}: aucun asset/template/embedding "
                        "de logo dans ce contrat, boîtes seulement")
            _scan_forbidden(value, f"{path}.{key}", depth + 1)
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            _scan_forbidden(value, f"{path}[{index}]", depth + 1)


def _validate_source(request):
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("asset_id_invalid",
                "asset_id borné attendu (aucun chemin, aucune URL)")
    frames = {}
    for name in ("frame_start", "frame_end"):
        value = request[name]
        if isinstance(value, bool) or not isinstance(value, int):
            _refuse("frame_range_invalid", f"{name}: entier attendu")
        if not 0 <= value <= MAX_FRAME:
            _refuse("frame_range_invalid", f"{name} hors [0, {MAX_FRAME}]")
        frames[name] = value
    if frames["frame_end"] < frames["frame_start"]:
        _refuse("frame_range_invalid", "frame_end < frame_start")
    if frames["frame_end"] - frames["frame_start"] > MAX_FRAME_SPAN:
        _refuse("frame_range_invalid",
                f"plage > {MAX_FRAME_SPAN} frames refusée")
    return {"asset_id": asset_id, **frames}


def validate_declared_labels(labels):
    """Liste fermée déclarée par l'appelant, ou refus en bloc."""
    if not isinstance(labels, list) or not labels:
        _refuse("labels_invalid",
                "declared_labels: liste non vide attendue (aucune "
                "reconnaissance de marques ouverte)")
    if len(labels) > MAX_DECLARED_LABELS:
        _refuse("labels_invalid",
                f"{len(labels)} étiquettes > {MAX_DECLARED_LABELS}")
    for label in labels:
        if not isinstance(label, str) or not _LABEL_RE.match(label):
            _refuse("labels_invalid",
                    f"étiquette slug bornée attendue, reçu {label!r}")
    if len(set(labels)) != len(labels):
        _refuse("labels_invalid", "étiquettes déclarées en double")
    return list(labels)


def validate_params(params):
    """Paramètres bornés, tous obligatoires, aucun défaut."""
    _check_closed_keys(params, _PARAM_KEYS, "params")
    normalized = {}
    for name, (low, high) in (
            ("min_confidence", MIN_CONFIDENCE_RANGE),
            ("min_box_size", MIN_BOX_SIZE_RANGE),
            ("iou_threshold", IOU_THRESHOLD_RANGE)):
        value = _round(_finite_number(params[name], "params_invalid", name))
        if not low <= value <= high:
            _refuse("params_out_of_bounds",
                    f"{name}={value} hors [{low}, {high}]")
        normalized[name] = value
    max_logos = params["max_logos_per_frame"]
    if isinstance(max_logos, bool) or not isinstance(max_logos, int):
        _refuse("params_invalid", "max_logos_per_frame: entier attendu")
    low, high = MAX_LOGOS_PER_FRAME_RANGE
    if not low <= max_logos <= high:
        _refuse("params_out_of_bounds",
                f"max_logos_per_frame={max_logos} hors [{low}, {high}]")
    normalized["max_logos_per_frame"] = max_logos
    return normalized


def validate_consent(consent):
    """Consentement + base de droits déclarés, étroits, fail-closed."""
    _check_closed_keys(consent, _CONSENT_KEYS, "consent")
    if consent["granted"] is not True:
        _refuse("consent_required",
                "consent.granted doit valoir true")
    if consent["purpose"] not in PURPOSES:
        _refuse("consent_invalid",
                f"purpose doit appartenir à {list(PURPOSES)}")
    if consent["scope"] != "boxes_only":
        _refuse("consent_invalid", "scope doit valoir 'boxes_only'")
    if consent["rights_basis"] not in RIGHTS_BASES:
        _refuse("rights_invalid",
                f"rights_basis doit appartenir à {list(RIGHTS_BASES)}")
    if (consent["purpose"] == "replace_own"
            and consent["rights_basis"] not in ("own_logo", "licensed")):
        _refuse("rights_invalid",
                "replace_own exige rights_basis own_logo ou licensed")
    if consent["retention"] != "none":
        _refuse("consent_invalid", "retention doit valoir 'none'")
    return dict(consent)


def _validate_candidates(request, source, declared):
    if request["candidates_origin"] != "simulated":
        _refuse("model_not_allowed",
                "candidates_origin doit valoir 'simulated' : aucun "
                "modèle réel dans ce prototype")
    candidates = request["candidates"]
    if not isinstance(candidates, list):
        _refuse("candidates_invalid", "candidates: liste attendue")
    if len(candidates) > MAX_CANDIDATES:
        _refuse("too_many_candidates",
                f"{len(candidates)} candidats > {MAX_CANDIDATES} "
                "(aucune troncature silencieuse)")
    validated = []
    for index, candidate in enumerate(candidates):
        what = f"candidates[{index}]"
        _check_closed_keys(candidate, _CANDIDATE_KEYS, what)
        frame = candidate["frame"]
        if isinstance(frame, bool) or not isinstance(frame, int):
            _refuse("candidate_invalid", f"{what}.frame: entier attendu")
        if not source["frame_start"] <= frame <= source["frame_end"]:
            _refuse("candidate_frame_out_of_range",
                    f"{what}.frame={frame} hors plage déclarée")
        label = candidate["label"]
        if label not in declared:
            _refuse("label_not_declared",
                    f"{what}.label={label!r} hors declared_labels : "
                    "refus en bloc, aucun filtrage silencieux")
        confidence = _round(_finite_number(
            candidate["confidence"], "candidate_invalid",
            f"{what}.confidence"))
        if not 0.0 <= confidence <= 1.0:
            _refuse("candidate_invalid", f"{what}.confidence hors [0, 1]")
        box = candidate["box"]
        _check_closed_keys(box, _BOX_KEYS, f"{what}.box")
        coords = {name: _round(_finite_number(
            box[name], "box_invalid", f"{what}.box.{name}"))
            for name in ("x", "y", "width", "height")}
        if not (0.0 <= coords["x"] <= 1.0 and 0.0 <= coords["y"] <= 1.0
                and 0.0 < coords["width"] <= 1.0
                and 0.0 < coords["height"] <= 1.0
                and coords["x"] + coords["width"] <= 1.0
                and coords["y"] + coords["height"] <= 1.0):
            _refuse("box_out_of_bounds",
                    f"{what}.box hors frame normalisée [0, 1] "
                    "(aucun clipping silencieux)")
        validated.append({"frame": frame, "label": label,
                          "box": coords, "confidence": confidence})
    return validated


def _iou(a, b):
    x1, y1 = max(a["x"], b["x"]), max(a["y"], b["y"])
    x2 = min(a["x"] + a["width"], b["x"] + b["width"])
    y2 = min(a["y"] + a["height"], b["y"] + b["height"])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    intersection = (x2 - x1) * (y2 - y1)
    union = a["width"] * a["height"] + b["width"] * b["height"] - intersection
    return intersection / union if union > 0 else 0.0


def _filter_and_dedupe(candidates, params):
    """Filtres comptés + NMS par (frame, étiquette).

    Deux logos d'étiquettes différentes qui se chevauchent ne se
    suppriment pas. Ordre déterministe : confiance décroissante,
    puis coordonnées. IoU strictement supérieur au seuil = doublon.
    """
    stats = {"candidates": len(candidates), "kept": 0,
             "filtered_low_confidence": 0, "filtered_too_small": 0,
             "suppressed_duplicates": 0, "frames_with_logos": 0,
             "max_logos_in_frame": 0, "max_box_area": 0.0,
             "kept_by_label": {}}
    survivors = []
    for candidate in candidates:
        if candidate["confidence"] < params["min_confidence"]:
            stats["filtered_low_confidence"] += 1
        elif (candidate["box"]["width"] < params["min_box_size"]
              or candidate["box"]["height"] < params["min_box_size"]):
            stats["filtered_too_small"] += 1
        else:
            survivors.append(candidate)
    by_group = {}
    for candidate in survivors:
        by_group.setdefault((candidate["frame"], candidate["label"]),
                            []).append(candidate)
    detections, raw_max_area, per_frame = [], 0.0, {}
    for (frame, label) in sorted(by_group):
        ordered = sorted(by_group[(frame, label)],
                         key=lambda c: (-c["confidence"], c["box"]["x"],
                                        c["box"]["y"], c["box"]["width"],
                                        c["box"]["height"]))
        kept = []
        for candidate in ordered:
            if any(_iou(candidate["box"], other["box"])
                   > params["iou_threshold"] for other in kept):
                stats["suppressed_duplicates"] += 1
            else:
                kept.append(candidate)
        per_frame[frame] = per_frame.get(frame, 0) + len(kept)
        if per_frame[frame] > params["max_logos_per_frame"]:
            _refuse("too_many_logos",
                    f"frame {frame}: {per_frame[frame]} logos retenus "
                    f"> max_logos_per_frame="
                    f"{params['max_logos_per_frame']} (aucune "
                    "troncature silencieuse)")
        for candidate in kept:
            raw_max_area = max(raw_max_area, candidate["box"]["width"]
                               * candidate["box"]["height"])
            stats["kept_by_label"][label] = \
                stats["kept_by_label"].get(label, 0) + 1
            detections.append({"frame": frame, "label": label,
                               "box": dict(candidate["box"]),
                               "confidence": candidate["confidence"]})
    if len(detections) > MAX_KEPT_TOTAL:
        _refuse("too_many_logos_total",
                f"{len(detections)} boîtes retenues > {MAX_KEPT_TOTAL} "
                "(aucune troncature silencieuse)")
    detections.sort(key=lambda d: (d["frame"], d["label"], d["box"]["x"],
                                   d["box"]["y"], -d["confidence"]))
    stats["kept"] = len(detections)
    stats["frames_with_logos"] = len(per_frame)
    stats["max_logos_in_frame"] = max(per_frame.values(), default=0)
    stats["max_box_area"] = _round(raw_max_area)
    stats["kept_by_label"] = dict(sorted(stats["kept_by_label"].items()))
    warnings = []
    if not detections:
        warnings.append("no_logos_detected")
    if stats["filtered_low_confidence"]:
        warnings.append("low_confidence_filtered")
    if stats["filtered_too_small"]:
        warnings.append("small_boxes_filtered")
    if stats["suppressed_duplicates"]:
        warnings.append("duplicates_suppressed")
    if detections and stats["max_logos_in_frame"] == \
            params["max_logos_per_frame"]:
        warnings.append("frame_at_max_logos")
    if stats["max_box_area"] > LARGE_BOX_AREA_WARNING:
        warnings.append("large_box_present")
    return detections, stats, warnings, raw_max_area


class LogoDetectContract:
    """Registre d'aperçus en mémoire : l'aperçu est obligatoire.

    Usage unique, même instance, valeurs identiques. Ni approbation
    humaine ni jeton de sécurité : ``preview_reviewed`` et la base de
    droits sont des assertions de l'appelant, non vérifiées ici.
    """

    def __init__(self):
        self._previews = {}
        self._counter = 0
        self._lock = threading.Lock()

    @property
    def pending_previews(self):
        return len(self._previews)

    def create_preview(self, request):
        with self._lock:
            return self._create_preview(request)

    def _create_preview(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande d'aperçu: objet attendu")
        _scan_forbidden(request)
        _check_closed_keys(request, _PREVIEW_KEYS, "demande d'aperçu")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        declared = validate_declared_labels(request["declared_labels"])
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        candidates = _validate_candidates(request, source, declared)
        detections, stats, warnings, raw_max_area = \
            _filter_and_dedupe(candidates, params)
        if len(self._previews) >= MAX_PENDING_PREVIEWS:
            _refuse("preview_store_full",
                    f"{MAX_PENDING_PREVIEWS} aperçus en attente "
                    "(aucune éviction silencieuse)")
        digest = hashlib.sha256(json.dumps(
            {"source": source, "declared_labels": declared,
             "params": params, "consent": consent,
             "candidates": candidates},
            sort_keys=True).encode()).hexdigest()
        self._counter += 1
        preview_id = f"ldp-{self._counter:04d}-{digest[:16]}"
        self._previews[preview_id] = {
            "source": source, "declared_labels": declared,
            "params": params, "consent": consent,
            "detections": detections, "stats": stats,
            "warnings": warnings, "raw_max_area": raw_max_area}
        return {
            "schema": PREVIEW_SCHEMA, "status": "preview_ready",
            "preview_id": preview_id, "source": dict(source),
            "declared_labels": list(declared), "params": dict(params),
            "consent": dict(consent),
            "detections": [dict(d, box=dict(d["box"]))
                           for d in detections],
            "stats": dict(stats, kept_by_label=dict(
                stats["kept_by_label"])),
            "warnings": list(warnings), "simulated": True,
            "detection_executed": False, "logo_assets_stored": False,
            "apply_requires": ["preview_id", "preview_reviewed=true",
                               "source, declared_labels, params et "
                               "consentement identiques à l'aperçu"],
        }

    def build_apply_plan(self, request):
        with self._lock:
            return self._build_apply_plan(request)

    def _build_apply_plan(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande d'application: objet attendu")
        _scan_forbidden(request)
        preview_id = request.get("preview_id")
        if not isinstance(preview_id, str) or not preview_id:
            _refuse("preview_required",
                    "preview_id obligatoire : aucun plan sans aperçu")
        record = self._previews.get(preview_id)
        if record is None:
            _refuse("preview_required",
                    "aperçu inconnu, déjà consommé ou autre instance")
        if request.get("preview_reviewed") is not True:
            _refuse("preview_not_reviewed",
                    "preview_reviewed doit valoir true (aperçu non "
                    "consommé par ce refus)")
        del self._previews[preview_id]  # consommé, même si refus ensuite
        _check_closed_keys(request, _APPLY_KEYS, "demande d'application")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        declared = validate_declared_labels(request["declared_labels"])
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        if (source != record["source"]
                or declared != record["declared_labels"]
                or params != record["params"]
                or consent != record["consent"]):
            _refuse("preview_mismatch",
                    "valeurs différentes de l'aperçu : refaire un aperçu")
        if record["stats"]["kept"] == 0:
            _refuse("apply_no_logos",
                    "l'aperçu ne retient aucun logo : plan refusé")
        if record["raw_max_area"] > APPLY_MAX_BOX_AREA:
            _refuse("apply_box_covers_frame",
                    "une boîte couvre plus de "
                    f"{APPLY_MAX_BOX_AREA:.0%} de la frame : faux "
                    "positif probable, plan refusé")
        return {
            "schema": PLAN_SCHEMA, "status": "plan_only_no_detection",
            "preview_id": preview_id, "source": dict(record["source"]),
            "declared_labels": list(record["declared_labels"]),
            "params": dict(record["params"]),
            "consent": dict(record["consent"]),
            "detections": [dict(d, box=dict(d["box"]))
                           for d in record["detections"]],
            "preview_stats": dict(record["stats"], kept_by_label=dict(
                record["stats"]["kept_by_label"])),
            "preview_warnings": list(record["warnings"]),
            "simulated": True, "detection_executed": False,
            "logo_assets_stored": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "steps": ["human_approval",
                      "separate_engine_logo_detect_boxes_only",
                      "qa_boxes_overlay_capture"],
        }
