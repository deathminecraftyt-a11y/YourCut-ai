"""Sidechain ducking (music under voice) + loudness, measured on real output.

Typed contract only: the caller supplies asset ids, a safe output name,
bounded numeric parameters and measurement windows -- never paths or
filter strings. Inputs are resolved through the FfmpegEngine registry
(confinement to assets_root), intermediates live in an isolated job
directory under jobs_root and are deleted; only the final WAV is kept.

Pipeline (single FFmpeg graph, then loudnorm):
  music --+--> raw mix (unducked reference, for before/after LUFS)
          +--> sidechaincompress (key = voice) --> ducked music stem
                                                        + voice --> ducked mix
  ducked mix --> loudnorm 2 passes (measured) --> final WAV

Measurements returned are taken from the actual rendered files:
LUFS of music, voice, unducked mix, ducked mix (pre-loudnorm) and final
output, plus the music-stem RMS reduction inside the voice window
(and, optionally, the change inside a quiet window, which proves the
reduction is sidechain-driven rather than a plain volume cut).
"""
import json
import math
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .._proc import ProcError, run_bounded
from .engine import FfmpegEngine, FfmpegError
from .types import ProbeReport, validate_asset_id, validate_safe_name


@dataclass(frozen=True)
class DuckingParams:
    """Bounded sidechain + loudness parameters (closed ranges, no free form)."""
    threshold: float = 0.04      # linear, sidechaincompress threshold
    ratio: float = 10.0          # compression ratio
    attack_ms: float = 10.0
    release_ms: float = 300.0
    target_lufs: float = -14.0   # final integrated loudness (Shorts/YouTube)
    true_peak_dbtp: float = -1.0

    def __post_init__(self):
        bounds = {
            "threshold": (0.001, 0.5),
            "ratio": (1.0, 20.0),
            "attack_ms": (0.1, 500.0),
            "release_ms": (10.0, 3000.0),
            "target_lufs": (-40.0, -5.0),
            "true_peak_dbtp": (-9.0, 0.0),
        }
        for name, (low, high) in bounds.items():
            value = getattr(self, name)
            if (not isinstance(value, (int, float)) or isinstance(value, bool)
                    or not math.isfinite(value) or not low <= value <= high):
                raise ValueError(f"{name} out of range [{low}, {high}]")


def _validate_window(window, name):
    if window is None:
        return None
    try:
        start, duration = window
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a (start_s, duration_s) pair") from None
    for value in (start, duration):
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value)):
            raise ValueError(f"{name} must contain finite numbers")
    if start < 0 or not 0 < duration <= 60:
        raise ValueError(f"{name} out of range")
    return (float(start), float(duration))


@dataclass(frozen=True)
class DuckingJob:
    voice_asset_id: str
    music_asset_id: str
    output_name: str
    params: DuckingParams = field(default_factory=DuckingParams)
    # Window where the voice is known to be present (music reduction is
    # measured there); quiet_window, if given, is where it is absent.
    voice_window: tuple = (0.0, 1.0)
    quiet_window: tuple | None = None

    def __post_init__(self):
        validate_asset_id(self.voice_asset_id)
        validate_asset_id(self.music_asset_id)
        validate_safe_name(self.output_name)
        if not isinstance(self.params, DuckingParams):
            raise ValueError("params must be DuckingParams")
        object.__setattr__(self, "voice_window",
                           _validate_window(self.voice_window, "voice_window"))
        object.__setattr__(self, "quiet_window",
                           _validate_window(self.quiet_window, "quiet_window"))


@dataclass
class DuckingResult:
    output_path: str
    probe: ProbeReport
    params: DuckingParams
    music_lufs: float | None
    voice_lufs: float | None
    unducked_mix_lufs: float | None      # before ducking
    ducked_mix_lufs: float | None        # after ducking, before loudnorm
    final_lufs: float | None             # after ducking + loudnorm
    final_true_peak_dbtp: float | None
    music_rms_voice_window_db: float | None
    ducked_music_rms_voice_window_db: float | None
    music_reduction_db: float | None     # > 0 means music lowered under voice
    music_rms_quiet_window_db: float | None
    ducked_music_rms_quiet_window_db: float | None
    quiet_change_db: float | None        # ~0 proves no plain volume cut
    duration_ms: int
    size_bytes: int
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)


class DuckingMixer:
    """Renders a ducked voice+music mix through an existing FfmpegEngine."""

    def __init__(self, engine: FfmpegEngine):
        self.engine = engine

    # -- measurement helpers (on rendered files only) --------------------
    def _loudnorm_stats(self, path: Path):
        try:
            proc = run_bounded(
                [self.engine.ffmpeg_bin, "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file", "-i", str(path), "-vn",
                 "-map", "0:a:0", "-af", "loudnorm=print_format=json",
                 "-f", "null", "-"], timeout_s=self.engine.timeout_s)
        except (OSError, ProcError) as exc:
            raise FfmpegError(f"loudness measurement failed: {exc}") from exc
        match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", proc.stderr, re.S)
        if not match:
            return None
        stats = json.loads(match.group(0))
        return {key: float(stats[key]) for key in
                ("input_i", "input_tp", "input_lra", "input_thresh")}

    def _segment_rms_db(self, path: Path, window):
        start, duration = window
        try:
            proc = run_bounded(
                [self.engine.ffmpeg_bin, "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file",
                 "-ss", str(start), "-t", str(duration), "-i", str(path),
                 "-vn", "-map", "0:a:0",
                 "-af", "astats=metadata=1:reset=0,"
                        "ametadata=print:key=lavfi.astats.Overall.RMS_level",
                 "-f", "null", "-"], timeout_s=self.engine.timeout_s)
        except (OSError, ProcError) as exc:
            raise FfmpegError(f"RMS measurement failed: {exc}") from exc
        levels = re.findall(r"RMS_level=(-?[\d.]+|-inf)", proc.stderr)
        if not levels:
            return None
        value = float(levels[-1])  # cumulative overall RMS over the window
        return value if math.isfinite(value) else None

    # -- render -----------------------------------------------------------
    def _filter_graph(self, params: DuckingParams) -> str:
        fmt = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
        return (
            f"[0:a]{fmt},asplit=2[mus_raw][mus_duck];"
            f"[1:a]{fmt},asplit=3[voi_raw][voi_mix][voi_key];"
            "[mus_raw][voi_raw]amix=inputs=2:duration=longest:"
            "normalize=0:dropout_transition=0[raw_mix];"
            f"[mus_duck][voi_key]sidechaincompress="
            f"threshold={params.threshold}:ratio={params.ratio}:"
            f"attack={params.attack_ms}:release={params.release_ms}:"
            "makeup=1,asplit=2[ducked_stem][ducked_in];"
            "[ducked_in][voi_mix]amix=inputs=2:duration=longest:"
            "normalize=0:dropout_transition=0[ducked_mix]"
        )

    def run(self, job: DuckingJob) -> DuckingResult:
        engine = self.engine
        music_src = engine._resolve_asset(job.music_asset_id)
        voice_src = engine._resolve_asset(job.voice_asset_id)
        for label, src in (("music", music_src), ("voice", voice_src)):
            if not engine.probe(src).audio_codec:
                raise FfmpegError(f"{label} asset has no audio stream")

        job_dir = engine.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=False)
        raw_mix = job_dir / "_raw_mix.wav"
        ducked_stem = job_dir / "_ducked_music.wav"
        ducked_mix = job_dir / "_ducked_mix.wav"
        dst = job_dir / f"{job.output_name}.wav"
        warnings, unverified = [], []
        start = time.monotonic()
        try:
            engine._run(
                [engine.ffmpeg_bin, "-hide_banner", "-nostdin", "-y",
                 "-protocol_whitelist", "file",
                 "-i", str(music_src), "-i", str(voice_src),
                 "-map_metadata", "-1", "-map_chapters", "-1",
                 "-filter_complex", self._filter_graph(job.params),
                 "-map", "[raw_mix]", "-c:a", "pcm_s16le", str(raw_mix),
                 "-map", "[ducked_stem]", "-c:a", "pcm_s16le", str(ducked_stem),
                 "-map", "[ducked_mix]", "-c:a", "pcm_s16le", str(ducked_mix)],
                watch_files=[(p, engine.max_output_bytes) for p in
                             (raw_mix, ducked_stem, ducked_mix)])

            def lufs(path):
                stats = self._loudnorm_stats(path)
                return stats["input_i"] if stats else None

            music_lufs = lufs(music_src)
            voice_lufs = lufs(voice_src)
            unducked_lufs = lufs(raw_mix)
            ducked_stats = self._loudnorm_stats(ducked_mix)
            ducked_lufs = ducked_stats["input_i"] if ducked_stats else None

            music_rms = self._segment_rms_db(music_src, job.voice_window)
            ducked_rms = self._segment_rms_db(ducked_stem, job.voice_window)
            reduction = (music_rms - ducked_rms
                         if music_rms is not None and ducked_rms is not None
                         else None)
            if reduction is None:
                warnings.append("music reduction unmeasurable in voice window")
            elif reduction < 3.0:
                warnings.append(
                    f"weak ducking: music reduction {reduction:.1f} dB < 3 dB")

            quiet_music_rms = quiet_ducked_rms = quiet_change = None
            if job.quiet_window is not None:
                quiet_music_rms = self._segment_rms_db(music_src, job.quiet_window)
                quiet_ducked_rms = self._segment_rms_db(ducked_stem,
                                                        job.quiet_window)
                if quiet_music_rms is not None and quiet_ducked_rms is not None:
                    quiet_change = quiet_ducked_rms - quiet_music_rms

            # Loudnorm, measured 2nd pass on the ducked mix.
            params = job.params
            if ducked_stats and ducked_stats["input_i"] > -70:
                loudnorm = (
                    f"loudnorm=I={params.target_lufs}:TP={params.true_peak_dbtp}:"
                    f"LRA=11:measured_I={ducked_stats['input_i']}:"
                    f"measured_TP={ducked_stats['input_tp']}:"
                    f"measured_LRA={ducked_stats['input_lra']}:"
                    f"measured_thresh={ducked_stats['input_thresh']}:"
                    "linear=true,aresample=48000")
            else:
                warnings.append("ducked loudness unmeasurable, single-pass loudnorm")
                loudnorm = (f"loudnorm=I={params.target_lufs}:"
                            f"TP={params.true_peak_dbtp}:LRA=11,aresample=48000")
            engine._run(
                [engine.ffmpeg_bin, "-hide_banner", "-nostdin", "-y",
                 "-protocol_whitelist", "file", "-i", str(ducked_mix),
                 "-map_metadata", "-1", "-map", "0:a:0", "-vn",
                 "-af", loudnorm, "-c:a", "pcm_s16le", str(dst)],
                watch_files=[(dst, engine.max_output_bytes)])

            size = dst.stat().st_size
            if size > engine.max_output_bytes:
                raise FfmpegError("output exceeds size limit")
            probe = engine.probe(dst)
            if probe.duration_s <= 0 or not probe.audio_codec:
                raise FfmpegError("QA: empty or audio-less output")
            final_stats = self._loudnorm_stats(dst)
            final_lufs = final_stats["input_i"] if final_stats else None
            final_tp = final_stats["input_tp"] if final_stats else None
            if final_lufs is not None and abs(final_lufs - params.target_lufs) > 2.0:
                raise FfmpegError("QA: final loudness outside tolerance")
            if final_tp is not None and final_tp > params.true_peak_dbtp + 0.3:
                raise FfmpegError("QA: true peak above ceiling")
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # no partial accepted
            raise
        for intermediate in (raw_mix, ducked_stem, ducked_mix):
            intermediate.unlink(missing_ok=True)
        unverified.append("perceptual quality on real voice/music not judged "
                          "(measurements are signal-level only)")
        return DuckingResult(
            output_path=str(dst), probe=probe, params=job.params,
            music_lufs=music_lufs, voice_lufs=voice_lufs,
            unducked_mix_lufs=unducked_lufs, ducked_mix_lufs=ducked_lufs,
            final_lufs=final_lufs, final_true_peak_dbtp=final_tp,
            music_rms_voice_window_db=music_rms,
            ducked_music_rms_voice_window_db=ducked_rms,
            music_reduction_db=reduction,
            music_rms_quiet_window_db=quiet_music_rms,
            ducked_music_rms_quiet_window_db=quiet_ducked_rms,
            quiet_change_db=quiet_change,
            duration_ms=int((time.monotonic() - start) * 1000),
            size_bytes=size, warnings=warnings, unverified=unverified)
