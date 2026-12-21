"""Pure stdlib logic for formats 784-792 (agent 090).

Motion JPEG, GIF, APNG, TIFF, PNG, JPEG, EXR, OpenEXR, WAV.
No filesystem, shell, paths or secrets: asset_id / project_id only.
Host/MCP layer performs I/O after approval where required.

Security (vibe-coding-security-audit pts 10/13/15): type decided by
magic bytes, never by declared extension; closed format enum; bounded
dimensions/fps/quality; pixel-count cap against decompression bombs
(GIF/TIFF/PNG/APNG/EXR headers are not trusted for allocation).
Browser QA (browser-qa-audit) is NOT proven by this module: import /
export dialogs still need real-browser exercise at phone/tablet/desktop.
"""
from __future__ import annotations

import re
import struct

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_ASSET = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")

# feature_id -> canonical format record. EXR (790) and OpenEXR (791) are
# the same format under two catalogue names: one canonical id, two ids.
FORMATS = {
    784: {"id": "mjpeg", "label": "Motion JPEG", "kind": "video",
          "ext": "mov", "mime": "video/quicktime", "sequence": False,
          "import_sniff": "container_only", "export": "filmcraft"},
    785: {"id": "gif", "label": "GIF", "kind": "image",
          "ext": "gif", "mime": "image/gif", "sequence": False,
          "import_sniff": "magic", "export": "filmcraft"},
    786: {"id": "apng", "label": "APNG", "kind": "image",
          "ext": "png", "mime": "image/png", "sequence": False,
          "import_sniff": "png_magic_only", "export": "none_decode_only"},
    787: {"id": "tiff", "label": "TIFF", "kind": "image",
          "ext": "tif", "mime": "image/tiff", "sequence": True,
          "import_sniff": "magic", "export": "filmcraft"},
    788: {"id": "png", "label": "PNG", "kind": "image",
          "ext": "png", "mime": "image/png", "sequence": True,
          "import_sniff": "magic", "export": "filmcraft"},
    789: {"id": "jpeg", "label": "JPEG", "kind": "image",
          "ext": "jpg", "mime": "image/jpeg", "sequence": True,
          "import_sniff": "magic", "export": "filmcraft"},
    790: {"id": "exr", "label": "EXR", "kind": "image",
          "ext": "exr", "mime": "image/x-exr", "sequence": True,
          "import_sniff": "missing_in_python_assets", "export": "filmcraft"},
    791: {"id": "exr", "label": "OpenEXR", "kind": "image",
          "ext": "exr", "mime": "image/x-exr", "sequence": True,
          "import_sniff": "missing_in_python_assets", "export": "filmcraft"},
    792: {"id": "wav", "label": "WAV", "kind": "audio",
          "ext": "wav", "mime": "audio/wav", "sequence": False,
          "import_sniff": "magic", "export": "filmcraft+ffmpeg_preset"},
}

# Aliases are explicit and unambiguous here. Trap found in FilmCraft
# export Format::from_name: bare "jpeg" maps to Motion-JPEG (QuickTime),
# while JPEG stills need "jpg"/"jpegsequence". This layer never guesses:
# "jpeg" = still (789), Motion JPEG must be asked as mjpeg/motionjpeg.
_ALIASES = {
    "mjpeg": 784, "motionjpeg": 784, "motion-jpeg": 784,
    "gif": 785, "animatedgif": 785,
    "apng": 786,
    "tiff": 787, "tif": 787,
    "png": 788,
    "jpeg": 789, "jpg": 789,
    "exr": 790, "openexr": 791,
    "wav": 792, "wave": 792,
}

MAX_PIXELS = 100_000_000          # decompression-bomb guard
MAX_DIM = 16384
MAX_FPS = 240


def resolve_format(name: str) -> dict:
    """Closed-enum resolution; unknown / path-like names fail closed."""
    if not isinstance(name, str):
        raise ValueError("invalid format")
    key = name.strip().lower().lstrip(".")
    if key not in _ALIASES or "/" in key or "\\" in key:
        raise ValueError("unknown format (closed catalogue)")
    fid = _ALIASES[key]
    return {"feature_id": fid, **FORMATS[fid]}


def sniff(sample: bytes) -> str | None:
    """Canonical format id from magic bytes only, else None.

    APNG is distinguished from PNG by an acTL chunk before IDAT (the
    Python asset registry currently reports both as png). EXR magic
    76 2f 31 01 is recognised here but absent from yourcut/core/assets.py.
    MJPEG has no file magic of its own: it lives in MOV/AVI/MKV, so a
    bare JPEG frame sniffing as jpeg must never be promoted to mjpeg.
    """
    s = sample
    if len(s) < 4:
        return None
    if s.startswith(b"\x89PNG\r\n\x1a\n"):
        return "apng" if _png_has_actl(s) else "png"
    if s.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if s.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if s.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if s.startswith(b"v/1\x01"):            # OpenEXR magic 20000630
        return "exr"
    if len(s) >= 12 and s[:4] == b"RIFF" and s[8:12] == b"WAVE":
        return "wav"
    return None


def _png_has_actl(s: bytes) -> bool:
    """Walk PNG chunks (bounded) looking for acTL before IDAT."""
    pos = 8
    for _ in range(64):                     # bounded walk, no trust in file
        if pos + 8 > len(s):
            return False
        (length,) = struct.unpack(">I", s[pos:pos + 4])
        ctype = s[pos + 4:pos + 8]
        if ctype == b"acTL":
            return True
        if ctype in (b"IDAT", b"IEND") or length > 64 * 1024 * 1024:
            return False
        pos += 12 + length
    return False


def check_declared(sample: bytes, declared: str) -> dict:
    """Reject extension/content mismatch (upload pt 15), fail closed."""
    want = resolve_format(declared)
    got = sniff(sample)
    # APNG content declared as png is acceptable (same container/ext);
    # plain PNG declared as apng is not (animation promised, absent).
    ok = got == want["id"] or (got == "apng" and want["id"] == "png")
    if not ok:
        raise ValueError("content does not match declared format")
    return {"format": got, "feature_id": want["feature_id"], "kind": want["kind"]}


def validate_export_request(*, format_name: str, project_id: str,
                            width: int, height: int, fps: int = 30,
                            quality: int = 90, alpha: bool = False,
                            idempotency_key: str) -> dict:
    """Typed, bounded export plan. No path, no free-form encoder args."""
    if not _ID.match(project_id or ""):
        raise ValueError("invalid project_id")
    if not _ID.match(idempotency_key or ""):
        raise ValueError("invalid idempotency_key")
    fmt = resolve_format(format_name)
    if fmt["export"] == "none_decode_only":
        raise ValueError("apng export not implemented (decode only)")
    if not (16 <= width <= MAX_DIM and 16 <= height <= MAX_DIM):
        raise ValueError("dimensions out of bounds")
    if width * height > MAX_PIXELS:
        raise ValueError("pixel count over cap")
    if not (1 <= fps <= MAX_FPS):
        raise ValueError("fps out of bounds")
    if not (1 <= quality <= 100):
        raise ValueError("quality out of bounds")
    if alpha and fmt["id"] in ("jpeg", "mjpeg", "wav"):
        raise ValueError("alpha unsupported for this format")
    if fmt["id"] == "wav" and alpha:
        raise ValueError("alpha unsupported for wav")
    return {"tool": "yourcut.format_export", "feature_id": fmt["feature_id"],
            "format": fmt["id"], "ext": fmt["ext"], "sequence": fmt["sequence"],
            "project_id": project_id, "width": width, "height": height,
            "fps": fps, "quality": quality, "alpha": bool(alpha),
            "approval": "approval_required"}


def validate_import_request(*, asset_id: str, project_id: str,
                            declared: str, sample: bytes) -> dict:
    """Import gate: opaque asset_id only, magic-checked, kind-checked."""
    if not _ASSET.match(asset_id or ""):
        raise ValueError("invalid asset_id")
    if not _ID.match(project_id or ""):
        raise ValueError("invalid project_id")
    checked = check_declared(sample, declared)
    return {"tool": "yourcut.asset_import", "asset_id": asset_id,
            "project_id": project_id, **checked}
