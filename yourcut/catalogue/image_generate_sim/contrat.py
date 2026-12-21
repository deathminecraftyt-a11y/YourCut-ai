"""Contrat génération d'image IA — prototype pur, fail-closed (simulation).

Zone exclusive ``yourcut/catalogue/image_generate_sim/``. Ligne 600 de la
matrice 1320 (``yourcut.image_generate``, ``materiel_cloud_licence``) :
aucun moteur image n'existe dans YourCut, la décision moteur (BYOK cloud
ou modèle libre GPU en processus séparé) appartient à Nlox. Ce module ne
génère **rien** : aucun modèle, aucun réseau, aucun fichier, aucun MCP
(MCP = dernière étape). Il valide une demande et rend un *plan* (aperçu
borné + divulgation IA + provenance sans prompt brut) ou un refus codé.

Règles structurantes :

- **Registre fermé, vide par défaut.** Aucun modèle réel n'est affirmé
  licencié : ``default_registry()`` est vide, donc tout est refusé
  (``unknown_model``) tant qu'une entrée vérifiée n'est pas ajoutée par
  un processus humain (source officielle datée). Les entrées vérifiées
  n'existent que dans les tests, étiquetées ``sim-*`` / ``example.invalid``.
- **Licence modèle vérifiée exigée** : identifiant ASCII, source HTTPS
  sans identifiants, date de vérification non future, usage commercial
  et attribution tranchés (aucun inconnu). Licence NC + usage commercial
  = refus même si le drapeau dit le contraire. ``CC-BY-*`` sans
  attribution = incohérence refusée. ``ND``/``SA`` = refus « en attente
  de revue » (politique fail-closed, pas un avis juridique).
- **Modèle épinglé** : version exacte (jamais ``latest``/``main``/``*``/
  plage/``1.x``) + SHA-256 (64 hex minuscules, pas que des zéros), et la
  demande doit présenter exactement ce couple. Jamais de repli silencieux.
- **Distribution** : ``local_separate`` ou ``cloud_byok`` uniquement
  (poids jamais embarqués dans ce prototype) ; cloud sans consentement
  explicite = refus.
- **Prompt borné, donnée jamais instruction** : champs stricts (tout
  champ inconnu — chemin, commande, secret, image d'entrée — refusé),
  longueur bornée en caractères et octets UTF-8, contrôles/bidi/
  zero-width refusés, gabarits (``{{``, ``${``, ``$(``, backtick)
  refusés pour qu'aucun moteur ne les interprète. Le *contenu* du
  prompt n'est pas censuré ici (modération = décision produit séparée,
  non inventée par ce prototype).
- **Dimensions bornées** : entiers stricts (booléen/flottant/chaîne
  refusés), multiples de 8, [256, 2048] par côté, ratio [1:4, 4:1],
  pixels totaux plafonnés par image et par lot, et jamais au-delà des
  maxima déclarés du modèle. ``count`` ∈ [1, 4], ``seed`` optionnelle
  bornée (ne garantit aucune reproductibilité inter-moteurs).
- **Divulgation IA obligatoire** (``ai_disclosure: true`` exactement) :
  le plan porte le libellé à afficher et les métadonnées de provenance
  à embarquer. Sans elle, refus — pas d'image « silencieuse ».
- **Aperçu honnête** : orientation, ratio réduit, mégapixels, taille
  estimée en *intervalle* heuristique par format (jamais un chiffre
  sec), avertissements explicites. ``generation_performed: False``,
  ``asset_id: None`` : un plan n'est pas une image.
- Erreurs ``ImageGenerateRefused.code`` stables, **sans écho** de la
  valeur fautive ; provenance sans prompt brut (empreinte SHA-256 à
  domaine séparé seulement).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from fractions import Fraction
from typing import Mapping, Optional, Sequence
from urllib.parse import urlparse

SCHEMA = "yourcut.image-generate-sim/1"

MAX_PROMPT_CHARS = 2_000
MAX_PROMPT_BYTES = 6_000
MAX_NEGATIVE_CHARS = 1_000
MAX_NEGATIVE_BYTES = 3_000
MIN_SIDE, MAX_SIDE = 256, 2_048
SIDE_MULTIPLE = 8
MAX_PIXELS_PER_IMAGE = 4_194_304          # 2048 x 2048
MAX_COUNT = 4
MAX_PIXELS_TOTAL = 8_388_608              # lot complet
SEED_MAX = 2**31 - 1
FORMATS = ("png", "jpeg", "webp")
DISTRIBUTIONS = ("local_separate", "cloud_byok")
COMMERCIAL_VALUES = ("allowed", "forbidden", "unknown")
DISCLOSURE_LABEL_FR = "Image générée par IA"

# Heuristique d'aperçu (octets/pixel), volontairement large : un intervalle,
# pas une promesse. Le poids réel dépend du contenu et de l'encodeur.
_BYTES_PER_PIXEL = {"png": (0.5, 3.0), "jpeg": (0.1, 0.8), "webp": (0.08, 0.6)}

_FIELDS = {
    "schema", "model_id", "model_version", "model_sha256", "prompt",
    "negative_prompt", "width", "height", "count", "seed",
    "output_format", "commercial_use", "ai_disclosure",
    "attribution_will_be_shown", "cloud_consent",
}
_REQUIRED = _FIELDS - {"negative_prompt", "seed", "cloud_consent"}

_MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_LICENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+\-]{1,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_FLOATING_VERSION_RE = re.compile(
    r"(?i)^(latest|main|master|head|stable|current|dev|\*|x)$"
    r"|[*<>=~^! ]|\.x($|\.)|(^|\.)x($|\.)"
)
_TEMPLATE_MARKERS = ("{{", "${", "$(", "`")


class ImageGenerateRefused(Exception):
    """Refus codé, sans écho de la valeur fautive."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ModelEntry:
    """Entrée registre. Tout inconnu par défaut = refus."""

    model_id: str = ""
    licence_id: str = ""
    licence_verified: bool = False
    licence_source_url: str = ""
    verified_on: Optional[date] = None
    commercial_use: str = "unknown"        # allowed|forbidden|unknown
    attribution_required: Optional[bool] = None
    attribution_text: str = ""
    version: str = ""
    sha256: str = ""
    distribution: str = ""                 # local_separate|cloud_byok
    max_width: int = 0
    max_height: int = 0
    max_pixels: int = 0


def default_registry() -> tuple[ModelEntry, ...]:
    """Vide : aucun moteur image choisi/vérifié (décision Nlox en attente)."""
    return ()


def _refuse(code: str):
    raise ImageGenerateRefused(code)


def _is_strict_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _check_text(value, max_chars, max_bytes, code_prefix) -> str:
    if not isinstance(value, str):
        _refuse(f"{code_prefix}_not_text")
    if not value.strip():
        _refuse(f"{code_prefix}_empty")
    try:
        n_bytes = len(value.encode("utf-8"))
    except UnicodeEncodeError:
        _refuse(f"{code_prefix}_control_chars")
    if len(value) > max_chars or n_bytes > max_bytes:
        _refuse(f"{code_prefix}_too_long")
    for ch in value:
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cf") and ch not in ("\n", "\t"):
            _refuse(f"{code_prefix}_control_chars")
    if any(m in value for m in _TEMPLATE_MARKERS):
        _refuse(f"{code_prefix}_template_marker")
    return value


def _licence_tokens(licence_id: str) -> list[str]:
    return [t for t in re.split(r"[-.+]", licence_id.upper()) if t]


def _validate_entry(entry, today: date) -> None:
    """Valide l'entrée registre elle-même ; toute anomalie = refus."""
    try:
        model_id = entry.model_id
        licence_id = entry.licence_id
        verified = entry.licence_verified
        source = entry.licence_source_url
        verified_on = entry.verified_on
        commercial = entry.commercial_use
        attribution_required = entry.attribution_required
        attribution_text = entry.attribution_text
        version = entry.version
        sha = entry.sha256
        distribution = entry.distribution
        max_w, max_h, max_px = entry.max_width, entry.max_height, entry.max_pixels
    except AttributeError:
        _refuse("invalid_model_entry")
    if not isinstance(model_id, str) or not _MODEL_ID_RE.match(model_id):
        _refuse("invalid_model_entry")
    if verified is not True:
        _refuse("licence_not_verified")
    if (not isinstance(licence_id, str) or not licence_id.isascii()
            or not _LICENCE_RE.match(licence_id)):
        _refuse("licence_id_invalid")
    if not isinstance(source, str):
        _refuse("licence_source_invalid")
    try:
        parsed = urlparse(source)
        host, user, password = parsed.hostname, parsed.username, parsed.password
    except ValueError:
        _refuse("licence_source_invalid")
    if parsed.scheme != "https" or not host or user or password:
        _refuse("licence_source_invalid")
    if (not isinstance(verified_on, date) or isinstance(verified_on, datetime)
            or verified_on > today):
        _refuse("licence_verification_date_invalid")
    if commercial not in COMMERCIAL_VALUES or commercial == "unknown":
        _refuse("licence_commercial_unknown")
    if attribution_required is not True and attribution_required is not False:
        _refuse("licence_attribution_unknown")
    tokens = _licence_tokens(licence_id)
    if "BY" in tokens and attribution_required is False:
        _refuse("licence_attribution_incoherent")
    if attribution_required:
        if not (isinstance(attribution_text, str)
                and attribution_text.strip()):
            _refuse("licence_attribution_text_missing")
        try:
            attribution_text.encode("utf-8")
        except UnicodeEncodeError:
            _refuse("licence_attribution_text_missing")
    if "ND" in tokens or "SA" in tokens:
        _refuse("licence_pending_review")
    if (not isinstance(version, str) or not version.strip()
            or _FLOATING_VERSION_RE.search(version.strip())):
        _refuse("model_version_not_pinned")
    if (not isinstance(sha, str) or not _SHA256_RE.match(sha)
            or set(sha) == {"0"}):
        _refuse("model_sha256_not_pinned")
    if distribution not in DISTRIBUTIONS:
        _refuse("distribution_not_allowed")
    for cap in (max_w, max_h, max_px):
        if not _is_strict_int(cap) or cap <= 0:
            _refuse("invalid_model_entry")
    if max_w > MAX_SIDE or max_h > MAX_SIDE or max_px > MAX_PIXELS_PER_IMAGE:
        _refuse("invalid_model_entry")


def entry_fingerprint(entry: ModelEntry) -> str:
    """SHA-256 canonique de l'entrée exacte évaluée (liaison audit)."""
    payload = {
        "model_id": entry.model_id, "licence_id": entry.licence_id,
        "licence_verified": entry.licence_verified,
        "licence_source_url": entry.licence_source_url,
        "verified_on": entry.verified_on.isoformat()
        if isinstance(entry.verified_on, date) else None,
        "commercial_use": entry.commercial_use,
        "attribution_required": entry.attribution_required,
        "attribution_text": entry.attribution_text,
        "version": entry.version, "sha256": entry.sha256,
        "distribution": entry.distribution,
        "max_width": entry.max_width, "max_height": entry.max_height,
        "max_pixels": entry.max_pixels,
    }
    canon = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                       separators=(",", ":"))
    return hashlib.sha256(("yourcut.image-generate-sim/entry\0" + canon)
                          .encode("utf-8")).hexdigest()


def evaluate(request, registry: Sequence[ModelEntry] = (),
             today: Optional[date] = None) -> dict:
    """Valide une demande et rend le plan d'aperçu, ou lève un refus codé.

    Aucune génération : le plan décrit ce qui *serait* demandé à un moteur
    séparé après décision Nlox, approbation et branchement réels.
    """
    if today is None:
        today = date.today()
    if not isinstance(today, date) or isinstance(today, datetime):
        _refuse("invalid_today")
    if not isinstance(request, Mapping):
        _refuse("request_not_object")
    keys = set(request.keys())
    if keys - _FIELDS:
        _refuse("unknown_field")
    if _REQUIRED - keys:
        _refuse("missing_field")
    if request["schema"] != SCHEMA:
        _refuse("schema_mismatch")

    # Registre : doublon d'id = refus (jamais « le premier gagne »).
    model_id = request["model_id"]
    if not isinstance(model_id, str) or not _MODEL_ID_RE.match(model_id):
        _refuse("model_id_invalid")
    matches = [e for e in registry
               if isinstance(getattr(e, "model_id", None), str)
               and e.model_id == model_id]
    if not matches:
        _refuse("unknown_model")
    if len(matches) > 1:
        _refuse("duplicate_model_entry")
    entry = matches[0]
    _validate_entry(entry, today)

    # Épinglage présenté par la demande = exactement celui du registre.
    if request["model_version"] != entry.version:
        _refuse("model_version_mismatch")
    if request["model_sha256"] != entry.sha256:
        _refuse("model_sha256_mismatch")

    # Drapeaux : booléens stricts, jamais truthy.
    for flag in ("commercial_use", "ai_disclosure",
                 "attribution_will_be_shown"):
        if request[flag] is not True and request[flag] is not False:
            _refuse(f"{flag}_not_boolean")
    cloud_consent = request.get("cloud_consent", False)
    if cloud_consent is not True and cloud_consent is not False:
        _refuse("cloud_consent_not_boolean")
    if entry.distribution == "cloud_byok" and cloud_consent is not True:
        _refuse("cloud_consent_required")

    # Licence vs intention.
    if request["commercial_use"]:
        tokens = _licence_tokens(entry.licence_id)
        if "NC" in tokens or "NONCOMMERCIAL" in tokens:
            _refuse("licence_nc_commercial_forbidden")
        if entry.commercial_use != "allowed":
            _refuse("licence_commercial_forbidden")
    if entry.attribution_required and not request["attribution_will_be_shown"]:
        _refuse("attribution_not_shown")

    # Divulgation IA : obligatoire, pas négociable dans ce contrat.
    if request["ai_disclosure"] is not True:
        _refuse("ai_disclosure_required")

    # Prompt / prompt négatif bornés.
    prompt = _check_text(request["prompt"], MAX_PROMPT_CHARS,
                         MAX_PROMPT_BYTES, "prompt")
    negative = request.get("negative_prompt")
    if negative is not None:
        _check_text(negative, MAX_NEGATIVE_CHARS, MAX_NEGATIVE_BYTES,
                    "negative_prompt")

    # Dimensions bornées.
    width, height, count = request["width"], request["height"], request["count"]
    for name, value in (("width", width), ("height", height),
                        ("count", count)):
        if not _is_strict_int(value):
            _refuse(f"{name}_not_integer")
    for name, side in (("width", width), ("height", height)):
        if side < MIN_SIDE or side > MAX_SIDE:
            _refuse(f"{name}_out_of_bounds")
        if side % SIDE_MULTIPLE:
            _refuse(f"{name}_not_multiple_of_8")
    if width > entry.max_width or height > entry.max_height:
        _refuse("dimensions_exceed_model")
    # Ratio [1:4, 4:1] en arithmétique entière (pas de flottant).
    if width > 4 * height or height > 4 * width:
        _refuse("aspect_ratio_out_of_bounds")
    pixels = width * height
    if pixels > MAX_PIXELS_PER_IMAGE or pixels > entry.max_pixels:
        _refuse("pixels_exceed_cap")
    if count < 1 or count > MAX_COUNT:
        _refuse("count_out_of_bounds")
    if pixels * count > MAX_PIXELS_TOTAL:
        _refuse("total_pixels_exceed_cap")

    seed = request.get("seed")
    if seed is not None:
        if not _is_strict_int(seed) or seed < 0 or seed > SEED_MAX:
            _refuse("seed_out_of_bounds")

    fmt = request["output_format"]
    if fmt not in FORMATS:
        _refuse("output_format_not_allowed")

    # ---- Plan d'aperçu (aucune image produite) ----
    ratio = Fraction(width, height)
    orientation = ("square" if width == height
                   else "landscape" if width > height else "portrait")
    lo_bpp, hi_bpp = _BYTES_PER_PIXEL[fmt]
    prompt_fp = hashlib.sha256(
        ("yourcut.image-generate-sim/prompt\0"
         + unicodedata.normalize("NFC", prompt)).encode("utf-8")).hexdigest()
    return {
        "schema": SCHEMA,
        "status": "simulated_plan_only",
        "generation_performed": False,
        "asset_id": None,
        "model_id": entry.model_id,
        "model_version": entry.version,
        "model_sha256": entry.sha256,
        "model_entry_fingerprint": entry_fingerprint(entry),
        "licence_id": entry.licence_id,
        "distribution": entry.distribution,
        "commercial_use": request["commercial_use"],
        "attribution_text": entry.attribution_text
        if entry.attribution_required else None,
        "prompt_fingerprint": prompt_fp,
        "prompt_chars": len(prompt),
        "has_negative_prompt": negative is not None,
        "width": width,
        "height": height,
        "count": count,
        "seed": seed,
        "output_format": fmt,
        "preview": {
            "orientation": orientation,
            "aspect_ratio": f"{ratio.numerator}:{ratio.denominator}",
            "megapixels_per_image": round(pixels / 1_000_000, 3),
            "total_pixels": pixels * count,
            "estimated_bytes_per_image": [
                math.floor(pixels * lo_bpp), math.ceil(pixels * hi_bpp)],
            "estimated_bytes_total": [
                math.floor(pixels * count * lo_bpp),
                math.ceil(pixels * count * hi_bpp)],
            "uncompressed_rgba_bytes_per_image": pixels * 4,
        },
        "ai_disclosure": {
            "label_fr": DISCLOSURE_LABEL_FR,
            "visible_label_required": True,
            "embed_metadata": True,
            "metadata": {
                "yourcut_ai_generated": True,
                "yourcut_model_id": entry.model_id,
                "yourcut_model_version": entry.version,
                "yourcut_prompt_fingerprint": prompt_fp,
            },
        },
        "warnings": [
            "simulation_no_generation",
            "size_estimate_heuristic_not_guaranteed",
            "seed_does_not_guarantee_reproducibility",
            "content_moderation_not_in_scope",
        ],
    }
