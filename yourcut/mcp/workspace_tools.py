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
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import unicodedata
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
    "preferences_update", "preferences_reset",
    # Lot wave2 x01 (IDs 4, 6, 9) : cycle de vie projet, routé
    # vers project_lifecycle par le serveur.
    "autosave_configure", "project_recover", "project_delete",
    # Lot wave2-x14 (IDs 1029-1038, 1050, 1055, 1059, 1061-1063)
    "color_set", "window_organise", "toolbar_customise",
    "button_customise", "locale_set", "notifications_set",
    "notification_send", "session_register", "session_revoke",
    "project_permissions_set", "backup_encrypt",
    "backup_restore_check", "encryption_enable")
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
    # 1065 : cloud facultatif, désactivé par défaut (wave2-z13).
    "cloud_storage_enabled": ("bool", None, False),
}
_BINDING_RE = re.compile(
    r"^(?:(?:Ctrl|Alt|Shift|Cmd)\+)*"
    r"(?:[A-Za-z0-9]|F(?:[1-9]|1[0-2])|Space|Delete|Backspace|"
    r"Enter|Escape|Tab|Home|End|PageUp|PageDown|"
    r"ArrowUp|ArrowDown|ArrowLeft|ArrowRight)$")
_MAX_WINDOWS = 8
# --- Lot wave2-x14 ---
_COLOR_ROLES = ("accent", "background", "text")
_TOOLBAR_BUTTONS = ("save", "undo", "redo", "split", "delete",
                    "export", "fullscreen", "cinema", "captions",
                    "audio_mixer", "effects", "history")
_LOCALES = ("fr", "en", "nl", "es", "de")
_LABELS = {
    "fr": {"export": "Exporter", "save": "Enregistrer",
           "timeline": "Montage", "settings": "Paramètres",
           "notifications": "Notifications"},
    "en": {"export": "Export", "save": "Save", "timeline": "Timeline",
           "settings": "Settings", "notifications": "Notifications"},
    "nl": {"export": "Exporteren", "save": "Opslaan",
           "timeline": "Tijdlijn", "settings": "Instellingen",
           "notifications": "Meldingen"},
    "es": {"export": "Exportar", "save": "Guardar",
           "timeline": "Línea de tiempo", "settings": "Ajustes",
           "notifications": "Notificaciones"},
    "de": {"export": "Exportieren", "save": "Speichern",
           "timeline": "Zeitleiste", "settings": "Einstellungen",
           "notifications": "Benachrichtigungen"},
}
_NOTIF_CATEGORIES = ("render_done", "export_done", "collab", "tips",
                     "security")
_CONTEXT_MENUS = {
    "clip": [("clip_split", "Diviser", False),
             ("clip_duplicate", "Dupliquer", False),
             ("clip_delete", "Supprimer", True)],
    "timeline": [("timeline_add_marker", "Ajouter un marqueur", False),
                 ("timeline_zoom_fit", "Zoomer sur tout", False)],
    "panel": [("panel_detach", "Détacher", False),
              ("panel_hide", "Masquer", False)],
    "asset": [("asset_add_timeline", "Ajouter au montage", False),
              ("asset_delete", "Supprimer", True)],
}
_DROP_ACCEPTS = {"timeline": ("video", "audio", "image", "text"),
                 "captions": ("text",), "audio_mixer": ("audio",),
                 "effects": ("effect",), "media": ("video", "audio",
                                                   "image", "text")}
_ROLES = {"viewer": ("read",), "editor": ("read", "write"),
          "owner": ("read", "write", "admin", "publish")}
_SETTINGS_CATALOGUE = [
    ("theme", "Thème", "theme sombre clair apparence"),
    ("locale", "Langue de l'interface",
     "langue language locale multilingue traduction"),
    ("notifications", "Notifications",
     "notification alerte quiet hours ne pas deranger"),
    ("custom_colors", "Couleurs personnalisées",
     "couleur accent fond texte contraste"),
    ("toolbar", "Barre d'outils", "toolbar boutons personnalisable"),
    ("autosave_interval_s", "Enregistrement automatique",
     "autosave sauvegarde automatique intervalle"),
    ("ui_scale_percent", "Taille de l'interface",
     "taille panneaux echelle zoom interface"),
    ("encryption", "Chiffrement des données",
     "chiffrement securite donnees sauvegarde backup"),
    ("sessions", "Sessions et déconnexion à distance",
     "session deconnexion appareil securite"),
    ("project_permissions", "Permissions par projet",
     "permission role projet acces partage"),
]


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
        "globales. section=autosave : statut d'enregistrement "
        "automatique et de sauvegarde en arrière-plan par projet "
        "(worker, dernier save, erreur). section=recovery : "
        "candidats de restauration après fermeture inattendue "
        "(instantanés + journal). Lecture seule.",
        SCOPE_READ,
        {"section": _p({"type": "string",
                        "enum": ["all", "windows", "workspaces",
                                 "layout", "mode", "shortcuts",
                                 "preferences", "autosave", "storage",
                                 "recovery", "settings_search",
                                 "context_menu", "drop_validate",
                                 "locale", "notifications",
                                 "sessions", "project_permissions",
                                 "encryption", "toolbar",
                                 "custom_colors"]},
                       "Partie à lire (défaut : all)."),
         "workspace_id": _p(_ID, "Espace visé pour section=layout "
                                 "(défaut : espace actif)."),
         "query": _p({"type": "string", "maxLength": 80},
                     "Recherche paramètres (section=settings_search)."),
         "context": _p({"type": "string",
                        "enum": sorted(_CONTEXT_MENUS)},
                       "Contexte du menu (section=context_menu)."),
         "asset_id": _p({"type": "string", "maxLength": 128},
                        "Asset glissé (section=drop_validate)."),
         "drop_target": _p({"type": "string",
                            "enum": sorted(_DROP_ACCEPTS)},
                           "Cible du glisser-déposer."),
         "drop_kind": _p({"type": "string",
                          "enum": ["video", "audio", "image",
                                   "text", "effect"]},
                         "Type de l'élément glissé."),
         "project_id": _p(_ID, "Projet visé pour "
                               "section=autosave/recovery (x01) "
                               "ou project_permissions (x14)."),
         "user_id": _p(_ID, "Utilisateur (project_permissions)."),
         "permission": _p({"type": "string",
                           "enum": ["read", "write", "admin",
                                    "publish"]},
                          "Permission à vérifier.")},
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
        "(préférences globales typées), autosave_configure "
        "(enregistrement automatique par projet, worker "
        "d'arrière-plan réel), project_recover (restauration "
        "après fermeture inattendue depuis un candidat de "
        "workspace_get section=recovery), project_delete "
        "(suppression douce : archive vérifiée d'abord, "
        "restaurable). Relu par yourcut.workspace_get. "
        "Écriture approuvée renforcée.",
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
         "candidate_id": _p(_ID, "Candidat de restauration "
                                 "(project_recover, listé par "
                                 "workspace_get "
                                 "section=recovery)."),
         "expected_revision": _INT(
             0, 10 ** 9, "Révision actuelle du projet "
                         "(project_recover/project_delete)."),
         "autosave_enabled": _p(
             {"type": "boolean"},
             "true = enregistrement automatique actif pour ce "
             "projet (autosave_configure)."),
         "autosave_interval_s": _INT(
             1, 3600, "Intervalle d'enregistrement automatique "
                      "en secondes, 1 à 3600 "
                      "(autosave_configure)."),
         "color_role": _p({"type": "string",
                           "enum": list(_COLOR_ROLES)},
                          "Rôle couleur : accent, background, text."),
         "color": _p({"type": "string",
                      "pattern": r"^#[0-9A-Fa-f]{6}$"},
                     "Couleur libre #RRGGBB (contraste WCAG >= 4.5)."),
         "window_layout": _p({"type": "string",
                              "enum": ["tile", "cascade", "tabs"]},
                             "Organisation des fenêtres."),
         "screen_width_px": _INT(320, 7680, "Largeur écran px."),
         "screen_height_px": _INT(240, 4320, "Hauteur écran px."),
         "toolbar_buttons": _p(
             {"type": "array", "maxItems": 12,
              "items": {"type": "string",
                        "enum": list(_TOOLBAR_BUTTONS)}},
             "Boutons connus de la barre d'outils, dans l'ordre."),
         "button_id": _p({"type": "string",
                          "enum": list(_TOOLBAR_BUTTONS)},
                         "Bouton à personnaliser."),
         "button_index": _INT(0, 11, "Nouvelle position du bouton."),
         "button_visible": _p({"type": "boolean"},
                              "true = ajouter, false = retirer."),
         "locale": _p({"type": "string", "enum": list(_LOCALES)},
                      "Langue interface : fr, en, nl, es, de."),
         "notifications": _p(
             {"type": "object", "additionalProperties": True},
             "Préférences notifications : enabled, categories "
             "(render_done/export_done/collab/tips/security), "
             "quiet_hours {start,end HH:MM}."),
         "notification_category": _p(
             {"type": "string", "enum": list(_NOTIF_CATEGORIES)},
             "Catégorie de la notification à envoyer."),
         "notification_title": _p({"type": "string", "minLength": 1,
                                   "maxLength": 120},
                                  "Titre de la notification."),
         "session_id": _p(_ID, "Session à enregistrer/révoquer."),
         "user_id": _p(_ID, "Utilisateur (session/permissions)."),
         "device_id": _p(_ID, "Appareil de la session."),
         "project_role": _p({"type": "string",
                             "enum": sorted(_ROLES)},
                            "Rôle projet : viewer, editor, owner."),
         "backup_id": _p(_ID, "Identifiant de la sauvegarde."),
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
        # Lot wave2-x14
        "custom_colors": {"accent": "#FFD54F",
                          "background": "#14101F", "text": "#FFFFFF"},
        "toolbar": ["save", "undo", "redo", "split", "export"],
        "locale": "fr", "window_tab_group": None,
        "notifications": {"enabled": True,
                          "categories": {c: True
                                         for c in _NOTIF_CATEGORIES},
                          "quiet_hours": None},
        "notification_queue": [], "sessions": {},
        "project_permissions": {},
        "encryption": {"data_encrypted": False},
    }


def _store_path(root: Path) -> Path:
    return Path(root) / ".yourcut-workspace.json"


def _key_path(root: Path) -> Path:
    return Path(root) / ".yourcut-workspace.key"


def _ensure_key(root: Path) -> Path:
    key = _key_path(root)
    if not key.is_file():
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_text(secrets.token_hex(32), encoding="utf-8")
        os.chmod(key, 0o600)
    return key


def _openssl(root: Path, data: bytes, *, decrypt: bool) -> bytes:
    """AES-256-CBC+PBKDF2 via OpenSSL (bibliothèque auditée, jamais
    de crypto maison). Clé locale 0600, jamais exposée par l'outil."""
    exe = shutil.which("openssl")
    if not exe:
        raise WorkspaceToolError(
            "encryption_unavailable",
            "OpenSSL introuvable sur l'appareil : chiffrement "
            "impossible, rien n'a été modifié.")
    cmd = [exe, "enc", "-aes-256-cbc", "-salt", "-pbkdf2",
           "-iter", "200000", "-pass", f"file:{_ensure_key(root)}"]
    if decrypt:
        cmd.append("-d")
    proc = subprocess.run(cmd, input=data, capture_output=True,
                          timeout=30)
    if proc.returncode != 0:
        raise WorkspaceToolError(
            "encryption_failed",
            "Échec OpenSSL (clé absente ou données altérées) ; "
            "rien n'a été modifié.")
    return proc.stdout


def _load(root: Path) -> dict:
    path = _store_path(root)
    if not path.is_file():
        return _default_state()
    try:
        raw = path.read_bytes()
        if raw.startswith(b"Salted__"):
            raw = _openssl(Path(root), raw, decrypt=True)
        data = json.loads(raw.decode("utf-8"))
    except WorkspaceToolError:
        raise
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
    if isinstance(data.get("preferences"), dict):
        for key, value in base["preferences"].items():
            data["preferences"].setdefault(key, value)
    return data


def _save(root: Path, state: dict) -> None:
    path = _store_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(state, ensure_ascii=False,
                     indent=1).encode("utf-8")
    if state.get("encryption", {}).get("data_encrypted"):
        raw = _openssl(Path(root), raw, decrypt=False)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(raw)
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


# --- Lot wave2-x14 : helpers ---
def _luminance(hex_color: str) -> float:
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
           for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return round((hi + 0.05) / (lo + 0.05), 2)


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text)
                   if not unicodedata.combining(c)).lower()


def _validate_x14(root, state, args):
    a = args["action"]
    if a == "color_set":
        role, color = args.get("color_role"), args.get("color")
        if role not in _COLOR_ROLES or not isinstance(color, str) \
                or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            _err("color_role (accent/background/text) et color "
                 "#RRGGBB requis.")
        colors = {**state["custom_colors"], role: color.upper()}
        ratio = _contrast(colors["text"], colors["background"]) \
            if role in ("text", "background") else _contrast(
                colors["accent"], colors["background"])
        if ratio < 4.5:
            _err(f"Contraste {ratio} < 4.5 (WCAG) : couleur refusée.")
    elif a == "window_organise":
        if args.get("window_layout") not in ("tile", "cascade", "tabs"):
            _err("window_layout requis : tile, cascade ou tabs.")
        if not state["windows"]:
            _err("Aucune fenêtre ouverte à organiser.")
        _check_int(args, "screen_width_px", 320, 7680)
        _check_int(args, "screen_height_px", 240, 4320)
    elif a == "toolbar_customise":
        buttons = args.get("toolbar_buttons")
        if not isinstance(buttons, list) or not buttons or \
                len(set(buttons)) != len(buttons) or \
                any(b not in _TOOLBAR_BUTTONS for b in buttons):
            _err("toolbar_buttons : boutons connus, sans doublon, "
                 "non vide. Connus : " + ", ".join(_TOOLBAR_BUTTONS))
    elif a == "button_customise":
        if args.get("button_id") not in _TOOLBAR_BUTTONS:
            _err("button_id inconnu.")
        if args.get("button_index") is None and \
                args.get("button_visible") is None:
            _err("button_index et/ou button_visible requis.")
        _check_int(args, "button_index", 0, 11)
        if args.get("button_visible") is False and \
                len(state["toolbar"]) <= 1 and \
                args["button_id"] in state["toolbar"]:
            _err("Impossible de retirer le dernier bouton.")
    elif a == "locale_set":
        if args.get("locale") not in _LOCALES:
            _err("locale requise : " + ", ".join(_LOCALES) + ".")
    elif a == "notifications_set":
        prefs = args.get("notifications")
        if not isinstance(prefs, dict) or not prefs:
            _err("notifications doit être un objet non vide.")
        unknown = set(prefs) - {"enabled", "categories", "quiet_hours"}
        if unknown:
            _err("Clé(s) notifications inconnue(s) : "
                 + ", ".join(sorted(unknown)))
        if "enabled" in prefs and not isinstance(prefs["enabled"], bool):
            _err("notifications.enabled doit être true ou false.")
        cats = prefs.get("categories", {})
        if not isinstance(cats, dict) or any(
                k not in _NOTIF_CATEGORIES
                or not isinstance(v, bool) for k, v in cats.items()):
            _err("categories : clés connues, valeurs true/false.")
        qh = prefs.get("quiet_hours")
        if qh is not None and (not isinstance(qh, dict) or any(
                not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",
                                 str(qh.get(k, "")))
                for k in ("start", "end"))):
            _err("quiet_hours : {start, end} au format HH:MM.")
    elif a == "notification_send":
        if args.get("notification_category") not in _NOTIF_CATEGORIES:
            _err("notification_category inconnue.")
        if not str(args.get("notification_title") or "").strip():
            _err("notification_title requis.")
    elif a == "session_register":
        for k in ("session_id", "user_id", "device_id"):
            if not args.get(k):
                _err(f"{k} requis.")
        if args["session_id"] in state["sessions"]:
            _err("Session déjà enregistrée.")
    elif a == "session_revoke":
        if not args.get("session_id") and not args.get("user_id"):
            _err("session_id (ciblée) ou user_id (toutes sauf "
                 "session_id gardée) requis.")
        if args.get("session_id") and not args.get("user_id") and \
                args["session_id"] not in state["sessions"]:
            raise WorkspaceToolError("session_not_found",
                                     "Session introuvable.")
    elif a == "project_permissions_set":
        if not args.get("project_id") or not args.get("user_id"):
            _err("project_id et user_id requis.")
        if args.get("project_role") not in _ROLES:
            _err("project_role requis : viewer, editor ou owner.")
        _require_project(root, str(args["project_id"]))
    elif a in ("backup_encrypt", "backup_restore_check"):
        if not args.get("backup_id"):
            _err("backup_id requis.")
        if a == "backup_restore_check" and not (
                Path(root) / ".yourcut-backups"
                / f"{args['backup_id']}.enc").is_file():
            raise WorkspaceToolError("backup_not_found",
                                     "Sauvegarde introuvable.")
    elif a == "encryption_enable":
        if state["encryption"].get("data_encrypted"):
            _err("Chiffrement des données déjà activé.")
        if not shutil.which("openssl"):
            raise WorkspaceToolError(
                "encryption_unavailable",
                "OpenSSL introuvable : chiffrement impossible.")


def _apply_x14(root, state, args):
    a, extra = args["action"], {}
    if a == "color_set":
        state["custom_colors"][args["color_role"]] = \
            args["color"].upper()
        c = state["custom_colors"]
        extra["contrast_ratio"] = _contrast(
            c["text"] if args["color_role"] in ("text", "background")
            else c["accent"], c["background"])
        extra["custom_colors"] = dict(c)
    elif a == "window_organise":
        wins, layout = state["windows"], args["window_layout"]
        sw = args.get("screen_width_px", 1920)
        sh = args.get("screen_height_px", 1080)
        if layout == "tile":
            w = sw // len(wins)
            for i, win in enumerate(wins):
                win.update(x=i * w, y=0, width_px=w, height_px=sh)
            state["window_tab_group"] = None
        elif layout == "cascade":
            for i, win in enumerate(wins):
                win.update(x=40 * i, y=40 * i,
                           width_px=min(1280, sw - 40 * i),
                           height_px=min(800, sh - 40 * i))
            state["window_tab_group"] = None
        else:  # tabs : un groupe, fenêtre active = focalisée
            active = next((w["window_id"] for w in wins if w["focused"]),
                          wins[-1]["window_id"])
            state["window_tab_group"] = {
                "tabs": [w["window_id"] for w in wins],
                "active": active}
        extra["windows"] = copy.deepcopy(wins)
        extra["window_tab_group"] = copy.deepcopy(
            state["window_tab_group"])
    elif a == "toolbar_customise":
        state["toolbar"] = list(args["toolbar_buttons"])
        extra["toolbar"] = list(state["toolbar"])
    elif a == "button_customise":
        bar, bid = state["toolbar"], args["button_id"]
        if args.get("button_visible") is True and bid not in bar:
            bar.append(bid)
        if args.get("button_visible") is False and bid in bar:
            bar.remove(bid)
        if args.get("button_index") is not None and bid in bar:
            bar.remove(bid)
            bar.insert(min(args["button_index"], len(bar)), bid)
        extra["toolbar"] = list(bar)
    elif a == "locale_set":
        state["locale"] = args["locale"]
        state["preferences"]["language"] = \
            args["locale"] if args["locale"] in ("fr", "en") else "fr"
        extra["locale"] = state["locale"]
        extra["labels"] = dict(_LABELS[state["locale"]])
    elif a == "notifications_set":
        prefs = args["notifications"]
        if "enabled" in prefs:
            state["notifications"]["enabled"] = prefs["enabled"]
        state["notifications"]["categories"].update(
            prefs.get("categories", {}))
        if "quiet_hours" in prefs:
            state["notifications"]["quiet_hours"] = prefs["quiet_hours"]
        extra["notifications"] = copy.deepcopy(state["notifications"])
    elif a == "notification_send":
        cat = args["notification_category"]
        prefs = state["notifications"]
        if not prefs["enabled"]:
            status = "suppressed_disabled"
        elif not prefs["categories"].get(cat, True):
            status = "suppressed_category_off"
        else:
            status = "queued"
        note = {"category": cat, "title": args["notification_title"],
                "status": status, "at": int(time.time())}
        state["notification_queue"].append(note)
        extra["notification"] = note
    elif a == "session_register":
        state["sessions"][args["session_id"]] = {
            "session_id": args["session_id"],
            "user_id": args["user_id"], "device_id": args["device_id"],
            "created_at": int(time.time()), "revoked_at": None}
        extra["session"] = dict(state["sessions"][args["session_id"]])
    elif a == "session_revoke":
        revoked = []
        for sid, sess in state["sessions"].items():
            if sess["revoked_at"] is not None:
                continue
            targeted = sid == args.get("session_id") and \
                not args.get("user_id")
            bulk = args.get("user_id") and \
                sess["user_id"] == args["user_id"] and \
                sid != args.get("session_id")
            if targeted or bulk:
                sess["revoked_at"] = int(time.time())
                revoked.append(sid)
        extra["revoked_sessions"] = revoked
    elif a == "project_permissions_set":
        state["project_permissions"].setdefault(
            args["project_id"], {})[args["user_id"]] = \
            args["project_role"]
        extra["project_permissions"] = copy.deepcopy(
            state["project_permissions"])
    elif a == "backup_encrypt":
        plain = json.dumps(state, ensure_ascii=False,
                           sort_keys=True).encode("utf-8")
        cipher = _openssl(Path(root), plain, decrypt=False)
        folder = Path(root) / ".yourcut-backups"
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{args['backup_id']}.enc"
        (folder / name).write_bytes(cipher)
        meta = {"backup_id": args["backup_id"],
                "file": f".yourcut-backups/{name}",
                "algorithm": "AES-256-CBC+PBKDF2 (OpenSSL)",
                "plaintext_sha256": hashlib.sha256(plain).hexdigest(),
                "ciphertext_sha256":
                    hashlib.sha256(cipher).hexdigest(),
                "ciphertext_bytes": len(cipher),
                "created_at": int(time.time())}
        (folder / f"{args['backup_id']}.json").write_text(
            json.dumps(meta, indent=1), encoding="utf-8")
        extra["backup"] = meta
    elif a == "backup_restore_check":
        folder = Path(root) / ".yourcut-backups"
        meta = json.loads((folder / f"{args['backup_id']}.json")
                          .read_text(encoding="utf-8"))
        cipher = (folder / f"{args['backup_id']}.enc").read_bytes()
        plain = _openssl(Path(root), cipher, decrypt=True)
        extra["backup_check"] = {
            "backup_id": args["backup_id"],
            "hash_ok": hashlib.sha256(plain).hexdigest()
            == meta["plaintext_sha256"],
            "plaintext_bytes": len(plain)}
    elif a == "encryption_enable":
        _ensure_key(Path(root))
        state["encryption"] = {"data_encrypted": True}
        extra["encryption"] = _encryption_status(root, state)
    return extra


def _encryption_status(root, state):
    backups = Path(root) / ".yourcut-backups"
    return {"data_encrypted": bool(
                state["encryption"].get("data_encrypted")),
            "algorithm": "AES-256-CBC+PBKDF2 (OpenSSL)",
            "key_file_present": _key_path(root).is_file(),
            "encrypted_backups": len(list(backups.glob("*.enc")))
            if backups.is_dir() else 0,
            "limite_fr": "Clé locale 0600 sur l'appareil, pas "
                         "encore coffre OS ; protège le fichier "
                         "copié sans la clé."}


def _validate_action(root: Path, state: dict, args: dict) -> None:
    action = args["action"]
    if action in ("color_set", "window_organise", "toolbar_customise",
                  "button_customise", "locale_set",
                  "notifications_set", "notification_send",
                  "session_register", "session_revoke",
                  "project_permissions_set", "backup_encrypt",
                  "backup_restore_check", "encryption_enable"):
        _validate_x14(root, state, args)
        return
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
    elif action in ("autosave_configure", "project_recover",
                    "project_delete"):
        # Lot wave2 x01 : routées vers project_lifecycle par le
        # serveur ; jamais exécutées ici.
        _err(f"Action {action} : passer par le serveur MCP "
             "(project_lifecycle).")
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
    if name == "yourcut.workspace_get" and clean.get(
            "section") in ("autosave", "recovery"):
        _err("Section autosave/recovery : passer par le serveur "
             "MCP (project_lifecycle).")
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
                  workspace_id: str | None = None,
                  root: Path | None = None,
                  args: Mapping | None = None) -> dict:
    args = args or {}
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
    # Lot wave2-x14
    if section in ("all", "custom_colors"):
        out["custom_colors"] = dict(state["custom_colors"])
    if section in ("all", "toolbar"):
        out["toolbar"] = list(state["toolbar"])
    if section in ("all", "locale"):
        out["locale"] = state["locale"]
        out["labels"] = dict(_LABELS[state["locale"]])
        out["available_locales"] = list(_LOCALES)
    if section in ("all", "notifications"):
        out["notifications"] = copy.deepcopy(state["notifications"])
        out["notification_queue"] = copy.deepcopy(
            state["notification_queue"])
    if section in ("all", "sessions"):
        now = int(time.time())
        out["sessions"] = [
            {**sess, "active": sess["revoked_at"] is None}
            for sess in state["sessions"].values()]
    if section == "settings_search":
        query = _fold(str(args.get("query") or ""))
        values = {"theme": state["preferences"]["theme"],
                  "locale": state["locale"],
                  "notifications": state["notifications"],
                  "custom_colors": state["custom_colors"],
                  "toolbar": state["toolbar"],
                  "autosave_interval_s":
                      state["preferences"]["autosave_interval_s"],
                  "ui_scale_percent":
                      state["preferences"]["ui_scale_percent"],
                  "encryption": state["encryption"],
                  "sessions": len(state["sessions"]),
                  "project_permissions":
                      state["project_permissions"]}
        out["settings_results"] = [
            {"key": k, "title_fr": t, "value": values[k]}
            for k, t, kw in _SETTINGS_CATALOGUE
            if not query or query in _fold(t + " " + kw + " " + k)]
    if section == "context_menu":
        context = args.get("context")
        if context not in _CONTEXT_MENUS:
            _err("context requis : " + ", ".join(_CONTEXT_MENUS))
        out["context_menu"] = {"context": context, "items": [
            {"action_id": aid, "label_fr": label,
             "destructive": destructive,
             "requires_approval": destructive}
            for aid, label, destructive in _CONTEXT_MENUS[context]]}
    if section == "drop_validate":
        asset_id = str(args.get("asset_id") or "")
        target, kind = args.get("drop_target"), args.get("drop_kind")
        reasons = []
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,127}",
                            asset_id):
            reasons.append("asset_id invalide (chemin libre refusé)")
        if target not in _DROP_ACCEPTS:
            reasons.append("cible inconnue")
        elif kind not in _DROP_ACCEPTS[target]:
            reasons.append(f"{kind} non accepté sur {target}")
        out["drop"] = {"accepted": not reasons, "asset_id": asset_id,
                       "target": target, "kind": kind,
                       "reasons_fr": reasons}
    if section in ("all", "project_permissions"):
        out["project_permissions"] = copy.deepcopy(
            state["project_permissions"])
        if args.get("project_id") and args.get("user_id") \
                and args.get("permission"):
            role = state["project_permissions"].get(
                args["project_id"], {}).get(args["user_id"])
            out["permission_check"] = {
                "project_id": args["project_id"],
                "user_id": args["user_id"],
                "permission": args["permission"], "role": role,
                "allowed": bool(role and args["permission"]
                                in _ROLES[role])}
    if section in ("all", "encryption") and root is not None:
        out["encryption"] = _encryption_status(root, state)
    if section == "all":
        out["window_tab_group"] = copy.deepcopy(
            state["window_tab_group"])
    return out


def _storage_info(root: Path, state: dict) -> dict:
    """1065 (wave2-z13) : stockage local mesuré, cloud facultatif
    honnête. Aucun compte, aucun envoi : activer l'option ne
    branche aucun cloud (aucun connecteur dans ce serveur)."""
    root = Path(root)
    projects = 0
    local_bytes = 0
    candidates = [root] if (root / "yourcut.json").is_file() else [
        c for c in sorted(root.iterdir())
        if c.is_dir() and (c / "yourcut.json").is_file()
    ] if root.is_dir() else []
    for bundle in candidates:
        projects += 1
        for path in bundle.rglob("*"):
            if path.is_file() and not path.is_symlink():
                try:
                    local_bytes += path.stat().st_size
                except OSError:
                    continue
    enabled = bool(state.get("preferences", {}).get(
        "cloud_storage_enabled", False))
    return {
        "storage_mode": "local_only" if not enabled
                        else "cloud_optional_requested",
        "cloud_storage_enabled": enabled,
        "cloud_connected": False,
        "network_used": False,
        "account_required": False,
        "local_projects": projects,
        "local_bytes": local_bytes,
        "local_archive_tool": "yourcut.project_snapshot "
                              "destination=archive|export",
        "note_fr": "Stockage local mesuré sur l'appareil. "
                   "Cloud facultatif "
                   + ("demandé mais aucun cloud n'est branché "
                      "dans ce serveur local : rien n'est "
                      "envoyé, les projets restent locaux."
                      if enabled else
                      "désactivé (défaut) : aucun compte, "
                      "aucun envoi, projets 100 % locaux."),
    }


def _apply(root: Path, state: dict, args: dict) -> dict:
    action = args["action"]
    if action in ("color_set", "window_organise", "toolbar_customise",
                  "button_customise", "locale_set",
                  "notifications_set", "notification_send",
                  "session_register", "session_revoke",
                  "project_permissions_set", "backup_encrypt",
                  "backup_restore_check", "encryption_enable"):
        extra = _apply_x14(root, state, args)
        state["revision"] += 1
        return extra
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
            section = args.get("section") or "all"
            out = _public_state(state, section,
                                args.get("workspace_id"),
                                root=root, args=args)
            if section == "storage":
                out["storage"] = _storage_info(root, state)
                out["preferences"] = dict(state["preferences"])
            return out
        if name != "yourcut.workspace_set":
            raise WorkspaceToolError("unknown_tool",
                                     f"Outil inconnu : {name}")
        _validate_action(root, state, dict(args))
        extra = _apply(root, state, dict(args))
        _save(root, state)
        # Relu depuis le disque : la réponse prouve la persistance.
        reread = _load(root)
        return {"action": args["action"], **extra,
                **_public_state(reread, root=root, args=args)}
