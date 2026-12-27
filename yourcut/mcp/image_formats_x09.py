"""Lot wave2-x09 — formats image 786/787/790/791 via MCP réel.

Extension de ``yourcut.thumbnail_generate`` (aucun nouvel outil) :
APNG animé (786), TIFF 16 bits (787), EXR demi-flottant (790) et
OpenEXR (791, alias demandé, format canonique ``exr``). Encodeur
FFmpeg système borné (``run_bounded``, protocole file seul),
artefact publié par l'appelant (id + sha256), puis relecture
ffprobe (codec, dimensions, pix_fmt, frames comptées) et sniff
d'import par contenu (``yourcut.core.assets.sniff_content`` :
acTL avant IDAT pour APNG, magic EXR, TIFF II*/MM*). Tout écart
codec/sniff = erreur typée, jamais un faux succès.
Licence : code YourCut (voir LICENSE racine) ; FFmpeg système
appelé en processus séparé, aucun code tiers repris.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from yourcut.core.assets import sniff_content
from yourcut.engines._proc import ProcError, run_bounded

# format demandé -> (id matrice, format canonique, extension fichier,
#                    codec ffprobe attendu, sniff attendu, animé)
IMAGE_FORMATS_X09 = {
    "apng": (786, "apng", "png", "apng", "apng", True),
    "tiff": (787, "tiff", "tif", "tiff", "tiff", False),
    "exr": (790, "exr", "exr", "exr", "exr", False),
    "openexr": (791, "exr", "exr", "exr", "exr", False),
}


class ImageFormatX09Error(RuntimeError):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _probe(path: Path) -> dict:
    proc = run_bounded(
        ["ffprobe", "-v", "error", "-count_frames",
         "-select_streams", "v:0", "-show_entries",
         "stream=codec_name,width,height,pix_fmt,nb_read_frames",
         "-of", "json", str(path)], timeout_s=120)
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    if not streams:
        raise ImageFormatX09Error(
            "engine_failed", "ffprobe : aucun flux image relu.")
    return streams[0]


def render_image_format_x09(source: Path, produced: Path, *,
                            fmt: str, at_ms: int, width: int,
                            duration_ms: int, fps: int) -> dict:
    """Encode ``source`` vers ``produced`` ; retourne les mesures."""
    if fmt not in IMAGE_FORMATS_X09:
        raise ImageFormatX09Error(
            "invalid_argument", f"Format image x09 inconnu : {fmt}")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ImageFormatX09Error(
            "engine_unavailable",
            "FFmpeg/ffprobe système absent : export APNG/TIFF/EXR "
            "impossible sur cette machine.")
    matrice_id, canonical, _ext, codec, sniff, animated = \
        IMAGE_FORMATS_X09[fmt]
    at_s = at_ms / 1000.0
    argv = ["ffmpeg", "-hide_banner", "-nostdin", "-y",
            "-protocol_whitelist", "file",
            "-ss", f"{at_s:.3f}"]
    if animated:
        argv += ["-t", f"{duration_ms / 1000.0:.3f}"]
    argv += ["-i", str(source)]
    if fmt == "apng":
        argv += ["-vf", f"fps={fps},scale={width}:-2:flags=lanczos",
                 "-c:v", "apng", "-plays", "0", "-f", "apng"]
    elif fmt == "tiff":
        argv += ["-frames:v", "1", "-vf",
                 f"scale={width}:-2:flags=lanczos,format=rgb48le",
                 "-c:v", "tiff", "-compression_algo", "deflate",
                 "-f", "image2"]
    else:  # exr / openexr : demi-flottant, compression ZIP16
        argv += ["-frames:v", "1", "-vf",
                 f"scale={width}:-2:flags=lanczos,format=gbrpf32le",
                 "-c:v", "exr", "-compression", "zip16",
                 "-format", "half", "-f", "image2"]
    argv.append(str(produced))
    try:
        run_bounded(argv, timeout_s=300,
                    watch_files=[(produced, 256 * 1024 * 1024)])
    except (OSError, ProcError) as exc:
        raise ImageFormatX09Error(
            "engine_failed",
            f"Export {fmt} échoué : {exc}") from exc
    if not produced.is_file() or produced.stat().st_size == 0:
        raise ImageFormatX09Error(
            "engine_failed", f"Export {fmt} : aucun fichier produit.")
    try:
        stream = _probe(produced)
    except (OSError, ProcError, ValueError) as exc:
        raise ImageFormatX09Error(
            "engine_failed",
            f"Export {fmt} non relu par ffprobe : {exc}") from exc
    with produced.open("rb") as fh:
        sample = fh.read(65536)
    sniffed = sniff_content(sample)
    measurements = {
        "matrice_id": matrice_id,
        "requested_format": fmt,
        "canonical_format": canonical,
        "codec_name": stream.get("codec_name"),
        "width": stream.get("width"),
        "height": stream.get("height"),
        "pix_fmt": stream.get("pix_fmt"),
        "frames": int(stream.get("nb_read_frames") or 0),
        "sniff_format": sniffed.format if sniffed else None,
        "animated": animated,
        "at_s": at_s,
        "size_bytes": produced.stat().st_size,
        "engine": "ffmpeg_systeme_processus_separe",
    }
    if measurements["codec_name"] != codec \
            or measurements["sniff_format"] != sniff \
            or not measurements["width"] \
            or measurements["frames"] < 1:
        raise ImageFormatX09Error(
            "engine_failed",
            f"Export {fmt} incohérent après relecture : "
            f"{measurements}")
    return measurements
