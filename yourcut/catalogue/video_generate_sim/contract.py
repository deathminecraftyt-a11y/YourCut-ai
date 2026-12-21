"""Contrat pur « génération vidéo IA » (prototype simulé, fail-closed).

Couvre les cinq modes du catalogue 1320 (lignes 594-598) :
``text_to_video``, ``image_to_video``, ``video_to_video``,
``complementary`` (séquence complémentaire) et ``extend`` (extension).
Logique pure : aucun câblage produit, aucun MCP, AUCUNE génération
réelle — aucun modèle appelé, aucun réseau, aucun média lu ou écrit.
Le module valide une demande *déclarée* (prompt/durée/dimensions
bornés, source épinglée par empreinte quand le mode l'exige, licence
modèle vérifiée et capacités déclarées, divulgation IA obligatoire,
aperçu humain lié à l'empreinte) et refuse par défaut dès qu'une
garantie manque. ``allowed=True`` = « contrat complet pour un futur
moteur » ; seul artefact : un manifeste ``SIMULATED_NO_MEDIA``.

Frontière erreurs/refus (convention des prototypes voisins) : modèle
structurellement invalide (types, booléen comme nombre, NaN, bornes,
clés secrètes/inconnues, caractères de contrôle/bidi) ->
``ValueError``/``TypeError``. Modèle valide mais non sûr ->
``Decision(allowed=False, refusals=...)``, toutes raisons collectées,
jamais d'autorisation partielle, jamais de troncature silencieuse.

Limite assumée : aucune analyse sémantique du prompt ni de la source.
Les risques reposent sur des déclarations tri-état (``None`` =
inconnu = refus) et l'aperçu humain. Ce n'est pas un avis juridique.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

# --- Bornes du contrat (constantes, pas de réglage silencieux) ---
MODES = ("text_to_video", "image_to_video", "video_to_video",
         "complementary", "extend")
SOURCE_KIND_BY_MODE = {  # None = aucune source admise
    "text_to_video": None, "image_to_video": "image",
    "video_to_video": "video", "complementary": "video",
    "extend": "video",
}
MIN_PROMPT_CHARS, MAX_PROMPT_CHARS = 10, 2000
MAX_NEGATIVE_PROMPT_CHARS = 500
MIN_DURATION_SECONDS, MAX_DURATION_SECONDS = 1.0, 30.0
MAX_TOTAL_DURATION_SECONDS = 600.0   # source + extension (extend)
MAX_SOURCE_DURATION_SECONDS = 600.0
MIN_DIMENSION, MAX_WIDTH, MAX_HEIGHT = 256, 3840, 2160
DIMENSION_MULTIPLE = 8               # alignement codec (1080 % 8 == 0)
MAX_PIXELS = MAX_WIDTH * MAX_HEIGHT
MIN_ASPECT_RATIO, MAX_ASPECT_RATIO = 0.4, 2.4   # ~9:16 .. ~21:9
ASPECT_TOLERANCE = 0.02              # écart source/sortie admis (2 %)
FPS_VALUES = (24, 25, 30, 60)
MAX_VARIANTS, MAX_SEED = 4, 2**31 - 1
MIN_DISCLOSURE_CHARS, MAX_DISCLOSURE_CHARS = 8, 120
MAX_ATTRIBUTION_CHARS, MAX_REVIEWER_CHARS = 300, 80
MAX_COST_UNITS = 10_000
DISTRIBUTIONS = ("local", "separate_process", "cloud_byok")
COMMERCIAL_VALUES = ("allowed", "forbidden", "unknown")
DISCLOSURE_PLACEMENTS = ("burned_in", "overlay_metadata", "both")
FORBIDDEN_KEYS = frozenset({
    "api_key", "apikey", "token", "secret", "password", "credential",
    "credentials", "authorization", "cookie", "private_key",
})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_PINNED_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
_FAKE_REAL_TERMS = ("filmée en vrai", "filme en vrai", "100% réel",
                    "100 % réel", "sans ia", "no ai", "real footage")


def _str(v, name):
    if not isinstance(v, str):
        raise TypeError(f"{name}: chaîne attendue, reçu {type(v).__name__}")
    return v


def _bool(v, name):
    if not isinstance(v, bool):
        raise TypeError(f"{name}: booléen attendu, reçu {type(v).__name__}")
    return v


def _tri(v, name):
    if v is not None and not isinstance(v, bool):
        raise TypeError(f"{name}: booléen ou None attendu")
    return v


def _int(v, name):
    if isinstance(v, bool) or not isinstance(v, int):
        raise TypeError(f"{name}: entier attendu, reçu {type(v).__name__}")
    return v


def _num(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise TypeError(f"{name}: nombre attendu, reçu {type(v).__name__}")
    v = float(v)
    if not math.isfinite(v):
        raise ValueError(f"{name}: valeur non finie refusée")
    return v


def _clean_text(v, name, max_chars, min_chars=0):
    v = _str(v, name)
    for ch in v:
        if unicodedata.category(ch) in ("Cc", "Cf") and ch != "\n":
            raise ValueError(f"{name}: caractère de contrôle/format refusé "
                             f"(U+{ord(ch):04X})")
    v = " ".join(v.split())
    if len(v) < min_chars:
        raise ValueError(f"{name}: au moins {min_chars} caractères requis")
    if len(v) > max_chars:
        raise ValueError(f"{name}: au plus {max_chars} caractères "
                         f"(reçu {len(v)}, jamais tronqué en silence)")
    return v


def _check_dimensions(width, height, where):
    for name, v, cap in (("width", width, MAX_WIDTH),
                         ("height", height, MAX_HEIGHT)):
        _int(v, f"{where}.{name}")
        if not (MIN_DIMENSION <= v <= cap):
            raise ValueError(f"{where}.{name} hors [{MIN_DIMENSION},{cap}]")
        if v % DIMENSION_MULTIPLE:
            raise ValueError(f"{where}.{name}={v} non multiple de "
                             f"{DIMENSION_MULTIPLE} (jamais arrondi)")
    if width * height > MAX_PIXELS:
        raise ValueError(f"{where}: {width}x{height} dépasse {MAX_PIXELS} px")
    ratio = width / height
    if not (MIN_ASPECT_RATIO <= ratio <= MAX_ASPECT_RATIO):
        raise ValueError(f"{where}: ratio {ratio:.3f} hors "
                         f"[{MIN_ASPECT_RATIO},{MAX_ASPECT_RATIO}]")


@dataclass(frozen=True)
class GenerationSpec:
    """Mode + prompt borné + durée/dimensions explicites bornées."""
    mode: str
    prompt: str
    negative_prompt: str = ""
    duration_seconds: float = 5.0
    width: int = 1920
    height: int = 1080
    fps: int = 25
    variants: int = 1
    seed: int | None = None
    strength: float | None = None        # video_to_video uniquement
    insert_at_seconds: float | None = None  # complementary uniquement

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"mode hors {MODES}")
        object.__setattr__(self, "prompt", _clean_text(
            self.prompt, "prompt", MAX_PROMPT_CHARS, MIN_PROMPT_CHARS))
        object.__setattr__(self, "negative_prompt", _clean_text(
            self.negative_prompt, "negative_prompt",
            MAX_NEGATIVE_PROMPT_CHARS))
        d = _num(self.duration_seconds, "duration_seconds")
        if not (MIN_DURATION_SECONDS <= d <= MAX_DURATION_SECONDS):
            raise ValueError(f"duration_seconds hors "
                             f"[{MIN_DURATION_SECONDS},{MAX_DURATION_SECONDS}]")
        object.__setattr__(self, "duration_seconds", d)
        _check_dimensions(self.width, self.height, "spec")
        if _int(self.fps, "fps") not in FPS_VALUES:
            raise ValueError(f"fps hors {FPS_VALUES}")
        if not (1 <= _int(self.variants, "variants") <= MAX_VARIANTS):
            raise ValueError(f"variants hors [1,{MAX_VARIANTS}]")
        if self.seed is not None and not (0 <= _int(self.seed, "seed")
                                          <= MAX_SEED):
            raise ValueError(f"seed hors [0,{MAX_SEED}]")
        # Paramètres de mode : présents hors de leur mode = erreur, pas
        # un réglage ignoré en silence.
        if self.mode == "video_to_video":
            if self.strength is None:
                raise ValueError("strength requis en video_to_video")
            s = _num(self.strength, "strength")
            if not (0.0 < s <= 1.0):
                raise ValueError("strength hors (0,1]")
            object.__setattr__(self, "strength", s)
        elif self.strength is not None:
            raise ValueError("strength admis uniquement en video_to_video")
        if self.mode == "complementary":
            if self.insert_at_seconds is None:
                raise ValueError("insert_at_seconds requis en complementary")
            t = _num(self.insert_at_seconds, "insert_at_seconds")
            if t < 0:
                raise ValueError("insert_at_seconds négatif refusé")
            object.__setattr__(self, "insert_at_seconds", t)
        elif self.insert_at_seconds is not None:
            raise ValueError(
                "insert_at_seconds admis uniquement en complementary")

    @property
    def frame_count(self):
        return int(round(self.duration_seconds * self.fps))

    @property
    def aspect_ratio(self):
        return self.width / self.height


@dataclass(frozen=True)
class SourceMedia:
    """Source déclarée, épinglée par sha256 ; aucun média n'est lu."""
    kind: str                      # "image" | "video"
    sha256: str = ""
    width: int = 1920
    height: int = 1080
    duration_seconds: float | None = None   # vidéo uniquement
    rights_attested: bool | None = None
    ai_generated: bool | None = None        # provenance de la source
    provenance_disclosed: bool | None = None

    def __post_init__(self):
        if self.kind not in ("image", "video"):
            raise ValueError("source.kind hors ('image','video')")
        _str(self.sha256, "source.sha256")
        _check_dimensions(self.width, self.height, "source")
        if self.kind == "video":
            if self.duration_seconds is None:
                raise ValueError("source.duration_seconds requis (vidéo)")
            d = _num(self.duration_seconds, "source.duration_seconds")
            if not (0 < d <= MAX_SOURCE_DURATION_SECONDS):
                raise ValueError(f"source.duration_seconds hors "
                                 f"(0,{MAX_SOURCE_DURATION_SECONDS}]")
            object.__setattr__(self, "duration_seconds", d)
        elif self.duration_seconds is not None:
            raise ValueError("source image : duration_seconds interdit")
        for f in ("rights_attested", "ai_generated",
                  "provenance_disclosed"):
            _tri(getattr(self, f), f"source.{f}")


@dataclass(frozen=True)
class RiskDeclaration:
    """Déclarations tri-état ; None = inconnu = refus (fail-closed)."""
    contains_real_person_likeness: bool | None = None
    contains_minor: bool | None = None
    contains_brand_or_logo: bool | None = None
    contains_copyrighted_character: bool | None = None
    contains_personal_data: bool | None = None
    prompt_rights_attested: bool | None = None
    likeness_consent_obtained: bool | None = None

    def __post_init__(self):
        for f in ("contains_real_person_likeness", "contains_minor",
                  "contains_brand_or_logo",
                  "contains_copyrighted_character",
                  "contains_personal_data", "prompt_rights_attested",
                  "likeness_consent_obtained"):
            _tri(getattr(self, f), f"risks.{f}")


@dataclass(frozen=True)
class ModelLicence:
    """Licence + capacités déclarées du modèle ; inconnu = refus."""
    model_id: str
    model_version: str = ""
    distribution: str = "local"
    licence_id: str = ""
    verified: bool = False
    source_url: str = ""
    verified_on: date | None = None
    weights_sha256: str = ""       # requis hors cloud
    supported_modes: tuple = ()    # () = aucun déclaré = refus
    max_duration_seconds: float = 0.0
    max_width: int = 0
    max_height: int = 0
    commercial_video_use: str = "unknown"
    attribution_required: bool | None = None
    attribution_text: str = ""
    restrictions: tuple = ()
    restrictions_acknowledged: bool = False
    cloud_consent: bool = False
    estimated_cost_units: int = 0
    cost_cap_units: int = 0

    def __post_init__(self):
        if not _ID_RE.match(_str(self.model_id, "model_id")):
            raise ValueError("model_id: identifiant [a-z0-9._-] 2-64 requis")
        _str(self.model_version, "model_version")
        if self.distribution not in DISTRIBUTIONS:
            raise ValueError(f"distribution hors {DISTRIBUTIONS}")
        _str(self.licence_id, "licence_id")
        _bool(self.verified, "verified")
        _str(self.source_url, "source_url")
        if self.verified_on is not None and not isinstance(
                self.verified_on, date):
            raise TypeError("verified_on: date ou None attendu")
        _str(self.weights_sha256, "weights_sha256")
        if not isinstance(self.supported_modes, tuple) or any(
                m not in MODES for m in self.supported_modes):
            raise ValueError(f"supported_modes: tuple dans {MODES}")
        object.__setattr__(self, "supported_modes",
                           tuple(sorted(set(self.supported_modes))))
        d = _num(self.max_duration_seconds, "max_duration_seconds")
        if not (0 <= d <= MAX_DURATION_SECONDS):
            raise ValueError(f"max_duration_seconds hors "
                             f"[0,{MAX_DURATION_SECONDS}]")
        object.__setattr__(self, "max_duration_seconds", d)
        for name, cap in (("max_width", MAX_WIDTH),
                          ("max_height", MAX_HEIGHT)):
            if not (0 <= _int(getattr(self, name), name) <= cap):
                raise ValueError(f"{name} hors [0,{cap}]")
        if self.commercial_video_use not in COMMERCIAL_VALUES:
            raise ValueError(f"commercial_video_use hors {COMMERCIAL_VALUES}")
        _tri(self.attribution_required, "attribution_required")
        object.__setattr__(self, "attribution_text", _clean_text(
            self.attribution_text, "attribution_text",
            MAX_ATTRIBUTION_CHARS))
        if not isinstance(self.restrictions, tuple) or any(
                not isinstance(r, str) or not r.strip()
                for r in self.restrictions):
            raise TypeError("restrictions: tuple de chaînes non vides")
        object.__setattr__(self, "restrictions",
                           tuple(sorted({r.strip()
                                         for r in self.restrictions})))
        _bool(self.restrictions_acknowledged, "restrictions_acknowledged")
        _bool(self.cloud_consent, "cloud_consent")
        for name in ("estimated_cost_units", "cost_cap_units"):
            if not (0 <= _int(getattr(self, name), name) <= MAX_COST_UNITS):
                raise ValueError(f"{name} hors [0,{MAX_COST_UNITS}]")


@dataclass(frozen=True)
class Disclosure:
    """Divulgation IA obligatoire, non désactivable par construction."""
    label_text: str = ""
    placement: str = "both"
    shown_whole_clip: bool = False
    metadata_flag: bool = False
    platform_disclosure: bool = False
    attribution_will_be_shown: bool = False

    def __post_init__(self):
        object.__setattr__(self, "label_text", _clean_text(
            self.label_text, "disclosure.label_text", MAX_DISCLOSURE_CHARS))
        if self.placement not in DISCLOSURE_PLACEMENTS:
            raise ValueError(f"placement hors {DISCLOSURE_PLACEMENTS}")
        for f in ("shown_whole_clip", "metadata_flag",
                  "platform_disclosure", "attribution_will_be_shown"):
            _bool(getattr(self, f), f"disclosure.{f}")


@dataclass(frozen=True)
class PreviewReceipt:
    """Aperçu humain (storyboard) lié à l'empreinte exacte."""
    request_fingerprint: str
    reviewer: str
    storyboard_frames: int
    prompt_reviewed: bool = False
    source_reviewed: bool = False
    licence_reviewed: bool = False
    disclosure_reviewed: bool = False
    confirmed: bool = False

    def __post_init__(self):
        _str(self.request_fingerprint, "preview.request_fingerprint")
        object.__setattr__(self, "reviewer", _clean_text(
            self.reviewer, "preview.reviewer", MAX_REVIEWER_CHARS, 1))
        if not (0 <= _int(self.storyboard_frames,
                          "preview.storyboard_frames") <= 10_000):
            raise ValueError("preview.storyboard_frames hors [0,10000]")
        for f in ("prompt_reviewed", "source_reviewed", "licence_reviewed",
                  "disclosure_reviewed", "confirmed"):
            _bool(getattr(self, f), f"preview.{f}")


@dataclass(frozen=True)
class VideoGenerateRequest:
    spec: GenerationSpec
    source: SourceMedia | None = None
    risks: RiskDeclaration = field(default_factory=RiskDeclaration)
    model: ModelLicence | None = None
    disclosure: Disclosure = field(default_factory=Disclosure)
    preview: PreviewReceipt | None = None
    monetized_intent: bool = True   # défaut : vidéos monétisables (YourCut)

    def __post_init__(self):
        for name, typ in (("spec", GenerationSpec),
                          ("risks", RiskDeclaration),
                          ("disclosure", Disclosure)):
            if not isinstance(getattr(self, name), typ):
                raise TypeError(f"{name}: {typ.__name__} attendu")
        if self.source is not None and not isinstance(
                self.source, SourceMedia):
            raise TypeError("source: SourceMedia ou None attendu")
        if self.model is not None and not isinstance(
                self.model, ModelLicence):
            raise TypeError("model: ModelLicence ou None attendu")
        if self.preview is not None and not isinstance(
                self.preview, PreviewReceipt):
            raise TypeError("preview: PreviewReceipt ou None attendu")
        _bool(self.monetized_intent, "monetized_intent")


@dataclass(frozen=True)
class Finding:
    code: str
    detail: str


@dataclass(frozen=True)
class Decision:
    allowed: bool
    refusals: tuple
    fingerprint: str
    media_generated: bool = False   # toujours False : aucune génération


def _canonical(req: VideoGenerateRequest) -> dict:
    """Forme canonique SANS l'aperçu (l'aperçu se lie à cette empreinte)."""
    s, src, m = req.spec, req.source, req.model
    return {
        "spec": {"mode": s.mode, "prompt": s.prompt,
                 "negative_prompt": s.negative_prompt,
                 "duration_seconds": s.duration_seconds,
                 "width": s.width, "height": s.height, "fps": s.fps,
                 "variants": s.variants, "seed": s.seed,
                 "strength": s.strength,
                 "insert_at_seconds": s.insert_at_seconds},
        "source": None if src is None else {
            "kind": src.kind, "sha256": src.sha256, "width": src.width,
            "height": src.height,
            "duration_seconds": src.duration_seconds,
            "rights_attested": src.rights_attested,
            "ai_generated": src.ai_generated,
            "provenance_disclosed": src.provenance_disclosed},
        "risks": {f: getattr(req.risks, f) for f in (
            "contains_real_person_likeness", "contains_minor",
            "contains_brand_or_logo", "contains_copyrighted_character",
            "contains_personal_data", "prompt_rights_attested",
            "likeness_consent_obtained")},
        "model": None if m is None else {
            "model_id": m.model_id, "model_version": m.model_version,
            "distribution": m.distribution, "licence_id": m.licence_id,
            "verified": m.verified, "source_url": m.source_url,
            "verified_on": (m.verified_on.isoformat()
                            if m.verified_on else None),
            "weights_sha256": m.weights_sha256,
            "supported_modes": list(m.supported_modes),
            "max_duration_seconds": m.max_duration_seconds,
            "max_width": m.max_width, "max_height": m.max_height,
            "commercial_video_use": m.commercial_video_use,
            "attribution_required": m.attribution_required,
            "attribution_text": m.attribution_text,
            "restrictions": list(m.restrictions),
            "restrictions_acknowledged": m.restrictions_acknowledged,
            "cloud_consent": m.cloud_consent,
            "estimated_cost_units": m.estimated_cost_units,
            "cost_cap_units": m.cost_cap_units},
        "disclosure": {
            "label_text": req.disclosure.label_text,
            "placement": req.disclosure.placement,
            "shown_whole_clip": req.disclosure.shown_whole_clip,
            "metadata_flag": req.disclosure.metadata_flag,
            "platform_disclosure": req.disclosure.platform_disclosure,
            "attribution_will_be_shown":
                req.disclosure.attribution_will_be_shown},
        "monetized_intent": req.monetized_intent,
    }


def request_fingerprint(req: VideoGenerateRequest) -> str:
    blob = json.dumps(_canonical(req), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def make_preview_receipt(req, reviewer, storyboard_frames,
                         prompt_reviewed=True, source_reviewed=True,
                         licence_reviewed=True, disclosure_reviewed=True,
                         confirmed=True):
    """Reçu d'aperçu lié à l'empreinte exacte de ``req`` (sans aperçu)."""
    return PreviewReceipt(
        request_fingerprint=request_fingerprint(req), reviewer=reviewer,
        storyboard_frames=storyboard_frames,
        prompt_reviewed=prompt_reviewed, source_reviewed=source_reviewed,
        licence_reviewed=licence_reviewed,
        disclosure_reviewed=disclosure_reviewed, confirmed=confirmed)


def evaluate(req: VideoGenerateRequest,
             today: date | None = None) -> Decision:
    """Refus fail-closed : toutes les raisons collectées, triées."""
    if not isinstance(req, VideoGenerateRequest):
        raise TypeError("req: VideoGenerateRequest attendu")
    today = today or date.today()
    if not isinstance(today, date):
        raise TypeError("today: date attendue")
    refusals = []

    def refuse(code, detail):
        refusals.append(Finding(code, detail))

    spec, src = req.spec, req.source

    # --- Source selon le mode ---
    expected_kind = SOURCE_KIND_BY_MODE[spec.mode]
    if expected_kind is None:
        if src is not None:
            refuse("SOURCE_FORBIDDEN",
                   "text_to_video n'admet aucune source déclarée")
    elif src is None:
        refuse("SOURCE_MISSING", f"{spec.mode} exige une source "
                                 f"{expected_kind} épinglée")
    else:
        if src.kind != expected_kind:
            refuse("SOURCE_KIND_MISMATCH",
                   f"{spec.mode} exige {expected_kind}, reçu {src.kind}")
        if not _SHA256_RE.match(src.sha256) or set(src.sha256) == {"0"}:
            refuse("SOURCE_HASH_NOT_PINNED",
                   "sha256 source absent/mal formé/nul")
        if src.rights_attested is not True:
            refuse("SOURCE_RIGHTS_NOT_ATTESTED",
                   "droits sur la source non attestés (inconnu = refus)")
        if src.ai_generated is None:
            refuse("SOURCE_PROVENANCE_UNKNOWN",
                   "source générée par IA ? inconnu = refus")
        elif src.ai_generated and src.provenance_disclosed is not True:
            refuse("SOURCE_PROVENANCE_NOT_DISCLOSED",
                   "source IA sans provenance divulguée")
        # Recadrage silencieux interdit : ratio source ≈ ratio sortie.
        src_ratio = src.width / src.height
        if abs(src_ratio - spec.aspect_ratio) / spec.aspect_ratio \
                > ASPECT_TOLERANCE:
            refuse("SOURCE_ASPECT_MISMATCH",
                   f"ratio source {src_ratio:.3f} vs sortie "
                   f"{spec.aspect_ratio:.3f} (>2 % : recadrage refusé)")
        if spec.mode == "extend" and src.duration_seconds is not None \
                and src.duration_seconds + spec.duration_seconds \
                > MAX_TOTAL_DURATION_SECONDS:
            refuse("EXTEND_TOTAL_TOO_LONG",
                   f"source+extension > {MAX_TOTAL_DURATION_SECONDS}s")
        if spec.mode == "complementary" \
                and src.duration_seconds is not None \
                and spec.insert_at_seconds > src.duration_seconds:
            refuse("INSERT_BEYOND_SOURCE",
                   "point d'insertion après la fin de la source")

    # --- Risques déclarés ---
    r = req.risks
    if r.prompt_rights_attested is not True:
        refuse("PROMPT_RIGHTS_NOT_ATTESTED",
               "droits sur le prompt non attestés (inconnu = refus)")
    for attr, code, label in (
            ("contains_minor", "MINOR_DECLARED", "mineur"),
            ("contains_brand_or_logo", "BRAND_DECLARED", "marque/logo"),
            ("contains_copyrighted_character",
             "COPYRIGHTED_CHARACTER_DECLARED", "personnage protégé"),
            ("contains_personal_data", "PERSONAL_DATA_DECLARED",
             "données personnelles")):
        v = getattr(r, attr)
        if v is None:
            refuse("RISK_UNKNOWN", f"{label}: déclaration manquante")
        elif v:
            refuse(code, f"{label} déclaré : génération refusée par contrat")
    if r.contains_real_person_likeness is None:
        refuse("RISK_UNKNOWN", "ressemblance personne réelle: non déclarée")
    elif r.contains_real_person_likeness \
            and r.likeness_consent_obtained is not True:
        refuse("LIKENESS_WITHOUT_CONSENT",
               "personne réelle sans consentement prouvé déclaré")

    # --- Licence + capacités du modèle ---
    m = req.model
    if m is None:
        refuse("MODEL_MISSING", "aucun modèle déclaré")
    else:
        if not _PINNED_VERSION_RE.match(m.model_version):
            refuse("MODEL_VERSION_NOT_PINNED",
                   f"version {m.model_version!r} non épinglée")
        if not m.licence_id.strip():
            refuse("LICENCE_UNKNOWN", "licence modèle inconnue")
        if m.verified is not True:
            refuse("LICENCE_NOT_VERIFIED", "licence non vérifiée")
        parsed = urlparse(m.source_url)
        if (parsed.scheme != "https" or not parsed.netloc
                or parsed.username or parsed.password):
            refuse("LICENCE_SOURCE_INVALID",
                   "source licence: https sans identifiants requis")
        if m.verified_on is None:
            refuse("LICENCE_VERIFIED_ON_MISSING",
                   "date de vérification absente")
        elif m.verified_on > today:
            refuse("LICENCE_VERIFIED_ON_FUTURE",
                   "date de vérification future")
        if m.distribution != "cloud_byok" and (
                not _SHA256_RE.match(m.weights_sha256)
                or set(m.weights_sha256) == {"0"}):
            refuse("WEIGHTS_HASH_NOT_PINNED",
                   "sha256 des poids absent/mal formé/nul (hors cloud)")
        if spec.mode not in m.supported_modes:
            refuse("MODEL_MODE_UNSUPPORTED",
                   f"mode {spec.mode} non déclaré supporté par le modèle")
        if spec.duration_seconds > m.max_duration_seconds:
            refuse("MODEL_DURATION_EXCEEDED",
                   f"durée {spec.duration_seconds}s > capacité déclarée "
                   f"{m.max_duration_seconds}s")
        if spec.width > m.max_width or spec.height > m.max_height:
            refuse("MODEL_DIMENSIONS_EXCEEDED",
                   f"{spec.width}x{spec.height} > capacité déclarée "
                   f"{m.max_width}x{m.max_height}")
        tokens = set(re.split(r"[^A-Z0-9]+", m.licence_id.upper())) - {""}
        if req.monetized_intent:
            if m.commercial_video_use != "allowed":
                refuse("COMMERCIAL_USE_NOT_ALLOWED",
                       "usage vidéo monétisé non explicitement autorisé")
            if "NC" in tokens or "NONCOMMERCIAL" in tokens:
                refuse("NONCOMMERCIAL_LICENCE",
                       "licence NonCommercial incompatible monétisé, "
                       "même si déclarée allowed (incohérence)")
        if "ND" in tokens or "SA" in tokens:
            refuse("LICENCE_REVIEW_REQUIRED",
                   "CC ND/SA : en attente de revue (pas un avis juridique)")
        if m.attribution_required is None:
            refuse("ATTRIBUTION_UNKNOWN", "attribution requise ? inconnu")
        elif m.attribution_required:
            if not m.attribution_text:
                refuse("ATTRIBUTION_TEXT_MISSING",
                       "texte d'attribution absent")
            if not req.disclosure.attribution_will_be_shown:
                refuse("ATTRIBUTION_NOT_SHOWN",
                       "attribution requise mais non affichée")
        elif "BY" in tokens:
            refuse("ATTRIBUTION_INCONSISTENT",
                   "licence BY avec attribution_required=False")
        if m.restrictions and not m.restrictions_acknowledged:
            refuse("RESTRICTIONS_NOT_ACKNOWLEDGED",
                   "restrictions modèle non accusées")
        if m.distribution == "cloud_byok" and not m.cloud_consent:
            refuse("CLOUD_CONSENT_MISSING",
                   "cloud BYOK sans consentement explicite "
                   "(prompt/source envoyés)")
        if m.cost_cap_units <= 0:
            refuse("COST_CAP_MISSING", "plafond de coût absent (0 = refus)")
        elif m.estimated_cost_units > m.cost_cap_units:
            refuse("COST_CAP_EXCEEDED",
                   f"coût estimé {m.estimated_cost_units} > plafond "
                   f"{m.cost_cap_units}")

    # --- Divulgation IA (même non monétisé) ---
    d = req.disclosure
    if len(d.label_text) < MIN_DISCLOSURE_CHARS:
        refuse("DISCLOSURE_LABEL_MISSING",
               f"libellé IA absent/trop court (<{MIN_DISCLOSURE_CHARS})")
    else:
        low = d.label_text.lower()
        if not any(t in low for t in ("ia", "ai", "généré", "genere",
                                      "synthétique", "synthetique",
                                      "artificiel")):
            refuse("DISCLOSURE_LABEL_UNCLEAR",
                   "libellé ne mentionne pas l'IA/génération")
        if any(t in low for t in _FAKE_REAL_TERMS):
            refuse("DISCLOSURE_MISLEADING",
                   "libellé prétend un contenu réel/sans IA")
    if not d.shown_whole_clip:
        refuse("DISCLOSURE_NOT_WHOLE_CLIP",
               "divulgation non affichée pendant tout le clip")
    if not d.metadata_flag:
        refuse("DISCLOSURE_METADATA_MISSING",
               "marquage métadonnées IA absent")
    if not d.platform_disclosure:
        refuse("DISCLOSURE_PLATFORM_MISSING",
               "divulgation plateforme (contenu IA) non prévue")

    # --- Aperçu humain lié à l'empreinte ---
    fp = request_fingerprint(req)
    p = req.preview
    if p is None:
        refuse("PREVIEW_MISSING", "aucun aperçu humain")
    else:
        if p.request_fingerprint != fp:
            refuse("PREVIEW_STALE",
                   "aperçu lié à une autre demande (modifiée après aperçu)")
        needed = max(1, math.ceil(spec.duration_seconds))
        if p.storyboard_frames < needed:
            refuse("PREVIEW_TOO_SPARSE",
                   f"storyboard {p.storyboard_frames} < {needed} frames")
        checks = [("prompt_reviewed", "PREVIEW_PROMPT_NOT_REVIEWED"),
                  ("licence_reviewed", "PREVIEW_LICENCE_NOT_REVIEWED"),
                  ("disclosure_reviewed",
                   "PREVIEW_DISCLOSURE_NOT_REVIEWED"),
                  ("confirmed", "PREVIEW_NOT_CONFIRMED")]
        if expected_kind is not None:
            checks.append(("source_reviewed",
                           "PREVIEW_SOURCE_NOT_REVIEWED"))
        for attr, code in checks:
            if getattr(p, attr) is not True:
                refuse(code, f"aperçu: {attr} non confirmé")

    refusals.sort(key=lambda f: (f.code, f.detail))
    return Decision(allowed=not refusals, refusals=tuple(refusals),
                    fingerprint=fp, media_generated=False)


def placeholder_manifest(req: VideoGenerateRequest,
                         today: date | None = None) -> dict:
    """Manifeste placeholder si et seulement si le contrat est complet.

    Aucun média, aucune URL de génération, aucun secret. Lève
    ``ValueError`` avec les codes de refus sinon (fail-closed).
    """
    decision = evaluate(req, today=today)
    if not decision.allowed:
        codes = ", ".join(sorted({f.code for f in decision.refusals}))
        raise ValueError(f"contrat refusé, aucun manifeste : {codes}")
    s = req.spec
    return {
        "status": "SIMULATED_NO_MEDIA",
        "media_generated": False,
        "fingerprint": decision.fingerprint,
        "mode": s.mode, "prompt": s.prompt,
        "duration_seconds": s.duration_seconds,
        "frame_count": s.frame_count,
        "width": s.width, "height": s.height, "fps": s.fps,
        "variants": s.variants, "seed": s.seed,
        "strength": s.strength, "insert_at_seconds": s.insert_at_seconds,
        "source_sha256": req.source.sha256 if req.source else None,
        "model_id": req.model.model_id,
        "model_version": req.model.model_version,
        "licence_id": req.model.licence_id,
        "attribution_text": req.model.attribution_text or None,
        "disclosure_label": req.disclosure.label_text,
        "disclosure_placement": req.disclosure.placement,
    }


def _strict_keys(data, allowed, where):
    if not isinstance(data, dict):
        raise TypeError(f"{where}: objet attendu")
    for k in data:
        if not isinstance(k, str):
            raise TypeError(f"{where}: clés chaînes requises")
        if k.lower() in FORBIDDEN_KEYS:
            raise ValueError(f"{where}: clé secrète interdite {k!r}")
        if k not in allowed:
            raise ValueError(f"{where}: clé inconnue {k!r} (fail-closed)")


def request_from_dict(data) -> VideoGenerateRequest:
    """Construction stricte ; clé inconnue/secrète = erreur.

    L'aperçu ne se transporte jamais en dict : il se refait sur place,
    lié à l'empreinte, pour éviter un reçu rejoué d'une autre demande.
    """
    _strict_keys(data, {"spec", "source", "risks", "model", "disclosure",
                        "monetized_intent"}, "request")
    if "spec" not in data:
        raise ValueError("request: spec requis")
    _strict_keys(data["spec"],
                 {"mode", "prompt", "negative_prompt", "duration_seconds",
                  "width", "height", "fps", "variants", "seed", "strength",
                  "insert_at_seconds"}, "spec")
    source = data.get("source")
    source_obj = None
    if source is not None:
        _strict_keys(source,
                     {"kind", "sha256", "width", "height",
                      "duration_seconds", "rights_attested",
                      "ai_generated", "provenance_disclosed"}, "source")
        source_obj = SourceMedia(**source)
    risks = data.get("risks", {})
    _strict_keys(risks, {"contains_real_person_likeness", "contains_minor",
                         "contains_brand_or_logo",
                         "contains_copyrighted_character",
                         "contains_personal_data", "prompt_rights_attested",
                         "likeness_consent_obtained"}, "risks")
    model = data.get("model")
    model_obj = None
    if model is not None:
        _strict_keys(model,
                     {"model_id", "model_version", "distribution",
                      "licence_id", "verified", "source_url", "verified_on",
                      "weights_sha256", "supported_modes",
                      "max_duration_seconds", "max_width", "max_height",
                      "commercial_video_use", "attribution_required",
                      "attribution_text", "restrictions",
                      "restrictions_acknowledged", "cloud_consent",
                      "estimated_cost_units", "cost_cap_units"}, "model")
        model = dict(model)
        if isinstance(model.get("verified_on"), str):
            model["verified_on"] = date.fromisoformat(model["verified_on"])
        for key in ("restrictions", "supported_modes"):
            if isinstance(model.get(key), list):
                model[key] = tuple(model[key])
        model_obj = ModelLicence(**model)
    disclosure = data.get("disclosure", {})
    _strict_keys(disclosure,
                 {"label_text", "placement", "shown_whole_clip",
                  "metadata_flag", "platform_disclosure",
                  "attribution_will_be_shown"}, "disclosure")
    return VideoGenerateRequest(
        spec=GenerationSpec(**data["spec"]), source=source_obj,
        risks=RiskDeclaration(**risks), model=model_obj,
        disclosure=Disclosure(**disclosure),
        monetized_intent=data.get("monetized_intent", True))
