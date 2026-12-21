# QA adversariale — plan de corrections `ai_tool_mapping`

- **Date / méthode** : 2026-12-21, passe critic-loop (auditeur hostile) sur
  `docs/catalogue/plan-corrections-ai-tool-mapping.md`, relue contre
  `docs/catalogue/qa-ai-tool-mapping.md`,
  `docs/catalogue/ai-tool-mapping-prototype.md` et le code complet
  `yourcut/catalogue/ai_tool_mapping/` (`mapping.py` 352 l.,
  `fixtures_categories.py` 88 l., `test_ai_tool_mapping.py` 99 l.,
  `__init__.py` 14 l.). Reproductions du plan relancées, sondes
  synthétiques hors distribution, corpus réel relu en lecture seule.
  **Zone exclusive : ce fichier. Aucun code/JSON modifié, aucun commit**
  (`PYTHONDONTWRITEBYTECODE=1`, sondes jetables).
- **Verdict** : **plan globalement juste et complet en couverture** (les
  4 P1 et les 9 P2 de la QA sont tous adressés, causes racines et numéros
  de ligne exacts), mais **pas exécutable tel quel** : 1 test du plan est
  faux sous sa propre correction (P2-9), 2 corrections se contredisent
  (P1-3b `glued_suffix` vs P2-6 démotion), 3 corrections sont
  sous-spécifiées au point de ne pas atteindre leur invariant (ordre de
  note P2-5, valeurs quotées P2-10, `raw`/`repr` P1-4+P2-12), et le
  garde-fou corpus n'a ni snapshot d'avant ni baseline git. Amendements
  ci-dessous à intégrer **avant** le lot concerné, pas pendant.

## Preuves relancées

- Suite actuelle : `python3 -m unittest
  yourcut.catalogue.ai_tool_mapping.test_ai_tool_mapping -v` →
  **13 tests, OK**, exit 0.
- Corpus réel (`docs/catalogue/agents/*.json`, 150 fichiers, lecture
  seule) : **1320/1320 `ok`** ; catégories `simple` 863, `dotted` 361,
  `with_note` 30, `slash_list` 27, `with_params` 23, `semicolon` 8,
  `plus` 4, `slash_suffix` 4 ; seul code `non_flat_name` ×368 ;
  27 multi-outils, 30 avec params, 73 avec note, 9 avec mention,
  1136 canoniques / 1154 outils distincts, 1351 refs = 1351 outils.
  **Identique à la QA et au plan.**
- Toutes les reproductions P1/P2 du plan se reproduisent exactement
  comme écrites (vérifiées une à une), y compris les deux précisions
  nouvelles du plan (`v=1e999` → `inf`, `raw` liste mutable).
- Aucun appelant Python du paquet hors de lui-même : grep
  `ai_tool_mapping|map_ai_tool` sur tout le dépôt (`*.py`) → aucune
  ligne hors du paquet. L'affirmation du plan (limitée à `yourcut/`)
  est donc vraie, et même plus largement.
- Mesures corpus que le plan laissait « à mesurer », faites ici :
  - **Mentions réelles : 8/9 hors parenthèses** (1 seul alias
    parenthésé `project_open (alias propose de yourcut.project_get)` ;
    les 8 autres sont des segments sans outil en tête : `preset propose
    yourcut.format_preset` ×4, `propose yourcut.…` ×2,
    `lecture via yourcut.project_get`, `existant
    yourcut.export_interchange`). Le code `mentioned_tool_not_promoted`
    de P2-6 apparaîtra donc **8 fois** sur le corpus réel.
  - **Slash réel : 5 formes** (4 `slash_suffix` + 1 classée
    `semicolon`, `project_preferences_get/set …; lecture via …`) →
    `slash_suffix_expanded` ×5 attendus au lot A. Conforme au plan.
  - **Absents du corpus réel** (diff nul vérifiable, pas seulement
    espéré) : `;` dans une parenthèse, clé majuscule, valeur quotée,
    `007`/float/`TRUE`, U+00A0, virgule collée au nom d'outil en tête,
    segment sans outil contenant `=` (aucun paramètre orphelin réel),
    notes dupliquées entre segments distincts (les 5 doublons de note
    de refs sont tous des `get/set` du même segment).
  - **Note réordonnée réelle manifeste : 1 cas**,
    `yourcut.asset_probe (a etendre: r_frame_rate + verdict vfr/cfr)
    propose` → note actuelle `propose ; a etendre: …`. Le diff lot C
    devra le lister ; « au moins ce cas » du plan est prudent et juste.

## Ce qui est validé dans le plan

- Couverture : aucun défaut QA oublié, aucun défaut inventé ; les
  causes racines pointent les bonnes lignes (`:46`, `:115`, `:118-130`,
  `:163-186`, `:189-218`, `:259,261`, `:263-270`, `:278`, `:291-307`,
  `:309-334`, `:350-352` — toutes vérifiées).
- Décision « signaler plutôt que deviner » cohérente avec le prototype
  (« on ne devine pas ») et avec l'absence d'appelant : durcir le
  contrat maintenant est le bon moment.
- Invariants globaux bien choisis ; oracle `json.dumps(...,
  allow_nan=False)` correct ; garde-fou « canonical/tools/params/
  category/ok identiques sur les 1320 » est le bon critère — à
  condition de le rendre mesurable (voir Q6).
- Lots A/B/C dans le bon ordre de gravité, lot A séparé : juste.

## Blocages — à amender avant le lot concerné

### Q1 (lot B) — P2-9 : l'exemple « doublon » n'en est pas un, son test échouera

Le plan écrit que `yourcut.a_x kind=audio (kind=image); yourcut.b_y
kind=video` émet `param_conflict` « deux fois pour le même désaccord ».
Relancé, les deux messages sont **deux désaccords distincts** :
intra-segment `audio` puis `image`, puis fusion `audio` puis `video`
(`b_y` cite réellement une troisième valeur). La correction proposée
(dédup sur `(clé, gardée, rejetée)`) laisse donc **les deux codes** —
alors que le test du plan exige « code exactement une fois » sur cette
forme. Le test contredit la correction ; un implémenteur qui « fait
passer le test » supprimerait un vrai signal.

- Le vrai doublon, absent du plan : développement `get/set` à la
  fusion — `yourcut.a_x mode=audio; yourcut.b_get/set mode=image` →
  deux `param_conflict` **strictement identiques** (même message),
  parce que les deux refs développées portent le même param. C'est
  cette forme qui doit porter le test « exactement une fois ».
- Décider en plus ce que vaut une répétition d'occurrence distincte :
  `a_x kind=audio (kind=image); b_y kind=image` produit intra
  `audio/image` puis fusion `audio/image` — même triplet, mais `b_y`
  est une citation distincte ; dédupliquer par triplet efface
  l'attribution. Trancher : dédup par `(segment_index, clé, gardée,
  rejetée)` (le doublon `get/set` partage le segment, les citations
  distinctes non) plutôt que par triplet seul.
- Piège d'implémentation non signalé : un triplet en `set` confond
  `1`, `True` et `1.0` (hash et égalité identiques en Python) — la
  clé de dédup doit inclure les types, sinon le correctif
  type-sensible de P2-9 est annulé par sa propre dédup.

### Q2 (lot A) — P1-3b `glued_suffix` contredit P2-6 et sur-déclenche

La règle « caractère immédiatement après le match ni blanc, ni fin, ni
séparateur reconnu → erreur `ok=False` » classe en erreur des formes
que P2-6 traite en simple avertissement, et des ponctuations légitimes :

- `yourcut.a_x, yourcut.b_y` (reproduction P2-6, attendue : code
  `mentioned_tool_not_promoted`, `tools` inchangé) : la virgule est
  collée au nom → `glued_suffix` + `ok=False` selon P1-3b. Même
  conflit pour `yourcut.a_x+yourcut.b_y` (`+` collé listé en P1-3b,
  démotion en P2-6). Le plan ne dit pas lequel gagne, ni l'`ok`
  attendu des tests P2-6.
- `yourcut.a_x, propose` et `yourcut.a_x: propose` (ponctuation de
  phrase après l'outil, forme plausible d'un futur rapport) →
  `ok=False` alors que le canonique est complet et exact — inverse de
  la justification du plan (« canonique tronqué »). La liste des
  caractères collés doit être **fermée et justifiée** (ex. `-`, `.`
  suivi d'un segment invalide, `/` sans suffixe valide, lettre
  accentuée collée) avec exemption explicite de la ponctuation
  séparatrice `,;:`, ou la règle doit exiger que le reste collé
  ressemble à un fragment de nom.
- Spécifier que le test porte sur `head[m.end()]` **non strippé** :
  `yourcut.a_x +yourcut.b_y`, `yourcut.a_x -foo`, `yourcut.a_x .`
  ont un blanc après le nom (avertissement/note), leurs formes collées
  sont des erreurs — un implémenteur qui teste `tail[0]` après
  `.strip()` (le code actuel strippe, `:278`) inversera les deux.
  Ajouter ces paires aux tests.
- Cas non couvert : reste collé **après le suffixe slash** —
  `yourcut.a_x/foo-bar` → outils `a_x`, `a_foo` inventé, note `-bar`,
  `ok=True` aujourd'hui ; le plan ne dit pas si c'est `glued_suffix`
  (le match inclut `/foo`, le `-` suit le match : oui selon sa règle,
  mais aucun test ne le verrouille).
- Cas non couvert, même famille que P1-3 mais hors tête de segment :
  mention tronquée silencieuse — `yourcut.a_x (alias
  yourcut.project-create)` → `mentioned_tools == ("project",)`,
  `ok=True`, aucun code, même après P2-8 (qui développe le slash mais
  ne signale pas la troncature). L'invariant « aucun outil fabriqué ou
  tronqué sans signal » doit couvrir les mentions, ou l'exception doit
  être écrite.

### Q3 (lot C) — P2-5 : l'ordre de note promis exige des spans, pas une liste

Le plan propose de suivre `(index_segment, position, texte)`, mais
l'architecture actuelle détruit la position avant ce suivi :
`_extract_parentheses` (`:163-186`) rend `head` et `groups` séparés, et
la queue (`tail`, `:278`) fusionne ce qui précède et suit la
parenthèse. Contre-exemple relancé :
`yourcut.a_x avant (milieu) apres` → note `avant apres ; milieu` ;
avec la correction telle qu'écrite (queue = un bloc, groupe = un bloc),
on obtient au mieux `avant apres ; milieu` ou `milieu ; avant apres`,
jamais l'ordre d'apparition `avant ; milieu ; apres`. Atteindre
l'invariant exige de changer `_extract_parentheses` pour rendre des
fragments positionnés (spans dans le segment), y compris pour les
segments sans outil et les paramètres orphelins de P1-1 (dont l'ordre
relatif à la note d'outil ne sera correct qu'au lot C :
`mode=x; yourcut.a_x (propose)` mettra l'orphelin après `propose`
jusqu'au lot C — à écrire dans le critère de sortie du lot A).
Le plan sous-estime donc le lot C ; soit il assume le refactor à
spans (et le teste avec la forme entrelacée ci-dessus), soit il
rétrograde l'invariant en « ordre des blocs queue/parenthèses
restauré, entrelacement non garanti » et le documente.

Points associés non tranchés : note identique queue + parenthèse du
même segment (`a_x propose (propose)` : une ou deux fois ?) ;
`()` vide laissé « au choix » (signal ou silence) — un critère de
sortie de lot ne peut pas contenir un « au choix » ; la normalisation
documentée « ponctuation `,;()` retirée » est fausse pour les
parenthèses imbriquées (`a_x (a (b) c)` → note `a (b) c`, parenthèses
conservées) — écrire la normalisation exacte, pas une approximation.

### Q4 (lot B) — P2-10 : la valeur quotée casse sur les caractères structurels

« Reconnaître `clé='…'` avant le split sur espaces » ne suffit pas :
le découpage structurel a lieu **avant** `_parse_params_and_note`.
Relancé aujourd'hui, et inchangé par la correction telle qu'écrite :

- `yourcut.a_x label='a + b'` → catégorie `plus` (le ` + ` quoté
  découpe en segments), param `label="'a"`, note `b'`.
- `yourcut.a_x label='a;b'` → catégorie `semicolon`, même éclatement
  (et P1-2, lot A, découpera en plus sur `;` dans la parenthèse :
  interaction A/B non mentionnée).
- `yourcut.a_x (label='a (b) c')` → la parenthèse quotée est extraite
  comme groupe avant tout parsing de param.

Trancher explicitement : soit les quotes ne protègent que les espaces
(limite écrite + tests sur les trois formes ci-dessus montrant le
comportement assumé), soit le tokenizer devient quote-aware dès
`_split_top_level`/`_extract_parentheses` (autre taille de lot).
Même section, décisions laissées ouvertes qui rendent le lot B non
vérifiable : `1e3` → `1000.0` ou chaîne (« à trancher dans le lot »),
`()` de Q3, alternative `glued_suffix` avertissement-seul de P1-3b,
`mentioned_refs` de P2-8. Ces choix appartiennent à l'intégrateur
**avant** le lot, avec le test correspondant écrit dans le plan.
Formes de typage non couvertes par la correction : `v=1_000` → `1000`
et `w=١٢٣` (chiffres Unicode) → `123`, `x=.5`, `y=5.`, `z=+1`,
`v=-0` → `0`, `w=+1.5`, `x=1_0.5` → `10.5` (tous relancés) : la forme
canonique int proposée règle `1_000`/`١٢٣`/`+1` si elle est appliquée
avant `int()`, mais rien n'est dit pour les floats ni `-0` ; écrire la
grammaire numérique complète acceptée, ou assumer « tout ce que
`float()` accepte et qui est fini » en le documentant comme perte.

### Q5 (lots A/C) — P1-4 + P2-12 : `repr(raw)` est ambigu et peut lever

- Ambiguïté de persistance : `raw=b"x"` et `raw="b'x'"` donnent le
  même `to_dict()["raw"] == "b'x'"` ; `raw=None` et `raw="None"`
  aussi. Si le dict est persisté (matrice/registre), le type d'origine
  est irrécupérable. Ajouter un champ discriminant (ex.
  `raw_is_string` ou `raw_type`) plutôt que documenter l'ambiguïté.
- `repr` peut lever ou coûter : un objet dont `__repr__` lève rend
  `to_dict()` levant, contre l'invariant « `allow_nan=False` pour
  **toute** entrée » ; un `repr` énorme (liste géante copiée par le
  `deepcopy` de P2-12) est un vecteur mémoire. Spécifier un `repr`
  sûr (`try/except` → placeholder nommant le type) et le tester avec
  un objet hostile. Même remarque pour `deepcopy` : exceptions
  attrapées non précisées, effets de bord d'un `__deepcopy__`
  arbitraire, changement d'identité (`m.raw is entrée` devient faux —
  à documenter, les tests actuels ne vérifient que l'égalité).
- Séquencement : le sous-débordement `1e-999` → `0.0` est rattaché à
  P1-4 dans le texte mais sa correction est déléguée à la forme
  canonique de P2-10 (lot B) ; le critère de sortie du lot A ne le
  teste donc pas. Soit le lot A inclut le test (et la correction),
  soit P1-4 est déclaré fermé seulement après le lot B — pas les deux
  à la fois.

### Q6 (processus) — garde-fou corpus sans baseline, doc en retard d'un lot

- Les fichiers du prototype et les deux documents sont **non suivis
  par git** (`??` vérifié), et l'arbre de travail contient par ailleurs
  de nombreuses modifications sans rapport. « Un seul commit logique
  par lot » est donc inapplicable tel quel : le commit du lot A
  embarquerait la création entière du prototype, rendant la revue du
  diff de correction impossible. Il faut un commit de baseline du
  prototype (état actuel, tests verts) avant le lot A, ou écrire que
  le premier commit est « prototype + lot A » en l'assumant.
- Le diff 1320 avant/après exige un snapshot **d'avant** : le plan ne
  dit ni son format ni où il vit. Spécifier : capture avant lot A de
  `(raw, canonical, tools, params avec types, category, ok, codes,
  note)` pour les 1320 (repr Python, pas JSON, pour ne pas confondre
  `1`/`True`/`1.0`), conservée hors commit ou en fixture de rapport,
  et commande de comparaison rejouée à chaque lot. Sans cela,
  « diff limité aux changements attendus » est invérifiable après coup.
- L'alignement documentaire est repoussé au lot C alors que le lot A
  change déjà le contrat (`glued_suffix` change `ok`, nouveaux codes,
  `ToolRef.expanded`, `raw` dans `to_dict`) et que le plan fait du
  lot A la condition d'intégration matrice/registre : intégrer après
  le lot A avec la doc d'avant, c'est intégrer sur un contrat faux.
  Mettre à jour `ai-tool-mapping-prototype.md` à chaque lot pour ce
  que le lot change.

### Q7 (intégration) — « signaler » ne ferme les P1 que si le consommateur filtre

Le plan garde `ok=True` pour l'outil slash inventé
(`foo_bar/baz_qux` → `foo_baz_qux`), le paramètre orphelin et la
mention non promue. C'est défendable, mais alors les P1 ne sont fermés
que si le futur consommateur (matrice/registre/MCP) filtre les
nouveaux codes avant d'utiliser `tools`/`canonical` — ce que le plan
renvoie à « vérifier au branchement ». Le critère de sortie du lot A
doit donc inclure le contrat consommateur écrit (quels codes bloquent
quel usage), sinon « lot A = condition d'intégration » est une
promesse sans mécanisme. Deux trous du même type à l'intérieur du
plan : la mention développée par slash invente silencieusement
(`(alias yourcut.b_y/set)` → mention `b_y_set` jamais citée, et le
plan exclut explicitement tout code pour les mentions — l'invariant
« tout outil fabriqué est codé » ne couvre que `tools`) ; et
l'attribution des mentions parenthésées, cas principal, reste perdue
(`mentioned_refs` hors lot) alors que la QA la listait — le lot B doit
déclarer ce résidu au lieu de présenter P2-8 comme fermé.

## Failles secondaires du plan (P2 de la QA du plan)

- **P1-1 orphelins** : conflit entre orphelins non spécifié —
  `mode=a mode=b; yourcut.a_x` émet aujourd'hui un `param_conflict`
  (« première gardée ») alors que rien n'est gardé dans `params` ;
  après correction, les deux tokens vont-ils en note, le code
  `param_conflict` subsiste-t-il à côté d'`orphan_param` ? Idem
  orphelin sans aucun outil (`mode=fullscreen` seul : note actuelle =
  raw par le repli `:333-334`, catégorie `simple` ; après P1-1+P2-7 :
  note, codes et catégorie à écrire). Et un orphelin fait passer la
  catégorie à `with_note`, jamais `with_params` : à documenter.
- **P2-6 origine trop grossière** : les 8 mentions réelles hors
  parenthèses sont des segments-note intentionnels (`preset propose…`,
  `existant…`), pas des démotions par séparateur raté ; les flaguer
  toutes en `mentioned_tool_not_promoted` noie le signal (8 avertissements
  sur des formes voulues et déjà en fixture). Distinguer au moins
  « mention dans la queue d'un segment à outil » (démotion probable)
  de « mention dans un segment sans outil » (note intentionnelle), ou
  assumer le bruit en le chiffrant dans le rapport du lot B.
  Cas voisins non testés : mention déjà promue ailleurs
  (`yourcut.a_x yourcut.a_x` → avertissement alors que l'outil est
  dans `tools`), mention dans une valeur de param
  (`yourcut.a_x note=yourcut.b_y` → mention `b_y` + param, relancé),
  mentions répétées (un code par occurrence ou par outil ?).
- **P2-7 catégorie `invalid`** : forcer `categories=("invalid",)`
  efface l'information de forme (`texte; autre` perd `semicolon`) ;
  l'alternative `category="invalid"` + catégories de forme conservées
  n'est pas discutée. Et un `glued_suffix` (`ok=False`) garde une
  catégorie de forme : le filtre `category == "invalid"` ratera ces
  échecs-là — même reproche que la QA faisait à `with_note`,
  déplacé. L'écrire comme limite assumée ou ajouter `invalid` aux
  `categories` des erreurs.
- **P2-11 `segment_index`** : définition ambiguë — rang parmi tous les
  segments ou parmi les segments à outil ? `note libre; yourcut.a_x;
  yourcut.b_y` donne 1,2 ou 0,1 selon le choix ; les segments vides
  sont filtrés par `_split_top_level` (`a_x;; b_y`). Le test du plan
  (`a + b` → 0 et 1) ne tranche pas. Même question pour l'index des
  notes globales de P2-5 : une seule numérotation partagée à spécifier.
  Ajouter `expanded` au lot A puis `segment_index` au lot C = deux
  changements de schéma `to_dict()` ; les regrouper ou assumer.
- **P2-12 `map_many`** : `map_many({"yourcut.a_x": 1})` mappe les clés
  du dict en silence (relancé) — même erreur de programmation que la
  chaîne, non refusée ; idem `set` (ordre perdu), générateur consommé
  une fois, itérable qui lève en cours de route. Étendre la garde ou
  documenter.
- **Tests du plan trop faibles par endroits** : assertions « note
  contient » (orphelin, `propose` deux fois) qui passent avec un ordre
  faux ou un doublon ; invariant « tout token `clé=valeur` retrouvé »
  sans oracle indépendant (si le test réutilise la regex de
  l'implémentation, il est circulaire) et faux au sens littéral pour
  une valeur rejetée par conflit (le message contient `'image'`, pas
  le token `kind=image`). Épingler notes et messages exacts là où le
  contrat les promet, et définir l'oracle d'extraction des tokens.
- **Codes en chaînes libres** : 5 nouveaux codes sans constantes
  exportées ; le consommateur devra recopier les chaînes (risque de
  typo silencieuse, exactement le type de défaut que ce parseur doit
  empêcher). Envisager des constantes dans `__init__.py` ou au minimum
  la table des codes dans la doc dès le lot A (voir Q6).
- **Messages d'issue** : les nouveaux messages nomment segment et
  valeurs (`orphan_param`, `mentioned_tool_not_promoted`,
  `glued_suffix`) ; si le consommateur journalise les issues, le texte
  libre des rapports part dans les logs. Acceptable ici (pas de
  secret attendu dans `ai_tool`), mais à noter pour le branchement MCP.
- **Performance** : le plan ne traite que la dédup `tools` O(n²) ;
  restent le `deepcopy` d'un `raw` géant, le `repr` de Q5, et le
  risque de regex quotée naïve (`'(.*)'` gourmand) introduite en
  P2-10 sans borne ni test. Aucun plafond de longueur n'est un choix
  défendable pour le parseur, à condition que la borne d'entrée du
  consommateur soit écrite au branchement (Q7).

## Amendements minimaux avant exécution

1. **Avant lot A** : commit de baseline du prototype ou mention
   explicite du contraire ; snapshot 1320 d'avant capturé et format
   écrit ; liste fermée des caractères `glued_suffix` + arbitrage
   virgule/`+` collé vs P2-6 + tests paires collé/espacé ; contrat
   consommateur des codes d'avertissement écrit ; doc prototype mise
   à jour dans le lot.
2. **Avant lot B** : exemple et test P2-9 remplacés par la forme
   `get/set` à la fusion, clé de dédup typée et par segment ;
   décision `1e3` et périmètre exact des quotes (espaces seuls ou
   quote-aware) tranchés avec tests ; origine de mention affinée ou
   bruit des 8 cas réels assumé et chiffré.
3. **Avant lot C** : refactor à spans assumé ou invariant d'ordre
   rétrogradé par écrit ; `()` tranché ; `segment_index` défini sur
   les segments sans outil et les segments vides ; normalisation de
   note écrite exactement.

## Non vérifié

- Comportement du consommateur final (matrice/registre/MCP) : toujours
  non intégré ; l'efficacité réelle du « signaler plutôt que deviner »
  (Q7) ne sera prouvée qu'au branchement, avec un test consommateur
  qui filtre les codes.
- Validation des 1154 outils distincts (dont les 5 développés slash et
  les 9 mentions) contre le registre des outils existants/renommés :
  hors périmètre assumé, inchangé.
- Les numéros de ligne valent pour l'état du disque du 2026-12-21
  (fichiers non suivis par git) ; à re-vérifier si le code bouge avant
  le lot A — d'où la baseline de Q6.
