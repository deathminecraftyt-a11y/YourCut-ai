"""Contrat QC déclaratif « artefacts de compression » — logique pure.

L'hôte (futur moteur séparé) déclare des segments où des artefacts de
compression ont **déjà été mesurés ailleurs** : type fermé
(``blocage`` / ``banding`` / ``ringing`` / ``perte_detail``),
début/fin exacts, sévérité et confiance déclarées, plus le codec et le
débit déclarés de l'encodage source (vocabulaire fermé, purement
descriptifs : aucune causalité n'est inférée). Ce prototype ne lit
aucun pixel, aucun média, aucun fichier, aucun réseau, n'expose aucun
outil MCP (le MCP Quantum unique reste la toute dernière étape) et
**ne réencode, ne corrige et n'applique rien** : la sortie est une
proposition de revue humaine seulement.

Exactitude : tous les temps et scores sont des rationnels canoniques
``{"num": int, "den": int}`` (``den > 0``, fraction réduite, zéro =
``0/1``). Tout flottant est refusé (``flottant_ambigu``) : un ``0.1``
binaire ne doit jamais décider d'un seuil. Tous les calculs (durées
affectées par type, proportion au-delà des seuils, excès de sévérité)
sont faits en ``fractions.Fraction`` et ressortent en rationnels
canoniques.

Verdict calculé (jamais déclaré par l'appelant) : un segment dépasse
si sa sévérité est **strictement** supérieure au seuil de son type
(égalité = conforme). ``conforme`` si aucun dépassement ;
``non_conforme`` si la proportion de durée en dépassement dépasse
strictement ``max_over_ratio`` ; ``a_revoir`` sinon (dépassements
présents mais dans la tolérance de proportion déclarée).

Fail-closed, refus nommés (``CompressionArtifactQcError.code``) :
champs inconnus/manquants, clés de chemin, clés de correction ou de
réencodage automatique (présentes = refus, quelle que soit leur
valeur), booléens déguisés en entiers (``True`` n'est pas ``1``),
rationnels non canoniques ou hors bornes, sévérité nulle pour un
artefact déclaré, segments non ordonnés, dupliqués, chevauchants ou
hors durée. Aucune correction, fusion, clipping ni troncature
silencieuse de l'entrée ; seule la liste de revue en sortie est
bornée par ``max_review_items``, avec troncature explicitement
signalée (``truncated`` + ``omitted_count``), de même que les
avertissements (``warnings_truncated``).

Fonction pure et sans état : ``evaluate(request)`` est idempotente et
ne mute jamais son entrée.
"""

from __future__ import annotations

import copy
import math
import re
from fractions import Fraction

SCHEMA = "yourcut.compression-artifact-qc/1"
REPORT_SCHEMA = "yourcut.compression-artifact-qc-report/1"

MAX_SEGMENTS = 512
MAX_DURATION_S = Fraction(43200)          # 12 h
MAX_RATIONAL_NUM = 10 ** 15               # anti-abus grands entiers
MAX_RATIONAL_DEN = 10 ** 9
MAX_REVIEW_ITEMS_RANGE = (1, 128)
MAX_BITRATE_KBPS_RANGE = (1, 1_000_000)   # débit déclaré, descriptif
MAX_WARNINGS = 8
_MAX_SCAN_DEPTH = 32

KINDS = ("blocage", "banding", "ringing", "perte_detail")
CODECS = ("h264", "h265", "av1", "vp9", "mpeg2", "inconnu")

# Confiance déclarée strictement sous ce seuil : avertissement (pas un
# verdict : seuls les seuils de sévérité et la proportion décident).
LOW_CONFIDENCE = Fraction(1, 2)
# Au-delà de cette part de la durée totale en segments déclarés,
# avertissement (idem, jamais un verdict).
HIGH_COVERAGE_RATIO = Fraction(1, 10)

VERDICTS = ("conforme", "a_revoir", "non_conforme")

# Clés interdites où qu'elles apparaissent, avec refus explicite
# plutôt que « clé inconnue » : chemins/accès d'un côté, correction
# ou réencodage automatique de l'autre.
FORBIDDEN_PATH_KEYS = frozenset({
    "path", "file", "filepath", "file_path", "url", "uri", "chemin",
    "fichier", "source_path", "media_path", "input", "output",
})
FORBIDDEN_FIX_KEYS = frozenset({
    "auto_fix", "autofix", "fix", "correct", "correction", "apply",
    "reencode", "re_encode", "reencodage", "transcode", "denoise",
    "deblock", "deband", "sharpen", "upscale", "action", "export",
})

_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REQUEST_KEYS = {"schema", "asset_id", "duration", "encoding",
                 "severity_thresholds", "max_over_ratio",
                 "max_review_items", "review_only", "segments"}
_ENCODING_KEYS = {"codec", "bitrate_kbps"}
_THRESHOLD_KEYS = set(KINDS)
_SEGMENT_KEYS = {"start", "end", "kind", "severity", "confidence"}
_RATIONAL_KEYS = {"num", "den"}


class CompressionArtifactQcError(ValueError):
    """Refus du contrat, avec code stable pour l'appelant IA."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _refuse(code, message):
    raise CompressionArtifactQcError(code, message)


def _scan_forbidden(node, depth=0):
    if depth > _MAX_SCAN_DEPTH:
        _refuse("request_too_deep", "demande imbriquée trop profondément")
    if isinstance(node, dict):
        if len(node) > 64:  # aucun objet valide n'a plus de 9 clés
            _refuse("request_too_large", "objet démesuré dans la demande")
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("invalid_key", "clé non textuelle dans la demande")
            lowered = key.lower()
            if lowered in FORBIDDEN_PATH_KEYS:
                _refuse("chemin_interdit",
                        f"clé de chemin/accès interdite : {key!r} — "
                        "asset_id opaque seulement, aucun média lu")
            if lowered in FORBIDDEN_FIX_KEYS:
                _refuse("correction_automatique_interdite",
                        f"clé de correction/réencodage interdite : "
                        f"{key!r} — ce QC propose une revue, il ne "
                        "corrige ni ne réencode rien")
            _scan_forbidden(value, depth + 1)
    elif isinstance(node, (list, tuple)):
        if len(node) > MAX_SEGMENTS:  # seule liste valide : segments
            _refuse("too_many_segments",
                    f"liste de {len(node)} éléments > {MAX_SEGMENTS} — "
                    "refus avant parcours, aucune troncature d'entrée")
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


def _strict_int(value, what):
    # bool est une sous-classe de int : un booléen déguisé est refusé,
    # un flottant (même 2.0) est ambigu et refusé aussi.
    if isinstance(value, bool):
        _refuse("booleen_deguise", f"{what} : booléen refusé, entier requis")
    if isinstance(value, float):
        _refuse("flottant_ambigu",
                f"{what} : flottant refusé, rationnel/entier exact requis")
    if not isinstance(value, int):
        _refuse("invalid_type", f"{what} doit être un entier")
    return value


def _rational(value, what):
    """Rationnel canonique {"num", "den"} -> Fraction, ou refus nommé."""
    if isinstance(value, bool):
        _refuse("booleen_deguise",
                f"{what} : booléen refusé, rationnel exact requis")
    if isinstance(value, float):
        _refuse("flottant_ambigu",
                f"{what} : flottant refusé, rationnel exact requis")
    if not isinstance(value, dict):
        _refuse("invalid_type",
                f"{what} doit être un rationnel {{\"num\", \"den\"}}")
    _closed_keys(value, _RATIONAL_KEYS, what)
    num = _strict_int(value["num"], f"{what}.num")
    den = _strict_int(value["den"], f"{what}.den")
    if den <= 0:
        _refuse("rationnel_non_canonique",
                f"{what} : den doit être > 0 (signe porté par num)")
    if abs(num) > MAX_RATIONAL_NUM or den > MAX_RATIONAL_DEN:
        _refuse("rationnel_hors_bornes",
                f"{what} : |num| <= {MAX_RATIONAL_NUM} et "
                f"den <= {MAX_RATIONAL_DEN} requis")
    if num == 0 and den != 1:
        _refuse("rationnel_non_canonique",
                f"{what} : zéro doit s'écrire 0/1")
    if math.gcd(abs(num), den) != 1:
        _refuse("rationnel_non_canonique",
                f"{what} : fraction non réduite ({num}/{den})")
    return Fraction(num, den)


def _out(fraction):
    return {"num": fraction.numerator, "den": fraction.denominator}


def _validate_segments(raw, duration):
    if not isinstance(raw, list):
        _refuse("invalid_type", "segments doit être une liste")
    if len(raw) > MAX_SEGMENTS:
        _refuse("too_many_segments",
                f"{len(raw)} segments > {MAX_SEGMENTS} — "
                "aucune troncature d'entrée")
    segments = []
    seen = set()
    previous = None
    for index, item in enumerate(raw):
        what = f"segments[{index}]"
        _closed_keys(item, _SEGMENT_KEYS, what)
        start = _rational(item["start"], f"{what}.start")
        end = _rational(item["end"], f"{what}.end")
        severity = _rational(item["severity"], f"{what}.severity")
        confidence = _rational(item["confidence"], f"{what}.confidence")
        kind = item["kind"]
        if kind not in KINDS:
            _refuse("invalid_kind",
                    f"{what}.kind hors vocabulaire fermé {list(KINDS)}")
        if not (0 <= severity <= 1):
            _refuse("severite_hors_bornes",
                    f"{what}.severity hors [0, 1]")
        if severity == 0:
            _refuse("severite_nulle_incoherente",
                    f"{what} : artefact déclaré mais sévérité nulle — "
                    "ne pas déclarer le segment plutôt que le déclarer "
                    "à zéro")
        if not (0 <= confidence <= 1):
            _refuse("confiance_hors_bornes",
                    f"{what}.confidence hors [0, 1]")
        if start < 0 or end > duration or start >= end:
            _refuse("segment_hors_duree",
                    f"{what} [{start}, {end}] hors [0, {duration}] "
                    "ou vide — aucun clipping")
        identity = (start, end, kind)
        if identity in seen:
            _refuse("segment_duplique",
                    f"{what} duplique un segment précédent "
                    f"[{start}, {end}] {kind}")
        seen.add(identity)
        if previous is not None:
            if start < previous["start"]:
                _refuse("segments_non_ordonnes",
                        f"{what} commence avant le segment précédent — "
                        "segments ordonnés requis, aucun tri silencieux")
            if start < previous["end"]:
                _refuse("chevauchement_segments",
                        f"{what} chevauche le segment précédent — "
                        "aucune fusion/résolution silencieuse")
        segment = {"index": index, "start": start, "end": end,
                   "kind": kind, "severity": severity,
                   "confidence": confidence, "duration": end - start}
        segments.append(segment)
        previous = segment
    return segments


def evaluate(request):
    """Évalue des artefacts déclarés et propose une revue (rien d'autre).

    Retourne un rapport JSON-sérialisable à rationnels canoniques.
    Lève ``CompressionArtifactQcError`` (code stable) sur toute entrée
    non conforme. Ne mute pas ``request`` ; deux appels identiques
    donnent deux rapports égaux.
    """
    if not isinstance(request, dict):
        _refuse("invalid_request", "la demande doit être un objet")
    _scan_forbidden(request)
    _closed_keys(request, _REQUEST_KEYS, "demande")
    if request["schema"] != SCHEMA:
        _refuse("invalid_schema", f"schema doit valoir {SCHEMA}")
    if request["review_only"] is not True:
        _refuse("revue_seulement_requise",
                "review_only doit valoir true (booléen exact) : "
                "ce QC ne produit qu'une proposition de revue")
    asset_id = request["asset_id"]
    if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id):
        _refuse("invalid_asset_id",
                "asset_id opaque borné requis (aucun chemin/URL)")
    duration = _rational(request["duration"], "duration")
    if duration <= 0 or duration > MAX_DURATION_S:
        _refuse("invalid_duration",
                f"duration doit être dans (0, {MAX_DURATION_S}] secondes")

    _closed_keys(request["encoding"], _ENCODING_KEYS, "encoding")
    codec = request["encoding"]["codec"]
    if codec not in CODECS:
        _refuse("invalid_codec",
                f"encoding.codec hors vocabulaire fermé {list(CODECS)}")
    bitrate = _strict_int(request["encoding"]["bitrate_kbps"],
                          "encoding.bitrate_kbps")
    if not (MAX_BITRATE_KBPS_RANGE[0] <= bitrate
            <= MAX_BITRATE_KBPS_RANGE[1]):
        _refuse("debit_hors_bornes",
                f"encoding.bitrate_kbps={bitrate} hors bornes "
                f"{MAX_BITRATE_KBPS_RANGE}")

    _closed_keys(request["severity_thresholds"], _THRESHOLD_KEYS,
                 "severity_thresholds")
    thresholds = {}
    for kind in KINDS:
        seuil = _rational(request["severity_thresholds"][kind],
                          f"severity_thresholds.{kind}")
        if not (0 <= seuil <= 1):
            _refuse("seuil_hors_bornes",
                    f"severity_thresholds.{kind}={seuil} hors [0, 1]")
        thresholds[kind] = seuil
    max_over_ratio = _rational(request["max_over_ratio"], "max_over_ratio")
    if not (0 <= max_over_ratio <= 1):
        _refuse("seuil_hors_bornes",
                f"max_over_ratio={max_over_ratio} hors [0, 1]")

    max_review_items = _strict_int(request["max_review_items"],
                                   "max_review_items")
    if not (MAX_REVIEW_ITEMS_RANGE[0] <= max_review_items
            <= MAX_REVIEW_ITEMS_RANGE[1]):
        _refuse("param_out_of_bounds",
                f"max_review_items={max_review_items} hors bornes "
                f"{MAX_REVIEW_ITEMS_RANGE}")

    segments = _validate_segments(request["segments"], duration)

    # --- Calculs exacts -------------------------------------------------
    for segment in segments:
        segment["threshold"] = thresholds[segment["kind"]]
        segment["over"] = segment["severity"] > segment["threshold"]

    total = sum((s["duration"] for s in segments), Fraction(0))
    over_segments = [s for s in segments if s["over"]]
    over_duration = sum((s["duration"] for s in over_segments),
                        Fraction(0))
    over_ratio = over_duration / duration

    by_kind = {}
    for kind in KINDS:
        group = [s for s in segments if s["kind"] == kind]
        group_over = [s for s in group if s["over"]]
        by_kind[kind] = {
            "count": len(group),
            "duration": _out(sum((s["duration"] for s in group),
                                 Fraction(0))),
            "over_count": len(group_over),
            "over_duration": _out(sum((s["duration"] for s in group_over),
                                      Fraction(0))),
            "max_severity": None if not group else _out(
                max(s["severity"] for s in group)),
        }

    # Pire segment : sévérité maximale, puis durée maximale, puis le
    # premier déclaré (règle d'égalité documentée, déterministe).
    worst = None
    for segment in segments:
        if worst is None or (segment["severity"], segment["duration"]) \
                > (worst["severity"], worst["duration"]):
            worst = segment

    over_items = [{
        "index": s["index"],
        "kind": s["kind"],
        "start": _out(s["start"]),
        "end": _out(s["end"]),
        "duration": _out(s["duration"]),
        "severity": _out(s["severity"]),
        "confidence": _out(s["confidence"]),
        "threshold": _out(s["threshold"]),
        "severity_excess": _out(s["severity"] - s["threshold"]),
        "raison": "depassement_seuil_severite",
    } for s in over_segments]

    if not over_segments:
        verdict = "conforme"
    elif over_ratio > max_over_ratio:  # égalité = dans la tolérance
        verdict = "non_conforme"
    else:
        verdict = "a_revoir"

    warnings = []
    if not segments:
        warnings.append("aucun_segment_declare")
    if codec == "inconnu":
        warnings.append("codec_inconnu")
    if any(s["confidence"] < LOW_CONFIDENCE for s in segments):
        warnings.append("confiance_faible_presente")
    if any(s["severity"] == 1 for s in segments):
        warnings.append("severite_maximale_presente")
    if segments and total / duration > HIGH_COVERAGE_RATIO:
        warnings.append("part_importante_de_la_duree")
    if len(segments) == MAX_SEGMENTS:
        warnings.append("plafond_segments_atteint")
    warnings_truncated = len(warnings) > MAX_WARNINGS
    warnings = warnings[:MAX_WARNINGS]

    review_items = over_items[:max_review_items]
    return {
        "schema": REPORT_SCHEMA,
        "asset_id": asset_id,
        "duration": _out(duration),
        "encoding": {"codec": codec, "bitrate_kbps": bitrate},
        "severity_thresholds": {k: _out(thresholds[k]) for k in KINDS},
        "max_over_ratio": _out(max_over_ratio),
        "segments_count": len(segments),
        "total_declared_duration": _out(total),
        "declared_ratio": _out(total / duration),
        "by_kind": by_kind,
        "worst_segment": None if worst is None else {
            "index": worst["index"], "kind": worst["kind"],
            "start": _out(worst["start"]), "end": _out(worst["end"]),
            "duration": _out(worst["duration"]),
            "severity": _out(worst["severity"]),
            "confidence": _out(worst["confidence"]),
            "threshold": _out(worst["threshold"]),
            "over_threshold": worst["over"],
        },
        "over_threshold_count": len(over_segments),
        "over_threshold_duration": _out(over_duration),
        "over_threshold_ratio": _out(over_ratio),
        "verdict": verdict,
        "warnings": warnings,
        "warnings_truncated": warnings_truncated,
        # Proposition de revue seulement : aucun réencodage, aucune
        # correction n'est proposée comme appliquée ni exécutée.
        "review_proposal": {
            "action": "revue_humaine_seulement",
            "items": copy.deepcopy(review_items),
            "items_total": len(over_items),
            "truncated": len(over_items) > len(review_items),
            "omitted_count": len(over_items) - len(review_items),
            "correction_appliquee": False,
            "reencodage_applique": False,
        },
        "pixels_analyzed": False,
        "media_read": False,
    }
