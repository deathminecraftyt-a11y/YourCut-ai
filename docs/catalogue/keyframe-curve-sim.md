# Contrat keyframes / courbes IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/keyframe_curve_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun `craft/`
touché, aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte catalogue 1320 : les keyframes/courbes font partie des
fonctionnalités à créer ou à brancher à l'IA. Ce prototype définit
**le contrat** qu'une IA utilise pour déclarer une animation et en
recevoir un aperçu chiffré, avant tout branchement moteur. Aucun
rendu réel : aucune frame, aucun pixel, aucun échantillon audio.

## Principe : rationnels exacts, interpolation bornée par construction

- **Temps rationnels** : `{"num": int, "den": int}` en secondes,
  `den` ∈ [1, 1 000 000] (couvre la frame 1001/30000 s du
  30000/1001 fps et l'audio 1/96000 s), instant ∈ [0, 86 400] s.
  Flottants refusés : pas d'arrondi silencieux.
- **Valeurs rationnelles** aussi, bornées par la propriété. Toute
  l'interpolation est calculée en `fractions.Fraction` exact ;
  `value_decimal` (arrondi à 1e-6) n'est qu'un affichage.
- **Propriété déclarée obligatoire**, ensemble fermé avec bornes et
  unité : `opacity` [0, 1] ratio, `scale` [1/100, 10] ratio,
  `position_x_px` / `position_y_px` [−10 000, 10 000] px,
  `rotation_deg` [−3 600, 3 600] deg, `volume_db` [−60, 12] dB,
  `blur_px` [0, 200] px, `speed_ratio` [0, 8] ratio.
  `describe_properties()` expose ce catalogue à l'appelant.
- **Modes d'interpolation fermés**, tous monotones sur [0, 1] et à
  image dans [0, 1] : `hold`, `linear`, `ease_in_quad`,
  `ease_out_quad`, `ease_in_cubic`, `ease_out_cubic`,
  `ease_in_out_cubic` (smoothstep 3u²−2u³). Conséquence prouvée par
  test dense : la valeur interpolée reste **toujours entre les deux
  keyframes du segment**, donc dans les bornes de la propriété —
  aucun overshoot possible, et les extrêmes de la courbe entière
  (`curve_value_min/max`) sont exactement des valeurs de keyframes.
- **Aperçu échantillonné borné** : ≤ 64 keyframes, ≤ 128
  échantillons strictement croissants. Chaque échantillon rapporte
  temps et valeur rationnels réduits, décimal, `segment_index` et
  mode appliqué. Payload JSON mesuré à entrée maximale
  (64 keyframes + 128 échantillons) : **21 426 octets** (testé
  < 32 768).

Exemple mesuré : opacité 0 → 1 en 2 s, `ease_in_out_cubic`,
échantillons à 0 / 1/2 / 1 / 2 s → valeurs exactes
0, **5/32** (u = 1/4 : u²(3−2u)), 1/2, 1.

## Règles fail-closed (refus entiers, codes stables)

- Schéma fermé `yourcut.keyframe-curve/1` : clés inconnues
  (`unknown_keys`, y compris une clé `render` ou une clé non-texte
  qui ne doit pas planter le refus), clés manquantes
  (`missing_keys`) — aucun champ n'a de défaut implicite.
- Propriété absente/vide → `missing_property` ; inconnue, casse
  différente ou non-texte (liste) → `unknown_property`.
- **Extrapolation déclarée obligatoire** : `refuse` ou
  `hold_endpoints`, sinon `extrapolation_invalid`. En `refuse`, un
  seul échantillon hors [premier, dernier] keyframe refuse **toute**
  la demande (`sample_out_of_range`) ; en `hold_endpoints`,
  l'échantillon hors plage vaut le keyframe extrême, avec
  `segment_index: null` et `interpolation: "hold_endpoint"`.
- Rationnels stricts : flottant, booléen (sous-classe de `int`),
  chaîne, `den` nul/négatif/> 1 000 000, numérateur démesuré
  (> 10¹²) → refus, rien n'est converti. Instant hors [0, 86 400] s
  → `time_out_of_range`.
- Valeur hors bornes de la propriété → `value_out_of_range`,
  **jamais écrêtée** (ex. opacité 3/2, scale 0 < 1/100).
- Keyframes/échantillons non strictement croissants, doublons,
  listes vides, dépassements 64/128 → refus. On ne trie pas en
  silence : l'IA doit corriger son ordre.
- Cohérence des modes : le dernier keyframe porte
  `interpolation_to_next: "none"` et lui seul ; `"none"` au milieu
  ou mode inconnu (ex. `bezier_libre`) → refus. Un keyframe unique
  est valide (courbe constante aux échantillons déclarés).

La demande n'est pas mutée ; la sortie est déterministe et
JSON-sérialisable (testé).

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.keyframe_curve_sim.test_contract -v
# Ran 19 tests in 0.019s — OK
```

19 tests : références calculées à la main (linéaire 0/1/4/1/2/1,
hold jusqu'au keyframe suivant, easings au milieu 1/4, 3/4, 1/8,
7/8, 1/2, smoothstep au quart 5/32, frame 1001/30000 s échantillonnée
en son milieu exact 1001/60000 → 1/2, multi-segments et hits exacts
de keyframes, keyframe unique, extrapolation `hold_endpoints` des
deux côtés), propriété bornée vérifiée en dense (33 échantillons ×
7 modes × montée/descente, toujours dans [0, 1]), déterminisme /
non-mutation / payload borné à entrée maximale, catalogue des
propriétés, et tests négatifs : schéma/clés fermées, propriété
absente/inconnue/non-texte, extrapolation invalide ou échantillon
hors plage, rationnels non stricts (flottant, booléen, chaîne, den
nul/négatif/démesuré, numérateur démesuré, clé en trop), temps hors
plage, valeurs hors bornes, désordre/doublons/vide/dépassements,
modes incohérents.

Passe critique appliquée avant livraison : le plafond initial de
dénominateur (10 000) rejetait la frame réelle 1001/30000 s →
relevé à 1 000 000 avec test ; le test d'entrée maximale
échantillonnait au-delà du dernier keyframe → corrigé pour mesurer
un payload réellement valide (21 426 octets).

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu réel** : FilmCraft/EffectCraft/MLT ne sont ni lus ni
  modifiés ; l'application d'une courbe à une vraie propriété de
  clip (ancrage temporel au clip vs timeline, remapping de vitesse,
  keyframes audio par échantillon) reste à faire côté moteur.
- **Pas de Bézier à poignées libres ni de Catmull-Rom** : seuls des
  easings polynomiaux monotones bornés. Les courbes éditeur
  classiques (poignées, overshoot volontaire type rebond) exigent un
  contrat v2 avec bornes explicites sur les poignées et une preuve
  d'overshoot maximal — non fait ici, refusé proprement en attendant.
- **Pas de couleur, vecteur 2D/3D ni texte animé** : propriétés
  scalaires uniquement ; position X/Y sont deux courbes séparées,
  sans couplage de trajectoire.
- Bornes des propriétés = convention du prototype (ex. volume
  [−60, 12] dB, rotation ±3 600°) : à aligner sur les bornes réelles
  des moteurs à l'intégration, pas une vérité produit.
- Aucune persistance, aucun format d'échange (OTIO/AAF), aucune
  exposition MCP, aucun branchement à l'UI courbes des Craft.

## Suite recommandée

1. Brancher `preview_curve` derrière le plan + approbation IA
   existant, comme aperçu avant application, sans changer le schéma.
2. Aligner `PROPERTIES` sur les propriétés réellement animables des
   Craft et leurs bornes moteur, propriété par propriété prouvée.
3. Contrat v2 Bézier borné (poignées dans [0, 1]², overshoot
   calculé et rapporté) si l'éditeur de courbes l'exige.
4. N'exposer en MCP qu'en dernière étape, comme le reste de
   `yourcut.*`.
