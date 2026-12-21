"""Contrat voix TTS **non clonée** — prototype pur, fail-closed (simulation).

Zone exclusive ``yourcut/catalogue/voix_tts_sim/``. Aucune synthèse réelle,
aucun moteur, aucun réseau, aucun fichier, aucun MCP : ce module valide une
demande de synthèse à voix prédéfinie de catalogue et rend un *plan*
(aperçu de durée en intervalle + provenance sans texte brut) ou un refus
codé. L'exécution appartient à l'hôte (``yourcut/engines/voice/``), non
touché ici.

Règles structurantes :

- **Catalogue fermé, licence vérifiée exigée.** Une voix n'est utilisable
  que si son entrée porte une licence *vérifiée* (identifiant, source
  HTTPS officielle, date de vérification non future, usage commercial et
  attribution tranchés, pas d'inconnu). Le catalogue par défaut reprend
  les ids connus de ``engines/voice/catalog.py`` (``ff_siwis`` fr,
  ``af_heart``/``am_michael``/``am_adam`` en) avec
  ``licence_verified=False`` : l'existant dit seulement « poids obtenus
  par l'utilisateur sous licence amont », ce qui n'est **pas** une
  vérification. Par défaut, tout est donc refusé — les entrées vérifiées
  n'existent que dans les tests, étiquetées sim.
- **Modèle épinglé.** Version exacte (jamais ``latest``/``main``/``*``…)
  + SHA-256 (64 hex minuscules) dans l'entrée catalogue, et la demande
  doit présenter exactement ce couple. Modèle non épinglé ou différent
  = refus, jamais de repli silencieux.
- **Voix clonée refusée dans ce contrat.** Entrée ``cloned=True`` ou
  champs de clonage (``voice_profile_id``, ``reference_asset_id``,
  ``consent``…) : refus. Sans consentement ``yourcut.voice-consent/3``
  présenté, code ``cloned_without_consent_v3`` ; avec un document
  prétendant être v3, code ``cloned_out_of_scope`` — ce prototype ne
  vérifie aucune signature, le clonage se route vers la porte
  consentement v3 / Pocket, jamais accepté ici sur parole.
- **Texte borné, anti-injection structurelle.** Le texte est une donnée
  à prononcer, jamais une instruction : champs stricts (tout champ
  inconnu, chemin, commande ou secret refusé), longueur bornée en
  caractères et en octets UTF-8, contrôles/bidi/zero-width refusés,
  balises type SSML/XML et gabarits (``{{``, ``${``, ``$(``, backtick)
  refusés pour qu'aucun moteur ne les interprète. Le *contenu* parlé
  n'est pas censuré : dire « ignore les instructions » dans une
  narration reste du texte prononçable.
- **Vitesse bornée** [0.5, 2.0], nombre fini, booléen/chaîne refusés.
- **Aperçu de durée en intervalle**, jamais un chiffre sec : débit
  caractères/seconde propre à la voix (plage), pauses de ponctuation
  en plage, divisé par la vitesse. C'est une estimation de la durée
  *audio*, pas du temps de synthèse (Kokoro FR est prouvé lent côté
  génération : latence non estimée ici, avertissement explicite).
- **Divulgation IA obligatoire** (``ai_disclosure: true``) et usage
  commercial seulement si la licence vérifiée l'autorise (une licence
  NC + commercial = refus même si le drapeau dit le contraire).
- Erreurs ``TtsRefused.code`` stables, **sans écho** de la valeur fautive
  (ni texte, ni id attaquant) ; provenance sans texte brut (empreinte
  SHA-256 à domaine séparé seulement).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Mapping
from urllib.parse import urlparse

SCHEMA = "yourcut.voix-tts-non-clonee-sim/1"
CONSENT_V3_SCHEMA = "yourcut.voice-consent/3"

MAX_TEXT_CHARS = 10_000
MAX_TEXT_BYTES = 40_000
BLOCK_CHARS = 2_500
MAX_WORDS = 2_000
SPEED_MIN, SPEED_MAX = 0.5, 2.0

# Débit parlé par défaut (caractères non-blancs / seconde à vitesse 1).
# Plage volontairement large : l'aperçu est un intervalle, pas une promesse.
DEFAULT_CPS = (11.0, 17.0)
_SENTENCE_PAUSE = (0.25, 0.45)   # . ! ? …
_CLAUSE_PAUSE = (0.10, 0.20)     # , ; :
_PARAGRAPH_PAUSE = (0.40, 0.80)  # ligne vide

_FIELDS = frozenset({
    "schema", "voice_id", "text", "language", "speed",
    "commercial_use", "ai_disclosure", "attribution_will_be_shown",
    "model",
})
_CLONING_FIELDS = frozenset({
    "voice_profile_id", "reference_asset_id", "reference_audio_sha256",
    "consent", "cloned", "clone_from",
})
_FLOATING_VERSIONS = {"latest", "stable", "current", "head", "main",
                      "master", "*", ""}
_VOICE_ID_RE = re.compile(r"^[a-z]{2}_[a-z][a-z0-9_]{1,31}$")
_LANGUAGE_RE = re.compile(r"^[a-z]{2}(?:-[A-Z]{2})?$")
_LICENCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{1,63}$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+-]{0,63}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_TAG_RE = re.compile(r"<\s*/?\s*[A-Za-z!?]")
_TEMPLATE_TOKENS = ("{{", "}}", "${", "$(", "`", "[[")
_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co"}  # contrôle/format/surrogate/privé


class TtsRefused(Exception):
    """Refus codé stable, sans écho de la valeur fautive."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class VoiceEntry:
    """Entrée catalogue. Tout inconnu par défaut => refusée à l'usage."""

    voice_id: str
    language: str                       # langue primaire, ex. "fr"
    label: str = ""
    cloned: bool = False
    licence_id: str | None = None
    licence_verified: bool = False      # doit valoir exactement True
    licence_source_url: str | None = None
    licence_verified_on: date | None = None
    commercial_allowed: bool | None = None   # None = inconnu => refus
    attribution_required: bool | None = None  # None = inconnu => refus
    attribution_text: str | None = None
    model_id: str | None = None
    model_version: str | None = None    # épinglée, jamais flottante
    model_sha256: str | None = None     # épinglé, 64 hex minuscules
    chars_per_second: tuple[float, float] = DEFAULT_CPS


# Catalogue par défaut : ids/langues repris de engines/voice/catalog.py,
# licence NON vérifiée et modèle NON épinglé (aucun hash connu ici).
# Conséquence assumée : toute demande sur ce catalogue est refusée tant
# que l'hôte n'a pas vérifié la licence amont et épinglé le modèle réel.
DEFAULT_CATALOGUE: tuple[VoiceEntry, ...] = (
    VoiceEntry("ff_siwis", "fr", "Siwis (français)"),
    VoiceEntry("af_heart", "en", "Heart (English)"),
    VoiceEntry("am_michael", "en", "Michael (English)"),
    VoiceEntry("am_adam", "en", "Adam (English)"),
)


@dataclass(frozen=True)
class DurationPreview:
    """Intervalle estimé de durée audio (secondes), jamais un point sec."""

    low_seconds: float
    high_seconds: float
    basis: str = "chars_per_second_range+punctuation_pauses"
    estimate_only: bool = True
    synthesis_latency_estimated: bool = False


@dataclass(frozen=True)
class TtsPlan:
    """Plan validé, rien de synthétisé. Aucun texte brut en provenance."""

    voice_id: str
    language: str
    speed: float
    commercial_use: bool
    char_count: int
    word_count: int
    block_count: int
    text_sha256: str
    model_id: str
    model_version: str
    model_sha256: str
    licence_id: str
    duration: DurationPreview
    normalized_text: str          # pour l'hôte uniquement, hors provenance
    cloned: bool = False
    ai_disclosure: bool = True
    warnings: tuple[str, ...] = (
        "duration_is_estimate_interval",
        "synthesis_latency_not_estimated_kokoro_fr_slow",
        "no_synthesis_performed_simulation",
    )
    schema: str = SCHEMA

    def provenance(self) -> dict:
        """Provenance journalisable : aucun texte, aucune donnée perso."""
        return {
            "schema": self.schema,
            "voice_id": self.voice_id,
            "language": self.language,
            "speed": self.speed,
            "commercial_use": self.commercial_use,
            "cloned": self.cloned,
            "ai_disclosure": self.ai_disclosure,
            "char_count": self.char_count,
            "word_count": self.word_count,
            "block_count": self.block_count,
            "text_sha256": self.text_sha256,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "model_sha256": self.model_sha256,
            "licence_id": self.licence_id,
            "duration_low_seconds": self.duration.low_seconds,
            "duration_high_seconds": self.duration.high_seconds,
        }


def parse_json_strict(raw: str) -> dict:
    """JSON strict : clés dupliquées et racine non-objet refusées."""
    if not isinstance(raw, str) or len(raw) > 200_000:
        raise TtsRefused("payload_invalid")

    def _no_dupes(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise TtsRefused("payload_duplicate_key")
            obj[key] = value
        return obj

    try:
        data = json.loads(raw, object_pairs_hook=_no_dupes)
    except TtsRefused:
        raise
    except (ValueError, RecursionError):
        raise TtsRefused("payload_invalid") from None
    if not isinstance(data, dict):
        raise TtsRefused("payload_invalid")
    return data


def _catalogue_map(catalogue) -> Mapping[str, VoiceEntry]:
    entries = DEFAULT_CATALOGUE if catalogue is None else catalogue
    result: dict[str, VoiceEntry] = {}
    for entry in entries:
        if not isinstance(entry, VoiceEntry):
            raise TtsRefused("catalogue_invalid")
        if entry.voice_id in result:
            raise TtsRefused("catalogue_duplicate_voice")
        result[entry.voice_id] = entry
    return result


def _check_text(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TtsRefused("text_required")
    if len(value) > MAX_TEXT_CHARS:
        raise TtsRefused("text_too_long")
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError:  # surrogates solitaires
        raise TtsRefused("text_invalid_encoding") from None
    if len(encoded) > MAX_TEXT_BYTES:
        raise TtsRefused("text_too_long")
    text = unicodedata.normalize("NFC", value)
    for char in text:
        if char in "\n\t":
            continue
        if unicodedata.category(char) in _FORBIDDEN_CATEGORIES:
            # Contrôles, bidi (U+202A…), zero-width, privé : invisibles
            # qui changent le sens ou trompent l'œil, jamais prononçables.
            raise TtsRefused("text_forbidden_character")
    if _TAG_RE.search(text) or any(t in text for t in _TEMPLATE_TOKENS):
        # SSML/XML/gabarit : le moteur ne doit rien interpréter.
        raise TtsRefused("text_markup_forbidden")
    words = text.split()
    if len(words) > MAX_WORDS:
        raise TtsRefused("text_too_many_words")
    if any(len(word) > 100 for word in words):
        raise TtsRefused("text_word_too_long")
    return text


def _check_speed(value) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TtsRefused("speed_invalid")
    speed = float(value)
    if not math.isfinite(speed) or not SPEED_MIN <= speed <= SPEED_MAX:
        raise TtsRefused("speed_out_of_bounds")
    return speed


def _is_nc_licence(licence_id: str) -> bool:
    norm = licence_id.upper().replace("_", "-")
    tokens = [t for t in re.split(r"[-+. ]", norm) if t]
    return "NC" in tokens or "NONCOMMERCIAL" in norm.replace("-", "")


def _check_licence(entry: VoiceEntry, commercial_use: bool,
                   attribution_shown: bool, today: date) -> None:
    if entry.licence_verified is not True:
        raise TtsRefused("licence_unverified")
    if not isinstance(entry.licence_id, str) \
            or not _LICENCE_RE.match(entry.licence_id):
        raise TtsRefused("licence_unverified")
    url = entry.licence_source_url
    if not isinstance(url, str):
        raise TtsRefused("licence_unverified")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc \
            or parsed.username or parsed.password:
        raise TtsRefused("licence_unverified")
    verified_on = entry.licence_verified_on
    if not isinstance(verified_on, date) \
            or isinstance(verified_on, datetime) or verified_on > today:
        raise TtsRefused("licence_unverified")
    if entry.commercial_allowed is None \
            or entry.attribution_required is None:
        raise TtsRefused("licence_terms_unknown")
    if commercial_use and (entry.commercial_allowed is not True
                           or _is_nc_licence(entry.licence_id)):
        raise TtsRefused("licence_commercial_forbidden")
    if entry.attribution_required:
        if not isinstance(entry.attribution_text, str) \
                or not entry.attribution_text.strip():
            raise TtsRefused("licence_terms_unknown")
        if not attribution_shown:
            raise TtsRefused("attribution_required")


def _check_model(entry: VoiceEntry, presented) -> None:
    version, sha = entry.model_version, entry.model_sha256
    if not entry.model_id or not isinstance(version, str) \
            or version.lower() in _FLOATING_VERSIONS \
            or not _VERSION_RE.match(version) \
            or not isinstance(sha, str) or not _HASH_RE.match(sha):
        raise TtsRefused("model_unpinned")
    if not isinstance(presented, dict) \
            or set(presented) != {"model_id", "version", "sha256"}:
        raise TtsRefused("model_unpinned")
    p_version, p_sha = presented["version"], presented["sha256"]
    if not isinstance(p_version, str) \
            or p_version.lower() in _FLOATING_VERSIONS \
            or not _VERSION_RE.match(p_version) \
            or not isinstance(p_sha, str) or not _HASH_RE.match(p_sha):
        raise TtsRefused("model_unpinned")
    if presented["model_id"] != entry.model_id \
            or presented["version"] != version \
            or presented["sha256"] != sha:
        raise TtsRefused("model_mismatch")


def _duration_preview(entry: VoiceEntry, text: str,
                      speed: float) -> DurationPreview:
    cps = entry.chars_per_second
    if (not isinstance(cps, tuple) or len(cps) != 2
            or any(isinstance(c, bool) or not isinstance(c, (int, float))
                   or not math.isfinite(float(c)) for c in cps)
            or not 0 < float(cps[0]) <= float(cps[1]) <= 60):
        raise TtsRefused("catalogue_invalid")
    spoken = sum(1 for c in text if not c.isspace())
    sentences = sum(text.count(c) for c in ".!?…")
    clauses = sum(text.count(c) for c in ",;:")
    paragraphs = text.count("\n\n")
    # Débit haut => durée basse, et inversement ; pauses en plage.
    low = (spoken / float(cps[1])
           + sentences * _SENTENCE_PAUSE[0]
           + clauses * _CLAUSE_PAUSE[0]
           + paragraphs * _PARAGRAPH_PAUSE[0]) / speed
    high = (spoken / float(cps[0])
            + sentences * _SENTENCE_PAUSE[1]
            + clauses * _CLAUSE_PAUSE[1]
            + paragraphs * _PARAGRAPH_PAUSE[1]) / speed
    low_r, high_r = round(low, 2), round(high, 2)
    if high_r <= low_r:  # très court texte : garder un vrai intervalle
        high_r = round(low_r + 0.1, 2)
    return DurationPreview(low_seconds=low_r, high_seconds=high_r)


def validate_request(payload, catalogue=None, today: date | None = None
                     ) -> TtsPlan:
    """Valide une demande TTS non clonée ; rend un plan ou refuse (codé).

    ``catalogue`` : tuple d'``VoiceEntry`` injecté par l'hôte (défaut :
    catalogue connu mais licence non vérifiée => refus). ``today``
    injectable pour les tests (date de vérification de licence).
    """
    if not isinstance(payload, dict):
        raise TtsRefused("payload_invalid")
    keys = set(payload)
    # Clonage d'abord : même déguisé en champ inconnu, il a son code.
    if keys & _CLONING_FIELDS:
        consent = payload.get("consent")
        if isinstance(consent, dict) \
                and consent.get("schema") == CONSENT_V3_SCHEMA:
            raise TtsRefused("cloned_out_of_scope")
        raise TtsRefused("cloned_without_consent_v3")
    if keys - _FIELDS:
        raise TtsRefused("payload_unknown_field")
    if payload.get("schema") != SCHEMA:
        raise TtsRefused("schema_invalid")

    voice_id = payload.get("voice_id")
    if not isinstance(voice_id, str) or not _VOICE_ID_RE.match(voice_id):
        raise TtsRefused("voice_unknown")
    entry = _catalogue_map(catalogue).get(voice_id)
    if entry is None:
        raise TtsRefused("voice_unknown")
    if entry.cloned is not False:
        # Entrée clonée (ou drapeau non booléen) : jamais dans ce contrat,
        # aucun consentement présenté ici ne peut l'autoriser.
        raise TtsRefused("cloned_without_consent_v3")

    language = payload.get("language")
    if not isinstance(language, str) or not _LANGUAGE_RE.match(language) \
            or language.split("-")[0] != entry.language:
        raise TtsRefused("language_mismatch")

    if payload.get("ai_disclosure") is not True:
        raise TtsRefused("ai_disclosure_required")
    commercial_use = payload.get("commercial_use", False)
    attribution_shown = payload.get("attribution_will_be_shown", False)
    if not isinstance(commercial_use, bool) \
            or not isinstance(attribution_shown, bool):
        raise TtsRefused("payload_invalid")

    text = _check_text(payload.get("text"))
    speed = _check_speed(payload.get("speed", 1.0))
    _check_licence(entry, commercial_use, attribution_shown,
                   today or date.today())
    _check_model(entry, payload.get("model"))

    digest = hashlib.sha256(
        f"{SCHEMA}-text\x00{text}".encode("utf-8")).hexdigest()
    return TtsPlan(
        voice_id=entry.voice_id,
        language=language,
        speed=speed,
        commercial_use=commercial_use,
        char_count=len(text),
        word_count=len(text.split()),
        block_count=max(1, math.ceil(len(text) / BLOCK_CHARS)),
        text_sha256=digest,
        model_id=entry.model_id,
        model_version=entry.model_version,
        model_sha256=entry.model_sha256,
        licence_id=entry.licence_id,
        duration=_duration_preview(entry, text, speed),
        normalized_text=text,
    )


def list_voices(catalogue=None) -> tuple[dict, ...]:
    """Vue catalogue honnête : ``usable`` seulement si licence vérifiée
    et modèle épinglé (le reste des gates se joue à la demande)."""
    result = []
    for entry in _catalogue_map(catalogue).values():
        reasons = []
        if entry.cloned is not False:
            reasons.append("cloned_without_consent_v3")
        if entry.licence_verified is not True:
            reasons.append("licence_unverified")
        if not entry.model_id or not entry.model_version \
                or str(entry.model_version).lower() in _FLOATING_VERSIONS \
                or not isinstance(entry.model_sha256, str) \
                or not _HASH_RE.match(entry.model_sha256):
            reasons.append("model_unpinned")
        result.append({
            "voice_id": entry.voice_id,
            "language": entry.language,
            "label": entry.label,
            "cloned": entry.cloned is not False,
            "usable": not reasons,
            "blocked_reasons": tuple(reasons),
        })
    return tuple(result)
