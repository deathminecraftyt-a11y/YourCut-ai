# Tâche 1/13 — MCP Craft FilmCraft/EffectCraft/SoundCraft en lecture seule

Date : 2026-12-21. Zone exclusive : MCP Craft (`crates/automation` des 3 apps).
Aucun commit/push. Diff inspecté avant édition ; les ~399 fichiers modifiés par
d'autres équipes sont préservés (éditions chirurgicales dans les fichiers déjà
modifiés de la zone, sans réécriture).

## Constat de départ (audit)

Un premier verrouillage existait déjà (autres équipes) : denylist `RAW_TOOLS`
absente de `tools/list` et rejetée à `tools/call`/`run()`, opt-in local
`YOURCUT_CRAFT_RAW_COMMANDS=1` (valeur exacte, lue à la construction).
**Faille restante** : les outils mutants *typés* restaient listés et appelables
sans approbation YourCut, et tout outil futur aurait été exposé par défaut
(denylist = fail-open) :

- FilmCraft : `media_import` (annotation `read_only_hint = false`).
- EffectCraft : `set_property`, `add_keyframe`, `add_effect`, `open_project`,
  `save_project`, `undo`, `redo`, `history` (argument `goto` mutant),
  `render_frame`/`screenshot` (écriture de fichier, `WRITES_FILES`).
- SoundCraft : `new_session`, `open_session`, `save_session`, `import_audio`,
  `bounce_mix`, `screenshot` (écriture via `path`, `Effect::Files`).

## Fait (allowlist lecture seule, fail-closed)

Conversion denylist → **allowlist `READ_ONLY_TOOLS`** dans les 3 apps, appliquée
à la fois côté liste et côté appel. Tout outil hors allowlist — `command_run`
brut, `command_batch`/`batch`/`execute*`, `run_script`, `control`/`script_ui`,
`ui_*` mutants (`ui_click/drag/key/type/set/control`, `menu_invoke`,
`click/drag/key`), mutants typés ci-dessus, et tout outil ajouté plus tard —
est absent de `tools/list` et rejeté à l'appel dans le profil livré.
`RAW_TOOLS` est conservé comme sous-ensemble nommé (compatibilité), mais le
gating se fait par l'allowlist. L'opt-in propriétaire local déjà prévu
(`YOURCUT_CRAFT_RAW_COMMANDS=1`, jamais posé par Quantum/relais/packaging,
aucun argument MCP ne rouvre) est conservé tel quel ; aucun nouvel opt-in créé.

- **FilmCraft** `craft/filmcraft/crates/automation/src/server.rs` (+ export
  `lib.rs`) : `READ_ONLY_TOOLS` = `command_list, doc_inspect, render_preview,
  project_inspect, sequence_inspect, render_frame, ui_inspect, ui_elements,
  ui_screenshot, agent_folders` (10). `router()` énumère les routes du
  `ToolRouter` (`list_all()`) et retire tout ce qui n'est pas dans l'allowlist
  (fail-closed pour les futurs outils) ; `call_tool()` rejette avant la branche
  long-export tout nom hors allowlist.
- **EffectCraft** `craft/effectcraft/crates/automation/src/tools.rs` :
  l'ancien `READ_ONLY` (annotations) devient `pub const READ_ONLY_TOOLS`
  (15 : `agent_folders, command_list, list_commands, describe_command,
  doc_inspect, render_preview, get_project, get_comp, get_layer, get_property,
  list_effects, list_fonts, get_state, ui_inspect, ui_elements`).
  `available(bridge, raw)` ne liste que l'allowlist ; `run()` (dispatch partagé
  MCP + CLI one-shot) rejette tout le reste. `server.rs` : hint d'erreur aligné
  sur l'allowlist. Le long-job render reste fermé hors opt-in (déjà le cas).
- **SoundCraft** `craft/soundcraft/crates/automation/src/mcp.rs` :
  `READ_ONLY_TOOLS` = `list_commands, inspect_session, parity, agent_folders,
  ui_inspect` (5). `list()` retient uniquement l'allowlist ; `call_tool()`
  rejette tout le reste.

## Tests verrouillant tools/list par app

Tests existants `raw_tools_absent_and_rejected_in_shipped_profile` durcis :
égalité **exacte** (triée) de `tools/list` avec l'allowlist par app (headless
EffectCraft : moins `ui_inspect`/`ui_elements` bridge-only), et rejet à
l'appel de **chaque** outil hors allowlist du catalogue (EffectCraft :
`tools/call` + `tools::run` ; SoundCraft : `call_tool` sur tout
`tool_definitions()` hors allowlist ; FilmCraft : `command_run` incl. chemin
long-export `file.exportMedia`, `command_batch`, `ui_control/click/drag/key/type`,
`media_import`), inspection typée toujours fonctionnelle.

## Preuves (commandes + résultats)

Environnement : `PATH=$HOME/.cargo/bin:$PATH`, `env -u YOURCUT_CRAFT_RAW_COMMANDS`.

- SoundCraft : `cargo test -p soundcraft-automation --lib raw_`
  → `2 passed; 0 failed` (`raw_opt_in_is_exactly_one`,
  `raw_tools_absent_and_rejected_in_shipped_profile`), 33 filtrés.
- FilmCraft : `cargo test -p filmcraft-automation --lib raw_`
  → `2 passed; 0 failed` (mêmes 2 tests), 42 filtrés, compilation 4m22
  sous charge parallèle.
- EffectCraft : `cargo test -p effectcraft-automation --lib raw_`
  → `2 passed; 0 failed` (mêmes 2 tests), 105 filtrés. Exécution retardée
  ~70 min par le verrou du répertoire de build détenu par un
  `cargo build -p effectcraft-cli --offline` d'une autre équipe
  (`Blocking waiting for file lock`, compilation finale 70m47 sous charge) ;
  résultat obtenu le 2026-12-21 au soir, checkpoint mis à jour.
- Format : `rustfmt --edition 2024 --check` sur les 7 fichiers touchés → 0 diff.

Fichiers touchés par cette tâche (dans des fichiers déjà modifiés par d'autres
équipes, diff vs HEAD donc plus large) :
`craft/filmcraft/crates/automation/src/{server.rs,server/tests.rs,lib.rs}`,
`craft/effectcraft/crates/automation/src/{tools.rs,server.rs,tests.rs}`,
`craft/soundcraft/crates/automation/src/mcp.rs`, ce checkpoint.

## Non vérifié

- Suites complètes des 3 crates automation non relancées (seuls les tests
  `raw_*` ciblés) ; binaires release/CLI non construits ni testés ici.
- Bridge/live (fenêtre ouverte) : l'allowlist s'applique au même code
  (`router`/`available`/`list` + `call`), mais aucun test live exécuté.
- `FilmcraftMcp::run(id, params)` public (dispatch moteur interne, utilisé par
  les outils typés eux-mêmes) n'est pas une surface MCP et n'a pas été gaté.
- Autosave EffectCraft : le checkpoint après appel (si configuré) peut écrire
  un fichier même pour un outil de lecture ; comportement préexistant, hors zone.

## Blocage / arbitrage coordinateur

Conflit d'intention sur l'opt-in : le script non suivi
`scripts/test-craft-raw-doors.sh` (autre équipe) exige que
`YOURCUT_CRAFT_RAW_COMMANDS=1` reste **sans effet** sur les binaires release,
alors que le code + `docs/securite-command-run.md` prévoient cet opt-in local
propriétaire, et la tâche 1 dit « opt-in propriétaire local seulement si déjà
prévu » (il l'est, conservé). À arbitrer : supprimer l'opt-in env (option A de
`docs/catalogue/decisions-nlox-v3.md` P0-2) ou amender le script. Tant que
l'opt-in vit, ce script échouera sur des binaires construits depuis ce code.

## Reste

1. Arbitrage opt-in ci-dessus, puis aligner code/script/docs.
2. Portes hors zone MCP (autres tâches) : CLI `exec`/`run`/`script` à id libre,
   canal de contrôle direct des apps, helper CLI hors PATH, tests négatifs sur
   binaires release.
3. Relancer les suites automation complètes avant intégration/push (par le
   coordinateur, aucun commit fait ici).
