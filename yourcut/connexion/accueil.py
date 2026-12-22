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

- **Aucun e-mail n'est livré en dur dans le produit.** L'e-mail
  pré-rempli ne vient que d'une **config locale** de l'appareil
  (variable ``YOURCUT_PREFILL_EMAIL``, choix persisté localement en
  ``0600``, ou saisie de l'utilisateur) ; par défaut il est vide.
  C'est une simple aide de saisie, modifiable, **sans aucun
  privilège** : taper une adresse, ou même la recevoir du serveur,
  ne donne ni connexion ni rôle.
- ``est_admin`` n'est vrai que si le payload ``whoami`` du serveur,
  authentifié, porte exactement ``role == "admin"``. Le rôle vient
  **du serveur seulement** : aucun e-mail, nom ou fichier local ne
  le confère. Tout autre rôle (``user``, inconnu, absent, casse
  différente) = non-admin.
- La connexion OAuth 2.1 se fait dans le **navigateur système**,
  vers la page d'auth Quantum unique (``ISSUER`` épinglé en dur,
  endpoint ``/authorize``), avec **PKCE S256 obligatoire** et un
  ``state`` aléatoire à usage unique. Ce modèle ne produit qu'une
  intention ``ouvrir_navigateur_systeme`` ; le ``code_verifier``
  reste en mémoire, n'est remis qu'une fois à l'appelant pour
  l'échange du code, et n'est jamais persisté ni affiché. Aucun
  champ mot de passe, aucun jeton, aucun code à coller n'existe ici.
  ``client_id`` officiel ``yourcut-natif`` par défaut
  (pré-enregistré côté serveur, activation 2026-12-22, voir
  clients_officiels.py).
  Argument ou config locale ``YOURCUT_OAUTH_CLIENT_ID`` = override
  de dev/test, affiché comme tel. Sans ``redirect_uri`` valide, le
  flux ne démarre pas : refus fermé, jamais d'URL approximative.
- Le retour OAuth ne connecte pas et est **lié au flux en attente** :
  ``state`` exact (comparaison constante, consommé) et ``iss``, s'il
  est présent, égal à l'issuer épinglé. Seul ``confirmer_whoami()``
  fait passer à ``CONNECTE``, et **uniquement après un flux OAuth
  complet dans ce processus** (démarrage → retour validé → whoami) :
  un payload whoami reçu sans flux, en mode local, après expiration
  du flux (10 min) ou en rejeu est refusé. L'appelant doit obtenir
  ce payload par TLS authentifié auprès de ``ISSUER`` avec le jeton
  issu de l'échange PKCE ; ce modèle sans réseau ne peut pas le
  vérifier lui-même, il garantit l'ordre et l'unicité du flux.
- La persistance ne contient que le choix (``compte``/``local``) et
  l'e-mail local à pré-remplir : jamais de secret, jamais de rôle,
  jamais d'état « connecté » restaurable. Au redémarrage, un choix
  ``compte`` repart en ``NON_CONNECTE`` jusqu'à un nouveau flux
  OAuth + ``whoami``.

Python stdlib uniquement, aucun réseau.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from .modele import DonneeInvalide, TransitionInterdite

SCHEMA = "yourcut.connexion.accueil/1"

# Page d'auth Quantum unique, épinglée (même issuer que le MCP unique
# et que le web). Ouverte dans le navigateur système, jamais embarquée
# (WebView interdite), jamais configurable par un paramètre distant.
ISSUER = "https://quantum-mcp-nlox.vercel.app"
URL_AUTH = ISSUER + "/authorize"
URL_RESOURCE = ISSUER + "/mcp"
DOMAINE_AUTH = "quantum-mcp-nlox.vercel.app"

# Config locale de l'appareil uniquement (jamais livrée dans le
# produit, aucun privilège attaché à ces valeurs).
ENV_EMAIL_PREFILL = "YOURCUT_PREFILL_EMAIL"
ENV_OAUTH_CLIENT_ID = "YOURCUT_OAUTH_CLIENT_ID"
ENV_OAUTH_REDIRECT_URI = "YOURCUT_OAUTH_REDIRECT_URI"

# Client public officiel natif (aucun secret, PKCE S256),
# pré-enregistré côté serveur (activation 2026-12-22).
CLIENT_ID_OFFICIEL = "yourcut-natif"

# Moindre privilège par défaut ; quantum:full et tout scope admin
# sont refusés, jamais demandés depuis l'accueil. L'app YourCut ne
# demande QUE ses propres scopes (docs/connexion-quantum.md §6) :
# un token volé dans YourCut ne doit ouvrir ni les conversations
# Quantum AI, ni Wiki-AI, ni Search, ni le hub. Les scopes des
# autres services se demandent depuis leurs propres apps / la page
# d'auth unique, jamais d'ici — refus en bloc, fail-closed.
SCOPES_DEFAUT = ("quantum:yourcut:read",)
_SCOPES_AUTORISES = frozenset({
    "quantum:yourcut:read",
    "quantum:yourcut:write",
})

_ROLE_ADMIN = "admin"
_CHOIX = frozenset({"compte", "local"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
# redirect_uri : https sans fragment ni userinfo, ou http loopback
# (RFC 8252, apps natives). Tout le reste est refusé.
_REDIRECT_HTTPS_RE = re.compile(
    r"^https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[^\s#]*)?$")
_REDIRECT_LOOPBACK_RE = re.compile(
    r"^http://(?:127\.0\.0\.1|localhost|\[::1\])"
    r"(?::[0-9]{1,5})?(?:/[^\s#]*)?$")
_FLUX_TTL_SECONDES = 600
# Clés interdites dans la persistance : un secret ou un privilège ne
# transite jamais par ce fichier.
_CLES_INTERDITES = frozenset(
    {
        "token", "jeton", "secret", "password", "mot_de_passe", "code",
        "api_key", "refresh_token", "access_token", "role", "admin",
        "est_admin", "connecte", "authenticated",
        "code_verifier", "state", "client_id",
    }
)
_CLES_AUTORISEES = frozenset({"schema", "choix", "email_prefill"})
# Alias publics pour la revalidation défense-en-profondeur du client
# natif (client_natif.py) : mêmes règles, une seule source.
SCOPES_AUTORISES = _SCOPES_AUTORISES
CLIENT_ID_RE = _CLIENT_ID_RE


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


def _email_optionnel(valeur, nom="email_prefill") -> str:
    """E-mail pré-rempli : vide autorisé (défaut produit)."""
    if valeur is None:
        return ""
    if isinstance(valeur, str) and not valeur.strip():
        return ""
    return _normaliser_email(valeur, nom)


def email_prefill_config_locale() -> str:
    """E-mail pré-rempli depuis la config locale de l'appareil.

    ``YOURCUT_PREFILL_EMAIL`` seulement ; absent ou invalide = vide.
    Aucun privilège ne découle de cette valeur, jamais.
    """
    brut = os.environ.get(ENV_EMAIL_PREFILL, "")
    try:
        return _email_optionnel(brut)
    except DonneeInvalide:
        return ""


def _quote(valeur: str) -> str:
    """Percent-encoding RFC 3986 (sans urllib : aucun réseau ici)."""
    surs = ("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
            "0123456789-._~")
    return "".join(
        chr(octet) if chr(octet) in surs else f"%{octet:02X}"
        for octet in valeur.encode("utf-8"))


def _valider_redirect_uri(valeur) -> str:
    if not isinstance(valeur, str) or "://" not in valeur:
        raise DonneeInvalide("redirect_uri: URI invalide")
    autorite = valeur.split("://", 1)[1].split("/", 1)[0]
    if not autorite or "@" in autorite:
        raise DonneeInvalide("redirect_uri: userinfo interdit")
    if _REDIRECT_HTTPS_RE.match(valeur) \
            or _REDIRECT_LOOPBACK_RE.match(valeur):
        return valeur
    raise DonneeInvalide(
        "redirect_uri: https (ou http loopback) sans fragment requis")


# Alias public (revalidation par client_natif.py, même règle).
valider_redirect_uri = _valider_redirect_uri


def _valider_scopes(scopes) -> tuple:
    if scopes is None:
        return SCOPES_DEFAUT
    if isinstance(scopes, str):
        scopes = scopes.split()
    try:
        demandes = list(scopes)
    except TypeError:
        raise DonneeInvalide("scopes: liste requise") from None
    if not demandes:
        raise DonneeInvalide("scopes: au moins un scope requis")
    valides = []
    for scope in demandes:
        if scope not in _SCOPES_AUTORISES:
            raise DonneeInvalide(
                f"scope refusé depuis l'accueil : {scope!r} "
                "(YourCut ne demande que quantum:yourcut:read|write ; "
                "quantum:full, admin et les autres services jamais)")
        if scope not in valides:
            valides.append(scope)
    return tuple(valides)


@dataclass
class AccueilNatif:
    """État de l'accueil. Créer via ``premier_lancement()`` ou
    ``depuis_dict()`` ; les transitions passent par les méthodes."""

    etat: EtatAccueil = EtatAccueil.INCONNU
    # Vide par défaut : aucun e-mail livré dans le produit.
    email_prefill: str = ""
    en_attente_navigateur: bool = False
    # Identité rapportée par le serveur (whoami) uniquement.
    email_compte: str | None = None
    role_serveur: str | None = None
    message: str | None = None
    # Flux OAuth en cours (mémoire seule, jamais persisté/affiché).
    _flux_etape: str | None = field(default=None, repr=False)
    _flux_state: str | None = field(default=None, repr=False)
    _flux_verifier: str | None = field(default=None, repr=False)
    _flux_client_id: str | None = field(default=None, repr=False)
    _flux_redirect_uri: str | None = field(default=None, repr=False)
    _flux_expire: float = field(default=0.0, repr=False)

    # -- construction -------------------------------------------------
    @classmethod
    def premier_lancement(cls, email_prefill=None) -> "AccueilNatif":
        """Premier lancement. ``email_prefill`` explicite (config
        locale de l'appelant) ou ``YOURCUT_PREFILL_EMAIL`` ; sinon
        vide. Aucune adresse n'est codée dans le produit."""
        if email_prefill is None:
            email_prefill = email_prefill_config_locale()
        return cls(email_prefill=_email_optionnel(email_prefill))

    # -- propriétés dérivées (jamais stockées) ------------------------
    @property
    def afficher_ecran_accueil(self) -> bool:
        """L'écran bloque l'entrée seulement avant un choix prouvé."""
        return self.etat in (EtatAccueil.INCONNU, EtatAccueil.NON_CONNECTE)

    @property
    def est_admin(self) -> bool:
        """Admin seulement si le serveur l'a confirmé via whoami,
        après un flux OAuth complet. Aucun e-mail local n'y change
        rien."""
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
        """Changer (ou effacer) l'e-mail pré-rempli local : aucun
        effet sur l'état ni sur le rôle."""
        self.email_prefill = _email_optionnel(email)

    # -- flux OAuth (interne) -------------------------------------------
    def _effacer_flux(self) -> None:
        self._flux_etape = None
        self._flux_state = None
        self._flux_verifier = None
        self._flux_client_id = None
        self._flux_redirect_uri = None
        self._flux_expire = 0.0
        self.en_attente_navigateur = False

    def _flux_expire_ou_absent(self, etape: str) -> bool:
        return (self._flux_etape != etape
                or time.monotonic() >= self._flux_expire)

    # -- transitions ---------------------------------------------------
    def continuer_sans_compte(self) -> None:
        if self.etat is EtatAccueil.CONNECTE:
            raise TransitionInterdite(
                "déconnecter d'abord avant de continuer sans compte"
            )
        self.etat = EtatAccueil.LOCAL_SANS_COMPTE
        self._effacer_flux()
        self.email_compte = None
        self.role_serveur = None
        self.message = None

    def demarrer_connexion(self, client_id=None, redirect_uri=None,
                           scopes=None) -> dict:
        """Intention d'ouvrir l'OAuth PKCE dans le navigateur système.

        Ne connecte rien : l'état reste NON_CONNECTE, en attente du
        retour navigateur puis du whoami serveur. ``client_id`` :
        argument ou config locale = override dev/test, sinon défaut
        officiel ``CLIENT_ID_OFFICIEL``. ``redirect_uri`` vient de
        l'appelant natif ou de la config locale ; absent ou
        invalide, le flux ne démarre pas (fail-closed).
        ``login_hint`` n'est que l'e-mail local pré-rempli, sans
        privilège.
        """
        if self.etat is EtatAccueil.CONNECTE:
            raise TransitionInterdite("déjà connecté")
        # Un nouveau démarrage invalide tout flux précédent.
        self._effacer_flux()
        client_id = (client_id
                     or os.environ.get(ENV_OAUTH_CLIENT_ID, "")
                     or CLIENT_ID_OFFICIEL)
        if not isinstance(client_id, str) \
                or not _CLIENT_ID_RE.match(client_id):
            raise DonneeInvalide(
                "client OAuth invalide : connexion refusée")
        redirect_uri = _valider_redirect_uri(
            redirect_uri or os.environ.get(ENV_OAUTH_REDIRECT_URI, ""))
        scopes_valides = _valider_scopes(scopes)
        # PKCE S256 (RFC 7636) : verifier mémoire seule, jamais émis
        # dans l'intention ; seul le challenge part au navigateur.
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")
        state = secrets.token_urlsafe(32)
        self.etat = EtatAccueil.NON_CONNECTE
        self.en_attente_navigateur = True
        self.message = None
        self._flux_etape = "navigateur"
        self._flux_state = state
        self._flux_verifier = verifier
        self._flux_client_id = client_id
        self._flux_redirect_uri = redirect_uri
        self._flux_expire = time.monotonic() + _FLUX_TTL_SECONDES
        parametres = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": " ".join(scopes_valides),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": URL_RESOURCE,
        }
        if self.email_prefill:
            parametres["login_hint"] = self.email_prefill
        url_complete = URL_AUTH + "?" + "&".join(
            f"{_quote(cle)}={_quote(valeur)}"
            for cle, valeur in parametres.items())
        return {
            "type": "ouvrir_navigateur_systeme",
            "url": URL_AUTH,
            "url_complete": url_complete,
            "issuer": ISSUER,
            "resource": URL_RESOURCE,
            "domaine_auth": DOMAINE_AUTH,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": parametres["scope"],
            "scopes": list(scopes_valides),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "login_hint": self.email_prefill or None,
        }

    def annuler_connexion(self) -> None:
        if not self.en_attente_navigateur:
            raise TransitionInterdite("aucune connexion en attente")
        self._effacer_flux()
        self.message = "Connexion annulée. Vous pouvez réessayer ou continuer sans compte."

    def abandonner_flux(self, message=None) -> None:
        """Abandonner tout flux en cours (échec échange/whoami,
        refus serveur) : state/verifier effacés, retour à
        NON_CONNECTE, aucun rôle conservé. Idempotent ; ne touche
        ni au mode local ni à une session déjà prouvée."""
        self._effacer_flux()
        if self.etat in (EtatAccueil.INCONNU, EtatAccueil.NON_CONNECTE):
            self.etat = EtatAccueil.NON_CONNECTE
            self.email_compte = None
            self.role_serveur = None
            self.message = message

    def echec_navigateur(self) -> None:
        """Le navigateur système n'a pas pu s'ouvrir : on le dit.
        Aucune URL de repli à ouvrir à la main : sans le flux PKCE
        complet, un retour ne vaudrait rien."""
        if not self.en_attente_navigateur:
            raise TransitionInterdite("aucune connexion en attente")
        self._effacer_flux()
        self.message = (
            "Le navigateur n'a pas pu s'ouvrir. Réessayez la "
            f"connexion (page d'auth : {DOMAINE_AUTH}) ou continuez "
            "sans compte."
        )

    def recevoir_retour_oauth(self, state=None, iss=None) -> dict:
        """Retour du navigateur : ne prouve rien, whoami décidera.

        ``state`` doit égaler celui du flux en attente (consommé,
        anti-CSRF/rejeu) et ``iss``, s'il est présent, l'issuer
        épinglé (anti-mix-up). Retourne, une seule fois, de quoi
        échanger le code contre un jeton côté appelant
        (``code_verifier`` PKCE) ; le code lui-même n'est jamais
        stocké ici.
        """
        if self._flux_expire_ou_absent("navigateur"):
            self._effacer_flux()
            raise TransitionInterdite(
                "retour OAuth sans flux en attente (ou flux expiré)")
        if not isinstance(state, str) or not hmac.compare_digest(
                state, self._flux_state or ""):
            self._effacer_flux()
            self.message = "Retour de connexion invalide. Réessayez."
            raise TransitionInterdite(
                "state OAuth absent ou différent : retour refusé")
        if iss is not None and iss != ISSUER:
            self._effacer_flux()
            self.message = "Retour de connexion invalide. Réessayez."
            raise TransitionInterdite(
                "iss OAuth différent de l'issuer Quantum épinglé : "
                "retour refusé")
        echange = {
            "type": "echanger_code_pkce",
            "issuer": ISSUER,
            "resource": URL_RESOURCE,
            "client_id": self._flux_client_id,
            "redirect_uri": self._flux_redirect_uri,
            "code_verifier": self._flux_verifier,
            "code_challenge_method": "S256",
        }
        # State et verifier consommés : un second retour est un rejeu.
        self._flux_state = None
        self._flux_verifier = None
        self._flux_etape = "whoami"
        self.en_attente_navigateur = False
        self.message = "Vérification du compte en cours…"
        return echange

    def preparer_restauration_coffre(self) -> None:
        """Armer la restauration depuis le coffre OS (refresh token).

        Ne connecte rien et ne prouve rien : l'état reste
        NON_CONNECTE, seul le ``whoami`` authentifié qui suit le
        grant ``refresh_token`` (``client_natif.restaurer_session``)
        pourra confirmer via ``confirmer_whoami``. Même TTL et
        usage unique que le flux navigateur ; refusé en mode local
        ou déjà connecté. Le refresh token lui-même ne transite
        jamais par ce modèle."""
        if self.etat is EtatAccueil.LOCAL_SANS_COMPTE:
            raise TransitionInterdite(
                "restauration refusée en mode local sans compte")
        if self.etat is EtatAccueil.CONNECTE:
            raise TransitionInterdite("déjà connecté")
        self._effacer_flux()
        self.etat = EtatAccueil.NON_CONNECTE
        self.email_compte = None
        self.role_serveur = None
        self.message = "Vérification du compte en cours…"
        self._flux_etape = "whoami"
        self._flux_expire = time.monotonic() + _FLUX_TTL_SECONDES

    def confirmer_whoami(self, payload) -> None:
        """Seule porte vers CONNECTE : la réponse serveur whoami,
        après un flux OAuth complet (navigateur) ou une
        restauration coffre armée, dans ce processus.

        Payload attendu : ``{"authenticated": bool, "email": str,
        "role": str}``, obtenu par l'appelant via TLS authentifié
        auprès de ``ISSUER`` avec le jeton de l'échange PKCE. Sans
        flux terminé, en mode local, flux expiré ou rejeu : refus.
        Mal formé ou non authentifié = on reste NON_CONNECTE
        (fail-closed), sans rôle inventé ; le flux est consommé
        dans tous les cas. Le rôle admin ne vient que de ce payload
        serveur, jamais d'un e-mail local.
        """
        if self.etat is EtatAccueil.LOCAL_SANS_COMPTE:
            raise TransitionInterdite(
                "whoami reçu en mode local : démarrer une connexion d'abord"
            )
        if self._flux_expire_ou_absent("whoami"):
            self._effacer_flux()
            raise TransitionInterdite(
                "whoami sans flux OAuth complet en attente : refusé")
        self._effacer_flux()  # usage unique, quel que soit le résultat
        if not isinstance(payload, dict):
            self.etat = EtatAccueil.NON_CONNECTE
            self.email_compte = None
            self.role_serveur = None
            raise DonneeInvalide("whoami: objet requis")
        if payload.get("authenticated") is not True:
            self.etat = EtatAccueil.NON_CONNECTE
            self.email_compte = None
            self.role_serveur = None
            self.message = "Session non confirmée par le serveur. Réessayez la connexion."
            return
        # Authentifié : l'e-mail serveur est affiché, le rôle serveur
        # seul décide de l'admin. Rôle absent/inconnu = non-admin.
        email = payload.get("email")
        try:
            email_compte = (
                _normaliser_email(email, "whoami.email")
                if isinstance(email, str) and email.strip()
                else None
            )
        except DonneeInvalide:
            self.etat = EtatAccueil.NON_CONNECTE
            self.email_compte = None
            self.role_serveur = None
            raise
        role = payload.get("role")
        self.email_compte = email_compte
        self.role_serveur = role if isinstance(role, str) else None
        self.etat = EtatAccueil.CONNECTE
        self.message = None
        if self.email_compte:
            # Config locale future seulement, sans privilège.
            self.email_prefill = self.email_compte

    def deconnecter(self) -> None:
        """Retour à NON_CONNECTE ; le choix « compte » est conservé."""
        if self.etat is not EtatAccueil.CONNECTE:
            raise TransitionInterdite("pas de session à déconnecter")
        self.etat = EtatAccueil.NON_CONNECTE
        self._effacer_flux()
        self.email_compte = None
        self.role_serveur = None
        self.message = None

    def oublier_choix(self) -> None:
        """Réinitialiser comme un premier lancement (config locale
        d'e-mail relue, rien de livré dans le produit)."""
        self.etat = EtatAccueil.INCONNU
        self.email_prefill = email_prefill_config_locale()
        self._effacer_flux()
        self.email_compte = None
        self.role_serveur = None
        self.message = None

    # -- vue ------------------------------------------------------------
    def vue_accueil(self) -> dict:
        """Projection d'interface (textes FR), sans framework d'UI.

        Aucun champ mot de passe/code/verifier/state n'existe dans
        cette vue.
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
            "domaine_auth": DOMAINE_AUTH,
            "texte_connexion": (
                "La connexion se fait dans votre navigateur, sur "
                f"{DOMAINE_AUTH}. YourCut ne vous demandera "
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
        """Choix + e-mail local pré-rempli seulement. Jamais
        d'état/rôle/flux OAuth."""
        return {
            "schema": SCHEMA,
            "choix": self.choix,
            "email_prefill": self.email_prefill,
        }

    @classmethod
    def depuis_dict(cls, donnees) -> "AccueilNatif":
        """Restaurer un choix. CONNECTE/admin ne sont pas restaurables :
        un choix « compte » repart NON_CONNECTE, un nouveau flux
        OAuth + whoami re-prouvera la session et le rôle."""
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
        email = donnees.get("email_prefill", "")
        accueil = cls(email_prefill=_email_optionnel(email))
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
