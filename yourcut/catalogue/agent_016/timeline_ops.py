"""Agent 016 — logique pure timeline (stdlib uniquement).

Couvre ids 133-140 : sequences a frequences differentes, placement
glisser-deposer (plan IA par asset_id), deplacer/couper/diviser/rogner/
raccourcir/allonger un clip, avec bornes source et anti-chevauchement.
Aucun shell, aucun chemin, asset_id seulement. Ne mute pas l'entree.
Design-premium : chaque operation retourne un inverse (undo) explicite.
Video-sound-design : les clips audio suivent les memes regles, gain intact.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from fractions import Fraction

@dataclass(frozen=True)
class SequenceRate:
    fps_num: int
    fps_den: int = 1
    def __post_init__(self):
        if not (isinstance(self.fps_num, int) and isinstance(self.fps_den, int)):
            raise ValueError("fps entier requis")
        if self.fps_den <= 0 or not (1 <= self.fps_num / self.fps_den <= 120):
            raise ValueError("fps hors 1..120")
    @property
    def fps(self) -> Fraction:
        return Fraction(self.fps_num, self.fps_den)
    def ms_to_frame(self, ms: int) -> int:
        if ms < 0: raise ValueError("ms negatif")
        return round(Fraction(ms, 1000) * self.fps)
    def frame_to_ms(self, frame: int) -> int:
        if frame < 0: raise ValueError("frame negatif")
        return round(Fraction(frame, 1) / self.fps * 1000)
    def convert_ms(self, ms: int, other: "SequenceRate") -> int:
        """Instant ms aligne sur la grille de cette sequence, exprime en ms
        (grille cible via other.ms_to_frame si besoin)."""
        return self.frame_to_ms(self.ms_to_frame(ms))

@dataclass(frozen=True)
class Clip:
    clip_id: str
    asset_id: str
    track_id: str
    start_ms: int          # position timeline
    duration_ms: int
    source_in_ms: int = 0  # debut dans le media source
    source_duration_ms: int = 0  # 0 = inconnu (allongement refuse)
    def __post_init__(self):
        for v in (self.clip_id, self.asset_id, self.track_id):
            if not v or "/" in v or "\\" in v or ".." in v:
                raise ValueError(f"id invalide: {v!r}")
        if self.start_ms < 0 or self.duration_ms <= 0 or self.source_in_ms < 0:
            raise ValueError("bornes clip invalides")
        if self.source_duration_ms and self.source_in_ms + self.duration_ms > self.source_duration_ms:
            raise ValueError("clip depasse la source")
    @property
    def end_ms(self) -> int:
        return self.start_ms + self.duration_ms

def _overlap(clips, cand: Clip, ignore=()):
    for c in clips:
        if c.clip_id in ignore or c.track_id != cand.track_id: continue
        if cand.start_ms < c.end_ms and c.start_ms < cand.end_ms:
            raise ValueError(f"chevauchement avec {c.clip_id}")

def drop_place(clips, *, clip_id, asset_id, track_id, start_ms, duration_ms,
               source_duration_ms=0, snap_ms=0):
    """134 glisser-deposer -> plan IA : pose un asset_id, snap optionnel."""
    if snap_ms > 0:
        start_ms = round(start_ms / snap_ms) * snap_ms
    cand = Clip(clip_id, asset_id, track_id, start_ms, duration_ms, 0, source_duration_ms)
    _overlap(clips, cand)
    return cand, {"op": "clip.remove", "clip_id": clip_id}  # inverse undo

def move_clip(clips, clip: Clip, *, track_id, start_ms):
    cand = replace(clip, track_id=track_id, start_ms=start_ms)
    _overlap(clips, cand, ignore=(clip.clip_id,))
    return cand, {"op": "clip.move", "clip_id": clip.clip_id,
                  "track_id": clip.track_id, "start_ms": clip.start_ms}

def split_clip(clip: Clip, *, at_ms, new_clip_id):
    """136 couper / 137 diviser : at_ms absolu timeline, strictement interieur."""
    if not (clip.start_ms < at_ms < clip.end_ms):
        raise ValueError("split hors du clip")
    left = replace(clip, duration_ms=at_ms - clip.start_ms)
    right = replace(clip, clip_id=new_clip_id, start_ms=at_ms,
                    duration_ms=clip.end_ms - at_ms,
                    source_in_ms=clip.source_in_ms + (at_ms - clip.start_ms))
    return (left, right), {"op": "clip.join", "clip_id": clip.clip_id,
                           "new_clip_id": new_clip_id}

def trim_clip(clips, clip: Clip, *, start_ms=None, duration_ms=None):
    """138 rogner / 139 raccourcir / 140 allonger (borne par la source).
    start_ms deplace le bord gauche en ajustant source_in (rogner la tete)."""
    new_start = clip.start_ms if start_ms is None else start_ms
    delta = new_start - clip.start_ms
    new_in = clip.source_in_ms + delta
    new_dur = (clip.duration_ms - delta) if duration_ms is None else duration_ms
    if new_in < 0:
        raise ValueError("pas de media avant le debut source (allongement tete impossible)")
    cand = replace(clip, start_ms=new_start, duration_ms=new_dur, source_in_ms=new_in)
    if duration_ms is not None and duration_ms > clip.duration_ms and not clip.source_duration_ms:
        raise ValueError("allongement refuse: duree source inconnue")
    _overlap(clips, cand, ignore=(clip.clip_id,))
    return cand, {"op": "clip.trim", "clip_id": clip.clip_id,
                  "start_ms": clip.start_ms, "duration_ms": clip.duration_ms}
