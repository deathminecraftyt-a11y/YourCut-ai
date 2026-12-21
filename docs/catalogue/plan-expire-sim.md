# Prototype — Récupération plan expiré (G4 : coincé après `exp`, remplacement sans rejeu)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/plan_expire_sim/`. **Aucun câblage produit, aucun
commit/push, aucun mint hors tests** (`sim.py` ne fabrique aucune
preuve ; le double HMAC émetteur/vérificateur vit dans `test_sim.py`).
Sources : `plan-corrections-qa-a1.md` §4/G4 (et leçons G2 non-burn,
§5 inbox), `jobs-idempotence-v2.md` (rejeu avant refus, CAS,
clé non brûlée par un refus), code actuel lu en lecture seule
(`agent_loop._ingest_plan_approval`, `write_path.approve/apply`).

## 1. Cause racine reproduite (plan coincé)

`_ingest_plan_approval` ne ré-ingère que si
`wp.approval_status(plan_id) is None` ; `write_path.apply` re-vérifie
la preuve stockée, `exp` inclus. Preuve expirée entre approbation et
apply, plan encore valide → apply refusé, redépôt d'une preuve fraîche
**jamais vérifié** (gate fermé), plan coincé jusqu'à sa propre
expiration. Borné et fail-closed, mais contraire à « nouvelle
assertion sur le même plan ». `LegacyPlanGate` reproduit ce
comportement à l'identique (chronologie testée : approbation t+0,
preuve `exp` t+600, plan valide jusqu'à t+1800, coincé de t+601 à
t+1799, `plan_expired` ensuite ; redépôt même invalide ignoré sans
appel au vérificateur).

## 2. Contrat livré (`sim.py`, logique pure, horloge injectée en epoch s)

Vérificateur injecté et **pur** : `(preuve opaque, binding, now) ->
claims`, rejet codé `expired | key_revoked | invalid`, aucune
consommation de nonce/jti (G4 : le burn appartient au registre, comme
le nonce WritePath). Le module revalide binding et fenêtre après le
vérificateur (défense en profondeur) : même plan/hash/projet/
approbateur/niveau/outil, nonce 8–128, TTL preuve ≤ 600 s,
`exp` ≤ expiration du plan.

- **Remplacement G4(a)** (`replace_expired`) : seulement si
  l'approbation ingérée est `expired` ou `key_revoked` (rotation/
  révocation JWKS entre approbation et apply, même famille G4), plan
  encore vivant, plafond non atteint. Ordre atomique sous verrou +
  CAS `expected_generation` (leçon jobs v2) : état remplaçable →
  vérification de la nouvelle preuve → nonce frais → burn du nouveau
  nonce et bascule de génération, journal `plan_approval_supplanted`
  (ancien/nouveau nonce, raison, générations — jamais la preuve).
- **Sans rejeu, burn supplantée** : le nonce supplanté, brûlé dès
  l'ingestion, le reste définitivement — présenté dans une preuve
  fraîche par ailleurs valide → `approval_replay` ; idem sur un autre
  plan si le registre de nonces est partagé (le set WritePath est
  global à l'instance ; le prototype accepte un `burned_registry`
  partagé pour le modéliser). La re-vérification à l'apply exempte le
  détenteur courant : son propre nonce déjà brûlé n'est pas un rejeu.
- **Non-burn sur refus (G2)** : preuve rejetée (kid révoqué, binding
  altéré, fenêtre hors bornes, génération périmée, approbation encore
  valide) → ancien enregistrement intact, nonce présenté **non
  brûlé**, même preuve acceptée ensuite quand la cause disparaît
  (prouvé pour kid rétabli et pour attente d'expiration).
- **Apply idempotent (jobs v2)** : rejeu avant contrôle
  d'approbation — même clé + mêmes opérations après commit rend le
  résultat stocké même preuve et plan expirés ; même clé +
  opérations différentes → `idempotency_conflict` ; apply refusé pour
  preuve expirée ne consomme ni le plan ni la clé : le même apply
  réussit après remplacement. Autre clé après commit →
  `plan_consumed`.
- **Limite annoncée (G4(b) intégré)** : aucun coincé silencieux.
  `status(now)` rend état, `recoverable`, générations, remplacements
  restants et `next_step_fr` ; chaque refus porte un `next_step_fr`
  chiffré (échéance du plan, secondes restantes, plafond). Plafond
  `MAX_REPLACEMENTS = 3` par plan (`replacement_limit_reached`),
  `max_replacements=0` = G4(b) pur testé. Le remplacement ne prolonge
  **jamais** le plan : plan expiré → `plan_expired`, nouveau plan
  requis. Approbation ingérée `invalid` (registre forgé) : non
  réparable par remplacement, fail-closed annoncé.
- **Concurrence** : 8 remplacements simultanés même génération = 1
  gagnant, 7 refus, seuls l'ancien nonce et celui du gagnant brûlés.

Codes stables : `approval_proof_expired`, `approval_replay`,
`approval_unverified`, `approval_still_valid`, `approval_exists`,
`plan_not_approved`, `plan_expired`, `plan_consumed`,
`replacement_limit_reached`, `stale_state`, `idempotency_conflict`.

## 3. Preuve

```bash
python3 -m unittest yourcut.catalogue.plan_expire_sim.test_sim
# Ran 17 tests — OK (relancé 3 fois, stable)
grep -rn "def mint\|mint_" yourcut/catalogue/plan_expire_sim/sim.py \
  yourcut/catalogue/plan_expire_sim/__init__.py   # attendu : 0 (mint = tests seuls)
```

17 tests : coincé legacy (chronologie complète, redépôt ignoré sans
vérification) ; remplacement heureux + apply même clé + rejeu après
expiration + conflit + `plan_consumed` ; burn supplantée (même plan,
autre plan registre partagé) ; non-burn (kid révoqué puis rétabli,
encore-valide puis expirée, génération périmée) ; binding altéré ×5
champs, ancien intact ; fenêtres hors bornes (TTL > 600, au-delà du
plan, déjà expirée) ; clé révoquée avant `exp` ; ancienne invalide
non réparable ; plafond et G4(b) zéro remplacement ; plan expiré ;
journal sans preuve ; concurrence 8 threads ; double ingestion.

## 4. Branchement futur (hors prototype, décisions restantes)

- **Point d'accroche** : `_ingest_plan_approval` doit appeler le
  remplacement quand `approval_status` est non-None mais expiré/
  révoqué, au lieu du gate `is None` sec ; côté WritePath,
  `approve()` refuse aujourd'hui tout second approbateur
  (`approval_exists`) et brûle le nonce frais en double-clic même
  approbateur — divergence assumée du prototype : approbation encore
  valide = refus **sans burn**. À trancher par le propriétaire A1.
- **Inbox non modélisée** : redépôt d'une preuve de remplacement dans
  l'inbox, déni local par preuve non vérifiée et récupération par
  redépôt (`plan-corrections-qa-a1.md` §5) restent à spécifier en
  A1.4 ; ici la preuve fraîche arrive directement au registre.
- **Valeurs à décider** : plafond 3 remplacements et TTL 600 s sont
  des bornes de prototype, pas des valeurs produit ; le contrat
  vérificateur doit distinguer `key_revoked` d'un `kid` inconnu
  throttlé (refresh JWKS) pour ne pas ouvrir le remplacement sur un
  simple retard de rotation.
- **Persistance** : registre et nonces brûlés en mémoire, comme
  WritePath actuel ; après redémarrage, approbation et burn sont
  perdus ensemble (plan à ré-approuver) — la durabilité relève du
  magasin `jti`/jobs, pas de ce prototype.
- Non vérifié : émetteur/JWKS réels (lot C), GUI de redépôt,
  multi-processus (verrou intra-processus seulement, comme
  `agent_loop` + verrou fichier à composer au branchement).
