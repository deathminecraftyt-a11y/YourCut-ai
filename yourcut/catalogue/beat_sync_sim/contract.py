"""Contrat simulé « synchronisation musicale beat-sync IA » — logique pure.

But : définir ce qu'une IA propose pour caler des coupes sur une
grille de beats, et ce qui doit être refusé, AVANT tout branchement
moteur (matrice 540 détection des battements, 541 montage au rythme,
1115 clip musical). Aucune analyse audio réelle : aucun fichier,
aucune forme d'onde, aucun échantillon n'est lu. La grille (BPM,
premier beat, confiance) est DÉCLARÉE par l'appelant — métadonnée,
saisie manuelle ou proposition IA déclarée — et le contrat ne fait
que la valider, calculer les coupes calées et borner le déplacement.
Il ne prouve jamais que la grille correspond à la musique réelle.

Exactitude : durées, BPM, tolérance, confiance et temps de coupe
sont des rationnels exacts ``{"num": int, "den": int}``
(``fractions.Fraction`` en interne). Aucun float accepté en entrée
(un float n'est pas exact ; NaN/Inf refusés par construction),
aucun float en sortie. La période vaut exactement ``60 / BPM`` :
à 90 BPM, 2/3 s, jamais 0,666…

Règles fail-closed :
- schéma versionné obligatoire, clés inconnues refusées partout
  (une clé ``audio_path``/``waveform``/``samples`` est donc refusée,
  de même qu'une méthode ``audio_analysis`` : hors ensemble fermé) ;
- grille déclarée canonique : BPM rationnel dans [20, 300],
  ``first_beat`` dans [0, période), 1 à 12 beats par mesure,
  confiance rationnelle dans [0, 1], méthode dans un ensemble fermé ;
- coupes bornées : 1 à 512 coupes, identifiants uniques, temps
  d'origine strictement croissants et strictement dans la timeline,
  déplacement de calage <= tolérance déclarée (elle-même <=
  demi-période, sinon le beat visé est ambigu), coupe calée
  strictement dans la timeline (jamais sur un bord), espacement
  entre coupes calées >= espacement minimal déclaré. Tout refus
  est total : aucune proposition partielle n'est émise ;
- mode ``nearest`` exactement à mi-chemin entre deux beats =
  refus (``ambiguous_nearest_beat``) plutôt qu'un choix arbitraire ;
  mode ``exact`` hors beat = refus ;
- verdict calculé, jamais revendiqué : ``safe`` seulement si la
  confiance déclarée est >= 9/10. Revendiquer ``safe`` en dessous
  fait échouer toute la demande (``unsafe_claimed_safe``) ;
- aperçu d'abord : ``propose_beat_sync`` retourne ``applied:
  False``, l'aperçu avant/après de chaque coupe et les opérations
  d'annulation (undo) qui restaureraient les temps d'origine.
  ``apply_beat_sync`` exige un plan approuvé concordant exactement
  (même ``proposal_id``, mêmes temps calés rationnels, approbateur
  nommé ; verdict ``uncertain`` à reconnaître explicitement) et
  reste simulée. ``undo_beat_sync`` exige de même une décision
  d'annulation explicite concordant avec l'enregistrement appliqué
  et retourne les temps d'origine restaurés, en simulation.

Les ``proposal_id``/``undo_id`` sont des SHA-256 du contenu
normalisé : ils détectent une altération accidentelle ou incohérente,
ce ne sont pas des signatures (aucun secret) — l'autorisation reste
le plan approuvé, à composer avec les prototypes d'approbation.

Voir docs/catalogue/beat-sync-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from fractions import Fraction

SCHEMA = "yourcut.beat-sync/1"
PROPOSAL_SCHEMA = "yourcut.beat-sync-proposal/1"
PLAN_SCHEMA = "yourcut.beat-sync-plan/1"
APPLIED_SCHEMA = "yourcut.beat-sync-applied/1"
UNDO_SCHEMA = "yourcut.beat-sync-undo/1"
UNDO_PLAN_SCHEMA = "yourcut.beat-sync-undo-plan/1"
UNDONE_SCHEMA = "yourcut.beat-sync-undone/1"

MIN_CUTS = 1
MAX_CUTS = 512
# Bornes dures : au-delà, la donnée est absurde, pas « extrême ».
MAX_DURATION_SECONDS = Fraction(86400)        # 24 h
MIN_BPM = Fraction(20)
MAX_BPM = Fraction(300)
MIN_BEATS_PER_BAR = 1
MAX_BEATS_PER_BAR = 12
MAX_BEATS = 100_000       # grille matérialisable en aval ; sinon découper
MAX_MIN_SPACING_SECONDS = Fraction(3600)
MAX_DENOMINATOR = 10 ** 9                     # résolution ns / échantillon 192 kHz
MAX_NUMERATOR = 10 ** 18
SAFE_MIN_CONFIDENCE = Fraction(9, 10)

# Ensemble fermé : la grille est déclarée, jamais mesurée ici.
# "audio_analysis"/"waveform" sont donc refusés comme inconnus.
METHODS = ("manual", "metadata", "ai_declared")
SNAP_MODES = ("nearest", "previous", "next", "exact")
VERDICTS = ("safe", "uncertain")

_CUT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REQUEST_KEYS = {
    "schema", "timeline_duration_seconds", "grid",
    "snap_tolerance_seconds", "min_cut_spacing_seconds", "cuts",
    "claimed_verdict",
}
_GRID_KEYS = {
    "bpm", "first_beat_seconds", "beats_per_bar", "confidence", "method",
}
_CUT_KEYS = {"cut_id", "at_seconds", "mode"}
_PLAN_KEYS = {
    "schema", "proposal_id", "decision", "approver",
    "approved_cuts", "acknowledge_uncertain",
}
_APPLIED_KEYS = {
    "schema", "proposal_id", "applied", "simulated", "verdict",
    "approver", "timeline_duration_seconds", "min_cut_spacing_seconds",
    "cuts", "undo",
}
_APPLIED_CUT_KEYS = {"cut_id", "at_seconds"}
_UNDO_KEYS = {"schema", "proposal_id", "undo_id", "operations"}
_UNDO_OP_KEYS = {"cut_id", "from_seconds", "to_seconds"}
_UNDO_PLAN_KEYS = {"schema", "proposal_id", "undo_id", "decision", "approver"}
_RATIONAL_KEYS = {"num", "den"}


class BeatSyncError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise BeatSyncError(code, message)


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


def _approver(value, what="approver") -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        _fail("invalid_approver", f"{what} doit nommer qui décide")
    return value


def _parse_grid(raw) -> dict:
    _check_keys(raw, _GRID_KEYS, _GRID_KEYS, "grid")
    bpm = _rational(raw["bpm"], "grid.bpm")
    if bpm < MIN_BPM or bpm > MAX_BPM:
        _fail("bpm_out_of_bounds", "grid.bpm hors [20, 300]")
    period = Fraction(60) / bpm
    first_beat = _rational(raw["first_beat_seconds"], "grid.first_beat_seconds")
    if first_beat < 0 or first_beat >= period:
        _fail("first_beat_out_of_bounds",
              "grid.first_beat_seconds doit être dans [0, période) "
              "(grille canonique, pas de normalisation silencieuse)")
    beats_per_bar = raw["beats_per_bar"]
    if isinstance(beats_per_bar, bool) or not isinstance(beats_per_bar, int) \
            or not MIN_BEATS_PER_BAR <= beats_per_bar <= MAX_BEATS_PER_BAR:
        _fail("beats_per_bar_out_of_bounds",
              "grid.beats_per_bar doit être un entier dans [1, 12]")
    confidence = _rational(raw["confidence"], "grid.confidence")
    if confidence < 0 or confidence > 1:
        _fail("confidence_out_of_bounds", "grid.confidence hors [0, 1]")
    method = raw["method"]
    if method not in METHODS:
        _fail("unknown_method",
              f"grid.method hors ensemble fermé {METHODS} : la grille est "
              "déclarée, aucune analyse audio n'est faite ni revendiquée ici")
    return {
        "bpm": bpm, "period": period, "first_beat": first_beat,
        "beats_per_bar": beats_per_bar, "confidence": confidence,
        "method": method,
    }


def _parse_cuts(raw_cuts, duration) -> list:
    if not isinstance(raw_cuts, list):
        _fail("not_a_list", "cuts doit être une liste")
    if not MIN_CUTS <= len(raw_cuts) <= MAX_CUTS:
        _fail("cut_count_out_of_bounds",
              f"cuts : {MIN_CUTS} à {MAX_CUTS} coupes exigées")
    cuts = []
    for index, raw in enumerate(raw_cuts):
        what = f"cuts[{index}]"
        _check_keys(raw, _CUT_KEYS, _CUT_KEYS, what)
        cut_id = raw["cut_id"]
        if not isinstance(cut_id, str) or not _CUT_ID_RE.match(cut_id):
            _fail("invalid_cut_id", f"{what}.cut_id invalide")
        at = _rational(raw["at_seconds"], f"{what}.at_seconds")
        if at <= 0 or at >= duration:
            _fail("cut_out_of_bounds",
                  f"{what}.at_seconds doit être strictement dans la timeline")
        mode = raw["mode"]
        if mode not in SNAP_MODES:
            _fail("unknown_snap_mode", f"{what}.mode hors ensemble fermé {SNAP_MODES}")
        cuts.append({"cut_id": cut_id, "at": at, "mode": mode})
    ids = [cut["cut_id"] for cut in cuts]
    if len(set(ids)) != len(ids):
        _fail("duplicate_cut", "cut_id dupliqué")
    for prev, cur in zip(cuts, cuts[1:]):
        if cur["at"] <= prev["at"]:
            _fail("cuts_not_strictly_increasing",
                  "les temps d'origine doivent être strictement croissants "
                  "(aucun réordonnancement silencieux)")
    return cuts


def _snap(cut, grid, tolerance, duration) -> dict:
    """Cale une coupe sur la grille déclarée, ou refuse (total)."""
    rel = (cut["at"] - grid["first_beat"]) / grid["period"]
    mode = cut["mode"]
    if mode == "exact":
        if rel.denominator != 1:
            _fail("exact_cut_off_beat",
                  f"coupe {cut['cut_id']} en mode exact hors beat")
        beat_index = int(rel)
    elif mode == "previous":
        beat_index = math.floor(rel)
    elif mode == "next":
        beat_index = math.ceil(rel)
    else:  # nearest
        floor_index = math.floor(rel)
        frac = rel - floor_index
        if frac == Fraction(1, 2):
            _fail("ambiguous_nearest_beat",
                  f"coupe {cut['cut_id']} exactement à mi-chemin entre "
                  "deux beats : choisir previous/next explicitement")
        beat_index = floor_index if frac < Fraction(1, 2) else floor_index + 1
    snapped = grid["first_beat"] + beat_index * grid["period"]
    shift = snapped - cut["at"]
    if abs(shift) > tolerance:
        _fail("cut_out_of_snap_tolerance",
              f"coupe {cut['cut_id']} : déplacement {shift} s au-delà de "
              f"la tolérance {tolerance} s")
    if snapped <= 0 or snapped >= duration:
        _fail("snapped_cut_out_of_bounds",
              f"coupe {cut['cut_id']} calée sur ou hors un bord de timeline")
    return {
        **cut, "snapped": snapped, "shift": shift,
        "beat_index": beat_index,
        "bar_index": beat_index // grid["beats_per_bar"],
        "beat_in_bar": beat_index % grid["beats_per_bar"],
        "is_downbeat": beat_index % grid["beats_per_bar"] == 0,
    }


def _canonical_id(duration, grid, tolerance, min_spacing, cuts) -> str:
    """Identifiant déterministe du contenu normalisé."""
    canonical = {
        "schema": SCHEMA,
        "timeline_duration_seconds": _emit(duration),
        "grid": {
            "bpm": _emit(grid["bpm"]),
            "first_beat_seconds": _emit(grid["first_beat"]),
            "beats_per_bar": grid["beats_per_bar"],
            "confidence": _emit(grid["confidence"]),
            "method": grid["method"],
        },
        "snap_tolerance_seconds": _emit(tolerance),
        "min_cut_spacing_seconds": _emit(min_spacing),
        "cuts": [
            {"cut_id": cut["cut_id"], "at_seconds": _emit(cut["at"]),
             "mode": cut["mode"]}
            for cut in cuts
        ],
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def propose_beat_sync(request) -> dict:
    """Valide une demande et retourne un APERÇU non appliqué.

    L'aperçu contient, par coupe, temps d'origine, temps calé,
    déplacement signé exact et position dans la grille, plus les
    opérations d'undo qui restaureraient les temps d'origine.
    """
    _check_keys(request, _REQUEST_KEYS,
                {"schema", "timeline_duration_seconds", "grid",
                 "snap_tolerance_seconds", "min_cut_spacing_seconds", "cuts"},
                "request")
    if request["schema"] != SCHEMA:
        _fail("unknown_schema", f"schema doit être {SCHEMA}")
    duration = _rational(request["timeline_duration_seconds"],
                         "timeline_duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds",
              "timeline_duration_seconds hors (0, 24 h]")
    grid = _parse_grid(request["grid"])
    tolerance = _rational(request["snap_tolerance_seconds"],
                          "snap_tolerance_seconds")
    if tolerance <= 0 or tolerance > grid["period"] / 2:
        _fail("tolerance_out_of_bounds",
              "snap_tolerance_seconds hors (0, demi-période] : au-delà, "
              "le beat visé est ambigu")
    min_spacing = _rational(request["min_cut_spacing_seconds"],
                            "min_cut_spacing_seconds")
    if min_spacing <= 0 or min_spacing > MAX_MIN_SPACING_SECONDS:
        _fail("min_spacing_out_of_bounds",
              "min_cut_spacing_seconds hors (0, 3600]")
    cuts = _parse_cuts(request["cuts"], duration)

    # Nombre de beats dans [0, durée], sans énumérer la grille.
    if grid["first_beat"] > duration:
        beat_count = 0
    else:
        beat_count = int((duration - grid["first_beat"]) // grid["period"]) + 1
    if beat_count == 0:
        _fail("no_beats_in_timeline",
              "aucun beat de la grille déclarée dans la timeline")
    if beat_count > MAX_BEATS:
        _fail("grid_too_dense",
              f"grille de {beat_count} beats au-delà de {MAX_BEATS} : "
              "découper la timeline")

    snapped_cuts = [_snap(cut, grid, tolerance, duration) for cut in cuts]
    for prev, cur in zip(snapped_cuts, snapped_cuts[1:]):
        if cur["snapped"] - prev["snapped"] < min_spacing:
            _fail("snapped_spacing_too_small",
                  f"coupes {prev['cut_id']}/{cur['cut_id']} calées à moins "
                  "de l'espacement minimal déclaré")

    verdict = "safe" if grid["confidence"] >= SAFE_MIN_CONFIDENCE else "uncertain"
    claimed = request.get("claimed_verdict")
    if claimed is not None:
        if claimed not in VERDICTS:
            _fail("unknown_verdict", f"claimed_verdict hors {VERDICTS}")
        if claimed == "safe" and verdict != "safe":
            _fail("unsafe_claimed_safe",
                  "verdict « safe » revendiqué alors que la confiance "
                  f"déclarée {grid['confidence']} est < 9/10")

    last_beat = grid["first_beat"] + (beat_count - 1) * grid["period"]
    return {
        "schema": PROPOSAL_SCHEMA,
        "proposal_id": _canonical_id(duration, grid, tolerance, min_spacing, cuts),
        "applied": False,
        "requires_approved_plan": True,
        "verdict": verdict,
        "uncertainty_reasons": [] if verdict == "safe" else ["low_confidence"],
        "timeline_duration_seconds": _emit(duration),
        "snap_tolerance_seconds": _emit(tolerance),
        "min_cut_spacing_seconds": _emit(min_spacing),
        "grid": {
            "bpm": _emit(grid["bpm"]),
            "period_seconds": _emit(grid["period"]),
            "first_beat_seconds": _emit(grid["first_beat"]),
            "beats_per_bar": grid["beats_per_bar"],
            "confidence": _emit(grid["confidence"]),
            "method": grid["method"],
            "beat_count": beat_count,
            "last_beat_seconds": _emit(last_beat),
            "downbeat_count": -(-beat_count // grid["beats_per_bar"]),
        },
        "preview": {
            "cuts": [
                {
                    "cut_id": cut["cut_id"],
                    "mode": cut["mode"],
                    "original_seconds": _emit(cut["at"]),
                    "snapped_seconds": _emit(cut["snapped"]),
                    "shift_seconds": _emit(cut["shift"]),
                    "beat_index": cut["beat_index"],
                    "bar_index": cut["bar_index"],
                    "beat_in_bar": cut["beat_in_bar"],
                    "is_downbeat": cut["is_downbeat"],
                }
                for cut in snapped_cuts
            ],
            "summary": {
                "cut_count": len(snapped_cuts),
                "moved_count": sum(1 for c in snapped_cuts if c["shift"] != 0),
                "downbeat_cut_count": sum(1 for c in snapped_cuts
                                          if c["is_downbeat"]),
                "max_abs_shift_seconds": _emit(
                    max(abs(c["shift"]) for c in snapped_cuts)),
            },
        },
        # Undo en ordre inverse d'exécution : restaurer chaque temps
        # d'origine depuis son temps calé.
        "undo_operations": [
            {
                "cut_id": cut["cut_id"],
                "from_seconds": _emit(cut["snapped"]),
                "to_seconds": _emit(cut["at"]),
            }
            for cut in reversed(snapped_cuts)
        ],
    }


def _reparse_proposal(proposal) -> dict:
    """Revalide une proposition et prouve qu'elle n'a pas été altérée.

    Reconstruit la demande équivalente, re-propose, et exige
    l'égalité complète : tout champ altéré, ajouté ou retiré
    (aperçu, verdict, undo…) est un refus.
    """
    if not isinstance(proposal, dict):
        _fail("not_an_object", "proposal doit être un objet")
    if proposal.get("schema") != PROPOSAL_SCHEMA:
        _fail("unknown_schema", f"proposal.schema doit être {PROPOSAL_SCHEMA}")
    if proposal.get("applied") is not False:
        _fail("proposal_already_applied",
              "seule une proposition non appliquée peut être appliquée")
    try:
        request = {
            "schema": SCHEMA,
            "timeline_duration_seconds": proposal["timeline_duration_seconds"],
            "grid": {
                "bpm": proposal["grid"]["bpm"],
                "first_beat_seconds": proposal["grid"]["first_beat_seconds"],
                "beats_per_bar": proposal["grid"]["beats_per_bar"],
                "confidence": proposal["grid"]["confidence"],
                "method": proposal["grid"]["method"],
            },
            "snap_tolerance_seconds": proposal["snap_tolerance_seconds"],
            "min_cut_spacing_seconds": proposal["min_cut_spacing_seconds"],
            "cuts": [
                {"cut_id": cut["cut_id"],
                 "at_seconds": cut["original_seconds"],
                 "mode": cut["mode"]}
                for cut in proposal["preview"]["cuts"]
            ],
        }
    except (KeyError, TypeError) as exc:
        _fail("malformed_proposal", f"proposition incomplète : {exc}")
    fresh = propose_beat_sync(request)
    if fresh != proposal:
        _fail("proposal_tampered",
              "la proposition ne coïncide pas avec son contenu recalculé")
    return fresh


def _undo_id(proposal_id, operations) -> str:
    blob = json.dumps(
        {"schema": UNDO_SCHEMA, "proposal_id": proposal_id,
         "operations": operations},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def apply_beat_sync(proposal, plan) -> dict:
    """Application SIMULÉE, uniquement sous plan approuvé concordant.

    Ne modifie ni la proposition ni aucune timeline : retourne un
    enregistrement décrivant les coupes qui seraient calées, avec
    le bloc undo qui permettrait de restaurer les temps d'origine.
    """
    fresh = _reparse_proposal(proposal)
    _check_keys(plan, _PLAN_KEYS,
                {"schema", "proposal_id", "decision", "approver",
                 "approved_cuts"}, "plan")
    if plan["schema"] != PLAN_SCHEMA:
        _fail("unknown_schema", f"plan.schema doit être {PLAN_SCHEMA}")
    if plan["proposal_id"] != fresh["proposal_id"]:
        _fail("plan_proposal_mismatch",
              "le plan ne vise pas cette proposition")
    if plan["decision"] != "approved":
        _fail("plan_not_approved", "decision doit être exactement « approved »")
    approver = _approver(plan["approver"])
    if fresh["verdict"] != "safe" \
            and plan.get("acknowledge_uncertain") is not True:
        _fail("uncertain_not_acknowledged",
              "approuver un verdict « uncertain » exige "
              "acknowledge_uncertain: True")
    approved = plan["approved_cuts"]
    if not isinstance(approved, dict):
        _fail("not_an_object", "plan.approved_cuts doit être un objet")
    expected = {cut["cut_id"]: cut["snapped_seconds"]
                for cut in fresh["preview"]["cuts"]}
    if set(approved) != set(expected):
        _fail("plan_cuts_mismatch",
              "approved_cuts doit couvrir exactement les coupes")
    for cut_id, snapped in expected.items():
        got = _rational(approved[cut_id], f"plan.approved_cuts.{cut_id}")
        if got != Fraction(snapped["num"], snapped["den"]):
            _fail("plan_cuts_mismatch",
                  f"temps calé approuvé différent pour {cut_id}")

    operations = fresh["undo_operations"]
    return {
        "schema": APPLIED_SCHEMA,
        "proposal_id": fresh["proposal_id"],
        "applied": True,
        "simulated": True,
        "verdict": fresh["verdict"],
        "approver": approver,
        "timeline_duration_seconds": fresh["timeline_duration_seconds"],
        "min_cut_spacing_seconds": fresh["min_cut_spacing_seconds"],
        "cuts": [
            {"cut_id": cut["cut_id"], "at_seconds": cut["snapped_seconds"]}
            for cut in fresh["preview"]["cuts"]
        ],
        "undo": {
            "schema": UNDO_SCHEMA,
            "proposal_id": fresh["proposal_id"],
            "undo_id": _undo_id(fresh["proposal_id"], operations),
            "operations": operations,
        },
    }


def undo_beat_sync(applied, undo_plan) -> dict:
    """Annulation SIMULÉE d'un enregistrement appliqué.

    Exige une décision « undo » explicite concordant exactement
    (proposal_id + undo_id + décideur nommé) et revalide la
    cohérence interne de l'enregistrement avant de retourner les
    temps d'origine restaurés, en ordre de timeline.
    """
    _check_keys(applied, _APPLIED_KEYS, _APPLIED_KEYS, "applied")
    if applied["schema"] != APPLIED_SCHEMA:
        _fail("unknown_schema", f"applied.schema doit être {APPLIED_SCHEMA}")
    if applied["applied"] is not True or applied["simulated"] is not True:
        _fail("not_applied_record",
              "seul un enregistrement appliqué (simulé) peut être annulé")
    if applied["verdict"] not in VERDICTS:
        _fail("unknown_verdict", f"applied.verdict hors {VERDICTS}")
    _approver(applied["approver"], "applied.approver")
    duration = _rational(applied["timeline_duration_seconds"],
                         "applied.timeline_duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", "applied durée hors (0, 24 h]")
    min_spacing = _rational(applied["min_cut_spacing_seconds"],
                            "applied.min_cut_spacing_seconds")
    if min_spacing <= 0 or min_spacing > MAX_MIN_SPACING_SECONDS:
        _fail("min_spacing_out_of_bounds", "applied espacement hors (0, 3600]")

    raw_cuts = applied["cuts"]
    if not isinstance(raw_cuts, list) \
            or not MIN_CUTS <= len(raw_cuts) <= MAX_CUTS:
        _fail("cut_count_out_of_bounds", "applied.cuts hors bornes")
    cuts = {}
    ordered = []
    for index, raw in enumerate(raw_cuts):
        _check_keys(raw, _APPLIED_CUT_KEYS, _APPLIED_CUT_KEYS,
                    f"applied.cuts[{index}]")
        cut_id = raw["cut_id"]
        if not isinstance(cut_id, str) or not _CUT_ID_RE.match(cut_id):
            _fail("invalid_cut_id", f"applied.cuts[{index}].cut_id invalide")
        if cut_id in cuts:
            _fail("duplicate_cut", "applied cut_id dupliqué")
        at = _rational(raw["at_seconds"], f"applied.cuts[{index}].at_seconds")
        if at <= 0 or at >= duration:
            _fail("cut_out_of_bounds", "applied coupe hors timeline")
        cuts[cut_id] = at
        ordered.append(at)
    for prev, cur in zip(ordered, ordered[1:]):
        if cur - prev < min_spacing:
            _fail("snapped_spacing_too_small",
                  "applied coupes sous l'espacement minimal")

    undo = applied["undo"]
    _check_keys(undo, _UNDO_KEYS, _UNDO_KEYS, "applied.undo")
    if undo["schema"] != UNDO_SCHEMA:
        _fail("unknown_schema", f"applied.undo.schema doit être {UNDO_SCHEMA}")
    if undo["proposal_id"] != applied["proposal_id"]:
        _fail("undo_proposal_mismatch",
              "le bloc undo ne vise pas cet enregistrement")
    operations = undo["operations"]
    if not isinstance(operations, list) or len(operations) != len(cuts):
        _fail("undo_operations_mismatch",
              "les opérations undo doivent couvrir exactement les coupes")
    restored = {}
    for index, raw in enumerate(operations):
        _check_keys(raw, _UNDO_OP_KEYS, _UNDO_OP_KEYS,
                    f"applied.undo.operations[{index}]")
        cut_id = raw["cut_id"]
        if cut_id not in cuts or cut_id in restored:
            _fail("undo_operations_mismatch",
                  "opération undo pour une coupe inconnue ou dupliquée")
        from_at = _rational(raw["from_seconds"],
                            f"applied.undo.operations[{index}].from_seconds")
        to_at = _rational(raw["to_seconds"],
                          f"applied.undo.operations[{index}].to_seconds")
        if from_at != cuts[cut_id]:
            _fail("undo_operations_mismatch",
                  f"undo {cut_id} : from_seconds différent du temps appliqué")
        if to_at <= 0 or to_at >= duration:
            _fail("cut_out_of_bounds", f"undo {cut_id} : cible hors timeline")
        restored[cut_id] = to_at
    if _undo_id(applied["proposal_id"], operations) != undo["undo_id"]:
        _fail("undo_tampered", "undo_id incohérent avec les opérations")
    # Les temps d'origine n'étaient tenus qu'à être strictement
    # croissants (l'espacement minimal ne borne que les coupes
    # calées) : exiger davantage ici refuserait un undo légitime.
    restored_ordered = sorted(restored.items(), key=lambda item: item[1])
    for (_, prev), (_, cur) in zip(restored_ordered, restored_ordered[1:]):
        if cur <= prev:
            _fail("undo_operations_mismatch",
                  "temps restaurés non strictement croissants")

    _check_keys(undo_plan, _UNDO_PLAN_KEYS, _UNDO_PLAN_KEYS, "undo_plan")
    if undo_plan["schema"] != UNDO_PLAN_SCHEMA:
        _fail("unknown_schema", f"undo_plan.schema doit être {UNDO_PLAN_SCHEMA}")
    if undo_plan["proposal_id"] != applied["proposal_id"] \
            or undo_plan["undo_id"] != undo["undo_id"]:
        _fail("undo_plan_mismatch",
              "le plan d'annulation ne vise pas cet enregistrement")
    if undo_plan["decision"] != "undo":
        _fail("undo_not_decided", "decision doit être exactement « undo »")
    decider = _approver(undo_plan["approver"], "undo_plan.approver")

    return {
        "schema": UNDONE_SCHEMA,
        "proposal_id": applied["proposal_id"],
        "undo_id": undo["undo_id"],
        "undone": True,
        "simulated": True,
        "verdict": applied["verdict"],
        "approver": decider,
        "restored_cuts": [
            {"cut_id": cut_id, "at_seconds": _emit(at)}
            for cut_id, at in restored_ordered
        ],
    }
