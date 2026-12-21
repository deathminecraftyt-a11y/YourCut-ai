# CLI YourCut AI by Quantum

Harness agent-native local, méthode inspirée de CLI-Anything
(HKUDS, Apache-2.0 ; patterns réimplémentés, aucun code copié).
Backend réel : `yourcut.mcp.server.McpServer` en processus, mêmes
outils typés `yourcut.*` que le MCP Quantum unique à venir.
Jamais de `command_run` brut ni d'outils `ui_*` Craft.

```bash
python3 -m yourcut.cli --root <bundles> tools list
python3 -m yourcut.cli --root <bundles> --json call yourcut.effect_catalog --args '{}'
python3 -m yourcut.cli --root <bundles> --scope quantum:yourcut:write --json call yourcut.plan_preview --args '{...}'
python3 -m yourcut.cli --root <bundles> approve list
python3 -m yourcut.cli --root <bundles> approve show <id>
python3 -m yourcut.cli --root <bundles> approve approve <id> --hash sha256:<hash exact>
python3 -m yourcut.cli --json catalog   # 72 commandes par groupes, parité cli.catalog MCP
python3 -m yourcut.cli --root <bundles> --json effect catalog --args '{}'
python3 -m yourcut.cli registry --check
python3 -m yourcut.cli skill
python3 -m yourcut.cli repl   # TTY seulement, même dispatcher
```

- Registre gelé cœur 72 = 38 + 12 + 19 + 1 + 2 ; 32 branchés,
  6 déclarés non branchés, 34 canoniques non enregistrés (refus
  honnête `not_registered_yet`, jamais simulés).
- Scopes au lancement, défaut lecture seule.
- Écriture : plan → approbation humaine sur contenu exact + hash
  (hors appel IA) → apply avec plan_id/plan_hash/expected_revision/
  idempotency_key.
- Codes de retour : 0 ok, 1 refus/erreur outil, 2 usage.
- `SKILL.md` généré depuis le registre : régénérer avec
  `python3 -m yourcut.cli skill > docs/cli/SKILL.md`.

Non fait : entry point console `yourcut` installé (pas de
pyproject dans le dépôt, packaging installeurs à coordonner),
déploiement `yourcut.*` dans le MCP Quantum unique (dernière
étape, après fin complète prouvée), Short de test après.
