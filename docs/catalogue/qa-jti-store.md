# QA — Prototype magasin `jti` (`jti_store`)

Date : 2026-12-21. Périmètre lu : `docs/catalogue/jti-store-prototype.md`,
`yourcut/catalogue/jti_store/{store.py,test_store.py,__init__.py}`
(534 + 304 lignes), constantes de l'oracle
`yourcut/catalogue/p0_approbation/approval.py`. Skill appliqué :
`vibe-coding-security-audit` (points n°4, 5, 8, 9/10, 13, 20, 24 —
les autres points sont hors de cette pièce, comme le dit le prototype).
**Aucun code modifié, aucun commit** ; seul ce rapport est écrit.
Verdict : la logique annoncée est prouvée par les tests relancés et
par des sondes adversariales indépendantes ; 2 réserves à traiter au
branchement production (intégrité de l'instantané, empreintes non
salées) et 1 défaut de robustesse typé (exception non contractuelle).

## 1. Tests relancés (sorties exactes)

```
$ python3 -m unittest yourcut.catalogue.jti_store.test_store -v
... (17 tests listés, tous "ok")
----------------------------------------------------------------------
Ran 17 tests in 0.221s
OK            (EXIT=0, Python 3.12.3)

$ python3 -m unittest yourcut.catalogue.p0_approbation.test_approval
Ran 16 tests in 0.006s — OK   (oracle, cohérence des constantes)
```

Constantes recopiées vérifiées identiques à l'oracle :
`MAX_TTL` write 600 s / publish 300 s, `CLOCK_SKEW` 30 s, mêmes 2 scopes.

Couverture des 17 tests, par exigence du prototype §1 :

| Exigence | Test(s) | Résultat |
|---|---|---|
| Usage unique + rejeu `approval_replay` | `consommation_unique_puis_rejeu_refuse` | ✅ |
| Atomicité concurrence (64 présentations → 1 succès, 63 rejeux) | `concurrence_exactement_un_gagnant` | ✅ |
| Conflit liaison/sub/exp = `jti_conflict`, original non déplacé | `conflit_liaison_ou_identite_ou_expiration` | ✅ |
| Signature non vérifiée (False/None/1/"yes") ne brûle pas | `signature_non_verifiee_ne_brule_pas` | ✅ |
| `jti` court/malformé refusé sans mutation | `jti_court_ou_malforme_refuse_sans_mutation` | ✅ |
| Expirée refusée sans enregistrement | `expiree_refusee_sans_enregistrement` | ✅ |
| TTL plafonné par scope, pas-encore-valide, scope hors allowlist, `exp=True` | `ttl_plafonne_par_scope_et_pas_encore_valide` | ✅ |
| Purge seulement après `exp+skew`, pas de résurrection | `purge_apres_exp_plus_skew_sans_resurrection` | ✅ |
| Capacité fail-closed, aucune éviction, libération après skew | `capacite_fail_closed_sans_eviction` | ✅ |
| Révocation même `sub`, refus exécution + re-présentation, idempotente | `revocation_meme_sub_puis_refus_execution` | ✅ |
| Autre `sub` refusé, sans signature refusé, admin accepté | `revocation_autre_sub_refusee_admin_accepte` | ✅ |
| Tombstone pré-consommation ; sans liaison complète refusé | `tombstone_avant_consommation` | ✅ |
| Session révoquée bloque consommation **et** exécution, autre session libre | `session_revoquee_bloque_consommation_et_execution` | ✅ |
| `verify_consumed` nominal/inconnu/conflit/expiré | `verify_consumed_nominal_et_inconnu` | ✅ |
| Redémarrage modélisé : rejeu + révocation session conservés, aller-retour stable | `redemarrage_modele_rejeu_toujours_refuse` | ✅ |
| Sérialisation sans secret ni identifiant clair (canaris + `repr`) | `serialisation_sans_secret_ni_identifiant_clair` | ✅ |
| Chargement strict fail-closed (v≠1, champ signature/token, doublon, bool, statut incohérent, jti clair, JSON invalide, None) | `chargement_strict_fail_closed` | ✅ |

## 2. Sondes adversariales indépendantes (hors suite, exécutées)

Script éphémère en lecture/exécution seule contre l'API publique,
`NOW=1_800_000_000`. Résultats observés tels quels :

| Sonde | Résultat observé | Attendu |
|---|---|---|
| Rejeu cross-scope (write→publish, liaison publish) | `jti_conflict` | ✅ fail-closed |
| Rejeu autre `sid` / autre `iat` | `jti_conflict` (×2) | ✅ |
| `verify_consumed` à `exp-1` / à `exp` | OK / `approval_expired` | ✅ borne exacte |
| Révocation après consommation → sérialisation → restauration → `verify_consumed` | `jti_revoked`, aller-retour JSON identique | ✅ |
| `consume(scope=[])` et `consume(scope={})` | **`TypeError: unhashable type`** non typée | ❌ `invalid_argument` attendu (F1) |
| Instantané `scope=[]` / `status=[]` | **`TypeError: unhashable type`** non typée | ❌ `jti_store_corrupt` attendu (F1) |
| Instantané effacé (vide mais valide) → re-consommation du même `jti` | **acceptée** | ⚠️ aucune authentification d'instantané (F2) |
| Empreinte `sub` recalculée par dictionnaire (`quantum:user-42`) | **retrouvée dans l'instantané** | ⚠️ empreintes non salées (F3) |
| `jti="aaaaaaaaaaaaaaaa"` (16 car., entropie nulle) | accepté | ⚠️ entropie non exigée (F3) |
| `revoke_session(until=NOW+10 ans)` puis assertion fraîche à +9 ans | posée ; `session_revoked` | ⚠️ `until` non borné (F4) |
| Tombstone avec `iat=NOW+10000` | accepté (`revoked`) | ⚠️ pas de contrôle « pas encore valide » (F5) |
| `verify_consumed` sur tombstone | `approval_unverified` (pas `jti_revoked`) | ⚠️ diagnostic, fail-closed (F6) |
| Instantané `consumed_at` très antérieur à `iat` | accepté | ⚠️ cohérence partielle (F7) |
| JSON à clé dupliquée `{"v":2,"v":1,...}` | accepté (dernier gagne) | ⚠️ (F7) |

## 3. Constats classés

- **F1 — Robustesse (faible, fail-closed mais hors contrat).**
  `scope not in SCOPES` (`store.py:223`, idem `:348` révocation) et
  `entry["scope"]/["status"] not in ...` (`store.py:490`) lèvent
  `TypeError` sur valeur non hashable (liste/dict) au lieu de
  `invalid_argument`/`jti_store_corrupt`. Aucune mutation n'a lieu
  (contrôle avant verrou/insertion ; magasin partiel jeté), mais un
  appelant production qui ne rattrape que `JtiError` verra un crash
  500 plutôt qu'un refus propre — point n°13 du skill. Correctif
  proposé (non appliqué) : `not isinstance(scope, str) or scope not
  in SCOPES`, idem `status`, + tests.
- **F2 — Intégrité de l'instantané (à traiter au branchement).**
  `to_json`/`from_json` ne portent ni MAC ni signature : qui peut
  écrire le fichier peut effacer les enregistrements et rouvrir le
  rejeu (prouvé §2), et un instantané vide valide est indiscernable
  d'un premier démarrage. Le prototype §3 prévoit écriture atomique
  `0o600` + fsync et « jamais repartir d'un magasin vide » : à
  compléter par une authentification (HMAC avec clé au coffre, ou
  journal append-only chaîné) et un marqueur de première
  initialisation, sinon la garantie repose uniquement sur les
  permissions du fichier.
- **F3 — Empreintes réversibles par dictionnaire (confidentialité).**
  SHA-256 à préfixe de domaine mais **sans sel ni clé** : `sub`/`sid`
  devinables se retrouvent par recalcul (prouvé §2), et le `jti`
  n'exige que 16 caractères, pas d'entropie. Si l'instantané fuit,
  il révèle qui a approuvé quoi (points n°4/26). Mitigations :
  émission `jti` CSPRNG ≥ 128 bits côté serveur (à exiger dans le
  contrat G2), et/ou empreintes HMAC avec clé locale pour `sub`/`sid`.
- **F4 — `revoke_session(until)` non borné.** Une échéance à +10 ans
  est acceptée et bloque même des assertions fraîches du `sid`.
  L'autorité est vérifiée en amont (contrat), mais un plafond
  (p. ex. `now + MAX_TTL max + skew`, renouvelable) éviterait un
  blocage durable accidentel ou abusif (point n°20). Symétriquement,
  `until < exp` des assertions émises n'est pas détectable ici :
  le contrat « `until` ≥ expiration max » reste à la charge de
  l'appelant, à tester au branchement G2b.
- **F5 — Tombstone à `iat` futur accepté**, alors que `consume`
  refuse « pas encore valide » au-delà du skew. Borné par `exp`/TTL
  et réservé à la même autorité : impact faible, aligner les deux
  chemins pour la cohérence du contrat.
- **F6 — Diagnostic tombstone.** `verify_consumed` sur un tombstone
  rend `approval_unverified`, pas `jti_revoked` : le prototype §1
  (« révoqué → refus typés distincts ») est inexact sur ce cas.
  Fail-closed, corriger le code ou la doc.
- **F7 — Cohérence d'instantané partielle.** `consumed_at < iat`,
  `revoked_at` non borné, clés JSON dupliquées (dernier gagne) sont
  acceptés. Sans gravité si F2 est traité (instantané authentifié) ;
  à resserrer si l'instantané est traité comme entrée non fiable.

Points du skill confirmés sur cette pièce : n°4 aucun secret/
identifiant clair dans instantané, `repr`, reçus ni messages
d'erreur (messages statiques vérifiés à la lecture) ; n°5 expiration
+ TTL par scope ; n°8 usage unique atomique sous verrou, brûlé
seulement après `signature_verified is True` (`store.py:142`) ;
n°9/10 révocation par même `sub` signé ou admin, jamais par
paramètre ; n°13 validation stricte (sous réserve F1/F7) ; n°20
capacité bornée sans éviction ; n°24 rejeu/conflit distincts.

## 4. Non vérifié / hors preuve

- Durabilité réelle : fsync, crash entre consommation et apply,
  contrainte UNIQUE inter-processus (le verrou est intra-processus,
  les 64 threads ne prouvent pas le multi-processus).
- Émission serveur Quantum, signature Ed25519/JWKS, step-up
  WebAuthn, liste de révocation de session G2b.
- Câblage `agent_loop`/`write_path`/`publish` : aucun code produit
  ne consomme encore ce magasin (prototype logique pure, comme
  annoncé). La garantie « approbation authentifiée » reste interdite
  à déclarer tant que G2a/G2b ne sont pas prouvés de bout en bout.
- Performance à capacité pleine (10 000 enregistrements) et taille
  d'instantané maximale : non mesurées.
