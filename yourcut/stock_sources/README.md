# Sources libres de droits — catalogue YourCut

Catalogue typé lecture seule des sources clips / musique / SFX,
d'après la liste de Nlox corrigée le 2026-12-22 et le skill
`stock-assets`. Aucun appel réseau, aucune clé, aucun achat,
aucun téléchargement : ce module décrit et garde, il ne récupère
rien.

Pour chaque source : licence (et si elle se vérifie par asset),
attribution (`none` / `required` / `exact_credit` / `per_asset`),
usage commercial, limites du gratuit, ce que le payant change,
plateformes couvertes, accès (`api_no_key`, `api_key`,
`api_key_paused`, `manual`, `platform_library`, `local`), statut
et utilisabilité immédiate sans achat ni clé nouvelle.

Statuts à ne pas contourner :

- **Pixabay : en pause** — décision de Nlox du 2026-12-15. Ne pas
  redéposer de clé ni relancer le connecteur sans qu'il rouvre
  explicitement le sujet. `check` refuse tout usage.
- **Pexels : nouvelles clés API en pause** (constaté déc. 2026) —
  usage manuel possible, ne pas bloquer l'intégration dessus.
- **Voicy gratuit : risque** — la protection « royalty free » est
  Premium payante ; aucun achat sans accord Nlox.
- **Uppbeat gratuit / NCS** : crédit exact obligatoire, condition
  de licence. Uppbeat gratuit très limité, pas de safelist.
- **Bibliothèques YouTube / TikTok** : une seule plateforme
  chacune, ne se couvrent pas entre elles.
- Priorité gratuit sans clé : Openverse (audio CC0) et Wikimedia
  Commons (vidéo, licence par fichier), puis stock local indexé.

## CLI locale

```bash
yourcut sources list                          # tout le catalogue (JSON)
yourcut sources list --kind clip              # clip | musique | sfx
yourcut sources list --kind sfx --usable-only
yourcut sources list --platform tiktok
yourcut sources show uppbeat
yourcut sources check --source openverse --licence "CC BY 4.0" --attribution
yourcut sources check --source pixabay        # refusé : pause Nlox
```

`check` rend un verdict `ok` / `warning` / `refused` avec raisons
en français (NC/ND/SA, Restricted, attribution manquante,
plateforme non couverte, source en pause). Un verdict `ok` ne
garantit jamais zéro réclamation Content ID : conserver la preuve
de licence par asset (source, URL, auteur, licence exacte, crédit,
date, hash) reste requis — le registre de preuve par asset et la
génération du bloc crédits sont le chantier suivant, pas ce
catalogue.

Sans installation : `python3 -m yourcut.stock_sources list`
(mêmes sous-commandes).

## MCP local : pourquoi aucun outil enregistré

Le registre `yourcut.mcp.registry` est gelé (cœur 72) et le
budget hors-cœur I est plein (5/5). Les noms réservés restants
(marketplace/plugin, système, collaboration) ne décrivent pas ce
catalogue ; inventer un `yourcut.*` hors registre serait refusé.
La fonction pure `list_sources()` est prête à brancher en lecture
seule sous le nom proposé `yourcut.stock_source_list` si Nlox
décide d'augmenter ou réaffecter un budget hors-cœur. D'ici là,
la CLI locale est la surface IA, comme `music analyze` /
`scenes analyze` avant leur branchement.

## Tests

```bash
python3 -m unittest yourcut.stock_sources.tests.test_stock_sources -v
```
