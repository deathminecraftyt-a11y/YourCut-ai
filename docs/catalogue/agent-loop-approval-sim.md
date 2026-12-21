# Prototype simulation recâblage `agent_loop` — approbation signée

Date : 2026-12-21. Sources : `plan-agent-loop-approbation.md` (lots
A1+A2), `plan-lot-a1-verificateur.md` (portes G1/G2/G4),
`statuts-correction-sim.md` (ids conditionnels). Méthode :
root-cause-debugger (cause déjà prouvée par les plans : WritePath durci
fail-closed, `agent_loop` non recâblé, aucun point d'injection
production ; la simulation modélise le recâblage cible, elle ne le
réalise pas).
Zone exclusive : `yourcut/catalogue/agent_loop_approval_sim/` + ce
fichier. **Aucun code produit modifié, aucun commit/push.**

## Nature

Simulation **mémoire seulement** du chemin demande → preuve signée →
apply/action, pour éprouver le contrat avant le lot A1 réel :

- aucune E/S (pas de fichier, réseau, bundle, journal disque) ; le
  contenu d'un `--proof-file` est fourni en texte par l'appelant,
  horloge injectée ;
- aucun import `yourcut.mcp.*` ; seul le vérificateur prototype
  catalogue (`yourcut/catalogue/approval_verifier/`) est réutilisé,
  comme objet **injecté** par l'appelant ;
- **aucune émission dans le simulateur** : pas de signature, clé,
  secret ni approbateur déclaratif de session locale. Émettre une
  preuve de test appartient aux tests seuls (fixture étiquetée
  `test.invalid` / `test-only-approval` du prototype) — garde par test
  + grep : `mint_`, `ed25519_sign`, `_scalarmult`, `fixtures_test_only`,
  `approval_key`, `local_approver_id`, import `yourcut.mcp` = 0
  occurrence dans `simulateur.py`/`__init__.py` (vérifié le 2026-12-21) ;
- fail-closed : sans vérificateur injecté (défaut `None` = état produit
  actuel), aperçu/dépôt/lecture fonctionnent, apply et actions refusent
  `approval_unverified`, rien n'est exécuté ni consommé.

```python
from yourcut.catalogue.agent_loop_approval_sim import (
    construire_chaine, evaluer_ids_conditionnels,
    simuler_ids_conditionnels,
)

server = construire_chaine(actor_id="agent-1",
                           approval_verifier=verifier_injecte,  # ou None
                           clock=horloge)
loop = server.agent_loop                 # injection main->server->loop->WP
loop.deposit_plan(plan_id=..., plan_hash=..., project_id=...,
                  expires_at=...)
loop.approve_via_proof_file(plan_id, proof_file_text=texte_assertion)
loop.apply_plan(plan_id, plan_hash, tool="yourcut.clip_trim")
loop.deposit_action(action="undo", approval_request_id=..., ...)
loop.execute_action(approval_request_id, idempotency_key=..., executor=...)
```

## Ce qui est modélisé

1. **Injection vérificateur** `main -> McpServer -> AgentLoop ->
   WritePath` (défaut `None` partout, construit une fois, identité
   d'objet vérifiée par test). Aucun outil MCP simulé n'expose approve
   ni le dépôt de preuve : l'approbation reste le canal humain.
2. **Proof-file** (`analyser_proof_file`, `approve_via_proof_file`,
   alias `approve_plan`) : un seul jeton `b64url.b64url`, ≤ 16 384
   octets, blanc de bord toléré ; sans proof-file, refus honnête
   `approval_proof_required` (connexion Quantum requise, lot C) ;
   `approver_id`/`sub` en paramètre = refus explicite (l'approbateur
   n'est jamais un paramètre). Dépôt opaque, affichage dérivé des
   claims décodés étiqueté **non vérifié**, idempotent à preuve égale,
   remplacement par assertion fraîche, rejet local effacé ; diff
   tronqué et demande expirée refusés au dépôt.
3. **Plan apply approuvé/refusé** : rejet local déclaratif
   (`plan_rejected`, signé = lot B), absence de preuve
   (`plan_not_approved`, rien consommé), registre figé revérifié,
   pré-filtre acteur/auto-approbation sur claims non vérifiés (G4),
   vérification à l'ingestion **et** revérification à l'apply
   (2 vérifications par apply réussi, comptées), nonce consommé une
   fois à l'ingestion, plan à usage unique, journal sans preuve ni
   `sid` (`sub`/`kid`/`jti`/empreinte SHA-256 de `sid` seulement).
   Refusés et rien exécuté/consommé : preuve forgée (clé hors JWKS),
   claim altéré, cross-plan, cross-scope, niveau/acteur différents,
   auto-approbation signée, `enhanced` sans step-up, jeton du double
   présenté au vérificateur épinglé production, rejeu de nonce sur un
   nouveau plan, redépôt/second apply après consommation.
   Expiration entre dépôt et apply : `approval_expired`, plan intact,
   assertion fraîche (nouveau `jti`) acceptée — jamais de prolongation
   silencieuse. Revérification d'apply en échec après ingestion OK
   (callback instable simulé) : `plan_not_approved`, plan non consommé.
4. **Actions sans plan (A2)** : undo/redo/snapshot/create_project,
   liaison claims `approval_request_id` (= `plan_id`) + `action_hash`
   (= `plan_hash`) + outil/niveau/acteur/projet, double vérification,
   exécuteur jamais appelé sans preuve valide, rejeu idempotent par
   `idempotency_key` sans ré-exécution. **Constat** : le vérificateur
   refuse un claim `project_id` vide, donc `create_project` doit figer
   l'id du projet à créer dans la demande — la simulation l'exige au
   dépôt (`invalid_argument` sinon) ; à confirmer au lot A2 réel.
5. **Ids conditionnels 135-139/585** : `simuler_ids_conditionnels`
   exerce un scénario plan → proof-file → apply par id (135/136/137/
   138/139 `clip_move`/`clip_split`/`clip_split`/`clip_trim`/
   `clip_trim`, 585 `captions_update`, lus dans `agent-016.json`/
   `agent-067.json`), preuve fournie par callback (humain en produit,
   fixture en test). `evaluer_ids_conditionnels` encode la règle :
   simulation verte seule = `conditionnel_non_reprouve` (risque
   16 → 10 prouvées IA si le recâblage n'aboutit pas) ; + suite
   `test_agent_loop` verte = re-prouvable par double étiqueté, pas en
   production ; + émission Quantum réelle (lot C) = re-prouvable en
   production. **Aucun statut n'est changé ici.**

## Hypothèses prises (portes non tranchées du plan lot A1)

Options **recommandées** des plans, à valider par le coordinateur
avant le lot réel — la simulation les rend testables, elle ne les
décide pas :

- **G1 = T1** : `claims.tool == "yourcut.plan_preview"` (outil de la
  demande figée, seul connu de l'émetteur) ; l'outil d'écriture de
  l'apply n'est qu'une étiquette de journal. Une preuve signée pour
  l'outil d'écriture est donc refusée en simulation (testé).
- **G2** : binding construit par demande (pas figé à la construction) ;
  callback `(claims, proof, binding)` accepté, ancien
  `(claims, proof)` toléré en simulation, liaisons registre alors
  revérifiées par la simulation.
- **G4** : pas de consommateur `jti` câblé dans le vérificateur (la
  preuve est vérifiée deux fois) ; anti-rejeu = nonce mémoire de la
  simulation (magasin durable = lot B).

## Tests (chiffres exacts, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.agent_loop_approval_sim.test_agent_loop_approval_sim
# Ran 22 tests — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.agent_loop_approval_sim.test_agent_loop_approval_sim \
  yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.catalogue.statuts_correction_sim.test_statuts_correction_sim
# Ran 42 tests — OK (skipped=1 : test réel statuts, sans sa variable)
# = 22 simulation + 10 vérificateur prototype + 10 statuts (1 ignoré)
```

22 tests simulation : injection (chaîne, fail-closed sans
vérificateur plan+action, `actor_id` `user:*` refusé), proof-file
(analyse, refus sans fichier, approbateur-paramètre, dépôt non vérifié
idempotent, diff tronqué), plan (apply double vérification + journal
propre + usage unique, sans preuve/rejeté, forgées/cross/auto,
expiration puis assertion fraîche, revérification d'apply en échec,
rejeu nonce, step-up `enhanced`, double refusé par l'issuer épinglé),
actions (4 actions signées exécutées une fois + rejeu idempotent,
`create_project` exige `project_id` figé, sans preuve/forgée/cross),
ids (6 scénarios OK, 12 vérifications, statut inchangé ; portes
d'évaluation), gardes (aucune émission/produit dans le simulateur,
résumé sérialisable sans preuve ni `sid`).

## Non vérifié / hors périmètre

Recâblage produit réel (lots A1/A2 : extraction Ed25519, promotion du
vérificateur, injection `server.py`/`agent_loop.py`, CLI
`--proof-file` réelle, adaptation des suites `test_agent_loop`
12 + `test_agent_loop_security` 19), émission Quantum et JWKS réels
(lot C, inexistants), GUI, appareil réel, exclusion du double des
artefacts, performance. La simulation ne prouve ni les ids 135-139/585
ni le chemin produit : elle prouve que le contrat simulé (injection,
proof-file, double vérification, actions signées) tient sous les
hypothèses G1=T1/G2/G4, avec le vérificateur prototype comme code de
vérification et la fixture étiquetée comme seul émetteur.
