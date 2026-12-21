"""Contrat simulé « détection de blocs de texte IA » — logique pure.

Catalogue 1320 : aucun détecteur de texte n'existe dans YourCut
(la ligne 624 note « Visages/texte hors boîtes fournies : aucune
détection automatique » ; la ligne 1239, lisibilité des textes,
attend des boîtes OCR d'un moteur séparé). Ce prototype définit le
**contrat IA** au-dessus d'un futur moteur séparé : détecter du
texte à l'image = produire des **blocs bornés** (boîte, type,
angle, confiance), rien d'autre.

Frontière stricte, par construction : **aucune transcription**.
Le contenu du texte (mots, caractères, langue, traduction) n'existe
pas dans le schéma et toute clé de contenu, où qu'elle apparaisse,
est un refus explicite. Ce n'est donc ni un OCR (zone ``ocr_sim``,
autre agent), ni un contrôle de lisibilité (ligne 1239) : seulement
la localisation bornée de régions de texte, utile au floutage vie
privée (documents, plaques, écrans), au QC sous-titres, au recadrage
qui évite les titres et à la préparation d'un OCR ultérieur consenti
séparément.

Aucun modèle réel, aucun média lu, aucun outil MCP exposé (le MCP
reste la dernière étape). Les « candidats » sont **simulés** :
fournis par l'appelant comme la sortie brute d'un futur moteur
séparé libre (licence/poids à vérifier hors périmètre). Le contrat
valide, filtre (confiance, taille minimale, types inclus),
déduplique (NMS par IoU, par frame) et borne — ou refuse en bloc,
fail-closed, jamais de troncature/clipping/correction silencieuse.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` exige un consentement explicite
   (finalité fermée, portée ``boxes_only``, transcription interdite,
   rétention ``none``), des paramètres bornés sans défaut, et
   renvoie l'aperçu des blocs retenus en ordre de lecture
   approximatif (frame, puis y, puis x) + statistiques comptées.
2. ``build_apply_plan(request)`` exige cet aperçu revu
   (``preview_reviewed is True``), source/params/consentement
   identiques ; l'aperçu est à usage unique (toute tentative après
   revue déclarée le consomme, réussie ou refusée). Le résultat est
   un *plan* seulement : aucune détection réelle n'est exécutée.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.text-detect/1"
PREVIEW_SCHEMA = "yourcut.text-detect-preview/1"
PLAN_SCHEMA = "yourcut.text-detect-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_CANDIDATES = 1024       # candidats simulés par demande
MAX_KEPT_TOTAL = 512        # blocs retenus, toutes frames confondues

# Bornes des paramètres (tous obligatoires, aucun défaut). Largeur et
# hauteur minimales sont séparées : une ligne de texte est large et
# basse, un panneau vertical l'inverse.
MIN_CONFIDENCE_RANGE = (0.50, 0.99)   # seuil bas = faux positifs
MAX_BLOCKS_PER_FRAME_RANGE = (1, 64)
MIN_BOX_WIDTH_RANGE = (0.005, 0.25)   # fraction de la frame
MIN_BOX_HEIGHT_RANGE = (0.005, 0.25)
IOU_THRESHOLD_RANGE = (0.30, 0.90)    # déduplication NMS par frame
ANGLE_RANGE = (-90.0, 90.0)           # inclinaison du bloc, degrés

# Gate d'application : un « bloc de texte » couvrant presque toute la
# frame est un faux positif probable, pas une région exploitable.
APPLY_MAX_BOX_AREA = 0.90
LARGE_BOX_AREA_WARNING = 0.50
ROTATED_WARNING_DEG = 5.0

# Types de blocs fermés : classification grossière de la région,
# jamais son contenu.
KINDS = ("subtitle", "title", "sign", "document", "screen",
         "watermark", "other")

PURPOSES = ("privacy_blur", "qc_legibility", "subtitle_qc",
            "reframe_avoid", "ocr_prepare")
_FORBIDDEN_PURPOSES = {"transcribe", "transcription", "ocr",
                       "read_text", "translation", "translate",
                       "extract_text"}

# Toute clé de contenu/transcription, où qu'elle apparaisse dans la
# demande, est un refus explicite — pas une clé simplement inconnue.
# Localiser n'est pas lire : documents, plaques et écrans filmés ne
# doivent pas fuiter par ce contrat.
FORBIDDEN_CONTENT_KEYS = frozenset({
    "text", "content", "transcription", "transcript", "ocr",
    "ocr_text", "recognized_text", "recognised_text", "words",
    "characters", "chars", "language", "translation", "plate",
    "plate_number", "document_number",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "params", "consent", "candidates_origin", "candidates"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "params", "consent"}
_PARAM_KEYS = {"min_confidence", "max_blocks_per_frame",
               "min_box_width", "min_box_height", "iou_threshold",
               "include_kinds"}
_CONSENT_KEYS = {"granted", "purpose", "scope",
                 "transcription_allowed", "retention"}
_CANDIDATE_KEYS = {"frame", "box", "kind", "angle_deg", "confidence"}
_BOX_KEYS = {"x", "y", "width", "height"}


class TextDetectContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise TextDetectContractError(code, message)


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
    # Clés non-chaînes : refus explicite plutôt que tri impossible.
    if any(not isinstance(key, str) for key in obj):
        _refuse("request_invalid", f"{what}: clés chaînes attendues")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés obligatoires manquantes {sorted(missing)}")


def _scan_forbidden_content(obj, path="demande", depth=0):
    """Refus récursif de toute clé de contenu, avant tout le reste."""
    if depth > 32:
        _refuse("request_invalid", f"{path}: imbrication trop profonde")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_CONTENT_KEYS:
                _refuse("transcription_forbidden",
                        f"{path}.{key}: contenu/transcription interdits, "
                        "blocs de localisation seulement")
            _scan_forbidden_content(value, f"{path}.{key}", depth + 1)
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            _scan_forbidden_content(value, f"{path}[{index}]", depth + 1)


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


def _bounded_param(params, name, bounds):
    value = _round(_finite_number(params[name], "params_invalid", name))
    if not bounds[0] <= value <= bounds[1]:
        _refuse("params_invalid",
                f"{name}={value} hors [{bounds[0]}, {bounds[1]}]")
    return value


def validate_params(params):
    """Valide et normalise les paramètres (aucun défaut accepté)."""
    _check_closed_keys(params, _PARAM_KEYS, "params")
    max_blocks = params["max_blocks_per_frame"]
    if isinstance(max_blocks, bool) or not isinstance(max_blocks, int):
        _refuse("params_invalid", "max_blocks_per_frame: entier attendu")
    low, high = MAX_BLOCKS_PER_FRAME_RANGE
    if not low <= max_blocks <= high:
        _refuse("params_invalid",
                f"max_blocks_per_frame hors [{low}, {high}]")
    include = params["include_kinds"]
    if not isinstance(include, list) or not include:
        _refuse("params_invalid",
                "include_kinds: liste non vide de types attendue")
    if any(not isinstance(kind, str) or kind not in KINDS
           for kind in include):
        _refuse("params_invalid",
                f"include_kinds: types fermés {list(KINDS)}")
    if len(set(include)) != len(include):
        _refuse("params_invalid", "include_kinds: doublons refusés")
    return {
        "min_confidence": _bounded_param(
            params, "min_confidence", MIN_CONFIDENCE_RANGE),
        "max_blocks_per_frame": max_blocks,
        "min_box_width": _bounded_param(
            params, "min_box_width", MIN_BOX_WIDTH_RANGE),
        "min_box_height": _bounded_param(
            params, "min_box_height", MIN_BOX_HEIGHT_RANGE),
        "iou_threshold": _bounded_param(
            params, "iou_threshold", IOU_THRESHOLD_RANGE),
        # Ordre canonique : la dérive d'aperçu compare des formes
        # normalisées, pas l'ordre d'écriture de l'appelant.
        "include_kinds": [kind for kind in KINDS if kind in include],
    }


def validate_consent(consent):
    """Consentement étroit : localisation seulement, rien n'est lu."""
    _check_closed_keys(consent, _CONSENT_KEYS, "consent")
    if consent["granted"] is not True:
        _refuse("consent_required", "consent.granted doit valoir true")
    purpose = consent["purpose"]
    if isinstance(purpose, str) and purpose in _FORBIDDEN_PURPOSES:
        _refuse("transcription_forbidden",
                f"finalité {purpose!r}: lire le texte est hors contrat")
    if purpose not in PURPOSES:
        _refuse("consent_invalid",
                f"purpose fermée attendue {list(PURPOSES)}")
    if consent["scope"] != "boxes_only":
        _refuse("consent_invalid", 'scope doit valoir "boxes_only"')
    if consent["transcription_allowed"] is not False:
        _refuse("transcription_forbidden",
                "transcription_allowed doit valoir false strictement")
    if consent["retention"] != "none":
        _refuse("consent_invalid", 'retention doit valoir "none"')
    return dict(consent)


def _validate_candidate(raw, index, source):
    what = f"candidates[{index}]"
    _check_closed_keys(raw, _CANDIDATE_KEYS, what)
    frame = raw["frame"]
    if isinstance(frame, bool) or not isinstance(frame, int):
        _refuse("candidate_invalid", f"{what}.frame: entier attendu")
    if not source["frame_start"] <= frame <= source["frame_end"]:
        _refuse("candidate_invalid",
                f"{what}.frame hors plage déclarée")
    kind = raw["kind"]
    if kind not in KINDS:
        _refuse("candidate_invalid",
                f"{what}.kind fermé attendu {list(KINDS)}")
    confidence = _round(_finite_number(
        raw["confidence"], "candidate_invalid", f"{what}.confidence"))
    if not 0.0 <= confidence <= 1.0:
        _refuse("candidate_invalid", f"{what}.confidence hors [0, 1]")
    angle = _round(_finite_number(
        raw["angle_deg"], "candidate_invalid", f"{what}.angle_deg"))
    if not ANGLE_RANGE[0] <= angle <= ANGLE_RANGE[1]:
        _refuse("candidate_invalid",
                f"{what}.angle_deg hors {list(ANGLE_RANGE)}")
    box_raw = raw["box"]
    _check_closed_keys(box_raw, _BOX_KEYS, f"{what}.box")
    box = {name: _round(_finite_number(
        box_raw[name], "candidate_invalid", f"{what}.box.{name}"))
        for name in ("x", "y", "width", "height")}
    # Bornes jugées après normalisation à 1e-6 ; aucun clipping :
    # une boîte qui déborde de la frame est refusée, pas corrigée.
    if (box["x"] < 0.0 or box["y"] < 0.0 or box["width"] <= 0.0
            or box["height"] <= 0.0
            or box["x"] + box["width"] > 1.0
            or box["y"] + box["height"] > 1.0):
        _refuse("box_out_of_bounds",
                f"{what}.box hors [0, 1]^2 ou taille nulle, "
                "aucun clipping silencieux")
    return {"frame": frame, "kind": kind, "angle_deg": angle,
            "confidence": confidence, "box": box,
            # Aire brute (non arrondie) pour le gate d'application :
            # 0,9000002 arrondi à 0,9 ne doit pas passer en douce.
            "_raw_area": float(box_raw["width"]) * float(box_raw["height"])}


def _iou(a, b):
    ax2, ay2 = a["x"] + a["width"], a["y"] + a["height"]
    bx2, by2 = b["x"] + b["width"], b["y"] + b["height"]
    inter_w = min(ax2, bx2) - max(a["x"], b["x"])
    inter_h = min(ay2, by2) - max(a["y"], b["y"])
    if inter_w <= 0.0 or inter_h <= 0.0:
        return 0.0
    inter = inter_w * inter_h
    union = a["width"] * a["height"] + b["width"] * b["height"] - inter
    if union <= 0.0:
        return 0.0
    # Normalisé à 1e-6 comme les coordonnées : un IoU mathématique de
    # 0,5 vaut 0,5000000000000001 en flottant et ne doit pas devenir
    # un doublon par accident d'arrondi binaire.
    return _round(inter / union)


class TextDetectContract:
    """Registre d'aperçus en mémoire + flux aperçu → plan.

    Une instance = un registre. Un aperçu d'une autre instance est
    inconnu ici (``preview_required``), jamais partagé.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._previews = {}
        self._counter = 0

    # -- aperçu ----------------------------------------------------
    def create_preview(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande: objet attendu")
        _scan_forbidden_content(request)
        _check_closed_keys(request, _PREVIEW_KEYS, "demande")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        if request["candidates_origin"] != "simulated":
            _refuse("model_not_allowed",
                    'candidates_origin doit valoir "simulated" : '
                    "aucun modèle réel dans ce prototype")
        source = _validate_source(request)
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        raw_candidates = request["candidates"]
        if not isinstance(raw_candidates, list):
            _refuse("candidate_invalid", "candidates: liste attendue")
        if len(raw_candidates) > MAX_CANDIDATES:
            _refuse("too_many_candidates",
                    f"> {MAX_CANDIDATES} candidats refusés, "
                    "aucune troncature")
        candidates = [_validate_candidate(raw, i, source)
                      for i, raw in enumerate(raw_candidates)]

        stats = {"candidates_received": len(candidates),
                 "filtered_low_confidence": 0,
                 "filtered_too_small": 0,
                 "filtered_kind_excluded": 0,
                 "suppressed_duplicates": 0}
        eligible = []
        for cand in candidates:
            # Ordre de comptage fixe et documenté : type, confiance,
            # taille. Un candidat écarté n'est compté qu'une fois.
            if cand["kind"] not in params["include_kinds"]:
                stats["filtered_kind_excluded"] += 1
            elif cand["confidence"] < params["min_confidence"]:
                stats["filtered_low_confidence"] += 1
            elif (cand["box"]["width"] < params["min_box_width"]
                    or cand["box"]["height"] < params["min_box_height"]):
                stats["filtered_too_small"] += 1
            else:
                eligible.append(cand)

        # NMS déterministe par frame : confiance décroissante, puis
        # coordonnées/type/angle. IoU strictement supérieur au seuil
        # = doublon ; exactement au seuil = conservé. Deux types
        # différents sur la même région restent un doublon.
        eligible.sort(key=lambda c: (
            -c["confidence"], c["frame"], c["box"]["y"], c["box"]["x"],
            c["box"]["width"], c["box"]["height"], c["kind"],
            c["angle_deg"]))
        kept = []
        for cand in eligible:
            if any(other["frame"] == cand["frame"]
                   and _iou(other["box"], cand["box"])
                   > params["iou_threshold"] for other in kept):
                stats["suppressed_duplicates"] += 1
            else:
                kept.append(cand)

        per_frame = {}
        for cand in kept:
            per_frame[cand["frame"]] = per_frame.get(cand["frame"], 0) + 1
        if per_frame and max(per_frame.values()) \
                > params["max_blocks_per_frame"]:
            _refuse("too_many_blocks",
                    "blocs par frame au-delà du plafond déclaré, "
                    "aucune troncature")
        if len(kept) > MAX_KEPT_TOTAL:
            _refuse("too_many_blocks_total",
                    f"> {MAX_KEPT_TOTAL} blocs retenus refusés")

        # Ordre de lecture approximatif : frame, haut→bas, gauche→
        # droite. L'indice repart à zéro à chaque frame et ne lie
        # aucun bloc d'une frame à l'autre.
        kept.sort(key=lambda c: (c["frame"], c["box"]["y"],
                                 c["box"]["x"], c["kind"]))
        blocks = []
        counters = {}
        for cand in kept:
            index = counters.get(cand["frame"], 0)
            counters[cand["frame"]] = index + 1
            blocks.append({
                "frame": cand["frame"], "block_index": index,
                "kind": cand["kind"], "box": dict(cand["box"]),
                "angle_deg": cand["angle_deg"],
                "confidence": cand["confidence"]})
        stats["kept"] = len(blocks)
        stats["frames_with_blocks"] = len(per_frame)
        stats["max_blocks_in_frame"] = max(per_frame.values(), default=0)

        warnings = []
        if not blocks:
            warnings.append("no_blocks_detected")
        if stats["filtered_low_confidence"]:
            warnings.append("low_confidence_filtered")
        if stats["filtered_too_small"]:
            warnings.append("too_small_filtered")
        if stats["filtered_kind_excluded"]:
            warnings.append("kind_excluded_filtered")
        if stats["suppressed_duplicates"]:
            warnings.append("duplicates_suppressed")
        if stats["max_blocks_in_frame"] == params["max_blocks_per_frame"] \
                and blocks:
            warnings.append("frame_at_block_cap")
        if any(c["_raw_area"] > LARGE_BOX_AREA_WARNING for c in kept):
            warnings.append("large_block_present")
        if any(abs(c["angle_deg"]) > ROTATED_WARNING_DEG for c in kept):
            warnings.append("rotated_blocks_present")

        record = {"source": source, "params": params,
                  "consent": consent, "blocks": blocks, "stats": stats,
                  "warnings": warnings,
                  "max_raw_area": max((c["_raw_area"] for c in kept),
                                      default=0.0)}
        canonical = json.dumps(
            {"source": source, "params": params, "consent": consent,
             "blocks": blocks}, sort_keys=True, separators=(",", ":"))
        with self._lock:
            if len(self._previews) >= MAX_PENDING_PREVIEWS:
                _refuse("preview_store_full",
                        f"{MAX_PENDING_PREVIEWS} aperçus en attente : "
                        "aucune éviction silencieuse")
            self._counter += 1
            preview_id = "tdp_" + hashlib.sha256(
                f"{self._counter}:{canonical}".encode()).hexdigest()[:24]
            self._previews[preview_id] = record
        return {
            "schema": PREVIEW_SCHEMA, "preview_id": preview_id,
            "simulated": True, "detection_executed": False,
            "transcription_performed": False,
            "text_content_stored": False,
            "cross_frame_linking": False,
            "source": dict(source), "params": dict(params),
            "blocks": [dict(b, box=dict(b["box"])) for b in blocks],
            "stats": dict(stats), "warnings": list(warnings),
        }

    # -- plan d'application ----------------------------------------
    def build_apply_plan(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande: objet attendu")
        preview_id = request.get("preview_id")
        with self._lock:
            known = isinstance(preview_id, str) \
                and preview_id in self._previews
        if not known:
            _refuse("preview_required",
                    "aperçu inconnu, déjà consommé ou d'une autre "
                    "instance : créer un aperçu d'abord")
        if request.get("preview_reviewed") is not True:
            # Seul refus sans consommation : l'humain n'a pas encore
            # déclaré avoir revu l'aperçu.
            _refuse("preview_not_reviewed",
                    "preview_reviewed doit valoir true strictement")
        with self._lock:
            record = self._previews.pop(preview_id, None)
        if record is None:  # course entre deux appels concurrents
            _refuse("preview_required", "aperçu déjà consommé")
        # À partir d'ici l'aperçu est consommé, succès ou refus.
        _scan_forbidden_content(request)
        _check_closed_keys(request, _APPLY_KEYS, "demande")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        if source != record["source"] or params != record["params"] \
                or consent != record["consent"]:
            _refuse("preview_drift",
                    "source/params/consentement différents de l'aperçu "
                    "revu : nouvel aperçu obligatoire")
        if not record["blocks"]:
            _refuse("apply_no_blocks",
                    "aperçu sans bloc retenu : rien à appliquer")
        if record["max_raw_area"] > APPLY_MAX_BOX_AREA:
            _refuse("apply_box_covers_frame",
                    "un bloc couvre > 90 % de la frame (aire brute) : "
                    "faux positif probable, aucun override")
        return {
            "schema": PLAN_SCHEMA, "status": "plan_only_no_detection",
            "simulated": True, "detection_executed": False,
            "transcription_performed": False,
            "text_content_stored": False,
            "cross_frame_linking": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "source": dict(record["source"]),
            "params": dict(record["params"]),
            "blocks": [dict(b, box=dict(b["box"]))
                       for b in record["blocks"]],
            "stats": dict(record["stats"]),
            "warnings": list(record["warnings"]),
            "steps": [
                "human_approval_of_previewed_blocks",
                "separate_engine_boxes_only_no_transcription",
                "qa_capture_with_block_overlay",
            ],
        }
