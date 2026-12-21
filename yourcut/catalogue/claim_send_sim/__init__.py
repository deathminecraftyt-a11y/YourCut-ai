"""Prototype claim_send enchaîné à l'approbation, simulé (non câblé).

Voir ``docs/catalogue/claim-send-sim.md``. Prolonge la chaîne
d'approbation simulée de ``prepared`` à ``sent`` : réévaluation au
claim, preuve fraîche consommée, échec avant départ -> ``prepared``,
``send_uncertain`` sans renvoi. Aucun mint, aucun envoi réel : le
sender est injecté et la preuve vient de l'extérieur.
"""
from .claim import (
    ClaimRefusal, ClaimSendSim, SendNotDeparted, SendRequest, SendResult,
    SendTicket, SendUncertain,
)

__all__ = ["ClaimRefusal", "ClaimSendSim", "SendNotDeparted",
           "SendRequest", "SendResult", "SendTicket", "SendUncertain"]
