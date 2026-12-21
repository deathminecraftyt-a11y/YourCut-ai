# Tâche 7/13 — Catalogue MATRICE-1320 : lot P0 « organisation médias »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` d'organisation/recherche médias, implémentées en vrai
(stdlib + ffprobe/ffmpeg processus, index JSON persistant atomique) :
- 84 Détection de l'orientation : rotation display-matrix ffprobe + EXIF JPEG
  (parse stdlib), dimensions d'affichage corrigées 90/270, portrait/paysage/carré.
- 87 Recherche par nom : accent-insensible, tokens AND, sur index persistant.
- 91 Recherche par couleur dominante : extraction réelle (1 frame ffmpeg
  32×32, mode quantifié), recherche par distance RGB.
- 111 Fichiers utilisés/inutilisés : rapport d'usage + octets inutilisés.
- 112 Nettoyage médias temporaires : plan dry-run (motifs temp + âge) +
  exécution re-vérifiant confinement sous la racine et motif avant suppression.
- Renforcées sans changement de statut : 89 recherche par date, 90 par résolution.

Code : `yourcut/catalogue/tache07_media_index/media_index.py`
Tests : `yourcut/catalogue/tache07_media_index/test_media_index.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07_media_index.test_media_index -v`
Résultat : **8 tests, OK** (13,3 s), sur fichiers réels générés par ffmpeg 9.1
(vidéos rouge/bleue, vidéo tournée par display matrix `-display_rotation:v 90`,
cache temp réel, JPEG EXIF construit). Aucun mock.
Échec initial réel corrigé à la racine : le tag `rotate` est ignoré par
ffmpeg 9 à l'encodage → display matrix utilisée dans le test.

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 316 | **311** (−5 : ids 84, 87, 91, 111, 112) |
| codee_non_prouvee | 860 | **865** (+5) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — les outils IA
(`yourcut.asset_search`, etc.) ne sont pas branchés au MCP (zone autre tâche)
ni prouvés bout en bout par un agent. Statut correct = `codee_non_prouvee`.

## Non vérifié / prochaine étape
- Branchement MCP lecture (87/91/111) et plan approuvé (112) + test IA e2e :
  condition pour passer ces 5 ids en `disponible_prouvee_ia`.
- Couleur dominante sur vidéo longue (frame 0 seulement) et formats sans
  ffmpeg : non prouvés.
- UI dossiers/recherche : hors zone, non faite.
