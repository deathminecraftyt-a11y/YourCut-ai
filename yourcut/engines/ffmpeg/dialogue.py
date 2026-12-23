"""Dialogue restoration (P1 parite audio) + optional dialogue leveler (P5).

Typed contract only, same confinement as ducking.py: the caller supplies
an asset id, a safe output name, bounded numeric parameters and
measurement windows -- never paths or filter strings. The asset is
resolved through the FfmpegEngine registry, intermediates live in an
isolated job directory and are deleted; only the final WAV is kept.

Chain (single FFmpeg graph, all built-in filters, no model download):
  highpass (rumble / plosive energy)
  -> bandreject notches at hum fundamental + odd harmonics (50/60 Hz)
  -> adeclick (impulsive noise: clicks, crackle)
  -> afftdn spectral noise reduction, noise tracked from the signal
     itself (no separate noise-profile selection needed)
  -> alimiter ceiling
  -> optional measured static dialogue leveler (second pass): one
     gain, capped, bringing the measured voice-window RMS (or the
     integrated LUFS when no voice window is given) to target. This
     is deliberately NOT speech-aware gain riding: a dynaudnorm
     prototype pumped cleaned pause noise by +9 dB on our synthetic
     signal, so riding waits for a speech detector; static gain
     preserves SNR exactly.

Measurements returned are taken from the actual input/output files:
RMS in a noise-only window and in a voice window, RMS in the hum band,
peak in the noise window (click evidence) and integrated LUFS, before
and after. They prove signal-level cleanup, not perceptual quality.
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
class DialogueParams:
    """Bounded restoration parameters (closed ranges, no free form)."""
    highpass_hz: float = 70.0        # rumble/plosive cut
    hum_hz: int = 50                 # 0 = off, 50 (EU) or 60 (US)
    hum_harmonics: int = 3           # odd multiples notched: f, 3f, 5f...
    declick: bool = True
    declick_threshold: float = 2.0   # adeclick threshold (lower = stronger)
    noise_reduction_db: float = 18.0  # afftdn nr; 0 disables the stage
    noise_floor_db: float = -45.0    # afftdn nf
    leveler: bool = False            # measured static gain (opt-in)
    leveler_target_rms: float = 0.16  # ~ -16 dBFS RMS dialogue
    leveler_max_gain: float = 4.0    # linear, caps how far quiet voice lifts
    ceiling: float = 0.89            # alimiter limit (~ -1 dBFS)
    debreath_strength: float = 0.0   # vague 25 : gate souffle 0..1

    def __post_init__(self):
        if self.hum_hz not in (0, 50, 60) or isinstance(self.hum_hz, bool):
            raise ValueError("hum_hz must be 0, 50 or 60")
        for name in ("declick", "leveler"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be bool")
        if (not isinstance(self.hum_harmonics, int)
                or isinstance(self.hum_harmonics, bool)
                or not 1 <= self.hum_harmonics <= 5):
            raise ValueError("hum_harmonics out of range [1, 5]")
        bounds = {
            "highpass_hz": (20.0, 150.0),
            "declick_threshold": (1.0, 20.0),
            "noise_reduction_db": (0.0, 40.0),
            "noise_floor_db": (-80.0, -20.0),
            "leveler_target_rms": (0.01, 0.5),
            "leveler_max_gain": (1.0, 10.0),
            "ceiling": (0.5, 1.0),
            "debreath_strength": (0.0, 1.0),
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
class DialogueJob:
    asset_id: str
    output_name: str
    params: DialogueParams = field(default_factory=DialogueParams)
    # Window with noise/hum/clicks but no voice, and one with voice:
    # cleanup is measured in the first, preservation in the second.
    noise_window: tuple = (0.0, 1.0)
    voice_window: tuple | None = None

    def __post_init__(self):
        validate_asset_id(self.asset_id)
        validate_safe_name(self.output_name)
        if not isinstance(self.params, DialogueParams):
            raise ValueError("params must be DialogueParams")
        object.__setattr__(self, "noise_window",
                           _validate_window(self.noise_window, "noise_window"))
        object.__setattr__(self, "voice_window",
                           _validate_window(self.voice_window, "voice_window"))


@dataclass
class DialogueResult:
    output_path: str
    probe: ProbeReport
    params: DialogueParams
    input_lufs: float | None
    output_lufs: float | None
    noise_rms_db: float | None
    cleaned_noise_rms_db: float | None
    noise_reduction_db: float | None      # > 0 means noise lowered
    voice_rms_db: float | None
    cleaned_voice_rms_db: float | None
    voice_change_db: float | None         # ~0 (or toward target if leveler)
    hum_band_rms_db: float | None
    cleaned_hum_band_rms_db: float | None
    hum_reduction_db: float | None
    noise_peak_db: float | None
    cleaned_noise_peak_db: float | None
    click_peak_reduction_db: float | None
    output_peak_db: float | None
    leveler_gain_db: float  # static gain applied (0 = off/no-op)
    duration_ms: int
    size_bytes: int
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)


class DialogueRestorer:
    """Renders a restored dialogue WAV through an existing FfmpegEngine."""

    def __init__(self, engine: FfmpegEngine):
        self.engine = engine

    # -- filter chain (built only from bounded typed params) -------------
    def _filter_chain(self, params: DialogueParams) -> str:
        stages = ["aresample=48000",
                  f"highpass=f={params.highpass_hz}:poles=2"]
        if params.hum_hz:
            for i in range(params.hum_harmonics):
                freq = params.hum_hz * (2 * i + 1)  # f, 3f, 5f...
                # Narrower Q at higher harmonics: spare voice fundamentals.
                stages.append(
                    f"bandreject=f={freq}:width_type=q:width={8 + 4 * i}")
        if params.declick:
            stages.append(
                f"adeclick=w=55:o=75:t={params.declick_threshold}")
        if params.noise_reduction_db > 0:
            stages.append(
                f"afftdn=nr={params.noise_reduction_db}"
                f":nf={params.noise_floor_db}:tn=1")
        if params.debreath_strength > 0:
            # Suppression du souffle (vague 25) : gate descendant
            # sur les passages bas niveau entre phrases ; seuil et
            # ratio dérivés bornés de la force 0..1, jamais libres.
            _thr = 0.01 + 0.09 * params.debreath_strength
            _ratio = 2.0 + 8.0 * params.debreath_strength
            stages.append(
                f"agate=threshold={_thr:.4f}:ratio={_ratio:.2f}"
                ":attack=5:release=120:range=0.05")
        stages.append(f"alimiter=limit={params.ceiling}")
        return ",".join(stages)

    # -- measurement helpers (on rendered files only) --------------------
    def _astats_db(self, path: Path, window, key, prefilter=None):
        start, duration = window
        chain = (f"{prefilter}," if prefilter else "") + (
            "astats=metadata=1:reset=0,"
            f"ametadata=print:key=lavfi.astats.Overall.{key}")
        try:
            proc = run_bounded(
                [self.engine.ffmpeg_bin, "-hide_banner", "-nostdin",
                 "-protocol_whitelist", "file",
                 "-ss", str(start), "-t", str(duration), "-i", str(path),
                 "-vn", "-map", "0:a:0", "-af", chain, "-f", "null", "-"],
                timeout_s=self.engine.timeout_s)
        except (OSError, ProcError) as exc:
            raise FfmpegError(f"level measurement failed: {exc}") from exc
        levels = re.findall(rf"{key}=(-?[\d.]+|-inf)", proc.stderr)
        if not levels:
            return None
        value = float(levels[-1])  # cumulative overall value over the window
        return value if math.isfinite(value) else None

    def _lufs(self, path: Path):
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
        value = float(json.loads(match.group(0))["input_i"])
        return value if math.isfinite(value) and value > -70 else None

    # -- render -----------------------------------------------------------
    def run(self, job: DialogueJob) -> DialogueResult:
        engine = self.engine
        src = engine._resolve_asset(job.asset_id)
        if not engine.probe(src).audio_codec:
            raise FfmpegError("dialogue asset has no audio stream")

        job_dir = engine.jobs_root / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=False)
        dst = job_dir / f"{job.output_name}.wav"
        cleaned = job_dir / "_cleaned.wav" if job.params.leveler else dst
        warnings, unverified = [], []
        start = time.monotonic()
        try:
            engine._run(
                [engine.ffmpeg_bin, "-hide_banner", "-nostdin", "-y",
                 "-protocol_whitelist", "file", "-i", str(src),
                 "-map_metadata", "-1", "-map_chapters", "-1",
                 "-map", "0:a:0", "-vn",
                 "-af", self._filter_chain(job.params),
                 "-c:a", "pcm_s16le", str(cleaned)],
                watch_files=[(cleaned, engine.max_output_bytes)])
            leveler_gain_db = 0.0
            if job.params.leveler:
                if job.voice_window is not None:
                    measured = self._astats_db(cleaned, job.voice_window,
                                                "RMS_level")
                    target_db = 20 * math.log10(
                        job.params.leveler_target_rms)
                else:
                    measured = self._lufs(cleaned)
                    target_db = -16.0  # dialogue LUFS target, no window
                if measured is None:
                    warnings.append("leveler: level unmeasurable, gain skipped")
                    cleaned.replace(dst)
                else:
                    cap = 20 * math.log10(job.params.leveler_max_gain)
                    leveler_gain_db = max(-12.0, min(cap, target_db - measured))
                    if abs(leveler_gain_db) < 0.5:
                        leveler_gain_db = 0.0
                        cleaned.replace(dst)
                    else:
                        engine._run(
                            [engine.ffmpeg_bin, "-hide_banner", "-nostdin",
                             "-y", "-protocol_whitelist", "file",
                             "-i", str(cleaned), "-map_metadata", "-1",
                             "-map", "0:a:0", "-vn",
                             "-af", f"volume={leveler_gain_db:.2f}dB,"
                                    f"alimiter=limit={job.params.ceiling}",
                             "-c:a", "pcm_s16le", str(dst)],
                            watch_files=[(dst, engine.max_output_bytes)])
                        cleaned.unlink(missing_ok=True)
            size = dst.stat().st_size
            if size > engine.max_output_bytes:
                raise FfmpegError("output exceeds size limit")
            probe = engine.probe(dst)
            if probe.duration_s <= 0 or not probe.audio_codec:
                raise FfmpegError("QA: empty or audio-less output")
            output_peak = self._astats_db(
                dst, (0.0, min(probe.duration_s, 60.0)), "Peak_level")
            ceiling_db = 20 * math.log10(job.params.ceiling)
            if output_peak is not None and output_peak > ceiling_db + 0.5:
                raise FfmpegError("QA: output peak above limiter ceiling")

            def pair(window, key="RMS_level", prefilter=None):
                before = self._astats_db(src, window, key, prefilter)
                after = self._astats_db(dst, window, key, prefilter)
                return before, after

            noise_before, noise_after = pair(job.noise_window)
            noise_reduction = (noise_before - noise_after
                               if noise_before is not None
                               and noise_after is not None else None)
            if (job.params.noise_reduction_db > 0
                    and noise_reduction is not None and noise_reduction < 3.0):
                warnings.append(
                    f"weak cleanup: noise reduction {noise_reduction:.1f} dB "
                    "< 3 dB in noise window")

            voice_before = voice_after = voice_change = None
            if job.voice_window is not None:
                voice_before, voice_after = pair(job.voice_window)
                if voice_before is not None and voice_after is not None:
                    voice_change = voice_after - voice_before
                    if not job.params.leveler and abs(voice_change) > 6.0:
                        warnings.append(
                            f"voice level changed {voice_change:.1f} dB "
                            "without leveler (over-processing?)")

            hum_before = hum_after = hum_reduction = None
            if job.params.hum_hz:
                hum_before, hum_after = pair(
                    job.noise_window,
                    prefilter=f"bandpass=f={job.params.hum_hz}"
                              ":width_type=q:width=4")
                if hum_before is not None and hum_after is not None:
                    hum_reduction = hum_before - hum_after

            peak_before, peak_after = pair(job.noise_window, "Peak_level")
            click_reduction = (peak_before - peak_after
                               if peak_before is not None
                               and peak_after is not None else None)

            input_lufs, output_lufs = self._lufs(src), self._lufs(dst)
        except Exception:
            shutil.rmtree(job_dir, ignore_errors=True)  # no partial accepted
            raise
        unverified.append("perceptual quality on real dialogue not judged "
                          "(measurements are signal-level only); no de-esser, "
                          "de-rustle or spectral repair stage yet; leveler is "
                          "static measured gain, not speech-aware riding")
        return DialogueResult(
            output_path=str(dst), probe=probe, params=job.params,
            input_lufs=input_lufs, output_lufs=output_lufs,
            noise_rms_db=noise_before, cleaned_noise_rms_db=noise_after,
            noise_reduction_db=noise_reduction,
            voice_rms_db=voice_before, cleaned_voice_rms_db=voice_after,
            voice_change_db=voice_change,
            hum_band_rms_db=hum_before, cleaned_hum_band_rms_db=hum_after,
            hum_reduction_db=hum_reduction,
            noise_peak_db=peak_before, cleaned_noise_peak_db=peak_after,
            click_peak_reduction_db=click_reduction,
            output_peak_db=output_peak, leveler_gain_db=leveler_gain_db,
            duration_ms=int((time.monotonic() - start) * 1000),
            size_bytes=size, warnings=warnings, unverified=unverified)
