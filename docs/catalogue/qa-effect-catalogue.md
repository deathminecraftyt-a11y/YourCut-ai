# QA prototype catalogue d'effets — vérification indépendante

- **Date** : 2026-12-21. **Zone exclusive** : ce fichier seul. Aucun code
  modifié, aucun commit.
- **Objet** : `docs/catalogue/effect-catalogue-prototype.md` +
  `yourcut/catalogue/effect_catalogue/` (`catalogue.py` 720 l.,
  `fixtures_308.py` 131 l., `test_effect_catalogue.py` 350 l.,
  `__init__.py` 22 l.), croisés avec `integration-d.md` §2.1-2.2.
- **Méthode** : lecture complète du code, relance exacte de la suite,
  sondes adversariales indépendantes (scripts jetables, non conservés),
  grep de pureté. Skill `evidence-based-completion` appliqué : chaque
  verdict ci-dessous repose sur une sortie exécutée.

## Verdict

**Prototype sain dans son principe, mais NON validé en l'état pour le
branchement générateur.** La suite annoncée passe exactement (23/23) et
les comptes 308/pagination de base sont exacts, mais trois défauts
réels, non couverts par la suite, contredisent des affirmations du
document : filtre catégorie `Simulation` cassé sur les fixtures mêmes,
défauts non quantifiés acceptés en écriture, exceptions sur entrées
illisibles. À corriger (avec tests de non-régression) avant l'étape 1
complète d'integration-d.

## Preuves exécutées

### Suite relancée (exacte)

```
$ python3 -m unittest yourcut.catalogue.effect_catalogue.test_effect_catalogue -v
Ran 23 tests in 0.402s
OK            (exit 0)
```

Répartition : `TestParse308` 3, `TestPaginationCompacte` 4,
`TestClassification` 5, `TestValidateParams` 7, `TestParseRefusals` 4.
`python3 -m py_compile` des 4 fichiers : OK.

### 308 / résumé — conforme au document

Sonde indépendante sur `synthetic_registry()` :

```json
{"effects": 308, "gpu": 280, "params": 644,
 "effect_tiers": {"P1": 279, "P2": 28, "P3": 1},
 "param_tiers": {"P1": 614, "P2": 28, "P3": 2},
 "writable": 279, "conditional": 1, "read_only": 28,
 "refusals_by_code": {"layer_reference": 18, "unknown_param_type": 10},
 "registry_version": "synthetic-308-v1",
 "categories": ["blur","channel","color","distort","generate","keying",
   "matte","noise","perspective","sim","simulation","stylize","text",
   "time","transition"]}
```

308 ids uniques triés, chaque paramètre classé ou motivé : vérifié.
Ce sont bien les comptes des fixtures synthétiques, pas du registre
réel (3 283 paramètres) — le document le dit, c'est exact.

### Pagination — conforme, sauf le filtre catégorie (défaut n°1)

- Couverture complète sans recouvrement ni trou, ids triés, pour
  `page_size` ∈ {1, 7, 50, 100} (308/44/7/4 pages) ; dernière page
  à 50 = 8 fiches. Fiches compactes : 9 clés, jamais `params`.
- Taille mesurée : page de 50 = **10 008 octets JSON** (exactement le
  chiffre du document), page de 100 = 20 063, page de 1 = 322.
- Filtres combinés (sondes) : `blur+gpu_only` = 20, `Blur+tier P2` = 2,
  `gpu_only+writable_only` = 255, `query="synth_0"` = 99,
  `query="SIM"` = 23, requête vide de résultat = `ok, total 0, pages 0`.
- Refus honnêtes vérifiés au-delà de la suite : `page=1.0`,
  `page_size=50.0/True` → `invalid_page(_size)` ; `page=10^9` et
  `page=2` sur résultat vide → `page_out_of_range` ; `tier="p1"` →
  `unknown_tier` ; `writable_only=1` → `invalid_filter` ;
  `category=""`/`3` → `unknown_category` ; `query` de 128 car. acceptée,
  129 refusée. Aucun clamp silencieux constaté.

### Classification P1/P2/P3 — conforme sur les cas sondés

- 6 types simples P1, alias (`popup→enum`…), motifs P2 par paramètre,
  P3 conditionnel avec limites, partiel sans limites `read_only` :
  conformes (suite + sondes).
- **Un P2 dans un partiel domine** (affirmé au document, absent de la
  suite) : sondé avec et sans limites → `P2/read_only`,
  `validate_params(acknowledge_limits=True)` → `not_writable_p2`. ✔
- Partiel 0 paramètre avec limites → `P3/conditional`, validation
  acquittée OK ; sans limites → `P3/read_only`,
  `partial_limits_missing`. Effet complet 0 paramètre → `P1/writable`.
- Validation : défauts appliqués, 6 erreurs simultanées échec fermé
  (`normalized` vide), booléen ≠ entier, suggestion d'id proche,
  P2 refusé même `params={}`, acquittement P3 exigé : conformes.
- Pureté : grep `open(`/`subprocess`/`os.`/`pathlib`/`socket`/chemin
  Craft dans le paquet = seulement des mentions en docstrings ; imports
  = `difflib/json/math/re/dataclasses` ; aucune référence à
  `effect_catalogue` hors du paquet dans `yourcut/**/*.py` (aucun outil
  MCP enregistré, conforme). Registre injecté non muté par le parse.

## Défauts trouvés (par gravité)

### 1. Majeur — filtre catégorie `simulation`/`Simulation` cassé sur les fixtures

Comptage brut des fixtures : affichage `Simulation` = 23 effets
(22 synthétiques slug `simulation` + le partiel slug `sim`), slug
`simulation` = 22, slug `sim` = 1. Or :

```
list_effects(category="Simulation")  -> total 1  (ec.sim.ccparticleworld seul)
list_effects(category="simulation")  -> total 1  (idem)
list_effects(category="sim")         -> total 1  (correct)
```

Les 22 effets `ec.simulation.synth_*` sont inatteignables par le filtre
catégorie (slug comme affichage), alors que le document annonce les
filtres « catégorie slug/affichage » vérifiés — la suite ne teste que
`blur`/`Blur`, où slug et affichage coïncident. Cause racine :
`catalogue.py:386-394`, la correspondance mélange slug et nom
d'affichage puis retient `match[0]` (premier effet trié, ici le
partiel) comme slug unique. Toute catégorie dont l'affichage égale
celui d'un autre slug (cas réel probable : `sim` vs `simulation` dans
le registre Craft) perd silencieusement des effets, sans refus.
Correctif attendu : résoudre slug exact d'abord, sinon affichage →
ensemble de slugs, ou refuser l'ambiguïté ; + test sur `Simulation`.

### 2. Majeur — quantification contournée par les défauts ; pas entier ignoré

Le document promet quantification milli et échec fermé. Sondes :

```
number défaut 1.2345 (quantization 0.001) -> P1 ;
  validate_params({})            -> ok, normalized {"a": 1.2345}
  validate_params({"a": 1.2345}) -> refus not_quantized   (même valeur !)
color  défaut [0.1234,0,0]       -> P1, défaut appliqué tel quel
point  défaut [0.1234,0.5]       -> P1, idem
number quantization=2, défaut 1.5 -> P1, défaut appliqué
integer quantization=2, défaut 3  -> P1 ; validate {"a": 3} -> ok
```

`classify_param` ne vérifie pas que le défaut est un multiple du pas,
et `_validate_value` (`catalogue.py:525`) ignore `quantization` pour
`integer`. Résultat : `normalized` peut contenir une valeur que la
validation explicite refuse — exactement ce que l'encodage sans
flottant libre d'integration-d (§1, §3 étape 4) doit empêcher.
Incohérence inverse, mineure : `boolean`/`enum` avec
`quantization: 0` tombent en P2 `invalid_quantization` alors que le
pas n'y a pas de sens. Correctif : défaut hors pas → P2
(`invalid_default`), pas appliqué aux entiers ou refusé à la
classification ; tests des 4 cas ci-dessus.

### 3. Majeur — « aucune exception » contredit sur entrées illisibles

Le document et le module promettent « Aucune exception sur entrée
illisible », `classify_param` « Ne lève jamais ». Sondes :

```
classify_param(None / 42 / "x" / [])   -> AttributeError (.get)
parse_registry(JSON, défaut = 10**400) -> OverflowError
  "int too large to convert to float"   (json de 531 octets, forme acceptée)
validate_params(radius=10**400)        -> OverflowError
```

Cause : `_is_number` (`catalogue.py:224`) appelle `math.isfinite` sur
un `int` géant ; `classify_param` suppose un dict (API publique
exportée par `__init__`, la réserve en docstring ne suffit pas).
`NaN` en validation est, lui, proprement refusé (`invalid_type`).
Correctif : garde de type dans `classify_param`, `_is_number` borné
(rejet des `int` hors plage float) ; tests.

### 4. Moyen — parse fail-open sur champs absents ou incohérents

Sondes, toutes acceptées en `P1/writable` sans avertissement :

- clé `params` absente, ou faute de frappe `param: [{layer_ref…}]` →
  effet 0 paramètre inscriptible, le paramètre P2 disparaît en silence ;
- `gpu`/`status`/`category` absents → défauts `False`/`complete`/slug
  (`catalogue.py:623-639`) ;
- `category` sans rapport avec le slug de l'id (`ec.blur.x` +
  `"Totally Different"`) acceptée — c'est ce qui rend le défaut n°1
  possible ;
- champs inconnus effet/paramètre ignorés, `version` non-chaîne
  silencieusement perdue, `limits` en double acceptées.

Pour un artefact **généré** (integration-d §2.1 : source unique,
fraîcheur testée), un générateur qui casse un champ doit échouer
fermé, pas produire un catalogue amputé mais « writable ». À trancher
explicitement : champs requis + cohérence slug/catégorie, ou leniency
documentée et assumée. (Le refus d'un registre tuple,
`invalid_registry`, est cohérent avec les formes annoncées.)

### 5. Moyen — réponse bornée en nombre, pas en octets

« Pagination compacte bornée » / integration-d « réponse bornée en
taille » : seul `page_size ≤ 100` borne. Aucun plafond sur
nom/catégorie/limites/options/nombre de paramètres. Sonde : 50 effets
au nom de 100 000 caractères → page JSON de **5 008 578 octets** ;
détail d'un effet à 5 000 paramètres → 449 128 octets. Sur le registre
réel généré, les noms sont courts en pratique, mais la borne annoncée
n'est prouvée que sur fixtures (test `< 20_000`). Correctif : plafonds
de longueur au parse (nom, catégorie, limites, options) ou borne
d'octets explicite dans la réponse.

### 6. Mineur — fixtures : listes de défaut partagées entre registres

`fixtures_308.py:67` copie le second paramètre par `dict(...)`
(superficiel) : les listes `default` de `tint`/`center` sont partagées
par tous les effets concernés **et** entre appels successifs à
`synthetic_registry()` dans le même processus. Sonde : muter
`tint.default[0]` dans un premier registre contamine les registres
générés ensuite (`[0.123, 0.5, 0.0]` partout). Le « dicts neufs » de la
docstring est donc faux pour les valeurs imbriquées ; risque de tests
dépendants de l'ordre. Correctif : copie profonde du paramètre modèle.

## Non vérifié (explicitement)

- **Registre réel EffectCraft** (308 effets / 3 283 paramètres) : non
  lu, conformément au périmètre prototype ; le compte P1/P2/P3 réel,
  l'adaptateur depuis `catalog.rs`/`effects.md` et le test de fraîcheur
  restent à faire — c'est là que les défauts n°1, 2 et 4 se
  manifesteront ou non à l'échelle.
- Aucun branchement MCP (`effect_catalog`, `effect.add` étendu, alias
  des 10 sémantiques), aucun pont moteur, aucun rendu : non faits, le
  document le dit ; aucun statut matrice ne peut changer sur cette base.
- Suite complète YourCut non relancée : le paquet n'est référencé nulle
  part hors de lui-même (grep ci-dessus), le risque de non-régression
  est nul par construction, mais ce n'est pas une preuve d'exécution.
- Décisions integration-d §5 (milli par défaut, P2 différé en bloc,
  comp hôte) : toujours ouvertes, hors QA.

## Recommandation

Corriger les défauts 1-3 (+ test de non-régression chacun, dont
`category="Simulation"` sur fixtures), trancher 4-5 avant de brancher
le générateur, corriger 6 au passage. Le reste — comptes 308,
pagination, classification, refus, pureté — est prouvé conforme au
document par les sorties ci-dessus.
