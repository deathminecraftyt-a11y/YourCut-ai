# Manifeste déclaratif de provenance — prototype pur (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/provenance_manifest_sim/` (`__init__.py`,
`contract.py`, `__main__.py`, `test_provenance_manifest_sim.py`) + ce
document. Aucun commit/push, aucun code existant modifié, aucun MCP
(en dernier, règle Nlox), aucun média réel. Aucun statut de la matrice
1320 n'est promu par ce lot.

## Verdict

Contrat simulé en logique pure : à partir de déclarations hôte fermées
(assets opaques, opérations fermées, contenus IA déclarés, licences
déclarées, divulgations codées), il produit une **proposition** de
manifeste de provenance d'export — graphe déterministe, compteurs,
obligations en union triée, avertissements bornés — ou un **refus nommé**
sans manifeste partiel. **19 tests verts** (voir Preuves).

## Ce que ce n'est pas (limites assumées, affichées dans la sortie)

- **Pas une signature** : l'empreinte SHA-256 est une empreinte de
  cohérence interne du manifeste canonique (`is_signature: false`,
  `scope: manifest_internal_coherence_only`). Elle détecte une
  incohérence entre deux copies du manifeste, elle ne prouve ni
  l'auteur, ni l'intégrité face à un tiers, ni la vérité des
  déclarations.
- **Pas du C2PA** (`is_c2pa: false`) : aucun format Content Credentials,
  aucune assertion signée, aucune compatibilité revendiquée.
- **Déclarations non vérifiées** (`declarations_verified: false`,
  avertissement `declarations_not_verified`) : origines, licences et
  drapeaux IA sont ceux déclarés par l'hôte ; aucun contenu média n'est
  inspecté.
- **Jamais embarqué ni publié automatiquement**
  (`embedded_automatically: false`, `published_automatically: false`,
  `status: proposal_only`) : l'intégration future devra demander une
  décision explicite avant tout embarquement dans un export.

## 1. Entrée hôte fermée (`build_provenance_manifest`)

Schéma `yourcut.provenance-manifest-sim/1` : `export_id`,
`export_asset_id` (identifiants opaques `^[a-z][a-z0-9_-]{2,63}$`),
`assets` (1–64), `operations` (0–128), `disclosures` (0–32),
`policy` optionnelle.

- **Asset** : `asset_id`, `kind` fermé (`video`, `audio`, `image`,
  `text`, `subtitles`, `other`), `origin` fermée (`human_capture`,
  `ai_generated`, `ai_modified`, `stock`, `user_import`, `unknown`),
  `licence` fermée (`user_owned`, `cc0`, `cc_by`, `cc_by_sa`,
  `cc_by_nc`, `public_domain`, `commercial`, `unknown`),
  `contains_ai` booléen strict (1, 0, `"true"`, `None` refusés :
  `contains_ai_not_bool`).
- **Opération** : `operation_id`, `type` fermé (`edit`, `cut`,
  `assembly`, `ai_generation`, `ai_modification`, `audio_mix`,
  `colour_grade`, `subtitling`, `export`), `input_asset_ids`
  (0–16 ; 0 seulement pour `ai_generation`), `output_asset_id`.
- **Divulgation** : `disclosure_id`, `kind` fermé (`ai_content`,
  `ai_voice`, `ai_image`, `ai_music`, `ai_text`, `ai_modification`,
  `licence_attribution`), `wording_code` fermé (aucun texte libre),
  `asset_ids` (1–64).
- **Politique** : `unknown_licence` / `unknown_origin` ∈
  {`refuse` (défaut), `warn`} ; `require_ai_disclosure` ne peut valoir
  que `true` — la divulgation IA ne se désactive pas
  (`ai_disclosure_cannot_be_disabled`).

Refus nommés fail-closed : champ inconnu/manquant à tous les niveaux,
champ secret (`secret_field_forbidden`), champ d'identité
(`identity_field_forbidden`), valeur chemin/URL/courriel/espace
(`path_url_or_identity_forbidden`), valeur ressemblant à un secret
(`secret_value_forbidden`), chaîne > 128 caractères, non-NFC, caractère
de contrôle, imbrication > 8 ou > 4096 nœuds, tuples (listes seulement,
aucune coercition), doublons d'identifiants (y compris entre espaces
asset/opération/divulgation et dans les listes), références inconnues,
asset produit par deux opérations (`asset_produced_twice_ambiguous`),
auto-cycle et cycles du graphe (`provenance_cycle`), opération `export`
multiple ou ne produisant pas l'asset d'export.

## 2. Cohérence IA et licences

- Origine `ai_generated`/`ai_modified` sans `contains_ai: true` :
  refus. `human_capture` avec `contains_ai: true` : refus
  (contradiction). Opération IA produisant un asset non-IA : refus.
  `ai_generation` produisant un asset d'origine non-IA : refus.
- **Propagation** : si une entrée d'opération contient de l'IA, la
  sortie doit déclarer `contains_ai: true`
  (`ai_content_not_propagated_to_output`) — la provenance IA ne se perd
  pas en route.
- **Divulgation requise** : tout asset IA connecté à l'export (ancêtre
  de `export_asset_id`, lui-même inclus) doit être couvert par une
  divulgation de type IA, sinon `ai_content_without_disclosure`. Les
  licences `cc_by`/`cc_by_sa`/`cc_by_nc` connectées exigent une
  divulgation `licence_attribution`
  (`attribution_licence_without_disclosure`). Un asset non connecté à
  l'export est signalé (`asset_not_connected_to_export`) sans bloquer,
  et ses obligations ne pèsent pas sur l'export.
- Licence/origine `unknown` : refus par défaut ; en politique `warn`,
  avertissement nommé et, pour la licence, obligation
  `verify_licence_before_publication`.

## 3. Sortie : proposition déterministe

- Assets, opérations, divulgations triés par identifiant ; graphe
  (nœuds `asset:`/`operation:`, arêtes triées, ordre topologique
  déterministe, racines, feuilles, profondeur maximale) ; compteurs
  (assets, assets IA, connectés, opérations par type, divulgations,
  licences distinctes, nœuds/arêtes, profondeur).
- **Obligations** : union triée des obligations de licence des assets
  connectés (`attribution`, `share_alike`, `non_commercial_use_only`,
  `keep_licence_proof`, `verify_licence_before_publication`) plus
  `disclose_ai_content` si de l'IA est connectée ou produite.
- **Avertissements bornés** : triés, dédupliqués, plafonnés à 16
  affichés ; `warnings_total` et `warnings_truncated` signalent toute
  troncature (testée). Deux avertissements constants rappellent
  `declarations_not_verified` et `not_signed_not_c2pa`.
- **Empreinte de cohérence** : SHA-256 du JSON canonique (clés triées,
  séparateurs fixes, ASCII) du cœur du manifeste. Idempotence et
  invariance à l'ordre des listes assets/opérations/divulgations
  testées ; l'ordre déclaré des `input_asset_ids` d'une opération fait
  partie du manifeste (choix assumé). Entrée jamais mutée (testé).

## 4. Critic-loop (passe adversariale, corrigée/testée)

- Fixtures initiales incohérentes (cycle masqué par un refus de
  propagation IA, export en auto-cycle, schéma avec `/` intercepté par
  le balayage chemin) : corrigées côté tests, refus du contrat
  confirmés comme corrects.
- Ajoutés après critique : tuple hôte refusé, collision d'identifiant
  asset/divulgation, export IA sans opération toujours soumis à
  divulgation, sensibilité de l'empreinte à un changement de licence.
- Limites documentées plutôt que corrigées : le `kind` d'une
  divulgation IA n'est pas croisé avec le `kind` des assets couverts
  (une voix IA couvre légitimement l'asset vidéo final composite) ;
  le `wording_code` n'est pas croisé avec le `kind` ; les
  identifiants d'export vivent dans leur propre espace.

## Preuves

Depuis `~/workspace/YourCut-ai` :

- `python3 -m unittest yourcut.catalogue.provenance_manifest_sim.test_provenance_manifest_sim`
  → **19 tests, OK** (0,019 s).
- `python3 -m py_compile` sur les 4 fichiers du paquet → OK.
- `python3 -m yourcut.catalogue.provenance_manifest_sim` → affiche la
  proposition JSON de démonstration (aucun fichier écrit).
- `git status --porcelain` scopé sur la zone : uniquement les nouveaux
  fichiers non suivis de ce lot (voir rapport de mission).

## Non vérifié

Aucun embarquement réel dans un conteneur média, aucune signature,
aucun C2PA, aucune vérification de licence ou de contenu, aucun rendu,
aucune interface, aucun MCP, aucun appareil réel. L'intégration produit
(embarquement opt-in, format, éventuelle signature/C2PA réels) reste une
décision séparée, MCP Quantum unique en toute dernière étape.
