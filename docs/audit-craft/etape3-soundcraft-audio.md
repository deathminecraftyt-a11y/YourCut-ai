# Étape 3 — Audit SoundCraft : mixage, effets, loudness, plugins

Audit en lecture seule via l'API GitHub (`gh api`), le 2026-12-21, sur
`storytold/soundcraft` (branche `main`, dernier push 2026-12-20, release
v0.21.0 du 2026-11-29, ~4 859 étoiles, Rust pur, licence **MIT OU Apache-2.0**,
statut déclaré **pre-alpha**). Aucun code tiers exécuté, aucun push.
Angle : skill `video-sound-design` (musique/SFX/ambiances synthétisés, EQ,
ducking voix ~10 dB, stems séparés, loudness mesuré −16/−17 LUFS avant voix,
crête ≤ −1 dBFS).

## 1. Ce que c'est

DAW clean-room copiant le workflow Pro Tools (cible déclarée : Pro Tools
Ultimate 2026.4.1), natif macOS/Windows/Linux/FreeBSD + WebAssembly.
README : édition multipiste, mixeur complet avec plugins, sends et automation,
MIDI, enregistrement, bounce, « every action scriptable from the command line
or by an AI agent ». Parité revendiquée : 94 % des menus, ~70 % des fonctions
en présence, ~40 % du chemin pour remplacer Pro Tools en travail réel.

Architecture en crates à couches forcées (`docs/architecture.md`,
`cargo xtask layers`), rien sous l'UI ne connaît egui :

| Couche | Crates | Rôle |
|---|---|---|
| L0 | `time`, `midi`, `video` | temps, MIDI, piste vidéo (décodeurs H.264/ProRes/MJPEG maison) |
| L1 | `dsp`, `clap-host`, `vst3-host`, `au-host` | effets/meters/loudness/FFT ; hôtes plugins (seuls crates avec `unsafe`, confiné FFI) |
| L2 | `model` | document session (serde, JSON `.scraft` + dossier `Audio Files/`) |
| L3 | `mix` | moteur de mixage, partagé temps réel et offline |
| L4 | `engine`, `playback` | commandes, undo snapshot, import/export/bounce ; périphériques audio |
| L5 | `automation` | serveur MCP, client du canal de contrôle |
| L6 | `ui-egui` | interface (remplaçable) |
| apps | `soundcraft`, `soundcraft-cli`, `soundcraft-web` | bureau, CLI/MCP headless, wasm |

Formats audio et pics de forme d'onde viennent de `craft-audio` (craft-libs),
partagé avec les autres Craft — point d'intégration commun à prévoir dans le fork.

## 2. Mixage

Chaîne de rendu d'un bloc (`crates/mix`, `MixEngine::render`) :
clips (gain, fades, effets de clip) → trim → inserts → sends pré-fader →
fader/mute (automation, VCA, trim automation) → sends post-fader → pan →
bus → aux → master faders. Strips indépendantes en parallèle, compensation
de latence plugin (PDC) sur tous les chemins, inserts du master inclus.
Le même moteur rend le bounce offline (streamé bloc par bloc) et la lecture
temps réel (snapshots de session envoyés par canal au thread audio).

Fonctions de mix vérifiées dans le README/docs :

- **10 inserts + 10 sends par piste**, bus, aux, master faders, VCA,
  dossiers de routing, solo-in-place avec solo implicite, meters avec peak hold.
- **Automation par breakpoints** : volume, pan, mute, sends et **tous les
  paramètres de plugins**, écrite en direct en modes Write/Touch/Latch
  (`docs/send-automation.md`, `docs/strip-mute-automation.md`).
- **Surround/immersif** : formats de bus de stéréo à 9.1.6 et Ambisonics,
  panner surround (divergence, hauteur), fenêtre Renderer 7.1.4 avec niveaux
  d'enceintes en direct. Pas de livraison Dolby Atmos/ADM (gap G-12).
- **Piste vidéo** avec vignettes, fenêtre vidéo suivant le playhead,
  timecode burn-in, offset de synchro — directement utile pour mixer à l'image.
- Commandes/undo : chaque action est un `CommandSpec` enregistré
  (`crates/engine/src/cmd/`), undo par snapshot `Arc<Session>`, gestes
  continus fusionnés en un pas d'undo. C'est le modèle à reprendre pour le
  journal YourCut côté audio.
- Bounce : mix **ou stems** vers WAV/AIFF/FLAC 16/24/32-bit float, dither et
  normalisation optionnels, rapport peak / true peak / LUFS intégré.
  Entrées WAV/BWF/RF64, AIFF/AIFC, FLAC, MP3, Ogg Vorbis, AAC, ALAC, CAF,
  audio des MP4/MOV. Export compressé MP3/AAC/Ogg **absent** (gap G-21) :
  pour YourCut, l'encodage final restera à FFmpeg.

Limites mixage : sources décodées entièrement en RAM (G-06, l'enregistrement
sur disque est fait), pas de sélection complète d'interface/buffer ni de
routing de canaux duplex basse latence (G-01, bloqueur alpha), ASIO en opt-in.

## 3. Effets intégrés

28 processeurs + 3 instruments maison (`crates/dsp/src/plugins/`,
`docs/plugin-parity.md` : largeur ~40 %, prêt ~35 % face au bundle Pro Tools) :

| Catégorie | Présents (ids) | Manques notables |
|---|---|---|
| EQ | `eq_1band`, `eq_7band`, `channel_strip`, `cleanq` (24 bandes, dynamique, mid/side, zéro latence) | modèles vintage, phase linéaire |
| Dynamique | `compressor`, `expander_gate`, `de_esser`, `maximizer` | multibande, **entrée sidechain absente partout** |
| Réverbération | `room_reverb`, `plate_reverb` | hall/chamber, convolution |
| Delay | `mod_delay` | tape, ping-pong, multi-tap |
| Modulation | `auto_pan`, `chorus`, `flanger`, `phaser`, `ring_mod`, `freq_shifter` | tremolo |
| Harmonique | `lofi`, `rectifier`, `saturator`, `subharmonic` | simu ampli/cabinet, tape |
| Pitch/temps | `pitch_shifter`, `time_shift`, AudioSuite `speed_ramp` | formants, correction de pitch |
| Utilitaire | `trim`, `gain`, `invert`, `dc_offset_removal`, `signal_generator`, `dither` | analyseurs |
| Instruments | `subtractive_synth`, `drum_synth`, `sampler` | piano, orgue, wavetable, contenu |

AudioSuite : menu 100 % présent, profondeur basique (pas de preview/handles
complets, plugins hébergés pas encore utilisables offline). Fidélité des
processeurs **non mesurée** face à Pro Tools (G-07/G-08) : à valider par nos
propres mesures (réponse en fréquence, courbes de gain reduction) avant de
promettre un son « pro ».

Pour le skill sound-design : l'EQ musique/effets, le limiteur final et les
stems ont leurs équivalents natifs (`eq_7band`/`cleanq`, `maximizer`,
bounce stems). En revanche **aucun ducking automatique** : recherche `ducking`
= 0 résultat, sidechain = seulement des gaps/docs. Le ducking voix ~10 dB
devra être construit par YourCut, soit en automation de volume générée depuis
la piste voix (faisable dès maintenant via les lanes d'automation et les
commandes), soit en ajoutant une vraie entrée sidechain au compresseur
(gap G-13, estimé 30–50 h côté SoundCraft avec ARA et sandbox plugins).

## 4. Loudness et meters

Point fort vérifié dans le code (`crates/dsp/src/meter.rs`) :

- `PeakMeter` : attaque instantanée, release linéaire en dB (20 dB/s),
  peak hold 2 s, latch de clip.
- `RmsMeter` : fenêtre exponentielle 300 ms.
- `LoudnessMeter` : **ITU-R BS.1770 / EBU R128 maison** — momentary,
  short-term, intégré gated (histogramme −70…+20 LUFS), **true peak
  suréchantillonné 4×**. Aucune allocation dans `process`.
- Bounce avec normalisation et rapport peak/true peak/LUFS intégré ;
  la normalisation LUFS existe aussi côté engine/automation
  (`crates/engine/src/io.rs`, `crates/automation/src/mcp.rs`).

C'est exactement la chaîne de mesure du skill (cible −16/−17 LUFS avant voix,
crête ≤ −1 dBFS) sans dépendre de `ffmpeg ebur128` : la page audio YourCut
peut afficher LUFS momentary/short-term/intégré et true peak en direct, et
viser des presets de livraison (YouTube/Shorts ≈ −14 LUFS, podcast −16,
broadcast EBU R128 −23) en normalisation de bounce. Reste à prouver la
précision du meter contre une référence (fichiers de test EBU) : non mesuré
par l'équipe, à faire dans notre QA.

## 5. Plugins tiers

Hébergement (`docs/plugin-parity.md` : largeur ~70 %, prêt ~45 %) :

- Formats : **CLAP, VST3, Audio Units (macOS)**. Pas d'AAX (SDK Avid + PACE,
  probablement jamais), pas de VST2/LV2/LADSPA (G-13/#30).
- Scan, menus par vendeur, paramètres, automation, latence/PDC, notes/MIDI
  vers instruments, état et presets sauvés dans la session : présents.
- Création/destruction hors thread audio, seul `process` y tourne.
- Éditeurs : CLAP flottants + embarqués Windows/Linux-X11, VST3
  macOS/Windows/Linux-X11 (XWayland), redimensionnables ; éditeurs AU et
  CLAP embarqué macOS manquants, VST3 tiers bloqués dans le build macOS
  signé (G-05, bloqueur alpha pour le mix).
- Sécurité : pas de sandbox hors processus (G-13) — un plugin tiers est du
  code natif dans le processus ; pour YourCut, allowlist + avertissement,
  et jamais d'installation de plugin par l'IA sans approbation.

## 6. Pilotage IA (CLI / MCP / contrôle)

- `soundcraft-cli` headless : `--demo`, `--cmd 'mix.volume={"track":"Kick","db":-6}'`,
  `--cmd 'mix.insert={"track":"Bass","plugin":"eq_7band"}'`, `--bounce mix.wav`
  (exemple README). Toute action du moteur est une commande adressable.
- `soundcraft-cli mcp` : serveur MCP stdio, deux modes — fenêtre ouverte
  (canal de contrôle loopback + token, opt-in dans Préférences › AI Agents,
  dossiers agent confinés lecture/écriture) ou headless confiné à des
  racines `--automation-read-root/--automation-write-root` (`docs/mcp.md`,
  `docs/control-protocol.md`). Modèle de confinement propre, aligné avec les
  règles Quantum (approbation, dossiers bornés, aucun chemin libre).
- Session `.scraft` JSON + `Audio Files/` : format lisible et diffable,
  candidat comme sous-document audio du projet JSON YourCut, ou à mapper
  depuis la timeline FilmCraft (pistes audio, clips, automation).

## 7. Apport pour la page audio de YourCut

Ce que SoundCraft apporte tel quel (code Apache/MIT repris dans le fork) :

1. **Mixeur complet type Fairlight** : strips, inserts/sends, bus, VCA,
   automation de tous paramètres, surround jusqu'à 9.1.6 — des années de
   travail déjà faites, en Rust comme FilmCraft/EffectCraft.
2. **Chaîne loudness pro** : meters BS.1770/EBU R128 + true peak 4×,
   normalisation et rapport de bounce, stems — la QA audio automatique de
   YourCut (LUFS, crête, silences) peut s'appuyer dessus.
3. **28 effets + 3 instruments** couvrant EQ/dynamique/réverb/delay/
   modulation/saturation, plus l'hébergement CLAP/VST3/AU pour le reste.
4. **Pilotage IA natif** : commandes adressables, CLI headless, MCP confiné,
   undo par snapshot — branchement direct sur les outils `yourcut.*`
   (mix, effets, automation, bounce, rapport loudness) du MCP Quantum.
5. **Piste vidéo de référence** déjà présente : mixer à l'image sans quitter
   la page audio.

Ce que YourCut doit ajouter par-dessus :

- **Ducking voix automatique** (absent) : génération d'automation depuis la
  détection d'activité voix, ou sidechain compresseur ; cible skill ~10 dB.
- **Presets de livraison vidéo** : Shorts/YouTube −14 LUFS / true peak −1,
  podcast −16, broadcast −23, avec rapport QA joint au journal.
- **Nettoyage voix** : de-esser présent, mais pas de débruitage/déréverbération
  IA (rajouts séparés : Demucs, modèles de restauration) ni transcription (G-18).
- **Export compressé** (MP3/AAC/Opus absent) : délégué à FFmpeg, moteur séparé.
- **Validation mesurée** : précision du loudness meter vs références EBU,
  réponse des EQ/compresseurs, stabilité pre-alpha (G-04 : ~25 bugs de
  correction ouverts, G-14 : Windows/Linux/Web peu exercés, pas de CI PR).
- **Style Quantum** : l'UI egui est remplaçable par couches ; les couleurs
  viennent d'une palette lue par les adaptateurs partagés craft-libs, donc
  bleu royal translucide et fond modifiable à brancher au niveau palette/UI,
  sans toucher au moteur `mix`/`dsp`.

## 8. Risques et verdict

- Pre-alpha assumé : bloqueurs G-01 (interface audio), G-02 (MIDI),
  G-03 (échange AAF/OMF incomplet), fidélité non mesurée, catalogue
  d'effets mince. Pour du montage vidéo (voix + musique + SFX + loudness),
  le périmètre utile est déjà là ; pour remplacer un DAW musique complet,
  non.
- Licence MIT OU Apache-2.0 : reprise et modification dans YourCut libres
  avec notices ; le code d'origine reste réutilisable par d'autres, la
  licence sans vente de Nlox protège le code et les ajouts YourCut.
- Dépendances à reprendre avec : `craft-audio`/`craft-ui`/`craft-time`
  (craft-libs), egui, cpal ; `unsafe` confiné aux hôtes plugins FFI.

**Verdict : SoundCraft est la bonne base de la page audio YourCut.**
Mixeur, effets, loudness BS.1770, stems, automation et MCP natif couvrent
l'essentiel du besoin vidéo ; les ajouts YourCut prioritaires sont le
ducking voix, les presets loudness de livraison, la QA mesurée et le style
Quantum sur la couche UI.
