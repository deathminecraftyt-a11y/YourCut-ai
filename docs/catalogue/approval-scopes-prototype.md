# Prototype inscription scopes approval_policy — dry-run

Date : 2026-12-21. Sources : `approval-policy-prototype.md` (16 noms,
niveau fonction d'arguments/état), `plan-gel-noms-outils.md` (aucun
enregistrement sans approbation P0-7), `yourcut/mcp/scopes.py` lu en
lecture seule (38 outils, `TOOL_SCOPES`/`TOOL_APPROVAL`). Skill :
`vibe-coding-security-audit` (autorisation par ressource, validation
serveur, fail-closed, aucun secret).

**Prototype catalogue, logique pure, non câblé** : aucun fichier
produit touché, aucun outil enregistré au MCP, aucun commit/push.
Grep vérifié : 0 import de `approval_scopes` hors de sa zone, et le
prototype n'importe ni `yourcut.mcp` ni `yourcut.core`.

## Décision centrale : `enhanced` n'est pas un scope

Dans `scopes.py`, il n'existe que `quantum:yourcut:read`,
`quantum:yourcut:write` (write inclut read) et `quantum:full`
(inclut tout). `enhanced` y est un **niveau d'approbation** orthogonal
(scope ≠ approbation : même `quantum:full` ne vaut jamais approbation
d'écriture). Inventer un scope `quantum:yourcut:enhanced` élargirait
le modèle de consentement produit sans décision : le prototype le
refuse partout (scope requis, scope accordé, table existante).

Second problème : 8 des 16 outils sont **dynamiques** (`plan` ou
`enhanced` selon arguments/état), alors que `TOOL_APPROVAL` produit
est statique (un niveau par outil). Inscrire `plan` rétrograderait
les cas renforcés (fail-open) ; inscrire `enhanced` est fail-closed
mais sur-exige les cas `plan`. L'inscription porte donc
`approval_min`/`approval_max`, le dry-run pose le **plafond** dans la
table statique simulée et signale `dynamic_requires_resolver` : au
branchement, le résolveur approval_policy devra trancher par appel —
la table statique seule ne suffira pas, et ce prototype ne prétend
pas le contraire.

## Livré (zone exclusive)

- `yourcut/catalogue/approval_scopes/inscription.py`
- `yourcut/catalogue/approval_scopes/__init__.py`
- `yourcut/catalogue/approval_scopes/tests/test_inscription.py` — 16 tests
- ce document

## Matrice des 16 noms

| Outil policy | Nom MCP proposé | Scope requis | Approbation min–max | Statique posée |
|---|---|---|---|---|
| `publish_create` | `yourcut.publish_create` | write | plan–enhanced (dynamique) | enhanced |
| `publish_update` | `yourcut.publish_update` | write | plan–enhanced (dynamique) | enhanced |
| `publish_cancel` | `yourcut.publish_cancel` | write | enhanced | enhanced |
| `publish_list` | `yourcut.publish_list` | read | none | none |
| `thumbnail_generate` | `yourcut.thumbnail_generate` | write | plan–enhanced (dynamique) | enhanced |
| `publish_metadata_generate` | `yourcut.publish_metadata_generate` | write | plan–enhanced (dynamique) | enhanced |
| `job_priority_set` | `yourcut.job_priority_set` | write | plan–enhanced (dynamique) | enhanced |
| `qa_file_check` | `yourcut.qa_file_check` | read | none | none |
| `template_apply` | `yourcut.template_apply` | write | plan–enhanced (dynamique) | enhanced |
| `template_list` | `yourcut.template_list` | read | none | none |
| `automation_rule_create` | `yourcut.automation_rule_create` | write | plan–enhanced (dynamique) | enhanced |
| `automation_rule_list` | `yourcut.automation_rule_list` | read | none | none |
| `automation_rule_check` | `yourcut.automation_rule_check` | read | none | none |
| `project_archive_create` | `yourcut.project_archive_create` | write | plan–enhanced (dynamique) | enhanced |
| `project_archive_list` | `yourcut.project_archive_list` | read | none | none |
| `project_archive_restore` | `yourcut.project_archive_restore` | write | enhanced | enhanced |

Bilan : 6 lecture/none, 8 écriture dynamique plan–enhanced,
2 écriture enhanced fixe. Recoupement mesuré : aucun des 16 noms MCP
proposés ne figure parmi les 38 outils actuels de `scopes.py`
(extraction des littéraux `yourcut.*` : 38 noms, intersection vide) —
l'inscription simulée n'écrase donc rien aujourd'hui. `template_list`
est le canonique gelé proposé du plan-gel (§2 n°7, lecture) ; les
familles archive/automatisation/`template_apply` restent hors paliers
50/72/85 : cette matrice ne les gèle ni ne les enregistre.

## Contrat

- `inscription_for(tool)` : nom nu exact seulement. Refusés : joker
  (`automation_rule_*`, `*`), nom déjà préfixé `yourcut.` (pas
  d'alias), casse/espaces différents, nom non énuméré
  (`automation_rule_delete`), non-str. Aucune normalisation.
- `validate_inscriptions(declared)` : 16 lignes, invariants
  scope/approbation (read ⇒ none ; write ⇒ min ≥ plan ; min ≤ max ;
  scope requis ∈ {read, write}), et si les noms policy déclarés sont
  fournis, égalité exacte des ensembles — dérive dans un sens ou
  l'autre = refus. La comparaison est injectée ; aucun import du
  prototype approval_policy dans le code (recoupement en test seul).
- `dry_run_inscribe(existing_scopes, existing_approval)` : simule sur
  des copies, **ne mute jamais les entrées**, même en cas de refus.
  Nom absent ⇒ ajouté (scope + plafond) ; présent à l'identique ⇒
  no-op (`already_present`, idempotent) ; présent divergent ⇒ refus
  dans les deux sens : écriture déjà en `read` (un client lecture
  seule l'appellerait), lecture déjà en `write` (la passer en `read`
  élargirait son audience), approbation sous le plafond
  (rétrogradation), approbation divergente au-dessus (pas
  d'écrasement silencieux). Tables existantes invalides refusées :
  joker, scope requis `full`/`enhanced`, clés scope/approbation
  désalignées, niveau inconnu. `quantum:full` n'est jamais proposé.
- `authorize_dry_run(tool, granted_scopes, resolved_level)` : scopes
  accordés ∈ {read, write, full} seulement (joker, autre service,
  `enhanced`, chaîne unique refusés) ; write couvre read, full couvre
  les deux ; niveau résolu obligatoirement dans `[min, max]` — sous
  le minimum = rétrogradation refusée (`publish_cancel` en `plan`),
  au-dessus = dérive du résolveur refusée (`publish_list` en
  `enhanced`). `scope_grants_approval` toujours faux.

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_scopes.tests.test_inscription -v
# Ran 16 tests — OK
```

Couvert : égalité exacte avec les 16 noms de `POLICIES` (recoupement
test-seul), classification 6/8/2, aucun scope `enhanced` inventé,
refus joker/inconnu/alias/casse, dry-run sans mutation + idempotence,
divergences existantes refusées dans les deux sens, tables invalides
refusées, matrice d'autorisation des 16 (scope exact, write-couvre-
read, full, lecture insuffisante pour écriture, aucun scope),
niveaux hors plage refusés, scopes accordés joker/étrangers refusés,
`full` ne vaut jamais approbation, aucun import produit.

## Non vérifié / décisions restantes

- Aucun câblage : ni `scopes.py`/`TOOL_SCOPES`/`TOOL_APPROVAL`, ni
  `tools/list`, ni consentement, ni résolveur par appel. L'ordre
  d'intégration reste celui de la QA approval_policy : branchement
  du résolveur d'abord, inscription scope ensuite.
- Le plafond statique `enhanced` sur-exige les 8 dynamiques tant que
  le résolveur par appel n'existe pas côté produit : brancher la
  seule table statique changerait l'UX d'approbation (à décider),
  brancher `plan` serait fail-open (interdit par ce prototype).
- `qa_file_check` en lecture suppose le parseur borné et l'asset lié
  au projet/empreinte (policy) ; l'appartenance au projet (IDOR)
  reste à la couche état/identité, le scope seul ne la prouve pas.
  Si le parseur est jugé risque d'écriture, reclasser avant branchement.
- `automation_rule_check` en lecture suppose un contrôle sans
  exécution des actions ; si « check » déclenche, reclasser write.
- Gel des noms : hors `template_list`, ces noms relèvent de familles
  hors paliers (plan-gel §5/§9) ; approbation P0-7 et propriétaire de
  vague restent à décider avant tout enregistrement réel.
- Descriptions d'outils et choix IA entre quasi-homonymes
  (`template_list`/`effect_catalog`…) : non testables sans branchement.
