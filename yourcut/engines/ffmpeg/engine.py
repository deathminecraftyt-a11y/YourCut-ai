"""FFmpeg as a separate process, driven only by typed jobs + closed presets.

No shell, no free filters, no free paths: inputs are resolved from an
asset registry confined to assets_root, outputs land in an isolated job
directory under jobs_root, and every result is QA-probed before acceptance.
"""
import json
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from .presets import Preset, get_preset
from .types import FfmpegJob, FfmpegResult, JobKind, ProbeReport


class FfmpegError(RuntimeError):
    pass


class FfmpegEngine:
    def __init__(self, assets_root, jobs_root, registry,
                 ffmpeg_bin="ffmpeg", ffprobe_bin="ffprobe",
                 timeout_s=3600, max_output_bytes=8 * 1024**3):
        self.assets_root = Path(assets_root).resolve()
        self.jobs_root = Path(jobs_root).resolve()
        self.registry = dict(registry)  # asset_id -> path relative to assets_root
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin
        self.timeout_s = timeout_s
        self.max_output_bytes = max_output_bytes

    # -- confinement -----------------------------------------------------
    def _resolve_asset(self, asset_id: str) -> Path:
        if asset_id not in self.registry:
            raise FfmpegError("unknown asset_id")
        path = (self.assets_root / self.registry[asset_id]).resolve()
        if not path.is_relative_to(self.assets_root):
            raise FfmpegError("asset escapes assets_root")
        if not path.is_file():
            raise FfmpegError("asset file missing")
        return path

    # -- probing ---------------------------------------------------------
    def probe(self, path: Path) -> ProbeReport:
        out = self._run([self.ffprobe_bin, "-v", "error", "-protocol_whitelist", "file", "-show_format",
                         "-show_streams", "-of", "json", str(path)])
        data = json.loads(out)
        video = next((s for s in data.get("streams", [])
                      if s.get("codec_type") == "video"), None)
        audio = next((s for s in data.get("streams", [])
                      if s.get("codec_type") == "audio"), None)
        fps = None
        if video and "/" in str(video.get("avg_frame_rate", "")):
            num, den = video["avg_frame_rate"].split("/")
            if int(den):
                fps = int(num) / int(den)
        return ProbeReport(
            duration_s=float(data.get("format", {}).get("duration", 0)),
            width=video.get("width") if video else None,
            height=video.get("height") if video else None,
            fps=fps,
            video_codec=video.get("codec_name") if video else None,
            audio_codec=audio.get("codec_name") if audio else None,
        )

    def _measure_loudness(self, path: Path):
        proc = subprocess.run(
            [self.ffmpeg_bin, "-hide_banner", "-protocol_whitelist", "file", "-i", str(path), "-vn", "-map", "0:a:0",
             "-af", "loudnorm=print_format=json", "-f", "null", "-"],
            capture_output=True, text=True, timeout=self.timeout_s)
        match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
        if not match:
            return None, None
        stats = json.loads(match.group(0))
        return float(stats["input_i"]), float(stats["input_tp"])

    # -- execution -------------------------------------------------------
    def _run(self, args):
        proc = subprocess.run(args, capture_output=True, text=True,
                              timeout=self.timeout_s)
        if proc.returncode != 0:
            raise FfmpegError(f"{Path(args[0]).name} failed: "
                              f"{proc.stderr.strip()[-500:]}")
        return proc.stdout

    def build_args(self, job: FfmpegJob, preset: Preset,
                   src: Path, dst: Path, loudnorm_filter=None):
        args = [self.ffmpeg_bin, "-hide_banner", "-nostdin", "-y",
                "-protocol_whitelist", "file", "-i", str(src),
                "-map_metadata", "-1", "-map_chapters", "-1"]
        if preset.video_codec:
            args += ["-map", "0:v:0", "-map", "0:a:0?"]
        elif preset.audio_codec:
            args += ["-map", "0:a:0"]
        if preset.video_codec:
            vf = (f"scale={preset.width}:{preset.height}:"
                  f"force_original_aspect_ratio=decrease,"
                  f"pad={preset.width}:{preset.height}:(ow-iw)/2:(oh-ih)/2,"
                  f"fps={preset.fps},format=yuv420p")
            args += ["-vf", vf, "-c:v", preset.video_codec,
                     "-crf", str(preset.crf),
                     "-preset", preset.encoder_preset]
        else:
            args += ["-vn"]
        if preset.audio_codec:
            args += ["-c:a", preset.audio_codec]
            if preset.audio_bitrate_kbps:
                args += ["-b:a", f"{preset.audio_bitrate_kbps}k"]
            if loudnorm_filter:
                args += ["-af", loudnorm_filter]
        else:
            args += ["-an"]
        if preset.faststart:
            args += ["-movflags", "+faststart"]
        args.append(str(dst))
        return args

    _KIND_PRESETS = {
        JobKind.ENCODE: {"shorts-1080x1920", "youtube-1080p", "youtube-4k", "av1-libre"},
        JobKind.PROXY: {"proxy-540p"},
        JobKind.AUDIO: {"audio-wav"},
    }

    def run(self, job: FfmpegJob) -> FfmpegResult:
        if job.preset_id not in self._KIND_PRESETS.get(job.kind, set()):
            raise FfmpegError("kind/preset combination not allowed")
        preset = get_preset(job.preset_id)  # closed catalogue, raises
        src = self._resolve_asset(job.input_asset_id)
        src_probe = self.probe(src)
        warnings, unverified = [], []

        job_dir = self.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=False)
        dst = job_dir / f"{job.output_name}.{preset.extension}"
        start = time.monotonic()
        try:
            loudnorm_filter = None
            if preset.loudness_lufs is not None:
                if src_probe.audio_codec:
                    measured_i, measured_tp = self._measure_loudness(src)
                    if measured_i is not None and measured_i > -70:
                        loudnorm_filter = (
                            f"loudnorm=I={preset.loudness_lufs}:"
                            f"TP={preset.true_peak_dbtp}:LRA=11:"
                            f"measured_I={measured_i}:measured_TP={measured_tp}:"
                            f"linear=true")
                    else:
                        warnings.append("loudness unmeasurable, single-pass")
                        loudnorm_filter = (f"loudnorm=I={preset.loudness_lufs}:"
                                           f"TP={preset.true_peak_dbtp}:LRA=11")
                else:
                    warnings.append("no audio stream: loudnorm skipped")
            self._run(self.build_args(job, preset, src, dst, loudnorm_filter))
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # no partial accepted
            raise
        duration_ms = int((time.monotonic() - start) * 1000)
        try:
            size = dst.stat().st_size
            if size > self.max_output_bytes:
                raise FfmpegError("output exceeds size limit")
            probe = self.probe(dst)
            if preset.width and (probe.width, probe.height) != (preset.width, preset.height):
                raise FfmpegError("QA: dimensions do not match preset")
            if probe.duration_s <= 0:
                raise FfmpegError("QA: empty output")
            loudness = true_peak = None
            if preset.loudness_lufs is not None and probe.audio_codec:
                loudness, true_peak = self._measure_loudness(dst)
                if loudness is not None and abs(loudness - preset.loudness_lufs) > 2.0:
                    raise FfmpegError("QA: loudness outside tolerance")
                if true_peak is not None and preset.true_peak_dbtp is not None and true_peak > preset.true_peak_dbtp + 0.3:
                    raise FfmpegError("QA: true peak above ceiling")
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # QA failure: nothing kept
            raise
        unverified.append("visual quality not compared (no VMAF)")
        return FfmpegResult(str(dst), preset.id, preset.version, probe,
                            loudness, true_peak, duration_ms, size,
                            warnings, unverified)
