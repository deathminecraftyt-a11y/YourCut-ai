# QA critique — `plan-corrections-qa-qa-bde.md` (critic-loop, lecture QA B/D/E + registre prototype)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture croisée :
`plan-corrections-qa-qa-bde.md` (le plan audité ici),
`qa-plan-corrections-qa-bde.md` (verdict conditionnel, 5 corrections),
`registre-outils-prototype.md` + `yourcut/catalogue/registre_outils/`
(validation exécutée, 31 tests OK), revérifiés par exécution contre
`yourcut/mcp/scopes.py`, `yourcut/mcp/jobs.py`, `docs/catalogue/build_matrix.py`,
`yourcut/templates/index.json` et les lignes sources de la matrice
(`docs/catalogue/agents/agent-*.json`, ids 444–475, 876–878). Angles
critic-loop : exactitude, cas limites, sécurité/approbation, cohérence,
échec sur l'appareil réel. Rien ici ne gèle un nom, un compteur ou une
décision Nlox (P0-9/P1-9/P1-10 restent à lui).

## Verdict

**Conditionnel — le plan répond aux 5 corrections de la QA sur le papier
et ses noms de remplacement passent le validateur, mais il ne doit pas
être appliqué tel quel : ses mécanismes neufs (statuts, résolveur
d'approbation, idempotence scopée) sont décrits au niveau du contrat,
pas au niveau où le code existant les contredit déjà, et sa preuve de
fermeture (« contrôle vert sur la matrice entière ») déborde le périmètre
B/D/E sans propriétaire.** Aucune des 5 corrections d'origine n'est
oubliée ; ce sont des défauts de second ordre, dans les corrections
elles-mêmes. **6 corrections au plan avant application** (§2–7),
toutes par le propriétaire du plan, aucune ne rouvre les arbitrages Nlox.

## 1. Vérifié correct (passe exactitude, exécutée ici)

- **Reproduction §1 exacte** : `validate_registry` ne compte que
  `branche|canonique` ; un statut inconnu n'est ni rejeté ni compté
  (121 entrées `propose_hors_v2` : `tool_count=0`, aucun
  `budget_exceeded`) ; une entrée `ui_only` au nom illisible
  (`pas un nom!!`) passe sans erreur (`continue` confirmé).
  `color_skin_detect`, `color_chroma_denoise`, `color_pick` rejetés
  `verb_not_closed` ; 31 tests du prototype relancés : OK.
- **Noms de remplacement §1c/1d valides** (exécuté, `is_new=True`) :
  `color_skin_probe` (read), `color_denoise_update`, `color_sample_probe`
  (read), `color_node_update`, `color_layer_update`, `color_skin_update`,
  `lut_list` (read), `lut_remove` (destructive), `lut_export` — tous `ok`.
- **Jaro-Winkler §1b** : `render_estimate_size`/`_time` = 0,960 et
  `system_capability_list`/`system_encoder_list` = 0,824, remesurés
  identiques ; la règle reprise du prototype est la bonne.
- **Alias clé nue §1c** : clé `color_nodes_set` résout les références
  `color_nodes_set` et `yourcut.color_nodes_set` ; clé préfixée
  `yourcut.color_nodes_set` échoue (`plural_object`) — l'asymétrie
  dénoncée est réelle et le format prescrit est le bon.
- **`scopes.py` §2** : 16 read + 22 write = 38, 5 renforcés, inconnu
  refusé ; `job_start`/`job_cancel` en write/none, sensibles refusés
  par `jobs.py`. **877 §5** : la matrice dit bien `yourcut.job_status`
  (ETA pendant rendu), pas `render_estimate_time` — remappage juste
  (mais voir l'unité, §7).

## 2. Bloquant — statuts : table sans invariants, alias en double mécanisme (§1)

La table statut → comptage est le bon objet, mais elle ne ferme pas ce
qu'elle ouvre :

1. **Combinaisons incohérentes non interdites.** `palier`, `enveloppe`,
   `proprietaire`, `registered` sont « obligatoires par entrée » sans
   invariants statut × palier × registered : `canonique_v2` +
   `palier=hors`, `branche` + `registered=false` (compté et listé
   quand même ?), `canonique_v2` + `registered=true` (listé non,
   dit la table — alors qui fait foi, le statut ou le booléen ?),
   `propose_hors_v2`/`alias` avec quelle `enveloppe` (la table dit
   « non », le champ est obligatoire : `null` admis ?). Sans table
   d'invariants rejetée en `unknown_status`-like fail-closed, le
   comptage redevient déclaratif : on choisit la ligne qui arrange.
2. **`alias` existe déjà, ailleurs.** Le prototype porte les alias en
   paramètre séparé (`aliases={alias: cible}`, contrôles
   `alias_shadow`/`alias_target_unknown`), pas en entrées du registre.
   Le plan en fait un statut d'entrée sans dire si le paramètre
   disparaît. Exécuté : une entrée `{"name":"color_nodes_set",
   "status":"alias"}` est rejetée `plural_object` par le validateur
   de noms — précisément les alias réels (pluriels, noms à point)
   sont invalides comme entrées. Deux mécanismes, aucun ne dit lequel
   survit ; la cible canonique obligatoire n'a pas de champ nommé.
3. **`propose_hors_v2` illimité.** Hors plafond, hors enveloppe,
   citable par `ai_tool` avec propriétaire + échéance de revue : rien
   ne borne le nombre, rien ne dit ce qui se passe à échéance dépassée
   (rejet au contrôle ? simple avertissement ?), rien n'empêche de
   garer en `propose_hors_v2` ce qui devrait compter, puis de le
   brancher. Le statut anti-fuite crée une fuite lente, légale.
   Même question, moindre, pour `alias` illimité.
4. **Non-régression §1 fausse en l'état.** « Les 31 tests restent
   verts, fixtures P0 inchangées » : le test existant
   `test_ui_only_et_deprecie_hors_plafond` pose une entrée `deprecie`
   **sans** `registered` et attend `tool_count=120`. Avec champ
   obligatoire, ce test casse (ou `registered` défaut `false` en
   silence, contraire au fail-closed) ; avec `deprecie` +
   `registered=true` compté au plafond, la sémantique du prototype
   change. C'est peut-être le bon changement, mais il doit être nommé
   comme modification de tests/fixtures, pas comme non-régression.
5. **Registre vide = tout passe.** Exécuté :
   `validate_ai_tool_reference("yourcut.color_skin_probe", [], {})`
   est `ok` (le contrôle ne mord que si `known` est non vide). Le
   branchement `build_matrix.py` « exit ≠ 0 sur `ai_tool` sans
   statut » doit aussi échouer si le fichier registre est absent,
   vide ou illisible — sinon l'étape 0 peut être « verte » sur un
   registre fantôme. Non écrit.

Correction demandée : invariants statut × palier × registered ×
enveloppe rejetés fail-closed, un seul mécanisme d'alias (celui du
prototype, ou migration écrite), borne ou expiration effective de
`propose_hors_v2`, tests à modifier nommés, registre absent/vide =
échec du contrôle.

## 3. Bloquant — fermeture hors périmètre : la matrice entière n'est pas B/D/E (§1, §6)

Compté ici sur les 1 320 lignes sources : **1 187 valeurs `ai_tool`
distinctes, 0 `ui_only`, 94 valeurs composées** (`+`, `/`, espaces,
`;`, annotations « (propose) »…). L'étape 0 branche `build_matrix.py`
en exit ≠ 0 sur tout `ai_tool` sans statut, et §6 ferme sur « contrôle
vert sur la matrice entière » : appliqué tel quel, le contrôle échoue
sur ~1 100 noms hors B/D/E, sans lot, sans propriétaire, sans ordre de
nettoyage — le plan B/D/E devient otage du nettoyage des 1 320, ou le
contrôle est contourné « temporairement », ce qui tue la preuve.
Idem les champs neufs invoqués sans schéma : preset HSL « en champ
séparé » (446), ancien nom « en champ provenance » (460–466),
`lut_list` « en champ secondaire » (453) — les lignes sources n'ont
que 8 clés (`id, name, domain, status, ai_tool, evidence,
next_action, created_files`), aucun de ces champs n'existe, et aucun
lot ne crée le schéma ni son rendu dans `build_matrix.py` (qui écrase
`MATRICE-1320.md` à chaque génération : un champ non rendu y est
invisible, un champ rendu casse le format des 1 320 lignes).

Correction demandée : périmètre du contrôle écrit en deux temps
(B/D/E d'abord, matrice entière quand chaque domaine a son lot, avec
compteur de restes publié), schéma des champs neufs nommé avec
propriétaire, ou repli dans les champs existants assumé.

## 4. Bloquant — discriminants : le plan les invoque, le prototype ne les tient pas (§1c/1d, §3)

- **`asset_import(kind=lut)`** : exécuté, `validate_call("asset_import",
  {})` et `{"kind":"video"}` passent — aucun discriminant n'est
  déclaré pour `asset_import` dans `REQUIRED_DISCRIMINANTS`. Le
  « discriminant obligatoire » de §1d n'a pas de lot qui l'ajoute ;
  sans lui, `kind=lut` est une convention de papier et la frontière
  fichier renforcée héritée ne distingue pas une LUT d'une vidéo.
  Au passage, la QA B/D/E lisait aussi `lut_probe` en read ; le plan
  ne parle que de `lut_list` secondaire — un des deux noms doit mourir
  par écrit.
- **`template_kind`** : exécuté, `validate_call("template_apply",
  {"kind":"genre"})` passe et `{"template_kind":"title"}` échoue
  `missing_discriminant` — le prototype exige `kind`, et
  `VALUE_SEGMENTS` suggère encore `template_apply(kind=genre, …)`
  pour comedy/drama/horror/documentary. Le plan suspend l'absorption
  genre et renvoie la correction des suggestions « par son
  propriétaire », mais ne met ni le discriminant `kind` →
  `template_kind` ni `VALUE_SEGMENTS` dans les lots de l'étape 0/3 :
  le gel A des schémas (§4) gèlerait un schéma que le validateur
  rejette. Les catégories des 8 templates moteur, « énumérées par D »,
  n'ont pas d'échéance dans la séquence 0–5 alors que le gel A en
  dépend.
- **444 lu à moitié** : l'`ai_tool` réel est composé —
  `color_update sections.hsl … ; color_pick (a creer, pipette)` — le
  geste principal est déjà `color_update`. En faire un « alias de
  `color_update` si geste UI » alias une lecture (pipette, read) vers
  une écriture (update, write/plan) : effet et approbation de l'alias
  ≠ geste, exactement ce que le prototype refuse par
  `effect_mismatch` pour les entrées. Le critère de choix entre alias
  et `color_sample_probe`, et qui le prouve avant le gel, ne sont pas
  écrits.
- **446, repli après gel** : preuve avant/après « avant le
  branchement B », repli `color_skin_update` si échec — mais le gel A
  (étape 4) précède le branchement : un échec de preuve après gel A
  rouvre un nom gelé. Dater la preuve avant l'étape 4 ou écrire que
  446 est hors gel A.
- **`color_denoise_update` (475)** perd le discriminant « chroma » :
  rien ne dit l'argument (`kind=chroma` ?) qui le distingue d'un
  denoise générique ou audio — homonyme déguisé au sens P0.6 du
  prototype.

Correction demandée : lots discriminants explicites (`asset_import`,
`template_apply`/`template_kind`, `VALUE_SEGMENTS`, denoise),
`lut_probe` tranché, 444/446 datés avant gel A.

## 5. Bloquant — résolveur d'approbation : fonction pure, état réel (§2)

Le mécanisme est le bon, son point d'application ne l'est pas encore :

1. **Où vit la politique ?** Déclarée « au registre » — mais le
   registre de l'étape 0 est un fichier `registre-outils.json`, et une
   fonction pure `(arguments, état_cible) → niveau` ne tient pas en
   JSON. Il faut un registre de code nom → fonction, versionné, avec
   échec si la politique déclarée en JSON n'a pas d'implémentation
   (et inversement). Non nommé : ni fichier, ni propriétaire code.
2. **Le hash lie le niveau, pas l'état.** Niveau résultant inclus
   dans le hash du plan : deux états différents au même niveau
   (plateforme changée, `visibility` unlisted → scheduled, destinataire
   changé) gardent un plan « approuvé » pour autre chose que ce qui
   part. Lier aussi un instantané des arguments/état pertinents et la
   version de la politique, ou écrire pourquoi le niveau suffit.
3. **Réévaluation ≠ atomicité.** Réévaluer à l'exécution laisse une
   fenêtre entre réévaluation et envoi : `publish_update` concurrent
   qui passe le brouillon en public entre le contrôle et l'envoi
   n'est pas couvert par le test négatif proposé (transition entre
   plan et exécution, pas pendant). Exiger une transition
   conditionnelle (compare-and-swap sur révision/état) ou assumer la
   fenêtre par écrit.
4. **Cas encore non classés** : `publish_create` brouillon privé et
   programmé privé (la table ne classe que unlisted et les
   transitions) ; source du consentement fournisseur et seuil de coût
   pour `thumbnail_generate` (un modèle « local » téléchargé à la
   volée est-il externe ?) ; modèle d'appartenance pour
   `job_priority_set` (projet/utilisateur : quelle identité, le
   serveur local actuel est mono-utilisateur ?) ;
   `qa_file_check` sur `asset_id` — un asset importé peut être
   remplacé entre import et contrôle, et parser un fichier non fiable
   en read/none reste une surface d'attaque (sandbox ? limites ?) ;
   `template_apply` en plan si sortie interne — mais le template
   lui-même peut embarquer source externe/URL, le critère « source
   externe » doit porter sur la définition du template, pas seulement
   sur l'appel.
5. **Exhaustivité à jokers** : `automation_rule_*` et
   `project_archive_*` ne sont pas énumérables — une preuve
   d'exhaustivité sur des motifs ne prouve rien. Énumérer les noms
   concrets ou les passer `propose_hors_v2` nommément. Et inscrire
   `canonique_maturite` dans `TOOL_SCOPES`/`TOOL_APPROVAL` avant
   branchement rend `authorize_tool` passant pour un outil non
   branché : si un dispatch générique le sert un jour, le scope ne
   le retiendra pas — écrire que l'inscription scope suit le
   branchement, la preuve d'exhaustivité portant alors sur une table
   d'attente séparée.

Correction demandée : registre de politiques en code + version,
hash liant arguments/état/version, atomicité de transition, cas
restants classés, jokers énumérés, ordre scope/branchement écrit.

## 6. Bloquant — idempotence : le contrat `jobs.py` réel contredit trois phrases du plan (§3)

Exécuté contre `jobs.py` actuel :

1. **La clé n'est pas scopée.** `_by_key` indexe le hash de la clé
   seule, globalement : même clé, même titre, `project_id` différent
   dans les params = `idempotency_conflict` (pas deux jobs) ; sans
   `project_id` dans les params, rejeu cross-projet silencieux. Le
   plan exige un scope `(project_id, outil, clé)` — c'est un
   changement de contrat de `jobs.py`, incompatible avec la
   non-régression « contrat `jobs.py` inchangé pour les kinds
   existants » écrite juste dessous. Dire lequel des deux tombe, et
   la migration des clés en vol.
2. **L'approbation refuse avant le rejeu.** `start()` rejette tout
   kind non-`none` (`plan_approval_required`, exécuté) **avant** la
   recherche d'idempotence : un kind template en `plan`/`enhanced`
   ne peut même pas rejouer son job existant. Le plan promet « rejeu
   même clé + même hash = même `{job_id, output_asset_id}`, y compris
   après `failed/cancelled` » sans dire l'ordre approbation/rejeu —
   et si le kind template est `none` pour contourner, `template_apply`
   en write/plan (§2) rend sans plan approuvé. Le branchement
   plan→job est le chaînon manquant, à nommer comme lot bloquant de
   l'étape 3, pas comme comportement « conservé ».
3. **Hash après validation, pas sur « tous les paramètres ».**
   `request_hash` est calculé sur `clean = spec.validate(params)` :
   un validateur qui normalise ou retire un champ (défaut injecté,
   `reduced_motion` omis vs `false`) fait collisionner ou diverger
   des requêtes que le plan dit distinctes. Écrire que le hash porte
   sur la forme canonique post-validation **et** que le validateur du
   kind template est tenu de conserver les champs du contrat D, test
   à l'appui.
4. **Rétention et redémarrage.** La purge libère la clé avec le job
   (100 jobs terminaux retenus par défaut) : « clé conservée au moins
   la rétention des jobs » est donc déjà vrai et déjà court. Pour
   `template_apply`, la clé « dans le bundle du projet » survit au
   redémarrage, mais le `job_id` rejoué désigne un job mémoire mort :
   `job_status` répondra `job_not_found` sur un rejeu « réussi ».
   Définir le retour de rejeu post-redémarrage (état terminal
   reconstruit depuis le bundle ? `job_id` nouveau marqué rejeu ?)
   et qui écrit le bundle en concurrence (deux `template_apply`
   simultanés, même projet).
5. **`pair_hash` toujours pas défini** : « `sha256` canonique de
   `{job_id, output_asset_id, request_hash}` » sans sérialisation
   canonique nommée (le `_canonical` de `jobs.py` ? JSON trié,
   séparateurs ?) — deux implémentations honnêtes divergent. Citer la
   fonction existante ou retirer le champ.
6. **Batch et publish, sorties de secours** : annuler un lot dont un
   job `succeeded` est déjà inséré dans la timeline ou publié —
   `superseded` ne défait ni l'insertion ni la publication ; écrire
   l'effet sur les consommateurs ou refuser l'annulation de lot
   après consommation. Course annulation/fin de job : un job peut
   passer `succeeded` entre le balayage du lot et son annulation.
   `publish_create` en union `prepared → {publish_id}` : aucune route
   ne fait passer `prepared` à `sent/scheduled` dans le plan (qui
   envoie, avec quelle réévaluation d'approbation ?) — le `?` a
   disparu du schéma, le trou est passé dans le cycle de vie.
   `job_start` refusant les kinds à outil métier suppose une table
   kind → outil métier que `kinds()` ne porte pas (nom + niveau
   seulement, enregistrement dynamique à l'exécution) : table
   générée depuis `kinds()` = table sans propriétaires, périmée dès
   qu'un kind s'enregistre après génération.

Correction demandée : changement de contrat `jobs.py` assumé et
migré, ordre approbation/rejeu + lot plan→job, hash post-validation
borné, rejeu post-redémarrage défini, `pair_hash` sérialisation
citée ou champ retiré, effets `superseded`/route `prepared` écrits.

## 7. Cohérence — ordre, gel, enveloppe, unités (§4–5)

- **L'ordre reste partiellement circulaire** : étape 1 « allocation
  enveloppes/paliers prouvée par ce contrôle », étape 2 « tables
  B/D/E passées au validateur » — l'allocation compte des noms pas
  encore validés, et l'inventaire A (§5, avant B0/D4) n'est placé
  nulle part dans la séquence 0–5 alors que l'allocation A/C en
  dépend. Inverser 1/2 ou écrire l'allocation comme provisoire
  re-prouvée après 2 ; placer l'inventaire A avant l'étape 1.
  « B0 » et « D étape 4 » hérités du plan d'origine collisionnent
  avec la numérotation 0–5 de ce plan (étape 4 = gel A) : renommer.
- **Arithmétique du gel B** : « total V2 retenu (69/70/82, +4 si les
  hors-séquence entrent en V2 → 74) » — 74 ne vaut que pour le
  scénario 70 ; 69 + 4 = 73 et 82 + 4 = 86. Écrire les trois.
- **Cible ~72 contre scénario 82** : la preuve d'enveloppe porte sur
  « cible V2 ~72 par palier » — un « ~ » ne mord pas, et si Nlox
  retient la collaboration complète (82, plafond 120 tenu), la
  contrainte pré-enregistrée échoue sur une décision légitime.
  Écrire la cible comme fourchette par scénario ou comme plafond
  dur distinct du plafond 120, et quantifier la « marge de réserve
  par enveloppe » (un nombre, sinon 19/19 redevient présentable
  avec une marge de 0 « écrite »).
- **Gel A/B, frontière poreuse** : gel A gèle les politiques §2,
  dont `publish_*` par visibilité, gel B gèle les scopes publish —
  une politique gelée sur un scope non gelé peut être invalidée par
  P1-9/P1-10. Dire que les politiques publish sont gel A
  conditionnelles ou les passer en gel B.
- **877, unité** : le plan ajoute `eta_ms`/`confidence` à
  `job_status` ; la ligne matrice 877 prescrit `eta_s/confidence`.
  Une des deux unités doit mourir par écrit avant qu'un client ne
  lise l'autre — et `confidence` n'a ni domaine ni sémantique
  (0–1 ? niveau ?) dans aucun des deux textes.
- **`scope_probe` périmé** : refus `stale_state` tranché, bien —
  mais détecter la péremption sans re-mesurer suppose un horodatage
  et un TTL, ni l'un ni l'autre écrits ; un état sans horodatage
  (projets existants) est-il périmé d'office ?
- **Migration flottants** : ré-approbation si le hash change, bien —
  mais l'arrondi de conversion `gain_db`/`intensity` peut faire
  changer le hash de plans non migrés sémantiquement, ou l'inverse ;
  où vivent les plans approuvés, leur expiration, et qui présente la
  ré-approbation à l'utilisateur ne sont pas dits. `export_preview`
  E0 « non-MCP » est le bon étiquetage ; il manque le critère qui
  distingue une preuve E0 d'une preuve E2 dans le rapport de gel.
- **« Un agent à la fois par fichier partagé »** (§6) sans mécanisme
  (verrou, branche, réservation dans le journal) : dans une vague
  multi-agents, c'est un souhait, pas une preuve de fermeture.

## 8. Corrections demandées au plan (ciblées, par propriétaire)

1. **Coordinateur/registre** : invariants de statuts fail-closed, un
   seul mécanisme d'alias, borne/expiration `propose_hors_v2`,
   registre vide = échec, tests modifiés nommés, périmètre du
   contrôle matrice en deux temps, schéma des champs neufs.
2. **B + registre** : lots discriminants (`asset_import kind=lut`,
   denoise chroma), `lut_probe` tranché, 444 effet alias, preuve 446
   datée avant gel A.
3. **Registre + B/D/E** : politiques en code versionnées, hash liant
   arguments/état/version, transition atomique, cas restants classés,
   jokers énumérés, ordre scope/branchement.
4. **D + coordinateur jobs** : contrat `jobs.py` scopé assumé/migré,
   lot plan→job et ordre approbation/rejeu, hash post-validation,
   rejeu post-redémarrage, `pair_hash`, `superseded` consommateurs,
   route `prepared → sent`, table kind → outil métier.
5. **Coordinateur** : séquence dé-circularisée jusqu'au bout
   (inventaire A placé, allocation après validation), arithmétique
   gel B complète, cible/marge quantifiées, politiques publish en
   gel A ou B, unité ETA et `confidence` définies, TTL `scope_probe`.

## 9. Non vérifié par cette QA (explicite)

- Aucun code de production modifié ni rendu ; seuls le validateur
  prototype (31 tests, noms/statuts/alias/discriminants exécutés),
  `scopes.py`, `jobs.py` (idempotence et refus d'approbation
  exécutés), `build_matrix.py`, `index.json` et les lignes matrice
  citées ont été relus/exécutés. Le comptage 1 187/94/0 porte sur
  les `ai_tool` sources, pas sur un nettoyage futur.
- Catégories des 8 templates moteur, deltas A +2 / C +3, 308 effets /
  3 283 paramètres, routes `blocked`, plans `integration-a/c/f/g` en
  entier : repris des plans/QA, non re-prouvés, comme dans le plan
  audité.
- Les décisions P0-9/P1-9/P1-10 restent à Nlox ; cette QA ne choisit
  aucun scénario et ne gèle aucun nom, statut, schéma ou compteur.
