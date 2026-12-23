"""Espace communautaire YourCut — paquet canonique unique.

Deux formats déclaratifs, jamais de code, publication directe
publique et modération après coup (voir README.md de ce dossier) :

- **packs** (``pack.py``/``registre.py``, schéma
  ``yourcut-community-pack/1``) : effets visuels/audio, presets,
  templates, transitions, LUTs — paramètres en liste blanche par
  type, registre publier/chercher/installer/signaler/modérer,
  CLI ``python3 -m yourcut.communaute``, exemples et page web.
- **ajouts** (``ajouts.py``/``magasin.py``, schéma
  ``yourcut.community/1`` conservé tel quel) : effets, transitions,
  modèles, presets et **fonctionnalités** composées d'outils typés
  ``yourcut.*`` ; approbation par hash exact (``apercu``),
  révocation auteur, suppression admin serveur, journal chaîné.

``yourcut.community`` n'est plus qu'un alias de compatibilité qui
ré-exporte ces objets (CLI/web l'importent encore) : aucune
implémentation n'y vit. Doublon tranché le 2026-12-21.
"""
from .ajouts import LICENCES as LICENCES_AJOUT
from .ajouts import MENTION
from .ajouts import SCHEMA as SCHEMA_AJOUT
from .ajouts import TYPES as TYPES_AJOUT
from .ajouts import AjoutInvalide, apercu, empreinte
from .ajouts import valider as valider_ajout
from .magasin import Catalogue, Refus
from .pack import KINDS_FR, SCHEMA, PackError, pack_hash, validate_pack
from .registre import Registry, RegistryError
from .service import ServiceCommunaute

__all__ = [
    # packs
    "KINDS_FR", "SCHEMA", "PackError", "Registry", "RegistryError",
    "pack_hash", "validate_pack",
    # ajouts
    "LICENCES_AJOUT", "MENTION", "SCHEMA_AJOUT", "TYPES_AJOUT",
    "AjoutInvalide", "Catalogue", "Refus", "apercu", "empreinte",
    "valider_ajout",
    # façade serveur préparée, fermée par défaut (voir service.py)
    "ServiceCommunaute",
]
