"""Agent 007 catalogue checkpoint: pure-stdlib import parsers/validators.

Validation layer only: no file I/O, no shell, no paths/URLs. Callers resolve
an asset_id to bytes inside the confined store, pass bytes/text here, then
apply the typed result through an approved plan. Bounded inputs, fail closed.
Covers ids 53-61 (AAF/EDL/project sniffing, SRT/VTT/ASS, transcript,
.cube LUT, font header). Full timeline application stays in Craft engines.
"""
from __future__ import annotations

import json
import re
import struct

MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_CUES = 20000
MAX_EDL_EVENTS = 20000
_CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")  # OLE2/CFB container (AAF/OMF)


class ImportParseError(ValueError):
    pass


def _check_text(text: str) -> str:
    if not isinstance(text, str) or len(text.encode("utf-8", "ignore")) > MAX_TEXT_BYTES:
        raise ImportParseError("texte absent ou trop grand")
    return text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")


def _ts(value: str) -> float:
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})", value.strip())
    if not m:
        raise ImportParseError(f"horodatage invalide: {value!r}")
    h, mi, s, ms = int(m.group(1) or 0), int(m.group(2)), int(m.group(3)), m.group(4).ljust(3, "0")
    if mi > 59 or s > 59:
        raise ImportParseError("horodatage hors limites")
    return h * 3600 + mi * 60 + s + int(ms) / 1000


def _cue(start: float, end: float, text: str, speaker=None) -> dict:
    if end <= start or not text.strip():
        raise ImportParseError("cue vide ou fin <= début")
    return {"start_s": round(start, 3), "end_s": round(end, 3),
            "text": text.strip(), "speaker": speaker}


def parse_srt(text: str) -> list[dict]:
    blocks = re.split(r"\n\s*\n", _check_text(text).strip())
    cues = []
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        if lines and lines[0].strip().isdigit():
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            raise ImportParseError("bloc SRT sans timing")
        a, b = lines[0].split("-->", 1)
        cues.append(_cue(_ts(a), _ts(b.split()[0]), "\n".join(lines[1:])))
        if len(cues) > MAX_CUES:
            raise ImportParseError("trop de cues")
    return cues


def parse_vtt(text: str) -> list[dict]:
    body = _check_text(text)
    if not body.startswith("WEBVTT"):
        raise ImportParseError("en-tête WEBVTT absent")
    cues = []
    for block in re.split(r"\n\s*\n", body.strip())[1:]:
        lines = block.split("\n")
        if lines[0].startswith(("NOTE", "STYLE", "REGION")):
            continue
        timing = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if timing is None:
            continue
        a, b = lines[timing].split("-->", 1)
        raw = "\n".join(lines[timing + 1:])
        speaker = None
        m = re.match(r"<v\s+([^>]+)>(.*)", raw, re.S)
        if m:
            speaker, raw = m.group(1).strip(), m.group(2)
        raw = re.sub(r"</?[a-zA-Z][^>]*>", "", raw)
        cues.append(_cue(_ts(a), _ts(b.split()[0]), raw, speaker))
        if len(cues) > MAX_CUES:
            raise ImportParseError("trop de cues")
    return cues


def parse_ass(text: str) -> list[dict]:
    """ASS/SSA Dialogue events; style/override tags stripped, losses reported by caller."""
    cues, fields = [], None
    for line in _check_text(text).split("\n"):
        if line.startswith("Format:"):
            fields = [f.strip().lower() for f in line[7:].split(",")]
        elif line.startswith("Dialogue:"):
            if not fields or "text" not in fields:
                raise ImportParseError("ASS sans Format avant Dialogue")
            parts = line[9:].split(",", len(fields) - 1)
            if len(parts) != len(fields):
                raise ImportParseError("ligne Dialogue ASS incomplète")
            row = dict(zip(fields, parts))
            clean = re.sub(r"\{[^}]*\}", "", row["text"]).replace("\\N", "\n").replace("\\h", " ")
            cues.append(_cue(_ts(row["start"]), _ts(row["end"]), clean,
                             row.get("name") or None))
            if len(cues) > MAX_CUES:
                raise ImportParseError("trop de cues")
    if not cues:
        raise ImportParseError("aucun Dialogue ASS")
    return cues


_TC = r"(\d{2}):(\d{2}):(\d{2})[:;](\d{2})"


def _tc_s(tc: str, fps: float) -> float:
    m = re.fullmatch(_TC, tc)
    if not m or fps <= 0:
        raise ImportParseError(f"timecode invalide: {tc!r}")
    h, mi, s, f = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + s + f / fps


def parse_edl(text: str, fps: float = 25.0) -> dict:
    """CMX3600 subset: event, reel, track, transition, src/rec in-out."""
    title, events = None, []
    pat = re.compile(rf"^(\d{{3,}})\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+\d{{3}})?\s+{_TC}\s+{_TC}\s+{_TC}\s+{_TC}\s*$")
    for line in _check_text(text).split("\n"):
        line = line.strip()
        if line.upper().startswith("TITLE:"):
            title = line[6:].strip()[:200]
        elif line and not line.startswith(("*", "FCM:")):
            m = pat.match(line)
            if not m:
                raise ImportParseError(f"ligne EDL non reconnue: {line[:80]!r}")
            g = m.groups()
            tcs = [":".join(g[i:i + 4]) for i in (4, 8, 12, 16)]
            src_in, src_out, rec_in, rec_out = (_tc_s(t, fps) for t in tcs)
            if src_out <= src_in or rec_out <= rec_in:
                raise ImportParseError("événement EDL fin <= début")
            events.append({"event": int(g[0]), "reel": g[1][:64], "track": g[2],
                           "transition": g[3], "src_in_s": src_in, "src_out_s": src_out,
                           "rec_in_s": rec_in, "rec_out_s": rec_out})
            if len(events) > MAX_EDL_EVENTS:
                raise ImportParseError("trop d'événements EDL")
    if not events:
        raise ImportParseError("aucun événement EDL")
    return {"title": title, "fps": fps, "events": events}


def parse_transcript(text: str) -> dict:
    """JSON {language?, words:[{text,start,end,speaker?}]} or timed TXT lines."""
    body = _check_text(text).strip()
    if body.startswith("{"):
        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            raise ImportParseError("transcription JSON invalide") from exc
        words = data.get("words")
        if not isinstance(words, list) or not words or len(words) > 200000:
            raise ImportParseError("words absent ou hors limites")
        out = []
        for w in words:
            if not isinstance(w, dict) or not isinstance(w.get("text"), str):
                raise ImportParseError("mot de transcription invalide")
            start, end = float(w["start"]), float(w["end"])
            if end <= start or start < 0:
                raise ImportParseError("timing de mot invalide")
            out.append({"text": w["text"][:200], "start_s": start, "end_s": end,
                        "speaker": w.get("speaker")})
        return {"language": data.get("language"), "words": out}
    cues = []
    for line in body.split("\n"):
        m = re.match(r"\[?(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)\]?\s+(.+)", line.strip())
        if m:
            t = m.group(1)
            start = _ts(t if t.count(":") == 2 else "0:" + t + ("" if "." in t or "," in t else ".000"))
            cues.append({"start_s": start, "text": m.group(2).strip()[:1000]})
    if not cues:
        raise ImportParseError("aucune ligne de transcription horodatée")
    for i, c in enumerate(cues):
        c["end_s"] = cues[i + 1]["start_s"] if i + 1 < len(cues) else c["start_s"] + 2.0
    return {"language": None, "words": cues}


def parse_cube_lut(text: str) -> dict:
    size, title, rows = None, None, []
    for line in _check_text(text).split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        up = line.upper()
        if up.startswith("TITLE"):
            title = line.split(None, 1)[1].strip(' "')[:200] if " " in line else None
        elif up.startswith("LUT_3D_SIZE"):
            size = int(line.split()[-1])
            if not 2 <= size <= 256:
                raise ImportParseError("LUT_3D_SIZE hors limites")
        elif up.startswith(("DOMAIN_MIN", "DOMAIN_MAX", "LUT_1D_SIZE")):
            continue
        else:
            parts = line.split()
            if len(parts) != 3:
                raise ImportParseError("ligne LUT non RGB")
            rgb = [float(p) for p in parts]
            if any(v < -0.5 or v > 1.5 for v in rgb):
                raise ImportParseError("valeur LUT hors limites")
            rows.append(rgb)
    if size is None or len(rows) != size ** 3:
        raise ImportParseError(f"LUT incomplète: {len(rows)} lignes pour size={size}")
    return {"title": title, "size": size, "entries": len(rows)}


def sniff_font(data: bytes) -> dict:
    """Header-only sfnt/WOFF/WOFF2/TTC validation; licence check is caller's."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 12 or len(data) > 64 * 1024 * 1024:
        raise ImportParseError("police absente ou trop grande")
    tag = bytes(data[:4])
    kinds = {b"\x00\x01\x00\x00": "ttf", b"OTTO": "otf", b"true": "ttf",
             b"ttcf": "ttc", b"wOFF": "woff", b"wOF2": "woff2"}
    if tag not in kinds:
        raise ImportParseError("signature de police inconnue")
    tables = struct.unpack(">H", bytes(data[4:6]))[0] if kinds[tag] in ("ttf", "otf") else None
    if tables is not None and not 1 <= tables <= 200:
        raise ImportParseError("table sfnt implausible")
    return {"format": kinds[tag], "size_bytes": len(data), "table_count": tables,
            "licence_verified": False}


def sniff_interchange(data: bytes, extension: str) -> dict:
    """Classify AAF/OMF (CFB) and other-project files; parsing stays in Craft."""
    if not isinstance(data, (bytes, bytearray)) or not data or len(data) > 512 * 1024 * 1024:
        raise ImportParseError("fichier absent ou trop grand")
    ext = extension.lower().lstrip(".")
    head = bytes(data[:4096])
    if head.startswith(_CFB_MAGIC):
        kind = "aaf" if ext == "aaf" else "omf" if ext in ("omf", "omfi") else "cfb_unknown"
        return {"format": kind, "container": "ole2_cfb", "size_bytes": len(data)}
    text = head.decode("utf-8", "ignore")
    known = {"fcpxml": "fcpxml", "xml": "fcp7_xml", "otio": "otio", "edl": "edl",
             "prproj": "premiere_prproj", "kdenlive": "kdenlive_mlt", "mlt": "mlt_xml",
             "drp": "davinci_drp_unsupported"}
    if ext in known:
        return {"format": known[ext], "container": "text_or_zip",
                "looks_like_xml": text.lstrip().startswith("<"), "size_bytes": len(data)}
    raise ImportParseError(f"extension d'échange non reconnue: {ext!r}")
