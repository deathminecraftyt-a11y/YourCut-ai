"""Prototype contrat callback publish (simulation, non câblé).

Voir ``docs/catalogue/publish-callback-sim.md``. Aucun mint/signature,
aucun import par le code produit ; vérificateur injecté.
"""
from .callback import (
    CONTRACT, SCOPE, CallbackRegistry, PublishBinding, PublishCallbackSim,
    PublishCallResult, check_publish_compatibility, simulate_publish_call,
)

__all__ = [
    "CONTRACT", "SCOPE", "CallbackRegistry", "PublishBinding",
    "PublishCallbackSim", "PublishCallResult",
    "check_publish_compatibility", "simulate_publish_call",
]
