"""Headless ``melt`` rendering as a separate process.

MLT/melt is never linked, imported or copied into YourCut: the generated
.mlt file is handed to the external ``melt`` binary (its own GPL/LGPL
licences stay in that process) with a closed preset list — no free
consumer properties, no shell, no caller-supplied arguments.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from .interchange import timeline_to_mlt_xml, validate_mlt_xml

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | \
    {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


class MeltNotFound(RuntimeError):
    """No melt binary on this machine; XML generation still works."""


class MeltRenderError(RuntimeError):
    pass


@dataclass(frozen=True)
class MeltInfo:
    present: bool
    path: str | None
    version: str | None


@dataclass(frozen=True)
class Preset:
    id: str
    extension: str | None      # None = no file output (null consumer)
    consumer: str
    properties: tuple          # closed (key, value) consumer properties


PRESETS = {
    "mp4-h264": Preset("mp4-h264", "mp4", "avformat", (
        ("vcodec", "libx264"), ("acodec", "aac"), ("crf", "18"),
        ("preset", "medium"), ("movflags", "+faststart"))),
    "webm-vp9": Preset("webm-vp9", "webm", "avformat", (
        ("vcodec", "libvpx-vp9"), ("acodec", "libopus"), ("crf", "30"),
        ("b:v", "0"))),
    "wav": Preset("wav", "wav", "avformat", (
        ("vn", "1"), ("acodec", "pcm_s16le"))),
    "null": Preset("null", None, "null", (("terminate_on_pause", "1"),)),
}


@dataclass
class RenderResult:
    preset_id: str
    melt_path: str
    melt_version: str | None
    xml_path: str
    output_path: str | None
    size_bytes: int
    duration_ms: int
    xml_stats: dict
    loss: dict | None = None
    warnings: list = field(default_factory=list)


def find_melt(explicit: str | None = None) -> str | None:
    if explicit:
        p = Path(explicit)
        return str(p) if p.is_file() and os.access(p, os.X_OK) else None
    for name in ("melt", "melt-7"):
        found = shutil.which(name)
        if found:
            return found
    return None


def probe_melt(explicit: str | None = None, *, timeout_s: float = 10) -> MeltInfo:
    path = find_melt(explicit)
    if not path:
        return MeltInfo(present=False, path=None, version=None)
    try:
        proc = subprocess.run([path, "-version"], capture_output=True,
                              text=True, timeout=timeout_s, stdin=subprocess.DEVNULL)
        first = (proc.stdout or proc.stderr).strip().splitlines()
        version = first[0].strip() if first else None
    except (OSError, subprocess.TimeoutExpired):
        version = None
    return MeltInfo(present=True, path=path, version=version)


def _headless_env() -> dict:
    env = dict(os.environ)
    env.update({"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
                "QT_QPA_PLATFORM": "offscreen", "LC_NUMERIC": "C"})
    return env


def render_mlt_file(mlt_path, output_dir, output_name: str, *,
                    preset_id: str = "mp4-h264", melt_path: str | None = None,
                    timeout_s: float = 600, overwrite: bool = False) -> RenderResult:
    """Render an existing .mlt file headlessly with a closed preset."""
    if preset_id not in PRESETS:
        raise ValueError(f"unknown preset {preset_id!r}; "
                         f"closed list: {sorted(PRESETS)}")
    if not _SAFE_NAME.match(output_name or "") \
            or output_name.upper() in _WINDOWS_RESERVED:
        raise ValueError("invalid output_name")
    preset = PRESETS[preset_id]
    mlt_path = Path(mlt_path)
    if not mlt_path.is_file():
        raise ValueError("mlt file not found")
    stats = validate_mlt_xml(mlt_path.read_text(encoding="utf-8"))

    info = probe_melt(melt_path)
    if not info.present:
        raise MeltNotFound(
            "melt binary not found (looked for melt, melt-7); install MLT "
            "to render — the .mlt XML itself is valid and portable")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = out_dir.resolve()
    output_path = None
    if preset.extension:
        output_path = (out_dir / f"{output_name}.{preset.extension}").resolve()
        if output_path.parent != out_dir:
            raise ValueError("output escapes output_dir")
        if output_path.exists() and not overwrite:
            raise ValueError("output already exists (pass overwrite=True)")

    args = [info.path, str(mlt_path), "-consumer", preset.consumer]
    if output_path is not None:
        args.append(f"target={output_path}")
    args += [f"{k}={v}" for k, v in preset.properties]

    started = time.monotonic()
    try:
        proc = subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout_s, stdin=subprocess.DEVNULL,
                              env=_headless_env(), cwd=str(out_dir))
    except subprocess.TimeoutExpired as exc:
        if output_path is not None and output_path.exists():
            output_path.unlink()
        raise MeltRenderError(f"melt timed out after {timeout_s:g}s") from exc
    duration_ms = int((time.monotonic() - started) * 1000)

    if proc.returncode != 0:
        if output_path is not None and output_path.exists():
            output_path.unlink()  # never accept a partial file
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise MeltRenderError(
            f"melt exited {proc.returncode}: " + " | ".join(tail))
    size = 0
    if output_path is not None:
        if not output_path.is_file() or output_path.stat().st_size == 0:
            raise MeltRenderError("melt reported success but produced no output")
        size = output_path.stat().st_size
    return RenderResult(
        preset_id=preset_id, melt_path=info.path, melt_version=info.version,
        xml_path=str(mlt_path),
        output_path=str(output_path) if output_path else None,
        size_bytes=size, duration_ms=duration_ms, xml_stats=stats)


def render_timeline(data, output_dir, output_name: str, *,
                    preset_id: str = "mp4-h264", melt_path: str | None = None,
                    timeout_s: float = 600, overwrite: bool = False,
                    check_files: bool = True) -> RenderResult:
    """Timeline dict -> .mlt + loss report JSON in output_dir -> melt render.

    The .mlt and loss report are written even when melt is absent, so the
    interchange artefacts survive for another machine / Kdenlive / Shotcut.
    """
    if not _SAFE_NAME.match(output_name or ""):
        raise ValueError("invalid output_name")
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    xml, loss = timeline_to_mlt_xml(data, check_files=check_files)
    xml_path = out_dir / f"{output_name}.mlt"
    xml_path.write_text(xml, encoding="utf-8")
    (out_dir / f"{output_name}.loss.json").write_text(
        loss.to_json(), encoding="utf-8")
    result = render_mlt_file(xml_path, out_dir, output_name,
                             preset_id=preset_id, melt_path=melt_path,
                             timeout_s=timeout_s, overwrite=overwrite)
    result.loss = loss.to_dict()
    if loss.has_major:
        result.warnings.append(
            "major interchange losses present; see the loss report")
    return result
