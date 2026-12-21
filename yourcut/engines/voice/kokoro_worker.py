#!/usr/bin/env python3
"""Sidecar Kokoro (processus séparé, venv dédié de l'hôte).

Lit une requête JSON sur stdin {blocks, voice_id, language, speed,
model_dir, output_path}, synthétise avec kokoro-onnx et les poids
externes fournis par l'utilisateur (jamais bundlés/téléchargés),
écrit un WAV PCM 16 bits (temp + rename atomique). Toute erreur =
code non nul, aucun fichier partiel publié.
"""
import json
import math
import os
import struct
import sys
import wave
from pathlib import Path

_LANG = {"fr": "fr-fr", "en": "en-us"}
_MAX_REQUEST_BYTES = 1024**2
_MAX_BLOCKS = 1000
_MAX_TEXT_CHARS = 10_000
_MAX_SAMPLES = 64_000_000  # ~44 min at 24 kHz, far above 10k chars


def main():
    raw = sys.stdin.read(_MAX_REQUEST_BYTES + 1)
    if len(raw.encode("utf-8")) > _MAX_REQUEST_BYTES:
        print("request too large", file=sys.stderr)
        return 2
    request = json.loads(raw)
    blocks = request["blocks"]
    if not isinstance(blocks, list) or not blocks \
            or len(blocks) > _MAX_BLOCKS or any(
                not isinstance(b, str) for b in blocks) \
            or sum(len(b) for b in blocks) > _MAX_TEXT_CHARS:
        print("blocks out of bounds", file=sys.stderr)
        return 2
    speed = float(request["speed"])
    if not math.isfinite(speed) or not 0.5 <= speed <= 2.0:
        print("speed out of bounds", file=sys.stderr)
        return 2
    voice_id = request["voice_id"]
    language = request["language"].split("-")[0]
    if language not in _LANG:
        print(f"unsupported language: {language}", file=sys.stderr)
        return 2
    model_dir = Path(request["model_dir"])
    model = model_dir / "kokoro-v1.0.onnx"
    voices = model_dir / "voices-v1.0.bin"
    if not model.is_file() or not voices.is_file():
        print("missing user-obtained kokoro weights", file=sys.stderr)
        return 2
    try:
        import espeakng_loader
        os.environ.setdefault(
            "PHONEMIZER_ESPEAK_LIBRARY",
            espeakng_loader.get_library_path())
        os.environ.setdefault(
            "PHONEMIZER_ESPEAK_PATH", espeakng_loader.get_data_path())
    except ImportError:
        pass  # espeak système éventuel; kokoro_onnx échouera proprement
    from kokoro_onnx import Kokoro
    kokoro = Kokoro(str(model), str(voices))
    if voice_id not in kokoro.get_voices():
        print(f"voice not in weights: {voice_id}", file=sys.stderr)
        return 2
    samples, sample_rate = [], None
    for block in blocks:
        audio, rate = kokoro.create(
            block, voice=voice_id, speed=speed, lang=_LANG[language])
        if len(samples) + len(audio) > _MAX_SAMPLES:
            print("synthesis exceeds sample cap", file=sys.stderr)
            return 2
        if sample_rate is None:
            sample_rate = rate
        elif rate != sample_rate:
            print("inconsistent sample rate", file=sys.stderr)
            return 2
        samples.extend(float(x) for x in audio)
    if not samples or not sample_rate \
            or not 8_000 <= sample_rate <= 192_000:
        print("synthesis produced no audio", file=sys.stderr)
        return 2
    output = Path(request["output_path"])
    tmp = output.with_suffix(".tmp.wav")
    frames = b"".join(
        struct.pack("<h", max(-32768, min(32767, int(x * 32767))))
        for x in samples)
    with wave.open(str(tmp), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(frames)
    os.replace(tmp, output)
    print(json.dumps({"sample_rate": sample_rate,
                      "samples": len(samples)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
