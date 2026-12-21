# Étape 5 — Tokens de style YourCut AI by Quantum

Spécification préparée le 2026-12-21 (agent 1/3, skill
`quantum-royal-glass-style`). Objectif : le même style que les autres apps
Quantum de Nlox — **bleu royal translucide, verre dépoli, clair/sombre,
fond modifiable** — appliqué à YourCut sur base Craft (FilmCraft /
EffectCraft / SoundCraft, interface egui/Rust + version web WebAssembly).

## 1. Principes repris des autres apps Quantum

- Ancrage bleu royal : `#1D4ED8` en clair, `#3B82F6` en sombre.
- Surfaces translucides verre dépoli : sidebar/panneaux, header, cartes,
  boutons, modales, popovers — fond semi-transparent, flou 12–24 px,
  bordure spéculaire fine claire.
- Fond vivant mais calme : dégradé bleu, 5 orbes organiques floutées,
  ruban lumineux en rotation lente, particules reliées 60 fps,
  désactivable, coupé si `prefers-reduced-motion`.
- **Fond modifiable par l'utilisateur** (comme Wiki-AI, Quantum AI,
  Quantum Search) : fond de base bleu royal, ou couleur personnelle,
  photo personnelle, vidéo personnelle muette en boucle, fond trend
  tactile. Persistance locale.
- Clair / sombre / système, contraste WCAG AA+, focus visible,
  aucune mascotte, aucun néon violet/rose.
- Logo Y Nova Cut blanc sur noir inchangé (identité, pas un token).

## 2. Tokens — source unique

Une seule table de tokens, deux rendus : variables CSS pour le web,
struct Rust `QuantumTokens` pour egui. Toute couleur de l'interface doit
venir d'un token, jamais d'une valeur codée en dur dans un panneau.

### Accent et textes
| Token | Clair | Sombre |
|---|---|---|
| `accent` | `#1D4ED8` | `#3B82F6` |
| `accent-hover` | `#1E40AF` | `#60A5FA` |
| `accent-2` / `accent-3` / `accent-light` | `#2563EB` / `#3B82F6` / `#60A5FA` | idem, light `#93C5FD` |
| `accent-soft` | rgba(29,78,216,.10) | rgba(59,130,246,.16) |
| `accent-active-bg` | rgba(29,78,216,.14) | rgba(59,130,246,.22) |
| `ring-focus` | rgba(29,78,216,.32) | rgba(96,165,250,.38) |
| `text-primary` | `#0F172A` | `#F8FAFC` |
| `text-secondary` | `#334155` | `#CBD5E1` |
| `text-tertiary` | `#475569` | `#94A3B8` |
| `text-muted` | `#64748B` | `#64748B` |
| `text-inverse` | `#FFFFFF` | `#FFFFFF` |

### Surfaces verre dépoli
| Token | Clair | Sombre |
|---|---|---|
| `bg-gradient` | 135deg `#F1F5FC → #E8EFFC → #F4F7FC` | 135deg `#060A14 → #0B1222 → #080E1C` |
| `glass-sidebar` | rgba(255,255,255,.56) | rgba(11,18,34,.52) |
| `glass-header` | rgba(255,255,255,.58) | rgba(11,18,34,.54) |
| `glass-card` | rgba(255,255,255,.52) | rgba(15,23,42,.48) |
| `glass-elevated` | rgba(255,255,255,.72) | rgba(15,23,42,.72) |
| `glass-btn` | rgba(255,255,255,.42) | rgba(30,41,59,.40) |
| `glass-btn-hover` | rgba(219,234,254,.58) | rgba(59,130,246,.22) |
| `glass-input` | rgba(255,255,255,.60) | rgba(15,23,42,.56) |
| `border-glass` | rgba(255,255,255,.72) | rgba(147,197,253,.18) |
| `border-subtle` | rgba(29,78,216,.14) | rgba(147,197,253,.16) |
| `border-hover` | rgba(29,78,216,.35) | rgba(96,165,250,.44) |
| `blur` | 16 px (12 boutons, 24 modales), saturate 150–170 % | idem |
| `radius-md/lg/xl/pill` | 14 / 18 / 22 / 9999 px | idem |
| `ease` | cubic-bezier(.22,1,.36,1), transitions 180–260 ms | idem |

Intensités de translucidité modifiables (`data-glass` web / enum Rust) :
`subtle` opacité ~.76, `balanced` ~.52–.58 (défaut), `crystal` ~.30–.40.
Nuances d'accent modifiables : `royal` (défaut), `saphir`
`#3730A3/#6366F1`, `ardoise` `#0F4C81/#38BDF8`, `ocean` `#0369A1/#0EA5E9`.

### Orbes du fond
5 orbes `#1D4ED8, #3B82F6, #60A5FA, #2563EB, #1E40AF`, opacités
.24/.20/.18/.15/.14 en clair, .36/.28/.24/.20/.18 en sombre, flou
72 px clair / 82 px sombre, dérive lente 14–26 s en aller-retour,
ruban conique bleu en rotation 30 s, particules reliées désactivables.

### Tokens spécifiques montage (nouveaux, à ne pas confondre avec le chrome)
Le verre dépoli vaut pour le **chrome** (panneaux, menus, timeline
entourante). Les zones de jugement couleur restent neutres, sinon
l'étalonnage est faussé :
| Token | Valeur | Raison |
|---|---|---|
| `monitor-surround` | gris neutre sombre `#1A1A1A`, opaque, jamais translucide | jugement couleur du moniteur programme/source |
| `scopes-bg` | `#101418` opaque | lisibilité waveform/vecteurscope |
| `timeline-bg` | `glass-card` sur fond, pistes en `accent-soft` alterné | identité Quantum sans gêner les clips |
| `clip-video/audio/title/adjust` | teintes distinctes dérivées accent + neutres, texte `text-primary` | lecture rapide des types de clips |
| `playhead` | `accent` plein, 2 px, tête triangulaire | repère principal |
| `selection` | bordure `accent` 2 px + `accent-active-bg` | cohérent autres apps |
| `safe-zone` | blanc 40 % pointillé | zones sûres Shorts/TikTok |
| `vu-green/yellow/red`, `mute/solo/record` | conventions audio existantes FilmCraft (vert/jaune/rouge) | ne pas casser les repères pro |

## 3. Adaptation egui / Rust (base Craft)

Audit du code FilmCraft cloné (`.cache/audit/filmcraft`) :
- L'apparence passe par `crates/ui-egui/src/appearance.rs` : sélection de
  thème de suite (`craft.studio` sombre par défaut, `craft.pro` clair),
  mode clair/sombre/système, contraste accessible, densité, et **accent
  modifiable** déjà prévu via `appearance.highlightColor` (`#rrggbb`)
  injecté comme graine d'accent dans `RootEnv` de la bibliothèque
  partagée `craft::ui` (craft-libs).
- Préférences persistées : `appearance.*` (mode, thèmes, highlight,
  dernière sélection de suite) dans `crates/engine/src/settings`.

Plan d'intégration, du moins invasif au plus profond :
1. **Accent royal par défaut** : `DEFAULT_HIGHLIGHT` / graine d'accent =
   `#1D4ED8` clair, `#3B82F6` sombre. Zéro changement d'architecture,
   résultat visible immédiatement (sélections, toggles, liens, focus).
2. **Thème de suite `quantum.royal`** dans craft-libs (partagé
   Film/Effect/SoundCraft) : déclarer les tokens ci-dessus comme thème
   clair+sombre par défaut de YourCut, à la place de `craft.studio/pro`.
   C'est le point d'extension prévu par leur système `RootEnv`.
3. **Translucidité egui** : egui n'a pas de `backdrop-filter`. Équivalent :
   surfaces en `Color32` avec alpha (tokens glass ci-dessus) dessinées
   sur une couche de fond pré-rendue et floutée une fois (dégradé +
   orbes rasterisés en texture, re-rasterisés seulement au redimensionnement
   ou au changement de fond), bordure spéculaire 1 px, ombre douce.
   Jamais de flou par frame sur les panneaux : coût GPU maîtrisé,
   timeline et moniteur restent fluides.
4. **Fond modifiable** : réglage `appearance.background` =
   `royal` (défaut) | `color:#rrggbb` | `image:<asset_id>` |
   `video:<asset_id>` (muette, boucle, pause si reduced-motion ou
   économie d'énergie) | `trend` (tactile). Médias référencés par ID,
   jamais par chemin libre. Le fond ne passe jamais derrière le
   moniteur ni les scopes (tokens neutres opaques ci-dessus).
5. **Réglages exposés** : mode clair/sombre/système, nuance d'accent,
   intensité de verre, fond, particules on/off, reduced-motion —
   mêmes noms que les autres apps Quantum, persistés dans
   `appearance.*`, pilotables par l'IA via les outils MCP `yourcut.*`
   (écriture = approbation, comme le reste).

## 4. Adaptation web (WebAssembly / interface Quantum)

- Tokens = variables CSS du skill `quantum-royal-glass-style` telles
  quelles (`:root` + `[data-theme="dark"]`, `data-glass`, `data-accent`),
  `backdrop-filter: blur(16px) saturate(155%)` natif.
- Fond `#quantum-bg-stage` fixe, `pointer-events:none`, orbes + ruban +
  canvas particules, coupé en `prefers-reduced-motion`.
- Fond modifiable : mêmes choix que le desktop, persistance locale,
  vidéo de fond muette en boucle avec repli image.
- Même table de tokens que Rust : un fichier source
  `tokens.json` génère le CSS et la struct Rust, pour qu'aucune couleur
  ne diverge entre desktop, web, tablette et téléphone.

## 5. Vérifications exigées avant de dire « style appliqué »

- Captures clair/sombre, bureau et 390 px, panneaux + timeline + moniteur.
- Contraste WCAG AA+ mesuré sur chaque surface translucide, fond royal
  et fond photo/vidéo personnel (voile de lisibilité automatique si besoin).
- Moniteur et scopes prouvés opaques neutres, aucun bleu derrière l'image.
- Performance : timeline fluide fond animé actif, particules coupées en
  reduced-motion et en économie d'énergie.
- Aucune couleur codée en dur hors tokens (grep de contrôle dans ui-egui).
- Réglages modifiables testés : accent, verre, fond couleur/photo/vidéo/trend,
  persistance après redémarrage.

## Limites honnêtes

- Le flou verre dépoli egui est une imitation par alpha + fond pré-flouté,
  pas un vrai backdrop-filter ; le rendu web sera plus fidèle au skill.
- Le système de thèmes Craft (`RootEnv`, craft-libs) doit être audité en
  profondeur avant d'y déclarer `quantum.royal` : ce rapport fixe les
  tokens et les points d'accroche repérés, pas encore le code du thème.
- Alpha Craft : l'API d'apparence peut bouger en amont ; garder les tokens
  YourCut dans un module à nous, branché sur leurs points d'extension.
