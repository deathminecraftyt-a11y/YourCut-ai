# Étape 4 (agent 1/3) — Bibliothèques partagées Craft et UI commune

Audit lecture seule du 2026-12-21, via l'API GitHub (`gh api`), aucun code
tiers exécuté, aucun push. Skill appliqué : `design-premium` (8 règles,
checklist d'audit). Objectif : savoir comment tout ajouter facilement à
YourCut (base FilmCraft/EffectCraft/SoundCraft, style Quantum bleu royal
translucide, fond modifiable comme les autres apps Quantum).

## 1. Les deux dépôts partagés

### storytold/craft-libs — le vrai socle commun
- Licence **Apache-2.0** (+ LICENSE-MIT à la racine : double licence
  MIT/Apache pour les crates), ~675 étoiles, ~190 Mo, pushs quotidiens
  (dernier le 2026-12-20).
- Monorepo Cargo (édition 2024, resolver 3), **279 crates** sous
  `crates/<nom>`, nommées `craft-<nom>`, version/licence/lints hérités du
  workspace. Première release coordonnée **v0.1.0**, Rust ≥ 1.95,
  intégrations UI sur **egui 0.36** (les apps sont déjà sur egui 0.37 via
  un fork `storytold/egui` épinglé par rev).
- Contenu très large : formats (PSD, AEP, EXR, PDF, DOCX…), couleur
  (color, color-transform, color-ui), audio (audio, audio-dsp), GPU
  (gpu, gpu-wgpu, gpu-yuv…), polices (font-*), i18n, et surtout pour nous :
  - **UI** : `ui`, `ui-widgets`, `ui-panels`, `ui-patterns`, `ui-shell`,
    `ui-canvas`, `ui-contract`, `ui-gallery`, `ui-test-kit`, `menu`,
    `dialogs`, `window`, `appkit`
  - **Thème** : `theme`, `theme-store`, `theme-editor`, `theme-cli`,
    `theme-automation`
  - **IA / agents** : `agent`, `ai`, `ai-core`, `automation`, `control`,
    `control-protocol`, `mcp`, `mcp-server`, `captions`, `asr`
  - **Suite** : `craft` (crate parapluie ré-exportant theme/ui/timeline…),
    `suite-account`, `cloud`, `cloud-ui`, `update`, `nightly`
- Gouvernance design intégrée : dossier `design/` (layers, exceptions,
  time-bounds), `design-lint.toml` + crate `design-lint`, `ATTRIBUTION.md`,
  `NOTICE`, dossier `licenses/`. C'est un design system outillé, pas
  seulement des widgets.

### storytold/craft-common-actions — CI/CD, pas du code produit
- **Aucune licence détectée** par GitHub (pas de fichier LICENSE à la
  racine) : à ne pas recopier tel quel sans clarification.
- Workflows GitHub Actions réutilisables : release multiplateforme complète
  (macOS DMG signé/notarisé, Windows MSI signé, Linux AppImage/deb/rpm/
  tar.gz, Flatpak, FreeBSD, web), caches Cargo, politiques nightly.
- Utile plus tard pour publier YourCut sur toutes les plateformes, mais
  **hors du produit** : ne pas en faire une dépendance du logiciel.

## 2. Comment les trois apps consomment le socle

| Point | FilmCraft | EffectCraft | SoundCraft |
|---|---|---|---|
| Crates internes | ~30 (engine, edit, render, codecs, captions, tts…) | ~30 (engine, effects, keyframe, track, sam2…) | 14 (engine, mix, dsp, midi, vst3/clap/au-host…) |
| UI | `crates/ui-egui` propre | `crates/ui-egui` propre | `crates/ui-egui` propre |
| craft-libs | épinglé par `rev` git précis | autre `rev` | autre `rev` |
| egui | 0.37, fork storytold épinglé | 0.37, fork, autre rev | 0.37, fork, autre rev |
| Socle UI/thème | `craft-ui`, `craft-theme` | `craft-ui`, `craft-theme`, `craft-automation`, `craft-control` | `craft-ui`, `craft-theme`, `craft-automation`, `craft-control`, `craft-mcp-server` |

Constats :
1. **Chaque app a son propre `ui-egui`** (app.rs, dock.rs, control.rs,
   agents.rs, appearance.rs…) mais toutes s'appuient sur les mêmes crates
   `craft-ui` + `craft-theme`. L'UI commune est donc réelle au niveau
   composants/tokens, pas au niveau écrans.
2. **Les revs épinglées divergent** entre les trois apps (craft-libs et
   fork egui) : pour YourCut monorepo, il faudra **aligner les trois sur
   une seule rev** et tester, sinon trois versions du socle cohabitent.
3. Le fork `storytold/egui` est une dépendance cachée du style : le
   reprendre aussi (licence egui MIT/Apache à vérifier dans le fork).
4. `appearance.rs` (FilmCraft, SoundCraft) est le point d'entrée style de
   chaque app : il lit la sélection du **theme-store de la suite**
   (`craft::theme_store`, dossier partagé, surveillance des changements),
   avec pins par app (`apps.filmcraft`) et thèmes intégrés épinglés
   (`craft.studio` pour le look Darkest, `craft.pro` pour Dark/Light).

## 3. Le système de thème : la porte d'entrée du style Quantum

`craft-theme` est **du modèle pur** (aucun egui, aucun I/O, compatible
wasm) : un thème = quelques graines (seeds) + pins optionnels ; `resolve`
avec une apparence (mode clair/sombre, contraste, taille, taille de texte,
reduced-motion) produit des **tokens** (couleurs, formes, espacements,
typographie) et des **warnings de contraste**. `craft_ui::style` convertit
les tokens pour egui. `craft-theme-store` gère les fichiers sur disque, le
dossier de suite partagé et la surveillance. Il existe même un
`theme-editor` et un `theme-cli`.

Traduction pour YourCut, avec le skill design-premium :
- **Règle 5 (cohérence, tokens partagés)** : déjà l'architecture Craft.
  Le style Quantum devient **un thème de suite** `quantum.royal` : graines
  bleu royal #1D4ED8 (clair) / #3B82F6 (sombre), surfaces translucides,
  rayons 14/18/22, pins par module (montage/effets/audio). Un seul endroit
  à modifier pour les trois apps à la fois, exactement comme les tokens
  CSS des autres apps Quantum.
- **Fond modifiable** (couleur / photo / vidéo / trend tactile, comme
  Wiki-AI, Quantum et Quantum Search) : **pas natif dans egui**. Il faudra
  ajouter une couche fond peinte derrière les panneaux (orbes/particules
  du skill royal-glass, ou image/vidéo utilisateur) et rendre les fonds de
  panneaux semi-transparents via les tokens. Limite honnête : egui n'a pas
  de `backdrop-filter: blur` natif ; le vrai verre dépoli demanderait un
  passage GPU custom (wgpu) coûteux. Approximation réaliste : panneaux
  translucides teintés bleu royal sur fond animé, sans flou d'arrière-plan,
  lisibilité WCAG vérifiée par les warnings de contraste de craft-theme.
- **Règle 2 (mouvement)** : `reduced_motion` est déjà dans le modèle
  d'apparence ; les animations 150–300 ms et le fond animé doivent le
  respecter et être désactivables (économie batterie, comme Quantum Search).
- **Règle 4 (icônes)** : vérifier la famille d'icônes de craft-ui et
  l'unifier avec le logo Y Nova Cut blanc/noir ; SoundCraft a un
  `icons.rs` propre, signe de divergence à résorber.
- **Règles 1 et 7 (feedback/annulation, pires moments)** : le socle
  `automation`/`control`/`mcp-server` et le journal YourCut doivent
  garantir undo visible et états d'erreur humains dans les trois modules ;
  `ui-test-kit` et `egui_kittest` permettent de tester ces écrans.

## 4. Comment tout ajouter facilement (recommandations)

1. **Forker craft-libs en premier** (ou le vendorer) : c'est le socle des
   trois apps ; y ajouter le thème `quantum.royal`, la couche fond
   modifiable et les composants YourCut (timeline IA, panneau agent,
   QA) comme nouvelles crates `craft-*` ou `yourcut-*`, réutilisables par
   les trois modules.
2. **Aligner les revs** : une seule rev craft-libs + une seule rev du fork
   egui pour Film/Effect/SoundCraft, `Cargo.lock` commité, build
   `--locked` (leur propre recommandation).
3. **Ne prendre que les crates utiles** : 279 crates, la plupart hors
   sujet (formats bureautique/CAO). Dépendances par crate, jamais le
   monorepo entier dans le binaire.
4. **Brancher l'IA sur le socle existant** : `craft-automation`,
   `craft-control`, `craft-mcp-server`, `agent`, `ai-core` sont déjà la
   couche agents des Craft ; les outils `yourcut.*` du MCP Quantum doivent
   s'y raccorder plutôt que réinventer un protocole.
5. **CI** : s'inspirer de craft-common-actions pour les releases
   multiplateforme, sans copier le code (licence absente) ; réécrire les
   workflows YourCut ou demander/clarifier la licence.
6. **Notices** : garder `NOTICE`, `ATTRIBUTION.md`, `licenses/` et les
   licences MIT/Apache des crates reprises ; le code Craft d'origine reste
   sous ses licences, la licence sans vente de YourCut couvre le code et
   les ajouts de Nlox.

## 5. Risques et non-vérifié

- Alpha jeune, revs divergentes entre apps, fork egui à reprendre : le
  coût d'alignement est réel et non mesuré (pas de build tenté, audit
  lecture seule).
- Verre dépoli translucide : approximation sans backdrop-blur, rendu réel
  non vérifié visuellement.
- Licence de craft-common-actions absente ; licence du fork egui non
  vérifiée dans cette passe.
- Taille : craft-libs ~190 Mo de dépôt, ne pas tout importer.
- Recherche de code GitHub rate-limitée pendant l'audit : certains détails
  internes (contenu de `crates/ui/src`, liste des thèmes intégrés) restent
  à confirmer en local après clone.
