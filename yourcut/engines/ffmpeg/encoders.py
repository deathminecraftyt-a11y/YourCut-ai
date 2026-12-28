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
    # Lot wave6 GPU (1107/1109) : h264 matériel décidé et branché
    # dans la table fermée après le logiciel (nvenc/qsv/
    # videotoolbox), sondé avant tout usage preference=hardware.
    "h264": ("libx264", "h264_nvenc", "h264_qsv",
             "h264_videotoolbox"),
    "hevc": ("libx265", "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox"),
    "av1": ("libsvtav1", "libaom-av1", "librav1e", "av1_nvenc", "av1_qsv"),
}

# ffprobe codec_name expected per family (QA in engine.run).
PROBE_CODEC = {"h264": "h264", "hevc": "hevc", "av1": "av1"}

# Hardware candidates inside the closed table above. Listed by
# ``ffmpeg -encoders`` does NOT mean usable (no GPU/driver): only a
# real opening probe (probe_usable) proves it. preference="hardware"
# with no usable candidate is a typed refusal, never a silent
# software fallback. VAAPI/AMF stay excluded (hwupload graphs).
HARDWARE_ENCODERS = frozenset({
    "h264_nvenc", "h264_qsv", "h264_videotoolbox",
    "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox",
    "av1_nvenc", "av1_qsv",
})

_ALL_CANDIDATES = frozenset(
    name for names in CANDIDATES.values() for name in names)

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

    code = "encoder_unavailable"


class HardwareEncoderUnavailable(EncoderUnavailable):
    """Hardware encoding was explicitly requested but no hardware
    encoder in the closed table proved usable on this machine
    (listed != usable). Never a silent software fallback."""

    code = "hardware_encoder_unavailable"


@dataclass(frozen=True)
class EncoderRoute:
    family: str
    encoder: str
    args: tuple  # quality arguments, already translated for this encoder
    fallback: bool  # True when not the first (preferred) candidate
    hardware: bool = False  # True for HARDWARE_ENCODERS members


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


def _probe_reason(stderr: str) -> str:
    """One short honest reason from ffmpeg stderr, paths stripped."""
    lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    picked = ""
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("error", "cannot", "failed",
                                  "no such", "invalid", "not found")):
            picked = ln
            break
    if not picked and lines:
        picked = lines[-1]
    picked = re.sub(r"(?:[A-Za-z]:)?(?:/[\w.\-]+)+", "<chemin>", picked)
    picked = re.sub(r"\s*@\s*0x[0-9a-fA-F]+", "", picked)
    return picked[:160]


@functools.lru_cache(maxsize=32)
def probe_usable(encoder: str, ffmpeg_bin: str = "ffmpeg"):
    """Real opening probe: encode 3 tiny lavfi frames to null.

    Returns (True, "") only when ffmpeg actually encoded with this
    encoder; otherwise (False, short reason). Closed table only: a
    free-form encoder name is refused, never passed to ffmpeg.
    """
    if encoder not in _ALL_CANDIDATES:
        return (False, "encodeur hors table fermée, refusé")
    try:
        proc = run_bounded(
            [ffmpeg_bin, "-hide_banner", "-nostdin",
             "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10",
             "-frames:v", "3", "-pix_fmt", "yuv420p",
             "-c:v", encoder, "-f", "null", "-"],
            timeout_s=15, max_stdout_bytes=1024**2,
            max_stderr_bytes=1024**2)
    except (OSError, ProcError) as exc:
        return (False, f"sonde impossible : {type(exc).__name__}"[:160])
    if proc.returncode == 0:
        return (True, "")
    return (False, _probe_reason(proc.stderr)
            or f"ffmpeg rc={proc.returncode}")


def encoder_report(ffmpeg_bin: str = "ffmpeg", available=None,
                   probe=None) -> dict:
    """Per-family listed vs usable report (listed != usable).

    ``hardware_proven`` is True only when a hardware encoder really
    encoded during its probe. ``probe`` is injectable for tests:
    callable(encoder) -> (usable: bool, reason: str).
    """
    if available is None:
        available = available_encoders(ffmpeg_bin)
    if probe is None:
        probe = lambda name: probe_usable(name, ffmpeg_bin)  # noqa: E731
    families = {}
    hardware_proven = False
    for family, names in CANDIDATES.items():
        rows = []
        for name in names:
            listed = name in available
            if listed:
                usable, reason = probe(name)
            else:
                usable, reason = False, "non listé par ffmpeg -encoders"
            hardware = name in HARDWARE_ENCODERS
            if hardware and usable:
                hardware_proven = True
            rows.append({"encoder": name, "hardware": hardware,
                         "listed": listed, "usable": bool(usable),
                         "reason": "" if usable else str(reason)[:160]})
        families[family] = rows
    return {
        "families": families,
        "hardware_proven": hardware_proven,
        "note_fr": "Listé par ffmpeg -encoders ne veut pas dire GPU "
                   "utilisable : seul usable=true (sonde d'ouverture "
                   "réelle, 3 frames encodées) le prouve.",
    }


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
    if encoder in ("h264_nvenc", "hevc_nvenc", "av1_nvenc"):
        args = ("-cq", str(crf), "-b:v", "0",
                "-preset", _nvenc_preset(preset))
        return args + (tag if encoder == "hevc_nvenc" else ())
    if encoder in ("h264_qsv", "hevc_qsv", "av1_qsv"):
        args = ("-global_quality", str(crf))
        if preset in ("veryslow", "slower", "slow", "medium", "fast",
                      "faster", "veryfast"):
            args += ("-preset", preset)
        return args + (tag if encoder == "hevc_qsv" else ())
    if encoder in ("h264_videotoolbox", "hevc_videotoolbox"):
        # -q:v is 1..100, higher is better: invert the CRF scale roughly.
        return ("-q:v", str(_clamp(100 - 2 * crf, 1, 100))) + (
            tag if encoder == "hevc_videotoolbox" else ())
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
                        fallback=False,
                        hardware=encoder in HARDWARE_ENCODERS)


def resolve_routes(family, crf, preset, extension, available=None,
                   ffmpeg_bin="ffmpeg", preference="auto", probe=None):
    """Ordered routes for a family, preferred encoder first.

    preference:
    - "auto" (default, legacy): software first, hardware fallbacks
      listed after; the engine retries the next route if one fails
      to start, and ``route.fallback``/``route.hardware`` announce it.
    - "software": software candidates only, no hardware route.
    - "hardware": hardware candidates only, each proven by a real
      opening probe (``probe`` injectable for tests). If none proves
      usable, raises HardwareEncoderUnavailable naming what was
      listed and why the probe failed — never a silent software
      fallback when hardware was explicitly requested.

    Raises EncoderUnavailable with a concrete alternative when the
    machine has none of the candidates (the format must explain itself
    instead of silently disappearing).
    """
    if family not in CANDIDATES:
        raise EncoderUnavailable(f"unknown codec family: {family!r}")
    if preference not in ("auto", "software", "hardware"):
        raise EncoderUnavailable(
            f"unknown encoder preference: {preference!r} "
            "(auto|software|hardware)")
    if available is None:
        available = available_encoders(ffmpeg_bin)
    if preference == "hardware":
        if probe is None:
            probe = lambda name: probe_usable(name, ffmpeg_bin)  # noqa: E731
        hw_names = [n for n in CANDIDATES[family]
                    if n in HARDWARE_ENCODERS]
        usable, refusals = [], []
        for name in hw_names:
            if name not in available:
                refusals.append(f"{name} non listé")
                continue
            ok, reason = probe(name)
            if ok:
                usable.append(name)
            else:
                refusals.append(
                    f"{name} listé mais inutilisable : {reason}")
        if not usable:
            detail = ("; ".join(refusals) if refusals else
                      f"aucun encodeur matériel {family} dans la "
                      "table fermée")
            raise HardwareEncoderUnavailable(
                f"encodage matériel {family} demandé mais aucun "
                f"encodeur matériel utilisable sur cette machine "
                f"({detail}) ; aucun repli logiciel silencieux. "
                f"Alternative : preference=auto ou software, ou "
                f"{_ALTERNATIVE[family]}")
        return [EncoderRoute(family, name,
                             _quality_args(name, crf, preset, extension),
                             fallback=index > 0, hardware=True)
                for index, name in enumerate(usable)]
    routes = [EncoderRoute(family, name,
                           _quality_args(name, crf, preset, extension),
                           fallback=index > 0,
                           hardware=name in HARDWARE_ENCODERS)
              for index, name in enumerate(CANDIDATES[family])
              if name in available
              and (preference == "auto"
                   or name not in HARDWARE_ENCODERS)]
    if not routes:
        raise EncoderUnavailable(
            f"no {family} encoder on this machine "
            f"(looked for {', '.join(CANDIDATES[family])}); "
            f"{_ALTERNATIVE[family]}")
    return routes
