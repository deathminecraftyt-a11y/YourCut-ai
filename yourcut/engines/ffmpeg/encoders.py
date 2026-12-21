"""Encoder routing for HEVC/AV1 (and H.264): probe, then closed candidates.

A preset declares a codec *family* and a quality intent (CRF + preset);
this module resolves it to a concrete FFmpeg encoder actually present on
the machine. Software encoders come first (deterministic output, the
existing YourCut policy); hardware encoders are only fallbacks, because
``ffmpeg -encoders`` lists them even when no GPU is usable — the engine
retries the next candidate if one fails to start. VAAPI/AMF are excluded
on purpose: they need hwupload filter graphs, which the closed-preset
contract does not allow. No free-form encoder name ever reaches FFmpeg:
candidates and their argument translation are fixed tables below.
"""
import functools
import re
from dataclasses import dataclass

from .._proc import ProcError, run_bounded

# family -> ordered candidate encoders (software first).
CANDIDATES = {
    "h264": ("libx264",),
    "hevc": ("libx265", "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox"),
    "av1": ("libsvtav1", "libaom-av1", "librav1e", "av1_nvenc", "av1_qsv"),
}

# ffprobe codec_name expected per family (QA in engine.run).
PROBE_CODEC = {"h264": "h264", "hevc": "hevc", "av1": "av1"}

# What to suggest when a family has no usable encoder (never a dead end).
_ALTERNATIVE = {
    "hevc": "use an H.264 preset (youtube-1080p) or install an FFmpeg "
            "build with libx265",
    "av1": "use an H.264 preset (youtube-1080p) or install an FFmpeg "
           "build with libsvtav1",
    "h264": "install an FFmpeg build with libx264",
}

_ENCODER_LINE = re.compile(r"^\s*[VAS.][A-Z.]{5}\s+(\S+)\s")


class EncoderUnavailable(RuntimeError):
    """No candidate encoder for the family is present on this machine."""


@dataclass(frozen=True)
class EncoderRoute:
    family: str
    encoder: str
    args: tuple  # quality arguments, already translated for this encoder
    fallback: bool  # True when not the first (preferred) candidate


def parse_encoders(text: str) -> frozenset:
    """Encoder names from ``ffmpeg -encoders`` output (pure, testable)."""
    names = set()
    for line in text.splitlines():
        match = _ENCODER_LINE.match(line)
        if match:
            names.add(match.group(1))
    return frozenset(names)


@functools.lru_cache(maxsize=8)
def available_encoders(ffmpeg_bin: str = "ffmpeg") -> frozenset:
    try:
        proc = run_bounded([ffmpeg_bin, "-hide_banner", "-encoders"],
                           timeout_s=30, max_stdout_bytes=4 * 1024**2)
    except (OSError, ProcError):
        return frozenset()
    return parse_encoders(proc.stdout) if proc.returncode == 0 else frozenset()


def _clamp(value, low, high):
    return max(low, min(high, value))


def _nvenc_preset(word):
    return {"slow": "p7", "medium": "p5", "veryfast": "p2"}.get(word, "p5")


def _quality_args(encoder, crf, preset, extension):
    """Translate the preset's CRF/preset intent to one encoder's flags."""
    tag = ("-tag:v", "hvc1") if extension in ("mp4", "mov") else ()
    if encoder in ("libx264", "libx265"):
        args = ("-crf", str(crf), "-preset", preset)
        return args + (tag if encoder == "libx265" else ())
    if encoder in ("hevc_nvenc", "av1_nvenc"):
        args = ("-cq", str(crf), "-b:v", "0",
                "-preset", _nvenc_preset(preset))
        return args + (tag if encoder == "hevc_nvenc" else ())
    if encoder in ("hevc_qsv", "av1_qsv"):
        args = ("-global_quality", str(crf))
        if preset in ("veryslow", "slower", "slow", "medium", "fast",
                      "faster", "veryfast"):
            args += ("-preset", preset)
        return args + (tag if encoder == "hevc_qsv" else ())
    if encoder == "hevc_videotoolbox":
        # -q:v is 1..100, higher is better: invert the CRF scale roughly.
        return ("-q:v", str(_clamp(100 - 2 * crf, 1, 100))) + tag
    if encoder == "libsvtav1":
        return ("-crf", str(crf), "-preset", str(_clamp(int(preset), 0, 13)))
    if encoder == "libaom-av1":
        # cpu-used 0..8 (higher = faster); SVT preset 8 -> cpu-used 4.
        return ("-crf", str(crf), "-b:v", "0",
                "-cpu-used", str(_clamp(int(preset) - 4, 0, 8)))
    if encoder == "librav1e":
        # rav1e quantizer is 0..255; CRF 30 -> qp ~102 (near its default).
        return ("-qp", str(_clamp(round(crf * 3.4), 1, 255)),
                "-speed", str(_clamp(int(preset), 0, 10)))
    raise EncoderUnavailable(f"no route table entry for {encoder!r}")


def nominal_route(family, encoder, crf, preset, extension):
    """The preset's preferred encoder, without probing (pure arg build)."""
    return EncoderRoute(family, encoder,
                        _quality_args(encoder, crf, preset, extension),
                        fallback=False)


def resolve_routes(family, crf, preset, extension, available=None,
                   ffmpeg_bin="ffmpeg"):
    """Ordered usable routes for a family, preferred encoder first.

    Raises EncoderUnavailable with a concrete alternative when the
    machine has none of the candidates (the format must explain itself
    instead of silently disappearing).
    """
    if family not in CANDIDATES:
        raise EncoderUnavailable(f"unknown codec family: {family!r}")
    if available is None:
        available = available_encoders(ffmpeg_bin)
    routes = [EncoderRoute(family, name,
                           _quality_args(name, crf, preset, extension),
                           fallback=index > 0)
              for index, name in enumerate(CANDIDATES[family])
              if name in available]
    if not routes:
        raise EncoderUnavailable(
            f"no {family} encoder on this machine "
            f"(looked for {', '.join(CANDIDATES[family])}); "
            f"{_ALTERNATIVE[family]}")
    return routes
