"""Prototype pur « contrat QC organisation assets IA ».

Simulation mémoire seulement : assets déjà décrits, catégories/
licences/étiquettes fermées, doublons de noms déclarés, proposition de
revue jamais appliquée. Aucun fichier lu, aucun renommage/déplacement/
suppression, aucun branchement produit, aucun commit.
Contrat : ``docs/catalogue/asset-organization-qc-sim.md``.
"""
from yourcut.catalogue.asset_organization_qc_sim.sim import (
    CATEGORIES, ETIQUETTES, KINDS, LICENCES, VERDICTS,
    AssetDeclare, RefusOrganisation, evaluer_organisation, main,
)

__all__ = [
    "CATEGORIES", "ETIQUETTES", "KINDS", "LICENCES", "VERDICTS",
    "AssetDeclare", "RefusOrganisation", "evaluer_organisation", "main",
]
