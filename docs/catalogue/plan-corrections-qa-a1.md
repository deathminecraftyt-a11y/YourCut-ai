# Plan de corrections — QA du plan lot A1 vérificateur (3 P1 + portes G1–G4)

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun code modifié, aucun commit, plan d'origine non modifié.**
Lecture : `qa-plan-lot-a1.md` (verdict : exécutable après corrections
de cadrage, 3 P1 avant A1.1) et `plan-lot-a1-verificateur.md`,
revérifiés contre `qa-approval-verifier.md` et le code actuel
(`test_agent_loop_security.py`, `export/publish.py`,
`engines/voice/consent.py`, grep `mint_approval_proof`/`approval_key`).
Méthode (root-cause-debugger) : pour chaque P1 et chaque porte,
reproduction du défaut, cause racine, correction exacte à appliquer
**dans `plan-lot-a1-verificateur.md` par son propriétaire** (section
visée nommée), preuve de fermeture. Les arbitrages restent au
coordinateur ; la recommandation QA est reprise quand elle existe.

## Vue d'ensemble

| # | Défaut (QA) | Cause racine | Correction dans le plan | Ferme quand |
|---|---|---|---|---|
| P1-a | Constats `qa-approval-verifier.md` non disposés dans A1.2 | Promotion pensée « déplacement + refresh », pas « disposition un par un » | Table de disposition §1 ci-dessous insérée en A1.2 | Chaque constat : corrigé A1.2 ou assumé + test nommé |
| P1-b | Garde grep §6 impossible (lot B) | Garde écrite sur le périmètre A1, exécutée sur tout `yourcut/` | Gardes réécrites §2 avec exclusions nommées | Sortie attendue exacte, vérifiée sur l'arbre avant A1.1 |
| P1-c | A1.5 sous-énumère les `inbox.approve(plan)` des tests sécu | Énumération par lecture partielle (1 site cité sur 7) | Liste exhaustive §3, route par site | 7 sites plan + 1 action + signature l.162 traités, aucun affaiblissement |
| G1 | T1 juste, justification audit fausse | `label` outil jamais journalisé (vérifié) | T1 + champ journal ou perte assumée (§4) | Décision écrite + test journal ou mention explicite |
| G2 | Binding par appel juste, 3 pièges | Contrat 2 args publish + callback figé résiduel | Retrait sec, interdiction partage, validation binding (§4) | Texte A1.2/A1.3 amendé |
| G3 | Garde signature trop étroite, contrat types absent | Garde limitée à 1 fichier ; `verify(None)` lève | Grep `yourcut/mcp/` entier + contrat `core/ed25519.py` (§4) | Tests de types en A1.1 |
| G4 | `jti` non câblé juste, plan coincé après `exp` | Ré-ingestion conditionnée `approval_status is None` | Remplacement approbation expirée ou limite annoncée + test (§4) | Choix écrit avant A1.3 |

Ordre : trancher G1 (seul arbitrage réel) et fermer P1-a/b/c **dans
le texte du plan**, puis exécuter A1.1→A1.5 inchangé dans son ordre,
avec les preuves §6 amendées (§5 ci-dessous).

## 1. P1-a — Disposition un par un des constats prototype (→ A1.2)

**Reproduction.** A1.2 du plan ne reprend que le refresh throttlé.
Les autres constats de `qa-approval-verifier.md` entreraient en
production sans décision. Cause racine : la promotion a été cadrée
comme un déplacement de fichier, pas comme la fermeture de la QA
prototype. Correction : insérer la table suivante en tête de A1.2 ;
aucune ligne ne peut rester sans disposition.

| Constat QA prototype | Disposition A1 (recommandée) | Preuve §6 |
|---|---|---|
| Small-order / identité acceptée (P1 proto) | Base consent (déjà §2 du plan) **+ rejet small-order dès `parse_jwks`** via le validateur G3 (défense en profondeur : aujourd'hui `parse_jwks` accepte l'identité, seul `verify` rattrape) | Forgery identité **dans le JWKS** (`R=identité, S=0`) refusée par le vérificateur complet — absent du §6 actuel, qui ne teste que la clé hors JWKS |
| Rejeu par défaut `jti_consumer=None` (P1 proto) | Assumé en A1 sous G4 (nonce WritePath), mais : `jti_consumer=None` **explicite** à la construction production + docstring module « `verify` seul n'est pas l'anti-rejeu » | Test construction production ; rejeu même preuve après apply / sur nouveau plan refusé (déjà §6) |
| Refresh JWKS en rafale (P2) | Déjà A1.2.3 (60 s) ; préciser état initial (premier `kid` inconnu après fetch initial : rotation légitime throttlée ou non — choisir et écrire) + verrou cache (refresh concurrent) | Test compté séquentiel (déjà §6) + test concurrent N appels = 1 fetch |
| Callback brûle le `jti` puis refuse (P2) | Disparaît avec G2 **si** le binding couvre tout (voir G2 §4) : écrire noir sur blanc qu'il n'y a plus de comparaison claims présentés après consommation | Test claims altérés → refus, puis même preuve légitime → acceptée (non-burn) |
| JWKS mixte : 1 clé RSA refuse tout (P2) | **Corriger A1.2** : filtrer les entrées non-Ed25519, garder refus sur `kid` dupliqué parmi les clés retenues | Test JWKS mixte Ed25519+RSA accepté ; `kid` dupliqué refusé |
| Cache expiré + source en échec : exception non codée, pas de stale (P2) | **Corriger A1.2** : erreur codée fail-closed (`False` côté callback), stale-if-error borné ou refus assumé — choisir et écrire | Test source qui lève après expiration cache → refus propre, pas d'exception propagée |
| Aucune borne de taille (preuve, claims surnuméraires, `amr`, nb clés, `kid`) (P3) | **Corriger A1.2** : bornes chiffrées dans `verify()` même (pas seulement l'inbox A1.4 : `wp.approve` direct reste une entrée non bornée) ; ex. preuve ≤ 8 Kio | Tests preuve/clé/`amr` surdimensionnés refusés |
| `v=1.0` accepté ; `scope` non-hashable → `TypeError` ; `alg`/`use` absents acceptés contre doc (P3) | **Corriger A1.2** : `type(v) is int`, validation types avant tout `in`, aligner code sur doc (`alg=EdDSA`, `use=sig` exigés) ou doc sur code — un seul des deux, écrit | Tests `v=1.0`, `scope=[]`, `alg`/`use` absents |
| Révocation : clé retirée acceptée jusqu'à TTL cache 300 s + TTL preuve 600 s (P3) | Assumer par écrit en A1 (borne ≤ 900 s) ou raccourcir TTL cache — écrire le choix | Mention plan §8 ; test si TTL raccourci |
| Thread-safety cache/refresh sans verrou (P3) | Verrou autour du cache en A1.2 (lié au refresh concurrent ci-dessus) | Test concurrent |
| Clés JSON dupliquées, `auth_time` antique niveau plan, skew `nbf` (P3) | Assumés par écrit (signature couvre le corps ; cohérent plan agent-loop) | Mention A1.2, aucun test exigé |

**Surface réseau nouvelle (P2 QA plan, à chiffrer en A1.2.4)** :
timeout total et taille réponse JWKS en valeurs (pas « court /
plafonnée »), redirections `urllib` refusées ou URL finale contrôlée
(HTTPS→HTTP interdit), nombre max de clés et profondeur JSON bornés.
Le fetch a lieu sous verrous AgentLoop pendant un apply : tester
source lente et source énorme. Sans ces chiffres, l'exécutant
devinera — c'est le défaut P1-a sous forme réseau.

## 2. P1-b — Gardes grep §6 réécrites (vérifiées sur l'arbre actuel)

**Reproduction (relancée ici, lecture seule).**
`grep -rn "mint_approval_proof\|approval_key" yourcut/ --include='*.py' | grep -v '/tests/'`
rend aujourd'hui, hors zone A1 : `export/publish.py` (son propre
`mint_approval_proof` l.184, `approval_key` l.204-366 — lot B,
explicitement non touché §5 du plan) et
`catalogue/agent_105/publish_checks.py:98` (`approval_key` dans un
set de clés secrètes). La garde §6 « attendu : 0 » échouera donc à
la clôture, ou poussera l'exécutant hors zone. Cause racine : garde
formulée sur le périmètre du lot, exécutée sur tout l'arbre.

**Correction : remplacer les gardes §6 par celles-ci, sortie
attendue exacte jointe à la preuve de clôture.**

```bash
# Double de test : 0 hors tests, sans exception
grep -rn "approval_double\|test-only-approval\|test\.invalid" \
  yourcut/ --include='*.py' | grep -v '/tests/'        # attendu : 0

# mint : uniquement le lot B nommé, rien d'autre
grep -rn "mint_approval_proof" yourcut/ --include='*.py' | grep -v '/tests/'
# attendu après A1 : export/publish.py uniquement (définition + __all__ + docstring)
# (write_path.py doit avoir disparu de la sortie : mint déplacé A1.5.1)

# approval_key : constructeur WritePath + lot B + agent_105 nommés
grep -rn "approval_key" yourcut/ --include='*.py' | grep -v '/tests/'
# attendu après A1 : write_path.py (constructeur, conservé),
# export/publish.py (lot B), catalogue/agent_105/publish_checks.py:98
# (set de redaction, pas une clé) — toute autre ligne = échec

# Signature : tout le code MCP production, pas un seul fichier (G3)
grep -rn "ed25519_sign\|_scalarmult\|_B\b" yourcut/mcp/ --include='*.py' \
  | grep -v '/tests/'                                  # attendu : 0
```

Règle générale à écrire en §6 : toute garde nomme ses exclusions
et son résultat attendu exact, **vérifié sur l'arbre avant A1.1**
(baseline jointe), sinon elle ne prouve rien.

## 3. P1-c — Sites tests sécurité énumérés exhaustivement (→ A1.5.4)

**Reproduction (grep relancé ici).** `test_agent_loop_security.py`
appelle `inbox.approve(...)` sans preuve aux lignes **174, 193,
209, 252, 290, 329, 368** (plans) et **234** (action, `request_id`),
et inspecte les signatures `approve`/`approve_plan` l.161-162.
A1.5.4 du plan ne cite que le cas 368. Si A1.4 rend la preuve
obligatoire pour `kind == "plan"`, les 6 autres cassent ; la
correction paresseuse serait de rouvrir un chemin déclaratif —
exactement ce que A1 doit fermer.

**Correction : remplacer A1.5.4 par la liste suivante, chaque site
avec sa route. Interdiction écrite : aucun affaiblissement
d'assertion, aucun chemin déclaratif plan conservé « pour les
tests ».**

| Site (ligne actuelle) | Test | Route A1.5 |
|---|---|---|
| 161-162 | `test_approver_identity_never_a_parameter` | `approver_id` toujours interdit en paramètre ; `proof` autorisé sur `approve`/`approve_plan` (déjà prévu) |
| 174 | `test_forged_approver_not_local_session_refused` | Devient signature/`sub` forgés via double (déjà prévu) |
| 193 | `test_registry_binds_level_tool_target` | Double : `mint_proof_for_pending` depuis `pending/<id>.json` + dépôt preuve |
| 209 | `test_tampered_target_refused` | Double, puis altération cible → refus inchangé |
| 234 | `test_action_approval_bound_to_tool_and_level` | **Inchangé** : `kind == "action"`, chemin déclaratif transitoire A2 assumé |
| 252 | `test_summary_labelled_and_not_journal_label` | Double + preuve |
| 290 | `test_undo_idempotent_retry_and_restart` | Double + preuve (idempotence double dépôt même preuve) |
| 329 | `test_two_loops_same_root_no_divergence` | Double + preuve |
| 368 | cas `ApprovalInbox.approve` direct | Double + `--proof-file` équivalent (déjà prévu) |

Mécanique commune à écrire : helper unique dans le double
(`approve_plan_via_double(inbox, plan_id)` ou équivalent) plutôt
que 6 mintages recopiés ; `jti` du double = CSPRNG ≥ 128 bits,
`jti == nonce` unique par mint (génération non spécifiée dans
A1.5 actuel). Baseline §6.4 : mesurer `discover -s yourcut/mcp/tests`
**avant A1.1** et écrire le résultat, sinon la clôture est ambiguë
si la suite complète a des échecs préexistants hors A1.

## 4. Portes G1–G4 — tranchement recommandé et amendements

### G1 — T1, mais perte d'audit traitée, pas niée

T1 tient en sécurité (re-hash des opérations à l'apply, niveau
contrôlé séparément). En revanche « le nom d'outil reste dans le
label/journal » est **faux au code actuel** (revérifié : label
générique `write_path.py:790`, `label=f"Montage MCP ({name})"`
`server.py:999` reçu puis jamais utilisé, payload `timeline_apply`
sans `tool`). Deux options, coordinateur tranche avant A1.3 :
**(a) recommandée** — ajouter le champ outil d'écriture au journal
dans A1 (fichiers déjà en zone : `agent_loop.py`/`write_path.py`)
+ test de journal ; **(b)** perte d'audit assumée explicitement
dans le plan et l'annonce de clôture. Dans les deux cas, écrire :
paramètre `tool` de `_ingest_plan_approval` retiré (pas laissé
mort), test négatif §6 avec `claims.tool = "clip.trim"` (outil
d'écriture) refusé — sans lui T1 n'est pas prouvé — et rupture de
contrat interne documentée (`wp.approve(tool=None)` impossible
avec vérificateur).

### G2 — Binding par appel, trois précisions à écrire en A1.2.2/A1.3.4

1. Le binding couvre tout : plan/hash/projet/approbateur/niveau/
   outil + acteur, scope codé en dur, `v/exp/jti/TTL` contrôlés en
   interne — donc l'égalité claims présentés du prototype est
   **supprimée**, pas conservée (sinon réintroduction du burn `jti`
   P2, §1 ci-dessus).
2. `as_write_path_callback` : « retirer », pas « retirer ou
   adapter ». Et interdiction explicite de passer le vérificateur
   production (3 arguments) à `export/publish.py` jusqu'au lot B :
   publish garde le contrat 2 arguments et rattrape `TypeError` en
   `False` (revérifié `publish.py:217-222`) — fail-closed mais
   refus silencieux, piège de câblage.
3. Binding `dict` validé côté vérificateur (clés/types, `actor_id`
   présent) en `False` propre ; horloge du throttle JWKS = horloge
   injectée unique, et A1.5 dit comment `make_test_verifier()` la
   reçoit (les tests d'expiration en dépendent).

### G3 — Extraction consent, garde élargie, contrat de types

Garde grep étendue à tout `yourcut/mcp/` production (§2 ci-dessus).
Contrat `core/ed25519.py` spécifié avant codage en A1.1 :
`ed25519_verify` rend `False` sur **toute** entrée malformée,
types compris (le consent actuel lève `TypeError` si
`public=None` : `len(public)` sans garde, revérifié) ;
`sign`/`public_key` lèvent sur seed invalide. Tests de types en
A1.1.3, pas seulement de longueurs. Deux durcissements small-order
à inscrire en A1.1 : vecteurs `x=0, signe=1` (`y=1` et `y=q-1`)
pour A et R, représentants d'ordre 2/4/8 en plus de l'identité ;
et correction de l'ordre du contrôle dans le décodeur — aujourd'hui
`x == 0 and sign` est testé **après** `x = q - x` (revérifié
`consent.py` `_decode_point`), donc mort tel quel : ce sont le
small-order et le ré-encodage qui rattrapent. Corriger pendant
l'extraction plutôt que dépendre des filets, prouver par vecteur.
Résiduel à écrire §8 : équation cofactorless RFC 8032, ZIP215 /
small-order mixtes non traités — acceptable issuer de confiance,
pas une preuve formelle.

### G4 — `jti` non câblé confirmé, angle mort cycle de vie fermé

Raisonnement juste (double vérification approbation/apply,
anti-rejeu nonce mémoire suffisant : plan local à l'instance,
preuve liée au `plan_id`, `exp` ≤ 600 s, nonce ajouté après
journalisation réussie — à expliciter dans le plan). Reste le plan
coincé : `_ingest_plan_approval` ne ré-ingère que si
`approval_status(plan_id) is None` (`agent_loop.py:917`, revérifié) ;
preuve expirée entre approbation et apply (plan encore valide) →
apply refusé, redépôt d'une preuve fraîche inutile, WritePath
garde l'ancienne approbation jusqu'à expiration du plan. Borné
(≤ 600 s) et fail-closed, mais contraire à la promesse « nouvelle
assertion sur le même plan ». Choisir avant A1.3 : **(a)** implémenter
le remplacement d'approbation expirée (même famille : rotation/
révocation JWKS entre approbation et apply) ; **(b)** limite annoncée
dans le plan + `next_step_fr` + test de non-récupération assumée.
Ne pas laisser le choix à l'exécutant.

## 5. Preuves §6 amendées (ajouts, rien retiré)

- Forgery identité **dans le JWKS** refusée par le vérificateur
  complet ; `claims.tool` outil d'écriture refusé (G1) ; non-burn
  `jti` après refus claims altérés (G2) ; JWKS mixte, cache expiré
  + source en échec, bornes de taille, `v=1.0`/`scope` liste/
  `alg`-`use` absents (P1-a) ; vecteurs `x=0` signe=1 et ordres
  2/4/8, types malformés `verify` (G3) ; récupération ou
  non-récupération après `exp` selon G4(a)/(b) ; refresh concurrent
  = 1 fetch ; source JWKS lente/énorme bornée.
- Inbox/CLI (P2 QA) à spécifier en A1.4 avant codage : `kind`
  inconnu/absent ne retombe jamais sur le déclaratif action ;
  remplacement d'une approbation valide par preuve non vérifiée =
  déni local assumé + test de récupération par redépôt ;
  `--proof-file` borné, newline final/BOM tolérés ou refusés
  (écrire) ; un seul parseur claims borné partagé inbox/ingestion,
  code d'erreur unique `approval_unverified`, rien consommé.
- Divers P3 à inscrire : constante issuer source unique ou test
  d'égalité (prototype, `p0_approbation/approval.py:31`, fabrique) ;
  snapshot A1.0 rétention/permissions et restauration si un autre
  agent a modifié entre-temps (zone réservée vérifiée, pas supposée) ;
  échec construction `make_production_verifier()` journalisé en
  entier sur stderr, pas seulement « annoncé ».

## Non vérifié / hors périmètre

- Aucune exécution du lot A1 ; émission et JWKS Quantum réels
  inexistants (lot C) ; GUI appelant `approve_plan(proof=...)` ;
  contenu Python des artefacts DMG/MSI/flatpak ; performance
  Ed25519 sous charge ; ZIP215, timing, fuzzing parseur.
- Les numéros de ligne cités sont ceux de l'arbre au 2026-12-21,
  arbre partagé en mouvement : l'exécutant revérifie avant A1.1
  (baseline §2/§3 ci-dessus incluse).

## Recommandation

Le coordinateur tranche G1(a)/(b) et G4(a)/(b), le propriétaire du
plan insère §1–§5 ci-dessus dans `plan-lot-a1-verificateur.md`
(A1.2, A1.4, A1.5.4, §6), puis A1.1→A1.5 s'exécute dans l'ordre
avec les preuves amendées. Aucun des 3 P1 ne demande de code
supplémentaire hors zone A1 : ce sont des fermetures de cadrage,
mais sans elles la clôture §6 est fausse ou l'exécutant devine.
