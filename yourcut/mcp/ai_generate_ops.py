"""Génération IA locale + montage transcript (lot wave50-15, ids
602-606, 613, 616, 621, 622).

Aucun cloud, aucune clé, aucun téléchargement :
- musique/bruitages : synthèse procédurale déterministe (seed) en
  WAV 16/24/32 bits (bit_depth, lot wave2-z02), mesurée (durée/peak/RMS) avant publication ;
- voix/narration : moteur formant local ffmpeg/libflite si présent
  (voix anglaises fermées), sinon refus typé — Kokoro reste le
  chemin provisionné par l'hôte, le clonage exige consentement
  signé + runner Pocket fournis par l'hôte (jamais déclarés par
  l'IA en paramètre) ;
- hésitations/répétitions/montage transcript/auto : analyse des
  mots horodatés fournis (transcription) et/ou des silences mesurés
  (moteur silences existant), sortie = plan d'opérations
  clip.add/caption.set consommable par yourcut.plan_preview,
  rien n'est appliqué ici.
"""
from __future__ import annotations

import math
import random
import re
import struct
import subprocess
import unicodedata
import wave
from pathlib import Path

SR = 44100
MUSIC_STYLES = ("calm", "energetic", "cinematic", "lofi")
SFX_TYPES = ("whoosh", "pop", "impact", "riser", "click",
             "notification",
             # Lot wave50-34 (719 bibliothèque de bruitages) :
             "rain", "wind", "thunder", "beep", "applause",
             "heartbeat")
FLITE_VOICES = ("kal", "kal16", "awb", "rms", "slt")
_FILLERS = {"euh", "heu", "um", "uh", "hmm", "mm", "ben", "bah",
            "erm", "ahum"}


class AiGenerateError(Exception):
    def __init__(self, code, message_fr):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _write_wav(path: Path, samples, sr=SR, bit_depth=16):
    # Lot wave2-z02 (792) : bit_depth 16/24/32 réellement écrit
    # (avant : toujours 16 bits, paramètre MCP ignoré en silence).
    import numpy as np
    if bit_depth not in (16, 24, 32):
        raise AiGenerateError(
            "invalid_argument",
            f"bit_depth {bit_depth} non supporté (16, 24 ou 32).")
    arr = np.asarray(samples, dtype=np.float64)
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > 0.95:
        arr *= 0.95 / peak
    scale = float(2 ** (bit_depth - 1) - 1)
    ints = np.round(np.clip(arr, -1, 1) * scale).astype("<i4")
    if bit_depth == 16:
        frames = ints.astype("<i2").tobytes()
    elif bit_depth == 24:
        frames = ints.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    else:
        frames = ints.tobytes()
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(bit_depth // 8)
        wav.setframerate(sr)
        wav.writeframes(frames)


def measure_wav(path: Path) -> dict:
    with wave.open(str(path), "rb") as wav:
        n, sr, ch = wav.getnframes(), wav.getframerate(), \
            wav.getnchannels()
        width = wav.getsampwidth()
        raw = wav.readframes(n)
    full = float(2 ** (8 * width - 1))
    vals = [int.from_bytes(raw[i:i + width], "little", signed=True)
            / full for i in range(0, len(raw) - width + 1, width)]
    peak = max((abs(v) for v in vals), default=0)
    rms = math.sqrt(sum(v ** 2 for v in vals) / max(1, len(vals)))
    return {"duration_s": round(n / sr, 3) if sr else 0,
            "sample_rate": sr, "channels": ch,
            "bit_depth": 8 * width,
            "peak_dbfs": round(20 * math.log10(peak), 2)
            if peak > 0 else None,
            "rms_dbfs": round(20 * math.log10(rms), 2)
            if rms > 0 else None}


def _note(freq, dur, amp, kind="sine"):
    import numpy as np
    total = max(1, int(dur * SR))
    t = np.arange(total) / SR
    env = np.minimum(1.0, np.arange(total) / (0.01 * SR)) * \
        np.exp(-2.2 * np.arange(total) / total)
    v = np.sin(2 * np.pi * freq * t)
    if kind == "rich":
        v = (v + 0.4 * np.sin(4 * np.pi * freq * t)
             + 0.15 * np.sin(6 * np.pi * freq * t)) / 1.55
    return amp * env * v


def _mix(dst, src, at_s):
    start = int(at_s * SR)
    end = min(len(dst), start + len(src))
    if end > start:
        dst[start:end] += src[:end - start]


def synthesize_music(path: Path, *, style, duration_s, bpm, seed,
                     bit_depth=16):
    import numpy as np
    rng = random.Random(seed)
    out = np.zeros(int(duration_s * SR))
    roots = {"calm": 57, "lofi": 53, "cinematic": 50,
             "energetic": 55}[style]
    chords = {"calm": [(0, 4, 7), (-3, 0, 4), (-5, -1, 2),
                       (-2, 2, 5)],
              "lofi": [(0, 3, 7, 10), (-4, 0, 3, 7),
                       (-2, 2, 5, 9), (-5, -1, 2, 5)],
              "cinematic": [(0, 3, 7), (-2, 2, 5), (-4, 0, 3),
                            (-5, -1, 2)],
              "energetic": [(0, 4, 7), (5, 9, 12), (7, 11, 14),
                            (4, 7, 11)]}[style]
    beat, bar = 60.0 / bpm, 240.0 / bpm
    scale = [0, 2, 4, 7, 9, 12, 14, 16]
    t, bar_i = 0.0, 0
    while t < duration_s:
        chord = chords[bar_i % len(chords)]
        for deg in chord:
            f = 440.0 * 2 ** ((roots + deg - 69) / 12)
            _mix(out, _note(f, min(bar, duration_s - t), 0.10,
                            "rich"), t)
        bass_f = 440.0 * 2 ** ((roots + chord[0] - 12 - 69) / 12)
        for b in range(4):
            if t + b * beat >= duration_s:
                break
            _mix(out, _note(bass_f, beat * 0.9, 0.16), t + b * beat)
            if style == "energetic":
                _mix(out, _note(55, 0.12, 0.35), t + b * beat)
                hat = np.random.default_rng(
                    seed + bar_i * 4 + b).uniform(-1, 1, 1200) \
                    * 0.05 * np.exp(-np.arange(1200) / 300)
                _mix(out, hat, t + b * beat + beat / 2)
        density = {"calm": 2, "lofi": 3, "cinematic": 2,
                   "energetic": 4}[style]
        for k in range(density):
            at = t + k * bar / density
            if at >= duration_s:
                break
            f = 440.0 * 2 ** ((roots + 12 + rng.choice(scale)
                               - 69) / 12)
            _mix(out, _note(f, bar / density * 0.95, 0.13, "rich"),
                 at)
        t += bar
        bar_i += 1
    fade = min(int(0.3 * SR), len(out))
    if fade:
        out[-fade:] *= np.linspace(1, 0, fade)
    _write_wav(path, out, bit_depth=bit_depth)
    return {"style": style, "bpm": bpm, "seed": seed,
            "method_fr": "synthèse procédurale locale déterministe "
                         "(accords/basse/mélodie seedée), aucun "
                         "modèle cloud", **measure_wav(path)}


def synthesize_sfx(path: Path, *, sfx_type, duration_s, seed,
                   bit_depth=16):
    import numpy as np
    total = max(1, int(duration_s * SR))
    t = np.arange(total) / SR
    rng = np.random.default_rng(seed)
    if sfx_type == "notification":
        out = np.zeros(total)
        _mix(out, _note(880, duration_s * 0.45, 0.4, "rich"), 0)
        _mix(out, _note(1318.5, duration_s * 0.55, 0.4, "rich"),
             duration_s * 0.4)
    elif sfx_type == "click":
        out = rng.uniform(-1, 1, total) * 0.7 \
            * np.exp(-np.arange(total) / 120)
    elif sfx_type == "pop":
        f = 700 * np.exp(-t / 0.03) + 120
        out = 0.6 * np.sin(2 * np.pi * f * t) * np.exp(-t / 0.05)
    elif sfx_type == "impact":
        out = (0.7 * np.sin(2 * np.pi * (90 - 40 * t) * t)
               + rng.uniform(-0.35, 0.35, total)
               * np.exp(-t * 18)) * np.exp(-t * 4)
    elif sfx_type in ("rain", "wind", "thunder", "applause"):
        # Lot wave50-34 (719) : bruit filtré procédural seedé.
        noise = rng.uniform(-1, 1, total)
        width = {"rain": 6, "wind": 240, "thunder": 320,
                 "applause": 3}[sfx_type]
        filtered = np.convolve(noise, np.ones(width) / width,
                               mode="same") * min(width, 24) / 4
        frac = np.arange(total) / total
        if sfx_type == "rain":
            env = np.minimum(1, frac * 8) * np.minimum(
                1, (1 - frac) * 8)
            drops = (rng.random(total) > 0.9995).astype(float)
            out = 0.5 * env * filtered + 0.25 * np.convolve(
                drops, np.exp(-np.arange(600) / 90), mode="same")
        elif sfx_type == "wind":
            env = 0.55 + 0.45 * np.sin(2 * np.pi * 0.23 * t + seed)
            out = 0.8 * env * filtered
        elif sfx_type == "thunder":
            env = np.exp(-t * 1.4) * np.minimum(1, t * 30)
            rumble = np.sin(2 * np.pi * (42 - 12 * frac) * t)
            out = env * (0.65 * filtered + 0.45 * rumble)
        else:  # applause : salves de claquements bruités
            out = np.zeros(total)
            for _ in range(max(8, int(duration_s * 36))):
                at = rng.uniform(0, max(0.01, duration_s - 0.05))
                burst = rng.uniform(-1, 1, 900) \
                    * np.exp(-np.arange(900) / 130)
                _mix(out, 0.32 * burst, at)
            out *= np.minimum(1, frac * 6) * np.minimum(
                1, (1 - frac) * 6)
    elif sfx_type == "beep":
        gate = (np.sin(2 * np.pi * 2.5 * t) > 0).astype(float)
        out = 0.45 * gate * np.sin(2 * np.pi * 1046.5 * t)
    elif sfx_type == "heartbeat":
        out = np.zeros(total)
        beat = 0.0
        while beat < duration_s:
            for offset, amp in ((0.0, 0.75), (0.22, 0.5)):
                if beat + offset < duration_s:
                    seg_t = np.arange(int(0.16 * SR)) / SR
                    _mix(out, amp * np.sin(
                        2 * np.pi * (58 - 90 * seg_t) * seg_t)
                        * np.exp(-seg_t * 22), beat + offset)
            beat += 0.85
    else:
        noise = rng.uniform(-1, 1, total)
        width = 40 if sfx_type == "whoosh" else 12
        filtered = np.convolve(noise, np.ones(width) / width,
                               mode="same")
        frac = np.arange(total) / total
        env = np.sin(np.pi * frac) ** 1.5 \
            if sfx_type == "whoosh" else frac ** 2
        sweep = 0.6 + 0.4 * np.sin(2 * np.pi * (2 + 6 * frac) * t)
        out = 0.55 * env * sweep * filtered * width / 4
    _write_wav(path, out, bit_depth=bit_depth)
    return {"sfx_type": sfx_type, "seed": seed,
            "method_fr": "synthèse procédurale locale déterministe, "
                         "aucun modèle cloud", **measure_wav(path)}


def flite_available() -> bool:
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-filters"],
            capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return " flite " in proc.stdout


def synthesize_voice_local(path: Path, *, text, voice, speed):
    """Voix formant locale (ffmpeg/libflite). Texte via fichier
    temporaire interne, jamais interpolé dans un filtre shell."""
    if voice not in FLITE_VOICES:
        raise AiGenerateError(
            "invalid_argument",
            f"Voix locale fermée : {', '.join(FLITE_VOICES)}.")
    if not flite_available():
        raise AiGenerateError(
            "engine_unavailable",
            "Moteur voix local libflite absent de ffmpeg sur cet "
            "appareil : provisionner Kokoro côté hôte "
            "(YOURCUT_KOKORO_PYTHON/MODEL_DIR). Rien n'est envoyé "
            "dans le cloud.")
    text_file = path.with_suffix(".txt")
    text_file.write_text(text, encoding="utf-8")
    atempo = f",atempo={speed:g}" if abs(speed - 1.0) > 1e-9 else ""
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-y",
             "-f", "lavfi", "-i",
             f"flite=textfile={text_file}:voice={voice}",
             "-af", f"aresample={SR}{atempo}",
             "-ac", "1", "-c:a", "pcm_s16le", str(path)],
            capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AiGenerateError(
            "engine_failed", f"Synthèse locale échouée : {exc}"
        ) from exc
    finally:
        text_file.unlink(missing_ok=True)
    if proc.returncode != 0 or not path.is_file() \
            or path.stat().st_size == 0:
        raise AiGenerateError(
            "engine_failed",
            "Synthèse locale libflite échouée (aucun audio "
            "produit).")
    return {"engine": "local_formant_flite", "voice_id": voice,
            "ai_voice_disclosure_fr":
                "Voix synthétisée localement par IA (YourCut).",
            **measure_wav(path)}


# -- transcription : hésitations / répétitions / montage -------------

def _norm(word: str) -> str:
    nfkd = unicodedata.normalize("NFKD", word.lower())
    return re.sub(r"[^a-z0-9']", "",
                  "".join(c for c in nfkd
                          if not unicodedata.combining(c)))


def validate_words(words) -> list[dict]:
    if not isinstance(words, list) or not words \
            or len(words) > 5000:
        raise AiGenerateError(
            "invalid_argument",
            "words : liste de 1 à 5000 mots horodatés requise "
            "({word, start_ms, end_ms}).")
    out, prev_end = [], -1
    for i, w in enumerate(words):
        if not isinstance(w, dict) \
                or set(w) - {"word", "start_ms", "end_ms"} \
                or not isinstance(w.get("word"), str) \
                or not w["word"].strip() or len(w["word"]) > 80 \
                or any(isinstance(w.get(k), bool)
                       or not isinstance(w.get(k), int)
                       for k in ("start_ms", "end_ms")) \
                or not 0 <= w["start_ms"] < w["end_ms"] \
                or w["start_ms"] < prev_end:
            raise AiGenerateError(
                "invalid_argument",
                f"words[{i}] invalide : word non vide, "
                "0 <= start_ms < end_ms, triés sans "
                "chevauchement.")
        prev_end = w["end_ms"]
        out.append({"index": i, "word": w["word"].strip(),
                    "start_ms": w["start_ms"],
                    "end_ms": w["end_ms"]})
    return out


def detect_hesitations(words, *, pause_threshold_ms=700):
    items = []
    for i, w in enumerate(words):
        if _norm(w["word"]) in _FILLERS:
            items.append({"kind": "filler", "word_index": i,
                          "word": w["word"],
                          "start_ms": w["start_ms"],
                          "end_ms": w["end_ms"]})
        if i + 1 < len(words):
            gap = words[i + 1]["start_ms"] - w["end_ms"]
            if gap >= pause_threshold_ms:
                items.append({"kind": "pause", "after_word_index": i,
                              "start_ms": w["end_ms"],
                              "end_ms": words[i + 1]["start_ms"],
                              "duration_ms": gap})
    return items


def detect_repetitions(words):
    """Répétitions immédiates (mot ou n-gramme 2-3) : la première
    occurrence (faux départ) est proposée à couper, la dernière
    complète est gardée."""
    norms = [_norm(w["word"]) for w in words]
    items, covered = [], set()
    for n in (3, 2, 1):
        for i in range(len(words) - 2 * n + 1):
            if any(j in covered for j in range(i, i + 2 * n)):
                continue
            if norms[i:i + n] == norms[i + n:i + 2 * n] \
                    and all(norms[i:i + n]):
                items.append({
                    "kind": "repetition", "ngram": n,
                    "text": " ".join(w["word"]
                                     for w in words[i:i + n]),
                    "cut_word_indexes": list(range(i, i + n)),
                    "keep_word_indexes":
                        list(range(i + n, i + 2 * n)),
                    "start_ms": words[i]["start_ms"],
                    "end_ms": words[i + n - 1]["end_ms"]})
                covered.update(range(i, i + 2 * n))
    return sorted(items, key=lambda x: x["start_ms"])


def _merge_cuts(cuts, duration_ms):
    merged = []
    for start, end in sorted(cuts):
        start, end = max(0, int(start)), min(duration_ms, int(end))
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(a, b) for a, b in merged]


def build_edit_plan(*, asset_id, track_id, duration_ms, cuts,
                    words=(), tag="ai"):
    """Coupes -> segments gardés + opérations plan_preview
    (clip.add source_in_ms + caption.set remappées)."""
    cuts = _merge_cuts(cuts, duration_ms)
    keeps, cursor = [], 0
    for start, end in cuts:
        if start > cursor:
            keeps.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < duration_ms:
        keeps.append((cursor, duration_ms))
    keeps = [(a, b) for a, b in keeps if b - a >= 40]
    if not keeps:
        raise AiGenerateError(
            "invalid_argument",
            "Le montage proposé couperait tout : rien à garder.")
    operations, timeline = [], 0
    for i, (start, end) in enumerate(keeps):
        params = {"clip_id": f"clip_{tag}_{i + 1}",
                  "track_id": track_id, "asset_id": asset_id,
                  "start_ms": timeline,
                  "duration_ms": end - start,
                  "source_in_ms": start,
                  "source_duration_ms": duration_ms}
        if track_id.startswith("A"):
            params["audio_only"] = True
        operations.append({"op": "clip.add", "params": params})
        timeline += end - start

    def remap(ms):
        removed = sum(min(ms, b) - a for a, b in cuts if a < ms)
        return ms - removed

    kept_words = [w for w in words
                  if not any(a <= w["start_ms"] and w["end_ms"] <= b
                             for a, b in cuts)]
    for j in range(0, len(kept_words), 3):
        group = kept_words[j:j + 3]
        operations.append({"op": "caption.set", "params": {
            "caption_id": f"cap_{tag}_{j // 3 + 1}",
            "start_ms": remap(group[0]["start_ms"]),
            "end_ms": max(remap(group[0]["start_ms"]) + 1,
                          remap(group[-1]["end_ms"])),
            "text": " ".join(w["word"] for w in group)}})
    return {"cuts": [{"start_ms": a, "end_ms": b} for a, b in cuts],
            "keep_segments": [
                {"source_start_ms": a, "source_end_ms": b,
                 "timeline_start_ms": sum(e - s for s, e in
                                          keeps[:i])}
                for i, (a, b) in enumerate(keeps)],
            "duration_before_ms": duration_ms,
            "duration_after_ms": timeline,
            "plan_operations": operations,
            "applied": False, "requires_approval": True,
            "note_fr": "Plan seulement : soumettre plan_operations "
                       "à yourcut.plan_preview puis approbation "
                       "humaine avant application."}
