"""Modèle d'état de l'écran d'accueil natif (premier lancement).

Quatre états, et quatre seulement :

- ``INCONNU`` : premier lancement, aucun choix encore fait (ou choix
  illisible/corrompu). L'écran d'accueil s'affiche.
- ``NON_CONNECTE`` : l'utilisateur a choisi le compte Quantum mais
  aucune session n'est prouvée. L'écran d'accueil s'affiche.
- ``CONNECTE`` : session prouvée par le serveur (``whoami``), jamais
  par un clic, un retour OAuth seul, un e-mail ou un fichier local.
- ``LOCAL_SANS_COMPTE`` : « Continuer sans compte », tout reste local.

Règles de sécurité (fail-closed) :

- L'e-mail suggéré pré-rempli (``EMAIL_SUGGERE``) est une simple aide
  de saisie, modifiable, **sans aucun privilège** : taper cet e-mail,
  ou même le recevoir du serveur, ne donne ni connexion ni rôle.
- ``est_admin`` n'est vrai que si le payload ``whoami`` du serveur,
  authentifié, porte exactement ``role == "admin"``. Tout autre rôle
  (``user``, inconnu, absent, casse différente) = non-admin.
- La connexion OAuth se fait dans le **navigateur système** : ce
  modèle ne produit qu'une intention ``ouvrir_navigateur_systeme``
  (URL + ``login_hint``). Aucun champ mot de passe, aucun jeton,
  aucun code à coller n'existe ici.
- Le retour OAuth ne connecte pas : seul ``confirmer_whoami()``
  fait passer à ``CONNECTE``.
- La persistance ne contient que le choix (``compte``/``local``) et
  l'e-mail à pré-remplir : jamais de secret, jamais de rôle, jamais
  d'état « connecté » restaurable. Au redémarrage, un choix
  ``compte`` repart en ``NON_CONNECTE`` jusqu'à un nouveau ``whoami``.

Python stdlib uniquement, aucun réseau.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from .modele import DonneeInvalide, TransitionInterdite

SCHEMA = "yourcut.connexion.accueil/1"

# Aide de saisie pré-remplie au premier lancement. Aucun privilège :
# ni connexion, ni rôle, ni accès admin n'en découlent, jamais.
EMAIL_SUGGERE = "nloxyt.official@gmail.com"

# Page d'auth Quantum unique (même base que le MCP unique et que
# `AUTH_URL` de filmcraft panels/quantum_account.rs). Ouverte dans le
# navigateur système, jamais embarquée (WebView interdite).
URL_AUTH = "https://quantum-mcp-nlox.vercel.app/mcp"

_ROLE_ADMIN = "admin"
_CHOIX = frozenset({"compte", "local"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Clés interdites dans la persistance : un secret ou un privilège ne
# transite jamais par ce fichier.
_CLES_INTERDITES = frozenset(
    {
        "token", "jeton", "secret", "password", "mot_de_passe", "code",
        "api_key", "refresh_token", "access_token", "role", "admin",
        "est_admin", "connecte", "authenticated",
    }
)
_CLES_AUTORISEES = frozenset({"schema", "choix", "email_prefill"})


class EtatAccueil(Enum):
    INCONNU = "inconnu"
    NON_CONNECTE = "non_connecte"
    CONNECTE = "connecte"
    LOCAL_SANS_COMPTE = "local_sans_compte"


def _normaliser_email(valeur, nom="email") -> str:
    if not isinstance(valeur, str):
        raise DonneeInvalide(f"{nom}: chaîne requise")
    email = valeur.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.match(email):
        raise DonneeInvalide(f"{nom}: adresse invalide")
    return email


@dataclass
class AccueilNatif:
    """État de l'accueil. Créer via ``premier_lancement()`` ou
    ``depuis_dict()`` ; les transitions passent par les méthodes."""

    etat: EtatAccueil = EtatAccueil.INCONNU
    email_prefill: str = EMAIL_SUGGERE
    en_attente_navigateur: bool = False
    # Identité rapportée par le serveur (whoami) uniquement.
    email_compte: str | None = None
    role_serveur: str | None = None
    message: str | None = None

    # -- construction -------------------------------------------------
    @classmethod
    def premier_lancement(cls) -> "AccueilNatif":
        return cls()

    # -- propriétés dérivées (jamais stockées) ------------------------
    @property
    def afficher_ecran_accueil(self) -> bool:
        """L'écran bloque l'entrée seulement avant un choix prouvé."""
        return self.etat in (EtatAccueil.INCONNU, EtatAccueil.NON_CONNECTE)

    @property
    def est_admin(self) -> bool:
        """Admin seulement si le serveur l'a confirmé via whoami."""
        return (
            self.etat is EtatAccueil.CONNECTE
            and self.role_serveur == _ROLE_ADMIN
        )

    @property
    def choix(self) -> str | None:
        if self.etat is EtatAccueil.LOCAL_SANS_COMPTE:
            return "local"
        if self.etat in (EtatAccueil.NON_CONNECTE, EtatAccueil.CONNECTE):
            return "compte"
        return None

    # -- saisie --------------------------------------------------------
    def modifier_email_prefill(self, email: str) -> None:
        """Changer l'e-mail pré-rempli : aucun effet sur l'état/rôle."""
        self.email_prefill = _normaliser_email(email, "email_prefill")

    # -- transitions ---------------------------------------------------
    def continuer_sans_compte(self) -> None:
        if self.etat is EtatAccueil.CONNECTE:
            raise TransitionInterdite(
                "déconnecter d'abord avant de continuer sans compte"
            )
        self.etat = EtatAccueil.LOCAL_SANS_COMPTE
        self.en_attente_navigateur = False
        self.email_compte = None
        self.role_serveur = None
        self.message = None

    def demarrer_connexion(self) -> dict:
        """Intention d'ouvrir l'OAuth dans le navigateur système.

        Ne connecte rien : l'état reste NON_CONNECTE, en attente.
        ``login_hint`` n'est que l'e-mail pré-rempli, sans privilège.
        """
        if self.etat is EtatAccueil.CONNECTE:
            raise TransitionInterdite("déjà connecté")
        self.etat = EtatAccueil.NON_CONNECTE
        self.en_attente_navigateur = True
        self.message = None
        return {
            "type": "ouvrir_navigateur_systeme",
            "url": URL_AUTH,
            "login_hint": self.email_prefill,
        }

    def annuler_connexion(self) -> None:
        if not self.en_attente_navigateur:
            raise TransitionInterdite("aucune connexion en attente")
        self.en_attente_navigateur = False
        self.message = "Connexion annulée. Vous pouvez réessayer ou continuer sans compte."

    def echec_navigateur(self) -> None:
        """Le navigateur système n'a pas pu s'ouvrir : on le dit."""
        if not self.en_attente_navigateur:
            raise TransitionInterdite("aucune connexion en attente")
        self.en_attente_navigateur = False
        self.message = (
            "Le navigateur n'a pas pu s'ouvrir. Ouvrez cette adresse "
            f"vous-même : {URL_AUTH}"
        )

    def recevoir_retour_oauth(self) -> None:
        """Retour du navigateur : ne prouve rien, whoami décidera."""
        if not self.en_attente_navigateur:
            raise TransitionInterdite("retour OAuth sans connexion en attente")
        self.en_attente_navigateur = False
        self.message = "Vérification du compte en cours…"

    def confirmer_whoami(self, payload) -> None:
        """Seule porte vers CONNECTE : la réponse serveur whoami.

        Payload attendu : ``{"authenticated": bool, "email": str,
        "role": str}``. Mal formé ou non authentifié = on reste
        NON_CONNECTE (fail-closed), sans rôle inventé.
        """
        if self.etat is EtatAccueil.LOCAL_SANS_COMPTE:
            raise TransitionInterdite(
                "whoami reçu en mode local : démarrer une connexion d'abord"
            )
        if not isinstance(payload, dict):
            raise DonneeInvalide("whoami: objet requis")
        if payload.get("authenticated") is not True:
            self.etat = EtatAccueil.NON_CONNECTE
            self.en_attente_navigateur = False
            self.email_compte = None
            self.role_serveur = None
            self.message = "Session non confirmée par le serveur. Réessayez la connexion."
            return
        # Authentifié : l'e-mail serveur est affiché, le rôle serveur
        # seul décide de l'admin. Rôle absent/inconnu = non-admin.
        email = payload.get("email")
        self.email_compte = (
            _normaliser_email(email, "whoami.email")
            if isinstance(email, str) and email.strip()
            else None
        )
        role = payload.get("role")
        self.role_serveur = role if isinstance(role, str) else None
        self.etat = EtatAccueil.CONNECTE
        self.en_attente_navigateur = False
        self.message = None
        if self.email_compte:
            self.email_prefill = self.email_compte

    def deconnecter(self) -> None:
        """Retour à NON_CONNECTE ; le choix « compte » est conservé."""
        if self.etat is not EtatAccueil.CONNECTE:
            raise TransitionInterdite("pas de session à déconnecter")
        self.etat = EtatAccueil.NON_CONNECTE
        self.email_compte = None
        self.role_serveur = None
        self.en_attente_navigateur = False
        self.message = None

    def oublier_choix(self) -> None:
        """Réinitialiser comme un premier lancement."""
        self.etat = EtatAccueil.INCONNU
        self.email_prefill = EMAIL_SUGGERE
        self.en_attente_navigateur = False
        self.email_compte = None
        self.role_serveur = None
        self.message = None

    # -- vue ------------------------------------------------------------
    def vue_accueil(self) -> dict:
        """Projection d'interface (textes FR), sans framework d'UI.

        Aucun champ mot de passe/code n'existe dans cette vue.
        """
        actions = []
        if self.etat in (EtatAccueil.INCONNU, EtatAccueil.NON_CONNECTE):
            if self.en_attente_navigateur:
                actions = ["annuler_connexion"]
            else:
                actions = ["se_connecter_navigateur", "continuer_sans_compte"]
        elif self.etat is EtatAccueil.LOCAL_SANS_COMPTE:
            actions = ["se_connecter_navigateur"]
        elif self.etat is EtatAccueil.CONNECTE:
            actions = ["se_deconnecter"]
        return {
            "etat": self.etat.value,
            "afficher_ecran_accueil": self.afficher_ecran_accueil,
            "titre": "Bienvenue dans YourCut AI",
            "email_prefill": self.email_prefill,
            "email_modifiable": True,
            "domaine_auth": "quantum-mcp-nlox.vercel.app",
            "texte_connexion": (
                "La connexion se fait dans votre navigateur, sur "
                "quantum-mcp-nlox.vercel.app. YourCut ne vous demandera "
                "jamais votre mot de passe."
            ),
            "texte_local": "Continuer sans compte : tout reste sur cet appareil.",
            "en_attente_navigateur": self.en_attente_navigateur,
            "email_compte": self.email_compte,
            "est_admin": self.est_admin,
            "message": self.message,
            "actions": actions,
        }

    # -- persistance du choix (sans secret) -----------------------------
    def vers_dict(self) -> dict:
        """Choix + e-mail pré-rempli seulement. Jamais d'état/rôle."""
        return {
            "schema": SCHEMA,
            "choix": self.choix,
            "email_prefill": self.email_prefill,
        }

    @classmethod
    def depuis_dict(cls, donnees) -> "AccueilNatif":
        """Restaurer un choix. CONNECTE/admin ne sont pas restaurables :
        un choix « compte » repart NON_CONNECTE, whoami re-prouvera."""
        if not isinstance(donnees, dict):
            raise DonneeInvalide("accueil: objet requis")
        cles = set(donnees)
        interdites = cles & _CLES_INTERDITES
        if interdites:
            raise DonneeInvalide(
                f"accueil: clés interdites {sorted(interdites)}"
            )
        inconnues = cles - _CLES_AUTORISEES
        if inconnues:
            raise DonneeInvalide(f"accueil: clés inconnues {sorted(inconnues)}")
        if donnees.get("schema") != SCHEMA:
            raise DonneeInvalide("accueil: schéma inconnu")
        choix = donnees.get("choix")
        if choix is not None and choix not in _CHOIX:
            raise DonneeInvalide("accueil: choix invalide")
        email = donnees.get("email_prefill", EMAIL_SUGGERE)
        accueil = cls(email_prefill=_normaliser_email(email, "email_prefill"))
        if choix == "local":
            accueil.etat = EtatAccueil.LOCAL_SANS_COMPTE
        elif choix == "compte":
            accueil.etat = EtatAccueil.NON_CONNECTE
        return accueil


def enregistrer_choix(accueil: AccueilNatif, chemin) -> None:
    """Écriture atomique du choix (0600), sans secret."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=chemin.parent, prefix=".accueil-", suffix=".tmp")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(accueil.vers_dict(), f, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, chemin)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def charger_choix(chemin) -> AccueilNatif:
    """Absent, illisible ou corrompu = premier lancement (INCONNU),
    jamais un crash ni un état privilégié inventé."""
    try:
        donnees = json.loads(Path(chemin).read_text(encoding="utf-8"))
        return AccueilNatif.depuis_dict(donnees)
    except (OSError, ValueError, DonneeInvalide):
        return AccueilNatif.premier_lancement()
