"""Contrat pur « sous-titres traduction IA » (simulation) — YourCut AI.

Aucune I/O, aucun réseau, **aucun modèle réel** : ce module fige le
contrat que le futur moteur séparé (catalogue 1320, id 572,
``yourcut.captions_translate``) devra respecter. La traduction elle-même
arrive de l'extérieur sous forme de *candidat* injecté (un faux dans les
tests) ; ici on valide, on produit un **aperçu obligatoire** hashé, et
on n'« applique » que cet aperçu exact, approuvé par son hash.

Décisions de contrat (détail : ``docs/catalogue/captions-translate-sim.md``) :

- **Segments monotones** : ids uniques, ordre stable, ``end > start``,
  segment suivant ``start >= end`` précédent (trou et contact permis,
  chevauchement refusé). Le candidat ne peut ni réordonner, ni ajouter,
  ni retirer, ni retimer un segment : alignement 1-1 par id, timings
  inchangés à la milliseconde.
- **Langue cible fermée** : liste close de codes exacts, aucune forme
  libre (``EN``, ``en-US``, ``english`` refusés, pas de normalisation
  silencieuse). Source fermée aussi, cible != source.
- **Licence modèle fail-closed** : allowlist SPDX permissive seulement.
  Toute licence inconnue, non commerciale (ex. CC-BY-NC, cas NLLB) ou
  copyleft est refusée ici — un moteur copyleft irait en processus
  séparé après décision explicite, jamais par défaut. Attribution
  exigée quand la licence l'exige (CC-BY).
- **Refus fail-closed** : schéma strict (champ inconnu = refus), types
  stricts (booléen/float/chaîne là où un int est attendu = refus),
  aucun résultat partiel : une erreur => ``ok=False``, sortie ``None``.
- Texte : NFC, aucun caractère de contrôle ni override bidi
  (U+202A–202E, U+2066–2069 : injection d'affichage), placeholders
  ``{nom}`` et nombres de la source préservés dans la cible.
"""
from __future__ import annotations

import copy
from collections import Counter
import hashlib
import json
import re
import unicodedata

SCHEMA = "yourcut.captions-translate-sim/1"
PREVIEW_SCHEMA = "yourcut.captions-translate-preview/1"

# Langues fermées : codes exacts uniquement. Élargir = décision explicite
# (nouvelle langue => QA lecture/RTL/script avant ajout), pas un champ libre.
LANGUAGES = frozenset({
    "ar", "de", "en", "es", "fr", "it", "ja", "ko", "nl", "pt", "zh",
})
RTL_LANGUAGES = frozenset({"ar"})

# Allowlist licence modèle : SPDX -> attribution exigée ou non.
# Refusés par construction (fail-closed) : CC-BY-NC-* (non commercial,
# incompatible monétisation YourCut), GPL/AGPL (moteur séparé seulement
# après décision), "proprietary", licence absente/inconnue.
ALLOWED_LICENCES = {
    "MIT": False,
    "Apache-2.0": False,
    "BSD-2-Clause": False,
    "BSD-3-Clause": False,
    "CC-BY-4.0": True,
}

MAX_SEGMENTS = 600
MAX_SEGMENT_MS = 7_000
MIN_SEGMENT_MS = 400
MAX_TRACK_END_MS = 3_600_000        # 1 h : au-delà, découper en jobs
MAX_TEXT_CHARS = 160
MAX_MODEL_ID_CHARS = 80
MAX_CPS = 21.0                      # signalé, pas refusé
EXPANSION_FLAG_RATIO = 1.6          # signalé, pas refusé

_REQUEST_FIELDS = {"schema", "source_language", "target_language",
                   "model", "segments"}
_MODEL_FIELDS = {"model_id", "licence_spdx", "commercial_use",
                 "attribution_text", "licence_source"}
_SEGMENT_FIELDS = {"id", "start_ms", "end_ms", "text"}
_CANDIDATE_FIELDS = {"segments"}
_CANDIDATE_SEGMENT_FIELDS = {"id", "start_ms", "end_ms", "text"}
_PREVIEW_FIELDS = {"schema", "source_language", "target_language",
                   "model_id", "licence_spdx", "attribution_text",
                   "direction", "diff", "target_segments", "flags",
                   "stats", "preview_hash"}

_SEGMENT_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,79}$")
_PLACEHOLDER = re.compile(r"\{[A-Za-z0-9_]+\}")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_FORBIDDEN_TEXT = re.compile(
    r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufeff]")
# Scripts attendus par langue cible (signalement seulement : un nom
# propre latin dans une cible arabe reste légitime).
_EXPECTED_SCRIPT = {
    "ar": re.compile(r"[\u0600-\u06ff\u0750-\u077f]"),
    "ja": re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]"),
    "ko": re.compile(r"[\uac00-\ud7af]"),
    "zh": re.compile(r"[\u4e00-\u9fff]"),
}


def _err(errors: list, code: str, where: str) -> None:
    errors.append({"code": code, "where": where})


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_text(errors: list, text, where: str) -> bool:
    """Texte de segment valide ? Ajoute les erreurs, retourne ok local."""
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
    if _FORBIDDEN_TEXT.search(text):
        _err(errors, "text_forbidden_chars", where)
        ok = False
    if text != text.strip():
        _err(errors, "text_outer_whitespace", where)
        ok = False
    return ok


def _validate_segments(errors: list, segments, where: str) -> None:
    """Monotonie + bornes d'une liste de segments source."""
    if not isinstance(segments, list):
        _err(errors, "segments_not_list", where)
        return
    if not segments:
        _err(errors, "segments_empty", where)
        return
    if len(segments) > MAX_SEGMENTS:
        _err(errors, "too_many_segments", where)
        return
    seen_ids: set = set()
    prev_end = None
    for i, seg in enumerate(segments):
        at = f"{where}[{i}]"
        if not isinstance(seg, dict):
            _err(errors, "segment_not_dict", at)
            continue
        if set(seg) != _SEGMENT_FIELDS:
            _err(errors, "segment_fields_invalid", at)
            continue
        seg_id = seg["id"]
        if not isinstance(seg_id, str) or not _SEGMENT_ID.match(seg_id):
            _err(errors, "segment_id_invalid", at)
        elif seg_id in seen_ids:
            _err(errors, "segment_id_duplicate", at)
        else:
            seen_ids.add(seg_id)
        start, end = seg["start_ms"], seg["end_ms"]
        if not _is_int(start) or not _is_int(end):
            _err(errors, "segment_time_not_int_ms", at)
            continue
        if start < 0 or end > MAX_TRACK_END_MS:
            _err(errors, "segment_time_out_of_range", at)
        if end <= start:
            _err(errors, "segment_end_not_after_start", at)
        elif end - start < MIN_SEGMENT_MS:
            _err(errors, "segment_too_short", at)
        elif end - start > MAX_SEGMENT_MS:
            _err(errors, "segment_too_long", at)
        if prev_end is not None and start < prev_end:
            _err(errors, "segments_not_monotone", at)
        prev_end = max(prev_end or 0, end)
        _check_text(errors, seg["text"], at)


def _validate_model(errors: list, model) -> None:
    """Gate licence : allowlist SPDX, usage commercial, attribution."""
    if not isinstance(model, dict):
        _err(errors, "model_not_dict", "model")
        return
    if set(model) != _MODEL_FIELDS:
        _err(errors, "model_fields_invalid", "model")
        return
    model_id = model["model_id"]
    if (not isinstance(model_id, str)
            or not _MODEL_ID.match(model_id) or ".." in model_id):
        _err(errors, "model_id_invalid", "model")
    licence = model["licence_spdx"]
    if licence not in ALLOWED_LICENCES:
        # Inconnue, NC, copyleft, propriétaire : même refus, fail-closed.
        _err(errors, "licence_not_allowed", "model")
    if model["commercial_use"] is not True:
        _err(errors, "licence_commercial_use_required", "model")
    attribution = model["attribution_text"]
    if ALLOWED_LICENCES.get(licence) is True:
        if not isinstance(attribution, str) or not attribution.strip():
            _err(errors, "licence_attribution_required", "model")
    elif attribution is not None and (
            not isinstance(attribution, str) or len(attribution) > 500
            or _FORBIDDEN_TEXT.search(attribution)):
        _err(errors, "licence_attribution_invalid", "model")
    source = model["licence_source"]
    if (not isinstance(source, str) or not source.strip()
            or len(source) > 500 or _FORBIDDEN_TEXT.search(source)):
        # Référence de preuve licence obligatoire (jamais fetchée ici).
        _err(errors, "licence_source_required", "model")


def validate_request(request) -> dict:
    """Valide une demande de traduction. Rapport, jamais d'exception."""
    errors: list = []
    flags: list = []
    if not isinstance(request, dict):
        _err(errors, "request_not_dict", "request")
        return {"ok": False, "errors": errors, "flags": flags, "stats": {}}
    if set(request) != _REQUEST_FIELDS:
        _err(errors, "request_fields_invalid", "request")
        return {"ok": False, "errors": errors, "flags": flags, "stats": {}}
    if request["schema"] != SCHEMA:
        _err(errors, "schema_invalid", "request")
    source, target = request["source_language"], request["target_language"]
    if source not in LANGUAGES:
        _err(errors, "source_language_not_allowed", "request")
    if target not in LANGUAGES:
        _err(errors, "target_language_not_allowed", "request")
    if source == target and source in LANGUAGES:
        _err(errors, "target_equals_source", "request")
    _validate_model(errors, request["model"])
    _validate_segments(errors, request["segments"], "segments")
    segments = request["segments"]
    stats = {}
    if isinstance(segments, list) and segments:
        stats = {"segments": len(segments)}
        if all(isinstance(s, dict) and _is_int(s.get("end_ms"))
               for s in segments):
            stats["track_end_ms"] = max(s["end_ms"] for s in segments)
    return {"ok": not errors, "errors": errors, "flags": flags,
            "stats": stats}


def _canonical_hash(payload: dict) -> str:
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def build_preview(request, candidate) -> dict:
    """Aperçu obligatoire : diff source->cible + hash, ou refus total.

    ``candidate`` = sortie (simulée) du futur moteur :
    ``{"segments": [{id, start_ms, end_ms, text}, ...]}`` alignée 1-1
    sur la source, mêmes ids, même ordre, mêmes timings. Toute
    divergence est un refus, jamais une réparation silencieuse.
    """
    report = validate_request(request)
    errors, flags = list(report["errors"]), list(report["flags"])
    if not report["ok"]:
        return {"ok": False, "errors": errors, "flags": flags,
                "preview": None}
    if not isinstance(candidate, dict) or set(candidate) != _CANDIDATE_FIELDS:
        _err(errors, "candidate_fields_invalid", "candidate")
        return {"ok": False, "errors": errors, "flags": flags,
                "preview": None}
    cand_segments = candidate["segments"]
    source_segments = request["segments"]
    if not isinstance(cand_segments, list):
        _err(errors, "candidate_segments_not_list", "candidate")
        return {"ok": False, "errors": errors, "flags": flags,
                "preview": None}
    if len(cand_segments) != len(source_segments):
        _err(errors, "candidate_segment_count_mismatch", "candidate")
        return {"ok": False, "errors": errors, "flags": flags,
                "preview": None}

    target = request["target_language"]
    diff, target_segments = [], []
    total_source_chars = total_target_chars = 0
    for i, (src, cand) in enumerate(zip(source_segments, cand_segments)):
        at = f"candidate.segments[{i}]"
        if not isinstance(cand, dict) or set(cand) != _CANDIDATE_SEGMENT_FIELDS:
            _err(errors, "candidate_segment_fields_invalid", at)
            continue
        if cand["id"] != src["id"]:
            _err(errors, "candidate_id_mismatch", at)
        if cand["start_ms"] != src["start_ms"] or cand["end_ms"] != src["end_ms"]:
            _err(errors, "candidate_timing_changed", at)
        if not _check_text(errors, cand["text"], at):
            continue
        text = cand["text"]
        # Placeholders et nombres : perte = refus (sens/données perdus).
        if (Counter(_PLACEHOLDER.findall(src["text"]))
                != Counter(_PLACEHOLDER.findall(text))):
            _err(errors, "placeholder_lost", at)
        if (Counter(_NUMBER.findall(src["text"]))
                != Counter(_NUMBER.findall(text))):
            _err(errors, "number_lost", at)
        if text == src["text"] and any(c.isalpha() for c in text):
            flags.append({"code": "target_equals_source_text",
                          "where": at})
        duration_s = (src["end_ms"] - src["start_ms"]) / 1000.0
        cps = len(text) / duration_s
        if cps > MAX_CPS:
            flags.append({"code": "high_cps", "where": at,
                          "cps": round(cps, 1)})
        if len(text) > EXPANSION_FLAG_RATIO * max(1, len(src["text"])):
            flags.append({"code": "text_expansion_high", "where": at})
        script = _EXPECTED_SCRIPT.get(target)
        if script is not None and not script.search(text):
            flags.append({"code": "target_script_mismatch", "where": at})
        total_source_chars += len(src["text"])
        total_target_chars += len(text)
        diff.append({"id": src["id"], "start_ms": src["start_ms"],
                     "end_ms": src["end_ms"], "source_text": src["text"],
                     "target_text": text})
        target_segments.append({"id": src["id"],
                                "start_ms": src["start_ms"],
                                "end_ms": src["end_ms"], "text": text})
    if errors:
        return {"ok": False, "errors": errors, "flags": flags,
                "preview": None}

    model = request["model"]
    preview = {
        "schema": PREVIEW_SCHEMA,
        "source_language": request["source_language"],
        "target_language": target,
        "model_id": model["model_id"],
        "licence_spdx": model["licence_spdx"],
        "attribution_text": model["attribution_text"],
        "direction": "rtl" if target in RTL_LANGUAGES else "ltr",
        "diff": diff,
        "target_segments": target_segments,
        "flags": flags,
        "stats": {
            "segments": len(diff),
            "source_chars": total_source_chars,
            "target_chars": total_target_chars,
        },
    }
    preview["preview_hash"] = _canonical_hash(preview)
    return {"ok": True, "errors": [], "flags": flags, "preview": preview}


def apply_preview(preview, approved_hash) -> dict:
    """Applique l'aperçu approuvé — et lui seul.

    Le hash est recalculé sur le contenu reçu : un aperçu modifié après
    approbation (texte, timing, langue, licence) est refusé. Sans hash
    approuvé exact, rien n'est produit (fail-closed).
    """
    errors: list = []
    if not isinstance(preview, dict) or set(preview) != _PREVIEW_FIELDS:
        _err(errors, "preview_fields_invalid", "preview")
        return {"ok": False, "errors": errors, "track": None}
    if preview["schema"] != PREVIEW_SCHEMA:
        _err(errors, "preview_schema_invalid", "preview")
        return {"ok": False, "errors": errors, "track": None}
    payload = {k: v for k, v in preview.items() if k != "preview_hash"}
    try:
        recomputed = _canonical_hash(payload)
    except (TypeError, ValueError):
        _err(errors, "preview_not_serializable", "preview")
        return {"ok": False, "errors": errors, "track": None}
    if preview["preview_hash"] != recomputed:
        _err(errors, "preview_hash_mismatch_tampered", "preview")
        return {"ok": False, "errors": errors, "track": None}
    if not isinstance(approved_hash, str) or approved_hash != recomputed:
        _err(errors, "preview_not_approved", "preview")
        return {"ok": False, "errors": errors, "track": None}
    # Re-valider la piste cible avant de la livrer (défense en profondeur :
    # un hash cohérent sur un contenu invalide ne doit pas passer).
    seg_errors: list = []
    _validate_segments(seg_errors, preview["target_segments"],
                       "target_segments")
    if preview["target_language"] not in LANGUAGES:
        _err(seg_errors, "target_language_not_allowed", "preview")
    if preview["source_language"] not in LANGUAGES:
        _err(seg_errors, "source_language_not_allowed", "preview")
    if preview["source_language"] == preview["target_language"]:
        _err(seg_errors, "target_equals_source", "preview")
    expected_direction = ("rtl" if preview["target_language"]
                          in RTL_LANGUAGES else "ltr")
    if preview["direction"] != expected_direction:
        _err(seg_errors, "direction_inconsistent", "preview")
    if preview["licence_spdx"] not in ALLOWED_LICENCES:
        _err(seg_errors, "licence_not_allowed", "preview")
    elif ALLOWED_LICENCES[preview["licence_spdx"]] and not (
            isinstance(preview["attribution_text"], str)
            and preview["attribution_text"].strip()):
        _err(seg_errors, "licence_attribution_required", "preview")
    if not isinstance(preview["model_id"], str) or not _MODEL_ID.match(
            preview["model_id"]):
        _err(seg_errors, "model_id_invalid", "preview")
    diff, targets = preview["diff"], preview["target_segments"]
    if not isinstance(diff, list) or not isinstance(targets, list) or \
            len(diff) != len(targets) or any(
                not isinstance(d, dict) or not isinstance(t, dict)
                or d.get("id") != t.get("id")
                or d.get("start_ms") != t.get("start_ms")
                or d.get("end_ms") != t.get("end_ms")
                or d.get("target_text") != t.get("text")
                for d, t in zip(diff, targets)):
        _err(seg_errors, "preview_diff_inconsistent", "preview")
    if seg_errors:
        return {"ok": False, "errors": seg_errors, "track": None}
    track = {
        "schema": SCHEMA,
        "language": preview["target_language"],
        "direction": preview["direction"],
        "model_id": preview["model_id"],
        "licence_spdx": preview["licence_spdx"],
        "attribution_text": preview["attribution_text"],
        "segments": copy.deepcopy(preview["target_segments"]),
    }
    return {"ok": True, "errors": [], "track": track}
