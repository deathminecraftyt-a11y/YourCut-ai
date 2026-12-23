# Vague 2 — Agent 01 : SoundCraft session/pistes/clips (implémentation disjointe)

Date : 2026-12-23. Base : HEAD `3564f4c`. Skill :
`evidence-based-completion`. Zone respectée : aucun fichier partagé
touché (`registry*`, `scopes.py`, `server.py`, manifeste, PROGRESS,
`soundcraft_tools.py` intacts par cet agent ; les modifications
visibles dans `git status` sur ces fichiers viennent d'agents
parallèles). Aucun push, aucun secret/achat/publication.

## Livré

- `yourcut/mcp/soundcraft_session_ops.py` (nouveau, disjoint) :
  couche typée corrigée + édition clip/piste, branchable par
  l'intégrateur à la place des fonctions homonymes de
  `soundcraft_tools.py`.
- `yourcut/mcp/tests/test_soundcraft_session_ops.py` (nouveau) :
  6 tests (5 unitaires de traduction + 1 bout en bout moteur réel).
- Ce rapport.

## API moteur vérifiée (pas d'invention)

`soundcraft-cli commands --json` = 524 commandes ; paramètres lus
pour `track.*`, `clip.*`, `edit.*`, `mix.*`, `markers.*`, `event.*`,
`file.import_audio/bounce_*`, `session.inspect`, `audiosuite.process`,
et `position_param` (`crates/engine/src/cmd.rs:332` : nombre =
samples, `{"seconds": x}` = secondes). Sondes empiriques sur bundle
jetable `/tmp/sc-probe-365m_xd2` (hors dépôt) avant codage. Faits
prouvés par sonde, au-delà du rapport vague 1 :

- `edit.move_clips {clips, to|by ({"seconds"} accepté), track, copy}`
  déplace/copie ; une destination recouvrant un clip **écrase** le
  clip recouvert (prouvé) → garde anti-recouvrement dans le module.
- `edit.trim_clip {clip, start, end}` (positions), `edit.separate
  {tracks, at}` (hors clip : `separated: 0` silencieux → refus en
  amont), `clip.clear {clips}` supprime le clip timeline,
  `edit.mute_clips` **toggle** (→ mute idempotent par lecture d'état),
  `clip.rename`, `clip.loop {count}` (écrase aussi le clip suivant
  si recouvrement → même garde), `edit.fades_delete {tracks, start,
  end}`, `track.rename/delete/duplicate/move {track, to}` (index
  hors borne clampé par le moteur), `track.output {output:
  main|none|bus}` — un nom inconnu **crée un bus** (prouvé, comme
  `track.input`) → routage restreint aux bus existants.
- **Défaut supplémentaire prouvé** : `mix.send_level` attend `db`,
  pas `level_db` ; l'ancien `send_update` envoyait `level_db`,
  silencieusement ignoré (send inchangé à 0 dB après demande −20).
  Corrigé, + `pan`/`mute`/`pre_fader`.
- `session.inspect {detail: full}` expose paramètres d'inserts,
  automation, input/output, busses, sources ; `--inspect --compact`
  laisse `inserts[].params = null`.

## Défauts du rapport vague 1 corrigés dans le module

1. **Positions en secondes** : `{"seconds": x}` pour clip_import,
   tempo, marqueur, bounce, automation (`at_s`), MIDI
   (`start_s`/`length_s`), move/trim/split/duplicate/loop/fade
   (`length_s`). Alternatives `*_samples` conservées, exclusives.
2. **Pan** : format réel lu dans l'inspect ; mono = index 0 seul ;
   stéréo = balance largeur préservée (`pan=-0.5` → `[-1.0, 0.5]`,
   `pan=0` → `[-1, 1]`) ou `pan_left`/`pan_right` explicites.
3. **`or <défaut>` supprimés** : `level_db=0`, `slot=0`, `at_s=0`,
   `channel=0`, `velocity`, `length_ticks` honorés.
4. **Undo/redo retirés** des opérations (refus explicite motivé) ;
   snapshot `audio/history/session-<révision>.scraft` avant
   `replace`, `session_revision` (sha256) + contrôle
   `expected_session_revision` (conflit = refus typé).
5. **Nom de session** conservé en sidecar `audio/session.meta.json`,
   relu comme `display_name` (le moteur renomme d'après le stem du
   fichier, non contournable sans changer le chemin fixe) ;
   `bit_depth` normalisé en entier (`"Int24"` → 24).
6. **Validation catalogue** : plugin/processus/instrument et
   paramètres plugin (id + bornes min/max) contre `engine.plugins`
   réel ; `track_input`/`track_output`/send limités à
   `none`/`main`/bus existant ou créé plus tôt dans le lot.
   `validate_operations_v2(ops, ctx=load_validation_context(bundle))`
   pour l'approbation ; `apply_operations_v2` recharge toujours le
   contexte réel et valide **tout le lot avant** le processus CLI.

## Opérations ajoutées

Clips : `clip_move` (to_s/by_s/track_id/copy), `clip_trim`
(start_s/end_s), `clip_split` (clip_id ou track_id + at_s),
`clip_delete`, `clip_mute` (idempotent), `clip_duplicate`
(count 1–64, copies contiguës, to_s/track_id optionnels),
`clip_rename`, `clip_loop` (count/length_s), `fade_delete`.
Pistes : `track_rename`, `track_delete`, `track_duplicate`
(playlists/automation/inserts/sends), `track_move`
(to_index/folder_id), `track_output`, `send_delete`,
`insert_bypass`. Lecture : `inspect_session_v2(detail, track_id,
clip_id)` riche (clip end/gain/muted/fades/source/offset, piste
input/output/automation/inserts params en full, session
busses/groups/sources/meter/frame_rate, révision, display_name).

## Preuves (sorties réelles relancées)

```
$ python3 -m unittest yourcut.mcp.tests.test_soundcraft_session_ops -v
test_session_pistes_clips_bout_en_bout ... ok
test_bit_depth_normalise ... ok
test_pan_mono_et_stereo ... ok
test_positions_en_secondes ... ok
test_undo_redo_refuses ... ok
test_zero_honore ... ok
Ran 6 tests in 1.081s  OK
```

Puis non-régression avec la suite existante (état de l'arbre au
moment du run, un agent parallèle ayant entre-temps étendu
`test_soundcraft_tools` à 10 tests) :

```
$ python3 -m unittest yourcut.mcp.tests.test_soundcraft_session_ops \
    yourcut.mcp.tests.test_soundcraft_tools -v
Ran 16 tests in 3.686s  OK
```

Le test bout en bout (moteur réel + ffmpeg, WAV synthétique) asserte
notamment : import `at_s=2.5` → `start=120000`, marqueur/tempo à
2 s → 96000/tick>0, pan mono `[-0.5]` / stéréo `[-1.0, 0.5]`, send
`level_db=0` puis `send_update -6` réellement appliqué, mute
idempotent (2e lot `no_op`), move inter-piste, trim
`[60000,108000)`, split en 2×24000, duplicate count=2 contigu,
delete, loop, automation `at_s=1` → point 48000, clip MIDI
`start_s=1/length_s=2` → 48000/96000, rename/duplicate/move/delete
de piste, output vers bus puis main, insert params relus en full,
bounce `1.25→1.75 s` → `seconds=0.5`, snapshot avant replace, et
7 refus avant moteur (recouvrement, split hors clip, plugin
inconnu, paramètre hors bornes, process inconnu, input matériel,
output bus inexistant) avec révision de session inchangée.

## Non vérifié / limites honnêtes

- **Non branché** : aucun outil MCP/CLI n'appelle encore ce module ;
  rien n'est prouvé via le MCP Quantum déployé, Claude, l'appareil
  de Nlox, l'image cloud ni Windows/macOS.
- Pas de référence intra-lot aux IDs créés dans le même lot
  (piste/clip créés puis utilisés) ; seuls les bus créés dans le lot
  sont référençables par nom. Le `client_ref` du lot C vague 1
  reste à faire côté intégrateur (exécution commande par commande
  ou mode script CLI).
- `validate_operations_v2` sans `ctx` = forme seulement ;
  `clip_duplicate`/`fade_delete` exigent l'état de session (validés
  pleinement à l'exécution). L'intégrateur doit passer le `ctx`
  réel à l'approbation, sinon le défaut 6 réapparaît au niveau
  approbation (l'exécution, elle, refuse toujours).
- Le module importe des helpers privés de `soundcraft_tools`
  (`_run_cli`, `_parse_run_output`, `_num`, …) : si l'intégrateur
  fusionne dans `soundcraft_tools.py`, ces imports disparaissent ;
  si l'agent parallèle qui modifie ce fichier change leurs
  signatures, retester (état testé : arbre du 2026-12-23 ~02:40 CET,
  16/16 verts).
- Non couverts (hors périmètre ou zones voisines) : playlists/
  comping, freeze/commit, groupes/VCA, crossfade, clip gain points,
  quantize/elastic, import MIDI/AAF, templates, `session_health`,
  pagination des grosses sessions, surround, 96 kHz (bornes
  `*_samples` encore calées 48 kHz comme l'existant ; les champs
  `*_s` sont indépendants du sample rate).
- `clip_trim` qui étend au-delà de la source : le moteur clamp
  (prouvé en sonde) ; le module ne le prédit pas, la relecture
  `inspect` fait foi.

## Intégration requise (intégrateur, fichiers partagés)

1. `registry_tools.py` : brancher `audio_session_get` →
   `inspect_session_v2` (schéma `detail/track_id/clip_id`),
   `audio_session_create` → `create_session_v2`,
   `audio_session_update` → `validate_operations_v2(ops,
   ctx=load_validation_context(bundle))` à l'approbation puis
   `apply_operations_v2(..., expected_session_revision=...)`,
   `audio_bounce_create` → `bounce_v2`. Mettre à jour la description
   des opérations (nouvelles ops, unités `*_s`, pan, undo retiré).
2. Décider : garder le module séparé ou fusionner dans
   `soundcraft_tools.py` (attention au travail parallèle en cours
   sur ce fichier : +862 lignes non commitées au moment du rapport).
3. Régénérer le manifeste (`docs/mcp-quantum/generer_manifeste.py`
   + `--check`) si un schéma change ; budget audio inchangé
   (mêmes 6 outils).
4. Retester : `test_soundcraft_session_ops` + `test_soundcraft_tools`
   + `test_registry` + `test_server` + `test_scopes`, puis scénario
   « mix voix + musique » en un lot relu en `detail=full`, puis
   appel réel Claude via MCP Quantum déployé.
