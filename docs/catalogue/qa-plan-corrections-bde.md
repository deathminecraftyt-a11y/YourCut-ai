# QA critique — `plan-corrections-bde.md` (critic-loop, lecture B/D/E + registre)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture croisée :
`plan-corrections-bde.md`, `qa-integration-bde.md`, `integration-b.md`,
`integration-d.md`, `integration-e.md`, `plan-registre-outils.md`,
`decisions-nlox-v2.md` (P0-7, P0-9, P1-9, P1-10), `synthese-integration.md`
(§2, §4), `MATRICE-1320.md` (ids 432–475 et ids E cités), noms existants
lus dans `yourcut/mcp/scopes.py`. Angles : compteurs, noms, template,
dépendances.

## Verdict

**Conditionnel — le plan corrige bien les 7 incohérences de la QA B/D/E
sur le papier, mais il n'est pas encore gelable tel quel.** Propriétaires,
preuves de fermeture et conditionnalité aux décisions Nlox sont la bonne
forme, et l'arithmétique de base est exacte (§1). Restent **6 points
bloquants avant gel P0-7** : (1) le total V2 « 70 » mélange budget
maturité et séquence de vagues et exclut en silence des noms que le plan
lui-même fait coder par E/D ; (2) l'enveloppe +10 est déjà saturée par
les seuls noms cités, avant plugins/marketplace ; (3) la table `ai_tool`
du §7 est incomplète et sa preuve de fermeture est impossible pour les
ids hors vague ; (4) l'arbitrage template laisse le `kind` sans mapping
pour les templates réels et le retour job de `template_apply` non défini ;
(5) deux preuves du §6 se contredisent (flottants B/D contre dépréciation
du kind `color`) et l'ordre couleur/effets/export crée une dépendance
circulaire avec E0 non séquencée ; (6) le critère d'approbation renforcée
n'est pas appliqué à tous les outils destructeurs/externes nommés.
Aucun n'exige de refaire le plan : ce sont des lignes à ajouter ou à
corriger avant le gel, pas après le premier lot codé.

## 1. Vérifié correct (passe exactitude)

- **Compteurs de base** : B = +5 (3 read, 2 write/plan) + `color_update`
  étendu = 6 documentés, B4.1 « 4 nouveaux » est bien l'erreur (§1.1) ;
  couverture B 29 couverts + 467 optionnel + 14 hors vague = 44 ids
  (432–475), et retirer `lut_compare` rend bien 456 non couvert.
  D = +2 templates. Séquence synthèse 38 + 2 + 5 + 3 + 2 = 50 avant E,
  50 + 19 = 69, + 1 F = 70, + 13 collaboration = 83 : additions exactes.
  Budget maturité 38 + 9 + 7 + 13 + 3 + 8 + 10 + 15 = 103, plafond 120.
- **Tableau E après P0-9 A** (§4) : domaine 16 = 0/44/9/6/1 = 60,
  total E = 0/149/27/12/5 = 193. Exact, et la double lecture tant que
  P0-9 n'est pas tranché est la bonne posture.
- **Les 19 noms E** (§5.1) : 9 export/rendu/jobs + 7 publication + 3 QA
  = 19 noms réellement listés, tous présents dans le registre §5.1–5.4,
  verbes finaux dans la liste fermée (`_preview`, `_estimate_size/time`,
  `_set` réservé, `_create`, `_import`, `_get`, `_update`, `_cancel`,
  `_generate`, `_check`, `_list`). Affectation aux lots E0–E4 cohérente
  avec les lots qui créent la fonction (848 → `preset_*` en E2,
  876 → `job_priority_set` en E1, porte QA → `qa_check` en E3).
- **Noms B/D proposés** (§2) : `scope_probe`, `lut_probe`,
  `color_match_apply`, `template_list`, `template_apply` respectent
  objet singulier + verbe final de la liste fermée ; `lut_list`,
  `lut_apply` conformes non touchés ; formes nues `job_status`/
  `job_cancel` à préfixer sans renommage d'outil : correct.
- **Dépendances reprises** : gel P0-7 cité en tête de chaque plan (§0),
  quantification flottants commune (§6.1), jobs pour le rendu template
  (§6.2), double route couleur, ordres B0/B1 et E0/E1, P1-10 dans E4,
  fuite de chemin LUT, preset hostile : les 9 dépendances de la QA §4
  et les vigilances §5 ont chacune un propriétaire et une preuve.
- **Honnêteté** : décisions A présentées comme non tranchées, compteurs
  conditionnels dits conditionnels, §9 non-vérifié explicite. Conforme
  à la QA d'origine, qui supposait les mêmes recommandations.

## 2. Compteurs — le « 70 » mélange deux comptabilités

1. **Composition du 70 non dite, coïncidence trompeuse.** Le registre
   §4 construit la cible V2 ~72 comme 38 + export 9 + publication 7 +
   collaboration 13 + QA 3 = 70. Le plan §1.3 construit un autre 70 :
   38 + A2 + B5 + C3 + D2 + E19 + F1, où les 13 de A–D/F remplacent
   exactement les 13 collaboration `ui_only`. Le chiffre est le même,
   la surface ne l'est pas. Sans table de composition, un lecteur
   additionnera plus tard collaboration (13) **et** les vagues A–F
   comme si le 70 du registre les contenait déjà — le plan le prévoit
   pour P1-9 (~83) mais ne dit pas que c'est un remplacement, pas un
   sous-ensemble. À écrire au §1.3.
2. **`share_link_create` compté sous condition contradictoire.** §1.3
   inclut le +1 de F dans le 70 « uniquement si la collaboration reste
   `ui_only` », or `share_link_create` est un outil de la famille
   collaboration du registre (§5.3), que la synthèse conditionne à
   P1-4/P1-9. Strictement `ui_only` : total 69. `share_link_create`
   branché : la collaboration n'est plus entièrement `ui_only`, c'est
   une exception à nommer comme telle, avec sa décision propriétaire.
3. **Noms codés par E/D hors du 70.** §5.2 constate que
   `system_encoder_list` (budget système +15) relève fonctionnellement
   de E2 et qu'`integration_account_list` (enveloppe +10) relève de
   E4/F, puis conclut « le total global est le même ». Vrai pour le
   budget maturité 103, **faux pour la séquence V2 du §1.3**, qui ne
   contient ni l'enveloppe système ni l'enveloppe +10 : si E code ces
   deux noms en V2, le compteur `tools/list` monte de 2 quel que soit
   le propriétaire, et `template_create`/`template_delete` (§3.3,
   « D différé » recommandé) ajoutent encore 2 : **70 → 74**, au-dessus
   de la cible ~72 que §1.3 déclare compatible. Le gel doit trancher
   pour chacun de ces 4 noms : dans V2 (et le total est révisé) ou
   hors V2 (et la vague qui les code ne les enregistre pas). Propriétaire
   et enveloppe ne suffisent pas ; il faut le palier (V2/maturité).
4. **Enveloppe +10 saturée avant d'être allouée.** §1.3 range dans
   l'enveloppe média/templates/intégrations +10 : les 5 outils B, les
   2 D, `template_create`/`template_delete` (§3.3) et
   `integration_account_list` (§5.2) = **10/10**, avant
   `marketplace_item_list/install`, `plugin_list/install/update/remove`
   et le reste média/métadonnées que le registre met dans la même
   enveloppe. Le plan dit « plausible, non prouvé » ; l'arithmétique
   dit impossible en l'état. Et §1.3 y ajoute « avec A/C », alors que
   la QA §3.5 répartissait sur +10 **et** +15 (C audio relève du +15,
   A du +8 projet ou du +15, à dire). Correction : allocation écrite
   nom par nom au gel, ou enveloppes révisées explicitement — pas
   « ventiler au gel » sans montrer que la somme tient.
5. **Double propriétaire de lot en E.** §5.1 affecte `export_preview`
   à « E0 (routes) / E2 (réglages) » et `render_batch_create` à
   « E1 (socle), exercé en E5 », alors que §5 exige d'enregistrer
   chaque outil au lot qui le prouve et §5.2 « exactement une vague
   propriétaire ». Même exigence au niveau lot : un lot enregistre et
   prouve, l'autre consomme. Sinon le delta du lot est invérifiable,
   le défaut même corrigé pour la vague.

## 3. Noms et `ai_tool` — table incomplète, preuve impossible

1. **§7 ne couvre qu'une partie des fantômes B.** La matrice nomme
   encore, dans les ids couverts ou hors vague : 441–445 et 448
   `yourcut.color_update sections.… (propose)` (texte libre, viole la
   règle « `ai_tool` = nom nu seul » que §7 cite), 444
   `yourcut.color_pick`, 446 `color_skin_correct`, 447
   `color_skin_detect`, 449 `color_replace` (verbe hors liste), 450
   `color_nodes_set` / 451 `color_layers_set` (pluriels), 454
   `lut_create`, 458 `yourcut.color.harmonise_shots` et 459–466 noms
   à point (`color.match_cameras`, `color.set_aces_pipeline`…), 472
   `hdr_monitoring_status`, 473 `display_calibration_plan` (`_plan`
   banni), 475 `color_chroma_denoise`. La table du §7 n'en traite que
   7 lignes. Or B prétend couvrir 432–448 par `color_update` alors que
   446 est `a_creer` et 447 nomme un outil de lecture distinct :
   absorbés ou non, le gel doit le dire id par id, sinon le contrôle
   anti-doublon rejettera la matrice entière au premier passage.
2. **Preuve de fermeture §7 contradictoire pour les hors-vague.**
   « Zéro `ai_tool` sans outil gelé ou existant » ne peut pas tenir
   pour les 14 ids hors vague B (et leurs équivalents D/E) tant que
   leurs `ai_tool` fantômes restent en matrice : « hors-vague
   explicite » est prévu pour l'outil gelé sans id, pas pour l'id
   sans outil. Il manque un statut registre pour ces noms (alias
   déclaré, `ui_only`, ou proposition hors V2 marquée comme telle,
   cf. registre §7–8) — à décider au gel, sinon la preuve annoncée
   échouera et sera contournée en silence.
3. **453 : un id, deux outils.** §7 mappe 453 vers
   `asset_import` + `lut_list` « selon le geste », mais une ligne de
   matrice porte un seul `ai_tool` nu. Choisir le geste principal et
   mettre l'autre en champ séparé, ou scinder l'id : le plan doit
   trancher, pas laisser « + » dans la cellule.
4. **D et E sans table.** §7 donne la règle pour D/E mais aucune ligne :
   côté E, la matrice nomme `export_h264/hevc/av1` (771–773),
   `project_create (width=1920,height=1080)` en texte libre (819),
   `export_profile_create` (848), `job_set_priority` (876, l'alias
   rejeté du registre P0.5), `job_status` nu (877), `render_estimate`
   ambigu (878). Ce sont exactement les ids que §4–§5 recalculent :
   la table de renommage E doit exister dans le plan, comme celle de B,
   sinon chaque lot E réinvente le mapping. Idem D (ids effets/
   templates non listés).
5. **Points d'interrogation dans les noms à geler.** `scope_probe
   (kind=…|gamut?)` (§2) et 467 « si le gamut est inclus » (§7)
   laissent le schéma ouvert ; la matrice dit « scope CIE absent »
   pour 467, donc l'inclusion en B1 n'est pas qu'une décision de nom,
   c'est un développement moteur non chiffré. Geler sans `gamut`, ou
   chiffrer le lot. Même remarque : `_probe` au registre = « lecture
   technique détaillée d'un fichier » ; `scope_probe` mesure une
   séquence rendue et `lut_probe` compare ≥2 assets — justifications
   acceptables, mais à écrire au registre comme extensions de sens,
   sinon le prochain `_probe` héritera d'une sémantique floue.
6. **Quasi-homonymes non examinés.** Le plan n'audite pas les noms E
   contre l'existant : `export_preview` face à `preview_frame`/
   `plan_preview`, `qa_catalog_list` face à `effect_catalog`/
   `template_list`, `preset_*` face à `template_*`,
   `publish_metadata_generate` face aux futurs `metadata_*`,
   `render_status` existant face à `job_status`. Le contrôle
   anti-doublon du registre §8.3 (Jaro-Winkler ≥ 0,90) les signalera
   peut-être ; les descriptions d'outils devront les distinguer.
   À lister au gel plutôt qu'à découvrir au contrôle.

## 4. Template — arbitrage juste, schéma pas encore gelable

1. **`kind` dérivé sans mapping réel.** §3.1 fait de `kind`
   (intro/outro/workflow/broadcast/genre) un champ renvoyé par
   `template_list` pour les 6 Quantum + 8 moteur. Or les 6 Quantum
   sont 2 titres, 2 lower-thirds, 2 outros : « lower-third » n'a pas
   de `kind` dans la liste, « titre » → intro est un choix non écrit,
   et les catégories des 8 moteur ne sont pas énumérées. Les
   `genre_profile_*` déclarés « templates `kind=genre` listés comme
   les autres » n'existent dans aucun des deux catalogues : les lister
   suppose de créer des templates genre (propriétaire, ids, nombre
   non dits) ou de lister du vide. Le gel doit contenir la table
   template_id → kind/source pour les 14 réels, et le statut des
   genre (créés, différés, ou `kind` retiré).
2. **Retour de `template_apply` non défini.** §3.2/§6.2 en font un job
   persistant produisant un asset alloué par l'hôte, mais le schéma
   gelé ne dit pas ce que l'appel retourne (job_id ? output_asset_id
   réservé avant rendu ? les deux ?), ni comment l'idempotence évite
   deux assets sur rejeu, ni l'état de l'asset pendant/ après échec,
   ni le lien `pair_hash` aperçu. Même question, non posée, pour
   `render_batch_create` et `publish_create` face au `job_start`
   existant : trois routes de création de job coexistent sans règle
   (qui crée le job, qui l'annule, quel scope). À geler avec le schéma,
   pas à l'implémentation D étape 5.
3. **Props et durée : bornes sans format.** `template_list` renvoie
   « props éditables bornées, formats et durée » sans format de schéma
   (types, défauts, bornes, version), et `template_apply` prend une
   durée alors que le template a la sienne : durée demandée contre
   durée intrinsèque, qui gagne et avec quel refus typé ? Le refus
   preset hostile (§3.5) est bien ajouté, mais pas le template hostile
   (`.ectemplate`/Essential Graphics importé, props hors bornes à la
   définition) que `template_create` différé rendra possible.
4. **`template_create/delete` différés sans statut matrice.** §3.3
   recommande « D différé, après les 6 rendus prouvés » : différé dans
   V2 ou hors V2 change le total (§2.3 ci-dessus) et les ids matrice
   qui les nomment restent fantômes entre-temps (§3.2). Une seule
   phrase de statut au gel ferme les deux.

## 5. Dépendances — deux contradictions internes, un ordre circulaire

1. **Preuve flottants contre dépréciation couleur.** §6.1 exige de
   prouver le même paramètre flottant écrit via B (`color_update`) et
   via D (`effect_add`/`effect_update` typés) avec le même encodage
   hashé ; §6.4 recommande de déprécier le kind `color` de
   `effect_add` vers `color_update`. Si la dépréciation est retenue,
   il n'existe plus de paramètre commun B/D à comparer : la preuve
   devient un test unitaire de l'encodeur commun (acceptable, mais à
   réécrire), ou elle porte sur `gain_db`/`intensity` historiques.
   Trancher les deux ensemble au gel.
2. **Quantification : règle sans inventaire.** « Milli-entiers par
   défaut, exceptions plus fines listées par paramètre/section »
   (§6.1) ne dit ni qui produit l'inventaire (3 283 paramètres D +
   sections B + keyframes A), ni le traitement de `-0`, des défauts
   omis contre explicites, de l'ordre des sections, ni de la
   conversion `lut_apply` intensity 0..1 → 0–200 dans le hash.
   Sans ces cas, deux encodages « conformes » peuvent encore diverger.
   Propriétaire de l'inventaire et cas limites à nommer avant B0.
3. **Ordre couleur/effets/export : invalidation absente.** L'ordre
   source → D → B → `scope_probe` → E (§6.3) est cohérent avec
   l'architecture décrite, mais le plan ne dit pas ce qui invalide
   quoi : modifier la pile D après une mesure B, ou la couleur B
   après le rendu de la comp hôte, laisse-t-il un média de clip périmé
   que `scope_probe` et l'export liraient comme courant ? Version/
   hash de la sortie D dans l'état du clip, et re-mesure obligatoire,
   sont à écrire avec l'ordre. Idem pour un asset template inséré
   comme clip puis passé sous D+B : l'ordre s'y applique-t-il ?
4. **E0 prouvé avec D+B : dépendance circulaire non séquencée.**
   §6.3/§8 exigent l'ordre écrit « avant E0 » et un export E0 sur
   montage réel avec effets D + couleur B. Mais dans la synthèse, E0
   (étape 6) suit A–D (étape 5) dont le pont D est l'étape la plus
   lourde, et E0 est le prérequis des routes de tout E : si le pont D
   glisse, E0 est-il bloqué, ou prouvé en deux temps (routes sur
   timeline nue, puis re-preuve D+B avant E7) ? Le plan doit choisir ;
   en l'état, la première preuve « appareil réel » peut bloquer toute
   la vague E. Même flou §6.2 : le socle jobs (C0/E1, étape 4) bloque
   le rendu template D, mais §8 ne séquence pas C0/E1 avant D étape 5
   et laisse le propriétaire « E/C » double.
5. **Gel sans mécanisme.** §0/§8 font du gel P0-7 le bloqueur de tout
   codage, avec pour preuve « le contrôle anti-doublon passe ». Or ce
   contrôle n'existe pas : le registre §8 le propose dans
   `build_matrix.py` avec un `registre-outils.json` « non appliqué ».
   Qui crée le fichier registre et le contrôle, dans quel lot, avant
   quel premier enregistrement ? Sans propriétaire, le gel est une
   ligne citée dans trois plans, pas une porte. Idem classification
   `scopes.py` des 5+2+19 noms : aucun lot ne la porte nommément.
6. **Approbation renforcée : critère non appliqué partout.** §6.5
   propose « envoi externe, visibilité publique ou destruction =
   renforcée » mais ne l'applique qu'à `publish_create`/
   `publish_cancel`. Restent non classés selon le critère :
   `preset_delete`, `template_delete` (destruction),
   `interchange_import` (frontière fichier, comme `asset_import`
   renforcé existant), `publish_update` sur publication déjà publique,
   `thumbnail_generate`/`publish_metadata_generate` (production par
   modèle, coût externe éventuel), `job_priority_set` (réordonne les
   jobs d'autrui dans un store multi-projets). Et si P1-10 A est
   tranché, `publish_create` prépare un paquet au lieu d'envoyer :
   même nom, effet différent — le registre §1.1 exige alors un scope
   déclaré différent selon le périmètre, à écrire au gel, pas seulement
   « le nom ne change pas ».

## 6. Corrections demandées avant gel (ciblées, par propriétaire)

1. **Coordinateur/registre** : table de composition du total V2
   (remplacement collaboration ↔ vagues A–F dit explicitement),
   statut `share_link_create`, palier V2/maturité des 4 noms
   `system_encoder_list`, `integration_account_list`,
   `template_create`, `template_delete` avec total révisé si V2 ;
   allocation nom par nom des enveloppes +10/+15/+8 montrant que la
   somme tient ; propriétaire et lot du fichier registre + contrôle
   anti-doublon ; statut registre des `ai_tool` hors vague.
2. **Vague B** : table `ai_tool` complète 432–475 (y compris texte
   libre 441–448, hors-vague 449–475, geste principal de 453, statut
   446/447) ; `scope_probe` gelé sans `gamut?` ou lot gamut chiffré ;
   extensions de sens `_probe` écrites.
3. **Vague D + registre** : table template_id → kind/source des
   6 + 8 réels, statut des templates genre, format de schéma des
   props, règle durée demandée/intrinsèque, retour job et idempotence
   de `template_apply`, refus template hostile.
4. **Vague E** : un seul lot propriétaire par outil
   (`export_preview`, `render_batch_create`) ; table de renommage
   `ai_tool` des ids cités (771–773, 819, 848, 876–878 au minimum) ;
   séquence E0 en un ou deux temps vis-à-vis de D+B écrite.
5. **Coordinateur + B/D/E** : preuve flottants réconciliée avec la
   dépréciation du kind `color`, inventaire de quantification et cas
   limites (`-0`, défauts, ordre, conversion LUT) ; invalidation
   D→B→mesure→export ; propriétaire unique du socle jobs et sa place
   avant D étape 5 ; classification d'approbation de chaque nom
   nouveau selon le critère §6.5, y compris `publish_create` sous
   P1-10 A.

## 7. Non vérifié par cette QA (explicite)

- Aucun code exécuté, aucun test relancé, aucun rendu : lecture croisée
  documentaire, arithmétique recomptée, présence de noms vérifiée par
  recherche dans les fichiers cités. Les constats techniques repris
  des plans (38 outils, 308 effets / 3 283 paramètres, 6 + 8 templates,
  routes `blocked`) ne sont pas re-prouvés ici.
- `integration-a.md`, `integration-c.md`, `integration-f.md`,
  `integration-g-securite.md` non relus en entier : deltas A +2, C +3,
  F +1 et l'enveloppe d'appartenance de A/C sont repris de la synthèse
  et du registre, comme dans le plan audité.
- Les décisions P0-7/P0-9/P1-9/P1-10 restent à trancher par Nlox :
  cette QA suppose les recommandations A là où un compteur en dépend
  et le dit ; P0-9 option B (stricte, compteur 9–11) ou C (23 gardés)
  changerait le tableau E du §4, pas les bloquants §2–§5 ci-dessus.
