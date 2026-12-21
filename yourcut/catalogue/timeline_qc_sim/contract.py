"""Contrat QC déclaratif d'intégrité de timeline — prototype logique pure.

Une IA soumet une timeline *déjà décrite* par l'hôte (pistes, clips,
assets opaques, durées rationnelles exactes) et une politique fermée
trous / chevauchements / clips orphelins. Le prototype calcule
couverture par piste, trous, chevauchements, orphelins déclarés,
assets inutilisés, durée totale et un verdict calculé.

Il ne lit aucun projet réel, aucun média, aucun chemin, et ne répare,
ne supprime et n'applique rien : la sortie est une proposition de
revue seulement, sur données déclarées non vérifiées.
"""
from __future__ import annotations

import json
import re
from fractions import Fraction

SCHEMA = "yourcut.timeline-qc/1"
MAX_JSON_BYTES = 256 * 1024
MAX_TRACKS = 32
MAX_CLIPS_PER_TRACK = 256
MAX_CLIPS_TOTAL = 1024
MAX_ASSETS = 512
MAX_FINDINGS_LIMIT = 500
DEFAULT_MAX_FINDINGS = 200
MAX_RECOMMENDATIONS = 50
MAX_TIMELINE_S = Fraction(24 * 3600)
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

TRACK_KINDS = ("video", "audio", "subtitle", "overlay")
POLICIES = ("forbid", "warn", "allow")

_FORBIDDEN = {}
for _k in ("path", "file", "filename", "url", "uri", "src", "href", "filepath"):
    _FORBIDDEN[_k] = "forbidden_path_field"
for _k in ("auto_fix", "auto_repair", "repair", "fix", "delete", "remove",
           "apply", "auto_delete", "trim", "move"):
    _FORBIDDEN[_k] = "forbidden_auto_repair"
for _k in ("verdict", "safe", "passed", "ok", "valid", "approved"):
    _FORBIDDEN[_k] = "forbidden_claimed_verdict"


class TimelineQCRefusal(ValueError):
    """Refus nommé, fail-closed : aucun résultat partiel n'est produit."""

    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


def _refuse(code, detail=""):
    raise TimelineQCRefusal(code, detail)


def _scan_forbidden(node, where="$", depth=0):
    if depth > 16:
        _refuse("nesting_too_deep", where)
    if isinstance(node, dict):
        for key, value in node.items():
            if not isinstance(key, str):
                _refuse("non_string_key", where)
            code = _FORBIDDEN.get(key.lower())
            if code:
                _refuse(code, f"{where}.{key}")
            _scan_forbidden(value, f"{where}.{key}", depth + 1)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _scan_forbidden(value, f"{where}[{i}]", depth + 1)


def _closed(obj, required, optional, where):
    if not isinstance(obj, dict):
        _refuse("expected_object", where)
    keys = set(obj)
    unknown = keys - set(required) - set(optional)
    if unknown:
        _refuse("unknown_field", f"{where}.{sorted(unknown)[0]}")
    missing = set(required) - keys
    if missing:
        _refuse("missing_field", f"{where}.{sorted(missing)[0]}")


def _exact_int(value, where):
    if isinstance(value, bool) or not isinstance(value, int):
        _refuse("expected_exact_int", where)
    return value


def _rational(value, where):
    """Rationnel exact {"num","den"} ; flottants et booléens refusés."""
    if isinstance(value, (bool, float)):
        _refuse("ambiguous_number", where)
    _closed(value, ("num", "den"), (), where)
    num = _exact_int(value["num"], f"{where}.num")
    den = _exact_int(value["den"], f"{where}.den")
    if den <= 0:
        _refuse("non_positive_denominator", where)
    if abs(num) > 10**12 or den > 10**9:
        _refuse("rational_out_of_bounds", where)
    return Fraction(num, den)


def _canon(fr: Fraction):
    return {"num": fr.numerator, "den": fr.denominator}


def _opaque_id(value, where):
    if not isinstance(value, str) or not _ID_RE.match(value):
        _refuse("invalid_opaque_id", where)
    return value


def _bounded_list(value, maximum, where, minimum=0):
    if not isinstance(value, list):
        _refuse("expected_list", where)
    if not minimum <= len(value) <= maximum:
        _refuse("list_size_out_of_bounds", f"{where}={len(value)}")
    return value


def _parse(payload):
    if not isinstance(payload, dict):
        _refuse("expected_object", "$")
    _scan_forbidden(payload)
    _closed(payload, ("schema", "timeline_duration", "assets", "tracks",
                      "policy"), (), "$")
    if payload["schema"] != SCHEMA:
        _refuse("unknown_schema", str(payload["schema"])[:64])

    total = _rational(payload["timeline_duration"], "$.timeline_duration")
    if total <= 0 or total > MAX_TIMELINE_S:
        _refuse("timeline_duration_out_of_bounds", str(total))

    # Politique fermée, obligatoire et complète.
    policy = payload["policy"]
    _closed(policy, ("gap", "overlap", "orphan_clip"),
            ("min_gap_duration", "max_findings"), "$.policy")
    for name in ("gap", "overlap", "orphan_clip"):
        if policy[name] not in POLICIES:
            _refuse("unknown_policy", f"$.policy.{name}")
    min_gap = Fraction(0)
    if "min_gap_duration" in policy:
        min_gap = _rational(policy["min_gap_duration"],
                            "$.policy.min_gap_duration")
        if min_gap < 0 or min_gap > total:
            _refuse("min_gap_out_of_bounds", str(min_gap))
    max_findings = DEFAULT_MAX_FINDINGS
    if "max_findings" in policy:
        max_findings = _exact_int(policy["max_findings"],
                                  "$.policy.max_findings")
        if not 1 <= max_findings <= MAX_FINDINGS_LIMIT:
            _refuse("max_findings_out_of_bounds", str(max_findings))

    # Assets opaques déclarés (aucun chemin, aucune lecture réelle).
    assets = {}
    for i, raw in enumerate(_bounded_list(payload["assets"], MAX_ASSETS,
                                          "$.assets")):
        where = f"$.assets[{i}]"
        _closed(raw, ("asset_id", "duration"), (), where)
        asset_id = _opaque_id(raw["asset_id"], f"{where}.asset_id")
        if asset_id in assets:
            _refuse("duplicate_asset_id", asset_id)
        duration = _rational(raw["duration"], f"{where}.duration")
        if duration <= 0 or duration > MAX_TIMELINE_S:
            _refuse("asset_duration_out_of_bounds", asset_id)
        assets[asset_id] = duration

    tracks = []
    seen_tracks, seen_clips = set(), set()
    total_clips = 0
    for i, raw in enumerate(_bounded_list(payload["tracks"], MAX_TRACKS,
                                          "$.tracks", minimum=1)):
        where = f"$.tracks[{i}]"
        _closed(raw, ("track_id", "kind", "clips"), (), where)
        track_id = _opaque_id(raw["track_id"], f"{where}.track_id")
        if track_id in seen_tracks:
            _refuse("duplicate_track_id", track_id)
        seen_tracks.add(track_id)
        if raw["kind"] not in TRACK_KINDS:
            _refuse("unknown_track_kind", f"{where}.kind")
        clips = []
        for j, craw in enumerate(_bounded_list(
                raw["clips"], MAX_CLIPS_PER_TRACK, f"{where}.clips")):
            cwhere = f"{where}.clips[{j}]"
            _closed(craw, ("clip_id", "asset_id", "start", "duration"),
                    ("source_offset",), cwhere)
            clip_id = _opaque_id(craw["clip_id"], f"{cwhere}.clip_id")
            if clip_id in seen_clips:
                _refuse("duplicate_clip_id", clip_id)
            seen_clips.add(clip_id)
            # asset_id null = clip orphelin *déclaré* (constat, pas refus) ;
            # une chaîne inconnue est une référence inconnue (refus).
            asset_id = craw["asset_id"]
            if asset_id is not None:
                asset_id = _opaque_id(asset_id, f"{cwhere}.asset_id")
                if asset_id not in assets:
                    _refuse("unknown_asset_reference", asset_id)
            start = _rational(craw["start"], f"{cwhere}.start")
            duration = _rational(craw["duration"], f"{cwhere}.duration")
            offset = Fraction(0)
            if "source_offset" in craw:
                offset = _rational(craw["source_offset"],
                                   f"{cwhere}.source_offset")
            if start < 0:
                _refuse("clip_start_out_of_bounds", clip_id)
            if duration <= 0:
                _refuse("clip_duration_out_of_bounds", clip_id)
            if start + duration > total:
                _refuse("clip_beyond_timeline_duration", clip_id)
            if offset < 0:
                _refuse("source_offset_out_of_bounds", clip_id)
            if asset_id is not None and offset + duration > assets[asset_id]:
                _refuse("clip_beyond_asset_duration", clip_id)
            clips.append({"clip_id": clip_id, "asset_id": asset_id,
                          "start": start, "end": start + duration,
                          "duration": duration, "source_offset": offset})
        total_clips += len(clips)
        if total_clips > MAX_CLIPS_TOTAL:
            _refuse("too_many_clips_total", str(total_clips))
        tracks.append({"track_id": track_id, "kind": raw["kind"],
                       "clips": clips})
    return total, assets, tracks, policy, min_gap, max_findings


_SEVERITY = {"forbid": "high", "warn": "medium", "allow": "info"}
_SEV_RANK = {"critical": 0, "high": 1, "medium": 2, "info": 3}


def _track_analysis(track, total, min_gap, policy):
    """Couverture (union), trous et chevauchements exacts d'une piste."""
    clips = sorted(track["clips"],
                   key=lambda c: (c["start"], c["end"], c["clip_id"]))
    # Union des intervalles.
    union = []
    for clip in clips:
        if union and clip["start"] <= union[-1][1]:
            union[-1][1] = max(union[-1][1], clip["end"])
        else:
            union.append([clip["start"], clip["end"]])
    covered = sum((end - start for start, end in union), Fraction(0))
    # Trous : complément de l'union dans [0, total], bords inclus.
    gaps, cursor = [], Fraction(0)
    for start, end in union:
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < total:
        gaps.append((cursor, total))
    # Chevauchements : segments où la profondeur >= 2 (balayage exact).
    points = sorted({p for c in clips for p in (c["start"], c["end"])})
    overlaps = []
    for a, b in zip(points, points[1:]):
        active = sorted(c["clip_id"] for c in clips
                        if c["start"] <= a and c["end"] >= b)
        if len(active) >= 2:
            if overlaps and overlaps[-1][1] == a and \
                    overlaps[-1][2] == active:
                overlaps[-1][1] = b
            else:
                overlaps.append([a, b, active])

    findings = []
    for start, end in gaps:
        if end - start > min_gap:
            findings.append({
                "kind": "gap", "track_id": track["track_id"],
                "clip_ids": [], "start": start, "end": end,
                "policy": policy["gap"],
                "severity": _SEVERITY[policy["gap"]]})
    for start, end, clip_ids in overlaps:
        severity = "critical" if policy["overlap"] == "forbid" \
            else _SEVERITY[policy["overlap"]]
        findings.append({
            "kind": "overlap", "track_id": track["track_id"],
            "clip_ids": clip_ids, "start": start, "end": end,
            "policy": policy["overlap"], "severity": severity})
    for clip in clips:
        if clip["asset_id"] is None:
            findings.append({
                "kind": "orphan_clip", "track_id": track["track_id"],
                "clip_ids": [clip["clip_id"]], "start": clip["start"],
                "end": clip["end"], "policy": policy["orphan_clip"],
                "severity": _SEVERITY[policy["orphan_clip"]]})
    summary = {
        "track_id": track["track_id"], "kind": track["kind"],
        "clip_count": len(clips),
        "covered_duration": _canon(covered),
        "coverage_ratio": _canon(covered / total),
        "gap_count": sum(1 for s, e in gaps if e - s > min_gap),
        "gap_duration_total": _canon(
            sum((e - s for s, e in gaps if e - s > min_gap), Fraction(0))),
        "overlap_count": len(overlaps),
        "overlap_duration_total": _canon(
            sum((e - s for s, e, _ in overlaps), Fraction(0))),
        "orphan_clip_ids": sorted(c["clip_id"] for c in clips
                                  if c["asset_id"] is None),
    }
    return summary, findings


def evaluate(payload):
    """Évalue sans muter l'entrée ; sortie = proposition de revue."""
    total, assets, tracks, policy, min_gap, max_findings = _parse(payload)

    summaries, findings = [], []
    for track in tracks:
        summary, track_findings = _track_analysis(
            track, total, min_gap, policy)
        summaries.append(summary)
        findings.extend(track_findings)

    used = {c["asset_id"] for t in tracks for c in t["clips"]
            if c["asset_id"] is not None}
    unused = sorted(set(assets) - used)
    for asset_id in unused:
        findings.append({
            "kind": "unused_asset", "track_id": None,
            "clip_ids": [], "asset_id": asset_id,
            "start": None, "end": None, "policy": "warn",
            "severity": "medium"})

    # Tri déterministe avant troncature : gravité, puis position.
    findings.sort(key=lambda f: (
        _SEV_RANK[f["severity"]], f["kind"], f["track_id"] or "",
        f["start"] if f["start"] is not None else Fraction(-1),
        f["clip_ids"], f.get("asset_id", "")))
    total_findings = len(findings)
    returned = findings[:max_findings]

    def _counts(items):
        out = {}
        for item in items:
            out[item["kind"]] = out.get(item["kind"], 0) + 1
            key = f"severity:{item['severity']}"
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))

    if any(f["policy"] == "forbid" for f in findings):
        verdict = "fail_on_declared_data"
    elif any(f["severity"] in ("medium", "high", "critical")
             for f in findings):
        verdict = "warnings_on_declared_data"
    else:
        verdict = "no_issue_on_declared_data"

    last_end = max((c["end"] for t in tracks for c in t["clips"]),
                   default=Fraction(0))
    recommendations = []
    for finding in returned:
        if len(recommendations) >= MAX_RECOMMENDATIONS:
            break
        recommendations.append({
            "action": f"review_{finding['kind']}",
            "track_id": finding["track_id"],
            "clip_ids": list(finding["clip_ids"]),
            "asset_id": finding.get("asset_id"),
            "applied": False,
        })

    def _public(f):
        return {
            "kind": f["kind"], "track_id": f["track_id"],
            "clip_ids": list(f["clip_ids"]),
            "asset_id": f.get("asset_id"),
            "start": _canon(f["start"]) if f["start"] is not None else None,
            "end": _canon(f["end"]) if f["end"] is not None else None,
            "duration": _canon(f["end"] - f["start"])
            if f["start"] is not None else None,
            "policy": f["policy"], "severity": f["severity"],
        }

    return {
        "schema": SCHEMA,
        "confidence": "declared_unverified",
        "verdict": verdict,
        "timeline_duration": _canon(total),
        "last_clip_end": _canon(last_end),
        "track_count": len(tracks),
        "clip_count": sum(len(t["clips"]) for t in tracks),
        "asset_count": len(assets),
        "unused_asset_ids": unused,
        "tracks": summaries,
        "findings": [_public(f) for f in returned],
        "findings_total": total_findings,
        "findings_returned": len(returned),
        "findings_truncated": total_findings > len(returned),
        "counts_total": _counts(findings),
        "counts_returned": _counts(returned),
        "recommendations": recommendations,
        "recommendations_truncated": total_findings > len(recommendations),
        "applied": False,
        "auto_repair": False,
        "auto_delete_clip_ids": [],
    }


def evaluate_json(text):
    """Variante JSON bornée : doublons de clés et constantes refusés."""
    if not isinstance(text, str):
        _refuse("expected_json_string")
    if len(text.encode("utf-8")) > MAX_JSON_BYTES:
        _refuse("json_too_large", str(len(text.encode("utf-8"))))

    def _no_dupes(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                _refuse("duplicate_json_key", key)
            obj[key] = value
        return obj

    def _no_constant(name):
        _refuse("ambiguous_number", name)

    try:
        payload = json.loads(text, object_pairs_hook=_no_dupes,
                             parse_constant=_no_constant)
    except TimelineQCRefusal:
        raise
    except (ValueError, RecursionError) as exc:
        _refuse("invalid_json", str(exc)[:80])
    return evaluate(payload)
