# Preuve montage complet IA — 2026-12-22

Chaîne complète réelle, locale, rien publié, pas de Short officiel
(MCP Quantum en dernier) : `preuve.py` génère des médias synthétiques,
puis pilote **CLI + MCP local stdio** (73 outils listés au moment du
run) avec approbations par le canal humain CLI (simulé par le script,
étiqueté). Détail chiffré : `rapport.json`. Vidéo :
`montage-complet-ia.mp4`, planche `planche-frames.png`, aperçus
avant/après `apercu-*.png`, reframe flou `reframe-flou-9x16.mp4` +
`reframe-avant-apres.png`.

## Prouvé (chiffres du run)

- Musique d'abord (méthode Nlox) : `music analyze` CLI + MCP,
  119,9 BPM détectés (120 visés), accents listés ; coupes posées aux
  accents 0/2/4/6 s. `drop=null` sur cette musique synthétique.
- Projet créé approuvé, 4 assets déposés CLI + importés MCP approuvés
  (2 vidéos 16:9, voix, musique), révision 1 → 14 au fil des plans.
- Coupes : 4 clips vidéo + voix/musique, `clip_split` à 1 s,
  `clip_trim` source_in 1100 ms ; plan sans changement refusé.
- Effets Short posés par plan IA : `reframe_fill` (16:9 → 9:16 plein
  cadre), `zoom` keyframé scale 1,00 → 1,15, `punch_zoom`, `shake`
  au drop (4 s) + `flash`, `velocity_curve`.
- Transitions xfade 300 ms : crossfade `fade`, wipe `wipeleft`,
  zoom `zoomin` — 3/3 rendues, 0 refusée, 0 warning.
- Titre lower-third incrusté (1, rendu), 4 captions manuelles
  incrustées + sidecar SRT (199 o).
- Ducking sidechain mesuré : musique −20,44 LUFS, voix −16,08,
  mix non ducké −15,12 → ducké −16,14, réduction musique sous voix
  4,05 dB, final −14,0 LUFS / −2,53 dBTP. Mix réimporté et posé en
  piste A1 à la place de voix+musique.
- Rendu approuvé 1080×1920, 30 fps, 8,0 s, h264+aac, 2 235 942 o,
  SHA256 `d9547853…fd85e`, QA `pass`, −14,0 LUFS, −2,53 dBTP,
  2 236 kbps (plafond 12 Mbps), avant/après 2 paires.
- Exports OTIO (10 867 o, pertes rapportées : effets en metadata,
  captions en markers) et SRT ; `qa_report` stored ;
  `qa_file_check` pass (1080×1920, 8,0 s, −14,0 LUFS).
- Reframe fond flou CLI séparé : 640×360 → 540×960 prouvé + aperçu.

## Bugs bloquants corrigés dans la zone

1. **Effets Short impossibles à poser par IA** : le rendu savait
   shake/punch_zoom/whip/flash/rotation/velocity_curve/reframe_fill,
   mais core/pont/schéma MCP ne connaissaient que
   fade/blur/zoom/color. Source unique
   `core.operations.EFFECT_KINDS` (12 kinds) branchée partout +
   catalogue lecture. `text_center` reste non créable (texte non
   modélisé = no-op silencieux sinon). Test :
   `yourcut/mcp/tests/test_montage_effect_kinds.py` (5 tests).
2. **`preview_frame` aveugle après rendu** : images dans
   `previews/before-after/`, lecture non récursive et kinds
   before/after filtrés → `preview_unavailable`. Corrigé
   (récursif confiné, kinds normalisés, `at_ticks` non inventé
   depuis `art_<hex>`) ; revérifié par CLI sur le bundle de preuve :
   6 frames.
3. **Ducking `duration_ms` trompeur** (= temps de calcul, 26 413 ms
   pour 8 s de mix) renommé `elapsed_ms` dans les measurements.
4. Descriptions périmées corrigées (keyframes/titres « pas encore
   rendus » alors qu'ils le sont).

## Manquants / limites honnêtes

- `captions_generate` : `engine_unavailable` (faster-whisper non
  provisionné) — captions manuelles seulement.
- Paramètres fins d'effets non modélisés par `effect.add`
  (amplitude, speed_from/to) : défauts moteur, intensity pilote.
- Reframe fond flou : pas d'outil MCP/CLI `yourcut` (module
  `yourcut.reframe` seulement) ; pas de sidechain natif au rendu
  timeline (ducking = artefact à réimporter/poser).
- `effect_catalog` liste encore des ids non posables
  (brightness_contrast, chroma_key…) à côté des kinds réels.
- Non vérifié : vrai rush/voix, appareil réel, GUI, visionnage
  complet ; approbation humaine simulée par script.
