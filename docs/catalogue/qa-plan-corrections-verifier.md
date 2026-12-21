# QA — plan de corrections `approval_verifier` (critic-loop, lecture seule)

Date : 2026-12-21. Relu : `docs/catalogue/plan-corrections-approval-verifier.md`
contre `qa-approval-verifier.md`, `plan-lot-a1-verificateur.md` (G2/G4, A1.1/A1.2),
`jti-store-prototype.md` + `qa-jti-store.md`, `approval-verifier-prototype.md`,
le code `yourcut/catalogue/approval_verifier/{verifier.py,tests/test_verifier.py}`,
`yourcut/catalogue/jti_store/store.py`, `yourcut/engines/voice/consent.py`
et les phases approve/apply de `yourcut/mcp/write_path.py`.
**Aucun code modifié, aucun commit** (zone exclusive = ce fichier).
Sondes en mémoire (stdin, `PYTHONDONTWRITEBYTECODE=1`), aucun fichier de test ajouté.

## Preuve — baseline relancée

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.catalogue.jti_store.test_store
# Ran 27 tests in 1.525s — OK (10 prototype + 17 magasin)
```

Sondes de cette revue (médianes, 20 runs, cette machine) : `verify()` en cache
**8,35 ms** ; une multiplication `[L]P` **2,38 ms** ; `[8]P` 0,03 ms.
Point d'ordre mixte construit (`B + point d'ordre 2`) : `[8]P != identité`
et `[L]P != identité`, alors que `[L]B == identité` — le test sous-groupe
du plan §1 rejette bien ce que `[8]P` laisse passer. `JtiStore.consume()`
retourne un `Receipt` (`is True` → `False`, truthy → `True`), prouvé par sonde.

## Confirmé solide

- Causes racines exactes et au premier point de divergence : admission du
  point (§1), confusion authentifier/consommer (§2), ordre du callback
  (§3.2), filtre vs rejet JWKS (§3.3), absence de mémoire entre refreshs
  (§3.1). Aucune faille QA P1/P2 oubliée, aucune inventée.
- §1 : `[L]P` + rejet identité est le bon test (sonde ci-dessus) ; défense
  en profondeur `parse_jwks` + `ed25519_verify`, ré-encodage de `R` inclus.
- §3.1 : pas de cache négatif par `kid` attaquant, cooldown global — bon
  arbitrage mémoire. §3.3 : stale-if-error refusé par défaut, rationale
  révocation correct ; zéro clé retenue = erreur préserve les cas existants.
- Décisions D0–D4 explicites avec recommandations, ordre §5 défendable,
  rollback snapshot sans `git checkout/stash`, hors-périmètre §7 honnête,
  clôture §6 qui refuse de déduire lot B/C ou l'autorisation de câbler.

## Bloquants — contradictions internes / avec A1 et `jti_store`

### B1 — Chemin I + recommandation B contredit G4, le périmètre A1 et les zones §5
Le plan §0 intègre les corrections comme critères A1.1/A1.2 et §5 limite le
chemin I aux zones A1.1/A1.2. Or §2-B exige la consommation via le magasin
durable `jti_store` à la frontière apply — c'est le **lot B**, explicitement
hors A1 : G4 prescrit `jti_consumer=None` en A1.2.5 + nonce mémoire WritePath,
magasin durable au lot B. Et B exige de modifier le contrat callback en
phases (G2, zone A1.3 `write_path.py`, voire `agent_loop.py`/`server.py` pour
injecter le magasin), hors zones déclarées. Symétriquement, §2-A (callback
refusant de se construire sans consumer) contredit A1.2.5
(`jti_consumer=None` explicite). Le coordinateur doit choisir, le plan ne
peut pas clore les deux : soit tirer le lot B dans A1 (re-planifier zones,
persistance, portes), soit assumer que **A1 ne clôt pas le P1 rejeu**
(mitigation nonce mémoire seulement, rejeu après redémarrage/processus
partagé ouvert) et réécrire les critères de clôture §6 en conséquence.
En l'état, un exécutant chemin I ne peut pas satisfaire §2 + §5 + §6 à la fois.
Même famille : §3.2 corrige `as_write_path_callback`, qu'A1.2.2 retire ou
adapte au contrat G2 `(claims, proof, binding)` où la comparaison des claims
présentés est faite par WritePath lui-même — le test de burn doit être
réécrit pour le chemin I, pas seulement déplacé.

### B2 — §3.1 cooldown : trois exigences mutuellement incompatibles
Le plan exige simultanément : (a) « le premier chargement compte comme fetch
de référence », (b) `test_unknown_kid_burst_single_refresh` → total =
initial + 1, (c) le test existant `test_jwks_strict_and_bounded_refresh`
reste vert « sans modification de ses comptes » (1 puis 2 appels, horloge
factice figée à `NOW`, second appel immédiat). Avec (a) + cooldown 60 s, le
`kid` inconnu immédiat est dans le cooldown : aucun fetch, total = initial,
le test existant reste à 1 — (b) et (c) échouent. Il faut trancher et écrire
la sémantique choisie : **(i)** premier chargement = référence, test existant
adapté (comptes ou horloge avancée de 61 s), rafale = initial seul
(anti-amplification maximal, rotation servie ≤ 60 s plus tard) ; ou
**(ii)** premier refresh sur `kid` inconnu exempté, cooldown ensuite
(rafale = initial + 1, test existant inchangé), en assumant qu'un attaquant
peut forcer 1 fetch par fenêtre dès l'expiration du cache. Le plan actuel
laisse l'exécutant deviner — exactement ce que D0–D4 devaient éviter.

### B3 — §2 confond les contrats `jti_consumer` (bool) et `jti_store.consume` (Receipt)
« Succès seulement si retour `is True` (un truthy ne suffit pas, patron
`jti_store`) » : le patron `jti_store` est `signature_verified is True` en
**entrée** ; `consume()` **retourne** un `Receipt` (sonde : `is True` =
`False`). Appliquée au chemin B, la règle fait échouer toute consommation
légitime. La règle `is True` ne vaut que pour l'ancien
`jti_consumer(jti, exp) -> bool` du chemin A — le plan doit séparer les deux
contrats au lieu de les fusionner. Idem signature d'appel §2-B : elle omet
`jti` et `now` (obligatoires dans `consume(jti, *, scope, binding, sub, sid,
iat, exp, now, signature_verified)`) et décrit une « clé incluant
`iss`/`scope`/liaison », alors que la clé du magasin est l'empreinte du
`jti` seul, `scope`/liaison/`sub`/`sid`/`iat`/`exp` étant des champs de
conflit (`jti_conflict`) et `iss` absent du contrat (issuer épinglé en amont).
Plus strict que décrit, mais un exécutant codant la description produirait
un autre magasin. Enfin le code d'erreur consumer (« `approval_replay` ou
code magasin propagé ») n'est pas tranché : `JtiError.code` ≠
`ApprovalVerificationError.code`, et le callback booléen écrase la distinction.

### B4 — Point de consommation ambigu, preuves supplantées jamais brûlées
§2-B : « consommation à la frontière apply/publish » puis « revérification à
l'apply = `verify()` + `verify_consumed()` ». Si `consume` et
`verify_consumed` sont dans le même apply, leur ordre n'est pas dit et
`verify_consumed` n'ajoute rien ; si `consume` est à l'approbation (lecture
du contrat `jti_store` §2 : consommer avant apply, vérifier à l'exécution),
on retombe sur le conflit G4 que §2 prétend résoudre. À écrire en séquence
nommée phase par phase. Deux trous de rejeu résiduel non traités :
(1) **double-clic / preuve supplantée** — WritePath approuve avec la preuve 1,
un second dépôt même approbateur avec preuve fraîche 2 consomme le nonce 2
en mémoire et retourne l'approbation existante ; l'apply ne brûle durablement
que le `jti` 1. La preuve 2, jamais consommée au magasin, reste présentable
pour un ré-aperçu identique (même `plan_id`/hash) dans son TTL après
redémarrage. Idem preuve d'un plan rejeté/expiré/remplacé. Le plan doit dire
qui brûle les preuves supplantées, ou assumer la fenêtre.
(2) **échec d'apply après consommation** (révision, journal, crash) : §2 ne
traite que le crash ; un échec métier après `consume` brûle le `jti` alors
que l'approbation existe toujours au registre — le retry d'apply refusera
`approval_replay` et l'utilisateur est bloqué sans procédure (nouvelle
approbation ? mais `approval_exists`/double-clic…). Procédure et message à
prescrire, sinon l'invariant §3.2 « aucun refus ne brûle, seule une
acceptation consomme » est faux dès l'apply commencé : à reformuler
« aucun refus **avant** consommation ne brûle ».

## P2 — failles du plan à corriger avant exécution

- **Porte de câblage §0 trop faible** : « interdiction de câbler le callback
  avant clôture P1 (§6) » laisse lire qu'après le seul P1 le câblage est
  permis, alors que §6 clôt P1+P2 et renvoie aux portes A1 G1–G4. Aligner :
  pas de câblage avant clôture §6 complète **et** portes A1.
- **§1 repli mal sourcé** : « liste noire des 12 encodages (reprise de
  `consent.py`) » — `consent.py` n'a aucune liste, c'est
  `_is_small_order = [8]P == identité` (sonde), et sa suite de tests ne
  contient aucun vecteur small-order (grep : 0). Les 12 encodages sont donc
  à sourcer ailleurs (ZIP215) et à prouver, pas « repris ». Noter aussi
  qu'en chemin I, A1.1 ferme déjà la forgery QA via `[8]P` de `consent.py` :
  `[L]P` est un durcissement ordre-mixte **au-delà** de la QA — si D4 choisit
  le repli et que `test_mixed_order_point_refused` passe en `expectedFailure`,
  §6 ne doit pas déclarer « P1 fermé » sans le résiduel ordre-mixte en toutes
  lettres dans le verdict de clôture.
- **§1 performance sans critère ni cache** : sonde, `[L]P` = 2,38 ms contre
  8,35 ms de `verify()` en cache ; valider A **et** R à chaque `verify()`
  ajoute ~57 %, R seul ~29 % si A est validé une fois à `parse_jwks` et le
  résultat conservé. Le plan ne prescrit pas ce cache de validation (le dict
  `{kid: bytes}` le perd, `ed25519_verify` revalide A), ne fixe aucun budget
  (« valider D4 sur chiffres » sans seuil = décision non falsifiable), et ne
  traite pas l'amplification CPU : un présentateur non authentifié force le
  `[L]R` par preuve aux claims copiés valides, la borne de taille de preuve
  étant renvoyée en P3 §7. Prescrire : validation A cachée, budget chiffré,
  ordre des contrôles (taille → claims → sous-groupe R → équation).
- **§3.3 filtre JWKS sous-spécifié** : sondes sur le code actuel — entrée
  `null` dans un JWKS mixte → tout le document refusé (le filtre prescrit ne
  couvre que `kty`/`crv`/`use`/`alg`, pas les entrées non-mapping) ; entrée
  Ed25519 sans `kid` ou `kid` non-string → erreur document (écarter ou
  erreur ? non dit, alors que `x` illisible = écarter) ; ordre de détection
  des doublons non dit (deux entrées même `kid`, une small-order/illisible
  et une valide : écartée avant ou après le contrôle de doublon ? les deux
  lectures sont défendables, une seule doit être codée et testée) ;
  `key_ops=["sign"]` sans `use` est accepté pour vérifier (sonde) — le plan
  aligne `alg`/`use` absents mais ignore `key_ops` ; plafond « p. ex. 64 »
  entrées **totales** réintroduit un tout-ou-rien pour un issuer multi-usages
  publiant > 64 clés (plafonner les retenues ? les deux ?) ; `x` énorme est
  décodé avant contrôle de longueur (borne sur la chaîne avant décodage).
  Les constantes « p. ex. » (64, `kid` ≤ 128, preuve 8 Kio §7) doivent devenir
  des décisions chiffrées avant code.
- **§3.1 machine à états du cooldown incomplète** : interaction expiration
  TTL cache (300 s) × cooldown d'échec — cache âgé de 290 s, refresh forcé en
  échec, à 301 s le cache est expiré mais le cooldown court encore ~50 s :
  un `kid` connu fetch-t-il (rafale par l'expiration) ou refuse-t-il
  (panne prolongée même si la source est revenue) ? Non dit. Idem : source
  statique dict (pas de refresh aujourd'hui), échec du tout premier
  chargement (cooldown = 60 s de refus total ?), et verrou single-flight
  tenu pendant le fetch réseau — les `kid` connus en cache bloquent-ils
  derrière un fetch lent (timeout non chiffré dans A1.2.4) ? Réentrance
  source/horloge injectées → deadlock si verrou non réentrant. Le test de
  concurrence prescrit ne couvre ni le blocage des hits cache ni la réentrance.
- **§3.2 comparaison typée non spécifiée** : « formes canoniques JSON » sans
  paramètres (`sort_keys`, séparateurs, `ensure_ascii`, flottants `NaN`,
  entiers énormes, tuples `amr` côté WritePath vs listes signées) — deux
  implémentations « canoniques » divergeront. Spécifier la fonction exacte
  (celle de `binding_fingerprint` existe déjà dans `jti_store`) ou la
  comparaison typée valeur par valeur, avec ses cas de refus sans burn.

## P3 — robustesse / écarts

- §2-A : la construction sans consumer lève `ValueError` — le test épinglé
  production (`test_verifier.py:87`, construction directe) cassera avant
  `assertRefused` ; adaptation non listée (seuls `test_valid_proof_and_callback`
  et le helper le sont). Précédence si `allow_replay_for_tests=True` **et**
  consumer fourni : non dite. Le flag reste dans l'API production, gardé par
  le seul grep — acceptable si assumé comme tel.
- §3.3 : nouveau code `approval_jwks_unavailable` — préciser `except Exception`
  (pas `BaseException`), et que malformé vs réseau injoignable partagent ou
  non le code ; le callback/WritePath le rabattent sur `approval_unverified`,
  donc journal/métriques ne le verront pas sans changement G2.
- §5 zones chemin II : aligner la doc `alg`/`use` (§3.3) dépasse le « statut »
  annoncé pour `approval-verifier-prototype.md` ; snapshot §0 en chemin II
  sans emplacement ni manifeste (A1.0 les précise, le chemin II doit hériter
  explicitement du patron).
- §6 : la commande principale vise le package catalogue, supprimé en chemin I
  (tests déplacés A1.5.2, `test_ed25519.py` créé) — donner la commande par
  chemin ; gardes grep sans périmètre défini (« chemin de câblage »,
  `jti_consumer=None` explicite pourtant prescrit par A1.2.5 : la garde
  contredit A1 tant que B1 n'est pas tranché) ; mesure perf avant/après sans
  protocole (runs, médiane, machine) — les chiffres QA 0,021 s et sonde
  8,35 ms montrent l'écart inter-machines, seul le ratio compte.

## Décisions à ajouter / amender avant code

| # | Décision | Recommandation |
|---|---|---|
| D0′ | Chemin I : lot B tiré dans A1, ou P1 rejeu assumé ouvert en A1 (nonce mémoire) avec clôture §6 réécrite | Assumer ouvert en A1 sauf ordre contraire ; ne pas déclarer P1 rejeu fermé par A1 |
| D5 | Séquence exacte approve/apply/publish : où `consume`, où `verify_consumed`, qui brûle les preuves supplantées/rejetées, procédure après échec d'apply post-consommation | Écrire la séquence phase par phase ; brûler ou assumer la fenêtre TTL des supplantées |
| D6 | Sémantique cooldown : (i) premier chargement = référence + test adapté, ou (ii) premier refresh exempté | (i), anti-amplification maximal |
| D4′ | Budget perf `[L]P` chiffré + validation A cachée à `parse_jwks` ; source des 12 vecteurs si repli | Budget en ratio de `verify()` ; vecteurs ZIP215 prouvés, pas « repris de consent.py » |

## Non vérifié / hors périmètre

- Aucun émetteur ni JWKS réel (lot C) : comportement réseau du fetch
  (timeout, taille, redirections) toujours à auditer au câblage A1.2.4.
- Durabilité réelle du magasin (fsync, inter-processus, intégrité
  d'instantané — cf. `qa-jti-store.md` F2/F3) : non re-prouvée ici, le plan
  la suppose via le contrat, ce qui renforce B1/D0′.
- Conformité ZIP215 au-delà des sondes ci-dessus, timing du scalarmult
  Python (données publiques, risque jugé faible par la QA, non mesuré).

## Verdict

Plan **sain dans ses causes racines et ses corrections unitaires**, mais
**non exécutable tel quel** : B1 (chemin I contre G4/lot B/zones), B2
(cooldown incompatible avec ses propres tests) et B3 (contrat `Receipt`
contre `is True`) forcent l'exécutant à deviner sur les trois points les
plus sensibles. Trancher D0′/D5/D6/D4′, corriger B3/B4 et les P2, puis
exécuter dans l'ordre §5 — qui, lui, tient.
