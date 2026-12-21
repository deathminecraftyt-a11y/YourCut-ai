"""Prototype — gate runner captions + voix SIMULÉ (logique pure, aucun rendu).

Décide si un job « sous-titres gravés (burn-in) + voix » *pourrait* partir,
sans jamais l'exécuter : aucune transcription réelle, aucun modèle, aucun
FFmpeg/Craft, aucun fichier, aucun réseau, aucun sous-processus. Le gate
ne fait que valider des déclarations et rendre un verdict.

Quatre verrous, tous obligatoires (fail-closed) :

1. **Transcription déclarée** — provenance explicite (``manual``,
   ``asr_declared``, ``imported``), langue BCP-47 simplifiée, segments
   monotones non chevauchants, relecture humaine déclarée si la source
   est automatique/importée. Une transcription « devinée » ou sans
   provenance est refusée : le gate ne transcrit rien lui-même.
2. **Burn-in en zone sûre** — cadre déclaré, boîte de sous-titres
   entièrement dans la zone sûre (marges relatives : haut >= 8 %,
   bas <= 75 %, côtés >= 16 % — constantes Shorts reprises du contrat
   captions voisin, recopiées ici pour garder la zone autonome),
   taille de police dans [44, 64] px à 1080x1920 (mise à l'échelle
   proportionnelle à la hauteur), contraste texte/fond déclaré >= 4,5.
3. **Voix et consentement** — mode ``none``/``original`` libre ;
   ``tts_synthetic`` exige une divulgation déclarée ; ``cloned`` exige
   en plus un consentement structuré (sujet, portée couvrant l'usage,
   preuve référencée, non expiré à l'instant du job, révocable).
   Imitation d'une personne réelle déclarée sans consentement couvrant
   l'imitation = refus. Voix de mineur clonée = refus systématique.
4. **Aperçu obligatoire** — un aperçu doit exister, couvrir toute la
   durée, avoir été approuvé par un humain *après* sa génération, et
   son empreinte doit correspondre à l'empreinte du plan courant :
   tout changement du plan après l'aperçu rend l'approbation périmée.

Frontière erreurs / violations : un plan *structurellement* invalide
(types, NaN, booléens déguisés en nombres, dates naïves, empreintes
mal formées) lève ``TypeError``/``ValueError`` — le gate ne devine
jamais. Un plan valide mais non conforme retourne un ``GateReport``
``passed=False`` avec des violations triées de façon déterministe.
``render_performed`` vaut toujours ``False`` : ce prototype ne rend
rien, et un verdict favorable n'est qu'une autorisation *simulée*.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

# --- Constantes zone sûre (relatives au cadre, reprises du contrat voisin) ---
SAFE_TOP_MIN = 0.08        # haut de la boîte >= 8 % de la hauteur
SAFE_BOTTOM_MAX = 0.75     # bas de la boîte <= 75 % (UI Shorts en dessous)
SAFE_SIDE_MIN = 0.16       # côtés >= 16 % de la largeur (boutons)
FONT_MIN_PX_AT_1920 = 44.0
FONT_MAX_PX_AT_1920 = 64.0
REFERENCE_HEIGHT = 1920.0
CONTRAST_MIN = 4.5         # WCAG AA texte normal, valeur déclarée vérifiée
MAX_SEGMENTS = 5000
MAX_DURATION_MS = 180_000  # borne Shorts du contrat voisin

_TRANSCRIPTION_SOURCES = frozenset({"manual", "asr_declared", "imported"})
_VOICE_MODES = frozenset({"none", "original", "tts_synthetic", "cloned"})
_CONSENT_SCOPES = frozenset({
    "voice_clone", "voice_clone_commercial", "impersonation",
})
_LANG_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")


def _check_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} doit être un nombre, pas {type(value).__name__}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} doit être fini (ni NaN ni infini)")
    return number


def _check_int(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} doit être un entier, pas {type(value).__name__}")
    return value


def _check_bool(value: object, name: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{name} doit être un booléen, pas {type(value).__name__}")
    return value


def _check_id(value: object, name: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise ValueError(f"{name} doit être un identifiant [A-Za-z0-9_.:-] (1-128)")
    return value


def _check_aware(value: object, name: str) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} doit être un datetime, pas {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} doit porter un fuseau horaire (datetime naïf refusé)")
    return value


@dataclass(frozen=True)
class Segment:
    """Segment de transcription déclaré (bornes en ms entières)."""

    start_ms: int
    end_ms: int
    text: str
    speaker: Optional[str] = None

    def __post_init__(self) -> None:
        _check_int(self.start_ms, "segment.start_ms")
        _check_int(self.end_ms, "segment.end_ms")
        if not isinstance(self.text, str):
            raise TypeError("segment.text doit être une chaîne")
        if self.speaker is not None:
            _check_id(self.speaker, "segment.speaker")


@dataclass(frozen=True)
class Transcription:
    """Transcription *déclarée* : le gate ne transcrit rien."""

    source: str                     # manual | asr_declared | imported
    language: str                   # ex. "fr", "fr-BE"
    segments: tuple[Segment, ...]
    human_reviewed: bool = False
    engine_declared: Optional[str] = None   # nom+version déclarés si ASR

    def __post_init__(self) -> None:
        if self.source not in _TRANSCRIPTION_SOURCES:
            raise ValueError(f"source de transcription inconnue : {self.source!r}")
        if not isinstance(self.language, str) or not _LANG_RE.match(self.language):
            raise ValueError(f"langue invalide (attendu ex. 'fr'/'fr-BE') : {self.language!r}")
        if not isinstance(self.segments, tuple) or not all(
            isinstance(s, Segment) for s in self.segments
        ):
            raise TypeError("transcription.segments doit être un tuple de Segment")
        if len(self.segments) > MAX_SEGMENTS:
            raise ValueError(f"trop de segments (> {MAX_SEGMENTS})")
        _check_bool(self.human_reviewed, "transcription.human_reviewed")
        if self.engine_declared is not None and not isinstance(self.engine_declared, str):
            raise TypeError("transcription.engine_declared doit être une chaîne ou None")


@dataclass(frozen=True)
class BurnIn:
    """Géométrie burn-in déclarée, en fractions du cadre [0, 1]."""

    frame_width: int
    frame_height: int
    box_left: float
    box_right: float
    box_top: float
    box_bottom: float
    font_px: float
    declared_contrast: float

    def __post_init__(self) -> None:
        _check_int(self.frame_width, "burn_in.frame_width")
        _check_int(self.frame_height, "burn_in.frame_height")
        if self.frame_width <= 0 or self.frame_height <= 0:
            raise ValueError("dimensions du cadre strictement positives requises")
        for name in ("box_left", "box_right", "box_top", "box_bottom"):
            value = _check_number(getattr(self, name), f"burn_in.{name}")
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"burn_in.{name} doit être dans [0, 1]")
        if _check_number(self.font_px, "burn_in.font_px") <= 0:
            raise ValueError("burn_in.font_px doit être > 0")
        if _check_number(self.declared_contrast, "burn_in.declared_contrast") < 1.0:
            raise ValueError("burn_in.declared_contrast doit être >= 1,0")


@dataclass(frozen=True)
class Consent:
    """Consentement voix structuré (référence de preuve, pas la preuve)."""

    subject_id: str
    scopes: frozenset[str]
    proof_ref: str
    granted_at: datetime
    expires_at: datetime
    revocable: bool = True
    subject_is_minor: bool = False

    def __post_init__(self) -> None:
        _check_id(self.subject_id, "consent.subject_id")
        if not isinstance(self.scopes, frozenset) or not self.scopes:
            raise ValueError("consent.scopes doit être un frozenset non vide")
        unknown = self.scopes - _CONSENT_SCOPES
        if unknown:
            raise ValueError(f"portées de consentement inconnues : {sorted(unknown)}")
        _check_id(self.proof_ref, "consent.proof_ref")
        _check_aware(self.granted_at, "consent.granted_at")
        _check_aware(self.expires_at, "consent.expires_at")
        _check_bool(self.revocable, "consent.revocable")
        _check_bool(self.subject_is_minor, "consent.subject_is_minor")


@dataclass(frozen=True)
class Voice:
    """Voix déclarée du job."""

    mode: str                       # none | original | tts_synthetic | cloned
    disclosure_declared: bool = False
    imitates_real_person: bool = False
    commercial_use: bool = False
    consent: Optional[Consent] = None

    def __post_init__(self) -> None:
        if self.mode not in _VOICE_MODES:
            raise ValueError(f"mode de voix inconnu : {self.mode!r}")
        _check_bool(self.disclosure_declared, "voice.disclosure_declared")
        _check_bool(self.imitates_real_person, "voice.imitates_real_person")
        _check_bool(self.commercial_use, "voice.commercial_use")
        if self.consent is not None and not isinstance(self.consent, Consent):
            raise TypeError("voice.consent doit être un Consent ou None")


@dataclass(frozen=True)
class Preview:
    """Aperçu obligatoire : existence, couverture, approbation, empreinte."""

    plan_fingerprint: str           # sha256 hex du plan approuvé
    generated_at: datetime
    approved_at: Optional[datetime] = None
    approved_by: Optional[str] = None
    covers_full_duration: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.plan_fingerprint, str) or not _SHA256_RE.match(
            self.plan_fingerprint
        ):
            raise ValueError("preview.plan_fingerprint doit être un sha256 hex minuscule")
        _check_aware(self.generated_at, "preview.generated_at")
        if self.approved_at is not None:
            _check_aware(self.approved_at, "preview.approved_at")
        if self.approved_by is not None:
            _check_id(self.approved_by, "preview.approved_by")
        _check_bool(self.covers_full_duration, "preview.covers_full_duration")


@dataclass(frozen=True)
class JobPlan:
    """Plan complet soumis au gate. ``duration_ms`` = durée média déclarée."""

    job_id: str
    duration_ms: int
    transcription: Transcription
    burn_in: BurnIn
    voice: Voice
    preview: Optional[Preview] = None

    def __post_init__(self) -> None:
        _check_id(self.job_id, "plan.job_id")
        _check_int(self.duration_ms, "plan.duration_ms")
        if self.duration_ms <= 0:
            raise ValueError("plan.duration_ms doit être > 0")
        if not isinstance(self.transcription, Transcription):
            raise TypeError("plan.transcription doit être une Transcription")
        if not isinstance(self.burn_in, BurnIn):
            raise TypeError("plan.burn_in doit être un BurnIn")
        if not isinstance(self.voice, Voice):
            raise TypeError("plan.voice doit être une Voice")
        if self.preview is not None and not isinstance(self.preview, Preview):
            raise TypeError("plan.preview doit être un Preview ou None")


@dataclass(frozen=True)
class Violation:
    code: str
    detail: str


@dataclass(frozen=True)
class GateReport:
    job_id: str
    passed: bool
    violations: tuple[Violation, ...]
    plan_fingerprint: str
    render_performed: bool = field(default=False, init=False)

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(v.code for v in self.violations)


def plan_fingerprint(plan: JobPlan) -> str:
    """Empreinte canonique du plan (hors aperçu : c'est elle qu'il approuve).

    JSON canonique (clés triées, séparateurs fixes) des déclarations qui
    déterminent le rendu simulé : transcription, géométrie, voix. Tout
    changement de ces champs invalide un aperçu antérieur.
    """
    if not isinstance(plan, JobPlan):
        raise TypeError("plan doit être un JobPlan")
    t, b, v = plan.transcription, plan.burn_in, plan.voice
    payload = {
        "job_id": plan.job_id,
        "duration_ms": plan.duration_ms,
        "transcription": {
            "source": t.source,
            "language": t.language,
            "human_reviewed": t.human_reviewed,
            "engine_declared": t.engine_declared,
            "segments": [
                [s.start_ms, s.end_ms, s.text, s.speaker] for s in t.segments
            ],
        },
        "burn_in": {
            "frame": [b.frame_width, b.frame_height],
            # float() : 61 et 61.0 sont le même plan, même empreinte.
            "box": [float(b.box_left), float(b.box_right),
                    float(b.box_top), float(b.box_bottom)],
            "font_px": float(b.font_px),
            "declared_contrast": float(b.declared_contrast),
        },
        "voice": {
            "mode": v.mode,
            "disclosure_declared": v.disclosure_declared,
            "imitates_real_person": v.imitates_real_person,
            "commercial_use": v.commercial_use,
            "consent": None if v.consent is None else {
                "subject_id": v.consent.subject_id,
                "scopes": sorted(v.consent.scopes),
                "proof_ref": v.consent.proof_ref,
                "granted_at": v.consent.granted_at.isoformat(),
                "expires_at": v.consent.expires_at.isoformat(),
                "revocable": v.consent.revocable,
                "subject_is_minor": v.consent.subject_is_minor,
            },
        },
    }
    canonical = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def evaluate(plan: JobPlan, *, now: datetime) -> GateReport:
    """Évalue les quatre verrous. Ne rend rien, n'écrit rien.

    ``now`` est injecté (jamais lu depuis l'horloge) pour des verdicts
    déterministes et testables ; il doit porter un fuseau.
    """
    if not isinstance(plan, JobPlan):
        raise TypeError("plan doit être un JobPlan")
    _check_aware(now, "now")
    violations: list[Violation] = []
    add = lambda code, detail: violations.append(Violation(code, detail))  # noqa: E731

    # --- Verrou 1 : transcription déclarée ---------------------------------
    t = plan.transcription
    if plan.duration_ms > MAX_DURATION_MS:
        add("duration_over_shorts_bound",
            f"durée {plan.duration_ms} ms > borne {MAX_DURATION_MS} ms")
    if not t.segments:
        add("transcription_empty", "aucun segment de transcription déclaré")
    if t.source == "asr_declared" and not (t.engine_declared or "").strip():
        add("transcription_engine_undeclared",
            "source ASR sans moteur+version déclarés")
    if t.source in ("asr_declared", "imported") and not t.human_reviewed:
        add("transcription_not_human_reviewed",
            f"transcription {t.source} non relue par un humain")
    previous_end = 0
    for index, seg in enumerate(t.segments):
        if not seg.text.strip():
            add("segment_text_empty", f"segment {index} : texte vide")
        if seg.start_ms < 0 or seg.end_ms <= seg.start_ms:
            add("segment_bounds_invalid",
                f"segment {index} : [{seg.start_ms}, {seg.end_ms}) invalide")
        elif seg.start_ms < previous_end:
            add("segment_overlap_or_unordered",
                f"segment {index} commence à {seg.start_ms} avant la fin "
                f"précédente {previous_end}")
        if seg.end_ms > plan.duration_ms:
            add("segment_beyond_duration",
                f"segment {index} finit à {seg.end_ms} > durée {plan.duration_ms}")
        previous_end = max(previous_end, seg.end_ms)

    # --- Verrou 2 : burn-in en zone sûre ------------------------------------
    b = plan.burn_in
    if b.box_left >= b.box_right or b.box_top >= b.box_bottom:
        add("burn_in_box_degenerate", "boîte de sous-titres dégénérée (aire nulle)")
    if b.box_top < SAFE_TOP_MIN:
        add("burn_in_above_safe_zone",
            f"haut {b.box_top:.3f} < {SAFE_TOP_MIN:.2f} de la hauteur")
    if b.box_bottom > SAFE_BOTTOM_MAX:
        add("burn_in_below_safe_zone",
            f"bas {b.box_bottom:.3f} > {SAFE_BOTTOM_MAX:.2f} (zone UI Shorts)")
    if b.box_left < SAFE_SIDE_MIN or b.box_right > 1.0 - SAFE_SIDE_MIN:
        add("burn_in_side_outside_safe_zone",
            f"côtés [{b.box_left:.3f}, {b.box_right:.3f}] hors "
            f"[{SAFE_SIDE_MIN:.2f}, {1.0 - SAFE_SIDE_MIN:.2f}]")
    scale = b.frame_height / REFERENCE_HEIGHT
    font_min, font_max = FONT_MIN_PX_AT_1920 * scale, FONT_MAX_PX_AT_1920 * scale
    if not font_min <= b.font_px <= font_max:
        add("burn_in_font_out_of_range",
            f"police {b.font_px} px hors [{font_min:.1f}, {font_max:.1f}] "
            f"pour un cadre de {b.frame_height} px de haut")
    if b.declared_contrast < CONTRAST_MIN:
        add("burn_in_contrast_below_aa",
            f"contraste déclaré {b.declared_contrast} < {CONTRAST_MIN} (WCAG AA)")

    # --- Verrou 3 : voix et consentement ------------------------------------
    v = plan.voice
    if v.mode in ("tts_synthetic", "cloned") and not v.disclosure_declared:
        add("voice_disclosure_missing",
            f"voix {v.mode} sans divulgation déclarée")
    if v.mode == "cloned":
        c = v.consent
        if c is None:
            add("voice_clone_without_consent", "clonage vocal sans consentement")
        else:
            if c.subject_is_minor:
                add("voice_clone_minor_forbidden",
                    "clonage de voix de mineur refusé systématiquement")
            if "voice_clone" not in c.scopes and "voice_clone_commercial" not in c.scopes:
                add("consent_scope_missing_clone",
                    "le consentement ne couvre pas le clonage vocal")
            if v.commercial_use and "voice_clone_commercial" not in c.scopes:
                add("consent_scope_missing_commercial",
                    "usage commercial non couvert par le consentement")
            if c.granted_at > now:
                add("consent_not_yet_granted", "consentement accordé dans le futur")
            if c.expires_at <= now:
                add("consent_expired", "consentement expiré à l'instant du job")
            if c.expires_at <= c.granted_at:
                add("consent_window_invalid", "expiration avant ou à l'accord")
            if not c.revocable:
                add("consent_not_revocable", "consentement non révocable refusé")
    if v.imitates_real_person:
        covered = (
            v.consent is not None and "impersonation" in v.consent.scopes
            and v.consent.granted_at <= now < v.consent.expires_at
            and v.consent.revocable and not v.consent.subject_is_minor
        )
        if not covered:
            add("impersonation_without_consent",
                "imitation d'une personne réelle sans consentement couvrant "
                "l'imitation, en cours de validité")

    # --- Verrou 4 : aperçu obligatoire --------------------------------------
    fingerprint = plan_fingerprint(plan)
    p = plan.preview
    if p is None:
        add("preview_missing", "aucun aperçu : approbation impossible")
    else:
        if p.plan_fingerprint != fingerprint:
            add("preview_stale_plan_changed",
                "le plan a changé depuis l'aperçu approuvé (empreinte différente)")
        if not p.covers_full_duration:
            add("preview_partial_coverage",
                "l'aperçu ne couvre pas toute la durée")
        if p.approved_at is None or p.approved_by is None:
            add("preview_not_approved", "aperçu non approuvé par un humain identifié")
        elif p.approved_at < p.generated_at:
            add("preview_approved_before_generation",
                "approbation antérieure à la génération de l'aperçu")
        if p.generated_at > now:
            add("preview_from_future", "aperçu généré dans le futur")
        if p.approved_at is not None and p.approved_at > now:
            add("preview_approved_in_future",
                "approbation datée dans le futur")

    ordered = tuple(sorted(violations, key=lambda x: (x.code, x.detail)))
    return GateReport(
        job_id=plan.job_id,
        passed=not ordered,
        violations=ordered,
        plan_fingerprint=fingerprint,
    )
