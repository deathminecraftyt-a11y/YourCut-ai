# Contrat courbes couleur IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/color_curves_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape), aucun rendu.

Contexte (matrice 1320) : ligne 439 « Courbes RGB » et ligne 440
« Courbes de luminance », classées `codee_non_prouvee` — l'effet
lumetri existe côté FilmCraft, mais rien ne définit ce qu'une IA
envoie ni ce qu'elle reçoit en aperçu. Ce prototype fixe ce contrat
avant tout branchement moteur, dans le même esprit que
`color-scope-contract-sim.md` (même ensemble fermé d'espaces couleur).

## Principe : des points bornés monotones, un aperçu échantillonné

Entrée (`yourcut.color-curves/1`, schéma fermé) :

| Champ | Règle |
|---|---|
| `color_space` | Obligatoire, ensemble fermé : `srgb`, `rec709`, `linear_rec709`, `rec2020_pq`, `acescg`, `aces2065_1` (étiquettes, aucune transformation OCIO/ACES). Absent ou `null` → `missing_color_space` ; inconnu (casse comprise) → `unknown_color_space` |
| `channels` | Objet non vide, clés dans l'ensemble fermé `master`, `red`, `green`, `blue` ; canal absent = identité pour ce canal |
| Points par canal | 2 à 16 objets `{x, y}` exactement, `x, y ∈ [0, 1]`, premier `x = 0`, dernier `x = 1` (domaine ancré, aucune extrapolation), `x` strictement croissant avec écart ≥ 1/255 (un pas 8 bits, tolérance flottante 1e-12), `y` non décroissant (plateau accepté, descente refusée) |
| `interpolation` | Optionnel, seule valeur au contrat : `monotone_cubic` (Fritsch–Carlson) ; autre valeur → `unsupported_interpolation` |
| `sample_count` | Optionnel, entier ∈ [2, 65], défaut 17 |
| `probes` | Optionnel, ≤ 32 triplets RGB `[r, g, b] ∈ [0, 1]` synthétiques |

Sortie (`yourcut.color-curves-preview/1`) : par canal demandé, les
points normalisés, l'échantillonnage régulier de la fonction de
transfert (`sample_count` paires `[x, y]` arrondies à 1e-6) et des
statistiques (pentes de segment min/max, écart max à l'identité,
`lifts_black`, `crushes_white`, `is_identity`) ; si des sondes sont
fournies, leur transformation composée dans l'ordre déclaré
**master → canal**. Aucun pixel lu ni produit. Mesuré : entrée
maximale (4 canaux × 16 points, 65 échantillons, 32 sondes) →
réponse JSON de **8 956 octets**.

L'interpolation cubique monotone passe par les points, ne descend
jamais et ne dépasse jamais les `y` des extrémités d'un segment
(pas d'overshoot type spline libre). La pente de segment est bornée
par construction : écart `x` minimal 1/255 et `y ∈ [0, 1]` donnent
une pente maximale de 255 (mesuré).

## Refus fail-closed (codes stables, `CurveContractError`)

`request_invalid`, `unknown_keys`, `schema_mismatch`,
`missing_color_space`, `unknown_color_space`,
`unsupported_interpolation`, `missing_channels`, `unknown_channel`,
`points_invalid`, `too_few_points`, `too_many_points`,
`point_invalid`, `x_out_of_range`, `y_out_of_range`, `nan_or_inf`,
`endpoints_not_anchored`, `x_not_increasing`, `x_gap_too_small`,
`y_not_monotone`, `sample_count_invalid`, `probes_invalid`,
`too_many_probes`, `probe_out_of_range`.

Booléens, chaînes, tuples (le contrat est JSON : listes seulement),
entiers non représentables : refusés. Rien n'est trié, écrêté,
corrigé ni remplacé par un défaut en silence ; l'entrée n'est pas
mutée et la sortie est déterministe.

Choix assumés (à valider au branchement) : extrémités ancrées en
`x` (les éditeurs réels permettent de déplacer les points extrêmes
en `x` aussi ; ici `y` libre suffit pour lever les noirs / écraser
les blancs), monotonie obligatoire (pas de courbe en S inversée ni
d'effet solarisation par ce contrat), pas de canal luma séparé
(`master` joue ce rôle, cohérent avec les lignes 439/440), valeurs
hors [0, 1] refusées (pas de headroom HDR dans ce prototype).

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.color_curves_sim.test_contract
# Ran 24 tests in 0.159s — OK
```

Couverture : identité, forme en S, passage par les points,
monotonie dense (1 001 évaluations × 4 courbes dures : plateau,
saut à écart minimal, levée/écrasement), non-overshoot intra-segment,
ordre de composition master → canal prouvé par sonde discriminante,
bornes d'échantillons, taille de sortie bornée, non-mutation,
déterminisme, et chaque code de refus. Passe critique
supplémentaire hors tests : 300 courbes monotones aléatoires
(seed 20261221, 2–16 points) évaluées en 501 points chacune —
chute monotone maximale 0,0, aucune sortie de `[y_min, y_max]`.
Deux défauts trouvés par les tests puis corrigés : écart exactement
1/255 refusé par arrondi flottant (tolérance 1e-12 ajoutée) et
`color_space: null` classé `missing_color_space`.

## Non vérifiés / limites

- Aucun branchement FilmCraft/lumetri, aucun rendu, aucune capture
  avant/après : le contrat ne prouve pas que le moteur applique la
  même interpolation ni le même ordre master → canal.
- Aucune exposition MCP (dernière étape, décision Nlox) : les
  lignes 439/440 restent `codee_non_prouvee`.
- Équivalence avec les courbes d'un éditeur réel (points extrêmes
  déplaçables en `x`, courbes non monotones, HDR > 1) non traitée :
  refus explicites ci-dessus, pas des oublis.
- Aucun test sur appareil réel ni dans l'UI Quantum.
