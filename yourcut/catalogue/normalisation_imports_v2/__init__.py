"""Prototype v2 : application sûre du plan de normalisation (dry-run).

Manifeste hash, refus si l'arbre a changé, rollback planifié/simulé et
preuve d'importabilité sur arbre virtuel, par-dessus le plan AST v1
(``normalisation_imports``). Aucune écriture dans le catalogue.
"""
