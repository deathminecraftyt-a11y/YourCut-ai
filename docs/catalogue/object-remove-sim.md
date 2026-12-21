# Prototype pur — contrat retouche / suppression d'objet IA

Zone : `yourcut/catalogue/object_remove_sim/` (`contract.py`,
`__init__.py`, `test_contract.py`) + ce document. Aucun commit/push,
aucun outil MCP, aucun modèle réel, aucun poids, aucun média lu.

## Lien matrice 1320

- Ligne 331 « Suppression d'objets » (`yourcut.object_remove`,
  statut `moteur_separe`).
- Ligne 642 « Suppression intelligente d'objets »
  (`yourcut.ai_object_remove`, statut `moteur_separe`, aperçu
  avant/après obligatoire).

Ce prototype ne change **aucun statut** : il définit le contrat
d'entrée/sortie et les refus qu'un futur moteur d'inpainting en
processus séparé devra respecter. La preuve sur clip réel reste
exigée avant tout statut « prouvé ».

## Ce qui est borné (aucun défaut implicite, clés fermées)

- **Région** : cadre 16×16 à 7680×4320 ; rectangle entier dans le
  cadre, côtés ≥ 4 px, aire ≤ 50 % du cadre, aucun côté > 95 % du
  cadre. Au-delà, ce n'est plus une retouche localisée.
- **Contexte** : marge obligatoire 8–256 px. Le ratio
  contexte/région est calculé sur la région élargie puis écrêtée
  aux bords (une région collée au bord a moins de contexte réel que
  la marge déclarée) ; gate d'application ≥ 10 %.
- **Dilatation + feather ≤ marge** : la retouche ne peut pas sortir
  de la zone déclarée et prévisualisée.
- **Masque d'aperçu** : échantillon synthétique ≤ 256×256 et
  ≤ 16384 pixels, aspect compatible avec la région à 5 % près
  (sinon aperçu déformé refusé), alpha dans [0, 1], jamais ré-émis
  dans les réponses (seul son SHA-256 l'est).
- **Paramètres** : seuil de masque [0,05 ; 0,95], dilatation
  0–64 px, feather 0–32 px, force [0,1 ; 1], pas 1–100, graine
  épinglée 0–2³¹−1. Normalisation (arrondi 6 décimales) avant
  bornes et calcul : prévisualisé = appliqué.
- **Licence modèle** : allowlist SPDX permissive (Apache-2.0, MIT,
  BSD-2/3-Clause, ISC, CC0-1.0), `licence_verified` et sortie
  commerciale obligatoires, poids épinglés par SHA-256, jamais
  embarqués, exécution `separate_process_local` uniquement (cloud
  refusé : le média ne part pas). Attribution cohérente avec la
  licence (texte borné sans caractères de contrôle, ou `null`).
- **Droits** : `rights_confirmed` obligatoire ; cible `person`
  exige `consent_confirmed`.

## Refus de principe (fail-closed)

- Suppression de **filigrane** (`watermark_removal_refused`).
- **Prompt génératif libre** : seul `context_inpaint`
  (reconstruction depuis le contexte) est admis.
- `preserve_outside_region` doit valoir `true` ;
  `overwrite_original` doit valoir `false` (nouvelle version
  d'asset, original préservé).
- Application sans aperçu, aperçu non revu, aperçu déjà consommé,
  ou identité différente de l'aperçu revu (asset, frames, région,
  contexte, cible, modèle/licence, paramètres — graine incluse) :
  refus. L'aperçu est à usage unique, consommé dès la revue
  déclarée, même si un gate refuse ensuite ; registre plafonné à
  64 aperçus, thread-safe (un seul gagnant en concurrence).
- Gates d'application sur valeurs brutes : fraction retirée dans
  [1 % ; 95 %] de la région, masque partiel ≤ 80 %, contexte réel
  ≥ 10 %.

## Aperçu et plan

`create_preview` retourne géométrie (fraction d'aire, ratio de
contexte, bbox élargie, contact bord), statistiques du masque
(fractions retirée/gardée/partielle, alpha moyen, bbox retirée),
avertissements (grande région, bord, contexte faible, halo sans
dilatation, bord dur sans feather, cohérence temporelle non
vérifiée, coût d'une grande plage de frames, attribution) et
`model_executed: False`, `render_executed: False`.

`build_apply_plan` retourne un **plan seulement** :
`human_approval_required: True`, sortie
`new_asset_version_original_preserved`, étapes suivantes (moteur
séparé, poids confrontés au SHA-256, QA avant/après sur clip réel
avec hors-région inchangé, avant toute exposition MCP — le MCP
reste la dernière étape).

## Preuves et non-vérifiés

Preuves : suite `unittest` du module (références géométriques et
statistiques exactes, refus licence/région/paramètres, aperçu
obligatoire, dérive, concurrence, gates aux bornes) — voir le
rapport de l'agent pour la sortie exacte.

Non vérifiés, explicitement :

- aucun modèle d'inpainting réel, aucun poids, aucune licence de
  modèle concret confrontée à un texte réel ;
- aucun média, aucun avant/après visuel, aucun halo/texture/
  temporel mesuré ; le masque est synthétique et fourni par
  l'appelant (rien ne prouve qu'il correspond à l'objet visé) ;
- droits et consentement sont des déclarations booléennes, pas des
  preuves juridiques ;
- la graine épinglée ne garantit la reproductibilité que si le
  futur moteur la respecte ;
- coût GPU réel d'une plage de frames non mesuré ;
- aucune intégration timeline/asset, aucun MCP (volontaire).
