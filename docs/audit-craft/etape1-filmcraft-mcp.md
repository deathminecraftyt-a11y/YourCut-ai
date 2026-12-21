# Étape 1 — Audit CLI / protocole de contrôle / MCP FilmCraft

Agent 3/3, skill `critic-loop` (passe adversariale sécurité + exactitude).
Lecture seule, aucun push, aucun secret manipulé ni affiché.

## Périmètre et preuves

- Code audité : clone shallow `storytold/filmcraft` commit `c4e987c`
  (`.cache/audit/filmcraft`), docs `docs/control-protocol.md` et
  `docs/agents.md`, code `crates/automation`, `apps/filmcraft-cli`.
- Binaire testé : release officielle **v0.21.1** Linux x86_64
  (`.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/filmcraft-cli`).
- Preuves exécutées le 2026-12-21 :
  - `filmcraft-cli --version` → `filmcraft-cli 0.21.1`
  - `filmcraft-cli commands --json` → **748 commandes** (275 activées sans
    projet), chacune `{id, label, menu, shortcut, params, enabled}`
  - handshake MCP stdio réel (`mcp --demo`) : `initialize` OK
    (protocole 2025-03-26), `tools/list` → **17 outils** avec annotations,
    `resources/list` → `filmcraft://document`, `filmcraft://commands`
- Non testé : fenêtre live + canal de contrôle TCP (pas d'affichage dans
  cet audit), build depuis les sources (pas de cargo sur la machine),
  EffectCraft/SoundCraft (autres agents).

## Les trois surfaces d'automatisation

### 1. CLI headless (`filmcraft-cli`)
Sous-commandes : `exec`, `run` (JSONL), `commands`, `describe`, `inspect`,
`import`, `export` (+ presets, file d'attente), `render`, `probe`,
`bench-decode`, `mcp`. Options `--project/--demo/--save/--save-as/
--bridge/--data-dir`. Sortie JSON, codes de sortie 0/1/2 propres.
Verrou OS sur le projet pour les runs `--save` concurrents (symlinks
suivis), média offline signalé avec exit 1 sauf `--allow-offline`.
C'est la surface la plus propre pour un moteur YourCut sans fenêtre.

### 2. Protocole de contrôle (fenêtre live)
`filmcraft --control 9886` : TCP **loopback uniquement**, 1 requête JSON
par ligne. Méthodes : `engine.execute`, `engine.commands`, `ui.inspect`,
`ui.elements`, `ui.set`, `ui.click/drag/key/type/scroll`, `ui.screenshot`,
`ui.timeline.hit/locate`, `perf.stats`, `app.quit`, docking, etc.
IDs d'éléments stables (`timeline.clip.<id>`, `tools.Razor`…).
`engine.execute` ne ouvre jamais de dialogue (#1540) : les paramètres
manquants donnent une erreur, pas une fenêtre bloquante. Point fort majeur
pour un agent.

### 3. MCP (`filmcraft-cli mcp`, stdio)
17 outils : `command_list`, `command_run`, `command_batch`, `doc_inspect`,
`project_inspect`, `sequence_inspect`, `media_import`, `render_frame`,
`render_preview`, et en mode bridge/live `ui_inspect`, `ui_elements`,
`ui_click`, `ui_drag`, `ui_key`, `ui_type`, `ui_screenshot`, `ui_control`.
Modes : live (fenêtre ouverte, lien agent), headless (`--headless/--demo/
--project`), bridge `--control` **déprécié**. Conventions saines :
arguments stricts (inconnu = erreur -32602 nommée), annotations MCP
(readOnly/destructive/idempotent/openWorld) sur les 17 outils, erreurs
`isError` sans tuer la session, export long avec progression et
annulation MCP, ressources `filmcraft://document|commands`.

## Commandes moteur : 748, par famille

graphics 83, timeline 58, file 57, clip 57, sequence 51, project 40,
edit 39, multicam 35, markers 33, script 29, trim 24, captions 23,
mixer 20, export 19, media 17, effects 16, shortcuts 16, playhead 14,
transcript 14, masks 12, mediaBrowser 10, essentialSound 9, lumetri 8,
presets 8, source 7, tts 7, audio 5, prefs 4, labels 4, clipMixer 4,
lut 4, history 3, colors 3, jobs 2, mediaCache 2, events 2, metadata 2,
perf/state/color/fonts/scopes/help/command 1.
Temps en ticks (254 016 000 000/s), `seconds/frame/timecode` acceptés.
Cibles explicites `clips/items` : une commande peut viser des IDs sans
toucher à la sélection de l'utilisateur. Undo/redo moteur (`edit.undo`,
`history.list/clear/deleteRedoable`).

## Authentification et sécurité — ce qui est bien fait

- Canal de contrôle fermé par défaut ; token obligatoire de **64 hex**
  (32 octets) via `FILMCRAFT_CONTROL_TOKEN` ou fichier token existant ;
  sans token valide, le listener ne démarre pas et aucun token n'est
  généré en silence.
- Première trame = `auth` obligatoire, sinon connexion fermée ; deadline
  d'auth, timeouts socket, lignes limitées à 1 Mio, 16 connexions max.
- Lien agent live : opt-in explicite dans les Réglages (off par défaut),
  token `agent-token` owner-only dans le dossier de données, handshake
  **challenge HMAC-SHA256** : le token ne traverse jamais le fil, le
  serveur prouve d'abord qu'il le détient.
- L'agent ne peut pas s'auto-activer : `prefs.set/reset` et `ui.set`
  refusent les clés `integrations`, le dialogue Réglages restaure les
  valeurs modifiées par l'entrée de contrôle.
- Pilotage sans voler le clavier de l'utilisateur ; `--control-input-only`
  pour la validation sans surveillance.
- AGENTS.md règle 18 : les points d'entrée agent **doivent** refuser de
  démarrer sans `--automation-read-root/--automation-write-root`.

## Failles et limites (passe critic-loop)

1. **Aucun confinement de dossiers, aujourd'hui.** La règle 18 n'est pas
   encore implémentée (#4289) : `mcp` headless et live lisent/écrivent
   **partout où le compte utilisateur peut**, `agent_folders` renvoie
   `"confined": false`, les flags `--automation-*-root` sont rejetés
   comme inconnus (vérifié dans `apps/filmcraft-cli/src/args.rs`).
   `media_import` prend des chemins absolus, `file.exportMedia`,
   `file.saveAs`, `ui.screenshot {path}`, `lut.import/export`,
   `shortcuts.import/export` écrivent où on leur dit. **C'est le risque
   n°1 à corriger dans YourCut** : racines lecture/écriture obligatoires,
   médias par ID, jamais de chemin libre venant de l'IA.
2. **`command_run` est une porte totale.** Les 748 commandes passent par
   un seul outil, y compris `file.closeProject`, `file.revert`,
   `file.discardRecovery`, `history.clear`, `prefs.set`, `app.quit`
   (via `ui_control`). L'annotation `destructiveHint: true` est globale,
   pas par commande : un client MCP ne peut pas distinguer
   `timeline.razor` de `history.clear`. Aucun scope lecture/écriture,
   aucune approbation, aucun journal d'audit côté FilmCraft.
3. **Pas de révision ni d'idempotence.** Aucun `expected_revision`, aucune
   clé d'idempotence sur `command_batch` : si l'humain modifie le projet
   entre l'inspect et le batch, l'agent écrase sans le savoir. Le
   verrou CLI ne couvre que les runs `--save`, pas MCP ni la fenêtre.
4. **Params des commandes = chaîne descriptive**, pas un JSON Schema
   (`"params": "{\"name\":str}"`). Un agent doit deviner les types ;
   `command_run.params` est transmis sans validation de schéma.
5. **Token en variable d'environnement** pour le canal `--control`
   (visible dans `/proc/<pid>/environ` pour le même utilisateur, hérité
   par les processus enfants) ; loopback ne sépare pas les comptes OS de
   la machine (la doc le dit honnêtement). Le lien agent live (fichier
   owner-only + HMAC) est le modèle à garder, pas le bridge déprécié.
6. **Outils `ui_*` = contournement possible** des garde-fous moteur :
   clics/clavier synthétiques peuvent atteindre des dialogues et réglages
   que `engine.execute` refuse. À réserver au mode live supervisé, jamais
   exposés tels quels dans le MCP Quantum.
7. **Alpha assumée** : API en mouvement (bridge déjà déprécié, protocole
   d'auth déjà remplacé une fois), `enabled` dépend de la sélection,
   export qui réussit avec média offline en placeholder si l'appelant ne
   vérifie pas `offlineMedia`. YourCut doit épingler une version et
   tester chaque montée.
8. Ce qui ferait échouer chez l'utilisateur réel : un agent qui exporte
   par-dessus un fichier existant ou importe hors du dossier prévu sans
   approbation ; un batch appliqué sur un projet modifié entre-temps ;
   un token `--control` réutilisé d'une session à l'autre. Les trois
   sont couverts par les correctifs ci-dessous, pas par FilmCraft seul.

## Correspondance vers les futurs outils `yourcut.*`

Principe : **ne jamais exposer `command_run` brut dans le MCP Quantum.**
YourCut interpose ses outils sémantiques, scopes
`quantum:yourcut:read|write`, `plan_preview` + approbation hash, révision
attendue, racines de dossiers, journal. Mapping de départ :

| Outil YourCut | Base FilmCraft | Scope |
|---|---|---|
| `yourcut.project_list/get` | `project_inspect`, `doc_inspect`, ressource document | read |
| `yourcut.timeline_get` | `sequence_inspect`, `sequence.inspect {from,to}` | read |
| `yourcut.asset_list/probe` | `project_inspect`, `media.status`, CLI `probe` | read |
| `yourcut.effect_catalog` | `command_list` filtré effects/graphics/lumetri | read |
| `yourcut.history_list` | `history.list` | read |
| `yourcut.preview_frame/contact_sheet` | `render_frame/render_preview` | read |
| `yourcut.qa_report` | `perf.stats` + ffprobe YourCut + `offlineMedia` | read |
| `yourcut.render_status` | `jobs.list`, `export.queue.list` | read |
| `yourcut.project_create` | `file.newProject` (params typés YourCut) | write |
| `yourcut.asset_import` | `media_import` restreint aux racines + IDs | write |
| `yourcut.timeline_apply_operations` | `command_batch` allowlisté (timeline/clip/trim/markers/captions), lot atomique + diff + révision | write |
| `yourcut.clip_split/trim/move` | `sequence.addEdit`, `trim.*`, `timeline.move` | write |
| `yourcut.transition_set/effect_add/keyframe_set` | `effects.*`, `graphics.*` | write |
| `yourcut.audio_mix_update` | `mixer.*`, `clipMixer.*`, `essentialSound.*` | write |
| `yourcut.captions_update` | `captions.*`, `transcript.*` | write |
| `yourcut.color_update` | `lumetri.*`, `lut.*`, `sequence.colorSettings` | write |
| `yourcut.render_create` | `file.exportMedia {wait}` + progression/annulation | write |
| `yourcut.export_interchange` | `file.exportOtio/Edl/Fcpxml/Aaf` | write |
| `yourcut.history_undo/redo` | `edit.undo/redo` bornés au journal YourCut | write |
| `yourcut.project_snapshot` | `file.saveCopy` vers racine d'écriture | write |
| — jamais exposés | `ui_click/drag/key/type/control`, `prefs.set`, `app.quit`, `history.clear`, `file.revert/discardRecovery` | — |

Allowlist de commandes par outil, paramètres re-typés en JSON Schema
côté YourCut, chemins résolus depuis des IDs d'assets, écritures
confinées aux racines du projet, chaque lot journalisé avec auteur,
plan approuvé et révision avant/après.

## Conclusion

La surface d'automatisation FilmCraft est la plus mûre des éditeurs
open source audités : 748 commandes moteur, CLI headless JSON propre,
MCP natif annoté, auth sérieuse sur le lien live. Elle est utilisable
comme base YourCut **à condition d'ajouter la couche que FilmCraft n'a
pas encore** : confinement de dossiers (leur règle 18 / #4289), scopes,
approbation, révision/idempotence, allowlist sémantique et journal.
Sans cette couche, exposer `command_run` au MCP Quantum reviendrait à
donner à l'IA les clés de tout le disque de l'utilisateur.
