# QA `plan-ai-tool-96.md` — recomptage indépendant et critic-loop

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Lecture seule sur tout le reste : aucun JSON modifié, aucun commit.**
Sources relues : `plan-ai-tool-96.md`, `plan-normalisation.md` (§2.2, §3.2,
§4), `plan-registre-outils.md` (§2–§9), `registre-outils-prototype.md` +
validateur `yourcut/catalogue/registre_outils/validation.py` (importé en
lecture, `PYTHONDONTWRITEBYTECODE=1`), et les 150 rapports
`docs/catalogue/agents/agent-*.json` recomptés par script.

## Verdict

**Arithmétique du plan : exacte partout où elle est chiffrée.** Catégories,
expansion, empreintes, validateur, branchés, paires `clé=valeur`, raws
verbatim : tout se reproduit. Étape 1 (syntaxique, sans perte) approuvable
sous les corrections documentaires F1–F8 ci-dessous, aucune ne change un
compte. Étape 2 (registre) reste bloquée comme le plan le dit : 11
`alias_incomplet`, arbitrages P0-7/P1-9/P1-11, et le validateur ne laisse
passer presque aucun nom nouveau tel quel (§3).

## 1. Recomptage — catégories et expansion

Base : 150 fichiers, 1320 lignes, ids 1–1320 uniques ; regex syntaxique
`^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$` → **1224 canoniques,
96 non canoniques, 96 valeurs distinctes, 19 fichiers**. Statuts des 96 :
`codee_non_prouvee` 60, `a_creer` 23, `disponible_prouvee_ia` 6,
`materiel_cloud_licence` 5, `moteur_separe` 2 — conforme au §0 du plan.
Les 6 « prouvées » : ids 2, 25, 31, 35, 553, 819 ; le plan a raison de
signaler 2 (alias fantôme `project_open`) et 553 (`qa_report` resserré ne
prouve pas LUFS) comme ne devant pas être lues via le premier appel.

Fichiers touchés (noms réels sur disque) : `agent-003`, `agent-004`,
`agent-094`, `agent-150`, `agent-90`, `agent-98` (9 chacun), `agent-51`
(8), `agent-081` (7), `agent-115`, `agent-92` (6), `agent-013`,
`agent-014` (3), `agent-039`, `agent-63` (2), `agent-001`, `agent-002`,
`agent-011`, `agent-117`, `agent-123` (1). Total 96. (Voir F1 pour les
noms paddés du §0 du plan.)

Classifieur indépendant appliquant la priorité du §2.2 (composite ≥ 2
tokens `yourcut.*` ; slash hors parenthèses à 1 token ; segment
numérique ; reste avec `=` ; reste) : **mêmes ensembles d'ids que les
tables §3, ligne par ligne** — composite 31, slash 11, paramètre 23,
annotation 29, numérique 2. Les cas limites sont correctement classés :
id 29 composite (pas slash), id 825 annotation (slash dans la
parenthèse), id 826 composite, id 448 annotation (`+` interne aux
paramètres).

Expansion des tables §3 (parse markdown respectant `\|` échappé, ids 856
et 825) : **143 appels** (composite 67, slash 22, paramètre 23,
annotation 29, numérique 2), **90 noms distincts, tous syntaxiquement
canoniques, 129 plats / 14 non plats** (la bibliothèque, voir F2).
Tokens bruts : 131 occurrences / 78 distincts (1 token ×65, 2 ×28,
3 ×2, 4 ×1) ; expansion = +12 appels (11 seconds de slash +
`project_preferences_set` id 29), +14 noms distincts nouveaux
(12 seconds de slash/composite + `animation_2d/3d`) − 2 noms numériques
d'origine = 90. L'arithmétique du §2.2 est exacte.

Contrôles de fidélité des tables : **96/96 raws verbatim** égaux au JSON
(après déséchappement `\|`), **96/96 noms de fichiers** corrects dans les
tables, aucun id en double, aucun manquant, aucun en trop. Les **35
paires `clé=valeur`** explicites (30 lignes : 23 paramètre + 7
composites) sont toutes présentes dans la colonne paramètres de la bonne
ligne, y compris `bitrate_mode=crf|cqp` non résolu (id 856) et la casse
`vbr1Pass`/`vbr2Pass`. Les 4 notes de blocage (`bloque sans compte`
id 33, `bloque: pas d'encodeur` id 786, `bloque licence` id 802,
`bloques` id 1319) sont conservées en note. Échos `spec.json` vérifiés :
les 8 raws ids 441–448 figurent dans `agent_051/spec.json`, les 2 raws
ids 342–343 dans `agent_039/spec.json`.

Empreintes du §0 reproduites à l'identique :
96 lignes `243e8910…c3e5`, 1320 lignes `5d3426d6…68f` (voir F8 pour la
spécification de sérialisation).

## 2. Recomptage — validateur registre et branchés

Validateur prototype appliqué aux 90 noms distincts expansés :
**33 acceptés / 57 rejetés** ; en appels : **72/143 acceptés, 71
rejetés**. Codes d'erreur sur les 57 noms rejetés (chevauchants, 65
codes pour 57 noms) : `verb_not_closed` 36, `not_flat` 14,
`plural_object` 9, `banned_segment` 5, `banned_abbreviation` 1 —
conforme au §1 du plan.

Décomposition des 33 acceptés, que le plan ne donne pas et qui renforce
sa conclusion : **19 sont déjà branchés** (48 appels : `render_create`
×10, `project_create` ×7, `color_update` ×6, `project_get` ×4,
`asset_import` ×3, `project_list`/`export_interchange`/
`project_snapshot`/`asset_probe` ×2, 10 autres ×1), dont **7 noms
hérités gelés** acceptés avec avertissement `legacy_frozen`
(`captions_get/update`, `export_interchange`, `job_status`,
`project_snapshot`, `qa_report`, `render_status` ; 9 appels) — rejetés
si proposés comme nouveaux. Les **14 noms nouveaux acceptés** (24
appels) sont presque tous absorbés ou `ui_only` à l'étape 2 :
`format_export` ×8, `marketplace_*` ×4, `workspace_*` ×6 appels
(`workspace_layout_get/set`, `workspace_mode_set` ×4), `audio_plugin_list`,
`profile_list`, `project_template_list`, `share_link_create`
(discriminant `resource_type` absent) ; ne survivent tels quels que
`plugin_list`, et `asset_proxy_create` dont le slot au registre/budget
n'est écrit nulle part dans plan-registre ni plan-gel (à confirmer).
« 33/90 acceptés » ne doit donc pas être lu comme 33 noms prêts :
**1 à 2 noms nouveaux sur 90** passeraient l'étape 2 sans décision.

## 3. Recomptage — bloquants et arbitrages

`alias_incomplet` §4.2 : **11 lignes** recomptées — ids 28, 34, 107,
553, 820, 821, 822, 823, 1023, 1077, 1312. Aucune autre ligne des
tables ne porte un `?` de discriminant non listé (seul id 710
`search→list/query ?`, qui relève de la conception bibliothèque §4.3.3).
Voir F4 pour l'hétérogénéité du classement.

Arbitrages §4.3, comptes vérifiés : `format_export` ×8 appels
(ids 784–791), `export_encoding_plan` ×9 appels (voir F5), candidats
`ui_only` 11 lignes (ids 18–24 et 27–30), bibliothèque 7 lignes /
14 appels (voir F2), animation 2 lignes (ids 342–343), presets à créer
6 lignes (ids 801, 802, 804, 806, 808, 809 ; la plage « 801–809 » du
plan contient aussi 803/805/807, déjà canoniques — notation à resserrer
comme F2). Les références P0-7/P1-9/P1-11 existent bien
(`decisions-nlox-v2.md`, `plan-gel-noms-outils.md`) ; P0.3/P0.4/P0.7
renvoient au §6 de plan-registre — les deux numérotations coexistent
sans collision dans le plan, mais un lecteur doit le savoir.

## 4. Critic-loop — failles trouvées (aucune ne change un compte)

- **F1 — Noms de fichiers paddés inexistants au §0.** Le plan écrit
  `agent-090`, `agent-098`, `agent-051`, `agent-092`, `agent-063` :
  ces fichiers n'existent pas sur disque (noms réels `agent-90`,
  `agent-98`, `agent-51`, `agent-92`, `agent-63` ; les tables §3, elles,
  sont exactes). Le §0 anticipe en silence le renommage de
  plan-normalisation §3.1, tout en ne signalant le non-paddé que pour
  `agent-51`. Un script ou un agent partant du §0 cherchera 5 fichiers
  absents. Corriger le §0 avec les noms réels, ou écrire « après
  renommage ».
- **F2 — La plage bibliothèque 705–712 cache l'id 707.**
  `yourcut.library.credits.apply` (id 707) est syntaxiquement canonique,
  donc hors des 96, mais non plat et rejeté par le validateur
  (`not_flat`). Les « 14 non plats » de l'expansion sont exacts, mais la
  famille bibliothèque à concevoir à l'étape 2 compte 8 lignes
  (705–712) et 15 appels non plats, pas 7/14. Si l'étape 2 ne traite
  que les 96, 707 restera un quasi-homonyme orphelin dans la famille
  redesignée. Le plan doit le nommer explicitement comme hors périmètre
  mais dans la famille.
- **F3 — Trous du schéma §2.1 contre sa propre promesse « sans
  perte ».** (a) `interpreted: true` est promis dans le texte mais
  absent du schéma `ai_tool_calls` : où est-il stocké ? (b)
  `ai_tool_category` n'inclut pas `canonique`, pourtant requis par
  l'enrichissement des 1320 et l'idempotence §5. (c) Les résidus
  `hue/sat` (id 444) et `luma` (id 445) et la sortie `vfr/cfr`
  (id 825) n'ont aucun champ (`residual`/`outputs`) : routés en `note`
  ou perdus pour tout consommateur qui ne relit pas `ai_tool_raw`.
  Le raw garantit la réversibilité, pas la complétude des champs
  structurés — le §5 doit tester les résidus, pas seulement les
  fragments entre parenthèses (les résidus sont hors parenthèses).
- **F4 — §4.2 : classement hétérogène, un discriminant oublié.**
  Les 11 lignes bloquent bien l'étape 2, mais pas toutes pour
  « discriminant ou valeur absente » : id 34 a sa valeur
  (`resource_type=project`, hors énumération actuelle
  clip/track/sequence — c'est une extension d'énumération à arbitrer),
  ids 28 et 820–823 sont des choix de verbe. À l'inverse, id 553
  manque **deux** discriminants de `qa_check`, pas un : `phase` et
  `target_type` (plan-registre §5.4). Préciser par ligne la nature du
  blocage pour que la « précision humaine » demandée soit la bonne
  question.
- **F5 — `export_encoding_plan` ×9 « (ids 854–862, +857) ».** La plage
  854–862 contient déjà 857 : lu littéralement, cela fait 10. Réel :
  9 appels, ids 854–862 inclus (7 paramètre, 862 annotation, 857
  composite). Réécrire « ids 854–862 ».
- **F6 — Marquage « interprété » incomplet dans les tables.**
  `sections=[hsl]` est marqué interprété aux ids 441–443 mais pas aux
  ids 444, 445, 448, alors que le §2.1 les cite tous (441–445, 448).
  Un script généré depuis les tables traiterait ces trois lectures
  comme des transcriptions.
- **F7 — Matrice : signaler les composites vs diff limité.** Le §2.1
  exige que « la matrice doit signaler les composites », mais le §5
  borne le diff de `MATRICE-1320.md` aux « 96 cellules `ai_tool` ».
  Signaler suppose une colonne ou un marqueur : le diff réel dépassera
  les 96 cellules, ou le signalement est reporté — le §5 doit dire
  lequel, sinon le contrôle d'acceptation échouera sur un diff correct.
- **F8 — Empreintes non reproductibles depuis la seule spécification.**
  « JSON compact `[id, ai_tool]` trié par id » ne suffit pas : les
  empreintes ne se reproduisent qu'avec séparateurs `(",", ":")`,
  `ensure_ascii=False`, encodage UTF-8 (les accents des notes
  `proposé` changent le hash sinon). Écrire la sérialisation complète,
  sinon le garde-fou « si ces empreintes changent, régénérer » produira
  de fausses alertes.

Attaques sans effet (vérifiées, le plan tient) : premier appel trompeur
(ids 2, 553, 827 — déjà documenté §2.1) ; fusion EXR/OpenEXR
(ids 790/791 conservées séparées) ; valeur inventée (aucune :
`auto_on_import`, `audio_codec`, `expires_at` restent des noms sans
valeur) ; ordre du raw et attachement des paramètres (ids 444, 820–823,
857 corrects) ; plafond 120 (aucun nom nouveau n'est compté comme
acquis) ; alias exposés MCP (aucun, étape 2 non appliquée).

## Non vérifié

- Existence réelle des 71 noms distincts non branchés (90 − 19) dans un
  moteur, et resynchronisation des 38 branchés sur le MCP réel :
  repris du prototype du 2026-12-21, comme le plan le déclare.
- Vérité des statuts des 96 lignes (seuls les comptes sont recomptés) ;
  schémas d'arguments des `spec.json` 051/039 au-delà des noms échos.
- Aucune passe de migration exécutée ni simulée : ce QA valide le plan
  et ses comptes, pas le script futur ; les contrôles §5 du plan
  restent à prouver lors de la migration approuvée, augmentés de F3/F7.
