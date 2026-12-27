"""Lot 14 export (2026-12-27) : pièces minimales manquantes.

- 843 AAF : conteneur Compound File Binary (CFB/OLE2, signature
  D0CF11E0) portant les flux Header-2 / timeline / manifest.
  Limite honnête : ce n'est PAS le modèle d'objets AAF Edit
  Protocol (CompositionMob/MasterMob du FilmCraft Rust
  craft/filmcraft/crates/interchange/src/aaf.rs, non branché ici,
  pas de toolchain Rust) ; ouverture Avid/Premiere non prouvée.
- 845 projet complet : ZIP déterministe bundle (yourcut.json +
  médias référencés confinés + manifest.json d'empreintes).
- 884 filigrane : document ASS coin haut-droit semi-transparent,
  incrusté par le rendu existant (titles.ass).
- 829/830 tags couleur : primaires/transfert/matrice déduits des
  effets color (color_space_convert / hdr_delivery) pour le
  bitstream filter h264_metadata du mux final.
"""
from __future__ import annotations

import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path
from typing import Any, Mapping, Optional

__all__ = ["aaf_cfb_bytes", "project_zip_bytes", "watermark_ass",
           "color_delivery_tags"]

_END = 0xFFFFFFFE
_FATSECT = 0xFFFFFFFD
_FREE = 0xFFFFFFFF


def _pad512(data: bytes) -> bytes:
    return data + b"\x00" * (-len(data) % 512)


def aaf_cfb_bytes(timeline: Mapping, assets: Mapping,
                  project_id: str, revision: Any) -> bytes:
    """CFB v3 (secteurs 512) : root + 3 flux >= 4096 octets
    (pas de mini-stream), FAT + répertoire valides OLE2."""
    payload = {
        "format": "yourcut.aaf-timeline/v1",
        "project_id": project_id, "revision": revision,
        "timeline": timeline,
        "assets": {k: {"id": v.get("id"), "kind": v.get("kind"),
                       "name": v.get("name"),
                       "paths": v.get("paths")}
                   for k, v in assets.items()
                   if isinstance(v, Mapping)},
        "limits_fr": "Conteneur CFB + flux timeline/manifest ; "
                     "modele d'objets AAF Edit Protocol non "
                     "produit (FilmCraft Rust non branche), "
                     "ouverture Avid/Premiere non prouvee.",
    }
    timeline_json = json.dumps(payload, ensure_ascii=False,
                               sort_keys=True).encode("utf-8")
    timeline_json += b" " * max(0, 4096 - len(timeline_json))
    manifest = json.dumps({
        "format": "yourcut.aaf-manifest/v1",
        "project_id": project_id, "revision": revision,
        "timeline_sha256": hashlib.sha256(
            timeline_json).hexdigest(),
        "clip_count": len(timeline.get("clips") or []),
    }, sort_keys=True).encode("utf-8")
    manifest += b" " * max(0, 4096 - len(manifest))
    header_stream = (b"YourCut AAF export (CFB container)\x00"
                     + bytes(4096))[:4096]
    streams = [("Header-2", header_stream),
               ("timeline", timeline_json),
               ("manifest", manifest)]
    # Secteurs : 0=FAT, 1=répertoire, puis flux chaînés.
    sector_data = []
    starts = []
    next_sector = 2
    for _name, data in streams:
        starts.append(next_sector)
        count = len(_pad512(data)) // 512
        next_sector += count
        sector_data.append(_pad512(data))
    total_sectors = next_sector
    fat = [_FREE] * 128
    fat[0] = _FATSECT
    fat[1] = _END
    for start, (_name, data) in zip(starts, streams):
        count = len(_pad512(data)) // 512
        for i in range(count):
            fat[start + i] = (start + i + 1
                              if i < count - 1 else _END)
    assert total_sectors <= 128, "lot14 AAF: trop de secteurs"
    fat_sector = struct.pack("<128I", *fat)

    def entry(name, obj_type, left, right, child, start, size):
        raw_name = (name + "\x00").encode("utf-16-le")
        buf = bytearray(128)
        buf[:len(raw_name)] = raw_name
        struct.pack_into("<H", buf, 64, len(raw_name))
        buf[66] = obj_type
        buf[67] = 1  # red-black : noir
        struct.pack_into("<III", buf, 68, left, right, child)
        # CLSID (80..96) + state bits + timestamps : zéros.
        struct.pack_into("<I", buf, 116, start)
        struct.pack_into("<Q", buf, 120, size)
        return bytes(buf)

    none = 0xFFFFFFFF
    directory = b"".join([
        entry("Root Entry", 5, none, none, 1, _END, 0),
        entry("Header-2", 2, none, 2, none, starts[0],
              len(streams[0][1])),
        entry("timeline", 2, none, 3, none, starts[1],
              len(streams[1][1])),
        entry("manifest", 2, none, none, none, starts[2],
              len(streams[2][1])),
    ])
    header = bytearray(512)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<HHHHH", header, 24, 0x003E, 3, 0xFFFE,
                     9, 6)
    struct.pack_into("<I", header, 40, 0)        # dir sectors (v3)
    struct.pack_into("<I", header, 44, 1)        # FAT sectors
    struct.pack_into("<I", header, 48, 1)        # first dir sector
    struct.pack_into("<I", header, 56, 4096)     # mini cutoff
    struct.pack_into("<I", header, 60, _END)     # first miniFAT
    struct.pack_into("<I", header, 64, 0)        # miniFAT count
    struct.pack_into("<I", header, 68, _END)     # first DIFAT
    struct.pack_into("<I", header, 72, 0)        # DIFAT count
    difat = [0] + [_FREE] * 108
    struct.pack_into("<109I", header, 76, *difat)
    return (bytes(header) + fat_sector + directory
            + b"".join(sector_data))


def project_zip_bytes(bundle_dir: Path, doc: Mapping) -> tuple:
    """ZIP projet complet déterministe ; retourne (bytes, rapport).
    Médias : chemins d'assets confinés au bundle, symlinks refusés
    (ignorés + rapportés, jamais suivis)."""
    files: dict[str, str] = {}
    report = []
    entries: list[tuple[str, bytes]] = []
    doc_bytes = (bundle_dir / "yourcut.json").read_bytes()
    entries.append(("yourcut.json", doc_bytes))
    seen = {"yourcut.json"}
    for asset in doc.get("assets") or []:
        if not isinstance(asset, Mapping):
            continue
        for rel in asset.get("paths") or []:
            if not isinstance(rel, str) or rel in seen:
                continue
            seen.add(rel)
            path = (bundle_dir / rel)
            try:
                resolved = path.resolve()
                resolved.relative_to(bundle_dir.resolve())
            except (OSError, ValueError):
                report.append({"code": "asset_outside_bundle",
                               "severity": "loss",
                               "detail_fr": f"{rel} hors bundle, "
                                            "non exporté."})
                continue
            if path.is_symlink() or not resolved.is_file():
                report.append({"code": "asset_offline",
                               "severity": "loss",
                               "detail_fr": f"{rel} absent ou lien, "
                                            "non exporté."})
                continue
            entries.append((rel, resolved.read_bytes()))
    for name, data in entries:
        files[name] = hashlib.sha256(data).hexdigest()
    manifest = json.dumps({
        "format": "yourcut.project-export/v1",
        "project_id": doc.get("project_id"),
        "revision": doc.get("revision"),
        "files": files,
    }, ensure_ascii=False, sort_keys=True, indent=2).encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in [*entries,
                           ("manifest.json", manifest)]:
            info = zipfile.ZipInfo(name,
                                   date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            zf.writestr(info, data)
    report.insert(0, {
        "code": "project_complete", "severity": "info",
        "detail_fr": f"{len(entries)} fichiers (document + "
                     f"{len(entries) - 1} médias) + manifest "
                     "d'empreintes SHA-256."})
    return out.getvalue(), report


def _ass_ts(seconds: float) -> str:
    cs = int(round(max(0.0, seconds) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def watermark_ass(text: str, width: int, height: int,
                  duration_s: float) -> str:
    """ASS filigrane coin haut-droit, blanc semi-transparent."""
    clean = text.replace("{", "(").replace("}", ")") \
        .replace("\n", " ").strip()[:64]
    size = max(14, round(height * 0.045))
    margin = max(8, round(width * 0.02))
    return (
        "[Script Info]\nScriptType: v4.00+\n"
        f"PlayResX: {width}\nPlayResY: {height}\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, "
        "SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, "
        "Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: YourCutWatermark,DejaVu Sans,{size},"
        "&H66FFFFFF,&H66FFFFFF,&H66000000,&H00000000,-1,0,0,0,"
        f"100,100,0,0,1,1,0,9,{margin},{margin},{margin},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, "
        "MarginR, MarginV, Effect, Text\n"
        f"Dialogue: 0,{_ass_ts(0)},{_ass_ts(duration_s)},"
        f"YourCutWatermark,,0,0,0,,{clean}\n")


def color_delivery_tags(plan: Mapping) -> Optional[tuple]:
    """(primaries, transfer, matrix) codes h264_metadata déduits
    des effets color du plan, ou None (aucune livraison couleur).
    HDR prime sur conversion d'espace."""
    space = None
    for seg in plan.get("segments") or []:
        for kind, _intensity, params in seg.get("effects") or []:
            if kind != "color" or not isinstance(params, Mapping):
                continue
            hdr = params.get("hdr_delivery", "off")
            if hdr == "pq":
                return (9, 16, 9)    # BT.2020 / SMPTE ST 2084
            if hdr == "hlg":
                return (9, 18, 9)    # BT.2020 / ARIB STD-B67
            conv = params.get("color_space_convert", "off")
            if conv == "bt709_to_bt2020":
                space = (9, 14, 9)   # BT.2020 primaires/matrice
            elif conv in ("bt601_to_bt709", "bt2020_to_bt709"):
                space = (1, 1, 1)    # BT.709
    return space
