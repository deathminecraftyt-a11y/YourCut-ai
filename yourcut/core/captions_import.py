"""Parseurs d'import sous-titres ASS et transcription horodatée.

Lot parité 58/59 (2026-12-26) : branchement réel derrière
``yourcut.asset_import`` (kind ``texte``), au même niveau que SRT/VTT
déjà prouvés (ids 56/57). Le registre d'assets sonde le contenu, puis
valide le fichier entier avec ces parseurs avant tout enregistrement :
un ASS sans ``Dialogue`` exploitable ou une transcription sans
horodatage monotone est refusée, jamais importée en silence.

Formats acceptés, bornés et fail-closed :

- **ASS/SSA** (``.ass``) : section ``[Events]``, ligne ``Format:``
  nommant au moins ``Start``, ``End``, ``Text`` ; événements
  ``Dialogue:`` parsés (texte, début, fin, style, locuteur ``Name``).
  Les balises d'override ``{\\...}`` sont retirées du texte, ``\\N``
  devient un saut de ligne, ``\\h`` une espace. Les pertes sont
  rapportées (``Comment:``, styles/effets non transportés, événements
  de dessin vides ignorés), jamais masquées.
- **Transcription horodatée texte** (``.txt``) : chaque ligne non vide
  porte un horodatage ``[HH:MM:SS.mmm] texte``, ``HH:MM:SS,mmm texte``
  ou ``[MM:SS] texte``, strictement croissant ; la fin d'une cue est
  le début de la suivante (dernière cue : +2 s).
- **Transcription JSON** : ``{"words": [{text, start, end}]}``,
  ``{"segments": [{text, start, end}]}`` ou ``{"cues": [...]}``
  (secondes, ou ``start_ms``/``end_ms`` entiers). Les mots sont
  regroupés en cues par locuteur et par pause (> 1,2 s) ou longueur
  (> 84 caractères), pour rester des sous-titres lisibles.

Aucun chemin, aucune URL, aucun accès fichier ici : l'appelant passe
le texte déjà confiné et reçoit des cues typées en millisecondes.
"""
from __future__ import annotations

import json
import math
import re

__all__ = [
    "CaptionsImportError", "MAX_CUES", "parse_ass", "parse_transcript",
    "summarize_cues",
]

MAX_CUES = 20000
_MAX_TEXT_CHARS = 2000
_MAX_MS = 24 * 3600 * 1000
_WORD_GAP_MS = 1200
_WORD_CUE_MAX_CHARS = 84


class CaptionsImportError(ValueError):
    """Refus typé de parse : message FR, sans contenu du fichier."""


def _err(message: str) -> CaptionsImportError:
    return CaptionsImportError(message)


def _clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    return text.lstrip("\ufeff")


def _check_cue(start_ms: int, end_ms: int, text: str) -> dict:
    if not (0 <= start_ms < end_ms <= _MAX_MS):
        raise _err("cue hors limites ou fin <= début")
    text = text.strip()
    if not text or len(text) > _MAX_TEXT_CHARS:
        raise _err("texte de cue vide ou trop long")
    if any(ord(c) < 0x20 and c not in "\t\n" for c in text):
        raise _err("texte de cue avec caractères de contrôle")
    return {"start_ms": start_ms, "end_ms": end_ms, "text": text}


# ---------------------------------------------------------------------------
# ASS / SSA
# ---------------------------------------------------------------------------

_ASS_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2}):(\d{2})[.,](\d{1,3})$")
_OVERRIDE_RE = re.compile(r"\{[^}]*\}")


def _ass_time_ms(value: str) -> int:
    match = _ASS_TIME_RE.match(value.strip())
    if not match:
        raise _err("horodatage ASS invalide")
    hours, minutes, seconds = (int(match.group(i)) for i in (1, 2, 3))
    if minutes > 59 or seconds > 59:
        raise _err("horodatage ASS hors limites")
    centis = match.group(4).ljust(3, "0")
    return ((hours * 60 + minutes) * 60 + seconds) * 1000 + int(centis)


def parse_ass(text: str) -> dict:
    """Parse un fichier ASS complet -> {cues, losses}.

    Exige ``[Script Info]`` et une section ``[Events]`` avec ``Format:``
    avant le premier ``Dialogue:`` ; au moins une cue de texte réelle.
    """
    if not isinstance(text, str):
        raise _err("contenu ASS absent")
    body = _clean_text(text)
    if "[Script Info]" not in body:
        raise _err("ASS sans [Script Info]")
    cues: list[dict] = []
    losses: list[str] = []
    section = None
    fields: list[str] | None = None
    comments = 0
    empty_events = 0
    overrides = 0
    for raw_line in body.split("\n"):
        line = raw_line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if section != "events" or not line:
            continue
        if line.startswith("Format:"):
            fields = [f.strip().lower()
                      for f in line[len("Format:"):].split(",")]
            if not {"start", "end", "text"} <= set(fields):
                raise _err("Format ASS sans Start/End/Text")
            continue
        if line.startswith("Comment:"):
            comments += 1
            continue
        if not line.startswith("Dialogue:"):
            continue
        if fields is None:
            raise _err("Dialogue ASS avant Format")
        parts = line[len("Dialogue:"):].split(",", len(fields) - 1)
        if len(parts) != len(fields):
            raise _err("ligne Dialogue ASS incomplète")
        row = dict(zip(fields, parts))
        raw_text = row["text"]
        if _OVERRIDE_RE.search(raw_text):
            overrides += 1
        clean = _OVERRIDE_RE.sub("", raw_text)
        clean = clean.replace("\\N", "\n").replace("\\n", "\n")
        clean = clean.replace("\\h", " ").strip()
        if not clean:
            # Événement de dessin ({\p1}...) ou vide : perte déclarée.
            empty_events += 1
            continue
        cue = _check_cue(_ass_time_ms(row["start"]),
                         _ass_time_ms(row["end"]), clean)
        style = (row.get("style") or "").strip()
        speaker = (row.get("name") or "").strip()
        if style:
            cue["style"] = style[:80]
        if speaker:
            cue["speaker"] = speaker[:80]
        cues.append(cue)
        if len(cues) > MAX_CUES:
            raise _err("trop de cues ASS")
    if fields is None:
        raise _err("ASS sans section [Events] exploitable")
    if not cues:
        raise _err("aucun Dialogue ASS avec texte")
    cues.sort(key=lambda c: (c["start_ms"], c["end_ms"]))
    if comments:
        losses.append(f"{comments} ligne(s) Comment ignorée(s)")
    if empty_events:
        losses.append(
            f"{empty_events} événement(s) sans texte ignoré(s) "
            "(dessin/vide)")
    if overrides:
        losses.append(
            f"balises d'override retirées sur {overrides} cue(s) ; "
            "le style nommé est conservé, pas les effets fins")
    losses.append(
        "styles ASS ([V4+ Styles]) non transportés dans l'asset texte")
    return {"cues": cues, "losses": losses}


# ---------------------------------------------------------------------------
# Transcription horodatée (texte et JSON)
# ---------------------------------------------------------------------------

# [HH:MM:SS.mmm] texte | HH:MM:SS,mmm texte | [MM:SS] texte
# Séparateur optionnel : espace, tiret ou deux-points après l'heure.
_TIMED_LINE_RE = re.compile(
    r"^(?:\[(?P<bracket>\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)\]"
    r"|(?P<plain>\d{1,2}:\d{2}:\d{2}(?:[.,]\d{1,3})?))"
    r"\s*(?:[-–—:]\s*)?(?P<text>\S.*)$")


def _timed_ms(value: str) -> int:
    parts = value.replace(",", ".").split(":")
    if len(parts) == 2:
        hours, minutes, seconds = 0, int(parts[0]), float(parts[1])
    else:
        hours, minutes, seconds = int(parts[0]), int(parts[1]), \
            float(parts[2])
    if minutes > 59 or seconds >= 60:
        raise _err("horodatage de transcription hors limites")
    return int(round(((hours * 60 + minutes) * 60 + seconds) * 1000))


def _parse_transcript_text(body: str) -> dict:
    starts: list[tuple[int, str]] = []
    for raw_line in body.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        match = _TIMED_LINE_RE.match(line)
        if not match:
            raise _err(
                "ligne de transcription sans horodatage reconnu")
        stamp = match.group("bracket") or match.group("plain")
        starts.append((_timed_ms(stamp), match.group("text").strip()))
        if len(starts) > MAX_CUES:
            raise _err("trop de lignes de transcription")
    if not starts:
        raise _err("aucune ligne de transcription horodatée")
    cues = []
    for index, (start_ms, text) in enumerate(starts):
        if index and start_ms <= starts[index - 1][0]:
            raise _err("horodatages de transcription non croissants")
        end_ms = (starts[index + 1][0] if index + 1 < len(starts)
                  else start_ms + 2000)
        cues.append(_check_cue(start_ms, end_ms, text))
    return {"cues": cues, "losses": [
        "fin de cue déduite du début suivant (dernière : +2 s)"]}


def _json_time_ms(item: dict, seconds_key: str, ms_key: str) -> int:
    if ms_key in item:
        value = item[ms_key]
        if isinstance(value, bool) or not isinstance(value, int):
            raise _err("horodatage JSON invalide")
        return value
    value = item.get(seconds_key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or value < 0:
        raise _err("horodatage JSON invalide")
    return int(round(value * 1000))


def _parse_transcript_json(body: str) -> dict:
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise _err("transcription JSON invalide") from None
    if not isinstance(data, dict):
        raise _err("transcription JSON : objet requis")
    losses: list[str] = []
    for key in ("segments", "cues"):
        items = data.get(key)
        if isinstance(items, list) and items:
            if len(items) > MAX_CUES:
                raise _err("trop de segments de transcription")
            cues = []
            for item in items:
                if not isinstance(item, dict) \
                        or not isinstance(item.get("text"), str):
                    raise _err("segment de transcription invalide")
                cue = _check_cue(
                    _json_time_ms(item, "start", "start_ms"),
                    _json_time_ms(item, "end", "end_ms"),
                    item["text"])
                speaker = item.get("speaker")
                if isinstance(speaker, str) and speaker.strip():
                    cue["speaker"] = speaker.strip()[:80]
                cues.append(cue)
            cues.sort(key=lambda c: (c["start_ms"], c["end_ms"]))
            return {"cues": cues, "losses": losses}
    words = data.get("words")
    if not isinstance(words, list) or not words \
            or len(words) > 200000:
        raise _err("transcription JSON sans words/segments/cues")
    cues = []
    current: dict | None = None
    for word in words:
        if not isinstance(word, dict) \
                or not isinstance(word.get("text"), str) \
                or not word["text"].strip():
            raise _err("mot de transcription invalide")
        start_ms = _json_time_ms(word, "start", "start_ms")
        end_ms = _json_time_ms(word, "end", "end_ms")
        if not (0 <= start_ms < end_ms <= _MAX_MS):
            raise _err("timing de mot de transcription invalide")
        speaker = word.get("speaker")
        speaker = speaker.strip()[:80] \
            if isinstance(speaker, str) and speaker.strip() else None
        text = word["text"].strip()
        if current is not None and (
                speaker != current.get("speaker")
                or start_ms - current["end_ms"] > _WORD_GAP_MS
                or len(current["text"]) + 1 + len(text)
                > _WORD_CUE_MAX_CHARS):
            cues.append(_check_cue(current["start_ms"],
                                   current["end_ms"], current["text"]))
            if current.get("speaker"):
                cues[-1]["speaker"] = current["speaker"]
            current = None
            if len(cues) > MAX_CUES:
                raise _err("trop de cues de transcription")
        if current is None:
            current = {"start_ms": start_ms, "end_ms": end_ms,
                       "text": text, "speaker": speaker}
        else:
            current["end_ms"] = max(current["end_ms"], end_ms)
            current["text"] += " " + text
    if current is not None:
        cues.append(_check_cue(current["start_ms"], current["end_ms"],
                               current["text"]))
        if current.get("speaker"):
            cues[-1]["speaker"] = current["speaker"]
    losses.append(
        "mots regroupés en cues (pause > 1,2 s, locuteur ou "
        "84 caractères)")
    return {"cues": cues, "losses": losses}


def parse_transcript(text: str) -> dict:
    """Parse une transcription horodatée (texte ou JSON) -> cues."""
    if not isinstance(text, str):
        raise _err("contenu de transcription absent")
    body = _clean_text(text).strip()
    if not body:
        raise _err("transcription vide")
    if body.startswith("{"):
        return _parse_transcript_json(body)
    return _parse_transcript_text(body)


def summarize_cues(parsed: dict) -> dict:
    """Résumé publiable (sans texte) d'un parse ASS/transcription."""
    cues = parsed["cues"]
    return {
        "cue_count": len(cues),
        "first_start_ms": cues[0]["start_ms"],
        "last_end_ms": cues[-1]["end_ms"],
        "speakers": sorted({c["speaker"] for c in cues
                            if c.get("speaker")})[:20],
        "losses": list(parsed.get("losses") or []),
    }
