"""Registre de plugins/extensions YourCut — logique pure, aucun chargement de code.

Un plugin est décrit par un manifeste déclaratif (asset_id seulement).
Capacités en liste blanche ; shell/réseau/secret/fichiers bruts interdits.
L'exécution réelle reste dans un moteur séparé sandboxé (WASM/helper-host).
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field

API_VERSION = 1
ALLOWED_CAPABILITIES = frozenset({
    "effect.video", "effect.audio", "transition", "generator.title",
    "generator.shape", "analysis.loudness", "analysis.scene",
})
FORBIDDEN_CAPABILITIES = frozenset({
    "shell", "command_run", "network", "secret", "filesystem.raw",
    "script.execute", "plugin.load",
})
_ID = re.compile(r"^[a-z][a-z0-9_.-]{2,63}$")
_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
_ASSET = re.compile(r"^asset_[A-Za-z0-9_-]{4,64}$")

class PluginError(ValueError):
    pass

@dataclass
class Plugin:
    plugin_id: str
    name: str
    version: str
    asset_id: str
    capabilities: tuple
    api_version: int = API_VERSION
    enabled: bool = False
    origin: str = "custom"  # custom | third_party

def validate_manifest(m: dict) -> Plugin:
    if not isinstance(m, dict):
        raise PluginError("manifeste: objet requis")
    pid, name, ver = m.get("plugin_id"), m.get("name"), m.get("version")
    asset, caps = m.get("asset_id"), m.get("capabilities")
    if not isinstance(pid, str) or not _ID.match(pid):
        raise PluginError("plugin_id invalide")
    if not isinstance(name, str) or not (1 <= len(name.strip()) <= 80) or any(ord(c) < 32 for c in name):
        raise PluginError("name invalide")
    if not isinstance(ver, str) or not _SEMVER.match(ver):
        raise PluginError("version semver requise")
    if not isinstance(asset, str) or not _ASSET.match(asset):
        raise PluginError("asset_id requis (aucun chemin/URL)")
    if not isinstance(caps, (list, tuple)) or not caps:
        raise PluginError("capabilities non vides requises")
    if any(not isinstance(c, str) for c in caps) or len(set(caps)) != len(caps):
        raise PluginError("capabilities: chaînes uniques requises")
    caps = tuple(caps)
    bad = [c for c in caps if c in FORBIDDEN_CAPABILITIES or c not in ALLOWED_CAPABILITIES]
    if bad:
        raise PluginError(f"capacités interdites/inconnues: {bad}")
    api = m.get("api_version", API_VERSION)
    if api != API_VERSION:
        raise PluginError(f"api_version {api} incompatible (attendu {API_VERSION})")
    origin = m.get("origin", "custom")
    if origin not in ("custom", "third_party"):
        raise PluginError("origin invalide")
    return Plugin(pid, name.strip(), ver, asset, caps, api, False, origin)

@dataclass
class PluginRegistry:
    _plugins: dict = field(default_factory=dict)

    def register(self, manifest: dict) -> Plugin:
        p = validate_manifest(manifest)
        if p.plugin_id in self._plugins:
            raise PluginError(f"plugin déjà enregistré: {p.plugin_id}")
        self._plugins[p.plugin_id] = p
        return p

    def set_enabled(self, plugin_id: str, enabled: bool) -> Plugin:
        p = self._get(plugin_id)
        p.enabled = bool(enabled)
        return p

    def remove(self, plugin_id: str) -> None:
        self._get(plugin_id)
        del self._plugins[plugin_id]

    def list(self, *, enabled_only: bool = False, capability: str | None = None) -> list:
        out = [p for p in self._plugins.values()
               if (not enabled_only or p.enabled)
               and (capability is None or capability in p.capabilities)]
        return sorted(out, key=lambda p: p.plugin_id)

    def _get(self, plugin_id: str) -> Plugin:
        if plugin_id not in self._plugins:
            raise PluginError(f"plugin inconnu: {plugin_id}")
        return self._plugins[plugin_id]
