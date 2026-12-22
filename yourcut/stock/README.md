# Stock libre sans clé — Openverse + Wikimedia (ressources §4)

Recherche et import d'assets gratuits **sans clé, sans achat**,
priorité §4.4 : Openverse (image/audio, CC0 par défaut) et Wikimedia
Commons (video/image/audio, licence **par fichier** lue dans
`extmetadata`). Pixabay reste **en pause** (décision Nlox
2026-12-15) ; Pexels : nouvelles clés en pause. Le catalogue typé
complet (§4.1 : licence, attribution, limites, plateformes, statut)
est dans `sources.py` (`python -m yourcut.stock sources`).

## Garde-fous licence (§4.3)

- CC0 / domaine public : libre, aucun crédit.
- CC BY : seulement avec `--allow-ccby`, crédit généré dans la preuve.
- CC BY-SA : refusée sans `--allow-sa` explicite.
- **NC / ND : toujours refusées.** Licence inconnue/GFDL/Restricted :
  refusée. Filtrage côté client même si l'API a déjà filtré, et
  **licence relue à la source avant tout téléchargement** (un asset
  passé NC entre recherche et import est refusé).
- Erreurs réseau/quota typées et honnêtes (429 Openverse, Commons
  saturé) : jamais un vide déguisé en succès.

## Preuve par asset (§4.2)

L'import dépose le fichier dans le registre confiné existant
(`yourcut.mcp.asset_import.deposit`) avec la preuve `rights` §2
(source, URL, auteur, licence exacte, crédit, date), persistée au
registre puis dans le bundle à l'enregistrement `yourcut.asset_import`
approuvé. Bloc crédits et dossier de preuve :
`python -m yourcut.stock credits --project-id <id>`.

## Usage

```bash
python -m yourcut.stock sources
python -m yourcut.stock search "ocean waves" --kind image --n 10
python -m yourcut.stock search "earth from space" --kind video
python -m yourcut.stock search "whoosh" --kind audio --allow-ccby
python -m yourcut.stock --root <bundles> import --source openverse \
    --source-id <id> --kind image --project-id <id>
python -m yourcut.stock --root <bundles> import --source wikimedia \
    --source-id "File:Earth.webm" --kind video --project-id <id>
python -m yourcut.stock --root <bundles> credits --project-id <id>
```

Reste à brancher (hors périmètre, fichiers en cours chez d'autres
agents) : sous-commande `stock` dans `yourcut/cli/main.py` et outils
MCP `yourcut.stock_search` / `yourcut.stock_import` au registre gelé.
