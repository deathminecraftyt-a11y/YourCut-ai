"""Compatibilité scripts externes — classification pure, jamais d'exécution.

Un script externe (.py/.js/.jsx/.sh…) n'est jamais exécuté (garde MCP :
script/shell interdits). Il peut seulement être converti en recette typée
du catalogue fermé, relue et approuvée, ou refusé.
"""
from __future__ import annotations
import re

_ASSET = re.compile(r"^asset_[A-Za-z0-9_-]{4,64}$")
_ROUTES = {
    ".py": ("recipe_convert", "moteur_separe:conversion"),
    ".js": ("recipe_convert", "moteur_separe:conversion"),
    ".jsx": ("recipe_convert", "moteur_separe:effectcraft"),
    ".json": ("recipe_import", "core"),
}
_REFUSED = {".sh", ".bash", ".zsh", ".bat", ".cmd", ".ps1", ".exe", ".dll", ".so", ".dylib"}

def classify_external_script(asset_id: str, filename: str) -> dict:
    if not isinstance(asset_id, str) or not _ASSET.match(asset_id):
        raise ValueError("asset_id requis (aucun chemin/URL)")
    if not isinstance(filename, str) or "/" in filename or "\\" in filename or not filename.strip():
        raise ValueError("nom de fichier simple requis")
    ext = "." + filename.rsplit(".", 1)[1].lower() if "." in filename else ""
    if ext in _REFUSED:
        return {"asset_id": asset_id, "extension": ext, "action": "refuse",
                "execute": False, "reason": "exécutable/shell interdit"}
    if ext in _ROUTES:
        action, engine = _ROUTES[ext]
        return {"asset_id": asset_id, "extension": ext, "action": action,
                "engine": engine, "execute": False, "approval_required": True}
    return {"asset_id": asset_id, "extension": ext, "action": "refuse",
            "execute": False, "reason": "format inconnu"}
