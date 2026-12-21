"""Contrat pur « floutage visages/plaques vie privée » (prototype simulé).

Logique pure, aucun câblage produit, aucun MCP. Ce module ne détecte
RIEN : aucune détection de visage/plaque, aucune reconnaissance faciale,
aucune OCR, aucun modèle, aucune image lue. Il valide uniquement un
plan *déclaré* (régions bornées fournies par l'humain ou un fournisseur
externe déclaré, suivi par keyframes déclarés, consentement, aperçu
obligatoire) et refuse par défaut (fail-closed) dès qu'une garantie
déclarée manque. Une autorisation ici ne prouve jamais que toutes les
personnes/plaques réelles sont couvertes : la complétude repose sur
l'attestation humaine et l'aperçu, explicitement.

Frontière erreurs/refus (même convention que les prototypes voisins) :
modèle structurellement invalide (types, booléen comme nombre, NaN,
coordonnées hors [0,1], doublons, bornes dépassées, clés d'identité)
-> ``ValueError``/``TypeError``. Modèle valide mais non sûr ->
``Decision(allowed=False, refusals=...)``, jamais d'autorisation
partielle.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import date

# --- Bornes et seuils du contrat (constantes, pas de réglage silencieux) ---
MAX_REGIONS = 256
MAX_KEYFRAMES_PER_REGION = 10_000
MAX_CLIP_FRAMES = 10_000_000
MIN_REGION_SIDE = 0.01          # côté normalisé minimal d'une région
MIN_MARGIN_RATIO = 0.10         # marge d'expansion >= 10 % du côté
MIN_EFFECT_STRENGTH = 0.60      # force normalisée minimale (flou/pixel/black)
MAX_TRACK_GAP_SECONDS = 1.0     # écart max entre keyframes déclarés
MAX_CENTER_JUMP = 0.35          # déplacement centre max entre keyframes
PREVIEW_MAX_GAP_SECONDS = 2.0   # densité minimale des frames d'aperçu

REGION_KINDS = ("face", "license_plate")
EFFECT_KINDS = ("blur", "pixelate", "black_box")
SOURCE_KINDS = ("manual_declaration", "declared_external")
CONSENT_ROLES = ("self", "guardian", "owner", "rights_holder")
REQUIRED_CONSENT_SCOPE = "privacy_blur"

# Clés interdites : ce contrat ne transporte jamais d'identité.
FORBIDDEN_KEYS = frozenset({
    "identity", "name", "person_id", "person_name", "embedding",
    "biometric", "biometrics", "face_id", "plate_text", "ocr_text",
    "license_plate_text", "age", "gender", "ethnicity",
})


def _num(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{field}: nombre attendu, reçu {type(value).__name__}")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{field}: valeur non finie refusée")
    return value


def _int(value, field):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field}: entier attendu, reçu {type(value).__name__}")
    return value


def _str(value, field):
    if not isinstance(value, str):
        raise TypeError(f"{field}: chaîne attendue, reçu {type(value).__name__}")
    return value


def _bool(value, field):
    if not isinstance(value, bool):
        raise TypeError(f"{field}: booléen attendu, reçu {type(value).__name__}")
    return value


@dataclass(frozen=True)
class Box:
    """Boîte normalisée bornée dans le cadre [0,1]x[0,1]."""
    x: float
    y: float
    w: float
    h: float

    def __post_init__(self):
        for f in ("x", "y", "w", "h"):
            object.__setattr__(self, f, _num(getattr(self, f), f"box.{f}"))
        if not (0.0 <= self.x <= 1.0 and 0.0 <= self.y <= 1.0):
            raise ValueError("box: origine hors [0,1]")
        if self.w <= 0.0 or self.h <= 0.0:
            raise ValueError("box: taille strictement positive requise")
        if self.x + self.w > 1.0 or self.y + self.h > 1.0:
            raise ValueError("box: boîte dépassant le cadre refusée (jamais rognée en silence)")

    @property
    def center(self):
        return (self.x + self.w / 2.0, self.y + self.h / 2.0)

    def expanded(self, margin_ratio):
        """Boîte élargie de ``margin_ratio`` de chaque côté, rognée au cadre."""
        dx, dy = self.w * margin_ratio, self.h * margin_ratio
        x0, y0 = max(0.0, self.x - dx), max(0.0, self.y - dy)
        x1 = min(1.0, self.x + self.w + dx)
        y1 = min(1.0, self.y + self.h + dy)
        return Box(x0, y0, x1 - x0, y1 - y0)

    def touches_edge(self):
        return (self.x == 0.0 or self.y == 0.0
                or self.x + self.w == 1.0 or self.y + self.h == 1.0)


@dataclass(frozen=True)
class Keyframe:
    frame: int
    box: Box

    def __post_init__(self):
        _int(self.frame, "keyframe.frame")
        if self.frame < 0:
            raise ValueError("keyframe.frame: négatif refusé")
        if not isinstance(self.box, Box):
            raise TypeError("keyframe.box: Box attendue")


@dataclass(frozen=True)
class Region:
    """Région sensible déclarée (visage ou plaque), suivi déclaré."""
    region_id: str
    kind: str                      # "face" | "license_plate"
    start_frame: int
    end_frame: int                 # inclusif
    keyframes: tuple               # tuple[Keyframe, ...], triés croissants
    source: str                    # SOURCE_KINDS, jamais "détection" ici
    provenance: str                # qui/quoi a déclaré ces boîtes
    subject_minor_declared: bool = False

    def __post_init__(self):
        _str(self.region_id, "region.region_id")
        if not self.region_id.strip():
            raise ValueError("region.region_id: vide refusé")
        if self.kind not in REGION_KINDS:
            raise ValueError(f"region.kind: {self.kind!r} hors {REGION_KINDS}")
        _int(self.start_frame, "region.start_frame")
        _int(self.end_frame, "region.end_frame")
        if self.start_frame < 0 or self.end_frame < self.start_frame:
            raise ValueError("region: intervalle de frames invalide")
        if self.source not in SOURCE_KINDS:
            raise ValueError(
                f"region.source: {self.source!r} refusée — ce prototype "
                f"n'accepte que {SOURCE_KINDS} (aucune détection réelle)")
        _str(self.provenance, "region.provenance")
        _bool(self.subject_minor_declared, "region.subject_minor_declared")
        kfs = tuple(self.keyframes)
        object.__setattr__(self, "keyframes", kfs)
        if not kfs:
            raise ValueError("region.keyframes: au moins un keyframe déclaré requis")
        if len(kfs) > MAX_KEYFRAMES_PER_REGION:
            raise ValueError("region.keyframes: borne dépassée")
        frames = [k.frame for k in kfs]
        if any(not isinstance(k, Keyframe) for k in kfs):
            raise TypeError("region.keyframes: Keyframe attendues")
        if frames != sorted(frames) or len(set(frames)) != len(frames):
            raise ValueError("region.keyframes: frames strictement croissants requis")
        if frames[0] < self.start_frame or frames[-1] > self.end_frame:
            raise ValueError("region.keyframes: keyframe hors intervalle déclaré")


@dataclass(frozen=True)
class Effect:
    kind: str                      # EFFECT_KINDS, irréversibles seulement
    strength: float                # normalisée [0,1]
    margin_ratio: float            # expansion de sécurité déclarée

    def __post_init__(self):
        if self.kind not in EFFECT_KINDS:
            raise ValueError(f"effect.kind: {self.kind!r} hors {EFFECT_KINDS}")
        object.__setattr__(self, "strength", _num(self.strength, "effect.strength"))
        object.__setattr__(self, "margin_ratio",
                           _num(self.margin_ratio, "effect.margin_ratio"))
        if not 0.0 <= self.strength <= 1.0:
            raise ValueError("effect.strength: hors [0,1]")
        if not 0.0 <= self.margin_ratio <= 1.0:
            raise ValueError("effect.margin_ratio: hors [0,1]")


@dataclass(frozen=True)
class Consent:
    granted_by_role: str           # CONSENT_ROLES
    scopes: tuple                  # doit contenir "privacy_blur"
    valid_until: date
    revoked: bool = False

    def __post_init__(self):
        if self.granted_by_role not in CONSENT_ROLES:
            raise ValueError(f"consent.granted_by_role: {self.granted_by_role!r} inconnu")
        scopes = tuple(self.scopes)
        object.__setattr__(self, "scopes", scopes)
        if any(not isinstance(s, str) for s in scopes):
            raise TypeError("consent.scopes: chaînes attendues")
        if not isinstance(self.valid_until, date):
            raise TypeError("consent.valid_until: datetime.date attendue")
        _bool(self.revoked, "consent.revoked")


@dataclass(frozen=True)
class PreviewReceipt:
    """Preuve d'aperçu humain lié à l'empreinte exacte du plan."""
    plan_fingerprint: str
    reviewer: str
    previewed_frames: tuple        # tuple[int, ...]
    all_regions_confirmed: bool

    def __post_init__(self):
        _str(self.plan_fingerprint, "preview.plan_fingerprint")
        _str(self.reviewer, "preview.reviewer")
        frames = tuple(self.previewed_frames)
        object.__setattr__(self, "previewed_frames", frames)
        for f in frames:
            _int(f, "preview.previewed_frames")
            if f < 0:
                raise ValueError("preview.previewed_frames: négatif refusé")
        _bool(self.all_regions_confirmed, "preview.all_regions_confirmed")


@dataclass(frozen=True)
class Plan:
    clip_id: str
    clip_frames: int               # durée totale en frames (> 0)
    fps: float
    regions: tuple                 # tuple[Region, ...]
    effect: Effect
    completeness_attested: bool    # attestation humaine : tout est déclaré
    evaluation_date: date          # déclarée, jamais l'horloge (déterminisme)
    consent: Consent | None = None
    preview: PreviewReceipt | None = None

    def __post_init__(self):
        _str(self.clip_id, "plan.clip_id")
        if not self.clip_id.strip():
            raise ValueError("plan.clip_id: vide refusé")
        _int(self.clip_frames, "plan.clip_frames")
        if not 1 <= self.clip_frames <= MAX_CLIP_FRAMES:
            raise ValueError("plan.clip_frames: hors bornes")
        object.__setattr__(self, "fps", _num(self.fps, "plan.fps"))
        if not 1.0 <= self.fps <= 240.0:
            raise ValueError("plan.fps: hors [1,240]")
        regions = tuple(self.regions)
        object.__setattr__(self, "regions", regions)
        if len(regions) > MAX_REGIONS:
            raise ValueError("plan.regions: borne dépassée")
        if any(not isinstance(r, Region) for r in regions):
            raise TypeError("plan.regions: Region attendues")
        ids = [r.region_id for r in regions]
        if len(set(ids)) != len(ids):
            raise ValueError("plan.regions: region_id en double refusé")
        if not isinstance(self.effect, Effect):
            raise TypeError("plan.effect: Effect attendue")
        _bool(self.completeness_attested, "plan.completeness_attested")
        if not isinstance(self.evaluation_date, date):
            raise TypeError("plan.evaluation_date: datetime.date attendue")
        if self.consent is not None and not isinstance(self.consent, Consent):
            raise TypeError("plan.consent: Consent ou None")
        if self.preview is not None and not isinstance(self.preview, PreviewReceipt):
            raise TypeError("plan.preview: PreviewReceipt ou None")


@dataclass(frozen=True)
class Finding:
    code: str
    region_id: str                 # "" si global
    detail: str


@dataclass(frozen=True)
class Decision:
    allowed: bool
    fingerprint: str
    refusals: tuple                # tuple[Finding, ...] triés déterministe
    warnings: tuple


def plan_fingerprint(plan):
    """SHA-256 du contenu du plan, hors aperçu (circulaire) et hors date
    d'évaluation (le temps qui passe ne périme pas l'aperçu ; le
    consentement, lui, est revérifié à chaque évaluation)."""
    payload = {
        "clip_id": plan.clip_id,
        "clip_frames": plan.clip_frames,
        "fps": plan.fps,
        "completeness_attested": plan.completeness_attested,
        "effect": {"kind": plan.effect.kind, "strength": plan.effect.strength,
                   "margin_ratio": plan.effect.margin_ratio},
        "consent": None if plan.consent is None else {
            "granted_by_role": plan.consent.granted_by_role,
            "scopes": sorted(plan.consent.scopes),
            "valid_until": plan.consent.valid_until.isoformat(),
            "revoked": plan.consent.revoked,
        },
        "regions": [{
            "region_id": r.region_id, "kind": r.kind,
            "start_frame": r.start_frame, "end_frame": r.end_frame,
            "source": r.source, "provenance": r.provenance,
            "subject_minor_declared": r.subject_minor_declared,
            "keyframes": [{"frame": k.frame, "box": [k.box.x, k.box.y, k.box.w, k.box.h]}
                          for k in r.keyframes],
        } for r in sorted(plan.regions, key=lambda r: r.region_id)],
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def region_box_at(region, frame, margin_ratio=0.0):
    """Boîte interpolée (linéaire) à ``frame``, élargie de la marge.

    Géométrie pure uniquement : un retour non-None n'autorise rien.
    Hors intervalle déclaré ou hors keyframes -> None (jamais
    d'extrapolation ni de clamp silencieux sur un bord non suivi).
    """
    _int(frame, "frame")
    kfs = region.keyframes
    if (frame < region.start_frame or frame > region.end_frame
            or frame < kfs[0].frame or frame > kfs[-1].frame):
        return None
    if frame == kfs[0].frame:
        box = kfs[0].box
    elif frame == kfs[-1].frame:
        box = kfs[-1].box
    else:
        box = kfs[-1].box
        for a, b in zip(kfs, kfs[1:]):
            if a.frame <= frame <= b.frame:
                t = (frame - a.frame) / (b.frame - a.frame)
                box = Box(
                    a.box.x + t * (b.box.x - a.box.x),
                    a.box.y + t * (b.box.y - a.box.y),
                    a.box.w + t * (b.box.w - a.box.w),
                    a.box.h + t * (b.box.h - a.box.h),
                )
                break
    return box.expanded(margin_ratio) if margin_ratio else box


def evaluate(plan):
    """Décision fail-closed : autorisé ssi zéro refus."""
    if not isinstance(plan, Plan):
        raise TypeError("plan: Plan attendu")
    refusals, warnings = [], []
    fingerprint = plan_fingerprint(plan)
    max_gap = max(1, int(round(MAX_TRACK_GAP_SECONDS * plan.fps)))
    preview_max_gap = max(1, int(round(PREVIEW_MAX_GAP_SECONDS * plan.fps)))

    if not plan.regions:
        refusals.append(Finding(
            "NO_REGIONS_DECLARED", "",
            "aucune région déclarée : refus fail-closed (l'absence de "
            "déclaration ne prouve pas l'absence de visage/plaque)"))
    if not plan.completeness_attested:
        refusals.append(Finding(
            "COMPLETENESS_NOT_ATTESTED", "",
            "attestation humaine de complétude absente : sans détection "
            "réelle, rien ne garantit que tout est déclaré"))
    if plan.effect.strength < MIN_EFFECT_STRENGTH:
        refusals.append(Finding(
            "EFFECT_TOO_WEAK", "",
            f"force {plan.effect.strength} < {MIN_EFFECT_STRENGTH}"))
    if plan.effect.margin_ratio < MIN_MARGIN_RATIO:
        refusals.append(Finding(
            "MARGIN_TOO_SMALL", "",
            f"marge {plan.effect.margin_ratio} < {MIN_MARGIN_RATIO}"))

    # --- Consentement ---
    consent = plan.consent
    if consent is None:
        refusals.append(Finding("CONSENT_MISSING", "", "consentement absent"))
    else:
        if consent.revoked:
            refusals.append(Finding("CONSENT_REVOKED", "", "consentement révoqué"))
        if REQUIRED_CONSENT_SCOPE not in consent.scopes:
            refusals.append(Finding(
                "CONSENT_SCOPE_MISSING", "",
                f"scope {REQUIRED_CONSENT_SCOPE!r} absent de {consent.scopes}"))
        if consent.valid_until < plan.evaluation_date:
            refusals.append(Finding(
                "CONSENT_EXPIRED", "",
                f"consentement expiré le {consent.valid_until} "
                f"(évaluation {plan.evaluation_date})"))
        if (any(r.kind == "face" and r.subject_minor_declared for r in plan.regions)
                and consent.granted_by_role != "guardian"):
            refusals.append(Finding(
                "CONSENT_GUARDIAN_REQUIRED", "",
                "mineur déclaré : consentement d'un guardian requis"))

    # --- Régions bornées + suivi déclaré ---
    for r in plan.regions:
        if r.end_frame >= plan.clip_frames:
            refusals.append(Finding(
                "REGION_BEYOND_CLIP", r.region_id,
                f"end_frame {r.end_frame} >= clip_frames {plan.clip_frames}"))
        if not r.provenance.strip():
            refusals.append(Finding(
                "PROVENANCE_MISSING", r.region_id,
                "provenance de la déclaration vide"))
        for k in r.keyframes:
            if k.box.w < MIN_REGION_SIDE or k.box.h < MIN_REGION_SIDE:
                refusals.append(Finding(
                    "REGION_TOO_SMALL", r.region_id,
                    f"keyframe {k.frame}: côté < {MIN_REGION_SIDE}"))
            if k.box.touches_edge():
                warnings.append(Finding(
                    "EDGE_MARGIN_CLIPPED", r.region_id,
                    f"keyframe {k.frame}: boîte au bord, marge rognée au cadre"))
        if r.keyframes[0].frame != r.start_frame or r.keyframes[-1].frame != r.end_frame:
            refusals.append(Finding(
                "TRACKING_EDGE_UNCOVERED", r.region_id,
                "premier/dernier keyframe != bornes de l'intervalle : "
                "frames de bord non couvertes par le suivi déclaré"))
        for a, b in zip(r.keyframes, r.keyframes[1:]):
            if b.frame - a.frame > max_gap:
                refusals.append(Finding(
                    "TRACKING_GAP_TOO_LARGE", r.region_id,
                    f"écart {b.frame - a.frame} frames > {max_gap} entre "
                    f"{a.frame} et {b.frame} : suivi perdu possible, refus"))
            (ax, ay), (bx, by) = a.box.center, b.box.center
            jump = math.hypot(bx - ax, by - ay)
            if jump > MAX_CENTER_JUMP:
                refusals.append(Finding(
                    "TRACKING_JUMP_SUSPECT", r.region_id,
                    f"saut de centre {jump:.3f} > {MAX_CENTER_JUMP} entre "
                    f"{a.frame} et {b.frame} : keyframes plus denses requis"))

    # --- Aperçu obligatoire, lié à l'empreinte exacte ---
    preview = plan.preview
    if preview is None:
        refusals.append(Finding(
            "PREVIEW_MISSING", "", "aperçu humain obligatoire absent"))
    else:
        if preview.plan_fingerprint != fingerprint:
            refusals.append(Finding(
                "PREVIEW_STALE", "",
                "aperçu lié à une autre empreinte : le plan a changé "
                "depuis l'aperçu, nouvel aperçu requis"))
        if not preview.reviewer.strip():
            refusals.append(Finding("PREVIEW_REVIEWER_MISSING", "", "relecteur vide"))
        if not preview.all_regions_confirmed:
            refusals.append(Finding(
                "PREVIEW_NOT_CONFIRMED", "",
                "toutes les régions non confirmées à l'aperçu"))
        seen = sorted(set(preview.previewed_frames))
        for r in plan.regions:
            inside = [f for f in seen if r.start_frame <= f <= r.end_frame]
            anchors = [r.start_frame, *inside, r.end_frame]
            covered = (r.start_frame in seen and r.end_frame in seen and all(
                b - a <= preview_max_gap for a, b in zip(anchors, anchors[1:])))
            if not covered:
                refusals.append(Finding(
                    "PREVIEW_COVERAGE_INSUFFICIENT", r.region_id,
                    "aperçu ne couvre pas bornes + densité "
                    f"<= {preview_max_gap} frames de la région"))

    key = lambda f: (f.code, f.region_id, f.detail)  # noqa: E731
    refusals_t = tuple(sorted(set(refusals), key=key))
    warnings_t = tuple(sorted(set(warnings), key=key))
    return Decision(allowed=not refusals_t, fingerprint=fingerprint,
                    refusals=refusals_t, warnings=warnings_t)


def make_preview_receipt(plan, reviewer, previewed_frames, all_regions_confirmed):
    """Construit un reçu lié à l'empreinte actuelle du plan.

    Simulation : dans le produit, seul un vrai aperçu rendu pourra
    émettre ce reçu ; ici l'appelant déclare frames + confirmation.
    """
    return PreviewReceipt(
        plan_fingerprint=plan_fingerprint(plan), reviewer=reviewer,
        previewed_frames=tuple(previewed_frames),
        all_regions_confirmed=all_regions_confirmed)


# --- Parseur dict fail-closed : clés inconnues/interdites = refus net ---
def _check_keys(obj, allowed, where):
    if not isinstance(obj, dict):
        raise TypeError(f"{where}: objet attendu")
    for k in obj:
        if k in FORBIDDEN_KEYS:
            raise ValueError(
                f"{where}.{k}: clé d'identité interdite — ce contrat ne "
                "transporte ni identité, ni biométrie, ni texte de plaque")
        if k not in allowed:
            raise ValueError(f"{where}.{k}: clé inconnue refusée (fail-closed)")
    missing = allowed - set(obj)
    # Les champs optionnels sont retirés de `allowed` par l'appelant.
    if missing:
        raise ValueError(f"{where}: clés manquantes {sorted(missing)}")


def plan_from_dict(data):
    """Construit un Plan depuis un dict, sans jamais deviner un champ."""
    _check_keys(data, {"clip_id", "clip_frames", "fps", "regions", "effect",
                       "completeness_attested", "evaluation_date",
                       "consent", "preview"}, "plan")
    regions = []
    for i, rd in enumerate(data["regions"]):
        _check_keys(rd, {"region_id", "kind", "start_frame", "end_frame",
                         "keyframes", "source", "provenance",
                         "subject_minor_declared"}, f"regions[{i}]")
        kfs = []
        for j, kd in enumerate(rd["keyframes"]):
            _check_keys(kd, {"frame", "box"}, f"regions[{i}].keyframes[{j}]")
            _check_keys(kd["box"], {"x", "y", "w", "h"},
                        f"regions[{i}].keyframes[{j}].box")
            kfs.append(Keyframe(kd["frame"], Box(**kd["box"])))
        regions.append(Region(
            region_id=rd["region_id"], kind=rd["kind"],
            start_frame=rd["start_frame"], end_frame=rd["end_frame"],
            keyframes=tuple(kfs), source=rd["source"],
            provenance=rd["provenance"],
            subject_minor_declared=rd["subject_minor_declared"]))
    _check_keys(data["effect"], {"kind", "strength", "margin_ratio"}, "effect")
    consent = None
    if data["consent"] is not None:
        _check_keys(data["consent"], {"granted_by_role", "scopes",
                                      "valid_until", "revoked"}, "consent")
        consent = Consent(
            granted_by_role=data["consent"]["granted_by_role"],
            scopes=tuple(data["consent"]["scopes"]),
            valid_until=date.fromisoformat(data["consent"]["valid_until"]),
            revoked=data["consent"]["revoked"])
    preview = None
    if data["preview"] is not None:
        _check_keys(data["preview"], {"plan_fingerprint", "reviewer",
                                      "previewed_frames",
                                      "all_regions_confirmed"}, "preview")
        preview = PreviewReceipt(
            plan_fingerprint=data["preview"]["plan_fingerprint"],
            reviewer=data["preview"]["reviewer"],
            previewed_frames=tuple(data["preview"]["previewed_frames"]),
            all_regions_confirmed=data["preview"]["all_regions_confirmed"])
    return Plan(
        clip_id=data["clip_id"], clip_frames=data["clip_frames"],
        fps=data["fps"], regions=tuple(regions),
        effect=Effect(**data["effect"]),
        completeness_attested=data["completeness_attested"],
        evaluation_date=date.fromisoformat(data["evaluation_date"]),
        consent=consent, preview=preview)
