# Fond modifiable — contrat préférences simulé (`fond_prefs_sim`)

Prototype **logique pure** (aucune GUI, aucun décodage média, aucun MCP) du
contrat `BackgroundPrefs` pour le fond d'interface YourCut au style Quantum
bleu royal translucide. Code : `yourcut/catalogue/fond_prefs_sim/prefs.py`,
tests : `yourcut/catalogue/fond_prefs_sim/tests/test_fond_prefs_sim.py`.

## Contrat

Quatre kinds de fond, par thème `clair`/`sombre` :

| Kind | Paramètres | Bornes / refus |
|---|---|---|
| `couleur` | `couleur` `#RRGGBB` | hex strict, pas d'asset |
| `photo` | asset par **hash sha256 seul** + métadonnées de garde | ≤ 8192 px/côté, ≤ 33 177 600 px, ≤ 25 Mio |
| `video` | idem + `duree_s`, `fps`, `audio`, `boucle` | ≤ 3840×2160, ≤ 100 Mio, durée ≤ 60 s, fps ≤ 60, **`audio` doit valoir `False` exactement** (vrai ou inconnu = refus), **`boucle` doit valoir `True`** |
| `trend` | `motif` ∈ {orbes, ruban, particules}, `tactile`, `intensite` | intensité 0..1 ; motif procédural, aucun asset |

Règles transverses, fail-closed :

- **Licence explicite obligatoire** pour tout asset
  (`personnelle`, `cc0`, `cc-by`, `cc-by-sa`, `libre`) ; absente, vide,
  `inconnue` ou hors liste = refus (`licence_absente_ou_inconnue`).
- **Voile de lisibilité imposé** : alpha effectif ≥ **0,45** quelle que soit
  la demande (demander 0 donne 0,45). Voile blanc en clair, `#060A14` en
  sombre. Si le contraste calculé passe sous WCAG AA (4,5), le voile est
  relevé par pas de 0,01 — au minimum nécessaire — jusqu'à 0,95.
- **Contraste texte calculé** (formule WCAG 2.x) entre le texte du thème
  (`#0F172A` clair / `#F8FAFC` sombre) et la couleur composite
  fond+voile. Pour photo/vidéo, la base est la **couleur moyenne déclarée**
  de l'asset (limite ci-dessous).
- **Repli bleu royal** : toute préférence invalide, tout asset absent
  localement (`hashes_disponibles`) ou licence révoquée depuis le choix
  résout vers la couleur royal du thème (`#1D4ED8` clair / `#3B82F6`
  sombre) avec les raisons en codes stables — jamais d'exception vers
  l'interface, jamais de fond illisible silencieux.
- **Invariant pointeur** : `pointer_events = "none"` toujours, y compris
  fond trend tactile (le tactile module le motif, le fond ne capte rien).
- **Reduced-motion** : vidéo et trend sont figés (`animation=False`,
  raison `reduced_motion_fige`), le choix n'est pas perdu.
- Types pièges refusés : `bool` là où un nombre est attendu, NaN/infini,
  hash non sha256-minuscule (un chemin, une URL ou un data-URI en guise de
  hash est refusé), champs d'un kind sur un autre.

## Persistance : le choix seul

`serialiser`/`deserialiser` : JSON compact borné à **1024 octets**,
`schema: 1`, clés en liste blanche stricte. Seul le choix est persisté —
kind, thème, voile, couleur ou référence d'asset (hash + métadonnées de
garde). **Aucun chemin, URL, nom de fichier ni octet d'asset** ; toute clé
inconnue (`chemin`, `url`, `nom`…) est refusée à la relecture, et un choix
devenu invalide (licence retirée) est refusé plutôt que réparé en silence.
Exemple réel (286 octets) :

```json
{"asset":{"audio":false,"boucle":true,"couleur_moyenne":"#1E3A8A","duree_s":12.0,"fps":30.0,"hash":"bbbb…","hauteur":1080,"largeur":1920,"licence":"cc0","octets":20000000},"kind":"video","schema":1,"theme":"clair","voile":0.45}
```

## Preuves (exécution réelle, 2026-12-21)

```
python3 -m unittest yourcut.catalogue.fond_prefs_sim.tests.test_fond_prefs_sim
Ran 19 tests in 0.008s — OK
```

- Ancres WCAG exactes : noir/blanc = 21,0 ; `#767676`/blanc = 4,5422… ;
  `#777777`/blanc = 4,4780… (échoue AA), comparées à 1e-12.
- Photo moyenne blanche en thème sombre : voile relevé de 0,45 à **0,57**,
  composite `#717379`, contraste **4,5302** ; à 0,56 le ratio repasse sous
  AA (minimalité prouvée par test).
- Repli royal : clair `#1D4ED8` + voile 0,45 → composite `#839EEA`,
  contraste **6,8383** ; sombre `#3B82F6` → `#234C90`, contraste **8,003**.
- Couleurs extrêmes (noir, blanc, rouge, vert, jaune, royaux) × 2 thèmes :
  contraste ≥ AA et voile ≥ 0,45 dans tous les cas.
- Tests négatifs : licence absente/inconnue, dimensions excessives (côté,
  pixels, poids — bornes exactes acceptées), vidéo avec audio/inconnu,
  sans boucle, durée/fps hors bornes, hash chemin/URL/data-URI/majuscules,
  `bool`/NaN/infini, kind/thème/motif inconnus, clés persistées inconnues,
  JSON invalide ou > 1024 octets, asset absent, licence révoquée.
- Passe critique : `contraste_hex(42, …)` levait `TypeError` au lieu du
  refus typé — corrigé (`isinstance` avant regex), couvert par test.

## Non vérifiés / limites assumées

- **Rendu GUI non vérifié** : aucune capture, aucun branchement aux
  surfaces verre réelles (blur, translucidité) — prototype logique seul.
- **Tactile réel non vérifié** : le fond trend tactile n'est qu'un contrat
  (`tactile`, `intensite`, invariant `pointer_events="none"`) ; aucune
  réaction au pointeur n'est implémentée ni mesurée sur appareil.
- **Contraste sur couleur moyenne déclarée**, pas pixel par pixel : une
  zone locale claire d'une photo sombre (ou une frame claire d'une vidéo)
  peut rester sous AA malgré un ratio moyen conforme. Le vrai garde-fou
  exigera un échantillonnage par zones/frames au décodage.
- La couleur moyenne et les métadonnées (dimensions, audio, licence) sont
  **déclarées**, pas sondées : rien ne prouve ici qu'elles correspondent à
  l'asset du hash. À brancher sur le sondage média réel avant tout usage.
- Aucun commit/push ; intégration au catalogue 1320 et MCP hors zone
  (MCP en dernier, comme décidé).
