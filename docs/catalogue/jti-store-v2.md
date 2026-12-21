# Prototype — Magasin `jti` v2 durable (corrections QA F1–F7)

Zone exclusive : ce document + `yourcut/catalogue/jti_store_v2/`
(`store.py`, `durable.py`, `test_store.py`, `test_durable.py`,
`__init__.py`). **Aucun câblage, aucun commit** : rien dans le code
produit n'importe ce prototype ; v1 (`jti_store/`) est inchangé.
Sources : `docs/catalogue/qa-jti-store.md` (constats F1–F7, reproduits
avant correction), `docs/catalogue/jti-store-prototype.md`,
l'oracle `p0_approbation` (scopes, TTL 600/300 s, skew 30 s repris
tels quels). Méthode : `root-cause-debugger` — reproduction des
sondes QA contre v1, correction à la racine, non-régression nommée
par constat.

## 1. Corrections par constat

| Constat QA | Cause racine | Correction v2 | Preuve |
|---|---|---|---|
| F1 `TypeError` non hashable (`scope=[]`, instantané `scope/status=[]`) | `x not in frozenset` sans contrôle de type | `isinstance(..., str)` avant toute appartenance, partout (scope, statut, liaison, `is_admin`, chemin, clé…) ; refus typés `invalid_argument` / `jti_store_corrupt` | `test_f1_*` (2 tests) + sondes |
| F2 instantané sans MAC, effacement rouvre le rejeu | sérialisation non authentifiée, vide = premier démarrage | MAC HMAC-SHA256 sur l'instantané canonique, `key_id` dérivé, `generation` monotone ; `create()` explicite refuse l'existant, `open()` refuse l'absent (`jti_store_missing`) ; rollback authentique refusé si `min_generation` fourni (`jti_store_rollback`) | `test_f2_*`, `test_creation_*`, `test_fichier_altere_*`, `test_rollback_*` |
| F3 empreintes SHA-256 non salées, `jti` sans entropie | empreinte recalculable par dictionnaire | empreintes **HMAC-SHA256 sous clé injectée** (≥ 32 octets, sous-clés séparées empreintes/MAC/key_id, clé maître non conservée, jamais sérialisée) ; `jti` ≥ 22 car. et ≥ 8 caractères distincts (jeton CSPRNG ≥ 128 bits) | `test_f3_*`, `test_cle_injectee_*` |
| F4 `revoke_session(until)` non borné (+10 ans) | aucune borne | `until <= now + plafond` (défaut 630 s = TTL max + skew, configurable ≤ 86 400 s), renouvelable par extensions bornées ; fenêtre aussi contrôlée au chargement | `test_f4_*` |
| F5 tombstone à `iat` futur accepté | pas de contrôle « pas encore valide » sur ce chemin | aligné sur `consume` : `iat > now + skew` → `approval_unverified` | `test_f5_*` |
| F6 `verify_consumed` tombstone → `approval_unverified` | `consumed_at is None` testé avant le statut | ordre : inconnu → conflit de liaison → **`jti_revoked`** (tombstone inclus) → session → expiré | `test_f6_*` |
| F7 cohérence partielle (`consumed_at << iat`, clés JSON dupliquées…) | bornes absentes au chargement | clés dupliquées refusées à tous niveaux, `consumed_at ∈ [iat-skew, exp)`, `revoked_at ∈ [iat-skew, exp+skew]` et `>= consumed_at`, sessions bornées, epoch bornés, génération bornée ; mutations clampées pour toujours produire un instantané rechargeable (horloge qui recule) | `test_f7_*`, `test_horloge_*` |

Logique v1 conservée : usage unique atomique, brûlé seulement après
`signature_verified is True`, rejeu/conflit/révoqué distincts,
expiration + purge après `exp+skew`, capacité fail-closed sans
éviction, révocation même `sub`/admin, aucun identifiant en clair
(canaris). Codes ajoutés : `jti_store_integrity`,
`jti_store_key_mismatch`, `jti_store_rollback`, `jti_store_missing`,
`jti_store_exists`, `jti_store_permissions`, `jti_store_io`.

## 2. Durabilité fichier (`durable.py`)

- Écriture **atomique + fsync** : temporaire même répertoire `0o600`,
  fsync fichier, `os.replace`, fsync répertoire ; `consume()` n'est
  acquitté qu'après durabilité (relecture par nouvelle instance dans
  les tests = redémarrage simulé).
- **Verrou inter-processus** `flock` sur `<fichier>.lock` pendant
  relecture → mutation → écriture : chaque mutation relit le disque,
  donc révocations d'un autre processus vues et double consommation
  impossible entre processus.
- Fail-closed : lien symbolique, permissions > `0o600`, propriétaire
  différent, fichier absent/vide/tronqué/altéré → refus typé, fichier
  intact. Temporaire orphelin (crash pendant écriture) ignoré.
- Un refus métier ayant purgé des expirés persiste la purge avant de
  lever. Échec d'écriture après remplacement : `jti` possiblement
  brûlé sur disque avec erreur `jti_store_io` — direction sûre,
  nouvelle approbation requise.
- Concurrence prouvée : 64 threads → 1 succès / 63 rejeux ; **8
  processus réels** (fork, tmp) → 1 succès / 7 `approval_replay`.

## 3. Contrat d'appel (inchangé, plus la clé)

1. Clé injectée depuis le coffre (≥ 32 octets) ; premier démarrage
   par `DurableJtiStore.create(path, key)`, ensuite `open(path, key,
   min_generation=<génération persistée ailleurs si disponible>)`.
2. Vérifier l'assertion complète en amont (signature, liaison,
   step-up), calculer `store.binding_fingerprint(...)`, puis
   `consume(..., signature_verified=True)` avant apply/publish.
3. `verify_consumed(...)` à l'exécution ; révocations depuis
   l'assertion signée vérifiée, jamais un paramètre déclaratif.
4. Rotation de clé = nouveau magasin : empreintes incomparables entre
   clés, `key_id` rend l'erreur explicite. Pas de migration v1→v2
   (les enregistrements v1 expirent en ≤ 630 s : basculer à froid).

## 4. Preuve (sorties exactes, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.jti_store_v2.test_store \
      yourcut.catalogue.jti_store_v2.test_durable
Ran 28 tests in 1.284s — OK     (18 logique + 10 durabilité tmp)
$ python3 -m unittest yourcut.catalogue.jti_store.test_store
Ran 17 tests — OK               (v1 inchangé)
```

Sondes adversariales QA rejouées contre v2 : F1 `invalid_argument` /
`jti_store_corrupt`, F2 vide forgé `jti_store_integrity`, F3
dictionnaire non retrouvé, entropie nulle refusée, F4 +10 ans refusé,
F5 `approval_unverified`, F6 `jti_revoked`, F7 `jti_store_corrupt`
(×2) — aucun `TypeError`, aucun secret réel (clé de test publique).

## 5. Non prouvé / limites

- Câblage production (`agent_loop`/`write_path`/`publish`), émission
  serveur du `jti` CSPRNG, signature Ed25519/JWKS, step-up, liste de
  révocation G2b : hors prototype, comme v1.
- Rollback vers un ancien instantané **authentique** indétectable sans
  ancre externe de génération ; qui peut écrire le répertoire peut
  supprimer le fichier (détecté `jti_store_missing`, pas empêché).
- POSIX uniquement (`flock`, permissions) ; crash réel (coupure
  électrique) non simulé — fsync exercé, pas la panne matérielle.
- Performance à capacité pleine (10 000) non mesurée ; chaque mutation
  réécrit l'instantané entier (acceptable à cette échelle, à mesurer
  au branchement).
