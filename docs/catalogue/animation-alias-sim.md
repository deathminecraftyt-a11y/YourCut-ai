# Prototype `animation_alias_sim` — renommage simulé `animation.2d/3d`

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/animation_alias_sim/`
(`sim.py`, `test_animation_alias_sim.py`, `__init__.py`, `__main__.py`)
+ ce document. **Simulation mémoire seulement : aucun JSON, aucun code
existant modifié, aucune matrice régénérée, aucun commit/push.**
Sources : `audit-animation-alias.md` (option A recommandée, décision
humaine requise avant `--apply`), `ai-tool-mapping-v2.md`,
`spec-normalizer-v2.md` ; skill `evidence-based-completion`.

## Ce qui est simulé

Renommage synchronisé des 4 occurrences primaires recensées par
l'audit, et d'elles seules :

| id | Ancien nom (alias consigné) | Nouveau nom canonique | Surfaces |
|---|---|---|---|
| 342 | `yourcut.animation.2d` | `yourcut.animation_2d` | rapport agent-039 + `agent_039/spec.json` `tools[7]` |
| 343 | `yourcut.animation.3d` | `yourcut.animation_3d` | rapport agent-039 + `agent_039/spec.json` `tools[8]` |

Les ids 337/338 (`animation.image` / `animation.video`, sains) ne
sont jamais touchés — un test synthétique reproduit le piège
« anciens noms portés par 337/338 » et exige le refus
(`cible_inattendue`).

- **Alias consigné** : table validée par le prototype `alias_outils`
  (`build_alias_table`) — ancien nom résolu vers le nouveau
  (`is_alias=True`), nouveau nom identité, seuls `animation_2d` /
  `animation_3d` exposables au MCP, l'alias ne l'est jamais
  (`alias_exposed_mcp` sinon). Côté rapports simulés, raw préservé :
  `ai_tool` = nouveau nom, `ai_tool_raw` = ancien nom inséré juste
  après `ai_tool` (ordre des autres clés inchangé).
- **Spec simulée** : seul `name` change (`tools[7]`/`tools[8]`).
  Limite prouvée par test : porter aussi `ai_tool_raw` = ancien nom
  dans la spec fait échouer le normaliseur v2 (`SpecConflictError`,
  raw incohérent avec le nouveau nom). L'ancien nom reste donc
  consigné par la table d'alias et par le `ai_tool_raw` du rapport ;
  amender le normaliseur pour accepter un raw-alias, ou accepter
  l'alias externe à la spec, est une décision d'intégration ouverte.
- **Aucune collision** : avant renommage, les nouveaux noms sont
  absents des 1320 `ai_tool`, des outils et mentions développés du
  mapping v2, et des noms/`ai_tool_raw` normalisés des 1151 outils
  spec ; toute présence préexistante, occurrence des anciens noms
  hors des 4 emplacements, état partiel (une cible migrée, l'autre
  non), désynchronisation rapport/spec, `ai_tool_raw` préexistant
  sur une cible ou totaux ≠ 1320/1151 → refus fail-closed
  (`SimulationRefusee`, code stable nommé). État déjà simulé conforme
  → second passage no-op (`deja_migre`, 0 changement).
- **Rollback** depuis le seul état simulé (`restaurer`) : `ai_tool`
  restauré depuis `ai_tool_raw` vérifié contre l'alias consigné,
  champ ajouté retiré, spec renommée en sens inverse ; restauration
  exacte des valeurs **et de l'ordre des clés**, empreinte SHA-256
  du JSON canonique identique à l'empreinte d'origine. Rollback
  incohérent (raw altéré) refusé.

## Preuves exécutées (2026-12-21, corpus réel lecture seule)

```
$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m yourcut.catalogue.animation_alias_sim
alias consigné : {'yourcut.animation.2d': 'yourcut.animation_2d', 'yourcut.animation.3d': 'yourcut.animation_3d'}
changements simulés : 4 (rapports ids 342/343 + agent_039 tools[7]/[8])
mapping v2 : 1318/1320 ok avant (non-ok ids [342, 343]) -> 1320/1320 après
spec v2 : 1149/1151 noms avant (sans nom 2) -> 1151/1151 après, idempotente=True
collision : aucune (nouveaux noms absents avant, vérifié)
rollback exact : True (empreinte avant=a47c1629634cb156… après=ffc364e27fb3475d… rollback=a47c1629634cb156…)
aucun fichier écrit, aucun JSON/code modifié
```

```
$ PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=. python3 -m unittest \
    yourcut.catalogue.animation_alias_sim.test_animation_alias_sim \
    yourcut.catalogue.ai_tool_mapping_v2.test_ai_tool_mapping_v2 \
    yourcut.catalogue.spec_normalizer_v2.test_spec_normalizer_v2 \
    yourcut.catalogue.alias_outils.test_alias_outils
Ran 139 tests — OK   (19 nouveaux + 58 mapping v2 + 39 spec v2 + 23 alias)
```

Détail prouvé par les 19 tests : mapping 1318/1320 → **1320/1320**
(non-ok avant = exactement ids 342/343, `glued_suffix`) ; spec
1149/1151 → **1151/1151** noms canoniques (sans nom avant = les 2
`a_trancher` agent_039), normaliseur idempotent sur l'état simulé ;
4 changements exactement, toutes autres lignes et spec égales à
l'origine ; entrées non mutées et hashes des sources inchangés
(`agent-039.json` `a0c94cf0…`, `agent_039/spec.json` `59f5f27a…`,
avant = après) ; refus collision (rapport et spec), cible 337/338,
spec désynchronisée, état partiel, totaux, rollback incohérent ;
`to_dict()` JSON strict.

## Non vérifié / décisions restantes

- **Décision humaine toujours requise** avant tout renommage réel
  (`--apply`) : cette simulation prouve la mécanique de l'option A,
  elle ne la décide pas. Restent ouverts (audit §4) : sortie de
  l'espace de noms `animation.*`, absence de verbe dans
  `animation_2d/3d`, correction des ids 337/338 → 342/343 dans
  `ai-tool-mapping-v2.md` (hors zone), alignement de
  `resolution_matrice`, consommateurs externes des anciens noms.
- Diff de matrice simulé non produit : 2 cellules `ai_tool`
  changeraient (ids 342/343), à confirmer au branchement du builder
  retenu ; golden96 anticipe déjà les nouveaux noms (audit §2.2),
  non re-vérifié ici.
- Existence réelle des outils `animation_2d/3d` dans le registre MCP
  et comportement d'un client MCP face à l'alias : non confrontés,
  aucun outil enregistré par ce prototype.
- Forme définitive de l'alias consigné en production (table
  `alias_outils`, `ai_tool_raw` rapport, éventuel raw-alias spec
  après amendement du normaliseur) : à trancher à l'intégration.
