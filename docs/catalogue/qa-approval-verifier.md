# QA — prototype `approval_verifier` (critic-loop, lecture seule)

Date : 2026-12-21. Périmètre relu : `yourcut/catalogue/approval_verifier/`
(`verifier.py` 359 l., `__init__.py`, `tests/test_verifier.py` 157 l.,
`tests/fixtures_test_only.py` 81 l.) et `docs/catalogue/approval-verifier-prototype.md`.
**Aucun code modifié, aucun commit** (zone exclusive = ce fichier). Sondes
adversariales exécutées en mémoire (stdin), aucun fichier de test ajouté.

## Preuve — tests relancés

```bash
python3 -m unittest yourcut.catalogue.approval_verifier.tests.test_verifier -v
# Ran 10 tests in 3.912s — OK (10/10)
```

Conforme à la doc (2,398 s annoncés, écart = charge machine). Une
vérification unitaire JWKS en cache mesurée : **0,021 s** (pas 0,24 s :
ce chiffre doc inclut la signature fixture par test).

## Confirmé solide

- Ed25519 : `S < L`, points canoniques (`y < P`, `x=0`+signe refusé),
  ré-encodage de `A` comparé, préfixe de domaine `yourcut.approval.v1\n`,
  vecteur RFC 8032 §7.1 TEST 1 vert, base64url canonique ré-encodée.
- Claims : sur-ensemble imposé, `iss` épinglé (le double test est refusé
  par le vérificateur production, prouvé par test), `aud`, `decision`,
  cohérences `exp==expires_at`, `jti==nonce` (8–128),
  `approver_id=="user:"+sub`, liaison exacte plan/hash/projet/outil/
  niveau/acteur/scope (cross-plan et cross-scope refusés), auto-approbation
  refusée (`sub==actor` et `user:sub==actor`).
- Temps : TTL ≤ 600 s write / 300 s publish, `exp<=iat` refusé,
  expiration à `now>=exp`, skew 30 s sur `nbf`/`iat`/`auth_time`.
- Step-up : `enhanced` **et** publish exigent `iat-auth_time<=300 s` +
  amr fort `{webauthn,hwk}` — vérifié par sonde pour publish en niveau
  `plan` avec auth ancienne + `pwd` : refusé `approval_step_up_required`.
- Signature vérifiée **avant** consommation `jti` (pas de burn par preuve
  forgée) ; callback WritePath fail-closed sur toute exception, claims
  présentés devant égaler les claims signés ; `sid` jamais retourné
  (SHA-256 seulement) ; fixtures TEST ONLY non importées hors tests
  (grep `yourcut/**/*.py` hors zone : 0 occurrence), seed publique étiquetée.

## Failles prouvées par sondes (à corriger avant câblage lot A)

### P1 — Clé publique small-order / identité acceptée : forgery totale
`parse_jwks` ne rejette que les points hors courbe ; le point identité
(`x = 01 00…00`) passe. Sonde : JWKS contenant la clé identité + preuve
arbitraire signée `R=identité, S=0` → **ACCEPTÉE** (`sub=alice`), et
`ed25519_verify(identité, b"anything", identité+32×0x00) == True`.
Exige un JWKS compromis/mal émis (l'issuer est de confiance), mais c'est
exactement le filet qu'un vérificateur doit tendre : rejeter les points
small-order pour `A` **et** `R` (test `[8]P != identité` ou liste des 12
points), ou basculer sur une lib auditée au lot A comme la doc l'envisage
déjà (extraction `engines/voice/consent.py`).

### P1 — Rejeu accepté par défaut
`jti_consumer=None` par défaut et `as_write_path_callback` ne l'exige pas :
sonde, même preuve vérifiée 2× → **2 acceptations**. Documenté « magasin
durable = lot B », mais rien n'empêche de câbler le callback sans consumer
et d'obtenir des approbations rejouables pendant tout le TTL (600 s).
Exiger le consumer dans le callback (ou un flag explicite
`allow_replay_for_tests`) avant tout câblage.

### P2 — Refresh JWKS « borné » seulement par appel, pas en rafale
Un seul refresh par `verify()` sur `kid` inconnu, mais aucune mémoire
négative ni cooldown : sonde, 5 preuves à `kid` inconnu (claims valides,
signature quelconque — les claims sont contrôlés avant la signature)
→ **5 fetchs JWKS** (6 avec l'initial). Une fois le fetch réseau branché
(lot C), c'est un amplificateur de requêtes vers l'endpoint JWKS piloté
par l'attaquant. Ajouter cooldown/negative-cache (ex. 1 refresh / 30 s).

### P2 — Le callback brûle le `jti` même quand il refuse
`verify()` consomme le `jti`, puis le callback compare les claims
présentés : sonde, callback avec claims altérés → `False`, puis callback
légitime avec la même preuve → **`False`** (rejeu). Un présentateur
maladroit/malveillant grille l'approbation légitime. Comparer les claims
avant consommation, ou ne consommer qu'après égalité prouvée. Même famille :
si l'apply échoue après consommation, pas de retry possible (à trancher
au lot B, consumer atomique et clé incluant `iss`/`scope`, pas `jti` seul).

### P2 — JWKS tout-ou-rien et pas de repli cache
- Un JWKS mixte valide + une clé RSA (cas réel fréquent : issuer
  multi-usages) → **tout le JWKS refusé**, toutes les approbations
  tombent. Filtrer les entrées non-Ed25519 au lieu de rejeter le document
  (en gardant le refus sur `kid` dupliqué parmi les clés retenues).
- Cache expiré + source en échec : sonde → `RuntimeError` brute propagée
  (pas d'`ApprovalVerificationError` codée), aucun service depuis le cache
  périmé. Fail-closed assumable, mais l'exception non codée casse le
  contrat d'erreur et un hoquet réseau = approbations impossibles.
  Décider : erreur codée + éventuel stale-if-error borné.

### P3 — Robustesse / écarts doc-code
- `scope` non-hashable (liste) → `TypeError` brute au lieu d'erreur codée
  (le callback la rattrape, un appelant direct non). Valider les types
  avant `in MAX_TTL` ; idem source JWKS/`jti_consumer` qui lèvent.
- `v=1.0` (float) **accepté** (`1.0 == 1`) ; exiger `type(v) is int`.
- Doc : « `alg=EdDSA`, `use=sig` uniquement » — en code, `alg`/`use`
  **absents sont acceptés** (défauts). Sonde confirmée. Aligner doc ou code.
- Aucune borne de taille : preuve, claims surnuméraires (sonde : claim
  extra de 100 000 caractères accepté), liste `amr`, nombre de clés JWKS,
  longueur `kid` JWKS. Parsing JSON avant signature : borner la preuve
  (ex. 8 Kio) et le nombre de clés.
- `auth_time` antique accepté en niveau `plan` (sonde `auth_time=0`) et
  `nbf = now+30` utilisable immédiatement (skew) : cohérent avec le plan,
  à confirmer comme voulu, pas un bug prouvé.
- Clés dupliquées JSON : dernier gagne, mais la signature couvre le corps
  entier → seul l'émetteur peut en produire ; risque faible, rejet
  `object_pairs_hook` possible en durcissement.
- Injectables de confiance (`issuer`, `audience`, `strong_amr`, `clock`) :
  le code ne peut pas empêcher un câblage depuis env/config ; la doc dit
  « jamais via env » — le garantir au lot A par revue du point d'appel.
- Révocation : clé retirée du JWKS encore acceptée jusqu'à TTL cache
  300 s + TTL preuve 600 s. À assumer ou raccourcir.
- `sid_sha256` non salé : OK si `sid` à forte entropie (non vérifié côté
  émetteur, qui n'existe pas encore).
- Thread-safety : cache/refresh sans verrou ; atomicité du consumer =
  responsabilité non documentée du lot B.

## Non vérifié / hors périmètre

- Aucun câblage MCP/`write_path`, aucun émetteur ni JWKS réel (lots A/C) :
  le comportement réseau (HTTPS, timeouts, taille de réponse JWKS) reste
  entièrement à auditer quand `jwks_source` callable sera branché.
- Conformité ZIP215 vs RFC stricte au-delà des points ci-dessus, timing
  (scalarmult Python à temps variable, données publiques : risque jugé
  faible, non mesuré), fuzzing du parseur.
- Liste `amr` forte et mapping `approver_id` : décisions plan §9 ouvertes.
- Packaging : exclusion des fixtures TEST ONLY des artefacts livrés non
  vérifiée (le pinned-issuer les neutralise, mais une seed publique dans
  un binaire reste à éviter).

## Verdict

Prototype **sain pour son périmètre** (logique pure non câblée, 10/10
tests, fail-closed, liaisons complètes). **Ne pas câbler tel quel** :
corriger P1 small-order + rejeu par défaut, puis P2 (refresh en rafale,
burn `jti` du callback, JWKS mixte/stale) avant le lot A.
