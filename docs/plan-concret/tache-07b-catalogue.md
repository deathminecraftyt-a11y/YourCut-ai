# Tâche 7b/13 — Catalogue MATRICE-1320 : lot P0 « export »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.
Suite directe de `tache-07-catalogue.md` (lot organisation médias).

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` d'export, implémentées en vrai (ffmpeg/ffprobe en
processus séparé, arguments en liste sans shell, timeouts, refus d'écrasement
par défaut, écriture temporaire + renommage atomique, sortie sondée ffprobe) :
- 589 Export ASS : écriture .ass validée (cues, temps), override tags
  neutralisés, retours ligne `\N`, atomique.
- 591 Sous-titres incrustés : filtre libass (ASS copié sous nom simple en
  dossier temporaire, aucun échappement de chemin), irréversible, opt-in.
- 804 Export 720p : 1280×720 exact (échelle + letterbox), H.264/AAC, faststart.
- 832 Exportation MOV : ProRes 422 HQ (`prores_ks` profil 3, yuv422p10le)
  + PCM 24 bits.
- 835 Exportation GIF : palette optimisée (palettegen/paletteuse), plafonds
  durs 960 px / 30 fps / 30 s, boucle infinie.
- 884 Export avec filigrane : image opt-in de l'utilisateur (position,
  opacité, largeur bornées), jamais imposé (règle licence YourCut respectée).

Code : `yourcut/catalogue/tache07b_export/export_tools.py`
Tests : `yourcut/catalogue/tache07b_export/test_export_tools.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07b_export.test_export_tools -v`
Résultat : **6 tests, OK** (44,6 s), sur fichiers réels générés par ffmpeg 9.1
(vidéo testsrc2 640×360 + sinus 440 Hz, PNG rouge). Aucun mock. Vérifié :
contenu/temps ASS + neutralisation d'override + refus d'écrasement ; différence
de pixels mesurée en bande basse après incrustation ; ffprobe 1280×720 h264/aac ;
ffprobe prores/pcm_s24le ; en-tête GIF89a + codec gif 320 px + refus des
plafonds dépassés ; pixel rouge mesuré à l'emplacement du filigrane + refus
opacité/position invalides.

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 311 | **305** (−6 : ids 589, 591, 804, 832, 835, 884) |
| codee_non_prouvee | 865 | **871** (+6) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — aucun de ces
exports n'est branché au MCP (zone autre tâche) ni prouvé bout en bout par un
agent. Statut correct = `codee_non_prouvee`. En-tête totaux de la matrice
resynchronisé sur le recompte.

## Non vérifié / prochaine étape
- Branchement MCP (outils export/captions avec approbation, asset_id opaques)
  + test IA e2e : condition pour passer ces 6 ids en `disponible_prouvee_ia`.
- Source sans audio, source portrait 720p (letterbox), GIF sur vidéo longue
  (plafond 30 s codé, non exercé), ProRes 4444 alpha : non prouvés.
- UI d'export : hors zone, non faite.
