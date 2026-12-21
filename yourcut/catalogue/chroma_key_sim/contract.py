"""Contrat simulé « chroma key pour IA » — logique pure, aucun rendu.

But : définir ce qu'une IA doit fournir et prouver AVANT qu'un moteur
séparé (FFmpeg/Craft, hors périmètre) applique un chroma key. Ce module
ne rend rien, ne lit aucun média, n'expose aucun outil MCP.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` valide des paramètres bornés (aucun
   défaut implicite), calcule des statistiques d'alpha/spill sur un
   échantillon synthétique plafonné et enregistre l'aperçu.
2. ``build_apply_plan(request)`` exige l'identifiant de cet aperçu,
   ``preview_reviewed is True`` et des paramètres/source strictement
   identiques à ceux prévisualisés. L'aperçu est à usage unique :
   toute tentative d'application après revue le consomme, réussie ou
   refusée (dérive de paramètres, gate de sécurité). Sans aperçu
   enregistré, l'application est refusée — fail-closed.

Le résultat d'une application réussie est un *plan* seulement
(``render_executed: False``, approbation humaine encore requise),
jamais un rendu.

Modèle de référence simplifié (pas un keyer broadcast) : distance RGB
normalisée ``d = sqrt(sum((c-k)^2)/3)`` dans l'espace encodé déclaré,
alpha 0 si ``d <= tolerance``, 1 si ``d >= tolerance + feather``,
smoothstep entre les deux (``feather = 0`` = bord binaire). Le spill
est l'excès du canal dominant de la couleur clé sur les autres canaux,
compté sur les pixels non totalement transparents ; la correction
despill estimée vaut ``spill * excès`` sur le canal dominant.
Voir docs/catalogue/chroma-key-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.chroma-key/1"
PREVIEW_SCHEMA = "yourcut.chroma-key-preview/1"
PLAN_SCHEMA = "yourcut.chroma-key-plan/1"

MAX_WIDTH = 256
MAX_HEIGHT = 256
MAX_PIXELS = 16384
MAX_PENDING_PREVIEWS = 64
MAX_FRAME = 10_000_000
MAX_FRAME_SPAN = 1_000_000

# Bornes des paramètres (toutes obligatoires, aucun défaut).
TOLERANCE_MAX = 0.6          # tolerance dans (0, 0.6]
FEATHER_MAX = 0.4            # feather dans [0, 0.4]
TOLERANCE_PLUS_FEATHER_MAX = 0.8
KEY_MIN_SPREAD = 0.25        # max-min de la couleur clé (pas de gris)
KEY_MIN_MAX = 0.3            # canal dominant minimal (pas de noir)
SPILL_EXCESS_THRESHOLD = 0.05

# Gates d'application, jugés sur les statistiques de l'aperçu.
APPLY_MAX_TRANSPARENT_FRACTION = 0.95
APPLY_MIN_MEAN_ALPHA = 0.05

COLOR_SPACES = ("srgb", "rec709")
DESPILL_MODES = ("off", "key_channel", "balanced")
CHANNEL_NAMES = ("r", "g", "b")

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PREVIEW_KEYS = {"schema", "asset_id", "frame_start", "frame_end",
                 "color_space", "params", "width", "height", "pixels"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "frame_start", "frame_end", "color_space", "params"}
_PARAM_KEYS = {"key_color", "tolerance", "feather", "spill", "despill"}


class ChromaKeyContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise ChromaKeyContractError(code, message)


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
                f"{what}: clés obligatoires manquantes {sorted(missing)}")


def validate_params(params):
    """Valide et normalise les paramètres bornés, ou refuse en bloc.

    Aucun défaut : les cinq paramètres sont obligatoires. ``spill`` est
    la force de suppression [0, 1] ; ``despill`` le mode fermé
    (off/key_channel/balanced). Incohérence spill/mode = refus, jamais
    de correction silencieuse.
    """
    _check_closed_keys(params, _PARAM_KEYS, "params")

    raw_key = params["key_color"]
    if not isinstance(raw_key, (list, tuple)) or len(raw_key) != 3:
        _refuse("key_color_invalid", "key_color: triplet RGB attendu")
    key = []
    for channel in raw_key:
        value = _finite_number(channel, "key_color_invalid", "key_color")
        if not 0.0 <= value <= 1.0:
            _refuse("key_color_invalid", "key_color: canal hors [0, 1]")
        key.append(_round(value))
    spread = max(key) - min(key)
    if spread < KEY_MIN_SPREAD or max(key) < KEY_MIN_MAX:
        _refuse("key_color_not_chromatic",
                f"key_color trop neutre/sombre (spread={spread:.3f}, "
                f"max={max(key):.3f}) : un chroma key exige une couleur "
                "franchement chromatique")

    tolerance = _round(_finite_number(params["tolerance"],
                                      "tolerance_invalid", "tolerance"))
    if not 0.0 < tolerance <= TOLERANCE_MAX:
        _refuse("tolerance_invalid",
                f"tolerance hors (0, {TOLERANCE_MAX}]")
    feather = _round(_finite_number(params["feather"],
                                    "feather_invalid", "feather"))
    if not 0.0 <= feather <= FEATHER_MAX:
        _refuse("feather_invalid", f"feather hors [0, {FEATHER_MAX}]")
    if tolerance + feather > TOLERANCE_PLUS_FEATHER_MAX:
        _refuse("tolerance_feather_too_wide",
                f"tolerance+feather > {TOLERANCE_PLUS_FEATHER_MAX} : "
                "la transition mangerait presque tout le sujet")
    spill = _round(_finite_number(params["spill"], "spill_invalid",
                                  "spill"))
    if not 0.0 <= spill <= 1.0:
        _refuse("spill_invalid", "spill hors [0, 1]")

    despill = params["despill"]
    if not isinstance(despill, str) or despill not in DESPILL_MODES:
        _refuse("despill_invalid",
                f"despill doit être dans {DESPILL_MODES}")
    if despill == "off" and spill != 0.0:
        _refuse("spill_despill_inconsistent",
                "spill > 0 avec despill=off : incohérent, refusé")
    if despill != "off" and spill == 0.0:
        _refuse("spill_despill_inconsistent",
                "despill actif avec spill=0 : sans effet, refusé")

    ordered = sorted(key, reverse=True)
    dominant_tie = ordered[0] - ordered[1] <= 1e-9
    if despill == "key_channel" and dominant_tie:
        _refuse("despill_channel_ambiguous",
                "despill=key_channel mais deux canaux dominants à "
                "égalité : canal ambigu, utiliser balanced ou une "
                "autre couleur clé")

    return {"key_color": key, "tolerance": tolerance,
            "feather": feather, "spill": spill, "despill": despill}


def _dominant_channel(key):
    return max(range(3), key=lambda i: key[i])


def _validate_source(request):
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("asset_id_invalid",
                "asset_id: identifiant borné attendu (aucun chemin/URL)")
    start, end = request["frame_start"], request["frame_end"]
    for name, frame in (("frame_start", start), ("frame_end", end)):
        if isinstance(frame, bool) or not isinstance(frame, int) \
                or not 0 <= frame <= MAX_FRAME:
            _refuse("frame_range_invalid",
                    f"{name}: entier dans [0, {MAX_FRAME}]")
    if end < start or end - start > MAX_FRAME_SPAN:
        _refuse("frame_range_invalid",
                f"plage de frames invalide ou > {MAX_FRAME_SPAN}")
    space = request["color_space"]
    if not isinstance(space, str) or space not in COLOR_SPACES:
        _refuse("unknown_color_space",
                f"color_space doit être dans {COLOR_SPACES} "
                "(déclaré obligatoire, aucun défaut)")
    return {"asset_id": asset_id, "frame_start": start,
            "frame_end": end, "color_space": space}


def _validate_pixels(request):
    width, height = request["width"], request["height"]
    for name, dim, cap in (("width", width, MAX_WIDTH),
                           ("height", height, MAX_HEIGHT)):
        if isinstance(dim, bool) or not isinstance(dim, int) \
                or not 1 <= dim <= cap:
            _refuse("dimensions_invalid", f"{name}: entier dans [1, {cap}]")
    if width * height > MAX_PIXELS:
        _refuse("too_many_pixels", f"{width}x{height} > {MAX_PIXELS} pixels")
    pixels = request["pixels"]
    if not isinstance(pixels, (list, tuple)) \
            or len(pixels) != width * height:
        _refuse("pixels_invalid",
                f"pixels: exactement {width * height} triplets attendus")
    clean = []
    for i, pixel in enumerate(pixels):
        if not isinstance(pixel, (list, tuple)) or len(pixel) != 3:
            _refuse("pixels_invalid", f"pixel {i}: triplet RGB attendu")
        rgb = []
        for channel in pixel:
            value = _finite_number(channel, "pixels_invalid", f"pixel {i}")
            if not 0.0 <= value <= 1.0:
                _refuse("pixels_invalid",
                        f"pixel {i}: canal hors [0, 1] (échantillon "
                        "normalisé attendu, HDR refusé ici)")
            rgb.append(value)
        clean.append(tuple(rgb))
    return width, height, clean


def _alpha(distance, tolerance, feather):
    if distance <= tolerance:
        return 0.0
    if feather == 0.0 or distance >= tolerance + feather:
        return 1.0
    t = (distance - tolerance) / feather
    return t * t * (3.0 - 2.0 * t)  # smoothstep


def _preview_stats(params, pixels):
    key = params["key_color"]
    dom = _dominant_channel(key)
    others = [i for i in range(3) if i != dom]
    n = len(pixels)
    transparent = partial = opaque = 0
    alpha_sum = 0.0
    spill_affected = 0
    correction_sum = 0.0
    max_excess = 0.0
    for pixel in pixels:
        distance = math.sqrt(sum((pixel[i] - key[i]) ** 2
                                 for i in range(3)) / 3.0)
        alpha = _alpha(distance, params["tolerance"], params["feather"])
        alpha_sum += alpha
        if alpha == 0.0:
            transparent += 1
            continue  # le spill du fond transparent ne compte pas
        if alpha == 1.0:
            opaque += 1
        else:
            partial += 1
        excess = max(0.0, pixel[dom] - max(pixel[i] for i in others))
        max_excess = max(max_excess, excess)
        if excess > SPILL_EXCESS_THRESHOLD:
            spill_affected += 1
            if params["despill"] != "off":
                # Estimation prototype : réduction du canal dominant.
                # "balanced" répartirait aussi sur les autres canaux
                # côté moteur ; ici seule la réduction est chiffrée.
                correction_sum += params["spill"] * excess
    stats = {
        "pixel_count": n,
        "transparent_fraction": _round(transparent / n),
        "partial_fraction": _round(partial / n),
        "opaque_fraction": _round(opaque / n),
        "mean_alpha": _round(alpha_sum / n),
        "spill_affected_fraction": _round(spill_affected / n),
        "mean_despill_correction": _round(correction_sum / n),
        "max_spill_excess": _round(max_excess),
        "dominant_channel": CHANNEL_NAMES[dom],
    }
    warnings = []
    if params["feather"] == 0.0:
        warnings.append("hard_edge_no_feather")
    if stats["transparent_fraction"] > 0.8:
        warnings.append("high_transparent_fraction")
    if 0.0 < stats["transparent_fraction"] < 0.05:
        warnings.append("low_transparent_fraction")
    if stats["partial_fraction"] > 0.25:
        warnings.append("high_partial_edge_fraction")
    if stats["spill_affected_fraction"] > 0.25:
        warnings.append("high_spill_fraction")
    if params["despill"] == "off" \
            and stats["spill_affected_fraction"] > 0.05:
        warnings.append("spill_present_despill_off")
    raw = {"transparent_fraction": transparent / n,
           "partial_fraction": partial / n,
           "mean_alpha": alpha_sum / n}
    return stats, warnings, raw


class ChromaKeyContract:
    """Registre d'aperçus en mémoire : l'aperçu est obligatoire.

    Un aperçu ne vaut que dans l'instance qui l'a créé, pour la source
    et les paramètres exacts prévisualisés, et une seule fois. Ce n'est
    ni une approbation humaine ni un jeton de sécurité : c'est la
    preuve, dans ce prototype, que l'étape d'aperçu a eu lieu avant le
    plan d'application.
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
        _check_closed_keys(request, _PREVIEW_KEYS, "demande d'aperçu")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        width, height, pixels = _validate_pixels(request)
        if len(self._previews) >= MAX_PENDING_PREVIEWS:
            _refuse("preview_store_full",
                    f"{MAX_PENDING_PREVIEWS} aperçus en attente : "
                    "appliquer ou abandonner avant d'en créer d'autres "
                    "(aucune éviction silencieuse)")
        stats, warnings, raw = _preview_stats(params, pixels)
        digest = hashlib.sha256(json.dumps(
            {"source": source, "params": params, "width": width,
             "height": height,
             "pixels": [[_round(c) for c in p] for p in pixels]},
            sort_keys=True).encode()).hexdigest()
        self._counter += 1
        preview_id = f"ckp-{self._counter:04d}-{digest[:16]}"
        record = {"source": source, "params": params, "stats": stats,
                  "warnings": warnings, "digest": digest, "raw": raw}
        self._previews[preview_id] = record
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "source": dict(source),
            "params": {**params, "key_color": list(params["key_color"])},
            "stats": dict(stats),
            "warnings": list(warnings),
            "render_executed": False,
            "apply_requires": ["preview_id", "preview_reviewed=true",
                               "source et params identiques à l'aperçu"],
        }

    def build_apply_plan(self, request):
        with self._lock:
            return self._build_apply_plan(request)

    def _build_apply_plan(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande d'application: objet attendu")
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
        # À partir d'ici, la tentative consomme l'aperçu, même refusée :
        # pas de sondage répété contre le même aperçu.
        del self._previews[preview_id]
        _check_closed_keys(request, _APPLY_KEYS, "demande d'application")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        if source != record["source"] or params != record["params"]:
            _refuse("preview_mismatch",
                    "source/params différents de l'aperçu : refaire un "
                    "aperçu avec les valeurs finales")
        stats = record["stats"]
        raw = record["raw"]  # gates sur valeurs brutes, pas arrondies
        if raw["transparent_fraction"] == 0.0 \
                and raw["partial_fraction"] == 0.0:
            _refuse("apply_no_effect",
                    "l'aperçu ne retire aucun pixel : couleur clé ou "
                    "tolérance à revoir, plan refusé")
        if raw["transparent_fraction"] > APPLY_MAX_TRANSPARENT_FRACTION \
                or raw["mean_alpha"] < APPLY_MIN_MEAN_ALPHA:
            _refuse("apply_key_eats_frame",
                    "l'aperçu rend presque tout transparent : le sujet "
                    "serait mangé, plan refusé")
        return {
            "schema": PLAN_SCHEMA,
            "status": "plan_only_no_render",
            "preview_id": preview_id,
            "source": dict(record["source"]),
            "params": {**record["params"],
                       "key_color": list(record["params"]["key_color"])},
            "preview_stats": dict(stats),
            "preview_warnings": list(record["warnings"]),
            "render_executed": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "steps": ["human_approval", "separate_engine_chroma_key",
                      "qa_before_after_capture"],
        }
