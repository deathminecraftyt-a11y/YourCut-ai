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

## Ducking sidechain + loudness (`ducking.py`)

`DuckingMixer(engine).run(DuckingJob(voice_asset_id, music_asset_id,
output_name, params, voice_window, quiet_window))` : la musique passe
dans `sidechaincompress` clé par la voix (paramètres bornés typés
`DuckingParams`, défaut threshold 0.04, ratio 10, attack 10 ms,
release 300 ms), mixée avec la voix (`amix normalize=0`), puis
loudnorm mesuré 2 passes vers -14 LUFS / -1 dBTP. Même confinement
que les jobs d'encodage (registre asset_id, dossier de job isolé,
intermédiaires supprimés, seul le WAV final est conservé).

Mesures retournées, toutes prises sur les fichiers réellement rendus :
LUFS musique, voix, mix non ducké (avant), mix ducké (après, avant
loudnorm), sortie finale + true peak ; RMS du stem musique ducké dans
la fenêtre voix (réduction en dB) et dans la fenêtre calme optionnelle
(~0 dB attendu : preuve que c'est le sidechain, pas un volume baissé).
QA : loudness finale à ±2 LUFS de la cible, true peak ≤ cible +0,3,
sinon dossier supprimé ; réduction < 3 dB = warning.

Preuve synthétique (`tests/test_ducking_loudness.py`, voix mono
1000 Hz présente 2-4 s, musique stéréo 220+330 Hz, 6 s, ffmpeg 9.1) :
musique -20,35 LUFS, voix -18,95, mix non ducké -18,43, mix ducké
≈-19,4, final -13,97 LUFS / TP ≈-9,0 dBTP ; RMS musique fenêtre voix
-22,50 → -30,92 dB, soit **8,42 dB de réduction**, fenêtre calme
0,00 dB. Non vérifié : qualité perceptuelle sur voix/musique réelles
(mesures niveau signal seulement).
