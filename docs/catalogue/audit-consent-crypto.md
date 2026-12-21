# Audit crypto — consentement voix (`consent.py`) vs vérificateur v2

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun code modifié, aucun commit/push.** Lecture seule :
`yourcut/engines/voice/consent.py` (640 l.),
`yourcut/catalogue/approval_verifier_v2/verifier.py` (bloc crypto
l.131-268), `docs/catalogue/plan-corrections-qa-a1.md` (G3),
`docs/catalogue/plan-lot-a1-verificateur.md` (§2, A1.1),
`docs/catalogue/approval-verifier-v2.md`, tests des deux côtés, plus
sondes d'exécution relancées ici (`PYTHONDONTWRITEBYTECODE=1`).
Méthode : skill `vibe-coding-security-audit` (preuves fichier:ligne ou
sortie de sonde, jamais « sécurisé » en bloc) appliquée au périmètre
crypto ; les 27 points sont disposés en annexe.

## Verdict court

Pas de forgery prouvée dans le chemin consentement actuel : la clé
`A` vient du trust store de l'hôte (pas de l'attaquant), `R`
small-order est rejeté, `S >= L` est rejeté, l'algorithme est épinglé
par le trust store, le payload est domain-séparé et couvre les
métadonnées de signature. **En revanche `consent.py` ne doit plus
servir de base d'extraction telle quelle** (décision §2/A1.1 du plan
lot A1, antérieure à v2) : son contrôle `x == 0` est mort, son test
small-order `[8]P` laisse passer l'ordre mixte, et son contrat de
types lève là où v2 rend `False`. La base d'extraction correcte est
**la sémantique verify de v2 + le sign de consent durci** (plan §5).

Baseline relancée ici :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.engines.voice.tests.test_consent_signature \
  yourcut.catalogue.approval_verifier_v2.tests.test_verifier_v2
# Ran 59 tests in 11.627s — OK
```

Arbre partagé en mouvement : `consent.py` était déjà `M` avant cette
tâche (modification d'un autre agent, non touchée ici) ; numéros de
ligne = arbre au 2026-12-21, à revérifier avant extraction.

## 1. `x == 0` mort — prouvé, et pourquoi ça ne forge pas (encore)

`consent.py:247-259` (`_decode_point`) :

```python
x = _xrecover(y)          # _xrecover force x pair (l.200-201)
if x & 1 != sign:
    x = _Q - x            # retournement AVANT le contrôle
if x == 0 and sign:       # mort : x vaut alors _Q, jamais 0
    raise ValueError("invalid sign bit for x=0")
```

Les deux seuls `y` avec `x == 0` sont `y = 1` (identité) et
`y = _Q - 1` (ordre 2). Sonde relancée ici, encodages
`y | sign<<255` :

| Encodage | consent `_decode_point` | p0_voix `_decode` | v2 `_decode_point` |
|---|---|---|---|
| `y=1, sign=0` | accepte (identité) | accepte | accepte |
| `y=1, sign=1` | **accepte**, `X=_Q`, ré-encodage ≠ entrée | **accepte**, idem | refuse |
| `y=_Q-1, sign=0` | accepte (ordre 2) | accepte | accepte |
| `y=_Q-1, sign=1` | **accepte**, `X=_Q`, ré-encodage ≠ entrée | **accepte**, idem | refuse |

v2 contrôle avant le retournement (`verifier.py:201-205`) et compare
le ré-encodage à l'entrée ; consent n'a ni l'un ni l'autre.

Pourquoi ce n'est pas une forgery aujourd'hui : les deux points
concernés sont small-order, et `_ed25519_verify` (`consent.py:292-311`)
rejette `_is_small_order(A)` et `_is_small_order(R)` (`[8]P ==
identité`, l.262-263). Sonde : `A = identité sign=1, R = identité,
S = 0` → `False` des deux côtés. Le contrôle mort est donc rattrapé
par un filet, exactement le diagnostic G3 du plan de corrections.

Risque réel : **dès que le décodeur est extrait et réutilisé sans le
filet** — validateur de clé JWKS (G3 : « remplace l'import privé de
`_decode_point` »), `parse_jwks` qui accepterait l'identité sign=1
dans le JWKS, ou tout appelant qui décode sans tester small-order —
l'encodage non canonique entre. Même défaut, mot pour mot, dans la
troisième copie `catalogue/p0_voix/consentement.py:225-238` et dans le
prototype v1 `catalogue/approval_verifier/verifier.py:105-118` (v1
sans small-order du tout : c'est la forgery identité de la QA).
Quatre copies Ed25519 coexistent ; une seule (v2) décode strictement.

Correction à l'extraction (pas de rustine locale) : contrôle
`x == 0 and sign` **avant** retournement + ré-encodage comparé à
l'entrée, vecteurs `y=1`/`y=_Q-1` × `sign=1` en tests pour `A` **et**
`R` (§5.4).

## 2. Divergences consent ↔ vérificateur v2

| Point | consent (`engines/voice/consent.py`) | v2 (`approval_verifier_v2/verifier.py`) | Conséquence extraction |
|---|---|---|---|
| Coordonnées étendues | `(X, Y, T, Z)`, identité `(0,1,0,1)` (l.206-214) | `(X, Y, Z, T)`, identité `(0,1,1,0)` (l.152-155) | Choisir un ordre, ne jamais mélanger les tuples entre copies |
| `_xrecover` | force x pair dans la fonction (l.200-201), sert au point de base et au décodage | rend la racine brute (l.138-146), parité du point de base corrigée explicitement (l.149-151), décodage retourne selon `sign` | Prendre la forme v2 ; prouver `encode(_B) = 5866…66` (vérifié ici des deux côtés, identique) |
| Décodage canonique | `y < _Q` seul ; `x=0` mort (§1) ; pas de ré-encodage | `y < _P`, `x=0` avant retournement, ré-encodage == entrée (l.188-209) | Forme v2 |
| Small-order / ordre mixte | `[8]P == identité` rejeté pour `A` et `R` dans verify seulement (l.262-263, 305) ; **ordre mixte accepté** (sonde §3) | `[L]P == identité` + identité explicite pour `A` (à `parse_jwks`, point caché) et `R` (chaque verify) (l.212-226) | Sémantique v2 ; `[8]P` insuffisant dès que `A` vient d'un JWKS |
| Validation de `A` en amont | `TrustedSigner.__post_init__` (l.96-112) : longueur 32 seule ; identité et ordre mixte acceptés à la construction (sonde §3) | `parse_jwks` valide et écarte les candidates invalides/small-order | Valider au `__post_init__` consent + validateur public partagé |
| Contrat de types verify | lève `TypeError` : `public=None/str/int`, `message=str`, `signature=str` (sonde §3) ; `bytearray` accepté | `False` sur tout type non `bytes/bytearray`, jamais d'exception (l.247-268) | Contrat G3 : `False` sur toute entrée malformée, types compris |
| Sign / public key | présents (l.266-289), mais coercion dangereuse : `ed25519_public_key(32)` = clé de la graine zéro (sonde §3) | absents du vérificateur ; fixture tests signe via privés `_B/_L/_encode_point/_scalarmult` | Sign partagé durci (types stricts), fixture sur l'API publique, grep anti-sign côté MCP |
| Équation | `_points_equal` par produits croisés, sans inversion (l.231-233) ; `k` réduit mod `L` | comparaison des encodages (inversion modulaire) (l.243-244) ; `k` réduit mod `L` | Équivalentes si `A`/`R` dans le sous-groupe ; garder une seule forme, noter le résiduel cofactorless/ZIP215 (§6) |
| `S >= L` | rejeté (l.302-303) | rejeté (l.234-235) | Inchangé |
| Bornes d'entrée | aucune taille max : document, listes, signature base64 non bornés avant décodage (§4) | preuve ≤ 8192 o, claims/JWKS bornés avant parsing | Bornes consent à ajouter (§4), modèle v2 |
| Erreurs | `ConsentError` codée, mais exceptions brutes possibles (§4) | erreur codée ou `False`, jamais brute | Aligner consent sur « codé ou refus » |

Ce que consent fait bien et que l'extraction ne doit pas perdre :
algorithme épinglé par clé de confiance (pas de confusion
Ed25519/HMAC par le document, l.507-510), liaison signer/subject
(l.511-516), révocations consent/clé revérifiées à `authorize`
(l.614-617), v1 legacy jamais autorisant (l.612-614), payload
domain-séparé `yourcut.voice-consent/2\n` + métadonnées dans les
octets signés (l.314-330), clés JSON dupliquées refusées en entrée
str/bytes (l.397-404), `compare_digest` pour HMAC (l.530),
provenance sans données personnelles (l.157-170), vecteur RFC 8032
TEST 1 en test (`test_consent_signature.py:78-97`).

## 3. Sondes (sorties relancées ici, lecture seule)

Ordre mixte — le point qui invalide `[8]P` comme base partagée.
`A_mixte = A + T` où `T = (0, -1)` (ordre 2), signature construite
avec le scalaire honnête `a`, `r` choisi pour `k` pair (alors
`[k]T = identité` et l'équation tient sous la clé mixte) :

```
mixed A: consent _is_small_order False
         v2 subgroup decode: REFUSE point hors sous-groupe
mixed-A forgery (k pair) consent: True   v2: False
```

Lecture honnête : construire cette signature exige `a`, donc ce n'est
pas une forgery contre un trust store honnête. C'est une **ambiguïté
de clé** : une même signature vaut sous deux clés publiques
distinctes (`A` et `A+T`, ~50 % des messages), consent et v2/les
bibliothèques strictes divergent sur sa validité, et si la copie
consent devient le vérificateur JWKS (clé `A` distante, rotation,
issuer compromis ou simplement incohérent), la divergence devient le
trou. `R` mixte seul, lui, ne peut pas passer l'équation si `A` est
dans le sous-groupe (le membre de gauche y est) : `[L]R` de v2 est de
la défense en profondeur, à conserver pour une sémantique unique.

Types et coercions :

```
consent _ed25519_verify(public=None)  LEVE TypeError (len)
consent _ed25519_verify(public='x'*32) LEVE TypeError
consent _ed25519_verify(message='m')   LEVE TypeError
consent _ed25519_verify(signature='x'*64) LEVE TypeError
v2      ed25519_verify (mêmes entrées) False (×4)
bytearray des deux côtés : True
ed25519_public_key(32) == ed25519_public_key(bytes(32)) : True
sign_consent(key=32, algorithm='ed25519') : signe (graine zéro)
sign_consent(signed_at='2026' / None) : LEVE AttributeError (tzinfo)
TrustedSigner(ed25519, key=identité) : accepté à la construction
```

`bytes(int)` transforme un entier en octets zéro : un appelant qui
passe une longueur, un id ou une valeur par défaut signe avec une
graine publique connue. Côté signataire seulement, mais l'API
partagée doit refuser tout ce qui n'est pas `bytes/bytearray` de
32 octets, pour `sign` comme pour `public_key`.

Coût de la sémantique v2 (même machine partagée, médiane de
5 lots de 50, lots bruités — ordre de grandeur seulement) :
consent verify ≈ 25,5 ms/appel (2 scalarmult + `[8]P` quasi gratuit),
v2 verify ≈ 52,3 ms/appel (4 scalarmult : `[L]A`, `[L]R`, `[S]B`,
`[k]A`). En production v2, `A` validé est caché : 3 scalarmult.
L'extraction doit offrir le même cache côté consent (point validé
stocké dans `TrustedSigner`, champ privé `repr=False`) sinon chaque
`parse_consent` paie `[L]A` en plus.

## 4. Autres constats consent (hors Ed25519 pur)

Classés par gravité décroissante ; aucun ne forge un consentement à
lui seul dans le câblage actuel (`engine.py` : `parse_consent` puis
`authorize` sur le record émis, revalidé à chaque `plan`/`run`).

| # | Constat | Preuve | Gravité / disposition |
|---|---|---|---|
| C1 | **Clé HMAC dans le `repr`** : `TrustedSigner`/`ConsentTrust` sont des dataclasses au `repr` par défaut, champ `key` inclus. Sonde : la clé vault de test apparaît dans `repr(trust)`. Tout log/exception qui imprime le trust store fuit le secret symétrique (forge complète du consentement HMAC). Aucune preuve qu'un log le fasse aujourd'hui. | `consent.py:86-112, 115-133` + sonde | **P2** — `field(repr=False)` sur `key` ; test `secret not in repr(...)`. Point 4 du skill. |
| C2 | **`ConsentRecord` fabricable** : dataclass publique, `authorize` croit `record.authenticated`. Sonde : un record construit à la main avec `authenticated=True` passe `authorize`. In-process, un appelant qui peut construire le record peut aussi appeler la synthèse : pas une frontière aujourd'hui. Devient un trou si un record traverse une sérialisation (MCP, JSON, file de jobs). | `consent.py:143-170, 602-617` + sonde | **P2 latent** — sceller comme v2 (`VerifiedApproval` lié à l'instance) : jeton privé de fabrique vérifié par `authorize`, ou documenter « record = objet interne, jamais désérialisé » + test. |
| C3 | **Aucune borne de taille** : document str/bytes, `purposes`/`languages`, signature base64 décodée sans plafond (sonde : signature de 200 000 caractères décodée avant refus ; `purposes` de 100 000 entrées traité avant refus). Validation structurelle avant vérification de signature = CPU offert à l'attaquant si le document vient d'un canal non fiable (MCP). | `consent.py:333-343, 408-478, 543-600` + sondes | **P3** (P2 si exposition MCP directe) — bornes chiffrées avant parsing : document ≤ 64 Kio, signature ≤ 128 caractères, listes ≤ 16, sur le modèle v2. |
| C4 | **Exceptions brutes** au lieu de `ConsentError` codée : surrogate solitaire dans `signed_name` via JSON (`"\ud800"`) → `UnicodeEncodeError` non rattrapée à l'encodage canonique ; `authorize(purpose=[...])` / `language=[...]` → `TypeError` unhashable. Fail-closed (ça refuse), mais crash non codé pour l'appelant. | sondes ; `consent.py:314-316, 627-631` | **P3** — valider types/encodabilité avant usage, tout refus = code stable. |
| C5 | **`statement_version=1.0` accepté** : `1.0 == 1` et pas un `bool`, donc un document signé avec `1.0` parse et authentifie (sonde). La signature couvre `1.0` vs `1` (canoniques différents), donc pas de forgery ; laxité de type incohérente avec le refus de `True` déjà testé. | `consent.py:410-412` + sonde | **P3** — `type(v) is int`, comme v2 pour `v`. |
| C6 | **Noms de champs inconnus échoés** dans le message d'erreur, sans borne ni échappement (sonde : clé `"\nFAKE-LOG-LINE…"` retrouvée telle quelle, newline inclus). Injection de log si le message est journalisé ; contredit « error messages never echo personal data » (docstring l.33) dans l'esprit. | `consent.py:577-588` + sonde | **P3** — message sans écho, ou écho borné/échappé (count + premiers noms tronqués). |
| C7 | **Pas de `not_before` de clé, `signed_at` auto-déclaré** : le détenteur de la graine peut antidater dans la fenêtre `granted_at..expires_at` (≤ 5 ans). Inhérent sans horodatage de confiance ; `not_after` et révocation existent. | `consent.py:481-540` | Assumé, à écrire dans la doc d'extraction ; pas de correctif local. |
| C8 | **Timing Python** : scalarmult à branchements sur bits de `a`/`r` côté sign ; verify ne touche que des données publiques. Déjà documenté (docstring l.17-20 : sign côté signataire, jamais sur l'hôte). | `consent.py:223-230, 281-289` | Assumé, inchangé ; l'extraction ne doit pas déplacer `sign` côté hôte MCP (garde grep §5). |

## 5. Plan d'extraction (remplace A1.1 tel qu'écrit)

Le plan lot A1 §2/A1.1 dit « base = consent + ré-encodage ». Depuis,
v2 a fermé small-order/ordre mixte, types et bornes : suivre A1.1
tel quel réintroduirait `[8]P` et le contrat de types levant dans le
module partagé. Plan corrigé, séquentiel, chaque étape prouvée avant
la suivante, aucun `git checkout/stash` (arbre partagé) :

### 5.0 Snapshot et baseline

Copier hors dépôt, avec manifeste SHA-256 : `consent.py`,
`approval_verifier_v2/verifier.py` + fixture, `p0_voix/consentement.py`,
tests des trois zones ; noter l'absence de `yourcut/core/ed25519.py`.
Baseline : la commande 59 tests ci-dessus, sortie jointe.

### 5.1 `yourcut/core/ed25519.py` — contrat d'abord

API publique unique, stdlib seule :

- `ed25519_verify(public, message, signature) -> bool` : **ne lève
  jamais**. `bytes/bytearray` uniquement (décider `memoryview` :
  refuser, comme v2, et le tester), longueurs 32/64, décodage
  canonique (`y < q`, `x=0`+sign refusé avant retournement,
  ré-encodage == entrée), `A` et `R` dans le sous-groupe
  (`[L]P == identité`, identité refusée), `S < L`, équation RFC 8032.
- `ed25519_validate_public_key(public) -> bool` + type opaque de clé
  validée (point décodé caché, constructeur qui lève `ValueError` sur
  point invalide/small-order/mixte) pour `parse_jwks` et
  `TrustedSigner` : valider une fois, vérifier sans repayer `[L]A`.
  `ed25519_verify` accepte la forme opaque ou des octets bruts
  (revalidation complète dans ce cas).
- `ed25519_public_key(seed)` / `ed25519_sign(seed, message)` :
  lèvent `TypeError`/`ValueError` sur tout ce qui n'est pas
  `bytes/bytearray` de 32 octets (seed) et `bytes/bytearray`
  (message) ; **jamais** de coercion `bytes(int)`. Docstring :
  signature = acte du détenteur de la graine, jamais sur l'hôte MCP.
- Un seul ordre de coordonnées (celui de v2, `(X,Y,Z,T)`, pour
  minimiser le diff vérificateur) ; `_xrecover` sans forçage de
  parité ; constantes et point de base repris de v2, sign porté de
  consent adapté à cet ordre.

### 5.2 Consent sur le module partagé

Supprimer le bloc l.180-311, importer depuis `core.ed25519`,
réexporter les alias historiques `_ed25519_sign`, `_ed25519_verify`,
`ed25519_public_key` (tests et `engines/voice/__init__.py` inchangés).
Dans la même étape, durcissements C1/C5 et validation de clé :
`TrustedSigner.__post_init__` refuse une clé Ed25519 hors sous-groupe
(identité comprise), `key` en `repr=False`, `type(statement_version)
is int`. C2/C3/C4/C6 : soit dans cette étape avec tests, soit en
suivi nommé — pas en silence. Le reste (domaine, payload, trust,
authorize) inchangé ; les 18 tests consent doivent passer sans
modification d'assertion.

### 5.3 Vérificateur v2 sur le module partagé

Supprimer le bloc crypto local (l.131-268), importer
`ed25519_verify` + clé validée ; `parse_jwks` garde sa sémantique
(candidate invalide écartée, point caché). Fixture de tests : signer
via `ed25519_sign` public du module partagé au lieu des privés
`_B/_L/_encode_point/_scalarmult` (seeds TEST ONLY inchangées).
Les 41 tests v2 passent sans modification d'assertion.

### 5.4 Tests du module partagé (`yourcut/core/tests/test_ed25519.py`)

- RFC 8032 §7.1 TEST 1 (repris de consent) + aller-retour
  sign/verify, message altéré, signature altérée.
- `x=0` : `y=1` et `y=q-1`, `sign=1`, comme `A` **et** comme `R` →
  refus ; `sign=0` (identité/ordre 2) → refus sous-groupe.
- Les 8 encodages de torsion canoniques (générés par propriété
  `[8]P == identité`, pas liste recopiée) comme `A` et `R` → refus.
- Ordre mixte : `A+T` avec la forgery `k` pair du §3 → refus ;
  `R+T` → refus.
- `S = L`, `S = L-1` équation fausse, `y >= q`, ré-encodage non
  canonique → refus.
- Types : `None/str/int/list` pour public/message/signature →
  `False` ; seed `32` (int), seed str, seed 31/33 octets → lève ;
  `bytearray` accepté partout où `bytes` l'est.
- Consent : `repr(trust)` sans clé HMAC, `TrustedSigner` identité/
  mixte refusé, `statement_version=1.0` refusé.
- Différentiel : N seeds/messages aléatoires, signature du module
  partagé vérifiée par l'équation v2 d'origine (copie de test) et
  inversement, avant suppression des anciens blocs.

### 5.5 Copies restantes et gardes

`p0_voix/consentement.py` et `approval_verifier/` v1 contiennent le
même `x=0` mort (§1) : soit migration sur `core.ed25519`, soit
quarantaine écrite (catalogue non production, aucun import depuis le
code produit — à prouver par grep, pas à supposer). Gardes de
clôture, sortie attendue exacte vérifiée sur l'arbre avant 5.1 :

```bash
grep -rn "_xrecover\|_scalarmult\|_decode_point" yourcut/ --include='*.py' \
  | grep -v __pycache__
# attendu après extraction : yourcut/core/ed25519.py (+ tests core)
# et, seulement si quarantaine assumée, les copies catalogue nommées
grep -rn "ed25519_sign" yourcut/mcp/ --include='*.py' | grep -v '/tests/'
# attendu : 0 (jamais de signature sur l'hôte MCP)
```

### 5.6 Preuves de clôture

59 tests baseline verts + tests core §5.4 + différentiel ; benchmark
verify avant/après sur la même machine (budget à fixer par le
coordinateur : la sémantique `[L]R` coûte ~1 scalarmult de plus que
consent actuel, `A` caché compense côté JWKS/trust) ; gardes §5.5
avec sorties jointes ; rollback = restauration du snapshot 5.0,
jamais `git checkout`.

## 6. Non vérifié / résiduel assumé

- Équation cofactorless RFC 8032 avec `k` réduit mod `L` : cohérente
  entre consent et v2 et correcte pour `A`/`R` dans le sous-groupe ;
  divergences ZIP215 (encodages non canoniques acceptés ailleurs)
  non traitées — acceptable émetteur/signataire de confiance, pas
  une preuve formelle. À écrire dans la docstring du module partagé.
- Pas de fuzzing du parseur consent, pas de mesure timing, pas
  d'audit du câblage MCP/pipeline qui transmet `consent_document`
  (origine et bornes en amont inconnues ici — conditionne la gravité
  de C3), pas d'audit Pocket TTS ni du stockage du trust store hôte.
- HMAC : la sécurité réelle dépend entièrement du coffre hôte
  (stockage, accès, rotation) — hors de ce fichier, non vérifiée.
- Contenu des artefacts livrés (DMG/MSI/flatpak) : présence des
  copies catalogue et des fixtures TEST ONLY non vérifiée ici.

## Annexe — disposition des 27 points (skill vibe-coding-security-audit)

Périmètre = `consent.py` seul ; « N/A ici » = à auditer au niveau
application, pas un ✅.

| Points | État |
|---|---|
| 1-3 secrets code/.env/historique | ⚠️ non vérifié ici (aucun secret lu ni affiché pendant l'audit ; seeds de test étiquetées dans les tests) |
| 4 secrets dans logs/erreurs | ❌ C1 (`repr` clé HMAC), C6 (écho champs) ; provenance et messages métier sans données personnelles ✅ |
| 5-10 auth/comptes/autorisation | N/A ici ; équivalent local : trust store fail-closed, liaison signer/subject, révocation ✅, record fabricable C2 ⚠️ |
| 11-16 base/injections/XSS/uploads/CSRF | N/A ici ; équivalent entrées : validation structurelle stricte ✅, bornes C3 ❌, types C4/C5 ⚠️ |
| 17-22 réseau/plateforme/dépendances | N/A ici ; stdlib seule, aucune dépendance crypto tierce ✅ |
| 23-25 paiements/quotas | N/A ; `commercial_use` lié dans le payload signé ✅ |
| 26-27 données personnelles/conformité | Minimisation ✅ (pas de `signed_name` dans le record/provenance) ; base légale du clonage = objet même du consentement signé, non audité juridiquement ⚠️ |
