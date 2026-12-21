# QA — plan lot A1 vérificateur (critic-loop, lecture seule)

Date : 2026-12-21. Périmètre relu : `plan-lot-a1-verificateur.md`,
`plan-agent-loop-approbation.md` (§3–§9), `approval-verifier-prototype.md`,
`qa-approval-verifier.md`, `qa-jti-store.md`, prototype
`yourcut/catalogue/approval_verifier/` et code actuel (`agent_loop.py`,
`server.py`, `approve.py`, `write_path.py`, `engines/voice/consent.py`,
`export/publish.py`). Focus demandé : portes G1–G4, `jti`, small-order.
**Aucun code modifié, aucun commit** (zone exclusive = ce fichier).

## Verdict

Plan **exécutable après corrections de cadrage** : baseline exacte,
diagnostic G1/G2/G4 juste, choix de base Ed25519 (consent) juste.
Mais 3 points doivent être fermés **avant** A1.1, sinon l'exécutant
devinera ou la clôture §6 sera fausse : (P1-a) les constats de
`qa-approval-verifier.md` ne sont pas disposés un par un dans la
promotion A1.2 ; (P1-b) la garde grep §6 est impossible telle
qu'écrite (lot B) ; (P1-c) A1.5 sous-énumère les appels
`inbox.approve(plan)` des tests de sécurité, avec risque de
« corriger » en rouvrant l'approbation déclarative. Détail ci-dessous.

## Preuves relancées (lecture seule, `PYTHONDONTWRITEBYTECODE=1`)

```bash
python3 -m unittest yourcut.catalogue.approval_verifier.tests.test_verifier \
  yourcut.engines.voice.tests.test_consent_signature
# Ran 28 tests — OK            (conforme plan §1)

python3 -m unittest yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security yourcut.mcp.tests.test_write_path
# Ran 57 tests — FAILED (failures=4, errors=4), tous approval_unverified
#                              (conforme plan §1)
```

Sondes en mémoire (aucun fichier écrit) :

```
proto  ed25519_verify(identité, b"anything", identité||32×0x00) = True
consent _ed25519_verify(identité, b"anything", identité||32×0x00) = False
parse_jwks prototype : clé identité (01 00…00) ACCEPTÉE dans le JWKS
```

État git des zones du plan confirmé : `agent_loop.py`, `approve.py`,
prototype non suivis ; `write_path.py`, `server.py`, `consent.py`
modifiés. `.cache/` est bien ignoré (`.gitignore:2`) : le snapshot
A1.0 proposé ne risque pas un commit accidentel.

## Confirmé solide

- **Baseline et chaîne causale** exactes, numéros de ligne à ±5 près
  (arbre en mouvement : ex. `tool` figé à `agent_loop.py:264`, pas 269).
- **Divergences Ed25519 §2** vérifiées au code : coordonnées
  `(X,Y,T,Z)` vs `(X,Y,Z,T)`, small-order présent seulement dans
  consent (`_is_small_order`, `consent.py:262-263,303`), ré-encodage
  de A seulement dans le prototype (`verifier.py:129-130`), fixture
  signant via les privés. La 3e copie `catalogue/p0_voix/consentement.py`
  a aussi son contrôle petit-ordre (`_petit_ordre`, l. 241) : la
  laisser hors périmètre n'ouvre pas la forgery identité.
- **G4 (ne pas câbler `jti_consumer`) : raisonnement juste.** Verify
  est appelé à l'approbation (`write_path.py:876-878` via
  `_verify_approval_proof`) puis revérifié à l'apply
  (`write_path.py:1198-1206`, `tool=approval.tool`) ; consommer au
  premier appel tuerait le second. L'anti-rejeu mémoire suffit en A1
  pour une raison que le plan pourrait expliciter : le plan en
  attente est local à l'instance WritePath (un second processus ne
  connaît pas le `plan_id`), la preuve est liée au `plan_id`, et
  `exp ≤ expiration du plan` (600 s, `core/plan.py:66`) borne la
  fenêtre. Le nonce n'est ajouté qu'après journalisation réussie
  (`write_path.py:1021`), donc un échec journal ne brûle pas la preuve.
- **Tautologie `approver_id` (G4)** : sûre, car le vérificateur impose
  `approver_id == "user:" + sub` sous signature et WritePath impose
  `approver_id != pending.actor_id` ; le pré-filtre claims ne décide rien.
- **Rollback §7** : coupe-circuit `None` une ligne, jamais de
  `git checkout` sur arbre partagé, formats croisés fail-closed —
  cohérent avec l'état git réel.
- **Honnêteté de clôture** : A1 ne prouve ni l'émission Quantum (lot C)
  ni les actions sans plan (A2) ; le plan le dit partout où il faut.

## Portes G1–G4 — critique une par une

### G1 (liaison `tool`) — T1 acceptable, justification à corriger

- Sécurité mutation : T1 tient. À l'apply, les opérations présentées
  sont re-hashées et l'état proposé comparé (`write_path.py:1265-1278`) :
  appliquer le même plan via un autre outil produit la même mutation,
  et `approval_level` reste contrôlé séparément à l'apply. L'humain
  approuve un diff, pas un nom d'outil.
- **Mais « le nom d'outil reste dans le label/journal » est faux au
  code actuel** : avec T1, `plan_approved` journalisera
  `tool="yourcut.plan_preview"`, le payload `timeline_apply` ne porte
  aucun `tool`, son `label` est générique (« Montage MCP (N
  opération(s)) », `write_path.py:790`), et le `label=f"Montage MCP
  ({name})"` de `server.py:999` est reçu par `_apply_plan_locked`
  puis **jamais utilisé**. T1 = perte d'audit de l'outil d'écriture
  réel. Le coordinateur doit soit l'assumer explicitement, soit
  ajouter le champ au journal dans A1 (fichiers déjà dans la zone :
  `agent_loop.py`/`write_path.py`) + test de journal.
- Conséquences non dites : le paramètre `tool` de
  `_ingest_plan_approval` devient mort (le retirer, pas le laisser
  trompeur) ; le test négatif §6 doit inclure `claims.tool =
  "clip.trim"` (outil d'écriture) refusé, sinon T1 n'est pas prouvé ;
  un appelant direct `wp.approve(tool=None)` (défaut actuel) devient
  impossible avec vérificateur (binding `tool=None` ≠ claims) — à
  documenter comme rupture de contrat interne.

### G2 (contrat callback) — bonne direction, 3 précisions

- Le binding par appel résout le vrai problème (callback figé à la
  construction, plans multiples, concurrence). L'égalité des claims
  présentés (prototype) devient redondante **si** le binding couvre
  tout : le plan liste plan/hash/projet/approbateur/niveau/outil +
  acteur, scope codé en dur, et le vérificateur contrôle
  `v/exp/jti/TTL` en interne — l'écrire noir sur blanc, sinon un
  relecteur réintroduira la comparaison après consommation (bug P2
  de `qa-approval-verifier.md`).
- `export/publish.py` garde le contrat 2 arguments et **rattrape**
  `TypeError` en `False` (`publish.py:217-222`) : passer par erreur
  le vérificateur production (3 arguments) à publish = refus
  silencieux fail-closed, pas de faille, mais le plan doit interdire
  explicitement ce partage jusqu'au lot B. De même « retirer **ou**
  adapter `as_write_path_callback` » (§4.2.2) doit devenir « retirer » :
  le conserver garde un piège binding figé + burn `jti` accessible.
- Le binding en `dict` libre doit être validé côté vérificateur
  (clés/types, `actor_id` présent) en `False` propre, et l'horloge du
  throttle JWKS doit être la même horloge injectée que celle des
  tests/WritePath — A1.5 ne dit pas comment `make_test_verifier()`
  reçoit l'horloge, alors que les tests d'expiration en dépendent.

### G3 (surface signature) — juste, garde trop étroite

- Extraire depuis consent + alias historiques : les imports réels
  (`engines/voice/__init__.py`, tests voix important
  `_ed25519_sign/_ed25519_verify` depuis `consent`) restent inchangés,
  vérifié par grep.
- La garde « `ed25519_sign` absent de `approval_verifier.py` » ne
  couvre pas le reste de `yourcut/mcp/` : étendre le grep à tout le
  code MCP production (`server.py`, `agent_loop.py`, `approve.py`
  inclus). Le risque réel reste faible (sans seed ni JWKS injecté, une
  signature maison est refusée par l'issuer épinglé), mais la garde
  doit prouver ce que le plan affirme.
- Contrat de `core/ed25519.py` à spécifier avant codage : `verify`
  rend `False` sur **toute** entrée malformée (types compris — le
  consent actuel lève `TypeError` si `public=None`), `sign/public`
  lèvent sur seed invalide. Tests de types, pas seulement de longueurs.

### G4 (`jti`) — juste, deux angles morts de cycle de vie

- **Preuve expirée après approbation enregistrée = plan coincé.**
  `_ingest_plan_approval` ne ré-ingère que si
  `wp.approval_status(plan_id) is None` (`agent_loop.py:917`) : si
  l'agent applique après `exp` de la preuve (plan encore valide),
  l'apply refuse, et redéposer une preuve fraîche dans l'inbox
  (remplacement A1.4) ne sert à rien — WritePath garde l'ancienne
  approbation jusqu'à expiration du plan. Borné (≤ 600 s, nouvel
  aperçu ensuite) et fail-closed, mais le plan §5.7 du plan agent-loop
  promettait « nouvelle assertion sur le même plan » : A1 doit soit
  implémenter le remplacement d'approbation expirée, soit annoncer
  la limite + test de non-récupération assumée. Même famille :
  rotation/révocation JWKS entre approbation et apply.
- `verify()` public avec `jti_consumer=None` par défaut reste
  rejouable pour tout futur appelant direct : documenter dans le
  module promu que `verify` seul n'est **pas** l'anti-rejeu (c'est le
  nonce WritePath), et exiger `jti_consumer=None` explicite à la
  construction production (le plan le prévoit, le tester).

## Small-order — le point dur, bien traité, tests à durcir

- La forgery identité du prototype est réelle (sonde ci-dessus,
  P1 de `qa-approval-verifier.md`) et la base consent la bloque
  (`[8]P == identité` rejeté pour A **et** R). Le choix §2 est le bon.
- **Manque §6** : aucun test négatif « clé identité **dans le JWKS** +
  preuve forgée `R=identité, S=0` refusée par le vérificateur complet ».
  Le §6 ne teste que la clé hors JWKS. Ajouter ce cas en A1.2, et
  décider si le validateur de clé publique (G3) rejette le small-order
  dès `parse_jwks` (défense en profondeur recommandée : aujourd'hui
  `parse_jwks` accepte l'identité, seul `verify` la rattrape).
- Vecteurs limites à inclure en A1.1 : encodages `x=0, signe=1`
  (`y=1` et `y=q-1`) pour A et R. Le décodeur consent contrôle
  `x == 0 and sign` **après** le retournement `x = q - x`, donc ce
  contrôle ne se déclenche jamais tel quel ; ce sont le small-order
  et le ré-encodage qui rattrapent. Corriger l'ordre du contrôle
  pendant l'extraction plutôt que dépendre des filets, et le prouver
  par vecteur. Représentants d'ordre 2/4/8 en plus de l'identité.
- Résiduel assumé à écrire : équation cofactorless RFC 8032,
  conformité ZIP215 / composantes small-order mixtes non traitées ;
  acceptable pour un issuer de confiance, pas une preuve formelle.

## Failles de cadrage (à corriger dans le plan avant exécution)

### P1-a — Constats QA prototype non disposés dans A1.2

A1.2 ne reprend que le refresh throttlé. Les autres constats de
`qa-approval-verifier.md` entreraient en production sans décision :
JWKS mixte (une clé RSA refuse tout le document — cas réel d'issuer
multi-usages), cache expiré + source en échec (exception non codée,
pas de stale), aucune borne de taille (preuve, claims surnuméraires,
nombre de clés, `amr`), `v=1.0` accepté, `scope` non-hashable →
`TypeError`, `alg`/`use` absents acceptés contre la doc. Chacun :
corriger en A1.2 ou assumer par écrit avec test. La borne de taille
de preuve doit vivre dans `verify()` (pas seulement l'inbox A1.4) :
`wp.approve` direct reste une entrée non bornée.

### P1-b — Garde grep §6 impossible telle qu'écrite

`grep mint_approval_proof` hors tests ne rendra jamais 0 :
`export/publish.py` a son propre `mint_approval_proof` (lot B,
explicitement non touché §5). Idem `approval_key` : présent aussi
dans `catalogue/agent_105/publish_checks.py`. L'exécutant échouera
la clôture ou touchera des fichiers hors zone. Réécrire les gardes
avec exclusions nommées (publish lot B, agent_105) et le résultat
attendu exact, vérifié sur l'arbre actuel avant A1.1.

### P1-c — A1.5 sous-énumère les appels tests à adapter

`test_agent_loop_security.py` appelle `inbox.approve(plan_id)` sans
preuve aux lignes 174, 193, 209, 252, 290, 329 (en plus du cas 368
cité) et inspecte la signature `approve_plan` ligne 162. Si A1.4 rend
la preuve obligatoire pour `kind == "plan"`, ces tests cassent ; la
correction paresseuse serait de garder un chemin déclaratif. Le plan
doit lister chaque site et sa route double + `--proof-file`, et
interdire tout affaiblissement d'assertion pour les faire passer.

### P2 — Surface réseau JWKS nouvelle, paramètres non chiffrés

A1.2 crée le premier fetch réseau du chemin : « timeout court, taille
plafonnée » sans valeurs, rien sur les redirections `urllib` (suivies
par défaut, y compris HTTPS→HTTP : exiger refus de redirection ou
contrôle de l'URL finale), nombre de clés, profondeur JSON. Le fetch
a lieu sous les verrous AgentLoop/processus pendant un apply : un
endpoint lent bloque preview/apply le temps du timeout — chiffrer
timeout total et taille, tester avec source lente/énorme. Throttle
60 s : préciser l'état initial (un premier `kid` inconnu juste après
le fetch initial — rotation légitime — est-il throttlé 60 s ?) et le
verrou autour du cache (refresh concurrent = 2 fetchs possibles, le
test « N appels = 1 fetch » du §6 est séquentiel).

### P2 — Inbox/CLI : cas non spécifiés

`kind` inconnu ou absent dans `approve()` (ne doit pas retomber sur
le chemin déclaratif action), remplacement d'une approbation valide
par une preuve quelconque non vérifiée (déni de service local :
assumer + test de récupération par redépôt), lecture `--proof-file`
(borne, espaces/newline final, BOM), entropie du `jti` du double
(génération non spécifiée en A1.5 : CSPRNG ≥ 128 bits, `jti == nonce`
unique par mint), décodage claims partagé inbox/ingestion (un seul
parseur borné, code d'erreur unique `approval_unverified`, rien
consommé — aujourd'hui le plan décrit deux décodages).

### P3 — Divers

- §6.4 : `discover -s yourcut/mcp/tests` sans baseline — si la suite
  complète a des échecs préexistants hors A1, la clôture est ambiguë ;
  mesurer la baseline avant A1.1 et l'écrire.
- Constante issuer dupliquée (prototype, `p0_approbation/approval.py:31`,
  future fabrique) : source unique ou test d'égalité, sinon lot C
  divergera en silence.
- Snapshot A1.0 : rétention/suppression et permissions non dites ;
  restauration d'un fichier créé puis modifié par un autre agent
  entre-temps (zone réservée = à vérifier, pas à supposer).
- `make_production_verifier()` paresseux ne peut guère échouer à la
  construction : le catch de `main()` risque de masquer un bug de
  câblage en fail-closed silencieux — journaliser l'exception complète
  sur stderr, pas seulement « annoncé ».

## Non vérifié / hors périmètre

- Aucune exécution du lot A1 (plan seulement) ; émission et JWKS
  Quantum réels inexistants (lot C) ; comportement sur appareil réel,
  GUI appelant `approve_plan(proof=...)`, contenu Python des artefacts
  DMG/MSI/flatpak.
- Performance Ed25519 pur sous charge (2 vérifications + small-order
  par apply ; ~0,02 s/vérification mesurée en QA prototype, hors
  chemin chaud, non remesurée ici).
- Conformité ZIP215, timing du scalarmult Python, fuzzing du parseur
  claims/JWKS.

## Recommandation

Trancher G1=T1 avec perte d'audit assumée ou champ journal ajouté,
G2/G3/G4 tels que recommandés avec les précisions ci-dessus, fermer
P1-a/b/c dans le texte du plan, puis exécuter A1.1→A1.5 dans l'ordre
avec les preuves §6 amendées (forgery identité via JWKS, `tool`
d'écriture refusé, récupération ou non-récupération après `exp`).
