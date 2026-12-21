# QA rendu YourCut

Module codé tâche 20 vague 2, rapports t17-a/b, skill
evidence-based-completion. Python stdlib sans dépendance : la machine
de développement n'a pas la toolchain Rust 1.95, le port en crate
`yourcut-qa` se fera en CI avec la même API et les mêmes seuils.

- `analyze(path, preset_id, expected_duration_s, intentional)` →
  rapport JSON : statut pass/warn/fail, probe, loudness LUFS/true
  peak, checks en français avec timecodes, SHA256, `unverified`
  obligatoire.
- Runner sans shell, environnement nettoyé, timeout, plafond sortie.
- Passes audio séparées loudnorm/astats (piège t17-b prouvé).
- Presets versionnés : shorts-1080x1920-30, podcast-audio.
- CLI : `python3 -m yourcut.qa <fichier> [preset]`, exit 2 si fail.
- Tests : `python3 -m unittest yourcut.qa.tests.test_synthetic -v`
  (7 cas lavfi : sain, noir, noir intentionnel, gel+silence -inf,
  écrêtage, mauvais format, corrompu).

Non vérifié : seuils sur contenu réel, vrai rendu du fork, zones
sûres appareil de Nlox, captions structurelles (à brancher vague 3),
première/dernière images jointes (étape aperçus MCP).
