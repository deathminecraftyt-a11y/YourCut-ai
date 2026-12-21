"""Contrat simulé « résumé vidéo IA » — logique pure, aucun modèle réel.

Prototype catalogue YourCut (fonctionnalité 633, ``yourcut.ai_video_summarize``) :
simule le contrat d'un résumé automatique de vidéo, sans transcrire,
sans appeler de LLM, sans lire de média, sans réseau ni E/S, et sans
publier ni appliquer quoi que ce soit. Bibliothèque standard seule,
aucune horloge implicite (les instants d'aperçu/approbation sont
injectés par l'appelant).

Choix de contrat (simulation, à confirmer avant intégration réelle) :

- entrées = segments de transcript déjà produits ailleurs, **bornés**
  (nombre, durée, longueur de texte, temps entiers en ms, monotonie,
  chevauchement refusé) ; ``asset_id`` opaque, chemins/URL refusés ;
- **résumé préparé seulement** : ``prepare_summary`` sélectionne de
  façon déterministe et extractive des segments existants (importance
  déclarée, puis chronologie) sous budget points/caractères. Aucun
  texte n'est inventé : chaque point cite un ``segment_id`` et sa
  citation est une sous-chaîne exacte du texte normalisé du segment.
  Il n'existe volontairement aucune fonction de publication,
  d'application ou d'export vers une plateforme ;
- **aperçu obligatoire avant approbation** : l'aperçu français est lié
  au ``summary_hash`` exact, l'approbation exige le ``preview_hash``
  vu et un aperçu non expiré, et le reçu émis (portée
  ``prepared_only``) est à usage unique via le gate ;
- **refus fail-closed** : toute charge non fiable (``summary_from_dict``)
  est revalidée contre le transcript source — clés inconnues,
  citation hallucinée, horodatage divergent, segment inconnu, doublon,
  ordre non chronologique ou hash falsifié sont refusés avec un code
  stable, jamais corrigés silencieusement.

Ce que ce prototype ne prouve pas : la qualité éditoriale du résumé,
la pertinence des importances (déclarées par l'appelant), une
réécriture générative (moteur LLM séparé approuvé, hors zone), ni le
branchement à un transcript réel, à l'UI ou au MCP (dernière étape).
Voir ``docs/catalogue/video-summary-sim.md``.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

__all__ = [
    "VERSION",
    "STYLES",
    "RECEIPT_SCOPE",
    "SummaryError",
    "Segment",
    "TranscriptInput",
    "SummaryRequest",
    "SummaryPoint",
    "PreparedSummary",
    "PreviewBinding",
    "ApprovalReceipt",
    "SummaryGate",
    "prepare_summary",
    "render_preview_fr",
    "attach_preview",
    "summary_to_dict",
    "summary_from_dict",
    "MAX_DURATION_MS",
    "MAX_SEGMENTS",
    "MAX_POINTS",
    "MAX_TOTAL_CHARS",
]

VERSION = "yourcut.video-summary-sim/1"
STYLES = frozenset({"points", "paragraphe"})
RECEIPT_SCOPE = "prepared_only"

MAX_DURATION_MS = 24 * 60 * 60 * 1000
MAX_SEGMENTS = 5_000
MAX_SEGMENT_CHARS = 500
MAX_POINTS = 20
MAX_POINT_CHARS = 300
MIN_TOTAL_CHARS = 50
MAX_TOTAL_CHARS = 5_000
MAX_PREVIEW_TTL_S = 3_600
MAX_GATE_REGISTRY = 10_000

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Z]{2})?$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_ALLOWED_WARNINGS = frozenset({"points_reduits_budget", "segments_trop_longs_ignores"})


class SummaryError(ValueError):
    """Refus typé du contrat ; ``code`` stable, message en français."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> SummaryError:
    return SummaryError(code, message)


def _check_int(value: Any, field: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _fail("type_invalide", f"{field} doit être un entier.")
    if not lo <= value <= hi:
        raise _fail("borne_depassee", f"{field} hors bornes [{lo}, {hi}].")
    return value


def _check_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not _ID.match(value):
        raise _fail(
            "identifiant_invalide",
            f"{field} doit être un identifiant opaque (pas de chemin ni d'URL).",
        )
    return value


def _normalize_text(value: Any, field: str, max_chars: int) -> str:
    if not isinstance(value, str):
        raise _fail("type_invalide", f"{field} doit être une chaîne.")
    if any(ord(c) < 0x20 or ord(c) == 0x7F or c in _BIDI_CONTROLS for c in value):
        raise _fail("texte_controle", f"{field} contient un caractère de contrôle.")
    text = " ".join(value.split())
    if not text:
        raise _fail("texte_vide", f"{field} est vide.")
    if len(text) > max_chars:
        raise _fail("borne_depassee", f"{field} dépasse {max_chars} caractères.")
    return text


def _check_language(value: Any) -> str:
    if not isinstance(value, str) or value == "und" or not _LANGUAGE.match(value):
        raise _fail("langue_invalide", "Langue déclarée invalide (ex. fr, fr-BE).")
    return value


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class Segment:
    """Segment de transcript borné, fourni par l'appelant (fixture)."""

    segment_id: str
    start_ms: int
    end_ms: int
    text: str
    importance_milli: int = 500

    def __post_init__(self) -> None:
        _check_id(self.segment_id, "segment_id")
        _check_int(self.start_ms, "start_ms", 0, MAX_DURATION_MS)
        _check_int(self.end_ms, "end_ms", 0, MAX_DURATION_MS)
        if self.end_ms <= self.start_ms:
            raise _fail("segment_invalide", "end_ms doit dépasser start_ms.")
        object.__setattr__(
            self, "text", _normalize_text(self.text, "text", MAX_SEGMENT_CHARS))
        _check_int(self.importance_milli, "importance_milli", 0, 1000)


@dataclass(frozen=True)
class TranscriptInput:
    """Transcript source borné ; aucun média n'est lu pour le produire."""

    asset_id: str
    duration_ms: int
    language: str
    segments: Tuple[Segment, ...]

    def __post_init__(self) -> None:
        _check_id(self.asset_id, "asset_id")
        _check_int(self.duration_ms, "duration_ms", 1, MAX_DURATION_MS)
        _check_language(self.language)
        if isinstance(self.segments, (str, bytes)) or not isinstance(
                self.segments, Sequence):
            raise _fail("type_invalide", "segments doit être une séquence.")
        segments = tuple(self.segments)
        object.__setattr__(self, "segments", segments)
        if not segments:
            raise _fail("segments_vides", "Au moins un segment est requis.")
        if len(segments) > MAX_SEGMENTS:
            raise _fail("borne_depassee", f"Plus de {MAX_SEGMENTS} segments.")
        seen = set()
        prev_end = 0
        for seg in segments:
            if not isinstance(seg, Segment):
                raise _fail("type_invalide", "Chaque segment doit être un Segment.")
            if seg.segment_id in seen:
                raise _fail("segment_duplique", f"Segment dupliqué : {seg.segment_id}.")
            seen.add(seg.segment_id)
            if seg.end_ms > self.duration_ms:
                raise _fail("segment_hors_duree", "Segment au-delà de la durée.")
            if seg.start_ms < prev_end:
                raise _fail(
                    "segment_chevauchement",
                    "Segments non monotones ou qui se chevauchent.")
            prev_end = seg.end_ms

    @property
    def source_hash(self) -> str:
        return _canonical_hash({
            "version": VERSION,
            "asset_id": self.asset_id,
            "duration_ms": self.duration_ms,
            "language": self.language,
            "segments": [
                {"segment_id": s.segment_id, "start_ms": s.start_ms,
                 "end_ms": s.end_ms, "text": s.text,
                 "importance_milli": s.importance_milli}
                for s in self.segments
            ],
        })


@dataclass(frozen=True)
class SummaryRequest:
    max_points: int = 5
    max_total_chars: int = 1_200
    style: str = "points"

    def __post_init__(self) -> None:
        _check_int(self.max_points, "max_points", 1, MAX_POINTS)
        _check_int(self.max_total_chars, "max_total_chars",
                   MIN_TOTAL_CHARS, MAX_TOTAL_CHARS)
        if not isinstance(self.style, str) or self.style not in STYLES:
            raise _fail("style_invalide", f"Style hors liste fermée : {self.style!r}.")


@dataclass(frozen=True)
class SummaryPoint:
    segment_id: str
    start_ms: int
    end_ms: int
    quote: str

    def __post_init__(self) -> None:
        _check_id(self.segment_id, "segment_id")
        _check_int(self.start_ms, "start_ms", 0, MAX_DURATION_MS)
        _check_int(self.end_ms, "end_ms", 0, MAX_DURATION_MS)
        if self.end_ms <= self.start_ms:
            raise _fail("segment_invalide", "end_ms doit dépasser start_ms.")
        object.__setattr__(
            self, "quote", _normalize_text(self.quote, "quote", MAX_POINT_CHARS))


@dataclass(frozen=True)
class PreparedSummary:
    """Résumé préparé seulement : ni publié, ni appliqué, ni exporté."""

    asset_id: str
    language: str
    style: str
    points: Tuple[SummaryPoint, ...]
    source_hash: str
    warnings: Tuple[str, ...] = ()
    summary_hash: str = ""

    def __post_init__(self) -> None:
        _check_id(self.asset_id, "asset_id")
        _check_language(self.language)
        if not isinstance(self.style, str) or self.style not in STYLES:
            raise _fail("style_invalide", f"Style hors liste fermée : {self.style!r}.")
        if isinstance(self.points, (str, bytes)) or not isinstance(
                self.points, Sequence):
            raise _fail("type_invalide", "points doit être une séquence.")
        points = tuple(self.points)
        object.__setattr__(self, "points", points)
        if not points:
            raise _fail("resume_vide", "Un résumé préparé exige au moins un point.")
        if len(points) > MAX_POINTS:
            raise _fail("borne_depassee", f"Plus de {MAX_POINTS} points.")
        seen = set()
        prev_start = -1
        total = 0
        for point in points:
            if not isinstance(point, SummaryPoint):
                raise _fail("type_invalide", "Chaque point doit être un SummaryPoint.")
            if point.segment_id in seen:
                raise _fail("citation_dupliquee",
                            f"Segment cité deux fois : {point.segment_id}.")
            seen.add(point.segment_id)
            if point.start_ms <= prev_start:
                raise _fail("ordre_non_chronologique",
                            "Les points doivent être chronologiques.")
            prev_start = point.start_ms
            total += len(point.quote)
        if total > MAX_TOTAL_CHARS:
            raise _fail("borne_depassee", "Résumé au-delà du budget caractères maximal.")
        if not isinstance(self.source_hash, str) or not _SHA256_HEX.match(
                self.source_hash):
            raise _fail("hash_invalide", "source_hash doit être un sha256 hexadécimal.")
        warnings = tuple(self.warnings)
        if any(not isinstance(w, str) or w not in _ALLOWED_WARNINGS
               for w in warnings) or len(
                set(warnings)) != len(warnings):
            raise _fail("avertissement_invalide", "Avertissement hors liste fermée.")
        object.__setattr__(self, "warnings", warnings)
        expected = _canonical_hash(self._hash_payload())
        if self.summary_hash and self.summary_hash != expected:
            raise _fail("hash_incoherent", "summary_hash ne correspond pas au contenu.")
        object.__setattr__(self, "summary_hash", expected)

    def _hash_payload(self) -> dict:
        return {
            "version": VERSION,
            "asset_id": self.asset_id,
            "language": self.language,
            "style": self.style,
            "source_hash": self.source_hash,
            "warnings": list(self.warnings),
            "points": [
                {"segment_id": p.segment_id, "start_ms": p.start_ms,
                 "end_ms": p.end_ms, "quote": p.quote}
                for p in self.points
            ],
        }

    @property
    def total_chars(self) -> int:
        return sum(len(p.quote) for p in self.points)


def prepare_summary(transcript: TranscriptInput,
                    request: Optional[SummaryRequest] = None) -> PreparedSummary:
    """Sélection extractive déterministe, sous budget, sans texte inventé."""
    if not isinstance(transcript, TranscriptInput):
        raise _fail("type_invalide", "transcript doit être un TranscriptInput.")
    request = request if request is not None else SummaryRequest()
    if not isinstance(request, SummaryRequest):
        raise _fail("type_invalide", "request doit être un SummaryRequest.")
    ranked = sorted(transcript.segments,
                    key=lambda s: (-s.importance_milli, s.start_ms, s.segment_id))
    chosen = []
    total = 0
    skipped_long = False
    for seg in ranked:
        if len(chosen) >= request.max_points:
            break
        if len(seg.text) > MAX_POINT_CHARS:
            skipped_long = True
            continue
        if total + len(seg.text) > request.max_total_chars:
            continue
        chosen.append(seg)
        total += len(seg.text)
    if not chosen:
        raise _fail(
            "budget_inatteignable",
            "Aucun segment ne tient dans le budget demandé ; rien n'est inventé.")
    warnings = []
    if len(chosen) < min(request.max_points, len(transcript.segments)):
        warnings.append("points_reduits_budget")
    if skipped_long:
        warnings.append("segments_trop_longs_ignores")
    points = tuple(
        SummaryPoint(s.segment_id, s.start_ms, s.end_ms, s.text)
        for s in sorted(chosen, key=lambda s: (s.start_ms, s.segment_id)))
    return PreparedSummary(
        asset_id=transcript.asset_id,
        language=transcript.language,
        style=request.style,
        points=points,
        source_hash=transcript.source_hash,
        warnings=tuple(warnings),
    )


def _fmt_ms(ms: int) -> str:
    total_s, rem_ms = divmod(ms, 1000)
    minutes, seconds = divmod(total_s, 60)
    if rem_ms:
        return f"{minutes:02d}:{seconds:02d}.{rem_ms:03d}"
    return f"{minutes:02d}:{seconds:02d}"


def render_preview_fr(summary: PreparedSummary) -> str:
    """Aperçu français lisible ; le texte cité ne peut pas forger la structure."""
    if not isinstance(summary, PreparedSummary):
        raise _fail("type_invalide", "summary doit être un PreparedSummary.")
    lines = [
        "Résumé préparé (simulation, non publié)",
        f"Asset : {summary.asset_id} · Langue : {summary.language} · "
        f"Style : {summary.style}",
    ]
    if summary.style == "paragraphe":
        lines.append(" ".join(
            f"{p.quote} [{_fmt_ms(p.start_ms)}–{_fmt_ms(p.end_ms)}]"
            for p in summary.points))
    else:
        lines.extend(
            f"- [{_fmt_ms(p.start_ms)}–{_fmt_ms(p.end_ms)}] {p.quote} "
            f"({p.segment_id})"
            for p in summary.points)
    if summary.warnings:
        lines.append("Avertissements : " + ", ".join(summary.warnings))
    lines.append(f"Empreinte du résumé : {summary.summary_hash}")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class PreviewBinding:
    preview_id: str
    summary_hash: str
    preview_hash: str
    created_at_s: int
    expires_at_s: int

    def __post_init__(self) -> None:
        _check_id(self.preview_id, "preview_id")
        for field in ("summary_hash", "preview_hash"):
            value = getattr(self, field)
            if not isinstance(value, str) or not _SHA256_HEX.match(value):
                raise _fail("hash_invalide", f"{field} doit être un sha256 hexadécimal.")
        _check_int(self.created_at_s, "created_at_s", 0, 2**63 - 1)
        _check_int(self.expires_at_s, "expires_at_s", 0, 2**63 - 1)
        if not 0 < self.expires_at_s - self.created_at_s <= MAX_PREVIEW_TTL_S:
            raise _fail("apercu_invalide", "Durée de vie d'aperçu hors bornes.")


def attach_preview(summary: PreparedSummary, *, preview_id: str,
                   created_at_s: int, ttl_s: int = 600) -> PreviewBinding:
    """Lie un aperçu au résumé exact ; aucun rendu média n'est produit."""
    if not isinstance(summary, PreparedSummary):
        raise _fail("type_invalide", "summary doit être un PreparedSummary.")
    _check_int(ttl_s, "ttl_s", 1, MAX_PREVIEW_TTL_S)
    _check_int(created_at_s, "created_at_s", 0, 2**63 - 1)
    preview_hash = hashlib.sha256(
        render_preview_fr(summary).encode("utf-8")).hexdigest()
    return PreviewBinding(
        preview_id=preview_id,
        summary_hash=summary.summary_hash,
        preview_hash=preview_hash,
        created_at_s=created_at_s,
        expires_at_s=created_at_s + ttl_s,
    )


@dataclass(frozen=True)
class ApprovalReceipt:
    receipt_id: str
    summary_hash: str
    preview_hash: str
    approved_at_s: int
    scope: str = RECEIPT_SCOPE

    def __post_init__(self) -> None:
        if not isinstance(self.receipt_id, str) or not _SHA256_HEX.match(
                self.receipt_id):
            raise _fail("hash_invalide", "receipt_id doit être un sha256 hexadécimal.")
        for field in ("summary_hash", "preview_hash"):
            value = getattr(self, field)
            if not isinstance(value, str) or not _SHA256_HEX.match(value):
                raise _fail("hash_invalide", f"{field} doit être un sha256 hexadécimal.")
        _check_int(self.approved_at_s, "approved_at_s", 0, 2**63 - 1)
        if self.scope != RECEIPT_SCOPE:
            raise _fail("portee_invalide",
                        "Portée unique simulée : prepared_only (rien n'est publié).")


class SummaryGate:
    """Approbation après aperçu vu ; reçu à usage unique, rien n'est publié."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._issued: dict = {}
        self._consumed: set = set()

    def approve(self, summary: PreparedSummary, preview: PreviewBinding, *,
                seen_preview_hash: str, now_s: int) -> ApprovalReceipt:
        if not isinstance(summary, PreparedSummary) or not isinstance(
                preview, PreviewBinding):
            raise _fail("type_invalide", "Résumé et aperçu typés requis.")
        _check_int(now_s, "now_s", 0, 2**63 - 1)
        if preview.summary_hash != summary.summary_hash:
            raise _fail("apercu_non_lie", "L'aperçu ne correspond pas à ce résumé.")
        expected_preview = hashlib.sha256(
            render_preview_fr(summary).encode("utf-8")).hexdigest()
        if preview.preview_hash != expected_preview:
            raise _fail("apercu_non_lie", "Empreinte d'aperçu incohérente.")
        if seen_preview_hash != preview.preview_hash:
            raise _fail("apercu_non_vu",
                        "L'approbation exige l'empreinte de l'aperçu vu.")
        if now_s < preview.created_at_s or now_s > preview.expires_at_s:
            raise _fail("apercu_expire", "Aperçu expiré ou pas encore valide.")
        receipt_id = _canonical_hash({
            "version": VERSION,
            "summary_hash": summary.summary_hash,
            "preview_hash": preview.preview_hash,
            "approved_at_s": now_s,
            "scope": RECEIPT_SCOPE,
        })
        with self._lock:
            if receipt_id in self._issued:
                raise _fail("recu_deja_emis", "Un reçu identique a déjà été émis.")
            if len(self._issued) >= MAX_GATE_REGISTRY:
                raise _fail("borne_depassee", "Registre du gate plein.")
            receipt = ApprovalReceipt(receipt_id, summary.summary_hash,
                                      preview.preview_hash, now_s)
            self._issued[receipt_id] = receipt
            return receipt

    def verify_and_consume(self, receipt: ApprovalReceipt) -> ApprovalReceipt:
        """Consomme le reçu une seule fois (usage futur, hors prototype)."""
        if not isinstance(receipt, ApprovalReceipt):
            raise _fail("type_invalide", "receipt doit être un ApprovalReceipt.")
        with self._lock:
            issued = self._issued.get(receipt.receipt_id)
            if issued is None or issued != receipt:
                raise _fail("recu_inconnu", "Reçu non émis par ce gate.")
            if receipt.receipt_id in self._consumed:
                raise _fail("recu_deja_utilise", "Reçu déjà consommé.")
            self._consumed.add(receipt.receipt_id)
            return receipt


def summary_to_dict(summary: PreparedSummary) -> dict:
    if not isinstance(summary, PreparedSummary):
        raise _fail("type_invalide", "summary doit être un PreparedSummary.")
    payload = summary._hash_payload()
    payload["summary_hash"] = summary.summary_hash
    return payload


_SUMMARY_KEYS = frozenset({"version", "asset_id", "language", "style",
                           "source_hash", "warnings", "points", "summary_hash"})
_POINT_KEYS = frozenset({"segment_id", "start_ms", "end_ms", "quote"})


def summary_from_dict(payload: Any, transcript: TranscriptInput) -> PreparedSummary:
    """Relecture fail-closed d'un résumé non fiable, contre la source.

    Toute divergence (clé inconnue, citation absente du segment cité,
    horodatage différent du segment, hash falsifié…) est refusée.
    """
    if not isinstance(transcript, TranscriptInput):
        raise _fail("type_invalide", "transcript doit être un TranscriptInput.")
    if not isinstance(payload, Mapping):
        raise _fail("type_invalide", "La charge doit être un objet.")
    if set(payload.keys()) != _SUMMARY_KEYS:
        raise _fail("cles_invalides", "Clés du résumé inconnues ou manquantes.")
    if payload["version"] != VERSION:
        raise _fail("version_inconnue", "Version de contrat inconnue.")
    if payload["asset_id"] != transcript.asset_id:
        raise _fail("source_divergente", "asset_id différent du transcript source.")
    if payload["language"] != transcript.language:
        raise _fail("source_divergente", "Langue différente du transcript source.")
    if payload["source_hash"] != transcript.source_hash:
        raise _fail("source_divergente", "source_hash différent du transcript source.")
    raw_points = payload["points"]
    if isinstance(raw_points, (str, bytes)) or not isinstance(raw_points, Sequence):
        raise _fail("type_invalide", "points doit être une liste.")
    by_id = {s.segment_id: s for s in transcript.segments}
    points = []
    for raw in raw_points:
        if not isinstance(raw, Mapping) or set(raw.keys()) != _POINT_KEYS:
            raise _fail("cles_invalides", "Clés de point inconnues ou manquantes.")
        seg = by_id.get(raw["segment_id"]) if isinstance(
            raw["segment_id"], str) else None
        if seg is None:
            raise _fail("citation_inconnue", "Segment cité absent du transcript.")
        if (isinstance(raw["start_ms"], bool)
                or not isinstance(raw["start_ms"], int)
                or isinstance(raw["end_ms"], bool)
                or not isinstance(raw["end_ms"], int)
                or raw["start_ms"] != seg.start_ms
                or raw["end_ms"] != seg.end_ms):
            raise _fail("horodatage_divergent",
                        "Horodatage différent du segment cité.")
        quote = _normalize_text(raw["quote"], "quote", MAX_POINT_CHARS)
        if quote not in seg.text:
            raise _fail("citation_hallucinee",
                        "Citation absente du texte du segment cité.")
        points.append(SummaryPoint(seg.segment_id, seg.start_ms, seg.end_ms, quote))
    raw_warnings = payload["warnings"]
    if isinstance(raw_warnings, (str, bytes)) or not isinstance(
            raw_warnings, Sequence):
        raise _fail("type_invalide", "warnings doit être une liste.")
    summary = PreparedSummary(
        asset_id=payload["asset_id"],
        language=payload["language"],
        style=payload["style"],
        points=tuple(points),
        source_hash=payload["source_hash"],
        warnings=tuple(raw_warnings),
        summary_hash=payload["summary_hash"] if isinstance(
            payload["summary_hash"], str) else "",
    )
    if not isinstance(payload["summary_hash"], str):
        raise _fail("hash_invalide", "summary_hash doit être une chaîne.")
    return summary
