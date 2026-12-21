"""Logique pure agent 18 — features 150-158 (snap, pistes, liaison, sync).

Aucun effet de bord, aucune I/O. Validation stricte des entrées (audit
sécurité : types, bornes, identifiants) avant tout calcul.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")
_TC = re.compile(r"^(\d{2}):(\d{2}):(\d{2})[:;](\d{2})$")
MAX_MS = 24 * 3600 * 1000


def _check_id(v, name):
    if not isinstance(v, str) or not _ID.match(v):
        raise ValueError(f"{name} invalide")
    return v


def _check_ms(v, name, allow_zero=True):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{name} doit être un entier ms")
    lo = 0 if allow_zero else 1
    if not lo <= v <= MAX_MS:
        raise ValueError(f"{name} hors bornes")
    return v


# 150-151 : déplacement magnétique / aimantation des clips
def snap_start(start_ms, duration_ms, targets_ms, threshold_ms, enabled=True):
    """Aimante le début OU la fin du clip au point cible le plus proche.

    Retourne (nouveau_start_ms, cible_aimantée|None). Désactivé ou hors
    seuil : position inchangée. Jamais de start négatif.
    """
    _check_ms(start_ms, "start_ms")
    _check_ms(duration_ms, "duration_ms", allow_zero=False)
    _check_ms(threshold_ms, "threshold_ms")
    targets = [_check_ms(t, "target_ms") for t in targets_ms]
    if not enabled or threshold_ms == 0 or not targets:
        return start_ms, None
    best = None  # (distance, nouveau_start, cible)
    for t in targets:
        for cand in (t, t - duration_ms):  # début sur cible, fin sur cible
            if cand < 0:
                continue
            d = abs(cand - start_ms)
            if d <= threshold_ms and (best is None or d < best[0]):
                best = (d, cand, t)
    return (best[1], best[2]) if best else (start_ms, None)


# 152-154 : verrouillage / désactivation / masquage des pistes
@dataclass(frozen=True)
class TrackState:
    track_id: str
    locked: bool = False
    enabled: bool = True    # désactivée = exclue du rendu/export
    hidden: bool = False    # masquée = invisible timeline, rendu inchangé

    def __post_init__(self):
        _check_id(self.track_id, "track_id")
        for f in ("locked", "enabled", "hidden"):
            if not isinstance(getattr(self, f), bool):
                raise ValueError(f"{f} doit être booléen")


def set_track(track: TrackState, **changes) -> TrackState:
    unknown = set(changes) - {"locked", "enabled", "hidden"}
    if unknown:
        raise ValueError(f"champs inconnus: {sorted(unknown)}")
    return replace(track, **changes)


def assert_editable(track: TrackState) -> None:
    """Une piste verrouillée refuse toute édition (garde serveur, pas UI)."""
    if track.locked:
        raise PermissionError(f"piste {track.track_id} verrouillée")


def included_in_export(track: TrackState) -> bool:
    return track.enabled  # hidden n'exclut pas du rendu


def visible_in_timeline(track: TrackState) -> bool:
    return not track.hidden


# 155-156 : liaison / déliaison audio-vidéo
def link_clips(groups: dict, clip_ids) -> dict:
    """Lie >=2 clips dans un groupe unique ; un clip déjà lié change de groupe."""
    ids = [_check_id(c, "clip_id") for c in clip_ids]
    if len(set(ids)) < 2:
        raise ValueError("liaison: au moins 2 clips distincts")
    out = {g: [c for c in m if c not in ids] for g, m in groups.items()}
    out = {g: m for g, m in out.items() if len(m) >= 2}
    out["grp_" + "_".join(sorted(ids))] = sorted(ids)
    return out


def unlink_clips(groups: dict, clip_ids) -> dict:
    ids = {_check_id(c, "clip_id") for c in clip_ids}
    out = {}
    for g, m in groups.items():
        rest = [c for c in m if c not in ids]
        if len(rest) >= 2:
            out[g] = rest
    return out


def linked_partners(groups: dict, clip_id) -> list:
    _check_id(clip_id, "clip_id")
    for m in groups.values():
        if clip_id in m:
            return [c for c in m if c != clip_id]
    return []


def move_linked(positions_ms: dict, groups: dict, clip_id, new_start_ms) -> dict:
    """Déplace un clip et ses partenaires liés du même delta (sync conservée)."""
    _check_ms(new_start_ms, "new_start_ms")
    if clip_id not in positions_ms:
        raise ValueError("clip inconnu")
    delta = new_start_ms - _check_ms(positions_ms[clip_id], "start_ms")
    out = dict(positions_ms)
    for c in [clip_id] + linked_partners(groups, clip_id):
        if c in out:
            out[c] = _check_ms(out[c] + delta, "start_ms")
    return out


# 157 : synchronisation audio-vidéo (décalage à appliquer à l'audio)
def sync_offset_ms(video_start_ms, audio_start_ms, reference_offset_ms=0):
    """Offset à ajouter au start audio pour l'aligner sur la vidéo.

    reference_offset_ms : écart voulu (ex. clap) entre les deux.
    """
    _check_ms(video_start_ms, "video_start_ms")
    _check_ms(audio_start_ms, "audio_start_ms")
    if isinstance(reference_offset_ms, bool) or not isinstance(reference_offset_ms, int):
        raise ValueError("reference_offset_ms entier requis")
    if abs(reference_offset_ms) > MAX_MS:
        raise ValueError("reference_offset_ms hors bornes")
    return video_start_ms + reference_offset_ms - audio_start_ms


# 158 : synchronisation par timecode (non-drop-frame)
def parse_timecode(tc: str, fps: int) -> int:
    """'HH:MM:SS:FF' -> numéro d'image absolu. fps entier 1..120."""
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("fps invalide")
    m = _TC.match(tc) if isinstance(tc, str) else None
    if not m:
        raise ValueError("timecode invalide (HH:MM:SS:FF)")
    h, mi, s, f = map(int, m.groups())
    if mi > 59 or s > 59 or f >= fps or h > 23:
        raise ValueError("timecode hors bornes")
    return ((h * 3600 + mi * 60 + s) * fps) + f


def format_timecode(frame: int, fps: int) -> str:
    if isinstance(frame, bool) or not isinstance(frame, int) or frame < 0:
        raise ValueError("frame invalide")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 120:
        raise ValueError("fps invalide")
    total_s, f = divmod(frame, fps)
    h, rem = divmod(total_s, 3600)
    mi, s = divmod(rem, 60)
    if h > 23:
        raise ValueError("timecode > 24h")
    return f"{h:02d}:{mi:02d}:{s:02d}:{f:02d}"


def sync_by_timecode(video_tc, audio_tc, fps, ignore_hours=False) -> int:
    """Images à décaler l'audio (+ = retarder) pour égaler le TC vidéo."""
    v = parse_timecode(video_tc, fps)
    a = parse_timecode(audio_tc, fps)
    if ignore_hours:
        day_h = 3600 * fps
        v, a = v % day_h, a % day_h
    return v - a
