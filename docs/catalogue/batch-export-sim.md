# Prototype pur — contrat export batch multi-formats IA (simulation)

Date : 2026-12-21. Zone exclusive de ce lot :
`yourcut/catalogue/batch_export_sim/` (code + tests) et ce document.
Aucun commit/push, aucun branchement produit, aucun MCP (dernière
étape, règle Nlox), **aucun encodage réel**. Contexte catalogue 1320 :
ids 868–871 (rendu plusieurs projets/séquences, par lots, arrière-plan)
et 886–889 (plusieurs ratios/langues/versions, export automatisé),
outil cible `yourcut.export.render_batch` — ce prototype modélise le
contrat de file qu'un tel outil devrait honorer, il ne le branche pas.

## Ce qui est livré

`contract.py`, logique pure sans E/S ni processus :
`BoundedBatchQueue.submit_batch(items, build) -> BatchResult`,
`claim_next()`, `complete(job_id, success)`, `cancel(job_id)`,
`release(job_id)`, `peek_order()`, `snapshot()`. Un item = clé
d'idempotence, `project_id`, `sequence_id`, `output_label` (slugs
bornés, jamais un chemin), priorité fermée
(`low`/`normal`/`high`/`urgent`), et une `route` jugée par le
validateur existant `export_route_sim.validate_route` (réutilisé, pas
dupliqué).

- **File bornée** : capacité 1..256 jobs actifs (queued + claimed),
  lot 1..32 items, historique terminal retenu ≤ capacité, et budget
  d'estimation borne haute des jobs actifs (défaut 500 Go, politique
  de simulation, désactivable explicitement par `None`). Dépassement =
  refus du lot entier (`queue_full`, `batch_too_large`,
  `estimate_budget_exceeded`), jamais d'éviction silencieuse d'un job
  actif ni d'acceptation partielle.
- **Atomique** : tout refus (un item invalide, un conflit, une
  collision, une borne) laisse la file strictement inchangée — vérifié
  par `retained == 0`/inchangé dans les tests, y compris lot mixte
  rejeu + nouveau quand la file est pleine.
- **Idempotence** : clé 8..64 caractères + empreinte SHA-256 du
  contenu canonique (projet, séquence, label, priorité, route ;
  `60` ≡ `60.0`). Rejeu exact = reçu `duplicate=True`, même `job_id`
  déterministe, aucun nouveau job — **même file pleine**, et statut
  terminal rapporté si le job est fini. Même clé, contenu différent
  (priorité incluse) = `idempotency_conflict`. Doublon intra-lot
  identique = fusionné en un job, deux reçus. Le build n'entre pas
  dans l'empreinte, mais chaque soumission re-juge les routes : un
  rejeu sous build nonfree est refusé. Fenêtre d'idempotence bornée :
  au-delà de `capacity` jobs terminaux, le plus ancien est évincé et
  sa clé redevient utilisable — limite assumée et testée, pas une
  idempotence éternelle.
- **Priorités** : urgent > high > normal > low, FIFO à égalité, plus
  vieillissement anti-famine (+1 niveau effectif par `aging_claims`
  claims subis en file, défaut 8, plafond urgent) — un `low` ancien
  finit par passer devant un `normal` neuf, testé. `peek_order()`
  expose l'ordre sans muter.
- **Refus routes invalides / nonfree** : délégués au validateur,
  raisons préfixées `item[i]:route:…` sans reformulation — combinaison
  conteneur/codec incompatible, `--enable-nonfree` sous toute variante
  (casse, `_`, sans `--`, `=valeur`), encodeur absent, licence GPL
  sans sources, etc. refusent le lot entier. Clés libres interdites
  (`output_path`, `command`, `ffmpeg_args`, filtre), clé manquante/en
  trop, slugs avec `/` ou `..`, priorité non fermée (`3`, `True`),
  entrées hostiles non hachables (`video_codec=[]`, clé entière,
  build `None`/`[]`/`{}`) : refus typé, jamais d'exception.
- **Collision de sortie** : même `(project_id, sequence_id,
  output_label)` sous une autre clé = refus, même avec une autre
  route (le label est l'identité de sortie, pas un chemin) ; même
  label sur une autre séquence = autorisé ; collision intra-lot =
  refus atomique.
- **Cycle de vie simulé** : `queued -> claimed -> done|failed`,
  `queued -> cancelled`, `claimed -> queued` par `release` (place et
  horloge d'origine conservées, pour reprise worker). Transitions
  illégales et `success` non booléen strict refusés sans mutation.
  `JobView.route` est une copie défensive ; l'estimation reste
  l'intervalle `(bas, haut)` du validateur, jamais un point.

## Preuves exactes (2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.batch_export_sim.test_batch_export_sim \
  yourcut.catalogue.export_route_sim.test_export_route_sim
# Ran 49 tests in 0.025s — OK
# (27 batch : multi-formats 16:9/9:16/1:1, ordre priorités+FIFO,
#  vieillissement, rejeu file pleine/terminal/intra-lot, conflit,
#  éviction historique, bornes capacité/lot/budget, route invalide et
#  nonfree atomiques, collisions label, hostiles sans crash, cycle de
#  vie ; + 22 du validateur de routes réutilisé, non régressé)
grep -rnE "subprocess|os\.|open\(|socket|urllib|requests" \
  yourcut/catalogue/batch_export_sim/contract.py   # aucun résultat
git status --short -- yourcut/catalogue/batch_export_sim \
  docs/catalogue/batch-export-sim.md
# ?? yourcut/catalogue/batch_export_sim/   (+ ce document, non suivi)
```

Passe critique (critic-loop) : lot mixte rejeu+nouveau compté sur les
seuls nouveaux pour la capacité, collision de label intra-lot, build
hostile — trois trous/cas ajoutés en tests (`TestCriticLoop`), verts.
Famine des `low`, historique non borné et rejeu file pleine étaient
les trois failles de conception corrigées avant livraison
(vieillissement, éviction bornée, rejeu hors capacité).

## Non vérifié (explicite)

- **Aucun encodage réel** : ni le lot multi-formats, ni aucun format
  n'a été rendu ; `claim_next`/`complete` simulent le cycle de vie,
  aucun moteur FFmpeg/MLT n'est branché, aucune sortie n'existe. Les
  estimations sont celles, non mesurées, du validateur de routes.
- **État mémoire mono-thread** : ni persistance, ni reprise après
  redémarrage (id 871 « arrière-plan » non prouvé), ni verrou de
  concurrence, ni file partagée entre processus ; un crash perd file
  et fenêtre d'idempotence.
- **Build déclaré, pas prouvé** : comme le validateur, le descripteur
  FFmpeg est fourni par l'appelant ; rien ne prouve qu'un binaire
  épinglé sans nonfree existe dans l'installeur (trou P0 export,
  zone packaging).
- **Politiques non tranchées par Nlox** : capacité/budget/aging par
  défaut, fenêtre d'idempotence bornée, label-comme-identité de
  sortie, priorité dans l'empreinte, refus atomique plutôt que
  partiel — choix de prototype à valider avant branchement à
  `yourcut.export.render_batch`, à l'UI ou au MCP (dernière étape).
- Langues multiples (id 887) non modélisées : une route = un format ;
  sidecars/burned par langue restent à spécifier dans le contrat.
