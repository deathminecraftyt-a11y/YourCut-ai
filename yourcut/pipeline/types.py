"""Contrat typé du pipeline YourCut captions / voix / auto-edit.

L'IA fournit des ``asset_id`` et des paramètres bornés, jamais un chemin,
un filtre ou une commande. Le pipeline enchaîne les moteurs existants
(voix consentie, silences, scènes, captions Shorts-safe) et produit une
proposition unique ``pending_approval`` : rien n'est appliqué à une
timeline ici, l'application relève d'un plan approuvé
(``yourcut.core.plan`` / ``operations``).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import Enum

# Imports absolus (pas ``..``) : voir engine.py, découverte
# ``unittest discover -s yourcut`` en paquet de premier niveau.
from yourcut.engines.ffmpeg.types import validate_asset_id
from yourcut.engines.scenes.types import SceneJob
from yourcut.engines.silences.types import SilenceParams
from yourcut.engines.voice.types import VoiceJob

SCHEMA = "yourcut.pipeline.report/1"
MAX_WORDS = 20_000
MAX_KEEP_PHRASES = 32
_LANGUAGE = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")


class Stage(Enum):
    VOICE = "voice"
    AUTO_EDIT = "auto_edit"
    SCENES = "scenes"
    CAPTIONS = "captions"


class JobStatus(Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


def _num(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"invalid {name}")
    return float(value)


def _int(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        raise ValueError(f"invalid {name}")
    return value


@dataclass(frozen=True)
class WordTiming:
    """Un mot mesuré (transcription) sur la timeline source, en secondes."""
    word: str
    start_s: float
    end_s: float
    probability: float | None = None

    def __post_init__(self):
        if not isinstance(self.word, str) or not self.word.strip() \
                or len(self.word) > 100 \
                or any(ord(c) < 0x20 for c in self.word):
            raise ValueError("invalid word")
        object.__setattr__(self, "start_s",
                           _num("start_s", self.start_s, 0, 86_400))
        object.__setattr__(self, "end_s",
                           _num("end_s", self.end_s, 0, 86_400))
        if self.end_s <= self.start_s:
            raise ValueError("word end_s must exceed start_s")
        if self.probability is not None:
            object.__setattr__(self, "probability",
                               _num("probability", self.probability, 0, 1))


@dataclass(frozen=True)
class CaptionsParams:
    """Paramètres captions bornés, défauts du skill ``captions`` :
    majuscules 2-3 mots, ancre 71,5 %, police 3,2 %, largeur max 68 %,
    zone sûre Shorts (gérés par ``yourcut/captions/captions_job.chunk``).
    """
    width: int = 1080
    height: int = 1920
    fps: int = 30
    language: str = "fr"
    max_words: int = 3
    gap_s: float = 0.30
    hold_s: float = 0.25
    keep_phrases: tuple = ()

    def __post_init__(self):
        object.__setattr__(self, "width", _int("width", self.width, 16, 7680))
        object.__setattr__(self, "height",
                           _int("height", self.height, 16, 7680))
        object.__setattr__(self, "fps", _int("fps", self.fps, 1, 240))
        object.__setattr__(self, "max_words",
                           _int("max_words", self.max_words, 1, 6))
        object.__setattr__(self, "gap_s", _num("gap_s", self.gap_s, 0, 5))
        object.__setattr__(self, "hold_s", _num("hold_s", self.hold_s, 0, 5))
        if not isinstance(self.language, str) \
                or not _LANGUAGE.match(self.language):
            raise ValueError("invalid language")
        phrases = tuple(self.keep_phrases or ())
        if len(phrases) > MAX_KEEP_PHRASES or any(
                not isinstance(p, str) or not p.strip() or len(p) > 100
                or any(ord(c) < 0x20 for c in p) for p in phrases):
            raise ValueError("invalid keep_phrases")
        object.__setattr__(self, "keep_phrases", phrases)

    def to_dict(self):
        return {"width": self.width, "height": self.height, "fps": self.fps,
                "language": self.language, "max_words": self.max_words,
                "gap_s": self.gap_s, "hold_s": self.hold_s,
                "keep_phrases": list(self.keep_phrases)}


@dataclass(frozen=True)
class PipelineJob:
    """Un job bout en bout sur un asset source.

    Étapes activées par présence : ``voice_job`` (génération voix),
    ``silence_params`` (auto-edit : propositions de coupes),
    ``scene_job`` (points de split), ``captions`` (captions remappées
    sur la timeline éditée proposée). Au moins une étape requise.
    ``words`` : timings mesurés optionnels ; sinon le moteur hôte peut
    injecter un transcripteur, sinon les mots sont estimés depuis le
    texte voix (étiqueté provisoire, jamais présenté comme mesuré).
    Le document de consentement voix n'est PAS dans le job : il est
    passé à ``run()`` et jamais stocké dans le résultat.
    """
    source_asset_id: str
    voice_job: VoiceJob | None = None
    silence_params: SilenceParams | None = field(
        default_factory=SilenceParams)
    scene_job: SceneJob | None = None
    captions: CaptionsParams | None = field(default_factory=CaptionsParams)
    words: tuple = ()

    def __post_init__(self):
        validate_asset_id(self.source_asset_id)
        if self.voice_job is not None \
                and not isinstance(self.voice_job, VoiceJob):
            raise ValueError("voice_job must be a VoiceJob")
        if self.silence_params is not None \
                and not isinstance(self.silence_params, SilenceParams):
            raise ValueError("silence_params must be SilenceParams")
        if self.scene_job is not None:
            if not isinstance(self.scene_job, SceneJob):
                raise ValueError("scene_job must be a SceneJob")
            if self.scene_job.asset_id != self.source_asset_id:
                raise ValueError("scene_job asset_id must match source")
        if self.captions is not None \
                and not isinstance(self.captions, CaptionsParams):
            raise ValueError("captions must be CaptionsParams")
        words = tuple(self.words or ())
        if len(words) > MAX_WORDS or any(
                not isinstance(w, WordTiming) for w in words):
            raise ValueError("words must be WordTiming items")
        if any(b.start_s < a.start_s for a, b in zip(words, words[1:])):
            raise ValueError("words must be sorted by start_s")
        object.__setattr__(self, "words", words)
        if not self.stages:
            raise ValueError("at least one pipeline stage is required")

    @property
    def stages(self):
        stages = []
        if self.voice_job is not None:
            stages.append(Stage.VOICE)
        if self.silence_params is not None:
            stages.append(Stage.AUTO_EDIT)
        if self.scene_job is not None:
            stages.append(Stage.SCENES)
        if self.captions is not None:
            stages.append(Stage.CAPTIONS)
        return tuple(stages)


@dataclass(frozen=True)
class ProgressEvent:
    stage: Stage | None      # None = démarrage / fin
    fraction: float          # 0..1, monotone croissante sur un run
    message_fr: str

    def to_dict(self):
        return {"stage": self.stage.value if self.stage else None,
                "fraction": round(self.fraction, 4),
                "message_fr": self.message_fr}


@dataclass(frozen=True)
class KeepSegment:
    """Segment source conservé après coupes proposées (ripple).

    Porte ``source_start_s`` : le catalogue d'opérations actuel
    (``clip.add``) ne sait pas l'exprimer (pas de ``source_in``), donc
    les keep-segments restent des données typées du rapport — pas des
    opérations forgées qui perdraient le point d'entrée source.
    """
    source_start_s: float
    source_end_s: float
    timeline_start_s: float

    def __post_init__(self):
        if not 0 <= self.source_start_s < self.source_end_s:
            raise ValueError("invalid keep segment")
        if self.timeline_start_s < 0:
            raise ValueError("invalid timeline_start_s")

    @property
    def duration_s(self):
        return round(self.source_end_s - self.source_start_s, 6)

    @property
    def timeline_end_s(self):
        return round(self.timeline_start_s + self.duration_s, 6)

    def to_dict(self):
        ticks = 254_016_000_000
        return {
            "source_start_s": round(self.source_start_s, 6),
            "source_end_s": round(self.source_end_s, 6),
            "timeline_start_s": round(self.timeline_start_s, 6),
            "timeline_end_s": self.timeline_end_s,
            "duration_s": self.duration_s,
            "source_in_ticks": int(round(self.source_start_s * ticks)),
            "start_ticks": int(round(self.timeline_start_s * ticks)),
            "duration_ticks": int(round(self.duration_s * ticks)),
        }


@dataclass
class PipelineResult:
    job_id: str
    source_asset_id: str
    stages: tuple
    duration_source_s: float | None
    duration_edited_s: float | None
    keep_segments: list = field(default_factory=list)
    cut_proposals: list = field(default_factory=list)   # dicts silences
    scene_split_points_s: list = field(default_factory=list)
    captions: list = field(default_factory=list)        # dicts captions_job
    captions_qa: dict | None = None
    operations: list = field(default_factory=list)      # dicts Operation
    voice: dict | None = None
    words_source: str | None = None
    dropped_words: int = 0
    artifacts: list = field(default_factory=list)       # noms, pas chemins
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
    plan_hash: str = ""
    output_dir: str | None = None    # hôte seulement, hors to_dict()
    status: str = "pending_approval"
    applied: bool = False
    requires_approval: bool = True

    def __post_init__(self):
        if self.status != "pending_approval" or self.applied is not False \
                or self.requires_approval is not True:
            raise ValueError(
                "un résultat pipeline ne peut pas être pré-approuvé/appliqué")

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "job_id": self.job_id,
            "source_asset_id": self.source_asset_id,
            "stages": [s.value for s in self.stages],
            "duration_source_s": self.duration_source_s,
            "duration_edited_s": self.duration_edited_s,
            "keep_segments": [k.to_dict() for k in self.keep_segments],
            "cut_proposals": list(self.cut_proposals),
            "scene_split_points_s": list(self.scene_split_points_s),
            "captions": list(self.captions),
            "captions_qa": self.captions_qa,
            "operations": list(self.operations),
            "voice": self.voice,
            "words_source": self.words_source,
            "dropped_words": self.dropped_words,
            "artifacts": list(self.artifacts),
            "approval": {"required": True, "applied": False,
                         "status": "pending_approval"},
            "plan_hash": self.plan_hash,
            "warnings": list(self.warnings),
            "unverified": list(self.unverified),
        }
