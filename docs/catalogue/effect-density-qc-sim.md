# QC densité d'effets IA — prototype de contrat (sim)

Prototype de **logique pure, non câblé** : contrôle qualité *déclaratif*
de la densité d'effets déjà décrits dans un montage YourCut AI by
Quantum. Aucun média n'est analysé, aucun chemin n'est ouvert, aucune
modification, suppression ou correction automatique n'existe : la
sortie est une **proposition de revue humaine seulement**
(`applied=false`, `auto_correction=false`, toujours).

Code : `yourcut/catalogue/effect_density_qc_sim/` (`qc.py`,
`fixtures.py`, `__main__.py`, `tests/`). Aucun code produit ne
l'importe ; aucun statut de la matrice des 1 320 fonctionnalités n'est
promu par ce prototype.

## Contrat d'entrée (fail-closed)

Objet exact, champs fermés à chaque niveau :

| Champ | Règle |
|---|---|
| `schema` | exactement `yourcut.effect_density_qc.v1` |
| `review_only` | booléen exact `true`, obligatoire |
| `timeline_duration` | rationnel, dans (0, 86 400] secondes |
| `window` | rationnel > 0, ≤ durée du montage |
| `thresholds.max_simultaneous` | entier exact, 1..512 |
| `thresholds.max_starts_per_window` | entier exact, 1..512 |
| `thresholds.max_intensity_sum` | rationnel, dans (0, 512] |
| `thresholds.max_type_share` | rationnel, dans (0, 1] |
| `effects` | liste bornée à 512 effets, triée par `(start, effect_id)` |

Chaque effet : `effect_id` et `target_id` **opaques** (regex bornée,
jamais un chemin ni une URL), `type` dans la liste fermée (`blur`,
`glow`, `grain`, `vignette`, `color_grade`, `distortion`, `shake`,
`zoom_pulse`, `chromatic_aberration`, `sharpen`), `start`, `duration`,
`intensity` rationnels exacts.

Un rationnel est `{"numerator": …, "denominator": …}` : entiers exacts,
dénominateur dans [1, 1 000], fraction **réduite canonique**.
`duration > 0`, `start ≥ 0`, `start + duration ≤ timeline_duration`,
`intensity` dans (0, 1]. Intervalles semi-ouverts
`[start, start+duration)` : finir exactement quand un autre commence
n'est pas une simultanéité.

### Refus nommés (jamais devinés, jamais ignorés)

Chaque refus lève `EffectDensityQCError` avec un `.code` stable :
`unknown_field`, `missing_field`, `unknown_schema`,
`review_only_required`, `auto_correction_forbidden` (tout champ
`auto_fix`/`apply`/`delete`/…), `path_forbidden`, `secret_forbidden`,
`float_ambiguous` (tout flottant, même `1.0`, `NaN`, infini),
`boolean_disguised` (`true` à la place d'un entier),
`invalid_integer` (chaînes numériques, sous-classes déguisées),
`rational_not_reduced`, `unknown_effect_type`, `effects_unordered`,
`duplicate_effect_id`, `duplicate_effect` (même type, cible, début,
durée), `effect_out_of_timeline`, `effect_duration_invalid`,
`intensity_out_of_bounds`, `window_exceeds_timeline`,
`too_many_effects`, `payload_too_large` / `payload_too_deep` /
`string_too_long` (bornes anti-abus du balayage).

## Calculs exacts (aucun flottant, entrée ni sortie)

Tout est calculé en `Fraction` et rendu en rationnels
`{numerator, denominator}` :

- **Par type** (ordre de la liste fermée, types absents omis) : compte,
  durée cumulée (chevauchements comptés), durée d'union des
  intervalles, part = union / durée du montage.
- **Simultanéité maximale** : compte et somme d'intensités, par
  partition exacte du montage aux points critiques.
- **Densité fenêtre déclarée** : nombre maximal de *démarrages* dans
  une fenêtre semi-ouverte `[t, t+window)` ancrée sur un démarrage,
  plus l'ancre la plus dense et la densité globale (effets/seconde).
- **Pire segment** : compte maximal, puis somme d'intensités maximale,
  puis le plus tôt, puis le plus long — déterministe. Identifiants
  actifs bornés à 32, avec `effect_ids_total` et
  `effect_ids_truncated`.
- **Verdict calculé** contre les seuils *déclarés* (aucun seuil magique
  codé en dur) : `within_declared_limits` ou `review_required`.
  Violations : `simultaneity_exceeded`, `intensity_sum_exceeded`,
  `window_density_exceeded`, `type_share_exceeded` (égalité au seuil =
  pas de violation). Avertissements bornés : `near_declared_limit`
  (≥ 80 % du seuil sans le dépasser), `max_intensity_declared`,
  `no_effects_declared`.
- **Bornes et troncatures signalées** : violations, avertissements et
  suggestions de revue plafonnés à 32 chacun, avec `*_total` et
  `*_truncated`. Suggestions = codes de revue manuelle
  (`review_simultaneity`, …), jamais appliquées.
- **Idempotence et non-mutation** : l'entrée n'est jamais modifiée ;
  deux évaluations donnent des rapports égaux ; muter le dict de
  sortie ne contamine pas l'évaluation suivante.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.effect_density_qc_sim.tests.test_effect_density_qc -v
python3 -m py_compile yourcut/catalogue/effect_density_qc_sim/*.py \
  yourcut/catalogue/effect_density_qc_sim/tests/*.py
python3 -m yourcut.catalogue.effect_density_qc_sim
```

## Limites et non-vérifiés

- Déclaratif seulement : rien ne prouve que les effets décrits
  existent dans un vrai montage, ni leur rendu réel ; l'intensité est
  celle *déclarée* par l'appelant, pas une mesure.
- La densité de fenêtre compte les démarrages, pas les effets longs
  qui traversent la fenêtre sans y démarrer (choix explicite).
- Un payload déjà parsé en `dict` ne permet pas de détecter des clés
  JSON dupliquées en amont.
- Aucun branchement produit, aucun MCP (le MCP Quantum unique reste la
  toute dernière étape), aucune interface, aucun appareil réel testé.
- Les seuils sont déclarés par l'appelant : le verdict dit
  « conforme aux seuils déclarés », jamais « bon montage ».
