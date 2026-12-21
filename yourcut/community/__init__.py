"""Alias de compatibilité — implémentation canonique : yourcut.communaute.

Doublon ``community/`` vs ``communaute/`` tranché le 2026-12-21 :
une seule implémentation, dans ``yourcut/communaute/``
(``ajouts.py`` + ``magasin.py``). Ce paquet ne contient aucun code
propre ; il ré-exporte les mêmes objets sous les anciens noms pour
les importateurs existants (CLI ``yourcut.cli community``, web),
le temps que ces zones migrent vers ``yourcut.communaute``.
L'identifiant de schéma ``yourcut.community/1`` reste inchangé.
"""
from yourcut.communaute.ajouts import (LICENCES, MENTION, SCHEMA, TYPES,
                                       AjoutInvalide, apercu, empreinte,
                                       valider)
from yourcut.communaute.magasin import Catalogue, Refus

__all__ = ["LICENCES", "MENTION", "SCHEMA", "TYPES", "AjoutInvalide",
           "Catalogue", "Refus", "apercu", "empreinte", "valider"]
