"""Prototype pur « contrat sandbox plugins/effets tiers ».

Logique pure uniquement : aucun code tiers téléchargé, installé, chargé
ou exécuté. Voir ``docs/catalogue/plugin-sandbox-sim.md``.
"""

from .contract import (
    ApprobationHumaine,
    DecisionInstallation,
    FichierPaquet,
    LimitesRessources,
    ManifestePlugin,
    Parametre,
    PlanInvocationSimule,
    PolitiqueInstallation,
    RefusSandbox,
    RegistreConfiance,
    SignataireConfiance,
    comparer_mise_a_jour,
    demande_fixture,
    evaluer_installation,
    evaluer_invocation,
    manifeste_fixture,
    registre_fixture,
    signature_fixture,
    verificateur_fixture,
)

__all__ = [
    "ApprobationHumaine",
    "DecisionInstallation",
    "FichierPaquet",
    "LimitesRessources",
    "ManifestePlugin",
    "Parametre",
    "PlanInvocationSimule",
    "PolitiqueInstallation",
    "RefusSandbox",
    "RegistreConfiance",
    "SignataireConfiance",
    "comparer_mise_a_jour",
    "demande_fixture",
    "evaluer_installation",
    "evaluer_invocation",
    "manifeste_fixture",
    "registre_fixture",
    "signature_fixture",
    "verificateur_fixture",
]
