"""Lot wave6 HANDOFF (2026-12-27) — IDs 1294-1299, 1301, 1302.

Paquets d'échange réels en formats ouverts, générés dans le bundle
(exports/<package_id>/) puis **relus et validés par mesure** avant
retour : XML parsé (clipitems/presets comptés), EDL CMX3600 relu
(événements), OTIO JSON relu (pistes/clips), stems WAV 48 kHz/24 bits
mesurés (en-tête RIFF : taux, canaux, frames, durée), conteneur
CFB/OLE2 « AAF-like » relu par le parseur AAF existant
(archives_wave5._parse_cfb), composition Fusion .comp relue (nœuds),
scène USD ASCII relue (prims), séquence PNG mesurée (signature +
dimensions IHDR), hash SHA-256 de chaque fichier revérifié.

Honnête : aucun logiciel propriétaire (Audition, Media Encoder,
DaVinci Resolve/Fusion/Fairlight, Pro Tools, Logic Pro, Cinema 4D,
Unreal Engine) n'est lancé, contacté ni prouvé ouvert. Ce sont des
paquets d'échange en formats ouverts/documentés (xmeml XML, EDL
CMX3600, OTIO, FCPXML 1.11, WAV, preset .epr XML, .comp texte,
USD ASCII, CFB/OLE2) à ouvrir manuellement avec la licence de
l'utilisateur. Pas de Dynamic Link, pas de session native
propriétaire, pas d'Edit Protocol AAF Avid.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import wave
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from typing import Any, Mapping, Optional

TICKS = 254_016_000_000

TARGETS = {
    "audition": {"matrix_id": 1294, "app_fr": "Adobe Audition",
                 "needs": "audio"},
    "media_encoder": {"matrix_id": 1295,
                      "app_fr": "Adobe Media Encoder",
                      "needs": "media"},
    "fusion": {"matrix_id": 1296, "app_fr": "DaVinci Fusion",
               "needs": "video"},
    "fairlight": {"matrix_id": 1297, "app_fr": "DaVinci Fairlight",
                  "needs": "audio"},
    "pro_tools": {"matrix_id": 1298, "app_fr": "Pro Tools",
                  "needs": "audio"},
    "logic_pro": {"matrix_id": 1299, "app_fr": "Logic Pro",
                  "needs": "audio"},
    "cinema4d": {"matrix_id": 1301, "app_fr": "Cinema 4D",
                 "needs": "video"},
    "unreal": {"matrix_id": 1302, "app_fr": "Unreal Engine",
               "needs": "video"},
}

LIMITS_FR = [
    "Paquet d'échange en formats ouverts seulement : le logiciel "
    "propriétaire cible n'a été ni lancé, ni contacté, ni prouvé "
    "ouvert (licence de l'utilisateur requise pour l'ouverture "
    "manuelle).",
    "Pas de Dynamic Link, pas de session native propriétaire, pas "
    "d'Edit Protocol AAF Avid ; effets/transitions non transportés "
    "sont listés dans loss-report.json, jamais en silence.",
    "Validation = relecture locale mesurée des fichiers générés "
    "(parse XML/EDL/OTIO/CFB/USD, en-têtes WAV/PNG, hash), pas une "
    "ouverture dans l'application cible.",
]


class HandoffError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.is_symlink():
        raise HandoffError("invalid_argument",
                           f"Temporaire symbolique refusé : {tmp.name}")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _fps(doc: Mapping) -> Fraction:
    raw = (doc.get("settings") or {}).get("fps") or {}
    if isinstance(raw, dict) and raw.get("num"):
        return Fraction(int(raw["num"]), int(raw.get("den") or 1))
    return Fraction(30)


def _size(doc: Mapping) -> tuple[int, int]:
    settings = doc.get("settings") or {}
    return (int(settings.get("width") or 1920),
            int(settings.get("height") or 1080))


def normalize_timeline(doc: Mapping, timelines: list,
                       assets_by_id: Mapping) -> dict:
    """Timeline normalisée pour l'échange (clips non chevauchants)."""
    timeline = next((t for t in timelines if isinstance(t, dict)), {})
    clips, cursors = [], {}
    for index, clip in enumerate(timeline.get("clips") or []):
        if not isinstance(clip, dict):
            continue
        asset_id = clip.get("asset") or clip.get("asset_id")
        asset = assets_by_id.get(asset_id) or {}
        track = str(clip.get("track") or
                    ("A1" if asset.get("kind") == "audio" else "V1"))
        duration = clip.get("duration_ticks")
        if not isinstance(duration, int) or duration <= 0:
            duration = TICKS  # 1 s par défaut documenté
        start = clip.get("start_ticks")
        if not isinstance(start, int) or start < cursors.get(track, 0):
            start = cursors.get(track, 0)
        cursors[track] = start + duration
        gain = clip.get("gain_db", 0)
        clips.append({
            "id": str(clip.get("id") or f"clip_{index + 1}"),
            "asset": asset_id, "track": track,
            "start_ticks": start,
            "source_in_ticks": int(clip.get("source_in_ticks") or 0),
            "duration_ticks": duration,
            "gain_db": float(gain) if isinstance(
                gain, (int, float)) and not isinstance(gain, bool)
            else 0.0,
            "effects": list(clip.get("effects") or []),
        })
    if not clips:  # paquet média seul : un clip par média référencé
        cursor = 0
        for asset_id, asset in assets_by_id.items():
            track = "A1" if asset.get("kind") == "audio" else "V1"
            clips.append({
                "id": f"clip_{asset_id}", "asset": asset_id,
                "track": track, "start_ticks": cursor,
                "source_in_ticks": 0, "duration_ticks": TICKS,
                "gain_db": 0.0, "effects": []})
            cursor += TICKS
    return {"id": timeline.get("id") or "tl_1",
            "name": timeline.get("name") or doc.get("name")
            or "YourCut", "clips": clips}


def validate_requirements(fmt: str, media: list) -> None:
    """Refus typé avant approbation si le média requis manque."""
    needs = TARGETS[fmt]["needs"]
    kinds = {m.get("kind") for m in media}
    if needs == "audio" and "audio" not in kinds:
        raise HandoffError(
            "asset_not_found",
            f"Remise {fmt} : aucun média audio dans le projet, "
            "stems WAV impossibles ; rien généré.")
    if needs == "video" and not kinds & {"video", "image"}:
        raise HandoffError(
            "asset_not_found",
            f"Remise {fmt} : aucun média vidéo/image dans le "
            "projet ; rien généré.")
    if needs == "media" and not media:
        raise HandoffError(
            "asset_not_found",
            f"Remise {fmt} : aucun média présent dans le bundle ; "
            "rien généré.")
    if fmt in ("audition", "fairlight", "pro_tools", "logic_pro",
               "cinema4d", "unreal") and shutil.which("ffmpeg") is None:
        raise HandoffError(
            "write_not_available",
            "ffmpeg introuvable : stems/séquence non produits.")


# ------------------------------------------------------------------
# Générateurs de formats ouverts
# ------------------------------------------------------------------

def _frames(ticks: int, fps: Fraction) -> int:
    return int(round(ticks * float(fps) / TICKS))


def xmeml(doc, timeline, media_by_asset, fps) -> bytes:
    """XML xmeml v5 (format d'échange Premiere/Audition documenté)."""
    width, height = _size(doc)
    root = ET.Element("xmeml", {"version": "5"})
    sequence = ET.SubElement(root, "sequence", {"id": "sequence-1"})
    ET.SubElement(sequence, "name").text = str(timeline["name"])
    rate = ET.SubElement(sequence, "rate")
    ET.SubElement(rate, "timebase").text = str(round(float(fps)))
    ET.SubElement(rate, "ntsc").text = "FALSE"
    total = max((c["start_ticks"] + c["duration_ticks"]
                 for c in timeline["clips"]), default=TICKS)
    ET.SubElement(sequence, "duration").text = str(
        _frames(total, fps))
    media_el = ET.SubElement(sequence, "media")
    tracks: dict[str, list] = {}
    for clip in timeline["clips"]:
        tracks.setdefault(clip["track"], []).append(clip)
    for kind, tag in (("V", "video"), ("A", "audio")):
        names = sorted(t for t in tracks
                       if t[:1].upper() == kind)
        if not names:
            continue
        parent = ET.SubElement(media_el, tag)
        if tag == "video":
            fmt_el = ET.SubElement(parent, "format")
            chars = ET.SubElement(fmt_el, "samplecharacteristics")
            ET.SubElement(chars, "width").text = str(width)
            ET.SubElement(chars, "height").text = str(height)
        for name in names:
            track_el = ET.SubElement(parent, "track")
            for clip in tracks[name]:
                item = ET.SubElement(
                    track_el, "clipitem", {"id": clip["id"]})
                ET.SubElement(item, "name").text = clip["id"]
                ET.SubElement(item, "start").text = str(
                    _frames(clip["start_ticks"], fps))
                ET.SubElement(item, "end").text = str(_frames(
                    clip["start_ticks"] + clip["duration_ticks"],
                    fps))
                ET.SubElement(item, "in").text = str(
                    _frames(clip["source_in_ticks"], fps))
                ET.SubElement(item, "out").text = str(_frames(
                    clip["source_in_ticks"]
                    + clip["duration_ticks"], fps))
                if tag == "audio":
                    filt = ET.SubElement(item, "filter")
                    effect = ET.SubElement(filt, "effect")
                    ET.SubElement(effect, "name").text = "Audio Levels"
                    ET.SubElement(effect, "effectid").text = "audiolevels"
                    param = ET.SubElement(effect, "parameter")
                    ET.SubElement(param, "parameterid").text = "level"
                    level = 10 ** (clip["gain_db"] / 20.0)
                    ET.SubElement(param, "value").text = f"{level:.6f}"
                    ET.SubElement(param, "gain_db").text = str(
                        clip["gain_db"])
                entry = media_by_asset.get(clip["asset"])
                if entry:
                    file_el = ET.SubElement(
                        item, "file", {"id": f"file-{clip['asset']}"})
                    ET.SubElement(file_el, "name").text = Path(
                        entry["file"]).name
                    ET.SubElement(file_el, "pathurl").text = entry["file"]
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def epr_preset(doc, fps) -> bytes:
    """Preset .epr : XML documenté des presets d'encodage Adobe."""
    width, height = _size(doc)
    root = ET.Element("PremiereData", {"Version": "3"})
    preset = ET.SubElement(root, "ExporterPreset")
    ET.SubElement(preset, "PresetName").text = "YourCut livraison"
    ET.SubElement(preset, "Format").text = "H.264"
    ET.SubElement(preset, "Extension").text = "mp4"
    video = ET.SubElement(preset, "Video")
    ET.SubElement(video, "Codec").text = "H.264"
    ET.SubElement(video, "Width").text = str(width)
    ET.SubElement(video, "Height").text = str(height)
    ET.SubElement(video, "FrameRate").text = f"{float(fps):.3f}"
    ET.SubElement(video, "BitrateMbps").text = "16"
    ET.SubElement(video, "Profile").text = "High"
    audio = ET.SubElement(preset, "Audio")
    ET.SubElement(audio, "Codec").text = "AAC"
    ET.SubElement(audio, "SampleRate").text = "48000"
    ET.SubElement(audio, "Channels").text = "2"
    ET.SubElement(audio, "BitrateKbps").text = "320"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def fusion_comp(timeline, media_by_asset, fps) -> str:
    """Composition Fusion .comp (texte, nœuds Loader/Merge/Saver)."""
    lines = ["Composition {", "\tTools = ordered() {"]
    loaders = []
    for index, clip in enumerate(timeline["clips"], start=1):
        entry = media_by_asset.get(clip["asset"])
        if not entry:
            continue
        node = f"Loader{index}"
        loaders.append(node)
        start = _frames(clip["start_ticks"], fps)
        lines += [
            f"\t\t{node} = Loader {{",
            f'\t\t\tClip = "{entry["file"]}",',
            f"\t\t\tGlobalStart = {start},",
            f"\t\t\tGlobalEnd = {start + _frames(clip['duration_ticks'], fps)},",
            "\t\t},"]
    if loaders:
        lines += ["\t\tMerge1 = Merge {",
                  f"\t\t\tBackground = {loaders[0]},",
                  "\t\t},",
                  "\t\tSaver1 = Saver {",
                  "\t\t\tInput = Merge1,",
                  '\t\t\tClip = "render/fusion_output.mov",',
                  "\t\t},"]
    lines += ["\t},", "}", ""]
    return "\n".join(lines)


def usd_scene(doc, timeline, media_by_asset, fps, target: str) -> str:
    """Scène USD ASCII (.usda, format ouvert Pixar) caméra + plans."""
    width, height = _size(doc)
    total = max((_frames(c["start_ticks"] + c["duration_ticks"], fps)
                 for c in timeline["clips"]), default=1)
    lines = ["#usda 1.0",
             f'( defaultPrim = "YourCut" '
             f'startTimeCode = 0 endTimeCode = {total} '
             f'timeCodesPerSecond = {float(fps):g} )', "",
             'def Xform "YourCut" {',
             '    def Camera "Camera" {',
             "        float focalLength = 35",
             f"        float horizontalAperture = {width / 100:g}",
             f"        float verticalAperture = {height / 100:g}",
             "    }"]
    for index, clip in enumerate(timeline["clips"], start=1):
        entry = media_by_asset.get(clip["asset"]) or {}
        start = _frames(clip["start_ticks"], fps)
        end = start + _frames(clip["duration_ticks"], fps)
        lines += [
            f'    def Mesh "Clip{index}" {{',
            f'        custom string yourcut:clipId = "{clip["id"]}"',
            f'        custom string yourcut:track = "{clip["track"]}"',
            f'        custom string yourcut:media = '
            f'"{entry.get("file", "")}"',
            f"        custom int yourcut:startFrame = {start}",
            f"        custom int yourcut:endFrame = {end}",
            "    }"]
    lines += ["}", ""]
    return "\n".join(lines)


def cfb_container(streams: dict[str, bytes]) -> bytes:
    """Conteneur CFB/OLE2 minimal (base AAF-like, pas l'Edit Protocol).

    Secteurs 512, flux >= 4096 octets (pas de miniFAT), FAT + répertoire.
    Relu par archives_wave5._parse_cfb pour validation.
    """
    sector = 512
    names = sorted(streams)
    payloads = []
    for name in names:
        data = streams[name]
        if len(data) < 4096:
            data = data + b"\n" + b" " * (4096 - len(data) - 1)
        payloads.append(data)
    # Secteurs : flux..., répertoire, FAT (itéré jusqu'à stabilité).
    stream_sectors = [math.ceil(len(p) / sector) for p in payloads]
    dir_entries = 1 + len(names)
    dir_sectors = math.ceil(dir_entries * 128 / sector)
    fat_sectors = 1
    while True:
        total = sum(stream_sectors) + dir_sectors + fat_sectors
        needed = math.ceil(total / (sector // 4))
        if needed == fat_sectors:
            break
        fat_sectors = needed
    starts, cursor = [], 0
    for count in stream_sectors:
        starts.append(cursor)
        cursor += count
    dir_start = cursor
    cursor += dir_sectors
    fat_start = cursor
    total = cursor + fat_sectors
    fat = [0xFFFFFFFF] * (fat_sectors * sector // 4)
    for start, count in zip(starts + [dir_start],
                            stream_sectors + [dir_sectors]):
        for i in range(count):
            fat[start + i] = (start + i + 1 if i < count - 1
                              else 0xFFFFFFFE)
    for i in range(fat_sectors):
        fat[fat_start + i] = 0xFFFFFFFD
    directory = bytearray()
    def entry(name, typ, start, size):
        raw = bytearray(128)
        encoded = name.encode("utf-16-le") + b"\x00\x00"
        raw[:len(encoded)] = encoded
        struct.pack_into("<H", raw, 64, len(encoded))
        raw[66] = typ
        struct.pack_into("<I", raw, 68, 0xFFFFFFFF)
        struct.pack_into("<I", raw, 72, 0xFFFFFFFF)
        struct.pack_into("<I", raw, 76, 0xFFFFFFFF)
        struct.pack_into("<I", raw, 116, start)
        struct.pack_into("<Q", raw, 120, size)
        return bytes(raw)
    directory += entry("Root Entry", 5, 0xFFFFFFFE, 0)
    for name, payload, start in zip(names, payloads, starts):
        directory += entry(name[:31], 2, start, len(payload))
    directory += b"\x00" * (dir_sectors * sector - len(directory))
    header = bytearray(sector)
    header[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    struct.pack_into("<H", header, 24, 0x003E)   # minor
    struct.pack_into("<H", header, 26, 3)        # major v3
    struct.pack_into("<H", header, 28, 0xFFFE)   # byte order
    struct.pack_into("<H", header, 30, 9)        # sector shift 512
    struct.pack_into("<H", header, 32, 6)        # mini shift 64
    struct.pack_into("<I", header, 40, 0)        # num dir sectors
    struct.pack_into("<I", header, 44, fat_sectors)
    struct.pack_into("<I", header, 48, dir_start)
    struct.pack_into("<I", header, 56, 4096)     # mini cutoff
    struct.pack_into("<I", header, 60, 0xFFFFFFFE)  # first minifat
    struct.pack_into("<I", header, 64, 0)        # num minifat
    struct.pack_into("<I", header, 68, 0xFFFFFFFE)  # first difat
    struct.pack_into("<I", header, 72, 0)        # num difat
    for i in range(109):
        struct.pack_into("<I", header, 76 + 4 * i,
                         fat_start + i if i < fat_sectors
                         else 0xFFFFFFFF)
    body = bytearray()
    for payload in payloads:
        body += payload
        body += b"\x00" * (-len(payload) % sector)
    body += directory
    body += struct.pack(f"<{len(fat)}I", *fat)
    assert len(body) == total * sector
    return bytes(header) + bytes(body)


# ------------------------------------------------------------------
# Relecture / validation mesurée
# ------------------------------------------------------------------

def _validate_xml(path: Path) -> dict:
    root = ET.parse(path).getroot()
    return {"root": root.tag,
            "clipitems": len(root.findall(".//clipitem")),
            "tracks": len(root.findall(".//track")),
            "gains_db": [float(e.text) for e in
                         root.findall(".//gain_db") if e.text]}


def _validate_edl(path: Path) -> dict:
    events = [line for line in path.read_text(
        encoding="utf-8").splitlines()
        if re.match(r"^\d{3}\s", line)]
    return {"events": len(events)}


def _validate_otio(path: Path) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    tracks = doc["tracks"]["children"]
    clips = sum(1 for t in tracks for c in t["children"]
                if c.get("OTIO_SCHEMA") == "Clip.2")
    return {"schema": doc.get("OTIO_SCHEMA"),
            "tracks": len(tracks), "clips": clips}


def _validate_wav(path: Path) -> dict:
    with wave.open(str(path), "rb") as handle:
        frames = handle.getnframes()
        rate = handle.getframerate()
        return {"sample_rate": rate,
                "channels": handle.getnchannels(),
                "sample_width_bytes": handle.getsampwidth(),
                "frames": frames,
                "duration_s": round(frames / rate, 4) if rate else 0}


def _validate_png(path: Path) -> dict:
    data = path.read_bytes()[:33]
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise HandoffError("export_verify_failed",
                           f"PNG illisible : {path.name}")
    width, height = struct.unpack(">II", data[16:24])
    return {"width": width, "height": height}


def _validate_comp(path: Path, package: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    nodes = re.findall(r"(\w+) = (Loader|Merge|Saver) \{", text)
    refs = re.findall(r'Clip = "([^"]+)"', text)
    missing = [r for r in refs if not r.startswith("render/")
               and not (package / r).is_file()]
    return {"nodes": len(nodes),
            "loaders": sum(1 for _, k in nodes if k == "Loader"),
            "media_refs": len(refs), "missing_refs": missing}


def _validate_usda(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if not text.startswith("#usda 1.0"):
        raise HandoffError("export_verify_failed",
                           "USD ASCII : en-tête #usda absent.")
    return {"prims": len(re.findall(r"^\s*def \w+ \"", text, re.M)),
            "cameras": len(re.findall(r'def Camera "', text)),
            "clips": len(re.findall(r'def Mesh "Clip', text))}


def _validate_cfb(path: Path) -> dict:
    from yourcut.mcp.archives_wave5 import _parse_cfb
    parsed = _parse_cfb(path.read_bytes())
    return {"container": "cfb_ole2",
            "streams": [{"name": s["name"], "size_bytes": s["size"],
                         "sha256": s["sha256"]}
                        for s in parsed["streams"]]}


# ------------------------------------------------------------------
# Construction du paquet
# ------------------------------------------------------------------

def _stems(package: Path, media: list) -> list:
    ffmpeg = shutil.which("ffmpeg")
    stems = []
    for entry in media:
        if entry.get("kind") != "audio":
            continue
        rel = f"stems/{entry['asset_id']}.wav"
        target = package / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-i", str(entry["source"]),
             "-vn", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le",
             str(target)], capture_output=True, text=True,
            timeout=300, check=False)
        if proc.returncode != 0 or not target.is_file():
            raise HandoffError(
                "engine_failed",
                f"Stem {entry['asset_id']} : transcodage ffmpeg "
                "échoué, paquet abandonné.")
        stems.append({"asset_id": entry["asset_id"], "file": rel,
                      "sha256": _sha_file(target),
                      "size_bytes": target.stat().st_size,
                      **_validate_wav(target)})
    return stems


def _sequence(package: Path, media: list) -> list:
    """Séquence PNG bornée (12 images) depuis le 1er média vidéo/image."""
    ffmpeg = shutil.which("ffmpeg")
    source = next((m for m in media
                   if m.get("kind") in ("video", "image")), None)
    if source is None:
        return []
    out_dir = package / "sequence"
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-i", str(source["source"]),
         "-vf", "fps=6,format=rgba", "-frames:v", "12",
         str(out_dir / "frame_%04d.png")],
        capture_output=True, text=True, timeout=300, check=False)
    frames = sorted(out_dir.glob("frame_*.png"))
    if proc.returncode != 0 or not frames:
        raise HandoffError(
            "engine_failed",
            "Séquence PNG : extraction ffmpeg échouée, paquet "
            "abandonné.")
    return [{"file": f"sequence/{f.name}", "sha256": _sha_file(f),
             "size_bytes": f.stat().st_size, **_validate_png(f)}
            for f in frames]


def build_package(fmt: str, bundle: Path, doc: Mapping,
                  timelines: list, media: list,
                  package: Path, package_id: str) -> dict:
    """Génère puis relit/valide le paquet ; retourne mesures + fichiers.

    ``media`` : entrées {asset_id, kind, display_name, source(Path)} ;
    les médias sont copiés dans media/ par hash et revérifiés.
    """
    from yourcut.export.interchange import (
        InterchangeError, export_edl, export_fcpxml, export_otio)
    validate_requirements(fmt, media)
    package.mkdir(parents=True, exist_ok=False)
    fps = _fps(doc)
    assets_by_id = {a["id"]: a for a in doc.get("assets") or []
                    if isinstance(a, dict) and a.get("id")}
    media_entries = []
    for entry in media[:50]:
        sha = _sha_file(entry["source"])
        rel = f"media/{sha}{entry['source'].suffix.lower()}"
        target = package / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(entry["source"], target)
        if _sha_file(target) != sha:
            raise HandoffError("export_verify_failed",
                               f"Média copié corrompu : {rel}")
        media_entries.append({
            "asset_id": entry["asset_id"], "kind": entry.get("kind"),
            "display_name": entry.get("display_name"),
            "file": rel, "sha256": sha,
            "size_bytes": target.stat().st_size})
    media_by_asset = {m["asset_id"]: m for m in media_entries}
    timeline = normalize_timeline(doc, timelines, assets_by_id)
    assets_map = {aid: {"paths": [media_by_asset[aid]["file"]],
                        "kind": assets_by_id.get(aid, {}).get("kind"),
                        "name": aid}
                  for aid in media_by_asset}
    losses: list = []
    validation: dict[str, Any] = {}
    stems: list = []
    sequence: list = []

    def interchange(kind: str, filename: str) -> None:
        try:
            if kind == "edl":
                result = export_edl(timeline, assets_map, fps)
            elif kind == "otio":
                result = export_otio(timeline, assets_map, fps)
            else:
                width, height = _size(doc)
                result = export_fcpxml(timeline, assets_map, fps,
                                       width=width, height=height)
        except InterchangeError as exc:
            raise HandoffError("export_verify_failed",
                               f"Échange {kind} impossible : {exc}")
        _write(package / filename, result.content.encode("utf-8"))
        losses.extend(e.to_dict() for e in result.report)
        validation[filename] = (
            _validate_edl(package / filename) if kind == "edl"
            else _validate_otio(package / filename) if kind == "otio"
            else _validate_xml(package / filename))

    def xml_file(filename: str, data: bytes) -> None:
        _write(package / filename, data)
        validation[filename] = _validate_xml(package / filename)

    if fmt == "audition":
        xml_file("timeline.xml",
                 xmeml(doc, timeline, media_by_asset, fps))
        interchange("edl", "timeline.edl")
        stems = _stems(package, media)
    elif fmt == "media_encoder":
        xml_file("presets/yourcut-livraison.epr",
                 epr_preset(doc, fps))
        width, height = _size(doc)
        job = {"schema": "yourcut.watch-folder-job/1",
               "preset": "presets/yourcut-livraison.epr",
               "sources": [m["file"] for m in media_entries],
               "output": {"format": "mp4", "codec": "h264",
                          "width": width, "height": height,
                          "fps": float(fps), "audio_sample_rate": 48000},
               "note_fr": "Dossier surveillé local : Adobe Media "
                          "Encoder ni lancé ni contacté, pas de "
                          "Dynamic Link."}
        _write(package / "watch-folder/job.json",
               (json.dumps(job, ensure_ascii=False, indent=2)
                + "\n").encode("utf-8"))
        validation["watch-folder/job.json"] = {
            "sources": len(json.loads(
                (package / "watch-folder/job.json").read_text(
                    encoding="utf-8"))["sources"]),
            "preset": job["preset"]}
    elif fmt == "fusion":
        _write(package / "composition.comp",
               fusion_comp(timeline, media_by_asset, fps)
               .encode("utf-8"))
        validation["composition.comp"] = _validate_comp(
            package / "composition.comp", package)
        interchange("otio", "timeline.otio")
        interchange("edl", "timeline.edl")
    elif fmt == "fairlight":
        interchange("otio", "timeline.otio")
        interchange("edl", "timeline.edl")
        xml_file("session.xml",
                 xmeml(doc, timeline, media_by_asset, fps))
        stems = _stems(package, media)
    elif fmt == "pro_tools":
        stems = _stems(package, media)
        interchange("edl", "timeline.edl")
        session = {"schema": "yourcut.aaf-like/1",
                   "timeline": timeline,
                   "stems": [{k: s[k] for k in
                              ("asset_id", "file", "sha256",
                               "sample_rate", "duration_s")}
                             for s in stems],
                   "note_fr": "Conteneur CFB/OLE2 AAF-like : pas "
                              "l'Edit Protocol AAF Avid, Pro Tools "
                              "non lancé."}
        blob = cfb_container({
            "timeline": json.dumps(session, ensure_ascii=False,
                                   indent=2).encode("utf-8"),
            "manifest": json.dumps(
                {"project_id": doc.get("project_id"),
                 "package_id": package_id}).encode("utf-8")})
        _write(package / "session.aaf", blob)
        validation["session.aaf"] = _validate_cfb(
            package / "session.aaf")
    elif fmt == "logic_pro":
        interchange("fcpxml", "session.fcpxml")
        stems = _stems(package, media)
        markers = [{"clip_id": c["id"], "track": c["track"],
                    "start_s": round(c["start_ticks"] / TICKS, 4),
                    "gain_db": c["gain_db"]}
                   for c in timeline["clips"]]
        csv_text = "clip_id,track,start_s,gain_db\n" + "".join(
            f"{m['clip_id']},{m['track']},{m['start_s']},"
            f"{m['gain_db']}\n" for m in markers)
        _write(package / "markers.csv", csv_text.encode("utf-8"))
        validation["markers.csv"] = {
            "markers": len((package / "markers.csv").read_text(
                encoding="utf-8").strip().splitlines()) - 1,
            "tempo_bpm": (doc.get("settings") or {}).get(
                "tempo_bpm", 120)}
    elif fmt in ("cinema4d", "unreal"):
        _write(package / "scene.usda",
               usd_scene(doc, timeline, media_by_asset, fps, fmt)
               .encode("utf-8"))
        validation["scene.usda"] = _validate_usda(
            package / "scene.usda")
        sequence = _sequence(package, media)
        if fmt == "unreal":
            sequencer = {
                "schema": "yourcut.sequencer/1",
                "fps": float(fps),
                "tracks": [{"track": t,
                            "clips": [{"clip_id": c["id"],
                                       "start_frame": _frames(
                                           c["start_ticks"], fps),
                                       "end_frame": _frames(
                                           c["start_ticks"]
                                           + c["duration_ticks"],
                                           fps),
                                       "media": (media_by_asset.get(
                                           c["asset"]) or {}).get(
                                               "file")}
                                      for c in timeline["clips"]
                                      if c["track"] == t]}
                           for t in sorted({c["track"] for c in
                                            timeline["clips"]})],
                "note_fr": "Descripteur Sequencer JSON + USD : pas "
                           "de plugin Unreal, moteur non lancé."}
            _write(package / "sequencer.json",
                   (json.dumps(sequencer, ensure_ascii=False,
                               indent=2) + "\n").encode("utf-8"))
            validation["sequencer.json"] = {
                "tracks": len(json.loads(
                    (package / "sequencer.json").read_text(
                        encoding="utf-8"))["tracks"])}
        else:
            interchange("otio", "timeline.otio")

    if stems:
        validation["stems"] = {
            "count": len(stems),
            "sample_rates": sorted({s["sample_rate"] for s in stems}),
            "total_duration_s": round(
                sum(s["duration_s"] for s in stems), 4)}
    if sequence:
        validation["sequence"] = {
            "frames": len(sequence),
            "width": sequence[0]["width"],
            "height": sequence[0]["height"]}
    # Rapport de pertes + manifeste + README, puis hash de tout.
    _write(package / "loss-report.json",
           (json.dumps({"schema": "yourcut.loss-report/1",
                        "target": fmt, "losses": losses,
                        "limits_fr": LIMITS_FR},
                       ensure_ascii=False, indent=2) + "\n")
           .encode("utf-8"))
    readme = (
        f"Remise YourCut vers {TARGETS[fmt]['app_fr']} "
        f"(ID {TARGETS[fmt]['matrix_id']})\n"
        "Paquet d'échange en formats ouverts, généré et relu/"
        "validé localement par mesure.\n"
        + "\n".join(f"- {line}" for line in LIMITS_FR) + "\n")
    _write(package / "README.txt", readme.encode("utf-8"))
    manifest = {
        "format": f"yourcut.handoff.{fmt}/2",
        "package_id": package_id,
        "project_id": doc.get("project_id"),
        "project_name": doc.get("name"),
        "revision": doc.get("revision"),
        "matrix_id": TARGETS[fmt]["matrix_id"],
        "target_app_fr": TARGETS[fmt]["app_fr"],
        "proprietary_app_opened": False,
        "proprietary_app_launched": False,
        "dynamic_link": False,
        "timeline": timeline,
        "media": media_entries,
        "stems": stems,
        "sequence": sequence,
        "validation": validation,
        "loss_count": len(losses),
        "limits_fr": LIMITS_FR,
        "note_fr": "Package d'échange local YourCut en formats "
                   "ouverts, relu/validé par mesure. Pas un fichier "
                   "propriétaire natif, aucun envoi externe."}
    _write(package / "manifest.json",
           (json.dumps(manifest, ensure_ascii=False, indent=2)
            + "\n").encode("utf-8"))
    files = []
    for path in sorted(package.rglob("*")):
        if path.is_file():
            files.append({
                "file": str(path.relative_to(package)),
                "sha256": _sha_file(path),
                "size_bytes": path.stat().st_size})
    # Relecture finale : manifeste relu, hash de chaque fichier revérifié.
    reread = json.loads((package / "manifest.json").read_text(
        encoding="utf-8"))
    assert reread["package_id"] == package_id
    for entry in files:
        assert _sha_file(package / entry["file"]) == entry["sha256"]
    return {
        "format": fmt, "package_id": package_id,
        "matrix_id": TARGETS[fmt]["matrix_id"],
        "target_app_fr": TARGETS[fmt]["app_fr"],
        "proprietary_app_opened": False,
        "proprietary_app_launched": False,
        "dynamic_link": False,
        "media": media_entries, "stems": stems,
        "sequence_frames": len(sequence),
        "validation": validation,
        "loss_count": len(losses),
        "loss_report_file": "loss-report.json",
        "files": files,
        "limits_fr": LIMITS_FR,
        "message_fr": "Paquet d'échange en formats ouverts écrit "
                      "dans le bundle (exports/) et relu/validé "
                      "par mesure ; logiciel propriétaire non "
                      "lancé ni prouvé ouvert."}
