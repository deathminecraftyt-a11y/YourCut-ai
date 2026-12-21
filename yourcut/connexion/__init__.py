"""Prototype local de l'interface de connexion Quantum.

Modèle d'état (compte, services de l'écosystème, appairage, scopes,
révocation) en Python stdlib, faux backend en mémoire, aucun réseau,
aucun secret, fail-closed. Voir README.md.
"""
from .accueil import (
    EMAIL_SUGGERE, URL_AUTH, AccueilNatif, EtatAccueil,
    charger_choix, enregistrer_choix,
)
from .backend_factice import BackendFactice, BackendIndisponible
from .modele import (
    Appairage, AppairageRefuse, Compte, ConnexionError, DonneeInvalide,
    EtatConnexion, OctroiService, RegistreServices, ServiceEcosysteme,
    StatutConnexion, StatutService, TransitionInterdite,
)
from .service import ServiceConnexion, vue_interface

__all__ = [
    "EMAIL_SUGGERE", "URL_AUTH", "AccueilNatif", "EtatAccueil",
    "charger_choix", "enregistrer_choix",
    "Appairage", "AppairageRefuse", "BackendFactice", "BackendIndisponible",
    "Compte", "ConnexionError", "DonneeInvalide", "EtatConnexion",
    "OctroiService", "RegistreServices", "ServiceConnexion",
    "ServiceEcosysteme", "StatutConnexion", "StatutService",
    "TransitionInterdite", "vue_interface",
]
