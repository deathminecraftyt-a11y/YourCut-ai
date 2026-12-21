# Contrat tone mapping HDR→SDR IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/hdr_tonemap_sim/`
(code + tests) et ce document. Aucun commit/push, aucun `craft/`
touché, aucun outil MCP exposé (le MCP reste la dernière étape),
aucun rendu réel.

Contexte catalogue 1320 : lignes 463 « HDR », 464 « SDR », 465
« Tone Mapping » (`codee_non_prouvee`, outils visés
`yourcut.color.set_hdr` / `set_sdr_delivery` / `set_tone_mapping`),
plus 830/865/1149 (gestion HDR, export). FilmCraft contient déjà
PQ/HLG et des opérateurs (BT.2390, BT.2446 A, HLG OOTF) côté
moteur, non prouvés par l'IA. Ce prototype définit **le contrat
que l'IA déclare et reçoit** avant tout branchement : espaces et
transferts déclarés, paramètres bornés, aperçu scopes borné,
refus fail-closed. Il ne prouve aucune de ces lignes du catalogue.

## Déclaration fermée (aucun défaut implicite)

Schéma `yourcut.hdr-tonemap/1`, clés fermées à tous les niveaux
(clé inconnue ou manquante = refus) :

| Bloc | Déclaration obligatoire |
|---|---|
| `source` | `color_space` ∈ {`rec2020_pq`, `rec2020_hlg`}, `transfer` ∈ {`pq`, `hlg`} **cohérent avec l'espace**, `peak_nits` ∈ [100, 10000], `reference_white_nits` ∈ [50, 500] et < pic, métadonnées (voir ci-dessous) |
| `target` | `color_space` ∈ {`rec709`, `srgb`} (SDR uniquement), `transfer` cohérent (`bt1886` / `srgb`), `peak_nits` ∈ [80, 400] et **< pic source** |
| `tonemap` | `operator` fermé (voir compatibilité), `exposure_ev` ∈ [−4, 4], `target_white_level` ∈ [0,5, 0,95], `knee` ∈ [0,5, 0,98] ou `null`, `black_lift` ∈ [0, 0,1], `saturation` ∈ [0, 1,5], `gamut_clip_policy` ∈ {`clip`, `soft_desaturate`} |
| pixels | grille synthétique encodée ≤ 256×256, ≤ 16 384 pixels, codes ∈ [0, 1] |

Métadonnées fail-closed : en **PQ**, `mastering_peak_nits`
∈ [100, 10000] obligatoire ; `maxcll_nits`/`maxfall_nits`
optionnels (`null` = inconnu) mais alors cohérents :
MaxFALL ≤ MaxCLL ≤ pic déclaré, MaxFALL sans MaxCLL refusé.
En **HLG**, les trois doivent être `null` (HLG ne porte pas de
métadonnées statiques HDR10) : les déclarer est refusé
(`metadata_not_applicable`), pas ignoré.

Opérateurs et compatibilité transfert (choix du contrat) :

| Opérateur | PQ | HLG | Courbe simulée |
|---|---|---|---|
| `bt2390` | ✓ | refusé | linéaire + épaule exponentielle en **domaine PQ normalisé** par le pic déclaré, `knee` obligatoire et ≥ ancre |
| `bt2446_a` | ✓ | refusé | exponentielle ancrée |
| `reinhard` | ✓ | ✓ | `t/(t+k)` ancrée |
| `aces_fitted` | ✓ | ✓ | approximation ACES (Narkowicz), échelle résolue par bissection à la validation |
| `hlg_ootf` | refusé | ✓ | gamma système approché `1,2 + 0,42·log10(pic/1000)` puis Reinhard ancrée |

`knee` fourni à un opérateur qui ne l'utilise pas =
`inapplicable_parameter` (jamais ignoré en silence) ; `knee`
absent/`null` pour `bt2390` = `missing_parameter`.

**Ancre** : le blanc de référence déclaré doit atterrir à
`target_white_level`. À exposition 0 et lift 0, les cinq
opérateurs l'atteignent exactement (testé à 1e-5). L'ancre est
fixe : `exposure_ev` et `black_lift` la déplacent, et l'écart
réel est **rapporté** (`anchor.error`, warning au-delà de 0,02),
jamais masqué.

## Aperçu scopes borné (aucun pixel réémis)

Entrée plafonnée, sortie de taille fixe indépendante de l'entrée
(mesuré : entrée maximale 16 384 pixels → **4 675 octets** JSON,
testé < 16 384) :

- `curve_samples` : 11 points fixes d'entrée (0, 1, 10, 50, 100,
  203, 400, 1000, 2000, 4000, 10000 nits) → niveau de sortie et
  équivalent nits cible. Exemple mesuré (PQ 1000 nits, référence
  203 → 0,75, cible 100 nits) : `bt2390` donne 100→0,656,
  203→0,75, 400→0,843, 1000→0,933, 4000→0,982 (rolloff, hautes
  lumières non écrasées) ; `reinhard` 1000→0,937 ;
  `bt2446_a` 1000→0,999.
- `scopes_before` : luma moyenne/p95/p99/max en nits, % au-dessus
  du pic déclaré et du blanc de référence, histogramme 32 bins en
  code PQ de la luma, waveform ≤ 64 colonnes (max code PQ %).
- `scopes_after` : luma encodée SDR moyenne/p95/max, % écrêté
  bas/haut, % hors gamut après matrice, % touché par la politique
  gamut, nombre de canaux clippés, histogramme 32 bins, waveform
  ≤ 64 colonnes min/max/moyenne.
- `warnings` fermés : `pixels_over_declared_peak`,
  `out_of_gamut_after_matrix`, `highlight_clipping_over_5pct`,
  `anchor_error_over_0_02`. Un pixel au-dessus du pic déclaré
  n'est pas refusé : il est compté et signalé (tolérance relative
  1e-9 pour le bruit flottant au pic exact).

Chaîne de calcul simulée par pixel : décodage PQ ST 2084 ou
inverse OETF HLG par canal → luma Rec.2020 en nits → courbe
d'opérateur (rapport de luma préservant la chromaticité) →
matrice linéaire Rec.2020→Rec.709 approchée → saturation autour
de la luma → politique gamut (`clip` : clamp compté ;
`soft_desaturate` : désaturation exacte jusqu'à la frontière du
gamut, luma préservée) → encodage BT.1886 (gamma 2,4) ou sRGB.

## Refus fail-closed (codes stables)

`schema_invalid`, `unknown_keys`, `missing_parameter`,
`missing_source_space`, `unknown_source_space` (y compris espace
SDR en source, casse, type non-texte), `transfer_mismatch`
(PQ déclaré HLG ou l'inverse : jamais deviné), `target_not_sdr`,
`target_peak_not_lower`, `unknown_operator`,
`incompatible_operator`, `parameter_out_of_bounds`,
`parameter_invalid` (booléen/chaîne), `inapplicable_parameter`,
`anchor_invalid` (knee < ancre, knee inatteignable en domaine PQ,
ancre ACES impossible, référence ≥ pic), `metadata_missing`,
`metadata_inconsistent`, `metadata_not_applicable`,
`unknown_gamut_policy`, `dimensions_invalid`, `too_many_pixels`,
`pixels_invalid`, `nan_or_inf`, `value_out_of_hard_range`
(code encodé hors [0, 1]). Toute donnée invalide refuse **toute**
la demande : aucun pixel ignoré, aucun paramètre corrigé.

## Preuves (exécutées le 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.hdr_tonemap_sim.test_contract
# Ran 18 tests in 0.675s — OK
```

18 tests : points PQ connus (100 nits → code 0,508078 ;
1000 → 0,751827 ; code 0,5 → 92,246 nits ; aller-retour exact),
points HLG (0,5 → 1/12 de scène ; 1,0 → 1,0), ancre exacte des
5 opérateurs, courbe monotone bornée et rolloff BT.2390 en
domaine PQ (400 nits < 0,9 ; 1000 nits ∈ ]0,9, 1[), noir +
blanc de référence calculés à la main (luma encodée moyenne
= ½·0,75^(1/2,4)), lift rapporté dans l'ancre, exposition +1 EV
déplaçant l'ancre avec warning, aperçu HLG (moyenne
(1000/12 + 1000)/2 nits), hors-gamut rouge Rec.2020 saturé en
`clip` (canaux clippés > 0) vs `soft_desaturate` (0 canal
clippé), saturation 0 → gris neutre sans hors-gamut, pixel
10000 nits sur pic déclaré 1000 compté/signalé sans refus,
cible sRGB (OETF piecewise vérifiée), payload borné à entrée
maximale + déterminisme + absence de pixels en sortie, et tests
négatifs couvrant chaque famille de refus ci-dessus.

Passes critiques appliquées avant livraison (échecs réels
corrigés, pas seulement relus) : (1) l'exposition s'annulait
exactement car l'ancre était déplacée avec elle → ancre fixe,
écart rapporté ; (2) double application du `black_lift` aux
canaux → gris neutre exactement au niveau déclaré ; (3) courbe
BT.2390 en domaine linéaire écrasant tout dès 400 nits (0,998)
→ domaine PQ normalisé (0,843) ; (4) comptage « au-dessus du
blanc de référence » sensible au bruit flottant → tolérance
relative 1e-9 ; (5) bissection ACES par pixel → résolue une
seule fois à la validation.

## Non vérifié / hors périmètre (explicite)

- **Aucun rendu réel** : FilmCraft/FFmpeg/OCIO ni lus ni appelés ;
  aucun média HDR réel, aucune frame, aucun export, aucune
  métadonnée écrite dans un conteneur (mdcv/clli), aucun écran
  HDR/SDR de contrôle. Les lignes 463/464/465 du catalogue
  restent `codee_non_prouvee`.
- **Aucune conformité normative revendiquée** : les noms
  `bt2390`/`bt2446_a`/`hlg_ootf` désignent des courbes simulées
  ancrées, pas les EETF/OOTF des recommandations ITU-R (pas de
  maxRGB, pas de knee BT.2390 officiel en fonction du pic
  mastering/cible, pas de OOTF HLG complet avec gamma système
  sur la luminance de scène, pas de BT.2446 méthode A réelle).
- Décodages PQ/HLG par canal et matrice Rec.2020→Rec.709
  approchée (coefficients repris de mémoire, non revérifiés
  contre une référence) ; pas de gestion des primaires DCI-P3,
  pas d'ACES/OCIO réel, pas de LUT, pas de gamut mapping
  perceptuel, pas de dithering 8/10 bits, pas de plage
  limitée/pleine (codes supposés pleins [0, 1]).
- Le pic HLG est traité comme un pic absolu en nits multipliant
  la lumière de scène : simplification du prototype (HLG est
  relatif à l'écran), à revalider avec le moteur.
- Aucune exposition MCP, aucun branchement au contrat scopes
  couleur (`color_scope_contract_sim`) ni au contrat couleur P1 :
  la jonction (descripteur d'espace partagé, point de mesure)
  reste à décider à l'intégration.

## Suite recommandée

1. Brancher l'aperçu sur une vraie frame FilmCraft HDR (PQ et
   HLG) en gardant ce schéma de déclaration/sortie, et comparer
   les scopes simulés aux scopes moteur sur mire HDR.
2. Remplacer les courbes simulées par les opérateurs moteur
   réels (BT.2390/BT.2446/HLG OOTF de `craft/filmcraft/crates/
   color`) derrière les mêmes noms et bornes, avec test de
   conformité sur valeurs de référence ITU.
3. Prouver une livraison SDR Rec.709 depuis source HDR réelle
   (export + contrôle scopes/capture) pour faire passer les
   lignes 464/465 en `disponible_prouvee_ia`.
4. N'exposer en MCP qu'en dernière étape, derrière plan +
   approbation, comme le reste de `yourcut.*`.
