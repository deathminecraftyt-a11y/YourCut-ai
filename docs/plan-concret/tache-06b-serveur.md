# Tâche 6b/13 — Exposition serveur local des 8 canoniques branchés (2026-12-21)

Suite de `tache-06-outils72.md`. Zone exclusive respectée :
`yourcut/mcp/server.py`, alignement scopes des 8 canoniques dans
`yourcut/mcp/scopes.py`, tests d'alignement
(`yourcut/mcp/test_scopes.py`, `yourcut/mcp/tests/test_server.py`,
compteur `yourcut/mcp/tests/test_guard.py`), manifeste tâche 12
régénéré, ce checkpoint. **Aucun commit/push.** Approbation/
`write_path` (tâche 3) et CLI non touchés ; aucun déploiement MCP
Quantum (dernière étape).

## Compte exact

Cœur gelé inchangé : **72 = 38 + 12 + 19 + 1 + 2**.

| État | Compte |
|---|---|
| Base enregistrée (serveur local) | 38 = 32 branchés + 6 déclarés non branchés (`write_not_available`) |
| Canoniques branchés exposés | **8 / 34** (lecture seule, vague 1) |
| Canoniques restants non branchés, **jamais listés** | **26** (6 lecture + 20 écriture) |
| Total enregistré/exposable serveur local | **46** = 38 + 8 |
| Total réellement branché du cœur | **40 / 72** = 32 + 8 |

`tools/list` par scope (prouvé) : aucun scope **0** ;
`quantum:yourcut:read` **24** (16 base + 8 canoniques) ;
`quantum:yourcut:write` **46** (24 lecture + 22 écriture) ;
`quantum:full` **46**. Table `scopes.TOOL_SCOPES` : **46**
(24 read / 22 write), approbation des 8 = `none`. Les 26 restants
ne sont pas dans `TOOL_SCOPES` (jamais listés, jamais autorisés).

Les 8 exposés : `yourcut.template_list`, `yourcut.preset_list`,
`yourcut.qa_catalog_list`, `yourcut.qa_check`,
`yourcut.qa_file_check`, `yourcut.render_estimate_size`,
`yourcut.render_estimate_time`, `yourcut.export_preview`
(specs typées `registry_tools.tool_specs()`, exportées aussi en
`server.CANONICAL_TOOL_SPECS`).

## Dispatch et refus typés

- Appel des 8 : `authorize_tool` (scope read) → garde arguments
  bruts (`raw_command_refused`) → `CanonicalTools.call` (schéma
  fermé validé avant moteur) → erreur typée
  `CanonicalToolError.code/message_fr` en résultat `isError`.
- Appel direct des 26 non branchés : **scope du registre gelé
  contrôlé d'abord** (client lecture seule : les 20 écritures →
  `insufficient_scope` + `missing_scope` ; les 6 lectures →
  refus suivant), puis dispatch canonique →
  **`tool_not_available` + raison exacte** (26/26 testés en un
  processus stdio, scope write). Aucune mutation (hash bundle
  inchangé), aucune demande d'approbation déposée pour une action
  impossible (répertoire `pending` absent, testé). Aucun
  contournement de l'approbation contenu exact : les 8 sont en
  lecture seule, les écritures canoniques restent refusées.

## Manifeste tâche 12 régénéré (cohérent)

`docs/plan-concret/tache-12/generer-manifest.py` régénéré puis
`--check` OK (113 710 octets) : **49 exposables patch** =
40 branchés + 6 déclarés non branchés + 3 service relais ;
lecture **26** (24 + 2 service), écriture **23** (22 + pairing) ;
**26 canoniques non exposés**. C'est exactement le total attendu
noté dans `tache-12-mcp-quantum.md` après alignement
serveur+scopes. Générateur non modifié (zone tâche 12) ; note
pour son propriétaire : sa liste `erreurs_honnetes` ne cite pas
encore `tool_not_available` (refus local des 26, non exposés au
patch).

## Preuves (sorties réelles, 2026-12-21)

- `python3 -m unittest yourcut.mcp.test_scopes
  yourcut.mcp.tests.test_server` : **63 tests OK** (122 s ;
  stdio réel : listes 0/24/46/46, 6 des 8 canoniques appelés via
  stdio — preset/template/qa_catalog/qa_check/2 estimations —,
  arguments invalides et bruts refusés, 26/26 refus typés).
  `export_preview`/`qa_file_check` via stdio non rejoués ici :
  prouvés par `test_registry_tools` (tâche 6, bundle/MP4 réels).
- `python3 -m unittest yourcut.mcp.tests.test_guard
  yourcut.mcp.tests.test_registry` : **32 tests OK**.
- `python3 -m yourcut.mcp.registry` : exit 0, `registre_erreurs:
  []`, `branche_reel 40`, `canonique_non_enregistre 26`.
- Manifeste : génération + `--check` OK, totaux ci-dessus.
- `py_compile` server/scopes OK.

## Non vérifié / reste

- Aucune exposition MCP Quantum live (par conception, dernière
  étape) ; relais local (`relay_service`) non étendu aux 8 —
  hors zone, à traiter avant déploiement tâche 12.
- `registry.valider_serveur_reel` ne confronte pas encore les
  specs canoniques du serveur (il lit base + jobs + écriture) ;
  la parité 46 est prouvée par le manifeste tâche 12
  (tools/list ↔ registre enregistré ↔ TOOL_SCOPES), pas par le
  registre seul. Durcissement possible hors zone 6b.
- Estimations non calibrées sur l'appareil de Nlox (déclaré dans
  les réponses) ; QA fichier prouvée sur synthétique (tâche 6).
- Vagues suivantes inchangées : 26 restants (écriture via
  approbation tâche 3, moteurs, stores/comptes).
- Matrice 1320 non promue par cette tâche.
