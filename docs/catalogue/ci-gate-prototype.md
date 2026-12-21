# Prototype garde CI catalogue — comptages AST, plancher 1300

> Statut : **prototype non branché**. Aucune CI modifiée, aucun commit,
> aucun import du catalogue touché, aucun test du catalogue exécuté.
> Zone : `yourcut/catalogue/ci_gate/` + ce document.
> Référence : `docs/catalogue/plan-tests-ci.md` (§2 convention cible,
> §5 garde anti-saut-silencieux).

## Ce que fait le garde

Logique pure AST (`yourcut/catalogue/ci_gate/gate.py`) : il lit les fichiers
`.py` sous la racine, les parse avec `ast.parse`, et compte — sans jamais
importer ni exécuter le code scanné, sans rien écrire :

| Compteur | Définition |
|---|---|
| Dossiers | Tous les dossiers sous la racine, racine incluse, hors `__pycache__`, dossiers cachés et `ci_gate` lui-même |
| `__init__.py` manquants | Dossiers comptés sans `__init__.py` (`.` = la racine) |
| Fichiers / fonctions de test | Fichiers `test_*.py` ; `def test_*` et `async def test_*` dedans (AST, toute profondeur) |
| Imports bare | Module frère (même dossier, `.py` ou sous-dossier) importé sans préfixe de package : `from X import …`, `from X import *`, `from X.sub import …`, `import X [as …]`. Relatifs et absolus `yourcut.catalogue.…` ignorés |
| Hacks `sys.path` | Appels `sys.path.insert/append` (interdits, plan §2.3) |
| Erreurs de parse | Fichiers rejetés par `ast.parse` ou le décodage UTF-8 : comptés et bloquants, jamais ignorés |

`ci_gate` est exclu de son propre scan : l'outil ne gonfle pas le plancher
qu'il surveille avec ses propres tests. (Son `test_gate.py` sera en revanche
découvert par le futur `discover` du catalogue : auto-test gratuit, imports
relatifs, aucun effet sur le plancher AST.)

## Modes et codes de sortie

- **Strict (défaut)** — convention cible du plan §2 : échoue si fonctions de
  test < plancher, ou erreur de parse, ou `__init__.py` manquant, ou import
  bare, ou hack `sys.path`.
- **`--floor-only`** — garde du plan §5 : plancher + erreurs de parse
  seulement. À brancher une fois la normalisation faite (ou en attendant,
  pour prouver que le catalogue n'est pas sauté en silence).
- Plancher par défaut : **1300** fonctions de test (`--floor N` pour ajuster ;
  relever quand le catalogue grandit durablement, plan §5).
- Sortie : `0` garde OK, `1` garde en échec (raisons listées), `2` racine
  invalide — un garde qui ne trouve pas le catalogue échoue, il ne passe
  jamais en silence. `--json` pour un rapport machine.

```bash
# Depuis la racine du dépôt, lecture seule, aucun test du catalogue lancé :
python3 -m yourcut.catalogue.ci_gate              # strict
python3 -m yourcut.catalogue.ci_gate --floor-only # plancher 1300 seul
python3 -m yourcut.catalogue.ci_gate --json
```

## Mesure réelle (lecture seule, 2026-12-21 ~15:59 CET)

Arbre en mouvement (zones parallèles actives) : les totaux bougent d'une
mesure à l'autre, les bloqueurs de normalisation sont stables.

```text
catalogue : yourcut/catalogue (mode plancher seul, plancher 1300)
  dossiers            : 174
  __init__.py manquant: 75
  fichiers Python     : 444 → 447 (mesures successives)
  fichiers de test    : 168
  fonctions de test   : 1429
  imports bare        : 105 dans 99 fichier(s)
  hacks sys.path      : 5
  erreurs de parse    : 0
GARDE OK        (plancher seul, exit 0)
GARDE ÉCHEC     (strict, exit 1 : 75 __init__ manquants, 105 bare, 5 sys.path)
```

Réconciliation avec le plan (rédigé ~15:55 CET : 170 dossiers, 74 `__init__`
manquants, 166 fichiers de test, 1375 fonctions, 105 bare / 99 fichiers,
5 hacks) :

- **Bare 105/99 et hacks 5 : identiques au plan** — la détection AST du
  prototype retrouve exactement les chiffres du §1.1.
- Fonctions 1429 = 1375 + 23 (`validateur_matrice/`) + 31
  (`registre_outils/`), zones ajoutées en parallèle depuis le plan ;
  fichiers de test 168 = 166 + ces 2 zones.
- Dossiers 174 et `__init__` manquants 75 : ajouts parallèles
  (`registre_outils/`, `validateur_matrice/`, `renommage_rapports/`…),
  dont un dossier sans `__init__.py` de plus que les 74 du plan
  (racine + 73 agents).

Verdict : le plancher 1300 est déjà franchi en comptage AST, mais le mode
strict échoue — c'est l'état attendu **avant** la normalisation (plan §3 :
normaliser et prouver en local avant de brancher la CI).

## Preuves (tests du prototype)

`yourcut/catalogue/ci_gate/test_gate.py` — fixtures synthétiques en
dossiers temporaires, aucun fichier du vrai catalogue importé :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.catalogue.ci_gate.test_gate -v
# Ran 11 tests — OK (skipped=1 : mesure réelle, opt-in)

YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 \
  python3 -m unittest yourcut.catalogue.ci_gate.test_gate.TestRealCatalogue -v
# Ran 1 test — OK (vrai catalogue ≥ 1300, 0 erreur de parse)
```

Couvert : comptages exacts d'un arbre propre, `__init__` manquants racine +
sous-dossier, formes bare (`import`, `from *`, sous-module frère) vs
absolu/relatif/stdlib/frère d'un autre dossier, hacks `sys.path`, plancher
1300 par défaut et borne exacte (égal passe, en dessous échoue), erreur de
parse bloquante même en plancher seul, racine invalide qui lève au lieu de
passer, exclusion de `ci_gate`/`__pycache__` du scan.

## Limites / non vérifié

- Le comptage AST `def test_*` est un **proxy** du nombre de cas `unittest`
  découverts (plan §5) : génération dynamique, `subTest` ou classes non
  `TestCase` peuvent créer un écart. Après normalisation, comparer les deux
  chiffres avant de choisir le plancher définitif.
- Le garde ne prouve ni l'importabilité réelle (loader) ni que les tests
  passent : il remplace le heredoc plancher du plan §5, pas le `discover`.
- Durée locale mesurée : ~12–15 s de mur sur cette VM (disque lent,
  ~2 s CPU) pour ~445 fichiers ; à re-mesurer sur le runner CI.
- Non branché : aucun step ajouté à `.github/workflows/ci-yourcut.yml`
  (le fichier porte par ailleurs des modifications d'un chantier parallèle,
  étrangères à ce prototype). Branchement proposé, après normalisation
  (plan §3 étapes 1–4) : un step `python3 -m yourcut.catalogue.ci_gate`
  (strict) juste avant le `discover -s yourcut/catalogue -t .`.
