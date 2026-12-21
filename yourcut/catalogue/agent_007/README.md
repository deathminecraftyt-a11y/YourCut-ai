# Agent 007 — Importation (ids 53-61)

Skills: video-creator-ai, in-this-town-qa-video (QA: preuves, lister le non-vérifié).
`spec.json`: outils IA typés yourcut.* (asset_id+sha256, approbation plan exact, aucun shell/path libre).
`import_parsers.py`: validation pure stdlib (SRT/VTT/ASS/EDL/transcript/.cube/police/sniff AAF-projet), fail-closed, bornée.
Test exécuté: `python3 -m unittest test_import_parsers -v` → 4 tests OK.
Non prouvé: intégration IA bout en bout (asset_import YourCut non câblé), application timeline Craft via MCP, ASS complet (styles), import police + licence.
