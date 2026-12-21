"""Prototype pur « contrat archive projet IA ».

Manifeste canonique hashé, assets par ID, restauration en projection
sans écrasement, refus fail-closed, simulation tmp système seulement.
Aucun branchement produit, aucun commit.
Contrat : ``docs/catalogue/project-archive-sim.md``.
"""
from yourcut.catalogue.project_archive_sim.sim import (
    KINDS, MAX_ASSETS, SCHEMA, AssetArchive, Manifeste,
    ProjectionRestauration, Refus, ResultatArchive, construire_manifeste,
    main, projeter_restauration, simuler_ecriture_tmp,
    simuler_relecture_tmp, valider_demande, verifier_manifeste,
)

__all__ = [
    "KINDS", "MAX_ASSETS", "SCHEMA", "AssetArchive", "Manifeste",
    "ProjectionRestauration", "Refus", "ResultatArchive",
    "construire_manifeste", "main", "projeter_restauration",
    "simuler_ecriture_tmp", "simuler_relecture_tmp", "valider_demande",
    "verifier_manifeste",
]
