# Garde assets libres musique/B-roll — prototype pur fail-closed (simulation)

Date : 2026-12-21. Zone exclusive :
`yourcut/catalogue/assets_libres_gate_sim/` (code + tests) + ce document.
Aucun commit/push, aucun téléchargement d'asset, aucun asset réel branché,
aucun outil MCP exposé (MCP = dernière étape, règle Nlox).
Contexte : assets libres vérifiés seulement, monétisation des vidéos
produites autorisée par YourCut, catalogue 1320, logique pure.

## Verdict

**La garde refuse tout par défaut et n'autorise un asset musique/B-roll
que si licence, source, date de vérification, attribution, restrictions
et hash sont connus, cohérents et épinglés, asset par asset.**
Le registre par défaut est **vide** : aucun asset réel n'est déclaré
vérifié dans ce prototype. Les seules entrées « vérifiées » sont des
fixtures de test `sim-*` (sources réservées `example.invalid`), acceptées
uniquement avec `simulation=True` explicite ; hors simulation, une source
réservée est refusée.

## Modèle

Par asset (`AssetEntry`, tout inconnu par défaut) : `asset_id`,
`kind` fermé (`music|broll`), `title`, `creator` (placeholders type
« inconnu » refusés), `licence_id`, `licence_version` épinglée (jamais
`latest`/`*`/`>=`), `licence_verified` (exactement `True`, pas `1`/`"yes"`),
`source_url` https sans identifiants ni fragment ni espace,
`verified_on` (date, pas future, pas `datetime`),
`commercial_use` (`allowed|forbidden|unknown`),
`attribution_required` (`None` = inconnu = refus) + `attribution_text`
(monoligne, ≤ 500 caractères : pas de crédit forgé par saut de ligne),
`restrictions` (`None` = inconnu = refus ; déclarées ⇒ accusé exact dans
l'intention), `sha256` épinglé (64 hex minuscules, pas que des zéros).

Intention (`Intent`) : défauts = cas le plus exigeant, **monétisée et
modifiée** (coupe/boucle/fondu = dérivé présumé). Une intention mal formée
(non-booléenne, accusé en chaîne, etc.) refuse et retombe sur ces défauts.

Profils génériques Creative Commons (`CC0-1.0`, `CC-BY-4.0`,
`CC-BY-SA-4.0`, `CC-BY-NC-4.0`, `CC-BY-ND-4.0`, `CC-BY-NC-SA-4.0`,
`CC-BY-NC-ND-4.0`) : contrôle de **cohérence** des déclarations (usage
commercial, attribution, version vs identifiant, insensible à la casse).
Une licence hors profil n'est pas refusée pour ce seul motif, mais doit
tout déclarer/prouver ; les jetons NC/ND/SA restent détectés dans son
identifiant (`NC`, `NonCommercial`, `ND`, `NoDerivatives`, `SA`).
SA exige une restriction déclarée et accusée.

## Règles de refus (fail-closed, toutes les raisons collectées)

- **Licence inconnue** (`None`, `unknown`, `royalty-free`, `free`,
  `proprietary`, `all-rights-reserved`…), non vérifiée, version flottante
  ou incohérente, source absente/non-https, date absente/future ⇒ refus.
- **NC ou ND sans décision explicite ⇒ refus**, même en usage non
  monétisé ou non modifié : politique prototype volontairement plus
  stricte que le droit, pour qu'un drapeau d'intention ne contourne pas
  la garde. La décision (`ExplicitDecision`) doit viser exactement le
  même asset, le même hash, la même licence, lever **exactement** les
  clauses présentes (`nc`/`nd`), porter le scope `yourcut_video_export`
  et une date non future. Une décision sans clause NC/ND à lever refuse
  aussi (`decision_inutile_sans_nc_nd`).
- La décision ne lève **jamais** une licence inconnue/non
  vérifiée/incohérente, un usage commercial inconnu, une attribution
  manquante, des restrictions non accusées ou un hash absent/différent.
  Une déclaration commerciale fausse sur une licence NC refuse même avec
  décision : la décision lève une clause, pas un mensonge.
- **Usage commercial** : intention monétisée ⇒ `allowed` exigé ;
  `unknown` refuse toujours ; `forbidden` n'est levé que par une décision
  NC valide.
- **Hash épinglé** : à l'export (`evaluate_export`), le hash présenté est
  obligatoire pour chaque asset et comparé à temps constant au hash
  épinglé ; absent, mal formé ou différent ⇒ refus de l'export entier.
  Doublons d'`asset_id`/de hash, hash ou décision pour un asset inconnu
  ⇒ refus du lot. Un export sans asset est permis avec zéro crédit.

## Crédit d'export : seulement si la licence l'exige

`credits` ne contient une ligne que pour les assets autorisés dont
`attribution_required is True`, au format
`{attribution_text} — {licence_id} — {source_url}`, triés par
`asset_id`, dédupliqués à ligne exacte. Un asset CC0 (ou tout asset sans
attribution exigée) ne produit **aucun** crédit, même si un texte
d'attribution traîne dans le registre. Aucun crédit YourCut n'est ajouté
(mention YourCut dans le logiciel seulement, rien dans les vidéos).
Tout refus ⇒ `credits == ()` : pas de crédit partiel pour un export refusé.

## Preuves exactes (2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.assets_libres_gate_sim.tests.test_gate -v
Ran 46 tests in 0.009s
OK
$ python3 -m py_compile …/gate.py …/__init__.py …/tests/test_gate.py
py_compile_OK
```

Démonstration exécutée (fixtures sim) :

```
registre_defaut: ()
export_mixte_allowed: True
credits: ('Sim Track A par Sim Creator — CC-BY-4.0 — https://example.invalid/licences/sim-music-a',)
nc_sans_decision: ('licence_nc_sans_decision', 'usage_commercial_interdit')
nc_avec_decision_allowed: True
inconnue: ('licence_inconnue',)
```

Export mixte = CC0 B-roll + CC-BY musique : un seul crédit, celui exigé
par CC-BY. Tests négatifs couverts (46 tests) : licence
inconnue/non vérifiée/version flottante, source http/identifiants/
réservée hors simulation, date future/`datetime`, NC/ND sans décision
(y compris non monétisé/non modifié), décision partielle ou à portée
inexacte, déclaration incohérente avec profil (y compris CC en
minuscules), commercial inconnu/interdit, attribution
inconnue/manquante/multiligne/trop longue, restrictions
inconnues/non accusées, SA non déclaré, hash
absent/mal formé/différent, doublons et inconnus à l'export, intention
mal formée et accusé en chaîne (passe critique), types mal formés sans
crash, générateur d'export non épuisé.

Passe critique (critic-loop) : contournements cherchés et corrigés avec
tests — intention `monetized=0`/`"non"`, accusé de restrictions en chaîne
(test de sous-chaîne), `cc-by-nc-4.0` en minuscules contournant le
profil, URL avec espace, export en générateur épuisé par la première
lecture, texte d'attribution sans borne.

## Non-vérifiés / limites assumées

- **Licences réelles non vérifiées** : aucun asset, aucune source et
  aucune licence réelle n'ont été lus ; les profils CC sont une sémantique
  générique de contrôle de cohérence, pas un avis juridique. Avant tout
  asset réel : lecture de la licence à la source, dans sa version et sa
  juridiction, et validation par un juriste si doute (NC/ND/SA, usage
  commercial, dérivés, droits voisins musique : composition **et**
  enregistrement peuvent avoir des licences distinctes — ce prototype ne
  modélise qu'une licence par asset).
- **Authenticité des décisions non prouvée** : pas de signature ; à
  brancher sur l'approbation signée avant tout usage réel.
- **Fraîcheur de vérification** : aucune durée de validité de
  `verified_on` n'est fixée (politique à décider) ; une licence peut
  changer après vérification, le hash épinglé ne couvre que le fichier.
- **Hash présenté** : le prototype compare des chaînes ; le calcul réel
  du SHA-256 du fichier asset à l'import/export reste à brancher.
- Intention déclarative : rien ne prouve que l'export réel est bien
  monétisé/modifié comme déclaré, ni que le crédit est effectivement
  affiché dans la vidéo/description finale.
- Aucune intégration catalogue 1320, UI, import ou MCP dans cette zone.
