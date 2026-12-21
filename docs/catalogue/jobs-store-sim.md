# Prototype — jobs_store_sim : jobs persistants, concurrence bornée (simulé)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/jobs_store_sim/` (`store.py`, `demo.py`,
`__init__.py`, `tests/test_store.py`). **Prototype tmp/SQLite
uniquement, aucun câblage produit/MCP, aucun commit/push, aucun job
réel** : aucun handler n'est exécuté, aucun réseau/sous-processus
(garde par test sur la source), payload opaque borné (64 Kio), et le
magasin refuse de s'ouvrir hors du répertoire temporaire du système.

Relation aux prototypes voisins (lus, non importés, non modifiés) :
`jobs_idempotence_v2` couvre approbation/publication
(`prepared → sending → sent`) ; celui-ci isole la pièce « file
d'exécution » : claim borné, leases/fencing, reprise, purge. Les deux
contrats partagent scope `(project_id, tool, actor)`, clé hashée et
`uncertain` sans renvoi ; leur fusion éventuelle est une décision
d'intégration, pas faite ici.

## Contrat prouvé par les tests

```
create(scope, clé, payload, side_effect=True, max_attempts=3)
  même scope+clé+payload   -> rejeu : même job, created=False, tout état
  même scope+clé, payload≠ -> IdempotencyConflict, original intact
  même clé, autre scope    -> job distinct (clé brute jamais stockée)
claim_next(worker)          FIFO, atomique (BEGIN IMMEDIATE + CAS revision)
  borne globale max_running et, si posée, max_running_per_project
  (projets saturés sautés : pas de blocage tête-de-file)
  file vide OU borne atteinte -> None (distinguer via capacity())
heartbeat / succeed / fail / mark_uncertain(job, lease_token)
  jeton de fencing comparé en temps constant ; lease expiré ou jeton
  d'un ancien worker -> StaleLease, aucune écriture
cancel(scope)               queued seulement ; running non annulable
retry(scope, clé neuve)     failed|cancelled seulement, nouveau job lié
                            (retry_of) ; uncertain/succeeded refusés
reconcile(scope, succeeded|failed)
                            SEULE sortie de uncertain, verdict explicite
recover_expired_leases()    running expiré : effet de bord -> uncertain,
                            pur -> requeue (attempts < max_attempts)
                            sinon failed/attempts_exhausted
recover_on_startup(confirm_previous_stopped=True)
                            redémarrage simulé (fermer/rouvrir le fichier) :
                            running effet -> uncertain/interrupted_restart,
                            running pur -> requeue bornée, queued et
                            uncertain inchangés ; idempotent (2e appel = 0) ;
                            refuse sans confirmation explicite
purge_terminal(âge, rétention) -> tombstones
                            terminaux anciens seulement, jamais
                            queued/running/uncertain ; rejeu sur
                            tombstone = état terminal d'origine +
                            error_code=purged_tombstone, created=False,
                            aucune résurrection ; payload≠ -> conflit
purge_tombstones()          expirés seulement ; ensuite la clé est libre
get/cancel/retry/reconcile  scopés : hors scope = NotFound (pas de sonde)
```

**Aucun renvoi silencieux** est le fil rouge : un job dont l'effet a
pu partir (`uncertain`, lease expiré ou crash pendant `running` à
effet de bord) n'est jamais re-claimé, requeué ni retenté par le
magasin ; il attend un `reconcile` humain/appelant après vérification
hors magasin. Seuls les jobs déclarés purs (`side_effect=False`)
sont requeués, et bornés par `max_attempts`.

## Preuves

```
python3 -m unittest yourcut.catalogue.jobs_store_sim.tests.test_store
# Ran 22 tests ... OK  (voir rapport de livraison pour la sortie datée)
python3 -m yourcut.catalogue.jobs_store_sim.demo
# créé=job_… created=True | rejeu même id=True created=False
# claims: job_… job_… troisième=None (borne max_running=2) …
# reprise: {'requeued': 0, 'uncertain': 2, 'failed': 0} …
# claim après reprise: … (le queued, jamais un uncertain)
# purge terminaux=2 | rejeu sur tombstone: created=False
#   error=purged_tombstone (pas de résurrection)
```

Couvert : rejeu avant/après succès, conflit, scopes disjoints, clé
brute absente du dump SQLite, IDOR scopé, validation (clé courte,
outil invalide, NaN, clés JSON non-chaînes, chemin hors tmp), fencing,
heartbeat, `uncertain` sans sortie silencieuse, cancel/retry bornés,
FIFO + borne globale, borne par projet sans head-of-line, courses
réelles en threads avec connexions séparées (8 créations même clé →
1 job, 1 `created` ; 10 claims, borne 2 → exactement 2 jobs
distincts), redémarrage simulé complet + idempotence de la reprise,
lease expiré pur/effet, purge/tombstone/expiration/réutilisation.

## Limites assumées (critic-loop)

- **Simulation, pas un moteur** : pas d'exécution, pas de priorité,
  pas de deadline, pas d'annulation d'un `running`, pas de
  backoff/délai avant retry (retry manuel immédiat), pas de
  métriques. `claim_next -> None` ne distingue pas file vide et borne
  atteinte sans `capacity()` (et l'état peut changer entre les deux).
- **`side_effect` est une déclaration de l'appelant** : un job à effet
  réel mal étiqueté `False` serait requeué après crash. Au branchement,
  cette classification doit venir du registre d'outils, pas de l'appel.
- **`confirm_previous_stopped` est sur l'honneur** : rien ne prouve
  que l'ancien propriétaire est mort. Un vrai déploiement exige un
  verrou de propriété (fichier/lease d'instance) avant reprise.
- **Concurrence prouvée en threads/connexions séparées, pas en
  multi-processus** (le verrouillage SQLite `BEGIN IMMEDIATE` +
  `busy_timeout` est le mécanisme, non exercé entre processus ici),
  ni sous crash machine (WAL non testé en coupure), ni sur NFS.
- **Horloge murale injectée** : un recul d'horloge fausse leases et
  âges de purge ; pas de garde monotone.
- **Payload/result en clair dans le SQLite tmp** : l'appelant ne doit
  y mettre aucun secret ; aucun chiffrement au repos dans ce prototype.
- **Rejeu sur tombstone** rend une vue synthétique
  (`job_id="tombstone"`, `revision=0`) : l'appelant doit tester
  `error_code == "purged_tombstone"`, pas utiliser cet id.
- **Retry non idempotent entre clés différentes** : deux retries avec
  deux clés neuves créent deux jobs (c'est le contrat de la clé) ;
  l'appelant doit réutiliser sa clé pour un retry idempotent.
- **Équité** : sans borne par projet, un projet qui inonde la file
  peut monopoliser les slots (FIFO global). La borne par projet
  corrige les `running`, pas l'ordre d'arrivée.
- Non vérifié : comportement sous charge longue, taille de base,
  migration de schéma (aucune version de schéma), Windows/macOS
  (développé/testé sous Linux), intégration MCP/produit (hors zone).
