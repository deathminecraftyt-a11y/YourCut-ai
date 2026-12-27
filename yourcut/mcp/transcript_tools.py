"""Transcription + monitoring via MCP (lot wave50-13, 2026-12-27).

Un seul outil ``yourcut.transcript_update`` (129 -> 130, plafond dur)
regroupe les ids 551, 561, 562, 563, 566, 567, 568, 573, en
réutilisant la logique pure déjà testée du catalogue
(agent_063 monitoring, agent_064 locuteurs/sync, agent_065
recherche/édition texte, agent_066 traduction manuelle) appliquée
aux pistes de sous-titres réelles du bundle :

- ``monitoring_configure`` (551) : valide et persiste la config de
  monitoring dans ``settings.audio_monitoring`` (aucun appareil réel
  n'est piloté ici, limite honnête).
- ``speaker_separate`` (561) : une piste de sous-titres par
  intervenant (``cap_speaker_<id>``) + temps de parole.
- ``speaker_changes`` (562) : changements de locuteur (lecture du
  résultat, rien persisté).
- ``transcript_sync`` (563) : recalage affine depuis des ancres
  (source_ms -> target_ms), appliqué aux cues et mots de la piste.
- ``text_edit`` (566) : suppression de mots par indices -> coupes
  ripple appliquées aux cues/mots (resynchronisés), plan de coupes
  renvoyé pour la timeline vidéo.
- ``montage`` (567) : sélection de mots à garder -> même ripple sur
  le complément, plages gardées renvoyées.
- ``search`` (568) : recherche de phrase (casse/accents ignorés)
  -> plages de temps.
- ``translate_manual`` (573) : traductions humaines par caption_id
  -> piste cible par langue, timings inchangés.

Même patron que ``media_tools`` : validation métier complète avant
dépôt de la demande d'approbation, exécution unique après
approbation humaine locale, rejeu par ``idempotency_key``, révision
revérifiée à l'exécution, écriture atomique du bundle. Aucun chemin
libre en entrée ni en sortie. La diarisation/ASR (production des
segments étiquetés) reste un moteur séparé : ici on consomme les
cues/mots déjà présents dans le bundle.
"""
from __future__ import annotations

import copy
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from yourcut.catalogue.agent_063.audio_export_metering import monitoring_plan
from yourcut.catalogue.agent_064.transcript_logic import (
    Segment, fit_sync, separate_speakers, speaker_changes)
from yourcut.catalogue.agent_065.transcript_tools import (
    search_phrase, text_edit_plan)
from yourcut.catalogue.agent_066.subtitle_styles import manual_translation
from yourcut.core.read_tools import TICKS_PER_SECOND, ReadToolError, ReadTools
from yourcut.mcp.asset_import import _atomic_write_json
from yourcut.mcp.scopes import SCOPE_WRITE

__all__ = ["TRANSCRIPT_TOOL_SPECS", "TranscriptToolError",
           "call_transcript", "validate_transcript"]

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_OPERATIONS = ("monitoring_configure", "speaker_separate",
               "speaker_changes", "transcript_sync", "text_edit",
               "montage", "search", "translate_manual")
_MUTATING = frozenset(_OPERATIONS) - {"speaker_changes", "search"}


class TranscriptToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


TRANSCRIPT_TOOL_SPECS = [{
    "name": "yourcut.transcript_update",
    "description": (
        "Transcription et monitoring sur les sous-titres du projet. "
        "operation=monitoring_configure : config de monitoring audio "
        "validée et persistée (avertissement larsen si écoute "
        "d'entrée sans casque). speaker_separate : une piste par "
        "intervenant + temps de parole. speaker_changes : "
        "changements de locuteur. transcript_sync : recalage "
        "automatique depuis des ancres source_ms/target_ms. "
        "text_edit : supprimer des mots (indices) coupe et "
        "resynchronise les sous-titres (ripple). montage : garder "
        "seulement les mots choisis, même ripple. search : "
        "rechercher une phrase, renvoie les temps. "
        "translate_manual : appliquer des traductions humaines par "
        "caption_id dans une piste par langue, timings inchangés. "
        "Écriture approuvée ; speaker_changes/search ne modifient "
        "rien."),
    "scope": SCOPE_WRITE,
    "annotations": {"readOnlyHint": False, "destructiveHint": False,
                    "idempotentHint": True, "openWorldHint": False},
    "inputSchema": {"type": "object", "additionalProperties": False,
                    "required": ["project_id", "operation",
                                 "expected_revision",
                                 "idempotency_key"],
                    "properties": {
        "project_id": _p(_ID, "Identifiant du projet YourCut."),
        "operation": _p({"type": "string", "enum": list(_OPERATIONS)},
                        "Opération transcription/monitoring."),
        "track_id": _p(_ID, "Piste de sous-titres (défaut : la "
                             "première du projet)."),
        "output_device": _p({"type": "string", "maxLength": 120},
                            "monitoring_configure : sortie audio."),
        "input_device": _p({"type": "string", "maxLength": 120},
                           "monitoring_configure : entrée audio."),
        "sample_rate": _p({"type": "integer",
                           "enum": [44100, 48000, 88200, 96000]},
                          "monitoring_configure : fréquence."),
        "input_monitoring": _p({"type": "boolean"},
                               "monitoring_configure : écoute "
                               "d'entrée."),
        "headphones": _p({"type": "boolean"},
                         "monitoring_configure : casque utilisé."),
        "anchors": _p({"type": "array", "minItems": 2, "maxItems": 100,
                       "items": {"type": "object",
                                 "additionalProperties": False,
                                 "required": ["source_ms", "target_ms"],
                                 "properties": {
                                     "source_ms": {"type": "number",
                                                   "minimum": 0},
                                     "target_ms": {"type": "number",
                                                   "minimum": 0}}}},
                      "transcript_sync : ancres de recalage."),
        "delete_word_indices": _p(
            {"type": "array", "maxItems": 5000,
             "items": {"type": "integer", "minimum": 0}},
            "text_edit : indices des mots à supprimer (0-based, "
            "ordre des mots de la piste)."),
        "keep_word_indices": _p(
            {"type": "array", "maxItems": 5000,
             "items": {"type": "integer", "minimum": 0}},
            "montage : indices des mots à garder."),
        "query": _p({"type": "string", "minLength": 1, "maxLength": 200},
                    "search : phrase recherchée."),
        "translations": _p(
            {"type": "object", "maxProperties": 1000,
             "additionalProperties": {"type": "string",
                                      "minLength": 1,
                                      "maxLength": 2000}},
            "translate_manual : {caption_id: texte traduit}."),
        "target_language": _p(
            {"type": "string",
             "pattern": r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"},
            "translate_manual : langue cible (ex. en, en-CA)."),
        "expected_revision": _p(
            {"type": "integer", "minimum": 0},
            "Révision actuelle du projet ; si elle a changé, "
            "l'appel est refusé et il faut relire."),
        "idempotency_key": _p(
            {"type": "string", "minLength": 1, "maxLength": 256},
            "Clé unique de cette écriture."),
        "approval_request_id": _p(
            {"type": "string", "minLength": 1, "maxLength": 128},
            "Identifiant de demande d'approbation reçu au premier "
            "appel."),
    }},
    "outputSchema": {"type": "object", "additionalProperties": True},
}]
_BY_NAME = {s["name"]: s for s in TRANSCRIPT_TOOL_SPECS}


def _bundle(root: Path, project_id: str):
    try:
        return ReadTools(root)._project(project_id)
    except ReadToolError as exc:
        raise TranscriptToolError(exc.code, exc.message) from exc


def _track(doc: Mapping[str, Any], track_id: Any) -> dict:
    tracks = [t for t in doc.get("captions") or []
              if isinstance(t, dict)]
    if not tracks:
        raise TranscriptToolError(
            "captions_not_found",
            "Aucune piste de sous-titres dans le projet.")
    track = next((t for t in tracks if t.get("id") == track_id),
                 None) if track_id else tracks[0]
    if track is None:
        raise TranscriptToolError(
            "captions_not_found",
            f"Piste de sous-titres introuvable : {track_id}.")
    return track


def _ms(ticks: Any) -> int:
    return round((ticks or 0) / TICKS_PER_SECOND * 1000)


def _ticks(ms: float) -> int:
    return round(ms / 1000 * TICKS_PER_SECOND)


def _segments(track: Mapping[str, Any]) -> list[Segment]:
    segs = []
    for cue in track.get("cues") or []:
        if not isinstance(cue, dict) or not str(
                cue.get("text") or "").strip():
            continue
        segs.append(Segment(_ms(cue.get("start_ticks")) / 1000,
                            _ms(cue.get("end_ticks")) / 1000,
                            str(cue["text"]),
                            str(cue.get("speaker") or "S1")))
    if not segs:
        raise TranscriptToolError(
            "captions_not_found", "Piste sans cue exploitable.")
    return segs


def _words(track: Mapping[str, Any]) -> list[dict]:
    words = []
    for cue in track.get("cues") or []:
        for w in (cue.get("words") or []) if isinstance(cue, dict) \
                else []:
            if isinstance(w, dict) and str(w.get("text") or "").strip():
                words.append({"text": str(w["text"]),
                              "start_ms": _ms(w.get("start_ticks")),
                              "end_ms": _ms(w.get("end_ticks"))})
    if not words:
        raise TranscriptToolError(
            "words_not_found",
            "Aucun mot horodaté dans la piste : recherche/édition "
            "par texte impossible sans mots (captions_get "
            "include_words).")
    return words


def _ripple(track: dict, cuts: list[dict]) -> None:
    """Applique les coupes ripple aux cues/mots de la piste (en place)."""
    def mapped(ms: int) -> int:
        removed = sum(max(0, min(ms, c["end_ms"]) - c["start_ms"])
                      for c in cuts if ms > c["start_ms"])
        return ms - removed

    kept_cues = []
    for cue in track.get("cues") or []:
        if not isinstance(cue, dict):
            continue
        start, end = _ms(cue.get("start_ticks")), _ms(cue.get("end_ticks"))
        new_start, new_end = mapped(start), mapped(end)
        if new_end <= new_start:
            continue
        cue = copy.deepcopy(cue)
        cue["start_ticks"], cue["end_ticks"] = _ticks(new_start), \
            _ticks(new_end)
        if isinstance(cue.get("words"), list):
            kept_words = []
            for w in cue["words"]:
                ws, we = mapped(_ms(w.get("start_ticks"))), \
                    mapped(_ms(w.get("end_ticks")))
                if we > ws:
                    kept_words.append({**w, "start_ticks": _ticks(ws),
                                       "end_ticks": _ticks(we)})
            cue["words"] = kept_words
            if kept_words:
                cue["text"] = " ".join(
                    str(w.get("text") or "") for w in kept_words)
        kept_cues.append(cue)
    track["cues"] = kept_cues


def _compute(doc: dict, params: Mapping[str, Any]) -> dict:
    """Exécute l'opération sur ``doc`` (muté si écriture)."""
    op = params["operation"]
    if op == "monitoring_configure":
        plan = monitoring_plan(
            params.get("output_device"), params.get("input_device"),
            params.get("sample_rate") or 48000,
            bool(params.get("input_monitoring")),
            bool(params.get("headphones")))
        doc.setdefault("settings", {})["audio_monitoring"] = plan
        return {"monitoring": plan,
                "limite_fr": "Configuration persistée ; aucun "
                             "appareil réel piloté par ce serveur."}
    track = _track(doc, params.get("track_id"))
    if op == "speaker_changes":
        return {"track_id": track.get("id"),
                "changes": speaker_changes(_segments(track))}
    if op == "speaker_separate":
        grouped = separate_speakers(_segments(track))
        tracks = doc.setdefault("captions", [])
        speakers = {}
        for speaker, info in sorted(grouped.items()):
            track_id = f"cap_speaker_{speaker}"
            cues = [{"id": f"cue_{speaker}_{i + 1}",
                     "start_ticks": _ticks(s.start_s * 1000),
                     "end_ticks": _ticks(s.end_s * 1000),
                     "text": s.text, "speaker": speaker}
                    for i, s in enumerate(info["segments"])]
            existing = next((t for t in tracks
                             if t.get("id") == track_id), None)
            entry = {"id": track_id,
                     "language": track.get("language"),
                     "name": f"Intervenant {speaker}", "cues": cues}
            if existing is None:
                tracks.append(entry)
            else:
                existing.update(entry)
            speakers[speaker] = {"track_id": track_id,
                                 "speaking_s": info["speaking_s"],
                                 "segments": len(cues)}
        return {"source_track_id": track.get("id"),
                "speakers": speakers}
    if op == "transcript_sync":
        anchors = [(a["source_ms"], a["target_ms"])
                   for a in params["anchors"]]
        scale, offset_ms, max_err = fit_sync(anchors)
        for cue in track.get("cues") or []:
            for key in ("start_ticks", "end_ticks"):
                cue[key] = _ticks(max(
                    0.0, scale * _ms(cue.get(key)) + offset_ms))
            for w in cue.get("words") or []:
                for key in ("start_ticks", "end_ticks"):
                    w[key] = _ticks(max(
                        0.0, scale * _ms(w.get(key)) + offset_ms))
        return {"track_id": track.get("id"), "scale": scale,
                "offset_ms": offset_ms, "max_error_ms": max_err,
                "cues": len(track.get("cues") or [])}
    if op in ("text_edit", "montage"):
        words = _words(track)
        if op == "text_edit":
            delete = params["delete_word_indices"]
        else:
            keep = set(params["keep_word_indices"])
            if not keep or max(keep) >= len(words):
                raise ValueError("keep_word_indices hors limites")
            delete = [i for i in range(len(words)) if i not in keep]
        plan = text_edit_plan(words, delete)
        _ripple(track, plan["cuts"])
        return {"track_id": track.get("id"), "cuts": plan["cuts"],
                "removed_ms": plan["removed_ms"],
                "kept_words": plan["kept_words"],
                "cues_after": len(track.get("cues") or []),
                "limite_fr": "Sous-titres coupés/resynchronisés en "
                             "ripple ; appliquer les mêmes coupes à "
                             "la vidéo via le plan timeline."}
    if op == "search":
        return {"track_id": track.get("id"),
                "query": params["query"],
                "matches": search_phrase(_words(track),
                                         params["query"])}
    if op == "translate_manual":
        cues = [{"caption_id": cue.get("id"),
                 "start_ticks": cue.get("start_ticks"),
                 "end_ticks": cue.get("end_ticks"),
                 "text": cue.get("text"),
                 **({"speaker": cue["speaker"]}
                    if cue.get("speaker") else {})}
                for cue in track.get("cues") or []
                if isinstance(cue, dict) and cue.get("id")]
        translated = manual_translation(cues, params["translations"])
        lang = params["target_language"]
        track_id = "cap_" + re.sub(r"[^A-Za-z0-9_]", "_", lang)
        entry = {"id": track_id, "language": lang,
                 "name": f"Traduction manuelle {lang}",
                 "cues": [{"id": c["caption_id"],
                           "start_ticks": c["start_ticks"],
                           "end_ticks": c["end_ticks"],
                           "text": c["text"],
                           "translated_manually":
                               c["translated_manually"],
                           **({"speaker": c["speaker"]}
                              if "speaker" in c else {})}
                          for c in translated]}
        tracks = doc.setdefault("captions", [])
        existing = next((t for t in tracks if t.get("id") == track_id),
                        None)
        if existing is None:
            tracks.append(entry)
        else:
            existing.update(entry)
        return {"source_track_id": track.get("id"),
                "track_id": track_id, "language": lang,
                "translated": sum(1 for c in translated
                                  if c["translated_manually"]),
                "cues": len(translated)}
    raise TranscriptToolError("unknown_tool", f"Opération inconnue : {op}")


def validate_transcript(root: Path, name: str,
                        args: Mapping[str, Any]) -> dict:
    """Valide complètement (calcul sur copie) avant approbation."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise TranscriptToolError("unknown_tool",
                                  f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise TranscriptToolError(
            "invalid_argument",
            "Paramètre(s) non autorisé(s) : " + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            raise TranscriptToolError(
                "invalid_argument", f"Paramètre requis manquant : {req}")
    op = args["operation"]
    if op not in _OPERATIONS:
        raise TranscriptToolError("invalid_argument",
                                  f"operation inconnue : {op}")
    needed = {"monitoring_configure": ("output_device",),
              "transcript_sync": ("anchors",),
              "text_edit": ("delete_word_indices",),
              "montage": ("keep_word_indices",),
              "search": ("query",),
              "translate_manual": ("translations", "target_language")}
    for req in needed.get(op, ()):
        if args.get(req) is None:
            raise TranscriptToolError(
                "invalid_argument",
                f"{op} : paramètre requis manquant : {req}")
    bundle = _bundle(Path(root), str(args["project_id"]))
    if args["expected_revision"] != bundle.doc.get("revision"):
        raise TranscriptToolError(
            "revision_conflict",
            f"Révision attendue {args['expected_revision']}, "
            f"révision actuelle {bundle.doc.get('revision')} : relis "
            "le projet (yourcut.project_get) puis réessaie.")
    params = {k: copy.deepcopy(v) for k, v in args.items()
              if k not in ("approval_request_id",)}
    try:
        _compute(copy.deepcopy(bundle.doc), params)
    except TranscriptToolError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise TranscriptToolError("invalid_argument", str(exc)) from exc
    return params


def call_transcript(root: Path, name: str,
                    params: Mapping[str, Any]) -> dict:
    if name not in _BY_NAME:
        raise TranscriptToolError("unknown_tool",
                                  f"Outil inconnu : {name}")
    with _LOCK:
        bundle = _bundle(Path(root), str(params["project_id"]))
        if params["expected_revision"] != bundle.doc.get("revision"):
            raise TranscriptToolError(
                "revision_conflict",
                "Le projet a changé depuis la demande : relis "
                "(yourcut.project_get) puis réessaie.")
        doc = copy.deepcopy(bundle.doc)
        try:
            result = _compute(doc, params)
        except TranscriptToolError:
            raise
        except (ValueError, KeyError, TypeError) as exc:
            raise TranscriptToolError("invalid_argument",
                                      str(exc)) from exc
        revision = bundle.doc.get("revision")
        if params["operation"] in _MUTATING:
            revision = revision + 1 if isinstance(revision, int) \
                else revision
            doc["revision"] = revision
            history = doc.get("history")
            if isinstance(history, dict):
                operations = history.get("operations")
                if not isinstance(operations, list):
                    operations = []
                    history["operations"] = operations
                operations.append({
                    "id": f"op_transcript_{params['operation']}_"
                          f"{revision}",
                    "revision_after": revision,
                    "label": f"Transcription {params['operation']}",
                    "created_at": datetime.now(
                        timezone.utc).isoformat()})
            _atomic_write_json(bundle.root / "yourcut.json", doc)
        return {"project_id": bundle.project_id,
                "operation": params["operation"],
                "revision": revision, **result}
