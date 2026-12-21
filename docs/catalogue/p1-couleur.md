# P1 — Couleur : ACES/OCIO, scopes, qualifier (contrat)

> Zone : ce document + `yourcut/catalogue/p1_couleur/` (logique pure, tests
> purs). Aucun fichier `craft/` touché, aucun rendu, aucune lecture de
> fichier `.ocio` : ceci est le **contrat** que le moteur et les outils IA
> devront implémenter, pas l'implémentation moteur.
>
> Catalogue couvert : 444/448 (sélection/isolation par couleur), 460–462
> (ACES, gestion avancée, espaces personnalisés), 463–467 (HDR/SDR, tone
> mapping, gamma, gamut — côté règles de pipeline), 468–472 (histogramme,
> waveform, vectorscope, parade RGB, monitoring HDR — côté mesure),
> 474/478 (corrections sélectives, masques colorimétriques).
> S'appuie sur `agent_053` (matrices AP0/AP1, gamma, PQ) et `agent_054`
> (scopes 8-bit) sans les remplacer : ceux-ci calculent, celui-ci **lie**
> (config hashée, plan ordonné, point de mesure, matte définie).

## 1. Descripteur OCIO normalisé (`OcioConfig`)

Une config OCIO réelle est projetée dans un descripteur fermé :

- `colorspaces` : nom, transfert (`linear|gamma24|srgb|pq|hlg|log`),
  profondeur, `is_data` (masques/normales : linéaire par définition),
  famille. Doublons refusés **y compris à la casse près** (`ACEScg` vs
  `acescg` = ambiguïté d'outil IA, pas un détail).
- `roles` : `scene_linear` obligatoire et linéaire ; rôles standards OCIO
  ou préfixés `yc_` ; aucun rôle ne pointe vers un espace `is_data`.
- `displays` → vues : chaque vue est **soit** un view transform (+ look
  optionnel), **soit** un espace display direct (vue Raw/Log), jamais les
  deux, jamais aucun. Un look sans view transform est refusé.
- `looks` (avec `process_space`), `view_transforms` (références
  `scene`/`display`, OCIO **2.x exigé**), `active_displays/views` validés
  contre l'existant. Champs inconnus refusés à la désérialisation.
- `config_hash = sha256(JSON canonique)` : le projet épingle ce hash. Si la
  config change (autre version ACES, autre vue par défaut), le rendu doit
  échouer ou demander ré-approbation — jamais changer de couleur en silence.

### Préréglage ACES (`aces_config("1.3" | "2.0")`)

Noms **normalisés YourCut** (correspondance avec les noms exacts d'une
config OCIO amont = travail d'intégration moteur, à prouver là-bas) :
`ACES2065-1` (AP0, interchange/archive, rôle `interchange_scene`),
`ACEScg` (AP1, travail, rôle `scene_linear`), `ACEScc`/`ACEScct`
(étalonnage log, rôle `color_timing` = ACEScct), displays Rec.709 / sRGB /
Rec.2020 PQ avec vues `ACES <version>` / `Raw` / `Log`. La version ACES est
dans le nom de vue et donc dans le hash : **1.3 et 2.0 ne rendent pas la
même image** et ne sont jamais interchangeables par accident.

## 2. Plan de pipeline (`plan_pipeline`)

Produit une suite ordonnée immuable d'étapes + `plan_hash` (liable à une
approbation humaine/IA, comme les aperçus P0). Ordre canonique :
`input_transform` (IDT → espace de travail) → `look` → `view_transform` →
`display_encoding`. Règles dures, refus typés (`CouleurError.code`) :

| Cas | Règle |
|---|---|
| `purpose=data` | identité stricte : ni conversion, ni look, ni vue ; réciproquement un espace `is_data` ne peut pas passer en pipeline couleur |
| `purpose=interchange` | sortie = rôle `interchange_scene` (AP0) imposée ; ni look, ni display, ni view transform, ni tone mapping |
| `purpose=display` | display + vue + `output_space` **explicites** (aucun défaut deviné) ; sortie display non linéaire |
| Look | appliqué **avant** le view transform, et seulement si son `process_space` = espace de travail (sinon conversion explicite à demander) |
| Espace de travail | linéaire ; log d'étalonnage (ACEScct) seulement avec `allow_log_grading=True` explicite |
| Sortie PQ | `peak_nits` déclaré dans [100, 10000] obligatoire ; `peak_nits` sur une sortie non-PQ = refus |
| Vue Raw/Log | espace de sortie imposé par la vue, aucun tone mapping |

## 3. Scopes (`ScopeRequest` + calculs)

Un scope sans point de mesure est ambigu (avant/après view transform, les
chiffres n'ont pas le même sens) : `measurement_point` est obligatoire
(`scene_linear|grading|post_view_transform|display_encoded`), de même que
l'espace des coefficients de luma (`rec709|rec2020|p3_d65|acescg|aces2065_1`).
La requête est réémise dans chaque résultat.

- `histogram` : RGB + luma sur [0,1], bins 16–1024, **hors-plage comptés
  à part** (`under`/`over`, jamais écrêtés — un pixel scène-linéaire à 2,0
  doit se voir), percentiles luma p1/p5/p50/p95/p99.
- `waveform` / `parade_rgb` : min/max/moyenne par colonne (largeur
  explicite, doit diviser le nombre de pixels).
- `vectorscope` : grille Cb/Cr, chroma max, écart moyen à la ligne des
  tons chair (~123° depuis +Cb) sur les pixels de chroma ≥ 0,02 seulement
  (en dessous, l'angle n'a pas de sens ; `None` si aucun échantillon).
- `legal_range_check` : plage légale broadcast en codes Y′CbCr limités
  (16–235 / 16–240 en 8 bit, échelle 10/12 bit), **uniquement** sur signal
  `display_encoded` ; excursion maximale rapportée en codes.

## 4. Qualifier (`Qualifier`, `qualifier_matte`, `matte_stats`)

Sélection secondaire à critères multiplicatifs (ET doux), au moins un
critère actif exigé :

- **Teinte** : centre/largeur/douceur en degrés, distance circulaire
  (un rouge centré 355° couvre 0°). Un pixel gris (saturation ~0) n'a pas
  de teinte : rejeté par le critère teinte.
- **Saturation / luminance** : bandes `[lo, hi]` à trapèze doux —
  alpha = **0,5 exactement sur la frontière déclarée**, plateau à 1
  seulement si `softness ≤ (hi−lo)/2` (sinon pic < 1, assumé et documenté).
- **Échantillons RGB 3D** : distance au plus proche échantillon,
  rayon + douceur (même convention 0,5 sur le rayon).
- `invert`, `clean_black`/`clean_white` appliqués à la matte finale.
- Pixels d'étalonnage dans [0,1]³ **uniquement** : un pixel scène-linéaire
  > 1 ou négatif est refusé (`qualifier_pixel_out_of_range`) plutôt que
  deviné — convertir d'abord vers l'espace d'étalonnage du plan.
- `matte_stats` : couverture (moyenne alpha), pleinement dedans/dehors,
  partiels (bords doux). `qualifier_hash` lie les réglages exacts.

Hors contrat (à l'intégration moteur, pas ici) : denoise/blur de matte,
despill, suivi de masque (479), rendu GPU des scopes, lecture `.ocio`
réelle et mapping des noms normalisés, calibration d'écran (473, matériel).

## 5. Exemple

```python
from yourcut.catalogue.p1_couleur.couleur import (
    aces_config, plan_pipeline, ScopeRequest, histogram, Qualifier, qualifier_matte)

cfg = aces_config("1.3")
plan = plan_pipeline(cfg, "Linear Rec.709", display="Rec.709",
                     view="ACES 1.3", output_space="Rec.709 Display")
# steps: input_transform -> view_transform -> display_encoding ; plan.plan_hash

scope = histogram(pixels, ScopeRequest("histogram", "post_view_transform"))
matte = qualifier_matte(pixels, Qualifier(hue_center_deg=355, hue_width_deg=40))
```

## 6. Preuves

`python3 -m unittest yourcut.catalogue.p1_couleur.test_couleur` — tests
purs (config/refs/doublons, ordre et refus du pipeline, PQ/nits, data,
interchange AP0, scopes et hors-plage, qualifier circulaire/gris/bords
doux/échantillons, hashes stables et sensibles). Aucun commit dans cette
zone ; intégration moteur = chantier séparé qui devra prouver le mapping
OCIO réel et le rendu, pas seulement ce contrat.
