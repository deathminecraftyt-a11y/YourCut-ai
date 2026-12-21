# Plan de corrections — `approval_verifier` (P1 small-order / rejeu + P2)

Date : 2026-12-21. Sources lues : `docs/catalogue/qa-approval-verifier.md`
(sondes prouvées, verdict « ne pas câbler tel quel »),
`docs/catalogue/approval-verifier-prototype.md`,
`yourcut/catalogue/approval_verifier/{verifier.py,__init__.py,tests/test_verifier.py,tests/fixtures_test_only.py}`,
`docs/catalogue/plan-lot-a1-verificateur.md` (G2/G4, extraction Ed25519),
`docs/catalogue/jti-store-prototype.md` + `qa-jti-store.md` (contrat magasin).
Méthode : skill `root-cause-debugger` — reproduction = sondes QA déjà
exécutées (reprises telles quelles, non relancées ici), hypothèses éliminées
par lecture du code, correction au premier point de divergence, test de
non-régression par faille.
**Ce document est un plan : aucun code modifié, aucun commit.** Zone
exclusive de cette mission : ce fichier seul.

## 0. Porte de coordination (avant tout code)

Le plan lot A1 prévoit de déplacer ce prototype (`yourcut/mcp/approval_verifier.py`)
et d'extraire Ed25519 vers `yourcut/core/ed25519.py` sur la base de
`engines/voice/consent.py`, qui rejette déjà le small-order pour A et R.
Deux chemins, un seul à choisir par le coordinateur, jamais les deux en
parallèle sur les mêmes fichiers (arbre partagé, un écrivain par fichier) :

- **Chemin I (recommandé si A1 démarre)** : les corrections P1/P2 ci-dessous
  sont intégrées comme critères d'acceptation d'A1.1/A1.2 (small-order dans
  le module partagé, rejeu/refresh/JWKS dans le vérificateur promu). Le
  prototype catalogue n'est pas corrigé puis jeté.
- **Chemin II (si A1 est différé)** : corriger le prototype en place, dans
  l'ordre §5, pour qu'aucun câblage intermédiaire ne parte sur la base
  faillée. L'extraction A1 reprendra alors le code corrigé.

Dans les deux cas : snapshot préalable des fichiers touchés (patron A1.0,
jamais `git checkout/stash` sur l'arbre partagé), et interdiction de câbler
le callback avant clôture P1 (§6).

## 1. P1 — Clé publique small-order / identité : forgery totale

**Reproduction (QA, prouvée)** : JWKS contenant la clé identité
(`x = 01 00…00`) + preuve arbitraire `R = identité, S = 0` → acceptée
(`sub=alice`) ; `ed25519_verify(identité, b"anything", identité+32×0x00) == True`.

**Cause racine** : `_decode_point` ne rejette que le non-canonique
(`y >= P`, `x=0`+signe) et le hors-courbe. Or les points de torsion
(small-order, ordre divisant le cofacteur 8) sont sur la courbe et
canoniques. Dans l'équation cofactorless `[S]B = R + [k]A`, si `A` est
l'identité, le terme `[k]A` s'annule quel que soit `k` : `R = identité,
S = 0` satisfait l'équation pour n'importe quel message. Hypothèses
éliminées par la QA : ce n'est ni `S < L` (respecté, `S=0`), ni la
canonicité (respectée), ni le préfixe de domaine (couvert par la forgery).
Premier point de divergence : l'admission du point, dans `parse_jwks`
(pour `A`) et dans `ed25519_verify` (pour `A` et `R`, appelants directs).
Exige un JWKS compromis/mal émis — mais c'est exactement le filet attendu
d'un vérificateur, et le JWKS réel (lot C) n'existe pas encore pour
garantir l'émission.

**Correction prescrite** :

1. Valider l'appartenance au sous-groupe d'ordre premier, pas seulement
   l'absence de small-order : rejeter tout point `P` tel que `P` est
   l'identité ou `[L]P != identité`. Le test QA `[8]P != identité` (ou la
   liste des 12 encodages) rejette les small-order purs mais laisse passer
   les points d'ordre mixte (`ordre premier + torsion`), source classique
   de malléabilité entre vérificateurs cofactored/cofactorless. Le test
   `[L]P` les rejette tous. Coût : une multiplication scalaire
   supplémentaire par point (A et R) en Python pur — à mesurer (§6) ;
   l'ordre de grandeur QA est 0,021 s/vérification en cache, hors chemin
   chaud, donc acceptable a priori. Repli si la mesure dément : liste noire
   des 12 encodages small-order (reprise de `consent.py`, pas réinventée)
   **avec** risque d'ordre mixte documenté comme résiduel assumé — pas un
   repli silencieux.
2. Appliquer aux deux endroits (défense en profondeur) : `parse_jwks`
   rejette/écarte l'entrée Ed25519 dont `x` n'est pas dans le sous-groupe
   (sémantique d'écartement : §4) ; `ed25519_verify` retourne `False` si
   `A` ou `R` échoue au test, avant le calcul de `k`. Chemin I : le test
   vit dans `yourcut/core/ed25519.py` (validateur de clé publique G3 +
   `ed25519_verify`), hérité de `_is_small_order` de `consent.py` renforcé
   en `[L]P` si le coordinateur valide le surcoût.
3. Étendre le ré-encodage canonique déjà fait pour `A` à `R` (écart relevé
   par le plan A1 §2) dans le même geste.

**Tests de régression** (nouveaux, dans la suite du vérificateur ou
`test_ed25519.py` en chemin I) :

- `test_identity_key_forgery_refused` : la sonde QA exacte (JWKS identité,
  `R=identité, S=0`, claims valides) → `ApprovalVerificationError`, et
  `ed25519_verify(identité, msg, identité+32×0x00) is False`.
- Paramétré sur les 12 encodages small-order connus (vecteurs repris de la
  suite consentement / ZIP215, pas recopiés de mémoire) : chacun refusé
  comme `A` dans `parse_jwks` et comme `R` dans `ed25519_verify`.
- `test_mixed_order_point_refused` : point construit en test par addition
  d'un point de torsion au point de base (via les helpers privés en test
  seulement) → refusé comme `A`. C'est ce test qui tranche entre `[L]P` et
  liste noire : si le repli liste noire est choisi, ce test est marqué
  `expectedFailure` documenté, jamais supprimé.
- Non-régression : vecteur RFC 8032 §7.1 TEST 1 et preuve fixture valide
  toujours acceptés (le sous-groupe contient toutes les clés honnêtes).

## 2. P1 — Rejeu accepté par défaut

**Reproduction (QA, prouvée)** : `jti_consumer=None` par défaut,
`as_write_path_callback` ne l'exige pas ; même preuve vérifiée 2× →
2 acceptations, rejouable pendant tout le TTL (600 s write / 300 s publish).

**Cause racine** : plus profonde que le défaut `None`. `verify()` confond
deux opérations — authentifier (pure, répétable) et consommer le `jti`
(effet de bord, une seule fois) — et le contrat ne désigne **aucun point
de consommation unique**. Le plan A1 G4 le montre : WritePath vérifie deux
fois par preuve (approbation, puis revérification à l'apply), donc brancher
le consumer tel quel dans le callback consommerait à l'approbation et
ferait échouer l'apply ; A1 prescrit `jti_consumer=None` + nonce mémoire
WritePath, magasin durable au lot B. Corriger le seul défaut sans trancher
ce point déplace le bug (rejeu → apply impossible, cf. P2 §3.2).

**Correction prescrite** (décision D1 au coordinateur, recommandation B) :

- **B (recommandé)** : séparer les opérations dans l'API.
  `verify(proof, expected)` devient pure (aucune consommation, documentée
  comme telle) ; la consommation a lieu exactement une fois, à la frontière
  apply/publish, via le contrat magasin `jti_store` (`consume(...,
  signature_verified=True, binding=empreinte de liaison, scope, sub, sid,
  iat, exp)` — la signature actuelle `jti_consumer(jti, exp)` est
  insuffisante : clé incluant `iss`/`scope`/liaison, pas `jti` seul, comme
  la QA le note). La revérification à l'apply = `verify()` +
  `verify_consumed(...)`, jamais un second `consume`. Le callback WritePath
  doit donc distinguer les phases (approbation : vérifier sans consommer ;
  apply : vérifier + consommer/vérifier-consommé) — à aligner avec le
  contrat G2 du plan A1 (`approval_verifier(claims, proof, binding)` gagne
  une phase, ou deux callbacks distincts).
- **A (minimal, si le prototype doit être durci avant tout A1)** : rendre
  l'absence de consumer impossible à câbler par accident —
  `ApprovalVerifier(..., jti_consumer=...)` ou mot-clé explicite
  `allow_replay_for_tests=True` exigé, sinon `ValueError` à la construction
  (pas au premier verify) ; `as_write_path_callback` refuse de se construire
  sans consumer. Garde grep : `allow_replay_for_tests` n'apparaît dans
  aucun fichier hors `tests/`. A ne dispense pas de B au câblage : avec A
  seul, le double appel approbation/apply reste cassé (G4).
- Dans les deux cas : consumer qui lève → `ApprovalVerificationError`
  codée (`approval_replay` ou code magasin propagé), jamais d'exception
  brute ; succès seulement si retour `is True` (un truthy ne suffit pas,
  patron `jti_store`) ; atomicité/durabilité = responsabilité documentée du
  magasin (lot B), le `set` mémoire des tests n'est pas une preuve
  production. Crash après consommation, avant apply : `jti` brûlé, relance
  avec une **nouvelle** approbation (contrat `jti_store` §3), message
  utilisateur à prévoir au câblage — pas de retry de la même preuve.

**Tests de régression** :

- `test_replay_refused_by_default_wiring` : construction sans consumer ni
  flag → refus immédiat (chemin A) ; en chemin B, callback d'apply sans
  magasin → refus de construction.
- `test_same_proof_twice_second_refused` : la sonde QA (2 présentations,
  même point de consommation) → 1 acceptation, 1 `approval_replay`.
- `test_approve_then_apply_consumes_once` (chemin B) : vérification phase
  approbation puis phase apply sur la même preuve → les deux passent,
  troisième présentation → `approval_replay`. C'est le test qui prouve que
  la correction P1 ne casse pas G4.
- `test_consumer_exception_fail_closed`, `test_consumer_truthy_not_true_refused`.
- Impact existant assumé : `test_valid_proof_and_callback` et le helper
  `verifier()` des tests devront passer un consumer ou le flag explicite —
  adaptation visible, pas d'affaiblissement d'assertion.

## 3. P2

### 3.1 Refresh JWKS en rafale (amplificateur de requêtes)

**Reproduction (QA)** : 5 preuves à `kid` inconnu (claims valides, signature
quelconque — les claims sont contrôlés avant la signature, donc bon marché
pour l'attaquant) → 5 fetchs JWKS (+1 initial). `_key_for` borne à un
refresh par `verify()`, sans mémoire entre appels.

**Cause racine** : `_load_keys(force=True)` n'a ni horodatage de dernier
refresh forcé, ni cooldown, ni verrou (deux threads = deux fetchs).
**Correction** : intervalle minimal entre refreshs forcés, **60 s**
(aligné plan A1 A1.2.3 ; la QA citait 30 s en exemple), horloge injectée
déjà présente ; `kid` inconnu pendant le cooldown → `kid inconnu` sans
fetch. Pas de cache négatif par `kid` : une map indexée par des `kid`
attaquant est un vecteur mémoire ; le cooldown global suffit. Le premier
chargement compte comme fetch de référence (une rotation survenue juste
après est servie au plus tard 60 s plus tard, très en deçà du TTL preuve
600 s : le présentateur réessaie). Verrou + double-checked locking autour
de chargement/refresh (single-flight), ce qui traite aussi le P3
thread-safety sur ce chemin. Même cooldown après un refresh **en échec**
(§3.3) : sinon une source en panne = un fetch par preuve présentée.

**Tests** : `test_unknown_kid_burst_single_refresh` (5 `kid` inconnus →
total fetchs = initial + 1) ; horloge factice avancée de 61 s → un nouveau
refresh autorisé, et une clé tournée apparue entre-temps est alors servie
(`test_key_rotation_after_cooldown`) ; `kid` connu vérifié depuis le cache
pendant le cooldown (`test_known_kid_unaffected_by_cooldown`) ; concurrence
(N threads, `kid` inconnu, source comptée) → 1 fetch. Le test existant
`test_jwks_strict_and_bounded_refresh` (1 puis 2 appels) doit rester vert
sans modification de ses comptes.

### 3.2 Le callback brûle le `jti` même quand il refuse

**Reproduction (QA)** : callback avec claims présentés altérés → `False`,
puis callback légitime, même preuve → `False` (rejeu). Un présentateur
maladroit/malveillant grille l'approbation légitime.

**Cause racine** : ordre dans `as_write_path_callback` — `verify()` consomme
le `jti`, **puis** les claims présentés sont comparés aux claims signés.
**Correction** : dépend de D1/§2 et se fait dans le même refactor — vérifier
signature + claims sans consommer, comparer les claims présentés, consommer
seulement après égalité prouvée (et, en chemin B, seulement à la phase
apply). Comparaison sensible aux types : l'égalité de dict Python confond
`1`, `1.0` et `True` (cf. P3 `v=1.0` accepté) — comparer les formes
canoniques JSON ou vérifier les types valeur par valeur. Claims présentés
non-dict/illisible → `False` sans consommation (déjà fail-closed, à prouver
sans burn). L'invariant déjà sain « signature vérifiée avant consommation »
(pas de burn par preuve forgée) est conservé et étendu : **aucun refus ne
brûle**, seule une acceptation consomme.

**Tests** : `test_altered_presented_claims_do_not_burn` (la sonde QA :
altéré → `False`, légitime ensuite → `True`, rejeu ensuite → `False`) ;
`test_forged_signature_does_not_burn` ; claims présentés `{"v": 1.0, ...}`
contre preuve `v=1` → refus sans burn si la comparaison typée est retenue.

### 3.3 JWKS tout-ou-rien et cache sans repli

**Reproductions (QA)** : (a) JWKS mixte valide + une clé RSA → tout le
document refusé, toutes les approbations tombent ; (b) cache expiré +
source en échec → `RuntimeError` brute propagée, aucun service depuis le
cache périmé.

**Causes racines** : (a) `parse_jwks` lève sur la première entrée non
OKP/Ed25519 au lieu de filtrer — un issuer multi-usages (cas réel fréquent)
publie RSA/EC à côté d'Ed25519 ; (b) `_load_keys` ne traduit pas les
exceptions de la source et n'a pas de politique d'erreur : le contrat
« `ApprovalVerificationError` codée ou `False` » est rompu pour l'appelant
direct (le callback, lui, rattrape tout).

**Correction prescrite** :

- Filtrer, ne pas rejeter le document : écarter les entrées `kty != OKP` ou
  `crv != Ed25519` (RSA, EC, X25519) et celles dont `use` présent ≠ `sig`
  ou `alg` présent ≠ `EdDSA`. Parmi les entrées **retenues** : `kid`
  dupliqué → erreur (inchangé) ; `x` illisible / hors sous-groupe (§1) →
  écarter l'entrée (décision D2 ; alternative stricte : erreur document —
  mais alors une clé Ed25519 mal émise retombe dans le tout-ou-rien que ce
  P2 corrige). Zéro entrée retenue → erreur `JWKS invalide` (préserve les
  cas existants RSA-seul / X25519-seul / HS256-seul de
  `test_jwks_strict_and_bounded_refresh`). Bornes au passage (P3 même
  touche) : nombre d'entrées total plafonné (p. ex. 64), `kid` ≤ 128
  caractères. `alg`/`use` absents : acceptés (défauts actuels, conformes
  RFC 7517 où ils sont optionnels) et **doc alignée** — la doc prototype
  dit « `alg=EdDSA`, `use=sig` uniquement », le code accepte l'absence ;
  trancher en faveur du code, sauf décision contraire du coordinateur.
- Erreur codée : toute exception de la source ou de parsing pendant un
  (re)chargement → `ApprovalVerificationError("approval_jwks_unavailable")`
  (nouveau code, à documenter dans le contrat d'erreur) ; un refresh raté
  n'écrase jamais le cache existant (parser d'abord, assigner après succès
  — déjà l'ordre actuel, à verrouiller par test) et déclenche le cooldown
  §3.1.
- Stale-if-error : **non** par défaut (recommandé). Servir un cache périmé
  prolonge la fenêtre d'acceptation d'une clé révoquée (déjà TTL cache
  300 s + TTL preuve 600 s, P3 QA) ; le fail-closed codé est cohérent avec
  le reste du vérificateur. Si le coordinateur veut la disponibilité
  (décision D3) : grâce bornée explicite (constante, p. ex. +300 s), jamais
  pour un `kid` inconnu, testée et documentée comme fenêtre de révocation
  assumée — pas un comportement implicite.

**Tests** : `test_mixed_jwks_rsa_and_ed25519_verifies` (sonde QA a) ;
`test_jwks_no_retained_key_refused` (RSA seul) ;
`test_duplicate_retained_kid_refused` et doublon RSA/Ed25519 même `kid` →
l'Ed25519 retenue sert ; `test_source_failure_coded_error` (premier
chargement et après expiration du cache : code
`approval_jwks_unavailable`, jamais `RuntimeError`) ;
`test_failed_refresh_keeps_cache_and_cools_down` (cache valide non écrasé,
pas de rafale de retry) ; si D3 = grâce : `test_stale_grace_bounded`
(servi à TTL+grâce−1, refusé à TTL+grâce+1).

## 4. Décisions à trancher (coordinateur, avant code)

| # | Décision | Recommandation |
|---|---|---|
| D0 | Chemin I (dans A1) ou II (prototype d'abord) | I si A1 démarre, sinon II |
| D1 | Rejeu : séparation verify/consume (B) ou exigence minimale (A) | B ; A seulement en durcissement transitoire |
| D2 | Entrée Ed25519 invalide/small-order dans JWKS : écarter ou erreur document | Écarter ; erreur si zéro retenue ou `kid` retenu dupliqué |
| D3 | Stale-if-error JWKS | Non ; grâce bornée seulement si décidée explicitement |
| D4 | Small-order : test sous-groupe `[L]P` ou liste noire 12 points | `[L]P` (rejette aussi l'ordre mixte), mesure perf à l'appui |

## 5. Ordre d'exécution (chaque étape prouvée avant la suivante)

1. **Small-order** (§1) — indépendant, plus petit diff, ferme la forgery.
2. **Séparation verify/consume + ordre du callback** (§2 + §3.2) — même
   refactor, ne pas les séparer : corriger le rejeu sans l'ordre du burn
   (ou l'inverse) laisse un des deux P1/P2 ouvert.
3. **JWKS filtre + erreur codée** (§3.3).
4. **Cooldown refresh + verrou** (§3.1) — après §3.3 car le cooldown couvre
   aussi les refreshs en échec.

Zones à réserver selon le chemin : chemin II =
`yourcut/catalogue/approval_verifier/verifier.py` +
`tests/test_verifier.py` (+ statut dans
`docs/catalogue/approval-verifier-prototype.md`) ; chemin I = zones A1.1/A1.2
du plan lot A1. Aucun autre fichier ; en particulier pas de câblage
MCP/`write_path` dans ce plan.

## 6. Preuves de clôture exigées

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier.tests.test_verifier -v
# attendu : 10 existants (adaptés §2, assertions non affaiblies)
# + nouveaux tests §1, §2, §3.1–§3.3, tous verts
```

- Chaque sonde QA P1/P2 rejouée en test nommé (§1–§3) : avant correction
  elle échoue (reproduction), après elle passe — joindre les deux sorties.
- Mesure de performance avant/après §1 (vérification en cache, QA : 0,021 s)
  pour valider D4 sur chiffres, pas sur intuition.
- Gardes grep : `allow_replay_for_tests` hors `tests/` = 0 occurrence ;
  aucun `jti_consumer=None` explicite dans un chemin de câblage.
- Non-régression adjacente selon chemin : chemin I = commandes §6 du plan
  lot A1 (consentement voix, agent_loop, write_path) ; chemin II = suite
  prototype seule, le reste n'étant pas touché.
- Clôture = P1 small-order + rejeu et P2 (rafale, burn, JWKS mixte/stale)
  prouvés ci-dessus. **Ne pas en déduire** : magasin `jti` durable (lot B),
  JWKS/émission réels (lot C), ni l'autorisation de câbler — le câblage
  reste gouverné par le plan lot A1 et ses portes G1–G4.

**Rollback** : par étape, restauration depuis le snapshot (§0) des seuls
fichiers de l'étape ; coupe-circuit = ne pas câbler / retirer le callback
(fail-closed actuel préservé). Interdit en rollback : réintroduire un défaut
rejouable silencieux ou un `parse_jwks` sans contrôle de sous-groupe « en
attendant ».

## 7. Hors périmètre (P3 QA, non traités ici)

À traiter seulement s'ils touchent les mêmes lignes que §1–§3, sinon lot
séparé : `scope` non-hashable → `TypeError` brute ; `v=1.0` accepté
(`type(v) is int` — la comparaison typée §3.2 couvre le callback, pas
`verify()` direct) ; bornes de taille preuve/claims/`amr` (parsing JSON
avant signature : borner la preuve, p. ex. 8 Kio) ; clés JSON dupliquées
(`object_pairs_hook`) ; injectables de confiance (`issuer`, `audience`,
`strong_amr`, `clock`) à garantir au point d'appel, jamais via env ;
fenêtre de révocation cache+preuve ; `sid_sha256` non salé (dépend de
l'entropie émetteur, lot C) ; exclusion des fixtures TEST ONLY des
artefacts livrés. `auth_time` antique en niveau `plan` et skew `nbf` :
cohérents avec le plan, à confirmer comme voulus, pas des bugs prouvés.
