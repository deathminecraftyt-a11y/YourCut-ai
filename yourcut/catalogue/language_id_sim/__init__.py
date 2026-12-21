"""Prototype pur « contrat identification de langue IA » (simulation)."""

from .contract import (
    LANGUES_AUTORISEES,
    POLITIQUES_AGREGAT,
    POLITIQUES_MIXTES,
    ROUTAGES_PROPOSES,
    SCRIPTS_AUTORISES,
    ContractError,
    proposer_identification_langue,
)
from .fixtures import demande_exemple

__all__ = [
    "LANGUES_AUTORISEES",
    "POLITIQUES_AGREGAT",
    "POLITIQUES_MIXTES",
    "ROUTAGES_PROPOSES",
    "SCRIPTS_AUTORISES",
    "ContractError",
    "proposer_identification_langue",
    "demande_exemple",
]
