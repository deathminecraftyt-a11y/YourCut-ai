"""Contrat typé auto-editor silences : l'IA fournit un asset_id, jamais un
chemin ni un filtre. Le résultat est une proposition de coupes à approuver ;
rien ici ne peut appliquer une coupe (aucune méthode d'application)."""
import json
import math
from dataclasses import dataclass, field

from ..ffmpeg.types import validate_asset_id

SCHEMA = "yourcut.silences.report/1"


def _num(name, value, lo, hi):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not (lo <= value <= hi):
        raise ValueError(f"invalid {name}")
    return float(value)


@dataclass(frozen=True)
class SilenceParams:
    """Seuils fermés et bornés (défauts alignés sur les presets QA :
    noise -50 dB, silence min 0,8 s)."""
    noise_db: float = -50.0       # sous ce niveau, c'est du silence
    min_silence_s: float = 0.8    # durée minimale d'un silence détecté
    margin_s: float = 0.12        # respiration conservée de chaque côté
    min_cut_s: float = 0.3        # en dessous, la coupe ne vaut pas le coup

    def __post_init__(self):
        object.__setattr__(self, "noise_db", _num("noise_db", self.noise_db, -90, 0))
        object.__setattr__(self, "min_silence_s",
                           _num("min_silence_s", self.min_silence_s, 0.05, 60))
        object.__setattr__(self, "margin_s", _num("margin_s", self.margin_s, 0, 5))
        object.__setattr__(self, "min_cut_s", _num("min_cut_s", self.min_cut_s, 0, 60))

    def to_dict(self):
        return {"noise_db": self.noise_db, "min_silence_s": self.min_silence_s,
                "margin_s": self.margin_s, "min_cut_s": self.min_cut_s}


@dataclass(frozen=True)
class SilenceJob:
    asset_id: str
    params: SilenceParams = field(default_factory=SilenceParams)

    def __post_init__(self):
        validate_asset_id(self.asset_id)
        if not isinstance(self.params, SilenceParams):
            raise ValueError("params must be SilenceParams")


def _ms(seconds):
    return int(round(seconds * 1000))


@dataclass(frozen=True)
class SilenceInterval:
    start_s: float
    end_s: float
    position: str  # leading | internal | trailing | full

    @property
    def duration_s(self):
        return round(self.end_s - self.start_s, 3)

    def to_dict(self):
        return {"start_s": round(self.start_s, 3), "end_s": round(self.end_s, 3),
                "start_ms": _ms(self.start_s), "end_ms": _ms(self.end_s),
                "duration_s": self.duration_s, "position": self.position}


@dataclass(frozen=True)
class CutProposal:
    """Une coupe proposée. Statut figé : en attente d'approbation, jamais
    appliquée par ce moteur. L'application relève d'un plan approuvé
    (yourcut.core.plan), pas d'ici."""
    proposal_id: str
    asset_id: str
    start_s: float
    end_s: float
    silence_start_s: float
    silence_end_s: float
    position: str
    reason_fr: str
    status: str = "pending_approval"
    applied: bool = False
    requires_approval: bool = True

    def __post_init__(self):
        validate_asset_id(self.asset_id)
        if self.status != "pending_approval" or self.applied is not False \
                or self.requires_approval is not True:
            raise ValueError("une proposition ne peut pas être pré-approuvée/appliquée")
        if not (0 <= self.start_s < self.end_s):
            raise ValueError("invalid cut interval")

    @property
    def duration_s(self):
        return round(self.end_s - self.start_s, 3)

    def to_dict(self):
        return {"proposal_id": self.proposal_id, "kind": "remove_silence",
                "asset_id": self.asset_id,
                "start_s": round(self.start_s, 3), "end_s": round(self.end_s, 3),
                "start_ms": _ms(self.start_s), "end_ms": _ms(self.end_s),
                "duration_s": self.duration_s,
                "silence_start_s": round(self.silence_start_s, 3),
                "silence_end_s": round(self.silence_end_s, 3),
                "position": self.position, "reason_fr": self.reason_fr,
                "status": self.status, "applied": self.applied,
                "requires_approval": self.requires_approval}


@dataclass
class SilenceReport:
    asset_id: str
    duration_s: float
    params: SilenceParams
    silences: list = field(default_factory=list)
    proposals: list = field(default_factory=list)
    keep_segments: list = field(default_factory=list)  # [(start_s, end_s)]
    warnings: list = field(default_factory=list)
    unverified: list = field(default_factory=list)

    @property
    def removed_s(self):
        return round(sum(p.end_s - p.start_s for p in self.proposals), 3)

    def to_dict(self):
        return {
            "schema": SCHEMA,
            "asset_id": self.asset_id,
            "duration_s": round(self.duration_s, 3),
            "params": self.params.to_dict(),
            "silences": [s.to_dict() for s in self.silences],
            "proposals": [p.to_dict() for p in self.proposals],
            "keep_segments": [
                {"start_s": round(a, 3), "end_s": round(b, 3),
                 "start_ms": _ms(a), "end_ms": _ms(b),
                 "duration_s": round(b - a, 3)}
                for a, b in self.keep_segments],
            "summary": {
                "silence_count": len(self.silences),
                "proposal_count": len(self.proposals),
                "removed_s": self.removed_s,
                "estimated_duration_after_s": round(
                    self.duration_s - self.removed_s, 3),
            },
            "approval": {"required": True, "applied": False,
                         "status": "pending_approval"},
            "warnings": list(self.warnings),
            "unverified": list(self.unverified),
        }

    def to_json(self, indent=2):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)
