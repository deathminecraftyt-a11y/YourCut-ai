# YourCut AI by Quantum — objectifs et plan

Planification arrêtée avec Nlox le 2026-12-21, après inventaire des logiciels
et dépôts open source du montage vidéo (vérification web/GitHub, aucun code
tiers exécuté).

## Vision

Un logiciel de montage **complet, avec tout**, équivalent libre de
DaVinci Resolve Studio, **pensé d'abord pour les IA** : chaque action de
montage est un outil appelable par une IA, avec journal, annulation,
aperçus et QA automatique. YourCut devient un service de l'écosystème
Quantum, piloté via le **MCP Quantum unique** (outils `yourcut.*`, scopes
`quantum:yourcut:read|write`, guide IA obligatoire, approbation avant
écriture), comme Quantum AI, Wiki-AI et Quantum Search.

## Principe technique

**Décision de Nlox le 2026-12-21 : les Craft en premier, puis les autres
en rajout dessus, le tout modifié et intégré au style Quantum.**
La base de YourCut est donc le code permissif (Apache-2.0/MIT) de
**FilmCraft** (montage), **EffectCraft** (effets/motion) et **SoundCraft**
(audio), forké et modifié : interface Quantum, cerveau IA, projet JSON,
journal, outils MCP. Les logiciels GPL/AGPL (Kdenlive, Blender, Natron,
Ardour, OBS, OpenChatCut…) ne sont jamais copiés dans le code YourCut :
ils sont branchés en **moteurs séparés** par-dessus la base Craft.
Preuve de départ le 2026-12-21 : FilmCraft v0.21.1 Linux téléchargé et
exécuté sur la machine Muse, CLI headless fonctionnelle (748 commandes,
inspect JSON de la séquence démo, rendu d'image 960×540 en ~102 ms,
serveur MCP stdio intégré).

YourCut est un **orchestrateur sur base Craft** :

```text
IA / interface humaine Quantum
        │
MCP Quantum unique — outils yourcut.*
        │
Noyau YourCut
  ├─ document projet JSON versionné (source de vérité)
  ├─ journal d'opérations / annulation / snapshots
  ├─ validation, aperçus, QA automatique
  └─ planificateur de rendus (jobs)
        │
Processus moteurs séparés (chacun garde sa licence)
  ├─ MLT/melt : timeline et rendu principal
  ├─ FFmpeg/ffprobe : média, proxies, encodage, QA
  ├─ faster-whisper, PySceneDetect, auto-editor : analyse IA
  ├─ Kokoro / Pocket TTS : voix
  ├─ Blender, Natron : VFX, 3D, compositing
  ├─ Ardour : audio avancé
  ├─ Manim / Remotion (optionnel) : motion design
  └─ OBS / GStreamer : capture et direct
```

Règles : aucun outil shell/ffmpeg libre pour l'IA, paramètres typés et
validés, médias référencés par ID jamais par chemin libre, temps rationnel
(images et fractions), révision attendue obligatoire sur chaque écriture.

## Inventaire — moteurs retenus

### Cœur
| Moteur | Licence | Rôle |
|---|---|---|
| MLT + melt | LGPL-2.1 (modules GPL possibles) | Timeline multipiste, transitions, filtres, keyframes, rendu headless. Kdenlive/Shotcut servent d'interfaces humaines de référence via le format MLT XML. |
| FFmpeg/ffprobe | LGPL par défaut, GPL selon build | Décodage/encodage, filtres, loudness, sous-titres, miniatures, QA. Build distribué à contrôler (jamais `--enable-nonfree`). |
| OpenTimelineIO | Apache-2.0 | Échange de timelines (EDL, FCP XML, AAF) en import/export, pas format maître. |
| Auto-Editor | Unlicense | Premier montage automatique : silences, motion, jump cuts. |
| faster-whisper | MIT | Transcription et sous-titres mot à mot. |
| PySceneDetect | BSD-3 | Détection de plans. |
| Kokoro / Pocket TTS | Apache-2.0 / MIT + poids CC BY 4.0 | Voix prédéfinies / clonage autorisé (consentement obligatoire). |

### Modules spécialisés (processus séparés)
- **Blender** (GPL) : 3D, motion, compositing, tracking, masques, headless Python.
- **Natron** (GPL, maintenance lente) : compositing nodal type Fusion, OpenFX, OCIO.
- **Ardour** (GPL, binaires officiels payants, source gratuite) : mixage/mastering, loudness, LV2 ; son MCP opt-in (depuis 9.5) à tester.
- **Manim Community** (MIT) : animations explicatives.
- **Remotion** (licence propriétaire, pas open source : gratuit individu/équipe ≤3, payant au-delà) : motion design React, **module optionnel seulement**, jamais dépendance du cœur.
- **OBS + obs-websocket** (GPL) : capture, scènes, direct pilotés par IA.
- **GStreamer/GES** (LGPL) : capture/WebRTC ; moteur timeline seulement si MLT bloque.
- **mpv/libplacebo** : aperçu GPU, HDR.
- **OpenColorIO** (BSD-3) / **OpenImageIO** (Apache-2.0) : couleur pro ACES/LUT, images EXR/DPX.
- Plus tard, GPU externe : SAM 2 (Apache-2.0, détourage vidéo), rembg (MIT),
  Real-ESRGAN (BSD-3, upscale), RIFE (MIT, interpolation), Demucs (MIT,
  séparation audio), Wan 2.2 (Apache-2.0, génération vidéo), WhisperX
  (BSD-2, diarisation).

### Suite Craft / ArtCraft (rappelée par Nlox le 2026-12-21, vérifiée)
Les **Crafting Apps** de l'équipe ArtCraft (github.com/storytold, site
getartcraft.com) recopient la suite Adobe en open source, en Rust pur,
licences **MIT ou Apache-2.0** (permissives : réutilisation possible dans
YourCut avec attribution, contrairement aux moteurs GPL/AGPL). État alpha,
très actif (pushs quotidiens en décembre 2026) :
- **FilmCraft** (Apache-2.0, ~20 000 étoiles, v0.21.1 le 2026-12-07) :
  copie de Premiere Pro, timeline multipiste, étalonnage type Lumetri,
  ~90 effets, codecs H.264/HEVC/ProRes propres sans FFmpeg, natif
  Windows/macOS/Linux + navigateur WebAssembly. Prêt pour le travail réel
  estimé ~50-60 % par l'équipe. **Protocole de contrôle + pont MCP natifs**
  (`filmcraft --control`, token, `filmcraft-cli mcp`) : pensé pour les agents.
- **EffectCraft** (Apache-2.0, ~10 000 étoiles) : copie d'After Effects,
  motion design et compositing, même protocole de contrôle.
- **SoundCraft** (Apache-2.0, ~4 900 étoiles) : DAW copie Pro Tools.
- PhotoCraft (Photoshop), VectorCraft (Illustrator), LightCraft
  (Lightroom), DesignCraft (InDesign), PdfCraft, WordCraft, GridCraft,
  DeckCraft, CADCraft, FigCraft, AniCraft, TextureCraft, etc.
Risques : alpha jeune, parité Adobe incomplète, questions juridiques
possibles sur la copie d'interface Adobe (aucune action publique connue au
2026-12-21), projets Premiere .prproj non lus. Décision : **FilmCraft entre
dans le benchmark de phase 0 en candidat prioritaire** (licence permissive +
MCP natif + Rust), EffectCraft/SoundCraft comme modules motion/audio
candidats face à Blender/Ardour.

### Références, sans intégrer leur code
- **OpenChatCut** et **Pireel** (AGPL-3.0) : références fonctionnelles
  d'éditeur IA + MCP ; leur code ne peut pas entrer dans YourCut sous la
  licence anti-vente.
- **OpenShot 4.1+** (GPL) : seul NLE avec CLI officielle pensée pour les
  agents IA, expérimentale. **Benchmark à faire** contre MLT/melt sur une
  même vidéo Shorts avant de verrouiller l'architecture.
- MCP vidéo existants (kinocut Apache-2.0, ffmpeg-mcp MIT…) : idées de
  garde-fous, aucun assez mature pour être le cœur.

### Écartés
Olive (dormant, alpha), Pitivi (aucune release depuis 2023), Flowblade
(Linux seul, redondant MLT), Cinelerra-GG, Avidemux, Audacity 4 pour
l'automatisation (macros/script pipe retirés), LosslessCut comme moteur
(FFmpeg direct préférable), ClipsAI/auto-subtitle/Chatterbox comme
dépendances (maintenance faible ou arrêtée ; idées seulement).

## Modules du logiciel complet

1. **Média** : import, probe, proxies, vignettes, formes d'onde, métadonnées,
   détection de plans/silences, transcription, bibliothèque d'assets libres.
2. **Montage** : timeline multipiste, coupes, trim, ripple/roll/slip/slide,
   transitions, titres, sous-titres animés, keyframes, masques, vitesse,
   stabilisation, recadrage intelligent 9:16/1:1/16:9, zones sûres.
3. **Couleurs** : étalonnage, LUT, scopes, OpenColorIO/ACES, HDR.
4. **Effets / Fusion** : compositing nodal (Natron/Blender), tracking,
   détourage, fond vert, VFX, 3D.
5. **Audio / Fairlight** : mixage, ducking, loudness LUFS, nettoyage voix,
   séparation stems, effets LV2, voix IA, musique/SFX.
6. **Motion design** : templates, captions animées, Manim, Remotion optionnel.
7. **IA** : premier montage automatique, sélection de clips, B-roll,
   génération image/vidéo (GPU externe), upscale, restauration, traduction
   et doublage, résumé de rushes.
8. **Export / publication** : presets YouTube/Shorts/TikTok/Reels, rendu en
   file de jobs, QA automatique, publication approuvée par l'utilisateur.
9. **Direct / capture** : OBS, caméra/micro, scènes, enregistrement.
10. **Collaboration** : versions, snapshots, commentaires, interchange
    OTIO/EDL/FCP XML, import Kdenlive/Shotcut/OpenShot.
11. **Interface humaine** : timeline visuelle style Quantum (bleu royal,
    blanc/noir), tablette/téléphone d'abord, même JSON que l'IA.

## Outils MCP `yourcut.*` (dans le MCP Quantum unique)

Lecture (`quantum:yourcut:read`) : `project_list`, `project_get`,
`timeline_get`, `asset_list`, `asset_probe`, `effect_catalog`,
`transition_catalog`, `history_list`, `render_status`, `qa_report`,
`preview_frame`, `preview_contact_sheet`, `audio_waveform`, `captions_get`.

Écriture (`quantum:yourcut:write`, approbation du plan exact + hash, comme
les autres services Quantum) : `project_create`, `asset_import`,
`plan_preview`, `timeline_apply_operations` (lot atomique avec diff et
idempotence), `clip_split/trim/move`, `transition_set`, `effect_add/update`,
`keyframe_set`, `audio_mix_update`, `captions_update`, `color_update`,
`voice_generate`, `render_create`, `export_interchange`,
`history_undo/redo`, `project_snapshot`.

Flux : l'IA lit, prépare un plan, `plan_preview` montre diff + images
avant/après, l'utilisateur approuve, l'écriture vérifie hash et révision,
tout est journalisé. Rendu local par défaut (médias chez l'utilisateur),
rendu serveur seulement en opt-in par projet.

## Phases et preuves exigées

0. **Validation base Craft** : FilmCraft/EffectCraft/SoundCraft installés,
   CLI et MCP testés, même vidéo Shorts montée via FilmCraft, export et QA
   vérifiés. (MLT/OpenShot restent des moteurs de secours comparés si
   FilmCraft bloque.)
1. **Fork et noyau** : code Craft repris dans YourCut avec notices,
   interface Quantum, JSON YourCut versionné, opérations, journal,
   undo/redo, validation, tests.
2. **MVP IA** : import, coupes, transitions, titres, sous-titres
   (faster-whisper), musique/voix (Kokoro), ducking, export 9:16, QA
   automatique. **Preuve : une vraie vidéo Shorts montée de bout en bout
   par l'IA, vérifiée visuellement.**
3. **MCP Quantum** : outils read, plan_preview, écriture approuvée, jobs de
   rendu, guide IA mis à jour, scopes `quantum:yourcut:*`.
4. **Audio + couleurs** : mixage, loudness, LV2/Ardour, LUT, OCIO, scopes.
5. **Effets + motion** : Blender/Natron, Manim, templates, détourage SAM 2.
6. **Interface humaine** : timeline Quantum tablette/téléphone, aperçus live.
7. **Complet** : interchange OTIO, direct OBS, génération IA GPU externe,
   collaboration, installeurs, notices de licences module par module.

Aucune phase n'est « terminée » sans preuve réelle : rendu vérifié
(ffprobe + images extraites + écoute/niveaux), tests verts, limites dites.

## Licence et risques

- Licence YourCut permanente sans vente (source-available, pas OSI) :
  utilisation et monétisation des vidéos libres, modification et
  redistribution gratuite avec mention dans le logiciel seulement, vente
  interdite pour toujours même après modification ou réutilisation du code.
  Voir `LICENSE` et `NOTICE`.
- Moteurs GPL/AGPL : processus séparés uniquement, aucun code copié ou lié
  dans le noyau. Scripts Blender/Natron distribués sous licence compatible.
- Remotion optionnel avec avertissement de licence selon l'organisation.
- Nom « YourCut AI by Quantum » : risque de marque YourCut/YouCut accepté
  pour le projet, à réévaluer avant store ou commercialisation du logiciel.
- Natron et Ardour absents de la machine Muse au 2026-12-20 : à installer
  et prouver avant de les annoncer. Kdenlive, melt, FFmpeg, Blender présents.
