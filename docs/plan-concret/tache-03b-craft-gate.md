# Tâche 3b — Branchement produit CraftAdapter + gate signé (checkpoint, 2026-12-21)

Suite de `tache-03-approbation.md` (trou restant : « CraftAdapter
n'est encore appelé par aucun chemin produit »). Zone exclusive :
appelant produit dans `yourcut/mcp/agent_loop.py` + tests
`yourcut/mcp/tests/test_craft_gate_product.py`. **Aucun commit/push.**
Ni registre tâche 6 (`registry.py`/`registry_tools.py`/serveur), ni
relais tâche 12 (`relay*`) touchés. Arbre préexistant préservé.

## Branchement réalisé

- `AgentLoop.craft_adapter(ident, *, confinement, binaries,
  project_paths=None, registry=None, timeout_s=None)` : appelant
  produit unique de `CraftAdapter`. Le gate est **toujours**
  `craft_approval_gate(ident)` (assertion Ed25519 revérifiée à
  chaque appel : signature sous épingle, hash exact, niveau,
  expiration, approbateur local, rejet). Aucun paramètre
  `approval_gate`/`gate`/`approved` : impossible de le retirer ou
  le remplacer par ce chemin → aucune auto-approbation.
- `AgentLoop.execute_craft_calls(ident, calls, *, confinement,
  binaries, ...)` : construit l'adaptateur ci-dessus puis
  `execute_many` (pré-validation du lot entier avant le premier
  processus). Retour public `{approval_request_id, executed, count}`
  sans chemin serveur. Échec moteur en cours de lot =
  `AgentLoopError` typé portant `completed`, rien masqué.
- Fail-closed : ident mal formé, confinement absent/non typé,
  binaires absents/vides, lot vide/non typé/> 512, registre livré
  illisible, configuration adaptateur invalide → `AgentLoopError`
  typé (`invalid_argument`/`craft_config`/code adaptateur), aucun
  adaptateur utilisable, zéro processus. `registry=None` =
  registre sémantique livré (`load_registry`).
- `confinement`/`binaries`/`project_paths` = configuration produit
  locale explicite (racines, CLI Craft installées, projets moteur),
  jamais devinée ni élargie ici. Lectures `none` sans approbation
  (comportement adaptateur inchangé) ; toute écriture et tout appel
  `plan`/`enhanced` exige l'assertion signée au niveau requis
  (`enhanced` jamais couvert par une approbation `plan`).
- `jti` non consommé par le gate ni par l'exécution Craft : la
  consommation unique reste au point d'engagement du plan/action
  (inchangé, tâche 3). Plan consommé/rejeté/expiré → gate fermé.

## Preuves (tests locaux, unittest, faux `filmcraft-cli`)

- Nouveau `test_craft_gate_product` : **10 tests OK** (5 s) —
  gate non-paramètre (signature + `TypeError` si injecté), config
  produit absente fail-closed, écriture avant approbation /
  ident inconnu / lot mixte lecture+écriture / plan rejeté =
  `approval_required` et **zéro processus lancé** (enregistrement
  du faux CLI vide), `enhanced` sous approbation `plan` =
  `enhanced_approval_required` zéro lancement, écriture après
  assertion signée exécutée (`--save`, résultat public sans
  chemin), lecture `none` sans approbation, fabrique
  `craft_adapter` fermée avant / ouverte après approbation.
- Régression zone : `test_craft_adapter +
  test_craft_adapter_operations + test_agent_loop_security` →
  **61 tests OK** (39 s). `py_compile` OK.
- `rg CraftAdapter\(|execute_craft_calls` hors tests : seul
  `agent_loop.py` (l. 1520/1567/1574) — appelant produit unique.

## Non vérifié / limites honnêtes

- Aucun outil MCP n'expose encore `execute_craft_calls` et aucune
  découverte de binaires/racines n'est branchée côté serveur ou
  packaging : c'est le registre tâche 6 / l'intégration, hors zone
  ici. L'appelant produit existe, est fail-closed et testé ; le
  câblage outil devra fournir la configuration locale et l'ident
  du plan approuvé, sans pouvoir toucher au gate.
- Le gate lie l'exécution au niveau + à l'assertion signée de la
  demande, pas au contenu des `CraftCall` : les opérations de plan
  actuelles n'ont pas encore de traduction en appels Craft
  (mapping tâche 6). Tant que ce mapping n'existe pas, un ident
  approuvé au niveau `plan` couvre tout appel Craft `plan`
  allowlisté pendant la fenêtre de validité de l'assertion.
- Pas de test avec un vrai binaire Craft ni sur appareil réel ;
  faux CLI uniquement, comme le reste de la zone adaptateur.
