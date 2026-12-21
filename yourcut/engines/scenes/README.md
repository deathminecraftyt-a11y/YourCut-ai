# Rajout PySceneDetect — détection de plans YourCut

Moteur séparé (étape 10, `scenes_detect`) : PySceneDetect (BSD-3-Clause)
tourne dans un sidecar Python (`worker.py`, processus enfant, JSON
stdin/stdout), jamais importé par le noyau YourCut. Aucun modèle à
télécharger : ContentDetector est algorithmique.

Interface typée seulement : `SceneJob(asset_id, detector,
content_threshold, ffmpeg_threshold, min_scene_len_s)`. L'IA fournit un
`asset_id`, jamais un chemin ni un filtre ; le registre confine le
fichier sous `assets_root` (évasion refusée), la sortie `scenes.json`
atterrit dans un dossier de job isolé sous `jobs_root`, échec = aucun
fichier partiel accepté.

Détecteurs : `AUTO` (défaut) = PySceneDetect, repli automatique sur le
filtre `scene` de FFmpeg si PySceneDetect est absent (raison consignée
dans `fallback_reason` + warning) ; `PYSCENEDETECT` = strict, erreur si
absent ; `FFMPEG` = filtre FFmpeg seul. Seuils validés par plage
(content 1–100, défaut 27 ; ffmpeg 0,05–0,95, défaut 0,4 ;
`min_scene_len_s` 0–60, défaut 0,5 : les coupes trop proches sont
fusionnées).

Sortie JSON (`schema_version: 1`) : `asset_id`, `backend`
(`pyscenedetect` | `ffmpeg-scene`), `fallback_reason`, `duration_s`,
`fps`, `scene_count`, `scenes[]` (`index`, `start_s`, `end_s`,
`duration_s`, `start_frame`, `end_frame` — plans contigus couvrant
`[0, duration]`), `warnings`, `unverified`.

État machine Muse (2026-12-21) : PySceneDetect **absent** du Python
système → le repli FFmpeg est le chemin réellement exercé ici ;
l'installation dans l'environnement dédié YourCut reste à faire et à
prouver avant d'annoncer le backend PySceneDetect comme prêt. Licence
BSD-3-Clause à ajouter aux notices lors de cette installation.

Test : `python3 -m unittest discover -s yourcut/engines/scenes/tests`
depuis la racine du dépôt (vidéo synthétique 3 couleurs générée par
FFmpeg ; le chemin PySceneDetect est prouvé via un faux worker, sans
installation ni téléchargement).

## Application timeline (2026-12-21)

`apply_scenes_split(state, clip_id, result)` (un clip par plan) et
`apply_scenes_remove(state, clip_id, result,
remove_scene_indexes=[...])` (retrait ripple des plans choisis)
dans `timeline.py` : lot d'opérations pour plan approuvé, aucune
mutation directe, refus fail-closed (index inconnu, retrait de
toutes les scènes, asset différent). `segment_map` retourné pour le
rendu (pas de `source_in_ms` au catalogue v1).
