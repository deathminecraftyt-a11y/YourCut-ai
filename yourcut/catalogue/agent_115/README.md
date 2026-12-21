# Agent 115 — Automatisation et scripting (1004-1012)

Scripts libres Python/JS jamais exposés (garde `yourcut/mcp/guard.py`) : recettes déclaratives typées validées par `automation_recipes.py` (liste blanche `yourcut.*`, `asset_id` seulement, ordre topologique, approbation par étape, expansion lot rendus/conversions/sous-titres + QA final — skill in-this-town-qa-video : lister le non-vérifié, ne rien publier sans accord).

Preuve locale : `python3 -m unittest test_automation_recipes` → 4 tests OK (2026-12-21). Non prouvé : branchement MCP, import/export/rendu (`_NOT_WIRED` dans server.py), EffectCraft JS et faster-whisper bout en bout via IA.
