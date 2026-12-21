# Plan de corrections — QA du plan `ai_tool` 96 (F1–F8)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun JSON modifié, aucun plan modifié, aucun commit.** Lecture :
`qa-plan-ai-tool-96.md` (verdict : arithmétique exacte, étape 1
approuvable sous F1–F8, étape 2 bloquée) et `plan-ai-tool-96.md`,
revérifiés par endroits contre les 150 rapports
`docs/catalogue/agents/agent-*.json` (recomptage lecture seule :
1320 lignes, 96 non canoniques, id 707, empreintes §0),
`plan-registre-outils.md` §5.4 (`qa_check`) et `build_matrix.py`
(rendu actuel de la colonne « outil IA »).

Méthode (root-cause-debugger) : pour chaque faille, reproduction
documentaire, hypothèses éliminées, cause racine, correction exacte à
appliquer **par le propriétaire dans `plan-ai-tool-96.md`** (sauf mention
contraire), preuve de fermeture et test de non-régression. Aucune
correction ci-dessous ne change un compte du plan (96 lignes, 143
appels, 90 noms, 33/57 au validateur, 11 `alias_incomplet`), ne tranche
un arbitrage P0-7/P1-9/P1-11 et n'autorise l'étape 2 : elle rend
l'étape 1 exécutable sans interprétation par le script ou l'agent qui
la réalisera.

## Vue d'ensemble

| # | Faille (QA) | Cause racine | Correction | Ferme quand |
|---|---|---|---|---|
| F1 | 5 noms de fichiers paddés inexistants au §0 | État futur (renommage §3.1) écrit comme état présent | Noms réels au §0, renommage nommé séparé | Les 19 noms du §0 existent sur disque |
| F2 | Plage bibliothèque 705–712 cache l'id 707 | Périmètre « 96 » confondu avec famille sémantique | 707 nommé hors périmètre, dans la famille étape 2 (8 lignes / 15 appels) | §2.2 et §4.3.3 distinguent 7/14 (dans les 96) et 8/15 (famille) |
| F3 | Schéma §2.1 incomplet contre « sans perte » | Promesse texte jamais reportée dans le schéma JSON | `interpreted_params`, catégorie `canonique`, `residual`, `outputs` + tests §5 | Schéma couvre chaque fragment des tables, test résidus vert en dry-run |
| F4 | §4.2 homogène en apparence, 1 discriminant oublié | Une étiquette `alias_incomplet`, quatre natures de blocage | Nature du blocage par ligne, 553 = 2 discriminants | Chaque ligne pose la bonne question humaine |
| F5 | « ids 854–862, +857 » = 10 lus littéralement | Plage inclusive + ajout déjà inclus | « ids 854–862 » ; même resserrement pour « 801–809 » | Aucune plage du plan ne se lit de deux façons |
| F6 | Marquage « interprété » absent aux ids 444, 445, 448 | Marquage manuel ligne par ligne, sans contrôle croisé §2.1 ↔ tables | Marquage aux 3 lignes + contrôle d'exhaustivité | Liste §2.1 = lignes marquées, prouvé par grep/script |
| F7 | « Signaler les composites » vs diff borné à 96 cellules | Rendu matrice jamais défini (premier appel ou tous) | Matrice = `ai_tools` joints dans la même cellule | Diff = 96 cellules, 42 multi-noms visibles, aucun autre diff |
| F8 | Empreintes non reproductibles depuis la spécification | Sérialisation sous-spécifiée (accents) | Sérialisation complète écrite au §0 | Hash reproduit depuis le seul texte du §0 |

Ordre d'application : F3 d'abord (elle conditionne le schéma que F6
marque et que §5 teste), puis F1, F2, F4, F5, F6 (texte du plan, un
seul propriétaire, un seul diff), F7 (texte du plan + lot
`build_matrix.py` au moment de la passe), F8 (texte du §0, avant tout
recalcul d'empreinte). Toutes les corrections F1–F8 sont
documentaires et préalables à l'approbation de l'étape 1 ; aucune
n'attend l'étape 2, aucune ne la débloque.

## F1 — Noms de fichiers du §0 : l'état présent, pas l'état futur

**Reproduction.** Le §0 écrit `agent-090`, `agent-098`, `agent-051`,
`agent-092`, `agent-063` ; sur disque existent `agent-90.json`,
`agent-98.json`, `agent-51.json`, `agent-92.json`, `agent-63.json`
(vérifié), et `agent-090.json` n'existe pas. Les tables §3, elles,
portent les noms réels (QA : 96/96 corrects). Hypothèse « coquilles »
éliminée : les 5 noms sont exactement le paddage de
`plan-normalisation.md` §3.1, et le §0 ne signale le non-paddé que
pour `agent-51` — le plan a écrit l'état d'après renommage en le
présentant comme l'instantané mesuré, alors que ses empreintes
portent sur l'état actuel.

**Cause racine.** Deux états du même chantier (avant/après renommage
§3.1) dans un même paragraphe sans marqueur temporel.

**Correction** (propriétaire du plan, §0 uniquement, tables §3
inchangées) : réécrire la liste avec les noms réels et nommer le
renommage comme chantier séparé, p. ex. « Fichiers (noms actuels sur
disque ; le paddage est le chantier §3.1 de plan-normalisation,
séparé) : agent-003, agent-004, agent-90, agent-94… » — en gardant
l'ordre et les comptes par fichier, qui sont exacts. Ne pas renommer
les fichiers dans cette passe : le §5 du plan sépare déjà les trois
diffs (renommages, `ai_tool`, `spec.json`) sous un même gel.

- **Preuve de fermeture** : chaque nom cité au §0 existe sur disque
  (`ls` des 19 fichiers, sortie jointe au diff) ; aucun nom paddé
  subsistant hors mention « après renommage ».
- **Non-régression** : contrôle à ajouter au §5 « avant » du plan —
  le script de passe échoue si un fichier cité par les tables §3 est
  absent, avant toute écriture.

## F2 — Bibliothèque : 7 lignes dans les 96, 8 lignes dans la famille

**Reproduction.** Id 707 = `yourcut.library.credits.apply`
(`agent-081.json`, vérifié) : syntaxiquement canonique, donc hors des
96 et hors des tables, mais non plat et rejeté par le validateur
(`not_flat`). Les « 14 non plats » de l'expansion (ids 705, 706,
708–712, 2 appels chacun) sont exacts **dans les 96** ; la famille à
concevoir à l'étape 2 compte 8 lignes (705–712) et 15 appels non
plats. Hypothèse « 707 est déjà traité ailleurs » éliminée : aucun
texte du plan ne le nomme ; la plage « ids 705–712 » du §2.2 et du
§4.3.3 laisse croire que les 8 ids sont dans le mapping.

**Cause racine.** La plage d'ids décrit la famille sémantique, les
comptes décrivent le périmètre syntaxique ; le plan ne dit jamais que
les deux diffèrent d'une ligne.

**Correction** (propriétaire du plan, §2.2 et §4.3.3) : écrire les
deux périmètres côte à côte, p. ex. §2.2 « les 14 non plats sont la
bibliothèque **dans les 96** (ids 705, 706, 708–712) ; l'id 707
`yourcut.library.credits.apply`, syntaxiquement canonique, est hors
des 96 mais dans la même famille » et §4.3.3 « Bibliothèque : 7
lignes / 14 appels dans les 96, **8 lignes / 15 appels** avec l'id
707, à concevoir ensemble à l'étape 2 ; l'étape 1 ne touche pas 707
au-delà de l'enrichissement des 1320 (catégorie `canonique`, voir
F3) ». Aucun aplatissement de 707 à l'étape 1, aucun quasi-homonyme
orphelin à l'étape 2 : la conception de famille porte sur les 8.

- **Preuve de fermeture** : 707 nommé explicitement aux deux
  endroits ; tout compte « bibliothèque » du plan porte son
  périmètre (96 ou famille).
- **Non-régression** : au §5 du plan, contrôle « après » étendu —
  les noms non plats des 1320 après passe = exactement les 15 appels
  bibliothèque (14 expansés + 707), aucun autre ; l'étape 2 ne peut
  pas clore la famille avec 707 encore non plat sans décision écrite.

## F3 — Schéma §2.1 : fermer les trois trous avant tout script

**Reproduction.** (a) Le texte promet `interpreted: true`, le schéma
`ai_tool_calls` n'a aucun champ pour le stocker. (b)
`ai_tool_category` énumère 5 valeurs sans `canonique`, pourtant
requise par l'enrichissement des 1320 et l'idempotence §5. (c)
`hue/sat` (id 444) et `luma` (id 445), résidus hors parenthèses, et
la sortie `vfr/cfr` (id 825) n'ont aucun champ : routés en `note` au
mieux, perdus pour tout consommateur structuré. Le raw garantit la
réversibilité, pas la complétude — c'est exactement l'écart entre la
promesse « sans perte » et le schéma. Hypothèse « le raw suffit »
éliminée par le plan lui-même : son §5 teste la reconstruction, mais
un consommateur de `ai_tool_calls` ne relit pas `ai_tool_raw`.

**Cause racine.** Schéma écrit pour les cas majoritaires (params,
param_names, note, relation), fragments minoritaires laissés au texte
libre des tables.

**Correction** (propriétaire du plan, §2.1 ; forme unique, pas deux
conventions concurrentes) :

```json
"ai_tool_calls": [{
  "name": "yourcut.color_update",
  "params": {"sections": ["hsl"]},
  "param_names": [],
  "interpreted_params": ["sections"],
  "residual": "hue/sat",
  "outputs": [],
  "note": "propose",
  "relation": null
}],
"ai_tool_category": "canonique|composite|slash|parametre|annotation|numerique"
```

- `interpreted_params` : noms des clés de `params` dont la lecture
  est interprétée (ids 441–445, 448 `sections` ; 801, 802, 804, 806,
  808, 809 `preset_id` ; 827 `format`). Par paramètre, pas par appel :
  l'id 444 mêle un paramètre interprété et un résidu transcrit, un
  booléen par appel serait faux dans un sens ou dans l'autre. Le
  texte « signalées comme telles dans le script (`interpreted:
  true`) » est remplacé par ce champ stocké ; aucune seconde forme.
- `residual` : fragment verbatim ni paramètre, ni note, ni sortie —
  `"hue/sat"` (444, appel 1), `"luma"` (445), `null` partout
  ailleurs dans les 96. Verbatim, jamais interprété à l'étape 1.
- `outputs` : sorties déclarées verbatim — `["vfr/cfr"]` (825, une
  chaîne, pas un découpage `vfr`/`cfr` qui inventerait l'énumération
  avant l'étape 2 `frame_rate_mode`), `[]` ailleurs. Les sorties en
  prose de l'id 447 restent en `note` : les structurer serait une
  interprétation, hors étape 1.
- `canonique` ajoutée à l'énumération : les 1224 lignes enrichies
  portent `ai_tools=[ai_tool]`, un appel, `ai_tool_raw` identique,
  catégorie `canonique` ; c'est aussi la condition d'idempotence.

**Tests §5 à ajouter** (même propriétaire) : le script échoue si un
fragment du raw — entre parenthèses **ou hors parenthèses** — n'est
ni `params`, ni `param_names`, ni `note`, ni `residual`, ni
`outputs` ; contrôles nominatifs : 444 `residual="hue/sat"`, 445
`residual="luma"`, 825 `outputs=["vfr/cfr"]`, et
`interpreted_params` non vide exactement sur les 13 lignes listées
ci-dessus (441–445, 448, 801, 802, 804, 806, 808, 809, 827).

- **Preuve de fermeture** : schéma §2.1 réécrit comme ci-dessus,
  chaque fragment des tables §3 a un champ nommé ; dry-run de la
  passe (étape 1 approuvée) avec les contrôles nominatifs verts.
- **Non-régression** : second passage idempotent inchangé
  (catégorie `canonique`, appels identiques, diff vide) ; tout champ
  nouveau est obligatoire avec valeur par défaut (`[]`/`null`), un
  appel sans `residual`/`outputs`/`interpreted_params` fait échouer
  la validation du schéma, pas un repli silencieux.

## F4 — §4.2 : quatre natures de blocage sous une étiquette

**Reproduction.** Les 11 lignes bloquent bien l'étape 2, mais la
question humaine n'est pas la même : l'id 34 a sa valeur
(`resource_type=project`, hors énumération actuelle
clip/track/sequence), les ids 28 et 820–823 sont des choix de verbe,
et l'id 553 manque **deux** discriminants de `qa_check` — `phase` et
`target_type` (plan-registre §5.4 : `qa_check(target_type=…, kind=…,
phase=…)`, vérifié) — là où le plan n'en nomme qu'un. Poser la
question « quelle valeur ? » à l'id 34 ou « quelle phase ? » seule à
l'id 553 produirait une réponse inutilisable et un second aller-retour.

**Cause racine.** Étiquette unique `alias_incomplet` (règle
plan-registre §7) appliquée sans typer la nature du manque.

**Correction** (propriétaire du plan, §4.2 réécrit en table ; le
compte 11 et le blocage étape 2 ne changent pas) :

| Id(s) | Nature du blocage | Question humaine exacte |
|---|---|---|
| 28 | Verbe ambigu (`upsert`) | `profile_create`, `profile_update`, ou les deux selon présence d'id ? (ou `ui_only`) |
| 34 | Extension d'énumération | Étendre `resource_type` à `project` pour `collab_lock_acquire/release`, ou verrou local `ui_only` ? La valeur est connue, c'est l'énumération qui bloque. |
| 107, 1023 | Valeur absente | `enabled` = ? (`toggle` / `set_enabled` sans valeur d'origine) |
| 553 | **Deux** discriminants absents | `qa_check(kind=loudness, phase=?, target_type=?)` — les deux, pas un seul |
| 820–823 | Opération absente | `format_preset` : list, create, apply, ou `preset_id` en argument de `project_create` ? |
| 1077 | Discriminant absent | `share_link_create(resource_type=?)` (`expires_at` requis déjà connu) |
| 1312 | Discriminant absent ou exposition | `share_link_create(resource_type=?)`, ou `ui_only` (P1-9) ? |

L'id 710 (`search→list/query ?`) reste hors §4.2 : c'est de la
conception bibliothèque §4.3.3 (voir F2), pas un `alias_incomplet` —
à écrire en une phrase au §4.2 pour qu'un relecteur ne le rajoute pas
comme 12e ligne.

- **Preuve de fermeture** : table ci-dessus (ou équivalent) au §4.2,
  553 portant les deux discriminants ; aucune ligne décrite comme
  « discriminant ou valeur absente » quand ce n'est pas son cas.
- **Non-régression** : à l'étape 2, une ligne ne sort de
  `alias_incomplet` que si la réponse couvre la nature écrite (pour
  553 : `phase` **et** `target_type`) ; le contrôle §5 « toujours
  bloqués » compte 11 lignes jusqu'à résolution nominative.

## F5 — Plages d'ids : une seule lecture possible

**Reproduction.** « `export_encoding_plan` ×9 (ids 854–862, +857) »
lu littéralement = 10, car 857 est dans 854–862. Réel : 9 appels,
ids 854–862 inclus (854–856, 858–861 paramètre ; 857 composite ;
862 annotation). Même défaut, non numéroté par la QA mais de même
cause : « presets à créer (ids 801–809) » contient 803, 805, 807,
déjà canoniques ; les presets à créer sont 6 lignes (801, 802, 804,
806, 808, 809).

**Cause racine.** Plage inclusive utilisée comme raccourci d'une
liste non contiguë, plus un ajout de précision (« +857 ») qui double
le compte.

**Correction** (propriétaire du plan, §4.3.1 et §4.3.6, et §2.1 pour
`preset_id=… (ids 801–809)`) : « ids 854–862 » sans ajout, la
décomposition par catégorie si elle est utile (« dont 857 composite,
862 annotation ») ; presets énumérés « ids 801, 802, 804, 806, 808,
809 ». Règle à écrire une fois, p. ex. en tête du §4 : une plage
`a–b` désigne tous les ids de a à b inclus ; une liste non contiguë
s'énumère.

- **Preuve de fermeture** : grep des plages du plan, chacune
  vérifiée contiguë ou remplacée par l'énumération ; ×9 et 6 lignes
  recomptés depuis les tables.
- **Non-régression** : tout compte « ×N (ids …) » du plan doit se
  recomputer depuis la liste écrite seule, sans les tables — c'est le
  contrôle que la QA a fait et que le prochain relecteur refera.

## F6 — Marquage « interprété » : exhaustivité prouvée, pas manuelle

**Reproduction.** `sections=[hsl]` est marqué « (interprété) » aux
ids 441–443, pas aux ids 444, 445, 448, alors que le §2.1 cite
441–445 et 448 (grep vérifié : marquages présents 441, 442, 443,
801, 802, 804, 806, 808, 809, 827 ; absents 444, 445, 448). Un script
généré depuis les tables traiterait ces trois lectures comme des
transcriptions.

**Cause racine.** Marquage manuel ligne par ligne, sans contrôle
croisé entre la liste du §2.1 et les tables §3 — le même défaut que
F3(a) côté données.

**Correction** (propriétaire du plan, tables §3.1 et §3.4) : ajouter
« (interprété) » à `sections=[hsl]` aux ids 444, 445, 448, à
l'identique des ids 441–443. Avec F3, le marquage des tables et le
champ `interpreted_params` portent la même information sous deux
formes (lecture humaine / donnée) : le plan doit dire que le champ
fait foi et que la table le reflète.

- **Preuve de fermeture** : liste §2.1 (13 lignes, voir F3) =
  lignes marquées dans les tables, prouvé par grep joint au diff,
  pas relu à l'œil.
- **Non-régression** : contrôle §5 nominatif de F3
  (`interpreted_params` non vide exactement sur les 13 lignes) ;
  toute future ligne interprétée ajoutée aux tables sans marquage
  fait échouer ce contrôle au dry-run.

## F7 — Matrice : signaler les composites dans la même cellule

**Reproduction.** §2.1 : « la matrice doit signaler les composites »
(parce que `ai_tool` = premier appel n'est pas un outil principal :
ids 2, 553, 827 trompeurs). §5 : diff de `MATRICE-1320.md` « limité
aux 96 cellules `ai_tool` ». Signaler par une colonne ou un marqueur
nouveau dépasse les 96 cellules ; ne pas signaler laisse le premier
appel lu comme principal. Aujourd'hui `build_matrix.py` rend
`ai_tool` seul (avec remplacement `|` → `/`, d'où la valeur fausse
id 856 déjà notée au plan §4.1).

**Cause racine.** Le rendu matrice n'est défini nulle part : le plan
parle du champ JSON `ai_tool`, la matrice est une vue humaine qui
peut rendre autre chose sans toucher au JSON.

**Correction recommandée** (propriétaire du plan §2.1/§5, lot
`build_matrix.py` au moment de la passe, pas avant) : la cellule
« outil IA » rend **`ai_tools` joints par ` + `** quand le champ
existe, `ai_tool` sinon. Les 42 lignes multi-appels (31 composites +
11 slash) montrent tous leurs appels — le signalement est la
multiplicité elle-même, aucun symbole inventé, aucune colonne
nouvelle — et les 54 lignes mono-appel montrent leur nom unique. Le
diff reste exactement les 96 cellules des 96 lignes (les 1224
canoniques rendent le même nom qu'avant), plus la correction
d'affichage id 856 qui disparaît d'elle-même (le nom joint ne
contient plus de `|`). Le JSON, lui, garde `ai_tool` = premier appel
pour compatibilité, avec l'avertissement §2.1 inchangé. Si le
propriétaire préfère reporter le signalement, il doit l'écrire au §5
comme report explicite avec le risque ids 2/553/827 assumé — mais le
rendu joint ci-dessus lève la contradiction sans coût, c'est la
correction à retenir.

- **Preuve de fermeture** : §2.1 et §5 réécrits avec la règle de
  rendu ; à la passe, diff matrice = 96 cellules, 42 cellules
  multi-noms recomptées, zéro autre colonne touchée.
- **Non-régression** : contrôle §5 — chaque cellule « outil IA »
  égale `ai_tools` joints de la ligne JSON ; une ligne composite
  rendue par son seul premier appel fait échouer la régénération.

## F8 — Empreintes : sérialisation complète ou fausses alertes

**Reproduction.** « JSON compact `[id, ai_tool]` trié par id » ne
reproduit pas les empreintes du §0 : avec `ensure_ascii=True`
(défaut Python) on obtient `77c4490a…` / `3c888c44…` ; avec
séparateurs `(",", ":")`, `ensure_ascii=False`, encodage UTF-8, on
retrouve exactement `243e8910…c3e5` (96 lignes) et `5d3426d6…68f`
(1320 lignes) — revérifié ici en lecture seule. Les accents des
notes `proposé` dans les raws changent le hash selon la
sérialisation.

**Cause racine.** Spécification écrite pour un lecteur qui connaît
déjà les paramètres ; le garde-fou « si ces empreintes changent,
régénérer » se déclencherait sur un changement d'outil de calcul,
pas de données.

**Correction** (propriétaire du plan, §0) : écrire la sérialisation
complète à côté des empreintes, p. ex. « SHA-256 de
`json.dumps([[id, ai_tool], …] trié par id, separators=(",", ":"),
ensure_ascii=False).encode("utf-8")` » — ou l'équivalent neutre :
tableau JSON de paires `[id, ai_tool]`, aucun espace, caractères non
ASCII émis tels quels, encodage UTF-8, sans saut de ligne final. Les
valeurs d'empreinte ne changent pas.

- **Preuve de fermeture** : hash reproduit depuis le seul texte du
  §0, par un relecteur sans accès au script d'origine, égal aux deux
  valeurs écrites.
- **Non-régression** : le §5 « empreintes recalculées et égales »
  cite la sérialisation du §0 ; un écart de hash déclenche d'abord la
  vérification de la sérialisation, ensuite seulement la
  régénération des tables.

## Fermeture globale et non vérifié

L'étape 1 peut être approuvée quand F1–F8 sont appliquées dans
`plan-ai-tool-96.md` (un diff documentaire, relu contre la QA) :
schéma F3 fermé, marquages F6 exhaustifs, rendu matrice F7 défini,
empreintes F8 reproductibles, et F1/F2/F4/F5 sans ambiguïté de
lecture. L'étape 2 reste bloquée comme le plan et la QA le disent :
11 `alias_incomplet` (questions typées par F4), arbitrages
P0-7/P1-9/P1-11, famille bibliothèque de 8 lignes (F2), et 1 à 2 noms
nouveaux sur 90 seulement qui passeraient le registre sans décision
(QA §2) — rien dans F1–F8 ne doit être lu comme un déblocage.

Non vérifié par ce plan : aucune passe de migration exécutée ni
simulée, aucun JSON touché, aucun test relancé ; existence réelle des
71 noms non branchés, resynchronisation des 38 branchés sur le MCP
réel et vérité des statuts des 96 lignes restent repris du plan et de
la QA du 2026-12-21. Les formes proposées en F3 et F7 sont des
corrections à valider par le propriétaire du plan à l'application,
pas un schéma en vigueur.
