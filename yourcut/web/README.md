# YourCut Web — PWA statique (téléphone / tablette / bureau)

Vitrine **100 % statique, sans backend** de YourCut AI by Quantum :
consultation en **lecture seule** de projets démo (liste, recherche, filtres,
timeline avec pistes et aperçu de lecture simulé, modèles motion, à propos).
Aucun compte, aucune donnée envoyée : la seule source est
[`demo-projects.json`](demo-projects.json), un fichier local.

Based on **YourCut AI by Quantum, created by Nlox**.

## Lancer

Un serveur HTTP local suffit (le `file://` bloque la lecture du JSON et le
service worker) :

```sh
cd yourcut/web
python3 -m http.server 8000
# puis ouvrir http://localhost:8000
```

Sur `localhost` ou en HTTPS, la PWA est installable (manifest +
service worker) et fonctionne hors-ligne après la première visite :
tous les fichiers du dossier sont mis en cache, aucune origine tierce
n'est jamais contactée.

## Responsive — classes de fenêtre Material 3

| Classe | Largeur | Navigation | Grille projets |
|---|---|---|---|
| Compact (téléphone) | < 600 px | Barre du bas, 4 destinations libellées | 1 colonne |
| Medium (tablette portrait, pliable) | 600–839 px | Rail latéral | 2 colonnes |
| Expanded (tablette paysage, bureau) | ≥ 840 px | Drawer permanent avec sections | 3 colonnes, timeline côte à côte |

C'est le **même DOM** dans les trois cas : seul le CSS change
(`styles.css`, requêtes `@media (min-width: 600px)` et `840px`).

## Style et accessibilité

- Style Quantum **bleu royal translucide** (`#1d4ed8` clair / `#3b82f6`
  sombre, surfaces verre `backdrop-filter`, orbes d'arrière-plan),
  aligné sur `yourcut/theme/quantum.royal.json`.
- Thèmes clair et sombre (système par défaut, bascule mémorisée localement).
- Cibles tactiles ≥ 48 px, libellés de navigation toujours visibles,
  lien d'évitement, focus visible, zones sûres (`safe-area-inset`),
  `prefers-reduced-motion` respecté, information jamais portée par la
  couleur seule (les états ont aussi un libellé texte).

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | Coquille : top bar, navigation adaptative, 4 vues |
| `styles.css` | Tokens royal, verre, responsive 600/840 px |
| `app.js` | Lecture du JSON démo, rendu `textContent` (aucun `innerHTML` de données), timeline, thème, installation PWA |
| `demo-projects.json` | Projets et modèles d'exemple (lecture seule) |
| `manifest.webmanifest` | Manifest PWA (standalone, icônes SVG + PNG 192/512 any et maskable) |
| `service-worker.js` | Cache statique hors-ligne, origines tierces ignorées |
| `icons/` | Icônes bleu royal : SVG + PNG 192/512 (any/maskable), `apple-touch-icon.png` 180 px, générateur `generate_icons.py` |
| `tests/` | Validation HTML/CSS/JSON/JS (voir ci-dessous) |

Les PNG 192/512 px (any + maskable) sont ceux qu'exigent Chrome/Android
pour proposer l'installation ; l'`apple-touch-icon` PNG 180 px couvre iOS,
qui ignore le SVG. Ils sont redessinés depuis la géométrie des SVG maison
par `icons/generate_icons.py` (Pillow, aucun asset tiers) : relancer ce
script si les SVG changent.

## Tests

Bibliothèque standard uniquement, aucun réseau :

```sh
python3 yourcut/web/tests/test_web.py          # HTML, CSS, JSON, manifest, SW, aucun backend
node --test yourcut/web/tests/test_app_js.mjs  # fonctions pures de app.js (Node ≥ 18)
```

Après toute modification d'un fichier mis en cache, incrémenter
`CACHE_NAME` dans `service-worker.js` pour que les clients hors-ligne
récupèrent la nouvelle version.
