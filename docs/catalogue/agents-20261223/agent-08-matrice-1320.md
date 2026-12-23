# Agent 8/15 — Matrice 1320 : plan de preuve par lots, noms d'outils périmés

Date : 2026-12-23. Zone : `docs/catalogue/MATRICE-1320.md` (lecture seule).
Aucun code modifié, aucun push. Seule écriture : ce rapport.
Skill appliqué : `evidence-based-completion` (preuve d'exécution réelle,
non-vérifié listé explicitement).

## Périmètre et méthode (preuves de cette analyse)

- Matrice relue par script : 1320 lignes, ids 1–1320 sans trou ni doublon.
  Totaux confirmés : **33 `disponible_prouvee_ia`, 871 `codee_non_prouvee`,
  282 `a_creer`, 82 `moteur_separe`, 52 `materiel_cloud_licence`**.
- Croisement avec le registre gelé **à HEAD `2c08953`** (`yourcut/mcp/registry.py`
  via `git show`, car l'arbre de travail est sale : 13 fichiers modifiés par
  d'autres agents de la vague, dont `registry.py`/`scopes.py` — ne pas conclure
  sur l'arbre sale).
- `registry.valider_matrice()` exécuté sur les 1320 lignes parsées du `.md` :
  **`ok=False`**, 1 erreur (voir P0 ci-dessous), références par classe :
  `branche: 109`, `declare_non_branche: 30`, `alias: 8`,
  `candidat_hors_coeur: 4`, **`propose_hors_registre: 1201`**
  (**1105 noms proposés hors registre**).
- Registre HEAD : cœur 72 (`38+12+19+1+2`), plafond dur 120, total max 94,
  `branche_reel: 74`, 3 `declare_non_branche` (voice_generate, render_create,
  export_interchange). Manifeste HEAD : 77 outils exposés (74+3).
  À réconcilier : le guide MCP Quantum live est rapporté à 81 `yourcut.*`
  (v1.23.0, 2026-12-23) — écart de 4 avec le manifeste HEAD, non tranché ici.

## P0 — Incohérences à corriger avant toute nouvelle preuve

1. **Deux sources divergentes.** `MATRICE-1320.md` (dernier commit `d5ac173`,
   2026-12-22) dit 33/871/282 ; la source JSON `docs/catalogue/agents/agent-*.json`
   dit toujours **10/860/316**. Or `test_registry.py::lignes_matrice()` lit le
   JSON, pas le `.md` : le test verrouille donc l'ancienne matrice
   (`test_prouvees_ids_exactes` = 10 ids) et ne voit ni les 23 promotions du
   2026-12-22 ni l'erreur ci-dessous. **Décision requise : une seule source de
   vérité** (régénérer le JSON depuis le MD ou l'inverse), puis brancher
   `valider_matrice` sur cette source en CI.
2. **Id 1010 sur-vendue.** « Automatisation des rendus » est
   `disponible_prouvee_ia` mais cite `yourcut.render_create`, classé
   `declare_non_branche` au registre gelé → `prouvee_sur_vendue:id=1010`.
   Le rendu ffmpeg réel est prouvé (test_jobs_render_export 7/7 cité), mais le
   compteur strict interdit la promotion tant que le statut registre n'est pas
   `branche`. Deux sorties honnêtes : (a) passer render_create en `branche`
   au registre (adaptateur + test par outil, comme les 34 canoniques), ou
   (b) rétrograder 1010 en `codee_non_prouvee`. Ne pas laisser les deux.
3. **« MCP non déployé » périmé.** 7 lignes portent encore « MCP non déployé /
   déploiement MCP final » comme prochaine action, alors que `yourcut.*` est
   activé dans le MCP Quantum unique depuis le 2026-12-22 au soir. Ces
   prochaines actions doivent être remplacées par la vraie limite restante
   (appareil YourCut/Search hors ligne au retest du 2026-12-23, QA UI 390 px).
4. **Preuves `_NOT_WIRED` périmées.** 18 mentions, dont des cas déjà branchés :
   `asset_import` (ids 41/44/803… ; branché en base, image prouvée id 43),
   `keyframe_set` (ids 203/353/354/355 ; branché 2026-12-22, prouvé ids
   289/344). La colonne preuve décrit un état antérieur au branchement :
   à régénérer, sinon elle sous-vend et fausse le tri des lots.

## Noms d'outils périmés / hors gel (quantifié)

La matrice cite **849 noms `yourcut.*` distincts** (premier segment) pour un
registre gelé de 94 noms max. Détail du croisement (colonne « outil IA ») :

| Classe | Lignes |
|---|---|
| Tous les outils cités au registre | 33 prouvées + 75 codées + 9 à créer + 2 moteur + 1 matériel = 120 |
| Mixte (registre + proposé) | 13 |
| Alias seul | 7 |
| **Aucun outil au registre** | **1180 / 1320 (89 %)** dont 781 codées non prouvées |

- **805 noms distincts absents du registre**, 7 alias utilisés comme s'ils
  étaient des outils (interdit par le gel : « alias jamais exposés au MCP ») :
  `audio_ducking`, `audio_meters_read`, `color_match_shots`, `export_av1`,
  `export_h264`, `export_hevc`, `lut_compare` → cibles canoniques
  `audio_ducking_create`, `audio_meter_list`, `color_match_apply`,
  `render_create` (+ enum codec), `lut_diff_get`.
- **369 lignes** citent un nom à segments multiples type
  `yourcut.publish.check_limits`, `yourcut.export.render_batch`,
  `yourcut.collab.role_check` (343 noms distincts) : convention plate gelée
  violée (`yourcut.<objet>[_<qualificatif>]_<verbe>`), jamais enregistrables
  tels quels.
- **36 noms en suffixe `_plan`** (`workspace_windows_plan`,
  `format_dnxhd_plan`, `vr_export_plan`…) : suffixe explicitement banni au gel.
- **Valeur-enum déguisée en outil** (banni : « une valeur = un argument enum ») :
  familles `format_*_plan`, `export_h264/hevc/av1`, codecs/résolutions par outil.
- **La matrice se contredit elle-même** : ids 528 et 553 citent
  `yourcut.audio.normalize (proposé, inexistant…)` et `yourcut.qa_check
  (proposé, inexistant)` alors que `audio_normalize_create` et `qa_check`
  sont branchés au registre. Idem 50 lignes marquées « proposé » sans cible
  canonique indiquée.
- **57 noms du registre jamais cités** dans la colonne outil, dont des outils
  branchés réels : `effect_add`, `effect_update`, `effect_catalog`,
  `transition_catalog`, `preview_frame`, `preview_contact_sheet`,
  `audio_mix_update`, `job_list`, `job_priority_set`, `render_status`,
  `lut_list`, `color_scope_list`, `audio_meter_list`, `template_list`,
  `template_render_create`, `preset_list/create/delete`, `publish_*` (7),
  `qa_catalog_list/file_check/freeze_check/sync/contact_sheet_generate`,
  `music_analyze`, `asset_scene_list`, `voice_synthesize`, `plan_preview`…
  Conséquence : des fonctionnalités codées via ces outils sont décrites dans
  la matrice sous un nom inventé, donc invisibles au compteur strict.
- Doublons de preuve à ne pas recompter : ids 136/137 (même `clip.split`),
  138/139/140 (même `clip_trim`), `project_create` cité pour 4 lignes
  prouvées (1/11/820/1007), `history_list` ×3 (25/38/667). 33 lignes prouvées
  ne reposent que sur **22 outils distincts**.

Règle de nettoyage proposée (avant tout lot de preuve) : chaque ligne doit
citer soit un nom du registre gelé (+ arguments enum), soit `ui_only`, soit
« hors périmètre / décision Nlox ». Tout autre nom est supprimé de la colonne
outil et relégué en note. Objectif mesurable : `propose_hors_registre` → 0
et `valider_matrice().ok == True`.

## État par section (où sont les 871 codées non prouvées)

Sections les plus lourdes en `codee_non_prouvee` : audio 60/76, montage
timeline 64/85, médias 51/75, export 49/60, effets 48/60, couleur 47/55,
formats 44/60, animation 41/49. Sections quasi vierges de preuve :
25 broadcast (27 à créer / 60), 26 immersive 360°/VR (**25/25 à créer**),
29 productivité créateurs (19 à créer / 32), 14 génération graphique
(17 à créer / 35), 12 IA intégrée (20 à créer + 16 moteur séparé / 76).
Aucune section n'a plus de 11 prouvées (timeline) ; 14 sections sur 30 en
ont 0 ou 1.

## Plan de preuve par lots (ordre = rendement / risque)

Standard de preuve par promotion (evidence-based-completion) : exécution
réelle via l'outil MCP/CLI local (pas un test unitaire seul), résultat relu
dans le bundle ou le rendu produit, refus sans approbation vérifié pour les
écritures, rejeu idempotent quand applicable, commande + date + sortie
consignées dans la colonne preuve. UI = capture sur surface réelle
(390 px) en plus. Un lot n'est « fait » que si `valider_matrice` reste vert
et le compteur bouge du nombre exact de lignes promues.

- **Lot 0 — Réconciliation (prérequis, ~0 promotion).** Source unique
  JSON↔MD, id 1010 tranché, alias remplacés par cibles canoniques, noms
  `_plan`/à points/enum-outil purgés ou mappés, preuves `_NOT_WIRED` et
  « MCP non déployé » régénérées, `valider_matrice` branché en CI.
  Critère de sortie : `ok=True`, `propose_hors_registre=0`.
- **Lot 1 — Quick wins : 62 lignes `codee_non_prouvee` citent déjà un outil
  branché.** Familles : `asset_import` par kind (41 vidéo, 44 audio, 45 GIF,
  46 animations, 47 RAW/DNG, 50 PSD, 68 disque, 803 haute résolution),
  `asset_probe` par champ (73, 80–85 résolution/fps/codec/durée/orientation/
  canaux), `color_update` par section (432–445, 448), `lut_apply` (452, 455),
  `qa_report` (1153–1160, 1242–1249), formats via `project_create`/
  `render_create` (819–824), jobs (875, 877, 1006), `history_undo/redo` (26),
  `interchange_import` (52), `audio_waveform` (492). Une batterie paramétrée
  par famille (média réel déposé → outil → relecture) peut promouvoir la
  majorité sans nouveau code ; chaque kind/champ non démontré reste non prouvé
  (ex. vidéo/audio de l'id 43 explicitement non prouvés aujourd'hui).
- **Lot 2 — Lectures branchées jamais citées.** Mapper les lignes sur
  `effect_catalog`, `transition_catalog`, `preview_frame/contact_sheet`,
  `job_list`, `render_status`, `lut_list`, `color_scope_list`,
  `audio_meter_list`, `template_list`, `preset_list`, `publish_list`,
  `qa_catalog_list/file_check`, `music_analyze`, `qa_sync/freeze_check`,
  `asset_scene_list`, puis prouver en lecture seule (risque nul, pas
  d'approbation). C'est aussi le lot qui rend le compteur honnête sur
  l'existant.
- **Lot 3 — Écritures plan approuvé du cœur.** `effect_add/update`,
  `audio_mix_update`, `timeline_apply_operations` (variantes d'opérations),
  `preset_create/delete`, `template_render_create`, `lut_apply`/
  `color_match_apply`, `audio_ducking_create`, `audio_normalize_create`,
  `thumbnail_generate`, `render_batch_create`, `publish_create` (paquet local,
  `published=false` — ne jamais promouvoir une ligne « publier sur X » sur
  cette base), `captions_generate`, `voice_synthesize` (si provisionnés).
  Preuve type : plan_preview → refus sans approbation → approbation → apply →
  bundle/rendu relu → undo.
- **Lot 4 — Moteurs séparés (82).** Regrouper par moteur, pas par ligne :
  ffmpeg (proxy, conversion, miniatures, waveform, métadonnées), whisper
  (transcription/recherche mots), Blender (3D), PySceneDetect (scènes),
  sidecars IA (embeddings, détourage…). Une preuve par moteur + une par
  capacité exposée ; licence des poids vérifiée avant promotion. Ne pas
  promouvoir sur un prototype `agent_0xx` testé en logique pure.
- **Lot 5 — À créer (282) : triage avant code.** Trois poches : (a) en réalité
  un argument enum/paramètre d'un outil gelé → reclasser en codée puis Lot 1 ;
  (b) `ui_only` (workspace, panneaux, modes) → preuve = QA navigateur/appareil,
  pas MCP ; (c) vrai nouveau périmètre (360°/VR 25, broadcast 27, génération
  graphique 17, productivité 19) → décision Nlox explicite, plafond 120
  outils oblige : aucun nouvel outil sans budget registre. Ne pas coder 282
  outils : le gel l'interdit (94 max).
- **Lot 6 — Matériel/cloud/licence (52).** Bloqué par nature : appareil réel
  (téléphone/caméra), compte cloud, licence codec/plugin. Preuve = test sur
  l'appareil/compte de Nlox uniquement ; lister comme non-vérifiable en
  local, ne jamais promouvoir sur documentation.

## Non vérifié dans cette analyse

- Aucun test exécuté (lecture seule demandée ; arbre sale, autres agents en
  cours) : les 33 preuves sont celles consignées dans la matrice, non
  rejouées ici. En particulier id 1010 et les preuves du 2026-12-22.
- État live du MCP Quantum (81 `yourcut.*` rapportés) non revérifié par appel
  réel ; écart 77 (manifeste HEAD) vs 81 à réconcilier par l'agent MCP.
- Contenu des modifications non commitées des autres agents (registry, scopes,
  soundcraft_tools…) : le croisement vaut pour HEAD `2c08953` uniquement.
- Rendu visuel, appareil réel, QA 390 px : hors périmètre, restent requis
  avant toute affirmation « fonctionnel » côté utilisateur.
