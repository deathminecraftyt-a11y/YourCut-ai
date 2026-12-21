"""Agent 65 — pure-logic transcript/caption helpers (stdlib only).

No shell, no paths, no secrets: callers pass typed data (asset_id resolved
upstream). These functions implement the testable logic behind the proposed
yourcut.* tools in spec.json; transcription/translation engines stay
separate processes and are NOT implemented here.
"""
from __future__ import annotations
import re, unicodedata
from dataclasses import dataclass

def _norm(token: str) -> str:
    t = unicodedata.normalize("NFKD", token.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9']", "", t)

def _validate_words(words):
    if not isinstance(words, list) or not words:
        raise ValueError("words: liste non vide requise")
    prev = -1
    for w in words:
        if not isinstance(w.get("text"), str) or not w["text"].strip():
            raise ValueError("word.text requis")
        if not (0 <= w["start_ms"] < w["end_ms"]):
            raise ValueError("word: 0 <= start_ms < end_ms requis")
        if w["start_ms"] < prev:
            raise ValueError("words non triés/chevauchants")
        prev = w["end_ms"]

def search_phrase(words, query, limit=100):
    """568: find phrase (case/punctuation/accent-insensitive) -> time ranges."""
    _validate_words(words)
    q = [_norm(t) for t in query.split() if _norm(t)]
    if not q or not (1 <= limit <= 500):
        raise ValueError("query vide ou limit hors 1..500")
    toks = [_norm(w["text"]) for w in words]
    out = []
    for i in range(len(toks) - len(q) + 1):
        if toks[i:i+len(q)] == q:
            out.append({"word_from": i, "word_to": i+len(q)-1,
                        "start_ms": words[i]["start_ms"],
                        "end_ms": words[i+len(q)-1]["end_ms"]})
            if len(out) >= limit:
                break
    return out

def correct_transcript(words, corrections):
    """565: apply {word_index: new_text} corrections, timings preserved."""
    _validate_words(words)
    out = [dict(w) for w in words]
    for idx, text in corrections.items():
        i = int(idx)
        if not (0 <= i < len(out)) or not isinstance(text, str) or not text.strip():
            raise ValueError(f"correction invalide: {idx}")
        out[i]["text"] = text.strip()
        out[i]["corrected"] = True
    return out

def resync_cues(cues, offset_ms=0, scale=1.0):
    """564: manual sync t' = offset + t*scale, clamped >=0, no overlap created
    beyond reporting; rejects non-positive scale."""
    if scale <= 0:
        raise ValueError("scale > 0 requis")
    out, clamped = [], 0
    for c in cues:
        s = round(offset_ms + c["start_ms"] * scale)
        e = round(offset_ms + c["end_ms"] * scale)
        if s < 0:
            clamped += 1; s = 0
        if e <= s:
            e = s + 1
        out.append({**c, "start_ms": s, "end_ms": e})
    return {"cues": out, "clamped": clamped}

def text_edit_plan(words, delete_indices):
    """566/567: deleting words in text -> merged ripple-cut time ranges (plan
    only; applying cuts needs plan approval in the timeline engine)."""
    _validate_words(words)
    idx = sorted({int(i) for i in delete_indices})
    if any(not (0 <= i < len(words)) for i in idx):
        raise ValueError("delete_indices hors limites")
    cuts = []
    for i in idx:
        s, e = words[i]["start_ms"], words[i]["end_ms"]
        if cuts and s <= cuts[-1]["end_ms"]:
            cuts[-1]["end_ms"] = max(cuts[-1]["end_ms"], e)
        else:
            cuts.append({"start_ms": s, "end_ms": e})
    kept = [w for i, w in enumerate(words) if i not in set(idx)]
    return {"cuts": cuts, "kept_words": kept,
            "removed_ms": sum(c["end_ms"]-c["start_ms"] for c in cuts)}

def cues_from_words(words, max_chars=42, max_cue_ms=4000):
    """569: group timed words into caption cues (generation layout logic;
    speech recognition itself is the separate faster-whisper engine)."""
    _validate_words(words)
    cues, cur = [], []
    def flush():
        if cur:
            cues.append({"start_ms": cur[0]["start_ms"], "end_ms": cur[-1]["end_ms"],
                         "text": " ".join(w["text"] for w in cur)})
    for w in words:
        cand = " ".join([x["text"] for x in cur] + [w["text"]])
        if cur and (len(cand) > max_chars or w["end_ms"]-cur[0]["start_ms"] > max_cue_ms):
            flush(); cur = []
        cur.append(w)
    flush()
    return cues

def validate_multilingual_tracks(tracks):
    """571: one track per BCP-47-ish language tag, cues sorted/non-overlap."""
    seen = set()
    for t in tracks:
        lang = t.get("language", "")
        if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*", lang):
            raise ValueError(f"language invalide: {lang!r}")
        if lang in seen:
            raise ValueError(f"piste dupliquée: {lang}")
        seen.add(lang)
        prev = -1
        for c in t.get("cues", []):
            if not (0 <= c["start_ms"] < c["end_ms"]) or c["start_ms"] < prev:
                raise ValueError(f"cues invalides/chevauchantes: {lang}")
            prev = c["end_ms"]
    return {"languages": sorted(seen), "track_count": len(tracks)}

def apply_translation(cues, translated_texts, target_language):
    """572: attach externally-produced translations preserving timings.
    Translation itself requires a separate engine (see spec.json); this
    refuses count mismatch so timings can never silently drift."""
    if len(cues) != len(translated_texts):
        raise ValueError("nombre de traductions != nombre de cues")
    if any(not isinstance(t, str) or not t.strip() for t in translated_texts):
        raise ValueError("traduction vide interdite")
    return {"language": target_language,
            "cues": [{**c, "text": t.strip()} for c, t in zip(cues, translated_texts)]}
