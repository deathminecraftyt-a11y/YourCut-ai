"""Prototype pur « contrat révocation + appairage QR » — YourCut / Quantum.

Simulation mémoire du contrat SERVEUR attendu (un seul MCP, un seul
compte Quantum, une seule page d'auth), en attendant la révocation
serveur réelle et le pont d'approbation appareil, absents aujourd'hui.
Voir ``docs/catalogue/connexion-revocation-sim.md``.

Nature et limites, non négociables :

- **Logique pure, aucun réseau, aucune E/S** : horloge et entropie sont
  injectées par l'appelant ; ce module ne lit ni l'heure système, ni un
  fichier, ni un coffre, et n'importe aucun code produit.
- **Aucun mot de passe d'app** : l'authentification reste celle du
  compte Quantum unique (page d'auth unique). Toute charge utile
  cliente contenant un champ mot de passe / secret / rôle est refusée.
- **Rôle admin = réponse serveur seulement** : le rôle vit dans le
  registre serveur simulé (provisionné hors API cliente) et n'est lu
  qu'à chaque décision ; un client ne peut ni le déclarer ni
  l'élever. La rétrogradation serveur prend effet immédiatement.
- **Code d'appairage ``XXXX-XXXX``** : expiration courte (300 s par
  défaut, plafond 600 s), usage unique, un seul code actif par compte
  (un nouveau code remplace l'ancien), seul son hash SHA-256 est
  conservé côté serveur simulé. Le QR encode ce code (scan = saisie) :
  photographier le QR vaut donc possession du code pendant sa courte
  fenêtre — d'où expiration courte, usage unique et verrouillage
  après échecs répétés. Aucun jeton ni mot de passe dans le QR.
- **Révocation immédiate** : révoquer un appareil bloque ses jetons et
  scopes à la même seconde (aucun cache d'autorisation), interdit le
  ré-appairage du même ``device_id`` et ne ressuscite jamais un ancien
  jeton. Le propriétaire révoque ses appareils ; seul un compte dont
  le rôle SERVEUR est ``admin`` révoque ceux d'un autre compte.
- **Refus fail-closed** : code rejoué / expiré / remplacé / inconnu,
  appareil inconnu ou révoqué, jeton inconnu ou expiré, scope non
  accordé, charge utile hors liste blanche. Les codes d'erreur sont
  stables et internes : la couche transport réelle devra les
  génériciser vers un tiers non authentifié (anti-énumération).
"""

from __future__ import annotations

import hashlib
import hmac
import math
import re
from dataclasses import dataclass, field
from typing import Callable, Iterable, Mapping, Optional
from urllib.parse import parse_qsl, urlsplit

# --- Constantes du contrat -------------------------------------------------

ORIGINE_QR = "https://quantum-mcp-nlox.vercel.app"
CHEMIN_QR = "/pair"
VERSION_QR = "1"

# Alphabet sans caractères ambigus (ni 0/O, ni 1/I) : 32 symboles,
# 8 positions => 40 bits, tenable seulement avec expiration courte,
# usage unique et verrouillage anti-force-brute ci-dessous.
ALPHABET_CODE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_FORMAT_CODE = re.compile(r"^[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}$")
_FORMAT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")

TTL_CODE_DEFAUT_S = 300
TTL_CODE_MIN_S = 30
TTL_CODE_MAX_S = 600  # aligné sur les 10 min du patch serveur préparé
TTL_JETON_DEFAUT_S = 30 * 24 * 3600
TTL_JETON_MAX_S = 90 * 24 * 3600

MAX_ECHECS_CODE = 10       # codes inconnus consécutifs avant verrouillage
VERROUILLAGE_S = 60        # durée du verrouillage des claims

SCOPE_LECTURE = "quantum:yourcut:read"
SCOPE_ECRITURE = "quantum:yourcut:write"  # inclut la lecture
SCOPES_AUTORISES = frozenset({SCOPE_LECTURE, SCOPE_ECRITURE})

ROLE_MEMBRE = "member"
ROLE_ADMIN = "admin"
ROLES_SERVEUR = frozenset({ROLE_MEMBRE, ROLE_ADMIN})

# Champs qu'un client ne doit jamais envoyer : pas de mot de passe
# d'app, pas de rôle déclaré, pas de secret. Refusés même si l'action
# les ignore, pour que le contrat reste sans ambiguïté.
_CHAMPS_INTERDITS = frozenset({
    "password", "mot_de_passe", "passwd", "secret", "client_secret",
    "role", "roles", "admin", "is_admin", "isAdmin",
})


class RefusConnexion(Exception):
    """Refus fail-closed à code stable, sans secret dans le message."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --- Résultats (secrets hors repr) ------------------------------------------

@dataclass(frozen=True)
class OffreAppairage:
    account_id: str
    scopes: tuple
    role_serveur: str
    expire_a: float
    code: str = field(repr=False)          # XXXX-XXXX, à afficher/scanner
    qr_payload: str = field(repr=False)    # contient le code, rien d'autre


@dataclass(frozen=True)
class AppairageReussi:
    account_id: str
    device_id: str
    scopes: tuple
    role_serveur: str
    jeton_expire_a: float
    jeton_appareil: str = field(repr=False)  # rendu une fois, hash seul gardé


@dataclass(frozen=True)
class ResultatRevocation:
    account_id: str
    device_id: str
    deja_revoque: bool
    epoch_revocation: int


@dataclass(frozen=True)
class Autorisation:
    account_id: str
    device_id: str
    scope: str
    role_serveur: str


# --- Enregistrements serveur simulés (hashes seuls) -------------------------

@dataclass
class _CodeAppairage:
    code_hash: str
    account_id: str
    scopes: tuple
    expire_a: float
    etat: str = "actif"  # actif | consomme | expire | remplace


@dataclass
class _Appareil:
    device_id: str
    account_id: str
    label: str
    etat: str = "actif"  # actif | revoque


@dataclass
class _Jeton:
    jeton_hash: str
    account_id: str
    device_id: str
    scopes: tuple
    expire_a: float


def _hash(valeur: str) -> str:
    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()


def _valider_id(valeur: object, code_erreur: str) -> str:
    if not isinstance(valeur, str) or not _FORMAT_ID.match(valeur):
        raise RefusConnexion(code_erreur)
    return valeur


def _valider_label(valeur: object) -> str:
    if valeur is None:
        return ""
    if not isinstance(valeur, str) or len(valeur) > 64:
        raise RefusConnexion("label_invalide")
    # Anti-spoofing d'écran : ni contrôle, ni override bidi.
    if any(ord(c) < 0x20 or ord(c) == 0x7F or 0x202A <= ord(c) <= 0x202E
           or 0x2066 <= ord(c) <= 0x2069 for c in valeur):
        raise RefusConnexion("label_invalide")
    return valeur.strip()


def _normaliser_scopes(scopes: object) -> tuple:
    if isinstance(scopes, (str, bytes)) or not isinstance(scopes, Iterable):
        raise RefusConnexion("scopes_invalides")
    demandes = set()
    for scope in scopes:
        if scope not in SCOPES_AUTORISES:
            # quantum:full et tout autre service sont refusés ici :
            # l'appairage YourCut ne demande que ses deux scopes.
            raise RefusConnexion("scope_non_autorise")
        demandes.add(scope)
    if not demandes:
        raise RefusConnexion("scopes_invalides")
    if SCOPE_ECRITURE in demandes:
        demandes.add(SCOPE_LECTURE)
    return tuple(sorted(demandes))


def normaliser_code(saisie: object) -> str:
    """Forme canonique ``XXXX-XXXX`` ; saisie tolérante, alphabet strict."""
    if not isinstance(saisie, str):
        raise RefusConnexion("code_malforme")
    compact = re.sub(r"[\s-]", "", saisie.strip().upper())
    if len(compact) != 8 or any(c not in ALPHABET_CODE for c in compact):
        raise RefusConnexion("code_malforme")
    code = compact[:4] + "-" + compact[4:]
    assert _FORMAT_CODE.match(code)
    return code


def extraire_code_qr(payload: object) -> str:
    """Code d'un QR strict : origine unique, chemin unique, params exacts."""
    if not isinstance(payload, str) or len(payload) > 256:
        raise RefusConnexion("qr_invalide")
    try:
        parties = urlsplit(payload)
    except ValueError:
        raise RefusConnexion("qr_invalide") from None
    if (f"{parties.scheme}://{parties.netloc}" != ORIGINE_QR
            or parties.path != CHEMIN_QR or parties.fragment):
        raise RefusConnexion("qr_invalide")
    params = parse_qsl(parties.query, keep_blank_values=True)
    if sorted(k for k, _ in params) != ["code", "v"]:
        raise RefusConnexion("qr_invalide")
    valeurs = dict(params)
    if valeurs["v"] != VERSION_QR:
        raise RefusConnexion("qr_invalide")
    return normaliser_code(valeurs["code"])


class SimulateurConnexion:
    """Serveur Quantum simulé : comptes, codes, appareils, jetons.

    ``horloge`` : callable -> secondes epoch (injectée, obligatoire).
    ``entropie`` : callable(n_octets) -> bytes (injectée, obligatoire
    en test ; en production ce serait le CSPRNG du serveur réel).
    """

    def __init__(self, *, horloge: Callable[[], float],
                 entropie: Callable[[int], bytes]) -> None:
        if not callable(horloge) or not callable(entropie):
            raise ValueError("horloge et entropie injectées requises")
        self._horloge = horloge
        self._entropie = entropie
        self._roles: dict = {}          # account_id -> rôle (serveur seul)
        self._codes: dict = {}          # code_hash -> _CodeAppairage
        self._appareils: dict = {}      # device_id -> _Appareil
        self._jetons: dict = {}         # jeton_hash -> _Jeton
        self._epoch: dict = {}          # account_id -> compteur révocation
        self._echecs_consecutifs = 0
        self._claims_verrouilles_jusqua = 0.0
        self._audit: list = []          # (instant, événement, ids) sans secret

    # -- interne ------------------------------------------------------------

    def _maintenant(self) -> float:
        instant = self._horloge()
        if isinstance(instant, bool) or not isinstance(instant, (int, float)) \
                or not math.isfinite(instant):
            raise ValueError("horloge injectée invalide")
        return float(instant)

    def _octets(self, n: int) -> bytes:
        octets = self._entropie(n)
        if not isinstance(octets, (bytes, bytearray)) or len(octets) != n:
            raise ValueError("entropie injectée invalide")
        return bytes(octets)

    def _journaliser(self, evenement: str, account_id: str = "",
                     device_id: str = "") -> None:
        self._audit.append((self._maintenant(), evenement, account_id, device_id))

    def journal_audit(self) -> tuple:
        """Événements sans code ni jeton (ids et types seulement)."""
        return tuple(self._audit)

    def _role_serveur(self, account_id: str) -> str:
        role = self._roles.get(account_id)
        if role is None:
            raise RefusConnexion("compte_inconnu")
        return role

    # -- provisionnement serveur (hors API cliente) --------------------------

    def provisionner_compte_serveur(self, account_id: str, role: str) -> None:
        """Écrit le rôle dans le registre serveur. Jamais via un client."""
        _valider_id(account_id, "compte_invalide")
        if role not in ROLES_SERVEUR:
            raise ValueError("rôle serveur inconnu")
        self._roles[account_id] = role
        self._epoch.setdefault(account_id, 0)

    def qui_suis_je(self, account_id: str) -> dict:
        """Réponse serveur : le rôle vient du registre, de nulle part ailleurs."""
        _valider_id(account_id, "compte_invalide")
        return {"account_id": account_id,
                "role": self._role_serveur(account_id),
                "epoch_revocation": self._epoch[account_id]}

    # -- appairage ------------------------------------------------------------

    def demarrer_appairage(self, account_id: str, scopes: Iterable[str],
                           ttl_s: float = TTL_CODE_DEFAUT_S) -> OffreAppairage:
        """Émet un code XXXX-XXXX pour le compte authentifié (session Quantum).

        Un nouveau code remplace tout code encore actif du compte :
        un seul QR valide à la fois.
        """
        _valider_id(account_id, "compte_invalide")
        role = self._role_serveur(account_id)
        scopes_norm = _normaliser_scopes(scopes)
        if isinstance(ttl_s, bool) or not isinstance(ttl_s, (int, float)) \
                or not math.isfinite(ttl_s) \
                or not (TTL_CODE_MIN_S <= ttl_s <= TTL_CODE_MAX_S):
            raise RefusConnexion("ttl_code_invalide")
        maintenant = self._maintenant()
        for ancien in self._codes.values():
            if ancien.account_id == account_id and ancien.etat == "actif":
                ancien.etat = "remplace"
        for _ in range(100):  # collision de hash : régénérer, borné
            octets = self._octets(8)
            brut = "".join(ALPHABET_CODE[b & 31] for b in octets)
            code = brut[:4] + "-" + brut[4:]
            if _hash(code) not in self._codes:
                break
        else:
            raise ValueError("entropie dégénérée : collisions répétées")
        expire_a = maintenant + float(ttl_s)
        self._codes[_hash(code)] = _CodeAppairage(
            code_hash=_hash(code), account_id=account_id,
            scopes=scopes_norm, expire_a=expire_a)
        self._journaliser("appairage_demarre", account_id)
        return OffreAppairage(
            account_id=account_id, scopes=scopes_norm, role_serveur=role,
            expire_a=expire_a, code=code,
            qr_payload=f"{ORIGINE_QR}{CHEMIN_QR}?v={VERSION_QR}&code={code}")

    def reclamer_appairage(self, code_ou_qr: str, device_id: str,
                           label: Optional[str] = None,
                           ttl_jeton_s: float = TTL_JETON_DEFAUT_S
                           ) -> AppairageReussi:
        """Échange le code (saisi ou scanné) contre un jeton d'appareil.

        Refus : verrouillage anti-force-brute, code malformé / inconnu /
        rejoué / expiré / remplacé, appareil malformé / déjà appairé /
        révoqué (pas de résurrection du même device_id).
        """
        _valider_id(device_id, "appareil_invalide")
        label_norm = _valider_label(label)
        if isinstance(ttl_jeton_s, bool) \
                or not isinstance(ttl_jeton_s, (int, float)) \
                or not math.isfinite(ttl_jeton_s) \
                or not (0 < ttl_jeton_s <= TTL_JETON_MAX_S):
            raise RefusConnexion("ttl_jeton_invalide")
        maintenant = self._maintenant()
        if maintenant < self._claims_verrouilles_jusqua:
            # Le code correct n'est pas brûlé par le verrouillage.
            raise RefusConnexion("appairage_verrouille")
        if isinstance(code_ou_qr, str) and "://" in code_ou_qr:
            code = extraire_code_qr(code_ou_qr)
        else:
            code = normaliser_code(code_ou_qr)
        enregistrement = self._codes.get(_hash(code))
        if enregistrement is None or not hmac.compare_digest(
                enregistrement.code_hash, _hash(code)):
            self._echecs_consecutifs += 1
            if self._echecs_consecutifs >= MAX_ECHECS_CODE:
                self._claims_verrouilles_jusqua = maintenant + VERROUILLAGE_S
                self._echecs_consecutifs = 0
            self._journaliser("appairage_refuse_code_inconnu", "", device_id)
            raise RefusConnexion("code_inconnu")
        if enregistrement.etat == "consomme":
            raise RefusConnexion("code_rejoue")
        if enregistrement.etat == "remplace":
            raise RefusConnexion("code_remplace")
        if enregistrement.etat == "expire" or maintenant >= enregistrement.expire_a:
            # Matérialiser l'expiration : un retour d'horloge ne ressuscite pas.
            enregistrement.etat = "expire"
            raise RefusConnexion("code_expire")
        appareil = self._appareils.get(device_id)
        if appareil is not None and appareil.etat == "revoque":
            raise RefusConnexion("appareil_revoque")
        if appareil is not None:
            raise RefusConnexion("appareil_deja_appaire")
        # Succès : brûler le code AVANT d'émettre le jeton (usage unique
        # même si l'émission échouait ensuite).
        enregistrement.etat = "consomme"
        self._echecs_consecutifs = 0
        jeton = "qyc_dev_" + self._octets(32).hex()
        expire_a = maintenant + float(ttl_jeton_s)
        self._appareils[device_id] = _Appareil(
            device_id=device_id, account_id=enregistrement.account_id,
            label=label_norm)
        self._jetons[_hash(jeton)] = _Jeton(
            jeton_hash=_hash(jeton), account_id=enregistrement.account_id,
            device_id=device_id, scopes=enregistrement.scopes,
            expire_a=expire_a)
        self._journaliser("appairage_reussi", enregistrement.account_id, device_id)
        return AppairageReussi(
            account_id=enregistrement.account_id, device_id=device_id,
            scopes=enregistrement.scopes,
            role_serveur=self._role_serveur(enregistrement.account_id),
            jeton_expire_a=expire_a, jeton_appareil=jeton)

    # -- autorisation (relue à chaque appel, aucun cache) ---------------------

    def autoriser(self, jeton_appareil: str, scope: str) -> Autorisation:
        """Vérifie jeton + appareil + scope à l'instant présent.

        Une révocation intervenue depuis l'émission bloque ici, à la
        même seconde : l'état de l'appareil est relu, jamais mis en cache.
        """
        if scope not in SCOPES_AUTORISES:
            raise RefusConnexion("scope_non_autorise")
        if not isinstance(jeton_appareil, str) or not jeton_appareil:
            raise RefusConnexion("jeton_inconnu")
        jeton = self._jetons.get(_hash(jeton_appareil))
        if jeton is None or not hmac.compare_digest(
                jeton.jeton_hash, _hash(jeton_appareil)):
            raise RefusConnexion("jeton_inconnu")
        appareil = self._appareils.get(jeton.device_id)
        if appareil is None:
            raise RefusConnexion("appareil_inconnu")
        if appareil.etat == "revoque":
            raise RefusConnexion("appareil_revoque")
        if self._maintenant() >= jeton.expire_a:
            raise RefusConnexion("jeton_expire")
        if scope not in jeton.scopes:
            raise RefusConnexion("scope_non_accorde")
        return Autorisation(
            account_id=jeton.account_id, device_id=jeton.device_id,
            scope=scope, role_serveur=self._role_serveur(jeton.account_id))

    # -- révocation -------------------------------------------------------------

    def revoquer_appareil(self, acteur_account_id: str, account_id: str,
                          device_id: str) -> ResultatRevocation:
        """Révoque un appareil : jetons et scopes bloqués immédiatement.

        Propriétaire, ou acteur dont le rôle SERVEUR est admin. Un
        membre visant un autre compte reçoit ``interdit`` que
        l'appareil existe ou non (pas d'énumération). Idempotent :
        re-révoquer confirme sans ressusciter ni re-compter l'epoch.
        """
        _valider_id(acteur_account_id, "compte_invalide")
        _valider_id(account_id, "compte_invalide")
        _valider_id(device_id, "appareil_invalide")
        role_acteur = self._role_serveur(acteur_account_id)
        if acteur_account_id != account_id and role_acteur != ROLE_ADMIN:
            raise RefusConnexion("interdit")
        self._role_serveur(account_id)
        appareil = self._appareils.get(device_id)
        if appareil is None or appareil.account_id != account_id:
            raise RefusConnexion("appareil_inconnu")
        deja = appareil.etat == "revoque"
        if not deja:
            appareil.etat = "revoque"
            self._epoch[account_id] += 1
            self._journaliser("appareil_revoque", account_id, device_id)
        return ResultatRevocation(
            account_id=account_id, device_id=device_id, deja_revoque=deja,
            epoch_revocation=self._epoch[account_id])

    # -- surface cliente stricte (charges utiles) -------------------------------

    _ACTIONS = {
        "qui_suis_je": ({"account_id"},),
        "demarrer_appairage": ({"account_id", "scopes", "ttl_s"},),
        "reclamer_appairage": ({"code", "device_id", "label"},),
        "revoquer_appareil": ({"acteur_account_id", "account_id", "device_id"},),
        "autoriser": ({"jeton_appareil", "scope"},),
    }

    def traiter_demande(self, action: str, charge: Mapping) -> object:
        """Point d'entrée client simulé : liste blanche stricte par action.

        Tout champ mot de passe / secret / rôle, tout champ inconnu et
        toute action inconnue (dont un hypothétique provisionnement de
        rôle) sont refusés. Le rôle admin ne peut donc venir que de la
        réponse serveur.
        """
        if action not in self._ACTIONS:
            raise RefusConnexion("action_inconnue")
        if not isinstance(charge, Mapping):
            raise RefusConnexion("charge_invalide")
        champs = set(charge.keys())
        if champs & _CHAMPS_INTERDITS:
            raise RefusConnexion("champ_interdit")
        (autorises,) = self._ACTIONS[action]
        if not champs <= autorises:
            raise RefusConnexion("champ_inconnu")
        if action == "qui_suis_je":
            return self.qui_suis_je(charge.get("account_id"))
        if action == "demarrer_appairage":
            return self.demarrer_appairage(
                charge.get("account_id"), charge.get("scopes"),
                charge.get("ttl_s", TTL_CODE_DEFAUT_S))
        if action == "reclamer_appairage":
            return self.reclamer_appairage(
                charge.get("code"), charge.get("device_id"),
                charge.get("label"))
        if action == "revoquer_appareil":
            return self.revoquer_appareil(
                charge.get("acteur_account_id"), charge.get("account_id"),
                charge.get("device_id"))
        return self.autoriser(charge.get("jeton_appareil"), charge.get("scope"))
