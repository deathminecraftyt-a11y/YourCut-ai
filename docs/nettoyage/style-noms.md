# YourCut — plan style Quantum, noms et icône (préparation, aucun code modifié)

Sources relues : skill `quantum-royal-glass-style`, `etape4-theme-craft.md`,
`etape5-style-tokens.md`, `etape5-fonds-modifiables.md`, `etape5-style-qa.md`.
Règle de Nlox : ne pas copier-coller tout le code, garder seulement
l'utilisable, changer style, couleurs, noms et textes des interfaces.
Ce plan dit quoi patcher, dans quel ordre, sans casser le build à chaque pas.

## 1. Identité cible

- Produit : **YourCut AI by Quantum**, icône **Y Nova Cut blanc sur noir**
  (`assets/logo/yourcut-logo-noir-blanc.svg`, PNG 16–1024, `favicon.ico`).
- Pages/modules visibles : **Montage** (base FilmCraft), **Effets**
  (base EffectCraft), **Audio** (base SoundCraft). Aucun nom Craft,
  ArtCraft, Premiere, After Effects ou Pro Tools dans l'interface, les
  titres de fenêtre, l'écran À propos (attribution factuelle seulement),
  les installeurs ni le marketing.
- Les noms internes de crates (`filmcraft-*`, etc.) ne sont **pas**
  renommés au début : renommer 90 crates casse tout et n'apporte rien à
  l'utilisateur. On renomme ce qui se voit : binaires, titres, menus,
  textes, icônes, noms de pages. Le renommage interne, si un jour, se
  fera crate par crate avec build vert à chaque pas.
- Style : bleu royal `#1D4ED8` clair / `#3B82F6` sombre, surfaces
  translucides verre dépoli, fond modifiable, clair/sombre/système,
  WCAG AA+, aucune mascotte, aucun néon, le violet Studio `#8b7cf6`
  disparaît.

## 2. Thème `quantum.royal` — ce qu'on crée

Source unique de tokens (étape 5) : un `tokens.json` maison dans
`yourcut/theme-quantum/` qui génère le CSS web et la struct Rust egui.
Aucune couleur codée en dur hors tokens dans les panneaux patchés
(grep de contrôle à chaque patch).

Tokens essentiels : accent/hover/soft/active/ring-focus, textes
primary→muted, surfaces glass (sidebar/header/card/elevated/btn/input),
bordures spéculaires, orbes 1–5, radius 14/18/22, ease 180–260 ms.
Intensités modifiables : `subtle` ~.76, `balanced` ~.52–.58 (défaut),
`crystal` ~.30–.40. Nuances : royal (défaut), saphir, ardoise, océan.

Tokens montage protégés : moniteur et scopes **neutres opaques**
(`#1A1A1A`, `#101418`), jamais translucides ni bleus derrière l'image ;
playhead accent 2 px ; sélection bordure accent ; conventions audio
vert/jaune/rouge et mute/solo/record inchangées.

## 3. Fonds modifiables (comme Quantum AI / Wiki-AI / Quantum Search)

Cinq fonds, fond de base bleu royal inchangé par défaut :
1. **Bleu royal** : dégradé + 5 orbes + ruban + particules.
2. **Couleur** : unie ou dégradé, nuances du skill.
3. **Photo** : personnelle, cover, flou et voile réglables.
4. **Vidéo muette en boucle** : personnelle, voile réglable, pause auto.
5. **Trend tactile** : orbes/particules réagissant au pointeur.

Modèle `BackgroundPrefs` dans `AppearancePrefs`
(`crates/engine/src/settings/prefs.rs`, `#[serde(default)]` pour ne pas
casser les anciens `preferences.json`) : kind, color, gradient, asset
(nom par hash dans `data_dir/backgrounds/`, jamais de chemin libre),
blur 0–40, veil 0–.85 (défaut .45), trend_intensity, pause_on_battery.
Limites import : photo ≤ 25 Mo, vidéo ≤ 200 Mo / ≤ 60 s recommandées,
messages humains, repli automatique bleu royal si fichier manquant.
Économie : local uniquement, pause vidéo/trend sans focus, pendant
export et lecture moniteur, reduced-motion, plafond 720p/30 fps,
poster en économie batterie sans perdre le réglage.
Sélecteur dans la page Apparence existante : 5 vignettes ≥ 48 dp,
aperçu immédiat, bouton « Revenir au bleu royal » toujours visible.

Limite honnête egui : pas de `backdrop-filter`. Le verre dépoli desktop
= panneaux alpha sur fond pré-flouté une fois (texture), pas un vrai
flou d'arrière-plan ; le web aura le vrai flou CSS. À prototyper et
mesurer (budget 60 fps bureau, 30 fps tablette pendant scrub/zoom).

## 4. Ordre des patchs par app (build vert à chaque pas)

Règle : un patch = une app = un build CI vert + captures avant/après.
Jamais les trois apps dans le même commit de style.

### Pas 0 — Socle tokens (aucune app touchée)
Créer `yourcut/theme-quantum/tokens.json` + générateurs CSS/Rust,
tests de contraste AA sur les paires de tokens. Build : aucun impact.

### Pas 1 — Montage (FilmCraft, le plus facile : 24 couleurs en dur)
1. Thème de suite `quantum.royal` JSON (seeds accent royal, neutres
   bleutés `#E8EFFC`/`#0B1222`, pins surfaces composites verre
   précalculés, radius 14/18/22) branché comme défaut dans
   `crates/ui-egui/src/appearance.rs`, `DEFAULT_HIGHLIGHT` → `#1D4ED8`.
   Zéro code moteur. Preuve : captures clair/sombre, CI verte.
2. Noms visibles : titre fenêtre, À propos, menus → YourCut / Montage ;
   icône Y Nova Cut (remplacer icônes app, favicon web, .desktop).
3. Chasser les 24 `Color32::from_rgb` restants vers les tokens.
4. Fonds modifiables : `BackgroundPrefs` + section Fond des réglages +
   couche fond derrière les panneaux (photo/couleur d'abord, vidéo et
   trend ensuite, chacun son patch).
5. Translucidité réelle : alpha surfaces (fork craft-libs, lever
   l'interdiction « surfaces must be opaque ») + fond pré-flouté.
   C'est le seul pas qui touche craft-libs : le faire après alignement
   des révisions craft-libs entre apps, avec prototype perf mesuré.

### Pas 2 — Effets (EffectCraft, Tokens locales, 284 couleurs en dur)
1. Nouvelles palettes `Tokens` QuantumDark/QuantumLight aux mêmes
   valeurs dans `crates/ui-egui/src/theme.rs`, défaut Quantum.
2. Noms visibles → YourCut / Effets, icône Y Nova Cut.
3. Chasser les couleurs hors Tokens panneau par panneau (captures font
   foi), ou migrer vers le thème de suite si l'amont l'a fait entre-temps.
4. Fonds modifiables : réutiliser le modèle du pas 1.4, même sélecteur.

### Pas 3 — Audio (SoundCraft, Tokens locales, 282 couleurs en dur)
1. Palettes `Tokens::dark/light` Quantum, accent royal, fonds bleutés,
   compteurs et mute/solo/record fonctionnels inchangés.
2. Noms visibles → YourCut / Audio, icône Y Nova Cut.
3. Couleurs hors Tokens panneau par panneau.
4. Fonds modifiables partagés (même réglage que Montage/Effets via le
   store de suite quand il est consommé, sinon même fichier de prefs).

### Pas 4 — Web (WebAssembly des trois apps)
Tokens CSS du skill tels quels, `#quantum-bg-stage`, vrai
`backdrop-filter`, favicon Y Nova Cut, titres Montage/Effets/Audio,
fonds modifiables persistés localement.

### Pas 5 — QA style complète (protocole étape 5.3)
Contraste AA sur pire fond (photo blanche/noire, vidéo claire) ×
clair/sombre × 3 intensités × 4 nuances ; focus 2 px accent ; cibles
≥ 44 px ; reduced-motion ; fps timeline ; tailles 390×844,
768×1024/834×1112, 1280×800→1920×1080 ; captures comparées ;
moniteur/scopes prouvés opaques ; chaque réglage visible + persistant.

## 5. Ce qu'on ne copie pas / on retire au passage

- Thèmes Craft non Quantum (studio violet, pro, classic, nord,
  gruvbox…) : ne pas les exposer dans l'interface YourCut ; les garder
  en amont seulement si le fork craft-libs les exige pour compiler.
- Textes et noms Adobe/Craft dans l'UI, écrans de démarrage, exemples
  et projets démo aux marques tierces : remplacer par des démos YourCut
  aux assets libres, ou retirer.
- Toute fonction inutilisable ou en double repérée pendant le restyle
  est signalée dans le rapport du patch, pas supprimée en silence :
  la suppression se décide avec la preuve qu'elle ne sert pas au
  montage IA (voir rapports de nettoyage des autres zones).

## 6. Non vérifié

Aucun patch appliqué, aucun rendu stylé prouvé, coût d'alignement des
révisions craft-libs non mesuré, flou egui à prototyper, API vidéo de
fond image-à-image à confirmer. Ce plan ordonne le travail ; chaque
pas exige build CI vert + captures avant d'être dit « fait ».
