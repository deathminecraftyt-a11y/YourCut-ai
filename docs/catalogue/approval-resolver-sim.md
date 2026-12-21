# Prototype résolveur d'approbation par appel — dry-run

Date : 2026-12-21. Sources : `approval-policy-prototype.md` (niveau
dynamique fonction d'arguments/état, hash liant, réévaluation atomique
simulée), `approval-scopes-prototype.md` (scope requis, bornes
min/max, plafond statique, `enhanced` n'est pas un scope),
`yourcut/mcp/scopes.py` et `yourcut/mcp/write_path.py` lus en lecture
seule (ordre produit scope → plan → hash → révision ; scope ≠
approbation même avec `quantum:full` ; aucun mint ici). Skill :
`vibe-coding-security-audit` (autorisation par ressource, validation
serveur, fail-closed, aucun secret).

**Prototype catalogue, logique pure, non câblé** : aucun fichier
produit touché, aucun outil enregistré au MCP, aucun mint, aucun
commit/push. Grep vérifié : 0 import de `approval_resolver_sim` hors de
sa zone ; le prototype n'importe que les deux prototypes catalogue
(`approval_policy`, `approval_scopes`) et la bibliothèque standard —
ni `yourcut.mcp`, ni `yourcut.core`.

## Livré (zone exclusive)

- `yourcut/catalogue/approval_resolver_sim/resolver.py`
- `yourcut/catalogue/approval_resolver_sim/__init__.py`
- `yourcut/catalogue/approval_resolver_sim/tests/test_resolver.py` — 23 tests
- ce document

## Chaîne simulée par appel

`resolve_call(tool, granted_scopes, arguments, state, plan) -> CallDecision | ResolverRefusal(code, static_ceiling)`

1. **Registres** : `validate_registry()` + `validate_inscriptions(POLICIES)`
   à chaque appel — toute dérive policy/inscription refuse avant l'appel.
2. **Inscription exacte** : joker (`automation_rule_*`), nom préfixé
   `yourcut.`, casse/espaces, nom non énuméré refusés, sans normalisation.
3. **Scope accordé d'abord** : seuls `quantum:yourcut:read`,
   `quantum:yourcut:write`, `quantum:full` sont acceptés (chaîne unique,
   dict, joker, autre service, scope `enhanced` inventé refusés) ;
   write couvre read, full couvre les deux. Scope insuffisant = refus
   **avant** toute résolution (prouvé par résolveur espion jamais appelé).
4. **Résolution dynamique** : `approval_policy.resolve` tranche le niveau
   selon arguments/état (ex. `publish_create` brouillon privé = `plan`,
   public ou programmé = `enhanced`) et rend le hash liant.
5. **Bornage [min, max]** : le niveau résolu est re-contrôlé par
   `authorize_dry_run` — sous le minimum = rétrogradation refusée
   (`publish_cancel` en `plan`), au-dessus du maximum = dérive refusée
   (`publish_list` en `enhanced`). Un résolveur injecté (seam de test)
   rendant un outil/version/hash/raisons/révision incohérents est refusé.
6. **Décision dry-run** : `CallDecision` figée portant niveau résolu,
   bornes, plafond, hash, révision, raisons. `approved` et
   `scope_grants_approval` sont **toujours faux** : le scope, même
   `quantum:full`, ne donne jamais l'approbation ; aucune preuve n'est
   émise. Elle dit quelle approbation serait requise, rien de plus.

## Plafond enhanced fail-closed

`static_ceiling(tool)` = `approval_max` : `enhanced` pour les 8 outils
dynamiques plan–enhanced et les 2 renforcés fixes, `none` pour les 6
lectures — jamais `plan` (poser `plan` dans une table statique
rétrograderait les cas renforcés : fail-open).

Tout échec de résolution — refus policy (visibilité absente, coût
inconnu…), résolveur indisponible/en panne, résultat incohérent ou hors
bornes — refuse l'appel et porte le plafond dans le refus
(`static_ceiling`, `approval_required_at_ceiling`) : l'exigence de
repli est le plafond, jamais un niveau rétrogradé. Pour une lecture, le
plafond est `none` mais l'appel est quand même refusé : pas de
passe-droit en cas de panne.

## État changé = refus

`revalidate_before_execute(decision, granted_scopes, arguments, current_state, plan)`
re-résout sur l'état courant avant exécution simulée et refuse si :

- **scope révoqué** ou devenu insuffisant depuis la décision ;
- **révision changée** (`state_revision_changed`) ;
- **niveau réévalué différent** (`level_changed_on_reevaluation`, ex.
  brouillon devenu public à révision déclarée égale : plan → enhanced) ;
- **hash liant différent** (`binding_hash_changed_state_or_arguments`) :
  état, arguments ou plan modifiés, même à niveau égal.

La décision présentée n'est jamais crue sur parole : inscription,
scope requis, bornes, plafond et versions sont re-dérivés — une
décision forgée (`publish_cancel` en `plan`, plafond abaissé, hash
remplacé, scope requis rétrogradé en read) est refusée.

`SimulatedExecutor` tient relecture d'état (`state_provider`),
revalidation et effet (callable de l'appelant, aucun effet produit)
sous un même verrou : 8 exécutions concurrentes de la même décision →
exactement 1 passe, 7 refusées. Cela prouve le contrat en simulation,
pas le magasin durable réel (CAS inter-processus = lot d'intégration,
comme pour `SimulatedRevisionStore` côté policy).

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_resolver_sim.tests.test_resolver -v
# Ran 23 tests — OK
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_resolver_sim.tests.test_resolver \
  yourcut.catalogue.approval_policy.tests.test_policy \
  yourcut.catalogue.approval_scopes.tests.test_inscription
# Ran 69 tests — OK (23 + 30 + 16, aucune régression des prototypes voisins)
```

Couvert : les 16 outils résolus et bornés (6 lecture/none, 8 dynamique,
2 enhanced fixe) ; niveau dynamique selon arguments (privé/public/
programmé) avec hash distincts ; write-couvre-read et full ; scope
insuffisant refusé avant résolution ; scopes accordés invalides
(joker, autre service, `enhanced`, chaîne, dict) ; outils
joker/inconnus/préfixés refusés ; plafond jamais `plan` ; refus policy
et panne résolveur au plafond `enhanced` (lecture : refus au plafond
`none`) ; dérive résolveur hors bornes et décisions incohérentes
refusées ; revalidation : inchangé OK, révision/niveau/hash/scope
changés refusés, décision forgée refusée, immuabilité ; exécuteur
simulé : effet seulement si inchangé, concurrence 8 → 1 ; aucun import
produit ni mint (scan des imports).

## Non vérifié / décisions restantes

- Aucun câblage : ni `scopes.py`/`TOOL_SCOPES`/`TOOL_APPROVAL`, ni
  `write_path`, ni vérificateur de preuve, ni `tools/list`. L'ordre
  d'intégration reste : résolveur par appel branché d'abord,
  inscription scope ensuite (QA approval_policy §5.5) ; ce prototype
  simule la chaîne complète sans la brancher.
- L'approbation réelle (qui approuve, preuve signée, mint côté
  approbateur, expiration, anti-rejeu) est hors périmètre : la décision
  dry-run ne vaut jamais approbation, par construction.
- Atomicité réelle : le verrou de `SimulatedExecutor` est intra-processus
  et l'effet y tourne sous verrou ; le CAS durable (révision en
  base/fichier, inter-processus) reste à construire côté produit.
- Provenance non forgeable de l'état, de l'appartenance et du
  consentement fournisseur : héritée des prototypes policy/scopes
  (lots identité/consentement), non résolue ici.
- Gel des noms (P0-7) et classification `qa_file_check` /
  `automation_rule_check` en lecture : décisions restantes des
  prototypes voisins, inchangées par celui-ci.
