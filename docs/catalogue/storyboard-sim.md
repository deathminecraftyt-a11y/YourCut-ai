# Prototype contrat storyboard script → plans IA (simulation)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/storyboard_sim/` (`contract.py`, `__init__.py`,
`tests/test_storyboard_sim.py`). **Aucun câblage produit, aucun
commit/push, aucune génération réelle** : logique pure, bibliothèque
standard seule, temps injecté (secondes epoch entières), aucune E/S.

## Contexte

Catalogue 1320 : n° 612 « Génération de storyboards »
(`yourcut.ai_storyboard_generate`, `a_creer`) et n° 1264 « Gestion des
storyboards » (`yourcut.storyboards`, `a_creer` — aucune entité ni
rendu storyboard dans `yourcut/` hors catalogue). Ce prototype simule
le contrat qui doit précéder toute génération : un script borné est
découpé en plans IA bornés, une planche d'aperçu est exigée avant
toute insertion timeline, et chaque écart est un refus typé
fail-closed. Il ne génère ni image ni vidéo : un plan est une
intention (prompt, cadrage, mouvement, durée, assets par ID), sans
aucun champ de média dans le contrat.

## Contrat livré (`contract.py`)

- **Script borné** (`Script`/`ScriptScene`, gelés) : 1..64 scènes,
  titre/intitulé ≤ 120 caractères, action/dialogue ≤ 500, caractères
  de contrôle, bidi et surrogates isolés refusés, `scene_id` uniques,
  durée cible par scène en rationnel exact (0, 600] s, total ≤ 3600 s.
- **Durées rationnelles** (`Duration(num, den)`) : normalisées
  (2/4 → 1/2), entiers exacts seulement (booléen/flottant/chaîne
  refusés), dénominateur borné, jamais de flottant dans le contrat.
  Chaque plan dure [1/4, 30] s et doit tomber **exactement** sur la
  grille d'images du fps en liste fermée (24000/1001, 24, 25,
  30000/1001, 30, 50, 60000/1001, 60) : 1/3 s à 24 fps = 8 images,
  accepté ; à 25 fps, refus `duration_not_frame_aligned`, aucun
  arrondi silencieux.
- **Plans IA bornés** (`Shot`) : 1..256 plans au total, ≤ 32 par
  scène, index contigus 0..n−1, `shot_id` uniques, cadrage
  (`plan_tres_large`…`vue_aerienne`) et mouvement (`fixe`…`zoom_arriere`)
  en listes fermées, prompt borné. Fidélité au script vérifiée à la
  construction : chaque scène couverte par ≥ 1 plan
  (`scene_uncovered`), aucune scène inventée (`unknown_scene`), ordre
  des scènes respecté sans y revenir, et somme rationnelle des plans
  d'une scène **égale exactement** à sa durée cible
  (`duration_mismatch`) — l'IA ne peut ni allonger ni raccourcir le film.
- **Assets par ID seulement** (`AssetRef`) : identifiant opaque
  (chemin/URL refusés), type en liste fermée (`personnage`, `lieu`,
  `accessoire`, `style`, `voix`, `musique`), licence déclarée en liste
  fermée obligatoire pour tout asset du périmètre
  (`licence_missing`/`licence_unknown`), ≤ 128 assets, ≤ 8 par scène
  et par plan. Un plan ne peut référencer que les assets déclarés
  dans sa scène (`asset_outside_scene` : pas de personnage inventé en
  cours de plan), et tout ID inconnu est refusé (`unknown_asset`).
- **Découpage de référence** (`draft_from_script`) : déterministe,
  chaque scène découpée en images entières aussi égales que possible
  (reste aux premiers plans, plafond 8 s/plan par défaut), premier
  plan `plan_large` puis `plan_moyen`, mouvement `fixe`, prompt =
  intitulé + action (le dialogue n'est pas un prompt visuel). Refus si
  une scène est trop courte pour un plan lisible ou exige > 32 plans.
  `build_storyboard` valide une proposition IA alternative par le même
  chemin. Les deux naissent **sans aperçu**.
- **Aperçu avant timeline** (`PreviewBinding`) : planche d'un panneau
  `pv_<sha256 hex>` par plan, exactement dans l'ordre (manquant,
  surnuméraire, réordonné ou panneau partagé = refus), liée au
  `storyboard_hash` exact (JSON canonique à domaine séparé, aperçu
  exclu du hash pour éviter la liaison circulaire), TTL 1..900 s.
  Lecture non fiable stricte (`storyboard_from_dict`) : clés exactes à
  chaque niveau, clés `path/url/data/base64/command/generated_*/media…`
  refusées explicitement (`free_path_forbidden`), version exacte,
  hashes re-dérivés — altérer un prompt casse le lien aperçu, ou le
  `storyboard_hash` sans planche.
- **Gate fail-closed** (`StoryboardGate`) : approbation refusée sans
  aperçu (`preview_absent`), hash vu absent/divergent, aperçu expiré à
  la borne `now >= expires_at`, daté dans le futur, storyboard
  remplacé depuis la planche même non expirée (`stale_storyboard`,
  l'hôte appelle `expect_storyboard`), rejeu d'approbation ou
  d'aperçu, registre anti-rejeu plein (`gate_saturated`, fermé sans
  éviction). Objets forgés sans `__init__` re-validés par aller-retour
  dict strict. L'insertion timeline est **simulée**
  (`simulate_timeline_insert`, `simulated=True`) : elle exige un reçu
  émis par ce gate (un reçu d'un autre gate est refusé), est à usage
  unique, re-vérifie que le storyboard n'a pas été remplacé depuis
  l'approbation, et produit des opérations aux débuts/durées
  rationnels cumulés exacts. Concurrence : contrôle-et-consommation
  atomiques sous verrou, 16 approbations simultanées → exactement
  1 reçu + 15 `approval_replayed`.

## Preuves exactes

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.storyboard_sim.tests.test_storyboard_sim
# Ran 31 tests in 0.146s — OK
# test_concurrent_approvals_exactly_one_receipt relancé 10× : 10 OK
python3 -m py_compile yourcut/catalogue/storyboard_sim/*.py \
  yourcut/catalogue/storyboard_sim/tests/*.py   # OK
```

31 tests : 6 positifs (découpage déterministe 20 s → 3 × 20/3 s +
flash 1/3 s = 61/3 s exact, reste d'images 9/8/8, proposition IA,
normalisation rationnelle, aller-retour dict sans champ média, gel),
14 bornes/refus (durées, types rationnels, alignement fps, somme par
scène, couverture/ordre des scènes, index/doublons, listes fermées,
assets par ID + licences, texte/contrôles/surrogate, plafonds de
plans, dict interdit/altéré), 11 aperçu/gate (planche exacte,
approbation sans aperçu, expiration à la borne, insertion simulée aux
débuts 0, 20/3, 40/3, 20 s, usage unique, reçu étranger, storyboard
périmé aux deux étapes, saturation, objet forgé, concurrence).

Exemple vérifié par les tests : script de 2 scènes (20 s + 1/3 s à
24 fps) → 4 plans, total 61/3 s, insertion simulée aux débuts
rationnels 0, 20/3, 40/3 et 20 s.

## Limites assumées / non vérifié (explicite)

- **Aucune génération réelle** : prompts et panneaux des tests sont
  synthétiques ; rien ne prouve qu'un modèle image/vidéo produise un
  panneau par plan, ni la cohérence personnage/style entre plans
  (n° 1267), ni la lisibilité de la planche sur téléphone (critère du
  n° 1264). Le `preview_hash` présenté ne prouve pas la vision — comme
  dans `preview_contract_sim`, la livraison serveur des images reste
  à brancher côté transport avant de prétendre « aperçu vu ».
- **Aucun moteur ni timeline réelle** : l'insertion est une liste
  d'opérations simulées ; aucun branchement Craft/MLT, aucune
  persistance du storyboard, aucun transport MCP (`yourcut.*` en
  toute dernière étape, quand tout sera fini et prouvé).
- **État du gate en mémoire** : anti-rejeu et storyboard courant
  perdus au redémarrage ; concurrence intra-processus seulement.
- **Choix simulés à confirmer** avant intégration : égalité stricte
  somme des plans = cible de scène (une IA réelle voudra peut-être
  proposer un ajustement de durée explicite et approuvé), bornes
  (256 plans, 32/scène, 1/4..30 s/plan, TTL 900 s), listes fermées
  cadrage/mouvement/licences, prompt du découpage de référence
  (intitulé + action, tronqué à 500 caractères).
- La licence d'asset est **déclarée**, jamais vérifiée contre un
  registre ; la conformité des prompts (droits à l'image, marques)
  est hors contrat.
