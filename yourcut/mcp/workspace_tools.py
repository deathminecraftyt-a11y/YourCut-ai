"""Fenêtres, espaces, panneaux, modes, raccourcis, préférences.

Lot wave02 (2026-12-27), IDs matrice 15-22, 27, 30 :

- 15 plusieurs fenêtres : ouvrir/fermer/focaliser des fenêtres
  (vue + projet optionnel validé + bornes), liste relue ;
- 16/17 espaces de travail : presets, création, duplication,
  renommage, thème/accent, activation, suppression ;
- 18 disposition des panneaux : visibilité, dock, ordre ;
- 19 panneaux redimensionnables : tailles bornées ;
- 20 panneaux détachables : flottant avec bornes, re-dock ;
- 21/22 plein écran / cinéma : mode persisté, cinéma mémorise
  s'il venait du plein écran et y retourne à la sortie ;
- 27 raccourcis personnalisables : défauts + surcharges,
  conflit de touche refusé, reset ;
- 30 préférences globales : liste blanche typée, reset.

État réel persisté atomiquement dans la racine des bundles
(``.yourcut-workspace.json``, révision incrémentée à chaque
mutation) et relu par ``yourcut.workspace_get``, y compris après
redémarrage du serveur. Limite honnête : c'est l'état local de
l'appareil que l'interface consomme ; aucun rendu de fenêtre OS
ni bascule plein écran matérielle n'est prétendu ici.
Écritures en approbation renforcée, validation complète avant
dépôt de la demande (même patron que extra/modes/media).
"""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Mapping

from yourcut.mcp.scopes import SCOPE_READ, SCOPE_WRITE

__all__ = ["WORKSPACE_TOOL_SPECS", "WorkspaceToolError",
           "call_workspace", "validate_workspace",
           "WORKSPACE_READ_TOOLS", "WORKSPACE_WRITE_TOOLS"]

_ID = {"type": "string",
       "pattern": r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}$"}
_LOCK = threading.Lock()
_PANELS = ("media", "preview", "timeline", "inspector",
           "audio_mixer", "effects", "captions", "history")
_DOCKS = ("left", "right", "top", "bottom", "floating")
_VIEWS = ("projects", "timeline", "preview", "audio",
          "effects", "captions")
_MODES = ("normal", "fullscreen", "cinema")
_THEMES = ("dark", "light", "system")
_ACTIONS = (
    "window_open", "window_close", "window_focus",
    "workspace_create", "workspace_update", "workspace_duplicate",
    "workspace_delete", "workspace_activate",
    "panel_update", "panel_resize", "panel_detach", "panel_dock",
    "mode_set", "shortcut_set", "shortcut_reset",
    "preferences_update", "preferences_reset")
_SHORTCUT_DEFAULTS = {
    "playback.play_pause": "Space",
    "edit.undo": "Ctrl+Z",
    "edit.redo": "Ctrl+Shift+Z",
    "timeline.split": "S",
    "timeline.delete": "Delete",
    "view.fullscreen": "F11",
    "view.cinema": "Ctrl+Shift+C",
    "project.save": "Ctrl+S",
}
# Préférences globales : liste blanche typée (jamais prefs.* brut).
_PREFS = {
    "theme": ("enum", _THEMES, "dark"),
    "language": ("enum", ("fr", "en"), "fr"),
    "autosave_enabled": ("bool", None, True),
    "autosave_interval_s": ("int", (10, 3600), 120),
    "confirm_before_delete": ("bool", None, True),
    "show_tooltips": ("bool", None, True),
    "ui_scale_percent": ("int", (80, 150), 100),
}
_BINDING_RE = re.compile(
    r"^(?:(?:Ctrl|Alt|Shift|Cmd)\+)*"
    r"(?:[A-Za-z0-9]|F(?:[1-9]|1[0-2])|Space|Delete|Backspace|"
    r"Enter|Escape|Tab|Home|End|PageUp|PageDown|"
    r"ArrowUp|ArrowDown|ArrowLeft|ArrowRight)$")
_MAX_WINDOWS = 8


class WorkspaceToolError(Exception):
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
                        "idempotentHint": True,
                        "openWorldHint": False},
        "inputSchema": {"type": "object", "properties": properties,
                        "required": required,
                        "additionalProperties": False},
        "outputSchema": {"type": "object",
                         "additionalProperties": True},
    }


_IDEM = _p({"type": "string", "minLength": 1, "maxLength": 256},
           "Clé unique de cette écriture : réutilise exactement la "
           "même en cas de réessai pour ne pas créer de doublon.")
_APPROVAL = _p({"type": "string", "minLength": 1, "maxLength": 128},
               "Identifiant de demande d'approbation reçu au premier "
               "appel ; réappelle avec les mêmes paramètres après "
               "approbation humaine dans YourCut.")
_INT = lambda lo, hi, d: _p({"type": "integer", "minimum": lo,
                            "maximum": hi}, d)  # noqa: E731

WORKSPACE_TOOL_SPECS = [
    _spec(
        "yourcut.workspace_get",
        "Lit l'état persistant de l'espace de travail : fenêtres "
        "ouvertes, espaces (presets et personnalisés), disposition "
        "et tailles des panneaux, panneaux détachés, mode normal/"
        "plein écran/cinéma, raccourcis effectifs et préférences "
        "globales. Lecture seule.",
        SCOPE_READ,
        {"section": _p({"type": "string",
                        "enum": ["all", "windows", "workspaces",
                                 "layout", "mode", "shortcuts",
                                 "preferences"]},
                       "Partie à lire (défaut : all)."),
         "workspace_id": _p(_ID, "Espace visé pour section=layout "
                                 "(défaut : espace actif).")},
        [], read_only=True),
    _spec(
        "yourcut.workspace_set",
        "Modifie l'espace de travail persistant selon action : "
        "window_open/close/focus (plusieurs fenêtres), "
        "workspace_create/update/duplicate/delete/activate "
        "(espaces personnalisables), panel_update (disposition), "
        "panel_resize (tailles bornées), panel_detach/panel_dock "
        "(panneaux détachables), mode_set normal/fullscreen/"
        "cinema, shortcut_set/shortcut_reset (raccourcis, conflit "
        "refusé), preferences_update/preferences_reset "
        "(préférences globales typées). Relu par "
        "yourcut.workspace_get. Écriture approuvée renforcée.",
        SCOPE_WRITE,
        {"action": _p({"type": "string", "enum": list(_ACTIONS)},
                      "Action à appliquer (voir description)."),
         "window_id": _p(_ID, "Fenêtre visée (close/focus)."),
         "view": _p({"type": "string", "enum": list(_VIEWS)},
                    "Vue de la fenêtre à ouvrir."),
         "project_id": _p(_ID, "Projet affiché dans la fenêtre "
                               "(optionnel, doit exister)."),
         "workspace_id": _p(_ID, "Espace visé ou à créer."),
         "name": _p({"type": "string", "minLength": 1,
                     "maxLength": 80}, "Nom de l'espace."),
         "preset": _p({"type": "string",
                       "enum": ["montage", "audio", "couleur",
                                "vertical"]},
                      "Preset de panneaux de départ."),
         "theme": _p({"type": "string", "enum": list(_THEMES)},
                     "Thème de l'espace : dark, light, system."),
         "accent": _p({"type": "string",
                       "pattern": r"^#[0-9A-Fa-f]{6}$"},
                      "Couleur d'accent de l'espace, ex. #7C4DFF."),
         "panel_id": _p({"type": "string", "enum": list(_PANELS)},
                        "Panneau visé."),
         "visible": _p({"type": "boolean"},
                       "true = panneau affiché, false = masqué."),
         "dock": _p({"type": "string", "enum": list(_DOCKS)},
                    "Côté d'ancrage du panneau."),
         "order": _INT(0, 99, "Position du panneau dans son dock."),
         "width_px": _INT(160, 3840, "Largeur en pixels (bornée)."),
         "height_px": _INT(120, 2160, "Hauteur en pixels (bornée)."),
         "x": _INT(-3840, 7680, "Position X (fenêtre/panneau "
                                 "flottant)."),
         "y": _INT(-2160, 4320, "Position Y (fenêtre/panneau "
                                 "flottant)."),
         "mode": _p({"type": "string", "enum": list(_MODES)},
                    "Mode d'affichage : normal, fullscreen, cinema."),
         "command_id": _p(
             {"type": "string", "enum": sorted(_SHORTCUT_DEFAULTS)},
             "Commande dont on change le raccourci."),
         "binding": _p({"type": "string", "maxLength": 40},
                       "Nouvelle touche, ex. Ctrl+Alt+S ou F9."),
         "preferences": _p(
             {"type": "object", "additionalProperties": True},
             "Préférences globales à changer (clés typées : theme, "
             "language, autosave_enabled, autosave_interval_s, "
             "confirm_before_delete, show_tooltips, "
             "ui_scale_percent)."),
         "idempotency_key": _IDEM,
         "approval_request_id": _APPROVAL},
        ["action", "idempotency_key"]),
]

WORKSPACE_READ_TOOLS = tuple(s["name"] for s in WORKSPACE_TOOL_SPECS
                             if s["scope"] == SCOPE_READ)
WORKSPACE_WRITE_TOOLS = tuple(s["name"] for s in WORKSPACE_TOOL_SPECS
                              if s["scope"] == SCOPE_WRITE)
_BY_NAME = {s["name"]: s for s in WORKSPACE_TOOL_SPECS}


# ---------------------------------------------------------------------------
# État persistant
# ---------------------------------------------------------------------------

def _panel(dock, order, width, height, visible=True):
    return {"visible": visible, "dock": dock, "order": order,
            "width_px": width, "height_px": height,
            "x": None, "y": None}


def _preset_panels(preset: str) -> dict:
    panels = {
        "media": _panel("left", 0, 320, 600),
        "preview": _panel("top", 0, 960, 540),
        "timeline": _panel("bottom", 0, 1280, 320),
        "inspector": _panel("right", 0, 340, 600),
        "audio_mixer": _panel("right", 1, 340, 320, False),
        "effects": _panel("left", 1, 320, 480, False),
        "captions": _panel("right", 2, 340, 320, False),
        "history": _panel("left", 2, 320, 320, False),
    }
    if preset == "audio":
        panels["audio_mixer"].update(visible=True, dock="bottom",
                                     order=1, height_px=360)
        panels["inspector"]["visible"] = False
    elif preset == "couleur":
        panels["effects"].update(visible=True, dock="right",
                                 order=0)
        panels["inspector"]["order"] = 1
        panels["media"]["visible"] = False
    elif preset == "vertical":
        panels["preview"].update(width_px=540, height_px=960)
        panels["media"]["visible"] = False
    return panels


def _default_state() -> dict:
    return {
        "version": 1, "revision": 0,
        "active_workspace_id": "montage",
        "display_mode": "normal", "cinema_was_fullscreen": False,
        "workspaces": {
            "montage": {"name": "Montage", "preset": "montage",
                        "theme": "dark", "accent": "#7C4DFF",
                        "panels": _preset_panels("montage")},
            "audio": {"name": "Audio", "preset": "audio",
                      "theme": "dark", "accent": "#00BFA5",
                      "panels": _preset_panels("audio")},
        },
        "windows": [], "shortcut_overrides": {},
        "preferences": {k: v[2] for k, v in _PREFS.items()},
    }


def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-workspace.json"


def _load(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return _default_state()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise WorkspaceToolError(
            "workspace_store_corrupt",
            "État d'espace de travail illisible sur l'appareil ; "
            "rien n'a été modifié.") from None
    if not isinstance(data, dict) or not isinstance(
            data.get("workspaces"), dict) or not data["workspaces"]:
        raise WorkspaceToolError("workspace_store_corrupt",
                                 "État d'espace de travail invalide.")
    base = _default_state()
    for key, value in base.items():
        data.setdefault(key, value)
    return data


def _save(root: Path, state: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def _require_project(root: Path, project_id: str) -> None:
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
            return
    raise WorkspaceToolError(
        "project_not_found",
        f"Projet introuvable sur l'appareil : {project_id}.")


# ---------------------------------------------------------------------------
# Validation (avant approbation, rejouée à l'exécution)
# ---------------------------------------------------------------------------

def _err(message: str):
    raise WorkspaceToolError("invalid_argument", message)


def _check_int(args, key, lo, hi, *, required=False):
    value = args.get(key)
    if value is None:
        if required:
            _err(f"{key} requis pour cette action.")
        return
    if isinstance(value, bool) or not isinstance(value, int) \
            or not lo <= value <= hi:
        _err(f"{key} doit être un entier entre {lo} et {hi}.")


def _normalize_binding(binding: str) -> str:
    parts = binding.strip().split("+")
    mods = [p for p in parts[:-1]]
    key = parts[-1]
    order = ["Ctrl", "Alt", "Shift", "Cmd"]
    mods = sorted({m.capitalize() if m.lower() != "cmd" else "Cmd"
                   for m in mods}, key=order.index) \
        if all(m.capitalize() in order or m.lower() == "cmd"
               for m in mods) else mods
    if len(key) == 1:
        key = key.upper()
    elif key.lower().startswith("f") and key[1:].isdigit():
        key = key.upper()
    else:
        key = key[:1].upper() + key[1:]
    return "+".join(mods + [key])


def _effective_shortcuts(state: dict) -> dict:
    return {**_SHORTCUT_DEFAULTS, **state["shortcut_overrides"]}


def _validate_preferences(prefs: Any) -> dict:
    if not isinstance(prefs, dict) or not prefs:
        _err("preferences doit être un objet non vide.")
    clean = {}
    for key, value in prefs.items():
        if key not in _PREFS:
            _err(f"Préférence inconnue : {key}. Clés autorisées : "
                 + ", ".join(sorted(_PREFS)) + ".")
        kind, rule, _default = _PREFS[key]
        if kind == "bool" and not isinstance(value, bool):
            _err(f"{key} doit être true ou false.")
        if kind == "enum" and value not in rule:
            _err(f"{key} doit valoir : {', '.join(rule)}.")
        if kind == "int" and (isinstance(value, bool)
                              or not isinstance(value, int)
                              or not rule[0] <= value <= rule[1]):
            _err(f"{key} doit être un entier entre {rule[0]} "
                 f"et {rule[1]}.")
        clean[key] = value
    return clean


def _workspace(state: dict, args: Mapping) -> tuple[str, dict]:
    wid = args.get("workspace_id") or state["active_workspace_id"]
    ws = state["workspaces"].get(wid)
    if ws is None:
        raise WorkspaceToolError(
            "workspace_not_found", f"Espace introuvable : {wid}.")
    return wid, ws


def _validate_action(root: Path, state: dict, args: dict) -> None:
    action = args["action"]
    if action == "window_open":
        if args.get("view") not in _VIEWS:
            _err("view requis : " + ", ".join(_VIEWS) + ".")
        if len(state["windows"]) >= _MAX_WINDOWS:
            _err(f"Maximum {_MAX_WINDOWS} fenêtres ouvertes.")
        if args.get("project_id"):
            _require_project(root, str(args["project_id"]))
        _check_int(args, "x", -3840, 7680)
        _check_int(args, "y", -2160, 4320)
        _check_int(args, "width_px", 320, 3840)
        _check_int(args, "height_px", 240, 2160)
    elif action in ("window_close", "window_focus"):
        if not args.get("window_id"):
            _err("window_id requis.")
        if not any(w["window_id"] == args["window_id"]
                   for w in state["windows"]):
            raise WorkspaceToolError(
                "window_not_found",
                f"Fenêtre introuvable : {args['window_id']}.")
    elif action == "workspace_create":
        if not str(args.get("name") or "").strip():
            _err("name requis pour créer un espace.")
        wid = args.get("workspace_id")
        if wid and wid in state["workspaces"]:
            _err(f"Espace déjà existant : {wid}.")
        if args.get("preset", "montage") not in (
                "montage", "audio", "couleur", "vertical"):
            _err("preset inconnu.")
    elif action in ("workspace_update", "workspace_duplicate",
                    "workspace_delete", "workspace_activate"):
        wid, _ws = _workspace(state, args)
        if action == "workspace_update" and not any(
                args.get(k) is not None
                for k in ("name", "theme", "accent")):
            _err("Rien à modifier : donne name, theme et/ou accent.")
        if action == "workspace_delete":
            if len(state["workspaces"]) <= 1:
                _err("Impossible de supprimer le dernier espace.")
            if wid == state["active_workspace_id"]:
                _err("Active un autre espace avant de supprimer "
                     "celui-ci.")
    elif action in ("panel_update", "panel_resize",
                    "panel_detach", "panel_dock"):
        _wid, ws = _workspace(state, args)
        panel_id = args.get("panel_id")
        if panel_id not in _PANELS:
            _err("panel_id requis : " + ", ".join(_PANELS) + ".")
        panel = ws["panels"][panel_id]
        if action == "panel_update":
            if not any(args.get(k) is not None for k in
                       ("visible", "dock", "order")):
                _err("Rien à modifier : visible, dock et/ou order.")
            if args.get("dock") is not None \
                    and args["dock"] not in _DOCKS:
                _err("dock inconnu.")
            _check_int(args, "order", 0, 99)
            if args.get("visible") is False and panel["visible"] \
                    and sum(1 for p in ws["panels"].values()
                            if p["visible"]) <= 1:
                _err("Impossible de masquer le dernier panneau "
                     "visible.")
        elif action == "panel_resize":
            if args.get("width_px") is None \
                    and args.get("height_px") is None:
                _err("width_px et/ou height_px requis.")
            _check_int(args, "width_px", 160, 3840)
            _check_int(args, "height_px", 120, 2160)
        elif action == "panel_detach":
            if panel["dock"] == "floating":
                _err("Panneau déjà détaché.")
            if sum(1 for p in ws["panels"].values()
                   if p["visible"] and p["dock"] != "floating") <= 1 \
                    and panel["visible"]:
                _err("Impossible de détacher le dernier panneau "
                     "ancré visible.")
            _check_int(args, "x", -3840, 7680)
            _check_int(args, "y", -2160, 4320)
            _check_int(args, "width_px", 160, 3840)
            _check_int(args, "height_px", 120, 2160)
        elif action == "panel_dock":
            if panel["dock"] != "floating":
                _err("Panneau non détaché : rien à re-ancrer.")
            if args.get("dock") in (None, "floating"):
                _err("dock d'ancrage requis : left, right, top "
                     "ou bottom.")
    elif action == "mode_set":
        if args.get("mode") not in _MODES:
            _err("mode requis : normal, fullscreen ou cinema.")
    elif action == "shortcut_set":
        command = args.get("command_id")
        if command not in _SHORTCUT_DEFAULTS:
            _err("command_id inconnu.")
        binding = args.get("binding")
        if not isinstance(binding, str) or not _BINDING_RE.match(
                _normalize_binding(binding)):
            _err("binding invalide, ex. Ctrl+Alt+S, F9, Space.")
        normalized = _normalize_binding(binding)
        for other, taken in _effective_shortcuts(state).items():
            if other != command and taken == normalized:
                raise WorkspaceToolError(
                    "shortcut_conflict",
                    f"{normalized} est déjà le raccourci de "
                    f"{other}.")
    elif action == "shortcut_reset":
        if args.get("command_id") is not None and \
                args["command_id"] not in _SHORTCUT_DEFAULTS:
            _err("command_id inconnu.")
    elif action == "preferences_update":
        _validate_preferences(args.get("preferences"))
    elif action == "preferences_reset":
        pass
    else:  # pragma: no cover - enum du schéma
        _err(f"Action inconnue : {action}.")


def validate_workspace(root: Path, name: str,
                       args: Mapping[str, Any]) -> dict:
    spec = _BY_NAME.get(name)
    if spec is None:
        raise WorkspaceToolError("unknown_tool",
                                 f"Outil inconnu : {name}")
    props = spec["inputSchema"]["properties"]
    unknown = sorted(set(args) - set(props))
    if unknown:
        _err(f"Paramètre(s) non autorisé(s) pour {name} : "
             + ", ".join(unknown))
    for req in spec["inputSchema"]["required"]:
        if args.get(req) is None:
            _err(f"Paramètre requis manquant pour {name} : {req}")
    clean = {k: v for k, v in args.items()
             if k != "approval_request_id"}
    if name == "yourcut.workspace_set":
        if clean.get("action") not in _ACTIONS:
            _err("action requise : " + ", ".join(_ACTIONS) + ".")
        with _LOCK:
            _validate_action(Path(root), _load(Path(root)), clean)
    return clean


# ---------------------------------------------------------------------------
# Exécution
# ---------------------------------------------------------------------------

def _public_state(state: dict, section: str = "all",
                  workspace_id: str | None = None) -> dict:
    wid, ws = _workspace(state, {"workspace_id": workspace_id})
    out: dict[str, Any] = {
        "revision": state["revision"],
        "active_workspace_id": state["active_workspace_id"],
        "display_mode": state["display_mode"],
        "cinema_was_fullscreen": state["cinema_was_fullscreen"],
    }
    if section in ("all", "windows"):
        out["windows"] = copy.deepcopy(state["windows"])
    if section in ("all", "workspaces"):
        out["workspaces"] = {
            k: {f: v[f] for f in ("name", "preset", "theme",
                                   "accent")}
            for k, v in sorted(state["workspaces"].items())}
    if section in ("all", "layout"):
        out["layout"] = {"workspace_id": wid,
                         "panels": copy.deepcopy(ws["panels"])}
    if section in ("all", "shortcuts"):
        out["shortcuts"] = _effective_shortcuts(state)
        out["shortcut_overrides"] = dict(
            state["shortcut_overrides"])
    if section in ("all", "preferences"):
        out["preferences"] = dict(state["preferences"])
    return out


def _apply(root: Path, state: dict, args: dict) -> dict:
    action = args["action"]
    extra: dict[str, Any] = {}
    if action == "window_open":
        window = {
            "window_id": f"win_{secrets.token_hex(6)}",
            "view": args["view"],
            "project_id": args.get("project_id"),
            "workspace_id": state["active_workspace_id"],
            "x": args.get("x", 80 + 40 * len(state["windows"])),
            "y": args.get("y", 60 + 40 * len(state["windows"])),
            "width_px": args.get("width_px", 1280),
            "height_px": args.get("height_px", 800),
            "focused": True, "opened_at": int(time.time()),
        }
        for w in state["windows"]:
            w["focused"] = False
        state["windows"].append(window)
        extra["window"] = copy.deepcopy(window)
    elif action in ("window_close", "window_focus"):
        if action == "window_close":
            state["windows"] = [
                w for w in state["windows"]
                if w["window_id"] != args["window_id"]]
            if state["windows"] and not any(
                    w["focused"] for w in state["windows"]):
                state["windows"][-1]["focused"] = True
        else:
            for w in state["windows"]:
                w["focused"] = w["window_id"] == args["window_id"]
    elif action == "workspace_create":
        wid = args.get("workspace_id") or \
            f"ws_{secrets.token_hex(6)}"
        preset = args.get("preset", "montage")
        state["workspaces"][wid] = {
            "name": str(args["name"]).strip(), "preset": preset,
            "theme": args.get("theme", "dark"),
            "accent": args.get("accent", "#7C4DFF"),
            "panels": _preset_panels(preset)}
        extra["workspace_id"] = wid
    elif action == "workspace_update":
        _wid, ws = _workspace(state, args)
        for key in ("name", "theme", "accent"):
            if args.get(key) is not None:
                ws[key] = str(args[key]).strip() \
                    if key == "name" else args[key]
    elif action == "workspace_duplicate":
        _wid, ws = _workspace(state, args)
        wid = f"ws_{secrets.token_hex(6)}"
        clone = copy.deepcopy(ws)
        clone["name"] = (args.get("name")
                         or f"{ws['name']} copie")[:80]
        state["workspaces"][wid] = clone
        extra["workspace_id"] = wid
    elif action == "workspace_delete":
        wid, _ws = _workspace(state, args)
        del state["workspaces"][wid]
    elif action == "workspace_activate":
        wid, _ws = _workspace(state, args)
        state["active_workspace_id"] = wid
    elif action in ("panel_update", "panel_resize",
                    "panel_detach", "panel_dock"):
        _wid, ws = _workspace(state, args)
        panel = ws["panels"][args["panel_id"]]
        if action == "panel_update":
            for key in ("visible", "dock", "order"):
                if args.get(key) is not None:
                    panel[key] = args[key]
            if panel["dock"] != "floating":
                panel["x"] = panel["y"] = None
        elif action == "panel_resize":
            for key in ("width_px", "height_px"):
                if args.get(key) is not None:
                    panel[key] = args[key]
        elif action == "panel_detach":
            panel.update(dock="floating", visible=True,
                         x=args.get("x", 120), y=args.get("y", 120),
                         width_px=args.get("width_px",
                                           panel["width_px"]),
                         height_px=args.get("height_px",
                                            panel["height_px"]))
        else:
            panel.update(dock=args["dock"], x=None, y=None)
        extra["panel"] = {"panel_id": args["panel_id"],
                          **copy.deepcopy(panel)}
    elif action == "mode_set":
        mode = args["mode"]
        if mode == "cinema" and state["display_mode"] != "cinema":
            state["cinema_was_fullscreen"] = \
                state["display_mode"] == "fullscreen"
        if mode == "normal" and state["display_mode"] == "cinema" \
                and state["cinema_was_fullscreen"]:
            mode = "fullscreen"  # sortie cinéma -> retour plein écran
            state["cinema_was_fullscreen"] = False
        state["display_mode"] = mode
    elif action == "shortcut_set":
        state["shortcut_overrides"][args["command_id"]] = \
            _normalize_binding(args["binding"])
    elif action == "shortcut_reset":
        if args.get("command_id"):
            state["shortcut_overrides"].pop(args["command_id"], None)
        else:
            state["shortcut_overrides"] = {}
    elif action == "preferences_update":
        state["preferences"].update(
            _validate_preferences(args["preferences"]))
    elif action == "preferences_reset":
        state["preferences"] = {k: v[2] for k, v in _PREFS.items()}
    state["revision"] += 1
    return extra


def call_workspace(root: Path, name: str,
                   args: Mapping[str, Any]) -> dict:
    root = Path(root)
    with _LOCK:
        state = _load(root)
        if name == "yourcut.workspace_get":
            return _public_state(
                state, args.get("section") or "all",
                args.get("workspace_id"))
        if name != "yourcut.workspace_set":
            raise WorkspaceToolError("unknown_tool",
                                     f"Outil inconnu : {name}")
        _validate_action(root, state, dict(args))
        extra = _apply(root, state, dict(args))
        _save(root, state)
        # Relu depuis le disque : la réponse prouve la persistance.
        reread = _load(root)
        return {"action": args["action"], **extra,
                **_public_state(reread)}
