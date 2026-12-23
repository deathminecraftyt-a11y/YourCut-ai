"""Façade serveur de la communauté YourCut — PRÉPARÉE, FERMÉE.

Branchement préparé (lot L21, design agent-27 cycle 2) sans rien
publier de public : cette façade est le contrat que le MCP Quantum
unique exposera le jour où Nlox tranche les décisions restantes
(D6 : hébergement sur le backend du compte Quantum, lecture
publique sans compte, format unique ``yourcut.community/1``).
Tant que ce n'est pas fait, ``active=False`` (défaut) refuse
**toute** opération, lecture comprise, avec le refus typé
``service_non_active`` : aucun branchement accidentel, aucun outil
MCP ajouté ici, aucun déploiement.

Quand l'intégrateur l'activera explicitement (``active=True``,
après accord de Nlox), les règles déjà décidées s'appliquent :

- publication directe publique après approbation du hash exact
  (``plan_preview`` → ``publish``), contenu déclaratif validé par
  le même ``valider()`` que le local, jamais de code ;
- ``auteur.compte_id`` forcé depuis la session Quantum
  (``whoami_serveur`` authentifié), jamais la valeur du client —
  le forçage a lieu dès ``plan_preview`` pour que le hash approuvé
  soit celui du contenu réellement publié ;
- signalement par tout compte connecté, révocation par l'auteur,
  suppression admin serveur seulement (rôle ``admin`` confirmé par
  le serveur, raison obligatoire, tombstone définitif) ;
- installer/activer/désinstaller restent locaux (CLI existante) :
  cette façade ne les expose pas.

Le stockage reste le magasin fichiers local (``Catalogue``) : le
backend public (tables ajouts/tombstones/signalements/journal)
remplacera ce magasin derrière la même façade, sans changer le
contrat d'outils ``yourcut.community_*`` du README.
"""
from __future__ import annotations

import copy

from .ajouts import apercu
from .magasin import Catalogue, Refus

_REFUS_FERME = (
    "Service communautaire public non activé : décisions Nlox "
    "restantes (hébergement backend compte Quantum, lecture "
    "publique sans compte, format unique) — rien n'est publié "
    "ni lu publiquement avant son accord")


def _compte_session(whoami_serveur) -> str:
    """compte_id de la session authentifiée, sinon refus typé."""
    if not isinstance(whoami_serveur, dict) \
            or whoami_serveur.get("authenticated") is not True:
        raise Refus("compte_requis",
                    "Compte Quantum connecté requis (session serveur)")
    compte_id = (whoami_serveur.get("compte_id")
                 or whoami_serveur.get("sub")
                 or whoami_serveur.get("id"))
    if not isinstance(compte_id, str) or not compte_id.strip():
        raise Refus("compte_requis",
                    "Session serveur sans compte_id : refusée")
    return compte_id


class ServiceCommunaute:
    """Contrat serveur ``yourcut.community_*``, fermé par défaut."""

    def __init__(self, root, active: bool = False):
        self._catalogue = Catalogue(root)
        self.active = active is True

    def _exiger_actif(self):
        if not self.active:
            raise Refus("service_non_active", _REFUS_FERME)

    # -- lecture (publique seulement si le service est activé) -------
    def list(self, type_=None, recherche=None):
        self._exiger_actif()
        return self._catalogue.parcourir(type_=type_,
                                         recherche=recherche)

    def get(self, ident, version=None):
        self._exiger_actif()
        return self._catalogue.obtenir(ident, version)

    def journal(self):
        self._exiger_actif()
        return self._catalogue.journal()

    # -- publication ---------------------------------------------------
    def _forcer_auteur(self, item, whoami_serveur):
        compte_id = _compte_session(whoami_serveur)
        force = copy.deepcopy(item) if isinstance(item, dict) else item
        if isinstance(force, dict):
            auteur = force.get("auteur")
            if not isinstance(auteur, dict):
                auteur = {}
                force["auteur"] = auteur
            auteur["compte_id"] = compte_id
        return force

    def plan_preview(self, item, whoami_serveur):
        """Contenu exact validé (auteur forcé session) + hash."""
        self._exiger_actif()
        return apercu(self._forcer_auteur(item, whoami_serveur))

    def publish(self, item, plan_hash, whoami_serveur):
        self._exiger_actif()
        return self._catalogue.publier(
            self._forcer_auteur(item, whoami_serveur), plan_hash)

    # -- modération après publication ----------------------------------
    def report(self, ident, raison, whoami_serveur):
        self._exiger_actif()
        return self._catalogue.signaler(
            ident, raison, _compte_session(whoami_serveur))

    def revoke(self, ident, whoami_serveur):
        self._exiger_actif()
        return self._catalogue.revoquer(
            ident, _compte_session(whoami_serveur))

    def delete_admin(self, ident, raison, whoami_serveur):
        self._exiger_actif()
        return self._catalogue.supprimer_admin(
            ident, whoami_serveur, raison=raison)
