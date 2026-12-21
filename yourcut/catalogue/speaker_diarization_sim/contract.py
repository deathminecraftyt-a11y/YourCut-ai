"""Contrat simulé de diarisation locuteurs IA — logique pure, aucun modèle.

Prototype catalogue YourCut (fonctionnalités 561/562 : séparation des
intervenants, changements de locuteur). Il valide la *forme* d'un
résultat de diarisation sans télécharger ni exécuter de modèle, sans
lire de fichier audio et sans réseau.

Diarisation ≠ identification (fonctionnalité 560, moteur séparé) :
- les locuteurs sont des étiquettes **anonymes et bornées**
  ``SPEAKER_00`` … ``SPEAKER_15``, numérotées par ordre de première
  apparition ; aucun nom, aucun identifiant de personne, aucune
  empreinte vocale (voiceprint/embedding) n'est accepté, même en clé
  supplémentaire du payload dict (``identity_forbidden``) ;
- portée ``single_asset`` obligatoire : ``SPEAKER_00`` d'un asset ne
  désigne **rien** dans un autre asset ; le contrat n'offre aucune API
  de correspondance étiquette → personne ni entre assets ;
- ``simulated: true`` obligatoire : ce prototype ne prétend pas qu'un
  moteur réel a tourné. Le moteur déclaré (nom/version/licence) est
  épinglé en forme seulement, son existence n'est pas vérifiée.

Choix de contrat (simulation, à confirmer avant intégration réelle) :
- temps en millisecondes entières, segments monotones et **sans
  chevauchement** (la parole simultanée de deux locuteurs est donc
  hors périmètre v1 : refusée, pas approximée en silence) ; les
  segments qui se touchent (fin == début suivant) sont autorisés ;
- texte optionnel par segment (diarisation seule possible) ; SRT/VTT
  toujours étiquetés, aller-retour exact sur les cues ;
- base de consentement déclarée obligatoire dans la demande, sans
  valeur par défaut : la voix reste une donnée sensible même anonyme.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "ContractError",
    "EnginePin",
    "DiarizationRequest",
    "SpeakerSegment",
    "DiarizationResult",
    "Cue",
    "check_result_against_request",
    "canonicalize_segments",
    "speaker_label",
    "export_srt",
    "export_vtt",
    "parse_srt",
    "parse_vtt",
    "SCHEMA",
    "SCOPE",
    "MAX_SPEAKERS",
    "MAX_SEGMENTS",
    "MAX_DURATION_MS",
    "MIN_SEGMENT_MS",
    "MAX_MERGE_GAP_MS",
    "MAX_TEXT_CHARS",
    "MAX_SUBTITLE_CHARS",
    "CONSENT_BASES",
]

SCHEMA = "yourcut.speaker-diarization-sim/1"
SCOPE = "single_asset"
MAX_SPEAKERS = 16
MAX_SEGMENTS = 20_000
MAX_DURATION_MS = 24 * 60 * 60 * 1000
MIN_SEGMENT_MS = 100
MAX_MERGE_GAP_MS = 2_000
MAX_TEXT_CHARS = 500
MAX_SUBTITLE_CHARS = 1_000_000
CONSENT_BASES = frozenset(
    {"self_recorded", "participants_consented", "public_broadcast"}
)

_ASSET_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
# Étiquette anonyme canonique uniquement : SPEAKER_00 … SPEAKER_15.
_SPEAKER = re.compile(r"^SPEAKER_(0[0-9]|1[0-5])$")
_ENGINE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
_VERSION = re.compile(
    r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$"
)
_LICENCE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,63}$")
# Un texte ouvrant par [SPEAKER_nn] rendrait l'aller-retour SRT ambigu.
_SRT_LABEL_PREFIX = re.compile(r"^\[SPEAKER_\d{2}\](\s|$)")
_BIDI_CONTROLS = frozenset("‪‫‬‭‮⁦⁧⁨⁩")
# Clés d'identification vocale/personnelle : refusées nommément, avant
# même le contrôle des clés exactes, pour un message sans ambiguïté.
_IDENTITY_KEYS = frozenset(
    {
        "name", "speaker_name", "display_name", "identity", "person",
        "person_id", "speaker_id", "voiceprint", "voice_print",
        "embedding", "embeddings", "voice_embedding", "face", "email",
        "phone", "biometric", "biometrics",
    }
)


class ContractError(ValueError):
    """Refus du contrat, avec code stable pour les tests et l'UI."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> ContractError:
    return ContractError(code, message)


def _check_ms(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail("time_type", f"{field}: millisecondes entières attendues")
    return value


def _check_confidence(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _fail("confidence_type", "confidence: nombre attendu")
    number = float(value)
    if math.isnan(number):
        raise _fail("confidence_nan", "confidence: NaN refusé")
    if math.isinf(number) or not 0.0 <= number <= 1.0:
        raise _fail("confidence_range", "confidence: hors [0, 1]")
    return number + 0.0  # normalise -0.0 en 0.0


def _check_speaker(value: Any) -> str:
    if not isinstance(value, str) or not _SPEAKER.match(value):
        raise _fail(
            "speaker_not_anonymous_label",
            "speaker: étiquette anonyme SPEAKER_00…SPEAKER_15 attendue "
            "(aucun nom ni identifiant de personne)",
        )
    return value


def _speaker_index(label: str) -> int:
    return int(label.rsplit("_", 1)[1])


def speaker_label(index: int) -> str:
    if isinstance(index, bool) or not isinstance(index, int) or not (
        0 <= index < MAX_SPEAKERS
    ):
        raise _fail(
            "speaker_index_bounds",
            f"index locuteur hors [0, {MAX_SPEAKERS - 1}]",
        )
    return f"SPEAKER_{index:02d}"


def _check_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise _fail("text_type", "text: chaîne ou None attendu")
    text = value.strip()
    if not text:
        raise _fail(
            "empty_text", "text: vide refusé (utiliser None si pas de texte)"
        )
    if len(text) > MAX_TEXT_CHARS:
        raise _fail("text_too_long", f"text: > {MAX_TEXT_CHARS} caractères")
    if not unicodedata.is_normalized("NFC", text):
        raise _fail("text_not_nfc", "text: forme NFC obligatoire")
    if "-->" in text:
        raise _fail("text_arrow", "text: '-->' casserait SRT/VTT")
    if _SRT_LABEL_PREFIX.match(text):
        raise _fail(
            "text_speaker_prefix", "text: préfixe [SPEAKER_nn] ambigu en SRT"
        )
    for char in text:
        if ord(char) < 0x20 or ord(char) == 0x7F or char in _BIDI_CONTROLS:
            raise _fail("text_control", "text: caractère de contrôle refusé")
    return text


def _check_asset_duration(asset_id: Any, duration_ms: Any) -> int:
    if not isinstance(asset_id, str) or not _ASSET_ID.match(asset_id):
        raise _fail(
            "asset_id_invalid",
            "asset_id: identifiant opaque attendu (pas de chemin ni d'URL)",
        )
    duration = _check_ms(duration_ms, "duration_ms")
    if duration <= 0 or duration > MAX_DURATION_MS:
        raise _fail("duration_bounds", "duration_ms hors bornes simulées")
    return duration


@dataclass(frozen=True)
class EnginePin:
    """Moteur déclaré : nom, version exacte, licence déclarée.

    Forme seulement — aucun moteur réel n'est exécuté ni vérifié ici.
    """

    name: str
    version: str
    licence: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _ENGINE_NAME.match(self.name):
            raise _fail("engine_name", "engine.name: nom invalide")
        if ".." in self.name or self.name.endswith("/"):
            raise _fail("engine_name", "engine.name: nom invalide")
        if not isinstance(self.version, str) or not _VERSION.match(self.version):
            raise _fail(
                "engine_version_not_pinned",
                "engine.version: version exacte x.y.z attendue "
                "('latest' et plages refusés)",
            )
        if not isinstance(self.licence, str) or not _LICENCE.match(self.licence):
            raise _fail("engine_licence", "engine.licence: licence déclarée requise")


@dataclass(frozen=True)
class DiarizationRequest:
    """Demande bornée : nombre de locuteurs attendu + consentement déclaré."""

    asset_id: str
    duration_ms: int
    consent_basis: str
    min_speakers: int = 1
    max_speakers: int = MAX_SPEAKERS

    def __post_init__(self) -> None:
        _check_asset_duration(self.asset_id, self.duration_ms)
        if self.consent_basis not in CONSENT_BASES:
            raise _fail(
                "consent_basis_invalid",
                f"consent_basis: une de {sorted(CONSENT_BASES)} attendue, "
                "déclarée explicitement",
            )
        for field, value in (
            ("min_speakers", self.min_speakers),
            ("max_speakers", self.max_speakers),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise _fail("speaker_bounds_type", f"{field}: entier attendu")
        if not 1 <= self.min_speakers <= MAX_SPEAKERS:
            raise _fail(
                "speaker_bounds", f"min_speakers hors [1, {MAX_SPEAKERS}]"
            )
        if not 1 <= self.max_speakers <= MAX_SPEAKERS:
            raise _fail(
                "speaker_bounds", f"max_speakers hors [1, {MAX_SPEAKERS}]"
            )
        if self.min_speakers > self.max_speakers:
            raise _fail("speaker_bounds", "min_speakers > max_speakers")


@dataclass(frozen=True)
class SpeakerSegment:
    start_ms: int
    end_ms: int
    speaker: str
    confidence: float
    text: Optional[str] = None

    def __post_init__(self) -> None:
        start = _check_ms(self.start_ms, "start_ms")
        end = _check_ms(self.end_ms, "end_ms")
        if start < 0:
            raise _fail("time_negative", "start_ms: négatif refusé")
        if end <= start:
            raise _fail("time_order", "end_ms doit être > start_ms")
        if end - start < MIN_SEGMENT_MS:
            raise _fail(
                "segment_too_short",
                f"segment < {MIN_SEGMENT_MS} ms refusé (anti-rebond)",
            )
        object.__setattr__(self, "speaker", _check_speaker(self.speaker))
        object.__setattr__(self, "confidence", _check_confidence(self.confidence))
        object.__setattr__(self, "text", _check_text(self.text))

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass(frozen=True)
class Cue:
    """Cue sous-titre étiquetée : ce que SRT/VTT conservent (et rien de plus)."""

    start_ms: int
    end_ms: int
    speaker: str
    text: Optional[str] = None

    def __post_init__(self) -> None:
        start = _check_ms(self.start_ms, "start_ms")
        end = _check_ms(self.end_ms, "end_ms")
        if start < 0:
            raise _fail("time_negative", "start_ms: négatif refusé")
        if end <= start:
            raise _fail("time_order", "end_ms doit être > start_ms")
        if end - start < MIN_SEGMENT_MS:
            raise _fail(
                "segment_too_short",
                f"cue < {MIN_SEGMENT_MS} ms refusée (anti-rebond)",
            )
        object.__setattr__(self, "speaker", _check_speaker(self.speaker))
        object.__setattr__(self, "text", _check_text(self.text))


def _check_sequence(
    items: Sequence[Any], duration_ms: Optional[int]
) -> None:
    """Monotonie stricte des débuts, aucun chevauchement, bornes asset."""
    previous: Optional[Any] = None
    for item in items:
        if duration_ms is not None and item.end_ms > duration_ms:
            raise _fail(
                "segment_out_of_bounds", "segment au-delà de la durée asset"
            )
        if previous is not None:
            if item.start_ms < previous.start_ms:
                raise _fail("segments_not_monotone", "starts non monotones")
            if item.start_ms < previous.end_ms:
                raise _fail(
                    "segment_overlap",
                    "segments en chevauchement refusés (parole simultanée "
                    "hors périmètre v1)",
                )
        previous = item


def _check_canonical_order(segments: Sequence[SpeakerSegment]) -> None:
    """Étiquettes par ordre de première apparition, sans trou ni fantôme."""
    seen: list[str] = []
    for segment in segments:
        if segment.speaker not in seen:
            expected = speaker_label(len(seen))
            if segment.speaker != expected:
                raise _fail(
                    "speaker_order_not_canonical",
                    f"première apparition attendue {expected}, "
                    f"reçu {segment.speaker} (renuméroter via "
                    "canonicalize_segments)",
                )
            seen.append(segment.speaker)


@dataclass(frozen=True)
class DiarizationResult:
    asset_id: str
    duration_ms: int
    engine: EnginePin
    segments: tuple[SpeakerSegment, ...]
    simulated: bool = True
    scope: str = SCOPE

    def __post_init__(self) -> None:
        _check_asset_duration(self.asset_id, self.duration_ms)
        if self.simulated is not True:
            raise _fail(
                "not_simulated",
                "simulated: true obligatoire (prototype, aucun moteur réel)",
            )
        if self.scope != SCOPE:
            raise _fail(
                "scope_not_single_asset",
                "scope: 'single_asset' obligatoire (étiquettes non "
                "comparables entre assets, anti-identification)",
            )
        if not isinstance(self.engine, EnginePin):
            raise _fail("engine_type", "engine: EnginePin attendu")
        if isinstance(self.segments, (str, bytes)) or not isinstance(
            self.segments, Sequence
        ):
            raise _fail("segments_type", "segments: séquence attendue")
        segments = tuple(self.segments)
        if not segments:
            raise _fail("segments_empty", "segments: au moins un segment")
        if len(segments) > MAX_SEGMENTS:
            raise _fail("segments_too_many", f"segments: > {MAX_SEGMENTS}")
        if not all(isinstance(s, SpeakerSegment) for s in segments):
            raise _fail("segments_type", "segments: SpeakerSegment attendus")
        _check_sequence(segments, self.duration_ms)
        _check_canonical_order(segments)
        object.__setattr__(self, "segments", segments)

    @property
    def speakers(self) -> tuple[str, ...]:
        seen: list[str] = []
        for segment in self.segments:
            if segment.speaker not in seen:
                seen.append(segment.speaker)
        return tuple(seen)

    @property
    def speaker_count(self) -> int:
        return len(self.speakers)

    def stats(self) -> dict[str, dict[str, Any]]:
        """Par locuteur anonyme : segments, parole ms, part de la parole."""
        speech_total = sum(s.duration_ms for s in self.segments)
        out: dict[str, dict[str, Any]] = {}
        for label in self.speakers:
            own = [s for s in self.segments if s.speaker == label]
            speech = sum(s.duration_ms for s in own)
            out[label] = {
                "segments": len(own),
                "speech_ms": speech,
                "share_of_speech": speech / speech_total,
            }
        return out

    def coverage(self) -> dict[str, int]:
        speech = sum(s.duration_ms for s in self.segments)
        return {
            "speech_ms": speech,
            "non_speech_ms": self.duration_ms - speech,
            "duration_ms": self.duration_ms,
        }

    def changes(self) -> tuple[dict[str, Any], ...]:
        """Changements de locuteur entre segments consécutifs (562)."""
        out = []
        for previous, current in zip(self.segments, self.segments[1:]):
            if current.speaker != previous.speaker:
                out.append(
                    {
                        "at_ms": current.start_ms,
                        "from_speaker": previous.speaker,
                        "to_speaker": current.speaker,
                    }
                )
        return tuple(out)

    def merge_adjacent(
        self, max_gap_ms: int = 300
    ) -> tuple[SpeakerSegment, ...]:
        """Fusionne les segments consécutifs du même locuteur si le trou
        entre eux est ≤ ``max_gap_ms`` (borné). Confiance fusionnée =
        moyenne pondérée par la durée ; textes joints par une espace
        (un seul texte présent : conservé, timing élargi au segment
        fusionné). Ne modifie pas le résultat d'origine.
        """
        if isinstance(max_gap_ms, bool) or not isinstance(max_gap_ms, int):
            raise _fail("merge_gap_type", "max_gap_ms: entier attendu")
        if not 0 <= max_gap_ms <= MAX_MERGE_GAP_MS:
            raise _fail(
                "merge_gap_bounds",
                f"max_gap_ms hors [0, {MAX_MERGE_GAP_MS}]",
            )
        merged: list[SpeakerSegment] = []
        for segment in self.segments:
            if (
                merged
                and merged[-1].speaker == segment.speaker
                and segment.start_ms - merged[-1].end_ms <= max_gap_ms
            ):
                last = merged.pop()
                total = last.duration_ms + segment.duration_ms
                confidence = (
                    last.confidence * last.duration_ms
                    + segment.confidence * segment.duration_ms
                ) / total
                texts = [t for t in (last.text, segment.text) if t]
                merged.append(
                    SpeakerSegment(
                        last.start_ms,
                        segment.end_ms,
                        last.speaker,
                        confidence,
                        " ".join(texts) if texts else None,
                    )
                )
            else:
                merged.append(segment)
        return tuple(merged)

    def cues(self) -> tuple[Cue, ...]:
        return tuple(
            Cue(s.start_ms, s.end_ms, s.speaker, s.text) for s in self.segments
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "simulated": True,
            "scope": SCOPE,
            "asset_id": self.asset_id,
            "duration_ms": self.duration_ms,
            "engine": {
                "name": self.engine.name,
                "version": self.engine.version,
                "licence": self.engine.licence,
            },
            "segments": [
                {
                    "start_ms": s.start_ms,
                    "end_ms": s.end_ms,
                    "speaker": s.speaker,
                    "confidence": s.confidence,
                    "text": s.text,
                }
                for s in self.segments
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "DiarizationResult":
        """Forme dict stricte : clés inconnues refusées, clés
        d'identification refusées nommément (``identity_forbidden``)."""
        if not isinstance(data, Mapping):
            raise _fail("payload_type", "payload: objet attendu")
        _reject_identity_keys(data, "payload")
        _require_exact_keys(
            data,
            {"schema", "simulated", "scope", "asset_id", "duration_ms",
             "engine", "segments"},
            "payload",
        )
        if data["schema"] != SCHEMA:
            raise _fail("schema_mismatch", f"schema: {SCHEMA} attendu")
        engine = data["engine"]
        if not isinstance(engine, Mapping):
            raise _fail("engine_type", "engine: objet attendu")
        # Pas de filtre identité ici : engine.name est le nom du moteur
        # déclaré, et les clés exactes ci-dessous ferment déjà la forme.
        _require_exact_keys(engine, {"name", "version", "licence"}, "engine")
        raw_segments = data["segments"]
        if isinstance(raw_segments, (str, bytes)) or not isinstance(
            raw_segments, Sequence
        ):
            raise _fail("segments_type", "segments: liste attendue")
        segments = []
        for raw in raw_segments:
            if not isinstance(raw, Mapping):
                raise _fail("segment_type", "segment: objet attendu")
            _reject_identity_keys(raw, "segment")
            _require_exact_keys(
                raw,
                {"start_ms", "end_ms", "speaker", "confidence", "text"},
                "segment",
            )
            segments.append(
                SpeakerSegment(
                    raw["start_ms"], raw["end_ms"], raw["speaker"],
                    raw["confidence"], raw["text"],
                )
            )
        return cls(
            asset_id=data["asset_id"],
            duration_ms=data["duration_ms"],
            engine=EnginePin(engine["name"], engine["version"], engine["licence"]),
            segments=tuple(segments),
            simulated=data["simulated"],
            scope=data["scope"],
        )


def _reject_identity_keys(data: Mapping[str, Any], where: str) -> None:
    found = sorted(set(data.keys()) & _IDENTITY_KEYS)
    if found:
        raise _fail(
            "identity_forbidden",
            f"{where}: identification vocale/personnelle interdite "
            f"dans ce contrat, clés refusées {found}",
        )


def _require_exact_keys(
    data: Mapping[str, Any], expected: set[str], where: str
) -> None:
    keys = set(data.keys())
    if keys != expected:
        raise _fail(
            "payload_keys",
            f"{where}: clés {sorted(expected)} attendues, "
            f"reçu {sorted(map(str, keys))}",
        )


def check_result_against_request(
    request: DiarizationRequest, result: DiarizationResult
) -> bool:
    """Le résultat répond-il à la demande bornée ? Sinon refus codé."""
    if not isinstance(request, DiarizationRequest):
        raise _fail("request_type", "request: DiarizationRequest attendu")
    if not isinstance(result, DiarizationResult):
        raise _fail("result_type", "result: DiarizationResult attendu")
    if result.asset_id != request.asset_id:
        raise _fail("asset_mismatch", "asset_id résultat ≠ demande")
    if result.duration_ms != request.duration_ms:
        raise _fail("duration_mismatch", "duration_ms résultat ≠ demande")
    if not request.min_speakers <= result.speaker_count <= request.max_speakers:
        raise _fail(
            "speaker_count_out_of_request_bounds",
            f"{result.speaker_count} locuteurs hors "
            f"[{request.min_speakers}, {request.max_speakers}] demandés",
        )
    return True


def canonicalize_segments(
    segments: Sequence[SpeakerSegment],
) -> tuple[SpeakerSegment, ...]:
    """Renumérote des étiquettes anonymes quelconques (trous, ordre
    arbitraire) par ordre de première apparition. N'accepte que des
    étiquettes ``SPEAKER_nn`` déjà anonymes : ce n'est pas une porte
    d'entrée pour des noms."""
    if isinstance(segments, (str, bytes)) or not isinstance(segments, Sequence):
        raise _fail("segments_type", "segments: séquence attendue")
    items = tuple(segments)
    if not items:
        raise _fail("segments_empty", "segments: au moins un segment")
    if len(items) > MAX_SEGMENTS:
        raise _fail("segments_too_many", f"segments: > {MAX_SEGMENTS}")
    if not all(isinstance(s, SpeakerSegment) for s in items):
        raise _fail("segments_type", "segments: SpeakerSegment attendus")
    _check_sequence(items, None)
    mapping: dict[str, str] = {}
    out = []
    for segment in items:
        if segment.speaker not in mapping:
            if len(mapping) >= MAX_SPEAKERS:
                raise _fail(
                    "too_many_speakers", f"> {MAX_SPEAKERS} locuteurs"
                )
            mapping[segment.speaker] = speaker_label(len(mapping))
        out.append(
            SpeakerSegment(
                segment.start_ms, segment.end_ms,
                mapping[segment.speaker], segment.confidence, segment.text,
            )
        )
    return tuple(out)


def _timestamp(ms: int, separator: str) -> str:
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{millis:03d}"


def export_srt(result: DiarizationResult) -> str:
    """SRT étiqueté : ``[SPEAKER_nn] texte``, ou ``[SPEAKER_nn]`` seul
    sans texte. Confiances/moteur/portée perdus (voir doc)."""
    blocks = []
    for index, cue in enumerate(result.cues(), start=1):
        text = f"[{cue.speaker}] {cue.text}" if cue.text else f"[{cue.speaker}]"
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


def export_vtt(result: DiarizationResult) -> str:
    """WebVTT étiqueté : ``<v SPEAKER_nn>texte</v>`` (texte échappé,
    vide si diarisation seule)."""
    blocks = ["WEBVTT"]
    for cue in result.cues():
        escaped = _escape_vtt(cue.text) if cue.text else ""
        blocks.append(
            f"{_timestamp(cue.start_ms, '.')} --> "
            f"{_timestamp(cue.end_ms, '.')}\n"
            f"<v {cue.speaker}>{escaped}</v>"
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
_SRT_CUE = re.compile(r"^\[(SPEAKER_\d{2})\](?: (.+))?$")
_VTT_CUE = re.compile(r"^<v (SPEAKER_\d{2})>(.*)</v>$")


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
    # Même canon que le résultat : première apparition 00, 01, …
    seen: list[str] = []
    for cue in cues:
        if cue.speaker not in seen:
            if cue.speaker != speaker_label(len(seen)):
                raise _fail(
                    "speaker_order_not_canonical",
                    "cues: étiquettes non canoniques (première "
                    "apparition SPEAKER_00, SPEAKER_01, …)",
                )
            seen.append(cue.speaker)
    return tuple(cues)


def parse_srt(payload: str) -> tuple[Cue, ...]:
    """Parseur strict du SRT étiqueté exporté ici (indices 1..n, une
    ligne, étiquette anonyme obligatoire sur chaque cue)."""
    cues: list[Cue] = []
    for expected, lines in enumerate(_blocks(payload, "srt"), start=1):
        if len(lines) != 3 or lines[0] != str(expected):
            raise _fail("srt_block", f"srt: bloc {expected} mal formé")
        match = _SRT_TIMING.match(lines[1])
        if not match:
            raise _fail("srt_timing", f"srt: timing bloc {expected} invalide")
        start, end = _parse_timing(match)
        cue_match = _SRT_CUE.match(lines[2])
        if not cue_match:
            raise _fail(
                "srt_speaker_label_missing",
                f"srt: étiquette [SPEAKER_nn] obligatoire, bloc {expected}",
            )
        cues.append(
            Cue(start, end, cue_match.group(1), cue_match.group(2))
        )
    return _finish(cues)


def parse_vtt(payload: str) -> tuple[Cue, ...]:
    """Parseur strict du VTT étiqueté exporté ici (en-tête WEBVTT exact,
    ``<v SPEAKER_nn>`` obligatoire). NOTE/STYLE/identifiants de cue
    d'un VTT tiers sont refusés : pas un parseur WebVTT général."""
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
        voice = _VTT_CUE.match(lines[1])
        if not voice:
            raise _fail(
                "vtt_speaker_label_missing",
                f"vtt: balise <v SPEAKER_nn> obligatoire, bloc {index}",
            )
        raw_text = voice.group(2)
        if "<" in raw_text or ">" in raw_text:
            raise _fail(
                "vtt_markup", f"vtt: balise non échappée bloc {index}"
            )
        text = _unescape_vtt(raw_text)
        cues.append(Cue(start, end, voice.group(1), text if text else None))
    return _finish(cues)
