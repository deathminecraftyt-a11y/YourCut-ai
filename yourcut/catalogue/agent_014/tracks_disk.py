"""Agent 014 — logique pure : registre de pistes typées + espace disque.

Checkpoint catalogue (ids 115-123). Aucun accès disque, aucun shell,
aucun chemin : entrées = asset_id / track_id + tailles déjà probées.
Non branché au MCP : à intégrer via les outils yourcut.* de spec.json.
Plafond aligné sur FilmCraft (MAX_TRACKS = 999 par type,
craft/filmcraft/crates/engine/src/sequence_tools.rs).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_TRACKS_PER_KIND = 999
TRACK_KINDS = ("video", "audio", "image", "text", "subtitle", "effect",
               "adjustment")
ASSET_KINDS = ("video", "audio", "image", "texte", "lut", "police")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$")


class TrackError(ValueError):
    pass


@dataclass
class TrackRegistry:
    """Pistes d'une timeline, par type, ids uniques, plafond 999/type."""

    tracks: dict[str, str] = field(default_factory=dict)  # track_id -> kind

    def add_track(self, track_id: str, kind: str) -> dict:
        if not isinstance(track_id, str) or not _ID_RE.match(track_id):
            raise TrackError(f"track_id invalide: {track_id!r}")
        if kind not in TRACK_KINDS:
            raise TrackError(f"kind inconnu: {kind!r}, autorisés {TRACK_KINDS}")
        if track_id in self.tracks:
            raise TrackError(f"piste déjà présente: {track_id}")
        if self.count(kind) >= MAX_TRACKS_PER_KIND:
            raise TrackError(
                f"plafond {MAX_TRACKS_PER_KIND} pistes {kind} atteint "
                "(limite système, pas illimité)")
        self.tracks[track_id] = kind
        return {"track_id": track_id, "kind": kind,
                "index_in_kind": self.count(kind) - 1}

    def count(self, kind: str | None = None) -> int:
        if kind is None:
            return len(self.tracks)
        return sum(1 for k in self.tracks.values() if k == kind)

    def summary(self) -> dict:
        return {"total": self.count(),
                "by_kind": {k: self.count(k) for k in TRACK_KINDS},
                "max_per_kind": MAX_TRACKS_PER_KIND}


def disk_usage(assets: list[dict],
               quota_bytes: int | None = None) -> dict:
    """Espace disque utilisé par un projet, depuis les tailles probées.

    assets: [{asset_id, kind, size_bytes}] (size_bytes None = offline,
    compté à part, jamais inventé). Aucun chemin accepté.
    """
    if quota_bytes is not None and (type(quota_bytes) is not int
                                     or quota_bytes <= 0):
        raise TrackError("quota_bytes doit être un entier > 0 ou None")
    by_kind = {k: 0 for k in ASSET_KINDS}
    total = online = offline = 0
    seen: set[str] = set()
    for a in assets:
        aid, kind, size = a.get("asset_id"), a.get("kind"), a.get("size_bytes")
        if not isinstance(aid, str) or not _ID_RE.match(aid):
            raise TrackError(f"asset_id invalide: {aid!r}")
        if aid in seen:
            raise TrackError(f"asset en double: {aid}")
        seen.add(aid)
        if kind not in ASSET_KINDS:
            raise TrackError(f"kind d'asset inconnu: {kind!r}")
        if size is None:
            offline += 1
            continue
        if type(size) is not int or size < 0:
            raise TrackError(f"size_bytes invalide pour {aid}: {size!r}")
        by_kind[kind] += size
        total += size
        online += 1
    out = {"total_bytes": total, "by_kind_bytes": by_kind,
           "assets_online": online, "assets_offline": offline,
           "human": _human(total)}
    if quota_bytes is not None:
        out["quota_bytes"] = quota_bytes
        out["quota_used_ratio"] = round(total / quota_bytes, 6)
        out["over_quota"] = total > quota_bytes
    return out


def _human(n: int) -> str:
    for unit, div in (("Gio", 1 << 30), ("Mio", 1 << 20), ("Kio", 1 << 10)):
        if n >= div:
            return f"{n / div:.2f} {unit}"
    return f"{n} o"
