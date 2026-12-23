# Agent 2/15 — SoundCraft mixer / automation / inserts (EQ, compresseur, de-esser, reverb, delay, limiter)

Date : 2026-12-23. Lecture seule, aucun code, aucun push.
Base : HEAD `2c08953` + sources `craft/soundcraft`. Les fichiers non commités d'autres
agents présents dans l'arbre (`yourcut/mcp/soundcraft_tools.py`, modifications
`registry*.py`/`scopes.py`/tests) n'ont été ni touchés ni évalués : tout ce qui suit
décrit l'état commité. Skill de référence : `video-sound-design` (cibles −16/−17 LUFS
avant voix, crête ≤ −1 dBFS, ducking voix ≈ −10 dB, stems séparés, mesurer faute
d'écouter).

## 1. Existant

### 1.1 Moteur SoundCraft (riche, déjà là)

- 524 commandes, 32 plugins DSP natifs (`crates/dsp/src/plugins/`, comptés : 32 `id`).
  Ma zone : `eq_7band` (23 params), `eq_1band`, `compressor` (« Compressor/Limiter »,
  11 params, toggle `limiter` ratio 1000, lookahead 0–10 ms, mix parallèle),
  `de_esser` (4 params), `room_reverb` / `plate_reverb` (8 params, FDN 8 lignes),
  `mod_delay` (6 params), `maximizer` (limiteur brickwall lookahead 1,5 ms,
  `threshold`/`ceiling`/`release`), plus `channel_strip`, `cleanq`, `expander_gate`,
  `gain`, `trim` hors zone stricte mais utiles.
- Mixer (`crates/engine/src/cmd/mix.rs`) : `mix.volume` (−144..+12 dB), `mix.pan`
  (−1..1, index stéréo), `mix.mute/solo/solo_safe/phase_invert/trim` (−144..+24),
  `mix.automation_mode` (off/read/touch/latch/touch-latch/write/trim),
  inserts 10 slots (0..9 ou a..j) : `mix.insert` (plugin + params, multi-pistes),
  `mix.insert_remove/bypass/param/params/move/transfer` (transfert avec état +
  automation), sends 10 slots : `mix.send` (bus, level −144..+12, pre/post),
  `mix.send_level` (db/pan/mute/pre), `mix.send_remove/transfer`, `mix.new_bus`.
- Automation : `automation.set_point` (param `volume|pan|mute|send_a_level|plugin:a:<id>`,
  donc **paramètres de plugin automatisables**), `write_range`, `clear`, `thin`,
  `write_to_current/all`, `copy_to_send`, conversions volume↔clip gain, et
  `automation.ducking` (amount/attack/release/merge_gap) qui écrit l'automation de
  volume sous les clips voix — exactement le ducking du skill, côté moteur.
- Lanes linéaires entre breakpoints, évaluées à l'échantillon (`crates/mix/src/automation.rs`,
  interpolation linéaire en dB pour le volume). Lecture d'état : `session.inspect`,
  `track.inspect`. CLI `soundcraft-cli run --cmd '<id>=<json>'` ; MCP natif SoundCraft
  en lecture seule par défaut (raw commands seulement sur opt-in local du propriétaire,
  `YOURCUT_CRAFT_RAW_COMMANDS=1`, jamais via Quantum).
- Validation moteur : `mix.insert_params` refuse les ids inconnus, **clamp** les valeurs
  aux bornes `ParamInfo` ; `mix.volume/pan/send_level` clampent aussi.

### 1.2 MCP YourCut commité (le trou)

- `yourcut.audio_mix_update` = **gain d'un clip seulement** (`clip_id`, `gain_db`
  −60..+12, op core `audio.set_gain`). Aucun strip, insert, send, automation SoundCraft.
- `yourcut/core/rules.toml` : allowlist fermée, « SoundCraft reste en refus par défaut
  tant que son catalogue n'est pas généré et relu » ; les seuls `mixer.*` allowlistés
  sont **FilmCraft** (`mixer.setStrip/setValue/addInsert/addSend`), pas SoundCraft.
- `craft_adapter_operations.SidechainOperation` : aperçu calculé mais non émissible
  (pas de source sidechain externe dans les schémas lus) — confirmé côté DSP : le
  compresseur n'a qu'un HPF de sidechain interne (`sc_hpf_on/freq`), aucune entrée key.
- Prototypes catalogue non branchés : `audio-eq-comp-sim.md`, `audio-automation-sim.md`
  (contrats bornés fail-closed, `processing_performed=False`) — bons points de départ,
  à aligner sur les bornes moteur ci-dessous (ils divergent : ratio ≤ 20, Q ≤ 18, etc.).

## 2. Manques (par priorité)

1. **P0 — Aucune exposition MCP** du mixer/inserts/sends/automation SoundCraft :
   ni lecture (`audio_plugin_list`, état strip), ni écriture typée. C'est le chantier.
2. **P0 — `automation.set_point`/`write_range` ne bornent pas `value`** (fini seulement,
   aucun clamp par type de lane) : une lane volume à +200 dB ou un param plugin hors
   plage passe. La couche MCP doit valider par lane (refus, pas clamp silencieux),
   ou le moteur doit clamper comme `insert_params`.
3. **P1 — Pas de sidechain externe** (compresseur piloté par la voix) : le ducking
   réel passe par `automation.ducking` (automation écrite) ; ne jamais vendre un
   « sidechain » qui n'est qu'un insert compresseur (déjà la règle du code actuel).
4. **P1 — Automation sans formes de courbe** : linéaire uniquement, pas de
   hold/step/smooth ni d'édition de point existant (déplacer/supprimer un point
   précis = `clear` de plage + réécriture). À documenter dans le schéma MCP.
5. **P1 — Pas de retour de mesure par insert** : `gain_reduction_db` existe dans le
   DSP mais n'est remonté par aucune commande ; l'IA ne peut pas prouver « le
   compresseur réduit de X dB » sans rendu + mesure externe (loudness/crête).
6. **P2 — `de_esser.listen=true`** rend le sidechain audible : dangereux en rendu
   final, à interdire côté MCP (ou warning bloquant dans l'aperçu).
7. **P2 — Presets** : `mix.insert_params` accepte `preset?` mais aucun catalogue de
   presets n'est exposé en lecture ; l'IA doit envoyer des params explicites.

## 3. Paramètres bornés proposés (contrat MCP)

Principe : bornes = bornes moteur `ParamInfo`, resserrées quand le moteur est
dangereux pour une IA ; **refus fail-closed hors bornes** (jamais de clamp silencieux
côté MCP, le clamp moteur reste un filet) ; NaN/infini/booléen/champ inconnu refusés ;
aperçu + approbation plan avant écriture, comme les autres outils `yourcut.*`.

Outils proposés : `audio_strip_get` (lecture), `audio_strip_update`,
`audio_insert_create/update/delete` (+ `bypass` dans update), `audio_send_create/update/delete`,
`audio_automation_set` (points en lot), `audio_automation_clear`, `audio_plugin_list`
(lecture : ids + params + bornes, généré depuis le DSP, pas recopié à la main).

### Strip / send / automation

| Paramètre | Bornes MCP | Moteur |
|---|---|---|
| `volume_db` | −60..+12 | −144..+12 |
| `trim_db` | −24..+24 | −144..+24 |
| `pan` | −1..1 | idem |
| `slot` insert/send | entier 0..9 | 0..9 / a..j |
| `send.level_db` | −60..+6, `pre_fader` bool | −144..+12 |
| automation `volume` | −60..+12 dB/point | non borné → valider |
| automation `pan` / `send_pan` | −1..1 | non borné → valider |
| automation `plugin:<slot>:<param>` | bornes du param plugin | non borné → valider |
| points par appel | 1..512, temps ms croissants, ≤ durée session | — |
| `automation.ducking` | amount 0..24 dB, attack 1..1000 ms, release 10..5000 ms, merge_gap 0..5000 ms | défauts 10/100/400/250 |

### Inserts (défaut moteur entre parenthèses)

- **EQ `eq_7band`** : gains bandes −18..+18 dB (moteur ±24 ; cumul positif averti
  dans l'aperçu), freqs aux bornes moteur (HPF 10..2000, LF 20..1000, LMF 20..2000,
  MF 100..8000, HMF 500..20000, HF 1000..20000, LPF 1000..20000 Hz), Q 0.3..10
  (shelves 0.3..2), slopes choix 6/12/18/24, `input/output_gain` −12..+12.
  Recette voix du skill : HPF 80 Hz on, graves réduits, air +.
- **Compresseur `compressor`** : threshold −48..0 dB (−20), ratio 1..20 (4 ;
  > 20 = passer en limiter), attack 0.1..300 ms (10), release 10..1000 ms (100),
  knee 0..24 (6), makeup 0..24 dB (moteur 40), `sc_hpf` 20..500 Hz, mix 0..100 %
  (100), lookahead 0..10 ms. Toggle `limiter` : exposer via l'outil limiter, pas ici.
- **Limiter** : deux routes moteur — `maximizer` (recommandé master : threshold
  −24..0, **ceiling −12..−0.3 dB** (défaut −0.3, aligné crête ≤ −1 du skill :
  proposer −1.0 par défaut MCP), release 1..1000 ms) ou `compressor`+`limiter=true`
  (threshold = ceiling, ratio forcé 1000). Un seul nom MCP : `limiter` → maximizer.
- **De-esser `de_esser`** : freq 3000..12000 Hz (moteur 2000..16000, défaut 6000),
  range 0..20 dB (moteur 40, défaut 10), threshold −48..0 (−30), `listen` **interdit**.
- **Reverb `room_reverb`/`plate_reverb`** : mix 0..100 % mais avertissement si
  > 50 en insert (préférer send + mix 100), pre_delay 0..250 ms, decay 0.1..10 s
  (moteur 20), size/diffusion/width 0..100 %, damping 1000..20000 Hz,
  low_cut 20..1000 Hz (recette : ≥ 150 Hz pour ne pas salir les graves).
- **Delay `mod_delay`** : time 1..2000 ms (+ champ `sync` optionnel calculé côté
  MCP depuis BPM : croche pointée etc., jamais dans le moteur), feedback −90..+90 %
  (moteur ±99 : risque d'emballement), mix 0..100 % (même règle send qu'reverb),
  mod_rate 0.01..10 Hz, mod_depth 0..100 %, lpf 500..20000 Hz.

## 4. Tests de preuve (à exiger avant « fait »)

1. **Validation** : chaque borne ci-dessus testée aux limites et hors limites
   (refus typé, rien d'écrit), NaN/bool/champ inconnu refusés, slot 10 refusé,
   `listen=true` refusé, automation volume +200 dB refusée (le trou P0 n°2).
2. **Aller-retour moteur** : session temporaire → insert EQ+comp+de-esser sur piste
   voix, send reverb sur bus, automation volume 3 points → relecture
   `track.inspect`/`session.inspect` égale à l'écrit ; undo restaure ; bypass = null
   test (rendu identique à sans insert, à l'échantillon).
3. **Preuves audio mesurées** (skill : mesurer, pas écouter) : sweep → réponse EQ
   conforme ±1 dB aux freqs cibles ; sinus −6 dBFS, threshold −20, ratio 4 →
   réduction ≈ 10,5 dB mesurée en sortie ; sibilance synthétique 7 kHz → bande
   5–9 kHz réduite, bande 300 Hz inchangée ; maximizer ceiling −1 → crête rendue
   ≤ −1 dBFS sur signal à +6 dBFS d'entrée ; reverb decay 1,2 s → queue −60 dB
   ≈ 1,2 s ±20 % ; delay 250 ms feedback 30 % → échos à 250/500/750 ms décroissants.
4. **Automation** : points volume 0 dB → −10 dB → 0 dB rendus : gain mesuré aux
   temps des points et à mi-pente (linéaire en dB) ; ducking sous clips voix :
   musique à −10 dB ±1 pendant la voix, retour après release.
5. **Garde-fous MCP** : écriture sans approbation refusée, scope read ne peut pas
   écrire, aucun chemin/id de commande libre accepté, aperçu = hash du plan exécuté.
6. **Non-régression** : suites existantes `crates/engine/src/cmd/mix/tests.rs`
   (80 tests) et `crates/mix/src/tests.rs` (105 tests) au vert — non relancées ici
   (lecture seule), à lancer par l'agent codeur.

Non vérifié : comportement réel des plugins à l'écoute, latence rapportée des
inserts lookahead dans le rendu offline, presets `insert_params`, état des fichiers
non commités des autres agents.
