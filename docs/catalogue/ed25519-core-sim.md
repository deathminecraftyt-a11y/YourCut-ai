# Prototype `ed25519_core_sim` — extraction core Ed25519 simulée (verify-only)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/ed25519_core_sim/`
+ ce fichier. **Aucun code produit modifié, aucun câblage, aucun mint
hors tests, aucun commit/push.**

Sources : `plan-corrections-qa-a1.md` porte **G3** (extraction consent,
garde élargie, contrat de types, vecteurs `x=0`/ordres 2/4/8),
`approval-verifier-v2.md` (sous-groupe `[L]P`, `A` validé à `parse_jwks`),
code actuel `yourcut/engines/voice/consent.py`. Méthode
root-cause-debugger : reproduction des défauts d'abord, cause racine,
correction dans le sim, preuve par tests.

## Reproduction (2026-12-21, arbre actuel, lecture seule)

```text
consent._ed25519_verify(None, msg, sig)     -> TypeError: object of type 'NoneType' has no len()
consent._ed25519_verify(pub, None, sig)     -> TypeError: can't concat NoneType to bytes
consent._ed25519_verify(pub, "texte", sig)  -> TypeError: can't concat str to bytes
consent._ed25519_verify(pub, msg, memoryview(sig))
                                            -> TypeError: unsupported operand type(s) for +:
                                               'memoryview' and 'bytes'
consent._ed25519_verify(memoryview(pub), memoryview(msg), sig) -> True   (accepté, incohérent)
consent._decode_point(y=1,   signe=1)       -> OK, X = q (point « identité » non canonique accepté)
consent._decode_point(y=q-1, signe=1)       -> OK, X = q (idem ordre 2)
consent.ed25519_public_key(list(range(32))) -> clé dérivée en silence (bytes(liste))
consent.ed25519_public_key(123)             -> ValueError (bytes(123) = 123 octets nuls, longueur)
```

Causes racines :

1. **Types** : `_ed25519_verify` commence par `len(public)`/`len(signature)`
   sans garde de type, et concatène `message` dans le hash sans contrôle.
   Le résultat dépend du chemin : `message=None` rend `False` si la clé
   est small-order (refus avant hash) mais lève avec une clé valide.
2. **`x=0`** : `_decode_point` teste `x == 0 and sign` **après**
   `if x & 1 != sign: x = _Q - x`. Pour `x=0, signe=1`, le retournement
   donne `x = _Q`, le test est mort. Seuls le small-order `[8]P` et
   (absent chez consent) le ré-encodage rattrapent — exactement le
   « dépendre des filets » que G3 demande de corriger à l'extraction.
3. **Ordre mixte** : `_is_small_order` = `[8]P == identité` laisse passer
   `A_valide + torsion` (prouvé dans les tests : `[8]P != identité`,
   `[L]P != identité`).

## Ce que simule le prototype

`core.py` simule le futur `yourcut/core/ed25519.py` en **verify-only** :

| API | Contrat |
|---|---|
| `ed25519_verify(public_key, message, signature) -> bool` | Ne lève **jamais**. `False` sur toute entrée malformée, types compris. Clé brute revalidée (canonique + sous-groupe) à chaque appel. |
| `Ed25519PublicKey.parse(data) -> Ed25519PublicKey \| None` | Valide une fois (canonique + `[L]P`, non-identité) pour le cache JWKS ; `.raw` = encodage canonique ; `.verify(message, signature)` même contrat False-sans-lever, `R` revalidé à chaque appel. Construction directe refusée (jeton privé), objet immuable. |
| `ed25519_validate_public_key(data) -> bool` | Défense en profondeur à la réception (`parse_jwks` refuse identité/small-order dès l'entrée, P1-a/G3). Ne lève jamais. |

**Contrat de types** (liste blanche, pas de duck-typing) : acceptés
`bytes` (sous-classes copiées), `bytearray` (snapshot : mutation
ultérieure sans effet), `memoryview` 1-D orientée octet
(`B`/`b`/`c`/défaut) — aux trois positions, uniformément. Refusés :
`None`, `str`, `int`/`bool`/`float`, `list`/`tuple`/`dict`, `array`,
objets à `__bytes__`/`__len__`, memoryview multi-dimension ou
non-octet. Longueurs : clé 32, signature 64, message quelconque
(borner le message est le rôle de l'appelant, ex. preuve ≤ 8 Kio côté
vérificateur). Divergence assumée vs `approval_verifier_v2` : le sim
accepte `memoryview` partout (consent l'acceptait déjà pour clé/message ;
seule la signature plantait) — test différentiel explicite, à trancher
au câblage si l'on préfère aligner v2 sur le sim ou l'inverse.

**Points** : décodeur canonique `y < P`, `x == 0` + signe refusé
**avant** retournement, ré-encodage comparé aux octets reçus ; `A` et
`R` dans le sous-groupe d'ordre premier (non-identité + `[L]P ==
identité`) : ordres 1/2/4/8 et ordre mixte refusés des deux côtés.
`S < L` contrôlé avant le `[L]R` (anti-CPU). Équation cofactorless
RFC 8032 `[S]B == R + [k]A`, plus stricte que ZIP215 (signature
ZIP215-valide à point hors sous-groupe refusée — voulu, émetteur de
confiance ; résiduel G3 inchangé, pas une preuve formelle).

**Aucun mint dans le core** : ni `sign`, ni dérivation depuis une seed.
Le contrat G3 « `sign`/`public_key` lèvent sur seed invalide » est
simulé dans `tests/fixtures_test_only.py` (TEST ONLY, seeds publiques
étiquetées) : `TypeError` si seed/message non bytes-like (une `list`
n'est plus convertie en silence), `ValueError` si seed ≠ 32 octets.
Décision d'extraction réelle à prendre par le coordinateur : le
signataire consentement (`sign_consent`, `ed25519_public_key` exporté
par `engines/voice/__init__.py`) doit vivre dans un module séparé que
le MCP n'importe pas, pour que la garde G3 (`ed25519_sign`/
`_scalarmult`/`_B` = 0 dans `yourcut/mcp/` production) reste vraie par
construction et pas seulement par grep. Attention convention : le sim
et v2 utilisent les coordonnées étendues `(X, Y, Z, T)`, consent
`(X, Y, T, Z)` — ne jamais mélanger lors de l'extraction.

## Preuves (2026-12-21, cette machine, Python 3.12.3)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.ed25519_core_sim.tests.test_ed25519_core_sim
# Ran 21 tests in 2.372s — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.ed25519_core_sim.tests.test_ed25519_core_sim \
  yourcut.catalogue.approval_verifier_v2.tests.test_verifier_v2 \
  yourcut.engines.voice.tests.test_consent_signature
# Ran 80 tests in 8.769s — OK  (21 sim + 41 v2 + 18 consent, adjacents intacts)
```

- **RFC 8032 §7.1 TEST 1/2/3** : vérifiés ; le signataire TEST ONLY
  reproduit pk et signature publiés (fixture ancrée, pas auto-cohérente).
  Bit-flips R/S, mauvaise clé, mauvais message refusés.
- **`x=0`** : `y=1`/`y=q-1`, signe 0 décode (canonique) mais refusé au
  sous-groupe ; signe 1 ne décode pas — preuve que le contrôle du
  décodeur lui-même fonctionne, pas seulement le filet small-order.
  Refusés comme `A` et comme `R`.
- **Ordres 2/4/8** : représentants construits par propriété
  (`[L]Q` → torsion, ordre exact classé par `[2]`/`[4]`/`[8]`), pas
  recopiés d'une liste noire ; refusés comme `A` et comme `R`, identité
  incluse, forgery identité `R=identité, S=0` (équation satisfaite)
  refusée. Ordre mixte (clé valide + torsion 2/4/8) refusé comme `A`,
  mixte 8 refusé comme `R`.
- **Types** : 10 types malformés × 3 positions + `__bytes__` prétendant,
  memoryview non-octet/multi-dim, longueurs fausses : `False`/`None`
  partout, aucune exception. Bytes-like acceptés aux 3 positions.
- **Canonique** : `y >= P`, point hors courbe, `S ∈ {L, L+1, S+L,
  2^255-1}` refusés.
- **Différentiel v2** : 12 cas identiques à
  `approval_verifier_v2.ed25519_verify` ; seule divergence `memoryview`
  (ci-dessus), assertée explicitement.
- **Tripwire consent** : un test assert les défauts produit actuels
  (`TypeError` sur `None`, décodage `x=0`/signe=1) ; il échouera quand
  A1.1 branchera le core — signal de retirer le sim.
- **Gardes grep** : `sign_test_only|public_key_test_only|TEST_SEED|
  ATTACKER_SEED` dans `ed25519_core_sim/` hors `tests/` = **0** (le mot
  « mint » n'apparaît qu'en docstring) ; `ed25519_core_sim` référencé
  dans `yourcut/` hors sa zone = **0** (aucun câblage produit).
- **Performance** (même machine partagée, médiane de 5 lots de 50,
  lots bruités) : `ed25519_verify` octets bruts **≈ 64 ms/verify**
  (revalide `A`), `Ed25519PublicKey.verify` **≈ 44 ms/verify** (`A`
  caché) — le cache JWKS économise un `[L]A` par appel, cohérent avec
  la mesure v2.

## Recette d'extraction réelle (A1.1, hors zone ici)

1. Déplacer `core.py` en `yourcut/core/ed25519.py` (verify-only),
   `approval_verifier_v2` et le futur vérificateur production importent
   `Ed25519PublicKey`/`ed25519_verify` au lieu de leur copie locale.
2. `consent.py` importe `ed25519_verify` du core ; son signataire part
   dans un module signer séparé non importé par le MCP ; trancher le
   sort de l'export public `ed25519_public_key` (compatibilité).
3. Garde G3 élargie : `grep -rn "ed25519_sign\|_scalarmult\|_B\b"
   yourcut/mcp/ --include='*.py' | grep -v '/tests/'` attendu 0, avec
   baseline avant A1.1 (P1-b).
4. Retirer ce sim et son tripwire une fois le core branché et les
   suites consent/vérificateur vertes sur le core.

## Non vérifié / hors périmètre

- Aucun câblage produit : consent, MCP et vérificateur production
  utilisent toujours leurs copies actuelles, défauts inclus.
- Timing du scalarmult Python (données publiques, risque faible),
  fuzzing du décodeur, ZIP215 formel, performance sous charge réelle
  et sur appareil : non mesurés ici.
- Le choix `memoryview` accepté et l'objet `Ed25519PublicKey` sont des
  propositions du sim ; le coordinateur peut les rabattre sur le
  contrat v2 actuel (bytes/bytearray seuls, pas d'objet) sans toucher
  au reste — les tests différentiels isolent ces deux écarts.
- Exclusion des fixtures TEST ONLY des artefacts livrés : non vérifiée
  ici (même résiduel que les autres prototypes catalogue).

## Verdict

Extraction **simulée et prouvée en logique pure** : contrat de types
G3, `x=0` corrigé à la racine, ordres 2/4/8 + mixte refusés, vecteurs
RFC verts, aucun mint hors tests. Prêt à servir de base à A1.1 sous
réserve des deux décisions ci-dessus (emplacement du signataire,
`memoryview`) ; ne pas en déduire que le produit est corrigé — il ne
l'est pas tant que le core n'est pas branché.
