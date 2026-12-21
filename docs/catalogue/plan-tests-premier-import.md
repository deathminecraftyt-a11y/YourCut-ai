# Plan — 7 tests du premier import `journal_audit` — YourCut AI by Quantum

- Statut : **plan non appliqué** (2026-12-21). Aucun code modifié, aucun
  test écrit ni exécuté, aucun commit/push/MCP par ce document. Zone
  exclusive : ce fichier.
- Objet : les tests à écrire **avec** l'application de
  `plan-premier-import-externe.md` (branchement de
  `yourcut/catalogue/journal_audit_sim/` dans `yourcut/mcp/write_path.py`,
  points d'appel A écriture / B relecture). Ce plan ne redécide pas le
  branchement ; il fixe comment on prouvera qu'il marche, bout en bout
  serveur et redémarrage compris.
- Skills : `evidence-based-completion` (preuves §3, non-vérifié §4) et
  `critic-loop` (passe adversariale §4).
- État mesuré à la rédaction (lecture seule) : compteur d'imports
  externes `yourcut.catalogue` hors `yourcut/catalogue/` = **0** ;
  `write_path.py` : `apply(..., tool=None)` l.1077, consommation du plan
  l.1285-1290, payload `timeline_apply` sans `tool` l.1292-1310,
  `_restore_from_journal` l.502-551 ; `server.py` : `_PLAN_TOOLS` l.514,
  dispatch `tool=name` l.995-1000 ; prototype : `WRITE_TOOLS` l.70,
  `build_timeline_apply_entry` l.133, `read_entry` l.206 (342 lignes,
  23 tests). Numéros de ligne datés, arbre en mouvement : revérifier
  avant application.

## 1. Les 7 tests (résumé)

| # | Nom proposé | Fichier cible | Prouve |
|---|---|---|---|
| T1 | `test_server_clip_trim_journal_audit_restart_replay` | `yourcut/mcp/tests/test_server.py` | Bout en bout serveur stdio réel + journal disque nouveau format + redémarrage processus + rejeu idempotent |
| T2 | `test_apply_tool_none_legacy_payload_restart` | `yourcut/mcp/tests/test_write_path.py` | Branche `tool=None` : payload legacy inchangé, aucun outil inventé, restauration OK |
| T3 | `test_mixed_legacy_then_audit_journal_restarts` | `yourcut/mcp/tests/test_write_path.py` | Journal mixte legacy → nouveau format, deux redémarrages, rejeux des deux clés |
| T4 | `test_restore_refuses_altered_audit_entries` | `yourcut/mcp/tests/test_write_path.py` | Point B fail-closed : label forgé, migration partielle, legacy incohérent refusés à l'ouverture, valeur refusée jamais rééchoée |
| T5 | `test_unknown_write_tool_refused_before_plan_consumed` | `yourcut/mcp/tests/test_write_path.py` | Refus du prototype **avant** consommation plan/approbation et avant toute écriture journal ; retry corrigé réussit |
| T6 | `test_journal_write_tools_match_plan_tools` | `yourcut/mcp/tests/test_server.py` | Verrou anti-dérive `WRITE_TOOLS == _PLAN_TOOLS` (9 outils) |
| T7 | `test_prepared_audit_entry_crash_restart_outcome_unknown` | `yourcut/mcp/tests/test_write_path.py` | Préparée nouveau format non commitée (crash) : validée par B, jamais rejouée devinée, projet repart sur nouvelle clé |

Harnais existants réutilisés, aucun nouveau fixture lourd :
`test_server.McpStdioTest.call_tool` lance un **sous-processus serveur
par appel** (`python3 -m yourcut.mcp.server --root <tmp>`, JSON-RPC
stdio) — chaque appel est donc déjà un redémarrage processus ;
`test_agent_loop.AgentLoopTest.cli_approve` pour l'approbation humaine
CLI réelle en sous-processus ; `test_write_path.WritePathTests`
(`preview`/`approve`/`apply`, `FakeClock`, `Journal(...).records()`).

## 2. Détail des 7 tests

### T1 — Bout en bout serveur, journal disque, redémarrage, rejeu

Fixture : bundle `yc_demo` révision 3 avec un clip `clip_1` de 4 000 ms
(modèle `test_agent_loop.make_bundle`, pas celui de `test_server` qui
n'a aucun clip), scope `quantum:yourcut:write`.

1. Processus serveur n°1 : `yourcut.plan_preview` avec
   `operations=[{"op": "clip.trim", "params": {"clip_id": "clip_1",
   "duration_ms": 3000}}]`, `expected_revision=3`, et un `summary_fr`
   sentinelle unique (ex. `RESUME-SENTINELLE-…`). Assert : pas d'erreur,
   `approved=false`, bundle inchangé (hash).
2. Approbation humaine réelle : CLI `python3 -m yourcut.mcp.approve
   --root <tmp> approve <plan_id>` en sous-processus, code retour 0.
3. Processus serveur n°2 (redémarrage) : `yourcut.clip_trim`
   (`clip_id`, `duration_ms=3000`, `plan_id`, `plan_hash`,
   `expected_revision=3`, `idempotency_key` sentinelle). Assert :
   `result_revision=4`, bundle sur disque révision 4 et durée du clip
   3 000 ms en ticks.
4. Relecture du journal **sur disque** :
   `<tmp>/.yourcut-mcp/journals/yc_demo.jsonl` via
   `Journal(path).records()` ; le payload `tx.prepared` de kind
   `timeline_apply` porte exactement `tool="yourcut.clip_trim"`,
   `approval_tool="yourcut.plan_preview"`, `audit_v=1`,
   `operation_count=1`, `label="Montage MCP (yourcut.clip_trim, 1
   opération(s))"`, et les champs préexistants (`project_id`,
   `actor_id`, `plan_id`, `plan_hash`, `base_revision=3`,
   `result_revision=4`, `proposed_state_hash`,
   `idempotency_key_hash`, `request_hash`). Assert négatifs : la clé
   d'idempotence brute et le résumé sentinelle sont **absents du texte
   intégral du fichier journal**.
5. Processus serveur n°3 (second redémarrage) : même appel
   `clip_trim`, même clé. Assert : `replayed=true`, même `journal_tx`,
   bundle toujours révision 4, un seul `tx.prepared` dans le journal.

C'est le test qui prouve le chemin réel (dispatch → `tool=name` →
`agent_loop.apply_plan` → `WritePath.apply` → payload) ; sans lui, le
compteur d'imports à 1 ne prouve rien (§4).

### T2 — `tool=None` : legacy inchangé, aucun outil inventé

Via `WritePathTests` : preview + approve + `apply(...)` **sans**
`tool` (défaut `None`). Assert sur le payload `tx.prepared` relu du
JSONL : **absence** des clés `tool`, `audit_v`, `approval_tool`,
`operation_count` ; `label="Montage MCP (1 opération(s))"` (format
legacy exact) ; autres champs identiques à l'actuel. Puis nouvelle
instance `WritePath` sur le même journal (redémarrage) : révision et
état restaurés, rejeu même clé `replayed=true`, aucune nouvelle entrée.
Un commentaire dans le test nomme la branche « audit legacy, aucun
outil inventé ».

### T3 — Journal mixte legacy → nouveau format, deux redémarrages

1. Apply `tool=None` (legacy, révision 7→8), redémarrage `WritePath`.
2. Nouveau plan sur révision 8, apply `tool="yourcut.clip_trim"`
   (8→9), redémarrage `WritePath`.
3. Assert : état révision 9 restauré ; les deux payloads relus par
   `read_entry` donnent `legacy=True, tool=None` puis `legacy=False,
   tool="yourcut.clip_trim"` ; rejeu des **deux** clés après le second
   redémarrage = `replayed=true`, révision inchangée, toujours deux
   `tx.prepared`.
4. Noter dans le test la divergence assumée par le plan d'import :
   label d'historique (`apply_batch(pending.label)`) inchangé, seul le
   label journal porte le nouveau format — l'assert porte sur le
   journal, pas sur l'historique, pour ne pas figer la divergence
   comme un contrat.

Limite assumée : le « legacy » de T2/T3 est produit par la branche
legacy du nouveau code, pas par un journal réel d'avant branchement.
Il prouve la compatibilité de **format** ; un journal réel anonymisé
de l'appareil de Nlox serait plus fort, aucun n'est connu à ce jour.

### T4 — Restauration fail-closed (point B), chaîne de hash valide

Point critique de construction : altérer une ligne du JSONL à la main
casse la chaîne de hash (`core/journal.py` : `prev_hash`/`event_hash`)
et le refus viendrait de `JournalCorrupt`, pas de `read_entry` — le
test passerait pour la mauvaise raison. Chaque variante est donc
écrite dans un journal **neuf à chaîne valide** : recopier les
enregistrements d'un apply réel jusqu'avant le `tx.prepared` via
`Journal.append_event/prepare/commit` (payloads inchangés), puis
`prepare(payload_altéré)` + `commit`.

Variantes en `subTest`, chacune avec une valeur sentinelle forgée :

- (a) nouveau format, `label` forgé (autre outil ou résumé sentinelle
  dans le label) ;
- (b) migration partielle : `tool` présent, `audit_v` retiré (et
  symétrique si le code le distingue) ;
- (c) legacy incohérent : label générique avec compte faux
  (`Montage MCP (7 opération(s))` pour 1 opération), ou
  `approval_tool` présent sans `tool`/`audit_v`.

Assert pour chaque variante : `WritePath(chemin)` lève
`WritePathError` code `journal_inconsistent` (conversion de
`JournalAuditRefusal` exigée par le plan d'import, point B), et la
sentinelle forgée est **absente de `str(exc)`**. Contrôle positif
obligatoire dans le même test : le journal non altéré s'ouvre sans
erreur (sinon le test prouverait seulement que tout est refusé).

### T5 — Refus prototype avant consommation du plan

Preview + approve, puis `apply(..., tool="yourcut.transition_set")`
(outil déclaré mais non branché plan, hors allowlist). Assert :

- `WritePathError` avec le code du prototype préservé
  (`unknown_write_tool`) — le branchement doit mapper
  `JournalAuditRefusal` sans l'écraser en erreur générique ;
- rien écrit : types d'enregistrements du journal inchangés, révision
  toujours 7 ;
- plan et approbation **non consommés** : `approval_status(plan_id)`
  non `None`, puis retry du **même** preview, même clé,
  `tool="yourcut.clip_trim"` → succès révision 8.

Ce test force la décision laissée ouverte par le plan d'import
(§4.3/§6) : construire le payload **avant**
`approvals.consume` (`write_path.py` l.1285-1290). S'il échoue parce
que le payload est construit après consommation, c'est le code
d'application qu'on corrige, pas le test qu'on affaiblit.

Non couvert ici, volontairement : un champ secret dans `fields`
(ex. `api_key`) n'est pas injectable par l'API publique — `fields`
est construit en interne avec des clés constantes. Le scan anti-secret
reste couvert par les 23 tests du prototype ; fabriquer un monkeypatch
produit pour l'atteindre testerait le monkeypatch. À rouvrir si
`fields` devient un jour alimenté par l'extérieur.

### T6 — Verrou d'allowlist

```python
from yourcut.catalogue.journal_audit_sim import WRITE_TOOLS
from yourcut.mcp.server import _PLAN_TOOLS
self.assertEqual(WRITE_TOOLS, _PLAN_TOOLS)
self.assertEqual(len(WRITE_TOOLS), 9)
```

Seul endroit où les deux listes se rencontrent. Le test détecte la
dérive, il ne l'empêche pas : brancher `transition_set`/`keyframe_set`
plus tard devra toucher les deux listes, fail-closed entre-temps
(comportement voulu, à connaître).

### T7 — Préparée nouveau format non commitée, crash, redémarrage

Modèle `test_journal_commit_failure_outcome_unknown_then_restart`
existant, mais apply avec `tool="yourcut.clip_trim"` et
`journal.commit` remplacé par un `OSError` : assert
`outcome_unknown`, projet empoisonné dans ce processus. Redémarrage
`WritePath` sur le même journal : le point B **valide** la préparée
nouveau format (pas de `journal_inconsistent`), révision restaurée 7,
rejeu même clé = `outcome_unknown` (jamais deviné), puis nouveau
plan + nouvelle clé + `tool="yourcut.clip_trim"` → révision 8. Assert
en plus que le payload préparé sur disque porte bien les champs audit
(`tool`/`audit_v`/`label` dérivé) : la trace d'audit existe même pour
la transaction dont l'issue est inconnue.

## 3. Preuves exigées à l'application (evidence-based-completion)

Aucune n'est produite par ce plan. Le rapport d'application colle les
sorties réelles, pas un résumé :

1. **Compteur d'imports avant/après**, même commande :
   `grep -rl "yourcut\.catalogue" --include='*.py' yourcut/ | grep -v '^yourcut/catalogue/' | wc -l`
   Attendu : 0 avant ; après, annoncer **deux** comptes séparés —
   produit (1 : `write_path.py`) et tests (T1/T3/T6 importent le
   prototype) — ne pas gonfler le compteur produit avec les tests.
2. **Les 7 tests**, sortie complète :
   `python3 -m unittest yourcut.mcp.tests.test_server yourcut.mcp.tests.test_write_path -v`
   (les 7 noms ci-dessus visibles en `ok`).
3. **Non-régression** : suites prototype (23 tests),
   `test_agent_loop`, `test_agent_loop_security`, `test_guard`,
   `test_scopes` — sorties collées. Tout échec préexistant est nommé
   comme tel avec sa preuve d'antériorité (même échec avant le diff),
   pas passé sous silence.
4. **Extrait du journal T1** : le payload `tx.prepared` réel (hashs
   tronqués acceptés, aucune clé brute — il ne doit pas y en avoir),
   montrant `tool`/`approval_tool`/`audit_v`/`label`.
5. **Gate packaging** (précondition du plan d'import §3.0) : preuve
   que le runtime livré embarque `yourcut/catalogue/` (namespace
   package sans `__init__.py`, pas de `pyproject.toml` racine trouvé à
   la rédaction), ou arrêt et décision explicite de promotion vers
   `yourcut/core/`. Les tests ci-dessus tournent depuis le checkout :
   ils ne prouvent pas le packaging.
6. **Diff borné** : `git diff --stat` montrant uniquement
   `write_path.py` + les deux fichiers de tests du périmètre.

Ordre d'exécution conseillé : T6 et T5 d'abord (ils contraignent le
code : allowlist, ordre de construction), puis T2/T3/T4/T7, T1 en
dernier comme preuve bout en bout. Critère d'arrêt : tout échec de
T1/T4/T5 bloque la déclaration « importé » ; on rapporte l'état exact
au lieu de contourner.

## 4. Limites et passe critique (critic-loop)

- **L'attribution `tool` n'est pas une preuve** : l'allowlist vérifie
  que `tool` est un des 9 outils plan, pas qu'il correspond aux
  opérations. T1 prouve que le serveur journalise l'outil dispatché ;
  un appelant direct de `WritePath.apply` pourrait journaliser
  `clip_trim` pour un autre lot. Ne pas présenter le champ comme
  cryptographique.
- **`tool=None` laisse un chemin legacy permanent** (phase 1) : T2 le
  fige comme comportement voulu. Tant que la phase 2 (outil
  obligatoire après inventaire des appelants directs) n'est pas faite,
  « premier import » ≠ « tout est audité ».
- **Rollback non prouvé par ces 7 tests** : relire un journal nouveau
  format avec l'ancien code (qui ignore les champs supplémentaires)
  n'est testable qu'avant le branchement ou par simulation faible.
  Le plan d'import §5 l'affirme par lecture de `_restore_commit` ;
  si on veut une preuve, la produire **avant** d'appliquer (fixture
  nouveau format + checkout d'avant), sinon la déclarer non vérifiée.
- **Borne prototype `_MAX_OPERATIONS=1000`** : aucun des 7 tests ne
  l'exerce côté produit ; si le plafond produit réel diffère, un lot
  légitime > 1 000 opérations serait refusé à l'écriture. À aligner
  ou à déclarer avant application, pas découvert en production.
- **Approbation CLI en CI** : T1 dépend de l'identité de session
  locale (`local_approver_id`) distincte de l'acteur, comme
  `test_agent_loop` existant ; si l'environnement d'exécution les
  confond, T1 échoue pour une raison d'environnement — le rapport
  doit le distinguer d'un échec du branchement.
- **Non vérifié par ce plan** : appareil réel de Nlox, MCP déployé
  (interdit à ce stade, déploiement en toute dernière étape),
  packaging livré, affichage du nouveau label dans l'historique/GUI
  undo, les 367 autres prototypes. Aucun test exécuté à la rédaction :
  les harnais cités sont lus, pas prouvés verts aujourd'hui.
- **Ce qui ferait échouer ceci chez Nlox** : un journal réel ancien
  dont un label legacy ne correspond pas au format générique strict
  (compte incohérent) bloquerait l'ouverture au point B. T4 prouve le
  refus, pas l'absence de tels journaux chez lui. Parade prévue par
  le plan d'import §5 : rollback partiel (retirer B, garder A) et
  rapport des entrées fautives avant réactivation.
