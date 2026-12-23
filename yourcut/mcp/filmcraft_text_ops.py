"""FilmCraft titres/keyframes/texte/captions — vague 2, agent 06.

Module disjoint (nouveau) : aucun fichier partagé touché
(``registry*``, ``scopes``, ``server``, manifeste, ``PROGRESS``,
``core/operations``, ``read_tools``, ``jobs_render``). Branchement
MCP/CLI = coordinateur.

Manques prouvés (rapport agent-12 du 2026-12-23 + exécution ce jour)
traités ici, sans doublon avec l'existant :

1. Pas de ``text_get`` dédié : ``texts_get``/``text_get`` relisent la
   section ``texts`` du bundle, validée par le vrai parseur de rendu
   (``title_render.parse_bundle_texts``), filtrée/paginée, en ms.
   (``timeline_get`` renvoie les textes bruts depuis le lot A ;
   ceci est la lecture typée dédiée demandée par l'agent-12.)
2. Pas d'application en lot de l'artefact captions :
   ``captions_artifact_operations`` convertit un artefact
   ``yourcut.captions/1`` (sortie réelle de
   ``yourcut/captions/captions_job.py``, skill ``captions``) en lot
   ``caption.set`` applicable par le plan approuvé existant.
   Refus si QA non propre (warnings zone sûre, overlaps, safe_zone
   faux, encre > 68 %) : le skill exige zéro warning.
3. Validation croisée absente de ``core.operations`` (prouvé par
   exécution) : ``opacity=0`` accepté puis refusé au rendu
   (borne rendu [0,05 ; 1]), champs ``pop_*``/``reveal_frames``/
   ``opacity`` sans le ``reveal`` correspondant acceptés puis
   silencieusement ignorés au rendu, chevauchement de captions
   accepté (seuls clips/textes sont vérifiés), keyframes
   ``scale=9`` × 100 points acceptés alors que le rendu local
   refuse scale > 4 et > 64 points/propriété.
   ``validate_text_operation``, ``validate_caption_operations`` et
   ``validate_keyframe_operations`` refusent ces cas AVANT le plan,
   avec les bornes importées des modules réels (aucun enum recopié).

Aucun faux succès : toute entrée illisible ou incohérente lève
``TextOpsError`` (code stable), jamais de troncature/arrondi
silencieux — la seule conversion est ticks/secondes -> ms entier
de ``caption.set``, arrondie au plus proche et revérifiée
(chevauchement après conversion = refus).
"""

from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

from yourcut.core.operations import (
    KEYFRAME_RENDERED_PROPERTIES, MAX_OPERATIONS, Operation,
    OperationValidationError)
from yourcut.mcp.keyframe_render import MAX_RENDER_SCALE
from yourcut.mcp.title_render import (
    TITLE_POSITIONS, TitleRenderError, parse_bundle_texts)

TICKS_PER_SECOND = 254_016_000_000
_TICKS_PER_MS = TICKS_PER_SECOND // 1000
# Bornes du rendu réel (title_render / keyframe_render), pas du core.
_MIN_RENDER_OPACITY = 0.05
_MAX_KEYFRAME_POINTS = 64          # keyframe_render._MAX_POINTS
_MAX_CAPTION_INK_PCT = 68.0        # skill captions : largeur max 68 %
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_POP_FIELDS = ("pop_frames", "pop_scale", "pop_overshoot", "pop_easing")


class TextOpsError(ValueError):
    """Refus explicite typé : ``code`` stable, message FR."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _bad(message: str) -> TextOpsError:
    return TextOpsError("invalid_text_op", message)


# ----------------------------------------------------------------------
# 1. Lecture dédiée des titres (text_get)
# ----------------------------------------------------------------------

def texts_get(doc: Mapping[str, Any], *, track_id: str | None = None,
              position: str | None = None,
              limit: int = 100) -> dict[str, Any]:
    """Section ``texts`` du bundle -> titres typés validés (ms).

    Validation = celle du rendu (``parse_bundle_texts``) : un bundle
    que le rendu refuserait (chevauchement même position, template
    hors catalogue, opacity hors [0,05 ; 1]…) est refusé ici aussi,
    explicitement, plutôt que renvoyé comme sain. Ids dupliqués
    refusés (le parseur de rendu ne les voit pas).
    """
    if not isinstance(doc, Mapping):
        raise _bad("document bundle illisible : objet requis")
    if position is not None and position not in TITLE_POSITIONS:
        raise _bad(f"position inconnue : {position!r} "
                   f"(autorisées : {sorted(TITLE_POSITIONS)})")
    if isinstance(limit, bool) or not isinstance(limit, int) \
            or not 1 <= limit <= 1000:
        raise _bad(f"limit entier [1, 1000] requis : {limit!r}")
    raw = doc.get("texts") or []
    if not isinstance(raw, list):
        raise _bad("texts : liste requise")
    tracks: dict[str, Any] = {}
    for entry in raw:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            if entry["id"] in tracks:
                raise _bad(f"texts : id dupliqué {entry['id']!r}")
            tracks[entry["id"]] = entry.get("track")
    try:
        cues = parse_bundle_texts(doc, TICKS_PER_SECOND)
    except TitleRenderError as exc:
        raise TextOpsError(exc.code, exc.message) from None
    out = []
    for cue in cues:
        track = tracks.get(cue.text_id)
        if track_id is not None and track != track_id:
            continue
        if position is not None and cue.position != position:
            continue
        item: dict[str, Any] = {
            "text_id": cue.text_id, "track_id": track,
            "start_ms": round(cue.start_s * 1000),
            "end_ms": round(cue.end_s * 1000),
            "text": cue.text, "position": cue.position,
        }
        if cue.template is not None:
            item["template_id"] = cue.template
        if cue.reveal is not None:
            item["reveal"] = cue.reveal
            if cue.reveal == "word_by_word":
                item["reveal_frames"] = cue.reveal_frames
            else:
                item.update(pop_frames=cue.pop_frames,
                            pop_scale=cue.pop_scale,
                            pop_overshoot=cue.pop_overshoot,
                            pop_easing=cue.pop_easing)
            item["opacity"] = cue.opacity
        # Vague 26 : style relu tel que posé (défauts omis).
        if cue.letter_spacing_px:
            item["letter_spacing_px"] = cue.letter_spacing_px
        if cue.text_align != "center":
            item["text_align"] = cue.text_align
        if cue.text_color != "white":
            item["text_color"] = cue.text_color
        if cue.stroke_width_px:
            item["stroke_width_px"] = cue.stroke_width_px
        if cue.shadow_depth_px:
            item["shadow_depth_px"] = cue.shadow_depth_px
        if cue.glow_strength:
            item["glow_strength"] = cue.glow_strength
        # Vague 27 : police/taille/graisse relues (défauts omis).
        if cue.font_family != "sans":
            item["font_family"] = cue.font_family
        if cue.font_size_px:
            item["font_size_px"] = cue.font_size_px
        if cue.font_weight != "bold":
            item["font_weight"] = cue.font_weight
        # Vague 28 : espacement lignes/dégradé/reflet relus.
        if cue.line_spacing_px:
            item["line_spacing_px"] = cue.line_spacing_px
        if cue.text_gradient != "off":
            item["text_gradient"] = cue.text_gradient
        if cue.reflection_strength:
            item["reflection_strength"] = cue.reflection_strength
        out.append(item)
    return {"texts": out[:limit], "total": len(out),
            "limit": limit, "truncated": len(out) > limit}


def text_get(doc: Mapping[str, Any], text_id: str) -> dict[str, Any]:
    """Un titre par id ; absent = refus explicite, pas ``None`` muet."""
    for item in texts_get(doc, limit=1000)["texts"]:
        if item["text_id"] == text_id:
            return item
    raise TextOpsError("text_not_found", f"texte introuvable : {text_id}")


# ----------------------------------------------------------------------
# 2. Validation croisée text.set / caption.set / keyframe.set
# ----------------------------------------------------------------------

def validate_text_operation(params: Mapping[str, Any]) -> Operation:
    """``text.set`` validée core + cohérence reveal/rendu.

    Refuse ce que le core accepte mais que le rendu refuse ou ignore
    en silence : ``opacity`` < 0,05, ``pop_*`` sans ``reveal="pop"``,
    ``reveal_frames`` sans ``reveal="word_by_word"``, ``opacity``
    sans reveal (le style fixe 0,82 l'écraserait).
    """
    if not isinstance(params, Mapping):
        raise _bad("text.set : params objet requis")
    reveal = params.get("reveal")
    stray_pop = [f for f in _POP_FIELDS if f in params]
    if stray_pop and reveal != "pop":
        raise _bad(f"text.set : {stray_pop} exige reveal='pop' "
                   f"(reveal={reveal!r}) ; sinon ignoré au rendu")
    if "reveal_frames" in params and reveal != "word_by_word":
        raise _bad("text.set : reveal_frames exige "
                   f"reveal='word_by_word' (reveal={reveal!r})")
    if "opacity" in params:
        if reveal is None:
            raise _bad("text.set : opacity sans reveal serait écrasée "
                       "par le style fixe du rendu (0,82) ; poser "
                       "reveal='pop' ou 'word_by_word'")
        opacity = params["opacity"]
        if isinstance(opacity, bool) \
                or not isinstance(opacity, (int, float)) \
                or not math.isfinite(opacity) \
                or opacity < _MIN_RENDER_OPACITY:
            raise _bad(f"text.set : opacity {opacity!r} sous la borne "
                       f"rendu {_MIN_RENDER_OPACITY} (refusée au rendu)")
    try:
        return Operation("text.set", dict(params))
    except OperationValidationError as exc:
        raise _bad(str(exc)) from None


def check_text_overlaps(existing: Mapping[str, Mapping[str, Any]],
                        params: Mapping[str, Any]) -> None:
    """Refuse un titre chevauchant l'existant (état core, ms).

    Deux règles réelles : même piste (core ``_validate_texts``) et
    même position quelle que soit la piste (rendu ASS). L'upsert du
    même ``text_id`` est exclu (il se remplace lui-même).
    """
    start, end = params.get("start_ms"), params.get("end_ms")
    if not isinstance(start, int) or not isinstance(end, int):
        raise _bad("check_text_overlaps : start_ms/end_ms entiers requis")
    position = params.get("position", "center")
    for tid, entry in existing.items():
        if tid == params.get("text_id"):
            continue
        if start < entry["end_ms"] and entry["start_ms"] < end:
            if entry.get("track_id") == params.get("track_id"):
                raise _bad(f"text.set : chevauche {tid} sur la piste "
                           f"{params.get('track_id')}")
            if entry.get("position", "center") == position:
                raise _bad(f"text.set : chevauche {tid} à la position "
                           f"{position} (refusé au rendu ASS)")


def _caption_op(caption_id: Any, start_ms: Any, end_ms: Any,
                text: Any) -> Operation:
    if isinstance(text, str) and ("{" in text or "}" in text
                                  or "-->" in text
                                  or any(ord(c) < 32 for c in text)):
        raise _bad(f"caption {caption_id} : markup ASS/flèche/contrôle "
                   "interdit (texte = donnée, jamais du markup)")
    try:
        return Operation("caption.set", {
            "caption_id": caption_id, "start_ms": start_ms,
            "end_ms": end_ms, "text": text})
    except OperationValidationError as exc:
        raise _bad(str(exc)) from None


def validate_caption_operations(
        cues: Sequence[Mapping[str, Any]]) -> list[Operation]:
    """Lot ``caption.set`` : ids uniques, aucun chevauchement.

    Le core accepte des captions chevauchantes (prouvé) ; l'écran,
    lui, ne peut en montrer qu'une. Adjacence (fin = début suivant)
    autorisée, comme le chunking du skill.
    """
    if not isinstance(cues, (list, tuple)) or not cues:
        raise _bad("captions : liste non vide requise")
    if len(cues) > MAX_OPERATIONS:
        raise _bad(f"captions : {len(cues)} cues > lot max "
                   f"{MAX_OPERATIONS}")
    ops, seen = [], set()
    for cue in cues:
        if not isinstance(cue, Mapping):
            raise _bad("captions : chaque cue doit être un objet")
        cid = cue.get("caption_id")
        if cid in seen:
            raise _bad(f"captions : caption_id dupliqué {cid!r}")
        seen.add(cid)
        ops.append(_caption_op(cid, cue.get("start_ms"),
                               cue.get("end_ms"), cue.get("text")))
    ordered = sorted(ops, key=lambda o: (o.params["start_ms"],
                                         o.params["end_ms"]))
    for prev, cur in zip(ordered, ordered[1:]):
        if cur.params["start_ms"] < prev.params["end_ms"]:
            raise _bad("captions chevauchantes : "
                       f"{prev.params['caption_id']} finit à "
                       f"{prev.params['end_ms']} ms, "
                       f"{cur.params['caption_id']} commence à "
                       f"{cur.params['start_ms']} ms")
    return ops


def validate_keyframe_operations(
        points: Sequence[Mapping[str, Any]], *, effect_id: str,
        clip_id: str, clip_duration_ms: int) -> list[Operation]:
    """Lot ``keyframe.set`` borné comme le rendu local réel.

    En plus du core (propriété rendue, bornes valeur, précision
    milli) : ``at_ms`` dans le clip, pas de doublon
    (propriété, at_ms), ≤ 64 points/propriété et scale ≤ 4
    (``keyframe_render``), refusés ici plutôt qu'au rendu.
    """
    if isinstance(clip_duration_ms, bool) \
            or not isinstance(clip_duration_ms, int) \
            or clip_duration_ms <= 0:
        raise _bad(f"clip_duration_ms entier > 0 requis : "
                   f"{clip_duration_ms!r}")
    if not isinstance(points, (list, tuple)) or not points:
        raise _bad("keyframes : liste non vide requise")
    if len(points) > MAX_OPERATIONS:
        raise _bad(f"keyframes : {len(points)} points > lot max "
                   f"{MAX_OPERATIONS}")
    ops, seen, per_property = [], set(), {}
    for point in points:
        if not isinstance(point, Mapping):
            raise _bad("keyframes : chaque point doit être un objet")
        unknown = set(point) - {"property", "at_ms", "value",
                                "interpolation"}
        if unknown:
            raise _bad(f"keyframe : champs inconnus {sorted(unknown)}")
        prop, at_ms = point.get("property"), point.get("at_ms")
        if prop not in KEYFRAME_RENDERED_PROPERTIES:
            raise _bad(f"keyframe : propriété {prop!r} non rendue "
                       f"localement (rendues : "
                       f"{sorted(KEYFRAME_RENDERED_PROPERTIES)})")
        if isinstance(at_ms, bool) or not isinstance(at_ms, int) \
                or not 0 <= at_ms <= clip_duration_ms:
            raise _bad(f"keyframe {prop} : at_ms {at_ms!r} hors du "
                       f"clip [0, {clip_duration_ms}]")
        if (prop, at_ms) in seen:
            raise _bad(f"keyframe dupliquée : {prop}@{at_ms}")
        seen.add((prop, at_ms))
        per_property[prop] = per_property.get(prop, 0) + 1
        if per_property[prop] > _MAX_KEYFRAME_POINTS:
            raise _bad(f"keyframes {prop} : > {_MAX_KEYFRAME_POINTS} "
                       "points (borne du rendu local)")
        value = point.get("value")
        if prop == "scale" and isinstance(value, (int, float)) \
                and not isinstance(value, bool) \
                and value > MAX_RENDER_SCALE:
            raise _bad(f"keyframe scale {value} > {MAX_RENDER_SCALE} : "
                       "non rendu localement (canevas démesuré), "
                       "refus dès la pose")
        params = {"effect_id": effect_id, "clip_id": clip_id,
                  "property": prop, "at_ms": at_ms, "value": value}
        if "interpolation" in point:
            params["interpolation"] = point["interpolation"]
        try:
            ops.append(Operation("keyframe.set", params))
        except OperationValidationError as exc:
            raise _bad(str(exc)) from None
    return ops


# ----------------------------------------------------------------------
# 3. Application en lot de l'artefact captions (skill captions)
# ----------------------------------------------------------------------

def _cue_ms(cue: Mapping[str, Any], tick_key: str,
            s_key: str) -> int:
    tick, seconds = cue.get(tick_key), cue.get(s_key)
    from_tick = from_s = None
    if tick is not None:
        if isinstance(tick, bool) or not isinstance(tick, int) \
                or tick < 0:
            raise _bad(f"caption {cue.get('id')} : {tick_key} entier "
                       f"≥ 0 requis : {tick!r}")
        from_tick = round(tick / _TICKS_PER_MS)
    if seconds is not None:
        if isinstance(seconds, bool) \
                or not isinstance(seconds, (int, float)) \
                or not math.isfinite(seconds) or seconds < 0:
            raise _bad(f"caption {cue.get('id')} : {s_key} nombre "
                       f"≥ 0 requis : {seconds!r}")
        from_s = round(seconds * 1000)
    if from_tick is None and from_s is None:
        raise _bad(f"caption {cue.get('id')} : {tick_key} ou {s_key} "
                   "requis")
    if from_tick is not None and from_s is not None \
            and abs(from_tick - from_s) > 1:
        raise _bad(f"caption {cue.get('id')} : {tick_key} ({from_tick} "
                   f"ms) et {s_key} ({from_s} ms) incohérents")
    return from_tick if from_tick is not None else from_s


def captions_artifact_operations(
        artifact: Mapping[str, Any], *,
        id_prefix: str = "cap") -> tuple[list[Operation], list[str]]:
    """Artefact ``yourcut.captions/1`` -> (lot caption.set, warnings).

    Ferme le manque agent-12 n°2 : ``captions_generate`` ne pose
    rien sur la timeline, l'application se faisait cue par cue.
    Ici un seul lot atomique pour le plan approuvé existant.

    Refus (skill ``captions``) : schéma inconnu, QA avec warnings
    zone sûre / overlaps, cue hors zone sûre ou encre > 68 %,
    chevauchement (y compris après conversion ms), markup.
    Warnings non bloquants renvoyés à l'appelant (jamais tus) :
    fin sur mot de liaison (QA ``glue_endings``), cue de plus de
    3 mots (exception ``--keep`` possible côté génération).
    Les ids deviennent ``<id_prefix>_<id artefact>``.
    """
    if not isinstance(artifact, Mapping):
        raise _bad("artefact captions : objet requis")
    if artifact.get("schema") != "yourcut.captions/1":
        raise _bad(f"artefact captions : schema "
                   f"{artifact.get('schema')!r} inconnu "
                   "(yourcut.captions/1 requis)")
    if not isinstance(id_prefix, str) or not _ID_RE.match(id_prefix):
        raise _bad(f"id_prefix invalide : {id_prefix!r}")
    qa = artifact.get("qa") or {}
    if not isinstance(qa, Mapping):
        raise _bad("artefact captions : qa objet requis")
    if qa.get("warnings"):
        raise _bad(f"artefact captions : QA warnings zone sûre "
                   f"{qa['warnings']} ; le skill exige zéro warning, "
                   "régénérer (taille/position) avant application")
    if qa.get("overlaps"):
        raise _bad(f"artefact captions : QA overlaps="
                   f"{qa['overlaps']} ; régénérer avant application")
    raw = artifact.get("captions")
    if not isinstance(raw, list) or not raw:
        raise _bad("artefact captions : captions liste non vide requise")
    warnings: list[str] = []
    if qa.get("glue_endings"):
        warnings.append("fins sur mot de liaison (skill : à éviter) : "
                        f"{qa['glue_endings']}")
    cues = []
    for cue in raw:
        if not isinstance(cue, Mapping):
            raise _bad("artefact captions : chaque cue objet requis")
        if cue.get("safe_zone") is False:
            raise _bad(f"caption {cue.get('id')} hors zone sûre "
                       "Shorts (safe_zone=false) ; régénérer")
        ink = cue.get("ink_width_pct")
        if isinstance(ink, (int, float)) \
                and not isinstance(ink, bool) \
                and ink > _MAX_CAPTION_INK_PCT:
            raise _bad(f"caption {cue.get('id')} : encre {ink} % > "
                       f"{_MAX_CAPTION_INK_PCT} % (zone sûre Shorts)")
        text = cue.get("text")
        if isinstance(text, str) and len(text.split()) > 3:
            warnings.append(f"caption {cue.get('id')} : "
                            f"{len(text.split())} mots (> 3, exception "
                            "--keep à confirmer) : "
                            f"{text!r}")
        cues.append({
            "caption_id": f"{id_prefix}_{cue.get('id')}",
            "start_ms": _cue_ms(cue, "start_tick", "start_s"),
            "end_ms": _cue_ms(cue, "end_tick", "end_s"),
            "text": text,
        })
    return validate_caption_operations(cues), warnings


__all__ = [
    "TextOpsError",
    "captions_artifact_operations",
    "check_text_overlaps",
    "text_get",
    "texts_get",
    "validate_caption_operations",
    "validate_keyframe_operations",
    "validate_text_operation",
]
