"""Lot wave6 transcription (2026-12-27) — IDs 557, 559, 560,
569, 570, 663, 608, 1305.

Vérification réelle des moteurs locaux sur cette machine :
aucun moteur ASR présent (faster_whisper/whisper/vosk/torch/
ctranslate2/transformers absents, aucun binaire whisper/vosk,
aucun poids, aucun YOURCUT_CAPTIONS_* provisionné, ffmpeg sans
filtre whisper). Rien n'est installé (lourd) ni envoyé au cloud.

Donc : la transcription AUTOMATIQUE (557/559/569/570 en mode
``captions``) reste un refus typé ``engine_unavailable`` avant
approbation, non promue. Ce module prouve le pipeline complet
depuis une transcription FOURNIE (segments horodatés + locuteurs
optionnels, fournis par l'utilisateur/l'IA) branché sur l'outil
existant ``yourcut.captions_generate`` mode=supplied_transcript
(0 nouvel outil) :

- 1305 fournisseurs : registre de fournisseurs mesuré
  (supplied disponible ; faster-whisper/whisper.cpp/vosk locaux
  détectés honnêtement ; externe BYOK refusé sans consentement
  hôte, aucun envoi audio, aucune clé en paramètre MCP).
- 557/559 : transcript normalisé depuis les segments fournis,
  étiqueté ``automatic=false`` — jamais promu automatique.
- 560 : locuteurs fournis agrégés (temps de parole, parts,
  changements) ; aucune identification biométrique.
- 569/570 : cues découpées (locuteur, ponctuation, longueur,
  durée), mots interpolés étiquetés estimés, SRT + VTT + QA
  mesurés (chevauchements, caractères/s, couverture).
- 663 : plan agent sous-titres (étapes faites/restantes, QA,
  opérations caption.set à approuver, relecture humaine).
- 608 : doublage depuis la transcription fournie : dictionnaire
  FR->EN local (couverture mesurée) + voix flite prédéfinie par
  segment, retardée à son timecode, mixée sur l'original baissé,
  RMS/durée mesurés. Aucun clonage, aucune sync labiale.

``matrix_promotable=False`` pour les 8 IDs : le pipeline fourni
est prouvé, l'automatique ne l'est pas sans moteur provisionné.
"""
from __future__ import annotations

import importlib.util
import math
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Mapping

__all__ = ["TranscriptionError", "TASK_IDS", "detect_providers",
           "validate_supplied", "build_pipeline", "render_srt",
           "render_vtt", "dub_supplied", "flite_available"]

TASK_IDS = {"transcribe": 557, "speech_recognize": 559,
            "speaker_identify": 560, "captions_generate": 569,
            "captions_auto": 570, "agent_captions": 663,
            "ai_dubbing": 608, "provider_integration": 1305}
_SPEAKER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\- ]{0,63}$")
_SR = 16000


class TranscriptionError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _invalid(msg: str) -> TranscriptionError:
    return TranscriptionError("invalid_argument", msg)


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def detect_providers(model: str = "small") -> list[dict]:
    """État mesuré des fournisseurs de transcription (1305)."""
    python_bin = os.environ.get("YOURCUT_CAPTIONS_PYTHON")
    model_dir = os.environ.get("YOURCUT_CAPTIONS_MODEL_DIR")
    fw_provisioned = bool(
        python_bin and Path(python_bin).is_file()
        and model_dir and Path(model_dir).is_dir())
    whisper_bin = shutil.which("whisper-cli") or \
        shutil.which("whisper.cpp") or shutil.which("whisper")
    vosk_bin = shutil.which("vosk-transcriber")
    return [
        {"provider": "supplied", "kind": "transcription_fournie",
         "available": True, "automatic": False, "cloud": False,
         "detail_fr": "Segments horodatés fournis par "
                      "l'utilisateur/l'IA ; pipeline "
                      "sous-titres/doublage local complet."},
        {"provider": "faster_whisper_local", "kind": "asr_local",
         "available": fw_provisioned, "automatic": True,
         "cloud": False,
         "module_present": _module_present("faster_whisper"),
         "provisioned": fw_provisioned, "model": model,
         "detail_fr": "Exige YOURCUT_CAPTIONS_PYTHON (venv "
                      "faster-whisper hôte) + "
                      "YOURCUT_CAPTIONS_MODEL_DIR (poids "
                      "locaux) ; rien n'est téléchargé."},
        {"provider": "whisper_cpp", "kind": "asr_local",
         "available": bool(whisper_bin), "automatic": True,
         "cloud": False, "binary": whisper_bin,
         "detail_fr": "Binaire whisper.cpp détecté sur PATH "
                      "seulement ; poids ggml non vérifiés."},
        {"provider": "vosk_local", "kind": "asr_local",
         "available": bool(vosk_bin) or _module_present("vosk"),
         "automatic": True, "cloud": False, "binary": vosk_bin,
         "module_present": _module_present("vosk"),
         "detail_fr": "Vosk local détecté seulement ; modèle "
                      "de langue non vérifié."},
        {"provider": "external_byok", "kind": "asr_externe",
         "available": False, "automatic": True, "cloud": True,
         "detail_fr": "Fournisseur externe : refusé sans "
                      "consentement d'envoi audio + clé "
                      "provisionnés par l'hôte hors MCP ; "
                      "aucune clé acceptée en paramètre, "
                      "aucun audio envoyé par ce lot."},
    ]


def validate_supplied(params: Mapping[str, Any],
                      duration_ms: int) -> list[dict]:
    """Valide fournisseur + segments avant approbation."""
    provider = params.get("transcription_provider") or "supplied"
    providers = {p["provider"]: p for p in detect_providers(
        params.get("model") or "small")}
    if provider not in providers:
        raise _invalid(f"transcription_provider inconnu : "
                       f"{provider}")
    if provider != "supplied":
        info = providers[provider]
        raise TranscriptionError(
            "engine_unavailable",
            f"Fournisseur {provider} non disponible sur cette "
            f"machine (available=false mesuré) : "
            f"{info['detail_fr']} Transcription automatique "
            f"non promue ; fournir transcript_segments avec "
            f"transcription_provider=supplied, ou provisionner "
            f"le moteur côté hôte. Aucun cloud contacté.")
    segments = params.get("transcript_segments")
    if not isinstance(segments, list) or not segments:
        raise _invalid("mode=supplied_transcript : "
                       "transcript_segments requis (liste non "
                       "vide de segments horodatés fournis).")
    if len(segments) > 2000:
        raise _invalid("transcript_segments > 2000 segments.")
    out, prev_end = [], -1
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            raise _invalid(f"segment {i} : objet requis.")
        start, end = seg.get("start_ms"), seg.get("end_ms")
        text = str(seg.get("text") or "").strip()
        speaker = str(seg.get("speaker") or "LOCUTEUR_1").strip()
        if not isinstance(start, int) or not isinstance(end, int) \
                or start < 0 or end <= start:
            raise _invalid(f"segment {i} : start_ms/end_ms "
                           f"entiers avec 0 <= start < end "
                           f"requis.")
        if start < prev_end:
            raise _invalid(f"segment {i} : chevauchement ou "
                           f"désordre (start {start} < fin "
                           f"précédente {prev_end}).")
        if duration_ms and end > duration_ms + 500:
            raise _invalid(f"segment {i} : end_ms {end} au-delà "
                           f"de la durée média mesurée "
                           f"{duration_ms} ms (+500 tolérance).")
        if not text or len(text) > 2000:
            raise _invalid(f"segment {i} : text non vide "
                           f"(<= 2000 caractères) requis.")
        if not _SPEAKER.match(speaker):
            raise _invalid(f"segment {i} : speaker invalide "
                           f"(lettres/chiffres/._- espace, "
                           f"<= 64).")
        prev_end = end
        out.append({"start_ms": start, "end_ms": end,
                    "text": " ".join(text.split()),
                    "speaker": speaker})
    if params.get("task") == "ai_dubbing" or \
            params.get("dubbing_target_language"):
        if (params.get("language") or "fr").split("-")[0] != "fr":
            raise TranscriptionError(
                "engine_unavailable",
                "Doublage local dictionnaire : source fr "
                "seulement (cible en, voix flite anglaise).")
        if not flite_available():
            raise TranscriptionError(
                "engine_unavailable",
                "Doublage : filtre flite absent de ffmpeg sur "
                "cette machine ; aucun cloud.")
    return out


def flite_available() -> bool:
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-filters"],
            capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return " flite " in proc.stdout


def _words_of(seg: dict) -> list[dict]:
    """Mots interpolés proportionnellement (estimés, étiquetés)."""
    tokens = seg["text"].split()
    total = sum(len(t) + 1 for t in tokens) or 1
    span = seg["end_ms"] - seg["start_ms"]
    words, cursor = [], seg["start_ms"]
    acc = 0
    for tok in tokens:
        acc += len(tok) + 1
        end = seg["start_ms"] + round(span * acc / total)
        end = max(cursor + 1, min(end, seg["end_ms"]))
        words.append({"text": tok, "start_ms": cursor,
                      "end_ms": end, "timing": "estimated"})
        cursor = end
    if words:
        words[-1]["end_ms"] = seg["end_ms"]
    return words


def build_pipeline(segments: list[dict], *,
                   max_chars_per_cue: int = 84,
                   max_cue_ms: int = 7000) -> dict:
    """Cues + QA + locuteurs + plan agent depuis le fourni."""
    cues: list[dict] = []
    for seg in segments:
        words = _words_of(seg)
        chunk: list[dict] = []

        def flush():
            if not chunk:
                return
            text = " ".join(w["text"] for w in chunk)
            cues.append({
                "id": f"cue_{len(cues) + 1}",
                "start_ms": chunk[0]["start_ms"],
                "end_ms": chunk[-1]["end_ms"],
                "text": text, "speaker": seg["speaker"],
                "words": list(chunk)})

        for w in words:
            candidate = " ".join([x["text"] for x in chunk]
                                 + [w["text"]])
            too_long = len(candidate) > max_chars_per_cue
            too_slow = chunk and \
                w["end_ms"] - chunk[0]["start_ms"] > max_cue_ms
            if chunk and (too_long or too_slow):
                flush()
                chunk = []
            chunk.append(w)
            if w["text"].endswith((".", "!", "?", "…")) and \
                    len(" ".join(x["text"] for x in chunk)) >= 20:
                flush()
                chunk = []
        flush()
    speakers: dict[str, dict] = {}
    changes = []
    prev = None
    for seg in segments:
        info = speakers.setdefault(seg["speaker"], {
            "speaker": seg["speaker"], "segments": 0,
            "speaking_ms": 0})
        info["segments"] += 1
        info["speaking_ms"] += seg["end_ms"] - seg["start_ms"]
        if prev is not None and seg["speaker"] != prev:
            changes.append({"at_ms": seg["start_ms"],
                            "from": prev, "to": seg["speaker"]})
        prev = seg["speaker"]
    speech_ms = sum(s["speaking_ms"] for s in speakers.values())
    for info in speakers.values():
        info["share"] = round(
            info["speaking_ms"] / speech_ms, 4) if speech_ms else 0
    cps = [round(len(c["text"]) * 1000
                 / max(1, c["end_ms"] - c["start_ms"]), 2)
           for c in cues]
    overlaps = sum(1 for a, b in zip(cues, cues[1:])
                   if b["start_ms"] < a["end_ms"])
    qa = {"cues": len(cues), "overlaps": overlaps,
          "max_chars_per_cue": max(
              (len(c["text"]) for c in cues), default=0),
          "max_cps": max(cps, default=0),
          "cues_over_20_cps": sum(1 for v in cps if v > 20),
          "speech_ms": speech_ms,
          "first_start_ms": cues[0]["start_ms"] if cues else None,
          "last_end_ms": cues[-1]["end_ms"] if cues else None,
          "word_timing": "estimated_interpolated_from_segments"}
    transcript = " ".join(s["text"] for s in segments)
    plan = {
        "steps": [
            {"step": "detect_providers", "status": "done",
             "detail_fr": "Fournisseurs mesurés ; automatique "
                          "indisponible sans moteur "
                          "provisionné."},
            {"step": "ingest_supplied_transcript",
             "status": "done",
             "detail_fr": f"{len(segments)} segments fournis "
                          f"validés (ordre, bornes média, "
                          f"locuteurs)."},
            {"step": "chunk_cues_qa", "status": "done",
             "detail_fr": f"{len(cues)} cues, "
                          f"{overlaps} chevauchement, "
                          f"max {qa['max_cps']} car/s."},
            {"step": "export_srt_vtt", "status": "done",
             "detail_fr": "SRT + VTT publiés en artefacts "
                          "hash relus."},
            {"step": "human_review", "status": "pending",
             "detail_fr": "Relire le texte fourni et les cues "
                          "> 20 car/s avant application."},
            {"step": "apply_to_timeline", "status": "pending",
             "detail_fr": "Appliquer via plan approuvé "
                          "(captions_update) ; rien n'est "
                          "posé sur la timeline ici."}],
        "plan_operations": [
            {"op": "caption.set", "cue_id": c["id"],
             "start_ms": c["start_ms"], "end_ms": c["end_ms"],
             "text": c["text"], "speaker": c["speaker"]}
            for c in cues],
        "requires_human_approval": True}
    return {"transcript": transcript, "cues": cues, "qa": qa,
            "speakers": sorted(speakers.values(),
                               key=lambda s: s["speaker"]),
            "speaker_changes": changes, "agent_plan": plan}


def _stamp(ms: int, sep: str) -> str:
    ms = max(0, int(ms))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def render_srt(cues: list[dict], *, speaker_labels: bool) -> str:
    blocks = []
    for i, cue in enumerate(cues, 1):
        text = cue["text"]
        if speaker_labels:
            text = f"{cue['speaker']}: {text}"
        blocks.append(f"{i}\n{_stamp(cue['start_ms'], ',')} --> "
                      f"{_stamp(cue['end_ms'], ',')}\n{text}\n")
    return "\n".join(blocks)


def render_vtt(cues: list[dict], *, speaker_labels: bool) -> str:
    blocks = ["WEBVTT\n"]
    for cue in cues:
        text = cue["text"].replace("<", "").replace(">", "")
        if speaker_labels:
            text = f"<v {cue['speaker']}>{text}</v>"
        blocks.append(f"{_stamp(cue['start_ms'], '.')} --> "
                      f"{_stamp(cue['end_ms'], '.')}\n{text}\n")
    return "\n".join(blocks)


def _ffmpeg(args: list[str]) -> None:
    proc = subprocess.run(["ffmpeg", "-y", "-v", "error", *args],
                          capture_output=True, text=True,
                          timeout=600)
    if proc.returncode != 0:
        raise TranscriptionError(
            "engine_failed",
            f"ffmpeg doublage échoué : {proc.stderr[-400:]}")


def dub_supplied(source: Path, segments: list[dict], work: Path,
                 duration_ms: int) -> tuple[Path, dict]:
    """608 : dictionnaire FR->EN + flite par segment, mixé."""
    from yourcut.mcp.ai_local_lot33 import _translate
    dubbed_segments, known, tokens = [], 0, 0
    inputs, filters = [], []
    for i, seg in enumerate(segments):
        translated, stats = _translate(seg["text"], "fr", "en")
        known += stats["known"]
        tokens += stats["tokens"]
        spoken = translated.replace("[", "").replace("?]", "")
        txt = work / f"dub_{i}.txt"
        txt.write_text(spoken, encoding="utf-8")
        wav = work / f"dub_{i}.wav"
        _ffmpeg(["-f", "lavfi", "-i",
                 f"flite=textfile={txt}:voice=slt",
                 "-ar", str(_SR), "-ac", "1", str(wav)])
        inputs += ["-i", str(wav)]
        filters.append(
            f"[{i + 1}:a]adelay={seg['start_ms']}:all=1[d{i}]")
        dubbed_segments.append({
            "start_ms": seg["start_ms"], "end_ms": seg["end_ms"],
            "speaker": seg["speaker"],
            "source_text": seg["text"],
            "dubbed_text": translated,
            "coverage": stats["coverage"]})
    target_s = max(1.0, duration_ms / 1000)
    mix_inputs = "".join(f"[d{i}]" for i in range(len(segments)))
    filters.append("[0:a]volume=0.12[orig]")
    filters.append(
        f"[orig]{mix_inputs}amix=inputs={len(segments) + 1}:"
        f"duration=first:normalize=0[a]")
    produced = work / "doublage_fourni.wav"
    _ffmpeg(["-t", f"{target_s:.3f}", "-i", str(source),
             *inputs, "-filter_complex", ";".join(filters),
             "-map", "[a]", "-ar", str(_SR), "-ac", "1",
             "-t", f"{target_s:.3f}", str(produced)])
    with wave.open(str(produced), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        rate = handle.getframerate()
    samples = [int.from_bytes(frames[i:i + 2], "little",
                              signed=True) / 32768
               for i in range(0, len(frames) - 1, 2)]
    rms = math.sqrt(sum(s * s for s in samples)
                    / max(1, len(samples)))
    return produced, {
        "dubbed_segments": dubbed_segments,
        "translation_coverage": round(known / tokens, 4)
        if tokens else 0.0,
        "voice": "flite:slt (prédéfinie, aucun clonage)",
        "output_duration_s": round(len(samples) / rate, 3),
        "output_rms": round(rms, 5),
        "original_volume": 0.12}
