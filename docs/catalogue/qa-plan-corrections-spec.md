# QA critique — `plan-corrections-spec-normalizer.md` (critic-loop)

- **Date** : 2026-12-21. **Zone exclusive de cette tâche** : ce fichier
  seul. Aucun spec, aucun code, aucun test, aucun plan modifié ; aucun
  commit.
- **Lecture croisée** : `plan-corrections-spec-normalizer.md`,
  `qa-spec-normalizer.md`, `plan-spec-v1.md`,
  `spec-normalizer-prototype.md`, et le code
  `yourcut/catalogue/spec_normalizer/normalizer.py` (494 l.).
  Skill `critic-loop` : passe adversariale exactitude / cas limites /
  sécurité / performance / cohérence, puis « qu'est-ce qui ferait
  échouer ceci chez l'utilisateur, sur ses données réelles ? ».
- **Preuves exécutées pour cette QA** (lecture seule,
  `PYTHONDONTWRITEBYTECODE=1`, sondes jetables rien conservé) : suite
  relancée `Ran 24 tests … OK` ; balayage des 149 spec réels avec
  compteurs par type et par emplacement ; sondes d'idempotence sur les
  formes annotée / libellé seul / segment numérique ; simulation du
  tri et de la déduplication proposés sur les sorties réelles.

## Verdict

**Conditionnel — la direction est bonne, le plan n'est pas
implémentable tel quel.** Porte de décision D0, comptabilité des clés
consommées, hybride du §2 et lots prouvés sont la bonne forme, et la
plupart des arbitrages tiennent face aux données. Restent **6
bloquants à amender avant le lot concerné**, dont trois sont des
promesses du plan déjà fausses sur les données réelles ou sur sa
propre sortie : (1) la cohérence `ai_tool_raw` du §3.1 combinée au
§2.6 casse l'idempotence des noms annotés (agent_051), du segment
numérique (agent_039) et du libellé seul ; (2) les types prescrits
pour `constraints` d'item (§2.7/§3.1) et `module` (§3.1) rejettent
26 items et 19 fichiers réels — le balayage lot 5 « 149/149 » est
impossible sous le plan tel qu'écrit ; (3) le tri du §2.8 n'est pas
« sans diff réel » : 18 fichiers, 126 positions changent. S'y
ajoutent : (4) `extra.features_sans_outil` n'a pas de forme définie
pour deux features sans outil ni pour un fichier partiellement migré ;
(5) la sémantique `null` du §3.2 se contredit entre §1.1, §2.4 et la
liste des conteneurs ; (6) la gouvernance de preuve (lot 1 avant D0,
alternatives D0–D5 sans mise à jour des compteurs, inventaire
d'alias partiel au lot 0, commande de balayage renvoyée en P3)
laisse la récidive possible par exactement le mécanisme que le §0
veut fermer. Aucun bloquant n'exige de refaire le plan : amendements
ciblés au §7.

## 1. Vérifié correct (passe exactitude)

- **P1-1 et cause racine** : les 6 sondes QA, la chaîne `if/elif` sur
  la forme et l'exclusion des trois clés des métadonnées sont
  conformes au code relu ; « clé présente ⇒ consommée, préservée ou
  rejetée », erreur explicite plutôt que routage `extra` d'une clé
  connue mal formée, et garde `feature` booléen sont les bonnes
  corrections. L'audit `bool ⊂ int` est exact : seul autre cas,
  `schema_version`.
- **Arbitrages §2 mesurés justes** : `description_fr` = 44 items
  (26 sous `tools[]`, 18 sous `features[]/ai_tool` — les deux passent
  par `_normalize_tool`, donc « outil » couvre bien les 44), **aucune
  co-présence** réelle avec `label_fr`/`feature_name`/`feature`, tous
  `str` : le compteur « 44 → `label_fr` sans conflit » tient.
  `parameters: null` 105, `security` dict 1 fichier, `sans_nom` 2,
  outils 1151, noms canoniques 1149 : reproduits.
- **Déduplication §2.9 : le compteur « inconnu » est déjà mesurable.**
  Doublons strictement identiques dans les sorties actuelles : **0**.
  Simulation post-alignement (`description_fr → label_fr`, marqueur
  `a_trancher` sur les 2 `name: null`) : toujours **0**. Le plan peut
  donc verrouiller « 1151 inchangés » au lieu de renvoyer la mesure
  au lot 5 — et doit trancher le principe (cf. §6.3), pas le compte.
- **Types §3.1 compatibles avec le réel, sauf §3 ci-dessous** :
  `notes`/`unverified` éléments tous `str` (61/24), `skills` sans
  doublon (0 fichier), `feature_id` minimum réel 1, `label_fr`/
  `description`/`approval`/`engine`/`status`/`ai_tool_raw` déjà
  `str|null` partout, aucune chaîne vide, profondeur maximale réelle
  11 (la limite 100 du §3.4 est confortable).
- **Choix sains** : D0 bloquant pour le lot 2 et interdit
  `--apply`/validateur avant clôture P1 ; `name: null` marqué plutôt
  que forme brute dans `name` ; collision `extra` à valeurs égales
  acceptée ; `tests: null` et provenance agent_045 ; profondeur
  itérative plutôt que `RecursionError` brute ; non-vérifié explicite
  (MCP, applicateur, décisions humaines).

## 2. Bloquant 1 — `ai_tool_raw` (§3.1) + sans candidat (§2.6) cassent l'idempotence

C'est le bloquant principal : deux prescriptions individuellement
raisonnables se composent en rejet de la propre sortie v1.

- §3.1 : « si `ai_tool_raw` présent et différent de tous les
  candidats `name`/`tool`/`ai_tool`, conflit explicite ».
- §2.6 : « item sans aucun candidat nom = `SpecError` ».
- Or la sortie v1 de trois formes réelles ou prescrites n'a plus le
  candidat d'origine. Sondé sur le code actuel (idempotent
  aujourd'hui, `out == normalize(out)` dans les trois cas) :

| Forme | Sortie v1 | 2e passage sous §2.6+§3.1 |
|---|---|---|
| Annotée agent_051 (8 items réels) | `name: yourcut.color_update`, `ai_tool_raw: "yourcut.color_update sections.wheels (propose)"` | candidat unique = `name` canonique ≠ `ai_tool_raw` → **conflit** |
| Segment numérique agent_039 (2 items) | `name: null`, `ai_tool_raw: "yourcut.animation.2d"`, marqueur `a_trancher` | aucun candidat (`name: null` = absent) → **SpecError** §2.6, ou conflit §3.1 par vacuité |
| Libellé seul (marqueur étendu §2.1) | `name: null`, `label_fr` = libellé, `ai_tool_raw` = libellé | idem : aucun candidat → **SpecError** |

Le balayage lot 5 (idempotence 149/149) le détecterait — après les
lots 2 et 3, en forçant l'implémenteur à inventer l'exception que le
plan n'écrit pas, exactement le mode de divergence du P1-2. À écrire
au lot 0, avant le lot 2 : `ai_tool_raw` est cohérent s'il est égal à
un candidat, **ou** si son extraction (§3.3 annoté) donne `name`,
**ou** s'il égale `label_fr`, **ou** si l'item porte le marqueur
`a_trancher` avec `name: null` ; conflit sinon. Et §2.6 doit définir
« candidat » en incluant l'item v1 à `ai_tool_raw` seul marqué —
sinon le §2.1 (marqueur étendu au libellé seul) produit une sortie
que le §2.6 interdit. Tests d'idempotence nommés par forme (annotée,
segment numérique, libellé seul, `name: null` marqué relu) dès le
lot 2, pas seulement au balayage. Même famille, non tranchée : deux
candidats annotés à notes identiques mais séparateurs différents
(espace vs tabulation, §3.3) — `ai_tool_raw` retenu dépend de l'ordre
d'itération `name`/`tool`/`ai_tool`, choix silencieux à documenter
ou à mettre en conflit.

## 3. Bloquant 2 — `constraints` d'item et `module` : les types prescrits rejettent le réel

Le plan adopte les types de `plan-spec-v1.md` sans les confronter aux
valeurs réelles ; deux champs contredisent le schéma, et aucun
compteur du §2/§6 ne le signale.

- **`constraints` d'item `liste | dict | null`** (§2.7, §3.1) :
  mesuré **26 items réels en `str`** (9 `contraintes` sous
  `features[]/ai_tool`, 9 `constraints` sous `tools[]`, 8
  `contraintes` sous `outils` agent_036 ; le reste : 157 listes,
  968 `null`, 0 dict). Sous le plan, le lot 3 rejette ces 26 items
  et le lot 5 ne peut pas atteindre 149/149. Options à trancher en
  D0-bis : `str → [str]` (comme `rules`/`security`, préservation du
  contenu, type uniformisé), ou type préservé `liste | dict | str |
  null` inscrit au §2.2 amendé. Le plan doit aussi dire pourquoi la
  racine (`constraints` liste/dict, `str` déjà rejeté aujourd'hui,
  0 cas réel) et l'item divergeraient ou non.
- **`module` nom de fichier seul, rejet de `/`** (§3.1) : mesuré
  35 modules réels, dont **19 contiennent `/`** (chemins du type
  `yourcut/catalogue/agent_009/media_import_logic.py`), 6 annotés
  avec espaces/parenthèses, 12 seulement en `nom.py` nu. Le rejet
  prescrit casse 19 fichiers réels ; l'extraction du nom de fichier
  perdrait le chemin et l'annotation, contre « rien n'est jeté »,
  sauf routage de l'original en `extra.module_raw` — non prévu.
  `plan-spec-v1.md` §2.1 (« nom de fichier seul ») est lui-même
  contredit par les données : c'est un 14e point de réconciliation,
  absent du tableau QA et du §2. À trancher : `module` verbatim
  `str|null` + avertissement validateur (le risque chemin du §3.1
  est alors assumé et documenté, le normaliseur n'ouvrant rien), ou
  normalisation avec préservation. Dans les deux cas, compteurs §6
  et test de conformité à écrire ; la règle anti-`..` par
  sous-chaîne rejetterait aussi un hypothétique `a..b.py` — si
  rejet il y a, le définir par segment, avec alphabet complet
  (NUL, `:`, espaces, chaîne vide déjà prévu).

## 4. Bloquant 3 — le tri §2.8 change 18 fichiers réels, et sa clé n'est pas définie pour `name: null`

- « Réel déjà trié 149/149, aucun diff réel » (§2.8, repris §6
  « tri sans diff ») est **faux pour le tri complet prescrit**
  (`feature_id`, puis `name`, puis `ai_tool_raw`, puis index). La QA
  d'origine n'avait mesuré que `feature_id` croissant. Simulation
  sur les 149 sorties : **18 fichiers changent d'ordre, 126
  positions** (ex. agent_004 : `shortcuts_list` avant
  `shortcuts_set` à `feature_id` 27 égal, ordre source ≠ ordre
  alphabétique). Ce n'est pas un défaut du tri — un diff de
  migration assumé et journalisé est défendable — mais le plan le
  vend comme gratuit et le §6 en fait un critère d'arrêt
  (« divergence de compteur = arrêt ») : tel quel, le lot 5
  s'arrêtera sur un écart que le plan a lui-même prescrit.
  Alternative moins chère à chiffrer en D0 : tri stable sur
  `feature_id` seul (`null` en dernier), ordre source préservé à
  égalité — diff réel alors effectivement nul, déterminisme assuré
  par la stabilité. Si le tri complet est retenu : compteurs
  attendus réécrits (18 fichiers / 126 positions) et journal
  applicateur mentionné comme pour la déduplication.
- **Clé de tri incomplète** : `name` peut être `null` (§2.1) ; une
  clé tuple `(…, name, …)` compare `None` et `str` dès que deux
  items de même `feature_id` (ou tous deux `null`) coexistent dont
  un sans nom → `TypeError` brute, pas `SpecError`. Écrire la clé
  null-safe et la place de `name: null` dans l'ordre (avant/après
  les noms canoniques), avec test.
- **`feature_ids` « ordre source avant tri »** : l'ordre source
  n'est pas défini quand `tools` et `features` coexistent — cas
  réel : agent_018 porte les deux, union silencieuse actuelle que
  ni le tableau §2 ni les points hors tableau du §0 n'inscrivent
  dans la référence. Idem pour l'interleaving ids explicites /
  ids nus de `features[]` / ids d'outils (ordre actuel du code :
  explicites, puis nus, puis outils). À inscrire au lot 0 : union
  `tools`+`features` sanctionnée ou conflit, et ordre exact de
  collecte — sinon le test de conformité §2.3 de plan-spec-v1
  (« ordre de la slice ») reste intestable, le normaliseur ne
  connaissant pas la slice.

## 5. Bloquants 4 et 5 — forme de `features_sans_outil`, sémantique `null`

### 5.1 `extra.features_sans_outil` (§1.3, §2.5)

« Router via `_put_extra` » ne définit pas la forme : valeur liste
d'items verbatim, supposée. Deux features sans outil dans un même
fichier → second `_put_extra` sur la même clé → conflit (ou, après
§2.10, conflit sauf listes profondément égales, ce qu'elles ne
seront pas). Fichier partiellement migré portant déjà
`extra.features_sans_outil: [...]` plus une feature sans outil →
même collision. À définir : accumulation en liste dans l'ordre
source, fusion avec la liste préexistante (append ? dédup des items
strictement égaux pour l'idempotence d'une reprise ?), type exigé
de la valeur préexistante (non-liste = `SpecError`), et tests :
deux sans-outil, reprise partielle, idempotence. Asymétrie à
assumer ou fermer : un item `tools[{}]` sans candidat est rejeté
(§2.6) là où la feature équivalente est préservée verbatim — un
producteur futur qui émet l'outil vide côté `tools` perd le fichier
entier, pas seulement l'item.

### 5.2 `null` : trois règles qui se contredisent

- §1.1 : présence de la clé compte, `null` compris, dans une
  feature — `ai_tool: null` seul = forme non admise = `SpecError`
  (aujourd'hui : item sans outil, sondé). §3.2 : conteneur `null`
  = absent, étendu à `features`. Donc `tools: null` à la racine =
  absent (sondé : accepté avec `features`), mais `tools: null`
  dans une feature = erreur. Peut-être voulu ; ce n'est pas la
  « règle unique écrite » annoncée.
- §2.4 : `description_fr` type non-`str` = `SpecError`, donc
  `description_fr: null` = erreur (aujourd'hui : préservé en
  `extra`, sondé) ; mais §3.2 range les alias de label parmi les
  exceptions « `null` = absent » — `label_fr: null` +
  `description_fr: "…"` et `description_fr: null` +
  `label_fr: "…"` ne sont pas tranchés, alors que la co-présence
  est dite conflit au §2.4.
- Liste des conteneurs §3.2 incomplète : `extra: null` (aujourd'hui
  `SpecError`, sondé), `skill: null` + `skill2` (aujourd'hui
  `SpecError` liste de str, sondé), `skills_lus: null`,
  `domain: null` + `domaine`, `tests`/`module`/`parameters: null`
  (déjà sémantiques) n'y figurent pas. La table hostile du §1.4 est
  censée couvrir « chaque clé connue », mais sans inventaire généré
  depuis `_ROOT_KNOWN`/`_TOOL_KNOWN` comparé à la table, la
  couverture repose sur la vigilance — le mécanisme que le §0
  déclare insuffisant. Même remarque pour l'inventaire d'alias du
  lot 0 (§0) : il cite `outils`, `approbation`, `motor`,
  `feature_name` mais pas `skills_lus`/`skills_read`, `note_fr`,
  `security_notes`, `non_verifie`, `params`, `state`, `moteur`,
  `id`/`feature`, ni l'union `tools`+`features` (§4 ci-dessus) :
  la référence amendée peut encore naître incomplète.
- Retirer l'exception `approval: null` + `approval_required`
  (§3.2) va contre l'argument de reprise de migration du §2.10 :
  un fichier partiellement migré dans cette forme, accepté
  aujourd'hui, devient un conflit. À assumer explicitement avec le
  compteur réel (non mesuré dans le plan) ou à conserver comme
  exception documentée.

## 6. Bloquant 6 — gouvernance, preuves, et angles sécurité/performance

1. **Lot 1 avant D0** (§0, §4) : la table hostile du §1.4 et les
   tests §1 dépendent de D0 (`description_fr`, `security`,
   `constraints` d'item, branche sans-outil exclue mais son test
   d'idempotence est listé au §1). Démarrer le lot 1 avant D0
   garantit une table incomplète à refaire, ou des tests qui
   figent l'ancien comportement. Gate simple : lot 1 après D0,
   ou périmètre lot 1 réduit aux 6 sondes + `feature` booléen,
   table hostile déplacée après le lot 0.
2. **Alternatives D0–D5 sans branche compteurs/tests** : si D0
   renverse une ligne (ex. `security` dict conservé, `name` forme
   brute), ou D2/D3/D5 tranchent contre la recommandation, les
   compteurs §2/§6 et les tests de conformité décrits deviennent
   faux, et aucun lot ne prévoit de réécrire ce plan. Exiger, en
   sortie du lot 0, la mise à jour des compteurs attendus et de
   l'inventaire de tests selon l'arbitrage écrit. Décisions
   manquantes à ajouter au tableau §5 : `constraints` d'item `str`
   et `module` réel (§3), tri stable vs complet (§4), forme
   `features_sans_outil` (§5.1), union `tools`+`features`,
   périmètre d'entrée (JSON-like seulement ? cf. point 4).
   `agent` borné 1–150 (§3.1) fige la taille du catalogue dans une
   fonction pure sans décision listée ; `rules`/`constraints` dict
   préservés (§2.3) tranchent implicitement la décision §8.2 de
   plan-spec-v1 sans la nommer.
3. **Preuves non rejouables en l'état** : la commande exacte du
   balayage lot 5 est renvoyée au P3-1 « hors périmètre » (§7)
   alors que le §6 en fait la preuve de clôture ; sorties
   rouge/vert « jointes » et rapport de clôture n'ont aucune zone
   de fichier réservée (§4 ne réserve que code+tests et deux
   docs ; `INDEX.md` du catalogue n'est dans aucune zone) ;
   snapshot préalable (§0) sans emplacement, hash ni rétention,
   alors que plan, prototype et code sont **non suivis par git**
   (vérifié : `??`) — le premier commit de lot embarquera tout ou
   exigera un commit de base non prévu, et le rollback par snapshot
   peut écraser le travail concurrent d'un autre écrivain du même
   fichier partagé. Garde grep `isinstance(…, int)` hors `_is_int` :
   faux positifs (commentaires, chaînes) et exception non dite
   pour `type(v) is int` du §3.1. « Assertions non affaiblies »
   pour les 24 tests adaptés : aucun critère de revue du diff de
   tests n'est écrit.
4. **Périmètre d'entrée et messages** : clés `tools` dict non-`str`
   en API Python (`{1: …}`, `{True: …}` acceptés aujourd'hui,
   sondés — la regex §3.3 ne les couvre pas, et `"0"` passe la
   regex mais heurterait la borne `feature_id ≥ 1` de D4) ;
   structure cyclique acceptée aujourd'hui par `deepcopy` (sondé)
   — le contrôle de profondeur itératif du §3.4 sans détection de
   cycle bouclerait, et l'égalité profonde stricte récursionnerait.
   Écrire le contrat : valeurs JSON-like uniquement (cycles et
   clés non-`str` hors contrat, rejetés ou non garantis), ou
   gardes correspondantes. Messages d'erreur recopiant l'entrée
   (`item!r` features, `fid!r`, clé dict, `ai_tool` 045) : chaîne
   géante ou caractères de contrôle recopiés dans le journal de
   l'applicateur futur ; le §3.3 ne traite que les collisions de
   clés générées. Règle unique à ajouter : ne nommer que clé, type
   et longueur, ou tronquer.
5. **Performance** : déduplication §2.9 en comparaison profonde
   deux-à-deux = O(n²) sur 1151 items aux `parameters` arbitraires,
   plus `deepcopy` multiples et scan de profondeur ; rien de
   bloquant à l'échelle réelle (balayage actuel < 1 s), mais aucun
   budget ni pire cas n'est énoncé — à écrire comme limite assumée
   plutôt qu'à découvrir au branchement MCP. La déduplication
   elle-même, dans un normaliseur pur sans journal, est une perte
   silencieuse de multiplicité pour tout appelant hors applicateur
   (qui n'existe pas encore) : avec le compteur réel à 0 (§1), le
   plan peut soit la retirer de la v1, soit la garder en assumant
   ce prix par écrit.
6. **`reconstruct_agent_045` (§3.5)** : le point fixe
   `normalize_spec(spec) == spec` après tri §2.8 suppose les outils
   construits déjà triés — si l'ordre slice diffère de l'ordre
   trié, la reconstruction lèvera « bug interne » au lieu de trier ;
   le plan ne dit ni tri ni ordre `feature_ids` pour 045.
   `module: "text_overlays.py"` en dur est conservé sans discussion
   alors que `tests` en dur est rejeté au §2.12 pour la même raison
   (constante non dérivée des entrées) : assumer la différence
   (fonction spécifique 045, provenance `reconstructed_from`) ou
   paramétrer les deux.

## 7. Amendements demandés avant implémentation (ciblés)

1. **Lot 0** : règle de cohérence `ai_tool_raw` complète (§2),
   inventaire exhaustif alias + unions + clés générées généré
   depuis le code et confronté à la référence, décisions nouvelles
   `constraints` str / `module` / tri / `features_sans_outil` /
   périmètre JSON-like ajoutées au tableau §5, compteurs et
   inventaire de tests réécrits selon l'arbitrage D0 écrit.
2. **§2.7/§3.1** : `constraints` d'item et `module` réconciliés
   avec les 26 items `str` et les 19 chemins réels ; compteurs §6
   corrigés en conséquence ; plus aucun type prescrit sans mesure
   réelle jointe.
3. **§2.8** : choisir tri stable `feature_id` seul (diff réel nul)
   ou tri complet assumé (18 fichiers / 126 positions attendus,
   journalisés) ; clé null-safe écrite et testée ; ordre de
   collecte `feature_ids` et union `tools`+`features` inscrits.
4. **§1.3/§5** : forme liste accumulante de
   `features_sans_outil`, fusion reprise partielle, tests deux
   items + idempotence ; asymétrie `tools[{}]` assumée ou fermée.
5. **§3.2** : table `null` exhaustive champ par champ (présence,
   valeur, co-présence) couvrant `extra`, `skill`, alias de label
   dont `description_fr`, feature vs racine ; table hostile §1.4
   vérifiée par inventaire automatique des clés connues.
6. **Processus** : lot 1 gaté par D0 ou réduit aux 6 sondes ;
   commande de balayage exacte et zone du rapport de clôture dans
   le plan (pas en P3) ; snapshot localisé/hashé et commit de base
   ou équivalent avant les lots, fichiers étant non suivis ;
   contrat d'entrée JSON-like, messages sans recopie non bornée,
   budget performance énoncé ; tri et `module` de
   `reconstruct_agent_045` écrits.

## 8. Non vérifié par cette QA (explicitement)

- Aucun spec, code, test ou plan modifié ; aucun commit. Sondes
  jetables en lecture seule, sorties citées telles quelles ; suite
  du paquet relancée (24/24 OK), pas la suite complète YourCut.
- Reconstruction 045 depuis slice+rapport réels non relancée ici
  (déjà prouvée par la QA d'origine) ; critiques du §6.6 lues dans
  le code et le plan, non sondées sur sources divergentes.
- Existence des 1149 noms canoniques dans le MCP, applicateur/
  manifeste/rollback, `p1_connexion/spec.json`, décisions humaines
  `animation_2d/3d` et promotion des clés `extra` : hors périmètre,
  inchangés. Les arbitrages D0–D5 et les décisions nouvelles du §7
  restent au coordinateur/Nlox : cette QA en montre le prix mesuré,
  elle ne les tranche pas.
