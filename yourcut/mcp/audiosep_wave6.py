"""Lot wave6 AUDIO-SEP (2026-12-27) — IDs 532-536 + 653.

Séparation locale réelle DSP, non-IA (aucun modèle, aucun cloud,
aucun poids téléchargé), branchée comme ``separation_task`` de
l'outil existant ``yourcut.audio_dialogue_restore_create``
(0 nouvel outil) :

- 532/534/535/653 : masque de Wiener mid/side. La voix est
  supposée centrée (identique L/R), la musique large
  (décorrélée L/R) : la puissance du canal latéral estime la
  musique présente au centre, le masque spectral garde la part
  centrée dans la bande vocale. Stem musique = mix - voix, donc
  voix + musique reconstruit le mix exactement.
- 533 : 4 stems bandes spectrales (graves / bas-medium / aigus
  harmoniques) + percussif HPSS (médianes spectrales), étiquetés
  bandes : aucune reconnaissance d'instrument.
- 536 : composante percussive HPSS, expérimentale.

Limites honnêtes : ce n'est pas un moteur IA type Demucs ; une
voix non centrée ou une musique mono centrée dégrade la
séparation (mono refusé pour les tâches centre) ; qualité
prouvée par SDR/corrélation contre vérité terrain synthétique
dans le test du lot, pas sur musique commerciale réelle.
"""
from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path
from typing import Any

__all__ = ["TASKS", "STEREO_TASKS", "SeparationError",
           "audio_channels", "separate"]

SR = 32000
_MAX_DURATION_S = 900.0

TASKS: dict[str, dict[str, Any]] = {
    "separate_voice_music": {
        "matrix_id": 532, "stems": ("voix", "musique"),
        "label_fr": "Séparation voix/musique"},
    "separate_instruments": {
        "matrix_id": 533,
        "stems": ("graves_harmonique", "bas_medium_harmonique",
                  "aigus_harmonique", "percussif"),
        "label_fr": "Séparation des instruments (bandes)"},
    "extract_voice": {
        "matrix_id": 534, "stems": ("voix",),
        "label_fr": "Extraction de la voix"},
    "extract_music": {
        "matrix_id": 535, "stems": ("musique",),
        "label_fr": "Extraction de la musique"},
    "extract_sfx": {
        "matrix_id": 536, "stems": ("effets_percussifs",),
        "label_fr": "Extraction des effets sonores (percussif)"},
    "separate_sources": {
        "matrix_id": 653,
        "stems": ("centre", "lateral", "harmonique",
                  "percussif"),
        "label_fr": "Séparation des sources audio"},
}
STEREO_TASKS = frozenset(
    {"separate_voice_music", "extract_voice", "extract_music",
     "separate_sources"})

_LIMITS = [
    "DSP local non-IA : pas un moteur de séparation IA "
    "(Demucs/Spleeter), aucun modèle ni cloud",
    "voix supposée centrée et musique large (décorrélée L/R) "
    "pour 532/534/535/653 ; voix décentrée ou musique mono "
    "centrée = séparation dégradée",
    "533 : stems = bandes spectrales + percussif étiquetés, "
    "aucune reconnaissance d'instrument",
    "536 : effets = composante percussive HPSS, expérimental",
    "qualité prouvée sur mix synthétique à vérité terrain "
    "(SDR/corrélation du test du lot), pas sur musique "
    "commerciale réelle ni tablette",
]


class SeparationError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def audio_channels(source: Path) -> int:
    """Nombre de canaux audio (ffprobe borné), 0 si illisible."""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist",
             "file", "-select_streams", "a:0", "-show_entries",
             "stream=channels", "-of", "json", str(source)],
            capture_output=True, text=True, timeout=60)
        streams = json.loads(proc.stdout).get("streams") or []
        return int(streams[0].get("channels") or 0) if streams \
            else 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0


def _decode(source: Path, work: Path):
    import numpy as np
    wav_path = work / "source.wav"
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y",
         "-protocol_whitelist", "file", "-i", str(source),
         "-map", "0:a:0", "-vn", "-t", str(_MAX_DURATION_S),
         "-ar", str(SR), "-c:a", "pcm_s16le", str(wav_path)],
        capture_output=True, timeout=600)
    if proc.returncode != 0 or not wav_path.is_file():
        raise SeparationError(
            "media_unreadable",
            "Décodage audio ffmpeg échoué : séparation "
            "impossible, rien n'a été produit.")
    with wave.open(str(wav_path), "rb") as handle:
        channels = handle.getnchannels()
        raw = handle.readframes(handle.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float64)
    data = data.reshape(-1, channels) / 32768.0
    if len(data) < SR // 4:
        raise SeparationError(
            "media_unreadable",
            "Audio trop court (< 0,25 s) pour la séparation.")
    if channels > 2:
        data = data[:, :2]
    return data


def _stft(signal, nfft, hop):
    from scipy.signal import stft
    _, _, spec = stft(signal, fs=SR, nperseg=nfft,
                      noverlap=nfft - hop)
    return spec


def _istft(spec, length, nfft, hop):
    import numpy as np
    from scipy.signal import istft
    _, signal = istft(spec, fs=SR, nperseg=nfft,
                      noverlap=nfft - hop)
    if len(signal) < length:
        signal = np.concatenate(
            [signal, np.zeros(length - len(signal))])
    return signal[:length]


def _voice_estimate(data, strength: float):
    """Voix centrée estimée (mono) par masque de Wiener mid/side."""
    import numpy as np
    from scipy.ndimage import uniform_filter
    nfft, hop = 4096, 1024
    mid = (data[:, 0] + data[:, 1]) / 2
    side = (data[:, 0] - data[:, 1]) / 2
    spec_mid = _stft(mid, nfft, hop)
    spec_side = _stft(side, nfft, hop)
    freqs = np.fft.rfftfreq(nfft, 1 / SR)[:, None]
    band = np.clip((freqs - 60) / 120, 0, 1) * \
        np.clip((7000 - freqs) / 3000, 0, 1)
    # Musique décorrelée : E|musique au centre|^2 = E|latéral|^2.
    p_side = uniform_filter(np.abs(spec_side) ** 2,
                            size=(3, 5), mode="nearest")
    p_mid = np.abs(spec_mid) ** 2
    p_voice = np.maximum(p_mid - strength * p_side, 0) \
        * (0.1 + 0.9 * band)
    mask = p_voice / (p_voice + strength * p_side + 1e-12)
    mask = uniform_filter(mask, size=(3, 3), mode="nearest")
    return _istft(spec_mid * mask, len(data), nfft, hop)


def _hpss_masks(data):
    """Masques harmonique/percussif HPSS (médianes spectrales)."""
    import numpy as np
    from scipy.ndimage import median_filter
    nfft, hop = 1024, 128
    mono = data.mean(axis=1)
    mag = np.abs(_stft(mono, nfft, hop))
    harmonic = median_filter(mag, size=(1, 31), mode="nearest")
    percussive = median_filter(mag, size=(31, 1), mode="nearest")
    perc = percussive ** 4 / (
        harmonic ** 4 + percussive ** 4 + 1e-12)
    freqs = np.fft.rfftfreq(nfft, 1 / SR)[:, None]
    return nfft, hop, 1 - perc, perc, freqs


def _apply_masks(data, masks: dict) -> dict:
    """Applique chaque masque aux canaux (stéréo préservée)."""
    import numpy as np
    nfft, hop = 1024, 128
    specs = [_stft(data[:, ch], nfft, hop)
             for ch in range(data.shape[1])]
    out = {}
    for name, mask in masks.items():
        channels = [_istft(spec * mask, len(data), nfft, hop)
                    for spec in specs]
        if len(channels) == 1:
            channels = channels * 2
        out[name] = np.stack(channels, axis=1)
    return out


def _band_masks(data):
    import numpy as np
    _, _, harm, perc, freqs = _hpss_masks(data)

    def lowpass(fc):
        return 0.5 * (1 + np.cos(
            np.pi * np.clip((freqs - fc * 0.7) / (fc * 0.6),
                            0, 1)))
    masks = {
        "graves_harmonique": harm * lowpass(250),
        "bas_medium_harmonique":
            harm * (1 - lowpass(250)) * lowpass(2000),
        "aigus_harmonique": harm * (1 - lowpass(2000)),
        "percussif": perc,
    }
    total = sum(masks.values())
    return {name: mask / np.maximum(total, 1e-9)
            for name, mask in masks.items()}


def _center_ratio(data) -> float:
    import numpy as np
    if data.shape[1] < 2:
        return 1.0
    mid = (data[:, 0] + data[:, 1]) / 2
    side = (data[:, 0] - data[:, 1]) / 2
    return float(np.mean(mid ** 2) / max(
        np.mean(mid ** 2) + np.mean(side ** 2), 1e-12))


def _write_wav(path: Path, data) -> dict:
    import numpy as np
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    gain = 0.95 / peak if peak > 0.95 else 1.0
    pcm = np.clip(data * gain, -1, 1)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(data.shape[1])
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes((pcm * 32767).astype(np.int16).tobytes())
    return {"rms": round(float(np.sqrt(np.mean(data ** 2))), 5),
            "peak": round(peak, 4),
            "duration_s": round(len(data) / SR, 3),
            "center_ratio": round(_center_ratio(data), 4)}


def separate(source: Path, task: str, work: Path,
             strength: float = 1.5):
    """Sépare ``source`` ; renvoie (stems, measurements).

    stems : liste de (nom, chemin WAV, stats) dans ``work`` ;
    la publication dans le bundle reste à l'appelant MCP.
    """
    import numpy as np
    if task not in TASKS:
        raise SeparationError(
            "invalid_argument", f"separation_task inconnue : "
            f"{task}.")
    if not 0.5 <= float(strength) <= 2.5:
        raise SeparationError(
            "invalid_argument",
            "separation_strength : nombre de 0,5 à 2,5.")
    data = _decode(Path(source), work)
    if task in STEREO_TASKS and data.shape[1] < 2:
        raise SeparationError(
            "stereo_required",
            f"{TASKS[task]['label_fr']} : source stéréo "
            "requise (extraction du centre impossible en mono), "
            "rien n'a été produit.")
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)

    stems_data: dict[str, Any] = {}
    if task in STEREO_TASKS:
        voice = _voice_estimate(data, float(strength))
        voice_stereo = np.stack([voice, voice], axis=1)
        music = data - voice_stereo
        if task == "separate_voice_music":
            stems_data = {"voix": voice_stereo, "musique": music}
        elif task == "extract_voice":
            stems_data = {"voix": voice_stereo}
        elif task == "extract_music":
            stems_data = {"musique": music}
        else:  # separate_sources (653)
            _, _, harm, perc, _ = _hpss_masks(data)
            applied = _apply_masks(
                data, {"harmonique": harm, "percussif": perc})
            stems_data = {"centre": voice_stereo,
                          "lateral": music, **applied}
    elif task == "separate_instruments":
        stems_data = _apply_masks(data, _band_masks(data))
    else:  # extract_sfx (536)
        _, _, _, perc, _ = _hpss_masks(data)
        stems_data = _apply_masks(
            data, {"effets_percussifs": perc})

    stems = []
    for name in TASKS[task]["stems"]:
        path = work / f"stem-{name}.wav"
        stats = _write_wav(path, stems_data[name])
        stems.append((name, path, stats))

    measurements: dict[str, Any] = {
        "matrix_id": TASKS[task]["matrix_id"],
        "separation_task": task,
        "algorithm": {
            "kind": "dsp_local_non_ia", "ai_model": False,
            "cloud": False,
            "name": "masque de Wiener mid/side (centre) + "
                    "HPSS médian/bandes, STFT scipy/numpy local",
            "separate_ai_engine_present": False},
        "matrix_promotable": True,
        "promotion_note_fr": "Séparation DSP locale réelle "
                             "prouvée par SDR/corrélation "
                             "contre vérité terrain synthétique "
                             "(test du lot) ; promotion bornée "
                             "avec limites, pas un moteur IA.",
        "input": {"channels": int(data.shape[1]),
                  "sample_rate": SR,
                  "duration_s": round(len(data) / SR, 3),
                  "center_ratio": round(_center_ratio(data), 4)},
        "separation_strength": float(strength),
        "detached_artifact": True,
        "attached_to_timeline": False,
        "warnings": list(_LIMITS),
        "unverified": ["qualité sur musique commerciale "
                       "réelle", "tablette/appareil réel"],
    }
    if task in ("separate_voice_music", "separate_sources"):
        first, second = (("voix", "musique") if task
                         == "separate_voice_music"
                         else ("centre", "lateral"))
        recon = stems_data[first] + stems_data[second]
        measurements["reconstruction_error_db"] = round(
            float(10 * np.log10(
                np.mean((recon - data) ** 2)
                / max(np.mean(data ** 2), 1e-12))), 2)
        a = stems_data[first].mean(axis=1)
        b = stems_data[second].mean(axis=1)
        measurements["stem_correlation"] = round(
            float(np.corrcoef(a, b)[0, 1]), 4) \
            if np.std(a) > 0 and np.std(b) > 0 else None
    return stems, measurements
