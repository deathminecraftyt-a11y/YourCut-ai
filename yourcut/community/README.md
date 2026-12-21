# yourcut.community — alias de compatibilité

Doublon tranché le 2026-12-21 : l'espace communautaire YourCut a
**une seule implémentation**, le paquet canonique
[`yourcut/communaute/`](../communaute/README.md) (packs + ajouts).

Ce dossier ne contient aucun code propre : `__init__.py`,
`schema.py` et `store.py` ré-exportent à l'identique les objets de
`yourcut.communaute.ajouts` / `yourcut.communaute.magasin`, pour les
importateurs existants (`python3 -m yourcut.cli community …`, vue
web « Ajouts », schéma de données `yourcut.community/1` inchangé).

À supprimer quand la CLI et le web importeront
`yourcut.communaute` directement.
