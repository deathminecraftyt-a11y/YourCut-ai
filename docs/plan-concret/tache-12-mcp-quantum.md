# Checkpoint tâche 12/13 — Intégration YourCut + CLI complet dans le MCP Quantum unique (préparation locale)

Date : 2026-12-21 ~18:50 CET. Zone exclusive tâche 12. **Aucun
déploiement, aucun push, aucun outil MCP appelé** (préparation
seulement ; le MCP live reste à 89 outils, guide v1.16.0, sans aucun
`yourcut.*` ni scope `quantum:yourcut:*` — décision Nlox : MCP en
dernier, quand tout est fini et prouvé). Connecteur
`custom.quantum-mcp/CONNECTOR.md` lu avant travail ; `ecosystem.guide`
non appelé car aucun outil MCP appelé (règle respectée par abstention).

## Livré (dans `docs/plan-concret/tache-12/`)

1. **`generer-manifest.py`** — génère le manifeste d'intégration depuis
   les sources réelles croisées : serveur local `McpServer`
   (initialize + tools/list, scope write), registre gelé
   (`registry.ENTREES`), table scopes/approbations (`scopes.py`).
   Fail-closed : tout écart entre les trois sources, tout outil brut
   (`command_run`/`ui_*`) ou scope incohérent fait échouer la
   génération. Mode `--check` pour la CI/parité.
2. **`yourcut-mcp-manifest.json`** (100 708 octets) — instantané
   cohérent généré et revérifié (`--check` OK) :
   **41 outils exposables** = 32 branchés + 6 déclarés non branchés
   (refus typé `write_not_available`) + 3 service relais
   (`yourcut.status`, `yourcut.device_status`,
   `yourcut.pairing_start`) ; 18 lecture / 23 écriture ;
   scopes `quantum:yourcut:read|write` + libellés FR de consentement ;
   **41 commandes CLI** `quantum yourcut <commande>` pour
   `cli.catalog`/`cli.run` ; 34 canoniques listés comme **non
   exposés** (jamais annoncés tant que non branchés) ; schémas
   d'entrée/sortie et annotations réels par outil ; erreurs honnêtes.
3. **`patch-mcp-quantum-spec.md`** — spécification exacte du patch à
   appliquer le jour du déploiement : scopes + consentement, génération
   des entrées `TOOLS` depuis le manifeste (pas de copie manuelle, test
   de parité), dispatch relais générique, **pas de `plan_apply`
   inventé**, CLI complète par le seul ajout de `yourcut` à
   `CLI_PROJECTS` + enum `cli.catalog`, guide 06 + bump version +
   parité guide↔tools/list, allowlist connecteur dans le même lot,
   ordre de déploiement et retest.
4. **`retest-list-tools.py`** — retest live préparé, **non exécuté**
   (à lancer après déploiement seulement) : `ecosystem.guide` d'abord,
   parité `list-tools` ↔ manifeste, `cli.catalog {project:"yourcut"}`,
   `cli.run quantum yourcut status` honnête, refus d'écriture sans
   approbation. Compilation vérifiée (`py_compile` OK).

## Preuves (sorties réelles, 2026-12-21)

- `generer-manifest.py` → `{'outils_exposes_patch': 41, 'branche': 32,
  'declare_non_branche_refus_type': 6, 'service_relais': 3,
  'canonique_non_expose': 34, 'lecture': 18, 'ecriture': 23}`, puis
  `--check` → `OK manifeste à jour`.
- CLI locale : `python3 -m yourcut.cli --json catalog` = 72 commandes
  (cœur gelé), scopes read 30 / write 42 ; croisement catalogue ↔
  registre : mêmes 72 noms, mêmes statuts (au moment du croisement).
- `python3 -m unittest yourcut.mcp.test_scopes` → **36 tests OK**.
- Ancien patch 12 outils (`docs/mcp-quantum-yourcut-preparation.patch`,
  branche `yourcut-rebase-96`, base 84 outils/guide v1.11.0) identifié
  comme **périmé** face au live 89 outils/guide v1.16.0 et à la surface
  réelle 38 enregistrés : à rebaser pour son relais appareil, pas à
  appliquer tel quel.

## Constat transitoire (autre agent, tâche 6 en cours)

Vers 18:52 CET, le registre a basculé 8 canoniques en `branche`
(`template_list`, `render_estimate_size`, `render_estimate_time`,
`export_preview`, `preset_list`, `qa_check`, `qa_file_check`,
`qa_catalog_list`) sans que le serveur local ni `scopes.TOOL_SCOPES`
les exposent encore. Preuve : régénération refusée fail-closed
(`tools/list != registre enregistré : manquants=[…8 outils…]`) et
`registry --check` en échec. Le manifeste commité reste donc
l'instantané cohérent 41 ; après alignement serveur+scopes, régénérer
→ attendu 49 exposables (40+6+3), 26 canoniques non exposés. Ne pas
« corriger » depuis la tâche 12 : c'est la zone tâche 6.

## Reste avant déploiement (dans l'ordre)

1. **Relais local complet** (le gros reste) : aujourd'hui
   `relay_service.LocalExecutor` n'exécute que 7 lectures +
   `plan_preview`, refuse `plan_apply`
   (`local_approval_required`), tout le reste `unsupported_action`.
   Étendre aux outils enregistrés, écritures en attente d'approbation
   locale exacte + hash, approbation renforcée import/rendu/voix/
   export/création, appairage réel bout en bout, révocation/pause.
2. Alignement registre+serveur+scopes (tâche 6) puis régénération du
   manifeste ; 6 déclarés non branchés et canoniques restants
   (tâches 5–7).
3. **Patch MCP non appliqué ni testé** sur le `main` actuel : le fetch
   du dépôt `quantum-mcp` dans cette session a échoué à un contrôle de
   risque d'exécution (contenu non checkouté, non exécuté, par
   sécurité). Branche/patch local à produire par l'agent principal
   après accord de Nlox, en rebasant le relais de
   `yourcut-rebase-96` et en générant les outils depuis le manifeste.
4. Guide 06 resynchronisé (1 exemple par outil exposé), bump guide,
   parité ∅, allowlist connecteur + `CONNECTOR.md` dans le même lot.
5. Tâches 1–11 prouvées + appareil réel, puis seulement : push,
   déploiement, `retest-list-tools.py` live, annonce, Short (tâche 13).

## Non vérifié

- Aucune preuve live `yourcut.*` (par conception), aucun appareil lié,
  patch serveur non testé, retest non exécuté, totaux susceptibles de
  bouger avec les tâches 5–7 (régénérer le manifeste au déploiement).
