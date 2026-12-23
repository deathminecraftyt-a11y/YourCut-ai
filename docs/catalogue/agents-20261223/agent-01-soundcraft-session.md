# Agent 01 — SoundCraft : session, pistes, clips (MCP/CLI)

Date : 2026-12-23. Mission lecture seule (aucun code modifié, aucun push) ;
seul ce rapport est écrit. Skill appliqué : `evidence-based-completion`
(preuves réelles, non-vérifié listé explicitement).

## Verdict

**Base réelle et prometteuse, mais pas encore « DAW pro via MCP ».**
Le travail d'autres agents branche déjà 6 outils
`yourcut.audio_*` sur le vrai moteur SoundCraft (session `.scraft`
confinée au bundle, 20 opérations typées, approbation signée pour les
écritures, bounce mesuré). Le test réel passe (3/3, voir Preuves).
En revanche, la zone session/pistes/clips a **6 défauts prouvés**
(dont un qui place les clips au mauvais endroit) et il manque
l'essentiel de l'édition clip (déplacer, trimmer, couper, supprimer,
dupliquer), la moitié de la gestion de pistes (renommer, supprimer,
dupliquer, réordonner, router la sortie), et une lecture de session
assez riche pour qu'une IA vérifie son travail. À corriger/compléter
avant de prétendre « édition pro musique/son par Claude ».

## Preuves (exécutées pendant cet audit)

- État git : au début de l'audit, `yourcut/mcp/soundcraft_tools.py` et
  son test étaient **non trackés**, `registry.py`,
  `registry_tools.py`, `scopes.py`, le manifeste et
  `Dockerfile.cloud` modifiés non commités. Pendant l'audit, un autre
  agent a commité ce travail (`c1a2479` « SoundCraft DAW totalement
  branche MCP », 15 fichiers) : le code audité est celui du commit
  (605 lignes `soundcraft_tools.py`, 153 lignes de test, défauts
  ci-dessous toujours présents dans l'arbre commité, vérifiés par
  grep après commit). Aucun de ces fichiers n'a été touché ici.
- Binaire réel présent : `craft/soundcraft/target/debug/soundcraft-cli`
  (74 681 120 octets, 2026-12-22) ; pas de build release local, pas de
  `/usr/local/bin/soundcraft-cli` sur cette machine.
  `soundcraft_tools.engine_info()` → `available: True`.
- `soundcraft-cli commands --json` exécuté : **524 commandes**.
  Répartition utile à cette zone : `session.` 12, `track.` 77,
  `clip.` 35, `edit.` 98, `mix.` 32, `file.` 19, `midi.` 9,
  `markers.` 6, `event.` 35, `automation.` 11, `audiosuite.` 1,
  `engine.` 6 (le reste : view 97, options 36, setup 20, transport 13…).
- Test réel relancé par cet audit :
  `python3 -m unittest yourcut.mcp.tests.test_soundcraft_tools -v`
  → **3 tests, OK, 1,709 s** (moteur réel + ffmpeg, asset synthétique).
- Sondes empiriques sur bundle jetable `/tmp/sc-audit-079qpwsx`
  (hors dépôt) : voir « Défauts prouvés » — chaque défaut ci-dessous a
  été reproduit, pas seulement lu dans le code.
- Manifeste MCP Quantum local : 83 outils exposés, dont les 6 audio ;
  budgets hors-cœur `audio: 6`. **Non vérifié** : déploiement live du
  MCP Quantum unique, appel réel depuis Claude, image cloud construite,
  appareil de Nlox, Windows/macOS.

## Ce qui existe

### Outils MCP (6, hors cœur, budget audio = 6)

| Outil | Scope | Implémentation |
|---|---|---|
| `yourcut.audio_session_get` | read | `registry_tools._audio_session_get` → `soundcraft_tools.inspect_session` |
| `yourcut.audio_plugin_list` | read | `plugin_catalog` → `engine.plugins` (32 plugins) |
| `yourcut.audio_command_list` | read | `command_catalog` → `commands --json` (524, lecture seule) |
| `yourcut.audio_session_create` | write renforcée | `create_session` → `session.new` + `--save <bundle>/audio/session.scraft` |
| `yourcut.audio_session_update` | write renforcée | `apply_operations` : lot ordonné 1–200 ops typées, une approbation |
| `yourcut.audio_bounce_create` | write renforcée | `bounce` → `file.bounce_mix` / `file.bounce_stems`, artefacts publiés dans `exports/` |

Branchement complet côté serveur local : schémas dans
`yourcut/mcp/registry_tools.py` (`_spec`, lignes ~1077–1240),
validation avant demande + re-contrôle avant exécution
(`_check_write`, ~1857), exécution (~2411), lecture (~3758) ;
registre `yourcut/mcp/registry.py` (~196–232, zone `hors_audio`) ;
scopes `yourcut/mcp/scopes.py` (~151–176, écritures en approbation
renforcée) ; manifeste régénéré ; `Dockerfile.cloud` compile
`soundcraft-cli` en release et pose `YOURCUT_SOUNDCRAFT_BIN`.
Aucune mention `audio_session`/`soundcraft` dans `yourcut/cli/`
(la parité CLI passe donc par l'appel générique d'outil, si elle
existe — zone agent 07).

Garde-fous déjà bons : aucune commande moteur libre (allowlist fermée),
chemins jamais fournis par l'appelant (import = `asset_id` du bundle
résolu par le serveur, types audio/video vérifiés), binaire choisi par
l'hôte seulement (env/repo/`/usr/local/bin`/PATH, symlink refusé),
`engine_unavailable` honnête si binaire absent (aucune approbation
demandée pour une action impossible), sortie bornée 8 Mio, timeout
300 s, chemins serveur expurgés des erreurs, lot appliqué en **un seul
processus CLI** : si une commande échoue, `run_cmds` retourne avant
`finish`/save (`craft/soundcraft/apps/soundcraft-cli/src/session.rs`),
donc le fichier de session n'est pas sauvé à moitié (atomicité du
fichier ; des médias copiés/convertis pendant le lot peuvent rester
orphelins dans le bundle).

### `audio_session_get` — lecture

`inspect_session` : si `<bundle>/audio/session.scraft` absent →
`{exists: false}` ; sinon `run --in … --inspect --compact`, résumé par
`_summarize` : `name, sample_rate, bit_depth, tempo, length_samples,
tracks[], markers[]`. Par piste : `id, name, kind, format, volume_db,
pan, mute, solo, clips[{id,name,start,length}], inserts, sends`.
C'est suffisant pour récupérer les IDs piste/clip (jamais à deviner),
insuffisant pour vérifier un mix (voir Manques).

### `audio_session_create`

Paramètres : `project_id, name` (défaut « Session YourCut »),
`sample_rate` ∈ {44100, 48000, 88200, 96000} (défaut 48000),
`bit_depth` ∈ {16, 24, 32} (défaut 24), `replace` (défaut false ;
`session_exists` sinon). Une seule session par projet, chemin fixe
`audio/session.scraft`.

### `audio_session_update` — 20 opérations typées → 23 commandes moteur

Pistes/session : `track_create` (`track.new`, kinds
audio/aux/master/midi/instrument/vca/folder, format mono/stereo,
instrument), `track_mix` (volume/pan/mute/solo →
`mix.volume/pan/mute/solo`), `track_input` (`track.input`),
`bus_create` (`mix.new_bus`), `tempo_set` (`event.tempo`),
`marker_create` (`markers.add`), `undo`/`redo` (`edit.undo/redo`).
Clips : `clip_import` (`file.import_audio`, asset du bundle, piste
existante, `at_s`), `clip_gain` (`clip.gain`), `fade_create`
(`edit.fades_create` in/out, 5 formes), `midi_clip_create`
(`midi.new_clip`), `midi_note_create` (`midi.note_add`),
`process_apply` (`audiosuite.process`).
Adjacent (zones agents 02/03) : `insert_create/update/delete`,
`send_create/update`, `automation_set`.

Le test réel prouve : catalogues 32 plugins / 524 commandes, création,
tempo, 3 pistes (audio/aux/instrument), import d'un WAV réel, mix
stéréo, EQ + compresseur + reverb, bus + input + send, automation
volume, marqueur, clip MIDI + note, gain clip, fades in/out, process
normalize, relecture `audio_session_get`, bounce mix preset
shorts-youtube mesuré ≈ −14 LUFS, refus typés (session absente,
opération inconnue).

## Défauts prouvés (P0, à corriger avant tout le reste)

1. **`at_s` / `start_s` / `end_s` sont interprétés en samples, pas en
   secondes.** `_translate` passe le nombre brut à des paramètres
   moteur `position` où un nombre = samples (secondes = objet
   `{"seconds": x}`, cf. `position_param` dans
   `crates/engine/src/cmd.rs:332`). Reproduit : `clip_import at_s=2.5`
   → clip à `start=3` samples ; `at_s=2` → `start=2` (et écrase le
   clip précédent en ne laissant qu'une queue d'1 sample) ;
   `marker_create at_s=2` → marqueur `start=2` ; `tempo_set at_s=2` →
   tick 0. Même bug dans `bounce(start_s/end_s)`. Le test existant ne
   l'attrape pas : import sans `at_s`, marqueur `at_s=1` non asserté,
   bounce sans plage. **Une IA qui place un clip « à 12,5 s » le met
   au début de la session et peut détruire ce qui s'y trouve.**
2. **`track_mix pan` casse sur piste mono et écrase la stéréo.**
   `_expand` envoie toujours `mix.pan index=0` puis `index=1`.
   Reproduit : piste mono → erreur moteur (« its only panner is
   index 0 »), lot entier refusé. Piste stéréo (défaut pan
   `[-1, +1]`, un panner par canal) avec `pan=-0.5` → `[-0.5, -0.5]` :
   les deux canaux partent à gauche, largeur stéréo détruite — ce
   n'est ni une balance ni un pan pro.
3. **`send_create level_db=0` devient −12 dB.** `_num(...) or -12.0`
   confond 0 et absent. Reproduit : send créé à `level_db=-12.0`.
   Même famille de `or` à auditer : `slot`, `at_s`, `velocity`,
   `channel`, `length_ticks`, `start_samples`.
4. **`undo`/`redo` inutilisables entre lots.** Chaque lot = nouveau
   processus CLI, pile undo du moteur en mémoire seulement
   (`crates/engine/src/lib.rs`, `undo: Vec::new()` à l'ouverture).
   Reproduit : lot `{undo}` après un lot de modification →
   `engine_error: edit.undo is not available: nothing to undo`.
   L'opération ne sert qu'à défaire une op du même lot ; présentée
   comme undo DAW, elle trompe l'IA.
5. **Le nom de session demandé est perdu.** `create_session(name=
   "AuditName")` → inspect `name="session"` : la sauvegarde moteur
   renomme la session d'après le stem du fichier, et le chemin est
   fixe (`session.scraft`). Reproduit aussi en CLI directe (sans
   `--save`, le nom est conservé). `bit_depth` ressort en chaîne
   `"Int24"` au lieu de `24`.
6. **Validation d'approbation incomplète.** `validate_operations`
   accepte `insert_create plugin_id="nope_plugin"`,
   `process_apply process="nope_process"` (la constante
   `PROCESS_KINDS` n'est pas appliquée : tout identifiant
   `[a-z][a-z0-9_]*` passe) et `track_input input="Microphone USB"`
   (nom de périphérique matériel libre, alors que le module annonce
   « record micro absent de l'allowlist » — pas d'armement
   d'enregistrement, mais le routage d'entrée matérielle est
   exposé). L'humain approuve donc un lot dont une partie échouera
   au moteur, ou un routage non prévu. Les paramètres plugin ne sont
   validés qu'en forme (clés/nombres), jamais contre le catalogue
   (id/min/max), et les valeurs non numériques (booléen, enum) sont
   impossibles.

Défaut de conception associé : **aucune référence intra-lot**. Les IDs
piste/clip créés par une op ne peuvent pas être utilisés par les ops
suivantes du même lot (pas de `client_ref`/`$ref`) : le test réel
enchaîne 3 lots approuvés pour créer pistes → importer/mixer →
gain/fades. Pour une IA, chaque lot = une approbation humaine ;
construire un mix de 20 pistes devient des dizaines d'approbations.

## Manques pour un DAW pro via MCP (zone session/pistes/clips)

### Session

- Lecture trop pauvre : `_summarize` jette l'essentiel de
  `inspect::session` (`crates/engine/src/inspect.rs`) — par clip :
  `end, start_time, gain_db, muted, fade_in/out, locked, source,
  offset, notes` ; par piste : `input, output, automation_mode,
  record_arm, instrument, playlist(s), hidden, inactive, comments`,
  automation (points), paramètres d'inserts (`params: null` car
  inspect `full=false`) ; session : `busses, groups, sources, meter,
  frame_rate, main_format, selection, undo/redo`. Une IA ne peut
  vérifier ni un gain de clip, ni un fade, ni un routing, ni les
  réglages plugin qu'elle vient de poser. Pas d'option `detail`,
  pas de `track_get`/`clip_get` ciblés, pas de pagination/filtre
  (grosse session = sortie énorme, plafond 8 Mio = échec sec).
- Pas de révision/hash de session : `expected_revision` protège le
  document projet, pas l'état `.scraft`. Entre approbation et
  exécution, un `replace` ou un autre lot peut changer les IDs visés.
- `replace=true` destructeur sans sauvegarde préalable ni snapshot ;
  pas de `session_list`, sessions multiples, renommage, copie,
  template (le moteur sait `session.new template=…`,
  `session.save_copy/save_template/revert/audio_health/templates` :
  12 commandes `session.`, 1 seule exposée), import de session
  data/AAF/MIDI (`file.import_session_data/import_aaf/import_midi`),
  export texte/AAF, santé audio (`session.audio_health` : médias
  manquants non signalés à l'IA — les warnings CLI partent en stderr,
  jetés par `_run_cli`).
- Création sans tempo/meter/frame-rate initiaux, sans timebase.

### Pistes (moteur : 77 `track.` + 32 `mix.`, exposés : create/mix/input/bus)

Manquent, par ordre d'utilité IA : `track_rename`, `track_delete`,
`track_duplicate`, `track_move` (réordonner/dossier), **`track_output`**
(router vers bus/main/none — aujourd'hui seul le send contourne ;
impossible de faire un vrai routing aux/master), création en lot
(`track.new count/rows` 1–128, formats surround, timebase),
`track_color/comments`, groupe/VCA (assigner des membres),
playlists (new/select/promote — comping impossible), freeze/commit/
bounce de piste, bypass inserts/sends, solo-safe/clear solo/mute,
phase invert, trim, automation mode, click track, split mono,
presets de piste, changement d'instrument et ses paramètres
(`mix.instrument/instrument_param/sampler_load`), pan surround,
`send_delete` + pan/mute de send, `insert_bypass/move`.
Unités incohérentes : `at_s` (secondes annoncées), automation
`at_samples`, MIDI `start_samples/start_ticks`, fade
`length_samples` — et bornes codées en dur à 48 kHz
(`48000*60`, `48000*86400`) même pour une session 96 kHz.

### Clips (moteur : 35 `clip.` + 98 `edit.`, exposés : import/gain/fade)

C'est le trou principal : **aucune édition de clip**. Manquent
`clip_move` (`edit.move_clips` : to/by/piste/copy), `clip_trim`
(`edit.trim_clip` start/end), `clip_split` (`edit.separate` à une
position), `clip_delete`/`clip_mute` (`edit.clear/mute_clips`,
`clip.clear`), `clip_duplicate/repeat/shift/nudge`, `clip_rename`,
loop/unloop, consolidate, heal, strip silence, insert silence,
crossfade entre clips adjacents + `fade_delete` + courbure,
enveloppe de gain (`clip.gain_point`), sync point, quantize,
elastic/warp/conform-to-tempo, clip effects, group/ungroup,
import MIDI/vidéo, import multi-assets et sur nouvelles pistes,
offset source / in-out à l'import, mapping de canaux. Sans
move/trim/split/delete, une IA ne peut ni monter une voix, ni aligner
sur les beats, ni corriger une erreur d'import (sauf tout recréer).
Aucune analyse à l'appui : waveform/peaks par clip, transients,
loudness par clip (existe ailleurs : `music_analyze`,
`audio_waveform`, `audio_meter_list`, mais pas reliés aux IDs de
session), preview/audition d'une plage ou d'une piste seule.

## Plan exact (fichiers et tests)

Ne pas toucher `craft/soundcraft/**` (Rust) sauf lot E : tout se fait
dans la couche typée Python. Chaque lot : régénérer le manifeste
(`python3 docs/mcp-quantum/generer_manifeste.py` puis `--check`) si
un schéma change, et mettre à jour la description de
`audio_session_update` dans `registry_tools.py` (source du manifeste).

### Lot A — P0 correctifs (bloquant, avant exposition Claude)

Fichiers : `yourcut/mcp/soundcraft_tools.py`,
`yourcut/mcp/tests/test_soundcraft_tools.py`,
`yourcut/mcp/registry_tools.py` (descriptions/unités).
1. Positions : envoyer `{"seconds": at_s}` pour `clip_import`,
   `tempo_set`, `marker_create` et `bounce start/end` ; ou basculer
   l'API en `at_samples` + `at_s` converti avec le sample_rate réel
   de la session (lu par inspect) — trancher et documenter l'unité
   de chaque champ dans le schéma.
2. Pan : `track_mix` avec `pan` (mono, ou balance stéréo à largeur
   préservée) + `pan_left`/`pan_right` explicites ; déterminer le
   format de la piste via inspect avant expansion, ou n'envoyer
   `index=1` que si le moteur l'accepte pour cette piste.
3. Remplacer tous les `or <défaut>` par des tests `is not None`.
4. Retirer `undo`/`redo` des opérations, ou implémenter un snapshot
   pré-lot dans le bundle (`audio/history/<n>.scraft`) + op
   `session_restore` ; ne pas laisser un undo qui échoue toujours.
5. Nom de session : fichier nommé d'après un slug du nom demandé
   (+ pointeur stable), ou retirer `name` de l'API et l'assumer ;
   normaliser `bit_depth` en entier dans `_summarize`.
6. Validation contre catalogue avant approbation : `plugin_id` et
   `process` ∈ catalogue réel (32 plugins + `PROCESS_KINDS`),
   paramètres plugin bornés par min/max du catalogue, `track_input`
   limité à `none` + noms de bus existants (refuser le matériel).
Tests à ajouter (moteur réel, même fichier) :
`test_positions_en_secondes` (import 2,5 s → start 120000 à 48 kHz ;
marqueur/tempo/bounce plage), `test_pan_mono_et_stereo`,
`test_send_level_zero`, `test_undo_entre_lots_ou_absent`,
`test_nom_session_conserve`, `test_refus_plugin_process_input_inconnus`
(au niveau `validate_write_params`, avant approbation).

### Lot B — lecture vérifiable

Fichiers : `soundcraft_tools.py` (`_summarize`, `inspect_session`),
`registry_tools.py` (schéma `audio_session_get` : `detail:
summary|full`, `track_id`/`clip_id` optionnels).
Exposer les champs inspect listés plus haut (clip end/gain/fades/
muted/source/offset/notes, piste input/output/instrument/playlists/
automation, session busses/groups/sources/meter), paramètres
d'inserts en `detail=full` (inspect moteur `full=true` via
`session.inspect` ou `--inspect` étendu), `session_revision`
(sha256 du fichier `.scraft`) retourné par get/create/update et
exigé en `expected_session_revision` sur update/bounce.
Tests : `test_get_detail_full`, `test_revision_conflit_refuse`.

### Lot C — édition clips + références intra-lot

Fichiers : `soundcraft_tools.py` (nouvelles ops dans
`OPERATION_KINDS`/`_translate`), `registry_tools.py` (schéma des ops :
nouveaux champs, `client_ref`/`track_ref`/`clip_ref`),
`registry.py`/`scopes.py` inchangés (mêmes 6 outils, budget tenu).
Ops : `clip_move{clip_id,to_s|by_s,track_id,copy}`,
`clip_trim{clip_id,start_s,end_s}`, `clip_split{track_id,at_s}` ou
`{clip_id,at_s}`, `clip_delete`, `clip_mute{muted}`,
`clip_duplicate{count}`, `clip_rename`, `fade_delete`,
`clip_loop{count|length_s}`. Références : `client_ref` sur
`track_create`/`clip_import`/`midi_clip_create`, résolues en IDs
réels en exécutant le lot commande par commande dans le même
processus (ou en deux passes CLI avec save intermédiaire — préférer
un mode script du CLI pour garder l'atomicité, à vérifier côté
`soundcraft-cli script`).
Tests : `test_clip_move_trim_split_delete`,
`test_refs_intra_lot_un_seul_lot` (créer piste + importer + gain +
fade en un lot), `test_split_puis_gain_sur_moities`.

### Lot D — pistes complètes

Ops : `track_rename`, `track_delete`, `track_duplicate`,
`track_move{to_index,folder_id}`, `track_output{output: main|none|bus}`,
`track_create` étendu (`count`, formats surround, timebase),
`send_delete`, `insert_bypass`, `track_freeze`/`track_bounce`
(artefact), playlists `track_playlist_create/select`.
Tests : `test_track_rename_delete_duplicate_move`,
`test_routing_output_vers_bus_puis_bounce`,
`test_playlist_select`.

### Lot E — session pro (optionnel, peut toucher Rust si besoin)

Templates (`template: blank|demo|<id>` confiné), `session_health`
(médias manquants dans le résultat, pas en stderr), snapshot avant
`replace`, import MIDI (`midi_import{asset_id,at_s}`), meter/key/
tempo-map (`meter_set`, `tempo_delete`, courbes), marqueurs
edit/delete. Packaging : prouver le binaire dans l'image cloud
(build `Dockerfile.cloud` + smoke `audio_command_list` = 524) et
dans les installeurs desktop, sinon `engine_unavailable` partout
sauf dépôt de dev.
Tests : `test_template_demo`, `test_replace_snapshot_restaurable`,
`test_import_midi`, smoke cloud.

### Vérification finale de chaque lot

`python3 -m unittest yourcut.mcp.tests.test_soundcraft_tools
yourcut.mcp.tests.test_registry yourcut.mcp.tests.test_server
yourcut.mcp.test_scopes` + `python3 docs/mcp-quantum/generer_manifeste.py
--check` ; puis un scénario bout en bout « mix voix + musique »
(2 pistes, import à 0 s et au drop, trim, fade, EQ/comp, send reverb,
automation, bounce −14 LUFS) en **un seul lot approuvé**, relu par
`audio_session_get detail=full`. Non prouvé tant que non fait :
appel réel depuis Claude via le MCP Quantum unique déployé, sur
l'appareil de Nlox, session > 50 pistes / > 500 clips (taille de
sortie), 96 kHz, formats surround.
