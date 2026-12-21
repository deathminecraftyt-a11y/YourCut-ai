# QA critique — `plan-corrections-qa-bde.md` (critic-loop, lecture QA B/D/E + registre)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture croisée :
`plan-corrections-qa-bde.md`, `qa-plan-corrections-bde.md` (6 bloquants),
`plan-corrections-bde.md` (§1–3), `plan-registre-outils.md` (§4, §5.1–5.5),
`registre-outils-prototype.md` + `yourcut/catalogue/registre_outils/`
(validation exécutée, 31 tests OK), `MATRICE-1320.md` (ids 432–475,
771–773, 819, 848, 876–878), `yourcut/mcp/scopes.py`,
`yourcut/templates/index.json`. Angles critic-loop : exactitude, cas
limites, sécurité/approbation, cohérence, échec sur l'appareil réel.

## Verdict

**Conditionnel — le plan répond aux 6 bloquants sur le papier et son
arithmétique neuve est juste, mais il ne doit pas être appliqué tel quel :
il ignore le prototype de registre déjà livré, et trois de ses mécanismes
(statuts, idempotence, approbation conditionnelle) échoueraient à
l'exécution exactement là où ils prétendent prouver.** Aucun bloquant
d'origine n'est oublié ; ce sont des défauts de second ordre, dans les
corrections elles-mêmes. **5 corrections au plan avant application**
(§2–6 ci-dessous), toutes par le propriétaire du plan, aucune ne rouvre
les arbitrages Nlox.

## 1. Vérifié correct (passe exactitude)

- **Scénarios §1** : 38 + A2 + B5 + C3 + D2 + E19 = 69 ; +1 exception
  `share_link_create` = 70 ; +13 collaboration = **82, pas 83** — le
  double comptage de `share_link_create` (déjà dans les 13 du registre
  §5.3) est un vrai défaut du plan d'origine, bien trouvé. 70 → 74 si
  les 4 noms hors séquence entrent en V2 : exact.
- **Enveloppe §2** : les 14 noms du registre §5.5 dans le +10 sont bien
  4 templates + 2 marketplace + 4 plugins + 2 intégrations + 2 metadata ;
  +5 B = 19 candidats ; +10 → +19 porterait la maturité 103 → 112 < 120.
- **Table B §3** : couvre les 44 ids 432–475 sans trou ni doublon
  (recompté ligne par ligne), geste principal unique pour 453, gamut
  467 traité en développement et non en renommage.
- **Template §4** : les 6 Quantum réels et leurs catégories
  (`title` ×2, `lower-third` ×2, `outro` ×2) sont exacts contre
  `index.json` ; l'enum du registre ne les contient effectivement pas.
- **`scopes.py` §6** : 16 read + 22 write = 38, 5 renforcés nommés
  exacts, inconnu refusé fail-closed. Classification des 5 B + 2 D +
  19 E + 4 hors séquence : aucun nom de ces listes n'est oublié.

## 2. Bloquant — le prototype de registre existe et contredit §3

Le plan §3 affirme le fichier registre « absent du dépôt » et fait du
contrôle anti-doublon un lot à créer. Or `registre-outils-prototype.md`
et `yourcut/catalogue/registre_outils/validation.py` existent (31 tests
relancés ici : OK) et le plan ne les cite jamais. Conséquences mesurées,
pas théoriques :

1. **Preuve §3 impossible telle qu'écrite** : « quasi-homonyme
   Jaro-Winkler ≥ 0,90 » en erreur rejette les noms canoniques du plan
   lui-même (`render_estimate_size`/`_time` = 0,960, mesuré par le
   prototype, qui en fait un avertissement sauf même verbe + même nombre
   de segments). Le plan §3 propose ces deux noms et exige le contrôle
   qui les rejette. Reprendre l'écart assumé du prototype ou le réfuter
   avec mesures — pas l'ignorer.
2. **Statuts inventés sans sémantique budget** : le prototype connaît
   `branche|canonique|ui_only|deprecie`, plafond = branche + canonique.
   Le plan ajoute `canonique_v2`, `propose_hors_v2`, `alias` sans dire
   lesquels comptent au plafond 120, à la cible V2, ni à l'enveloppe.
   Dans le prototype, un statut inconnu n'est ni rejeté ni compté :
   appliqué tel quel, `propose_hors_v2` et `canonique_v2` passeraient
   **hors budget en silence** — le défaut même que §1–2 corrigent.
   Manque aussi le statut des noms maturité planifiés mais hors V2
   (`system_encoder_list`, +15) : `propose_hors_v2` confond « planifié
   maturité » et « spéculatif » (447, 475).
3. **Noms `propose_hors_v2` invalides au validateur** : exécuté ici,
   `color_skin_detect` (447), `color_chroma_denoise` (475) et
   `color_pick` (444) sont rejetés `verb_not_closed` ; 450/451 pluriels
   et 460–466 noms à point ne passent qu'en alias connu, dont le format
   de clé (nu ou `yourcut.`-préfixé) n'est écrit nulle part — le
   prototype normalise, le plan doit le dire. Un statut ne dispense pas
   d'un nom valide ou d'un alias déclaré : sinon le contrôle §3 rejette
   la table §3. Idem 446 : « `color_update` + preset HSL » réintroduit
   le « + » banni pour 453 ; trancher avant le gel, pas « si B le prouve »
   sans date ni preuve nommée.
4. **453 perd `lut_import`** : la matrice nomme `yourcut.lut_import`,
   le plan mappe vers `asset_import` + `lut_list` secondaire sans écrire
   `kind=lut` ni le sort de list/remove/export de la bibliothèque LUT.
   Si `asset_import` absorbe, le discriminant et la frontière fichier
   (renforcée, §6) doivent être écrits ; sinon un geste disparaît.

Correction demandée : §3 réécrit sur le prototype (ce qui existe, ce qui
reste : branchement `build_matrix.py`, `registre-outils.json`, champs
palier/enveloppe), table statut → comptage (plafond/V2/enveloppe),
noms proposés passés au validateur avec sortie jointe.

## 3. Bloquant — approbation conditionnelle sans mécanisme (§6)

`scopes.py` classe statiquement, un niveau par outil
(`TOOL_APPROVAL`). Or §6 classe par argument : `publish_create`
renforcée « dès `visibility=public`, programmé ou envoi réel »,
`publish_update` selon l'état, `job_priority_set` selon le projet,
`thumbnail_generate` selon modèle local/externe (« renforcée **ou
refus** » : deux issues, aucune tranchée). Le plan dit « scope déclaré
différent, écrit au gel » mais ne nomme ni le mécanisme d'enforcement
(précédent : le gestionnaire de jobs pour `job_start`/`job_cancel`,
write/none) ni son propriétaire, et sa preuve — exhaustivité registre ↔
`TOOL_SCOPES`/`TOOL_APPROVAL` — **passerait au vert pendant que la
condition n'est appliquée nulle part**. Cas limites non classés :
`visibility=unlisted` (partage externe sans être « public »),
`publish_update` qui **fait passer** un brouillon en public,
`qa_file_check` en read/none alors que §6 fait de la frontière fichier
entrant un critère renforcé (quel `file_ref` est accepté ?),
`template_apply` en write/plan alors qu'il rend un fichier comme
`render_batch_create` (renforcée « comme `render_create` ») — l'exception
héritée de `render_create` est dite, pas son extension ou non aux
rendus métier. Et la preuve « aucun outil du registre sans scope »
déborde la table : `marketplace_item_list`, `plugin_list`,
`metadata_get/update`, `integration_handoff_create`, les 12 autres
collaboration, `automation_rule_*`, `project_archive_*`,
`system_capability_list` (quasi-homonyme de `system_encoder_list`,
jamais listé §3) et les `propose_hors_v2` du §2 ci-dessus n'y sont pas.

Correction demandée : mécanisme d'approbation par argument nommé
(enforcement + propriétaire + test qui échoue si la condition saute),
`unlisted` et transitions d'état classés, périmètre de la preuve réduit
à la table ou table étendue au registre entier.

## 4. Bloquant — idempotence template : clé qui collisionne (§4)

La clé = hash(template_id + version + props + format/fps/durée) omet
`project_id`, `input_asset_id` et `reduced_motion` du contrat D
(plan d'origine §3.1) : le même titre appliqué dans deux projets, ou
deux fois volontairement dans le même montage, rejoue le même job/asset
— collision silencieuse, exactement l'échec « appareil réel » à éviter.
« Même clé avec paramètres différents = refus typé » est tautologique si
la clé est le hash des paramètres ; si la clé est fournie par l'appelant,
le dire et borner sa durée de vie. Rejeu après `failed/cancelled` non
défini (le même job mort pour toujours ?), `pair_hash` non défini,
asset `pending` visible ou non dans `asset_list`, annulation d'un lot
`render_batch_create` exigée en non-régression (« lot annulé en entier »)
mais aucune route : pas de `batch_id` au retour, `job_cancel` est unitaire.
`publish_create → {publish_id, job_id?}` laisse le `?` dans le schéma gelé.
`job_start` « réservé aux kinds sans outil métier » sans registre des
kinds ni approbation par kind : un kind rendu/voix sans outil métier
contournerait le renforcé (le gestionnaire de jobs l'empêche aujourd'hui
pour les kinds sensibles — à écrire comme exigence, pas à supposer).
Enfin `kind` redéfini en catégorie réelle casse l'absorption
`genre_profile_* → template_apply(kind=genre)` du registre et le
discriminant `kind` du prototype : qui porte genre/workflow/broadcast
demain, et `lower-third` → `lower_third` est une conversion à écrire.

Correction demandée : clé scopée projet + tous les paramètres du contrat,
sémantique de rejeu après échec, retour batch avec `batch_id` et
annulation de lot, registre des kinds de `job_start` avec approbation
par kind, sort de `kind=genre` écrit.

## 5. Cohérence — ordre circulaire et gel conditionnel (§1, §2, §7)

- L'ordre d'application fait prouver les sommes §1–2 « par script »
  avant §3, qui crée le script : inverser (registre + contrôle d'abord,
  ou sommes prouvées à la main puis re-prouvées par le contrôle).
- §7 autorise le gel P0-7 avec P1-9/P1-10 non tranchées (« lectures
  conditionnelles ») alors que §1 exige le scénario « retenu après
  P1-9 » comme preuve de fermeture : un gel ne peut pas à la fois
  exiger le chiffre retenu et s'en passer. Dire ce qui est gelé sans
  Nlox (noms, statuts, schémas) et ce qui reste ouvert (total, scopes
  publish), ou attendre les décisions.
- Révision d'enveloppe §2 : « somme ≤ enveloppe révisée » est
  tautologique si l'enveloppe est révisée à la somme (19 = tous les
  candidats retenus, zéro marge, A/C toujours non alloués). La preuve
  doit porter sur la contrainte qui mord : cible V2 ~72 par palier et
  plafond 120, avec un décideur unique (coordinateur **ou** Nlox, pas
  « coordinateur/Nlox »).
- §5 : migration des plans approuvés (`gain_db`/`intensity`) — si le
  hash change, le plan approuvé ne l'est plus : ré-approbation exigée,
  à écrire, sinon la migration modifie en silence ce que l'utilisateur
  a approuvé. `scope_probe` « refuse **ou** re-mesure » un état périmé :
  un outil read/none qui re-rend en silence est un effet de bord ;
  trancher. Inventaire de quantification : A produit, mais aucun lot
  ni échéance pour A, alors que B0/D4 en dépendent.
- §1 lots uniques : `export_preview` prouvé en E2 mais consommé en E0
  « sans enregistrer » — la preuve E0 est alors interne, pas MCP ; le
  dire, sinon E0 prétend une route prouvée qu'aucun client n'a appelée.
  877 mappé `render_estimate_time` alors que l'id est le temps
  **restant pendant** rendu (= `eta_ms` de `job_status` selon le plan
  lui-même) : `ai_tool` de 877 devrait être `job_status`, ou scinder l'id.

## 6. Corrections demandées au plan (ciblées, par propriétaire)

1. **Coordinateur/registre** : §3 réécrit sur le prototype existant,
   écart Jaro-Winkler repris ou réfuté, table statut → comptage,
   ordre d'application dé-circularisé, périmètre du gel sans décisions
   Nlox écrit, contrainte d'enveloppe non tautologique.
2. **B** : noms `propose_hors_v2` valides au validateur (sortie jointe)
   ou alias déclarés au format écrit ; 446 tranché ; 453 `kind=lut` et
   sort de la bibliothèque LUT écrits.
3. **D + coordinateur jobs** : clé d'idempotence scopée et complète,
   rejeu après échec, `batch_id`/annulation de lot, registre des kinds
   `job_start`, sort de `kind=genre`, `pair_hash` défini ou retiré.
4. **Registre + B/D/E** : mécanisme d'approbation par argument
   (enforcement, propriétaire, test négatif), `unlisted`/transitions
   classés, `qa_file_check` et `template_apply` justifiés contre le
   critère, preuve §6 ramenée à son périmètre réel.
5. **Coordinateur + B/D/A** : ré-approbation si migration change le
   hash, `scope_probe` refuse-ou-re-mesure tranché, lot/échéance A pour
   l'inventaire, 877 remappé.

## 7. Non vérifié par cette QA (explicite)

- Aucun code de production exécuté ni rendu ; seuls le validateur
  prototype (31 tests, noms §2) et l'arithmétique ont été exécutés/
  recomptés. Catégories des 8 templates moteur, deltas A +2 / C +3,
  308 effets / 3 283 paramètres, routes `blocked` : repris des plans,
  non re-prouvés, comme dans le plan audité.
- `integration-a/c/f/g` non relus en entier ; l'absence de classification
  §6 pour leurs noms est constatée contre le registre §5.5, pas contre
  leurs plans.
- Les décisions P0-9/P1-9/P1-10 restent à Nlox ; cette QA ne choisit
  aucun scénario et ne gèle aucun nom, statut ou compteur.
