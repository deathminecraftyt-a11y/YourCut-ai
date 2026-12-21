"""Pure-logic transcript layer (agent 064): manual segments, speaker turns,
speaker separation (grouping) and automatic synchronisation (offset/scale fit).
No audio engine here: ASR/diarisation stay separate-process engines feeding
labelled segments. asset_id only, no paths, no shell."""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Segment:
    start_s: float; end_s: float; text: str; speaker: str = "S1"
    def validate(self):
        if self.start_s < 0 or self.end_s <= self.start_s: raise ValueError("invalid times")
        if not self.text.strip(): raise ValueError("empty text")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", self.speaker): raise ValueError("bad speaker id")
        return self

def normalize_manual(segments):
    """Manual transcription: validate, sort, reject overlaps, trim text."""
    segs = sorted((Segment(s.start_s, s.end_s, " ".join(s.text.split()), s.speaker).validate()
                   for s in segments), key=lambda s: s.start_s)
    for a, b in zip(segs, segs[1:]):
        if b.start_s < a.end_s: raise ValueError("overlapping segments")
    return segs

def speaker_changes(segments):
    """Detection of speaker changes from labelled segments."""
    segs = normalize_manual(segments)
    return [{"at_s": b.start_s, "from": a.speaker, "to": b.speaker}
            for a, b in zip(segs, segs[1:]) if a.speaker != b.speaker]

def separate_speakers(segments):
    """Separation of contributors: per-speaker tracks + speaking time."""
    out = {}
    for s in normalize_manual(segments):
        t = out.setdefault(s.speaker, {"segments": [], "speaking_s": 0.0})
        t["segments"].append(s); t["speaking_s"] = round(t["speaking_s"] + s.end_s - s.start_s, 6)
    return out

def fit_sync(anchors):
    """Automatic synchronisation: least-squares affine fit target = a*source + b
    from (source_s, target_s) anchors (e.g. matched words). Returns (a, b, max_err)."""
    pts = [(float(x), float(y)) for x, y in anchors]
    if len(pts) < 2: raise ValueError("need >=2 anchors")
    n = len(pts); mx = sum(x for x, _ in pts)/n; my = sum(y for _, y in pts)/n
    den = sum((x-mx)**2 for x, _ in pts)
    if den == 0: raise ValueError("degenerate anchors")
    a = sum((x-mx)*(y-my) for x, y in pts)/den; b = my - a*mx
    if a <= 0: raise ValueError("non-positive scale")
    return a, b, max(abs(a*x+b-y) for x, y in pts)

def apply_sync(segments, a, b):
    return normalize_manual([Segment(max(0.0, a*s.start_s+b), max(0.0, a*s.end_s+b),
                                     s.text, s.speaker) for s in segments])
