# Plan du registre canonique des outils `yourcut.*`

- **Statut** : proposition de conception, 2026-12-21. **Aucun outil n'est enregistré
  dans le MCP par ce document**, aucun commit. Gel recommandé par
  `qa-outils-91-150.md` maintenu jusqu'à arbitrage (§9).
- **Entrées** : `qa-outils-91-150.md` (tranche 91–150 : 528 fonctionnalités,
  433 noms distincts proposés, ~1 157 noms sur le catalogue entier) et le registre
  réel vérifié dans le code : **38 outils** plats `yourcut.<nom_underscore>`
  (14 lectures dans `yourcut/core/read_tools.py`, 24 écritures dans
  `yourcut/mcp/server.py` WRITE_TOOL_SPECS).
- **But** : passer de ~1 157 noms proposés à une surface MCP qu'une IA peut
  réellement choisir sans se tromper, sans perdre de fonctionnalité du catalogue :
  une fonctionnalité n'exige pas un outil, elle exige un **chemin d'appel**
  (outil + arguments), ou le statut explicite `ui_only`.

## 1. Principes

1. **Un outil = une intention + un effet + un scope d'approbation.** Si deux
   usages diffèrent par l'effet (lire vs écrire, brouillon vs public, réversible
   vs destructeur), ce sont deux outils ou deux scopes — jamais un argument qui
   change silencieusement le niveau de risque.
2. **Une valeur d'énumération n'est pas un outil.** Format, codec, plateforme,
   genre, rôle, phase, standard : ce sont des arguments `enum`. C'est la règle
   qui absorbe l'essentiel des 433 noms de la tranche (un outil par conteneur,
   par plateforme, par codec audio, par genre…).
3. **Réciproque** : si les schémas d'entrée/sortie sont incompatibles (unités,
   artefacts différents), on scinde même si le nom semblait commun
   (cf. `render_estimate`, §6 P0.1).
4. **Lecture et écriture ne partagent jamais un outil.** Les annotations MCP
   (`readOnly`, `destructive`, `idempotent`) doivent être déductibles du nom.
5. **Simulation sans effet = `*_preview`** : retourne un plan + hash, n'écrit
   rien, ne lance rien (modèle : `plan_preview` existant). Le suffixe `_plan`
   comme nom fourre-tout est banni.
6. **Pas d'outil pour l'UI seule.** Présence, notifications, disposition de
   fenêtres, favoris d'affichage : `ai_tool = ui_only` dans la matrice, pas un
   nom inventé. Le catalogue décrit le produit, le registre décrit la surface IA.
7. **Le registre est la source de vérité**, pas les `spec.json` des agents :
   tout nom absent du registre canonique est rejeté par la matrice (§8).

## 2. Convention de nommage (unique, plate, anglaise, verbe obligatoire)

```
yourcut.<objet>[_<qualificatif>]_<verbe>
regex : ^yourcut\.[a-z][a-z0-9]*(_[a-z0-9]+)+$
```

- **Plat** : un seul point, après `yourcut`. Les 114 noms `yourcut.<ns>.<nom>`
  de la tranche sont convertis (`collab.comment_create` → `comment_create`,
  le domaine vit dans les métadonnées du registre, pas dans le nom).
- **Anglais US** : `customize`, pas `customise` ; aucun nom français
  (`idees_videos`, `personnages`, `qc_montage`… rejetés).
- **Objet au singulier** : `job_*`, jamais `jobs_*` ; `project_*`, jamais
  `projects_*`. Le pluriel ne vit que dans le résultat de `*_list`.
- **Verbe final obligatoire**, choisi dans la liste fermée du §3. Un nom sans
  verbe (`checklist`, `scripts`, `publish.queue`, `audio.mp3`) est invalide.
- **Ordre objet → verbe** : `export_stems` et `audio_export_stems` deviennent
  tous deux un argument de `render_create` (§5.1) ; quand un outil subsiste,
  l'objet précède toujours (`captions_export` n'existe pas, c'est
  `export_interchange(format=srt|vtt)`).
- **Abréviations** : liste blanche courte et définie au registre (`qa`, `fps`,
  `lut`, `srt`, `vtt`, `edl`, `aaf`). Bannis : `qc` (doublon de `qa`, §9),
  `dam`, `mgmt`, `db`, `intl`, `a11y` (→ argument `kind=accessibility`).
- **Synonymes tranchés une fois** : `preset` (pas `profile`, sauf terme métier
  couleur), `qa` (pas `qc`), `handoff` pour les intégrations externes
  (pas `bridge`, pas `integration_*` nu), `template` pour les modèles
  réutilisables de montage, `marketplace` réservé à la distribution.
- **Bannis** : `_manage`, `_handle`, `_process`, `_do`, `_run` (effet
  indéterminable), les suffixes-valeurs (`_mp4`, `_youtube`, `_mp3`), le slash
  (`list/install`), le texte libre dans `ai_tool`.

### Exceptions héritées (les 38 existants, gelés)

Le registre réel contient des noms sans verbe final : `effect_catalog`,
`transition_catalog`, `audio_waveform`, `preview_frame`,
`preview_contact_sheet`, `qa_report`, `render_status`, et un verbe médian :
`timeline_apply_operations`. **Décision proposée : gel, pas de renommage**
(ils sont branchés, testés, documentés) ; la convention s'applique à tout
nouvel outil. Si un renommage a lieu un jour, ce sera en version majeure du
MCP avec alias dépréciés, jamais en silence (arbitrage §9.5). En revanche,
leur **sémantique est resserrée** dès maintenant (§6) : un nom hérité ne
devient pas un fourre-tout.

## 3. Taxonomie des verbes (liste fermée)

| Verbe | Effet | Annotations | Remplace (noms de la tranche) |
|---|---|---|---|
| `_list` | lecture, collection filtrable | readOnly | `_history`, `_calendar`, `_queue`, `_catalogue`, noms nus pluriels |
| `_get` | lecture, un objet par id | readOnly | `_status` (état d'un objet), `_snapshot` lecture, `_report` |
| `_probe` | lecture technique détaillée d'un fichier | readOnly | `_inspect`, `_analyze` descriptif |
| `_check` | verdict + findings, sans correction | readOnly | `_audit`, `_validate`, `_verify`, `_gate`, `compatibility_*` |
| `_estimate_size` / `_estimate_time` | estimation chiffrée, unité dans le nom | readOnly | `render_estimate` ambigu |
| `_preview` | simulation, plan + hash, aucun effet | readOnly | `_plan` (×24), `_settings_set` de simulation |
| `_create` | création d'un objet ou lancement d'un job | écriture | `_new`, `_add` d'objet, un-outil-par-valeur |
| `_update` | modification d'un objet existant | écriture | `_set` générique, `_edit`, `_customise` |
| `_set` | réglage d'une propriété unique nommée | écriture | réservé : `job_priority_set`, `keyframe_set` (existant) |
| `_delete` / `_revoke` / `_cancel` / `_remove` | destruction / révocation / annulation | destructive | `_expire`, `_clear`, `_reset` destructeur |
| `_import` / `_export` | franchissement de frontière fichier | écriture | `export_interchange` détourné pour l'import |
| `_generate` | production par modèle (voix, miniature, métadonnées) | écriture | `_ai_*`, `generate_*` en préfixe |
| `_apply` | application d'un preset/template/opérations | écriture | `_reuse`, `_route` |
| `_send` | envoi vers un tiers identifié | écriture, scope renforcé | `_post_message`, `_share_*` d'envoi |
| `_acquire` / `_release` | verrou collaboratif | écriture | `clip_lock`, `track_lock`, `lock_sequence` |
| `_decide` | décision de revue (approve/reject en argument) | écriture | `review_decide` à cibles multiples → `target_type` |
| verbes métier existants | `trim`, `split`, `move`, `undo`, `redo`, `start` | selon outil | conservés ; tout nouveau verbe métier exige une entrée au registre justifiant pourquoi un verbe générique ne suffit pas |

Règle d'ajout de verbe : un verbe nouveau n'entre dans la liste que s'il
change les annotations ou le scope par rapport au verbe générique le plus
proche. Sinon, c'est un argument.

## 4. Cible de nombre d'outils

| Palier | Nombre | Contenu |
|---|---:|---|
| Actuel branché | **38** | registre réel, gelé |
| V2 cible | **~72** | + familles export/publish/collab/qa du §5, branchées par vagues prouvées |
| Maturité catalogue entier | **~103** (fourchette 90–115) | les 1 320 fonctionnalités couvertes par outil+arguments ou `ui_only` |
| **Plafond dur** | **120** | tout ajout au-delà exige une fusion ou un retrait dans la même proposition |

Justification : au-delà d'une centaine d'outils, le coût n'est plus le code
mais le choix — schémas injectés dans le contexte de l'IA appelante, erreurs
de sélection entre quasi-homonymes (le défaut exact mesuré par l'audit :
5 routes d'export concurrentes), scopes d'approbation à tester un par un.
À l'inverse, descendre sous ~70 forcerait des méga-outils à arguments
conditionnels illisibles (§10). La tranche 91–150 (433 noms) doit donc se
résorber en **~32 outils nouveaux pour les quatre familles du §5.1–5.4** (§5), le reste étant des
arguments, des alias vers l'existant, ou du `ui_only`.

Budget par domaine à maturité (indicatif, total 103) : existant 38,
export/rendu/jobs +9, publication +7, collaboration +13, QA +3,
projet/bibliothèque/archive +8, média/métadonnées/templates/plugins/
marketplace/intégrations +10, audio/captions/voix/immersif/automatisation/
système/sécurité +15.

**Divulgation progressive** : le profil MCP par défaut expose le cœur
(38 + export/qa) ; collaboration, publication et marketplace sont des
groupes opt-in activés par l'utilisateur. Le plafond compte la surface
totale, pas seulement le profil par défaut.

## 5. Mapping des familles

### 5.1 Export / rendu / jobs — 5 routes concurrentes → 1 route + réglages

Route unique : **`render_create`** (existant), étendu par arguments, jamais
décliné par format.

| Noms proposés (tranche) | Canonique |
|---|---|
| `render_create` ×22, `export.mp4/mov/mkv/webm/gif/audio_only`, `audio.mp3/aac/flac/…` ×8, `export_h264/hevc/av1/prores` (1–90) | `render_create(container=mp4\|mov\|mkv\|webm\|gif\|audio_only, video_codec=…, audio_codec=mp3\|aac\|flac\|…, width, height, fps, preset_id)` |
| `export_codec_set/container_set/resolution_set/fps_set/bitrate_set`, `export.settings_set` ×4 | arguments de `render_create` ; simulation via `export_preview(settings)` |
| `export_encoding_plan` ×9, `export.preset_route`, « Encodage matériel » ×2 | `export_preview` (plan d'encodage + encodeur choisi, sans effet) ; liste des encodeurs : `system_encoder_list` |
| `export.render_batch` ×8, « Rendu en arrière-plan » ×2 (`render.background`) | `render_batch_create(items=[…], execution=foreground\|background)` ; un rendu simple en arrière-plan = `render_create(execution=background)` |
| `delivery_*_export` ×7 (broadcast/HDR/SDR/DCP/IMF) | `render_create(preset_id=<preset broadcast/hdr/dcp/imf>)` + `qa_check(standard=…)` ; aucun outil `delivery_*` |
| `export_stems`, `export_audio_tracks`, `audio_export_stems/tracks` (1–90) | `render_create(output_kind=timeline\|stems\|audio_tracks)` |
| `export_subtitles`, `broadcast_captions_export`, `captions_export` (1–90) | `export_interchange(format=srt\|vtt)` (existant, enum étendu) |
| `export_interchange` détourné (timecode, import API) | voir P0.4 : timecode → `timeline_get`/`clip_*` ; import → **`interchange_import(format=otio\|edl\|fcpxml\|aaf\|xml)`** (nouveau) |
| `export_preset_list`, `export_profile_create`, `format_preset`, `export_preset_reuse` | `preset_list`, `preset_create`, `preset_delete` (presets immuables : modifier = créer une version ; appliquer = `preset_id` dans `render_create`) |
| `job_set_priority` / `jobs_set_priority` | **`job_priority_set`** (singulier, P0.5) |
| ETA via `job_status` détourné | `render_estimate_time` avant lancement ; champ `eta_ms` en sortie de `job_status` (existant) pendant |

Nouveaux outils de la famille : `render_estimate_size`, `render_estimate_time`,
`render_batch_create`, `export_preview`, `system_encoder_list`,
`interchange_import`, `preset_list`, `preset_create`, `preset_delete`,
`job_priority_set` — soit 10, dont 1 (`system_encoder_list`) compté au
budget système : **+9 net** au budget export.

### 5.2 Publication — 38 noms `publish*` → 7 outils

| Noms proposés | Canonique |
|---|---|
| `publish.youtube/tiktok/instagram/facebook/x/linkedin` + Reels/Shorts ×10, `publish.platform`, `integration_publish` | **`publish_create(platform=youtube\|tiktok\|instagram\|facebook\|x\|linkedin, format=video\|short\|reel, account_id, render_id, metadata, visibility=draft\|unlisted\|public, schedule_at?)`** — scope renforcé dès `visibility=public` |
| `automation_publish_enqueue`, `publish.queue`, `publish.schedule`, `publish.calendar` | `publish_create(schedule_at=…)` pour programmer ; **`publish_list(status=queued\|scheduled\|published\|failed, platform?)`** pour file/calendrier/historique |
| `publish.history`, `publish.track` | `publish_list` |
| `publish.performance` | **`publish_metrics_get(publish_id)`** |
| reprogrammation, correction de métadonnées avant envoi | **`publish_update(publish_id, schedule_at?, metadata?)`** |
| dépublication / annulation programmée | **`publish_cancel(publish_id)`** (destructive, scope renforcé) |
| `publish.generate_title`, `title_variants`, `keywords`, `tags`, `generate_hashtags`, `publish.chapters` | **`publish_metadata_generate(kind=title\|description\|tags\|hashtags\|chapters, platform, variants)`** |
| `thumbnail_generate` / `thumbnail_edit` / `thumbnails` | **`thumbnail_generate(render_id, prompt?, source_frame_ms?)`** ; retouche = régénération versionnée, pas un outil `_edit` |
| `publish.errors` | champ `error` de `publish_list`/`publish_metrics_get` |
| comptes/canaux (`accounts.channels/list`) | `integration_account_list(platform?)` (§5.5) |

### 5.3 Collaboration — 33 noms, 2 namespaces → 13 outils

Le préfixe `collab_` est conservé comme objet (domaine à risque propre :
données d'autrui), mais en plat et avec verbe final.

| Noms proposés | Canonique |
|---|---|
| `collab.role_assign`, `project.permissions_set`, `security.project_permissions_set`, `security.user_permissions_set` | **`collab_member_update(project_id, user_id, role=viewer\|editor\|admin\|none)`** — une seule route « permissions par projet » ; `role=none` = retrait, scope renforcé |
| `collab.role_check` ×6 | **`collab_permission_check(project_id, user_id, action)`** (lecture ; les rôles sont des valeurs, pas des outils) |
| membres | **`collab_member_list(project_id)`** |
| `collab.comment_create`, `comment_clip_create`, `comment_timecode_create`, `annotation_create` | **`comment_create(anchor={type=timeline\|clip\|timecode, …}, kind=comment\|annotation, text)`** |
| lecture/résolution de commentaires | **`comment_list`**, **`comment_update(comment_id, text?, status=open\|resolved\|deleted)`** |
| `collab.share_project/media/library/plan`, `share_link_create` (aussi réclamé pour contrôler/expirer), `collab_preview_link_create` | **`share_link_create(resource_type=project\|media\|library\|preview, resource_id, expires_at?, access=view\|comment)`**, **`share_link_list`**, **`share_link_revoke(link_id)`** (expiration forcée = revoke ; contrôle = list) |
| `collab.clip_lock`, `track_lock`, `collab_lock_sequence`, `track_lock_set` (1–90) | **`collab_lock_acquire(resource_type=clip\|track\|sequence, resource_id)`**, **`collab_lock_release(lock_id)`** |
| `collab.review_decide` (modifications et exports), `collab_review` | **`collab_review_create(target_type=changes\|export, target_id)`**, **`collab_review_decide(review_id, decision=approve\|reject, note?)`** |
| `collab_post_message`, `collab_notifications`, `collab_progress`, `collab_deadlines`, présence | `ui_only` par défaut (pas d'outil MCP) ; réouverture seulement sur arbitrage §9.3 |

### 5.4 QA / QC — `qa_*` (11) contre `qc_*` (11) → `qa` seul, 3 outils nouveaux

**Décision : `qa` gagne** (déjà au registre : `qa_report`), `qc_*` devient
alias déprécié partout, y compris agents 1–90.

| Noms proposés | Canonique |
|---|---|
| `qa_report` ×15 (+2 en 1–90), 4 domaines | **`qa_report` resserré** : lecture d'un rapport stocké / intégrité du bundle, exactement son schéma actuel (P0.2). Toute détection nouvelle passe par `qa_check` |
| contrôles broadcast (132), détections audio/image/codec (142), LUFS (553), qualité IA (657), `qc_montage` ×7, `a11y_audit` ×4, `compatibility_check` ×5 | **`qa_check(target_type=project\|timeline, kind=loudness\|silence\|black_frames\|freeze\|captions\|accessibility\|compatibility\|edit\|…, phase=pre_export\|pre_publish, standard?)`** → verdict + findings |
| `export.verify_final`, `export.verify_encoding`, `delivery_standard_check`, `broadcast_gate`, `qa_pre_export_gate`, `qa_post_export_gate` (6 « portes ») | **`qa_file_check(render_id\|file_ref, kind=…, standard=broadcast\|hdr\|dcp\|…, phase=post_export)`** ; « porte » = `qa_check`/`qa_file_check` avec `blocking=true` en argument de politique, pas un outil |
| `checklist` (avant montage / avant publication) | `qa_check(kind=checklist, phase=pre_edit\|pre_publish)` — la phase est un argument obligatoire, pas un homonyme |
| découverte des `kind` et de leurs paramètres | **`qa_catalog_list`** (lecture : kinds, standards, schémas d'arguments par kind) |
| `hardware_list` ×4, `gpu_status`, `hardware_*_check`, `storage_probe`, `quota_status` | `system_capability_list` (matériel/encodeurs/stockage/quota en sections), compté au budget système |

Scission `qa_check` / `qa_file_check` justifiée par le principe 3 : l'un
inspecte le projet avant rendu, l'autre un fichier rendu (codec, niveaux,
conformité standard) — entrées, coûts et moments différents. Au-delà, tout
nouveau contrôle est un `kind`, jamais un outil.

### 5.5 Autres familles (règles d'absorption)

- **Templates/presets/marketplace** : `template_list`, `template_apply(kind=intro\|outro\|workflow\|broadcast\|genre, genre?)`,
  `template_create`, `template_delete` ; `genre_profile_*` ×7 →
  `template_apply(kind=genre, genre=…)` ; marketplace →
  `marketplace_item_list(kind=plugin\|template)`,
  `marketplace_item_install(kind, item_id)` (P0.7 : les 4 noms cachés
  derrière les slashs deviennent 2 outils explicites).
- **Plugins** : `plugin_list` (propriété unique, P0.8), `plugin_install`,
  `plugin_update(enabled?)`, `plugin_remove` ; `plugins.list_compatible` et
  `audio_plugin_list` → `plugin_list(kind=audio\|effect\|…, compatible_only)`.
- **Intégrations** : `integration_*_handoff` ×7, `*_bridge` ×3,
  `integration_*` nus ×11 → `integration_handoff_create(target=photoshop\|illustrator\|after_effects\|…, resource_id)`
  + `integration_account_list`. `illustrator_ai_bridge` disparaît (ambiguïté
  .ai/IA levée par l'argument).
- **Bibliothèque/métadonnées** : `library_list`/`media_library_list`/
  `media_catalogue`/`media_db_query` → `asset_list(source=project\|library\|external, query?)`
  (existant étendu) ; `library_sync(_plan)` → `job_start(kind=library_sync)`
  après `export_preview`-équivalent `library_sync_preview` si simulation
  requise ; `metadata_editorial/production/technical`, `media.metadata.manage`,
  `metadata_update` (1–90) → `metadata_get(scope=…)`, `metadata_update(scope=…)`.
- **Projet/archive/sauvegarde** : `project_duplicate`, `project_archive_create`,
  `project_archive_list`, `project_archive_restore`, `project_export`
  (propriété unique, P0.8) ; `archive_manage`, `backup_incremental/differential/
  restore_selective`, `automation_backup_policy`, `security.backup_encrypt` →
  arguments `mode=full\|incremental\|differential`, `encrypt=true`,
  `selective=[…]` de ces outils, politique = `automation_rule_*` ci-dessous.
- **Automatisation** : `automation_recipe_validate/run`, `script_recipe_*`,
  `macro_define`, `automation_rule_define`, `automation_workflow_validate` →
  `automation_rule_create`, `automation_rule_list`, `automation_rule_check`
  (validation = check), exécution = `job_start(kind=automation_rule)`.
  `subtitles_automate`/`automation_transcribe` → `captions_generate`
  (à côté de `captions_get`/`captions_update` existants).
- **Immersif** : `immersive_*` ×13, `vr_*` ×7, `stereo_*` ×3 → arguments
  `mode=flat\|vr\|stereo360` de `preview_frame`/`preview_contact_sheet`
  (existants) et de `render_create` ; aucun namespace immersif.
- **UI/système** : `ui.*`/`ui_*`, `perf_*`, `cache.*`, raccourcis, favoris →
  `ui_only` sauf lecture système réelle (`system_capability_list`,
  `system_encoder_list`). `shortcuts_list/set` (1–90) et
  `ui.shortcuts_list`/`shortcuts_validate` : un seul propriétaire ou `ui_only`.

## 6. Résolution des P0 nommés

| # | Conflit (audit) | Résolution canonique |
|---|---|---|
| P0.1 | `render_estimate` = espace disque (878) vs temps (1282) | **Scindé** : `render_estimate_size` et `render_estimate_time`. Pas de `kind` discriminant : unités et usages différents, le nom doit porter l'unité |
| P0.2 | `qa_report` ×17, 4 domaines, schéma de lecture unique | `qa_report` = rapport stocké uniquement (schéma actuel gelé) ; détections → `qa_check(kind=…)` / `qa_file_check(kind=…)` (§5.4). Idem `qc_montage`, `compatibility_check`, `a11y_audit`, `hardware_list`, `collab.role_check` → arguments des outils §5.3/§5.4 |
| P0.3 | `job_status` détourné pour l'ETA (877) ; `asset_probe` étendu en silence (825, VFR/CFR) | ETA → `render_estimate_time` + champ `eta_ms` déclaré en sortie de `job_status`. `asset_probe` : extension **déclarée et versionnée** au registre (champs `frame_rate_mode=vfr\|cfr` ajoutés au schéma), jamais implicite |
| P0.4 | `export_interchange` réclamé pour timecode (827) et import/export API (1315) | Timecode → outils timeline/clip existants ; import → `interchange_import` nouveau ; `export_interchange` reste export d'échange seul |
| P0.5 | `job_set_priority` vs `jobs_set_priority` | **`job_priority_set`** seul ; l'autre nom est alias rejeté par le contrôle §8 (singulier/pluriel) |
| P0.6 | `checklist` 2 phases ; `collab.review_decide` 2 cibles ; `share_link_create` pour contrôler/expirer ; `export.render_batch` hors lot | Discriminants obligatoires : `phase`, `target_type` ; contrôle/expiration → `share_link_list`/`share_link_revoke` ; arrière-plan → `execution=background`, lot → `render_batch_create` |
| P0.7 | `marketplace_plugin_list/install`, `marketplace_template_list/install` (outils cachés) ; 41 `ai_tool` en texte libre | `marketplace_item_list(kind=…)` + `marketplace_item_install(kind=…)` écrits en toutes lettres ; `ai_tool` = nom nu seul, paramètres/propositions dans des champs séparés (§8) |
| P0.8 | Re-propositions 1–90 : `plugin_list`, `project_archive`, `project_duplicate`, `project_export` | Propriété unique au registre (`project_archive` → `project_archive_create`) ; les agents ultérieurs référencent, ne redéfinissent pas. Les 10 reprises légitimes d'outils du registre restent des références valides |

## 7. Table d'alias (migration sans casse)

- Chaque nom proposé non canonique reçoit une ligne d'alias :
  `ancien nom → outil canonique + arguments imposés`
  (ex. `export.mp4 → render_create{container:mp4}`,
  `qc_montage → qa_check{kind:edit}`, `jobs_set_priority → job_priority_set`).
- Les alias vivent dans le registre et dans la matrice (affichage), **jamais**
  comme outils MCP enregistrés : une IA ne voit que les noms canoniques.
- Les `spec.json` des agents ne sont pas réécrits en masse à la main : la
  matrice résout l'alias et signale l'écart ; la réécriture mécanique n'a
  lieu qu'après arbitrage §9, en une passe scriptée et vérifiée par diff.
- Un alias qui exige un argument discriminant absent de la fonctionnalité
  d'origine (phase, target_type…) est marqué `alias_incomplet` et bloque la
  fonctionnalité jusqu'à précision — on ne devine pas.

## 8. Contrôle anti-doublon dans la matrice

À brancher dans `docs/catalogue/build_matrix.py` (proposition, non appliqué
ici) avec un fichier registre unique, ex. `docs/catalogue/registre-outils.json`
(nom, verbe, effet, scope, arguments enum, alias, statut
`branche|canonique|ui_only|deprecie`). La matrice échoue (exit ≠ 0) si :

1. **Format** : `ai_tool` ne matche pas la regex §2, contient un slash, un
   espace ou du texte libre ; ou vaut autre chose qu'un nom du registre,
   un alias connu, ou `ui_only`.
2. **Verbe** : dernier segment absent de la liste fermée §3 (hors exceptions
   héritées listées explicitement), ou verbe `_manage/_plan` et bannis §2.
3. **Quasi-homonyme** : empreinte normalisée égale à un outil existant après
   suppression du préfixe, point→underscore, singularisation du dernier
   segment d'objet, tri des segments (attrape ordre des mots inversé) ;
   ou similarité de Jaro-Winkler ≥ 0,90 avec un nom du registre sans être
   un alias déclaré (attrape `job_/jobs_`, `-ise/-ize`).
4. **Valeur-déguisée-en-outil** : dernier segment ∈ listes de valeurs connues
   (conteneurs, codecs, plateformes, genres, rôles, standards) → rejet avec
   suggestion de l'outil famille + argument.
5. **Langue** : segment dans le lexique français du registre ou suffixe
   `-ise/-isation` → rejet.
6. **Surcharge sémantique** : un même outil réclamé par des fonctionnalités
   de plus de 3 domaines, ou mélangeant lecture et écriture déclarées, ou
   sans discriminant là où le registre l'exige (`phase`, `target_type`,
   `kind`) → avertissement bloquant pour les outils `branche`, simple
   avertissement pour les alias.
7. **Doublon de fonctionnalité** : même nom de fonctionnalité normalisé
   porté par deux outils canoniques différents → avertissement (cas
   « Encodage matériel », « Gestion des proxies », « Favoris »).
8. **Budget** : nombre d'outils `canonique` + `branche` > plafond §4, ou
   nouvel outil sans ligne de justification (pourquoi un argument d'un
   outil existant ne suffit pas) → rejet.

Chaque règle a un cas de test tiré des P0/P1 de l'audit (les 8 P0 ci-dessus
sont les fixtures minimales). Exception à une règle = entrée explicite au
registre avec justification et arbitrage Nlox, pas un contournement dans un
`spec.json`.

## 9. Arbitrages demandés à Nlox

1. **`qa` contre `qc`** : recommandé `qa` (déjà branché). Confirmer, car le
   renommage touche aussi les agents 1–90.
2. **Plafond 120 / cible ~102** : accepter le plafond dur, ou préférer une
   surface plus large (plus d'outils spécialisés, choix IA plus difficile)
   ou plus étroite (~70, méga-outils à arguments conditionnels) ?
3. **Collaboration dans le MCP** : les 13 outils `collab_*`/`comment_*`/
   `share_link_*` exposent des données d'autres personnes. Les brancher
   (groupe opt-in), ou garder la collaboration `ui_only` dans un premier
   temps ?
4. **Publication directe** : `publish_create` publie sur des comptes externes
   (YouTube, TikTok…). Autoriser l'envoi réel par IA avec approbation
   renforcée, ou limiter le MCP à préparer le paquet (métadonnées +
   miniature + fichier) et laisser l'envoi à l'utilisateur ?
5. **Noms hérités sans verbe** (`qa_report`, `render_status`,
   `effect_catalog`…) : gel définitif (recommandé) ou renommage en version
   majeure future avec alias ?
6. **Presets immuables** (`preset_create`/`preset_delete`, pas d'`update`) :
   acceptable, ou faut-il une modification en place ?
7. **Marketplace/plugins dans le MCP** : `marketplace_item_install` et
   `plugin_install` installent du code tiers. Groupe opt-in avec
   approbation renforcée, ou `ui_only` ?

## 10. Critic-loop — attaques contre ce plan et réponses

- **« `qa_check(kind=…)` est un méga-outil déguisé. »** Vrai si les `kind`
  prolifèrent sans schéma propre. Réponse : `qa_catalog_list` publie le
  schéma d'arguments de chaque `kind`, le registre refuse un `kind` sans
  schéma ni test, et la scission projet/fichier borne déjà le périmètre.
  Si un `kind` exige un artefact ou un scope différent, il devient un outil
  (principe 3) — la règle est écrite, pas laissée au goût.
- **« `publish_create` mélange brouillon et public. »** Le scope suit
  l'argument : `visibility=public` ou `schedule_at` déclenche l'approbation
  renforcée, et le registre déclare ce couplage. Si l'arbitrage §9.4 refuse
  l'envoi direct, l'outil se réduit à la préparation sans changer de nom.
- **« 103 outils, c'est encore trop pour le contexte d'une IA. »** D'où les
  groupes opt-in (§4) : le profil par défaut reste le cœur. Le plafond
  borne le total, la divulgation progressive borne l'exposé.
- **« Le verbe final casse la lisibilité des familles (`comment_create`
  perd le domaine collab). »** Le domaine est une métadonnée du registre
  (filtrable, affichée dans la description de l'outil), pas un segment de
  nom : c'est ce qui a produit `collab.*` contre `collab_*`. Exception
  assumée : `collab_` reste en préfixe d'objet là où le risque « données
  d'autrui » doit se voir dans le nom.
- **« Les alias perpétuent les mauvais noms. »** Ils ne sont jamais exposés
  au MCP (§7) ; ils servent à auditer le catalogue existant sans réécriture
  aveugle. Un alias sans usage après réécriture mécanique est supprimé.
- **« Le contrôle §8 rejettera des propositions légitimes. »** Les règles
  1–5 et 8 sont mécaniques et annoncées ; la règle 6 distingue bloquant et
  avertissement ; toute exception passe par le registre avec justification.
  Le coût d'un faux rejet est une ligne d'arbitrage, celui d'un doublon
  branché est une surface MCP incohérente pour toutes les IA utilisatrices.
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Une IA qui
  choisit `render_create` sans les bons arguments faute d'exemples dans les
  descriptions, ou un `publish_create` approuvé trop vite. Mitigations à
  la charge du branchement (hors de ce plan) : descriptions d'outils avec
  exemples d'appels par famille, approbation renforcée visible sur les
  scopes publication/partage/installation, tests par `kind`/`platform`.

## Non vérifié

- Les schémas d'arguments des `spec.json` agents n'ont pas été audités ligne
  à ligne : le mapping repose sur les noms et fonctionnalités de
  `qa-outils-91-150.md` et sur le registre réel lu dans le code.
- Les chiffres 433 / ~1 157 / 38 sont ceux de l'audit et du code au
  2026-12-21 ; des agents parallèles écrivaient encore pendant l'audit.
- Aucun outil proposé ici n'est branché, testé ou enregistré dans le MCP ;
  ce document est la conception préalable aux arbitrages §9.
