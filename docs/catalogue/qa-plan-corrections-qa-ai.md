# QA `plan-corrections-qa-ai-tool-96.md` — critic-loop

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun JSON modifié, aucun plan modifié, aucun commit.**
Sources relues : `plan-corrections-qa-ai-tool-96.md` (le plan de
corrections F1–F8), `qa-plan-ai-tool-96.md` (la QA d'origine) et
`plan-ai-tool-96.md` (le plan corrigé), revérifiés en lecture seule
contre les 150 rapports `docs/catalogue/agents/agent-*.json`
(recomptage scripté : 1320 lignes, 96 non canoniques, empreintes,
noms non plats) et `build_matrix.py` (rendu actuel, ligne 37).

## Verdict

**Le plan de corrections est sain dans sa structure et exact dans
presque tous ses comptes, mais pas applicable tel quel.** Trois
failles bloquent l'application par copier-coller : son exemple F1
réintroduit un nom de fichier inexistant (G1), son contrôle de
non-régression F2 est faux à l'échelle des 1320 (G2), et son schéma
F3 laisse encore trois qualificateurs de paramètres sans champ,
dont deux paramètres imposés par le registre qui contredisent la
frontière étape 1 / étape 2 (G3). G4–G7 sont des précisions de
preuve et de séquence. Aucune faille ne change les comptes du plan
d'origine (96 lignes, 143 appels, 90 noms, 11 `alias_incomplet`) ;
G3 impose en revanche une décision explicite sur le nombre de
paramètres stockés (35 explicites ou 37 avec les imposés).

## Recomptage — ce qui tient

- **F1 (diagnostic)** : les 19 fichiers et comptes par fichier se
  reproduisent (`agent-003/004/094/150`, `agent-90`, `agent-98` :
  9 chacun ; `agent-51` : 8 ; `agent-081` : 7 ; `agent-115`,
  `agent-92` : 6 ; `agent-013/014` : 3 ; `agent-039`, `agent-63` :
  2 ; `agent-001/002/011/117/123` : 1). Les 5 noms paddés
  inexistants sont bien ceux de la QA. Voir G1 pour l'exemple de
  réécriture.
- **F2 (diagnostic)** : id 707 = `yourcut.library.credits.apply`
  (`agent-081.json`), syntaxiquement canonique, non plat ; 7 lignes
  / 14 appels dans les 96, 8 lignes / 15 appels sur 705–712. Voir
  G2 pour le contrôle de non-régression.
- **F3/F6 (listes)** : les 13 lignes interprétées (441–445, 448,
  801, 802, 804, 806, 808, 809, 827) sont exactes ; le grep du plan
  actuel donne 10 marquages `(interprété)` (441, 442, 443, 801,
  802, 804, 806, 808, 809, 827), absents 444, 445, 448 comme
  annoncé. `residual` 444/445 et `outputs=["vfr/cfr"]` 825 sont les
  seuls cas de leur espèce dans les tables.
- **F4 (table)** : les 7 lignes de la table couvrent exactement les
  11 ids (28 ; 34 ; 107, 1023 ; 553 ; 820–823 ; 1077 ; 1312), 553
  porte bien les deux discriminants `phase` et `target_type`, et
  l'id 710 est correctement maintenu hors §4.2.
- **F5** : décomposition 854–862 exacte (7 paramètre, 857 composite,
  862 annotation = 9) ; presets à créer = 801, 802, 804, 806, 808,
  809, les ids 803/805/807 étant déjà canoniques.
- **F7 (comptes)** : 42 lignes multi-appels (31 composites + 11
  slash), 54 mono-appel, 42 + 54 = 96. `build_matrix.py` rend bien
  `ai_tool` seul avec `|` → `/` (ligne 37) ; le rendu joint dans la
  même cellule borne le diff aux 96 cellules, les 1224 canoniques
  rendant le même nom qu'avant. Voir G6 pour les cas limites.
- **F8** : empreintes reproduites à l'identique dans les deux
  modes — `ensure_ascii=False` : `243e8910…c3e5` (96) et
  `5d3426d6…68f` (1320) ; `ensure_ascii=True` : `77c4490a…` et
  `3c888c44…`, exactement les valeurs annoncées par le plan de
  corrections.

## Critic-loop — failles du plan de corrections

- **G1 — F1 : l'exemple de réécriture réintroduit un fichier
  inexistant.** Le plan propose « agent-003, agent-004, agent-90,
  **agent-94**… » : `agent-94.json` n'existe pas, le nom réel est
  `agent-094.json` (vérifié sur disque). C'est exactement la faille
  F1, en sens inverse : un propriétaire qui copie l'exemple
  dé-paddera un nom qui était correct. La preuve de fermeture
  (`ls` des 19) l'attraperait, mais l'exemple doit être corrigé en
  `agent-094` avant application — un exemple faux dans un plan de
  corrections documentaires est le vecteur de propagation le plus
  probable.
- **G2 — F2 : le contrôle « non plats des 1320 = 15 » est faux.**
  Recomptage : **361 lignes syntaxiquement canoniques portent un
  nom non plat** (plus d'un point après `yourcut`, p. ex.
  `yourcut.library.illustrations` id 713, `yourcut.effect.*`,
  `yourcut.publish.*`…), dont l'id 707. Après la passe étape 1, les
  appels non plats des 1320 seront donc 361 + 14 = **375**, pas 15.
  Le contrôle de non-régression F2 tel qu'écrit échouera sur une
  passe correcte — le défaut même que F7 reproche au §5 d'origine.
  À rescoper : « sur les ids 705–712, les appels non plats après
  passe = 15, aucun autre dans cette plage ». Corollaire : la
  « famille bibliothèque » ne s'arrête pas à 712 — les ids 713–721
  (`yourcut.library.*`, canoniques non plats) et 722–725 sont dans
  la même famille sémantique ; le plan de corrections doit dire que
  705–712 est la famille *du mapping*, pas la famille entière à
  concevoir à l'étape 2, sinon G2 recrée l'orphelin de F2 un cran
  plus loin.
- **G3 — F3 : trois qualificateurs de paramètres restent sans
  champ.** (a) `kind=plugin` (id 1319) et `kind=template`
  (id 1320), marqués « imposé registre » dans les tables : ce sont
  des paramètres **absents du raw**, ajoutés par décision registre
  (étape 2). Le schéma F3 les stockerait dans `params` dès
  l'étape 1, sans les lister dans `interpreted_params` (les 13
  lignes ne les incluent pas) : l'étape 1 « sans interprétation »
  stockerait alors 37 paires dont 2 inventées par le registre, et
  le contrôle §5 « 35 paires attendues » deviendrait ambigu.
  Décision à écrire : soit `kind` reste en `note` à l'étape 1
  (recommandé, cohérent avec la frontière des étapes), soit il est
  stocké avec un marqueur `imposed` distinct d'`interpreted`.
  (b) `expires_at` **obligatoire/requis** (id 1077) et
  `width,height` **libres** (id 824) : `param_names` (liste de
  chaînes) perd le qualificateur, alors que F4 s'appuie sur
  « `expires_at` requis déjà connu ». Il faut `required_params`
  (ou des objets `{name, required}`), sinon le consommateur
  structuré ne distingue pas 1077 de 862. (c) Le test « tout
  fragment du raw est classé » n'est pas exécutable tel quel :
  aucune tokenisation n'est définie (séparateurs, relations
  `lecture via`, fragments `preset propose`, notes doubles ids 445
  et 448, reste `a etendre`/`propose` id 825 après extraction de
  `outputs`). Le rendre prouvable par un inventaire nominatif des
  fragments attendus par ligne (golden des 96 `ai_tool_calls`),
  contre lequel le dry-run compare — pas par un classifieur de
  fragments à inventer pendant la passe. Enfin, les valeurs par
  défaut obligatoires (`[]`/`null`) doivent être énoncées aussi
  pour les 1224 appels canoniques enrichis, et
  `interpreted_params ⊆ clés de params` validé.
- **G4 — F4 : deux natures de blocage encore fusionnées.** L'id 34
  n'est pas seulement une extension d'énumération : `project_lock/
  unlock` porte aussi des verbes hors liste, donc la réponse
  « étendre `resource_type` » ne suffit pas sans confirmer le
  renommage en `collab_lock_acquire/release`. L'id 28, symétriquement,
  introduit dans sa question un discriminant (« selon présence
  d'id ») absent du raw : à marquer comme hypothèse de la question,
  pas comme donnée d'origine. Le reste de la table tient.
- **G5 — F5 : la règle des plages est placée trop bas et sa preuve
  est faible.** La règle proposée « en tête du §4 » ne couvre pas
  les plages du §2.1 (`preset_id … ids 801–809`, `ids 819–823`,
  `ids 441–445`) : la placer en tête du plan ou au §0. Et un grep
  des plages ne prouve pas leur contiguïté sémantique ; la preuve
  doit recomputer chaque plage contre les tables. Plages présentes
  dans le plan, vérifiées ici : 1–1320, 18–24, 27–30, 342–343,
  441–445, 441–448, 705–712, 784–791, 819–823, 820–823, 854–862,
  1319–1320 (contiguës et correctes), 801–809 (à énumérer, F5).
- **G6 — F6/F7 : preuves à resserrer.** F6 : un grep qui compte 13
  marquages ne prouve pas que ce sont les 13 bonnes lignes ; la
  preuve doit extraire l'ensemble des ids marqués et le comparer à
  la liste §2.1. De plus, « le champ fait foi, la table le reflète »
  suppose une source de génération déclarée : si le script est
  généré depuis les tables, c'est la table qui fait foi en pratique
  — le plan doit nommer la source (golden de G3c) dont tables et
  champ dérivent tous deux. F7 : « `ai_tools` joints quand le champ
  existe » rend une cellule vide si `ai_tools=[]` et casse si le
  champ n'est pas une liste de chaînes ; écrire « liste non vide de
  chaînes, sinon `ai_tool` », conserver l'échappement `|`/`\n` du
  rendu actuel, et lever l'ambiguïté « diff = 96 cellules, **plus**
  la correction id 856 » (856 est l'une des 96, pas une 97e). Le
  lot `build_matrix.py` doit aussi entrer dans la séquence §6 du
  plan, avec son propriétaire, faute de quoi la passe peut être
  exécutée sans lui.
- **G7 — Fermeture globale : deux portes confondues, ordre
  contradictoire.** « L'étape 1 peut être approuvée quand F1–F8
  sont appliquées (un diff documentaire) » mélange l'approbation
  (texte corrigé, relu) et l'exécution (dry-run F3, diff matrice
  F7, qui n'existent qu'à la passe). Écrire deux portes : porte A
  approbation = texte F1–F8 appliqué avec G1–G6 ci-dessus ; porte
  B exécution = preuves dry-run/matrice vertes. Et l'ordre
  d'application liste F8 en dernier tout en exigeant « avant tout
  recalcul d'empreinte », alors que la preuve F1 (`ls`) et tout
  recomptage intermédiaire peuvent déclencher ce recalcul : mettre
  F8 en premier, ou interdire explicitement tout recalcul avant
  elle. Le pseudo-code F8 (`json.dumps([[id, ai_tool], …] trié…)`)
  doit en outre préciser la sélection des 96 (regex syntaxique sur
  les valeurs **avant** migration) et le type entier des ids ; la
  forme neutre proposée (tableau de paires, aucun espace, non-ASCII
  tels quels, UTF-8, pas de saut de ligne final) suffit si ces deux
  points sont écrits.

Attaques sans effet (vérifiées, le plan de corrections tient) :
comptes 42/54 et 13 lignes ; table F4 = 11 ids sans doublon ni
oubli ; décomposition 854–862 ; empreintes et valeurs
`ensure_ascii=True` exactes ; `outputs` en une chaîne `vfr/cfr`
(pas d'énumération inventée) ; 447 maintenu en `note` ; aucune
correction ne débloque l'étape 2 ni ne tranche P0-7/P1-9/P1-11 ;
cause racine + preuve + non-régression présents pour chaque F.

## Non vérifié

- Aucune passe de migration exécutée ni simulée, aucun JSON touché,
  aucun test relancé : cette QA valide le plan de corrections et
  ses comptes, pas le script futur. Le golden des 96
  `ai_tool_calls` (G3c) reste à produire par le propriétaire.
- Existence réelle des 71 noms non branchés, resynchronisation des
  38 branchés, vérité des statuts : repris du plan et de la QA du
  2026-12-21, comme le plan de corrections le déclare.
- La famille bibliothèque au-delà de 712 (ids 713–725, G2) n'a pas
  été auditée ligne par ligne ; seul le compte des 361 noms
  canoniques non plats est recompté.
