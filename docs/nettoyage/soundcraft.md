# Nettoyage SoundCraft pour YourCut AI by Quantum

Audit en lecture seule de `craft/soundcraft`, demandé après la consigne de
Nlox : ne pas copier-coller tout le code, garder un logiciel utilisable,
retirer le code inutile et changer interface, couleurs et noms. Aucune
suppression, aucun renommage et aucun commit n'ont été faits dans cette zone.

## Verdict court

SoundCraft n'est pas un tas de code mort : c'est un DAW cohérent, avec très
peu d'annotations de code mort et aucun `TODO`/`FIXME`/`todo!` trouvé dans
`crates/` et `apps/`. Le vrai nettoyage n'est donc pas de supprimer des
fonctions au hasard. Il consiste à :

1. sortir du produit les captures, la documentation de parité, la CI et le
   packaging upstream ;
2. décider quelles fonctions DAW dépassent le besoin audio de YourCut ;
3. supprimer les placeholders hérités de la parité Pro Tools ;
4. rebrander systématiquement l'identité visible, sans casser les formats,
   identifiants internes et la compatibilité avant d'avoir une migration ;
5. appliquer le thème Quantum au niveau des tokens, puis chasser les
   couleurs codées en dur restantes.

Taille auditée : **19 Mo, 743 fichiers**. Répartition principale :
`crates/` 12 Mo, `docs/` 4,0 Mo, `assets/` 1,8 Mo, `packaging/` 524 Ko,
`apps/` 476 Ko. Les plus grosses crates sont `ui-egui` 4,9 Mo et `engine`
3,4 Mo, suivies de `dsp` 604 Ko, `mix` 580 Ko, `vst3-host` 532 Ko,
`clap-host` 408 Ko et `playback` 384 Ko.

## 1. À retirer du produit, risque faible

Ces éléments ne servent pas au fonctionnement de la page audio YourCut.
Ils peuvent rester dans l'historique Git ou dans une archive upstream, mais
ils n'ont pas leur place dans le produit final.

| Zone | Taille | Pourquoi inutile ici | Risque |
|---|---:|---|---|
| `docs/images/*.png` | 3,6 Mo | 7 captures SoundCraft/Pro Tools-like pour README et stores upstream | Faible ; vérifier les références README/AppStream |
| `docs/egui-037-migration-plan.md` | 112 Ko | Plan de migration interne upstream | Faible |
| Docs de parité : `target-app-parity.md`, `parity-checklist.md`, `ui-parity.md`, `file-format-parity.md`, `plugin-parity.md`, `hardware-parity.md`, `localization-parity.md`, `feature-naming.md`, `gaps.md` | environ 110 Ko | Pilotage du clone Pro Tools, pas documentation YourCut | Faible, mais garder une synthèse des limites réelles |
| Docs release/nightly : `releasing.md`, `nightly-release-preparation.md` | environ 26 Ko | Processus de publication ArtCraft | Faible |
| `.github/` upstream | 84 Ko | Workflows SoundCraft, nightly, signatures et releases upstream | Faible si la CI YourCut racine prend le relais ; ne pas garder deux CI concurrentes |
| `packaging/` upstream | 524 Ko | Linux/macOS/Windows/FreeBSD/Flatpak/nightly/signatures au nom SoundCraft | Moyen : utile comme référence, mais à réécrire sous identité YourCut, pas à livrer tel quel |
| `assets/app-icon/` | 684 Ko | Icônes SoundCraft et Nightly, tous formats | Faible après génération du kit Y Nova Cut aux mêmes tailles |
| `contributors/`, `sonar-project.properties`, `.coderabbit.yaml`, `CLAUDE.md` | environ 24 Ko | Gouvernance et outils upstream | Faible ; conserver l'attribution légale dans `NOTICE`/`ATTRIBUTION.md` |
| `ROADMAP.md`, `README.md`, `AGENTS.md` upstream | environ 92 Ko | Présentation et consignes du projet d'origine | Faible après réécriture YourCut ; ne pas les laisser comme vitrine |

Gain immédiat sans toucher au moteur : environ **4,5 à 5 Mo**, surtout les
captures. Le gain important est surtout la clarté : plus de documentation
qui promet une copie de Pro Tools ni de packaging qui publie sous un autre
nom.

## 2. À garder, même si c'est gros

Ne pas confondre gros et inutile :

- `crates/engine` (3,4 Mo) : commandes, sessions, import/export, undo,
  automation. C'est le cœur pilotable par IA.
- `crates/ui-egui` (4,9 Mo) : interface complète. À restyler et simplifier,
  pas à jeter avant d'avoir la page audio YourCut.
- `crates/dsp`, `mix`, `playback`, `model`, `time`, `automation` : base
  audio, mixage, lecture/enregistrement, modèle, temps et MCP.
- Tests : 217 fichiers de test, environ 3,7 Mo au total en comptant les
  fixtures. Ils ne partent pas dans le binaire et protègent le fork.
  Les retirer ferait gagner du dépôt, mais perdrait la preuve de
  non-régression. À garder, sauf fixtures devenues sans objet après
  suppression d'une fonction.
- `crates/engine/tests/fixtures/synthetic-two-tracks.aaf` (463 Ko) :
  seulement inutile si l'interchange AAF est abandonné.
- `assets/fonts/NotoSansSC-SoundCraftSubset.ttf` (1,1 Mo) : nécessaire si
  le chinois simplifié reste pris en charge. À renommer et régénérer sous
  identité YourCut ; ne pas supprimer sans décider des langues livrées.
- Locales `crates/ui-egui/locales/` 436 Ko et `src/i18n/` 64 Ko :
  français, espagnol, portugais brésilien et chinois. À garder si YourCut
  vise ces langues ; le français est prioritaire pour Nlox.

## 3. Fonctions à décider : utiles DAW, mais peut-être hors périmètre

YourCut est un logiciel de montage vidéo avec une page audio, pas
obligatoirement un DAW musical complet. Ces zones sont fonctionnelles,
donc leur suppression est un choix produit, pas un nettoyage évident.

| Zone | Taille locale | Décision à prendre | Risque de suppression |
|---|---:|---|---|
| Partition/score : `crates/ui-egui/src/panels/score_editor.rs`, dépendance `craft-score`, export Sibelius | dépendance externe + UI | Garder seulement si notation musicale voulue | Moyen : modèle, menus, commandes, locales |
| MIDI complet : `crates/midi` 44 Ko + éditeur 80 Ko + entrée playback | environ 200 Ko hors dépendances | Garder pour musique/voix off ? Probablement secondaire pour montage vidéo | Élevé : modèle de session, instruments, plugins, tests |
| Surround/immersif jusqu'à 9.1.6/Ambisonics, panner surround | dispersé dans `model`, `dsp`, `mix`, UI | Hors besoin Shorts/YouTube stéréo probable | Élevé : formats de pistes et sessions |
| Plugins tiers CLAP 408 Ko, VST3 532 Ko, AU 100 Ko | environ 1,0 Mo | Très utile pro, mais surface de sécurité et maintenance FFI | Élevé ; AU est macOS seulement, stubs ailleurs |
| Interchange AAF/OMF : `crates/interchange` 84 Ko + code engine + fixture 463 Ko | plus de 600 Ko avec tests | Utile échange pro, pas MVP | Moyen à élevé |
| Vidéo de référence : `crates/video` 84 Ko + fenêtre vidéo | environ 150 Ko | Dans YourCut, FilmCraft possède déjà la vidéo ; éviter un deuxième lecteur | Moyen : synchro audio/vidéo à rebrancher sur timeline maître |
| App web `apps/soundcraft-web` | 44 Ko | Garder seulement si page audio web/tablette réutilise ce shell | Moyen : build WASM, WebAudio, API page |
| CLI séparée `apps/soundcraft-cli` | 212 Ko | À garder : headless, bounce, MCP, preuves automatiques | Faible à garder, élevé à retirer |
| `xtask` 36 Ko et `lint` 36 Ko | 72 Ko | Garder ce qui sert la CI YourCut, retirer règles de parité/upstream | Faible à moyen |

Recommandation : MVP audio YourCut = timeline audio, mixage, effets
internes, loudness, ducking, bounce/stems, MCP. Reporter ou masquer
partition, surround immersif, AAF et AU tant qu'un besoin réel n'est pas
prouvé. Ne pas supprimer MIDI et plugins tiers sans décision explicite :
ce sont de vraies fonctions, pas du code mort.

## 4. Mort, placeholder ou trompeur

### Code mort explicite : presque rien

Recherche dans `crates/` et `apps/` :

- `allow(dead_code)` : 4 occurrences seulement, dont 2 dans des tests et
  2 conditionnelles ;
- `#[deprecated]` : 0 ;
- `TODO`, `FIXME`, `todo!`, `unimplemented!` : 0.

Il ne faut donc pas annoncer un grand ménage de code mort. Le code est
dense et maintenu. Les suppressions doivent être guidées par le périmètre
produit et prouvées par compilation/tests.

### Placeholders de parité à retirer de l'interface

`crates/engine/src/catalog.rs` garde volontairement des entrées du menu
Pro Tools sans fonction derrière, affichées désactivées avec
« Not available yet. » :

- `View > Transport > Ableton Link`
- `Track > ARA Plugins > Melodyne`
- `Clip > ARA Plugins > Melodyne`
- `View > Mix Window Views > HEAT`
- `Options > Activate HEAT`
- vue Object / routage immersif non implémenté
- vues MIDI Step Sequencer et Fretboard « not available yet »
- préférences placeholder dans `crates/ui-egui/src/preferences.rs`,
  avec le message « This preference is not available yet. »

Pour YourCut, un contrôle visible doit fonctionner. Ces entrées doivent
disparaître de l'interface tant que la fonction n'existe pas. Le catalogue
de parité `crates/engine/catalog/menus.txt` (20 Ko) et
`crates/engine/src/catalog.rs` peuvent rester comme outil interne de
mesure pendant la transition, mais pas dicter les menus du produit.

### Nightly et Launcher : à débrancher

Le canal Nightly et l'ArtCraft Launcher traversent l'app :
`apps/soundcraft/src/build_channel.rs`, `build_flavor.rs`,
`launch_profile.rs`, `nightly_session.rs`, menus, préférences, packaging
et workflows. Pour YourCut, c'est du code inutile et dangereux pour
l'identité : profils, dossiers, mises à jour et messages pointent vers
ArtCraft. À remplacer par le canal de mise à jour Quantum, ou par aucun
updater au MVP. Risque moyen : identité d'app, dossiers de réglages,
migration de profil et tests de lancement.

## 5. Textes visibles à renommer

Comptages hors `Cargo.lock` : `SoundCraft` 919 occurrences dans 206
fichiers, `soundcraft` 5 346 occurrences dans 540 fichiers, `ArtCraft`
133 occurrences dans 43 fichiers, `Pro Tools` 188 occurrences dans 53
fichiers, `Avid` 34 occurrences dans 11 fichiers. Tout ne doit pas être
remplacé aveuglément : voir la section compatibilité.

### Identité principale

Remplacer par **YourCut AI by Quantum** ou, dans la page audio,
**YourCut Audio** si Nlox valide ce libellé :

- titre de fenêtre et titre document : `apps/soundcraft/src/main.rs`,
  `crates/ui-egui/src/channel_titles.rs` (`Song — SoundCraft`) ;
- menu application natif : `apps/soundcraft/src/native_menu.rs`
  (`SoundCraft`, `About SoundCraft`, `Hide SoundCraft`,
  `Quit SoundCraft`) ;
- menu egui : `crates/ui-egui/src/menus.rs` (`SoundCraft`,
  `About SoundCraft`) ;
- fenêtre À propos : `crates/ui-egui/src/panels/about.rs`,
  texte « An open-source digital audio workstation from the ArtCraft
  team. » à réécrire avec attribution factuelle Craft dans les crédits,
  pas comme marque du produit ;
- préférences : `SoundCraft Preferences` dans
  `crates/ui-egui/src/preferences.rs` ;
- erreurs et démarrage : `Loading SoundCraft…`,
  `SoundCraft failed to start`, `SoundCraft hit an internal error…`,
  messages de redémarrage et de périphérique audio ;
- session : `SoundCraft Session` dans les sélecteurs de fichiers desktop
  et web ;
- web : `apps/soundcraft-web/index.html` (`<title>SoundCraft</title>`,
  `Loading SoundCraft…`) et `src/web.rs` ;
- CLI : aide `soundcraft-cli: SoundCraft without a window`, erreurs
  `cannot reach SoundCraft`, descriptions Cargo des trois apps ;
- version : sorties `SoundCraft <version>`, `SoundCraft Nightly` ;
- logs visibles et diagnostics : `SoundCraft starting`, identité About.

### Locales

Les mêmes chaînes existent en français, espagnol, portugais et chinois
dans `crates/ui-egui/locales/{fr,es,pt-BR,zh-Hans}/mod.rs` et
`crates/ui-egui/src/i18n/zh-hans.tsv`. Le renommage doit changer la clé
anglaise source et toutes les traductions ensemble, sinon l'interface
retombe sur l'anglais ou garde l'ancien nom dans certaines langues.
Exemples français à corriger : « À propos de SoundCraft », « Session
SoundCraft », « station audionumérique open source de l'équipe ArtCraft ».

### ArtCraft Launcher et mises à jour

Textes à supprimer ou remplacer par Quantum :

- `Updated by ArtCraft Launcher.`
- `SoundCraft Nightly is updated by ArtCraft Launcher…`
- consignes CLI/MCP renvoyant aux réglages du Launcher ;
- chemins `Programs/ArtCraft/SoundCraft`, `/Applications/SoundCraft.app` ;
- accès Flatpak `xdg-data/ArtCraft/versions`.

L'attribution légale « basé sur SoundCraft, projet ArtCraft » doit rester
dans `NOTICE`, l'écran À propos/crédits et `UPSTREAM.md`. Elle ne doit pas
devenir le nom, le logo ou le canal de mise à jour de YourCut.

### Pro Tools et vocabulaire copié

À renommer dans l'interface, même quand la fonction est gardée :

- `Window > Pro Tools Search` → `Window > Search` ou « Recherche
  YourCut » ;
- `Pro Tools Projects` / `Pro Tools Search` dans les locales ;
- `AudioSuite` et ses sous-menus reprenant les noms de produits Avid :
  `EQ3`, `BF-76`, `Dyn3`, `Maxim`, `Pitch II`, `Vari-Fi`, `D-Verb`,
  `Mod Delay III`, `Sci-Fi`, `Eleven Lite`, `Lo-Fi`, `Recti-Fi`,
  `SansAmp PSA-1`. Les effets internes ont déjà des noms génériques
  (`eq_7band`, `compressor`, `room_reverb`…) : afficher ceux-là ;
- `Beat Detective`, `Elastic Audio`, `HEAT`, `QuickPunch`, `TrackPunch`,
  `Clip List`, `Workspace`, `Soundbase`, `Splice`, `SoundFlow`,
  `Sibelius`, `Melodyne`, `Ableton Link` : renommer en vocabulaire
  YourCut générique ou retirer si placeholder/service externe ;
- commentaires du type « as in Pro Tools » : pas visibles par
  l'utilisateur, mais à nettoyer pour ne pas piloter le design par copie.
  Les garder temporairement comme référence d'audit est acceptable ;
  les laisser dans le produit final entretient la confusion.

Objectif : aucune marque tierce comme nom de fonction YourCut. Les noms
de formats et protocoles réels peuvent rester quand ils décrivent une
compatibilité : VST3, CLAP, Audio Unit, AAF, MIDI, WAV, FLAC.

### Packaging et métadonnées publiques

À régénérer sous identité YourCut, pas renommer à la main fichier par
fichier :

- Linux : `packaging/linux/ai.storyteller.soundcraft.desktop`
  (`Name=SoundCraft`, `Exec=soundcraft`, icône, MIME
  `application/x-soundcraft-session`), AppStream
  `ai.storyteller.soundcraft.metainfo.xml.in` (nom, développeur,
  homepage `getartcraft.com/apps/soundcraft`, bugtracker upstream,
  captures upstream), Flatpak `ai.storyteller.soundcraft` ;
- macOS : `Info.plist.in`, entitlements, DMG, icônes `.icns` ;
- Windows : `apps/soundcraft/build.rs` (`ProductName`,
  `FileDescription`, `LegalCopyright`), `packaging/windows/soundcraft.wxs`,
  `install-policy.json` (`SoundCraft.Audio`, `SoundCraft.Midi`) ;
- FreeBSD/web : noms d'archives, man pages, completions, en-têtes ;
- Cargo : `repository = https://github.com/storytold/soundcraft`,
  descriptions des apps et crates.

## 6. Style et couleurs

Le point d'accroche est bon : `crates/ui-egui/src/theme.rs` (57 Ko)
centralise les tokens Dark/Light et les branche sur `craft-theme`.
`crates/ui-egui/src/appearance.rs` porte le réglage d'apparence.

État actuel :

- accent sombre `Color32::from_rgb(64, 132, 196)`, accent clair
  `Color32::from_rgb(62, 116, 180)` : bleu générique, pas bleu royal
  Quantum `#1D4ED8` clair / `#3B82F6` sombre ;
- panneaux gris opaques : sombre `37,37,38` et `44,44,45`, clair
  `204,206,210` et `216,218,222` ;
- 292 occurrences de couleurs codées en dur ou hexadécimales dans
  l'UI, réparties notamment dans timeline, clips, rulers, mix, widgets,
  éditeurs MIDI/score et fenêtres vidéo.

Plan de restyle sans casser l'utilisabilité :

1. créer le thème de suite `quantum.royal` et brancher les tokens
   SoundCraft dessus ;
2. fond de base bleu royal modifiable comme les autres apps Quantum :
   couleur, photo, vidéo muette, trend tactile, avec repli automatique ;
3. panneaux translucides teintés bleu royal ; vrai flou d'arrière-plan à
   prototyper car egui n'a pas de `backdrop-filter` natif ;
4. garder moniteur vidéo, scopes et meters lisibles : fond neutre opaque
   là où la couleur sert au jugement, conventions vert/jaune/rouge des
   niveaux audio conservées ;
5. remplacer les couleurs codées en dur par des tokens, en commençant par
   `widgets.rs`, `toolbar.rs`, `mix_window.rs`, `edit_window/*` ;
6. captures clair/sombre, contraste WCAG, reduced-motion et performance
   timeline avant de déclarer le style terminé.

## 7. Ne pas renommer aveuglément

Ces identifiants sont invisibles ou semi-visibles, mais les changer sans
migration casse compatibilité, réglages ou automatisation :

- crates et imports `soundcraft-*` / `soundcraft_*` : renommage coûteux,
  faible bénéfice utilisateur ; garder au début, renommer seulement les
  binaires et l'interface ;
- extension `.scraft`, format `craft-scraft-format`, MIME
  `application/x-soundcraft-session` : prévoir lecture des anciennes
  sessions et nouvelle extension YourCut avant tout changement ;
- dossiers de réglages `SoundCraft`, `soundcraft`, `SoundCraftData` :
  migration ou nouveau profil Quantum explicite ;
- variables `SOUNDCRAFT_CONTROL_PORT`, `SOUNDCRAFT_CONTROL_TOKEN_FILE`,
  `SOUNDCRAFT_CONFIG_DIR`, `SOUNDCRAFT_BUILT_VERSION` : alias de
  transition pour CLI/MCP ;
- app ID `ai.storyteller.soundcraft`, classes Windows
  `SoundCraft.Audio`/`SoundCraft.Midi`, associations de fichiers ;
- IDs de commandes, chemins de menus utilisés par MCP/tests, clés de
  localisation anglaises ;
- `NOTICE`, `ATTRIBUTION.md`, licences Apache/MIT et OFL : attribution
  obligatoire, à conserver.

## 8. Ordre de nettoyage recommandé

1. **Identité visible** : titre, menus, À propos, préférences, erreurs,
   web, CLI, icônes Y Nova Cut, métadonnées packaging régénérées.
2. **Placeholders dehors** : entrées Pro Tools sans fonction, préférences
   non implémentées, Nightly/Launcher débranchés.
3. **Style Quantum** : tokens bleu royal translucide, fond modifiable,
   chasse aux couleurs en dur, captures de preuve.
4. **Produit allégé** : captures/docs/CI/packaging upstream sortis du
   produit, documentation YourCut réécrite.
5. **Périmètre DAW** : décision Nlox sur partition, MIDI, surround,
   plugins tiers, AAF, vidéo de référence et web ; suppression seulement
   après tests de non-régression et preuve que la page audio reste
   utilisable.
6. **Compatibilité** : migrations `.scraft`, réglages, variables
   d'environnement et associations de fichiers.

Critère de fin : un utilisateur ne voit ni SoundCraft, ni ArtCraft, ni
Pro Tools comme marque du produit ; chaque contrôle visible fonctionne ;
la page audio monte, mixe, mesure le loudness et exporte ; les crédits
légaux Craft restent présents dans À propos et `NOTICE`.
