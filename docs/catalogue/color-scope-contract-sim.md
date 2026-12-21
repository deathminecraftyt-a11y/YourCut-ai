# Contrat scopes couleur IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/color_scope_contract_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte (synthèse P0/P1, chantier Couleur) : FilmCraft a une couleur
large mais les scopes ne sont pas branchés à l'IA, et OCIO/ACES est
absent de FilmCraft. Ce prototype définit **ce que l'IA reçoit** pour
juger un étalonnage, avant tout branchement moteur.

## Principe : des données bornées, pas d'image libre

L'entrée est une grille de pixels synthétiques plafonnée
(≤ 256×256, ≤ 16 384 pixels). La sortie ne contient **aucun pixel**,
seulement des agrégats de taille fixe, indépendante de l'entrée :

| Scope | Forme bornée |
|---|---|
| Histogramme | R, G, B, luma : 32 bins en fractions + fractions `under`/`over` par canal |
| Waveform | ≤ 64 colonnes : luma min/max/moyenne en % de la plage nominale |
| Vectorscope | grille 16 secteurs de teinte × 4 anneaux de saturation (fractions) + fraction centre, centroïde U/V, saturation moy./max |
| Résumé | RGB moyen, luma moyenne, % écrêté bas/haut, % hors plage |

Mesuré : entrée maximale (16 384 pixels) → réponse JSON de
**3 524 octets** (testé < 16 384). Fractions arrondies à 1e-6 :
leur somme vaut 1 à ~3e-5 près, pas exactement.

Calculs de référence : luma selon les primaires de l'espace déclaré
(Rec.709/sRGB 0,2126/0,7152/0,0722 ; Rec.2020 ; ACEScg ; ACES2065-1),
U = B−Y, V = R−Y, saturation = hypot(U, V), anneaux à
0,05/0,2/0,4/0,7. C'est une **référence simplifiée**, pas un
vectorscope broadcast étalonné (pas de cibles 75 %/100 %, pas de
ligne des tons chair).

## Règles fail-closed

- **Espace couleur déclaré obligatoire**, ensemble fermé :
  `srgb`, `rec709`, `linear_rec709`, `rec2020_pq`, `acescg`,
  `aces2065_1`. Absent → `missing_color_space` ; inconnu (y compris
  casse différente, type non-texte) → `unknown_color_space`. Aucun
  défaut implicite : un scope sans espace déclaré est inutilisable.
- **Point de mesure obligatoire** : `source`, `pre_lut`, `post_lut`,
  `display` (reprend l'exigence du contrat couleur P1).
- **LUT par hash + licence uniquement** : `sha256` (64 hex, normalisé
  en minuscules), licence dans une liste fermée (`CC0-1.0`, `MIT`,
  `Apache-2.0`, `BSD-3-Clause`, `proprietary-licensed`),
  `licence_verified` strictement `true`, attribution bornée
  (≤ 200 caractères, sans contrôles) obligatoire hors CC0,
  `strength` ∈ [0, 1]. Aucun chemin ni contenu de LUT n'est accepté
  (clé `path` = refus `unknown_keys`). Non licenciée/non vérifiée →
  `lut_unlicensed`, jamais dégradée en « sans LUT ».
- **Données refusées en bloc** : NaN/±Inf (`nan_or_inf`), booléens,
  chaînes, valeurs hors bornes physiques dures [−4, 16]
  (`value_out_of_hard_range`), dimensions incohérentes, clés
  inconnues (schéma fermé `yourcut.color-scopes/1`). Les valeurs
  finies hors plage nominale [0, 1] ne sont **pas** refusées : elles
  sont comptées `under`/`over` et en % hors plage, car c'est
  exactement ce qu'un scope doit montrer (écrêtage, headroom).
- Chaque refus est une `ScopeContractError` avec `code` stable.

## Comparaison avant/après chiffrée

`compare_before_after` exige mêmes dimensions, même espace, même
point de mesure (sinon l'écart mesurerait le contrat, pas
l'étalonnage) ; seule la LUT peut différer, rapportée par hash.
Sortie chiffrée : Δ luma moyenne, Δ RGB moyen, écart absolu
moyen/max, % de pixels changés (seuil 0,01), distance L1 normalisée
des histogrammes luma (0 = identique, 1 = disjoint), Δ % écrêté
bas/haut (points de %), déplacement du centroïde vectorscope,
Δ saturation moyenne, résumés avant/après.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.color_scope_contract_sim.test_contract
# Ran 20 tests in 0.308s — OK
```

20 tests : références calculées à la main sur pixels synthétiques
(blanc, noir+blanc, rouge pur — Y = 0,2126, U = −0,2126, V = 0,7874,
saturation 0,815596, secteur 4/anneau 3 —, gris neutre, hors-plage),
comparaison noir→blanc (tous les deltas = 1 / 100 %), déterminisme,
payload borné à entrée maximale, et tests négatifs : espace
absent/inconnu/non-texte, NaN/Inf (y compris un seul pixel au milieu
d'une image valide), booléen/chaîne/valeur absurde, dépassement de
pixels, schéma fermé, point de mesure invalide, LUT non licenciée /
non vérifiée / hash invalide / chemin / force NaN, comparaisons
incohérentes (dimensions, espace, point).

Passe critique appliquée avant livraison : `color_space` non
hashable (liste) plantait au lieu de refuser → garde de type +
test ; attribution CC0 non bornée → bornée dans tous les cas + tests.

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu Craft** : FilmCraft n'est ni lu ni modifié ; les
  scopes GPU réels, leur point de prélèvement dans le pipeline et
  leur coût restent à faire côté moteur.
- **Aucun OCIO/ACES réel** : les noms d'espaces sont des étiquettes
  du contrat avec coefficients de luma ; aucune transformation
  (IDT/look/view/display), aucune lecture `.ocio`, aucun mapping
  vers une config amont. Dire « acescg » ici ne prouve rien sur un
  rendu ACES.
- **Aucune LUT réelle** : ni lecture `.cube`, ni application, ni
  vérification que le hash correspond à un fichier, ni contrôle
  juridique des licences — `licence_verified` est une assertion de
  l'appelant, à brancher sur le chantier licence.
- Aucun média réel, aucune frame vidéo, aucun échantillonnage
  temporel (un scope par image déclarée, pas de suivi dans le temps),
  aucune exposition MCP, aucun branchement au contrat couleur P1
  (`p1_couleur/`) — la jonction des deux contrats (descripteur OCIO
  + scopes) reste à décider à l'intégration.
- La plage nominale [0, 1] pour les espaces ACES est une convention
  du prototype ; les plages réelles par espace sont à fixer avec le
  moteur OCIO.

## Suite recommandée

1. Brancher l'échantillonnage sur une vraie frame FilmCraft au point
   de mesure déclaré, en gardant ce schéma de sortie tel quel.
2. Remplacer les étiquettes d'espaces par le descripteur OCIO fermé
   du contrat P1 couleur (`config_hash`) quand OCIO existera.
3. Faire porter `licence_verified` par le registre du chantier
   licence, pas par l'appelant.
4. N'exposer en MCP qu'en dernière étape, derrière plan +
   approbation, comme le reste de `yourcut.*`.
