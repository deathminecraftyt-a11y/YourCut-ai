# Cartographie anti-doublons des prototypes catalogue — YourCut AI by Quantum

- Instantané : **2026-12-21 16:52–16:53 CET** (mesures fraîches, commandes lecture seule).
- Périmètre : noms de dossiers `yourcut/catalogue/` et noms de documents `docs/catalogue/`
  (+ vérifications ciblées : imports, tailles des paires v1/v2, modules cibles existants).
  Aucun test exécuté, aucun code lu en profondeur, aucun commit/push/MCP.
- But : arrêter les boucles documentaires (plan → QA du plan → plan de corrections du QA…)
  et désigner, par famille, le prototype canonique à intégrer et ceux à geler.

## 1. Mesures (arbre en mouvement — à recompter avant tout usage)

| Mesure | 16:52 CET | 16:53 CET |
|---|---:|---:|
| Dossiers prototypes `yourcut/catalogue/` (1er niveau) | 359 | **365** |
| Fichiers `.py` sous `yourcut/catalogue/` | 1 220 | 1 224 |
| Fichiers `test_*.py` sous `yourcut/catalogue/` | 362 | 362 |
| Fichiers au 1er niveau de `docs/catalogue/` | 330 | 334 |
| dont `.md` | — | 329 |
| Rapports `docs/catalogue/agents/` | 150 | 150 |
| Fichiers modifiés/non suivis (`git status --porcelain`) | 266 | 266 |

Preuve d'arbre en mouvement : **+6 dossiers prototypes en ~1 minute** pendant cet inventaire.
Dernier commit : `1709a71` (2026-12-21 14:18 CET). Tout total cité ailleurs est déjà périmé :
`INDEX.md` annonce « 54 documents » à 16:00 CET, contre 329 `.md` à 16:53 CET.

Composition des 361 dossiers comptés à 16:52 (classification par nom, non exclusive) :

- `agent_001`…`agent_150` : **150** (un par rapport du catalogue 150/150)
- suffixe `_sim` : **156** (simulations logique pure)
- `p0_*` / `p1_*` : 14 (8 P0 + 6 P1)
- `_v2`/`_v3` : 15 dossiers
- `*_qc*` dans le nom : 24 ; `*gate*` : 14
- Médiane 4 fichiers par dossier ; 91 dossiers ont ≤ 3 fichiers.

Composition des documents (330 fichiers au 1er niveau à 16:52) :

- `*-sim.md` : **154** (miroir documentaire des simulations)
- `plan-*.md` : 39, dont `plan-corrections-*.md` : **21**
- `qa-*.md` : 39, dont `qa-plan-*.md` : **21** (QA de plans, pas de code)
- `*prototype*.md` : 19 ; `*-v2`/`*-v3` : 27 ; `audit-*` : 6 ; `checkpoint-*` : 6 ;
  `integration-*` : 7 ; `synthese-*` : 5 ; `p0-/p1-*.md` : 14

**Fait d'intégration décisif** : `grep -rl "yourcut\.catalogue"` hors de
`yourcut/catalogue/` = **0 fichier**. Aucun prototype catalogue n'est importé par le code
réel (`yourcut/core`, `mcp`, `connexion`, `export`, `pipeline`, `qa`, `engines`…).
Les 362 fichiers de tests prouvent la logique pure en isolation, pas l'intégration.

## 2. Critères de choix du canonique (appliqués uniformément ci-dessous)

1. **Version la plus récente d'une même base** (`_v2` > v1) — les v2 sont presque toujours
   plus grosses (voir §3), signe d'itération réelle, pas de copie.
   Exceptions à vérifier avant gel : `normalisation_imports` (v1 1 431 lignes > v2 1 040)
   et `registre_outils` (v1 1 038 > v2 999) : la v2 y est peut-être un recentrage,
   pas un sur-ensemble — diff obligatoire avant d'archiver la v1.
2. **Proximité du module cible réel** : un prototype qui recoupe un module existant
   (`yourcut/mcp/approve.py`, `core/journal.py`, `core/idempotence.py`, `qa/`, `export/`)
   s'intègre par fusion dans ce module, jamais comme nouveau module parallèle.
3. **Un seul canonique par fonction** : les variantes (policy/scopes/resolver/verifier…)
   deviennent des sections du canonique, pas des modules séparés.
4. **Archiver = geler, pas supprimer** : marquer « gelé, ne pas étendre », sortir des
   plans/QA futurs. Aucune suppression sans décision explicite de Nlox.
5. **Aucun nouveau document** `plan-*`, `qa-plan-*`, `plan-corrections-*`, `synthese-*`
   ou `checkpoint-*` sur ces prototypes : la boucle documentaire est la saturation
   principale (60 documents de méta-revue : 21 + 21 + 6 + 6 + 5 + …).

## 3. Doublons évidents (même base, deux versions)

11 paires v1/v2 coexistent comme dossiers séparés (lignes `.py`, mesurées à 16:53) :

| Base | v1 | v2 | Canonique proposé |
|---|---:|---:|---|
| `ai_tool_mapping` | 553 | 1 487 | v2 |
| `approval_verifier` | 365 | 1 109 | v2 |
| `ci_gate` | 559 | 1 301 | v2 |
| `effect_catalogue` | 1 223 | 2 561 | v2 |
| `g1_processus` | 825 | 1 076 | v2 |
| `jti_store` | 848 | 1 821 | v2 |
| `normalisation_imports` | 1 431 | 1 040 | v2 **après diff** (v1 plus grosse) |
| `registre_outils` | 1 038 | 999 | v2 **après diff** (v1 plus grosse) |
| `resolution_matrice` | 849 | 1 168 | v2 |
| `spec_normalizer` | 836 | 1 403 | v2 |
| `validateur_matrice` | 1 280 | 1 730 | v2 |

Doublons documentaires du même type : `decisions-nlox.md` / `-v2` / `-v3`,
`synthese-integration.md` / `-v2` / `-v3`, et chaque `*-prototype.md` doublé d'un
`*-v2.md` (19 + 27 documents). Règle : ne garder lisible que la dernière version,
geler les autres sans les relire ni les re-QA.

## 4. Familles : canonique, à geler, cible d'intégration

Comptages par mots-clés dans les noms (non exclusifs, base 361 dossiers à 16:52) :
sécurité/approbation 28, catalogue/normalisation 28, média/QC 56, audio 29,
IA génération 32, packaging/release 44, connexion 9. Le reste = `agent_NNN` (150)
et divers. Ces comptes se recouvrent (ex. `loudness` en audio et QC).

### 4.1 Sécurité / approbation (28)

- Existant : `approval_policy`, `approval_scopes`, `approval_verifier` (+v2),
  `approval_chain_sim`, `approval_cas_sim`, `approval_resolver_sim`,
  `agent_loop_approval_sim`, `p0_approbation`, `voice_consent_v3_sim`,
  `jti_store` (+v2), `jti_burned_status`, `jwks_fetch_gate`, `ed25519_core_sim`,
  `crypto_copies_gate_sim`, `claim_send_sim`, `gel_reservation_sim`, `plan_expire_sim`,
  `plugin_sandbox_sim`, `tar_safe_extract`, `journal_audit_sim`, `journal_undo_sim`,
  `face_privacy_sim`, `assets_libres_gate_sim`, `ia_media_licence_gate_sim`, `p1_licence`.
- **Zone saturée n°1** : 8 prototypes d'approbation pour une seule fonction.
- Canonique : **`approval_verifier_v2`** (vérification) + `approval_policy`/`approval_scopes`
  comme données d'entrée ; cible réelle `yourcut/mcp/approve.py` + `guard.py` +
  `agent_loop.py` (le câblage approbation agent_loop est justement le reste connu).
  `jti_store_v2` canonique pour l'anti-rejeu, cible `yourcut/connexion/` + `quantum_connection/`.
  `journal_audit_sim`/`journal_undo_sim` → fusion dans `yourcut/core/journal.py` existant.
- À geler : `approval_verifier` v1, `approval_chain_sim`, `approval_cas_sim`,
  `approval_resolver_sim`, `agent_loop_approval_sim`, `p0_approbation` (absorbé),
  `jti_store` v1. `ed25519_core_sim`, `crypto_copies_gate_sim`, `claim_send_sim`,
  `gel_reservation_sim`, `plan_expire_sim` : ne pas étendre tant qu'aucun appelant réel
  n'existe (spéculatif).

### 4.2 Catalogue / normalisation (28)

- Existant : `ai_tool_mapping` (+v2), `ai_tool_golden96`, `ai_tool_migration_sim`,
  `alias_outils`, `animation_alias_sim`, `registre_outils` (+v2), `spec_normalizer` (+v2),
  `spec_migration_sim`, `normalisation_imports` (+v2), `effect_catalogue` (+v2),
  `effet_params_sim`, `index_generator`, `matrix_builder_v2`, `resolution_matrice` (+v2),
  `validateur_matrice` (+v2), `manifest_diff`, `renommage_rapports`,
  `statuts_correction_sim`, `operations_semantiques_sim`, `scopes_toolslist_sim`.
- **Zone saturée n°2** : la matrice 1320 est classée 150/150, mais 6 prototypes
  (matrix_builder, resolution, validateur ×2 versions) continuent de la re-décrire.
- Canonique : **`ai_tool_mapping_v2`** + `ai_tool_golden96` (jeu de référence) pour le
  mapping outils ; **`spec_normalizer_v2`** pour la normalisation de spec ;
  **`effect_catalogue_v2`** pour les effets. Cible : `yourcut/core/catalog.py` et
  `yourcut/catalogues/` (JSON existants), pas un nouveau registre.
- À geler : toutes les v1 du §3, `matrix_builder_v2`, `resolution_matrice(_v2)`,
  `validateur_matrice(_v2)` une fois la matrice figée (outillage de production de la
  matrice, pas du produit), `renommage_rapports`, `statuts_correction_sim`,
  `ai_tool_migration_sim`, `spec_migration_sim`, `animation_alias_sim` (absorbé par
  `alias_outils`).

### 4.3 Média / QC (56 — plus grosse famille)

- Existant : 24 `*_qc_sim` (av_sync, black_freeze, chapter, compression_artifact,
  container, effect_density, flash, frame_rate, image_noise, letterbox,
  loudness_dynamics, loop_seam, safe_zone, stereo_phase, subtitle, temporal_artifact,
  text_density, thumbnail, timeline, transition, voiceover_timing…), plus détection
  (`face_detect`, `object_detect`, `logo_detect`, `text_detect`, `ocr`),
  couleur (`color_curves/palette/scope_contract/wheels`, `lut_manager`, `hdr_tonemap`,
  `chroma_key`), média (`media_dedupe`, `media_relink`, `proxy_media`, `asset_import`,
  `asset_organization_qc`, `multicam_sync`, `scene_analyze`, `stabilisation`,
  `horizon_stabilize`, `mask_shape`, `tracking_masque`, `watermark`, `continuity_check`).
- **Zone saturée n°3** : un prototype QC par défaut possible, aucun moteur commun ;
  risque de 24 modules quasi identiques (seuil → verdict) intégrés un par un.
- Canonique : **aucun des 24 seul** — créer le socle commun dans `yourcut/qa/`
  (existant : `analyze.py`, `runner.py`, `presets/`) avec un contrat unique
  « mesure → seuil → verdict », puis porter chaque `_qc_sim` comme une règle du socle,
  par lots. Priorité d'intégration : `container_qc`, `av_sync_qc`, `black_freeze_qc`,
  `loudness_dynamics_qc` (défauts bloquants à l'export), le reste ensuite.
- À geler : les `_qc_sim` cosmétiques tant que le socle n'existe pas
  (`text_density`, `effect_density`, `loop_seam`, `thumbnail_qc`…), les 4 `color_*_sim`
  comme modules séparés (une seule surface couleur, cf. `p1_couleur`), détections
  `logo/text/object_detect` (moteur séparé probable, pas logique pure).

### 4.4 Audio (29)

- Existant : `audio_analyze/automation/click_qc/denoise/distortion_qc/eq_comp/event/
  filters/meter_ducking` (9 `audio_*`), `loudness_dynamics_qc`, `stereo_phase_qc`,
  `qa_loudness_sim`, `silence_cut`, `scenes_silences`, `beat_sync`, `stems_separate`,
  `speaker_diarization`, `dialogue_restore`, `speech_intelligibility`,
  `music_generate`, `music_structure`, `sfx_generate`, `voix_tts`, `voice_translate`,
  `voiceover_timing_qc`, `voice_consent_v3`, `p0_voix`, `p0_captions_voix`, `p1_audio`.
- Doublon évident : **loudness × 3** (`loudness_dynamics_qc_sim`, `qa_loudness_sim`,
  doc `qa-loudness-sim.md`) ; voix éclatée en 6 prototypes.
- Canonique : `audio_analyze_sim` + `loudness_dynamics_qc_sim` comme noyau mesure,
  cible `yourcut/qa/` (même socle qu'en 4.3) ; `silence_cut_sim`/`scenes_silences_sim`
  vers `yourcut/engines/silences/` (existant) ; voix : `voice_consent_v3_sim` comme
  garde-fou unique devant `voix_tts_sim`, cible `yourcut/captions/` pour le volet texte.
- À geler : `qa_loudness_sim` (doublon), `audio_event_sim`, `audio_automation_sim`,
  `music_structure_sim` (spéculatifs), `p0_voix`/`p1_audio` comme modules (absorbés).

### 4.5 IA génération (32)

- Existant : `image_generate`, `video_generate`, `music_generate`, `sfx_generate`,
  `broll_generate` + `broll_plan`, `auto_edit_plan`, `storyboard`, `upscale`,
  `colorize`, `background_remove`, `frame_interp`, `image_restore`, `object_remove`,
  `emotion_analyze`, `hook_analysis`, `pacing_analysis`, `highlights`,
  `script_redundancy`, `video_summary`, `transcription_contract`, `captions_burnin`,
  `captions_translate`, `miniature`, `reframe_vertical`, `camera_motion`,
  `vitesse_ramp`, `language_id`, `p1_ia_media`.
- Saturation : chaque génération a son `_sim` alors que le vrai blocage est le moteur
  (modèle, licence, BYOK) — la logique pure ne prouve rien de livrable ici.
- Canonique : **`transcription_contract_sim`** + `captions_burnin/translate` (chaîne
  texte prouvable sans modèle lourd, cible `yourcut/captions/`) et `auto_edit_plan_sim`
  comme planificateur unique absorbant `broll_plan`, `storyboard`, `pacing_analysis`,
  `highlights`. Toute génération média passe derrière `ia_media_licence_gate_sim` (4.1).
- À geler : `image/video/music/sfx/broll_generate_sim` comme modules séparés (un seul
  contrat de génération à définir quand un moteur réel est choisi), `emotion_analyze`,
  `hook_analysis`, `script_redundancy`, `video_summary`, `miniature` (analyse spéculative).

### 4.6 Packaging / release (44 — deuxième famille)

- Existant : `windows_assoc`, `windows_staging`, `wix_repro`, `ci_gate` (+v2),
  `g1_processus` (+v2), `notices_bundle`, `notices_bundle_gate`, `notices_collecteur`,
  `release_notes_gate`, `export_route`, `batch_export`, `animated_export`,
  `render_queue`, `queue_alignement`, `queue_manager_wrapper`, `jobs_peek`,
  `jobs_idempotence_v2`, `publish_callback/metadata/reconcile`, `interchange`,
  `project_archive`, `projet_migration`, `storage_budget`, `sauvegarde_executor`,
  `sauvegarde_partition`, `autosave_recovery`, `preview_contract`, `template_render`,
  `preset_manager`, `theme_clair_gate`, `fond_prefs`, `accessibilite_gate`,
  `ui_only_gate`, `integration_gate`, `moteurs_separes`, `cloture_executor`,
  `cloture_managers_v2`, `sequence_cloture`, `p0_export`, `p0_mlt`, `p0_templates`,
  `p0_apercus`, `p1_interface`.
- Doublons évidents : notices × 3, queue × 3 (+ `queue.json`, `queue_manager.py` dans
  docs), cloture × 3, publish × 3, sauvegarde × 2 (+ 4 docs sauvegarde).
- Canonique : **`ci_gate_v2`** (porte CI/release), **`notices_collecteur`** seul pour les
  notices (bundle et gate deviennent ses étapes), **`jobs_idempotence_v2`** fusionné dans
  `yourcut/core/idempotence.py` existant, `export_route_sim` + `batch_export_sim` vers
  `yourcut/export/` existant. Windows : `windows_staging_sim` seul (assoc/wix = étapes).
- À geler : `ci_gate` v1, `g1_processus` v1, `notices_bundle(_gate)`,
  `queue_alignement`, `queue_manager_wrapper`, `jobs_peek`, `cloture_*`,
  `sequence_cloture`, `sauvegarde_partition`, `integration_gate`, `ui_only_gate`,
  `theme_clair_gate`, `accessibilite_gate` comme modules (ce sont des règles de
  revue, pas du produit), tous les `p0_*/p1_*` absorbés par leur famille.

### 4.7 Connexion (9 — famille la plus saine)

- Existant : `connexion_revocation_sim`, `jwks_fetch_gate`, `jti_store` (+v2),
  `jti_burned_status`, `claim_send_sim`, `scopes_toolslist_sim`, `p0_mcp`, `p1_connexion`.
- Canonique : **`jti_store_v2`** + `connexion_revocation_sim`, cible `yourcut/connexion/`
  (existant, avec `service.py`/`modele.py`) et `yourcut/quantum_connection/contract.py`.
  Rappel : MCP `yourcut.*` non déployé, en toute dernière étape (décision Nlox) —
  donc intégration locale seulement, aucune exposition.
- À geler : `jti_store` v1, `jti_burned_status` (absorbé par v2), `claim_send_sim`,
  `scopes_toolslist_sim`, `p0_mcp`, `p1_connexion` comme modules.

### 4.8 Hors familles : `agent_001`…`agent_150` (150 dossiers)

Un dossier par rapport catalogue (ex. `agent_001/project_lifecycle.py` + `spec.json` +
test). C'est la matière première des 850 « codées non prouvées » de la matrice, pas
150 modules à intégrer tels quels : à traiter comme **réservoir** où chaque famille
ci-dessus puise, puis geler en bloc. Aucun nouvel `agent_NNN`, aucun nouveau rapport
par agent. Même gel pour `docs/catalogue/agents/` (150 JSON) et les `qa-0xx-0xx.md`
par tranches (5 documents).

## 5. Ordre d'intégration proposé (arrêt des boucles)

1. **Gel documentaire immédiat** : plus de `plan-*`/`qa-plan-*`/`plan-corrections-*`/
   `synthese-*`/`checkpoint-*` sur le catalogue. `INDEX.md` périmé (54 vs 329) :
   le régénérer une fois par script ou le geler, pas le maintenir à la main.
2. **Approbation d'abord** (4.1) : brancher `approval_verifier_v2` dans
   `yourcut/mcp/agent_loop.py` — c'est le verrou de toutes les écritures IA.
3. **Socle QC unique** (4.3/4.4) dans `yourcut/qa/`, règles portées par lots.
4. **Mapping outils** (4.2) : `ai_tool_mapping_v2` + golden96 vers `core/catalog.py`.
5. **Packaging** (4.6) : `ci_gate_v2` + notices collecteur, quand la release de test
   doit être partagée.
6. **Connexion locale** (4.7), **texte/captions** (4.5). Génération média en dernier,
   quand un moteur réel + licence sont choisis.

Chaque intégration = un import réel depuis le code produit + un test bout en bout,
pas un nouveau prototype ni un nouveau document. Preuve de fin d'étape : le compteur
« imports de `yourcut.catalogue` hors catalogue » passe de 0 à ≥ 1, ou le prototype
est absorbé et gelé.

## 6. Limites (passe critique)

- Classification **par noms uniquement** : deux prototypes aux noms différents peuvent
  contenir la même logique, et un `_v2` peut ne pas couvrir sa v1 (cas signalés
  `normalisation_imports`, `registre_outils`). Aucun diff de contenu fait ici.
- Aucun test exécuté (consigne) : « canonique » = choix d'intégration proposé,
  pas « prouvé fonctionnel ». Les tailles en lignes sont un indice, pas une preuve.
- Arbre en mouvement : +6 dossiers en ~1 minute, 266 fichiers non commités ;
  les comptes par famille datent de 16:52 CET et dérivent déjà.
- Les familles se recouvrent ; leurs comptes ne s'additionnent pas au total.
- Rien n'a été supprimé, déplacé ni modifié hors ce fichier ; « archiver » reste
  une proposition à valider (gel d'abord, suppression seulement sur décision de Nlox).
