"""Prototype logique pure : contrat d'analyse du rythme de montage IA.

Analyse *déclarative* uniquement : l'hôte déclare des plans (début et durée
en millisecondes entières strictes), des marqueurs optionnels et des trous
déclarés. Aucun fichier n'est lu, aucune détection réelle n'est prétendue,
aucune coupe n'est appliquée. La sortie est une proposition bornée
(raccourcir / allonger / découper « à revoir ») ; toute modification future
exige un plan exact, un aperçu et une approbation humaine.

Contrat fail-closed : champs inconnus ou interdits (chemins, suppression,
application automatique), booléens déguisés en nombres, flottants, durées
nulles/négatives, chevauchements, trous non déclarés et ordre non monotone
sont refusés par des erreurs nommées, sans résultat partiel.

Décisions sur entiers et rationnels exacts uniquement. Les ratios affichés
sont dérivés des rationnels exacts, arrondis « half-up » à 3 décimales,
et ne servent jamais aux décisions.
"""

from __future__ import annotations

import json
import re
import unicodedata
from fractions import Fraction
from math import gcd

SCHEMA = "yourcut.pacing_analysis.request.v1"
RESULT_SCHEMA = "yourcut.pacing_analysis.result.v1"

MAX_SHOTS = 2000
MAX_MARKERS = 256
MAX_DECLARED_GAPS = 2000
MAX_ID_LEN = 64
MAX_LABEL_LEN = 80
MAX_SHOT_MS = 14_400_000  # 4 h
MAX_TIMELINE_MS = 86_400_000  # 24 h
MAX_WARNINGS = 200
MAX_RECOMMENDATIONS = 200
MAX_SEGMENTS = 100
MAX_SEGMENT_SHOT_IDS = 20
MAX_OUTPUT_JSON_BYTES = 262_144

SHOT_KINDS = frozenset(
    {"plan_large", "plan_moyen", "gros_plan", "insert", "ecran", "animation", "autre"}
)
MARKER_KINDS = frozenset({"chapitre", "temps_fort", "respiration", "transition"})

# Profils cibles fermés : bornes indicatives, à valider par Nlox.
# cpm = coupes par minute, exprimé en milli-coupes/minute (entier exact).
PROFILES = {
    "short_dynamique": {
        "min_shot_ms": 300,
        "max_shot_ms": 3_500,
        "min_cuts_per_minute_milli": 18_000,
        "max_cuts_per_minute_milli": 90_000,
    },
    "tutoriel": {
        "min_shot_ms": 2_000,
        "max_shot_ms": 12_000,
        "min_cuts_per_minute_milli": 5_000,
        "max_cuts_per_minute_milli": 30_000,
    },
    "documentaire": {
        "min_shot_ms": 2_500,
        "max_shot_ms": 20_000,
        "min_cuts_per_minute_milli": 3_000,
        "max_cuts_per_minute_milli": 24_000,
    },
    "clip_musical": {
        "min_shot_ms": 250,
        "max_shot_ms": 4_000,
        "min_cuts_per_minute_milli": 15_000,
        "max_cuts_per_minute_milli": 120_000,
    },
}

# Tranches fermées de distribution des durées de plans (ms), [min, max).
DISTRIBUTION_BUCKETS = (
    ("lt_500", 0, 500),
    ("500_999", 500, 1_000),
    ("1000_1999", 1_000, 2_000),
    ("2000_3999", 2_000, 4_000),
    ("4000_7999", 4_000, 8_000),
    ("8000_14999", 8_000, 15_000),
    ("gte_15000", 15_000, None),
)

_FORBIDDEN_KEYS = frozenset(
    {
        "path", "file", "filepath", "file_path", "url", "uri", "source",
        "delete", "remove", "supprimer", "suppression", "erase",
        "apply", "auto_apply", "apply_automatically", "execute", "publish",
    }
)
_REQUEST_KEYS = frozenset(
    {"schema", "asset_id", "project_id", "shots", "markers", "declared_gaps", "target"}
)
_SHOT_KEYS = frozenset({"shot_id", "start_ms", "duration_ms", "kind", "label"})
_MARKER_KEYS = frozenset({"marker_id", "at_ms", "kind"})
_GAP_KEYS = frozenset({"start_ms", "duration_ms"})
_TARGET_KEYS = frozenset({"profile", "bounds"})
_BOUNDS_KEYS = frozenset(
    {"min_shot_ms", "max_shot_ms", "min_cuts_per_minute_milli", "max_cuts_per_minute_milli"}
)
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


class PacingAnalysisError(ValueError):
    """Refus nommé du contrat (fail-closed, aucun résultat partiel)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> None:
    raise PacingAnalysisError(code, message)


def _check_keys(obj: dict, allowed: frozenset, where: str) -> None:
    if len(obj) > 16:
        _fail("UNKNOWN_FIELD", f"{where} : trop de champs")
    for key in obj:
        if not isinstance(key, str):
            _fail("INVALID_FIELD", f"{where} : clé non textuelle refusée")
        if key in _FORBIDDEN_KEYS:
            _fail("FORBIDDEN_FIELD", f"{where} : champ interdit {key!r}")
        if key not in allowed:
            _fail("UNKNOWN_FIELD", f"{where} : champ inconnu {key!r}")


def _strict_int(value: object, where: str, minimum: int, maximum: int) -> int:
    # type(...) is int exclut bool (sous-classe) et float (même entier/NaN).
    if type(value) is not int:
        _fail("INVALID_NUMBER", f"{where} : entier strict requis, reçu {type(value).__name__}")
    if not minimum <= value <= maximum:
        _fail("OUT_OF_BOUNDS", f"{where} : {value} hors [{minimum}, {maximum}]")
    return value


def _opaque_id(value: object, where: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_ID_LEN:
        _fail("INVALID_ID", f"{where} : identifiant opaque de 1 à {MAX_ID_LEN} caractères requis")
    if not _ID_RE.match(value) or ".." in value or value.endswith("."):
        _fail("INVALID_ID", f"{where} : identifiant non opaque ou chemin déguisé refusé")
    return value


def _label(value: object, where: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_LABEL_LEN:
        _fail("INVALID_LABEL", f"{where} : label de 1 à {MAX_LABEL_LEN} caractères requis")
    if value != value.strip() or "/" in value or "\\" in value or "://" in value:
        _fail("INVALID_LABEL", f"{where} : label ambigu ou chemin déguisé refusé")
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in value):
        _fail("INVALID_LABEL", f"{where} : caractères de contrôle/format refusés")
    return value


def _rational(num: int, den: int) -> dict:
    """Rationnel exact réduit + affichage half-up à 3 décimales (dérivé)."""
    if den <= 0 or num < 0:
        raise AssertionError("rationnel interne invalide")
    g = gcd(num, den) or 1
    num, den = num // g, den // g
    scaled = (2 * num * 1000 + den) // (2 * den)  # floor(x*1000 + 0.5)
    return {"num": num, "den": den, "display": f"{scaled // 1000}.{scaled % 1000:03d}"}


def _validate_bounds(raw: object) -> dict:
    if not isinstance(raw, dict):
        _fail("INVALID_TARGET", "target.bounds : objet requis")
    _check_keys(raw, _BOUNDS_KEYS, "target.bounds")
    if set(raw) != _BOUNDS_KEYS:
        _fail("INVALID_TARGET", "target.bounds : les 4 bornes sont requises")
    bounds = {
        "min_shot_ms": _strict_int(raw["min_shot_ms"], "bounds.min_shot_ms", 50, 60_000),
        "max_shot_ms": _strict_int(raw["max_shot_ms"], "bounds.max_shot_ms", 50, 600_000),
        "min_cuts_per_minute_milli": _strict_int(
            raw["min_cuts_per_minute_milli"], "bounds.min_cuts_per_minute_milli", 100, 600_000
        ),
        "max_cuts_per_minute_milli": _strict_int(
            raw["max_cuts_per_minute_milli"], "bounds.max_cuts_per_minute_milli", 100, 600_000
        ),
    }
    if bounds["min_shot_ms"] > bounds["max_shot_ms"]:
        _fail("INVALID_TARGET", "bounds : min_shot_ms > max_shot_ms")
    if bounds["min_cuts_per_minute_milli"] > bounds["max_cuts_per_minute_milli"]:
        _fail("INVALID_TARGET", "bounds : coupes/minute min > max")
    return bounds


def _validate_target(raw: object) -> tuple[str | None, dict]:
    if not isinstance(raw, dict):
        _fail("INVALID_TARGET", "target : objet requis")
    _check_keys(raw, _TARGET_KEYS, "target")
    has_profile, has_bounds = "profile" in raw, "bounds" in raw
    if has_profile == has_bounds:
        _fail("INVALID_TARGET", "target : exactement un de profile / bounds")
    if has_profile:
        profile = raw["profile"]
        if not isinstance(profile, str) or profile not in PROFILES:
            _fail("UNKNOWN_PROFILE", f"target.profile : profil fermé inconnu {profile!r}")
        return profile, dict(PROFILES[profile])
    return None, _validate_bounds(raw["bounds"])


def _validate_shots(raw: object) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SHOTS:
        _fail("INVALID_SHOTS", f"shots : liste de 1 à {MAX_SHOTS} plans requise")
    shots, seen = [], set()
    prev_start = prev_end = None
    for i, item in enumerate(raw):
        where = f"shots[{i}]"
        if not isinstance(item, dict):
            _fail("INVALID_SHOT", f"{where} : objet requis")
        _check_keys(item, _SHOT_KEYS, where)
        if not {"shot_id", "start_ms", "duration_ms"} <= set(item):
            _fail("INVALID_SHOT", f"{where} : shot_id, start_ms, duration_ms requis")
        shot_id = _opaque_id(item["shot_id"], f"{where}.shot_id")
        if shot_id in seen:
            _fail("DUPLICATE_SHOT_ID", f"{where} : shot_id dupliqué {shot_id!r}")
        seen.add(shot_id)
        start = _strict_int(item["start_ms"], f"{where}.start_ms", 0, MAX_TIMELINE_MS)
        duration = _strict_int(item["duration_ms"], f"{where}.duration_ms", 1, MAX_SHOT_MS)
        if start + duration > MAX_TIMELINE_MS:
            _fail("OUT_OF_BOUNDS", f"{where} : fin au-delà de {MAX_TIMELINE_MS} ms")
        kind = item.get("kind")
        if kind is not None and (not isinstance(kind, str) or kind not in SHOT_KINDS):
            _fail("UNKNOWN_SHOT_KIND", f"{where}.kind : type fermé inconnu {kind!r}")
        label = _label(item["label"], f"{where}.label") if "label" in item else None
        if prev_start is not None:
            if start <= prev_start:
                _fail("NON_MONOTONE_ORDER", f"{where} : débuts non strictement croissants")
            if start < prev_end:
                _fail("SHOT_OVERLAP", f"{where} : chevauchement avec le plan précédent")
        shots.append(
            {"shot_id": shot_id, "start_ms": start, "duration_ms": duration,
             "end_ms": start + duration, "kind": kind, "label": label}
        )
        prev_start, prev_end = start, start + duration
    return shots


def _validate_gaps(raw: object, shots: list[dict]) -> list[dict]:
    # Trous réels : avant le premier plan (depuis 0) et entre plans.
    actual = []
    cursor = 0
    for shot in shots:
        if shot["start_ms"] > cursor:
            actual.append((cursor, shot["start_ms"] - cursor))
        cursor = shot["end_ms"]
    if raw is None:
        declared = []
    else:
        if not isinstance(raw, list) or len(raw) > MAX_DECLARED_GAPS:
            _fail("INVALID_GAPS", f"declared_gaps : liste de 0 à {MAX_DECLARED_GAPS} requise")
        declared = []
        for i, item in enumerate(raw):
            where = f"declared_gaps[{i}]"
            if not isinstance(item, dict):
                _fail("INVALID_GAP", f"{where} : objet requis")
            _check_keys(item, _GAP_KEYS, where)
            if set(item) != _GAP_KEYS:
                _fail("INVALID_GAP", f"{where} : start_ms et duration_ms requis")
            start = _strict_int(item["start_ms"], f"{where}.start_ms", 0, MAX_TIMELINE_MS)
            duration = _strict_int(item["duration_ms"], f"{where}.duration_ms", 1, MAX_TIMELINE_MS)
            declared.append((start, duration))
    if declared != actual:
        if len(declared) < len(actual) and declared == actual[: len(declared)]:
            _fail("UNDECLARED_GAP", "trou(s) non déclaré(s) entre plans : refus")
        _fail("GAP_MISMATCH", "declared_gaps ne correspond pas exactement aux trous réels")
    return [{"start_ms": s, "duration_ms": d, "end_ms": s + d} for s, d in actual]


def _validate_markers(raw: object, timeline_end: int) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_MARKERS:
        _fail("INVALID_MARKERS", f"markers : liste de 0 à {MAX_MARKERS} requise")
    markers, seen, prev_at = [], set(), None
    for i, item in enumerate(raw):
        where = f"markers[{i}]"
        if not isinstance(item, dict):
            _fail("INVALID_MARKER", f"{where} : objet requis")
        _check_keys(item, _MARKER_KEYS, where)
        if not {"marker_id", "at_ms"} <= set(item):
            _fail("INVALID_MARKER", f"{where} : marker_id et at_ms requis")
        marker_id = _opaque_id(item["marker_id"], f"{where}.marker_id")
        if marker_id in seen:
            _fail("DUPLICATE_MARKER_ID", f"{where} : marker_id dupliqué {marker_id!r}")
        seen.add(marker_id)
        at = _strict_int(item["at_ms"], f"{where}.at_ms", 0, MAX_TIMELINE_MS)
        if at > timeline_end:
            _fail("MARKER_OUT_OF_TIMELINE", f"{where} : marqueur après la fin du montage")
        kind = item.get("kind")
        if kind is not None and (not isinstance(kind, str) or kind not in MARKER_KINDS):
            _fail("UNKNOWN_MARKER_KIND", f"{where}.kind : type fermé inconnu {kind!r}")
        if prev_at is not None and at < prev_at:
            _fail("NON_MONOTONE_ORDER", f"{where} : marqueurs non triés")
        prev_at = at
        markers.append({"marker_id": marker_id, "at_ms": at, "kind": kind})
    return markers


def _segments(shots: list[dict], bounds: dict) -> list[dict]:
    """Runs consécutifs trop lents (> max) ou trop rapides (< min)."""
    segments, run, run_kind = [], [], None

    def flush() -> None:
        if run:
            ids = [s["shot_id"] for s in run]
            segments.append(
                {
                    "kind": run_kind,
                    "start_ms": run[0]["start_ms"],
                    "end_ms": run[-1]["end_ms"],
                    "shot_count": len(run),
                    "shot_ids": ids[:MAX_SEGMENT_SHOT_IDS],
                    "shot_ids_truncated": len(ids) > MAX_SEGMENT_SHOT_IDS,
                }
            )

    prev_end = None
    for shot in shots:
        if prev_end is not None and shot["start_ms"] != prev_end and run:
            flush()
            run, run_kind = [], None
        prev_end = shot["end_ms"]
        if shot["duration_ms"] > bounds["max_shot_ms"]:
            kind = "trop_lent"
        elif shot["duration_ms"] < bounds["min_shot_ms"]:
            kind = "trop_rapide"
        else:
            kind = None
        if kind != run_kind:
            flush()
            run, run_kind = [], kind
        if kind is not None:
            run.append(shot)
    flush()
    return segments


def analyze_pacing(request: dict) -> dict:
    """Analyse déclarative du rythme. Proposition seulement, rien d'appliqué.

    Idempotent et sans mutation de l'entrée. Lève PacingAnalysisError
    (code nommé) sur toute entrée hors contrat, sans résultat partiel.
    """
    if not isinstance(request, dict):
        _fail("INVALID_REQUEST", "requête : objet requis")
    _check_keys(request, _REQUEST_KEYS, "requête")
    if request.get("schema") != SCHEMA:
        _fail("INVALID_SCHEMA", f"schema requis : {SCHEMA}")
    if "shots" not in request or "target" not in request:
        _fail("INVALID_REQUEST", "shots et target sont requis")
    asset_id = _opaque_id(request["asset_id"], "asset_id") if "asset_id" in request else None
    project_id = (
        _opaque_id(request["project_id"], "project_id") if "project_id" in request else None
    )
    profile, bounds = _validate_target(request["target"])
    shots = _validate_shots(request["shots"])
    gaps = _validate_gaps(request.get("declared_gaps"), shots)
    timeline_end = shots[-1]["end_ms"]
    markers = _validate_markers(request.get("markers"), timeline_end)

    durations = [s["duration_ms"] for s in shots]
    n = len(shots)
    shots_total = sum(durations)
    gaps_total = sum(g["duration_ms"] for g in gaps)
    cuts = n - 1
    cpm = Fraction(cuts * 60_000, timeline_end)  # coupes/minute exact
    sorted_durations = sorted(durations)
    if n % 2:
        median = Fraction(sorted_durations[n // 2], 1)
    else:
        median = Fraction(sorted_durations[n // 2 - 1] + sorted_durations[n // 2], 2)
    min_d, max_d = sorted_durations[0], sorted_durations[-1]

    distribution = []
    for name, lo, hi in DISTRIBUTION_BUCKETS:
        count = sum(1 for d in durations if d >= lo and (hi is None or d < hi))
        distribution.append(
            {"bucket": name, "min_ms": lo, "max_ms_exclusive": hi,
             "count": count, "share": _rational(count, n)}
        )

    too_short = [s for s in shots if s["duration_ms"] < bounds["min_shot_ms"]]
    too_long = [s for s in shots if s["duration_ms"] > bounds["max_shot_ms"]]
    in_range = n - len(too_short) - len(too_long)

    if cpm * 1000 < bounds["min_cuts_per_minute_milli"]:
        cpm_status = "below_target"
    elif cpm * 1000 > bounds["max_cuts_per_minute_milli"]:
        cpm_status = "above_target"
    else:
        cpm_status = "in_target"
    mean = Fraction(shots_total, n)
    mean_status = (
        "below_target" if mean < bounds["min_shot_ms"]
        else "above_target" if mean > bounds["max_shot_ms"]
        else "in_target"
    )

    warnings = []
    for s in too_long:
        warnings.append({"code": "SHOT_TOO_LONG", "shot_id": s["shot_id"], "marker_id": None,
                         "start_ms": s["start_ms"], "duration_ms": s["duration_ms"],
                         "limit_ms": bounds["max_shot_ms"], "status": None})
    for s in too_short:
        warnings.append({"code": "SHOT_TOO_SHORT", "shot_id": s["shot_id"], "marker_id": None,
                         "start_ms": s["start_ms"], "duration_ms": s["duration_ms"],
                         "limit_ms": bounds["min_shot_ms"], "status": None})
    for g in gaps:
        warnings.append({"code": "DECLARED_GAP", "shot_id": None, "marker_id": None,
                         "start_ms": g["start_ms"], "duration_ms": g["duration_ms"],
                         "limit_ms": None, "status": None})
    for m in markers:
        if any(g["start_ms"] <= m["at_ms"] < g["end_ms"] for g in gaps):
            warnings.append({"code": "MARKER_IN_GAP", "shot_id": None,
                             "marker_id": m["marker_id"], "start_ms": m["at_ms"],
                             "duration_ms": None, "limit_ms": None, "status": None})
    if cpm_status != "in_target":
        warnings.append({"code": "CUTS_PER_MINUTE_OUT_OF_TARGET", "shot_id": None, "marker_id": None,
                         "start_ms": 0, "duration_ms": None, "limit_ms": None,
                         "status": cpm_status})
    warnings.sort(key=lambda w: (w["start_ms"], w["code"], w["shot_id"] or ""))

    recommendations = []
    for s in too_long:
        action = (
            "decouper_a_revoir"
            if s["duration_ms"] > 2 * bounds["max_shot_ms"]
            else "raccourcir_a_revoir"
        )
        recommendations.append(
            {"action": action, "shot_id": s["shot_id"], "start_ms": s["start_ms"],
             "duration_ms": s["duration_ms"], "suggested_target_ms": bounds["max_shot_ms"],
             "direction": None, "applied": False, "requires_human_approval": True}
        )
    for s in too_short:
        recommendations.append(
            {"action": "allonger_a_revoir", "shot_id": s["shot_id"],
             "start_ms": s["start_ms"], "duration_ms": s["duration_ms"],
             "suggested_target_ms": bounds["min_shot_ms"],
             "direction": None, "applied": False, "requires_human_approval": True}
        )
    if cpm_status != "in_target":
        recommendations.append(
            {"action": "revoir_densite_coupes", "shot_id": None, "start_ms": 0,
             "duration_ms": None, "suggested_target_ms": None,
             "direction": "augmenter" if cpm_status == "below_target" else "reduire",
             "applied": False, "requires_human_approval": True}
        )
    recommendations.sort(key=lambda r: (r["start_ms"], r["action"], r["shot_id"] or ""))

    segments = _segments(shots, bounds)
    result = {
        "schema": RESULT_SCHEMA,
        "proposal_only": True,
        "applied": False,
        "requires_human_approval_for_any_change": True,
        "asset_id": asset_id,
        "project_id": project_id,
        "target": {"profile": profile, "bounds": bounds},
        "stats": {
            "shot_count": n,
            "timeline_duration_ms": timeline_end,
            "shots_duration_ms": shots_total,
            "declared_gaps_duration_ms": gaps_total,
            "declared_gap_count": len(gaps),
            "marker_count": len(markers),
            "cut_count": cuts,
            "mean_shot_ms": _rational(mean.numerator, mean.denominator),
            "median_shot_ms": _rational(median.numerator, median.denominator),
            "min_shot_ms": min_d,
            "min_shot_count": durations.count(min_d),
            "max_shot_ms": max_d,
            "max_shot_count": durations.count(max_d),
            "cuts_per_minute": _rational(cpm.numerator, cpm.denominator),
        },
        "distribution": distribution,
        "profile_gap": {
            "in_range_count": in_range,
            "too_short_count": len(too_short),
            "too_long_count": len(too_long),
            "in_range_share": _rational(in_range, n),
            "mean_status": mean_status,
            "cuts_per_minute_status": cpm_status,
        },
        "segments": {
            "items": segments[:MAX_SEGMENTS],
            "total": len(segments),
            "truncated": len(segments) > MAX_SEGMENTS,
        },
        "warnings": {
            "items": warnings[:MAX_WARNINGS],
            "total": len(warnings),
            "truncated": len(warnings) > MAX_WARNINGS,
        },
        "recommendations": {
            "items": recommendations[:MAX_RECOMMENDATIONS],
            "total": len(recommendations),
            "truncated": len(recommendations) > MAX_RECOMMENDATIONS,
        },
    }
    if len(json.dumps(result, ensure_ascii=False).encode("utf-8")) > MAX_OUTPUT_JSON_BYTES:
        _fail("OUTPUT_TOO_LARGE", "sortie JSON au-delà de la borne anti-abus")
    return result


def _demo() -> dict:
    return analyze_pacing(
        {
            "schema": SCHEMA,
            "asset_id": "demo-asset-1",
            "shots": [
                {"shot_id": "s1", "start_ms": 0, "duration_ms": 1200, "kind": "plan_large"},
                {"shot_id": "s2", "start_ms": 1200, "duration_ms": 800, "kind": "gros_plan"},
                {"shot_id": "s3", "start_ms": 2000, "duration_ms": 9000, "kind": "plan_moyen"},
                {"shot_id": "s4", "start_ms": 11000, "duration_ms": 200, "kind": "insert"},
            ],
            "markers": [{"marker_id": "m1", "at_ms": 2000, "kind": "temps_fort"}],
            "target": {"profile": "short_dynamique"},
        }
    )


if __name__ == "__main__":
    print(json.dumps(_demo(), ensure_ascii=False, indent=2, sort_keys=True))
