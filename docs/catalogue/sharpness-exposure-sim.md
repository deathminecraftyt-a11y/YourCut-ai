# Contrat analyse netteté/flou et exposition IA — prototype

Prototype logique pure : `yourcut/catalogue/sharpness_exposure_sim/`
(`contract.py`, `test_contract.py`, `__main__.py` de démo).
Aucun branchement produit ni MCP, aucun statut de matrice promu.

## Idée

Une IA de montage doit pouvoir juger si un plan déclaré est flou,
sous/surexposé, écrêté ou bruité **sans recevoir de pixels et sans
pouvoir corriger quoi que ce soit**. L'hôte déclare des métriques
calculées ailleurs ; le contrat vérifie leur cohérence, calcule un
verdict de revue exact et propose des recommandations de revue
humaine. Rien n'est appliqué, supprimé ni publié.

Confiance explicite : `trust = "declared_unverified"`,
`trust_label_fr = "déclaré non vérifié"`,
`measurement = "none_declared_metrics_only"`. Aucune mesure réelle
n'est prétendue par ce module.

## Entrée (`schema = "yourcut.sharpness-exposure/1"`)

- `asset` : `asset_id` opaque borné (aucun chemin), `kind` fermé
  `image`/`video`, `width`/`height` entiers bornés (16..16384,
  ≤ 67 108 864 pixels déclarés, aspect ≤ 32:1), `color_space` et
  `gamma` déclarés dans des ensembles fermés et cohérents entre eux
  (`srgb/srgb`, `rec709/gamma22|gamma24`, `rec2020_pq/pq`,
  `rec2020_hlg/hlg`, `acescg/linear`, `linear_srgb/linear`),
  `label` optionnel borné sans chemin, `frame_count` optionnel borné
  (1 pour une image).
- `samples` : 1..512 échantillons déclarés ; une image en déclare
  exactement 1 (index 0). Index strictement croissants, sans doublon,
  dans `frame_count` si déclaré. Chaque échantillon porte, en
  rationnels exacts dans [0, 1] écrits `"num/den"` (ou entier strict
  0/1) : `sharpness`, `mean_luminance`, `luminance_p05/p50/p95`,
  `clip_black_fraction`, `clip_white_fraction`, `noise_level`.
- Exactement un de `profile` (fermé : `standard_review`,
  `strict_review`, `lenient_review`) ou `thresholds` explicites
  bornés (`sharpness_min`, `luminance_min < luminance_max`,
  `clip_black_max`, `clip_white_max`, `noise_max`,
  `max_flagged_fraction` ; bornes ouvertes là où 0/1 rendrait le
  critère toujours vrai ou toujours faux).
- `claimed_verdict` optionnel : jamais cru. Le verdict est recalculé
  depuis les métriques ; un désaccord est refusé
  (`claimed_verdict_mismatch`), sans résultat partiel.

## Refus fail-closed (codes stables)

Champs inconnus ou manquants, clés de chemin/URL (`path_not_allowed`)
ou d'action automatique — correction, suppression, publication,
exécution (`forbidden_action`), flottants (`float_not_allowed`),
booléens déguisés (`boolean_not_allowed`), types non JSON, entiers
géants, chaînes trop longues ou à caractères de contrôle/surrogate,
fractions hors [0, 1] ou mal formées (décimales `"0.8"` refusées),
percentiles non monotones, fractions écrêtées sommant > 1,
incohérences exactes (moyenne hors
`[clip_white, 1 − clip_black]`, écrêtage majoritaire contredisant la
médiane, extrémités 0/1 incohérentes), échantillons dupliqués ou non
monotones, dimensions/aspect/frame_count incohérents, espace
couleur/gamma inconnus ou incohérents, profil inconnu, seuils hors
bornes utiles, plus de 512 échantillons, JSON > 262 144 octets,
profondeur/noeuds bornés.

## Calculs exacts et verdict

Aucun flottant en entrée ni en sortie : tout est `Fraction`, émis en
chaînes canoniques réduites `"num/den"`.

- Agrégats par métrique : min, médiane (exacte, y compris nombre
  pair), max. Pas de moyenne : la somme de 512 rationnels à
  dénominateurs premiers distincts ferait exploser le dénominateur
  exact (trouvé en critic-loop, voir tests).
- Critères fermés par échantillon : `blurry`, `underexposed`,
  `overexposed`, `black_clipping`, `white_clipping`, `noisy`
  (comparaisons strictes : l'égalité exacte au seuil ne signale
  pas), avec compte et fraction signalée exacts par critère.
- Avertissements doux : `low_dynamic_range` (p95−p05 < 1/20),
  `luminance_skew` (|moyenne−p50| > 2/5),
  `insufficient_sample_coverage` (vidéo < 3 échantillons).
- Échec dur : netteté < moitié du seuil, luminance au-delà de la
  moitié du chemin vers 0/1, écrêtage/bruit au-delà de la moitié du
  chemin vers 1.
- Verdict fermé `safe` / `uncertain` / `unsafe` : `unsafe` si échec
  dur, ou si au moins 2 échantillons signalés dépassent
  `max_flagged_fraction` (un échantillon unique ne peut pas établir
  une proportion : modérément signalé, il reste `uncertain`) ;
  `uncertain` si un avertissement existe ; `safe` sinon.
- Pire échantillon : plus de drapeaux, puis sévérité exacte (somme
  des dépassements) la plus grande, puis plus petit index.
- Avertissements triés par code, indices tronqués à 20 avec totaux
  réels (`sample_indices_total`, `truncated`) ; plafonds
  avertissements (16) et recommandations (8) avec totaux et drapeaux
  de troncature — au-dessus du nombre de codes distincts atteignables
  aujourd'hui (11 et 7).

## Sortie : proposition seulement

Recommandations fermées de revue humaine (`verify_focus`,
`verify_exposure`, `check_source_clipping`, `check_source_noise`,
`provide_more_declared_samples`, `consider_alternative_source`,
`human_review_required`), chacune `applied: false`.
`proposal_only: true`, `automatic_actions: []`,
`asset_designated_for_deletion: false`, et toute correction future
exige `["exact_plan", "preview", "human_approval"]`.
Idempotence et non-mutation des entrées testées.

## Limites / non-vérifiés

- **Aucun pixel réel** : les métriques sont déclarées par l'hôte et
  non vérifiées ; un hôte malhonnête ou un calculateur amont faux
  produit un verdict faux. La cohérence interne est vérifiée, pas la
  vérité.
- **Seuils provisoires à calibrer** sur de vrais médias (profils,
  échec dur, avertissements doux, couverture vidéo ≥ 3) avant tout
  usage produit ; l'échelle de `sharpness`/`noise_level` dépend du
  calculateur amont, non défini ici.
- Une image = 1 échantillon : pas d'analyse par zones/régions.
- Le `label` est une donnée non fiable bornée, jamais une instruction
  pour l'IA aval. Les clés JSON dupliquées relèvent du parseur hôte
  (l'entrée est un objet déjà parsé).
- Aucun branchement MCP/produit, aucune correction, suppression ou
  publication ; aucun statut de matrice promu par ce prototype.

## Preuves

Depuis la racine du dépôt :

```bash
python3 -m unittest yourcut.catalogue.sharpness_exposure_sim.test_contract
python3 -m py_compile yourcut/catalogue/sharpness_exposure_sim/contract.py \
  yourcut/catalogue/sharpness_exposure_sim/__init__.py \
  yourcut/catalogue/sharpness_exposure_sim/__main__.py \
  yourcut/catalogue/sharpness_exposure_sim/test_contract.py
python3 -m yourcut.catalogue.sharpness_exposure_sim
```

La démo utilise des métriques fictives déclarées (vidéo 3
échantillons : un flou modéré, un surexposé/écrêté blanc) et aboutit
à `unsafe` par fraction signalée dépassée.
