# Prototype — Inbox proof-file bornée (simulation)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/proof_inbox_sim/` (`inbox.py`, `__init__.py`,
`demo.py`, `tests/`). **Logique pure, aucun câblage produit, aucun
commit/push, aucun MCP, aucun mint** : grep vérifié, 0 référence à
`proof_inbox_sim` hors de sa zone (avant ce document). Le MCP reste la
dernière étape ; rien ici ne le touche.

## Objet

Couche d'admission *avant* le vérificateur (`approval_verifier_v2`)
quand une preuve arrive comme fichier déposé dans une inbox : borner,
valider la forme, lier au plan, expirer, anti-rejouer — puis seulement
déléguer la signature. Ce prototype **ne signe rien et ne vérifie
aucune signature** : le vérificateur est injecté, sans lui tout est
refusé. L'enveloppe est un domaine de simulation
(`yourcut.proof_inbox.sim.v1`), distinct du format produit
`yourcut.approval.v1` : une enveloppe acceptée ici n'est utilisable
nulle part ailleurs. Les seules « signatures » du dépôt de cette zone
sont un marqueur factice (64 octets zéro) dans `tests/` et `demo.py`,
accepté par un stub étiqueté TEST ONLY / SIMULATION.

Schéma exact (9 clés, aucune autre) : `v=1`, `kind`, `proof_id`,
`plan_id`, `plan_hash` (`sha256:<64 hex minuscules>`), `issued_at`,
`expires_at`, `kid`, `signature` (128 hex minuscules, forme seulement).

## Règles, dans l'ordre d'exécution

1. **Déclarations d'abord** : vérificateur injecté ET registre
   anti-rejeu déclaré (`peek(proof_id, now)` +
   `check_and_mark(proof_id, exp, now)`), sinon refus
   (`verifier_not_declared` / `replay_not_declared`) sans même parser
   des octets non fiables. Horloge injectée et liaison attendue
   validées de même (`clock_invalid`, `expected_binding_invalid`).
2. **Nom borné** : `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.proof\.json$`,
   `..` refusé, aucun séparateur de chemin.
3. **Taille avant parsing** : `bytes` exact uniquement (bytearray /
   memoryview / str refusés), 1 à 8 192 octets (aligné vérificateur
   v2), contrôlée avant tout décodage.
4. **Schéma strict** : UTF-8 strict sans BOM ni NUL, un seul `\n`
   final toléré, JSON sans clés dupliquées (`duplicate_keys`), sans
   NaN/Infinity, ensemble de clés exact, `type(v) is int` (booléen et
   flottant refusés), charsets ASCII bornés (`proof_id`/`plan_id`
   ≤ 128, `kid` ≤ 64), aucune valeur imbriquée tolérée, imbrication
   profonde et entiers géants refusés sans crash.
5. **Liaison plan+hash** : `plan_id` et `plan_hash` comparés à la
   liaison attendue en temps constant (`hmac.compare_digest`).
6. **Expiration** : `exp` exclusif (`now >= exp` refusé), TTL
   `exp - iat` ≤ 600 s, `iat` futur toléré jusqu'à +30 s de skew,
   sanity `0 < iat < exp ≤ 2100-01-01`.
7. **Anti-rejeu déclaré** : lecture du registre avant signature,
   **marquage seulement après signature valide** (un refus — liaison,
   signature, expiration — ne brûle jamais l'identifiant d'une preuve
   légitime), re-contrôle atomique au marquage (deux admissions
   concurrentes du même fichier : exactement une acceptée, prouvé par
   test à barrière). `BoundedReplayRegistry` de simulation : capacité
   bornée (défaut 1 024, max 10 000), plein d'entrées non expirées =
   refus `replay_store_full`, **jamais d'éviction** qui rouvrirait une
   fenêtre de rejeu ; purge paresseuse des entrées expirées (un
   `proof_id` redevient utilisable après expiration de la première
   preuve, jamais avant). Registre défectueux (exception, retour non
   booléen) = refus `replay_store_unavailable`.
8. **Signature déléguée** : vérificateur injecté appelé sur les
   octets canoniques déterministes (domaine sim + JSON trié hors
   signature), la signature hex et le `kid`. Seul `True` exact
   accepte ; valeur « truthy » ou exception = `signature_unverified`.
9. **Lot borné** (`intake_batch`) : ≤ 32 entrées et ≤ 64 Kio totaux,
   pré-contrôlés avant tout traitement (lot trop grand = refus global,
   rien de marqué ni brûlé) ; nom dupliqué dans le lot refusé dès la
   2ᵉ occurrence ; même preuve sous deux noms = rejeu à la 2ᵉ.

**Aucun secret journalisé** : aucun `logging` dans le module (grep) ;
`IntakeResult.log_line()`/`repr` ne portent que code statique, taille
et empreintes SHA-256 tronquées (12 hex) du `proof_id` et du nom —
jamais les octets bruts, la signature, les valeurs de champs ni le nom
en clair (prouvé par test avec un secret planté en champ extra et dans
une exception de vérificateur/registre). Le code détaillé est interne ;
`public_code` écrase tout refus en `refused` (pas d'oracle pour
l'émetteur du fichier). Toute anomalie = refus codé, jamais
d'exception propagée depuis `intake`/`intake_batch`.

## Démo

```
$ python3 -m yourcut.catalogue.proof_inbox_sim.demo
valide (sim)           public=accepted proof_inbox code=accepted size=394 proof=1dee6e3ec67d name=f87dee25d0de
rejeu même fichier     public=refused  proof_inbox code=replay size=394 proof=1dee6e3ec67d name=f87dee25d0de
expirée                public=refused  proof_inbox code=expired size=394 proof=b97db4a9f432 name=b3f19ec8800f
trop grosse            public=refused  proof_inbox code=too_large size=8193 proof=- name=14e3a26f297f
```

## Preuves (exécution réelle, 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.proof_inbox_sim.tests.test_proof_inbox_sim
Ran 44 tests in 0.032s
OK
```

Couverture : acceptation + marquage, déclarations absentes, horloge et
liaison attendue invalides, noms (traversée, longueur), non-bytes,
vide, sur-taille avant parsing, BOM/UTF-8/NUL, JSON invalide, clés
dupliquées, NaN, clés extra/manquantes, types stricts et formats
(15 cas), imbrication profonde, entiers 4 000/5 000 chiffres, liaison
plan/hash, non-brûlage sur refus, bornes expiration/skew/TTL exactes,
rejeu, signature fausse/non-`True`/exception, registre plein sans
éviction, purge après expiration, réutilisation d'id après expiration,
concurrence même preuve, lot (rejeu, nom dupliqué, trop d'entrées,
trop d'octets, rien de marqué), secret absent de toutes les surfaces,
`public_code` uniforme.

Audit sécurité (skill vibe-coding, points pertinents) : entrées
validées côté admission avec types/longueurs/formats (13), uploads
type/taille bornés avant parsing (15), aucun secret en log/erreur (4),
anti-rejeu et expiration fail-closed (5/8 par analogie), erreurs
génériques en surface externe (21). Points réseau/auth/paiement/base
de données : non applicables à cette logique pure, non vérifiés ici.

Passe critique : un premier défaut trouvé et corrigé — `peek` ne
purgeait pas les entrées expirées, bloquant la réutilisation d'un
`proof_id` après expiration de façon incohérente (dépendante d'un
marquage tiers) ; `peek(proof_id, now)` purge désormais, testé. Un
échec de test initial venait du helper de test (`None` confondu avec
l'enveloppe par défaut), corrigé côté test.

## Limites assumées / non vérifié

- **Aucune cryptographie** : forme de signature seulement ; le vrai
  vérificateur (Ed25519/JWKS de `approval_verifier_v2`), son encodage
  réel (base64url côté produit vs hex ici) et le format réel de
  `plan_hash` (opaque côté produit vs `sha256:` exigé ici) restent à
  aligner à l'intégration — décisions à confirmer, pas tranchées ici.
- **Aucun système de fichiers** : l'appelant futur doit borner la
  lecture elle-même (jamais lire un fichier inbox sans limite),
  gérer symlinks/TOCTOU, permissions, quarantaine/déplacement après
  refus, fsync. Rien de tout cela n'est simulé ni prouvé.
- **Registre en mémoire** : un redémarrage perd l'anti-rejeu ; le
  produit devra brancher un magasin persistant déclaré (type
  `jti_store`), ce prototype ne le remplace pas.
- **Horloge injectée** : produit = horloge de confiance à définir ;
  le skew de 30 s est une constante de simulation.
- Liaison/expiration contrôlées avant signature : les codes détaillés
  sont internes, la surface externe doit rester `refused` générique.
- Empreintes tronquées corrélables entre logs (par conception, pour
  le diagnostic) ; ce ne sont pas des secrets mais pas anonymes.
- Non vérifié : intégration produit, appareil réel, performance sous
  charge, comportement avec le vrai format de preuve — hors zone et
  hors périmètre de cette simulation.
