#!/usr/bin/env python3
"""YourCut captions job: faster-whisper words -> Shorts-safe captions.

Separate-process engine (faster-whisper MIT). No shell, no free paths in the
future MCP layer: this CLI is the local job executable the kernel will call
with resolved asset files. Captions follow the `captions` skill: uppercase,
2-3 words, punctuation kept, never across sentence/comma/pause, never ending
on a glue word, capitals middle at 71.5% height, 3.2% font size, max width
68% measured on real ink at the 1.06 pop peak, Shorts safe zone enforced.
"""
from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import sys
import unicodedata
from pathlib import Path

TICKS_PER_SECOND = 254_016_000_000
GLUE = {
    "a", "à", "au", "aux", "avec", "ce", "ces", "cette", "dans", "de", "des",
    "du", "en", "est", "et", "il", "je", "la", "le", "les", "leur", "lui",
    "mais", "ne", "nous", "on", "ou", "par", "pas", "pour", "que", "qui",
    "se", "son", "sur", "tu", "un", "une", "vous", "y",
    "the", "of", "with", "and", "to", "in", "is", "for",
}
DEFAULT_FONT = str(Path(__file__).resolve().parents[2] /
                   "craft/filmcraft/assets/fonts/Inter-Bold.ttf")


def norm(token: str) -> str:
    token = unicodedata.normalize("NFKD", token.lower())
    token = "".join(c for c in token if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9']", "", token)


def script_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    for tok in re.findall(r"[^\s]+", text):
        if tokens and re.fullmatch(r"[.,;:!?…]+", tok):
            tokens[-1] += tok  # French spaced punctuation stays with its word
        else:
            tokens.append(tok)
    return tokens


def transcribe(audio: Path, out: Path, model_name: str, language: str,
               model_dir: Path, cpu_threads: int) -> dict:
    from faster_whisper import WhisperModel

    model = WhisperModel(
        model_name, device="cpu", compute_type="int8",
        cpu_threads=cpu_threads, download_root=str(model_dir),
        local_files_only=True,
    )
    segments, info = model.transcribe(
        str(audio), language=language, beam_size=5, vad_filter=True,
        word_timestamps=True,
    )
    words, segs = [], []
    for seg in segments:
        segs.append({"start": round(seg.start, 3), "end": round(seg.end, 3),
                     "text": seg.text.strip()})
        for w in seg.words or []:
            words.append({
                "id": f"w{len(words) + 1:04d}",
                "word": w.word.strip(),
                "start": round(w.start, 3),
                "end": round(w.end, 3),
                "probability": round(w.probability, 4),
            })
    data = {
        "schema": "yourcut.words/1",
        "source": "faster-whisper",
        "engine": {"name": "faster-whisper", "model": model_name,
                   "compute_type": "int8", "device": "cpu"},
        "language": info.language,
        "language_probability": round(info.language_probability, 4),
        "duration_s": round(info.duration, 3),
        "segments": segs,
        "words": words,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    return data


def align_script(data: dict, script: str) -> dict:
    """Keep whisper timings, restore exact script spelling/punctuation.

    Character-level alignment: heard words and script words are both
    flattened to normalized character streams, matched with difflib, and
    each script token inherits the time span of its matched characters
    (interpolated between neighbours when unmatched). This survives
    proper nouns heard as several words ("Film Craft") or merged.
    """
    heard_chars: list[str] = []
    heard_time: list[tuple[float, float, float | None]] = []
    for w in data["words"]:
        chars = norm(w["word"])
        if not chars:
            continue
        step = (w["end"] - w["start"]) / len(chars)
        for k, ch in enumerate(chars):
            heard_chars.append(ch)
            heard_time.append((w["start"] + k * step,
                               w["start"] + (k + 1) * step,
                               w.get("probability")))
    wanted_raw = script_tokens(script)
    wanted_chars: list[str] = []
    owner: list[int] = []
    for idx, tok in enumerate(wanted_raw):
        for ch in norm(tok):
            wanted_chars.append(ch)
            owner.append(idx)
    matcher = difflib.SequenceMatcher(a=heard_chars, b=wanted_chars,
                                      autojunk=False)
    ratio = matcher.ratio()
    if ratio < 0.55:
        raise SystemExit(
            f"qa_failed: script/voice alignment ratio {ratio:.2f} < 0.55; "
            "refusing a forced alignment")
    spans: list[list[tuple[float, float, float | None]]] = [
        [] for _ in wanted_raw]
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                spans[owner[j1 + k]].append(heard_time[i1 + k])
    # interpolate unmatched tokens between matched neighbours
    known = [i for i, sp in enumerate(spans) if sp]
    aligned = []
    for idx, tok in enumerate(wanted_raw):
        if spans[idx]:
            start = spans[idx][0][0]
            end = spans[idx][-1][1]
            probs = [p for _, _, p in spans[idx] if p is not None]
            prob = round(sum(probs) / len(probs), 4) if probs else None
        else:
            before = [i for i in known if i < idx]
            after = [i for i in known if i > idx]
            start = spans[before[-1]][-1][1] if before else 0.0
            end = spans[after[0]][0][0] if after else start + 0.2
            if end <= start:
                end = start + 0.1
            prob = None
        aligned.append({"id": f"w{idx + 1:04d}", "word": tok,
                        "start": round(start, 3), "end": round(end, 3),
                        "probability": prob})
    out = dict(data)
    out["words"] = aligned
    out["alignment"] = {
        "ratio": round(ratio, 4),
        "unmatched_script_words": [wanted_raw[i] for i in range(len(spans))
                                   if not spans[i]],
        "heard_words": len(data["words"]),
    }
    return out


def words_from_windows(windows: list[dict]) -> dict:
    """Provisional word timings inside known sentence windows.

    Used only while the real voice does not exist yet: each word gets a
    share of its sentence window proportional to its length. Clearly
    labelled provisional; rerun `transcribe` on the real voice to replace.
    """
    words = []
    for win in windows:
        toks = script_tokens(win["text"])
        weights = [max(2, len(norm(t))) for t in toks]
        total = sum(weights)
        span = win["end"] - win["start"]
        cursor = win["start"]
        for tok, weight in zip(toks, weights):
            dur = span * weight / total
            words.append({
                "id": f"w{len(words) + 1:04d}", "word": tok,
                "start": round(cursor, 3), "end": round(cursor + dur, 3),
                "probability": None,
            })
            cursor += dur
    return {
        "schema": "yourcut.words/1",
        "source": "script_windows_provisional",
        "engine": None,
        "language": "fr",
        "words": words,
        "warning": "Timings estimated from sentence windows, NOT measured "
                   "on a voice. Rerun transcribe on the real voice file.",
    }


def quantize_frame(seconds: float, fps: int = 30) -> int:
    """Nearest frame index on the fps grid (half a frame rounds up)."""
    if not isinstance(fps, int) or fps <= 0:
        raise ValueError(f"fps must be a positive integer, got {fps!r}")
    if not math.isfinite(seconds):
        raise ValueError(f"cannot quantize non-finite time {seconds!r}")
    return math.floor(seconds * fps + 0.5)


def retime_words(words: list[dict], offset_s: float = 0.0,
                 scale: float | None = None,
                 target_duration_s: float | None = None,
                 source_duration_s: float | None = None
                 ) -> tuple[list[dict], dict]:
    """Recalage: map source word times onto the target timeline.

    t' = offset_s + t * scale. The scale is given directly, or derived
    from a target duration: scale = target_duration_s / source_duration_s,
    where the source duration defaults to the last word end (pass the real
    audio duration when trailing silence matters). target_duration_s is
    the duration of the scaled source span, so the last source instant
    lands at offset_s + target_duration_s. Times pushed before 0 by a
    negative offset are clamped to 0 and counted in the returned info;
    the input words are never mutated.
    """
    if scale is not None and target_duration_s is not None:
        raise ValueError("--scale and --target-duration-s are exclusive")
    for name, value in (("offset_s", offset_s), ("scale", scale),
                        ("target_duration_s", target_duration_s),
                        ("source_duration_s", source_duration_s)):
        if value is not None and not math.isfinite(value):
            raise ValueError(f"{name} must be finite, got {value!r}")
    if scale is not None and scale <= 0:
        raise ValueError(f"scale must be > 0, got {scale}")
    if target_duration_s is not None and target_duration_s <= 0:
        raise ValueError(
            f"target_duration_s must be > 0, got {target_duration_s}")
    if source_duration_s is not None and source_duration_s <= 0:
        raise ValueError(
            f"source_duration_s must be > 0, got {source_duration_s}")
    if source_duration_s is None:
        source_duration_s = max((w["end"] for w in words), default=0.0)
    if target_duration_s is not None:
        if source_duration_s <= 0:
            raise ValueError("cannot scale to a target duration: "
                             "source duration is 0 (no words?)")
        scale = target_duration_s / source_duration_s
    if scale is None:
        scale = 1.0
    retimed, clamped = [], 0
    for w in words:
        start = offset_s + w["start"] * scale
        end = offset_s + w["end"] * scale
        if start < 0.0 or end < 0.0:
            clamped += 1
        start, end = max(0.0, start), max(0.0, end)
        retimed.append({**w, "start": round(start, 6),
                        "end": round(max(end, start), 6)})
    info = {
        "offset_s": round(offset_s, 6),
        "scale": round(scale, 6),
        "source_duration_s": round(source_duration_s, 6),
        "target_duration_s": round(
            target_duration_s if target_duration_s is not None
            else source_duration_s * scale, 6),
        "clamped_words": clamped,
    }
    return retimed, info


def measure(text: str, font_path: str, size_px: float) -> tuple[float, float]:
    from PIL import ImageFont

    font = ImageFont.truetype(font_path, int(round(size_px)))
    left, top, right, bottom = font.getbbox(text)
    return right - left, bottom - top


def chunk(words: list[dict], width: int, height: int, font_path: str,
          max_words: int = 3, gap_s: float = 0.30, hold_s: float = 0.25,
          keep_phrases: list[str] | None = None,
          fps: int = 30) -> tuple[list[dict], dict]:
    """Chunk words into captions; in/out times snap to the fps frame grid
    (30 fps by default), so start_s/end_s, ticks and the SRT/VTT exports
    all land exactly on frames. start_frame/end_frame are authoritative."""
    quantize_frame(0.0, fps)  # validate fps up front
    keep = [ [norm(t) for t in script_tokens(p)] for p in (keep_phrases or []) ]
    font_px = height * 0.032
    max_ink = width * 0.68 / 1.06  # pop peak must stay inside 68%

    def fits(group: list[dict]) -> bool:
        text = " ".join(w["word"] for w in group).upper()
        ink_w, _ = measure(text, font_path, font_px)
        # outline 3px each side + hard shadow offset, at pop peak
        return (ink_w + 12) * 1.06 <= width * 0.68

    def breaks_after(i: int) -> bool:
        if i >= len(words) - 1:
            return True
        tok = words[i]["word"]
        if tok.endswith((".", "!", "?", ",", ";", ":")):
            return True
        return words[i + 1]["start"] - words[i]["end"] >= gap_s

    # Dynamic programming: cheapest legal chunking. Penalties enforce the
    # skill rules (no glue ending, avoid lone words, prefer 2-3 words).
    n = len(words)
    INF = float("inf")
    cost = [INF] * (n + 1)
    nxt_choice: list[int | None] = [None] * (n + 1)
    cost[n] = 0.0
    for i in range(n - 1, -1, -1):
        forced = None
        for phrase in keep:
            if [norm(w["word"]) for w in words[i:i + len(phrase)]] == phrase:
                forced = len(phrase)
        sizes = [forced] if forced else list(range(1, max_words + 1))
        for size in sizes:
            j = i + size
            if j > n or cost[j] == INF:
                continue
            if any(breaks_after(k) for k in range(i, j - 1)):
                continue
            group = words[i:j]
            penalty = 0.0
            if size > 1 and not fits(group):
                text = " ".join(w["word"] for w in group).upper()
                ink_w, _ = measure(text, font_path, font_px)
                scale = (width * 0.679 / 1.06) / (ink_w + 12)
                if scale < 0.75:  # shrink at most 25% to stay in safe zone
                    continue
                penalty += 5.0 + (1.0 - scale) * 20.0
            if norm(group[-1]["word"]) in GLUE and not breaks_after(j - 1):
                penalty += 100.0
            if size == 1 and not breaks_after(i):
                penalty += 10.0
            if size == 2:
                penalty += 1.0
            total = penalty + cost[j]
            if total < cost[i]:
                cost[i] = total
                nxt_choice[i] = j
    groups = []
    i = 0
    while i < n:
        j = nxt_choice[i] or i + 1
        groups.append(words[i:j])
        i = j

    captions, warnings = [], []
    max_reach_x = 0.0
    for idx, group in enumerate(groups):
        text = " ".join(w["word"] for w in group).upper()
        start = group[0]["start"]
        nxt = groups[idx + 1][0]["start"] if idx + 1 < len(groups) else None
        natural_end = group[-1]["end"] + hold_s
        end = min(natural_end, nxt) if nxt is not None else natural_end
        if end <= start:
            end = group[-1]["end"]
        # Frame quantization (monotonic, so a legal end <= next start
        # stays legal); a caption always spans at least one frame.
        start_frame = max(0, quantize_frame(start, fps))
        end_frame = max(quantize_frame(end, fps), start_frame + 1)
        if nxt is not None:
            next_frame = max(0, quantize_frame(nxt, fps))
            if next_frame > start_frame:
                end_frame = min(end_frame, next_frame)
        start, end = start_frame / fps, end_frame / fps
        ink_w, ink_h = measure(text, font_path, font_px)
        scale = 1.0
        if (ink_w + 12) * 1.06 > width * 0.68:  # single long word: shrink
            scale = (width * 0.679 / 1.06) / (ink_w + 12)
        reach_x = ((ink_w + 12) * 1.06 * scale) / width * 100
        max_reach_x = max(max_reach_x, reach_x)
        cy = height * 0.715
        top_pct = (cy - ink_h * 1.06 / 2) / height * 100
        bottom_pct = (cy + ink_h * 1.06 / 2) / height * 100
        safe = reach_x <= 68.0 and top_pct >= 8.0 and bottom_pct <= 75.0
        if not safe:
            warnings.append(f"WARNING outside the Shorts safe zone: {text}")
        def word_times(w: dict) -> dict:
            w_start = max(0, quantize_frame(w["start"], fps))
            w_end = max(quantize_frame(w["end"], fps), w_start + 1)
            return {"word": w["word"],
                    "start_s": round(w_start / fps, 6),
                    "end_s": round(w_end / fps, 6),
                    "start_frame": w_start, "end_frame": w_end}

        captions.append({
            "id": f"c{idx + 1:03d}",
            "text": text,
            "start_s": round(start, 6),
            "end_s": round(end, 6),
            "start_frame": start_frame,
            "end_frame": end_frame,
            "start_tick": int(round(start_frame * TICKS_PER_SECOND / fps)),
            "end_tick": int(round(end_frame * TICKS_PER_SECOND / fps)),
            "word_ids": [w["id"] for w in group],
            "words": [word_times(w) for w in group],
            "ink_width_pct": round(reach_x, 2),
            "ink_top_pct": round(top_pct, 2),
            "ink_bottom_pct": round(bottom_pct, 2),
            "font_scale": round(scale, 3),
            "safe_zone": safe,
        })
    qa = {
        "captions": len(captions),
        "words": len(words),
        "fps": fps,
        "frame_quantized": True,
        "max_ink_width_pct": round(max_reach_x, 2),
        "anchor_y_pct": 71.5,
        "font_size_pct_height": 3.2,
        "warnings": warnings,
        "overlaps": sum(1 for a, b in zip(captions, captions[1:])
                        if a["end_s"] > b["start_s"]),
        "glue_endings": [c["text"] for c in captions
                         if norm(c["text"].split()[-1]) in GLUE
                         and not c["text"].endswith((".", ",", "!", "?"))],
    }
    return captions, qa


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def sanitize_caption_text(text: str) -> str:
    """Caption text is data, never markup: strip ASS overrides, control
    characters and newlines so a cue cannot forge another cue."""
    import re as _re
    text = _re.sub(r"\{[^}]*\}", "", str(text))
    text = "".join(ch if ch >= " " and ch != "\x7f" else " " for ch in text)
    return " ".join(text.split()).replace("-->", "->")


def export(captions: list[dict], qa: dict, source: dict, out_dir: Path,
           width: int, height: int, fps: int,
           retime: dict | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": "yourcut.captions/1",
        "source": source.get("source"),
        "language": source.get("language", "fr"),
        "frame": {"width": width, "height": height, "fps": fps},
        "style": {
            "preset": "shorts-quantum", "uppercase": True,
            "font": "Inter Bold (measured; Arial Black per skill on user machine)",
            "font_size_pct_height": 3.2, "anchor_y_pct": 71.5,
            "max_width_pct": 68, "pop_frames": 5,
            "color": "#FFFFFF", "outline": "#000000",
            "shadow": "hard down-right", "key_word_color": "#3B82F6",
        },
        "qa": qa,
        "captions": captions,
    }
    if retime is not None:
        doc["retime"] = {**retime, "fps": fps, "frame_quantized": True}
    if source.get("warning"):
        doc["warning"] = source["warning"]
    (out_dir / "captions.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    srt = []
    for i, c in enumerate(captions, 1):
        srt.append(f"{i}\n{srt_time(c['start_s'])} --> "
                   f"{srt_time(c['end_s'])}\n{sanitize_caption_text(c['text'])}\n")
    (out_dir / "captions.srt").write_text("\n".join(srt), encoding="utf-8")
    vtt = ["WEBVTT\n"]
    for c in captions:
        vtt.append(f"{srt_time(c['start_s']).replace(',', '.')} --> "
                   f"{srt_time(c['end_s']).replace(',', '.')}\n{sanitize_caption_text(c['text'])}\n")
    (out_dir / "captions.vtt").write_text("\n".join(vtt), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("transcribe")
    t.add_argument("audio", type=Path)
    t.add_argument("--out-dir", type=Path, required=True)
    t.add_argument("--model", default="small")
    t.add_argument("--language", default="fr")
    t.add_argument("--model-dir", type=Path,
                   default=Path(".cache/models/faster-whisper"))
    t.add_argument("--cpu-threads", type=int, default=2)
    t.add_argument("--script", type=Path)

    w = sub.add_parser("from-windows")
    w.add_argument("windows", type=Path, help="JSON [{text,start,end}]")
    w.add_argument("--out-dir", type=Path, required=True)

    c = sub.add_parser(
        "chunk", help="words.json -> captions (chunk + export, recalage)")
    c.add_argument("words", type=Path, help="words.json (yourcut.words/1)")
    c.add_argument("--out-dir", type=Path, required=True)

    for sp in (t, w, c):
        sp.add_argument("--width", type=int, default=1080)
        sp.add_argument("--height", type=int, default=1920)
        sp.add_argument("--fps", type=int, default=30,
                        help="frame grid for caption in/out (default 30)")
        sp.add_argument("--font", default=DEFAULT_FONT)
        sp.add_argument("--keep", action="append", default=[])
        sp.add_argument("--offset-s", type=float, default=0.0,
                        help="recalage: shift captions by this many seconds")
        group = sp.add_mutually_exclusive_group()
        group.add_argument("--scale", type=float,
                           help="recalage: multiply source times by this")
        group.add_argument(
            "--target-duration-s", type=float,
            help="recalage: scale so the source span lasts this long "
                 "(last source instant lands at offset + target)")
        sp.add_argument(
            "--source-duration-s", type=float,
            help="source span for --target-duration-s (default: audio "
                 "duration if known, else last word end)")

    args = p.parse_args(argv)
    if args.cmd == "transcribe":
        if not args.audio.is_file():
            print(f"asset_not_found: {args.audio}", file=sys.stderr)
            return 2
        data = transcribe(args.audio, args.out_dir / "words.json",
                          args.model, args.language, args.model_dir,
                          args.cpu_threads)
        if args.script:
            data = align_script(
                data, args.script.read_text(encoding="utf-8"))
            (args.out_dir / "words.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8")
    elif args.cmd == "from-windows":
        windows = json.loads(args.windows.read_text(encoding="utf-8"))
        data = words_from_windows(windows)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "words.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    else:  # chunk: input words.json is read-only, timings stay source-side
        if not args.words.is_file():
            print(f"asset_not_found: {args.words}", file=sys.stderr)
            return 2
        data = json.loads(args.words.read_text(encoding="utf-8"))

    # Recalage applies to chunk/export only: words.json keeps source times.
    source_duration = args.source_duration_s
    if source_duration is None and data.get("duration_s"):
        source_duration = float(data["duration_s"])
    try:
        retimed, retime = retime_words(
            data["words"], offset_s=args.offset_s, scale=args.scale,
            target_duration_s=args.target_duration_s,
            source_duration_s=source_duration)
        captions, qa = chunk(retimed, args.width, args.height, args.font,
                             keep_phrases=args.keep, fps=args.fps)
    except ValueError as exc:
        print(f"invalid_retime: {exc}", file=sys.stderr)
        return 2
    export(captions, qa, data, args.out_dir, args.width, args.height,
           args.fps, retime=retime)
    for cap in captions:
        print(f"{cap['start_s']:6.2f}-{cap['end_s']:6.2f}  {cap['text']}"
              f"  ({cap['ink_width_pct']}% wide)")
    print(json.dumps({**qa, "retime": retime}, ensure_ascii=False))
    return 1 if qa["warnings"] or qa["overlaps"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
