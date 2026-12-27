"""Lot wave2-z09 (2026-12-27) — IDs 532, 533, 534, 535, 536,
557, 559, 560, 569, 570, 608, 609, 624, 625, 626, 627, 628,
629, 643, 653, 663, fallback local réel sans modèle externe.

Branchés SANS nouvel outil, comme opérations ``ai_operation`` de
l'outil existant ``yourcut.publish_metadata_generate``. Noms
``*_local`` distincts quand l'opération sémantique d'origine
reste un refus moteur séparé (624/627/629/643, lot 43 inchangé) :
le fallback ne prétend pas être le moteur IA.

Réels et mesurés, honnêtement non-IA (aucun cloud/compte/poids) :
- 532/534/535 séparation spectrale STFT numpy : masque de
  cohérence centre (voix souvent centrée) x bande vocale,
  résidu = musique ; reconstruction mesurée.
- 533 quatre stems par bandes + percussif HPSS (médianes
  spectrales), étiquetés bandes, pas instruments reconnus.
- 536 effets = composante percussive HPSS ; 653 sources =
  harmonique/percussif/centre/latéral.
- 560 diarisation : VAD énergie + regroupement k-means de
  spectres moyens éphémères (aucun template biométrique stocké,
  aucune identité nominative).
- 569 sous-titres depuis les cues du projet (sinon squelette
  VAD) en SRT/VTT ; 570 squelette VAD automatique horodaté
  « [parole à transcrire] » ; 663 plan agent + QA cues + SRT.
- 608 doublage : dictionnaire FR->EN local (couverture mesurée)
  + voix flite ffmpeg prédéfinie, calée sur la durée, mixée
  sur la vidéo (original baissé) ; aucun clonage de voix.
- 624 candidats visage = régions couleur peau (YCbCr) +
  composantes connexes, boîtes annotées, pas de confirmation.
- 627 régions saillantes par écart au fond des bords +
  composantes connexes, sans étiquette sémantique.
- 629 activité = frame-diff mesuré classé statique/lent/rapide,
  pas d'action sémantique reconnue.
- 643 remplissage par diffusion (Laplace itératif) dans la
  boîte fournie, extérieur inchangé mesuré, non génératif.

Bloqués honnêtes (hors ce module, refus existants re-vérifiés
par le test z09) : 557/559 transcription/reconnaissance
(faster-whisper absent, ``captions_generate`` refuse
``engine_unavailable``), 609 lip-sync (y02), 625 reconnaissance
des personnes (biométrie/RGPD), 626 émotions (lot 43).
628 mouvements déjà prouvé (lot 33), re-vérifié par le test.

``promotable_fallback_local=True``, ``matrix_promotable=False`` :
la promotion matrice comme moteur IA reste à l'intégrateur.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable, Mapping

__all__ = ["OPERATIONS", "LocalFallbackError",
           "validate_operation", "execute_operation"]

_AUDIO = ("audio", "video")
OPERATIONS: dict[str, dict[str, Any]] = {
    "audio_separate_voice_music": {
        "matrix_id": 532, "kinds": _AUDIO,
        "label_fr": "Séparation voix/musique",
        "algorithm": "masque spectral STFT cohérence centre x "
                     "bande vocale, résidu musique (non-IA)"},
    "audio_separate_instruments": {
        "matrix_id": 533, "kinds": _AUDIO,
        "label_fr": "Séparation des instruments",
        "algorithm": "4 stems bandes spectrales + percussif "
                     "HPSS médian (non-IA, bandes étiquetées)"},
    "audio_extract_voice": {
        "matrix_id": 534, "kinds": _AUDIO,
        "label_fr": "Extraction de la voix",
        "algorithm": "stem voix du masque centre/bande vocale "
                     "(non-IA)"},
    "audio_extract_music": {
        "matrix_id": 535, "kinds": _AUDIO,
        "label_fr": "Extraction de la musique",
        "algorithm": "résidu spectral après retrait du masque "
                     "voix (non-IA)"},
    "audio_extract_sfx": {
        "matrix_id": 536, "kinds": _AUDIO,
        "label_fr": "Extraction des effets sonores",
        "algorithm": "composante percussive HPSS médiane "
                     "spectrale (non-IA, expérimental)"},
    "speaker_diarize_local": {
        "matrix_id": 560, "kinds": _AUDIO,
        "label_fr": "Identification des locuteurs",
        "algorithm": "VAD énergie + k-means spectres moyens "
                     "éphémères, diarisation sans identité "
                     "(non-IA, aucun template stocké)"},
    "captions_generate_local": {
        "matrix_id": 569, "kinds": _AUDIO,
        "label_fr": "Génération de sous-titres",
        "algorithm": "cues du projet exportées SRT/VTT, sinon "
                     "squelette VAD horodaté (non-IA)"},
    "captions_auto_local": {
        "matrix_id": 570, "kinds": _AUDIO,
        "label_fr": "Sous-titres automatiques",
        "algorithm": "VAD énergie, cues horodatées à "
                     "transcrire (non-IA, aucun mot inventé)"},
    "ai_dubbing_create": {
        "matrix_id": 608, "kinds": _AUDIO,
        "label_fr": "Doublage automatique",
        "algorithm": "dictionnaire FR->EN local + voix flite "
                     "ffmpeg calée/mixée (non-IA, aucun "
                     "clonage)"},
    "face_candidates_local": {
        "matrix_id": 624, "kinds": ("image", "video"),
        "label_fr": "Détection des visages",
        "algorithm": "régions couleur peau YCbCr + composantes "
                     "connexes, candidats annotés (non-IA)"},
    "objects_regions_local": {
        "matrix_id": 627, "kinds": ("image", "video"),
        "label_fr": "Détection des objets",
        "algorithm": "régions saillantes écart au fond + "
                     "composantes connexes (non-IA, sans "
                     "étiquette)"},
    "actions_activity_local": {
        "matrix_id": 629, "kinds": ("video",),
        "label_fr": "Détection des actions",
        "algorithm": "frame-diff mesuré classé par niveau "
                     "d'activité (non-IA, pas d'action "
                     "sémantique)"},
    "generative_fill_local": {
        "matrix_id": 643, "kinds": ("image", "video"),
        "label_fr": "Remplissage génératif",
        "algorithm": "inpainting par diffusion de Laplace "
                     "dans la boîte fournie (non génératif)"},
    "audio_separate_sources": {
        "matrix_id": 653, "kinds": _AUDIO,
        "label_fr": "Séparation des sources audio",
        "algorithm": "stems harmonique/percussif/centre/"
                     "latéral STFT+HPSS (non-IA)"},
    "agent_captions_plan": {
        "matrix_id": 663, "kinds": _AUDIO,
        "label_fr": "Agent sous-titres",
        "algorithm": "plan local cues/VAD + QA caractères/s + "
                     "SRT (non-IA)"},
}

_SR = 16000
_MAX_S = 30.0
_TICKS = 254_016_000_000


class LocalFallbackError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(message: str) -> LocalFallbackError:
    return LocalFallbackError("invalid_argument", message)


def _doc_cues(doc: Mapping) -> list[dict]:
    cues = []
    for track in doc.get("captions") or []:
        if not isinstance(track, dict):
            continue
        for cue in track.get("cues") or []:
            if not isinstance(cue, dict) or not cue.get("text"):
                continue
            start = float(cue.get("start_ticks") or 0) / _TICKS
            end = float(cue.get("end_ticks") or 0) / _TICKS
            cues.append({"text": str(cue["text"]).strip(),
                         "start_s": round(start, 3),
                         "end_s": round(max(end, start + 0.1), 3)})
    cues.sort(key=lambda c: c["start_s"])
    return cues


def validate_operation(params: dict, doc: Mapping,
                       resolve: Callable, probe: Callable) -> dict:
    op = params["ai_operation"]
    meta = OPERATIONS[op]
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise LocalFallbackError(
            "engine_unavailable",
            f"{op} : ffmpeg/ffprobe absent, fallback local "
            "impossible sur cette machine.")
    asset_id = params.get("asset_id")
    if not asset_id:
        raise _invalid(f"{op} : asset_id requis.")
    assets: dict[str, Any] = {
        "source": resolve(asset_id, meta["kinds"])}
    info = probe(assets["source"][2])
    assets["probe"] = info
    frozen: dict[str, Any] = {
        "source_kind": assets["source"][0].get("kind"),
        "source_duration_s": round(
            float(info.duration_s or 0.0), 3),
        "window_s": round(min(float(info.duration_s or _MAX_S),
                              _MAX_S), 3)}
    if op == "speaker_diarize_local":
        limit = params.get("limit") or 2
        if not 1 <= int(limit) <= 4:
            raise _invalid(
                "speaker_diarize_local : limit (locuteurs) "
                "hors [1, 4].")
        frozen["speakers"] = int(limit)
    if op == "generative_fill_local":
        box = [params.get(k) for k in
               ("box_x", "box_y", "box_w", "box_h")]
        if any(v is None for v in box):
            raise _invalid(
                "generative_fill_local : box_x/box_y/box_w/"
                "box_h requis (zone à remplir fournie).")
        frozen["box"] = [int(v) for v in box]
    if op == "ai_dubbing_create":
        source_lang = params.get("source_language") or "fr"
        target_lang = params.get("target_language") or "en"
        text = (params.get("text") or "").strip()
        if not text:
            text = " ".join(c["text"] for c in _doc_cues(doc))
        if not text:
            raise _invalid(
                "ai_dubbing_create : text requis ou cues "
                "présentes dans le projet (aucune transcription "
                "inventée).")
        if len(text) > 2000:
            raise _invalid("ai_dubbing_create : text > 2000.")
        if target_lang != "en" or source_lang not in ("fr", "en"):
            raise LocalFallbackError(
                "separate_engine_unavailable",
                "ai_dubbing_create (matrice 608) : voix locale "
                "flite anglaise seulement ; doublage vers "
                f"{target_lang} = moteur séparé absent. "
                "[non_promouvable pour cette cible]")
        if not _has_flite():
            raise LocalFallbackError(
                "engine_unavailable",
                "ai_dubbing_create : filtre flite ffmpeg "
                "absent, doublage local impossible.")
        frozen.update({"text": text,
                       "source_language": source_lang,
                       "target_language": target_lang})
    params["z09_frozen"] = frozen
    return assets


def _has_flite() -> bool:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-filters"],
                          capture_output=True, text=True,
                          timeout=30)
    return " flite " in proc.stdout


def _ffmpeg(args: list[str], *, timeout: int = 600) -> bytes:
    proc = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *args],
        capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise LocalFallbackError(
            "engine_failed",
            "ffmpeg a échoué : "
            + proc.stderr.decode("utf-8", "replace")[-400:])
    return proc.stdout


# --- Audio : décodage, STFT, masques ---------------------------

def _decode_audio(source: Path, work: Path, window_s: float):
    import numpy as np
    wav_path = work / "source.wav"
    _ffmpeg(["-t", f"{window_s:.3f}", "-i", str(source),
             "-vn", "-ac", "2", "-ar", str(_SR),
             "-c:a", "pcm_s16le", str(wav_path)])
    with wave.open(str(wav_path), "rb") as handle:
        channels = handle.getnchannels()
        raw = handle.readframes(handle.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float64)
    data = data.reshape(-1, channels) / 32768.0
    if data.shape[0] < _SR // 4:
        raise LocalFallbackError(
            "media_unreadable",
            "Audio trop court/illisible pour l'analyse locale.")
    return data


def _stft(signal, nfft=1024, hop=256):
    from scipy.signal import stft
    _, _, spec = stft(signal, fs=_SR, nperseg=nfft,
                      noverlap=nfft - hop)
    return spec


def _istft(spec, length, nfft=1024, hop=256):
    from scipy.signal import istft
    _, signal = istft(spec, fs=_SR, nperseg=nfft,
                      noverlap=nfft - hop)
    if len(signal) < length:
        import numpy as np
        signal = np.concatenate(
            [signal, np.zeros(length - len(signal))])
    return signal[:length]


def _masks(data):
    """Masques spectraux partagés (voix/musique/HPSS/bandes)."""
    import numpy as np
    from scipy.ndimage import median_filter
    specs = [_stft(data[:, ch]) for ch in range(data.shape[1])]
    mags = [np.abs(s) for s in specs]
    freqs = np.fft.rfftfreq(1024, 1 / _SR)[:, None]
    # Poids bande vocale doux : 80 Hz -> 300 Hz -> 3400 -> 6000.
    band = np.clip((freqs - 60) / 240, 0, 1) * \
        np.clip((6000 - freqs) / 2600, 0, 1)
    if data.shape[1] == 2:
        mid = _stft((data[:, 0] + data[:, 1]) / 2)
        side = _stft((data[:, 0] - data[:, 1]) / 2)
        center = np.abs(mid) ** 2 / (
            np.abs(mid) ** 2 + np.abs(side) ** 2 + 1e-12)
    else:
        center = np.ones_like(mags[0])
    voice = center * (0.15 + 0.85 * band)
    voice = voice / np.maximum(voice + (1 - voice), 1e-12)
    mono_mag = sum(mags) / len(mags)
    harmonic = median_filter(mono_mag, size=(1, 9),
                             mode="nearest")
    percussive = median_filter(mono_mag, size=(9, 1),
                               mode="nearest")
    perc = percussive ** 2 / (
        harmonic ** 2 + percussive ** 2 + 1e-12)
    return specs, {"voice": voice, "music": 1 - voice,
                   "percussive": perc, "harmonic": 1 - perc,
                   "center": center, "lateral": 1 - center,
                   "freqs": freqs[:, 0]}


def _apply_mask(specs, mask, length):
    import numpy as np
    channels = [_istft(spec * mask, length) for spec in specs]
    return np.stack(channels, axis=1)


def _write_wav(path: Path, data) -> dict:
    import numpy as np
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    gain = 0.95 / peak if peak > 0.95 else 1.0
    pcm = np.clip(data * gain, -1, 1)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(data.shape[1])
        out.setsampwidth(2)
        out.setframerate(_SR)
        out.writeframes(
            (pcm * 32767).astype(np.int16).tobytes())
    mono = data.mean(axis=1)
    if data.shape[1] == 2:
        mid = (data[:, 0] + data[:, 1]) / 2
        side = (data[:, 0] - data[:, 1]) / 2
        center_ratio = float(np.mean(mid ** 2) / max(
            np.mean(mid ** 2) + np.mean(side ** 2), 1e-12))
    else:
        center_ratio = 1.0
    return {"rms": round(float(np.sqrt(np.mean(mono ** 2))), 5),
            "peak": round(peak, 4),
            "duration_s": round(len(data) / _SR, 3),
            "center_ratio": round(center_ratio, 4)}


def _stem_defs(op: str, masks: dict) -> list[tuple[str, Any]]:
    import numpy as np
    freqs = masks["freqs"][:, None]
    harm, perc = masks["harmonic"], masks["percussive"]
    if op in ("audio_separate_voice_music",):
        return [("voix", masks["voice"]),
                ("musique", masks["music"])]
    if op == "audio_extract_voice":
        return [("voix", masks["voice"])]
    if op == "audio_extract_music":
        return [("musique", masks["music"])]
    if op == "audio_extract_sfx":
        return [("effets_percussifs", perc)]
    if op == "audio_separate_instruments":
        return [
            ("graves_harmonique", harm * (freqs < 250)),
            ("bas_medium_harmonique",
             harm * ((freqs >= 250) & (freqs < 2000))),
            ("aigus_harmonique", harm * (freqs >= 2000)),
            ("percussif", perc)]
    # 653 sources
    return [("harmonique", harm), ("percussif", perc),
            ("centre", masks["center"]),
            ("lateral", masks["lateral"])]


# --- VAD / diarisation / captions ------------------------------

def _vad_segments(data) -> list[dict]:
    import numpy as np
    mono = data.mean(axis=1)
    frame, hop = int(0.025 * _SR), int(0.010 * _SR)
    rms = np.array([
        np.sqrt(np.mean(mono[i:i + frame] ** 2))
        for i in range(0, max(1, len(mono) - frame), hop)])
    low, high = np.percentile(rms, 15), np.percentile(rms, 90)
    threshold = math.sqrt(max(low, 1e-6) * max(high, 1e-6))
    active = rms > threshold
    segments, start = [], None
    for i, flag in enumerate(active):
        if flag and start is None:
            start = i
        if not flag and start is not None:
            segments.append([start * hop / _SR, i * hop / _SR])
            start = None
    if start is not None:
        segments.append([start * hop / _SR, len(mono) / _SR])
    merged: list[list[float]] = []
    for seg in segments:
        if merged and seg[0] - merged[-1][1] < 0.45:
            merged[-1][1] = seg[1]
        else:
            merged.append(seg)
    return [{"start_s": round(s, 3), "end_s": round(e, 3)}
            for s, e in merged if e - s >= 0.3]


def _srt(cues: list[dict]) -> str:
    def stamp(seconds: float) -> str:
        ms = int(round(max(0.0, seconds) * 1000))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
    return "\n".join(
        f"{i}\n{stamp(c['start_s'])} --> {stamp(c['end_s'])}\n"
        f"{c['text']}\n" for i, c in enumerate(cues, 1))


def _vtt(cues: list[dict]) -> str:
    body = _srt(cues).replace(",", ".")
    lines = [ln for ln in body.splitlines()
             if not ln.strip().isdigit()]
    return "WEBVTT\n\n" + "\n".join(lines)


def _captions_qa(cues: list[dict]) -> dict:
    cps = [len(c["text"]) / max(c["end_s"] - c["start_s"], 0.1)
           for c in cues]
    return {"cues": len(cues),
            "max_chars_per_s": round(max(cps), 2) if cps else 0,
            "cues_over_20_cps": sum(1 for v in cps if v > 20),
            "coverage_s": round(sum(
                c["end_s"] - c["start_s"] for c in cues), 3)}


# --- Image / vidéo ---------------------------------------------

def _frame_image(source: Path, kind: str, work: Path,
                 at_s: float = 0.5):
    from PIL import Image
    if kind == "image":
        with Image.open(source) as img:
            return img.convert("RGB").copy()
    out = work / "frame.png"
    _ffmpeg(["-ss", f"{at_s:.3f}", "-i", str(source),
             "-frames:v", "1", str(out)])
    with Image.open(out) as img:
        return img.convert("RGB").copy()


def _components(mask, min_area_ratio=0.002):
    import numpy as np
    from scipy import ndimage
    labeled, count = ndimage.label(mask)
    height, width = mask.shape
    regions = []
    for idx in range(1, count + 1):
        ys, xs = np.where(labeled == idx)
        area = len(xs)
        if area < min_area_ratio * width * height:
            continue
        box = {"x": int(xs.min()), "y": int(ys.min()),
               "w": int(xs.max() - xs.min() + 1),
               "h": int(ys.max() - ys.min() + 1)}
        regions.append({
            "box": box, "area_px": int(area),
            "area_ratio": round(area / (width * height), 4),
            "fill_ratio": round(area / (box["w"] * box["h"]), 3),
            "centroid": [round(float(xs.mean()), 1),
                         round(float(ys.mean()), 1)]})
    regions.sort(key=lambda r: -r["area_px"])
    return regions


def _annotated(img, regions, work: Path, name: str) -> Path:
    from PIL import ImageDraw
    out_img = img.copy()
    draw = ImageDraw.Draw(out_img)
    for region in regions:
        b = region["box"]
        draw.rectangle([b["x"], b["y"], b["x"] + b["w"],
                        b["y"] + b["h"]], outline=(255, 220, 0),
                       width=3)
    path = work / name
    out_img.save(path)
    return path


def _result(op: str, artifacts: list[dict], payload: dict,
            limits: list[str]) -> dict:
    meta = OPERATIONS[op]
    return {
        "ai_operation": op,
        "matrix_id": meta["matrix_id"],
        "algorithm": {"kind": "deterministe_local_non_ia",
                      "name": meta["algorithm"],
                      "cloud": False, "llm": False,
                      "separate_ai_engine_present": False},
        "fallback_local_reel": True,
        "promotable_fallback_local": True,
        "matrix_promotable": False,
        "promotion_note_fr": "Fallback local réel prouvé par "
                             "appel MCP ; ne pas promouvoir "
                             "l'ID matrice comme moteur IA/"
                             "séparé sans vrai moteur "
                             "provisionné et prouvé.",
        "artifact": artifacts[0] if artifacts else None,
        "artifacts": artifacts,
        "result": payload,
        "limits_fr": limits,
        "published": False,
    }


_AUDIO_OPS = {op for op, m in OPERATIONS.items()
              if m["kinds"] == _AUDIO}


def execute_operation(params: dict, bundle: Path, doc: dict,
                      assets: dict, work: Path,
                      publish: Callable) -> dict:
    import numpy as np
    op = params["ai_operation"]
    frozen = params.get("z09_frozen") or {}
    source = assets["source"][2]
    kind = frozen.get("source_kind")
    window = float(frozen.get("window_s") or _MAX_S)
    artifacts: list[dict] = []
    payload: dict[str, Any] = {}
    limits: list[str] = []

    def pub(path, art_kind, fmt, measurements=None):
        artifacts.append(publish(
            path, art_kind, fmt,
            {"matrix_id": OPERATIONS[op]["matrix_id"],
             **(measurements or {})}))

    if op in _AUDIO_OPS and op != "ai_dubbing_create":
        data = _decode_audio(source, work, window)
        payload["source"] = {
            "duration_s": round(len(data) / _SR, 3),
            "channels": int(data.shape[1]),
            "rms": round(float(np.sqrt(
                np.mean(data.mean(axis=1) ** 2))), 5)}

    if op in ("audio_separate_voice_music",
              "audio_separate_instruments", "audio_extract_voice",
              "audio_extract_music", "audio_extract_sfx",
              "audio_separate_sources"):
        specs, masks = _masks(data)
        stems, rebuilt = [], np.zeros_like(data)
        for name, mask in _stem_defs(op, masks):
            stem = _apply_mask(specs, mask, len(data))
            if op in ("audio_separate_voice_music",
                      "audio_separate_instruments") or \
                    name in ("harmonique", "percussif"):
                rebuilt = rebuilt + stem
            path = work / f"stem_{name}.wav"
            stats = _write_wav(path, stem)
            stems.append({"name": name, **stats})
            pub(path, f"local_stem_{name}", "wav", stats)
        if len(stems) > 1:
            payload["reconstruction_rel_error"] = round(float(
                np.sqrt(np.mean((rebuilt - data) ** 2)) / max(
                    np.sqrt(np.mean(data ** 2)), 1e-9)), 5)
        payload["stems"] = stems
        limits = ["Séparation spectrale classique (masques "
                  "STFT/HPSS) : fuites entre stems possibles, "
                  "aucun modèle de séparation IA ; stems "
                  "étiquetés par bande/position, instruments "
                  "non reconnus sémantiquement."]

    elif op == "speaker_diarize_local":
        segments = _vad_segments(data)
        if not segments:
            raise LocalFallbackError(
                "media_unreadable",
                "speaker_diarize_local : aucun segment de "
                "parole détecté (VAD énergie).")
        mono = data.mean(axis=1)
        # Spectre moyen log par sous-segment de 0,25 s (éphémère).
        points, owners = [], []
        edges = np.geomspace(80, 4000, 17)
        for seg_idx, seg in enumerate(segments):
            t = seg["start_s"]
            while t + 0.25 <= seg["end_s"] + 1e-6:
                chunk = mono[int(t * _SR):int((t + 0.25) * _SR)]
                spectrum = np.abs(np.fft.rfft(
                    chunk * np.hanning(len(chunk))))
                freqs = np.fft.rfftfreq(len(chunk), 1 / _SR)
                feat = []
                for lo, hi in zip(edges[:-1], edges[1:]):
                    band = spectrum[(freqs >= lo) & (freqs < hi)]
                    feat.append(math.log(
                        float(np.mean(band)) + 1e-6))
                feat = np.array(feat)
                points.append(feat - feat.mean())
                owners.append(seg_idx)
                t += 0.25
        points = np.array(points)
        k = min(int(frozen.get("speakers") or 2), len(points))
        centroids = [points[0]]
        while len(centroids) < k:
            dists = np.min([np.sum((points - c) ** 2, axis=1)
                            for c in centroids], axis=0)
            centroids.append(points[int(np.argmax(dists))])
        centroids = np.array(centroids)
        labels = np.zeros(len(points), dtype=int)
        for _ in range(50):
            dist = np.array([np.sum((points - c) ** 2, axis=1)
                             for c in centroids]).T
            new_labels = np.argmin(dist, axis=1)
            if np.array_equal(new_labels, labels):
                break
            labels = new_labels
            for j in range(k):
                if np.any(labels == j):
                    centroids[j] = points[labels == j].mean(axis=0)
        out_segments = []
        for seg_idx, seg in enumerate(segments):
            votes = [int(labels[i]) for i, owner
                     in enumerate(owners) if owner == seg_idx]
            speaker = max(set(votes), key=votes.count) \
                if votes else 0
            out_segments.append({**seg,
                                 "speaker": f"LOCUTEUR_{speaker + 1}"})
        distance = 0.0
        if k >= 2:
            distance = float(np.linalg.norm(
                centroids[0] - centroids[1]))
        payload.update({
            "segments": out_segments, "speakers": k,
            "centroid_distance": round(distance, 3),
            "biometric_template_stored": False,
            "identity_fr": "étiquettes LOCUTEUR_n seulement, "
                           "aucune identité nominative"})
        path = work / "diarisation.json"
        path.write_text(json.dumps(payload, ensure_ascii=False,
                                   indent=2), encoding="utf-8")
        pub(path, "local_diarization", "json",
            {"speakers": k, "segments": len(out_segments)})
        limits = ["Diarisation spectrale classique : regroupe "
                  "des voix au timbre proche, erreurs possibles "
                  "si voix similaires/bruit ; aucun template "
                  "biométrique conservé, pas d'identification."]

    elif op in ("captions_generate_local", "captions_auto_local",
                "agent_captions_plan"):
        doc_cues = _doc_cues(doc)
        vad = _vad_segments(data)
        if op == "captions_auto_local" or not doc_cues:
            cues = [{**seg, "text": "[parole à transcrire]"}
                    for seg in vad]
            text_source = ("squelette VAD horodaté, texte à "
                           "transcrire (aucun mot inventé)")
        else:
            cues = doc_cues
            text_source = "cues déjà présentes dans le projet"
        if not cues:
            raise LocalFallbackError(
                "media_unreadable",
                f"{op} : ni cues projet ni parole VAD détectée.")
        payload.update({"cues": len(cues), "cue_list": cues,
                        "text_source_fr": text_source,
                        "vad_segments": vad,
                        "qa": _captions_qa(cues)})
        srt_path = work / "sous_titres.srt"
        srt_path.write_text(_srt(cues), encoding="utf-8")
        pub(srt_path, "local_captions_srt", "srt",
            {"cues": len(cues)})
        if op == "captions_generate_local":
            vtt_path = work / "sous_titres.vtt"
            vtt_path.write_text(_vtt(cues), encoding="utf-8")
            pub(vtt_path, "local_captions_vtt", "vtt",
                {"cues": len(cues)})
        if op == "agent_captions_plan":
            payload["plan_steps_fr"] = [
                "1. Lire les cues du projet ou détecter la "
                "parole (VAD énergie).",
                "2. Horodater chaque cue et mesurer "
                "caractères/seconde.",
                "3. Signaler les cues > 20 caractères/s à "
                "raccourcir ou scinder.",
                "4. Exporter le SRT ; brancher faster-whisper "
                "provisionné pour le texte automatique réel."]
            plan_path = work / "plan_agent_captions.json"
            plan_path.write_text(json.dumps(
                {"plan_steps_fr": payload["plan_steps_fr"],
                 "qa": payload["qa"], "cues": cues},
                ensure_ascii=False, indent=2), encoding="utf-8")
            pub(plan_path, "local_captions_plan", "json",
                {"cues": len(cues)})
        limits = ["Aucune transcription automatique sans "
                  "faster-whisper provisionné : texte des cues "
                  "du projet ou squelette VAD à compléter, "
                  "jamais de mots inventés."]

    elif op == "ai_dubbing_create":
        from yourcut.mcp.ai_local_lot33 import _translate
        text = frozen["text"]
        if frozen["source_language"] == "en":
            translated, stats = text, {"coverage": 1.0,
                                       "tokens": len(text.split()),
                                       "known": len(text.split())}
        else:
            translated, stats = _translate(text, "fr", "en")
        spoken = translated.replace("[", "").replace("?]", "")
        txt_path = work / "doublage.txt"
        txt_path.write_text(spoken, encoding="utf-8")
        voice_wav = work / "voix_flite.wav"
        _ffmpeg(["-f", "lavfi", "-i",
                 f"flite=textfile={txt_path}:voice=slt",
                 "-ar", str(_SR), "-ac", "1", str(voice_wav)])
        voice = _decode_audio(voice_wav, work, _MAX_S)
        voice_duration = len(voice) / _SR
        target = max(1.0, min(window, _MAX_S))
        tempo = max(0.5, min(2.0, voice_duration / target))
        payload.update({
            "source_text": text, "dubbed_text": translated,
            "translation_coverage": stats["coverage"],
            "voice": "flite:slt (prédéfinie, aucun clonage)",
            "voice_duration_s": round(voice_duration, 3),
            "atempo": round(tempo, 3)})
        if kind == "video":
            produced = work / "video_doublee.mp4"
            _ffmpeg([
                "-t", f"{target:.3f}", "-i", str(source),
                "-i", str(voice_wav),
                "-filter_complex",
                f"[0:a]volume=0.12[orig];"
                f"[1:a]atempo={tempo:.3f},apad[dub];"
                f"[orig][dub]amix=inputs=2:duration=first[a]",
                "-map", "0:v", "-map", "[a]",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-t", f"{target:.3f}",
                str(produced)])
            fmt, art_kind = "mp4", "local_dubbed_video"
        else:
            produced = work / "audio_double.wav"
            _ffmpeg([
                "-t", f"{target:.3f}", "-i", str(source),
                "-i", str(voice_wav),
                "-filter_complex",
                f"[0:a]volume=0.12[orig];"
                f"[1:a]atempo={tempo:.3f},apad[dub];"
                f"[orig][dub]amix=inputs=2:duration=first[a]",
                "-map", "[a]", "-ar", str(_SR),
                str(produced)])
            fmt, art_kind = "wav", "local_dubbed_audio"
        dubbed = _decode_audio(produced, work, _MAX_S)
        payload["dubbed_rms"] = round(float(np.sqrt(
            np.mean(dubbed.mean(axis=1) ** 2))), 5)
        payload["output"] = {
            "duration_s": round(len(dubbed) / _SR, 3),
            "format": fmt}
        pub(produced, art_kind, fmt,
            {"duration_s": payload["output"]["duration_s"]})
        limits = ["Doublage dictionnaire FR->EN borné "
                  "(couverture mesurée, mots inconnus marqués) "
                  "+ voix flite anglaise prédéfinie : aucune "
                  "transcription, traduction IA, préservation "
                  "ni synchronisation labiale."]

    elif op in ("face_candidates_local", "objects_regions_local"):
        img = _frame_image(source, kind, work,
                           at_s=min(0.5, window / 2))
        arr = np.asarray(img).astype(np.float64)
        if op == "face_candidates_local":
            r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
            cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b
            cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b
            mask = (cb >= 77) & (cb <= 127) & (cr >= 133) & \
                (cr <= 173) & (r > 95) & (r > g) & (r > b)
            regions = [reg for reg in _components(mask)
                       if 0.4 <= reg["box"]["w"] /
                       max(reg["box"]["h"], 1) <= 2.5]
            payload["candidates"] = regions[:20]
            payload["mask_ratio"] = round(
                float(mask.mean()), 4)
            limits = ["Candidats par couleur de peau classique : "
                      "faux positifs/négatifs fréquents selon "
                      "lumière et carnations, aucune "
                      "confirmation de visage ni identité."]
            name = "candidats_visage.png"
        else:
            border = np.concatenate([
                arr[0].reshape(-1, 3), arr[-1].reshape(-1, 3),
                arr[:, 0], arr[:, -1]])
            background = np.median(border, axis=0)
            distance = np.sqrt(np.sum(
                (arr - background) ** 2, axis=2))
            mask = distance > 45
            regions = _components(mask, min_area_ratio=0.003)
            payload["regions"] = regions[:30]
            payload["background_rgb"] = [
                round(float(v), 1) for v in background]
            payload["mask_ratio"] = round(
                float(mask.mean()), 4)
            limits = ["Régions saillantes par écart au fond des "
                      "bords : aucun objet reconnu ni étiqueté "
                      "sémantiquement."]
            name = "regions_objets.png"
        payload["image"] = {"width": img.size[0],
                            "height": img.size[1]}
        annotated = _annotated(img, regions[:20], work, name)
        pub(annotated, f"local_{op}", "png",
            {"regions": len(regions)})

    elif op == "actions_activity_local":
        raw = _ffmpeg([
            "-t", f"{min(window, 20.0):.3f}", "-i", str(source),
            "-vf", "fps=5,scale=160:90,format=gray",
            "-f", "rawvideo", "-"])
        frame_size = 160 * 90
        count = len(raw) // frame_size
        if count < 3:
            raise LocalFallbackError(
                "media_unreadable",
                "actions_activity_local : trop peu d'images.")
        frames = np.frombuffer(
            raw[:count * frame_size], dtype=np.uint8
        ).reshape(count, 90, 160).astype(np.float64) / 255.0
        diffs = np.mean(np.abs(np.diff(frames, axis=0)),
                        axis=(1, 2))
        centroids = []
        for i in range(count - 1):
            diff = np.abs(frames[i + 1] - frames[i])
            total = diff.sum()
            if total > 1e-9:
                ys, xs = np.mgrid[0:90, 0:160]
                centroids.append([float((diff * xs).sum() / total),
                                  float((diff * ys).sum() / total)])
            else:
                centroids.append([80.0, 45.0])
        travel = float(np.sum(np.linalg.norm(
            np.diff(np.array(centroids), axis=0), axis=1))) \
            if len(centroids) > 1 else 0.0
        segments = []
        for i, value in enumerate(diffs):
            label = ("statique" if value < 0.002 else
                     "mouvement_lent" if value < 0.02 else
                     "mouvement_rapide")
            start_s, end_s = i / 5, (i + 1) / 5
            if segments and segments[-1]["activity"] == label:
                segments[-1]["end_s"] = round(end_s, 3)
            else:
                segments.append({"start_s": round(start_s, 3),
                                 "end_s": round(end_s, 3),
                                 "activity": label})
        payload.update({
            "frames_analyzed": int(count),
            "mean_motion": round(float(diffs.mean()), 5),
            "max_motion": round(float(diffs.max()), 5),
            "centroid_travel_px": round(travel, 1),
            "segments": segments})
        path = work / "activite.json"
        path.write_text(json.dumps(payload, ensure_ascii=False,
                                   indent=2), encoding="utf-8")
        pub(path, "local_activity", "json",
            {"mean_motion": payload["mean_motion"]})
        limits = ["Niveaux d'activité par frame-diff mesuré : "
                  "aucune action sémantique (courir, danser…) "
                  "reconnue sans modèle d'actions."]

    elif op == "generative_fill_local":
        img = _frame_image(source, kind, work,
                           at_s=min(0.5, window / 2))
        arr = np.asarray(img).astype(np.float64)
        x, y, w, h = frozen["box"]
        height, width = arr.shape[:2]
        if x < 0 or y < 0 or x + w > width or y + h > height:
            raise _invalid(
                f"generative_fill_local : boîte {frozen['box']} "
                f"hors image {width}x{height}.")
        filled = arr.copy()
        region = filled[y:y + h, x:x + w]
        # Initialisation : moyenne des bords, puis diffusion.
        border_mean = np.concatenate([
            arr[max(y - 1, 0), x:x + w],
            arr[min(y + h, height - 1), x:x + w],
            arr[y:y + h, max(x - 1, 0)],
            arr[y:y + h, min(x + w, width - 1)]]).mean(axis=0)
        region[:] = border_mean
        for _ in range(400):
            padded = np.pad(filled, ((1, 1), (1, 1), (0, 0)),
                            mode="edge")
            avg = (padded[:-2, 1:-1] + padded[2:, 1:-1] +
                   padded[1:-1, :-2] + padded[1:-1, 2:]) / 4
            filled[y:y + h, x:x + w] = avg[y:y + h, x:x + w]
        from PIL import Image
        produced = work / "remplissage_diffusion.png"
        Image.fromarray(np.clip(filled, 0, 255).astype(
            np.uint8)).save(produced)
        inside = np.abs(filled[y:y + h, x:x + w] -
                        arr[y:y + h, x:x + w]).mean()
        outside_mask = np.ones(arr.shape[:2], dtype=bool)
        outside_mask[y:y + h, x:x + w] = False
        outside = np.abs(filled - arr)[outside_mask].mean()
        payload.update({
            "box": {"x": x, "y": y, "w": w, "h": h},
            "inside_mean_abs_diff": round(float(inside), 3),
            "outside_mean_abs_diff": round(float(outside), 6),
            "iterations": 400})
        pub(produced, "local_diffusion_fill", "png",
            {"inside_mean_abs_diff":
             payload["inside_mean_abs_diff"]})
        limits = ["Remplissage par diffusion des pixels "
                  "voisins : aucun contenu généré, textures/"
                  "objets non reconstruits."]

    report = work / "rapport_z09.json"
    report.write_text(json.dumps(
        {"ai_operation": op,
         "matrix_id": OPERATIONS[op]["matrix_id"],
         "algorithm": OPERATIONS[op]["algorithm"],
         "result": payload, "limits_fr": limits},
        ensure_ascii=False, indent=2), encoding="utf-8")
    pub(report, "local_fallback_report", "json")
    return _result(op, artifacts, payload, limits)
