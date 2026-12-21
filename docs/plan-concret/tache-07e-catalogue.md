# Tâche 7e/13 — Catalogue MATRICE-1320 : lot P0 « contrôle qualité »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.
Suite directe de `tache-07d-catalogue.md` (effets vidéo).

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` de contrôle qualité broadcast/pré-export,
implémentées en vrai (ffmpeg/ffprobe en processus séparé, arguments en liste
sans shell, timeouts, échantillonnage/durées d'analyse bornés, lecture seule) :
- 1152 Vérification des niveaux vidéo : `signalstats` échantillonné, min/max
  Y/U/V mesurés vs seuils broadcast (Y 16-235, U/V 16-240) ou pleine plage.
- 1158 Détection des coupures audio : décodage PCM mono, RMS par fenêtre
  50 ms, silences intérieurs ≥ 100 ms (début/fin exclus) — les dropouts
  courts que silencedetect 0,8 s rate.
- 1160 Plages de couleurs légales : % pixels hors plage broadcast (BRNG,
  pire échantillon) + `color_range`/`color_space` déclarés (ffprobe).
- 1255 Comparaison avec un fichier de référence : diff ffprobe (durée,
  résolution, fps, codecs), volumedetect, SSIM ffmpeg réel normalisé.
- 1256 Contrôle qualité avant export : gate bloquant sur le fichier rendu
  candidat (résolution, fps, durée, pistes exigées, niveaux légaux,
  dropouts, segments noirs, volume moyen), contrôles nommés passe/échoue.
  Portée honnête : fichier rendu, pas l'état interne d'une timeline.

Code : `yourcut/catalogue/tache07e_qc/qc_tools.py`
Tests : `yourcut/catalogue/tache07e_qc/test_qc_tools.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07e_qc.test_qc_tools -v`
Résultat : **5 tests, OK** (85,3 s, contention CPU des agents parallèles ;
~6 s CPU propre), sur fichiers réels générés par ffmpeg 9.1 (gris plage
limitée + sinus, blanc pleine plage Y=255, noir, WAV sinus sain et trou
intérieur 0,8-1,0 s). Aucun mock. Vérifié : légal accepté / YMAX=255 rejeté
en broadcast et accepté en pleine plage ; BRNG 0 vs > 0,9 déclaré `pc` ;
0 coupure sur sain, 1 coupure ~0,2 s à 0,8 s sur trou synthétique ; SSIM
≥ 0,999 vs soi-même et < 0,9 noir vs gris ; gate vert sur fichier sain,
échecs nommés `video_levels_legal` / `black_segments` / `resolution` /
`subtitles_present` ; refus norme/clé preset/fichier absent/flux absent.
Note méthode : recompte matrice par cellule statut (un recompte par
sous-chaîne est faussé par les mentions de statuts en colonne preuve).

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 293 | **288** (−5 : ids 1152, 1158, 1160, 1255, 1256) |
| codee_non_prouvee | 883 | **888** (+5) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — aucun de ces
contrôles n'est branché au MCP (zone autre tâche) ni prouvé bout en bout par
un agent. Statut correct = `codee_non_prouvee`. En-tête totaux de la matrice
resynchronisé sur le recompte par cellule statut.

## Non vérifié / prochaine étape
- Branchement MCP lecture (1152/1158/1160/1255) et gate dans le chemin
  d'export (1256) + test IA e2e : condition pour `disponible_prouvee_ia`.
- Gate sur timeline interne (avant rendu), niveaux 10 bits/HDR, loudness
  LUFS EBU R128 (ici volume moyen dB seulement), SSIM sur durées/fps très
  différents, dropouts sur audio multicanal : non prouvés.
- UI QC : hors zone, non faite.
