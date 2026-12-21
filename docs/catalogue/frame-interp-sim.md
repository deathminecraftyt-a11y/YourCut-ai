# Contrat interpolation d'images / ralenti IA — prototype pur (simulé, non branché)

Date : 2026-12-21. Zone : `yourcut/catalogue/frame_interp_sim/`
(code + tests) et ce document. Aucun commit, aucun `craft/` touché,
aucun outil MCP exposé (le MCP reste la dernière étape).

Contexte matrice 1320 : lignes 649 (interpolation d'images,
`yourcut.ai.frame_interpolate`), 650 (génération d'images
intermédiaires, `yourcut.ai.inbetween_generate`) — optical flow réel
côté FilmCraft (`crates/render/src/flow.rs`), génération IA type RIFE
absente, rien d'exposé ni prouvé via `yourcut.*` — et 683 (effets de
ralenti cinématographique, `yourcut.retime.slow_motion`). Ce
prototype définit **le contrat** entre l'IA et le moteur avant tout
branchement : ce qu'une proposition d'interpolation contient,
comment le facteur, la grille de sortie, l'aperçu et le coût estimé
sont calculés exactement, et ce qui est refusé. Aucune image n'est
lue, aucun modèle n'est exécuté, aucun rendu n'a lieu : cadence,
facteur, dimensions et coupes de scène sont des déclarations
d'entrée validées, pas des mesures sur un clip réel.

## Sémantique de la grille (exacte)

- Images source aux instants `i / source_fps`,
  `i = 0 .. source_frame_count - 1` ; étendue source
  `(source_frame_count - 1) / source_fps` secondes.
- Grille interpolée aux instants source `j / (source_fps * factor)`,
  `j = 0 .. M`, `M = floor((source_frame_count - 1) * factor)`.
  Une image de sortie est d'origine `source` si `j / factor` est
  entier (coïncidence exacte), sinon `generated` : elle serait
  synthétisée entre `floor(j / factor)` et `ceil(j / factor)`, à la
  position relative exacte `blend_t`.
- Si `(source_frame_count - 1) * factor` n'est pas entier, la
  dernière image source n'est pas atteinte : `tail_gap_seconds`
  exact émis, verdict `uncertain` (jamais masqué, jamais comblé par
  une image inventée hors grille).
- Mode `fps_boost` : cadence de sortie `source_fps * factor`,
  vitesse 1. Mode `slow_motion` : cadence de sortie `source_fps`,
  vitesse effective `1 / factor`, durée étendue d'environ `factor`
  (l'étendue exacte est émise ; avec un écart de queue, le rapport
  réel est légèrement inférieur à `factor`).
- Tout est **rationnel exact** `{"num": int, "den": int}` : cadence,
  facteur, budget, coûts, instants, positions. Aucun float accepté
  en entrée (NaN/Inf, booléens, chaînes, `den <= 0` refusés par
  construction), aucun float en sortie (testé : le JSON de la
  proposition ne contient aucun littéral flottant). 24000/1001 i/s
  et un facteur 5/2 (24 → 60 i/s) restent exacts ; les entrées non
  réduites (10/4) sont normalisées (5/2).

## Facteurs et bornes dures

- Facteur : `1 < factor <= 16`. `factor == 1` (ou moins) refusé :
  aucune interpolation à proposer, pas de proposition no-op.
- Cadence source ∈ [1, 480] i/s (cadence de sortie dérivée ≤ 7680
  i/s en `fps_boost`), images source 2..2 000 000, sortie totale
  ≤ 10 000 000 images, dimensions 16..7680 × 16..4320,
  coupes de scène 0..`source_frame_count - 1`, dénominateur ≤ 10⁶.
- Méthode dans un ensemble fermé (`frame_blend`, `optical_flow`,
  `ai_model`). `ai_model` exige un `model_id` déclaré
  (`[A-Za-z0-9_-]{1,64}`, jamais un chemin ni une URL) ; les autres
  méthodes l'interdisent : un modèle ne se glisse pas dans une
  demande optical-flow, ni l'inverse. Le `model_id` est une
  déclaration : aucun modèle n'existe ni n'est chargé ici.
- Schéma versionné obligatoire (`yourcut.frame-interp/1`), clés
  inconnues refusées partout, `clip_id` borné au même alphabet
  (jamais un chemin de fichier).

## Coût estimé (unités du contrat, pas une mesure)

- `cost_units = generated_frames × width × height / 10⁶ ×
  coefficient[method]`, rationnel exact. Coefficients contractuels
  provisoires par mégapixel-image générée : `frame_blend` 1,
  `optical_flow` 12, `ai_model` 60. Ils servent à comparer des
  demandes et à appliquer un budget ; `measured: False` est émis
  avec l'estimation. Aucune durée de calcul n'est estimée :
  l'inventer sans moteur mesuré serait malhonnête.
- Émis aussi, en entiers exacts : coût de l'aperçu seul
  (`preview_cost_units`), mémoire de travail supposée (2 images
  source + 1 sortie RGBA8) et taille brute non compressée de la
  sortie (borne supérieure, pas une taille de fichier).
- Budget déclaré (`max_cost_units`) dépassé = refus de toute la
  demande (`cost_exceeds_budget`), jamais de déclassement silencieux
  du facteur ou de la méthode pour « rentrer » dans le budget. Le
  budget vise le coût total ; le coût d'aperçu est informatif.

## Aperçu (manifeste, aucun rendu)

- Au plus 12 images réparties déterministiquement sur la grille
  (premier et dernier indices toujours inclus, indices strictement
  croissants), chacune avec : indice de sortie, instant de sortie et
  instant source exacts, origine (`source`/`generated`), intervalle
  source `[a, b]` et `blend_t` exact. C'est le manifeste de ce
  qu'un aperçu réel devrait produire avant tout rendu complet ;
  ici, aucune image n'est produite.

## Verdict calculé, refus fail-closed

- `uncertain` si : facteur > 4 (`extreme_factor`), écart de queue
  non nul (`tail_truncation`), coupes de scène déclarées
  (`scene_cuts_present` — sans leurs positions, le contrat ne peut
  pas garantir qu'aucune image générée ne traverse une coupe),
  cadence source < 12 i/s (`low_source_fps`). Seuils contractuels
  provisoires, à recalibrer sur moteur réel.
- Revendiquer `claimed_verdict: "safe"` alors que le calcul donne
  `uncertain` = refus (`unsafe_claimed_safe`), pas un déclassement
  silencieux. Revendiquer `uncertain` à tort est accepté.
- `propose_interp` retourne `applied: False`,
  `requires_approved_plan: True`, `rendered: False`,
  `model_executed: False`, et un `proposal_id` SHA-256 déterministe
  du contenu normalisé (fixture de référence ci-dessous).
- `apply_interp(proposal, plan)` exige un plan
  `yourcut.frame-interp-plan/1` : même `proposal_id`,
  `decision: "approved"` exactement, approbateur nommé,
  `approved_factor` rationnel **égal** (2500001/1000000 ≠ 5/2 :
  refusé), `approved_method` égale. Approuver un verdict
  `uncertain` exige `acknowledge_uncertain: True` (un truthy non
  booléen est refusé), et le verdict est porté tel quel dans
  l'enregistrement — jamais blanchi.
- La proposition est recalculée depuis sa demande embarquée et
  comparée champ par champ avant application : verdict, coût ou
  `rendered` altérés à `proposal_id` inchangé = refus
  (`proposal_tampered`) ; proposition déjà appliquée = refus.
- Même approuvée, l'application est **simulée** (`simulated: True`,
  `rendered: False`, `model_executed: False`) : elle retourne
  l'enregistrement de ce qui serait rendu, ne touche aucune
  timeline, n'exécute aucun modèle.

## Preuves (exécutées le 2026-12-21)

Commande : `python3 -m unittest yourcut.catalogue.frame_interp_sim.test_contract -v`
depuis `~/workspace/YourCut-ai/` → **50 tests, OK** (0,191 s).
Valeurs exactes vérifiées, entre autres :

- 24 i/s, facteur 5/2, 49 images, 1920×1080, `optical_flow` :
  sortie 121 images (49 coïncidentes, 72 générées), cadence 60 i/s,
  étendues 2 s = 2 s, queue 0, verdict `safe` ;
  `cost_units = 1119744/625`, aperçu 12 images d'indices
  `[0, 10, 21, 32, 43, 54, 65, 76, 87, 98, 109, 120]` (8 générées,
  `preview_cost_units = 124416/625`), mémoire de travail
  24 883 200 octets, brut 1 003 622 400 octets ;
  `proposal_id = aec608abfa1add0ee0b414220d9ed6cfce32c4461aa623fd67245aaea76de739`
  (proposition JSON de 3 471 octets, clés triées).
- Ralenti 24000/1001 i/s, facteur 4, 25 images, 1280×720,
  `ai_model` : sortie 97 (72 générées), vitesse 1/4, étendue
  1001/1000 s → 1001/250 s, `cost_units = 497664/125`, verdict
  `safe` à la borne facteur 4.
- Queue : 25 i/s, facteur 3/2, 10 images → sortie 14 (5 générées),
  `tail_gap_seconds = 1/75`, verdict `uncertain`.
- Refus testés : facteur 1 / <1 / >16, float nu et float dans un
  rationnel, booléen, `den = 0`, clé inconnue/manquante, mauvais
  schéma/mode/méthode, `model_id` absent sous `ai_model`, présent
  sous `optical_flow`, chemin en `model_id`/`clip_id`, cadence et
  dimensions hors bornes, coupes > intervalles, sortie > plafond,
  budget nul et budget dépassé, `claimed safe` mensonger, plan non
  approuvé, facteur/méthode approuvés différents, approbateur vide,
  `acknowledge_uncertain` absent ou non booléen, proposition
  altérée (verdict, coût, `rendered`, clé en trop), double
  application.

## Non-vérifiés / limites assumées

- Aucun moteur réel : ni optical flow FilmCraft, ni modèle type
  RIFE, ni rendu, ni lecture de clip. Qualité d'interpolation,
  artefacts (occlusions, coupes réelles, flou de mouvement) et
  temps de calcul : **non mesurés, non promis**.
- Coefficients de coût et seuils de verdict (facteur 4, 12 i/s) :
  constantes contractuelles provisoires sans base mesurée ; à
  recalibrer quand un moteur sera branché et chronométré.
- Les entrées sont des déclarations : rien ne prouve que le clip
  réel a cette cadence, ces dimensions ou ce nombre de coupes
  (positions des coupes non représentées : d'où `uncertain` dès
  qu'il y en a). Le branchement devra sourcer ces valeurs depuis le
  registre d'assets par `clip_id`, jamais depuis l'IA seule.
- Audio du ralenti (étirement, hauteur), cadence timeline distincte
  de la cadence source en `slow_motion`, images à durée variable
  (VFR), alpha et HDR : hors contrat v1, à traiter avant
  branchement si Nlox les veut.
- Entrée supposée déjà désérialisée en objets Python : les clés
  JSON dupliquées en amont ne sont pas détectables ici.
- Aucune intégration timeline/UI/MCP : le MCP reste la dernière
  étape, après branchement moteur prouvé sur clip réel.
