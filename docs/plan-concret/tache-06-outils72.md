# Tâche 6/13 — Outils canoniques 72 : vague 1 branchée (2026-12-21)

Zone exclusive respectée : `yourcut/mcp/registry.py`,
`yourcut/mcp/registry_tools.py` (nouveau, adaptateurs),
`yourcut/mcp/tests/test_registry.py`,
`yourcut/mcp/tests/test_registry_tools.py` (nouveau), ce checkpoint.
Aucun commit/push. Approbation/`write_path` (tâche 3) et CLI
(tâche 12) non touchés ; `server.py` non touché (autre agent dessus).

## Compte exact

Cœur gelé inchangé : **72 = 38 + 12 + 19 + 1 + 2**
(base 38, A–D 12, E 19, normalisation 1, H 2).

| État | Avant | Après vague 1 |
|---|---|---|
| Base branchés (serveur local) | 32 | 32 |
| Base déclarés non branchés | 6 | 6 |
| **Canoniques branchés** | **0 / 34** | **8 / 34** |
| Canoniques restants (refus honnête) | 34 | **26** |
| Total branché du cœur | 32 / 72 | **40 / 72** |

Preuve : `python3 -m yourcut.mcp.registry` → `registre_erreurs: []`,
`matrice_ok: true`, compteur `branche_reel 40`
(`branche_base 32`, `branche_canonique 8`),
`canonique_non_enregistre 26`, exit 0.

## Vague prioritaire branchée : 8 lecture seule, moteurs réels

Choix : les canoniques `read` adossés à un moteur/catalogue déjà
réel du dépôt, utiles avant/après un rendu approuvé. Aucune
écriture → aucun contournement de l'approbation contenu exact.

| Outil | Moteur réel | Schéma typé |
|---|---|---|
| `template_list` | `templates.catalogue.build_catalogue` (6 templates validés) | `category` enum fermé, `limit` borné |
| `preset_list` | `export.presets` (7 presets fermés) | `container` enum mp4/mov |
| `qa_catalog_list` | presets `qa/presets/*.json` + 16 codes émis par `qa.analyze` (égalité vérifiée contre la source) | aucun argument |
| `qa_check` | `core.read_tools.qa_report` (intégrité bundle, étiquetée, pas analyse de rendu) | `project_id` pattern |
| `qa_file_check` | `qa.analyze.analyze` (ffprobe, noir/gel/silence, LUFS/TP), fichier confiné à la racine, symlink refusé | `file`, `preset_id` enum, durée attendue bornée |
| `render_estimate_size` | débit du preset × durée (`duration_ms` xor `project_id`), hypothèses déclarées ; ProRes sans dimensions = refus `estimate_unavailable` | preset enum 7, bornes |
| `render_estimate_time` | modèle Mpix-images/s, intervalle, `calibrated: false` déclaré | idem |
| `export_preview` | `jobs_render.validate_render_params` + preset + taille estimée + avertissements, **zéro mutation prouvée par hash du bundle** | paramètres render typés |

Dispatch `CanonicalTools.call` : garde brute d'abord
(`command_run`/`ui_*`/clés brutes → `raw_command_refused` via
`guard.py`), alias jamais outil, hors-cœur refusé, base renvoyée au
serveur local, schéma fermé validé avant moteur
(`additionalProperties: false`, enums, bornes, patterns).

## 26 restants : refus typé honnête `tool_not_available` + raison

- **Écriture (approbation tâche 3, vague suivante)** :
  `text_update`, `clip_speed_set`, `lut_apply`,
  `color_match_apply`, `audio_ducking_create`,
  `audio_dialogue_restore_create`, `template_render_create`,
  `render_batch_create`, `interchange_import`,
  `thumbnail_generate`, `audio_normalize_create`.
- **Moteur absent** : `color_scope_list` (scopes), `lut_list`,
  `lut_diff_get` (parseur .cube), `audio_meter_list` (mètres temps
  réel ; loudness mesurée via `qa_file_check`),
  `captions_generate`, `voice_synthesize` (tâche moteurs).
- **Store/compte absent** : `preset_create`, `preset_delete`
  (catalogue fermé), `job_priority_set` (store jobs sans priorité),
  `publish_create`, `publish_list`, `publish_metric_get`,
  `publish_update`, `publish_cancel`,
  `publish_metadata_generate` (aucun compte plateforme connecté).

Chaque refus est testé (26/26, code + raison non vide).

## Preuves (evidence-based-completion)

- `python3 -m unittest yourcut.mcp.tests.test_registry_tools` :
  **13 tests OK** (55 s ; un test par outil branché, dont
  `qa_file_check` sur MP4 synthétique 1080×1920 réel analysé par
  ffmpeg, confinement `../` + symlink refusés, export_preview sans
  mutation par hash).
- `python3 -m unittest yourcut.mcp.tests.test_registry` :
  **12 tests OK** (compteurs mis à jour 40/8/26, gel, matrice
  stricte 1320 lignes, survente détectée).
- `python3 -m yourcut.mcp.registry` : exit 0, erreurs `[]`.

## Non vérifié / reste

- **Exposition serveur** : les 8 adaptateurs ne sont pas encore
  dans `tools/list`/`tools/call` de `yourcut.mcp.server` (hors zone
  tâche 6, fichier en cours chez un autre agent). Étape
  d'intégration : brancher `registry_tools.tool_specs()` +
  `CanonicalTools.call` dans le serveur, scope read, puis retester
  via stdio. `valider_serveur_reel` accepte déjà un canonique
  branché exposé et refuse tout non-branché exposé.
- Estimations non calibrées sur l'appareil de Nlox (déclaré dans
  les réponses) ; QA fichier prouvée sur synthétique seulement.
- Vagues suivantes : écriture via approbation (11), moteurs
  scopes/LUT/mètres/captions/voix (6), stores presets/jobs/
  publication (9). Total restant : 26.
- Matrice 1320 non promue : aucun statut `disponible_prouvee_ia`
  ajouté (l'exposition serveur reste à prouver).
