"""Pure stdlib logic for export encoding choices (agent 098, ids 854-862).

No shell, paths, encoder binaries or secrets: closed vocabularies only,
mirroring FilmCraft ExportSettings (BitrateMode/HardwareEncoding) and the
FFmpeg encoder routing tables. Host/MCP layer performs the actual encode
after approval; this module only validates and resolves a plan.
Critic-loop notes: CRF/CQP must not carry a target bitrate (quality-driven),
multipass is H.264 VBR-2-pass only (HEVC/AV1 rejected upstream), PCM audio
must not carry a bitrate, hardware/GPU choice never invents an encoder
outside the closed candidate table and falls back explicitly.
"""
from __future__ import annotations

RATE_MODES = ("cbr", "vbr1Pass", "vbr2Pass", "crf", "cqp")
# family -> ordered candidates, software (CPU) first, as in engines/ffmpeg.
CANDIDATES = {
    "h264": ("libx264",),
    "hevc": ("libx265", "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox"),
    "av1": ("libsvtav1", "libaom-av1", "librav1e", "av1_nvenc", "av1_qsv"),
}
HARDWARE = frozenset({"hevc_nvenc", "hevc_qsv", "hevc_videotoolbox",
                      "av1_nvenc", "av1_qsv"})
AUDIO_CODECS = ("aac", "libopus", "pcm_s24le", "flac")
SAMPLE_RATES = (44100, 48000, 96000)


def validate_rate_control(mode: str, *, bitrate_kbps=None, crf=None,
                          family: str = "h264") -> dict:
    """854 CBR / 855 VBR / 856 quality (CRF-CQP) / 861 multipass."""
    if mode not in RATE_MODES:
        raise ValueError(f"bitrateMode inconnu: {mode!r}")
    if family not in CANDIDATES:
        raise ValueError(f"famille inconnue: {family!r}")
    if mode in ("cbr", "vbr1Pass", "vbr2Pass"):
        if not isinstance(bitrate_kbps, int) or not 100 <= bitrate_kbps <= 200_000:
            raise ValueError("bitrate_kbps entier 100..200000 requis (CBR/VBR)")
        if mode == "vbr2Pass" and family != "h264":
            raise ValueError("multipasse VBR 2 passes: H.264 uniquement")
        return {"mode": mode, "bitrate_kbps": bitrate_kbps,
                "passes": 2 if mode == "vbr2Pass" else 1}
    # crf / cqp: quality-driven, a target bitrate would contradict it.
    if bitrate_kbps is not None:
        raise ValueError("CRF/CQP: pas de debit cible (qualite constante)")
    q = 23 if crf is None else crf
    if not isinstance(q, (int, float)) or not 0 <= q <= 51:
        raise ValueError("crf/qp 0..51")
    return {"mode": mode, "quality": q, "passes": 1}


def quality_label(crf: float) -> str:
    """856: human label for a CRF value (lower = better)."""
    if not 0 <= crf <= 51:
        raise ValueError("crf 0..51")
    return ("sans perte" if crf == 0 else "tres haute" if crf <= 18
            else "haute" if crf <= 23 else "moyenne" if crf <= 28
            else "basse")


def resolve_encoder(family: str, available, *, preference: str = "software") -> dict:
    """857 hardware / 858 software / 859 GPU / 860 CPU.

    preference: 'software'|'cpu' (deterministic, default), 'hardware'|'gpu'
    (hardware first, explicit fallback), 'auto' (table order).
    Never returns an encoder outside CANDIDATES[family] or not available.
    """
    if family not in CANDIDATES:
        raise ValueError(f"famille inconnue: {family!r}")
    if preference not in ("software", "cpu", "hardware", "gpu", "auto"):
        raise ValueError(f"preference inconnue: {preference!r}")
    usable = [e for e in CANDIDATES[family] if e in set(available)]
    if not usable:
        raise ValueError(f"aucun encodeur {family} disponible: "
                         f"{', '.join(CANDIDATES[family])}")
    if preference in ("hardware", "gpu"):
        ordered = [e for e in usable if e in HARDWARE] + \
                  [e for e in usable if e not in HARDWARE]
    else:  # software/cpu/auto: table order is already software-first
        ordered = usable
    chosen = ordered[0]
    return {"family": family, "encoder": chosen,
            "hardware": chosen in HARDWARE,
            "fallback": (preference in ("hardware", "gpu")) != (chosen in HARDWARE)
                        and preference != "auto",
            "candidates": ordered}


def validate_audio(codec: str, *, bitrate_kbps=None,
                   sample_rate_hz: int = 48000, channels: int = 2) -> dict:
    """862: audio encoding plan (AAC/Opus compressed, PCM/FLAC lossless)."""
    if codec not in AUDIO_CODECS:
        raise ValueError(f"codec audio inconnu: {codec!r}")
    if sample_rate_hz not in SAMPLE_RATES:
        raise ValueError(f"sample_rate_hz: {SAMPLE_RATES}")
    if channels not in (1, 2, 6):
        raise ValueError("channels: 1, 2 ou 6")
    if codec in ("pcm_s24le", "flac"):
        if bitrate_kbps is not None:
            raise ValueError("PCM/FLAC sans perte: pas de debit cible")
        return {"codec": codec, "lossless": True,
                "sample_rate_hz": sample_rate_hz, "channels": channels}
    b = 192 if bitrate_kbps is None else bitrate_kbps
    if not isinstance(b, int) or not 32 <= b <= 512:
        raise ValueError("debit audio 32..512 kbps")
    return {"codec": codec, "lossless": False, "bitrate_kbps": b,
            "sample_rate_hz": sample_rate_hz, "channels": channels}


def estimate_size_mb(duration_s: float, video_kbps: int,
                     audio_kbps: int = 0) -> float:
    """Rough CBR/VBR-target size estimate; refuses nonsense inputs."""
    if duration_s <= 0 or video_kbps <= 0 or audio_kbps < 0:
        raise ValueError("duree/debits positifs requis")
    return round((video_kbps + audio_kbps) * duration_s / 8 / 1000, 3)


def validate_tool_call(tool: str, preset_id: str) -> dict:
    allowed = {"yourcut.render_create", "yourcut.export_encoding_plan",
               "yourcut.export_encoders_list"}
    if tool not in allowed:
        raise ValueError("unknown tool")
    if not preset_id or any(c in preset_id for c in "/\\.."):
        raise ValueError("invalid preset_id")
    return {"tool": tool, "preset_id": preset_id}
