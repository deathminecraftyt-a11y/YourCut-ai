# Prototype — Statut `burned` distinct du magasin `jti`

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/jti_burned_status/`
(`store.py`, `test_store.py`, `__init__.py`) + ce fichier. **Logique
pure, aucun câblage, aucun commit/push** : rien dans le code produit
n'importe ce prototype (grep hors zone : 0 occurrence). Sources :
`approval-verifier-v2.md` (écart burn documenté), `jti-store-v2.md`
(F1–F7). Méthode : `root-cause-debugger` — reproduction avant
correction, non-régression nommée par garantie.

## Cause racine reproduite (avant correction)

Contre `jti_store_v2` tel quel, sondes exécutées le 2026-12-21 :

- `hasattr(store, "burn")` = `False` ; le burn du vérificateur v2
  retombe sur un tombstone `revoke`, statut `revoked` indistinct
  d'une révocation, sans raison.
- Un instantané portant `status="burned"` est refusé
  `jti_store_corrupt` : le statut n'existe pas.
- `revoke` après consommation **mute** `consumed` → `revoked` : le
  chemin de burn actuel peut réécrire l'historique d'une preuve
  consommée, alors qu'un burn doit le refuser sans mutation.
- Déjà corrigé en v2 (F6) et conservé : tombstone →
  `verify_consumed` et re-consume rendent `jti_revoked`.

## Sémantique du statut `burned`

Statuts : `consumed` | `revoked` | `burned`. Un `burned` est
terminal et **jamais consommé** (`consumed_at`/`revoked_at` nuls,
`burned_at` + `burn_reason` posés) ; un instantané `burned` avec
`consumed_at` est `jti_store_corrupt`, jamais « réparé ».

`burn(jti, *, scope, binding, sub, sid, iat, exp, now,
signature_verified, reason)` — signature du contrat vérificateur v2,
raisons `superseded` (supplantée) / `rejected` (rejetée) / `revoked`
(révoquée avant consommation) / `expired_replaced`. Rien ne brûle
sans `signature_verified is True` : une présentation non
authentifiée ne grille pas la preuve d'autrui et ne mute rien.

| Situation | Résultat | Mutation |
|---|---|---|
| `jti` inconnu, fenêtre valide | reçu `burned` | création |
| `expired_replaced`, `exp < now ≤ exp+skew` | reçu `burned` | création |
| `now > exp+skew`, inconnu | `approval_expired` | aucune |
| déjà `burned`, même assertion | reçu existant `already=True`, 1ʳᵉ raison/`burned_at` conservés (aussi magasin plein, après `exp` non purgé) | **aucune** |
| tombstone `revoked` jamais consommé, même assertion | converti `burned`, `burned_at` = instant terminal d'origine | conversion |
| déjà consommé (même révoqué ensuite) | `approval_already_consumed` | **aucune** (instantané et génération identiques, prouvé par égalité de dict) |
| autre liaison/identité/expiration | `jti_conflict` | aucune |
| raison/scope/types invalides (liste, bool…) | `invalid_argument`, jamais `TypeError` | aucune |
| magasin plein, nouveau `jti` | `jti_store_full`, aucune éviction | aucune |

Non-exécutabilité, des deux côtés, tant que l'enregistrement vit
(jusqu'à purge à `exp+skew` inclus) :

- `verify_consumed` sur `burned` → `jti_revoked` (ordre : inconnu →
  conflit de liaison → `burned`/`revoked` → session → expiré) ;
  jamais `approval_unverified`, qui reste réservé à l'inconnu.
- Re-présentation en `consume` à l'identique → `jti_revoked` ;
  liaison différente → `jti_conflict` d'abord. Précédences v2
  conservées : session révoquée ou assertion expirée peuvent
  précéder ce diagnostic en `consume` — dans tous les cas refus,
  jamais exécutable.
- `revoke` après burn préserve le burn (reçu `burned`,
  `already=True`, autorité même `sub`/admin toujours exigée) ;
  session révoquée n'empêche pas d'enregistrer un burn (acte
  défensif, pas une exécution).
- Course burn/consume concurrents : un seul gagnant (consommé et
  burns refusés, ou brûlé et consumes en `jti_revoked`) ; burns
  concurrents : un créateur, les autres idempotents.

Parité v2 du reste : usage unique, TTL 600/300 s par scope, skew
30 s, capacité fail-closed, sessions révocables bornées, empreintes
HMAC sous clé injectée, instantané authentifié MAC, canaris absents
de l'instantané. Duplication assumée en zone exclusive : le module
n'importe aucun autre prototype.

## Migration tombstone v2 → v3

Instantané v3 (`v=3`, champs `burned_at`/`burn_reason` en plus).
`BurnedJtiStore.migrate_v2_dict/json(data, key=...)` migre
explicitement un instantané `jti_store_v2` authentifié ; `from_dict`
refuse un v2 et `migrate_v2_dict` refuse un v3 (`jti_store_corrupt`)
— aucune conversion silencieuse. MAC v2 vérifié avant conversion,
`key_id`/empreintes inchangés (même dérivation de clé, à dessein :
sans cela la migration rouvrirait le rejeu ou exigerait une bascule
à froid).

- Tombstone `revoked` + `consumed_at=None` → `burned`,
  `burned_at=revoked_at` d'origine, `burn_reason="revoked"` (v2 ne
  distinguait pas burn-par-revoke et révocation pré-consommation :
  étiquette prudente, sécurité identique, audit d'origine perdu —
  c'est le prix du format v2, à assumer au câblage).
- Consommés et révoqués après consommation : inchangés (un burn
  ultérieur sur eux reste `approval_already_consumed` sans mutation).
- Génération +1 si au moins une conversion, sinon préservée ;
  `min_generation` refuse le rollback authentique comme en v2 ;
  entrée non mutée, aucun état partiel en cas de refus
  (`jti_store_integrity`/`jti_store_key_mismatch`/
  `jti_store_rollback`/`jti_store_corrupt`).

## Preuves (2026-12-21, cette machine)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jti_burned_status.test_store
# Ran 25 tests in 0.298s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.jti_burned_status.test_store \
  yourcut.catalogue.jti_store_v2.test_store \
  yourcut.catalogue.jti_store_v2.test_durable \
  yourcut.catalogue.jti_store.test_store
# Ran 70 tests in 1.208s — OK (25 + 18 + 10 + 17, adjacents intacts)
```

Tests nommés par garantie : chaque raison non exécutable des deux
côtés, idempotence (même/autre raison, expiré, magasin plein) par
égalité d'instantané, refus après consommation et après révocation
post-consommation sans mutation, conversion de tombstone, migration
depuis un **vrai** instantané `JtiStoreV2` (consommé + révoqué
après consommation + tombstone), refus de migration explicites,
concurrence burn/consume et burns, purge à l'horizon, canaris.
Garde grep : `jti_burned_status|BurnedJtiStore` dans `yourcut/` hors
zone = 0 occurrence (aucun câblage).

## Non vérifié / à trancher au câblage

- **Durabilité** : logique pure seulement ; le pendant fichier
  (`durable.py` v2 : fsync, flock, relecture) n'est pas porté ici.
  Au câblage, l'écrire sur ce contrat ou fusionner dans `jti_store_v2`.
- **Code `approval_already_consumed`** : nouveau côté magasin ; le
  vérificateur v2 le produit déjà lui-même avant d'appeler `burn`,
  mais ne le préserve pas s'il vient du magasin (course
  consume-entre-contrôle-et-burn → rabattu `jti_store_unavailable`).
  Ajouter le code à ses codes préservés au câblage.
- **Format d'empreinte de liaison** : aligné `jti_store_v2`
  (`hmac-sha256:`), alors que le vérificateur v2 calcule encore
  l'empreinte v1 (`sha256:`) — divergence préexistante entre
  prototypes, non tranchée ici ; à aligner avant tout branchement
  vérificateur ↔ magasin v2/v3.
- Raisons migrées étiquetées `revoked` (voir ci-dessus) ; rollback
  authentique sans ancre externe de génération, comme v2 ;
  performance à capacité pleine non mesurée.

## Verdict

Prototype prêt comme base du statut `burned` : supplantée/rejetée/
révoquée non exécutable (`jti_revoked` des deux côtés), idempotent
sans mutation, refus après consommation sans mutation, migration
tombstone prouvée depuis v2. Ne pas en déduire : magasin durable,
ni autorisation de câbler.
