# Prototype — Jobs idempotence v2 (clé scopée, rejeu, tombstone)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/jobs_idempotence_v2/`. **Aucun câblage produit,
aucun commit/push** : `yourcut/mcp/jobs.py` lu en lecture seule.
Sources : `qa-plan-corrections-qa-qa-bde.md` §6 (idempotence ; le §5
traite du résolveur d'approbation, dont l'atomicité CAS est reprise
ici), `synthese-integration-v2.md` étape 4 (store jobs persistant,
lien plan → job, idempotence durable après redémarrage, M2) et §6
(`pair_hash` dans l'assertion quand l'approbation repose sur un diff
visuel), `yourcut/mcp/jobs.py` actuel.

## 1. Causes racines (contre `jobs.py` actuel)

| Défaut §6 | Cause dans `jobs.py` | Correction prototype |
|---|---|---|
| Clé non scopée, conflit/rejeu cross-projet | `_by_key` indexe `sha256(clé)` seule, globalement | Clé scopée `(project_id, outil, acteur, clé)`, hash à préfixe de domaine v2 ; clé brute jamais stockée |
| Approbation refuse avant le rejeu | `start()` rejette `approval_level != none` avant la recherche d'idempotence | Ordre : scope → rejeu/conflit → approbation (création seulement) → création ; refus ne brûle pas la clé |
| Hash sur « tous les paramètres » ambigu | `request_hash` sur `clean = spec.validate(params)` sans contrat écrit | Hash sur forme canonique **post-validation** (`params_clean`), contrat écrit : le validateur du kind conserve les champs du contrat, sinon collision par construction |
| Purge libère la clé ; redémarrage perd les jobs | `_purge_locked` supprime clé+job ; store mémoire | Purge → **tombstone** à TTL explicite ; store fichier durable, reprise définie par état |
| `pair_hash` sans sérialisation | « sha256 canonique » non cité | Sérialisation citée : celle de `jobs.py::_canonical` (JSON trié, séparateurs `(",", ":")`, `ensure_ascii=False`, `allow_nan=False`, UTF-8) |
| `superseded` / `prepared` sans cycle de vie | Aucun consommateur, aucune route d'envoi | Consommateurs déclarés, blocage/force-stale ; route `prepared → sending → sent` avec claim CAS |

## 2. Contrat livré (`store.py`, logique pure + SQLite tmp)

- **Scope** : même clé dans un autre projet/outil/acteur = autre job,
  jamais un rejeu ni un conflit ; un autre acteur ne peut ni rejouer
  ni sonder l'existence (l'approbation s'applique à sa création).
- **Rejeu avant refus, selon état** : même scope + même
  `request_hash` → enregistrement existant renvoyé (`replayed=True`)
  quel que soit `approval_level`/`plan_approved` du nouvel appel, y
  compris `failed`/`cancelled` (pas de relance : nouvelle clé pour
  réessayer), `superseded` (avec `replacement_job_id`), `sent` (avec
  `publish_id`) et tombstone. Même scope + hash différent →
  `idempotency_conflict`, aussi avant le refus d'approbation.
  Création sans approbation requise → `plan_approval_required`,
  **aucune ligne créée**, la clé reste utilisable après approbation.
- **Hash** : `request_hash = sha256(canonical({"tool", "params"}))` ;
  `pair_hash = sha256(canonical({"job_id", "output_asset_id",
  "request_hash"}))`, posé par la transition `succeeded` (sortie
  obligatoire). Champ présent/absent (`reduced_motion` omis vs
  `false`) = hash différent : la normalisation appartient au
  validateur du kind, pas au store.
- **Transitions CAS** : `transition(job_id, expected_revision, …)` ;
  révision périmée → `stale_state` (+ état courant), transition hors
  table → `invalid_transition`, `sent` sans `publish_id` refusé.
  C'est la transition conditionnelle exigée au §5.3 : pas de fenêtre
  entre réévaluation et écriture.
- **Purge tombstone** : terminaux (`succeeded/failed/cancelled/
  superseded/sent`) au-delà de `max_retained_terminal` → payload
  effacé, clé scopée + `request_hash` + statut terminal +
  `output_asset_id`/`pair_hash`/`publish_id` conservés jusqu'à
  `now + tombstone_ttl_s`. Rejeu sur tombstone = réponse terminale
  sans résurrection ; `purge_tombstones(now)` est la **seule**
  libération de clé. Actifs et `prepared/sending/scheduled/
  send_uncertain` jamais purgés.
- **Redémarrage** (`recover_on_open`, défaut vrai) : `queued`/
  `prepared`/`scheduled`/terminaux inchangés, rejeu = même `job_id` ;
  `running` → `failed` + `error_code=interrupted_restart`, sortie
  effacée (aucun partiel) ; `sending` → `send_uncertain` : l'envoi a
  pu partir, aucun renvoi silencieux, réconciliation explicite
  (`→ sent` avec `publish_id` confirmé, ou `→ prepared` si confirmé
  non parti).
- **Superseded / consommateurs** : `register_consumer` seulement sur
  `succeeded`/`sent` (ex. `timeline_insert`, publication).
  `supersede` consommé sans force → `superseded_blocked_by_consumers`
  (consommateurs listés, rien muté) ; avec `force=True` →
  `superseded`, consommateurs marqués `stale` et renvoyés avec
  `consumer_repair_required=True` — **l'insertion/la publication
  n'est pas défaite**, la réparation appartient à l'appelant.
  `cancel_batch` atomique (une transaction) : actifs/`prepared` →
  `cancelled`, `succeeded` non consommé → `superseded`, consommé/
  `sent`/`sending` → bloqué intact rapporté.
- **Prepared → sent** : `mode="publish"` crée `prepared` ;
  `prepared → scheduled` possible ; `claim_send` réévalue
  l'approbation **au claim** (`approval_level_now`/`plan_approved_now`)
  puis CAS `→ sending` : un seul gagnant en concurrence, l'appelant
  n'envoie qu'après claim, puis `→ sent` (`publish_id`) ou retour
  `→ prepared` si l'envoi a échoué avant départ.
- **Concurrence** : `BEGIN IMMEDIATE` + unicité de la clé scopée +
  `busy_timeout` ; prouvé en threads sur une instance et sur deux
  instances même fichier. Course fin de job vs annulation de lot :
  une seule issue cohérente (fin d'abord → `superseded` si non
  consommé ; annulation d'abord → fin CAS refusée).
- **Fail-closed** : identifiants/outils validés, params canoniques
  ≤ 64 Kio, champs chemin/secret refusés au premier niveau, statut
  inconnu en store → `job_store_corrupt`, clé brute absente du
  fichier (test canari).

Codes stables : `invalid_argument`, `idempotency_conflict`,
`plan_approval_required`, `job_not_found`, `stale_state`,
`invalid_transition`, `superseded_blocked_by_consumers`,
`job_store_corrupt`.

## 3. Preuve

```bash
python3 -m unittest yourcut.catalogue.jobs_idempotence_v2.test_store
# Ran 39 tests in ~0.5s — OK (relancé 3 fois, stable)
```

39 tests : 5 hash (canonique citée, `pair_hash` déterministe/sensible
à chaque champ, scope sensible à chaque dimension) ; scope
projet/acteur/outil, conflit, canari clé brute ; rejeu avant refus
(queued, failed, cancelled, conflit, autre acteur, clé non brûlée) ;
CAS/transitions/validation ; tombstone (rejeu, conflit, expiration,
rétention, actifs intacts) ; redémarrage (rejeu, queued, running,
sending) ; superseded (libre, bloqué, force-stale, batch mixte) ;
prepared (réévaluation, scheduled→sent, retour prepared) ;
concurrence (32 threads même clé = 1 créateur + 31 rejeux ; 16 params
différents = 1 gagnant + 15 conflits ; 2 instances même fichier ;
16 claims = 1 gagnant + 15 `stale_state` ; fin vs annulation).

## 4. Branchement futur (hors prototype, décisions restantes)

- **Changement de contrat assumé** : scoper la clé casse la
  compatibilité avec les clés globales en vol de `jobs.py` ; migration
  M2 (drain/échec propre, ancien store lecture seule) à écrire par le
  propriétaire socle — le prototype ne migre rien.
- Le lien **plan approuvé → job** reste un booléen `plan_approved`
  fourni par l'appelant : la vérification d'assertion/`pair_hash`
  (synthèse §6, magasin `jti`) appartient au lot approbation ; ici
  seul l'**ordre** rejeu/approbation et la réévaluation au claim sont
  prouvés.
- Table kind → outil métier (§6.6) non modélisée : `tool` est l'outil
  du scope, l'enregistrement dynamique des kinds reste au serveur.
- Rétention/TTL chiffrés par l'appelant (`max_retained_terminal`,
  `tombstone_ttl_s`) : valeurs produit à décider (rétention jobs vs
  fenêtre de rejeu client), le prototype impose seulement TTL > 0.
- Non vérifié : multi-processus réel (deux instances même processus
  seulement), crash pendant `COMMIT` (délégué à SQLite WAL, non
  testé par kill), chiffrement au repos, exécution des handlers,
  reprise `queued` par un worker après redémarrage (le store survit,
  le re-dispatch n'est pas modélisé).
