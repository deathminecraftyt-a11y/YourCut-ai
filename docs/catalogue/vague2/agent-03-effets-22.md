# Agent 3/15 vague 2 — Effets natifs YourCut : 22/22 posables et rendus

Base : `main 3564f4c`, rapport vague 1
`docs/catalogue/agents-20261223/agent-06-effectcraft-effets.md`
(22 annoncés, 13 posables, 9 refusés à la pose, flash/whip
intensity ignorée, pas de chroma key MCP).
**Aucun commit/push** (intégrateur unique). Zones soundcraft /
timeline / registre / manifeste / journal non touchées par cet agent.

## ⚠️ Coordination constatée (à lire par l'intégrateur)

En arrivant, un agent parallèle exécutait déjà le même « lot B
EffectCraft P0 » dans le working tree partagé (operations,
read_tools, server, agent_loop, jobs_render modifiés non commités,
commentaires « lot B »). Je n'ai rien écrasé : j'ai vérifié son
implémentation, comblé deux trous (ci-dessous), et produit les
preuves indépendantes 22/22 demandées. L'essentiel du code
(pose/catalogue/schéma/rendu) est de cet agent parallèle ; mes
ajouts propres sont marqués **[agent-03]**.

## Résultat

Les 9 effets autrefois annoncés mais refusés sont désormais
**posables et rendus** (pas retirés) : `brightness_contrast`,
`saturation`, `crop`, `scale_position`, `opacity`, `chroma_key`,
`audio_gain`, `audio_fade`, `loudness_normalize`.
Catalogue = `EFFECT_KINDS` = 22, chaque entrée `posable: true`,
`rendered: true`, params alignés sur `EFFECT_PARAM_SPECS`
(source unique pose). `yourcut.effect_add`/`effect_update`
exposent 22 kinds et 47 propriétés (vérifié par script).
Flash/whip respectent l'intensité (flash amplitude
0,44×intensity, 0,5 = 0,22 historique ; whip offset
0,10×largeur×intensity + flou 10×intensity + overscan
dimensionné). Bonus du lot : `blur.radius` enfin accepté,
`rotation.angle_deg`+`decay` posables, `subject_track` seed
`seed_x/y/w/h` posable (ensemble ou refus), alias legacy traduits
(`left`→`crop_left`, `amount`→`opacity_amount`/
`saturation_amount`, `scale/x/y`→`scale_factor/pos_x/pos_y`),
catalogue bundle annoté `posable`/`rendered` par entrée.

Ajouts **[agent-03]** :
1. Catalogue bundle : pour un id posable, params et note servis
   sont ceux du builtin, jamais ceux du bundle (un bundle
   annonçait `chroma_key` avec un param `faux` servi tel quel
   sous `posable: true` — corrigé et revérifié).
2. Rendu : effet audio sur clip sans piste audio, ou effet vidéo
   sur clip sans image rendue (piste audio, asset audio) =
   refus `render_not_supported` explicite au lieu d'une perte
   silencieuse (silence/fond noir). Prouvé : `audio_gain` sur
   clip muet → refus. `fade_in/out` mixtes restent permis.
3. Fichier de preuves `yourcut/mcp/tests/test_effets_22_preuves.py`
   (22 tests pose+rendi+mesure, ci-dessous), qui couvre aussi en
   pixel fade/zoom/color/rotation (avant : chaîne seulement).

## Tableau des 22 commandes (une par effet, toutes OK)

Commande type :
`python3 -m unittest yourcut.mcp.tests.test_effets_22_preuves.Effets22Test.<test>`
Chaque test pose via l'opération core `effect.add` (même
validation que le plan MCP), rend un vrai bundle 160×160/2 s par
le moteur local FFmpeg, puis mesure pixels/audio du mp4 rendu.

| # | Effet | Test | Assertion mesurée | Résultat |
|---|---|---|---|---|
| 1 | fade_in | test_01_fade_in | moyenne frame0 <25, frame15 >100 (gris) | OK |
| 2 | fade_out | test_02_fade_out | frame2 >100, dernière <45 | OK |
| 3 | blur | test_03_blur | radius=20 : bord diffusé, centre <200 | OK |
| 4 | zoom | test_04_zoom | intensity 1 : aire blanche >2600 px | OK |
| 5 | color | test_05_color | saturation : R−G >80 | OK |
| 6 | shake | test_06_shake | preset : diff frames >100 000 | OK |
| 7 | punch_zoom | test_07_punch_zoom | aire frame0 >1,5× aire fin | OK |
| 8 | rotation | test_08_rotation | angle 15° decay 0 : >250 px diffèrent du carré droit | OK |
| 9 | velocity_curve | test_09_velocity_curve | preset U : durée ~20 frames, centre plus lent que bord | OK |
| 10 | flash | test_10_flash | moyenne frame0 intensity 1 > intensity 0,1 +25 | OK |
| 11 | whip | test_11_whip | centroïde x intensity 1 < intensity 0,1 −8 px | OK |
| 12 | reframe_fill | test_12_reframe_fill | fond flou plein cadre, sujet net | OK |
| 13 | subject_track | test_13_subject_track | seed posé, centroïde fin ~107 px vs 116 source (recentrage borné, voir limites) | OK |
| 14 | brightness_contrast | test_14_brightness_contrast | brightness 0,3 : moyenne gris >180 | OK |
| 15 | saturation | test_15_saturation | amount 0 : rouge → niveaux de gris (écart RGB <14) | OK |
| 16 | crop | test_16_crop | crop_left 0,5 : moitié rouge éliminée, bleu plein cadre | OK |
| 17 | scale_position | test_17_scale_position | facteur 0,5 + pos_x 0,25 : aire <900, centroïde x >100 | OK |
| 18 | opacity | test_18_opacity | amount 0,25 sur blanc : moyenne 40–90 (fond noir) | OK |
| 19 | chroma_key | test_19_chroma_key | fond vert → noir, sujet rouge préservé | OK |
| 20 | audio_gain | test_20_audio_gain | gain −20 dB : volume moyen >15 dB sous gain 0 | OK |
| 21 | audio_fade | test_21_audio_fade | fade_in 1800 ms : début >10 dB sous la fin | OK |
| 22 | loudness_normalize | test_22_loudness_normalize | source −25 dB → intégré mesuré −17,5..−10,5 LUFS (cible −14) | OK |

Plus `test_00_catalogue_22_egal_kinds_posables` : 22 entrées,
ids == `EFFECT_KINDS`, toutes `posable`. OK.
Note honnête : test_13 a d'abord échoué (source lavfi invalide,
puis assertion trop forte) ; corrigé en patch damier mobile via
overlay et assertion sur la mesure réelle.

Suites voisines relancées par cet agent, toutes vertes :
`test_effectcraft_p0_catalogue` (21, lot B),
`test_montage_effect_kinds`, `test_render_effects_pro`,
`test_effets_types_p0` + `core.tests.test_read_tools` (32),
`test_tracking_word_text` + `core.tests.test_operations` (29),
`test_audio_only` + `test_jobs_render_export` +
`test_effets_22_preuves` (40). Refus honnêtes vérifiés par
script : crop gauche+droite ≥1, seed partiel, similarity=0,
gain_db=20, param hors kind — tous refusés à la pose avec
message clair. Catalogue bundle mensonger revérifié après
correctif [agent-03] : `fx_maison` posable=false,
`chroma_key` params builtin servis.

## Limites honnêtes (annoncé = utilisable, mais borné)

- `opacity` et `chroma_key` : compositing sur **fond noir**
  seulement (rendu local mono-piste, pas de multi-pistes) —
  écrit dans les notes du catalogue.
- `crop` : région recadrée étirée plein cadre (aspect non
  préservé si crop asymétrique) ; `scale_position` pos_x/pos_y
  clampés aux bords du canvas.
- `subject_track` : seed requis ensemble sinon rendu refusé
  (note catalogue) ; recentrage borné par deadzone 55 px non
  posable et marge d'overscan — à 160 px, ~9 px mesurés ;
  preuve forte 360×640 dans `test_tracking_word_text`.
  Pose sans seed encore acceptée (refus au rendu, pas à la pose).
- `loudness_normalize` : loudnorm **une passe** par clip
  (pas la double passe de l'export), appliqué avant
  gain/fades posés sur le même clip.
- `audio_fade` : durées cappées à la durée du clip au rendu ;
  `audio_gain` borné −60..+12 dB (ancien catalogue : +24,
  aligné sur `audio.set_gain`) ; `blur.radius` 0–50
  (ancien : 0–100) ; `scale_factor` 0,05–4 (ancien : 10).
- Défauts intensity : neutres à 0,5 pour
  brightness_contrast/saturation/audio_gain/scale_position
  (poser intensity 0,5 sans param fin = quasi neutre, documenté
  dans les notes catalogue) ; opacity amount = intensity.
- Les 308 effets EffectCraft Rust restent **hors catalogue MCP**
  (moteur séparé, `motion_apply` non branché) : ne pas les
  présenter comme utilisables par une IA. Hors zone de ce lot.

## Non vérifié

- MCP déployé (relais/cloud) et retest Claude live : à
  l'intégrateur après push/déploiement (guide/outils inchangés
  en nombre, seuls les enums/props d'effets s'élargissent).
- CLI `effect_add` : zone lot D, non vérifiée ici.
- Rendu sur appareil réel, grandes résolutions (chroma/blur
  radius 50, scale_factor 4 : coût mémoire non mesuré).
- CI GitHub du jour.
