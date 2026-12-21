# Plan de corrections — `spec_normalizer` (P1 pertes silencieuses / réconciliation schéma + P2)

Date : 2026-12-21. Sources lues : `docs/catalogue/qa-spec-normalizer.md`
(sondes exécutées, verdict « prototype sain sur les données réelles, pas
encore opposable comme migration v1 »), `docs/catalogue/plan-spec-v1.md`
(schéma v1 proposé), `docs/catalogue/spec-normalizer-prototype.md`
(5 écarts raisonnés vs `plan-normalisation.md` §3.3),
`yourcut/catalogue/spec_normalizer/normalizer.py` (494 l., relu en entier
pour ce plan). Méthode : skill `root-cause-debugger` — reproduction =
sondes QA déjà exécutées (reprises telles quelles, non relancées ici),
hypothèses éliminées par lecture du code, correction au premier point de
divergence, test de non-régression par faille.
**Ce document est un plan : aucun spec, aucun code, aucun test modifié ;
aucun commit.** Zone exclusive de cette mission : ce fichier seul.

## 0. Porte de décision (avant tout code d'alignement)

Le P1-2 QA n'est pas un bug d'exécution mais un défaut de gouvernance :
deux documents du même jour décrivent le schéma v1, le prototype
implémente `plan-normalisation.md` §3.3, `plan-spec-v1.md` formalise un
schéma différent sur 13 points mesurables, et aucun des deux ne
référence l'autre. Corriger le code ligne par ligne sans trancher
recréerait la divergence au prochain écart. Cause racine à corriger en
premier : **une seule source de vérité + une matrice de conformité**.

- **D0 (coordinateur, bloquant pour le lot 2)** : adopter le paquet
  hybride recommandé au §2 (prototype sur `parameters: null`,
  `constraints` d'item, `name: null` marqué ; plan-spec-v1 sur
  `security` liste, `description_fr → label_fr`, feature sans outil,
  tri, déduplication, collision `extra` à valeurs égales, agent_045),
  ou arbitrer ligne par ligne dans le tableau §2. Pas de défaut
  silencieux : sans D0 écrit, le lot 2 ne démarre pas.
- Une fois D0 tranché : amender `plan-spec-v1.md` pour qu'il devienne
  l'unique référence du schéma (y intégrer les écarts adoptés du
  prototype, y compris ceux absents du tableau QA : alias `outils`,
  `approbation`, `motor`, `feature_name`, clés `extra` générées
  `ai_tool_note`/`skills_source`/`label_from_*`/`name_from_*`/
  `feature_*`, complétion de `feature_ids` par features/outils), et
  faire pointer `spec-normalizer-prototype.md` vers lui (résout P3-4
  QA au passage). Chaque ligne du tableau §2.1/§2.2 de plan-spec-v1
  devient un test de conformité nommé (§6) : c'est le garde-fou qui
  empêche la récidive, pas la vigilance des relecteurs.
- Le lot 1 (P1-1) est indépendant de D0 sauf sa branche « feature sans
  outil » (§1.3) : il peut démarrer avant D0. Les lots 3–4 dépendent
  de D0 pour les types/bornes retenus et les champs agent_045.
- Snapshot préalable des fichiers touchés (arbre partagé, un écrivain
  par fichier, jamais `git checkout/stash`) ; zones futures au §4.
  Interdit avant clôture P1 : applicateur `--apply`, validateur écrit
  depuis l'un des deux documents non réconciliés, migration d'un seul
  spec réel.

## 1. P1-1 — Pertes silencieuses (`features[]`, `feature` booléen)

**Reproduction (QA, prouvée)** : 6 entrées synthétiques plausibles
ressortent « OK » avec perte — `ai_tool` dict + `tool`/`tools`
co-présents (le second disparaît), `tool` chaîne, `ai_tool` liste,
`tools` dict + `ai_tool` chaîne, `tools[{feature: true, …}]`
(`feature` disparaît). Impact réel aujourd'hui : nul (combinaisons
réelles strictement exclusives, mesuré QA §1) ; le risque est pour la
migration et les producteurs futurs, exactement le mode de défaillance
que le principe « rien n'est jeté » interdit.

**Cause racine** : la consommation des clés est implicite.
`_tools_from_features` (l. 268–283) est une chaîne `if/elif` sur la
*forme* de `ai_tool`/`tool`/`tools`, et les trois clés sont exclues des
métadonnées préservées (l. 264–266) : une clé présente mais dont la
forme ne matche aucune branche — ou une deuxième clé présente après la
première branche matchée — n'est ni consommée, ni routée en `extra`,
ni rejetée. Même famille pour `feature: true` : le garde l. 136
(`isinstance(int)`, vrai pour `bool` en Python) laisse passer,
`_is_int` l. 140 l'exclut des alias d'id, et `_TOOL_KNOWN` l'exclut de
l'`extra`. Hypothèses éliminées : ce n'est ni un cas réel caché (QA a
mesuré l'exclusivité), ni un choix documenté (la doc prototype annonce
« aucun contenu jeté »). Premier point de divergence : l'absence de
comptabilité « clé présente ⇒ consommée, préservée ou rejetée ».

**Correction prescrite** :

1. **Validation explicite avant dispatch** dans `_tools_from_features`,
   par item : collecter les clés présentes parmi `ai_tool`/`tool`/
   `tools` (présence de la clé, `null` compris — pas d'exception
   silencieuse) ; plus d'une présente = `SpecConflictError` nommant
   l'id de feature et les clés ; exactement une présente mais forme
   non admise = `SpecError` nommant id, clé et type reçu. Formes
   admises : `ai_tool` dict ou str (existant), `tool` dict **ou str**
   (symétrie avec `ai_tool` str et avec les candidats de
   `_normalize_tool` : router `{"tool": valeur}` au lieu de perdre),
   `tools` liste non vide (existant). `ai_tool` liste, `tools` dict,
   `tool` liste/bool/null, etc. = erreur explicite, **pas** routage
   `extra` : `extra` est le coffre des clés inconnues ; une clé connue
   mal formée routée en `extra` cacherait un outil hors de `tools[]`
   et le validateur passerait — perte sémantique silencieuse déguisée.
2. **`feature` booléen** : garde l. 136 réécrit en
   `_is_int(feature) or isinstance(feature, str)`, sinon `SpecError`
   (aligné sur `feature` float, déjà rejeté). Audit du même piège
   `bool ⊂ int` dans tout le module : `agent`, `feature_ids`,
   `features[].id`, `feature_id` passent déjà par `_is_int` (vérifié
   à la lecture) ; `schema_version` est le seul autre cas (§3.1).
   Garde grep de clôture : aucune occurrence `isinstance(…, int)`
   hors `_is_int`.
3. **Feature sans outil** (aucune des trois clés) : comportement selon
   D0/§2 — recommandé : item verbatim en `extra.features_sans_outil`
   (plan-spec-v1 §3.2), `feature_id` rejoint `feature_ids`, aucun item
   `tools` inventé. Implémentation : `_tools_from_features` retourne
   aussi les items sans outil, `normalize_spec` les route via
   `_put_extra` (collision = conflit sauf valeurs égales, §2). Cas
   réel : 0 (les 35 « sans ai_tool » portent `tools`/`tool`) — aucun
   compteur réel ne bouge.
4. **Comptabilité généralisée** (la correction de cause racine, pas
   seulement les 6 sondes) : pour chaque clé connue racine et outil,
   un test table-driven « forme hostile » prouve qu'elle est
   consommée, préservée en `extra`, ou rejetée par `SpecError` —
   jamais absorbée. Couvrir au minimum les clés à consommation
   conditionnelle relues dans le code : candidats `name`/`tool`/
   `ai_tool` (null, non-str), alias d'id, alias de label, `domains`,
   formes `skills`, `extra` d'entrée, métadonnées de feature
   (`name`/`status`/`domain`/autres). Toute nouvelle clé connue
   ajoutée à `_ROOT_KNOWN`/`_TOOL_KNOWN` sans ligne dans cette table
   = revue bloquante.

**Tests de régression** : les 6 sondes QA exactes, chacune en test
nommé, écrites **avant** le correctif et montrées rouges, puis vertes
(reproduction root-cause) ; `tool` str en feature → outil normalisé
avec métadonnées ; deux clés présentes dont une `null` → conflit ;
feature sans outil → `extra.features_sans_outil` verbatim +
idempotence au second passage ; non-régression : les 24 tests
existants verts (assertions non affaiblies, adaptations seulement
celles du §2).

## 2. P1-2 — Réconciliation prototype ↔ `plan-spec-v1.md` (13 points)

**Reproduction (QA, mesurée)** : un validateur écrit depuis
plan-spec-v1 rejetterait la sortie actuelle du normaliseur sur au
moins 105 (`parameters: null`) + 44 (`description_fr` en `extra`) +
2 (`name: null`) + 1 (`security` dict) items réels.

**Cause racine** : §0. Chaque choix du prototype est défendable
isolément ; le défaut est l'absence de réconciliation écrite. La
correction n'est donc pas « aligner le code sur le plan » en bloc,
mais arbitrer chaque point sur le principe directeur (rien n'est
jeté, échec explicite sur ambiguïté, idempotence, validateur
écrivable), puis inscrire l'arbitrage dans l'unique document de
référence et dans des tests de conformité.

**Arbitrages recommandés** (D0 peut les renverser ligne par ligne,
mais chaque ligne doit être tranchée, aucune laissée implicite) :

| # | Point | Recommandation | Raison / effet réel |
|---|---|---|---|
| 1 | `name` | **Prototype amendé** : `name: null` admis uniquement avec `ai_tool_raw` str non vide + `extra.ai_tool_note: "a_trancher"` ; plan amendé en conséquence (regex ou null-marqué, avertissement validateur) | Mettre la forme brute non canonique dans `name` (plan §3.3.5) casse l'invariant « `name` matche la regex » pour tous les consommateurs ; null-marqué est traçable et déjà l'état des 2 items agent_039. Étendre le marqueur au libellé seul sans outil extractible (aujourd'hui `name: null` sans marqueur) |
| 2 | `parameters` | **Prototype** : `null` = non spécifié, `{}` = spécifié vide / reconstruction marquée ; plan §2.2 amendé `objet \| liste \| null` | Distinction sémantique réelle, 105 items ; forcer `{}` inventerait une spécification |
| 3 | `security` | **Plan** : toujours liste ; dict source → `[dict]` | Uniformité consommateur/validateur, préservation verbatim comme élément, idempotent ; 1 fichier réel (agent_041). `rules`/`constraints` gardent le type préservé (plan §2.1, inchangé) |
| 4 | `description_fr` (outil) | **Plan** : → `label_fr`, alias de label à part entière ; co-présence avec `label_fr`/`feature_name`/`feature` str = conflit explicite, type non-str = `SpecError` | 44 items réels sortent de l'`extra` ; le test `test_cles_inconnues_verbatim` qui verrouille l'ancien routage est adapté (autre clé inconnue en fixture), justification D0 en commentaire |
| 5 | Feature sans outil | **Plan** : `extra.features_sans_outil` verbatim, pas d'item inventé (voir §1.3) | Préservation verbatim supérieure aux métadonnées éclatées ; 0 cas réel |
| 6 | `ai_tool_raw` | **Plan, par conséquence** : str toujours présente sur tout item `tools` ; item sans aucun candidat nom (dict vide, que des null) = `SpecError` explicite, pas `raw: null` | Découle de 1+5 ; ferme la dernière sortie `null` non marquée |
| 7 | `constraints` d'item | **Prototype** : clé d'item `liste \| dict \| null` ajoutée au plan §2.2 | `contraintes` dans `ai_tool` (9 cas) appartient à l'outil ; la router à la racine perdrait l'association et collisionnerait entre outils |
| 8 | Tri `tools` | **Plan** : `feature_id` croissant, `null` en dernier, puis `name` ; tie-break documenté `ai_tool_raw` puis index d'origine (stable) ; `feature_ids` collectés dans l'ordre source **avant** tri | Déterminisme des diffs ; réel déjà trié 149/149, aucun diff réel ; préserver l'ordre slice de `feature_ids` (plan §2.3) exige de ne pas le dériver après tri |
| 9 | Doublons d'outils | **Plan, borné** : déduplication des seuls items strictement identiques après normalisation (égalité profonde stricte, §3.4) ; le journal de l'applicateur signale le delta de compte (le normaliseur pur ne journalise pas, aucun marqueur `extra` qui casserait l'idempotence) | Même `feature_id` avec contenus différents = conservés (légitime, plan §3.2). Compteur réel de doublons exacts inconnu : à mesurer au lot 5 avant tout `--apply` ; si > 0, revue humaine (deux étapes identiques intentionnelles possibles) |
| 10 | Collision `extra` | **Plan** : valeurs profondément égales = accepté (idempotence d'un fichier partiellement migré), différentes = conflit ; centralisé dans `_put_extra`, donc racine + outil + métadonnées + clés générées | Le prototype est plus strict que le plan et gênerait la reprise de migration ; égalité stricte bool/int (§3.4) pour ne pas confondre `1` et `true` |
| 11 | agent_045 `extra` | **Plan** : `reconstructed: true` + `reconstructed_from: ["slices-150.json#45", "agents/agent-45.json", "text_overlays.py"]` | Provenance opposable ; adapter l'assertion d'égalité exacte du test de reconstruction |
| 12 | agent_045 `tests` | **Plan** : `null` ; retirer `"test_text_overlays.py"` en dur (l. 488) | Constante non dérivée des entrées, non documentée, brittle ; si le coordinateur veut le nom du fichier de test, il entre par un paramètre explicite et le plan est amendé — pas en dur dans une fonction pure |
| 13 | agent_045 `label_fr` | **Plan** : nom français de la slice, croisé avec le rapport ; divergence slice/rapport = `SpecConflictError`, absence côté slice = `SpecError` (pas de repli silencieux sur le rapport) | Identiques sur les données réelles (vérifié QA) ; la sonde divergente doit échouer, pas choisir |

Points hors tableau QA à inscrire dans la référence au lot 0 (sinon
ils redeviennent des écarts non documentés) : alias `outils`
(agent_036, 8 outils — sans lui ils finiraient en `extra`),
`approbation`, `motor`, `feature_name` ; `unverified` dans
l'enveloppe (déjà au plan §2.1) ; clés `extra` générées
(`ai_tool_note`, `skills_source`, `approval_required` original,
`label_from_*`, `name_from_*`, `feature_*`,
`parameters_status`) listées comme exceptions sanctionnées au
« verbatim » du plan §4 ; complétion de `feature_ids` par
features/outils (union, ordre source, dédup) vs « ordre de la
slice » — le croisement slice reste au validateur (plan §6.3), le
normaliseur ne jette aucun id.

**Tests de conformité** : un test nommé par ligne du tableau
ci-dessus + par ligne des tableaux §2.1/§2.2 amendés ; compteurs
réels attendus au balayage lot 5 : outils 1151 inchangés,
`parameters: null` 105 conservés, `description_fr` 44 → `label_fr`
(si un conflit label réel apparaît au dry-run : arrêt et rapport,
pas de contournement), `security` dict 1 → liste à 1 élément,
`sans_nom` 2 marqués `a_trancher`, tri sans diff réel.

## 3. P2 — Robustesse / validation laxiste

**Reproduction (QA, sondes exécutées)** : aucun ne touche les données
réelles ; tous contredisent un type ou une borne du schéma et
passeraient en silence dans une migration. **Cause racine commune** :
validation ad hoc champ par champ, sans table de schéma dans le code
— chaque champ ajouté ou relu oublie un contrôle. Correction de
fond : les contrôles ci-dessous sont écrits contre le tableau
§2.1/§2.2 amendé (lot 0), et la table de tests hostiles du §1.4 les
couvre champ par champ.

### 3.1 Bornes et types racine / outil

- `agent` : int 1–150 (borne plan §2.1 ; l'égalité au numéro de
  dossier reste au validateur/applicateur, le normaliseur ne connaît
  pas le dossier). `schema_version` : `type(v) is int and v == 1`
  (`true` et `1.0` rejetés — même piège bool/int que §1.2).
- `module` : str nom de fichier seul ou null — rejeter `/`, `\`,
  `..`, chemin absolu, chaîne vide. À surveiller car un lecteur
  pourrait joindre ce champ à un chemin (`"../evil.py"` accepté
  aujourd'hui).
- `notes`/`unverified` : liste de str (éléments contrôlés, pas
  seulement le conteneur) ; `skills` : liste de str (déjà) +
  déduplication ordre gardé (plan : jamais de doublon ; même
  traitement que `feature_ids`, delta journalisé par l'applicateur).
- Outil : `label_fr`, `description`, `approval`, `engine`, `status`,
  `ai_tool_raw` = str ou null (pas de verbatim typé libre :
  `approval: 1`, `status: []`, `engine: {}`, `ai_tool_raw: 123`
  rejetés) ; `parameters` = dict, liste ou null ; `constraints`
  d'item = liste, dict ou null. Énumérations `approval`/`status`
  **non** fixées ici (décision v1.1, plan §8.3) : type seulement.
- Cohérence `ai_tool_raw` : si présent en entrée et différent de
  tous les candidats `name`/`tool`/`ai_tool`, conflit explicite
  (aujourd'hui : raw conservé, candidat absorbé sans signal — même
  famille que P1-1, relevé à la lecture pour ce plan).
- `feature_id`/`feature_ids` : int strict (déjà) et ≥ 1 proposés
  (ids catalogue positifs) — à confirmer en D0, le plan ne borne pas.
- Métadonnées de feature (`name`/`status`/`domain`) : types str
  contrôlés avant routage `label_fr`/`status`/`extra.feature_domain`.

### 3.2 Alias et sémantique `null`

- `contraintes` à la racine → alias de `constraints` (lève
  l'ambiguïté du tableau plan §3.1 ; 0 cas réel) ; co-présence avec
  `constraints` = conflit. Côté item, inchangé (§2.7).
- Règle unique à écrire dans la référence : **la présence compte**
  pour les groupes d'alias (`_pick`) — co-présence = conflit même si
  l'un est `null` ; valeur unique `null` = absent (défaut du champ).
  Conséquence : retirer l'exception `approval: null` +
  `approval_required` (aujourd'hui acceptée, contraire à
  `params`/`status` et à la doc prototype). Exceptions documentées
  restantes, à lister exhaustivement : paire `skill`+`skill2`,
  libellé FR + vrai outil, clé dict = `feature_id`, candidats de nom
  et alias de label où `null` = absent (extraction, pas groupe
  d'alias ; la sortie v1 `name: null`/`label_fr: null` doit rester
  idempotente).
- Conteneurs `null` en entrée (`notes`, `rules`, `constraints`,
  `security`, `unverified`, `skills`, `feature_ids`, `tools`,
  `features`) : convention unique `null` = absent → défaut, étendue
  à `features` (aujourd'hui seul à lever) et testée champ par champ,
  ou rejet strict partout si D0 préfère — mais une seule règle,
  écrite, pas l'état actuel mixte.

### 3.3 Clés dict, nom annoté, messages

- `tools` dict : clé validée par regex stricte `^(0|[1-9][0-9]*)$`
  avant `int()` — `"01"`, `" +2 "`, `"+2"` rejetés ; `"01"` + `"1"`
  ne peuvent plus produire deux outils de même `feature_id` sans
  conflit. (JSON réel : clés propres, risque faible, correction
  triviale.)
- Nom annoté : séparateur = tout blanc (`split(None, 1)` ou regex
  `\s+`), pas seulement l'espace — `"yourcut.x\tnote"` doit extraire
  l'outil, note préservée, brut verbatim dans `ai_tool_raw`.
- Deux candidats annotés du même outil avec notes divergentes :
  conflit explicite nommant les clés et les notes (aujourd'hui :
  message générique `extra['ai_tool_note'] déjà présent`) ; notes
  identiques = dédupliquées via l'égalité §2.10. Même traitement
  pour toute collision de clé générée : le message dit quelle valeur
  diverge, pas seulement quelle clé.

### 3.4 Profondeur et égalité profonde

- `extra` imbriqué ~2000 niveaux → `RecursionError` brute
  (`copy.deepcopy`), pas `SpecError` : un applicateur qui attrape
  `SpecError` planterait sans journal propre. Correction : contrôle
  de profondeur **itératif** sur l'entrée avant toute copie, limite
  documentée (proposé : 100 niveaux, très au-dessus du réel),
  dépassement = `SpecError` avec chemin de la clé fautive. Même
  garde sur les entrées de `reconstruct_agent_045`.
- Égalité profonde stricte pour §2.9/§2.10 : helper dédié
  distinguant `bool`/`int`/`float` (`1 == True` en Python ne doit
  pas rendre deux valeurs JSON différentes « égales »), borné par la
  limite de profondeur ci-dessus.

### 3.5 `reconstruct_agent_045` hors chemin heureux

Sur les sources réelles tout est cohérent (QA §1) ; les fragilités
sont pour les entrées divergentes, même famille perte silencieuse :

- Ligne de rapport en double id : conflit explicite (aujourd'hui le
  dict `rows` l. 446 écrase, la dernière gagne). Ids slice en double
  ou `features: []` + rapport vide : `SpecError` (une reconstruction
  045 vide n'est pas une reconstruction).
- Clés manquantes / types faux (slice sans `features`, feature sans
  `id` int, ligne sans `id`/`ai_tool` str, `status` non-str) :
  `SpecError` nommée, jamais `KeyError`/`TypeError` brute. `agent`
  de slice : int strict = 45 (`45.0` rejeté).
- Skills de slice : accepter `skills: [...]` **ou** `skill`/`skill2`,
  conflit si les deux formes, types str, dédup — aujourd'hui la
  forme liste perd les skills en silence (`[]` en sortie).
- Domaine : homogénéité des `domain` de features vérifiée, croisé
  avec le `domain` du rapport s'il est présent ; divergence =
  conflit (aujourd'hui : première feature, sans contrôle).
- `label_fr` selon §2.13, `tests: null` (§2.12),
  `reconstructed_from` (§2.11), point fixe `normalize_spec` conservé
  comme garde interne (il validera aussi tri et nouveaux types).

**Tests P2** : chaque sonde QA §3 en test nommé (bornes `agent`
0/151/-1/999, `schema_version: true/1.0`, `module` dict et
`"../evil.py"`, `notes: [1, null]`, types outil, `skills` doublon,
`contraintes` racine, clés dict `"01"`/`" +2 "`/`"01"+"1"`, tabulation
annotée, notes divergentes, `approval: null` + `approval_required`,
profondeur 2000 → `SpecError` et profondeur 50 préservée,
reconstruction : doublon rapport, id absent, slice `skills: [...]`,
vide, domaine/label divergents).

## 4. Ordre d'exécution (chaque lot prouvé avant le suivant)

1. **Lot 0 — D0 + référence unique** (§0, §2) : documents seuls,
   aucun code. Gate du lot 2.
2. **Lot 1 — P1-1** (§1, sauf branche sans-outil si D0 pas encore
   tranché) : tests rouges d'abord, correctif, table hostile.
   Indépendant, plus petit diff, ferme la seule perte silencieuse
   qui soit un bug et non un choix.
3. **Lot 2 — Alignement schéma** (§2.1–2.10 + §1.3) : code + tests de
   conformité + adaptations de tests verrouillant l'ancien
   comportement (`description_fr`, `security` dict, feature sans
   outil), chacune justifiée par D0 en commentaire de test.
4. **Lot 3 — P2 types/bornes/null/clés/profondeur** (§3.1–3.4).
5. **Lot 4 — `reconstruct_agent_045`** (§2.11–2.13, §3.5).
6. **Lot 5 — Preuves** (§6) : suite complète, balayage lecture seule
   des 149 spec réels, compteurs avant/après confrontés aux
   attendus §2, hashes des spec inchangés, `agent_045/spec.json`
   toujours absent.

Zones à réserver par lot : lot 0 =
`docs/catalogue/plan-spec-v1.md` + `docs/catalogue/spec-normalizer-prototype.md` ;
lots 1–4 = `yourcut/catalogue/spec_normalizer/normalizer.py` +
`yourcut/catalogue/spec_normalizer/test_spec_normalizer.py`
(+ statut dans la doc prototype au lot 5). Aucun autre fichier ; en
particulier aucun `spec.json` réel, pas d'applicateur, pas de
validateur, pas de câblage MCP dans ce plan.

## 5. Décisions à trancher (coordinateur, avant code)

| # | Décision | Recommandation |
|---|---|---|
| D0 | Paquet hybride §2 ou arbitrage ligne par ligne ; document qui fait foi | Hybride §2 ; `plan-spec-v1.md` amendé = référence unique |
| D1 | `name: null` marqué (prototype amendé) vs forme brute + `a_trancher` (plan §3.3.5) vs alias humain `animation_2d/3d` immédiat | Null marqué ; l'alias humain reste la décision plan §8.1, indépendante |
| D2 | Déduplication des items strictement identiques (§2.9) | Oui, bornée + delta journalisé ; mesure réelle au lot 5 avant `--apply` |
| D3 | `null` conteneur = absent partout (§3.2) vs rejet strict | Absent partout, règle écrite et testée |
| D4 | Bornes `feature_id`/`feature_ids` ≥ 1, limite de profondeur 100 | Oui / 100, documentées dans la référence |
| D5 | `tests` agent_045 : `null` (plan) vs nom de fichier par paramètre explicite | `null` |

## 6. Preuves de clôture exigées

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.spec_normalizer.test_spec_normalizer -v
# attendu : 24 existants (adaptés §2, assertions non affaiblies)
# + tests §1 (6 sondes + table hostile) + conformité §2 + P2 §3,
# tous verts ; sorties rouge-avant / vert-après jointes pour P1-1
```

- Balayage **lecture seule** des 149 spec réels (script jetable, pas
  dans la suite) : 149/149 OK, idempotence 149/149, hashes SHA-256
  avant/après inchangés, `agent_045/spec.json` absent, compteurs
  confrontés aux attendus §2 (1151 outils, 1149 noms canoniques,
  2 `a_trancher`, 105 `parameters: null`, 44 `label_fr` depuis
  `description_fr`, 1 `security` liste, doublons exacts comptés et
  rapportés, tri sans diff). Toute divergence de compteur = arrêt et
  rapport, pas d'ajustement silencieux des attendus.
- Reconstruction 045 depuis slice+rapport réels : ids 388–396,
  9 outils, point fixe, `reconstructed_from` présent, `tests: null`.
- Gardes grep : `isinstance(…, int)` hors `_is_int` = 0 ;
  imports du module = `copy`/`re` seuls (logique pure préservée,
  aucune I/O ajoutée) ; `plan-spec-v1.md` référencé depuis la doc
  prototype et l'en-tête de `normalizer.py`.
- Clôture = P1-1 + P1-2 (D0 écrit, référence unique, conformité
  prouvée) + P2 §3 prouvés ci-dessus. **Ne pas en déduire** :
  autorisation de migrer (`--apply`, manifeste, sauvegarde, rollback
  = plan-spec-v1 §6–7, décision séparée), existence des 1149 noms
  dans le MCP, validateur permanent (plan §6.4, étape suivante
  écrite depuis la référence réconciliée), décisions humaines
  `animation_2d/3d` et promotion des clés `extra` récurrentes.

**Rollback** : par lot, restauration depuis le snapshot des seuls
fichiers du lot ; le prototype n'étant pas appliqué, aucun rollback
de données n'existe ni n'est nécessaire. Interdit en rollback :
réintroduire une branche de dispatch sans comptabilité des clés, ou
un écart code/référence non inscrit dans le tableau §2 « en
attendant ».

## 7. Hors périmètre (P3 QA, non traités ici)

À traiter seulement s'ils touchent les mêmes lignes que §1–§3,
sinon lot séparé : méthode de l'empreinte globale à écrire dans la
doc prototype (P3-1 — mais la commande exacte du balayage lot 5 doit
être jointe au rapport de clôture, sinon la preuve n'est pas
rejouable) ; compte « 48 clés préservées » incluant 2 clés générées,
46 d'origine (P3-2, à recalculer après §2.4 de toute façon) ;
idempotence sur formes `outils` dict / `security` dict / segment
numérique dans la suite plutôt qu'au seul balayage (P3-3, partiel :
la table hostile §1.4 et la conformité §2 couvrent l'essentiel).
Non vérifié, inchangé : existence MCP des noms canoniques,
`p1_connexion/spec.json` exclu, applicateur/manifeste/rollback.
