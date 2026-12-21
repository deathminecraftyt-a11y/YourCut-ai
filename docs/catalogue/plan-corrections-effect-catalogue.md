# Plan de corrections — prototype catalogue d'effets (6 défauts QA)

- **Date** : 2026-12-21. **Zone exclusive de ce plan** : ce fichier seul.
  Aucun code modifié, aucun commit par cette tâche.
- **Sources lues** : `docs/catalogue/qa-effect-catalogue.md` (6 défauts),
  `docs/catalogue/effect-catalogue-prototype.md`, `integration-d.md`
  §1-§3 et §5, et le code complet
  `yourcut/catalogue/effect_catalogue/` (`catalogue.py` 720 l.,
  `fixtures_308.py` 131 l., `test_effect_catalogue.py` 350 l.,
  `__init__.py` 22 l.). Skill `root-cause-debugger` appliqué :
  reproduire d'abord, corriger à la racine, test de non-régression par
  défaut, suite complète verte.
- **Reproduction indépendante relancée pour ce plan** (sondes jetables,
  `PYTHONDONTWRITEBYTECODE=1`, aucun fichier conservé) : les 6 défauts
  se reproduisent exactement comme décrits par la QA ; suite actuelle
  relancée : `Ran 23 tests … OK`. Deux précisions trouvées au passage,
  rattachées aux défauts existants (pas de 7e défaut) :
  `quantization=5e-324` (subnormal) fait lever `OverflowError` dans
  `_quantized` à la validation (défaut 3), et les `options` d'enum des
  fixtures sont partagées comme les `default` de listes (défaut 6).
- **Périmètre de la future correction** : `catalogue.py` (défauts 1-5),
  `fixtures_308.py` (défaut 6), `test_effect_catalogue.py` (tous),
  `__init__.py` (export des nouvelles constantes de bornes, défaut 5),
  `effect-catalogue-prototype.md` (alignement documentaire final).
  Hors périmètre, inchangés : EffectCraft, générateur, branchement MCP,
  registre réel, statuts matrice. Aucun appelant du paquet n'existe hors
  de lui-même (grep QA) : c'est le moment de durcir le contrat, avant
  que le générateur ne s'y branche.

## Vue d'ensemble

| # | Gravité | Défaut | Cause racine (fichier:ligne) | Correction en une phrase |
|---|---|---|---|---|
| 1 | Majeur | Filtre catégorie `Simulation`/`simulation` → 1 effet au lieu de 23 | `catalogue.py:386-394,413` : slug et affichage mélangés, puis `match[0]` retenu comme slug unique | Prédicat par effet (slug **ou** affichage), plus de réduction à un slug |
| 2 | Majeur | Défauts non quantifiés acceptés ; pas entier ignoré ; `boolean`/`enum` + `quantization: 0` → P2 | `catalogue.py:250-312` ne vérifie jamais le défaut contre le pas ; `_validate_value:525-533` ignore le pas pour `integer` | Matrice d'applicabilité du pas par type + défaut vérifié multiple du pas, sinon P2 `invalid_default` |
| 3 | Majeur | Exceptions sur entrées illisibles (`classify_param(None)`, `10**400`, pas subnormal) | `catalogue.py:224-226` (`math.isfinite` sur int géant), `235-240` (`.get` supposé), `511-516` (`round(inf)`) | Gardes de type/plage dans `_is_number`, `classify_param`, `_quantized` ; refus codés, jamais d'exception |
| 4 | Moyen | Parse fail-open : champs absents/inconnus acceptés, un `param:` mal orthographié fait disparaître un P2 en silence | `catalogue.py:621-625,640` : valeurs par défaut silencieuses, aucune liste de champs autorisés | Contrat d'artefact généré strict : champs requis, champs inconnus refusés, cohérence catégorie intra-registre |
| 5 | Moyen | Réponse bornée en nombre (`page_size ≤ 100`), pas en octets | Aucun plafond de longueur/nombre hors `MAX_PAGE_SIZE`/`MAX_QUERY_LEN` (`catalogue.py:34-36`) | Plafonds au parse (constantes exportées) + borne d'octets mesurée et verrouillée par test |
| 6 | Mineur | Fixtures : listes `default`/`options` partagées entre effets et entre registres | `fixtures_308.py:67` : `dict(...)` copie superficielle | Copie profonde du paramètre modèle |

**Invariant global à établir et tester** (il résume les défauts 1-3) :
tout ce que le catalogue expose comme `writable`/`conditional` doit
passer sa propre validation — en particulier, pour chaque effet
inscriptible, `validate_params(id, {})` (défauts appliqués) puis
re-validation explicite du `normalized` obtenu doivent réussir toutes
les deux ; et tout effet listé doit être atteignable par le filtre de
sa propre catégorie d'affichage.

## Défaut 1 — Filtre catégorie cassé quand affichage et slug divergent

### Reproduction (relancée)

```
list_effects(category="Simulation") -> total 1   (attendu 23 : 22 synthétiques
list_effects(category="simulation") -> total 1    slug simulation + le partiel
list_effects(category="sim")        -> total 1    slug sim, affichage Simulation)
list_effects(category="Blur")       -> total 22   (slug = affichage : seul cas testé)
```

### Cause racine

`list_effects` construit `match` = slugs de **tous** les effets dont le
slug **ou** l'affichage égale la demande (`catalogue.py:386-389`), puis
retient `cat_slug = match[0]` (ligne 394) — le premier effet dans
l'ordre trié par id, ici `ec.sim.ccparticleworld` — et la sélection
(ligne 413) ne garde que ce slug. Les 22 `ec.simulation.synth_*`
deviennent inatteignables par le filtre, sans refus. Hypothèses
éliminées : les fixtures sont cohérentes (23 effets portent bien
l'affichage `Simulation`) ; la pagination et les autres filtres sont
prouvés sains par la QA. Le bug est la réduction d'un ensemble de
correspondances à un seul slug.

### Correction à la racine (décision par défaut : union)

- Supprimer `cat_slug` ; conserver `wanted = category.strip().casefold()`
  et sélectionner par prédicat **par effet** :
  `e.category_slug.casefold() == wanted or e.category.casefold() == wanted`.
  Le prédicat par effet (plutôt qu'un ensemble de slugs) couvre aussi le
  cas « même slug, deux affichages » sans inclure un effet dont ni le
  slug ni l'affichage ne correspondent.
- Catégorie connue = au moins un effet satisfait le prédicat, sinon
  `unknown_category` inchangé ; améliorer le message pour lister slugs
  **et** affichages connus (triés, dédupliqués), pas seulement les slugs
  de `Catalogue.categories`.
- Sémantique résultante, à documenter : `Simulation` et `simulation`
  donnent **23** (union affichage + slug), `sim` donne 1. On ne peut pas
  isoler le seul slug `simulation` (22) par ce filtre quand l'affichage
  d'un autre slug le recouvre ; si ce besoin apparaît côté MCP, ce sera
  un paramètre explicite `category_slug`, pas une ambiguïté de casse.
- Alternatives écartées : slug exact prioritaire (`simulation` → 22 mais
  `Simulation` → 22 aussi après `casefold`, le partiel disparaît du
  filtre de sa propre catégorie affichée) ; refus `ambiguous_category`
  (honnête mais rend la catégorie réelle `sim`/`simulation`
  ininterrogeable, alors que l'affichage commun dit justement qu'il
  s'agit de la même catégorie humaine).

### Tests de non-régression (`TestPaginationCompacte`)

- `test_category_simulation_union` : `Simulation` et `simulation` →
  total 23, contient `ec.sim.ccparticleworld` et les 22
  `ec.simulation.synth_*` (comparer l'ensemble d'ids, pas seulement le
  total) ; `sim` → 1 ; `Blur`/`blur` → 22 (inchangé).
- Combinaisons : `Simulation` + `tier="P3"` → 1 ; `Simulation` +
  `writable_only=True` → total = 23 moins les P2 de la catégorie
  (calculé depuis les fixtures, pas un nombre magique non vérifié).
- Registre manuel : deux slugs même affichage, un slug deux affichages
  (si le défaut 4 retient la cohérence intra-registre, ce second cas
  devient un refus de parse : le tester là-bas, pas ici).
- Invariant : pour chaque effet des fixtures, le filtre sur son
  affichage le contient (boucle sur les affichages distincts).

## Défaut 2 — Quantification contournée par les défauts, pas entier ignoré

### Reproduction (relancée)

```
number défaut 1.2345 (pas milli) : P1 ; validate {} -> {"a": 1.2345} OK,
                                   validate {"a": 1.2345} -> not_quantized
color  défaut [0.1234,0,0]       : P1, défaut appliqué ; explicite refusé
point  défaut [0.1234,0.5]       : P1, idem
number quantization=2, défaut 1.5: P1, défaut appliqué ; explicite refusé
integer quantization=2, défaut 3 : P1 ; validate {"a": 3} -> OK (pas ignoré)
boolean/enum quantization=0      : P2 invalid_quantization (pas sans objet)
boolean quantization=0.5         : P1 mais quantization exposée dans le détail
```

### Cause racine

`classify_param` (`catalogue.py:250-312`) valide le pas (positif,
fini) et le défaut (type, bornes) **séparément**, jamais l'un contre
l'autre ; `_quantized` (lignes 511-516) n'est appelé que par
`_validate_value`, et sa branche `integer` (lignes 525-533) ne
l'appelle pas. Le défaut appliqué par `validate_params` (lignes
494-499) n'est donc jamais re-vérifié : `normalized` peut contenir une
valeur que la validation explicite refuse — exactement le flottant
libre qu'integration-d §1/§3 étape 4 doit empêcher. Ne pas « corriger »
en arrondissant le défaut : integration-d impose le refus plutôt que
l'arrondi, et un défaut de registre hors pas est un défaut du
générateur à signaler, pas à masquer.

### Correction à la racine : matrice d'applicabilité du pas

Extraire un helper `_is_quantized(value, step)` (logique actuelle de
`_quantized`, durcie au défaut 3) utilisable par `classify_param` et
`_validate_value`, puis, par type logique :

| Type | Pas absent | Pas présent | Défaut |
|---|---|---|---|
| `number`, `color`, `point` | milli `0.001` (inchangé) | doit être fini, `> 0`, et `≥ 1e-9` (voir défaut 3) | chaque scalaire/composante multiple du pas, sinon **P2 `invalid_default`** (motif à étendre : « hors bornes, mauvais type ou hors pas ») |
| `integer` | aucun pas stocké | `1` accepté et normalisé à `None` ; toute autre valeur → **P2 `invalid_quantization`** | entier dans les bornes (inchangé) |
| `boolean`, `enum` | — | ignoré et **non stocké** (`quantization=None` dans le `ParamSpec`, absent du détail), y compris `0` | inchangé |

Justifications : un pas entier de 2 signifierait des incréments de 2
avec une origine (0 ? `min` ?) que ni integration-d ni le prototype ne
définissent ; le classer P2 est l'échec fermé honnête, et le compte P2
du générateur réel dira si le registre Craft émet de tels pas (alors
décision explicite, pas un contournement silencieux). Pour
`boolean`/`enum`, un champ `step` générique émis par le générateur pour
tous les paramètres ne doit pas transformer des paramètres simples en
P2 en masse ; l'ignorer et le retirer du détail est la normalisation
documentée. Alternative écartée : implémenter le pas entier complet
(défaut + explicite multiples, origine à définir) — à ne faire que si
le registre réel le prouve nécessaire.

### Tests de non-régression (`TestClassification`, `TestValidateParams`)

- Les 7 cas de la reproduction, avec codes exacts : 4 défauts hors pas
  → P2 `invalid_default` et effet `read_only` (`not_writable_p2` à la
  validation, même `params={}`) ; `integer` pas 2 → P2
  `invalid_quantization`, pas 1 → P1 sans `quantization` au détail ;
  `boolean`/`enum` pas 0 et 0.5 → P1, pas de clé `quantization`.
- Composantes : `color` alpha hors pas, `point` une coordonnée hors
  pas → P2 ; défaut exactement sur le pas (dont pas non milli, ex.
  `quantization=0.25`, défaut `1.5`) → P1.
- Partiel P3 dont un défaut est hors pas → le paramètre tombe P2 et
  domine : effet P2/`read_only` même avec `acknowledge_limits=True`
  (même règle que le P2-dans-partiel déjà sondé par la QA).
- **Invariant propriété** : pour chaque effet `writable` des fixtures
  308 et du petit registre, et l'effet `conditional` avec acquittement,
  `validate_params(id, {})` réussit et re-valider son `normalized` en
  explicite réussit à l'identique. C'est le test qui aurait attrapé le
  défaut ; il doit rester même si les cas unitaires évoluent.
- Comptes fixtures inchangés (les défauts synthétiques sont déjà sur
  le pas : 10.0, `[1.0,0.5,0.0]`, `[0.5,0.5]`) : résumé 308 identique.

## Défaut 3 — Exceptions sur entrées illisibles

### Reproduction (relancée)

```
classify_param(None / 42 / "x" / [])     -> AttributeError (.get)
classify_param({"id": 42, ...})          -> ParamSpec(id=42) (type violé, pas d'exception)
parse_registry(JSON, défaut = 10**400)   -> OverflowError (int too large to convert to float)
validate_params(radius=10**400)          -> OverflowError
classify_param(min=10**400 / quantization=10**400) -> OverflowError
quantization=5e-324, validate 0.5        -> OverflowError (round(inf))  [nouveau]
```

### Causes racines (trois points, un même contrat violé)

1. `_is_number` (`catalogue.py:224-226`) appelle `math.isfinite` sur un
   `int` géant : conversion float implicite qui déborde. Tous les
   appelants (bornes, défaut, pas, composantes, validation) héritent
   du plantage.
2. `classify_param` (lignes 235-240) suppose un dict et un id chaîne ;
   la réserve en docstring ne tient pas pour une API publique exportée
   par `__init__.py`. Le parse, lui, rejette déjà les paramètres non
   objets : seul l'appel direct est exposé.
3. `_quantized` (lignes 511-516) : `value / step` peut valoir `inf`
   (pas subnormal ou minuscule), et `round(inf)` lève.

### Correction à la racine

- `_is_number` : rejeter `bool` (inchangé) ; pour `int`, borner par
  comparaison exacte avant toute conversion
  (`abs(v) <= sys.float_info.max` — comparaison int/float exacte en
  Python, pas de débordement) ; pour `float`, `math.isfinite`. Un int
  hors plage float n'est « pas un nombre » au sens du catalogue :
  défaut → P2 `invalid_default`, bornes → `invalid_bounds`, pas →
  `invalid_quantization`, valeur explicite → `invalid_type`. Codes
  existants conservés, comportement documenté (alternative écartée :
  distinguer `out_of_bounds` pour l'int géant explicite — plus juste
  sémantiquement, mais elle exige un second prédicat dans chaque
  branche ; à trancher seulement si un appelant MCP le réclame).
- `classify_param` : si `raw` n'est pas un `dict`, retourner
  `_p2("", "", "unknown_param_type")` ; normaliser `pid` : `id`/`name`
  non chaîne → `""`. Aucun autre changement de contrat (le parse garde
  ses refus structurels `invalid_param`/`invalid_param_id`).
- Pas minimal : `quantization < 1e-9` → P2 `invalid_quantization`
  (le milli par défaut et les pas « plus fins si le registre l'exige »
  d'integration-d §2.2 restent largement couverts ; un pas nano ou
  subnormal n'a pas de sens pour un encodage sans flottant libre).
  Et par défense en profondeur, `_is_quantized` retourne `False` si le
  ratio n'est pas fini, au lieu de lever — les deux gardes, pas une.
- Audit des autres conversions du module pendant la correction :
  `float(lo)/float(hi)` (lignes 274-275, 285) et `float(default)`
  deviennent sûrs une fois `_is_number` borné ; vérifier par grep
  qu'aucun autre `float(`/`round(`/comparaison mixte ne subsiste sans
  garde, et le consigner dans le rapport de correction.

### Tests de non-régression (`TestClassification`, `TestParseRefusals`, `TestValidateParams`)

- `classify_param` sur `None, 42, "x", [], (), b"x", {"id": 42, ...},
  {"id": "a", "type": ["x"]}` : aucun ne lève, tous P2 avec motif,
  `id` toujours chaîne.
- `10**400` en défaut (objet et JSON texte), bornes, pas, composante
  couleur/point, et en valeur explicite `number`/`color`/`point` :
  refus codés ci-dessus, `normalized` vide, catalogue `None` quand
  c'est structurel, jamais d'exception.
- Pas `5e-324`, `1e-300`, `1e-10` → P2 `invalid_quantization` ;
  pas `1e-9` accepté et validation explicite sans exception.
- Table « aucune exception » : reprendre les entrées illisibles déjà
  couvertes (`NaN`, booléen pour entier, formes de registre) dans le
  même test pour verrouiller la promesse du docstring du module.

## Défaut 4 — Parse fail-open sur champs absents ou incohérents

### Reproduction (relancée, toutes acceptées `P1/writable` sans avertissement)

```
{"id": "ec.blur.x", "name": "X"}                          -> P1, 0 paramètre
"param": [{layer_ref}]  (faute de frappe)                 -> P1, le P2 a disparu
category "Totally Different" sur ec.blur.x                -> acceptée telle quelle
champ inconnu effet/paramètre, version=123 (non-chaîne)   -> ignorés/perdue
"params": [] + "parameters": [{layer_ref}]                -> parameters ignoré
limits ["a", "a"] sur un partiel                          -> doublon conservé
```

### Cause racine

`parse_registry` (`catalogue.py:621-625,640`) met des valeurs par
défaut silencieuses (`gpu=False`, `status="complete"`,
`category=slug`, `params=[]`) et n'a aucune liste de champs autorisés.
Pour un artefact **généré** (integration-d §2.1 : source unique,
fraîcheur testée), un générateur qui casse un champ doit échouer fermé
au parse, pas produire un catalogue amputé mais « writable ». Le
prototype n'a aucun appelant : durcir maintenant ne casse rien.

### Correction à la racine : contrat strict, alias conservés mais bornés

- **Champs requis par effet** : `id`, `name`, `category`, `gpu`,
  `status`, et exactement un de `params`/`parameters`. Absence →
  erreur structurelle (catalogue `None`), code `invalid_effect` avec
  `path` nommant le champ manquant. `limits` reste optionnel : son
  absence sur un partiel garde la sémantique actuelle P3 `read_only`
  (`partial_limits_missing`), sur un complet elle vaut `[]`.
- **Champs inconnus refusés** : effet ∉ {`id,name,category,gpu,status,
  limits,params,parameters`}, paramètre ∉ {`id,name,type,kind,min,max,
  default,options,quantization,step,unit`}, racine ∉ {`effects,
  version`} → nouveaux codes stables `unknown_effect_field`,
  `unknown_param_field`, `unknown_registry_field`, un `Issue` par
  champ fautif (toutes les erreurs listées d'un coup, comme
  aujourd'hui). Une faute de frappe produit alors deux signaux :
  champ inconnu + champ requis manquant.
- **Alias bornés** : `params` et `parameters` simultanés → erreur
  (aujourd'hui le second est ignoré en silence, reproduction ci-dessus) ;
  de même `id`+`name` ou `type`+`kind` ou `quantization`+`step`
  simultanés avec valeurs différentes → erreur ; valeurs égales
  acceptées. (Supprimer les alias au profit du seul format canonique
  du futur générateur est l'alternative propre, mais c'est un
  changement de contrat à décider avec le générateur, pas en passant.)
- **`version`** : si présente, chaîne non vide exigée, sinon
  `invalid_registry` (aujourd'hui silencieusement perdue).
- **`limits`** : doublons (après `strip`) → erreur structurelle ;
  `limits` sur effet complet : conserver l'avertissement actuel
  `limits_on_complete` + ignorance (documenté, non amputant, déjà
  testé) plutôt que de le durcir sans besoin.
- **Cohérence catégorie** — le point à trancher explicitement, car un
  affichage ne se déduit pas du slug (`sim` → `Simulation`, et le
  registre réel peut avoir des affichages multi-mots) :
  - *Recommandé* : le slug extrait de l'id fait foi ; le parse exige la
    **cohérence intra-registre** — un même slug porte partout le même
    affichage (après `strip`, comparaison exacte) — sinon erreur
    `inconsistent_category`. Un affichage partagé par plusieurs slugs
    reste légal (cas `sim`/`simulation`, traité par l'union du
    défaut 1). La correspondance slug → affichage attendue relève du
    générateur et de son test de fraîcheur contre EffectCraft, pas du
    catalogue pur ; un effet unique `ec.blur.x` / `"Totally Different"`
    resterait donc accepté, mais **documenté comme leniency assumée**,
    pas découvert par la prochaine QA.
  - *Alternative stricte* : table de correspondance slug → affichage
    dans le catalogue (`sim` → `Simulation`, sinon `slug.title()`),
    tout écart refusé. Échec plus fermé, mais le catalogue pur
    embarque la taxonomie Craft et chaque nouvelle catégorie réelle
    exige une modification de code. À ne retenir que si le coordinateur
    veut ce verrou dès le prototype.
- **Distinction à préserver** : strict sur la *forme* (champs,
  présence), P2 motivé sur la *classifiabilité* (bornes/défaut/options
  absents restent des P2 listés, pas des échecs de parse) — c'est le
  design actuel et il est sain.

### Tests de non-régression (`TestParseRefusals`, nouveau `TestParseStrict` si besoin)

- Chaque champ requis retiré un par un des fixtures petites → parse
  refusé, catalogue `None`, code et `path` attendus ; la faute
  `param:` donne `unknown_effect_field` + champ `params` manquant.
- Champ inconnu effet, paramètre et racine ; `version=123` ;
  `params`+`parameters` ; alias contradictoires ; `limits` en double.
- Deux effets `ec.blur.*` d'affichages différents →
  `inconsistent_category` ; `sim`+`simulation` même affichage → OK
  (et filtre défaut 1 à 23 sur les fixtures 308).
- Non-régression : fixtures 308 et petites inchangées au parse (elles
  portent déjà tous les champs requis ; `limits` absent là où il est
  optionnel), résumé et comptes identiques, `limits_on_complete`
  toujours un avertissement.

## Défaut 5 — Réponse bornée en nombre, pas en octets

### Reproduction (QA, confirmée en ordre de grandeur)

```
50 effets au nom de 100 000 caractères -> page JSON de 5 008 578 octets
détail d'un effet à 5 000 paramètres   -> 449 128 octets
```

Seuls `page_size ≤ 100` et `query ≤ 128` bornent quoi que ce soit
(`catalogue.py:34-36`) ; nom, catégorie, limites, options et nombre de
paramètres sont libres. La borne annoncée (« pagination compacte
bornée », integration-d §2.1 « réponse bornée en taille ») n'est
prouvée que sur fixtures courtes (page de 50 = 10 008 octets).

### Correction à la racine : plafonds au parse + borne d'octets verrouillée

Constantes nommées dans `catalogue.py`, exportées par `__init__.py`
(même statut que `MAX_PAGE_SIZE`), valeurs **généreuses et
provisoires** — le générateur réel devra mesurer les maxima du
registre Craft (3 283 paramètres, noms/options réels) et ajuster avant
branchement ; un plafond qui rejette un effet réel légitime doit se
voir au test de fraîcheur, pas en production :

| Constante proposée | Valeur | Protège |
|---|---|---|
| `MAX_EFFECT_ID_LEN` | 128 | fiche compacte, suggestion `difflib` |
| `MAX_EFFECT_NAME_LEN` | 128 | fiche compacte |
| `MAX_CATEGORY_LEN` | 64 | fiche compacte, message `unknown_category` |
| `MAX_LIMITS` / `MAX_LIMIT_LEN` | 20 / 256 | détail P3, refus `p3_limits_not_acknowledged` |
| `MAX_PARAMS_PER_EFFECT` | 512 | détail, `validate_params` |
| `MAX_PARAM_ID_LEN` / `MAX_UNIT_LEN` | 64 / 32 | détail |
| `MAX_ENUM_OPTIONS` / `MAX_OPTION_LEN` | 256 / 128 | détail, refus `invalid_enum` |
| `MAX_EFFECTS` | 4 096 | `summary` (catégories), mémoire du catalogue |
| `MAX_REGISTRY_VERSION_LEN` | 64 | `summary` |

- Enforcement au parse, en erreurs structurelles (catalogue `None`) :
  nouveaux codes `field_too_long` (avec `path` du champ) et
  `too_many_params` / `registry_too_large`, plutôt que des P2 — un nom
  de 100 000 caractères n'est pas un paramètre non classable, c'est un
  artefact cassé. Exception : options d'enum trop nombreuses/longues
  peuvent rester P2 `invalid_enum_options` (classifiabilité du
  paramètre) ; choisir une seule règle et la documenter — recommandé :
  structurel partout, pour un seul endroit de contrôle des longueurs.
- Entrées d'appel bornées aussi : `get_effect`/`validate_params` avec
  un id de plus de `MAX_EFFECT_ID_LEN` → `unknown_effect` **sans**
  suggestion (pas de `difflib` sur une chaîne géante) ;
  `validate_params` avec plus de `MAX_PARAMS_PER_EFFECT` clés → un
  seul `invalid_params`, pas une erreur par clé inconnue (la liste
  d'erreurs est elle-même une réponse à borner).
- Borne d'octets explicite : construire le pire cas aux plafonds
  (page de 100 fiches aux longueurs max, détail à 512 paramètres aux
  longueurs max), **mesurer** le JSON sérialisé, puis verrouiller dans
  les tests un plafond arrondi au-dessus de la mesure (ordre de
  grandeur attendu : quelques centaines de Kio, à confirmer par la
  mesure, pas à annoncer avant). Pas de refus dynamique selon le
  contenu d'une page : la borne vient des plafonds, la pagination ne
  doit jamais échouer pour une raison de taille.
- Longueurs en caractères (`len(str)`), pas en octets : le test de
  pire cas doit inclure des caractères multi-octets/échappés JSON pour
  que la borne mesurée soit honnête.

### Tests de non-régression (`TestParseRefusals`, `TestPaginationCompacte`)

- Chaque plafond : valeur exactement au plafond acceptée, plafond+1
  refusée avec le code attendu (table paramétrée, un cas par champ).
- Les deux sondes QA : nom de 100 000 caractères et effet à
  5 000 paramètres → parse refusé, plus aucune page de 5 Mio.
- Pire cas aux plafonds : page de 100 et détail maximal mesurés en
  octets JSON, assertés sous le plafond verrouillé ; page de 50 des
  fixtures toujours à 10 008 octets et `< 20_000` (test actuel).
- Id géant à `get_effect`, dict de paramètres géant à
  `validate_params` : refus unique, réponse courte.

## Défaut 6 — Fixtures : listes partagées entre effets et registres

### Reproduction (relancée)

```
61 effets tint   : 1 seul objet liste default partagé
61 effets center : 1 seul objet liste default partagé
61 effets mode synthétiques : 1 seul objet liste options partagé
muter tint.default[0]=0.123 et mode.options += ["turbo"] dans un registre
  -> le registre synthetic_registry() suivant contient [0.123, 0.5, 0.0]
     et ["fast", "quality", "turbo"]  (contamination du modèle module)
```

### Cause racine

`fixtures_308.py:67` copie le second paramètre par `dict(...)`
(superficiel) depuis le modèle module `_SECOND_PARAMS` : les valeurs
imbriquées (`default` de `tint`/`center`, `options` de `mode`) restent
les mêmes objets pour tous les effets et tous les appels. Le « dicts
neufs » de la docstring est faux pour les valeurs imbriquées ; risque
de tests dépendants de l'ordre dès qu'un test mute un registre.

### Correction à la racine

`copy.deepcopy(_SECOND_PARAMS[...])` à la ligne 67 (import `copy` dans
`fixtures_308.py`), ou construction fraîche du paramètre à chaque effet
si l'on veut éviter l'import. `small_registry()` construit déjà des
littéraux neufs à chaque appel : rien à changer, mais le verrouiller
par le même test. Aucun changement de contenu : comptes 308/644 et
résumé identiques.

### Tests de non-régression (`TestParse308` ou nouveau `TestFixturesIsolation`)

- Muter `tint.default`, `center.default`, `mode.options` dans un
  premier registre → un second `synthetic_registry()` est intact et
  parse toujours au résumé exact ; même vérification pour
  `small_registry()`.
- Dans un même registre, les objets `default`/`options` des effets
  concernés sont distincts (`len({id(...)})` = nombre d'effets).

## Ordre d'implémentation, dépendances, commits

Un commit par lot, suite du paquet verte à chaque lot, tests écrits
**avant** la correction du lot et constatés rouges sur le code actuel
(sauf lots 4-5, où les tests encodent les décisions ci-dessus) :

1. **Lot A — défauts 6 + 3** (fondations indépendantes) : copie
   profonde des fixtures ; gardes `_is_number`/`classify_param`/
   `_is_quantized` + pas minimal. Aucun comportement nominal changé.
2. **Lot B — défaut 2** : matrice du pas et défaut vérifié, en
   réutilisant `_is_quantized` du lot A ; invariant propriété ajouté.
3. **Lot C — défaut 1** : prédicat catégorie par effet ; test
   `Simulation` = 23.
4. **Lot D — défaut 4** : contrat strict du parse. Après le lot C pour
   que le test d'union `sim`/`simulation` serve de garde à la règle de
   cohérence catégorie.
5. **Lot E — défaut 5** : plafonds et borne d'octets mesurée. Après le
   lot D : même surface de parse, mais commit séparé pour pouvoir
   bissecter un rejet inattendu du futur registre réel.
6. **Lot F — documentation** : aligner
   `effect-catalogue-prototype.md` (sémantique d'union catégorie,
   matrice du pas, contrat strict et leniency catégorie assumée,
   plafonds et borne d'octets mesurée, nombre de tests) ; ne plus y
   affirmer « filtres catégorie slug/affichage vérifiés » sans le cas
   `Simulation`, ni « réponse bornée » sans la borne en octets.

Fichiers touchés au total : `catalogue.py`, `fixtures_308.py`,
`test_effect_catalogue.py`, `__init__.py` (exports des constantes du
lot E), `effect-catalogue-prototype.md`. Rien d'autre ; en particulier
aucun branchement MCP, aucun générateur, aucun statut matrice — la QA
reste valable sur ce point.

## Critères d'acceptation globaux

```bash
python3 -m unittest yourcut.catalogue.effect_catalogue.test_effect_catalogue -v
# 23 tests actuels toujours verts + les nouveaux (ordre de grandeur :
# 25 à 35 cas ajoutés, tables paramétrées comprises), aucun test retiré
# sans justification dans le commit du lot.
python3 -m py_compile yourcut/catalogue/effect_catalogue/*.py
```

- Résumé fixtures inchangé : 308 effets, 280 GPU, 644 paramètres,
  P1/P2/P3 = 279/28/1, refus `layer_reference`×18 +
  `unknown_param_type`×10 ; page de 50 = 10 008 octets.
- `category="Simulation"` → 23 ids exacts ; invariant « défauts
  re-validables » vert sur tout le catalogue fixtures ; aucune des
  entrées illisibles des défauts 2-3 ne lève ; faute `param:` refusée
  au parse ; sondes de taille QA refusées au parse ; mutation d'un
  registre fixtures sans effet sur le suivant.
- Grep de pureté inchangé (aucune E/S, aucun chemin Craft, aucun outil
  MCP enregistré) ; registre injecté toujours non muté par le parse.
- Rapport de correction : pour chaque défaut, cause racine, diff,
  test rouge→vert ; lister explicitement ce qui reste non vérifié.

## Décisions à trancher (défaut recommandé si silence)

| Décision | Recommandé (appliqué par ce plan) | Alternative |
|---|---|---|
| Sémantique filtre catégorie (déf. 1) | Union slug ou affichage, `Simulation` = 23 | Slug prioritaire, ou refus d'ambiguïté |
| Pas `integer` ≠ 1 (déf. 2) | P2 `invalid_quantization` | Implémenter les incréments (origine à définir) |
| Pas sur `boolean`/`enum` (déf. 2) | Ignoré et retiré du détail | P2 si présent |
| Int géant explicite (déf. 3) | `invalid_type` (codes stables) | `out_of_bounds` dédié |
| Cohérence catégorie (déf. 4) | Cohérence intra-registre + leniency documentée, correspondance au générateur | Table slug→affichage dans le catalogue |
| Alias de champs (déf. 4) | Conservés, bornés, contradictions refusées | Format canonique seul dès maintenant |
| Valeurs des plafonds (déf. 5) | Table ci-dessus, provisoire jusqu'à mesure du registre réel | À fixer après lecture du registre Craft |

## Non vérifié / hors plan (explicitement)

- **Registre réel EffectCraft** (308 effets / 3 283 paramètres) : non
  lu, comme dans la QA. C'est lui qui dira si les plafonds du défaut 5,
  le pas entier du défaut 2 et la correspondance catégorie du défaut 4
  tiennent à l'échelle ; le plan prévoit le point de mesure au
  générateur (integration-d §3 étape 1), il ne le remplace pas.
- Aucun branchement MCP (`effect_catalog`, `effect.add` étendu, alias
  des 10 sémantiques), aucun pont moteur, aucun rendu : inchangés,
  aucun statut matrice ne peut bouger sur cette base.
- Suite complète YourCut non relancée pour ce plan : le paquet n'est
  référencé nulle part hors de lui-même ; à relancer au lot F si le
  coordinateur veut la preuve d'exécution plutôt que l'argument de
  construction.
- Décisions integration-d §5 (milli par défaut — retenu ici, P2 différé
  en bloc, comp hôte) : toujours ouvertes, hors plan.
