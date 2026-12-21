# Agent 117 — plugins / journal / thèmes (ids 1021-1029)

Logique pure testée, **non branchée** UI/MCP : `plugin_registry.py` (manifeste
déclaratif, liste blanche, désactivé par défaut), `script_compat.py` (jamais
d'exécution, conversion en recette typée), `automation_log.py` (résumé/filtre
du journal), `theme_tokens.py` (clair/sombre, couleur libre, contraste WCAG).
Tests : `python3 -m unittest discover -s yourcut/catalogue/agent_117` (11 OK).
Classification : `docs/catalogue/agents/agent-117.json`.
