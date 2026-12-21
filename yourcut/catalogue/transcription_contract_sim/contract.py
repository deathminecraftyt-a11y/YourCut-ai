"""Contrat simulé de transcription IA — logique pure, aucun modèle.

Prototype catalogue YourCut : valide la *forme* d'un résultat de
transcription (type faster-whisper local) sans télécharger ni exécuter
de modèle, sans lire de fichier et sans réseau.

Choix de contrat (simulation, à confirmer avant intégration réelle) :
- temps en millisecondes entières (aller-retour SRT/VTT exact, pas de
  flottant) ; segments monotones, sans chevauchement, bornés par la
  durée déclarée de l'asset ;
- référence média par ``asset_id`` opaque uniquement : aucun chemin,
  aucune URL, aucune clé supplémentaire dans la forme dict ;
- langue déclarée (``fr``, ``fr-BE``…) + confiance langue et par
  segment, toutes finies et dans [0, 1] ;
- locuteur optionnel par segment (jeton restreint) ;
- modèle épinglé : nom + version exacte (``latest`` et plages
  refusés) + licence déclarée non vide. Aucune vérification que ce
  modèle ou cette licence existent réellement.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "ContractError",
    "ModelPin",
    "Segment",
    "Transcript",
    "Cue",
    "export_srt",
    "export_vtt",
    "parse_srt",
    "parse_vtt",
    "MAX_DURATION_MS",
    "MAX_SEGMENTS",
    "MAX_TEXT_CHARS",
    "MAX_SUBTITLE_CHARS",
]

MAX_DURATION_MS = 24 * 60 * 60 * 1000
MAX_SEGMENTS = 10_000
MAX_TEXT_CHARS = 500
MAX_SUBTITLE_CHARS = 1_000_000

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
_SPEAKER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
# Version exacte type semver, suffixe pré-release/build toléré.
_VERSION = re.compile(
    r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
_LICENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,63}$")
# Préfixe locuteur SRT : rendrait l'aller-retour ambigu s'il ouvrait le texte.
_SRT_SPEAKER_PREFIX = re.compile(r"^\[[A-Za-z0-9_-]+\]\s")
_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


class ContractError(ValueError):
    """Refus du contrat, avec code stable pour les tests et l'UI."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> ContractError:
    return ContractError(code, message)


def _check_confidence(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail("confidence_type", f"{field}: nombre attendu")
    number = float(value)
    if math.isnan(number):
        raise _fail("confidence_nan", f"{field}: NaN refusé")
    if math.isinf(number) or not 0.0 <= number <= 1.0:
        raise _fail("confidence_range", f"{field}: hors [0, 1]")
    return number + 0.0  # normalise -0.0 en 0.0


def _check_ms(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail("time_type", f"{field}: millisecondes entières attendues")
    return value


def _check_text(value: Any) -> str:
    if not isinstance(value, str):
        raise _fail("text_type", "text: chaîne attendue")
    text = value.strip()
    if not text:
        raise _fail("empty_text", "text: vide refusé")
    if len(text) > MAX_TEXT_CHARS:
        raise _fail("text_too_long", f"text: > {MAX_TEXT_CHARS} caractères")
    if "-->" in text:
        raise _fail("text_arrow", "text: '-->' casserait SRT/VTT")
    if _SRT_SPEAKER_PREFIX.match(text):
        raise _fail("text_speaker_prefix", "text: préfixe [LOCUTEUR] ambigu en SRT")
    for char in text:
        if ord(char) < 0x20 or ord(char) == 0x7F or char in _BIDI_CONTROLS:
            raise _fail("text_control", "text: caractère de contrôle refusé")
    return text


def _check_speaker(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not _SPEAKER.match(value):
        raise _fail("speaker_invalid", "speaker: jeton [A-Za-z0-9_-] attendu ou None")
    return value


@dataclass(frozen=True)
class ModelPin:
    """Modèle épinglé : nom, version exacte, licence déclarée."""

    name: str
    version: str
    licence: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _MODEL_NAME.match(self.name):
            raise _fail("model_name", "model.name: nom invalide")
        if ".." in self.name or self.name.endswith("/"):
            raise _fail("model_name", "model.name: nom invalide")
        if not isinstance(self.version, str) or not _VERSION.match(self.version):
            raise _fail(
                "model_version_not_pinned",
                "model.version: version exacte x.y.z attendue "
                "('latest' et plages refusés)",
            )
        if not isinstance(self.licence, str) or not _LICENCE.match(self.licence):
            raise _fail("model_licence", "model.licence: licence déclarée requise")


@dataclass(frozen=True)
class Segment:
    start_ms: int
    end_ms: int
    text: str
    confidence: float
    speaker: Optional[str] = None

    def __post_init__(self) -> None:
        start = _check_ms(self.start_ms, "start_ms")
        end = _check_ms(self.end_ms, "end_ms")
        if start < 0:
            raise _fail("time_negative", "start_ms: négatif refusé")
        if end <= start:
            raise _fail("time_order", "end_ms doit être > start_ms")
        object.__setattr__(self, "text", _check_text(self.text))
        object.__setattr__(
            self, "confidence", _check_confidence(self.confidence, "confidence")
        )
        object.__setattr__(self, "speaker", _check_speaker(self.speaker))


@dataclass(frozen=True)
class Cue:
    """Cue sous-titre : ce que SRT/VTT conservent (et rien de plus)."""

    start_ms: int
    end_ms: int
    text: str
    speaker: Optional[str] = None

    def __post_init__(self) -> None:
        start = _check_ms(self.start_ms, "start_ms")
        end = _check_ms(self.end_ms, "end_ms")
        if start < 0:
            raise _fail("time_negative", "start_ms: négatif refusé")
        if end <= start:
            raise _fail("time_order", "end_ms doit être > start_ms")
        object.__setattr__(self, "text", _check_text(self.text))
        object.__setattr__(self, "speaker", _check_speaker(self.speaker))


def _check_sequence(items: Sequence[Any], duration_ms: Optional[int]) -> None:
    previous: Optional[Any] = None
    for item in items:
        if duration_ms is not None and item.end_ms > duration_ms:
            raise _fail("segment_out_of_bounds", "segment au-delà de la durée asset")
        if previous is not None:
            if item.start_ms < previous.start_ms:
                raise _fail("segments_not_monotone", "starts non monotones")
            if item.start_ms < previous.end_ms:
                raise _fail("segment_overlap", "segments en chevauchement")
        previous = item


@dataclass(frozen=True)
class Transcript:
    asset_id: str
    duration_ms: int
    language: str
    language_confidence: float
    model: ModelPin
    segments: tuple[Segment, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not _ASSET_ID.match(self.asset_id):
            raise _fail(
                "asset_id_invalid",
                "asset_id: identifiant opaque attendu (pas de chemin ni d'URL)",
            )
        duration = _check_ms(self.duration_ms, "duration_ms")
        if duration <= 0 or duration > MAX_DURATION_MS:
            raise _fail("duration_bounds", "duration_ms hors bornes simulées")
        if (
            not isinstance(self.language, str)
            or not _LANGUAGE.match(self.language)
            or self.language == "und"
        ):
            raise _fail("language_invalid", "language: code déclaré type fr / fr-BE")
        object.__setattr__(
            self,
            "language_confidence",
            _check_confidence(self.language_confidence, "language_confidence"),
        )
        if not isinstance(self.model, ModelPin):
            raise _fail("model_type", "model: ModelPin attendu")
        if isinstance(self.segments, (str, bytes)) or not isinstance(
            self.segments, Sequence
        ):
            raise _fail("segments_type", "segments: séquence attendue")
        segments = tuple(self.segments)
        if not segments:
            raise _fail("segments_empty", "segments: au moins un segment")
        if len(segments) > MAX_SEGMENTS:
            raise _fail("segments_too_many", f"segments: > {MAX_SEGMENTS}")
        if not all(isinstance(s, Segment) for s in segments):
            raise _fail("segments_type", "segments: Segment attendus")
        _check_sequence(segments, duration)
        object.__setattr__(self, "segments", segments)

    def cues(self) -> tuple[Cue, ...]:
        return tuple(
            Cue(s.start_ms, s.end_ms, s.text, s.speaker) for s in self.segments
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "duration_ms": self.duration_ms,
            "language": self.language,
            "language_confidence": self.language_confidence,
            "model": {
                "name": self.model.name,
                "version": self.model.version,
                "licence": self.model.licence,
            },
            "segments": [
                {
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "text": s.text,
                    "confidence": s.confidence,
                    "speaker": s.speaker,
                }
                for s in self.segments
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Transcript":
        """Forme dict stricte : toute clé inconnue (path, url…) est refusée."""
        if not isinstance(data, Mapping):
            raise _fail("payload_type", "payload: objet attendu")
        _require_exact_keys(
            data,
            {"asset_id", "duration_ms", "language", "language_confidence",
             "model", "segments"},
            "payload",
        )
        model = data["model"]
        if not isinstance(model, Mapping):
            raise _fail("model_type", "model: objet attendu")
        _require_exact_keys(model, {"name", "version", "licence"}, "model")
        raw_segments = data["segments"]
        if isinstance(raw_segments, (str, bytes)) or not isinstance(
            raw_segments, Sequence
        ):
            raise _fail("segments_type", "segments: liste attendue")
        segments = []
        for raw in raw_segments:
            if not isinstance(raw, Mapping):
                raise _fail("segment_type", "segment: objet attendu")
            _require_exact_keys(
                raw,
                {"start_ms", "end_ms", "text", "confidence", "speaker"},
                "segment",
            )
            segments.append(
                Segment(
                    raw["start_ms"], raw["end_ms"], raw["text"],
                    raw["confidence"], raw["speaker"],
                )
            )
        return cls(
            asset_id=data["asset_id"],
            duration_ms=data["duration_ms"],
            language=data["language"],
            language_confidence=data["language_confidence"],
            model=ModelPin(model["name"], model["version"], model["licence"]),
            segments=tuple(segments),
        )


def _require_exact_keys(
    data: Mapping[str, Any], expected: set[str], where: str
) -> None:
    keys = set(data.keys())
    if keys != expected:
        raise _fail(
            "payload_keys",
            f"{where}: clés {sorted(expected)} attendues, reçu {sorted(map(str, keys))}",
        )


def _timestamp(ms: int, separator: str) -> str:
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{millis:03d}"


def export_srt(transcript: Transcript) -> str:
    """SRT : locuteur en préfixe ``[JETON]``. Confiances/modèle perdus."""
    blocks = []
    for index, cue in enumerate(transcript.cues(), start=1):
        text = f"[{cue.speaker}] {cue.text}" if cue.speaker else cue.text
        blocks.append(
            f"{index}\n{_timestamp(cue.start_ms, ',')} --> "
            f"{_timestamp(cue.end_ms, ',')}\n{text}"
        )
    return "\n\n".join(blocks) + "\n"


def _escape_vtt(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _unescape_vtt(text: str) -> str:
    return (
        text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    )


def export_vtt(transcript: Transcript) -> str:
    """WebVTT : locuteur en ``<v JETON>``, texte échappé (& < >)."""
    blocks = ["WEBVTT"]
    for cue in transcript.cues():
        escaped = _escape_vtt(cue.text)
        text = f"<v {cue.speaker}>{escaped}</v>" if cue.speaker else escaped
        blocks.append(
            f"{_timestamp(cue.start_ms, '.')} --> "
            f"{_timestamp(cue.end_ms, '.')}\n{text}"
        )
    return "\n\n".join(blocks) + "\n"


_SRT_TIMING = re.compile(
    r"^(\d{2,}):([0-5]\d):([0-5]\d),(\d{3}) --> "
    r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})$"
)
_VTT_TIMING = re.compile(
    r"^(\d{2,}):([0-5]\d):([0-5]\d)\.(\d{3}) --> "
    r"(\d{2,}):([0-5]\d):([0-5]\d)\.(\d{3})$"
)
_SRT_SPEAKER = re.compile(r"^\[([A-Za-z0-9][A-Za-z0-9_-]{0,63})\] (.+)$")
_VTT_VOICE = re.compile(r"^<v ([A-Za-z0-9][A-Za-z0-9_-]{0,63})>(.*)</v>$")


def _parse_timing(match: re.Match[str]) -> tuple[int, int]:
    parts = [int(g) for g in match.groups()]
    start = ((parts[0] * 60 + parts[1]) * 60 + parts[2]) * 1000 + parts[3]
    end = ((parts[4] * 60 + parts[5]) * 60 + parts[6]) * 1000 + parts[7]
    return start, end


def _blocks(payload: str, kind: str) -> list[list[str]]:
    if not isinstance(payload, str):
        raise _fail("subtitle_type", f"{kind}: chaîne attendue")
    if len(payload) > MAX_SUBTITLE_CHARS:
        raise _fail("subtitle_too_large", f"{kind}: entrée trop grande")
    normalized = payload.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.strip():
        raise _fail("subtitle_empty", f"{kind}: vide refusé")
    return [
        block.split("\n")
        for block in normalized.strip("\n").split("\n\n")
        if block.strip()
    ]


def _finish(cues: list[Cue]) -> tuple[Cue, ...]:
    if not cues:
        raise _fail("subtitle_empty", "aucune cue")
    if len(cues) > MAX_SEGMENTS:
        raise _fail("segments_too_many", f"cues: > {MAX_SEGMENTS}")
    _check_sequence(cues, None)
    return tuple(cues)


def parse_srt(payload: str) -> tuple[Cue, ...]:
    """Parseur strict du SRT exporté ici (indices 1..n, 1 ligne de texte)."""
    cues: list[Cue] = []
    for expected, lines in enumerate(_blocks(payload, "srt"), start=1):
        if len(lines) != 3 or lines[0] != str(expected):
            raise _fail("srt_block", f"srt: bloc {expected} mal formé")
        match = _SRT_TIMING.match(lines[1])
        if not match:
            raise _fail("srt_timing", f"srt: timing bloc {expected} invalide")
        start, end = _parse_timing(match)
        speaker_match = _SRT_SPEAKER.match(lines[2])
        if speaker_match:
            cues.append(Cue(start, end, speaker_match.group(2), speaker_match.group(1)))
        else:
            cues.append(Cue(start, end, lines[2]))
    return _finish(cues)


def parse_vtt(payload: str) -> tuple[Cue, ...]:
    """Parseur strict du VTT exporté ici (en-tête WEBVTT, 1 ligne de texte).

    NOTE/STYLE/identifiants de cue d'un VTT tiers sont refusés : ce
    n'est pas un parseur WebVTT général.
    """
    blocks = _blocks(payload, "vtt")
    if not blocks or blocks[0] != ["WEBVTT"]:
        raise _fail("vtt_header", "vtt: en-tête WEBVTT exact attendu")
    cues: list[Cue] = []
    for index, lines in enumerate(blocks[1:], start=1):
        if len(lines) != 2:
            raise _fail("vtt_block", f"vtt: bloc {index} mal formé")
        match = _VTT_TIMING.match(lines[0])
        if not match:
            raise _fail("vtt_timing", f"vtt: timing bloc {index} invalide")
        start, end = _parse_timing(match)
        voice = _VTT_VOICE.match(lines[1])
        if voice:
            cues.append(
                Cue(start, end, _unescape_vtt(voice.group(2)), voice.group(1))
            )
        else:
            if "<" in lines[1] or ">" in lines[1]:
                raise _fail("vtt_markup", f"vtt: balise non échappée bloc {index}")
            cues.append(Cue(start, end, _unescape_vtt(lines[1])))
    return _finish(cues)
