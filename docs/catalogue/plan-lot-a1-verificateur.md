# Plan lot A1 — extraction Ed25519 partagée + câblage du vérificateur d'approbation

Date : 2026-12-21 (~16:10 CET). Sources lues : `plan-agent-loop-approbation.md`
(§3–§8, lot A1 du tableau §7) et `approval-verifier-prototype.md` + code du
prototype `yourcut/catalogue/approval_verifier/`, relus contre l'arbre actuel
(`agent_loop.py`, `server.py`, `approve.py`, `write_path.py`,
`engines/voice/consent.py`).

**Ce document est un plan, pas une application.** Aucun code modifié, aucun
commit. Zone exclusive de cette mission : ce fichier seul. L'exécution du
lot A1 appartient au coordinateur / à l'agent désigné, étape par étape (§4),
chaque étape prouvée (§6) avant la suivante. A2 (actions sans plan signées),
B (claims P0 natifs, `jti` durable) et C (émission Quantum réelle) sont hors
périmètre, inchangés par rapport au plan agent-loop.

## 1. Baseline prouvée le 2026-12-21 (lecture seule)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.engines.voice.tests.test_consent_signature
# Ran 28 tests — OK   (10 prototype + 18 consentement)

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security \
  yourcut.mcp.tests.test_write_path
# Ran 57 tests — FAILED (failures=4, errors=4)
# les 8 échecs : approval_unverified « aucun vérificateur configuré »
```

État de départ confirmé : le durcissement WritePath est en place
(`write_path.py:859-868` refus fail-closed, `:876-878` callback
`approval_verifier(claims, proof)`, revérification à l'apply), aucun point
d'injection production n'existe (`agent_loop.py:731` `WritePath(journal)`
sans vérificateur, `server.py:693-694` `AgentLoop(...)` sans vérificateur,
`server.py:1230` `main()` sans construction), l'inbox/CLI approuvent encore
par identité de session locale (`agent_loop.py:335-389`, `approve.py:92-96`).

Arbre de travail **sale et partagé** (agents parallèles) : `agent_loop.py`,
`approve.py`, les deux suites agent_loop et tout le prototype sont non
suivis (`??`), `write_path.py`, `server.py`, `consent.py` sont modifiés
(`M`). Conséquence directe sur le rollback : §7, jamais de `git checkout`.

## 2. Divergences constatées entre les deux implémentations Ed25519

L'extraction n'est pas un copier-coller : les deux copies divergent.

| Point | `engines/voice/consent.py:180-311` | prototype `verifier.py:48-137` |
|---|---|---|
| Coordonnées étendues | `(X, Y, T, Z)`, identité `(0,1,0,1)` | `(X, Y, Z, T)`, identité `(0,1,1,0)` |
| Point de base | `_xrecover` force x pair (`consent.py:200-201`) | correction explicite après coup (`verifier.py:65-67`) |
| Small-order | rejeté pour A **et** R (`_is_small_order`, `:262-263`, `:305`) | **absent** |
| Canonique | y < q, sign bit x=0 refusés (`:247-259`) | idem + ré-encodage de A comparé à la clé (`:129-130`), pas de R |
| API | sign + public + verify (signataire voix) | verify seul ; la fixture signe via les privés `_B/_L/_encode_point/_scalarmult` (`fixtures_test_only.py:15`) |

Décision d'extraction (§4.1) : base = implémentation `consent.py` (la plus
stricte, déjà éprouvée par 18 tests dont vecteur RFC 8032), **plus** le
contrôle de ré-encodage canonique du prototype étendu à A et R. Une
troisième copie catalogue existe (`catalogue/p0_voix/consentement.py`) :
hors périmètre A1, ne pas toucher, la duplication catalogue est assumée.

## 3. Décisions à trancher avant de coder (portes du lot)

Quatre points que le plan agent-loop ne fermait pas et que la lecture du
code rend bloquants. Recommandation donnée pour chacun ; le coordinateur
tranche, l'exécutant ne devine pas.

### G1 — Liaison `tool` des claims (bloquant A1.3)

La demande figée porte `tool = "yourcut.plan_preview"`
(`agent_loop.py:269`, dépôt), mais l'apply reçoit le nom de l'outil
d'écriture réel (`server.py:995-1000`, `tool=name`) et WritePath exige
`claims.tool == tool` à l'approbation (`write_path.py:895`) puis
`approval.tool == tool` à l'apply. L'émetteur (serveur Quantum, double de
test) ne connaît que la demande figée : il ne peut pas signer un outil
d'écriture choisi plus tard.

- **T1 (recommandé)** : `claims.tool = "yourcut.plan_preview"` (outil de la
  demande figée, seul connu de l'émetteur) ; l'ingestion appelle
  `wp.approve(..., tool="yourcut.plan_preview", proof=proof)` ;
  `_apply_plan_locked` passe `tool=None` à `wp.apply` (le nom d'outil reste
  dans le label/journal). Justification : `plan_hash` lie les opérations
  exactes et `approval_level` est lié séparément ; l'outil d'entrée n'est
  pas une frontière de sécurité — rejouer le même plan via un autre outil
  produit la même mutation approuvée.
- T2 : `plan_preview` reçoit un `intended_tool` figé au dépôt, signé tel
  quel. Plus strict, mais change le schéma MCP et l'UX d'aperçu ; à ne
  choisir que si le coordinateur veut la liaison outil d'écriture.

### G2 — Contrat du callback vérificateur (bloquant A1.2/A1.3)

Le prototype exige un `ExpectedBinding` par plan
(`verifier.py:345-355`), mais WritePath fige le callback à la construction
(`write_path.py:461-467`) et un même WritePath sert plusieurs plans/outils,
avec revérification à l'apply. Un binding figé à la construction est donc
impossible ; un état mutable partagé (binding posé avant l'appel) est
fragile en concurrence.

- **Recommandé** : étendre le contrat en
  `approval_verifier(claims, proof, binding)` où `binding` est un dict
  construit par `_verify_approval_proof` depuis ses paramètres
  (`plan_id, plan_hash, project_id, approver_id, approval_level, tool`)
  plus `actor_id` (connu : `pending.actor_id` à l'approbation,
  `actor_id` à l'apply — `_verify_approval_proof` gagne un paramètre
  interne `actor_id`). `ApprovalVerifier.__call__` construit
  l'`ExpectedBinding` (scope `yourcut.mcp.write_path.approve`) et renvoie
  `True`/`False` fail-closed. Le seul double existant
  (`test_write_path.py:317-323`) est adapté à la nouvelle signature.
  `export/publish.py` garde son contrat actuel (lot B, ne pas toucher).

### G3 — Surface de signature du module partagé

`consent.py` a besoin de signer (côté sujet voix), le vérificateur MCP ne
doit importer que la vérification, la fixture de test a besoin de signer.

- **Recommandé** : `yourcut/core/ed25519.py` expose `ed25519_verify`,
  `ed25519_public_key`, `ed25519_sign` (API publique unique, docstring :
  signature = acte du détenteur de la graine, jamais sur l'hôte MCP) et un
  validateur de clé publique pour le JWKS (remplace l'import privé de
  `_decode_point`). `approval_verifier.py` n'importe que `ed25519_verify`
  (+ validateur) — garde par grep (§6). `consent.py` réexporte les alias
  historiques `_ed25519_sign`, `_ed25519_verify`, `ed25519_public_key` pour
  que ses tests et `engines/voice/__init__.py` restent inchangés.

### G4 — `jti_consumer` du prototype : ne pas câbler en A1

`verify()` est appelé **deux fois** par preuve (approbation puis
revérification à l'apply, `write_path.py:1201-1202` équivalent actuel).
Câbler le `jti_consumer` du prototype (`verifier.py:338-341`) consommerait
le `jti` à l'approbation et ferait échouer l'apply. En A1 :
`jti_consumer=None`, anti-rejeu = nonce mémoire WritePath
(`_used_approval_nonces`, déjà en place) ; magasin durable = lot B.
De même, l'ingestion ne pré-vérifie pas la preuve (coût Ed25519 doublé,
aucun gain) : elle décode les claims **non vérifiés** pour extraire
`approver_id` et pré-filtrer `actor_id`/`sub`, la vérification réelle a
lieu dans `wp.approve` via le callback (la signature couvre
`approver_id`, la tautologie param/claim est donc sûre).

Décisions déjà ouvertes du plan agent-loop §9 (URL JWKS réelle, liste
`amr`, mapping `user:sub`, UX device flow) : inchangées, non bloquantes
pour A1 sauf l'URL JWKS par défaut (§4.2).

## 4. Étapes du lot A1 (séquentielles, prouvées une à une)

### A1.0 — Snapshot préalable (obligatoire, arbre partagé)

Copier hors dépôt chaque fichier du §5 (créés : noter l'absence) avec un
manifeste SHA-256, p. ex. `~/workspace/YourCut-ai/.cache/a1-snapshot/`
ou dossier daté du coordinateur. Aucun `git stash/checkout` : les fichiers
non suivis et les modifications d'autres agents doivent survivre au lot
et à son rollback.

### A1.1 — Extraction Ed25519 partagée

1. Créer `yourcut/core/ed25519.py` : déplacement de
   `consent.py:180-311` (constantes, point, sign, verify) + ré-encodage
   canonique A/R du prototype (§2) + validateur de clé publique (G3).
   Stdlib seule, données publiques pour verify, aucun secret.
2. `consent.py` : supprimer le bloc déplacé, importer depuis
   `yourcut.core.ed25519`, réexporter les alias historiques. Le reste du
   fichier (domaine, payload, trust) inchangé.
3. Créer `yourcut/core/tests/test_ed25519.py` : vecteurs RFC 8032 §7.1
   (dont TEST 1, encodage base `5866…66`), sign/verify aller-retour,
   signature forgée, `S >= L`, points non canoniques, small-order A et R,
   longueurs invalides. Reprendre les cas déjà couverts par
   `test_consent_signature.py:78-97` sans les retirer de là.
4. Preuve de l'étape : §6, commandes 1–2. Ne pas passer à A1.2 si les
   tests voix bougent.

### A1.2 — Promotion du vérificateur prototype en production

1. Déplacer `yourcut/catalogue/approval_verifier/verifier.py` →
   `yourcut/mcp/approval_verifier.py` (fichier unique, pas de package).
   Supprimer le bloc Ed25519 local (`verifier.py:48-137`), importer
   `ed25519_verify` + validateur depuis `yourcut.core.ed25519`.
2. Adapter au contrat G2 : `ApprovalVerifier.__call__(claims, proof,
   binding) -> bool` fail-closed ; conserver `verify(proof, expected)`
   pour les tests et le futur lot B ; retirer ou adapter
   `as_write_path_callback`.
3. Corriger le refresh JWKS borné : le prototype refait un fetch à
   **chaque** `kid` inconnu (`verifier.py:248-252`, un par appel) —
   ajouter un intervalle minimal entre refresh forcés (proposé 60 s,
   horloge injectée) en plus du cache TTL 300 s. Test compté.
4. Fabrique production `make_production_verifier()` : issuer épinglé
   `https://quantum-mcp-nlox.vercel.app` (constante du prototype),
   `jwks_source` = fetch HTTPS paresseux (premier verify, pas au
   démarrage : lecture/preview hors-ligne préservés) de
   `<issuer>/.well-known/jwks.json`, stdlib `urllib`, timeout court,
   taille plafonnée, aucun override par variable d'environnement.
   Échec réseau/JWKS → `False` (fail-closed), jamais d'exception
   propagée, jamais de jeton/`sid` journalisé (empreinte SHA-256 seule,
   déjà le cas prototype). **URL non vérifiée** : l'endpoint réel
   n'existe pas encore (lot C) ; en A1, le chemin production refuse donc
   toute preuve réelle — comportement honnête, annoncé comme tel.
5. `jti_consumer=None` explicite (G4), `strong_amr` par défaut du
   prototype conservé (décision §9.4 toujours ouverte).
6. Supprimer `yourcut/catalogue/approval_verifier/` après déplacement des
   tests/fixture (§4.5) ; mettre à jour le statut dans
   `docs/catalogue/approval-verifier-prototype.md` (promu, date, renvoi
   ici) — pas de shim de réexport catalogue (double surface).

### A1.3 — Injection `main → McpServer → AgentLoop → WritePath`

Défaut `None` partout = fail-closed actuel préservé :

1. `server.py::main()` : construire `make_production_verifier()` (ne
   fetch rien au démarrage) et passer `approval_verifier=` à `McpServer`.
   Échec de construction → démarrer quand même, apply fail-closed,
   l'annoncer sur stderr, pas de crash ni fallback.
2. `McpServer.__init__(..., approval_verifier=None)` : stocker, transmettre
   dans la propriété `agent_loop` (`server.py:691-695`) ;
   `McpServer.approve_plan(plan_id, *, proof)`.
3. `AgentLoop.__init__(..., approval_verifier=None)` : stocker ;
   `_write_path()` construit
   `WritePath(journal, approval_verifier=self._approval_verifier)`
   (`agent_loop.py:731`). Jamais `approval_key` sur ce chemin (grep §6).
4. `write_path.py` : contrat callback G2 (`binding` + `actor_id`
   interne), docstring du module mise à jour. Rien d'autre : claims,
   nonce, journal, idempotence inchangés.
5. Ingestion signée (`agent_loop.py::_ingest_plan_approval`, `:876-922`) :
   lire `proof` dans le fichier d'approbation (absent/illisible →
   `approval_unverified`, rien consommé) ; contrôles registre existants
   conservés (hash/projet/niveau/cible/acteur/diff tronqué) ; suppression
   du contrôle `approver == local_approver_id()` (`:912-918`) remplacé
   par pré-filtre claims (`actor_id == self.actor_id`, `sub` ≠ acteur) ;
   `wp.approve(..., approver_id=claims["approver_id"],
   tool=<selon G1>, proof=proof)`. `_apply_plan_locked` : `tool` selon G1.
   Texte `next_step_fr` de l'aperçu (`:820-831`) mis à jour
   (`--proof-file`, connexion Quantum requise).
6. `AgentLoop.approve_plan(plan_id, *, proof)` délègue à l'inbox.

### A1.4 — Inbox et CLI `--proof-file`

1. `ApprovalInbox.approve(ident, *, proof=None)` :
   - demande `kind == "plan"` : `proof` obligatoire, format
     `b64url.b64url` et taille bornés, claims décodés pour affichage
     (`approver_id`, `sub`, expiration) étiquetés **non vérifiés** dans le
     fichier `approvals/<id>.json` à côté du `proof` opaque ; contrôles
     existants conservés (niveau, diff tronqué, expiration demande) ;
     auto-approbation pré-filtrée sur claims, tranchée à l'ingestion.
   - idempotence : même `proof` redéposé → retour existant ; `proof`
     différent (assertion fraîche après expiration) → remplacement
     atomique. Rejet existant effacé comme aujourd'hui.
   - demande `kind == "action"` : **transitoire A1**, chemin déclaratif
     actuel conservé tel quel (undo/redo/snapshot/création restent non
     signés jusqu'à A2 — à annoncer, jamais présenter A1 comme les
     couvrant). `local_approver_id()` est donc conservé en A1 (reject +
     actions), retiré du seul chemin plan.
2. `approve.py` : `approve <id> --proof-file <fichier>` lit l'assertion
   hors-bande et la dépose ; sans `--proof-file` sur un plan : refus
   honnête (connexion Quantum requise, lot C), aucun mint, aucune clé
   dans la CLI. `reject` inchangé (déclaratif, lot B pour le signé).
   Afficher l'expiration de l'assertion déposée (claims non vérifiés,
   étiquetés comme tels).
3. Aucun outil MCP n'expose `approve` ni le dépôt de preuve (inchangé).

### A1.5 — Double de test et adaptation des suites

1. Créer `yourcut/mcp/tests/approval_double.py` (unique emplacement) :
   - émetteur TEST ONLY repris de `fixtures_test_only.py` (seed fixe
     publique étiquetée, `kid=test-only-approval`,
     `iss=https://test.invalid/quantum`, clé attaquante), signant via
     `yourcut.core.ed25519.ed25519_sign` (plus d'imports privés) ;
   - `mint_proof_for_pending(record, ...)` : claims sur-ensemble plan §3
     construits depuis la demande figée lue dans `pending/<id>.json`
     (`tool` selon G1, `actor_id` de la demande, `exp` ≤ expiration
     demande et TTL ≤ 600 s, `jti == nonce` unique) ;
   - `make_test_verifier()` : vérificateur **production** A1.2 avec issuer
     de test + JWKS statique injecté — le code qui vérifie est le code
     livré, seul l'émetteur est un double ;
   - `mint_approval_proof` HMAC déplacé depuis `write_path.py:327-355`
     (compatibilité `test_write_path`), retiré de `write_path.py` et de
     son `__all__` (`:105`). `approval_key` du constructeur WritePath est
     conservé (retrait = chantier séparé), jamais passé hors tests (grep).
2. Déplacer `catalogue/approval_verifier/tests/test_verifier.py` →
   `yourcut/mcp/tests/test_approval_verifier.py`, imports adaptés
   (double + module production), cas refresh throttlé et contrat G2
   ajoutés ; supprimer `fixtures_test_only.py` et le package catalogue.
3. `test_agent_loop.py` : `make_server` injecte `make_test_verifier()` ;
   helper `cli_approve` : si la demande est un plan, minte via le double
   depuis `pending/<id>.json`, écrit un fichier temporaire, invoque la
   vraie CLI en sous-processus avec `--proof-file` ; si action, CLI
   actuelle (transitoire A2). Aucune variable d'environnement de mint.
4. `test_agent_loop_security.py` : `AgentLoop`/`McpServer` construits
   avec le vérificateur de test ; `test_approver_identity_never_a_parameter`
   adapté (`approver_id` toujours interdit en paramètre, `proof`
   autorisé) ; `test_forged_approver_not_local_session_refused` devient
   signature/`sub` forgés ; le cas ligne 368 (`ApprovalInbox.approve`
   direct) passe par le double + `--proof-file` équivalent.
5. `test_write_path.py` : import `mint_approval_proof` depuis le double,
   callback adapté G2. Aucun autre affaiblissement d'assertion.

## 5. Fichiers exacts

Créés :

- `yourcut/core/ed25519.py`
- `yourcut/core/tests/test_ed25519.py`
- `yourcut/mcp/approval_verifier.py`
- `yourcut/mcp/tests/approval_double.py`
- `yourcut/mcp/tests/test_approval_verifier.py` (déplacé/adapté)

Modifiés :

- `yourcut/engines/voice/consent.py` (extraction + alias, A1.1)
- `yourcut/mcp/write_path.py` (contrat G2, retrait mint, docstring)
- `yourcut/mcp/agent_loop.py` (injection, ingestion, inbox, textes)
- `yourcut/mcp/server.py` (injection, `approve_plan`, `main`)
- `yourcut/mcp/approve.py` (`--proof-file`)
- `yourcut/mcp/tests/test_agent_loop.py`
- `yourcut/mcp/tests/test_agent_loop_security.py`
- `yourcut/mcp/tests/test_write_path.py` (import + callback G2)
- `docs/catalogue/approval-verifier-prototype.md` (statut : promu)

Supprimés (après déplacement prouvé) :

- `yourcut/catalogue/approval_verifier/verifier.py`
- `yourcut/catalogue/approval_verifier/__init__.py`
- `yourcut/catalogue/approval_verifier/tests/fixtures_test_only.py`
- `yourcut/catalogue/approval_verifier/tests/test_verifier.py`
- `yourcut/catalogue/approval_verifier/tests/__init__.py`

Non touchés (explicitement) : `yourcut/export/publish.py` et ses tests
(lot B), `yourcut/catalogue/p0_voix/`, `yourcut/catalogue/p0_approbation/`,
`engines/voice/__init__.py` et tests voix (alias compatibles), schémas MCP
(sauf si G1=T2, alors `server.py` specs + à re-planifier), packaging/CI
(gardes grep du §6 à brancher en CI par le coordinateur, hors A1 si la
zone CI est réservée par un autre agent).

Un seul agent écrivain par fichier ; réserver ces zones avant de commencer
(arbre parallèle, §1).

## 6. Tests et preuves de clôture A1

Après chaque étape, puis en bloc. `PYTHONDONTWRITEBYTECODE=1` partout.

```bash
# 1. Extraction (A1.1) : nouveau module + non-régression voix
python3 -m unittest yourcut.core.tests.test_ed25519 -v
python3 -m unittest yourcut.engines.voice.tests.test_consent_signature \
                    yourcut.engines.voice.tests.test_voice_engine -v   # 18 + 28

# 2. Vérificateur promu (A1.2) : 10 cas prototype adaptés + ajouts
python3 -m unittest yourcut.mcp.tests.test_approval_verifier -v

# 3. Câblage (A1.3–A1.5) : les 8 échecs baseline doivent passer,
#    sans affaiblir les assertions existantes
python3 -m unittest yourcut.mcp.tests.test_agent_loop -v             # 12/12
python3 -m unittest yourcut.mcp.tests.test_agent_loop_security -v    # 19/19
python3 -m unittest yourcut.mcp.tests.test_write_path -v             # 26/26

# 4. Non-régression adjacente
python3 -m unittest yourcut.catalogue.p0_approbation.test_approval   # 16/16
python3 -m unittest discover -s yourcut/mcp/tests -t .               # suite MCP complète
```

Tests négatifs nouveaux exigés (en plus des existants adaptés) :

- preuve absente, illisible, signature forgée (clé hors JWKS), claim
  altéré après signature → `approval_unverified`, rien écrit, plan non
  consommé, bundle inchangé ;
- `kid` inconnu (refresh throttlé compté : N appels = 1 fetch par fenêtre),
  `iss`/`aud` étrangers, **jeton du double présenté au vérificateur
  production épinglé** → refus ;
- cross-plan (preuve A déposée sur B), cross-scope (`export.publish` sur
  write), niveau/projet/acteur différents de la demande ;
- `sub == actor_id` signé (auto-approbation) refusé ;
- `exp` dépassé à l'approbation **et** entre approbation et apply ;
  TTL > 600 s refusé ; `enhanced` sans step-up récent refusé ;
- rejeu : même preuve redéposée après apply / sur nouveau plan refusée ;
  double dépôt même preuve idempotent avant apply ;
- vérificateur absent (`None`) : apply refusé fail-closed, preview et
  lecture intacts (le comportement actuel devient un test explicite) ;
- JWKS injoignable/illisible (source qui lève) → refus, pas de crash,
  serveur démarre et sert la lecture ;
- CLI : `approve` plan sans `--proof-file` refusé honnêtement ;
  `--proof-file` illisible refusé, rien déposé.

Gardes d'exclusion (grep, sortie à joindre à la preuve) :

```bash
grep -rn "approval_double\|mint_approval_proof\|test-only-approval\|test\.invalid" \
  yourcut/ --include='*.py' | grep -v '/tests/'        # attendu : 0
grep -rn "approval_key" yourcut/ --include='*.py' | grep -v '/tests/'
# attendu : uniquement write_path.py (constructeur) + export/publish.py (lot B)
grep -n "ed25519_sign\|_B\|_scalarmult" yourcut/mcp/approval_verifier.py
# attendu : 0 (vérification seule)
# + grep du staging de chaque artefact avant release (plan §6.2) :
#   test-only-approval / test.invalid / seed fixture = 0 occurrence
```

Clôture A1 = étapes A1.1–A1.5 prouvées ci-dessus. **Ne pas** en déduire :
émission Quantum réelle (lot C inexistant, JWKS réel non vérifié),
actions sans plan signées (A2), re-preuve des ids 135–139/585 (exige
A1+A2, plan agent-loop §8). Annoncer : « recâblage prouvé par double
étiqueté, production fail-closed tant que le lot C n'existe pas ».

## 7. Rollback

Principe : revenir à un état **sûr** (fail-closed), jamais rouvrir
l'approbation déclarative par session locale sur les plans.

- **Par étape** : restaurer depuis le snapshot A1.0 les seuls fichiers de
  l'étape (créés : supprimer ; supprimés catalogue : restaurer), relancer
  les commandes §6 de l'étape précédente. Jamais `git checkout/stash`
  (arbre partagé, fichiers non suivis d'autres agents, §1).
- **Coupe-circuit minimal** (incident après A1.3) : retirer l'injection
  dans `server.py::main()` (vérificateur `None`) — lecture/preview
  continuent, tout apply refuse `approval_unverified`. Une ligne, aucun
  revert de l'extraction Ed25519 (neutre, prouvée par les tests voix).
- **Données** : aucune migration. Les `approvals/<id>.json` au nouveau
  format portent `approver_id = user:<sub>` : l'ancien code les refuse
  (≠ session locale), le nouveau sans vérificateur les refuse aussi —
  fail-closed dans les deux sens. Journal `plan_approved` inchangé
  (nonce, jamais la preuve). Plans en attente : expirent naturellement.
- **Interdit en rollback** : repasser `approval_key` HMAC ou un mint à
  `AgentLoop`/inbox/CLI, restaurer `local_approver_id()` sur le chemin
  plan, variable d'environnement d'issuer ou de seed de test.

## 8. Risques et non-vérifié

- Endpoint d'émission et JWKS Quantum réels inexistants (lot C) : le
  fetch production A1.2 est écrit contre l'URL supposée
  `<issuer>/.well-known/jwks.json`, **non vérifiée** ; seul le double
  prouve le chemin complet en A1.
- Performance Ed25519 Python pur : 2 vérifications par apply (approbation
  + revérification), hors chemin chaud ; mesurer au lot (baseline suite
  prototype : 10 tests en ~2,4 s signature fixture incluse). Pas de
  cache de vérification en A1 (invaliderait l'expiration entre les deux).
- Horloge locale fausse → refus d'expiration/skew : assumé fail-closed,
  message d'erreur à rendre explicite dans l'ingestion.
- `actor_id` serveur remplacé à `initialize` (`server.py:791`) : la
  liaison utilise l'`actor_id` de la demande figée, pas celui de la
  session courante — vérifier en A1.3 qu'un redémarrage/reconnexion ne
  rend pas une preuve valide inutilisable sans message clair.
- GUI embarquée appelant `approve_plan(proof=...)` : aucun appelant GUI
  dans le dépôt à ce jour, contrat seulement.
- Contenu Python des artefacts DMG/MSI/flatpak non vérifié (seul le
  tarball Linux lu par le plan agent-loop) : garde grep §6 à appliquer
  au staging de chaque artefact avant release.
- Décisions §9 du plan agent-loop toujours ouvertes (amr, TTL publish,
  mode hors-ligne clé d'appareil) : A1 prend les défauts restrictifs du
  prototype, à confirmer par Nlox/coordinateur avant le lot C.
