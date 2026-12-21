# Prototype vérificateur d'approbation Ed25519/JWKS

Date : 2026-12-21. Source : `plan-agent-loop-approbation.md` §3–§4, §6, §8.
**Prototype catalogue, logique pure, non câblé** : aucun fichier MCP produit
touché, aucune émission, aucune clé privée réelle, aucun réseau, aucun commit.

## Livré (zone exclusive)

- `yourcut/catalogue/approval_verifier/verifier.py` — vérification seule :
  - format preuve `b64url(claims_json).b64url(signature)`, entrée de signature
    `b"yourcut.approval.v1\n" + body` (préfixe de domaine, plan §3) ;
  - Ed25519 pur stdlib (RFC 8032, coordonnées étendues, `S < L`, points
    canoniques) — aucune dépendance `cryptography`/PyNaCl (absentes de
    l'environnement, vérifié) ; données publiques uniquement ;
  - JWKS injecté (dict statique ou callable) : `kty=OKP`, `crv=Ed25519`,
    `alg=EdDSA`, `use=sig` uniquement, `kid` unique, `x` = 32 octets ;
    cache TTL, **un seul refresh borné** sur `kid` inconnu, puis refus ;
  - issuer épinglé par défaut `https://quantum-mcp-nlox.vercel.app`,
    `aud=yourcut` ; les paramètres `issuer`/`jwks_source` n'existent que
    pour l'injection du double de test (jamais via variable d'environnement) ;
  - claims sur-ensemble plan §3 imposés : `iss/aud/kid/sub/sid/actor_id/
    decision=approve/auth_time/amr/iat/nbf/exp/jti` + jeu WritePath
    (`v=1`, `scope`, `plan_id`, `plan_hash`, `project_id`, `approver_id`,
    `approval_level`, `tool`, `expires_at`, `nonce`) ;
  - cohérences : `exp == expires_at`, `jti == nonce` (8–128),
    `approver_id == "user:" + sub`, TTL ≤ 600 s (write) / 300 s (publish),
    skew ≤ 30 s, expiration refusée, liaison exacte à la demande figée
    (`ExpectedBinding` : plan/hash/projet/outil/niveau/acteur/scope —
    refus cross-plan et cross-scope), auto-approbation `sub == actor_id`
    refusée ;
  - step-up `enhanced` (et publish) : `iat - auth_time ≤ 300 s` et `amr`
    contenant un facteur fort (défaut prototype `{webauthn, hwk}`, liste
    exacte = décision ouverte plan §9.4) ;
  - rejeu : `jti_consumer` injectable optionnel (magasin durable = lot B) ;
  - retour : `VerifiedApproval` (sub/kid/jti/auth_time/exp, empreinte
    SHA-256 de `sid` — jamais le jeton ni le `sid` en journal) ou
    `ApprovalVerificationError` codée ; `as_write_path_callback(expected)`
    fournit le callback `(claims, proof) -> bool` du contrat WritePath,
    fail-closed (`False` sur toute exception, claims présentés devant
    égaler les claims signés).
- `yourcut/catalogue/approval_verifier/tests/fixtures_test_only.py` —
  émetteur double **TEST ONLY** : seed fixe publique étiquetée (aucun secret
  réel), `kid=test-only-approval`, `iss=https://test.invalid/quantum`,
  clé attaquante séparée pour les preuves forgées. Vit sous `tests/`,
  jamais importé hors tests (grep vérifié : 0 occurrence).
- `yourcut/catalogue/approval_verifier/tests/test_verifier.py` — 10 tests.

## Preuves

```bash
python3 -m unittest yourcut.catalogue.approval_verifier.tests.test_verifier
# Ran 10 tests in 2.398s — OK
```

Couvert : preuve valide + callback ; vecteur RFC 8032 §7.1 TEST 1 (a révélé
et corrigé un point de base `-B` : x forcé pair, encodage `5866…66`) ;
signature forgée (clé hors JWKS), claim altéré après signature, preuve
illisible ; cross-plan/hash/projet/outil/niveau/acteur/scope ; `iss`/`aud`/
`kid` étrangers, décision `reject`, jeton du double refusé par le
vérificateur épinglé production ; cohérences `approver_id`/`jti`/`exp`/`v` ;
expiré, TTL > 600 s, `nbf` futur ; step-up `enhanced` (auth ancienne, amr
faible refusés ; récent + `webauthn` accepté) ; auto-approbation ; rejeu
`jti` ; JWKS strict (RSA/X25519/HS256/kid dupliqué refusés), cache et
refresh borné comptés.

## Non vérifié / hors périmètre

- Aucun câblage `agent_loop`/`server`/`write_path` (lot A du plan), aucun
  endpoint d'émission ni JWKS réel côté serveur Quantum (lot C, n'existe
  pas encore) : le fetch JWKS réseau reste à brancher derrière
  `jwks_source` callable.
- Extraction Ed25519 partagée depuis `engines/voice/consent.py` non faite
  (zone exclusive) : implémentation prototype autonome, à fusionner au
  lot A1 plutôt que dupliquer durablement.
- Liste `amr` forte, mapping `approver_id`, nom/emplacement définitifs :
  décisions plan §9 toujours ouvertes.
- Performance : ~0,24 s/test en moyenne suite complète (signature fixture
  incluse) ; une vérification par approbation/apply, hors chemin chaud.
- Audit vibe-coding (skill lu) : points applicables au prototype —
  aucun secret (fixtures étiquetées, seed publique sans valeur), auth
  fail-closed, entrées validées strictement (types, longueurs, base64url
  canonique), pas de log de jeton ; le reste (HTTPS, headers, DB…) ne
  s'applique pas à cette logique pure sans surface réseau.
