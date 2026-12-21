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

## Mire alpha Effets -> Montage (`alpha_mire.py`)

Disque blanc à bord doux (rampe d'alpha 16 px, 256×256) en trois
variantes PNG : straight (correct), premultiplied (produit par le
filtre FFmpeg `geq`, étiqueté straight : le bug de passation) et
black_rgb (RGB à zéro dès que A < 255). Chaque variante est compositée
sur fond connu par l'`overlay` FFmpeg et l'assombrissement des 7 380
pixels de bord est mesuré contre la référence analytique ; verdict JSON
(classification straight/premultiplied/black_rgb, bord noir moyen/max,
fraction de pixels assombris > 16/255, SHA256, `unverified`). Sans
FFmpeg : repli Python pur (.rgba + composite analytique), signalé dans
le verdict.

- CLI : `python3 -m yourcut.qa.alpha_mire [dossier]`, exit 2 si fail.
- Tests : `python3 -m unittest yourcut.qa.tests.test_alpha_mire -v`
  (8 cas : straight passe, premultiplied et black_rgb détectés, halo
  clair inverse, repli sans FFmpeg, CLI JSON).
- Mesuré le 2026-12-21 (FFmpeg 9.1) : straight assombrissement moyen
  0,17/255, fraction bord noir 0,000 ; premultiplied lu en straight
  46,03/255, fraction 0,946 ; black_rgb 124,27/255, fraction 0,980.

Non vérifié : passation réelle du fork (alpha vidéo WebM/ProRes 4444),
rendu appareil de Nlox, bord texturé ou couleur sombre.
