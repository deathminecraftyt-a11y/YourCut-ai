# Contrat détection scènes/silences — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/scenes_silences_sim/`
(code + tests + fixtures) et ce document. Aucun commit/push, aucun
`craft/` touché, aucun outil MCP exposé (le MCP reste la dernière
étape), aucun moteur exécuté.

Contexte catalogue 1320 : #619 détection des silences, #620
suppression automatique des silences (proposition seulement), #623
détection des scènes — moteurs locaux existants
(`yourcut/engines/scenes/` PySceneDetect BSD-3 en sidecar + repli
FFmpeg, `yourcut/engines/silences/` FFmpeg `silencedetect`), non
exposés à l'IA. Ce prototype définit **le contrat** avant branchement :
ce qu'une IA demande, ce qu'elle reçoit, et la porte qui empêche
toute application sans plan approuvé. Il ne remplace ni ne modifie
les moteurs.

## Principe : asset_id seulement, signaux synthétiques, rien d'appliqué

- Entrée (`yourcut.scenes-silences/1`) : `asset_id` opaque
  (`[A-Za-z0-9._-]`, ≤ 128 car., jamais un chemin/URL — clés
  `path`/`url` refusées par schéma fermé), `duration_s`, seuils
  déclarés, et signaux synthétiques `frame_scores` [t, score] /
  `audio_levels_db` [t, dB] (≤ 20 000 échantillons chacun, temps
  strictement croissants dans [0, durée]). Aucun média lu.
- Sortie (`yourcut.scenes-silences-result/1`) : segments validés
  `{kind: scene|silence, start_s, end_s, confidence}`, seuils
  réémis, compteurs, `simulated: true`, `applied: false`.
- Proposition (`yourcut.cut-proposal/1`) : coupes de silence
  réduites d'un `pad_s` par côté, points de division de scène,
  `keep_segments` complémentaires, silences trop courts listés en
  `skipped` avec raison. `status: pending_approval`,
  `applied: false`, `requires_approved_plan: true`,
  `proposal_id` = SHA-256 tronqué du contenu canonique
  (déterministe).
- Application : `apply_cut_proposal` refuse (`plan_not_approved` /
  `plan_mismatch`) sans plan `yourcut.approved-plan/1` avec
  `approved: true` visant exactement ce `proposal_id` et cet
  `asset_id`. Même approuvé, le prototype ne modifie rien : il
  décrit les opérations (`remove_range`, `split_at`) avec
  `applied: false`, `simulated: true`. Une proposition modifiée
  est refusée (`proposal_tampered`) et une proposition forgée avec
  id recalculé mais coupes hors bornes/chevauchantes aussi
  (`proposal_invalid`, revalidation du contenu).

## Seuils typés bornés (aucun défaut implicite)

Dataclasses gelées `SceneThresholds` / `SilenceThresholds`, validées
à la construction ; tout seuil absent ou hors bornes refuse toute la
demande.

| Seuil | Bornes |
|---|---|
| `scene.method` | ensemble fermé `content` / `adaptive` / `threshold` |
| `scene.threshold` | par méthode : content [1, 100], adaptive [0,5, 20], threshold [1, 255] |
| `scene.min_scene_len_s` | [0,1, 120] et ≤ durée |
| `silence.noise_db` | [−90, −1] |
| `silence.min_silence_s` | [0,05, 120] et ≤ durée |
| `confidence_min` | [0, 1] |
| options proposition `pad_s` / `min_cut_s` | [0, 5] / [0,05, 60] |
| `duration_s` | (0, 43 200] — négative/nulle refusée |

Bornes de seuil **simulées** (ordres de grandeur PySceneDetect /
`silencedetect`), à confirmer contre les moteurs réels.

## Segments et confiance

- `validate_segments` (réutilisable pour ingérer une sortie moteur) :
  monotones et **sans chevauchement au sein d'un même type**,
  adjacence autorisée, bornés par [0, durée], durée strictement
  positive, confiance ∈ [0, 1]. Un silence peut recouvrir une scène
  (types différents) : ce n'est pas un chevauchement invalide.
- Détection simulée déterministe : coupe de scène si score ≥ seuil,
  à ≥ `min_scene_len_s` de la précédente et de la fin ; les scènes
  partitionnent [0, durée]. Silence = suite d'échantillons
  ≤ `noise_db` en maintien d'échantillon (valeur valable jusqu'au
  suivant, le dernier jusqu'à la fin) d'au moins `min_silence_s`.
- Confiances **simulées, non calibrées** : scène
  `score/(score+seuil)` (0,5 au seuil ; première scène 1,0 par
  convention d'ouverture) ; silence `0,5 + marge_dB/40 + bonus
  durée ≤ 0,2`, plafonnée à 0,99. `confidence_min` écarte coupes et
  silences en dessous (comptés dans `dropped_below_confidence` ;
  une coupe écartée ne bloque pas les suivantes).

## Refus fail-closed (codes stables)

`nan_or_inf` (NaN/±Inf partout : durée, seuils, signaux, confiance),
`threshold_out_of_bounds`, `threshold_invalid` (booléen, chaîne,
clé manquante), `scene_method_unknown`, `duration_invalid`
(négative, nulle, > 12 h), `asset_id_invalid` (chemin, URL, `..`,
saut de ligne final), `unknown_keys`, `schema_invalid`,
`signal_invalid` / `signal_not_monotone`, `segments_overlap`,
`segments_not_monotone`, `segment_duration_invalid`,
`segment_out_of_bounds`, `confidence_out_of_bounds`,
`plan_not_approved`, `plan_mismatch`, `proposal_tampered`,
`proposal_invalid`, `result_invalid`.

## Fixture déterministe

`fixtures.py` : 20 s, coupes à 5 s/12 s (pic 5,4 s écarté par
`min_scene_len_s`, pic 19,6 s écarté car dernière scène trop
courte), silences [2, 4] et [14, 17] (creux [8, 8,4] écarté par
`min_silence_s`), attendus calculés à la main (confiances 0,666667 /
0,75 / 0,95 / 0,825). Proposition pad 0,25 : coupes [2,25, 3,75] et
[14,25, 16,75], divisions [5, 12], keep [0, 2,25] / [3,75, 14,25] /
[16,75, 20].

## Preuves (2026-12-21)

```
python3 -m unittest yourcut.catalogue.scenes_silences_sim.test_contract -v
Ran 21 tests in 0.009s — OK
```

21 tests : fixture exacte et déterminisme, partition des scènes,
filtre confiance, silence jusqu'à la fin, égalité aux seuils,
proposition jamais appliquée + id déterministe, silence court
sauté, porte d'approbation (7 plans invalides refusés), plan
approuvé toujours simulé, proposition altérée et forgée refusées,
et négatifs (NaN/Inf × 6 emplacements, seuils hors bornes × 8 +
méthode, durée négative/nulle/−0,0, asset_id chemin/URL, schéma,
signal non monotone, segments chevauchants/non monotones/durée
négative/hors bornes/confiance). Résultat fixture : 745 octets JSON.

Passe critique (critic-loop) : 4 failles trouvées et corrigées avec
tests — `asset_id` « abc\n » accepté par `$` de regex (→
`fullmatch`), méthode non-texte non hachable (crash → refus propre),
proposition forgée à id recalculé (→ revalidation du contenu),
tri de clés inconnues de types mixtes.

## Non vérifiés / limites assumées

- **Moteurs réels non exécutés ici** : ni PySceneDetect ni FFmpeg
  `silencedetect` ; correspondance des seuils/bornes et de la
  sémantique (maintien d'échantillon vs fenêtres réelles) à prouver
  en branchant `yourcut/engines/scenes/` et `.../silences/`.
- **Précision non mesurée** : aucun média réel, confiances non
  calibrées ; la première scène à confiance 1,0 est une convention,
  pas une détection.
- Signaux denses supposés : un échantillonnage clairsemé
  surestimerait les silences en maintien d'échantillon.
- Plan approuvé : forme simulée seulement ; la vraie approbation
  (qui approuve, journal, undo, ripple-delete) reste au chantier
  plan approuvé / pipeline (#620), et l'exposition MCP en dernier.
- Aucun commit/push effectué (zone exclusive, intégration par le
  coordinateur).
