# Tâche 8/13 — Montage complet IA prouvé via CLI/MCP local

Date : 2026-12-21 (run final terminé 20:25 CET, 417,9 s sous charge
parallèle). Zone exclusive respectée : `scripts/qa-montage-ia.py`,
`.cache/tache08-montage-ia/`, ce checkpoint. Aucun commit/push,
rien publié, aucun réseau, aucune zone d'une autre tâche modifiée.

Reproduire : `python3 scripts/qa-montage-ia.py` (sortie
`.cache/tache08-montage-ia/`, code retour 0 si QA finale OK).
Preuves machine : `.cache/tache08-montage-ia/preuves.json`
(23 étapes, SHA-256
`d30e99433ea423dec635d2c64d2abbca07cc104a8050f3672be1d086dc90e033`)
et `journal-mcp.json` (requêtes/réponses MCP brutes).

## Verdict en une phrase

Montage complet livré et QA-prouvé en local ; la chaîne MCP branchée
est prouvée de bout en bout (plan → approbation CLI hash exact →
apply → rendu → QA → exports) ; import, transitions, titres et
ducking **MCP** sont refusés/non enregistrés — prouvés par l'appel
réel, causes racines ci-dessous, contournés hors zones des autres
tâches dans le script QA, sans les présenter comme du MCP.

## Les deux vidéos (étiquetées, pas confondues)

| Fichier | Origine | Mesures |
|---|---|---|
| `.cache/tache08-montage-ia/montage-complet-ia.mp4` | Final complet assemblé par le script QA (mêmes décisions de timeline + maillons refusés) | 9,0 s, 1080×1920 (upscale lanczos de sources 540×960), 30 i/s, h264/aac 48 kHz stéréo, **-13,5 LUFS**, TP -5,14 dBTP, décodage complet OK, QA module `yourcut.qa` preset shorts **pass** (exit 0), 3 513 250 octets, SHA-256 `dbd91f680f795d94235a292f2d3e66104518b2f06a246a089e129ad5bb76d25e` |
| `.cache/tache08-montage-ia/rendu-mcp.mp4` | Artefact réel de `yourcut.render_create` (job `job_21862a2b7b91482eaaee8d80`, preset `yourcut-shorts` 540×960) | 10,0 s, 540×960, 30 i/s, h264/aac, **-14,0 LUFS**, TP -6,67 dBTP, QA moteur **pass**, captions incrustées, aperçu avant/après 2 paires, warnings `[]`, 959 022 octets, SHA-256 `7da2e83cd4b83ca40462ec37a4fdabae485a17528d43ff55e140ba40130f1f35` |

Aperçus : `avant-apres.png` (étalonnage plan B, même instant source
2,0 s, SHA-256
`503c758ca92b56ef881636a50a96298d97cf19b4789113c610d6ba43bbdf1ebf`)
et `planche-contact.png` (9 vignettes, contrôle visuel fait :
titre lisible, captions sans chevauchement après correction).
L'avant/après du moteur MCP (2 paires, ids+hash) est dans
`preuves.json` étape `render-mcp`.

## Chaîne prouvée, maillon par maillon

Sources synthétiques locales (aucun droit tiers) : carton titre bleu
royal 2 s, plan A/B gradients animés 4 s avec timecode source,
musique synthétisée 10 s, « voix » simulée (salves formantiques
2,0–8,5 s, silences avant/après pour mesurer le ducking).

1. **MCP local réel** : serveur stdio en sous-processus
   (`python3 -m yourcut.mcp.server --scope quantum:yourcut:write`),
   `tools/list` = 53 outils au moment du run (compteur en mouvement
   pendant le chantier parallèle : 38 → 46 → 53 entre les runs).
2. **Coupes/ajout/gains/étalonnage/captions** : 2 lots
   `plan_preview` → approbation hors MCP par la CLI réelle
   (`yourcut.mcp.approve approve <id> --hash <hash exact>`) →
   `timeline_apply_operations`. Lot 1 : `clip.split` plan A à 4,0 s,
   `clip.add` plan B 6–10 s, gains musique -12 dB / voix +2 dB,
   effet `color` 0,45 sur plan B (étalonnage), `fade_in` titre,
   `fade_out` fin, 3 captions FR. Lot 2 : caption titre, gain
   musique -14 dB. Révision bundle 1 → 2 → 3, 6 clips, 3 effets,
   4 cues relus dans `yourcut.json`.
3. **Lectures MCP** : `timeline_get`, `captions_get`, `asset_list`,
   `transition_catalog`, `effect_catalog` OK.
4. **Rendu MCP** : `render_create` approuvé (approbation renforcée),
   job suivi par `job_status` jusqu'à `succeeded`, QA moteur pass
   (-14,0 LUFS), `qa_report` relu `source=stored`.
5. **Exports** : `export_interchange` SRT (4 cues) et OTIO approuvés,
   rapports de pertes présents (effets en metadata, captions en
   markers OTIO).
6. **CLI réelle** : `yourcut.cli tools list` et
   `call yourcut.project_list` exit 0 en processus séparés.
7. **Final complet** : xfade 0,5 s titre→A→B (9,0 s), offsets source
   exacts, étalonnage `eq=saturation=1.45:contrast=1.12` plan B,
   captions exportées du MCP recalées sur la timeline finale
   (`captions-final.srt`) et incrustées, ducking ci-dessous,
   loudness final -13,5 LUFS, QA `python3 -m yourcut.qa` **pass**.

## Ducking musique mesuré

`yourcut.audio_ducking_create` absent de `tools/list` (canonique non
enregistré) et le rendu MCP fait un simple `amix` des pistes A.
Contournement : moteur existant
`yourcut.engines.ffmpeg.ducking.DuckingMixer` (sidechaincompress,
threshold 0,10, ratio 6, attack 10 ms, release 300 ms) —
**réduction musique sous voix 11,2 dB** (fenêtre 4,0–5,0 s),
**fenêtre calme +0,0 dB** (0,3–1,7 s : preuve que c'est le sidechain,
pas une baisse de volume), mix final -14,0 LUFS avant mux.

## Blocages prouvés et causes racines (correctifs = autres zones)

| Maillon | Preuve | Cause racine | Contournement tâche 8 |
|---|---|---|---|
| Import | `asset_import` → `write_not_available` | `_NOT_WIRED` dans `yourcut/mcp/server.py`, import confiné non branché | Bundle amorcé par copie locale des médias + SHA-256 déclarés dans `.cache` |
| Transitions | `transition_set` crossfade → `write_not_available` | Aucun kind d'opération transition au catalogue `core.operations` ; rendu = coupe franche + warning | xfade 0,5 s dans le final du script |
| Titres | `text_update`/`template_render_create` absents de `tools/list` | Canoniques registre non enregistrés ; templates JSON sans moteur branché | Carton titre généré en asset par le script |
| Ducking MCP | `audio_ducking_create` absent de `tools/list` | Canonique non enregistré ; rendu MCP = `amix` | `DuckingMixer` existant hors MCP, mesuré |
| Offset source après split | `clip_a2.source_in_ticks = 0` relu dans le bundle | `clip.split` ne porte pas `source_in` ; `_merge_state_into_doc` initialise 0 pour un nouveau clip → le rendu MCP rejoue le début du plan A (visible au timecode) | Final avec offset source exact ; correctif minimal proposé : porter `source_in_ms` dans l'état/opérations et l'écrire au merge (zone noyau, pas tâche 8) |

Dérive notée au passage (autre zone) : le registre CLI déclarait
`render_create` « declare_non_branche » alors qu'il rend réellement.

## Non vérifié (dit, pas caché)

- Visionnage/écoute humains ; voix simulée, pas une vraie voix.
- Appareil réel de Nlox ; rendu Craft (FilmCraft) de la timeline.
- Ouverture OTIO dans Resolve/Premiere ; qualité visuelle comparée
  (pas de VMAF). Sources natives 540×960, final upscalé 1080×1920.
- Un run intermédiaire a échoué sur un `SyntaxError` transitoire de
  `yourcut/engines/_proc.py` pendant l'édition d'une autre tâche ;
  le script réessaie l'import du DuckingMixer (borné, 6×10 s).
