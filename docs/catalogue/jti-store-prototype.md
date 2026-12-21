# Prototype — Magasin `jti` d'approbation durable (logique pure)

Zone exclusive de cette proposition : ce document +
`yourcut/catalogue/jti_store/` (logique pure + tests). **Aucun code
produit modifié, aucun commit** : `yourcut/mcp`, `yourcut/export`
et le journal restent aux équipes actives ; ce qui suit est le
contrat du magasin à brancher par elles.

Sources : `docs/catalogue/p0-approbation-auth.md` (§2.3 claims,
§2.4 usage unique/expiration/révocation, §4 branchement),
l'oracle `yourcut/catalogue/p0_approbation/approval.py`
(`NonceStore` mémoire, scopes, TTL, skew), le plan d'intégration
G2 (`integration-g-securite.md` §4, lot « magasin `jti` durable »)
et les patrons de la boucle agent (`yourcut/mcp/agent_loop.py` :
verrou inter-processus par racine, écriture atomique `0o600` +
fsync, plafond anti-DoS, conflit d'idempotence typé, re-vérification
à l'exécution).

## 1. Ce que le prototype modélise

`JtiStore` (`store.py`, ~17 tests verts, commande ci-dessous) :

| Exigence P0 / plan | Modèle pur livré |
|---|---|
| `jti` usage unique, consommation atomique **avant** apply/publish (§2.2.4) | `consume()` : vérifier-et-insérer en une opération sous verrou ; 64 présentations concurrentes du même `jti` → exactement 1 succès, 63 `approval_replay` |
| Brûlé seulement après signature valide (§2.4) | `signature_verified is True` exigé (un truthy ne suffit pas) ; sinon `approval_unverified` **sans mutation** — une copie corrompue ne brûle pas le `jti` légitime |
| Expiration courte, TTL ≤ 600 s write / 300 s publish, skew ≤ 30 s (§2.3) | Plafonds par scope repris de l'oracle ; expirée → `approval_expired` sans enregistrement (anti-pollution) ; purge seulement après `exp + skew`, donc jamais de rejeu rouvert par la purge |
| Révocation même `sub` ou admin, jamais par paramètre (§2.4, défaut n°5) | `revoke()` : autre `sub` → `approval_refused` sans mutation ; idempotente pour la même autorité ; tombstone pré-consommation borné par `exp` (liaison complète exigée, sinon refus) |
| Session révoquée ⇒ assertions du `sid` refusées, vérifiée à l'exécution (§2.4) | `revoke_session(sid, until)` bloque `consume()` **et** `verify_consumed()` ; échéance seulement extensible |
| Re-vérification expiration + liaison à l'exécution (§2.2.5) | `verify_consumed(jti, binding, now)` : jamais consommé / autre liaison / révoqué / session révoquée / expiré → refus typés distincts |
| Refus rejeu **et** conflit | Même `jti` + même liaison = `approval_replay` ; même `jti` + autre liaison/`sub`/`sid`/scope/`iat`/`exp` = `jti_conflict` (assertion mutée ou réutilisée — l'équivalent `idempotency_conflict` de la boucle agent) |
| Journal sans jeton ni signature, `sid` en empreinte (§2.4) | Sérialisation **sans secret ni identifiant en clair** : empreintes SHA-256 à préfixe de domaine (`jti`, `sub`, `sid`, liaison plan/hash/projet/outil/niveau/acteur) + scope/statut/horodatages seulement. Test canari : aucun identifiant ne fuit dans l'instantané ni le `repr` |
| Durable et partagé, survit au redémarrage (§2.4, G2) | **Modélisé** par `to_json()`/`from_json()` déterministes : après « redémarrage », rejeu toujours refusé, révocations conservées. Chargement strict fail-closed : champ inconnu (signature/jeton…), doublon, `bool` ≠ `int`, incohérence → `jti_store_corrupt`, aucun état partiel |
| Anti-DoS (patron `_MAX_PENDING_REQUESTS` de la boucle agent) | Capacité bornée (défaut 10 000) : plein de non-expirés → `jti_store_full`, **jamais d'éviction** d'un `jti` encore présentable |

Codes d'erreur stables, sans secret : `approval_replay`,
`jti_conflict`, `jti_revoked`, `session_revoked`,
`approval_expired`, `approval_unverified`, `approval_refused`,
`jti_store_full`, `jti_store_corrupt`, `invalid_argument`
(alignés sur l'oracle P0 et la boucle agent).

Points de l'audit sécurité (skill `vibe-coding-security-audit`)
touchés par ce prototype : n°4 (aucun secret dans journal/logs —
ici, aucun dans l'instantané), n°5 (expiration), n°8 (jeton à
usage unique), n°9/10 (autorisation de révocation par ressource),
n°13 (validation stricte des entrées et de l'instantané),
n°20 (plafond anti-abus), n°24 (idempotence/rejeu). Les autres
points (HTTPS, headers, RLS…) sont hors de cette pièce.

## 2. Contrat d'appel (ordre obligatoire)

1. Vérifier l'assertion complète avec l'oracle P0 (signature
   Ed25519/JWKS, liaison au challenge, step-up) — le magasin ne
   vérifie **pas** la signature, il exige la preuve d'ordre
   (`signature_verified=True`).
2. `consume(jti, scope, binding=binding_fingerprint(...), sub,
   sid, iat, exp, now, signature_verified=True)` — avant
   apply/publish, dans la même transaction/verrou que l'écriture
   durable (voir §3).
3. À l'exécution, `verify_consumed(...)` avant d'appliquer.
4. Révocation : assertion signée `decision=revoke` vérifiée en
   amont, puis `revoke(..., revoker_sub=<sub signé>, is_admin=<claim
   admin signé>)`. Ces deux valeurs ne doivent **jamais** venir
   d'un paramètre déclaratif de l'agent.

## 3. Branchement production demandé (hors zone ici)

| Modèle pur | Équivalent production |
|---|---|
| Verrou thread + dict | Contrainte UNIQUE sur l'empreinte `jti` (base) ou journal append-only sous le verrou inter-processus existant (`file_lock`, boucle agent) — partagé entre processus, pas par processus |
| `to_json`/`from_json` | Écriture atomique `0o600` + fsync (patron `_atomic_write_json`) **avant** apply/publish ; relecture stricte au démarrage, instantané corrompu = chemin fermé fail-closed, jamais repartir d'un magasin vide |
| Crash entre consommation et apply | Le `jti` reste brûlé (c'est le but) ; l'opération se relance avec une **nouvelle** approbation, pas un rejeu — à documenter dans le message utilisateur |
| Un seul magasin | Write_path et publish partagent le même magasin (synthèse P0/P1 : « un `jti` durable unique, pas quatre registres ») ; le scope dans la liaison empêche le cross-scope |
| `revoke_session` local | Alimenté par la liste de révocation courte du serveur Quantum (G2b), `until` ≥ expiration max des assertions du `sid` |

## 4. Preuve et limites

```
python3 -m unittest yourcut.catalogue.jti_store.test_store
# Ran 17 tests ... OK (2026-12-21)
```

Non prouvé ici, à ne pas déclarer : durabilité réelle (fsync,
crash, inter-processus), émission serveur Quantum/Ed25519/JWKS,
step-up WebAuthn, câblage `agent_loop`/`write_path`/`publish`.
Le prototype prouve la **logique** (usage unique, expiration,
révocation, rejeu/conflit, sérialisation sans secret) ; la
garantie « approbation authentifiée » reste interdite tant que
G2a/G2b ne sont pas prouvés de bout en bout.
