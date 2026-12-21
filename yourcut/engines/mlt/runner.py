"""Headless ``melt`` rendering as a separate process.

MLT/melt is never linked, imported or copied into YourCut: the generated
.mlt file is handed to the external ``melt`` binary (its own GPL/LGPL
licences stay in that process) with a closed preset list — no free
consumer properties, no shell, no caller-supplied arguments.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path

from .._proc import ProcError, ProcTimeout, run_bounded
from .interchange import (
    _MAX_XML_BYTES, _check_write_target, _write_text_guarded,
    timeline_to_mlt_xml, validate_mlt_xml,
)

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
        proc = run_bounded([path, "-version"], timeout_s=timeout_s,
                           max_stdout_bytes=64 * 1024,
                           max_stderr_bytes=64 * 1024,
                           env_extra=_headless_env())
        first = (proc.stdout or proc.stderr).strip().splitlines()
        version = first[0].strip() if first else None
    except (OSError, ProcError, ValueError):
        version = None
    return MeltInfo(present=True, path=path, version=version)


# Additions on top of run_bounded's minimal allowlisted environment:
# melt never inherits the parent's secrets, HOME (user MLT/Qt config) or
# loader/module overrides (LD_PRELOAD, MLT_REPOSITORY, API keys, ...).
def _headless_env() -> dict:
    return {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
            "QT_QPA_PLATFORM": "offscreen", "LC_NUMERIC": "C"}


def _validate_preset(preset_id: str) -> Preset:
    if preset_id not in PRESETS:
        raise ValueError(f"unknown preset {preset_id!r}; "
                         f"closed list: {sorted(PRESETS)}")
    return PRESETS[preset_id]


def _validate_output_name(output_name: str) -> None:
    if not _SAFE_NAME.match(output_name or "") \
            or output_name.upper() in _WINDOWS_RESERVED:
        raise ValueError("invalid output_name")


DEFAULT_MAX_OUTPUT_BYTES = 8 * 1024**3


def _validate_max_output(max_output_bytes) -> None:
    if not isinstance(max_output_bytes, (int, float)) \
            or isinstance(max_output_bytes, bool) \
            or not math.isfinite(float(max_output_bytes)) \
            or max_output_bytes <= 0:
        raise ValueError("max_output_bytes must be a positive finite number")


def _validate_timeout(timeout_s: float) -> None:
    if not isinstance(timeout_s, (int, float)) \
            or isinstance(timeout_s, bool) \
            or not math.isfinite(float(timeout_s)) or timeout_s <= 0:
        raise ValueError("timeout_s must be a positive finite number")


def render_mlt_file(mlt_path, output_dir, output_name: str, *,
                    preset_id: str = "mp4-h264", melt_path: str | None = None,
                    timeout_s: float = 600, overwrite: bool = False,
                    assets_root=None,
                    max_output_bytes=DEFAULT_MAX_OUTPUT_BYTES) -> RenderResult:
    """Render an existing .mlt file headlessly with a closed preset.

    The XML is untrusted: it is fully validated (closed services, no
    protocols, file resources confined to ``assets_root`` -- mandatory when
    the XML opens files; relative resources resolve against the .mlt
    file's directory, which is also melt's cwd so the validated file is
    the opened file) and the overwrite refusal is checked before melt is
    even probed or any directory is created.
    """
    preset = _validate_preset(preset_id)
    _validate_output_name(output_name)
    _validate_timeout(timeout_s)
    _validate_max_output(max_output_bytes)
    mlt_path = Path(mlt_path)
    if not mlt_path.is_file():
        raise ValueError("mlt file not found")
    if mlt_path.stat().st_size > _MAX_XML_BYTES:
        raise ValueError(f"mlt file exceeds {_MAX_XML_BYTES} bytes; refused")
    mlt_resolved = mlt_path.resolve()
    with open(mlt_resolved, "rb") as handle:
        xml_bytes = handle.read(_MAX_XML_BYTES + 1)
    if len(xml_bytes) > _MAX_XML_BYTES:
        raise ValueError(f"mlt file exceeds {_MAX_XML_BYTES} bytes; refused")
    stats = validate_mlt_xml(
        xml_bytes, assets_root=assets_root,
        require_assets_root=True, relative_base=mlt_resolved.parent)

    out_dir = Path(output_dir)
    if out_dir.exists() and not out_dir.is_dir():
        raise ValueError("output_dir is not a directory")
    output_candidate = None
    if preset.extension:
        output_candidate = out_dir / f"{output_name}.{preset.extension}"
        _check_write_target(output_candidate, overwrite, "output")

    info = probe_melt(melt_path)
    if not info.present:
        raise MeltNotFound(
            "melt binary not found (looked for melt, melt-7); install MLT "
            "to render — the .mlt XML itself is valid and portable")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = out_dir.resolve()
    output_path = None
    if output_candidate is not None:
        _check_write_target(output_candidate, overwrite, "output")
        output_path = output_candidate.resolve()
        if output_path.parent != out_dir:
            raise ValueError("output escapes output_dir")

    args = [info.path, str(mlt_resolved), "-consumer", preset.consumer]
    if output_path is not None:
        args.append(f"target={output_path}")
    args += [f"{k}={v}" for k, v in preset.properties]

    started = time.monotonic()
    try:
        # Bounded like every other engine: timeout with process-group
        # kill, streaming stdout/stderr caps, output file watched during
        # the render, minimal environment (see engines/_proc.py).
        proc = run_bounded(
            args, timeout_s=timeout_s, env_extra=_headless_env(),
            cwd=str(mlt_resolved.parent),
            watch_files=[(output_path, max_output_bytes)]
            if output_path is not None else ())
    except ProcTimeout as exc:
        if output_path is not None and output_path.exists() \
                and not output_path.is_symlink():
            output_path.unlink()
        raise MeltRenderError(f"melt timed out after {timeout_s:g}s") from exc
    except (OSError, ProcError) as exc:
        if output_path is not None and output_path.exists() \
                and not output_path.is_symlink():
            output_path.unlink()  # never accept a partial/oversized file
        raise MeltRenderError(f"melt failed: {exc}") from exc
    duration_ms = int((time.monotonic() - started) * 1000)

    if proc.returncode != 0:
        if output_path is not None and output_path.exists() \
                and not output_path.is_symlink():
            output_path.unlink()  # never accept a partial file
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise MeltRenderError(
            f"melt exited {proc.returncode}: " + " | ".join(tail))
    size = 0
    if output_path is not None:
        if output_path.is_symlink() or not output_path.is_file() \
                or output_path.stat().st_size == 0:
            raise MeltRenderError("melt reported success but produced no output")
        size = output_path.stat().st_size
        if size > max_output_bytes:
            output_path.unlink()
            raise MeltRenderError("melt output exceeds size limit")
    return RenderResult(
        preset_id=preset_id, melt_path=info.path, melt_version=info.version,
        xml_path=str(mlt_resolved),
        output_path=str(output_path) if output_path else None,
        size_bytes=size, duration_ms=duration_ms, xml_stats=stats)


def render_timeline(data, output_dir, output_name: str, *,
                    preset_id: str = "mp4-h264", melt_path: str | None = None,
                    timeout_s: float = 600, overwrite: bool = False,
                    check_files: bool = True, assets_root=None,
                    max_output_bytes=DEFAULT_MAX_OUTPUT_BYTES) -> RenderResult:
    """Timeline dict -> .mlt + loss report JSON in output_dir -> melt render.

    Validation order is the security contract: preset/name/timeout, then
    the timeline (protocols refused, file resources confined to the
    mandatory-for-files ``assets_root``), then the overwrite refusal for
    ALL THREE outputs (.mlt, .loss.json, rendered file) -- all before any
    directory is created or byte written, so a refusal never clobbers
    pre-existing intermediates. The .mlt and loss report are still written
    when melt is absent, so the interchange artefacts survive for another
    machine / Kdenlive / Shotcut.
    """
    preset = _validate_preset(preset_id)
    _validate_output_name(output_name)
    _validate_timeout(timeout_s)
    _validate_max_output(max_output_bytes)
    xml, loss = timeline_to_mlt_xml(
        data, check_files=check_files, assets_root=assets_root,
        require_assets_root=True)
    validate_mlt_xml(xml, assets_root=assets_root, require_assets_root=True)

    out_dir = Path(output_dir)
    if out_dir.exists() and not out_dir.is_dir():
        raise ValueError("output_dir is not a directory")
    xml_path = out_dir / f"{output_name}.mlt"
    loss_path = out_dir / f"{output_name}.loss.json"
    targets = [(xml_path, xml, "mlt intermediate"),
               (loss_path, loss.to_json(), "loss report")]
    for path, _text, label in targets:
        _check_write_target(path, overwrite, label)
    if preset.extension:
        _check_write_target(
            out_dir / f"{output_name}.{preset.extension}", overwrite,
            "output")

    out_dir.mkdir(parents=True, exist_ok=True)
    for path, text, label in targets:
        _write_text_guarded(path, text, overwrite, label)
    result = render_mlt_file(xml_path, out_dir, output_name,
                             preset_id=preset_id, melt_path=melt_path,
                             timeout_s=timeout_s, overwrite=overwrite,
                             assets_root=assets_root,
                             max_output_bytes=max_output_bytes)
    result.loss = loss.to_dict()
    if loss.has_major:
        result.warnings.append(
            "major interchange losses present; see the loss report")
    return result
