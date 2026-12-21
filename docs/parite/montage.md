# Parité Montage — YourCut (FilmCraft) vs Premiere Pro / DaVinci Resolve

Agent 1/5, 2026-12-21. Périmètre : `craft/filmcraft` (moteur, modèle, rendu,
export, UI timeline), relu contre `docs/BILAN-RESTE-A-FAIRE.md`,
`docs/progress.md` et `docs/roadmap-parite.md`. Aucun commit, aucun code
touché : la zone code autorisée `crates/engine/src/cmd/timeline*` **n'existe
pas** dans ce dépôt (les commandes timeline vivent dans
`crates/engine/src/commands.rs` et les modules voisins), donc rapport seul,
conformément à la consigne « sinon rapport ».

Méthode (skill `evidence-based-completion`) : chaque manque ci-dessous est
prouvé par le code (fichier:ligne, ou absence vérifiée par recherche dans
`crates/engine/src`, `crates/project/src`, `crates/render/src`,
`crates/export/src`, `crates/ui-egui/src`, hors tests). Ce qui n'a pas été
vérifié est listé en fin de rapport. Échelle reprise de
`docs/roadmap-parite.md` : effort S/M/L/XL, impact 1–5.

## Verdict en une phrase

Le montage « Premiere » est déjà là en profondeur — ce n'est pas un squelette :
**~700 identifiants de commandes** déclarés dans le registre moteur
(`crates/engine/src/commands.rs:93` `command_specs()`, étendu par une
trentaine de modules `commands()` : captions, mixer, multicam, color, masks,
proxies, transcript, remix, stabilizer…), **108 120 lignes** pour
`crates/engine/src` + `crates/edit/src`, **2 588 tests** comptés en statique
(engine + edit + UI, dont 118 fichiers d'intégration UI). Les écarts restants
ne sont presque pas des gestes de timeline : ce sont (1) des préférences
affichées mais non branchées, (2) l'encodage HEVC/AV1 sans encodeur intégré,
(3) la couleur nodale type Resolve, (4) l'IA média (recherche visuelle,
génératif), (5) les sorties pro (transmit, DCP/IMF, Dolby Vision) et
(6) la collaboration temps réel.

## Déjà à parité (ne pas recoder)

Prouvé par le registre de commandes et les modules, pas par des promesses :

- **Gestes timeline complets** : razor, roll, slip, slide, rate stretch,
  trim (ripple/roll/extend/nudge, moniteur de trim, shuttle), lift/extract,
  ripple delete (+ head), close gap, join through edits, snap, targeting
  source/piste, nudge clavier, sélection marquee/gap (`timeline.*`, `trim.*`,
  `sequence.*` dans `commands.rs` ; tests `timeline_move_tests.rs` 25,
  `trim_tests.rs` 18, `edit/src/tests.rs` 58).
- **Structure** : séquences imbriquées/nest, calques d'ajustement
  (`file.newAdjustmentLayer`), sous-clips, clips fusionnés, multicam complet
  (sync audio/timecode/marqueurs, grille d'angles, enregistrement de cuts en
  lecture, flatten — `crates/engine/src/multicam.rs`), jusqu'à 999 pistes par
  type (`crates/engine/src/sequence_tools.rs:785`).
- **Vitesse** : speed/duration, frame hold (+ segment), reverse, time
  remapping, interpolation frame sampling / frame blending / **optical flow
  réel** (`crates/render/src/flow.rs`, Lucas-Kanade dense + splatting ;
  le commentaire `crates/project/src/track.rs:141` « rendered as frame
  blending for now » est périmé — à corriger hors de ma zone).
- **Texte et voix** : captions (pistes, styles, presets, import/export),
  transcription, montage par le texte (extract/lift/remove fillers/pauses,
  recherche transcript), TTS narration, voiceover, remix audio, essential
  sound + ducking, stabilisation, masques suivis (forward/backward,
  `masks.track`), auto-reframe par saillance
  (`crates/render/src/vfx/temporal.rs:151`), détection de scènes.
- **Couleur niveau Premiere** : Color Grading type Lumetri (courbes, HSL
  Secondary, vignette, roues), LUT .cube/.3dl import/export, espaces de
  travail Rec.709 / Rec.2100 PQ / HLG, wide gamut, auto tone map, interpret
  footage, scopes, shot match (`lumetri.applyMatch`), export HDR10 statique
  (mdcv/clli, `crates/export/src/format.rs:468`).
- **Média et interchange** : proxies (création/attach/detach, presets
  H.264/ProRes), relink/offline, project manager (collect + consolidate &
  transcode avec handles, `crates/engine/src/project_manager.rs`), autosave
  + récupération, export file d'attente, formats H.264, ProRes (jusqu'à
  4444 XQ alpha), DNxHR, APV, MXF OP1a/OP-Atom, séquences PNG/TIFF/DPX/EXR,
  GIF, WAV/AIFF/AAC/MP3/FLAC ; interchange **import et export** AAF, OMF, EDL,
  FCP7 XML, FCPXML, OTIO, ALE, et **import `.prproj`** (lecture seule,
  `crates/interchange/src/lib.rs:115` et `:599`).
- **Lecture** : résolution de lecture 1/2…1/16, décodage matériel
  (H.264/HEVC/VP9/AV1/ProRes, `crates/codecs/src/lib.rs:3`), rendu GPU wgpu
  (Vulkan/Metal/DX12), compteurs frames affichées/perdues.

## Manques prioritaires, prouvés par le code

### P0 — bloquent l'usage réel quotidien

| # | Manque | Preuve code | Impact | Effort |
|---|---|---|---|---|
| 1 | **Encodage HEVC et AV1 sans encodeur intégré** : offerts seulement si un encodeur matériel plateforme s'enregistre ; sinon indisponibles, et l'HDR HEVC retombe en tone-map SDR. Premiere/Resolve encodent HEVC partout. C'est le format des téléphones et de YouTube HDR. | `crates/export/src/format.rs:14-24` (« There is no built-in encoder ») | 5 | L (encodeur logiciel propre ou enregistrement matériel systématique Win/macOS/Linux + preuve par plateforme) |
| 2 | **Gestion couleur d'affichage et monitoring EDR non branchés** : préférences mémorisées sans effet (`wired: false`). Sur écran P3/HDR, l'aperçu n'est pas fiable — critique pour étalonner. | `crates/engine/src/settings/schema.rs:427-428` ; définition du champ `:62` | 5 | M |
| 3 | **Preuve surface réelle manquante** : GUI lancée/capturée seulement depuis le 2026-12-21 (progress.md 03:45/06:20), appareil réel de Nlox jamais vérifié, perf lecture 4K/long-GOP non mesurée. Le code est riche, la fluidité réelle est inconnue. | `docs/progress.md` checkpoints 03:45 et 06:20 ; aucun `target/` local, tests non relancés par cet audit | 5 | M (banc de mesure : projet 4K HEVC, frames perdues, temps d'export) |

### P1 — quotidien créateur (Shorts/YouTube, IA d'abord)

| # | Manque | Preuve code | Impact | Effort |
|---|---|---|---|---|
| 4 | **Recherche média par le contenu** (visuel/audio, type Media Intelligence Premiere / Smart Bins Resolve) : la préférence d'analyse existe, non branchée ; aucun index visuel. Différenciateur IA YourCut direct. | `crates/engine/src/settings/schema.rs:537` (`mediaAnalysis.analyzeImportedMedia`, `false`) | 5 | L (moteur séparé embeddings + index, plan approuvé) |
| 5 | **IA générative / retouche** : aucun generative extend, object removal/content-aware, upscale type Super Scale, magic mask/depth map, enhance speech dédié. Resolve Studio et Premiere les ont ; YourCut a les moteurs séparés prévus (roadmap vague 9) mais rien dans FilmCraft. | recherches `generative`, `object removal`, `upscale`, `depth map`, `magic mask` : 0 fichier moteur/rendu (hors voix « neural » TTS) | 4 | XL (processus séparés, GPU externe) |
| 6 | **Captions embarquées CEA-608/708 non lues** et « inclure les captions à l'import » non branché ; pas de traduction de captions ni doublage intégré (transcription et TTS existent, pas la chaîne). | `crates/engine/src/project_tools.rs:341` ; `settings/schema.rs:509` | 4 | M |
| 7 | **Audio de scrubbing non branché** (entendre l'audio en frottant la timeline, geste de base), + pitch maintenu en shuttle, waveforms à l'import : tous `wired: false`. | `settings/schema.rs:352` et voisins (53 préférences `wired: false` + 1 `pending` comptées dans le schéma) | 4 | S–M par lot |
| 8 | **XMP / métadonnées non écrites** : write XMP ID, marqueurs vers XMP, liaison clip-XMP, Content Credentials — tous non branchés. Gêne l'aller-retour avec Premiere/Bridge. | `settings/schema.rs` groupe `media.*` (`writeXmpId`, `writeClipMarkersToXmp`, `enableXmpLinking`, `validateContentCredentials`, `false`) | 3 | M |

### P2 — parité Resolve pro

| # | Manque | Preuve code | Impact | Effort |
|---|---|---|---|---|
| 9 | **Couleur nodale Resolve** : pas de graphe de nœuds, pas de qualifier 3D, pas de power windows, pas de roues HDR, pas de versions d'étalonnage ni galerie de stills/lightbox, pas d'OCIO/ACES (seule mention : compression de gamut ACES dans `crates/color/src/transform.rs:28`). La couleur actuelle est « Lumetri », pas « Resolve ». | recherches `node graph`, `qualifier`, `power window`, `OCIO`, `gallery`, `lightbox` : 0 fichier | 4 | XL |
| 10 | **RAW caméra limité à DNG/CinemaDNG** : pas de BRAW, RED R3D, ARRIRAW, Sony RAW. Resolve/Premiere les lisent nativement. | `crates/media/src/raw.rs:1` (DNG uniquement) ; extensions média `crates/media/src/lib.rs:358` sans braw/r3d/ari | 3 | XL (SDK propriétaires, licences à vérifier) |
| 11 | **Sorties cinéma/broadcast absentes** : pas de DCP, pas d'IMF, pas de master Dolby Vision (lecture des métadonnées DV seulement), pas de JPEG 2000. | recherches `DCP`, `IMF`, `j2k` : 0 ; DV en lecture `crates/media/src/lib.rs:171` | 3 | L |
| 12 | **Transmit / sortie vidéo externe absente** : préférence grisée « not available yet », vue multicam transmit « stored only » ; aucun DeckLink/AJA. | `settings/schema.rs:601` ; `crates/engine/src/multicam.rs:22` | 3 | L (matériel + pilotes) |
| 13 | **Plugins tiers absents** : pas d'OpenFX, pas de VST3/AU hébergés. L'écosystème d'effets pro ne peut pas entrer. | recherches `OpenFX/OFX`, `VST3` : 0 fichier moteur | 3 | XL (sandbox processus séparé) |
| 14 | **Immersive/VR approximatif** : transitions VR en approximations plates sur l'équirectangulaire ; pas de vrai pipeline 360/stéréo. | `crates/render/src/transitions.rs:19` ; `crates/project/src/vtransition.rs:295` | 2 | L |

### P3 — collaboration et flux d'équipe

| # | Manque | Preuve code | Impact | Effort |
|---|---|---|---|---|
| 15 | **Collaboration temps réel / projets partagés** dans FilmCraft : rien (la collab sandboxée YourCut existe côté Python, pas dans l'app Montage). Premiere Team Projects / Resolve Cloud en face. | recherche `collaborat`, `team project`, `shared project` : 0 fichier moteur | 3 | XL |
| 16 | **Dynamic Link vivant Effets/Audio** : seul le label de couleur existe, non branché ; pas d'aller-retour live Montage↔Effets↔Audio, pas de « render and replace ». | `settings/schema.rs:488` (`labels.defaults.dynamicLink`, `false`) ; `render and replace` : 0 | 3 | L |
| 17 | **Page Cut / source tape / sync bin** (montage rapide Resolve) et versions de timeline : absents. Confort, pas blocage, vu la richesse de la timeline classique. | recherches `source tape`, `sync bin`, `cut page` : 0 | 2 | M |
| 18 | **Import projet Resolve `.drp`** et export `.prproj` : interchange fort par ailleurs (AAF/EDL/FCPXML/OTIO), mais pas ces deux-là. | `crates/interchange/src/lib.rs:115,599` (prproj lecture seule) ; aucun `drp` | 2 | L |

## Ordre recommandé

1. **Prouver avant d'ajouter** (P0-3) : banc perf réel 4K + appareil Nlox —
   tout le reste se priorise sur des mesures, pas sur des impressions.
2. **Brancher les préférences mortes par lots** (P0-2 couleur d'affichage,
   P1-7 scrub audio/waveforms, P1-6 captions à l'import) : effort S–M,
   impact quotidien immédiat, aucun nouveau modèle de données.
3. **HEVC/AV1 encode partout** (P0-1), avec preuve d'export par plateforme.
4. **Recherche média IA + chaîne captions traduction/doublage** (P1-4, P1-6) :
   le différenciateur YourCut, moteurs séparés sous approbation.
5. **Couleur nodale** (P2-9) en chantier long, en commençant par
   qualifier + power windows sur le modèle d'effets existant.
6. Le reste (RAW propriétaires, DCP/IMF/Dolby, transmit, plugins,
   collaboration temps réel) seulement sur demande d'usage réel : effort
   XL, impact niche pour le créateur Shorts/YouTube d'aujourd'hui.

Cohérence roadmap : P0-3 = vague 6, P1-4/5/6 = vagues 7/9, P2-9 = vague 8
approfondie, P3 = vague 11 (`docs/roadmap-parite.md`). Rien ici ne contredit
la roadmap ; ce rapport la précise côté Montage avec les preuves code.

## Non vérifié (explicite)

- Aucun test relancé par cet audit (pas de `target/` local, compilation
  moteur lourde) : les 2 588 tests sont un comptage statique, pas un run.
- GUI réelle, fluidité de lecture, export long, appareil de Nlox : non
  vérifiés ici (voir progress.md pour les captures du 2026-12-21).
- Qualité visuelle comparée (stabilisation, optical flow, auto-reframe,
  étalonnage) face à Premiere/Resolve sur mêmes rushes : non mesurée.
- Les 53 préférences `wired: false` (+ 1 `pending`) sont comptées dans le schéma ; certaines
  peuvent être sans objet (parité d'affichage assumée par l'amont).
- Aucun code modifié, aucun commit, CI/release/installeurs non touchés.
