# Contrat transitions IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/transition_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun `craft/`
touché, aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte catalogue 1320 : création de transitions entre clips,
effets de transition et bibliothèque de transitions sont codés non
prouvés côté IA. Ce prototype définit **le contrat** qu'une IA
utilise pour déclarer une transition et en recevoir un aperçu
chiffré, avant tout branchement moteur. Aucun rendu réel : aucune
frame, aucun pixel, aucun échantillon audio. Il n'existe
volontairement **aucune fonction d'application** : la seule
opération est `preview_transition` — l'aperçu est obligatoire par
construction, pas une option.

## Principe : types fermés, durée rationnelle, poids exacts

- **Types fermés** : `crossfade`, `fade_black`, `fade_white`,
  `wipe`, `slide`, `zoom`. Tout autre nom (`glitch`, `Crossfade`,
  preset importé) est refusé, jamais approximé par le type le plus
  proche. La coupe franche n'est pas une transition (pas de durée) :
  elle n'entre pas dans ce contrat. `describe_transition_types()`
  expose le catalogue à l'appelant.
- **Durée rationnelle bornée** : `{"num": int, "den": int}` en
  secondes, `den` ∈ [1, 1 000 000] (couvre la frame 1001/30000 s du
  30000/1001 fps), durée ∈ (0, 10] s. Flottants refusés : pas
  d'arrondi silencieux. Zéro, négatif ou > 10 s = refus, jamais
  écrêté. La borne 10 s est une convention du prototype.
- **Alignement déclaré obligatoire** : `center` (moitié sur la queue
  du clip gauche, moitié sur la tête du droit), `end_at_cut` (toute
  la durée avant la coupe), `start_at_cut` (toute après). Aucun
  défaut implicite.
- **Poignées vérifiées exactement** : `left_handle` / `right_handle`
  déclarent la matière disponible (rationnels, [0, 86 400] s). Si
  l'alignement exige plus, refus entier `insufficient_handle` — la
  transition n'est **pas raccourcie en silence** pour tenir. Une
  poignée exactement ajustée est acceptée (reste 0 rapporté).
- **Direction/douceur cohérentes avec le type** : `direction`
  toujours déclarée ; `wipe`/`slide` exigent une cardinale
  (`left`/`right`/`up`/`down`), les autres exigent `"none"`.
  `softness` (rationnel [0, 1]) n'a de sens que pour `wipe` : non
  nul ailleurs = refus, pas ignoré.
- **Easing fermé** monotone sur [0, 1] à image dans [0, 1] :
  `linear`, `ease_in_quad`, `ease_out_quad`, `ease_in_cubic`,
  `ease_out_cubic`, `ease_in_out_cubic` (smoothstep 3u²−2u³). Pas
  de `hold` : une transition figée puis sautante n'est pas une
  transition.
- **Aperçu obligatoire et complet** : `sample_offsets` (≤ 64,
  rationnels strictement croissants dans [0, durée]) doit inclure
  **exactement 0 et la durée**. Sans état initial ou final, refus
  `preview_endpoints_missing` : l'IA ne valide pas ce qu'elle n'a
  pas vu aux deux bouts.
- **Poids exacts, somme 1** : chaque échantillon rapporte
  `left_weight` + `right_weight` + `matte_weight` = 1 en
  `fractions.Fraction` exact (décimaux arrondis à 1e-6 en affichage
  seulement). Pour `crossfade`/`wipe`/`slide`/`zoom`, le poids droit
  est le progrès adouci (mélange ou couverture **abstraite**, pas un
  pixel), cache 0. Pour `fade_black`/`fade_white`, deux phases
  linéaires en progrès adouci : sortie vers le cache puis entrée
  depuis le cache ; au milieu exact, cache = 1 et les deux clips
  valent 0.
- **Clips identifiés et distincts** : `left_clip_id` /
  `right_clip_id` en `[A-Za-z0-9._-]{1,64}` ; même clip des deux
  côtés = refus `same_clip`.

Exemple mesuré : `fade_black` linéaire 2 s, échantillon à 1 s →
progrès 1/2, poids gauche 0, droit 0, cache noir 1. `crossfade`
`ease_in_out_cubic` 4 s à 1 s (u = 1/4) → progrès adouci 5/32,
poids droit 5/32, gauche 27/32. Payload JSON à entrée maximale
(64 échantillons, durée 10 s) : **21 227 octets** (testé < 32 768).

## Règles fail-closed (refus entiers, codes stables)

- Schéma fermé `yourcut.transition/1` : clés inconnues
  (`unknown_keys`, y compris une clé `render` ou une clé non-texte
  qui ne doit pas planter le refus), clés manquantes
  (`missing_keys`) — aucun champ n'a de défaut implicite.
- Type absent/vide → `missing_transition_type` ; inconnu, casse
  différente ou non-texte (liste) → `unknown_transition_type`.
- Rationnels stricts partout (durée, poignées, douceur, offsets) :
  flottant, booléen (sous-classe de `int`), chaîne, `den`
  nul/négatif/> 1 000 000, numérateur démesuré (> 10¹²) → refus,
  rien n'est converti.
- Durée hors (0, 10] s → `duration_out_of_range` ; poignée hors
  [0, 86 400] s → `handle_out_of_range` ; poignée insuffisante →
  `insufficient_handle` avec l'exigence exacte dans le message.
- Alignement/easing invalides (`alignment_invalid`,
  `easing_unknown`, dont `hold` et `bezier_libre`) ; direction
  absente là où elle est requise (`direction_required`), présente
  là où elle est interdite (`direction_forbidden`), ou inconnue
  (`direction_invalid`) ; douceur hors [0, 1]
  (`softness_out_of_range`) ou sans sens pour le type
  (`softness_forbidden`).
- Aperçu : liste vide/absente, > 64 échantillons, offsets non
  strictement croissants ou doublons, offset hors [0, durée],
  endpoints 0/durée manquants → refus. On ne trie pas en silence :
  l'IA corrige son ordre.
- Identifiants de clip invalides (vide, espace, chemin `../etc`,
  saut de ligne final, > 64 caractères, non-texte) →
  `clip_id_invalid`.

La demande n'est pas mutée ; la sortie est déterministe et
JSON-sérialisable (testé).

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.transition_sim.test_contract -v
# Ran 20 tests in 0.042s — OK
```

20 tests : références calculées à la main (crossfade linéaire
0/1/4/1/2/3/4/1, smoothstep au quart 5/32, les 6 easings au milieu
1/2, 1/4, 3/4, 1/8, 7/8, 1/2, `fade_black` en deux phases avec
cache plein au milieu, phases calculées sur le progrès adouci,
alignements avec poignées exactes 3/2+3/2, 3+0, 0+3 et reste 0,
durée d'une frame 1001/30000 s centrée exigeant 1001/60000 s par
côté, wipe/slide/zoom valides), propriété dense (33 échantillons ×
6 types × 6 easings : somme des poids exactement 1, poids dans
[0, 1], endpoints (1,0,0)/(0,1,0), monotonie gauche/droite),
déterminisme / non-mutation / payload borné à entrée maximale
(21 227 octets mesurés), catalogue des types, et tests négatifs :
schéma/clés fermées, type absent/inconnu/non-texte, clips
identiques ou identifiants invalides, durée nulle/négative/> 10 s
et rationnels non stricts, alignement/easing sans défaut,
direction/douceur incohérentes, poignées insuffisantes ou hors
plage, aperçu vide/trop grand/désordonné/hors plage/sans endpoints.

Passe critique appliquée avant livraison : le regex d'identifiant
en `^...$` laissait passer un saut de ligne final (`$` Python) →
`fullmatch` + test de régression (`"clip-a\n"` refusé).

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu réel** : FilmCraft/EffectCraft/MLT ne sont ni lus ni
  modifiés ; l'application d'une transition à de vrais clips
  (ancrage à la coupe, lecture des poignées réelles dans les
  médias, audio en fondu croisé, bord doux du wipe en pixels,
  trajectoire du slide/zoom) reste à faire côté moteur. Les poids
  wipe/slide/zoom sont une couverture abstraite, pas une géométrie.
- **Types limités à 6** : pas de glitch, morph, page-curl, iris,
  transitions de bibliothèque/presets importés ni paramètres libres
  (angle de wipe, centre de zoom, courbe de fondu audio) — un
  contrat v2 devra borner chaque paramètre ajouté, refus propre en
  attendant.
- **Bornes = conventions du prototype** (durée ≤ 10 s, poignées
  ≤ 24 h, douceur [0, 1]) : à aligner sur les bornes réelles des
  moteurs à l'intégration, pas une vérité produit.
- Aucune persistance, aucun format d'échange (OTIO/AAF), aucune
  exposition MCP, aucun branchement à l'UI timeline des Craft, pas
  de vérification que les clips existent ni que les poignées
  déclarées correspondent aux médias réels.

## Suite recommandée

1. Brancher `preview_transition` derrière le plan + approbation IA
   existant, comme aperçu obligatoire avant application, sans
   changer le schéma.
2. Aligner `TRANSITION_TYPES` sur les kinds réellement rendus par
   les Craft, type par type prouvé par un rendu réel.
3. Lire les poignées depuis les médias réels côté moteur et refuser
   si la déclaration IA les surestime.
4. N'exposer en MCP qu'en dernière étape, comme le reste de
   `yourcut.*`.
