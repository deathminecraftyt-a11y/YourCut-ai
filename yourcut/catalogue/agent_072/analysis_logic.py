"""Pure-logic core for agent 72 catalogue features (stdlib only).

No media decoding, no model, no shell, no paths: callers pass already
extracted, typed data keyed by asset_id. Vision/embedding models stay in
separate engines; this module only aggregates, searches, ranks, summarises.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_STOP = {"le", "la", "les", "de", "des", "du", "un", "une", "et", "a", "au",
         "aux", "en", "dans", "sur", "pour", "avec", "qui", "que", "est",
         "the", "of", "to", "in", "on", "for", "with", "and", "is"}


def _check_asset(asset_id):
    if not isinstance(asset_id, str) or not _ASSET.match(asset_id):
        raise ValueError("invalid asset_id")
    return asset_id


def _num(value, name, lo=None, hi=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise ValueError(f"invalid {name}")
    if lo is not None and value < lo or hi is not None and value > hi:
        raise ValueError(f"{name} out of range")
    return float(value)


def _tokens(text):
    if not isinstance(text, str):
        raise ValueError("text must be str")
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return [t for t in re.findall(r"[a-z0-9]+", plain) if t not in _STOP]


def motion_segments(asset_id, samples, threshold=0.25, min_duration_s=0.4,
                    merge_gap_s=0.5):
    """628: aggregate per-sample motion scores (0..1) into segments.

    samples: [{t_s, score}] from a separate decoder/engine (e.g. ffmpeg
    scene/frame-diff stats). Returns contiguous segments above threshold.
    """
    _check_asset(asset_id)
    threshold = _num(threshold, "threshold", 0.0, 1.0)
    min_duration_s = _num(min_duration_s, "min_duration_s", 0.0, 3600.0)
    merge_gap_s = _num(merge_gap_s, "merge_gap_s", 0.0, 3600.0)
    pts = sorted((_num(s["t_s"], "t_s", 0.0), _num(s["score"], "score", 0.0, 1.0))
                 for s in samples)
    raw, start, prev, peak, total, n = [], None, None, 0.0, 0.0, 0
    for t, score in pts:
        if score >= threshold:
            if start is None:
                start, peak, total, n = t, score, score, 1
            elif t - prev <= merge_gap_s:
                peak, total, n = max(peak, score), total + score, n + 1
            else:
                raw.append((start, prev, peak, total / n))
                start, peak, total, n = t, score, score, 1
            prev = t
        elif start is not None and t - prev > merge_gap_s:
            raw.append((start, prev, peak, total / n))
            start = None
    if start is not None:
        raw.append((start, prev, peak, total / n))
    return [{"asset_id": asset_id, "start_s": a, "end_s": b,
             "peak_score": round(p, 4), "mean_score": round(m, 4)}
            for a, b, p, m in raw if b - a >= min_duration_s or a == b
            and min_duration_s == 0.0]


def search_segments(query, segments, media_kind=None, limit=20):
    """630/631: natural-language (lexical) search over indexed segments.

    segments: [{asset_id, start_s, end_s, text, tags?, media_kind}]
    text comes from transcripts (audio) or captions/tags (video). Accent-
    insensitive token overlap scoring; semantic embeddings are a separate
    engine and can re-rank these candidates later.
    """
    if media_kind not in (None, "video", "audio"):
        raise ValueError("invalid media_kind")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 200:
        raise ValueError("invalid limit")
    q = Counter(_tokens(query))
    if not q:
        raise ValueError("empty query")
    hits = []
    for seg in segments:
        if media_kind and seg.get("media_kind") != media_kind:
            continue
        _check_asset(seg["asset_id"])
        start = _num(seg["start_s"], "start_s", 0.0)
        end = _num(seg["end_s"], "end_s", 0.0)
        if end < start:
            raise ValueError("end_s < start_s")
        body = Counter(_tokens(seg.get("text", "") + " " +
                                " ".join(seg.get("tags", []))))
        matched = sum(min(q[t], body[t]) for t in q if t in body)
        if matched:
            hits.append({"asset_id": seg["asset_id"], "start_s": start,
                         "end_s": end, "media_kind": seg.get("media_kind"),
                         "score": round(matched / sum(q.values()), 4),
                         "matched_terms": sorted(t for t in q if t in body),
                         "text": seg.get("text", "")})
    hits.sort(key=lambda h: (-h["score"], h["asset_id"], h["start_s"]))
    return hits[:limit]


def sort_media(items, weights=None):
    """632: deterministic smart ranking from caller-supplied signals.

    items: [{asset_id, quality?, recency?, relevance?, duration_s?}] signals
    in 0..1 (duration only a tie-break preference for shorter clips).
    """
    weights = weights or {"quality": 0.4, "relevance": 0.4, "recency": 0.2}
    if set(weights) - {"quality", "relevance", "recency"} or \
            any(_num(v, "weight", 0.0, 1.0) < 0 for v in weights.values()):
        raise ValueError("invalid weights")
    total_w = sum(weights.values()) or 1.0
    ranked = []
    for item in items:
        _check_asset(item["asset_id"])
        score = sum(weights[k] * _num(item.get(k, 0.0), k, 0.0, 1.0)
                    for k in weights) / total_w
        ranked.append({"asset_id": item["asset_id"],
                       "score": round(score, 4),
                       "duration_s": _num(item.get("duration_s", 0.0),
                                          "duration_s", 0.0)})
    ranked.sort(key=lambda r: (-r["score"], r["duration_s"], r["asset_id"]))
    return ranked


def summarize_segments(asset_id, segments, max_items=5):
    """633: extractive summary — pick most term-central segments, in order.

    Generative rewriting needs a separate LLM engine; this never invents
    text, it only selects existing transcript/caption segments.
    """
    _check_asset(asset_id)
    if not isinstance(max_items, int) or isinstance(max_items, bool) \
            or not 1 <= max_items <= 50:
        raise ValueError("invalid max_items")
    rows = []
    for seg in segments:
        start = _num(seg["start_s"], "start_s", 0.0)
        end = _num(seg["end_s"], "end_s", 0.0)
        if end < start or not isinstance(seg.get("text"), str):
            raise ValueError("invalid segment")
        rows.append((start, end, seg["text"], Counter(_tokens(seg["text"]))))
    if not rows:
        return {"asset_id": asset_id, "summary": "", "segments": []}
    freq = Counter()
    for _, _, _, c in rows:
        freq.update(c)
    scored = sorted(rows, key=lambda r: (
        -sum(freq[t] for t in r[3]) / max(1, sum(r[3].values())), r[0]))
    chosen = sorted(scored[:max_items], key=lambda r: r[0])
    return {"asset_id": asset_id,
            "summary": " ".join(r[2].strip() for r in chosen),
            "segments": [{"start_s": a, "end_s": b, "text": t}
                         for a, b, t, _ in chosen]}
