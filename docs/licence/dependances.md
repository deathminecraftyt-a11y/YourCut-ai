# Dépendances tierces YourCut — notices, copyleft, codecs, modèles

> Rapport d'audit technique du 2026-12-21 (agent 4/5, volet dépendances).
> **Ce n'est pas un avis juridique définitif** : faits lus dans le dépôt,
> écarts constatés et questions à faire trancher par un juriste avant
> distribution publique. Aucun commit, CI non touchée.

## 0. Périmètre lu et méthode

Lus intégralement ou par sections ciblées : `THIRD-PARTY.md` (2 842 lignes,
en-tête + résumé + inventaires), les 3 `craft/*/deny.toml`,
`scripts/licences.sh`, `LICENSES/README.md` et l'arbre `LICENSES/`
(Apache-2.0, 3× MIT Craft, 5× OFL, notices/attributions Craft copiées),
`NOTICE` racine, `craft/*/NOTICE` et `craft/*/ATTRIBUTION.md`
(comparés par `cmp`/`diff` aux copies `LICENSES/craft/`), les en-têtes des
5 textes OFL, le registre de modèles
`craft/effectcraft/crates/segment/src/lib.rs`, les README des moteurs
`yourcut/engines/{ffmpeg,mlt,blender,obs,scenes,voice}/`,
`yourcut/captions/{README.md,requirements-lock.txt}`, les scripts de
packaging (tarball Linux, DMG macOS, installeur Windows, nfpm/Flatpak).
Vérifications par `git ls-files` (fichiers réellement versionnés :
polices, poids de modèles, licences) et recherches ciblées (codecs,
crates `-sys`, moteurs). Non vérifié : contenu licence de chaque crate
transitive une par une, exécution de `cargo deny` par cet agent,
contenu des paquets de release déjà publiés, registres de brevets.

## 1. État constaté (ce qui est en place)

- **Inventaire Rust** : `THIRD-PARTY.md` généré depuis les 3 `Cargo.lock`
  (FilmCraft 995 paquets externes, EffectCraft 953, SoundCraft 825 ;
  sources crates.io + dépôts git `storytold/*` épinglés par révision).
  Son en-tête dit honnêtement qu'un lock ne contient **pas** les licences.
- **Politique `deny.toml`** (1 par app, quasi identiques) : format v2,
  `all-features`, dev+build inclus, allow-list permissive (MIT, Apache-2.0,
  BSD, ISC, Zlib, 0BSD, BSL-1.0, CC0, Unlicense, Unicode, OpenSSL, OFL-1.1,
  Ubuntu-font-1.0, IJG…), tout copyleft refusé sauf exceptions MPL-2.0
  nommées, sources limitées à crates.io et aux forks `storytold/*` listés.
- **Preuve d'exécution** : `docs/progress.md` (checkpoint 2026-12-21
  03:45 CET) annonce « licences cargo-deny verte » en CI. Mais ni
  `THIRD-PARTY.md` ni `docs/licence-relecture.md` §7 ne l'enregistrent :
  l'en-tête généré dit toujours « tant qu'une exécution complète n'a pas
  réussi… non vérifiées paquet par paquet » et la case « tâche 44 prouvée »
  reste décochée. **Écart documentaire** : archiver la sortie datée du run
  vert (id CI, commit, version cargo-deny) et régénérer l'en-tête, sinon un
  lecteur externe conclura que rien n'est vérifié.
- **Notices Craft** : `LICENSES/` contient les textes complets Apache-2.0,
  MIT par app, OFL par police, et les `NOTICE` amont (copies conformes,
  vérifiées par `cmp` ce jour : les 3 `NOTICE` et le NOTICE SAM 2 sont
  identiques à `craft/*/`). Le packaging embarque `LICENSE`, `NOTICE`,
  `LICENSES/` dans le tarball Linux, le DMG macOS et l'installeur Windows.
- **Moteurs séparés** : FFmpeg, MLT/`melt`, Blender, OBS (WebSocket),
  PySceneDetect, voix Kokoro/Pocket sont documentés comme processus
  séparés / non liés / poids non bundlés (détail §4).
- **Modèles** : aucun poids versionné dans git (`git ls-files` : aucun
  `.onnx/.pt/.safetensors/.gguf`) ; registre EffectCraft avec licence,
  taille et SHA-256 par modèle (§6).

## 2. Manques de notices (le point le plus faible)

### 2.1 Pas de notices par crate transitive (P0 avant release binaire)

`THIRD-PARTY.md` liste noms/versions/sources, **sans licence ni copyright
par paquet**. Or MIT, BSD, ISC, Zlib et Apache-2.0 exigent en général la
reproduction du copyright et du texte de licence (et du NOTICE amont pour
Apache-2.0 §4d) dans les distributions binaires. Un inventaire de noms ne
satisfait vraisemblablement pas ces clauses pour ~2 700 lignes de crates.
`LICENSES/README.md` le reconnaît à moitié (« `THIRD-PARTY.md` généré par
`cargo about` avant la première release ») mais le fichier actuel est
généré par `scripts/licences.sh` depuis les locks, **pas** par
`cargo about` : aucun texte de licence tiers n'est produit.
À faire : générer un fichier de notices complet (type `cargo about
generate` ou équivalent) par app ou fusionné, l'embarquer dans **chaque**
paquet, et le régénérer à chaque changement de lock. Question juriste :
forme acceptable (fichier dans le paquet vs écran « Licences » dans l'app
vs les deux) pour chaque canal (site, stores, Flatpak…).

### 2.2 `THIRD-PARTY.md` absent des paquets macOS et Windows

Seul `scripts/stage-linux-tarball.sh` copie `THIRD-PARTY.md`
(`share/doc/yourcut/`). `packaging/macos/build-dmg.sh` et
`packaging/windows/build-installer.ps1` embarquent `LICENSE`, `NOTICE`,
`LICENSES/` mais **pas** `THIRD-PARTY.md` (vérifié par recherche dans
`packaging/` et `scripts/`). Même constat à vérifier pour nfpm/Flatpak,
qui ne mentionnent que `LicenseRef-YourCut… AND Apache-2.0` — expression
qui omet MIT (choix Apache assumé, cf. `LICENSES/README.md`), OFL, MPL et
toutes les licences transitives. À corriger avant toute release macOS/
Windows publique, en même temps que §2.1.

### 2.3 Forks git `storytold/*` sans notices copiées dans `LICENSES/`

Les locks tirent de gros volumes de code hors crates.io : `craft-libs`
(110 crates FilmCraft, 82 EffectCraft, 55 SoundCraft, à **trois révisions
différentes**), `egui` (10-11), `cpal`, `winit`, `winprint.rs`,
`craft-ai-integrations` (`craft-ai-agents`), et pour EffectCraft
`filmcraft` lui-même (13 crates). `LICENSES/README.md` note déjà le
manque `craft/craft-libs-NOTICE.txt` « quand craft-libs sera importé » —
mais il est **déjà** une dépendance compilée dans les binaires, importé ou
non dans l'arbre. Aucun texte MIT/Apache ni NOTICE de ces forks n'est dans
`LICENSES/` ; `cargo deny` vérifie l'expression SPDX déclarée, pas la
présence des textes à redistribuer. À faire : copier licence+NOTICE de
chaque fork à la révision épinglée (et harmoniser ou documenter les
révisions divergentes de craft-libs/egui/winit entre apps).

### 2.4 Attributions copiées périmées dans `LICENSES/craft/`

`LICENSES/README.md` présente `craft/*-ATTRIBUTION.md` comme « copies
conformes » vérifiées le 2026-12-21. Constat ce jour : les `NOTICE` le
sont, mais `filmcraft-ATTRIBUTION.md` et `effectcraft-ATTRIBUTION.md`
**diffèrent** des fichiers vivants `craft/*/ATTRIBUTION.md` — la copie
livrée dans les paquets attribue encore les icônes à l'auteur Craft
amont (hibou FilmCraft, fond DMG) alors que l'app livre le logo Y Nova
Cut de Nlox, et les sections polices egui ont aussi divergé. La copie
figée décrit donc un produit qui n'est plus celui livré. À faire :
régénérer les copies à chaque release (ou ne livrer qu'une source) et
ajouter un contrôle d'égalité NOTICE/ATTRIBUTION dans le packaging —
sans toucher à la CI dans cette tâche, c'est une recommandation.

### 2.5 Notices egui épinglées sur une révision qui n'est plus celle des locks

`craft/*/NOTICE` et `ATTRIBUTION.md` décrivent les polices embarquées
d'`epaint_default_fonts` à la révision egui `6d518fc7…`, alors que les
locks épinglent egui à `327a96f9…` (FilmCraft), `dab3e05b…`
(EffectCraft), `c4550042…` (SoundCraft). Les polices (Ubuntu Light UFL,
Hack MIT+Bitstream-Vera, Noto Emoji OFL, emoji-icon-font MIT) sont
probablement inchangées, mais **ce n'est pas prouvé** : si le fork egui a
changé une police ou une notice, les textes livrés sont faux. À vérifier
par diff du dossier `epaint_default_fonts/fonts` entre les révisions, puis
mettre à jour les notices. Noter aussi que `Bitstream-Vera` n'est pas
dans l'allow-list des `deny.toml` : soit l'expression SPDX du crate ne le
déclare pas (trou de métadonnées), soit le contrôle vert ne couvre pas
cette police — à éclaircir, car la notice Hack l'exige.

### 2.6 Dépendances Python hors inventaire et hors contrôle

`THIRD-PARTY.md` et `cargo deny` ne couvrent que Rust. Or :

- `yourcut/captions/requirements-lock.txt` épingle 23 paquets Python
  (faster-whisper, ctranslate2, **av 16.1.0 / PyAV**, onnxruntime,
  tokenizers, huggingface_hub, pillow, numpy…). PyAV embarque des
  bibliothèques FFmpeg : selon le build de la wheel, LGPL ou GPL — c'est
  exactement le type de dépendance que la politique « processus séparé »
  veut éviter en liaison directe, et elle arrive par un `pip install`
  documenté dans `yourcut/captions/README.md`. Aucune licence de ces
  paquets n'est inventoriée nulle part.
- PySceneDetect (BSD-3-Clause annoncé) entraîne OpenCV (Apache-2.0) et
  numpy ; aucun lock Python versionné pour `engines/scenes` (le README
  dit même l'outil absent de la machine de test, alors que
  `docs/progress.md` annonce PySceneDetect 0.7.4 prouvé : versions et
  provenance à épingler).
- Pillow est aussi importé par `yourcut/web/icons/generate_icons.py`.

À faire : inventaire Python (nom, version, licence, notices) au même
niveau que Rust, décision explicite sur PyAV (remplacer, isoler en
processus avec notices, ou assumer après avis), et ne jamais bundler ces
venvs dans un installeur sans leurs licences. Tant qu'ils restent des
environnements installés par l'utilisateur, le risque est moindre mais la
documentation doit le dire.

### 2.7 Bibliothèques natives liées, invisibles pour cargo-deny

`cargo deny` lit les métadonnées des crates, pas les bibliothèques C
liées ou vendues par les crates `-sys` présentes aux locks : `alsa-sys`
(ALSA, LGPL), `pipewire-sys`/`libspa-sys`, `wayland-sys`, `drm-sys`,
`gbm-sys`, `yeslogic-fontconfig-sys` (fontconfig, et FreeType selon
features), `libsqlite3-sys` (SQLite domaine public si amalgamation
bundlée), `asio-sys` (SDK ASIO Steinberg, historiquement propriétaire —
via le fork cpal), `vst3` 0.3.0 et `clap-sys` (SDK VST3 Steinberg /
CLAP : licences à revérifier à la version épinglée), `coreaudio-rs`,
`security-framework` (API système Apple/Microsoft : conditions des SDK).
Le lien dynamique à une bibliothèque système LGPL n'a pas les mêmes
obligations qu'une copie statique dans le paquet : **à inventorier par
plateforme** (qu'est-ce qui est lié, bundlé, ou attendu du système) avant
release, surtout Linux (ALSA/PipeWire) et Windows (ASIO/VST3).

## 3. `deny.toml` : analyse de la politique

Points solides : allow-list fermée (tout inconnu échoue),
`confidence-threshold = 0.8`, sources git limitées aux forks épinglés,
exceptions MPL nommées et commentées, `unused-allowed-license = "warn"`.

Écarts et risques :

1. **Exception `colored` 2.2.0 (MPL-2.0) non documentée** :
   `craft/soundcraft/deny.toml` tolère `colored` en MPL-2.0, sans
   commentaire, et `THIRD-PARTY.md` (généré par `scripts/licences.sh`)
   ne la mentionne pas dans ses « exceptions connues ». Le texte généré
   est donc inexact pour SoundCraft. Vérifier d'abord la licence réelle
   de `colored` 2.2.0 (les versions récentes sont MIT OR Apache-2.0 ;
   une détection MPL peut venir d'un fichier annexe) : si c'est un faux
   positif de détection, corriger plutôt que tolérer.
2. **Exceptions MPL non bornées en version** : `symphonia*`, `option-ext`,
   `webpki-*` sont tolérées pour **toute** version future ; les locks
   contiennent déjà deux générations de symphonia (0.5.5 et 0.6.1).
   Borner par version (comme `colored`) pour forcer une revalidation à
   chaque montée. Obligations MPL à documenter : modifications de ces
   fichiers sous MPL avec sources disponibles, notice de licence dans le
   paquet ; `webpki-roots` embarque en plus des données Mozilla
   (CDLA-Permissive-2.0 selon version) — attribution à prévoir.
3. **Allow-list large par endroits** : `OpenSSL` (pour `ring`),
   `IJG` (jpeg-encoder), `Ubuntu-font-1.0`, `OFL-1.1`, `Unicode-*`,
   `CC0-1.0`, `Unlicense` sont globalement autorisées pour toute crate
   future, pas seulement celles visées par les commentaires. Acceptable
   si assumé, mais chaque entrée devrait rester justifiée par un usage
   réel (`unused-allowed-license = "warn"` ne bloque pas).
4. **Pas de contrôle `advisories`/`bans`** : `scripts/licences.sh` ne
   lance que `licenses sources`. Hors licence stricte, mais les crates
   dupliquées en plusieurs versions (aes, base64, bit-set…) et les
   vulnérabilités connues ne sont pas surveillées par ce script.
5. **Le contrôle ne prouve pas la redistribution** : vert = expressions
   SPDX compatibles avec la politique ; il ne produit ni ne vérifie les
   notices à livrer (§2.1), ni les bibliothèques natives (§2.7), ni
   Python (§2.6), ni les modèles (§6), ni les polices du dépôt (§5).

## 4. GPL/AGPL et processus séparés

État par moteur (d'après leurs README et le code d'appel) :

| Moteur | Licence annoncée | Mode d'appel constaté | Point de vigilance |
|---|---|---|---|
| FFmpeg | GPL si build `--enable-gpl` (build local), LGPL sinon ; jamais `--enable-nonfree` | processus enfant, presets fermés, détection système d'abord | bundler un binaire = obligations GPL/LGPL complètes (sources, notices) + codecs §5 ; PyAV contourne ce modèle (§2.6) |
| MLT / `melt` (Kdenlive, Shotcut) | GPL (modules) / LGPL (cœur) | écriture MLT XML + processus enfant | idem si `melt` embarqué ; le XML généré est un format d'échange, pas du code MLT |
| Blender | GPL | processus enfant, templates `bpy` originaux allowlistés, auto-run coupé | les templates sont du code YourCut exécuté **dans** Blender : question classique de l'add-on GPL à faire trancher ; ne pas distribuer de `.blend` tiers sans licence |
| OBS Studio | GPL | client WebSocket v5 maison, aucun code OBS | risque faible ; marques OBS à ne pas utiliser dans l'UI |
| Natron, Ardour | GPL | cités dans `LICENSES/README.md` couche 3, **aucun moteur correspondant dans `yourcut/engines/`** | ne les annoncer comme intégrés que lorsqu'ils existent, avec le même contrat processus séparé |
| PySceneDetect + OpenCV | BSD-3 / Apache-2.0 | sidecar Python séparé, repli FFmpeg | pas de copyleft, mais inventaire Python manquant (§2.6) |
| faster-whisper / ctranslate2 | MIT | venv dédié, import direct dans le job captions | PyAV/FFmpeg embarqué (§2.6) ; poids Whisper §6 |
| Kokoro / Pocket TTS | poids sous licence amont (à préciser, §6) | runner hôte, poids jamais bundlés ni téléchargés | code du runner et voix de référence : provenance à documenter |
| OpenChatCut / Remotion (hors dépôt, montage externe) | AGPL / licence source-available | non intégrés au code YourCut d'après le dépôt | vigilance déjà notée en mémoire avant monétisation ; ne rien copier dans YourCut |

Principe à faire valider par le juriste, sans préjuger : l'appel en
processus séparé avec interface typée et presets fermés (pas de liaison,
pas de code copié, pas de structures internes partagées) est l'argument
central de la couche 3 ; il tient d'autant mieux que (a) le binaire tiers
n'est **pas** redistribué dans l'installeur, ou l'est avec ses sources et
notices complètes, (b) l'utilisateur peut substituer sa propre version,
(c) aucun plugin/extension YourCut ne tourne dans le processus GPL au-delà
des templates Blender à trancher. AGPL : aucun composant AGPL identifié
dans les locks Rust (la politique les refuserait) ni dans les moteurs
actuels ; le risque AGPL viendrait d'un futur service hébergé (MCP/cloud)
utilisant du code AGPL — à re-vérifier à ce moment-là, car l'AGPL vise
l'usage en réseau, pas seulement la distribution.

## 5. Polices OFL

Versionnées : Inter (5 graisses, FilmCraft + EffectCraft),
JetBrains Mono, Noto Serif, Noto Sans Symbols 2 (EffectCraft),
Noto Sans SC subset (SoundCraft). Textes OFL-1.1 complets dans
`LICENSES/OFL-*.txt` avec en-tête de copyright propre à chaque police,
copies aussi à côté des polices (`craft/*/assets/fonts/OFL-*.txt`,
`OFL.txt` pour SoundCraft), sidecars `.attribution` par fichier sauf
SoundCraft (attribution dans son `ATTRIBUTION.md` seulement).

Points de conformité à maintenir/vérifier :

- OFL : ne jamais vendre les polices seules ; conserver copyright +
  licence dans toute redistribution (fait via `LICENSES/`, à condition
  que les paquets les embarquent — §2.2 pour l'inventaire, `LICENSES/`
  est bien partout) ; les documents/vidéos produits avec les polices ne
  sont pas soumis à l'OFL.
- **Noto Sans SC subset** : police **modifiée** (subset + poids épinglé,
  générée par fontTools). Nom réservé « Source » (en-tête Adobe) : le
  fichier s'appelle `NotoSansSC-SoundCraftSubset.ttf`, donc pas d'usage
  du nom réservé constaté ; vérifier que le nom interne de la police
  (table `name`) ne réintroduit ni « Source » ni un nom trompeur, et que
  l'attribution signale la modification (l'`ATTRIBUTION.md` SoundCraft le
  fait). Même vigilance si Inter/JetBrains Mono sont un jour subsetées
  pour le web : un subset est une version modifiée.
- Polices egui embarquées via dépendance : §2.5 (révision périmée,
  Bitstream-Vera hors allow-list).
- Toute police ajoutée par un template/preset utilisateur ou un catalogue
  de templates doit entrer dans l'inventaire avec sa licence avant
  distribution ; les templates JSON actuels (`yourcut/templates/`) ne
  référencent pas de police tierce identifiée dans cet audit.

## 6. Modèles IA et poids

Aucun poids n'est versionné ni, d'après le packaging lu, embarqué dans les
installeurs. Trois régimes coexistent :

1. **Téléchargement par l'app** (EffectCraft, registre
   `crates/segment/src/lib.rs`) : MobileSAM, SAM 2.1 Tiny/Small/Base+/
   Large, MediaPipe Face Landmarker — tous déclarés Apache-2.0, avec
   taille et SHA-256 épinglés, SAM 2 épinglé par commit Hugging Face.
   Bon niveau de traçabilité, mais :
   - ces 6 modèles sont **absents de `NOTICE`, `LICENSES/` et
     `THIRD-PARTY.md`** (seul le portage de code SAM 2 y figure) :
     l'utilisateur qui télécharge un poids depuis l'app devrait voir
     auteur, licence et lien avant/pendant le téléchargement, et la
     notice Apache devrait rester accessible après (dossier du modèle
     ou écran Licences) ;
   - MobileSAM est téléchargé depuis `master` GitHub (URL non épinglée
     par commit ; le SHA-256 protège l'intégrité mais pas la
     disponibilité ni la licence si l'amont change) ;
   - le `licence_url` MediaPipe pointe vers une *model card* PDF, pas
     vers un texte de licence : vérifier la licence réelle des poids
     Face Landmarker et ses conditions d'usage (biométrie : en plus de
     la licence, question RGPD/consentement pour le suivi de visage,
     hors périmètre licence mais à signaler au juriste) ;
   - le portage Rust SAM 2 (depuis Hugging Face `transformers`, Apache)
     est correctement noticé ; vérifier de même les portages
     MobileSAM/MediaPipe/TFLite dans `crates/segment` (en-têtes de
     fichiers « modified work » Apache §4b) — non audités fichier par
     fichier ici.
2. **Poids obtenus par l'utilisateur** (voix Kokoro `kokoro-v1.0.onnx` +
   `voices-v1.0.bin`, Pocket TTS) : jamais bundlés ni téléchargés,
   garde au démarrage. Manque : la licence exacte n'est nommée nulle part
   (« upstream licence » générique dans `catalog.py`) — nommer licence,
   version et source attendues pour Kokoro et Pocket, et le statut des
   voix prédéfinies (données d'entraînement, voix de référence) avant de
   promettre un usage commercial des sorties.
3. **Téléchargement par l'environnement captions** : modèle Whisper
   `small` (poids MIT annoncés) téléchargé une fois dans
   `.cache/models/faster-whisper/` via huggingface_hub, sans épinglage
   de révision ni SHA dans le README ; silero VAD embarqué dans la wheel
   faster-whisper (MIT) non inventorié. Épingler révision + hash comme
   pour SAM 2.

Questions transverses modèles : licence des poids ≠ licence du code ≠
droits sur les sorties (vidéos monétisées) ; téléchargement facilité par
l'app vs redistribution ; mentions à afficher ; modèles futurs à licence
restrictive (non commerciale, « open weights » type Llama/Gemma) : le
registre EffectCraft a déjà une allow-list (`ALLOWED_LICENCES` :
MIT/Apache/BSD/ISC/Zlib/CC0) — l'étendre aux autres moteurs et ne jamais
la contourner sans décision écrite. `candle-core/nn` et `tokenizers`
sont aux locks Rust (Apache/MIT via cargo-deny), mais aucun modèle
associé n'est inventorié côté FilmCraft/SoundCraft : vérifier ce que
`craft-ai-agents` appelle (API distantes = conditions du fournisseur,
clés BYOK, données envoyées) et le documenter.

## 7. Codecs et brevets

La licence du code ne règle pas les brevets sur les formats. Constats :

- **Presets FFmpeg** (`yourcut/engines/ffmpeg/presets.py`) : H.264 via
  `libx264` (GPL) + AAC pour shorts/YouTube/proxy ; AV1 via `libsvtav1`
  + Opus pour le preset « av1-libre ». H.264/AAC sont couverts par des
  pools de brevets (Via LA / MPEG LA) : selon les pays et le mode de
  distribution (gratuit, installeur embarquant l'encodeur, store,
  service hébergé), une licence de brevets peut être requise même pour
  un logiciel gratuit — **à faire trancher par le juriste, sans préjuger**.
  Le fait de détecter le FFmpeg système plutôt que de le bundler change
  l'analyse mais ne la supprime pas forcément (incitation/fourniture).
- **Codecs natifs Rust aux locks** : `rav1e` (encodeur AV1, BSD-2),
  `symphonia` (décodage AAC/MP3/ALAC/Vorbis/FLAC, MPL), `jpeg-encoder`
  (IJG), `zune-jpeg`, `image`/`png`/`gif`/`tiff`/`image-webp`.
  Décoder AAC/MP3 dans le binaire livré pose la même question brevets
  que l'encoder via FFmpeg, à un degré à évaluer (MP3 : brevets
  largement expirés ; AAC/H.264 : pools encore actifs selon territoires).
  Aucune mention brevets/codecs n'existe dans `THIRD-PARTY.md`,
  `LICENSES/` ou les README moteurs au-delà du choix du preset AV1.
- **HEVC/H.265, ProRes, DNxHD** : non identifiés dans les presets lus ;
  si un export HEVC ou un codec « pro » est ajouté, l'ajouter à cette
  analyse avant implémentation (pools HEVC multiples et litigieux).
- **Conteneurs** MP4/MKV/WebM et métadonnées : pas de risque identifié
  ici, à confirmer avec le reste.
- Stratégie déjà amorcée à documenter comme telle : preset AV1+Opus
  libre de redevances comme voie de sortie, H.264/AAC via outil système
  détecté, aucun binaire `--enable-nonfree`. Décision à prendre en
  connaissance de cause : avertissement dans l'app, choix par défaut,
  ou licence de pool si distribution à grande échelle.

## 8. Checklist avant première release publique (dépendances)

- [ ] Notices complètes par crate générées (cargo about ou équivalent),
      embarquées dans **tous** les paquets (Linux, macOS, Windows,
      Flatpak/nfpm) et accessibles depuis l'app.
- [ ] `THIRD-PARTY.md` (ou son successeur avec licences) dans les paquets
      macOS/Windows ; expression `project_license` des métadonnées Linux
      corrigée pour refléter l'ensemble (ou renvoi explicite aux notices).
- [ ] Sortie datée de `scripts/licences.sh` complet archivée (commit,
      run CI) ; en-tête `THIRD-PARTY.md` régénéré en conséquence.
- [ ] Licence+NOTICE des forks git (craft-libs, egui, cpal, winit,
      winprint, craft-ai-integrations, filmcraft pour EffectCraft) copiés
      à la révision épinglée ; révisions divergentes documentées.
- [ ] Copies `LICENSES/craft/*-ATTRIBUTION.md` régénérées (icônes Y Nova
      Cut) ; notices polices egui revérifiées à la révision réelle des
      locks ; cas Bitstream-Vera éclairci.
- [ ] Exception `colored` justifiée ou supprimée ; exceptions MPL bornées
      par version ; obligations MPL/CDLA documentées dans les notices.
- [ ] Inventaire Python (captions, scenes) avec licences ; décision
      écrite sur PyAV/FFmpeg embarqué ; locks Python épinglés partout.
- [ ] Inventaire des bibliothèques natives liées/bundlées par plateforme
      (ALSA, PipeWire, fontconfig/FreeType, ASIO, VST3/CLAP, SQLite).
- [ ] Registre modèles unifié (SAM/MobileSAM/MediaPipe, Whisper, Kokoro,
      Pocket) : licence nommée, source épinglée, SHA, notice affichée au
      téléchargement ; URL MobileSAM épinglée par commit ; licence
      MediaPipe vérifiée sur texte, pas model card.
- [ ] Analyse brevets codecs (H.264/AAC via FFmpeg et symphonia, AV1 de
      repli) tranchée par le juriste selon les canaux de distribution.
- [ ] Contrat processus séparé validé pour Blender (templates bpy) et
      pour tout binaire tiers un jour embarqué (sources + notices GPL).
- [ ] Assets livrés (templates, presets, démos, sons) inventoriés par
      asset avec source et licence — non couvert par cet audit au-delà
      des polices et icônes.

## 9. Questions pour le juriste (volet dépendances)

1. Forme et emplacement des notices tierces suffisants pour MIT/BSD/
   Apache/MPL/OFL dans chaque canal (installeur, store, Flatpak, web) ?
2. L'appel en processus séparé (FFmpeg GPL, MLT, Blender + templates
   bpy) protège-t-il la licence sans vente de YourCut, et à quelles
   conditions si un binaire tiers est un jour embarqué ?
3. Brevets H.264/AAC : exposition réelle selon distribution gratuite,
   détection système vs bundling, territoires visés, et valeur du repli
   AV1/Opus ?
4. Téléchargement de poids de modèles par l'app : obligations de notice
   et responsabilité, licence des sorties monétisées, cas MediaPipe
   (biométrie) et voix clonées (Pocket) ?
5. Exceptions MPL-2.0 (symphonia, option-ext, webpki, colored ?) :
   obligations concrètes en binaire et opportunité de remplacement ?
6. Bibliothèques natives LGPL liées dynamiquement (ALSA…) et SDK
   Steinberg (ASIO/VST3) : conditions de distribution par plateforme ?

## 10. Non vérifié dans cet audit

Licences crate par crate au-delà de la politique `deny.toml` et du run CI
rapporté ; contenu réel des installeurs déjà publiés ; en-têtes de
fichiers des portages segment/MobileSAM/MediaPipe ; nom interne de la
police Noto Sans SC subset ; licences exactes Kokoro/Pocket/MediaPipe
sur texte amont ; brevets et pools (aucun registre consulté) ; assets
templates/presets/démos au-delà des polices/icônes ; conditions des API
IA distantes éventuellement appelées par `craft-ai-agents`.
