"""Contrat pur « voix traduction / doublage IA » (simulation) — YourCut AI.

Catalogue 1320 : id 607 ``yourcut.voice_translate`` (traduction vocale)
et id 608 ``yourcut.ai_dubbing_create`` (doublage automatique), tous deux
sans chaîne existante (pas de STT->MT->TTS aligné). Ce module fige le
contrat que le futur moteur **séparé** devra respecter. Aucune I/O, aucun
réseau, **aucune synthèse réelle, aucune traduction réelle, aucun audio** :
la traduction arrive de l'extérieur comme *candidat* injecté, on valide,
on produit un **aperçu obligatoire** hashé, et on n'« applique » que cet
aperçu exact approuvé par son hash. Le résultat d'application est un
*plan* de doublage (``synthesis="not_executed"``, ``audio=None``), jamais
une piste audio.

Décisions de contrat (détail : ``docs/catalogue/voice-translate-sim.md``) :

- **Deux modes vocaux fermés** : ``preserve_original`` (voix d'origine
  préservée/clonée -> consentement voix **v3** obligatoire, un par
  locuteur) et ``synthetic_stock`` (voix générique de catalogue, aucun
  clonage -> aucun consentement, mais voix présente dans un registre
  injecté et compatible avec la langue cible). Tout autre mode refuse.
- **Consentement v3 revérifié deux fois** : à l'aperçu **et** à
  l'application (une révocation entre les deux bloque). Le claim est
  lié compte + locuteur + voix + usages + fenêtre ; contrôles locaux
  fail-closed (schéma exactement ``yourcut.voice-consent/3``, expiration
  borne incluse, usage couvert, commercial jamais implicite) **plus**
  vérificateur injecté autoritatif (révocation, preuve d'identité) qui
  doit répondre ``True`` strict — absent, en exception ou truthy = refus.
  Aucun secret/preuve n'entre dans le claim (champ inconnu = refus).
- **Langue fermée** : codes exacts d'une liste close, source et cible,
  aucune normalisation (``EN``, ``en-US``, ``english`` refusés),
  cible != source.
- **Alignement 1-1** : le candidat ne peut ni réordonner, ni ajouter,
  ni retirer, ni retimer, ni changer de locuteur ; timings inchangés.
  Placeholders ``{nom}`` et nombres préservés ; texte NFC sans contrôle
  ni override bidi.
- **Licences des 3 étages** (STT, MT, TTS) : allowlist SPDX permissive,
  attribution quand exigée, ``commercial_use`` vrai exigé pour l'usage
  commercial. Copyleft/non-commercial/inconnu = refus ici (moteur
  séparé après décision explicite, jamais par défaut).
- **Aperçu à durée de vie bornée** (15 min), hash SHA-256 à domaine
  séparé sur JSON canonique ; toute altération ou hash approuvé
  différent refuse, sans appeler le vérificateur (pas d'oracle).
- **Refus fail-closed** : schéma strict, types stricts (booléen/float
  là où un int est attendu = refus), aucun résultat partiel.
- **Risque de débordement temporel signalé** (estimation ms/caractère
  par langue, heuristique de simulation) : drapeau dans l'aperçu,
  pas un refus — la vitesse réelle du TTS tranchera, hors périmètre.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Mapping, Optional

SCHEMA = "yourcut.voice-translate-sim/1"
PREVIEW_SCHEMA = "yourcut.voice-translate-preview/1"
PLAN_SCHEMA = "yourcut.voice-translate-plan/1"
CONSENT_SCHEMA = "yourcut.voice-consent/3"

LANGUAGES = frozenset({
    "ar", "de", "en", "es", "fr", "it", "ja", "ko", "nl", "pt", "zh",
})
RTL_LANGUAGES = frozenset({"ar"})
VOICE_MODES = frozenset({"preserve_original", "synthetic_stock"})
USAGES = frozenset({"preview_internal", "publication_noncommercial",
                    "publication_commercial"})
COMMERCIAL_USAGE = "publication_commercial"
STAGES = ("stt", "mt", "tts")

# SPDX -> attribution exigée. Refusés par construction : CC-BY-NC-*
# (non commercial), GPL/AGPL (moteur séparé seulement), propriétaire,
# absent/inconnu.
ALLOWED_LICENCES = {
    "MIT": False,
    "Apache-2.0": False,
    "BSD-2-Clause": False,
    "BSD-3-Clause": False,
    "CC-BY-4.0": True,
}

MAX_SEGMENTS = 600
MAX_SPEAKERS = 16
MIN_SEGMENT_MS = 400
MAX_SEGMENT_MS = 7_000
MAX_TRACK_END_MS = 3_600_000          # 1 h : au-delà, découper en jobs
MAX_TEXT_CHARS = 200
MAX_MODEL_ID_CHARS = 80
PREVIEW_TTL = timedelta(minutes=15)
MAX_CONSENT_VALIDITY = timedelta(days=366)

# Heuristique de simulation uniquement (signalement, jamais refus) :
# durée parlée estimée par caractère selon la langue cible.
MS_PER_CHAR = {"ar": 75, "de": 62, "en": 58, "es": 55, "fr": 60,
               "it": 57, "ja": 110, "ko": 95, "nl": 60, "pt": 56,
               "zh": 140}
OVERFLOW_RATIO = 1.0                  # estimé > créneau => drapeau
UNDERFILL_RATIO = 0.45                # estimé << créneau => drapeau

_REQUEST_FIELDS = {"schema", "account_id", "usage", "source_language",
                   "target_language", "voice_mode", "segments", "models",
                   "consents", "stock_voice_map"}
_SEGMENT_FIELDS = {"id", "start_ms", "end_ms", "speaker_id", "text"}
_MODEL_FIELDS = {"model_id", "licence_spdx", "commercial_use",
                 "attribution_text"}
_CONSENT_FIELDS = {"schema", "consent_id", "account_id", "speaker_id",
                   "voice_id", "usages", "granted_at", "expires_at",
                   "text_version", "text_hash"}
_CANDIDATE_FIELDS = {"segments"}
_PREVIEW_FIELDS = {"schema", "account_id", "usage", "source_language",
                   "target_language", "voice_mode", "direction", "models",
                   "consent_bindings", "stock_voice_map", "diff",
                   "target_segments", "flags", "stats", "issued_at",
                   "expires_at", "preview_hash"}
_DIFF_FIELDS = {"id", "speaker_id", "start_ms", "end_ms", "source_text",
                "target_text", "estimated_ms", "flags"}

_ACCOUNT_RE = re.compile(r"^qacct_[A-Za-z0-9_-]{8,64}$")
_VOICE_RE = re.compile(r"^voice_[A-Za-z0-9_-]{8,64}$")
_STOCK_VOICE_RE = re.compile(r"^stock_[A-Za-z0-9_-]{4,64}$")
_CONSENT_RE = re.compile(r"^consent_[A-Za-z0-9_-]{8,64}$")
_SEGMENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SPEAKER_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_PLACEHOLDER_RE = re.compile(r"\{[A-Za-z0-9_]+\}")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
_FORBIDDEN_TEXT_RE = re.compile(
    r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufeff]")

# Vérificateur injecté autoritatif du consentement v3 :
# (claim, compte, usage, maintenant) -> True strict si le consentement
# est authentique, non révoqué, et la preuve d'identité valide.
# Tout autre retour = refus. Le module ne fabrique aucun secret.
ConsentVerifier = Callable[[Mapping[str, Any], str, str, datetime], bool]


def _err(errors: list, code: str, where: str) -> None:
    errors.append({"code": code, "where": where})


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _aware(dt: Any) -> bool:
    return (isinstance(dt, datetime) and dt.tzinfo is not None
            and dt.utcoffset() is not None)


def _parse_ts(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if _aware(dt) else None


def _check_text(errors: list, text: Any, where: str) -> bool:
    if not isinstance(text, str):
        _err(errors, "text_not_str", where)
        return False
    ok = True
    if not text.strip():
        _err(errors, "text_empty", where)
        ok = False
    if len(text) > MAX_TEXT_CHARS:
        _err(errors, "text_too_long", where)
        ok = False
    if text != unicodedata.normalize("NFC", text):
        _err(errors, "text_not_nfc", where)
        ok = False
    if _FORBIDDEN_TEXT_RE.search(text):
        _err(errors, "text_forbidden_chars", where)
        ok = False
    if text != text.strip():
        _err(errors, "text_outer_whitespace", where)
        ok = False
    return ok


def _validate_segments(errors: list, segments: Any, where: str) -> list:
    """Monotonie + bornes ; retourne les segments structurellement sains."""
    if not isinstance(segments, list):
        _err(errors, "segments_not_list", where)
        return []
    if not segments:
        _err(errors, "segments_empty", where)
        return []
    if len(segments) > MAX_SEGMENTS:
        _err(errors, "too_many_segments", where)
        return []
    seen_ids: set = set()
    speakers: set = set()
    prev_end: Optional[int] = None
    sound = []
    for i, seg in enumerate(segments):
        at = f"{where}[{i}]"
        if not isinstance(seg, dict) or set(seg) != _SEGMENT_FIELDS:
            _err(errors, "segment_fields_invalid", at)
            continue
        ok = True
        if not isinstance(seg["id"], str) \
                or not _SEGMENT_ID_RE.match(seg["id"]):
            _err(errors, "segment_id_invalid", at)
            ok = False
        elif seg["id"] in seen_ids:
            _err(errors, "segment_id_duplicate", at)
            ok = False
        else:
            seen_ids.add(seg["id"])
        if not isinstance(seg["speaker_id"], str) \
                or not _SPEAKER_RE.match(seg["speaker_id"]):
            _err(errors, "speaker_id_invalid", at)
            ok = False
        else:
            speakers.add(seg["speaker_id"])
        if not _is_int(seg["start_ms"]) or not _is_int(seg["end_ms"]):
            _err(errors, "segment_timing_not_int", at)
            ok = False
        else:
            start, end = seg["start_ms"], seg["end_ms"]
            if start < 0 or end <= start:
                _err(errors, "segment_timing_invalid", at)
                ok = False
            elif end - start < MIN_SEGMENT_MS:
                _err(errors, "segment_too_short", at)
                ok = False
            elif end - start > MAX_SEGMENT_MS:
                _err(errors, "segment_too_long", at)
                ok = False
            if end > MAX_TRACK_END_MS:
                _err(errors, "track_too_long", at)
                ok = False
            if prev_end is not None and start < prev_end:
                _err(errors, "segment_overlap_or_unordered", at)
                ok = False
            prev_end = max(prev_end or 0, end)
        if not _check_text(errors, seg["text"], at):
            ok = False
        if ok:
            sound.append(seg)
    if len(speakers) > MAX_SPEAKERS:
        _err(errors, "too_many_speakers", where)
    return sound


def _validate_models(errors: list, models: Any, usage: Any) -> None:
    if not isinstance(models, dict) or set(models) != set(STAGES):
        _err(errors, "models_fields_invalid", "models")
        return
    for stage in STAGES:
        model, at = models[stage], f"models.{stage}"
        if not isinstance(model, dict) or set(model) != _MODEL_FIELDS:
            _err(errors, "model_fields_invalid", at)
            continue
        if not isinstance(model["model_id"], str) \
                or not model["model_id"].strip() \
                or len(model["model_id"]) > MAX_MODEL_ID_CHARS:
            _err(errors, "model_id_invalid", at)
        licence = model["licence_spdx"]
        if not isinstance(licence, str) or licence not in ALLOWED_LICENCES:
            _err(errors, "licence_not_allowed", at)
        elif ALLOWED_LICENCES[licence] and (
                not isinstance(model["attribution_text"], str)
                or not model["attribution_text"].strip()):
            _err(errors, "attribution_required", at)
        if not isinstance(model["commercial_use"], bool):
            _err(errors, "commercial_use_not_bool", at)
        elif usage == COMMERCIAL_USAGE and model["commercial_use"] is not True:
            _err(errors, "commercial_use_not_granted", at)
        if model["attribution_text"] is not None \
                and not isinstance(model["attribution_text"], str):
            _err(errors, "attribution_not_str_or_null", at)


def _validate_consent_claim(errors: list, claim: Any, at: str,
                            account_id: Any, usage: Any,
                            now: datetime) -> bool:
    """Contrôles locaux fail-closed sur un claim v3 (défense en
    profondeur : le vérificateur injecté reste autoritatif)."""
    if not isinstance(claim, dict) or set(claim) != _CONSENT_FIELDS:
        _err(errors, "consent_fields_invalid", at)
        return False
    ok = True
    if claim["schema"] != CONSENT_SCHEMA:
        _err(errors, "consent_schema_not_v3", at)   # v2 refusée : pas de
        ok = False                                  # double schéma
    if not isinstance(claim["consent_id"], str) \
            or not _CONSENT_RE.match(claim["consent_id"]):
        _err(errors, "consent_id_malformed", at)
        ok = False
    if claim["account_id"] != account_id:
        _err(errors, "consent_account_mismatch", at)  # rejeu inter-comptes
        ok = False
    if not isinstance(claim["speaker_id"], str) \
            or not _SPEAKER_RE.match(claim["speaker_id"]):
        _err(errors, "consent_speaker_invalid", at)
        ok = False
    if not isinstance(claim["voice_id"], str) \
            or not _VOICE_RE.match(claim["voice_id"]):
        _err(errors, "consent_voice_malformed", at)
        ok = False
    usages = claim["usages"]
    if not isinstance(usages, list) or not usages \
            or not all(isinstance(u, str) and u in USAGES for u in usages) \
            or len(set(usages)) != len(usages):
        _err(errors, "consent_usages_invalid", at)
        ok = False
    elif usage not in usages:
        _err(errors, "usage_not_covered_commercial"
             if usage == COMMERCIAL_USAGE else "usage_not_covered", at)
        ok = False
    granted, expires = _parse_ts(claim["granted_at"]), \
        _parse_ts(claim["expires_at"])
    if granted is None or expires is None:
        _err(errors, "consent_timestamp_malformed_or_naive", at)
        ok = False
    else:
        if expires <= granted or expires - granted > MAX_CONSENT_VALIDITY:
            _err(errors, "consent_validity_invalid", at)
            ok = False
        if now < granted:
            _err(errors, "consent_not_yet_valid", at)
            ok = False
        if now >= expires:                # borne incluse : expiré
            _err(errors, "consent_expired", at)
            ok = False
    if not isinstance(claim["text_version"], str) \
            or not re.match(r"^3\.\d+$", claim["text_version"]):
        # Schéma v3 + texte 2.x = incohérent, refusé localement ;
        # l'existence exacte dans le registre reste au vérificateur.
        _err(errors, "consent_text_version_not_v3", at)
        ok = False
    if not isinstance(claim["text_hash"], str) \
            or not _HASH_RE.match(claim["text_hash"]):
        _err(errors, "consent_text_hash_malformed", at)
        ok = False
    return ok


def _call_verifier(errors: list, claims: list, account_id: str,
                   usage: str, now: datetime,
                   verifier: Optional[ConsentVerifier]) -> None:
    """Vérificateur autoritatif : True strict par claim, sinon refus.
    N'est appelé que si la structure est déjà saine (pas d'oracle)."""
    if not claims:
        return
    if verifier is None:
        _err(errors, "consent_verifier_missing", "consents")
        return
    for i, claim in enumerate(claims):
        try:
            verdict = verifier(copy.deepcopy(claim), account_id, usage, now)
        except Exception:
            _err(errors, "consent_verification_failed", f"consents[{i}]")
            continue
        if verdict is not True:
            _err(errors, "consent_verification_failed", f"consents[{i}]")


def _validate_voice_binding(errors: list, request: dict, speakers: set,
                            now: datetime,
                            verifier: Optional[ConsentVerifier],
                            stock_registry: Optional[Mapping[str, Any]],
                            ) -> None:
    mode = request.get("voice_mode")
    consents, stock_map = request.get("consents"), \
        request.get("stock_voice_map")
    if mode == "preserve_original":
        if stock_map != {}:
            _err(errors, "stock_map_forbidden_in_preserve_mode",
                 "stock_voice_map")
        if not isinstance(consents, list):
            _err(errors, "consents_not_list", "consents")
            return
        claims_ok = True
        bound_speakers, bound_voices, seen_consent_ids = set(), set(), set()
        for i, claim in enumerate(consents):
            at = f"consents[{i}]"
            if not _validate_consent_claim(
                    errors, claim, at, request.get("account_id"),
                    request.get("usage"), now):
                claims_ok = False
                continue
            if claim["speaker_id"] in bound_speakers:
                _err(errors, "consent_duplicate_speaker", at)
                claims_ok = False
            if claim["voice_id"] in bound_voices:
                # Une même voix clonée pour deux locuteurs = usurpation
                # probable d'un des deux : refus.
                _err(errors, "consent_voice_shared_between_speakers", at)
                claims_ok = False
            if claim["consent_id"] in seen_consent_ids:
                _err(errors, "consent_id_duplicate", at)
                claims_ok = False
            bound_speakers.add(claim["speaker_id"])
            bound_voices.add(claim["voice_id"])
            seen_consent_ids.add(claim["consent_id"])
        if bound_speakers != speakers:
            # Locuteur sans consentement, ou consentement pour un
            # locuteur absent : les deux refusent.
            _err(errors, "consent_speaker_coverage_mismatch", "consents")
            claims_ok = False
        if claims_ok and not errors:
            _call_verifier(errors, consents, request["account_id"],
                           request["usage"], now, verifier)
    elif mode == "synthetic_stock":
        if consents != []:
            _err(errors, "consents_forbidden_in_stock_mode", "consents")
        if not isinstance(stock_map, dict) \
                or set(stock_map) != speakers:
            _err(errors, "stock_map_speaker_coverage_mismatch",
                 "stock_voice_map")
            return
        if not isinstance(stock_registry, Mapping):
            _err(errors, "stock_registry_missing", "stock_voice_map")
            return
        for speaker in sorted(stock_map):
            voice, at = stock_map[speaker], f"stock_voice_map.{speaker}"
            if not isinstance(voice, str) \
                    or not _STOCK_VOICE_RE.match(voice):
                _err(errors, "stock_voice_malformed", at)
                continue
            languages = stock_registry.get(voice)
            if not isinstance(languages, (set, frozenset, list, tuple)) \
                    or request.get("target_language") not in languages:
                _err(errors, "stock_voice_unknown_or_language_mismatch", at)


def validate_request(request: Any, *, now: datetime,
                     consent_verifier: Optional[ConsentVerifier] = None,
                     stock_registry: Optional[Mapping[str, Any]] = None,
                     ) -> dict:
    """Validation complète fail-closed. ``{ok, errors}``, aucun partiel."""
    errors: list = []
    if not _aware(now):
        return {"ok": False, "errors": [
            {"code": "timestamp_naive_or_malformed", "where": "now"}]}
    if not isinstance(request, dict) or set(request) != _REQUEST_FIELDS:
        return {"ok": False, "errors": [
            {"code": "request_fields_invalid", "where": "request"}]}
    if request["schema"] != SCHEMA:
        _err(errors, "schema_unknown", "schema")
    if not isinstance(request["account_id"], str) \
            or not _ACCOUNT_RE.match(request["account_id"]):
        _err(errors, "account_id_malformed", "account_id")
    if not isinstance(request["usage"], str) \
            or request["usage"] not in USAGES:
        _err(errors, "usage_unknown", "usage")
    for field in ("source_language", "target_language"):
        if not isinstance(request[field], str) \
                or request[field] not in LANGUAGES:
            _err(errors, "language_not_allowed", field)
    if isinstance(request["source_language"], str) \
            and request["source_language"] == request["target_language"] \
            and request["source_language"] in LANGUAGES:
        _err(errors, "target_equals_source", "target_language")
    if not isinstance(request["voice_mode"], str) \
            or request["voice_mode"] not in VOICE_MODES:
        _err(errors, "voice_mode_unknown", "voice_mode")
    sound = _validate_segments(errors, request["segments"], "segments")
    _validate_models(errors, request["models"], request["usage"])
    speakers = {s["speaker_id"] for s in sound} \
        if isinstance(request["segments"], list) else set()
    if isinstance(request["voice_mode"], str) \
            and request["voice_mode"] in VOICE_MODES:
        _validate_voice_binding(errors, request, speakers, now,
                                consent_verifier, stock_registry)
    return {"ok": not errors, "errors": errors}


def _canonical_hash(payload: dict) -> str:
    body = {k: v for k, v in payload.items() if k != "preview_hash"}
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False)
    return hashlib.sha256(
        f"{PREVIEW_SCHEMA}\x00{raw}".encode("utf-8")).hexdigest()


def build_preview(request: Any, candidate: Any, *, now: datetime,
                  consent_verifier: Optional[ConsentVerifier] = None,
                  stock_registry: Optional[Mapping[str, Any]] = None,
                  ) -> dict:
    """Valide requête + candidat injecté, produit l'aperçu obligatoire.

    Aucune traduction ni synthèse ici : le candidat est seulement
    contrôlé (alignement 1-1, placeholders/nombres, texte). En cas
    d'erreur : ``ok=False``, ``preview=None``, aucun partiel.
    """
    verdict = validate_request(request, now=now,
                               consent_verifier=consent_verifier,
                               stock_registry=stock_registry)
    errors = list(verdict["errors"])
    if not isinstance(candidate, dict) or set(candidate) != _CANDIDATE_FIELDS:
        _err(errors, "candidate_fields_invalid", "candidate")
        return {"ok": False, "errors": errors, "preview": None}
    _validate_segments(errors, candidate["segments"],
                                    "candidate.segments")
    if errors:
        return {"ok": False, "errors": errors, "preview": None}

    source = request["segments"]
    target = candidate["segments"]
    if len(target) != len(source):
        _err(errors, "candidate_segment_count_mismatch", "candidate")
    else:
        for i, (src, dst) in enumerate(zip(source, target)):
            at = f"candidate.segments[{i}]"
            if dst["id"] != src["id"]:
                _err(errors, "candidate_segment_reordered_or_replaced", at)
            if dst["start_ms"] != src["start_ms"] \
                    or dst["end_ms"] != src["end_ms"]:
                _err(errors, "candidate_segment_retimed", at)
            if dst["speaker_id"] != src["speaker_id"]:
                _err(errors, "candidate_speaker_changed", at)
            if sorted(_PLACEHOLDER_RE.findall(src["text"])) != \
                    sorted(_PLACEHOLDER_RE.findall(dst["text"])):
                _err(errors, "placeholder_not_preserved", at)
            if sorted(_NUMBER_RE.findall(src["text"])) != \
                    sorted(_NUMBER_RE.findall(dst["text"])):
                _err(errors, "number_not_preserved", at)
    if errors:
        return {"ok": False, "errors": errors, "preview": None}

    ms_per_char = MS_PER_CHAR[request["target_language"]]
    diff, flags = [], []
    for src, dst in zip(source, target):
        slot = src["end_ms"] - src["start_ms"]
        estimated = len(dst["text"]) * ms_per_char
        seg_flags = []
        if estimated > slot * OVERFLOW_RATIO:
            seg_flags.append("timing_overflow_risk")
        elif estimated < slot * UNDERFILL_RATIO:
            seg_flags.append("timing_underfill")
        flags.extend(f"{src['id']}:{f}" for f in seg_flags)
        diff.append({
            "id": src["id"], "speaker_id": src["speaker_id"],
            "start_ms": src["start_ms"], "end_ms": src["end_ms"],
            "source_text": src["text"], "target_text": dst["text"],
            "estimated_ms": estimated, "flags": seg_flags,
        })
    preview = {
        "schema": PREVIEW_SCHEMA,
        "account_id": request["account_id"],
        "usage": request["usage"],
        "source_language": request["source_language"],
        "target_language": request["target_language"],
        "voice_mode": request["voice_mode"],
        "direction": "rtl" if request["target_language"]
                     in RTL_LANGUAGES else "ltr",
        "models": copy.deepcopy(request["models"]),
        "consent_bindings": copy.deepcopy(request["consents"]),
        "stock_voice_map": copy.deepcopy(request["stock_voice_map"]),
        "diff": diff,
        "target_segments": copy.deepcopy(target),
        "flags": flags,
        "stats": {
            "segments": len(diff),
            "speakers": len({d["speaker_id"] for d in diff}),
            "overflow_risk_segments": sum(
                1 for d in diff if "timing_overflow_risk" in d["flags"]),
        },
        "issued_at": now.astimezone(timezone.utc).isoformat(),
        "expires_at": (now + PREVIEW_TTL).astimezone(
            timezone.utc).isoformat(),
    }
    preview["preview_hash"] = _canonical_hash(preview)
    return {"ok": True, "errors": [], "preview": preview}


def apply_preview(preview: Any, approved_hash: Any, *, now: datetime,
                  consent_verifier: Optional[ConsentVerifier] = None,
                  stock_registry: Optional[Mapping[str, Any]] = None,
                  ) -> dict:
    """Applique l'aperçu exact approuvé -> *plan* de doublage.

    Revérifie : structure, hash (altération), expiration de l'aperçu,
    puis consentement v3 à nouveau (révocation entre aperçu et
    application = refus) et registre stock. Hash faux/altéré refuse
    **sans** appeler le vérificateur. Aucune synthèse : le plan porte
    ``synthesis="not_executed"`` et ``audio=None``.
    """
    errors: list = []

    def refuse() -> dict:
        return {"ok": False, "errors": errors, "plan": None}

    if not _aware(now):
        _err(errors, "timestamp_naive_or_malformed", "now")
        return refuse()
    if not isinstance(preview, dict) or set(preview) != _PREVIEW_FIELDS \
            or preview.get("schema") != PREVIEW_SCHEMA:
        _err(errors, "preview_fields_invalid", "preview")
        return refuse()
    if not isinstance(approved_hash, str) \
            or not _HASH_RE.match(approved_hash):
        _err(errors, "approved_hash_malformed", "approved_hash")
        return refuse()
    try:
        actual = _canonical_hash(preview)
    except (TypeError, ValueError):
        _err(errors, "preview_not_canonicalisable", "preview")
        return refuse()
    if actual != preview["preview_hash"] or approved_hash != actual:
        _err(errors, "preview_hash_mismatch", "preview")
        return refuse()
    issued, expires = _parse_ts(preview["issued_at"]), \
        _parse_ts(preview["expires_at"])
    if issued is None or expires is None or expires <= issued \
            or expires - issued > PREVIEW_TTL:
        _err(errors, "preview_window_invalid", "preview")
        return refuse()
    if now < issued:
        _err(errors, "preview_not_yet_valid", "preview")
        return refuse()
    if now >= expires:
        _err(errors, "preview_expired", "preview")
        return refuse()

    # Revalidation complète du contenu lié par le hash : un aperçu
    # fabriqué de toutes pièces avec un hash auto-cohérent ne passe
    # pas plus qu'un aperçu altéré.
    if not isinstance(preview["diff"], list) \
            or not all(isinstance(d, dict) and set(d) == _DIFF_FIELDS
                       for d in preview["diff"]):
        _err(errors, "preview_diff_invalid", "preview.diff")
        return refuse()
    rebuilt_request = {
        "schema": SCHEMA,
        "account_id": preview["account_id"],
        "usage": preview["usage"],
        "source_language": preview["source_language"],
        "target_language": preview["target_language"],
        "voice_mode": preview["voice_mode"],
        "segments": [{
            "id": d["id"], "start_ms": d["start_ms"],
            "end_ms": d["end_ms"], "speaker_id": d["speaker_id"],
            "text": d["source_text"],
        } for d in preview["diff"]],
        "models": preview["models"],
        "consents": preview["consent_bindings"],
        "stock_voice_map": preview["stock_voice_map"],
    }
    verdict = validate_request(rebuilt_request, now=now,
                               consent_verifier=consent_verifier,
                               stock_registry=stock_registry)
    errors.extend(verdict["errors"])
    if preview["target_segments"] != [{
            "id": d["id"], "start_ms": d["start_ms"],
            "end_ms": d["end_ms"], "speaker_id": d["speaker_id"],
            "text": d["target_text"]} for d in preview["diff"]]:
        _err(errors, "preview_target_incoherent", "preview")
    expected_direction = "rtl" if preview["target_language"] \
        in RTL_LANGUAGES else "ltr"
    if preview["direction"] != expected_direction:
        _err(errors, "preview_direction_incoherent", "preview")
    if isinstance(preview["target_language"], str) \
            and preview["target_language"] in LANGUAGES:
        ms_per_char = MS_PER_CHAR[preview["target_language"]]
        expected_flags = []
        for d in preview["diff"]:
            if not isinstance(d["target_text"], str) \
                    or not _is_int(d["start_ms"]) \
                    or not _is_int(d["end_ms"]):
                continue
            estimated = len(d["target_text"]) * ms_per_char
            slot = d["end_ms"] - d["start_ms"]
            seg_flags = []
            if estimated > slot * OVERFLOW_RATIO:
                seg_flags.append("timing_overflow_risk")
            elif estimated < slot * UNDERFILL_RATIO:
                seg_flags.append("timing_underfill")
            if d["estimated_ms"] != estimated or d["flags"] != seg_flags:
                _err(errors, "preview_estimate_incoherent", "preview.diff")
            expected_flags.extend(f"{d['id']}:{f}" for f in seg_flags)
        if preview["flags"] != expected_flags:
            _err(errors, "preview_flags_incoherent", "preview")
    expected_stats = {
        "segments": len(preview["diff"]),
        "speakers": len({d["speaker_id"] for d in preview["diff"]
                         if isinstance(d["speaker_id"], str)}),
        "overflow_risk_segments": sum(
            1 for d in preview["diff"]
            if isinstance(d["flags"], list)
            and "timing_overflow_risk" in d["flags"]),
    }
    if preview["stats"] != expected_stats:
        _err(errors, "preview_stats_incoherent", "preview")
    if errors:
        return refuse()

    plan = {
        "schema": PLAN_SCHEMA,
        "account_id": preview["account_id"],
        "usage": preview["usage"],
        "source_language": preview["source_language"],
        "target_language": preview["target_language"],
        "voice_mode": preview["voice_mode"],
        "direction": preview["direction"],
        "segments": copy.deepcopy(preview["target_segments"]),
        "flags": list(preview["flags"]),
        "preview_hash": actual,
        "synthesis": "not_executed",   # prototype pur : aucun TTS
        "audio": None,
    }
    return {"ok": True, "errors": [], "plan": plan}
