# Stabilisation / débruitage vidéo IA — contrat simulé (prototype pur)

Zone exclusive : `yourcut/catalogue/stabilisation_sim/` + ce document.
Aucun moteur réel, aucun modèle exécuté, aucune E/S, aucun réseau, aucun
commit/push. Statut catalogue : **prototype logique pure** (pas « prouvé IA »).

## Contrat

- **Asset** : `asset_id` seulement (regex stricte, pas de `..`). La frontière
  sérialisée `request_from_dict` refuse toute clé `path`/`url`/`uri`/
  `filename`/`bytes`/`base64`/… à tout niveau, toute clé inconnue ou manquante.
- **Paramètres typés bornés** : forces stabilisation/débruitage et
  `preserve_detail` ∈ [0, 1] au millième exact ; `temporal_radius` ∈ [0, 8] ;
  média : durée ≤ 4 h, ≤ 7680×4320, fps ∈ [1, 240] au millième.
  NaN, ±infini, booléens déguisés en nombres, chaînes numériques : refusés.
  Force hors bornes : refusée, jamais clampée. Cohérence mode/forces :
  pas de force cachée dans l'autre mode, pas de no-op facturé.
- **Modèle épinglé** : `model_id` simple, version exacte `X.Y.Z[-pre]`
  (`latest`, `*`, plages, branches refusés), empreinte SHA-256 hex 64.
- **Licence** : inconnue refusée. Permissives connues (MIT, Apache-2.0,
  BSD-2/3-Clause, ISC) acceptées ; copyleft connu (GPL/AGPL/LGPL) seulement
  avec `separate_engine=True` (règle YourCut : moteurs séparés).
- **Aperçu avant/après obligatoire** : `PreviewPlan.before_after` doit valoir
  `True` exact (non désactivable), 2–16 échantillons de 250–5000 ms, total
  ≤ 30 s, échantillon ≤ durée du média. Flux en deux étapes :
  `create_preview` émet un ticket déterministe lié à l'empreinte SHA-256 de
  la demande canonique ; `authorize_full` refuse sans approbation explicite
  (`True` exact) du même ticket, si les paramètres ont changé après l'aperçu
  (empreinte différente), ou si le ticket est incohérent/forge.
- **Coût borné** : estimation entière déterministe
  `ceil(images × pixels / 10⁶) × (1 + 0,5·force_stab + 0,5·force_denoise
  + 0,125·rayon + 0,25·(1 − détail))`, plafond dur 50 000 000 d'unités
  (refus au-delà, pas de clamp) et budget `max_cost_units` déclaré dans la
  demande (refus à l'aperçu si dépassé). Coût de l'aperçu estimé séparément.
- **Résultat** : `AuthorizedJob.status = "authorized_simulation_only"` —
  une autorisation simulée, aucun rendu n'a eu lieu.

Erreurs : `ContractError` avec `code` stable (`force_hors_bornes`,
`valeur_non_finie`, `precision_refusee`, `asset_id_seulement`,
`modele_non_epingle`, `licence_inconnue`, `licence_copyleft`,
`apercu_obligatoire`, `apercu_non_approuve`, `apercu_perime`,
`cout_hors_bornes`, `mode_incoherent`, …) et champ fautif.

## Fixture déterministe et preuves

Fixture (`fixtures.py`, aucun média/modèle réel, empreinte fictive `a`×64) :
asset `asset-video-001`, mode `both`, forces 0,6/0,4, rayon 2, détail 0,8,
1920×1080, 30 fps, 10 s, aperçu 4×1000 ms.

- Empreinte demande : `1ac50ad12dcc0af222a561fa375f85c58a17eba02cf783370fe8c2288d1b8cf5`
- Coût vérifié à la main : 300 images, base `ceil(300×1920×1080/10⁶)=623`,
  facteur 1,8 → **1122 unités** ; aperçu **449 unités** ; ticket
  `prev_b03613f1c8840f405656b2ae`.
- Tests : `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
  yourcut.catalogue.stabilisation_sim.tests.test_stabilisation_sim`
  → **29 tests, OK** (2026-12-21), dont négatifs systématiques : NaN/infini
  sur chaque flottant, forces hors bornes, chemins/URL/traversal, clés
  interdites imbriquées, versions non épinglées, empreintes invalides,
  licences inconnues/copyleft sans moteur séparé, aperçu désactivé/absent/
  périmé/forge, budget et plafond dur dépassés, bornes média/aperçu.
- Passe critique adversariale : 5 failles trouvées et corrigées avec tests —
  précision sous-millième (empreinte insensible à Δforce < 0,0005), ticket
  forge accepté, échantillon d'aperçu plus long que le média, pré-release
  mal formée (`1.2.3-`), types non vérifiés dans `authorize_full`.

## Non vérifiés (explicitement)

- Moteur réel de stabilisation/débruitage : **inexistant ici**, aucun modèle
  choisi ni exécuté ; qualité visuelle, artefacts, temps réel : non mesurés.
- Le ticket d'aperçu est déterministe sans secret : contrôle de cohérence,
  pas une signature — l'authenticité relèvera du vrai moteur/MCP (dernier).
- Coût en unités abstraites : aucune calibration GPU/CPU/énergie réelle.
- Intégration UI, file de jobs, persistance, MCP : hors zone, non faits.
