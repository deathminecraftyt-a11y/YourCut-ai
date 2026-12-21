"""Contrat simulé « QC déclaratif de la jonction boucle Shorts IA ».

Logique pure. But : contrôler, AVANT tout branchement moteur, la
cohérence des mesures DÉCLARÉES par l'hôte sur la jonction boucle
(fin -> début) d'un Short : similarités visuelle/audio/texte/
mouvement déclarées, luminance et couleur déclarées aux deux bords,
niveau audio déclaré, état du texte et du mouvement déclarés.

Aucun média n'est lu ni analysé : aucun fichier, aucune image,
aucun échantillon, aucun chemin. Le contrat valide la forme, les
bornes et la cohérence interne des déclarations, calcule les
écarts exacts par dimension, le pire écart et un verdict prudent,
puis retourne une PROPOSITION DE REVUE humaine. Il ne modifie
jamais la vidéo, ne corrige rien automatiquement (il n'existe
aucune fonction d'application), ne prédit ni ne garantit aucune
rétention, aucune audience, aucun succès de boucle : une jonction
déclarée « pass » peut très bien boucler mal en réel si les mesures
déclarées sont fausses.

Exactitude : toutes les mesures sont des rationnels exacts
``{"num": int, "den": int}`` (``fractions.Fraction`` en interne),
bornés à [0, 1] pour les grandeurs normalisées. Aucun float
accepté (donc NaN/Inf refusés par construction), aucun booléen
déguisé en entier, aucune chaîne numérique, aucun float en sortie.

Règles fail-closed (tout refus est total, code machine nommé) :
- schéma versionné obligatoire, clés inconnues refusées partout :
  un ``file_path``/``media_path``/``frames``, un ``auto_correct``/
  ``apply_fix``, une ``retention_prediction``/``guaranteed_views``
  sont donc refusés comme inconnus, jamais honorés ;
- types fermés : méthode dans {manual, metadata, ai_declared}
  (``media_analysis`` refusée : rien n'est mesuré ici), état texte
  dans {absent, complete, partial}, direction de mouvement dans un
  ensemble fermé, verdict revendiqué dans {pass, review, fail} ;
- bornes dures : durée dans (0, 3600] s, fenêtre de jonction
  strictement positive et sans chevauchement (2 × fenêtre <= durée,
  sinon les deux bords se recouvrent : mesures incohérentes),
  seuils 0 <= warn_gap <= max_gap <= 1, confiance dans [0, 1] ;
- cohérence interne des mesures déclarées, refusée si incohérente :
  texte absent d'un seul bord avec similarité texte > 0, texte
  absent des deux bords avec similarité != 1, mouvement ``still``
  avec vitesse > 0 (ou direction mobile avec vitesse 0), deux
  bords immobiles avec similarité mouvement != 1, immobile contre
  mobile ou directions opposées avec similarité mouvement > 1/2,
  écart de luminance/couleur > 1/2 avec similarité visuelle > 1/2,
  écart de niveau audio > 1/2 avec similarité audio > 1/2 ;
- verdict CALCULÉ prudent, jamais revendiqué : ``fail`` si le pire
  écart dépasse max_gap ; ``review`` si le pire écart dépasse
  warn_gap, si la confiance déclarée est < 9/10, ou si un bord est
  en texte partiel / mouvement mixte / changement de direction ou
  d'état texte ; ``pass`` sinon. Revendiquer plus optimiste que le
  verdict calculé fait échouer toute la demande
  (``unsafe_claimed_verdict``) ; revendiquer plus pessimiste est
  accepté (sous-estimer est sûr) ;
- avertissements bornés : au plus MAX_WARNINGS, triés par gravité
  décroissante ; toute troncature est signalée
  (``warnings_truncated`` + ``warnings_omitted_count``) et les
  écarts complets par dimension restent toujours présents ;
- sortie = proposition de revue seulement : ``applied: False``,
  ``auto_correction: False``, ``requires_human_review: True``,
  ``retention_prediction: "not_predicted"``, suggestions de revue
  dans un ensemble fermé de codes d'inspection humaine.

``review_id`` est un SHA-256 du contenu normalisé : il détecte une
altération accidentelle, ce n'est pas une signature (aucun secret).
La fonction est idempotente et ne mute jamais son entrée.

Voir docs/catalogue/loop-seam-qc-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

SCHEMA = "yourcut.loop-seam-qc/1"
REVIEW_SCHEMA = "yourcut.loop-seam-qc-review/1"

# Bornes dures : au-delà, la donnée est absurde, pas « extrême ».
MAX_DURATION_SECONDS = Fraction(3600)        # 1 h, très au-delà d'un Short
MAX_DENOMINATOR = 10 ** 9
MAX_NUMERATOR = 10 ** 18
PASS_MIN_CONFIDENCE = Fraction(9, 10)
MAX_WARNINGS = 8
HALF = Fraction(1, 2)

# Ensembles fermés : tout est déclaré, rien n'est mesuré ici.
METHODS = ("manual", "metadata", "ai_declared")
TEXT_STATES = ("absent", "complete", "partial")
MOTION_DIRECTIONS = (
    "still", "left", "right", "up", "down",
    "toward_camera", "away_camera", "mixed",
)
VERDICTS = ("pass", "review", "fail")        # gravité croissante
# Dimensions d'écart, ordre fixe (départage déterministe du pire écart).
DIMENSIONS = (
    "visual", "audio", "luminance", "color",
    "audio_level", "text", "motion", "motion_speed",
)
COLOR_CHANNELS = ("r", "g", "b")
OPPOSITE_DIRECTIONS = {
    "left": "right", "right": "left",
    "up": "down", "down": "up",
    "toward_camera": "away_camera", "away_camera": "toward_camera",
}
REVIEW_SUGGESTIONS = (
    "inspect_first_last_frames",
    "listen_to_seam_join",
    "check_text_across_seam",
    "check_motion_across_seam",
    "confirm_declared_measures",
    "human_visual_check_of_seam",
)

_CLIP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_REQUEST_KEYS = {
    "schema", "clip_id", "duration_seconds", "seam_window_seconds",
    "method", "confidence", "thresholds", "start", "end",
    "similarities", "claimed_verdict",
}
_THRESHOLD_KEYS = {"warn_gap", "max_gap"}
_EDGE_KEYS = {
    "luminance", "color", "audio_level",
    "text_state", "motion_direction", "motion_speed",
}
_COLOR_KEYS = set(COLOR_CHANNELS)
_SIMILARITY_KEYS = {"visual", "audio", "text", "motion"}
_RATIONAL_KEYS = {"num", "den"}


class LoopSeamQcError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise LoopSeamQcError(code, message)


def _check_keys(obj, allowed, required, what):
    if not isinstance(obj, dict):
        _fail("not_an_object", f"{what} doit être un objet")
    # Clés non-chaînes : set difference les attrape comme inconnues,
    # mais sorted() mélangerait les types ; trier par repr.
    unknown = set(obj) - allowed
    if unknown:
        _fail("unknown_key",
              f"{what} : clés inconnues {sorted(unknown, key=repr)}")
    missing = required - set(obj)
    if missing:
        _fail("missing_key", f"{what} : clés manquantes {sorted(missing)}")


def _rational(value, what) -> Fraction:
    """Rationnel exact {"num","den"} ; tout le reste est refusé.

    Refuse les floats (donc NaN/Inf), les booléens déguisés
    (sous-classe de int), les chaînes et den <= 0 (forme canonique).
    """
    _check_keys(value, _RATIONAL_KEYS, _RATIONAL_KEYS, what)
    num, den = value["num"], value["den"]
    for part, name in ((num, "num"), (den, "den")):
        if isinstance(part, bool) or not isinstance(part, int):
            _fail("not_exact_rational",
                  f"{what}.{name} doit être un entier exact, "
                  f"pas {type(part).__name__}")
    if den <= 0:
        _fail("not_exact_rational", f"{what}.den doit être > 0")
    if den > MAX_DENOMINATOR or abs(num) > MAX_NUMERATOR:
        _fail("rational_out_of_bounds", f"{what} hors bornes dures")
    return Fraction(num, den)


def _unit(value, what) -> Fraction:
    """Grandeur normalisée déclarée, rationnelle exacte dans [0, 1]."""
    result = _rational(value, what)
    if result < 0 or result > 1:
        _fail("measure_out_of_bounds", f"{what} hors [0, 1]")
    return result


def _emit(value: Fraction) -> dict:
    return {"num": value.numerator, "den": value.denominator}


def _closed(value, allowed, code, what):
    if not isinstance(value, str) or value not in allowed:
        _fail(code, f"{what} hors ensemble fermé {allowed}")
    return value


def _parse_edge(raw, what) -> dict:
    _check_keys(raw, _EDGE_KEYS, _EDGE_KEYS, what)
    _check_keys(raw["color"], _COLOR_KEYS, _COLOR_KEYS, f"{what}.color")
    edge = {
        "luminance": _unit(raw["luminance"], f"{what}.luminance"),
        "color": {
            channel: _unit(raw["color"][channel], f"{what}.color.{channel}")
            for channel in COLOR_CHANNELS
        },
        "audio_level": _unit(raw["audio_level"], f"{what}.audio_level"),
        "text_state": _closed(raw["text_state"], TEXT_STATES,
                              "unknown_text_state", f"{what}.text_state"),
        "motion_direction": _closed(raw["motion_direction"],
                                    MOTION_DIRECTIONS,
                                    "unknown_motion_direction",
                                    f"{what}.motion_direction"),
        "motion_speed": _unit(raw["motion_speed"], f"{what}.motion_speed"),
    }
    # Cohérence locale : immobile <=> vitesse nulle déclarée.
    if edge["motion_direction"] == "still" and edge["motion_speed"] != 0:
        _fail("incoherent_motion_speed",
              f"{what} : direction still avec vitesse "
              f"{edge['motion_speed']} > 0")
    if edge["motion_direction"] != "still" and edge["motion_speed"] == 0:
        _fail("incoherent_motion_speed",
              f"{what} : direction {edge['motion_direction']} avec "
              "vitesse 0")
    return edge


def _check_coherence(start, end, similarities, gaps):
    """Mesures déclarées mutuellement incohérentes : refus nommé."""
    text_states = (start["text_state"], end["text_state"])
    if ("absent" in text_states) != (text_states == ("absent", "absent")) \
            and similarities["text"] > 0:
        _fail("incoherent_text_similarity",
              "texte absent d'un seul bord mais similarité texte "
              f"{similarities['text']} > 0")
    if text_states == ("absent", "absent") and similarities["text"] != 1:
        _fail("incoherent_text_similarity",
              "texte absent des deux bords mais similarité texte "
              f"{similarities['text']} != 1")
    directions = (start["motion_direction"], end["motion_direction"])
    if directions == ("still", "still") and similarities["motion"] != 1:
        _fail("incoherent_motion_similarity",
              "deux bords immobiles mais similarité mouvement "
              f"{similarities['motion']} != 1")
    if ("still" in directions) != (directions == ("still", "still")) \
            and similarities["motion"] > HALF:
        _fail("incoherent_motion_similarity",
              "immobile contre mobile mais similarité mouvement "
              f"{similarities['motion']} > 1/2")
    if OPPOSITE_DIRECTIONS.get(directions[0]) == directions[1] \
            and similarities["motion"] > HALF:
        _fail("incoherent_motion_similarity",
              f"directions opposées {directions} mais similarité "
              f"mouvement {similarities['motion']} > 1/2")
    if max(gaps["luminance"], gaps["color"]) > HALF \
            and similarities["visual"] > HALF:
        _fail("incoherent_visual_similarity",
              "écart luminance/couleur > 1/2 mais similarité visuelle "
              f"{similarities['visual']} > 1/2")
    if gaps["audio_level"] > HALF and similarities["audio"] > HALF:
        _fail("incoherent_audio_similarity",
              "écart de niveau audio > 1/2 mais similarité audio "
              f"{similarities['audio']} > 1/2")


def _categorical_warnings(start, end, confidence):
    """Avertissements non chiffrés, ordre fixe déterministe."""
    warnings = []
    if confidence < PASS_MIN_CONFIDENCE:
        warnings.append("low_confidence")
    for side, edge in (("start", start), ("end", end)):
        if edge["text_state"] == "partial":
            warnings.append(f"text_partial_at_{side}")
        if edge["motion_direction"] == "mixed":
            warnings.append(f"motion_mixed_at_{side}")
    if start["text_state"] != end["text_state"]:
        warnings.append("text_state_change")
    if start["motion_direction"] != end["motion_direction"]:
        warnings.append("motion_direction_change")
    return warnings


def _review_id(normalized) -> str:
    blob = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _emit_edge(edge) -> dict:
    return {
        "luminance": _emit(edge["luminance"]),
        "color": {channel: _emit(edge["color"][channel])
                  for channel in COLOR_CHANNELS},
        "audio_level": _emit(edge["audio_level"]),
        "text_state": edge["text_state"],
        "motion_direction": edge["motion_direction"],
        "motion_speed": _emit(edge["motion_speed"]),
    }


def review_loop_seam(request) -> dict:
    """Valide les mesures déclarées et retourne une revue NON appliquée.

    Aucune correction, aucune application, aucune prédiction :
    écarts exacts par dimension, pire écart, verdict prudent
    calculé, avertissements bornés (troncature signalée) et
    suggestions d'inspection humaine dans un ensemble fermé.
    Idempotente, sans mutation de l'entrée.
    """
    _check_keys(request, _REQUEST_KEYS, _REQUEST_KEYS - {"claimed_verdict"},
                "request")
    if request["schema"] != SCHEMA:
        _fail("unknown_schema", f"schema doit être {SCHEMA}")
    clip_id = request["clip_id"]
    if not isinstance(clip_id, str) or not _CLIP_ID_RE.match(clip_id):
        _fail("invalid_clip_id",
              "clip_id doit être un identifiant simple "
              "[A-Za-z0-9_-]{1,64} (aucun chemin)")
    duration = _rational(request["duration_seconds"], "duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", "duration_seconds hors (0, 3600]")
    window = _rational(request["seam_window_seconds"], "seam_window_seconds")
    if window <= 0:
        _fail("seam_window_out_of_bounds", "seam_window_seconds doit être > 0")
    if 2 * window > duration:
        _fail("seam_window_overlap",
              "fenêtres de début et de fin chevauchantes : "
              "2 × seam_window_seconds > duration_seconds")
    method = _closed(request["method"], METHODS, "unknown_method", "method")
    confidence = _unit(request["confidence"], "confidence")

    _check_keys(request["thresholds"], _THRESHOLD_KEYS, _THRESHOLD_KEYS,
                "thresholds")
    warn_gap = _unit(request["thresholds"]["warn_gap"], "thresholds.warn_gap")
    max_gap = _unit(request["thresholds"]["max_gap"], "thresholds.max_gap")
    if warn_gap > max_gap:
        _fail("incoherent_thresholds",
              f"warn_gap {warn_gap} > max_gap {max_gap}")

    start = _parse_edge(request["start"], "start")
    end = _parse_edge(request["end"], "end")
    _check_keys(request["similarities"], _SIMILARITY_KEYS, _SIMILARITY_KEYS,
                "similarities")
    similarities = {
        name: _unit(request["similarities"][name], f"similarities.{name}")
        for name in ("visual", "audio", "text", "motion")
    }

    channel_gaps = {
        channel: abs(start["color"][channel] - end["color"][channel])
        for channel in COLOR_CHANNELS
    }
    gaps = {
        "visual": 1 - similarities["visual"],
        "audio": 1 - similarities["audio"],
        "luminance": abs(start["luminance"] - end["luminance"]),
        # Pire canal : prudent, jamais une moyenne qui masquerait
        # un canal très différent.
        "color": max(channel_gaps.values()),
        "audio_level": abs(start["audio_level"] - end["audio_level"]),
        "text": 1 - similarities["text"],
        "motion": 1 - similarities["motion"],
        "motion_speed": abs(start["motion_speed"] - end["motion_speed"]),
    }
    _check_coherence(start, end, similarities, gaps)

    worst_gap = max(gaps[dimension] for dimension in DIMENSIONS)
    worst_dimensions = [dimension for dimension in DIMENSIONS
                        if gaps[dimension] == worst_gap]

    categorical = _categorical_warnings(start, end, confidence)
    if worst_gap > max_gap:
        verdict = "fail"
    elif worst_gap > warn_gap or categorical:
        verdict = "review"
    else:
        verdict = "pass"

    if "claimed_verdict" in request:
        # Présent mais null = refusé : absent et null ne sont pas
        # confondus (fail-closed, pas d'ambiguïté silencieuse).
        claimed = _closed(request["claimed_verdict"], VERDICTS,
                          "unknown_verdict", "claimed_verdict")
        if VERDICTS.index(claimed) < VERDICTS.index(verdict):
            _fail("unsafe_claimed_verdict",
                  f"verdict « {claimed} » revendiqué alors que le "
                  f"verdict calculé prudent est « {verdict} »")

    # Avertissements chiffrés triés par gravité décroissante
    # (écart décroissant, ordre fixe des dimensions à égalité),
    # puis avertissements catégoriels. Bornés, troncature signalée.
    ranked = sorted(
        (dimension for dimension in DIMENSIONS if gaps[dimension] > warn_gap),
        key=lambda dimension: (-gaps[dimension], DIMENSIONS.index(dimension)),
    )
    all_warnings = [
        f"{dimension}_gap_above_{'max' if gaps[dimension] > max_gap else 'warn'}"
        for dimension in ranked
    ] + categorical
    warnings = all_warnings[:MAX_WARNINGS]
    omitted = len(all_warnings) - len(warnings)

    flagged = {dimension for dimension in DIMENSIONS
               if gaps[dimension] > warn_gap}
    suggestions = []
    if flagged & {"visual", "luminance", "color"}:
        suggestions.append("inspect_first_last_frames")
    if flagged & {"audio", "audio_level"}:
        suggestions.append("listen_to_seam_join")
    if "text" in flagged or any(w.startswith("text_") for w in categorical):
        suggestions.append("check_text_across_seam")
    if flagged & {"motion", "motion_speed"} or any(
            w.startswith("motion_") for w in categorical):
        suggestions.append("check_motion_across_seam")
    if "low_confidence" in categorical:
        suggestions.append("confirm_declared_measures")
    if not suggestions:
        suggestions.append("human_visual_check_of_seam")

    normalized = {
        "schema": SCHEMA,
        "clip_id": clip_id,
        "duration_seconds": _emit(duration),
        "seam_window_seconds": _emit(window),
        "method": method,
        "confidence": _emit(confidence),
        "thresholds": {"warn_gap": _emit(warn_gap), "max_gap": _emit(max_gap)},
        "start": _emit_edge(start),
        "end": _emit_edge(end),
        "similarities": {name: _emit(similarities[name])
                         for name in ("visual", "audio", "text", "motion")},
    }
    return {
        "schema": REVIEW_SCHEMA,
        "review_id": _review_id(normalized),
        "applied": False,
        "auto_correction": False,
        "requires_human_review": True,
        "retention_prediction": "not_predicted",
        "clip_id": clip_id,
        "method": method,
        "confidence": _emit(confidence),
        "duration_seconds": _emit(duration),
        "seam_window_seconds": _emit(window),
        "thresholds": {"warn_gap": _emit(warn_gap), "max_gap": _emit(max_gap)},
        "verdict": verdict,
        "gaps": {dimension: _emit(gaps[dimension]) for dimension in DIMENSIONS},
        "color_channel_gaps": {channel: _emit(channel_gaps[channel])
                               for channel in COLOR_CHANNELS},
        "worst_gap": _emit(worst_gap),
        "worst_dimensions": worst_dimensions,
        "warnings": warnings,
        "warnings_truncated": omitted > 0,
        "warnings_omitted_count": omitted,
        "review_suggestions": suggestions,
        "declared": {
            "start": normalized["start"],
            "end": normalized["end"],
            "similarities": normalized["similarities"],
        },
    }
