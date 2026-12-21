"""Prototype garde accessibilité interface simulée (non câblé, logique pure).

Voir ``docs/catalogue/accessibilite-gate-sim.md``. Valide un modèle UI
déclaratif (focus clavier, labels, cibles tactiles, contraste AA,
reduced-motion) sans GUI ni lecteur d'écran réel ; aucun code produit
n'importe ce package.
"""
from .fixtures import broken_screen, quantum_editor_screen
from .gate import (
    Animation, Finding, GateReport, Screen, UIElement, contrast_ratio,
    evaluate,
)

__all__ = [
    "Animation", "Finding", "GateReport", "Screen", "UIElement",
    "broken_screen", "contrast_ratio", "evaluate", "quantum_editor_screen",
]
