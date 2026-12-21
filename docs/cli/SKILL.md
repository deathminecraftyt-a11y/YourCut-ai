# YourCut CLI — skill agent

CLI locale YourCut AI by Quantum. Même surface typée que les outils `yourcut.*` du MCP Quantum unique (déploiement en dernière étape). Jamais de commande brute Craft.

```bash
python3 -m yourcut.cli --root <bundles> tools list
python3 -m yourcut.cli --root <bundles> --json call yourcut.project_list --args '{}'
python3 -m yourcut.cli --root <bundles> approve list
```

Cœur gelé : 72 = 38 + 12 + 19 + 1 + 2. Compteur : {"formule": "72 = 38 + 12 + 19 + 1 + 2", "coeur": 72, "zones": {"base": 38, "ad": 12, "e": 19, "normalisation": 1, "h": 2}, "branche_reel": 32, "declare_non_branche": 6, "canonique_non_enregistre": 34, "hors_coeur_reserve": {"hors_k": 2, "hors_systeme": 2, "hors_collab": 13}, "budgets_hors_coeur": {"i": 4, "k": 2, "collab": 13, "systeme": 2}, "plafond_dur": 120, "total_max_possible": 93}

| Outil | Statut | Scope | Description |
|---|---|---|---|
| `yourcut.project_list` | branche | `quantum:yourcut:read` | Liste les projets YourCut liés (bundle local). |
| `yourcut.project_get` | branche | `quantum:yourcut:read` | Détail d'un projet : réglages, documents, compteurs, révision. |
| `yourcut.timeline_get` | branche | `quantum:yourcut:read` | Timeline d'un projet : pistes et clips en ticks, paginés. |
| `yourcut.asset_list` | branche | `quantum:yourcut:read` | Assets d'un projet (par asset_id, jamais par chemin). |
| `yourcut.asset_probe` | branche | `quantum:yourcut:read` | Probe stocké d'un asset, présence locale et hash vérifié. |
| `yourcut.effect_catalog` | branche | `quantum:yourcut:read` | Catalogue des effets (bundle si présent, sinon intégré). |
| `yourcut.transition_catalog` | branche | `quantum:yourcut:read` | Catalogue des transitions (bundle si présent, sinon intégré). |
| `yourcut.history_list` | branche | `quantum:yourcut:read` | Journal d'opérations du projet (append-only, lecture). |
| `yourcut.render_status` | branche | `quantum:yourcut:read` | État des rendus connus du bundle (aucun rendu lancé). |
| `yourcut.qa_report` | branche | `quantum:yourcut:read` | Rapport QA stocké, sinon contrôles d'intégrité du bundle étiquetés avec unverified explicite. |
| `yourcut.preview_frame` | branche | `quantum:yourcut:read` | Référence (id + hash) de l'aperçu stocké le plus proche ; preview_unavailable si aucun, jamais de rendu en lecture. |
| `yourcut.preview_contact_sheet` | branche | `quantum:yourcut:read` | Référence de planche-contact stockée et aperçus paginés. |
| `yourcut.audio_waveform` | branche | `quantum:yourcut:read` | Peaks de forme d'onde stockés, réduits à buckets ; waveform_unavailable si aucun, jamais de décodage en lecture. |
| `yourcut.captions_get` | branche | `quantum:yourcut:read` | Pistes de sous-titres et cues en ticks, paginés par piste. |
| `yourcut.job_status` | branche | `quantum:yourcut:read` | État d'un job local : statut, progression 0..1, message, résultat ou erreur typée. |
| `yourcut.job_list` | branche | `quantum:yourcut:read` | Liste les jobs locaux récents et les kinds disponibles. |
| `yourcut.plan_preview` | branche | `quantum:yourcut:write` |  |
| `yourcut.project_create` | branche | `quantum:yourcut:write` |  |
| `yourcut.timeline_apply_operations` | branche | `quantum:yourcut:write` |  |
| `yourcut.clip_split` | branche | `quantum:yourcut:write` |  |
| `yourcut.clip_trim` | branche | `quantum:yourcut:write` |  |
| `yourcut.clip_move` | branche | `quantum:yourcut:write` |  |
| `yourcut.effect_add` | branche | `quantum:yourcut:write` |  |
| `yourcut.effect_update` | branche | `quantum:yourcut:write` |  |
| `yourcut.audio_mix_update` | branche | `quantum:yourcut:write` |  |
| `yourcut.captions_update` | branche | `quantum:yourcut:write` |  |
| `yourcut.color_update` | branche | `quantum:yourcut:write` |  |
| `yourcut.history_undo` | branche | `quantum:yourcut:write` |  |
| `yourcut.history_redo` | branche | `quantum:yourcut:write` |  |
| `yourcut.project_snapshot` | branche | `quantum:yourcut:write` |  |
| `yourcut.job_start` | branche | `quantum:yourcut:write` |  |
| `yourcut.job_cancel` | branche | `quantum:yourcut:write` |  |
| `yourcut.asset_import` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.transition_set` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.keyframe_set` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.voice_generate` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.render_create` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.export_interchange` | declare_non_branche | `quantum:yourcut:write` |  |
| `yourcut.text_update` | canonique | `quantum:yourcut:write` |  |
| `yourcut.clip_speed_set` | canonique | `quantum:yourcut:write` |  |
| `yourcut.color_scope_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.lut_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.lut_diff_get` | canonique | `quantum:yourcut:read` |  |
| `yourcut.lut_apply` | canonique | `quantum:yourcut:write` |  |
| `yourcut.color_match_apply` | canonique | `quantum:yourcut:write` |  |
| `yourcut.audio_meter_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.audio_ducking_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.audio_dialogue_restore_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.template_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.template_render_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.render_estimate_size` | canonique | `quantum:yourcut:read` |  |
| `yourcut.render_estimate_time` | canonique | `quantum:yourcut:read` |  |
| `yourcut.render_batch_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.export_preview` | canonique | `quantum:yourcut:read` |  |
| `yourcut.interchange_import` | canonique | `quantum:yourcut:write` |  |
| `yourcut.preset_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.preset_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.preset_delete` | canonique | `quantum:yourcut:write` |  |
| `yourcut.job_priority_set` | canonique | `quantum:yourcut:write` |  |
| `yourcut.publish_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.publish_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.publish_metric_get` | canonique | `quantum:yourcut:read` |  |
| `yourcut.publish_update` | canonique | `quantum:yourcut:write` |  |
| `yourcut.publish_cancel` | canonique | `quantum:yourcut:write` |  |
| `yourcut.publish_metadata_generate` | canonique | `quantum:yourcut:write` |  |
| `yourcut.thumbnail_generate` | canonique | `quantum:yourcut:write` |  |
| `yourcut.qa_check` | canonique | `quantum:yourcut:read` |  |
| `yourcut.qa_file_check` | canonique | `quantum:yourcut:read` |  |
| `yourcut.qa_catalog_list` | canonique | `quantum:yourcut:read` |  |
| `yourcut.audio_normalize_create` | canonique | `quantum:yourcut:write` |  |
| `yourcut.captions_generate` | canonique | `quantum:yourcut:write` |  |
| `yourcut.voice_synthesize` | canonique | `quantum:yourcut:write` |  |

Écriture : plan_preview → approbation humaine (`approve`, contenu exact + hash) → outil d'écriture avec plan_id/plan_hash/expected_revision/idempotency_key.

