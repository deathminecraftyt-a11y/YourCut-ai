# Plan de corrections — QA de `plan-corrections-qa-ai-tool-96.md` (G1–G7)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun JSON modifié, aucun plan modifié, aucun commit.** Lecture :
`qa-plan-corrections-qa-ai.md` (verdict : plan sain, non applicable tel
quel, G1–G7), `plan-corrections-qa-ai-tool-96.md` (F1–F8) et
`plan-ai-tool-96.md`, revérifiés en lecture seule contre les 150
rapports `docs/catalogue/agents/agent-*.json` et `build_matrix.py`.
Méthode (root-cause-debugger) : reproduction, hypothèses éliminées,
cause racine, correction exacte à appliquer **par le propriétaire dans
son fichier**, preuve de fermeture, non-régression. Rien ici ne change
les comptes (96 lignes, 143 appels, 90 noms, 11 `alias_incomplet`), ne
tranche P0-7/P1-9/P1-11 et ne débloque l'étape 2.

Recomptage exécuté ici (regex syntaxique du plan §1,
`^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$`) : 1320 lignes,
1224 canoniques, 96 non canoniques, **361 canoniques non plats** ;
empreintes reproduites à l'identique (`243e8910…c3e5` pour les 96,
`5d3426d6…68f` pour les 1320, `ensure_ascii=False`) ;
`agent-094.json` existe, `agent-94.json` non ; ids 713–721 =
`yourcut.library.<nom>` et 722–725 = `yourcut.library.<nom>.list`,
tous canoniques non plats ; `build_matrix.py` rend `ai_tool` seul avec
`|` → `/` et `\n` → espace.

## Vue d'ensemble

| # | Défaut (QA) | Cause racine | Propriétaire | Ferme quand |
|---|---|---|---|---|
| G1 | Exemple F1 `agent-94` inexistant | Liste d'exemple réécrite de mémoire, pas copiée de la liste vérifiée | Plan corrections F1 | Exemple = `agent-094`, contrôle des 19 noms par script |
| G2 | Non-régression F2 « 15 non plats / 1320 » fausse (réel 375) | Périmètre du contrôle plus large que le périmètre mesuré | Plan corrections F2 | Contrôle rescopé 705–712, famille 705–725 nommée |
| G3 | 3 qualificateurs sans champ (`kind` imposé, `expires_at` requis, `width,height` libres), test fragments inexécutable | Schéma F3 fermé sur les fragments, pas sur leurs qualificateurs ni sur la preuve | Plan corrections F3 + plan §2.1/§5 | Décision `kind` en note, `required_params`/`free_params`, golden des 96 |
| G4 | Id 34 double blocage, id 28 discriminant inventé dans la question | Table F4 typée par nature principale seulement | Plan corrections F4 | 34 = énumération + verbes, 28 marqué hypothèse |
| G5 | Règle des plages en tête du §4, preuve par grep | Règle placée là où le défaut a été vu, pas là où elle s'applique | Plan corrections F5 | Règle au §0, chaque plage recomputée contre les tables |
| G6 | Preuves F6/F7 par comptage, source de génération non nommée, rendu fragile | Comptage pris pour identité d'ensemble | Plan corrections F6/F7 | Ensembles d'ids comparés, golden source unique, rendu gardé, lot en séquence |
| G7 | Porte d'approbation = porte d'exécution, F8 en dernier mais « avant tout recalcul » | Fermeture écrite en une phrase, ordre hérité de F1–F8 | Plan corrections, fermeture | Portes A/B séparées, F8 en premier, sélection des 96 écrite |

Ordre d'application corrigé (remplace l'ordre du plan audité) :
**0.** F8/G7 (sérialisation + sélection des 96, avant tout recalcul) ;
**1.** F3/G3 (schéma + golden, conditionne F6) ; **2.** F1/G1, F2/G2,
F4/G4, F5/G5, F6/G6 (texte, un seul propriétaire, un seul diff par
fichier) ; **3.** F7/G6 (texte + lot `build_matrix.py` inscrit en
séquence §6 du plan, exécuté à la passe seulement). Porte A
(approbation) après 0–3 en texte ; porte B (exécution) à la passe,
preuves dry-run/matrice vertes. Aucune correction n'attend l'étape 2,
aucune ne la débloque.

## G1 — Exemple F1 : `agent-094`, et plus d'exemple de mémoire

**Reproduction.** Le plan de corrections F1 propose « agent-003,
agent-004, agent-90, **agent-94**… » ; sur disque, `agent-094.json`
existe, `agent-94.json` non (vérifié ici). Hypothèse « coquille sans
effet » éliminée : c'est la faille F1 en sens inverse — l'exemple est
le texte qu'un propriétaire copie, et il dé-padderait un nom correct.

**Cause racine.** La liste d'exemple a été réécrite à la main au lieu
d'être copiée de la liste des 19 noms vérifiés.

**Correction** (propriétaire du plan de corrections, F1) : exemple
corrigé en « agent-003, agent-004, agent-90, agent-094… », et règle
ajoutée : tout nom de fichier cité en exemple dans le plan de
corrections est copié depuis la sortie du contrôle, jamais retapé.
La preuve F1 est resserrée : extraction scriptée de **tous** les noms
`agent-*` cités au §0 du plan (pas un `ls` relu à l'œil), chacun
résolu sur disque, ensemble comparé aux 19 fichiers porteurs des 96
lignes recomputés depuis les rapports ; écart dans un sens ou l'autre
= échec. Les mentions « après renommage » sont exclues par marqueur
explicite dans le texte, pas par jugement du relecteur.

- **Preuve** : diff F1 appliqué, sortie du contrôle jointe (19/19,
  aucun nom cité absent, aucun porteur omis).
- **Non-régression** : le contrôle §5 « avant » du plan échoue si un
  fichier cité par les tables §3 est absent ; il couvre désormais
  aussi les noms cités au §0.

## G2 — F2 : rescopage du contrôle, famille bibliothèque 705–725

**Reproduction.** Recomptage ici : 361 lignes syntaxiquement
canoniques portent un nom non plat (`yourcut.library.illustrations`
id 713, `yourcut.effect.*`, `yourcut.publish.*`…), dont l'id 707.
Après la passe étape 1, les appels non plats des 1320 vaudront
361 + 14 = **375**, pas 15. Le contrôle F2 tel qu'écrit (« les noms
non plats des 1320 après passe = exactement les 15 appels
bibliothèque ») échouera donc sur une passe correcte — le défaut que
F7 reprochait au §5 d'origine.

**Cause racine.** Le contrôle a été scopé sur les 1320 alors que la
mesure (14 + 707) ne portait que sur la famille du mapping.

**Correction** (propriétaire du plan de corrections, F2, non-régression
réécrite) : « sur les ids 705–712, les appels non plats après passe =
15 (14 expansés + 707), aucun autre dans cette plage ; hors de cette
plage, les 360 autres canoniques non plats préexistants sont inchangés
par la passe (compte avant = compte après, par id) ». Et le texte F2
dit explicitement que 705–712 est la famille **du mapping**, pas la
famille bibliothèque entière : les ids 713–721
(`yourcut.library.<nom>`) et 722–725 (`yourcut.library.<nom>.list`),
canoniques non plats, appartiennent à la même famille sémantique et
relèvent de la conception étape 2 au même titre que 707 ; l'étape 1
ne les touche pas au-delà de l'enrichissement des 1320. Sans cette
phrase, G2 recrée l'orphelin de F2 un cran plus loin (713–725 conçus
sans 705–712, ou l'inverse).

- **Preuve** : §2.2 et §4.3.3 du plan distinguent 7/14 (dans les 96),
  8/15 (famille du mapping 705–712) et 713–725 (même famille, hors
  mapping) ; contrôle §5 rescopé comme ci-dessus.
- **Non-régression** : à la passe, diff des noms non plats par id =
  exactement les 14 appels expansés ; tout autre changement de
  platitude, dans un sens ou l'autre, fait échouer le dry-run.
  L'étape 2 ne peut pas clore la famille bibliothèque (705–725) avec
  un membre encore non plat sans décision écrite.

## G3 — F3 : qualificateurs, décision `kind`, golden des 96

**Reproduction.** Trois qualificateurs des tables n'ont pas de champ
dans le schéma F3 : (a) `kind=plugin` (id 1319) et `kind=template`
(id 1320), « imposé registre », absents du raw ; (b) `expires_at`
**obligatoire** (id 1077, « param_name requis ») ; (c) `width,height`
**libres** (id 824, sur le 2e appel `render_create`). Et le test F3
« tout fragment du raw est classé » n'a pas de tokenisation définie :
séparateurs, `lecture via` (id 29), `preset propose` (ids 820–823),
notes doubles (ids 445, 448), reste `a etendre`/`propose` (id 825)
après extraction de `outputs=["vfr/cfr"]`.

**Cause racine.** Le schéma a été fermé fragment par fragment, sans
fermer les qualificateurs portés par ces fragments, et la preuve a
été formulée comme un classifieur à inventer pendant la passe.

**Correction 3a — `kind` imposé : en `note` à l'étape 1** (décision,
pas option). `params` de l'étape 1 ne contient que ce que le raw
porte ou ce que les 13 lignes interprétées lisent ; `kind=plugin` /
`kind=template` sont des décisions registre (étape 2, arbitrage
P1-11), donc stockés en `note` verbatim « imposé registre :
kind=plugin (étape 2) » sur chacun des deux appels expansés
(list/install), jamais dans `params`, jamais dans
`interpreted_params`. Conséquence écrite : le compte §5 reste
**35 paires explicites**, sans ambiguïté 35/37 ; à l'étape 2, le
passage de la note en `params` est un diff nommé, lié à P1-11. Les
tables §3 du plan sont corrigées en ce sens (colonne paramètres :
« — (kind en note, imposé registre) »).

**Correction 3b — qualificateurs de `param_names`.** Deux champs
obligatoires ajoutés au schéma F3, sous-ensembles disjoints de
`param_names`, défaut `[]` :

```json
"required_params": ["expires_at"],
"free_params": []
```

Valeurs nominatives dans les 96 : `required_params=["expires_at"]`
id 1077 ; `free_params=["width","height"]` id 824 (2e appel) ; `[]`
partout ailleurs, y compris id 862 (`audio_codec`,
`audio_bitrate_kbps` sans qualificateur) — c'est ce qui distingue
1077 de 862 pour un consommateur structuré, et ce sur quoi F4
s'appuie (« `expires_at` requis déjà connu »). Validation : tout
élément de `required_params`/`free_params` hors `param_names`, ou
présent dans les deux, fait échouer le schéma.

**Correction 3c — golden au lieu du classifieur.** Le test « tout
fragment classé » est remplacé par un **golden nominatif des 96
`ai_tool_calls`** : pour chaque id des 96, l'objet attendu complet
(noms, `params`, `param_names`, `required_params`, `free_params`,
`interpreted_params`, `residual`, `outputs`, `note`, `relation`),
produit par le propriétaire depuis les tables §3 corrigées (F6/G6
inclus), relu contre les raws, et versionné avec le plan. Le dry-run
compare sa sortie au golden id par id ; tout écart = échec, sans
classifieur de fragments. Le golden est aussi la source unique de G6
(tables et champ en dérivent). Contrôles nominatifs conservés en plus
du golden : 444 `residual="hue/sat"`, 445 `residual="luma"`, 825
`outputs=["vfr/cfr"]`, 1077/824 qualificateurs ci-dessus, 1319/1320
`kind` en note et absent de `params`.

**Correction 3d — défauts et inclusions, pour les 1320.** Les valeurs
par défaut obligatoires (`params={}`, `param_names=[]`,
`required_params=[]`, `free_params=[]`, `interpreted_params=[]`,
`residual=null`, `outputs=[]`, `note=null`, `relation=null`)
s'appliquent aussi aux 1224 appels canoniques enrichis, pas seulement
aux 96 ; un appel sans un de ces champs fait échouer la validation.
Inclusions validées : `interpreted_params ⊆ clés de params`,
`required_params ∪ free_params ⊆ param_names`, disjonction des deux.

- **Preuve** : schéma §2.1 réécrit (3a–3d), golden des 96 joint au
  plan, dry-run vert contre le golden, contrôles nominatifs verts.
- **Non-régression** : second passage idempotent (catégorie
  `canonique`, appels identiques, diff vide, golden inchangé) ; toute
  modification du golden exige la même relecture que les tables.

## G4 — F4 : id 34 double blocage, id 28 hypothèse marquée

**Reproduction.** Table F4 : id 34 classé « extension d'énumération »
alors que `project_lock/unlock` porte aussi des verbes hors liste ;
id 28, la question « ou les deux selon présence d'id ? » introduit un
discriminant absent du raw (`profile_list / profile_upsert
(proposes)`).

**Cause racine.** Chaque ligne a reçu une seule nature de blocage, la
principale ; les blocages secondaires et les hypothèses des questions
n'ont pas été typés.

**Correction** (propriétaire du plan de corrections, table F4, deux
lignes réécrites, le reste inchangé) :

| Id | Nature du blocage | Question humaine exacte |
|---|---|---|
| 28 | Verbe ambigu (`upsert`) | `profile_create`, `profile_update`, ou les deux ? — le discriminant « selon présence d'id » est une **hypothèse de la question**, absent du raw : à confirmer, pas une donnée d'origine (ou `ui_only`) |
| 34 | Extension d'énumération **et** verbes hors liste | Étendre `resource_type` à `project` **et** confirmer le renommage en `collab_lock_acquire/release`, ou verrou local `ui_only` ? La valeur est connue ; répondre à la seule énumération ne suffit pas |

- **Preuve** : table F4 réécrite ; aucune ligne ne présente une
  hypothèse comme une donnée du raw.
- **Non-régression** : à l'étape 2, une ligne ne sort
  d'`alias_incomplet` que si la réponse couvre **toutes** les natures
  écrites (34 : énumération et renommage ; 553 : `phase` et
  `target_type`) ; le contrôle « toujours bloqués » compte 11 lignes
  jusqu'à résolution nominative complète.

## G5 — F5 : règle des plages au §0, preuve par recomputation

**Reproduction.** La règle F5 (« en tête du §4 ») ne couvre pas les
plages du §2.1 (`preset_id … ids 801–809`, `ids 819–823`,
`ids 441–445`). Plages du plan vérifiées par la QA : 1–1320, 18–24,
27–30, 342–343, 441–445, 441–448, 705–712, 784–791, 819–823,
820–823, 854–862, 1319–1320 (contiguës, correctes), 801–809 (à
énumérer, F5). Un grep des plages ne prouve pas leur contiguïté
sémantique.

**Cause racine.** Règle placée au §4, là où le défaut a été constaté,
alors que les plages vivent dans tout le plan ; preuve par présence
textuelle au lieu de recomputation.

**Correction** (propriétaire du plan de corrections F5, appliquée au
plan) : la règle (« une plage `a–b` désigne tous les ids de a à b
inclus ; une liste non contiguë s'énumère ») est écrite **en tête du
plan, au §0**, et vaut pour §2.1 comme pour §4. Preuve remplacée :
chaque plage citée est recomputée contre les tables et les rapports
(ids présents, catégorie et compte annoncés reproduits depuis la
liste écrite seule) ; la sortie de cette recomputation est jointe au
diff, le grep ne sert qu'à inventorier les plages à vérifier.

- **Preuve** : règle au §0 ; tableau plage → compte recomputé joint,
  801–809 remplacée par l'énumération 801, 802, 804, 806, 808, 809.
- **Non-régression** : tout compte « ×N (ids …) » ajouté au plan doit
  se recomputer depuis la liste écrite seule ; une plage non
  recomputée bloque la porte A (G7).

## G6 — F6/F7 : ensembles comparés, source unique, rendu gardé

**Reproduction.** F6 : un grep comptant 13 marquages « (interprété) »
ne prouve pas que ce sont les 13 bonnes lignes (441–445, 448, 801,
802, 804, 806, 808, 809, 827). F7 : « `ai_tools` joints quand le champ
existe » rend une cellule vide si `ai_tools=[]` et casse si le champ
n'est pas une liste de chaînes ; « diff = 96 cellules, **plus** la
correction id 856 » laisse lire une 97e cellule alors que 856 est
l'une des 96 ; le lot `build_matrix.py` n'est pas dans la séquence
§6 du plan.

**Cause racine.** Preuves par comptage au lieu d'identité d'ensemble,
et source de génération des tables/champ jamais nommée : « le champ
fait foi, la table le reflète » est faux en pratique si le script est
généré depuis les tables.

**Correction F6** (propriétaire du plan de corrections) : la preuve
extrait l'**ensemble des ids marqués** « (interprété) » dans les
tables §3 et le compare à la liste §2.1 des 13 lignes ; égalité
d'ensembles exigée, sortie jointe au diff. Source unique nommée :
le **golden des 96 `ai_tool_calls`** (G3c) — tables §3 et champ
`interpreted_params` en dérivent tous deux ; en cas d'écart entre
table et champ, c'est le golden relu qui tranche, et l'écart est un
défaut à corriger dans le dérivé fautif, pas un choix du script.

**Correction F7** (texte du plan §2.1/§5, lot `build_matrix.py` à la
passe) : règle de rendu réécrite — la cellule « outil IA » rend
`ai_tools` joints par ` + ` **si `ai_tools` est une liste non vide de
chaînes**, sinon `ai_tool` ; l'échappement actuel est conservé sur le
résultat joint (`|` → `/`, `\n` → espace, comme `build_matrix.py`
aujourd'hui) ; le diff attendu est **exactement 96 cellules**, la
correction d'affichage id 856 étant l'une de ces 96 (le nom joint ne
contient plus de `|`), pas une 97e. Le lot `build_matrix.py` entre
dans la séquence §6 du plan avec son propriétaire et son moment
(à la passe étape 1, après dry-run vert, avant régénération de la
matrice) : la passe ne peut pas être exécutée sans lui, ni lui avant
elle.

- **Preuve** : ensembles d'ids marqués = 13 lignes §2.1, sortie
  jointe ; §2.1/§5 réécrits (rendu gardé, échappement, 96 cellules
  dont 856) ; §6 nomme le lot et son propriétaire.
- **Non-régression** : à la passe, diff matrice = 96 cellules, 42
  multi-noms recomptées, zéro autre colonne touchée ; chaque cellule
  égale le rendu gardé de la ligne JSON ; une ligne composite rendue
  par son seul premier appel, ou une cellule vide, fait échouer la
  régénération.

## G7 — Fermeture : deux portes, F8 en premier, sélection écrite

**Reproduction.** « L'étape 1 peut être approuvée quand F1–F8 sont
appliquées (un diff documentaire) » mélange approbation (texte
corrigé, relu) et exécution (dry-run F3/G3, diff matrice F7/G6, qui
n'existent qu'à la passe). L'ordre d'application liste F8 en dernier
tout en exigeant « avant tout recalcul d'empreinte », alors que la
preuve F1/G1 et tout recomptage intermédiaire peuvent déclencher ce
recalcul. Le pseudo-code F8 ne précise ni la sélection des 96 ni le
type des ids.

**Cause racine.** Fermeture écrite comme une condition unique héritée
de la liste F1–F8, sans distinguer ce qui se prouve sur texte de ce
qui se prouve à l'exécution.

**Correction** (propriétaire du plan de corrections, ordre et
fermeture réécrits) :

- **Porte A — approbation** : texte F1–F8 appliqué avec G1–G6
  ci-dessus dans `plan-ai-tool-96.md` et le plan de corrections,
  golden des 96 joint et relu, plages recomputées (G5), ensembles
  comparés (G6). Aucune preuve d'exécution n'est exigée ni prétendue
  à cette porte.
- **Porte B — exécution** : à la passe seulement, dry-run contre le
  golden vert, contrôles nominatifs et rescopés verts (G2, G3),
  diff matrice = 96 cellules (G6), idempotence prouvée. L'étape 1
  n'est « faite » qu'à la porte B ; la porte A seule n'autorise que
  la passe scriptée.
- **F8 en premier** (étape 0 de l'ordre ci-dessus), ou interdiction
  explicite de tout recalcul d'empreinte avant elle — retenir F8 en
  premier, plus simple à prouver. Sérialisation complétée par deux
  précisions : la sélection des 96 est la **regex syntaxique du §1
  appliquée aux valeurs avant migration** (pas une liste d'ids figée,
  pas l'état après passe), et les ids sont des **entiers** JSON dans
  les paires `[id, ai_tool]`. Forme neutre conservée : tableau de
  paires trié par id croissant, aucun espace, non-ASCII tels quels,
  UTF-8, pas de saut de ligne final. Valeurs inchangées
  (`243e8910…c3e5`, `5d3426d6…68f`, reproduites ici).

- **Preuve** : fermeture réécrite en deux portes dans le plan de
  corrections et reprise au §6 du plan ; hash reproduit depuis le
  seul texte F8 complété, sélection et type d'ids inclus.
- **Non-régression** : un écart de hash déclenche d'abord la
  vérification de la sérialisation **et de la sélection**, ensuite
  seulement la régénération des tables et du golden ; aucune preuve
  de porte B ne peut être citée avant la passe.

## Fermeture et non vérifié

Ferme quand : porte A franchie (F1–F8 + G1–G6 appliqués en texte,
golden joint, F8/G7 en tête) — l'étape 1 est alors approuvable et la
passe scriptée autorisée ; porte B franchie à la passe (dry-run,
matrice, idempotence) — l'étape 1 est alors faite. L'étape 2 reste
bloquée comme le plan et les deux QA le disent : 11 `alias_incomplet`
(questions typées F4/G4), arbitrages P0-7/P1-9/P1-11, famille
bibliothèque 705–725 à concevoir ensemble (G2), `kind` marketplace en
note jusqu'à P1-11 (G3a). Chaque correction s'applique dans le fichier
du propriétaire, un agent à la fois par fichier partagé ; ce plan ne
modifie ni le plan audité, ni le plan de corrections, ni les QA.

Non vérifié ici : aucune passe de migration exécutée ni simulée,
aucun JSON touché, aucun test relancé ; le golden des 96
`ai_tool_calls` (G3c) reste à produire par le propriétaire ; la
famille bibliothèque au-delà de 712 (713–725) n'a pas été auditée
ligne par ligne, seul son appartenance syntaxique (canoniques non
plats) est recomptée ; existence réelle des 71 noms non branchés,
resynchronisation des 38 branchés et vérité des statuts repris du
plan et des QA du 2026-12-21.
