# Plan de corrections — QA du plan `ai_tool_mapping` (Q1–Q7)

- **Date** : 2026-12-21. **Zone exclusive de cette tâche** : ce fichier
  seul. Aucun code/JSON modifié, aucun commit, aucun plan d'origine
  modifié : les amendements ci-dessous sont à porter dans
  `plan-corrections-ai-tool-mapping.md` **par son propriétaire**, avant
  le lot concerné.
- **Lecture croisée** : `qa-plan-corrections-mapping.md` (verdict :
  plan juste en couverture, pas exécutable tel quel, Q1–Q7 +
  failles secondaires) et `plan-corrections-ai-tool-mapping.md`
  (4 P1 + P2-5…P2-13, lots A/B/C), relus contre `mapping.py` (352 l.).
  Skill `root-cause-debugger` : reproduction relancée, cause racine,
  correction à la racine, test de non-régression par défaut, suite
  complète verte. Toutes les décisions laissées « au choix / à
  trancher dans le lot » par le plan d'origine sont **tranchées ici**
  (défaut argumenté, alternative nommée quand elle existe) : un
  critère de sortie de lot ne contient plus d'option ouverte.
- **Sondes relancées pour ce plan** (jetables,
  `PYTHONDONTWRITEBYTECODE=1`, rien conservé dans le dépôt) : suite
  actuelle **13 tests OK** ; corpus réel **1320/1320 `ok`**,
  catégories `simple` 863, `dotted` 361, `with_note` 30,
  `slash_list` 27, `with_params` 23, `semicolon` 8, `plus` 4,
  `slash_suffix` 4, seul code `non_flat_name` ×368, 9 mentions dont
  **8 hors parenthèses, toutes en segment sans outil en tête**
  (`preset propose…` ×4, `propose…` ×2, `lecture via…`,
  `existant…`), 5 formes slash réelles. Chaque reproduction Q1–Q7
  ci-dessous a été relancée et donne exactement le résultat cité par
  la QA. Fichiers du prototype et des deux plans : **non suivis par
  git** (`git ls-files` vide), arbre de travail par ailleurs sale.

## Vue d'ensemble

| # | Bloquant (QA) | Cause racine | Amendement avant | Ferme quand |
|---|---|---|---|---|
| Q1 | Test P2-9 faux sous sa propre correction | Exemple du plan = 2 désaccords distincts ; vrai doublon = fusion `get/set` ; dédup par triplet confond `1`/`True`/`1.0` et efface l'attribution | Lot B (décision ici) | Exemple remplacé, clé de dédup typée et par segment, tests exacts §1 |
| Q2 | `glued_suffix` contredit P2-6, sur-déclenche | Règle « tout caractère collé » sans liste fermée ; `,`/`+` collés sont des démotions, `,;:` de phrase sont légitimes | Lot A | Liste fermée §2, arbitrage écrit, paires collé/espacé testées, mentions tronquées codées |
| Q3 | Ordre de note promis inatteignable sans spans | `_extract_parentheses` détruit les positions avant le suivi | Lot C (refactor assumé) | Fragments positionnés, forme entrelacée testée, `()` et normalisation tranchés |
| Q4 | Valeur quotée casse sur `+`/`;`/parenthèses ; grammaire numérique incomplète | Découpage structurel avant `_parse_params_and_note` ; `int()`/`float()` acceptent `1_000`, `١٢٣`, `.5`, `+1`… | Lot B (grammaire numérique dès A, §5) | Périmètre quotes tranché + `unbalanced_quote`, grammaire complète écrite §4 |
| Q5 | `repr(raw)` ambigu, peut lever/coûter ; `1e-999` entre deux lots | Pas de discriminant de type ; `repr`/`deepcopy` arbitraires non bornés | Lots A (raw) / C (copie) | `raw_type` + `repr` sûr plafonné, copie récursive bornée aux conteneurs connus, grammaire float en A |
| Q6 | Garde-fou corpus sans baseline ni snapshot ; doc en retard d'un lot | Prototype non committé ; diff avant/après sans « avant » capturé | **Avant lot A (gate 0)** | Baseline committée ou assumée par écrit, snapshot 1320 formaté et hashé, doc à jour à chaque lot |
| Q7 | « Signaler » ne ferme les P1 que si le consommateur filtre | Codes d'avertissement sans contrat d'usage ; mention développée/tronquée silencieuse ; attribution perdue | Lot A (contrat) / B (`mentioned_refs`) | Table codes→usage écrite et testée côté consommateur, mentions fabriquées codées, `mentioned_refs` au lot B |

Ordre d'application : gate 0 (Q6) d'abord, amendements Q1–Q7 portés
dans le plan d'origine, **puis seulement** le lot A. Aucun bloquant
n'exige de refaire le plan : ce sont les amendements ciblés
ci-dessous. Deux déplacements de périmètre par rapport au plan
d'origine, assumés et justifiés aux §1/§5 : `ToolRef.segment_index`
passe du lot C au **lot A** (support de la dédup Q1, de l'ordre
inter-segments Q3 et de l'attribution Q7 ; un seul changement de
schéma `to_dict()` au lieu de deux), et la grammaire numérique de
P2-10 passe du lot B au **lot A** (même fonction `_coerce_value` que
P1-4, ferme `1e-999` dans le lot qui déclare P1-4 fermé).

## 1. Q1 (lot B) — P2-9 : vrai doublon, clé de dédup typée et par segment

**Reproductions relancées.** L'exemple du plan
`yourcut.a_x kind=audio (kind=image); yourcut.b_y kind=video` émet
deux messages **distincts** (intra `audio→image`, fusion
`audio→video`) : la dédup proposée laisse les deux codes, le test du
plan (« exactement une fois ») échouerait, et le faire passer
supprimerait un vrai signal. Le vrai doublon, absent du plan :
`yourcut.a_x mode=audio; yourcut.b_get/set mode=image` → deux
`param_conflict` **strictement identiques** à la fusion, parce que
les deux refs développées du même segment portent le même param.
Troisième forme : `a_x kind=audio (kind=image); b_y kind=image` →
même triplet intra puis fusion, mais `b_y` est une citation
distincte. Piège confirmé : `len({('k',1,2),('k',True,2),('k',1.0,2)})
== 1` — un `set` de triplets confond les types que P2-9 vient de
distinguer. Doublon intra-segment du même type, aussi relancé :
`a_x kind=audio kind=image kind=image` → deux codes identiques.

**Amendement au plan (P2-9 remplacé) :**

1. Exemple et test du plan **supprimés**, remplacés par la forme
   fusion `get/set` ci-dessus comme forme canonique du doublon.
2. Clé de dédup unique pour les deux sites (intra `:207`, fusion
   `:298`) :
   `(segment_index, clé, type(gardée).__name__, gardée,
   type(rejetée).__name__, rejetée)`, où `segment_index` est celui
   du segment **qui cite la valeur rejetée** (segment de la ref à la
   fusion, segment courant en intra). Conséquences voulues : le
   doublon `get/set` (même segment) est émis une fois ; la citation
   distincte de `b_y` (segment différent) est émise en plus, avec
   attribution ; la répétition intra identique est émise une fois ;
   `1`/`True`/`1.0` ne se confondent plus. Les valeurs sont des
   scalaires hashables (`str`/`int`/`float`/`bool`), la clé est sûre.
3. Le message de conflit nomme le `segment_index` et l'outil citant
   (attribution), valeurs quotées plafonnées à 80 caractères (§8).
4. Comparaison sensible au type inchangée
   (`type(a) is not type(b) or a != b`).

**Tests exacts (remplacent ceux du plan) :** forme `get/set` →
`param_conflict` **exactement une fois** ; exemple d'origine du plan
→ **deux fois**, messages `audio→image` puis `audio→video` épinglés ;
forme `b_y kind=image` → deux fois (attribution distincte) ;
`kind=audio kind=image kind=image` intra → une fois ;
`mode=1`/`mode=true` et `mode=1`/`mode=1.0` → conflit, première
gardée avec son type (`type(params['mode']) is int`) ; trois valeurs
distinctes en trois segments → deux codes.

## 2. Q2 (lot A) — P1-3b : liste fermée `glued_suffix`, arbitrage avec P2-6

**Reproductions relancées.** `yourcut.a_x, yourcut.b_y` et
`yourcut.a_x+yourcut.b_y` : démotion P2-6 attendue, mais virgule/`+`
collés = `glued_suffix` + `ok=False` selon P1-3b tel qu'écrit.
`yourcut.a_x, propose`, `yourcut.a_x: propose` : ponctuation de
phrase, canonique complet, `ok=False` sous la règle actuelle —
inverse de sa justification. `yourcut.a_x/foo-bar` → outils `a_x`,
`a_foo` inventé, note `-bar`, `ok=True`, non couvert.
`yourcut.a_x (alias yourcut.project-create)` → mention `project`
tronquée, `ok=True`, aucun code, même après P2-8. Formes espacées
`a_x +yourcut.b_y`, `a_x -foo`, `a_x .` : blanc après le nom, note
ordinaire — un test sur `tail[0]` après `.strip()` (`:278`)
inverserait collé et espacé.

**Amendement au plan (P1-3b réécrit) :**

1. **Liste fermée.** Erreur `glued_suffix` (`ok=False`) si et
   seulement si le caractère immédiatement après le match `_TOOL_RE`
   dans `head` **non strippé** (match suffixe slash inclus, donc
   `a_x/foo-bar` et `a_x/foo.bar` sont couverts) est : `-`, `.`, `/`
   (un suffixe valide aurait été consommé : `a_x/`, `a_x/-foo`), ou
   une lettre Unicode non consommée par le regex (`a_xéfoo` →
   `a_x` + `éfoo`). Justification commune : le reste collé ressemble
   à un fragment de nom, le canonique est tronqué. Tout le reste est
   **exempté explicitement** : ponctuation séparatrice ou de phrase
   `,;:!?#`, `+`, `=`, blanc, fin de segment. `a_x=foo` reste note
   `=foo`, `ok=True` (canonique complet, rien de tronqué).
2. **Arbitrage P1-3b vs P2-6 écrit** : `,` et `+` collés relèvent
   **uniquement** de P2-6 (`mentioned_tool_not_promoted`, `ok=True`,
   `tools` inchangé) ; ils sont retirés de la liste P1-3b du plan
   d'origine. L'alternative « `glued_suffix` avertissement seul »
   est **écartée** : le canonique tronqué est le seul cas où
   `ok=False` est justifié, et le contrat consommateur du §7 couvre
   les avertissements.
3. **Mentions tronquées codées** (même famille, hors tête) : une
   mention suivie d'un caractère de la liste fermée émet
   l'avertissement `mentioned_tool_truncated` (`ok` inchangé : le
   canonique n'est pas touché), la mention tronquée reste dans
   `mentioned_tools`/`mentioned_refs` marquée `truncated=True` (§7),
   inutilisable par le consommateur. L'invariant du plan devient :
   « aucun outil fabriqué ou tronqué sans signal, dans `tools`
   **et** dans les mentions ».
4. Le reste collé reste en note, `raw` préservé, catégorie de forme
   conservée + `invalid` ajouté aux `categories` (§8).

**Tests exacts :** paires collé/espacé `a_x-foo`/`a_x -foo`,
`a_x.`/`a_x .`, `a_x+yourcut.b_y`/`a_x +yourcut.b_y` (codes et `ok`
épinglés des deux côtés) ; `a_x, yourcut.b_y`, `a_x, propose`,
`a_x: propose`, `a_x=foo` → `ok=True`, aucun `glued_suffix` ;
`a_x/foo-bar`, `a_x/foo.bar`, `a_x/`, `a_xéfoo`,
`project-create` → `ok=False`, `glued_suffix` une fois, reste en
note ; mention `(alias yourcut.project-create)` →
`mentioned_tool_truncated`, `ok=True`.

## 3. Q3 (lot C) — P2-5 : refactor à spans assumé, décisions fermées

**Reproduction relancée.** `yourcut.a_x avant (milieu) apres` → note
`avant apres ; milieu` ; la correction telle qu'écrite (queue = un
bloc, groupe = un bloc) ne peut pas produire l'ordre d'apparition
`avant ; milieu ; apres`, parce que `_extract_parentheses`
(`:163-186`) rend `head` et `groups` séparés et détruit les
positions. Le plan sous-estime le lot C.

**Amendement au plan (P2-5 réécrit) :**

1. **Refactor à spans assumé** (l'alternative « invariant rétrogradé »
   est écartée : `raw` fait foi mais la note est le champ lu par
   l'humain, et le cas réel `asset_probe` montre le désordre en
   production). `_extract_parentheses` rend des fragments positionnés
   `(début, fin, nature, texte)` dans le segment ; chaque fragment de
   note — queue, parenthèse, segment sans outil, paramètre orphelin
   (P1-1) — porte `(segment_index, offset_dans_le_segment, texte)`.
   La note globale est l'assemblage trié sur cette clé, **une fois
   par fragment** : la dédup par texte (`:307`) disparaît à la
   racine, le doublon `get/set` n'existe plus (un segment, un jeu de
   fragments, deux refs qui le partagent), deux segments distincts au
   texte identique gardent chacun leur note.
2. **Interim lot A écrit dans son critère de sortie** : dès le lot A,
   les fragments portent `segment_index` (déplacé en A) et
   l'assemblage est par segment — l'orphelin de
   `mode=x; yourcut.a_x (propose)` précède donc `propose` dès le
   lot A ; seul l'entrelacement **intra-segment** (`avant (milieu)
   apres`) attend les offsets du lot C. Critère A : ordre
   inter-segments correct, intra-segment non garanti et dit.
3. **Décisions fermées** : note identique queue + parenthèse du même
   segment (`a_x propose (propose)`, aujourd'hui `propose ; propose`)
   → **deux occurrences conservées** (deux offsets, fidélité à
   `raw`) ; `()`/`( )` vide → avertissement `empty_parentheses`,
   note inchangée, aucune note inventée (0 cas réel) ; `)` orphelin
   → `unbalanced_parentheses` comme prévu, caractère conservé à son
   offset.
4. **Normalisation exacte** (remplace « ponctuation `,;()` retirée »,
   fausse : `a_x (a (b) c)` → note `a (b) c`, parenthèses imbriquées
   conservées, relancé) : tokens découpés sur `[,\s]+` et sur `;`
   dans les fragments (P1-2), rejoints par un espace dans un
   fragment et par ` ; ` entre fragments ; virgules et `;`
   d'origine retirés, parenthèses **imbriquées** conservées telles
   quelles, parenthèses de premier niveau retirées, tout autre
   caractère (`:`, `+`, `=`, mentions `yourcut.…`) conservé ; `raw`
   fait foi pour le mot pour mot.

**Tests exacts :** `a_x avant (milieu) apres` → note épinglée
`avant ; milieu ; apres` ; `asset_probe (a etendre: x) propose` →
`a etendre: x ; propose` ; `note libre; a_x (propose)` →
`note libre ; propose` ; `a_x (propose); b_y (propose)` → deux fois ;
fixture `get/set` → une fois ; `a_x propose (propose)` → deux fois ;
`a_x ()` → `empty_parentheses`, note vide ; `a_x (a (b) c)` → note
`a (b) c` épinglée. Corpus : notes réordonnées listées une à une au
lot C (au moins `asset_probe`, mesuré par la QA).

## 4. Q4 (lot B) — P2-10 : périmètre des quotes et grammaire numérique

**Reproductions relancées.** Inchangées par la correction telle
qu'écrite, parce que le découpage structurel précède
`_parse_params_and_note` : `label='a + b'` → catégorie `plus`,
`label="'a"`, note `b'` ; `label='a;b'` → `semicolon`, même
éclatement (interaction avec P1-2 lot A non mentionnée) ;
`(label='a (b) c')` → parenthèse quotée extraite comme groupe.
Typages non couverts, tous relancés : `v=1_000`→1000, `w=١٢٣`→123,
`x=.5`→0.5, `y=5.`→5.0, `z=+1`→1, `v=-0`→0, `w=+1.5`→1.5,
`x=1_0.5`→10.5, `r=1e3`→1000.0.

**Amendement au plan (P2-10 réécrit) :**

1. **Quotes : espaces seuls, limite écrite et signalée.** Décision :
   les quotes ne protègent que les espaces dans le fragment déjà
   découpé ; un tokenizer quote-aware dès `_split_top_level`/
   `_extract_parentheses` est un **lot D séparé**, à ouvrir seulement
   si un rapport réel cite une valeur quotée contenant ` + `, `;` ou
   une parenthèse (0 cas dans les 1320). Pour que la limite ne soit
   pas silencieuse : un token `clé='…` sans quote fermante dans le
   fragment émet l'avertissement `unbalanced_quote`, part **verbatim
   en note**, aucun param inventé — les trois formes ci-dessus
   deviennent donc codées au lieu d'être éclatées en silence.
   Reconnaissance par balayage borné du fragment (pas de regex
   gourmande `'(.*)'`, §8) : `clé='…'`/`clé="…"` sans échappement,
   valeur déquotée **chaîne verbatim, jamais coercée**
   (`label='007'` reste `"007"`, `flag='true'` reste `"true"`),
   `label=''` → `""`.
2. **Grammaire numérique complète, coercition seulement en forme
   canonique** (appliquée dès le lot A, §5) :
   - bool : `true`/`false` insensible à la casse → `bool` ;
   - int : `-?(0|[1-9][0-9]*)` **sauf `-0`** → `int` ; sinon chaîne
     (`007`, `+1`, `1_000`, `١٢٣`, `-0` restent chaînes) ;
   - float : `-?(0|[1-9][0-9]*)\.[0-9]+` **et** résultat fini **et**
     non sous-débordé (mantisse non nulle mais `float == 0.0` →
     chaîne) → `float` ; sinon chaîne. Donc `.5`, `5.`, `+1.5`,
     `1_0.5`, `007.5` et **tout exposant** (`1e3`, `1e999`,
     `1e-999`) restent chaînes — décision `1e3` tranchée : chaîne,
     zéro perte, cohérent avec `007`. `-0.0` → `-0.0` (signe
     préservé en JSON). L'arrondi binaire d'un décimal ordinaire
     (`ratio=1.5`, `0.1`) reste la perte documentée du float.
   - clés `[A-Za-z][A-Za-z0-9_]*`, casse préservée, inchangé.
3. Impact corpus nul à prouver par le diff 1320 (params réels :
   clés minuscules, valeurs `str`/`int` canoniques, aucune quote).

**Tests exacts :** les trois formes structurelles quotées → codes et
notes épinglés, `unbalanced_quote` présent, aucun param `label` ;
`label='a b'` → `{"label": "a b"}` ; `label='007'`, `flag='true'`,
`label=''` épinglés ; chaque forme numérique ci-dessus isolément,
type asserté (`type(v) is str`/`int`/`float`) ; `width=1920
draft=true` et `ratio=1.5` inchangés.

## 5. Q5 (lots A/C) — P1-4 + P2-12 : `raw` discriminant, `repr` sûr, copie bornée

**Reproductions relancées.** `raw=b"x"` et `raw="b'x'"` donnent le
même `repr` ; `None` et `"None"` aussi — type d'origine
irrécupérable si le dict est persisté. Un objet dont `__repr__` lève
rend `to_dict()` levant, contre l'invariant « `allow_nan=False` pour
**toute** entrée ». `v=1e-999` → `0.0` aujourd'hui, rattaché à P1-4
mais corrigé seulement au lot B dans le plan d'origine.

**Amendement au plan (P1-4 et P2-12 réécrits) :**

1. **`raw_type` discriminant dans `to_dict()`** (champ additif) :
   `raw` chaîne → tel quel, `raw_type="str"` ; `raw=None` →
   `raw=None` (JSON `null`), `raw_type="NoneType"` ; autre non-chaîne
   → `raw` = représentation sûre ci-dessous, `raw_type` = nom du
   type. L'ambiguïté de persistance disparaît.
2. **Représentation sûre, jamais de `repr` arbitraire non borné** :
   conteneurs connus (`list`, `dict`, `tuple`, `set`, `frozenset`,
   `bytes`, `bytearray`) → placeholder `<list len=3>` sans contenu
   (ni coût, ni fuite de texte libre dans les logs) ; tout autre
   objet → `repr` sous `try/except Exception` → en cas d'échec
   `<TypeName repr failed>`, résultat plafonné à 200 caractères avec
   marqueur de troncature. Résidu documenté : un `__repr__` hostile
   peut allouer avant le plafond ; la borne d'entrée du consommateur
   (§7) est le garde-fou, pas le parseur.
3. **Copie défensive bornée** (lot C) : copie récursive manuelle des
   seuls conteneurs connus, avec mémo `id→copie` (cycles préservés),
   feuilles inconnues gardées **par référence** — aucun
   `__deepcopy__` arbitraire exécuté, aucune exception à attraper.
   Documenté : `m.raw is entrée` devient faux pour un conteneur
   (égalité préservée, seuls les tests actuels vérifient l'égalité),
   vrai pour une feuille exotique.
4. **Séquencement fermé** : la grammaire numérique du §4 entre au
   **lot A** avec P1-4 (même `_coerce_value`) ; `1e-999`, `1e999`,
   `nan`, `inf` deviennent chaînes dès le lot A, P1-4 est déclaré
   fermé au lot A et testé là. Clés majuscules, bool casse et quotes
   restent au lot B.

**Tests exacts :** `b"x"` vs `"b'x'"`, `None` vs `"None"` → dicts
distincts par `raw_type`, `allow_nan=False` passe ; objet à
`__repr__` levant → `to_dict()` ne lève pas, placeholder épinglé ;
liste géante → placeholder sans contenu ; mutation après coup sans
effet (liste, dict, cycle auto-référent) ; feuille exotique gardée
par référence (`is`) ; `v=nan/inf/-inf/1e999/1e-999/1e3` → chaînes
d'origine dès le lot A.

## 6. Q6 (processus, gate 0) — baseline, snapshot, doc par lot

**Faits vérifiés.** Prototype, plans et QA non suivis par git ;
arbre de travail contenant de nombreuses modifications sans rapport.
« Un seul commit logique par lot » est inapplicable : le commit du
lot A embarquerait la création entière du prototype.

**Amendement au plan (gate 0, avant le lot A, par le propriétaire) :**

1. **Commit de baseline** du prototype à l'état actuel (13 tests
   verts prouvés avant commit), en ne stageant que les chemins du
   prototype et de ses documents, vérifié par `git diff --cached
   --stat` avant commit — rien d'autre de l'arbre sale n'entre.
   Alternative si le propriétaire refuse : écrire dans le plan que le
   premier commit est « prototype + lot A » et que la revue du diff
   de correction est impossible ; ce n'est pas le défaut recommandé.
2. **Snapshot 1320 d'avant, format et commande écrits.** Capture
   avant le lot A, une ligne par `ai_tool` réel, `repr` Python (pas
   JSON : ne confond pas `1`/`True`/`1.0`) du tuple
   `(fichier, index_dans_le_fichier, raw, canonical, tools,
   params_avec_types, category, categories, ok, codes, note,
   mentioned_tools)`, params en `tuple(sorted((clé,
   type(valeur).__name__, valeur)))`. Conservé **hors commit** (artefact
   du rapport de correction), SHA-256 consigné dans le rapport et le
   message du commit du lot A ; commande de capture et de comparaison
   rejouées à chaque lot, sortie consignée. **Preuve de faisabilité
   relancée pour ce plan** : génération en `/tmp` → 1320 lignes,
   230 356 octets, SHA-256
   `29e3190b3d7141a36893e06c60b8469ce7000b6d576f61cebce865b478fceba0`
   (à régénérer au gate 0 sur l'état committé ; le hash ci-dessus
   vaut pour l'état disque du 2026-12-21). Les champs nouveaux
   (`expanded`, `segment_index`, `mentioned_refs`, `raw_type`) sont
   comparés à partir du lot qui les introduit ; les champs communs
   doivent rester identiques hors changements attendus listés.
3. **Changements corpus attendus, chiffrés par lot** (tout autre diff
   = régression, lot refusé) : lot A → `slash_suffix_expanded` ×5
   (formes slash réelles), nouveaux champs, **aucun** changement de
   `canonical`/`tools`/`params`/`category`/`ok`/`note` (orphelins,
   `glued_suffix`, quotes, formes numériques non canoniques : absents
   du corpus, vérifié par la QA et relancé ici) ; lot B →
   `mentioned_tool_not_promoted` ×**0** sur le corpus (les 8 mentions
   réelles hors parenthèses sont en segment sans outil, origine
   intentionnelle, §7 — le bruit de 8 avertissements prévu par la QA
   est supprimé par la distinction d'origine, pas assumé),
   `mentioned_refs` nouveau ; lot C → notes réordonnées listées une
   à une (au moins `asset_probe`).
4. **Doc à jour à chaque lot**, pas au lot C : le lot A change déjà
   le contrat (`ok`, codes, `expanded`, `segment_index`, `raw_type`)
   et conditionne l'intégration — intégrer après A sur la doc
   d'avant, c'est intégrer sur un contrat faux. Chaque lot met à jour
   `ai-tool-mapping-prototype.md` pour ce qu'il change (table des
   codes du lot, contrat `note`/`raw`/`map_many` concerné) ; le
   lot C ne fait que l'alignement final.

## 7. Q7 (intégration) — contrat consommateur, mentions structurées

**Cause racine.** Le plan garde `ok=True` pour l'outil slash inventé,
le paramètre orphelin et la mention non promue : les P1 ne sont
fermés que si le consommateur filtre les codes, ce que le plan
renvoie à « vérifier au branchement ». Deux trous internes : la
mention développée par slash invente en silence
(`(alias yourcut.b_y/set)` → `b_y_set` jamais citée, code
explicitement exclu par le plan) et l'attribution des mentions
parenthésées, cas principal, reste perdue (`mentioned_refs` hors
lot).

**Amendement au plan :**

1. **Contrat consommateur écrit au lot A** dans
   `ai-tool-mapping-prototype.md`, table codes→usage, condition du
   critère de sortie du lot A (pas du branchement) :
   - `ok=False` (`not_a_string`, `empty`, `no_tool_found`,
     `glued_suffix`) : `canonical`/`tools` **inutilisables** ;
   - `slash_suffix_expanded` : la ref `expanded=True` n'est pas un
     outil existant tant que le registre ne l'a pas validée, la ref
     citée reste utilisable ;
   - `orphan_param` : `params` utilisables, l'orphelin n'est attribué
     à aucun outil et doit être remonté, pas absorbé ;
   - `mentioned_tool_not_promoted`, `mentioned_tool_truncated`,
     `mentioned_slash_expanded` : la mention n'est pas une dépendance,
     ne jamais la promouvoir côté consommateur ;
   - `param_conflict` : première valeur gardée, désaccord à remonter ;
   - `unbalanced_parentheses`, `empty_parentheses`,
     `unbalanced_quote` : note/param concerné non fiables, `raw` fait
     foi ; `non_flat_name` : nom gardé, validation registre requise.
   Le branchement matrice/registre/MCP ajoute un **test consommateur**
   qui filtre selon cette table avant tout usage de
   `tools`/`canonical` ; sans ce test, « lot A = condition
   d'intégration » ne peut pas être déclaré fermé. Borne d'entrée du
   consommateur écrite au même endroit (proposition à valider :
   refuser un `ai_tool` de plus de 4 096 caractères avant mapping ;
   le parseur lui-même ne plafonne pas, tronquer serait perdre).
2. **`mentioned_refs` au lot B** (plus « hors lot ») : champ additif,
   tuple de `MentionedRef(name, segment_index, origin, expanded,
   truncated)`, `mentioned_tools` dérivé pour compatibilité.
   Origines distinguées et codées ainsi : `parenthesized` (alias
   voulu, aucun code — cas réel unique) ; `tail` (queue d'un segment
   à outil : démotion probable → `mentioned_tool_not_promoted`) ;
   `no_tool_segment` (segment-note intentionnel `preset propose…`,
   `existant…` : aucun code, origine enregistrée — les 8 cas réels
   cessent de noyer le signal) ; la valeur d'un paramètre
   (`note=yourcut.b_y`, relancé : mention + param aujourd'hui) n'est
   **plus** une mention — classification des tokens avant le scan des
   mentions, racine du défaut. Mention déjà promue dans `tools`
   (`a_x yourcut.a_x`) : `mentioned_ref` enregistré, aucun code,
   exclue de `mentioned_tools` (0 cas réel, diff nul). Code émis une
   fois par `(segment_index, nom, origine)` ; refs par occurrence.
3. **Mention fabriquée codée** : le développement slash d'une mention
   émet `mentioned_slash_expanded` (distinct de
   `slash_suffix_expanded` pour ne pas bloquer l'outil principal au
   filtrage), ref marquée `expanded=True` ; mention tronquée :
   `mentioned_tool_truncated`, `truncated=True` (§2). P2-8 n'est
   déclaré fermé qu'avec ces deux codes et l'attribution — plus de
   résidu présenté comme fermé.

**Tests exacts :** les 3 formes de démotion du plan + queue sans
séparateur → code, `tools` inchangé, origine `tail` ; alias
parenthésé → aucun code, origine `parenthesized` ; forme réelle
`preset propose yourcut.format_preset` en segment sans outil →
aucun code, origine `no_tool_segment` ; `note=yourcut.b_y` →
`mentioned_tools == ()`, param conservé ; `a_x yourcut.a_x` → aucun
code, `mentioned_tools == ()`, une ref ; `(alias yourcut.b_y/set)` →
`mentioned_tools == ("b_y", "b_y_set")`, `mentioned_slash_expanded`,
seconde ref `expanded=True` ; mentions répétées même segment → un
code, deux refs. Test consommateur de démonstration dans la suite du
lot A (double de filtrage selon la table, pas de code de production).

## 8. Failles secondaires — amendements

- **P1-1 orphelins en conflit** (relancé : `mode=a mode=b;
  yourcut.a_x` émet aujourd'hui un `param_conflict` alors que rien
  n'est gardé) : après correction, les deux tokens verbatim en note
  dans l'ordre, `orphan_param` par token, **aucun** `param_conflict`
  (rien n'est gardé, il n'y a pas de première valeur). Orphelin seul
  (`mode=fullscreen`, aujourd'hui catégorie `simple` par le repli
  `:333-334`) : `tools=()`, `ok=False`, `no_tool_found` +
  `orphan_param`, note `mode=fullscreen`, `params={}`, catégorie
  `invalid` (ci-dessous). Un orphelin fait passer la catégorie à
  `with_note`, jamais `with_params` : documenté.
- **P2-7 catégorie `invalid`** : `category="invalid"` si aucun outil,
  mais `categories=("invalid", *catégories_de_forme)` — l'information
  de forme n'est plus effacée (`texte; autre` →
  `("invalid", "semicolon", "with_note")`) ; vide/non-chaîne →
  `("invalid",)`. Un `glued_suffix` garde sa catégorie de forme et
  reçoit `invalid` dans `categories` : le filtre documenté est
  `ok`, et `invalid in categories` couvre tous les `ok=False` —
  la limite que la QA reprochait à `with_note` ne se déplace pas.
- **`segment_index` défini** (lot A) : rang parmi **tous les segments
  non vides** après `_split_top_level` (les segments vides sont
  filtrés : `a_x;; b_y` → indices 0 et 1, aucun trou) ;
  `note libre; yourcut.a_x; yourcut.b_y` → refs d'indices 1 et 2.
  Une seule numérotation partagée : refs, notes, orphelins, mentions.
- **`map_many`** (relancé : `map_many({"yourcut.a_x": 1})` mappe les
  clés en silence, un `set` perd l'ordre) : refuse `str`, `bytes`,
  `Mapping`, `set`/`frozenset` et non-itérable par `TypeError`
  explicite nommant le type ; accepte liste/tuple/générateur
  (consommé une fois, documenté) ; un itérable qui lève en cours de
  route propage (erreur de programmation) ; « ne lève jamais » vaut
  pour `map_ai_tool` et les **éléments**, pas le conteneur.
- **Tests du plan durcis** : plus d'assertions « note contient » là
  où le contrat promet un ordre ou un compte — notes et messages
  épinglés exactement (§1–§7). L'invariant « tout token
  `clé=valeur` retrouvé » reçoit un oracle **indépendant** : liste
  synthétique de formes avec tokens attendus écrits à la main dans le
  test, jamais la regex de l'implémentation ; et il est reformulé
  exactement : tout token est dans `params`, verbatim en note, ou sa
  clé et sa valeur rejetée sont dans un message de conflit (le token
  littéral `kind=image` n'y est pas, la valeur `'image'` oui).
- **Codes en constantes exportées** dès le lot qui les introduit,
  dans `__init__.py` (le consommateur ne recopie plus de chaînes,
  risque de typo silencieuse), table des codes dans la doc le même
  lot (§6). Codes nouveaux au total : `orphan_param`,
  `slash_suffix_expanded`, `glued_suffix`, `mentioned_tool_not_promoted`,
  `mentioned_tool_truncated`, `mentioned_slash_expanded`,
  `empty_parentheses`, `unbalanced_quote` (+ existants).
- **Messages d'issue** : nomment clé/outil/`segment_index`, valeurs
  quotées plafonnées à 80 caractères, jamais le segment brut entier
  (le message actuel `unbalanced_parentheses` recopie le segment :
  amendé) — le texte libre des rapports ne part pas en clair dans
  les logs du futur branchement MCP.
- **Performance** : dédup `tools` en ensemble `seen` (P2-13
  inchangé) ; `repr`/`deepcopy` bornés par le §5 ; balayage quotes
  borné par le §4 ; pas de plafond de longueur dans le parseur,
  borne d'entrée du consommateur écrite au §7.

## Ordre amendé et acceptation

1. **Gate 0 (Q6)** : baseline committée (ou contraire assumé par
   écrit), snapshot 1320 d'avant capturé, formaté, hashé ; décisions
   Q1–Q7 portées dans le plan d'origine par son propriétaire.
2. **Lot A — P1** : P1-1 (orphelins §8), P1-2, P1-3 amendé (§2,
   `expanded` + `segment_index` + helper `_expand_slash`), P1-4 +
   grammaire numérique (§4–§5), constantes de codes du lot, contrat
   consommateur et doc du lot (§6–§7). Sortie : reproductions P1
   inversées, 13 tests existants verts, diff 1320 = `slash_suffix_expanded`
   ×5 + nouveaux champs, ordre inter-segments correct (intra non
   garanti, dit), mentions tronquées/développées encore silencieuses
   **déclarées résidu jusqu'au lot B** — les mentions sont
   inutilisables par le consommateur d'ici là (§7).
3. **Lot B — P2 contrat** : P2-6/P2-8 fusionnés en `mentioned_refs`
   (§7), P2-7 amendé (§8), P2-9 remplacé (§1), P2-10 quotes/clés/bool
   (§4). Sortie : diff 1320 = `mentioned_refs` nouveau, 0 code nouveau
   sur le corpus, aucun `canonical`/`tools`/`params`/`category` réel
   modifié.
4. **Lot C — P2 fidélité/API** : P2-5 refactor à spans (§3),
   P2-11 déjà fait en A (reste la doc du contrat de comptage),
   P2-12 copie bornée + `map_many` (§5, §8), P2-13, alignement
   documentaire final, fixtures seulement si une note change.
   Sortie : notes réelles réordonnées listées une à une.
5. Chaque lot : un seul commit logique sur la baseline, rapport avec
   preuves (sortie de suite, commande et diff snapshot 1320), aucun
   JSON `agents/` touché. Lots B et C fusionnables si l'intégrateur
   préfère ; gate 0 et lot A restent séparés.

## Non vérifié (explicitement)

- Comportement du consommateur final (matrice/registre/MCP) :
  toujours non intégré ; l'efficacité du « signaler plutôt que
  deviner » ne sera prouvée qu'au branchement, avec le test
  consommateur du §7 — le contrat est écrit et testé en double dès
  le lot A, pas prouvé en production.
- Validation des 1154 outils distincts (dont les 5 développés slash
  et les 9 mentions) contre le registre des outils existants/
  renommés : hors périmètre assumé, inchangé ; c'est le registre qui
  tranchera les refs `expanded`.
- Le snapshot de preuve du §6 a été généré en `/tmp` sur l'état
  disque du 2026-12-21, pas conservé dans le dépôt ; à régénérer au
  gate 0 sur l'état committé. Numéros de ligne valables pour cet
  état (fichiers non suivis par git), à re-vérifier si le code bouge
  avant la baseline.
- Aucune des corrections ci-dessus n'est implémentée par cette
  tâche : ce fichier est le plan amendé, pas la preuve d'exécution.
