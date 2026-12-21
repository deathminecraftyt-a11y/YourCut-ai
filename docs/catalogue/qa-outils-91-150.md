# QA doublons et conflits de noms d'outils IA — catalogue YourCut, agents 91 à 150

- **Instantané** : 2026-12-21 15:52 CET (14:52 UTC), lecture seule sur les fichiers audités,
  aucun commit. Empreinte des 60 fichiers agents 91–150 : `525af15bbd6e5d7b` (SHA-256 tronqué
  des empreintes concaténées). Des agents parallèles écrivaient pendant l'audit (l'agent 143 est
  apparu en cours de route) : re-vérifier si les JSON bougent encore.
- **Périmètre** : champ `ai_tool` des 528 fonctionnalités (ids 793–1320) des agents 91–150,
  croisé avec (a) les agents 1–90, (b) le registre MCP réel
  (`yourcut/mcp/server.py` WRITE_TOOL_SPECS + `yourcut/core/read_tools.py` : **38 outils**,
  tous plats `yourcut.<nom_underscore>`).
- **Complète** `qa-091-120.md` et `qa-121-150.md` (structure/ids/statuts) : ici, uniquement
  doublons sémantiques et conflits de noms d'outils proposés.

## Verdict

**Aucun doublon d'id, mais le nommage des outils n'est pas enregistrable tel quel dans le MCP.**
528 fonctionnalités → **548 mentions d'outils, 433 noms distincts proposés** (431 extractibles par
regex + 2 cachés dans une écriture slash, §P0.7), dont seulement 15 existent déjà au registre.
Brancher la tranche telle quelle ferait passer le MCP de 38 à ~456 outils (catalogue entier :
~1 157 noms distincts, outils slash cachés des agents 1–90 inclus), avec des homonymes incompatibles, des doublons sémantiques sous des noms
différents, et deux conventions de nommage concurrentes. **Geler tout nouvel enregistrement
`yourcut.*` de cette tranche avant arbitrage d'un registre canonique** (recommandations en fin).

## Chiffres

| Mesure | Valeur |
|---|---:|
| Fonctionnalités agents 91–150 | 528 (ids 793–1320, 60/60 agents présents) |
| Mentions d'outils dans `ai_tool` | 548 (16 fonctionnalités multi-outils) |
| Noms distincts proposés | **433** (431 + `marketplace_plugin_install`, `marketplace_template_install`) |
| Déjà au registre MCP (38 outils) | 15 repris ; 23 du registre jamais repris |
| Déjà proposés par les agents 1–90 | 14 noms en intersection exacte |
| Noms réutilisés par >1 fonctionnalité (dans 91–150) | 35 noms, couvrant 152 mentions |
| Convention point `yourcut.<ns>.<nom>` | 114 noms (26 %) |
| Convention plate `yourcut.<nom>` (celle du registre) | 317 noms (74 %) |
| `ai_tool` en texte libre (pas un nom nu) | 41 lignes |

Plus gros réutilisés : `render_create` ×22, `qa_report` ×15, `export_encoding_plan` ×9,
`export.render_batch` ×8, `project_create` ×7, `qc_montage` ×7, `export_interchange` ×6,
`collab.role_check` ×6, `compatibility_check` ×5.

## P0 — Homonymes incompatibles et détournements du registre (bloquants à l'enregistrement)

1. **`yourcut.render_estimate` = deux outils différents** : estimation d'**espace disque**
   (agent 100, id 878) vs estimation du **temps de rendu** (agent 146, id 1282). Même nom,
   entrées/sorties incompatibles. Scinder (`render_estimate_size` / `render_estimate_time`)
   ou un seul outil à paramètre `kind` explicite.
2. **`yourcut.qa_report` surchargé** : outil de **lecture existant** au registre, réclamé par
   15 fonctionnalités de la tranche (agent 132 ids 1153–1160 contrôle broadcast ; agent 142
   ids 1242–1245, 1247–1249 détections audio/image/codec) **plus** 2 des agents 1–90
   (id 553 mesure LUFS, id 657 contrôle qualité IA) = 17 fonctionnalités, 4 domaines, un seul
   schéma de lecture. Sans paramètre discriminant documenté, impossible de savoir ce que
   l'appel vérifie. Même défaut, moindre : `qc_montage` ×7 (ids 1226–1232),
   `compatibility_check` ×5 (1092–1096), `a11y_audit` ×4 (1081, 1082, 1086, 1087),
   `hardware_list` ×4 (1101–1104), `collab.role_check` ×6 (935–940, les rôles sont des
   valeurs d'argument, pas des fonctionnalités-outils).
3. **`yourcut.job_status` détourné** : id 877 « Estimation du temps restant » (agent 100)
   pointe sur l'outil de statut existant, alors que l'estimation a déjà `render_estimate`
   (cf. P0.1). Idem `yourcut.asset_probe` id 825 (verdict VFR/CFR « à étendre », agent 94) :
   extension de schéma d'un outil de lecture existant, non déclarée au registre.
4. **`yourcut.export_interchange` détourné** : id 827 « Gestion du timecode » (agent 94) et
   id 1315 « Importation et exportation via API » (agent 150, l'import n'est pas dans son
   périmètre) réclament l'outil d'échange existant (déclaré non branché, `server.py:529`).
5. **Doublon exact singulier/pluriel** : `yourcut.job_set_priority` (agent 100, id 876) vs
   `yourcut.jobs_set_priority` (agent 114, id 997) — même fonction, deux noms, quasi-homonymes
   à 0,97 de similarité. En garder un (singulier, comme `job_start/status/cancel` du registre).
6. **Un nom, plusieurs cibles incompatibles** : `checklist` (ids 1271 avant montage /
   1272 avant publication, sans paramètre de phase dans le nom) ;
   `collab.review_decide` (id 945 validation des modifications / 946 validation des exports) ;
   `share_link_create` pour id 1076 « Contrôle des liens partagés » et 1077 « Expiration des
   liens » (créer ≠ contrôler/expirer un lien existant) ;
   `export.render_batch` ×8 dont id 871 « Rendu en arrière-plan » (pas un lot) et id 889
   « Export automatisé » (agent 102) — le nom ne couvre plus ses usages.
7. **Deux outils invisibles au parsing** : `marketplace_plugin_list/install` (id 1319) et
   `marketplace_template_list/install` (id 1320) cachent `marketplace_plugin_install` et
   `marketplace_template_install` derrière un slash. Tout inventaire automatique les rate ;
   idem les 41 `ai_tool` en texte libre (paramètres, « propose », « a creer » mélangés au nom).
8. **Re-propositions d'outils déjà proposés (non existants) par les agents 1–90**, propriété
   floue : `plugin_list` (id 1023 ; déjà id 290), `project_archive` (id 1206 ; déjà id 9),
   `project_duplicate` (id 1274 ; déjà id 8), `project_export` (id 845 ; déjà id 13).
   Les 10 autres intersections exactes sont des reprises légitimes d'outils du registre
   (surtout agent 115 « API », ids 1006–1012, et agent 94 ratios) — à ne pas confondre.

## P1 — Doublons sémantiques sous des noms différents

### Dans la tranche 91–150

- **Export/rendu : 5 routes concurrentes pour régler et lancer un export.**
  `render_create` ×22 (agents 92–94, 100, 115 : résolutions, FPS, ratios, codecs audio) ;
  `export.mp4/mov/mkv/webm/gif/audio_only` (agent 95, un outil par conteneur) ;
  `export_codec_set/container_set/resolution_set/fps_set/bitrate_set` (agent 97, un outil
  par réglage) ; `export_encoding_plan` ×9 (agent 98) ; `export.settings_set` ×4 +
  `export.render` + `export.render_batch` (agents 99–101) ; plus `delivery_*_export` ×7
  (agent 131, masters broadcast/HDR/SDR/DCP/IMF) et `export.preset_route` (id 975).
  Une IA ne peut pas choisir la « bonne » route. Cas d'école : **« Encodage matériel »
  existe deux fois** (id 857 `export_encoders_list + export_encoding_plan` vs id 975
  `export.preset_route`), et **« Rendu en arrière-plan » deux fois** (id 871
  `export.render_batch` vs id 983 `render.background`).
- **Publication : 38 noms `publish*`** dont 10 outils un-par-plateforme
  (`publish.youtube/tiktok/instagram/facebook/x/linkedin` + variantes Reels/Shorts,
  agents 102–103) **et** un générique `publish.platform` (id 900), **et**
  `integration_publish` (id 1310), **et** `automation_publish_enqueue` (id 1015) vs
  `publish.queue` (id 915). Recouvrements internes : `publish.generate_title` /
  `title_variants`, `thumbnail_generate` / `thumbnail_edit` / `thumbnails`,
  `keywords` / `tags` / `generate_hashtags`, `schedule` / `calendar`, `track` / `history` /
  `performance`.
- **Collaboration : 33 noms, deux namespaces pour un même domaine** : `collab.*` point
  (agents 106–108, 14 noms) puis `collab_*` plat (agents 109–110 et 150, 19 noms).
  Doublons internes : `collab.comment_create` / `comment_clip_create` /
  `comment_timecode_create` / `annotation_create` / `collab_post_message` ;
  `collab.clip_lock` / `track_lock` / `collab_lock_sequence` ;
  `collab.share_project` / `collab_share_media` / `collab_share_library` /
  `collab_share_plan` / `share_link_create` / `collab_preview_link_create`.
- **Qualité : `qa_*` (11 noms) contre `qc_*` (11 noms) pour le même domaine 28**, plus
  `qa_report` (P0.2), `export.verify_final`, `export.verify_encoding`,
  `delivery_standard_check`, `broadcast_gate`, `qa_pre_export_gate` / `qa_post_export_gate` :
  au moins 6 noms pour « porte de contrôle qualité ». Choisir `qa` **ou** `qc`.
- **« Permissions par projet » en double exact** : `project.permissions_set` (id 969,
  agent 111) vs `security.project_permissions_set` (id 1061, agent 121) ; plus
  `security.user_permissions_set` et `collab.role_assign/role_check`.
- **Bibliothèques/archives/sauvegardes** : `library_sync` (id 1217) vs `library_sync_plan`
  (id 1318, « externes ») ; `library_list` vs `media_library_list` vs `media_catalogue` vs
  `media_db_query` ; `archive_manage` (id 1140) vs `project_archive/archive_open/
  archive_restore/archive_compress` (agent 138) ; `backup_incremental/differential/
  restore_selective` vs `automation_backup_policy` vs `security.backup_encrypt`.
- **Compatibilité/matériel fragmentés** : `compatibility_check` ×5, `platform_support` ×3,
  `hardware_list` ×4, `gpu_status`, `hardware_intel_gpu_check`, `hardware_arm64_check`,
  `display_plan`, `input_device_map`, `storage_probe` — aucun ne dit s'il lit, teste ou règle.
- **Métadonnées** : `media.metadata.manage` (id 828) vs `metadata_editorial/production/
  technical` (agent 130) vs `publish.export_metadata` vs `broadcast_*_metadata*`.
- **Preset / profile / template, trois synonymes** : `export_preset_list` et
  `export_profile_create` dans le même agent 97 ; `preset_reuse` (transitions/animations),
  `export_preset_reuse`, `template_reuse` (intros/outros), `format_preset`,
  `broadcast_template_apply`, `workflow_template_apply`, `marketplace_template_list`.
- **Intégrations externes, trois suffixes pour un concept** : `integration_*_handoff` ×7
  (agent 148), `*_bridge` ×3 (agent 147 : Photoshop/Illustrator/After Effects),
  `integration_*` nus ×11 (agent 149). `illustrator_ai_bridge` est en plus ambigu
  (fichier .ai ou intelligence artificielle ?).
- **Immersif** : `immersive_*` ×13, `vr_*` ×7, `stereo_*` ×3 pour le domaine 26
  (`immersive_preview` vs `vr_preview`, `immersive_edit_plan` vs `vr_manage`).
- **Automatisation/scripts** : `automation_recipe_validate/run`, `script_recipe_import`,
  `script_recipe_convert`, `macro_define`, `automation_rule_define`,
  `automation_workflow_validate`, `subtitles_automate` vs `automation_transcribe`.
- **Un outil par valeur d'énumération** (explosion) : `audio.mp3/aac/flac/aiff/ogg/opus/
  pcm/ac3` ×8 (agent 91) alors que l'agent 92 met E-AC-3/Atmos en presets de
  `render_create` et l'agent 95 les conteneurs en `export.<format>` — trois granularités
  pour « format de sortie ». Même pattern : `genre_profile_*` ×7 (agent 127),
  `publish.<plateforme>` ×10.

### Contre les agents 1–90 (noms différents, même fonction)

| Tranche 91–150 | Déjà proposé en 1–90 |
|---|---|
| `export_stems` (841), `export_audio_tracks` (840) | `audio_export_stems` (547), `audio_export_tracks` (546) — ordre des mots inversé |
| `export_subtitles` (839), `broadcast_captions_export` (1168) | `captions_export` (587–589) |
| `export.gif` (835), `export.webm` (834) | `format_export` GIF (785), `format_webm_export` (781) |
| `audio.mp3…ac3` (793–800), `export_codec_set` (849) | `render_create` WAV (792), `export_h264/hevc/av1/prores` (771–774) |
| `render_distributed_plan` (999) | `render_distributed_create` (769) — même nom de fonctionnalité |
| `export.preset_route` (975), `render.background` (983) | `render.export` GPU (293), `render_gpu/cpu_create` (767–768) |
| `media_proxy_manage` (1138), `perf_proxy_plan` (986) | `asset_proxy_status/toggle/create` (107–109) — même nom « Gestion des proxies » |
| `media.metadata.manage` (828) | `metadata_update` (36) — même nom « Gestion des métadonnées » |
| `ui.favorite_toggle` (1045) | `media_favorite_set` (99), `assets_favorites_collections` (735) — « Favoris » ×2 |
| `collab.track_lock` (950) | `track_lock_set` (152) — « Verrouillage des pistes » ×2 |
| `qa_report` pour silences (1157) | `ai_detect_silences` (619) — « Détection des silences » ×2 |
| `plugin_list` (1023) + `plugin_register/set_enabled/import_third_party` | `plugin_list` (290), `plugins.list_compatible` (291), `audio_plugin_list` (554–556) |
| `library_list/sync`, `media_library_list` | namespace `library.*` : 29 outils (agents 81–83) — `library_list` y est ambigu |
| `ui.shortcuts_list` (1039), `shortcuts_validate` (1002) | `shortcuts_list/set` (27) |
| `timecode_convert/ltc_sync/external_sync` | `clip_synchronize_timecode` (158), `timeline_timecode` (181) |
| `subtitles_automate` (1012), `captions_accessibility_check` (1088) | `captions_auto/generate` (569–570), `agent_captions_plan` (663), `captions_char_limits_check` (584) |
| `qc_subtitle_sync` (1240) | `captions_resync` (564), `timeline_sync_detect` (186) |
| `template_reuse`, `marketplace_template_list` | 10 outils `*template*` (ids 10, 39, 64, 380, 418, 705, 726–728) |

## P2 — Conflits de convention de nommage

1. **Point contre underscore, par blocs d'agents entiers** : agents 91, 95, 99, 101–108,
   111–112, 119, 121–122 en `yourcut.<ns>.<nom>` ; les autres en plat. Le registre réel est
   100 % plat. Résultat : le même domaine change de forme en cours de route
   (`collab.*`→`collab_*`, `ui.*` agent 119 entre `ui_*` agents 118/120, `export.*`
   agents 95/99–101 contre `export_*` agents 96–98, `perf.*` agents 111–112 contre
   `perf_*` agent 113, `cache.*`/`preview.plan`/`render.background` isolés).
   Un seul agent mélange les deux formes : le 100 (`export.verify_final` au milieu de plats).
2. **Noms français dans un registre anglais** (agent 144 surtout) : `idees_videos`,
   `personnages`, `plans_gestion`, `scenes_gestion`, `productions_en_cours`,
   `productions_terminees`, `scripts`, `storyboards` ; plus `qc_montage`, `media_catalogue`,
   `licence_registry_check` (orthographe britannique), `media_relocalise`,
   `ui_button_customise`/`ui_toolbar_customise`/`ui_window_organise` (-ise) contre
   `theme_customize` (-ize, agent 117) dans la même tranche.
3. **Noms sans verbe, lecture/écriture indéterminables** (~128 noms sans verbe reconnu) :
   `checklist`, `scripts`, `storyboards`, `personnages`, `connection_status`, `quota_status`,
   `media_health`, `media_lifecycle`, `vr_manage`, `archive_manage`, `collab_review`,
   `collab_progress`, `collab_deadlines`, `collab_notifications`, `publish.platform/errors/
   history/queue/schedule/track/performance/calendar/chapters/keywords/tags`,
   `metadata_editorial/production/technical`, `genre_profile_*`, `audio.<codec>`.
   Impossible d'en déduire les annotations MCP (readOnly/destructive) ni le scope d'approbation.
4. **Suffixes synonymes pour la lecture** : `_list` ×23, `_plan` ×24, `_check` ×17,
   `_status` ×17, `_snapshot` ×5, `_validate` ×5, `_history` ×5, `_audit` ×3, `_get` ×3,
   `_report` ×3, `_probe` ×2 — sans règle distinguant plan (simulation ?) / check / status /
   audit. Même flou en écriture : `_set` ×23, `_create` ×13, `_manage` ×9 (fourre-tout).
   Cas limite : `storage_probe` vs `storage_status` vs `system_disk_status` vs `quota_status` ;
   `perf_cpu/gpu/ram/vram_snapshot` vs `gpu_status` vs `system_disk/network_status`.
5. **Ordre des mots instable** : `aaf_conform_plan` (1136) contre `conform_edl`/`conform_xml`
   (1134–1135) dans deux agents voisins ; `export_stems` contre `audio_export_stems` (1–90) ;
   `projects.recent_list` (pluriel) contre `project_*` partout ailleurs ;
   `accounts.channels/list` contre `collab.account_status`.
6. **Abréviations non définies** : `a11y_*`, `qa_*` vs `qc_*`, `dam_sync_plan` (1313),
   `integration_project_mgmt`, `media_db_query`, `broadcast_intl_audio_manifest`.

## Recommandations (avant tout branchement MCP de la tranche)

1. **Geler** l'enregistrement de nouveaux noms `yourcut.*` issus des agents 91–150 ;
   arbitrer un registre canonique unique (les 38 existants + extensions validées une à une),
   avec table d'alias ancien nom → nom canonique pour ne pas casser les `spec.json` des agents.
2. **Convention unique = celle du registre** : plat `yourcut.<domaine>_<verbe>` en anglais,
   verbe obligatoire (`_list/_get` lecture, `_create/_set/_update/_delete` écriture),
   `_plan` réservé aux simulations sans effet (comme `plan_preview`), bannir `_manage`,
   les noms français et les noms sans verbe. Convertir les 114 noms à point.
3. **Un outil par famille, valeurs en argument** : `export_create(format=mp4|mov|…,
   audio_codec=mp3|…)`, `publish_create(platform=youtube|tiktok|…)`,
   `genre_profile_apply(genre=…)`, `qa_check(kind=silences|niveaux|…)` — au lieu d'un outil
   par format/plateforme/genre. Objectif réaliste : ramener les 433 noms à quelques dizaines.
4. **Trancher les P0 nommément** : scinder `render_estimate` (taille/temps), retirer à
   `qa_report`/`job_status`/`export_interchange`/`asset_probe` les usages hors schéma,
   supprimer `jobs_set_priority`, écrire les 2 outils marketplace en toutes lettres,
   rendre `ai_tool` machine-readable (nom nu seul ; paramètres/propositions dans un champ séparé).
5. **Choisir `qa` ou `qc`**, `preset` ou `profile`, `handoff` ou `bridge` ou `integration`,
   puis renommer mécaniquement le perdant partout (y compris agents 1–90).
6. **Ajouter un contrôle automatique** au générateur de matrice : rejet si un `ai_tool`
   introduit un nom absent du registre canonique, un quasi-homonyme (singulier/pluriel,
   point/underscore, ordre des mots) ou un nom sans verbe — sinon chaque vague d'agents
   ré-émettra les mêmes doublons.

## Non vérifié

- Le contenu des `yourcut/catalogue/agent_*/spec.json` (schémas d'arguments proposés) n'a pas
  été audité ligne à ligne : les conflits ci-dessus sont établis sur les noms et les
  fonctionnalités réclamées dans les JSON du catalogue, pas sur les schémas.
- Aucun outil proposé n'a été exécuté ; « doublon sémantique » = même fonctionnalité du
  catalogue (nom identique ou manifestement équivalent) réclamée par deux noms d'outils.
- Les agents 1–90 n'ont été croisés que sur les noms d'outils et de fonctionnalités,
  pas audités pour leurs propres doublons internes.
