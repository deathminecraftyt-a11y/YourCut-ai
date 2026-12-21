# QA critique — `plan-corrections-effect-catalogue.md` (critic-loop)

- **Date** : 2026-12-21. **Zone exclusive de cette tâche** : ce fichier
  seul. Aucun plan modifié, aucun code touché, aucun commit.
- **Lecture croisée** : `plan-corrections-effect-catalogue.md`,
  `qa-effect-catalogue.md` (6 défauts), `integration-d.md` §1-§3 et §5,
  `effect-catalogue-prototype.md`, et le code
  `yourcut/catalogue/effect_catalogue/` (`catalogue.py` 720 l.,
  `fixtures_308.py` 131 l., `test_effect_catalogue.py` 350 l.,
  `__init__.py` 22 l.). Skill `critic-loop` appliqué : passe
  adversariale exactitude / cas limites / sécurité / performance /
  cohérence, puis « qu'est-ce qui ferait échouer ceci chez
  l'utilisateur ? ».
- **Preuves exécutées pour cette QA** (sondes jetables,
  `PYTHONDONTWRITEBYTECODE=1`, rien conservé) : suite relancée
  `Ran 23 tests … OK` ; grep : aucune référence à `effect_catalogue`
  hors du paquet dans `yourcut/**/*.py` ; sondes chiffrées citées
  ci-dessous (pire cas d'octets, exceptions restantes, tolérance de
  quantification, clés JSON en double).

## Verdict

**Conditionnel — le plan traite les 6 défauts dans la bonne direction,
mais il n'est pas implémentable tel quel.** Causes racines, invariant
« défauts re-validables », ordre des lots et honnêteté du non-vérifié
sont la bonne forme. Restent **5 bloquants à amender avant le lot A**,
dont deux sont des promesses du plan déjà fausses sous ses propres
règles : (1) la borne d'octets du défaut 5 — sous les plafonds proposés,
un détail légitime pèse **17,4 Mio**, pas « quelques centaines de
Kio » ; (2) la promesse « aucune exception » du défaut 3 — au moins
cinq entrées illisibles hors de la liste du plan lèvent encore, dont
`page=10**5000`. S'y ajoutent : (3) l'arithmétique de quantification
conservée telle quelle accepte des valeurs hors pas et refuse des
multiples légitimes à grande échelle ; (4) le contrat strict du
défaut 4 laisse passer les clés JSON en double — exactement le
fail-open qu'il prétend fermer — et ignore toujours les champs
sans objet ou mal typés ; (5) plusieurs décisions de contrat
(sémantique d'union catégorie, pas `integer`/`boolean`/`enum`,
plafonds structurels) sont posées « par défaut si silence » alors
qu'elles engagent l'API MCP future et le compte P1/P2 réel. Aucun
bloquant n'exige de refaire le plan : ce sont des amendements ciblés,
listés en §7.

## 1. Vérifié correct (passe exactitude)

- **Reproductions et causes racines** : les 6 défauts et les deux
  précisions nouvelles (`quantization=5e-324` → `OverflowError`,
  `options` partagées comme les `default`) sont conformes au code lu ;
  les références de lignes citées (`catalogue.py:224-226, 235-240,
  250-312, 386-394, 413, 494-499, 511-516, 525-533, 621-640`,
  `fixtures_308.py:67`) pointent sur le bon code.
- **Comptes** : résumé fixtures 308/280/644, P1/P2/P3 = 279/28/1,
  page de 50 = 10 008 octets, `Simulation` = 23 effets (22 slug
  `simulation` + le partiel slug `sim`) : exacts, re-sondés.
  Nuance que le plan dit juste : `quantization=0.5` n'est exposée au
  détail que pour `boolean` (l'`enum` retourne tôt sans la stocker,
  `catalogue.py:305-306`) — vérifié par sonde.
- **Fixtures compatibles avec le contrat strict** : `synthetic_registry()`
  et `small_registry()` portent déjà `id/name/category/gpu/status/
  params` partout, et les tests existants construisent leurs registres
  depuis ces fixtures : le lot D ne casse pas les 23 tests par ce biais.
- **Choix sains** : ne pas arrondir un défaut hors pas (refus, conforme
  integration-d), prédicat catégorie par effet plutôt qu'ensemble de
  slugs, double garde pas minimal + ratio non fini, distinction
  forme stricte / classifiabilité P2, lot C avant lot D pour que le
  test d'union garde la règle de cohérence, copie profonde au défaut 6,
  non-vérifié explicite (registre réel, branchement MCP, décisions §5).

## 2. Défaut 5 — la borne d'octets est fausse sous les plafonds du plan

C'est le bloquant principal : le plan plafonne chaque champ
séparément, puis prévoit de « mesurer le pire cas et verrouiller un
plafond arrondi au-dessus ». Mesuré ici, ce pire cas détruit
l'objectif annoncé :

| Sonde (toutes valeurs **aux plafonds proposés**) | Résultat |
|---|---|
| Détail : 512 paramètres `enum` × 256 options × 128 car. | **17 415 481 octets JSON** |
| `validate_params` : les mêmes 512 en `invalid_enum` (message = liste des options, `catalogue.py:543-545`) | **17 343 780 octets** d'erreurs |
| Page de 100 fiches, noms/catégories en emoji aux plafonds | 246 820 octets (`ensure_ascii=True`, paires de substitution) contre 93 220 en UTF-8 — la méthode de sérialisation change la borne d'un facteur 2,6 et le plan ne la fixe pas |
| `unknown_category` avec 4 096 effets de catégories distinctes | message de 35 783 caractères aujourd'hui (slugs seuls) ; le plan veut y ajouter les affichages (64 car. × 4 096) → ordre de 300 Kio pour une erreur |
| `summary()` avec 4 096 catégories | 44 199 octets déjà, sans plafond sur le nombre de catégories distinctes |

1. **Aucun budget cible.** Le plan ne dit jamais quelle borne est
   acceptable (page ≤ ? détail ≤ ? erreur ≤ ?). Sans cible, « mesurer
   puis verrouiller au-dessus » verrouillera 17 Mio et déclarera le
   défaut 5 corrigé. Il faut l'inverse : fixer le budget (par ex.
   page et détail sous un plafond d'octets nommé, cohérent avec
   integration-d §2.1 « réponse bornée en taille »), puis dériver les
   plafonds — ce qui exigera un budget **agrégé** (somme des options
   par effet, ou taille sérialisée du détail contrôlée au parse), pas
   seulement des plafonds par champ dont le produit explose.
2. **Surfaces de réponse oubliées.** `raw_type` n'est plafonné nulle
   part : un paramètre P2 de type `"t"*100000` produit un détail de
   100 464 octets (sondé) — et restera non borné après le lot E.
   Idem : messages qui recopient l'entrée (`unknown_param` recopie la
   clé : clé de 100 000 car. → message de 100 022 car. + `path` de
   100 000, sondé ; `invalid_effect_id`/`invalid_param_id` recopient
   l'id fautif), `page` recopié dans `page_out_of_range`, liste des
   catégories connues, `summary.categories`. Le plan ne borne que
   l'id d'appel et le **nombre** de clés de `validate_params` ; il faut
   une règle unique : aucun message/`path` ne recopie une entrée non
   plafonnée (tronquer ou ne nommer que le type/longueur).
3. **Entrée et erreurs non bornées.** `MAX_EFFECTS=4096` ne dit pas
   quand on contrôle : si le contrôle vient après la boucle, un
   registre de 10 millions d'effets (ou un JSON de 1 Gio — aucun
   plafond d'octets d'entrée n'est proposé) est d'abord entièrement
   parsé. Un effet à 100 000 champs inconnus produirait, à la lettre
   du plan (« un `Issue` par champ fautif »), 100 000 erreurs. Même
   question pour `limits`/`options`/`params` géants avant contrôle de
   longueur. Ordre de contrôle et plafond du nombre d'erreurs
   rapportées sont à écrire.
4. **Plafond structurel = catalogue entier perdu.** Recommandation du
   plan : structurel partout. Conséquence non discutée : **un** effet
   réel légitime au-dessus d'un plafond provisoire (nom > 128, plus de
   512 paramètres, option > 128) fait tomber les 308 effets
   (`catalogue None`), là où un P2 motivé sur le seul paramètre/effet
   garderait le catalogue listable — ce qui est l'esprit
   d'integration-d §2.2 (« il reste listé au catalogue avec un motif
   de refus honnête »). Le plan note l'alternative pour les options
   puis recommande l'inverse sans justifier le coût. À trancher
   explicitement, au minimum pour les plafonds de niveau paramètre.

## 3. Défaut 3 — « aucune exception » reste faux hors de la liste du plan

Le plan corrige trois points précis ; la promesse du module est
absolue, et la QA d'origine l'a déjà prise en défaut une fois. Sondes
sur le code actuel, **aucune n'est couverte par le plan** :

```
list_effects(page=10**5000)                 -> ValueError (limite 4300 chiffres,
                                               f-string page_out_of_range)
validate_params({10**5000: 1})              -> ValueError (repr de la clé)
parse_registry(id=10**5000 / pid=10**5000)  -> ValueError (repr dans le message)
classify_param({"type": 10**5000})          -> ValueError (str(raw_type))
parse_registry("["*10000 + "]"*10000)       -> RecursionError (json.loads,
                                               non rattrapée : seuls ValueError/
                                               UnicodeDecodeError le sont)
```

1. La famille commune — **recopier une entrée non bornée dans un
   message** — est la même que le §2.2 ci-dessus : corriger les trois
   points listés sans la règle générale laissera la prochaine QA
   trouver le quatrième. Le test « table aucune exception » du plan
   doit inclure ces cas et, mieux, un balayage : chaque champ de
   chaque entrée remplacé par `10**5000`, une chaîne géante, une liste
   géante, `None`.
2. **Périmètre du contrat à définir.** `classify_param` sur un dict
   dont les valeurs sont des objets Python arbitraires (un `__str__`
   qui lève, une liste auto-référente comparée dans les alias du
   défaut 4) ne peut pas tenir « ne lève jamais » au sens absolu. Le
   plan teste `b"x"` et `{"type": ["x"]}` sans dire si le contrat
   couvre les valeurs JSON-like seulement ou tout objet Python.
   L'écrire : valeurs issues de JSON + types Python équivalents,
   sinon la promesse est intestable.
3. Détails du plan à préciser : `_is_number` borné exige `import sys`
   (non mentionné) ; `classify_param` avec `id` non-chaîne mais `name`
   valide (et l'inverse) — le plan dit « `id`/`name` non chaîne →
   `""` » sans la précédence, alors que le code actuel fait
   `id or name` ; `str(raw_type)` pour un type liste géante stocke une
   chaîne géante dans `raw_type` (cf. §2.2).

## 4. Défaut 2 — l'arithmétique de quantification conservée est fausse aux bords

Le plan extrait `_is_quantized` de la logique actuelle
(`abs(ratio - round(ratio)) < 1e-6`, tolérance absolue sur le ratio)
sans la remettre en cause. Sondes :

```
défaut 0.3000000009, pas 0.001   -> accepté P1 (hors pas de 9e-10,
                                    normalized contient le flottant libre
                                    qu'integration-d §1/§3.4 veut empêcher)
défaut/explicite 999999999.999,
  pas 0.001, bornes 0..1e10      -> refusé not_quantized (multiple milli
                                    légitime, ratio ~1e12 : la représentation
                                    float ne tient plus la tolérance 1e-6)
défaut -0.0                      -> normalized {"a": -0.0} (JSON "-0.0",
                                    hash distinct de 0.0 à l'étape 4)
min=0.0004, pas 0.001, défaut
  0.001                          -> P1, mais la valeur min explicite est
                                    refusée not_quantized ; les bornes
                                    exposées au détail sont des flottants
                                    libres non quantifiés
```

1. Après le lot B, le premier cas reste P1 (le contrôle du défaut
   utilise la même tolérance) et le second devient P2
   `invalid_default` : un paramètre réel à grande échelle (fréquence,
   position en pixels sur grand canevas…) serait classé non
   exposable à tort, et le compte P1/P2 du générateur en serait
   faussé sans que rien ne le signale. Il faut décider
   l'arithmétique : `Decimal` depuis la représentation JSON, ou
   entiers mis à l'échelle (milli-entiers, cohérent avec le hash
   d'integration-d), ou tolérance relative documentée — et normaliser
   `-0.0` en `0.0`. Le plan doit aussi dire si `min`/`max` doivent
   être sur le pas (ou être ramenés au pas dans le détail).
2. **Matrice du pas : cas non tranchés.** `boolean`/`enum` avec
   `quantization: "abc"` tombe aujourd'hui en P2
   `invalid_quantization` (sondé) : le plan dit « ignoré et non
   stocké, y compris `0` » — ignoré même mal typé, énorme
   (`10**400`), `NaN` ? Ignorer sans valider contredit le contrat
   strict du défaut 4 ; valider puis ignorer réintroduit le P2 pour
   `0`. Même flou pour `integer` : `quantization: 1.0` (accepté et
   normalisé à `None` ? sondé : aujourd'hui stocké tel quel) et
   `quantization: true` (P2 aujourd'hui). Et aucun plafond haut sur
   le pas `number` : `quantization: 1e308` avec défaut `0` passerait,
   toutes les autres valeurs refusées — voulu ?
3. **Ordre d'application à écrire** : pour `color`/`point`, le pas
   milli par défaut n'est posé qu'après le contrôle du défaut dans le
   code actuel (`catalogue.py:315-316, 321-322`) ; si le contrôle du
   défaut du lot B ne porte que sur un pas présent, le défaut 2
   survit pour `color`/`point` sans pas explicite. Le plan sous-entend
   le pas effectif, il doit l'exiger noir sur blanc et le tester
   (défaut hors milli sans `quantization` déclarée → P2).

## 5. Défauts 1 et 4 — sémantique et contrat strict incomplets

### Défaut 1 (union catégorie)

- **Déviation par rapport à la QA d'origine, à valider comme telle.**
  La QA demandait « résoudre slug exact d'abord, sinon affichage →
  ensemble de slugs, ou refuser l'ambiguïté » : dans les trois cas,
  `category="simulation"` (slug exact) donne 22. Le plan choisit une
  quatrième sémantique, l'union, où le slug exact donne 23 et où
  aucun appel ne peut isoler les 22. L'argument (même catégorie
  humaine) est défendable, mais c'est un choix d'API MCP futur, pas
  un défaut « si silence » : si le registre réel contient deux slugs
  dont l'affichage de l'un égale le slug de l'autre pour des
  catégories réellement distinctes, l'union les fusionne en silence.
  Décision à faire confirmer avant le lot C, avec l'alternative
  slug-exact chiffrée (22/23/1 selon la casse après `casefold` —
  noter que slug-exact après `casefold` rend `Simulation` et
  `simulation` indiscernables, ce que le plan souligne à juste titre).
- **Erreur d'arithmétique dans un test proposé** :
  `Simulation + writable_only=True` ne vaut pas « 23 moins les P2 »
  (= 21) mais **20** (sondé : 20 P1 `writable`, 2 P2, 1 P3
  `conditional` exclu par `writable_only`). « Calculé depuis les
  fixtures » sauverait l'implémentation, mais la formule écrite est
  fausse et c'est elle qu'un implémenteur recopiera.
- **Invariant mal testé** : « le filtre sur son affichage le contient »
  en boucle sur les affichages distincts ne tient que si le test
  pagine jusqu'au bout ; avec `page_size=50` par défaut, une
  catégorie de plus de 50 effets échoue à tort (les fixtures, ~22 par
  catégorie, masquent le piège). Écrire la pagination complète dans
  le test. De même l'invariant global de la vue d'ensemble parle
  d'effets `writable`/`conditional` validant `validate_params(id, {})`
  sans rappeler l'acquittement P3 (précisé plus loin, à aligner).
- Le message `unknown_category` enrichi (slugs + affichages) aggrave
  le §2 : à borner (nombre de catégories citées, ou renvoi à
  `summary`).

### Défaut 4 (parse strict)

- **Clés JSON en double : le fail-open survit au contrat strict.**
  Sondé : un artefact texte contenant deux fois `"params"` — d'abord
  `[{layer_ref}]`, ensuite `[]` — parse en `P1/writable` 0 paramètre,
  le P2 a disparu : exactement la faute de frappe que le défaut 4
  veut rendre impossible, mais par duplication de clé, invisible au
  niveau dict. Idem `"version"` en double (la seconde gagne). Pour un
  artefact **généré** parsé depuis du texte, il faut
  `object_pairs_hook` rejetant les clés en double, et le test qui va
  avec. C'est l'oubli le plus net du plan sur ce défaut.
- **Champs sans objet toujours ignorés.** Le contrat strict refuse les
  champs inconnus mais pas les champs connus sans objet ou mal typés :
  sondé, `min: "zzz"` et `unit: 123` sur un `enum`, `options` sur un
  `number`, `min/max` inversés sur un `color` sont silencieusement
  perdus et l'effet reste P1. Un générateur qui émet `min` sur le
  mauvais type de paramètre doit échouer aussi fermé qu'avec une
  faute de frappe. Matrice champs pertinents par type logique à
  ajouter (elle recoupe le §4.2 sur `quantization`).
- **`version` toujours optionnelle et libre** : la forme liste (sans
  version) reste acceptée et toute chaîne non vide passe, y compris
  une version future inconnue dont les champs nouveaux seraient
  refusés un par un sans diagnostic de version. Pour un artefact
  versionné (integration-d §2.1), exiger la version et dire quelles
  versions le catalogue sait lire — ou assumer et documenter
  l'absence de négociation. `version: " "` (espaces) n'est pas
  tranchée (« chaîne non vide »).
- **Accumulation des erreurs surestimée** : « toutes les erreurs
  listées d'un coup, comme aujourd'hui » est faux à l'intérieur d'un
  effet — le code actuel `continue` dès la première erreur d'effet
  (id, nom, catégorie, gpu, statut, limites, params), seule la boucle
  paramètres accumule. Le double signal promis pour la faute `param:`
  (`unknown_effect_field` + champ manquant) exige donc une
  restructuration de l'ordre de validation que le plan ne décrit pas ;
  idem pour `limits` en double sur un effet complet (erreur
  structurelle ou avertissement `limits_on_complete` ? ordre non dit)
  et pour les alias : `params`+`parameters` simultanés = erreur même
  à valeurs égales, alors que `id`+`name` égaux sont acceptés —
  incohérence à justifier ou aligner. Comparer des alias à valeurs
  égales sur des structures géantes/auto-référentes recoupe le §3.2.
- **Cohérence catégorie : comparaison exacte contre filtre
  `casefold`.** Même slug avec affichages `Blur`/`blur` →
  `inconsistent_category` (exact après `strip`), mais deux slugs
  d'affichages `Simulation`/`simulation` fusionnent dans le filtre
  union. Et rien sur la normalisation Unicode (NFC/NFD visuellement
  identiques, espaces internes multiples) ni sur les caractères de
  contrôle/surrogates isolés dans `name`/`category`/`options`/
  `limits`/`unit`/`version` : sondé, un nom `"\ud800"` parse, puis
  l'encodage UTF-8 de la réponse lève `UnicodeEncodeError` en aval —
  encore une exception, déplacée chez l'appelant. Le contrat strict
  doit définir l'alphabet des chaînes libres (au minimum : pas de
  surrogates isolés ni de caractères de contrôle).
- Les noms de champs inconnus eux-mêmes doivent être sanitisés avant
  d'entrer dans un `Issue` (clé entière énorme, clé tuple en API
  directe) : cf. §2.2/§3.

## 6. Lots, décisions, critères d'acceptation

1. **Décisions « si silence » trop lourdes pour le silence.** Union
   catégorie (§5), pas `integer` ≠ 1 → P2 (si le registre Craft émet
   des pas entiers > 1 en masse, le compte P1 s'effondre et le plan
   le découvrira après coup), pas `boolean`/`enum` ignoré, plafonds
   structurels (§2.4) : ce sont des choix de contrat dont le
   coordinateur/Nlox doit voir le prix avant le lot qui les fige,
   pas des défauts d'implémentation. Le tableau final du plan les
   liste bien ; il manque le point de validation explicite avant les
   lots B/C/E.
2. **Un commit par lot, mais pas de base committée.** Au moment de
   cette QA, `yourcut/catalogue/effect_catalogue/` et le plan
   lui-même sont non suivis par git (`??`) dans un arbre de travail
   par ailleurs très modifié : le premier « commit de lot » embarquera
   tout le prototype ou exigera un commit de base préalable que le
   plan ne prévoit pas. À séquencer (base d'abord, puis lots), sinon
   le rouge→vert par lot est invérifiable en historique.
3. **Critères d'acceptation incomplets** : aucun budget d'octets cible
   (§2.1), nombre de tests en « ordre de grandeur 25 à 35 » sans
   inventaire par défaut (un lot peut passer en oubliant un cas),
   suite complète YourCut seulement « si le coordinateur veut » alors
   que le lot E exporte de nouvelles constantes publiques — la
   relancer au lot F devrait être un critère, pas une option. Les
   commandes d'acceptation créent des `__pycache__` (ignorés par git,
   vérifié) : ajouter `PYTHONDONTWRITEBYTECODE=1` comme dans les
   reproductions, par cohérence.
4. **Performance non traitée** (angle critic-loop) : prédicat
   catégorie et `unknown_category` en O(effets) par appel avec tri des
   catégories à chaque message, `difflib` sur 4 096 ids à chaque
   `get_effect` inconnu (id plafonné à 128 : acceptable, mais à dire),
   comparaison d'alias sur structures géantes (§5). Rien de bloquant
   à 308 effets ; à énoncer comme limite assumée plutôt qu'à
   découvrir au branchement MCP.
5. Le plan ne dit pas qui mesure le registre réel ni quand les
   plafonds provisoires cessent de l'être : le point de mesure est
   renvoyé au générateur (integration-d §3 étape 1) sans critère
   « les plafonds sont validés contre les maxima réels » dans
   l'acceptation. Tant que ce n'est pas fait, aucun statut matrice ne
   doit bouger — le plan le dit, c'est exact, mais le verrou doit
   être dans les critères, pas seulement dans le non-vérifié.

## 7. Amendements demandés avant implémentation (ciblés)

1. **Défaut 5** : fixer un budget d'octets par type de réponse (page,
   détail, erreurs, `summary`), en dériver les plafonds avec un
   budget agrégé par effet (options/paramètres), plafonner `raw_type`,
   interdire la recopie d'entrées non bornées dans messages/`path`,
   borner entrée JSON, nombre d'erreurs et ordre des contrôles de
   longueur, fixer la sérialisation de mesure (`ensure_ascii`,
   séparateurs). Trancher structurel vs P2 pour les plafonds de
   niveau paramètre.
2. **Défaut 3** : règle générale anti-recopie + rattraper
   `RecursionError` du parse JSON (ou plafonner la profondeur/taille
   d'entrée, cf. point 1), définir le périmètre « entrée illisible »
   (JSON-like), ajouter les sondes du §3 à la table de tests et un
   balayage systématique des champs.
3. **Défaut 2** : choisir l'arithmétique de quantification
   (Decimal/entiers à l'échelle/tolérance relative), normaliser
   `-0.0`, trancher bornes sur le pas, pas mal typé sur
   `boolean`/`enum`, `1.0`/`true` sur `integer`, plafond haut du pas,
   et exiger le contrôle du défaut au pas **effectif** (milli par
   défaut inclus) avec test dédié `color`/`point` sans pas déclaré.
4. **Défaut 4** : rejeter les clés JSON en double
   (`object_pairs_hook`), matrice des champs pertinents par type,
   version requise et versions lisibles (ou leniency écrite),
   alphabet des chaînes libres (surrogates/contrôles), ordre
   d'accumulation des erreurs décrit et testé (double signal
   `param:`), cohérence catégorie alignée sur le `casefold` du filtre
   ou écart justifié.
5. **Défaut 1** : faire valider la sémantique d'union contre
   l'alternative slug-exact, corriger le test `writable_only`
   (20, pas 21), paginer l'invariant d'atteignabilité, borner le
   message `unknown_category`.
6. **Processus** : point de validation des décisions de contrat avant
   les lots B/C/E, commit de base du prototype avant les lots,
   inventaire de tests par défaut, suite complète au lot F en critère,
   critère « plafonds validés contre le registre réel » avant tout
   branchement générateur.

## 8. Non vérifié par cette QA (explicitement)

- **Registre réel EffectCraft** non lu, comme dans la QA d'origine et
  le plan : maxima réels (paramètres par effet, longueurs, pas
  entiers, catégories) inconnus ; les sondes de pire cas utilisent
  les plafonds proposés par le plan, pas des données Craft.
- Aucun code modifié, aucun test ajouté, aucun commit ; les sondes
  sont jetables et leurs sorties sont citées telles quelles. La suite
  du paquet a été relancée (23/23 OK), pas la suite complète YourCut.
- Les décisions integration-d §5 (milli par défaut, P2 différé en
  bloc, comp hôte) et les décisions de contrat du §6.1 restent à
  trancher par le coordinateur/Nlox : cette QA montre leur prix, elle
  ne les tranche pas.
- Sécurité au-delà du périmètre prototype (appelant MCP, scopes,
  approbation) : hors sujet tant qu'aucun outil n'est enregistré,
  ce que le grep ci-dessus confirme à cette date.
