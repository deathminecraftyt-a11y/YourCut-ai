# Parité Couleur / Export — YourCut (FilmCraft) vs DaVinci Resolve

Agent 4/5, 2026-12-21, HEAD `c1b67d3`. Skill lu : `design-premium`.
Zone respectée : ce rapport seul (`docs/parite/couleur-export.md`), aucun
commit, CI/release non touchées, aucun code exécuté ni GUI lancée —
lecture de code et recherches d'absence dans le dépôt uniquement.
Chaque affirmation d'état cite le fichier qui la prouve ; les absences
sont prouvées par recherche plein texte (périmètre indiqué) ou par un
enum fermé qui énumère tout ce qui existe. Ce qui n'a pas été lancé
est dit non vérifié.

Échelle d'effort reprise de `docs/roadmap-parite.md` : S = un agent,
quelques heures · M = un agent, 1–3 jours · L = plusieurs agents
coordonnés, ~1 semaine · XL = chantier multi-vagues. Estimations
relatives pour agents IA en zones exclusives, pas des dates.

Note de vocabulaire : « Lumetri » est le nom Premiere ; dans le code,
l'effet s'appelle en interne `lumetri` et s'affiche « Color Grading »
(`craft/filmcraft/crates/project/src/effect.rs:1268`). La comparaison
ci-dessous est fonctionnelle (ce qu'un étalonneur fait dans la page
Color de Resolve), pas une copie d'interface.

## Verdict en une phrase

Le socle couleur/export hérité de FilmCraft est déjà large — panneau
d'étalonnage complet type Lumetri, LUT `.cube`/`.3dl`, scopes réels,
gestion couleur log/HDR, ~50 presets d'export et codecs pro
(ProRes/DNxHR/MXF/EXR/DPX) — donc la vague 8 de la roadmap
(« scopes, LUT ») est en grande partie **déjà codée** ; les vrais
fossés vs Resolve sont (1) l'absence de **graphe de nœuds** et de
l'organisation d'étalonnage Resolve (versions, galerie, groupes,
timeline), (2) **OCIO/ACES absent du pipeline FilmCraft** alors qu'il
existe déjà dans EffectCraft, (3) les outils Resolve signature
(qualifier 3D, Power Windows intégrées, roues log/HDR, Color Warper,
false color), (4) la livraison (upload direct, DCP/IMF, Dolby Vision,
métadonnées HDR réelles), et (5) le plus urgent pour YourCut :
**l'IA n'a presque accès à rien de tout ça** via le MCP.

## État prouvé dans le code

### Étalonnage (panneau Color Grading)

- **Sections complètes** : Basic Correction (Input LUT, température,
  teinte, saturation, exposition, contraste, hautes/basses lumières,
  blancs, noirs, HDR White/Specular en séquence HDR), Creative (look
  procédural + Look LUT + intensité, faded film, sharpen, vibrance),
  Curves (RGB + luma, et 5 courbes hue : Hue vs Sat/Hue/Luma, Luma vs
  Sat, Sat vs Sat, HDR Range), Color Wheels & Match (roues
  ombres/médiums/hautes lumières + luminance), HSL Secondary (clé
  teinte/plage, saturation min, luma min/max, soften, show mask,
  denoise/blur, correction temp/teinte/sat/hue shift), Vignette :
  `craft/filmcraft/crates/ui-egui/src/panels/lumetri.rs:1-6,102-240`,
  paramètres dans `crates/project/src/effect.rs:664-740`.
- **Color Match** : vue comparaison, timecode de référence, case
  « Face Detection (protect skin tones) », commande
  `lumetri.applyMatch` : `panels/lumetri.rs:586-624`,
  `crates/engine/src/color.rs:518-569`.
- **Presets d'étalonnage** intégrés en 4 dossiers (Cinematic, Film
  Emulation, Monochrome, Technical) avec vignettes rendues par le
  moteur : `crates/render/src/lumetri_presets.rs:1-8,54-55` ;
  commandes `lumetri.presets/applyPreset/presetThumbnails`
  (`crates/engine/src/color.rs:48-55`).
- **Portée** : effet par clip, clip maître (« Master · … »,
  `panels/lumetri.rs:74,88`) et calques d'ajustement qui étalonnent le
  composite en dessous (`crates/render/src/adjustment_tests.rs:1,99`).
- **Masques d'effet** ellipse/rectangle/polygone/bézier, modes
  add/subtract/intersect/lighten/darken/difference, feather, opacity,
  expansion, inversion, **tracking** position/rotation/échelle :
  `crates/engine/src/masks.rs:1-10,41-64,650-790`. C'est l'équivalent
  fonctionnel brut des Power Windows, mais hors du panneau couleur.

### LUT

- **Formats** : `.cube` (1D, 3D, shaper 1D + cube, DOMAIN_MIN/MAX) et
  Autodesk `.3dl`, parse + écriture, interpolation tétraédrique :
  `crates/color/src/lut.rs:1-14,165-184`. Enum fermé `LutFormat`
  = {Cube, ThreeDl} seulement.
- **Bibliothèque projet** : `lut.import/list/remove/export`,
  références `lib:<id>` / `builtin:<id>`, cache par contenu :
  `crates/engine/src/color.rs:57-60`, `crates/render/src/luts.rs:1-14`.
- **LUT intégrées** : conversions log caméra → Rec.709 générées depuis
  les courbes publiées (test : au moins 9) + looks créatifs
  procéduraux : `crates/render/src/luts.rs:33-55,164-176`.
- **Export du grade en `.cube`** (taille 33 par défaut) :
  `lumetri.exportCube`, `crates/engine/src/color.rs:75,177-179`.
- **Sélecteur UI** Input LUT / Look LUT avec parcours fichier filtré
  `cube,3dl` : `panels/lumetri.rs:321-389`.

### Gestion couleur / HDR

- **19 espaces source** (Rec.709, sRGB, Rec.2020, P3-D65, Rec.2100
  PQ/HLG, S-Log3 ×2, V-Log, Canon Log 2/3, LogC3, LogC4, Apple Log,
  D-Log, F-Log, F-Log2, F-Log2 C, Linear 709) via Interpret Footage :
  `crates/color/src/spaces.rs:148-203`.
- **10 courbes log caméra** implémentées depuis les specs fabricants :
  `crates/color/src/log.rs:26-63`.
- **3 espaces de travail séquence** : Rec.709, Rec.2100 PQ, Rec.2100
  HLG, + wide gamut, tone mapping auto, conversion HLG→SDR en 2
  méthodes (OOTF BT.2100, BT.2446 méthode A) :
  `crates/color/src/spaces.rs:321-415`.
- **Signal d'étalonnage HDR** normalisé au HDR White, spéculaires
  au-dessus de 1 qui traversent sans clipper :
  `crates/color/src/grade.rs:1-22`.
- **Métadonnées HDR lues** (ST 2086, MaxCLL/MaxFALL depuis MP4/MOV/
  Matroska) : `crates/color/src/lib.rs:28-53`.
- **RAW** : développement CinemaDNG/DNG (balance des blancs,
  exposition, qualité de décodage, espace de sortie) :
  `crates/media/src/raw.rs:1-10`, crate `crates/dng/`.

### Scopes

- **5 scopes** : waveform (RGB/Luma/YC/YC no Chroma), parade
  (RGB/YUV/RGB-White), histogramme 256 bins R/G/B/Y, vectorscope YUV
  (cibles barres 75/100 %, ligne teinte peau) et HLS :
  `crates/scopes/src/lib.rs:1-17,46-273`.
- **HDR** : axe PQ en cd/m², échelles 8 bit / Float / HDR, clamp
  signal, luminosité de trace, espaces BT.601/709/2020 :
  `crates/scopes/src/lib.rs:148-248,377-391`,
  `crates/ui-egui/src/panels/scopes.rs:1-15`.
- **Calcul hors thread UI** (scope worker, ne bloque pas la lecture) :
  `panels/scopes.rs:4-6`.
- **Résumé numérique pour agents** (`scopes.read` : stats par canal,
  pics, colonnes de traces) : `crates/scopes/src/summary.rs:1-2`,
  `crates/engine/src/scopes.rs:44-98`. Pensé pour l'IA — mais voir
  le fossé MCP ci-dessous.

### Export / codecs / presets

- **23 formats** (enum fermé `Format`) : H.264, H.265/HEVC, AV1,
  ProRes, DNxHR, APV, Motion-JPEG, non compressé, séquences
  PNG/TIFF/BMP/JPEG/Targa/DPX/OpenEXR, GIF, WAV, AIFF, AAC, MP3,
  FLAC, MXF OP1a, MXF OP-Atom : `crates/export/src/format.rs:9-263`.
- **~50 presets intégrés** (48 définitions + 2 AV1 si l'encodeur est
  disponible) : Match Source adaptatif, YouTube/Vimeo 1080p/4K,
  TikTok/Reels/Shorts 9:16 avec loudness −14 LUFS, ProRes
  Proxy→4444 XQ (+alpha), DNxHR LB/SQ/HQ, H.264 High 10 master/intra,
  non compressé UYVY/v210/RGB, APV 422-10/12, MXF OP1a/OP-Atom,
  séquences d'images, GIF, audio seul :
  `crates/export/src/presets.rs:145-291`.
- **Presets utilisateur** : sauvegarde, suppression, favoris,
  import/export fichier JSON versionné :
  `crates/engine/src/export_tools.rs:1-21,41-58`.
- **File de rendu** : ajout, réordonnancement, annulation, retry,
  start/stop, progression + ETA : `panels/export_mode/queue.rs:29-85`.
- **Réglages fins** : CBR/VBR 1 et 2 passes/CRF/CQP, profils H.264
  jusqu'à High 10, multiplexer MP4/MOV/MKV, alpha (straight/
  premultiplied), field order, overlays image/nom/timecode, video
  limiter, loudness normalisée, métadonnées titre/créateur/©,
  sous-titres : `crates/export/src/settings.rs:14-583`,
  `crates/export/src/lib.rs:1-13`.
- **Audio** : AAC/PCM/MP3/FLAC, mono/stéréo/5.1, PCM 16/24/32 bit et
  float32 : `settings.rs:301-360` (enum fermé `AudioCodec`).
- **Encodage matériel** H.264 (VideoToolbox/NVENC) en opt-in, GPU
  rendering opt-in, rendu parallèle par lots, sortie déterministe
  octet pour octet en logiciel : `settings.rs:80-106`,
  `crates/export/src/job.rs:1-60`.
- **Couche YourCut** : 7 presets de livraison fermés et versionnés
  (YouTube 1080p/4K, Shorts, TikTok, Reels, Master ProRes 422 HQ,
  aperçu rapide), fps séquence conservé, QA obligatoire, aucun
  filigrane : `yourcut/export/presets.py:1-14` et le catalogue.

## Manques prouvés (vs DaVinci Resolve)

Méthode absence : recherche plein texte insensible à la casse dans
`craft/filmcraft/crates` + `yourcut` (`.rs`/`.py`), ou enum fermé.
« 0 occurrence » = le terme n'existe nulle part dans ce périmètre.

### 1. Organisation d'étalonnage Resolve — absent en bloc

- **Graphe de nœuds** : 0 occurrence de « node graph / serial node /
  parallel node / layer node / outside node / splitter / combiner »
  dans engine/project/render/panneau couleur. Le modèle est un effet
  unique empilable + calque d'ajustement, pas des nœuds
  série/parallèle/couche avec clés et mixeurs.
- **Versions de grade, galerie de stills, groupes pré/post-clip,
  étalonnage timeline, color trace, nœuds partagés, remote grading** :
  0 occurrence de « gallery / still store / grab still / group pre /
  group post / timeline grade / color trace / remote grade ».
  Resolve organise tout le travail d'étalonnage là-dessus ; ici,
  rien pour comparer deux grades d'un même plan autrement que le
  Color Match ponctuel.
- Conséquence : pas de « shot matching » systématique entre plans
  d'une scène, pas de grade de groupe (ex. tout un tournage log →
  correction commune puis retouche par plan).

### 2. OCIO / ACES — absent de FilmCraft, présent dans EffectCraft

- **0 occurrence** de « OCIO » et « OpenColorIO » dans tout
  `craft/filmcraft/crates` + `yourcut` ; « ACES » : 1 seule, un
  commentaire sur la compression de gamut de référence ACES
  (`crates/color/src/transform.rs:28`). Pas d'espace de travail
  ACES2065-1/ACEScg/ACEScct (les 3 `WorkingSpace` sont Rec.709 et
  Rec.2100 PQ/HLG, `spaces.rs:323-331`), pas de config `.ocio`, pas
  de vues ACES, pas de RCM type Resolve.
- **Pourtant le code existe dans le dépôt** : EffectCraft a 5 effets
  OCIO (CDL / Color Space / Display / File / Look Transform), config
  minimale intégrée ACES2065-1/AP0, ACEScg/ACEScct/AP1, adaptation
  Bradford, lecture `.ocio` personnalisée, formats `.csp`, `.spi1d/
  3d`, `.spimtx`, ASC `.cc/.ccc/.cdl` :
  `craft/effectcraft/crates/effects/src/ocio.rs:1-25`. Le fossé est
  un **branchement** (extraire/partager), pas une invention.
- **CDL/DCTL/.csp dans FilmCraft** : 0 occurrence de `cdl|dctl|csp|
  spi3d|spi1d|ccc` dans color/engine-color/render-luts. Pas
  d'échange ASC CDL avec un étalonneur ou un plateau, pas de DCTL.

### 3. Outils couleur signature Resolve

- **Qualifier** : 0 occurrence. Le HSL Secondary en tient lieu mais
  limité aux curseurs du panneau (centre/plage de teinte, saturation
  min, luma min/max, soften, denoise/blur) : pas de pipette de
  sélection dans le panneau, pas de qualifier 3D, pas de mode
  luminance seule, pas de clean black/white ni de matte finesse
  (erode/dilate) au-delà de denoise/blur
  (`panels/lumetri.rs:200-234`).
- **Power Windows** : 0 occurrence du terme ; les masques d'effet
  trackés existent (voir plus haut) mais ne sont ni dans le panneau
  couleur, ni combinables avec un qualifier dans un même nœud, ni
  dotés des formes Resolve (cercle/linéaire/gradient/polygone avec
  feather intérieur/extérieur séparés).
- **Roues** : seulement ombres/médiums/hautes lumières. Pas de roue
  Offset, pas de **roues log** (shadow/midtone/highlight/offset en
  domaine log), pas de **palette HDR** Resolve (zones
  dark/black/shadow/light/highlight/specular), pas de contraste/
  pivot, color boost, midtone detail, color density/separation :
  0 occurrence de « log wheel / hdr wheel / HDR palette / color
  warper / color boost / midtone detail » dans project/render/
  panneau. **Color Warper** absent.
- **Courbes** : 5 courbes hue présentes ; manque **Sat vs Lum**
  (Resolve en a 6) et les courbes YRGB éditables par canal au-delà
  de RGB+luma.
- **Effets Resolve Studio** : 0 occurrence de « magic mask / depth
  map / face refinement / relight / halation / super scale / speed
  warp ». Film grain et noise reduction existent comme effets
  génériques (6 et 8 occurrences), pas comme outils d'étalonnage
  intégrés (grain/halation en fin de chaîne).
- **Color checker / shot match automatique** : 0 occurrence de
  « color checker / shot match ». Le Color Match manuel existe,
  pas l'étalonnage sur mire (X-Rite) ni le match multi-plans.

### 4. Scopes et monitoring

- **False color et zebra** : 0 occurrence dans tout le périmètre.
  Resolve les a en overlay viewer ; ici les modes d'affichage
  moniteur sont composite/alpha/R/G/B/waveform/comparison
  (`panels/monitor_view.rs:62-70`), aucun overlay d'exposition.
- **Scope CIE** (1931 xy / 1976 uv, gamut) : absent des 5
  `ScopeKind` (`crates/scopes/src/lib.rs:49-60`).
- **Monitoring externe** : 0 occurrence de « clean feed / decklink /
  ultrastudio / video monitoring / display lut / monitor lut / icc
  profile ». Pas de sortie vidéo dédiée, pas de LUT d'affichage ni
  de profil d'écran : l'étalonnage se fait sur l'écran de l'OS sans
  calibration gérée par l'app — écart pro majeur, mais matériel.

### 5. Export / livraison

- **Upload direct** : la colonne Destinations est codée en dur avec
  **une seule destination « Media File »**
  (`panels/export_mode/queue.rs:16-27`) ; 0 occurrence de
  youtube/vimeo/tiktok/frame.io/dropbox/upload dans le mode export
  et `export_tools.rs`. Resolve publie directement ; ici tout passe
  par fichier + publication manuelle/approuvée (cohérent avec la
  règle YourCut « rien publié sans accord », mais l'étape
  d'upload préparée manque).
- **Codecs absents** (enum `Format` fermé, 23 formats) : pas de
  VP9/WebM, MPEG-2/XDCAM, JPEG 2000, **DCP**, **IMF**, CineForm,
  Grass Valley HQX, HAP/NotchLC, AVCHD. Audio (enum fermé) : pas
  d'AC-3/E-AC-3, DTS, Opus ; canaux limités à 1/2/6 (pas de 7.1,
  pas de stems multi-pistes type Resolve : `settings.rs:320`).
- **HEVC/AV1 conditionnels** : disponibles seulement si un encodeur
  est enregistré/probé (`available()`, `crates/export/src/
  registry.rs:381`), VBR 2 passes refusé pour HEVC et AV1
  (`format.rs:585-595`), presets AV1 ajoutés seulement si disponible
  (`presets.rs:288-291`). Sur une machine sans encodeur HEVC/AV1,
  ces formats disparaissent — à prouver machine par machine.
- **HDR d'export partiel** : HDR réel seulement en HEVC Main 10 si
  la sonde encodeur le confirme, sinon tone-mapping SDR ; H.264 et
  ProRes d'une séquence HDR sont tone-mappés SDR
  (`format.rs:17-18,321`). Métadonnées HDR10 écrites **fixes** :
  mastering BT.2020/D65 1000/0,0001 cd/m², **MaxCLL/MaxFALL = 0
  (inconnu)** (`format.rs:450-469`) — Resolve mesure et écrit les
  vraies valeurs, et gère Dolby Vision.
- **Dolby Vision** : métadonnées non appliquées, profil 5 (sans
  couche de base montrable) **refusé à l'import**
  (`crates/engine/src/dolby_vision.rs:1-13`). Aucun encodage DV.
- **RAW caméra propriétaires** : seul CinemaDNG/DNG est développé
  (`crates/media/src/raw.rs:1-10`) ; pas de BRAW, REDCODE, ARRIRAW,
  ProRes RAW, N-RAW, X-OCN dans les crates codecs/media/dng. Resolve
  (Blackmagic) lit BRAW nativement — écart structurel, formats
  fermés/licenciés.
- **Cache de rendu / proxies** : 0 occurrence de « render cache /
  smart cache / proxy mode / optimized media / render in place ».
  Pas de cache d'étalonnage ni de médias optimisés pour le 4K/8K.
- **Presets YourCut étroits** : la couche IA ne connaît que 7 presets
  fermés (`yourcut/export/presets.py`) contre ~50 dans Craft, et
  aucun preset HDR, vertical 4K, AV1/HEVC, séquence d'images ou
  master DNxHR côté YourCut.

### 6. Le fossé IA (spécifique YourCut, le plus rentable)

- `yourcut.color_update` ne mappe que **`lumetri.setSection`**, avec
  la mention explicite « aucun preset partagé, aucun export .cube
  ici » (`yourcut/core/semantic.toml:196-203`). L'IA ne peut ni
  appliquer un preset d'étalonnage, ni importer/appliquer une LUT,
  ni régler les paramètres fins autrement que par sections, ni
  lancer un Color Match.
- **`scopes.read`, `lut.*`, `export.presets.*`, `color.spaces`,
  `media.colorInfo` existent dans le moteur mais sont absents de
  `yourcut/core/semantic.toml`** (0 occurrence) : l'IA étalonne donc
  **à l'aveugle**, alors que le résumé numérique de scopes a été
  conçu pour elle (`crates/scopes/src/summary.rs:1`).
- `yourcut.render_create` mappe `file.exportMedia` + file d'export,
  jamais `export.quick` (`semantic.toml:359-370`) : correct côté
  sécurité, mais l'IA ne peut ni lister les presets réels, ni lire
  la file, ni récupérer un rapport loudness/QA structuré par ce
  canal.

## Lecture design-premium (skill `design-premium`)

- **Feedback et annulation (règle 1)** : la file d'export montre
  statut, progression, ETA, échec avec part atteinte, retry/cancel
  (`queue.rs:29-85`) — bon. Manque prouvé côté couleur : aucun
  avant/après permanent ni historique de versions du grade (voir
  §1), donc pas d'annulation visuelle d'un étalonnage au-delà de
  l'undo global.
- **Pires moments (règle 7)** : destinations réduites à « Media
  File » codé en dur, HEVC/AV1 qui disparaissent selon la machine,
  Dolby Vision profil 5 refusé : ce sont les écrans d'échec à
  soigner (expliquer pourquoi, proposer l'alternative gratuite,
  ne pas perdre le travail) avant d'ajouter des codecs.
- **Cohérence (règle 5)** : deux catalogues de presets coexistent
  (7 YourCut vs ~50 Craft) avec des noms voisins mais pas identiques
  (« YourCut YouTube 1080p » vs « YouTube 1080p Full HD ») — un seul
  langage de presets, tokens partagés, sinon l'utilisateur voit
  deux apps.
- **Goût prouvé par comparaison (règle 8)** : les vignettes de
  presets d'étalonnage rendues par le moteur
  (`lumetri_presets.rs:1-8`) sont le bon modèle ; l'étendre aux LUT
  (galerie de looks sur le plan courant) plutôt qu'une liste de noms.

## Ordre recommandé (impact ÷ effort, dépendances d'abord)

| # | Chantier | Effort | Impact | Preuve de sortie |
|---|---|---|---|---|
| 1 | **Brancher l'IA sur l'existant** : exposer `scopes.read`, `lut.list/import`, `lumetri.presets/applyPreset`, `export.presets.list`, lecture de file dans `semantic.toml` (plan approuvé, journal) ; élargir `color_update` aux paramètres fins | S–M | 5 | Une IA étalonne un plan réel, lit les scopes avant/après en chiffres, exporte avec un preset nommé, diff approuvé |
| 2 | **Prouver la GUI couleur/export** (vague 6 roadmap) : captures panneau, scopes sur clip réel, export de chaque famille de preset, HEVC/AV1 sur la machine cible | S | 5 | Captures datées + fichiers ffprobe par famille, absences dites |
| 3 | **False color + zebra** en overlay moniteur, scope CIE | S–M | 4 | Overlay sur clip réel, seuils réglables, valeurs cohérentes avec waveform |
| 4 | **Versions de grade + galerie de stills** (comparer, appliquer, exporter .cube depuis un still) | M | 4 | Deux versions d'un plan comparées en split, still réappliqué à un autre plan |
| 5 | **Qualifier pipette + matte finesse** (clean black/white, erode/dilate) et Power Windows dans le panneau couleur (masques existants) | M | 4 | Sélection peau/ciel propre en show-mask, fenêtre trackée depuis le panneau |
| 6 | **OCIO/ACES branché** : extraire le moteur OCIO d'EffectCraft en crate partagée, espaces de travail ACEScct/ACEScg, config `.ocio`, CDL import/export | L | 4 | Clip log converti en ACEScct, export Rec.709 sans dérive mesurée (scopes.read), CDL aller-retour |
| 7 | **Roues log + Offset + palette HDR + courbe Sat vs Lum** | M | 3 | Étalonnage log/HDR réel avant/après mesuré |
| 8 | **Métadonnées HDR mesurées** (MaxCLL/MaxFALL réels, mastering réglable) + preset HDR HEVC/AV1 côté YourCut | M | 3 | Export HDR ffprobe avec valeurs mesurées, pas 0 |
| 9 | **Nœuds série/parallèle** (modèle de données + UI) puis groupes pré/post et timeline | XL | 4 | Grade en 3 nœuds + groupe appliqué à une scène réelle |
| 10 | **Livraison** : destinations préparées (YouTube/TikTok/Reels en file approuvée, jamais publiées sans accord), stems audio, 7.1 | M–L | 3 | Job préparé de bout en bout, publication toujours sur accord explicite |
| 11 | DCP/IMF, VP9/WebM, AC-3/Opus, cache de rendu/proxies, monitoring externe, RAW propriétaires | L–XL | 2 | À ne lancer que sur demande d'usage réel prouvé |

Logique d'ordre : 1–2 ne créent presque pas de code, ils rendent
utilisable et prouvé ce qui existe déjà (c'est le différenciateur
YourCut : IA d'abord, sous approbation). 3–5 sont les gestes
quotidiens d'étalonneur les moins chers. 6 réutilise EffectCraft au
lieu de réinventer OCIO. 9 est le vrai chantier Resolve, à ne pas
commencer avant que 4 (versions/galerie) ait prouvé le besoin.
11 est du confort pro ou du matériel : hors priorité tant qu'aucun
usage réel ne le réclame. Aucun chantier ne doit contourner le flux
plan → diff → approbation → journal → annulation.

## Non vérifié (honnête)

- Aucune GUI lancée, aucun export produit, aucun scope regardé sur un
  clip réel pendant cet audit : tout l'état ci-dessus est du code lu,
  pas du comportement prouvé. La roadmap vague 8 (scopes/LUT/OCIO
  « à faire ») est contredite par le code pour scopes et LUT —
  soit la roadmap est périmée, soit la GUI n'a jamais été prouvée ;
  le chantier 2 tranche.
- Disponibilité réelle HEVC/AV1/HDR et encodage matériel sur les
  machines de Nlox : non testée (sondes `available()` /
  `hdr_available()` non exécutées).
- Fidélité colorimétrique (dérives log→709, tone mapping, LUT
  tétraédrique vs Resolve) : non mesurée ; les formules citent leurs
  sources mais aucun aller-retour chiffré n'a été fait ici.
- Performances scopes/étalonnage en lecture 4K, comportement sur
  tablette/téléphone, rendu clair/sombre du panneau : non vérifiés.
- Les absences « 0 occurrence » prouvent que le terme n'existe pas
  dans le périmètre cherché, pas qu'aucun équivalent sous un autre
  nom n'existe ; les équivalents trouvés (masques ≈ Power Windows,
  HSL Secondary ≈ qualifier) sont signalés comme tels.
