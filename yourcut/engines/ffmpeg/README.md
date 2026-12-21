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

## Route encodeur HEVC / AV1 (`encoders.py`)

Les presets déclarent une famille (`codec_family`) et une intention
qualité (CRF + preset) ; `encoders.py` sonde `ffmpeg -encoders` (cache
par binaire) et résout vers un encodeur concret parmi des candidats
fermés, logiciel d'abord (sortie déterministe) : HEVC = libx265 →
hevc_nvenc → hevc_qsv → hevc_videotoolbox ; AV1 = libsvtav1 →
libaom-av1 → librav1e → av1_nvenc → av1_qsv. VAAPI/AMF exclus (ils
exigent un graphe hwupload, incompatible avec les presets fermés).
Traduction qualité par encodeur : CRF/preset (x265, SVT), `-cq`
(NVENC), `-global_quality` (QSV), `-q:v` inversé (VideoToolbox),
`-cpu-used` (libaom), `-qp`/`-speed` (rav1e) ; tag `hvc1` en MP4/MOV
HEVC (lecture Apple/Windows). Si un candidat échoue au lancement
(encodeur matériel listé mais GPU inutilisable), le moteur réessaie le
suivant et le signale en warning ; si aucun candidat n'existe, l'erreur
nomme les encodeurs cherchés et propose l'alternative H.264 au lieu de
faire disparaître le format en silence. QA : le codec ffprobe doit
correspondre à la famille du preset ; l'encodeur concret est retourné
dans `FfmpegResult.encoder`.

Presets ajoutés : `hevc-1080p` (CRF 24), `hevc-4k` (CRF 22),
`hevc-shorts-1080x1920`, `av1-shorts-1080x1920` et `av1-4k` (MP4/AAC
pour upload plateforme ; `av1-libre` reste MKV/Opus), tous -14 LUFS /
-1 dBTP, faststart. Preuve locale (ffmpeg 9.1, `tests/
test_encoders_hevc_av1.py`, clips synthétiques 1 s) : hevc-1080p via
libx265 = 307 286 o, codec `hevc`, loudness -14,05 LUFS ;
av1-shorts via libsvtav1 = 345 394 o, codec `av1`, -14,05 LUFS ;
tag `hvc1` vérifié par ffprobe ; repli après échec d'encodeur testé.
Non vérifié : encodeurs matériels (NVENC/QSV/VideoToolbox listés mais
aucun GPU sur cette machine, traduction d'arguments seulement),
qualité visuelle comparative (pas de VMAF), presets 4K non encodés en
test (trop lents sur cette machine partagée : ~64 s pour 1 s de
HEVC 1080p medium, loudnorm inclus).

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

## Restauration dialogue + leveler (`dialogue.py`, P1/P5 parité audio)

`DialogueRestorer(engine).run(DialogueJob(asset_id, output_name, params,
noise_window, voice_window))` : chaîne typée/bornée (`DialogueParams`,
aucun filtre libre) — highpass 70 Hz (grondement/plosives), notchs
bandreject au fondamental ronflement 50/60 Hz + harmoniques impaires
(50/150/250 par défaut), `adeclick` (clics/craquements), `afftdn`
réduction de bruit spectrale à bruit suivi depuis le signal (nr 18 dB,
nf -45 par défaut, pas de sélection de profil séparée), limiteur
0,89. Leveler optionnel : gain statique mesuré en 2e passe vers le RMS
cible de la fenêtre voix (0,16 par défaut, plafonné par
`leveler_max_gain`) ou -16 LUFS sans fenêtre — volontairement pas de
gain riding `dynaudnorm`, qui pompait le bruit des pauses nettoyées de
+9 dB sur le signal synthétique ; le gain statique préserve le SNR.
Même confinement que le ducking (registre asset_id, job isolé, échec =
dossier supprimé, seul le WAV final est conservé).

Mesures retournées sur fichiers réels avant/après : RMS fenêtre bruit,
RMS bande ronflement, pic fenêtre bruit (preuve clics), RMS fenêtre
voix, LUFS entrée/sortie, pic de sortie, gain leveler appliqué ;
warnings si réduction bruit < 3 dB ou voix déplacée > 6 dB sans leveler.

Preuve synthétique (`tests/test_dialogue_restoration.py`, voix 1000 Hz
2-4 s + ronflement 50/150 Hz + bruit blanc + clics 0,9 toutes les
0,5 s, 6 s, ffmpeg 9.1) : bruit -21,49 → -30,04 dB RMS (**-8,55 dB**),
bande 50 Hz -23,20 → -67,38 (**-44,18 dB**), pic de clic -0,50 →
-23,43 (**-22,93 dB**), voix -15,68 → -15,83 (**-0,15 dB**, préservée).
Leveler sur voix faible : RMS voix -31,89 → -18,84 dB (gain plafonné
+12,04 dB), bruit levé du même gain statique (SNR préservé). Non
vérifié : qualité perceptuelle sur dialogue réel, dé-esseur/dé-rustle/
réparation spectrale (absents), gain riding speech-aware (absent),
sidechain SoundCraft Rust/UI (inchangés : le sidechain prouvé reste
celui de `ducking.py` côté moteur Python).
