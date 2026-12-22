# P0-1 — Datation des accents `music_analyze` (2026-12-22)

Problème (edit Gojo, `PROBLEMES-YOURCUT-A-CORRIGER.md` §1) : accents
cowbell datés 20-43 ms trop tôt avant le drop, kicks 77-103 ms trop
tard après. Cause racine dans `yourcut/engines/music/analyze.py` :
le score d'accent mélangeait flux spectral (pic avant l'onset,
fenêtre STFT 2048 datée au début) et **niveau** de grave (pic après
l'onset) ; le pic du score héritait du biais du terme dominant.

Correction : sélection/force inchangées (calibration des
recommandations P0-2), temps raffiné par bande — début de montée de
la dérivée d'enveloppe (grave 20-160 Hz kicks, médium 160-4000 Hz
accents, filtrage FFT zéro phase), pic de dérivée pondéré par la
position attendue (biais grossier kick +60 ms / médium −25 ms),
latence de bande soustraite (15 / 2 ms), puis recalage sur la grille
double-croches (beat/4) si `bpm_conf >= 0,5`, au moins 4 accents
forts et `fit >= 0,6` (part des accents forts à ≤ 35 ms de la
grille). Grille décalée (médiane des écarts > 12 ms) : phase/période
réajustées par régression robuste sur les onsets bruts. Sortie par
accent : `[t, force, type, t_brut, t_grille, ecart_ms, conf]`,
`t_grille = null` et conf ≤ 0,25 si non recalé — rien n'est masqué.

## Preuve d'acceptation — fichier Gojo (1re vidéo, son seul)

CLI réelle `music analyze` sur le fichier du bundle Gojo
(96,1 BPM, phase 0,078 s, grille vérifiée RAPPORT-V2) :

- `bpm 96.1`, `phase_s 0.078`, beat 20 = **12,562 s**,
  `drop {t: 12.562, beat: 20}` (avant : 12,655 s, +93 ms).
- Accents finaux : **80/80 à ≤ 5,1 ms** de leur double-croche
  (critère ≤ 0,5 frame = 16,7 ms) ; `grid {fit: 0.95, snapped: 80,
  merged: 0, fitted: false}`.
- Accents bruts corrigés (avant recalage) : médiane d'écart
  **+2,3 ms**, 58/80 à ≤ 16,7 ms, 66/80 à ≤ 25 ms, max 58 ms
  (avant correction : 14/80 à ≤ 16,7 ms, médiane −24 ms).
- Kicks post-drop : 17/19 sur un beat, temps final à −2..−5 ms du
  beat (critère ±20 ms) ; les 2 autres sont des kicks syncopés en
  double-croche (13,655 s et 21,145 s), recalés sur leur 16e.
  Bruts des kicks sur beat : −3..+10 ms sauf 2 composites signalés
  par conf basse (16,308 s : brut −50 ms, conf 0,38 ; 21,301 s :
  brut +39 ms, conf 0,42) — avant : +28..+103 ms.

Tests : `yourcut/engines/music/tests/` — 20 tests, dont piste
synthétique dense type Gojo (drop beat 20, accents ≤ 0,5 frame,
kicks ±20 ms) et silence non recalé. Seul échec au moment de la
preuve : import MCP bloqué par un WIP d'un autre agent
(`yourcut/mcp/jobs_render.py`, IndentationError), hors zone P0-1.
Rien publié, MCP Quantum non déployé.
