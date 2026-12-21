# Contrat roues couleur lift/gamma/gain IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/color_wheels_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte : fonctionnalité **441 « Roues chromatiques »** de la matrice
1320 (`codee_non_prouvee` : roues lift/gamma/gain présentes côté
FilmCraft, `yourcut.color_update` sections.wheels proposé, preuve
IA→rendu avant/après encore à faire). Ce prototype définit **le
contrat de paramètres** qu'une IA envoie et l'aperçu qu'elle reçoit
avant tout rendu. Il ne change pas le statut de la fonctionnalité :
aucun rendu réel n'est prouvé ici.

## Paramètres bornés (tous obligatoires, aucun défaut implicite)

Schéma fermé `yourcut.color-wheels/1` :

| Champ | Bornes | Sens |
|---|---|---|
| `color_space` | ensemble fermé : `srgb`, `rec709`, `linear_rec709`, `rec2020_pq`, `acescg`, `aces2065_1` | espace déclaré dans lequel les triplets dérivés ont un sens (mêmes étiquettes que le contrat scopes) |
| `strength` | [0, 1] | force globale des trois roues |
| `wheels.lift` (ombres), `wheels.gamma` (tons moyens), `wheels.gain` (hautes lumières) | chacune `{x, y, luma}` | les trois roues sont obligatoires |
| `x`, `y` | [-1, 1] chacun **et** x²+y² ≤ 1 | position dans le disque de la roue : magnitude = saturation du déplacement, angle = teinte |
| `luma` | [-1, 1] | curseur de luminosité associé à la roue |

Valeurs normalisées arrondies à 1e-6 (−0,0 → 0,0) ; un déplacement
inférieur à l'arrondi devient neutre.

## Aperçu paramètres (`preview_wheels`, aucun rendu)

Pour chaque roue : rôle tonal, `x/y/luma` normalisés, magnitude,
`hue_deg` ∈ [0, 360) (`null` au centre), direction RGB opponent de
la teinte θ — (cos θ, cos(θ−120°), cos(θ+120°)), somme nulle, θ=0
pousse le rouge — et triplet effectif dérivé. Dérivation de
référence : par canal, `s = strength × (direction × magnitude +
luma) / 2` ∈ [−1, 1], puis

- lift → `offset_rgb = s/2` ∈ [−0,5 ; 0,5] ;
- gamma → `exponent_rgb = 2^(−s)` ∈ [0,5 ; 2] ;
- gain → `multiplier_rgb = 2^s` ∈ [0,5 ; 2].

Neutre (roues au centre, luma 0) ou `strength = 0` = identité
exacte (offset 0, exposant 1, multiplicateur 1), signalée par
`identity: true`. `rendered: false` est toujours présent : l'aperçu
décrit les paramètres, pas une image. Réponse JSON mesurée :
**795 octets** sur un exemple complet (testé < 4 096), taille fixe
indépendante de toute entrée média — il n'y a aucune entrée média.

Avertissements déterministes, liste bornée : `strength_zero_identity`,
`<roue>_at_disk_edge` (magnitude ≥ 0,99), `<roue>_luma_at_limit`
(|luma| ≥ 0,99), `lift_strong_offset` (|offset| ≥ 0,4),
`gamma_strong_exponent` / `gain_strong_multiplier` (triplet hors
[2/3 ; 1,5]). Exemple vérifié : lift x=1 (rouge plein) → direction
(1 ; −0,5 ; −0,5), offset (0,25 ; −0,125 ; −0,125), avertissement
`lift_at_disk_edge`.

`diff_wheels(avant, après)` : écart de paramètres chiffré (deltas
x/y/luma, distance de déplacement, deltas des triplets effectifs,
`changed`, identité avant/après), même espace couleur exigé —
comparer deux espaces mesurerait le contrat, pas le réglage.
`neutral_wheels(espace)` fournit la demande identité.

## Refus fail-closed

Chaque refus est une `WheelsContractError` avec `code` stable, la
demande entière est rejetée, rien n'est clampé ni complété :

- espace absent/vide → `missing_color_space` ; inconnu, casse
  différente ou non-texte → `unknown_color_space` ;
- schéma différent → `schema_invalid` ; clés inconnues à tout niveau
  (y compris un `path` de LUT) → `unknown_keys` ;
- roue manquante → `wheel_missing` ; champ manquant dans une roue →
  `wheel_incomplete` ; `strength` absent → `strength_missing` ;
- booléen/chaîne → `not_a_number` ; NaN/±Inf → `nan_or_inf` ;
- hors bornes → `out_of_bounds` ; x et y dans [-1, 1] mais hors du
  disque (ex. 0,8/0,8) → `outside_wheel_disk` ;
- diff entre espaces différents → `color_space_mismatch`.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.color_wheels_sim.test_contract
# Ran 21 tests in 0.008s — OK
```

21 tests : références calculées à la main (neutre identité, lift
rouge plein, gamma/gain luma seul → 2^∓0,5 = 0,707107, teinte 90°,
strength 0,5 et 0, bornes des triplets sur balayage, avertissements
forts, bord du disque accepté, diff neutre→rouge et identique,
déterminisme, JSON borné) et refus (espace absent/inconnu/non-texte,
schéma, clés inconnues, pièces manquantes, booléen/chaîne/NaN/Inf,
hors bornes, hors disque, diff d'espaces).

Passe critique appliquée avant livraison : clés inconnues de types
mixtes (ex. `1` et `"zzz"`) plantaient le tri au lieu de refuser →
tri par `repr` + test ; teinte 359,99994° arrondie à 360,0 hors de
[0, 360) → ramenée à 0 + test.

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu réel** : FilmCraft n'est ni lu ni modifié dans cette
  zone ; la dérivation opponent/exposant ci-dessus est une référence
  du contrat, **pas** la formule du moteur (pondérations tonales
  réelles lift/gamma/gain, ordre des opérations, clipping et gamut
  restent à aligner sur `craft/` à l'intégration, puis à prouver
  IA→rendu avant/après sur clip réel — c'est la preuve manquante de
  la fonctionnalité 441).
- **Aucun OCIO/ACES réel** : les espaces sont des étiquettes fermées,
  aucune transformation ni lecture de config ; dire `acescg` ici ne
  prouve rien sur un rendu ACES.
- Aucun média, aucune frame, aucun scope de contrôle (le contrat
  scopes voisin couvre la mesure ; la jonction roues→scopes avant/
  après reste à décider), aucune exposition MCP, aucun branchement à
  `yourcut.color_update`.
- Les bornes (offset ±0,5, exposant/multiplicateur [0,5 ; 2]) sont
  des conventions du prototype à confronter aux plages réelles du
  panneau FilmCraft avant de les figer dans le contrat public.

## Suite recommandée

1. Aligner la dérivation sur les paramètres réels des roues
   FilmCraft (noms, plages, pondérations) sans changer la forme du
   contrat (schéma fermé, refus, aperçu borné).
2. Brancher derrière plan + approbation dans `yourcut.color_update`
   sections.wheels, puis prouver avant/après sur clip réel avec le
   contrat scopes.
3. N'exposer en MCP qu'en dernière étape, comme le reste de
   `yourcut.*`.
