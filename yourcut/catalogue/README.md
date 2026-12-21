# Catalogue YourCut — prototypes, pas le produit

Ce répertoire contient 380 sous-paquets autonomes (agent_001…agent_150,
`*_sim`, `p0_*`, `p1_*`, `tache07*`, portes/validateurs…) : logique pure,
contrats et simulations écrits par les vagues d'agents du catalogue
1320 fonctionnalités. Étiquette d'intégration : **prototypes** — rien
ici n'est une fonctionnalité produit tant qu'un branchement explicite
(import produit + exposition MCP/UI + tests en CI) n'est pas prouvé.

## État d'intégration (audit 2026-12-21, revérifié 2026-12-22)

- **Aucun module d'ici n'est importé par le produit** : scan AST +
  textuel des 229 fichiers Python de `yourcut/` hors `catalogue/` et
  `wave20/` = 0 import et 0 mention de `yourcut.catalogue`.
- **Aucun module runtime d'ici n'importe le produit** (0 import
  `yourcut.*` hors `yourcut.catalogue.*`, relatifs résolus par
  profondeur de paquet). Une seule exception, en test uniquement :
  `ed25519_core_sim/tests/test_ed25519_core_sim.py` importe
  `yourcut.engines.voice.consent` (2 imports) pour comparer le
  prototype au vérificateur produit. Les noms d'outils `yourcut.*`
  dans les `spec.json` sont des propositions, pas des branchements.
- La plupart des modules sont des validateurs/simulations sans E/S
  (suffixe `_sim`, docstrings « simulation, aucun encodage »). Les
  `tache07*` exécutent de vrais binaires (ffmpeg/ffprobe, listes
  d'arguments) ; quelques tests lancent aussi `bash`/python en
  sous-processus. Aucun `shell=True` exécuté (2 mentions, dans des
  listes d'interdits de tests).
- Ce répertoire n'est **pas** testé par la CI
  (`.github/workflows/ci-yourcut.yml` ne lance que 3 modules Python du
  produit : `core.test_catalog`, `core.test_migrations`,
  `mcp.test_scopes`), même si un commit sous `yourcut/**` déclenche
  le workflow. Brancher un prototype = l'importer depuis le produit,
  l'exposer (MCP/UI) et ajouter ses tests à la CI, un par un, après
  revue — pas en bloc.

## Preuve tests (2026-12-22, local, Python 3.12.3)

383 modules de test, lancés en 4 shards parallèles
(`python3 -m unittest -q <modules…>`, `PYTHONDONTWRITEBYTECODE=1`) :
**7 154 tests, 0 échec, 11 skipped** (tests « arbre réel » gardés par
variable d'environnement, non exécutés). Ciblés docs modifiées :
`ai_tool_golden96` (11) + `crypto_copies_gate_sim` (19) = 30/30 OK.
Ce vert prouve la cohérence interne des prototypes, pas un branchement
produit.

## Préparation d'intégration (à faire par le coordinateur)

- Périmètre committable mesuré : 1 554 fichiers ici (1 386 `.py`,
  151 `.json`, 17 `.md`) ; les 21 `.pyc`/`__pycache__` sont déjà
  ignorés par `.gitignore`. Avec les 2 docs catalogue modifiées
  (`ai-tool-golden96.md`, `crypto-copies-gate-sim.md`) : 1 556 fichiers.
- Étiquette proposée du commit : `prototypes(catalogue): …` avec, dans
  le corps, « prototypes non branchés au produit, 0 import produit,
  tests catalogue 7154 OK / 11 skipped, hors CI ». Ne pas annoncer de
  fonctionnalité utilisateur.
- Avant tout branchement unitaire : revue du sous-paquet, retrait ou
  maintien assumé de l'exception de test ed25519, ajout du module de
  test à la CI, preuve sur la surface réelle (MCP/UI).

## Lancer les tests

Depuis la racine du dépôt :

```sh
python3 -m unittest discover -s yourcut/catalogue -t .
```

Un seul sous-paquet :

```sh
python3 -m unittest yourcut.catalogue.export_route_sim.test_export_route_sim
```

Conventions : imports relatifs (`from .module import …`) ou absolus
`yourcut.catalogue.…`, jamais d'import frère nu ni de hack `sys.path`
(les noms de modules se répètent : 89 `contract.py`, 42 `fixtures.py`…).
Chaque sous-paquet a un `__init__.py` ; `release_notes_gate/fixtures/`
est un répertoire de données, sans `__init__.py` à dessein.
