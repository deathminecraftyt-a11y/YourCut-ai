# Perf réelle Montage — benchmark export local (2026-12-21)

Zone P0-3 de `docs/parite/montage.md`. Aucun commit, aucun code touché.
Binaire : `.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/filmcraft-cli`
(prébuild 0.21.1 déjà présent ; build release local impossible ce jour :
verrou package-cache cargo tenu par les agents parallèles + rev
craft-libs `52b9746` absente du cache, fetch signalé par le contrôle
sécurité — non contourné).

## Conditions (à lire avant les chiffres)

VM partagée : 4 vCPU visibles, cap cgroup **1,5 CPU / 6 Go pour tous les
agents**, load average mesuré entre **1,3 et 75** pendant la session
(15+ agents en parallèle). Calibration contention : le même transcode
ffmpeg 1080p5s prend 76,6 s wall pour 13,7 s CPU user → facteur ~5,6×.
Tous les fps ci-dessous sont donc des **planchers**, pas la perf machine
de Nlox. Encodeur rapporté par l'outil : `software` (pas de GPU ici).

## Résultats mesurés (render_fps rapporté par filmcraft-cli)

| Cas | Frames | Temps | render_fps | Load |
|---|---|---|---|---|
| Démo 1080p23,976 (6 cuts, overlay, Lumetri, transitions, musique), export H.264 0–2 s, sans audio | 48 | 104,2 s | 0,46 | ~21 |
| Démo idem, avec audio | 48 | 139,0 s | 0,35 | 4,1→1,7 |
| Démo idem, `--compact` (sortie identique : 2 997 149 octets, déterministe) | 48 | 165,9 s | 0,29 | 1,6→35 |
| Média réel 1080p30 long-GOP (testsrc2, GOP 250) importé, séquence, export H.264 0–5 s | 150 | 156,8 s | 0,96 | 33→8 |
| Média réel 4K30, export 0–2 s | 60 | >180 s, non terminé (timeout outil, load 75) | <0,33 | 75 |
| Démo complet ~27 s H.264 | ~648 | >7 min, arrêté (4,9 Mo écrits) | — | 31→28 |
| Démo 0–5 s ProRes | 120 | >240 s, timeout (45 Mo écrits, moov absent) | — | 1→23 |
| Rendu 1 frame Program 1920×1080 à 13 s | 1 | 6,43 s interne | — | 23 |

Sorties vérifiées ffprobe : démo 1920×1080 24000/1001, 48 frames, AAC,
2,005 s ; réel 1920×1080 30/1, 150 frames, AAC, 5,015 s.

## Décodage (`bench-decode`, séquentiel Mp4Source)

| Source | Frames | Temps | fps | Conversion ½-rés linéaire |
|---|---|---|---|---|
| 1080p30 long-GOP | 300 | 15,50 s / 18,81 s | 19,4 / 16,0 | 9,80 s / 8,80 s (≈30 ms/frame) |
| 4K30 long-GOP | 150 | 34,99 s | 4,3 | 15,21 s (≈101 ms/frame) |

La conversion demi-résolution linéaire coûte ~55–60 % du temps de
décodage mesuré : c'est le premier poste à profiler hors contention.

## Incidents observés (reproductibilité partielle)

- 3 exports démo 0–5 s (H.264 ×2, scale 0,5) ont échoué rc=1, sortie
  0 octet, **aucun message** stdout/stderr, après 49,4 / 49,9 / 16,7 s.
  Non reproduit ensuite (3 exports 0–2 s OK, dont `--compact` et audio).
  Hypothèse : pression mémoire cgroup partagée. À retester hors charge ;
  au minimum, un échec d'export doit toujours émettre une erreur.
- Génération source 4K par ffmpeg tuée une fois (rc=228, moov absent),
  réussie en 5 s ensuite : même pression machine, pas YourCut.

## Lecture

Même corrigés du facteur de contention (~×5), les ordres de grandeur
restent sous le temps réel en logiciel pur sur cette VM : démo générative
~1,5–2,3 fps, média réel 1080p ~5 fps, décodage 4K ~20 fps estimé.
Ce n'est pas une preuve sur l'appareil de Nlox (GPU, encodeur matériel,
CPU dédié absents ici) : le banc à refaire là-bas, mêmes commandes :

```bash
filmcraft-cli --demo export out.mp4 --start 0 --end 5
filmcraft-cli bench-decode <rush-4k.mp4> --frames 300
filmcraft-cli --demo render --seconds 13 --out frame.png
```

Priorités qui en sortent : (1) profiler la conversion ½-rés linéaire,
(2) encodeur matériel H.264/HEVC quand présent (ici `software`),
(3) erreur explicite sur échec d'export, (4) refaire ce banc sur
appareil réel avant toute conclusion P0-3.

Non vérifié : lecture GUI/frames perdues, appareil Nlox, GPU/wgpu,
HEVC/AV1, export long complet, perf du code actuel du dépôt (binaire
0.21.1 prébuild, pas un build du HEAD).
