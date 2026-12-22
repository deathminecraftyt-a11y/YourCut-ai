"""Manifeste des clients OAuth officiels YourCut à pré-enregistrer.

Préparation seulement (2026-12-22) : **aucun de ces clients n'est
enregistré côté serveur Quantum, aucun n'est actif dans le produit**
(web ``clientId: null``, natif via config locale seulement). Ce
module fixe, de façon vérifiable par tests, ce que le dépôt serveur
``quantum-mcp`` devra enregistrer le jour venu — en toute dernière
étape, sur décision de Nlox (``yourcut.*`` dans le MCP unique en
dernier) — pour que l'activation soit un lot unique : enregistrement
serveur prouvé, puis pose des ``client_id`` dans les clients.

Règles (audit ``docs/connexion-quantum.md`` P1-3, §4-§6 ; skill
``connector_setup_verification``) :

- **Client public, aucun secret.** ``token_endpoint_auth_method``
  vaut ``"none"`` ; un secret embarqué dans un binaire/PWA distribué
  n'est pas un secret. L'authentification du client = PKCE S256
  obligatoire. Aucun champ secret n'existe dans ce manifeste, et le
  validateur refuse tout champ de ce type, même imbriqué.
- **Pas de DCR pour l'app officielle.** L'enregistrement dynamique
  libre reste pour les clients IA tiers, affichés « application non
  vérifiée » ; le nom et le logo officiels sont réservés aux clients
  pré-enregistrés ci-dessous (anti-usurpation « YourCut AI »).
- **L'utilisateur ne saisit jamais un ``client_id``.** C'est de la
  plomberie d'installation : l'agent/l'opérateur enregistre le
  client côté serveur, Nlox ne fait que le geste de consentement sur
  la page d'auth unique. Aucun formulaire « collez votre client ID ».
- **Moindre privilège par client**, jamais ``quantum:full`` :
  natif = ``quantum:yourcut:read`` par défaut, ``write`` en escalade
  incrémentale ; web = lecture des 5 services live, écriture en
  opt-in, jamais ``quantum:yourcut:*`` tant qu'il n'est pas live.
- **Redirects exacts** : natif = loopback ``127.0.0.1`` port
  éphémère, chemin exact (RFC 8252 §7.3 : seul le port varie) ;
  web = URI HTTPS exactes, liste **vide** tant que l'origine de
  déploiement de la PWA n'est pas décidée — le validateur refuse
  alors l'activation, honnêtement.

Python stdlib uniquement, aucun réseau, aucune donnée secrète.
"""
from __future__ import annotations

import copy
import re

from .accueil import CLIENT_ID_RE, ISSUER, SCOPES_DEFAUT
from .client_natif import EcouteLoopback

SCHEMA = "yourcut.connexion.clients-officiels/1"

# Statut tant que le serveur n'a rien enregistré : le passage à
# "enregistre" exige TOUTES les preuves de la checklist d'activation
# (docs/connexion-quantum/client-id-officiel.md) à True et les
# redirects web décidés, jamais un simple changement de chaîne ici.
# Le validateur refuse "enregistre" sans preuves (fail-closed), mais
# la porte peut s'ouvrir le jour venu sans changer ce code
# (répétition prouvée par tests, plan d'activation §4).
STATUT_A_ENREGISTRER = "a_enregistrer_cote_serveur"
STATUT_ENREGISTRE = "enregistre"

# Ensemble exact des preuves serveur exigées : une clé supprimée ou
# ajoutée invalide le manifeste (pas d'ouverture par omission).
PREUVES_REQUISES = frozenset({
    "client_enregistre", "scopes_yourcut_live", "whoami_authentifie",
    "redirect_invalide_refuse", "dcr_usurpateur_libelle_non_verifie",
    "rotation_refresh_prouvee", "revocation_prouvee",
})

# Noms réservés : affichés sur l'écran de consentement uniquement
# pour les clients pré-enregistrés ; tout client DCR portant un nom
# approchant doit être libellé « application non vérifiée ».
NOMS_RESERVES = ("YourCut AI", "YourCut AI by Quantum", "YourCut")

_SERVICES_WEB = ("chat", "wiki", "search", "hub", "releases")

MANIFESTE = {
    "schema": SCHEMA,
    "issuer": ISSUER,
    "statut": STATUT_A_ENREGISTRER,
    "noms_reserves": list(NOMS_RESERVES),
    "dcr_tiers": {
        "autorise": True,
        "libelle_consentement": "application non vérifiée",
        "noms_reserves_interdits": True,
    },
    "clients": [
        {
            # Déjà l'identifiant utilisé par les tests natifs ; il ne
            # devient officiel que par l'enregistrement serveur.
            "client_id_propose": "yourcut-natif",
            "client_name": "YourCut AI",
            "type": "natif_bureau",
            "public": True,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "pkce": {"required": True, "methods": ["S256"]},
            "redirect": {
                "type": "loopback",
                "host": "127.0.0.1",
                "port": "ephemere",
                "path": EcouteLoopback.CHEMIN,
            },
            "scopes_autorises": [
                "quantum:yourcut:read", "quantum:yourcut:write",
            ],
            "scopes_defaut": list(SCOPES_DEFAUT),
            "refresh_token": {
                "stockage": "coffre_os",
                "rotation": True,
                "reutilisation": "revoquer_famille_et_alerter",
            },
        },
        {
            "client_id_propose": "yourcut-web",
            "client_name": "YourCut AI",
            "type": "web_pwa",
            "public": True,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "pkce": {"required": True, "methods": ["S256"]},
            "redirect": {
                "type": "https_exact",
                # Vide à dessein : l'origine de déploiement de la PWA
                # n'est pas décidée. Aucune URI devinée, aucun
                # wildcard ; activation refusée tant que c'est vide.
                "uris": [],
            },
            "scopes_autorises": [
                f"quantum:{service}:{acces}"
                for service in _SERVICES_WEB
                for acces in ("read", "write")
            ],
            "scopes_defaut": [
                f"quantum:{service}:read" for service in _SERVICES_WEB
            ],
            "refresh_token": {
                "stockage": "memoire_seule",
                "rotation": True,
                "reutilisation": "revoquer_famille_et_alerter",
            },
        },
    ],
    # Preuves exigées côté serveur avant toute activation client.
    # Toutes à False aujourd'hui : scopes yourcut non live et
    # /whoami absent (audit 2026-12-22), client non enregistré.
    "preuves_serveur": {
        "client_enregistre": False,
        "scopes_yourcut_live": False,
        "whoami_authentifie": False,
        "redirect_invalide_refuse": False,
        "dcr_usurpateur_libelle_non_verifie": False,
        "rotation_refresh_prouvee": False,
        "revocation_prouvee": False,
    },
}

_CLES_SECRETES = frozenset({
    "client_secret", "secret", "password", "mot_de_passe",
    "private_key", "api_key", "access_token", "refresh_token_value",
    "code_verifier",
})
_GRANTS_AUTORISES = frozenset({"authorization_code", "refresh_token"})
_SCOPE_RE = re.compile(r"^quantum:[a-z]+:(read|write)$")
_URI_HTTPS_RE = re.compile(
    r"^https://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:/[^\\s#*]*)?$")


class ManifesteInvalide(ValueError):
    """Manifeste refusé (fail-closed) : message générique, sans valeur."""


def _refuser_secret(obj, chemin="manifeste"):
    if isinstance(obj, dict):
        for cle, valeur in obj.items():
            if str(cle).lower() in _CLES_SECRETES:
                raise ManifesteInvalide(
                    f"champ secret interdit dans le manifeste : {chemin}")
            _refuser_secret(valeur, f"{chemin}.{cle}")
    elif isinstance(obj, (list, tuple)):
        for i, valeur in enumerate(obj):
            _refuser_secret(valeur, f"{chemin}[{i}]")


def valider_manifeste(manifeste=None) -> dict:
    """Valide la forme du manifeste ; ne prouve rien côté serveur.

    Refuse : tout champ secret, issuer repointé, client confidentiel,
    PKCE absent ou ``plain``, grant implicite/mot de passe, scope
    ``quantum:full`` ou hors forme, redirect wildcard/fragment,
    ``client_id`` mal formé ou en double, défaut hors autorisés.
    """
    m = MANIFESTE if manifeste is None else manifeste
    if not isinstance(m, dict):
        raise ManifesteInvalide("manifeste : objet requis")
    _refuser_secret(m)
    if m.get("schema") != SCHEMA:
        raise ManifesteInvalide("manifeste : schéma inconnu")
    if m.get("issuer") != ISSUER:
        raise ManifesteInvalide("manifeste : issuer non épinglé")
    if m.get("statut") not in (STATUT_A_ENREGISTRER, STATUT_ENREGISTRE):
        raise ManifesteInvalide(
            "manifeste : statut non prouvé, activation interdite ici")
    preuves = m.get("preuves_serveur")
    if not isinstance(preuves, dict) \
            or set(preuves) != PREUVES_REQUISES \
            or any(not isinstance(v, bool) for v in preuves.values()):
        raise ManifesteInvalide(
            "manifeste : preuves_serveur exactes (7 booléens) requises")
    if m["statut"] == STATUT_ENREGISTRE and not all(preuves.values()):
        raise ManifesteInvalide(
            "manifeste : statut enregistre sans toutes les preuves")
    clients = m.get("clients")
    if not isinstance(clients, list) or not clients:
        raise ManifesteInvalide("manifeste : clients requis")
    vus = set()
    for client in clients:
        if not isinstance(client, dict):
            raise ManifesteInvalide("client : objet requis")
        cid = client.get("client_id_propose")
        if not isinstance(cid, str) or not CLIENT_ID_RE.match(cid):
            raise ManifesteInvalide("client : client_id_propose invalide")
        if cid in vus:
            raise ManifesteInvalide("client : client_id_propose en double")
        vus.add(cid)
        if client.get("client_name") not in NOMS_RESERVES:
            raise ManifesteInvalide("client : nom officiel requis")
        if client.get("public") is not True \
                or client.get("token_endpoint_auth_method") != "none":
            raise ManifesteInvalide(
                "client : public sans secret exigé (PKCE seul)")
        grants = client.get("grant_types")
        if not isinstance(grants, list) or not grants \
                or not set(grants) <= _GRANTS_AUTORISES \
                or "authorization_code" not in grants:
            raise ManifesteInvalide("client : grant_types refusés")
        if client.get("response_types") != ["code"]:
            raise ManifesteInvalide("client : response_type code seul")
        pkce = client.get("pkce") or {}
        if pkce.get("required") is not True \
                or pkce.get("methods") != ["S256"]:
            raise ManifesteInvalide("client : PKCE S256 obligatoire")
        autorises = client.get("scopes_autorises")
        defaut = client.get("scopes_defaut")
        if not isinstance(autorises, list) or not autorises \
                or any(not isinstance(s, str) or not _SCOPE_RE.match(s)
                       for s in autorises):
            raise ManifesteInvalide(
                "client : scopes hors forme (jamais quantum:full)")
        if not isinstance(defaut, list) or not defaut \
                or not set(defaut) <= set(autorises) \
                or any(not s.endswith(":read") for s in defaut):
            raise ManifesteInvalide(
                "client : scopes par défaut = lecture, sous-ensemble")
        redirect = client.get("redirect") or {}
        if redirect.get("type") == "loopback":
            if redirect.get("host") != "127.0.0.1" \
                    or redirect.get("port") != "ephemere" \
                    or redirect.get("path") != EcouteLoopback.CHEMIN:
                raise ManifesteInvalide(
                    "client : loopback 127.0.0.1, chemin exact requis")
        elif redirect.get("type") == "https_exact":
            uris = redirect.get("uris")
            if not isinstance(uris, list) or any(
                    not isinstance(u, str) or not _URI_HTTPS_RE.match(u)
                    for u in uris):
                raise ManifesteInvalide(
                    "client : redirect HTTPS exact, sans wildcard")
        else:
            raise ManifesteInvalide("client : type de redirect refusé")
    return copy.deepcopy(m)


def raisons_non_activation(manifeste=None) -> list:
    """Pourquoi l'activation est refusée aujourd'hui (liste honnête).

    Vide = toutes les preuves serveur sont vraies **et** chaque
    client a ses redirects ; ce module ne peut pas les produire.
    """
    m = valider_manifeste(manifeste)
    raisons = []
    if m["statut"] == STATUT_A_ENREGISTRER:
        raisons.append("clients non enregistrés côté serveur Quantum")
    for preuve, faite in sorted(m.get("preuves_serveur", {}).items()):
        if faite is not True:
            raisons.append(f"preuve serveur manquante : {preuve}")
    for client in m["clients"]:
        redirect = client["redirect"]
        if redirect["type"] == "https_exact" and not redirect["uris"]:
            raisons.append(
                f"{client['client_id_propose']} : origine de "
                "déploiement web non décidée (redirect vide)")
    return raisons


def pret_a_activer(manifeste=None) -> bool:
    return not raisons_non_activation(manifeste)
