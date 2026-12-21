# QA critique — `plan-corrections-qa-verifier.md` (critic-loop)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun plan modifié, aucun code touché, aucun commit.** Lecture croisée :
`plan-corrections-qa-verifier.md` (le plan corrigé, ci-dessous « le plan »),
`qa-plan-corrections-verifier.md` (B1–B4, P2, D0′/D5/D6/D4′),
`qa-plan-lot-a1.md` + `plan-lot-a1-verificateur.md` (G1–G4, zones §5),
`qa-jti-store.md` (F1–F7), et le code actuel
`yourcut/catalogue/approval_verifier/verifier.py`,
`yourcut/catalogue/jti_store/store.py`, `yourcut/mcp/write_path.py`
(approve/apply), `yourcut/export/publish.py`. Angles critic-loop :
exactitude, cas limites, sécurité/approbation, cohérence entre chemins,
échec sur l'appareil réel. Sondes en mémoire, `PYTHONDONTWRITEBYTECODE=1`.

## Verdict

**Conditionnel — le plan ferme B1, B2 et l'essentiel de B3/B4 sur le
papier, et ses décisions par défaut sont les bonnes ; mais il ne doit
pas être exécuté tel quel : son contrat de consommation lot B repose
sur une affirmation fausse sur `VerifiedApproval` (le `sid` brut y est,
et l'objet est forgeable), la valeur `tool` de la liaison est
contradictoire avec G1=T1, l'extension `burn` du magasin est un nom
sans sémantique, et la séquence §3 n'est pas projetée sur les trois
chemins qu'elle prétend couvrir (II, I-A1, publish).** Aucun bloquant
d'origine n'est oublié ; ce sont des défauts de second ordre, dans les
corrections elles-mêmes. **4 bloquants (§2) + les P2 (§3) à corriger
dans le plan avant code**, par son propriétaire.

## 1. Vérifié correct (passe exactitude)

Baseline relancée : `approval_verifier` + `jti_store` = **27 tests OK**
(2,580 s, cette machine) — conforme au plan.

- **B1 fermé proprement** : séparer les clôtures I-A1 / I-B / II,
  assumer le rejeu durable ouvert en A1, déplacer le garde-fou vers le
  câblage (`replay_backend`) plutôt que la construction — c'est la
  bonne cause racine, et les formulations de verdict §7 sont honnêtes.
- **B2/D6 fermé** : sémantique (i) unique, test existant adapté et
  listé, rafale = initial seul, machine à états cache × cooldown
  complète sur les cas demandés par la QA.
- **B3 fermé dans son principe** : `is True` en entrée, `Receipt` en
  sortie, clé = empreinte du `jti` seul, champs de conflit exacts
  (vérifiés `store.py:208-275`), codes d'erreur mappés, contrat typé
  lot B contre callback booléen A1.
- **B4/D5 fermé dans son principe** : invariant reformulé correct,
  séquence nommée, pas de `consume` à l'approbation, preuves
  supplantées brûlées et non consommées (le raisonnement
  `verify_consumed` est juste), fenêtre §3.3 assumée par écrit —
  le tombstone `plan_id` invoqué existe bien (`write_path.py:479`,
  1154-1157, 1285).
- **§4/§6** : source ZIP215 corrigée, portée `[L]P` honnête, ordre des
  contrôles et borne 8192 octets promus, budget en ratio, filtre JWKS
  ordonné avec constantes décidées, `key_ops` couvert, doublons jugés
  après filtrage.

## 2. Bloquants — à corriger dans le plan avant exécution

### B1′ — §2.1 : `verifier.consume(verified, …)` repose sur deux affirmations fausses

Le plan écrit : « `sid` ne quitte pas le vérificateur :
`VerifiedApproval` ne porte aujourd'hui que `sid_sha256` » et prescrit
`verifier.consume(verified, expected, now)` qui « encapsule
`jti/sub/sid/iat/exp` ». Au code : `VerifiedApproval.claims = c`
(`verifier.py:343`), le dict de claims signé **complet, `sid` brut
inclus** (et `iat`, absent des champs typés — c'est de là que
`consume` devrait le tirer). Donc soit le `sid` quitte bien le
vérificateur (et tout journal qui sérialise `verified.claims` le
fuit), soit, si on retire `claims`/`sid` comme le plan le suppose,
`consume(verified)` ne peut pas reconstruire l'appel magasin sans un
cache interne d'état — non spécifié (durée, borne mémoire, redémarrage
entre approve et apply).

Pire : `VerifiedApproval` est un `dataclass(frozen=True)` public,
constructible par n'importe quel appelant interne avec des claims
arbitraires. Un `consume(verified, …)` qui pose
`signature_verified=True` sans re-vérifier la preuve transforme
l'objet en capacité de brûler n'importe quel `jti` — exactement le
défaut « paramètre déclaratif » que le magasin refuse en entrée.
La séquence §3.1 re-vérifie la preuve enregistrée à l'apply, mais le
contrat §2.1 prescrit ne prend pas la preuve en argument : un
exécutant fidèle au contrat contourne la séquence.

Correction à écrire : `consume(proof, expected, now)` (re-`verify()`
interne, puis magasin) ou jeton opaque non constructible émis par
`verify()` ; décider le sort de `claims` dans `VerifiedApproval`
(retrait du `sid`, ou assumption écrite + interdiction de journaliser
l'objet, testée). Même remarque pour `verify_consumed(verified, …)`.

### B2′ — `ExpectedBinding.tool` optionnel contredit G1=T1 et laisse publish sans liaison

§2.1 : « `ExpectedBinding.tool` devient `Optional[str]` (aligné
G1=T1 et `binding_fingerprint(tool=None)`) ». Or T1, dans le plan A1,
lie la preuve à `tool="yourcut.plan_preview"` (constante), pas à
`None` ; et `verify()` compare `_check_str(c, "tool") != want`
(`verifier.py:305-311`) : avec `want=None`, toute preuve signée
portant un `tool` chaîne est refusée, et une preuve sans `tool`
chaîne aussi. Le plan ne dit pas si `tool=None` signifie « ne pas
contrôler », « exiger `plan_preview` », ou « exiger l'absence » — trois
sécurités différentes, et la première rouvre la liaison outil que T1
avait fermée à sa manière. Symétriquement, `binding_fingerprint`
exige `plan_id/project_id/approval_level/actor_id` : pour le scope
publish, le plan §3.1.4 dit « même séquence », mais `publish.py` n'a
ni `plan_id` au sens WritePath ni `actor_id`/`approval_level` dans son
flux approve/publish (preuve stockée dans l'événement journal
`publish.approved`, `publish.py:320`, re-vérifiée depuis le journal à
la publication, nonce contrôlé sur les événements). La construction
de l'`ExpectedBinding` publish, le double-clic et le remplacement y
sont indéfinis. À écrire : valeur exacte de `tool` par scope dans
`verify()` **et** dans `binding_fingerprint` (elles doivent coïncider
ou diverger en connaissance de cause), et projection phase par phase
sur `publish.approve`/`publish.publish`, avec sa commande de tests
(absente du §7 I-B).

### B3′ — Extension `burn` : un nom, pas une sémantique de magasin

§3.2 prescrit `store.burn(...)` → `Receipt(status="burned")`,
`verify_consumed` → `jti_revoked`, re-présentation → `approval_replay`
/ `jti_conflict`. Non spécifié, alors que chaque point est un choix
que l'exécutant devinera : idempotence du double burn (même liaison,
`already=True` ?), burn après `consume` (refus ? conversion ?),
`consume` après burn avec liaison différente (conflit prime, comme
`_refuse_existing` ?), burn d'une preuve **expirée** (raisons
`expired_replaced`/`rejected` : `consume` refuse l'expirée sans
enregistrer, `store.py:235-238` — `burn` doit-il l'accepter, et
jusqu'à quand, sinon la raison est morte), validation de `reason`,
champs `consumed_at`/`revoked_at` du reçu `burned`, capacité (les
burns comptent-ils dans les 10 000, purge après `exp+skew` comme les
autres ?), et compatibilité d'instantané : `_STATUSES =
{"consumed","revoked"}` (`store.py:83`), un statut `burned` casse
`from_json` des instantanés existants et exige un bump de version ou
une migration — rien n'est dit.

Question préalable à trancher dans le plan : le magasin a **déjà** un
tombstone pré-consommation, `revoke()` avec liaison complète
(`store.py:312+`), dont le seul défaut connu est le diagnostic
`verify_consumed` → `approval_unverified` au lieu de `jti_revoked`
(F6 de `qa-jti-store.md`, parce que le contrôle `consumed_at is None`
précède le contrôle de statut, `store.py:297-301`). Réutiliser
`revoke` + corriger F6 donne la même garantie sans nouveau statut ni
rupture d'instantané ; si le plan veut `burned` distinct (audit des
raisons), il doit le justifier contre cette alternative et spécifier
la sémantique complète ci-dessus, tests de transition inclus
(burn→consume, consume→burn, burn→burn, burn expiré, snapshot v1/v2).

### B4′ — La séquence §3 n'est pas projetée sur les chemins II et I-A1

§7 ordonne « 2) `verify()` pure + séquence/burn §3 (même refactor, ne
pas séparer) » pour tous les chemins, mais §8 zone II ne contient que
le prototype catalogue et §7 chemin II ne lance que `test_verifier` :
les tests §3 (`test_double_click_fresh_proof_burned_first_still_applies`,
`test_apply_failure_after_consume_requires_new_preview`, …) vivent
dans WritePath et le magasin, hors zone II. En chemin II, qu'est-ce
qui de §3 s'applique ? (Le callback catalogue corrigé
vérifier→comparer→consommer, §1.3 — mais alors le double-clic, les
supplantées et l'échec post-consommation y sont hors périmètre, à
écrire, sinon la clôture II §7 « prototype durci » laissera croire §3
couvert.)

En I-A1, §3.1 dit « remplacer consommer/brûler au magasin par nonce
mémoire » — ce n'est pas une séquence. Au code actuel, le nonce de la
preuve 1 est ajouté **à l'approbation**, après journalisation
(`write_path.py:1021`), et celui de la preuve 2 du double-clic aussi
(`:979`, déjà en place : le plan présente comme nouveau un burn
mémoire qui existe). Ce qui manque à écrire pour I-A1 : l'ordre exact
nonce/journal/registre dans chaque branche (première approbation,
double-clic, autre approbateur — aujourd'hui le refus
`approval_exists` ne brûle pas le nonce, conforme §3.1, mais non
testé au niveau plan), et le résiduel précis : après redémarrage, la
preuve 2 supplantée redevient présentable pour le même `plan_id` —
mais le plan en attente est lui aussi perdu au redémarrage, donc la
fenêtre réelle suppose un re-aperçu produisant le même `plan_id`/hash,
ce que §1.1 ne démontre pas. Le résiduel I-A1 doit être énoncé au
niveau de ce qui est réellement rejouable, pas seulement « rejeu
durable ouvert ».

## 3. P2 — failles à corriger avant exécution

- **Gardes grep §7 encore impossibles telles qu'écrites** (récidive
  P1-b du plan A1) : `grep allow_replay_for_tests … | grep -v /tests/`
  en chemin II rendra au minimum la définition du paramètre dans
  `verifier.py` — jamais 0 ; `grep jti_consumer yourcut/mcp/
  yourcut/export/` en chemin I inclut `yourcut/mcp/tests/`, où le
  symbole peut légitimement rester en test négatif. Réécrire avec
  périmètres et sorties attendues exactes, vérifiées sur l'arbre.
  Idem `replay_backend` : « exactement la déclaration » sans dire
  combien de lignes ni dans quelle fabrique — la fabrique
  `make_production_verifier()` du plan A1 vit dans
  `yourcut/mcp/approval_verifier.py`, pas dans `server.py`/
  `agent_loop.py` où la garde cherche ; nommer la fonction, sa
  signature et le fichier, ou la garde ne prouve rien.
- **Cooldown §5 : horloge monotone = changement d'API non budgété.**
  Le vérificateur n'a qu'une horloge injectée (murale, claims). Ajouter
  l'horloge monotone touche le constructeur, `make_test_verifier()`,
  les tests d'expiration et le câblage A1.3 — adaptations non listées
  (seul `test_jwks_strict_and_bounded_refresh` l'est). Et la « lecture
  rapide sans verrou si cache frais et `kid` connu » lit deux champs
  (`_keys`, `_fetched_at`) sans instantané atomique : un lecteur peut
  voir le nouvel horodatage avec les anciennes clés (ou l'inverse) —
  prescrire un tuple immuable `(clés, fetched_at, last_fetch_at)`
  remplacé en une assignation. Le timeout 3 s / 64 Kio n'est
  imposable qu'au fetch `urllib` de production, pas à une source
  callable injectée : le dire, et borner ce que le test
  `test_cache_hit_not_blocked_by_slow_fetch` prouve réellement. La
  garde de réentrance par drapeau de thread est contournée par le
  chemin rapide (hit cache pendant un fetch réentrant) : acceptable
  ou non, à écrire. Enfin 64 Kio de réponse contre 256 entrées
  scannées (§6.1) : un JWKS légitime de 256 clés dépasse 64 Kio —
  aligner les deux constantes ou assumer que 256 est théorique.
- **Filtre JWKS §6.1** : les plafonds 256 entrées / 64 retenues en
  **erreur document** réintroduisent le tout-ou-rien que la QA P2
  reprochait au « p. ex. 64 » — borné et assumé, mais la clôture doit
  le porter comme résiduel (issuer > 64 clés Ed25519 de signature =
  refus total), pas seulement « un issuer réel reste très en deçà ».
  Validation de sous-groupe de jusqu'à 64 clés retenues à chaque
  fetch : ~64 × `[L]P` ≈ 150 ms au premier chargement et à chaque
  refresh forcé (cooldown-bounded, mais le budget §4 ne couvre que
  `verify()`) — chiffrer ou borner les retenues validées. Entrée sans
  `kty` mais `crv=Ed25519` : écartée par l'étape 2, non dit.
  `x` de 43 caractères avec bits de traînage non canoniques : le
  ré-encodage doit le rejeter, test à nommer.
- **Perf §4** : « le chemin vérificateur ne revalide pas A » suppose
  une API interne clé-validée dans `core/ed25519.py` (G3) que ni le
  plan ni le plan A1 ne spécifient — si le vérificateur appelle
  `ed25519_verify(A_bytes, …)` public, A est revalidée et le ratio
  passe à ~1,57, au-delà du budget 1,35 : spécifier la fonction
  interne et qui peut l'appeler (sinon elle devient un contournement
  du contrôle de sous-groupe pour tout appelant). Marge du budget :
  +29 % mesuré contre 1,35 — sur une machine partagée entre agents,
  la médiane de 5 lots peut franchir le seuil sans régression réelle ;
  prévoir le protocole de re-mesure avant décision D4′.
- **Comparaison canonique §6.3** : la fonction esquissée lève au lieu
  de refuser sur des claims présentés pourtant plausibles côté
  WritePath — sondes : chaîne avec surrogate isolé →
  `UnicodeEncodeError` sur `.encode("utf-8")` (`ensure_ascii=False`) ;
  entier de 5 000 chiffres → `ValueError` (limite 4 300) ; imbrication
  profonde → `RecursionError` probable. La validation récursive
  préalable annoncée doit borner profondeur et taille des entiers et
  attraper ces exceptions en refus sans burn, tests nommés. Les
  claims **présentés** ne sont bornés par aucune taille (seule la
  preuve l'est, §4).
- **Contrat typé lot B contre entrées non typées de `verify()`** :
  §9 relègue `scope` non-hashable en P3 non repris, mais en lot B le
  callback booléen qui attrapait `Exception` disparaît : sonde,
  `c["scope"] = []` → `TypeError` sur `not in MAX_TTL`
  (`verifier.py:282`), et claims JSON avec entier de 5 000 chiffres →
  `ValueError` plain, **non** attrapé par
  `except (UnicodeDecodeError, JSONDecodeError)`. Un présentateur non
  authentifié obtient un crash non codé au lieu d'`approval_unverified`
  — à promouvoir dans ce plan (validation de types avant tout `in`,
  `except ValueError` borné au parsing), de même que `v=1.0` accepté
  (`1.0 == 1`, seul `bool` est exclu) alors que §6.3 le refuse côté
  comparaison : incohérence à trancher.
- **Échec post-consommation §3.4** : la procédure (retirer
  l'approbation, tombstoner, code `approval_consumed_apply_failed`)
  n'est rattachée à aucune API existante (`approvals.consume` et le
  tombstone vivent dans `_execute_apply`, après consommation du plan)
  ni à un événement journal — un crash entre `consume` magasin et le
  retrait laisse l'état que §3.4 interdit, sans réconciliation au
  redémarrage. Le cas « échec après lot atomique, avant commit
  journalisé » n'est pas distingué du commit : le rejeu d'idempotence
  ne retourne un résultat que si le commit est enregistré ; sinon
  nouvel aperçu = risque de double application de la même mutation.
  Et un échec de `verify_consumed` juste après `consume` (borne
  `exp`, révocation de session entre les deux) n'est pas routé vers
  §3.4 alors qu'il est post-consommation.
- **Remplacement inbox §3.2 contre §3.1** : « brûler l'ancienne avant
  de poser la nouvelle » dans l'inbox, mais §3.1 refuse de brûler la
  preuve d'un autre approbateur (`approval_exists`). Un dépôt inbox
  d'un autre `sub` pour le même plan brûlerait donc la preuve
  légitime déposée avant tout contrôle d'approbateur — déni de
  service local, ou contradiction : trancher qui peut déposer, et
  l'ordre vérifier-nouvelle → brûler-ancienne → basculer quand la
  nouvelle échoue ensuite aux contrôles registre (les deux preuves
  sont perdues ; récupération = nouvelle approbation, à écrire).
  Crash entre burn et bascule : ancienne preuve brûlée mais toujours
  dans l'inbox/registre — état à spécifier.
- **Journal** : §2.1 « journal/métriques : empreintes seulement,
  jamais `jti/sid/preuve` en clair » — or WritePath journalise le
  `nonce` en clair à l'approbation (`write_path.py:1015`, et
  `nonce == jti`), et publish journalise la preuve entière
  (`publish.py:320`). Le plan ne liste ni le retrait ni le test ; en
  I-B ces fichiers sont en zone, l'oubli est donc dans le périmètre.
- **`jti` 16–128** : la fixture actuelle mint `jti-00000001`
  (12 caractères, `fixtures_test_only.py:60,64`) — adaptation non
  listée, les tests existants casseront avant les nouveaux. Et
  l'entropie ≥ 128 bits n'est exigée que du double de test ; côté
  émetteur réel (lot C), aucun critère de clôture ne l'exige (F3 de
  `qa-jti-store.md` reste ouvert sans propriétaire).
- **Mapping d'erreurs §2.1** : `invalid_argument` → 
  `jti_store_unavailable` masque les erreurs de programmation
  (liaison mal formée, `scope` hors allowlist par bug de câblage) en
  panne transitoire réessayable ; distinguer cause journalisée et
  conduite appelant (retry interdit sur `invalid_argument`).
  `approval_consumer_unavailable` (§2.2) et `jti_store_unavailable`
  (§3.2) coexistent sans table unique des codes par chemin.

## 4. P3 — robustesse / écarts

- Snapshot §0 « copie hors dépôt » contre patron A1.0 (`.cache/`
  ignoré dans le dépôt, cf. `qa-plan-lot-a1.md`) : aligner le texte
  sur le patron réellement retenu, emplacement et rétention compris.
- §5, cache frais + refresh forcé en échec : les `kid` connus
  continuent d'être servis jusqu'à expiration du TTL — c'est un
  stale-if-error borné, alors que D3 dit « stale-if-error **non** ».
  Écrire la distinction (frais servi, expiré jamais) dans D3.
- Rotation pendant cooldown : le présentateur « réessaie » (§5) —
  au niveau inbox/approve, réessayer suppose une preuve encore
  valide et un geste utilisateur ; le test prescrit est au niveau
  vérificateur seulement.
- §7 I-B lance `yourcut.catalogue.jti_store.test_store` alors que §8
  prévoit la promotion du magasin hors catalogue, emplacement « à
  trancher avant code » : la commande de clôture dépend d'une
  décision non prise — la trancher dans le plan ou donner les deux
  commandes.
- §3.3, preuve bearer jamais acceptée : la mitigation « liaison
  exacte au plan » n'empêche pas un tiers en possession de la preuve
  de la présenter lui-même pour le même plan (l'approbateur est dans
  la preuve, pas dans le présentateur) — c'est le modèle bearer,
  à assumer en une phrase plutôt qu'en mitigation.

## 5. Décisions à ajouter / amender avant code

| # | Décision | Recommandation |
|---|---|---|
| D7 | Contrat de consommation : `consume(proof, expected, now)` re-vérifiant, ou jeton opaque ; sort de `claims`/`sid` dans `VerifiedApproval` | `consume(proof, …)` ; retirer `sid` de l'objet retourné ou interdire sa journalisation par test |
| D8 | Valeur exacte de `tool` par scope (verify + binding), liaison publish complète | `tool="yourcut.plan_preview"` en write (T1), valeur publish nommée ; jamais `None` ambigu |
| D9 | `burn` nouveau statut spécifié + snapshot v2, ou réutilisation de `revoke` + correction F6 | Réutiliser `revoke` sauf besoin d'audit des raisons démontré |
| D10 | Projection §3 par chemin (II : hors périmètre écrit ; I-A1 : séquence nonce exacte ; publish : phases + tests) | Table chemin × branche avant tout code |
| D11 | API interne clé-validée `core/ed25519.py` et ses appelants autorisés | Fonction privée au vérificateur, pas publique |

## 6. Non vérifié / hors périmètre

- Aucune exécution des corrections (plan seulement) ; émetteur/JWKS
  réels (lot C), durabilité magasin (fsync, inter-processus, F2/F3),
  comportement sur appareil réel et GUI d'approbation.
- Performance `[L]P` non re-mesurée ici (chiffres QA repris) ;
  conformité ZIP215 au-delà des vecteurs à prouver §4.
- État des zones partagées au moment de l'exécution (arbre en
  mouvement, autres agents) : réservations à revérifier avant code.

## Verdict final

Plan **sain dans ses arbitrages** — D0′/D5/D6/D4′ sont adoptés dans le
sens recommandé par la QA et B1/B2 sont réellement fermés — mais
**non exécutable tel quel** : B1′ (contrat `consume(verified)` fondé
sur un `sid` prétendument absent et un objet forgeable), B2′ (`tool`
optionnel contre T1, publish sans liaison), B3′ (`burn` sans
sémantique ni compatibilité d'instantané) et B4′ (séquence non
projetée sur II/I-A1/publish) feraient deviner l'exécutant sur les
points les plus sensibles, et les gardes grep §7 échoueraient à la
clôture. Trancher D7–D11, corriger les P2, puis exécuter dans
l'ordre §7 amendé — qui, lui, tient.
