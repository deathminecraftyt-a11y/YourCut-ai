# Agent 10/15 vague 2 — Guide/erreurs/pagination/docs MCP (2026-12-23)

Zone respectée : `docs/mcp-quantum/` hors manifeste généré
(`manifeste.json` **non touché, non régénéré**) + ce rapport.
Aucun commit/push, aucun secret, aucun appel MCP live.
Base lue : agent 14 (guide/erreurs), agent 02 (timeline relisible),
agent 04 (CLI parité) ; contexte mission : guide v1.24.0, 197 outils,
90 `yourcut.*`, 83 dispatch, matrice 33/1320.

## Corrigé / créé (dans la zone)

1. **`docs/mcp-quantum/ERREURS-PAGINATION.md` (nouveau)** — le contrat
   honnête, sourcé code + sondes agents 14/02/04 :
   - Compteurs définis et séparés : 197 total / 90 exposés
     (83 dispatch + 7 méta relais hors manifeste) / 83 dispatch
     (38 read, 45 write ; approbations 42/16/25) / 17 exclus /
     33-1320 matrice (pas des outils). Règle
     `exposed = len(tools/list yourcut.*)`.
   - Erreurs : deux couches réelles — YourCut `{code, message, ...}`
     **sans `retryable`** (grep prouvé) vs Quantum live
     `{code, message, retryable, details}` (agent 14) ; arguments
     invalides `-32602` côté Quantum vs `invalid_argument` nommé côté
     local. Registre des codes émis par famille avec conduite IA
     (scope/liaison, approbation, plan/révision, argument/état,
     jobs/rendu dont `job_not_found`/`job_not_queued`/
     `job_interrupted`, moteur/connecteur) + états de jobs
     `queued|running|succeeded|failed|cancelled`.
   - Pagination : `limit`+`total`+**`truncated`**, **aucun
     offset/cursor YourCut** (0/83 outils, prouvé), table des listes
     conformes avec défauts/max réels, `timeline_get` totaux par
     section (clips/transitions/effects/texts, `duration_ticks`),
     et les sorties sous-déclarées nommées (`job_list`,
     `template_list`, `lut_list`, `publish_list`,
     `audio_command_list`, `audio_plugin_list`).
   - §5 : **liste exacte et ordonnée des régénérations intégrateur**
     (voir ci-dessous).
2. **`docs/mcp-quantum/README.md` réécrit** : « NON déployé /
   préparation seulement / 77 outils / 41 / 68 capacités » →
   déployé guide v1.24.0, 83 dispatch, `declare_non_branche: 0`
   (voice/render/export + 6 `audio_*` branchés), portes par lot,
   pièges corrigés : transitions **xfade appliquées** (refus
   déclarés), titres **incrustés**, relecture `timeline_get`,
   `truncated`, erreurs deux couches. Avertissement explicite :
   `--check` échoue, le live sert encore l'ancien texte transitions
   jusqu'à régénération/déploiement.
3. **`AUDIT-CRITIC-LOOP.md`** : bandeau « historique daté, ne décrit
   plus l'état » (contenu 2026-12-22 conservé tel quel).
4. **`generer_manifeste.py`** (source, pas le JSON généré) :
   docstring/commentaire déploiement corrigés (statut périmé signalé,
   bascule laissée à l'intégrateur) ; `errors_contract` élargi
   **4 → 17 codes** réellement émis, pour que la prochaine
   régénération les embarque.

Hors zone, non touchés, signalés : docstring `text_update` de
`registry_tools.py` (remplacement exact agent 02 §5.2),
`docs/guide-ia/06-yourcut-montage.md` (41 outils, à régénérer),
`build/lib/` périmé, descriptions/schémas du registre.

## Liste exacte des régénérations (intégrateur, même lot)

Détail complet : `ERREURS-PAGINATION.md` §5. Ordre :

1. **Registre** : a) `audio_session_update` schéma `track_mix` +=
   `pan_left`/`pan_right` `_NUM(-1,1)` (handler OK, `additional-
   Properties:false` les bloque via MCP — prouvé `tools show` sans
   pan_left/pan_right) + descriptions pan/undo-redo/gain db/send
   −12 dB/track_input (agent 01) ; b) `anyOf` source exacte
   `music_analyze` + `asset_scene_list` dans les specs (forme CLI
   prouvée agent 04), puis retrait du shim CLI ; c) docstring
   `text_update` ; d) `outputSchema` listes sous-déclarées + enum
   états/kinds jobs si promis au guide.
2. **Manifeste** : régénérer, `--check` vert, tests ; poser dans le
   générateur `deployment.status` réel (live v1.24.0, le
   `not_deployed` actuel est périmé), champ 7 méta hors manifeste,
   MAJ `test_non_deploye_par_defaut`.
3. **Guide** : bump `GUIDE_VERSION` > v1.24.0 dans le même lot que
   manifeste + connecteur ; chapitre YourCut régénéré (timeline_get
   relisible, xfade+refus, `truncated`, codes §2 dont `job_not_found`,
   états jobs, compteurs) ; parité guide↔`tools/list` par test.
4. **Connecteur** aligné même lot (pas de répétition de la dérive
   doc v1.24.0/197 vs live v1.23.0/188 de l'agent 14).
5. **Preuve live** : guide + `tools/list` relus (90 yourcut,
   descriptions à jour, `pan_left` et `anyOf` présents), lecture
   `timeline_get`/`job_list`.

## Preuves exécutées (2026-12-23, arbre partagé sale)

- `git status` avant/après : seuls `docs/mcp-quantum/{README,
  AUDIT-CRITIC-LOOP,generer_manifeste.py}` modifiés +
  `ERREURS-PAGINATION.md` et ce rapport créés, dans ma zone.
- `python3 -m yourcut.cli --scope quantum:yourcut:write --json tools
  list` → **83 outils**, noms **identiques** aux 83 du manifeste ;
  scopes 38/45, approbations 42/16/25, exclus 17 (recomptés).
- `tools show` × 5 : `transition_set` description xfade +
  `timeline_get` présente ; `timeline_get` sortie 17 clés dont
  transitions/effects/texts + totaux par section ; `music_analyze`
  `required=[]` + `anyOf` (shim CLI) ; `audio_session_update`
  **sans** `pan_left`/`pan_right` ; `job_list` sortie non déclarée.
- Pagination mesurée sur les 83 schémas : 0 offset/cursor ; table
  défauts/max et listes sous-déclarées du §3 relues outil par outil.
- `generer_manifeste.py --check` → **DÉRIVE, exit 1** (attendu,
  régénération = intégrateur). Diff calculé sans écrire :
  aucun outil ajouté/retiré, compteurs inchangés ; 6 outils touchés
  à la 1ʳᵉ mesure → **12 à la dernière** (arbre concurrent :
  transition_set, timeline_get, color_update, effect_add/update,
  export_preview, interchange_import, plan_preview, preset_create,
  render_batch_create, render_create, timeline_apply_operations)
  + `errors_contract` 4→17 depuis ce lot. Re-mesurer à la régénération.
- Grep textes périmés dans la zone : ne subsistent que des mentions
  explicitement « ancien/périmé » (README/ERREURS) et le manifeste
  généré (intégrateur) ; `py_compile` du générateur OK.
- Grep codes d'erreur `yourcut/mcp/` + `yourcut/core/` : registre §2
  bâti dessus ; `retryable` absent de la couche YourCut.

## Non vérifié (honnête)

- Aucun appel MCP Quantum live dans ce lot : v1.24.0/197/90 vient du
  contexte de mission ; `retryable`/`details` prouvés par l'agent 14
  en v1.23.0, non re-sondés.
- Pagination au-delà des max non exercée (aucun curseur pour la
  prouver) ; appareil de Nlox non testé.
- Le diff manifeste bouge avec les autres agents vague 2 : la liste
  §5 est un plancher daté, pas un plafond.
