"""Contrat simulé « analyse de scènes IA » — logique pure.

Catalogue 1320 : contrat IA au-dessus d'un futur moteur séparé
d'analyse de scènes (voisin de la ligne 623 « Détection des scènes »
``yourcut.ai_detect_scenes`` et de la ligne 95 « Recherche par
scène »). Distinct de ``scenes_silences_sim`` (détection de coupes /
silences depuis des signaux) : ici on borne la **sortie sémantique**
d'un analyseur — des segments temporels étiquetés — avant tout usage
éditorial (chapitrage, sélection de plans, QC, recherche média).

Ce prototype ne contient aucun modèle, ne lit aucun média, n'ouvre
aucun fichier/réseau, n'expose aucun outil MCP (le MCP reste la
dernière étape) et n'identifie personne : étiquettes d'un vocabulaire
éditorial fermé seulement, pas de nom, pas d'embedding, pas de
transcription, pas d'âge/genre/émotion.

Les « candidats » sont **simulés** : fournis par l'appelant comme la
sortie brute d'un futur moteur séparé. Le contrat valide, filtre
(confiance, durée minimale), trie et borne — ou refuse en bloc,
fail-closed, jamais de troncature / clipping / fusion / correction
silencieuse. En particulier, deux segments retenus qui se
chevauchent = refus ``overlapping_segments`` (pas de résolution
arbitraire) ; les trous de couverture sont permis mais mesurés.

Flux obligatoire, en deux temps, dans une même instance :

1. ``create_preview(request)`` exige un consentement explicite
   (finalité fermée, portée ``segments_only``, identification
   interdite, rétention ``none``), des paramètres bornés sans défaut,
   et renvoie l'aperçu des segments retenus + statistiques.
2. ``build_apply_plan(request)`` exige cet aperçu revu
   (``preview_reviewed is True``), source/params/consentement
   identiques ; l'aperçu est à usage unique (toute tentative après
   revue le consomme, réussie ou refusée). Le résultat est un *plan*
   seulement : aucune analyse réelle n'est exécutée.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import threading

SCHEMA = "yourcut.scene-analyze/1"
PREVIEW_SCHEMA = "yourcut.scene-analyze-preview/1"
PLAN_SCHEMA = "yourcut.scene-analyze-plan/1"

MAX_PENDING_PREVIEWS = 64
MAX_DURATION_S = 43200.0        # 12 h
MAX_CANDIDATES = 512            # candidats simulés par demande
MAX_SEGMENTS_HARD = 256         # plafond absolu de segments retenus

# Bornes des paramètres (tous obligatoires, aucun défaut).
MIN_SEGMENT_RANGE = (0.1, 60.0)        # secondes
MIN_CONFIDENCE_RANGE = (0.50, 0.99)    # seuil bas = étiquettes douteuses
MAX_SEGMENTS_RANGE = (1, MAX_SEGMENTS_HARD)

# Gate d'application : une analyse couvrant moins de la moitié de la
# durée déclarée est trop incomplète pour fonder un plan éditorial.
APPLY_MIN_COVERAGE_RATIO = 0.50
PARTIAL_COVERAGE_WARNING = 0.95

# Vocabulaire éditorial fermé : aucun libellé libre (un texte libre
# pourrait contenir un nom ou une description identifiante).
LABELS = (
    "dialogue", "action", "landscape", "interior", "exterior",
    "closeup", "wide_shot", "transition", "credits", "other",
)
PURPOSES = ("editorial_chapters", "montage_selection", "qc_review",
            "media_search")
_FORBIDDEN_PURPOSES = {"identify", "identification", "recognition",
                       "face_recognition", "demographics", "emotion",
                       "surveillance"}

# Toute clé d'identification/biométrie ou de modèle, où qu'elle
# apparaisse dans la demande, est un refus explicite — pas une clé
# simplement inconnue.
FORBIDDEN_IDENTITY_KEYS = frozenset({
    "name", "person_id", "person_name", "identity", "face_id",
    "track_id", "embedding", "embeddings", "landmarks", "age",
    "gender", "sex", "emotion", "ethnicity", "race", "biometric",
    "biometrics", "descriptor", "template", "transcript",
    "transcription", "caption_text",
})
FORBIDDEN_MODEL_KEYS = frozenset({
    "model", "model_id", "model_name", "provider", "api_key",
    "endpoint", "url", "path", "file", "weights", "checkpoint",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_PREVIEW_KEYS = {"schema", "asset_id", "duration_s", "params",
                 "consent", "candidates_origin", "candidates"}
_APPLY_KEYS = {"schema", "preview_id", "preview_reviewed", "asset_id",
               "duration_s", "params", "consent"}
_PARAM_KEYS = {"min_segment_s", "min_confidence", "max_segments"}
_CONSENT_KEYS = {"granted", "purpose", "scope",
                 "identification_allowed", "retention"}
_CANDIDATE_KEYS = {"start_s", "end_s", "label", "confidence"}
_MAX_SCAN_DEPTH = 32


class SceneAnalyzeContractError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise SceneAnalyzeContractError(code, message)


def _round(value):
    result = round(float(value), 6)
    return 0.0 if result == 0 else result  # normalise -0.0


def _scan_forbidden(node, depth=0):
    """Refus explicite des clés identité/modèle, récursivement."""
    if depth > _MAX_SCAN_DEPTH:
        _refuse("request_too_deep", "demande imbriquée trop profondément")
    if isinstance(node, dict):
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("invalid_key", "clé non textuelle dans la demande")
            lowered = key.lower()
            if lowered in FORBIDDEN_IDENTITY_KEYS:
                _refuse("identification_forbidden",
                        f"clé d'identification interdite : {key!r}")
            if lowered in FORBIDDEN_MODEL_KEYS:
                _refuse("model_not_allowed",
                        f"clé modèle/accès interdite : {key!r}")
            _scan_forbidden(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            _scan_forbidden(item, depth + 1)


def _closed_keys(node, expected, what):
    if not isinstance(node, dict):
        _refuse("invalid_request", f"{what} doit être un objet")
    keys = set(node)
    if keys - expected:
        _refuse("unknown_keys",
                f"{what} : clés inconnues {sorted(keys - expected)}")
    if expected - keys:
        _refuse("missing_keys",
                f"{what} : clés manquantes {sorted(expected - keys)}")


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _refuse("invalid_type", f"{what} doit être un nombre")
    try:
        finite = math.isfinite(value)
    except OverflowError:  # entier immense, non convertible en float
        _refuse("number_too_large", f"{what} dépasse les nombres finis")
    if not finite:
        _refuse("nan_or_inf", f"{what} doit être fini")
    return _round(value)


def _bounded(value, bounds, what, code="param_out_of_bounds"):
    number = _number(value, what)
    if number < bounds[0] or number > bounds[1]:
        _refuse(code, f"{what}={number} hors bornes {bounds}")
    return number


def _validate_source(request):
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("invalid_asset_id",
                "asset_id opaque borné requis (aucun chemin/URL)")
    duration = _bounded(request["duration_s"], (0.0, MAX_DURATION_S),
                        "duration_s", code="invalid_duration")
    if duration <= 0:
        _refuse("invalid_duration", "duration_s doit être > 0")
    return asset_id, duration


def _validate_params(params):
    _closed_keys(params, _PARAM_KEYS, "params")
    min_segment = _bounded(params["min_segment_s"], MIN_SEGMENT_RANGE,
                           "min_segment_s")
    min_confidence = _bounded(params["min_confidence"],
                              MIN_CONFIDENCE_RANGE, "min_confidence")
    max_segments = params["max_segments"]
    if isinstance(max_segments, bool) or not isinstance(max_segments, int):
        _refuse("invalid_type", "max_segments doit être un entier")
    if not MAX_SEGMENTS_RANGE[0] <= max_segments <= MAX_SEGMENTS_RANGE[1]:
        _refuse("param_out_of_bounds",
                f"max_segments={max_segments} hors bornes "
                f"{MAX_SEGMENTS_RANGE}")
    return {"min_segment_s": min_segment,
            "min_confidence": min_confidence,
            "max_segments": max_segments}


def _validate_consent(consent):
    _closed_keys(consent, _CONSENT_KEYS, "consent")
    purpose = consent["purpose"]
    if isinstance(purpose, str) and purpose.lower() in _FORBIDDEN_PURPOSES:
        _refuse("identification_forbidden",
                f"finalité interdite : {purpose!r}")
    if consent["granted"] is not True:
        _refuse("consent_required", "consent.granted doit valoir true")
    if purpose not in PURPOSES:
        _refuse("invalid_purpose",
                f"purpose doit être dans {list(PURPOSES)}")
    if consent["scope"] != "segments_only":
        _refuse("invalid_scope", "consent.scope doit valoir segments_only")
    if consent["identification_allowed"] is not False:
        _refuse("identification_forbidden",
                "identification_allowed doit valoir false")
    if consent["retention"] != "none":
        _refuse("invalid_retention", "consent.retention doit valoir none")
    return {"granted": True, "purpose": purpose, "scope": "segments_only",
            "identification_allowed": False, "retention": "none"}


def _validate_candidates(candidates, duration, params):
    """Valide, filtre (compté) et trie les candidats simulés.

    Retourne (segments retenus triés, statistiques de filtrage).
    Tout candidat malformé ou hors bornes refuse toute la demande ;
    seuls la confiance sous le seuil et la durée sous le minimum
    filtrent, et ils sont comptés, jamais silencieux.
    """
    if not isinstance(candidates, list):
        _refuse("invalid_type", "candidates doit être une liste")
    if len(candidates) > MAX_CANDIDATES:
        _refuse("too_many_candidates",
                f"{len(candidates)} candidats > {MAX_CANDIDATES}")
    kept, low_confidence, too_short = [], 0, 0
    for index, candidate in enumerate(candidates):
        _closed_keys(candidate, _CANDIDATE_KEYS, f"candidates[{index}]")
        start = _number(candidate["start_s"], f"candidates[{index}].start_s")
        end = _number(candidate["end_s"], f"candidates[{index}].end_s")
        confidence = _bounded(candidate["confidence"], (0.0, 1.0),
                              f"candidates[{index}].confidence",
                              code="invalid_confidence")
        label = candidate["label"]
        if label not in LABELS:
            _refuse("invalid_label",
                    f"candidates[{index}].label hors vocabulaire fermé")
        if start < 0 or end > duration or start >= end:
            _refuse("segment_out_of_bounds",
                    f"candidates[{index}] [{start}, {end}] hors "
                    f"[0, {duration}] ou vide — aucun clipping")
        if confidence < params["min_confidence"]:
            low_confidence += 1
            continue
        if _round(end - start) < params["min_segment_s"]:
            too_short += 1
            continue
        kept.append({"start_s": start, "end_s": end, "label": label,
                     "confidence": confidence})
    if len(kept) > params["max_segments"]:
        _refuse("too_many_segments",
                f"{len(kept)} segments retenus > max_segments="
                f"{params['max_segments']} — aucune troncature")
    kept.sort(key=lambda s: (s["start_s"], s["end_s"], s["label"]))
    for previous, current in zip(kept, kept[1:]):
        if current["start_s"] < previous["end_s"]:
            _refuse("overlapping_segments",
                    f"segments [{previous['start_s']}, "
                    f"{previous['end_s']}] et [{current['start_s']}, "
                    f"{current['end_s']}] se chevauchent — aucune "
                    "fusion/résolution silencieuse")
    stats = {"candidates": len(candidates), "retained": len(kept),
             "filtered_low_confidence": low_confidence,
             "filtered_too_short": too_short}
    return kept, stats


class SceneAnalyzeContract:
    """Registre d'aperçus en mémoire + flux aperçu → plan (simulé)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._previews = {}
        self._counter = 0

    @property
    def pending_previews(self):
        with self._lock:
            return len(self._previews)

    def create_preview(self, request):
        if not isinstance(request, dict):
            _refuse("invalid_request", "la demande doit être un objet")
        _scan_forbidden(request)
        _closed_keys(request, _PREVIEW_KEYS, "demande d'aperçu")
        if request["schema"] != SCHEMA:
            _refuse("invalid_schema", f"schema doit valoir {SCHEMA}")
        if request["candidates_origin"] != "simulated":
            _refuse("model_not_allowed",
                    "candidates_origin doit valoir simulated : aucun "
                    "modèle réel dans ce prototype")
        asset_id, duration = _validate_source(request)
        params = _validate_params(request["params"])
        consent = _validate_consent(request["consent"])
        segments, stats = _validate_candidates(
            request["candidates"], duration, params)

        coverage = _round(sum(s["end_s"] - s["start_s"] for s in segments))
        # Ratio brut pour le gate d'application : l'arrondi d'affichage
        # ne doit pas faire franchir le seuil de 50 %.
        coverage_ratio_raw = coverage / duration if duration else 0.0
        coverage_ratio = _round(coverage_ratio_raw)
        label_counts = {}
        for segment in segments:
            label_counts[segment["label"]] = \
                label_counts.get(segment["label"], 0) + 1
        warnings = []
        if not segments:
            warnings.append("no_segments_retained")
        if stats["filtered_low_confidence"] or stats["filtered_too_short"]:
            warnings.append("candidates_filtered")
        if segments and coverage_ratio < PARTIAL_COVERAGE_WARNING:
            warnings.append("partial_coverage")
        if len(segments) == params["max_segments"]:
            warnings.append("segment_cap_reached")

        public_segments = [
            {"index": i, "start_s": s["start_s"], "end_s": s["end_s"],
             "duration_s": _round(s["end_s"] - s["start_s"]),
             "label": s["label"], "confidence": s["confidence"]}
            for i, s in enumerate(segments)
        ]
        fingerprint = hashlib.sha256(json.dumps(
            {"asset_id": asset_id, "duration_s": duration,
             "params": params, "consent": consent,
             "segments": public_segments},
            sort_keys=True).encode()).hexdigest()[:16]
        with self._lock:
            if len(self._previews) >= MAX_PENDING_PREVIEWS:
                _refuse("preview_store_full",
                        f"{MAX_PENDING_PREVIEWS} aperçus en attente : "
                        "aucune éviction silencieuse")
            self._counter += 1
            preview_id = f"scene-preview-{self._counter}-{fingerprint}"
            record = {
                "asset_id": asset_id, "duration_s": duration,
                "params": params, "consent": consent,
                "segments": public_segments, "stats": stats,
                "coverage_s": coverage, "coverage_ratio": coverage_ratio,
                "coverage_ratio_raw": coverage_ratio_raw,
                "label_counts": label_counts, "warnings": warnings,
            }
            self._previews[preview_id] = copy.deepcopy(record)
        return {"schema": PREVIEW_SCHEMA, "preview_id": preview_id,
                "asset_id": asset_id, "duration_s": duration,
                "params": copy.deepcopy(params),
                "consent": copy.deepcopy(consent),
                "segments": copy.deepcopy(public_segments),
                "stats": stats, "coverage_s": coverage,
                "coverage_ratio": coverage_ratio,
                "label_counts": label_counts, "warnings": warnings,
                "simulated": True, "analysis_executed": False,
                "model_executed": False,
                "identification_performed": False}

    def build_apply_plan(self, request):
        if not isinstance(request, dict):
            _refuse("invalid_request", "la demande doit être un objet")
        _scan_forbidden(request)
        preview_id = request.get("preview_id")
        if request.get("preview_reviewed") is not True:
            # Seul refus qui ne consomme pas l'aperçu : la revue n'a
            # pas eu lieu, l'appelant peut encore le relire.
            if isinstance(preview_id, str):
                with self._lock:
                    known = preview_id in self._previews
                if known:
                    _refuse("preview_not_reviewed",
                            "preview_reviewed doit valoir true après "
                            "relecture de l'aperçu")
            _refuse("preview_required",
                    "aperçu inconnu, déjà consommé ou d'une autre "
                    "instance")
        # Dès la revue déclarée, l'aperçu est consommé, que la
        # tentative réussisse ou soit refusée (usage unique).
        record = None
        if isinstance(preview_id, str):
            with self._lock:
                record = self._previews.pop(preview_id, None)
        if record is None:
            _refuse("preview_required",
                    "aperçu inconnu, déjà consommé ou d'une autre "
                    "instance")
        _closed_keys(request, _APPLY_KEYS, "demande d'application")
        if request["schema"] != SCHEMA:
            _refuse("invalid_schema", f"schema doit valoir {SCHEMA}")
        asset_id, duration = _validate_source(request)
        params = _validate_params(request["params"])
        consent = _validate_consent(request["consent"])
        if (asset_id != record["asset_id"]
                or duration != record["duration_s"]
                or params != record["params"]
                or consent != record["consent"]):
            _refuse("preview_mismatch",
                    "source/params/consentement différents de l'aperçu "
                    "revu — refaire un aperçu")
        if not record["segments"]:
            _refuse("apply_no_segments",
                    "aperçu sans segment retenu : rien à appliquer")
        if record["coverage_ratio_raw"] < APPLY_MIN_COVERAGE_RATIO:
            _refuse("apply_coverage_too_low",
                    f"couverture {record['coverage_ratio']} < "
                    f"{APPLY_MIN_COVERAGE_RATIO} : analyse trop "
                    "incomplète pour un plan éditorial")
        return {
            "schema": PLAN_SCHEMA, "preview_id": preview_id,
            "asset_id": asset_id, "duration_s": duration,
            "params": copy.deepcopy(params),
            "consent": copy.deepcopy(consent),
            "segments": copy.deepcopy(record["segments"]),
            "stats": copy.deepcopy(record["stats"]),
            "coverage_s": record["coverage_s"],
            "coverage_ratio": record["coverage_ratio"],
            "label_counts": copy.deepcopy(record["label_counts"]),
            "warnings": list(record["warnings"]),
            "simulated": True, "plan_only_no_analysis": True,
            "analysis_executed": False, "model_executed": False,
            "identification_performed": False,
            "requires_human_approval": True,
            "requires_separate_engine": True,
            "steps": [
                "human_approval_of_previewed_segments",
                "separate_engine_scene_analysis_segments_only",
                "qa_compare_engine_segments_to_preview",
            ],
        }
