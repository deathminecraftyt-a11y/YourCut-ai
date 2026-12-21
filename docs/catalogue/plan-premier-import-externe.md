# Plan — premier import externe réel (0 → ≥ 1) — YourCut AI by Quantum

- Statut : **plan non appliqué** (2026-12-21 ~16:54 CET). Aucun code modifié,
  aucun test exécuté, aucun commit/push/MCP par ce document.
- Source : `cartographie-prototypes-integration.md` (16:52–16:53 CET), dont le
  fait décisif est : `grep -rl "yourcut\.catalogue"` hors `yourcut/catalogue/`
  = **0 fichier**. Re-mesuré à la rédaction : toujours **0** ; dossiers
  prototypes au 1er niveau : 368 (365 à 16:53 — arbre en mouvement, recompter
  avant application).
- Exception assumée au gel documentaire de la cartographie (§5.1, « plus de
  `plan-*` ») : ce plan est le dernier document avant code. Pas de `qa-plan-*`
  ni de `plan-corrections-*` derrière lui ; la suite est l'application ou
  l'abandon explicite.

## 1. Choix : `journal_audit_sim` → `yourcut/mcp/write_path.py`

Brancher le prototype `yourcut/catalogue/journal_audit_sim/`
(`journal.py`, 342 lignes, 23 tests dans `tests/test_journal.py`) dans le
seul fichier produit `yourcut/mcp/write_path.py`, pour journaliser le champ
`tool` dans le payload `timeline_apply` (gap G1 documenté par le prototype
lui-même).

Pourquoi celui-ci en premier :

1. **Le gap est réel et déjà à moitié câblé.** `server.py:999` passe
   `tool=name` à `agent_loop.apply_plan`, qui le transmet à
   `WritePath.apply(..., tool=tool)` (`agent_loop.py:859`), mais le payload
   journalisé (`write_path.py:1292-1310`) ne contient ni `tool` ni `audit_v`,
   seulement le label générique `pending.label`
   (`Montage MCP (<n> opération(s))`, `write_path.py:790`). Le branchement
   consomme une donnée déjà présente, il n'invente aucun flux.
2. **Logique pure, stdlib seule** (`copy`, `json`, `re`, `dataclasses`) :
   aucun import produit dans le prototype, donc aucun risque de cycle ;
   aucun I/O, réseau, secret, ni état global.
3. **Petit et testé en isolation** : 342 lignes + 23 tests, contre
   1 109–2 561 lignes pour les autres canoniques de la cartographie.
4. **Rétrocompatibilité conçue** : `read_entry` relit les entrées legacy
   (sans `tool`/`audit_v`) avec `tool=None, legacy=True`, et refuse
   fail-closed les entrées partiellement migrées. Les journaux existants
   restent lisibles.
5. **Allowlists alignées aujourd'hui** : `WRITE_TOOLS` (prototype) ==
   `_PLAN_TOOLS` (`server.py:514-518`), 9 outils, vérifié par parsing AST à
   la rédaction. Le branchement doit ajouter un test qui verrouille cette
   égalité (voir §3, étape 3), sinon la duplication dérivera en silence.

Pourquoi pas les autres canoniques en premier :

| Candidat | Raison de ne pas commencer par lui |
|---|---|
| `approval_verifier_v2` (priorité §5.2 cartographie) | Sécurité critique + dépendance `jti_store` : un premier branchement doit prouver la mécanique d'intégration, pas risquer le verrou des écritures IA. Reste le deuxième chantier. |
| `ai_tool_mapping_v2`, `effect_catalogue_v2`, `spec_normalizer_v2` | 1 403–2 561 lignes, cible `core/catalog.py` sans appelant naturel unique identifié : risque de brancher un registre parallèle. |
| `ci_gate_v2` | Touche CI/release : effet visible seulement en CI, preuve locale faible, rollback plus lent. |
| `jobs_idempotence_v2` | `sqlite3` + état durable : double l'idempotence existante (`core/idempotence.py`), fusion à concevoir avant import. |
| `_qc_sim` (container, loudness…) | La cartographie demande d'abord un socle commun dans `yourcut/qa/` ; brancher une règle seule crée le module quasi-identique n°1 sur 24. |

## 2. Périmètre exact de l'application (quand elle sera autorisée)

Fichiers touchés, et eux seuls :

1. `yourcut/mcp/write_path.py` — un import + deux points d'appel (ci-dessous).
2. `yourcut/mcp/tests/test_write_path.py` — tests du branchement (§4).
3. Éventuellement `yourcut/mcp/tests/test_server.py` — un test bout en bout
   via le dispatch serveur, si le harnais existant le permet sans nouveau
   fixture lourd.

Interdits pendant ce chantier : modifier le prototype (il est consommé tel
quel ; tout défaut trouvé = arrêt et rapport, pas de retouche silencieuse),
toucher `server.py`/`agent_loop.py` (le flux `tool` existe déjà), déployer
le MCP, renommer/déplacer le prototype.

### Point d'appel A — écriture (payload `timeline_apply`)

Dans `WritePath.apply`, remplacer la construction manuelle du payload
(`write_path.py:1292-1310`) par :

```python
from yourcut.catalogue.journal_audit_sim import (
    JournalAuditRefusal, build_timeline_apply_entry, read_entry)
...
payload = build_timeline_apply_entry(
    tool=tool,
    operations=pending.encoded_operations,
    fields={project_id, actor_id, plan_id, plan_hash, base_revision,
            result_revision, proposed_state_hash,
            idempotency_key_hash, request_hash})  # valeurs actuelles
```

- Les champs `*_hash` passent le scan anti-secret du prototype (exemption
  explicite) ; `kind`/`tool`/`label`/`operations` sont réservés et dérivés
  par le prototype — ne pas les remettre dans `fields`.
- Le label journalisé devient `Montage MCP (<tool>, <n> opération(s))`.
  Le label d'historique (`apply_batch(pending.label, ...)`,
  `write_path.py:1318-1319`) **reste inchangé** dans ce chantier :
  divergence label journal / label historique assumée et notée, à traiter
  séparément si Nlox le demande.
- **`tool=None`** : `apply()` l'accepte aujourd'hui (appelants directs et
  tests), et `build_timeline_apply_entry` le refuse. Décision du plan :
  phase 1, si `tool is None`, conserver le payload legacy actuel (branche
  explicite, testée, commentée « audit legacy, aucun outil inventé ») ;
  le chemin serveur passe toujours `tool=name`, donc le nouveau format est
  le chemin réel. Rendre `tool` obligatoire = chantier suivant, après
  inventaire des appelants directs. Ne pas inventer un outil par défaut.

### Point d'appel B — relecture (restauration)

Dans `_restore_from_journal` (`write_path.py:500-551`), pour chaque payload
`tx.prepared` de kind `timeline_apply`, appeler `read_entry(payload)` avant
de l'enregistrer dans `prepared` ; convertir `JournalAuditRefusal` en
`WritePathError("journal_inconsistent", ...)` sans rééchoer la valeur
refusée. Effet : legacy accepté, nouveau format validé (cohérence
tool/label/compte), entrée altérée ou partiellement migrée refusée
fail-closed à l'ouverture — cohérent avec le comportement actuel du
journal (corruption = lecture refusée, jamais devinée).

## 3. Étapes d'application

0. **Préconditions (arrêt si échec)** :
   - Recompter le compteur d'imports externes (commande §4.1) : doit valoir
     0, sinon un autre branchement a eu lieu — réévaluer au lieu d'empiler.
   - **Gate packaging** : `yourcut/catalogue/` n'a pas de `__init__.py`
     (namespace package, fonctionne depuis le checkout) et aucun
     `pyproject.toml` n'a été trouvé à la racine ; le tarball Linux stage
     les binaires Craft, pas l'arbre Python. Vérifier comment
     `write_path.py` est livré/exécuté en réel (MCP local depuis le dépôt ?)
     et que `yourcut/catalogue/journal_audit_sim/` part avec. Si le runtime
     livré n'embarque pas `yourcut/catalogue/`, **stop** : l'alternative
     (promouvoir le module dans `yourcut/core/`, prototype absorbé+gelé)
     change la métrique et exige une décision explicite.
   - Vérifier que l'arbre n'a pas bougé sur les 3 fichiers du périmètre
     (`git diff` ciblé) ; d'autres agents travaillent en parallèle.
1. Import + point d'appel A, branche `tool=None` legacy explicite.
2. Point d'appel B (validation à la restauration).
3. Tests (§4), dont le verrou `WRITE_TOOLS == _PLAN_TOOLS` (import des deux
   constantes dans le test — c'est le seul endroit où les deux listes se
   rencontrent).
4. Preuves (§4) collées dans le rapport d'application ; compteur 0 → 1.
5. Gel du prototype : marquer `journal_audit_sim` « intégré, ne pas
   étendre » dans la cartographie lors de sa prochaine régénération (pas de
   nouveau document). La promotion éventuelle vers `core/` reste ultérieure.

## 4. Preuves exigées (evidence-based-completion)

Aucune n'est produite par ce plan ; toutes sont à produire à l'application.

1. **Métrique** — avant/après, même commande :
   `grep -rl "yourcut\.catalogue" --include='*.py' yourcut/ | grep -v '^yourcut/catalogue/' | wc -l`
   Attendu : `0` avant, `1` après (le fichier `write_path.py` ; les tests
   du branchement importent le prototype aussi — les exclure du compteur
   produit ou annoncer les deux comptes, produit et tests, séparément).
2. **Tests existants non régressés** :
   `python3 -m unittest yourcut.catalogue.journal_audit_sim.tests.test_journal`
   (23 tests) et la suite `yourcut.mcp.tests.test_write_path`, plus
   `test_agent_loop`/`test_server` si touchés indirectement. Sorties
   réelles collées, pas un résumé.
3. **Nouveaux tests du branchement** (dans `test_write_path.py`) :
   - apply avec `tool="yourcut.clip_trim"` → payload journalisé relu depuis
     le fichier JSONL : `tool`, `audit_v=1`, `approval_tool`,
     `operation_count`, label dérivé exacts ;
   - apply avec `tool=None` → payload legacy inchangé (pas de `tool`
     inventé), restauration OK ;
   - restauration d'un journal legacy pré-branchement (fixture construite
     dans le test) → OK, `legacy=True` ;
   - payload altéré (label forgé, ou `tool` sans `audit_v`) → restauration
     refusée `journal_inconsistent`, valeur refusée absente du message ;
   - champ secret dans `fields` (ex. clé `api_key`) → refus avant
     `journal.prepare`, rien écrit, plan/approbation non consommés
     (vérifier l'ordre : construire le payload **avant** la consommation
     du plan, `write_path.py:1285-1290`, sinon un refus du prototype
     brûlerait l'approbation — point à trancher dans le code, pas ici) ;
   - rejeu idempotent après branchement : même clé → même résultat, aucune
     nouvelle entrée journal ;
   - `WRITE_TOOLS == _PLAN_TOOLS`.
4. **Bout en bout local** : `plan_preview` → approbation → apply via le
   dispatch serveur (`yourcut.clip_trim`) → relecture du journal sur disque
   → redémarrage (nouvelle instance `WritePath` sur le même journal) →
   état restauré identique. C'est la surface réelle ; les tests unitaires
   seuls ne suffisent pas.
5. **Non-vérifié à déclarer** dans le rapport d'application : appareil réel
   de Nlox, MCP déployé (interdit à ce stade), packaging livré si le gate
   §3.0 n'a pu être prouvé que depuis le checkout.

## 5. Rollback

- Le branchement tient en un diff sur 2–3 fichiers : rollback = revert de
  ce seul diff/commit, aucun autre fichier impliqué.
- **Compatibilité des journaux écrits entre-temps** : l'ancien code ignore
  les champs supplémentaires (`tool`, `audit_v`, `approval_tool`,
  `operation_count`) — `_restore_commit` ne lit que les clés connues ;
  seul le label restauré dans l'historique portera le nouveau format.
  À prouver par le test §4.3 (fixture nouveau format relue par le chemin
  legacy) avant de l'affirmer en production.
- Aucune migration de données, aucun format de fichier nouveau : le journal
  reste du JSONL chaîné par hash, inchangé.
- Si le point d'appel B bloque l'ouverture de journaux réels (entrées
  anciennes non conformes au legacy strict, ex. label générique mais compte
  incohérent) : rollback partiel possible — retirer B seul, garder A
  (écriture nouveau format, relecture tolérante), puis rapporter les
  entrées fautives avant de réactiver B.

## 6. Limites et passe critique (critic-loop)

- **Attribution d'outil non liée aux opérations** : l'allowlist vérifie que
  `tool` est un des 9 outils plan, pas qu'il correspond aux opérations
  appliquées. Le serveur dérive `tool` du dispatch (fiable), mais un
  appelant direct de `WritePath.apply` pourrait journaliser `clip_trim`
  pour un lot timeline. Acceptable en phase 1 (appelant local de
  confiance, déjà le cas pour `actor_id`), à noter comme limite d'audit —
  ne pas présenter le champ `tool` comme une preuve cryptographique.
- **`tool=None` laisse un chemin legacy permanent** tant que la phase 2
  (outil obligatoire) n'est pas faite : le compteur d'imports passera à 1
  même si un appelant direct continue en legacy. La preuve §4.4 (chemin
  serveur) est donc indispensable, le compteur seul ne prouve rien.
- **Duplication d'allowlist** : le verrou de test (§4.3) détecte la dérive,
  il ne l'empêche pas ; ajouter un outil plan exigera de toucher les deux
  listes, fail-closed entre-temps (le journal refusera le nouvel outil) —
  comportement voulu, mais à connaître avant de brancher
  `transition_set`/`keyframe_set`.
- **Ordre de consommation du plan** (§4.3) : si la construction du payload
  reste après `approvals.consume`, un refus du prototype (secret, outil
  hors allowlist) brûle plan + approbation sans rien écrire. Fail-closed
  mais hostile ; le plan exige de trancher et tester, sans prescrire ici.
- **Classification par lecture ciblée** : ce plan repose sur la
  cartographie (noms + tailles) et la lecture de `journal.py`,
  `write_path.py` (extraits), `server.py:514-518/976-1000`,
  `agent_loop.py:833-875`. Aucun test exécuté, aucun diff de contenu entre
  prototypes, état des 266+ fichiers non commités non audité. Les numéros
  de ligne datent de la rédaction et dériveront avec l'arbre en mouvement.
- **Ce que ce branchement ne prouve pas** : ni l'intégration des 367 autres
  prototypes, ni la qualité du prototype au-delà de ses 23 tests, ni le
  comportement sur l'appareil de Nlox ou dans un packaging livré.
