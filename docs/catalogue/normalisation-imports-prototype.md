# Prototype normalisation des imports catalogue — plan dry-run AST

> Statut : **prototype dry-run non appliqué**. Aucun fichier du catalogue
> modifié, aucune CI touchée, aucun commit.
> Zone : `yourcut/catalogue/normalisation_imports/` + ce document.
> Références : `docs/catalogue/plan-tests-ci.md` (§2 convention cible,
> §3 étapes 1-2, §4 collisions), `docs/catalogue/ci-gate-prototype.md`
> (mêmes définitions de comptage).

## Ce que fait le prototype

Logique pure AST (`normalisation_imports/plan.py`) : il lit les fichiers
`.py` sous la racine, les parse avec `ast.parse`, et produit un **plan**
d'actions textuelles (chemin, lignes, avant, après). Il n'existe aucune
fonction d'application dans le module : rien n'est écrit, le code scanné
n'est ni importé ni exécuté. Un futur applicateur exécutera le plan
après relecture — ou le refusera s'il contient des refus.

| Action | Règle (plan §2/§3) |
|---|---|
| `create_init` | `__init__.py` manquant : docstring seule à la racine, vide ailleurs ; les existants (dont les 27 ré-exports) ne sont jamais touchés |
| `rewrite_import` | Import bare d'un module frère → absolu `yourcut.catalogue.<dossier>.<module>` : `from X import …` (multi-ligne parenthésé préservé verbatim hors préfixe), `from X import *`, `from X.sub import …`, `import X [as …]` (y compris mixte `import unittest, X as t` dédoublé), y compris dans une fonction (indentation préservée, cas réel `agent_043` ×3) |
| `remove_sys_path` | Ligne autonome `sys.path.insert/append` au niveau module |
| `trim_unused_import` | Import devenu inutile parce qu'il ne servait qu'au hack supprimé (`sys`/`os`/`pathlib`), vérifié par AST : un nom encore utilisé ailleurs — ou seulement cité dans une chaîne (annotation différée) — est conservé (cas réel `agent_117` : `Path` conservé, `sys` élagué) |
| `remove_fallback` | `try: from X import … / except ImportError: from yourcut.catalogue.…X import …` réduit à l'import absolu, seulement si les deux branches sont strictement équivalentes (module et noms/alias identiques) |
| `fix_docstring` | Commande de lancement bare dans la docstring du module (`discover -s …/agent_NNN` sans `-t`, `python3 -m unittest test_X`) remplacée par la forme qualifiée ; une commande canonique avec `-t .` est laissée intacte |

**Simulation en mémoire** (`simulate`) : le plan est appliqué aux textes
en mémoire, chaque fichier modifié est re-parsé et re-compté (bare,
hacks, erreurs de parse). Résidu non nul = plan à corriger, avant même
de toucher le disque. Sur fixtures, l'arbre simulé re-planifié donne un
plan vide (idempotence prouvée par test).

`normalisation_imports` est exclu de son propre scan, comme `ci_gate`
s'exclut du sien. `ci_gate` est en revanche scanné : déjà propre,
0 action.

## Refus de collisions et cas ambigus

Le plan est **non applicable** (sortie 1, raisons listées) plutôt que
de deviner, si l'un de ces cas se présente :

- collision module/package (`X.py` et `X/` dans le même dossier),
  frères ne différant que par la casse, dossier non-identifiant ;
- import bare masquant la stdlib (`json.py` frère + `import json`) ;
- import bare sans frère mais homonyme ailleurs dans le catalogue
  (résolution possible vers le mauvais module via `sys.path` pollué,
  le risque du plan §4) ;
- double liaison du même nom au niveau module (cibles différentes ou
  doublon redondant bare + absolu) ;
- `import X.Y` bare sans alias (l'attribut sous-module ne serait pas
  garanti après réécriture), import bare dans un `try` qui n'est pas le
  fallback reconnu, fallback non équivalent ;
- hack `sys.path` non autonome ou imbriqué (`sys.path += …`, dans une
  fonction), erreur de parse, actions planifiées chevauchantes.

Les homonymes **entre dossiers** (plan §4) sont rapportés comme
collisions bénignes, sans bloquer : inoffensives sous noms qualifiés
(`discover -t .`), destructrices en noms bare — c'est ce que la
réécriture supprime. Le plan donne pour chacune la liste des chemins.

## CLI et codes de sortie

```bash
# Depuis la racine du dépôt, lecture seule, aucun test du catalogue lancé :
python3 -m yourcut.catalogue.normalisation_imports
python3 -m yourcut.catalogue.normalisation_imports --json
python3 -m yourcut.catalogue.normalisation_imports --show-actions 20
```

Sortie : `0` plan applicable et simulation propre, `1` refus ou résidu
après simulation, `2` racine invalide — un plan qui ne trouve pas le
catalogue échoue, il ne passe jamais en silence.

## Mesure réelle (lecture seule, 2026-12-21 ~16:05 CET)

Arbre en mouvement (zones parallèles actives pendant la mesure :
dossiers 176 → 185, fichiers Python 451 → 488, `__init__` manquants
75 → 74 quand `alias_outils/` a reçu le sien). Les bloqueurs de
normalisation sont stables et identiques au plan et à `ci_gate` :

```text
catalogue : yourcut/catalogue (dry-run, aucun fichier modifié)
  dossiers            : 185
  fichiers Python     : 488
  __init__.py manquant: 74
  imports bare        : 105 dans 99 fichier(s)
  actions create_init         : 74
  actions rewrite_import      : 104
  actions remove_sys_path     : 5
  actions trim_unused_import  : 6
  actions remove_fallback     : 1
  actions fix_docstring       : 2
  fichiers à modifier : 99
  collisions bénignes : 39 noms homonymes entre dossiers (plan §4)
  simulation mémoire  : 99 fichiers modifiés, 74 __init__ créés,
                        résidu bare=0 hacks=0 parse=0
PLAN APPLICABLE (dry-run : rien n'a été écrit)   (exit 0)
```

Réconciliation :

- **105 bare / 99 fichiers = 104 `rewrite_import` + 1 `remove_fallback`**
  (`agent_091`) : exactement les chiffres du plan §1.1 (85 `from`,
  19 `from *`, 1 `import … as t` en `agent_025`).
- **74 `create_init`** = racine + 73 dossiers agents (plan §3 étape 1 ;
  mesure intermédiaire à 75 tant qu'`alias_outils/` n'avait pas le sien).
- **5 hacks `sys.path`** (agents 027, 029, 096, 117, 142) et
  **6 élagages** : 027/029 (`sys, pathlib` dans la ligne mixte),
  096 (`os` et `sys`, lignes séparées), 117 (`sys` seul, `Path`
  conservé car réutilisé), 142 (`os, sys`).
- **2 docstrings** : `agent_004`, `agent_081` (plan §1.1).
- Contre-vérification `ci_gate --floor-only` dans la même fenêtre :
  74 `__init__` manquants, 105 bare / 99 fichiers, 5 hacks, 0 erreur
  de parse — bloqueurs identiques par un second outil.
- Preuve dry-run : le test fixtures compare les SHA-256 de l'arbre
  avant/après `build_plan` + `simulate` (identiques). Sur le vrai
  catalogue, l'empreinte globale a bougé pendant la mesure, mais par
  les écritures des zones parallèles (fichiers datés pendant la
  fenêtre, hors de cette zone), pas par ce prototype qui n'a aucun
  chemin d'écriture.

## Preuves (tests du prototype)

`yourcut/catalogue/normalisation_imports/test_plan.py` — fixtures
synthétiques en dossiers temporaires, aucun fichier du vrai catalogue
importé :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.normalisation_imports.test_plan -v
# Ran 24 tests — OK (skipped=1 : mesure réelle, opt-in)

YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest \
  yourcut.catalogue.normalisation_imports.test_plan.TestRealCatalogue -v
# Ran 1 test — OK (≥105 bare, ≥99 fichiers, ≥74 __init__,
#                  0 refus, simulation propre)
```

Couvert : arbre propre (plan vide), racine invalide qui lève,
`__init__` racine/agents et existant intact, toutes les formes bare
(multi-ligne, `*`, sous-module, alias, mixte stdlib, dans une
fonction), `import X.Y` sans alias refusé, hack + élagage, import
conservé si réutilisé ou cité en chaîne, hack imbriqué refusé,
fallback équivalent et non équivalent, collisions bénignes entre
dossiers (cibles qualifiées distinctes) vs refusées (module/package,
stdlib, homonyme sans frère, nom lié, casse, dossier non-identifiant,
parse), docstrings bare et canonique, aucun fichier modifié
(SHA-256), idempotence sur arbre simulé.

## Limites / non vérifié

- Le plan ne prouve ni l'importabilité réelle (loader `unittest`) ni
  que les tests passent : c'est les étapes 3-4 du plan §3, après
  application. La simulation prouve seulement : textes résultants
  parsables, 0 bare, 0 hack.
- Élagage prudent mais pas exhaustif : un nom utilisé via
  `globals()`/`eval` ou ré-exporté implicitement ne serait pas vu ;
  les 6 élagages réels sont listés ci-dessus et relisibles un par un
  dans le plan JSON (`--json`) avant application.
- Durée locale mesurée : ~25-30 s de mur sur cette VM (disque lent)
  pour ~490 fichiers ; à re-mesurer sur le runner CI si l'outil y est
  branché un jour.
- Non appliqué, non branché : l'ordre du plan §3 reste la référence
  (normaliser et prouver en local avant le premier commit du
  catalogue, step CI ensuite). L'applicateur futur devra re-geler
  l'arbre, re-planifier, vérifier 0 refus + simulation propre, puis
  appliquer les actions telles quelles (avant/après fournis) et
  enchaîner sur le loader (plan §3 étape 3).
