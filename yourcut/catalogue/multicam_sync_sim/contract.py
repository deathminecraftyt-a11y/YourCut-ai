"""Contrat simulé « synchronisation multicaméra » — logique pure.

But : définir ce qu'une IA propose pour synchroniser des caméras, et
ce qui doit être refusé, AVANT tout branchement moteur (FilmCraft
``clip.synchronize`` / ``clip.createMulticam``, matrice 159/160).
Aucun audio n'est lu, aucune forme d'onde n'est corrélée, aucune
timeline n'est modifiée : les offsets sont des déclarations d'entrée,
le contrat ne fait que les valider et en dériver une proposition.

Sémantique : ``offset_seconds`` d'une caméra = position, sur la
timeline de référence, de son temps local zéro. L'intervalle de la
caméra sur la timeline est donc ``[offset, offset + duration]``. La
caméra de référence a un offset exactement nul.

Exactitude : offsets, durées, tolérance, confiance et dérive sont des
rationnels exacts ``{"num": int, "den": int}`` (``fractions.Fraction``
en interne). Aucun float n'est accepté en entrée (un float n'est pas
exact ; NaN/Inf sont donc refusés par construction) et aucun float
n'apparaît en sortie : tout est réémis en rationnel réduit.

Règles fail-closed :
- schéma versionné obligatoire, clés inconnues refusées partout ;
- 2 à 16 caméras, identifiants uniques (doublon = refus), référence
  présente dans la liste et d'offset exactement 0 ;
- confiance rationnelle dans [0, 1] ; un verdict « safe » revendiqué
  alors qu'une confiance est < 9/10 ou qu'une dérive dépasse la
  tolérance = refus de toute la demande (jamais de confiance faible
  présentée comme sûre) ;
- dérive bornée : |drift_ppm| <= 1000 ppm en dur ; la dérive cumulée
  exacte sur la durée est calculée et comparée à la tolérance
  déclarée (dépassement = verdict « uncertain », pas « safe ») ;
- fenêtre commune vide (aucun recouvrement de toutes les caméras)
  = refus : une synchronisation invérifiable n'est pas proposée ;
- la proposition n'est JAMAIS appliquée par ``propose_sync``
  (``applied: False``). ``apply_sync`` exige un plan approuvé
  concordant exactement (même ``proposal_id``, mêmes offsets
  rationnels, approbateur nommé) ; approuver un verdict
  « uncertain » exige en plus ``acknowledge_uncertain: True``.
  Même alors, l'application est simulée : elle retourne un
  enregistrement, elle ne touche aucune timeline.

Voir docs/catalogue/multicam-sync-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

SCHEMA = "yourcut.multicam-sync/1"
PROPOSAL_SCHEMA = "yourcut.multicam-sync-proposal/1"
PLAN_SCHEMA = "yourcut.multicam-sync-plan/1"
APPLIED_SCHEMA = "yourcut.multicam-sync-applied/1"

MIN_CAMERAS = 2
MAX_CAMERAS = 16
# Bornes dures : au-delà, la donnée est absurde, pas « extrême ».
MAX_OFFSET_SECONDS = Fraction(86400)          # 24 h
MAX_DURATION_SECONDS = Fraction(86400)        # 24 h
MAX_TOLERANCE_SECONDS = Fraction(60)
MAX_DRIFT_PPM = Fraction(1000)                # horloge réelle : ~10-100 ppm
MAX_DENOMINATOR = 10 ** 9                     # résolution ns / échantillon 192 kHz
MAX_NUMERATOR = 10 ** 18
SAFE_MIN_CONFIDENCE = Fraction(9, 10)

METHODS = ("waveform", "timecode", "clap", "manual")
VERDICTS = ("safe", "uncertain")

_CAMERA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REQUEST_KEYS = {
    "schema", "reference_camera_id", "tolerance_seconds",
    "cameras", "claimed_verdict",
}
_CAMERA_KEYS = {
    "camera_id", "offset_seconds", "duration_seconds",
    "confidence", "method", "drift_ppm",
}
_PLAN_KEYS = {
    "schema", "proposal_id", "decision", "approver",
    "approved_offsets", "acknowledge_uncertain",
}
_RATIONAL_KEYS = {"num", "den"}


class MulticamSyncError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise MulticamSyncError(code, message)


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
    _check_keys(value, _RATIONAL_KEYS, _RATIONAL_KEYS, what)
    num, den = value["num"], value["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail("not_exact_rational",
                  f"{what}.{name} doit être un entier exact, pas {type(part).__name__}")
    if den <= 0:
        _fail("not_exact_rational", f"{what}.den doit être > 0")
    if den > MAX_DENOMINATOR or abs(num) > MAX_NUMERATOR:
        _fail("rational_out_of_bounds", f"{what} hors bornes dures")
    return Fraction(num, den)


def _emit(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def _parse_camera(raw, index) -> dict:
    what = f"cameras[{index}]"
    _check_keys(raw, _CAMERA_KEYS, _CAMERA_KEYS, what)
    camera_id = raw["camera_id"]
    if not isinstance(camera_id, str) or not _CAMERA_ID_RE.match(camera_id):
        _fail("invalid_camera_id", f"{what}.camera_id invalide")
    offset = _rational(raw["offset_seconds"], f"{what}.offset_seconds")
    if abs(offset) > MAX_OFFSET_SECONDS:
        _fail("offset_out_of_bounds", f"{what}.offset_seconds au-delà de 24 h")
    duration = _rational(raw["duration_seconds"], f"{what}.duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", f"{what}.duration_seconds hors (0, 24 h]")
    confidence = _rational(raw["confidence"], f"{what}.confidence")
    if confidence < 0 or confidence > 1:
        _fail("confidence_out_of_bounds", f"{what}.confidence hors [0, 1]")
    method = raw["method"]
    if method not in METHODS:
        _fail("unknown_method", f"{what}.method hors ensemble fermé {METHODS}")
    drift_ppm = _rational(raw["drift_ppm"], f"{what}.drift_ppm")
    if abs(drift_ppm) > MAX_DRIFT_PPM:
        _fail("drift_out_of_bounds",
              f"{what}.drift_ppm au-delà de ±{MAX_DRIFT_PPM} ppm")
    # Dérive cumulée exacte en fin de clip : duration * ppm / 1e6.
    drift_end = duration * drift_ppm / 1_000_000
    return {
        "camera_id": camera_id,
        "offset": offset,
        "duration": duration,
        "confidence": confidence,
        "method": method,
        "drift_ppm": drift_ppm,
        "drift_end": drift_end,
    }


def _verdict(cameras, tolerance) -> tuple[str, dict]:
    """Verdict calculé + raisons par caméra (jamais revendiqué)."""
    reasons = {}
    for cam in cameras:
        cam_reasons = []
        if cam["confidence"] < SAFE_MIN_CONFIDENCE:
            cam_reasons.append("low_confidence")
        if abs(cam["drift_end"]) > tolerance:
            cam_reasons.append("drift_exceeds_tolerance")
        if cam_reasons:
            reasons[cam["camera_id"]] = cam_reasons
    return ("uncertain" if reasons else "safe"), reasons


def _canonical_id(reference_id, tolerance, cameras) -> str:
    """Identifiant déterministe du contenu normalisé (ordre libre)."""
    canonical = {
        "schema": SCHEMA,
        "reference_camera_id": reference_id,
        "tolerance_seconds": _emit(tolerance),
        "cameras": [
            {
                "camera_id": cam["camera_id"],
                "offset_seconds": _emit(cam["offset"]),
                "duration_seconds": _emit(cam["duration"]),
                "confidence": _emit(cam["confidence"]),
                "method": cam["method"],
                "drift_ppm": _emit(cam["drift_ppm"]),
            }
            for cam in sorted(cameras, key=lambda c: c["camera_id"])
        ],
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def propose_sync(request) -> dict:
    """Valide une demande et retourne une proposition NON appliquée."""
    _check_keys(request, _REQUEST_KEYS,
                {"schema", "reference_camera_id", "tolerance_seconds", "cameras"},
                "request")
    if request["schema"] != SCHEMA:
        _fail("unknown_schema", f"schema doit être {SCHEMA}")
    tolerance = _rational(request["tolerance_seconds"], "tolerance_seconds")
    if tolerance <= 0 or tolerance > MAX_TOLERANCE_SECONDS:
        _fail("tolerance_out_of_bounds", "tolerance_seconds hors (0, 60]")

    raw_cameras = request["cameras"]
    if not isinstance(raw_cameras, list):
        _fail("not_a_list", "cameras doit être une liste")
    if not MIN_CAMERAS <= len(raw_cameras) <= MAX_CAMERAS:
        _fail("camera_count_out_of_bounds",
              f"cameras : {MIN_CAMERAS} à {MAX_CAMERAS} caméras exigées")
    cameras = [_parse_camera(raw, i) for i, raw in enumerate(raw_cameras)]

    ids = [cam["camera_id"] for cam in cameras]
    if len(set(ids)) != len(ids):
        _fail("duplicate_camera", "camera_id dupliqué")
    reference_id = request["reference_camera_id"]
    if reference_id not in ids:
        _fail("unknown_reference", "reference_camera_id absent des caméras")
    reference = cameras[ids.index(reference_id)]
    if reference["offset"] != 0:
        _fail("reference_offset_not_zero",
              "l'offset de la caméra de référence doit être exactement 0")

    window_start = max(cam["offset"] for cam in cameras)
    window_end = min(cam["offset"] + cam["duration"] for cam in cameras)
    if window_end <= window_start:
        _fail("no_common_overlap",
              "aucune fenêtre commune à toutes les caméras")

    verdict, reasons = _verdict(cameras, tolerance)
    claimed = request.get("claimed_verdict")
    if claimed is not None:
        if claimed not in VERDICTS:
            _fail("unknown_verdict", f"claimed_verdict hors {VERDICTS}")
        if claimed == "safe" and verdict != "safe":
            _fail("unsafe_claimed_safe",
                  "verdict « safe » revendiqué alors que le calcul donne "
                  f"« uncertain » : {reasons}")

    return {
        "schema": PROPOSAL_SCHEMA,
        "proposal_id": _canonical_id(reference_id, tolerance, cameras),
        "applied": False,
        "requires_approved_plan": True,
        "reference_camera_id": reference_id,
        "tolerance_seconds": _emit(tolerance),
        "verdict": verdict,
        "uncertainty_reasons": reasons,
        "common_window": {
            "start_seconds": _emit(window_start),
            "end_seconds": _emit(window_end),
            "duration_seconds": _emit(window_end - window_start),
        },
        "cameras": [
            {
                "camera_id": cam["camera_id"],
                "method": cam["method"],
                "offset_seconds": _emit(cam["offset"]),
                "duration_seconds": _emit(cam["duration"]),
                "confidence": _emit(cam["confidence"]),
                "drift_ppm": _emit(cam["drift_ppm"]),
                "drift_end_seconds": _emit(cam["drift_end"]),
                "drift_correction_ppm": _emit(-cam["drift_ppm"]),
            }
            for cam in cameras
        ],
    }


def _reparse_proposal(proposal):
    """Revalide une proposition et prouve qu'elle n'a pas été altérée."""
    if not isinstance(proposal, dict):
        _fail("not_an_object", "proposal doit être un objet")
    if proposal.get("schema") != PROPOSAL_SCHEMA:
        _fail("unknown_schema", f"proposal.schema doit être {PROPOSAL_SCHEMA}")
    if proposal.get("applied") is not False:
        _fail("proposal_already_applied",
              "seule une proposition non appliquée peut être appliquée")
    # Reconstruire la demande équivalente et re-proposer : l'id et le
    # verdict recalculés doivent coïncider exactement avec ceux émis.
    try:
        request = {
            "schema": SCHEMA,
            "reference_camera_id": proposal["reference_camera_id"],
            "tolerance_seconds": proposal["tolerance_seconds"],
            "cameras": [
                {
                    "camera_id": cam["camera_id"],
                    "offset_seconds": cam["offset_seconds"],
                    "duration_seconds": cam["duration_seconds"],
                    "confidence": cam["confidence"],
                    "method": cam["method"],
                    "drift_ppm": cam["drift_ppm"],
                }
                for cam in proposal["cameras"]
            ],
        }
    except (KeyError, TypeError) as exc:
        _fail("malformed_proposal", f"proposition incomplète : {exc}")
    fresh = propose_sync(request)
    if fresh["proposal_id"] != proposal.get("proposal_id"):
        _fail("proposal_tampered", "proposal_id incohérent avec le contenu")
    if fresh["verdict"] != proposal.get("verdict"):
        _fail("proposal_tampered", "verdict incohérent avec le contenu")
    if fresh["uncertainty_reasons"] != proposal.get("uncertainty_reasons"):
        _fail("proposal_tampered", "raisons d'incertitude incohérentes")
    return fresh


def apply_sync(proposal, plan) -> dict:
    """Application SIMULÉE, uniquement sous plan approuvé concordant.

    Ne modifie ni la proposition ni aucune timeline : retourne un
    nouvel enregistrement décrivant le placement qui serait appliqué.
    """
    fresh = _reparse_proposal(proposal)
    _check_keys(plan, _PLAN_KEYS,
                {"schema", "proposal_id", "decision", "approver",
                 "approved_offsets"}, "plan")
    if plan["schema"] != PLAN_SCHEMA:
        _fail("unknown_schema", f"plan.schema doit être {PLAN_SCHEMA}")
    if plan["proposal_id"] != fresh["proposal_id"]:
        _fail("plan_proposal_mismatch",
              "le plan ne vise pas cette proposition")
    if plan["decision"] != "approved":
        _fail("plan_not_approved", "decision doit être exactement « approved »")
    approver = plan["approver"]
    if not isinstance(approver, str) or not approver.strip() \
            or len(approver) > 128:
        _fail("invalid_approver", "approver doit nommer qui approuve")
    if fresh["verdict"] != "safe" \
            and plan.get("acknowledge_uncertain") is not True:
        _fail("uncertain_not_acknowledged",
              "approuver un verdict « uncertain » exige "
              "acknowledge_uncertain: True")
    approved = plan["approved_offsets"]
    if not isinstance(approved, dict):
        _fail("not_an_object", "plan.approved_offsets doit être un objet")
    expected = {cam["camera_id"]: cam["offset_seconds"]
                for cam in fresh["cameras"]}
    if set(approved) != set(expected):
        _fail("plan_offsets_mismatch",
              "approved_offsets doit couvrir exactement les caméras")
    for camera_id, offset in expected.items():
        got = _rational(approved[camera_id],
                        f"plan.approved_offsets.{camera_id}")
        if got != Fraction(offset["num"], offset["den"]):
            _fail("plan_offsets_mismatch",
                  f"offset approuvé différent pour {camera_id}")

    return {
        "schema": APPLIED_SCHEMA,
        "proposal_id": fresh["proposal_id"],
        "applied": True,
        "simulated": True,
        "verdict": fresh["verdict"],
        "approver": approver,
        "reference_camera_id": fresh["reference_camera_id"],
        "common_window": fresh["common_window"],
        "placements": [
            {
                "camera_id": cam["camera_id"],
                "timeline_start_seconds": cam["offset_seconds"],
                "drift_correction_ppm": cam["drift_correction_ppm"],
            }
            for cam in fresh["cameras"]
        ],
    }
