"""Prototype pur « contrat import asset confiné ».

Simulation mémoire seulement : import par ``asset_id`` stable + hash,
probe bornée, déduplication, refus chemin libre/traversée/symlink/
format inconnu/taille excessive, média manquant rapporté honnêtement,
licence source déclarée. Aucun branchement produit, aucun commit.
Contrat : ``docs/catalogue/asset-import-sim.md``.
"""
from yourcut.catalogue.asset_import_sim.sim import (
    FORMATS, LICENCES, PROVENANCE_LICENCE, AssetEnAttente, AssetImporte,
    BornesImport, RegistreImportConfine, ResultatImport, detecter_format,
    main,
)

__all__ = [
    "FORMATS", "LICENCES", "PROVENANCE_LICENCE", "AssetEnAttente",
    "AssetImporte", "BornesImport", "RegistreImportConfine",
    "ResultatImport", "detecter_format", "main",
]
