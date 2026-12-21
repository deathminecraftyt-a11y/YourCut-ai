# Plan de branchement `approval_verifier_v2` → `agent_loop` réel

Date : 2026-12-21. Zone exclusive de cette mission : ce fichier.
**Aucun code modifié, aucun commit/push, aucun MCP déployé.** Ce plan
décrit le branchement à appliquer par le coordinateur (ou l'agent qu'il
désigne), étape par étape, chacune prouvée avant la suivante. Il
complète `plan-agent-loop-approbation.md` (lots A1/A2/B/C),
`plan-lot-a1-verificateur.md` (portes G1–G4), `approval-verifier-v2.md`
et `agent-loop-approval-sim.md` (simulation mémoire, hypothèses
G1=T1/G2/G4) en les confrontant au code réel du jour.

## 1. État prouvé le 2026-12-21 (lecture seule, cette machine)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier_v2.tests.test_verifier_v2 \
  yourcut.catalogue.jti_store.test_store
# Ran 58 tests in 10.295s — OK        (41 v2 + 17 magasin)

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security
# Ran 31 tests — FAILED (failures=4, errors=4)
#   tous : approval_unverified « aucun vérificateur d'approbation configuré »

grep -rn "approval_verifier_v2" yourcut/mcp/ yourcut/export/   # 0 occurrence
grep -rn "pure_verify_only" yourcut/ --include="*.py" \
  | grep -v catalogue/approval_verifier_v2                      # 0 occurrence
```

Chaîne réelle, premier point de divergence (numéros du jour, arbre en
mouvement — à re-vérifier au snapshot de l'étape 0) :

1. `yourcut/mcp/write_path.py` est durci et fail-closed :
   `WritePath(journal, approval_key=None, approval_verifier=None)`
   (`write_path.py:460-468`), `approve()` exige `proof`
   (`write_path.py:911-1021`), `apply()` **revérifie** la preuve
   (`write_path.py:1201-1202`), après le rejeu idempotent
   (`write_path.py:1077-1145` environ : un rejeu déjà commité rend le
   résultat sans repasser par l'approbation).
2. `yourcut/mcp/agent_loop.py` n'est pas recâblé :
   `WritePath(journal)` sans vérificateur (`agent_loop.py:731`),
   `wp.approve(...)` sans `proof` et avec `tool=<outil d'écriture>`
   (`agent_loop.py:917-920`), approbateur = session OS locale
   (`local_approver_id()`, `agent_loop.py:123-144`, contrôle
   `agent_loop.py:911-916`), `ApprovalInbox.approve(ident)` déclaratif
   (`agent_loop.py:335-394`), `approve_plan(plan_id)` sans preuve
   (`agent_loop.py:1255-1260`), actions sans plan déclaratives
   (`_execute_action_locked`, `agent_loop.py:980-1076`).
3. Aucun point d'injection production : `McpServer.__init__` ne prend
   pas de vérificateur, `agent_loop` construit
   `AgentLoop(self.root, actor_id=self._actor_id)` (`server.py:691-695`),
   `main()` construit `McpServer(args.root, raw_scopes)`
   (`server.py:1207-1240`). L'`actor_id` serveur est éphémère par
   session (`mcp:session-<hex>`, `server.py:634-656`).
4. Le prototype v2 est prêt comme base, non câblé :
   `ApprovalVerifierV2(issuer=ISSUER_PINNED, jwks_source=…,
   replay_store=… | pure_verify_only=True)`
   (`approval_verifier_v2/verifier.py:580-663`), `verify()` pure et
   répétable (`verifier.py:752-875`), `consume`/`verify_consumed`/`burn`
   typés (`verifier.py:876-1040` environ),
   `as_write_path_callback(expected=None, phase="approve"|"apply")`
   (`verifier.py:1042-1085` environ), liaison `ExpectedBinding`
   avec `tool=None` = G1=T1 (`verifier.py:365-404`).
5. Le magasin `yourcut/catalogue/jti_store/store.py` est un prototype
   mémoire : contrat logique `consume`/`verify_consumed`/`revoke`
   prouvé, **durabilité réelle non prouvée** (fsync, inter-processus,
   intégrité d'instantané — dit dans son propre en-tête,
   `store.py:43-47,181-198`), pas de statut `burned` distinct
   (tombstone `revoke`, écart documenté dans `approval-verifier-v2.md`).
6. La garde fetch JWKS (`jwks_fetch_gate`, `jwks-fetch-gate.md`) est un
   prototype à transport injecté : aucun transport HTTPS réel, aucun
   émetteur ni JWKS réel côté serveur Quantum (lot C, inexistant).

Verdict : état actuel sûr (fail-closed, rien ne s'écrit) mais chemin
plan → approbation → apply mort. Le branchement n'est **pas** un simple
« passer le callback » : quatre incompatibilités de contrat doivent être
résolues dans le code (§2), faute de quoi le branchement échouera ou,
pire, affaiblira la garantie anti-rejeu.

## 2. Incompatibilités de contrat à résoudre (constats, pas opinions)

### C1 — Le callback WritePath ne porte ni phase ni liaison (bloquant)

WritePath appelle `self._approval_verifier(claims, proof) is True`
(`write_path.py:876-880`) **deux fois avec le même callback** : à
`approve()` et à la revérification d'`apply()`. Le v2 exige au contraire
une `ExpectedBinding` par demande (plan/hash/projet/outil/niveau/
**acteur**/scope — l'acteur n'est même pas un paramètre de
`_verify_approval_proof`) et distingue les phases : `approve` = vérifier
sans consommer, `apply` = vérifier + consommer + re-vérifier.

Conséquences si on branche sans toucher WritePath :

- callback phase `apply` aux deux appels : le premier appel consomme le
  `jti`, le second est refusé en rejeu → tout apply échoue ;
- callback phase `approve` aux deux appels : rien n'est jamais consommé
  dans le magasin, l'anti-rejeu retombe sur le set mémoire
  `_used_approval_nonces` de WritePath (`write_path.py:468,970-1021`),
  perdu au redémarrage et par projet — on paie le v2 sans sa garantie ;
- adaptateur « à état » qui devine la phase au nombre d'appels :
  **rejeté** (critic-loop §7) — double-clic, approbation idempotente,
  deux plans, redémarrage entre approve et apply le cassent en silence.

→ Étape 1 obligatoire : faire évoluer le contrat WritePath pour passer
`binding` + `phase` au vérificateur (ou injecter deux callbacks
approve/apply). C'est le seul changement de contrat ; le format de
preuve et les claims ne bougent pas.

### C2 — Liaison `tool` : G1=T1 contre le `tool` d'écriture actuel

La preuve porte `tool="yourcut.plan_preview"` (G1=T1, seule valeur
connue de l'émetteur au moment de l'aperçu ; `ExpectedBinding.tool=None`
l'impose). Or `_ingest_plan_approval` appelle
`wp.approve(..., tool=<outil d'écriture>)` (`agent_loop.py:920`) et
WritePath exige `claims.tool == tool` (`write_path.py:896` environ) puis,
à l'apply, `approval.tool == tool` si les deux sont non nuls. Brancher
tel quel = refus systématique. → Passer `tool=None` (ou
`"yourcut.plan_preview"`) à `wp.approve` et traiter l'outil d'écriture
comme étiquette de journal seulement ; décision D2 (§6).

### C3 — Identité d'approbateur : session locale contre `sub` signé

L'ingestion exige `approver == local_approver_id()`
(`agent_loop.py:911-916`) et l'inbox fabrique cet approbateur sans
preuve. Avec le v2, l'identité vient du `sub` signé
(`approver_id == "user:" + sub`, imposé par le vérificateur) ; le
contrôle session locale doit disparaître du chemin d'approbation, et
`approver_id` transmis à `wp.approve` doit être dérivé des claims
décodés (non vérifiés à ce stade, étiquetés comme tels) puis confirmé
par la vérification complète. Garder les deux contrôles = refus de toute
preuve Quantum réelle (le `sub` n'est pas le nom de session OS).

### C4 — Acteur éphémère contre liaison `actor_id` signée

La preuve lie `actor_id` (anti auto-approbation et anti cross-acteur),
mais l'acteur serveur est régénéré à chaque session MCP
(`mcp:session-<hex>`). L'émetteur doit donc signer l'`actor_id` exact de
la demande figée (lu dans `pending/<id>.json`), et un redémarrage du
serveur entre aperçu et apply invalide la preuve (les plans en attente
sont de toute façon perdus au redémarrage : refus honnête, nouvel
aperçu). À décider : accepter cette fragilité (D4) ou stabiliser
l'identité d'acteur — ne pas « assouplir » la liaison pour la contourner.

## 3. Principes non négociables (repris des plans, inchangés)

- Jamais de HMAC partagé ni de mint côté agent en production ; émission
  serveur Quantum seul, Ed25519, `kid` + JWKS. `mint_approval_proof`
  sort du code production (étape 2).
- L'approbateur n'est jamais un paramètre ; aucun outil MCP n'approuve
  ni ne dépose de preuve. Canal humain : CLI `--proof-file` / GUI.
- Fail-closed partout, défaut `None` = comportement actuel préservé
  (lecture/preview OK, apply refusé `approval_unverified`). Aucun
  fallback déclaratif temporaire, aucun `pure_verify_only=True` en
  production (garde grep, étape 8).
- Une seule instance de vérificateur + un seul magasin par racine,
  partagés par tous les `WritePath` par projet (`_write_paths`,
  `agent_loop.py:654`) : un magasin par projet rouvrirait le rejeu
  cross-projet à `plan_id` égal.
- Le double de test émet, le code de production vérifie ; le double vit
  sous `tests/`, exclu des artefacts, prouvé par grep (étape 7-8).
- Aucun secret ni jeton au journal : `sub`, `kid`, `jti`, `auth_time`,
  empreinte SHA-256 de `sid` seulement. La preuve déposée vit dans
  l'inbox déjà en `0o600`/`0o700`, symlinks refusés à la lecture
  (`agent_loop.py:153-205`) — à conserver tel quel.

## 4. Étapes séquentielles (chacune prouvée avant la suivante)

Réservation de zones : un seul agent écrivain par fichier à la fois
(`write_path.py`, `agent_loop.py`, `server.py`, `approve.py`, nouveau
module vérificateur, suites de tests). Arbre partagé très modifié
(voir `git status` du jour) : ne jamais écraser le travail d'un autre
agent, relire chaque fichier juste avant de l'éditer.

### Étape 0 — Snapshot et baseline

- Photographier l'état : `git status`, numéros de ligne réels des
  points cités §1, baseline des suites (58 OK catalogue ; 31 tests
  agent_loop, 8 échecs `approval_unverified` attendus).
- Preuve : sortie des deux commandes du §1 consignée dans le journal de
  progression ; tout écart = re-planifier avant de coder.
- Rollback : aucun (lecture seule).

### Étape 1 — Contrat WritePath : `binding` + `phase` (résout C1, C2)

- `WritePath.__init__` accepte un vérificateur objet (ou deux
  callbacks) appelé en `verifier(claims, proof, binding, phase)` ;
  `binding` construit par WritePath depuis la demande figée
  (`plan_id`, `plan_hash`, `project_id`, `tool=None` selon D2,
  `approval_level`, `actor_id` du plan, scope write_path).
  Compatibilité : l'ancien callback `(claims, proof)` et le chemin HMAC
  restent acceptés **en test seulement** le temps de l'étape 7, puis le
  HMAC sort (étape 2) ; en production, seul le contrat complet est câblé.
- `approve()` appelle phase `"approve"` (pur, ne consomme rien) ;
  la revérification d'`apply()` appelle phase `"apply"` (consomme +
  `verify_consumed`), toujours **après** le rejeu idempotent et les
  pré-contrôles (révision, niveau, outil, expiration) : aucun refus
  prévisible ne doit brûler le `jti`. Échec d'exécution **après**
  consommation = terminal pour la preuve (nouvel aperçu + nouvelle
  approbation, jamais de retry silencieux) — comportement déjà assumé
  par le v2, à annoncer dans le message d'erreur.
- Double-clic / approbation idempotente même approbateur
  (`write_path.py:972-980` environ) : si une preuve fraîche supplante
  l'ancienne, brûler l'ancienne via `burn(reason="superseded")` au lieu
  de seulement ajouter son nonce au set mémoire ; sinon l'ancienne
  preuve reste consommable. Idem rejet après approbation
  (`burn(reason="rejected")`) et remplacement dans l'inbox (étape 4).
- Preuves : `test_write_path` adapté au nouveau contrat, vert sans
  affaiblir d'assertion ; tests nouveaux — approve puis apply =
  exactement une consommation ; apply refusé en pré-contrôle = `jti`
  non brûlé, présentation légitime ensuite OK ; rejeu idempotent après
  succès = résultat rejoué sans double consommation ; preuve supplantée
  brûlée non exécutable.
- Rollback : revert du seul `write_path.py` + ses tests ; sans
  vérificateur injecté le comportement reste fail-closed identique.

### Étape 2 — Promotion du vérificateur en production

- Déplacer/copier `approval_verifier_v2/verifier.py` vers
  `yourcut/mcp/approval_verifier.py` (emplacement à valider, D5) en
  important le contrat `jti_store` promu de même, ou garder l'import
  catalogue si le packaging inclut `yourcut/catalogue/` — **à prouver
  par le contenu réel de chaque artefact**, pas à supposer (les
  prototypes catalogue ne doivent pas fuiter dans l'artefact livré, et
  inversement le vérificateur promu doit y être).
- Retirer `mint_approval_proof` de `write_path.py` + `__all__`
  (déplacé dans le double de test, étape 7) ; garde grep : aucun mint
  importable hors `tests/`.
- Ne pas fusionner l'Ed25519 du v2 avec celui de
  `engines/voice/consent.py` dans cette étape (extraction partagée =
  lot séparé déjà planifié) ; noter la duplication comme dette assumée.
- Preuves : les 41 tests v2 + 17 magasin rejoués sur le module promu,
  verts ; grep `mint_|_TEST_SEED|test.invalid|test-only` hors `tests/`
  = 0 ; import du module promu par `agent_loop`/`server` seulement,
  jamais l'inverse.
- Rollback : supprimer le module promu, restaurer les imports ; le
  prototype catalogue reste intact et redevient la référence.

### Étape 3 — Injection `main → McpServer → AgentLoop → WritePath`

- `AgentLoop(root, actor_id=…, approval_verifier=None)` stocke le
  vérificateur ; `_write_path()` construit
  `WritePath(journal, approval_verifier=self._approval_verifier)`
  (`agent_loop.py:731`), jamais `approval_key`. Même instance partagée
  entre projets (§3).
- `McpServer(..., approval_verifier=None)` transmet à `AgentLoop`
  (`server.py:691-695`) ; `main()` construit le vérificateur production
  (issuer épinglé en constante, source JWKS de l'étape 6, magasin de
  l'étape 6) et le passe. Échec de construction au démarrage =
  démarrer en lecture/preview, apply fail-closed, l'annoncer — pas de
  crash, pas de fallback, aucun override d'issuer par environnement.
- Preuves : test d'identité d'objet (même instance de `main` simulé
  jusqu'aux `WritePath` de deux projets) ; vérificateur `None` =
  apply refusé, preview/lecture intacts (le comportement actuel devient
  un test explicite) ; aucun outil MCP n'expose approve/dépôt de preuve
  (grep des specs d'outils + test).
- Rollback : repasser `None` partout (défaut) = retour exact à l'état
  actuel fail-closed, sans migration de données.

### Étape 4 — Inbox, CLI et GUI : dépôt de preuve opaque

- `ApprovalInbox.approve(ident, *, proof)` dépose le `proof` opaque
  plus les champs d'affichage dérivés des claims décodés
  (`approver_id`, `sub`, expiration), étiquetés **non vérifiés** ;
  remplacement par une assertion fraîche = burn de l'ancienne si elle
  avait été vérifiée (étape 1), sinon simple écrasement ; rejet local
  effacé au dépôt. `local_approver_id()` sort du chemin d'approbation
  (le garder, le cas échéant, pour l'affichage seulement).
- CLI `approve.py` : `approve <id> --proof-file <fichier>` (un seul
  jeton `b64url.b64url`, borné, blanc de bord toléré) ; sans
  `--proof-file`, refus honnête expliquant la connexion Quantum
  requise. La CLI ne minte rien, ne connaît aucune clé.
  `AgentLoop.approve_plan(plan_id, *, proof)` même contrat pour la GUI.
- Preuves : dépôt idempotent à preuve égale ; preuve illisible /
  surdimensionnée refusée sans écriture ; diff tronqué et demande
  expirée refusés au dépôt ; fichier d'approbation en `0o600`,
  symlink refusé ; `approver_id`/`sub` en paramètre = refus explicite.
- Rollback : les anciens fichiers d'approbation sans `proof` sont
  refusés par le nouveau code (`approval_unverified`, rien consommé) ;
  les nouveaux fichiers avec `proof` sont refusés par l'ancien code
  (approbateur ≠ session locale) — dans les deux sens, fail-closed,
  nouvelle approbation requise, aucune écriture partielle.

### Étape 5 — Ingestion signée et actions sans plan (résout C2, C3)

- `_ingest_plan_approval` : lire `proof` (absent →
  `approval_unverified`, rien consommé), contrôles registre existants
  conservés (niveau, cible, diff tronqué, acteur de la demande),
  pré-filtre acteur/auto-approbation sur claims décodés, suppression du
  contrôle `approver == local_approver_id()`, puis
  `wp.approve(plan_id, plan_hash, approver_id=claims["approver_id"],
  approval_level=…, tool=None, proof=proof)` (D2) ; `_apply_plan_locked`
  passe l'outil d'écriture en étiquette de journal seulement.
- Actions sans plan (undo/redo/snapshot/création,
  `_execute_action_locked`) : même mécanisme, liaison
  `approval_request_id` (= `plan_id`) + `action_hash` (= `plan_hash`) +
  outil/niveau/acteur/projet, double vérification, consommation à
  l'exécution, rejeu idempotent par `idempotency_key` sans
  ré-exécution ni double consommation. Constat simulation à confirmer :
  `create_project` doit figer le `project_id` à créer dans la demande
  (le vérificateur refuse un `project_id` vide). Sans cette sous-étape,
  les actions restent déclaratives et doivent être annoncées comme
  telles — décision D3.
- Rejet : reste local déclaratif à ce stade (forgeable = déni de
  service ciblé, aucune écriture) ; rejet/révocation signés = lot B.
- Preuves : les 8 échecs baseline passent ; négatifs nouveaux (§5) ;
  journal sans preuve ni `sid` en clair.
- Rollback : revert `agent_loop.py` seul = retour déclaratif + WritePath
  fail-closed (apply de nouveau mort, mais sûr) ; les `jti` déjà
  consommés/brûlés le restent (voir §8).

### Étape 6 — Source JWKS réelle et magasin durable (dépendances externes)

- Transport HTTPS réel derrière `jwks_fetch_gate` : issuer épinglé
  `https://quantum-mcp-nlox.vercel.app`, chemin
  `/.well-known/jwks.json`, timeout total 3 s, réponse ≤ 64 Kio en
  streaming, redirections refusées, aucun en-tête d'auth, erreurs
  codées sans URL/corps. Cache 300 s + cooldown 60 s restent au
  vérificateur (pas de double cache). **L'endpoint d'émission et le
  JWKS réel n'existent pas encore côté serveur Quantum (lot C)** :
  tant qu'ils n'existent pas, le branchement est prouvé par double
  étiqueté seulement, et annoncé comme tel.
- Magasin `jti` : décider mémoire (D1) ou durable. Durable = fichier
  sous la racine inbox, écriture atomique + fsync + verrou
  inter-processus (même famille que `loop.lock`), relecture au
  démarrage, statut `burned` distinct, purge bornée ; prouvé par
  redémarrage réel et concurrence de processus, pas seulement threads.
- Preuves : source lente/énorme/redirigée refusée codée ; rotation de
  clé servie après cooldown au plus tard ; `kid` inconnu en rafale =
  1 fetch ; magasin : rejeu refusé après redémarrage du processus.
- Rollback : source JWKS coupée = `approval_jwks_unavailable`,
  fail-closed, cache conservé non servi (aucun stale-if-error, D3 des
  plans) ; magasin durable illisible = refus codé, jamais de remise à
  zéro silencieuse (qui rouvrirait tous les rejeux).

### Étape 7 — Double de test et adaptation des suites

- `yourcut/mcp/tests/approval_double.py` : émetteur de test seul
  (paire éphémère ou seed fixe étiquetée `TEST ONLY`,
  `kid="test-only-approval"`, `iss="https://test.invalid/quantum"`),
  mint des claims sur-ensemble signés sur le domaine
  `yourcut.approval.v1`, fabrique un vérificateur **production** avec
  issuer de test + JWKS statique + magasin mémoire. Aucune variable
  d'environnement de mint.
- `test_agent_loop` / `test_agent_loop_security` construisent
  `McpServer`/`AgentLoop` avec ce vérificateur ; le helper CLI lit la
  demande figée, minte via le double, écrit un fichier temporaire et
  invoque la vraie CLI en sous-processus avec `--proof-file`.
- Preuves : suites complètes vertes (§5), assertions existantes non
  affaiblies (le test « approbateur forgé ≠ session locale » devient
  signature/`sub` forgés).
- Rollback : le double ne vit que sous `tests/` ; le retirer casse les
  suites, jamais la production.

### Étape 8 — Gardes et clôture

- Greps CI : import du double / `mint_approval_proof` hors `tests/` = 0 ;
  `pure_verify_only=True` hors tests = 0 usage ; `approval_key` sur le
  chemin agent_loop/server = 0 ; staging de chaque artefact
  (tarball/DMG/MSI/flatpak) : `test-only-approval`, `test.invalid`,
  seed de test = 0 occurrence, et module vérificateur promu présent.
- Re-preuve des ids conditionnels 135–139/585 seulement après étapes
  1–5+7 vertes, et libellée « par double étiqueté » tant que le lot C
  n'existe pas ; jamais « prouvé en production » sur la foi des suites.

## 5. Critères de clôture (preuves, pas intentions)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.mcp.tests.test_agent_loop -v            # 12/12
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.mcp.tests.test_agent_loop_security -v   # 19/19
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest yourcut.mcp.tests.test_write_path -v            # non-régression
# + module vérificateur promu (41 cas v2 adaptés) + magasin (17) + suite mcp complète
```

Tests négatifs nouveaux exigés, chacun « refusé, rien écrit, rien
consommé sauf mention contraire » : preuve absente/illisible/forgée/
claim altéré ; `kid` inconnu après refresh borné ; `iss`/`aud`
étrangers dont jeton du double présenté au vérificateur épinglé ;
cross-plan, cross-scope, niveau/outil/acteur différents ;
auto-approbation signée ; expirée à l'approbation **et** entre
approbation et apply, TTL > 600 s, `enhanced` sans step-up récent ;
rejeu après apply et sur nouveau plan ; preuve supplantée brûlée ;
double-clic idempotent ; vérificateur `None` fail-closed ; actions
sans preuve/forgées ; exclusion du double des artefacts. Plus, si D1 =
durable : rejeu refusé après redémarrage réel du processus.

## 6. Décisions bloquantes (à trancher avant l'étape indiquée)

| # | Décision | Recommandation | Bloque |
|---|---|---|---|
| D1 | Magasin `jti` mémoire ou durable inter-processus ? Mémoire = anti-rejeu perdu au redémarrage, compensé partiellement par la liaison `plan_id` (plan perdu aussi) mais pas pour les actions ni en multi-processus même racine. | Durable avant toute annonce « production » ; mémoire acceptable pour prouver le branchement par double, annoncé comme tel. | Étape 6, clôture |
| D2 | Liaison `tool` (G1) : T1 `plan_preview` + outil d'écriture en étiquette, ou T2 outil d'écriture signé (exige que l'émetteur connaisse l'outil d'apply, specs serveur à re-planifier). | T1 (déjà simulé et testé). | Étapes 1, 5 |
| D3 | Actions sans plan signées dans le même chantier (A2) ou annoncées non signées ? | Même chantier : sinon undo/snapshot/création restent le maillon déclaratif. | Étape 5, clôture |
| D4 | `actor_id` éphémère par session accepté (preuve liée à la session, redémarrage = nouvel aperçu) ou identité d'acteur stable ? | Accepter l'éphémère, l'annoncer dans l'erreur ; ne pas assouplir la liaison. | Étapes 3, 5 |
| D5 | Emplacement du module promu (`yourcut/mcp/approval_verifier.py` proposé) et sort du prototype catalogue (archive ou suppression après promotion). | `yourcut/mcp/`, prototype conservé jusqu'à clôture puis archivé. | Étape 2 |
| D6 | Émission Quantum réelle (endpoint, JWKS, step-up WebAuthn, UX d'obtention : `--proof-file` puis device flow, mode local hors-ligne clé d'appareil oui/non et pour quels niveaux) — lot C, hors repo. | `--proof-file` d'abord ; hors-ligne jamais pour `enhanced`/publish. | Production réelle |
| D7 | Liste `amr` forte et TTL exacts (600 s write / 300 s publish déjà dans le v2), mapping `approver_id="user:"+sub` confirmé. | Garder les valeurs v2. | Étape 5 |

## 7. Critic-loop — passe adversariale sur ce plan

- **Adaptateur à état** (deviner approve/apply au compteur d'appels) :
  rejeté §2-C1 ; si un agent le propose pour « éviter de toucher
  WritePath », c'est un affaiblissement, pas un raccourci.
- **Consommation trop tôt** : si la phase `apply` consomme avant les
  pré-contrôles d'exécution, un refus prévisible brûle une preuve
  légitime (déni de service par l'agent lui-même). L'ordre de l'étape 1
  (rejeu idempotent → pré-contrôles → consommation → exécution) est un
  critère de test, pas une préférence.
- **Échec après consommation** : l'exécution peut échouer après le burn
  (journal, bundle) ; la preuve est morte, il faut un nouvel aperçu.
  Vérifier que le message d'erreur le dit et que l'idempotence ne
  « ressuscite » pas la preuve.
- **Deux processus, même racine** : `loop.lock` sérialise la boucle
  agent, mais un magasin mémoire par processus ne voit pas les
  consommations de l'autre ; D1 durable + verrou fichier ferme ce trou,
  sinon le documenter comme limite assumée.
- **Preuve volée dans l'inbox** : fichier `0o600`, mais tout processus
  du même utilisateur peut la relire et la présenter avant l'agent ;
  la liaison plan/acteur + TTL 600 s + consommation unique bornent
  l'impact à « appliquer le plan exact approuvé », jamais autre chose.
- **Horloge** : TTL/skew supposent une horloge murale saine des deux
  côtés ; cooldown JWKS sur horloge monotone injectée (déjà v2).
  Rotation de clé pendant le cooldown : servie ≤ 60 s plus tard,
  dans le TTL preuve — testé v2, à re-tester câblé.
- **Ce qui échouerait chez l'utilisateur** : serveur Quantum sans
  endpoint d'émission (lot C) → `--proof-file` inutilisable en réel
  malgré des suites vertes ; GUI n'appelant pas encore
  `approve_plan(proof=…)` ; artefact sans le module promu ou avec le
  double dedans. Ces trois points sont des preuves d'étape 6/8, pas
  des évidences.

## 8. Rollback global et limites

- Rollback par étape décrit §4 ; rollback global = défaut `None`
  partout (étape 3) ou revert des fichiers touchés : retour à l'état
  actuel fail-closed, lecture/preview intacts, aucune migration de
  données (journal et bundles inchangés de format ; le journal
  n'enregistre que nonce/`sub`/`kid`/`jti`, jamais la preuve).
- Irréversible assumé : un `jti` consommé ou brûlé le reste après
  rollback ; les approbations en vol au moment du rollback sont
  refusées et doivent être redemandées. Aucun rollback ne doit
  réinitialiser le magasin (réouverture des rejeux).
- Non vérifié par ce plan : émission Quantum et JWKS réels, step-up
  WebAuthn, GUI en conditions réelles, appareil réel de Nlox, contenu
  Python exact des artefacts DMG/MSI/flatpak, performance Ed25519
  Python pur sous charge (une vérification par approbation/apply, hors
  chemin chaud ; médiane mesurée ≈ 16,6 ms par lot de 200 `verify()`
  dans `approval-verifier-v2.md`), durabilité du magasin tant que D1
  n'est pas tranché et prouvé.
- Ce plan n'autorise ni le branchement, ni un commit/push, ni un
  déploiement MCP : il attend les décisions D1–D7 et la réservation des
  zones par le coordinateur.
