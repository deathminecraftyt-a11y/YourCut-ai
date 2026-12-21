# Templates motion Quantum — bleu royal

Six templates originaux YourCut (titre / lower-third / outro), en JSON
agnostique du moteur de rendu (Remotion, Manim, MLT/ffmpeg ou autre) :
**formes et typographie uniquement, aucun asset tiers** — pas d'image, pas de
logo, pas de police embarquée, aucune URL. Style : bleu royal Quantum
(`#1D4ED8` clair / `#3B82F6` sombre, verre dépoli, orbes) selon le skill
`quantum-royal-glass-style` ; mouvement selon `motion-design-premium`
(ressorts vidéo damping 8–13 / stiffness 160–220, entrées décalées,
amplitudes franches, caméra vivante, jamais d'animation linéaire).

## Catalogue

| Fichier | Catégorie | Usage | Durée @30 fps |
|---|---|---|---|
| `title-royal-center.json` | titre | Carton d'ouverture centré, panneau verre | 105 f (75–120) |
| `title-royal-chapter.json` | titre | Chapitre numéroté aligné à gauche | 105 f (75–120) |
| `lower-third-royal-glass.json` | lower-third | Nom + rôle, panneau verre bas-gauche | 120 f (90–150) |
| `lower-third-royal-pill.json` | lower-third | Pilule compacte centrée | 105 f (75–135) |
| `outro-royal-cta.json` | outro | Merci + bouton d'appel à l'action | 150 f (105–150) |
| `outro-royal-credits.json` | outro | Crédits sobres, marque en texte seul | 150 f (105–150) |

`index.json` liste les six templates (id, fichier, catégorie, version).
`schema.json` documente la forme v1 pour les moteurs.
`catalogue.py` génère `yourcut/web/templates-catalogue.json` (validation
d'abord, échec fermé ; `--check` détecte toute dérive) : la vue Modèles
de la PWA y est branchée — aperçu miniature dessiné depuis les éléments
réels (boîtes 16:9, couleurs du thème), props éditables, formats, durée,
ressorts, filtre par catégorie. Le catalogue n'est jamais édité à la main.

## Formats et zones sûres

Chaque template décrit ses éléments dans trois formats, coordonnées
normalisées 0–1 : `landscape_16_9` (1920×1080), `portrait_9_16`
(1080×1920), `square_1_1` (1080×1080). FPS supportés : 24/25/30/60
(les délais et durées sont exprimés en frames à 30 fps, à convertir).

| Format | Zone sûre (x, y, l, h) | Zones évitées |
|---|---|---|
| 16:9 | 0,05 / 0,05 / 0,90 / 0,90 | bande sous-titres du bas (y ≥ 0,95) |
| 9:16 | 0,06 / 0,10 / 0,78 / 0,62 | barre du haut, rail d'actions droit (x ≥ 0,86), légende/description du bas (y ≥ 0,78) |
| 1:1 | 0,06 / 0,06 / 0,88 / 0,82 | bande sous-titres du bas (y ≥ 0,92) |

En portrait, les lower-thirds sont donc **relevés** (y ≈ 0,55) pour ne pas
passer sous l'interface des plateformes verticales. Seul le fond (orbes,
ruban) a `decorative_bleed: true` et peut déborder ; tout texte et panneau
reste dans la zone sûre et hors des zones évitées — c'est vérifié par le
validateur, pas seulement promis.

## Anatomie d'un template

- `props` : textes éditables (`name`, `label_fr`, `default`, `max_chars`,
  `required`). Les éléments texte référencent une prop via `prop`, ou portent
  un `fixed_text` (ex. « CHAPITRE »).
- `elements` : `kind` = `text` ou `shape` uniquement ; `style` par tokens de
  thème (jamais de couleur libre), taille en px à 1080p (≥ 40 px pour le
  secondaire, lisible sur téléphone), `layouts` par format, `animation`
  (entrée ressort + `idle` bob + sortie qui recouvre la scène suivante).
- `theme.tokens` : palette bleu royal fermée ; `font_stack` système
  (Inter si présente, sinon repli sans-serif), `font_bundled: false`.
- `camera` : zoom 1 → 1,03 + pan, rotation ≤ 0,4°.
- `reduced_motion` : repli `fade-only` (caméra, idle et orbes coupés).
- `contrast_pairs` : paires texte/fond vérifiées ≥ 4,5:1 (WCAG AA).

## Validation et tests

```bash
cd yourcut/templates
python3 validate_templates.py        # contrôle les 6 templates + l'index
python3 catalogue.py                 # régénère le catalogue web
python3 catalogue.py --check         # échoue si le catalogue a dérivé
python3 -m unittest test_templates test_catalogue -v
```

Le validateur (stdlib uniquement) échoue si : un élément sort de sa zone
sûre ou chevauche une zone évitée, une couleur sort de la palette bleu
royal, un contraste passe sous 4,5:1, une entrée n'est pas un ressort
(damping/stiffness hors plages vidéo), le stagger disparaît, un texte passe
sous 40 px, une durée sort de 75–150 frames @30 fps, ou une URL / un fichier
asset apparaît. Les tests incluent des cas négatifs (zone plateforme,
linéaire, hors-palette, URL) qui doivent être rejetés.

## Limites honnêtes

- Branchés à l'UI/catalogue (vue Modèles de la PWA, aperçu miniature
  dessiné depuis les éléments), mais ce ne sont toujours pas des rendus
  vidéo : aucun moteur de rendu (EffectCraft/Remotion/ffmpeg) ne les
  consomme encore, aucune vidéo ni mesure de densité de mouvement n'a
  été produite. Catégories stat/étapes/avant-après/carte du skill
  motion-design-premium : absentes, à construire (docs/parite/effets.md).
- Les zones évitées portrait sont des marges prudentes génériques, pas les
  gabarits officiels d'une plateforme précise.
- La police dépend de la machine de rendu (repli système) : la largeur des
  textes peut varier, d'où les `max_chars` à respecter.
