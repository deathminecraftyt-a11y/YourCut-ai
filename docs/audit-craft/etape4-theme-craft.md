# Étape 4 — Audit du système de thème/couleurs Craft et branchement du style Quantum

Agent 2/3, lecture seule, 2026-12-21. Skill appliqué :
`quantum-royal-glass-style` (bleu royal `#1D4ED8` clair / `#3B82F6` sombre,
surfaces translucides verre dépoli, fond animé orbes/ruban/particules,
clair/sombre, WCAG AA+, fond modifiable comme les autres apps Quantum :
couleur, photo, vidéo, trend tactile).
Code audité : clones superficiels dans `.cache/audit/` (filmcraft,
effectcraft, soundcraft) + craft-libs cloné dans `/tmp/craft-libs-audit`.

## Résumé en une phrase

Les trois apps n'ont **pas** le même système : FilmCraft a déjà migré vers
le **thème de suite partagé** de craft-libs (tokens sémantiques dérivés de
seeds, fichier JSON, un choix restyle toute la suite), tandis
qu'EffectCraft et SoundCraft ont chacun leur **struct `Tokens` locale
codée en dur**. Le branchement Quantum le plus propre : créer un thème de
suite `quantum.royal` (seeds bleu royal) pour FilmCraft, et aligner les
`Tokens` d'Effect/SoundCraft sur les mêmes valeurs — en sachant que la
**translucidité des surfaces est aujourd'hui interdite** par le format de
thème de suite (surfaces opaques obligatoires) et qu'egui n'a pas de
`backdrop-filter` : le verre dépoli demandera du code, pas qu'un thème.

## 1. FilmCraft — thème de suite craft-libs (le modèle à suivre)

- Dépendance : `craft = { git = "storytold/craft-libs", rev = "52b9746…" }`
  dans le `Cargo.toml` racine ; l'UI consomme `craft::theme` et
  `craft::theme_store` (`crates/ui-egui/src/appearance.rs`, 915 lignes).
- Principe (doc craft-libs `docs/suite-themes.md`) : un thème = **seeds**
  (`neutral`, `accent`, `status.good/warn/bad/info`) + **pins** d'exception
  par token sémantique (`surface.*`, `text.*`, `line.*`, `state.*`,
  `accent.*`, overlay, data, captions + forme/taille/motion/typo).
  Tout le reste est **dérivé** : rampes 12 pas, contrastes vérifiés,
  ordre de résolution seeds → rampes → pins thème → pins par app
  (`apps.<id>`) → pins haut contraste.
- Apparences : mode clair/sombre, contraste standard/haut, densité
  compact/confortable, taille de texte, reduced motion. `resolve(theme,
  appearance, app)` produit les tokens ; le pont egui est
  `craft_ui::style` (`UiTokens`, `StyleCx`).
- Thèmes intégrés (`crates/theme/themes/*.json`, format
  `craft-design-theme` v1) : studio, pro, artcraft, classic, graphite,
  soft, nord, gruvbox, solarized, tokyo-night, one-dark, adwaita, breeze…
  - `craft.studio` (défaut sombre FilmCraft) : accent `#8b7cf6` (violet !),
    neutral `#1a1a1c`.
  - `craft.pro` (défaut clair + sombre « Dark ») : accent `#378ef0`,
    neutral `#323232`, seed clair neutral `#f0f0f0`.
  - `craft.artcraft` : accent `#78adf6`, neutral `#535353` ; pins déjà
    présents pour soundcraft, photocraft, vectorcraft, wordcraft…
- Côté FilmCraft : `appearance.rs` mappe les anciennes préférences
  (`appearanceMode`, `darkTheme`, `lightTheme`, `accessibleContrast`,
  lues une fois comme seed) vers le store de suite
  (`appearance.lastSuite`), thèmes proposés Darkest/Dark/Light
  (`COLOR_THEMES`), et **accent personnalisable déjà prévu** :
  `appearance.highlightColor` (`#rrggbb`, défaut `#2f6bdf` dans
  `crates/engine/src/settings/prefs.rs`) devient l'accent via
  `root_env(...).accent(...)` — sauf si c'est la valeur par défaut, qui
  garde l'accent du thème. Réglages exposés dans
  `crates/engine/src/settings/schema.rs` (`appearance.*`).
- Couleurs codées en dur dans l'UI : seulement 24 `Color32::from_rgb`
  (8 avec alpha) dans `crates/ui-egui/src` — l'UI est presque entièrement
  tokenisée. C'est l'app la plus facile à restyler.
- Le store de suite (`craft-theme-store`) gère thèmes utilisateur,
  `selection.json`, verrou/révision et watcher : un choix dans une app
  restyle la suite. Il existe aussi `theme-editor`, `theme-cli`,
  `theme-automation` et un MCP themecraft dans craft-libs.

### Limite dure pour le glassmorphism

Le format de thème **refuse les surfaces translucides** : « surfaces
(`surface.*` except `surface.scrim`) must be opaque », validation à
l'écriture (`ThemeDef::validate`). Les pins acceptent `#RRGGBBAA`, mais
pas pour les surfaces. Donc un thème JSON seul ne peut pas donner les
panneaux translucides du skill Quantum. Options, par coût croissant :

1. **Thème opaque bleu royal** (zéro code) : seeds accent royal, neutres
   bleutés, pins surfaces aux valeurs « verre sur fond royal » précalculées
   (composite alpha fait à la main). Rendu proche, pas de vraie
   translucidité, fond animé invisible derrière les panneaux.
2. **Fork craft-libs** : lever l'interdiction d'alpha sur `surface.*`,
   faire porter l'alpha jusqu'à `UiTokens`/egui `Visuals`
   (`panel_fill`, `window_fill` acceptent l'alpha dans egui), et dessiner
   le fond Quantum (orbes/ruban/particules) derrière les panneaux dans
   chaque app. egui n'a **pas de flou d'arrière-plan** : le « verre
   dépoli » sera une translucidité nette, ou un flou pré-rendu du fond
   (le fond est généré par nous, on peut le flouter nous-mêmes une fois
   par frame à basse résolution — faisable, à prototyper).
3. Fond personnalisable (couleur/photo/vidéo/trend) : rien n'existe dans
   Craft (seul un « custom panel background color » côté EffectCraft,
   héritage After Effects). À construire dans la couche fond de l'option 2,
   réglage partagé via le store de suite pour rester cohérent entre apps.

## 2. EffectCraft — Tokens locales codées en dur

- `crates/ui-egui/src/theme.rs` (959 lignes) : `ThemeKind::{Dark, Darker,
  Light}` (look After Effects), struct `Tokens` d'environ 45 champs
  `Color32` (app_bg, header_bg, panel_bg, accent `#2d8ceb`,
  accent_hover `#4aa0f5`, textes, timeline, keyframes, labels ×17,
  radius/gap…), `Tokens::for_kind`, `from_prefs` (réglages
  `appearance.theme/darkTheme/lightTheme`, labels, luminosité
  `with_brightness` façon AE), contraste WCAG déjà calculé
  (`relative_luminance`, `contrast_ratio`).
- Application : `theme::install(ctx, &tokens, language)` +
  `apply_visuals` qui remplit egui `Visuals` (selection, hyperlink…),
  appelé depuis `header.rs` à chaque frame de chrome. Pas de dépendance
  au thème de suite (craft-libs seulement pour zip/timeline/mime/cms…,
  à une révision différente `a754ce6…`).
- 284 `Color32::from_rgb` dans l'UI : beaucoup de couleurs vivent hors
  Tokens (panneaux, graphes). Restyler = changer `for_kind` **et**
  chasser les constantes, ou migrer vers le thème de suite comme
  FilmCraft (la direction que prend la suite, à confirmer dans leur
  ROADMAP).
- Branchement Quantum immédiat : ajouter `ThemeKind::QuantumDark` /
  `QuantumLight` (ou remplacer les valeurs Dark/Light) avec accent
  `#3B82F6`/`#1D4ED8`, fonds bleutés `#0B1222`/`#F1F5FC`, textes
  `#F8FAFC`/`#0F172A` ; l'alpha est possible champ par champ
  (`from_rgba_premultiplied` déjà utilisé 51 fois) mais sans fond dessiné
  derrière, la translucidité montrera le fond de fenêtre egui, pas les
  orbes.

## 3. SoundCraft — Tokens locales, sombre par défaut

- `crates/ui-egui/src/theme.rs` (1 185 lignes) : `ThemeMode::{Dark,
  Light}` (sombre par défaut, « studio-style »), struct `Tokens` locale,
  `apply(ctx, light)` vers egui. Accent actuel `#4084c4`
  (64,132,196), accent_dark `#285c92`, fonds gris neutres
  (window 30, panel 37, toolbar 30), compteurs verts type DAW.
- 282 `Color32::from_rgb` dans l'UI, 17 avec alpha : même situation
  qu'EffectCraft.
- Le thème de suite `craft.artcraft` contient déjà des pins
  `apps.soundcraft` : la migration vers le store de suite est préparée
  côté craft-libs, pas encore consommée par l'app.
- Branchement Quantum : mêmes valeurs que ci-dessus dans les deux
  palettes `Tokens::dark/light` (le fichier centralise les palettes,
  lignes ~256+), accent royal, fonds bleutés ; garder les verts/rouges
  fonctionnels (compteurs, mute/solo/record) hors palette Quantum, comme
  FilmCraft garde ses couleurs de transport.

## 4. Plan de branchement recommandé (ordre)

1. **Thème de suite `quantum.royal`** (fichier JSON, zéro code) :
   seeds `accent #1D4ED8` (clair) / seed sombre `accent #3B82F6` via
   `dark.seeds`, neutres bleutés (`#E8EFFC` clair / `#0B1222` sombre),
   status du skill, pins `surface.*` aux composites verre précalculés,
   pins `apps.filmcraft` pour la timeline, forme radius 14/18/22.
   Le brancher comme défaut dans `appearance.rs` (`STUDIO`/`PRO` →
   `quantum.royal`, `DEFAULT_HIGHLIGHT` → `#1D4ED8`) et l'ajouter à
   `COLOR_THEMES`. Preuve : captures clair/sombre FilmCraft.
2. **Aligner EffectCraft/SoundCraft** : nouvelles palettes Tokens aux
   mêmes valeurs (accent, fonds, textes, radius), en attendant leur
   migration suite. Preuve : captures des deux apps.
3. **Fond Quantum + translucidité réelle** (code, fork craft-libs) :
   alpha autorisé sur `surface.*`, couche fond animée (orbes/ruban/
   particules, reduced-motion, désactivable) dessinée derrière les
   panneaux des trois apps, fond modifiable couleur/photo/vidéo/trend
   tactile stocké dans le store de suite, intensités
   subtle/balanced/crystal et nuances d'accent du skill comme réglages.
   C'est l'étape qui donne le vrai rendu des autres apps Quantum.
4. **Vérifications** : contrastes WCAG AA sur les deux modes (leurs
   outils de contraste existent déjà), focus visible accent, captures
   390 px/tablette/bureau, aucun néon/violet (le violet `#8b7cf6` de
   Studio disparaît avec le thème Quantum).

## Risques et inconnues

- Révisions craft-libs différentes entre apps (FilmCraft `52b9746`,
  EffectCraft `a754ce6`) : harmoniser avant de partager un thème fork.
- Le flou d'arrière-plan egui n'existe pas : translucidité nette ou flou
  maison du fond généré ; à prototyper et mesurer (perf timeline).
- Alpha + panneaux egui : vérifier que les zones non peintes ne montrent
  pas le bureau (fenêtre transparente) — le fond doit couvrir toute la
  fenêtre avant les panneaux.
- Effect/SoundCraft : part de couleurs hors Tokens à mesurer panneau par
  panneau pendant le restyle ; les captures font foi.
- Aucun code modifié ni poussé dans cet audit (lecture seule).
