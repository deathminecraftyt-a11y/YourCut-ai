# Tâche 7d/13 — Catalogue MATRICE-1320 : lot P0 « effets vidéo »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.
Suite directe de `tache-07-catalogue.md` (médias), `tache-07b-catalogue.md`
(export) et `tache-07c-catalogue.md` (audio).

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` d'effets vidéo, implémentées en vrai
(ffmpeg/ffprobe en processus séparé, arguments en liste sans shell, timeouts,
refus d'écrasement par défaut, écriture temporaire + renommage atomique,
sortie sondée ffprobe, audio de la 1re source conservé s'il existe) :
- 215 Correction de perspective : filtre `perspective` sense=destination,
  4 coins normalisés bornés [-0.5, 1.5] (détection auto non revendiquée).
- 221 Écran partagé : 2 à 4 sources, horizontal/vertical/grille 2×2
  (`hstack`/`vstack`/`xstack`), cellule paire (hauteur impaire tronquée par
  le sous-échantillonnage yuv420, mesuré).
- 230 Format carré : recadrage centré ou letterbox vers taille paire bornée.
- 249 Aberration chromatique : `rgbashift` rouge/bleu opposés, 1–32 px.
- 252 Bloom : copie `gblur` fusionnée en `blend` screen, force/sigma bornés.
- 266 VHS : `chromashift` + désaturation + bruit temporel + lignes de
  balayage `drawgrid`, intensité bornée.

Code : `yourcut/catalogue/tache07d_video_effects/video_effects.py`
Tests : `yourcut/catalogue/tache07d_video_effects/test_video_effects.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07d_video_effects.test_video_effects -v`
Résultat : **6 tests, OK** (67,5 s), sur vidéos réelles générées par ffmpeg 9.1
(160×90, aplats/drawbox), mesures RGB sur image extraite en rawvideo.
Aucun mock. Vérifié : largeur blanche haut < bas après perspective ;
160×90 rouge gauche/bleu droite et grille 160×88 vert/jaune ; 96×96 crop et
pad (bande noire + centre) ; franges rouge gauche/bleue droite ; pixel voisin
du point lumineux +25 après bloom ; variance de bruit > 30 sur aplat gris
après VHS ; refus coins/cellule/taille/shift/force/intensité/écrasement/source
absente.
Échecs initiaux réels corrigés à la racine : source perspective tout-blanc
masquée par le clamp des bords (test refait sur rectangle), signe `rgbashift`
inversé, cellule grille de hauteur impaire tronquée en yuv420 (cellule paire
exigée).

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 299 | **293** (−6 : ids 215, 221, 230, 249, 252, 266) |
| codee_non_prouvee | 877 | **883** (+6) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — aucun de ces
effets n'est branché au MCP (zone autre tâche) ni prouvé bout en bout par un
agent. Statut correct = `codee_non_prouvee`. En-tête totaux de la matrice
resynchronisé sur le recompte.

## Non vérifié / prochaine étape
- Branchement MCP (outils effets avec approbation, asset_id opaques) + test
  IA e2e : condition pour passer ces 6 ids en `disponible_prouvee_ia`.
- Perspective avec détection automatique des coins, écran partagé > 4 sources
  ou durées différentes, carré avec suivi de sujet, bloom HDR, VHS avec
  tracking/rolling bar : non prouvés.
- UI effets : hors zone, non faite.
