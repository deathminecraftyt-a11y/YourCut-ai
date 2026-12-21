"""Contrat simulé « détection d'objets IA » — logique pure.

Catalogue 1320, ligne 627 (``yourcut.ai_objects_detect``, moteur
séparé) : détecter des objets = produire des **boîtes bornées** avec
une **classe fermée**, rien d'autre. Ce prototype ne contient aucun
modèle, ne lit aucun média, n'expose aucun outil MCP (le MCP reste la
dernière étape), n'identifie personne et ne suit aucun objet entre
frames (l'indice local repart à zéro à chaque frame).

Les « candidats » sont **simulés** : fournis par l'appelant comme le
ferait la sortie brute d'un futur moteur séparé libre (licence des
poids à vérifier hors périmètre). Le contrat valide, filtre
(classe autorisée, confiance, taille minimale), déduplique (NMS par
IoU, par frame **et par classe** : deux classes différentes qui se
chevauchent sont conservées) et borne — ou refuse en bloc,
fail-closed, jamais de troncature/clipping/correction silencieuse.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` exige une autorisation explicite
   (finalité fermée, portée ``boxes_and_classes_only``,
   identification interdite, rétention ``none``), des paramètres
   bornés sans défaut, et renvoie l'aperçu des boîtes retenues.
2. ``build_apply_plan(request)`` exige cet aperçu revu
   (``preview_reviewed is True``), source/params/autorisation
   identiques ; l'aperçu est à usage unique (toute tentative après
   revue le consomme, réussie ou refusée). Le résultat est un *plan*
   seulement : aucune détection réelle n'est exécutée.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.object-detect/1"
PREVIEW_SCHEMA = "yourcut.object-detect-preview/1"
PLAN_SCHEMA = "yourcut.object-detect-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_CANDIDATES = 512        # candidats simulés par demande
MAX_KEPT_TOTAL = 256        # boîtes retenues, toutes frames confondues

# Classes fermées : aucun label libre, aucune sous-classe, aucune
# marque/modèle d'objet. « person » est une classe générique sans
# identité (voir FORBIDDEN_IDENTITY_KEYS), pas une reconnaissance.
CLASSES = (
    "person", "vehicle", "bicycle", "animal", "furniture", "food",
    "electronics", "luggage", "plant", "sports_equipment",
)

# Bornes des paramètres (tous obligatoires, aucun défaut).
MIN_CONFIDENCE_RANGE = (0.50, 0.99)   # seuil bas = faux positifs
MAX_OBJECTS_PER_FRAME_RANGE = (1, 64)
MIN_BOX_SIZE_RANGE = (0.005, 0.25)    # fraction de la frame, w et h
IOU_THRESHOLD_RANGE = (0.30, 0.90)    # déduplication NMS par frame+classe

# Gate d'application : une boîte couvrant presque toute la frame est
# un faux positif probable, pas un objet exploitable. Seuil plus haut
# que pour les visages : un véhicule/bâtiment peut être grand.
APPLY_MAX_BOX_AREA = 0.90
LARGE_BOX_AREA_WARNING = 0.60

PURPOSES = ("search_index", "reframe", "privacy_review", "qc_framing",
            "broll_selection")
_FORBIDDEN_PURPOSES = {"identify", "identification", "recognition",
                       "face_recognition", "tracking_person",
                       "demographics", "emotion", "surveillance"}

# Toute clé d'identification/biométrie, où qu'elle apparaisse dans la
# demande, est un refus explicite — pas une clé simplement inconnue.
FORBIDDEN_IDENTITY_KEYS = frozenset({
    "name", "person_id", "person_name", "identity", "face_id",
    "track_id", "object_id", "embedding", "embeddings", "landmarks",
    "age", "gender", "sex", "emotion", "ethnicity", "race",
    "biometric", "biometrics", "descriptor", "template",
    "license_plate", "plate_number", "brand", "model_name",
})

# Aucun modèle réel : toute référence à un modèle/poids/chemin/URL est
# un refus explicite, pas une clé simplement inconnue.
FORBIDDEN_MODEL_KEYS = frozenset({
    "model", "model_path", "model_url", "weights", "weights_path",
    "checkpoint", "onnx", "engine_path", "api_key", "endpoint",
    "url", "path", "file_path",
})

_ASSET_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "params", "authorization", "candidates_origin",
                 "candidates"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "params", "authorization"}
_PARAM_KEYS = {"min_confidence", "max_objects_per_frame", "min_box_size",
               "iou_threshold", "allowed_classes"}
_AUTHORIZATION_KEYS = {"granted", "purpose", "scope",
                       "identification_allowed", "retention"}
_CANDIDATE_KEYS = {"frame", "label", "box", "confidence"}
_BOX_KEYS = {"x", "y", "width", "height"}


class ObjectDetectContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ObjectDetectContractError(code, message)


def _round(value, digits=6):
    result = round(float(value), digits)
    return 0.0 if result == 0 else result  # normalise -0.0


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
        _refuse("unknown_keys",
                f"{what}: clés inconnues {sorted(unknown, key=repr)}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés obligatoires manquantes {sorted(missing)}")


def _scan_forbidden(obj, path="demande", depth=0):
    """Refus récursif identité/modèle, avant toute autre validation."""
    if depth > 32:
        _refuse("request_invalid", f"{path}: imbrication trop profonde")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str):
                lowered = key.lower()
                if lowered in FORBIDDEN_IDENTITY_KEYS:
                    _refuse("identification_forbidden",
                            f"{path}.{key}: identification interdite, "
                            "boîtes + classes fermées seulement")
                if lowered in FORBIDDEN_MODEL_KEYS:
                    _refuse("model_not_allowed",
                            f"{path}.{key}: aucun modèle réel, chemin "
                            "ou URL dans ce prototype")
            _scan_forbidden(value, f"{path}.{key}", depth + 1)
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            _scan_forbidden(value, f"{path}[{index}]", depth + 1)


def _validate_source(request):
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.fullmatch(asset_id):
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


def _validate_allowed_classes(value):
    """Sous-ensemble non vide, sans doublon, des classes fermées.

    Normalisé dans l'ordre de ``CLASSES`` : deux demandes qui ne
    diffèrent que par l'ordre des classes sont identiques.
    """
    if not isinstance(value, list) or not value:
        _refuse("params_invalid",
                "allowed_classes: liste non vide attendue")
    if len(value) > len(CLASSES):
        _refuse("params_invalid",
                f"allowed_classes: {len(value)} entrées > "
                f"{len(CLASSES)} classes fermées")
    for label in value:
        if not isinstance(label, str) or label not in CLASSES:
            _refuse("class_unknown",
                    f"allowed_classes: {label!r} hors classes fermées "
                    f"{list(CLASSES)}")
    if len(set(value)) != len(value):
        _refuse("params_invalid", "allowed_classes: doublons refusés")
    return [label for label in CLASSES if label in value]


def validate_params(params):
    """Valide et normalise les paramètres bornés, ou refuse en bloc.

    Aucun défaut : les cinq paramètres sont obligatoires. Les bornes
    sont jugées après normalisation à 1e-6 (comme les prototypes
    voisins), jamais de correction silencieuse.
    """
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
    max_objects = params["max_objects_per_frame"]
    if isinstance(max_objects, bool) or not isinstance(max_objects, int):
        _refuse("params_invalid", "max_objects_per_frame: entier attendu")
    low, high = MAX_OBJECTS_PER_FRAME_RANGE
    if not low <= max_objects <= high:
        _refuse("params_out_of_bounds",
                f"max_objects_per_frame={max_objects} hors [{low}, {high}]")
    normalized["max_objects_per_frame"] = max_objects
    normalized["allowed_classes"] = _validate_allowed_classes(
        params["allowed_classes"])
    return normalized


def validate_authorization(authorization):
    """Autorisation explicite et étroite, ou refus fail-closed.

    Finalité dans l'ensemble fermé, portée
    ``boxes_and_classes_only``, ``identification_allowed``
    strictement ``False``, rétention ``none`` : toute autre valeur
    refuse, sans interprétation. L'autorisation est déclarée par
    l'appelant, pas vérifiée auprès des ayants droit.
    """
    _check_closed_keys(authorization, _AUTHORIZATION_KEYS, "authorization")
    if authorization["granted"] is not True:
        _refuse("authorization_required",
                "authorization.granted doit valoir true : aucune "
                "détection sans autorisation explicite")
    purpose = authorization["purpose"]
    if isinstance(purpose, str) and purpose.lower() in _FORBIDDEN_PURPOSES:
        _refuse("identification_forbidden",
                f"finalité {purpose!r} interdite : boîtes + classes "
                "fermées seulement, jamais d'identification/surveillance")
    if purpose not in PURPOSES:
        _refuse("authorization_invalid",
                f"purpose doit appartenir à {list(PURPOSES)}")
    if authorization["scope"] != "boxes_and_classes_only":
        _refuse("authorization_invalid",
                "scope doit valoir 'boxes_and_classes_only'")
    if authorization["identification_allowed"] is not False:
        _refuse("identification_forbidden",
                "identification_allowed doit valoir false")
    if authorization["retention"] != "none":
        _refuse("authorization_invalid",
                "retention doit valoir 'none' : aucune donnée "
                "conservée par ce contrat")
    return dict(authorization)


def _validate_candidates(request, source):
    if request["candidates_origin"] != "simulated":
        _refuse("model_not_allowed",
                "candidates_origin doit valoir 'simulated' : aucun "
                "modèle réel dans ce prototype")
    candidates = request["candidates"]
    if not isinstance(candidates, list):
        _refuse("candidates_invalid", "candidates: liste attendue")
    if len(candidates) > MAX_CANDIDATES:
        _refuse("too_many_candidates",
                f"{len(candidates)} candidats > {MAX_CANDIDATES} refusés "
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
        if not isinstance(label, str) or label not in CLASSES:
            _refuse("class_unknown",
                    f"{what}.label={label!r} hors classes fermées "
                    f"{list(CLASSES)} (aucun label libre)")
        confidence = _round(_finite_number(
            candidate["confidence"], "candidate_invalid",
            f"{what}.confidence"))
        if not 0.0 <= confidence <= 1.0:
            _refuse("candidate_invalid",
                    f"{what}.confidence hors [0, 1]")
        box = candidate["box"]
        _check_closed_keys(box, _BOX_KEYS, f"{what}.box")
        coords = {}
        for name in ("x", "y", "width", "height"):
            coords[name] = _round(_finite_number(
                box[name], "box_invalid", f"{what}.box.{name}"))
        if not (0.0 <= coords["x"] <= 1.0 and 0.0 <= coords["y"] <= 1.0
                and 0.0 < coords["width"] <= 1.0
                and 0.0 < coords["height"] <= 1.0):
            _refuse("box_out_of_bounds",
                    f"{what}.box hors frame normalisée [0, 1] "
                    "(aucun clipping silencieux)")
        if (coords["x"] + coords["width"] > 1.0
                or coords["y"] + coords["height"] > 1.0):
            _refuse("box_out_of_bounds",
                    f"{what}.box déborde de la frame "
                    "(aucun clipping silencieux)")
        validated.append({"frame": frame, "label": label, "box": coords,
                          "confidence": confidence})
    return validated


def _iou(a, b):
    x1 = max(a["x"], b["x"])
    y1 = max(a["y"], b["y"])
    x2 = min(a["x"] + a["width"], b["x"] + b["width"])
    y2 = min(a["y"] + a["height"], b["y"] + b["height"])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    intersection = (x2 - x1) * (y2 - y1)
    union = (a["width"] * a["height"] + b["width"] * b["height"]
             - intersection)
    return intersection / union if union > 0 else 0.0


def _filter_and_dedupe(candidates, params):
    """Filtres déclarés + NMS par frame et par classe ; compteurs.

    Ordre NMS déterministe : confiance décroissante, puis classe
    (ordre de ``CLASSES``), puis coordonnées. Une boîte est supprimée
    si son IoU avec une boîte déjà retenue de la même frame **et de
    la même classe** est strictement supérieur au seuil. Aucune
    liaison entre frames : l'indice local repart à zéro à chaque
    frame et ne désigne pas un même objet d'une frame à l'autre.
    """
    allowed = set(params["allowed_classes"])
    stats = {"candidates": len(candidates), "kept": 0,
             "filtered_class_not_allowed": 0,
             "filtered_low_confidence": 0, "filtered_too_small": 0,
             "suppressed_duplicates": 0, "frames_with_objects": 0,
             "max_objects_in_frame": 0, "max_box_area": 0.0,
             "kept_by_class": {}}
    survivors = []
    for candidate in candidates:
        if candidate["label"] not in allowed:
            stats["filtered_class_not_allowed"] += 1
        elif candidate["confidence"] < params["min_confidence"]:
            stats["filtered_low_confidence"] += 1
        elif (candidate["box"]["width"] < params["min_box_size"]
              or candidate["box"]["height"] < params["min_box_size"]):
            stats["filtered_too_small"] += 1
        else:
            survivors.append(candidate)
    by_frame = {}
    for candidate in survivors:
        by_frame.setdefault(candidate["frame"], []).append(candidate)
    detections = []
    raw_max_area = 0.0
    for frame in sorted(by_frame):
        ordered = sorted(
            by_frame[frame],
            key=lambda c: (-c["confidence"], CLASSES.index(c["label"]),
                           c["box"]["x"], c["box"]["y"],
                           c["box"]["width"], c["box"]["height"]))
        kept = []
        for candidate in ordered:
            if any(other["label"] == candidate["label"]
                   and _iou(candidate["box"], other["box"])
                   > params["iou_threshold"] for other in kept):
                stats["suppressed_duplicates"] += 1
            else:
                kept.append(candidate)
        if len(kept) > params["max_objects_per_frame"]:
            _refuse("too_many_objects",
                    f"frame {frame}: {len(kept)} objets retenus > "
                    f"max_objects_per_frame="
                    f"{params['max_objects_per_frame']} (aucune "
                    "troncature silencieuse)")
        # Ordre spatial stable dans la frame ; indice local seulement.
        kept.sort(key=lambda c: (c["box"]["x"], c["box"]["y"],
                                 CLASSES.index(c["label"]),
                                 -c["confidence"]))
        for index, candidate in enumerate(kept):
            area = (candidate["box"]["width"]
                    * candidate["box"]["height"])
            raw_max_area = max(raw_max_area, area)
            stats["max_box_area"] = _round(raw_max_area)
            stats["kept_by_class"][candidate["label"]] = \
                stats["kept_by_class"].get(candidate["label"], 0) + 1
            detections.append({
                "frame": frame,
                "local_index": index,
                "label": candidate["label"],
                "box": dict(candidate["box"]),
                "confidence": candidate["confidence"],
            })
        if kept:
            stats["frames_with_objects"] += 1
            stats["max_objects_in_frame"] = max(
                stats["max_objects_in_frame"], len(kept))
    if len(detections) > MAX_KEPT_TOTAL:
        _refuse("too_many_objects_total",
                f"{len(detections)} boîtes retenues > {MAX_KEPT_TOTAL} "
                "refusées (aucune troncature silencieuse)")
    stats["kept"] = len(detections)
    stats["kept_by_class"] = {
        label: stats["kept_by_class"][label]
        for label in CLASSES if label in stats["kept_by_class"]}
    warnings = []
    if not detections:
        warnings.append("no_objects_detected")
    if stats["filtered_class_not_allowed"]:
        warnings.append("class_not_allowed_filtered")
    if stats["filtered_low_confidence"]:
        warnings.append("low_confidence_filtered")
    if stats["filtered_too_small"]:
        warnings.append("small_boxes_filtered")
    if stats["suppressed_duplicates"]:
        warnings.append("duplicates_suppressed")
    if stats["max_objects_in_frame"] == params["max_objects_per_frame"] \
            and detections:
        warnings.append("frame_at_max_objects")
    if stats["max_box_area"] > LARGE_BOX_AREA_WARNING:
        warnings.append("large_box_present")
    return detections, stats, warnings, raw_max_area


def _copy_params(params):
    return dict(params, allowed_classes=list(params["allowed_classes"]))


def _copy_detections(detections):
    return [dict(d, box=dict(d["box"])) for d in detections]


def _copy_stats(stats):
    return dict(stats, kept_by_class=dict(stats["kept_by_class"]))


class ObjectDetectContract:
    """Registre d'aperçus en mémoire : l'aperçu est obligatoire.

    Un aperçu ne vaut que dans l'instance qui l'a créé, pour la
    source, les paramètres et l'autorisation exacts prévisualisés, et
    une seule fois. Ce n'est ni une approbation humaine ni un jeton de
    sécurité : ``preview_reviewed`` est une assertion de l'appelant.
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
        params = validate_params(request["params"])
        authorization = validate_authorization(request["authorization"])
        candidates = _validate_candidates(request, source)
        detections, stats, warnings, raw_max_area = \
            _filter_and_dedupe(candidates, params)
        if len(self._previews) >= MAX_PENDING_PREVIEWS:
            _refuse("preview_store_full",
                    f"{MAX_PENDING_PREVIEWS} aperçus en attente : "
                    "appliquer ou abandonner avant d'en créer d'autres "
                    "(aucune éviction silencieuse)")
        digest = hashlib.sha256(json.dumps(
            {"source": source, "params": params,
             "authorization": authorization, "candidates": candidates},
            sort_keys=True).encode()).hexdigest()
        self._counter += 1
        preview_id = f"odp-{self._counter:04d}-{digest[:16]}"
        self._previews[preview_id] = {
            "source": source, "params": params,
            "authorization": authorization,
            "detections": detections, "stats": stats,
            "warnings": warnings, "digest": digest,
            "raw_max_area": raw_max_area}
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "source": dict(source),
            "params": _copy_params(params),
            "authorization": dict(authorization),
            "detections": _copy_detections(detections),
            "stats": _copy_stats(stats),
            "warnings": list(warnings),
            "simulated": True,
            "detection_executed": False,
            "identification_performed": False,
            "cross_frame_linking": False,
            "apply_requires": ["preview_id", "preview_reviewed=true",
                               "source, params et autorisation "
                               "identiques à l'aperçu"],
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
                    "preview_id obligatoire : aucun plan sans aperçu "
                    "préalable")
        record = self._previews.get(preview_id)
        if record is None:
            _refuse("preview_required",
                    "aperçu inconnu, déjà consommé ou créé par une "
                    "autre instance : refaire un aperçu")
        if request.get("preview_reviewed") is not True:
            # Pas encore revu : refus sans consommer l'aperçu.
            _refuse("preview_not_reviewed",
                    "preview_reviewed doit valoir true : l'aperçu doit "
                    "être revu avant tout plan d'application")
        # À partir d'ici, la tentative consomme l'aperçu, même refusée.
        del self._previews[preview_id]
        _check_closed_keys(request, _APPLY_KEYS, "demande d'application")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        authorization = validate_authorization(request["authorization"])
        if (source != record["source"] or params != record["params"]
                or authorization != record["authorization"]):
            _refuse("preview_mismatch",
                    "source/params/autorisation différents de l'aperçu : "
                    "refaire un aperçu avec les valeurs finales")
        if record["stats"]["kept"] == 0:
            _refuse("apply_no_objects",
                    "l'aperçu ne retient aucun objet : rien à "
                    "appliquer, plan refusé")
        if record["raw_max_area"] > APPLY_MAX_BOX_AREA:  # brut, pas arrondi
            _refuse("apply_box_covers_frame",
                    "une boîte couvre plus de "
                    f"{APPLY_MAX_BOX_AREA:.0%} de la frame : faux "
                    "positif probable, plan refusé")
        return {
            "schema": PLAN_SCHEMA,
            "status": "plan_only_no_detection",
            "preview_id": preview_id,
            "source": dict(record["source"]),
            "params": _copy_params(record["params"]),
            "authorization": dict(record["authorization"]),
            "detections": _copy_detections(record["detections"]),
            "preview_stats": _copy_stats(record["stats"]),
            "preview_warnings": list(record["warnings"]),
            "simulated": True,
            "detection_executed": False,
            "identification_performed": False,
            "embeddings_stored": False,
            "cross_frame_linking": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "steps": ["human_approval",
                      "separate_engine_object_detect_boxes_classes_only",
                      "qa_boxes_overlay_capture"],
        }
