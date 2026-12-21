# QA critique — `plan-corrections-qa-effect.md` (critic-loop)

- **Date** : 2026-12-21. **Zone exclusive de cette tâche** : ce fichier
  seul. Aucun plan modifié, aucun code touché, aucun commit.
- **Lecture croisée** : `plan-corrections-qa-effect.md` (5 bloquants,
  amendements §1-§5), `qa-plan-corrections-effect.md` (verdict
  conditionnel, amendements §7.1-§7.6),
  `plan-corrections-effect-catalogue.md` (6 défauts, lots A-F),
  `integration-d.md` §2.1-§2.2, et le code
  `yourcut/catalogue/effect_catalogue/` (`catalogue.py` 720 l.,
  fixtures, tests). Skill `critic-loop` : exactitude, cas limites,
  sécurité, performance, cohérence, puis « qu'est-ce qui ferait
  échouer ceci chez l'utilisateur, sur son appareil réel ? ».
- **Preuves exécutées pour cette QA** (sondes jetables,
  `PYTHONDONTWRITEBYTECODE=1`, rien conservé) : suite relancée
  `Ran 23 tests … OK` ; `Simulation` recompté ; arithmétique des
  budgets aux plafonds du plan d'origine ; `Fraction(str(...))` sur
  les sondes d'échelle et sur du JSON qui s'effondre en float ;
  `object_pairs_hook` ; versions des fixtures ; entrées directes
  hors parse (`classify_param`, clé tuple, id géant).

## Verdict

**Conditionnel — le plan répond aux 5 bloquants dans la bonne
direction, mais il ne doit pas être porté tel quel dans le plan
d'origine : ses budgets sont mutuellement incompatibles, son
arithmétique « exacte » ne l'est pas à la source, et plusieurs
mécanismes (détail P2, chemin des clés en double, version) échoueraient
à l'implémentation là où ils prétendent fermer.** Aucun bloquant de la
QA n'est oublié ; ce sont des défauts de second ordre, dans les
corrections elles-mêmes. **6 corrections au plan avant application**
(§2-§7), par son propriétaire, aucune ne rouvre les arbitrages Nlox.

## 1. Vérifié correct (passe exactitude)

- **Couverture** : les amendements §7.1-§7.6 de la QA sont tous repris
  (§7.5+§7.6 fusionnés en bloquant 5), dans le bon sens : budget avant
  plafonds, règle anti-recopie générale, pas effectif noir sur blanc,
  clés en double, gates avant les lots qui figent.
- **Chiffres** : `Simulation` = 23 dont **20** P1 `writable`, 2 P2,
  1 P3 `conditional` — recompté, le plan corrige juste. Suite 23/23 OK
  relancée ici. Pire cas 17,4 Mio confirmé en ordre de grandeur (le
  détail exact du plan, 17 446 410 octets, diffère des 17 415 481 de
  la QA sans que la construction soit décrite : non reproductible à
  l'octet, à décrire ou à arrondir).
- **`Fraction(str(value))`** règle bien les deux sondes d'échelle :
  `0.3000000009` refusé au pas `0.001`, `999999999.999` accepté —
  vérifié. Le refus du flottant calculé (`0.1 + 0.2`) est une
  conséquence assumée et écrite, c'est la bonne forme.
- **Sondes du plan conformes au code** : duplication `"params"` →
  P1/writable 0 paramètre, surrogate `"\ud800"`, `raw_type` de
  100 000 car. stocké, `integer` + `1.0` stocké tel quel, `enum` +
  `min: "zzz"` P1 silencieux, prototype toujours non suivi par git
  (`??` vérifié ici pour le paquet et les trois documents).

## 2. Bloquant — les budgets proposés se contredisent (§1)

Fixer le budget avant les plafonds est juste ; les valeurs proposées
ne tiennent pas ensemble, et deux surfaces restent sans mécanisme :

1. **Page ≤ 64 Kio incompatible avec les plafonds « conservés comme
   garde-fous ».** Mesuré ici, 100 fiches aux plafonds du plan
   d'origine (id 128, nom 128 emoji, catégorie 64 emoji, slug 60) =
   **108 915 octets** en `ensure_ascii=False`, 262 515 en
   `ensure_ascii=True` — au-dessus des 64 Kio dans les deux modes.
   Le budget agrégé du plan ne couvre que le détail par effet, pas la
   page ; et le plan d'origine interdit le refus dynamique de page.
   Il faut donc baisser les plafonds de fiche, réduire `MAX_PAGE_SIZE`,
   ou tronquer l'affichage en liste : un choix à écrire, pas un
   budget à « valider au gate » tel quel. Le pire cas doit aussi
   inclure les caractères échappés JSON (128 guillemets = 267 octets
   pour un seul nom), pas seulement les emoji.
2. **Bornes unitaires × nombre > budget erreurs.** Message/`path`
   ≤ 2 Kio et 100 `Issue` plafonnées donnent jusqu'à ~400 Kio, contre
   un budget erreurs de 64 Kio. Même famille : `unknown_category`
   citant 20 catégories slug + affichage aux plafonds = **6 418
   octets** mesurés, au-dessus du message unitaire de 2 Kio ; le
   message P3 qui joint les `limits` vaut 20 × 256 = 5 120 car.
   Soit le plafond d'`Issue` descend (~15), soit le budget erreurs
   monte, soit la troncature est en octets cumulés : l'arithmétique
   doit fermer sur le papier avant le lot E.
3. **P2 `read_only` ne borne pas le détail.** Recommandation §1.5 :
   l'effet au-dessus du budget devient P2 listé avec motif. Mais
   `get_effect` sert `detail_dict()` complet quel que soit le palier :
   reclasser l'effet sans dégrader/trancher ses `ParamSpec` laisse le
   détail à 17 Mio (mesuré ici : 16 700 007 octets pour 512 enums aux
   plafonds, inchangés par un simple changement de palier d'effet).
   Le plan ne dit ni ce que devient le détail (paramètres tronqués ?
   omis avec compteur ? specs dégradées en P2, ce qui perd
   options/défaut ?), ni la sémantique de palier d'un effet dont tous
   les paramètres sont P1 mais le nom trop long (tier P2 ? motifs ?
   compteurs `summary` ? code `validate_params` ?), ni le sort de
   `too_many_params` (quels paramètres survivent, `param_count`,
   `unknown_param` sur les écartés). C'est le mécanisme central du
   §1.5 et il est absent.
4. **Surfaces sans budget** : `normalized` d'un `validate_params`
   réussi (512 défauts enum de 128 car. = > 64 Kio à eux seuls ;
   mesuré 15 763 octets pour 512 points), `limits` recopiées dans
   `ParamsResult`, `suggestion` du détail. Et **aucune acceptation
   positive** : un parse qui refuse tout tient tous les budgets — la
   preuve de fermeture doit exiger le pire cas **légitime accepté**
   sous budget (page pleine de 100, détail au budget), pas seulement
   des sondes refusées ou tronquées.
5. **Entrée bornée seulement en texte.** Le plafond de 16 Mio ne
   couvre ni l'entrée dict/liste directe (10 millions d'effets déjà
   construits par l'appelant, boucle de parse entière), ni la mesure
   d'un `str` en octets sans l'encoder (un surrogate lève à
   l'encodage, avant `json.loads`). Dire ce qui est borné par forme
   d'entrée, et que le contrôle de longueur précède toute boucle —
   y compris `seen`/doublons et l'accumulation d'erreurs du §4.4.
   `summary.categories` tronquée + renvoi de `unknown_category` vers
   `summary` : la catégorie cherchée peut être hors de la liste
   tronquée, et le schéma de réponse change (compteur, marqueur)
   sans être écrit ni gaté (§6).

## 3. Bloquant — séquence circulaire et décisions neuves non gatées (§5)

- **Preuves avant leur lot** : la preuve du §2 (lot A) exige des
  « réponses sous les budgets du §1 », implémentés au lot E ; la
  matrice de pertinence du §4 (lot D) doit être « cohérente avec
  §1.5 », dont la décision est gatée avant le lot E — donc après D.
  L'ordre final (base, gates B/C/E, amendements §1-§4, lots) met en
  outre les gates **avant** les amendements qu'ils doivent valider.
  Réordonner : amendements écrits, gates B/C/D/E, puis lots, avec la
  preuve de chaque lot limitée à ce que les lots précédents ont posé.
- **Version `{"1"}` casse l'existant sans gate ni migration.** Les
  fixtures portent `synthetic-308-v1` et `small-v1`, un test existant
  parse la forme liste et assert `registry_version is None` : exiger
  `version == "1"` et refuser la liste casse fixtures, tests et
  résumé, alors que le plan d'origine (et la QA §1) comptaient sur
  leur compatibilité. Qui migre les fixtures, que devient le résumé
  asserté partout, `" 1 "` est-elle stockée strippée ? Décision de
  contrat neuve, absente des gates du §5.1 — comme l'alphabet, le
  refus structurel des doublons, le plafond d'`Issue`, le schéma
  `summary` tronqué et la sémantique d'effet P2 du §2.3 ci-dessus.
  Le plan gate les décisions de la QA et en introduit d'autres en
  silence : les lister toutes au même tableau.
- **« Décision ou défaut assumé daté »** (§5, preuve de fermeture)
  réintroduit le « si silence » que le §5.1 retire : dire qui tranche
  (coordinateur **ou** Nlox), à quelle date le défaut s'applique, et
  ce qui est gelé sans réponse.
- **Base committée** : « prototype et documents catalogue tels quels »
  dans un arbre très modifié par plusieurs agents — périmètre exact
  des fichiers, commit sélectif sans embarquer le travail d'autrui,
  propriétaire du commit : non écrits. Et le **défaut 6** (copie
  profonde des fixtures, lot A du plan d'origine) n'est mentionné
  nulle part dans ce plan : si l'amendement réécrit le lot A, il peut
  tomber en silence. Le porter explicitement, avec son test
  d'isolation dans l'acceptation.
- **Suite complète au lot F** (lot documentation) : si elle rougit à
  cause des exports du lot E, la correction mélange code et doc dans
  le commit F ; et sans baseline avant le lot A, un rouge préexistant
  de l'arbre partagé bloquera l'acceptation sans rapport avec les
  lots. Commande exacte et baseline à écrire. L'inventaire de tests
  exigé n'est pas fourni par ce plan (ni liste ni compte par
  bloquant) : l'implémenteur l'inventera encore.

## 4. Bloquant — arithmétique « exacte » inexacte à la source (§3)

- **`str(float)` n'est pas « la représentation décimale courte
  d'origine ».** Sondé : `json.loads("0.30000000090000001")` donne le
  float dont `str()` vaut `0.3000000009`, et
  `json.loads("1.0000000000000001")` donne `1.0` — l'exactitude
  décimale est perdue au parse JSON, avant `Fraction`. Le plan écarte
  `Decimal` pour son contexte de précision, mais la route exacte à
  la source est `parse_float=` (Decimal ou Fraction) dans
  `json.loads`, avec ses conséquences (types stockés, comparaisons,
  sérialisation du détail, entrée dict directe déjà en float binaire).
  Soit l'assumer et l'écrire, soit écrire honnêtement la sémantique
  retenue : « multiple exact de la plus courte représentation du
  float reçu » — ce qui reste défendable, mais n'est pas ce que le
  plan affirme.
- **Ordre de garde non écrit** : `Fraction(str(10**5000))` lève
  `ValueError` (limite 4 300 chiffres, sondé). Le plan suppose
  `_is_number` borné avant, sans l'exiger dans l'ordre d'évaluation
  de `_is_quantized` (valeur, pas, bornes) ni pour l'entrée directe
  `classify_param`. À écrire comme précondition testée.
- **Matrice du pas encore incomplète aux bords** : étendue
  `max - min` inférieure au pas minimal (sondé : `min 0, max 1e-12`,
  défaut `0` → P1 aujourd'hui avec pas milli par défaut ; sous le
  plan, aucun pas dans `[1e-9, 1e-12]` n'existe → P2 systématique,
  non discuté) ; `color` n'a pas de `min/max` déclarés, donc le
  plafond haut « étendue des bornes » y est indéfini (1 ? pas `0.3`
  sondé P1 aujourd'hui : bornes implicites 0 et 1, 1 hors pas →
  P2 sous §3.3, prix non chiffré au gate) ; `max - min` peut valoir
  `inf` en float (`-1e308..1e308`) et laisser passer `1e308` ;
  `-0.0` normalisé au défaut et dans `normalized`, mais pas dans
  `min/max` exposés au détail. Le gate B doit voir ces cas, pas
  seulement bornes-sur-pas en général.

## 5. Bloquant — contrat strict : mécanismes de second ordre (§4)

- **`object_pairs_hook` ne connaît pas le chemin.** Sondé : le hook
  reçoit les paires, pas la position — « chemin nommé borné » exige
  un décodeur à pile ou un second passage, non décrit. Et le hook
  rejette aussi les doublons dans les objets **inconnus ou P2**
  (défaut objet d'un `layer_ref`, champ inconnu imbriqué) en refus
  structurel du catalogue entier : voulu ? À trancher et tester,
  avec le type d'exception levée par le hook (ne pas la laisser
  rattraper comme `invalid_json` générique, ni perdre le code
  `duplicate_key`).
- **Matrice de pertinence : les types P2 et inconnus sont absents.**
  Sondé : `layer_ref` avec `min: "zzz"`, `default`, `options`,
  `quantization: "abc"`, `unit: 123` → P2 `layer_reference`, tout le
  reste ignoré. Si la matrice ne couvre que les types logiques P1,
  le fail-open survit exactement sur les paramètres différés, les
  plus probables du registre réel ; si elle les couvre en structurel,
  un registre réel qui émet `default` sur ses références fait tomber
  les 308 effets. Même question pour `unit` sur `boolean`/`enum`
  (stockée aujourd'hui) et `min/max` 0..1 sur `color` (émis
  plausiblement par un générateur). La matrice doit être écrite en
  entier, types P2/inconnus inclus, avec la règle structurel-vs-P2
  par ligne — pas renvoyée à l'implémenteur.
- **NFC seulement à moitié** : cohérence comparée après NFC, stockage
  NFC, mais le filtre `list_effects` ne normalise pas la requête —
  sondé : catégorie stockée `Café` (NFC), requête NFD →
  `unknown_category`. Idem options d'enum : `Café` NFC et NFD
  coexistent comme options distinctes (sondé P1), défaut dans l'autre
  forme refusé. Normaliser requête, options et défaut, ou écrire
  l'écart. Alphabet : C0/C1 bannis mais pas DEL (0x7F), ni les
  contrôles bidi (U+202E, sondé accepté aujourd'hui — spoofing
  d'affichage côté client MCP), ni zéro-largeur ; et tabulation/
  retour ligne dans des `limits` multi-lignes légitimes seraient
  refusés sans discussion.
- **Accumulation + plafond d'`Issue`** : le double signal `param:`
  peut être tronqué par le plafond de 100 si 100 erreurs le
  précèdent ; l'ordre entre effets, l'état `seen` (id ajouté avant
  validation aujourd'hui : doublon d'un effet invalide ?), le plafond
  des `warnings` et le schéma du marqueur de troncature (une `Issue`
  de plus, comptée dans les 100 ?) ne sont pas écrits. Alias :
  sondé, `classify_param({"id": ["x"], "name": ["x"], ...})` → P1
  avec `id` liste — la précédence « première chaîne non vide » du
  §2.4 doit aussi couvrir le cas où aucune n'est une chaîne, et
  l'égalité d'alias non scalaire doit être refusée avant comparaison,
  dans un ordre écrit.

## 6. « Aucune exception » : balayage insuffisant et assertion fausse (§2)

- **Surfaces hors balayage, sondées** : clé tuple contenant
  `10**5000` dans `validate_params` → `ValueError` (`str(key)` en
  `path`) ; `classify_param` direct stocke `id`, `unit` et option de
  100 000 car. tels quels (budgets du §1 contournés par l'API
  publique exportée, seul `raw_type` est tronqué) ; `get_effect` sur
  un id de 1 000 000 de car. prend 0,68 s de `difflib` avant tout
  message — l'anti-recopie ne borne pas le CPU, le plafond d'id
  d'appel du plan d'origine doit être repris explicitement ici ;
  catégorie géante `casefold`-ée entière. Le balayage doit inclure
  arguments d'appel (`page`, `page_size`, `tier`, drapeaux,
  `acknowledge_limits`, `apply_defaults`, clés **et** valeurs de
  `params` par type, `effect_id` non hachable/géant, entrée `bytes`)
  et les combinaisons (alias simultanés, doublons), pas seulement
  champ par champ.
- **« Tous refus codés » est faux** : remplacer `unit` ou
  `quantization` par `None` reste P1 légitime (sondé). Le balayage a
  besoin d'une table d'attentes par champ, sinon il forcera des refus
  ou sera affaibli en silence à l'implémentation.
- **Grep anti-recopie** : un grep ne distingue pas un f-string sur
  valeur bornée d'un f-string sur entrée libre ; la preuve doit être
  le balayage + revue des messages, le grep en appoint. Périmètre :
  `MemoryError` et CPU (JSON de 16 Mio, `Fraction` à dénominateurs de
  315 chiffres sondés, sérialisation agrégée de chaque effet au parse)
  restent hors contrat — à énoncer comme limites assumées au §5.5,
  qui ne liste que les coûts d'avant les amendements.

## 7. Catégorie : l'alternative du gate est mal posée (§5.1)

Le plan oppose union (23) à « slug-exact (22/23/1 selon la casse, mais
`casefold` rend `Simulation`/`simulation` indiscernables) ». Il existe
une troisième sémantique, celle demandée par la QA d'origine du
défaut 1 : **slug exact sensible à la casse d'abord** —
`simulation` → 22, `Simulation` → 23 (affichage), `sim` → 1 — qui
isole les 22 sans ambiguïté de casse. Le gate C doit présenter les
trois options chiffrées ; tel qu'écrit, il fait trancher entre deux
options dont une est présentée comme défectueuse par construction.

## 8. Corrections demandées au plan (ciblées, par propriétaire)

1. **§1 budgets** : arithmétique fermée (page, erreurs, message,
   `unknown_category`, `limits`) avec le choix qui la fait tenir ;
   mécanisme du détail P2/troncature et sémantique de palier d'effet
   écrits ; budget `normalized` ; acceptation positive au pire cas
   légitime ; bornes par forme d'entrée (texte/bytes/dict) ;
   schéma `summary` tronqué.
2. **§5 processus** : ordre dé-circularisé (amendements → gates
   B/C/D/E → lots, preuves par lot atteignables) ; tableau de gates
   exhaustif incluant les décisions neuves (version, alphabet,
   doublons structurels, plafond d'`Issue`, schéma `summary`, palier
   d'effet P2) avec décideur et défaut daté ; migration fixtures/
   version ; périmètre et propriétaire du commit de base ; défaut 6
   porté explicitement ; inventaire de tests fourni ; baseline et
   commande de la suite complète, avant le lot F.
3. **§3 arithmétique** : sémantique exacte à la source
   (`parse_float=`) ou sémantique float écrite honnêtement ;
   précondition `_is_number` avant `str()` ; cas étendue < pas
   minimal, `color` sans bornes, `max - min` infini, `-0.0` aux
   bornes — chiffrés au gate B.
4. **§4 contrat strict** : mécanisme de chemin pour les doublons et
   sort des doublons en objets P2/inconnus ; matrice de pertinence
   complète types P2/inconnus inclus ; NFC requête/options/défaut ;
   alphabet complété (DEL, bidi, zéro-largeur, tabulation) ;
   accumulation/plafond/marqueur/`seen` écrits ; alias non scalaires.
5. **§2 aucune exception** : balayage étendu aux arguments d'appel et
   combinaisons, table d'attentes par champ, plafonds sur
   `classify_param` direct (`id`/`unit`/options) et id d'appel avant
   `difflib`, limites CPU/mémoire assumées.
6. **Gate C** : trois sémantiques catégorie chiffrées, slug exact
   sensible à la casse inclus.

## 9. Non vérifié par cette QA (explicitement)

- **Registre réel EffectCraft** non lu, comme le plan et les QA
  précédentes : maxima, pas, champs émis sur les paramètres P2,
  versions — les prix chiffrés aux gates restent à mesurer contre lui.
- Aucun code modifié, aucun test ajouté, aucun commit ; sondes
  jetables citées telles quelles, suite du paquet relancée (23/23),
  suite complète YourCut non relancée.
- Les budgets « ordre de grandeur » du plan ne sont ni validés ni
  réfutés comme valeurs produit : cette QA montre seulement qu'ils
  ne ferment pas entre eux et avec les plafonds conservés.
- Sécurité au-delà du prototype (appelant MCP, scopes, approbation) :
  hors sujet tant qu'aucun outil n'est enregistré.
