"""Contrat simulé « détection scènes / silences » — logique pure.

But : définir, avant tout branchement moteur, ce qu'une IA peut
demander et recevoir pour la détection de scènes (moteur local type
PySceneDetect, processus séparé) et de silences (moteur local type
FFmpeg ``silencedetect``), et comment une proposition de coupes reste
**jamais appliquée sans plan approuvé**.

Ce prototype n'exécute aucun moteur, ne lit aucun média, n'ouvre aucun
fichier : l'entrée est un ``asset_id`` opaque plus des signaux
synthétiques (scores d'image, niveaux audio) fournis par l'appelant.
La détection ci-dessous est une référence déterministe sur ces
signaux, pas une mesure de précision réelle.

Règles fail-closed :
- ``asset_id`` seulement : aucun chemin, aucune URL, aucune clé
  ``path``/``url``/``file`` (schéma fermé, clés inconnues refusées) ;
- seuils typés (dataclasses gelées) et bornés par méthode ; aucun
  défaut implicite, tout seuil est déclaré explicitement ;
- NaN/±Inf, booléens, chaînes numériques, durée négative/nulle,
  seuil hors bornes = refus de toute la demande, jamais de valeur
  « corrigée » en silence ;
- segments monotones, sans chevauchement invalide au sein d'un même
  type (un silence peut recouvrir une scène : types différents),
  bornés par [0, durée], confiance dans [0, 1] ;
- proposition de coupes : ``applied`` vaut toujours ``False`` ici ;
  ``apply_cut_proposal`` refuse sans plan approuvé correspondant
  exactement à la proposition (id + asset), et même alors ne fait que
  décrire les opérations (simulation, aucune timeline touchée).

Sémantique des signaux (simulée, à confirmer par les moteurs réels) :
- ``frame_scores`` : paires [t, score] ; une coupe de scène est
  proposée à t si score >= seuil et si t est à au moins
  ``min_scene_len_s`` de la coupe précédente (et 0 < t < durée) ;
- ``audio_levels_db`` : paires [t, dB] en maintien d'échantillon
  (la valeur vaut jusqu'à l'échantillon suivant, le dernier jusqu'à
  la fin) ; un silence est une suite d'échantillons <= ``noise_db``
  dont la durée maintenue atteint ``min_silence_s``.
Confiances simulées, non calibrées : scène = score/(score+seuil) ;
silence = 0,5 + marge_dB/40 + bonus durée plafonné, bornée à 0,99.
Voir docs/catalogue/scenes-silences-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass

SCHEMA = "yourcut.scenes-silences/1"
RESULT_SCHEMA = "yourcut.scenes-silences-result/1"
PROPOSAL_SCHEMA = "yourcut.cut-proposal/1"
APPROVED_PLAN_SCHEMA = "yourcut.approved-plan/1"

MAX_DURATION_S = 43200.0          # 12 h
MAX_SAMPLES = 20000               # par signal
MAX_SEGMENTS = 5000               # par type
SCORE_MAX = 1000.0                # score d'image synthétique
DB_MIN, DB_MAX = -120.0, 12.0     # niveau audio synthétique

# Bornes de seuil par méthode de détection de scènes (simulées,
# inspirées des ordres de grandeur PySceneDetect, non vérifiées
# contre le moteur réel).
SCENE_METHODS = {
    "content": (1.0, 100.0),
    "adaptive": (0.5, 20.0),
    "threshold": (1.0, 255.0),
}
MIN_SCENE_LEN_BOUNDS = (0.1, 120.0)
NOISE_DB_BOUNDS = (-90.0, -1.0)
MIN_SILENCE_BOUNDS = (0.05, 120.0)
PAD_BOUNDS = (0.0, 5.0)
MIN_CUT_BOUNDS = (0.05, 60.0)

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_KEYS = {"schema", "asset_id", "duration_s", "scene", "silence",
                 "confidence_min", "frame_scores", "audio_levels_db"}
_SCENE_KEYS = {"method", "threshold", "min_scene_len_s"}
_SILENCE_KEYS = {"noise_db", "min_silence_s"}
_SEGMENT_KEYS = {"kind", "start_s", "end_s", "confidence"}
_PROPOSAL_OPTION_KEYS = {"pad_s", "min_cut_s", "include_scene_splits"}
_PLAN_KEYS = {"schema", "plan_id", "asset_id", "proposal_id", "approved"}


class DetectionContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise DetectionContractError(code, message)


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


def _bounded(value, bounds, what):
    number = _finite_number(value, "threshold_invalid", what)
    lo, hi = bounds
    if not lo <= number <= hi:
        _refuse("threshold_out_of_bounds",
                f"{what}: {number} hors [{lo}, {hi}]")
    return number


def validate_asset_id(asset_id):
    """Un asset_id opaque, jamais un chemin ni une URL."""
    if not isinstance(asset_id, str) or not _ASSET_RE.fullmatch(asset_id) \
            or ".." in asset_id:
        _refuse("asset_id_invalid",
                "asset_id: identifiant opaque [A-Za-z0-9._-] attendu, "
                "aucun chemin/URL")
    return asset_id


@dataclass(frozen=True)
class SceneThresholds:
    method: str
    threshold: float
    min_scene_len_s: float

    def __post_init__(self):
        if not isinstance(self.method, str) \
                or self.method not in SCENE_METHODS:
            _refuse("scene_method_unknown",
                    f"scene.method doit être dans {sorted(SCENE_METHODS)}")
        object.__setattr__(self, "threshold", _bounded(
            self.threshold, SCENE_METHODS[self.method], "scene.threshold"))
        object.__setattr__(self, "min_scene_len_s", _bounded(
            self.min_scene_len_s, MIN_SCENE_LEN_BOUNDS,
            "scene.min_scene_len_s"))

    def as_dict(self):
        return {"method": self.method,
                "threshold": _round(self.threshold),
                "min_scene_len_s": _round(self.min_scene_len_s)}


@dataclass(frozen=True)
class SilenceThresholds:
    noise_db: float
    min_silence_s: float

    def __post_init__(self):
        object.__setattr__(self, "noise_db", _bounded(
            self.noise_db, NOISE_DB_BOUNDS, "silence.noise_db"))
        object.__setattr__(self, "min_silence_s", _bounded(
            self.min_silence_s, MIN_SILENCE_BOUNDS,
            "silence.min_silence_s"))

    def as_dict(self):
        return {"noise_db": _round(self.noise_db),
                "min_silence_s": _round(self.min_silence_s)}


def _validate_duration(value):
    duration = _finite_number(value, "duration_invalid", "duration_s")
    if duration <= 0:
        _refuse("duration_invalid",
                f"duration_s: durée strictement positive attendue, "
                f"reçu {duration}")
    if duration > MAX_DURATION_S:
        _refuse("duration_invalid",
                f"duration_s: {duration} > plafond {MAX_DURATION_S}")
    return duration


def _validate_signal(samples, duration, value_bounds, what):
    if not isinstance(samples, (list, tuple)):
        _refuse("signal_invalid", f"{what}: liste de paires [t, valeur]")
    if len(samples) > MAX_SAMPLES:
        _refuse("signal_invalid",
                f"{what}: {len(samples)} échantillons > {MAX_SAMPLES}")
    clean, previous_t = [], None
    for i, sample in enumerate(samples):
        if not isinstance(sample, (list, tuple)) or len(sample) != 2:
            _refuse("signal_invalid", f"{what}[{i}]: paire [t, valeur]")
        t = _finite_number(sample[0], "signal_invalid", f"{what}[{i}].t")
        value = _finite_number(sample[1], "signal_invalid",
                               f"{what}[{i}].valeur")
        if not 0.0 <= t <= duration:
            _refuse("signal_invalid",
                    f"{what}[{i}].t={t} hors [0, {duration}]")
        if previous_t is not None and t <= previous_t:
            _refuse("signal_not_monotone",
                    f"{what}: temps strictement croissants attendus "
                    f"({previous_t} puis {t})")
        lo, hi = value_bounds
        if not lo <= value <= hi:
            _refuse("signal_invalid",
                    f"{what}[{i}].valeur={value} hors [{lo}, {hi}]")
        clean.append((t, value))
        previous_t = t
    return clean


def validate_detection_request(request):
    """Valide et normalise une demande ; refus en bloc si invalide."""
    if not isinstance(request, dict):
        _refuse("request_invalid", "demande: objet attendu")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        _refuse("unknown_keys",
                f"clés inconnues {sorted(unknown, key=repr)} "
                "(asset_id seulement, aucun chemin)")
    if request.get("schema") != SCHEMA:
        _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
    asset_id = validate_asset_id(request.get("asset_id"))
    duration = _validate_duration(request.get("duration_s"))

    scene_raw = request.get("scene")
    if not isinstance(scene_raw, dict) or set(scene_raw) != _SCENE_KEYS:
        _refuse("threshold_invalid",
                f"scene: clés exactement {sorted(_SCENE_KEYS)}")
    scene = SceneThresholds(scene_raw["method"], scene_raw["threshold"],
                            scene_raw["min_scene_len_s"])
    silence_raw = request.get("silence")
    if not isinstance(silence_raw, dict) \
            or set(silence_raw) != _SILENCE_KEYS:
        _refuse("threshold_invalid",
                f"silence: clés exactement {sorted(_SILENCE_KEYS)}")
    silence = SilenceThresholds(silence_raw["noise_db"],
                                silence_raw["min_silence_s"])
    if scene.min_scene_len_s > duration:
        _refuse("threshold_out_of_bounds",
                "scene.min_scene_len_s supérieur à la durée")
    if silence.min_silence_s > duration:
        _refuse("threshold_out_of_bounds",
                "silence.min_silence_s supérieur à la durée")

    confidence_min = _bounded(request.get("confidence_min"), (0.0, 1.0),
                              "confidence_min")
    frame_scores = _validate_signal(request.get("frame_scores"), duration,
                                    (0.0, SCORE_MAX), "frame_scores")
    audio_levels = _validate_signal(request.get("audio_levels_db"),
                                    duration, (DB_MIN, DB_MAX),
                                    "audio_levels_db")
    if not frame_scores and not audio_levels:
        _refuse("signal_invalid",
                "au moins un signal non vide (frame_scores ou "
                "audio_levels_db)")
    return {"asset_id": asset_id, "duration_s": duration, "scene": scene,
            "silence": silence, "confidence_min": confidence_min,
            "frame_scores": frame_scores, "audio_levels_db": audio_levels}


def validate_segments(segments, duration_s):
    """Valide des segments (sortie moteur ou simulée) pour une durée.

    Monotones et sans chevauchement au sein d'un même type ; un
    silence peut recouvrir une scène. Adjacence (fin == début
    suivant) autorisée. Retourne la liste normalisée, triée par
    (type, début) de façon déterministe.
    """
    duration = _validate_duration(duration_s)
    if not isinstance(segments, (list, tuple)):
        _refuse("segment_invalid", "segments: liste attendue")
    if len(segments) > 2 * MAX_SEGMENTS:
        _refuse("segment_invalid", f"trop de segments (> {2 * MAX_SEGMENTS})")
    clean = []
    for i, segment in enumerate(segments):
        if not isinstance(segment, dict) or set(segment) != _SEGMENT_KEYS:
            _refuse("segment_invalid",
                    f"segment {i}: clés exactement {sorted(_SEGMENT_KEYS)}")
        kind = segment["kind"]
        if kind not in ("scene", "silence"):
            _refuse("segment_invalid", f"segment {i}: kind inconnu {kind!r}")
        start = _finite_number(segment["start_s"], "segment_invalid",
                               f"segment {i}.start_s")
        end = _finite_number(segment["end_s"], "segment_invalid",
                             f"segment {i}.end_s")
        confidence = _finite_number(segment["confidence"],
                                    "segment_invalid",
                                    f"segment {i}.confidence")
        if start < 0 or end > duration:
            _refuse("segment_out_of_bounds",
                    f"segment {i}: [{start}, {end}] hors [0, {duration}]")
        if end <= start:
            _refuse("segment_duration_invalid",
                    f"segment {i}: durée négative ou nulle "
                    f"({start} -> {end})")
        if not 0.0 <= confidence <= 1.0:
            _refuse("confidence_out_of_bounds",
                    f"segment {i}: confiance {confidence} hors [0, 1]")
        clean.append({"kind": kind, "start_s": _round(start),
                      "end_s": _round(end),
                      "confidence": _round(confidence)})
    for kind in ("scene", "silence"):
        own = [s for s in clean if s["kind"] == kind]
        if len(own) > MAX_SEGMENTS:
            _refuse("segment_invalid",
                    f"trop de segments {kind} (> {MAX_SEGMENTS})")
        for previous, current in zip(own, own[1:]):
            if current["start_s"] < previous["start_s"]:
                _refuse("segments_not_monotone",
                        f"{kind}: débuts non monotones "
                        f"({previous['start_s']} puis {current['start_s']})")
            if current["start_s"] < previous["end_s"]:
                _refuse("segments_overlap",
                        f"{kind}: chevauchement invalide "
                        f"[{previous['start_s']}, {previous['end_s']}] et "
                        f"[{current['start_s']}, {current['end_s']}]")
    return sorted(clean, key=lambda s: (s["kind"], s["start_s"]))


def _detect_scenes(valid):
    scene, duration = valid["scene"], valid["duration_s"]
    cuts, dropped = [], 0
    last_cut = 0.0
    for t, score in valid["frame_scores"]:
        if score < scene.threshold or not 0.0 < t < duration:
            continue
        if t - last_cut < scene.min_scene_len_s:
            continue
        if duration - t < scene.min_scene_len_s:
            continue  # dernière scène trop courte : pas de coupe
        confidence = score / (score + scene.threshold)
        if confidence < valid["confidence_min"]:
            dropped += 1
            continue
        cuts.append((t, confidence))
        last_cut = t
    bounds = [0.0] + [t for t, _ in cuts] + [duration]
    confidences = [1.0] + [c for _, c in cuts]  # 1re scène : ouverture
    segments = [{"kind": "scene", "start_s": bounds[i],
                 "end_s": bounds[i + 1], "confidence": confidences[i]}
                for i in range(len(bounds) - 1)]
    return segments, dropped


def _detect_silences(valid):
    silence, duration = valid["silence"], valid["duration_s"]
    samples = valid["audio_levels_db"]
    segments, dropped = [], 0
    run_start, run_min_db = None, None
    for i, (t, db) in enumerate(samples):
        end_of_hold = samples[i + 1][0] if i + 1 < len(samples) else duration
        if db <= silence.noise_db:
            if run_start is None:
                run_start, run_min_db = t, db
            else:
                run_min_db = min(run_min_db, db)
            run_end = end_of_hold
            is_last = i + 1 == len(samples)
            if not is_last and samples[i + 1][1] <= silence.noise_db:
                continue
        elif run_start is None:
            continue
        else:
            run_end = t
        # Clôture d'une suite silencieuse [run_start, run_end].
        length = run_end - run_start
        if length >= silence.min_silence_s:
            margin = silence.noise_db - run_min_db
            bonus = min(length / silence.min_silence_s - 1.0, 1.0) * 0.2
            confidence = min(0.5 + margin / 40.0 + bonus, 0.99)
            if confidence < valid["confidence_min"]:
                dropped += 1
            else:
                segments.append({"kind": "silence", "start_s": run_start,
                                 "end_s": run_end,
                                 "confidence": confidence})
        run_start, run_min_db = None, None
    return segments, dropped


def simulate_detection(request):
    """Détection simulée déterministe sur signaux synthétiques.

    Ne touche à aucun média et n'applique rien : le résultat est une
    liste de segments validés, à proposer ensuite en coupes.
    """
    valid = validate_detection_request(request)
    scenes, dropped_scenes = _detect_scenes(valid) \
        if valid["frame_scores"] else ([], 0)
    silences, dropped_silences = _detect_silences(valid) \
        if valid["audio_levels_db"] else ([], 0)
    segments = validate_segments(scenes + silences, valid["duration_s"])
    return {
        "schema": RESULT_SCHEMA,
        "asset_id": valid["asset_id"],
        "duration_s": _round(valid["duration_s"]),
        "thresholds": {"scene": valid["scene"].as_dict(),
                       "silence": valid["silence"].as_dict(),
                       "confidence_min": _round(valid["confidence_min"])},
        "segments": segments,
        "counts": {"scene": len(scenes), "silence": len(silences),
                   "dropped_below_confidence":
                       dropped_scenes + dropped_silences},
        "simulated": True,
        "applied": False,
    }


def _proposal_id(payload):
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    return "prop_" + hashlib.sha256(canonical.encode()).hexdigest()[:32]


def propose_cuts(result, options=None):
    """Proposition de coupes depuis un résultat de détection.

    Retire (en proposition seulement) les silences réduits d'un
    ``pad_s`` de chaque côté ; les coupes de scène deviennent des
    points de division proposés. ``applied`` vaut toujours False :
    l'application exige un plan approuvé (voir apply_cut_proposal).
    """
    if not isinstance(result, dict) \
            or result.get("schema") != RESULT_SCHEMA \
            or result.get("applied") is not False:
        _refuse("result_invalid",
                f"résultat {RESULT_SCHEMA!r} non appliqué attendu")
    asset_id = validate_asset_id(result.get("asset_id"))
    duration = _validate_duration(result.get("duration_s"))
    segments = validate_segments(result.get("segments"), duration)
    options = {} if options is None else options
    if not isinstance(options, dict) \
            or set(options) - _PROPOSAL_OPTION_KEYS:
        _refuse("unknown_keys",
                f"options: clés dans {sorted(_PROPOSAL_OPTION_KEYS)}")
    pad = _bounded(options.get("pad_s", 0.1), PAD_BOUNDS, "pad_s")
    min_cut = _bounded(options.get("min_cut_s", 0.2), MIN_CUT_BOUNDS,
                       "min_cut_s")
    include_splits = options.get("include_scene_splits", True)
    if not isinstance(include_splits, bool):
        _refuse("option_invalid", "include_scene_splits: booléen attendu")

    cuts, skipped = [], []
    for segment in segments:
        if segment["kind"] != "silence":
            continue
        start, end = segment["start_s"] + pad, segment["end_s"] - pad
        if end - start < min_cut:
            skipped.append({"start_s": segment["start_s"],
                            "end_s": segment["end_s"],
                            "reason": "below_min_cut_after_padding"})
            continue
        cuts.append({"kind": "remove_silence", "start_s": _round(start),
                     "end_s": _round(end),
                     "confidence": segment["confidence"]})
    splits = sorted({s["start_s"] for s in segments
                     if s["kind"] == "scene" and s["start_s"] > 0}) \
        if include_splits else []

    keep, cursor = [], 0.0
    for cut in cuts:
        if cut["start_s"] > cursor:
            keep.append({"start_s": _round(cursor),
                         "end_s": cut["start_s"]})
        cursor = max(cursor, cut["end_s"])
    if cursor < duration:
        keep.append({"start_s": _round(cursor), "end_s": _round(duration)})

    payload = {"schema": PROPOSAL_SCHEMA, "asset_id": asset_id,
               "duration_s": _round(duration), "pad_s": _round(pad),
               "min_cut_s": _round(min_cut), "cuts": cuts,
               "scene_splits_s": [_round(t) for t in splits],
               "keep_segments": keep, "skipped": skipped}
    return {**payload, "proposal_id": _proposal_id(payload),
            "status": "pending_approval", "applied": False,
            "requires_approved_plan": True, "simulated": True}


def _validate_proposal_content(proposal):
    """Revalide coupes/divisions même si l'id a été recalculé.

    L'id prouve l'intégrité par rapport à un contenu, pas que ce
    contenu est sain : une proposition forgée de toutes pièces avec
    un id cohérent doit quand même être refusée si ses coupes
    sortent de [0, durée] ou se chevauchent.
    """
    validate_asset_id(proposal.get("asset_id"))
    duration = _validate_duration(proposal.get("duration_s"))
    _bounded(proposal.get("pad_s"), PAD_BOUNDS, "pad_s")
    _bounded(proposal.get("min_cut_s"), MIN_CUT_BOUNDS, "min_cut_s")
    cuts = proposal.get("cuts")
    if not isinstance(cuts, list) or len(cuts) > MAX_SEGMENTS:
        _refuse("proposal_invalid", "cuts: liste bornée attendue")
    previous_end = 0.0
    for i, cut in enumerate(cuts):
        if not isinstance(cut, dict) \
                or set(cut) != {"kind", "start_s", "end_s", "confidence"} \
                or cut["kind"] != "remove_silence":
            _refuse("proposal_invalid", f"cut {i}: forme invalide")
        start = _finite_number(cut["start_s"], "proposal_invalid",
                               f"cut {i}.start_s")
        end = _finite_number(cut["end_s"], "proposal_invalid",
                             f"cut {i}.end_s")
        confidence = _finite_number(cut["confidence"],
                                    "proposal_invalid",
                                    f"cut {i}.confidence")
        if not 0.0 <= start < end <= duration \
                or start < previous_end \
                or not 0.0 <= confidence <= 1.0:
            _refuse("proposal_invalid",
                    f"cut {i}: [{start}, {end}] invalide ou chevauchant")
        previous_end = end
    splits = proposal.get("scene_splits_s")
    if not isinstance(splits, list) or len(splits) > MAX_SEGMENTS:
        _refuse("proposal_invalid", "scene_splits_s: liste bornée")
    previous = 0.0
    for t in splits:
        t = _finite_number(t, "proposal_invalid", "scene_splits_s")
        if not previous < t < duration:
            _refuse("proposal_invalid",
                    f"division {t} hors (0, {duration}) ou non monotone")
        previous = t
    if not isinstance(proposal.get("keep_segments"), list) \
            or not isinstance(proposal.get("skipped"), list):
        _refuse("proposal_invalid", "keep_segments/skipped: listes")


def apply_cut_proposal(proposal, approved_plan):
    """Porte d'application : refuse sans plan approuvé exact.

    Même avec un plan approuvé, ce prototype ne modifie rien : il
    retourne la description des opérations qu'un moteur réel
    appliquerait, avec ``applied`` toujours False (simulation).
    """
    if not isinstance(proposal, dict) \
            or proposal.get("schema") != PROPOSAL_SCHEMA:
        _refuse("proposal_invalid", f"proposition {PROPOSAL_SCHEMA!r}")
    payload = {key: proposal.get(key) for key in
               ("schema", "asset_id", "duration_s", "pad_s", "min_cut_s",
                "cuts", "scene_splits_s", "keep_segments", "skipped")}
    if proposal.get("proposal_id") != _proposal_id(payload):
        _refuse("proposal_tampered",
                "proposal_id incohérent avec le contenu (modifié ?)")
    if proposal.get("applied") is not False:
        _refuse("proposal_invalid", "proposition déjà marquée appliquée")
    _validate_proposal_content(proposal)
    if not isinstance(approved_plan, dict):
        _refuse("plan_not_approved",
                "aucun plan approuvé : proposition jamais appliquée")
    if set(approved_plan) != _PLAN_KEYS \
            or approved_plan.get("schema") != APPROVED_PLAN_SCHEMA:
        _refuse("plan_not_approved",
                f"plan {APPROVED_PLAN_SCHEMA!r} avec clés "
                f"{sorted(_PLAN_KEYS)} attendu")
    if approved_plan.get("approved") is not True:
        _refuse("plan_not_approved", "plan non approuvé (approved != true)")
    if approved_plan.get("proposal_id") != proposal["proposal_id"] \
            or approved_plan.get("asset_id") != proposal["asset_id"]:
        _refuse("plan_mismatch",
                "le plan approuvé ne vise pas cette proposition/asset")
    plan_id = approved_plan.get("plan_id")
    if not isinstance(plan_id, str) or not _ASSET_RE.fullmatch(plan_id):
        _refuse("plan_not_approved", "plan_id opaque attendu")
    operations = (
        [{"op": "remove_range", "start_s": c["start_s"],
          "end_s": c["end_s"]} for c in proposal["cuts"]]
        + [{"op": "split_at", "at_s": t}
           for t in proposal["scene_splits_s"]])
    return {"schema": PROPOSAL_SCHEMA,
            "proposal_id": proposal["proposal_id"],
            "plan_id": plan_id, "asset_id": proposal["asset_id"],
            "status": "approved_for_application_simulated",
            "operations": operations,
            "keep_segments": proposal["keep_segments"],
            "applied": False, "simulated": True}
