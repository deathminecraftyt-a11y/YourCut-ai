# P0 — Approbations : lier l'identité à la session Quantum authentifiée

Audit Notion, zone exclusive de cette proposition : ce document +
`yourcut/catalogue/p0_approbation/` (logique pure + tests). Aucune
modification de `yourcut/mcp` ni `yourcut/export` (équipes actives) :
ce qui suit est le contrat à brancher par elles.

## 1. Constat vérifié dans le code (2026-12-21, arbre de travail)

Les équipes actives ont déjà ajouté une preuve HMAC
(`mint_approval_proof` dans `mcp/write_path.py` et
`export/publish.py`, scopes `yourcut.mcp.write_path.approve` /
`yourcut.export.publish.approve`, nonce, expiration, liaison
plan/hash). C'est un progrès réel, mais le P0 n'est pas fermé :

1. **Aucun câblage production.** `mint_approval_proof`,
   `approval_key` et `approval_verifier` ne sont référencés que dans
   les tests. `agent_loop.py` instancie `WritePath(journal)` sans clé
   et appelle `wp.approve(..., approver_id=approver)` sans preuve :
   le chemin réel échoue donc en `approval_unverified`
   (fail-closed, mais fonctionnellement mort), ou pire, invitera un
   contournement « temporaire ».
2. **L'identité reste déclarative.** Le claim `approver_id`/`approver`
   est une chaîne libre choisie par l'émetteur du jeton ; rien ne la
   relie à une session authentifiée (pas d'`iss`/`aud`/`sub`/`sid`/
   `auth_time`). Côté local, `local_approver_id()` = nom de session
   OS via `getpass.getuser()`, qui lit d'abord les variables
   d'environnement `LOGNAME`/`USER` — vérifié : `LOGNAME=spoof`
   donne `user:spoof`. C'est un identifiant déclaratif déguisé.
3. **HMAC = secret partagé.** Tout détenteur de la clé de
   vérification peut forger n'importe quel approbateur. La fonction
   `mint_*` vit dans le même code que l'agent ; si la clé fuit vers
   le processus agent, l'approbation ne prouve plus rien.
4. **Boîte d'approbation locale non signée.** `ApprovalInbox` écrit
   des JSON d'approbation non signés sur disque ; qui peut écrire
   dans le dossier peut approuver (même machine, autre processus).
5. **`revoke_approval` déclaratif** : n'importe quel appelant peut
   révoquer au nom de n'importe qui (déni de service ciblé, audit
   faussé). Même remarque pour le rejet local.
6. **Export** : `approver` est une chaîne libre quelconque (pas de
   séparation acteur/approbateur, pas de projet/plan_id), et la
   preuve est stockée en clair dans le journal — un jeton porteur
   rejouable jusqu'à expiration par qui lit le journal.

## 2. Conception cible

### 2.1 Principe

L'approbateur n'est **jamais un paramètre**. L'identité vient du
`sub` d'une assertion signée par le **serveur Quantum** après
authentification de l'humain sur la page d'auth unique (OAuth/OIDC +
PKCE, `whoami` serveur — cohérent avec `yourcut/connexion`). L'agent
ne transporte qu'un jeton opaque qu'il ne peut ni émettre ni modifier.

### 2.2 Flux

1. **Preview** (write_path ou publish) : YourCut fige le plan, son
   `plan_hash`, le projet, l'outil/niveau, l'`actor_id` de l'agent
   demandeur et l'expiration → un *challenge* côté serveur.
2. **Présentation humaine** : l'humain voit le diff/résumé exact
   (hash affiché), sur l'interface Quantum/YourCut connectée.
   Pour `publish` et le niveau `enhanced` : **step-up** —
   ré-authentification récente (`auth_time` ≤ 300 s, MFA/WebAuthn
   dans `amr`).
3. **Émission serveur** : le serveur Quantum, qui connaît la session
   authentifiée, signe l'assertion (§2.3) en **Ed25519** (clé privée
   côté serveur uniquement, `kid` pour rotation, JWKS public).
   Jamais de HMAC partagé en production.
4. **Vérification YourCut** : signature via JWKS épinglé au domaine
   d'auth unique, `iss`/`aud` exacts, liaison challenge exacte,
   expiration, `jti` à usage unique consommé atomiquement **avant**
   apply/publish. L'identité journalisée = `sub` signé.
5. **Re-vérification à l'exécution** : apply/publish revérifient
   expiration + liaison hash (pas seulement au moment d'approuver).

### 2.3 Claims de l'assertion (tous obligatoires, aucun champ libre)

| Claim | Rôle |
|---|---|
| `v=1`, `iss`, `aud=yourcut`, `kid` | émetteur/audience/clé épinglés |
| `sub` | identité Quantum stable de l'approbateur (pas un e-mail, pas un nom OS) |
| `sid` | session authentifiée (journalisée en empreinte SHA-256 seulement) |
| `scope` | exactement un des deux scopes ; cross-scope = refus |
| `plan_id`, `plan_hash`, `project_id`, `tool`, `approval_level` | liaison au plan exact présenté |
| `actor_id` | agent demandeur ; `sub == actor_id` = auto-approbation refusée |
| `decision=approve` | pas d'assertion ambiguë |
| `auth_time`, `amr` | fraîcheur et méthodes d'auth (step-up) |
| `iat`, `nbf`, `exp` | TTL ≤ 600 s (write) / 300 s (publish), et ≤ expiration du plan |
| `jti` | usage unique, ≥ 16 caractères, consommation atomique durable |

Signature sur JSON canonique préfixé `yourcut.approval.v1\n`
(anti-confusion de protocole). Algorithme allowlisté : EdDSA
uniquement (refuser `none`, HS256 avec clé publique, etc.).

### 2.4 Usage unique, expiration, révocation

- `jti` consommé dans un magasin **durable et partagé** (contrainte
  UNIQUE base/journal), pas un set mémoire par processus : un
  redémarrage ne rouvre pas le rejeu. Un `jti` n'est brûlé qu'après
  signature valide (sinon on brûle les jetons légitimes avec des
  copies corrompues).
- Expiration courte + bornée par le plan ; skew horloge ≤ 30 s.
- Révocation d'approbation : seulement par le même `sub` (assertion
  signée `decision=revoke`, même liaison) ou un admin Quantum ;
  jamais par paramètre. Session/appareil révoqué côté Quantum ⇒
  assertions de ce `sid` refusées (liste de révocation courte,
  vérifiée à l'exécution pour publish/enhanced).
- Journal d'audit : `sub`, scope, plan/hash, `jti`, `kid`,
  `auth_time`, `amr`, empreinte de session. **Jamais** la signature
  ni le jeton complet (corrige le point 6 du constat).

### 2.5 Mode local hors-ligne (à étiqueter honnêtement)

Sans serveur Quantum, pas d'identité Quantum : soit refus pour
publish/enhanced, soit un domaine de confiance **local distinct** —
clé d'appareil dans le coffre OS / WebAuthn plateforme, `sub` local
`device:<empreinte>`, journalisé comme tel. Ne jamais présenter un
nom de session OS (spoofable par `LOGNAME`) comme une identité
authentifiée, et signer les fichiers de la boîte d'approbation
locale avec la clé d'appareil.

## 3. Proposition livrée (logique pure, testée)

`yourcut/catalogue/p0_approbation/approval.py` implémente le contrat
de vérification sans réseau ni clé : `Challenge` figé à la preview,
`verify_approval(claims, signature, challenge, now, verify_fn,
nonces, declared_approver=None)`, `NonceStore` atomique,
`canonical_signing_input`. La signature est injectée
(`verify_fn(data, signature, kid)`) : en production, Ed25519/JWKS ;
dans les tests, un double HMAC **de test uniquement**.

Couvert par 16 tests verts : identité = `sub` signé, paramètre
déclaratif incapable de renommer, fail-closed sans vérificateur,
signature forgée/`kid` inconnu/claim altéré, cross-scope refusé,
liaison plan/hash/projet/outil/niveau/acteur, auto-approbation,
expiration/pas-encore-valide, TTL plafonné et borné par le plan,
rejeu à usage unique, copie corrompue ne brûlant pas le `jti`,
step-up publish et enhanced, `iss`/`aud` étrangers, champs
inconnus/manquants, `bool` ≠ `int`.

Commande : `python3 -m unittest yourcut.catalogue.p0_approbation.test_approval`

## 4. Branchement demandé aux équipes mcp/export (hors zone ici)

1. Remplacer `approver_id`/`approver` paramètres par l'assertion
   signée ; dériver l'identité du `sub` ; si un ancien paramètre
   subsiste et diffère, refuser.
2. Émission uniquement côté serveur Quantum après session
   authentifiée (+ step-up publish/enhanced) ; supprimer/retirer
   `mint_approval_proof` du code accessible à l'agent, ou le
   réserver à un double de test clairement étiqueté.
3. Vérification Ed25519 via JWKS épinglé (`kid`, rotation,
   révocation), magasin `jti` durable partagé.
4. `agent_loop` : brancher le vérificateur (aujourd'hui absent ⇒
   chemin mort), signer la boîte locale ou la remplacer par
   l'assertion, abandonner `getpass.getuser()` comme identité.
5. Révocation/rejet signés ; journal sans jeton ni signature.
6. Tests d'acceptation : reprendre les 16 cas ci-dessus contre les
   vrais `write_path.approve` / `export.publish.approve`, plus
   redémarrage entre approve et apply (rejeu), rotation de `kid`,
   session révoquée, et horloge décalée.

Non vérifié ici (hors zone / pas encore existant) : l'endpoint
d'émission côté serveur Quantum, le JWKS réel, le step-up WebAuthn
et le magasin `jti` durable — à prouver en intégration, pas à
déclarer.
