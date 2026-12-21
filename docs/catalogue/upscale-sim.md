# Contrat upscale vidéo IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/upscale_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte matrice 1320 : ligne 645 (upscaling vidéo,
`yourcut.ai.video_upscale`, moteur séparé) — redimensionnement
classique non-IA présent côté Craft (`ec.distort.upscale`), aucun
modèle de super-résolution prouvé, rien d'exposé ni prouvé via
`yourcut.*`. Ce prototype définit **le contrat** entre l'IA et le
moteur avant tout branchement : ce qu'une proposition d'upscale
contient, comment le facteur, la géométrie, la licence du modèle,
l'aperçu et le coût estimé sont calculés exactement, et ce qui est
refusé. Aucune image n'est lue, aucun modèle n'est chargé ni
exécuté, aucun rendu n'a lieu : dimensions, cadence, provenance et
licences sont des déclarations d'entrée validées, pas des mesures
sur un clip réel ni des vérifications juridiques.

## Géométrie exacte, facteurs bornés

- Un seul facteur uniforme rationnel exact `factor` (pas de facteur
  par axe : pas d'anamorphose déguisée en upscale).
  `1 < factor <= 4` en dur : `factor == 1` refusé (aucun upscale à
  proposer, pas de no-op), en dessous c'est un downscale (autre
  contrat), au-delà de 4 refusé, pas « extrême ».
- Dimensions de sortie `width × factor` et `height × factor`
  devant tomber **exactement** sur des entiers, sinon refus
  (`output_dims_not_integer`) : jamais d'arrondi, de recadrage ou
  de bourrage silencieux pour « faire rentrer » un facteur
  (1280×720 × 4/3 est refusé, pas arrondi à 1707×960).
- `pixel_multiplication = factor²` émise en rationnel exact : un
  facteur 2 crée 4× les pixels, dont 3/4 synthétisés ou
  interpolés. Le contrat le dit ; il ne promet aucun détail réel.
- Bornes : source 16..7680 × 16..4320, sortie ≤ 7680×4320, images
  1..2 000 000, cadence ∈ [1, 480] i/s, total de pixel-images de
  sortie ≤ 2×10¹². Durée émise = `frame_count / source_fps`
  (convention durée de clip, rationnel exact : 240 images à
  24000/1001 i/s = 1001/100 s).
- Tout est **rationnel exact** `{"num": int, "den": int}` :
  facteur, cadence, budget, coûts, instants, rect d'aperçu. Aucun
  float accepté en entrée (NaN/Inf, booléens, chaînes, `den <= 0`
  refusés par construction), aucun float en sortie (testé par
  parcours récursif). Les entrées non réduites (4/2) sont
  normalisées (2/1) et donnent le même `proposal_id`.

## Licence du modèle (méthode `ai_model` uniquement)

- Déclaration obligatoire et **séparée** de la licence du code et
  de celle des poids (`code_licence_id`, `weights_licence_id`) :
  deux maillons distincts, un code Apache-2.0 ne blanchit pas des
  poids non commerciaux (testé dans les deux sens).
- Identifiants SPDX dans une **table fermée** du contrat (MIT,
  Apache-2.0, BSD-3-Clause, MPL-2.0, CC0-1.0, CC-BY-4.0,
  CC-BY-NC-4.0, CC-BY-NC-SA-4.0, CC-BY-ND-4.0, GPL-3.0-only,
  AGPL-3.0-only). Licence inconnue, `LicenseRef-*` ou nom libre =
  refus (`unknown_licence`) : inconnu ne veut pas dire libre.
- Non commerciale (CC-BY-NC*) + `intended_use: "commercial"` =
  refus (`licence_forbids_commercial_use`) ; en usage `personal`,
  verdict `uncertain` (`noncommercial_licence`, plus
  `share_alike_licence` pour NC-SA) et obligation
  `noncommercial_only` émise.
- Sans dérivés (CC-BY-ND*) = refus
  (`licence_forbids_derivatives`), même en usage personnel.
- Copyleft fort (GPL/AGPL) = refus dans ce contrat v1
  (`licence_requires_separate_engine`) : la voie « moteur séparé »
  de YourCut n'est pas représentée ici et ne se contourne pas en
  déclarant le modèle comme un simple upscale.
- Obligations dérivées de la table (attribution, notice,
  `state_changes`, `source_disclosure`, partage à l'identique…)
  émises en union triée code+poids dans la proposition ; le plan
  d'application exige `acknowledge_licence_obligations: true`
  (booléen exact) pour `ai_model`, et l'interdit pour
  `classic_resample` (rien à reconnaître sans modèle).
- `licence_declaration_verified: False` toujours émis, et
  déclarer `licence_verified: true` en entrée est refusé comme clé
  inconnue : la vérification ne se revendique pas. Le contrat
  valide la cohérence d'une déclaration ; il ne vérifie ni le
  registre, ni le dépôt du modèle, ni le droit applicable. La
  table est une constante contractuelle provisoire, pas un avis
  juridique.
- Cohérence méthode/modèle dans les deux sens : `ai_model` exige
  l'objet `model` complet (identifiant, version, deux licences),
  `classic_resample` l'interdit. `model_id`/`clip_id` bornés à
  `[A-Za-z0-9_-]{1,64}` (jamais un chemin ni une URL).

## Coût estimé (unités du contrat, pas une mesure)

- `cost_units = frame_count × output_width × output_height / 10⁶ ×
  coefficient[method]`, rationnel exact (le coût suit les pixels
  de sortie). Coefficients contractuels provisoires par
  mégapixel-image de sortie : `classic_resample` 1, `ai_model`
  80. Ils servent à comparer des demandes et à appliquer un
  budget ; `measured: False` est émis avec l'estimation. Aucune
  durée de calcul et **aucune qualité** ne sont estimées
  (`quality_estimated: False`) : pas de PSNR, pas de « détail
  récupéré » sans modèle mesuré.
- Émis aussi, en entiers exacts : coût de l'aperçu seul
  (`preview_cost_units`), mémoire de travail supposée (1 image
  source + 1 image de sortie RGBA8) et taille brute non compressée
  de la sortie (borne supérieure, pas une taille de fichier).
- Budget déclaré (`max_cost_units`) dépassé = refus de toute la
  demande (`cost_exceeds_budget`), jamais de déclassement
  silencieux du facteur ou de la méthode. Budget exactement égal
  au coût : accepté. Le budget vise le coût total ; le coût
  d'aperçu est informatif.

## Aperçu (manifeste, aucun rendu)

- Au plus 12 images réparties déterministiquement (premier et
  dernier indices toujours inclus, indices strictement
  croissants), chacune avec indice et instant exact
  `frame_index / source_fps`.
- Recadrage central avant/après : rect source entier (au plus
  512×512, centré) et rect de sortie en coordonnées rationnelles
  exactes (ex. source 854×480 × 3/2 : `x = 171` → `513/2`).
  L'accrochage au pixel par le moteur n'est ni fait ni promis.
- `preview.rendered: False` : c'est le manifeste de ce qu'un
  aperçu réel devrait produire avant tout rendu complet ; ici,
  aucune image n'est produite.

## Verdict calculé, refus fail-closed

- `uncertain` si : facteur > 2 (`extreme_factor`), HDR déclaré
  (`hdr_source`), alpha déclaré (`alpha_source`), provenance
  `previously_upscaled` ou `unknown`, sortie au-delà de
  3840×2160 pixels (`large_output`), dimensions de sortie
  impaires (`odd_output_dimensions` — beaucoup de codecs exigent
  du pair), licence NC/SA en usage personnel. Seuils contractuels
  provisoires, à recalibrer sur moteur réel.
- Revendiquer `claimed_verdict: "safe"` alors que le calcul donne
  `uncertain` = refus (`unsafe_claimed_safe`), pas un déclassement
  silencieux. Revendiquer `uncertain` à tort est accepté.
- Schéma versionné obligatoire (`yourcut.video-upscale/1`), clés
  inconnues refusées partout (demande, modèle, rationnels, plan).
- `propose_upscale` retourne `applied: False`,
  `requires_approved_plan: True`, `rendered: False`,
  `model_executed: False`, et un `proposal_id` SHA-256
  déterministe du contenu normalisé (fixture ci-dessous).
- `apply_upscale(proposal, plan)` exige un plan
  `yourcut.video-upscale-plan/1` : même `proposal_id`,
  `decision: "approved"` exactement, approbateur nommé,
  `approved_factor` rationnel **égal** (2000001/1000000 ≠ 2 :
  refusé), `approved_method` égale, `approved_model_id` égal pour
  `ai_model` (approuver un autre modèle n'approuve pas ses
  licences) et interdit sinon, obligations de licence reconnues
  le cas échéant. Approuver un verdict `uncertain` exige
  `acknowledge_uncertain: True` (un truthy non booléen est
  refusé), et le verdict est porté tel quel dans
  l'enregistrement — jamais blanchi.
- La proposition est recalculée depuis sa demande embarquée et
  comparée champ par champ avant application : verdict, coût,
  obligations, `licence_declaration_verified` ou `rendered`
  altérés à `proposal_id` inchangé = refus (`proposal_tampered`) ;
  proposition déjà appliquée = refus.
- Même approuvée, l'application est **simulée** (`simulated:
  True`, `rendered: False`, `model_executed: False`) : elle
  retourne l'enregistrement de ce qui serait rendu, ne touche
  aucune timeline, n'exécute aucun modèle.

## Preuves (exécutées le 2026-12-21)

Commande : `python3 -m unittest yourcut.catalogue.upscale_sim.test_contract -v`
depuis `~/workspace/YourCut-ai/` → **43 tests, OK** (0,015 s).
Valeurs exactes vérifiées, entre autres :

- IA facteur 2, 1280×720 → 2560×1440, 240 images à 24 i/s, usage
  commercial, modèle fictif `sr-demo` v1-2 (code Apache-2.0,
  poids CC-BY-4.0) : verdict `safe`, multiplication de pixels
  4/1, durée 10/1 s, obligations
  `[attribution, licence_notice, state_changes]`,
  `licence_declaration_verified: False` ;
  `cost_units = 1769472/25`, aperçu 12 images d'indices
  `[0, 21, 43, 65, 86, 108, 130, 152, 173, 195, 217, 239]`
  (`preview_cost_units = 442368/125`), recadrage source
  `{x:384, y:104, 512×512}` → sortie `{x:768, y:208, 1024×1024}`,
  mémoire de travail 18 432 000 octets, brut 3 538 944 000
  octets ; `proposal_id =
  baf992258553d61d44219fa8dce7f18e989c87b9e56a36aa0d6165bf7dd1e513`
  (proposition JSON de 2 380 octets, clés triées).
- Classique facteur 3/2, 1280×720 → 1920×1080, 100 images :
  multiplication 9/4, `cost_units = 5184/25`, `licence: null`.
- Facteur 4 à la borne (960×540 → 3840×2160) : accepté,
  `uncertain` (`extreme_factor` seul).
- Licence : NC en commercial refusée (code ou poids), NC en
  personnel `uncertain` + `noncommercial_only`, NC-SA ajoute
  `share_alike`, ND refusée même en personnel, GPL/AGPL refusées
  (moteur séparé), `LicenseRef-*`/nom libre/espace final refusés,
  CC0+CC0 → obligations `[]`, poids MPL-2.0 →
  `source_disclosure`.
- Refus testés : facteur 1 / <1 / >4, sortie non entière, float
  nu et float/booléen/chaîne dans un rationnel, `den <= 0`, clé
  inconnue/manquante (dont `licence_verified` revendiqué),
  mauvais schéma/méthode/usage/provenance, modèle absent sous
  `ai_model`, présent sous `classic_resample`, chemin/URL en
  `model_id`/`clip_id`, version mal formée, dimensions/cadence/
  comptes hors bornes, sortie et total pixel-images au-delà des
  plafonds, budget nul et budget dépassé, `claimed safe`
  mensonger, plan non approuvé, facteur/méthode/modèle approuvés
  différents, approbateur vide, reconnaissances
  incertain/licence absentes ou non booléennes, plan classique
  avec modèle, proposition altérée (verdict, coût, obligations,
  vérification de licence, `rendered`, clé en trop), double
  application.

## Non-vérifiés / limites assumées

- Aucun moteur réel : ni modèle de super-résolution, ni
  `ec.distort.upscale`, ni rendu, ni lecture de clip. Qualité
  d'upscale, artefacts (hallucination de détail, visages, texte,
  cohérence temporelle entre images), préservation HDR/alpha et
  temps de calcul : **non mesurés, non promis**.
- Licences : table provisoire sans valeur juridique, déclaration
  jamais vérifiée contre un registre/dépôt réel. Aucun modèle
  réel n'est nommé ni recommandé ici (`sr-demo` est fictif). Le
  branchement devra sourcer code+poids depuis une fiche licence
  datée par modèle, et re-vérifier `intended_use` à l'export
  (un usage personnel déclaré ici ne couvre pas une publication
  commerciale ultérieure : ce contrôle d'export n'est pas
  représenté dans ce contrat).
- Coefficients de coût (1 / 80) et seuils de verdict (facteur 2,
  3840×2160) : constantes contractuelles provisoires sans base
  mesurée ; à recalibrer quand un moteur sera branché et
  chronométré. Le coût ne modélise ni tuilage d'inférence, ni
  mémoire GPU, ni encodage de sortie.
- Les entrées sont des déclarations : rien ne prouve que le clip
  réel a ces dimensions, cette cadence, cette provenance ou ces
  drapeaux HDR/alpha. Le branchement devra sourcer ces valeurs
  depuis le registre d'assets par `clip_id`, jamais depuis l'IA
  seule. L'audio n'est pas concerné (aucun champ audio : un
  upscale ne doit ni le rééchantillonner ni le décaler, à prouver
  au branchement).
- Facteur uniforme seulement : pas d'upscale anisotrope, pas de
  dimensions cibles libres, pas de paramètres modèle
  (débruitage, netteté, tuile) — clés inconnues refusées en v1.
- Entrée supposée déjà désérialisée en objets Python : les clés
  JSON dupliquées en amont ne sont pas détectables ici.
- Aucune intégration timeline/UI/MCP : le MCP reste la dernière
  étape, après branchement moteur prouvé sur clip réel.
