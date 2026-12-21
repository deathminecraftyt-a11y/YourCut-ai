"""Aperçu de coupes, application simulée et undo (logique pure).

Flux obligatoire, fail-closed à chaque étape :

1. ``preview_silence_cut`` produit un aperçu immuable (coupes, segments
   conservés avec correspondance source -> destination, segments ignorés
   avec raison, totaux rationnels exacts, empreinte SHA-256 canonique).
   Rien n'est appliqué à ce stade.
2. ``SilenceCutSession.apply`` exige l'approbation explicite (``True``
   strict) et l'empreinte exacte de l'aperçu revu : toute divergence est
   refusée, l'état ne change pas.
3. ``SilenceCutSession.undo`` exige le jeton d'undo émis à l'application
   et restaure la timeline d'origine. Double application, undo avant
   application et double undo sont refusés.

Aucune analyse audio : les silences sont déclarés par l'appelant.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Optional, Sequence

from .contract import (
    MAX_DURATION_S,
    MAX_SEGMENTS,
    SilenceCutError,
    SilenceCutParams,
    SilenceSegment,
    fraction_str,
    parse_rational,
    validate_asset_id,
)

__all__ = [
    "AppliedResult",
    "Cut",
    "KeepSegment",
    "RestoredTimeline",
    "SilenceCutPreview",
    "SilenceCutSession",
    "SkippedSegment",
    "preview_silence_cut",
    "validate_preview_dict",
]

# Raisons stables d'un segment déclaré mais non coupé.
SKIP_REASONS = (
    "confiance_insuffisante",
    "silence_trop_court",
    "bord_preserve",
    "marges_absorbent",
)


@dataclass(frozen=True)
class Cut:
    segment_index: int
    source_start_s: Fraction
    source_end_s: Fraction
    dest_at_s: Fraction  # position de la jonction dans la nouvelle timeline

    @property
    def removed_s(self) -> Fraction:
        return self.source_end_s - self.source_start_s

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_index": self.segment_index,
            "source_start_s": fraction_str(self.source_start_s),
            "source_end_s": fraction_str(self.source_end_s),
            "dest_at_s": fraction_str(self.dest_at_s),
            "removed_s": fraction_str(self.removed_s),
        }


@dataclass(frozen=True)
class KeepSegment:
    source_start_s: Fraction
    source_end_s: Fraction
    dest_start_s: Fraction
    dest_end_s: Fraction

    @property
    def duration_s(self) -> Fraction:
        return self.source_end_s - self.source_start_s

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_start_s": fraction_str(self.source_start_s),
            "source_end_s": fraction_str(self.source_end_s),
            "dest_start_s": fraction_str(self.dest_start_s),
            "dest_end_s": fraction_str(self.dest_end_s),
        }


@dataclass(frozen=True)
class SkippedSegment:
    segment_index: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {"segment_index": self.segment_index, "reason": self.reason}


@dataclass(frozen=True)
class SilenceCutPreview:
    asset_id: str
    duration_s: Fraction
    segments: tuple[SilenceSegment, ...]
    params: SilenceCutParams
    cuts: tuple[Cut, ...]
    keeps: tuple[KeepSegment, ...]
    skipped: tuple[SkippedSegment, ...]
    removed_s: Fraction
    duration_after_s: Fraction
    fingerprint: str

    def _body_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "duration_s": fraction_str(self.duration_s),
            "segments": [s.to_dict() for s in self.segments],
            "params": self.params.to_dict(),
            "cuts": [c.to_dict() for c in self.cuts],
            "keeps": [k.to_dict() for k in self.keeps],
            "skipped": [s.to_dict() for s in self.skipped],
            "removed_s": fraction_str(self.removed_s),
            "duration_after_s": fraction_str(self.duration_after_s),
            "units": {"time": "s", "confidence": "ratio", "ratio": "ratio"},
            "applied": False,
        }

    def to_dict(self) -> dict[str, Any]:
        body = self._body_dict()
        body["fingerprint"] = self.fingerprint
        return body


def _fingerprint(body: dict[str, Any]) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def preview_silence_cut(
    asset_id: Any,
    duration_s: Any,
    segments: Sequence[SilenceSegment],
    params: Optional[SilenceCutParams] = None,
) -> SilenceCutPreview:
    """Construit l'aperçu des coupes ; ne modifie rien.

    Refus fail-closed : segments désordonnés/chevauchants/tangents (la
    fusion est à la charge de l'appelant), hors durée, résultat vide,
    ratio supprimé au-delà du plafond, fragment conservé trop court.
    """
    asset = validate_asset_id(asset_id)
    duration = parse_rational("duration_s", duration_s)
    if duration <= 0 or duration > MAX_DURATION_S:
        raise SilenceCutError(
            "hors_bornes", "duration_s doit être dans (0, 86400] secondes"
        )
    if params is None:
        params = SilenceCutParams()
    if not isinstance(params, SilenceCutParams):
        raise SilenceCutError("type_invalide", "params : SilenceCutParams requis")
    if isinstance(segments, (str, bytes)) or not isinstance(segments, Sequence):
        raise SilenceCutError("type_invalide", "segments : séquence requise")
    if len(segments) > MAX_SEGMENTS:
        raise SilenceCutError(
            "trop_de_segments", f"au plus {MAX_SEGMENTS} segments déclarés"
        )
    segs: list[SilenceSegment] = []
    for i, seg in enumerate(segments):
        if not isinstance(seg, SilenceSegment):
            raise SilenceCutError(
                "type_invalide", f"segments[{i}] : SilenceSegment requis"
            )
        if seg.end_s > duration:
            raise SilenceCutError(
                "segment_hors_duree",
                f"segments[{i}] se termine après la durée déclarée",
            )
        if segs and seg.start_s <= segs[-1].end_s:
            raise SilenceCutError(
                "segments_chevauchants",
                f"segments[{i}] chevauche/touche le précédent ou est "
                "désordonné : fusionner en amont (refus, pas de fusion "
                "silencieuse)",
            )
        segs.append(seg)

    raw_cuts: list[tuple[int, Fraction, Fraction]] = []
    skipped: list[SkippedSegment] = []
    for i, seg in enumerate(segs):
        if seg.confidence < params.min_confidence:
            skipped.append(SkippedSegment(i, "confiance_insuffisante"))
            continue
        if seg.duration_s < params.min_silence_s:
            skipped.append(SkippedSegment(i, "silence_trop_court"))
            continue
        leading = seg.start_s == 0
        trailing = seg.end_s == duration
        if (leading or trailing) and not params.trim_edges:
            skipped.append(SkippedSegment(i, "bord_preserve"))
            continue
        # Bord coupé : seule la marge côté parole est conservée.
        cut_start = seg.start_s if leading else seg.start_s + params.margin_before_s
        cut_end = seg.end_s if trailing else seg.end_s - params.margin_after_s
        if cut_end - cut_start <= 0 or cut_end - cut_start < params.min_cut_s:
            skipped.append(SkippedSegment(i, "marges_absorbent"))
            continue
        raw_cuts.append((i, cut_start, cut_end))

    keeps_raw: list[tuple[Fraction, Fraction]] = []
    cursor = Fraction(0)
    for _, cut_start, cut_end in raw_cuts:
        if cut_start > cursor:
            keeps_raw.append((cursor, cut_start))
        cursor = cut_end
    if cursor < duration:
        keeps_raw.append((cursor, duration))

    removed = sum((end - start for _, start, end in raw_cuts), Fraction(0))
    duration_after = duration - removed
    if not keeps_raw or duration_after <= 0:
        raise SilenceCutError(
            "resultat_vide",
            "les coupes supprimeraient toute la timeline : refus",
        )
    if removed > params.max_removed_ratio * duration:
        raise SilenceCutError(
            "ratio_suppression_excede",
            f"suppression {fraction_str(removed)}/{fraction_str(duration)} s "
            f"au-delà du plafond {fraction_str(params.max_removed_ratio)} : "
            "refus (relever explicitement max_removed_ratio si voulu)",
        )
    # Sans coupe, aucun fragment n'est créé : un clip très court reste un
    # aperçu no-op valide, min_keep_s ne s'applique qu'aux fragments créés.
    for start, end in keeps_raw if raw_cuts else []:
        if end - start < params.min_keep_s:
            raise SilenceCutError(
                "fragment_conserve_trop_court",
                f"fragment conservé [{fraction_str(start)}, "
                f"{fraction_str(end)}) < min_keep_s="
                f"{fraction_str(params.min_keep_s)} : refus plutôt que "
                "fragmenter ou absorber la parole",
            )

    keeps: list[KeepSegment] = []
    dest = Fraction(0)
    for start, end in keeps_raw:
        keeps.append(KeepSegment(start, end, dest, dest + (end - start)))
        dest += end - start
    cuts: list[Cut] = []
    removed_before = Fraction(0)
    for index, cut_start, cut_end in raw_cuts:
        cuts.append(Cut(index, cut_start, cut_end, cut_start - removed_before))
        removed_before += cut_end - cut_start

    preview = SilenceCutPreview(
        asset_id=asset,
        duration_s=duration,
        segments=tuple(segs),
        params=params,
        cuts=tuple(cuts),
        keeps=tuple(keeps),
        skipped=tuple(skipped),
        removed_s=removed,
        duration_after_s=duration_after,
        fingerprint="",
    )
    object.__setattr__(preview, "fingerprint", _fingerprint(preview._body_dict()))
    return preview


def validate_preview_dict(data: Any) -> SilenceCutPreview:
    """Relit un aperçu sérialisé en le recalculant intégralement.

    Tout écart (champ en trop/manquant, coupe retouchée, empreinte fausse)
    est refusé : l'aperçu relu est exactement celui recalculé depuis les
    entrées déclarées qu'il embarque.
    """
    if not isinstance(data, dict):
        raise SilenceCutError("type_invalide", "aperçu : objet requis")
    expected = {
        "asset_id", "duration_s", "segments", "params", "cuts", "keeps",
        "skipped", "removed_s", "duration_after_s", "units", "applied",
        "fingerprint",
    }
    if set(data) != expected:
        raise SilenceCutError(
            "champs_invalides",
            f"aperçu : champs exacts requis {sorted(expected)}, "
            f"reçu {sorted(data)}",
        )
    if not isinstance(data["segments"], list):
        raise SilenceCutError("type_invalide", "segments : liste requise")
    segments = []
    for i, raw in enumerate(data["segments"]):
        if not isinstance(raw, dict) or set(raw) != {
            "start_s", "end_s", "confidence", "source"
        }:
            raise SilenceCutError(
                "champs_invalides", f"segments[{i}] : champs exacts requis"
            )
        segments.append(SilenceSegment(**raw))
    recomputed = preview_silence_cut(
        data["asset_id"], data["duration_s"], segments,
        SilenceCutParams.from_dict(data["params"]),
    )
    if recomputed.to_dict() != data:
        raise SilenceCutError(
            "apercu_divergent",
            "aperçu sérialisé différent de l'aperçu recalculé : refus",
        )
    return recomputed


@dataclass(frozen=True)
class AppliedResult:
    asset_id: str
    keeps: tuple[KeepSegment, ...]
    duration_after_s: Fraction
    removed_s: Fraction
    undo_token: str


@dataclass(frozen=True)
class RestoredTimeline:
    asset_id: str
    duration_s: Fraction
    keeps: tuple[KeepSegment, ...]  # identité source = destination


class SilenceCutSession:
    """Machine à états aperçu -> appliqué -> annulé, fail-closed."""

    def __init__(self, preview: SilenceCutPreview) -> None:
        if not isinstance(preview, SilenceCutPreview):
            raise SilenceCutError("type_invalide", "preview requis")
        # Un aperçu fabriqué à la main ne passe pas : recalcul complet.
        if validate_preview_dict(preview.to_dict()).fingerprint != preview.fingerprint:
            raise SilenceCutError("apercu_divergent", "aperçu non recalculable")
        self._preview = preview
        self._state = "previewed"
        self._undo_token: Optional[str] = None

    @property
    def state(self) -> str:
        return self._state

    def apply(self, *, approved: Any, fingerprint: Any) -> AppliedResult:
        if self._state != "previewed":
            raise SilenceCutError(
                "etat_invalide", f"application impossible depuis {self._state}"
            )
        if approved is not True:
            raise SilenceCutError(
                "approbation_requise",
                "approbation explicite (True strict) requise avant coupe",
            )
        if fingerprint != self._preview.fingerprint:
            raise SilenceCutError(
                "empreinte_divergente",
                "empreinte différente de l'aperçu revu : refus, rien appliqué",
            )
        self._state = "applied"
        self._undo_token = "undo:" + self._preview.fingerprint
        return AppliedResult(
            asset_id=self._preview.asset_id,
            keeps=self._preview.keeps,
            duration_after_s=self._preview.duration_after_s,
            removed_s=self._preview.removed_s,
            undo_token=self._undo_token,
        )

    def undo(self, *, undo_token: Any) -> RestoredTimeline:
        if self._state != "applied":
            raise SilenceCutError(
                "etat_invalide", f"undo impossible depuis {self._state}"
            )
        if undo_token != self._undo_token:
            raise SilenceCutError(
                "jeton_undo_invalide", "jeton d'undo différent : refus"
            )
        self._state = "undone"
        duration = self._preview.duration_s
        return RestoredTimeline(
            asset_id=self._preview.asset_id,
            duration_s=duration,
            keeps=(KeepSegment(Fraction(0), duration, Fraction(0), duration),),
        )
