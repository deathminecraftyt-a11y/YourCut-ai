"""Contrat simulé « retouche / suppression d'objet IA » — logique pure.

But : définir ce qu'une IA doit fournir et prouver AVANT qu'un moteur
d'inpainting en processus séparé (hors périmètre, lignes 331 et 642
de la matrice 1320, statut ``moteur_separe``) retouche un objet.
Ce module n'exécute aucun modèle, ne télécharge aucun poids, ne lit
aucun média, n'expose aucun outil MCP. Le « masque » d'aperçu est un
échantillon synthétique fourni par l'appelant, plafonné en taille.

Différence avec la suppression de fond : ici la retouche est
*localisée*. Trois bornes spatiales sont donc obligatoires, sans
aucun défaut implicite :

1. une région rectangulaire bornée dans le cadre (ni minuscule, ni
   plus de la moitié du cadre : au-delà ce n'est plus une retouche) ;
2. une marge de contexte autour de la région, dont le ratio
   contexte/région réel (après écrêtage aux bords) est calculé ;
3. un échantillon de masque borné, au format (aspect) de la région,
   dont on calcule la fraction à retirer.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` valide la licence du modèle
   (allowlist SPDX permissive, vérifiée, sortie commerciale, poids
   épinglés SHA-256 jamais embarqués, processus séparé local
   uniquement — cloud refusé), les droits sur l'asset, le
   consentement si la cible est une personne, la région, le contexte
   et les paramètres bornés (seuil de masque, dilatation, feather,
   force, pas, graine épinglée).
2. ``build_apply_plan(request)`` exige l'identifiant de cet aperçu,
   ``preview_reviewed is True`` et une identité strictement identique.
   Aperçu à usage unique : consommé dès la revue déclarée, que
   l'application réussisse ou soit refusée. Sans aperçu : refus.

Refus de principe (fail-closed) : suppression de filigrane
(watermark), écrasement de l'original, retouche hors région
(``preserve_outside_region`` doit valoir true), remplissage
génératif libre par prompt (seul ``context_inpaint`` est admis :
reconstruire depuis le contexte, pas inventer un nouvel objet).

Gates d'application, jugés sur les valeurs brutes de l'aperçu :
fraction retirée ni quasi nulle ni quasi totale, masque pas « mou »,
contexte suffisant. Le résultat est un *plan* seulement
(``model_executed: False``, ``render_executed: False``, approbation
humaine encore requise), jamais un rendu ni un asset modifié.
Voir docs/catalogue/object-remove-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.object-remove/1"
PREVIEW_SCHEMA = "yourcut.object-remove-preview/1"
PLAN_SCHEMA = "yourcut.object-remove-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_ATTRIBUTION_CHARS = 200

# Cadre et région bornés (pixels entiers, aucun défaut).
FRAME_WIDTH_MIN, FRAME_WIDTH_MAX = 16, 7680
FRAME_HEIGHT_MIN, FRAME_HEIGHT_MAX = 16, 4320
REGION_MIN_SIDE = 4                    # chaque côté >= 4 px
REGION_MAX_AREA_FRACTION = 0.5         # retouche, pas régénération
REGION_MAX_SIDE_FRACTION = 0.95        # aucun côté quasi plein cadre
CONTEXT_MARGIN_MIN, CONTEXT_MARGIN_MAX = 8, 256

# Échantillon de masque de la région (aperçu, pas le masque réel).
MAX_MASK_WIDTH = 256
MAX_MASK_HEIGHT = 256
MAX_MASK_PIXELS = 16384
MASK_ASPECT_TOLERANCE = 0.05           # écart relatif d'aspect admis

# Paramètres bornés (tous obligatoires).
THRESHOLD_MIN, THRESHOLD_MAX = 0.05, 0.95
DILATION_MAX_PX = 64
FEATHER_MAX_PX = 32
STRENGTH_MIN, STRENGTH_MAX = 0.1, 1.0
STEPS_MIN, STEPS_MAX = 1, 100
SEED_MAX = 2_147_483_647

# Gates d'application, jugés sur les valeurs brutes de l'aperçu.
APPLY_MIN_REMOVED_FRACTION = 0.01
APPLY_MAX_REMOVED_FRACTION = 0.95
APPLY_MAX_PARTIAL_FRACTION = 0.8
APPLY_MIN_CONTEXT_RATIO = 0.10

# Licences de modèle admises : permissives uniquement. GPL/AGPL,
# non-commercial, propriétaire et inconnu sont refusés (fail-closed) ;
# la monétisation des vidéos YourCut exige en outre une sortie
# commerciale explicitement autorisée.
ALLOWED_MODEL_LICENCES = ("Apache-2.0", "MIT", "BSD-2-Clause",
                          "BSD-3-Clause", "ISC", "CC0-1.0")
EXECUTION_MODES = ("separate_process_local",)  # cloud refusé ici
TARGET_KINDS = ("object", "person", "animal", "vehicle", "text_overlay")
FILL_STRATEGIES = ("context_inpaint",)  # pas de prompt génératif libre

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "frame_width", "frame_height", "region",
                 "context_margin_px", "target_kind",
                 "rights_confirmed", "consent_confirmed", "model",
                 "params", "mask_width", "mask_height", "mask_alpha"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "frame_width",
               "frame_height", "region", "context_margin_px",
               "target_kind", "rights_confirmed", "consent_confirmed",
               "model", "params"}
_REGION_KEYS = {"x", "y", "width", "height"}
_MODEL_KEYS = {"model_id", "model_version", "weights_sha256",
               "licence_spdx", "licence_verified",
               "commercial_output_allowed", "attribution_required",
               "attribution_text", "weights_bundled", "execution_mode"}
_PARAM_KEYS = {"mask_threshold", "dilation_px", "feather_px",
               "strength", "steps", "seed", "fill_strategy",
               "preserve_outside_region", "overwrite_original"}


class ObjectRemoveContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ObjectRemoveContractError(code, message)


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


def _bounded_int(value, low, high, code, what):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse(code, f"{what}: entier attendu")
    if not low <= value <= high:
        _refuse(code, f"{what}: hors [{low}, {high}]")
    return value


def _check_closed_keys(obj, allowed, what):
    if not isinstance(obj, dict):
        _refuse("request_invalid", f"{what}: objet attendu")
    unknown = set(obj) - allowed
    if unknown:
        _refuse("unknown_keys", f"{what}: clés inconnues {sorted(unknown)}")
    missing = allowed - set(obj)
    if missing:
        _refuse("missing_keys",
                f"{what}: clés manquantes {sorted(missing)} "
                "(aucun défaut implicite)")


def _check_asset_and_frames(req):
    asset_id = req["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("asset_invalid", "asset_id: identifiant borné attendu")
    frames = {}
    for name in ("frame_start", "frame_end"):
        frames[name] = _bounded_int(req[name], 0, MAX_FRAME,
                                    "frame_invalid", name)
    if frames["frame_end"] < frames["frame_start"]:
        _refuse("frame_invalid", "frame_end < frame_start")
    if frames["frame_end"] - frames["frame_start"] > MAX_FRAME_SPAN:
        _refuse("frame_invalid", f"plage > {MAX_FRAME_SPAN} frames")
    return asset_id, frames["frame_start"], frames["frame_end"]


def _check_target_and_rights(req):
    kind = req["target_kind"]
    if kind == "watermark":
        _refuse("watermark_removal_refused",
                "suppression de filigrane refusée par principe "
                "(protection d'œuvre tierce, pas une retouche)")
    if kind not in TARGET_KINDS:
        _refuse("target_invalid",
                f"target_kind: un de {list(TARGET_KINDS)} attendu")
    if req["rights_confirmed"] is not True:
        _refuse("rights_required",
                "rights_confirmed doit valoir true: droits de "
                "retouche sur l'asset confirmés, jamais supposés")
    consent = req["consent_confirmed"]
    if not isinstance(consent, bool):
        _refuse("consent_invalid", "consent_confirmed: booléen attendu")
    if kind == "person" and consent is not True:
        _refuse("consent_required",
                "cible personne: consentement confirmé exigé "
                "(effacement d'une personne identifiable)")
    return kind, True, consent


def validate_region(req):
    """Cadre + région + contexte. Retourne (dict normalisé, brut).

    Le ratio de contexte est calculé sur la région élargie de la
    marge puis écrêtée au cadre : une région collée au bord dispose
    de moins de contexte réel que la marge déclarée, et c'est ce
    ratio réel — pas la déclaration — qui sera jugé à l'application.
    """
    frame_w = _bounded_int(req["frame_width"], FRAME_WIDTH_MIN,
                           FRAME_WIDTH_MAX, "frame_size_invalid",
                           "frame_width")
    frame_h = _bounded_int(req["frame_height"], FRAME_HEIGHT_MIN,
                           FRAME_HEIGHT_MAX, "frame_size_invalid",
                           "frame_height")
    region = req["region"]
    _check_closed_keys(region, _REGION_KEYS, "region")
    x = _bounded_int(region["x"], 0, frame_w, "region_invalid", "region.x")
    y = _bounded_int(region["y"], 0, frame_h, "region_invalid", "region.y")
    width = _bounded_int(region["width"], REGION_MIN_SIDE, frame_w,
                         "region_invalid", "region.width")
    height = _bounded_int(region["height"], REGION_MIN_SIDE, frame_h,
                          "region_invalid", "region.height")
    if x + width > frame_w or y + height > frame_h:
        _refuse("region_out_of_frame",
                "région hors cadre: x+width / y+height dépassent "
                "le cadre déclaré")
    area_fraction = (width * height) / (frame_w * frame_h)
    if area_fraction > REGION_MAX_AREA_FRACTION:
        _refuse("region_too_large",
                f"région {area_fraction:.3f} du cadre > "
                f"{REGION_MAX_AREA_FRACTION}: ce n'est plus une "
                "retouche localisée")
    if width / frame_w > REGION_MAX_SIDE_FRACTION \
            or height / frame_h > REGION_MAX_SIDE_FRACTION:
        _refuse("region_too_large",
                "un côté de la région couvre quasi tout le cadre")
    margin = _bounded_int(req["context_margin_px"], CONTEXT_MARGIN_MIN,
                          CONTEXT_MARGIN_MAX, "context_invalid",
                          "context_margin_px")
    exp_x0, exp_y0 = max(0, x - margin), max(0, y - margin)
    exp_x1 = min(frame_w, x + width + margin)
    exp_y1 = min(frame_h, y + height + margin)
    expanded_area = (exp_x1 - exp_x0) * (exp_y1 - exp_y0)
    region_area = width * height
    context_ratio = (expanded_area - region_area) / region_area
    touches_border = (x == 0 or y == 0 or x + width == frame_w
                      or y + height == frame_h)
    normalized = {
        "frame_width": frame_w, "frame_height": frame_h,
        "region": {"x": x, "y": y, "width": width, "height": height},
        "context_margin_px": margin,
        "region_area_fraction": _round(area_fraction),
        "context_ratio": _round(context_ratio),
        "expanded_bbox": {"x_min": exp_x0, "y_min": exp_y0,
                          "x_max": exp_x1 - 1, "y_max": exp_y1 - 1},
        "touches_border": touches_border,
    }
    raw = {"area_fraction": area_fraction, "context_ratio": context_ratio}
    return normalized, raw


def validate_model(model):
    """Gate licence/identité du modèle. Retourne le dict normalisé.

    Fail-closed : licence hors allowlist permissive, non vérifiée,
    sans sortie commerciale, poids non épinglés ou embarqués,
    exécution non locale séparée => refus, avant même l'aperçu.
    Aucun poids n'est lu ici : le SHA-256 est une déclaration
    épinglée, à confronter au fichier réel côté moteur séparé.
    """
    _check_closed_keys(model, _MODEL_KEYS, "model")
    model_id = model["model_id"]
    if not isinstance(model_id, str) or not _MODEL_ID_RE.match(model_id) \
            or ".." in model_id:
        _refuse("model_invalid", "model_id: identifiant borné attendu")
    version = model["model_version"]
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        _refuse("model_invalid", "model_version: version bornée attendue")
    weights = model["weights_sha256"]
    if not isinstance(weights, str) or not _SHA256_RE.match(weights):
        _refuse("weights_unpinned",
                "weights_sha256: empreinte hex 64 minuscule exigée "
                "(poids épinglés, jamais « latest »)")
    licence = model["licence_spdx"]
    if licence not in ALLOWED_MODEL_LICENCES:
        _refuse("licence_refused",
                f"licence_spdx {licence!r} refusée: allowlist "
                f"permissive {list(ALLOWED_MODEL_LICENCES)} seulement")
    if model["licence_verified"] is not True:
        _refuse("licence_unverified",
                "licence_verified doit valoir true (texte de licence "
                "lu et confronté aux poids, pas supposé)")
    if model["commercial_output_allowed"] is not True:
        _refuse("licence_no_commercial_output",
                "sortie commerciale non autorisée: incompatible avec "
                "la monétisation des vidéos YourCut")
    attribution_required = model["attribution_required"]
    if not isinstance(attribution_required, bool):
        _refuse("licence_invalid", "attribution_required: booléen attendu")
    attribution_text = model["attribution_text"]
    if attribution_required:
        if not isinstance(attribution_text, str) \
                or not attribution_text.strip() \
                or len(attribution_text) > MAX_ATTRIBUTION_CHARS \
                or any(ord(char) < 32 or ord(char) == 127
                       for char in attribution_text):
            _refuse("attribution_missing",
                    "attribution exigée par la licence: texte borné "
                    f"(1..{MAX_ATTRIBUTION_CHARS} caractères) requis")
    elif attribution_text is not None:
        _refuse("attribution_unexpected",
                "attribution_text doit valoir null si la licence "
                "n'exige pas d'attribution")
    if model["weights_bundled"] is not False:
        _refuse("weights_bundled_refused",
                "poids embarqués dans le dépôt refusés: processus "
                "séparé, poids installés hors dépôt")
    if model["execution_mode"] not in EXECUTION_MODES:
        _refuse("execution_refused",
                f"execution_mode: {list(EXECUTION_MODES)} seulement "
                "(cloud refusé dans ce prototype: média non envoyé)")
    return {
        "model_id": model_id,
        "model_version": version,
        "weights_sha256": weights,
        "licence_spdx": licence,
        "licence_verified": True,
        "commercial_output_allowed": True,
        "attribution_required": attribution_required,
        "attribution_text": attribution_text,
        "weights_bundled": False,
        "execution_mode": model["execution_mode"],
    }


def validate_params(params):
    """Paramètres bornés, aucun défaut. Retourne le dict normalisé.

    La normalisation (arrondi 6 décimales) précède les bornes et le
    calcul : ce qui est prévisualisé est exactement ce qui sera
    appliqué, sans dérive d'arrondi entre les deux temps.
    """
    _check_closed_keys(params, _PARAM_KEYS, "params")
    threshold = _round(_finite_number(params["mask_threshold"],
                                      "params_invalid", "mask_threshold"))
    if not THRESHOLD_MIN <= threshold <= THRESHOLD_MAX:
        _refuse("params_out_of_bounds",
                f"mask_threshold hors [{THRESHOLD_MIN}, {THRESHOLD_MAX}]")
    dilation = _bounded_int(params["dilation_px"], 0, DILATION_MAX_PX,
                            "params_out_of_bounds", "dilation_px")
    feather = _bounded_int(params["feather_px"], 0, FEATHER_MAX_PX,
                           "params_out_of_bounds", "feather_px")
    strength = _round(_finite_number(params["strength"],
                                     "params_invalid", "strength"))
    if not STRENGTH_MIN <= strength <= STRENGTH_MAX:
        _refuse("params_out_of_bounds",
                f"strength hors [{STRENGTH_MIN}, {STRENGTH_MAX}]")
    steps = _bounded_int(params["steps"], STEPS_MIN, STEPS_MAX,
                         "params_out_of_bounds", "steps")
    seed = _bounded_int(params["seed"], 0, SEED_MAX,
                        "params_out_of_bounds", "seed")
    if params["fill_strategy"] not in FILL_STRATEGIES:
        _refuse("fill_strategy_refused",
                f"fill_strategy: {list(FILL_STRATEGIES)} seulement "
                "(reconstruction depuis le contexte, aucun prompt "
                "génératif libre dans ce contrat)")
    if params["preserve_outside_region"] is not True:
        _refuse("outside_region_refused",
                "preserve_outside_region doit valoir true: la "
                "retouche ne touche jamais hors de la région dilatée")
    if params["overwrite_original"] is not False:
        _refuse("overwrite_refused",
                "overwrite_original doit valoir false: le résultat "
                "est une nouvelle version d'asset, l'original reste")
    return {"mask_threshold": threshold, "dilation_px": dilation,
            "feather_px": feather, "strength": strength,
            "steps": steps, "seed": seed,
            "fill_strategy": params["fill_strategy"],
            "preserve_outside_region": True,
            "overwrite_original": False}


def _check_mask(req, region):
    width = _bounded_int(req["mask_width"], 1, MAX_MASK_WIDTH,
                         "mask_invalid", "mask_width")
    height = _bounded_int(req["mask_height"], 1, MAX_MASK_HEIGHT,
                          "mask_invalid", "mask_height")
    if width * height > MAX_MASK_PIXELS:
        _refuse("mask_too_large",
                f"masque {width}x{height} > {MAX_MASK_PIXELS} pixels")
    region_aspect = region["width"] / region["height"]
    mask_aspect = width / height
    if abs(mask_aspect - region_aspect) / region_aspect \
            > MASK_ASPECT_TOLERANCE:
        _refuse("mask_aspect_mismatch",
                "aspect du masque d'aperçu incompatible avec la "
                "région (échantillon déformé = aperçu mensonger)")
    mask = req["mask_alpha"]
    if not isinstance(mask, (list, tuple)):
        _refuse("mask_invalid", "mask_alpha: liste d'alpha attendue")
    if len(mask) != width * height:
        _refuse("mask_invalid",
                f"mask_alpha: {len(mask)} valeurs pour "
                f"{width}x{height}={width * height} pixels")
    values = []
    for index, raw in enumerate(mask):
        value = _finite_number(raw, "mask_invalid",
                               f"mask_alpha[{index}]")
        if not 0.0 <= value <= 1.0:
            _refuse("mask_out_of_bounds",
                    f"mask_alpha[{index}]={value} hors [0, 1]")
        values.append(_round(value))
    return width, height, values


def _mask_stats(values, width, height, threshold):
    count = len(values)
    removed = sum(1 for a in values if a >= threshold)
    partial = sum(1 for a in values if 0.0 < a < 1.0)
    bbox = None
    if removed:
        xs = [i % width for i, a in enumerate(values) if a >= threshold]
        ys = [i // width for i, a in enumerate(values) if a >= threshold]
        bbox = {"x_min": min(xs), "y_min": min(ys),
                "x_max": max(xs), "y_max": max(ys)}
    raw = {"removed_fraction": removed / count,
           "kept_fraction": 1.0 - removed / count,
           "partial_fraction": partial / count,
           "mean_alpha": sum(values) / count}
    stats = {key: _round(value) for key, value in raw.items()}
    stats["pixel_count"] = count
    stats["removed_bbox"] = bbox
    return stats, raw


class ObjectRemoveContract:
    """Registre d'aperçus en mémoire, à usage unique, thread-safe."""

    def __init__(self):
        self._previews = {}
        self._counter = 0
        self._lock = threading.Lock()

    @property
    def pending_previews(self):
        with self._lock:
            return len(self._previews)

    def _identity(self, request):
        asset_id, frame_start, frame_end = _check_asset_and_frames(request)
        kind, rights, consent = _check_target_and_rights(request)
        geometry, geo_raw = validate_region(request)
        model = validate_model(request["model"])   # licence re-jugée
        params = validate_params(request["params"])
        if params["dilation_px"] + params["feather_px"] \
                > geometry["context_margin_px"]:
            _refuse("dilation_exceeds_context",
                    "dilatation + feather dépassent la marge de "
                    "contexte: la retouche sortirait de la zone "
                    "déclarée et prévisualisée")
        identity = {
            "asset_id": asset_id, "frame_start": frame_start,
            "frame_end": frame_end, "geometry": geometry,
            "target_kind": kind, "rights_confirmed": rights,
            "consent_confirmed": consent, "model": model,
            "params": params,
        }
        return identity, geo_raw

    def create_preview(self, request):
        _check_closed_keys(request, _PREVIEW_KEYS, "request")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema: {SCHEMA!r} attendu")
        identity, geo_raw = self._identity(request)
        geometry = identity["geometry"]
        width, height, mask = _check_mask(request, geometry["region"])
        stats, raw = _mask_stats(mask, width, height,
                                 identity["params"]["mask_threshold"])
        mask_sha256 = hashlib.sha256(json.dumps(
            {"mask_width": width, "mask_height": height,
             "mask_alpha": mask},
            separators=(",", ":"), sort_keys=True).encode()).hexdigest()
        warnings = []
        if geo_raw["area_fraction"] > 0.25:
            warnings.append("large_region_over_quarter_frame")
        if geometry["touches_border"]:
            warnings.append("region_touches_border_context_limited")
        if geo_raw["context_ratio"] < 0.25:
            warnings.append("low_context_ratio_reconstruction_risky")
        if raw["removed_fraction"] > 0.75:
            warnings.append("most_of_region_removed")
        if raw["partial_fraction"] > 0.35:
            warnings.append("high_partial_fraction_edge_quality")
        if identity["params"]["dilation_px"] == 0:
            warnings.append("no_dilation_halo_risk")
        if identity["params"]["feather_px"] == 0:
            warnings.append("hard_edge_no_feather")
        if identity["frame_end"] > identity["frame_start"]:
            warnings.append("temporal_coherence_unverified")
        if identity["frame_end"] - identity["frame_start"] > 10_000:
            warnings.append("large_frame_span_compute_cost")
        if identity["model"]["attribution_required"]:
            warnings.append("model_attribution_must_be_shown")
        with self._lock:
            if len(self._previews) >= MAX_PENDING_PREVIEWS:
                _refuse("too_many_previews",
                        f"{MAX_PENDING_PREVIEWS} aperçus en attente: "
                        "appliquer ou abandonner avant d'en créer")
            self._counter += 1
            preview_id = f"orp-{self._counter:04d}-{mask_sha256[:12]}"
            self._previews[preview_id] = {
                "identity": identity, "stats": stats, "raw": raw,
                "geo_raw": geo_raw, "mask_sha256": mask_sha256,
                "mask_width": width, "mask_height": height,
            }
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "asset_id": identity["asset_id"],
            "frame_start": identity["frame_start"],
            "frame_end": identity["frame_end"],
            "geometry": geometry,
            "target_kind": identity["target_kind"],
            "model": identity["model"],
            "params": identity["params"],
            "mask": {"mask_width": width, "mask_height": height,
                     "mask_sha256": mask_sha256},
            "stats": stats,
            "warnings": warnings,
            "model_executed": False,
            "render_executed": False,
            "preview_review_required": True,
        }

    def build_apply_plan(self, request):
        _check_closed_keys(request, _APPLY_KEYS, "request")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema: {SCHEMA!r} attendu")
        preview_id = request["preview_id"]
        if not isinstance(preview_id, str) or not preview_id:
            _refuse("preview_required",
                    "preview_id: aperçu obligatoire avant application")
        with self._lock:
            record = self._previews.get(preview_id)
            if record is None:
                _refuse("preview_required",
                        "aperçu inconnu ou déjà consommé: "
                        "application refusée (fail-closed)")
            if request["preview_reviewed"] is not True:
                # Pas encore revu : l'aperçu reste utilisable après
                # revue réelle, il n'est pas consommé par ce refus.
                _refuse("preview_not_reviewed",
                        "preview_reviewed doit valoir true: l'aperçu "
                        "avant/après doit être vu avant application")
            # Dès la revue déclarée, l'aperçu est consommé, que la
            # suite réussisse ou soit refusée (dérive, gates).
            del self._previews[preview_id]
        identity, _geo_raw = self._identity(request)
        if identity != record["identity"]:
            _refuse("preview_drift",
                    "identité différente de l'aperçu revu (asset, "
                    "frames, région/contexte, cible, modèle/licence "
                    "ou paramètres): nouvel aperçu obligatoire")
        raw, geo_raw = record["raw"], record["geo_raw"]
        if raw["removed_fraction"] < APPLY_MIN_REMOVED_FRACTION:
            _refuse("nothing_to_remove",
                    "fraction retirée < 1 % de la région: rien à "
                    "retoucher, application refusée")
        # Masque mou jugé avant « région quasi entièrement retirée » :
        # un masque 100 % partiel au-dessus du seuil est aussi 100 %
        # retiré, mais le diagnostic utile est le raffinement.
        if raw["partial_fraction"] > APPLY_MAX_PARTIAL_FRACTION:
            _refuse("mask_too_soft",
                    "masque > 80 % partiel: contours mous "
                    "inexploitables, raffinement requis")
        if raw["removed_fraction"] > APPLY_MAX_REMOVED_FRACTION:
            _refuse("region_fully_removed",
                    "fraction retirée > 95 % de la région: plus de "
                    "référence locale, élargir la région ou refuser")
        if geo_raw["context_ratio"] < APPLY_MIN_CONTEXT_RATIO:
            _refuse("insufficient_context",
                    "contexte réel < 10 % de la région (bord de "
                    "cadre): reconstruction non fondée, refusée")
        return {
            "schema": PLAN_SCHEMA,
            "status": "apply_plan_ready",
            "preview_id": preview_id,
            "asset_id": identity["asset_id"],
            "frame_start": identity["frame_start"],
            "frame_end": identity["frame_end"],
            "geometry": identity["geometry"],
            "target_kind": identity["target_kind"],
            "model": identity["model"],
            "params": identity["params"],
            "mask": {"mask_width": record["mask_width"],
                     "mask_height": record["mask_height"],
                     "mask_sha256": record["mask_sha256"]},
            "stats": record["stats"],
            "model_executed": False,
            "render_executed": False,
            "human_approval_required": True,
            "output": "new_asset_version_original_preserved",
            "next_steps": [
                "approbation humaine du plan",
                "moteur d'inpainting en processus séparé local, "
                "poids confrontés au SHA-256 épinglé et licence "
                "revérifiée",
                "QA avant/après sur clip réel (halo, texture, "
                "temporel, hors-région inchangé) avant toute "
                "exposition MCP",
            ],
        }
