# Plan de recâblage `agent_loop` — approbation signée Ed25519/JWKS

Date : 2026-12-21 (~16:00 CET). Source : `plan-correction-statuts.md` §6–§7
(cause racine prouvée) et `p0-approbation-auth.md` (contrat cible).
Méthode : root-cause-debugger (reproduction, hypothèses éliminées, premier
point de divergence) — reprise au §1, déjà établie, revérifiée ici.

**Ce document est un plan, pas une application.** Aucun code produit touché,
aucun commit. L'exécution appartient au coordinateur (ou à l'agent qu'il
désigne), lot par lot (§7), chaque lot prouvé avant le suivant.

## 1. Cause racine (revérifiée le 2026-12-21, arbre en mouvement)

Reproduction relancée en lecture seule (`PYTHONDONTWRITEBYTECODE=1`) :

```
python3 -m unittest yourcut.mcp.tests.test_agent_loop \
                    yourcut.mcp.tests.test_agent_loop_security
→ Ran 31 tests, FAILED (failures=4, errors=4)
  test_agent_loop          : 3/12 en échec
    test_full_loop_preview_cli_approve_apply_undo_redo
    test_clip_effect_audio_color_tools_via_plan
    test_restart_replay_and_undo_survive
  test_agent_loop_security : 5/19 en échec
    test_registry_binds_level_tool_target        (error)
    test_summary_labelled_and_not_journal_label  (error)
    test_two_loops_same_root_no_divergence       (error)
    test_undo_idempotent_retry_and_restart       (error)
    test_color_update_create_replay_same_key     (fail)
  tous : approval_unverified « aucun vérificateur d'approbation configuré »
```

Chaîne exacte (premier point de divergence, numéros = instantané du jour) :

1. `yourcut/mcp/write_path.py` durci : `approve()` exige une preuve signée
   (`proof`, HMAC sous `approval_key` ou callback
   `approval_verifier(claims, proof)` injecté, `write_path.py:859-868`,
   `964-968`), refus fail-closed sinon. `apply()` **revérifie** la preuve
   (`write_path.py:1201-1202`) : l'expiration doit couvrir l'apply, pas
   seulement l'approbation.
2. `yourcut/mcp/agent_loop.py` non recâblé : `WritePath(journal)` sans
   vérificateur (`agent_loop.py:731`), `wp.approve(...)` sans `proof`
   (`agent_loop.py:919-920`), `ApprovalInbox.approve` (`agent_loop.py:335-389`)
   et la CLI `yourcut/mcp/approve.py` ne mintent aucune preuve : approbation
   locale déclarative (`local_approver_id()` = nom de session OS, spoofable
   par `LOGNAME`, cf. `p0-approbation-auth.md` §1.2).
3. `McpServer` construit `AgentLoop(self.root, actor_id=...)` sans
   vérificateur (`server.py:691-695`) ; `main()` construit `McpServer`
   (`server.py:1230`) : aucun point d'injection production n'existe.
4. Preuve par contraste : `test_write_path` câblé (`approval_key` +
   `mint_approval_proof`) passe 26/26 (plan-correction §7.3). Le module
   durci fonctionne ; seul l'appelant ne l'est pas.

Verdict inchangé : pas de régression committée, régression réelle de
l'arbre de travail. État actuel sûr (fail-closed, rien écrit) mais chemin
plan → approbation → apply mort ; ids 135–139/585 non re-prouvables tant
que ce plan n'est pas exécuté (plan-correction §6).

## 2. Principes non négociables

- **Jamais de HMAC partagé en production, jamais de mint côté agent.**
  Passer une `approval_key` à `AgentLoop` ou minter dans l'inbox annulerait
  le durcissement : tout détenteur de la clé forge n'importe quel
  approbateur. Émission : serveur Quantum seul, après session authentifiée
  (page d'auth unique), signature **Ed25519**, clé privée côté serveur,
  `kid` + JWKS public pour rotation (`p0-approbation-auth.md` §2).
- **L'approbateur n'est jamais un paramètre.** L'identité journalisée vient
  du `sub` signé. Aucun outil MCP n'approuve ; l'agent ne transporte qu'un
  jeton opaque qu'il ne peut ni émettre ni modifier.
- **Fail-closed conservé partout** : sans vérificateur configuré, apply
  refuse `approval_unverified` (comportement actuel), lecture/preview
  restent disponibles. Aucun fallback déclaratif « temporaire ».
- **Le double de test émet, le code de production vérifie** (§6) : sinon
  les suites vertes ne prouvent rien.

## 3. Format de preuve et réconciliation des claims

Deux schémas coexistent et divergent ; les fusionner d'un coup casserait
`test_write_path` 26/26. Le plan procède en deux temps.

**Format transporté (inchangé, lot A)** : `proof = b64url(claims_json) + "." +
b64url(signature)`, tel que `write_path._verify_approval_proof` le parse
déjà (`body, sig = proof.split(".", 1)`, claims JSON décodés, callback
`approval_verifier(claims, proof) -> bool`).

**Entrée de signature Ed25519** : `b"yourcut.approval.v1\n" + body_ascii`
(préfixe de domaine anti-confusion, `p0-approbation-auth.md` §2.3). Le
callback reçoit `proof` entier, il reconstruit `body` sans ambiguïté. Le
double de test signe exactement la même entrée.

**Claims = sur-ensemble signé (lot A)**. L'émetteur signe les deux jeux ;
chacun est imposé par qui le connaît :

| Jeu | Claims | Imposé par |
|---|---|---|
| WritePath (existant) | `v=1`, `scope=yourcut.mcp.write_path.approve`, `plan_id`, `plan_hash`, `project_id`, `approver_id`, `approval_level`, `tool`, `expires_at` (epoch), `nonce` | `write_path._verify_approval_proof` (liaison plan/projet/niveau/outil, expiration ≤ plan, nonce 8–128) |
| P0 (à ajouter) | `iss`, `aud=yourcut`, `sub`, `sid`, `actor_id`, `decision=approve`, `auth_time`, `amr`, `iat`, `nbf`, `exp`, `jti`, `kid` | le vérificateur injecté (§4) + contrôles croisés d'ingestion (§5) |

Cohérences imposées par le vérificateur : `exp == expires_at`,
`jti == nonce`, `approver_id == "user:" + sub` (voir ci-dessous),
`decision == "approve"`, TTL `exp - iat ≤ 600 s` (write) et `exp` ≤
expiration du plan (déjà imposé par WritePath), skew horloge ≤ 30 s,
step-up si `approval_level == "enhanced"` : `auth_time` ≤ 300 s et `amr`
contenant un facteur fort (liste exacte = décision §9).

**`approver_id` vs `sub`** : `write_path.approve` exige `approver_id`
préfixé `user:` (`write_path.py:934-941`). Lot A : mapping
`approver_id = "user:" + sub`, validation inchangée, `sub` journalisé.
Mode local hors-ligne ultérieur (§7 lot C) : `sub = "device:<empreinte>"`
donne `user:device:<empreinte>`, étiqueté comme tel, jamais présenté comme
identité Quantum. Assouplir la validation WritePath est une alternative,
à décider (§9) — pas nécessaire au lot A.

**Lot B (ultérieur, séparé)** : migrer `write_path` vers
`yourcut/catalogue/p0_approbation/approval.py::verify_approval` (contrat
pur déjà testé 16/16), retirer les claims dupliqués
(`approver_id`/`expires_at`/`nonce` → `sub`/`exp`/`jti`), magasin `jti`
durable partagé, rejet/révocation signés. Ne pas mélanger au lot A.

## 4. Vérificateur Ed25519/JWKS (nouveau module production)

Proposition : `yourcut/mcp/approval_verifier.py` (nom à valider par le
coordinateur), fabrique du callback attendu par WritePath :

```python
def make_approval_verifier(*, issuer=ISSUER_EPINGLE, audience="yourcut",
                           jwks_source=..., clock=...) -> Callable[[dict, str], bool]
```

- **Issuer épinglé par défaut** : `https://quantum-mcp-nlox.vercel.app`
  (constante déjà posée dans `p0_approbation/approval.py:31`, domaine
  d'auth unique). JWKS : `<issuer>/.well-known/jwks.json` — **URL non
  vérifiée, endpoint d'émission et JWKS réel n'existent pas encore côté
  serveur Quantum** (`p0-approbation-auth.md` §4) : dépendance externe du
  lot C, pas un bloqueur des lots A/B. Aucun override d'issuer par variable
  d'environnement en production (un env libre = issuer attaquant) ;
  les paramètres `issuer`/`jwks_source` n'existent que pour l'injection
  du double de test et une future config signée.
- **JWKS** : clés `kty=OKP`, `crv=Ed25519`, `x` = clé publique 32 octets
  b64url, sélection par `kid` des claims. Cache avec TTL court ; `kid`
  inconnu → un seul refresh borné (anti-DoS), puis refus. Rotation =
  nouveau `kid` publié avant retrait de l'ancien ; clé révoquée retirée
  du JWKS = refus. Algorithme allowlisté : EdDSA uniquement (refuser
  `none`, HS256 avec clé publique, tout autre `kty`/`crv`).
- **Vérification Ed25519 pure stdlib** : réutiliser l'implémentation
  RFC 8032 déjà présente et testée contre les vecteurs RFC dans
  `yourcut/engines/voice/consent.py` (`_ed25519_verify`, l. 292). Aucune
  dépendance `cryptography`/PyNaCl dans le repo ni dans l'environnement
  (vérifié le 2026-12-21). Extraire vers un module partagé
  (`yourcut/core/ed25519.py` proposé) plutôt qu'importer un privé
  cross-engine ; `consent.py` réimporte depuis là, ses tests inchangés.
  La vérification ne touche que des données publiques : la limite
  side-channel du Python pur concerne la signature, qui reste côté
  serveur/appareil, jamais ici.
- **Retour strict** : `True` seulement si signature + tous les claims P0 +
  cohérences du §3 passent ; toute exception interne → `False`
  (WritePath convertit déjà en `approval_unverified`, fail-closed).
  Jamais de secret ni de jeton dans les messages/journal : journaliser
  `sub`, `kid`, `jti`, `auth_time`, empreinte SHA-256 de `sid`.

## 5. Injection et recâblage (lot A)

Points d'injection, de l'extérieur vers l'intérieur, défaut `None`
partout = comportement fail-closed actuel préservé :

1. `server.py::main()` construit le vérificateur production
   (`make_approval_verifier()`, issuer épinglé) et le passe à
   `McpServer(..., approval_verifier=...)`. Si la construction échoue
   (JWKS injoignable au démarrage), démarrer quand même en lecture/preview
   avec apply fail-closed et l'annoncer — pas de crash, pas de fallback.
2. `McpServer.__init__(..., approval_verifier=None)` le transmet à
   `AgentLoop(self.root, actor_id=..., approval_verifier=...)`
   (`server.py:691-695`).
3. `AgentLoop.__init__(..., approval_verifier=None)` le stocke ;
   `_write_path()` construit
   `WritePath(journal, approval_verifier=self._approval_verifier)`
   (`agent_loop.py:731`). Jamais `approval_key` sur ce chemin.
4. **Inbox** : `ApprovalInbox.approve(ident, *, proof)` dépose dans
   `approvals/<id>.json` le `proof` opaque plus les champs d'affichage
   dérivés des claims décodés (`approver_id`, `sub`, expiration) —
   étiquetés non vérifiés à ce stade ; la vérification complète a lieu à
   l'ingestion. `local_approver_id()` sort du chemin d'approbation
   (suppression proposée ; le test
   `test_approver_identity_never_a_parameter` est adapté : `approver_id`
   toujours interdit en paramètre, `proof` autorisé).
5. **CLI humaine** (`approve.py`) : nouvelle option
   `approve <id> --proof-file <fichier>` — l'assertion signée obtenue hors
   bande (page d'auth Quantum/GUI, lot C) est lue et déposée ; la CLI ne
   minte rien, ne connaît aucune clé. Sans `--proof-file` : refus honnête
   expliquant la connexion Quantum requise, pas d'approbation déclarative.
   `McpServer.approve_plan(plan_id, *, proof)` / `AgentLoop.approve_plan`
   suivent le même contrat pour la GUI embarquée. Aucun outil MCP
   n'expose ni `approve` ni le dépôt de preuve.
6. **Ingestion** (`agent_loop.py::_ingest_plan_approval`, l. 877-922) :
   lire `proof` du fichier d'approbation (absent → `approval_unverified`,
   rien consommé), contrôles croisés sur claims décodés — `actor_id ==
   self.actor_id`, `sub` distinct de l'acteur (auto-approbation),
   `plan_id`/`plan_hash`/`project_id`/`approval_level`/`tool` égaux à la
   demande figée — puis
   `wp.approve(plan_id, plan_hash, approver_id=claims["approver_id"],
   approval_level=..., tool=..., proof=proof)`. Le contrôle actuel
   `approver != local_approver_id()` (l. 914-918) disparaît : l'identité
   vient de la signature, pas de la session OS. Les contrôles registre
   existants (niveau/outil/cible/diff tronqué) sont conservés tels quels.
7. **Expiration** : `apply()` revérifie `now < exp ≤ expiration plan`
   (§1.1). TTL assertion ≤ 600 s : l'agent applique dans la fenêtre, sinon
   nouvelle assertion sur le même plan encore en attente (nouveau `jti`),
   jamais prolongation silencieuse. La CLI affiche l'expiration de
   l'assertion déposée.
8. **Rejeu** : nonce consommé par WritePath à l'approbation
   (`_used_approval_nonces`), plan à usage unique, `plan_id` aléatoire
   (`secrets.token_urlsafe(24)`, `core/plan.py:467`), inbox consommée
   après apply, verrou inter-processus par racine. Redémarrage : registre
   et plans en attente perdus → preuve non rejouable (`plan_not_found`).
   Résiduel assumé lot A : magasin de nonces mémoire par processus ;
   magasin `jti` durable partagé = lot B (`p0-approbation-auth.md` §2.4).

**Actions sans plan (lot A2, même chantier, après A1)** : undo/redo/
snapshot/création passent aujourd'hui par l'inbox déclarative seule
(`execute_approved_action`) — qui écrit un fichier dans `approvals/`
exécute. Même mécanisme : `proof` déposé, vérifié dans
`_execute_action_locked` par le même vérificateur, claims liés à
`approval_request_id` (= `plan_id`), `action_hash` (= `plan_hash`),
`tool`, `approval_level`, `actor_id`, `sub ≠ acteur`. Sans A2, ces
actions restent non signées et doivent être annoncées comme telles ;
les critères du §8 incluent leurs tests, donc A2 est requis avant
re-preuve des ids concernés.

**Rejet** : reste local déclaratif au lot A (forgeable = déni de service
ciblé, aucune écriture) ; rejet/révocation signés au lot B.

## 6. Double de test étiqueté, exclu de l'artefact

- **Emplacement unique** : `yourcut/mcp/tests/approval_double.py`.
  Émetteur de test seulement : paire Ed25519 éphémère (seed fixe étiquetée
  `TEST ONLY` ou générée par suite), `kid = "test-only-approval"`,
  `iss = "https://test.invalid/quantum"` (domaine réservé, jamais un vrai
  issuer), mint des claims sur-ensemble du §3 signés sur l'entrée de
  domaine du §3, et fabrique `make_test_verifier()` qui appelle le
  **vérificateur production** (§4) avec `issuer` de test et JWKS statique
  injecté `{kid: clé publique}`. Le code qui vérifie est donc le code
  livré ; seul l'émetteur est un double.
- **Câblage des suites** : `test_agent_loop` / `test_agent_loop_security`
  construisent `McpServer`/`AgentLoop` avec `make_test_verifier()`. Le
  helper `cli_approve` lit la demande figée dans `pending/<id>.json`,
  minte l'assertion via le double, l'écrit dans un fichier temporaire et
  invoque la vraie CLI en sous-processus avec `--proof-file` — le canal
  humain reste exercé de bout en bout, sans mint dans la CLI. **Aucune
  variable d'environnement de test permettant de minter** (un
  `YOURCUT_TEST_APPROVAL_SEED` en production serait un contournement) :
  le double n'existe que comme import de test.
- **`mint_approval_proof` HMAC** : sortir du code production accessible à
  l'agent (`p0-approbation-auth.md` §4.2). Proposition lot A : déplacer
  vers `tests/approval_double.py` (compatibilité `test_write_path`, qui
  l'importe l. 22) et retirer de `write_path.py` + `__all__`. Alternative
  moindre : le marquer déprécié-test — rejetée ici, un mint importable en
  production invite le contournement dès qu'une clé traîne.
- **Exclusion d'artefact, prouvée pas déclarée** :
  1. le double vit sous `yourcut/mcp/tests/`, jamais importé par du code
     production — garde par test/grep CI : aucun import de
     `approval_double` ni de `mint_approval_proof` hors `tests/`.
  2. le tarball Linux actuel ne contient que `bin/` + `share/` (binaires
     Craft, doc, icônes — `scripts/stage-linux-tarball.sh`), pas le Python
     `yourcut/` ; à re-vérifier pour chaque artefact (DMG/MSI/flatpak)
     avant release : grep du staging sur `test-only-approval`,
     `test.invalid`, seed de test — zéro occurrence exigée.
  3. le vérificateur production refuse par construction tout `iss`
     différent de l'issuer épinglé : même déposé dans une inbox réelle,
     un jeton du double est refusé (`iss` étranger), ce qui est testé (§8).

## 7. Lots séquentiels et fichiers touchés

| Lot | Contenu | Fichiers (estimation, zones à réserver) |
|---|---|---|
| **A1** | Extraction Ed25519 partagée ; `approval_verifier.py` (JWKS, claims P0, step-up) ; injection `main → McpServer → AgentLoop → WritePath` ; inbox/CLI/GUI `--proof-file` ; ingestion signée ; double de test ; adaptation des 2 suites ; déplacement `mint_approval_proof` | `yourcut/core/ed25519.py` (nouveau), `yourcut/engines/voice/consent.py` (réimport), `yourcut/mcp/approval_verifier.py` (nouveau), `agent_loop.py`, `approve.py`, `server.py`, `write_path.py` (retrait mint), `tests/approval_double.py` (nouveau), `tests/test_agent_loop.py`, `tests/test_agent_loop_security.py`, `tests/test_write_path.py` (import) |
| **A2** | Actions sans plan signées (§5) + tests négatifs actions | `agent_loop.py`, suites ci-dessus |
| **B** | Migration claims vers `p0_approbation.verify_approval` ; `jti` durable partagé ; rejet/révocation signés ; journal sans jeton (déjà le cas write_path, vérifier export) | `write_path.py`, `agent_loop.py`, `export/publish.py` (scope jumeau, hors périmètre agent_loop mais même contrat) |
| **C** | Émission serveur Quantum (endpoint, session, step-up WebAuthn), JWKS réel publié, UX CLI/GUI d'obtention d'assertion (device flow), mode local hors-ligne clé d'appareil étiqueté | hors repo YourCut (serveur Quantum) + `approve.py`/GUI ; **non vérifié, n'existe pas encore** |

Chaque lot : un seul agent écrivain par fichier, suites du §8 au vert
avant le lot suivant, aucun lot ne réintroduit de fallback déclaratif.

## 8. Critères de clôture (preuves, pas intentions)

Clôture du recâblage = A1 + A2 terminés **et** :

```bash
python3 -m unittest yourcut.mcp.tests.test_agent_loop -v            # 12/12
python3 -m unittest yourcut.mcp.tests.test_agent_loop_security -v   # 19/19
python3 -m unittest yourcut.mcp.tests.test_write_path -v            # 26/26, non-régression
python3 -m unittest yourcut.catalogue.p0_approbation.test_approval  # 16/16, non-régression
# + suite mcp complète et tests voice/consent (extraction Ed25519)
```

Tests négatifs **nouveaux** exigés en plus des 12+19 existants (adaptés,
pas affaiblis : `test_forged_approver_not_local_session_refused` devient
signature/`sub` forgés) :

- preuve absente, illisible, signature forgée, claim altéré après
  signature → `approval_unverified`, rien écrit, plan non consommé ;
- `kid` inconnu (après refresh borné), `iss`/`aud` étrangers — dont un
  jeton du double présenté au vérificateur production épinglé ;
- cross-plan (preuve du plan A déposée sur B), cross-scope
  (`export.publish` sur write), niveau/outil différents de la demande ;
- `sub == actor_id` (auto-approbation signée) refusée ;
- `exp` dépassé à l'approbation **et** entre approbation et apply ;
  TTL > 600 s refusé ; `enhanced` sans step-up récent refusé ;
- rejeu : même preuve redéposée après apply / sur nouveau plan refusée ;
- vérificateur absent (`None`) : apply refusé fail-closed, preview et
  lecture intacts — le comportement actuel devient un test explicite ;
- actions A2 : undo/snapshot/création sans preuve ou preuve forgée
  refusés, rien exécuté ;
- exclusion double : grep import hors `tests/` = 0, grep staging
  artefact (`test-only-approval`, `test.invalid`) = 0.

Ensuite seulement : re-preuve des ids 135–139 et 585 et levée du risque
conditionnel (plan-correction §6). Tant que le lot C n'existe pas,
annoncer honnêtement : recâblage prouvé par double étiqueté, émission
Quantum réelle **non prouvée** — les ids ne deviennent pas
« prouvés en production » sur la seule foi des suites.

## 9. Décisions à trancher (coordinateur / Nlox)

1. URL JWKS et endpoint d'émission exacts côté serveur Quantum ; qui les
   construit (lot C) et sous quel scope OAuth.
2. Mapping `approver_id = "user:" + sub` (lot A, recommandé) vs
   assouplissement de la validation WritePath.
3. UX d'obtention d'assertion : `--proof-file` (lot A, minimal) puis
   device flow intégré CLI/GUI (lot C) ; mode local hors-ligne clé
   d'appareil oui/non, et pour quels niveaux (`plan` seulement proposé,
   jamais `enhanced`/publish).
4. Liste `amr` acceptée pour le step-up `enhanced`, TTL exacts
   (600 s write / 300 s publish proposés par le P0).
5. Nom/emplacement du module vérificateur et du module Ed25519 partagé ;
   réservation des zones fichiers du §7 dans l'arbre parallèle.

## 10. Non vérifié par ce plan

Endpoint d'émission Quantum, JWKS réel, step-up WebAuthn, GUI appelant
`approve_plan` en conditions réelles, comportement sur appareil réel,
contenu Python éventuel des artefacts DMG/MSI/flatpak (seul le staging
tarball Linux a été lu), performance de la vérification Ed25519 Python
pur sous charge (une vérification par approbation/apply, hors chemin
chaud — à mesurer au lot A1).
