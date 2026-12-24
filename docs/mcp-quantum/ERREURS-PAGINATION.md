# YourCut → MCP Quantum : erreurs, pagination, compteurs (état 2026-12-23)

Source de vérité de ce document : le code local de ce dépôt.
Compteurs §1 et pagination §3 mis à jour le 2026-12-23 (agent 42
cycle 5) d'après la sonde live lecture seule de l'agent 38
(19:09 CET : guide v1.51.0, 199 outils, 92 `yourcut.*`,
`wired_tools=85`) et le manifeste local (85, 40/45, 44/16/25).
Les §4–§6 sont le snapshot vague 2 d'origine : leurs compteurs
(83/90/197, guide v1.24.0) et leur plan de régénération sont
**périmés**, sauf le principe « régénérer manifeste + guide +
connecteur dans le même lot ». Dérive manifeste restante mesurée
le 2026-12-23 : `--check` exit 1, 2 descriptions seulement
(`asset_import`, `asset_probe`, lot L14), compteurs inchangés.

## 1. Compteurs — définitions (ne plus les mélanger)

| Compteur | Valeur | Définition |
|---|---|---|
| Outils MCP Quantum | 199 | `tools/list` complet du MCP unique (guide v1.51.0, sonde agent 38 du 2026-12-23 19:09 CET) |
| `yourcut.*` exposés | 92 | 85 dispatch montage (ce dépôt) + 7 méta relais (`status`, `capabilities`, `device_*`, `pairing_*`, `command_status`) qui vivent côté serveur MCP, **hors manifeste** |
| Dispatch YourCut | 85 | outils du manifeste / registre / CLI locale (85, mesuré 2026-12-23) : 40 `quantum:yourcut:read`, 45 `quantum:yourcut:write` ; approbations 44 `none` (40 lecture + 4 exceptions write documentées), 16 `plan`, 25 `enhanced` |
| Exclus jamais listés | 17 | collab/commentaires/marketplace/plugins/partage/système (`excluded_not_exposed` du manifeste) |
| Matrice fonctionnalités | 555/1323 | lignes `disponible_prouvee_ia` après requalifications L5 + D1 (harnais local, D1 tranchée par Nlox le 2026-12-23 : 555 le plus strict, Lottie 1321-1323 ajoutées non promues, pas une revérification déployée) sur 1 323 recensées — ce n'est **pas** un compteur d'outils ; ne jamais dire « toutes les fonctionnalités utilisables » |

Règle : `exposed = len(tools/list yourcut.*)` (= 92). Le manifeste ne
décrit que les 85 dispatch ; tout compteur qui dit « 85 outils
branchés » doit être nommé `wired_montage`, pas total exposé
(ambiguïté relevée par l'agent 14 sur `yourcut.status`).

## 2. Erreurs — forme réelle

Deux couches, deux formes ; les deux sont honnêtes, aucune ne doit être
promise à la place de l'autre :

- **Appareil YourCut (ce dépôt)** : refus typé
  `{"error": {"code": "...", "message": "...", ...extra}}`
  (`_ToolRefusal.payload = {code, message, **extra}` dans
  `yourcut/mcp/server.py`). **`retryable` n'est pas émis par cette
  couche** (grep : aucune occurrence hors catalogue publish) : une IA
  ne doit pas attendre ce champ du relais.
- **Serveur MCP Quantum (live, prouvé agent 14)** :
  `isError: true` + `structuredContent.error = {code, message,
  retryable, details}` (ex. réel `job_not_found`, `retryable=false`,
  `details.approval_level`). `details`/`hint` sont optionnels mais
  réels : lire `approval_request_id` dedans quand présent.
- **Arguments invalides** : côté Quantum, erreur JSON-RPC `-32602`
  (le client connecteur peut l'écraser en message générique sans le
  champ fautif — trou connu, agent 14) ; côté YourCut local, refus
  typé `invalid_argument` avec message nommant la contrainte
  (ex. `music_analyze` sans source : « exactement un de file ou
  project_id+asset_id requis », prouvé agent 04). Ne pas réessayer à
  l'identique : corriger l'argument nommé.

### Codes émis (grep `yourcut/mcp/` + `yourcut/core/`, 2026-12-23)

Le `errors_contract` du manifeste ne couvrait que 4 codes ; le
générateur en déclare désormais davantage (voir §5, régénération
intégrateur). Conduite IA par famille :

| Famille | Codes | Conduite |
|---|---|---|
| Scope / liaison | `insufficient_scope`, `yourcut_not_linked`, `not_paired`, `already_paired`, `device_revoked`, `relay_paused` | Nommer le scope manquant / proposer appairage ou reconnexion via l'auth unique ; **ne pas réessayer en boucle** |
| Approbation | `approval_required`, `enhanced_approval_required`, `plan_approval_required`, `local_approval_required`, `approval_refused`, `approval_expired`, `approval_scope_closed` | Émettre la demande, attendre l'humain hors MCP ; refus/expiration = refaire un aperçu, jamais forcer. Le scope ne vaut jamais approbation |
| Plan / révision | `plan_not_found`, `plan_hash_mismatch`, `plan_consumed`, `plan_expired`, `revision_conflict`, `project_not_found` | Relire l'état (`project_get`/`timeline_get`), refaire `plan_preview` sur la révision courante |
| Argument / état | `invalid_argument`, `invalid_state`, `unknown_tool`, `tool_not_available`, `tool_not_exposed`, `unsupported_action`, `raw_command_refused` | Corriger l'appel ; outil non disponible = refus typé, jamais de faux succès, ne pas inventer d'alternative |
| Jobs / rendu | `job_not_found`, `job_not_queued`, `job_not_available`, `job_failed`, `job_interrupted` (dans `job.error`), `render_failed` | `job_not_queued` : priorité/cancel seulement sur `queued`. `job_interrupted` : job arrêté par l'arrêt de l'appareil, **jamais relancé seul** — relancer seulement sur demande |
| Moteur / connecteur | `engine_refusal`, `engine_unavailable`, `engine_error`, `connector_unavailable`, `catalogue_unavailable`, `backend_error`, `vault_unavailable`, `journal_inconsistent` | Dire l'indisponibilité réelle ; `connector_unavailable` (publish_* sans connecteur) = paquet local + envoi manuel, pas de publication promise |

États de job réels (`yourcut/mcp/jobs.py`) :
`queued | running | succeeded | failed | cancelled` — terminaux :
`succeeded/failed/cancelled`. Poller `job_status` jusqu'à état
terminal, avec backoff ; les kinds disponibles se lisent dans
`job_list.kinds` (avec `approval_level` par kind) avant `job_start`
(`idempotency_key` requis).

## 3. Pagination — `limit` + `total` + `truncated`, aucun curseur

Prouvé sur les schémas CLI/MCP locaux (85 outils) :

- **`offset` seulement sur `timeline_get`** (L6 : `offset` +
  `next_offset` par section clips/transitions/effets/textes,
  offset partagé). Aucun autre outil n'a d'offset/cursor. Au-delà du
  `limit` maximum, on ne peut pas parcourir la suite : le dire, et
  resserrer par les filtres réels quand ils existent
  (`asset_list.kind`, `timeline_get.timeline_id`) — sinon la liste
  est tronquée, point. (Exceptions hors YourCut, guide Quantum :
  `hub.skills_list` limit/offset, `search.live_events`
  since_seq→last_seq.)
- **`truncated` est le signal à lire**, pas `total` seul :
  `truncated=true` ⇒ il existe des éléments non renvoyés.
- Listes conformes (`limit` entrée + `total/limit/truncated` sortie) :
  `project_list` (déf. 50, max 200), `asset_list` (50/200),
  `effect_catalog` et `transition_catalog` (100/200),
  `history_list` (50/500), `render_status` (50/200),
  `preview_contact_sheet` (60/200), `audio_waveform` (2000/2000),
  `captions_get` (200/1000).
- **`timeline_get`** (déf. 100, max 200) : `total/limit/truncated`
  restent ceux des **clips** (rétro-compatible) ; chaque section
  relisible porte ses propres compteurs :
  `transitions_total/_truncated`, `effects_total/_truncated`,
  `texts_total/_truncated`. Sections toujours présentes (listes vides
  explicites = « rien posé », pas « aveugle »). Durées en
  `duration_ticks` (254 016 000 ticks/ms), pas d'alias ms.
- **Sorties sous-déclarées (trou honnête, à corriger côté registre)** :
  `job_list` (limit max 200, sans défaut déclaré) ne déclare ni
  `jobs/total/limit/truncated` en `outputSchema` alors que la réponse
  réelle les porte (prouvé agent 14) ; `template_list`, `lut_list`,
  `publish_list` déclarent `total` sans `truncated`/`limit` ;
  `audio_command_list` (50/200) et `audio_plugin_list` idem.
  `additionalProperties: true` rend ces champs légaux mais une IA
  stricte guidée par le schéma ne les lira pas : déclarer les champs
  réels (+ schéma d'item) est dans la liste intégrateur §5.

## 4. Textes corrigés dans cette zone (2026-12-23, vague 2 agent 10)

- Transitions : le rendu local **applique** les transitions en xfade
  FFmpeg depuis `601e5ba` (crossfade, fade_to_black/white, wipe/slide,
  zoom ; `dip_to_color`, non-adjacents ou durée invalide = coupe
  franche + warning + `transitions.refused`, jamais perte silencieuse).
  L'ancien « n'applique pas encore » ne subsiste que dans le
  **manifeste généré** (description `transition_set`) jusqu'à
  régénération (§5) et dans les rapports datés (historique).
- `text_update` : titre **incrusté** au rendu local (`title_render`,
  style fermé du template), relisible via `timeline_get.texts`.
  Le docstring périmé de `yourcut/mcp/registry_tools.py` (« n'incruste
  pas encore ») est hors zone : remplacement exact proposé par
  l'agent 02 §5.2, à faire par le propriétaire du registre.
- Compteurs README : 77/41/68 → 83 dispatch / 90 exposés / 197 total
  (§1). `voice_generate`/`render_create`/`export_interchange` sont
  **branchés** (registre `declare_non_branche: 0`, `branche_reel: 83`).

## 5. Régénérations exactes pour l'intégrateur (ordre imposé)

État mesuré 2026-12-23 : `python3 docs/mcp-quantum/generer_manifeste.py
--check` → **DÉRIVE (exit 1)**. Diff calculé sans écrire
(`construire()` vs `manifeste.json` actuel, sha
`sha256:14c26120…` → `sha256:24e8a639…` à l'instant de la mesure,
l'arbre partagé bouge) : aucun outil ajouté/retiré, compteurs
inchangés (83, 38/45, 42/16/25), outils touchés — 6 à la première
mesure, **12 à la dernière re-mesure du même lot** (l'arbre partagé
bouge sous les autres agents vague 2 ; re-mesurer au moment de
régénérer, la liste ci-dessous est un plancher, pas un plafond) :
`transition_set` (description xfade), `timeline_get` (description +
`output_schema_sha256` : transitions/effects/texts + totaux par
section), et `input_schema_sha256` de `color_update`, `effect_add`,
`effect_update`, `export_preview`, `interchange_import`,
`plan_preview`, `preset_create`, `render_batch_create`,
`render_create`, `timeline_apply_operations` (lots effets/rendu
concurrents). Plus, depuis ce lot, l'`errors_contract` élargi du
générateur : 4 → 17 codes (§2).

À faire **dans le même lot**, jamais l'un sans les autres (règle du
guide) :

1. **Registre d'abord** (propriétaire registre, hors zone agent 10) :
   a. schéma `audio_session_update` : ajouter `pan_left`/`pan_right`
      (`_NUM(-1,1)`) aux propriétés d'opération `track_mix` — le
      handler les accepte (exclusifs de `pan`, `pan_right` refusé sur
      mono) mais `additionalProperties: false` les rend inaccessibles
      via MCP (prouvé : `tools show yourcut.audio_session_update` ne
      contient ni l'un ni l'autre) ; descriptions pan/undo-redo/
      `process_apply gain db`/send défaut −12 dB/`track_input`
      (agent 01 §suites 1 et 3) ;
   b. `anyOf` source exacte dans les specs `music_analyze` et
      `asset_scene_list` (`file` XOR `project_id+asset_id`, forme
      exacte prouvée côté CLI par l'agent 04 ; `_input()` à étendre),
      puis retirer le shim CLI devenu redondant ;
   c. docstring `text_update` (agent 02 §5.2) ;
   d. `outputSchema` des listes sous-déclarées (§3 : `job_list`,
      `template_list`, `lut_list`, `publish_list`,
      `audio_command_list`, `audio_plugin_list`) + enum états/kinds
      de jobs si le guide doit les promettre.
2. **Manifeste** : `python3 docs/mcp-quantum/generer_manifeste.py`
   puis `--check` vert + `python3 docs/mcp-quantum/test_manifeste.py`.
   Au passage, décider et poser dans le générateur (pas à la main dans
   le JSON) : `deployment.status` (live déployé, guide v1.24.0 — le
   `not_deployed`/`feature_flag_default: false` actuels sont périmés),
   champ explicite pour les 7 méta hors manifeste (§1), et mettre à
   jour `test_non_deploye_par_defaut` en conséquence.
3. **Guide MCP Quantum** : bump `GUIDE_VERSION` (> v1.24.0) dans le
   même lot que manifeste + connecteur ; chapitre YourCut régénéré
   depuis le manifeste (l'ancien `docs/guide-ia/06-yourcut-montage.md`
   décrit 41 outils, hors zone ici) : mentionner relecture
   `timeline_get` (transitions/effets/textes), xfade + refus
   déclarés, `truncated` (§3), codes d'erreur §2 (dont
   `job_not_found` absent du guide v1.23.0), états de jobs, compteurs
   §1. Parité guide ↔ `tools/list` prouvée par test avant annonce.
4. **Connecteur** (`CONNECTOR.md` Quantum MCP) aligné sur la nouvelle
   version/compteurs dans le même lot — la dérive v1.24.0/197 doc vs
   v1.23.0/188 live relevée par l'agent 14 ne doit pas se reproduire.
5. **Preuve live** après déploiement : `ecosystem.guide` +
   `tools/list` (90 `yourcut.*`, descriptions xfade/timeline_get à
   jour, `pan_left` présent dans le schéma, `anyOf` présent),
   une lecture `timeline_get`/`job_list` relue. Tant que ce n'est pas
   fait, le MCP en ligne continue de dire l'ancien texte transitions.

## 6. Non vérifié

- Aucun appel MCP Quantum live dans ce lot (lecture des rapports
  agents 14/02/04 + code et CLI locaux seulement) ; l'état live
  v1.24.0/197/90 vient du contexte de mission, pas d'une sonde ici.
- Pagination au-delà des max (200/500/1000/2000) non exercée à
  l'échelle ; aucun curseur n'existe pour la prouver.
- `retryable`/`details` côté Quantum : prouvés par l'agent 14 en
  v1.23.0, non re-sondés en v1.24.0.
