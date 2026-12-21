"""Prototype contrat filigrane opt-in (non câblé, aucun rendu réel).

Voir ``docs/catalogue/watermark-sim.md``. Logique pure : aucun
filigrane par défaut ni imposé (licence YourCut), opt-in utilisateur
explicite, position/opacité bornées, aperçu obligatoire lié à
l'empreinte du payload figé, refus fail-closed. Aucun code produit
n'importe ce package ; MCP en dernier, selon la règle Nlox.
"""
from .contract import (
    ANCHORS, SCHEMA, WatermarkSim, compute_box, payload_hash,
    validate_request,
)

__all__ = [
    "ANCHORS", "SCHEMA", "WatermarkSim", "compute_box", "payload_hash",
    "validate_request",
]
