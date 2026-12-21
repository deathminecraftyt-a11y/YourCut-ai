"""Contrat simulé « suppression de fond IA » — logique pure, aucun modèle.

But : définir ce qu'une IA doit fournir et prouver AVANT qu'un moteur
de matting/segmentation en processus séparé (hors périmètre, lignes
310 et 640 de la matrice 1320) supprime un arrière-plan. Ce module
n'exécute aucun modèle, ne télécharge aucun poids, ne lit aucun média,
n'expose aucun outil MCP. Le « masque » d'aperçu est un échantillon
synthétique d'alpha fourni par l'appelant, plafonné en taille.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` valide, sans aucun défaut implicite :
   - la licence du modèle (allowlist SPDX permissive, licence
     vérifiée, sortie commerciale autorisée, poids épinglés par
     SHA-256, jamais embarqués dans le dépôt, exécution en processus
     séparé local uniquement — cloud refusé) ;
   - des paramètres bornés (seuil, bande de feather alpha) ;
   - un échantillon de masque borné, dont il calcule les
     statistiques (fractions transparent/opaque/partiel, alpha
     moyen, boîte englobante du sujet).
2. ``build_apply_plan(request)`` exige l'identifiant de cet aperçu,
   ``preview_reviewed is True`` et une identité strictement identique
   (asset, frames, modèle+licence, paramètres). L'aperçu est à usage
   unique : toute tentative d'application après revue le consomme,
   réussie ou refusée. Sans aperçu enregistré, refus — fail-closed.

Gates d'application, jugés sur les statistiques brutes de l'aperçu :
sujet présent mais pas plein cadre (sinon rien n'est supprimé, ou le
sujet est perdu), masque pas « mou » (trop de partiel = détourage
inexploitable). Le résultat est un *plan* seulement
(``model_executed: False``, ``render_executed: False``, approbation
humaine encore requise), jamais un rendu.

Modèle de référence simplifié : alpha' = 0 sous ``threshold -
feather/2``, 1 au-dessus de ``threshold + feather/2``, smoothstep
entre les deux (``feather = 0`` = bord binaire au seuil). Ce n'est ni
un matting (cheveux, verre, voile) ni un raffinement spatial.
Voir docs/catalogue/background-remove-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.background-remove/1"
PREVIEW_SCHEMA = "yourcut.background-remove-preview/1"
PLAN_SCHEMA = "yourcut.background-remove-plan/1"

MAX_WIDTH = 256
MAX_HEIGHT = 256
MAX_PIXELS = 16384
MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_ATTRIBUTION_CHARS = 200

# Bornes des paramètres (tous obligatoires, aucun défaut).
THRESHOLD_MIN = 0.05         # threshold dans [0.05, 0.95]
THRESHOLD_MAX = 0.95
FEATHER_MAX = 0.4            # feather (bande alpha) dans [0, 0.4]

# Gates d'application, jugés sur les statistiques brutes de l'aperçu.
APPLY_MIN_SUBJECT_FRACTION = 0.01    # sujet (alpha' > 0) minimal
APPLY_MAX_SUBJECT_FRACTION = 0.95    # au-delà, fond non supprimé
APPLY_MIN_TRANSPARENT_FRACTION = 0.01
APPLY_MAX_PARTIAL_FRACTION = 0.8     # masque mou inexploitable

# Licences de modèle admises : permissives uniquement. GPL/AGPL,
# non-commercial, propriétaire et inconnu sont refusés (fail-closed) :
# un moteur copyleft devrait vivre en processus séparé audité, ce que
# ce prototype ne prouve pas ; la monétisation des vidéos YourCut
# exige en outre une sortie commerciale explicitement autorisée.
ALLOWED_MODEL_LICENCES = ("Apache-2.0", "MIT", "BSD-2-Clause",
                          "BSD-3-Clause", "ISC", "CC0-1.0")
EXECUTION_MODES = ("separate_process_local",)  # cloud refusé ici
SUBJECT_KINDS = ("person", "animal", "object", "product", "other")
OUTPUT_FORMATS = ("rgba_alpha", "alpha_matte")

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "subject_kind", "consent_confirmed", "model", "params",
                 "width", "height", "mask_alpha"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "subject_kind",
               "consent_confirmed", "model", "params"}
_MODEL_KEYS = {"model_id", "model_version", "weights_sha256",
               "licence_spdx", "licence_verified",
               "commercial_output_allowed", "attribution_required",
               "attribution_text", "weights_bundled", "execution_mode"}
_PARAM_KEYS = {"threshold", "feather", "invert", "output_format"}


class BackgroundRemoveContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise BackgroundRemoveContractError(code, message)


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
        value = req[name]
        if isinstance(value, bool) or not isinstance(value, int):
            _refuse("frame_invalid", f"{name}: entier attendu")
        if not 0 <= value <= MAX_FRAME:
            _refuse("frame_invalid", f"{name}: hors [0, {MAX_FRAME}]")
        frames[name] = value
    if frames["frame_end"] < frames["frame_start"]:
        _refuse("frame_invalid", "frame_end < frame_start")
    if frames["frame_end"] - frames["frame_start"] > MAX_FRAME_SPAN:
        _refuse("frame_invalid", f"plage > {MAX_FRAME_SPAN} frames")
    return asset_id, frames["frame_start"], frames["frame_end"]


def _check_subject(req):
    kind = req["subject_kind"]
    if kind not in SUBJECT_KINDS:
        _refuse("subject_invalid",
                f"subject_kind: un de {list(SUBJECT_KINDS)} attendu")
    consent = req["consent_confirmed"]
    if not isinstance(consent, bool):
        _refuse("consent_invalid", "consent_confirmed: booléen attendu")
    if kind == "person" and consent is not True:
        _refuse("consent_required",
                "sujet personne: consentement confirmé exigé "
                "(détourage d'une personne identifiable)")
    return kind, consent


def validate_model(model):
    """Gate licence/identité du modèle. Retourne le dict normalisé.

    Fail-closed : toute licence hors allowlist permissive, non
    vérifiée, sans sortie commerciale, poids non épinglés ou
    embarqués, exécution non locale séparée => refus, avant même
    l'aperçu. Aucun poids n'est lu ni vérifié ici : le SHA-256 est
    une déclaration épinglée, à confronter au fichier réel côté
    moteur séparé.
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
    threshold = _round(_finite_number(params["threshold"],
                                      "params_invalid", "threshold"))
    if not THRESHOLD_MIN <= threshold <= THRESHOLD_MAX:
        _refuse("params_out_of_bounds",
                f"threshold hors [{THRESHOLD_MIN}, {THRESHOLD_MAX}]")
    feather = _round(_finite_number(params["feather"],
                                    "params_invalid", "feather"))
    if not 0.0 <= feather <= FEATHER_MAX:
        _refuse("params_out_of_bounds",
                f"feather hors [0, {FEATHER_MAX}]")
    if params["invert"] is not False:
        _refuse("invert_refused",
                "invert doit valoir false: ce contrat supprime le "
                "fond, il ne conserve pas le fond en effaçant le sujet")
    if params["output_format"] not in OUTPUT_FORMATS:
        _refuse("params_invalid",
                f"output_format: un de {list(OUTPUT_FORMATS)} attendu")
    return {"threshold": threshold, "feather": feather, "invert": False,
            "output_format": params["output_format"]}


def _check_mask(req):
    width, height = req["width"], req["height"]
    for name, value, cap in (("width", width, MAX_WIDTH),
                             ("height", height, MAX_HEIGHT)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= cap:
            _refuse("mask_invalid", f"{name}: entier dans [1, {cap}]")
    if width * height > MAX_PIXELS:
        _refuse("mask_too_large",
                f"masque {width}x{height} > {MAX_PIXELS} pixels")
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


def _apply_threshold(values, threshold, feather):
    low = threshold - feather / 2.0
    high = threshold + feather / 2.0
    out = []
    for value in values:
        if feather == 0.0:
            out.append(1.0 if value >= threshold else 0.0)
        elif value <= low:
            out.append(0.0)
        elif value >= high:
            out.append(1.0)
        else:
            t = (value - low) / feather
            out.append(3.0 * t * t - 2.0 * t * t * t)  # smoothstep
    return out


def _mask_stats(alpha, width, height):
    count = len(alpha)
    transparent = sum(1 for a in alpha if a == 0.0)
    opaque = sum(1 for a in alpha if a == 1.0)
    partial = count - transparent - opaque
    subject = count - transparent
    bbox = None
    if subject:
        xs = [i % width for i, a in enumerate(alpha) if a > 0.0]
        ys = [i // width for i, a in enumerate(alpha) if a > 0.0]
        bbox = {"x_min": min(xs), "y_min": min(ys),
                "x_max": max(xs), "y_max": max(ys)}
    raw = {
        "transparent_fraction": transparent / count,
        "opaque_fraction": opaque / count,
        "partial_fraction": partial / count,
        "subject_fraction": subject / count,
        "mean_alpha": sum(alpha) / count,
    }
    stats = {key: _round(value) for key, value in raw.items()}
    stats["pixel_count"] = count
    stats["subject_bbox"] = bbox
    return stats, raw


class BackgroundRemoveContract:
    """Registre d'aperçus en mémoire, à usage unique, thread-safe."""

    def __init__(self):
        self._previews = {}
        self._counter = 0
        self._lock = threading.Lock()

    @property
    def pending_previews(self):
        with self._lock:
            return len(self._previews)

    def create_preview(self, request):
        _check_closed_keys(request, _PREVIEW_KEYS, "request")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema: {SCHEMA!r} attendu")
        asset_id, frame_start, frame_end = _check_asset_and_frames(request)
        subject_kind, consent = _check_subject(request)
        model = validate_model(request["model"])
        params = validate_params(request["params"])
        width, height, mask = _check_mask(request)
        alpha = _apply_threshold(mask, params["threshold"],
                                 params["feather"])
        stats, raw = _mask_stats(alpha, width, height)
        mask_sha256 = hashlib.sha256(json.dumps(
            {"width": width, "height": height, "mask_alpha": mask},
            separators=(",", ":"), sort_keys=True).encode()).hexdigest()
        warnings = []
        if params["feather"] == 0.0:
            warnings.append("hard_edge_no_feather")
        if raw["partial_fraction"] > 0.35:
            warnings.append("high_partial_fraction_edge_quality")
        if raw["subject_fraction"] < 0.05:
            warnings.append("subject_very_small")
        if raw["subject_fraction"] > 0.9:
            warnings.append("subject_fills_frame_background_barely_removed")
        if frame_end > frame_start:
            warnings.append("temporal_coherence_unverified")
        if model["attribution_required"]:
            warnings.append("model_attribution_must_be_shown")
        identity = {
            "asset_id": asset_id, "frame_start": frame_start,
            "frame_end": frame_end, "subject_kind": subject_kind,
            "consent_confirmed": consent, "model": model,
            "params": params,
        }
        with self._lock:
            if len(self._previews) >= MAX_PENDING_PREVIEWS:
                _refuse("too_many_previews",
                        f"{MAX_PENDING_PREVIEWS} aperçus en attente: "
                        "appliquer ou abandonner avant d'en créer")
            self._counter += 1
            preview_id = f"brp-{self._counter:04d}-{mask_sha256[:12]}"
            self._previews[preview_id] = {
                "identity": identity, "stats": stats, "raw": raw,
                "mask_sha256": mask_sha256,
                "width": width, "height": height,
            }
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "asset_id": asset_id,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "subject_kind": subject_kind,
            "model": model,
            "params": params,
            "mask": {"width": width, "height": height,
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
                        "alpha doit être vu avant application")
            # Dès la revue déclarée, l'aperçu est consommé, que la
            # suite réussisse ou soit refusée (dérive, gates).
            del self._previews[preview_id]
        asset_id, frame_start, frame_end = _check_asset_and_frames(request)
        subject_kind, consent = _check_subject(request)
        model = validate_model(request["model"])   # licence re-jugée
        params = validate_params(request["params"])
        identity = {
            "asset_id": asset_id, "frame_start": frame_start,
            "frame_end": frame_end, "subject_kind": subject_kind,
            "consent_confirmed": consent, "model": model,
            "params": params,
        }
        if identity != record["identity"]:
            _refuse("preview_drift",
                    "identité différente de l'aperçu revu (asset, "
                    "frames, sujet, modèle/licence ou paramètres): "
                    "nouvel aperçu obligatoire")
        raw = record["raw"]
        if raw["subject_fraction"] < APPLY_MIN_SUBJECT_FRACTION:
            _refuse("subject_lost",
                    "sujet < 1 % du cadre après seuil: détourage "
                    "refusé, le sujet serait perdu")
        # Masque mou jugé avant « fond non supprimé » : un masque
        # 100 % partiel est aussi 100 % sujet, mais le diagnostic
        # utile est le raffinement, pas le seuil.
        if raw["partial_fraction"] > APPLY_MAX_PARTIAL_FRACTION:
            _refuse("mask_too_soft",
                    "masque > 80 % partiel: détourage mou "
                    "inexploitable, raffinement requis")
        if raw["subject_fraction"] > APPLY_MAX_SUBJECT_FRACTION \
                or raw["transparent_fraction"] \
                < APPLY_MIN_TRANSPARENT_FRACTION:
            _refuse("background_not_removed",
                    "fond < 1 % transparent après seuil: rien n'est "
                    "supprimé, application refusée")
        return {
            "schema": PLAN_SCHEMA,
            "status": "apply_plan_ready",
            "preview_id": preview_id,
            "asset_id": asset_id,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "subject_kind": subject_kind,
            "model": model,
            "params": params,
            "mask": {"width": record["width"], "height": record["height"],
                     "mask_sha256": record["mask_sha256"]},
            "stats": record["stats"],
            "model_executed": False,
            "render_executed": False,
            "human_approval_required": True,
            "next_steps": [
                "approbation humaine du plan",
                "moteur de matting en processus séparé local, poids "
                "confrontés au SHA-256 épinglé et licence revérifiée",
                "QA alpha sur clip réel (bords, cheveux, temporel) "
                "avant toute exposition MCP",
            ],
        }
