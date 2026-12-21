"""Agent 004 — logique pure espace de travail (catalogue ids 27-35).

Stdlib uniquement, aucune E/S, aucun shell, aucun chemin libre, aucun secret :
les medias/projets ne sont references que par identifiants opaques
(``project_id``, ``asset_id``, ``profile_id``). Ce module ne fait que valider
et calculer ; la persistance et l'execution restent aux moteurs YourCut/Craft
derriere approbation.

Couvre : raccourcis personnalisables (conflits), profils d'utilisation,
preferences globales/projet (resolution en couches), plan de sauvegarde
locale/externe/cloud (manifeste hache, blocages explicites), verrouillage
de projet (machine a etats deterministe), informations projet (resume sain).
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence

__all__ = [
    "WorkspaceError", "validate_shortcut_bindings", "find_shortcut_conflicts",
    "validate_preferences", "resolve_preferences", "validate_profile",
    "plan_backup", "backup_manifest_hash", "ProjectLock", "project_info_summary",
]

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
_ASSET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
_SECRET_HINTS = ("secret", "token", "password", "api_key", "credential", "private_key")
_MODIFIERS = frozenset({"ctrl", "alt", "shift", "meta", "cmd"})

# Cles de preferences allowlistees : type attendu (bool avant int, piege Python).
PREFERENCE_TYPES: dict[str, type | tuple[type, ...]] = {
    "ui.theme": str, "ui.language": str, "ui.reduced_motion": bool,
    "ui.haptics": bool, "audio.ducking_db": (int, float),
    "audio.loudness_lufs": (int, float), "timeline.snapping": bool,
    "timeline.zoom": (int, float), "autosave.enabled": bool,
    "autosave.interval_minutes": int, "autosave.max_versions": int,
    "export.preset": str, "preview.resolution": str,
}


class WorkspaceError(ValueError):
    """Erreur typee, code stable pour l'outil IA appelant."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _check_id(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise WorkspaceError("invalid_id", f"{label}: identifiant opaque invalide")
    return value


# --- 27. Raccourcis clavier personnalisables -------------------------------

def _normalize_chord(chord: Any) -> str:
    if not isinstance(chord, str) or not chord.strip():
        raise WorkspaceError("invalid_shortcut", "combinaison vide")
    parts = [p.strip().lower() for p in chord.split("+")]
    if any(not p for p in parts) or len(parts) > 5:
        raise WorkspaceError("invalid_shortcut", f"combinaison invalide: {chord!r}")
    mods, key = parts[:-1], parts[-1]
    if any(m not in _MODIFIERS for m in mods) or len(set(mods)) != len(mods):
        raise WorkspaceError("invalid_shortcut", f"modificateurs invalides: {chord!r}")
    if key in _MODIFIERS or not re.fullmatch(r"[a-z0-9]|f([1-9]|1[0-2])|space|enter|escape|delete|backspace|tab|up|down|left|right|home|end|pageup|pagedown|,|\.|/|- |=|\[|\]", key):
        raise WorkspaceError("invalid_shortcut", f"touche invalide: {chord!r}")
    return "+".join(sorted(mods) + [key])


def validate_shortcut_bindings(bindings: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Normalise [{command_id, chord, scope?}] ; refuse doublons exacts."""
    out, seen = [], set()
    for b in bindings:
        cmd = _check_id(b.get("command_id"), "command_id")
        scope = b.get("scope", "global")
        if scope not in ("global", "timeline", "monitor", "panel"):
            raise WorkspaceError("invalid_scope", f"scope inconnu: {scope!r}")
        chord = _normalize_chord(b.get("chord"))
        if (scope, chord) in seen:
            raise WorkspaceError("shortcut_conflict", f"{chord} deja lie dans {scope}")
        seen.add((scope, chord))
        out.append({"command_id": cmd, "chord": chord, "scope": scope})
    return out


def find_shortcut_conflicts(bindings: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Conflits (meme chord+scope, commandes differentes) sans lever d'erreur."""
    by_key: dict[tuple[str, str], list[str]] = {}
    for b in bindings:
        key = (str(b.get("scope", "global")), _normalize_chord(b.get("chord")))
        by_key.setdefault(key, []).append(_check_id(b.get("command_id"), "command_id"))
    return [{"scope": s, "chord": c, "command_ids": sorted(set(cmds))}
            for (s, c), cmds in sorted(by_key.items()) if len(set(cmds)) > 1]


# --- 28/29/30. Profils, preferences projet et globales ---------------------

def validate_preferences(prefs: Mapping[str, Any]) -> dict[str, Any]:
    """Allowlist stricte : cle inconnue ou secret-like = refus, jamais ignore."""
    if not isinstance(prefs, Mapping):
        raise WorkspaceError("invalid_preferences", "objet attendu")
    out: dict[str, Any] = {}
    for key, value in prefs.items():
        if not isinstance(key, str) or not _KEY_RE.match(key) \
                or any(h in key for h in _SECRET_HINTS):
            raise WorkspaceError("forbidden_preference", f"cle refusee: {key!r}")
        expected = PREFERENCE_TYPES.get(key)
        if expected is None:
            raise WorkspaceError("unknown_preference", f"cle non allowlistee: {key}")
        if isinstance(value, bool) and expected is not bool:
            raise WorkspaceError("invalid_preference_type", f"{key}: bool refuse")
        if not isinstance(value, expected):
            raise WorkspaceError("invalid_preference_type", f"{key}: type invalide")
        if isinstance(value, str) and not (1 <= len(value) <= 64):
            raise WorkspaceError("invalid_preference_value", f"{key}: chaine 1..64")
        out[key] = value
    return out


def resolve_preferences(global_prefs: Mapping[str, Any] | None = None,
                        profile_prefs: Mapping[str, Any] | None = None,
                        project_prefs: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Precedence : projet > profil > global. Chaque couche est validee."""
    merged: dict[str, Any] = {}
    for layer in (global_prefs, profile_prefs, project_prefs):
        if layer:
            merged.update(validate_preferences(layer))
    return merged


def validate_profile(profile: Mapping[str, Any]) -> dict[str, Any]:
    """Profil d'utilisation = nom + preferences + raccourcis, tout valide."""
    pid = _check_id(profile.get("profile_id"), "profile_id")
    name = profile.get("name")
    if not isinstance(name, str) or not (1 <= len(name.strip()) <= 64):
        raise WorkspaceError("invalid_profile", "name 1..64 requis")
    return {
        "profile_id": pid, "name": name.strip(),
        "preferences": validate_preferences(profile.get("preferences") or {}),
        "shortcuts": validate_shortcut_bindings(profile.get("shortcuts") or []),
    }


# --- 31/32/33. Sauvegardes locale / externe / cloud ------------------------

def plan_backup(project_id: str, destination: str, entries: Sequence[Mapping[str, Any]],
                *, approved: bool = False, cloud_account_connected: bool = False) -> dict[str, Any]:
    """Plan (pas d'execution) : bloque explicitement sans approbation/compte.

    ``entries`` : [{asset_id, sha256, size_bytes}] — jamais de chemin.
    """
    _check_id(project_id, "project_id")
    if destination not in ("local", "external", "cloud"):
        raise WorkspaceError("invalid_destination", f"destination inconnue: {destination!r}")
    clean = []
    for e in entries:
        asset_id = e.get("asset_id")
        if not isinstance(asset_id, str) or not _ASSET_RE.match(asset_id) or "/" in asset_id:
            raise WorkspaceError("invalid_asset_id", "asset_id opaque requis, aucun chemin")
        if not isinstance(e.get("sha256"), str) or not _SHA256_RE.match(e["sha256"]):
            raise WorkspaceError("invalid_hash", "sha256 hex 64 requis")
        size = e.get("size_bytes")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise WorkspaceError("invalid_size", "size_bytes entier >= 0 requis")
        clean.append({"asset_id": asset_id, "sha256": e["sha256"], "size_bytes": size})
    if len({c["asset_id"] for c in clean}) != len(clean):
        raise WorkspaceError("duplicate_asset", "asset_id en double")
    blockers = []
    if destination in ("external", "cloud") and not approved:
        blockers.append("approval_required")
    if destination == "cloud" and not cloud_account_connected:
        blockers.append("cloud_account_required")
    plan = {"project_id": project_id, "destination": destination,
            "entries": sorted(clean, key=lambda c: c["asset_id"]),
            "total_bytes": sum(c["size_bytes"] for c in clean),
            "blockers": blockers, "ready": not blockers}
    plan["manifest_hash"] = backup_manifest_hash(plan)
    return plan


def backup_manifest_hash(plan: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        {k: plan[k] for k in ("project_id", "destination", "entries", "total_bytes")},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- 34. Verrouillage d'un projet -------------------------------------------

@dataclass
class ProjectLock:
    """Verrou utilisateur deterministe : le temps est passe en parametre."""
    project_id: str
    owner_id: Optional[str] = None
    mode: Optional[str] = None  # "read_only" | "exclusive"
    expires_at: Optional[float] = None
    _history: list[dict[str, Any]] = field(default_factory=list)

    def _expired(self, now: float) -> bool:
        return self.expires_at is not None and now >= self.expires_at

    def acquire(self, owner_id: str, mode: str, now: float, ttl_seconds: float) -> dict[str, Any]:
        _check_id(self.project_id, "project_id"); _check_id(owner_id, "owner_id")
        if mode not in ("read_only", "exclusive"):
            raise WorkspaceError("invalid_lock_mode", f"mode inconnu: {mode!r}")
        if ttl_seconds <= 0:
            raise WorkspaceError("invalid_ttl", "ttl > 0 requis")
        if self.owner_id and not self._expired(now) and self.owner_id != owner_id:
            raise WorkspaceError("project_locked", f"projet verrouille par {self.owner_id}")
        self.owner_id, self.mode, self.expires_at = owner_id, mode, now + ttl_seconds
        self._history.append({"event": "acquired", "owner_id": owner_id, "mode": mode, "at": now})
        return self.status(now)

    def release(self, owner_id: str, now: float) -> dict[str, Any]:
        if self.owner_id and self.owner_id != owner_id and not self._expired(now):
            raise WorkspaceError("project_locked", "seul le proprietaire peut deverrouiller")
        self.owner_id = self.mode = self.expires_at = None
        self._history.append({"event": "released", "owner_id": owner_id, "at": now})
        return self.status(now)

    def status(self, now: float) -> dict[str, Any]:
        locked = bool(self.owner_id) and not self._expired(now)
        return {"project_id": self.project_id, "locked": locked,
                "owner_id": self.owner_id if locked else None,
                "mode": self.mode if locked else None,
                "expires_at": self.expires_at if locked else None}

    def write_allowed(self, actor_id: str, now: float) -> bool:
        st = self.status(now)
        if not st["locked"]:
            return True
        return st["mode"] == "exclusive" and st["owner_id"] == actor_id


# --- 35. Informations detaillees sur le projet ------------------------------

def project_info_summary(document: Mapping[str, Any]) -> dict[str, Any]:
    """Resume sain d'un document projet : comptes + settings, secrets retires."""
    def count(key: str) -> int:
        v = document.get(key)
        return len(v) if isinstance(v, (list, dict)) else 0

    settings = document.get("settings") if isinstance(document.get("settings"), Mapping) else {}
    safe_settings = {k: v for k, v in settings.items()
                     if isinstance(k, str) and not any(h in k.lower() for h in _SECRET_HINTS)
                     and isinstance(v, (str, int, float, bool))}
    return {
        "project_id": document.get("project_id") or document.get("id"),
        "name": document.get("name"),
        "schema_version": document.get("schema_version"),
        "revision": document.get("revision"),
        "settings": safe_settings,
        "counts": {k: count(k) for k in
                   ("documents", "assets", "timelines", "effects", "captions")},
    }
