"""Agent 137 — gestion avancée des médias (logique pure, non branchée).

Couvre 1197-1205 : base de ressources, identifiant unique, recherche par
empreinte, doublons, partage, bibliothèques centralisées, volumes,
déplacement automatique (plan sec), relocalisation par empreinte.
Aucun accès disque/réseau : l'appelant fournit empreintes et candidats,
et exécute lui-même les déplacements approuvés (jamais ici).
Style UI cible (spec.json) : Quantum bleu royal translucide
#1D4ED8 clair / #3B82F6 sombre, WCAG AA+, reduced-motion respecté ;
motion premium : entrées décalées, aucun plan figé — non branché.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass, field, replace

_FP_RE = re.compile(r"^[0-9a-f]{64}$")
_ID_RE = re.compile(r"^asset_[A-Za-z0-9_-]{16,64}$")


def fingerprint_bytes(data: bytes) -> str:
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("empreinte: bytes requis")
    return hashlib.sha256(bytes(data)).hexdigest()


def _check_fp(fp: str) -> str:
    fp = str(fp).removeprefix("sha256:").lower()
    if not _FP_RE.match(fp):
        raise ValueError("empreinte sha256 invalide")
    return fp


@dataclass(frozen=True)
class Resource:
    id: str
    fingerprint: str
    size: int
    volume: str
    library: str = "default"
    owner: str = "local"
    shared_with: frozenset = frozenset()
    location: str = ""          # nom logique, jamais exposé tel quel à l'IA
    pinned: bool = False
    online: bool = True

    def can_access(self, user: str) -> bool:
        return user == self.owner or user in self.shared_with


@dataclass(frozen=True)
class Volume:
    name: str
    capacity: int
    used: int = 0
    online: bool = True

    @property
    def free(self) -> int:
        return max(0, self.capacity - self.used)

    @property
    def fill_ratio(self) -> float:
        return self.used / self.capacity if self.capacity else 1.0


class ResourceDB:
    """Base de ressources en mémoire (1197) + identifiants uniques (1198)."""

    def __init__(self) -> None:
        self._by_id: dict[str, Resource] = {}
        self._volumes: dict[str, Volume] = {}
        self._libraries: set[str] = {"default"}

    # -- volumes / bibliothèques (1202, 1203) --
    def add_volume(self, volume: Volume) -> Volume:
        if volume.capacity <= 0 or volume.used < 0 or volume.used > volume.capacity:
            raise ValueError("volume invalide")
        self._volumes[volume.name] = volume
        return volume

    def add_library(self, name: str) -> str:
        if not name or not str(name).strip():
            raise ValueError("bibliothèque sans nom")
        self._libraries.add(str(name))
        return str(name)

    @property
    def libraries(self) -> tuple:
        return tuple(sorted(self._libraries))

    @property
    def volumes(self) -> tuple:
        return tuple(self._volumes.values())

    def choose_volume(self, size: int) -> Volume | None:
        """Volume en ligne avec assez de place, le moins rempli d'abord."""
        cands = [v for v in self._volumes.values() if v.online and v.free >= size]
        return min(cands, key=lambda v: v.fill_ratio) if cands else None

    # -- enregistrement / identité (1197, 1198) --
    def register(self, *, fingerprint: str, size: int, volume: str,
                 library: str = "default", owner: str = "local",
                 location: str = "", pinned: bool = False,
                 resource_id: str | None = None) -> Resource:
        fp = _check_fp(fingerprint)
        if size < 0:
            raise ValueError("taille négative")
        if volume not in self._volumes:
            raise ValueError("volume inconnu")
        if library not in self._libraries:
            raise ValueError("bibliothèque inconnue")
        rid = resource_id or ("asset_" + secrets.token_urlsafe(24))
        if not _ID_RE.match(rid):
            raise ValueError("identifiant invalide")
        if rid in self._by_id:
            raise ValueError("identifiant déjà utilisé")
        rec = Resource(rid, fp, int(size), volume, library, owner,
                       location=location, pinned=pinned)
        self._by_id[rid] = rec
        v = self._volumes[volume]
        self._volumes[volume] = replace(v, used=min(v.capacity, v.used + rec.size))
        return rec

    def get(self, resource_id: str) -> Resource | None:
        return self._by_id.get(resource_id)

    def all(self, *, library: str | None = None) -> tuple:
        rows = self._by_id.values()
        if library is not None:
            rows = [r for r in rows if r.library == library]
        return tuple(sorted(rows, key=lambda r: r.id))

    # -- empreinte / doublons (1199, 1200) --
    def search_by_fingerprint(self, query: str) -> tuple:
        """Exact (64 hex) ou préfixe >= 8 hex ; sinon refus."""
        q = str(query).removeprefix("sha256:").lower()
        if len(q) < 8 or not re.fullmatch(r"[0-9a-f]+", q):
            raise ValueError("préfixe d'empreinte trop court ou invalide")
        return tuple(r for r in self.all() if r.fingerprint.startswith(q))

    def duplicates(self) -> tuple:
        """Groupes (>=2) de même empreinte : médias identiques."""
        groups: dict[str, list] = {}
        for r in self.all():
            groups.setdefault(r.fingerprint, []).append(r)
        return tuple(tuple(v) for v in groups.values() if len(v) >= 2)

    # -- partage (1201) --
    def share(self, resource_id: str, *, by: str, with_user: str) -> Resource:
        rec = self._by_id.get(resource_id)
        if rec is None or rec.owner != by:
            raise ValueError("partage refusé")  # générique, pas d'énumération
        rec = replace(rec, shared_with=rec.shared_with | {with_user})
        self._by_id[resource_id] = rec
        return rec

    def visible_to(self, user: str) -> tuple:
        return tuple(r for r in self.all() if r.can_access(user))

    # -- déplacement automatique : plan sec seulement (1204) --
    def plan_auto_move(self, *, threshold: float = 0.9) -> tuple:
        """Déplacements proposés depuis les volumes >= seuil vers le moins
        rempli ayant la place. Épinglés et partagés exclus. N'exécute rien."""
        if not 0 < threshold <= 1:
            raise ValueError("seuil hors (0,1]")
        moves, reserved = [], {}
        for src in sorted(self._volumes.values(), key=lambda v: -v.fill_ratio):
            if not src.online or src.fill_ratio < threshold:
                continue
            for rec in self.all():
                if rec.volume != src.name or rec.pinned or rec.shared_with:
                    continue
                dest = None
                for v in sorted(self._volumes.values(), key=lambda x: x.fill_ratio):
                    if v.name == src.name or not v.online:
                        continue
                    if v.free - reserved.get(v.name, 0) >= rec.size:
                        dest = v
                        break
                if dest is None:
                    continue
                reserved[dest.name] = reserved.get(dest.name, 0) + rec.size
                moves.append({"resource_id": rec.id, "from": src.name,
                              "to": dest.name, "size": rec.size,
                              "reason": "volume_sature", "dry_run": True})
        return tuple(moves)

    # -- relocalisation (1205) --
    def mark_offline(self, resource_id: str) -> Resource:
        rec = self._by_id[resource_id]
        rec = replace(rec, online=False)
        self._by_id[resource_id] = rec
        return rec

    def relocalise(self, candidates) -> dict:
        """candidates: itérable de {location, fingerprint}. Apparie les
        ressources hors ligne par empreinte exacte unique ; ambiguïté ou
        absence = laissé hors ligne, signalé. Met à jour la base."""
        by_fp: dict[str, list] = {}
        for c in candidates:
            try:
                fp = _check_fp(c["fingerprint"])
            except (KeyError, TypeError, ValueError):
                continue
            by_fp.setdefault(fp, []).append(str(c.get("location", "")))
        done, ambiguous, missing = [], [], []
        for rec in list(self.all()):
            if rec.online:
                continue
            hits = by_fp.get(rec.fingerprint, [])
            if len(hits) == 1:
                self._by_id[rec.id] = replace(rec, online=True, location=hits[0])
                done.append(rec.id)
            elif len(hits) > 1:
                ambiguous.append(rec.id)
            else:
                missing.append(rec.id)
        return {"relocalised": done, "ambiguous": ambiguous, "missing": missing}
