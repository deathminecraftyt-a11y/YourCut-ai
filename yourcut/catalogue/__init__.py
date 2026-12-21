"""Catalogue YourCut : prototypes de logique pure et simulations.

Aucun module de ce paquet n'est importe par le produit (yourcut.core,
yourcut.mcp, yourcut.web, yourcut.cli) et aucun module runtime
n'importe le produit : ce sont des contrats/validateurs autonomes, a
brancher un par un apres revue. Seule exception, en test uniquement :
ed25519_core_sim/tests compare le prototype a
yourcut.engines.voice.consent. Ne pas ajouter d'imports avides ici
(380 sous-paquets). Voir README.md (preuves et etiquette prototypes).
"""

__all__: list[str] = []
