"""Modèle d'état de la connexion Quantum (prototype local, fail-closed).

Aucun secret n'est stocké ici : ni mot de passe, ni jeton, ni code
d'appairage en clair (seule son empreinte SHA-256 est conservée, le temps
de l'appairage). Toute valeur inconnue, expirée, révoquée ou mal formée
est refusée : en cas de doute, l'accès est nié.

Python stdlib uniquement, aucun réseau.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

SCHEMA = "yourcut.connexion/1"

# Durées par défaut du prototype (à confirmer côté serveur réel).
DUREE_CODE_APPAIRAGE = timedelta(minutes=10)
DUREE_SESSION = timedelta(days=30)
MAX_TENTATIVES_CODE = 3

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
# Clés interdites dans toute sérialisation : un secret ne doit jamais
# transiter par ce modèle.
_CLES_INTERDITES = frozenset(
    {"token", "jeton", "secret", "password", "mot_de_passe", "code", "api_key"}
)


class ConnexionError(Exception):
    """Refus explicite (fail-closed). `code` est stable et testable."""

    code = "connexion_refusee"


class TransitionInterdite(ConnexionError):
    code = "transition_interdite"


class DonneeInvalide(ConnexionError):
    code = "donnee_invalide"


class AppairageRefuse(ConnexionError):
    code = "appairage_refuse"


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _exiger_datetime_aware(valeur, nom: str) -> datetime:
    if not isinstance(valeur, datetime) or valeur.tzinfo is None:
        raise DonneeInvalide(f"{nom}: datetime avec fuseau horaire requis")
    return valeur.astimezone(timezone.utc)


def _exiger_id(valeur, nom: str) -> str:
    if not isinstance(valeur, str) or not _ID_RE.match(valeur):
        raise DonneeInvalide(f"{nom}: identifiant invalide")
    return valeur


def _exiger_texte(valeur, nom: str, max_len: int = 80) -> str:
    if not isinstance(valeur, str) or not valeur.strip():
        raise DonneeInvalide(f"{nom}: texte non vide requis")
    if len(valeur) > max_len or any(ord(c) < 32 for c in valeur):
        raise DonneeInvalide(f"{nom}: texte invalide")
    return valeur.strip()


class StatutConnexion(Enum):
    DECONNECTE = "deconnecte"
    APPAIRAGE_EN_COURS = "appairage_en_cours"
    CONNECTE = "connecte"
    REVOQUE = "revoque"
    EXPIRE = "expire"


class StatutService(Enum):
    NON_CONNECTE = "non_connecte"
    CONNECTE = "connecte"
    REVOQUE = "revoque"
    EXPIRE = "expire"


# --- Registre de l'écosystème -------------------------------------------------
# Chaque service déclare les scopes qu'il peut recevoir. Demander un scope
# hors de cette liste refuse toute l'opération (pas d'octroi partiel).


@dataclass(frozen=True)
class ServiceEcosysteme:
    id: str
    nom: str
    scopes_autorises: frozenset

    def __post_init__(self):
        _exiger_id(self.id, "service.id")
        _exiger_texte(self.nom, "service.nom")
        if not self.scopes_autorises:
            raise DonneeInvalide("service: au moins un scope autorisé requis")
        for scope in self.scopes_autorises:
            _exiger_id(scope.replace(":", "-"), "service.scope")


SERVICES_DEFAUT = (
    ServiceEcosysteme(
        "quantum-ai", "Quantum AI",
        frozenset({"profil:lire", "conversations:lire", "conversations:ecrire"}),
    ),
    ServiceEcosysteme(
        "wiki-ai", "Wiki-AI",
        frozenset({"profil:lire", "articles:lire", "articles:publier"}),
    ),
    ServiceEcosysteme(
        "quantum-search", "Quantum Search",
        frozenset({"profil:lire", "sync:lire", "sync:ecrire"}),
    ),
    ServiceEcosysteme(
        "yourcut", "YourCut AI",
        frozenset({"profil:lire", "projets:lire", "projets:ecrire",
                   "rendu:lancer", "publication:publier"}),
    ),
    ServiceEcosysteme(
        "quantum-mcp", "Quantum MCP",
        frozenset({"profil:lire", "outils:executer"}),
    ),
)


class RegistreServices:
    """Registre fermé : un service inconnu est toujours refusé."""

    def __init__(self, services=SERVICES_DEFAUT):
        self._par_id = {}
        for service in services:
            if service.id in self._par_id:
                raise DonneeInvalide(f"service en double: {service.id}")
            self._par_id[service.id] = service
        if not self._par_id:
            raise DonneeInvalide("registre de services vide")

    def obtenir(self, service_id: str) -> ServiceEcosysteme:
        service = self._par_id.get(service_id)
        if service is None:
            raise DonneeInvalide(f"service inconnu: {service_id!r}")
        return service

    def contient(self, service_id) -> bool:
        return isinstance(service_id, str) and service_id in self._par_id

    def tous(self) -> tuple:
        return tuple(self._par_id[k] for k in sorted(self._par_id))

    def valider_demande(self, demandes: dict) -> dict:
        """Valide {service_id: scopes}. Tout ou rien : une seule demande
        invalide (service inconnu, scope non autorisé, scope vide) refuse
        l'ensemble, sans octroi partiel."""
        if not isinstance(demandes, dict) or not demandes:
            raise DonneeInvalide("demande de scopes vide")
        validees = {}
        for service_id, scopes in demandes.items():
            service = self.obtenir(service_id)
            if isinstance(scopes, str) or not scopes:
                raise DonneeInvalide(f"{service_id}: scopes vides")
            scopes = frozenset(scopes)
            inconnus = scopes - service.scopes_autorises
            if inconnus:
                raise DonneeInvalide(
                    f"{service_id}: scopes non autorisés {sorted(inconnus)}")
            validees[service_id] = scopes
        return validees


# --- Compte, octrois, appairage ----------------------------------------------


@dataclass(frozen=True)
class Compte:
    id: str
    nom_affiche: str

    def __post_init__(self):
        _exiger_id(self.id, "compte.id")
        _exiger_texte(self.nom_affiche, "compte.nom_affiche")


@dataclass
class OctroiService:
    """Autorisation accordée à un service, avec ses scopes et sa révocation."""

    service_id: str
    scopes: frozenset
    accorde_le: datetime
    expire_le: datetime
    revoque_le: datetime | None = None

    def statut(self, maintenant: datetime) -> StatutService:
        if self.revoque_le is not None:
            return StatutService.REVOQUE
        if maintenant >= self.expire_le:
            return StatutService.EXPIRE
        return StatutService.CONNECTE

    def autorise(self, scope: str, maintenant: datetime) -> bool:
        return (self.statut(maintenant) is StatutService.CONNECTE
                and scope in self.scopes)

    def revoquer(self, maintenant: datetime) -> None:
        # Idempotent : la première révocation fait foi.
        if self.revoque_le is None:
            self.revoque_le = maintenant


@dataclass
class Appairage:
    """Appairage d'appareil en cours. Le code n'existe qu'en empreinte."""

    id: str
    empreinte_code: str
    demandes: dict  # {service_id: frozenset(scopes)} validées
    cree_le: datetime
    expire_le: datetime
    tentatives: int = 0

    @classmethod
    def creer(cls, appairage_id, code_clair, demandes, maintenant,
              duree=DUREE_CODE_APPAIRAGE):
        if not isinstance(code_clair, str) or len(code_clair) < 6:
            raise DonneeInvalide("code d'appairage trop court")
        return cls(
            id=_exiger_id(appairage_id, "appairage.id"),
            empreinte_code=hashlib.sha256(code_clair.encode()).hexdigest(),
            demandes=dict(demandes),
            cree_le=maintenant,
            expire_le=maintenant + duree,
        )

    def verifier_code(self, code_clair, maintenant: datetime) -> None:
        """Lève AppairageRefuse si expiré, verrouillé ou code faux.

        Chaque échec consomme une tentative ; au-delà du maximum,
        l'appairage est verrouillé même pour le bon code."""
        if maintenant >= self.expire_le:
            raise AppairageRefuse("code d'appairage expiré")
        if self.tentatives >= MAX_TENTATIVES_CODE:
            raise AppairageRefuse("appairage verrouillé (trop de tentatives)")
        empreinte = hashlib.sha256(
            str(code_clair).encode()).hexdigest()
        if not hmac.compare_digest(empreinte, self.empreinte_code):
            self.tentatives += 1
            raise AppairageRefuse("code d'appairage incorrect")


# --- État global ---------------------------------------------------------------


@dataclass
class EtatConnexion:
    registre: RegistreServices = field(default_factory=RegistreServices)
    statut: StatutConnexion = StatutConnexion.DECONNECTE
    compte: Compte | None = None
    octrois: dict = field(default_factory=dict)  # service_id -> OctroiService
    appairage: Appairage | None = None
    session_expire_le: datetime | None = None
    # Révocations appliquées localement mais pas encore confirmées par le
    # backend : l'accès reste nié localement (fail-closed).
    revocations_en_attente: set = field(default_factory=set)

    # -- transitions --
    def demarrer_appairage(self, appairage: Appairage) -> None:
        if self.statut not in (StatutConnexion.DECONNECTE,
                               StatutConnexion.REVOQUE,
                               StatutConnexion.EXPIRE):
            raise TransitionInterdite(
                f"appairage impossible depuis l'état {self.statut.value}")
        # Revalide les demandes contre le registre fermé.
        appairage.demandes = self.registre.valider_demande(appairage.demandes)
        self.appairage = appairage
        self.statut = StatutConnexion.APPAIRAGE_EN_COURS

    def confirmer_appairage(self, compte: Compte, octrois: dict,
                            maintenant: datetime,
                            duree_session=DUREE_SESSION) -> None:
        """Active la connexion. Les octrois renvoyés par le backend doivent
        être un sous-ensemble exact de la demande : tout service ou scope
        non demandé refuse la confirmation entière (fail-closed)."""
        if self.statut is not StatutConnexion.APPAIRAGE_EN_COURS \
                or self.appairage is None:
            raise TransitionInterdite("aucun appairage en cours à confirmer")
        if not isinstance(compte, Compte):
            raise DonneeInvalide("compte invalide")
        if not isinstance(octrois, dict) or not octrois:
            raise DonneeInvalide("octrois vides")
        demandes = self.appairage.demandes
        for service_id, scopes in octrois.items():
            if service_id not in demandes:
                raise DonneeInvalide(
                    f"service non demandé renvoyé par le backend: {service_id}")
            scopes = frozenset(scopes)
            if not scopes or not scopes <= demandes[service_id]:
                raise DonneeInvalide(
                    f"scopes non demandés pour {service_id}: {sorted(scopes)}")
        expire_le = maintenant + duree_session
        self.compte = compte
        self.octrois = {
            service_id: OctroiService(
                service_id=service_id, scopes=frozenset(scopes),
                accorde_le=maintenant, expire_le=expire_le)
            for service_id, scopes in octrois.items()
        }
        self.session_expire_le = expire_le
        self.appairage = None
        self.revocations_en_attente = set()
        self.statut = StatutConnexion.CONNECTE

    def annuler_appairage(self) -> None:
        if self.statut is not StatutConnexion.APPAIRAGE_EN_COURS:
            raise TransitionInterdite("aucun appairage à annuler")
        self.appairage = None
        self.statut = StatutConnexion.DECONNECTE

    def deconnecter(self) -> None:
        """Déconnexion locale immédiate : tout accès est nié, même si le
        backend est injoignable."""
        self.compte = None
        self.octrois = {}
        self.appairage = None
        self.session_expire_le = None
        self.revocations_en_attente = set()
        self.statut = StatutConnexion.DECONNECTE

    def revoquer_service(self, service_id: str, maintenant: datetime,
                         confirme_backend: bool) -> None:
        self.registre.obtenir(service_id)  # service inconnu -> refus
        octroi = self.octrois.get(service_id)
        if octroi is None:
            raise DonneeInvalide(f"aucun octroi pour {service_id}")
        octroi.revoquer(maintenant)
        if confirme_backend:
            self.revocations_en_attente.discard(service_id)
        else:
            self.revocations_en_attente.add(service_id)

    def revoquer_tout(self, maintenant: datetime,
                      confirme_backend: bool) -> None:
        for service_id, octroi in self.octrois.items():
            octroi.revoquer(maintenant)
            if confirme_backend:
                self.revocations_en_attente.discard(service_id)
            else:
                self.revocations_en_attente.add(service_id)
        if self.statut is StatutConnexion.CONNECTE:
            self.statut = StatutConnexion.REVOQUE

    # -- consultation (fail-closed) --
    def statut_effectif(self, maintenant: datetime) -> StatutConnexion:
        if self.statut is StatutConnexion.CONNECTE and (
                self.session_expire_le is None
                or maintenant >= self.session_expire_le):
            return StatutConnexion.EXPIRE
        if self.statut is StatutConnexion.APPAIRAGE_EN_COURS and (
                self.appairage is None
                or maintenant >= self.appairage.expire_le):
            return StatutConnexion.EXPIRE
        return self.statut

    def a_scope(self, service_id, scope, maintenant=None) -> bool:
        """Vrai uniquement si tout est prouvé : connecté, session valide,
        service connu, octroi actif non révoqué, scope accordé."""
        maintenant = maintenant or _maintenant()
        try:
            _exiger_datetime_aware(maintenant, "maintenant")
        except DonneeInvalide:
            return False
        if self.statut_effectif(maintenant) is not StatutConnexion.CONNECTE:
            return False
        if not self.registre.contient(service_id):
            return False
        octroi = self.octrois.get(service_id)
        return bool(octroi and octroi.autorise(scope, maintenant))

    # -- sérialisation stricte, sans secret --
    def vers_dict(self) -> dict:
        return {
            "schema": SCHEMA,
            "statut": self.statut.value,
            "compte": ({"id": self.compte.id,
                        "nom_affiche": self.compte.nom_affiche}
                       if self.compte else None),
            "session_expire_le": (self.session_expire_le.isoformat()
                                  if self.session_expire_le else None),
            "octrois": {
                sid: {
                    "scopes": sorted(o.scopes),
                    "accorde_le": o.accorde_le.isoformat(),
                    "expire_le": o.expire_le.isoformat(),
                    "revoque_le": (o.revoque_le.isoformat()
                                   if o.revoque_le else None),
                }
                for sid, o in sorted(self.octrois.items())
            },
            "revocations_en_attente": sorted(self.revocations_en_attente),
            # L'appairage en cours n'est jamais persisté : un redémarrage
            # pendant l'appairage repart déconnecté (fail-closed).
        }

    @classmethod
    def depuis_dict(cls, donnees, registre=None) -> "EtatConnexion":
        registre = registre or RegistreServices()
        if not isinstance(donnees, dict):
            raise DonneeInvalide("état: objet requis")
        interdites = _CLES_INTERDITES & {str(k).lower() for k in donnees}
        if interdites:
            raise DonneeInvalide(
                f"clés secrètes interdites dans l'état: {sorted(interdites)}")
        attendues = {"schema", "statut", "compte", "session_expire_le",
                     "octrois", "revocations_en_attente"}
        if set(donnees) != attendues:
            raise DonneeInvalide(
                f"état: champs inattendus {sorted(set(donnees) ^ attendues)}")
        if donnees["schema"] != SCHEMA:
            raise DonneeInvalide(f"schéma inconnu: {donnees['schema']!r}")
        try:
            statut = StatutConnexion(donnees["statut"])
        except ValueError:
            raise DonneeInvalide(
                f"statut inconnu: {donnees['statut']!r}") from None
        if statut is StatutConnexion.APPAIRAGE_EN_COURS:
            # Jamais restauré : repart déconnecté.
            return cls(registre=registre)
        compte = None
        if donnees["compte"] is not None:
            brut = donnees["compte"]
            if not isinstance(brut, dict) or set(brut) != {"id", "nom_affiche"}:
                raise DonneeInvalide("compte: champs invalides")
            compte = Compte(brut["id"], brut["nom_affiche"])
        if statut is StatutConnexion.CONNECTE and compte is None:
            raise DonneeInvalide("état connecté sans compte")
        octrois = {}
        if not isinstance(donnees["octrois"], dict):
            raise DonneeInvalide("octrois: objet requis")
        for service_id, brut in donnees["octrois"].items():
            service = registre.obtenir(service_id)
            if not isinstance(brut, dict) or set(brut) != {
                    "scopes", "accorde_le", "expire_le", "revoque_le"}:
                raise DonneeInvalide(f"{service_id}: octroi invalide")
            scopes = frozenset(brut["scopes"])
            if not scopes or not scopes <= service.scopes_autorises:
                raise DonneeInvalide(f"{service_id}: scopes invalides")
            octrois[service_id] = OctroiService(
                service_id=service_id, scopes=scopes,
                accorde_le=_parse_datetime(brut["accorde_le"]),
                expire_le=_parse_datetime(brut["expire_le"]),
                revoque_le=(_parse_datetime(brut["revoque_le"])
                            if brut["revoque_le"] else None),
            )
        en_attente = donnees["revocations_en_attente"]
        if not isinstance(en_attente, list) or not all(
                registre.contient(s) for s in en_attente):
            raise DonneeInvalide("revocations_en_attente invalide")
        return cls(
            registre=registre, statut=statut, compte=compte, octrois=octrois,
            session_expire_le=(_parse_datetime(donnees["session_expire_le"])
                               if donnees["session_expire_le"] else None),
            revocations_en_attente=set(en_attente),
        )


def _parse_datetime(valeur) -> datetime:
    if not isinstance(valeur, str):
        raise DonneeInvalide("datetime: texte ISO requis")
    try:
        parsed = datetime.fromisoformat(valeur)
    except ValueError:
        raise DonneeInvalide(f"datetime illisible: {valeur!r}") from None
    return _exiger_datetime_aware(parsed, "datetime")
