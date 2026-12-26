"""Outils YourCut des 7 modes unifiés (intégration 2026-12-26).

Contexte : Mahmoudi a demandé un seul logiciel YourCut à 7 modes
(Montage central connecté, Animation, Sound, Photo & Design,
VFX & 3D, YourCut CapCut, YourCut Motion), bouton rond flottant,
export dans chaque mode, aucun mode IA/MCP ni Export séparé, et
chaque fonctionnalité utilisable par l'IA via le MCP unique.

Ce module branche les 10 commandes du noyau unifié
(``yourcut/web/core.js``, commandes web ``yourcut.<objet>.<verbe>``)
au serveur MCP du repo, sous les noms plats canoniques du registre
gelé (``yourcut.<objet>[_<qualificatif>]_<verbe>`` ; le gel et la
table des scopes interdisent les noms à points). Correspondance
exacte consignée dans ``yourcut/registry/features.json`` :

==============================  ==================================
commande web (core.js)          outil MCP repo
==============================  ==================================
yourcut.modes.list              yourcut.mode_list
yourcut.mode.switch             yourcut.mode_set
yourcut.project.get             yourcut.project_unified_get
yourcut.clip.add                yourcut.clip_create
yourcut.clip.update             yourcut.clip_update
yourcut.clip.delete             yourcut.clip_delete
yourcut.template.list           yourcut.template_unified_list
yourcut.template.apply          yourcut.template_apply
yourcut.template.add_to_montage yourcut.template_montage_create
yourcut.export.describe         yourcut.export_format_list
==============================  ==================================

``project_unified_get`` / ``template_unified_list`` sont distincts
de ``project_get`` / ``template_list`` existants (bundles et
catalogue Craft) : le projet unifié 7 modes est un magasin local
séparé (``.yourcut-unified-project.json`` à la racine du serveur,
écriture atomique), même schéma ``yourcut.unified/1`` que le noyau
web. Lectures directes ; écritures en approbation renforcée signée
+ ``idempotency_key``, même patron que ``extra_tools``.

Licences : code propre YourCut. YourCut CapCut prend pour projet
de référence CapCraft (bearcraft-studios/capcraft-android,
réimplémentation open source de CapCut Android, Kotlin + Rust,
bêta v0.0.4, AGPL-3.0-or-later ; CapCraft crédite lui-même
jub0t/Concat comme origine). Aucun code CapCraft ni Concat
(AGPL) n'a été lu ni copié : réimplémentation propre clean-room
depuis les fonctionnalités/comportements publics, ou module
séparé AGPL juridiquement propre si décidé et documenté au
registre. YourCut Motion : concepts AbsentMotion (Apache-2.0),
aucun code copié dans ce lot ; attribution/NOTICE requis si du
code est repris plus tard. « CapCut » est une marque tierce :
nom interne de mode, risque à traiter avant publication.
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any, Mapping

from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["MODES_TOOL_SPECS", "ModesToolError", "call_modes",
           "validate_modes", "MODES_READ_TOOLS", "MODES_WRITE_TOOLS",
           "MODES", "TEMPLATES", "WEB_COMMANDS"]

MODES = [
    {"id": "montage", "name": "YourCut Montage", "short": "Montage",
     "central": True, "existing_base": "craft/filmcraft"},
    {"id": "animation", "name": "YourCut Animation",
     "short": "Animation", "central": False,
     "existing_base": "craft/effectcraft"},
    {"id": "sound", "name": "YourCut Sound", "short": "Sound",
     "central": False, "existing_base": "craft/soundcraft"},
    {"id": "photo", "name": "YourCut Photo & Design",
     "short": "Photo", "central": False, "existing_base": None},
    {"id": "vfx", "name": "YourCut VFX & 3D", "short": "VFX & 3D",
     "central": False, "existing_base": None},
    {"id": "capcut", "name": "YourCut CapCut", "short": "CapCut",
     "central": False, "existing_base": None,
     "reference": "CapCraft (bearcraft-studios/capcraft-android, "
                  "AGPL-3.0-or-later) : réimplémentation propre "
                  "clean-room, aucun code AGPL lu/copié ; CapCraft "
                  "crédite lui-même jub0t/Concat comme origine"},
    {"id": "motion", "name": "YourCut Motion", "short": "Motion",
     "central": False, "existing_base": None,
     "reference": "AbsentMotion (Apache-2.0) : concepts adaptés, "
                  "aucun code copié dans ce lot"},
]
MODE_IDS = [m["id"] for m in MODES]
_MODE_BY_ID = {m["id"]: m for m in MODES}

# Templates utilisables du noyau unifié (mêmes ids/paramètres que
# yourcut/web/core.js ; le test de cohérence du registre vérifie la
# correspondance des outils, pas une copie de cette liste).
TEMPLATES = [
    {"id": "titre-royal", "name": "Titre royal", "mode": "animation",
     "category": "Titre", "text": "QUANTUM PRÉSENTE",
     "params": {"duration": 3.5, "color": "#93c5fd",
                "easing": "spring", "scale": 1.15}},
    {"id": "short-hook", "name": "Short — accroche", "mode": "capcut",
     "category": "Shorts", "text": "Attends la fin…",
     "params": {"duration": 5, "ratio": "9:16", "filter": "vivid",
                "captionStyle": "karaoke"}},
    {"id": "motion-logo", "name": "Motion — logo pop",
     "mode": "motion", "category": "Motion", "text": "YourCut",
     "params": {"duration": 2.5, "effect": "glow",
                "easing": "elastic", "rotation": 12}},
    {"id": "miniature", "name": "Miniature choc", "mode": "photo",
     "category": "Design", "text": "INCROYABLE !",
     "params": {"duration": 4, "brightness": 110, "contrast": 125,
                "saturation": 140}},
    {"id": "vfx-particules", "name": "VFX — particules",
     "mode": "vfx", "category": "VFX", "text": "ÉNERGIE",
     "params": {"duration": 4, "particles": 140, "rotation": 35,
                "glow": 28}},
    {"id": "sound-beat", "name": "Sound — beat simple",
     "mode": "sound", "category": "Audio", "text": "Beat Quantum",
     "params": {"duration": 4, "frequency": 220, "gain": 0.5,
                "tempo": 120}},
    {"id": "montage-intro", "name": "Montage — intro",
     "mode": "montage", "category": "Montage",
     "text": "Nouvelle vidéo",
     "params": {"duration": 3, "transition": "fondu",
                "color": "#1d4ed8"}},
]
TEMPLATE_IDS = [t["id"] for t in TEMPLATES]

EXPORT_FORMATS = {
    "montage": ["webm", "json projet"],
    "animation": ["webm", "json projet"],
    "sound": ["wav", "json projet"],
    "photo": ["png", "json projet"],
    "vfx": ["webm", "json projet"],
    "capcut": ["webm", "json projet"],
    "motion": ["webm", "json projet"],
}

# Commande web (core.js) -> outil MCP repo, source de la
# correspondance vérifiée par le test de cohérence du registre.
WEB_COMMANDS = {
    "yourcut.modes.list": "yourcut.mode_list",
    "yourcut.mode.switch": "yourcut.mode_set",
    "yourcut.project.get": "yourcut.project_unified_get",
    "yourcut.clip.add": "yourcut.clip_create",
    "yourcut.clip.update": "yourcut.clip_update",
    "yourcut.clip.delete": "yourcut.clip_delete",
    "yourcut.template.list": "yourcut.template_unified_list",
    "yourcut.template.apply": "yourcut.template_apply",
    "yourcut.template.add_to_montage":
        "yourcut.template_montage_create",
    "yourcut.export.describe": "yourcut.export_format_list",
}

_LOCK = threading.Lock()
_TRACKS = ["V1", "V2", "V3", "A1", "A2"]
_CLIP_TYPES = ["element", "title", "scene", "text", "audio",
               "image", "video"]


class ModesToolError(Exception):
    def __init__(self, code: str, message_fr: str):
        super().__init__(message_fr)
        self.code = code
        self.message_fr = message_fr


def _p(schema: dict, description: str) -> dict:
    return {**schema, "description": description}


def _spec(name, description, scope, properties, required, *,
          read_only=False, destructive=False):
    return {
        "name": name, "description": description, "scope": scope,
        "annotations": {"readOnlyHint": read_only,
                        "destructiveHint": destructive,
                        "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_MODE = _p({"type": "string", "enum": MODE_IDS},
           "Mode YourCut : montage (central), animation, sound, "
           "photo, vfx, capcut ou motion.")
_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement "
           "la même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au "
               "premier appel ; réappelle avec les mêmes "
               "paramètres après approbation humaine dans YourCut.")
_PARAMS = _p({"type": "object"},
             "Paramètres libres de l'élément (couleur, easing, "
             "effet…), fusionnés avec ceux existants.")
_TEMPLATE_ID = _p({"type": "string", "enum": TEMPLATE_IDS},
                  "Identifiant du template unifié (voir "
                  "yourcut.template_unified_list).")


def _write_props(extra: Mapping[str, Any]) -> dict:
    return {**extra, "idempotency_key": _IDEM,
            "approval_request_id": _APPROVAL}


MODES_TOOL_SPECS: list[dict[str, Any]] = [
    _spec("yourcut.mode_list",
          "Liste les 7 modes YourCut du logiciel unifié (Montage "
          "central connecté, Animation, Sound, Photo & Design, "
          "VFX & 3D, YourCut CapCut, YourCut Motion) et le mode "
          "actif du projet unifié. Lecture seule.", SCOPE_READ,
          {}, [], read_only=True),
    _spec("yourcut.mode_set",
          "Change le mode actif du projet unifié 7 modes (même "
          "action que le bouton rond flottant). Approbation "
          "renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({"mode": _MODE}),
          ["mode", "idempotency_key"]),
    _spec("yourcut.project_unified_get",
          "Lit le projet central unifié 7 modes (mode actif, "
          "clips du Montage, révision). Distinct de "
          "yourcut.project_get (bundles Craft). Lecture seule.",
          SCOPE_READ, {}, [], read_only=True),
    _spec("yourcut.clip_create",
          "Ajoute un clip/élément au Montage central du projet "
          "unifié, depuis n'importe quel mode. Approbation "
          "renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "title": _p({"type": "string", "maxLength": 200},
                          "Titre du clip (défaut : nom du mode "
                          "source)."),
              "text": _p({"type": "string", "maxLength": 2000,
                          "default": ""},
                         "Texte affiché par le clip."),
              "type": _p({"type": "string", "enum": _CLIP_TYPES,
                          "default": "element"},
                         "Type d'élément du clip."),
              "start": _p({"type": "number", "minimum": 0,
                           "maximum": 86400},
                          "Début en secondes sur la piste "
                          "(défaut : après le dernier clip de la "
                          "piste)."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400, "default": 3},
                             "Durée en secondes."),
              "track": _p({"type": "string", "enum": _TRACKS},
                          "Piste du Montage (défaut : A1 pour "
                          "sound, V2 sinon)."),
              "source_mode": _p({"type": "string",
                                 "enum": MODE_IDS},
                                "Mode d'origine de l'élément "
                                "(défaut : mode actif)."),
              "color": _p({"type": "string",
                           "pattern": r"^#[0-9a-fA-F]{6}$"},
                          "Couleur du clip au format #rrggbb "
                          "(défaut : couleur du mode)."),
              "params": _PARAMS,
          }), ["idempotency_key"]),
    _spec("yourcut.clip_update",
          "Modifie un clip du Montage central du projet unifié "
          "(titre, texte, début, durée, piste, paramètres). "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "id": _p({"type": "string", "minLength": 1,
                        "maxLength": 128},
                       "Identifiant du clip (voir "
                       "yourcut.project_unified_get)."),
              "title": _p({"type": "string", "maxLength": 200},
                          "Nouveau titre du clip."),
              "text": _p({"type": "string", "maxLength": 2000},
                         "Nouveau texte affiché."),
              "start": _p({"type": "number", "minimum": 0,
                           "maximum": 86400},
                          "Nouveau début en secondes."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400},
                             "Nouvelle durée en secondes."),
              "track": _p({"type": "string", "enum": _TRACKS},
                          "Nouvelle piste du Montage."),
              "params": _PARAMS,
          }), ["id", "idempotency_key"]),
    _spec("yourcut.clip_delete",
          "Supprime un clip du Montage central du projet unifié. "
          "Approbation renforcée sur l'appareil.", SCOPE_WRITE,
          _write_props({
              "id": _p({"type": "string", "minLength": 1,
                        "maxLength": 128},
                       "Identifiant du clip à supprimer."),
          }), ["id", "idempotency_key"], destructive=True),
    _spec("yourcut.template_unified_list",
          "Liste les templates utilisables du logiciel unifié "
          "7 modes, filtrables par mode. Distinct de "
          "yourcut.template_list (catalogue Craft). Lecture "
          "seule.", SCOPE_READ,
          {"mode": _p({"type": "string", "enum": MODE_IDS},
                      "Ne lister que les templates de ce mode "
                      "(optionnel).")},
          [], read_only=True),
    _spec("yourcut.template_apply",
          "Ouvre un template unifié dans son mode avec "
          "texte/paramètres modifiés et renvoie le brouillon, "
          "sans rien enregistrer (yourcut.template_montage_create "
          "ajoute le résultat au Montage). Lecture seule.",
          SCOPE_READ,
          {"template_id": _TEMPLATE_ID,
           "title": _p({"type": "string", "maxLength": 200},
                       "Titre du brouillon (défaut : nom du "
                       "template)."),
           "text": _p({"type": "string", "maxLength": 2000},
                      "Texte modifié (défaut : texte du "
                      "template)."),
           "duration": _p({"type": "number", "minimum": 0.1,
                           "maximum": 86400},
                          "Durée en secondes (défaut : durée du "
                          "template)."),
           "params": _PARAMS},
          ["template_id"], read_only=True),
    _spec("yourcut.template_montage_create",
          "Applique un template unifié (texte/paramètres "
          "modifiables) et ajoute le résultat comme clip "
          "éditable au Montage central ; le mode actif redevient "
          "montage. Approbation renforcée sur l'appareil.",
          SCOPE_WRITE,
          _write_props({
              "template_id": _TEMPLATE_ID,
              "title": _p({"type": "string", "maxLength": 200},
                          "Titre du clip créé (défaut : nom du "
                          "template)."),
              "text": _p({"type": "string", "maxLength": 2000},
                         "Texte modifié (défaut : texte du "
                         "template)."),
              "duration": _p({"type": "number", "minimum": 0.1,
                              "maximum": 86400},
                             "Durée en secondes (défaut : durée "
                             "du template)."),
              "params": _PARAMS,
          }), ["template_id", "idempotency_key"]),
    _spec("yourcut.export_format_list",
          "Décrit les formats d'export disponibles dans chaque "
          "mode (export présent dans chaque mode, jamais un mode "
          "Export séparé). Lecture seule.", SCOPE_READ,
          {"mode": _p({"type": "string", "enum": MODE_IDS},
                      "Mode dont décrire l'export (défaut : mode "
                      "actif du projet unifié).")},
          [], read_only=True),
]

MODES_READ_TOOLS = tuple(s["name"] for s in MODES_TOOL_SPECS
                         if s["scope"] == SCOPE_READ)
MODES_WRITE_TOOLS = tuple(s["name"] for s in MODES_TOOL_SPECS
                          if s["scope"] == SCOPE_WRITE)
_BY_NAME = {s["name"]: s for s in MODES_TOOL_SPECS}


# ---------------------------------------------------------------------------
# Magasin du projet unifié (même schéma que yourcut/web/core.js)
# ---------------------------------------------------------------------------

def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-unified-project.json"


def _default_project() -> dict:
    return {
        "schema": "yourcut.unified/1",
        "id": "project-" + secrets.token_hex(6),
        "name": "Projet YourCut",
        "activeMode": "montage",
        "playhead": 0,
        "ratio": "16:9",
        "revision": 0,
        "clips": [
            {"id": "clip-" + secrets.token_hex(6), "type": "title",
             "title": "Intro Quantum", "text": "YourCut",
             "start": 0, "duration": 3, "track": "V2",
             "color": "#1d4ed8", "sourceMode": "montage",
             "params": {"transition": "fondu"}},
            {"id": "clip-" + secrets.token_hex(6), "type": "scene",
             "title": "Plan principal",
             "text": "Ton montage commence ici", "start": 0,
             "duration": 6, "track": "V1", "color": "#0f2a63",
             "sourceMode": "montage", "params": {}},
        ],
        "assets": [],
        "history": [],
    }


def _load_project(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return _default_project()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ModesToolError(
            "unified_store_corrupt",
            "Projet unifié illisible sur l'appareil ; rien n'a "
            "été modifié.") from None
    if (not isinstance(data, dict)
            or data.get("schema") != "yourcut.unified/1"
            or not isinstance(data.get("clips"), list)):
        raise ModesToolError(
            "unified_store_corrupt",
            "Projet unifié invalide sur l'appareil ; rien n'a "
            "été modifié.")
    data.setdefault("revision", 0)
    data.setdefault("history", [])
    if data.get("activeMode") not in MODE_IDS:
        data["activeMode"] = "montage"
    return data


def _save_project(root: Path, project: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(project, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Validation (avant toute demande d'approbation)
# ---------------------------------------------------------------------------

def _check_value(name: str, key: str, value: Any, prop: dict) -> None:
    def bad(why: str) -> ModesToolError:
        return ModesToolError(
            "invalid_argument", f"{name} : {key} {why}.")
    kind = prop.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise bad("doit être une chaîne")
        if "minLength" in prop and len(value) < prop["minLength"]:
            raise bad("trop court")
        if "maxLength" in prop and len(value) > prop["maxLength"]:
            raise bad("trop long")
        if "pattern" in prop and not re.match(prop["pattern"],
                                              value):
            raise bad("format invalide")
        if "enum" in prop and value not in prop["enum"]:
            raise bad(f"valeur hors {prop['enum']}")
    elif kind == "number":
        if (isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)):
            raise bad("doit être un nombre fini")
        if "minimum" in prop and value < prop["minimum"]:
            raise bad(f"< {prop['minimum']}")
        if "maximum" in prop and value > prop["maximum"]:
            raise bad(f"> {prop['maximum']}")
    elif kind == "object":
        if not isinstance(value, dict):
            raise bad("doit être un objet")


def validate_modes(root: Path, name: str,
                   args: Mapping[str, Any]) -> dict:
    """Valide complètement ; retourne les paramètres figés."""
    spec = _BY_NAME.get(name)
    if spec is None:
        raise ModesToolError("unknown_tool",
                             f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        raise ModesToolError(
            "invalid_argument",
            f"Paramètre(s) non autorisé(s) pour {name} : "
            + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            raise ModesToolError(
                "invalid_argument",
                f"Paramètre requis manquant pour {name} : {req}")
    for key, value in args.items():
        if value is not None:
            _check_value(name, key, value, props[key])
    if name == "yourcut.clip_update" and not any(
            args.get(k) is not None for k in
            ("title", "text", "start", "duration", "track",
             "params")):
        raise ModesToolError(
            "invalid_argument",
            "Rien à modifier : donne au moins un champ du clip.")
    return {k: v for k, v in args.items()
            if k != "approval_request_id"}


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def _next_start(project: dict, track: str) -> float:
    ends = [c.get("start", 0) + c.get("duration", 0)
            for c in project["clips"] if c.get("track") == track]
    return max(ends) if ends else 0


def _add_clip(project: dict, args: Mapping[str, Any]) -> dict:
    mode_id = args.get("source_mode") or project["activeMode"]
    mode = _MODE_BY_ID[mode_id]
    track = args.get("track") or ("A1" if mode_id == "sound"
                                  else "V2")
    clip = {
        "id": "clip-" + secrets.token_hex(6),
        "type": args.get("type", "element"),
        "title": args.get("title") or mode["short"],
        "text": args.get("text", ""),
        "start": (args["start"] if args.get("start") is not None
                  else _next_start(project, track)),
        "duration": args.get("duration", 3),
        "track": track,
        "color": args.get("color") or "#3b82f6",
        "sourceMode": mode_id,
        "params": dict(args.get("params") or {}),
    }
    project["clips"].append(clip)
    project["history"].append(
        {"action": "clip.add", "clipId": clip["id"],
         "mode": mode_id})
    return clip


def _apply_template(args: Mapping[str, Any]) -> tuple[dict, dict]:
    template = next(t for t in TEMPLATES
                    if t["id"] == args["template_id"])
    draft = {
        "title": args.get("title") or template["name"],
        "text": (template["text"] if args.get("text") is None
                 else args["text"]),
        "duration": (template["params"].get("duration", 3)
                     if args.get("duration") is None
                     else args["duration"]),
        "params": {**template["params"],
                   **(args.get("params") or {})},
        "sourceMode": template["mode"],
    }
    return template, draft


def call_modes(root: Path, name: str,
               args: Mapping[str, Any]) -> dict:
    root = Path(root)
    args = dict(args)
    with _LOCK:
        if name == "yourcut.mode_list":
            project = _load_project(root)
            return {"modes": MODES,
                    "active_mode": project["activeMode"],
                    "central_mode": "montage"}
        if name == "yourcut.project_unified_get":
            return {"project": _load_project(root)}
        if name == "yourcut.template_unified_list":
            templates = [t for t in TEMPLATES
                         if args.get("mode") is None
                         or t["mode"] == args["mode"]]
            return {"templates": templates,
                    "total": len(templates)}
        if name == "yourcut.template_apply":
            template, draft = _apply_template(args)
            return {"template": template, "draft": draft,
                    "active_mode": template["mode"],
                    "saved": False}
        if name == "yourcut.export_format_list":
            mode_id = args.get("mode") or \
                _load_project(root)["activeMode"]
            return {"mode": mode_id,
                    "formats": EXPORT_FORMATS[mode_id],
                    "formats_par_mode": EXPORT_FORMATS}
        # Écritures (approbation renforcée déjà vérifiée par le
        # serveur avant cet appel).
        project = _load_project(root)
        if name == "yourcut.mode_set":
            project["activeMode"] = args["mode"]
            result = {"active_mode": args["mode"]}
        elif name == "yourcut.clip_create":
            result = {"clip": _add_clip(project, args)}
        elif name == "yourcut.clip_update":
            clip = next((c for c in project["clips"]
                         if c["id"] == args["id"]), None)
            if clip is None:
                raise ModesToolError(
                    "clip_not_found",
                    f"Clip introuvable dans le projet unifié : "
                    f"{args['id']}. Voir "
                    "yourcut.project_unified_get.")
            for key in ("title", "text", "start", "duration",
                        "track"):
                if args.get(key) is not None:
                    clip[key] = args[key]
            if args.get("params"):
                clip["params"] = {**clip.get("params", {}),
                                  **args["params"]}
            result = {"clip": clip}
        elif name == "yourcut.clip_delete":
            before = len(project["clips"])
            project["clips"] = [c for c in project["clips"]
                                if c["id"] != args["id"]]
            result = {"deleted": before - len(project["clips"])}
        elif name == "yourcut.template_montage_create":
            template, draft = _apply_template(args)
            clip = _add_clip(project, {
                "title": draft["title"], "text": draft["text"],
                "duration": draft["duration"],
                "source_mode": draft["sourceMode"],
                "params": draft["params"]})
            project["activeMode"] = "montage"
            result = {"template": template, "clip": clip,
                      "active_mode": "montage"}
        else:
            raise ModesToolError("unknown_tool",
                                 f"Outil inconnu : {name}")
        project["revision"] = project.get("revision", 0) + 1
        _save_project(root, project)
        result["revision"] = project["revision"]
        return result
