# Contrat QC dynamique loudness par segments — prototype pur (loudness_dynamics_qc_sim)

Zone exclusive : `yourcut/catalogue/loudness_dynamics_qc_sim/` (code +
tests) et ce document. Aucun commit/push, aucun branchement MCP (en
toute dernière étape seulement), aucun code existant modifié, aucun
statut de la matrice 1320 promu.

## Ce que c'est / ce que ce n'est pas

QC **déclaratif** de la dynamique loudness : l'appelant fournit des
segments déjà mesurés ailleurs (LUFS court terme + crête déclarés, ou
silence déclaré explicitement), le module vérifie le contrat, calcule
écarts entre segments, sauts aux raccords, durée hors plage cible et un
verdict, puis rend une **proposition de revue humaine seulement**
(`appliquee: false`, toujours).

Ce n'est **pas** : une mesure d'audio (aucun fichier lu, aucun chemin
accepté), une normalisation, une correction automatique (aucun gain
calculé ni proposé), un loudness intégré (la moyenne pondérée est
arithmétique et son champ le dit : `..._pas_un_integre`), une preuve
BS.1770/EBU R128 (la fenêtre « court terme » des segments déclarés
n'est ni vérifiée ni recalculée).

Distinct des zones voisines : `qa_loudness_sim` juge un rapport global
intégré/crête/LRA ; `audio_meter_ducking_sim` et `audio_analyze_sim`
couvrent meter/ducking et analyse ; ici, uniquement la dynamique
**entre segments déclarés**.

## Contrat (`yourcut.loudness-dynamics-qc.v1`)

Entrée de `build_review(request)` — champs exacts, aucun inconnu :

- `schema` exact, `duration_ms` entier [1, 86 400 000] (24 h).
- `target` : `target_lufs` [−60, 0], `tolerance_lu` [0, 20],
  `max_adjacent_jump_lu` [0, 40], `max_true_peak_dbtp` [−20, 12].
  Seuils = paramètres de l'appelant, aucune vérité plateforme inventée.
- `segments` : 1 à 512, ordonnés, non chevauchants, dans la durée.
  Chacun : `id` (`[A-Za-z0-9][A-Za-z0-9_-]{0,63}`, unique),
  `start_ms`/`end_ms` entiers (`end > start`), `kind` =
  `mesure` | `silence`, `short_term_lufs`, `true_peak_dbtp`.
  - `mesure` : LUFS [−80, 10] et crête [−80, 12] dBTP requis.
  - `silence` : les deux valeurs doivent être `None` explicites.
    Une mesure sans valeur est refusée (`mesure_absente_non_declaree`) :
    l'absence ne se déguise pas en silence, ni l'inverse.
- **Rationnels exacts** : `int`, `Fraction`, chaîne décimale bornée
  (`-17.5`, 3 décimales max) ou fraction (`-35/2`). `float` refusé
  (`flottant_ambigu`), booléen déguisé refusé (`booleen_deguise`),
  virgule/exposant/espace refusés (`rationnel_invalide`). Sorties
  rationnelles en chaînes `num/den` réduites, jamais en flottant.

Refus nommés (`LoudnessDynamicsContractError.code`, fail-closed) :
`champ_inconnu`, `champ_manquant`, `chemin_interdit` (clé ou valeur
ressemblant à un chemin/URL/fichier audio, en profondeur),
`correction_automatique_interdite` (`normalize`, `gain_db`, `apply`,
`loudnorm`… où qu'ils apparaissent), `segments_chevauchants`,
`segments_non_ordonnes`, `segment_duplique`, `segment_hors_duree`,
`mesure_incoherente` (dont crête > 6 dB sous le LUFS du même segment),
`valeur_hors_bornes`, `trop_de_segments`, `structure_trop_grande`
(profondeur/nœuds bornés avant tout parcours), `schema_invalide`,
`type_invalide`, `id_invalide`, `kind_invalide`, `segments_vides`.

## Calculs exacts (Fraction, aucun arrondi)

- Couverture : couvert / non couvert / mesuré / silence déclaré (ms +
  ratio exact). Un trou non déclaré empêche `conforme`.
- Statistiques mesurées : min/max LUFS (+ segment, égalité = le plus
  tôt), **médiane pondérée par la durée** (tri LUFS croissant, première
  valeur dont la durée cumulée atteint la moitié de la durée mesurée),
  moyenne arithmétique pondérée par la durée (pas un intégré), étendue,
  crête max (+ segment).
- Transitions entre segments consécutifs : contiguïté, trou, delta LU
  exact (ou `null` si un silence est impliqué). **Saut de raccord** =
  écart entre deux segments mesurés consécutifs **contigus** seulement ;
  un écart par-dessus un trou/silence est rapporté et averti, pas jugé.
  Pire saut rapporté avec ses deux segments.
- Hors plage cible `[cible − tolérance, cible + tolérance]` (bornes
  incluses) : durée, ratio exact de la durée mesurée, ids.
- 4 critères (`couverture`, `plage_cible`, `sauts_raccords`,
  `crete_max`) → verdict calculé : `non_conforme` (un échec prouvé
  domine tout, même une couverture partielle), `non_mesure` (silence
  seul, jamais conforme), `partiellement_mesure` (trou non couvert sans
  échec prouvé), `conforme`. Sauts sans aucun raccord mesuré =
  critère `non_evalue` + avertissement, pas un faux conforme de critère.
- Avertissements bornés : durée non couverte, silence déclaré présent,
  segments mesurés < 3 s, > 60 s (granularité), écart non contigu,
  aucun raccord mesuré.
- **Troncatures signalées** : transitions ≤ 100, ids hors plage ≤ 50,
  avertissements ≤ 20, actions proposées ≤ 50 — chacune avec total et
  drapeau `tronque(s)`. Jamais de coupe silencieuse.
- Proposition : actions de relecture par segment/raccord fautif,
  `type: revue_humaine_seulement`, `appliquee: false`, aucun gain.
- Pureté : non-mutation de l'entrée, idempotence (même entrée → même
  sortie), testées.

`assert_review_honest(report)` re-vérifie un rapport reçu d'ailleurs :
les 4 critères exacts une fois chacun, verdict cohérent (échec masqué,
`conforme` sans mesures ou avec critère partiel/en échec, `non_mesure`
avec mesures → `verdict_forge`), proposition non appliquée. Cohérence
seulement : les mesures d'origine ne sont pas revérifiées.

## Preuves

```
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.loudness_dynamics_qc_sim.test_contract -v
Ran 31 tests in 0.073s
OK
python3 -m py_compile yourcut/catalogue/loudness_dynamics_qc_sim/*.py   # OK
python3 -m yourcut.catalogue.loudness_dynamics_qc_sim                  # démo synthétique JSON
```

Démo : intro −17,5 LUFS, silence déclaré 2 s, refrain −11 LUFS/crête
−0,5 → `non_conforme` (hors plage 6 000 ms = 3/5 de la durée mesurée,
crête au-dessus du plafond −1), sauts `non_evalue` (silence entre les
mesures), proposition de relecture non appliquée.

Couverture tests : verdicts et domination de l'échec, bornes de plage
incluses, saut exactement au seuil vs 6,001 LU, silence seul/partiel,
écart non contigu non jugé, médiane/moyenne pondérées exactes
(−44/3), rationnels fraction/`Fraction`, idempotence/non-mutation,
troncatures signalées (150 segments), refus nommés ci-dessus,
rapports forgés.

## Critic-loop (passe adversariale, failles prouvées puis corrigées)

1. Égalité LUFS max : le segment rapporté était le **dernier** (tri),
   incohérent avec la crête max (le plus tôt) → corrigé, égalité =
   segment le plus tôt partout, testé.
2. Rapport forgé avec **un seul critère** `conforme` accepté par
   `assert_review_honest` → corrigé : les 4 critères exacts exigés,
   testé.
3. Structure imbriquée profonde → `RecursionError` non nommée dans le
   scan récursif → corrigé : profondeur ≤ 8 et ≤ 10 000 nœuds,
   refus `structure_trop_grande`, testé.
4. Erreur d'attente dans un test (6,001 LU écrit 7,001) : le code avait
   raison, test corrigé — preuve que les calculs sont exacts au
   millième.

Limites assumées : un seul segment mesuré couvrant tout peut être
`conforme` avec avertissements (granularité de l'appelant, dynamique
interne invisible par construction) ; la marge d'incohérence crête/LUFS
(6 dB) est un choix de contrat documenté, pas une norme ;
`assert_review_honest` ne revérifie ni seuils ni mesures d'origine.

## Non vérifiés (explicitement)

- Aucun audio réel mesuré, aucune comparaison BS.1770/EBU R128/ffmpeg,
  aucun seuil de vraie plateforme affirmé.
- Aucun branchement produit/MCP (MCP en dernier), aucune UI, aucun
  statut matrice promu, aucun commit/push.
- Comportement sur segments produits par un vrai mesureur : non testé,
  les entrées de test sont déclarées/synthétiques.
