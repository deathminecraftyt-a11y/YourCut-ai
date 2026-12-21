"""Contrat simulé « upscale vidéo IA » — logique pure.

But : définir ce qu'une IA propose pour agrandir une vidéo
(matrice 645, ``yourcut.ai.video_upscale``, moteur séparé), et ce
qui doit être refusé, AVANT tout branchement d'un modèle de
super-résolution. Le redimensionnement classique non-IA existe déjà
côté Craft (``ec.distort.upscale``) ; aucun modèle SR n'est prouvé
ici. Aucune image n'est lue, aucun modèle n'est chargé ni exécuté,
aucun rendu n'a lieu : dimensions, cadence, provenance et licences
sont des déclarations d'entrée validées, pas des mesures ni des
vérifications juridiques.

Géométrie exacte :

- un seul facteur uniforme rationnel exact ``factor`` (pas de
  facteur par axe : pas d'anamorphose déguisée en upscale) ;
- dimensions de sortie ``width * factor`` et ``height * factor``
  qui doivent tomber **exactement** sur des entiers. Sinon refus
  (``output_dims_not_integer``) : jamais d'arrondi, de recadrage ou
  de bourrage silencieux pour « faire rentrer » un facteur ;
- multiplication de pixels ``factor**2`` émise en rationnel exact
  (un facteur 2 crée 4x les pixels, dont 3/4 synthétisés ou
  interpolés : le contrat le dit, il ne promet aucun détail réel).

Licence du modèle (méthode ``ai_model`` uniquement) :

- déclaration obligatoire et séparée de la licence du **code** et
  de celle des **poids** : ce sont deux maillons distincts, un
  code Apache-2.0 ne blanchit pas des poids non commerciaux ;
- identifiants SPDX dans une table fermée du contrat. Licence
  inconnue, ``LicenseRef-*`` ou nom libre = refus
  (``unknown_licence``), jamais « probablement libre » ;
- licence non commerciale (CC-BY-NC*) + usage déclaré
  ``commercial`` = refus (``licence_forbids_commercial_use``) ;
  en usage ``personal`` elle rend le verdict ``uncertain`` et
  ajoute l'obligation ``noncommercial_only`` ;
- licence sans dérivés (CC-BY-ND*) = refus : un upscale est une
  œuvre dérivée de la sortie du modèle, le contrat ne parie pas
  sur l'interprétation inverse ;
- copyleft fort (GPL/AGPL) = refus dans ce contrat v1
  (``licence_requires_separate_engine``) : la voie « moteur
  séparé » de YourCut n'est pas représentée ici, elle ne se
  contourne pas en déclarant le modèle comme un simple upscale ;
- les obligations dérivées de la table (attribution, notice,
  partage à l'identique...) sont émises dans la proposition et
  leur reconnaissance est exigée dans le plan d'application ;
- ``licence_declaration_verified: False`` toujours : le contrat
  valide la cohérence d'une déclaration, il ne vérifie ni le
  registre, ni le dépôt du modèle, ni le droit applicable. La
  table est une constante contractuelle provisoire, pas un avis
  juridique.

Coût estimé : unités abstraites du contrat, PAS une mesure.
``cost_units = frame_count * output_width * output_height / 10^6 *
coefficient[method]`` en rationnel exact (le coût d'un upscale
suit les pixels de sortie). Coefficients provisoires
(``classic_resample`` 1, ``ai_model`` 80 par mégapixel-image de
sortie) servant à comparer des demandes et à appliquer un budget
déclaré ; ils ne prétendent ni un temps de calcul, ni une
consommation GPU, ni une qualité (aucun PSNR, aucun « détail
récupéré » n'est émis : l'inventer sans modèle mesuré serait
malhonnête). Sont aussi émis, en entiers exacts : mémoire de
travail supposée (1 image source + 1 image de sortie RGBA8) et
taille brute non compressée de la sortie (borne supérieure, pas
une taille de fichier).

Règles fail-closed :

- schéma versionné obligatoire, clés inconnues refusées partout
  (déclarer ``licence_verified: true`` est donc refusé comme clé
  inconnue : la vérification ne se revendique pas) ;
- facteur borné en dur : ``1 < factor <= 4``. ``factor == 1``
  refusé (aucun upscale à proposer, pas de no-op) ; en dessous
  c'est un downscale, autre contrat ; au-delà de 4, la demande
  est absurde pour ce contrat, pas « extrême » ;
- dimensions source 16..7680 x 16..4320, sortie <= 7680x4320,
  images 1..2 000 000, cadence [1, 480] i/s, total de
  pixel-images de sortie <= 2*10^12 ;
- méthode dans un ensemble fermé ; ``ai_model`` exige l'objet
  ``model`` complet (identifiant, version, deux licences), les
  autres méthodes l'interdisent : un modèle ne se glisse pas en
  douce dans une demande classique, ni l'inverse. ``model_id``
  est un identifiant, jamais un chemin ni une URL ;
- budget déclaré (``max_cost_units``) dépassé par l'estimation =
  refus de toute la demande, jamais de déclassement silencieux
  du facteur ou de la méthode pour « rentrer » dans le budget ;
- verdict calculé, jamais revendiqué : ``uncertain`` si
  facteur > 2, HDR ou alpha déclarés (un modèle SR peut ne pas
  les préserver), provenance autre que ``camera_original``
  (``previously_upscaled`` : détail déjà synthétisé une fois ;
  ``unknown`` : on ne sait pas), sortie au-delà de 3840x2160
  pixels, dimensions de sortie impaires (beaucoup de codecs
  exigent du pair), ou licence NC/SA en usage personnel.
  Revendiquer ``claimed_verdict: "safe"`` alors que le calcul
  donne ``uncertain`` = refus (``unsafe_claimed_safe``) ;
- la proposition n'est JAMAIS appliquée par ``propose_upscale``
  (``applied: False``). ``apply_upscale`` exige un plan approuvé
  concordant exactement (même ``proposal_id``, même facteur
  rationnel, même méthode, même modèle et mêmes licences le cas
  échéant, approbateur nommé, obligations de licence reconnues
  pour ``ai_model``) ; approuver un verdict ``uncertain`` exige
  en plus ``acknowledge_uncertain: True``. Même alors,
  l'application est simulée : elle retourne un enregistrement,
  elle ne rend rien et n'exécute aucun modèle.

Voir docs/catalogue/upscale-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

SCHEMA = "yourcut.video-upscale/1"
PROPOSAL_SCHEMA = "yourcut.video-upscale-proposal/1"
PLAN_SCHEMA = "yourcut.video-upscale-plan/1"
APPLIED_SCHEMA = "yourcut.video-upscale-applied/1"

# Bornes dures : au-delà, la donnée est absurde, pas « extrême ».
MIN_FACTOR = Fraction(1)               # exclusif : factor > 1
MAX_FACTOR = Fraction(4)
SAFE_MAX_FACTOR = Fraction(2)          # au-delà : verdict uncertain
MIN_SOURCE_FPS = Fraction(1)
MAX_SOURCE_FPS = Fraction(480)
MIN_FRAMES = 1
MAX_FRAMES = 2_000_000
MIN_WIDTH, MAX_WIDTH = 16, 7680
MIN_HEIGHT, MAX_HEIGHT = 16, 4320
MAX_OUTPUT_WIDTH, MAX_OUTPUT_HEIGHT = 7680, 4320
SAFE_MAX_OUTPUT_PIXELS = 3840 * 2160   # au-delà : verdict uncertain
MAX_TOTAL_OUTPUT_PIXEL_FRAMES = 2 * 10 ** 12
MAX_PREVIEW_FRAMES = 12
PREVIEW_CROP_MAX = 512
MAX_DENOMINATOR = 10 ** 6
MAX_NUMERATOR = 10 ** 12

METHODS = ("classic_resample", "ai_model")
INTENDED_USES = ("personal", "commercial")
PROVENANCES = ("camera_original", "previously_upscaled", "unknown")
VERDICTS = ("safe", "uncertain")

# Coefficients contractuels provisoires (unités abstraites par
# mégapixel-image de sortie) : comparer et budgéter, pas mesurer.
COST_COEFFICIENTS = {
    "classic_resample": Fraction(1),
    "ai_model": Fraction(80),
}

# Table fermée des licences connues du contrat (constante
# provisoire, pas un avis juridique). Tout identifiant absent est
# refusé : inconnu ne veut pas dire libre.
#   commercial : usage commercial permis par la déclaration
#   derivatives : œuvres dérivées permises
#   separate_engine_only : copyleft fort, voie moteur séparé non
#       représentée dans ce contrat v1 -> refus
#   obligations : obligations émises dans la proposition
LICENCES = {
    "MIT": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("attribution", "licence_notice"),
    },
    "Apache-2.0": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("attribution", "licence_notice", "state_changes"),
    },
    "BSD-3-Clause": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("attribution", "licence_notice"),
    },
    "MPL-2.0": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("licence_notice", "source_disclosure"),
    },
    "CC0-1.0": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": (),
    },
    "CC-BY-4.0": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("attribution",),
    },
    "CC-BY-NC-4.0": {
        "commercial": False, "derivatives": True,
        "separate_engine_only": False,
        "obligations": ("attribution", "noncommercial_only"),
    },
    "CC-BY-NC-SA-4.0": {
        "commercial": False, "derivatives": True,
        "separate_engine_only": False,
        "obligations": (
            "attribution", "noncommercial_only", "share_alike",
        ),
    },
    "CC-BY-ND-4.0": {
        "commercial": True, "derivatives": False,
        "separate_engine_only": False,
        "obligations": ("attribution",),
    },
    "GPL-3.0-only": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": True,
        "obligations": ("licence_notice", "source_disclosure"),
    },
    "AGPL-3.0-only": {
        "commercial": True, "derivatives": True,
        "separate_engine_only": True,
        "obligations": ("licence_notice", "source_disclosure"),
    },
}

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_REQUEST_KEYS = {
    "schema", "clip_id", "method", "model", "intended_use",
    "source_provenance", "factor", "source_fps", "frame_count",
    "width", "height", "has_alpha", "is_hdr",
    "max_cost_units", "claimed_verdict",
}
_REQUEST_REQUIRED = {
    "schema", "clip_id", "method", "intended_use",
    "source_provenance", "factor", "source_fps", "frame_count",
    "width", "height", "has_alpha", "is_hdr",
}
_MODEL_KEYS = {
    "model_id", "model_version", "code_licence_id", "weights_licence_id",
}
_PLAN_KEYS = {
    "schema", "proposal_id", "decision", "approver",
    "approved_factor", "approved_method", "approved_model_id",
    "acknowledge_uncertain", "acknowledge_licence_obligations",
}
_RATIONAL_KEYS = {"num", "den"}


class UpscaleError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise UpscaleError(code, message)


def _check_keys(obj, allowed, required, what):
    if not isinstance(obj, dict):
        _fail("not_an_object", f"{what} doit être un objet")
    unknown = set(obj) - allowed
    if unknown:
        _fail("unknown_key", f"{what} : clés inconnues {sorted(unknown)}")
    missing = required - set(obj)
    if missing:
        _fail("missing_key", f"{what} : clés manquantes {sorted(missing)}")


def _rational(value, what) -> Fraction:
    """Rationnel exact {"num","den"} ; tout le reste est refusé.

    Refuse en particulier les floats (donc NaN/Inf), les booléens
    (sous-classe de int), les chaînes et den <= 0 (forme canonique).
    """
    if not isinstance(value, dict):
        _fail(
            "not_exact_rational",
            f"{what} doit être un rationnel exact "
            f'{{"num","den"}}, pas {type(value).__name__}',
        )
    _check_keys(value, _RATIONAL_KEYS, _RATIONAL_KEYS, what)
    num, den = value["num"], value["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail(
                "not_exact_rational",
                f"{what}.{name} doit être un entier exact, pas "
                f"{type(part).__name__}",
            )
    if den <= 0:
        _fail("not_exact_rational", f"{what}.den doit être > 0")
    if den > MAX_DENOMINATOR or abs(num) > MAX_NUMERATOR:
        _fail("rational_out_of_bounds", f"{what} hors bornes exactes")
    return Fraction(num, den)


def _emit(fr: Fraction) -> dict:
    return {"num": fr.numerator, "den": fr.denominator}


def _int_field(value, what, lo, hi) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _fail("not_an_integer", f"{what} doit être un entier exact")
    if not lo <= value <= hi:
        _fail("out_of_bounds", f"{what}={value} hors [{lo}, {hi}]")
    return value


def _bool_field(value, what) -> bool:
    if not isinstance(value, bool):
        _fail("not_a_boolean", f"{what} doit être un booléen exact")
    return value


def _validate_model(model, intended_use) -> dict:
    """Valide la déclaration modèle + licences ; retourne le résumé.

    Refus : licence inconnue, sans dérivés, copyleft fort (voie
    moteur séparé), non commerciale en usage commercial.
    """
    _check_keys(model, _MODEL_KEYS, _MODEL_KEYS, "model")
    model_id = model["model_id"]
    if not isinstance(model_id, str) or not _ID_RE.match(model_id):
        _fail(
            "bad_model_id",
            "model_id : [A-Za-z0-9_-]{1,64} requis, jamais un "
            "chemin ni une URL",
        )
    version = model["model_version"]
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        _fail("bad_model_version", "model_version mal formée")

    obligations = set()
    licence_summary = {}
    for field in ("code_licence_id", "weights_licence_id"):
        licence_id = model[field]
        if not isinstance(licence_id, str) or licence_id not in LICENCES:
            _fail(
                "unknown_licence",
                f"{field}={licence_id!r} hors table fermée du "
                "contrat : une licence inconnue n'est pas une "
                "licence libre",
            )
        info = LICENCES[licence_id]
        if info["separate_engine_only"]:
            _fail(
                "licence_requires_separate_engine",
                f"{field}={licence_id} : copyleft fort, voie moteur "
                "séparé non représentée dans ce contrat v1",
            )
        if not info["derivatives"]:
            _fail(
                "licence_forbids_derivatives",
                f"{field}={licence_id} : dérivés interdits, un "
                "upscale ne s'y déclare pas",
            )
        if intended_use == "commercial" and not info["commercial"]:
            _fail(
                "licence_forbids_commercial_use",
                f"{field}={licence_id} : licence non commerciale "
                "déclarée pour un usage commercial",
            )
        obligations.update(info["obligations"])
        licence_summary[field] = licence_id

    return {
        "model_id": model_id,
        "model_version": version,
        "code_licence_id": licence_summary["code_licence_id"],
        "weights_licence_id": licence_summary["weights_licence_id"],
        "obligations": sorted(obligations),
        "noncommercial": any(
            not LICENCES[licence_summary[f]]["commercial"]
            for f in licence_summary
        ),
        "share_alike": "share_alike" in obligations,
    }


def _validate_request(request) -> dict:
    """Valide et normalise la demande ; retourne les valeurs typées."""
    _check_keys(request, _REQUEST_KEYS, _REQUEST_REQUIRED, "demande")
    if request["schema"] != SCHEMA:
        _fail("bad_schema", f"schema doit être {SCHEMA!r}")

    clip_id = request["clip_id"]
    if not isinstance(clip_id, str) or not _ID_RE.match(clip_id):
        _fail("bad_clip_id", "clip_id : [A-Za-z0-9_-]{1,64} requis")

    method = request["method"]
    if method not in METHODS:
        _fail("bad_method", f"method doit être l'une de {METHODS}")
    intended_use = request["intended_use"]
    if intended_use not in INTENDED_USES:
        _fail(
            "bad_intended_use",
            f"intended_use doit être l'un de {INTENDED_USES}",
        )
    provenance = request["source_provenance"]
    if provenance not in PROVENANCES:
        _fail(
            "bad_provenance",
            f"source_provenance doit être l'une de {PROVENANCES}",
        )

    # Cohérence méthode/modèle, dans les deux sens (fail-closed).
    model = request.get("model")
    model_summary = None
    if method == "ai_model":
        if model is None:
            _fail(
                "model_required",
                "ai_model exige l'objet model complet (identifiant, "
                "version, licence code, licence poids)",
            )
        model_summary = _validate_model(model, intended_use)
    elif model is not None:
        _fail(
            "model_forbidden",
            f"model interdit pour la méthode {method} : un modèle "
            "ne se déclare que sous ai_model",
        )

    factor = _rational(request["factor"], "factor")
    if factor <= MIN_FACTOR:
        _fail(
            "factor_not_above_one",
            "factor doit être > 1 : à 1 aucun upscale à proposer, "
            "en dessous c'est un downscale (autre contrat)",
        )
    if factor > MAX_FACTOR:
        _fail("factor_out_of_bounds", "factor doit être <= 4")

    source_fps = _rational(request["source_fps"], "source_fps")
    if not MIN_SOURCE_FPS <= source_fps <= MAX_SOURCE_FPS:
        _fail("fps_out_of_bounds", "source_fps hors [1, 480] i/s")

    frame_count = _int_field(
        request["frame_count"], "frame_count", MIN_FRAMES, MAX_FRAMES,
    )
    width = _int_field(request["width"], "width", MIN_WIDTH, MAX_WIDTH)
    height = _int_field(request["height"], "height", MIN_HEIGHT, MAX_HEIGHT)
    has_alpha = _bool_field(request["has_alpha"], "has_alpha")
    is_hdr = _bool_field(request["is_hdr"], "is_hdr")

    # Géométrie exacte : pas d'arrondi silencieux.
    out_w_exact = width * factor
    out_h_exact = height * factor
    if out_w_exact.denominator != 1 or out_h_exact.denominator != 1:
        _fail(
            "output_dims_not_integer",
            f"sortie exacte {out_w_exact} x {out_h_exact} non "
            "entière : refus, aucun arrondi/recadrage silencieux",
        )
    output_width = out_w_exact.numerator
    output_height = out_h_exact.numerator
    if output_width > MAX_OUTPUT_WIDTH or output_height > MAX_OUTPUT_HEIGHT:
        _fail(
            "output_too_large",
            f"sortie {output_width}x{output_height} > plafond "
            f"{MAX_OUTPUT_WIDTH}x{MAX_OUTPUT_HEIGHT}",
        )
    total_pixel_frames = frame_count * output_width * output_height
    if total_pixel_frames > MAX_TOTAL_OUTPUT_PIXEL_FRAMES:
        _fail(
            "output_too_large",
            f"total {total_pixel_frames} pixel-images > plafond "
            f"{MAX_TOTAL_OUTPUT_PIXEL_FRAMES}",
        )

    max_cost = None
    if "max_cost_units" in request:
        max_cost = _rational(request["max_cost_units"], "max_cost_units")
        if max_cost <= 0:
            _fail("budget_not_positive", "max_cost_units doit être > 0")

    claimed = request.get("claimed_verdict")
    if claimed is not None and claimed not in VERDICTS:
        _fail("bad_claimed_verdict", f"claimed_verdict doit être {VERDICTS}")

    return {
        "clip_id": clip_id,
        "method": method,
        "model": model_summary,
        "intended_use": intended_use,
        "source_provenance": provenance,
        "factor": factor,
        "source_fps": source_fps,
        "frame_count": frame_count,
        "width": width,
        "height": height,
        "output_width": output_width,
        "output_height": output_height,
        "has_alpha": has_alpha,
        "is_hdr": is_hdr,
        "max_cost_units": max_cost,
        "claimed_verdict": claimed,
    }


def _normalized_request(v: dict) -> dict:
    """Forme canonique réémise dans la proposition (rationnels réduits)."""
    out = {
        "schema": SCHEMA,
        "clip_id": v["clip_id"],
        "method": v["method"],
        "intended_use": v["intended_use"],
        "source_provenance": v["source_provenance"],
        "factor": _emit(v["factor"]),
        "source_fps": _emit(v["source_fps"]),
        "frame_count": v["frame_count"],
        "width": v["width"],
        "height": v["height"],
        "has_alpha": v["has_alpha"],
        "is_hdr": v["is_hdr"],
    }
    if v["model"] is not None:
        out["model"] = {
            "model_id": v["model"]["model_id"],
            "model_version": v["model"]["model_version"],
            "code_licence_id": v["model"]["code_licence_id"],
            "weights_licence_id": v["model"]["weights_licence_id"],
        }
    if v["max_cost_units"] is not None:
        out["max_cost_units"] = _emit(v["max_cost_units"])
    if v["claimed_verdict"] is not None:
        out["claimed_verdict"] = v["claimed_verdict"]
    return out


def _preview(v: dict) -> dict:
    """Manifeste d'aperçu : images réparties + recadrage central.

    Aucune image n'est rendue : le manifeste dit quelles images un
    aperçu réel devrait produire (indices et instants exacts,
    premier et dernier inclus) et quel recadrage central
    avant/après il devrait montrer (rect source entier, rect de
    sortie en coordonnées rationnelles exactes : l'accrochage au
    pixel par le moteur n'est ni fait ni promis ici).
    """
    n = v["frame_count"]
    count = min(MAX_PREVIEW_FRAMES, n)
    if count == 1:
        indices = [0]
    else:
        indices = [(i * (n - 1)) // (count - 1) for i in range(count)]
    frames = [
        {
            "frame_index": i,
            "time_seconds": _emit(Fraction(i) / v["source_fps"]),
        }
        for i in indices
    ]
    crop_w = min(PREVIEW_CROP_MAX, v["width"])
    crop_h = min(PREVIEW_CROP_MAX, v["height"])
    crop_x = (v["width"] - crop_w) // 2
    crop_y = (v["height"] - crop_h) // 2
    factor = v["factor"]
    return {
        "frames": frames,
        "source_dimensions": {"width": v["width"], "height": v["height"]},
        "output_dimensions": {
            "width": v["output_width"], "height": v["output_height"],
        },
        "crop_source_rect": {
            "x": crop_x, "y": crop_y, "width": crop_w, "height": crop_h,
        },
        "crop_output_rect": {
            "x": _emit(crop_x * factor),
            "y": _emit(crop_y * factor),
            "width": _emit(crop_w * factor),
            "height": _emit(crop_h * factor),
        },
        "rendered": False,
    }


def _cost(v: dict, frames: int) -> Fraction:
    return (
        Fraction(frames * v["output_width"] * v["output_height"], 10 ** 6)
        * COST_COEFFICIENTS[v["method"]]
    )


def propose_upscale(request) -> dict:
    """Valide la demande et retourne une proposition NON appliquée."""
    v = _validate_request(request)

    reasons = []
    if v["factor"] > SAFE_MAX_FACTOR:
        reasons.append("extreme_factor")
    if v["is_hdr"]:
        reasons.append("hdr_source")
    if v["has_alpha"]:
        reasons.append("alpha_source")
    if v["source_provenance"] == "previously_upscaled":
        reasons.append("previously_upscaled_source")
    elif v["source_provenance"] == "unknown":
        reasons.append("unknown_provenance")
    if v["output_width"] * v["output_height"] > SAFE_MAX_OUTPUT_PIXELS:
        reasons.append("large_output")
    if v["output_width"] % 2 or v["output_height"] % 2:
        reasons.append("odd_output_dimensions")
    if v["model"] is not None and v["model"]["noncommercial"]:
        reasons.append("noncommercial_licence")
    if v["model"] is not None and v["model"]["share_alike"]:
        reasons.append("share_alike_licence")
    verdict = "uncertain" if reasons else "safe"
    if v["claimed_verdict"] == "safe" and verdict == "uncertain":
        _fail(
            "unsafe_claimed_safe",
            f"verdict revendiqué safe alors que le calcul donne "
            f"uncertain ({', '.join(reasons)})",
        )

    cost = _cost(v, v["frame_count"])
    if v["max_cost_units"] is not None and cost > v["max_cost_units"]:
        _fail(
            "cost_exceeds_budget",
            "coût estimé supérieur au budget déclaré : refus, "
            "aucun déclassement silencieux du facteur ou de la méthode",
        )

    preview = _preview(v)
    source_frame_bytes = v["width"] * v["height"] * 4      # RGBA8
    output_frame_bytes = v["output_width"] * v["output_height"] * 4

    licence_block = None
    if v["model"] is not None:
        licence_block = {
            "model_id": v["model"]["model_id"],
            "model_version": v["model"]["model_version"],
            "code_licence_id": v["model"]["code_licence_id"],
            "weights_licence_id": v["model"]["weights_licence_id"],
            "intended_use": v["intended_use"],
            "obligations": v["model"]["obligations"],
            # Déclaration validée en cohérence, jamais vérifiée
            # contre un registre ou un dépôt réel.
            "licence_declaration_verified": False,
        }

    proposal = {
        "schema": PROPOSAL_SCHEMA,
        "request": _normalized_request(v),
        "verdict": verdict,
        "uncertainty_reasons": reasons,
        "geometry": {
            "source_width": v["width"],
            "source_height": v["height"],
            "output_width": v["output_width"],
            "output_height": v["output_height"],
            "pixel_multiplication": _emit(v["factor"] ** 2),
            "source_pixels_per_frame": v["width"] * v["height"],
            "output_pixels_per_frame": v["output_width"] * v["output_height"],
            "frame_count": v["frame_count"],
            "duration_seconds": _emit(
                Fraction(v["frame_count"]) / v["source_fps"]
            ),
        },
        "licence": licence_block,
        "estimate": {
            "cost_units": _emit(cost),
            "cost_coefficient": _emit(COST_COEFFICIENTS[v["method"]]),
            "preview_cost_units": _emit(_cost(v, len(preview["frames"]))),
            "working_set_bytes": source_frame_bytes + output_frame_bytes,
            "raw_output_bytes": v["frame_count"] * output_frame_bytes,
            "measured": False,
            # Aucune qualité n'est estimée : pas de PSNR, pas de
            # « détail récupéré » sans modèle mesuré.
            "quality_estimated": False,
        },
        "preview": preview,
        "applied": False,
        "requires_approved_plan": True,
        "rendered": False,
        "model_executed": False,
    }
    canonical = json.dumps(
        proposal, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    )
    proposal["proposal_id"] = hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()
    return proposal


def apply_upscale(proposal, plan) -> dict:
    """Applique (en simulation) une proposition sous plan approuvé exact.

    La proposition est recalculée depuis sa demande embarquée et
    comparée champ par champ : toute altération à proposal_id
    inchangé est refusée. Même approuvée, rien n'est rendu et aucun
    modèle n'est exécuté.
    """
    if not isinstance(proposal, dict) or proposal.get("schema") != PROPOSAL_SCHEMA:
        _fail("bad_proposal", f"proposition {PROPOSAL_SCHEMA} requise")
    if proposal.get("applied") is not False:
        _fail("already_applied", "proposition déjà appliquée ou invalide")
    request = proposal.get("request")
    recomputed = propose_upscale(request)
    if recomputed != proposal:
        _fail(
            "proposal_tampered",
            "la proposition ne correspond pas à son recalcul exact",
        )

    _check_keys(plan, _PLAN_KEYS, _PLAN_KEYS - {
        "approved_model_id",
        "acknowledge_uncertain",
        "acknowledge_licence_obligations",
    }, "plan")
    if plan["schema"] != PLAN_SCHEMA:
        _fail("bad_schema", f"schema du plan doit être {PLAN_SCHEMA!r}")
    if plan["proposal_id"] != proposal["proposal_id"]:
        _fail("proposal_mismatch", "le plan ne vise pas cette proposition")
    if plan["decision"] != "approved":
        _fail("not_approved", "decision doit être exactement 'approved'")
    approver = plan["approver"]
    if (
        not isinstance(approver, str)
        or not approver.strip()
        or len(approver) > 128
        or any(ord(c) < 32 for c in approver)
    ):
        _fail("bad_approver", "approbateur nommé requis (<= 128 caractères)")

    approved_factor = _rational(plan["approved_factor"], "approved_factor")
    if approved_factor != _rational(request["factor"], "factor"):
        _fail(
            "factor_mismatch",
            "le facteur approuvé diffère du facteur proposé (égalité "
            "rationnelle exacte exigée)",
        )
    if plan["approved_method"] != request["method"]:
        _fail("method_mismatch", "la méthode approuvée diffère de la proposée")

    # Modèle et obligations : concordance exacte, dans les deux sens.
    if request["method"] == "ai_model":
        if plan.get("approved_model_id") != request["model"]["model_id"]:
            _fail(
                "model_mismatch",
                "le modèle approuvé diffère du modèle proposé "
                "(licences comprises : approuver un autre modèle "
                "n'approuve pas ses licences)",
            )
        if plan.get("acknowledge_licence_obligations") is not True:
            _fail(
                "licence_obligations_not_acknowledged",
                "approuver un modèle exige "
                "acknowledge_licence_obligations: true (booléen "
                "exact) : obligations émises dans la proposition",
            )
    else:
        if plan.get("approved_model_id") is not None:
            _fail(
                "model_mismatch",
                "approved_model_id interdit pour une méthode sans "
                "modèle",
            )
        if plan.get("acknowledge_licence_obligations") is True:
            _fail(
                "licence_obligations_not_acknowledged",
                "aucune obligation de licence modèle à reconnaître "
                "pour une méthode sans modèle",
            )

    if proposal["verdict"] == "uncertain":
        if plan.get("acknowledge_uncertain") is not True:
            _fail(
                "uncertain_not_acknowledged",
                "approuver un verdict uncertain exige "
                "acknowledge_uncertain: true (booléen exact)",
            )

    return {
        "schema": APPLIED_SCHEMA,
        "proposal_id": proposal["proposal_id"],
        "clip_id": request["clip_id"],
        "method": request["method"],
        "model_id": (
            request["model"]["model_id"]
            if request["method"] == "ai_model" else None
        ),
        "factor": request["factor"],
        "verdict": proposal["verdict"],
        "uncertainty_reasons": proposal["uncertainty_reasons"],
        "geometry": proposal["geometry"],
        "licence": proposal["licence"],
        "estimate": proposal["estimate"],
        "approver": approver,
        "applied": True,
        "simulated": True,
        "rendered": False,
        "model_executed": False,
    }
