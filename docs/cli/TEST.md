# CLI YourCut — plan et résultats de tests

Plan (méthode CLI-Anything) : unitaires sur dispatcher réel,
refus bruts/inconnus/non-enregistrés, registre 72, JSON stable,
délégation approbation, SKILL.md généré. E2E montage complet via
CLI seule : à faire quand intégration/corrections bugs terminées
et prouvées (pas encore le cas au 2026-12-21 soir).

Résultats 2026-12-21 : `python3 -m unittest yourcut.cli.tests.test_cli`
→ 10 tests OK. `registry --check` → exit 0, cœur 72.
`call yourcut.effect_catalog` réel → catalogue JSON.
`call yourcut.project_list` sans projet lié → refus honnête
`yourcut_not_linked` (comportement serveur, pas un faux succès).
