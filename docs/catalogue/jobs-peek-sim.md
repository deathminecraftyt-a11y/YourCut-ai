# Prototype — Peek scopé jobs (rejeu avant refus, sans sondage)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/jobs_peek_sim/` (`peek.py`, `__init__.py`,
`tests/test_peek.py`). **Logique tmp, aucun câblage produit, aucun
commit/push** : grep vérifié, 0 import de `jobs_peek_sim` hors de sa
zone ; `jobs_idempotence_v2` et `approval_chain_sim` lus, non modifiés.
Sources : `approval-chain-sim.md` (limite : index de rejeu mémoire,
« le branchement réel exige un `peek` par clé scopée dans le store
jobs »), `jobs-idempotence-v2.md` (clé scopée projet+outil+acteur,
rejeu/conflit avant refus, tombstone). Skill :
`root-cause-debugger` (reproduire, cause racine, non-régression).

## Cause racine reproduite

Avant ce prototype, sur store tmp : `has peek: False` ; le seul moyen
de classer rejeu/conflit après redémarrage était `start()` (création
potentielle, donc après consommation d'approbation dans la chaîne) ou
`status(job_id)` **non scopé par acteur**. Conséquence chaîne : rejeu
même preuve après redémarrage = `approval_replay` fermé, preuve
fraîche même clé = `jti` brûlé pour retrouver un job existant.

## Contrat livré (`peek.py`)

```
JobsPeekSim(path).peek(project_id, tool, actor_id, idempotency_key,
                       params_clean XOR request_hash_value)
  -> PeekResult(outcome="miss"|"replay"|"conflict", job|None)

PeekGuardSim(peek, job_store).start(..., approval_level, plan_approved,
                                    mode, consume_approval)
  1. peek scopé
       replay   -> job existant (replayed=True), rien d'autre ne tourne
       conflict -> idempotency_conflict (aucun job_id divulgué)
  2. miss + approbation requise absente -> plan_approval_required
       (clé non brûlée, consommation non appelée)
  3. miss approuvé plan/enhanced -> consume_approval()  [preuve/jti simulés]
  4. JobStoreV2.start(...)  [autorité finale]
```

- **Scopé, sans sondage** : `SELECT` sur clé scopée v2 **et**
  `project_id`/`tool`/`actor_id`. Autre acteur, autre projet ou autre
  outil = `miss` strictement identique (même objet, même `to_dict`,
  même requête indexée) à une clé jamais vue. Conflit seulement dans
  le scope exact, sans `job_id`/statut. Rejeu : mêmes champs publics
  que v2 (`replayed=True`), jamais params, `actor_id`, clé brute ni
  clé scopée.
- **Sans mutation** : connexion SQLite `mode=ro` + `query_only`, un
  `SELECT` par appel, aucun état partagé (instantané frais :
  redémarrage, autre instance). Peek ne crée ni ligne ni fichier, ne
  brûle pas la clé, ne touche ni statut ni révision — prouvé par
  tests (miss répétés puis création ; rejeux répétés, révision
  inchangée ; fichier absent toujours absent après échec).
- **Conflit/rejeu avant refus** : aucun contrôle d'approbation dans
  `peek` ; dans le guard, rejeu et conflit précèdent
  `plan_approval_required` et `consume_approval` n'est appelé que sur
  `miss` approuvé (jamais niveau `none`, jamais rejeu/conflit/refus).
  Validation d'argument (scope, params canoniques ≤ 64 Kio, champs
  chemin/secret, hash `sha256:<64 hex>`) miroir de `start` v2, avant
  peek, messages sans valeur d'entrée (canari clé brute absent des
  résultats, erreurs et fichier).
- **États** : rejeu quel que soit l'état (`queued`, `failed`,
  `succeeded` + `pair_hash`, `prepared`, `sent` + `publish_id`,
  `superseded` + remplacement, tombstone) ; après expiration du
  tombstone, `miss` et la clé redevient créable (nouveau `job_id`).
- **Fail-closed** : fichier absent/illisible/schéma inconnu/verrou
  au-delà du timeout = `job_peek_unavailable` — l'appelant ne doit ni
  brûler une approbation ni créer sur un peek en échec (guard prouvé :
  consommation et création non appelées). Statut inconnu en base =
  `job_store_corrupt` (miroir v2). Ligne aux colonnes de scope
  altérées = `miss` (anti-sondage prime, `start` reste l'autorité).
- **Course** : peek `miss` puis création concurrente pendant la
  consommation → `start` rejoue (même requête, aucun doublon) ou
  conflicte (autre requête). Peek pendant création : `miss` ou
  `replay`, jamais conflit ni erreur (16 peeks parallèles cohérents).

## Preuve (sorties exactes, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jobs_peek_sim.tests.test_peek
# Ran 31 tests in 0.927s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jobs_idempotence_v2.test_store \
  yourcut.catalogue.approval_chain_sim.tests.test_chain
# Ran 65 tests in 3.690s — OK   (39 + 26, non-régression)
```

31 tests : classification miss/replay/conflict ; autre
acteur/projet/outil indistinguable d'une clé absente ; non-divulgation
(params/clé/acteur, canari) ; `request_hash_value` ≡ `params_clean`,
exactement un des deux ; sans mutation (clé intacte, révision
inchangée, fichier absent non créé, illisible fail-closed, statut
corrompu, scope altéré = miss) ; redémarrage (store rouvert, peek
seul après fermeture writer, deux instances, chemin avec espaces/`?`) ;
états terminaux/`prepared`/`sent`/`superseded`, tombstone puis clé
libérée ; validation sans écho secret ; guard (rejeu/conflit avant
refus sans consommation, miss refusé clé intacte puis retry, `none`
sans consommation, consommation en échec sans création, peek
indisponible fail-closed, autre acteur ne rejoue pas, courses même/
autre requête) ; concurrence ; garde source (`mode=ro`, aucun
`INSERT/UPDATE/DELETE`, aucun import produit).

## Non prouvé / limites (branchement)

- **Aucun câblage** : ni chaîne d'approbation, ni `agent_loop`/
  `write_path`/`publish`, ni outil MCP. Au branchement, `peek` doit
  vivre **dans** le store jobs (ici couplage externe au schéma v2,
  assumé pour rester dans la zone) et la chaîne doit l'appeler à
  l'étape rejeu, avant réévaluation/preuve/`jti`, en remplaçant
  l'index mémoire.
- **Confiance du scope** : peek ne vaut que par l'`actor_id` fourni.
  Branchement : acteur tiré de la session authentifiée (jamais du
  payload client), appartenance au projet vérifiée en amont. Ne
  **jamais exposer peek comme outil public** : énumération dans son
  scope et charge ; c'est une étape interne de la chaîne.
- **Course inter-processus réduite, pas éliminée** : deux processus
  en `miss` simultané peuvent tous deux consommer une approbation ;
  un seul crée, l'autre rejoue/conflicte via `start` (aucun doublon,
  `jti` possiblement brûlé dans la fenêtre). Verrou de chaîne ou
  réservation atomique = décision de branchement.
- `mode` (`job`/`publish`) hors scope et hors hash, comme v2 : même
  clé, autre mode = rejeu. Temps constant non garanti (forme et
  requête identiques pour autre acteur vs absent ; cache/OS libres).
- Crash avec WAL non checkpointé : un peek `mode=ro` avant toute
  réouverture writer peut échouer `job_peek_unavailable` (fail-closed,
  pas de doublon) ; ouvrir le store (récupération) avant peek, ou
  peek interne au store, règle le cas. Multi-processus réel non testé
  (instances/threads même processus seulement), comme v2.
