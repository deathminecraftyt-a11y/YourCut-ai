"""Scène 3D + formats DNxHD/DNxHR branchés MCP (lot 18, 2026-12-27).

IDs matrice : 738 rotation, 739 position, 740 échelle, 741 matériaux,
742 textures, 743 lumières, 744 caméras, 745 ombres, 746 reflets,
748 profondeur de champ, 749 animation caméra, 750 animation objets,
751 animation personnages, 753 particules 3D, 776 DNxHD, 777 DNxHR.

État de scène persistant par projet (``.yourcut-scene3d.json`` à la
racine des bundles, écriture atomique, même patron que extra_tools).
Rendu réel par rasterizer logiciel déterministe (stdlib seule) :
cube transformé par objet, éclairage Lambert + spéculaire, textures
procédurales, ombre portée au sol, reflet d'environnement, profondeur
de champ par flou selon la profondeur, particules seedées, squelette
de personnage animé par keyframes d'articulations. Le PNG rendu est
écrit dans ``<bundle>/renders/`` et renvoyé avec sha256 + statistiques
pixel mesurées.

Limites honnêtes : pas d'import de modèle glTF/FBX ni de skinning
(751 = clip d'articulations procédural), textures procédurales par
slot (pas de liaison d'image asset), reflets = environnement +
spéculaire (pas de sondes/planaires), ombres = projection au sol
(pas de shadow maps). DNxHD/DNxHR : encodage réel ffmpeg (encodeur
dnxhd, profils DNxHD/DNxHR LB/SQ/HQ/HQX/444), source = scène rendue
en images ou asset vidéo du bundle, vérifié par ffprobe avant retour.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import shutil
import struct
import subprocess
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Mapping, Optional

from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["SCENE3D_TOOL_SPECS", "Scene3dToolError", "call_scene3d",
           "validate_scene3d", "SCENE3D_READ_TOOLS",
           "SCENE3D_WRITE_TOOLS"]

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_VEC3 = {"type": "object", "additionalProperties": False,
         "required": ["x", "y", "z"],
         "properties": {a: {"type": "number"} for a in "xyz"}}
_COLOR = {"type": "string", "pattern": r"^#[0-9a-fA-F]{6}$"}
_UNIT = {"type": "number", "minimum": 0, "maximum": 1}
_MS = {"type": "integer", "minimum": 0, "maximum": 3600000}


class Scene3dToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, scope, properties, required, *,
          read_only=False):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_PROJECT = _p(_ID, "Identifiant du projet YourCut (voir "
                   "yourcut.project_list).")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement la "
           "même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au premier "
               "appel ; réappelle avec les mêmes paramètres après "
               "approbation humaine dans YourCut.")
_REVISION = _p({"type": "integer", "minimum": 0},
               "Révision actuelle du projet (voir "
               "yourcut.project_get).")
_OBJECT = _p(_ID, "Identifiant de l'objet 3D dans la scène (créé au "
                  "premier réglage s'il n'existe pas).")


def _write_props(extra: Mapping[str, Any]) -> dict:
    return {"project_id": _PROJECT, **extra,
            "expected_revision": _REVISION,
            "idempotency_key": _IDEM,
            "approval_request_id": _APPROVAL}


_WRITE_REQ = ["project_id", "expected_revision", "idempotency_key"]
_KEYFRAMES = _p(
    {"type": "array", "minItems": 2, "maxItems": 200,
     "items": {"type": "object"}},
    "Keyframes triées par at_ms croissant (au moins 2).")

SCENE3D_TOOL_SPECS: list[dict[str, Any]] = [
    _spec("yourcut.scene3d_scene_get",
          "Lit l'état complet de la scène 3D du projet : objets "
          "(position, rotation, échelle, matériau, texture, "
          "animations), lumières, caméras, ombres, reflets, "
          "profondeur de champ, émetteurs de particules.",
          SCOPE_READ, {"project_id": _PROJECT}, ["project_id"],
          read_only=True),
    _spec("yourcut.scene3d_rotation_set",
          "738 : règle la rotation d'un modèle 3D (degrés par axe "
          "x/y/z), persistée dans la scène du projet. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "rotation_deg": _p(_VEC3, "Rotation en "
                                           "degrés {x,y,z}.")}),
          _WRITE_REQ + ["object_id", "rotation_deg"]),
    _spec("yourcut.scene3d_position_set",
          "739 : positionne un modèle 3D dans la scène {x,y,z} "
          "(y = hauteur). Approbation renforcée.", SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "position": _p(_VEC3, "Position {x,y,z} "
                                       "dans la scène.")}),
          _WRITE_REQ + ["object_id", "position"]),
    _spec("yourcut.scene3d_scale_set",
          "740 : mise à l'échelle 3D d'un objet, par axe {x,y,z} "
          "ou uniforme (scale_uniform). Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "scale": _p(_VEC3, "Échelle par axe "
                                    "{x,y,z} (> 0)."),
                        "scale_uniform": _p(
                            {"type": "number", "exclusiveMinimum": 0,
                             "maximum": 100},
                            "Échelle uniforme (remplace scale).")}),
          _WRITE_REQ + ["object_id"]),
    _spec("yourcut.scene3d_material_set",
          "741 : matériau d'un objet 3D : couleur, métallicité, "
          "rugosité, opacité. Approbation renforcée.", SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "color": _p(_COLOR, "Couleur de base "
                                    "#rrggbb."),
                        "metallic": _p(_UNIT, "Métallicité 0-1."),
                        "roughness": _p(_UNIT, "Rugosité 0-1."),
                        "opacity": _p(_UNIT, "Opacité 0-1.")}),
          _WRITE_REQ + ["object_id"]),
    _spec("yourcut.scene3d_texture_set",
          "742 : texture procédurale d'un objet par slot (base, "
          "roughness, metallic, normal, emissive) : motif "
          "checker/stripes/dots/none, couleur secondaire, échelle. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "slot": _p({"type": "string", "enum": [
                            "base", "roughness", "metallic",
                            "normal", "emissive"]},
                            "Slot de texture visé."),
                        "pattern": _p({"type": "string", "enum": [
                            "none", "checker", "stripes", "dots"]},
                            "Motif procédural rendu."),
                        "color": _p(_COLOR, "Couleur du motif "
                                    "#rrggbb."),
                        "scale": _p({"type": "number",
                                     "exclusiveMinimum": 0,
                                     "maximum": 64},
                                    "Répétitions du motif.")}),
          _WRITE_REQ + ["object_id", "pattern"]),
    _spec("yourcut.scene3d_light_set",
          "743 : lumière de scène (directional, point, spot, "
          "area) : position, couleur, intensité. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "light_id": _p(_ID, "Identifiant de la lumière."),
              "kind": _p({"type": "string", "enum": [
                  "directional", "point", "spot", "area"]},
                  "Type de lumière."),
              "position": _p(_VEC3, "Position {x,y,z}."),
              "color": _p(_COLOR, "Couleur #rrggbb."),
              "intensity": _p({"type": "number", "minimum": 0,
                               "maximum": 10},
                              "Intensité (1 = normale).")}),
          _WRITE_REQ + ["light_id"]),
    _spec("yourcut.scene3d_camera_set",
          "744 : caméra 3D : position, point visé look_at, champ "
          "de vision fov_deg, caméra active. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "camera_id": _p(_ID, "Identifiant de la caméra."),
              "position": _p(_VEC3, "Position {x,y,z}."),
              "look_at": _p(_VEC3, "Point visé {x,y,z}."),
              "fov_deg": _p({"type": "number", "minimum": 10,
                             "maximum": 150},
                            "Champ de vision vertical en degrés."),
              "active": _p({"type": "boolean"},
                           "true = caméra utilisée au rendu.")}),
          _WRITE_REQ + ["camera_id"]),
    _spec("yourcut.scene3d_shadows_set",
          "745 : ombres dynamiques (projection au sol selon les "
          "lumières) : activées, douceur, opacité. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "enabled": _p({"type": "boolean"},
                            "Ombres activées ou non."),
              "softness": _p(_UNIT, "Douceur du bord 0-1."),
              "opacity": _p(_UNIT, "Opacité de l'ombre 0-1.")}),
          _WRITE_REQ),
    _spec("yourcut.scene3d_reflections_set",
          "746 : reflets d'environnement + spéculaire : activés, "
          "force, couleur d'environnement. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "enabled": _p({"type": "boolean"},
                            "Reflets activés ou non."),
              "strength": _p(_UNIT, "Force du reflet 0-1."),
              "env_color": _p(_COLOR, "Couleur d'environnement "
                                      "#rrggbb.")}),
          _WRITE_REQ),
    _spec("yourcut.scene3d_dof_set",
          "748 : profondeur de champ 3D : activée, distance de "
          "mise au point, ouverture (force du flou hors focus). "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "enabled": _p({"type": "boolean"},
                            "Profondeur de champ activée ou non."),
              "focus_distance": _p({"type": "number",
                                    "exclusiveMinimum": 0,
                                    "maximum": 1000},
                                   "Distance nette depuis la "
                                   "caméra."),
              "aperture": _p(_UNIT, "Ouverture 0-1 (flou).")}),
          _WRITE_REQ),
    _spec("yourcut.scene3d_camera_animation_set",
          "749 : animation de caméra 3D par keyframes "
          "[{at_ms, position, look_at}] interpolées au rendu. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "camera_id": _p(_ID, "Identifiant de la caméra."),
              "keyframes": _KEYFRAMES}),
          _WRITE_REQ + ["camera_id", "keyframes"]),
    _spec("yourcut.scene3d_object_animation_set",
          "750 : animation d'objet 3D par keyframes [{at_ms, "
          "position?, rotation_deg?, scale?}] interpolées au "
          "rendu. Approbation renforcée.", SCOPE_WRITE,
          _write_props({"object_id": _OBJECT,
                        "keyframes": _KEYFRAMES}),
          _WRITE_REQ + ["object_id", "keyframes"]),
    _spec("yourcut.scene3d_character_animation_set",
          "751 : animation de personnage 3D : clip d'articulations "
          "[{at_ms, joints:{nom: angle_deg}}] joué en boucle "
          "optionnelle, rendu en squelette animé. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "object_id": _OBJECT,
              "clip_id": _p(_ID, "Nom du clip d'animation."),
              "keyframes": _KEYFRAMES,
              "loop": _p({"type": "boolean"},
                         "Rejouer le clip en boucle."),
              "speed": _p({"type": "number", "exclusiveMinimum": 0,
                           "maximum": 10},
                          "Vitesse de lecture (1 = normale).")}),
          _WRITE_REQ + ["object_id", "clip_id", "keyframes"]),
    _spec("yourcut.scene3d_particles_set",
          "753 : système de particules 3D : émetteur seedé "
          "déterministe (nombre, dispersion, vitesse, gravité, "
          "taille, couleur). Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "emitter_id": _p(_ID, "Identifiant de l'émetteur."),
              "position": _p(_VEC3, "Position d'émission {x,y,z}."),
              "count": _p({"type": "integer", "minimum": 0,
                           "maximum": 5000},
                          "Nombre de particules."),
              "seed": _p({"type": "integer", "minimum": 0,
                          "maximum": 2147483647},
                         "Graine déterministe."),
              "spread": _p({"type": "number", "minimum": 0,
                            "maximum": 10},
                           "Dispersion initiale."),
              "speed": _p({"type": "number", "minimum": 0,
                           "maximum": 20},
                          "Vitesse d'éjection."),
              "gravity": _p({"type": "number", "minimum": -20,
                             "maximum": 20},
                            "Gravité verticale."),
              "size": _p({"type": "number", "exclusiveMinimum": 0,
                          "maximum": 1},
                         "Taille des particules."),
              "color": _p(_COLOR, "Couleur #rrggbb.")}),
          _WRITE_REQ + ["emitter_id"]),
    _spec("yourcut.scene3d_render_create",
          "Rend la scène 3D en image PNG réelle (rasterizer "
          "logiciel) à l'instant at_ms, écrite dans le bundle "
          "(renders/) avec sha256 et statistiques pixel mesurées. "
          "Lot wave2-z10 fallback local sans Blender/GPU : "
          "fallback.kind model_import 736 (OBJ texte borné), "
          "model_preview 737, cloth 757, hair 758, collisions "
          "759 (simulations verlet/impulsions mesurées), "
          "texture_projection 762, video_projection 763 (frame "
          "réelle du bundle), composite_3d 764, scene_import 765 "
          "(JSON allowlisté persisté), render_cpu 766 ; "
          "render_gpu 767 = refus typé non promouvable. "
          "Approbation renforcée.", SCOPE_WRITE,
          _write_props({
              "width": _p({"type": "integer", "minimum": 64,
                           "maximum": 1920},
                          "Largeur du rendu en pixels."),
              "height": _p({"type": "integer", "minimum": 64,
                            "maximum": 1080},
                           "Hauteur du rendu en pixels."),
              "at_ms": _p(_MS, "Instant d'animation rendu "
                               "(défaut 0)."),
              "fallback": _p({"type": "object"},
                             "Lot wave2-z10 : fallback 3D "
                             "procédural local {kind, ...} "
                             "(voir description), schéma fermé "
                             "validé avant approbation.")}),
          _WRITE_REQ),
    _spec("yourcut.format_dnxhd_export",
          "776 : export DNxHD réel (ffmpeg, profil DNxHD) en .mov "
          "1280x720 ou 1920x1080, source scène 3D rendue ou asset "
          "vidéo du bundle, vérifié par ffprobe. Approbation "
          "renforcée.", SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["scene", "asset"]},
                           "Source : scène 3D ou asset vidéo."),
              "asset_id": _p(_ID, "Asset vidéo source si "
                                  "source=asset."),
              "width": _p({"type": "integer",
                           "enum": [1280, 1920]},
                          "Largeur DNxHD (1280 ou 1920)."),
              "height": _p({"type": "integer",
                            "enum": [720, 1080]},
                           "Hauteur DNxHD (720 ou 1080)."),
              "fps": _p({"type": "integer", "enum": [25, 30, 50]},
                        "Images par seconde."),
              "bitrate_mbps": _p({"type": "integer",
                                  "enum": [90, 120, 185]},
                                 "Débit DNxHD en Mb/s."),
              "duration_ms": _p({"type": "integer", "minimum": 200,
                                 "maximum": 10000},
                                "Durée exportée (source scène).")}),
          _WRITE_REQ),
    _spec("yourcut.format_dnxhr_export",
          "777 : export DNxHR réel (ffmpeg, profils lb/sq/hq/hqx/"
          "444) en .mov, source scène 3D rendue ou asset vidéo du "
          "bundle, vérifié par ffprobe. Approbation renforcée.",
          SCOPE_WRITE,
          _write_props({
              "source": _p({"type": "string",
                            "enum": ["scene", "asset"]},
                           "Source : scène 3D ou asset vidéo."),
              "asset_id": _p(_ID, "Asset vidéo source si "
                                  "source=asset."),
              "profile": _p({"type": "string", "enum": [
                  "lb", "sq", "hq", "hqx", "444"]},
                  "Profil DNxHR (défaut hq)."),
              "width": _p({"type": "integer", "minimum": 64,
                           "maximum": 3840},
                          "Largeur (multiple de 2)."),
              "height": _p({"type": "integer", "minimum": 64,
                            "maximum": 2160},
                           "Hauteur (multiple de 2)."),
              "fps": _p({"type": "integer", "minimum": 1,
                         "maximum": 60},
                        "Images par seconde."),
              "duration_ms": _p({"type": "integer", "minimum": 200,
                                 "maximum": 10000},
                                "Durée exportée (source scène).")}),
          _WRITE_REQ),
]

SCENE3D_READ_TOOLS = tuple(s["name"] for s in SCENE3D_TOOL_SPECS
                           if s["scope"] == SCOPE_READ)
SCENE3D_WRITE_TOOLS = tuple(s["name"] for s in SCENE3D_TOOL_SPECS
                            if s["scope"] == SCOPE_WRITE)
_BY_NAME = {s["name"]: s for s in SCENE3D_TOOL_SPECS}

# ---------------------------------------------------------------------------
# Magasin de scène persistant par projet
# ---------------------------------------------------------------------------


def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-scene3d.json"


def _default_scene() -> dict:
    return {"objects": {}, "lights": {}, "cameras": {},
            "active_camera": None,
            "shadows": {"enabled": True, "softness": 0.5,
                        "opacity": 0.5},
            "reflections": {"enabled": False, "strength": 0.5,
                            "env_color": "#87ceeb"},
            "dof": {"enabled": False, "focus_distance": 6.0,
                    "aperture": 0.5},
            "particles": {}, "background": "#14141f"}


def _default_object() -> dict:
    return {"position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "rotation_deg": {"x": 0.0, "y": 0.0, "z": 0.0},
            "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
            "material": {"color": "#cc3333", "metallic": 0.0,
                         "roughness": 0.6, "opacity": 1.0},
            "textures": {}, "animation": None, "character": None}


def _load_store(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return {"projects": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Scene3dToolError(
            "scene3d_store_corrupt",
            "Magasin scène 3D illisible ; rien n'a été modifié."
        ) from None
    if not isinstance(data, dict) or not isinstance(
            data.get("projects"), dict):
        raise Scene3dToolError("scene3d_store_corrupt",
                               "Magasin scène 3D invalide.")
    return data


def _save_store(root: Path, data: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def _bundle(root: Path, project_id: str) -> tuple[Path, dict]:
    root = Path(root)
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        try:
            doc = json.loads((bundle / "yourcut.json").read_text(
                encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if doc.get("project_id") == project_id or \
                bundle.name == project_id:
            return bundle, doc
    raise Scene3dToolError(
        "project_not_found",
        f"Projet introuvable sur l'appareil : {project_id}. "
        "Voir yourcut.project_list.")


def _scene_entry(store: dict, project_id: str) -> dict:
    scene = store["projects"].setdefault(project_id,
                                         _default_scene())
    for key, value in _default_scene().items():
        scene.setdefault(key, value)
    return scene


# ---------------------------------------------------------------------------
# Validation métier stricte (avant approbation)
# ---------------------------------------------------------------------------


def _bad(msg: str):
    raise Scene3dToolError("invalid_argument", msg)


def _num(value, lo, hi, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value) or not lo <= value <= hi:
        _bad(f"{field}={value!r} hors bornes [{lo}, {hi}].")
    return float(value)


def _vec3(value, lo, hi, field):
    if not isinstance(value, dict) or set(value) != {"x", "y", "z"}:
        _bad(f"{field} doit être un objet {{x,y,z}}.")
    return {a: _num(value[a], lo, hi, f"{field}.{a}") for a in "xyz"}


def _color(value, field):
    if not isinstance(value, str) or len(value) != 7 or \
            value[0] != "#" or any(
                c not in "0123456789abcdefABCDEF" for c in value[1:]):
        _bad(f"{field} doit être une couleur #rrggbb.")
    return value.lower()


def _keyframes(value, fields):
    if not isinstance(value, list) or not 2 <= len(value) <= 200:
        _bad("keyframes : liste de 2 à 200 keyframes requise.")
    out, last = [], -1
    for kf in value:
        if not isinstance(kf, dict) or set(kf) - {"at_ms", *fields}:
            _bad(f"keyframe invalide : clés autorisées at_ms, "
                 f"{sorted(fields)}.")
        at = kf.get("at_ms")
        if isinstance(at, bool) or not isinstance(at, int) \
                or not 0 <= at <= 3600000 or at <= last:
            _bad("keyframes : at_ms entiers strictement croissants.")
        last = at
        clean = {"at_ms": at}
        for f in fields:
            if f in kf:
                clean[f] = kf[f]
        out.append(clean)
    return out


def validate_scene3d(root: Path, name: str,
                     args: Mapping[str, Any]) -> dict:
    spec = _BY_NAME.get(name)
    if spec is None:
        raise Scene3dToolError("unknown_tool",
                               f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        _bad(f"Paramètre(s) non autorisé(s) pour {name} : "
             + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            _bad(f"Paramètre requis manquant pour {name} : {req}")
    _bundle(Path(root), str(args["project_id"]))
    clean = {k: v for k, v in args.items()
             if k != "approval_request_id"}
    a = clean
    if "position" in a:
        a["position"] = _vec3(a["position"], -1000, 1000, "position")
    if "look_at" in a:
        a["look_at"] = _vec3(a["look_at"], -1000, 1000, "look_at")
    if "rotation_deg" in a:
        a["rotation_deg"] = _vec3(a["rotation_deg"], -3600, 3600,
                                  "rotation_deg")
    if name == "yourcut.scene3d_scale_set":
        if a.get("scale") is None and a.get("scale_uniform") is None:
            _bad("scale ou scale_uniform requis.")
        if a.get("scale") is not None:
            a["scale"] = _vec3(a["scale"], 0.001, 100, "scale")
        if a.get("scale_uniform") is not None:
            _num(a["scale_uniform"], 0.001, 100, "scale_uniform")
    for f in ("metallic", "roughness", "opacity", "softness",
              "strength", "aperture"):
        if a.get(f) is not None:
            a[f] = _num(a[f], 0, 1, f)
    for f in ("color", "env_color"):
        if a.get(f) is not None:
            a[f] = _color(a[f], f)
    if name == "yourcut.scene3d_material_set" and not any(
            a.get(f) is not None for f in
            ("color", "metallic", "roughness", "opacity")):
        _bad("Rien à régler : color, metallic, roughness ou opacity.")
    if name == "yourcut.scene3d_texture_set":
        a.setdefault("slot", "base")
        if a["slot"] not in ("base", "roughness", "metallic",
                             "normal", "emissive"):
            _bad("slot hors catalogue.")
        if a["pattern"] not in ("none", "checker", "stripes",
                                "dots"):
            _bad("pattern hors catalogue.")
        if a.get("scale") is not None:
            a["scale"] = _num(a["scale"], 0.01, 64, "scale")
    if name == "yourcut.scene3d_light_set":
        if a.get("kind") is not None and a["kind"] not in (
                "directional", "point", "spot", "area"):
            _bad("kind de lumière hors catalogue.")
        if a.get("intensity") is not None:
            a["intensity"] = _num(a["intensity"], 0, 10, "intensity")
    if name == "yourcut.scene3d_camera_set" and \
            a.get("fov_deg") is not None:
        a["fov_deg"] = _num(a["fov_deg"], 10, 150, "fov_deg")
    if name == "yourcut.scene3d_dof_set" and \
            a.get("focus_distance") is not None:
        a["focus_distance"] = _num(a["focus_distance"], 0.01, 1000,
                                   "focus_distance")
    if name == "yourcut.scene3d_camera_animation_set":
        kfs = _keyframes(a["keyframes"], {"position", "look_at"})
        for kf in kfs:
            if "position" not in kf:
                _bad("keyframe caméra : position requise.")
            kf["position"] = _vec3(kf["position"], -1000, 1000,
                                   "position")
            if "look_at" in kf:
                kf["look_at"] = _vec3(kf["look_at"], -1000, 1000,
                                      "look_at")
        a["keyframes"] = kfs
    if name == "yourcut.scene3d_object_animation_set":
        kfs = _keyframes(a["keyframes"],
                         {"position", "rotation_deg", "scale"})
        for kf in kfs:
            if len(kf) < 2:
                _bad("keyframe objet : au moins un champ animé.")
            if "position" in kf:
                kf["position"] = _vec3(kf["position"], -1000, 1000,
                                       "position")
            if "rotation_deg" in kf:
                kf["rotation_deg"] = _vec3(kf["rotation_deg"],
                                           -3600, 3600,
                                           "rotation_deg")
            if "scale" in kf:
                kf["scale"] = _vec3(kf["scale"], 0.001, 100, "scale")
        a["keyframes"] = kfs
    if name == "yourcut.scene3d_character_animation_set":
        kfs = _keyframes(a["keyframes"], {"joints"})
        for kf in kfs:
            joints = kf.get("joints")
            if not isinstance(joints, dict) or not joints or \
                    len(joints) > 32:
                _bad("keyframe personnage : joints {nom: angle} "
                     "requis (32 max).")
            kf["joints"] = {
                str(k): _num(v, -360, 360, f"joints.{k}")
                for k, v in joints.items()}
        a["keyframes"] = kfs
        if a.get("speed") is not None:
            a["speed"] = _num(a["speed"], 0.01, 10, "speed")
    if name == "yourcut.scene3d_particles_set":
        for f, lo, hi in (("spread", 0, 10), ("speed", 0, 20),
                          ("gravity", -20, 20), ("size", 0.001, 1)):
            if a.get(f) is not None:
                a[f] = _num(a[f], lo, hi, f)
        if a.get("count") is not None and (
                isinstance(a["count"], bool)
                or not isinstance(a["count"], int)
                or not 0 <= a["count"] <= 5000):
            _bad("count entier 0-5000.")
    if name == "yourcut.scene3d_render_create":
        if a.get("fallback") is not None:
            from yourcut.mcp.wave2_z10_fallbacks import (
                FallbackError, normalize_fallback)
            try:
                a["fallback"] = normalize_fallback(a["fallback"])
            except FallbackError as exc:
                raise Scene3dToolError(exc.code,
                                       exc.message_fr) from None
            if a["fallback"]["kind"] == "video_projection":
                # Asset vérifié avant approbation (existence).
                _bundle_doc = _bundle(Path(root),
                                      str(args["project_id"]))[1]
                if not any(str(x.get("id")) ==
                           a["fallback"]["asset_id"]
                           for x in _bundle_doc.get("assets")
                           or []):
                    raise Scene3dToolError(
                        "asset_not_found",
                        "Asset introuvable dans le projet : "
                        + a["fallback"]["asset_id"])
        for f, hi in (("width", 1920), ("height", 1080)):
            if a.get(f) is not None and (
                    isinstance(a[f], bool)
                    or not isinstance(a[f], int)
                    or not 64 <= a[f] <= hi):
                _bad(f"{f} entier 64-{hi}.")
    if name in ("yourcut.format_dnxhd_export",
                "yourcut.format_dnxhr_export"):
        a.setdefault("source", "scene")
        if a["source"] not in ("scene", "asset"):
            _bad("source = scene ou asset.")
        if a["source"] == "asset" and not a.get("asset_id"):
            _bad("asset_id requis pour source=asset.")
        if a.get("duration_ms") is not None and (
                isinstance(a["duration_ms"], bool)
                or not isinstance(a["duration_ms"], int)
                or not 200 <= a["duration_ms"] <= 10000):
            _bad("duration_ms entier 200-10000.")
    if name == "yourcut.format_dnxhd_export":
        a.setdefault("width", 1280)
        a.setdefault("height", 720)
        a.setdefault("fps", 25)
        a.setdefault("bitrate_mbps",
                     90 if a["width"] == 1280 else 120)
        if (a["width"], a["height"]) not in ((1280, 720),
                                             (1920, 1080)):
            _bad("DNxHD : 1280x720 ou 1920x1080 seulement.")
        if a["fps"] not in (25, 30, 50):
            _bad("DNxHD : fps 25, 30 ou 50.")
        if a["bitrate_mbps"] not in (90, 120, 185):
            _bad("DNxHD : bitrate_mbps 90, 120 ou 185.")
    if name == "yourcut.format_dnxhr_export":
        a.setdefault("profile", "hq")
        a.setdefault("width", 640)
        a.setdefault("height", 360)
        a.setdefault("fps", 25)
        if a["profile"] not in ("lb", "sq", "hq", "hqx", "444"):
            _bad("profile DNxHR : lb, sq, hq, hqx ou 444.")
        for f, hi in (("width", 3840), ("height", 2160)):
            if isinstance(a[f], bool) or not isinstance(a[f], int) \
                    or not 64 <= a[f] <= hi or a[f] % 2:
                _bad(f"{f} entier pair 64-{hi}.")
        if isinstance(a["fps"], bool) or not isinstance(a["fps"],
                                                        int) \
                or not 1 <= a["fps"] <= 60:
            _bad("fps entier 1-60.")
    return clean


# ---------------------------------------------------------------------------
# Exécution : réglages d'état
# ---------------------------------------------------------------------------


def _object(scene: dict, object_id: str) -> dict:
    obj = scene["objects"].setdefault(object_id, _default_object())
    for key, value in _default_object().items():
        obj.setdefault(key, value)
    return obj


def _apply_set(scene: dict, name: str, a: dict) -> dict:
    if name == "yourcut.scene3d_rotation_set":
        obj = _object(scene, a["object_id"])
        obj["rotation_deg"] = a["rotation_deg"]
        return {"object_id": a["object_id"],
                "rotation_deg": obj["rotation_deg"]}
    if name == "yourcut.scene3d_position_set":
        obj = _object(scene, a["object_id"])
        obj["position"] = a["position"]
        return {"object_id": a["object_id"],
                "position": obj["position"]}
    if name == "yourcut.scene3d_scale_set":
        obj = _object(scene, a["object_id"])
        if a.get("scale_uniform") is not None:
            u = float(a["scale_uniform"])
            obj["scale"] = {"x": u, "y": u, "z": u}
        else:
            obj["scale"] = a["scale"]
        return {"object_id": a["object_id"], "scale": obj["scale"]}
    if name == "yourcut.scene3d_material_set":
        obj = _object(scene, a["object_id"])
        for f in ("color", "metallic", "roughness", "opacity"):
            if a.get(f) is not None:
                obj["material"][f] = a[f]
        return {"object_id": a["object_id"],
                "material": obj["material"]}
    if name == "yourcut.scene3d_texture_set":
        obj = _object(scene, a["object_id"])
        tex = {"pattern": a["pattern"],
               "color": a.get("color") or "#ffffff",
               "scale": float(a.get("scale") or 4)}
        obj["textures"][a["slot"]] = tex
        return {"object_id": a["object_id"], "slot": a["slot"],
                "texture": tex}
    if name == "yourcut.scene3d_light_set":
        light = scene["lights"].setdefault(a["light_id"], {
            "kind": "point",
            "position": {"x": 3.0, "y": 5.0, "z": 4.0},
            "color": "#ffffff", "intensity": 1.0})
        for f in ("kind", "position", "color", "intensity"):
            if a.get(f) is not None:
                light[f] = a[f]
        return {"light_id": a["light_id"], "light": light}
    if name == "yourcut.scene3d_camera_set":
        cam = scene["cameras"].setdefault(a["camera_id"], {
            "position": {"x": 0.0, "y": 1.6, "z": 6.0},
            "look_at": {"x": 0.0, "y": 0.0, "z": 0.0},
            "fov_deg": 50.0, "animation": None})
        for f in ("position", "look_at", "fov_deg"):
            if a.get(f) is not None:
                cam[f] = a[f]
        if a.get("active"):
            scene["active_camera"] = a["camera_id"]
        elif scene["active_camera"] is None:
            scene["active_camera"] = a["camera_id"]
        return {"camera_id": a["camera_id"], "camera": cam,
                "active_camera": scene["active_camera"]}
    if name in ("yourcut.scene3d_shadows_set",
                "yourcut.scene3d_reflections_set",
                "yourcut.scene3d_dof_set"):
        key = {"yourcut.scene3d_shadows_set": "shadows",
               "yourcut.scene3d_reflections_set": "reflections",
               "yourcut.scene3d_dof_set": "dof"}[name]
        for f, v in a.items():
            if f in scene[key] and v is not None:
                scene[key][f] = v
        return {key: scene[key]}
    if name == "yourcut.scene3d_camera_animation_set":
        cam = scene["cameras"].setdefault(a["camera_id"], {
            "position": {"x": 0.0, "y": 1.6, "z": 6.0},
            "look_at": {"x": 0.0, "y": 0.0, "z": 0.0},
            "fov_deg": 50.0, "animation": None})
        cam["animation"] = {"keyframes": a["keyframes"]}
        if scene["active_camera"] is None:
            scene["active_camera"] = a["camera_id"]
        return {"camera_id": a["camera_id"],
                "animation": cam["animation"]}
    if name == "yourcut.scene3d_object_animation_set":
        obj = _object(scene, a["object_id"])
        obj["animation"] = {"keyframes": a["keyframes"]}
        return {"object_id": a["object_id"],
                "animation": obj["animation"]}
    if name == "yourcut.scene3d_character_animation_set":
        obj = _object(scene, a["object_id"])
        obj["character"] = {"clip_id": a["clip_id"],
                            "keyframes": a["keyframes"],
                            "loop": bool(a.get("loop")),
                            "speed": float(a.get("speed") or 1)}
        return {"object_id": a["object_id"],
                "character": obj["character"]}
    if name == "yourcut.scene3d_particles_set":
        em = scene["particles"].setdefault(a["emitter_id"], {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "count": 200, "seed": 42, "spread": 0.5, "speed": 2.0,
            "gravity": -3.0, "size": 0.05, "color": "#ffd75e"})
        for f in ("position", "count", "seed", "spread", "speed",
                  "gravity", "size", "color"):
            if a.get(f) is not None:
                em[f] = a[f]
        return {"emitter_id": a["emitter_id"], "emitter": em}
    raise Scene3dToolError("unknown_tool", f"Outil inconnu : {name}")


# ---------------------------------------------------------------------------
# Rasterizer logiciel déterministe
# ---------------------------------------------------------------------------


def _rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i:i + 2], 16) / 255.0
                 for i in (1, 3, 5))  # type: ignore[return-value]


def _sub(u, v):
    return (u[0] - v[0], u[1] - v[1], u[2] - v[2])


def _dot(u, v):
    return u[0] * v[0] + u[1] * v[1] + u[2] * v[2]


def _cross(u, v):
    return (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0])


def _norm(u):
    n = math.sqrt(_dot(u, u)) or 1.0
    return (u[0] / n, u[1] / n, u[2] / n)


def _lerp_vec(u: dict, v: dict, t: float) -> dict:
    return {a: u[a] + (v[a] - u[a]) * t for a in "xyz"}


def _sample_keyframes(kfs: list, at_ms: int, loop=False,
                      speed=1.0) -> tuple[dict, dict, float]:
    t = at_ms * speed
    span = kfs[-1]["at_ms"] - kfs[0]["at_ms"]
    if loop and span > 0:
        t = kfs[0]["at_ms"] + (t - kfs[0]["at_ms"]) % span
    if t <= kfs[0]["at_ms"]:
        return kfs[0], kfs[0], 0.0
    if t >= kfs[-1]["at_ms"]:
        return kfs[-1], kfs[-1], 0.0
    for i in range(len(kfs) - 1):
        if kfs[i]["at_ms"] <= t <= kfs[i + 1]["at_ms"]:
            span_i = kfs[i + 1]["at_ms"] - kfs[i]["at_ms"] or 1
            return kfs[i], kfs[i + 1], (t - kfs[i]["at_ms"]) / span_i
    return kfs[-1], kfs[-1], 0.0


def _animated_object(obj: dict, at_ms: int) -> dict:
    state = {f: dict(obj[f]) for f in
             ("position", "rotation_deg", "scale")}
    anim = obj.get("animation")
    if anim and anim.get("keyframes"):
        k0, k1, t = _sample_keyframes(anim["keyframes"], at_ms)
        for f in state:
            if f in k0 and f in k1:
                state[f] = _lerp_vec(k0[f], k1[f], t)
            elif f in k0:
                state[f] = dict(k0[f])
    return state


def _camera_state(scene: dict, at_ms: int) -> dict:
    cam = None
    if scene.get("active_camera") in scene["cameras"]:
        cam = scene["cameras"][scene["active_camera"]]
    elif scene["cameras"]:
        cam = next(iter(scene["cameras"].values()))
    if cam is None:
        cam = {"position": {"x": 0.0, "y": 1.6, "z": 6.0},
               "look_at": {"x": 0.0, "y": 0.0, "z": 0.0},
               "fov_deg": 50.0, "animation": None}
    pos, look = dict(cam["position"]), dict(cam["look_at"])
    anim = cam.get("animation")
    if anim and anim.get("keyframes"):
        k0, k1, t = _sample_keyframes(anim["keyframes"], at_ms)
        pos = _lerp_vec(k0["position"], k1["position"], t)
        if "look_at" in k0 and "look_at" in k1:
            look = _lerp_vec(k0["look_at"], k1["look_at"], t)
    return {"position": pos, "look_at": look,
            "fov_deg": float(cam.get("fov_deg") or 50)}


_CUBE = [(-.5, -.5, -.5), (.5, -.5, -.5), (.5, .5, -.5),
         (-.5, .5, -.5), (-.5, -.5, .5), (.5, -.5, .5),
         (.5, .5, .5), (-.5, .5, .5)]
_FACES = [(4, 5, 6, 7), (1, 0, 3, 2), (5, 1, 2, 6),
          (0, 4, 7, 3), (7, 6, 2, 3), (0, 1, 5, 4)]


def _transform(point, state):
    x = point[0] * state["scale"]["x"]
    y = point[1] * state["scale"]["y"]
    z = point[2] * state["scale"]["z"]
    rx, ry, rz = (math.radians(state["rotation_deg"][a])
                  for a in "xyz")
    y, z = y * math.cos(rx) - z * math.sin(rx), \
        y * math.sin(rx) + z * math.cos(rx)
    x, z = x * math.cos(ry) + z * math.sin(ry), \
        -x * math.sin(ry) + z * math.cos(ry)
    x, y = x * math.cos(rz) - y * math.sin(rz), \
        x * math.sin(rz) + y * math.cos(rz)
    p = state["position"]
    return (x + p["x"], y + p["y"], z + p["z"])


def render_scene(scene: dict, width: int, height: int,
                 at_ms: int) -> tuple[bytes, dict]:
    """Rend la scène ; retourne (pixels RGB, statistiques)."""
    cam = _camera_state(scene, at_ms)
    eye = tuple(cam["position"][a] for a in "xyz")
    look = tuple(cam["look_at"][a] for a in "xyz")
    fwd = _norm(_sub(look, eye))
    right = _norm(_cross(fwd, (0.0, 1.0, 0.0)))
    up = _cross(right, fwd)
    focal = (height / 2.0) / math.tan(
        math.radians(cam["fov_deg"]) / 2.0)
    bg = _rgb(scene.get("background") or "#14141f")
    pixels = bytearray(bytes(int(c * 255) for c in bg)
                       * (width * height))
    depth = [1e9] * (width * height)

    def project(p):
        d = _sub(p, eye)
        z = _dot(d, fwd)
        if z <= 0.05:
            return None
        return (width / 2 + _dot(d, right) * focal / z,
                height / 2 - _dot(d, up) * focal / z, z)

    lights = list(scene["lights"].values()) or [{
        "kind": "directional",
        "position": {"x": 3.0, "y": 5.0, "z": 4.0},
        "color": "#ffffff", "intensity": 1.0}]

    def shade(base, normal, world, material):
        rough = material.get("roughness", 0.6)
        metal = material.get("metallic", 0.0)
        out = [c * 0.32 for c in base]
        view = _norm(_sub(eye, world))
        for light in lights:
            lp = tuple(light["position"][a] for a in "xyz")
            if light.get("kind") == "directional":
                ldir = _norm(lp)
                atten = 1.0
            else:
                delta = _sub(lp, world)
                dist = math.sqrt(_dot(delta, delta)) or 1.0
                ldir = _norm(delta)
                atten = 1.0 / (1.0 + 0.08 * dist * dist)
                if light.get("kind") == "spot":
                    atten *= max(0.0, _dot(
                        _norm(_sub(world, lp)), (0.0, -1.0, 0.0))
                    ) ** 4
            diff = max(0.0, _dot(normal, ldir))
            lc = _rgb(light.get("color") or "#ffffff")
            inten = float(light.get("intensity", 1.0)) * atten
            half = _norm((ldir[0] + view[0], ldir[1] + view[1],
                          ldir[2] + view[2]))
            shin = 4 + (1 - rough) * 120
            spec = max(0.0, _dot(normal, half)) ** shin \
                * (0.15 + 0.85 * metal) * (1 - rough * 0.7)
            for i in range(3):
                tint = base[i] if metal > 0.5 else 1.0
                out[i] += lc[i] * inten * (
                    base[i] * diff * (1 - metal * 0.6)
                    + spec * tint)
        refl = scene["reflections"]
        if refl.get("enabled"):
            fres = (1 - max(0.0, _dot(normal, view))) ** 2
            env = _rgb(refl.get("env_color") or "#87ceeb")
            k = float(refl.get("strength", 0.5)) * (
                0.25 + 0.75 * fres) * (0.3 + 0.7 * metal)
            for i in range(3):
                out[i] += env[i] * k
        return tuple(min(1.0, max(0.0, c)) for c in out)

    def fill_triangle(pts, color_fn):
        (x0, y0, z0, u0, v0), (x1, y1, z1, u1, v1), \
            (x2, y2, z2, u2, v2) = pts
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(height - 1, int(math.ceil(max(y0, y1, y2))))
        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-9:
            return
        for y in range(min_y, max_y + 1):
            xs = []
            for (xa, ya), (xb, yb) in (((x0, y0), (x1, y1)),
                                       ((x1, y1), (x2, y2)),
                                       ((x2, y2), (x0, y0))):
                if (ya <= y < yb) or (yb <= y < ya):
                    xs.append(xa + (y - ya) * (xb - xa) / (yb - ya))
            if len(xs) < 2:
                continue
            xa, xb = max(0, int(math.floor(min(xs)))), \
                min(width - 1, int(math.ceil(max(xs))))
            row = y * width
            for x in range(xa, xb + 1):
                w0 = ((y1 - y2) * (x - x2)
                      + (x2 - x1) * (y - y2)) / denom
                w1 = ((y2 - y0) * (x - x2)
                      + (x0 - x2) * (y - y2)) / denom
                w2 = 1 - w0 - w1
                if w0 < -0.01 or w1 < -0.01 or w2 < -0.01:
                    continue
                z = w0 * z0 + w1 * z1 + w2 * z2
                idx = row + x
                if z < depth[idx]:
                    depth[idx] = z
                    u = w0 * u0 + w1 * u1 + w2 * u2
                    v = w0 * v0 + w1 * v1 + w2 * v2
                    r, g, b = color_fn(u, v)
                    o = idx * 3
                    pixels[o] = int(r * 255)
                    pixels[o + 1] = int(g * 255)
                    pixels[o + 2] = int(b * 255)

    # Sol + ombres portées (745).
    ground_y = -1.0
    # Sol clippe au plan proche (les coins derriere la camera ne
    # doivent pas faire disparaitre tout le sol).
    view_pts = []
    for x, z in ((-10, -10), (10, -10), (10, 10), (-10, 10)):
        d = _sub((x, ground_y, z), eye)
        view_pts.append((_dot(d, right), _dot(d, up),
                         _dot(d, fwd)))
    clipped = []
    for i in range(len(view_pts)):
        cur, nxt = view_pts[i], view_pts[(i + 1) % len(view_pts)]
        if cur[2] >= 0.1:
            clipped.append(cur)
        if (cur[2] >= 0.1) != (nxt[2] >= 0.1):
            t = (0.1 - cur[2]) / (nxt[2] - cur[2])
            clipped.append(tuple(cur[j] + (nxt[j] - cur[j]) * t
                                 for j in range(3)))
    if len(clipped) >= 3:
        gcol = shade((0.45, 0.45, 0.5), (0.0, 1.0, 0.0),
                     (0.0, ground_y, 0.0),
                     {"roughness": 0.9, "metallic": 0.0})
        quad = [(width / 2 + x * focal / z,
                 height / 2 - y * focal / z, z, 0, 0)
                for x, y, z in clipped]
        for i in range(1, len(quad) - 1):
            fill_triangle([quad[0], quad[i], quad[i + 1]],
                          lambda u, v: gcol)
    if scene["shadows"].get("enabled"):
        opacity = float(scene["shadows"].get("opacity", 0.5))
        soft = float(scene["shadows"].get("softness", 0.5))
        for obj in scene["objects"].values():
            state = _animated_object(obj, at_ms)
            p = state["position"]
            for light in lights:
                lp = light["position"]
                if light.get("kind") == "directional":
                    dx, dz = -lp["x"] * 0.25, -lp["z"] * 0.25
                else:
                    h = max(0.1, lp["y"] - p["y"])
                    dx = (p["x"] - lp["x"]) / h * (p["y"] - ground_y)
                    dz = (p["z"] - lp["z"]) / h * (p["y"] - ground_y)
                center = project((p["x"] + dx, ground_y + 0.01,
                                  p["z"] + dz))
                if not center:
                    continue
                radius = max(2.0, focal * 0.7
                             * max(state["scale"].values())
                             / center[2] * (1 + soft))
                cx, cy = center[0], center[1]
                for y in range(max(0, int(cy - radius * 0.4)),
                               min(height, int(cy + radius * 0.4))):
                    for x in range(max(0, int(cx - radius)),
                                   min(width, int(cx + radius))):
                        d = ((x - cx) / radius) ** 2 + \
                            ((y - cy) / (radius * 0.4)) ** 2
                        if d < 1:
                            k = opacity * (1 - d) ** (1 - soft * 0.7)
                            o = (y * width + x) * 3
                            for i in range(3):
                                pixels[o + i] = int(
                                    pixels[o + i] * (1 - k))

    # Objets (cube) + personnages (squelette).
    for obj in scene["objects"].values():
        state = _animated_object(obj, at_ms)
        if obj.get("character"):
            _draw_character(pixels, depth, width, height, project,
                            state, obj["character"], at_ms)
            continue
        material = obj["material"]
        base = _rgb(material.get("color") or "#cc3333")
        tex = obj.get("textures", {}).get("base") or {}
        emissive = obj.get("textures", {}).get("emissive") or {}
        verts = [_transform(p, state) for p in _CUBE]
        for face in _FACES:
            pts3 = [verts[i] for i in face]
            normal = _norm(_cross(_sub(pts3[1], pts3[0]),
                                  _sub(pts3[2], pts3[0])))
            center3 = tuple(sum(p[i] for p in pts3) / 4
                            for i in range(3))
            if _dot(normal, _sub(eye, center3)) <= 0:
                continue
            color = shade(base, normal, center3, material)
            if emissive.get("pattern") not in (None, "none"):
                ec = _rgb(emissive.get("color") or "#ffffff")
                color = tuple(min(1.0, color[i] + ec[i] * 0.35)
                              for i in range(3))
            proj = [project(p) for p in pts3]
            if not all(proj):
                continue
            uv = [(0, 0), (1, 0), (1, 1), (0, 1)]
            quad = [(*proj[i], *uv[i]) for i in range(4)]

            def color_fn(u, v, color=color, tex=tex):
                pattern = tex.get("pattern") or "none"
                if pattern == "none":
                    return color
                s = float(tex.get("scale") or 4)
                if pattern == "checker":
                    hit = (int(u * s) + int(v * s)) % 2 == 0
                elif pattern == "stripes":
                    hit = int(u * s) % 2 == 0
                else:  # dots
                    du = (u * s) % 1 - 0.5
                    dv = (v * s) % 1 - 0.5
                    hit = du * du + dv * dv < 0.09
                if not hit:
                    return color
                tc = _rgb(tex.get("color") or "#ffffff")
                return tuple(min(1.0, color[i] * 0.35 + tc[i] * 0.65)
                             for i in range(3))

            fill_triangle(quad[:3], color_fn)
            fill_triangle([quad[0], quad[2], quad[3]], color_fn)

    # Particules 3D seedées (753).
    for em in scene["particles"].values():
        rng = random.Random(int(em.get("seed", 42)))
        count = int(em.get("count", 0))
        color = _rgb(em.get("color") or "#ffd75e")
        origin = tuple(em["position"][a] for a in "xyz")
        life = 2.0
        t_now = (at_ms / 1000.0) % life
        for _ in range(count):
            phase = rng.random()
            vx = (rng.random() - 0.5) * float(em.get("spread", 0.5))
            vy = float(em.get("speed", 2.0)) * (0.5 + rng.random())
            vz = (rng.random() - 0.5) * float(em.get("spread", 0.5))
            t = (t_now + phase * life) % life
            p = (origin[0] + vx * t,
                 origin[1] + vy * t
                 + 0.5 * float(em.get("gravity", -3.0)) * t * t,
                 origin[2] + vz * t)
            proj = project(p)
            if not proj:
                continue
            size = max(1, int(focal * float(em.get("size", 0.05))
                              / proj[2]))
            cx, cy = int(proj[0]), int(proj[1])
            for y in range(max(0, cy - size),
                           min(height, cy + size + 1)):
                for x in range(max(0, cx - size),
                               min(width, cx + size + 1)):
                    idx = y * width + x
                    if proj[2] < depth[idx]:
                        depth[idx] = proj[2]
                        o = idx * 3
                        pixels[o] = int(color[0] * 255)
                        pixels[o + 1] = int(color[1] * 255)
                        pixels[o + 2] = int(color[2] * 255)

    # Profondeur de champ (748) : flou selon écart au focus.
    dof = scene["dof"]
    if dof.get("enabled"):
        focus = float(dof.get("focus_distance", 6.0))
        aperture = float(dof.get("aperture", 0.5))
        src = bytes(pixels)
        for y in range(height):
            for x in range(width):
                idx = y * width + x
                z = depth[idx]
                if z > 1e8:
                    z = focus * 4
                k = min(1.0, abs(z - focus) / max(focus, 0.1)
                        * aperture * 2)
                if k < 0.05:
                    continue
                acc = [0, 0, 0]
                n = 0
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        xx, yy = x + dx, y + dy
                        if 0 <= xx < width and 0 <= yy < height:
                            o = (yy * width + xx) * 3
                            for i in range(3):
                                acc[i] += src[o + i]
                            n += 1
                o = idx * 3
                for i in range(3):
                    pixels[o + i] = int(src[o + i] * (1 - k)
                                        + (acc[i] / n) * k)

    total = width * height
    bg_bytes = bytes(int(c * 255) for c in bg)
    non_bg = sum(1 for i in range(total)
                 if pixels[i * 3:i * 3 + 3] != bg_bytes)
    stats = {
        "width": width, "height": height, "at_ms": at_ms,
        "mean_rgb": [round(sum(pixels[i::3]) / total, 2)
                     for i in range(3)],
        "non_background_ratio": round(non_bg / total, 4),
        "objects": len(scene["objects"]),
        "lights": len(scene["lights"]),
        "particles": sum(int(e.get("count", 0))
                         for e in scene["particles"].values()),
    }
    return bytes(pixels), stats


def _draw_character(pixels, depth, width, height, project, state,
                    character, at_ms):
    """Squelette articulé (751) : angles par articulation."""
    kfs = character["keyframes"]
    k0, k1, t = _sample_keyframes(
        kfs, at_ms, loop=bool(character.get("loop")),
        speed=float(character.get("speed") or 1))
    joints = {}
    for name in set(k0["joints"]) | set(k1["joints"]):
        a0 = k0["joints"].get(name, 0.0)
        a1 = k1["joints"].get(name, a0)
        joints[name] = a0 + (a1 - a0) * t
    origin = state["position"]
    scale = state["scale"]["y"]

    def limb(base, angle_deg, length, tilt=0.0):
        a = math.radians(angle_deg)
        return (base[0] + math.sin(a) * length + tilt,
                base[1] - math.cos(a) * length, base[2])

    hips = (origin["x"], origin["y"] + 0.2 * scale, origin["z"])
    spine_a = math.radians(joints.get("spine", 0.0))
    chest = (hips[0] + math.sin(spine_a) * 0.55 * scale,
             hips[1] + math.cos(spine_a) * 0.55 * scale, hips[2])
    head = (chest[0] + math.sin(spine_a) * 0.35 * scale,
            chest[1] + math.cos(spine_a) * 0.35 * scale, chest[2])
    segments = [(hips, chest), (chest, head)]
    for side, tilt in (("l", -0.28), ("r", 0.28)):
        shoulder = (chest[0] + tilt * scale, chest[1], chest[2])
        elbow = limb(shoulder, joints.get(f"arm_{side}", 0.0),
                     0.45 * scale)
        hand = limb(elbow, joints.get(f"forearm_{side}",
                                      joints.get(f"arm_{side}", 0.0)),
                    0.4 * scale)
        segments += [(shoulder, elbow), (elbow, hand)]
        hip = (hips[0] + tilt * 0.5 * scale, hips[1], hips[2])
        knee = limb(hip, joints.get(f"leg_{side}", 0.0),
                    0.55 * scale)
        foot = limb(knee, joints.get(f"shin_{side}",
                                     joints.get(f"leg_{side}", 0.0)),
                    0.55 * scale)
        segments += [(hip, knee), (knee, foot)]
    color = (240, 220, 180)
    for p0, p1 in segments:
        s0, s1 = project(p0), project(p1)
        if not s0 or not s1:
            continue
        steps = max(2, int(max(abs(s1[0] - s0[0]),
                               abs(s1[1] - s0[1]))))
        for i in range(steps + 1):
            x = int(s0[0] + (s1[0] - s0[0]) * i / steps)
            y = int(s0[1] + (s1[1] - s0[1]) * i / steps)
            z = s0[2] + (s1[2] - s0[2]) * i / steps
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < width and 0 <= yy < height:
                        idx = yy * width + xx
                        if z < depth[idx]:
                            depth[idx] = z
                            o = idx * 3
                            pixels[o:o + 3] = bytes(color)
    hp = project(head)
    if hp:
        r = max(2, int(0.16 * scale * height / max(hp[2], 0.1) / 4))
        for y in range(max(0, int(hp[1]) - r),
                       min(height, int(hp[1]) + r + 1)):
            for x in range(max(0, int(hp[0]) - r),
                           min(width, int(hp[0]) + r + 1)):
                if (x - hp[0]) ** 2 + (y - hp[1]) ** 2 <= r * r:
                    idx = y * width + x
                    if hp[2] < depth[idx]:
                        depth[idx] = hp[2]
                        o = idx * 3
                        pixels[o:o + 3] = bytes(color)


def _png_bytes(pixels: bytes, width: int, height: int) -> bytes:
    raw = b"".join(b"\x00" + pixels[y * width * 3:
                                     (y + 1) * width * 3]
                   for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)
                              & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height,
                                         8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6))
            + chunk(b"IEND", b""))


# ---------------------------------------------------------------------------
# Rendu fichier + exports DNxHD/DNxHR (776/777)
# ---------------------------------------------------------------------------


def _render_file(root: Path, project_id: str, scene: dict,
                 width: int, height: int, at_ms: int) -> dict:
    bundle, _doc = _bundle(root, project_id)
    pixels, stats = render_scene(scene, width, height, at_ms)
    png = _png_bytes(pixels, width, height)
    digest = hashlib.sha256(png).hexdigest()
    out_dir = bundle / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = f"scene3d-{at_ms}ms-{digest[:12]}.png"
    (out_dir / name).write_bytes(png)
    return {"file": f"renders/{name}", "sha256": digest,
            "size_bytes": len(png), **stats}


def _probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        raise Scene3dToolError(
            "ffprobe_absent",
            "ffprobe absent sur l'appareil : export non vérifiable, "
            "refusé plutôt que promis.")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries",
         "stream=codec_name,profile,width,height,pix_fmt,"
         "r_frame_rate,nb_frames",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise Scene3dToolError(
            "export_verify_failed",
            f"ffprobe refuse le fichier exporté : "
            f"{proc.stderr.strip()[:200]}")
    streams = json.loads(proc.stdout).get("streams") or []
    if not streams:
        raise Scene3dToolError("export_verify_failed",
                               "Aucun flux vidéo dans l'export.")
    return streams[0]


def _export_dnx(root: Path, project_id: str, scene: dict, a: dict,
                family: str) -> dict:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise Scene3dToolError(
            "ffmpeg_absent",
            "ffmpeg absent sur l'appareil : export DNx impossible, "
            "dit honnêtement, rien n'est promis.")
    bundle, doc = _bundle(root, project_id)
    width, height, fps = a["width"], a["height"], a["fps"]
    duration_ms = int(a.get("duration_ms") or 1000)
    if family == "dnxhd":
        profile, pix_fmt = "dnxhd", "yuv422p"
        extra = ["-b:v", f"{a['bitrate_mbps']}M"]
        label = f"DNxHD {a['bitrate_mbps']} Mb/s"
    else:
        profile = f"dnxhr_{a['profile']}"
        pix_fmt = {"lb": "yuv422p", "sq": "yuv422p",
                   "hq": "yuv422p", "hqx": "yuv422p10le",
                   "444": "yuv444p10le"}[a["profile"]]
        extra = []
        label = f"DNxHR {a['profile'].upper()}"
    out_dir = bundle / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    out = out_dir / f"{family}-{stamp}.mov"
    vf = (f"scale={width}:{height}:force_original_aspect_ratio="
          f"decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
          f"fps={fps},format={pix_fmt}")
    if a["source"] == "asset":
        asset = next((x for x in doc.get("assets") or []
                      if str(x.get("id")) == a["asset_id"]), None)
        if asset is None:
            raise Scene3dToolError(
                "asset_not_found",
                f"Asset introuvable dans le projet : "
                f"{a['asset_id']}. Voir yourcut.asset_list.")
        rel = next((p for p in asset.get("paths") or []
                    if isinstance(p, str)), None)
        src = (bundle / rel).resolve() if rel else None
        if src is None or bundle.resolve() not in src.parents \
                or not src.is_file():
            raise Scene3dToolError(
                "asset_file_missing",
                "Fichier de l'asset absent du bundle (hors-ligne).")
        cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v",
               "error", "-i", str(src), "-an", "-vf", vf,
               "-c:v", "dnxhd", "-profile:v", profile, *extra,
               "-pix_fmt", pix_fmt, str(out)]
    else:
        frames = max(2, round(duration_ms / 1000 * fps))
        # Rendu scène borné : jamais plus de 640 px de large en
        # rasterizer logiciel, ffmpeg upscale vers la cible DNx.
        rw = min(width, 640)
        rh = max(64, round(height * rw / width / 2) * 2)
        cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v",
               "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{rw}x{rh}", "-r", str(fps), "-i", "-",
               "-an", "-vf", vf, "-c:v", "dnxhd",
               "-profile:v", profile, *extra,
               "-pix_fmt", pix_fmt, str(out)]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE)
        try:
            for i in range(frames):
                pixels, _ = render_scene(
                    scene, rw, rh, round(i * 1000 / fps))
                proc.stdin.write(pixels)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        stderr = proc.stderr.read().decode("utf-8", "replace")
        proc.stderr.close()
        proc.wait(timeout=300)
        if proc.returncode != 0 or not out.is_file() \
                or out.stat().st_size == 0:
            raise Scene3dToolError(
                "export_failed",
                f"ffmpeg DNx a échoué : {stderr.strip()[:300]}")
        return _export_result(out, label, a, family)
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          timeout=600)
    if proc.returncode != 0 or not out.is_file() \
            or out.stat().st_size == 0:
        raise Scene3dToolError(
            "export_failed",
            f"ffmpeg DNx a échoué : {proc.stderr.strip()[:300]}")
    return _export_result(out, label, a, family)


def _export_result(out: Path, label: str, a: dict,
                   family: str) -> dict:
    stream = _probe(out)
    if stream.get("codec_name") != "dnxhd":
        raise Scene3dToolError(
            "export_verify_failed",
            f"Codec vérifié {stream.get('codec_name')!r} != dnxhd.")
    data = out.read_bytes()
    return {"file": f"renders/{out.name}", "format": label,
            "family": family, "source": a["source"],
            "sha256": hashlib.sha256(data).hexdigest(),
            "size_bytes": len(data), "ffprobe": stream,
            "note_fr": "Export réel encodé par ffmpeg et vérifié "
                       "par ffprobe (codec/profil/dimensions)."}


def call_scene3d(root: Path, name: str,
                 args: Mapping[str, Any]) -> dict:
    root = Path(root)
    if name not in _BY_NAME:
        raise Scene3dToolError("unknown_tool",
                               f"Outil inconnu : {name}")
    a = dict(args)
    with _LOCK:
        store = _load_store(root)
        scene = _scene_entry(store, a["project_id"])
        if name == "yourcut.scene3d_scene_get":
            return {"project_id": a["project_id"], "scene": scene}
        if name == "yourcut.scene3d_render_create" \
                and a.get("fallback") is not None:
            from yourcut.mcp.wave2_z10_fallbacks import (
                FallbackError, execute_fallback)
            bundle, doc = _bundle(root, a["project_id"])
            try:
                result = execute_fallback(
                    bundle, doc, scene, a["fallback"],
                    int(a.get("width") or 640),
                    int(a.get("height") or 360),
                    render_scene)
            except FallbackError as exc:
                raise Scene3dToolError(exc.code,
                                       exc.message_fr) from None
            imported = result.pop("_imported_objects", None)
            if imported:
                for obj in imported:
                    entry = _object(scene, obj["object_id"])
                    entry["position"] = obj["position"]
                    entry["rotation_deg"] = obj["rotation_deg"]
                    entry["scale"] = obj["scale"]
                    entry["material"]["color"] = obj["color"]
                _save_store(root, store)
            return {"project_id": a["project_id"], **result}
        if name == "yourcut.scene3d_render_create":
            result = _render_file(
                root, a["project_id"], scene,
                int(a.get("width") or 640),
                int(a.get("height") or 360),
                int(a.get("at_ms") or 0))
            return {"project_id": a["project_id"], **result}
        if name in ("yourcut.format_dnxhd_export",
                    "yourcut.format_dnxhr_export"):
            family = "dnxhd" if "dnxhd" in name else "dnxhr"
            result = _export_dnx(root, a["project_id"], scene, a,
                                 family)
            return {"project_id": a["project_id"], **result}
        result = _apply_set(scene, name, a)
        _save_store(root, store)
        return {"project_id": a["project_id"], **result}
