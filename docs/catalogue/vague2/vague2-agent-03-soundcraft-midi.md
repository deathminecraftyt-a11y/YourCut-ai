# Vague 2 — Agent 03 : SoundCraft MIDI / ducking / analyse

Date : 2026-12-23 · Base : HEAD `3564f4c` · Aucun push, aucun secret.
Skills lus : `root-cause-debugger`, `yourcut-edit-sync-nlox`.
Rapports lus : `docs/catalogue/agents-20261223/agent-03-soundcraft-midi-bounce.md`,
`agent-04-audio-analyse-ducking.md`.
Fichiers partagés **non touchés** : registry*, scopes, server, manifeste,
PROGRESS, `soundcraft_tools.py` (modifiés par d'autres agents de la vague,
pas par celui-ci — vérifié par `git status`).

## Cause racine (confirmée)

Le moteur SoundCraft expose déjà tout (524 commandes vérifiées via
`soundcraft-cli commands --json`, 32 plugins via `engine.plugins`) :
édition MIDI complète, 3 instruments built-in, sampler, et même
`automation.ducking`. Le manque était uniquement la couche de traduction
MCP (20 ops typées, 1 note = 1 op, aucune lecture de notes, sampler sans
chargement possible). Aucun code moteur à écrire.

## Livré (module disjoint)

- `yourcut/mcp/soundcraft_midi_ops.py` (887 l.) — validation stricte +
  traduction op typée → commandes moteur allowlistées, sans import de
  `soundcraft_tools` (pas de cycle quand l'intégrateur le branchera).
- `yourcut/mcp/tests/test_soundcraft_midi_ops.py` (333 l.) — 7 tests.

### 22 ops d'écriture (`MIDI_OPERATION_KINDS`)

| Op | Commande moteur |
|---|---|
| `midi_notes_create` (1–512 notes, 1 lot) | N × `midi.note_add` |
| `midi_step_pattern_create` (`steps:"x...x..."`, repeat, vélocités) | N × `midi.note_add` |
| `midi_note_edit` / `midi_notes_delete` / `midi_notes_move` / `midi_notes_velocity` | `midi.note_edit` / `note_delete` / `notes_move` / `notes_velocity` |
| `midi_quantize` (grid `1/16`… ou `grid_ticks`, strength/swing 0–100) | `event.quantize` |
| `midi_transpose` | `event.transpose` |
| `midi_velocity_change` (set/add/scale/min+max, exactement un) | `event.change_velocity` |
| `midi_duration_change` (set/add/scale/legato) | `event.change_duration` |
| `midi_remove_duplicates` | `event.remove_duplicate_notes` |
| `midi_split_notes` (pitch_from/to, select/split) | `event.select_split_notes` |
| `instrument_set` / `instrument_param_set` / `instrument_transfer` | `mix.instrument` / `instrument_param` / `instrument_transfer` |
| `sampler_load{asset_id,params}` / `sampler_clear` | `mix.sampler_load` / `sampler_clear` |
| `meter_set` / `key_change_create` | `event.meter` / `event.add_key_change` |
| `midi_import{asset_id}` / `midi_export` | `file.import_midi` / `file.export_midi` |
| `ducking_automation_create` | `automation.ducking` |

### 2 ops de lecture (`MIDI_READ_KINDS`)

`midi_notes_list` → `midi.notes` (relire/vérifier les notes écrites,
manque P0 agent-03), `time_ops_get` → `event.time_ops_window`.

### Validation (plus stricte que le moteur, qui clamp/ignore en silence)

- Clés inconnues refusées : un `path` glissé dans `sampler_load` est un
  refus typé, jamais ignoré. Booléens refusés comme nombres.
- Instruments built-in seulement (`subtractive_synth` 19 params,
  `drum_synth` 11, `sampler` 19 — plages relevées sur `engine.plugins`
  réel le 2026-12-23) ; `clap:`/`vst3:`/`au:` refusés. Plages sampler
  inversées (key/vel/loop) refusées.
- Chemins jamais fournis par l'appelant : import/sampler = `asset_id`
  résolu par l'appelant (`asset_paths`) ; export = `export_path` confiné
  fourni par l'intégrateur, sinon erreur typée `export_path_required`.
- Positions secondes envoyées en `{"seconds": x}` explicite (un flottant
  nu passe par `to_samples` côté moteur, ambigu).
- Bornes ducking exactes du moteur (`cmd/mix/ducking.rs`) : amount
  0–24 dB, attack 0–5000 ms, release/merge 0–10000 ms ; clés absentes
  omises (null serait refusé par le moteur).

### Ducking / analyse sans doublon

- `ducking_automation_create` branche le ducking **moteur** (automation
  volume piste musique sous les clips voix, idempotent, ancres hors
  span préservées) — distinct du ducking ffmpeg détaché
  `audio_ducking_create` et de `craft_adapter_operations.ducking_envelope`.
- `plan_ducking_windows(rms_db, hop_s, window_s)` : calcul pur corrigeant
  le P0 agent-04 (fenêtre voix codée en dur 0–1 s côté MCP). Détecte la
  fenêtre voix la plus énergique + fenêtre calme non chevauchante,
  warnings honnêtes (silence, pas de calme distinct < 3 dB). Aucun
  équivalent existant (vérifié par grep). Reste à brancher côté registry
  (fichier partagé) avec extraction RMS de l'asset voix.
- `analyse_midi_notes(notes)` : comptes mesurés sur notes relues (total,
  pitch/vélocité min-max-moyenne, densité/mesure, classes de hauteur,
  doublons, chevauchements même hauteur/canal, warnings). Aucun
  équivalent ; `music_analyze` reste l'analyse audio.

## Preuves (tests réels, ciblés, pas la suite lente 95 s)

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_soundcraft_midi_ops -v
→ Ran 7 tests in 0.429s — OK
```

Le test moteur réel (`soundcraft-cli` debug présent, skip honnête sinon)
exécute les commandes traduites telles quelles : session + 3 pistes +
clip, **512 notes en 1 op** relues = 512, quantize grille 240 →
tous starts ≡ 0 mod 240, transpose +12 / vélocité set 100 / durée set
240 / edit pitch 69 / delete → 511 notes vérifiées, instrument
synthé→drums + param + transfert copié, `sampler_load` asset WAV
généré + `sampler_clear`, meter 3/4 + key D minor, export `.mid`
confiné puis réimport, ducking moteur (voix importée piste 2 →
automation piste 1, ≥ 4 points, 1 range). Validation : refus stricts
(path injecté, plugin tiers, param hors plage, booléen, modes doubles,
grille/mesure/tonalité invalides, ducking mêmes pistes/bornes, export
sans destination, asset inconnu), step pattern 16 pas × repeat 4,
fenêtre ducking voix à 2,5 s détectée à 2,5 s (pas 0–1 s).

Premier échec rencontré et corrigé à la racine : `--in-place` exige
`--in` (helper de test, création de session) — pas un bug du module.

## Branchement restant (intégrateur, fichiers partagés)

1. `soundcraft_tools.py` : ajouter `MIDI_OPERATION_KINDS` à
   `OPERATION_KINDS`, déléguer `_expand`/`validate_operations` à
   `translate_midi_op`/`validate_midi_operations` (résolution
   `asset_paths` comme `clip_import` ; `export_path` = artefact bundle
   + publication comme le bounce). Attention : 1 op peut expandre en
   512 commandes — le lot reste ≤ 200 ops, mais borner/documenter la
   taille d'approbation.
2. Lecture : outil `audio_midi_notes_list` (scope read) via
   `translate_midi_read_op`, retour enrichi par `analyse_midi_notes`.
3. Registry/scopes/manifeste/guide/CLI : déclarer les nouvelles ops,
   ducking moteur vs ducking ffmpeg (ne pas confondre), et brancher
   `plan_ducking_windows` dans `audio_ducking_create` (fenêtres
   auto + `quiet_change_db` exposé, P0 agent-04).
4. Erreur : `MidiOpError` a la même forme que `SoundcraftError`
   (`code`, `message_fr`) — l'intégrateur peut les attraper ensemble.

## Non fait / non vérifié (honnête)

- Aucun branchement MCP/CLI (fichiers partagés interdits cette vague) :
  les ops ne sont **pas encore utilisables par Claude**, seulement
  traduites/validées/prouvées contre le moteur réel.
- Bounce stems (mesures par stem, preset ignoré en silence, P1 agent-03)
  : hors périmètre de cet agent, voir agent bounce vague 2.
- Classification kick/snare/hat et puissance par bande (P1 agent-04) :
  non touchées (`engines/music/analyze.py` partagé/modifié par un autre
  agent) — pas de doublon créé.
- CC/pitch-bend/program/sustain en écriture : le moteur les joue mais
  n'expose pas de commande d'édition typée simple vérifiée ici ; non
  inventées.
- Rendu audio des instruments (RMS/FFT, critères §3.1 agent-03) et
  comportement cloud/relais : non vérifiés par ce lot.
