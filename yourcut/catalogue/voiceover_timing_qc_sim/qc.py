"""Prototype — contrat QC timing voix off IA SIMULÉ (logique pure, non câblé).

QC *déclaratif* du timing d'une voix off déjà décrite : segments
script/voix bornés et ordonnés (début/fin exacts en millisecondes
entières, nombre de mots exact ou texte borné compté puis oublié),
pauses, débit mots/minute, alignement aux bornes de plans déclarés.

Aucun audio réel n'est lu, analysé ni synthétisé ; aucune correction
n'est appliquée. La sortie est une *proposition de revue* seulement
(``applied=False`` toujours) : verdict calculé, métriques exactes
(fractions réduites, aucun flottant), violations et avertissements
bornés avec troncature signalée.

Contrat fail-closed : tout écart structurel lève
``VoiceoverTimingQcRefusal`` avec un ``code`` nommé — champs inconnus,
champs de chemin/URL, demandes de synthèse ou de correction
automatique, booléens déguisés en nombres, flottants (même entiers,
NaN, infinis), chaînes numériques, chevauchements, doublons,
segments/plans hors durée, références de plan inconnues. Les erreurs
ne contiennent jamais le texte ni aucune valeur fournie (seulement le
code et un chemin de champ à indices).

Frontière refus / verdict : structure invalide = refus nommé ;
structure valide mais timing hors seuils = rapport avec
``verdict`` ``pass`` / ``review`` (avertissements seuls) / ``fail``
(au moins une violation). Fonction pure : entrée jamais mutée,
résultat déterministe et idempotent.
"""
from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

# --- Bornes du contrat -------------------------------------------------------
MAX_DURATION_MS = 14_400_000          # 4 h
MAX_SEGMENTS = 1000
MAX_SHOTS = 1000
MAX_TEXT_CHARS = 2000
MAX_WORDS_PER_SEGMENT = 1000
MAX_ID_CHARS = 64
MAX_VIOLATIONS_RETURNED = 100
MAX_WARNINGS_RETURNED = 50
MAX_REVIEW_ACTIONS_RETURNED = 100

DEFAULT_THRESHOLDS = {
    "min_wpm": 110,
    "max_wpm": 190,
    "max_pause_ms": 3000,
    "min_pause_ms": 120,
    "max_shot_outside_ms": 250,
    "min_coverage_permille": 0,
    "max_declared_wpm_deviation_permille": 100,
}
_THRESHOLD_RANGES = {
    "min_wpm": (30, 400),
    "max_wpm": (30, 600),
    "max_pause_ms": (0, 60_000),
    "min_pause_ms": (0, 60_000),
    "max_shot_outside_ms": (0, 60_000),
    "min_coverage_permille": (0, 1000),
    "max_declared_wpm_deviation_permille": (0, 1000),
}

_TOP_FIELDS = frozenset({"duration_ms", "segments", "shots", "thresholds",
                         "declared_wpm"})
_SEGMENT_FIELDS = frozenset({"segment_id", "start_ms", "end_ms",
                             "word_count", "text", "shot_id"})
_SHOT_FIELDS = frozenset({"shot_id", "start_ms", "end_ms"})

# Champs refusés avec un code dédié, où qu'ils apparaissent (récursif).
_PATH_FIELDS = frozenset({
    "path", "file", "file_path", "filepath", "audio_path", "audio_file",
    "input_file", "output_file", "output_path", "source", "url", "uri",
    "href", "directory", "folder", "filename", "file_name",
})
_AUTO_FIELDS = frozenset({
    "synthesize", "synthesis", "tts", "voice_clone", "clone_voice",
    "generate_audio", "render", "render_audio", "auto_correct",
    "autocorrect", "apply", "apply_corrections", "correction",
    "corrections", "fix", "rewrite", "retime", "auto_retime",
})

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
# Motif de chemin dans un texte libre : URL, chemin Unix multi-segments,
# chemin Windows. Un simple « et/ou » reste du texte ordinaire.
_PATH_VALUE_RE = re.compile(r"(://|\\\\|(?:/[\w.\-]+){2,}|[A-Za-z]:\\)")


class VoiceoverTimingQcRefusal(ValueError):
    """Refus nommé du contrat. Ne contient aucune valeur fournie."""

    def __init__(self, code: str, field: str) -> None:
        self.code = code
        self.field = field
        super().__init__(f"{code} at {field}")


def _refuse(code: str, field: str) -> None:
    raise VoiceoverTimingQcRefusal(code, field)


MAX_PAYLOAD_DEPTH = 8


def _scan_forbidden(value: Any, field: str, depth: int = 0) -> None:
    """Refuse récursivement champs chemin/URL et synthèse/correction auto.

    Le chemin d'erreur ne reprend jamais un nom de champ fourni (seul le
    nom constant du champ interdit est cité) : rien n'est échoé.
    """
    if depth > MAX_PAYLOAD_DEPTH:
        _refuse("PAYLOAD_TOO_DEEP", field)
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                _refuse("NON_STRING_FIELD", field)
            lowered = key.lower()
            if lowered in _PATH_FIELDS:
                _refuse("FORBIDDEN_PATH_FIELD", f"{field}.{lowered}")
            if lowered in _AUTO_FIELDS:
                _refuse("FORBIDDEN_AUTO_ACTION_FIELD", f"{field}.{lowered}")
            _scan_forbidden(item, field, depth + 1)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _scan_forbidden(item, f"{field}[{index}]", depth + 1)


def _check_exact_int(value: Any, field: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        _refuse("BOOLEAN_AS_NUMBER", field)
    if isinstance(value, float):
        _refuse("FLOAT_NOT_ALLOWED", field)
    if not isinstance(value, int):
        _refuse("INTEGER_REQUIRED", field)
    if value < low or value > high:
        _refuse("VALUE_OUT_OF_BOUNDS", field)
    return value


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str):
        _refuse("ID_MUST_BE_STRING", field)
    if len(value) > MAX_ID_CHARS or not _ID_RE.match(value):
        _refuse("ID_NOT_OPAQUE", field)
    return value


def _check_unknown(mapping: dict, allowed: frozenset, field: str) -> None:
    for key in mapping:
        if key not in allowed:
            # Nom du champ inconnu jamais échoé (peut contenir n'importe quoi).
            _refuse("UNKNOWN_FIELD", field)


def _word_count(segment: dict, field: str) -> int:
    has_count = "word_count" in segment
    has_text = "text" in segment
    if has_count and has_text:
        _refuse("WORD_COUNT_AND_TEXT_BOTH_PRESENT", field)
    if not has_count and not has_text:
        _refuse("WORD_COUNT_OR_TEXT_REQUIRED", field)
    if has_count:
        return _check_exact_int(segment["word_count"], f"{field}.word_count",
                                1, MAX_WORDS_PER_SEGMENT)
    text = segment["text"]
    if not isinstance(text, str):
        _refuse("TEXT_MUST_BE_STRING", f"{field}.text")
    if not text or len(text) > MAX_TEXT_CHARS:
        _refuse("TEXT_OUT_OF_BOUNDS", f"{field}.text")
    if any(ord(ch) < 0x20 and ch not in "\n\t" for ch in text):
        _refuse("TEXT_CONTROL_CHARACTER", f"{field}.text")
    if _PATH_VALUE_RE.search(text):
        _refuse("FORBIDDEN_PATH_VALUE", f"{field}.text")
    words = len(text.split())
    if words < 1 or words > MAX_WORDS_PER_SEGMENT:
        _refuse("TEXT_WORD_COUNT_OUT_OF_BOUNDS", f"{field}.text")
    return words


def _parse_shots(raw: Any, duration_ms: int) -> dict:
    shots: dict[str, dict] = {}
    if raw is None:
        return shots
    if not isinstance(raw, list):
        _refuse("SHOTS_MUST_BE_LIST", "shots")
    if len(raw) > MAX_SHOTS:
        _refuse("TOO_MANY_SHOTS", "shots")
    prev_start = prev_end = None
    for index, shot in enumerate(raw):
        field = f"shots[{index}]"
        if not isinstance(shot, dict):
            _refuse("SHOT_MUST_BE_OBJECT", field)
        _check_unknown(shot, _SHOT_FIELDS, field)
        for required in ("shot_id", "start_ms", "end_ms"):
            if required not in shot:
                _refuse("MISSING_FIELD", f"{field}.{required}")
        shot_id = _check_id(shot["shot_id"], f"{field}.shot_id")
        if shot_id in shots:
            _refuse("DUPLICATE_SHOT_ID", f"{field}.shot_id")
        start = _check_exact_int(shot["start_ms"], f"{field}.start_ms",
                                 -MAX_DURATION_MS, MAX_DURATION_MS)
        end = _check_exact_int(shot["end_ms"], f"{field}.end_ms",
                               -MAX_DURATION_MS, MAX_DURATION_MS)
        if start < 0 or end > duration_ms:
            _refuse("SHOT_OUT_OF_DURATION", field)
        if end <= start:
            _refuse("SHOT_EMPTY_RANGE", field)
        if prev_start is not None and start < prev_start:
            _refuse("SHOTS_OUT_OF_ORDER", field)
        if prev_end is not None and start < prev_end:
            _refuse("SHOT_OVERLAP", field)
        shots[shot_id] = {"shot_id": shot_id, "start_ms": start, "end_ms": end}
        prev_start, prev_end = start, end
    return shots


def _parse_thresholds(raw: Any) -> dict:
    thresholds = dict(DEFAULT_THRESHOLDS)
    if raw is None:
        return thresholds
    if not isinstance(raw, dict):
        _refuse("THRESHOLDS_MUST_BE_OBJECT", "thresholds")
    _check_unknown(raw, frozenset(_THRESHOLD_RANGES), "thresholds")
    for key, value in raw.items():
        low, high = _THRESHOLD_RANGES[key]
        thresholds[key] = _check_exact_int(value, f"thresholds.{key}", low, high)
    if thresholds["min_wpm"] >= thresholds["max_wpm"]:
        _refuse("WPM_RANGE_INVERTED", "thresholds")
    if thresholds["min_pause_ms"] > thresholds["max_pause_ms"]:
        _refuse("PAUSE_RANGE_INVERTED", "thresholds")
    return thresholds


def _fraction_payload(value: Fraction) -> dict:
    """Fraction exacte réduite + milli-unité arrondie demi-supérieur."""
    milli = (value.numerator * 1000 * 2 + value.denominator) // (2 * value.denominator) \
        if value >= 0 else -_fraction_payload(-value)["milli"]
    return {"numerator": value.numerator, "denominator": value.denominator,
            "milli": milli}


def evaluate_voiceover_timing(payload: Any) -> dict:
    """Évalue un timing voix off déclaré. Proposition de revue, jamais appliquée."""
    if not isinstance(payload, dict):
        _refuse("PAYLOAD_MUST_BE_OBJECT", "payload")
    _scan_forbidden(payload, "payload")
    _check_unknown(payload, _TOP_FIELDS, "payload")
    for required in ("duration_ms", "segments"):
        if required not in payload:
            _refuse("MISSING_FIELD", f"payload.{required}")

    duration_ms = _check_exact_int(payload["duration_ms"], "duration_ms",
                                   1, MAX_DURATION_MS)
    declared_wpm = None
    if "declared_wpm" in payload:
        declared_wpm = _check_exact_int(payload["declared_wpm"],
                                        "declared_wpm", 30, 600)
    thresholds = _parse_thresholds(payload.get("thresholds"))
    shots = _parse_shots(payload.get("shots"), duration_ms)

    raw_segments = payload["segments"]
    if not isinstance(raw_segments, list):
        _refuse("SEGMENTS_MUST_BE_LIST", "segments")
    if not raw_segments:
        _refuse("SEGMENTS_EMPTY", "segments")
    if len(raw_segments) > MAX_SEGMENTS:
        _refuse("TOO_MANY_SEGMENTS", "segments")

    segments = []
    seen_ids: set[str] = set()
    prev_start = prev_end = None
    for index, segment in enumerate(raw_segments):
        field = f"segments[{index}]"
        if not isinstance(segment, dict):
            _refuse("SEGMENT_MUST_BE_OBJECT", field)
        _check_unknown(segment, _SEGMENT_FIELDS, field)
        for required in ("segment_id", "start_ms", "end_ms"):
            if required not in segment:
                _refuse("MISSING_FIELD", f"{field}.{required}")
        segment_id = _check_id(segment["segment_id"], f"{field}.segment_id")
        if segment_id in seen_ids:
            _refuse("DUPLICATE_SEGMENT_ID", f"{field}.segment_id")
        seen_ids.add(segment_id)
        start = _check_exact_int(segment["start_ms"], f"{field}.start_ms",
                                 -MAX_DURATION_MS, MAX_DURATION_MS)
        end = _check_exact_int(segment["end_ms"], f"{field}.end_ms",
                               -MAX_DURATION_MS, MAX_DURATION_MS)
        if start < 0 or end > duration_ms:
            _refuse("SEGMENT_OUT_OF_DURATION", field)
        if end <= start:
            _refuse("SEGMENT_EMPTY_RANGE", field)
        if prev_start is not None and start < prev_start:
            _refuse("SEGMENTS_OUT_OF_ORDER", field)
        if prev_end is not None and start < prev_end:
            _refuse("SEGMENT_OVERLAP", field)
        words = _word_count(segment, field)
        shot_id = None
        if "shot_id" in segment and segment["shot_id"] is not None:
            shot_id = _check_id(segment["shot_id"], f"{field}.shot_id")
            if shot_id not in shots:
                _refuse("UNKNOWN_SHOT_REFERENCE", f"{field}.shot_id")
        segments.append({"segment_id": segment_id, "start_ms": start,
                         "end_ms": end, "word_count": words,
                         "shot_id": shot_id})
        prev_start, prev_end = start, end

    # --- Calculs exacts -------------------------------------------------------
    min_wpm, max_wpm = thresholds["min_wpm"], thresholds["max_wpm"]
    violations: list[dict] = []
    warnings: list[dict] = []
    review_actions: list[dict] = []
    metrics = []
    speech_ms = 0
    total_words = 0
    worst_id, worst_key = None, None  # (dépassement relatif, -marge) exact

    for segment in segments:
        seg_ms = segment["end_ms"] - segment["start_ms"]
        speech_ms += seg_ms
        total_words += segment["word_count"]
        wpm = Fraction(segment["word_count"] * 60_000, seg_ms)
        entry = {
            "segment_id": segment["segment_id"],
            "start_ms": segment["start_ms"],
            "end_ms": segment["end_ms"],
            "duration_ms": seg_ms,
            "word_count": segment["word_count"],
            "shot_id": segment["shot_id"],
            "wpm": _fraction_payload(wpm),
            "shot_start_offset_ms": None,
            "shot_end_offset_ms": None,
            "shot_outside_ms": None,
        }
        if wpm < min_wpm:
            violations.append({"code": "RATE_TOO_SLOW",
                               "segment_id": segment["segment_id"],
                               "wpm": _fraction_payload(wpm)})
            review_actions.append({
                "code": "REVIEW_SEGMENT_RATE",
                "segment_id": segment["segment_id"],
                "suggested_duration_ms_range": [
                    -(-segment["word_count"] * 60_000 // max_wpm),
                    segment["word_count"] * 60_000 // min_wpm]})
            key = (Fraction(min_wpm) - wpm) / min_wpm
        elif wpm > max_wpm:
            violations.append({"code": "RATE_TOO_FAST",
                               "segment_id": segment["segment_id"],
                               "wpm": _fraction_payload(wpm)})
            review_actions.append({
                "code": "REVIEW_SEGMENT_RATE",
                "segment_id": segment["segment_id"],
                "suggested_duration_ms_range": [
                    -(-segment["word_count"] * 60_000 // max_wpm),
                    segment["word_count"] * 60_000 // min_wpm]})
            key = (wpm - max_wpm) / max_wpm
        else:
            margin = min(wpm - min_wpm, max_wpm - wpm)
            if margin * 20 <= (max_wpm - min_wpm):  # à 5 % de la plage d'un bord
                warnings.append({"code": "RATE_NEAR_LIMIT",
                                 "segment_id": segment["segment_id"]})
            key = -margin / (max_wpm - min_wpm)
        if worst_key is None or key > worst_key:
            worst_id, worst_key = segment["segment_id"], key

        if segment["shot_id"] is not None:
            shot = shots[segment["shot_id"]]
            start_offset = segment["start_ms"] - shot["start_ms"]
            end_offset = segment["end_ms"] - shot["end_ms"]
            outside = max(0, -start_offset) + max(0, end_offset)
            entry["shot_start_offset_ms"] = start_offset
            entry["shot_end_offset_ms"] = end_offset
            entry["shot_outside_ms"] = outside
            if outside > thresholds["max_shot_outside_ms"]:
                violations.append({"code": "SHOT_BOUNDS_EXCEEDED",
                                   "segment_id": segment["segment_id"],
                                   "shot_id": segment["shot_id"],
                                   "outside_ms": outside})
                review_actions.append({"code": "REVIEW_SHOT_ALIGNMENT",
                                       "segment_id": segment["segment_id"],
                                       "shot_id": segment["shot_id"]})
        elif shots:
            warnings.append({"code": "SEGMENT_WITHOUT_SHOT",
                             "segment_id": segment["segment_id"]})
        metrics.append(entry)

    pauses = []
    leading = segments[0]["start_ms"]
    trailing = duration_ms - segments[-1]["end_ms"]
    if leading > thresholds["max_pause_ms"]:
        warnings.append({"code": "LEADING_PAUSE_LONG", "pause_ms": leading})
    if trailing > thresholds["max_pause_ms"]:
        warnings.append({"code": "TRAILING_PAUSE_LONG", "pause_ms": trailing})
    for prev, nxt in zip(segments, segments[1:]):
        gap = nxt["start_ms"] - prev["end_ms"]
        pauses.append({"after_segment_id": prev["segment_id"],
                       "before_segment_id": nxt["segment_id"],
                       "pause_ms": gap})
        if gap > thresholds["max_pause_ms"]:
            violations.append({"code": "PAUSE_TOO_LONG",
                               "after_segment_id": prev["segment_id"],
                               "pause_ms": gap})
            review_actions.append({"code": "REVIEW_PAUSE",
                                   "after_segment_id": prev["segment_id"]})
        elif 0 < gap < thresholds["min_pause_ms"]:
            warnings.append({"code": "PAUSE_VERY_SHORT",
                             "after_segment_id": prev["segment_id"],
                             "pause_ms": gap})

    coverage = Fraction(speech_ms * 1000, duration_ms)  # pour mille exact
    if coverage < thresholds["min_coverage_permille"]:
        violations.append({"code": "COVERAGE_TOO_LOW",
                           "coverage_permille": _fraction_payload(coverage)})
        review_actions.append({"code": "REVIEW_COVERAGE"})

    overall_speech_wpm = Fraction(total_words * 60_000, speech_ms)
    overall_total_wpm = Fraction(total_words * 60_000, duration_ms)
    declared_deviation = None
    if declared_wpm is not None:
        declared_deviation = abs(overall_speech_wpm - declared_wpm) \
            * 1000 / declared_wpm
        if declared_deviation > thresholds["max_declared_wpm_deviation_permille"]:
            violations.append({
                "code": "DECLARED_WPM_DEVIATION",
                "deviation_permille": _fraction_payload(declared_deviation)})
            review_actions.append({"code": "REVIEW_DECLARED_WPM"})

    verdict = "fail" if violations else ("review" if warnings else "pass")
    return {
        "schema": "voiceover-timing-qc-sim/1",
        "proposal_only": True,
        "applied": False,
        "verdict": verdict,
        "duration_ms": duration_ms,
        "segment_count": len(segments),
        "total_words": total_words,
        "speech_ms": speech_ms,
        "leading_pause_ms": leading,
        "trailing_pause_ms": trailing,
        "coverage_permille": _fraction_payload(coverage),
        "overall_speech_wpm": _fraction_payload(overall_speech_wpm),
        "overall_total_wpm": _fraction_payload(overall_total_wpm),
        "declared_wpm": declared_wpm,
        "declared_wpm_deviation_permille":
            _fraction_payload(declared_deviation)
            if declared_deviation is not None else None,
        "worst_segment_id": worst_id,
        "thresholds": thresholds,
        "segments": metrics,
        "pauses": pauses,
        "violations": violations[:MAX_VIOLATIONS_RETURNED],
        "violations_total": len(violations),
        "violations_truncated": len(violations) > MAX_VIOLATIONS_RETURNED,
        "warnings": warnings[:MAX_WARNINGS_RETURNED],
        "warnings_total": len(warnings),
        "warnings_truncated": len(warnings) > MAX_WARNINGS_RETURNED,
        "review_actions": review_actions[:MAX_REVIEW_ACTIONS_RETURNED],
        "review_actions_total": len(review_actions),
        "review_actions_truncated":
            len(review_actions) > MAX_REVIEW_ACTIONS_RETURNED,
    }

