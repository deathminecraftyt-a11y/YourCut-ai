"""Prototype contrat QC clignotements IA (non câblé, logique pure).

Voir ``docs/catalogue/flash-qc-sim.md``. QC déclaratif à partir
d'échantillons mesurés par l'hôte : aucun pixel analysé, aucune
conformité médicale/réglementaire, proposition de revue seulement.
"""
from .fixtures import (
    calm_request, claimed_safe_but_flashing_request, flashing_request,
    rat, red_flash_request,
)
from .qc import FlashQcRefusal, evaluate_flash_qc

__all__ = [
    "FlashQcRefusal", "calm_request", "claimed_safe_but_flashing_request",
    "evaluate_flash_qc", "flashing_request", "rat", "red_flash_request",
]
