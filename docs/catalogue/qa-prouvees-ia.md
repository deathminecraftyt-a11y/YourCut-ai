# QA des 23 `disponible_prouvee_ia` — garder ou rétrograder

Date : 2026-12-21 (~15:52 CET). Lecture seule : aucun JSON modifié, aucun commit.
Périmètre : les 23 entrées `disponible_prouvee_ia` de `docs/catalogue/agents/*.json`
(ids 1, 2, 11, 25, 31, 35, 73, 74, 88, 116, 121, 135–139, 528, 553, 585,
771–773, 819), confrontées aux preuves citées et au code MCP/core existant
(`yourcut/mcp/server.py`, `yourcut/mcp/scopes.py`, `yourcut/core/read_tools.py`,
`yourcut/core/operations.py`, moteurs). Méthode : critic-loop (passe adversariale).

## Règle de verdict appliquée

`garder` exige les trois : (1) un outil `yourcut.*` réel et branché dans le MCP
local (présent dans `WRITE_TOOL_SPECS`/`_PLAN_TOOLS`/`_ACTION_TOOLS` ou dans
`_HANDLERS` de `read_tools.py`, **pas** dans `_NOT_WIRED`, server.py:521-529) ;
(2) un handler core qui exécute réellement la fonctionnalité nommée (pas un
catalogue, un preset ou un rapport stocké relus) ; (3) un test exécuté qui
asserte l'effet. Tolérance unique : si l'équivalent réel prouvé existe mais que
`ai_tool` nomme un alias inexistant, verdict `garder*` avec correction du nom
obligatoire (ids 2, 74) — à distinguer des cas où aucun équivalent branché
n'existe (771–773, 528).

## Verdict global

**16 garder (dont 2 sous correction de nom), 7 rétrograder** :
73, 528, 553, 771, 772, 773, 819. Si les 7 rétrogradations sont appliquées,
le compteur `disponible_prouvee_ia` passe de 23 à 16.

## Table id / verdict / preuve manquante

| id | fonctionnalité | verdict | raison / preuve manquante |
|---:|---|---|---|
| 1 | Créer un projet vidéo | **garder** | `yourcut.project_create` branché (`_ACTION_TOOLS`, server.py:274,532) ; `test_snapshot_and_project_create_via_approval` relancé OK ce jour (approbation réelle, bundle créé, rejeu idempotent). Manque : rien pour l'IA (UI non prouvée, hors statut). |
| 2 | Ouvrir un projet existant | **garder\*** | `ai_tool` = `yourcut.project_open` : **0 occurrence** MCP/core, alias seulement « proposé ». Mais l'équivalent réel `yourcut.project_get`/`project_list` est branché et testé (`test_project_list_and_get_no_path_leak`, relancé OK). Correction obligatoire : renommer `ai_tool` en `yourcut.project_get`. Sans renommage, rétrograder. Ouverture UI non prouvée (assumé dans l'evidence). |
| 11 | Création de projets personnalisés | **garder** | Même outil que id 1, appelé dans le test avec `width=1080, height=1920, fps 30, language=fr` : la personnalisation est bien exercée bout en bout, relancé OK. |
| 25 | Historique des actions | **garder** | `yourcut.history_list` branché (read_tools `_HANDLERS`) ; `test_history_merges_journal_dedup` asserte head + ids dédupliqués, relancé OK. |
| 31 | Sauvegardes locales | **garder** | `yourcut.project_snapshot` branché (`_ACTION_TOOLS`, server.py:464) ; test relancé OK : snapshot `avant-test-rev3.json` réellement écrit après approbation. Manque assumé : listing/restauration non exposés en MCP — la création seule porte le statut. |
| 35 | Informations détaillées sur le projet | **garder** | `yourcut.project_get` renvoie settings, counts, documents, history_head, generator ; testé et relancé OK. |
| 73 | Détection automatique des fichiers | **rétrograder → `codee_non_prouvee`** | Le sniff magic-bytes (`sniff_content`, core/assets.py:144,537) n'est appelé que par le registre d'import core ; l'outil IA d'import `yourcut.asset_import` est dans `_NOT_WIRED` (refus typé, rien exécuté) et `yourcut.asset_probe` (read_tools.py:492) ne sniffe pas : il relit `kind`/`probe` **stockés**. Aucune détection déclenchable par l'IA sur un fichier nouveau. Preuve manquante : brancher l'import/sniff en MCP + test IA sur fichier à extension trompeuse. |
| 74 | Détection des fichiers manquants | **garder\*** | `ai_tool` = `yourcut.media_missing_report` : **0 occurrence**. Mais l'équivalent réel est prouvé : `yourcut.qa_report` (bundle_checks) émet `clip_asset_missing`/`asset_offline`, `asset_list`/`asset_probe` exposent `online=false` ; tests relancés OK (`test_qa_stored_and_bundle_checks` asserte `asset_offline`). Correction obligatoire : renommer `ai_tool` en `yourcut.qa_report`. |
| 88 | Recherche par type | **garder** | `yourcut.asset_list` filtre `kind` ; test asserte `kind=video → total=1`, relancé OK. (Filtre par format, non prouvé, n'est pas la fonctionnalité nommée.) |
| 116 | Timeline multipiste | **garder** | `yourcut.timeline_get` (read_tools.py:420) agrège les pistes ; le test cité n'assertait pas `tracks`, vérifié directement ce jour sur le fixture : `tracks=[{A1,1},{V1,1}]`. Manque : ajouter cette assertion au test ; types de pistes (kind) non exposés. |
| 121 | Pistes de sous-titres | **garder** | `yourcut.captions_get` (read_tools.py:905) renvoie les pistes et cues ; `test_captions_get` asserte piste fr + cues, relancé OK. Manque assumé : création d'une piste par l'IA non prouvée comme telle (next_action le dit) — le statut tient sur lecture + écriture de cues via id 585. |
| 135 | Déplacer les clips | **garder (preuve indirecte)** | `yourcut.clip_move` branché (`_PLAN_TOOLS`, server.py:327, dispatch `clip.move` server.py:1056) ; handler core testé (swap de positions, test_operations, relancé OK). Manque : aucun test d'appel MCP `clip_move` réussi de bout en bout. |
| 136 | Couper les clips | **garder** | `yourcut.clip_split` branché (server.py:311) ; `clip.split` appliqué avec succès via plan approuvé dans `test_clip_effect_audio_color_tools_via_plan` (durées assertées). Manque : appel direct de l'outil `clip_split` (vs `timeline_apply_operations`) non testé. |
| 137 | Diviser les clips | **garder** | Même preuve que 136 (couper = diviser, même opération). |
| 138 | Rogner les clips | **garder (preuve indirecte)** | `yourcut.clip_trim` branché (server.py:319) ; `clip.trim` appliqué via WritePath (test_write_path, result_revision assertée). Manque : le seul appel MCP `clip_trim` testé est un **refus** (hash divergent) ; aucun succès MCP direct. |
| 139 | Raccourcir les clips | **garder (preuve indirecte)** | Même preuve que 138 (`clip.trim` avec `duration_ms`). |
| 528 | Normalisation audio | **rétrograder → `codee_non_prouvee`** | `ai_tool` = `yourcut.audio.normalize` : **0 occurrence**. `loudness_normalize` n'existe que comme entrée du catalogue d'effets en lecture (read_tools.py:248) et `effect_add` la **rejette** : `_EFFECT_KINDS = {fade_in, fade_out, blur, zoom, color}` (operations.py:55, server.py:119). Le loudnorm 2 passes du moteur FFmpeg est réel mais non exposé à l'IA. Preuve manquante : outil IA branché + test bout en bout sur asset réel mesuré avant/après (le next_action, ambigu, ne la fournit pas). |
| 553 | Mesure LUFS | **rétrograder → `codee_non_prouvee`** | `yourcut.qa_report` existe mais ne **mesure** rien : il relit un rapport stocké, ou renvoie des bundle_checks qui déclarent explicitement « Loudness… non mesurés » (read_tools.py:705). La mesure réelle (`yourcut/qa/analyze.py` loudnorm) n'est branchée à aucun outil MCP (seuls `qa/__main__.py` et ses tests l'appellent) ; `yourcut.audio_loudness_read` proposé = 0 occurrence ; evidence elle-même : suite QA non terminée (timeout). Preuve manquante : brancher `analyze` derrière un outil IA + test mesurant un LUFS via cet outil. |
| 585 | Contrôle de la durée d'affichage | **garder** | Confirmé : `yourcut.captions_update` branché (`_PLAN_TOOLS`, server.py:395), refus `end<=start` dans le dispatch (server.py:1096-1099), cue créée puis relue via `captions_get` avec `end_ticks` asserté dans test_agent_loop. |
| 771 | H.264 | **rétrograder → `moteur_separe`** | `yourcut.export_h264` : **0 occurrence** dans `yourcut/` hors `yourcut/catalogue/`. Le seul outil d'export IA, `yourcut.render_create` (server.py:429), est dans `_NOT_WIRED` : refus typé, rien encodé. Les presets libx264 (engines/ffmpeg/presets.py:29-33) et leurs tests prouvent le moteur FFmpeg, pas un outil IA. Preuve manquante : brancher render/export en MCP (preset fermé + approbation) + encodage prouvé via l'outil, ffprobe à l'appui. |
| 772 | H.265 / HEVC | **rétrograder → `moteur_separe`** | Idem 771 : `yourcut.export_hevc` inexistant, `render_create` non branché ; presets libx265/hvc1 réels (presets.py:40-46) mais moteur seul. |
| 773 | AV1 | **rétrograder → `moteur_separe`** | Idem 771 : `yourcut.export_av1` inexistant, `render_create` non branché ; presets libsvtav1 réels (presets.py:35,51-55) mais moteur seul. |
| 819 | Ratio 16:9 | **rétrograder → `codee_non_prouvee`** | `yourcut.project_create` accepte width/height, mais aucun appel IA 1920×1080 n'est prouvé : le test MCP crée du **1080×1920** (9:16, id 11) sans asserter les settings relus ; les tests agent_094 sont de la logique pure (`classify_dimensions`) ; le défaut 1920×1080 de `bundle.new_project` n'est pas un appel IA ; rendu non branché (next_action). Preuve manquante, triviale à produire : un appel MCP `project_create(width=1920,height=1080)` + `project_get` assertant `settings` 16:9, alors re-promouvoir. |

## Preuves relancées ce jour (lecture seule, `PYTHONDONTWRITEBYTECODE=1`)

- `yourcut.core.tests.test_read_tools + test_operations + test_assets` :
  **52 tests OK** (couvre ids 2, 25, 35, 74, 88, 116, 121 et les handlers clip).
- Appel direct `timeline_get` sur fixture : `tracks=[{A1,1},{V1,1}]` (id 116).
- `yourcut.mcp.tests.test_agent_loop` : **12 tests, 3 échecs** —
  `test_full_loop_preview_cli_approve_apply_undo_redo`,
  `test_clip_effect_audio_color_tools_via_plan`,
  `test_restart_replay_and_undo_survive`, tous sur
  `approval_unverified : aucun vérificateur d'approbation configuré`
  (write_path.py:864-868, fail-closed). `test_snapshot_and_project_create_via_approval`
  passe (ids 1, 11, 31 re-prouvés ce jour).

### Caveat important (arbre en mouvement)

L'arbre de travail est très modifié en parallèle (autres agents) ; les 3 échecs
ci-dessus peuvent venir d'un durcissement récent de l'approbation dont les tests
n'ont pas encore été adaptés, pas d'une régression des fonctionnalités. Les
verdicts `garder` des écritures par plan (135–139, 585) reposent donc sur les
preuves exécutées citées dans les JSON + le code branché vérifié, **pas** sur une
re-exécution verte ce jour. À re-prouver dès que la suite agent_loop repasse au
vert ; si l'échec persiste sur arbre stabilisé, ces 6 ids devront être
rétrogradés à leur tour.

## Sensibilité à une règle plus stricte

Si le coordinateur exige un appel MCP direct réussi par outil nommé (sans
équivalent ni preuve indirecte), tombent aussi : 2 et 74 (alias inexistant,
malgré l'équivalent prouvé), 135, 138, 139 (aucun succès MCP direct), et 136/137
(prouvés via `timeline_apply_operations`, pas via `clip_split`). Le compteur
passerait alors à 9–11. La présente QA recommande la règle intermédiaire
ci-dessus, avec correction des deux `ai_tool` fantômes (2, 74) et ajout des
tests directs manquants (135, 138, 139, 819) — chacun est petit.

## Non vérifié

- Tests d'encodage FFmpeg des ids 771–773 et suite QA complète de l'id 553 :
  non relancés (lourds) ; verdicts fondés sur l'absence d'outil IA branché,
  indépendante du résultat moteur.
- UI, appareil réel, MCP Quantum déployé : hors statut `disponible_prouvee_ia`
  local, non vérifiés ici.
- Aucun JSON modifié : les rétrogradations et renommages sont des
  recommandations au coordinateur, pas des changements appliqués.
