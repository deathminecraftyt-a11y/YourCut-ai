# Agent 03/15 — SoundCraft MIDI / instruments + bounce / stems / QA audio

Date : 2026-12-23 · Lecture seule, aucun code modifié, aucun push.
Skill suivi : `root-cause-debugger` (reproduire/localiser la cause racine avant
toute correction ; ici : localiser où chaque manque naît — moteur, CLI ou
allowlist MCP — sans corriger).
Périmètre lu : `craft/soundcraft` entier (inventaire), en détail
`crates/{midi,dsp,engine,mix,playback}`, `apps/soundcraft-cli`, et côté MCP
YourCut `yourcut/mcp/soundcraft_tools.py` + specs `audio_*` de
`registry_tools.py` (**fichiers non commités au moment de l'audit : lus, non
touchés** ; état susceptible de changer par les autres agents de la vague).

## Verdict en une phrase

Le moteur SoundCraft est déjà un vrai DAW MIDI/instruments/bounce mesuré
(BS.1770, stems soloés, 3 instruments) ; **presque tous les manques sont dans
la couche de traduction MCP** (`OPERATION_KINDS`, 20 ops typées) qui n'expose
qu'une fraction des 524 commandes moteur — cause racine unique, pas un manque
DSP.

---

## 1. Existant prouvé par le code (moteur)

### 1.1 MIDI — modèle et édition
- `crates/midi` : notes/CC/SysEx en ticks, PPQ 960, import/export SMF
  (`read_smf`/`write_smf`, variante lenient), noms GM (notes, drums, programmes).
- `crates/midi/src/ops.rs` : quantize (grille, strength, swing, include/exclude,
  ends, random seedé déterministe), transpose (clamp 0–127), velocity
  (set/add/scale/limit/ramp/humanize), duration (set/add/scale/legato/
  remove-overlap), split par pitch.
- Commandes moteur (`crates/engine/src/cmd/{midi,event,event_more}.rs`) :
  `midi.notes` (lecture), `midi.new_clip`, `midi.note_add/edit/delete`,
  `midi.notes_move`, `midi.notes_velocity`, `event.quantize`, `event.transpose`,
  `event.change_velocity`, `event.change_duration`,
  `event.remove_duplicate_notes`, `event.select_split_notes`,
  `event.step_input`, `event.input_quantize`, `event.midi_rtp` (velocity/
  transpose/duration/delay temps réel), `event.midi_track_offsets`,
  tempo complet (`event.tempo`, remove/scale/constant/linear/parabolic/
  s-curve/stretch), `event.meter`, `event.add_key_change`,
  `file.import_midi`, `file.export_midi`, score MusicXML/SVG, audio→MIDI
  monophonique (`edit.copy_audio_as_midi`), beat detective.
- Rendu : `crates/mix/src/midi.rs` joue notes + CC + pitch-bend + channel/poly
  pressure + program ; `live_midi.rs` (1164 l.) et `playback/src/midi.rs`
  (1210 l.) pour l'entrée live/enregistrement. Sustain/bend/reset gérés côté
  instruments (file d'événements bornée 512, releases jamais perdues).

### 1.2 Instruments built-in (3 sur 32 plugins, `crates/dsp/src/plugins.rs`)
- **Subtractive Synth** (`synth.rs`, 595 l.) : 16 voix, 2 oscillateurs
  PolyBLEP (saw/square/sine/triangle), détune, filtre SVF TPT résonant,
  ADSR amp + filtre, glide, vélocité, bend ±2 demi-tons, 19 paramètres.
- **Drum Synth** (`drums.rs`, 405 l.) : kit synthétisé complet, map GM
  (kick 35/36, snare 38/40, clap, hats fermé/ouvert avec choke, toms,
  crash, ride), 24 voix, 11 paramètres (tune/decay par élément).
- **Sampler** (`sampler.rs`, 459 l. + 413 l. de tests) : 32 voix, **un seul
  sample** joué sur tout le clavier, interpolation cubique, root note,
  transpose/fine, key/velocity ranges, ADSR, start, loop forward/ping-pong,
  gate/one-shot, 19 paramètres. Chargement moteur :
  `mix.sampler_load {track, path, params}` / `mix.sampler_clear`
  (`cmd/sampler.rs`, tests : wav/flac/aiff, undo, save/reopen, média manquant
  = silence). Sample intégré à la session (source), max ~10 min 192 kHz stéréo.
- Affectation : `mix.instrument {track, plugin, params}` (built-in ou
  `clap:`/`vst3:`/`au:` hébergé), `mix.instrument_param`,
  `mix.instrument_transfer` (`cmd/instrument.rs`, tests de rendu RMS inclus).
  Défaut d'une piste instrument : `subtractive_synth`.

### 1.3 Bounce mix — mesuré, honnête
- `file.bounce_mix {path, format wav|aiff|flac, bit_depth 16|24|32f, start,
  end, source main|bus, normalize, loudness_preset, dither, fold_down stereo}`
  (`cmd/file.rs`, `io.rs` `Bounce`).
- Écriture par blocs (pas de limite mémoire), fichier `.part` renommé seulement
  une fois complet, échec = ancien fichier intact, limite 4 h, `bext`
  timecode WAV, speaker mask, fold-down ITU surround→stéréo.
- Mesure intégrée : `crates/dsp/src/meter.rs` `LoudnessMeter` ITU-R BS.1770 /
  EBU R128 — momentary 400 ms, short-term 3 s, integrated gated (−70 LUFS
  absolu, −10 LU relatif), **true peak 4× oversamplé**. Retour :
  `bytes, seconds, peak_db, lufs, true_peak_db` + preset :
  `target_lufs, tolerance_lu, true_peak_max_dbtp, applied_gain_db,
  limited_by_true_peak, loudness_verdict pass|warn|fail`.
- Presets livraison (`io.rs` `LoudnessPreset`) : `shorts-youtube` −14 LUFS ±1,
  `podcast` −16 ±1, `broadcast-ebu-r128` −23 ±0,5 ; plafond **−1 dBTP**,
  **un seul gain linéaire, aucun limiteur** : si le plafond empêche d'atteindre
  la cible, gain plafonné et verdict warn/fail déclaré (jamais de clipping
  silencieux). `normalize` seul = peak −0,1 dBFS. Les deux ensemble = refus.
- Tests moteur : `crates/engine/tests/it/bounce.rs` (presets à ±0,25 LU du
  cible, true peak ≤ −0,95 dBTP, re-mesure du fichier écrit, cas
  « quiet + hot peak » plafonné), `dsp/tests/it/offline_meters.rs` (valeurs
  LUFS/TP épinglées au bit), `automation/tests/it/agent_tasks.rs` (bounce 4 s
  loudness sane), UI bounce/dialog.

### 1.4 Stems
- `file.bounce_stems {dir, format, bit_depth, start, end, dither, fold_down}`
  → `io::bounce_stems_with` : un fichier par piste audio/instrument/midi
  **non mutée et active**, chacune soloée (sends/aux inclus), sends pré-fader
  des autres pistes effacés pour éviter les fuites par retour partagé,
  nommage `<session> - <piste>.<ext>`. Retour : **uniquement `{files: [...]}`**.
- Tests : format invalide refusé sans créer le dossier, wav explicite,
  surround fold-down (`cmd/surround.rs`), racines d'écriture automation.

### 1.5 QA audio déjà disponible côté YourCut (hors SoundCraft)
- `audio_meter_list` (lecture) : pic/RMS par canal, crest, DC offset, LUFS
  intégré / true peak / LRA via ffmpeg loudnorm, silence = null déclaré.
- `qa_file_check` : ffprobe + silence + LUFS/true peak sur fichier rendu.
- `audio_normalize_create`, `music_analyze`, `qa_sync` existent déjà.
  → La re-mesure indépendante d'un bounce est possible, mais **pas branchée
  automatiquement** sur les artefacts de `audio_bounce_create` (voir §2.4).

### 1.6 Surface MCP actuelle (non commitée, lue telle quelle)
- 6 outils `audio_*` : `audio_session_get`, `audio_plugin_list` (32 plugins +
  paramètres), `audio_command_list` (524 commandes, lecture seule),
  `audio_session_create`, `audio_session_update` (lot ≤ 200 ops typées,
  approbation signée), `audio_bounce_create` (mix|stems).
- Ops MIDI/instrument exposées : `track_create{instrument}`,
  `midi_clip_create`, `midi_note_create` (1 note/op), `insert_create/update`
  (plugins d'effet), `tempo_set`, `automation_set`.
- Bounce MCP : mode mix/stems, format, bit_depth, loudness_preset, normalize,
  start_s/end_s ; artefacts publiés au bundle avec `measurements` moteur.
- Tests : `yourcut/mcp/tests/test_soundcraft_tools.py` (3 tests, moteur réel
  debug présent localement, skip honnête si binaire absent) : catalogues
  32/524, session+édition+bounce preset −14 LUFS ±1, refus typés.
  **Non exécutés par cet audit** (lecture seule).

---

## 2. Manques, par cause racine

### 2.1 P0 — Le sampler est inutilisable via MCP (faux catalogue)
`audio_plugin_list` annonce « instruments synthé/batterie/sampler », mais
aucune op typée ne charge un sample : `mix.sampler_load` exige un `path`
libre, exclu par conception de l'allowlist, et aucun équivalent
`sampler_load{track_id, asset_id, params}` (résolution asset du bundle comme
`clip_import`) n'existe. Résultat : piste sampler = silence garanti.
Même famille : pas d'`instrument_set`/`instrument_param` typés — l'instrument
ne se choisit qu'à la création de piste (`track_create.instrument`, sans
params initiaux), impossible de passer synthé→drums, de régler cutoff/ADSR/
decay drums après coup (`insert_update` vise les inserts d'effet, pas
l'instrument), ni de transférer un instrument. Une IA ne peut donc ni
sound-designer ni corriger un choix d'instrument sans recréer la piste.

### 2.2 P0 — Édition MIDI en écriture quasi aveugle
- Aucune lecture des notes via MCP : `audio_session_get`/`_summarize` ne
  renvoient que id/name/start/length des clips (ni notes, ni instrument, ni
  params, ni tempo map/meter). `midi.notes` moteur n'est pas exposé.
  L'IA écrit des notes qu'elle ne peut ni relire ni vérifier.
- Aucune op d'édition : pas de `midi_note_edit/delete/move/velocity`, pas de
  quantize/transpose/change_velocity/change_duration/remove_duplicates
  (tous existent moteur), pas d'import/export MIDI (`.mid` asset), pas de
  CC/pitch-bend/program/sustain, pas de meter/key, tempo limité à un
  `tempo_set` ponctuel.
- Granularité : 1 note = 1 op, lot ≤ 200 → un pattern drums 16 pas × 8
  éléments × 4 mesures = 512 notes = 3 lots approuvés minimum, sans
  `midi_notes_create` en tableau ni step-sequencer (moteur : `midi.step_grid`
  annoncé « not available yet », `cmd/midi.rs`). Coût tokens/approbations
  disproportionné pour composer.

### 2.3 P1 — Bounce stems : mesures et options silencieusement absentes
- `file.bounce_stems` ne retourne que les chemins : **aucune mesure par stem**
  (LUFS/TP/peak), alors que `Bounce::run` les calcule et les jette.
- Côté MCP, `bounce()` mode stems **ignore silencieusement**
  `loudness_preset` et `normalize`** pourtant acceptés par le schéma
  `audio_bounce_create` : l'appelant croit livrer des stems à −14 LUFS,
  ils sortent au niveau session. Faux succès par omission (à corriger soit
  par refus typé, soit par application réelle — décision produit).
- Pas de sélection de pistes, pas de stem aux/bus/master, pistes mutées
  exclues sans le déclarer dans le retour, collisions de noms de pistes
  homonymes non traitées (même chemin écrasé ?), pas de `source: bus`,
  `dither` et `fold_down` non exposés MCP, pas de mp3/ogg (moteur :
  wav/aiff/flac seulement — à déclarer, pas forcément à ajouter).
- Queue de réverbération : la plage par défaut finit à `content_end` ; aucun
  paramètre `tail_s` pour laisser respirer reverb/delay/release au-delà du
  dernier clip (le flush de latence plugin existe, pas la queue musicale).

### 2.4 P1 — QA audio du bounce non bouclée
- Les `measurements` renvoyées sont celles du moteur pendant l'écriture,
  jamais re-mesurées sur le fichier publié (dither/quantification 16 bit,
  encodage flac/aiff non revérifiés). `audio_meter_list`/`qa_file_check`
  savent le faire mais exigent un asset du projet, pas l'artefact bounce.
- Pas de LRA, short-term max, momentary max, DC offset, % de silence,
  nombre d'échantillons clippés, ni corrélation/phase stéréo dans le retour
  bounce (le meter moteur a momentary/short-term/max, non remontés).
- Silence ou plage trop courte : LUFS gated peut valoir −144/min ; le verdict
  preset dit `fail`, mais sans preset rien ne signale « bounce silencieux »
  à l'appelant MCP (fichier > 0 octet suffit au test actuel).

### 2.5 P2 — Limites moteur réelles (à connaître, pas forcément à corriger)
- Sampler mono-sample (pas de multisample/zones par note-vélocité, pas de
  round-robin, pas de slice/chop, pas de time-stretch du sample) ; synthé
  sans LFO ni matrice de modulation ni unison ; drums sans niveaux/pans par
  élément (un seul `level` global) ni samples. Aucun preset d'usine
  synthé/drums/sampler (params bruts seulement) : l'IA doit tout régler
  numériquement, sans point de départ nommé (« bass », « pad », « kit 808 »).
- Pas d'arpégiateur ni générateur d'accords/patterns côté moteur.
- Instruments hébergés CLAP/VST3/AU : présents moteur, volontairement hors
  allowlist MCP (plugins tiers) — à déclarer comme limite, pas un bug.
- Entrée MIDI live / enregistrement : hors périmètre MCP (pas de micro/
  contrôleur dans le cloud) — limite assumée dans le code MCP.

---

## 3. Critères de preuve mesurables proposés

À appliquer à toute correction future ; aucun « terminé » sans ces sorties.

### 3.1 Instruments / MIDI (par instrument, session fixture 48 kHz)
1. **Synthé** : note 69 (440 Hz) vélocité 100, 1 s → bounce wav 32f ;
   fréquence dominante mesurée (FFT/autocorrélation) 440 ± 2 Hz, RMS > −40 dBFS,
   attaque < 50 ms au pic −3 dB, silence < −80 dBFS après release + 0,5 s.
2. **Drums** : notes GM 36/38/42/46/49 isolées → 5 stems ou 5 bounces,
   chacun RMS > −50 dBFS, centroïde spectral kick < snare < hat, choke :
   hat ouvert coupé par hat fermé (énergie post-choke < −40 dB vs sans choke).
3. **Sampler** : asset sine 440 Hz root 60 ; notes 60/72 → 440/880 ± 1 % ;
   sans sample chargé = refus typé ou avertissement explicite, jamais un
   bounce silencieux présenté comme succès.
4. **Édition** : créer 16 notes → relire via l'outil de lecture (count,
   pitch/start/length/velocity exacts) → quantize grille 240 ticks strength
   100 % → tous starts ≡ 0 mod 240 → transpose +12 → pitches +12 (clamp
   prouvé sur 120→127) → delete → count exact. Round-trip export `.mid` →
   import → notes identiques (multiset égal).
5. **Densité** : pattern 512 notes en **1 lot approuvé** (op tableau ou
   step-grid), durée d'application mesurée et rapportée.

### 3.2 Bounce mix (LUFS / true peak)
1. Preset `shorts-youtube` sur fixture musicale ≥ 10 s : LUFS intégré
   re-mesuré **sur le fichier** (ffmpeg loudnorm ou meter moteur) = −14 ± 0,5,
   true peak ≤ −1,0 dBTP (tolérance mesure +0,05), verdict `pass`,
   `applied_gain_db` cohérent : |LUFS_avant + gain − LUFS_après| ≤ 0,1.
2. Cas plafonné (quiet + transient chaud) : `limited_by_true_peak=true`,
   TP ≤ −0,95 dBTP, verdict warn/fail, aucun échantillon ≥ 0 dBFS en 16/24 bit.
3. Écart moteur vs re-mesure fichier : |ΔLUFS| ≤ 0,3 et |ΔTP| ≤ 0,3 dB,
   sinon échec QA déclaré. Silence : verdict explicite `silent`, pas un pass.
4. Formats : wav/aiff/flac × 16/24/32f décodables (ffprobe), durée =
   end−start ± 1 bloc (1024 frames), canaux/sample-rate conformes à la session.

### 3.3 Stems
1. Session 4 pistes (audio, synthé, drums, sampler) + send reverb : 4 stems
   + retour listant pistes incluses **et exclues avec raison** (mute/inactive).
2. Chaque stem : mesures propres (peak/LUFS/TP) ; somme des stems alignés
   vs bounce mix sans master FX : corrélation > 0,999 et écart RMS < −40 dB
   (ou écart expliqué par sends/master, chiffré).
3. Isolation : stem drums seul → énergie dans la bande du synthé < −50 dB
   relative ; pas de fuite pré-fader (test moteur existant étendu au MCP).
4. `loudness_preset` + stems : soit refus typé testé, soit chaque stem à la
   cible ± tolérance — jamais accepté-et-ignoré.
5. Noms homonymes : 2 pistes « Kick » → 2 fichiers distincts, aucun écrasement.

### 3.4 QA audio automatique post-bounce
Retour `audio_bounce_create` enrichi et asserté en test : LUFS intégré,
TP, peak, LRA, short-term max, DC offset (|DC| < 0,001), silence %,
clipped samples = 0 en entier, durée/canaux/rate, hash du fichier ;
statut pass/warn/fail selon preset, avec seuils écrits dans le test.

---

## 4. Ordre de correction suggéré (pour l'agent codeur, hors de cet audit)

1. Ops typées lecture/édition MIDI + `instrument_set/param` +
   `sampler_load{asset_id}` (débloque §2.1–2.2, moteur déjà prêt).
2. Refus typé ou application réelle de preset/normalize en mode stems +
   mesures par stem remontées (§2.3).
3. Re-mesure QA du fichier bounce publié + statut silence (§2.4).
4. Op notes en tableau / step pattern, presets d'instruments nommés (§2.5).

## Non vérifié par cet audit
- Aucun test exécuté (lecture seule) : les 3 tests MCP et les suites Rust
  citées sont lus, pas relancés ; binaire `soundcraft-cli` présent en
  `target/debug` seulement (pas de `release` local).
- Comportement réel sur appareil/cloud Quantum MCP, latence, et état des
  fichiers non commités après la vague des 15 agents.
- Collision de noms de stems homonymes : hypothèse lue dans le code
  (`bounce_stems_with` sans déduplication), non reproduite.
