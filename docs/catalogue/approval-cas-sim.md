# Prototype CAS durable d'approbation — simulation tmp

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/approval_cas_sim/` (`store.py`, `__init__.py`,
`tests/test_cas.py`). **Aucun câblage produit, aucun commit/push** :
grep vérifié, 0 import de `approval_cas_sim` hors de sa zone ; le
prototype n'importe que les prototypes catalogue
(`approval_resolver_sim`, `approval_scopes`) et la bibliothèque
standard — ni `yourcut.mcp`, ni `yourcut.core`, aucun mint.
Sources : `approval-resolver-sim.md` (revalidation scope/révision/
niveau/hash, mais verrou de `SimulatedExecutor` intra-processus :
« le CAS durable inter-processus reste à construire »),
`jti-store-v2.md` (flock + écriture atomique fsync + MAC + création
explicite), `jobs-idempotence-v2.md` (transition CAS
`expected_revision`, réévaluation au claim, `send_uncertain`).
Skill : `root-cause-debugger` (cause = fenêtre entre revalidation et
effet dès que deux processus partagent l'état ; correction à la
racine = relecture, revalidation, effet et enregistrement sous un
même verrou inter-processus, pas un contrôle de plus côté appelant).

## Contrat livré (`store.py`)

- **État durable authentifié** (fichier tmp dans les tests) :
  instantané JSON canonique (clés triées, séparateurs `(",", ":")`,
  `ensure_ascii=False`, `allow_nan=False` — sérialisation citée des
  jobs) portant `revision`, `generation`, `state`, `granted_scopes`,
  `executions` (par hash liant), MAC HMAC-SHA256 sous clé injectée
  ≥ 32 octets (sous-clés MAC/`key_id`, clé jamais sérialisée).
  Écriture atomique : temporaire même répertoire `0o600`, fsync,
  `os.replace`, fsync répertoire. `create()` refuse l'existant,
  `open()` refuse l'absent (`cas_store_missing`) : effacer le fichier
  ferme le chemin au lieu de rouvrir l'exécution.
- **Révision d'état CAS** : `revision` avance à chaque mutation
  d'état ou de scopes (`set_state`, `grant_scope`, `revoke_scope` ;
  grant/révocation sans changement = idempotent, pas d'avance),
  `generation` à chaque écriture persistée (ancre `min_generation`
  anti-rollback). `prepare(tool, arguments, plan)` relit le disque
  sous `flock`, résout via `resolve_call` sur l'état/scopes courants
  et lie la décision à la révision (`PreparedApproval`) — y compris
  pour les outils dont l'état policy n'a pas de champ `revision`
  (ex. `publish_create`, `state_revision=None` côté résolveur).
- **Revalidation + effet atomiques inter-processus** :
  `execute(prepared, arguments, plan, effect)` tient sous un même
  `flock` exclusif, après **relecture du disque** : (1) anti-rejeu
  (`already_executed` si le hash liant est déjà enregistré, durable
  après redémarrage) ; (2) revalidation complète du résolveur sur
  l'état/scopes courants — **scope révoqué** = `insufficient_scope`,
  niveau réévalué = `level_changed_on_reevaluation`, **hash changé**
  (arguments/plan/état) =
  `binding_hash_changed_state_or_arguments`, décision forgée refusée
  par re-dérivation ; (3) égalité de révision CAS
  (`state_revision_changed` même si niveau et hash sont inchangés,
  ex. réécriture à contenu égal ou scope ré-accordé après révocation :
  l'ancien prepare ne ressuscite pas, re-prepare exigé) ; (4) effet
  de l'appelant `effect(decision, idempotency_key=binding_hash)` ;
  (5) enregistrement de l'exécution persisté (fsync) avant de
  relâcher le verrou. Tout refus : effet non lancé, fichier intact,
  plafond statique porté par le refus quand il vient du résolveur.
- **Échecs d'effet** : `effect` qui lève = rien d'enregistré, nouvel
  essai possible ; résultat non-JSON strict = exécution quand même
  brûlée et persistée puis refus
  `effect_result_not_json_execution_burned` (l'effet a eu lieu, pas de
  rejeu). Capacité d'exécutions pleine = `cas_store_capacity`
  fail-closed, jamais d'éviction.
- **Fail-closed fichier** : lien symbolique, permissions > `0o600`,
  propriétaire différent, MAC invalide (scope forgé dans le fichier),
  mauvaise clé, tronqué, clés JSON dupliquées, types incohérents,
  rollback sous `min_generation` : refus typés (`cas_store_*`).
  État/scopes validés en JSON strict (pas de tuple/clé non-chaîne/NaN
  convertis en silence, ≤ 64 Kio).

L'exécution simulée ne vaut pas approbation : `approved` reste faux
sur `PreparedApproval` et `ExecutionReceipt`, aucune preuve signée,
le scope ne donne toujours pas l'approbation.

## Preuve

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_cas_sim.tests.test_cas
# Ran 26 tests — OK (relancé 3 fois, stable)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_cas_sim.tests.test_cas \
  yourcut.catalogue.approval_resolver_sim.tests.test_resolver \
  yourcut.catalogue.jti_store_v2.test_durable \
  yourcut.catalogue.jobs_idempotence_v2.test_store
# Ran 98 tests — OK (26 + 23 + 10 + 39, aucune régression voisine)
```

Couvert : prepare/execute nominal + reçu + redémarrage ; même
décision une seule fois (instance, redémarrage, 16 threads même
instance, 16 threads deux instances même fichier, **8 processus
réels fork → 1 succès / 7 `already_executed`, journal d'effet = 1
ligne**) ; scope révoqué par une autre instance entre prepare et
execute (refus, ré-accord ne ressuscite pas, re-prepare OK) ; hash
changé par arguments et par plan ; niveau réévalué (brouillon devenu
public) ; révision seule changée ; état modifié ; prepare forgé
(niveau rétrogradé, révision fausse/booléenne) ; effet en panne
(retry OK), résultat non-JSON (brûlé), capacité pleine ; création/
ouverture, MAC forgé, tronqué, clés dupliquées, symlink, permissions,
mauvaise clé, rollback avec ancre ; entrées invalides ; aucun import
produit ni mint (scan AST).

## Non vérifié / décisions restantes

- Aucun câblage : ni `write_path`, ni vérificateur de preuve/`jti`,
  ni jobs réels. Le branchement devra décider où vivent état et
  scopes de référence (ce magasin les simule dans un fichier ; en
  produit ce sont le projet et la session), et composer ce CAS avec
  la consommation `jti` v2 dans la même transaction — ici les deux
  verrous sont séparés, l'ordre d'acquisition reste à fixer.
- Fenêtre crash effet→fsync : un crash entre l'effet réel et la
  persistance laisse l'exécution incertaine (comme `send_uncertain`
  des jobs) ; la clé d'idempotence passée à l'effet permet la
  déduplication aval, mais la réconciliation explicite n'est pas
  modélisée. Crash réel (kill/coupure) non simulé : fsync exercé,
  pas la panne matérielle.
- Rollback vers un ancien instantané authentique indétectable sans
  ancre externe `min_generation` ; suppression du fichier détectée
  (`cas_store_missing`), pas empêchée. POSIX uniquement (`flock`,
  permissions) ; effet sous verrou = un effet lent bloque les autres
  processus (à borner au branchement, ou claim CAS type jobs puis
  effet hors verrou avec état `sending`).
- Provenance de l'état, appartenance, consentement, approbation
  réelle (qui approuve, preuve signée, expiration) : hérités des
  prototypes voisins, hors périmètre. Rétention des exécutions
  (capacité 10 000 par défaut) : valeur produit à décider.
