"""Service de connexion Quantum + projection pour l'interface.

Le service orchestre modèle et backend. Règles fail-closed :
- backend injoignable pendant l'appairage/la confirmation -> on reste
  déconnecté, aucun accès accordé ;
- backend injoignable pendant une révocation -> la révocation locale
  s'applique quand même (accès nié) et reste marquée « en attente » ;
- `a_scope` ne répond vrai que si tout est prouvé (voir modele.py).

`vue_interface` produit le modèle d'affichage de l'écran « Connexion
Quantum » (compte, services de l'écosystème, appairage, scopes,
révocation) sans dépendance à un framework d'UI.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .backend_factice import BackendFactice, BackendIndisponible
from .modele import (
    MAX_TENTATIVES_CODE, ConnexionError, EtatConnexion, RegistreServices,
    StatutConnexion, StatutService,
)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


class ServiceConnexion:
    def __init__(self, backend=None, registre=None, horloge=None):
        self.registre = registre or RegistreServices()
        self.backend = backend or BackendFactice(registre=self.registre)
        self.horloge = horloge or _maintenant
        self.etat = EtatConnexion(registre=self.registre)

    # -- appairage --
    def demarrer_appairage(self, demandes) -> str:
        """Démarre l'appairage, renvoie le code à afficher à l'utilisateur.

        Lève ConnexionError sans changer d'état si la demande est invalide
        ou si le backend est injoignable."""
        demandes = self.registre.valider_demande(demandes)
        appairage, code = self.backend.demarrer_appairage(
            demandes, self.horloge())
        self.etat.demarrer_appairage(appairage)
        return code

    def confirmer_appairage(self, code_clair) -> None:
        if self.etat.appairage is None:
            raise ConnexionError("aucun appairage en cours")
        maintenant = self.horloge()
        # Vérification locale d'abord (expiration, tentatives, empreinte) :
        # un code faux ne part même pas vers le backend.
        self.etat.appairage.verifier_code(code_clair, maintenant)
        compte, octrois = self.backend.confirmer_appairage(
            self.etat.appairage.id, code_clair, maintenant)
        # Lève si le backend renvoie plus que demandé : on reste en
        # appairage, aucun accès accordé.
        self.etat.confirmer_appairage(compte, octrois, maintenant)

    def annuler_appairage(self) -> None:
        self.etat.annuler_appairage()

    # -- révocation / déconnexion --
    def revoquer_service(self, service_id) -> bool:
        """Révoque un service. Renvoie True si le backend a confirmé,
        False si la révocation locale reste en attente de confirmation.
        Dans les deux cas l'accès local est nié immédiatement."""
        confirme = self._revoquer_backend([service_id])
        self.etat.revoquer_service(service_id, self.horloge(), confirme)
        return confirme

    def revoquer_tout(self) -> bool:
        confirme = self._revoquer_backend(sorted(self.etat.octrois))
        self.etat.revoquer_tout(self.horloge(), confirme)
        return confirme

    def _revoquer_backend(self, service_ids) -> bool:
        if not service_ids:
            return True
        try:
            return bool(self.backend.revoquer(service_ids))
        except BackendIndisponible:
            return False

    def deconnecter(self) -> None:
        # Best-effort côté backend, immédiat et total côté local.
        self._revoquer_backend(sorted(self.etat.octrois))
        self.etat.deconnecter()

    # -- consultation --
    def a_scope(self, service_id, scope) -> bool:
        return self.etat.a_scope(service_id, scope, self.horloge())

    def vue_interface(self) -> dict:
        return vue_interface(self.etat, self.horloge())


def vue_interface(etat: EtatConnexion, maintenant: datetime) -> dict:
    """Modèle d'affichage de l'écran de connexion (dict sérialisable).

    Les actions proposées découlent de l'état effectif : jamais d'action
    « révoquer » sans octroi actif, jamais d'action « connecter » quand
    déjà connecté, etc."""
    statut = etat.statut_effectif(maintenant)
    services = []
    for service in etat.registre.tous():
        octroi = etat.octrois.get(service.id)
        statut_service = (octroi.statut(maintenant) if octroi
                          else StatutService.NON_CONNECTE)
        if statut is not StatutConnexion.CONNECTE \
                and statut_service is StatutService.CONNECTE:
            statut_service = StatutService.NON_CONNECTE
        actions = []
        if statut_service is StatutService.CONNECTE:
            actions.append("revoquer")
        services.append({
            "id": service.id,
            "nom": service.nom,
            "statut": statut_service.value,
            "scopes_autorises": sorted(service.scopes_autorises),
            "scopes_accordes": (sorted(octroi.scopes)
                                if octroi and statut_service
                                is StatutService.CONNECTE else []),
            "revocation_en_attente": service.id in etat.revocations_en_attente,
            "actions": actions,
        })
    actions_globales = []
    if statut in (StatutConnexion.DECONNECTE, StatutConnexion.REVOQUE,
                  StatutConnexion.EXPIRE):
        actions_globales.append("demarrer_appairage")
    if statut is StatutConnexion.APPAIRAGE_EN_COURS:
        actions_globales += ["confirmer_appairage", "annuler_appairage"]
    if statut is StatutConnexion.CONNECTE:
        actions_globales += ["revoquer_tout", "deconnecter"]
    return {
        "schema": "yourcut.connexion.vue/1",
        "statut": statut.value,
        "compte": ({"id": etat.compte.id,
                    "nom_affiche": etat.compte.nom_affiche}
                   if etat.compte and statut is StatutConnexion.CONNECTE
                   else None),
        "session_expire_le": (etat.session_expire_le.isoformat()
                              if etat.session_expire_le
                              and statut is StatutConnexion.CONNECTE
                              else None),
        "appairage": ({
            "id": etat.appairage.id,
            "expire_le": etat.appairage.expire_le.isoformat(),
            "tentatives_restantes": max(
                0, MAX_TENTATIVES_CODE - etat.appairage.tentatives),
            "services_demandes": sorted(etat.appairage.demandes),
        } if etat.appairage
            and statut is StatutConnexion.APPAIRAGE_EN_COURS else None),
        "services": services,
        "actions": actions_globales,
    }
