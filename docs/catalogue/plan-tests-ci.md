# Plan exact — normalisation imports/packages du catalogue + CI `unittest discover`

> Statut : **plan seulement**. Aucun code touché, aucun commit, lors de la rédaction
> (2026-12-21 ~15:55 CET, branche `main`, HEAD `1709a71`).
> Zone d'exécution future : `yourcut/catalogue/**` + `.github/workflows/ci-yourcut.yml`.
> Tout le reste du dépôt est hors zone (l'arbre de travail contient par ailleurs
> 257 entrées `git status` d'autres chantiers : ne jamais faire `git add -A`).

## 1. Chiffres vérifiés (commandes légères, lecture seule)

Méthode : comptages `pathlib`/`ast`/`grep` + import par le loader `unittest`
(`PYTHONDONTWRITEBYTECODE=1`, aucun test exécuté). Python local 3.12.3.

| Mesure | Valeur vérifiée |
|---|---|
| Dossiers `yourcut/catalogue/agent_001` … `agent_150` | **150**, aucun manquant, 1 fichier `test_*.py` chacun |
| Fonctions `def test_*` dans ces 150 fichiers | **1043** |
| Fichiers de test hors agents (`p0_*`/`p1_*`, 14 dossiers) | 16 fichiers, 332 fonctions |
| **Total catalogue** | **166 fichiers de test, 1375 fonctions `def test_*`** |
| Fichiers Python catalogue | 437 (166 tests + 175 sources hors `__init__` + 96 `__init__.py`) |
| Autres fichiers catalogue | 150 `spec.json` (1/agent), 9 `.md`, 346 `.pyc` (ignorés par `.gitignore:39-40`) |
| `yourcut/catalogue/__init__.py` | **absent** |
| `__init__.py` dans les dossiers agents | 77 présents / **73 absents** |
| `__init__.py` dans `p0_*`/`p1_*` (+ leurs 5 sous-dossiers `tests/`) | tous présents (19/19) |
| Suivi git | `git ls-files yourcut/catalogue docs/catalogue` = **0 fichier** (tout est `??`) |
| Dépendances externes (imports non-stdlib, non-locaux) | **aucune** — CI sans `pip install` |
| Config test à la racine | aucun `pyproject.toml` / `setup.cfg` / `pytest.ini` / `tox.ini` |

### 1.1 Réconciliation « 93/150 imports bare cassés »

Analyse AST des 150 tests agents (import « bare » = module frère importé sans
préfixe de package, ex. `from workspace_prefs import …`) :

| Catégorie | Fichiers | Depuis la racine du dépôt |
|---|---|---|
| Bare seul, sans filet | **93** | **cassés** (`ModuleNotFoundError`) |
| Bare + hack `sys.path.insert(0, …parent)` | 5 | passent, mais polluent `sys.path`/`sys.modules` |
| Bare + fallback `try/except` vers l'import absolu | 1 (`agent_091`) | passe par le fallback |
| Absolu seul `yourcut.catalogue.agent_NNN.…` | 51 | OK |
| **Total bare** | **99 fichiers, 105 instructions** | 85 `from X import …`, 19 `from X import *`, 1 `import X as t` (`agent_025`) |

Les 16 tests `p0_*`/`p1_*` sont déjà 100 % en imports absolus : **ne pas y toucher**.
Les 175 modules sources n'ont **aucun import bare** (168 sans import local,
7 en imports relatifs, dans `p1_*`) : **ne pas y toucher**.
Les 96 `__init__.py` existants : 69 docstring/vides, 27 ré-exports relatifs,
aucun n'importe un module de test : **les conserver tels quels**.

Fichiers `sys.path` à nettoyer (5) : `agent_027/test_reframe.py`,
`agent_029/test_effects.py`, `agent_096/test_export_plan.py`,
`agent_117/test_agent_117.py`, `agent_142/test_qc_detect.py`.
Cas spécial : `agent_117` est le seul agent multi-sources (4 modules + test).
Docstrings de lancement bare à corriger (2) : `agent_004/test_workspace_prefs.py`,
`agent_081/test_library.py`.

### 1.2 Preuves du comportement actuel de `discover` (loader seul, 0 test lancé)

```text
discover(start_dir="yourcut/catalogue", top_level_dir=".")  → ImportError:
  "Start directory is not importable: '…/yourcut/catalogue'"   (pas de __init__.py)
discover(start_dir="yourcut", top_level_dir=".")            → 674 cas, 0 échec,
  0 module yourcut.catalogue chargé                            (saut SILENCIEUX du catalogue)
discover(start_dir="yourcut/catalogue", top_level_dir=None) → 746 cas dont
  25 _FailedTest (imports bare), 134 modules catalogue chargés
```

Lecture : sans `__init__.py`, `unittest discover` ne descend pas dans le dossier.
Donc (a) la commande documentée `discover -s yourcut` (README, `docs/progress.md`)
**ne teste pas le catalogue du tout, en silence** — faux vert ; (b) seuls les
77 agents avec `__init__.py` + les 16 `p0/p1` sont découverts depuis
`yourcut/catalogue`, et 25 d'entre eux échouent à l'import (les 93 − 68 agents
bare sans `__init__`, jamais découverts, donc jamais signalés).
Import direct vérifié : `yourcut.catalogue.agent_001.test_project_lifecycle` OK
(namespace package PEP 420), `…agent_004.test_workspace_prefs` et
`…agent_007.test_import_parsers` → `ModuleNotFoundError: No module named …`.

### 1.3 État CI actuel

`.github/workflows/ci-yourcut.yml`, job `check` (porte fail-fast, timeout 10 min) :
un seul step Python, 3 modules nommés explicitement
(`yourcut.core.test_catalog`, `yourcut.core.test_migrations`, `yourcut.mcp.test_scopes`).
Le mot « catalogue » dans le commentaire désigne `yourcut.core.test_catalog`,
**pas** `yourcut/catalogue/` : le catalogue 1320 est absent de la CI, et de toute
façon invisible pour elle tant qu'il n'est pas commité.
Déclencheurs déjà bons : `push`/`pull_request` sur `yourcut/**` et sur le workflow
lui-même (un changement `docs/catalogue/**` seul ne déclenche rien, c'est voulu).
Python = `python3` système du runner, aucun `setup-python` : garder ce choix
(zéro dépendance, cf. §1), ne pas introduire d'action supplémentaire.

## 2. Convention cible (une seule, pour les 166 fichiers)

1. **Package régulier partout** : `__init__.py` dans `yourcut/catalogue/`,
   dans les 150 dossiers agents, (déjà fait : `p0_*`, `p1_*`, leurs `tests/`).
   Total cible : 170 dossiers, 170 `__init__.py`.
2. **Import absolu unique** dans les tests :
   `from yourcut.catalogue.agent_NNN.<module> import …`
   (c'est déjà la forme des 51 + 16 fichiers sains ; on aligne les 99 autres).
3. **Interdits après normalisation** : import bare d'un module frère,
   `sys.path.insert/append`, fallback `try/except ImportError` d'import,
   lancement d'un fichier de test comme script, `discover` sans `-t .`.
4. Les nouveaux `__init__.py` sont **vides ou docstring seule** : aucun ré-export
   (évite coût d'import et cycles ; les 27 ré-exports existants restent, ils sont
   relatifs et ne touchent pas les tests).
5. Commande canonique, depuis la racine du dépôt :
   `python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'`
   (`-t .` = noms qualifiés `yourcut.catalogue.agent_NNN.test_…`, condition
   anti-collision du §4 ; sans `-t`, les noms retombent en `agent_NNN.test_…`
   et les imports absolus restent valides mais les rapports sont ambigus).

Ne pas renommer les fichiers de test ni les modules sources : les noms qualifiés
suffisent (§4), un renommage casserait les `spec.json`/docs qui citent les chemins.

## 3. Ordre d'exécution exact

> Règle d'ordre : **normaliser et prouver en local AVANT le premier commit du
> catalogue, et ajouter le step CI dans le même commit ou après** — jamais la CI
> d'abord (rouge garanti : 93 imports cassés + dossier non importable), jamais
> un commit catalogue seul poussé en croyant la CI verte (elle ne le voit pas).

### Étape 0 — Gel et inventaire (5 min, lecture seule)
- Rejouer les comptages du §1 ; si les chiffres ont bougé (autres agents actifs),
  mettre ce plan à jour avant d'écrire quoi que ce soit.
- Lister les 73 dossiers sans `__init__.py` et les 99 fichiers bare par script AST
  (pas à la main) ; conserver la liste dans le rapport d'exécution.

### Étape 1 — Packages (74 fichiers créés, 0 modifié)
- Créer `yourcut/catalogue/__init__.py` (docstring seule, ex. « Catalogue 1320… »).
- Créer `__init__.py` vide dans chacun des 73 dossiers agents qui n'en ont pas.
- Ne toucher ni aux 77 existants, ni à `p0_*`/`p1_*`.
- Preuve : comptage dossiers/`__init__.py` = 170/170 sous `yourcut/catalogue`
  (catalogue + 150 agents + 14 `p0/p1` + 5 `tests/`).

### Étape 2 — Réécriture des 99 imports bare (script AST, pas regex aveugle)
Transformation mécanique, par fichier `yourcut/catalogue/agent_NNN/test_*.py` :
- `from X import a, b` → `from yourcut.catalogue.agent_NNN.X import a, b`
  (y compris `from X import *`, 19 cas, inchangés dans leur forme `*`).
- `import X as t` → `from yourcut.catalogue.agent_NNN import X as t`
  (1 cas : `agent_025/test_transform_plan.py`).
- Supprimer les 5 lignes `sys.path.insert(…)` et les imports `sys`/`os`/`pathlib`
  devenus inutiles **seulement s'ils ne servent plus ailleurs dans le fichier**
  (vérifier par AST ; sinon les garder).
- `agent_091` : supprimer la branche `try` bare, garder l'import absolu seul.
- Corriger les 2 docstrings de lancement bare (§1.1) vers la commande canonique
  ou `python3 -m unittest yourcut.catalogue.agent_NNN.<test> -v`.
- Ne modifier aucun corps de test, aucune assertion, aucun module source.
- Preuve : ré-analyse AST → bare = 0, `sys.path` = 0, fallback = 0 ;
  `git diff --stat` limité aux 99 fichiers de test (+ 74 créations de l'étape 1).
  (Le catalogue étant non suivi, le diff se fait contre la liste de l'étape 0.)

### Étape 3 — Preuve loader (avant tout lancement de tests)
```bash
PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'
import unittest
suite = unittest.TestLoader().discover(
    start_dir="yourcut/catalogue", pattern="test_*.py", top_level_dir=".")
failed = []
def walk(s):
    for t in s:
        if isinstance(t, unittest.TestSuite): walk(t)
        elif t.__class__.__name__ == "_FailedTest": failed.append(str(t))
walk(suite)
print("cas:", suite.countTestCases(), "échecs d'import:", len(failed), failed[:10])
PY
```
Critères : `échecs d'import: 0`, et nombre de cas cohérent avec les 1375
`def test_*` (écart possible si `subTest`/génération dynamique : l'expliquer,
pas l'ignorer). Tout `_FailedTest` restant = retour étape 2, pas de contournement.

### Étape 4 — Exécution complète locale + tri
```bash
time python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'
```
- Noter durée réelle et résultat exact (OK / failures / errors, noms qualifiés).
- Attendu possible : des échecs **réels** jusqu'ici invisibles (68 agents jamais
  découverts depuis la racine, tests seulement lancés en isolation par dossier).
  Tri par échec : (a) relancer le module seul en nom qualifié — s'il passe seul
  et échoue en suite, c'est une pollution d'état/`sys.modules` résiduelle à
  corriger à la racine ; (b) s'il échoue seul, c'est un vrai bug de test ou de
  code, à rapporter, pas à masquer (ni `skip`, ni suppression sans décision).
- La CI ne se branche que sur une suite locale verte, ou sur une liste d'échecs
  explicitement acceptée et documentée ici.

### Étape 5 — Step CI (dans `check`, après le step Python existant)
Ajouter un step séparé (attribution d'échec claire), même style que l'existant
(heartbeat, `set -euo pipefail`, timeout) :

```yaml
      - name: Tests catalogue 1320 (unittest discover)
        timeout-minutes: 10
        run: |
          set -euo pipefail
          echo "[heartbeat $(date -u +%H:%M:%S) UTC] tests catalogue"
          python3 -m unittest discover -s yourcut/catalogue -t . -p 'test_*.py'
```

- Pas de `-v` : 1375 lignes de log sans valeur ; les échecs affichent les noms
  qualifiés. Pas de `pip install` (zéro dépendance). Pas de nouveau job :
  `check` est déjà la porte fail-fast et le checkout est déjà fait ; un job
  séparé paierait un second runner pour rien. Si la durée mesurée à l'étape 4
  dépasse ~3 min, relever `timeout-minutes` du job `check` (10 min) en
  conséquence et le noter, plutôt que déplacer le step après les builds Rust.
- Garde anti-saut-silencieux (recommandée, le faux vert du §1.2 est le risque
  principal) : avant le `discover`, un plancher de découverte —
  ```bash
          python3 - <<'PY'
          import unittest
          suite = unittest.TestLoader().discover(
              start_dir="yourcut/catalogue", pattern="test_*.py", top_level_dir=".")
          n = suite.countTestCases()
          print(f"catalogue: {n} cas découverts")
          assert n >= 1300, f"découverte catalogue incomplète: {n} cas"
          PY
  ```
  Plancher (1300 < 1375) et non égalité : les ajouts de tests ne cassent pas la
  CI, mais la perte silencieuse d'un dossier (ex. `__init__.py` supprimé) la
  fait échouer. Relever le plancher quand le catalogue grandit durablement.

### Étape 6 — Commit (staging chirurgical, jamais `git add -A`)
```bash
git add yourcut/catalogue docs/catalogue .github/workflows/ci-yourcut.yml
git status --porcelain   # vérifier : uniquement ces chemins en index
```
- `.pyc`/`__pycache__` déjà ignorés ; vérifier qu'aucun des 346 `.pyc` n'entre.
- Un seul commit « catalogue + normalisation + CI » est acceptable ; si on
  découpe, l'ordre sûr est (1) catalogue normalisé, (2) step CI — jamais
  l'inverse, et ne pas pousser (1) seul en annonçant une couverture CI.
- Preuve post-push : run CI du job `check` vert **avec le step catalogue
  visible dans le log** (nom + nombre de cas), pas seulement un badge vert.

## 4. Risques de collisions de noms (vérifiés)

Sous noms qualifiés (`-t .`), toutes les collisions ci-dessous sont **bénignes**.
Elles deviennent destructrices dès qu'on retombe en noms bare/top-level
(`sys.path`, `discover` sans `-t`, lancement par fichier, futur pytest sans
`importmode=importlib`) : le premier module chargé gagne dans `sys.modules`,
les suivants importent **le mauvais code en silence** ou échouent par attribut
manquant — pires que des échecs francs, car certains tests passent sur le
mauvais module.

- **Tests en double dans le catalogue : 16 noms, 36 fichiers.**
  ×3 : `test_animation.py` (agents 040/041/042), `test_export_plan.py`
  (095/096/099), `test_immersive.py` (134/135/136), `test_timeline_ops.py`
  (016/018/023). ×2 : `test_broadcast`, `test_core`, `test_export_profile`,
  `test_formats`, `test_integrations`, `test_library`, `test_logic`,
  `test_policy` (`p0_mcp`/`p0_mlt`), `test_productivity`, `test_publish_plan`,
  `test_qc_detect`, `test_security`.
- **Sources en double : 18 noms** (miroir des tests : `animation.py` ×3,
  `export_plan.py` ×3, `timeline_ops.py` ×3, `core.py` ×3 — agents 005/111/112,
  `contract.py` et `pipeline.py`/`policy.py` côté `p0/p1`, etc.).
  Cas concret : le hack `sys.path` d'`agent_096` charge `export_plan` bare ;
  tout test bare d'`agent_095`/`099` lancé ensuite dans le même processus
  réutiliserait ce module-là. Idem `qc_detect` (141/142, hack en 142).
- **Collisions catalogue ↔ reste de `yourcut/`** si un jour on lance
  `discover -s yourcut` sans `-t .` : `test_contract.py` (catalogue `p0_templates`
  vs `yourcut/quantum_connection/tests/`) et `test_pipeline.py`
  (`p0_captions_voix` vs `yourcut/pipeline/tests/`). À l'échelle `yourcut/` :
  219 fichiers de test, 18 noms en double, 40 fichiers concernés.
  → Ne pas élargir le step CI à `-s yourcut` sans refaire cette analyse ;
  le périmètre `yourcut/catalogue` + `-t .` est sûr.
- **Confusion de noms voisins** : `yourcut/catalogue/` (1320, non suivi) vs
  `yourcut/catalogues/` (suivi, JSON FilmCraft) vs `yourcut/core/catalog.py`
  (+ `test_catalog.py`, déjà en CI). Toute commande/rapport doit écrire le
  chemin complet ; « les tests catalogue en CI » sans chemin est ambigu.
- Aucune collision avec la stdlib (stems sources et tests vérifiés).
- `agent_117` (4 sources) : après normalisation, ses 4 imports deviennent
  qualifiés comme les autres ; vérifier qu'aucun de ses modules ne s'importe
  entre eux en bare (à ce jour : sources sans import bare, §1.1).

## 5. Non vérifié / hors périmètre de ce plan

- **Aucun test du catalogue n'a été exécuté** pour ce plan (loader seulement) :
  durée réelle, échecs réels des 68 agents jamais découverts, et nombre exact
  de cas `unittest` (vs 1375 `def test_*`) restent à mesurer à l'étape 4.
- Comportement sur le runner GitHub (version `python3` d'`ubuntu-latest`)
  non vérifié : à confirmer au premier run (étape 6), le code n'utilisant que
  la stdlib, le risque est faible mais pas nul (ex. `datetime`/`zoneinfo`).
- Les 53 fichiers de test `yourcut/` hors catalogue et leur couverture CI
  (seuls 3 modules y sont) : hors zone, chantier séparé.
- Contenu fonctionnel des 1320 fonctionnalités : hors périmètre, ce plan ne
  juge que l'importabilité et la découverte des tests.
