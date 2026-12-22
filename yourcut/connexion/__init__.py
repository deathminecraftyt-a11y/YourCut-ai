"""Connexion au compte Quantum : modèle d'état, accueil natif et
client OAuth PKCE réel (whoami gardien, révocation serveur),
Python stdlib, fail-closed, aucun mot de passe dans l'app.
Voir README.md."""
from .accueil import (
    CLIENT_ID_OFFICIEL, DOMAINE_AUTH, ISSUER, SCOPES_DEFAUT,
    URL_AUTH, URL_RESOURCE,
    AccueilNatif, EtatAccueil, charger_choix,
    email_prefill_config_locale, enregistrer_choix,
)
from .client_natif import (
    URL_REVOKE, URL_TOKEN, URL_WHOAMI, ClientQuantumNatif,
    EcouteLoopback, ErreurServeurQuantum, SessionNatif,
    connecter_via_navigateur, ouvrir_navigateur_systeme,
)
from .backend_factice import BackendFactice, BackendIndisponible
from .coffre_os import (
    SERVICE_COFFRE, CoffreOS, ErreurCoffre, coffre_os_par_defaut,
)
from .modele import (
    Appairage, AppairageRefuse, Compte, ConnexionError, DonneeInvalide,
    EtatConnexion, OctroiService, RegistreServices, ServiceEcosysteme,
    StatutConnexion, StatutService, TransitionInterdite,
)
from .service import ServiceConnexion, vue_interface

__all__ = [
    "CLIENT_ID_OFFICIEL", "DOMAINE_AUTH", "ISSUER", "SCOPES_DEFAUT",
    "URL_AUTH",
    "URL_RESOURCE", "AccueilNatif", "EtatAccueil", "charger_choix",
    "email_prefill_config_locale", "enregistrer_choix",
    "URL_REVOKE", "URL_TOKEN", "URL_WHOAMI", "ClientQuantumNatif",
    "EcouteLoopback", "ErreurServeurQuantum", "SessionNatif",
    "connecter_via_navigateur", "ouvrir_navigateur_systeme",
    "SERVICE_COFFRE", "CoffreOS", "ErreurCoffre", "coffre_os_par_defaut",
    "Appairage", "AppairageRefuse", "BackendFactice", "BackendIndisponible",
    "Compte", "ConnexionError", "DonneeInvalide", "EtatConnexion",
    "OctroiService", "RegistreServices", "ServiceConnexion",
    "ServiceEcosysteme", "StatutConnexion", "StatutService",
    "TransitionInterdite", "vue_interface",
]
