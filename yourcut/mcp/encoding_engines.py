"""Lot wave47 : encodage (MATRICE 852,853,854,855,856,858,859,
860,861,862,863) branché sur les outils MCP EXISTANTS (plafond 130,
aucun nouvel outil : pas d'export_encoders_list/export_encoding_plan).

Moteur local = ffmpeg/ffprobe du poste. Présent et code branché
(render_create fps_num/fps_den + crf + encoder_preference cpu/
software, preset_create video_bitrate_mbps/bitrate_mode vbr|cbr/
passes/audio_codec/audio_bitrate_kbps/audio_sample_rate_hz) :
l'appel rend un vrai fichier sondé ffprobe. GPU (859) : aucun
encodeur matériel n'est branché dans le chemin de rendu
(_video_encoder_args = libx264/libvpx/prores_ks logiciels CPU) et
la présence d'un nom d'encodeur compilé dans ffmpeg (nvenc/qsv)
ne prouve aucun GPU utilisable : demande gpu = refus typé
``engine_unavailable`` AVANT approbation, non promouvable, aucun
fichier produit, rien téléchargé/installé.
"""
from __future__ import annotations

import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

__all__ = [
    "AUDIO_SAMPLE_RATES", "ENCODER_PREFERENCES", "MATRIX_IDS",
    "audio_sample_rate_error", "capabilities", "detect",
    "gpu_refusal_message", "hardware_refusal_message",
]

# id -> (libellé FR, outil hôte existant, paramètres branchés)
_IDS: dict[int, tuple[str, str, str]] = {
    852: ("Choix du FPS", "yourcut.render_create",
          "fps_num/fps_den"),
    853: ("Choix du débit binaire", "yourcut.preset_create",
          "video_bitrate_mbps (0,5-200) + crf render_create"),
    854: ("Débit constant", "yourcut.preset_create",
          "bitrate_mode=cbr + video_bitrate_mbps"),
    855: ("Débit variable", "yourcut.preset_create",
          "bitrate_mode=vbr (1 passe, plafond VBV) + crf"),
    856: ("Contrôle de la qualité", "yourcut.render_create",
          "crf 12-32"),
    858: ("Encodage logiciel", "yourcut.render_create",
          "encoder_preference=software (libx264 local)"),
    859: ("Encodage GPU", "yourcut.render_create",
          "encoder_preference=gpu (refus typé sans GPU branché)"),
    860: ("Encodage CPU", "yourcut.render_create",
          "encoder_preference=cpu (libx264 local)"),
    861: ("Encodage multipasse", "yourcut.preset_create",
          "passes=2 (cbr+h264, deux passes x264 réel)"),
    862: ("Encodage audio", "yourcut.preset_create",
          "audio_codec + audio_bitrate_kbps (PCM sans débit)"),
    863: ("Contrôle de la fréquence audio",
          "yourcut.preset_create", "audio_sample_rate_hz"),
}
MATRIX_IDS = tuple(_IDS)

ENCODER_PREFERENCES = ("cpu", "software", "gpu",
                       "hardware")  # lot wave2-z10 (857)

# Catalogue fermé des fréquences rendables par le mux local (-ar).
AUDIO_SAMPLE_RATES = (22050, 32000, 44100, 48000, 88200, 96000)
# Bornes réelles des encodeurs audio branchés (ffmpeg local) :
# opus = 48 kHz dans ce catalogue, mp3/eac3 <= 48 kHz.
_AUDIO_RATE_MAX = {"opus": 48000, "mp3": 48000, "eac3": 48000}


def audio_sample_rate_error(audio_codec: Any,
                            sample_rate: Any) -> Optional[str]:
    """None si (codec, fréquence) rendable, sinon message FR."""
    if isinstance(sample_rate, bool) \
            or sample_rate not in AUDIO_SAMPLE_RATES:
        return (f"audio_sample_rate_hz {sample_rate!r} hors "
                f"catalogue fermé {list(AUDIO_SAMPLE_RATES)}")
    cap = _AUDIO_RATE_MAX.get(audio_codec)
    if cap and sample_rate > cap:
        return (f"audio_sample_rate_hz={sample_rate} incompatible "
                f"avec audio_codec={audio_codec} (max {cap} Hz "
                f"pour cet encodeur ; aac/pcm acceptent 96000)")
    return None


@lru_cache(maxsize=1)
def _ffmpeg_encoders() -> frozenset:
    exe = shutil.which("ffmpeg")
    if not exe:
        return frozenset()
    try:
        proc = subprocess.run(
            [exe, "-hide_banner", "-encoders"],
            capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    names = set()
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 6 \
                and parts[0][0] in "VAS":
            names.add(parts[1])
    return frozenset(names)


def _gpu_device_present() -> bool:
    """GPU mesuré sur la machine, jamais déduit des encodeurs
    compilés : nœud /dev/dri ou nvidia-smi présent."""
    dri = Path("/dev/dri")
    if dri.is_dir() and any(dri.iterdir()):
        return True
    return shutil.which("nvidia-smi") is not None


def detect(matrix_id: int) -> dict[str, Any]:
    label, host, params = _IDS[matrix_id]
    ffmpeg = shutil.which("ffmpeg") is not None
    ffprobe = shutil.which("ffprobe") is not None
    encoders = _ffmpeg_encoders()
    if matrix_id == 859:
        present = _gpu_device_present()
        # Même un GPU présent ne rend pas promouvable : aucun
        # encodeur matériel n'est branché/prouvé dans le rendu.
        code_wired = False
        evidence = {
            "gpu_device_present": present,
            "hw_encoders_compiled_in_ffmpeg": sorted(
                e for e in encoders
                if any(k in e for k in
                       ("nvenc", "qsv", "videotoolbox", "vaapi"))),
            "hw_encoder_wired_in_render": False,
            # Lot wave6 GPU : table fermée engines/ffmpeg branchée
            # (h264/hevc/av1 nvenc/qsv + videotoolbox, sondée avant
            # usage), mais le chemin render_create reste libx264 ;
            # détection réelle complète via system_capability_list
            # include_gpu_wave6=true.
            "hw_encoders_wired_in_closed_table": [
                "h264_nvenc", "h264_qsv", "h264_videotoolbox",
                "hevc_nvenc", "hevc_qsv", "hevc_videotoolbox",
                "av1_nvenc", "av1_qsv"],
            "detection_tool_fr": "yourcut.system_capability_list "
                                 "include_gpu_wave6=true",
            "note_fr": "Un encodeur compilé (nvenc/qsv) ne prouve "
                       "aucun GPU utilisable ; VAAPI/AMF détectés "
                       "mais exclus du rendu (hwupload).",
        }
        provisioning = ("GPU réel (NVENC/QSV/VideoToolbox) + "
                        "branchement encodeur matériel dans "
                        "render_create + preuve vitesse/qualité "
                        "vs CPU, fallback logiciel annoncé")
    else:
        present = bool(ffmpeg and ffprobe and "libx264" in encoders)
        code_wired = True
        evidence = {
            "ffmpeg_present": ffmpeg, "ffprobe_present": ffprobe,
            "libx264_present": "libx264" in encoders,
            "aac_present": "aac" in encoders,
            "pcm_s24le_present": "pcm_s24le" in encoders,
        }
        provisioning = "ffmpeg/ffprobe locaux avec libx264"
    return {
        "matrix_id": matrix_id,
        "label_fr": label,
        "host_tool": host,
        "params": params,
        "engine_kind": "moteur_separe",
        "engine_present": present,
        "code_wired": code_wired,
        "promotable": bool(present and code_wired),
        "provisioning_fr": provisioning,
        "evidence": evidence,
    }


def capabilities() -> list[dict[str, Any]]:
    return [detect(matrix_id) for matrix_id in MATRIX_IDS]


def hardware_refusal_message() -> str:
    """Lot wave2-z10 (857) : même honnêteté que 859."""
    state = detect(859)
    return (
        "Encodage matériel (MATRICE 857, "
        "encoder_preference=hardware) : aucun encodeur matériel "
        "(NVENC/QSV/VideoToolbox/VAAPI) branché ni prouvé dans le "
        "rendu local et GPU mesuré "
        f"présent={state['evidence']['gpu_device_present']} sur "
        "cette machine — refus typé engine_unavailable, non "
        "promouvable en parité. Fallback local réel mesuré : "
        "encoder_preference=cpu (libx264). Rien n'est exécuté ni "
        "installé, aucune approbation demandée pour une action "
        "impossible.")


def gpu_refusal_message() -> str:
    state = detect(859)
    return (
        "Encodage GPU (MATRICE 859, encoder_preference=gpu) : "
        "aucun encodeur matériel branché dans le rendu local et "
        f"GPU mesuré présent={state['evidence']['gpu_device_present']} "
        "sur cette machine — refus typé engine_unavailable, non "
        "promouvable en parité. Requis : "
        f"{state['provisioning_fr']}. Rien n'est exécuté, rendu, "
        "téléchargé ni installé, aucune approbation n'est demandée "
        "pour une action impossible ; encoder_preference=cpu ou "
        "software rend en libx264 local (858/860). État mesuré : "
        "voir yourcut.system_capability_list (encoding_engines).")
