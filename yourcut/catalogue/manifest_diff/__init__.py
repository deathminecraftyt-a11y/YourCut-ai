"""Prototype manifeste de sauvegarde incrémental hash avant/après (logique pure).

Voir ``docs/catalogue/manifest-diff-prototype.md``. Aucune E/S, aucune
archive réelle : manifestes et contenus en mémoire, diff et plan retournés.
"""

from .manifest_diff import (
    DiffManifestes,
    EntreeManifeste,
    ErreurManifest,
    GroupeAmbigu,
    ManifestRefuseError,
    Manifeste,
    Modification,
    Operation,
    Renommage,
    ResultatDiff,
    ResultatManifeste,
    appliquer_diff,
    comparer_manifestes,
    construire_manifeste,
    hash_contenu,
    normaliser_manifeste,
)

__all__ = [
    "DiffManifestes",
    "EntreeManifeste",
    "ErreurManifest",
    "GroupeAmbigu",
    "ManifestRefuseError",
    "Manifeste",
    "Modification",
    "Operation",
    "Renommage",
    "ResultatDiff",
    "ResultatManifeste",
    "appliquer_diff",
    "comparer_manifestes",
    "construire_manifeste",
    "hash_contenu",
    "normaliser_manifeste",
]
