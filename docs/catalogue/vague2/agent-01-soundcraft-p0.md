# Agent 01/15 vague 2 — SoundCraft P0 (session/pistes/clips)

Date : 2026-12-23. Base : `main` 3564f4c, MCP Quantum guide v1.24.0
(197 outils, 90 `yourcut.*`, 83 dispatch, matrice 33/1320 — contexte
fourni, non revérifié ici). Zone exclusive respectée :
`yourcut/mcp/soundcraft_tools.py` + `yourcut/mcp/tests/test_soundcraft_tools.py`
+ ce rapport. **Aucun commit/push, aucun registre/manifeste/journal
touché.** Les autres fichiers modifiés dans l'arbre appartiennent aux
agents parallèles de la vague 2.

## Verdict

Les 6 P0 prouvés par l'audit vague 1 (agent 01, recoupés agents
02/03) sont corrigés dans la couche typée Python, chacun prouvé par
exécution sur le vrai moteur `craft/soundcraft/target/debug/soundcraft-cli`
(524 commandes, 32 plugins). Suite ciblée : **10 tests OK** (3
existants + 7 nouveaux), suites voisines registre/scopes/serveur OK.

## Corrections (une par P0)

1. **Temps en secondes** — `clip_import.at_s`, `tempo_set.at_s`,
   `marker_create.at_s`, `bounce start_s/end_s` envoyés en
   `{"seconds": x}` (un nombre brut = samples côté moteur,
   `position_param`). Défauts tempo/marqueur : `{"seconds": 0}`
   explicite. Preuve test : import `at_s=2.5` → clip `start=120000`
   à 48 kHz ; marqueur `at_s=2` → `start=96000` ; tempo `at_s=2`
   128 bpm → tick 3840 ; bounce 2,5→3,5 s → WAV 48000 frames.
2. **Pan mono/stéréo** — le format réel est lu en pré-vol
   (`inspect` avant le lot). Mono : un seul `mix.pan index=0`
   (avant : erreur moteur, lot entier refusé). Stéréo : `pan` =
   balance à largeur préservée (`pan=-0.5 → [-1.0, 0.0]`,
   `pan=0 → [-1, +1]`, `pan=+1 → [+1, +1]`), jamais les deux canaux
   au même endroit. `pan_left`/`pan_right` explicites ajoutés au
   module (exclusifs de `pan`, `pan_right` refusé sur mono,
   surround refusé typé). ⚠️ Champs absents du schéma registre
   (`additionalProperties: false`) : à ajouter côté registre pour
   les exposer via MCP (voir Suites).
3. **`level_db=0` → −12 dB** — tous les `or <défaut>` supprimés
   (`level_db`, `slot`, `at_s`, `start_samples`, `length_ticks`,
   `velocity`, `channel`, `shape`, `params`, `name`, `instrument`,
   `pre_fader`…). Défauts seulement si absent (`is None`) :
   send sans `level_db` = −12 dB documenté, `level_db=0` reste
   `0.0` relu dans la session. Au passage : `bus_create.format`
   invalide refusé (avant : ignoré), `pre_fader: "false"` refusé
   (avant : `bool("false")=True`), `params` non-objet refusé.
4. **Undo/redo entre lots** — snapshots du `.scraft` (léger, médias
   référencés dans `audio/Audio Files/`) dans `audio/history/undo|redo/`,
   max 50 par pile. Chaque lot appliqué pousse le snapshot pré-lot ;
   lot en échec moteur → snapshot retiré, session et redo inchangés
   (testé). `undo`/`redo` = opération **seule dans son lot**
   (mélange refusé avant approbation), restauration par copie
   atomique après vérification que le snapshot est lisible par le
   moteur, pile vide → erreur typée `nothing_to_undo/redo` (avant :
   `engine_error` systématique). Nouveau lot → redo effacé ;
   `create_session` → historique effacé. `audio_session_get`
   expose `history: {undo_available, redo_available}`.
5. **Nom de session perdu** — le moteur renomme d'après le stem du
   fichier : le fichier est nommé d'après le nom demandé
   (sanitisé : `Mix/Test: 1` → fichier sûr) + pointeur
   `audio/session.pointer.json` gardant le nom exact, relu dans
   `name`. Repli legacy `audio/session.scraft` sans pointeur
   toujours lisible (testé) ; `replace` sous un autre nom retire
   l'ancien fichier (testé). `bit_depth` normalisé en entier
   (`Int24→24`, `Float32→32`). `busses` aussi exposés dans le
   résumé (id/name/format) pour vérifier le routing.
6. **Validation incomplète** — avant approbation
   (`validate_operations`) : `plugin_id` contre le catalogue réel
   du moteur (cache par binaire+mtime), paramètres plugin existants
   et bornés [min, max] du catalogue (tolérance float32, entier
   requis pour Choice/Toggle), `de_esser listen=1` interdit,
   instrument refusé en insert et effet refusé en instrument,
   `process_apply` fermé (`PROCESS_KINDS` à paramètres fermés et
   bornés — normalize `target_db` [-60,0], time_stretch `ratio`
   [0.25,4], etc. — ou plugin built-in du catalogue borné),
   champs inconnus refusés par opération, automation bornée par
   lane (volume/send [-144,12], pan [-1,1], mute 0/1 — le moteur
   ne borne pas `value`). En pré-vol d'`apply_operations` (état
   réel lu avant la 1re commande, simulation intra-lot bus/
   insert/send créés plus haut dans le lot) : `track_input`
   limité à `none` + bus existants (matériel/MIDI refusés, session
   inchangée), ids piste/clip existants (jamais devinés), bus de
   send existant, `insert_update/delete` et `send_update` sur slot
   occupé avec bornes du plugin réellement inséré, automation
   `plugin:<slot>:<param>` bornée par le catalogue, bornes
   samples au sample-rate réel (fade ≤ 60 s, etc. — fini le 48 kHz
   codé en dur en pré-vol). `validate_operations(ops, bundle=...)`
   fait aussi ces contrôles avant approbation si le registre le
   branche (une ligne, hors zone — voir Suites).
   Bonus même famille (agent 03) : bounce stems +
   `loudness_preset`/`normalize` refusé typé (avant :
   accepté-et-ignoré), preset+normalize refusés ensemble, bounce
   silencieux déclaré (`silent: true` si LUFS ≤ −100), validation
   mode/format/bit_depth/plage du bounce dans le module.

## Preuves (commandes lancées, sorties réelles)

- Sondes moteur directes (bundle jetable `/tmp/sc-probe-*`) :
  `{"seconds":2.5}` import → clip `start=120000`, marqueur
  `{"seconds":2}` → `start=96000`, tempo → tick 3840, bounce
  `start/end` en secondes → 48000 frames ; fichier `Mix Test.scraft`
  → inspect `name="Mix Test"` ; formats inspect `Mono` pan `[0.0]` /
  `Stereo` pan `[-1.0, 1.0]`, inserts `{slot, plugin, bypass}`,
  sends `level_db 0.0` conservé, `track.input` bus → `{"Bus": id}`,
  `none` → `"None"` ; session 32 bit → inspect `Float32`, bounce
  `bit_depth 32` accepté ; `.scraft` ≈ 2,5 Ko (snapshots viables).
- Smoke module direct : création `Mix Test` (name/bit_depth 24),
  import 2,5 s, pans mono `[-0.5]` / stéréo `[-1.0, 0.0]`, send
  0 dB, undo → clips `[]`, redo → clip restauré, refus typés
  `nope_plugin` / `nope_process` / `Microphone USB` /
  `high_shelf_gain=999` / automation volume 200, bounce plage
  48000 frames LUFS −14,77 `silent: false`, stems+preset refusé.
- `python3 -m unittest yourcut.mcp.tests.test_soundcraft_tools -v`
  → **10 tests OK, 4,7 s** (moteur réel + ffmpeg ; dont
  `test_positions_en_secondes`, `test_pan_mono_stereo_et_send_level_zero`,
  `test_undo_redo_entre_lots`, `test_nom_session_et_legacy`,
  `test_validation_catalogue_avant_approbation`,
  `test_validation_prevol_etat_session`,
  `test_bounce_stems_preset_refuse`, et le scénario pro existant
  session/édition/bounce −14 LUFS toujours vert).
- `python3 -m unittest yourcut.mcp.tests.test_registry yourcut.mcp.test_scopes`
  → **49 tests OK**. `python3 -m unittest yourcut.mcp.tests.test_server`
  → **28 tests OK** (27 s). `py_compile` OK.
- Diff zone : `soundcraft_tools.py` 605 → 1349 lignes,
  `test_soundcraft_tools.py` 153 → 395 lignes.

## Suites nécessaires hors zone (registre/manifeste, agent intégration)

1. Schéma `audio_session_update` : ajouter `pan_left`/`pan_right`
   (`_NUM(-1,1)`) aux propriétés d'opération, sinon inaccessibles
   via MCP (`additionalProperties: false`).
2. `_check_write` : passer le bundle à
   `validate_operations(params["operations"], bundle=bundle)` pour
   que bus/ids/plugin-inséré soient refusés **avant** approbation,
   pas seulement en pré-vol d'exécution (déjà avant toute commande).
3. Descriptions à mettre à jour puis manifeste régénéré : pan =
   balance stéréo / panner mono, undo/redo = lot seul par snapshot,
   `process_apply gain` param `db`, send défaut −12 dB si absent,
   `track_input` = `none`|bus existant.
4. Décider si `audio/history/` doit être exclu des exports/sauvegardes
   de bundle (snapshots légers mais présents dans le bundle).

## Non-vérifiés / limites honnêtes

- Appel réel depuis Claude via le MCP Quantum unique déployé, image
  cloud (binaire release), appareil de Nlox, Windows/macOS : non
  vérifiés (binaire debug local seulement).
- Concurrence : deux lots simultanés sur la même session non
  verrouillés (relais supposé sérialisé) ; historique = dernier
  écrivain gagne.
- Undo restaure le `.scraft`, pas les médias : un lot défait laisse
  des médias orphelins dans `audio/Audio Files/` (inoffensifs,
  jamais référencés) ; pas de snapshot avant `replace=true`
  (destructeur assumé, historique effacé).
- `insert_update`/automation plugin : bornes vérifiées en pré-vol
  d'exécution, et avant approbation seulement si le registre
  branche `bundle=` (point 2 ci-dessus). Idem `track_input` bus.
- `clip_import` sans `at_s` : position par défaut du moteur
  inchangée (non caractérisée au-delà du test existant).
- Sessions > 50 pistes / 500 clips, 96 kHz bout en bout, formats
  surround : non testés (surround refusé typé pour le pan).
- Le nom exact vit dans le pointeur ; les stems sont nommés par le
  moteur d'après le stem sanitisé du fichier (proche du nom, pas
  toujours identique si caractères spéciaux).
