"""Contrat plan B-roll IA — logique pure, déclarative, fail-closed.

Associe des segments de script/voix déclarés par l'hôte à des assets
candidats opaques déjà décrits. Aucune recherche, aucune génération,
aucun fichier lu, aucune insertion timeline : sortie = proposition
seule (manifeste non rendu), insertion future uniquement sur plan
exact + aperçu + approbation humaine.

Confiance : tout est « déclaré non vérifié » sauf le statut de licence
déclaré par l'hôte (verified / non vérifié), jamais prouvé ici.
Aucun chemin/URL libre, aucun média réel, aucun secret.
"""
from __future__ import annotations

import re

# --- Bornes anti-abus -------------------------------------------------------
MAX_SEGMENTS = 200
MAX_ASSETS = 500
MAX_MATCHES_PER_ASSET = 200
MAX_TOTAL_MATCHES = 5000
MAX_REPORTED = 100          # par liste de sortie ; troncature signalée
MAX_ERRORS = 50
MAX_START_MS = 86_400_000   # 24 h
MAX_SEGMENT_MS = 3_600_000  # 1 h
MAX_ASSET_MS = 3_600_000
MIN_DIM_PX, MAX_DIM_PX = 16, 16384
MIN_BROLL_FLOOR_MS, MAX_BROLL_CEIL_MS = 100, 60_000
MAX_REUSE_CEIL = 20

_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

VISUAL_KINDS = frozenset({
    "establishing_shot", "close_up", "process", "people",
    "object", "environment", "screen", "diagram",
})
ASSET_KINDS = frozenset({"video", "still_image", "animation"})
ORIENTATIONS = frozenset({"any", "landscape", "portrait", "square"})
LICENSES = frozenset({
    "cc0", "public_domain", "cc_by", "cc_by_sa", "cc_by_nc",
    "proprietary_licensed", "unknown",
})
CREDIT_LICENSES = frozenset({"cc_by", "cc_by_sa", "cc_by_nc"})
LICENSE_POLICIES = frozenset({
    "strict_verified",       # vérifiée + connue + commerciale admise
    "declared_only",         # connue déclarée, vérifiée ou non
    "allow_unknown_declared",  # inconnue tolérée, avertissement fermé
})
# Licences admises en politique stricte (cc_by_nc exclu : non commercial).
STRICT_LICENSES = frozenset({
    "cc0", "public_domain", "cc_by", "cc_by_sa", "proprietary_licensed",
})

HOST_KEYS = frozenset({"segments", "assets"})
SEGMENT_KEYS = frozenset(
    {"segment_id", "start_ms", "duration_ms", "need_kind", "orientation"})
ASSET_KEYS = frozenset({
    "asset_id", "kind", "visual_kind", "duration_ms", "width_px",
    "height_px", "license", "license_verified", "matches"})
MATCH_KEYS = frozenset({"segment_id", "relevance_permille"})
REQUEST_KEYS = frozenset({
    "min_broll_ms", "max_broll_ms", "target_coverage_permille",
    "max_reuse_per_asset", "license_policy", "allow_multiple_per_segment"})
# Champs interdits nommés explicitement (génération / insertion / accès libre).
FORBIDDEN_KEYS = frozenset({
    "generate", "generation", "prompt", "insert", "auto_insert",
    "insert_into_timeline", "publish", "url", "path", "file", "query",
    "search", "download", "timeline", "render",
})


class _Refusal(Exception):
    def __init__(self, errors):
        self.errors = errors


def _err(errors, code, field):
    errors.append({"code": code, "field": field})


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _check_keys(obj, allowed, field, errors):
    if not isinstance(obj, dict):
        _err(errors, "not_an_object", field)
        return False
    for k in obj:
        if not isinstance(k, str):
            _err(errors, "non_string_key", field)
        elif k in FORBIDDEN_KEYS:
            _err(errors, "forbidden_field", f"{field}.{k}")
        elif k not in allowed:
            # Ne jamais échoer une clé libre (longue / chemin / secret).
            safe = k if _ID_RE.match(k) else "<invalid_key>"
            _err(errors, "unknown_field", f"{field}.{safe}")
    for k in sorted(allowed):
        if k not in obj:
            _err(errors, "missing_field", f"{field}.{k}")
    return True


def _check_id(v, field, errors):
    if not isinstance(v, str) or not _ID_RE.match(v):
        _err(errors, "invalid_opaque_id", field)
        return False
    return True


def _check_int(v, lo, hi, field, errors):
    if isinstance(v, bool):
        _err(errors, "boolean_disguised_as_int", field)
        return False
    if isinstance(v, float):
        _err(errors, "ambiguous_float", field)
        return False
    if not _is_int(v) or not (lo <= v <= hi):
        _err(errors, "int_out_of_bounds", field)
        return False
    return True


def _check_enum(v, allowed, field, errors):
    if not isinstance(v, str) or v not in allowed:
        _err(errors, "value_not_in_closed_set", field)
        return False
    return True


def _validate(host, request):
    errors = []
    if not isinstance(host, dict) or not isinstance(request, dict):
        _err(errors, "not_an_object", "root")
        raise _Refusal(errors)
    _check_keys(host, HOST_KEYS, "host", errors)
    _check_keys(request, REQUEST_KEYS, "request", errors)

    # --- demande IA fermée ---
    if _check_int(request.get("min_broll_ms"), MIN_BROLL_FLOOR_MS,
                  MAX_BROLL_CEIL_MS, "request.min_broll_ms", errors) and \
       _check_int(request.get("max_broll_ms"), MIN_BROLL_FLOOR_MS,
                  MAX_BROLL_CEIL_MS, "request.max_broll_ms", errors):
        if request["max_broll_ms"] < request["min_broll_ms"]:
            _err(errors, "max_broll_below_min", "request.max_broll_ms")
    _check_int(request.get("target_coverage_permille"), 0, 1000,
               "request.target_coverage_permille", errors)
    _check_int(request.get("max_reuse_per_asset"), 1, MAX_REUSE_CEIL,
               "request.max_reuse_per_asset", errors)
    _check_enum(request.get("license_policy"), LICENSE_POLICIES,
                "request.license_policy", errors)
    if not isinstance(request.get("allow_multiple_per_segment"), bool):
        _err(errors, "not_a_boolean", "request.allow_multiple_per_segment")

    # --- segments hôte ---
    segments = host.get("segments")
    seg_ids = set()
    if not isinstance(segments, list) or not (1 <= len(segments) <= MAX_SEGMENTS):
        _err(errors, "segments_out_of_bounds", "host.segments")
        segments = segments if isinstance(segments, list) else []
    prev_end = None
    prev_start = None
    for i, seg in enumerate(segments[:MAX_SEGMENTS]):
        f = f"host.segments[{i}]"
        if not _check_keys(seg, SEGMENT_KEYS, f, errors):
            continue
        if _check_id(seg.get("segment_id"), f"{f}.segment_id", errors):
            if seg["segment_id"] in seg_ids:
                _err(errors, "duplicate_segment_id", f"{f}.segment_id")
            seg_ids.add(seg["segment_id"])
        ok_start = _check_int(seg.get("start_ms"), 0, MAX_START_MS,
                              f"{f}.start_ms", errors)
        ok_dur = _check_int(seg.get("duration_ms"), 1, MAX_SEGMENT_MS,
                            f"{f}.duration_ms", errors)
        _check_enum(seg.get("need_kind"), VISUAL_KINDS, f"{f}.need_kind", errors)
        _check_enum(seg.get("orientation"), ORIENTATIONS,
                    f"{f}.orientation", errors)
        if ok_start and ok_dur:
            if prev_start is not None and seg["start_ms"] < prev_start:
                _err(errors, "segments_not_sorted", f"{f}.start_ms")
            if prev_end is not None and seg["start_ms"] < prev_end:
                _err(errors, "segments_overlap", f"{f}.start_ms")
            prev_start = seg["start_ms"]
            prev_end = max(prev_end or 0, seg["start_ms"] + seg["duration_ms"])

    # --- assets candidats opaques ---
    assets = host.get("assets")
    asset_ids = set()
    if not isinstance(assets, list) or len(assets) > MAX_ASSETS:
        _err(errors, "assets_out_of_bounds", "host.assets")
        assets = assets if isinstance(assets, list) else []
    total_matches = 0
    for i, asset in enumerate(assets[:MAX_ASSETS]):
        f = f"host.assets[{i}]"
        if not _check_keys(asset, ASSET_KEYS, f, errors):
            continue
        if _check_id(asset.get("asset_id"), f"{f}.asset_id", errors):
            if asset["asset_id"] in asset_ids:
                _err(errors, "duplicate_asset_id", f"{f}.asset_id")
            asset_ids.add(asset["asset_id"])
        _check_enum(asset.get("kind"), ASSET_KINDS, f"{f}.kind", errors)
        _check_enum(asset.get("visual_kind"), VISUAL_KINDS,
                    f"{f}.visual_kind", errors)
        _check_int(asset.get("duration_ms"), 1, MAX_ASSET_MS,
                   f"{f}.duration_ms", errors)
        _check_int(asset.get("width_px"), MIN_DIM_PX, MAX_DIM_PX,
                   f"{f}.width_px", errors)
        _check_int(asset.get("height_px"), MIN_DIM_PX, MAX_DIM_PX,
                   f"{f}.height_px", errors)
        _check_enum(asset.get("license"), LICENSES, f"{f}.license", errors)
        if not isinstance(asset.get("license_verified"), bool):
            _err(errors, "not_a_boolean", f"{f}.license_verified")
        matches = asset.get("matches")
        if not isinstance(matches, list) or len(matches) > MAX_MATCHES_PER_ASSET:
            _err(errors, "matches_out_of_bounds", f"{f}.matches")
            continue
        total_matches += len(matches)
        seen = set()
        for j, m in enumerate(matches):
            mf = f"{f}.matches[{j}]"
            if not _check_keys(m, MATCH_KEYS, mf, errors):
                continue
            if _check_id(m.get("segment_id"), f"{mf}.segment_id", errors):
                if m["segment_id"] in seen:
                    _err(errors, "duplicate_match_segment", f"{mf}.segment_id")
                seen.add(m["segment_id"])
                if seg_ids and m["segment_id"] not in seg_ids:
                    _err(errors, "match_unknown_segment", f"{mf}.segment_id")
            _check_int(m.get("relevance_permille"), 0, 1000,
                       f"{mf}.relevance_permille", errors)
    if total_matches > MAX_TOTAL_MATCHES:
        _err(errors, "too_many_matches", "host.assets")

    if errors:
        raise _Refusal(errors)


def _orientation_of(asset):
    if asset["width_px"] > asset["height_px"]:
        return "landscape"
    if asset["height_px"] > asset["width_px"]:
        return "portrait"
    return "square"


def _license_refusal(asset, policy):
    """Code de refus nommé, ou None si l'asset est admissible."""
    lic = asset["license"]
    if policy == "strict_verified":
        if lic == "unknown":
            return "license_unknown_strict_policy"
        if lic not in STRICT_LICENSES:
            return "license_not_admitted_strict_policy"
        if not asset["license_verified"]:
            return "license_unverified_strict_policy"
    elif policy == "declared_only":
        if lic == "unknown":
            return "license_unknown_declared_only_policy"
    # allow_unknown_declared : rien refusé pour licence (avertissement émis)
    return None


def _bounded(items):
    return {
        "items": items[:MAX_REPORTED],
        "total": len(items),
        "truncated": len(items) > MAX_REPORTED,
    }


def plan_broll(host, request):
    """Proposition de plan B-roll, ou refus nommé. Pure, idempotente,
    sans mutation des entrées. Aucun plan partiel en cas de refus."""
    # Lecture seule : aucune mutation, et pas de deepcopy (une entrée
    # cyclique ou géante ne doit ni planter ni être dupliquée).
    try:
        _validate(host, request)
    except _Refusal as r:
        errs = r.errors
        return {
            "status": "refused",
            "trust": "declared_unverified",
            "errors": errs[:MAX_ERRORS],
            "errors_total": len(errs),
            "errors_truncated": len(errs) > MAX_ERRORS,
            "assignments": [],
            "timeline_modified": False,
            "rendered": False,
        }

    policy = request["license_policy"]
    min_ms, max_ms = request["min_broll_ms"], request["max_broll_ms"]
    max_reuse = request["max_reuse_per_asset"]
    multiple = request["allow_multiple_per_segment"]

    # Candidats par segment : pertinence déclarée, tri stable explicable.
    by_segment = {s["segment_id"]: [] for s in host["segments"]}
    rejections = []
    for asset in host["assets"]:
        refusal = _license_refusal(asset, policy)
        for m in asset["matches"]:
            if refusal:
                rejections.append({
                    "asset_id": asset["asset_id"],
                    "segment_id": m["segment_id"],
                    "reason": refusal,
                })
            else:
                by_segment[m["segment_id"]].append(
                    (m["relevance_permille"], asset))
    for cands in by_segment.values():
        # pertinence décroissante, tie-break stable asset_id croissant
        cands.sort(key=lambda t: (-t[0], t[1]["asset_id"]))

    assignments, uncovered, warnings = [], [], []
    usage = {}
    used_assets = {}
    covered_total = 0
    total_ms = sum(s["duration_ms"] for s in host["segments"])

    for seg in host["segments"]:
        remaining = seg["duration_ms"]
        offset = 0
        seg_rejections = []
        seg_used = set()
        for relevance, asset in by_segment[seg["segment_id"]]:
            if remaining <= 0:
                break
            if offset > 0 and not multiple:
                break
            aid = asset["asset_id"]
            if relevance == 0:
                seg_rejections.append((aid, "relevance_zero"))
                continue
            if aid in seg_used:
                seg_rejections.append((aid, "asset_already_in_segment"))
                continue
            if asset["visual_kind"] != seg["need_kind"]:
                seg_rejections.append((aid, "visual_kind_mismatch"))
                continue
            if seg["orientation"] != "any" and \
                    _orientation_of(asset) != seg["orientation"]:
                seg_rejections.append((aid, "orientation_mismatch"))
                continue
            if usage.get(aid, 0) >= max_reuse:
                seg_rejections.append((aid, "reuse_limit_reached"))
                continue
            cover = min(remaining, asset["duration_ms"], max_ms)
            if cover < min_ms:
                seg_rejections.append((aid, "cover_below_min_broll"))
                continue
            reasons = ["visual_kind_match", "license_admitted",
                       "duration_within_bounds"]
            if seg["orientation"] != "any":
                reasons.append("orientation_match")
            assignments.append({
                "segment_id": seg["segment_id"],
                "asset_id": aid,
                "start_ms": seg["start_ms"] + offset,
                "cover_ms": cover,
                "relevance_permille": relevance,
                "reasons": reasons,
            })
            usage[aid] = usage.get(aid, 0) + 1
            seg_used.add(aid)
            used_assets[aid] = asset
            offset += cover
            remaining -= cover
            covered_total += cover
            if not multiple:
                break
        for aid, reason in seg_rejections:
            rejections.append({"asset_id": aid,
                               "segment_id": seg["segment_id"],
                               "reason": reason})
        if remaining > 0:
            if seg["duration_ms"] < min_ms:
                reason = "segment_shorter_than_min_broll"
            elif offset == 0:
                reason = "no_admissible_candidate"
            else:
                reason = "partial_coverage_only"
            uncovered.append({
                "segment_id": seg["segment_id"],
                "uncovered_ms": remaining,
                "reason": reason,
            })

    rejections.sort(key=lambda x: (x["segment_id"], x["asset_id"],
                                   x["reason"]))
    coverage_permille = (covered_total * 1000) // total_ms if total_ms else 0
    target = request["target_coverage_permille"]
    # Comparaison exacte, pas sur le permille tronqué.
    target_met = covered_total * 1000 >= target * total_ms

    credits = []
    for aid in sorted(used_assets):
        asset = used_assets[aid]
        if asset["license"] in CREDIT_LICENSES:
            credits.append({"asset_id": aid,
                            "reason": "license_requires_credit",
                            "license": asset["license"]})
        if not asset["license_verified"]:
            warnings.append({"code": "unverified_license_declared",
                             "asset_id": aid})
        if asset["license"] == "unknown":
            warnings.append({"code": "unknown_license_declared",
                             "asset_id": aid})
        if usage[aid] > 1:
            warnings.append({"code": "asset_reused", "asset_id": aid,
                             "uses": usage[aid]})
    if credits:
        warnings.append({"code": "credit_required_for_some_assets"})
    if uncovered:
        warnings.append({"code": "some_segments_uncovered",
                         "count": len(uncovered)})
    if not target_met:
        warnings.append({"code": "coverage_below_target",
                         "coverage_permille": coverage_permille,
                         "target_permille": target})

    a_b, u_b = _bounded(assignments), _bounded(uncovered)
    r_b, w_b = _bounded(rejections), _bounded(warnings)
    c_b = _bounded(credits)
    truncated = a_b["truncated"] or u_b["truncated"] or \
        r_b["truncated"] or w_b["truncated"] or c_b["truncated"]

    return {
        "status": "proposal_only",
        "trust": "declared_unverified",
        "rendered": False,
        "timeline_modified": False,
        "insertion_requires": ["exact_plan", "preview", "human_approval"],
        "yourcut_credit_required": False,
        "plan_complete_for_review": not truncated,
        "assignments": a_b["items"],
        "assignments_total": a_b["total"],
        "uncovered": u_b["items"],
        "uncovered_total": u_b["total"],
        "rejections": r_b["items"],
        "rejections_total": r_b["total"],
        "warnings": w_b["items"],
        "warnings_total": w_b["total"],
        "truncated": truncated,
        "credits": c_b["items"],
        "credits_total": c_b["total"],
        "coverage": {
            "covered_ms": covered_total,
            "total_ms": total_ms,
            "coverage_permille": coverage_permille,
            "target_permille": target,
            "target_met": target_met,
        },
    }
