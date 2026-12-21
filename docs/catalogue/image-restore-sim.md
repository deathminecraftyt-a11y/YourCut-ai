# Contrat restauration image IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/image_restore_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : proche de
la ligne 647 « Restauration de vidéos anciennes »
(`yourcut.ai.old_video_restore`, `moteur_separe`), mais limité à
**une image fixe** (photo ancienne / image dégradée). Distinct de
l'upscale (ligne 645, `upscale_sim`) : géométrie de sortie
**identique** à l'entrée, aucun redimensionnement déguisé. Distinct
de la génération d'images (ligne 600) : on réduit des dégradations
déclarées d'un asset existant, on ne crée pas une image. Ce prototype
fixe le **contrat** manquant : paramètres bornés, licence modèle +
poids, aperçu sur dégradations déclarées, **aucun traitement réel** —
aucun pixel n'entre ni ne sort, aucune E/S (vérifié par grep : ni
`open`, ni socket, ni subprocess, ni PIL/cv2/torch/onnx).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `RestoreParams`, `ModelDescriptor` (licence du code
  **et** des poids), `DeclaredImage` (dimensions + dégradations
  déclarées, `None` = inconnu jamais inventé), `RestoreRequest`
  (source/sortie distinctes, droits source confirmés, consentement
  visages), erreurs typées `ImageRestoreError` (code stable),
  relecture sérialisée `validate_request_dict` / `validate_image_dict`
  (champs et unités exacts).
- `preview.py` — `preview_restore` (résidus en intervalles, tuiles,
  coût rationnel exact, risque d'invention), `tile_count`,
  `validate_preview_dict` (recalcul exact, forgé refusé),
  `freeze_plan` (plan exact approuvable, `processing_performed=False`,
  refuse si budget dépassé, n'exécute rien).

## Bornes (refus fail-closed, jamais de clamp)

| Paramètre | Unité | Bornes |
|---|---|---|
| `operations` | — | ensemble fermé non vide sans double : `debruitage`, `accentuation_nette`, `suppression_rayures`, `restauration_couleur`, `reduction_artefacts_jpeg`, `amelioration_visages` (ordre canonique trié) |
| `strength` / `wet_mix` | ratio | (0, 1] — zéro = no-op refusé |
| `tile_size_px` / `overlap_px` | px | {128, 256, 512, 1024} / [0, 128] et < tuile/2 |
| `seed` | — | entier [0, 2 147 483 647] |
| image déclarée | px | 16–16 384 par axe, ≤ 64 000 000 px au total, canaux 1/3/4, 8/16 bits |
| dégradations | ratio | bruit/flou/rayures/décoloration [0, 1] ou `None` ; `jpeg_quality` [1, 100] ou `None` ; `face_count` [0, 100] ou `None` |
| `budget_cost_units` | unités abstraites | entier [1, 10⁹] ou `None` |

Cohérences dures : `grayscale` ⇔ 1 canal ; `srgb`/`display_p3` ⇔ 3
ou 4 canaux ; `colorize` (inventer des couleurs) exige une source
`grayscale` et est refusé avec `restauration_couleur` ;
`preserve_faces` (ne pas modifier les visages) refusé avec
`amelioration_visages` ; amélioration de visages sans consentement,
ou avec `face_count=0` déclaré, refusée ; droits sur la source non
confirmés refusés ; écrasement de l'original refusé.

Licence modèle **et** poids : permissives seulement en processus
(MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0, CC-BY-4.0) ;
GPL/AGPL seulement avec `engine_kind="moteur_separe"` (drapeau +
warning dans l'aperçu) ; inconnue, vide, propriétaire ou NC/ND/SA ⇒
refus. `licence_declaration_verified` vaut toujours `False` :
déclarer `True` est refusé, la vérification ne se revendique pas.

NaN, infini, booléen déguisé, flottant déguisé en entier
(`channels=3.0`), texte, champ inconnu/manquant, unité fausse,
`asset_id` chemin/traversal/URL/newline final ⇒ refus typé.

## Aperçu sur dégradations déclarées (modèle déclaré, pas un rendu)

- Plafond de réduction relative par opération (constante provisoire
  non calibrée) : débruitage 0,8 ; netteté 0,6 ; rayures 0,9 ;
  couleur 0,7 ; artefacts JPEG 0,75 (niveau dérivé de la qualité
  déclarée : (100 − qualité)/100). Réduction prédite
  [0,5 × plafond, plafond] × `strength` × `wet_mix` ; résidu =
  déclaré × (1 − réduction), intervalle dans [0, déclaré] par
  construction. Dégradation non visée : inchangée. Inconnue :
  résidu `None` + warning si l'opération la vise. Déclarée à zéro :
  warning `operation_sans_degradation_declaree_*`.
- Visages et colorisation n'ont **pas** de résidu chiffré : ce sont
  des inventions potentielles, signalées par `invention_risk`
  (faible/modéré/élevé : force + visages/colorize + rayures ≥ 0,3 +
  flou ≥ 0,7 accentué) et warnings (`visages_modifies_identite_a_verifier`,
  `couleurs_inventees_non_historiques`…). Aucun PSNR, aucun « détail
  récupéré » émis.
- Exact, dérivé des déclarations : sortie = entrée (px), tuiles par
  axe (dernière tuile pouvant déborder, padding moteur non modélisé),
  taille brute non compressée, 2 tampons tuile bruts (activations du
  modèle inconnues, non estimées), coût en unités abstraites
  rationnelles (Mpx × coefficients par opération, +12 si colorize) —
  comparable et budgétable, pas un temps ni un GPU. Budget dépassé :
  warning à l'aperçu, **refus au gel** du plan.
- `preview_id` = SHA-256 canonique de la demande ; `freeze_plan`
  recalcule l'aperçu complet : retouché/forgé ⇒ `apercu_incoherent`,
  absent ⇒ `apercu_manquant`.

Référence analytique testée : 2000×1000, 3 canaux 8 bits, débruitage
+ rayures, strength 0,5 ⇒ sortie 2000×1000, tuiles 5×3 (512/64),
brut 6 000 000 octets, tampons tuile 1 572 864 octets, coût 50
unités (2 Mpx × 25), bruit 0,5 → résidu [0,3 ; 0,4], rayures 0,2 →
[0,11 ; 0,155], flou non visé inchangé, décoloration inconnue `None`.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.image_restore_sim.tests.test_image_restore_sim
# Ran 18 tests in 0.005s — OK
grep -RnE "open\(|socket|subprocess|requests|urllib|os\.|pathlib|PIL|cv2|torch|onnx" \
  yourcut/catalogue/image_restore_sim/   # aucun résultat
```

18 tests : référence analytique, ordre canonique des opérations
(même `preview_id`), tuiles aux bords, dégradation inconnue/nulle,
JPEG visé/inconnu, visages + colorize (risque d'invention, coût),
moteur séparé copyleft, warnings divers, intervalles ordonnés sur
grille, aller-retours dict + JSON, plan figé, budget dépassé
(aperçu puis refus au gel), aperçu forgé (dataclass et dict) refusé,
et refus négatifs (bornes/NaN/booléen/texte/flottant-entier,
opérations, licences code et poids, cohérences image, portes
droits/consentement/écrasement, dicts trafiqués/unités fausses).

Passe critique (auditeur hostile) : 3 failles trouvées et corrigées
avec tests de non-régression — `asset_id` avec newline final accepté
par `match` + `$` (→ `fullmatch`), `channels=3.0` accepté
(→ entier exact), `color_space=[]` / `engine_kind=[]` levant un
`TypeError` non typé (→ contrôle `str` avant appartenance).

## Non vérifié / reste exact

- **Aucune image réelle** : ni restauration mesurée, ni modèle chargé ;
  plafonds de réduction, coefficients de coût et score d'invention
  sont un modèle déclaré du prototype, **pas calibrés** sur un modèle
  réel (GFPGAN, CodeFormer, Real-ESRGAN ou autre) ni sur photo
  ancienne réelle. Provenance des dégradations déclarées non prouvée.
- **Licence** : seule la déclaration SPDX est contrôlée ; licence
  réelle du code/poids d'un modèle candidat (beaucoup de modèles de
  restauration faciale sont non commerciaux), et conformité du moteur
  séparé, restent à vérifier avant tout branchement.
- **Branchement** : rien n'est porté dans un moteur, aucune UI, aucun
  outil MCP ; exécution du plan figé sur asset confiné, approbation
  du geste exact, préservation prouvée de l'alpha/EXIF/profil couleur
  et preuve avant/après mesurée restent à faire, MCP en dernier.
  Statut matrice 647 inchangé (`moteur_separe`, vidéo — ce prototype
  image ne le fait pas avancer).
