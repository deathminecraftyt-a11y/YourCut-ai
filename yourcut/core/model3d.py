"""Parseur modèle 3D local (MATRICE 65, lot wave2-z06).

Pur stdlib, aucun moteur externe (pas de Blender/GPL) : OBJ texte,
glTF JSON, GLB binaire (en-tête + chunk JSON, accesseurs POSITION
lus dans le chunk BIN) et STL ASCII/binaire. Bornes dures sur les
comptes, indices de faces validés, coordonnées finies exigées.
Retourne sommets + faces triangulées pour aperçu wireframe et
mesures (bbox, comptes) ; aucun matériau/texture n'est interprété.
"""
from __future__ import annotations

import json
import math
import struct

__all__ = ["Model3dError", "parse_model3d", "sniff_model3d"]

_MAX_VERTICES = 2_000_000
_MAX_FACES = 4_000_000


class Model3dError(ValueError):
    """Modèle 3D invalide ou hors bornes (message FR)."""


def _finite(values) -> bool:
    return all(isinstance(v, (int, float))
               and not isinstance(v, bool) and math.isfinite(v)
               for v in values)


def _finish(fmt, vertices, faces, extra=None):
    if not vertices:
        raise Model3dError(f"{fmt} : aucun sommet")
    if not faces:
        raise Model3dError(f"{fmt} : aucune face")
    if len(vertices) > _MAX_VERTICES or len(faces) > _MAX_FACES:
        raise Model3dError(f"{fmt} : modèle trop grand (bornes "
                           f"{_MAX_VERTICES} sommets / "
                           f"{_MAX_FACES} faces)")
    for face in faces:
        if len(face) != 3 or any(
                not isinstance(i, int) or i < 0
                or i >= len(vertices) for i in face):
            raise Model3dError(f"{fmt} : indice de face invalide")
    bbox_min = [min(v[a] for v in vertices) for a in range(3)]
    bbox_max = [max(v[a] for v in vertices) for a in range(3)]
    return {"format": fmt, "vertices": vertices, "faces": faces,
            "vertex_count": len(vertices), "face_count": len(faces),
            "bbox_min": bbox_min, "bbox_max": bbox_max,
            **(extra or {})}


def _parse_obj(text: str):
    vertices, faces, objects = [], [], 0
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "v":
            if len(parts) < 4:
                raise Model3dError("obj : ligne v incomplète")
            try:
                vertex = [float(parts[1]), float(parts[2]),
                          float(parts[3])]
            except ValueError:
                raise Model3dError("obj : coordonnée non "
                                   "numérique") from None
            if not _finite(vertex):
                raise Model3dError("obj : coordonnée non finie")
            vertices.append(vertex)
        elif parts[0] == "f":
            if len(parts) < 4:
                raise Model3dError("obj : face < 3 sommets")
            indexes = []
            for token in parts[1:]:
                raw = token.split("/")[0]
                try:
                    index = int(raw)
                except ValueError:
                    raise Model3dError("obj : indice de face non "
                                       "numérique") from None
                if index == 0:
                    raise Model3dError("obj : indice 0 interdit")
                # Indices négatifs OBJ = relatifs à la fin.
                indexes.append(index - 1 if index > 0
                               else len(vertices) + index)
            for i in range(1, len(indexes) - 1):
                faces.append([indexes[0], indexes[i],
                              indexes[i + 1]])
        elif parts[0] in ("o", "g"):
            objects += 1
    return _finish("obj", vertices, faces, {"objects": objects})


def _parse_stl(data: bytes):
    # Binaire : 80 octets d'en-tête + count + 50 octets/triangle.
    if len(data) >= 84:
        count = struct.unpack_from("<I", data, 80)[0]
        if count and 84 + 50 * count == len(data):
            vertices, faces = [], []
            for i in range(count):
                base = 84 + 50 * i + 12
                tri = []
                for j in range(3):
                    vertex = list(struct.unpack_from(
                        "<fff", data, base + 12 * j))
                    if not _finite(vertex):
                        raise Model3dError("stl : coordonnée non "
                                           "finie")
                    tri.append(len(vertices))
                    vertices.append(vertex)
                faces.append(tri)
            return _finish("stl", vertices, faces)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Model3dError("stl : ni binaire valide ni ASCII "
                           "UTF-8") from None
    vertices, faces, pending = [], [], []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 4 and parts[0] == "vertex":
            try:
                vertex = [float(parts[1]), float(parts[2]),
                          float(parts[3])]
            except ValueError:
                raise Model3dError("stl : coordonnée non "
                                   "numérique") from None
            if not _finite(vertex):
                raise Model3dError("stl : coordonnée non finie")
            pending.append(len(vertices))
            vertices.append(vertex)
            if len(pending) == 3:
                faces.append(pending)
                pending = []
    if pending:
        raise Model3dError("stl : facette incomplète")
    return _finish("stl", vertices, faces)


def _gltf_positions(doc, buffers):
    """Sommets/faces depuis les primitives POSITION + indices."""
    accessors = doc.get("accessors") or []
    views = doc.get("bufferViews") or []
    vertices, faces = [], []

    def read_accessor(index, components, fmt_char):
        if not isinstance(index, int) or not 0 <= index < len(
                accessors):
            raise Model3dError("gltf : accesseur inconnu")
        accessor = accessors[index]
        view_index = accessor.get("bufferView")
        if not isinstance(view_index, int) or not 0 <= view_index \
                < len(views):
            raise Model3dError("gltf : bufferView inconnu")
        view = views[view_index]
        buffer_index = view.get("buffer", 0)
        if not isinstance(buffer_index, int) or not 0 <= \
                buffer_index < len(buffers) \
                or buffers[buffer_index] is None:
            raise Model3dError(
                "gltf : buffer externe non embarqué (fallback "
                "local : GLB ou buffer data: requis)")
        data = buffers[buffer_index]
        count = accessor.get("count")
        if not isinstance(count, int) or count < 0 \
                or count > _MAX_VERTICES:
            raise Model3dError("gltf : count accesseur hors bornes")
        item = struct.calcsize("<" + fmt_char) * components
        stride = view.get("byteStride") or item
        offset = (view.get("byteOffset") or 0) \
            + (accessor.get("byteOffset") or 0)
        out = []
        for i in range(count):
            pos = offset + i * stride
            if pos + item > len(data):
                raise Model3dError("gltf : accesseur hors buffer")
            out.append(struct.unpack_from(
                "<" + fmt_char * components, data, pos))
        return out

    for mesh in doc.get("meshes") or []:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            base = len(vertices)
            for vertex in read_accessor(attrs["POSITION"], 3, "f"):
                if not _finite(vertex):
                    raise Model3dError("gltf : coordonnée non finie")
                vertices.append([float(v) for v in vertex])
            count = len(vertices) - base
            if "indices" in prim:
                accessor = accessors[prim["indices"]] \
                    if isinstance(prim["indices"], int) \
                    and prim["indices"] < len(accessors) else {}
                fmt_char = {5121: "B", 5123: "H",
                            5125: "I"}.get(
                                accessor.get("componentType"))
                if fmt_char is None:
                    raise Model3dError("gltf : indices type inconnu")
                flat = [v[0] for v in read_accessor(
                    prim["indices"], 1, fmt_char)]
            else:
                flat = list(range(count))
            if len(flat) % 3:
                raise Model3dError("gltf : indices non triangulés")
            for i in range(0, len(flat), 3):
                faces.append([base + flat[i], base + flat[i + 1],
                              base + flat[i + 2]])
    return vertices, faces


def _parse_gltf_doc(doc, buffers, fmt):
    if not isinstance(doc, dict) \
            or not isinstance(doc.get("asset"), dict) \
            or not str(doc["asset"].get("version", "")).startswith(
                "2"):
        raise Model3dError(f"{fmt} : asset.version 2.x requis")
    vertices, faces = _gltf_positions(doc, buffers)
    return _finish(fmt, vertices, faces,
                   {"meshes": len(doc.get("meshes") or [])})


def _parse_gltf(data: bytes):
    try:
        doc = json.loads(data.decode("utf-8").lstrip("\ufeff"))
    except (UnicodeDecodeError, ValueError):
        raise Model3dError("gltf : JSON invalide") from None
    buffers = []
    for buffer in doc.get("buffers") or []:
        uri = buffer.get("uri") or ""
        if uri.startswith("data:") and ";base64," in uri:
            import base64
            try:
                buffers.append(base64.b64decode(
                    uri.split(";base64,", 1)[1], validate=True))
            except ValueError:
                raise Model3dError("gltf : buffer base64 "
                                   "invalide") from None
        else:
            buffers.append(None)  # externe : refusé à la lecture
    return _parse_gltf_doc(doc, buffers, "gltf")


def _parse_glb(data: bytes):
    if len(data) < 20 or data[:4] != b"glTF":
        raise Model3dError("glb : magic glTF absent")
    version, length = struct.unpack_from("<II", data, 4)
    if version != 2 or length != len(data):
        raise Model3dError("glb : version 2 et longueur exacte "
                           "requis")
    offset, doc, binary = 12, None, b""
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data,
                                                   offset)
        offset += 8
        if offset + chunk_len > len(data):
            raise Model3dError("glb : chunk hors fichier")
        chunk = data[offset:offset + chunk_len]
        offset += chunk_len
        if chunk_type == b"JSON":
            try:
                doc = json.loads(chunk.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                raise Model3dError("glb : chunk JSON "
                                   "invalide") from None
        elif chunk_type == b"BIN\x00":
            binary = chunk
    if doc is None:
        raise Model3dError("glb : chunk JSON absent")
    return _parse_gltf_doc(doc, [binary], "glb")


def sniff_model3d(sample: bytes):
    """Format 3D d'après le contenu, ou None. Échantillon borné."""
    if sample.startswith(b"glTF"):
        return "glb"
    try:
        text = sample.decode("utf-8")
    except UnicodeDecodeError:
        # STL binaire possible : tranché par la validation entière.
        if len(sample) >= 84:
            return "stl"
        return None
    stripped = text.lstrip("\ufeff \t\r\n")
    if stripped.startswith("{") and '"asset"' in text \
            and '"meshes"' in text:
        return "gltf"
    if stripped.startswith("solid") and "facet" in text:
        return "stl"
    lines = [ln.split() for ln in text.splitlines() if ln.strip()]
    if any(p and p[0] == "v" and len(p) >= 4 for p in lines) \
            and any(p and p[0] == "f" and len(p) >= 4
                    for p in lines):
        return "obj"
    return None


def parse_model3d(data: bytes, fmt: str | None = None) -> dict:
    """Parse complet borné ; Model3dError si invalide."""
    fmt = fmt or sniff_model3d(data[:65536])
    if fmt == "obj":
        try:
            return _parse_obj(data.decode("utf-8"))
        except UnicodeDecodeError:
            raise Model3dError("obj : UTF-8 requis") from None
    if fmt == "gltf":
        return _parse_gltf(data)
    if fmt == "glb":
        return _parse_glb(data)
    if fmt == "stl":
        return _parse_stl(data)
    raise Model3dError("format 3D non reconnu (obj/gltf/glb/stl)")
