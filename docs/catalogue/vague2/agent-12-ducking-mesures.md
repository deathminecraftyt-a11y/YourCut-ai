# Agent 12/15 vague 2 — ducking / normalisation / mesures (hors SoundCraft)

Date : 2026-12-23. Base lue : `docs/catalogue/agents-20261223/agent-04-audio-analyse-ducking.md`.
Arbre partagé : aucun commit/push, rien écrasé ; `soundcraft_tools.py` et
`yourcut/engines/music/analyze.py` (sécurité agent 5) **non touchés**.
`yourcut/mcp/registry_tools.py` était déjà modifié par d'autres agents
(diff total 693 lignes) : mes hunks sont limités aux specs
ducking/dialogue/normalize/music_analyze, aux helpers fenêtres, à
`_check_write` (bornes fenêtres), à l'exécution ducking/dialogue, à
`_run_normalize` et à l'enrichissement bandes de `_music_analyze`.

## Défauts traités

### 1. Mesures ducking « 1re seconde codée en dur » → durée réelle ✅

- Nouveau `yourcut/engines/ffmpeg/measure_windows.py` :
  RMS par tranche de 100 ms sur la durée réelle de l'asset voix
  (décodage mono 8 kHz borné `run_bounded`, manifeste imbriqué et
  symlink refusés avant ffmpeg, `-protocol_whitelist file`) ;
  fenêtre voix = segment vocal réel (seuil max(-55 dBFS, pic-35 dB),
  pauses < 1 s fusionnées, segment le plus énergique si plusieurs,
  plafond moteur 60 s avec warning si tronqué) ; fenêtre calme =
  plus longue plage hors voix ≥ 0,3 s (plafond 2 s, centrée) ou
  `None` + warning — jamais inventée. Silence → aucune fenêtre,
  warning explicite (plus de faux `(0, 1 s)`).
- `audio_ducking_create` : fenêtres détectées par défaut, ou
  explicites `voice_window_start_s/duration_s` +
  `quiet_window_start_s/duration_s` (paires obligatoires, bornées
  par la durée réelle voix **et** musique dans `_check_write`,
  donc refus avant demande d'approbation). `measurements` renvoie
  désormais `voice_window`, `quiet_window`, durées réelles
  voix/musique/sortie, RMS avant/après dans les deux fenêtres,
  `music_reduction_db` **et** `quiet_change_db` (preuve hors-voix,
  auparavant inaccessible côté MCP).
- Même correction pour `audio_dialogue_restore_create` : bruit
  mesuré dans la fenêtre calme détectée, voix dans le segment vocal
  (ou `noise_window_*`/`voice_window_*` explicites bornées),
  fenêtres + durées renvoyées.

### 2. Bandes kick/snare/hat exposées ✅ (sans toucher analyze.py)

- Nouveau `yourcut/engines/music/bands.py` : parts d'énergie
  intégrée des 6 bandes 20-80/80-160/160-500/500-2000/2000-6000/
  6000-10500 Hz mesurées sur l'onset (FFT 2048 @ 22 050 Hz),
  classification transparente kick (grave ≥ 0,45) / hat (haut
  ≥ 0,40, peu de grave, décroissance courte en appui) / snare
  (bruit présence+haut + corps 160-500 Hz) / accent, `conf` =
  marge du critère. Décodage borné même régime sécurité
  (manifeste refusé, whitelist file, caps).
- `music_analyze` MCP renvoie `band_power_top`
  (`[t,[6 parts],type,conf]`, aligné `accent_power_top`) +
  `band_legend` ; échec de décodage = liste vide + `warn`, jamais
  de type inventé. Schéma de sortie MCP complété
  (`beat_power`, `accent_power_top`, `band_power_top`, `grid`,
  `loud`, `warn`, `dur_s`, … — constat P2 agent-04).
- Non fait : CLI `yourcut music analyze` non enrichie (fichier
  `cli/main.py` en cours chez un autre agent) ; le module est
  réutilisable tel quel par la CLI.

### 3. Normalisation : porte QA de sortie ✅ (P2 agent-04)

`_run_normalize` ajoute des `warnings` explicites si
|LUFS sortie − cible| > 1 LU ou true peak > plafond + 0,3 dBTP,
et renvoie durées réelles source/sortie.

### 4. WAV détachés : honnêteté ✅, rattachement ❌ (reste P0)

Pas de rattachement timeline/asset dans cette vague (mutation du
document projet + approbation à concevoir, hors zone mesures).
En revanche ce n'est plus implicite : descriptions des 3 outils
disent « Artefact WAV détaché (exports/) : pas posé sur la
timeline ni enregistré comme asset » et `measurements` porte
`detached_artifact: true`, `attached_to_timeline: false`.
Reste à faire (plan agent-04 n°2) : option `attach` asset projet
+ pose/remplacement clip ou enveloppe `DuckingOperation`, même
approbation signée, révision incrémentée.

## Preuves exécutées (audio synthétique réel, ffmpeg)

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.engines.ffmpeg.tests.test_measure_windows \
  yourcut.engines.music.tests.test_bands_kick_snare_hat
→ Ran 8 tests in 0.259s — OK
  [real] fenêtres détectées : voice_window=(2.5, 2.1)
         quiet_window=(0.2, 2.0)  (voix synthétique 2,5-4,5 s / 6 s)
  [real] band_power_top : kick [1,0,0,0,0,0] conf 1.0 ;
         snare [0.009,0.004,0.371,0.106,0.259,0.25] conf 0.73 ;
         hat [0,0,0,0.009,0.217,0.773] conf 0.98 ;
         accent (880 Hz) conf 0.82

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_ducking_mesures_vague2
→ Ran 3 tests in 16.533s — OK
  [real] ducking MCP approuvé, voix 2,5-4,5 s dans 6 s :
         voice_window={start_s:2.5, duration_s:2.1, end_s:4.6}
         quiet_window={start_s:0.2, duration_s:2.0, end_s:2.2}
         music RMS fenêtre voix -22.50 -> -30.50 dB
         music_reduction_db = 8.00 dB (sous voix)
         quiet_change_db    = 0.00 dB (hors voix : vrai sidechain)
         final_lufs=-13.97, warnings=[]
         + fenêtre explicite hors durée refusée avant approbation
         + music_analyze expose band_power_top aligné

Régressions :
  test_ducking_loudness (moteur) + RegistryToolsWave2Test
  ducking/normalize/dialogue approuvés → Ran 6 tests — OK (43 s)
  yourcut.mcp.tests.test_registry → Ran 12 tests — OK
```

L'ancienne fenêtre (0, 1 s) sur ce même signal aurait mesuré le
silence avant la voix : réduction ≈ 0 dB + warning mensonger.
C'est exactement le cas couvert par
`test_ducking_fenetre_reelle_voix_a_2_5s`.

## Fichiers

- NOUVEAU `yourcut/engines/ffmpeg/measure_windows.py`
- NOUVEAU `yourcut/engines/music/bands.py`
- MODIFIÉ `yourcut/mcp/registry_tools.py` (hunks zone ci-dessus)
- NOUVEAUX tests : `yourcut/engines/ffmpeg/tests/test_measure_windows.py`,
  `yourcut/engines/music/tests/test_bands_kick_snare_hat.py`,
  `yourcut/mcp/tests/test_ducking_mesures_vague2.py`

## Non vérifié / limites

- Aucun fichier réel de Nlox (voix/musique Gojo) : preuves =
  synthétique ffmpeg uniquement ; qualité perceptuelle non jugée.
- Classification kick/snare/hat = heuristique spectrale sur mix
  synthétique séparé ; en mix dense simultané les profils se
  mélangent (`conf` le reflète, pas de vérité perceptuelle).
- Offsets voix/musique sur timeline (`voice_offset_s` etc.,
  agent-04) : non ajoutés — le mix démarre toujours à 0 des deux
  côtés ; lié au rattachement timeline (P0 restant).
- Suite audio complète non rejouée (lente, ~95 s/4 modules selon
  agent-04) : seuls moteur ducking + outils audio MCP + registre.
- Production MCP Quantum (relais/scopes) : hors zone, non testée.
