"""Contrat simulé « interpolation d'images / ralenti IA » — logique pure.

But : définir ce qu'une IA propose pour interpoler des images
(matrice 649/650, ``yourcut.ai.frame_interpolate`` /
``yourcut.ai.inbetween_generate``) ou produire un ralenti
(matrice 683, ``yourcut.retime.slow_motion``), et ce qui doit être
refusé, AVANT tout branchement moteur (optical flow FilmCraft ou
modèle séparé type RIFE). Aucune image n'est lue, aucun modèle n'est
exécuté, aucun rendu n'a lieu : le contrat valide une demande
déclarée et en dérive une proposition chiffrée et un manifeste
d'aperçu (quelles images seraient générées, à quels instants).

Sémantique de la grille de sortie (exacte) :

- les images source sont aux instants ``i / source_fps`` pour
  ``i = 0 .. source_frame_count - 1`` ; l'étendue source vaut donc
  ``(source_frame_count - 1) / source_fps`` secondes ;
- la grille interpolée est aux instants source
  ``j / (source_fps * factor)`` pour ``j = 0 .. M`` avec
  ``M = floor((source_frame_count - 1) * factor)`` ;
- une image de sortie est d'origine ``source`` si ``j / factor`` est
  entier (elle coïncide exactement avec une image source), sinon
  ``generated`` : elle serait synthétisée entre les images source
  ``floor(j / factor)`` et ``ceil(j / factor)``, à la position
  relative ``blend_t = j / factor - floor(j / factor)`` ;
- si ``(source_frame_count - 1) * factor`` n'est pas entier, la
  dernière image source n'est pas atteinte : l'écart de queue
  (``tail_gap_seconds``) est calculé exactement et rend le verdict
  ``uncertain`` — jamais masqué ;
- mode ``fps_boost`` : cadence de sortie ``source_fps * factor``,
  vitesse de lecture 1 ; mode ``slow_motion`` : cadence de sortie
  ``source_fps`` (cadence timeline = cadence source), vitesse
  effective ``1 / factor``, durée étendue d'environ ``factor``.

Exactitude : cadence, facteur, budget, coûts, instants et positions
sont des rationnels exacts ``{"num": int, "den": int}``
(``fractions.Fraction`` en interne). Aucun float n'est accepté en
entrée (un float n'est pas exact ; NaN/Inf sont donc refusés par
construction) et aucun float n'apparaît en sortie. Un facteur 5/2
(24 -> 60 i/s) reste 5/2, jamais 2,5 approché ; les entrées non
réduites (10/4) sont normalisées (5/2).

Coût estimé : unités abstraites du contrat, PAS une mesure.
``cost_units = generated_frames * width * height / 10^6 *
coefficient[method]`` en rationnel exact. Les coefficients
(``frame_blend`` 1, ``optical_flow`` 12, ``ai_model`` 60 par
mégapixel-image générée) sont des constantes contractuelles
provisoires servant à comparer des demandes et à appliquer un
budget déclaré ; ils ne prétendent ni un temps de calcul, ni une
consommation GPU, ni une qualité. Aucune durée estimée n'est émise :
l'inventer serait malhonnête sans moteur mesuré. Sont aussi émis,
en entiers exacts : mémoire de travail supposée (2 images source +
1 image de sortie RGBA8) et taille brute non compressée de la
sortie (borne supérieure, pas une taille de fichier).

Règles fail-closed :

- schéma versionné obligatoire, clés inconnues refusées partout ;
- facteur borné en dur : ``1 < factor <= 16``. ``factor == 1`` est
  refusé (aucune interpolation à proposer, pas de proposition
  no-op) ; au-delà de 16, la demande est absurde, pas « extrême » ;
- cadence source dans [1, 480] i/s, images source 2..2 000 000,
  sortie totale <= 10 000 000 images, dimensions bornées
  (16..7680 x 16..4320) ;
- méthode dans un ensemble fermé ; ``ai_model`` exige un
  ``model_id`` déclaré (identifiant, jamais un chemin ni une URL),
  les autres méthodes l'interdisent : un modèle ne peut pas être
  glissé en douce dans une demande optical-flow, ni l'inverse ;
- budget déclaré (``max_cost_units``) dépassé par l'estimation =
  refus de toute la demande, jamais de déclassement silencieux du
  facteur ou de la méthode pour « rentrer » dans le budget ;
- verdict calculé, jamais revendiqué : ``uncertain`` si facteur > 4,
  écart de queue non nul, coupes de scène déclarées (sans leurs
  positions, le contrat ne peut pas garantir qu'aucune image
  générée ne traverse une coupe) ou cadence source < 12 i/s.
  Revendiquer ``claimed_verdict: "safe"`` alors que le calcul donne
  ``uncertain`` = refus (``unsafe_claimed_safe``) ;
- la proposition n'est JAMAIS appliquée par ``propose_interp``
  (``applied: False``). ``apply_interp`` exige un plan approuvé
  concordant exactement (même ``proposal_id``, même facteur
  rationnel, même méthode, approbateur nommé) ; approuver un
  verdict ``uncertain`` exige en plus ``acknowledge_uncertain:
  True``. Même alors, l'application est simulée : elle retourne un
  enregistrement, elle ne rend rien et n'exécute aucun modèle.

Voir docs/catalogue/frame-interp-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

SCHEMA = "yourcut.frame-interp/1"
PROPOSAL_SCHEMA = "yourcut.frame-interp-proposal/1"
PLAN_SCHEMA = "yourcut.frame-interp-plan/1"
APPLIED_SCHEMA = "yourcut.frame-interp-applied/1"

# Bornes dures : au-delà, la donnée est absurde, pas « extrême ».
MIN_FACTOR = Fraction(1)               # exclusif : factor > 1
MAX_FACTOR = Fraction(16)
SAFE_MAX_FACTOR = Fraction(4)          # au-delà : verdict uncertain
MIN_SOURCE_FPS = Fraction(1)
MAX_SOURCE_FPS = Fraction(480)
SAFE_MIN_SOURCE_FPS = Fraction(12)     # en dessous : verdict uncertain
MIN_SOURCE_FRAMES = 2
MAX_SOURCE_FRAMES = 2_000_000
MAX_OUTPUT_FRAMES = 10_000_000
MIN_WIDTH, MAX_WIDTH = 16, 7680
MIN_HEIGHT, MAX_HEIGHT = 16, 4320
MAX_PREVIEW_FRAMES = 12
MAX_DENOMINATOR = 10 ** 6
MAX_NUMERATOR = 10 ** 12

MODES = ("fps_boost", "slow_motion")
METHODS = ("frame_blend", "optical_flow", "ai_model")
VERDICTS = ("safe", "uncertain")

# Coefficients contractuels provisoires (unités abstraites par
# mégapixel-image générée) : comparer et budgéter, pas mesurer.
COST_COEFFICIENTS = {
    "frame_blend": Fraction(1),
    "optical_flow": Fraction(12),
    "ai_model": Fraction(60),
}

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REQUEST_KEYS = {
    "schema", "clip_id", "mode", "method", "model_id",
    "source_fps", "factor", "source_frame_count",
    "width", "height", "scene_cut_count",
    "max_cost_units", "claimed_verdict",
}
_REQUEST_REQUIRED = {
    "schema", "clip_id", "mode", "method",
    "source_fps", "factor", "source_frame_count",
    "width", "height", "scene_cut_count",
}
_PLAN_KEYS = {
    "schema", "proposal_id", "decision", "approver",
    "approved_factor", "approved_method", "acknowledge_uncertain",
}
_RATIONAL_KEYS = {"num", "den"}


class FrameInterpError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise FrameInterpError(code, message)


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


def _validate_request(request) -> dict:
    """Valide et normalise la demande ; retourne les valeurs typées."""
    _check_keys(request, _REQUEST_KEYS, _REQUEST_REQUIRED, "demande")
    if request["schema"] != SCHEMA:
        _fail("bad_schema", f"schema doit être {SCHEMA!r}")

    clip_id = request["clip_id"]
    if not isinstance(clip_id, str) or not _ID_RE.match(clip_id):
        _fail("bad_clip_id", "clip_id : [A-Za-z0-9_-]{1,64} requis")

    mode = request["mode"]
    if mode not in MODES:
        _fail("bad_mode", f"mode doit être l'un de {MODES}")
    method = request["method"]
    if method not in METHODS:
        _fail("bad_method", f"method doit être l'une de {METHODS}")

    # Cohérence méthode/modèle, dans les deux sens (fail-closed).
    model_id = request.get("model_id")
    if method == "ai_model":
        if not isinstance(model_id, str) or not _ID_RE.match(model_id):
            _fail(
                "model_id_required",
                "ai_model exige un model_id déclaré "
                "([A-Za-z0-9_-]{1,64}, jamais un chemin ni une URL)",
            )
    elif model_id is not None:
        _fail(
            "model_id_forbidden",
            f"model_id interdit pour la méthode {method} : un modèle "
            "ne se déclare que sous ai_model",
        )

    source_fps = _rational(request["source_fps"], "source_fps")
    if not MIN_SOURCE_FPS <= source_fps <= MAX_SOURCE_FPS:
        _fail("fps_out_of_bounds", "source_fps hors [1, 480] i/s")

    factor = _rational(request["factor"], "factor")
    if factor <= MIN_FACTOR:
        _fail(
            "factor_not_above_one",
            "factor doit être > 1 : à 1 ou en dessous il n'y a "
            "aucune interpolation à proposer",
        )
    if factor > MAX_FACTOR:
        _fail("factor_out_of_bounds", "factor doit être <= 16")

    source_frames = _int_field(
        request["source_frame_count"], "source_frame_count",
        MIN_SOURCE_FRAMES, MAX_SOURCE_FRAMES,
    )
    width = _int_field(request["width"], "width", MIN_WIDTH, MAX_WIDTH)
    height = _int_field(request["height"], "height", MIN_HEIGHT, MAX_HEIGHT)
    # Une coupe se situe entre deux images : au plus N-1 coupes.
    scene_cuts = _int_field(
        request["scene_cut_count"], "scene_cut_count", 0, source_frames - 1,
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
        "mode": mode,
        "method": method,
        "model_id": model_id,
        "source_fps": source_fps,
        "factor": factor,
        "source_frame_count": source_frames,
        "width": width,
        "height": height,
        "scene_cut_count": scene_cuts,
        "max_cost_units": max_cost,
        "claimed_verdict": claimed,
    }


def _normalized_request(v: dict) -> dict:
    """Forme canonique réémise dans la proposition (rationnels réduits)."""
    out = {
        "schema": SCHEMA,
        "clip_id": v["clip_id"],
        "mode": v["mode"],
        "method": v["method"],
        "source_fps": _emit(v["source_fps"]),
        "factor": _emit(v["factor"]),
        "source_frame_count": v["source_frame_count"],
        "width": v["width"],
        "height": v["height"],
        "scene_cut_count": v["scene_cut_count"],
    }
    if v["model_id"] is not None:
        out["model_id"] = v["model_id"]
    if v["max_cost_units"] is not None:
        out["max_cost_units"] = _emit(v["max_cost_units"])
    if v["claimed_verdict"] is not None:
        out["claimed_verdict"] = v["claimed_verdict"]
    return out


def _grid(v: dict) -> dict:
    """Grille de sortie exacte : comptes, queue, cadences, durées."""
    n = v["source_frame_count"]
    factor = v["factor"]
    fps = v["source_fps"]
    span_source_frames = n - 1
    m_exact = span_source_frames * factor
    m = m_exact.numerator // m_exact.denominator  # floor exact
    total = m + 1
    if total > MAX_OUTPUT_FRAMES:
        _fail(
            "output_too_large",
            f"sortie de {total} images > plafond {MAX_OUTPUT_FRAMES}",
        )
    # Images de sortie coïncidant avec une image source : j/factor
    # entier, j = k*factor <= M, k = 0..floor(M/factor).
    last_coincident = (Fraction(m) / factor)
    coincident = (
        last_coincident.numerator // last_coincident.denominator
    ) + 1
    generated = total - coincident
    if generated <= 0:
        # Inatteignable avec factor > 1 et N >= 2 (j=1 est générée ou
        # la queue existe) ; gardé en fail-closed par construction.
        _fail("nothing_to_generate", "aucune image générée dans la grille")
    tail_gap = Fraction(span_source_frames) / fps - Fraction(m) / (fps * factor)
    if v["mode"] == "fps_boost":
        output_fps = fps * factor
        speed = Fraction(1)
    else:  # slow_motion
        output_fps = fps
        speed = Fraction(1) / factor
    return {
        "last_output_index": m,
        "total_output_frames": total,
        "coincident_source_frames": coincident,
        "generated_frames": generated,
        "tail_gap_seconds": tail_gap,
        "output_fps": output_fps,
        "effective_speed": speed,
        "source_span_seconds": Fraction(span_source_frames) / fps,
        "output_span_seconds": Fraction(m) / output_fps,
    }


def _preview(v: dict, grid: dict) -> list:
    """Manifeste d'aperçu : au plus 12 images réparties sur la grille.

    Aucune image n'est rendue : chaque entrée dit quelle image de
    sortie serait produite, à quel instant, d'où elle vient
    (source exacte ou générée entre deux images source, position
    relative exacte). Premier et dernier indices toujours inclus.
    """
    m = grid["last_output_index"]
    total = grid["total_output_frames"]
    count = min(MAX_PREVIEW_FRAMES, total)
    if count == 1:
        indices = [0]
    else:
        indices = [(i * m) // (count - 1) for i in range(count)]
    factor, fps = v["factor"], v["source_fps"]
    frames = []
    for j in indices:
        pos = Fraction(j) / factor  # position en images source
        a = pos.numerator // pos.denominator
        if pos.denominator == 1:
            origin, b, blend_t = "source", a, Fraction(0)
        else:
            origin, b, blend_t = "generated", a + 1, pos - a
        frames.append({
            "output_index": j,
            "output_time_seconds": _emit(Fraction(j) / grid["output_fps"]),
            "source_time_seconds": _emit(Fraction(j) / (fps * factor)),
            "origin": origin,
            "source_interval": [a, b],
            "blend_t": _emit(blend_t),
        })
    return frames


def _cost(v: dict, generated: int) -> Fraction:
    return (
        Fraction(generated * v["width"] * v["height"], 10 ** 6)
        * COST_COEFFICIENTS[v["method"]]
    )


def propose_interp(request) -> dict:
    """Valide la demande et retourne une proposition NON appliquée."""
    v = _validate_request(request)
    grid = _grid(v)

    reasons = []
    if v["factor"] > SAFE_MAX_FACTOR:
        reasons.append("extreme_factor")
    if grid["tail_gap_seconds"] > 0:
        reasons.append("tail_truncation")
    if v["scene_cut_count"] > 0:
        reasons.append("scene_cuts_present")
    if v["source_fps"] < SAFE_MIN_SOURCE_FPS:
        reasons.append("low_source_fps")
    verdict = "uncertain" if reasons else "safe"
    if v["claimed_verdict"] == "safe" and verdict == "uncertain":
        _fail(
            "unsafe_claimed_safe",
            f"verdict revendiqué safe alors que le calcul donne "
            f"uncertain ({', '.join(reasons)})",
        )

    cost = _cost(v, grid["generated_frames"])
    if v["max_cost_units"] is not None and cost > v["max_cost_units"]:
        _fail(
            "cost_exceeds_budget",
            "coût estimé supérieur au budget déclaré : refus, "
            "aucun déclassement silencieux du facteur ou de la méthode",
        )

    preview = _preview(v, grid)
    preview_generated = sum(1 for f in preview if f["origin"] == "generated")
    frame_bytes = v["width"] * v["height"] * 4  # RGBA8

    proposal = {
        "schema": PROPOSAL_SCHEMA,
        "request": _normalized_request(v),
        "verdict": verdict,
        "uncertainty_reasons": reasons,
        "grid": {
            "total_output_frames": grid["total_output_frames"],
            "coincident_source_frames": grid["coincident_source_frames"],
            "generated_frames": grid["generated_frames"],
            "output_fps": _emit(grid["output_fps"]),
            "effective_speed": _emit(grid["effective_speed"]),
            "source_span_seconds": _emit(grid["source_span_seconds"]),
            "output_span_seconds": _emit(grid["output_span_seconds"]),
            "tail_gap_seconds": _emit(grid["tail_gap_seconds"]),
        },
        "estimate": {
            "cost_units": _emit(cost),
            "cost_coefficient": _emit(COST_COEFFICIENTS[v["method"]]),
            "preview_cost_units": _emit(_cost(v, preview_generated)),
            "working_set_bytes": 3 * frame_bytes,
            "raw_output_bytes": grid["total_output_frames"] * frame_bytes,
            "measured": False,
        },
        "preview_frames": preview,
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


def apply_interp(proposal, plan) -> dict:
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
    recomputed = propose_interp(request)
    if recomputed != proposal:
        _fail(
            "proposal_tampered",
            "la proposition ne correspond pas à son recalcul exact",
        )

    _check_keys(plan, _PLAN_KEYS, _PLAN_KEYS - {"acknowledge_uncertain"}, "plan")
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
        "mode": request["mode"],
        "method": request["method"],
        "model_id": request.get("model_id"),
        "factor": request["factor"],
        "verdict": proposal["verdict"],
        "uncertainty_reasons": proposal["uncertainty_reasons"],
        "grid": proposal["grid"],
        "estimate": proposal["estimate"],
        "approver": approver,
        "applied": True,
        "simulated": True,
        "rendered": False,
        "model_executed": False,
    }
