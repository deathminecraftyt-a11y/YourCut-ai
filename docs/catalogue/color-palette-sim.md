# Prototype — Contrat analyse palette couleurs IA

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/color_palette_sim/` (`palette.py`, `fixtures.py`,
`__init__.py`, `__main__.py`, `tests/test_color_palette.py`).
**Logique pure, aucun câblage produit, aucun MCP** (le MCP Quantum unique
reste la toute dernière étape), aucun commit/push par cette mission,
aucun statut de matrice promu.

## Objet et non-objet

Analyser de façon **déclarative** une palette déjà extraite par l'hôte :
couleurs dominantes, harmonie descriptive, contraste texte/fond déclaré,
cohérence entre plans. Ne duplique pas les zones existantes (scopes,
roues et courbes couleur, LUT manager, tone mapping HDR, colorisation,
thème clair/FR).

Non-objet explicite : aucun pixel lu, aucun fichier ouvert, aucune palette
réellement extraite, aucune correction couleur automatique, aucun grade
appliqué. Confiance de sortie : `declare_non_verifie`. Le verdict ne
revendique jamais « safe » : il dit seulement si les seuils déclarés sont
respectés par les valeurs déclarées, recalculées ici. Tout grade futur
exige plan exact + aperçu + approbation humaine
(`etape_suivante_grade.requis`).

## Contrat d'entrée (fail-closed)

Racine fermée : `schema_version` (= `color-palette-sim/1`), `shots`,
`request`. Tout champ inconnu (`UNKNOWN_FIELD`), manquant
(`MISSING_FIELD`) ou interdit (`FORBIDDEN_FIELD` : chemins/fichiers,
`grade`/`auto_grade`/`apply`/`correction`/`lut`, secrets, à tout niveau
et insensible à la casse) lève `PaletteContractError` avec code nommé ;
aucun résultat partiel n'est produit.

- **Plans** : 1 à 32, `shot_id`/`asset_id` opaques ASCII
  `[A-Za-z0-9._-]` (1–64 car., tout identifiant ressemblant à un chemin =
  `PATH_LIKE_ID`), `color_space` fermé = `srgb_8bit` uniquement
  (`UNSUPPORTED_COLOR_SPACE` sinon, aucune conversion prétendue),
  `shot_id` dupliqué refusé.
- **Couleurs** : 1 à 16 par plan, 256 au total. `color_id` opaque unique
  par plan, `role` fermé ∈ {`dominante`, `accent`, `texte`, `fond`},
  au moins une `dominante` par plan (`NO_DOMINANTE`), composantes
  `r`/`g`/`b` entières strictes 0–255 (booléen déguisé =
  `BOOLEAN_NOT_ALLOWED`, flottant même entier = `FLOAT_NOT_ALLOWED`,
  hors bornes = `COMPONENT_OUT_OF_RANGE`), mêmes composantes deux fois
  dans un plan = `DUPLICATE_COLOR_COMPONENTS` (doublon non déclaré ;
  la même couleur dans deux plans différents reste permise).
- **Proportions** : rationnels exacts `{numerator, denominator}`
  (numérateur 1–10000, dénominateur 1–10000, valeur ∈ ]0, 1]), somme par
  plan exactement 1 en arithmétique rationnelle
  (`PROPORTION_SUM_MISMATCH` sinon). Une fraction non réduite est
  acceptée et normalisée dans le manifeste.
- **Demande IA fermée** : `profile` ∈ {`wcag_aa_grand_texte` (3/1),
  `wcag_aa` (9/2), `wcag_aaa` (7/1), `seuils_exacts`}. Le champ `seuils`
  (`contraste_min` rationnel ∈ [1, 21], dénominateur ≤ 1000) est requis
  pour `seuils_exacts` et interdit sinon. `coherence_tolerance`
  rationnelle ∈ [0, 1]. `contrast_pairs` : 0 à 64 paires déclarées
  `{shot_id, texte_color_id, fond_color_id}` référencant un plan et des
  couleurs **de ce plan** aux rôles exacts `texte`/`fond`
  (`UNKNOWN_SHOT_REFERENCE`, `UNKNOWN_COLOR_REFERENCE`, `ROLE_MISMATCH`,
  doublon = `DUPLICATE_CONTRAST_PAIR`). Listes/tuples : seule `list`
  est acceptée (type strict, sous-classes refusées).

## Calculs déterministes documentés

- **Luminance relative et contraste WCAG** recalculés depuis les
  composantes déclarées : linéarisation sRGB (seuil 0.03928, exposant
  2.4), coefficients 0.2126/0.7152/0.0722, ratio
  `(L_clair + 0.05)/(L_sombre + 0.05)`. Le ratio est arrondi à 4
  décimales (arrondi bancaire) puis converti en rationnel exact via sa
  représentation décimale ; la décision compare ce rationnel au seuil
  exact (`>=` passe) — aucun flottant brut ne décide. Luminance du
  manifeste arrondie à 6 décimales. Valeurs connues testées :
  noir/blanc = 21, #767676/blanc = 4.5422, #777777/blanc = 4.4781.
- **Harmonie descriptive** : teinte en degrés par formule hexagonale en
  arithmétique rationnelle exacte (aucun flottant), achromatique si
  max−min ≤ 12 (seuil documenté), familles par bornes de degrés
  (rouge/orange/jaune/vert/cyan/bleu/magenta). Avertissement
  `PALETTE_FAMILIES_MANY` au-delà de 4 familles chromatiques dans un
  plan, `DOMINANTE_NOT_LARGEST` si une non-dominante dépasse la plus
  grande dominante. Aucun jugement esthétique automatisé.
- **Cohérence entre plans consécutifs** (ordre déclaré) : centroïde de
  palette pondéré par les proportions exactes, distance euclidienne RGB
  normalisée dans [0, 1] arrondie à 6 décimales, comparée (`<=`) à la
  tolérance exacte. **Ce n'est pas un Delta E perceptuel** : simple
  écart géométrique borné entre centroïdes déclarés. Un seul plan =
  avertissement `COHERENCE_NON_EVALUABLE_UN_SEUL_PLAN`.

## Sortie (proposition seulement)

Manifeste normalisé (couleurs triées par proportion décroissante puis
`color_id`, proportions réduites, pourcentages arrondis 2 décimales,
centroïdes, familles), résultats de contraste et de cohérence triés,
alertes/avertissements bornés triés par (code, plan, détail) — 50
affichés maximum, `alertes_totaux` signale total/affichés/troncature —
recommandations de revue humaine bornées (10 max, jamais appliquées),
verdict ∈ {`conforme_aux_seuils_declares`,
`conforme_aux_seuils_declares_avec_avertissements`,
`incomplet_sans_paire_contraste` (aucune paire déclarée : le contraste
n'est pas évalué, jamais « conforme »), `alertes_a_revoir`}.
`proposition_seulement: true`, `grade_applique: false` toujours.
Idempotence (même entrée ⇒ même sortie, ordre des paires sans effet) et
non-mutation de l'entrée sont testées.

## Bornes anti-abus

Plans ≤ 32, couleurs ≤ 16/plan et ≤ 256 au total, paires ≤ 64,
numérateurs/dénominateurs bornés avant toute construction de fraction
(un entier géant est refusé, pas calculé), balayage des champs interdits
itératif borné (profondeur ≤ 10, nœuds ≤ 5000, listes/objets géants
refusés avant balayage) : une entrée profondément imbriquée est refusée
proprement, sans débordement de pile.

## Preuves (2026-12-21, depuis `~/workspace/YourCut-ai`)

- `python3 -m unittest yourcut.catalogue.color_palette_sim.tests.test_color_palette -v`
  → 34 tests, OK (calculs connus, proposition, refus nommés,
  critic-loop).
- `python3 -m py_compile` sur les 5 fichiers Python → OK.
- `python3 -m yourcut.catalogue.color_palette_sim` → JSON de la fixture
  valide, verdict `conforme_aux_seuils_declares`, rejouable.
- `git status --short -- yourcut/catalogue/color_palette_sim docs/catalogue/color-palette-sim.md`
  → uniquement la zone exclusive (non commitée).

## Critic-loop (failles cherchées, corrigées et testées)

Profil manquant d'abord nommé `PROFILE_INVALID` → `MISSING_FIELD` ;
balayage qui empilait une liste géante avant de la compter → borne avant
empilement ; identifiant géant balayé avant contrôle de longueur →
longueur d'abord ; clé interdite en casse mixte (`Path`) → refusée ;
troncature d'alertes d'abord non atteinte par le test (32 alertes) →
test reconstruit à 64 alertes. Restent assumées : les clés JSON
dupliquées sont indétectables une fois l'entrée en `dict` Python (à
l'hôte de parser en fail-closed), et la fidélité de la palette déclarée
aux pixels réels n'est pas vérifiable ici — d'où « déclaré non vérifié ».

## Limites / non-vérifiés

Aucune extraction réelle, aucun rendu, aucun aperçu, aucun appareil,
aucun câblage produit ni MCP : prototype de contrat seulement. Les
profils WCAG sont des seuils de référence déclarés, pas une
certification d'accessibilité ; la distance de cohérence n'est pas
perceptuelle. Intégration future : l'hôte extrait et déclare, ce contrat
valide et propose, l'humain approuve sur aperçu avant tout grade.
