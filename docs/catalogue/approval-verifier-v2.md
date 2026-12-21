# Prototype `approval_verifier_v2` — vérificateur d'approbation durci

Date : 2026-12-21. Zone exclusive de cette mission :
`yourcut/catalogue/approval_verifier_v2/` + ce fichier. **Aucun câblage
produit, aucun mint hors tests, aucun commit/push.** Le prototype v1
(`yourcut/catalogue/approval_verifier/`) et le magasin
(`yourcut/catalogue/jti_store/`) sont inchangés ; v2 importe seulement le
contrat du magasin (`JtiError`, `binding_fingerprint`) en lecture.

Sources : `qa-approval-verifier.md` (sondes P1/P2 prouvées),
`plan-corrections-approval-verifier.md`,
`plan-corrections-qa-verifier.md` (décisions par défaut D0'/D5/D6/D4'/
D1'/D2/D3 adoptées telles quelles), `plan-lot-a1-verificateur.md`
(G1=T1, G2, G4), code v1 + `jti_store/store.py`.

Format de preuve **inchangé** : domaine `yourcut.approval.v1`, claims
`v=1`, sur-ensemble et liaisons du v1 (iss épinglé, aud, décision,
cohérences `exp==expires_at`, `jti==nonce`, `approver_id=="user:"+sub`,
liaison exacte plan/hash/projet/outil/niveau/acteur/scope, auto-approbation
refusée, TTL 600 s write / 300 s publish, skew 30 s, step-up `enhanced`
et publish). v2 est l'implémentation du vérificateur, pas une nouvelle
version de preuve.

## Corrections, faille par faille

### P1 — Small-order / identité / ordre mixte : test `[L]P` sur A et R

`_decode_subgroup_point` exige point canonique (`y < P`, signe refusé si
`x == 0` contrôlé avant retournement, ré-encodage identique), non-identité,
et `[L]P == identité`. Appliqué à `A` dans `parse_jwks` (validé une fois,
point décodé caché dans le cache JWKS : le chemin `verify()` ne revalide
pas `A`) et à `R` à chaque vérification ; `ed25519_verify` public valide
`A` et `R` à chaque appel. Le `[L]P` rejette les small-order purs **et**
l'ordre mixte (composante première + torsion), qu'une liste noire des 12
encodages ou `[8]P` laisseraient passer. La sonde QA exacte (JWKS identité
+ `R=identité, S=0`) est refusée ; les 8 encodages de torsion canoniques
sont prouvés par propriété dans les tests (`[8]P == identité`, refusés
comme `A` et comme `R`), pas crus depuis une liste recopiée.

### P1 — Rejeu fail-closed par défaut, `verify()` pure, consommation typée

Construire `ApprovalVerifierV2` exige soit `replay_store` (contrat
`jti_store` : `consume`/`verify_consumed` + `burn` ou `revoke`), soit le
drapeau explicite `pure_verify_only=True` ; ni l'un ni l'autre, ou les
deux, = `ValueError` immédiate. `verify(proof, expected)` est pure et
répétable (approbation puis revérification apply, G4) et ne promet aucune
anti-rejeu seule. La consommation est séparée et typée, à l'apply :

```python
verified = verifier.verify(proof, expected)          # phase approbation
# … pré-contrôles d'exécution (tout refus ici ne brûle rien) …
receipt = verifier.consume(verified, expected, now=now)
verifier.verify_consumed(verified, expected, now=now)
# … exécution …
```

`consume`/`verify_consumed`/`burn` encapsulent `jti/sub/sid/iat/exp`
(le `sid` ne sort jamais : `sid_sha256` seul, absent du repr), calculent
`binding_fingerprint` depuis `expected` (`tool=None` accepté, G1=T1 : la
preuve doit alors porter `tool="yourcut.plan_preview"`), exigent un
`VerifiedApproval` émis par cette instance (un objet fabriqué ne peut ni
consommer ni brûler le `jti` d'autrui), et valident le reçu magasin
(statut, empreinte, expiration ; un truthy ne suffit pas). Codes magasin
`approval_replay`/`jti_conflict`/`jti_revoked`/`session_revoked`/
`approval_expired`/`approval_unverified` préservés verbatim ; le reste
(`jti_store_full`, corruption, exception brute) est rabattu sur
`jti_store_unavailable`. Échec après consommation = terminal pour la
preuve : nouvelle approbation sur nouvel aperçu, jamais de retry.

Le callback WritePath distingue les phases :
`as_write_path_callback(expected=None, phase="approve"|"apply")` →
`(claims, proof[, binding]) -> bool` fail-closed. `approve` vérifie et
compare sans consommer ; `apply` (défaut) vérifie, compare, consomme,
re-vérifie — et refuse de se construire sans magasin. `binding` dict
(contrat G2) construit la liaison par appel ; contradiction avec un
`expected` figé = refus sans burn.

### P2 — Burn `jti` : aucun refus ne brûle, les supplantées sont brûlées

La comparaison des claims présentés précède toujours la consommation et
est typée (forme canonique JSON : `1`, `1.0`, `True` distincts, tuple
`amr` normalisé en liste, `NaN`/infini refusés, bornes récursives) :
claims altérés, signature forgée, confusion de types = `False` sans burn,
la présentation légitime passe ensuite, le rejeu est refusé.

`burn(verified, expected, now=now, reason=...)` (`superseded`/`rejected`/
`revoked`/`expired_replaced`) brûle une preuve vérifiée qui cesse d'être
l'approbation courante, sans la rendre exécutable : statut magasin
`burned` si le magasin l'offre, sinon tombstone `revoke` du prototype
`jti_store` actuel. Écart documenté, zone oblige : avec le magasin actuel,
`verify_consumed` après burn rend `approval_unverified` (tombstone jamais
consommé) et la re-présentation en `consume` rend `jti_revoked` ; le plan
vise `jti_revoked` des deux côtés avec le statut `burned` distinct, qui
exige l'extension de `jti_store` (hors zone ici). Garantie centrale
prouvée dans les deux cas : jamais exécutable. Burn idempotent ; burn
après consommation refusé (`approval_already_consumed`, sans mutation) ;
on ne brûle que des preuves vérifiées (présentation non authentifiée =
aucun burn, fenêtre résiduelle du plan §3.3 inchangée).

### P2 — Cooldown refresh JWKS (sémantique D6-i, machine à états)

Tout fetch tenté (premier chargement, refresh forcé, succès ou échec) pose
`last_fetch_at` sur horloge **monotone** injectée (distincte de l'horloge
murale des claims) ; aucun nouveau fetch avant +60 s. Cache TTL 300 s,
verrou single-flight + double-checked locking, hits cache frais sans
verrou (jamais bloqués par un fetch lent), réentrée de la source refusée
codée (`approval_jwks_unavailable`) plutôt que deadlock. Source statique
(dict) parsée une fois à la construction, aucun fetch ni cooldown.

| État | `kid` connu en cache | `kid` inconnu |
|---|---|---|
| Cache frais, hors cooldown | servi du cache | 1 fetch forcé, puis servi ou `kid inconnu` |
| Cache frais, en cooldown | servi du cache | `kid inconnu`, aucun fetch |
| Cache expiré, hors cooldown | fetch ; échec → `approval_jwks_unavailable`, cache conservé non servi, cooldown démarre | idem |
| Cache expiré, en cooldown | `approval_jwks_unavailable`, aucun fetch | idem |
| Aucun cache, premier échec | `approval_jwks_unavailable`, cooldown 60 s, puis retry | idem |
| Source statique | servi | `kid inconnu`, aucun refresh |

Conséquence assumée et testée : rafale de `kid` inconnus juste après le
chargement initial = **1 fetch au total** ; une rotation survenue pendant
le cooldown est servie au plus tard 60 s plus tard (TTL preuve 600 s).

### P2 — JWKS mixte filtré, aucun stale-if-error

Filtre du plan corrigé §6.1, constantes décidées : `JWKS_MAX_ENTRIES=256`
(au-delà, erreur document), `JWKS_MAX_RETAINED=64`, `KID_MAX_CHARS=128`,
`X_B64_MAX_CHARS=64` contrôlé avant décodage. Écartées sans faire tomber
le document : entrées non-mapping (dont `null`), `kty != OKP`,
`crv != Ed25519` (RSA/EC/X25519 d'un issuer multi-usages), `use` présent
≠ `sig`, `alg` présent ≠ `EdDSA`, `key_ops` présent sans `"verify"`, et
candidates Ed25519 à `kid`/`x`/point invalides (dont small-order).
`alg`/`use`/`key_ops` absents acceptés (RFC 7517, optionnels — doc alignée
sur le code). Erreur document (`approval_jwks_invalid`) : forme globale
invalide, caps dépassés, `kid` dupliqué parmi les retenues, zéro retenue.
Stale-if-error : **non** (D3) ; toute exception source/parsing pendant un
(re)chargement = `approval_jwks_unavailable` codée, jamais d'exception
brute, et un refresh raté n'écrase jamais le cache existant.

### P3 promus — bornes et types

Preuve ≤ 8192 octets avant tout parsing, claims ≤ 6144 octets / 64 clés,
valeurs bornées récursivement (chaînes, listes, profondeur, entiers,
flottants finis), clés JSON dupliquées refusées (`object_pairs_hook`),
constantes `NaN`/`Infinity` refusées, `type(v) is int` (`v=1.0` et
`v=True` refusés), `scope` chaîne vérifiée avant lookup (plus de
`TypeError` brute), `jti` 16–128 aligné magasin, charset `jti`/`sub`/`sid`
aligné magasin, `amr` 1–16 sans doublon, horodatages entiers bornés,
`ExpectedBinding` validée par types, paramètres constructeur validés
(horloges callables, TTL/cooldown bornés, `strong_amr` borné), horloges
qui lèvent ou rendent n'importe quoi = erreur codée. Ordre anti-CPU :
taille → claims/liaison/expiration → lookup `kid` (cooldown) → `[L]R` →
équation.

## Preuves (2026-12-21, cette machine, Python 3.12.3)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier_v2.tests.test_verifier_v2
# Ran 41 tests in 8.347s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier_v2.tests.test_verifier_v2 \
  yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.catalogue.jti_store.test_store
# Ran 68 tests in 9.091s — OK  (41 v2 + 10 v1 + 17 magasin, adjacents intacts)
```

- Chaque sonde QA P1/P2 est un test nommé : forgery identité, 8 points de
  torsion comme `A` et comme `R`, ordre mixte, rejeu par défaut,
  approve→apply une seule consommation, claims altérés/confusion de types
  sans burn, rafale `kid` inconnu = 1 fetch, rotation après cooldown,
  JWKS mixte RSA/EC/X25519/`null`/`key_ops`, stale refusé codé, burn
  supplantée non exécutable, concurrence single-flight, hit cache non
  bloqué, réentrée source.
- Gardes grep : `mint_|_TEST_SEED|test.invalid|test-only` dans
  `approval_verifier_v2/` hors `tests/` = **0 occurrence** ;
  `approval_verifier_v2` référencé dans `yourcut/` hors sa zone =
  **0 occurrence** (aucun câblage produit) ; `pure_verify_only=True` hors
  tests = docstrings/messages d'erreur seulement, aucun usage.
- Performance (protocole plan §4 : même machine, cache chaud, médiane de
  5 lots de 200 `verify()` valides) : v1 lots
  [16,606 ; 16,296 ; 18,162 ; 16,378 ; 18,158] ms, médiane **16,606 ms** ;
  v2 lots [19,144 ; 15,840 ; 20,750 ; 16,598 ; 15,969] ms, médiane
  **16,598 ms** ; ratio médian **≈ 1,00** (machine partagée, lots bruités
  qui se recouvrent ; le `[L]R` ajouté est compensé par `A` validé/caché à
  `parse_jwks`). Budget D4' (≤ 1,35) respecté sur cette mesure.

## Non vérifié / hors périmètre

- Aucun câblage MCP/`write_path`/`export`, aucun émetteur ni JWKS réel
  (lot C) : fetch production (HTTPS, timeout 3 s, réponse ≤ 64 Kio,
  redirections) non écrit ni audité ici ; la source est injectée.
- Durabilité réelle du magasin (fsync, inter-processus, intégrité
  d'instantané) : contrat logique seulement, comme le prototype
  `jti_store` ; statut `burned` distinct à ajouter là-bas (écart ci-dessus).
- Séquence registre complète du plan §3 (inbox, double-clic, tombstone
  `plan_id`, échec post-consommation) : seuls les primitives
  verify/consume/verify_consumed/burn et le callback par phase sont
  prouvés ici ; l'orchestration appartient au câblage (lots A/B).
- Injectables de confiance (`issuer`, `audience`, `strong_amr`, horloges,
  cooldown/TTL) : le code valide leurs types/bornes mais ne peut pas
  empêcher un câblage depuis env/config — à garantir au point d'appel.
- Charset/longueurs `sub`/`sid` alignés sur le magasin actuel : à
  confirmer contre l'émetteur réel du lot C (un `sid` hors charset serait
  refusé tôt, fail-closed).
- Timing du scalarmult Python (données publiques, risque faible), fuzzing
  du parseur, exclusion des fixtures TEST ONLY des artefacts livrés :
  non mesurés/non vérifiés ici.
- Fenêtre de révocation cache 300 s + TTL preuve 600 s, `auth_time`
  antique en niveau `plan`, skew `nbf` : inchangés du v1, assumés.

## Verdict

Prototype v2 **prêt à servir de base au lot A1** (promotion + câblage
restent gouvernés par les portes G1–G4 du plan lot A1 et la clôture
complète du chemin choisi) : P1 small-order/ordre-mixte et rejeu par
défaut, P2 rafale refresh / burn / JWKS mixte-stale, bornes/types fermés
et prouvés par 41 tests. Ne pas en déduire : magasin durable, JWKS réel,
ni autorisation de câbler.
