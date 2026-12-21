"""Contrat simulé « colorisation IA » — logique pure, aucun modèle.

But : définir ce qu'une IA doit fournir et prouver AVANT qu'un moteur
de colorisation en processus séparé (hors périmètre, ligne 648 de la
matrice 1320, statut ``moteur_separe``) colorise une vidéo noir et
blanc. Ce module n'exécute aucun modèle, ne télécharge aucun poids,
ne lit aucun média, n'expose aucun outil MCP. L'échantillon d'aperçu
est synthétique, fourni par l'appelant et plafonné en taille : pour
chaque pixel, ``[luma, chroma_u, chroma_v]`` où la luma vient de la
source N&B et la chroma est la *prédiction déclarée* du futur moteur.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` valide, sans aucun défaut implicite :
   - la licence du modèle (allowlist SPDX permissive, licence
     vérifiée, sortie commerciale autorisée, poids épinglés par
     SHA-256, jamais embarqués dans le dépôt, exécution en processus
     séparé local uniquement — cloud refusé) ;
   - la source : N&B confirmé, saturation moyenne mesurée déclarée,
     droits sur la source confirmés, et reconnaissance explicite que
     les couleurs produites sont une interprétation, pas une vérité
     historique ;
   - des paramètres bornés (force, saturation, température, époque
     indicative, espace de sortie), luma préservée et étiquette
     « colorisé par IA » obligatoires ;
   - un échantillon borné, dont il calcule les statistiques de
     sortie (saturation moyenne, écrêtage chroma, hors-gamut RGB,
     luma préservée, noirs/blancs bouchés).
2. ``build_apply_plan(request)`` exige l'identifiant de cet aperçu,
   ``preview_reviewed is True`` et une identité strictement identique
   (asset, frames, source, modèle+licence, paramètres). L'aperçu est
   à usage unique : toute tentative d'application après revue le
   consomme, réussie ou refusée. Sans aperçu enregistré, refus —
   fail-closed.

Gates d'application, jugés sur les statistiques brutes de l'aperçu :
source déjà en couleur refusée (coloriser détruirait l'original),
sortie encore grise refusée (rien n'est fait), écrêtage/hors-gamut
excessif refusé, saturation criarde refusée, source presque
entièrement bouchée refusée. Le résultat est un *plan* seulement
(``model_executed: False``, ``render_executed: False``, approbation
humaine encore requise), jamais un rendu.

Modèle de référence simplifié, appliqué à la chroma déclarée :
``u' = clip(u * strength * saturation - temperature * 0.05)``,
``v' = clip(v * strength * saturation + temperature * 0.10)``,
clip dans [-0.5, 0.5], luma inchangée par construction. Le
hors-gamut est estimé par conversion YCbCr -> RGB BT.709
(R = Y + 1.5748*Cr, G = Y - 0.1873*Cb - 0.4681*Cr,
B = Y + 1.8556*Cb). Ce n'est ni une colorisation (aucune sémantique,
aucune cohérence temporelle) ni une preuve sur clip réel.
Voir docs/catalogue/colorize-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.colorize/1"
PREVIEW_SCHEMA = "yourcut.colorize-preview/1"
PLAN_SCHEMA = "yourcut.colorize-plan/1"

MAX_WIDTH = 256
MAX_HEIGHT = 256
MAX_PIXELS = 16384
MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000
MAX_ATTRIBUTION_CHARS = 200

# Bornes des paramètres (tous obligatoires, aucun défaut).
STRENGTH_MIN = 0.1           # strength dans [0.1, 1.0]
STRENGTH_MAX = 1.0
SATURATION_MAX = 1.5         # saturation dans [0, 1.5]
TEMPERATURE_MAX = 0.2        # temperature dans [-0.2, 0.2]
CHROMA_MAX = 0.5             # chroma_u/v déclarés dans [-0.5, 0.5]
SOURCE_SATURATION_MAX = 1.0  # saturation source déclarée dans [0, 1]

# Gates d'application, jugés sur les statistiques brutes de l'aperçu.
APPLY_MAX_SOURCE_SATURATION = 0.05   # déjà en couleur au-delà
APPLY_MIN_MEAN_CHROMA = 0.01         # sortie encore grise en deçà
APPLY_MAX_MEAN_CHROMA = 0.45         # saturation criarde au-delà
APPLY_MAX_CLIPPED_FRACTION = 0.2     # chroma écrêtée excessive
APPLY_MAX_OUT_OF_GAMUT_FRACTION = 0.2
APPLY_MAX_CRUSHED_FRACTION = 0.9     # noirs+blancs bouchés

# Licences de modèle admises : permissives uniquement. GPL/AGPL,
# non-commercial (fréquent chez les modèles de colorisation de
# recherche), propriétaire et inconnu sont refusés (fail-closed) :
# un moteur copyleft devrait vivre en processus séparé audité, ce que
# ce prototype ne prouve pas ; la monétisation des vidéos YourCut
# exige en outre une sortie commerciale explicitement autorisée.
ALLOWED_MODEL_LICENCES = ("Apache-2.0", "MIT", "BSD-2-Clause",
                          "BSD-3-Clause", "ISC", "CC0-1.0")
EXECUTION_MODES = ("separate_process_local",)  # cloud refusé ici
ERA_HINTS = ("unknown", "pre_1920", "1920s_1940s", "1950s_1970s",
             "modern")
OUTPUT_COLORSPACES = ("rec709", "srgb")

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "source_grayscale_confirmed", "source_mean_saturation",
                 "source_rights_confirmed",
                 "interpretation_acknowledged", "model", "params",
                 "width", "height", "pixels"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end",
               "source_grayscale_confirmed", "source_mean_saturation",
               "source_rights_confirmed",
               "interpretation_acknowledged", "model", "params"}
_MODEL_KEYS = {"model_id", "model_version", "weights_sha256",
               "licence_spdx", "licence_verified",
               "commercial_output_allowed", "attribution_required",
               "attribution_text", "weights_bundled", "execution_mode"}
_PARAM_KEYS = {"strength", "saturation", "temperature",
               "preserve_luma", "disclosure_label", "era_hint",
               "output_colorspace"}


class ColorizeContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ColorizeContractError(code, message)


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


def _check_source(req):
    """Déclarations source, toutes obligatoires et fail-closed.

    La saturation source est une mesure *déclarée* par l'appelant :
    ce prototype ne lit aucun média, il ne peut pas la vérifier.
    Elle est épinglée dans l'identité de l'aperçu pour qu'elle ne
    puisse pas dériver entre aperçu et application.
    """
    if req["source_grayscale_confirmed"] is not True:
        _refuse("source_not_grayscale",
                "source_grayscale_confirmed doit valoir true: ce "
                "contrat colorise du noir et blanc, rien d'autre")
    saturation = _round(_finite_number(
        req["source_mean_saturation"], "source_invalid",
        "source_mean_saturation"))
    if not 0.0 <= saturation <= SOURCE_SATURATION_MAX:
        _refuse("source_out_of_bounds",
                f"source_mean_saturation hors [0, {SOURCE_SATURATION_MAX}]")
    if req["source_rights_confirmed"] is not True:
        _refuse("source_rights_unconfirmed",
                "source_rights_confirmed doit valoir true: droits "
                "sur l'archive source à confirmer avant colorisation")
    if req["interpretation_acknowledged"] is not True:
        _refuse("interpretation_not_acknowledged",
                "interpretation_acknowledged doit valoir true: les "
                "couleurs produites sont une interprétation du "
                "modèle, pas les couleurs historiques réelles")
    return saturation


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
    strength = _round(_finite_number(params["strength"],
                                     "params_invalid", "strength"))
    if not STRENGTH_MIN <= strength <= STRENGTH_MAX:
        _refuse("params_out_of_bounds",
                f"strength hors [{STRENGTH_MIN}, {STRENGTH_MAX}]")
    saturation = _round(_finite_number(params["saturation"],
                                       "params_invalid", "saturation"))
    if not 0.0 <= saturation <= SATURATION_MAX:
        _refuse("params_out_of_bounds",
                f"saturation hors [0, {SATURATION_MAX}]")
    temperature = _round(_finite_number(params["temperature"],
                                        "params_invalid", "temperature"))
    if not -TEMPERATURE_MAX <= temperature <= TEMPERATURE_MAX:
        _refuse("params_out_of_bounds",
                f"temperature hors [-{TEMPERATURE_MAX}, {TEMPERATURE_MAX}]")
    if params["preserve_luma"] is not True:
        _refuse("luma_not_preserved",
                "preserve_luma doit valoir true: la colorisation "
                "ajoute de la chroma, elle ne réécrit pas la luma "
                "de l'original")
    if params["disclosure_label"] is not True:
        _refuse("disclosure_required",
                "disclosure_label doit valoir true: la sortie doit "
                "être étiquetée « colorisé par IA », jamais présentée "
                "comme les couleurs d'origine")
    if params["era_hint"] not in ERA_HINTS:
        _refuse("params_invalid",
                f"era_hint: un de {list(ERA_HINTS)} attendu")
    if params["output_colorspace"] not in OUTPUT_COLORSPACES:
        _refuse("params_invalid",
                f"output_colorspace: un de {list(OUTPUT_COLORSPACES)} "
                "attendu")
    return {"strength": strength, "saturation": saturation,
            "temperature": temperature, "preserve_luma": True,
            "disclosure_label": True, "era_hint": params["era_hint"],
            "output_colorspace": params["output_colorspace"]}


def _check_pixels(req):
    width, height = req["width"], req["height"]
    for name, value, cap in (("width", width, MAX_WIDTH),
                             ("height", height, MAX_HEIGHT)):
        if isinstance(value, bool) or not isinstance(value, int) \
                or not 1 <= value <= cap:
            _refuse("pixels_invalid", f"{name}: entier dans [1, {cap}]")
    if width * height > MAX_PIXELS:
        _refuse("pixels_too_large",
                f"échantillon {width}x{height} > {MAX_PIXELS} pixels")
    pixels = req["pixels"]
    if not isinstance(pixels, (list, tuple)):
        _refuse("pixels_invalid", "pixels: liste de [luma, u, v] attendue")
    if len(pixels) != width * height:
        _refuse("pixels_invalid",
                f"pixels: {len(pixels)} valeurs pour "
                f"{width}x{height}={width * height} pixels")
    values = []
    for index, raw in enumerate(pixels):
        if not isinstance(raw, (list, tuple)) or len(raw) != 3:
            _refuse("pixels_invalid",
                    f"pixels[{index}]: triplet [luma, u, v] attendu")
        luma = _round(_finite_number(raw[0], "pixels_invalid",
                                     f"pixels[{index}][0]"))
        if not 0.0 <= luma <= 1.0:
            _refuse("pixels_out_of_bounds",
                    f"pixels[{index}] luma={luma} hors [0, 1]")
        chroma = []
        for axis in (1, 2):
            component = _round(_finite_number(
                raw[axis], "pixels_invalid", f"pixels[{index}][{axis}]"))
            if not -CHROMA_MAX <= component <= CHROMA_MAX:
                _refuse("pixels_out_of_bounds",
                        f"pixels[{index}] chroma={component} hors "
                        f"[-{CHROMA_MAX}, {CHROMA_MAX}]")
            chroma.append(component)
        values.append([luma, chroma[0], chroma[1]])
    return width, height, values


def _colorize_sample(pixels, params):
    """Transforme la chroma déclarée ; retourne (sortie, stats brutes).

    Luma inchangée par construction : ``max_luma_error`` vaut donc
    0.0 ici par définition, ce n'est pas une mesure. Le moteur réel
    devra mesurer l'erreur de luma sur clip réel (QA du plan).
    """
    gain = params["strength"] * params["saturation"]
    temperature = params["temperature"]
    count = len(pixels)
    clipped = 0
    out_of_gamut = 0
    crushed = 0
    chroma_magnitudes = []
    for luma, u, v in pixels:
        raw_u = u * gain - temperature * 0.05
        raw_v = v * gain + temperature * 0.10
        out_u = min(CHROMA_MAX, max(-CHROMA_MAX, raw_u))
        out_v = min(CHROMA_MAX, max(-CHROMA_MAX, raw_v))
        if out_u != raw_u or out_v != raw_v:
            clipped += 1
        # Estimation hors-gamut RGB (BT.709), avant tout écrêtage RGB.
        red = luma + 1.5748 * out_v
        green = luma - 0.1873 * out_u - 0.4681 * out_v
        blue = luma + 1.8556 * out_u
        if min(red, green, blue) < 0.0 or max(red, green, blue) > 1.0:
            out_of_gamut += 1
        if luma <= 0.01 or luma >= 0.99:
            crushed += 1
        chroma_magnitudes.append(math.hypot(out_u, out_v))
    raw = {
        "mean_chroma": sum(chroma_magnitudes) / count,
        "max_chroma": max(chroma_magnitudes),
        "clipped_fraction": clipped / count,
        "out_of_gamut_fraction": out_of_gamut / count,
        "crushed_fraction": crushed / count,
        "mean_luma": sum(p[0] for p in pixels) / count,
        "max_luma_error": 0.0,  # par construction, voir docstring
    }
    stats = {key: _round(value) for key, value in raw.items()}
    stats["pixel_count"] = count
    return stats, raw


class ColorizeContract:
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
        source_saturation = _check_source(request)
        model = validate_model(request["model"])
        params = validate_params(request["params"])
        width, height, pixels = _check_pixels(request)
        stats, raw = _colorize_sample(pixels, params)
        sample_sha256 = hashlib.sha256(json.dumps(
            {"width": width, "height": height, "pixels": pixels},
            separators=(",", ":"), sort_keys=True).encode()).hexdigest()
        warnings = []
        if source_saturation > APPLY_MAX_SOURCE_SATURATION:
            warnings.append("source_already_color_will_be_refused")
        if raw["mean_chroma"] < APPLY_MIN_MEAN_CHROMA:
            warnings.append("output_still_gray_will_be_refused")
        if raw["mean_chroma"] > 0.3:
            warnings.append("high_mean_chroma_check_garishness")
        if raw["out_of_gamut_fraction"] > 0.05:
            warnings.append("out_of_gamut_pixels_present")
        if raw["crushed_fraction"] > 0.5:
            warnings.append("source_mostly_crushed_detail_lost")
        if params["era_hint"] == "unknown":
            warnings.append("era_unknown_palette_unconstrained")
        if frame_end > frame_start:
            warnings.append("temporal_coherence_unverified")
        warnings.append("colors_are_interpretation_not_history")
        if model["attribution_required"]:
            warnings.append("model_attribution_must_be_shown")
        identity = {
            "asset_id": asset_id, "frame_start": frame_start,
            "frame_end": frame_end,
            "source_grayscale_confirmed": True,
            "source_mean_saturation": source_saturation,
            "source_rights_confirmed": True,
            "interpretation_acknowledged": True,
            "model": model, "params": params,
        }
        with self._lock:
            if len(self._previews) >= MAX_PENDING_PREVIEWS:
                _refuse("too_many_previews",
                        f"{MAX_PENDING_PREVIEWS} aperçus en attente: "
                        "appliquer ou abandonner avant d'en créer")
            self._counter += 1
            preview_id = f"czp-{self._counter:04d}-{sample_sha256[:12]}"
            self._previews[preview_id] = {
                "identity": identity, "stats": stats, "raw": raw,
                "sample_sha256": sample_sha256,
                "width": width, "height": height,
            }
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "asset_id": asset_id,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "source_mean_saturation": source_saturation,
            "model": model,
            "params": params,
            "sample": {"width": width, "height": height,
                       "sample_sha256": sample_sha256},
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
                        "colorisé doit être vu avant application")
            # Dès la revue déclarée, l'aperçu est consommé, que la
            # suite réussisse ou soit refusée (dérive, gates).
            del self._previews[preview_id]
        asset_id, frame_start, frame_end = _check_asset_and_frames(request)
        source_saturation = _check_source(request)
        model = validate_model(request["model"])   # licence re-jugée
        params = validate_params(request["params"])
        identity = {
            "asset_id": asset_id, "frame_start": frame_start,
            "frame_end": frame_end,
            "source_grayscale_confirmed": True,
            "source_mean_saturation": source_saturation,
            "source_rights_confirmed": True,
            "interpretation_acknowledged": True,
            "model": model, "params": params,
        }
        if identity != record["identity"]:
            _refuse("preview_drift",
                    "identité différente de l'aperçu revu (asset, "
                    "frames, source, modèle/licence ou paramètres): "
                    "nouvel aperçu obligatoire")
        if source_saturation > APPLY_MAX_SOURCE_SATURATION:
            _refuse("source_already_color",
                    "saturation source > 0.05: la source est déjà en "
                    "couleur, coloriser détruirait l'original")
        raw = record["raw"]
        if raw["mean_chroma"] < APPLY_MIN_MEAN_CHROMA:
            _refuse("output_still_gray",
                    "chroma moyenne < 0.01: la sortie reste grise, "
                    "rien n'est colorisé, application refusée")
        if raw["mean_chroma"] > APPLY_MAX_MEAN_CHROMA:
            _refuse("output_garish",
                    "chroma moyenne > 0.45: saturation criarde, "
                    "réduire strength/saturation et refaire un aperçu")
        if raw["crushed_fraction"] > APPLY_MAX_CRUSHED_FRACTION:
            _refuse("source_crushed",
                    "noirs/blancs bouchés > 90 %: il ne reste presque "
                    "aucun détail à coloriser")
        if raw["clipped_fraction"] > APPLY_MAX_CLIPPED_FRACTION:
            _refuse("chroma_clipped",
                    "chroma écrêtée > 20 % des pixels: paramètres "
                    "trop forts pour la prédiction déclarée")
        if raw["out_of_gamut_fraction"] > APPLY_MAX_OUT_OF_GAMUT_FRACTION:
            _refuse("out_of_gamut",
                    "hors-gamut RGB > 20 % des pixels: la sortie "
                    "serait écrêtée à l'export, aperçu à refaire")
        return {
            "schema": PLAN_SCHEMA,
            "status": "apply_plan_ready",
            "preview_id": preview_id,
            "asset_id": asset_id,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "source_mean_saturation": source_saturation,
            "model": model,
            "params": params,
            "sample": {"width": record["width"],
                       "height": record["height"],
                       "sample_sha256": record["sample_sha256"]},
            "stats": record["stats"],
            "disclosure_label_required": True,
            "model_executed": False,
            "render_executed": False,
            "human_approval_required": True,
            "next_steps": [
                "approbation humaine du plan",
                "moteur de colorisation en processus séparé local, "
                "poids confrontés au SHA-256 épinglé et licence "
                "revérifiée",
                "QA sur clip réel (luma préservée mesurée, "
                "cohérence temporelle, étiquette « colorisé par "
                "IA » visible) avant toute exposition MCP",
            ],
        }
