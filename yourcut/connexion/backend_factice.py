"""Faux backend Quantum en mémoire : aucun réseau, aucun secret réel.

Simule le contrat attendu du futur backend (appairage par code, octrois,
révocation) de façon déterministe pour les tests et la maquette
d'interface. Le code d'appairage factice est dérivé d'un compteur : il ne
doit jamais servir en production (le vrai backend devra générer un code
aléatoire côté serveur et ne renvoyer aucun jeton à ce modèle).
"""
from __future__ import annotations

import hashlib

from .modele import Appairage, Compte, ConnexionError, RegistreServices


class BackendIndisponible(ConnexionError):
    code = "backend_indisponible"


class BackendFactice:
    """Backend simulé. `panne=True` fait échouer chaque appel, pour prouver
    le comportement fail-closed du service."""

    def __init__(self, registre=None, compte=None, panne=False,
                 octrois_supplementaires=None):
        self.registre = registre or RegistreServices()
        self.compte = compte or Compte("compte-demo", "Compte démo")
        self.panne = panne
        # Pour tester le refus fail-closed : simule un backend qui renvoie
        # plus que demandé (service ou scope non demandé).
        self.octrois_supplementaires = octrois_supplementaires or {}
        self._compteur = 0
        self._appairages = {}   # id -> Appairage (côté "serveur")
        self.revocations_recues = []  # journal observable par les tests

    def _verifier_disponible(self):
        if self.panne:
            raise BackendIndisponible("backend factice en panne simulée")

    def demarrer_appairage(self, demandes, maintenant):
        """Crée un appairage et renvoie (appairage_local, code_a_afficher).

        Le code en clair n'est renvoyé qu'une fois, pour affichage à
        l'utilisateur ; le modèle local n'en garde que l'empreinte."""
        self._verifier_disponible()
        demandes = self.registre.valider_demande(demandes)
        self._compteur += 1
        appairage_id = f"appairage-{self._compteur:04d}"
        code = hashlib.sha256(
            f"factice-{self._compteur}".encode()).hexdigest()[:8].upper()
        serveur = Appairage.creer(appairage_id, code, demandes, maintenant)
        self._appairages[appairage_id] = serveur
        local = Appairage.creer(appairage_id, code, demandes, maintenant)
        return local, code

    def confirmer_appairage(self, appairage_id, code_clair, maintenant):
        """Vérifie le code côté serveur ; renvoie (compte, octrois).

        Le code est à usage unique : l'appairage serveur est consommé dès
        la première confirmation réussie."""
        self._verifier_disponible()
        serveur = self._appairages.get(appairage_id)
        if serveur is None:
            raise BackendIndisponible("appairage inconnu côté backend")
        serveur.verifier_code(code_clair, maintenant)  # lève si refusé
        del self._appairages[appairage_id]
        octrois = {sid: set(scopes)
                   for sid, scopes in serveur.demandes.items()}
        for sid, scopes in self.octrois_supplementaires.items():
            octrois.setdefault(sid, set()).update(scopes)
        return self.compte, octrois

    def revoquer(self, service_ids):
        self._verifier_disponible()
        self.revocations_recues.extend(sorted(service_ids))
        return True
