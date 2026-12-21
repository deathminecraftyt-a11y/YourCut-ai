# Agent 95 — Métadonnées, couleur, HDR, exports (828-836)

Skills : `vibe-coding-security-audit` + `design-premium`.
Module de **planification/validation pure** (`export_plan.py`), aucun encodage :
les moteurs séparés existants exécutent (FFmpeg/MLT en processus enfant,
FilmCraft pour la couleur). Aucun statut `disponible_prouvee_ia` revendiqué.

| id | fonctionnalité | statut | preuve courte |
|---|---|---|---|
| 828 | Métadonnées | codee_non_prouvee | strip `-map_metadata -1` (ffmpeg/engine.py:102), ffprobe ; pas d'écriture utilisateur |
| 829 | Espaces colorimétriques | codee_non_prouvee | filmcraft color/codecs ColorInfo BT.2020/PQ ; MLT 709 figé |
| 830 | HDR | codee_non_prouvee | HdrMetadata mdcv/clli + MKV Colour ; DV base layer seulement, pas d'export HDR prouvé |
| 831 | MP4 | moteur_separe | presets FFmpeg + MLT mp4-h264 prouvé synthétique |
| 832 | MOV | a_creer | preset ProRes déclaré (export/presets.py), aucune route moteur |
| 833 | MKV | moteur_separe | preset av1-libre MKV/Opus |
| 834 | WebM | moteur_separe | preset MLT webm-vp9, rendu non vérifié |
| 835 | GIF | a_creer | aucun export GIF (seul sniff import) |
| 836 | Audio seule | moteur_separe | preset audio-wav + JobKind.AUDIO, MLT wav |

Sécurité (vibe-coding) : métadonnées **strip par défaut**, allowlist
(title/artist/album/comment/copyright/genre/language/description) en écriture,
GPS/appareil/série/token/chemin toujours refusés, valeurs ≤300 car. sans
contrôle ; `asset_id` opaque, nom de sortie sans dossier/`..`/réservé Windows,
conteneur/codec/preset en catalogue fermé, aucun argument libre, QA ffprobe
+ SHA-256 dans chaque plan, approbation requise.

Design premium : plan `ui` = feedback immédiat, progression honnête
annulable, undo (snackbar suppression), erreur humaine FR sans stacktrace,
reduced-motion fondu, cible tactile 48 dp, une famille d'icônes ; pires
moments : GIF plafonné 960 px/30 fps/30 s avec avertissement poids, HDR sans
luminance = aperçu tone-mappé obligatoire, métadonnées retirées listées.

Non vérifié : encodage réel MOV/GIF/HDR, rendu WebM/WAV MLT, tags couleur
d'export, tout passage par l'outil IA/MCP, UI réelle.

Tests : `cd yourcut/catalogue/agent_095 && python3 -m unittest test_export_plan -v`
