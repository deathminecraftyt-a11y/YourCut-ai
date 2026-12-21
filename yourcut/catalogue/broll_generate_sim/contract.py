"""Contrat pur « génération B-roll IA » (prototype simulé, fail-closed).

Logique pure, aucun câblage produit, aucun MCP, AUCUNE génération
réelle : ce module n'appelle aucun modèle, aucun réseau, ne lit ni
n'écrit aucun média. Il valide uniquement une demande *déclarée*
(prompt borné, licence modèle épinglée, divulgation IA obligatoire,
aperçu humain lié à l'empreinte) et refuse par défaut dès qu'une
garantie déclarée manque. ``allowed=True`` signifie seulement
« contrat complet pour un futur moteur » ; le seul artefact produit
est un manifeste placeholder ``SIMULATED_NO_MEDIA``.

Frontière erreurs/refus (convention des prototypes voisins) :
modèle structurellement invalide (types, booléen comme nombre, NaN,
bornes dépassées, clés secrètes/inconnues, caractères de contrôle ou
bidi) -> ``ValueError``/``TypeError``. Modèle valide mais non sûr ->
``Decision(allowed=False, refusals=...)``, toutes raisons collectées,
jamais d'autorisation partielle.

Limite assumée : la sémantique du prompt n'est pas analysée (aucun
classifieur). Les risques (personne réelle, mineur, marque, personnage
protégé, données personnelles) reposent sur des déclarations explicites
tri-état (``None`` = inconnu = refus) et l'aperçu humain.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse

# --- Bornes du contrat (constantes, pas de réglage silencieux) ---
MIN_PROMPT_CHARS = 10
MAX_PROMPT_CHARS = 1000
MAX_NEGATIVE_PROMPT_CHARS = 500
MIN_DURATION_SECONDS = 1.0
MAX_DURATION_SECONDS = 15.0
MAX_VARIANTS = 4
MAX_SEED = 2**31 - 1
MIN_DISCLOSURE_CHARS = 8
MAX_DISCLOSURE_CHARS = 120
MAX_ATTRIBUTION_CHARS = 300
MAX_REVIEWER_CHARS = 80
MAX_COST_UNITS = 10_000  # plafond dur, unités abstraites déclarées

ASPECT_RATIOS = ("16:9", "9:16", "1:1", "4:5")
RESOLUTIONS = ("720p", "1080p")
FPS_VALUES = (24, 25, 30)
DISTRIBUTIONS = ("local", "separate_process", "cloud_byok")
COMMERCIAL_VALUES = ("allowed", "forbidden", "unknown")
DISCLOSURE_PLACEMENTS = ("burned_in", "overlay_metadata", "both")
# Résolution minimale cohérente par ratio (largeur, hauteur) déclarée.
RESOLUTION_DIMS = {
    ("16:9", "720p"): (1280, 720), ("16:9", "1080p"): (1920, 1080),
    ("9:16", "720p"): (720, 1280), ("9:16", "1080p"): (1080, 1920),
    ("1:1", "720p"): (720, 720), ("1:1", "1080p"): (1080, 1080),
    ("4:5", "720p"): (720, 900), ("4:5", "1080p"): (1080, 1350),
}

FORBIDDEN_KEYS = frozenset({
    "api_key", "apikey", "token", "secret", "password", "credential",
    "credentials", "authorization", "cookie", "private_key",
})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_PINNED_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
# Termes qui rendent une divulgation trompeuse si elle prétend le contraire.
_FAKE_REAL_TERMS = ("filmée en vrai", "filme en vrai", "100% réel",
                    "100 % réel", "sans ia", "no ai", "real footage")


def _str(value, name):
    if not isinstance(value, str):
        raise TypeError(f"{name}: chaîne attendue, reçu {type(value).__name__}")
    return value


def _bool(value, name):
    if not isinstance(value, bool):
        raise TypeError(f"{name}: booléen attendu, reçu {type(value).__name__}")
    return value


def _tri(value, name):
    """Tri-état : True / False / None (inconnu). 1 et 'yes' refusés."""
    if value is not None and not isinstance(value, bool):
        raise TypeError(f"{name}: booléen ou None attendu")
    return value


def _int(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name}: entier attendu, reçu {type(value).__name__}")
    return value


def _num(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name}: nombre attendu, reçu {type(value).__name__}")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(f"{name}: valeur non finie refusée")
    return value


def _clean_text(value, name, max_chars, min_chars=0):
    value = _str(value, name)
    for ch in value:
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cf") and ch not in ("\n",):
            raise ValueError(f"{name}: caractère de contrôle/format refusé "
                             f"(U+{ord(ch):04X})")
    value = " ".join(value.split())
    if len(value) < min_chars:
        raise ValueError(f"{name}: au moins {min_chars} caractères requis")
    if len(value) > max_chars:
        raise ValueError(f"{name}: au plus {max_chars} caractères "
                         f"(reçu {len(value)}, jamais tronqué en silence)")
    return value


@dataclass(frozen=True)
class PromptSpec:
    """Prompt borné + paramètres de sortie fermés."""
    prompt: str
    negative_prompt: str = ""
    duration_seconds: float = 5.0
    aspect_ratio: str = "16:9"
    resolution: str = "1080p"
    fps: int = 25
    variants: int = 1
    seed: int | None = None

    def __post_init__(self):
        object.__setattr__(self, "prompt", _clean_text(
            self.prompt, "prompt", MAX_PROMPT_CHARS, MIN_PROMPT_CHARS))
        object.__setattr__(self, "negative_prompt", _clean_text(
            self.negative_prompt, "negative_prompt",
            MAX_NEGATIVE_PROMPT_CHARS))
        d = _num(self.duration_seconds, "duration_seconds")
        if not (MIN_DURATION_SECONDS <= d <= MAX_DURATION_SECONDS):
            raise ValueError(
                f"duration_seconds hors [{MIN_DURATION_SECONDS},"
                f"{MAX_DURATION_SECONDS}]")
        object.__setattr__(self, "duration_seconds", d)
        if self.aspect_ratio not in ASPECT_RATIOS:
            raise ValueError(f"aspect_ratio hors {ASPECT_RATIOS}")
        if self.resolution not in RESOLUTIONS:
            raise ValueError(f"resolution hors {RESOLUTIONS}")
        fps = _int(self.fps, "fps")
        if fps not in FPS_VALUES:
            raise ValueError(f"fps hors {FPS_VALUES}")
        v = _int(self.variants, "variants")
        if not (1 <= v <= MAX_VARIANTS):
            raise ValueError(f"variants hors [1,{MAX_VARIANTS}]")
        if self.seed is not None:
            s = _int(self.seed, "seed")
            if not (0 <= s <= MAX_SEED):
                raise ValueError(f"seed hors [0,{MAX_SEED}]")

    @property
    def frame_count(self):
        return int(round(self.duration_seconds * self.fps))

    @property
    def dimensions(self):
        return RESOLUTION_DIMS[(self.aspect_ratio, self.resolution)]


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
    """Licence modèle épinglée ; tout inconnu par défaut = refus."""
    model_id: str
    model_version: str = ""
    distribution: str = "local"
    licence_id: str = ""
    verified: bool = False
    source_url: str = ""
    verified_on: date | None = None
    weights_sha256: str = ""
    commercial_video_use: str = "unknown"
    attribution_required: bool | None = None
    attribution_text: str = ""
    restrictions: tuple = ()          # () = aucune déclarée ; None interdit
    restrictions_acknowledged: bool = False
    cloud_consent: bool = False       # requis si cloud_byok
    estimated_cost_units: int = 0
    cost_cap_units: int = 0

    def __post_init__(self):
        _str(self.model_id, "model_id")
        if not _ID_RE.match(self.model_id):
            raise ValueError("model_id: identifiant [a-z0-9._-] 2-64 requis")
        _str(self.model_version, "model_version")
        if self.distribution not in DISTRIBUTIONS:
            raise ValueError(f"distribution hors {DISTRIBUTIONS}")
        _str(self.licence_id, "licence_id")
        _bool(self.verified, "verified")
        _str(self.source_url, "source_url")
        if self.verified_on is not None and (
                not isinstance(self.verified_on, date)
                or isinstance(self.verified_on, datetime)):
            raise TypeError("verified_on: date ou None attendu")
        _str(self.weights_sha256, "weights_sha256")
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
                           tuple(sorted({r.strip() for r in self.restrictions})))
        _bool(self.restrictions_acknowledged, "restrictions_acknowledged")
        _bool(self.cloud_consent, "cloud_consent")
        for name in ("estimated_cost_units", "cost_cap_units"):
            v = _int(getattr(self, name), name)
            if not (0 <= v <= MAX_COST_UNITS):
                raise ValueError(f"{name} hors [0,{MAX_COST_UNITS}]")


@dataclass(frozen=True)
class Disclosure:
    """Divulgation IA obligatoire, non désactivable par construction."""
    label_text: str = ""
    placement: str = "both"
    shown_whole_clip: bool = False
    metadata_flag: bool = False       # marquage métadonnées (ex. C2PA-like)
    platform_disclosure: bool = False  # case « contenu IA » plateforme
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
    """Aperçu humain (storyboard/placeholder) lié à l'empreinte exacte."""
    request_fingerprint: str
    reviewer: str
    storyboard_frames: int
    prompt_reviewed: bool = False
    licence_reviewed: bool = False
    disclosure_reviewed: bool = False
    confirmed: bool = False

    def __post_init__(self):
        _str(self.request_fingerprint, "preview.request_fingerprint")
        object.__setattr__(self, "reviewer", _clean_text(
            self.reviewer, "preview.reviewer", MAX_REVIEWER_CHARS, 1))
        n = _int(self.storyboard_frames, "preview.storyboard_frames")
        if not (0 <= n <= 10_000):
            raise ValueError("preview.storyboard_frames hors [0,10000]")
        for f in ("prompt_reviewed", "licence_reviewed",
                  "disclosure_reviewed", "confirmed"):
            _bool(getattr(self, f), f"preview.{f}")


@dataclass(frozen=True)
class BrollRequest:
    prompt: PromptSpec
    risks: RiskDeclaration = field(default_factory=RiskDeclaration)
    model: ModelLicence | None = None
    disclosure: Disclosure = field(default_factory=Disclosure)
    preview: PreviewReceipt | None = None
    monetized_intent: bool = True   # défaut : vidéos monétisables (YourCut)

    def __post_init__(self):
        if not isinstance(self.prompt, PromptSpec):
            raise TypeError("prompt: PromptSpec attendu")
        if not isinstance(self.risks, RiskDeclaration):
            raise TypeError("risks: RiskDeclaration attendu")
        if self.model is not None and not isinstance(self.model, ModelLicence):
            raise TypeError("model: ModelLicence ou None attendu")
        if not isinstance(self.disclosure, Disclosure):
            raise TypeError("disclosure: Disclosure attendu")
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
    # Toujours False : ce prototype ne génère jamais de média.
    media_generated: bool = False


def _canonical(req: BrollRequest) -> dict:
    """Forme canonique SANS l'aperçu (l'aperçu se lie à cette empreinte)."""
    m = req.model
    return {
        "prompt": {
            "prompt": req.prompt.prompt,
            "negative_prompt": req.prompt.negative_prompt,
            "duration_seconds": req.prompt.duration_seconds,
            "aspect_ratio": req.prompt.aspect_ratio,
            "resolution": req.prompt.resolution,
            "fps": req.prompt.fps,
            "variants": req.prompt.variants,
            "seed": req.prompt.seed,
        },
        "risks": {f: getattr(req.risks, f) for f in (
            "contains_real_person_likeness", "contains_minor",
            "contains_brand_or_logo", "contains_copyrighted_character",
            "contains_personal_data", "prompt_rights_attested",
            "likeness_consent_obtained")},
        "model": None if m is None else {
            "model_id": m.model_id, "model_version": m.model_version,
            "distribution": m.distribution, "licence_id": m.licence_id,
            "verified": m.verified, "source_url": m.source_url,
            "verified_on": m.verified_on.isoformat() if m.verified_on else None,
            "weights_sha256": m.weights_sha256,
            "commercial_video_use": m.commercial_video_use,
            "attribution_required": m.attribution_required,
            "attribution_text": m.attribution_text,
            "restrictions": list(m.restrictions),
            "restrictions_acknowledged": m.restrictions_acknowledged,
            "cloud_consent": m.cloud_consent,
            "estimated_cost_units": m.estimated_cost_units,
            "cost_cap_units": m.cost_cap_units,
        },
        "disclosure": {
            "label_text": req.disclosure.label_text,
            "placement": req.disclosure.placement,
            "shown_whole_clip": req.disclosure.shown_whole_clip,
            "metadata_flag": req.disclosure.metadata_flag,
            "platform_disclosure": req.disclosure.platform_disclosure,
            "attribution_will_be_shown":
                req.disclosure.attribution_will_be_shown,
        },
        "monetized_intent": req.monetized_intent,
    }


def request_fingerprint(req: BrollRequest) -> str:
    blob = json.dumps(_canonical(req), sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def make_preview_receipt(req, reviewer, storyboard_frames,
                         prompt_reviewed=True, licence_reviewed=True,
                         disclosure_reviewed=True, confirmed=True):
    """Reçu d'aperçu lié à l'empreinte exacte de ``req`` (sans aperçu)."""
    return PreviewReceipt(
        request_fingerprint=request_fingerprint(req), reviewer=reviewer,
        storyboard_frames=storyboard_frames,
        prompt_reviewed=prompt_reviewed, licence_reviewed=licence_reviewed,
        disclosure_reviewed=disclosure_reviewed, confirmed=confirmed)


def _licence_tokens(licence_id):
    return set(re.split(r"[^A-Z0-9]+", licence_id.upper())) - {""}


def evaluate(req: BrollRequest, today: date | None = None) -> Decision:
    """Refus fail-closed : toutes les raisons collectées, triées."""
    if not isinstance(req, BrollRequest):
        raise TypeError("req: BrollRequest attendu")
    today = today or date.today()
    if not isinstance(today, date) or isinstance(today, datetime):
        raise TypeError("today: date attendue")
    refusals = []

    def refuse(code, detail):
        refusals.append(Finding(code, detail))

    # --- Prompt : pas d'URL/contact, seed requis (reproductibilité) ---
    if re.search(r"https?://|www\.|[\w.+-]+@[\w-]+\.[\w.-]+",
                 req.prompt.prompt + " " + req.prompt.negative_prompt):
        refuse("PROMPT_CONTAINS_URL_OR_CONTACT",
               "URL/adresse dans le prompt refusée (fuite/SSRF futur moteur)")
    if req.prompt.seed is None:
        refuse("SEED_MISSING",
               "seed absent : génération non reproductible, aperçu non lié")

    # --- Risques déclarés (inconnu = refus) ---
    r = req.risks
    if r.prompt_rights_attested is not True:
        refuse("PROMPT_RIGHTS_NOT_ATTESTED",
               "droits sur le prompt non attestés (inconnu = refus)")
    for attr, code, label in (
            ("contains_minor", "MINOR_DECLARED", "mineur"),
            ("contains_brand_or_logo", "BRAND_DECLARED", "marque/logo"),
            ("contains_copyrighted_character", "COPYRIGHTED_CHARACTER_DECLARED",
             "personnage protégé"),
            ("contains_personal_data", "PERSONAL_DATA_DECLARED",
             "données personnelles")):
        v = getattr(r, attr)
        if v is None:
            refuse("RISK_UNKNOWN", f"{label}: déclaration manquante")
        elif v:
            refuse(code, f"{label} déclaré : génération refusée par contrat")
    if r.contains_real_person_likeness is None:
        refuse("RISK_UNKNOWN", "ressemblance personne réelle: non déclarée")
    elif r.contains_real_person_likeness:
        if r.likeness_consent_obtained is not True:
            refuse("LIKENESS_WITHOUT_CONSENT",
                   "personne réelle sans consentement prouvé déclaré")

    # --- Licence modèle ---
    m = req.model
    if m is None:
        refuse("MODEL_MISSING", "aucun modèle déclaré")
    else:
        if not _PINNED_VERSION_RE.match(m.model_version):
            refuse("MODEL_VERSION_NOT_PINNED",
                   f"version {m.model_version!r} non épinglée "
                   "(latest/*//plage refusés)")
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
            refuse("LICENCE_VERIFIED_ON_MISSING", "date de vérification absente")
        elif m.verified_on > today:
            refuse("LICENCE_VERIFIED_ON_FUTURE",
                   "date de vérification future")
        if not _SHA256_RE.match(m.weights_sha256) or \
                set(m.weights_sha256) == {"0"}:
            refuse("WEIGHTS_HASH_NOT_PINNED",
                   "sha256 des poids absent/mal formé/nul")
        tokens = _licence_tokens(m.licence_id)
        if req.monetized_intent:
            if m.commercial_video_use != "allowed":
                refuse("COMMERCIAL_USE_NOT_ALLOWED",
                       "usage vidéo monétisé non explicitement autorisé")
            if "NC" in tokens or "NONCOMMERCIAL" in tokens or \
                    {"NON", "COMMERCIAL"} <= tokens:
                refuse("NONCOMMERCIAL_LICENCE",
                       "licence NonCommercial incompatible monétisé, "
                       "même si déclarée allowed (incohérence)")
        if tokens & {"GPL", "AGPL", "LGPL"} and \
                m.distribution != "separate_process":
            refuse("COPYLEFT_NOT_SEPARATE_PROCESS",
                   "licence copyleft : processus séparé uniquement")
        if "ND" in tokens or "SA" in tokens:
            refuse("LICENCE_REVIEW_REQUIRED",
                   "CC ND/SA : en attente de revue (pas un avis juridique)")
        if m.attribution_required is None:
            refuse("ATTRIBUTION_UNKNOWN", "attribution requise ? inconnu")
        elif m.attribution_required:
            if not m.attribution_text:
                refuse("ATTRIBUTION_TEXT_MISSING", "texte d'attribution absent")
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
                   "cloud BYOK sans consentement explicite (prompt envoyé)")
        if m.cost_cap_units <= 0:
            refuse("COST_CAP_MISSING", "plafond de coût absent (0 = refus)")
        elif m.estimated_cost_units > m.cost_cap_units:
            refuse("COST_CAP_EXCEEDED",
                   f"coût estimé {m.estimated_cost_units} > plafond "
                   f"{m.cost_cap_units}")

    # --- Divulgation IA (non désactivable) ---
    d = req.disclosure
    label = d.label_text
    if len(label) < MIN_DISCLOSURE_CHARS:
        refuse("DISCLOSURE_LABEL_MISSING",
               f"libellé IA absent/trop court (<{MIN_DISCLOSURE_CHARS})")
    else:
        low = label.lower()
        if not re.search(r"\b(ia|ai)\b|génér|gener|synthét|synthet|"
                         r"artificiel", low):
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
                   "aperçu lié à une autre demande (prompt/licence/"
                   "divulgation modifié après aperçu)")
        # Au moins 1 frame storyboard par seconde déclarée, borné.
        needed = max(1, math.ceil(req.prompt.duration_seconds))
        if p.storyboard_frames < needed:
            refuse("PREVIEW_TOO_SPARSE",
                   f"storyboard {p.storyboard_frames} < {needed} frames")
        for attr, code in (("prompt_reviewed", "PREVIEW_PROMPT_NOT_REVIEWED"),
                           ("licence_reviewed", "PREVIEW_LICENCE_NOT_REVIEWED"),
                           ("disclosure_reviewed",
                            "PREVIEW_DISCLOSURE_NOT_REVIEWED"),
                           ("confirmed", "PREVIEW_NOT_CONFIRMED")):
            if getattr(p, attr) is not True:
                refuse(code, f"aperçu: {attr} non confirmé")

    refusals.sort(key=lambda f: (f.code, f.detail))
    return Decision(allowed=not refusals, refusals=tuple(refusals),
                    fingerprint=fp, media_generated=False)


def placeholder_manifest(req: BrollRequest, today: date | None = None) -> dict:
    """Manifeste placeholder si et seulement si le contrat est complet.

    Ne contient aucun média, aucune URL de génération, aucun secret.
    Lève ``ValueError`` avec les codes de refus sinon (fail-closed).
    """
    decision = evaluate(req, today=today)
    if not decision.allowed:
        codes = ", ".join(sorted({f.code for f in decision.refusals}))
        raise ValueError(f"contrat refusé, aucun manifeste : {codes}")
    w, h = req.prompt.dimensions
    return {
        "status": "SIMULATED_NO_MEDIA",
        "media_generated": False,
        "fingerprint": decision.fingerprint,
        "prompt": req.prompt.prompt,
        "duration_seconds": req.prompt.duration_seconds,
        "frame_count": req.prompt.frame_count,
        "width": w, "height": h, "fps": req.prompt.fps,
        "variants": req.prompt.variants, "seed": req.prompt.seed,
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


def request_from_dict(data) -> BrollRequest:
    """Construction stricte depuis dict ; toute clé inconnue/secrète = erreur."""
    _strict_keys(data, {"prompt", "risks", "model", "disclosure",
                        "monetized_intent"}, "request")
    if "prompt" not in data:
        raise ValueError("request: prompt requis")
    _strict_keys(data["prompt"],
                 {"prompt", "negative_prompt", "duration_seconds",
                  "aspect_ratio", "resolution", "fps", "variants", "seed"},
                 "prompt")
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
                      "weights_sha256", "commercial_video_use",
                      "attribution_required", "attribution_text",
                      "restrictions", "restrictions_acknowledged",
                      "cloud_consent", "estimated_cost_units",
                      "cost_cap_units"}, "model")
        model = dict(model)
        if isinstance(model.get("verified_on"), str):
            model["verified_on"] = date.fromisoformat(model["verified_on"])
        if isinstance(model.get("restrictions"), list):
            model["restrictions"] = tuple(model["restrictions"])
        model_obj = ModelLicence(**model)
    disclosure = data.get("disclosure", {})
    _strict_keys(disclosure,
                 {"label_text", "placement", "shown_whole_clip",
                  "metadata_flag", "platform_disclosure",
                  "attribution_will_be_shown"}, "disclosure")
    # L'aperçu ne se transporte jamais en dict : il se refait sur place,
    # lié à l'empreinte, pour éviter un reçu rejoué d'une autre demande.
    return BrollRequest(
        prompt=PromptSpec(**data["prompt"]),
        risks=RiskDeclaration(**risks), model=model_obj,
        disclosure=Disclosure(**disclosure),
        monetized_intent=data.get("monetized_intent", True))
