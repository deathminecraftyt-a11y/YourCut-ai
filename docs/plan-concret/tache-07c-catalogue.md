# Tâche 7c/13 — Catalogue MATRICE-1320 : lot P0 « traitement audio »

Date : 2026-12-21. Aucun commit/push. Zones des tâches 1-6/8-10 non touchées
(ni MCP, ni UI, ni core) : nouveau paquet isolé + matrice + ce checkpoint.
Suite directe de `tache-07-catalogue.md` (médias) et `tache-07b-catalogue.md` (export).

## Lot choisi (cohérent, prouvable sur fichiers réels)
Fonctionnalités `a_creer` de traitement audio, implémentées en vrai
(ffmpeg/ffprobe en processus séparé, arguments en liste sans shell, timeouts,
refus d'écrasement par défaut, écriture temporaire + renommage atomique,
sortie sondée ffprobe) :
- 489 Fusion de pistes : `amix` sans normalisation auto, durée = plus longue
  piste, gains par piste bornés [0, 4].
- 493 Spectrogramme : `showspectrumpic`, PNG dimensionné borné, sondé.
- 497 Balance stéréo : gains complémentaires (centre 1.0/1.0, extrême =
  canal opposé à 0), distincte du panoramique par canal.
- 513 Echo : `aecho`, délai 10–5000 ms et décroissance 0.05–0.9 bornés.
- 525 Suppression des résonances : encoches `bandreject` enchaînées aux
  fréquences fournies (détection automatique des pics non revendiquée).
- 547 Export de stems : un WAV par groupe nommé (pistes fusionnées),
  noms assainis anti-traversée de chemin, validation avant toute écriture.

Code : `yourcut/catalogue/tache07c_audio/audio_tools.py`
Tests : `yourcut/catalogue/tache07c_audio/test_audio_tools.py`

## Preuves (evidence-based-completion)
Commande : `python3 -m unittest yourcut.catalogue.tache07c_audio.test_audio_tools -v`
Résultat : **6 tests, OK** (26,9 s), sur fichiers WAV réels générés
(sinusoïdes 440/880/1000/1320 Hz, impulsion), mesures Goertzel/RMS en stdlib.
Aucun mock. Vérifié : amplitudes 440/880 après fusion avec gains et durée ;
en-tête PNG + 640×320 sondés ffprobe ; RMS centre égaux et canal gauche
silencieux à balance +1 ; répétition d'écho mesurée à 250 ms avec silence
avant ; 1000 Hz écrasé (< 0,04) et 440 Hz préservé après encoche ;
aucune fuite fréquentielle entre stems voix/musique et somme des stems =
mix complet mesurée ; refus nom de groupe `../evil`, écrasement, bornes.

## Compteur strict (avant → après, recalculé depuis les 1320 lignes)
| statut | avant | après |
|---|---|---|
| a_creer | 305 | **299** (−6 : ids 489, 493, 497, 513, 525, 547) |
| codee_non_prouvee | 871 | **877** (+6) |
| disponible_prouvee_ia | 10 | 10 (inchangé, volontairement) |
| moteur_separe | 82 | 82 |
| materiel_cloud_licence | 52 | 52 |
| total | 1320 | 1320 |

Honnêteté : **aucune promotion en `disponible_prouvee_ia`** — aucun de ces
outils audio n'est branché au MCP (zone autre tâche) ni prouvé bout en bout
par un agent. Statut correct = `codee_non_prouvee`. En-tête totaux de la
matrice resynchronisé sur le recompte.

## Non vérifié / prochaine étape
- Branchement MCP (outils audio avec approbation, asset_id opaques) +
  test IA e2e : condition pour passer ces 6 ids en `disponible_prouvee_ia`.
- Détection automatique des résonances (pics spectraux), balance sur source
  mono, écho multi-taps, stems depuis bus timeline réels : non prouvés.
- UI audio : hors zone, non faite.
