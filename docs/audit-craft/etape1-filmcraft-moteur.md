# Étape 1 — Audit moteur FilmCraft (agent 2/3)

Audit en lecture seule du clone local `~/workspace/YourCut-ai/.cache/audit/filmcraft`
(commit `c4e987c`, version workspace 0.21.1), le 2026-12-21. Aucun code exécuté
dans cet audit ; les preuves sont des fichiers du dépôt. La preuve d'exécution
CLI (748 commandes, rendu démo) vient de l'étape précédente et n'est pas refaite ici.

## Verdict en une phrase

FilmCraft est un vrai moteur de montage complet et headless, pas une coquille :
~438 000 lignes de Rust dans le dépôt (crates + apps), architecture en couches
strictes, tout passe par des commandes journalisées et annulables, codecs écrits
en Rust pur. C'est une base crédible pour YourCut, à deux conditions : accepter
l'état alpha (~56 % « prêt pour le travail réel » selon leur propre mesure) et
reprendre aussi **craft-libs**, le dépôt partagé où vit une grande partie des
codecs et du format de projet.

## 1. Architecture générale

Preuves : `docs/architecture.md`, `Cargo.toml`, `crates/`, `apps/`.

- Workspace Cargo, édition 2024, Rust 1.95, licence `MIT OR Apache-2.0`
  (`Cargo.toml` ligne 9, `LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`).
- 30 crates en couches L0→L6, dépendances descendantes seulement, contrôlées
  par `cargo xtask layers` ; `unsafe` interdit partout sauf `crates/platform`
  (FFI OS). Tout le moteur (L0–L4) compile en WebAssembly (`cargo xtask wasm`).
- Principe « engine-first » : l'UI egui, la CLI, le canal de contrôle TCP et le
  serveur MCP sont quatre clients du même registre de commandes
  (`Session::execute(id, params)`, `crates/engine/src/commands.rs`).
- Temps exact : ticks entiers à 254 016 000 000/s, framerates rationnels,
  aucun `f64` secondes dans les calculs de montage (`docs/architecture.md` §2).
- Undo par snapshots copy-on-write (`Arc<Project>`, pile de 200), journal de
  commandes, état éditeur sérialisable lisible par les agents (`state.inspect`).
- Trois applications : `apps/filmcraft` (desktop eframe/wgpu), `apps/filmcraft-cli`
  (headless : exec, run, inspect, import, export, render, probe, mcp),
  `apps/filmcraft-web` (navigateur, WebGPU/WebGL2, OPFS, WebCodecs).
- ~5 791 tests `#[test]` dans crates+apps, 147 fichiers de tests, images
  « golden » pour le rendu CPU et la parité GPU/CPU (`crates/golden`).

Tailles mesurées (lignes Rust) : `ui-egui` 115 779, `engine` 103 562,
`platform` 33 762, `render` 30 695, `codecs` 22 861, `audio-dsp` 15 738,
`export` 15 244, `interchange` 14 985, `project` 14 432, `media` 8 427,
`edit` 5 889. Le moteur sans UI (engine+render+project+edit+export+codecs)
dépasse 190 000 lignes : ce n'est pas un prototype.

### Dépendance critique : craft-libs

Preuve : `Cargo.toml` contient ~50 dépendances git vers
`github.com/storytold/craft-libs`, épinglées à une révision précise
(`52b9746c…`). Y vivent notamment `craft-video` (codecs H.264/HEVC/VP9/AV1/
ProRes/APV), `craft-audio` (AAC, AC-3, MP3…), `craft-media` (conteneurs),
`craft-timeline` (temps), `craft-fcproj-format` (format projet),
`craft-prproj` (import Premiere), `craft-asr` (Whisper), `craft-ui`,
`craft-theme`. **Conséquence pour le fork YourCut : forker FilmCraft seul ne
suffit pas.** Il faut soit forker craft-libs aussi, soit garder la dépendance
épinglée en amont (risque : leurs changements quotidiens, et nos modifications
de codecs/thème impossibles). C'est le point d'intégration n°1 à décider.

## 2. Timeline et montage

Preuves : `crates/project/src/` (sequence.rs, track.rs, item.rs, keyframe.rs,
mask.rs, multicam.rs), `crates/edit/src/lib.rs`, `docs/architecture.md` §3-4.

- Modèle documentaire complet : bins, items (média, séquence, sous-clip,
  calque d'ajustement, graphique), séquences imbriquées, pistes vidéo/audio
  (verrou, sync lock, ciblage, mute/solo), clips liés, marqueurs, keyframes
  en temps média (les trims ne déplacent pas les keyframes), masques Bézier
  keyframables, multicam, sous-titres, transcriptions, narration TTS.
- Algèbre de montage pure et testée (`crates/edit`, 5 889 lignes) : insert,
  overwrite, razor, lift, extract, ripple delete, close gap, move/copy,
  trim (ripple/roll/slip/slide), rate stretch, vitesse et reverse, transitions.
- Édition par transcription (`crates/edit/src/transcript.rs`), détection de
  scènes (`crates/engine/src/scene_detect.rs`), stabilisation
  (`crates/engine/src/stabilizer/`), remix musical (`crates/render/src/remix.rs`).
- Validation d'invariants après chaque édition (`Sequence::check()` : pas de
  chevauchement, ids uniques).
- Rendu : compositeur CPU de référence en lumière linéaire f32 prémultipliée,
  chemin GPU wgpu testé contre le CPU (`crates/render`, `crates/gpu`),
  cache d'images LRU budgété, proxies avec détection d'obsolescence,
  médias offline rendus en ardoise au lieu d'échouer.

Limites timeline (leur doc `docs/gaps.md`, revue 2026-12-11) : fidélité UI
(monitor handles, Effect Controls, docking) partielle, aucune comparaison
automatique de sortie avec Premiere (G1), pas de corpus de médias réels (G6),
performances non remesurées depuis la 0.5.0 (G16).

## 3. Effets et transitions

Preuves : `crates/project/src/effect.rs` (1 328 l.), `effect/vfx.rs` (1 369 l.),
`effect/audio.rs` (676 l.), `vtransition.rs` (637 l.), `crates/render/src/`
(effects.rs, vfx/, transitions/, audio_fx.rs, blend.rs, lumetri_*.rs).

- Les définitions d'effets sont des **données** (`effect_defs()`, schémas de
  paramètres) : le panneau Effets, les lignes Effect Controls et la doc des
  paramètres pour les agents sont générés depuis la même source. Idéal pour
  exposer un catalogue `yourcut.effect_catalog` sans le réécrire.
- Catalogue vidéo type Premiere 26 : intrinsèques (Motion, Opacity, Time
  Remapping, Volume…), dossiers Adjust, Blur, Color Correction, Distort,
  Generate, Image Control, Keying, Perspective, Stylize, Transform, Video,
  Immersive Video (VR), Lights & Glows, Legacy et Obsolete (compatibilité
  anciens projets). Implémentations pixels dans `crates/render/src/vfx/`
  (blur, color, distort, immersive, lights, stylize, temporal, text).
- Étalonnage type Lumetri : `crates/render/src/lumetri_cube.rs`,
  `lumetri_presets.rs`, LUT .cube/.3dl 1D/3D/shaper (`luts.rs`, parité 95 %
  selon `docs/file-format-parity.md`), scopes waveform/parade/histogramme/
  vectorscopes (`crates/scopes`), gestion couleur (`crates/color`,
  `crates/render/src/colorman.rs`).
- Transitions vidéo : **85 définitions** `tr(...)` comptées dans
  `crates/project/src/vtransition.rs` (dissolves, wipes, motion, morph cut…),
  rendues par `crates/render/src/transitions/` (cards, dissolve, grunge,
  legacy, lights, mosaic, motion, special, wipe). Fades audio intrinsèques
  (constant power/gain, exponential).
- Effets audio : 27 définitions `audio(...)` dans `effect/audio.rs`
  (compression, delay, EQ graphiques 10/20/30 bandes, modulation, réduction
  de bruit, reverb, stereo imagery, time/pitch), DSP dans
  `crates/audio-dsp` (15 738 l. : loudness BS.1770/R128, downmix 5.1, panner),
  mixeur avec automation, sends, submix, master (`crates/project/src/mixer.rs`).
- Graphiques/titres : moteur texte propre (`crates/text` : shaping, bidi,
  polices OFL embarquées), clips graphiques, templates `.fcgt`.
- Sous-titres et voix intégrés : `crates/captions`, transcription Whisper via
  craft-asr (téléchargement de modèle avec consentement), TTS Kokoro-82M
  (`crates/tts`, `crates/tts-text`).

Limites effets : profondeur inégale, approximations non mesurées contre
Premiere (G18, G1) ; pas d'hébergement de plugins tiers (G11, 200–400 h
estimées par eux) ; les effets qui lisent d'autres pistes passent par
`vfx::FxEnv`, à comprendre avant d'ajouter des effets YourCut.

## 4. Codecs

Preuve : `docs/codec-parity.md` (revue 2026-12-09) croisée avec
`crates/codecs/src/` et `Cargo.toml`. Tous les codecs sont clean-room en Rust
pur depuis les spécifications publiques ; FFmpeg n'est qu'un oracle de test.
La plupart vivent maintenant dans craft-libs (voir §1).

Décodage vidéo : H.264 (4:2:0 et 4:2:2, 8–10 bits, High 10/High 4:2:2,
bit-exact sur 37+ flux de conformité), HEVC Main/Main 10/4:2:2 10 (8–12 bits),
VP9 profils 0–3, AV1 Main 8/10 bits (lent en logiciel, ~4 fps 1080p
mono-thread), ProRes toutes variantes + alpha, DNxHD/DNxHR, APV, MPEG-2/1,
Motion JPEG, CinemaDNG/DNG, non compressé. Accélération matérielle via
`crates/platform` : VideoToolbox (macOS), Media Foundation/D3D11 (Windows),
VA-API/NVDEC (Linux), repli logiciel transparent.

Encodage vidéo : H.264 propre (8 et 10 bits, B-frames, CBR/VBR/2-pass/CRF,
sortie déterministe identique entre machines), ProRes, DNxHR, APV, MJPEG,
non compressé. **HEVC et AV1 : encodage matériel uniquement** (VideoToolbox/
NVENC), aucun encodeur logiciel, donc pas d'export HEVC/AV1 sur une machine
sans le bon GPU.

Audio : décodage PCM, AAC-LC/HE, AC-3, E-AC-3 (cœur 5.1), MP3/MP2/MP1, Opus,
FLAC/ALAC/Vorbis ; encodage AAC-LC, MP3, FLAC, PCM. Pas d'encodage Opus/AC-3.

Absents notables : ProRes RAW, JPEG 2000/XS, DV, WMV/VC-1, MPEG-4 Part 2,
RAW caméra propriétaires (R3D, ARRIRAW, BRAW…), H.264 entrelacé/MBAFF et
4:4:4 en logiciel, Dolby Vision seulement en couche de base (profil 5 refusé).
Dimension codecs auto-évaluée ~60 %.

Pour YourCut : le Shorts/YouTube de base (H.264 + AAC) est couvert en
logiciel pur, sans FFmpeg. Les rajouts moteurs séparés (FFmpeg) resteront
utiles pour les formats absents et l'encodage HEVC/AV1 logiciel.

## 5. Export

Preuves : `crates/export/src/format.rs`, `presets.rs`, `job.rs`, `pipeline.rs`,
`docs/architecture.md` §6.

- 23 formats d'export dans l'enum `Format` : h264, hevc, av1 (matériel),
  prores, dnxhr, apv, mjpeg, uncompressed, mxf-op1a, mxf-opatom, séquences
  d'images png/tiff/bmp/jpg/tga/dpx/exr, gif, wav, aiff, aac, mp3, flac.
- Presets intégrés (`presets.rs`) : Match Source adaptatif, YouTube 1080p/4K,
  **Social Vertical 1080×1920, TikTok 1080×1920** et variantes Shorts/Reels
  avec normalisation loudness −14 LUFS et plafond true-peak, ProRes/DNxHR/
  MXF broadcast, séquences d'images, audio seul. Presets utilisateur en JSON.
- Pipeline : rendu par image à la cadence de sortie, overlays (image, nom,
  timecode), limiteur vidéo, mixage audio, normalisation loudness
  (passe de mesure + gain + limiteur true-peak), sous-titres incrustés ou
  sidecar SRT/WebVTT, métadonnées, file d'export avec snapshot du projet,
  progression/annulation, reprise. Export reproductible octet pour octet
  (hors MXF, UMID/date d'horloge).
- Réglages sérialisables en JSON camelCase, tous champs optionnels : parfait
  pour des outils MCP typés sans exposer de ligne de commande.

Limites export : pas d'export MPEG-2/Blu-ray/DVD, pas de DCP, pas d'écriture
Matroska/WebM ni AVI (lecture seulement), formats de livraison broadcast
incomplets (G13).

## 6. Formats de projet et échange

Preuves : `docs/project-files.md`, `docs/file-format-parity.md`,
`crates/format/`, `crates/interchange/src/`.

- Projet natif `.fcproj` : JSON UTF-8 versionné (`schema_version` 22 dans
  l'exemple doc), migrations depuis la v1, sauvegarde atomique, auto-save,
  journal de récupération crash, médias référencés par chemin jamais embarqués,
  ~1,4 Mo pour 2 000 clips. Le format vit dans craft-libs
  (`craft-fcproj-format`) : à forker avec le reste.
- Échange lecture+écriture : EDL CMX 3600 (85 %), FCP7 XML (75 %), FCPXML
  (80 %), **OpenTimelineIO (80 %)**, AAF (55 %, jamais ouvert dans Media
  Composer/Pro Tools), OMF 2.0 écriture seule, ALE, CSV marqueurs,
  presets d'effets `.prfpset` en lecture, LUT .cube/.3dl.
- **`.prproj` Premiere : import seulement** (séquences, bins, clips,
  transitions, marqueurs, Motion, niveaux, étalonnage de base), pas
  d'ouverture directe ni d'écriture (G2, bloquant bêta chez eux).
- Conteneurs lus : MP4/MOV, MXF, MPEG TS/PS, Matroska/WebM, AVI/OpenDML,
  Ogg, APV/Y4M ; écrits : MP4/MOV, MXF. Pas de WMV/ASF, FLV, DCP.

Pour YourCut : le `.fcproj` JSON versionné peut devenir le format maître ou
être enveloppé par le JSON YourCut (journal, approbations, générations IA)
sans réinventer la timeline. OTIO déjà présent = passeport d'échange gratuit.

## 7. Points d'intégration YourCut (où brancher, sans tout casser)

1. **Commandes** : ajouter les outils `yourcut.*` comme commandes du registre
   engine ou comme couche au-dessus de `Session::execute` ; le journal et
   l'undo existent déjà, il manque le plan_preview + hash d'approbation.
2. **Catalogues** : effets/transitions/presets sont des données
   (`effect_defs()`, `builtin_presets()`) → catalogues MCP générés, pas copiés.
3. **Style Quantum** : le thème vient de craft-libs (`craft-theme`,
   `craft-ui`) ; le relooking bleu royal translucide + fond modifiable se joue
   là et dans `crates/ui-egui`, pas dans le moteur.
4. **Moteurs rajoutés** : registre de décodeurs/encodeurs
   (`register_encoder`, openers de `crates/codecs`) et jobs d'arrière-plan
   (`jobs.list/cancel`) sont les coutures prévues pour brancher FFmpeg,
   Blender, Whisper externe, etc. en processus séparés.
5. **Fork** : décider craft-libs (fork complet recommandé pour maîtriser
   codecs, thème et format projet), garder les notices MIT/Apache et le
   `NOTICE`, synchroniser l'amont par merges réguliers vu leur rythme quotidien.

## 8. Limites et risques, honnêtement

- Alpha assumée : ~86 % de largeur fonctionnelle, **~56 % prêt pour le
  travail réel** (leur mesure, `docs/target-app-parity.md`, non remesurée
  depuis novembre 2026). Restant estimé par eux : 1 550–2 750 heures-agent
  pour la parité complète Premiere.
- Stabilité : crashes au démarrage signalés, pas de CI macOS sur PR (G4) ;
  Windows/Linux moins éprouvés à l'exécution (G9) ; audio device fragile (G17).
- Aucune validation de fidélité contre Premiere (G1) : un effet présent peut
  rendre différemment. Notre QA devra comparer nos rendus à des références.
- Dépendance craft-libs épinglée par révision : sans fork, on hérite de leur
  rythme et de leurs choix ; avec fork, on hérite de la maintenance.
- Copie d'interface Adobe : risque juridique déjà noté au plan, inchangé.
- Rust 1.95 / édition 2024 : toolchain récente requise, absente de la machine
  Muse au moment de l'audit (pas de cargo) ; les builds passeront par CI ou
  installation dédiée.
- Non vérifié dans cet audit : compilation, performances réelles, rendu GPU,
  comportement sur médias réels de Nlox, EffectCraft/SoundCraft (autres agents).

## Conclusion

Le moteur FilmCraft tient ses promesses sur le papier et dans le code :
timeline complète, effets/transitions en catalogue de données, codecs Rust
pur suffisants pour Shorts/YouTube, export pro avec presets verticaux et
loudness, projet JSON versionné, OTIO, commandes journalisées prêtes pour
l'IA. Les deux décisions structurantes pour YourCut sont le fork de
craft-libs et l'acceptation de l'alpha avec notre propre QA de fidélité.
