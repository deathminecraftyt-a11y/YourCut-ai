"""Transcription P1 branchée au contrat existant ``yourcut.words/1``.

Constat d'audit (``docs/parite/audio.md`` P3) : SoundCraft ne stocke que
``setup.transcription_settings {enabled, language}`` et une lane vide.
Le moteur réel existe déjà côté YourCut : ``yourcut/captions/
captions_job.py`` (faster-whisper, processus séparé) produit
``words.json`` au schéma ``yourcut.words/1``.

Ce module est la porte de contrat entre ce moteur et le reste :

- demande typée par ``asset_id`` + hash (jamais un chemin libre, jamais
  un secret), modèle en liste fermée, local par défaut — le cloud exige
  un accord explicite séparé ;
- réglages compatibles avec la coquille SoundCraft
  (``{enabled, language}``) : désactivé = refus, pas de silence ;
- résultat moteur validé strictement avant d'entrer dans la lane :
  schéma exact, mots monotones dans la durée, probabilités bornées,
  source provisoire (timings estimés) refusée comme transcription,
  aucune clé chemin/URL/secret tolérée dans le document ;
- produits dérivés purs : cues de lane, SRT/VTT assainis, recherche
  insensible aux accents, mots peu confiants, plan de coupe par le
  texte (supprimer des mots -> plages à couper fusionnées).

Le moteur est injecté (protocole) : les tests prouvent le branchement
avec un faux moteur, sans télécharger de modèle ni lancer de processus.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Protocol, Sequence

from .common import AudioContractError, check_id, check_range

__all__ = [
    "LANGUAGES",
    "MODEL_TIERS",
    "Transcript",
    "TranscriptionEngine",
    "TranscriptionRequest",
    "TranscriptionSettings",
    "Word",
    "run_transcription",
    "validate_words_document",
]

SCHEMA = "yourcut.words/1"
MODEL_TIERS = ("tiny", "base", "small", "medium", "large-v3")
LANGUAGES = ("auto", "fr", "en", "es", "de", "it", "pt", "nl", "ar")
_HASH_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_FORBIDDEN_KEYS = {"path", "file", "url", "token", "api_key", "secret",
                   "password", "authorization"}
_MAX_WORDS = 200_000


def _err(code: str, message: str) -> AudioContractError:
    return AudioContractError(code, message)


@dataclass(frozen=True)
class TranscriptionSettings:
    """Miroir typé de ``setup.transcription_settings`` (SoundCraft)."""

    enabled: bool = True
    language: str = "fr"

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _err("invalid_transcription", "enabled : booléen requis.")
        if self.language not in LANGUAGES:
            raise _err("invalid_transcription",
                       f"language : {'|'.join(LANGUAGES)} requis.")

    def to_dict(self) -> dict[str, Any]:
        return {"enabled": self.enabled, "language": self.language}


@dataclass(frozen=True)
class TranscriptionRequest:
    asset_id: str
    asset_sha256: str
    settings: TranscriptionSettings = TranscriptionSettings()
    model_tier: str = "small"
    word_timestamps: bool = True
    vad_filter: bool = True
    diarization: bool = False
    local_only: bool = True
    allow_cloud: bool = False
    duration_hint_s: Optional[float] = None

    def __post_init__(self) -> None:
        check_id(self.asset_id, "asset_id")
        if not isinstance(self.asset_sha256, str) \
                or not _HASH_RE.match(self.asset_sha256):
            raise _err("invalid_transcription",
                       "asset_sha256 : sha256:<64 hex> requis.")
        if not isinstance(self.settings, TranscriptionSettings):
            raise _err("invalid_transcription",
                       "settings : TranscriptionSettings requise.")
        if self.model_tier not in MODEL_TIERS:
            raise _err("invalid_transcription",
                       f"model_tier : {'|'.join(MODEL_TIERS)} requis "
                       "(liste fermée, pas de nom de modèle libre).")
        if self.word_timestamps is not True:
            raise _err(
                "invalid_transcription",
                "word_timestamps doit être vrai : sans timings par mot, "
                "ni lane ni édition par le texte ne sont possibles.")
        for name in ("vad_filter", "diarization", "local_only",
                     "allow_cloud"):
            if not isinstance(getattr(self, name), bool):
                raise _err("invalid_transcription",
                           f"{name} : booléen requis.")
        if not self.local_only and not self.allow_cloud:
            raise _err(
                "transcription_cloud_not_allowed",
                "Moteur non local sans accord cloud explicite : refusé "
                "(la voix ne quitte pas la machine par défaut).")
        if self.duration_hint_s is not None:
            check_range(self.duration_hint_s, "duration_hint_s",
                        0.01, 86400.0)

    def job_key(self) -> str:
        """Clé d'idempotence : même asset + mêmes paramètres = même job."""
        payload = {
            "asset_id": self.asset_id,
            "asset_sha256": self.asset_sha256,
            "settings": self.settings.to_dict(),
            "model_tier": self.model_tier,
            "word_timestamps": self.word_timestamps,
            "vad_filter": self.vad_filter,
            "diarization": self.diarization,
            "local_only": self.local_only,
        }
        canonical = json.dumps(payload, sort_keys=True,
                               separators=(",", ":")).encode("utf-8")
        return "sha256:" + hashlib.sha256(canonical).hexdigest()


class TranscriptionEngine(Protocol):
    """Moteur séparé injecté (ex. adaptateur faster-whisper existant).

    Reçoit la demande typée, renvoie un document ``yourcut.words/1``.
    Aucun chemin n'est passé ici : la résolution asset_id -> fichier
    appartient à la couche job, hors de ce contrat.
    """

    def transcribe(self, request: TranscriptionRequest) -> Mapping[str, Any]:
        ...


@dataclass(frozen=True)
class Word:
    id: str
    word: str
    start: float
    end: float
    probability: Optional[float] = None
    speaker: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id, "word": self.word,
            "start": self.start, "end": self.end,
            "probability": self.probability,
        }
        if self.speaker is not None:
            out["speaker"] = self.speaker
        return out


def _reject_forbidden_keys(node: Any, where: str) -> None:
    if isinstance(node, Mapping):
        for key, value in node.items():
            if str(key).lower() in _FORBIDDEN_KEYS:
                raise _err(
                    "transcription_forbidden_field",
                    f"Champ interdit dans le document moteur "
                    f"({where}.{key}) : ni chemin, ni URL, ni secret "
                    "ne transitent par le contrat.")
            _reject_forbidden_keys(value, f"{where}.{key}")
    elif isinstance(node, (list, tuple)):
        for item in node:
            _reject_forbidden_keys(item, where)


def _check_time(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or value < 0:
        raise _err("invalid_transcript",
                   f"{name} : temps fini >= 0 requis, reçu {value!r}.")
    return float(value)


@dataclass(frozen=True)
class Transcript:
    words: tuple[Word, ...]
    segments: tuple[dict[str, Any], ...]
    language: str
    duration_s: float
    source: str
    engine: Optional[dict[str, Any]]
    warnings: tuple[str, ...] = ()

    @property
    def text(self) -> str:
        return " ".join(w.word for w in self.words)

    def low_confidence_words(
            self, threshold: float = 0.6) -> tuple[Word, ...]:
        check_range(threshold, "threshold", 0.0, 1.0)
        return tuple(w for w in self.words
                     if w.probability is None
                     or w.probability < threshold)

    def search(self, query: str) -> list[dict[str, Any]]:
        """Recherche de phrase insensible à la casse et aux accents."""
        if not isinstance(query, str) or not query.strip():
            raise _err("invalid_transcript", "Requête de recherche vide.")
        wanted = [_norm(tok) for tok in query.split()]
        wanted = [tok for tok in wanted if tok]
        if not wanted:
            raise _err("invalid_transcript", "Requête sans mot cherchable.")
        heard = [_norm(w.word) for w in self.words]
        hits: list[dict[str, Any]] = []
        for i in range(len(heard) - len(wanted) + 1):
            if heard[i:i + len(wanted)] == wanted:
                span = self.words[i:i + len(wanted)]
                hits.append({
                    "word_ids": [w.id for w in span],
                    "start_s": span[0].start,
                    "end_s": span[-1].end,
                    "text": " ".join(w.word for w in span),
                })
        return hits

    def cues(self, max_chars: int = 42,
             max_duration_s: float = 4.0) -> list[dict[str, Any]]:
        """Cues de lane/sous-titres depuis les mots (jamais à cheval
        sur une pause > 0,8 s ni une ponctuation finale)."""
        if isinstance(max_chars, bool) or not isinstance(max_chars, int) \
                or not 10 <= max_chars <= 120:
            raise _err("invalid_transcript", "max_chars : 10..120 requis.")
        check_range(max_duration_s, "max_duration_s", 0.5, 15.0)
        cues: list[dict[str, Any]] = []
        current: list[Word] = []

        def flush() -> None:
            if not current:
                return
            text = " ".join(w.word for w in current)
            speaker = current[0].speaker
            if speaker and all(w.speaker == speaker for w in current):
                text = f"{speaker}: {text}"
            cues.append({
                "id": f"c{len(cues) + 1:03d}",
                "text": _sanitize(text),
                "start_s": round(current[0].start, 3),
                "end_s": round(current[-1].end, 3),
                "word_ids": [w.id for w in current],
            })
            current.clear()

        for word in self.words:
            if current:
                gap = word.start - current[-1].end
                length = len(" ".join(w.word for w in current)) \
                    + 1 + len(word.word)
                duration = word.end - current[0].start
                if gap > 0.8 or length > max_chars \
                        or duration > max_duration_s \
                        or current[-1].word.endswith((".", "!", "?")):
                    flush()
            current.append(word)
        flush()
        return cues

    def to_srt(self) -> str:
        lines = []
        for i, cue in enumerate(self.cues(), 1):
            lines.append(
                f"{i}\n{_srt_time(cue['start_s'])} --> "
                f"{_srt_time(cue['end_s'])}\n{cue['text']}\n")
        return "\n".join(lines)

    def to_vtt(self) -> str:
        lines = ["WEBVTT\n"]
        for cue in self.cues():
            lines.append(
                f"{_srt_time(cue['start_s']).replace(',', '.')} --> "
                f"{_srt_time(cue['end_s']).replace(',', '.')}\n"
                f"{cue['text']}\n")
        return "\n".join(lines)

    def cut_plan(self, word_ids: Sequence[str], pad_ms: float = 80.0,
                 merge_gap_ms: float = 120.0) -> dict[str, Any]:
        """Édition par le texte : mots supprimés -> plages à couper.

        Plan seulement (aucune coupe appliquée) : l'appelant le soumet
        à l'approbation comme tout plan YourCut.
        """
        check_range(pad_ms, "pad_ms", 0.0, 1000.0)
        check_range(merge_gap_ms, "merge_gap_ms", 0.0, 2000.0)
        by_id = {w.id: w for w in self.words}
        unknown = [wid for wid in word_ids if wid not in by_id]
        if unknown:
            raise _err("invalid_transcript",
                       f"word_ids inconnus : {unknown}.")
        if not word_ids:
            raise _err("invalid_transcript",
                       "Aucun mot à supprimer : plan vide refusé.")
        pad = pad_ms / 1000.0
        ranges = sorted(
            (max(0.0, by_id[wid].start - pad),
             min(self.duration_s, by_id[wid].end + pad))
            for wid in set(word_ids))
        merged: list[list[float]] = []
        for start, end in ranges:
            if merged and start - merged[-1][1] <= merge_gap_ms / 1000.0:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        cuts = [{"start_s": round(s, 3), "end_s": round(e, 3)}
                for s, e in merged]
        removed = round(sum(e - s for s, e in merged), 3)
        keep: list[dict[str, float]] = []
        cursor = 0.0
        for start, end in merged:
            if start > cursor:
                keep.append({"start_s": round(cursor, 3),
                             "end_s": round(start, 3)})
            cursor = max(cursor, end)
        if cursor < self.duration_s:
            keep.append({"start_s": round(cursor, 3),
                         "end_s": round(self.duration_s, 3)})
        return {"cuts": cuts, "keep": keep, "removed_s": removed,
                "word_ids": sorted(set(word_ids))}


def _norm(token: str) -> str:
    decomposed = unicodedata.normalize("NFKD", token.lower())
    stripped = "".join(c for c in decomposed
                       if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9']", "", stripped)


def _sanitize(text: str) -> str:
    """Le texte transcrit est une donnée, jamais du balisage."""
    text = re.sub(r"\{[^}]*\}", "", str(text))
    text = "".join(ch if ch >= " " and ch != "\x7f" else " "
                   for ch in text)
    return " ".join(text.split()).replace("-->", "->")


def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def validate_words_document(
    document: Mapping[str, Any],
    expected_language: Optional[str] = None,
) -> Transcript:
    """Valide un document moteur ``yourcut.words/1`` avant la lane."""
    if not isinstance(document, Mapping):
        raise _err("invalid_transcript", "Document moteur non-objet.")
    _reject_forbidden_keys(document, "document")
    if document.get("schema") != SCHEMA:
        raise _err("invalid_transcript",
                   f"schema {SCHEMA!r} requis, reçu "
                   f"{document.get('schema')!r}.")
    source = document.get("source")
    if not isinstance(source, str) or not source:
        raise _err("invalid_transcript", "source moteur requise.")
    if "provisional" in source:
        raise _err(
            "transcription_provisional",
            "Timings provisoires estimés, pas mesurés sur la voix : "
            "refusés comme transcription (relancer le moteur réel).")
    language = document.get("language")
    if not isinstance(language, str) or not language:
        raise _err("invalid_transcript", "language détectée requise.")
    if expected_language and expected_language != "auto" \
            and language != expected_language:
        raise _err(
            "transcription_language_mismatch",
            f"Langue demandée {expected_language}, moteur a rendu "
            f"{language} : résultat refusé plutôt que mal étiqueté.")
    duration = _check_time(document.get("duration_s"), "duration_s")
    if duration == 0.0:
        raise _err("invalid_transcript", "duration_s doit être > 0.")
    engine = document.get("engine")
    if engine is not None and not isinstance(engine, Mapping):
        raise _err("invalid_transcript", "engine : objet ou null requis.")

    raw_words = document.get("words")
    if not isinstance(raw_words, (list, tuple)) \
            or len(raw_words) > _MAX_WORDS:
        raise _err("invalid_transcript",
                   f"words : liste de 0..{_MAX_WORDS} requise.")
    words: list[Word] = []
    seen_ids: set[str] = set()
    previous_start = -1.0
    warnings: list[str] = []
    for raw in raw_words:
        if not isinstance(raw, Mapping):
            raise _err("invalid_transcript", "Mot moteur non-objet.")
        word_id = check_id(raw.get("id"), "word.id")
        if word_id in seen_ids:
            raise _err("invalid_transcript",
                       f"word.id en double : {word_id}.")
        seen_ids.add(word_id)
        text = raw.get("word")
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 200:
            raise _err("invalid_transcript",
                       f"Mot {word_id} : texte 1..200 requis.")
        start = _check_time(raw.get("start"), f"{word_id}.start")
        end = _check_time(raw.get("end"), f"{word_id}.end")
        if end <= start:
            raise _err("invalid_transcript",
                       f"Mot {word_id} : fin <= début.")
        if start < previous_start:
            raise _err("invalid_transcript",
                       f"Mot {word_id} : timings non monotones.")
        previous_start = start
        if end > duration + 0.25:
            raise _err(
                "invalid_transcript",
                f"Mot {word_id} finit à {end}s après la durée "
                f"déclarée {duration}s.")
        probability = raw.get("probability")
        if probability is not None:
            probability = check_range(
                probability, f"{word_id}.probability", 0.0, 1.0)
        speaker = raw.get("speaker")
        if speaker is not None:
            speaker = check_id(speaker, f"{word_id}.speaker")
        words.append(Word(id=word_id, word=text.strip(), start=start,
                          end=end, probability=probability,
                          speaker=speaker))
    if not words:
        warnings.append("aucun mot transcrit (silence ou VAD trop strict).")
    if any(w.probability is None for w in words):
        warnings.append(
            "probabilités absentes sur certains mots : confiance "
            "inconnue, à relire avant publication.")

    raw_segments = document.get("segments") or []
    if not isinstance(raw_segments, (list, tuple)):
        raise _err("invalid_transcript", "segments : liste requise.")
    segments: list[dict[str, Any]] = []
    previous_end = 0.0
    for raw in raw_segments:
        if not isinstance(raw, Mapping):
            raise _err("invalid_transcript", "Segment non-objet.")
        start = _check_time(raw.get("start"), "segment.start")
        end = _check_time(raw.get("end"), "segment.end")
        text = raw.get("text")
        if end <= start or not isinstance(text, str) or not text.strip():
            raise _err("invalid_transcript",
                       "Segment : fin > début et texte requis.")
        if start < previous_end - 0.25:
            raise _err("invalid_transcript",
                       "Segments qui se recouvrent fortement.")
        previous_end = max(previous_end, end)
        segment = {"start": start, "end": end, "text": text.strip()}
        if raw.get("speaker") is not None:
            segment["speaker"] = check_id(raw["speaker"],
                                           "segment.speaker")
        segments.append(segment)

    return Transcript(
        words=tuple(words), segments=tuple(segments),
        language=language, duration_s=duration, source=source,
        engine=dict(engine) if engine else None,
        warnings=tuple(warnings))


def run_transcription(
    request: TranscriptionRequest,
    engine: TranscriptionEngine,
) -> Transcript:
    """Branchement complet : demande -> moteur injecté -> validation.

    Fail-closed : transcription désactivée dans les réglages, moteur
    sans méthode, modèle rendu différent du palier demandé ou durée
    incohérente avec l'indice = refus typé, rien n'entre dans la lane.
    """
    if not isinstance(request, TranscriptionRequest):
        raise _err("invalid_transcription",
                   "TranscriptionRequest typée requise.")
    if not request.settings.enabled:
        raise _err(
            "transcription_disabled",
            "Transcription désactivée dans les réglages "
            "(setup.transcription_settings.enabled=false).")
    transcribe = getattr(engine, "transcribe", None)
    if not callable(transcribe):
        raise _err("invalid_transcription",
                   "Moteur sans méthode transcribe(request).")
    document = transcribe(request)
    transcript = validate_words_document(
        document, expected_language=request.settings.language)
    if transcript.engine is not None:
        model = transcript.engine.get("model")
        if model is not None and model != request.model_tier:
            raise _err(
                "transcription_model_mismatch",
                f"Palier demandé {request.model_tier}, moteur a "
                f"utilisé {model!r} : refusé (reproductibilité).")
    if request.duration_hint_s is not None:
        tolerance = max(1.0, 0.05 * request.duration_hint_s)
        if abs(transcript.duration_s - request.duration_hint_s) > tolerance:
            raise _err(
                "transcription_duration_mismatch",
                f"Durée moteur {transcript.duration_s}s vs asset "
                f"{request.duration_hint_s}s : mauvais asset probable.")
    return transcript
