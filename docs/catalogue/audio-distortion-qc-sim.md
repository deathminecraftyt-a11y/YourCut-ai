# Contrat QC distorsion audio IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/audio_distortion_qc_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun branchement
moteur/UI/MCP (le MCP Quantum unique reste la toute dernière étape).
Aucun statut de la matrice des 1 320 fonctionnalités n'est promu par ce
prototype.

## Ce qui est livré

Logique pure, bibliothèque standard uniquement, aucune E/S, **aucun audio
réel analysé** : l'hôte a déjà mesuré la distorsion et l'écrêtage, ce
prototype ne reçoit que des mesures *déclarées* par segment et calcule un
verdict QC plus une **proposition de revue humaine, jamais appliquée**
(`applied: false`, `auto_correction: false`,
`suppression_automatique: false` en permanence).

- `contract.py` — schéma, bornes, validation fail-closed, erreurs typées
  (`AudioDistortionQcError` avec `code` stable).
- `qc.py` — calculs exacts : durées affectées, proportions, pire segment,
  verdict, avertissements bornés, proposition de revue bornée.
- `__main__.py` — démo déterministe sur rapport synthétique inventé.

## Contrat d'entrée

Document `schema: "yourcut.audio_distortion_qc.v1"`, champs exacts à
chaque niveau (tout champ inconnu est refusé) :

| Champ | Type | Bornes / règle |
|---|---|---|
| `asset_id` | identifiant | lettres/chiffres/._-, 128 max, jamais un chemin |
| `duration_ms` | entier | 1 … 86 400 000 (24 h) |
| `thresholds.*` | rationnels déclarés | voir ci-dessous |
| `segments` | liste | 0 … 512 segments |

Chaque segment : `segment_id`, `start_ms`, `end_ms` (entiers, fin > début,
dans la durée), `channel` fermé (`mono` / `left` / `right`),
`peak_dbfs`, `thd_ratio`, `clipped_fraction` (rationnels déclarés),
`clipped_samples`, `total_samples` (entiers).

### Rationnels exacts, flottants refusés

Une mesure déclarée est un entier ou une chaîne décimale exacte
(`"-1.25"`, 6 décimales max) ou fraction bornée (`"3/1000"`). Les
flottants sont refusés (`flottant_ambigu` : 0.1 n'est pas un rationnel
déclaré), les booléens déguisés en nombres aussi (`booleen_deguise`),
ainsi que l'exposant, les espaces, le `+`, les zéros de tête et le zéro
négatif (`rationnel_invalide`). Aucun clamp : hors bornes = `hors_bornes`.

Bornes des mesures : crête [−120, +12] dBFS, THD [0, 10] en ratio
(1 = 100 %), fraction écrêtée [0, 1], échantillons totaux ≤ 10¹² et
physiquement cohérents avec la durée du segment (≤ 8 192
échantillons/ms). Seuils : avertissement strictement inférieur à échec
par métrique, seuil d'avertissement non nul sur les ratios (sinon tout
segment l'atteindrait), crête d'avertissement ≥ −60 dBFS
(`seuils_incoherents` sinon).

### Segments ordonnés, sans chevauchement par canal

L'hôte déclare les segments triés par (`start_ms`, rang du canal,
`end_ms`, `segment_id`) ; tout désordre est refusé
(`segments_desordonnes`), tout recouvrement dans un même canal aussi
(`chevauchement_segments`, adjacence admise), `left`/`right` peuvent se
recouvrir. Doublons d'id ou de (canal, bornes) refusés
(`segment_duplique`), segment hors durée refusé (`segment_hors_duree`),
mélange `mono` et `left`/`right` refusé (`canaux_incoherents`).

### Cohérences entre mesures déclarées

Refus `mesures_incoherentes` si : écrêtés > total ; `clipped_fraction`
différente de `clipped_samples / total_samples` **exactement** ;
écrêtage déclaré avec crête < −1 dBFS ; écrêtage déclaré avec THD nul ;
crête au plancher −120 dBFS (silence) avec THD non nul.

### Chemins et correction automatique

Toute clé de chemin (`path`, `url`, `chemin`…) ou identifiant en forme
de chemin (`../`, `/`, `\`, `:`) est refusée (`chemin_interdit`). Toute
clé demandant une action sur l'audio (`auto_correct`, `declip`,
`correction_automatique`, `delete_segment`, variantes à tirets…) est
refusée nommément (`correction_automatique_interdite`) : ce QC propose
une revue, il ne corrige ni ne supprime jamais.

## Calculs exacts et verdict

Aucun flottant en sortie : durées en ms entières, proportions en
fractions réduites sérialisées en chaînes (`"1/4"`), mesures relues en
chaînes rationnelles canoniques. Un seuil est atteint quand la mesure
est `>=` au seuil.

- **Durées** : unions d'intervalles exactes — `left`/`right` qui se
  recouvrent ne sont jamais comptés deux fois. Durée affectée (≥ un
  avertissement), durée non conforme (≥ un échec), et par métrique les
  durées/proportions au-delà des seuils d'avertissement et d'échec.
- **Couverture effective fail-closed** : `couverture_ms` est le minimum
  par canal attendu (si un canal stéréo est déclaré, l'autre est
  attendu et vaut 0 s'il est absent) ; `couverture_union_ms` et
  `couverture_par_canal_ms` sont aussi émis. Un canal non mesuré n'est
  jamais masqué par l'union.
- **Verdict calculé** : `non_conforme` si un segment atteint un seuil
  d'échec ; `a_revoir` si un avertissement est atteint **ou** si la
  couverture effective est incomplète (on ne déclare pas « conforme »
  ce qui n'a pas été mesuré) ; `conforme` seulement à couverture
  complète sans seuil atteint ; `indetermine` sans aucun segment.
- **Pire segment** : niveau, puis fraction écrêtée, THD et crête
  décroissants, égalité tranchée par le plus tôt (début, canal, id).
  `pire_par_metrique` donne aussi le pire par métrique.
- **Avertissements bornés** : 20 montrés maximum, avec
  `avertissements_total`, `avertissements_tronques` et
  `avertissements_omis`. Priorité d'affichage : couverture, puis échecs,
  puis avertissements — un échec tardif n'est jamais noyé par la
  troncature.
- **Proposition de revue bornée** : 50 `segment_ids` maximum (échecs
  d'abord), `segment_ids_total`, `tronque` et `omis` signalent toute
  troncature. Jamais appliquée.

Idempotence : deux évaluations de la même entrée donnent un résultat
identique ; l'entrée n'est jamais mutée (testé par copie profonde).

## Exemple

`python3 -m yourcut.catalogue.audio_distortion_qc_sim` évalue un rapport
synthétique de 4 s : un segment propre, un segment en échec sur les
trois métriques (crête −0,1 dBFS, THD 3/50, écrêtés 1/50), un segment en
avertissement crête. Verdict `non_conforme`, durée affectée 2 000 ms
(`1/2`), durée non conforme 1 000 ms (`1/4`), pire segment `seg-2`,
revue proposée `["seg-2", "seg-3"]`, rien d'appliqué.

## Limites assumées et non-vérifiés

- **Aucune mesure réelle** : la justesse des mesures déclarées (méthode
  THD vs THD+N, seuil d'écrêtage de l'hôte, fenêtre de crête) relève de
  l'hôte ; le prototype ne tranche pas ces définitions et ne peut pas
  détecter une mesure fausse mais cohérente.
- Sémantique de couverture : les segments sont les plages **mesurées**.
  Un hôte qui ne déclarerait que les plages problématiques obtiendra
  toujours au mieux `a_revoir` (couverture partielle) — c'est le choix
  fail-closed, à confirmer avec le produit avant branchement.
- Canaux limités à `mono`/`left`/`right` (pas de 5.1) ; un rapport par
  asset ; pas de fréquence d'échantillonnage déclarée (cohérence
  échantillons/durée seulement bornée grossièrement).
- Le classement du « pire segment » entre métriques est une convention
  documentée, pas une vérité perceptuelle.
- Non branché : aucun moteur, aucune UI, aucun MCP, aucun test sur
  appareil réel ni sur audio réel. Prototype de contrat seulement.
