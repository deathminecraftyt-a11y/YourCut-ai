# Plan `ai_tool` — les 96 valeurs non canoniques : mapping, décisions, vérification sans perte

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier, dans
`~/workspace/YourCut-ai`. **Aucun JSON modifié, aucun commit, aucun outil
enregistré.** Sources : `plan-normalisation.md` (§2.2, §3.2, §4),
`plan-registre-outils.md` (§1–§9), `registre-outils-prototype.md`,
`alias-outils-prototype.md`, `plan-gel-noms-outils.md`, et relecture directe
des 150 rapports `docs/catalogue/agents/agent-*.json`.

## 0. État mesuré (recompté, pas repris)

- 1320 lignes, 1224 `ai_tool` canoniques au sens syntaxique (§1), **96 non
  canoniques, 96 valeurs distinctes, 19 fichiers** — conforme à
  `plan-normalisation.md` §2.2. Fichiers : agent-003, agent-004, agent-090,
  agent-094, agent-098, agent-150 (9 chacun), agent-051 (8, encore non paddé
  `agent-51.json`), agent-081 (7), agent-092, agent-115 (6), agent-013,
  agent-014 (3), agent-039, agent-063 (2), agent-001, agent-002, agent-011,
  agent-117, agent-123 (1).
- Empreintes de l'instantané lu (JSON compact `[id, ai_tool]` trié par id,
  SHA-256) : 96 lignes =
  `243e8910284725fb06298dc71a495141cf4abe5c417f1f8935f6d64e5fb2c3e5` ;
  1320 lignes =
  `5d3426d6697f90c13a3e8c989ac2e1ae9d2044262f8bab072f7890d7b0a7d68f`.
  Si ces empreintes changent, les tables §3 sont périmées et doivent être
  régénérées, pas corrigées à la main.
- Statuts des 96 lignes : `codee_non_prouvee` 60, `a_creer` 23,
  `disponible_prouvee_ia` 6, `materiel_cloud_licence` 5, `moteur_separe` 2.
  La normalisation ne change aucun statut — y compris les 6 « prouvées »
  dont certaines reposent sur un outil fantôme ou resserré (id 2, 553).

## 1. Deux « canoniques » à ne pas confondre (décision structurante)

| Niveau | Définition | Source | Ce plan |
|---|---|---|---|
| **Syntaxique** | un seul outil, `^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$` | plan-normalisation §2.2 | **étape 1, sans perte, mécanique** : décomposer les 96 en appels (§2–§3) |
| **Registre** | plat `yourcut.<objet singulier>_…_<verbe fermé>`, valeur = argument, plafond 120, alias jamais exposés MCP | plan-registre §2–§4, gel P0-7 | **étape 2, sémantique, arbitrages §9/P1 en attente** : colonne « décision registre » des tables, rien n'est appliqué |
| **Branché** | les 38 outils réels du MCP | plan-registre §2, prototype `EXISTING_TOOLS` | constat seulement |

Mesure qui impose la séparation : l'expansion syntaxique des 96 donne
**143 appels, 90 noms distincts, tous syntaxiquement canoniques**, mais le
validateur du prototype registre n'en accepte que **33/90 distincts
(72/143 appels)** ; 57 noms échouent (`verb_not_closed` 36, `not_flat` 14,
`plural_object` 9, `banned_segment` 5, `banned_abbreviation` 1, codes
chevauchants). Et parmi les 33 acceptés, plusieurs doivent encore être
absorbés sémantiquement (`format_export`, `marketplace_*`, `workspace_*`
candidats `ui_only`). Conclusion : **rendre les 96 syntaxiquement propres
ne les rend ni canoniques au registre, ni branchés** ; fusionner les deux
étapes en une passe reviendrait à trancher les arbitrages P0-7/P1 en
silence dans un script. À l'inverse, 48 appels / 19 noms distincts des 96
sont déjà des outils branchés (`render_create` ×10, `project_create` ×7,
`color_update` ×6, `project_get` ×4…) : pour eux, seule l'annotation
polluait le nom.

## 2. Schéma cible et règles de décomposition

### 2.1 Schéma (révision minimale du §3.2 de plan-normalisation)

Le schéma plat proposé (`ai_tool_params` + `ai_tool_note` uniques) perd
l'**attachement** : id 857 le paramètre est sur le 2e outil, id 820–823 sur
le 1er, id 444 `sections` sur le 1er et la note pipette sur le 2e, id 29 la
relation « lecture via » sur le 3e. On remplace donc par des appels
structurés, champs dérivés conservés pour compatibilité :

```json
{
  "ai_tool": "<premier appel expansé, compatibilité matrice>",
  "ai_tools": ["<tous les appels, ordre du raw>"],
  "ai_tool_calls": [{
    "name": "yourcut.workspace_mode_set",
    "params": {"mode": "fullscreen"},
    "param_names": [],
    "note": "proposé",
    "relation": null
  }],
  "ai_tool_category": "composite|slash|parametre|annotation|numerique",
  "ai_tool_raw": "<valeur d'origine verbatim, obligatoire, jamais supprimé>"
}
```

- `ai_tool` = premier appel expansé. **Ce n'est pas un outil « principal »
  sémantique** : id 553 le premier est `qa_report` (resserré, ne prouve pas
  LUFS), id 827 `export_interchange` (P0.4 l'exclut du timecode), id 2
  `project_open` (alias fantôme). Tout consommateur doit lire
  `ai_tools`/`ai_tool_calls` ; la matrice doit signaler les composites.
- `params` : valeurs **chaînes verbatim** (`vbr1Pass`, `crf|cqp` gardés),
  sauf liste blanche de typage à valider (`width`/`height` entiers,
  ids 819–823). `param_names` : paramètres nommés sans valeur
  (`width,height` libres id 824, `audio_codec` id 862, `expires_at` id
  1077) — **aucune valeur inventée**, pas de `auto_on_import: true` (id 108).
- `note` : fragment verbatim entre parenthèses ou après `;`, accents et
  orthographe d'origine (`propose` sans accent conservé) ; les blocages
  (`bloque sans compte`, `bloque licence`, `pas d'encodeur`) sont des notes
  de statut, jamais jetés. `relation` : `alias_propose_de` (id 2),
  `lecture_via` (id 29), `secondaire_existant` (ids 785, 788).
- Paramètres **interprétés** (marqués dans les tables) : `sections=[hsl]`
  (ids 441–445, 448), `preset_id=eac3|atmos|720p|…` (ids 801–809),
  `format=edl` (id 827). Ce sont des lectures candidates, signalées comme
  telles dans le script (`interpreted: true`), pas des transcriptions.
- Recommandation inchangée (plan-normalisation §3.2) : enrichir les
  **1320 lignes** dans la même passe (`ai_tools=[ai_tool]`, un appel,
  `ai_tool_raw` identique, catégorie `canonique`), sinon deux schémas
  coexistent et chaque lecteur réimplémente le repli.

### 2.2 Catégories exclusives (priorité, reproductible)

1. **Composite** (31) : ≥ 2 tokens `yourcut.*` dans le raw. Séparateurs
   `+`, `/`, `;` et relations en texte libre. Cas spécial id 29 :
   `project_preferences_get/set` + `project_get` = 3 appels pour 2 tokens.
2. **Slash** (11) : 1 token, slash d'outil en tête — `get/set`,
   `list/install`, suffixe relatif `/ .apply` (préfixe reconstruit).
   Le slash **dans** une parenthèse n'est pas un slash d'outil
   (`vfr/cfr` id 825 → annotation, `fps_num/fps_den` id 826 → composite).
3. **Numérique** (2) : `animation.2d/3d` → `animation_2d/3d` syntaxique
   seulement (voir §4.3).
4. **Paramètre** (23) : reste avec `clé=valeur` explicite.
5. **Annotation** (29) : reste — parenthèse seule, paramètre implicite
   (`sections.*`, `preset …`), ou fragment moteur après `;`.

Comptabilité des appels : 31 composites → 67 appels, 11 slash → 22,
23 + 29 + 2 → 54 ; **total 143**. Tokens bruts : 131 occurrences /
78 distincts ; expansion : **+12 appels** (11 seconds outils de slash +
1 `project_preferences_set` id 29), 14 noms distincts nouveaux moins les
2 noms numériques d'origine = **90 distincts**. 129/143 appels sont plats,
les 14 non plats sont exactement la bibliothèque (ids 705–712).

## 3. Mapping des 96, par catégorie

Lecture : `ai_tool_raw` est la valeur actuelle verbatim ; `ai_tools` est
l'expansion syntaxique (étape 1) ; la dernière colonne est la décision
registre **proposée** (étape 2, post-arbitrage, non appliquée ici).

### 3.1 Composite — 31 lignes, 67 appels

| id (fichier) | `ai_tool_raw` | `ai_tools` (expansion syntaxique) | paramètres attachés | note / relation | décision registre (étape 2, non appliquée) |
|---|---|---|---|---|---|
| 2 (agent-001.json) | `yourcut.project_open (alias propose de yourcut.project_get)` | `yourcut.project_open`<br>`yourcut.project_get` | — | relation: `alias propose de` (1→2) | Alias → `project_get` existant ; ne pas créer `project_open` (fantôme, decisions P0) |
| 10 (agent-002.json) | `yourcut.project_template_list + yourcut.project_create_from_template` | `yourcut.project_template_list`<br>`yourcut.project_create_from_template` | — | séparateur `+` | `project_template_list`→ candidat `template_list` ; création → `project_create(template_id)` ou `template_apply` : à trancher |
| 26 (agent-003.json) | `yourcut.history_undo / yourcut.history_redo (existants)` | `yourcut.history_undo`<br>`yourcut.history_redo` | — | `(existants)` | 2 existants, aucun nouvel outil |
| 27 (agent-004.json) | `yourcut.shortcuts_list / yourcut.shortcuts_set (proposes, spec.json)` | `yourcut.shortcuts_list`<br>`yourcut.shortcuts_set` | — | `(proposes, spec.json)` | Pluriel rejeté ; `ui_only` ou propriétaire unique `shortcut_list/set` (plan §5.5) |
| 28 (agent-004.json) | `yourcut.profile_list / yourcut.profile_upsert (proposes)` | `yourcut.profile_list`<br>`yourcut.profile_upsert` | — | `(proposes)` | `upsert` hors verbes : scinder create/update, discriminant absent ; `ui_only` candidat |
| 29 (agent-004.json) | `yourcut.project_preferences_get/set (proposes); lecture via yourcut.project_get existant` | `yourcut.project_preferences_get`<br>`yourcut.project_preferences_set`<br>`yourcut.project_get` | — | `(proposes); lecture via … existant` | Expansion get/set + lecture existante ; singulier `preference_*` ou `ui_only` |
| 34 (agent-004.json) | `yourcut.project_lock / yourcut.project_unlock (proposes)` | `yourcut.project_lock`<br>`yourcut.project_unlock` | — | `(proposes)` | Verbes hors liste ; `collab_lock_acquire/release(resource_type=project)` hors énumération actuelle, ou verrou local `ui_only` |
| 35 (agent-004.json) | `yourcut.project_get / yourcut.project_list (existants)` | `yourcut.project_get`<br>`yourcut.project_list` | — | `(existants)` | 2 existants |
| 96 (agent-011.json) | `yourcut.media_folder_assign + yourcut.media_search_by_folder` | `yourcut.media_folder_assign`<br>`yourcut.media_search_by_folder` | — | séparateur `+` | `media_*`→ famille `asset_*` candidate (`asset_list` + dossier) ; verbes à refaire |
| 107 (agent-013.json) | `yourcut.asset_proxy_status + yourcut.asset_proxy_toggle` | `yourcut.asset_proxy_status`<br>`yourcut.asset_proxy_toggle` | — | séparateur `+` | `status`→`_get` suggéré ; `toggle`→`_update(enabled=?)`, valeur absente = `alias_incomplet` |
| 444 (agent-51.json) | `yourcut.color_update sections.hsl hue/sat (propose); yourcut.color_pick (a creer, pipette)` | `yourcut.color_update`<br>`yourcut.color_pick` | 1:`sections=[hsl]`, `hue/sat` résidu | `(propose)` ; 2:`(a creer, pipette)` | 1 existant étendu ; `color_pick` verbe hors liste, lecture pipette à nommer |
| 553 (agent-63.json) | `yourcut.qa_report (existant); yourcut.audio_loudness_read (propose temps reel)` | `yourcut.qa_report`<br>`yourcut.audio_loudness_read` | — | 1:`(existant)` ; 2:`(propose temps reel)` | LUFS → `qa_check(kind=loudness, phase=?)` phase absente ; `qa_report` resserré ne prouve pas la mesure |
| 554 (agent-63.json) | `yourcut.audio_plugin_list / yourcut.audio_plugin_insert` | `yourcut.audio_plugin_list`<br>`yourcut.audio_plugin_insert` | — | séparateur `/` | `audio_plugin_list`→`plugin_list(kind=audio)` ; `insert` (chaîne) ≠ `install` (code tiers) : à trancher |
| 785 (agent-90.json) | `yourcut.format_export (format=gif, propose); yourcut.asset_import existant` | `yourcut.format_export`<br>`yourcut.asset_import` | 1:`format=gif` | 1:`propose` ; 2:`existant` | Absorption format (voir §4) + import secondaire : relation lecture/écriture à confirmer |
| 788 (agent-90.json) | `yourcut.format_export (format=png, propose); yourcut.asset_import existant` | `yourcut.format_export`<br>`yourcut.asset_import` | 1:`format=png` | 1:`propose` ; 2:`existant` | Idem 785 |
| 820 (agent-094.json) | `yourcut.project_create (width=1080,height=1920) / preset propose yourcut.format_preset` | `yourcut.project_create`<br>`yourcut.format_preset` | 1:`width=1080,height=1920` | 2:`preset propose` | `format_preset` sans verbe = `alias_incomplet` (list/create/preset_id ?) |
| 821 (agent-094.json) | `yourcut.project_create (width=1080,height=1080) / preset propose yourcut.format_preset` | `yourcut.project_create`<br>`yourcut.format_preset` | 1:`width=1080,height=1080` | 2:`preset propose` | Idem 820 |
| 822 (agent-094.json) | `yourcut.project_create (width=1080,height=1350) / preset propose yourcut.format_preset` | `yourcut.project_create`<br>`yourcut.format_preset` | 1:`width=1080,height=1350` | 2:`preset propose` | Idem 820 |
| 823 (agent-094.json) | `yourcut.project_create (width=2520,height=1080) / preset propose yourcut.format_preset` | `yourcut.project_create`<br>`yourcut.format_preset` | 1:`width=2520,height=1080` | 2:`preset propose` | Idem 820 |
| 824 (agent-094.json) | `yourcut.project_create / yourcut.render_create (width,height libres)` | `yourcut.project_create`<br>`yourcut.render_create` | param_names:`width,height` (libres) | `(width,height libres)` | 2 existants ; valeurs libres, aucun preset |
| 826 (agent-094.json) | `yourcut.render_create (fps_num/fps_den) / propose yourcut.render_cfr_normalize` | `yourcut.render_create`<br>`yourcut.render_cfr_normalize` | 1:param_names:`fps_num,fps_den` | 2:`propose` | `render_cfr_normalize` verbe hors liste ; absorption `render_create` ou job : à trancher |
| 827 (agent-094.json) | `yourcut.export_interchange (edl) / propose yourcut.timecode_convert` | `yourcut.export_interchange`<br>`yourcut.timecode_convert` | 1:`format=edl` (interprété) | 2:`propose` | P0.4 : timecode ≠ `export_interchange` ; outils timeline/clip existants, `timecode_convert` à justifier |
| 857 (agent-98.json) | `yourcut.export_encoders_list + yourcut.export_encoding_plan (preference=hardware)` | `yourcut.export_encoders_list`<br>`yourcut.export_encoding_plan` | 2:`preference=hardware` | séparateur `+` | 1→`system_encoder_list` (singulier) ; 2→`export_preview` (plan §5.1) |
| 1004 (agent-115.json) | `yourcut.automation_recipe_validate / yourcut.automation_recipe_run` | `yourcut.automation_recipe_validate`<br>`yourcut.automation_recipe_run` | — | séparateur `/` | → `automation_rule_check` + `job_start(kind=automation_rule)` (plan §5.5) |
| 1006 (agent-115.json) | `yourcut.job_start / yourcut.job_status / yourcut.job_cancel` | `yourcut.job_start`<br>`yourcut.job_status`<br>`yourcut.job_cancel` | — | séparateur `/` | 3 existants : surface API, aucun nouvel outil |
| 1007 (agent-115.json) | `yourcut.project_create / yourcut.project_list / yourcut.project_get / yourcut.project_snapshot` | `yourcut.project_create`<br>`yourcut.project_list`<br>`yourcut.project_get`<br>`yourcut.project_snapshot` | — | séparateur `/` | 4 existants |
| 1008 (agent-115.json) | `yourcut.asset_import / yourcut.asset_probe` | `yourcut.asset_import`<br>`yourcut.asset_probe` | — | séparateur `/` | 2 existants |
| 1010 (agent-115.json) | `yourcut.render_create / yourcut.render_status` | `yourcut.render_create`<br>`yourcut.render_status` | — | séparateur `/` | 2 existants |
| 1012 (agent-115.json) | `yourcut.subtitles_automate / yourcut.captions_get / yourcut.captions_update` | `yourcut.subtitles_automate`<br>`yourcut.captions_get`<br>`yourcut.captions_update` | — | séparateur `/` | `subtitles_automate`→`captions_generate` candidat ; get/update existants |
| 1023 (agent-117.json) | `yourcut.plugin_list / yourcut.plugin_set_enabled` | `yourcut.plugin_list`<br>`yourcut.plugin_set_enabled` | — | séparateur `/` | `plugin_list` canonique plan ; `set_enabled`→`plugin_update(enabled=?)` valeur absente |
| 1315 (agent-150.json) | `yourcut.api_exchange (propose); existant yourcut.export_interchange` | `yourcut.api_exchange`<br>`yourcut.export_interchange` | — | 1:`(propose)` ; 2:`existant` | P0.4 : → `interchange_import` (nouveau) + `export_interchange` existant ; `api_exchange` sans verbe rejeté |

### 3.2 Slash get/set, list/install et suffixe relatif — 11 lignes, 22 appels

| id (fichier) | `ai_tool_raw` | `ai_tools` (expansion syntaxique) | paramètres attachés | note / relation | décision registre (étape 2, non appliquée) |
|---|---|---|---|---|---|
| 18 (agent-003.json) | `yourcut.workspace_layout_get/set (proposé)` | `yourcut.workspace_layout_get`<br>`yourcut.workspace_layout_set` | — | `(proposé)` | Forme valide mais disposition de fenêtres : `ui_only` candidat (plan §1.6) |
| 30 (agent-004.json) | `yourcut.preferences_get/set (proposes)` | `yourcut.preferences_get`<br>`yourcut.preferences_set` | — | `(proposes)` | Pluriel rejeté ; `ui_only` candidat |
| 705 (agent-081.json) | `yourcut.library.templates.list / .apply` | `yourcut.library.templates.list`<br>`yourcut.library.templates.apply` | — | suffixe relatif `.apply` | Non plat + pluriel : redesign `template_list/apply` candidat, pas un aplatissement mécanique |
| 706 (agent-081.json) | `yourcut.library.compositions.save / .insert` | `yourcut.library.compositions.save`<br>`yourcut.library.compositions.insert` | — | suffixe relatif `.insert` | Non plat, verbes save/insert hors liste : famille bibliothèque à concevoir |
| 708 (agent-081.json) | `yourcut.library.logos.add / .place` | `yourcut.library.logos.add`<br>`yourcut.library.logos.place` | — | suffixe relatif `.place` | Idem 706 (add/place) |
| 709 (agent-081.json) | `yourcut.library.shapes.list / .insert` | `yourcut.library.shapes.list`<br>`yourcut.library.shapes.insert` | — | suffixe relatif `.insert` | Idem 706 |
| 710 (agent-081.json) | `yourcut.library.icons.search / .insert` | `yourcut.library.icons.search`<br>`yourcut.library.icons.insert` | — | suffixe relatif `.insert` | Idem 706 (search→list/query ?) |
| 711 (agent-081.json) | `yourcut.library.stickers.add / .insert` | `yourcut.library.stickers.add`<br>`yourcut.library.stickers.insert` | — | suffixe relatif `.insert` | Idem 706 |
| 712 (agent-081.json) | `yourcut.library.emojis.search / .insert` | `yourcut.library.emojis.search`<br>`yourcut.library.emojis.insert` | — | suffixe relatif `.insert` | Idem 706 |
| 1319 (agent-150.json) | `yourcut.marketplace_plugin_list/install (proposes, bloques)` | `yourcut.marketplace_plugin_list`<br>`yourcut.marketplace_plugin_install` | `kind=plugin` (imposé registre) | `(proposes, bloques)` | P0.7 : → `marketplace_item_list/install(kind=plugin)` ; arbitrage P1-11 |
| 1320 (agent-150.json) | `yourcut.marketplace_template_list/install (proposes)` | `yourcut.marketplace_template_list`<br>`yourcut.marketplace_template_install` | `kind=template` (imposé registre) | `(proposes)` | P0.7 : → `marketplace_item_list/install(kind=template)` ; arbitrage P1-11 |

### 3.3 Paramètre explicite `clé=valeur` — 23 lignes, 23 appels

| id (fichier) | `ai_tool_raw` | `ai_tools` (expansion syntaxique) | paramètres attachés | note / relation | décision registre (étape 2, non appliquée) |
|---|---|---|---|---|---|
| 21 (agent-003.json) | `yourcut.workspace_mode_set mode=fullscreen (proposé)` | `yourcut.workspace_mode_set` | `mode=fullscreen` | `(proposé)` | 1 outil, mode = énumération ; `ui_only` candidat |
| 22 (agent-003.json) | `yourcut.workspace_mode_set mode=cinema (proposé)` | `yourcut.workspace_mode_set` | `mode=cinema` | `(proposé)` | Idem 21 |
| 23 (agent-003.json) | `yourcut.workspace_mode_set mode=compact (proposé)` | `yourcut.workspace_mode_set` | `mode=compact` | `(proposé)` | Idem 21 |
| 24 (agent-003.json) | `yourcut.workspace_mode_set mode=professional (proposé)` | `yourcut.workspace_mode_set` | `mode=professional` | `(proposé)` | Idem 21 |
| 109 (agent-013.json) | `yourcut.asset_proxy_toggle (mode=original)` | `yourcut.asset_proxy_toggle` | `mode=original` | parenthèse = paramètre | `toggle` verbe hors liste (voir 107) ; mode conservé |
| 118 (agent-014.json) | `yourcut.track_add (kind=audio)` | `yourcut.track_add` | `kind=audio` | parenthèse = paramètre | `add`→`track_create(kind=audio)` candidat |
| 119 (agent-014.json) | `yourcut.track_add (kind=image)` | `yourcut.track_add` | `kind=image` | parenthèse = paramètre | Idem 118 |
| 120 (agent-014.json) | `yourcut.track_add (kind=text)` | `yourcut.track_add` | `kind=text` | parenthèse = paramètre | Idem 118 |
| 784 (agent-90.json) | `yourcut.format_export (format=mjpeg, propose)` | `yourcut.format_export` | `format=mjpeg` | `propose` | `format_export` forme valide mais absorption registre à trancher (§4) |
| 786 (agent-90.json) | `yourcut.format_export (format=apng, bloque: pas d'encodeur)` | `yourcut.format_export` | `format=apng` | `bloque: pas d'encodeur` | Idem 784 ; blocage = note de statut, pas un outil |
| 787 (agent-90.json) | `yourcut.format_export (format=tiff, propose)` | `yourcut.format_export` | `format=tiff` | `propose` | Idem 784 |
| 789 (agent-90.json) | `yourcut.format_export (format=jpeg, propose)` | `yourcut.format_export` | `format=jpeg` | `propose` | Idem 784 |
| 790 (agent-90.json) | `yourcut.format_export (format=exr, propose)` | `yourcut.format_export` | `format=exr` | `propose` | Idem 784 ; doublon potentiel 791, ne pas fusionner les lignes |
| 791 (agent-90.json) | `yourcut.format_export (format=openexr, propose, alias exr)` | `yourcut.format_export` | `format=openexr` | `propose, alias exr` | Alias de valeur exr/openexr à trancher ; ligne conservée |
| 792 (agent-90.json) | `yourcut.render_create (preset_id=audio-wav, existant non branche)` | `yourcut.render_create` | `preset_id=audio-wav` | `existant non branche` | `render_create` existant ; « existant non branché » contradictoire : vérifier le preset, pas le nom |
| 819 (agent-094.json) | `yourcut.project_create (width=1920,height=1080)` | `yourcut.project_create` | `width=1920,height=1080` | parenthèse = paramètres | Existant ; typage entier candidat, raw conservé |
| 854 (agent-98.json) | `yourcut.export_encoding_plan (bitrate_mode=cbr)` | `yourcut.export_encoding_plan` | `bitrate_mode=cbr` | parenthèse = paramètre | `export_encoding_plan`→`export_preview` (plan §5.1), `_plan` banni |
| 855 (agent-98.json) | `yourcut.export_encoding_plan (bitrate_mode=vbr1Pass)` | `yourcut.export_encoding_plan` | `bitrate_mode=vbr1Pass` | parenthèse = paramètre | Idem 854 ; casse de valeur conservée |
| 856 (agent-98.json) | `yourcut.export_encoding_plan (bitrate_mode=crf\|cqp, crf)` | `yourcut.export_encoding_plan` | `bitrate_mode=crf\|cqp` + param_name `crf` | parenthèse = paramètre | Alternative non résolue : ne pas choisir ; `\|` du raw remplacé par `/` dans la matrice actuelle |
| 858 (agent-98.json) | `yourcut.export_encoding_plan (preference=software)` | `yourcut.export_encoding_plan` | `preference=software` | parenthèse = paramètre | Idem 854 |
| 859 (agent-98.json) | `yourcut.export_encoding_plan (preference=gpu)` | `yourcut.export_encoding_plan` | `preference=gpu` | parenthèse = paramètre | Idem 854 |
| 860 (agent-98.json) | `yourcut.export_encoding_plan (preference=cpu)` | `yourcut.export_encoding_plan` | `preference=cpu` | parenthèse = paramètre | Idem 854 |
| 861 (agent-98.json) | `yourcut.export_encoding_plan (bitrate_mode=vbr2Pass)` | `yourcut.export_encoding_plan` | `bitrate_mode=vbr2Pass` | parenthèse = paramètre | Idem 854 |

### 3.4 Annotation / paramètre implicite — 29 lignes, 29 appels

| id (fichier) | `ai_tool_raw` | `ai_tools` (expansion syntaxique) | paramètres attachés | note / relation | décision registre (étape 2, non appliquée) |
|---|---|---|---|---|---|
| 19 (agent-003.json) | `yourcut.workspace_panel_resize (proposé)` | `yourcut.workspace_panel_resize` | — | `(proposé)` | Verbe hors liste ; panneau = `ui_only` candidat |
| 20 (agent-003.json) | `yourcut.workspace_panel_detach (proposé)` | `yourcut.workspace_panel_detach` | — | `(proposé)` | Idem 19 |
| 25 (agent-003.json) | `yourcut.history_list (existant)` | `yourcut.history_list` | — | `(existant)` | Existant |
| 31 (agent-004.json) | `yourcut.project_snapshot (existant)` | `yourcut.project_snapshot` | — | `(existant)` | Existant hérité gelé |
| 32 (agent-004.json) | `yourcut.backup_export_external (propose)` | `yourcut.backup_export_external` | — | `(propose)` | Verbe médian ; → `project_archive_create(destination=external)` candidat |
| 33 (agent-004.json) | `yourcut.backup_cloud_sync (propose, bloque sans compte)` | `yourcut.backup_cloud_sync` | — | `(propose, bloque sans compte)` | `sync` hors verbes ; blocage compte conservé en note |
| 108 (agent-013.json) | `yourcut.asset_proxy_create (auto_on_import)` | `yourcut.asset_proxy_create` | param_name:`auto_on_import` | `(auto_on_import)` | Déclencheur, pas valeur inventée (`true` non écrit) |
| 441 (agent-51.json) | `yourcut.color_update sections.wheels (propose)` | `yourcut.color_update` | `sections=[wheels]` (interprété) | `(propose)` | `color_update` existant ; même nom dans agent_051/spec.json |
| 442 (agent-51.json) | `yourcut.color_update sections.basic (propose)` | `yourcut.color_update` | `sections=[basic]` (interprété) | `(propose)` | Idem 441 |
| 443 (agent-51.json) | `yourcut.color_update sections.hsl (propose)` | `yourcut.color_update` | `sections=[hsl]` (interprété) | `(propose)` | Idem 441 |
| 445 (agent-51.json) | `yourcut.color_update sections.hsl luma (propose); mode luma-only a creer moteur` | `yourcut.color_update` | `sections=[hsl]`, `luma` résidu | `(propose); mode luma-only a creer moteur` | Second fragment = note moteur, pas un outil |
| 446 (agent-51.json) | `yourcut.color_skin_correct (propose, preset HSL Secondary)` | `yourcut.color_skin_correct` | — | `(propose, preset HSL Secondary)` | Verbe hors liste ; preset en note |
| 447 (agent-51.json) | `yourcut.color_skin_detect (propose, lecture: part peau + teinte moyenne)` | `yourcut.color_skin_detect` | — | `(propose, lecture: part peau + teinte moyenne)` | Sorties en note ; verbe hors liste, lecture à nommer |
| 448 (agent-51.json) | `yourcut.color_update sections.hsl+hsl_show_mask (propose); isolation finale a creer` | `yourcut.color_update` | `sections=[hsl]` + param_name `hsl_show_mask` | `(propose); isolation finale a creer` | `+` interne aux paramètres, pas un 2e outil |
| 801 (agent-92.json) | `yourcut.render_create (preset eac3 a creer)` | `yourcut.render_create` | `preset_id=eac3` (interprété) | `(preset eac3 a creer)` | `render_create` existant ; preset à créer, pas un outil |
| 802 (agent-92.json) | `yourcut.render_create (preset atmos, bloque licence)` | `yourcut.render_create` | `preset_id=atmos` (interprété) | `(preset atmos, bloque licence)` | Idem 801 ; blocage licence conservé |
| 804 (agent-92.json) | `yourcut.render_create (preset 720p a creer)` | `yourcut.render_create` | `preset_id=720p` (interprété) | `(preset 720p a creer)` | Idem 801 |
| 806 (agent-92.json) | `yourcut.render_create (preset 1440p a creer)` | `yourcut.render_create` | `preset_id=1440p` (interprété) | `(preset 1440p a creer)` | Idem 801 |
| 808 (agent-92.json) | `yourcut.render_create (preset 5k a creer)` | `yourcut.render_create` | `preset_id=5k` (interprété) | `(preset 5k a creer)` | Idem 801 |
| 809 (agent-92.json) | `yourcut.render_create (preset 6k a creer)` | `yourcut.render_create` | `preset_id=6k` (interprété) | `(preset 6k a creer)` | Idem 801 |
| 825 (agent-094.json) | `yourcut.asset_probe (a etendre: r_frame_rate + verdict vfr/cfr) propose` | `yourcut.asset_probe` | param_names:`r_frame_rate` ; sortie `vfr/cfr` | `(a etendre: …) propose` | P0.3 : extension déclarée `frame_rate_mode=vfr\|cfr` de `asset_probe` existant |
| 862 (agent-98.json) | `yourcut.export_encoding_plan (audio_codec, audio_bitrate_kbps)` | `yourcut.export_encoding_plan` | param_names:`audio_codec,audio_bitrate_kbps` | parenthèse = noms de paramètres | → `export_preview` (voir 854) ; aucune valeur inventée |
| 1077 (agent-123.json) | `yourcut.share_link_create (expires_at obligatoire)` | `yourcut.share_link_create` | param_name requis:`expires_at` | `(expires_at obligatoire)` | `share_link_create` canonique plan mais `resource_type` absent = `alias_incomplet` registre |
| 1312 (agent-150.json) | `yourcut.collab_share_plan (propose)` | `yourcut.collab_share_plan` | — | `(propose)` | `_plan` banni ; → `share_link_create(resource_type=?)` incomplet ou `ui_only` (P1-9) |
| 1313 (agent-150.json) | `yourcut.dam_sync_plan (propose)` | `yourcut.dam_sync_plan` | — | `(propose)` | `dam`+`_plan` bannis ; famille intégration à concevoir |
| 1314 (agent-150.json) | `yourcut.production_sync (propose)` | `yourcut.production_sync` | — | `(propose)` | Sans verbe ; intégration à concevoir |
| 1316 (agent-150.json) | `yourcut.project_exchange (propose)` | `yourcut.project_exchange` | — | `(propose)` | Sans verbe ; proche `interchange_import/export_interchange`, à justifier |
| 1317 (agent-150.json) | `yourcut.dependencies_audit (propose)` | `yourcut.dependencies_audit` | — | `(propose)` | `audit`→`_check`, pluriel→`dependency_check` candidat |
| 1318 (agent-150.json) | `yourcut.library_sync_plan (propose)` | `yourcut.library_sync_plan` | — | `(propose)` | `_plan` banni ; → `job_start(kind=library_sync)` / preview (plan §5.5) |

### 3.5 Segment numérique — 2 lignes, 2 appels

| id (fichier) | `ai_tool_raw` | `ai_tools` (expansion syntaxique) | paramètres attachés | note / relation | décision registre (étape 2, non appliquée) |
|---|---|---|---|---|---|
| 342 (agent-039.json) | `yourcut.animation.2d` | `yourcut.animation_2d` | — | segment numérique | `animation_2d` syntaxique seulement, sans verbe : candidat `animation_create(mode=2d)` à trancher ; écho agent_039/spec.json |
| 343 (agent-039.json) | `yourcut.animation.3d` | `yourcut.animation_3d` | — | segment numérique | Idem 342 (`mode=3d`) |
## 4. Décisions transverses et arbitrages

### 4.1 Tranché par ce plan (mécanique, sans arbitrage)

- Décomposition en appels structurés (§2.1), raw obligatoire, ordre du raw
  conservé, aucune fusion de lignes (ids 790/791 EXR/OpenEXR restent deux
  lignes, l'alias de valeur se tranche au registre).
- Les 35 paires `clé=valeur` explicites (30 lignes : 23 paramètre +
  7 composites) vont dans `params` de l'appel porteur ; l'alternative
  `bitrate_mode=crf|cqp` (id 856) et le `crf` nu restent non résolus —
  le script ne choisit pas. Noter que `build_matrix.py` remplace `|` par
  `/` : la matrice actuelle affiche donc une valeur fausse pour id 856,
  le JSON, lui, est intact.
- Échos `spec.json` : les 8 noms d'`agent_051/spec.json` sont exactement
  les raws des ids 441–448 et les 2 d'`agent_039/spec.json` ceux des ids
  342–343 (vérifié par grep) : appliquer la même table des deux côtés,
  après contrôle d'id, dans la passe spec de plan-normalisation §3.3 —
  pas de mapping divergent.

### 4.2 `alias_incomplet` — bloque l'étape 2, on ne devine pas

Discriminant ou valeur absente de l'origine (règle plan-registre §7,
prototype alias) : id 28 (`upsert` : create ou update ?), id 107
(`toggle` : `enabled` = ?), id 553 (`qa_check` : `phase` = ?), ids
820–823 (`format_preset` : list, create ou `preset_id` ?), id 1023
(`set_enabled` : valeur ?), id 1077 (`share_link_create` :
`resource_type` ?), id 1312 (idem, ou `ui_only`), id 34
(`collab_lock_*` : `resource_type=project` hors énumération actuelle).
Ces 11 lignes passent l'étape 1 sans perte et restent bloquées à l'étape 2
jusqu'à précision humaine.

### 4.3 À arbitrer (ne bloque pas l'étape 1)

1. **`format_export` ×8** (ids 784–791) : forme valide, mais le registre
   absorbe les formats dans `render_create(container=…)` dont
   l'énumération actuelle (mp4/mov/mkv/webm/gif/audio_only) ne couvre ni
   mjpeg/apng/tiff/png/jpeg/exr. Étendre `render_create`
   (`output_kind=image` ?) ou justifier un outil image : décision
   registre, pas script. Idem `export_encoding_plan` ×9 (ids 854–862,
   +857) → `export_preview` déjà proposé au plan §5.1.
2. **`ui_only` candidats, 11 lignes** : workspace/panneaux/modes
   (ids 18–24), raccourcis/profils/préférences (ids 27–30). Le plan
   registre §1.6/§5.5 les exclut du MCP par défaut ; les nommer
   proprement à l'étape 1 ne préjuge pas de leur exposition.
3. **Bibliothèque ids 705–712** (14 appels non plats, pluriels, verbes
   save/insert/add/place/search) : aplatir mécaniquement
   (`library_templates_list`) créerait 14 quasi-homonymes rejetés.
   Concevoir la famille (asset/template + kind ?) avant tout renommage.
4. **Animation ids 342–343** : `animation_2d/3d` n'a pas de verbe ;
   candidat `animation_create(mode=2d|3d)` (une valeur = un argument),
   à valider — l'alias syntaxique `_2d` ne doit pas devenir canonique.
5. **Absorptions déjà écrites au plan registre** à appliquer telles
   quelles à l'étape 2 : marketplace P0.7 (ids 1319–1320),
   interchange P0.4 (ids 827, 1315), `asset_probe` P0.3 (id 825),
   automatisation §5.5 (ids 1004, 1012, 1318), plugins §5.5
   (ids 554, 1023), `qa` seul (id 553). Arbitrages ouverts qui les
   conditionnent : P0-7 (registre/plafond/`qa`), P1-9 collaboration
   (ids 34, 1077, 1312), P1-11 marketplace/plugins (ids 1023, 1319–1320).
6. **Preset « existant non branché »** (id 792) et presets à créer
   (ids 801–809) : vérifier l'existence des presets dans le moteur avant
   de l'écrire au registre ; le nom `render_create`, lui, est branché.

## 5. Vérification sans perte (protocole de la passe, non exécutée ici)

Avant (gel + manifeste, plan-normalisation §4 étapes 1–3) :

- [ ] Empreintes §0 recalculées et égales ; sinon régénérer les tables.
- [ ] Manifeste SHA-256 des 150 rapports + archive vérifiée (dossiers non
      suivis par git : pas de filet).
- [ ] Comptes d'entrée : 1320 lignes, ids 1–1320 uniques, 1224/96,
      catégories 31/11/23/29/2, tokens bruts 131/78.

Pendant (dry-run d'abord, écriture atomique fichier par fichier) :

- [ ] Le script échoue, sans écrire, si : un raw n'est pas décomposable
      par §2.2, une paire `clé=valeur` n'atterrit pas dans `params` du bon
      appel (35 paires attendues), un fragment entre parenthèses n'est ni
      `note`, ni `params`, ni `param_names`, un id est dupliqué/absent.
- [ ] Aucun champ hors `ai_tool*` touché : hash des 7 autres champs par
      ligne identique avant/après.

Après (tous obligatoires, sinon rollback archive) :

- [ ] 1320/1320 `ai_tool` matchent la regex syntaxique ; pour les 96,
      `ai_tool_raw` == valeur du manifeste, ligne par ligne.
- [ ] 143 appels / 90 distincts pour les 96 ; écart tokens expliqué
      (+12 expansions listées §2.2, 2 renommages numériques consignés).
- [ ] Reconstruction : raw + appels + notes suffisent à régénérer
      l'original — en pratique le raw seul le garantit ; test négatif :
      sans `ai_tool_raw`, séparateurs, accents et ordre des notes sont
      perdus, donc le champ est non supprimable par un nettoyage ultérieur.
- [ ] Idempotence : un second passage ne re-décompose pas (catégorie
      `canonique`, appels inchangés, diff vide).
- [ ] `build_matrix.py` : 1320 classifiées, diff de `MATRICE-1320.md`
      limité aux 96 cellules `ai_tool` (+ correction d'affichage id 856) ;
      `queue_manager.py` inchangé par cette passe (les renommages de
      fichiers sont le chantier §3.1 de plan-normalisation, séparé).
- [ ] Étape 2 seulement : validateur registre sur les 90 noms
      (33 ok / 57 rejetés attendus avant absorptions), table d'alias
      jamais exposée MCP, `alias_incomplet` §4.2 toujours bloqués,
      plafond 120 recompté sur le registre réel resynchronisé.

## 6. Séquence proposée

1. Approuver ce mapping + schéma §2.1 (et l'enrichissement des 1320).
2. Passe scriptée étape 1 (dry-run, manifeste, archive, vérifications §5),
   coordonnée avec les renommages de fichiers et la passe `spec.json`
   (même gel, trois diffs séparés et relisibles).
3. Étape 2 registre après arbitrages P0-7/P1 : absorptions §4.3.5,
   décisions §4.3.1–4.3.4, résolution des `alias_incomplet` §4.2,
   branchement du contrôle anti-doublon dans la matrice — sinon les
   prochains agents recréeront des composites (cause racine :
   aucun schéma imposé, plan-normalisation §1).

## Non vérifié

- Existence réelle des 71 noms distincts non branchés (90 − 19) dans un
  moteur : « proposé » ici = forme et note d'origine, pas preuve.
  Les statuts des lignes n'ont pas été audités.
- Schémas d'arguments des `spec.json` agents 051/039 au-delà des noms
  cités §4.1 ; resynchronisation des 38 branchés sur le serveur MCP réel
  (repris du plan/prototype du 2026-12-21, agents parallèles actifs).
- Aucune passe exécutée : ce document est le plan et le mapping, la preuve
  d'exécution viendra des contrôles §5 lors de la migration approuvée.
