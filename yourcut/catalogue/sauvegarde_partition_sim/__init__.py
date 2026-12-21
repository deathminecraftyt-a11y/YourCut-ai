"""Prototype partition sauvegarde exhaustive (logique pure, fixtures).

Voir ``docs/catalogue/sauvegarde-partition-sim.md``. Aucune E/S, aucun
scan réel : chaque chemin fixture est classé exactement une fois
(lot / EXCLU-PRIVÉ / ABANDON signé / ignoré-avec-verdict), RELIQUAT = 0
prouvé ou refus nommé, classes recouvrantes et dépôts git imbriqués
refusés, manifeste deux temps (métadonnées v1 puis journal chaîné),
projection (chemin, sha256, mode_git) vérifiable.
"""

from .partition_sim import (
    Affectation,
    EntreeFixture,
    EntreeRestauree,
    Evenement,
    Journal,
    MetadonneesV1,
    Motif,
    RefusPartition,
    RegleClasse,
    ResultatPartition,
    absents_attendus,
    ajouter_evenement,
    construire_metadonnees_v1,
    hash_projection,
    hash_regles,
    journal_vide,
    partitionner,
    projection,
    regles_par_defaut,
    valider_regles,
    verifier_deux_temps,
    verifier_journal,
    verifier_metadonnees_v1,
    verifier_projection,
)

__all__ = [
    "Affectation",
    "EntreeFixture",
    "EntreeRestauree",
    "Evenement",
    "Journal",
    "MetadonneesV1",
    "Motif",
    "RefusPartition",
    "RegleClasse",
    "ResultatPartition",
    "absents_attendus",
    "ajouter_evenement",
    "construire_metadonnees_v1",
    "hash_projection",
    "hash_regles",
    "journal_vide",
    "partitionner",
    "projection",
    "regles_par_defaut",
    "valider_regles",
    "verifier_deux_temps",
    "verifier_journal",
    "verifier_metadonnees_v1",
    "verifier_projection",
]
