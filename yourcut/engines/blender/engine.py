"""Blender as a separate process, driven only by allowlisted templates.

GPL boundary: Blender is never linked, imported or copied into YourCut.
It is launched as a child process with exactly one audited template
script; parameters travel as bounded JSON, never as code. There is no
free-script, --python-expr or .blend entry point for the AI.

Auto-run is disabled three ways: --disable-autoexec (no pydrivers or
startup scripts), --factory-startup (no user startup.blend) and an
isolated HOME/config/scripts tree inside the job directory (no user
add-ons or preferences). No .blend file is ever opened.
"""
import json
import os
import re
import shutil
import struct
import time
import uuid
import zlib
from pathlib import Path

from .._proc import (ProcError, ProcTimeout, run_bounded,
                     validate_positive_finite)
from .templates import TemplateError, get_template, verify_template
from .types import BlenderJob, BlenderResult, RESOLUTIONS

_VERSION_RE = re.compile(r"Blender (\d+)\.(\d+)\.(\d+)")
_SUPPORTED = ((3, 6), (4, 5))  # inclusive range templates are written for


class BlenderError(RuntimeError):
    pass


def find_blender(explicit=None):
    """Locate a Blender binary: explicit, env, PATH, local tools tree."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("YOURCUT_BLENDER_BIN")
    if env:
        candidates.append(Path(env))
    on_path = shutil.which("blender")
    if on_path:
        candidates.append(Path(on_path))
    tools = Path.home() / "workspace" / "tools" / "blender"
    if tools.is_dir():
        candidates.extend(sorted(tools.glob("blender-*/blender"), reverse=True))
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def blender_version(blender_bin: str) -> str:
    try:
        proc = run_bounded([blender_bin, "--version"], timeout_s=60,
                           max_stdout_bytes=64 * 1024,
                           max_stderr_bytes=64 * 1024)
    except (OSError, ProcError) as exc:
        raise BlenderError("cannot read Blender version") from exc
    match = _VERSION_RE.search(proc.stdout)
    if proc.returncode != 0 or not match:
        raise BlenderError("cannot read Blender version")
    return ".".join(match.groups())


def _png_rgba_stats(path: Path):
    """(width, height, alpha_min, alpha_max) of an 8-bit RGBA PNG.

    Stdlib-only decoder: QA must prove real alpha, not trust the render
    log. Raises BlenderError on anything that is not 8-bit RGBA.
    """
    # Bounded read: QA runs on worker output, a giant/symlinked frame
    # must not be slurped whole (watch_dirs already refuses symlinks;
    # this is defence in depth for direct callers).
    if path.is_symlink() or path.stat().st_size > 256 * 1024**2:
        raise BlenderError("QA: PNG frame oversized or symlinked")
    with open(path, "rb") as handle:
        data = handle.read(256 * 1024**2 + 1)
    if len(data) > 256 * 1024**2:
        raise BlenderError("QA: PNG frame oversized")
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise BlenderError("QA: output is not a PNG")
    pos, idat, header = 8, b"", None
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if length > len(data) - pos - 12:
            raise BlenderError("QA: PNG chunk length absurd")
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", chunk[:13])
        elif kind == b"IDAT":
            idat += chunk
        elif kind == b"IEND":
            break
        pos += 12 + length
    if header is None or not idat:
        raise BlenderError("QA: PNG missing IHDR/IDAT")
    width, height, depth, color_type = header[:4]
    if depth != 8 or color_type != 6:
        raise BlenderError("QA: PNG is not 8-bit RGBA (alpha required)")
    if not 1 <= width <= 16384 or not 1 <= height <= 16384 \
            or width * height > 64_000_000:
        # Per-side caps alone allowed 16384x16384 = 1 GiB of raw RGBA.
        raise BlenderError("QA: PNG dimensions absurd")
    # Bounded decompress: a crafted IDAT must not expand without cap
    # (expected raw size is known exactly from the header).
    expected = height * (width * 4 + 1)
    try:
        raw = zlib.decompressobj().decompress(idat, expected + 1)
    except zlib.error as exc:
        raise BlenderError("QA: PNG IDAT unreadable") from exc
    stride = width * 4
    if len(raw) != height * (stride + 1):
        raise BlenderError("QA: PNG pixel data size mismatch")
    alpha_min, alpha_max = 255, 0
    prev = bytearray(stride)
    offset = 0
    for _ in range(height):
        filter_type = raw[offset]
        line = bytearray(raw[offset + 1:offset + 1 + stride])
        offset += stride + 1
        if filter_type == 1:
            for i in range(4, stride):
                line[i] = (line[i] + line[i - 4]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - 4] if i >= 4 else 0
                line[i] = (line[i] + (left + prev[i]) // 2) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                a = line[i - 4] if i >= 4 else 0
                b = prev[i]
                c = prev[i - 4] if i >= 4 else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif filter_type != 0:
            raise BlenderError("QA: unknown PNG filter")
        alphas = line[3::4]
        alpha_min = min(alpha_min, min(alphas))
        alpha_max = max(alpha_max, max(alphas))
        prev = line
    return width, height, alpha_min, alpha_max


class BlenderEngine:
    def __init__(self, jobs_root, blender_bin=None, timeout_s=1800,
                 max_output_bytes=2 * 1024**3):
        self.jobs_root = Path(jobs_root).resolve()
        self.blender_bin = find_blender(blender_bin)
        self.timeout_s = validate_positive_finite("timeout_s", timeout_s)
        self.max_output_bytes = validate_positive_finite(
            "max_output_bytes", max_output_bytes)
        self._version = None

    def version(self) -> str:
        if self.blender_bin is None:
            raise BlenderError("Blender not found (set YOURCUT_BLENDER_BIN)")
        if self._version is None:
            self._version = blender_version(self.blender_bin)
            major_minor = tuple(int(p) for p in self._version.split(".")[:2])
            if not _SUPPORTED[0] <= major_minor <= _SUPPORTED[1]:
                raise BlenderError(
                    f"Blender {self._version} outside supported range "
                    f"{_SUPPORTED[0]}..{_SUPPORTED[1]}")
        return self._version

    def build_args(self, template_path: Path, params_path: Path,
                   output_dir: Path):
        """The one and only launch shape. No shell, no .blend, no expr."""
        if self.blender_bin is None:
            raise BlenderError("Blender not found (set YOURCUT_BLENDER_BIN)")
        return [
            self.blender_bin,
            "--background",          # headless, no UI
            "--factory-startup",     # ignore user startup.blend
            "--disable-autoexec",    # no pydrivers / startup scripts
            "-noaudio",
            "--python-exit-code", "1",
            "--python", str(template_path),   # allowlisted template only
            "--", str(params_path), str(output_dir),
        ]

    def _sandbox_env(self, job_dir: Path):
        home = job_dir / "home"
        for sub in ("config", "scripts", "tmp"):
            (home / sub).mkdir(parents=True, exist_ok=True)
        # Minimal environment: no inherited PYTHONPATH, no user add-ons,
        # no Blender user config. PATH kept for Blender's own helpers.
        return {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(home),
            "TMPDIR": str(home / "tmp"),
            "BLENDER_USER_CONFIG": str(home / "config"),
            "BLENDER_USER_SCRIPTS": str(home / "scripts"),
            "PYTHONNOUSERSITE": "1",
        }

    def run(self, job: BlenderJob) -> BlenderResult:
        template = get_template(job.template_id)   # allowlist, raises
        template_path = verify_template(template)  # hash + AST audit
        version = self.version()
        width, height = RESOLUTIONS[job.resolution_id]
        warnings = []

        self.jobs_root.mkdir(parents=True, exist_ok=True)
        job_dir = self.jobs_root / uuid.uuid4().hex
        output_dir = job_dir / job.output_name
        output_dir.mkdir(parents=True, exist_ok=False)
        params_path = job_dir / "params.json"
        params_path.write_text(json.dumps(job.params(), ensure_ascii=False),
                               encoding="utf-8")
        args = self.build_args(template_path, params_path, output_dir)
        start = time.monotonic()
        try:
            proc = run_bounded(
                args, timeout_s=self.timeout_s,
                env_extra=self._sandbox_env(job_dir), cwd=job_dir,
                # Aggregate cap during the render (per-frame caps at
                # the total would allow frames x total on disk).
                watch_dirs=[(output_dir, self.max_output_bytes)])
        except ProcTimeout as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise BlenderError("Blender render timed out") from exc
        except (OSError, ProcError) as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise BlenderError(f"Blender render failed: {exc}") from exc
        duration_ms = int((time.monotonic() - start) * 1000)
        try:
            if proc.returncode != 0 or "YOURCUT_RENDER_OK" not in proc.stdout:
                tail = (proc.stderr or proc.stdout).strip()[-500:]
                raise BlenderError(f"Blender render failed: {tail}")
            frame_files = sorted(output_dir.glob("frame_*.png"))
            expected = [f"frame_{i:04d}.png" for i in range(1, job.frames + 1)]
            if [f.name for f in frame_files] != expected:
                raise BlenderError(
                    f"QA: expected {job.frames} frames, "
                    f"got {len(frame_files)}")
            size = sum(f.stat().st_size for f in frame_files)
            if size > self.max_output_bytes:
                raise BlenderError("output exceeds size limit")
            alpha_min, alpha_max = 255, 0
            for frame_file in frame_files:
                fw, fh, fmin, fmax = _png_rgba_stats(frame_file)
                if (fw, fh) != (width, height):
                    raise BlenderError("QA: frame dimensions mismatch")
                alpha_min = min(alpha_min, fmin)
                alpha_max = max(alpha_max, fmax)
            if alpha_min > 10:
                raise BlenderError("QA: no transparent pixels (alpha missing)")
            if alpha_max < 200:
                raise BlenderError("QA: no opaque pixels (empty render)")
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # no partial accepted
            raise
        return BlenderResult(
            output_dir=str(output_dir),
            frame_files=[str(f) for f in frame_files],
            template_id=template.id, template_version=template.version,
            blender_version=version, width=width, height=height,
            frames=job.frames, alpha_min=alpha_min, alpha_max=alpha_max,
            duration_ms=duration_ms, size_bytes=size, warnings=warnings,
            unverified=["visual quality not compared (no reference render)",
                        "GPU render not tested (Cycles CPU only)"])
