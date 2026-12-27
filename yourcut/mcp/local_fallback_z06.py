"""Lot wave2-z06 : fallback local réel des IDs moteur_separe
65, 76, 327, 335, 341, 421 — pur stdlib, aucun moteur externe,
aucun code GPL, aucun réseau, rien téléchargé/installé.

Chaque fonction produit un vrai fichier/mesure, avec ses limites
honnêtes : aperçu wireframe (pas un rendu Blender), conversion
WAV/BMP/PPM/PNG (pas de transcode vidéo), compositing nodal sur
canvas borné (pas Natron), profondeur heuristique luminance/
position (pas un modèle ML), personnage 2D squelette FK (pas un
rig 3D), synchronisation texte/voix par enveloppe d'énergie
(pas faster-whisper : le script exact est fourni, pas transcrit).
"""
from __future__ import annotations

import io
import math
import struct
import wave
import zlib
from pathlib import Path
from typing import Any, Mapping

__all__ = [
    "FallbackError", "png_encode", "png_decode", "bmp_decode",
    "render_wireframe", "convert_media", "composite_nodes",
    "depth_map", "animate_character", "sync_text_voice",
]

_MAX_PIXELS = 4_000_000


class FallbackError(ValueError):
    """Refus typé du fallback local (message FR)."""


# ------------------------------------------------------------------
# PNG pur stdlib (encode RGB, decode 8 bits gris/RGB/RGBA/palette)
# ------------------------------------------------------------------

def png_encode(pixels: bytes, width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + pixels[y * width * 3:
                                     (y + 1) * width * 3]
                   for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)
                              & 0xFFFFFFFF))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


def png_decode(data: bytes) -> tuple[int, int, bytearray]:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise FallbackError("png : signature absente")
    offset, idat, palette = 8, b"", b""
    width = height = depth = color = interlace = None
    while offset + 8 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, offset)
        offset += 8
        if offset + length + 4 > len(data):
            raise FallbackError("png : chunk hors fichier")
        chunk = data[offset:offset + length]
        offset += length + 4
        if kind == b"IHDR":
            (width, height, depth, color, _c, _f,
             interlace) = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
    if not width or not height or depth != 8 or interlace:
        raise FallbackError("png : seuls 8 bits non entrelacés "
                            "sont décodés par le fallback local")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
    if channels is None or width * height > _MAX_PIXELS:
        raise FallbackError("png : type couleur ou taille hors "
                            "bornes du fallback local")
    try:
        raw = zlib.decompress(idat)
    except zlib.error:
        raise FallbackError("png : IDAT illisible") from None
    stride = width * channels
    if len(raw) < height * (stride + 1):
        raise FallbackError("png : données tronquées")
    out = bytearray(width * height * 3)
    prev = bytearray(stride)
    pos = 0
    for y in range(height):
        filt = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += stride + 1
        for i in range(stride):
            left = line[i - channels] if i >= channels else 0
            up = prev[i]
            up_left = prev[i - channels] if i >= channels else 0
            if filt == 1:
                line[i] = (line[i] + left) & 0xFF
            elif filt == 2:
                line[i] = (line[i] + up) & 0xFF
            elif filt == 3:
                line[i] = (line[i] + (left + up) // 2) & 0xFF
            elif filt == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), \
                    abs(p - up_left)
                pred = left if pa <= pb and pa <= pc else \
                    up if pb <= pc else up_left
                line[i] = (line[i] + pred) & 0xFF
            elif filt != 0:
                raise FallbackError("png : filtre inconnu")
        prev = line
        for x in range(width):
            src = x * channels
            dst = (y * width + x) * 3
            if color == 2:
                out[dst:dst + 3] = line[src:src + 3]
            elif color == 6:
                alpha = line[src + 3] / 255.0
                for c in range(3):
                    out[dst + c] = int(line[src + c] * alpha)
            elif color == 3:
                idx = line[src] * 3
                if idx + 3 > len(palette):
                    raise FallbackError("png : palette incomplète")
                out[dst:dst + 3] = palette[idx:idx + 3]
            else:
                out[dst:dst + 3] = bytes([line[src]] * 3)
    return width, height, out


def bmp_decode(data: bytes) -> tuple[int, int, bytearray]:
    if len(data) < 54 or data[:2] != b"BM":
        raise FallbackError("bmp : signature absente")
    offset = struct.unpack_from("<I", data, 10)[0]
    header = struct.unpack_from("<I", data, 14)[0]
    if header < 40:
        raise FallbackError("bmp : en-tête BITMAPINFO requis")
    width, height = struct.unpack_from("<ii", data, 18)
    planes, bpp = struct.unpack_from("<HH", data, 26)
    compression = struct.unpack_from("<I", data, 30)[0]
    if planes != 1 or bpp not in (24, 32) or compression != 0 \
            or not width or not height \
            or abs(width * height) > _MAX_PIXELS:
        raise FallbackError("bmp : seuls 24/32 bits non compressés "
                            "bornés sont décodés localement")
    top_down = height < 0
    height = abs(height)
    bytes_px = bpp // 8
    row = (width * bytes_px + 3) & ~3
    out = bytearray(width * height * 3)
    for y in range(height):
        src_y = y if top_down else height - 1 - y
        base = offset + src_y * row
        if base + width * bytes_px > len(data):
            raise FallbackError("bmp : données tronquées")
        for x in range(width):
            src = base + x * bytes_px
            dst = (y * width + x) * 3
            out[dst], out[dst + 1], out[dst + 2] = \
                data[src + 2], data[src + 1], data[src]
    return width, height, out


def _ppm_decode(data: bytes) -> tuple[int, int, bytearray]:
    parts = data.split(None, 4)
    if len(parts) < 4 or parts[0] not in (b"P6", b"P3"):
        raise FallbackError("ppm : P6/P3 requis")
    width, height, maxval = int(parts[1]), int(parts[2]), \
        int(parts[3])
    if maxval != 255 or width * height > _MAX_PIXELS:
        raise FallbackError("ppm : maxval 255 et taille bornée "
                            "requis")
    if parts[0] == b"P6":
        # Le corps suit maxval + 1 blanc ; offset exact retrouvé.
        head_end = data.index(parts[3]) + len(parts[3]) + 1
        body = data[head_end:head_end + width * height * 3]
        if len(body) < width * height * 3:
            raise FallbackError("ppm : données tronquées")
        return width, height, bytearray(body)
    values = [int(v) for v in parts[4].split()] \
        if len(parts) > 4 else []
    if len(values) < width * height * 3:
        raise FallbackError("ppm : données tronquées")
    return width, height, bytearray(values[:width * height * 3])


def _image_decode(data: bytes):
    if data.startswith(b"\x89PNG"):
        return (*png_decode(data), "png")
    if data.startswith(b"BM"):
        return (*bmp_decode(data), "bmp")
    if data[:2] in (b"P6", b"P3"):
        return (*_ppm_decode(data), "ppm")
    raise FallbackError("image non décodable par le fallback "
                        "local (png/bmp/ppm seulement)")


def _mean_rgb(pixels) -> list:
    count = len(pixels) // 3
    return [round(sum(pixels[c::3]) / count, 2) for c in range(3)]


def _draw_line(pixels, width, height, x0, y0, x1, y1, color):
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    drawn = 0
    for i in range(steps + 1):
        x = round(x0 + (x1 - x0) * i / steps)
        y = round(y0 + (y1 - y0) * i / steps)
        if 0 <= x < width and 0 <= y < height:
            dst = (y * width + x) * 3
            if pixels[dst:dst + 3] != bytes(color):
                drawn += 1
            pixels[dst:dst + 3] = bytes(color)
    return drawn


# ------------------------------------------------------------------
# 65 : aperçu wireframe du modèle importé
# ------------------------------------------------------------------

def render_wireframe(model: Mapping, width: int, height: int):
    vertices, faces = model["vertices"], model["faces"]
    # Rotation isométrique fixe, projection orthographique.
    cos_y, sin_y = math.cos(0.6), math.sin(0.6)
    cos_x, sin_x = math.cos(0.45), math.sin(0.45)
    center = [(model["bbox_min"][a] + model["bbox_max"][a]) / 2
              for a in range(3)]
    span = max(model["bbox_max"][a] - model["bbox_min"][a]
               for a in range(3)) or 1.0
    projected = []
    for vertex in vertices:
        x, y, z = (vertex[a] - center[a] for a in range(3))
        x, z = x * cos_y - z * sin_y, x * sin_y + z * cos_y
        y, z = y * cos_x - z * sin_x, y * sin_x + z * cos_x
        projected.append((
            round(width / 2 + x / span * width * 0.8),
            round(height / 2 - y / span * height * 0.8)))
    pixels = bytearray([18, 16, 32] * width * height)
    drawn = 0
    edges = set()
    for face in faces:
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edges.add(tuple(sorted((face[a], face[b]))))
    for a, b in sorted(edges):
        drawn += _draw_line(pixels, width, height,
                            *projected[a], *projected[b],
                            (150, 120, 255))
    measurements = {
        "matrix_id": 65, "fallback": "local",
        "method": "parseur stdlib + aperçu wireframe "
                  "orthographique (pas un rendu Blender)",
        "format": model["format"],
        "vertices": model["vertex_count"],
        "faces": model["face_count"],
        "bbox_min": model["bbox_min"],
        "bbox_max": model["bbox_max"],
        "edges_drawn": len(edges), "drawn_pixels": drawn,
        "width": width, "height": height}
    return png_encode(bytes(pixels), width, height), measurements


# ------------------------------------------------------------------
# 76 : conversion de médias incompatibles (WAV / image)
# ------------------------------------------------------------------

def _wav_read(data: bytes):
    try:
        with wave.open(io.BytesIO(data)) as wf:
            info = {"format": "wav",
                    "sample_rate_hz": wf.getframerate(),
                    "channels": wf.getnchannels(),
                    "sample_width_bytes": wf.getsampwidth(),
                    "frames": wf.getnframes()}
            raw = wf.readframes(wf.getnframes())
    except (wave.Error, EOFError):
        raise FallbackError("wav : fichier illisible") from None
    if info["sample_width_bytes"] not in (1, 2, 4) \
            or info["channels"] not in (1, 2) \
            or info["frames"] > 48000 * 3600:
        raise FallbackError("wav : PCM 8/16/32 bits mono/stéréo "
                            "borné seulement")
    width = info["sample_width_bytes"]
    samples = []
    for i in range(0, len(raw) - width + 1, width):
        chunk = raw[i:i + width]
        if width == 1:
            samples.append((chunk[0] - 128) * 256)
        elif width == 2:
            samples.append(struct.unpack("<h", chunk)[0])
        else:
            samples.append(struct.unpack("<i", chunk)[0] >> 16)
    info["duration_s"] = round(info["frames"]
                               / info["sample_rate_hz"], 4)
    return info, samples


def _wav_write(samples, rate, channels):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"".join(
            struct.pack("<h", max(-32768, min(32767, int(s))))
            for s in samples))
    return buf.getvalue()


def convert_media(data: bytes, target: Mapping):
    """Conversion réelle bornée ; (octets, format, mesures)."""
    fmt = str(target.get("format") or "").lower()
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        if fmt not in ("", "wav"):
            raise FallbackError("media_convert : audio -> wav "
                                "seulement en fallback local")
        before, samples = _wav_read(data)
        rate = int(target.get("sample_rate_hz")
                   or before["sample_rate_hz"])
        channels = int(target.get("channels") or before["channels"])
        if not 4000 <= rate <= 192000 or channels not in (1, 2):
            raise FallbackError("media_convert : sample_rate_hz "
                                "4000..192000, channels 1|2")
        # Mono/stéréo puis rééchantillonnage linéaire.
        frames = [samples[i:i + before["channels"]]
                  for i in range(0, len(samples)
                                 - before["channels"] + 1,
                                 before["channels"])]
        mono = [sum(f) / len(f) for f in frames]
        out_frames = int(len(mono) * rate
                         / before["sample_rate_hz"])
        converted = []
        for i in range(out_frames):
            pos = i * before["sample_rate_hz"] / rate
            low = int(pos)
            high = min(low + 1, len(mono) - 1)
            value = mono[low] + (mono[high] - mono[low]) \
                * (pos - low)
            converted.extend([value] * channels)
        produced = _wav_write(converted, rate, channels)
        after, _ = _wav_read(produced)
        return produced, "wav", {
            "matrix_id": 76, "fallback": "local",
            "method": "conversion PCM stdlib (rééchantillonnage "
                      "linéaire, canaux) ; pas de transcode vidéo",
            "before": before, "after": after}
    width, height, pixels, source_fmt = _image_decode(data)
    if fmt not in ("", "png", "ppm"):
        raise FallbackError("media_convert : image -> png|ppm "
                            "seulement en fallback local")
    fmt = fmt or "png"
    before = {"format": source_fmt, "width": width,
              "height": height, "mean_rgb": _mean_rgb(pixels)}
    if fmt == "png":
        produced = png_encode(bytes(pixels), width, height)
    else:
        produced = (f"P6\n{width} {height}\n255\n".encode()
                    + bytes(pixels))
    after = {"format": fmt, "width": width, "height": height,
             "mean_rgb": _mean_rgb(pixels)}
    return produced, fmt, {
        "matrix_id": 76, "fallback": "local",
        "method": "conversion image stdlib png/bmp/ppm",
        "before": before, "after": after}


# ------------------------------------------------------------------
# 327 : compositing par nœuds (DAG évalué en pixels)
# ------------------------------------------------------------------

_NODE_KINDS = ("solid", "gradient", "invert", "brightness",
               "blend", "opacity", "output")


def _color(value, default):
    if value is None:
        return list(default)
    if not isinstance(value, (list, tuple)) or len(value) != 3 \
            or any(not isinstance(v, int) or isinstance(v, bool)
                   or not 0 <= v <= 255 for v in value):
        raise FallbackError("composite : color [r,g,b] 0..255")
    return list(value)


def composite_nodes(nodes, edges, width, height,
                    asset_pixels=None):
    from yourcut.mcp.external_engines import _dag_order
    try:
        order = _dag_order(list(nodes), list(edges))
    except ValueError as exc:
        raise FallbackError(str(exc)) from None
    by_id = {n["node_id"]: n for n in nodes}
    inputs: dict[str, list[str]] = {i: [] for i in order}
    for edge in edges:
        inputs[edge["to_node"]].append(edge["from_node"])
    buffers: dict[str, bytearray] = {}
    for node_id in order:
        node = by_id[node_id]
        kind = node.get("kind") or "output"
        if kind not in _NODE_KINDS:
            raise FallbackError(
                f"composite : kind {kind!r} hors catalogue "
                f"fallback {list(_NODE_KINDS)}")
        ins = [buffers[i] for i in inputs[node_id]]
        if kind == "solid":
            if ins:
                raise FallbackError("composite : solid sans entrée")
            color = _color(node.get("color"), (0, 0, 0))
            buffers[node_id] = bytearray(color * width * height)
        elif kind == "gradient":
            if ins:
                raise FallbackError("composite : gradient sans "
                                    "entrée")
            start = _color(node.get("color"), (0, 0, 0))
            end = _color(node.get("color2"), (255, 255, 255))
            buf = bytearray(width * height * 3)
            for x in range(width):
                ratio = x / max(width - 1, 1)
                color = [round(start[c] + (end[c] - start[c])
                               * ratio) for c in range(3)]
                for y in range(height):
                    dst = (y * width + x) * 3
                    buf[dst:dst + 3] = bytes(color)
            buffers[node_id] = buf
        elif kind == "invert":
            if len(ins) != 1:
                raise FallbackError("composite : invert 1 entrée")
            buffers[node_id] = bytearray(255 - v for v in ins[0])
        elif kind == "brightness":
            if len(ins) != 1:
                raise FallbackError("composite : brightness "
                                    "1 entrée")
            amount = node.get("amount")
            if not isinstance(amount, (int, float)) \
                    or isinstance(amount, bool) \
                    or not -1 <= amount <= 1:
                raise FallbackError("composite : amount -1..1")
            delta = round(amount * 255)
            buffers[node_id] = bytearray(
                max(0, min(255, v + delta)) for v in ins[0])
        elif kind == "opacity":
            if len(ins) != 1:
                raise FallbackError("composite : opacity 1 entrée")
            amount = node.get("amount")
            if not isinstance(amount, (int, float)) \
                    or isinstance(amount, bool) \
                    or not 0 <= amount <= 1:
                raise FallbackError("composite : amount 0..1")
            bg = _color(node.get("color"), (0, 0, 0))
            buffers[node_id] = bytearray(
                round(ins[0][i] * amount
                      + bg[i % 3] * (1 - amount))
                for i in range(len(ins[0])))
        elif kind == "blend":
            if len(ins) != 2:
                raise FallbackError("composite : blend 2 entrées")
            mode = node.get("mode") or "normal"
            if mode not in ("normal", "multiply", "screen",
                            "add"):
                raise FallbackError("composite : mode blend "
                                    "normal|multiply|screen|add")
            amount = node.get("amount", 0.5 if mode == "normal"
                              else 1.0)
            if not isinstance(amount, (int, float)) \
                    or isinstance(amount, bool) \
                    or not 0 <= amount <= 1:
                raise FallbackError("composite : amount 0..1")
            buf = bytearray(len(ins[0]))
            for i in range(len(ins[0])):
                a, b = ins[0][i], ins[1][i]
                if mode == "multiply":
                    value = a * b / 255
                elif mode == "screen":
                    value = 255 - (255 - a) * (255 - b) / 255
                elif mode == "add":
                    value = min(255, a + b)
                else:
                    value = a
                buf[i] = round(a * (1 - amount) + value * amount) \
                    if mode != "normal" else round(
                        a * (1 - amount) + b * amount)
            buffers[node_id] = buf
        else:  # output
            if len(ins) != 1:
                raise FallbackError("composite : output 1 entrée")
            buffers[node_id] = ins[0]
    sinks = [i for i in order
             if not any(e["from_node"] == i for e in edges)]
    if len(sinks) != 1:
        raise FallbackError("composite : exactement un nœud "
                            "terminal requis")
    pixels = buffers[sinks[0]]
    measurements = {
        "matrix_id": 327, "fallback": "local",
        "method": "DAG évalué en pixels pur stdlib (canvas borné, "
                  "pas un moteur nodal externe)",
        "node_order": order, "output_node": sinks[0],
        "width": width, "height": height,
        "mean_rgb": _mean_rgb(pixels)}
    return png_encode(bytes(pixels), width, height), measurements


# ------------------------------------------------------------------
# 335 : profondeur heuristique mesurée
# ------------------------------------------------------------------

def depth_map(data: bytes):
    width, height, pixels, source_fmt = _image_decode(data)
    depth = [0.0] * (width * height)
    for y in range(height):
        for x in range(width):
            src = (y * width + x) * 3
            lum = (0.2126 * pixels[src] + 0.7152 * pixels[src + 1]
                   + 0.0722 * pixels[src + 2]) / 255
            # Indices honnêtes : luminance (clair = proche) +
            # position verticale (bas = proche, sol).
            depth[y * width + x] = 0.7 * lum + 0.3 * (
                y / max(height - 1, 1))
    low, high = min(depth), max(depth)
    span = (high - low) or 1.0
    norm = [(v - low) / span for v in depth]
    out = bytearray(width * height * 3)
    for i, value in enumerate(norm):
        gray = round(value * 255)
        out[i * 3:i * 3 + 3] = bytes([gray] * 3)
    center = [norm[y * width + x]
              for y in range(height // 3, 2 * height // 3 or 1)
              for x in range(width // 3, 2 * width // 3 or 1)]
    corners = [norm[0], norm[width - 1],
               norm[(height - 1) * width],
               norm[height * width - 1]]
    measurements = {
        "matrix_id": 335, "fallback": "local",
        "method": "profondeur heuristique luminance+position "
                  "verticale, normalisée (pas un modèle ML, pas "
                  "de cohérence temporelle vidéo)",
        "source_format": source_fmt, "width": width,
        "height": height,
        "depth_min": round(min(norm), 4),
        "depth_max": round(max(norm), 4),
        "depth_mean": round(sum(norm) / len(norm), 4),
        "center_mean": round(sum(center) / len(center), 4),
        "corner_mean": round(sum(corners) / len(corners), 4)}
    return png_encode(bytes(out), width, height), measurements


# ------------------------------------------------------------------
# 341 : personnage 2D, squelette FK keyframé
# ------------------------------------------------------------------

_JOINTS = ("shoulder_r", "elbow_r", "shoulder_l", "elbow_l",
           "hip_r", "knee_r", "hip_l", "knee_l", "neck")
_DEFAULT_ANGLES = {"shoulder_r": 15, "elbow_r": 10,
                   "shoulder_l": -15, "elbow_l": -10,
                   "hip_r": 8, "knee_r": 4, "hip_l": -8,
                   "knee_l": 4, "neck": 0}


def _pose(angles):
    """Positions normalisées (x,y) par cinématique directe 2D."""
    def limb(origin, angle_deg, length):
        rad = math.radians(angle_deg)
        return (origin[0] + length * math.sin(rad),
                origin[1] + length * math.cos(rad))
    hip = (0.5, 0.55)
    neck = (hip[0] + 0.28 * math.sin(math.radians(angles["neck"])),
            hip[1] - 0.28 * math.cos(math.radians(angles["neck"])))
    head = (neck[0], neck[1] - 0.09)
    poses = {"hip": hip, "neck": neck, "head": head}
    for side in ("r", "l"):
        elbow = limb(neck, angles[f"shoulder_{side}"], 0.18)
        wrist = limb(elbow, angles[f"shoulder_{side}"]
                     + angles[f"elbow_{side}"], 0.16)
        knee = limb(hip, angles[f"hip_{side}"], 0.20)
        ankle = limb(knee, angles[f"hip_{side}"]
                     + angles[f"knee_{side}"], 0.20)
        poses[f"elbow_{side}"] = elbow
        poses[f"wrist_{side}"] = wrist
        poses[f"knee_{side}"] = knee
        poses[f"ankle_{side}"] = ankle
    return poses


def animate_character(character: Mapping, width: int, height: int):
    if not isinstance(character, Mapping):
        raise FallbackError("animation_character : character "
                            "objet requis en fallback local")
    frames = character.get("frames", 12)
    fps = character.get("fps", 12)
    keyframes = character.get("keyframes")
    if not isinstance(frames, int) or isinstance(frames, bool) \
            or not 1 <= frames <= 120 \
            or not isinstance(fps, int) or not 1 <= fps <= 60:
        raise FallbackError("animation_character : frames 1..120, "
                            "fps 1..60")
    if not isinstance(keyframes, list) or not keyframes \
            or len(keyframes) > 64:
        raise FallbackError("animation_character : keyframes "
                            "1..64 requis")
    parsed = []
    for key in keyframes:
        if not isinstance(key, Mapping) \
                or not isinstance(key.get("frame"), int) \
                or not 0 <= key["frame"] < frames \
                or not isinstance(key.get("angles"), Mapping):
            raise FallbackError("animation_character : keyframe "
                                "{frame, angles} invalide")
        angles = dict(_DEFAULT_ANGLES)
        for name, value in key["angles"].items():
            if name not in _JOINTS or not isinstance(
                    value, (int, float)) or isinstance(value, bool) \
                    or not -180 <= value <= 180:
                raise FallbackError(
                    f"animation_character : angle {name!r} hors "
                    f"catalogue/bornes -180..180")
            angles[name] = float(value)
        parsed.append((key["frame"], angles))
    parsed.sort()
    columns = math.ceil(math.sqrt(frames))
    rows = math.ceil(frames / columns)
    cell_w, cell_h = width // columns, height // rows
    if cell_w < 40 or cell_h < 40:
        raise FallbackError("animation_character : canvas trop "
                            "petit pour la planche de frames")
    pixels = bytearray([18, 16, 32] * width * height)
    poses_out, drawn = [], 0
    bones = (("hip", "neck"), ("neck", "head"),
             ("neck", "elbow_r"), ("elbow_r", "wrist_r"),
             ("neck", "elbow_l"), ("elbow_l", "wrist_l"),
             ("hip", "knee_r"), ("knee_r", "ankle_r"),
             ("hip", "knee_l"), ("knee_l", "ankle_l"))
    for frame in range(frames):
        before = max((k for k in parsed if k[0] <= frame),
                     default=parsed[0])
        after = min((k for k in parsed if k[0] >= frame),
                    default=parsed[-1])
        if after[0] == before[0]:
            angles = before[1]
        else:
            ratio = (frame - before[0]) / (after[0] - before[0])
            angles = {name: before[1][name]
                      + (after[1][name] - before[1][name]) * ratio
                      for name in _JOINTS}
        pose = _pose(angles)
        poses_out.append({
            name: [round(pose[name][0], 4), round(pose[name][1], 4)]
            for name in ("wrist_r", "wrist_l", "ankle_r",
                         "ankle_l", "head")})
        ox = (frame % columns) * cell_w
        oy = (frame // columns) * cell_h
        for a, b in bones:
            drawn += _draw_line(
                pixels, width, height,
                ox + round(pose[a][0] * cell_w),
                oy + round(pose[a][1] * cell_h),
                ox + round(pose[b][0] * cell_w),
                oy + round(pose[b][1] * cell_h), (150, 120, 255))
    measurements = {
        "matrix_id": 341, "fallback": "local",
        "method": "personnage 2D squelette FK keyframé, planche "
                  "de frames PNG (pas un rig 3D externe)",
        "frames": frames, "fps": fps,
        "duration_s": round(frames / fps, 4),
        "columns": columns, "rows": rows,
        "width": width, "height": height,
        "drawn_pixels": drawn, "poses": poses_out}
    return png_encode(bytes(pixels), width, height), measurements


# ------------------------------------------------------------------
# 421 : synchronisation texte exact / voix (enveloppe d'énergie)
# ------------------------------------------------------------------

def sync_text_voice(data: bytes, script_text: str):
    words_text = str(script_text or "").split()
    if not words_text or len(words_text) > 5000:
        raise FallbackError("text_sync_voice : script_text "
                            "1..5000 mots requis")
    info, samples = _wav_read(data)
    channels, rate = info["channels"], info["sample_rate_hz"]
    mono = [samples[i] for i in range(0, len(samples), channels)] \
        if channels == 1 else [
            (samples[i] + samples[i + 1]) / 2
            for i in range(0, len(samples) - 1, 2)]
    window = max(1, rate // 100)  # 10 ms
    energy = []
    for i in range(0, len(mono), window):
        chunk = mono[i:i + window]
        energy.append(math.sqrt(
            sum(v * v for v in chunk) / max(len(chunk), 1)))
    peak = max(energy) if energy else 0
    if peak <= 0:
        raise FallbackError("text_sync_voice : audio silencieux, "
                            "aucune synchronisation possible")
    threshold = peak * 0.15
    segments, start = [], None
    for i, value in enumerate(energy):
        if value >= threshold and start is None:
            start = i
        elif value < threshold and start is not None:
            if i - start >= 3:  # >= 30 ms de voix
                segments.append([start, i])
            start = None
    if start is not None and len(energy) - start >= 3:
        segments.append([start, len(energy)])
    # Fusionner les segments séparés par < 150 ms (même mot).
    merged = []
    for seg in segments:
        if merged and seg[0] - merged[-1][1] < 15:
            merged[-1][1] = seg[1]
        else:
            merged.append(list(seg))
    if not merged:
        raise FallbackError("text_sync_voice : aucun segment "
                            "vocal mesuré")
    # Répartir les mots sur les segments mesurés, proportionnel
    # au nombre de caractères ; si segments == mots, 1 mot/segment.
    spans = []
    if len(merged) == len(words_text):
        spans = [(seg[0] * 10, seg[1] * 10) for seg in merged]
    else:
        total_chars = sum(len(w) for w in words_text)
        voiced = [(seg[0] * 10, seg[1] * 10) for seg in merged]
        total_ms = sum(b - a for a, b in voiced)
        cursor = 0.0
        for word in words_text:
            share = total_ms * len(word) / total_chars
            start_ms = _voiced_at(voiced, cursor)
            cursor += share
            end_ms = _voiced_at(voiced, cursor)
            spans.append((round(start_ms), max(round(end_ms),
                                               round(start_ms) + 1)))
    words = [{"word": word, "start_ms": int(a), "end_ms": int(b)}
             for word, (a, b) in zip(words_text, spans)]

    def stamp(ms):
        return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                f"{ms // 1000 % 60:02d},{ms % 1000:03d}")
    srt = "\n\n".join(
        f"{i + 1}\n{stamp(w['start_ms'])} --> "
        f"{stamp(w['end_ms'])}\n{w['word']}"
        for i, w in enumerate(words)) + "\n"
    measurements = {
        "matrix_id": 421, "fallback": "local",
        "method": "alignement script exact sur enveloppe "
                  "d'énergie WAV 10 ms (pas faster-whisper, "
                  "aucune transcription)",
        "sample_rate_hz": rate, "duration_s": info["duration_s"],
        "voiced_segments": len(merged), "word_count": len(words),
        "peak_rms": round(peak, 1)}
    return words, srt, measurements


def _voiced_at(voiced, offset_ms):
    remaining = offset_ms
    for start, end in voiced:
        if remaining <= end - start:
            return start + remaining
        remaining -= end - start
    return voiced[-1][1]
