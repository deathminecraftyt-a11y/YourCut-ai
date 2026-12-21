# Étape 3 · Agent 1/3 — Audit architecture DAW SoundCraft

Audit lecture seule via `gh api repos/storytold/soundcraft`, le 2026-12-21.
Aucun code exécuté, aucun push. Skill : evidence-based-completion — chaque
affirmation ci-dessous vient d'une sortie d'API citée ; le non-vérifié est
listé en fin de rapport.

## Identité du dépôt (preuve API)

- `storytold/soundcraft` : « clean-room digital audio workstation (DAW) in
  pure Rust », cible Avid Pro Tools Ultimate 2026.4.1 (`docs/architecture.md`).
- Licence workspace : **MIT OR Apache-2.0** (`Cargo.toml`,
  `workspace.package.license`), fichiers `LICENSE-MIT`, `LICENSE-APACHE`,
  `NOTICE`, `ATTRIBUTION.md` à la racine.
- Version workspace 0.21.0, édition Rust 2024, `rust-version = "1.95"`.
- 4 859 étoiles, ~19,6 Mo, branche `main`, dernier push 2026-12-20.
- Arbre : 900 chemins, **543 fichiers `.rs`**, ~235 chemins de tests.

## Architecture : workspace Cargo en couches forcées

Source : `docs/architecture.md` (revu 2026-10-10, màj 2026-11-11) et
`Cargo.toml` (`members = ["crates/*", "apps/*", "xtask"]`, layering vérifié
par `cargo xtask layers`). Rien sous l'UI ne connaît egui : l'interface est
remplaçable — point clé pour le style Quantum.

| Couche | Crates | Rôle | Fichiers .rs |
|---|---|---|---|
| L0 | `time`, `midi`, `video` | autonomes, aucune dépendance workspace | 4 / 6 / 6 |
| L1 | `dsp`, `clap-host`, `vst3-host`, `au-host` | DSP + hôtes plugins (seuls crates autorisés `unsafe`, confiné FFI) | 40 / 21 / 26 / 6 |
| L2 | `model` | document de session | 3 |
| L3 | `mix` | moteur de mixage | 27 |
| L4 | `engine`, `playback` | commandes, undo, I/O · périphériques audio | 107 / 8 |
| L5 | `automation` | serveur MCP, client canal de contrôle | 10 |
| L6 | `ui-egui` | interface egui 0.37 | 231 |
| Apps | `soundcraft`, `soundcraft-cli`, `soundcraft-web` | bureau · CLI headless · wasm | 17 / 23 / 3 |
| — | `interchange` | échange de sessions (AAF…) | 2 |

`unsafe_code = "forbid"` au niveau workspace (`Cargo.toml`,
`workspace.lints.rust`), clippy strict (`cognitive_complexity = "deny"`).

## Document, commandes, undo

- `soundcraft_model::Session` : données pures serde — pistes/playlists de
  clips, état mixer (inserts, sends, routing, lanes d'automation), tempo,
  marqueurs, groupes, bus, `EditState`. Audio décodé dans un `SourcePool`
  d'`Arc` non sérialisé ; clone de session bon marché.
- Sauvegarde : **`.scraft` JSON + dossier `Audio Files/`**.
- Toute action = `CommandSpec` (id, label, menu, raccourci, params,
  enabled, run) enregistré dans `crates/engine/src/cmd/` ;
  `Engine::execute(id, params)` capture les panics et pousse un snapshot
  undo (`Arc<Session>` précédent) si le document a changé ;
  `execute_merged` regroupe les gestes continus (un drag de fader = un undo).
- Menus construits depuis `crates/engine/catalog/menus.txt` ; le rapport de
  parité Pro Tools en découle.

## Audio

- `soundcraft_mix::MixEngine::render(session, pos, frames, out)` : clips
  (gain, fades, effets) → trim → inserts → sends pré-fader → fader/mute
  (automation, VCA) → sends post-fader → pan → bus → aux → master.
  Strips indépendants en parallèle (rayon), compensation de latence plugins
  sur tous les chemins, masters inclus.
- Même moteur pour bounce offline (`RangeRender`, streamé bloc par bloc) et
  lecture temps réel (`crates/playback`, thread audio, snapshots par canal).
- I/O : périphérique par défaut entrée/sortie via **cpal** (fork
  `storytold/cpal` épinglé dans `Cargo.toml`), blocs de 512 échantillons,
  rééchantillonnage si besoin. MIDI entrée via `midir =0.11.1` épinglé.
- Formats/codecs audio et peaks : **`craft-audio`** (craft-libs partagé),
  pas de code local. Vidéo piste : décodeurs maison H.264/ProRes/MJPEG +
  démultiplexeur ISO-BMFF dans `crates/video`, codecs partagés `craft-video`.
- Plugins hôtes CLAP/VST3/AU : scan/création/destruction hors thread audio,
  seul `process` y tourne.

## Contrôle agent / MCP (déjà natif)

Sources : `docs/control-protocol.md`, `docs/cli.md`, `crates/automation/`
(`mcp.rs`, `agents.rs`, `control_token.rs`), `apps/soundcraft-cli/src/`
(`mcp.rs`, `app.rs`, `convert.rs`, `info.rs`).

- Canal de contrôle bureau : JSON lignes sur TCP 127.0.0.1, token,
  `soundcraft --control <port>` ; méthodes `engine.execute`, inspection,
  entrée synthétique, captures.
- CLI headless : `info`, `convert`, `run` (commandes + `--bounce`),
  `script`, `commands --json`, `describe`, `app`, `mcp`, `parity`,
  `plugins`. Sorties JSON, codes de sortie documentés.
- MCP : `soundcraft-cli mcp` (fenêtre ouverte si agents autorisés, dossiers
  confinés ; ou `--headless`), via `craft-mcp-server` / `craft-automation`
  / `craft-control` de craft-libs.
- Profils d'automatisation isolés : `SOUNDCRAFT_CONFIG_DIR`.

## Dépendances partagées craft-libs (toutes épinglées par rev)

`Cargo.toml` épingle une seule révision de `storytold/craft-libs`
(`abe14c9…`) pour : `craft-audio`, `craft-media`, `craft-video`,
`craft-midi`, `craft-time`, `craft-aaf`, `craft-scraft-format`,
`craft-docpath`, `craft-mcp-server`, `craft-automation`, `craft-control`,
`craft-ui`, `craft-theme`, `craft-host`, `craft-keymap`, `craft-window`,
`craft-update`, etc. Conséquence YourCut : forker SoundCraft seul ne suffit
pas, il faut aussi suivre/forker craft-libs à la même révision, sinon les
trois apps Craft divergent.

## Style / thème

- UI egui 0.37 (`crates/ui-egui`, 231 fichiers, le plus gros crate) +
  `craft-ui`/`craft-theme`/`craft-host` partagés ; le doc d'architecture
  dit que SoundCraft fournit couleurs/bordures/rayons par état et lit la
  palette courante via des adaptateurs partagés, meters/faders/fonts et
  « live theme resolver » restant locaux.
- Aucun fichier `theme`/`palette` propre trouvé dans l'arbre (recherche sur
  les 900 chemins) : le thème vit dans craft-libs + le resolver local de
  `ui-egui`. À auditer dans craft-libs avant d'appliquer le bleu royal
  translucide Quantum + fond modifiable.

## Limites honnêtes (source : `docs/gaps.md`, màj 2026-12-15)

Pré-alpha, 3 bloqueurs alpha : routage canaux/latence duplex (G-01), MIDI
sortie/clock (G-02), échange sessions incomplet — AAF import strict
seulement, pas d'export AAF/OMF ni `.ptx` (G-03). Aussi : sources décodées
entières en RAM (G-06), catalogue plugins intégré mince (G-08), pas de
transcription speech-to-text (G-18), export compressé MP3/AAC absent
(G-21), Windows/Linux/Web peu exercés et pas de CI tests sur PR (G-14).

## Ce que ça implique pour YourCut

1. Base audio crédible et modifiable (MIT/Apache) : modèle JSON `.scraft`,
   commandes/undo, mix temps réel + bounce, MCP natif — aligné avec le
   noyau JSON/journal/approbation prévu.
2. Le fork doit inclure craft-libs épinglé ; le style Quantum se joue dans
   `craft-theme` + resolver `ui-egui`, pas app par app.
3. Ne pas promettre Pro Tools : pré-alpha, échange AAF partiel, RAM,
   plugins tiers à vérifier par plateforme.
4. Points d'intégration YourCut : `crates/engine` (commandes),
   `crates/automation` (MCP), `crates/model` (document), CLI `run --bounce`
   pour la QA audio automatique.

## Non vérifié

- Aucun build ni exécution de SoundCraft dans cet audit (lecture API
  seulement) : compilation Rust 1.95, latence réelle, qualité du mix et du
  MCP non prouvés ici.
- Contenu interne des crates lu seulement via docs et arbre de fichiers,
  pas ligne par ligne ; craft-libs non audité dans cette étape.
- Licences des dépendances transitives (cpal fork, midir, egui…) non
  vérifiées une par une.
