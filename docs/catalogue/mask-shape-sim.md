# Contrat masques formes IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/mask_shape_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun rendu.

Contexte catalogue 1320 (§6, lignes 294-303, 357) : masques
rectangulaires/circulaires/elliptiques/polygonaux/Bézier, animés,
multiples, feather, inversion — codés côté Craft
(`craft/filmcraft/crates/project/src/mask.rs`, EffectCraft
`layer.addMask`) mais non prouvés bout en bout via IA. Ce prototype
définit **ce que l'IA déclare et reçoit en aperçu** avant branchement.
Hors périmètre : Bézier/main levée (298-299), suivi/rotoscopie
(304-310), composition multi-masques réelle (le `mode` est seulement
déclaré/validé, pas composé).

## Déclaration bornée (`yourcut.mask-shape/1`)

- Cadre déclaré `frame` : entiers 16..8192. Durée `duration_s`
  ∈ (0, 3600]. Géométrie en coordonnées normalisées du cadre,
  débord partiel toléré dans [-0.25, 1.25] ; forme entièrement hors
  cadre = refus `shape_outside_frame`.
- Formes (ensemble fermé) : `rectangle` (x, y, width, height,
  `corner_radius_px` ≤ moitié du plus petit côté en px), `ellipse`
  (cx, cy, rx, ry ; `is_circle` calculé en pixels du cadre, pas en
  normalisé), `polygon` (3..64 sommets, sans doublon consécutif,
  non auto-intersectant — contact sommet/arête inclus —, aire
  ≥ 1e-6). Tailles > 0 strictement.
- `feather_px` ∈ [0, 512], `expansion_px` ∈ [-512, 512] (dilatation
  > 0, érosion < 0), `opacity` ∈ [0, 1], `inverted` booléen strict,
  `mode` ∈ {add, subtract, intersect, difference}. Tous requis :
  aucun défaut implicite (seuls `corner_radius_px` = 0 et
  `keyframes` = [] sont optionnels).

## Keyframes déclarés

0..128 keyframes, `time_s` strictement croissants dans la durée,
`interpolation` ∈ {hold, linear} (vers le suivant), au moins une
propriété animée parmi shape/feather/expansion/opacity. Forme de
keyframe : même nature que la base et, pour un polygone, même
nombre de sommets — sinon refus (pas de morphing). Propriété absente
d'un keyframe : valeur de base ou du dernier keyframe la déclarant.
Hors plage des keyframes mais dans la durée : maintien signalé
`held: true`, jamais d'extrapolation ; temps hors durée = refus.

## Aperçu borné (`yourcut.mask-shape-preview/1`)

Grille d'échantillonnage déclarée ≤ 64×64, évaluée par distance
signée analytique (SDF rectangle arrondi et polygone exactes ;
ellipse approchée par gradient de l'implicite, exacte sur les axes)
aux centres de cellules. Alpha de référence : feather = 0 → {0, 1}
selon `d ≤ expansion` ; feather > 0 →
`clamp(0.5 + (expansion − d)/feather, 0, 1)` ; `inverted` retourne
avant opacité. Sortie : `coverage_mean`, fractions pleine/partielle,
centroïde pondéré, bbox alpha > 0,001, histogramme alpha 8 bins,
grille de niveaux 0-9, état effectif (feather/expansion/opacity,
held/interpolated). `estimate: true` : couverture estimée à la
résolution de grille, pas une mesure pixel. Mesuré : aperçu 64×64
du rectangle de référence = **4 844 octets JSON** (testé < 8 192),
déterministe.

## Refus fail-closed

Schéma fermé à tous les niveaux (clé inconnue = `unknown_keys`,
un `path` d'image est refusé), schéma inconnu, champ requis absent,
NaN/Inf (`nan_or_inf`), booléen/chaîne à la place d'un nombre,
toute valeur hors bornes refusée en bloc — aucun clamp silencieux
de l'entrée. Chaque refus est une `MaskShapeError` à `code` stable.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.mask_shape_sim.test_contract
# Ran 25 tests in 0.311s — OK
```

Couvert : normalisation + bbox, cercle en pixels, rayon d'angle
borné, polygone papillon/colinéaire/doublon/contact refusés,
forme hors cadre refusée / partielle acceptée, bornes feather/
expansion/opacité sans clamp, NaN/bool/chaîne, interpolation
linéaire au milieu (x et opacité), hold + maintien hors plage,
refus keyframes (temps, nature, sommets, vide, hors durée),
couverture rectangle 0,25 / ellipse π·0,0625 / triangle 0,5,
feather → couverture partielle à moyenne ~constante, expansion
±96 px, inversion 0,75, opacité 0,5 → 0,125, érosion totale →
couverture 0 sans centroïde, taille bornée et déterminisme.

Passe critique : contact sommet-sur-arête ajouté au test
d'auto-intersection ; forme évaluée débarrassée de `bbox`/`is_circle`
(périmés après interpolation).

## Non-vérifiés / limites assumées

- Aucun branchement FilmCraft/EffectCraft, aucun rendu, aucune
  capture : l'équivalence SDF ↔ rendu moteur (feather réel,
  expansion, modes de composition) reste à prouver au branchement.
- Distance ellipse approchée hors axes ; feather/expansion bornés
  en absolu (512 px) sans rapport au cadre — sur un petit cadre,
  un feather de 512 px donne un alpha quasi uniforme ~0,5, accepté
  par le contrat.
- Pas de Bézier, main levée, suivi, rotoscopie ni composition
  multi-masques ; `mode` validé mais non appliqué dans l'aperçu
  (masque unique).
- Interpolation linéaire seulement (pas d'easing/bezier temporel) ;
  keyframe de forme interpolé sommet à sommet.
