"""Scene detection as separate processes, driven only by typed jobs.

Primary backend: PySceneDetect (BSD-3-Clause) in a Python sidecar
(worker.py). If it is not installed and the job allows it (Detector.AUTO),
fall back to ffmpeg's `scene` filter. No shell, no free paths/filters:
the AI supplies an asset_id resolved from a registry confined to
assets_root; output scenes.json lands in an isolated job directory.
"""
import json
import math
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

from .._confinement import reject_nested_manifest
from .._proc import (ProcError, ProcTimeout, run_bounded,
                     validate_positive_finite)
from .types import Detector, Scene, SceneJob, SceneResult

_WORKER = Path(__file__).resolve().with_name("worker.py")
_PTS_TIME = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


class ScenesError(RuntimeError):
    pass


def build_scenes(cuts_s, duration_s, fps, min_scene_len_s):
    """Pure: cut timestamps -> contiguous scenes covering [0, duration].

    Cuts at/before 0 or at/after duration are dropped; a cut closer than
    min_scene_len_s to the previous kept boundary (or leaving a final
    scene shorter than that) is merged away.
    """
    if not isinstance(duration_s, (int, float)) \
            or not math.isfinite(duration_s) or duration_s <= 0:
        raise ScenesError("non-positive or non-finite duration")
    if fps is not None and (not math.isfinite(fps) or fps <= 0):
        raise ScenesError("non-finite fps")
    cuts_s = list(cuts_s)
    if len(cuts_s) > 100_000:
        raise ScenesError("too many cuts")
    if any(not math.isfinite(float(c)) for c in cuts_s):
        raise ScenesError("non-finite cut timestamp")
    kept = []
    for cut in sorted(float(c) for c in cuts_s):
        if cut <= 0 or cut >= duration_s:
            continue
        prev = kept[-1] if kept else 0.0
        if cut - prev < min_scene_len_s:
            continue
        if duration_s - cut < min_scene_len_s:
            continue
        kept.append(cut)
    bounds = [0.0, *kept, float(duration_s)]
    scenes = []
    for i in range(len(bounds) - 1):
        start, end = bounds[i], bounds[i + 1]
        scenes.append(Scene(
            index=i, start_s=start, end_s=end,
            start_frame=round(start * fps) if fps else None,
            end_frame=round(end * fps) if fps else None))
    return scenes


class ScenesEngine:
    def __init__(self, assets_root, jobs_root, registry,
                 ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe",
                 python_bin=None, worker_path=None, timeout_s=1800):
        self.assets_root = Path(assets_root).resolve()
        self.jobs_root = Path(jobs_root).resolve()
        self.registry = dict(registry)  # asset_id -> path relative to assets_root
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin
        self.python_bin = python_bin or sys.executable
        self.worker_path = Path(worker_path) if worker_path else _WORKER
        self.timeout_s = validate_positive_finite("timeout_s", timeout_s)

    # -- confinement -----------------------------------------------------
    def _resolve_asset(self, asset_id: str) -> Path:
        if asset_id not in self.registry:
            raise ScenesError("unknown asset_id")
        path = (self.assets_root / self.registry[asset_id]).resolve()
        if not path.is_relative_to(self.assets_root):
            raise ScenesError("asset escapes assets_root")
        if not path.is_file():
            raise ScenesError("asset file missing")
        try:
            reject_nested_manifest(path)
        except ValueError as exc:
            raise ScenesError(str(exc)) from None
        return path

    # -- probing ---------------------------------------------------------
    def _probe(self, path: Path):
        try:
            proc = run_bounded(
                [self.ffprobe_bin, "-v", "error", "-protocol_whitelist",
                 "file", "-show_format", "-show_streams", "-of", "json",
                 str(path)], timeout_s=self.timeout_s)
        except (OSError, ProcError) as exc:
            raise ScenesError(f"ffprobe failed: {exc}") from exc
        if proc.returncode != 0:
            raise ScenesError(f"ffprobe failed: {proc.stderr.strip()[-300:]}")
        data = json.loads(proc.stdout)
        video = next((s for s in data.get("streams", [])
                      if s.get("codec_type") == "video"), None)
        if video is None:
            raise ScenesError("asset has no video stream")
        fps = None
        rate = str(video.get("avg_frame_rate", ""))
        if "/" in rate:
            num, den = rate.split("/", 1)
            if int(den):
                fps = int(num) / int(den)
        duration = float(data.get("format", {}).get("duration", 0) or 0)
        if duration <= 0 and video.get("duration"):
            duration = float(video["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise ScenesError("asset duration unknown or non-finite")
        if fps is not None and (not math.isfinite(fps) or fps <= 0
                                or fps > 1000):
            raise ScenesError("asset fps non-finite or absurd")
        return duration, fps

    # -- backends (both separate processes) ------------------------------
    def _cuts_pyscenedetect(self, src: Path, job: SceneJob, fps):
        """Returns (cuts, None) or (None, reason) if unavailable."""
        request = {"input_path": str(src),
                   "content_threshold": job.content_threshold,
                   "min_scene_len_frames":
                       max(1, round(job.min_scene_len_s * (fps or 30)))}
        try:
            proc = run_bounded(
                [self.python_bin, "-P", str(self.worker_path)],
                input_text=json.dumps(request), timeout_s=self.timeout_s)
        except ProcTimeout:
            raise ScenesError("pyscenedetect worker timed out")
        except (OSError, ProcError) as exc:
            raise ScenesError(f"pyscenedetect worker failed: {exc}") from exc
        try:
            reply = json.loads(proc.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            raise ScenesError("pyscenedetect worker: unreadable reply")
        if reply.get("ok"):
            cuts = reply.get("cuts_s", [])
            if not isinstance(cuts, list) or len(cuts) > 100_000 or any(
                    not isinstance(c, (int, float))
                    or isinstance(c, bool) or not math.isfinite(c)
                    for c in cuts):
                raise ScenesError("pyscenedetect worker: invalid cuts")
            return [float(c) for c in cuts], None
        if reply.get("error") == "pyscenedetect_unavailable" \
                or proc.returncode == 3:
            return None, "pyscenedetect_unavailable"
        raise ScenesError(f"pyscenedetect worker failed: {reply.get('error')}")

    def _cuts_ffmpeg(self, src: Path, job: SceneJob):
        # Threshold is a validated float formatted by us: no free filter.
        vf = f"select='gt(scene,{job.ffmpeg_threshold:.4f})',showinfo"
        try:
            proc = run_bounded(
                [self.ffmpeg_bin, "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file", "-i", str(src),
                 "-an", "-vf", vf, "-f", "null", "-"],
                timeout_s=self.timeout_s)
        except ProcTimeout:
            raise ScenesError("ffmpeg scene detection timed out")
        except (OSError, ProcError) as exc:
            raise ScenesError(
                f"ffmpeg scene detection failed: {exc}") from exc
        if proc.returncode != 0:
            raise ScenesError(
                f"ffmpeg scene detection failed: {proc.stderr.strip()[-300:]}")
        return [float(m) for m in _PTS_TIME.findall(proc.stderr)]

    # -- execution -------------------------------------------------------
    def run(self, job: SceneJob) -> SceneResult:
        src = self._resolve_asset(job.asset_id)
        duration_s, fps = self._probe(src)
        warnings, fallback_reason = [], None
        start = time.monotonic()

        if job.detector is Detector.FFMPEG:
            cuts, backend = self._cuts_ffmpeg(src, job), "ffmpeg-scene"
        else:
            cuts, reason = self._cuts_pyscenedetect(src, job, fps)
            if cuts is not None:
                backend = "pyscenedetect"
            elif job.detector is Detector.PYSCENEDETECT:
                raise ScenesError(
                    "pyscenedetect unavailable (strict detector requested)")
            else:
                fallback_reason = reason
                warnings.append(
                    "PySceneDetect unavailable: ffmpeg scene fallback used")
                cuts, backend = self._cuts_ffmpeg(src, job), "ffmpeg-scene"

        scenes = build_scenes(cuts, duration_s, fps, job.min_scene_len_s)
        result = SceneResult(
            asset_id=job.asset_id, backend=backend, output_path="",
            duration_s=duration_s, fps=fps, scenes=scenes,
            fallback_reason=fallback_reason,
            duration_ms=int((time.monotonic() - start) * 1000),
            warnings=warnings,
            unverified=["cut accuracy not compared against ground truth"])

        job_dir = self.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=False)
        try:
            out = job_dir / "scenes.json"
            out.write_text(json.dumps(result.to_dict(), indent=2) + "\n",
                           encoding="utf-8")
            # Re-read: the JSON on disk is the contract, prove it parses.
            json.loads(out.read_text(encoding="utf-8"))
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # no partial accepted
            raise
        result.output_path = str(out)
        return result
