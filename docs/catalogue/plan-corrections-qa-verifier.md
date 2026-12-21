# Plan de corrections corrigé — QA `approval_verifier` (B1–B4 + P2)

Date : 2026-12-21. Sources lues : `qa-plan-corrections-verifier.md`
(B1–B4, P2, D0′/D5/D6/D4′), `plan-corrections-approval-verifier.md`,
`plan-lot-a1-verificateur.md` (G2/G4, A1.1–A1.5), `jti-store-prototype.md`
+ `qa-jti-store.md`, et le code actuel
`yourcut/catalogue/approval_verifier/verifier.py`,
`yourcut/catalogue/jti_store/store.py`, `yourcut/engines/voice/consent.py`,
phases approve/apply de `yourcut/mcp/write_path.py`.
Méthode : skill `root-cause-debugger` — chaque bloquant est traité à son
premier point de divergence (contrat, séquence, sémantique), pas par un
correctif local qui déplace la contradiction.
**Ce document est un plan : aucun code modifié, aucun commit.** Zone
exclusive de cette mission : ce fichier seul.

Baseline relancée en lecture seule le 2026-12-21 :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.catalogue.jti_store.test_store
# Ran 27 tests in 2.083s — OK (10 prototype + 17 magasin)
```

## 0. Décisions adoptées par défaut (le coordinateur peut les renverser avant code, l'exécutant ne devine pas)

| # | Décision | Défaut adopté |
|---|---|---|
| D0′ | Lot B tiré dans A1, ou P1 rejeu durable assumé ouvert en A1 | **Assumé ouvert en A1** : A1 clôt small-order pur, JWKS, cooldown, callback G2 et nonce mémoire ; il ne clôt **pas** le rejeu durable (redémarrage / processus partagé). Clôture réécrite §7. |
| D5 | Séquence approve/apply, preuves supplantées, échec post-consommation | Séquence nommée §3 ; supplantées **brûlées** (statut `burned`, lot B) ; échec post-consommation = nouvelle approbation sur nouvel aperçu, jamais retry de la même preuve. |
| D6 | Sémantique cooldown refresh | **(i)** premier chargement = fetch de référence, cooldown 60 s, test existant adapté (horloge +61 s), rafale = initial seul. §5. |
| D4′ | `[L]P` vs liste noire, budget perf | `[L]P` + validation de `A` cachée à `parse_jwks` ; budget en ratio §4. Liste noire = repli explicite seulement, vecteurs ZIP215 sourcés et prouvés. |
| D1′ | Contrats de consommation | `verify()` **pure** toujours ; consommation = opération séparée, typée, à l'apply (lot B). L'ancien `jti_consumer` booléen ne survit qu'en chemin II transitoire. §2. |
| D2/D3 | JWKS : entrée Ed25519 invalide / stale-if-error | Écarter l'entrée invalide, erreur si zéro retenue ou doublon retenu ; stale-if-error **non**. §6. |

Porte de câblage (P2 corrigé) : aucun câblage du callback avant clôture
**complète** du chemin choisi (§7) **et** portes A1 G1–G4 — pas après le
seul P1. Snapshot préalable des fichiers touchés dans tous les chemins
(patron A1.0 : copie hors dépôt + manifeste SHA-256, jamais
`git checkout/stash` sur l'arbre partagé ; le chemin II hérite
explicitement du même patron, emplacement et manifeste compris).

Trois chemins, un seul à la fois sur les mêmes fichiers :

- **I-A1** : corrections intégrées à A1.1/A1.2/A1.3, rejeu durable ouvert
  et annoncé comme tel.
- **I-B** (après I-A1, ou tiré dans A1 si le coordinateur renverse D0′) :
  magasin durable, séquence §3 complète, zones élargies §8.
- **II** (si A1 différé) : durcissement du prototype catalogue en place,
  y compris le garde-fou construction §2.3, qui devra être retiré/adapté
  à la promotion A1 — il ne doit jamais coexister avec G4.

## 1. B1 — Chemin I contre G4 / lot B / zones : séparer les clôtures

Cause racine : le plan initial déclarait « P1 rejeu fermé » dans un
périmètre (A1.1/A1.2) qui exclut par construction (G4 :
`jti_consumer=None` explicite en A1.2.5, nonce mémoire WritePath,
magasin durable au lot B) l'unique mécanisme qui le ferme durablement.

Correction prescrite :

1. **A1 ne déclare plus le P1 rejeu fermé.** Critères A1.1/A1.2 réécrits :
   small-order (§4), filtre/erreur JWKS (§6), cooldown (§5), `verify()`
   pure documentée comme n'impliquant aucune anti-rejeu, callback G2
   `(claims, proof, binding)`, anti-rejeu A1 = nonce mémoire WritePath
   seul, résiduel écrit dans le verdict de clôture A1 : « rejeu après
   redémarrage ou depuis un second processus ouvert jusqu'au lot B,
   borné par le TTL preuve (600 s write / 300 s publish) ».
2. **Le garde-fou anti-câblage accidentel se déplace du vérificateur
   vers le câblage** (résout la contradiction §2-A contre A1.2.5) :
   `ApprovalVerifier` se construit sans consumer parce que `verify()`
   est pure et ne promet rien ; en revanche la fabrique de câblage
   production exige un backend anti-rejeu déclaré —
   `replay_backend="memory_nonce"` (A1, résiduel assumé) ou
   `replay_backend="durable_store"` (lot B) ; absent ou inconnu →
   refus de construction du câblage, apply fail-closed. Un
   `jti_consumer=None` explicite en A1.2.5 est donc conforme, pas une
   faille ; la garde grep §7 est réécrite en conséquence.
3. **`as_write_path_callback` est retiré en chemin I** (A1.2.2), pas
   corrigé : en G2, WritePath compare lui-même les claims présentés
   avant tout ajout de nonce/consommation. Le test de burn §3.2 du plan
   initial est réécrit au niveau WritePath
   (`test_altered_presented_claims_do_not_burn_nonce` : claims altérés →
   refus, nonce absent de `_used_approval_nonces`, présentation
   légitime ensuite acceptée, rejeu ensuite refusé), avec la
   comparaison typée §6.3. En chemin II, le callback catalogue est
   corrigé dans l'ordre vérifier → comparer → consommer.
4. Zones : I-A1 = zones A1 §5 du plan lot A1, inchangées. I-B = zones
   élargies §8 (le magasin exige `write_path.py`, `agent_loop.py`,
   `server.py`, `export/publish.py` pour l'injection et le contrat
   typé) — à réserver et re-planifier avant code si D0′ est renversé.

## 2. B3 — Deux contrats de consommation, jamais fusionnés

Cause racine : le plan initial appliquait la règle d'entrée du magasin
(`signature_verified is True`) à sa valeur de retour (`Receipt`), et
décrivait une clé de magasin qui n'existe pas.

### 2.1 Contrat durable (lot B, seul contrat production cible)

```python
receipt = store.consume(
    jti, scope=scope, binding=binding_fingerprint(
        scope=scope, plan_id=..., plan_hash=..., project_id=...,
        tool=tool_or_none, approval_level=..., actor_id=...),
    sub=sub, sid=sid, iat=iat, exp=exp, now=now,
    signature_verified=True)          # entrée : exactement True
# succès ssi isinstance(receipt, Receipt) and receipt.status == "consumed"
#   and receipt.binding_fingerprint == binding and receipt.expires_at == exp
receipt2 = store.verify_consumed(jti, binding=binding, now=now)
```

- Clé du magasin = empreinte du `jti` **seul** ; `scope`, liaison,
  `sub`, `sid`, `iat`, `exp` sont des champs de conflit
  (`jti_conflict` si différents) ; `iss` est absent du contrat
  (issuer épinglé et vérifié en amont par `verify()`). Ne pas coder
  une clé composite `iss/scope/liaison`.
- Tout retour non-`Receipt`, statut ≠ `consumed`, ou empreinte/expiration
  incohérente → `ApprovalVerificationError("approval_unverified")`,
  fail-closed, et procédure échec post-consommation §3.4 (le `jti`
  peut être brûlé : ne pas réessayer la même preuve).
- `sid` ne quitte pas le vérificateur : `VerifiedApproval` ne porte
  aujourd'hui que `sid_sha256`. Prescrire
  `verifier.consume(verified, expected, now)` et
  `verifier.verify_consumed(verified, expected, now)` qui encapsulent
  `jti/sub/sid/iat/exp` et calculent `binding_fingerprint` depuis
  `expected` ; journal/métriques : empreintes seulement, jamais
  `jti/sid/preuve` en clair. `ExpectedBinding.tool` devient
  `Optional[str]` (aligné G1=T1 et `binding_fingerprint(tool=None)`).
- Longueur `jti` alignée avant lot B : vérificateur 8–128 aujourd'hui,
  magasin ≥ 16. Passer le vérificateur à **16–128** et exiger du double
  de test un `jti` CSPRNG ≥ 128 bits (`jti == nonce` conservé) ;
  test de borne à 15/16 caractères.
- Codes d'erreur : `JtiError.code` préservé verbatim dans
  `ApprovalVerificationError.code` pour `approval_replay`,
  `jti_conflict`, `jti_revoked`, `session_revoked`, `approval_expired` ;
  `jti_store_full`, `jti_store_corrupt`, `invalid_argument` →
  `jti_store_unavailable` côté appelant (code cause au journal
  seulement, message utilisateur générique, jamais de secret).
  Conséquence : le callback booléen G2 écrase les codes — en lot B,
  WritePath consomme un contrat **typé** (retour `VerifiedApproval` /
  exception codée), l'adaptateur booléen ne reste que pour A1.

### 2.2 Contrat booléen hérité (chemin II transitoire uniquement)

`jti_consumer(jti, exp) -> bool` : succès seulement si retour `is True`
(un truthy ne suffit pas) ; retour `False`/truthy →
`approval_replay` ; exception du consumer →
`ApprovalVerificationError("approval_consumer_unavailable")`
(fail-closed, distinct du rejeu pour le diagnostic ; le callback
booléen le rabat sur `False`). Tests :
`test_consumer_truthy_not_true_refused`,
`test_consumer_exception_fail_closed`. Ce contrat disparaît à la
promotion A1 (remplacé par `verify()` pure + nonce, puis §2.1).

### 2.3 Garde-fou construction (chemin II uniquement)

Construction sans consumer ni `allow_replay_for_tests=True` →
`ValueError` immédiate ; `as_write_path_callback` refuse sans consumer.
Précédence tranchée : `allow_replay_for_tests=True` **et** consumer
fourni → `ValueError` (configuration ambiguë, jamais un choix
silencieux). Adaptations de tests listées exhaustivement :
`test_valid_proof_and_callback`, le helper `verifier()`, et la
construction directe épinglée production de
`test_jwks_strict_and_bounded_refresh` (`test_verifier.py:87` environ :
passer le flag ou un consumer, avant tout `assertRefused`). Le flag
reste dans l'API du prototype, gardé par grep hors `tests/` = 0 —
assumé comme tel, et retiré en chemin I.

## 3. B4 + D5 — Séquence nommée, preuves supplantées, échec post-consommation

Invariant reformulé (l'ancien était faux dès l'apply commencé) :
**aucun refus avant consommation ne brûle ; seule une acceptation
consomme ; après consommation, tout échec est terminal pour cette
preuve.**

### 3.1 Séquence phase par phase (lot B ; en A1, remplacer
« consommer/brûler au magasin » par « nonce mémoire », résiduel §1)

1. **Dépôt/inbox** : aucune consommation, aucun burn. Preuve absente/
   illisible → refus, rien déposé. Les claims affichés sont étiquetés
   non vérifiés.
2. **Approbation** (`wp.approve`) : `verify()` pure (signature,
   liaison, expiration, step-up) → comparaison typée des claims
   présentés (§6.3) → contrôles registre (hash, acteur ≠ approbateur,
   niveau, expiration demande). Aucun de ces refus ne brûle.
   - Première approbation : enregistrer l'approbation (preuve conservée
     en mémoire/registre, jamais journalisée), journal `plan_approved`.
     **Pas de `consume` à l'approbation** : consommer ici casserait
     l'apply (G4) ; le contrat magasin « consommer avant apply » est
     satisfait à l'étape 3, immédiatement avant exécution.
   - Double-clic, même approbateur, preuve fraîche 2 : vérifier la
     preuve 2, puis **brûler la preuve 2** (§3.2), retourner
     l'approbation existante (preuve 1 seule exécutable). Si le burn
     échoue (magasin indisponible) : refus codé
     `jti_store_unavailable`, approbation existante intacte, retry du
     double-clic permis — ne jamais retourner un succès avec une
     preuve 2 encore présentable.
   - Autre approbateur : `approval_exists`, preuve présentée non brûlée
     (elle n'est jamais entrée au registre ; §3.3).
3. **Apply** (`wp.apply`, sous le verrou WritePath, dans cet ordre) :
   rejeu d'idempotence d'abord (résultat déjà commité retourné sans
   toucher au magasin) → contrôles registre/plan/révision/expiration →
   `verify()` pure de la preuve enregistrée → comparaison typée →
   **pré-contrôles d'exécution** (révision, journal prêt, opérations
   parsées : tout ce qui peut échouer sans effet doit échouer ici,
   avant consommation, retry alors permis) → `consume(...)` (§2.1) →
   `verify_consumed(...)` immédiatement (re-contrôle révocation/
   session/expiration entre consommation et exécution ; redondant sous
   le même verrou, conservé comme défense si l'exécution se sépare un
   jour du verrou) → exécution journalisée prepare → lot atomique →
   commit.
4. **Publish** : même séquence que l'apply, scope publish, magasin
   **partagé** avec write (un seul magasin, le scope dans la liaison
   empêche le cross-scope).

### 3.2 Preuves supplantées / rejetées / expirées : brûler, pas consommer

Un `consume` rendrait `verify_consumed` vrai : brûler une preuve
supplantée par `consume` la rendrait exécutable. Prescrire au lot B
une extension du magasin, statut distinct :

```python
store.burn(jti, scope=..., binding=..., sub=..., sid=..., iat=..., exp=...,
           now=..., signature_verified=True,
           reason="superseded" | "rejected" | "revoked" | "expired_replaced")
# -> Receipt(status="burned") ; verify_consumed -> jti_revoked (refus typé)
# re-présentation en consume -> approval_replay (même liaison) / jti_conflict
```

Règles : on ne brûle que des preuves **vérifiées** (signature + liaison)
**entrées au registre/inbox**, au moment où elles cessent d'être
l'approbation courante : double-clic (preuve 2), remplacement atomique
dans l'inbox (brûler l'ancienne avant de poser la nouvelle ; échec du
burn = garder l'ancienne, refus codé), révocation d'approbation
(`revoke_approval` brûle la preuve enregistrée), plan rejeté/expiré/
remplacé portant une approbation ou une preuve déposée vérifiée.
Ordre toujours : vérifier la nouvelle → brûler l'ancienne → basculer le
registre. Tests : `test_superseded_proof_burned_not_executable`,
`test_double_click_fresh_proof_burned_first_still_applies`,
`test_burn_failure_keeps_existing_approval`,
`test_revoked_approval_proof_cannot_apply_after_restart` (magasin
restauré depuis instantané).

### 3.3 Ce qui n'est pas brûlé, et pourquoi (fenêtre assumée)

Preuve jamais déposée, refusée avant vérification, liaison différente,
ou déposée mais non vérifiable : aucun burn (brûler sur présentation
non authentifiée permettrait de griller la preuve légitime d'autrui —
même raison que `signature_verified is True` en entrée du magasin).
Résiduel : une preuve bearer valide jamais acceptée reste présentable
pour le **même** `plan_id`/hash dans son TTL ; mitigations déjà en
place : liaison exacte au plan, tombstone `plan_id` après
apply/rejet (re-aperçu = nouveau `plan_id`/hash, liaison différente →
refus), TTL ≤ 600 s. Écrit comme résiduel dans la clôture lot B, pas
découvert après coup.

### 3.4 Échec d'apply après consommation : procédure prescrite

Crash, révision, journal ou exécution en échec **après** `consume` :
le `jti` reste brûlé (c'est le but), l'approbation est retirée du
registre, le plan est tombstoné, code retourné
`approval_consumed_apply_failed`, message utilisateur : « approbation
consommée mais application échouée : refaire un aperçu et une nouvelle
approbation ». Interdits : retry de la même preuve, double-clic de
rattrapage sur le même plan (`approval_exists` ne doit pas masquer
l'état consommé-échoué), réutilisation du même `plan_id`. Si l'échec
survient après commit journalisé, le rejeu d'idempotence (§3.1 étape 3,
premier contrôle) retourne le résultat commité sans re-consommer.
Tests : `test_apply_failure_after_consume_requires_new_preview`,
`test_apply_failure_before_consume_allows_retry`,
`test_committed_apply_replay_does_not_reconsume`.

## 4. P2 — Small-order : source, perf, ordre des contrôles

- **Source corrigée** : `consent.py` ne contient aucune liste des 12
  encodages ; c'est `_is_small_order = [8]P == identité`
  (`consent.py:262-263`, appliqué à A et R `:303`), et sa suite ne
  contient aucun vecteur small-order. Les 12 encodages sont à sourcer
  de ZIP215, chaque vecteur prouvé en test (`[8]P == identité`,
  `[L]P != identité` sauf identité, refus comme A et comme R), jamais
  recopiés de mémoire ni présentés comme « repris de `consent.py` ».
- **Portée honnête** : en chemin I, A1.1 (base `consent.py`) ferme déjà
  la forgery small-order pur via `[8]P` ; `[L]P` est un durcissement
  ordre-mixte **au-delà** de la QA initiale. Si D4′ bascule sur le
  repli liste noire/`[8]P` et que `test_mixed_order_point_refused`
  passe en `expectedFailure` documenté, le verdict de clôture §7 doit
  porter le résiduel ordre-mixte en toutes lettres — jamais « P1
  fermé » sans cette mention.
- **Validation de A cachée** : `parse_jwks` valide le sous-groupe de
  chaque clé retenue une fois et conserve le résultat (structure
  interne `{kid: clé validée}`, point décodé ou drapeau de validation
  lié aux octets exacts) ; le chemin vérificateur ne revalide pas A à
  chaque `verify()`. `ed25519_verify` public, appelé directement avec
  une clé non validée, valide A et R à chaque appel (défense en
  profondeur, ré-encodage canonique de R inclus).
- **Ordre des contrôles** (anti-amplification CPU, présentateur non
  authentifié) : taille de preuve ≤ **8192 octets** avant tout parsing
  → claims/liaison/expiration → lookup `kid` (cooldown §5) → test
  sous-groupe de R → équation. Un présentateur aux claims copiés
  valides ne force donc qu'un `[L]R` par preuve bornée ; la borne de
  taille sort du P3 et entre dans ce plan.
- **Budget chiffré D4′** : protocole = même machine, cache chaud,
  médiane de 5 lots de 200 `verify()` valides, avant/après sur le même
  arbre ; critère : ratio médian après/avant **≤ 1,35** avec A cachée
  (sondes QA : `verify()` en cache 8,35 ms, `[L]P` 2,38 ms, R seul
  ≈ +29 %). Ratio dépassé → décision explicite du coordinateur
  (repli `[8]P` + résiduel ordre-mixte écrit, ou optimisation du
  scalarmult), jamais un dépassement silencieux. Les chiffres absolus
  inter-machines (QA 0,021 s vs sonde 8,35 ms) ne sont pas un critère ;
  seul le ratio compte.

## 5. B2 + D6 — Cooldown refresh : sémantique unique et machine à états

Sémantique adoptée (i) : **tout fetch tenté** (premier chargement,
refresh forcé, succès ou échec) pose `last_fetch_at` ; aucun nouveau
fetch avant `last_fetch_at + 60 s`. Conséquences assumées et testées :

- Rafale de `kid` inconnus juste après le chargement initial :
  **total fetchs = initial seul** (pas initial + 1) ;
  `test_unknown_kid_burst_single_refresh` réécrit avec ce compte.
- Test existant `test_jwks_strict_and_bounded_refresh` **adapté** :
  horloge factice avancée de 61 s avant le second `kid` inconnu,
  comptes 1 puis 2 inchangés. L'adaptation est listée, pas cachée.
- Rotation de clé survenue pendant le cooldown : servie au plus tard
  60 s plus tard, très en deçà du TTL preuve ; le présentateur
  réessaie (`test_key_rotation_after_cooldown` : refus pendant, succès
  après +61 s).

Machine à états complète (P2) — cache TTL 300 s, cooldown 60 s,
horloge **monotone** injectée pour cache/cooldown (distincte de
l'horloge murale des claims ; un saut d'horloge murale ne prolonge ni
ne raccourcit le cooldown) :

| État | `kid` connu en cache | `kid` inconnu |
|---|---|---|
| Cache frais (< 300 s), hors cooldown | servi du cache | 1 fetch forcé, puis servi ou `kid inconnu` |
| Cache frais, en cooldown | servi du cache (aucun blocage) | `kid inconnu`, **aucun fetch** |
| Cache expiré (≥ 300 s), hors cooldown | fetch ; échec → `approval_jwks_unavailable`, cache conservé mais **non servi** (D3), cooldown démarre | idem |
| Cache expiré, en cooldown (échec récent) | `approval_jwks_unavailable`, aucun fetch, jusqu'à fin du cooldown (≤ 60 s, fail-closed borné) | idem |
| Aucun cache, premier chargement en échec | `approval_jwks_unavailable`, cooldown 60 s de refus sans fetch, puis retry | idem |
| Source statique (dict, non callable) | parsée une fois, aucun fetch/cooldown | `kid inconnu`, aucun refresh |

Concurrence : lecture rapide sans verrou si cache frais et `kid` connu
(les hits cache ne bloquent jamais derrière un fetch lent) ; sinon
verrou single-flight + double-checked locking, fetch tenu sous verrou
avec timeout production chiffré : **3 s** total, réponse ≤ **64 Kio**,
aucune redirection vers un autre hôte que l'issuer épinglé (à auditer
au câblage A1.2.4, lot C pour l'endpoint réel). Réentrance : la source
et les horloges injectées ne doivent pas rappeler le vérificateur ;
garde par drapeau d'exécution par thread → réentrée =
`ApprovalVerificationError("approval_jwks_unavailable")`, jamais de
deadlock. Tests : `test_known_kid_unaffected_by_cooldown`,
`test_expired_cache_during_failure_cooldown_refuses_then_recovers`,
`test_first_load_failure_cools_down`,
`test_concurrent_unknown_kid_single_fetch`,
`test_cache_hit_not_blocked_by_slow_fetch`,
`test_reentrant_source_refused_not_deadlocked`.

## 6. P2 — Filtre JWKS spécifié, erreur codée, comparaison typée

### 6.1 Filtre `parse_jwks` (constantes décidées, plus de « p. ex. »)

`JWKS_MAX_ENTRIES = 256` (entrées scannées ; au-delà, erreur document —
borne anti-DoS, un issuer multi-usages réel reste très en deçà),
`JWKS_MAX_RETAINED = 64`, `KID_MAX_CHARS = 128`,
`X_B64_MAX_CHARS = 64` (contrôlé **avant** décodage ; 32 octets =
43 caractères base64url), preuve ≤ 8192 octets (§4).

Ordre de traitement, une seule lecture codée et testée :

1. Document non-mapping, `keys` absent/non-liste/vide, ou
   `len(keys) > 256` → erreur `JWKS invalide`.
2. Entrée non-mapping (dont `null`), ou `kty != "OKP"`, ou
   `crv != "Ed25519"` → **écartée** (RSA/EC/X25519/autres usages ne
   font plus tomber le document).
3. Candidate Ed25519 : `use` présent ≠ `sig`, `alg` présent ≠ `EdDSA`,
   ou `key_ops` présent sans `"verify"` (ou non-liste de chaînes) →
   écartée (clé non destinée à vérifier). `alg`/`use`/`key_ops`
   absents → acceptée (RFC 7517, optionnels) ; doc prototype alignée
   sur le code, pas l'inverse.
4. Candidate retenue potentielle : `kid` absent/non-chaîne/vide/> 128,
   `x` absent/non-chaîne/> 64 caractères, décodage ≠ 32 octets, point
   non canonique/hors courbe/hors sous-groupe (§4) → entrée écartée
   (D2), pas erreur document.
5. Doublons jugés **après** filtrage, parmi les retenues seulement :
   deux retenues même `kid` → erreur document ; une écartée + une
   retenue même `kid` → la retenue sert. Plus de 64 retenues → erreur
   document. Zéro retenue → erreur `JWKS invalide` (préserve
   RSA-seul/X25519-seul/HS256-seul existants).

Tests : `test_mixed_jwks_rsa_and_ed25519_verifies`,
`test_jwks_null_entry_skipped`, `test_jwks_key_ops_sign_only_skipped`,
`test_jwks_duplicate_retained_kid_refused`,
`test_jwks_duplicate_invalid_plus_valid_serves`,
`test_jwks_no_retained_key_refused`,
`test_jwks_oversized_x_refused_before_decode`,
`test_jwks_entry_and_retained_caps`.

### 6.2 Erreur codée et cache

Toute exception de la source ou du parsing pendant un (re)chargement →
`ApprovalVerificationError("approval_jwks_unavailable")`, en
attrapant `Exception` (jamais `BaseException`) ; malformé et réseau
injoignable partagent le code côté appelant, la cause est journalisée
sans secret. Un refresh raté n'écrase jamais le cache existant (parser
d'abord, assigner après succès) et démarre le cooldown §5. Le callback
booléen A1 rabat le code sur `False` : journal/métriques du câblage
doivent donc compter les refus par phase, ou attendre le contrat typé
lot B — écrit, pas découvert. Tests :
`test_source_failure_coded_error` (premier chargement et après
expiration), `test_failed_refresh_keeps_cache_and_cools_down`.

### 6.3 Comparaison typée des claims présentés (fonction exacte)

```python
def _canonical_claims(value):  # refus (None) si non canonisable
    # validation récursive préalable : dict à clés str, list/tuple,
    # str, bool, int, float fini, None ; tout le reste -> refus
    # tuple normalisé en list (amr côté WritePath vs liste signée)
    return json.dumps(normalized, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")
# égalité ssi les deux formes canoniques sont identiques octet pour octet
```

`1`, `1.0` et `True` donnent trois formes distinctes ; `NaN`/infini,
claims présentés non-dict, clés non-chaînes, entiers énormes (bornés
par la taille de preuve §4) → refus **sans burn**. Mêmes paramètres
que `binding_fingerprint` du magasin (cohérence, pas réutilisation de
son domaine d'empreinte). Tests :
`test_presented_claims_type_confusion_no_burn` (`v=1.0`, `v=True`),
`test_presented_claims_amr_tuple_matches_signed_list`,
`test_presented_claims_nan_refused_no_burn`.

## 7. Ordre d'exécution et preuves de clôture, par chemin

Ordre inchangé dans son principe, chaque étape prouvée avant la
suivante : 1) small-order §4 ; 2) `verify()` pure + séquence/burn §3
(même refactor, ne pas séparer) ; 3) filtre JWKS + erreur codée §6 ;
4) cooldown + verrou §5 (après §6 : le cooldown couvre les échecs).

Commandes de clôture par chemin (P3 corrigé : plus de commande unique
visant un package supprimé en chemin I) :

```bash
# Chemin II (prototype catalogue)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier.tests.test_verifier -v
# 10 existants adaptés (§2.3, §5) + nouveaux §3–§6, assertions non affaiblies

# Chemin I-A1 (après promotion A1.2/A1.5)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.core.tests.test_ed25519 \
  yourcut.mcp.tests.test_approval_verifier \
  yourcut.mcp.tests.test_write_path \
  yourcut.engines.voice.tests.test_consent_signature -v

# Chemin I-B (magasin durable)
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jti_store.test_store \
  yourcut.mcp.tests.test_approval_verifier \
  yourcut.mcp.tests.test_write_path \
  yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security -v
```

Chaque sonde QA P1/P2 rejouée en test nommé : échec avant correction
(reproduction jointe), succès après. Mesure perf §4 jointe (ratio,
protocole, machine). Gardes grep à périmètre défini :

```bash
grep -rn "allow_replay_for_tests" yourcut/ --include='*.py' | grep -v '/tests/'
# chemin II : 0 ; chemin I : le symbole n'existe plus du tout
grep -rn "jti_consumer" yourcut/mcp/ yourcut/export/ --include='*.py'
# chemin I : 0 (contrat §2.1 ou nonce, plus de consumer booléen câblé)
grep -rn "replay_backend" yourcut/mcp/server.py yourcut/mcp/agent_loop.py
# câblage production : exactement la déclaration du backend choisi (§1.2)
```

Verdicts de clôture, formulations imposées :

- **I-A1** : « small-order pur, JWKS mixte, rafale refresh et burn
  avant consommation fermés et prouvés ; rejeu durable après
  redémarrage/processus partagé **ouvert** jusqu'au lot B (nonce
  mémoire seul, TTL ≤ 600 s) ; ordre-mixte : fermé par `[L]P` / ou
  résiduel assumé si repli D4′ ». Ne pas en déduire magasin durable,
  JWKS réel (lot C), ni autorisation de câbler hors portes G1–G4.
- **I-B** : idem + « rejeu durable fermé, preuves supplantées brûlées,
  échec post-consommation terminal », résiduel §3.3 écrit. Durabilité
  réelle (fsync, inter-processus, intégrité d'instantané F2/F3 de
  `qa-jti-store.md`) prouvée séparément au branchement, jamais déduite
  du prototype logique.
- **II** : « prototype durci, non câblé » ; la promotion A1 repart de
  §1–§6, le garde-fou §2.3 est retiré à cette occasion.

Rollback : par étape, restauration depuis le snapshot §0 des seuls
fichiers de l'étape ; coupe-circuit = retirer le câblage
(`replay_backend` absent → fail-closed). Interdits : réintroduire un
défaut rejouable silencieux, un `parse_jwks` sans contrôle de
sous-groupe, ou un `consume` à l'approbation « en attendant ».

## 8. Zones à réserver

- **II** : `yourcut/catalogue/approval_verifier/verifier.py`,
  `tests/test_verifier.py`, statut **et** alignement doc `alg`/`use`/
  `key_ops` dans `docs/catalogue/approval-verifier-prototype.md`
  (au-delà du seul « statut » annoncé initialement).
- **I-A1** : zones du plan lot A1 §5, inchangées.
- **I-B** : I-A1 + `yourcut/catalogue/jti_store/` (extension `burn`,
  statut `burned`), promotion du magasin hors catalogue (emplacement à
  trancher par le coordinateur avant code), `yourcut/mcp/write_path.py`
  (contrat typé, séquence §3), `yourcut/mcp/agent_loop.py` et
  `yourcut/mcp/server.py` (injection magasin + `replay_backend`),
  `yourcut/export/publish.py` (même magasin, scope publish), tests
  associés. Aucun second magasin, aucun second MCP.

## 9. Hors périmètre / non vérifié

- Émetteur et JWKS réels (lot C) : fetch production (timeout 3 s,
  64 Kio, redirections §5) écrit contre l'URL supposée, audité au
  câblage, non vérifié ici.
- Durabilité réelle du magasin : fsync, verrou inter-processus,
  authentification d'instantané et empreintes salées
  (`qa-jti-store.md` F2/F3), robustesse `scope` non-hashable (F1) —
  à traiter au branchement lot B, le présent plan suppose le contrat
  logique, pas la durabilité.
- Conformité ZIP215 au-delà des vecteurs prouvés §4, timing du
  scalarmult Python (données publiques, risque faible, non mesuré).
- P3 du plan initial non repris sauf s'ils touchent les mêmes lignes :
  `scope` non-hashable dans `verify()`, clés JSON dupliquées,
  injectables de confiance, fenêtre de révocation cache+preuve,
  `sid_sha256` non salé, exclusion des fixtures TEST ONLY des
  artefacts. La borne de taille de preuve, elle, est promue en §4.
