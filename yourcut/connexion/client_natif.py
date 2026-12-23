"""Client natif réel de connexion au compte Quantum (OAuth 2.1 + PKCE).

Chaîne complète, fail-closed, stdlib uniquement :

1. ``AccueilNatif.demarrer_connexion()`` produit l'intention
   ``ouvrir_navigateur_systeme`` (PKCE S256, ``state`` usage unique,
   issuer épinglé, client pré-enregistré en config locale seulement) ;
2. le navigateur **système** s'ouvre sur la page d'auth Quantum
   unique — jamais de WebView, jamais de mot de passe dans l'app ;
3. le retour arrive sur un listener **loopback éphémère**
   ``127.0.0.1`` (RFC 8252), un seul retour accepté ;
4. échange du code au ``/token`` (HTTPS épinglé, redirections
   refusées, réponses bornées), validation stricte de la réponse
   (``token_type=Bearer``, expiration bornée, scopes accordés ⊆
   scopes demandés — un scope en plus = refus en bloc) ;
5. ``whoami`` **authentifié** (Bearer) : seule sa réponse
   ``authenticated is True`` fait passer l'accueil à ``CONNECTE``
   et seul son ``role`` serveur peut donner l'admin. Échec réseau,
   statut non-200, payload mal formé ou non authentifié = pas de
   session, tokens révoqués au mieux et effacés, flux abandonné ;
6. révocation : effacement local **immédiat**, puis ``POST /revoke``
   (refresh puis access) ; le résultat dit honnêtement si le
   serveur a confirmé.

Tokens : access token **mémoire seule** dans ``SessionNatif``
(repr expurgée, jamais journalisé, jamais en variable
d'environnement). Le **refresh token** est branché au coffre OS
(``coffre_os.py`` : Trousseau macOS, Credential Manager Windows,
Secret Service Linux) quand un coffre est fourni — par défaut dans
``connecter_via_navigateur``. Fail-closed : coffre indisponible ou
en échec = session abandonnée et tokens révoqués, **aucun repli
fichier/env**. Sans coffre fourni (tests, bibliothèque), session
mémoire seule explicite (``refresh_persiste=False``), reconnexion
à chaque lancement. Restauration au lancement
(``restaurer_session``) : grant ``refresh_token`` depuis le coffre,
rotation ré-enregistrée au coffre, puis whoami gardien — le coffre
seul ne connecte jamais. Aucun e-mail n'est livré dans le
produit ; le pré-remplissage reste une config locale sans privilège
(voir ``accueil.py``).

Le transport est injectable pour les tests (aucun réseau dans les
tests) ; le transport par défaut refuse toute URL hors de l'issuer
épinglé et toute redirection.
"""
from __future__ import annotations

import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

from .accueil import (
    CLIENT_ID_RE, ISSUER, SCOPES_AUTORISES, URL_AUTH, URL_RESOURCE,
    AccueilNatif, EtatAccueil, valider_redirect_uri,
)
from .coffre_os import ErreurCoffre, coffre_os_par_defaut
from .modele import ConnexionError, DonneeInvalide

URL_TOKEN = ISSUER + "/token"
URL_REVOKE = ISSUER + "/revoke"
URL_WHOAMI = ISSUER + "/whoami"

_TIMEOUT_DEFAUT = 10.0
_REPONSE_MAX_OCTETS = 64 * 1024
_TOKEN_RE = re.compile(r"^[^\s]{16,8192}$")
_CODE_RE = re.compile(r"^[^\s]{8,2048}$")
_VERIFIER_RE = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
_EXPIRE_MAX_SECONDES = 86_400


class ErreurServeurQuantum(ConnexionError):
    """Échec générique côté serveur/réseau (aucun détail distant
    affiché tel quel, aucun secret dans le message)."""

    code = "serveur_quantum"


def _transport_urllib(methode, url, en_tetes, corps, timeout):
    """Transport par défaut : HTTPS épinglé, aucune redirection
    suivie (un 3xx est une erreur, jamais un rebond avec token)."""
    if not url.startswith(ISSUER + "/"):
        raise ErreurServeurQuantum("URL hors issuer Quantum épinglé refusée")

    class _SansRedirection(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    ouvre = urllib.request.build_opener(
        _SansRedirection(),
        # Aucun proxy d'environnement (http_proxy/https_proxy) : le
        # Bearer et le refresh token ne partent qu'en TLS direct vers
        # l'issuer épinglé, jamais via un intermédiaire hérité.
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context()),
    )
    requete = urllib.request.Request(
        url, data=corps, method=methode, headers=dict(en_tetes))
    try:
        with ouvre.open(requete, timeout=timeout) as reponse:
            return (reponse.status, dict(reponse.headers),
                    reponse.read(_REPONSE_MAX_OCTETS + 1))
    except urllib.error.HTTPError as exc:
        # Statut non-2xx (dont 3xx refusé) : corps borné, l'appelant
        # décide ; jamais le détail distant dans un message.
        return exc.code, dict(exc.headers or {}), exc.read(
            _REPONSE_MAX_OCTETS + 1)


@dataclass
class SessionNatif:
    """Session prouvée par whoami. Access token mémoire seule,
    refresh token mémoire + coffre OS si ``refresh_persiste``,
    repr expurgée, effacement explicite ; aucune sérialisation."""

    client_id: str
    scopes: tuple
    # True seulement si le refresh token est confirmé au coffre OS.
    # False = mémoire seule, reconnexion au prochain lancement ;
    # l'UI doit le dire, jamais le masquer.
    refresh_persiste: bool = False
    # Identité du compte prouvée par whoami (e-mail normalisé
    # serveur), jamais saisie localement. Sert de garde
    # d'isolation A/B : un renouvellement qui aboutirait sur un
    # autre compte est refusé (voir renouveler), jamais absorbé
    # silencieusement sous l'ancien e-mail/rôle affichés.
    # None = whoami sans e-mail : connecté sans identité
    # vérifiable, la garde ne peut alors rien comparer.
    email_compte: str | None = field(default=None, repr=False)
    _access_token: str | None = field(default=None, repr=False)
    _refresh_token: str | None = field(default=None, repr=False)
    _expire_a: float = field(default=0.0, repr=False)
    _horloge: object = field(default=time.monotonic, repr=False)

    def __repr__(self):  # jamais de token dans un repr/log
        return (f"SessionNatif(client_id={self.client_id!r}, "
                f"scopes={self.scopes!r}, active={self.active}, "
                f"refresh_persiste={self.refresh_persiste})")

    @property
    def active(self) -> bool:
        return bool(self._access_token) and self._horloge() < self._expire_a

    def a_scope(self, scope) -> bool:
        """Fail-closed : vrai seulement si la session est active et
        le scope YourCut exact est accordé (write inclut read).
        ``quantum:full``, un scope d'un autre service, un scope
        inconnu/mal formé ou une session expirée/effacée répondent
        toujours faux — même si l'objet a été construit à la main
        avec des scopes gonflés. Scope ≠ approbation : ceci ne
        vaut jamais approbation d'une écriture (plan exact requis)."""
        if not self.active or scope not in SCOPES_AUTORISES:
            return False
        accordes = set(self.scopes) & SCOPES_AUTORISES
        if scope in accordes:
            return True
        return (scope == "quantum:yourcut:read"
                and "quantum:yourcut:write" in accordes)

    def en_tete_autorisation(self) -> str:
        if not self.active:
            raise ErreurServeurQuantum("session absente ou expirée")
        return f"Bearer {self._access_token}"

    def effacer(self) -> None:
        self._access_token = None
        self._refresh_token = None
        self._expire_a = 0.0
        self.refresh_persiste = False
        self.email_compte = None


class ClientQuantumNatif:
    """Échange PKCE, whoami gardien, coffre OS et révocation.

    ``coffre`` : objet ``CoffreOS`` (ou compatible
    ``enregistrer_refresh``/``lire_refresh``/``effacer_refresh``).
    Fourni = persistance du refresh token exigée, fail-closed :
    un échec du coffre abandonne la session, sans repli fichier/env.
    ``None`` = mémoire seule explicite (tests, bibliothèque)."""

    def __init__(self, transport=None, timeout=_TIMEOUT_DEFAUT,
                 horloge=time.monotonic, coffre=None):
        self._transport = transport or _transport_urllib
        self._timeout = float(timeout)
        self._horloge = horloge
        self._coffre = coffre

    # -- HTTP borné ----------------------------------------------------
    def _requete(self, methode, url, en_tetes, corps):
        if not url.startswith(ISSUER + "/"):
            raise ErreurServeurQuantum("URL hors issuer Quantum épinglé")
        try:
            statut, _entetes, donnees = self._transport(
                methode, url, en_tetes, corps, self._timeout)
        except ErreurServeurQuantum:
            raise
        except Exception:
            raise ErreurServeurQuantum(
                "serveur Quantum injoignable") from None
        if not isinstance(donnees, (bytes, bytearray)) \
                or len(donnees) > _REPONSE_MAX_OCTETS:
            raise ErreurServeurQuantum("réponse serveur illisible")
        return statut, bytes(donnees)

    def _post_formulaire(self, url, champs):
        corps = urllib.parse.urlencode(champs).encode("ascii")
        return self._requete("POST", url, {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
        }, corps)

    @staticmethod
    def _json_objet(donnees):
        try:
            objet = json.loads(donnees.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ErreurServeurQuantum(
                "réponse serveur illisible") from None
        if not isinstance(objet, dict):
            raise ErreurServeurQuantum("réponse serveur illisible")
        return objet

    @staticmethod
    def _valider_demandes(scopes_demandes) -> tuple:
        """Scopes demandés revalidés ici (défense en profondeur) :
        allowlist de l'accueil seulement (``quantum:yourcut:*``) —
        ``quantum:full``, un scope d'un autre service ou un scope
        inconnu est refusé même si l'appelant contourne
        ``AccueilNatif.demarrer_connexion``. Une chaîne unique
        n'est pas une liste de scopes : refusée, pas découpée.
        Doublons retirés."""
        if isinstance(scopes_demandes, (str, bytes)) \
                or scopes_demandes is None:
            raise ErreurServeurQuantum("scope demandé refusé")
        demandes = []
        for scope in tuple(scopes_demandes):
            if scope not in SCOPES_AUTORISES:
                raise ErreurServeurQuantum("scope demandé refusé")
            if scope not in demandes:
                demandes.append(scope)
        if not demandes:
            raise ErreurServeurQuantum("aucun scope demandé")
        return tuple(demandes)

    # -- échange du code (PKCE) -----------------------------------------
    def echanger_code(self, echange, code, scopes_demandes) -> SessionNatif:
        """``echange`` vient de ``AccueilNatif.recevoir_retour_oauth``
        (usage unique). Validation stricte, fail-closed."""
        if not isinstance(echange, dict) \
                or echange.get("type") != "echanger_code_pkce" \
                or echange.get("issuer") != ISSUER \
                or echange.get("code_challenge_method") != "S256" \
                or echange.get("resource") != URL_RESOURCE:
            raise ErreurServeurQuantum("échange OAuth invalide")
        verifier = echange.get("code_verifier")
        client_id = echange.get("client_id")
        redirect_uri = echange.get("redirect_uri")
        if not isinstance(verifier, str) or not _VERIFIER_RE.match(verifier) \
                or not isinstance(client_id, str) \
                or not CLIENT_ID_RE.match(client_id):
            raise ErreurServeurQuantum("échange OAuth invalide")
        try:
            valider_redirect_uri(redirect_uri)
        except DonneeInvalide:
            raise ErreurServeurQuantum(
                "échange OAuth invalide") from None
        if not isinstance(code, str) or not _CODE_RE.match(code):
            raise ErreurServeurQuantum("code d'autorisation invalide")
        demandes = self._valider_demandes(scopes_demandes)
        statut, donnees = self._post_formulaire(URL_TOKEN, {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
            "resource": URL_RESOURCE,
        })
        if statut != 200:
            raise ErreurServeurQuantum("échange du code refusé")
        return self._session_depuis_reponse_token(
            client_id, demandes, donnees)

    def _session_depuis_reponse_token(self, client_id, demandes,
                                      donnees) -> SessionNatif:
        """Validation stricte commune (code PKCE et refresh) :
        Bearer, tokens bornés, expiration bornée, scopes accordés
        ⊆ demandés sinon refus en bloc. Un rôle/e-mail dans la
        réponse /token ne vaut rien : jamais lu ici."""
        reponse = self._json_objet(donnees)
        if str(reponse.get("token_type", "")).lower() != "bearer":
            raise ErreurServeurQuantum("type de token refusé")
        access = reponse.get("access_token")
        refresh = reponse.get("refresh_token")
        if not isinstance(access, str) or not _TOKEN_RE.match(access):
            raise ErreurServeurQuantum("token d'accès invalide")
        if refresh is not None and (
                not isinstance(refresh, str)
                or not _TOKEN_RE.match(refresh)):
            raise ErreurServeurQuantum("token de renouvellement invalide")
        expire = reponse.get("expires_in")
        if isinstance(expire, bool) or not isinstance(expire, (int, float)) \
                or not (0 < expire <= _EXPIRE_MAX_SECONDES):
            raise ErreurServeurQuantum("expiration de session invalide")
        scope_brut = reponse.get("scope")
        if scope_brut is None:
            accordes = demandes  # RFC 6749 : absent = identique demandé
        elif isinstance(scope_brut, str):
            accordes = tuple(scope_brut.split())
        else:
            raise ErreurServeurQuantum("scopes accordés illisibles")
        if not accordes or not set(accordes) <= set(demandes):
            # Plus que demandé (ou rien) : refus en bloc, aucun octroi.
            raise ErreurServeurQuantum("scopes accordés hors demande")
        accordes = tuple(dict.fromkeys(accordes))  # doublons serveur retirés
        return SessionNatif(
            client_id=client_id, scopes=accordes,
            _access_token=access, _refresh_token=refresh,
            _expire_a=self._horloge() + float(expire),
            _horloge=self._horloge)

    def _echanger_refresh(self, client_id, scopes, refresh_token):
        """Grant ``refresh_token`` au /token épinglé. Le token ne
        part que dans le corps POST TLS vers l'issuer, jamais en
        URL, journal ou variable d'environnement."""
        if not isinstance(refresh_token, str) \
                or not _TOKEN_RE.match(refresh_token) \
                or not isinstance(client_id, str) \
                or not CLIENT_ID_RE.match(client_id):
            raise ErreurServeurQuantum("refresh token invalide")
        demandes = self._valider_demandes(scopes)
        statut, donnees = self._post_formulaire(URL_TOKEN, {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "scope": " ".join(demandes),
        })
        if statut != 200:
            raise ErreurServeurQuantum("renouvellement refusé")
        return self._session_depuis_reponse_token(
            client_id, demandes, donnees)

    def _persister_refresh(self, session: SessionNatif) -> None:
        """Enregistrer le refresh token au coffre OS, fail-closed.

        Sans coffre fourni : mémoire seule explicite. Coffre fourni
        mais échec, ou aucun refresh token émis alors que la
        persistance est exigée : ``ErreurCoffre``, l'appelant
        abandonne la session — aucun repli fichier/env, jamais."""
        if self._coffre is None:
            session.refresh_persiste = False
            return
        if not session._refresh_token:
            raise ErreurCoffre(
                "aucun refresh token émis : persistance impossible, "
                "session refusée plutôt que non persistante en silence")
        self._coffre.enregistrer_refresh(
            session.client_id, session.scopes, session._refresh_token)
        session.refresh_persiste = True

    # -- whoami : le gardien ----------------------------------------------
    def whoami(self, session: SessionNatif) -> dict:
        """Réponse serveur authentifiée, ou refus. Ne renvoie que
        ``authenticated``/``email``/``role`` validés en type ; le
        rôle admin ne peut venir que d'ici."""
        statut, donnees = self._requete("GET", URL_WHOAMI, {
            "Authorization": session.en_tete_autorisation(),
            "Accept": "application/json",
        }, None)
        if statut != 200:
            raise ErreurServeurQuantum("session non confirmée par le serveur")
        payload = self._json_objet(donnees)
        if payload.get("authenticated") is not True:
            raise ErreurServeurQuantum("session non confirmée par le serveur")
        propre = {"authenticated": True}
        # Champs bornés et de forme stricte : un e-mail/rôle mal
        # formé ou surdimensionné est écarté (connecté sans
        # privilège), jamais recopié tel quel dans l'état/UI.
        email = payload.get("email")
        if isinstance(email, str) and len(email) <= 254 \
                and re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                             email.strip().lower()):
            propre["email"] = email.strip().lower()
        role = payload.get("role")
        if isinstance(role, str) and re.match(r"^[a-z][a-z0-9_-]{0,31}$",
                                              role):
            propre["role"] = role
        # Contre-vérification scopes (spec serveur §4) : si whoami
        # déclare des scopes, ils doivent être une liste de scopes
        # YourCut ⊆ scopes de la session. Un whoami qui gonfle
        # (full, autre service, plus que le /token) ou qui est
        # illisible refuse la session entière, fail-closed.
        # Absent = pas d'information, les scopes /token font foi.
        if "scopes" in payload:
            declares = payload["scopes"]
            # write inclut read : un whoami qui déplie write en
            # [read, write] reste ⊆ session [write].
            effectifs = set(session.scopes) & SCOPES_AUTORISES
            if "quantum:yourcut:write" in effectifs:
                effectifs.add("quantum:yourcut:read")
            if not isinstance(declares, list) or not declares \
                    or any(not isinstance(s, str)
                           or s not in SCOPES_AUTORISES
                           for s in declares) \
                    or not set(declares) <= effectifs:
                raise ErreurServeurQuantum(
                    "session non confirmée par le serveur")
            propre["scopes"] = sorted(set(declares))
        return propre

    def terminer_connexion(self, accueil: AccueilNatif, code, state,
                           iss=None, scopes_demandes=None) -> SessionNatif:
        """Retour navigateur → échange PKCE → whoami → CONNECTE.

        Tout échec : flux abandonné, session éventuelle révoquée au
        mieux puis effacée, accueil resté NON_CONNECTE (fail-closed).
        """
        echange = accueil.recevoir_retour_oauth(state=state, iss=iss)
        session = None
        try:
            session = self.echanger_code(
                echange, code, scopes_demandes)
            payload = self.whoami(session)
            session.email_compte = payload.get("email")
            # Coffre avant CONNECTE : si le refresh token ne peut
            # pas être persisté au coffre OS, pas de session du
            # tout (révoquée ci-dessous), aucun repli fichier/env.
            self._persister_refresh(session)
            accueil.confirmer_whoami(payload)
            if accueil.etat is not EtatAccueil.CONNECTE:
                raise ErreurServeurQuantum(
                    "session non confirmée par le serveur")
        except Exception:
            if session is not None:
                self.revoquer(session)  # efface + /revoke au mieux
            accueil.abandonner_flux(
                "Connexion non confirmée par le serveur Quantum. "
                "Réessayez ou continuez sans compte.")
            raise
        return session

    # -- restauration / renouvellement depuis le coffre -------------------
    def _absorber_rotation(self, nouvelle: SessionNatif,
                           ancien_refresh: str) -> None:
        """Rotation refresh : un nouveau refresh token remplace
        l'ancien au coffre immédiatement (l'ancien peut déjà être
        invalidé serveur). Pas de rotation émise = l'ancien reste
        valable et persisté. Échec coffre = ``ErreurCoffre``."""
        if self._coffre is None:
            nouvelle.refresh_persiste = False
            return
        if nouvelle._refresh_token \
                and nouvelle._refresh_token != ancien_refresh:
            self._coffre.enregistrer_refresh(
                nouvelle.client_id, nouvelle.scopes,
                nouvelle._refresh_token)
        elif not nouvelle._refresh_token:
            nouvelle._refresh_token = ancien_refresh
        nouvelle.refresh_persiste = True

    def restaurer_session(self, accueil: AccueilNatif, client_id):
        """Au lancement : refresh token du coffre OS → grant
        ``refresh_token`` → rotation au coffre → whoami gardien →
        CONNECTE. Le coffre seul ne connecte jamais.

        ``None`` si rien n'est stocké (accueil inchangé, aucun
        appel réseau). Tout échec après lecture du coffre :
        enveloppe effacée du coffre (un refresh tourné/révoqué ne
        doit jamais être rejoué), tokens révoqués au mieux,
        accueil NON_CONNECTE, exception générique. Sans coffre
        fourni : ``ErreurCoffre``, aucun repli fichier/env."""
        if self._coffre is None:
            raise ErreurCoffre(
                "coffre du système non configuré : restauration "
                "refusée, aucun repli fichier/env")
        enveloppe = self._coffre.lire_refresh(client_id)
        if enveloppe is None:
            return None
        accueil.preparer_restauration_coffre()
        session = None
        try:
            session = self._echanger_refresh(
                enveloppe["client_id"], enveloppe["scopes"],
                enveloppe["refresh_token"])
            self._absorber_rotation(session, enveloppe["refresh_token"])
            payload = self.whoami(session)
            session.email_compte = payload.get("email")
            accueil.confirmer_whoami(payload)
            if accueil.etat is not EtatAccueil.CONNECTE:
                raise ErreurServeurQuantum(
                    "session non confirmée par le serveur")
        except Exception:
            if session is not None:
                self.revoquer(session, effacer_coffre=True)
            else:
                # Grant refusé/panne : l'enveloppe peut porter un
                # refresh révoqué ou tourné ; ne jamais le rejouer.
                try:
                    self._coffre.effacer_refresh(client_id)
                except ErreurCoffre:
                    pass
            accueil.abandonner_flux(
                "Session non restaurée. Reconnectez-vous ou "
                "continuez sans compte.")
            raise
        return session

    def renouveler(self, session: SessionNatif) -> SessionNatif:
        """Access token expiré : grant refresh (mémoire, ou coffre
        si la mémoire a été effacée), rotation au coffre, whoami
        gardien, puis remplacement atomique des tokens de
        ``session``. Échec = session effacée + coffre effacé +
        révocation au mieux : jamais un access token non prouvé."""
        ancien_refresh = session._refresh_token
        if not ancien_refresh and self._coffre is not None:
            enveloppe = self._coffre.lire_refresh(session.client_id)
            if enveloppe is not None:
                ancien_refresh = enveloppe["refresh_token"]
        if not ancien_refresh:
            session.effacer()
            raise ErreurServeurQuantum(
                "aucun refresh token : reconnexion requise")
        nouvelle = None
        try:
            nouvelle = self._echanger_refresh(
                session.client_id, session.scopes, ancien_refresh)
            self._absorber_rotation(nouvelle, ancien_refresh)
            payload = self.whoami(nouvelle)
            # Isolation A/B : le refresh doit rester sur le même
            # compte que la session prouvée. Un whoami d'un autre
            # compte (jeton échangé, enveloppe coffre remplacée,
            # bug serveur) refuse le renouvellement entier —
            # révocation + effacement par le except ci-dessous —
            # au lieu de continuer sous l'ancien e-mail/rôle.
            # Comparaison seulement si les deux e-mails serveur
            # existent ; absent d'un côté = rien de vérifiable,
            # comportement inchangé (noté dans la file de preuves).
            email_nouveau = payload.get("email")
            if session.email_compte and email_nouveau \
                    and email_nouveau != session.email_compte:
                raise ErreurServeurQuantum(
                    "compte différent au renouvellement : "
                    "reconnexion requise")
            nouvelle.email_compte = email_nouveau \
                or session.email_compte
        except Exception:
            # Ni l'ancienne ni la nouvelle session ne survivent à
            # un renouvellement refusé (refresh peut-être tourné).
            if nouvelle is not None:
                self.revoquer(nouvelle, effacer_coffre=True)
            else:
                session._refresh_token = ancien_refresh
                self.revoquer(session, effacer_coffre=True)
            session.effacer()
            raise
        session.scopes = nouvelle.scopes
        session._access_token = nouvelle._access_token
        session._refresh_token = nouvelle._refresh_token
        session._expire_a = nouvelle._expire_a
        session.refresh_persiste = nouvelle.refresh_persiste
        session.email_compte = nouvelle.email_compte
        return session

    # -- révocation serveur ------------------------------------------------
    def revoquer(self, session: SessionNatif, accueil=None,
                 effacer_coffre=None) -> dict:
        """Effacement local immédiat d'abord (mémoire + coffre OS),
        ``POST /revoke`` ensuite (refresh puis access). Ne lève
        jamais pour un échec réseau/coffre : le résultat dit
        honnêtement ``serveur_confirme`` et ``coffre_efface``.
        ``effacer_coffre`` par défaut seulement si cette session
        avait persisté son refresh (ne pas détruire l'enveloppe
        d'une autre session)."""
        tokens = [(t, indice) for t, indice in (
            (session._refresh_token, "refresh_token"),
            (session._access_token, "access_token")) if t]
        client_id = session.client_id
        if effacer_coffre is None:
            effacer_coffre = bool(session.refresh_persiste)
        session.effacer()
        coffre_efface = not effacer_coffre
        if effacer_coffre and self._coffre is not None:
            try:
                coffre_efface = bool(
                    self._coffre.effacer_refresh(client_id))
            except ErreurCoffre:
                coffre_efface = False
        elif effacer_coffre:
            coffre_efface = False
        if accueil is not None and accueil.etat is EtatAccueil.CONNECTE:
            accueil.deconnecter()
        confirme = bool(tokens)
        for token, indice in tokens:
            try:
                statut, _ = self._post_formulaire(URL_REVOKE, {
                    "token": token, "client_id": client_id,
                    "token_type_hint": indice})
                if statut != 200:  # RFC 7009 : 200 même si déjà invalide
                    confirme = False
            except ErreurServeurQuantum:
                confirme = False
        return {"local_efface": True, "coffre_efface": coffre_efface,
                "serveur_confirme": confirme}

    def revoquer_refresh_persiste(self, client_id) -> dict:
        """Déconnexion sans session en mémoire (après redémarrage) :
        lire l'enveloppe, l'effacer du coffre d'abord, puis
        ``POST /revoke``. Rien stocké = résultat honnête, aucun
        appel réseau."""
        if self._coffre is None:
            raise ErreurCoffre(
                "coffre du système non configuré : aucun repli "
                "fichier/env")
        enveloppe = self._coffre.lire_refresh(client_id)
        if enveloppe is None:
            return {"local_efface": True, "coffre_efface": True,
                    "serveur_confirme": False, "rien_a_revoquer": True}
        try:
            coffre_efface = bool(self._coffre.effacer_refresh(client_id))
        except ErreurCoffre:
            coffre_efface = False
        confirme = True
        try:
            statut, _ = self._post_formulaire(URL_REVOKE, {
                "token": enveloppe["refresh_token"],
                "client_id": client_id,
                "token_type_hint": "refresh_token"})
            confirme = statut == 200
        except ErreurServeurQuantum:
            confirme = False
        return {"local_efface": True, "coffre_efface": coffre_efface,
                "serveur_confirme": confirme}


class EcouteLoopback:
    """Listener de retour OAuth sur ``127.0.0.1`` port éphémère.

    Un seul retour valide accepté, chemin exact, page de retour
    minimale sans ressource externe ni secret affiché, en-têtes
    anti-fuite (``no-store``, ``Referrer-Policy: no-referrer``,
    CSP ``default-src 'none'``), journal serveur supprimé (le code
    transite en query : il ne doit finir dans aucun log).
    """

    CHEMIN = "/oauth/callback"
    _PAGE = ("<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\">"
             "<title>YourCut AI</title><p>Retour reçu. Vous pouvez "
             "fermer cet onglet et revenir à YourCut AI.</p></html>")

    def __init__(self):
        self.retour = None
        self.requetes = 0  # requêtes réelles reçues (parasites incluses)
        ecoute = self

        class Gestionnaire(BaseHTTPRequestHandler):
            server_version = "YourCut"
            sys_version = ""

            def setup(self):
                super().setup()
                # Anti-slowloris : une connexion locale muette ne
                # bloque jamais attendre() au-delà de son échéance.
                self.connection.settimeout(5.0)

            def _refuser(self, statut):
                self.send_response(statut)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

            def do_GET(self):  # noqa: N802 (API http.server)
                ecoute.requetes += 1
                # Host exact exigé : un site tiers (rebinding DNS ou
                # fetch vers 127.0.0.1) ne peut ni brûler le retour
                # unique ni injecter un code ; seul le navigateur
                # système redirigé vers ce port précis passe.
                port = self.server.server_address[1]
                if self.headers.get("Host") != f"127.0.0.1:{port}":
                    self._refuser(404)
                    return
                morceaux = urllib.parse.urlsplit(self.path)
                if morceaux.path != EcouteLoopback.CHEMIN:
                    self._refuser(404)
                    return
                parametres = urllib.parse.parse_qs(
                    morceaux.query, keep_blank_values=True)
                # Paramètre dupliqué = retour ambigu : refusé.
                if any(len(v) != 1 for v in parametres.values()):
                    ecoute.retour = {"error": "invalid_request"}
                else:
                    ecoute.retour = {
                        cle: parametres[cle][0]
                        for cle in ("code", "state", "iss", "error")
                        if cle in parametres}
                corps = EcouteLoopback._PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'")
                self.end_headers()
                self.wfile.write(corps)

            # Toute autre méthode : refus générique, aucun détail.
            def _methode_refusee(self):
                ecoute.requetes += 1
                self._refuser(405)

            do_POST = _methode_refusee
            do_PUT = _methode_refusee
            do_DELETE = _methode_refusee
            do_PATCH = _methode_refusee

            def log_message(self, *args):
                pass  # le code ne doit jamais être journalisé

        self._serveur = HTTPServer(("127.0.0.1", 0), Gestionnaire)
        self._serveur.timeout = 1.0

    @property
    def redirect_uri(self) -> str:
        port = self._serveur.server_address[1]
        return f"http://127.0.0.1:{port}{self.CHEMIN}"

    def attendre(self, timeout=300.0) -> dict:
        """Attend le retour (≤ 5 min par défaut, requêtes parasites
        bornées). Timeout = refus générique, jamais d'attente infinie."""
        limite = time.monotonic() + min(float(timeout), 300.0)
        # Requêtes parasites bornées (favicon, sondes locales) :
        # au-delà de 20 requêtes réelles sans retour valide, refus
        # plutôt qu'une attente indéfiniment nourrie. Les attentes
        # vides (timeout d'acceptation) ne comptent pas.
        while self.retour is None and self.requetes <= 20 \
                and time.monotonic() < limite:
            self._serveur.handle_request()
        if self.retour is not None:
            return self.retour
        raise ErreurServeurQuantum("retour de connexion expiré")

    def fermer(self) -> None:
        self._serveur.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.fermer()
        return False


def ouvrir_navigateur_systeme(intention, ouvreur=None) -> None:
    """Ouvre l'intention PKCE dans le navigateur système seulement.
    Toute URL hors page d'auth épinglée est refusée."""
    url = (intention or {}).get("url_complete", "")
    if (intention or {}).get("type") != "ouvrir_navigateur_systeme" \
            or not url.startswith(URL_AUTH + "?"):
        raise ErreurServeurQuantum("intention de connexion invalide")
    ouvrir = ouvreur or webbrowser.open
    if not ouvrir(url):
        raise ErreurServeurQuantum("navigateur système non ouvert")


def connecter_via_navigateur(accueil: AccueilNatif, client=None,
                             client_id=None, scopes=None, ouvreur=None,
                             timeout=300.0, coffre=None) -> SessionNatif:
    """Flux natif complet : loopback → navigateur système → retour
    → échange PKCE → whoami → refresh token au coffre OS. Le
    ``client_id`` : défaut officiel ``yourcut-natif``
    (pré-enregistré serveur), config locale
    ``YOURCUT_OAUTH_CLIENT_ID`` = override dev/test seulement. Sans ``client``
    ni ``coffre`` fournis, le coffre OS de la plateforme est
    branché par défaut : indisponible = session refusée, aucun
    repli fichier/env. Un ``client`` fourni garde son propre
    coffre (``coffre`` explicite le remplace)."""
    if client is None:
        client = ClientQuantumNatif(
            coffre=coffre if coffre is not None
            else coffre_os_par_defaut())
    elif coffre is not None:
        client._coffre = coffre
    with EcouteLoopback() as ecoute:
        intention = accueil.demarrer_connexion(
            client_id=client_id, redirect_uri=ecoute.redirect_uri,
            scopes=scopes)
        try:
            ouvrir_navigateur_systeme(intention, ouvreur=ouvreur)
        except ErreurServeurQuantum:
            accueil.echec_navigateur()
            raise
        retour = ecoute.attendre(timeout=timeout)
    if retour.get("error") or not retour.get("code"):
        accueil.abandonner_flux(
            "Connexion refusée ou annulée. Réessayez ou continuez "
            "sans compte.")
        raise ErreurServeurQuantum("connexion refusée ou annulée")
    return client.terminer_connexion(
        accueil, code=retour["code"], state=retour.get("state"),
        iss=retour.get("iss"), scopes_demandes=intention["scopes"])
