"""Politique d'import YourCut (agent 008) — pure logique stdlib, aucun réseau.

Ne télécharge rien, n'exécute rien, ne touche aucun chemin libre : elle
classe une demande d'import et refuse ce qui est dangereux avant que le
noyau (asset_id seulement, approbation) ne prenne le relais.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

__all__ = ["ImportDecision", "classify_import", "validate_import_url"]

# Extensions déclaratives acceptées par famille (le contenu reste sondé
# par yourcut.core.assets.sniff_content ; l'extension ne prouve rien).
_DECLARATIVE = {
    "effect_preset": {".json"},
    "transition": {".json"},
    "graphic_template": {".json"},
    "model_3d": {".glb", ".gltf", ".obj", ".usd", ".usdz"},
    "media": {".mp4", ".mov", ".mkv", ".mp3", ".wav", ".png", ".jpg",
              ".jpeg", ".webp", ".srt", ".vtt"},
}
# Code exécutable / archives : jamais importés comme effet/plugin.
_FORBIDDEN_EXT = {".dll", ".so", ".dylib", ".exe", ".zip", ".tar", ".gz",
                  ".7z", ".rar", ".py", ".js", ".sh", ".bat", ".vst3",
                  ".component", ".clap", ".aep", ".mogrt"}
_SOURCES = {"local_picker", "external_disk", "phone", "camera", "cloud", "url"}
_HARDWARE_SOURCES = {"phone", "camera"}
_CLOUD_SOURCES = {"cloud"}
_ASSET_ID_RE = re.compile(r"^asset_[A-Za-z0-9_-]{32,64}$")


@dataclass(frozen=True)
class ImportDecision:
    allowed: bool
    route: str  # core_asset | separate_engine | hardware | cloud | refused
    approval: str  # none | user_picker | enhanced | account_consent
    reason: str


def validate_import_url(url: str) -> ImportDecision:
    """Valide une URL d'import sans la résoudre ni la télécharger.

    Refus : non-https, identifiants embarqués, IP littérale (SSRF),
    localhost, port non standard, extension exécutable/archive.
    La résolution DNS + blocage IP privée reste au moteur de fetch séparé.
    """
    if not isinstance(url, str) or not url or len(url) > 2048:
        return ImportDecision(False, "refused", "enhanced", "url_invalide")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return ImportDecision(False, "refused", "enhanced", "https_requis")
    if parts.username or parts.password:
        return ImportDecision(False, "refused", "enhanced", "identifiants_interdits")
    host = parts.hostname.lower()
    if host in {"localhost"} or host.endswith((".local", ".internal")):
        return ImportDecision(False, "refused", "enhanced", "hote_prive")
    try:
        ipaddress.ip_address(host)
        return ImportDecision(False, "refused", "enhanced", "ip_litterale_interdite")
    except ValueError:
        pass
    if parts.port not in (None, 443):
        return ImportDecision(False, "refused", "enhanced", "port_interdit")
    ext = _extension(parts.path)
    if ext in _FORBIDDEN_EXT:
        return ImportDecision(False, "refused", "enhanced", "extension_interdite")
    return ImportDecision(True, "separate_engine", "enhanced",
                          "fetch_separe_avec_controle_dns_et_hash")


def _extension(name: str) -> str:
    name = name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""


def classify_import(*, family: str, source: str, filename: str = "",
                    asset_id: str = "", url: str = "") -> ImportDecision:
    """Classe une demande d'import (ids 62-70) sans effet de bord."""
    if source not in _SOURCES:
        return ImportDecision(False, "refused", "enhanced", "source_inconnue")
    if asset_id and not _ASSET_ID_RE.match(asset_id):
        return ImportDecision(False, "refused", "enhanced", "asset_id_invalide")
    ext = _extension(filename)
    if ext in _FORBIDDEN_EXT:
        # Plugin/effet binaire ou .mogrt propriétaire : jamais chargé en
        # processus ; au mieux moteur séparé sandboxé après audit licence.
        return ImportDecision(False, "separate_engine", "enhanced",
                              "binaire_plugin_refuse_en_processus")
    if source in _HARDWARE_SOURCES:
        return ImportDecision(True, "hardware", "user_picker",
                              "appareil_physique_et_consentement_requis")
    if source in _CLOUD_SOURCES:
        return ImportDecision(True, "cloud", "account_consent",
                              "compte_cloud_et_consentement_requis")
    if source == "url":
        return validate_import_url(url)
    allowed_ext = _DECLARATIVE.get(family)
    if allowed_ext is None:
        return ImportDecision(False, "refused", "enhanced", "famille_inconnue")
    if ext and ext not in allowed_ext:
        return ImportDecision(False, "refused", "enhanced", "extension_non_declarative")
    if family == "model_3d":
        return ImportDecision(True, "separate_engine", "enhanced",
                              "rendu_3d_moteur_separe_blender_gpl")
    # local_picker / external_disk : l'utilisateur choisit, le noyau copie
    # par hash et ne rend qu'un asset_id opaque à l'IA.
    return ImportDecision(True, "core_asset", "user_picker",
                          "selection_utilisateur_puis_asset_id")
