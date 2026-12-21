# Étape 1 — Audit architecture FilmCraft (agent 1/3)

Audit lecture seule, 2026-12-21. Source : clone local
`~/workspace/YourCut-ai/.cache/audit/filmcraft`, commit `c4e987c`
(« Decode uncompressed QuickTime ARGB… »), version workspace 0.21.1
(`Cargo.toml`). Aucun script tiers exécuté, aucun push.
Preuve antérieure du parent : binaire release v0.21.1 exécuté, CLI
headless 748 commandes, rendu démo 960×540 — non re-vérifié ici.

## Chiffres mesurés

- 64 Mo, 1 058 fichiers Rust, **438 421 lignes Rust** (crates + apps).
- Plus grosses crates : `ui-egui` 115 779 lignes, `engine` 103 562,
  `platform` 33 762, `render` 30 695, `codecs` 22 861, `audio-dsp`
  15 738, `export` 15 244, `interchange` 14 985, `project` 14 432.
- 406 fichiers de tests, ~5 791 attributs `#[test]` (comptage grep,
  indicatif).
- Licence workspace : `MIT OR Apache-2.0` (`Cargo.toml`), fichiers
  `LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`, `ATTRIBUTION.md`.
  Attention : marques ArtCraft sous `LicenseRef-ArtCraft-Trademark`
  (`docs/brand/`, `AGENTS.md`) — logos à remplacer, pas réutilisables.

## Structure

Workspace Cargo edition 2024, Rust 1.95 requis, membres `crates/*`,
`apps/*`, `xtask`. Couches strictes L0→L6 vérifiées par
`cargo xtask layers` (`docs/architecture.md` §1, `xtask/src/main.rs`) :
rien sous L5 ne dépend d'egui/winit/cpal ; `unsafe` interdit sauf
`crates/platform` (FFI OS).

- **Apps (L6)** : `apps/filmcraft` (desktop eframe/wgpu, audio cpal,
  serveur de contrôle TCP), `apps/filmcraft-cli` (headless : exec, run,
  inspect, import, export, render, probe, mcp), `apps/filmcraft-web`
  (wasm32, WebGPU/WebGL2, API `window.filmcraft`).
- **L5** : `ui-egui` (docking, panneaux, timeline, moniteurs),
  `automation` (serveur MCP rmcp stdio, headless ou pont vers l'app),
  `platform` (décodage/encodage matériel VideoToolbox, Media
  Foundation/DXVA, VA-API, NVDEC, NVENC).
- **L4** : `engine` — `Session`, registre de commandes, undo par
  snapshots `Arc<Project>` (200 entrées), pool média, jobs, journal.
  Toute action passe par `Session::execute(id, params)`
  (`crates/engine/src/commands.rs`) ; commandes UI dans
  `crates/ui-egui/src/menus.rs`.
- **L3** : `render` (compositeur CPU de référence, effets, transitions,
  mixage audio), `gpu` (compositeur wgpu/WGSL testé contre le CPU),
  `export` (pipeline rendu→encodage→mux, progression/annulation),
  `scopes`, `golden` (tests).
- **L2** : `edit` (algèbre de montage pure), `codecs` (hub conteneurs/
  codecs), `interchange` (EDL, FCP7 XML, FCPXML, OTIO, AAF, OMF,
  import .prproj), `captions`, `tts`/`tts-text` (Kokoro-82M optionnel),
  `format`.
- **L1** : `project` (modèle documentaire serde, effets définis en
  données, keyframes), `media` (trait `MediaSource`, cache d'images),
  `frame`, `audio-dsp` (loudness BS.1770, effets, remix), `text`
  (polices, shaping harfrust).
- **L0** : `time` (ticks entiers, 254 016 000 000/s), `geom`, `color`
  (espaces, LUT), `bitstream`, `isobmff`, `matroska`, `cfb`, `dnx`,
  `dng`, `testkit`.

## Dépendances

- **craft-libs (storytold, git, rev épinglée unique `52b9746`)** :
  l'essentiel des codecs et conteneurs vit là, pas dans FilmCraft —
  `craft-video` (H.264/HEVC/VP9/AV1/ProRes/APV…), `craft-media`
  (MP4/MKV/MXF/TS/Ogg/AVI), `craft-audio` (AAC/AC-3/Opus/FLAC/MP3),
  `craft-timeline` (temps, EDL, OTIO), `craft-asr` (Whisper),
  `craft-captions`, `craft-color`, `craft-prproj`, plus l'UI partagée
  `craft`, `craft-ui`, `craft-theme`, `craft-behavior`. Conséquence
  fork : **craft-libs est une dépendance structurante** ; il faut le
  forker ou le suivre en amont épinglé, et toutes ses crates doivent
  rester sur la même révision.
- **Forks storytold** : egui 0.37 et winit viennent de
  `github.com/storytold/egui` / `storytold/winit` (rev épinglées),
  pas de crates.io. À reprendre tels quels ou à suivre.
- Externes classiques : serde/serde_json, rayon, chrono, thiserror,
  exr, roxmltree, rfd, cpal (L5/L6). ~44 dépendances workspace hors
  storytold (comptage grep des lignes `Cargo.toml`).
- Features app : `whisper` par défaut (modèle téléchargé après
  consentement), `neural-voices` Kokoro optionnelle
  (`apps/filmcraft/Cargo.toml`).
- Polices : entrée de build optionnelle `CRAFT_FONTS_DIR`
  (craft-fonts) pour `crates/text/build.rs` ; sinon polices bundlées/
  système. Assets avec sidecars `.attribution` vérifiés par
  `cargo xtask assets`.

## Points d'accroche pour le fork YourCut

1. **Commandes = API IA déjà prête.** Le registre `engine` expose
   chaque action avec id stable, paramètres documentés et prédicat
   `enabled` motivé ; CLI, canal de contrôle JSON et MCP dispatchent
   par id (`docs/agents.md`, `docs/control-protocol.md`). Les outils
   `yourcut.*` du MCP Quantum peuvent mapper 1:1 sur ces ids, en
   ajoutant plan_preview/approbation/journal côté Quantum. Limite
   connue : pas encore de confinement de dossiers MCP
   (`--automation-read-root/write-root` absents, `AGENTS.md` règle 18,
   PR #4289) — à ajouter dans le fork avant exposition.
2. **Projet JSON natif.** `.fcproj` = JSON avec enveloppe de schéma
   versionnée (v16 vu dans `crates/project/src/lib.rs`), sauvegarde
   atomique. Le « JSON YourCut » peut être une enveloppe autour du
   modèle `project` plutôt qu'un format concurrent ; interchange OTIO/
   EDL/FCPXML déjà présent (`crates/interchange`).
3. **Thème centralisé.** L'apparence passe par le store de thème de la
   suite (`crates/ui-egui/src/appearance.rs`, `craft::theme`,
   `craft-theme` de craft-libs, thèmes `craft.studio`/`craft.pro`,
   `sizes.json`). Le style Quantum bleu royal translucide + fond
   modifiable se branche là : nouveau thème Quantum + tokens, sans
   toucher aux panneaux (règle Craft 14 : couleurs depuis les tokens).
   Le fond personnalisable couleur/photo/vidéo/trend n'existe pas tel
   quel : à ajouter dans `ui-egui` derrière les panneaux.
4. **Branding isolé.** Nom/icônes dans `apps/filmcraft`, `assets/
   app-icon`, `packaging/` ; marques ArtCraft à retirer
   (`docs/brand/`, licence trademark). Renommage des crates
   `filmcraft-*` possible mais coûteux (438k lignes, imports partout) :
   recommandé de garder les noms internes au début, renommer seulement
   les binaires et l'interface.
5. **Moteurs séparés en rajout.** Points d'extension existants :
   registre de décodeurs (`codecs::register_video_decoder`), registre
   d'encodeurs d'export (`export::register_encoder`), trait
   `MediaSource`, effets définis en données (`project::effect::
   effect_defs()`), jobs d'arrière-plan de l'engine. Blender/Natron/
   Ardour/OBS se branchent comme jobs/processus externes via de
   nouvelles commandes engine, sans casser les couches (nouvelle crate
   = entrée dans `xtask` LAYERS).
6. **Web déjà là.** `filmcraft-web` wasm + `cargo xtask wasm` garde
   L0–L4 portables web : piste tablette/navigateur crédible, à valider
   sur appareil réel.
7. **Qualité.** `cargo xtask ci` (fmt, clippy -D warnings, nextest,
   layers, assets, wasm), tests golden CPU/GPU. Le fork doit garder
   cette CI ; build complet non testé ici (pas de cargo sur la
   machine, vérifié par le parent).

## Risques / limites

- Alpha : parité Premiere incomplète (`docs/target-app-parity.md`,
  `docs/gaps.md`), 14 zones headless « unknown » (`AGENTS.md`).
- Dépendance forte à craft-libs et aux forks egui/winit storytold :
  suivre l'amont ou forker aussi, sinon divergence rapide (pushs
  quotidiens).
- Rust 1.95 + edition 2024 : toolchain récente requise.
- Copie d'interface Adobe : risque juridique déjà noté au plan ;
  le fork doit s'éloigner visuellement (style Quantum) et ne pas
  reprendre leurs marques.

## Non vérifié explicitement

- Aucune compilation ni test exécuté (lecture seule, pas de cargo).
- Rendu GUI, lecture vidéo réelle, export complet, MCP en conditions
  réelles : non re-testés dans cet audit (seule la preuve CLI du
  parent existe).
- Contenu de craft-libs non audité ici (autre agent/étape) : licences
  fines de chaque crate partagée et des polices OFL à confirmer.
- Performance sur gros rushes, décodage matériel Linux, version web
  sur tablette : non mesurés.
- État des autres apps Craft (EffectCraft/SoundCraft) : hors périmètre
  de cet agent.
