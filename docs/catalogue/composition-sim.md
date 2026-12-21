# Composition IA — contrat d'analyse déclarative (prototype simulé)

Prototype logique pure, **non câblé** : aucun code produit, aucun MCP,
aucun média réel. Zone exclusive :
`yourcut/catalogue/composition_sim/` + ce document. Il ne duplique ni le
reframe vertical, ni la stabilisation d'horizon, ni la détection
objets/visages/logos/texte, ni le tracking/masque, ni la miniature :
il analyse uniquement une composition **déjà décrite par l'hôte**
(boîtes sujet et lignes déclarées), sans analyser de pixels et sans
recadrer automatiquement. Aucun statut de la matrice 1320 n'est promu
par ce prototype.

## Principe

`analyze_composition(host, request) -> dict` (JSON-sérialisable,
fractions exactes en chaînes `p/q`). Origine des coordonnées : coin
haut-gauche, coordonnées normalisées dans `[0,1]`. Confiance toujours
`declare_non_verifie` : rien n'est mesuré sur un média, aucun verdict
« safe » n'est revendiqué — le meilleur verdict global est
`conforme_declare`. Sortie = proposition seulement :
recommandations bornées de revue / recadrage **à tester**, jamais
appliquées (`applique: false`, `recadrage_automatique: false`,
`suppression: "aucune"`, aucun élément désigné pour suppression). Un
recadrage futur exigerait `plan_exact` + `apercu` +
`approbation_humaine`, hors prototype.

## Entrées hôte (fermées)

- `asset_id` opaque (`[A-Za-z0-9_-]`, 64 max ; tout ce qui ressemble à
  un chemin est refusé), `frame_width`/`frame_height` entiers exacts
  16..16384, ratio du cadre entre `1/5` et `5` ; `declared_ratio`
  optionnel au format `p/q`, doit correspondre exactement aux
  dimensions.
- `subjects` : 1..32 boîtes `{subject_id, role, box, gaze?, motion?}`.
  Rôles fermés : `sujet_principal` (exactement un),
  `sujet_secondaire`, `objet`, `groupe`, `element_arriere_plan`.
  Boîtes rationnelles exactes (entier ou chaîne `p`/`p/q` canonique,
  jamais de flottant), `0 ≤ x0 < x1 ≤ 1`, `0 ≤ y0 < y1 ≤ 1`, côté
  minimal `1/1000`, ni dupliquées ni identifiants en collision.
- `gaze`/`motion` optionnels, directions fermées
  `gauche|droite|haut|bas|aucune`. Incohérences refusées : regard sur
  `objet`/`element_arriere_plan`, mouvement sur
  `element_arriere_plan`. Regard contraire au mouvement : avertissement
  (peut être intentionnel), pas un refus.
- `text_zones` optionnelles : 0..16 zones `{zone_id, kind, box}`,
  `kind` fermé `texte|captions` (pas de logo : zone déjà couverte
  ailleurs).
- `horizon` optionnel déclaré : `{y rationnel dans [0,1], tilt}` avec
  `tilt` fermé `plat|penche_gauche|penche_droite` (aucun angle mesuré).

## Demande IA (fermée)

Exactement un de : `profile` fermé (`equilibre_classique`,
`centre_documentaire`, `vertical_social`, seuils exacts intégrés) ou
`thresholds` exacts bornés (`tiers_tolerance`, `headroom_min/max`,
`look_space_min`, `balance_tolerance`, `text_overlap_max`, avec
`headroom_min < headroom_max`). `rules` : liste non vide sans doublon
parmi `regle_des_tiers`, `headroom`, `espace_regard`,
`espace_mouvement`, `equilibre`, `chevauchement_texte`, `horizon`.

## Calculs exacts (`fractions.Fraction`, aucun flottant)

Centre du sujet principal ; distance² à l'intersection des tiers la
plus proche et au centre ; distances aux lignes des tiers ; headroom
(`y0` du principal, bornes inclusives) ; espace devant/derrière le
regard et le mouvement déclarés ; équilibre des masses déclarées
(aires) gauche/droite et haut/bas, boîtes à cheval sur les médianes
coupées au prorata exact (chevauchements entre sujets signalés car
comptés double) ; chevauchement principal/zones texte en part du sujet
**et** part de la zone (verdict `a_revoir` si la part du sujet dépasse
le seuil **ou** si plus de la moitié d'une zone est sur le sujet) ;
distance de l'horizon déclaré à la ligne des tiers proche.

Verdicts par règle : `conforme` / `a_revoir` / `non_evaluable`
(direction, zones ou horizon non déclarés — jamais un `conforme`
par vacuité). Global : `a_revoir` si une règle l'est, sinon
`partiellement_evaluable` si une règle est non évaluable, sinon
`conforme_declare`. Avertissements triés, bornés à 32 avec
`avertissements_total` et drapeau de troncature ; recommandations
bornées à 16 (borne défensive : au plus une par règle) avec totaux.
Idempotence : règles/sujets permutés donnent la même sortie (ordres
canoniques). Non-mutation des entrées.

## Refus fail-closed (codes nommés, aucun résultat partiel)

`CompositionRefusal` avec `.code` : `champ_inconnu`, `champ_manquant`,
`chemin_interdit`, `recadrage_automatique_interdit`,
`suppression_interdite`, `identite_interdite` (identité/biométrie),
`booleen_deguise` (aucun booléen n'est accepté nulle part),
`flottant_ambigu` (aucun flottant nulle part),
`rationnel_invalide` (décimales, espaces, `+`, exposants, zéros de
tête, chiffres non ASCII…), `boite_hors_cadre`,
`boite_inversee_ou_vide`, `boite_dupliquee`, `sujet_duplique`,
`identifiant_en_collision`, `role_inconnu`, `direction_inconnue`,
`direction_incoherente`, `principal_unique_requis`,
`dimension_invalide/hors_bornes`, `ratio_invalide/incoherent/hors_bornes`,
`profil_ou_seuils_requis`, `profil_inconnu`, `seuil_hors_bornes`,
`seuils_incoherents`, `regle_inconnue/dupliquee`, `regles_requises`,
`zone_texte_inconnue`, `horizon_hors_cadre`,
`horizon_incline_inconnu`, `cle_invalide`, `type_invalide`,
`borne_depassee` (sujets, zones, listes, imbrication > 8,
rationnels > 10⁶ — refus nommé plutôt que `RecursionError` ou calcul
géant).

## Preuves

Depuis `~/workspace/YourCut-ai` :

```bash
python3 -m unittest yourcut.catalogue.composition_sim.tests.test_composition -v
python3 -m py_compile yourcut/catalogue/composition_sim/composition.py \
  yourcut/catalogue/composition_sim/__init__.py \
  yourcut/catalogue/composition_sim/__main__.py \
  yourcut/catalogue/composition_sim/tests/test_composition.py
python3 -m yourcut.catalogue.composition_sim   # démo fictive rejouable
```

Résultats exacts consignés dans le rapport de mission. Passe
critic-loop adversariale : imbrication hostile, clés/règles géantes
échoées, petite zone texte entièrement sur un grand sujet — corrigées
et testées.

## Limites / non-vérifiés

- Aucune mesure réelle : si l'hôte déclare des boîtes fausses, les
  verdicts sont faux avec lui (`declare_non_verifie`).
- Un seul sujet principal exigé : les compositions de groupe à sujets
  co-principaux ne sont pas modélisées.
- Équilibre = aires déclarées seulement (pas de luminance, couleur,
  profondeur ni saillance) ; horizon = ligne déclarée, pas de
  stabilisation ; texte = zones déclarées, pas d'OCR.
- Seuils des profils : choix de prototype, non validés sur de vrais
  plans ni par Nlox ; aucun branchement produit/MCP, aucune interface,
  aucun appareil réel vérifié.
