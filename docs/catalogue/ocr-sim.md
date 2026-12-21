# Contrat analyse OCR IA — prototype pur (non branché)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/ocr_sim/`
(code + tests) et ce document. Aucun commit, aucun push, aucun
branchement moteur/UI/MCP (MCP en dernier). Catalogue 1320 : aucune
ligne « OCR » directe trouvée dans `MATRICE-1320.md` (recherche du
2026-12-21) ; ligne la plus proche : 1239 « Détection des textes
illisibles » (`yourcut.qc_text_legibility`, `codee_non_prouvee`), dont
la suite notée est « brancher OCR libre (boîtes+chars) ». Ce prototype
fixe le **contrat** de cette brique manquante : blocs texte bornés,
langue fermée, aperçu sur blocs déclarés, **aucun modèle réel** —
aucune image n'entre ni ne sort, aucune E/S (vérifié par grep : ni
`open`, ni socket, ni subprocess, ni réseau).

## Ce qui est livré

Logique pure, bibliothèque standard uniquement :

- `contract.py` — `OcrParams`, `ModelDescriptor` (licence du code
  **et** des poids, langues couvertes déclarées), `TextBlock` (boîte
  normalisée, confiance, langue), `OcrRequest` (asset opaque,
  dimensions déclarées, cohérence `image`/`video_frame`), erreurs
  typées `OcrError` (code stable), relecture sérialisée stricte
  `validate_request_dict` / `validate_block_dict` (champs exacts).
- `preview.py` — `preview_ocr` (filtre confiance, ordre de lecture,
  couverture, chevauchements IoU > 0,5, aperçu texte borné à
  1 000 caractères avec drapeau de troncature),
  `validate_preview_dict` (recalcul exact, aperçu forgé refusé),
  `freeze_plan` (plan exact approuvable, `processing_performed=False`,
  n'exécute rien).

## Bornes (refus fail-closed, jamais de clamp)

| Élément | Bornes |
|---|---|
| `language` | ensemble fermé `fr en nl de es it pt` — `auto`, `und`, `FR`, `fr-BE` refusés |
| boîte bloc | coordonnées [0, 1], côté ≥ 0,001, non inversée |
| `text` | 1–500 caractères, non vide après strip, aucun Cc (sauf `\n`), Cf (bidi/zero-width) ni Cs (surrogate) |
| `confidence` / `min_confidence` | [0, 1] |
| `max_blocks` | entier [1, 500] ; dépassement à l'aperçu ⇒ refus |
| `reading_order` | `haut_bas_gauche_droite` / `gauche_droite_haut_bas` (départage par `block_id`, déterministe) |
| dimensions source | entiers [16, 16 384] px |
| `frame_time_s` | requis si `video_frame` ([0, 86 400] s), interdit si `image` |
| `asset_id` / `block_id` | `asset_[A-Za-z0-9_-]{32,64}` / `blk_[A-Za-z0-9_-]{1,32}`, aucun chemin |

Licence modèle **et** poids : permissives seulement en processus
(MIT, Apache-2.0, BSD-2/3-Clause, ISC, CC0-1.0) ; GPL/AGPL/LGPL
seulement avec `engine_kind="moteur_separe"` (warning dans l'aperçu) ;
inconnue, vide, propriétaire ou NC/ND ⇒ refus. La langue demandée doit
être dans les langues déclarées du modèle. La déclaration n'est pas
une preuve : vérification réelle hors prototype.

NaN, infini, booléen déguisé, texte à la place d'un nombre, champ
inconnu/manquant, `block_id` dupliqué, bloc dans une autre langue que
la requête (sauf `allow_mixed_languages=True`, alors warning
`langues_mixtes`) ⇒ refus typé. Aucun bloc retenu ⇒ confiance moyenne
`None`, jamais inventée. `coverage_ratio` est la somme des aires des
blocs retenus : elle peut dépasser 1 si les boîtes se chevauchent
(signalé par `overlap_pairs_strong` / warning `chevauchements_forts`).

## Preuves (2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.ocr_sim.tests.test_ocr_sim
Ran 28 tests in 0.003s
OK
$ grep -rnE "open\(|socket|subprocess|requests|urllib|os\.|sys\.|eval|exec\(" \
    yourcut/catalogue/ocr_sim/*.py
aucune E/S trouvée
```

28 tests : langues admises/refusées, boîtes bornées/dégénérées, texte
borné et caractères de contrôle/bidi/surrogate, confiance, paramètres,
`asset_id` opaque, dimensions, cohérence frame, licences, aperçu
nominal/ordre de lecture/aucun bloc/chevauchement/troncature/refus,
langue mixte, roundtrip sérialisé, champs stricts, aperçu forgé
refusé, plan gelé sans exécution.

Passe critique (critic-loop) : ajout du refus Cf/Cs après première
version (usurpation d'affichage bidi, surrogate cassant la
sérialisation), testé. Chevauchements en O(n²) borné par
`max_blocks ≤ 500` (≤ 124 750 paires), acceptable pour un aperçu.

## Non vérifiés / hors périmètre

- Aucun moteur OCR réel branché (ni Tesseract ni modèle IA), aucune
  image réelle lue : la qualité de reconnaissance n'est pas démontrée.
- Licences et langues du modèle seulement déclarées, non vérifiées.
- Pas d'UI, pas d'outil MCP (en dernier), pas d'intégration timeline
  ni sous-titres, pas de test sur appareil réel.
- Langues limitées aux 7 latines ci-dessus ; écritures RTL/CJK hors
  contrat actuel (le refus Cf devrait être revu si elles entrent).
