# Agent 6/15 vague 2 — Preuves 83 outils dispatch + réconciliation matrice 1320

Date : 2026-12-23. Zone : preuves/matrice uniquement (nouveaux fichiers
ci-dessous, aucun code produit, aucun commit/push, arbre partagé vérifié
avant écriture). HEAD au moment du passage final : `3564f4c`.
Skill : `evidence-based-completion` (exécution réelle, non-vérifié listé).

Fichiers produits (nouveaux, non commités) :

- `docs/catalogue/vague2/agent-06-harnais-preuves-83.py` — harnais rejouable.
- `docs/catalogue/vague2/agent-06-preuves-83-resultats.json` — sorties
  résumées des 83 appels comptés + 45 appels setup étiquetés.
- `docs/catalogue/vague2/agent-06-reconciliation-matrice.py` — audit
  MD/JSON en dry-run par défaut, correction `--apply` prête (non lancée,
  voir §3).
- Ce rapport.

## 1. Harnais 83/83 — méthode

Commande : `python3 docs/catalogue/vague2/agent-06-harnais-preuves-83.py
--out docs/catalogue/vague2/agent-06-preuves-83-resultats.json`
(exit 0, 105,0 s au passage final).

- Surface dispatch relue par la CLI elle-même (`tools list`, scopes
  read+write) : **83 outils**, aucun manquant, aucun en trop, aucun
  doublon compté (le harnais échoue sinon).
- Une commande réelle par outil via la CLI locale one-shot
  (`python3 -m yourcut.cli --root <temp> --scope read --scope write
  --json call yourcut.<outil> --args ...`), sauf les 4 `job_*` en
  session CLI JSONL (serveur vivant requis pour le suivi de jobs,
  documenté dans la CLI). Projet temporaire jetable, médias synthétiques
  ffmpeg réels (vidéo 180×320 2 s + sine, voix/musique wav, image png,
  LUT .cube identité), racine supprimée en fin de passage.
- Écritures à approbation d'action : premier appel refusé
  `approval_required` (vérifié à chaque fois), approbation par processus
  séparé `yourcut approve` avec hash exact, second appel compté.
  Écritures à plan : `plan_preview` + approbation hash exact + apply.
  Aucune approbation contournée, aucun secret.
- Appels setup (45, étiquetés dans le JSON, non comptés dans les 83) :
  4 `asset_import` supplémentaires (voix/musique/image/LUT), 1
  `timeline_apply_operations` d'ajustement d'adjacence, 40 `job_start`
  pour saturer les 2 workers et obtenir un job `queued` pour
  `job_priority_set`. Les lectures de révision (`project_get`) et les
  `plan_preview` de setup ne sont pas comptés non plus.

**Bilan passage final : 74 ok, 9 refus structurés honnêtes, 0 échec.**

## 2. Tableau des 83 résultats

| # | outil | mode | résultat | code erreur | note |
|---|---|---|---|---|---|
| 1 | `yourcut.effect_catalog` | lecture one-shot | ok |  |  |
| 2 | `yourcut.transition_catalog` | lecture one-shot | ok |  |  |
| 3 | `yourcut.template_list` | lecture one-shot | ok |  |  |
| 4 | `yourcut.preset_list` | lecture one-shot | ok |  |  |
| 5 | `yourcut.qa_catalog_list` | lecture one-shot | ok |  |  |
| 6 | `yourcut.audio_plugin_list` | lecture one-shot | ok |  |  |
| 7 | `yourcut.audio_command_list` | lecture one-shot | ok |  |  |
| 8 | `yourcut.render_estimate_size` | lecture one-shot | ok |  |  |
| 9 | `yourcut.render_estimate_time` | lecture one-shot | ok |  |  |
| 10 | `yourcut.qa_sync` | lecture one-shot | ok |  |  |
| 11 | `yourcut.job_list` | lecture one-shot | ok |  |  |
| 12 | `yourcut.qa_file_check` | lecture one-shot | ok |  |  |
| 13 | `yourcut.qa_freeze_check` | lecture one-shot | ok |  |  |
| 14 | `yourcut.qa_contact_sheet_generate` | lecture one-shot | ok |  |  |
| 15 | `yourcut.music_analyze` | lecture one-shot | ok |  |  |
| 16 | `yourcut.asset_scene_list` | lecture one-shot | ok |  |  |
| 17 | `yourcut.project_create` | action approuvée | ok |  | refus sans approbation puis approuvé hash exact |
| 18 | `yourcut.asset_import` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 19 | `yourcut.project_list` | lecture one-shot | ok |  | avant création : refus yourcut_not_linked observé au 1er passage |
| 20 | `yourcut.project_get` | lecture one-shot | ok |  |  |
| 21 | `yourcut.asset_list` | lecture one-shot | ok |  |  |
| 22 | `yourcut.asset_probe` | lecture one-shot | ok |  |  |
| 23 | `yourcut.history_list` | lecture one-shot | ok |  |  |
| 24 | `yourcut.render_status` | lecture one-shot | ok |  |  |
| 25 | `yourcut.qa_report` | lecture one-shot | ok |  |  |
| 26 | `yourcut.lut_list` | lecture one-shot | ok |  |  |
| 27 | `yourcut.lut_diff_get` | lecture one-shot | ok |  |  |
| 28 | `yourcut.color_scope_list` | lecture one-shot | ok |  |  |
| 29 | `yourcut.audio_meter_list` | lecture one-shot | ok |  |  |
| 30 | `yourcut.publish_list` | lecture one-shot | ok |  |  |
| 31 | `yourcut.publish_metric_get` | lecture one-shot | refus structuré | connector_unavailable | connecteur distant absent attendu |
| 32 | `yourcut.qa_check` | lecture one-shot | ok |  |  |
| 33 | `yourcut.plan_preview` | plan (création) | ok |  |  |
| 34 | `yourcut.timeline_apply_operations` | plan approuvé | ok |  |  |
| 35 | `yourcut.timeline_get` | lecture one-shot | ok |  |  |
| 36 | `yourcut.captions_get` | lecture one-shot | ok |  |  |
| 37 | `yourcut.export_preview` | lecture one-shot | ok |  |  |
| 38 | `yourcut.preview_frame` | lecture one-shot | refus structuré | preview_unavailable | aperçu stocké ou refus structuré honnête (la lecture ne rend pas d'image) |
| 39 | `yourcut.preview_contact_sheet` | lecture one-shot | refus structuré | preview_unavailable | planche stockée ou refus structuré honnête |
| 40 | `yourcut.audio_waveform` | lecture one-shot | refus structuré | waveform_unavailable | forme d'onde stockée ou refus structuré honnête (la lecture ne décode pas) |
| 41 | `yourcut.clip_split` | plan approuvé | ok |  | plan approuvé hash exact |
| 42 | `yourcut.clip_trim` | plan approuvé | ok |  | plan approuvé hash exact |
| 43 | `yourcut.clip_move` | plan approuvé | ok |  | déplacement réel avant pose de la transition (après, batch_failed adjacence observé au 1er passage) plan approuvé hash exact |
| 44 | `yourcut.transition_set` | plan approuvé | ok |  | plan approuvé hash exact |
| 45 | `yourcut.effect_add` | plan approuvé | ok |  | plan approuvé hash exact |
| 46 | `yourcut.effect_update` | plan approuvé | ok |  | plan approuvé hash exact |
| 47 | `yourcut.keyframe_set` | plan approuvé | ok |  | plan approuvé hash exact |
| 48 | `yourcut.color_update` | plan approuvé | ok |  | plan approuvé hash exact |
| 49 | `yourcut.audio_mix_update` | plan approuvé | ok |  | plan approuvé hash exact |
| 50 | `yourcut.captions_update` | plan approuvé | ok |  | plan approuvé hash exact |
| 51 | `yourcut.text_update` | plan approuvé | ok |  | plan approuvé hash exact |
| 52 | `yourcut.clip_speed_set` | plan approuvé | ok |  | plan approuvé hash exact |
| 53 | `yourcut.audio_normalize_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 54 | `yourcut.audio_dialogue_restore_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 55 | `yourcut.audio_ducking_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 56 | `yourcut.thumbnail_generate` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 57 | `yourcut.lut_apply` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 58 | `yourcut.color_match_apply` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 59 | `yourcut.template_render_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 60 | `yourcut.preset_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 61 | `yourcut.preset_delete` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 62 | `yourcut.publish_metadata_generate` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 63 | `yourcut.captions_generate` | action approuvée | refus structuré | engine_unavailable | moteur whisper provisionné ou refus structuré honnête |
| 64 | `yourcut.voice_synthesize` | action approuvée | refus structuré | engine_unavailable | moteur voix provisionné ou refus structuré honnête |
| 65 | `yourcut.voice_generate` | action approuvée | refus structuré | write_not_available | moteur voix provisionné ou refus structuré honnête |
| 66 | `yourcut.audio_session_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 67 | `yourcut.audio_session_get` | lecture one-shot | ok |  |  |
| 68 | `yourcut.audio_session_update` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 69 | `yourcut.audio_bounce_create` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 70 | `yourcut.export_interchange` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 71 | `yourcut.interchange_import` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 72 | `yourcut.render_create` | action approuvée | ok |  | rendu ffmpeg réel attendu (wait session one-shot) refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 73 | `yourcut.render_batch_create` | action approuvée | ok |  | jobs de lot lancés en one-shot (meurent avec le processus, documenté CLI) refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 74 | `yourcut.publish_create` | action approuvée | ok |  | paquet local seulement (artefact art_* mp4 de lut_apply ; render_* refusé format invalide au 1er passage), aucune publication réelle refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 75 | `yourcut.publish_update` | action approuvée | refus structuré | connector_unavailable | connecteur distant absent attendu |
| 76 | `yourcut.publish_cancel` | action approuvée | refus structuré | connector_unavailable | connecteur distant absent attendu |
| 77 | `yourcut.history_undo` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 78 | `yourcut.history_redo` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 79 | `yourcut.project_snapshot` | action approuvée | ok |  | refus sans approbation vérifié (approval_required), puis approuvé hash exact |
| 80 | `yourcut.job_start` | session CLI JSONL | ok |  |  |
| 81 | `yourcut.job_priority_set` | session CLI JSONL | ok |  |  |
| 82 | `yourcut.job_status` | session CLI JSONL | ok |  |  |
| 83 | `yourcut.job_cancel` | session CLI JSONL | ok |  | job déjà terminé : annulation idempotente ou refus structuré |

### Les 9 refus structurés (documentés, pas des succès)

1. `publish_metric_get`, `publish_update`, `publish_cancel` —
   `connector_unavailable` : aucun connecteur plateforme injecté côté
   hôte, aucune valeur inventée, approbation publication fermée
   hors-ligne. `publish_create` en revanche réussit en **paquet local
   seulement** (artefact `art_*` mp4 de `lut_apply`) : ne prouve aucune
   publication réelle.
2. `preview_frame`, `preview_contact_sheet`, `audio_waveform` —
   `preview_unavailable` / `waveform_unavailable` : aucun aperçu/forme
   d'onde **stocké** dans le bundle, et la lecture ne rend/décode pas.
   Le chemin « ok » de ces 3 lectures n'est donc **pas prouvé** par ce
   harnais ; seul le refus honnête l'est.
3. `captions_generate` (`engine_unavailable`, faster-whisper non
   provisionné : `YOURCUT_CAPTIONS_PYTHON`/`YOURCUT_CAPTIONS_MODEL_DIR`),
   `voice_synthesize` (`engine_unavailable`) et `voice_generate`
   (`write_not_available`, runner Kokoro non provisionné :
   `YOURCUT_KOKORO_PYTHON`/`YOURCUT_KOKORO_MODEL_DIR`) : refus avant
   approbation, rien téléchargé. Le chemin « ok » voix/captions n'est
   pas prouvé sur cette machine.

### Échecs des passages intermédiaires (corrigés côté harnais, consignés)

- `project_list` avant création : `yourcut_not_linked` (refus réel,
  déplacé après création, ok ensuite).
- Lectures avant montage : `timeline_not_found` / `captions_not_found`
  (déplacées après `timeline_apply_operations`, ok ensuite).
- `clip_move` après pose de transition : `batch_failed` « clips non
  adjacents » — déplacement réel fait avant la transition, adjacence
  rétablie par trim setup de `clip_1`.
- Clip image superposé sur V2 : `render_create` refusé
  `render_not_supported` « composition multi-pistes non modélisée,
  refus plutôt que perte silencieuse » (refus honnête du produit,
  clip retiré du scénario ; rendu final ok).
- `preset_create` : `preset_id` doit suivre le format `user-*`.
- `publish_create` : `artifact_id` doit être un `art_*` (un `render_*`
  est refusé `invalid_argument`).
- `job_priority_set` : course réelle — `job_not_queued` si le job est
  déjà `running` (observé 2 passages sur 4) ; stable avec file setup
  de 40 jobs. À connaître pour tout test CI de cet outil.
- Collision de clé d'idempotence setup/compté : refus
  `idempotency_conflict` correct, clés rendues uniques dans le harnais.

## 3. Réconciliation matrice MD (33/871/282) vs JSON (10/860/316)

Audit exécuté (`agent-06-reconciliation-matrice.py`, dry-run, exit 0) :

- 1320 lignes des deux côtés, ids 1–1320. MD : 33
  `disponible_prouvee_ia`, 871 `codee_non_prouvee`, 282 `a_creer`, 82
  `moteur_separe`, 52 `materiel_cloud_licence`. JSON
  (`docs/catalogue/agents/agent-*.json`) : 10 / 860 / 316 / 82 / 52.
- **57 écarts de statut**, tous dans le même sens : 23
  `codee_non_prouvee -> disponible_prouvee_ia` (ids 38, 43, 127, 135,
  136, 137, 138, 139, 140, 192, 200, 289, 344, 386, 418, 494, 585,
  657, 667, 820, 1007, 1008, 1010) et 34 `a_creer -> codee_non_prouvee`.
  Cause : le flux prévu est JSON -> MD (`docs/catalogue/build_matrix.py`,
  preuve tronquée à 160 caractères dans le MD), mais les promotions du
  2026-12-22 ont été éditées dans le MD seul. Le MD est donc une vue
  **avec perte** (preuve tronquée) mais à jour en statuts ; le JSON est
  complet mais périmé. Régénérer le JSON depuis le MD détruirait les
  preuves : interdit.
- `test_registry.py::lignes_matrice()` lit le JSON : le test verrouille
  l'ancienne matrice (10 prouvées, ids [1, 2, 11, 25, 31, 35, 74, 88,
  116, 121]) et ne voit pas les 23 promotions.
- **`valider_matrice` id 1010 : résolu, vérifié par exécution.**
  L'agent 8 (HEAD `2c08953`) voyait `ok=False`,
  `prouvee_sur_vendue:id=1010` car `render_create` était
  `declare_non_branche`. Depuis le commit `3564f4c` (« voice/render/
  export branches, 83/83 dispatch »), `declare_non_branche=0` et
  `valider_matrice` rend **`ok=True`, 0 erreur sur les deux sources**
  (JSON : 140 références `branche`, 1202 `propose_hors_registre`, 1107
  noms proposés ; MD : 142 / 1198 / 1104). De plus ce harnais a exécuté
  `yourcut.render_create` en ok (rendu ffmpeg réel approuvé, preset
  `yourcut-shorts` 180×320) et `yourcut.job_status` en ok : la preuve
  outil de la ligne 1010 est jointe ici, sans reclassement de ma part
  (le MD la dit déjà prouvée, le JSON non).

### Correction proposée (prête, non appliquée — décision coordinateur)

Non appliquée pour deux raisons explicites : (1) appliquer les 57
reclassements dans le JSON sans preuve exécutée jointe **par ligne**
violerait la consigne de cette vague (les preuves MD du 2026-12-22 sont
citées, je ne les ai pas toutes rejouées ligne par ligne) ; (2) le
verrou `test_registry.py` est hors zone preuves/matrice et deviendrait
rouge dans l'arbre partagé tant que son propriétaire ne le met pas à
jour dans le même commit.

Correction exacte, en un geste coordonné :

1. `python3 docs/catalogue/vague2/agent-06-reconciliation-matrice.py
   --apply` : rétro-porte dans le JSON, pour les seules 57 lignes en
   écart, statut/outil/prochaine action du MD et **ajoute** la preuve MD
   à la preuve JSON existante (aucun écrasement), puis régénère le MD
   via `build_matrix.py`. Effet attendu : JSON = MD = 33/871/282/82/52,
   `valider_matrice` ok sur les deux.
2. Même commit, propriétaire registre : `test_registry.py`
   `prouvees_ia` 10 -> 33, statuts a_creer 282, codee_non_prouvee 871,
   disponible_prouvee_ia 33, materiel_cloud_licence 52,
   moteur_separe 82 ; ids prouvées = [1, 2, 11, 25, 31, 35, 38, 43, 74, 88, 116, 121, 127, 135, 136, 137, 138, 139, 140, 192, 200, 289, 344, 386, 418, 494, 585, 657, 667, 820, 1007, 1008, 1010].
3. Ensuite seulement, traiter le chantier noms proposés (1104 noms hors
   registre, alias, `_plan`, noms à points — agent 8) : hors zone ici.

**Aucune ligne de la matrice n'a été reclassée par cet agent.**

## 4. Non vérifié (explicitement)

- MCP Quantum live (guide v1.24.0, 197 outils, 90 `yourcut.*`) : non
  appelé ici ; preuve locale CLI uniquement, appareil YourCut/Search
  hors ligne non retesté, aucune QA UI 390 px.
- Chemins « ok » de `preview_frame`, `preview_contact_sheet`,
  `audio_waveform` (aperçu stocké requis), `captions_generate`,
  `voice_synthesize`, `voice_generate` (moteurs non provisionnés sur
  cette machine), `publish_metric_get/update/cancel` (connecteur
  absent) : refus prouvés, succès non prouvés.
- `render_batch_create` : création de lot ok en one-shot, mais les jobs
  du lot meurent avec le processus CLI (documenté) : achèvement des
  rendus du lot non prouvé ici. `render_create` unitaire, lui, est
  prouvé jusqu'à `succeeded` avec `--wait`.
- Les 33 lignes prouvées de la matrice : non rejouées ligne par ligne ;
  ce harnais prouve les 83 outils dispatch (74 ok + 9 refus), ce qui ne
  promeut automatiquement aucune des 871 lignes codées non prouvées.
- Arbre de travail sale (agents parallèles) : les résultats valent pour
  l'arbre tel qu'exécuté le 2026-12-23 au passage final (HEAD
  `3564f4c` + modifications non commitées d'autres agents présentes).
