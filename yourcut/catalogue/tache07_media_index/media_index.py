"""Index média réel YourCut (tâche 7 catalogue) — stdlib + ffprobe/ffmpeg.

Couvre les fonctionnalités matrice 84 (orientation), 87 (recherche par nom),
91 (couleur dominante), 111 (utilisés/inutilisés), 112 (nettoyage temp),
et renforce 89/90 (date/résolution). Aucun branchement MCP/UI ici :
statut honnête = codee_non_prouvee tant que l'outil IA n'est pas prouvé.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import subprocess
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

TEMP_PATTERNS = (".tmp", ".part", ".cache", "~", ".proxy.tmp")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _run(cmd: list[str]) -> bytes:
    return subprocess.run(cmd, check=True, capture_output=True, timeout=60).stdout


def jpeg_exif_orientation(data: bytes) -> int | None:
    """Orientation EXIF (tag 0x0112) d'un JPEG, parse stdlib borné."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 4 <= len(data):
        if data[i] != 0xFF:
            return None
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        seg = data[i + 4:i + 2 + length]
        if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
            tiff = seg[6:]
            endian = "<" if tiff[:2] == b"II" else ">"
            ifd = struct.unpack(endian + "I", tiff[4:8])[0]
            count = struct.unpack(endian + "H", tiff[ifd:ifd + 2])[0]
            for n in range(count):
                e = tiff[ifd + 2 + 12 * n: ifd + 14 + 12 * n]
                if struct.unpack(endian + "H", e[:2])[0] == 0x0112:
                    return struct.unpack(endian + "H", e[8:10])[0]
            return None
        i += 2 + length
    return None


def probe_orientation(path: str | Path) -> dict:
    """Rotation/orientation réelle via ffprobe (side_data) ou EXIF JPEG."""
    p = Path(path)
    rotation = 0
    width = height = None
    exif = jpeg_exif_orientation(p.read_bytes()[:262144]) if p.suffix.lower() in (".jpg", ".jpeg") else None
    if exif in (3, 6, 8):
        rotation = {3: 180, 6: 90, 8: 270}[exif]
    try:
        out = _run(["ffprobe", "-v", "quiet", "-print_format", "json",
                    "-show_streams", str(p)])
        for s in json.loads(out).get("streams", []):
            if s.get("codec_type") == "video":
                width, height = s.get("width"), s.get("height")
                for sd in s.get("side_data_list", []):
                    if "rotation" in sd:
                        rotation = int(sd["rotation"]) % 360
                tag_rot = (s.get("tags") or {}).get("rotate")
                if tag_rot:
                    rotation = int(tag_rot) % 360
                break
    except (subprocess.SubprocessError, FileNotFoundError, json.JSONDecodeError):
        pass
    w, h = (height, width) if rotation in (90, 270) else (width, height)
    orient = "inconnue"
    if w and h:
        orient = "portrait" if h > w else "paysage" if w > h else "carre"
    return {"rotation": rotation, "width": width, "height": height,
            "display_width": w, "display_height": h, "orientation": orient}


def dominant_color(path: str | Path) -> tuple[int, int, int] | None:
    """Couleur dominante réelle : 1 frame ffmpeg 32x32, mode quantifié /32."""
    try:
        raw = _run(["ffmpeg", "-v", "quiet", "-i", str(path), "-frames:v", "1",
                    "-vf", "scale=32:32", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    except (subprocess.SubprocessError, FileNotFoundError):
        return None
    pixels = [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]
    if not pixels:
        return None
    buckets: dict[tuple, list] = {}
    for px in pixels:
        buckets.setdefault(tuple(c // 32 for c in px), []).append(px)
    best = max(buckets.values(), key=len)
    return tuple(sum(c[i] for c in best) // len(best) for i in range(3))


@dataclass
class MediaEntry:
    asset_id: str
    display_name: str
    kind: str
    sha256: str
    size_bytes: int
    imported_at: float
    orientation: str = "inconnue"
    rotation: int = 0
    width: int | None = None
    height: int | None = None
    dominant_rgb: list | None = None


@dataclass
class MediaIndex:
    entries: dict[str, MediaEntry] = field(default_factory=dict)

    def add_file(self, path: str | Path, kind: str = "video") -> MediaEntry:
        p = Path(path)
        data = p.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        probe = probe_orientation(p)
        color = dominant_color(p) if kind in ("video", "image") else None
        entry = MediaEntry(
            asset_id="asset_" + sha[:16], display_name=p.name, kind=kind,
            sha256=sha, size_bytes=len(data), imported_at=time.time(),
            orientation=probe["orientation"], rotation=probe["rotation"],
            width=probe["display_width"], height=probe["display_height"],
            dominant_rgb=list(color) if color else None)
        self.entries[entry.asset_id] = entry
        return entry

    def save(self, path: str | Path) -> None:
        p = Path(path)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(e) for e in self.entries.values()],
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)

    @classmethod
    def load(cls, path: str | Path) -> "MediaIndex":
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls({r["asset_id"]: MediaEntry(**r) for r in rows})

    def search_by_name(self, query: str) -> list[MediaEntry]:
        tokens = _norm(query).split()
        return [e for e in self.entries.values()
                if all(t in _norm(e.display_name) for t in tokens)]

    def search_by_dominant_color(self, rgb, tolerance: int = 48) -> list[MediaEntry]:
        return [e for e in self.entries.values() if e.dominant_rgb and
                sum((a - b) ** 2 for a, b in zip(e.dominant_rgb, rgb)) ** 0.5 <= tolerance]

    def search_by_date(self, since: float, until: float) -> list[MediaEntry]:
        return [e for e in self.entries.values() if since <= e.imported_at <= until]

    def search_by_resolution(self, min_w: int, min_h: int) -> list[MediaEntry]:
        return [e for e in self.entries.values()
                if (e.width or 0) >= min_w and (e.height or 0) >= min_h]

    def usage_report(self, referenced_ids) -> dict:
        ref = set(referenced_ids)
        used = [e.asset_id for e in self.entries.values() if e.asset_id in ref]
        unused = [e.asset_id for e in self.entries.values() if e.asset_id not in ref]
        return {"used": used, "unused": unused,
                "unused_bytes": sum(self.entries[i].size_bytes for i in unused)}


def plan_temp_cleanup(root: str | Path, older_than_days: float = 7,
                      now: float | None = None) -> list[dict]:
    """Dry-run : seuls fichiers temporaires anciens sous root (jamais hors root)."""
    root = Path(root).resolve()
    cutoff = (now or time.time()) - older_than_days * 86400
    plan = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name.lower().endswith(TEMP_PATTERNS) \
                and p.stat().st_mtime < cutoff:
            plan.append({"path": str(p), "size_bytes": p.stat().st_size})
    return plan


def execute_temp_cleanup(root: str | Path, plan: list[dict]) -> dict:
    """Exécute un plan en re-vérifiant confinement + motif avant chaque suppression."""
    root = Path(root).resolve()
    removed, refused = [], []
    for item in plan:
        p = Path(item["path"]).resolve()
        if root not in p.parents or not p.name.lower().endswith(TEMP_PATTERNS):
            refused.append(str(p))
            continue
        if p.is_file():
            p.unlink()
            removed.append(str(p))
    return {"removed": removed, "refused": refused}
