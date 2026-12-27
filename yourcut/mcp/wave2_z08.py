"""Lot wave2-z08 (2026-12-27) — fallback local honnête.

IDs MATRICE 1145 (DCP), 1146 (IMF), 1291 (Photoshop/PSD),
1300 (Blender) : aucun nouvel outil MCP, branchement sur
``yourcut.export_interchange`` (format=dcp_local / imf_local /
blender_local) et ``yourcut.asset_import`` (bridge=photoshop).

Ce qui est réel : structure de package locale (ASSETMAP /
VOLINDEX / CPL / PKL en XML parsable, hash SHA-1 base64 et
tailles recalculés et revérifiés après écriture, essence copiée
par hash), métadonnées de calques PSD parsées localement
(nom, bornes, opacité, visibilité, mode de fusion), scène 3D
locale exportée en OBJ/MTL/JSON + aperçu PNG du rasterizer
logiciel existant.

Ce qui n'est PAS prétendu : conformité cinéma DCI/IMF (essence
au codec d'origine, pas de JPEG2000-XYZ, pas de MXF cinéma,
pas de KDM, pas de signature, aucun validateur DCI/IMF
exécuté), Photoshop lancé ou décodage smart objects / texte /
effets PSD, fichier .blend ou Blender lancé. Code propre
YourCut, clean-room, stdlib seule.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import struct
import uuid
import xml.etree.ElementTree as ET
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

__all__ = ["parse_psd_layers", "build_cinema_local_package",
           "build_blender_local_package", "CINEMA_LIMITES"]

CINEMA_LIMITES = {
    "dcp_local": [
        "Structure DCP locale seulement : essence au codec "
        "d'origine, pas de JPEG2000-XYZ ni de MXF cinéma.",
        "Pas de KDM, pas de chiffrement, pas de signature.",
        "Aucun validateur DCI exécuté : package NON conforme "
        "cinéma, ne pas livrer en salle.",
    ],
    "imf_local": [
        "Structure IMF locale seulement : pas d'Application "
        "App#2e/App#5, essence au codec d'origine, pas de "
        "JPEG2000 ni de MXF IMF.",
        "Pas de Supplemental/OV validé, pas de signature.",
        "Aucun validateur IMF exécuté : package NON conforme "
        "IMF, ne pas livrer comme IMF.",
    ],
}

_NS = "urn:yourcut:fallback-local:non-conforme"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha1_b64(path: Path) -> str:
    digest = hashlib.sha1()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return base64.b64encode(digest.digest()).decode("ascii")


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False,
                              indent=1, sort_keys=True) + "\n",
                   encoding="utf-8")
    os.replace(tmp, path)


def _el(parent, tag, text=None):
    child = ET.SubElement(parent, f"{{{_NS}}}{tag}")
    if text is not None:
        child.text = str(text)
    return child


def _write_xml(path: Path, root) -> None:
    ET.indent(root, space="  ")
    body = ET.tostring(root, encoding="unicode",
                       xml_declaration=False)
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<!-- Fallback local YourCut NON CONFORME : "
        f"namespace {_NS}, pas un schéma SMPTE/DCI. -->\n"
        + body + "\n", encoding="utf-8")


def _srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ---------------------------------------------------------------------------
# 1145 / 1146 : package DCP / IMF local (structure + hash/XML)
# ---------------------------------------------------------------------------

def build_cinema_local_package(bundle: Path, doc: dict, fmt: str,
                               package_id: str,
                               media: list[dict],
                               duration_s: float,
                               fps: float) -> dict:
    """Écrit le package local et le revalide (XML + hash)."""
    matrice_id = 1145 if fmt == "dcp_local" else 1146
    label = "DCP" if fmt == "dcp_local" else "IMF"
    package = Path(bundle) / "exports" / package_id
    (package / "essence").mkdir(parents=True, exist_ok=False)
    frames = max(1, round(duration_s * fps))
    edit_rate = f"{fps:g} 1" if float(fps).is_integer() \
        else f"{round(fps * 1001)} 1001"

    essence = []
    for entry in media:
        source = Path(entry["source"])
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_",
                         str(entry["asset_id"]))[:80] or "asset"
        target = package / "essence" / (
            f"{safe_id}{source.suffix.lower()}")
        shutil.copyfile(source, target)
        if _sha256_file(target) != _sha256_file(source):
            raise ValueError(
                f"Copie d'essence {entry['asset_id']} : hash "
                "différent de la source, package abandonné.")
        essence.append({
            "asset_id": entry["asset_id"],
            "kind": entry.get("kind"),
            "uuid": str(uuid.uuid4()),
            "file": f"essence/{target.name}",
            "path": target,
            "size_bytes": target.stat().st_size,
            "sha256": _sha256_file(target),
            "sha1_b64": _sha1_b64(target),
        })

    subtitle = None
    cues = []
    for track in doc.get("captions") or []:
        if isinstance(track, dict):
            cues.extend(c for c in track.get("cues") or []
                        if isinstance(c, dict) and c.get("text"))
    if cues:
        from yourcut.core.read_tools import TICKS_PER_SECOND
        lines = []
        for index, cue in enumerate(cues, start=1):
            start = (cue.get("start_ticks") or 0) \
                / TICKS_PER_SECOND
            end = (cue.get("end_ticks") or 0) / TICKS_PER_SECOND
            lines.append(f"{index}\n{_srt_time(start)} --> "
                         f"{_srt_time(max(end, start))}\n"
                         f"{cue['text']}\n")
        path = package / "subtitles.srt"
        path.write_text("\n".join(lines), encoding="utf-8")
        subtitle = {"uuid": str(uuid.uuid4()),
                    "file": "subtitles.srt", "path": path,
                    "size_bytes": path.stat().st_size,
                    "sha256": _sha256_file(path),
                    "sha1_b64": _sha1_b64(path),
                    "cues": len(cues)}

    cpl_uuid, pkl_uuid = str(uuid.uuid4()), str(uuid.uuid4())
    cpl_name = f"CPL_{cpl_uuid}.xml"
    pkl_name = f"PKL_{pkl_uuid}.xml"

    # CPL locale : bobine unique, actifs référencés par UUID.
    cpl = ET.Element(f"{{{_NS}}}CompositionPlaylist")
    _el(cpl, "Id", f"urn:uuid:{cpl_uuid}")
    _el(cpl, "AnnotationText",
        f"{doc.get('name') or package_id} — FALLBACK LOCAL "
        f"{label} NON CONFORME (YourCut)")
    _el(cpl, "Creator", "YourCut fallback local wave2-z08")
    _el(cpl, "IssueDate", _now_iso())
    _el(cpl, "ConformiteCinema", "false")
    if fmt == "imf_local":
        _el(cpl, "ApplicationIdentification",
            "aucune — fallback local, pas App#2e ni App#5")
    reel_list = _el(cpl, "ReelList")
    reel = _el(reel_list, "Reel")
    _el(reel, "Id", f"urn:uuid:{uuid.uuid4()}")
    asset_list = _el(reel, "AssetList")
    for entry in essence:
        tag = {"video": "MainPicture", "image": "MainPicture",
               "audio": "MainSound"}.get(entry["kind"],
                                         "MainPicture")
        node = _el(asset_list, tag)
        _el(node, "Id", f"urn:uuid:{entry['uuid']}")
        _el(node, "AnnotationText",
            f"{entry['asset_id']} essence codec d'origine "
            "(pas JPEG2000-XYZ)")
        _el(node, "EditRate", edit_rate)
        _el(node, "IntrinsicDuration", frames)
        _el(node, "EntryPoint", 0)
        _el(node, "Duration", frames)
        _el(node, "Hash", entry["sha1_b64"])
    if subtitle:
        node = _el(asset_list, "MainSubtitle")
        _el(node, "Id", f"urn:uuid:{subtitle['uuid']}")
        _el(node, "EditRate", edit_rate)
        _el(node, "IntrinsicDuration", frames)
        _el(node, "EntryPoint", 0)
        _el(node, "Duration", frames)
        _el(node, "Hash", subtitle["sha1_b64"])
    _write_xml(package / cpl_name, cpl)

    # PKL locale : hash SHA-1 base64 + taille de chaque actif.
    pkl_assets = [(cpl_uuid, cpl_name, package / cpl_name,
                   "text/xml")]
    pkl_assets += [(e["uuid"], e["file"], e["path"],
                    "application/octet-stream") for e in essence]
    if subtitle:
        pkl_assets.append((subtitle["uuid"], subtitle["file"],
                           subtitle["path"],
                           "application/x-subrip"))
    pkl = ET.Element(f"{{{_NS}}}PackingList")
    _el(pkl, "Id", f"urn:uuid:{pkl_uuid}")
    _el(pkl, "AnnotationText",
        f"Fallback local {label} NON CONFORME")
    _el(pkl, "Creator", "YourCut fallback local wave2-z08")
    _el(pkl, "IssueDate", _now_iso())
    asset_list = _el(pkl, "AssetList")
    for asset_uuid, filename, path, mime in pkl_assets:
        node = _el(asset_list, "Asset")
        _el(node, "Id", f"urn:uuid:{asset_uuid}")
        _el(node, "Hash", _sha1_b64(path))
        _el(node, "Size", path.stat().st_size)
        _el(node, "Type", mime)
        _el(node, "OriginalFileName", filename)
    _write_xml(package / pkl_name, pkl)

    volindex = ET.Element(f"{{{_NS}}}VolumeIndex")
    _el(volindex, "Index", 1)
    _write_xml(package / "VOLINDEX.xml", volindex)

    (package / "README.txt").write_text(
        f"Package {label} LOCAL YourCut — NON CONFORME.\n"
        + "\n".join("- " + limite
                    for limite in CINEMA_LIMITES[fmt])
        + "\nEssence au codec d'origine dans essence/ ; "
          "CPL/PKL/ASSETMAP décrivent la structure et les "
          "hash, ils ne rendent pas le package livrable "
          "en cinéma.\n", encoding="utf-8")

    manifest = {
        "format": f"yourcut.{fmt}/1", "matrice_id": matrice_id,
        "package_id": package_id,
        "project_id": doc.get("project_id"),
        "project_name": doc.get("name"),
        "revision": doc.get("revision"),
        "duration_s": duration_s, "fps": fps,
        "frames": frames, "conforme_cinema": False,
        "limites_fr": CINEMA_LIMITES[fmt],
        "essence": [{k: e[k] for k in
                     ("asset_id", "kind", "uuid", "file",
                      "size_bytes", "sha256", "sha1_b64")}
                    for e in essence],
        "subtitles": ({k: subtitle[k] for k in
                       ("uuid", "file", "size_bytes", "sha256",
                        "sha1_b64", "cues")}
                      if subtitle else None),
        "cpl": cpl_name, "pkl": pkl_name,
        "created_at": _now_iso(),
    }
    _atomic_write_json(package / "manifest.json", manifest)

    # ASSETMAP locale : tous les fichiers sauf elle-même.
    assetmap = ET.Element(f"{{{_NS}}}AssetMap")
    _el(assetmap, "Id", f"urn:uuid:{uuid.uuid4()}")
    _el(assetmap, "Creator", "YourCut fallback local wave2-z08")
    _el(assetmap, "VolumeCount", 1)
    _el(assetmap, "IssueDate", _now_iso())
    asset_list = _el(assetmap, "AssetList")
    mapped = []
    for path in sorted(p for p in package.rglob("*")
                       if p.is_file()):
        relative = path.relative_to(package).as_posix()
        node = _el(asset_list, "Asset")
        _el(node, "Id", f"urn:uuid:{uuid.uuid4()}")
        chunk_list = _el(node, "ChunkList")
        chunk = _el(chunk_list, "Chunk")
        _el(chunk, "Path", relative)
        _el(chunk, "VolumeIndex", 1)
        _el(chunk, "Offset", 0)
        _el(chunk, "Length", path.stat().st_size)
        mapped.append(relative)
    _write_xml(package / "ASSETMAP.xml", assetmap)

    validation = _validate_cinema_package(package, pkl_name)
    files = [{"file": p.relative_to(package).as_posix(),
              "sha256": _sha256_file(p),
              "size_bytes": p.stat().st_size}
             for p in sorted(package.rglob("*")) if p.is_file()]
    return {
        "format": fmt, "matrice_id": matrice_id,
        "package_id": package_id, "conforme_cinema": False,
        "limites_fr": CINEMA_LIMITES[fmt],
        "validation": validation, "files": files,
        "essence": manifest["essence"],
        "subtitles_cues": subtitle["cues"] if subtitle else 0,
        "duration_s": duration_s, "fps": fps, "frames": frames,
        "message_fr": (
            f"Structure {label} locale écrite dans le bundle "
            "(exports/) et revalidée par XML + hash ; essence "
            "au codec d'origine, NON conforme cinéma, aucun "
            "envoi externe."),
    }


def _validate_cinema_package(package: Path, pkl_name: str) -> dict:
    """Reparse le XML et recalcule chaque hash du PKL."""
    xml_files = sorted(package.glob("*.xml"))
    for xml in xml_files:
        ET.parse(xml)  # lève si XML mal formé
    pkl = ET.parse(package / pkl_name).getroot()
    checked = 0
    for asset in pkl.iter(f"{{{_NS}}}Asset"):
        fields = {c.tag.split("}")[-1]: c.text for c in asset}
        target = package / fields["OriginalFileName"]
        if not target.is_file() \
                or _sha1_b64(target) != fields["Hash"] \
                or target.stat().st_size != int(fields["Size"]):
            raise ValueError(
                f"Validation locale échouée pour "
                f"{fields['OriginalFileName']} : hash/taille "
                "PKL incohérents, package non promu.")
        checked += 1
    assetmap = ET.parse(package / "ASSETMAP.xml").getroot()
    for chunk in assetmap.iter(f"{{{_NS}}}Chunk"):
        fields = {c.tag.split("}")[-1]: c.text for c in chunk}
        if not (package / fields["Path"]).is_file():
            raise ValueError(
                f"ASSETMAP référence un fichier absent : "
                f"{fields['Path']}.")
    all_files = [p for p in package.rglob("*") if p.is_file()]
    return {"xml_ok": True, "xml_files": len(xml_files),
            "hashes_ok": True, "pkl_assets_checked": checked,
            "files": len(all_files),
            "total_bytes": sum(p.stat().st_size
                               for p in all_files)}


# ---------------------------------------------------------------------------
# 1291 : pont PSD local (métadonnées de calques)
# ---------------------------------------------------------------------------

def parse_psd_layers(data: bytes) -> dict:
    """Parse en-tête + enregistrements de calques d'un PSD.

    Clean-room depuis la structure publique du format : seuls
    nom, bornes, canaux, blend, opacité et visibilité sont
    lus ; les données pixel des calques, smart objects, texte
    et effets ne sont pas décodés.
    """
    def need(offset, size, what):
        if offset < 0 or offset + size > len(data):
            raise ValueError(
                f"PSD tronqué : {what} hors fichier.")

    need(0, 26, "en-tête")
    if data[:4] != b"8BPS" or data[4:6] != b"\x00\x01":
        raise ValueError("Pas un PSD version 1 (8BPS).")
    channels, height, width, depth, mode = struct.unpack(
        ">HIIHH", data[12:26])
    if not (1 <= channels <= 56 and 1 <= width <= 30000
            and 1 <= height <= 30000
            and depth in (1, 8, 16, 32)):
        raise ValueError("En-tête PSD hors bornes.")
    offset = 26
    for what in ("données couleur", "ressources image"):
        need(offset, 4, what)
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4 + length
        need(offset, 0, what)
    need(offset, 4, "section calques")
    section_len = struct.unpack(">I", data[offset:offset + 4])[0]
    offset += 4
    section_end = min(len(data), offset + section_len)
    layers = []
    if section_len >= 6:
        need(offset, 4, "infos calques")
        info_len = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4
        info_end = min(section_end, offset + info_len)
        if info_len >= 2:
            need(offset, 2, "nombre de calques")
            count = abs(struct.unpack(
                ">h", data[offset:offset + 2])[0])
            offset += 2
            if count > 512:
                raise ValueError("PSD : plus de 512 calques, "
                                 "refusé par borne locale.")
            for _ in range(count):
                need(offset, 16, "bornes calque")
                top, left, bottom, right = struct.unpack(
                    ">iiii", data[offset:offset + 16])
                offset += 16
                need(offset, 2, "canaux calque")
                n_channels = struct.unpack(
                    ">H", data[offset:offset + 2])[0]
                offset += 2
                channel_ids = []
                for _c in range(n_channels):
                    need(offset, 6, "info canal")
                    cid, _clen = struct.unpack(
                        ">hI", data[offset:offset + 6])
                    channel_ids.append(cid)
                    offset += 6
                need(offset, 12, "blend calque")
                if data[offset:offset + 4] != b"8BIM":
                    raise ValueError(
                        "PSD : signature blend 8BIM absente.")
                blend = data[offset + 4:offset + 8].decode(
                    "latin-1")
                opacity = data[offset + 8]
                flags = data[offset + 10]
                offset += 12
                need(offset, 4, "extra calque")
                extra_len = struct.unpack(
                    ">I", data[offset:offset + 4])[0]
                offset += 4
                extra_end = offset + extra_len
                if extra_end > info_end:
                    raise ValueError("PSD : extra calque tronqué.")
                name = ""
                cursor = offset
                for _skip in range(2):  # masque, blending ranges
                    need(cursor, 4, "extra calque")
                    skip = struct.unpack(
                        ">I", data[cursor:cursor + 4])[0]
                    cursor += 4 + skip
                if cursor < extra_end:
                    need(cursor, 1, "nom calque")
                    name_len = data[cursor]
                    raw = data[cursor + 1:
                               cursor + 1 + name_len]
                    name = raw.decode("utf-8", "replace")
                offset = extra_end
                layers.append({
                    "name": name,
                    "bounds": {"top": top, "left": left,
                               "bottom": bottom, "right": right},
                    "width": max(0, right - left),
                    "height": max(0, bottom - top),
                    "channels": channel_ids,
                    "blend_mode": blend,
                    "opacity": opacity,
                    "visible": not (flags & 0x02),
                })
    return {"width": width, "height": height,
            "channels": channels, "depth": depth,
            "color_mode": mode, "layers": layers}


# ---------------------------------------------------------------------------
# 1300 : scène 3D locale sans Blender (OBJ/MTL/JSON + PNG)
# ---------------------------------------------------------------------------

def _png_bytes(pixels: bytes, width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + pixels[y * width * 3:
                                     (y + 1) * width * 3]
                   for y in range(height))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(
                    ">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width,
                                         height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def _rotate(point, rotation_deg):
    x, y, z = point
    for axis, angle in zip("xyz", rotation_deg):
        rad = math.radians(angle)
        cos, sin = math.cos(rad), math.sin(rad)
        if axis == "x":
            y, z = y * cos - z * sin, y * sin + z * cos
        elif axis == "y":
            x, z = x * cos + z * sin, -x * sin + z * cos
        else:
            x, y = x * cos - y * sin, x * sin + y * cos
    return x, y, z


_CUBE = [(-0.5, -0.5, -0.5), (0.5, -0.5, -0.5),
         (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
         (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5),
         (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)]
_FACES = [(1, 2, 3, 4), (5, 8, 7, 6), (1, 5, 6, 2),
          (2, 6, 7, 3), (3, 7, 8, 4), (4, 8, 5, 1)]


def build_blender_local_package(bundle: Path, doc: dict,
                                scene: dict,
                                package_id: str) -> dict:
    """Exporte la scène locale en OBJ/MTL/JSON + aperçu PNG.

    Aucun .blend n'est écrit et Blender n'est pas lancé :
    OBJ/MTL sont importables par Blender, la scène reste
    celle du rasterizer logiciel YourCut (cubes transformés).
    """
    from yourcut.mcp.scene3d_tools import render_scene

    package = Path(bundle) / "exports" / package_id
    package.mkdir(parents=True, exist_ok=False)
    objects = scene.get("objects") or {}
    if not objects:
        objects = {"cube1": {
            "position": {"x": 0, "y": 0, "z": 0},
            "rotation_deg": {"x": 0, "y": 0, "z": 0},
            "scale": {"x": 1, "y": 1, "z": 1},
            "material": {"color": "#cc3333", "metallic": 0,
                         "roughness": 0.6, "opacity": 1}}}
        scene = {**scene, "objects": objects}
    obj_lines = ["# Scène 3D locale YourCut (wave2-z08) — "
                 "OBJ importable, pas un fichier Blender",
                 "mtllib scene.mtl"]
    mtl_lines = ["# Matériaux scène locale YourCut"]
    offset = 0
    for raw_object_id in sorted(objects):
        object_id = re.sub(r"[^A-Za-z0-9_.-]", "_",
                           str(raw_object_id))[:80] or "objet"
        obj = objects[raw_object_id] or {}
        pos = obj.get("position") or {}
        rot = obj.get("rotation_deg") or {}
        scale = obj.get("scale") or {}
        material = obj.get("material") or {}
        color = str(material.get("color") or "#cc3333")
        obj_lines.append(f"o {object_id}")
        obj_lines.append(f"usemtl mat_{object_id}")
        for vertex in _CUBE:
            scaled = tuple(
                vertex[i] * float(scale.get(axis, 1) or 1)
                for i, axis in enumerate("xyz"))
            rotated = _rotate(
                scaled,
                [float(rot.get(axis, 0) or 0) for axis in "xyz"])
            world = tuple(
                rotated[i] + float(pos.get(axis, 0) or 0)
                for i, axis in enumerate("xyz"))
            obj_lines.append(
                "v " + " ".join(f"{v:.6f}" for v in world))
        for face in _FACES:
            obj_lines.append(
                "f " + " ".join(str(offset + i) for i in face))
        offset += len(_CUBE)
        try:
            rgb = [int(color[i:i + 2], 16) / 255
                   for i in (1, 3, 5)]
        except (ValueError, IndexError):
            rgb = [0.8, 0.2, 0.2]
        roughness = float(material.get("roughness", 0.6) or 0.6)
        mtl_lines += [
            f"newmtl mat_{object_id}",
            f"# couleur {color}",
            "Kd " + " ".join(f"{v:.4f}" for v in rgb),
            f"Ns {max(1.0, (1 - roughness) * 200):.1f}",
            f"d {float(material.get('opacity', 1) or 1):.3f}",
            ""]
    (package / "scene.obj").write_text(
        "\n".join(obj_lines) + "\n", encoding="utf-8")
    (package / "scene.mtl").write_text(
        "\n".join(mtl_lines) + "\n", encoding="utf-8")
    _atomic_write_json(package / "scene.json", {
        "format": "yourcut.scene3d-local/1", "matrice_id": 1300,
        "package_id": package_id,
        "project_id": doc.get("project_id"),
        "blender_lance": False, "fichier_blend": False,
        "scene": scene, "created_at": _now_iso(),
        "note_fr": "Scène locale YourCut exportée en "
                   "OBJ/MTL/JSON importables ; Blender n'a "
                   "pas été lancé, aucun .blend écrit."})
    pixels, stats = render_scene(scene, 320, 180, 0)
    png = _png_bytes(pixels, 320, 180)
    (package / "preview.png").write_bytes(png)
    (package / "README.txt").write_text(
        "Scène 3D locale YourCut — Blender NON lancé.\n"
        "Importer scene.obj (+ scene.mtl) dans Blender ou "
        "tout outil OBJ ; scene.json garde l'état YourCut "
        "(objets, lumières, caméras, animations) et "
        "preview.png est le rendu du rasterizer logiciel "
        "local. Aucun fichier .blend n'est produit.\n",
        encoding="utf-8")
    files = [{"file": p.relative_to(package).as_posix(),
              "sha256": _sha256_file(p),
              "size_bytes": p.stat().st_size}
             for p in sorted(package.rglob("*")) if p.is_file()]
    return {
        "format": "blender_local", "matrice_id": 1300,
        "package_id": package_id, "blender_lance": False,
        "fichier_blend": False, "objects": sorted(objects),
        "vertices": offset,
        "faces": len(objects) * len(_FACES),
        "preview_sha256": hashlib.sha256(png).hexdigest(),
        "preview_size_bytes": len(png),
        "preview_non_background_ratio":
            stats.get("non_background_ratio"),
        "files": files,
        "limites_fr": [
            "Blender non lancé, aucun fichier .blend : "
            "OBJ/MTL/JSON importables seulement.",
            "Géométrie locale = cubes transformés du "
            "rasterizer logiciel, pas de mesh Blender, "
            "sculpt, rig ni Cycles."],
        "message_fr": (
            "Scène 3D locale écrite dans le bundle (exports/) : "
            "OBJ/MTL/JSON + aperçu PNG mesuré ; Blender ni "
            "lancé ni prétendu, aucun envoi externe."),
    }
