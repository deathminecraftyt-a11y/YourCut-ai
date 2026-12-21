# QC déclaratif de miniature IA — prototype `thumbnail_qc_sim`

Prototype logique pure du catalogue YourCut AI by Quantum. Zone :
`yourcut/catalogue/thumbnail_qc_sim/` (`qc.py`, `fixtures.py`,
`__init__.py`, `__main__.py`, `tests/test_thumbnail_qc.py`).

## Ce que c'est, ce que ce n'est pas

Contrôle qualité (QC) **déclaratif** d'une miniature **déjà décrite par
l'hôte** : dimensions exactes, éléments bornés (texte, sujet, décor) avec
boîtes normalisées rationnelles et couleurs déclarées composante par
composante, taille d'affichage cible.

- Aucun pixel n'est lu, aucun fichier n'est ouvert, aucun média réel.
- Aucune image n'est générée ni modifiée, aucune correction appliquée.
- Aucune prédiction de clics, de vues ou de performance, et aucune ne
  peut être demandée : les champs correspondants sont refusés par nom.
- Sortie = **proposition de revue seulement** (`mode:
  proposition_revue_seulement`, `applique: false`,
  `prediction_performance: aucune`), jamais appliquée.
- Confiance : `declare_non_verifie`. Le verdict ne dit jamais
  « conforme » ni « prêt à publier ».
- Distinct des zones voisines : génération de miniature, palette de
  couleurs, composition, zones sûres, densité de texte, métadonnées de
  publication. Ici, uniquement le QC d'une description existante.
- Aucun câblage produit, aucun MCP (un seul MCP Quantum, à la toute fin
  seulement). Aucun statut de la matrice 1320 n'est promu par ce
  prototype.

## Entrée (contrat fail-closed, champs fermés à tous les niveaux)

```json
{
  "schema_version": "thumbnail-qc-sim/1",
  "espace_couleur": "srgb_8bit",
  "profil": "standard | strict",
  "dimensions":      {"largeur_px": 1280, "hauteur_px": 720},
  "affichage_cible": {"largeur_px": 320,  "hauteur_px": 180},
  "fond": {"couleur": {"r": 16, "g": 24, "b": 64}},
  "elements": [ ... 1 à 24 éléments ... ]
}
```

Élément selon le rôle fermé (`texte`, `sujet`, `decor`) :

- commun : `id` opaque ASCII `[A-Za-z0-9._-]{1,64}` (jamais un chemin),
  `role`, `boite` `{x, y, largeur, hauteur}` en rationnels exacts
  `{numerator, denominator}` normalisés : `x, y ∈ [0,1]`,
  `largeur, hauteur ∈ (0,1]`, boîte entièrement dans le cadre,
  non dupliquée (id et boîte strictement identique refusés).
- `texte` : `texte` borné (1 à 80 caractères, espaces simples, aucun
  caractère de contrôle/invisible, aucun motif de chemin/URL/secret),
  `couleur_texte` et `couleur_fond_local` `{r,g,b}` entiers 0–255,
  `contraste_declare` optionnel (rationnel 1 à 21).
- `sujet` / `decor` : `couleur_dominante` `{r,g,b}`.

Bornes : dimensions et affichage cible 16 à 7680 px entiers stricts ;
numérateurs ≤ 10 000, dénominateurs ≤ 10 000 (≤ 1 000 pour le contraste
déclaré) ; balayage d'entrée borné (profondeur ≤ 10, ≤ 5 000 nœuds).
Booléens déguisés, flottants (même entiers), chaînes numériques et
sous-classes Python sont refusés. Aucune troncature d'entrée : au-delà
des bornes, refus nommé.

### Refus nommés (aucun résultat partiel, entrée jamais mutée)

`FORBIDDEN_FIELD` (clé contenant un fragment interdit où qu'elle soit :
chemin/fichier/URL, génération/modification automatique, application,
prédiction/performance/clics/vues, identité, secret, publication…),
`UNKNOWN_FIELD`, `MISSING_FIELD`, `TYPE_INVALID`,
`BOOLEAN_NOT_ALLOWED`, `FLOAT_NOT_ALLOWED`,
`SCHEMA_VERSION_UNSUPPORTED`, `COLOR_SPACE_UNSUPPORTED`,
`PROFILE_UNKNOWN`, `ROLE_UNKNOWN`, `DIMENSION_OUT_OF_RANGE`,
`COMPONENT_OUT_OF_RANGE`, `RATIONAL_OUT_OF_RANGE`, `BOX_OUT_OF_FRAME`,
`BOX_DEGENERATE`, `DUPLICATE_ID`, `DUPLICATE_BOX`, `ID_INVALID`,
`PATH_LIKE_ID`, `TEXT_EMPTY`, `TEXT_TOO_LONG`, `TEXT_FORMAT`,
`TEXT_CONTROL_CHAR`, `TEXT_FORBIDDEN_PATTERN`, `EMPTY_LIST`,
`LIMIT_EXCEEDED`.

Le texte déclaré n'est **jamais échoé**, ni dans la sortie ni dans les
messages d'erreur ; la clé fautive d'un champ inconnu/interdit n'est pas
échoée non plus (elle pourrait porter un secret) — seul le code nommé
et un chemin générique sont donnés.

## Calculs documentés

- **Contraste WCAG recalculé** depuis les couleurs déclarées
  (linéarisation sRGB, seuil 0.03928, exposant 2.4 ; luminances
  0.2126/0.7152/0.0722), arrondi à 4 décimales puis converti en
  rationnel exact : aucune comparaison de flottants bruts ne décide.
  Texte vs fond local déclaré ; sujet vs fond global déclaré
  (descriptif). Un `contraste_declare` fourni est seulement comparé au
  recalcul (écart > 0,05 mineur, > 0,5 majeur).
- **Aires exactes** (rationnels) par élément et par rôle — sommes de
  boîtes : les recouvrements sont comptés dans chaque boîte, la somme
  peut donc dépasser le cadre. **Chevauchements** de toutes les paires
  (aire d'intersection exacte, ratio à la plus petite boîte) ; boîtes
  tangentes = aucun chevauchement.
- **Texte** : mots (séparation par espace simple), caractères, caractères
  sans espaces, mot le plus long — comptages seulement, jamais le texte.
- **Affichage cible** : échelles exactes, écart relatif de ratio
  (déformation), hauteur de boîte de texte à la taille cible en px
  exacts (proxy de lisibilité, pas une taille de police).
- **Seuils par profil fermé** : `standard` contraste texte ≥ 9/2,
  ≤ 5 mots/texte, ≤ 60 caractères au total, aire texte ≤ 2/5,
  chevauchement texte/sujet ≤ 1/4 de la boîte de texte, hauteur texte
  cible ≥ 12 px, marge de bord ≥ 1/50 ; `strict` : 7, 3, 40, 3/10,
  1/10, 16 px, 1/25. Seuils fixes : contraste sujet/fond < 3/2,
  aire sujet < 1/20, mot > 16 caractères, hauteur texte cible < 8 px
  (majeur), déformation > 1 % (mineur) / > 10 % (majeur).

## Sortie (JSON sérialisable, déterministe, idempotente)

Dimensions et ratios exacts, éléments dans l'ordre déclaré (aire,
boîte en px source, taille d'affichage, stats de texte, contraste
recalculé/déclaré/écart/seuil), totaux par rôle, chevauchements,
avertissements bornés (`majeur`/`mineur`/`info`, triés), verdict prudent
calculé **avant** toute troncature d'affichage :

- `revue_recommandee` (au moins un majeur),
- `a_verifier` (au moins un mineur),
- `aucun_ecart_detecte_sur_valeurs_declarees` (sinon ; les `info`
  comme `AUCUN_TEXTE_DECLARE` ou `TEXTE_DUPLIQUE` ne dégradent pas).

Recommandations de revue génériques déduites des codes (jamais une
modification). Toutes les listes affichées sont bornées et la
troncature est **signalée** : avertissements ≤ 50, chevauchements ≤ 50,
recommandations ≤ 10, chacun avec `total`, `affiches`, `tronque`.

Codes d'avertissement : `CONTRASTE_TEXTE_FAIBLE`,
`ECART_CONTRASTE_DECLARE`, `CHEVAUCHEMENT_TEXTE_TEXTE`,
`CHEVAUCHEMENT_TEXTE_SUJET(_FAIBLE)`, `CHEVAUCHEMENT_SUJET_SUJET`,
`TEXTE_PETIT_AFFICHAGE`, `TROP_DE_MOTS`, `MOT_TRES_LONG`,
`TROP_DE_CARACTERES`, `AIRE_TEXTE_ELEVEE`, `TEXTE_PROCHE_BORD`,
`SUJET_PETIT`, `CONTRASTE_SUJET_FOND_FAIBLE`, `DEFORMATION_RATIO`,
`AGRANDISSEMENT_AFFICHAGE`, `PROMESSE_DANS_TEXTE` (signal heuristique
non exhaustif sur quelques mots de promesse — ni modération ni
prédiction), `TEXTE_DUPLIQUE`, `AUCUN_TEXTE_DECLARE`,
`AUCUN_SUJET_DECLARE`. Les recouvrements impliquant le décor sont
listés sans avertissement (fond décoratif normal).

## Limites assumées / non vérifiés

- Tout repose sur la déclaration de l'hôte : si les boîtes, couleurs ou
  le texte déclarés ne correspondent pas à la miniature réelle, le QC
  ne peut pas le savoir (aucun pixel analysé).
- Couleurs opaques seulement : pas de canal alpha, pas de dégradé, le
  fond local du texte est une couleur unique déclarée ; le contraste
  sujet/fond suppose le fond global derrière le sujet.
- La hauteur de boîte n'est pas une taille de police ; la lisibilité
  réelle (police, graisse, contour, compression) n'est pas mesurée.
- Seuils de revue déclarative, pas une certification d'accessibilité.
- Séquences emoji avec jointure invisible (ZWJ, catégorie Cf) refusées
  par le filtre des caractères invisibles ; comptages en points de code.
- Aucune prédiction de performance, aucun verdict de publication.
- Non vérifié : intégration produit, rendu réel, appareil de Nlox,
  comportement d'un futur hôte/MCP. Prototype non commité, non poussé.

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m py_compile yourcut/catalogue/thumbnail_qc_sim/*.py \
  yourcut/catalogue/thumbnail_qc_sim/tests/test_thumbnail_qc.py
python3 -m unittest yourcut.catalogue.thumbnail_qc_sim.tests.test_thumbnail_qc
python3 -m yourcut.catalogue.thumbnail_qc_sim   # démo JSON, fixture valide
```

33 tests : calculs (contraste WCAG connu noir/blanc = 21,
#767676/blanc = 4,5422 ; aires et chevauchements exacts ; profils),
verdicts, troncatures signalées (chevauchements et avertissements),
idempotence, non-mutation, sérialisation JSON, texte jamais échoé, et
refus nommés (champs interdits/inconnus, booléens/flottants, boîtes
hors cadre/dégénérées/dupliquées, texte borné, profondeur, bornes).
