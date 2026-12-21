# QC déclaratif des transitions — prototype logique pure

> Prototype catalogue YourCut AI by Quantum, **non câblé** : aucun code
> produit ne l'importe, aucun MCP, aucun média analysé, aucune modification
> automatique. Il contrôle des transitions **déjà décrites** dans un montage
> (types, durées, poignées déclarées, fréquence) et produit une
> **proposition de revue seulement**, jamais appliquée.
> Aucun statut de la matrice 1320 n'est promu par ce prototype.

Code : `yourcut/catalogue/transition_qc_sim/` (`qc.py`, `__main__.py`,
`tests/test_transition_qc.py`). Fonction : `evaluate_transition_qc(payload)`.

## Entrée (contrat fermé, fail-closed)

Temps en **frames entières exactes** ; cadence en fraction exacte
`fps = {numerator, denominator}` (1 à 240 fps, cadences NTSC type
`30000/1001` acceptées sans arrondi). Tout **flottant** est refusé
(`flottant_ambigu`), tout **booléen déguisé** en entier est refusé
(`entier_exact_attendu`, contrôle `type(x) is int`).

Champs exacts à tous les niveaux (inconnu → `champ_inconnu`, manquant →
`champ_manquant`) :

- Racine : `timeline_duration_frames` (1…10 000 000), `fps`, `policy`,
  `transitions` (liste, ≤ 512 sinon `trop_de_transitions`).
- `policy` : `min_duration_frames`, `max_duration_frames` (min ≤ max sinon
  `politique_durees_incoherente`), `min_gap_frames`,
  `max_density_per_minute` (≥ 1), `max_same_type_permille` (1…1000),
  `handle_policy` ∈ {`warn`, `fail`} (sinon `politique_poignees_inconnue`).
- Chaque transition : `id`, `type`, `start_frame`, `duration_frames`,
  `handle_before_frames`, `handle_after_frames`, `clip_before_id`,
  `clip_after_id`. Plans adjacents **opaques** : identifiants
  `[A-Za-z0-9][A-Za-z0-9_-]{0,63}` uniquement (aucun chemin possible,
  sinon `identifiant_opaque_invalide`), avant ≠ après
  (`plans_adjacents_identiques`), `id` unique (`identifiant_duplique`).
- Types fermés : `cut`, `dissolve`, `fade_to_black`, `fade_to_white`,
  `wipe`, `slide`, `zoom`, `dip_to_color` (sinon `type_transition_inconnu`).
- Ordre strict croissant par `start_frame`, jamais trié silencieusement
  (`transitions_non_ordonnees`, y compris même instant), aucun chevauchement
  (`transitions_chevauchantes`), tout dans la durée
  (`transition_hors_duree`), valeurs bornées (`valeur_hors_bornes`).
- Clés interdites où qu'elles apparaissent, refus nommés explicites :
  correction automatique (`auto_fix`, `apply`, `fix`… →
  `correction_automatique_interdite`) et chemin/secret (`path`, `url`,
  `token`… → `chemin_ou_secret_interdit`). Imbrication > 8 refusée.
  Les détails d'erreur sont bornés à 120 caractères.

Tous les refus lèvent `TransitionQcError` avec un `code` stable et testé.

## Alertes nommées (écarts de politique, pas des refus)

| Code | Déclencheur | Sévérité |
|---|---|---|
| `duree_trop_courte` | non-cut, 0 < durée < min | warn |
| `duree_trop_longue` | non-cut, durée > max | warn, **fail si > 2×max** |
| `cut_duree_non_nulle` | cut de durée ≠ 0 | warn |
| `transition_sans_duree` | non-cut de durée 0 | warn |
| `poignee_avant_insuffisante` / `poignee_apres_insuffisante` | poignée déclarée < ⌈durée/2⌉ (non-cut) | selon `handle_policy` |
| `ecart_trop_faible` | écart avec la transition précédente < `min_gap_frames` | warn |
| `transition_en_bord` | début à 0 ou fin = durée timeline | warn |
| `densite_trop_elevee` | transitions/minute > max | warn, **fail si > 2×max** |
| `type_dominant` | part d'un type > `max_same_type_permille` (‰, plancher) | warn |

Verdict calculé : `non_conforme` si au moins une alerte `fail`, sinon
`a_revoir` s'il y a des alertes, sinon `conforme`.

## Sortie (proposition de revue seulement)

`kind = "transition_qc_review_proposal"`, `applied = False` et
`auto_correction = False` toujours. Calculs exacts (`Fraction`, sérialisés
en `"num/den"` réduits) : compte et durée (frames et secondes) par type —
les 8 types toujours présents, même à zéro —, total de frames de
transition, part de la timeline en ‰ (plancher), densité par minute exacte.
Alertes et propositions de revue (`action = "revoir_manuellement"`,
suggestion fermée par code, `applied = False`) bornées à 100, avec
`alerts_total` exact et `alerts_truncated` signalant toute troncature.
Entrée jamais mutée ; deux appels identiques donnent un résultat identique
(idempotence testée).

## Limites assumées / non vérifiés

- Déclaratif uniquement : les poignées et durées déclarées ne sont pas
  confrontées à un média réel ; la continuité de chaîne entre plans
  (`clip_after` de l'une = `clip_before` de la suivante) n'est pas vérifiée
  (identifiants opaques, choix du contrat).
- Les poignées d'un `cut` sont ignorées (sans objet à durée 0 attendue).
- Seuils (⌈durée/2⌉, fail à 2×max) = politique du prototype, à valider
  par Nlox avant tout câblage produit ou MCP (dernière étape seulement).
- Non vérifiés : intégration produit, rendu réel, appareil réel.

## Preuves

```bash
cd ~/workspace/YourCut-ai
python3 -m unittest yourcut.catalogue.transition_qc_sim.tests.test_transition_qc -v
python3 -m py_compile yourcut/catalogue/transition_qc_sim/*.py yourcut/catalogue/transition_qc_sim/tests/*.py
python3 -m yourcut.catalogue.transition_qc_sim
```
