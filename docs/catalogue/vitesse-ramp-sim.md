# Prototype — Contrat vitesse/ramp exact simulé

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/vitesse_ramp_sim/` (`contract.py`, `__init__.py`,
`tests/test_vitesse_ramp_sim.py`). **Simulation logique pure, aucun
câblage produit, aucun commit/push, aucun rendu** : grep vérifié,
0 référence à `vitesse_ramp_sim`/`vitesse-ramp-sim` hors de sa zone
dans `yourcut/` et `docs/`. Le MCP reste la dernière étape ; rien ici
ne le touche.

## Modèle (choix assumé)

Keyframes posés sur la **timeline** : chacun déclare
`(timeline_time, source_time, speed)` en secondes/vitesse rationnelles
exactes (`fractions.Fraction`). Entre deux keyframes, la vitesse est
interpolée **linéairement en temps timeline**, donc la source
consommée sur le segment est exactement l'aire du trapèze
`Δt × (v_i + v_{i+1}) / 2`. C'est ce choix qui rend la durée
recalculable en rationnels exacts ; une interpolation linéaire en
temps *source* donnerait un logarithme, irrationnel en général.

## Règles contrôlées

1. **Rationnel exact, aucun float** : acceptés `int` (pas `bool`),
   `Fraction`, chaîne entier / décimal fini / `"num/den"` (forme
   fermée, ≤ 48 caractères, numérateur/dénominateur normalisés
   ≤ 10¹²). NaN/infini (float, chaîne `"nan"`/`"inf"`, `Decimal`)
   refusés code `nan_or_infinite` ; float même fini refusé
   `non_exact_number` (`0.1` ≠ 1/10 : passer `"0.1"`). Notation
   scientifique et underscores refusés.
2. **Vitesse** : `speed = d(source)/d(timeline)`, strictement
   positive (`speed_non_positive` si ≤ 0 — gel et marche arrière sont
   d'autres contrats) et bornée [1/100, 100]
   (`speed_out_of_bounds`), bornes incluses acceptées.
3. **Keyframes monotones stricts** : `timeline_time` et `source_time`
   strictement croissants (`keyframes_not_monotonic`), premier
   keyframe à `timeline_time = 0` (`timeline_start_nonzero`, aucune
   extrapolation), 2..512 keyframes, temps ∈ [0, 86 400 s].
   Itération bornée : un générateur infini est refusé au plafond sans
   être consommé.
4. **Durée recalculée, incohérence refusée** : chaque segment doit
   vérifier exactement `Δsource = Δt × (v_i + v_{i+1}) / 2`, sinon
   `duration_incoherent` — **y compris deux erreurs qui se
   compensent sur le total** (+1 s puis −1 s : refusé au segment 0,
   test dédié). `timeline_duration`/`source_duration` sont toujours
   recalculées, jamais reprises d'une déclaration ; des durées
   déclarées fournies doivent les égaler exactement. Aucune tolérance
   d'arrondi.
5. **Évaluation exacte** : `speed_at(t)` (interpolation) et
   `source_at(t)` (intégrale quadratique à coefficients rationnels)
   rendent des `Fraction` ; hors [0, durée] = `out_of_range`.
   L'inverse `timeline_at(source)` n'est **pas** fourni : quadratique
   à résoudre, irrationnel en général (la monotonie garantit
   existence et unicité, pas une forme rationnelle).
6. **Pitch audio déclaré, jamais deviné** : `audio_pitch` obligatoire
   (`pitch_undeclared` si absent), liste fermée `preserve_pitch`
   (facteur exact 1), `follow_speed` (facteur = vitesse, exact par
   keyframe ; les demi-tons `12·log2(v)` sont irrationnels et ne sont
   pas calculés), `mute_audio` (facteur `None`). Un facteur pitch
   séparé qui pourrait contredire la courbe est refusé
   (`pitch_invalid`, seule la clé `mode` est admise).
   Avertissements dérivés non bloquants, à montrer en aperçu :
   `preserve_pitch_extreme_unverified` (vitesse hors [1/4, 4]),
   `pitch_shift_beyond_octave_declared` (follow hors [1/2, 2]).
7. **Aperçu obligatoire** : le contrat dérive les instants timeline à
   montrer — chaque keyframe **et le milieu de chaque segment** (là où
   la rampe est à mi-course). `authorize_apply` refuse sans reçu
   (`preview_absent`), si le reçu porte le hash d'une autre courbe
   (`preview_mismatch`), ou s'il manque un instant requis, milieu
   compris (`preview_incomplete`, instants manquants nommés). Un
   sur-échantillonnage (instants en plus, doublons) est toléré.
   `contract_hash` (sha256, JSON canonique à domaine séparé) lie
   keyframes, pitch, durées recalculées et instants d'aperçu :
   altérer un champ casse le hash, re-dérivé à chaque lecture
   (`contract_from_dict` strict : clés exactes, instants d'aperçu
   affaiblis refusés). Objets forgés sans `__post_init__`
   (`object.__new__`) revalidés au gate.

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.vitesse_ramp_sim.tests.test_vitesse_ramp_sim
........................................
Ran 40 tests in 0.022s
OK
```

40 tests : courbe exacte (vitesse constante, rampe 1x→3x trapèze,
multi-segments avec offset source, tiers exacts `speed_at(1)=5/9`,
monotonie stricte de `source_at` sur 33 échantillons, bornes vitesse
1/100 et 100 acceptées, aller-retour dict, hash déterministe et lié
au pitch, immutabilité), pitch (3 modes, facteurs/range exacts,
avertissements, absent/inconnu/contradictoire refusés), aperçu
(autorisation complète, sur-échantillonnage toléré, absent/incomplet
sans milieu/autre courbe refusés, contrat et reçu forgés refusés),
négatifs (NaN/infini float+chaîne+Decimal partout, float fini/bool/
`Decimal`/`"1e3"`/`"1_0"`/`"1/0"` refusés, rationnel hors borne,
vitesse 0/négative/hors borne, monotonie timeline et source égale et
décroissante, départ non nul, < 2 et > 512 keyframes, générateurs
infinis refusés sans consommation, durée incohérente simple **et à
erreurs compensées**, durées déclarées incohérentes, temps
négatifs/> 24 h, évaluation hors plage, 7 altérations `from_dict`),
garde anti-float sur toutes les sorties publiques.

Sortie de démonstration (rampe 1x→3x, `follow_speed`) :

```
hash sha256:0ab474d0ef921de5ce797b7c7ce26c878559dd8ce14bf524f768b30bc02262e8
timeline 4 source 8 segments ((Fraction(4, 1), Fraction(8, 1), Fraction(2, 1)),)
speed_at(1) 3/2 source_at(2) 3
pitch (Fraction(1, 1), Fraction(3, 1)) (Fraction(1, 1), Fraction(3, 1)) ('pitch_shift_beyond_octave_declared',)
preview (Fraction(0, 1), Fraction(2, 1), Fraction(4, 1))
sans apercu -> preview_absent
```

Passe critique (critic-loop) : deux failles trouvées et corrigées
avec tests de non-régression — itérables non bornés consommés
entièrement avant le contrôle de plafond (générateur infini =
boucle sans fin, côté keyframes et côté reçu), et reconstruction
O(n) de la liste des temps à chaque évaluation (remplacée par un
cache posé à la validation, bisect O(log n) ensuite). Angles revus
sans faille bloquante : exactitude (aucun float en sortie, prouvé),
sécurité (bornes anti-DoS, clés strictes, hash re-dérivé, objets
forgés), cohérence (contrôle par segment, pas seulement total).

## Non vérifiés (explicitement)

- **Rendu réel** : aucune image, aucune frame produite. Que le moteur
  (Craft/MLT/autre) suive la courbe, échantillonne la bonne frame
  source à chaque instant timeline et respecte les durées recalculées
  reste entièrement à prouver sur rendu.
- **Quantification frame/fps** : aucun fps déclaré dans ce contrat.
  Un keyframe à 1/3 s n'est pas aligné sur une grille 25 fps ;
  l'intégration devra déclarer le fps rationnel et la politique
  d'alignement/arrondi, qui pourra casser l'exactitude des durées si
  elle est implicite.
- **Inverse source→timeline** : non fourni (irrationnel en général) ;
  la précision de résolution du moteur et son effet sur la durée
  réelle ne sont pas vérifiés.
- **Audio réel** : `preserve_pitch`/`follow_speed` sont des
  déclarations. Qualité du time-stretch, artefacts, synchronisation
  A/V, comportement aux bornes 0,01x/100x : non testés, aucun moteur
  audio exercé. Le contrat ne sait pas non plus si le clip a une
  piste audio.
- **Aperçu vu** : le reçu prouve une déclaration d'instants montrés,
  copiable depuis le descripteur du contrat ; il ne prouve ni que des
  pixels ont été rendus, ni qu'un humain/une IA les a regardés.
  L'intégration devra lier l'autorisation à une livraison serveur
  enregistrée (cf. prototype `preview_contract_sim`) et à de vraies
  images avant/après.
- **Courbes non linéaires** (ease bézier, paliers, gel, marche
  arrière, vitesse négative) : hors périmètre, refusées ou non
  modélisées ; les ajouter exigera de re-prouver l'exactitude des
  durées pour chaque forme d'interpolation.
- Bornes [1/100, 100], 512 keyframes, 24 h : choix de prototype
  fail-closed, à valider contre les besoins produit réels.
- Aucun commit/push effectué ; intégration et branchement produit
  restent à décider par le coordinateur.
