"""Contrat simulé « analyse d'émotions apparentes IA » — logique pure.

Catalogue 1320, ligne 626 (``yourcut.ai_emotion_detect``, moteur
séparé) : étiqueter des **segments temporels agrégés** avec une
émotion *apparente* et sa confiance, rien d'autre. Ce prototype ne
contient aucun modèle, ne lit aucun média, n'expose aucun outil MCP
(le MCP reste la dernière étape) et n'identifie personne : pas de
nom, pas d'indice de personne, pas de boîte de visage, pas
d'embedding, pas d'âge/genre/ethnie, pas de diagnostic de santé, pas
d'inférence d'état intérieur réel. L'étiquette décrit une expression
apparente simulée, jamais ce qu'une personne ressent.

Les « candidats » sont **simulés** : fournis par l'appelant comme le
ferait la sortie brute d'un futur moteur séparé libre (licence,
précision et biais à valider hors périmètre, avant toute exposition).
Le contrat valide, filtre (confiance, marge d'incertitude, durée),
borne — ou refuse en bloc, fail-closed, jamais de
troncature/fusion/correction silencieuse.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` exige un consentement explicite
   (finalité fermée d'aide au montage, portée
   ``aggregate_segments_only``, identification interdite, rétention
   ``none``), des paramètres bornés sans défaut, et renvoie
   l'aperçu des segments retenus + statistiques + incertitudes.
2. ``build_apply_plan(request)`` exige cet aperçu revu
   (``preview_reviewed is True``), source/params/consentement
   identiques ; l'aperçu est à usage unique (toute tentative après
   revue le consomme, réussie ou refusée). Le résultat est un *plan*
   seulement : aucune analyse réelle n'est exécutée.

Finalités interdites explicites (refus, pas simple absence de la
liste) : surveillance, contrôle au travail ou en éducation,
recrutement, assurance, police, ciblage publicitaire, manipulation,
diagnostic de santé, identification.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.emotion-analyze/1"
PREVIEW_SCHEMA = "yourcut.emotion-analyze-preview/1"
PLAN_SCHEMA = "yourcut.emotion-analyze-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_RANGE_MS = 14_400_000       # 4 h : borne dure de la plage déclarée
MAX_CANDIDATES = 256            # segments simulés par demande
MAX_KEPT_TOTAL = 128            # segments retenus, plafond dur

# Étiquettes fermées d'émotion *apparente*. Aucune étiquette libre,
# aucune étiquette clinique ou d'état intérieur.
LABELS = ("neutral", "joy", "sadness", "anger", "fear", "surprise",
          "disgust")
_LABEL_SET = frozenset(LABELS)

# Bornes des paramètres (tous obligatoires, aucun défaut).
MIN_CONFIDENCE_RANGE = (0.50, 0.99)   # sous 0,50, étiquette non fiable
MIN_MARGIN_RANGE = (0.05, 0.50)       # dominant - second, anti-ambiguïté
MIN_SEGMENT_MS_RANGE = (200, 5_000)   # plus court = bruit temporel
MAX_SEGMENT_MS_RANGE = (1_000, 60_000)
MAX_SEGMENTS_RANGE = (1, 128)

# Gates d'application (valeurs brutes, pas arrondies).
APPLY_MIN_MEAN_CONFIDENCE = 0.65      # moyenne pondérée durée
APPLY_MAX_UNCERTAIN_RATIO = 0.50      # part filtrée incertaine/faible

PURPOSES = ("edit_pacing", "highlight_selection", "qc_review",
            "accessibility_description")
_FORBIDDEN_PURPOSES = {
    "identify", "identification", "recognition", "face_recognition",
    "surveillance", "workplace_monitoring", "employee_monitoring",
    "education_monitoring", "student_monitoring", "hiring",
    "recruitment", "insurance", "policing", "law_enforcement",
    "advertising_targeting", "manipulation", "health_diagnosis",
    "diagnosis", "demographics", "emotion_profiling",
}

# Toute clé d'identification/biométrie/santé, où qu'elle apparaisse
# dans la demande, est un refus explicite — pas une clé simplement
# inconnue. (« emotion » n'y est pas : c'est l'objet du contrat, mais
# seulement sous forme de distribution fermée par segment agrégé.)
FORBIDDEN_IDENTITY_KEYS = frozenset({
    "name", "person_id", "person_name", "person_index", "subject_id",
    "identity", "face_id", "track_id", "box", "bbox", "embedding",
    "embeddings", "landmarks", "age", "gender", "sex", "ethnicity",
    "race", "biometric", "biometrics", "descriptor", "template",
    "health", "mental_state", "diagnosis", "disorder", "mood_disorder",
    "heart_rate", "voiceprint",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PREVIEW_KEYS = {"schema", "asset_id", "range_start_ms", "range_end_ms",
                 "params", "consent", "candidates_origin", "candidates"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "range_start_ms", "range_end_ms", "params", "consent"}
_PARAM_KEYS = {"min_confidence", "min_margin", "min_segment_ms",
               "max_segment_ms", "max_segments"}
_CONSENT_KEYS = {"granted", "purpose", "scope",
                 "identification_allowed", "retention"}
_CANDIDATE_KEYS = {"start_ms", "end_ms", "scores"}


class EmotionAnalyzeContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise EmotionAnalyzeContractError(code, message)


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


def _bounded_int(value, bounds, code, what):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse(code, f"{what}: entier attendu")
    low, high = bounds
    if not low <= value <= high:
        _refuse("params_out_of_bounds",
                f"{what}={value} hors [{low}, {high}]")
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
                f"{what}: clés obligatoires manquantes {sorted(missing)}")


def _scan_forbidden_identity(obj, path="demande", depth=0):
    """Refus récursif de toute clé d'identification, avant tout le reste."""
    if depth > 32:
        _refuse("request_invalid", f"{path}: imbrication trop profonde")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_IDENTITY_KEYS:
                _refuse("identification_forbidden",
                        f"{path}.{key}: identification/biométrie/santé "
                        "interdite, segments agrégés seulement")
            _scan_forbidden_identity(value, f"{path}.{key}", depth + 1)
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            _scan_forbidden_identity(value, f"{path}[{index}]", depth + 1)


def _validate_source(request):
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("asset_id_invalid",
                "asset_id borné attendu (aucun chemin, aucune URL)")
    bounds = {}
    for name in ("range_start_ms", "range_end_ms"):
        value = request[name]
        if isinstance(value, bool) or not isinstance(value, int):
            _refuse("range_invalid", f"{name}: entier (ms) attendu")
        if not 0 <= value <= MAX_RANGE_MS:
            _refuse("range_invalid", f"{name} hors [0, {MAX_RANGE_MS}]")
        bounds[name] = value
    if bounds["range_end_ms"] <= bounds["range_start_ms"]:
        _refuse("range_invalid", "range_end_ms doit dépasser range_start_ms")
    return {"asset_id": asset_id, **bounds}


def validate_params(params):
    """Valide et normalise les paramètres bornés, ou refuse en bloc.

    Aucun défaut : les cinq paramètres sont obligatoires. Les bornes
    flottantes sont jugées après normalisation à 1e-6 (comme les
    prototypes voisins), jamais de correction silencieuse.
    """
    _check_closed_keys(params, _PARAM_KEYS, "params")
    normalized = {}
    for name, (low, high) in (
            ("min_confidence", MIN_CONFIDENCE_RANGE),
            ("min_margin", MIN_MARGIN_RANGE)):
        value = _round(_finite_number(params[name], "params_invalid", name))
        if not low <= value <= high:
            _refuse("params_out_of_bounds",
                    f"{name}={value} hors [{low}, {high}]")
        normalized[name] = value
    normalized["min_segment_ms"] = _bounded_int(
        params["min_segment_ms"], MIN_SEGMENT_MS_RANGE,
        "params_invalid", "min_segment_ms")
    normalized["max_segment_ms"] = _bounded_int(
        params["max_segment_ms"], MAX_SEGMENT_MS_RANGE,
        "params_invalid", "max_segment_ms")
    normalized["max_segments"] = _bounded_int(
        params["max_segments"], MAX_SEGMENTS_RANGE,
        "params_invalid", "max_segments")
    if normalized["max_segment_ms"] < normalized["min_segment_ms"]:
        _refuse("params_out_of_bounds",
                "max_segment_ms < min_segment_ms : aucun segment "
                "ne pourrait passer")
    return normalized


def validate_consent(consent):
    """Consentement explicite et étroit, ou refus fail-closed.

    Finalité d'aide au montage dans l'ensemble fermé, portée
    ``aggregate_segments_only``, ``identification_allowed``
    strictement ``False``, rétention ``none``. Toute finalité de
    surveillance/contrôle/diagnostic est un refus explicite
    ``purpose_forbidden``, pas une simple valeur inconnue.
    """
    _check_closed_keys(consent, _CONSENT_KEYS, "consent")
    if consent["granted"] is not True:
        _refuse("consent_required",
                "consent.granted doit valoir true : aucune analyse "
                "d'émotions sans consentement explicite")
    purpose = consent["purpose"]
    if isinstance(purpose, str) and purpose.lower() in _FORBIDDEN_PURPOSES:
        _refuse("purpose_forbidden",
                f"finalité {purpose!r} interdite : aide au montage "
                "sur segments agrégés seulement, jamais de "
                "surveillance, contrôle ou diagnostic")
    if purpose not in PURPOSES:
        _refuse("consent_invalid",
                f"purpose doit appartenir à {list(PURPOSES)}")
    if consent["scope"] != "aggregate_segments_only":
        _refuse("consent_invalid",
                "scope doit valoir 'aggregate_segments_only'")
    if consent["identification_allowed"] is not False:
        _refuse("identification_forbidden",
                "identification_allowed doit valoir false")
    if consent["retention"] != "none":
        _refuse("consent_invalid",
                "retention doit valoir 'none' : aucun profil "
                "émotionnel conservé par ce contrat")
    return dict(consent)


def _validate_candidates(request, source):
    if request["candidates_origin"] != "simulated":
        _refuse("model_not_allowed",
                "candidates_origin doit valoir 'simulated' : aucun "
                "modèle réel dans ce prototype")
    candidates = request["candidates"]
    if not isinstance(candidates, list):
        _refuse("candidates_invalid", "candidates: liste attendue")
    if len(candidates) > MAX_CANDIDATES:
        _refuse("too_many_candidates",
                f"{len(candidates)} candidats > {MAX_CANDIDATES} refusés "
                "(aucune troncature silencieuse)")
    validated = []
    for index, candidate in enumerate(candidates):
        what = f"candidates[{index}]"
        _check_closed_keys(candidate, _CANDIDATE_KEYS, what)
        times = {}
        for name in ("start_ms", "end_ms"):
            value = candidate[name]
            if isinstance(value, bool) or not isinstance(value, int):
                _refuse("candidate_invalid",
                        f"{what}.{name}: entier (ms) attendu")
            times[name] = value
        if times["end_ms"] <= times["start_ms"]:
            _refuse("candidate_invalid",
                    f"{what}: end_ms doit dépasser start_ms")
        if (times["start_ms"] < source["range_start_ms"]
                or times["end_ms"] > source["range_end_ms"]):
            _refuse("candidate_out_of_range",
                    f"{what} hors plage déclarée "
                    "(aucun clipping silencieux)")
        scores = candidate["scores"]
        if not isinstance(scores, dict):
            _refuse("scores_invalid", f"{what}.scores: objet attendu")
        if set(scores) != _LABEL_SET:
            _refuse("scores_invalid",
                    f"{what}.scores: exactement les étiquettes fermées "
                    f"{list(LABELS)} attendues, reçu {sorted(scores)}")
        normalized = {}
        for label in LABELS:
            value = _finite_number(scores[label], "scores_invalid",
                                   f"{what}.scores.{label}")
            if not 0.0 <= value <= 1.0:
                _refuse("scores_invalid",
                        f"{what}.scores.{label} hors [0, 1]")
            normalized[label] = _round(value)
        total = sum(normalized.values())
        if not 0.999 <= total <= 1.001:
            _refuse("scores_invalid",
                    f"{what}.scores: somme {total:.6f} != 1 "
                    "(distribution complète exigée, aucune "
                    "renormalisation silencieuse)")
        validated.append({**times, "scores": normalized})
    return validated


def _filter_segments(candidates, params, source):
    """Filtres déclarés et comptés ; chevauchement retenu = refus.

    Ordre des filtres : durée, puis confiance du dominant, puis
    marge (dominant - second). Un segment ambigu (marge faible,
    égalité incluse) est filtré comme incertain, jamais étiqueté de
    force. Les segments retenus doivent former une timeline
    agrégée sans chevauchement : deux étiquettes simultanées
    contradictoires refusent en bloc (aucune fusion silencieuse).
    """
    stats = {"candidates": len(candidates), "kept": 0,
             "filtered_duration": 0, "filtered_low_confidence": 0,
             "filtered_uncertain_margin": 0, "coverage_ms": 0,
             "coverage_ratio": 0.0, "mean_confidence": 0.0,
             "label_counts": {}}
    kept = []
    for candidate in candidates:
        duration = candidate["end_ms"] - candidate["start_ms"]
        ranked = sorted(candidate["scores"].items(),
                        key=lambda item: (-item[1],
                                          LABELS.index(item[0])))
        (label, confidence), (_, second) = ranked[0], ranked[1]
        margin = _round(confidence - second)
        if not params["min_segment_ms"] <= duration \
                <= params["max_segment_ms"]:
            stats["filtered_duration"] += 1
        elif confidence < params["min_confidence"]:
            stats["filtered_low_confidence"] += 1
        elif margin < params["min_margin"]:
            stats["filtered_uncertain_margin"] += 1
        else:
            kept.append({
                "start_ms": candidate["start_ms"],
                "end_ms": candidate["end_ms"],
                "apparent_emotion": label,
                "confidence": confidence,
                "margin": margin,
                "scores": dict(candidate["scores"]),
            })
    kept.sort(key=lambda s: (s["start_ms"], s["end_ms"]))
    for previous, current in zip(kept, kept[1:]):
        if current["start_ms"] < previous["end_ms"]:
            _refuse("overlapping_segments",
                    "segments retenus qui se chevauchent "
                    f"({previous['start_ms']}-{previous['end_ms']} et "
                    f"{current['start_ms']}-{current['end_ms']}) : "
                    "timeline agrégée ambiguë refusée, aucune fusion "
                    "silencieuse")
    if len(kept) > params["max_segments"]:
        _refuse("too_many_segments",
                f"{len(kept)} segments retenus > max_segments="
                f"{params['max_segments']} (aucune troncature "
                "silencieuse)")
    if len(kept) > MAX_KEPT_TOTAL:
        _refuse("too_many_segments_total",
                f"{len(kept)} segments retenus > {MAX_KEPT_TOTAL} "
                "refusés (aucune troncature silencieuse)")
    weighted = 0.0
    for segment in kept:
        duration = segment["end_ms"] - segment["start_ms"]
        stats["coverage_ms"] += duration
        weighted += duration * segment["confidence"]
        label = segment["apparent_emotion"]
        stats["label_counts"][label] = stats["label_counts"].get(label, 0) + 1
    stats["kept"] = len(kept)
    span = source["range_end_ms"] - source["range_start_ms"]
    raw_mean = weighted / stats["coverage_ms"] if stats["coverage_ms"] else 0.0
    stats["coverage_ratio"] = _round(stats["coverage_ms"] / span)
    stats["mean_confidence"] = _round(raw_mean)
    stats["label_counts"] = {label: stats["label_counts"][label]
                             for label in LABELS
                             if label in stats["label_counts"]}
    filtered_uncertain = (stats["filtered_low_confidence"]
                          + stats["filtered_uncertain_margin"])
    raw_uncertain_ratio = (filtered_uncertain / len(candidates)
                           if candidates else 0.0)
    warnings = []
    if not kept:
        warnings.append("no_segments_kept")
    if stats["filtered_low_confidence"]:
        warnings.append("low_confidence_filtered")
    if stats["filtered_uncertain_margin"]:
        warnings.append("uncertain_segments_filtered")
    if stats["filtered_duration"]:
        warnings.append("duration_filtered")
    if len(stats["label_counts"]) == 1 and kept:
        warnings.append("single_label_only")
    if stats["coverage_ratio"] < 0.25 and kept:
        warnings.append("low_coverage")
    warnings.append("apparent_emotion_not_inner_state")
    return kept, stats, warnings, raw_mean, raw_uncertain_ratio


class EmotionAnalyzeContract:
    """Registre d'aperçus en mémoire : l'aperçu est obligatoire.

    Un aperçu ne vaut que dans l'instance qui l'a créé, pour la
    source, les paramètres et le consentement exacts prévisualisés, et
    une seule fois. Ce n'est ni une approbation humaine ni un jeton de
    sécurité : ``preview_reviewed`` est une assertion de l'appelant,
    et le consentement est déclaré, pas vérifié auprès des personnes
    filmées.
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
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande d'aperçu: objet attendu")
        _scan_forbidden_identity(request)
        _check_closed_keys(request, _PREVIEW_KEYS, "demande d'aperçu")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        candidates = _validate_candidates(request, source)
        segments, stats, warnings, raw_mean, raw_uncertain = \
            _filter_segments(candidates, params, source)
        if len(self._previews) >= MAX_PENDING_PREVIEWS:
            _refuse("preview_store_full",
                    f"{MAX_PENDING_PREVIEWS} aperçus en attente : "
                    "appliquer ou abandonner avant d'en créer d'autres "
                    "(aucune éviction silencieuse)")
        digest = hashlib.sha256(json.dumps(
            {"source": source, "params": params, "consent": consent,
             "candidates": candidates},
            sort_keys=True).encode()).hexdigest()
        self._counter += 1
        preview_id = f"eap-{self._counter:04d}-{digest[:16]}"
        self._previews[preview_id] = {
            "source": source, "params": params, "consent": consent,
            "segments": segments, "stats": stats, "warnings": warnings,
            "digest": digest, "raw_mean_confidence": raw_mean,
            "raw_uncertain_ratio": raw_uncertain}
        return {
            "schema": PREVIEW_SCHEMA,
            "status": "preview_ready",
            "preview_id": preview_id,
            "source": dict(source),
            "params": dict(params),
            "consent": dict(consent),
            "segments": [dict(s, scores=dict(s["scores"]))
                         for s in segments],
            "stats": dict(stats, label_counts=dict(stats["label_counts"])),
            "warnings": list(warnings),
            "simulated": True,
            "analysis_executed": False,
            "identification_performed": False,
            "per_person_analysis": False,
            "inner_state_inferred": False,
            "apply_requires": ["preview_id", "preview_reviewed=true",
                               "source, params et consentement "
                               "identiques à l'aperçu"],
        }

    def build_apply_plan(self, request):
        with self._lock:
            return self._build_apply_plan(request)

    def _build_apply_plan(self, request):
        if not isinstance(request, dict):
            _refuse("request_invalid", "demande d'application: objet attendu")
        _scan_forbidden_identity(request)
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
        # À partir d'ici, la tentative consomme l'aperçu, même refusée.
        del self._previews[preview_id]
        _check_closed_keys(request, _APPLY_KEYS, "demande d'application")
        if request["schema"] != SCHEMA:
            _refuse("schema_invalid", f"schema doit valoir {SCHEMA!r}")
        source = _validate_source(request)
        params = validate_params(request["params"])
        consent = validate_consent(request["consent"])
        if (source != record["source"] or params != record["params"]
                or consent != record["consent"]):
            _refuse("preview_mismatch",
                    "source/params/consentement différents de l'aperçu : "
                    "refaire un aperçu avec les valeurs finales")
        if record["stats"]["kept"] == 0:
            _refuse("apply_no_segments",
                    "l'aperçu ne retient aucun segment : rien à "
                    "appliquer, plan refusé")
        if record["raw_mean_confidence"] < APPLY_MIN_MEAN_CONFIDENCE:
            _refuse("apply_low_confidence",
                    "confiance moyenne pondérée "
                    f"{record['raw_mean_confidence']:.3f} < "
                    f"{APPLY_MIN_MEAN_CONFIDENCE} : étiquettes trop "
                    "faibles pour un plan, refusé sans override")
        if record["raw_uncertain_ratio"] > APPLY_MAX_UNCERTAIN_RATIO:
            _refuse("apply_too_uncertain",
                    "plus de la moitié des candidats filtrés comme "
                    "incertains/faibles : analyse trop ambiguë, "
                    "plan refusé sans override")
        return {
            "schema": PLAN_SCHEMA,
            "status": "plan_only_no_analysis",
            "preview_id": preview_id,
            "source": dict(record["source"]),
            "params": dict(record["params"]),
            "consent": dict(record["consent"]),
            "segments": [dict(s, scores=dict(s["scores"]))
                         for s in record["segments"]],
            "preview_stats": dict(
                record["stats"],
                label_counts=dict(record["stats"]["label_counts"])),
            "preview_warnings": list(record["warnings"]),
            "simulated": True,
            "analysis_executed": False,
            "identification_performed": False,
            "per_person_analysis": False,
            "inner_state_inferred": False,
            "emotion_profile_stored": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "requires_bias_validation": True,
            "steps": ["human_approval",
                      "separate_engine_apparent_emotion_aggregate_only",
                      "qa_segments_timeline_capture"],
        }
