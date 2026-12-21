# Prototype garde CI catalogue v2 — plancher, discover simulé, arbre gelé

> Statut : **prototype non branché**. Aucune CI modifiée, aucun import du
> catalogue touché, aucun test du catalogue exécuté, aucun commit.
> Zone : `yourcut/catalogue/ci_gate_v2/` + ce document.
> Références : `docs/catalogue/plan-tests-ci.md` (§1.2 faux vert, §2
> convention, §3 ordre, §5 garde), `docs/catalogue/ci-gate-prototype.md`
> (v1 : comptages AST + plancher 1300),
> `docs/catalogue/normalisation-imports-v2.md` (manifeste + refus arbre
> changé).

## Ce que la v2 ajoute à la v1

Logique pure (`yourcut/catalogue/ci_gate_v2/gate.py`) : lecture seule,
AST + hash, aucun import ni exécution du code scanné, aucune écriture.

| Ajout | Mécanisme |
|---|---|
| **Loader discover simulé** | `simulate_discover()` modélise `discover -s yourcut/catalogue -t .` sans rien importer : racine sans `__init__.py` = « Start directory is not importable » (0 cas, tout inaccessible) ; dossier sans `__init__.py` = fichier de test **sauté en silence** (listé) ; import bare hors `try` sans hack `sys.path` = `_FailedTest` prédit ; bare dans un `try` (fallback `agent_091`) ou bare + hack = **fragile** (passe, mais interdit §2.3). Le plancher 1300 s'applique aux cas découverts simulés en plus des `def test_*` AST : c'est la garde anti-faux-vert du plan §1.2. |
| **Refus si l'arbre bouge** | Manifeste SHA-256 (dossiers + fichiers `.py`, même périmètre que la normalisation v2 : non-Python hors manifeste pour ne pas refuser quand une zone parallèle écrit un `spec.json`) pris **dans la même passe** que le scan, re-hashé après la mesure. Tout écart (modifié/ajouté/supprimé, dossier ajouté/supprimé) refuse le verdict, **y compris en plancher seul** : une mesure sur arbre en mouvement mélange deux états. En CI (checkout figé) le refus ne doit jamais se déclencher ; en local il exige le gel du plan §3 étape 0. |
| **Timeout / step séparé proposé** | `propose_ci_step(durée mesurée)` génère le YAML de **deux steps séparés** (garde strict, puis discover — attribution d'échec claire, plan §3 étape 5), timeouts calculés : garde = ×4 la durée mesurée + 1 min borné [3, 10] ; discover = ×2 + 2 borné [5, 20] si mesuré (étape 4), sinon 10 min **signalé non mesuré** ; job suggéré = somme + 5 min, avec avertissement de relever le job `check` plutôt que déplacer le step après les builds Rust. |
| **Hacks élargis** | `sys.path.insert/append` (v1) + `extend` et `sys.path += …` (formes que la normalisation v1 signale déjà en refus manuel). Compteur réel inchangé : 5. |

Repris de la v1, mêmes définitions : dossiers/`__init__.py` manquants,
fichiers/fonctions de test AST, imports bare de module frère (formes
`from X`, `from X import *`, `import X`), erreurs de parse bloquantes.
Dossiers outils exclus du scan et du manifeste (`ci_gate`, `ci_gate_v2`,
`normalisation_imports{,_v2}`, `__pycache__`, cachés) : le garde ne
gonfle pas le plancher qu'il surveille et ne refuse pas sur ses propres
écritures. Les autres zones du catalogue comptent : ce sont des tests du
catalogue.

Modes : **strict** (défaut) = plancher AST + plancher découvert simulé +
parse 0 + `__init__` 0 manquant + bare 0 + hacks 0 + discover simulé sans
racine non importable, sans saut silencieux, sans échec prédit + arbre
stable. **`--floor-only`** = plancher AST + parse + arbre stable (garde
plan §5, avant normalisation ; il prouve que le catalogue n'est pas vide,
pas qu'il est découvrable — le rapport affiche quand même la simulation).
Sortie : `0` garde OK, `1` échec/refus (raisons listées), `2` racine
invalide. `--json`, `--propose-ci-step`, `--discover-seconds N`,
`--floor N`.

```bash
# Depuis la racine du dépôt, lecture seule, aucun test du catalogue lancé :
python3 -m yourcut.catalogue.ci_gate_v2                    # strict
python3 -m yourcut.catalogue.ci_gate_v2 --floor-only
python3 -m yourcut.catalogue.ci_gate_v2 --json --propose-ci-step
```

## Mesure réelle (lecture seule, 2026-12-21 ~16:29–16:31 CET, 2 runs)

Arbre en mouvement continu (zones parallèles) : les totaux montent entre
les runs, les bloqueurs de normalisation sont stables et identiques au
plan §1.1, à la v1 et à la normalisation v2.

```text
run strict      : 225 dossiers, 82 __init__ manquants, 584 fichiers .py,
                  205 fichiers de test, 2281 fonctions de test,
                  bare 105 dans 99 fichier(s), hacks 5, parse 0,
                  discover simulé : racine non importable, 0 cas,
                  arbre BOUGÉ (1 fichier ajouté pendant la mesure, 5,3 s)
                  → GARDE ÉCHEC (exit 1)
run plancher    : 225 dossiers, 81 __init__ manquants, 588 fichiers .py,
                  206 fichiers de test, 2295 fonctions, bare 105/99,
                  hacks 5, parse 0, arbre BOUGÉ (8 écarts, 7,9 s)
                  → GARDE ÉCHEC (exit 1, refus arbre en mouvement seul)
```

Lecture :

- **Bare 105/99 et hacks 5 : réconciliation exacte** avec le plan §1.1.
  Le plancher AST 1300 est largement franchi (2281+), mais le plancher
  **découvert simulé est à 0** : sans `__init__.py` racine, discover ne
  voit rien. C'est exactement le faux vert que la v1 ne pouvait pas
  distinguer (elle passait en plancher seul) et que la v2 nomme.
- **Simulation confirmée par le loader réel** (loader seul, 0 test
  exécuté) : `discover(start_dir="yourcut/catalogue", top_level_dir=".")`
  → `ImportError: Start directory is not importable: '…/yourcut/catalogue'`,
  comme prédit.
- **Le refus arbre en mouvement se déclenche en local** (1 puis 8 écarts
  en ~5–8 s de mesure) : attendu tant que des zones parallèles écrivent.
  Les comptages restent affichés ; seul le verdict est refusé. En CI le
  checkout est figé, le refus y serait un vrai signal (génération de
  fichiers pendant le step, par exemple).
- Durée du garde : 5,3–7,9 s sur cette VM (scan + re-hash, ~585 fichiers)
  → timeout de step proposé **3 min** (borne basse de la formule).

## Step CI proposé (non appliqué)

À brancher seulement après normalisation et suite locale verte (plan §3
étapes 1–4), dans le job `check`, après le step Python existant. Généré
par `--propose-ci-step` sur la mesure ci-dessus :

```yaml
      - name: Garde catalogue 1320 (plancher, imports, discover simulé)
        timeout-minutes: 3
        run: |
          set -euo pipefail
          echo "[heartbeat $(date -u +%H:%M:%S) UTC] garde catalogue"
          python3 -m yourcut.catalogue.ci_gate_v2 --floor 1300

      - name: Tests catalogue 1320 (unittest discover)
        timeout-minutes: 10
        run: |
          set -euo pipefail
          echo "[heartbeat $(date -u +%H:%M:%S) UTC] tests catalogue"
          python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'
```

Avertissements émis avec la proposition : durée discover **non mesurée**
(étape 4 pas encore faite, 10 min par défaut du plan §3 étape 5, à
recalculer avec `--discover-seconds` après mesure) ; timeout du job
`check` à relever à **18 min** (3 + 10 + 5) contre 10 actuels, plutôt que
déplacer le step après les builds Rust. Pas de `pip install` (zéro
dépendance, plan §1), pas de `-v`, pas de nouveau job.

## Preuves (tests du prototype)

`yourcut/catalogue/ci_gate_v2/test_gate_v2.py` — fixtures synthétiques en
dossiers temporaires, aucun fichier du vrai catalogue importé/modifié :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.ci_gate_v2.test_gate_v2 -v
# Ran 22 tests — OK (skipped=1 : mesure réelle, opt-in)

YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest \
  yourcut.catalogue.ci_gate_v2.test_gate_v2.TestRealCatalogue -v
# Ran 1 test — OK (≥1300 fonctions, 0 parse, simulation cohérente ;
# arbre stable volontairement hors assertions, il bouge)
```

Couvert : arbre propre strict OK + cas découverts comptés, plancher borne
exacte (égal passe, en dessous échoue sur les deux planchers), racine
sans `__init__` (non importable, 0 cas, plancher seul passe sans prétendre
la découvrabilité), sous-dossier sans `__init__` (saut silencieux listé,
autres fichiers découverts), bare sans hack (échec prédit), bare + hack et
bare en `try` (fragiles, strict échoue quand même), formes bare vs
absolu/relatif/stdlib/frère d'un autre dossier, hacks
insert/append/extend/`+=`, parse bloquant même en plancher seul, refus
arbre bougé (modification, ajout fichier+dossier, aussi en plancher seul),
non-Python hors manifeste (pas de refus), manifeste déterministe et diffs,
snapshot cohérent, exclusion des dossiers outils, racine invalide
(exception + CLI exit 2), proposition CI (steps séparés, ordre garde avant
discover, timeouts calculés/bornés, avertissements, pas de pip), CLI
exit 0/1 + JSON.

## Limites / non vérifié

- La simulation discover est un **modèle pur**, pas le loader réel :
  `discovered_cases` est un proxy AST (`subTest`, génération dynamique,
  classes non-`TestCase` peuvent créer un écart avec les cas `unittest`
  réels — d'où le plancher avec marge, à re-comparer après normalisation,
  plan §3 étape 3). Elle ne prédit ni les échecs d'import par dépendance
  transitive (un source qui importe bare depuis un autre dossier), ni les
  imports dynamiques (`importlib`/`__import__`), ni que les tests passent.
  La preuve loader réelle reste l'étape 3 du plan, après normalisation
  (la normalisation v2 la fournit déjà en virtuel, avant application).
- Bare = module frère du même dossier uniquement (définition v1/plan,
  réconciliation 105/99) : un import bare d'un module d'un autre dossier
  du catalogue n'est pas compté bare ici ; il échouerait à l'import réel
  et serait attrapé par l'étape 3/4, pas par ce garde.
- Le refus arbre en mouvement rend le verdict local presque toujours
  refusé tant que des zones parallèles écrivent (mesuré ci-dessus) : gel
  requis pour un verdict local, ou s'en tenir aux comptages affichés.
  Assouplir (refus seulement sur les fichiers comptés, par exemple) est
  une décision explicite, pas un défaut.
- Durées mesurées sur cette VM seulement ; runner GitHub non vérifié.
  Durée du discover complet inconnue (aucun test du catalogue exécuté).
- Non branché : `.github/workflows/ci-yourcut.yml` non touché par ce
  prototype (il porte des modifications d'un chantier parallèle,
  étrangères à cette zone). Ordre du plan §3 inchangé : normaliser,
  prouver en local, brancher ensuite.
