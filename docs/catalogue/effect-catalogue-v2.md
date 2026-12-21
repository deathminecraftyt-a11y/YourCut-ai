# Catalogue d'effets v2 — prototype corrigé (logique pure, fail-closed)

- **Statut** : prototype corrigé, 2026-12-21, selon
  `qa-plan-corrections-qa-effect.md`, `qa-plan-corrections-effect.md`
  et `plan-corrections-qa-effect.md`. Skill `root-cause-debugger` :
  reproduction sur v1 d'abord, correction à la racine, preuve par tests.
- **Zone exclusive** : `yourcut/catalogue/effect_catalogue_v2/`
  (`catalogue.py`, `fixtures.py`, `test_effect_catalogue_v2.py`,
  `__init__.py`) + ce document. Aucun autre fichier modifié, aucun
  commit/push/déploiement, **aucun registre réel lu ni inventé**,
  aucun outil MCP enregistré. Le registre est injecté par l'appelant.

## Reproductions v1 (sondes jetables, avant correction)

| Défaut | Reproduction mesurée sur v1 |
|---|---|
| Catégorie | `simulation`, `Simulation` et `sim` donnaient tous **1** effet (premier slug rencontré), au lieu d'isoler 22/23/1 |
| Doublons JSON | `"params"` en double (`[{layer_ref}]` puis `[]`) → **P1/writable, 0 paramètre**, le P2 disparaissait |
| Arithmétique | défaut/explicite `0.3000000009` pas `0.001` accepté ; multiple milli `999999999.999` refusé `not_quantized` |
| Exceptions | `page=10**5000`, clé `10**5000`, `type=10**5000` → `ValueError` ; JSON imbriqué 10 000 → `RecursionError` |
| Alphabet | nom `"\ud800"` parsé, puis `UnicodeEncodeError` à l'encodage UTF-8 chez l'appelant |
| NFC | catégorie `Café` NFC, requête NFD → `unknown_category` |
| Direct non borné | `classify_param` direct stockait id/option/unit de 100 000 caractères tels quels |
| Fixtures partagées | muter les `options` d'un `synthetic_registry()` contaminait les appels suivants (`HACK` retrouvé) |

## Corrections par cause racine

| # | Cause racine | Correction v2 |
|---|---|---|
| 1 | Plafonds par champ sans budget : produit 512×256×128 = 17,4 Mio | **Budgets d'octets nommés d'abord**, plafonds dérivés (ci-dessous), budget agrégé détail estimé au parse |
| 2 | Reclasser P2 ne borne pas `detail_dict()` servi en entier | **Détail dégradé** : effet P2 `read_only`, paramètres de fin omis et comptés (`params_total/params_omitted`), motifs `detail_budget_exceeded`/`too_many_params`/… ; idem nom/catégorie tronqués, limites tronquées |
| 3 | Filtre catégorie au premier slug / union ambiguë | **Slug exact sensible à la casse d'abord**, sinon affichage NFC+`casefold` : `simulation`→22, `Simulation`→23, `sim`→1, `SIMULATION`→23, `Sim`→inconnue |
| 4 | Tolérance absolue `1e-6` sur ratio flottant ; exactitude perdue au parse JSON | **`parse_float=Decimal`** (exact à la source), multiple exact `Fraction` après contrôle borné du nombre ; float direct = plus courte représentation décimale (écrit, `0.1+0.2` refusé `invalid_number` : 17 chiffres > plafond 15) ; `-0.0`→`0.0` partout ; bornes sur le pas ; matrice du pas complète |
| 5 | Parse au niveau dict : duplication de clé invisible | **`object_pairs_hook` + matérialisation bornée** (profondeur 12, 250 000 nœuds) : `duplicate_key` structurel à tous les niveaux, objets inconnus/P2 inclus, chemin borné sans recopier de clé inconnue |
| 6 | NFC seulement à la cohérence, pas à la requête/options | **NFC partout** : stockage, cohérence, requête catégorie, recherche, options+défaut (doublon NFC/NFD refusé), valeur d'enum validée rendue en NFC |
| 7 | Recopie d'entrées non bornées ; contrôles après les boucles | **Longueurs avant toute boucle** (texte/bytes 4 Mio, effets 1 024, params 64 traités, clés d'appel 128, arguments page/id/query plafonnés avant `difflib`/`casefold`/formatage) ; aucun message/`path` ne recopie d'entrée non bornée (message ≤ 256 car., `path` ≤ 96) ; `classify_param` direct plafonné comme au parse |
| 8 | Modèles de fixtures partagés mutables | **Copie profonde** à chaque appel (`copy.deepcopy` des gabarits), sorties fraîches (détail/page/résumé/normalized mutables sans effet sur le catalogue) |

Contrat strict associé : matrice de pertinence champs×type complète
(types P2/inconnus inclus : seuls `id/name/type/kind` y sont
pertinents, le reste est signalé sans perdre le motif principal) ;
champ d'effet inconnu = dégradation P2 (double signal structurel si un
requis manque, ex. `param:`) ; alias `id/name`, `type/kind`,
`quantization/step` égaux ou conflit, jamais de comparaison de
structures ; alphabet des chaînes libres sans surrogates, contrôles
C0/C1/DEL, bidi (U+202E…) ni zéro-largeur (tabulation/retour ligne
inclus : dégradation + assainissement) ; cohérence catégorie même slug
comparée NFC+`casefold` (affichages distincts = dégradés, même
affichage sur deux slugs = autorisé, cas `Simulation`) ;
`invalid_enum` ne recopie plus les options (nombre + renvoi au détail) ;
messages P2/P3 sans motifs/limites joints (bornés au détail/champ
`limits`).

## Budgets d'octets cohérents (arithmétique fermée)

Mesure : JSON compact `separators=(",", ":")`, garanti dans les deux
modes `ensure_ascii=False` (UTF-8) **et** `ensure_ascii=True`.
Acceptation positive exigée : le pire cas **légitime accepté** tient
sous budget, pas seulement les refus.

| Surface | Budget | Plafonds dérivés | Pire cas légitime mesuré (False/True) |
|---|---|---|---|
| Page | 64 Kio | `page_size` ≤ 50, nom ≤ 48 car., catégorie ≤ 24, id ≤ 64, slug ≤ 24 | page pleine 50 fiches nom 48 emoji + catégorie 24 emoji : **26 829 / 55 629** |
| Détail | 64 Kio | params ≤ 64, options ≤ 32×24 car., limites ≤ 4×96, estimation exacte par caractère + forfait clés, troncature dégradée au-delà | 7 params enum 32 options emoji : **22 444 / 63 100**, writable ; 20 params → dégradé, 7 conservés, 13 omis : 22 550 / 63 226 |
| Erreurs | 16 Kio | ≤ 20 `Issue` marqueur inclus, message ≤ 256, `path` ≤ 96 | 100 effets invalides : 20 erreurs affichées, `errors_total=100`, **1 978 / 2 062** |
| `summary` | 16 Kio | catégories échantillon 32 slugs + `categories_total/truncated`, codes de refus fixes | 1 024 catégories distinctes : **1 187 / 1 187** |
| `validate_params` | 32 Kio | clés ≤ 128, erreurs ≤ 20, params ≤ 64, option ≤ 24, limites ≤ 4×96 | 64 enums défaut 24 emoji + 4 limites 96 emoji acquittées : **10 190 / 25 550** |

Structurel (catalogue `None`) réservé à la racine, à la version et à
l'identité (ids invalides/en double, requis manquants/mal typés,
doublons JSON, registre trop gros). Plafonds de taille et paramètres
non classables = dégradation P2 listée avec motifs, jamais writable :
un effet réel au-dessus d'un plafond provisoire ne fait plus tomber
les 308.

## Décisions de prototype à valider (gates, prix écrit)

- **Version** : forme dict requise, `version == "1"` seulement
  (`" 1 "` strippée acceptée). Rupture assumée vs fixtures v1
  (`synthetic-308-v1`, `small-v1`, forme liste) ; fixtures v2 migrées
  en `"1"`. La version du registre réel est inconnue.
- **Plafonds provisoires** : effets 1 024, params/effet 64, options
  32×24, nom 48, catégorie 24, limites 4×96, page 50, texte 4 Mio.
  Au-delà : dégradation comptée, pas de perte du catalogue — mais le
  compte P1/P2 réel dépend de leur validation contre les maxima Craft.
- **Matrice du pas** : `number/color/point` pas effectif (milli par
  défaut) dans `[1e-9, étendue]`, bornes multiples du pas, `color`
  pas divisant 1 (`0.3` → P2), étendue < pas → P2 ;
  `integer` pas absent/`1`/`1.0` seulement ; `boolean/enum` pas
  présent validé en forme (≥ 0) puis ignoré non stocké (`"abc"`,
  `NaN`, `true`, énorme → P2). Nombres : magnitude ≤ 1e15, ≥ 1e-12
  si non nul, ≤ 15 chiffres significatifs.
- **Pertinence stricte** : `min/max/unit` sur `color`, `unit` sur
  `boolean/enum`, champs en trop sur types P2/inconnus → P2 signalé.
  Si le générateur réel émet ces champs en masse, le compte P2 le
  montrera sans casser le catalogue.
- **Erreurs bornées** : 20 affichées marqueur inclus + `errors_total`
  (le « toutes les erreurs » v1 ne tenait pas le budget) ; `summary`
  catégories tronquées signalées (la catégorie cherchée peut être
  hors échantillon, `categories_total` le dit).

## Preuves exécutées

```
python3 -m unittest yourcut.catalogue.effect_catalogue_v2.test_effect_catalogue_v2
# Ran 30 tests — OK
python3 -m unittest yourcut.catalogue.effect_catalogue.test_effect_catalogue
# Ran 23 tests — OK (v1 inchangé, non régressé)
```

Couverture des 30 tests v2 : résumé fixtures exact (308 effets, 280
GPU, 644 params, P1/P2/P3 = 279/28/1, refus 18+10), catégorie
22/23/1 et writable `Simulation` = 20, pagination 7 pages sans
recouvrement, pires cas budgets ci-dessus en acceptation positive et
en dégradation, sondes d'échelle arithmétique en défaut et explicite,
Decimal à la source (`1.0000000000000001` → P2, pas effondré en 1.0),
`-0.0`, matrice du pas, doublons JSON à 4 niveaux, version, matrice
de pertinence complète, alias, NFC (catégorie/options/défaut/requête),
alphabet et cohérence, dégradation vs structurel, balayage d'entrées
hostiles (`10**5000`, chaîne 100 000, liste 10 000, `None`, `NaN`,
clé tuple…) sur `classify_param`/`parse_registry`/`list_effects`/
`get_effect`/`validate_params` sans exception et réponses bornées,
isolation copie profonde des fixtures et des sorties, construction
directe de `Catalogue` refusée. Grep : aucun `open(`/`subprocess`/
réseau dans le paquet ; les f-strings ne portent que des constantes,
compteurs bornés et ids validés (≤ 64).

## Limites et non vérifié (explicitement)

- **Registre réel EffectCraft non lu** : maxima réels (params/effet,
  longueurs, pas, champs émis sur P2, version) inconnus. Les plafonds
  et la matrice sont des décisions de prototype à mesurer contre lui
  avant tout branchement générateur/MCP ; aucun statut matrice ne bouge.
- Périmètre « aucune exception » : valeurs JSON-like planes
  (`dict/list/tuple/str/int/float/Decimal/bool/None`). Objets Python
  arbitraires (sous-classes à `__len__` mensonger, `__str__` qui lève)
  hors contrat. CPU/mémoire : bornés par les comptages
  (effets × params × options) et le plafond texte, mais un graphe
  direct amplifié par références partagées reste proportionnel aux
  occurrences — limite assumée, non mesurée à 1 024 effets réels.
- Estimation détail conservative sur le forfait clés/en-tête : une
  dégradation peut survenir légèrement avant le budget réel mesuré.
- Suite complète YourCut non lancée (paquets v1+v2 seulement) ;
  aucun branchement MCP, aucun rendu, aucun appareil réel testé.
