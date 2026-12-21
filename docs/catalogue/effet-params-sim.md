# Contrat paramètres d'effet IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/effet_params_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte : EffectCraft annonce 308 effets ; le catalogue d'effets v2
(fixtures synthétiques) sait lister/décrire des effets et classer leurs
paramètres. Ce prototype définit l'étape suivante côté IA : **comment
l'IA règle les paramètres d'un effet et voit l'avant/après avant tout
rendu**, sans jamais que le contrat « répare » silencieusement une
valeur. Schéma fermé `yourcut.effect-params/1`, logique pure, aucune
E/S : le descripteur d'effet est injecté par l'appelant.

## API (3 fonctions)

| Fonction | Rôle |
|---|---|
| `describe_effect(effect)` | Descripteur borné présenté à l'IA (params typés/bornés/unités, GPU, repli) |
| `validate_params(effect, values)` | Valide un jeu de valeurs, rend l'état résolu complet (défauts inclus) |
| `preview(effect, current, proposed)` | Aperçu avant/après : état courant résolu, patch appliqué, changements + deltas, `noop` |

## Règles fail-closed

- **Aucun clamp, aucun snap, aucune conversion.** Hors bornes →
  `out_of_range` ; hors pas déclaré (`step`, grille exacte
  `min + k·step`, composantes de `point` incluses) → `off_step` ;
  unité différente → `unit_mismatch`. Le refus est **atomique** :
  une valeur invalide refuse toute la demande, aucun résultat partiel.
- **Paramètres typés, bornés, unités déclarées.** Types fermés :
  `number`, `integer`, `boolean`, `enum`, `color`, `point`. Unités
  fermées : `none, percent, ratio, px, deg, seconds, frames, hz, db,
  count`. `number`/`integer`/`point` exigent `min < max` finis et un
  défaut dans les bornes (bornes/pas entiers pour `integer`) ;
  paramètre sans bornes → `unbounded_param` ; `color` bornée [0, 1]
  par canal, unité `ratio` obligatoire ; `boolean`/`enum` en unité
  `none`. Les valeurs numériques de l'IA portent leur unité
  explicitement (`{"value": 12.5, "unit": "px"}`) : unité absente →
  `missing_unit`, valeur nue → `type_mismatch`.
- **NaN/±Inf refusés partout** (`nan_or_inf`) : bornes, défaut, pas,
  valeurs et composantes couleur/point. Booléen ou chaîne pris pour
  un nombre → `type_mismatch` (y compris `2.0` pour un `integer`) ;
  entier géant refusé par magnitude avant toute conversion.
- **Paramètre inconnu refusé** (`unknown_param`, clé jamais recopiée
  en sortie car non bornée) ; schéma fermé partout (`unknown_keys`,
  y compris un `clamp: true` glissé dans une valeur) ; doublons de
  paramètres, options d'enum en double/hors liste/casse différente
  refusés.
- **Effet GPU sans repli déclaré refusé** (`gpu_without_fallback`)
  dans les trois fonctions : un effet `gpu: true` n'est présentable
  que si le descripteur déclare un repli réel — `cpu`,
  `reduced_quality_cpu` ou `proxy` (raison optionnelle bornée).
  `{"kind": "none"}`, un kind inconnu ou l'absence de `fallback`
  refusent. Un effet CPU n'a pas besoin de repli.
- **Budget de réponse borné** : `MAX_RESPONSE_BYTES = 16 384`,
  mesuré à l'exécution en JSON compact, pire des deux encodages
  `ensure_ascii` False/True, `response_bytes` se comptant lui-même
  (taille sérialisée exacte, testée). Au-dessus →
  `response_budget_exceeded`, jamais de troncature silencieuse.
  Pire cas numérique mesuré (64 paramètres, tous changés, ids longs,
  valeurs ±999 999,5) : **10 828 octets**. Un descripteur chargé en
  options d'enum (64 × 32 options) dépasse le budget et est refusé
  tel quel : la pagination éventuelle est un choix d'intégration,
  pas un comportement caché du prototype.
- Plafonds d'entrée : ≤ 64 paramètres, ≤ 32 options (≤ 24 car.),
  ids bornés par regex, magnitude ≤ 10¹⁵, `-0.0` normalisé,
  entrées jamais mutées, listes avant/après non aliasées,
  déterminisme (changements dans l'ordre du descripteur).

## Aperçu avant/après

`preview` résout l'état courant (partiel accepté, défauts inclus),
applique le patch proposé et rend `before`, `after`, `changes`
(paramètre, unité, avant, après, `delta` pour `number`/`integer`,
delta par composante pour `color`/`point`), `noop`, et
`preview_kind: "parameters_only_no_render"`. C'est un aperçu **de
paramètres**, pas une image : aucun pixel, aucune promesse visuelle
sur le résultat de l'effet.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.effet_params_sim.test_contract
# Ran 32 tests in 0.016s — OK
```

32 tests sur descripteurs synthétiques : chemins valides (6 types,
défauts résolus, bornes inclusives, aperçu avec deltas calculés à la
main — radius 5,0 → 12,5 px = Δ 7,5 —, noop, déterminisme, pire cas
budget), et tests négatifs : hors bornes non clampé, hors pas non
snappé, composantes couleur/point hors bornes, refus atomique,
NaN/±Inf (valeur, composante, min/max, défaut, pas), booléen/chaîne/
float-pour-entier, entier géant (10¹⁰⁰⁰⁰), paramètre inconnu (dans
`validate_params`, `current` et `proposed`), clés inconnues, unité
absente/différente, option d'enum inconnue ou mauvaise casse, GPU
sans repli (absent, `none`, kind inconnu, vide) dans les 3
fonctions, paramètre non borné/incohérent, doublons, > 64
paramètres, clés non-texte.

Passe critique (critic-loop) appliquée avant livraison, failles
reproduites par exécution puis corrigées avec tests de
non-régression : texte surrogate isolé dans `reason`/options
plantait l'encodage UTF-8 au lieu de refuser → refus propre ;
`response_bytes` ne se comptait pas lui-même (10 805 annoncés pour
10 828 réels) → mesure exacte ; bornes/pas non entiers acceptés
pour `integer` → refusés ; `step` ignoré sur les composantes de
`point` → appliqué ; listes avant/après aliasées → copiées ;
descripteur enum-lourd au-dessus du budget → refus explicite testé
plutôt que promesse intenable.

## Non vérifié / hors périmètre (explicite)

- **Aucun registre réel** : les 308 effets EffectCraft, leurs vrais
  paramètres, bornes, unités et replis GPU ne sont ni lus ni
  vérifiés ; les descripteurs des tests sont inventés. La jonction
  avec le catalogue d'effets v2 (qui classe P1/P2/P3) et le mapping
  des types bruts du registre réel restent à faire à l'intégration.
- **Aucun rendu réel** : ni EffectCraft/FilmCraft, ni GPU, ni repli
  CPU exécuté ; `fallback` est une déclaration du descripteur, pas
  une preuve qu'un chemin CPU/proxy existe ou produit la même image.
  L'aperçu ne montre aucun pixel.
- Aucune exposition MCP (dernière étape), aucune persistance d'état,
  aucune animation/keyframes des paramètres dans le temps, aucune
  conversion d'unités (refusée par conception), aucun préréglage
  (preset) nommé.
- Les unités fermées et les kinds de repli sont des décisions de
  prototype à valider contre le registre réel ; une unité réelle
  absente de la liste devra être ajoutée explicitement, pas devinée.

## Suite recommandée

1. Brancher sur le catalogue v2 : ne présenter en écriture que les
   effets P1 dont tous les paramètres passent ce contrat, et exiger
   la déclaration de repli dans le registre pour les 280 effets GPU
   des fixtures (à confirmer sur le registre réel).
2. À l'intégration moteur : prouver un aller-retour réel
   (descripteur → preview → rendu → image) sur un effet, y compris
   le chemin de repli, avant toute exposition MCP.
