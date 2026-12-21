# Captions YourCut — transcription + burn-in branchés

Moteur produit au-dessus du job faster-whisper existant
(`yourcut/captions/captions_job.py`, processus séparé, venv dédié
provisionné par l'hôte, modèle local hors réseau
`HF_HUB_OFFLINE=1`) :

- `CaptionsEngine.transcribe(TranscribeJob)` : asset_id confiné,
  script d'alignement optionnel, phrases `keep_phrases`, offset
  timeline ; QA zone sûre Shorts non nulle = refus fail-closed,
  aucun partiel. Retourne spans + `operations()` (`caption.set`)
  pour le plan approuvé.
- `CaptionsEngine.burn_in(BurnInJob)` : incrustation ffmpeg/libass
  réelle, style `shorts-quantum` (skill captions : blanc
  majuscules, contour noir, ombre dure, milieu des capitales à
  71,5 %, police 3,2 %) ou `broadcast`. Sortie MP4 vérifiée par
  ffprobe (durée cohérente), source intacte.
- Sans venv captions provisionné (`python_bin`), transcription
  refusée explicitement : rien n'est installé ni téléchargé.

Adaptateur MCP : `yourcut/mcp/adapters_media.py`
(`yourcut.captions_transcribe`, `yourcut.captions_burn_in`), hors
serveur principal.

Tests : `python3 -m unittest discover -s yourcut/engines/captions/tests`
(burn-in réel sur vidéo synthétique, pixels vérifiés).
