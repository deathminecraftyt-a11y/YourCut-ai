# Contrat rapport QA loudness — prototype pur (qa_loudness_sim)

Zone exclusive : `yourcut/catalogue/qa_loudness_sim/` (code + tests) et ce
document. Aucun commit/push, aucun branchement MCP (dernier), aucune
modification de `yourcut/qa/analyze.py` ni de la matrice.

## Contexte

Loudness mesuré localement : −13,97 LUFS. Mais `qa_report` ne mesure rien
de prouvé côté IA : l'id 553 du catalogue 1320 (« Mesure LUFS ») est
rétrogradé « planifié ». (Écart constaté à la lecture : `MATRICE-1320.md`
affiche encore `disponible_prouvee_ia` pour 553 — hors zone, non corrigé
ici, à réaligner par l'intégrateur.)

Ce prototype ne mesure aucun fichier. Il définit le contrat honnête qu'un
futur rapport devra respecter pour qu'une IA ne présente jamais « pas
mesuré » comme « conforme ».

## Contrat (`yourcut.qa-loudness/1`)

Entrées de `build_report(measurements, thresholds)` :

- **Mesures déclarées** : `integrated_lufs`, `momentary_max_lufs`,
  `true_peak_dbtp`, `lra_lu` (mêmes noms que `yourcut/qa/analyze.py`),
  chacune un nombre fini ou `None` = absent.
- **Méthode déclarée obligatoire**, ensemble fermé : `bs1770-4`,
  `ebu_r128`, `ffmpeg_loudnorm`, `reference_synthetique`. Ce module
  n'implémente ni BS.1770 ni EBU R128 : il exige seulement la déclaration.
- **Unités déclarées obligatoires et exactes** : LUFS / LUFS / dBTP / LU.
- **Seuils plateforme en paramètres, aucune vérité inventée** :
  `platform` (étiquette libre non vide), `integrated_target_lufs`,
  `integrated_tolerance_lu`, `true_peak_max_dbtp` requis sans défaut ;
  `momentary_max_lufs`, `lra_max_lu` optionnels (`None` = critère
  `non_evalue`, jamais conforme).

Statuts de sortie, distincts et non confondables :

| Statut | Sens |
|---|---|
| `conforme` | mesures requises présentes et dans les seuils fournis |
| `non_conforme` | un échec mesuré est prouvé (domine même si une autre mesure manque) |
| `partiellement_mesure` | aucune mesure requise en échec, mais au moins un critère évalué non mesuré |
| `non_mesure` | aucune mesure : conformité impossible à affirmer |

Refus fail-closed (`LoudnessContractError`) : NaN/Inf/booléen/chaîne
(corrompu ≠ absent), méthode absente/inconnue, unités absentes/fausses,
valeurs hors bornes physiques dures (intégré/momentané [−80, 10] LUFS,
true peak [−80, 12] dBTP, LRA [0, 60] LU), champ inconnu, seuil requis
absent, étiquette plateforme vide.

Le rapport inclut `suggested_gain_db` (seulement si l'intégré est mesuré),
`projected_true_peak_dbtp` et `gain_would_exceed_true_peak` : proposer un
gain qui ferait dépasser le true peak est signalé, pas caché.

`assert_report_honest(report)` re-vérifie un rapport reçu d'ailleurs et
refuse : `conforme` avec mesure requise absente, critère `conforme` sans
mesure, `conforme` avec critère en échec/non mesuré, NaN dans les
mesures, `non_mesure` alors que des mesures existent.

## Calculs de référence synthétiques

`reference_measurements(samples, sample_rate)` — logique pure, mono,
échantillons normalisés [−1, 1], plafond 4 800 000 échantillons :

- intégré = RMS non pondéré `10·log10(moyenne des carrés)` — **pas** de
  pondération K ni de gating BS.1770, donc pas comparable tel quel à un
  LUFS plateforme ; la méthode déclarée `reference_synthetique` le dit.
- momentané max = max des fenêtres 400 ms non chevauchantes.
- « true peak » = pic échantillon sans sur-échantillonnage (sous-estime
  le pic inter-échantillon).
- LRA = percentiles 95−10 des fenêtres 3 s non chevauchantes, `None` si
  moins de 2 fenêtres pleines (< 6 s).
- silence = `None` partout (jamais un faux nombre fini) → rapport
  `non_mesure`.

Valeurs prouvées par les tests : sinus amplitude 1 → intégré −3,01,
momentané −3,01, pic 0,0 ; amplitude 0,5 → −6,02 dB de moins ; deux
niveaux (3 s ampl. 1 + 3 s ampl. 0,1) → LRA ≈ 17 LU ; passage fort de
0,4 s capté par le momentané.

## Preuves

```
python3 -m unittest yourcut.catalogue.qa_loudness_sim.test_contract -v
Ran 34 tests in 0.254s
OK
```

(pytest absent de l'environnement : tests en `unittest`, compatibles
pytest.) Couverture : verdicts et bords de tolérance inclus/exclus,
−13,97 LUFS jugé uniquement contre paramètres fournis, absence totale/
partielle jamais conforme, échec mesuré dominant l'absence, seuil
optionnel absent = `non_evalue`, gain projeté dépassant le true peak,
refus NaN/Inf/bool/chaîne/méthode/unités/bornes/champ inconnu/seuil
absent, rapports forgés refusés, références synthétiques ci-dessus,
entrées non mutées.

## Non vérifiés (explicitement)

- **Mesure réelle d'un fichier** : aucune ; ni ffmpeg/loudnorm, ni
  BS.1770/EBU R128 implémentés ou comparés à un outil de référence.
- **Seuils des vraies plateformes** : aucun connu ni affirmé ; tous les
  seuils des tests sont des paramètres d'exemple de l'appelant.
- Écart entre RMS synthétique et LUFS pondéré K sur signal réel : non
  mesuré. True peak inter-échantillon : non calculé.
- Branchement à `qa_report`/MCP : non fait (MCP en dernier, hors zone).
- Statut id 553 dans `MATRICE-1320.md` : toujours `disponible_prouvee_ia`
  à la lecture, réalignement hors zone.

## Critic-loop (passe adversariale)

- Échec mesuré + mesure absente : le statut initial
  `partiellement_mesure` masquait l'échec prouvé → corrigé,
  `non_conforme` domine, `missing_required` reste listé (testé).
- LRA annoncé « None si < 3 s » alors que 2 fenêtres pleines (6 s) sont
  exigées → documentation corrigée dans le code et ici.
- Fenêtres momentané/LRA non chevauchantes : un passage fort à cheval
  sur deux fenêtres peut être sous-estimé — limite assumée du prototype,
  déclarée ci-dessus ; un vrai mesureur devra chevaucher (hop ≤ 100 ms).
- `assert_report_honest` ne revérifie pas les seuils contre les mesures
  (cohérence statut/mesures/critères seulement) : un rapport forgé
  cohérent mais aux seuils mensongers passerait — limite assumée, les
  seuils restent des paramètres à sourcer côté intégration.
