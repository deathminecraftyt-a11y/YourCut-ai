#!/usr/bin/env python3
"""Marge transparente de 10 % autour d'une icône macOS, sans dépendance.

La grille d'icônes macOS laisse ~10 % de marge de chaque côté (artwork
~80 % du canevas, ex. 824/1024) : un PNG plein cadre paraît énorme dans le
Dock à côté des autres apps. ``build-dmg.sh`` passe chaque PNG de
l'iconset par ce script avant ``iconutil``.

Bibliothèque standard uniquement (le runner macOS ne garantit pas Pillow) :
décode un PNG 8 bits (gris, gris+alpha, RGB, RGBA, palette), réduit
l'artwork à ``1 - 2*marge`` en bilinéaire prémultiplié (pas de halo noir
sur les bords alpha), le centre sur un canevas transparent de même taille
et ré-encode en RGBA.

Usage : pad_icon.py SRC.png DST.png [--margin 0.10]
"""

import struct
import sys
import zlib
from pathlib import Path

_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def decode_png(data):
    """PNG 8 bits non entrelacé -> (largeur, hauteur, bytearray RGBA)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("pas un PNG")
    pos, idat, palette, trns = 8, b"", None, None
    width = height = depth = ctype = interlace = None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, ctype, _, _, interlace = struct.unpack(
                ">IIBBBBB", chunk)
        elif kind == b"PLTE":
            palette = chunk
        elif kind == b"tRNS":
            trns = chunk
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
    if depth != 8 or interlace != 0 or ctype not in _CHANNELS:
        raise ValueError(f"PNG non supporté: depth={depth} type={ctype} "
                         f"interlace={interlace}")
    channels = _CHANNELS[ctype]
    raw = zlib.decompress(idat)
    stride = width * channels
    rows, prev, offset = [], bytearray(stride), 0
    for _ in range(height):
        filt, line = raw[offset], bytearray(raw[offset + 1:offset + 1 + stride])
        offset += 1 + stride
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
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                pred = left if pa <= pb and pa <= pc else up if pb <= pc else up_left
                line[i] = (line[i] + pred) & 0xFF
            elif filt != 0:
                raise ValueError(f"filtre PNG inconnu: {filt}")
        rows.append(line)
        prev = line
    rgba = bytearray(width * height * 4)
    for y, line in enumerate(rows):
        for x in range(width):
            src, dst = x * channels, (y * width + x) * 4
            if ctype == 6:
                rgba[dst:dst + 4] = line[src:src + 4]
            elif ctype == 2:
                rgba[dst:dst + 3] = line[src:src + 3]
                rgba[dst + 3] = 255
            elif ctype == 4:
                rgba[dst:dst + 3] = bytes([line[src]]) * 3
                rgba[dst + 3] = line[src + 1]
            elif ctype == 0:
                rgba[dst:dst + 3] = bytes([line[src]]) * 3
                rgba[dst + 3] = 255
            else:  # palette
                idx = line[src]
                rgba[dst:dst + 3] = palette[idx * 3:idx * 3 + 3]
                rgba[dst + 3] = trns[idx] if trns and idx < len(trns) else 255
    return width, height, rgba


def encode_png(width, height, rgba):
    """RGBA -> PNG (filtre 0, zlib)."""
    raw = b"".join(b"\x00" + bytes(rgba[y * width * 4:(y + 1) * width * 4])
                   for y in range(height))

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def pad(width, height, rgba, margin=0.10):
    """Artwork réduit à (1-2*marge), centré, marge transparente autour."""
    if width != height:
        raise ValueError(f"icône non carrée: {width}x{height}")
    inner = max(1, round(width * (1 - 2 * margin)))
    offset = (width - inner) // 2
    out = bytearray(width * height * 4)  # transparent
    scale = width / inner
    for y in range(inner):
        sy = min(max((y + 0.5) * scale - 0.5, 0.0), height - 1)
        y0, fy = int(sy), sy - int(sy)
        y1 = min(y0 + 1, height - 1)
        for x in range(inner):
            sx = min(max((x + 0.5) * scale - 0.5, 0.0), width - 1)
            x0, fx = int(sx), sx - int(sx)
            x1 = min(x0 + 1, width - 1)
            # Bilinéaire prémultiplié : les pixels transparents ne
            # noircissent pas le bord de l'artwork.
            acc = [0.0, 0.0, 0.0, 0.0]
            for px, py, w in ((x0, y0, (1 - fx) * (1 - fy)),
                              (x1, y0, fx * (1 - fy)),
                              (x0, y1, (1 - fx) * fy),
                              (x1, y1, fx * fy)):
                i = (py * width + px) * 4
                a = rgba[i + 3] / 255
                acc[0] += rgba[i] * a * w
                acc[1] += rgba[i + 1] * a * w
                acc[2] += rgba[i + 2] * a * w
                acc[3] += rgba[i + 3] * w
            dst = ((y + offset) * width + x + offset) * 4
            if acc[3] > 0:
                a = acc[3] / 255
                out[dst] = min(255, round(acc[0] / a))
                out[dst + 1] = min(255, round(acc[1] / a))
                out[dst + 2] = min(255, round(acc[2] / a))
                out[dst + 3] = round(acc[3])
    return out


def main(argv):
    margin, args = 0.10, []
    it = iter(argv)
    for arg in it:
        if arg == "--margin":
            margin = float(next(it))
        else:
            args.append(arg)
    if len(args) != 2 or not 0 <= margin < 0.5:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    width, height, rgba = decode_png(Path(args[0]).read_bytes())
    Path(args[1]).write_bytes(encode_png(width, height,
                                         pad(width, height, rgba, margin)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
