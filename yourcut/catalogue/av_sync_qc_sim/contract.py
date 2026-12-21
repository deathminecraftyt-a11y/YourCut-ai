"""Contrat QC déclaratif « synchronisation audio-vidéo » — logique pure.

But : définir ce qu'une IA peut conclure, et ce qui doit être refusé,
à partir de repères bouche/son **déjà décrits par l'hôte**, avant tout
branchement moteur. Aucun média n'est lu, aucune synchronisation n'est
mesurée, aucun décalage n'est appliqué : les instants sont des
déclarations d'entrée, le contrat ne fait que les valider, calculer
des statistiques exactes et émettre une proposition à revoir.

Ce prototype ne duplique ni la synchronisation multicaméra, ni le
doublage/traduction, ni la transcription/diarisation, ni l'analyse
audio : il ne connaît ni identité, ni locuteur, ni visage, ni chemin
de fichier. Un repère dit seulement « à cet instant vidéo déclaré
correspond cet instant audio déclaré (ou cet offset signé déclaré) ».

Sémantique : pour un repère, ``offset = instant_audio - instant_vidéo``
(secondes, signé). Offset positif = le son déclaré arrive après
l'image déclarée (audio en retard) ; le décalage constant candidat
qui compenserait un offset médian ``m`` est donc ``-m``. Il n'est
jamais appliqué ici.

Exactitude : durées, instants, offsets, tolérance, dérive maximale et
confiances sont des rationnels exacts ``{"num": int, "den": int}``
(``fractions.Fraction`` en interne). Aucun float n'est accepté en
entrée (un float n'est pas exact ; NaN/Inf sont donc refusés par
construction), aucun booléen déguisé en entier, aucun float en sortie.

Confiance : chaque repère porte une confiance rationnelle dans
[0, 1], mais elle est **déclarée, non vérifiée**
(``measurement_status: "declared_unverified"``). Aucun verdict ne
revendique « safe » : les verdicts calculés portent le suffixe
``_declared`` et un verdict optimiste revendiqué par la demande est
refusé s'il dépasse le verdict calculé.

Règles fail-closed :
- deux objets fermés : déclaration hôte et demande IA ; clés
  inconnues refusées partout, champs d'identité/biométrie, chemins
  et correction automatique refusés nommément, à toute profondeur ;
- repères bornés (2 à 256), identifiants opaques uniques, instants
  vidéo strictement croissants (doublon ou non-monotone = refus),
  instants audio dérivés strictement croissants, tout instant dans
  [0, durée] ; exactement un de ``audio_time_seconds`` /
  ``offset_seconds`` par repère ;
- politique de correction proposée fermée : ``none``,
  ``propose_constant_shift``, ``propose_review_only``. Toute demande
  d'application automatique est refusée, pas dégradée ;
- sortie = proposition seulement (``applied: False``,
  ``auto_correction: False``, aucun segment désigné pour
  suppression). Une correction future exigerait plan exact, aperçu
  et approbation humaine, hors de ce prototype ;
- avertissements et repères émis bornés, triés, troncature signalée
  avec totaux ; fonction pure, idempotente, sans mutation d'entrée.

Voir docs/catalogue/av-sync-qc-sim.md.
"""

from __future__ import annotations

import hashlib
import json
import re
from fractions import Fraction

HOST_SCHEMA = "yourcut.av-sync-qc-host/1"
REQUEST_SCHEMA = "yourcut.av-sync-qc-request/1"
REPORT_SCHEMA = "yourcut.av-sync-qc-report/1"

MIN_MARKERS = 2
MAX_MARKERS = 256
MAX_DURATION_SECONDS = Fraction(86400)        # 24 h
MAX_ABS_OFFSET_SECONDS = Fraction(30)         # au-delà : absurde pour du QC sync
MAX_TOLERANCE_SECONDS = Fraction(2)
MAX_DRIFT_SECONDS = Fraction(10)
MAX_DENOMINATOR = 10 ** 9                     # résolution ns / échantillon 192 kHz
MAX_NUMERATOR = 10 ** 18
MAX_WARNINGS_SHOWN = 16
MAX_MARKERS_SHOWN = 64
MAX_SCAN_DEPTH = 8
# Seuils de contrat (choix documentés, non étalonnés sur média réel) :
LOW_CONFIDENCE_FLOOR = Fraction(3, 10)        # min < 3/10 -> inconclusive
CONFIDENCE_WARNING_BELOW = Fraction(9, 10)    # avertissement si min < 9/10

MARKER_KINDS = (
    "mouth_closure",
    "mouth_opening",
    "sound_onset",
    "clap",
    "impact",
    "beep",
    "manual",
)
CORRECTION_POLICIES = ("none", "propose_constant_shift", "propose_review_only")
VERDICTS = (
    "in_sync_declared",
    "constant_offset_declared",
    "drift_to_review_declared",
    "inconclusive_declared",
)
# Rang d'optimisme : revendiquer plus optimiste que le calcul = refus.
_VERDICT_RANK = {
    "inconclusive_declared": 0,
    "drift_to_review_declared": 1,
    "constant_offset_declared": 2,
    "in_sync_declared": 3,
}

_OPAQUE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_HOST_KEYS = {"schema", "asset_id", "duration_seconds", "markers"}
_MARKER_KEYS = {
    "marker_id", "kind", "video_time_seconds",
    "audio_time_seconds", "offset_seconds", "confidence",
}
_REQUEST_KEYS = {
    "schema", "tolerance_seconds", "max_drift_seconds",
    "correction_policy", "claimed_verdict",
}
_RATIONAL_KEYS = {"num", "den"}

# Champs refusés nommément, quelle que soit la profondeur où ils
# apparaissent : le contrat ne doit jamais devenir un canal d'identité,
# de chemin libre ou d'application automatique.
_IDENTITY_KEYS = {
    "identity", "person", "person_id", "speaker", "speaker_id",
    "face", "face_id", "biometric", "biometrics", "voiceprint",
    "name", "gender", "age",
}
_PATH_KEYS = {
    "path", "file", "filename", "file_path", "url", "uri", "href",
    "directory", "folder",
}
_AUTO_KEYS = {
    "auto_apply", "apply", "applied", "auto_correct",
    "auto_correction", "automatic_correction", "shift_now",
    "delete_segments", "segments_to_delete", "remove_segments",
}
_AUTO_POLICY_VALUES = {
    "auto", "auto_apply", "apply", "automatic", "auto_correct",
    "apply_shift", "fix",
}


class AvSyncQcError(ValueError):
    """Refus du contrat, avec code machine stable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str):
    raise AvSyncQcError(code, message)


def _scan_forbidden(obj, what, depth=0):
    """Refuse nommément identité / chemin / auto-correction, en profondeur.

    Borné en profondeur : une structure absurdement imbriquée est un
    refus nommé, pas un RecursionError. Les clés non-chaînes sont
    refusées ici aussi (sinon trier des clés mixtes planterait).
    """
    if depth > MAX_SCAN_DEPTH:
        _fail("structure_too_deep", f"{what} : imbrication au-delà de {MAX_SCAN_DEPTH}")
    if isinstance(obj, dict):
        for key, value in obj.items():
            if not isinstance(key, str):
                _fail("non_string_key", f"{what} : clé non-chaîne {type(key).__name__}")
            lowered = key.lower()
            if lowered in _IDENTITY_KEYS:
                _fail("identity_field_forbidden",
                      f"{what}.{key} : aucune identité/biométrie dans ce contrat")
            if lowered in _PATH_KEYS:
                _fail("path_field_forbidden",
                      f"{what}.{key} : aucun chemin libre dans ce contrat")
            if lowered in _AUTO_KEYS:
                _fail("auto_correction_forbidden",
                      f"{what}.{key} : aucune correction automatique")
            _scan_forbidden(value, f"{what}.{key}", depth + 1)
    elif isinstance(obj, list):
        if len(obj) > MAX_MARKERS * 4:
            _fail("structure_too_large", f"{what} : liste au-delà des bornes")
        for index, item in enumerate(obj):
            _scan_forbidden(item, f"{what}[{index}]", depth + 1)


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
    Les bornes sont vérifiées avant de construire la Fraction.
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


def _opaque_id(value, what) -> str:
    if not isinstance(value, str) or len(value) > 64 \
            or not _OPAQUE_ID_RE.match(value):
        _fail("invalid_opaque_id",
              f"{what} doit être un identifiant opaque [A-Za-z0-9_-]{{1,64}}")
    return value


def _parse_marker(raw, index, duration) -> dict:
    what = f"markers[{index}]"
    _check_keys(raw, _MARKER_KEYS,
                {"marker_id", "kind", "video_time_seconds", "confidence"},
                what)
    marker_id = _opaque_id(raw["marker_id"], f"{what}.marker_id")
    kind = raw["kind"]
    if not isinstance(kind, str) or kind not in MARKER_KINDS:
        _fail("unknown_marker_kind", f"{what}.kind hors ensemble fermé {MARKER_KINDS}")
    video = _rational(raw["video_time_seconds"], f"{what}.video_time_seconds")
    if video < 0 or video > duration:
        _fail("marker_out_of_duration", f"{what}.video_time_seconds hors [0, durée]")

    has_audio = "audio_time_seconds" in raw
    has_offset = "offset_seconds" in raw
    if has_audio == has_offset:
        _fail("marker_audio_xor_offset",
              f"{what} : exactement un de audio_time_seconds / offset_seconds")
    if has_audio:
        audio = _rational(raw["audio_time_seconds"], f"{what}.audio_time_seconds")
        offset = audio - video
    else:
        offset = _rational(raw["offset_seconds"], f"{what}.offset_seconds")
        audio = video + offset
    if abs(offset) > MAX_ABS_OFFSET_SECONDS:
        _fail("offset_out_of_bounds",
              f"{what} : |offset| au-delà de {MAX_ABS_OFFSET_SECONDS} s")
    if audio < 0 or audio > duration:
        _fail("marker_out_of_duration",
              f"{what} : instant audio déclaré/dérivé hors [0, durée]")

    confidence = _rational(raw["confidence"], f"{what}.confidence")
    if confidence < 0 or confidence > 1:
        _fail("confidence_out_of_bounds", f"{what}.confidence hors [0, 1]")
    return {
        "marker_id": marker_id,
        "kind": kind,
        "video": video,
        "audio": audio,
        "offset": offset,
        "confidence": confidence,
    }


def _parse_host(host) -> tuple[str, Fraction, list]:
    _scan_forbidden(host, "host")
    _check_keys(host, _HOST_KEYS, _HOST_KEYS, "host")
    if host["schema"] != HOST_SCHEMA:
        _fail("unknown_schema", f"host.schema doit être {HOST_SCHEMA}")
    asset_id = _opaque_id(host["asset_id"], "host.asset_id")
    duration = _rational(host["duration_seconds"], "host.duration_seconds")
    if duration <= 0 or duration > MAX_DURATION_SECONDS:
        _fail("duration_out_of_bounds", "host.duration_seconds hors (0, 24 h]")
    raw_markers = host["markers"]
    if not isinstance(raw_markers, list):
        _fail("not_a_list", "host.markers doit être une liste")
    if not MIN_MARKERS <= len(raw_markers) <= MAX_MARKERS:
        _fail("marker_count_out_of_bounds",
              f"host.markers : {MIN_MARKERS} à {MAX_MARKERS} repères exigés")
    markers = [_parse_marker(raw, i, duration)
               for i, raw in enumerate(raw_markers)]

    ids = [m["marker_id"] for m in markers]
    if len(set(ids)) != len(ids):
        _fail("duplicate_marker", "marker_id dupliqué")
    for prev, cur in zip(markers, markers[1:]):
        if cur["video"] == prev["video"]:
            _fail("duplicate_marker_time",
                  "deux repères au même instant vidéo déclaré")
        if cur["video"] < prev["video"]:
            _fail("markers_not_monotonic",
                  "instants vidéo déclarés non strictement croissants")
        if cur["audio"] <= prev["audio"]:
            _fail("audio_not_monotonic",
                  "instants audio déclarés/dérivés non strictement croissants")
    return asset_id, duration, markers


def _parse_request(request) -> tuple[Fraction, Fraction, str, object]:
    _scan_forbidden(request, "request")
    _check_keys(request, _REQUEST_KEYS,
                {"schema", "tolerance_seconds", "max_drift_seconds",
                 "correction_policy"},
                "request")
    if request["schema"] != REQUEST_SCHEMA:
        _fail("unknown_schema", f"request.schema doit être {REQUEST_SCHEMA}")
    tolerance = _rational(request["tolerance_seconds"],
                          "request.tolerance_seconds")
    if tolerance <= 0 or tolerance > MAX_TOLERANCE_SECONDS:
        _fail("tolerance_out_of_bounds",
              f"request.tolerance_seconds hors (0, {MAX_TOLERANCE_SECONDS}]")
    max_drift = _rational(request["max_drift_seconds"],
                          "request.max_drift_seconds")
    if max_drift < 0 or max_drift > MAX_DRIFT_SECONDS:
        _fail("max_drift_out_of_bounds",
              f"request.max_drift_seconds hors [0, {MAX_DRIFT_SECONDS}]")
    policy = request["correction_policy"]
    if isinstance(policy, str) and policy.lower() in _AUTO_POLICY_VALUES:
        _fail("auto_correction_forbidden",
              "correction_policy : aucune application automatique")
    if not isinstance(policy, str) or policy not in CORRECTION_POLICIES:
        _fail("unknown_correction_policy",
              f"request.correction_policy hors ensemble fermé {CORRECTION_POLICIES}")
    claimed = request.get("claimed_verdict")
    if claimed is not None and claimed not in VERDICTS:
        _fail("unknown_verdict", f"claimed_verdict hors {VERDICTS}")
    return tolerance, max_drift, policy, claimed


def _median(sorted_values: list) -> Fraction:
    n = len(sorted_values)
    mid = n // 2
    if n % 2:
        return sorted_values[mid]
    return (sorted_values[mid - 1] + sorted_values[mid]) / 2


def _report_id(asset_id, duration, markers, tolerance, max_drift, policy):
    """Identifiant déterministe du contenu normalisé (idempotence)."""
    canonical = {
        "host_schema": HOST_SCHEMA,
        "request_schema": REQUEST_SCHEMA,
        "asset_id": asset_id,
        "duration_seconds": _emit(duration),
        "markers": [
            {
                "marker_id": m["marker_id"],
                "kind": m["kind"],
                "video_time_seconds": _emit(m["video"]),
                "audio_time_seconds": _emit(m["audio"]),
                "confidence": _emit(m["confidence"]),
            }
            for m in markers
        ],
        "tolerance_seconds": _emit(tolerance),
        "max_drift_seconds": _emit(max_drift),
        "correction_policy": policy,
    }
    blob = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def evaluate_av_sync_qc(host, request) -> dict:
    """Valide déclaration hôte + demande IA, retourne un rapport QC.

    Proposition seulement : rien n'est décalé, corrigé ni supprimé.
    Toute entrée invalide lève ``AvSyncQcError`` (aucun résultat
    partiel trompeur). Fonction pure : entrées non mutées, même
    entrée -> même rapport (même ``report_id``).
    """
    asset_id, duration, markers = _parse_host(host)
    tolerance, max_drift, policy, claimed = _parse_request(request)

    offsets = [m["offset"] for m in markers]
    sorted_offsets = sorted(offsets)
    median = _median(sorted_offsets)
    offset_min, offset_max = sorted_offsets[0], sorted_offsets[-1]
    spread = offset_max - offset_min

    # Dérive premier -> dernier repère et pente simple d'extrémités
    # (documentée : sensible aux repères extrêmes, pas une régression).
    drift = offsets[-1] - offsets[0]
    span = markers[-1]["video"] - markers[0]["video"]  # > 0 (monotone, >= 2)
    slope = drift / span                               # s d'offset par s vidéo
    slope_ppm = slope * 1_000_000

    within = sum(1 for o in offsets if abs(o) <= tolerance)
    within_median = sum(1 for o in offsets if abs(o - median) <= tolerance)
    total = len(markers)
    proportion_within = Fraction(within, total)
    proportion_within_median = Fraction(within_median, total)

    # Pire repère : plus grand |offset| ; départage déterministe par
    # instant vidéo puis identifiant (les instants sont uniques).
    worst = max(markers, key=lambda m: (abs(m["offset"]), m["video"]))
    min_confidence = min(m["confidence"] for m in markers)

    warnings = []
    for m in markers:
        if abs(m["offset"]) > tolerance:
            warnings.append(f"marker_out_of_tolerance:{m['marker_id']}")
        if abs(m["offset"] - median) > tolerance:
            warnings.append(f"marker_far_from_median:{m['marker_id']}")
        if m["confidence"] < CONFIDENCE_WARNING_BELOW:
            warnings.append(f"low_declared_confidence:{m['marker_id']}")
    if abs(drift) > max_drift:
        warnings.append("drift_exceeds_max_declared")
    if span < 1:
        # Pente d'extrémités sur moins d'une seconde : fragile, signalée.
        warnings.append("short_drift_span_declared")
    warnings = sorted(set(warnings))
    warnings_total = len(warnings)
    warnings_shown = warnings[:MAX_WARNINGS_SHOWN]

    # Verdict calculé, jamais revendiqué, jamais « safe ».
    if min_confidence < LOW_CONFIDENCE_FLOOR:
        verdict = "inconclusive_declared"
    elif within == total and abs(drift) <= max_drift:
        verdict = "in_sync_declared"
    elif abs(drift) > max_drift:
        # Dérive = premier -> dernier uniquement ; un repère médian
        # dispersé sans dérive d'extrémités est « inconclusive »,
        # pas une dérive inventée.
        verdict = "drift_to_review_declared"
    elif within_median == total:
        verdict = "constant_offset_declared"
    else:
        verdict = "inconclusive_declared"

    if claimed is not None and _VERDICT_RANK[claimed] > _VERDICT_RANK[verdict]:
        _fail("claimed_verdict_not_supported",
              f"verdict revendiqué « {claimed} » plus optimiste que le "
              f"verdict calculé « {verdict} » (confiance déclarée non vérifiée)")

    # Proposition seulement, selon la politique fermée demandée.
    if policy == "none" or verdict == "in_sync_declared":
        candidate = None
    elif verdict == "constant_offset_declared" \
            and policy == "propose_constant_shift":
        candidate = {
            "kind": "constant_shift_candidate",
            "shift_seconds": _emit(-median),
            "basis_median_offset_seconds": _emit(median),
            "applied": False,
            "requires": ["exact_plan", "preview", "human_approval"],
        }
    else:
        candidate = {
            "kind": "review_only",
            "reason_verdict": verdict,
            "applied": False,
            "requires": ["exact_plan", "preview", "human_approval"],
        }

    markers_out = [
        {
            "marker_id": m["marker_id"],
            "kind": m["kind"],
            "video_time_seconds": _emit(m["video"]),
            "audio_time_seconds": _emit(m["audio"]),
            "offset_seconds": _emit(m["offset"]),
            "confidence": _emit(m["confidence"]),
            "within_tolerance": abs(m["offset"]) <= tolerance,
        }
        for m in markers[:MAX_MARKERS_SHOWN]
    ]

    return {
        "schema": REPORT_SCHEMA,
        "report_id": _report_id(asset_id, duration, markers,
                                tolerance, max_drift, policy),
        "asset_id": asset_id,
        "measurement_status": "declared_unverified",
        "applied": False,
        "auto_correction": False,
        "deletion_proposed": False,
        "duration_seconds": _emit(duration),
        "tolerance_seconds": _emit(tolerance),
        "max_drift_seconds": _emit(max_drift),
        "correction_policy": policy,
        "verdict": verdict,
        "statistics": {
            "marker_count": total,
            "offset_median_seconds": _emit(median),
            "offset_min_seconds": _emit(offset_min),
            "offset_max_seconds": _emit(offset_max),
            "offset_spread_seconds": _emit(spread),
            "drift_first_to_last_seconds": _emit(drift),
            "drift_span_seconds": _emit(span),
            "drift_slope_seconds_per_second": _emit(slope),
            "drift_slope_ppm": _emit(slope_ppm),
            "within_tolerance_count": within,
            "within_tolerance_of_median_count": within_median,
            "proportion_within_tolerance": _emit(proportion_within),
            "proportion_within_tolerance_of_median":
                _emit(proportion_within_median),
            "min_declared_confidence": _emit(min_confidence),
        },
        "worst_marker": {
            "marker_id": worst["marker_id"],
            "kind": worst["kind"],
            "video_time_seconds": _emit(worst["video"]),
            "offset_seconds": _emit(worst["offset"]),
        },
        "candidate": candidate,
        "warnings": warnings_shown,
        "warnings_total": warnings_total,
        "warnings_truncated": warnings_total > len(warnings_shown),
        "markers": markers_out,
        "markers_total": total,
        "markers_truncated": total > len(markers_out),
    }
