# Nettoyage EffectCraft — audit lecture seule (2026-12-21)

Consigne de Nlox : ne pas copier-coller tout le code, garder un logiciel
utilisable, retirer le code inutile, changer style/couleurs/noms des
interfaces et textes. Zone auditée : `craft/effectcraft/` (50 Mo,
1 827 fichiers, 671 336 lignes Rust). **Aucune suppression faite ici** :
ce rapport classe taille + risque pour décider avant de toucher.

## ⚠️ Point critique découvert

`crates/ui-egui/src/header.rs:963` embarque encore le logo ArtCraft :
`include_bytes!("../../../docs/brand/artcraft-mark.png")`, alors que
`docs/brand/` a été retiré à l'import (marques non open source).
**La compilation de l'interface échoue donc en l'état.** Première
correction à faire : remplacer par le logo Y Nova Cut de YourCut
(ou un placeholder Quantum) — c'est à la fois le fix build et le
rebranding. Même famille : icône fenêtre
`apps/effectcraft/src/main.rs:61` (PNG `ai.storyteller.effectcraft`),
icône Windows `apps/effectcraft/build.rs`, favicon web.

## 1. Inutile / mort / hors périmètre — taille et risque

### Retrait sûr (risque faible, ~5,5 Mo)
| Élément | Taille | Pourquoi inutile pour YourCut |
|---|---|---|
| `docs/images/` captures marketing EffectCraft | 3,2 Mo | Vitrine amont, marques visibles |
| `docs/` reste (parity AE, plans migration, gaps) | 1,4 Mo | Doc interne amont ; garder seulement `agents.md`, `control-protocol.md`, `plugins.md` comme référence MCP |
| `packaging/` nightly/signing/MSI/DMG/Flatpak amont | 552 Ko | Chaînes de release ArtCraft (certificats, launcher) ; YourCut aura sa CI |
| `.github/`, `.opencode/`, `.coderabbit.yaml`, `sonar-project.properties`, `nix/`, `flake.*` | ~150 Ko | Outillage du dépôt amont |
| `examples/` oracles After Effects (.jsx/.mjs) | 52 Ko | Comparaison AE, pas le produit |
| `tools/` scripts référence SAM2 Python | 16 Ko | Recherche amont |
| `contributors/` | 16 Ko | Crédits amont (attribution déjà dans NOTICE) |
| Icônes *nightly* dans `assets/app-icon/` | ~970 Ko | Canal Nightly ArtCraft Launcher, hors périmètre |
| `README.md`/`ROADMAP.md`/`AGENTS.md`/`CONTRIBUTING.md` amont | ~70 Ko | À remplacer par doc YourCut (garder l'attribution) |

### Retrait après décision produit (risque moyen)
| Élément | Taille | Arbitrage |
|---|---|---|
| `apps/effectcraft-web/` (WASM navigateur, PWA) | 840 Ko + deps | Utile seulement si YourCut vise le web ; sinon mort pour desktop/CLI. Décider avant de le porter au style Quantum |
| i18n `crates/ui-egui/src/i18n.rs` + `i18n/` (~14 langues) | 1,4 Mo | Garder FR+EN d'abord (public de Nlox), les autres langues contiennent les textes ArtCraft/AE traduits à rebrander une par une |
| Tests `crates/*/tests/` + fixtures | ~5,0 Mo | Ne pas supprimer en bloc : c'est la preuve que le moteur marche. Élaguer seulement les fixtures marketing/AE lourdes (ex. `crates/aep/tests` 1,5 Mo) si l'import AEP est abandonné |
| `crates/aep` import/export After Effects | 2,6 Mo | Valeur réelle (ouvrir des .aep) mais gros et lié à Adobe ; garder si interchange pro visé, sinon premier candidat d'élagage fonctionnel |
| `crates/pdf` 540 Ko, `crates/psd` 300 Ko, `crates/svg` 244 Ko, `crates/lottie` 224 Ko | 1,3 Mo | Imports annexes ; garder PSD/SVG (assets motion), PDF/Lottie selon besoin |
| `crates/sam2` 488 Ko + `segment` 192 Ko + `track` 632 Ko | 1,3 Mo | IA roto/tracking : utile plus tard, modèles à vérifier (licences) ; peut passer en module optionnel |
| `crates/script` (ScriptUI/ExtendScript AE) | 684 Ko | Compatibilité scripts Adobe ; risque marque + surface d'exécution. Garder seulement si compatibilité .jsx revendiquée |
| Polices `assets/fonts/` | 4,0 Mo | Inter/JetBrains/Noto réellement embarquées (`crates/text/src/fonts.rs`, `theme.rs`) : garder, mais NotoSansSymbols2 (1,2 Mo) et NotoSerif (482 Ko) à justifier ; licences OFL à conserver |
| Icônes app dupliquées (svg 351 Ko ×3 identiques, icns 698 Ko…) | 3,9 Mo | Remplacer par kit Y Nova Cut généré, une source SVG |

### À garder tel quel (cœur utilisable)
`crates/engine` (6,9 Mo), `ui-egui` (8,8 Mo, à restyler), `effects`
(3,5 Mo), `render`, `gpu`, `media`, `export`, `project`, `model`,
`keyframe`, `text`, `expr`, `automation` (MCP, 468 Ko), `host`,
`plugin`/`helper-host` (porte moteurs séparés), `apps/effectcraft`
+ `apps/effectcraft-cli`. Code mort interne faible : 37
`allow(dead_code)` surtout conditionnels wasm/plateforme, 5 TODO/FIXME
— pas de gros cadavre caché, l'élagage est surtout périphérique.

**Gain réaliste sans casser le produit : ~5,5 Mo sûrs, jusqu'à
~12 Mo si web + AEP + langues annexes sortent du périmètre.**

## 2. Textes visibles à renommer (EffectCraft / ArtCraft / After Effects)

Occurrences brutes : EffectCraft 19 423 (1 447 fichiers, surtout
identifiants `effectcraft-*` internes — **ne pas renommer les crates
en masse**, coût énorme, invisible pour l'utilisateur), ArtCraft 440
(88 fichiers), After Effects 2 487 (544 fichiers, surtout commentaires
et i18n). Cibles visibles prioritaires :

### Identité produit
- Titre fenêtre : `crates/ui-egui/src/channel.rs:49-53` `name_for`
  (« EffectCraft » / « EffectCraft Nightly ») → « YourCut AI by Quantum »
  (+ suffixe module Effets si besoin) ; titre document
  `panels/unsaved.rs` suit automatiquement.
- À propos : `panels/dialogs.rs` `about_main` — logo, nom, blurb
  « Part of the ArtCraft family », liens Discord/site/GitHub amont.
- En-tête : `header.rs:88-90` « About EffectCraft », `:360-361`
  Discord ArtCraft, logo `ARTCRAFT_MARK` (voir point critique).
- Accueil : `panels/home.rs` liens communauté, `getartcraft.com`,
  apps sœurs (`links::SIBLINGS`), « EffectCraft project ».
- Menu Aide : `crates/engine/src/cmd/help.rs:35-45` (Discord, site,
  page app, GitHub, tutoriels, feedback → issues amont).
- Liens centraux : `crates/engine/src/home/links.rs:5-12`
  (discord.gg/artcraft, getartcraft.com, github storytold) → Quantum.
- Erreurs/démarrage : `apps/effectcraft/src/main.rs` (messages
  « EffectCraft couldn't start… », report GitHub amont, Nightly),
  `crash_report.rs`, `launch_guard.rs`, `--version`
  (`build_flavor.rs`, `main.rs:420`).
- Fichiers : filtres « EffectCraft Project » (.ecproj/.ecprojx)
  `apps/effectcraft/src/file_dialogs.rs:408,419` ; décider extension
  YourCut ou garder .ecproj en compatibilité silencieuse.
- MCP : `crates/automation/src/server.rs:164` serverInfo
  name/title « effectcraft / EffectCraft (mode) », URIs
  `effectcraft://document|commands` → `yourcut://…` (casserait les
  clients existants : aucun chez nous, à faire avant exposition).
- CLI : description `apps/effectcraft-cli/Cargo.toml`, aide et
  messages `effectcraft-cli` ; binaires à renommer `yourcut-fx` /
  `yourcut` selon l'architecture retenue.
- Packaging visible : `packaging/linux/ai.storyteller.effectcraft.*`
  (Name, metainfo, MIME), `packaging/macos/Info.plist.in`,
  `packaging/windows/effectcraft.wxs` + `build.rs` VERSIONINFO
  (ProductName, LegalCopyright), AppImage `appimage.rs:12,43`
  (APP_ID `ai.storyteller.effectcraft` → identifiant Quantum).
- Dossiers utilisateur : `apps/effectcraft/src/profile_root.rs`
  (Documents/EffectCraft, Programs/ArtCraft/EffectCraft, plist) —
  nouveau profil YourCut, ne pas hériter des chemins ArtCraft.
- Web : `apps/effectcraft-web` titre, favicon, `window.effectcraft`
  API, PWA manifest (si le web est gardé).
- i18n : clés « About EffectCraft », « Join the ArtCraft Discord »,
  « EffectCraft on getartcraft.com » dans chaque langue gardée.

### After Effects / Adobe (garder seulement l'interchange honnête)
- Visible légitime : « Import Adobe After Effects Project »,
  « After Effects project » (.aep), pertes d'import `aep_losses.rs`,
  modèle de script AE dans la console — ce sont des mentions de
  compatibilité, à formuler « projet After Effects (.aep) » sans
  laisser croire à un produit Adobe.
- À retirer/neutraliser : noms d'effets copiés tels quels si marque
  Adobe (préfixes CC etc. dans `i18n/effects.rs`, sourcés depuis une
  installation AE 2026 — provenance à revoir), raccourcis/menus
  présentés comme « comme After Effects » dans l'aide visible,
  exemples `examples/ae-*.jsx`.
- Commentaires de code (majorité des 2 487 occurrences) : invisibles,
  ne pas dépenser d'effort dessus sauf fichiers touchés par ailleurs.

### Style/couleurs (rappel audit étape 4-5)
Thème local codé en dur (`crates/ui-egui/src/theme.rs`, ~280 couleurs
dans l'UI) pas encore branché au thème de suite : aligner sur les
tokens Quantum bleu royal translucide, fond modifiable, moniteur
neutre opaque. Le fond d'À propos codé en dur `dialogs.rs`
(`0x1b223c`) fait partie des surfaces à tokeniser.

## 3. Ordre recommandé
1. Fix build + identité : logo Y Nova Cut à la place d'`ARTCRAFT_MARK`,
   `name_for`, À propos, liens Quantum, APP_ID.
2. Retrait sûr (~5,5 Mo) en un commit séparé, build + tests après.
3. Décisions Nlox : web WASM oui/non, import AEP oui/non, langues
   gardées, extension projet.
4. Rebranding textes visibles par zones (menus, accueil, aide, CLI,
   MCP, packaging), i18n des langues gardées.
5. Style Quantum sur `theme.rs` puis surfaces, captures avant/après.
