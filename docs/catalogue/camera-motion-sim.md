# Analyse mouvement caméra IA — prototype pur « contrat » (simulation)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/camera_motion_sim/`
(`contract.py`, `__init__.py`, `__main__.py`, tests) + ce document.
Aucun commit/push, aucun moteur touché, aucun MCP, aucun statut de la
matrice 1320 promu. Contexte catalogue 1320 : ce lot fige le contrat
d'une analyse de mouvement caméra **déclarative** — l'hôte décrit des
segments déjà analysés, ce module valide et calcule. Il n'analyse aucun
pixel, ne stabilise rien, ne corrige rien : la sortie est une
**proposition de revue seulement** (`applied: false` toujours).

Périmètre voisin distinct : stabilisation (`stabilisation_sim`), horizon
(`horizon_stabilize_sim`), tracking/masque, reframe, composition,
analyse de scènes. Ici : ni détection, ni trajectoire par image, ni
correction — seulement la déclaration segmentée et ses statistiques.

## Verdict

Contrat simulé complet et testé en logique pure : types fermés
pan/tilt/roll/dolly/zoom/shake, amplitudes/vitesses rationnelles exactes
bornées par type, confiance déclarée, segments ordonnés sans
chevauchement, refus fail-closed nommés, calculs exacts (`Fraction`,
aucun flottant en sortie), avertissements/actions bornés avec troncature
signalée, idempotence et non-mutation prouvées. **49 tests verts**,
voisin `horizon_stabilize_sim` relancé 54/54 sans régression, fuzz de
mutations hostiles 3000 essais sans crash (après correction critic-loop,
voir Preuves). Aucun média réel : voir « Non vérifié ».

## 1. Entrée (`validate_request`, `analyze_camera_motion`)

Requête canonique `yourcut.camera-motion-sim/1` :
`{schema, duration_ms, segments[], shake_speed_threshold?,
low_confidence_threshold?}`. Chaque segment :
`{id, type, start_ms, end_ms, direction, amplitude, speed, confidence}`,
les trois derniers en rationnels `{num, den}` entiers. Rapport de
validation `{ok, errors[{code, where}], errors_total,
errors_truncated}` (plafond 64 erreurs listées) ; `analyze_camera_motion`
lève `ContractError` avec le code du premier refus.

Sémantique déclarée (à confirmer contre l'analyseur réel) : `amplitude`
= déplacement total du segment (degrés pan/tilt/roll, mètres dolly,
ratio zoom), sauf shake où c'est l'écart pic ; `speed` = vitesse pic
déclarée dans l'unité/seconde du type ; `confidence` ∈ [0,1] déclarée
par l'hôte, jamais recalculée.

- **Types et directions fermés** : pan `left|right`, tilt `up|down`,
  roll `clockwise|counterclockwise`, dolly/zoom `in|out`, shake `multi`
  (`motion_type_unknown`, `direction_invalid_for_type`). Pas de type
  `static` en v1 et `segments` vide refusé (`segments_empty`) : l'hôte
  doit déclarer, un plan fixe n'est pas représentable (limite assumée).
- **Bornes** : `duration_ms` 1–3 600 000 (1 h), 1–512 segments,
  amplitude ∈ (0, borne] et vitesse ∈ (0, borne] par type — amplitude :
  pan/tilt 180°, roll 90°, dolly 100 m, zoom ratio 8, shake 15° ;
  vitesse : pan/tilt 120°/s, roll 90°/s, dolly 10 m/s, zoom 4/s,
  shake 60°/s (`amplitude_out_of_bounds`, `speed_out_of_bounds`,
  `confidence_out_of_bounds`, bornes incluses acceptées).
- **Rationnels stricts** : `den` 1–10⁶, |`num`| ≤ 10⁹
  (`rational_invalid`, `rational_out_of_bounds`) ; forme non réduite
  acceptée, sortie toujours réduite (`2/2` → `1/1`).
- **Ambiguïtés refusées partout** (scan préalable itératif, budget
  20 000 nœuds, profondeur 6) : flottants même `1.0`/NaN/Inf
  (`float_not_allowed`), booléens déguisés (`boolean_not_allowed`,
  aucun champ booléen n'existe en entrée), `null_not_allowed`, tuples/
  sets/bytes (`non_plain_type`), entiers > 10¹²
  (`integer_out_of_bounds`), cycles (`cyclic_input`), clés non-chaînes
  (`field_name_invalid`), chaînes > 128 (`string_too_long`).
- **Aucun chemin libre, aucune correction auto, aucun secret** : clés
  `path`/`file_path`/`url`/`source`… → `path_field_forbidden` ;
  `auto_correct`/`autoStabilize`/`apply`/`correction`… →
  `auto_correction_forbidden` ; `token`/`api_key`… →
  `secret_field_forbidden` (normalisation casse/séparateurs) ; valeurs
  d'allure chemin (`/`, `\`, `~`, `C:`) → `path_value_forbidden`.
  Champs inconnus refusés à tous les niveaux (`unknown_field`), champs
  manquants `segment_field_missing`. Les erreurs ne ré-échoent jamais
  une clé d'allure chemin (`<field>` à la place).
- **Segments** : `id` `[A-Za-z0-9][A-Za-z0-9_-]{0,63}` unique
  (`segment_id_invalid`, `duplicate_segment_id`), temps entiers
  `0 ≤ start < end ≤ duration_ms` (`segment_time_invalid`,
  `segment_duration_invalid`, `segment_out_of_duration`), ordonnés par
  début (`segments_not_ordered`), sans chevauchement — adjacence
  acceptée (`segment_overlap`), doublon même type/temps/direction
  (`duplicate_segment`). Conséquence v1 : pan+tilt simultanés refusés,
  les mouvements combinés doivent être segmentés séquentiellement.
- **Cohérence physique** : hors shake, vitesse pic déclarée < moyenne
  amplitude/durée = déclaration impossible →
  `declared_speed_below_mean` (égalité acceptée ; shake exempté, son
  amplitude est un pic, pas un trajet).
- Seuils optionnels bornés : `shake_speed_threshold` ∈ (0, 60] défaut
  10°/s, `low_confidence_threshold` ∈ [0,1] défaut 1/2
  (`shake_threshold_out_of_bounds`,
  `low_confidence_threshold_out_of_bounds`).

## 2. Calculs exacts et verdict

Sortie `yourcut.camera-motion-sim-result/1`, rationnels en chaînes
réduites `"p/q"`, aucun flottant. Exemple épinglé par test : pan 30°
(0–2 s) + pan inverse 10° (2–4 s) + shake 3/2° à 15°/s confiance 2/5
(5–6 s) + zoom 1/2 (6–10 s), durée 10 s → couverture `9/10`, trou
unique 1000 ms, durées par type pan 4000/shake 1000/zoom 4000 ms.

- Couverture : `covered_ms`, `uncovered_ms`, `coverage_ratio`,
  `gap_count`/`largest_gap_ms` (trous de tête, internes et de queue).
- Par type : `duration_by_type_ms`, `count_by_type`, amplitude brute
  (somme) et nette signée (right/up/clockwise/in positifs ; shake net
  `null`, pas de signe), unités déclarées. Vitesse **par type
  uniquement** (`speed_by_type` : max et médiane exactes, `null` si
  aucun segment) — aucun agrégat inter-types, les unités diffèrent.
  Médiane paire = moyenne exacte des deux centraux (pan 20 et 10 →
  `15/1` ; confiance médiane `17/20`).
- Shake au-delà du seuil (strictement `>`, égalité non comptée) :
  nombre, durée totale, ids listés plafonnés à 128 +
  `above_segment_ids_truncated`. Idem confiance basse (`<` seuil,
  `low_count` inclut les confiances nulles) et changements de
  direction.
- Changements de direction : segments consécutifs même type, direction
  opposée (shake exclu, type différent exclu), avec `gap_ms` ;
  retournement rapide si trou < 250 ms.
- Avertissements bornés (64 listés, `warnings_total`,
  `warnings_truncated`), codes fermés : `zero_confidence_segment`
  (toujours, même seuil 0), `low_confidence_segment`,
  `shake_above_threshold`, `speed_near_bound`/`amplitude_near_bound`
  (≥ 90 % de la borne), `speed_spike_ratio_high` (pic > 4× moyenne),
  `rapid_direction_reversal`, `long_uncovered_gap` (> 10 s),
  `coverage_low` (< 1/2).
- Verdict calculé, fermé : `excessive_shake_review` si shake au-delà du
  seuil couvrant ≥ 1/4 du temps couvert **ou** un shake ≥ 2× le seuil ;
  sinon `review_recommended` si au moins un avertissement ; sinon
  `no_review_flag`.
- Proposition `proposal {kind: "review_only", applied: false,
  auto_correction: false, actions[], actions_total,
  actions_truncated}` (64 actions listées) : `review_shake_segment`,
  `confirm_segment_declaration`, `review_direction_reversal`,
  `review_extreme_motion_segment`, `confirm_uncovered_intervals`, ou
  `no_action_proposed`. Aucune action de stabilisation/correction
  n'existe dans le vocabulaire. Les actions sont dérivées de la liste
  complète des avertissements : `actions_total` peut dépasser les
  avertissements visibles quand ceux-ci sont tronqués (totaux toujours
  signalés des deux côtés).
- Résumés par segment (≤ 512, bornés par construction) avec
  `mean_speed` exacte (`null` pour shake). `proposal_hash` SHA-256 du
  JSON canonique : stable, insensible à l'ordre des clés d'entrée,
  sensible à tout changement de déclaration. Fonction pure :
  idempotente, entrée jamais mutée, sortie indépendante (prouvé par
  test avec mutation de la sortie).

## Preuves exactes

```
$ python3 -m unittest yourcut.catalogue.camera_motion_sim.test_camera_motion_sim
Ran 49 tests in 0.139s — OK
$ python3 -m unittest yourcut.catalogue.horizon_stabilize_sim.test_horizon_stabilize_sim
Ran 54 tests in 0.041s — OK (voisin, aucune régression)
$ python3 -m py_compile contract.py __init__.py __main__.py test_*.py
COMPILE_OK ; NO_IO_NO_ENGINE (aucun import os/sys/subprocess/socket,
aucun open(), aucun FFmpeg/MCP dans contract.py)
$ python3 -m yourcut.catalogue.camera_motion_sim
verdict review_recommended, applied false, actions
[confirm_segment_declaration shake-1, review_shake_segment shake-1]
$ fuzz mutations hostiles (graine 20261221, 3000 essais, 1–3 corruptions)
crashes = 0
$ perf : 512 segments shake, 20 analyses = 748 ms au total
```

Couverture : nominal exact (12), verdicts/seuils/médianes/directions
(15), troncatures (2), refus hostiles (20). Passe critique
adversariale après le premier run vert (46/46) : 1 faille confirmée
par exécution puis corrigée fail-closed avec tests de non-régression —
`type` en liste/dict crashait (`TypeError` non-hashable dans le lookup
des directions) ; sondes ajoutées : permutation des clés (hash
identique), sous-objet partagé non confondu avec un cycle. Angles
revus sans faille : cycles, profondeur, entiers géants, clés
non-chaînes/d'allure chemin non ré-échoées, bornes incluses, égalités
de seuils, trous de tête/queue, performance au plafond de segments.

## Non vérifié (analyse réelle)

- Aucun analyseur réel branché : segments, amplitudes, vitesses et
  confiances sont des déclarations simulées ; précision d'un détecteur
  de mouvement, calibration des confiances et des seuils (10°/s, 1/2,
  90 %, 4×, 250 ms, bornes par type) non évaluées sur de vraies vidéos
  ni validées par Nlox sur appareil.
- Sémantique à confirmer contre l'hôte réel : amplitude = déplacement
  total (pic pour shake), vitesse = pic déclaré, ratio zoom et mètres
  dolly sans échelle de scène ; un hôte déclarant une vitesse moyenne
  au lieu du pic passerait la cohérence mais fausserait les médianes.
- V1 séquentielle : mouvements simultanés (pan+tilt), plan fixe
  (`static`), trajectoires par image, rolling-shutter et interpolation
  entre segments hors périmètre ; chevauchement = refus, pas fusion.
- Aucune application : la proposition de revue n'est consommée par
  aucun moteur ni MCP (branchement MCP = toute dernière étape, hors
  lot) ; aucun statut de la matrice 1320 n'est promu par ce prototype.
