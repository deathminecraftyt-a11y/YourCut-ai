# Rajout FFmpeg — encodage rapide YourCut

Moteur séparé : FFmpeg est appelé en processus enfant, jamais lié ni
copié dans YourCut (le build local est `--enable-gpl`, donc GPL ;
processus séparé obligatoire, licence sans vente YourCut intacte).

Interface typée seulement : `FfmpegJob(kind, input_asset_id, preset_id,
output_name)`. Aucun chemin libre, aucun filtre libre, aucun outil
`ffmpeg_raw`/`shell` pour l'IA. Presets fermés versionnés dans
`presets.py` : shorts-1080x1920 (-14 LUFS, -1 dBTP, loudnorm mesuré
2 passes), youtube-1080p/4k, av1-libre, proxy-540p, audio-wav.

Confinement : registre asset_id -> fichier sous assets_root (évasion
refusée), sortie dans un dossier de job isolé sous jobs_root, échec =
dossier supprimé, aucun fichier partiel accepté. QA ffprobe obligatoire
(dimensions du preset, durée > 0) + loudness mesurée sur la sortie.

Implémentation Python stdlib (aucune dépendance) faute de toolchain
Rust sur la machine Muse ; le contrat typé est celui de t18-a, portable
tel quel en Rust. Distribution : détection du FFmpeg système d'abord ;
build épinglé seulement avec sources/notices et décision de Nlox,
jamais de binaire `--enable-nonfree`.

Test réel : `python3 -m unittest discover -s yourcut/engines/ffmpeg/tests`
depuis la racine du dépôt (le test d'encodage réel tourne si ffmpeg est
présent, sinon il est sauté proprement).
