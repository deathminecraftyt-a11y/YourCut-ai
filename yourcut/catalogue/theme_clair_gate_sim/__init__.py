"""Garde simulée thème clair / FR / identité (voir docs/catalogue/theme-clair-gate-sim.md)."""
from .fixtures import CONTRASTES_EXACTS, instantane_valide
from .gate import (
    Controle,
    Verdict,
    contraste_hex,
    enregistrer_choix,
    relire_choix,
    valider_instantane,
)

__all__ = [
    "CONTRASTES_EXACTS",
    "Controle",
    "Verdict",
    "contraste_hex",
    "enregistrer_choix",
    "instantane_valide",
    "relire_choix",
    "valider_instantane",
]
