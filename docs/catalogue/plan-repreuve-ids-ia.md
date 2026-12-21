# Plan de re-preuve des ids 135–139 et 585 après recâblage `agent_loop`

Date : 2026-12-21 (~16:56 CET). Zone exclusive de ce document :
`docs/catalogue/plan-repreuve-ids-ia.md`. **Plan seulement, rien n'est
appliqué** : aucun code, aucun statut de matrice, aucun commit/push,
aucun déploiement MCP. L'exécution appartient au coordinateur, après
les préconditions du §2.

Méthode : `evidence-based-completion` (chaque id re-prouvé par une
sortie d'exécution réelle, limites listées) + `critic-loop` (§9,
passe adversariale avant tout changement de statut).

## 1. État de départ (revérifié le 2026-12-21, lecture seule)

Les 6 ids sont aujourd'hui `disponible_prouvee_ia` dans
`docs/catalogue/MATRICE-1320.md` (l. 161–165 et 651), mais leur preuve
citée précède le durcissement d'approbation de `write_path.py` :

| id | fonctionnalité | outil IA | preuve matrice actuelle (résumé) |
|---|---|---|---|
| 135 | Déplacer les clips | `yourcut.clip_move` | `server.py:327`, `operations.py:268 _h_clip_move`, tests core |
| 136 | Couper les clips | `yourcut.clip_split` | `server.py:311`, `operations.py:247 _h_clip_split`, tests core |
| 137 | Diviser les clips | `yourcut.clip_split` | idem 136 |
| 138 | Rogner les clips | `yourcut.clip_trim` | `server.py:319`, `operations.py:260 _h_clip_trim`, tests core |
| 139 | Raccourcir les clips | `yourcut.clip_trim` | idem 138 |
| 585 | Contrôle de la durée d'affichage | `yourcut.captions_update` | `server.py` `captions_update` (refus `end<=start`), `caption.set` core |

Baseline relancée ce jour, arbre en mouvement, sans écrire de bytecode :

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security
# Ran 31 tests — FAILED (failures=4, errors=4)
# signature unique : approval_unverified
# « aucun vérificateur d'approbation configuré : refus »
```

C'est la cause racine déjà établie par `plan-correction-statuts.md`
§6–§7 et `plan-agent-loop-approbation.md` §1 : le chemin
plan → approbation → apply est mort (fail-closed, rien n'est écrit),
les fonctionnalités clip/caption elles-mêmes ne sont pas en cause.
Conséquence déjà actée : **ne pas annoncer ces 6 ids comme re-prouvés**
tant que le recâblage n'est pas fait et la suite repassée au vert.
La simulation `agent-loop-approval-sim.md` (22 tests verts) ne prouve
pas ces ids : elle prouve le contrat simulé, statut
`conditionnel_non_reprouve`.

Ce que les tests existants couvrent déjà, une fois le chemin rouvert :

- 585 : boucle complète directe `captions_update`
  (`test_full_loop_preview_cli_approve_apply_undo_redo`) : refus avant
  approbation, apply, rejeu idempotent, lecture `captions_get`,
  undo/redo approuvés.
- 136/137 : `clip.split` seulement via le lot
  `timeline_apply_operations` (`test_clip_effect_audio_color_tools_via_plan`),
  pas via l'outil direct `yourcut.clip_split` ; refus schéma si
  `at_ms` manquant (`test_business_schemas_non_empty_and_enforced`).
- 138/139 : `clip_trim` seulement en négatif (écart plan/apply refusé,
  schéma sans `start_ms`/`duration_ms`) ; aucun apply positif direct.
- 135 : `clip_move` seulement déclaré (`_PLAN_TOOLS`, `server.py:515-518`)
  et annoté idempotent (`test_agent_loop_security.py:399`) ; aucun
  test positif, ni direct ni en lot.

La re-preuve doit donc exercer **chaque outil direct nommé dans la
matrice**, pas seulement le lot générique : un lot vert ne prouve pas
le dispatch `_operations_for` de l'outil (`server.py:1042-1105`).

## 2. Préconditions (portes, dans l'ordre)

Aucune étape du §4 ne démarre avant que les quatre portes soient
vertes et consignées (sorties collées dans le rapport d'exécution) :

1. **Recâblage terminé** : lots A1 + A2 de
   `plan-agent-loop-approbation.md` §7, critères de clôture §8 verts :
   `test_agent_loop`, `test_agent_loop_security`, `test_write_path`,
   `p0_approbation.test_approval`, suite MCP complète, tests
   voice/consent, et les tests négatifs nouveaux du §8 (preuve
   absente/forgée/expirée, cross-plan, auto-approbation, double
   refusé par l'issuer épinglé, grep d'exclusion du double = 0).
   Un seul échec = arrêt, les ids restent conditionnels.
2. **Arbre gelé pour la durée de la re-preuve** : commit de base +
   hash du diff sale (`git diff | sha256sum`) consignés ; réservation
   des zones `yourcut/mcp/{server,agent_loop,write_path,approve}.py`,
   `yourcut/core/operations.py`, `docs/catalogue/MATRICE-1320.md`.
   Si un de ces fichiers bouge pendant la re-preuve, les preuves
   déjà collectées sont périmées : recommencer au §4.1.
3. **Baseline des totaux connue** : dire explicitement si
   `plan-correction-statuts.md` (23 → 16) a été appliqué à la matrice
   avant la re-preuve. La re-preuve ne change aucun total si tout
   passe ; en cas d'échec, chaque id en échec est rétrogradé et le
   total `disponible_prouvee_ia` décrémenté d'autant **à partir du
   total alors en vigueur** (ex. 16 → 10 si les 6 échouent après
   correction, 23 → 17 avant). Ne jamais écrire un total de mémoire.
4. **Décisions de sémantique tranchées** (§3) : deux portes produit
   peuvent faire échouer la re-preuve pour de bonnes raisons ; les
   trancher avant d'écrire les tests, pas après un échec surprise.

## 3. Portes de sémantique à trancher avant exécution

Lecture du code actuel (2026-12-21) — à re-vérifier sur l'arbre gelé :

- **G-source (136/137/138)** : l'état WritePath ne porte pas
  `source_in` (`agent_loop.derive_state` ne lit que piste/asset/
  start/duration/gain) et `_merge_state_into_doc` crée le clip droit
  d'un split avec `source_in_ticks: 0`. Donc, en l'état, le clip
  droit d'une division repartirait au début du média source, et un
  rognage de tête (`clip_trim` avec `start_ms`) ne décalerait pas
  `source_in_ticks`. Pour un vrai montage, c'est faux.
  Décision requise : (a) corriger avant re-preuve (porter
  `source_in_ms` dans l'état, split droit = `source_in + (at -
  start)`, trim de tête = `source_in += delta`) et l'asserter ;
  ou (b) accepter et documenter la limite dans la matrice, les ids
  restant « prouvés » sur la seule géométrie timeline. Recommandation :
  (a) pour 136/137/138 — sinon la preuve est géométrique, pas
  montage. 139 (durée seule) et 135 (déplacement) ne sont pas
  concernés.
- **G-piste (135)** : `clip_move` accepte tout `track_id` conforme au
  schéma d'id ; rien ne vérifie que la piste existe (le bundle n'a
  pas de liste de pistes, seulement `clip.track`). Déplacer vers
  `V99` créerait une piste fantôme silencieuse. Décision requise :
  (a) restreindre aux pistes déjà présentes dans la timeline
  (refus sinon) ; ou (b) documenter que `track_id` libre = création
  de piste implicite. Recommandation : (a), ou à défaut (b) écrit
  noir sur blanc dans la preuve matrice — pas un comportement
  découvert par l'utilisateur.
- **G-rendu (136/137)** : la matrice note « test E2E rendu » en
  prochaine action. La re-preuve IA (outil + bundle + journal) ne
  prouve pas le rendu. Décision : le statut `disponible_prouvee_ia`
  est re-prouvé au niveau outil/bundle (comme les autres ids), le
  rendu reste une action séparée explicitement non prouvée (§10) ;
  ne pas laisser croire l'inverse dans la colonne preuve.

## 4. Étapes d'exécution (à faire plus tard, pas ici)

### 4.1 Gel et baseline

1. Consigner commit, hash du diff, versions (`python3 --version`),
   et relancer les 4 suites du §2.1 : sorties complètes archivées
   dans le rapport d'exécution (pas de résumé « vert » sans compte).
2. Vérifier que le double de test est bien l'émetteur utilisé
   (issuer de test étiqueté) et que le vérificateur production
   épinglé le refuse (test du §8 du plan agent_loop) : la re-preuve
   sera « par double étiqueté », jamais « en production » tant que
   le lot C (émission Quantum réelle) n'existe pas.

### 4.2 Nouveau fichier de tests dédié

Créer (à l'exécution, hors de ce plan)
`yourcut/mcp/tests/test_agent_loop_ids_repreuve.py`, un test par id
plus les négatifs spécifiques du §5, en réutilisant le harnais de
`test_agent_loop.py` (bundle temporaire, `McpServer` en processus,
approbation par la vraie CLI en sous-processus avec `--proof-file`,
double de test comme seul émetteur). Un fichier séparé plutôt qu'un
ajout aux suites existantes : la re-preuve se relance et se relit
seule, et son retrait (rollback §8) ne touche pas aux suites A1/A2.

Fixture par test (fraîche, répertoire temporaire, aucun projet réel) :

- `clip_1` : piste `V1`, start 0 ms, durée 4000 ms,
  `source_in_ticks` = 1000 ms en ticks (pour G-source).
- `clip_2` : piste `V1`, start 5000 ms, durée 2000 ms.
- `cue_1` : 0 → 1500 ms, texte « Bonjour », avec un champ `words`
  présent (pour vérifier son retrait si le timing change, §5.6).
- Révision de départ connue (ex. 3, comme le harnais existant),
  ticks alignés milliseconde (`TICKS_PER_MS = 254_016_000`).

### 4.3 Chaîne commune exigée pour chaque id

Chaque test positif suit exactement cette chaîne, via l'outil direct
de l'id (jamais `timeline_apply_operations` en substitut) :

1. `plan_preview` avec l'opération exacte ; consigner `plan_id`,
   `plan_hash` (le jeton de preuve lui-même n'est jamais archivé,
   seul son `jti` peut l'être).
2. Apply **avant** approbation → refus (`plan_not_approved`),
   révision et bundle inchangés, plan non consommé.
3. Approbation humaine par la CLI réelle (`--proof-file`, double de
   test) → code retour 0.
4. Apply via l'outil direct avec `plan_id`, `plan_hash`,
   `expected_revision`, `idempotency_key` → succès,
   `result_revision` = révision + 1 exactement.
5. Relecture du bundle sur disque : assertions ticks exactes du §5,
   pas seulement la réponse MCP.
6. Rejeu même clé + mêmes arguments → `replayed`, révision
   inchangée, pas de double effet.
7. Undo approuvé (canal A2) → état sémantique d'origine restauré,
   révision monotone (+1) ; redo approuvé → état modifié restauré.
   (Au minimum pour un id par outil : 135, 136, 138, 585 ; les
   autres ids partagent l'outil déjà prouvé en undo/redo.)

Négatifs communs, une fois par outil (pas six fois) : plan rejeté →
`plan_rejected` ; écart arguments/plan approuvé → refus hash, rien
modifié ; preuve expirée entre approbation et apply → refus, plan
intact, assertion fraîche acceptée. Ces cas sont déjà exigés au §8
du plan agent_loop : la re-preuve les cite, elle ne les duplique
que si la suite A1/A2 ne les couvre pas sur l'outil concerné.

### 4.4 Lancement et archivage des preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_agent_loop_ids_repreuve -v
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_agent_loop_security \
  yourcut.mcp.tests.test_write_path -v   # non-régression
```

Archiver dans le rapport d'exécution : commandes exactes, comptes
(`Ran N tests — OK`), noms des tests par id, diff bundle
avant/après par id (JSON, ticks), révision avant/après, hash du
diff de l'arbre. Aucun jeton, aucune clé, aucun chemin personnel
dans l'archive.

## 5. Assertions par id (fixture du §4.2)

### 5.1 Id 135 — Déplacer (`yourcut.clip_move`, op `clip.move`)

- Positif : déplacer `clip_2` de 5000 → 8000 ms sur `V1` ; bundle :
  `start_ticks` = 8000 ms en ticks, durée et `source_in` inchangés,
  `clip_1` intact.
- Si G-piste = (a) : déplacement vers piste inexistante refusé,
  bundle inchangé ; déplacement vers une piste existante prouvé.
  Si G-piste = (b) : le test asserte le comportement documenté.
- Négatif spécifique : déplacer `clip_2` à 2000 ms (chevauchement
  `clip_1` 0–4000) → refus à l'apply (validation d'état final,
  `operations.py` `_validate_state`), révision inchangée.

### 5.2 Id 136 — Couper (`yourcut.clip_split`, op `clip.split`)

- Positif : couper `clip_1` à 1500 ms en `clip_1` + `clip_1b` ;
  gauche 0/1500, droite start 1500 durée 2500, somme des durées =
  4000, pas de trou ni chevauchement.
- Si G-source = (a) : `source_in` droite = 1000 + 1500 = 2500 ms en
  ticks ; gauche inchangé.
- Négatifs : coupe à la borne (0 ou 4000) refusée ; `new_clip_id`
  déjà présent (`clip_2`) refusé ; bundle inchangé dans les deux cas.

### 5.3 Id 137 — Diviser (même outil, assertion distincte)

136 et 137 partagent `clip_split` : les re-prouver par le même test
serait un double comptage. Assertion propre à 137 : après division
à 2000 ms, un second plan approuvé modifie **uniquement** le clip
droit (ex. `clip_trim` durée 2000 → 1000, ou `clip_move` à 6000 ms)
et le clip gauche reste bit à bit identique dans le bundle
(indépendance des deux clips, gain/effets hérités documentés :
asserter ce que le code fait réellement, pas ce qu'on espère).

### 5.4 Id 138 — Rogner (`yourcut.clip_trim`, op `clip.trim`)

- Positif : rogner tête et queue de `clip_1` : `start_ms` 0 → 500,
  `duration_ms` 4000 → 3000 ; fin à 3500 ms.
- Si G-source = (a) : `source_in` 1000 → 1500 ms en ticks.
- Négatifs : `duration_ms` 0 refusé (schéma) ; rognage créant un
  chevauchement avec `clip_2` refusé, bundle inchangé.

### 5.5 Id 139 — Raccourcir (même outil, assertion distincte)

- Positif : `duration_ms` 4000 → 2500 seul, `start_ms` et
  `source_in` inchangés (c'est ce qui distingue 139 de 138).
- Négatif : allongement dans le voisin (`duration_ms` 6000,
  chevauche `clip_2` à 5000) refusé ; l'allongement libre n'est pas
  promis par l'id 139 et n'a pas à être prouvé ici.

### 5.6 Id 585 — Durée d'affichage (`yourcut.captions_update`)

- Positif en deux temps : créer/poser `cue_1` 0 → 1500 ms, puis
  second plan approuvé 250 → 2250 ms (durée 1500 → 2000 ms) ;
  bundle : `start_ticks`/`end_ticks` exacts, relecture par
  `yourcut.captions_get` cohérente, champ `words` périmé retiré
  après changement de timing (comportement `_merge_state_into_doc`).
- Négatif : `end_ms <= start_ms` refusé (`invalid_argument`),
  révision inchangée.
- Hors périmètre : le rapport CPS/min/max noté en prochaine action
  matrice (`logic.py:check_durations`) n'est pas une condition de
  re-preuve de 585 ; ne pas le glisser dans le verdict.

## 6. Critère de verdict par id

Un id est **re-prouvé** si et seulement si : chaîne commune §4.3
complète, assertions §5 vertes, négatif spécifique refusé sans
effet, suites de non-régression vertes, le tout sur l'arbre gelé
du §2.2. Sinon il est **rétrogradé** `codee_non_prouvee` avec la
cause écrite (pas de « presque prouvé »). Verdicts indépendants :
135 peut échouer sur G-piste pendant que 585 passe ; 136 et 137
peuvent diverger (géométrie OK, indépendance/source KO).

Niveau de preuve à écrire, sans l'enfler : « re-prouvé le
AAAA-MM-JJ par double d'approbation étiqueté, chemin local
plan → CLI → apply, tests `test_agent_loop_ids_repreuve::<nom>` ;
émission Quantum réelle (lot C) et rendu non prouvés ». Le statut
reste `disponible_prouvee_ia` ; il ne devient « prouvé en
production » qu'après le lot C, par une re-preuve séparée.

## 7. Mise à jour de la matrice (après verdicts seulement)

1. Lignes 161–165 et 651 de `MATRICE-1320.md` : remplacer la preuve
   périmée par la preuve §6 (date, test, compte, niveau), garder la
   prochaine action honnête (déploiement MCP Quantum en dernière
   étape, rendu E2E, CPS pour 585).
2. Totaux : inchangés si 6/6 passent ; sinon recalculés depuis les
   lignes (jamais ajustés à la main sans recompter), id rétrogradé
   = `codee_non_prouvee` + cause en prochaine action.
3. `docs/catalogue/INDEX.md` : ajouter ce plan et le rapport
   d'exécution s'ils y ont leur place ; vérifier les compteurs
   cités ailleurs (recherche `disponible_prouvee_ia` dans `docs/`).
4. Aucun déploiement MCP, aucun commit : le coordinateur intègre
   par zones, comme d'habitude.

## 8. Rollback

- **Avant verdict** : tout se passe sur bundles temporaires ; un
  échec ne laisse rien à annuler hors le fichier de tests nouveau
  (supprimable seul, il ne touche ni produit ni suites A1/A2) et
  les plans en attente dans l'inbox temporaire (rejetés/expirés,
  `jti` consommés non réutilisables).
- **Si un apply corrompt la fixture** : jeter le répertoire
  temporaire, consigner le diff fautif comme preuve d'échec de
  l'id concerné ; ne jamais « réparer » la fixture pour faire
  passer le test.
- **Projet réel** : interdit dans cette re-preuve. Un éventuel
  smoke manuel ultérieur se fait sur une **copie** du bundle,
  snapshot avant, restauration par snapshot/undo approuvé, jamais
  sur l'original.
- **Après mise à jour matrice** : rollback = restaurer les 6 lignes
  et les totaux d'avant (diff consigné au §4.4), statuts revenus à
  conditionnels/rétrogradés selon la cause. Aucune donnée
  utilisateur n'est en jeu dans ce rollback documentaire.
- **Si la re-preuve révèle une régression A1/A2** (ex. apply sans
  preuve accepté) : arrêt immédiat, retour au fail-closed, **ne
  jamais** réintroduire l'approbation déclarative locale comme
  contournement ; les 6 ids restent conditionnels et le défaut est
  rapporté comme bloquant sécurité, pas comme échec de fonctionnalité.

## 9. Critic-loop — passe adversariale (à refaire à l'exécution)

Questions hostiles et où le plan y répond :

1. « Le lot générique vert prouve-t-il l'outil direct ? » Non —
   dispatch distinct ; §4.3 impose l'outil nommé par la matrice.
2. « 136 et 137 / 138 et 139, même test compté deux fois ? » Non —
   assertions distinctes §5.3/§5.5 ; sinon un seul des deux ids
   garde le statut.
3. « La géométrie timeline prouve-t-elle le montage ? » Pas sans
   `source_in` — porte G-source §3, recommandation de corriger.
4. « Déplacer vers une piste inventée ? » Porte G-piste §3.
5. « Le double de test prouve-t-il la production ? » Non — niveau
   de preuve étiqueté §6, lot C séparé, double refusé par l'issuer
   épinglé (§4.1.2).
6. « Et si l'arbre bouge pendant la re-preuve ? » Gel + hash §2.2,
   preuves périmées sinon.
7. « Rejeu après redémarrage ? » Déjà couvert par
   `test_restart_replay_and_undo_survive` (captions) ; à étendre à
   un outil clip si le coordinateur veut la même garantie pour
   135–139 — sinon limite écrite §10.
8. « Temps non alignés milliseconde, multi-timelines, multi-pistes
   de sous-titres ? » Refus honnêtes existants dans `derive_state`
   (`write_not_available`) : limites du chemin, pas des ids ;
   les citer dans la preuve plutôt que les découvrir en production.
9. « Qu'est-ce qui ferait échouer ceci chez Nlox, sur son appareil
   réel ? » Émission d'approbation Quantum inexistante (lot C),
   GUI d'approbation non exercée, rendu non prouvé : la re-preuve
   locale ne doit pas être annoncée comme « ça marche dans
   Quantum ».

## 10. Limites et non-vérifié (état au 2026-12-21)

- Recâblage A1/A2 non exécuté à ce jour : baseline §1 toujours
  rouge (31 tests, 4 échecs + 4 erreurs `approval_unverified`).
- Émission Quantum réelle, JWKS, step-up WebAuthn, GUI
  d'approbation : inexistants/non vérifiés (lot C).
- Rendu E2E après split/trim/move, appareil réel, performance :
  non prouvés par ce plan.
- `source_in` (G-source) et piste libre (G-piste) : constats de
  lecture de code sur arbre en mouvement, à re-vérifier sur arbre
  gelé avant de trancher.
- Ce plan n'a rien exécuté d'autre que la baseline lecture seule
  du §1 ; aucun statut n'est changé par ce document.
