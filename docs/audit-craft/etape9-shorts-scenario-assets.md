# Étape 9 — Shorts de preuve phase 0 : scénario et assets libres

Agent 1/3, skill `stock-assets`. Aucun média téléchargé pour ce rapport :
uniquement le stock local déjà vérifié le 2026-12-14
(`~/workspace/video-montage/assets/INDEX.md`, licences vérifiées à la source
via Openverse CC0 et métadonnées Wikimedia Commons) et les assets propres
du projet YourCut. Aucun push, rien publié.

## Objectif de la preuve

Monter de bout en bout, via FilmCraft (CLI headless / MCP), une vraie vidéo
Shorts verticale qui exerce en un seul rendu : import multi-format
(WebM VP9, JPG, PNG, MP3), timeline multipiste, coupes, recadrage 9:16,
titres animés, sous-titres, transitions, étalonnage simple, musique +
ducking, bruitages synchronisés, logo, export H.264/AAC et QA automatique.
Si ce Shorts sort propre, la base Craft est validée pour le MVP.

Format : **1080×1920, 30 fps, ~30 s**, zones sûres Shorts respectées
(texte entre 12 % et 78 % de la hauteur, rien dans le bas 22 %).

## Scénario : « YourCut AI arrive »

Voix off française (Kokoro voix prédéfinie ou Pocket TTS autorisé, à
générer à l'étape montage ; texte ci-dessous, ~75 mots ≈ 30 s) :

> « Et si ton logiciel de montage travaillait pour toi ? YourCut AI, par
> Quantum : un montage complet, pensé d'abord pour les intelligences
> artificielles. Tu décris, l'IA coupe, titre, sous-titre et mixe.
> Chaque action est journalisée, annulable, vérifiée. FilmCraft,
> EffectCraft, SoundCraft : la base open source, le style Quantum.
> YourCut AI. Le montage, enfin, qui t'obéit. »

| Temps | Image | Texte à l'écran | Audio | Fonction testée |
|---|---|---|---|---|
| 0,0–3,0 s | Fond noir, logo Y Nova Cut qui apparaît (zoom léger + étincelle) | « YourCut AI » gros, blanc sur noir | Whoosh profond, musique démarre | Import PNG, keyframes échelle/opacité, titre |
| 3,0–8,0 s | Nuages Joshua Tree recadrés 9:16, ralenti léger | « Un montage complet, pensé pour les IA » | Voix + musique duckée | Import WebM VP9, recadrage, vitesse, ducking |
| 8,0–14,0 s | Photo ville nuit, zoom lent (Ken Burns), voile bleu royal translucide | « Tu décris. L'IA monte. » + 3 puces qui popent : Couper / Titrer / Mixer | Pop à chaque puce | Image fixe animée, overlay couleur, SFX sync |
| 14,0–20,0 s | Étoiles et nuages Joshua Tree, étalonnage bleu royal renforcé | « Journalisé. Annulable. Vérifié. » | Voix, musique remonte | Étalonnage/LUT, sous-titres mot à mot |
| 20,0–26,0 s | Grand Canyon en inset arrondi sur fond flouté (le clip est 640×360, on assume l'effet) | « FilmCraft · EffectCraft · SoundCraft » | Whoosh de transition | Masque arrondi, fond flou, transition |
| 26,0–30,0 s | Retour logo plein cadre, fond noir | « YourCut AI by Quantum » + « Le montage qui t'obéit » | Musique se termine en fondu, ding discret | Fondu audio, titre final, export |

Sous-titres : incrustés, blancs, contour noir, mot actif en bleu royal
#3B82F6, générés depuis la voix (faster-whisper) ou posés depuis le texte
avec timings manuels si la transcription n'est pas encore branchée.
Aucun filigrane imposé : le logo à l'écran est un choix de scénario
(vidéo de présentation du projet), pas une obligation de licence.

## Assets retenus (tous domaine public ou CC0, aucun crédit obligatoire)

Vérifiés localement le 2026-12-21 par ffprobe (durée/résolution/codec) ;
licences déjà vérifiées à la source le 2026-12-14 dans l'index du stock.

| Asset local | Usage | Licence | Source | Propriétés vérifiées |
|---|---|---|---|---|
| `~/workspace/YourCut-ai/assets/logo/yourcut-logo-1024.png` | Logo ouverture/clôture | Asset propre au projet YourCut | Kit logo du dépôt | PNG 1024×1024 |
| `~/workspace/video-montage/assets/video/nuages-joshua-tree.webm` | Plan 3–8 s | Domaine public (Joshua Tree National Park) | https://commons.wikimedia.org/wiki/File:Clouds_over_Joshua_Tree_(3058585891255).webm | VP9 1920×1080, 29,97 fps, 5,6 s |
| `~/workspace/video-montage/assets/photos/ville-nuit.jpg` | Plan 8–14 s | CC0 1.0 (Artem Beliaikin) | https://www.flickr.com/photos/157635012@N07/48124795256 | JPG 1024×683 |
| `~/workspace/video-montage/assets/video/etoiles-nuages-joshua-tree.webm` | Plan 14–20 s | Domaine public (Joshua Tree National Park) | https://commons.wikimedia.org/wiki/File:Stars_and_Clouds_Over_Headstone_Rock_(30230087163).webm | VP9 1920×1080, 23,98 fps, 14,2 s |
| `~/workspace/video-montage/assets/video/grand-canyon-timelapse.webm` | Plan 20–26 s (inset) | Domaine public (Grand Canyon NPS) | https://commons.wikimedia.org/wiki/File:Grand_Canyon_National_Park-_Colorado_River_Time-lapse_and_Sunset_(8616673351).webm | VP9 640×360 + audio Opus, 71,9 s |
| `~/workspace/video-montage/assets/musique/upbeat-loop.mp3` | Musique de fond | CC0 1.0 (mistermender) | https://freesound.org/people/mistermender/sounds/512340 | MP3, 57,6 s, bouclable |
| `~/workspace/video-montage/assets/sfx/whoosh-profond.mp3` | Transitions | CC0 1.0 (Kinoton) | https://freesound.org/people/Kinoton/sounds/351256 | MP3, 3,2 s |
| `~/workspace/video-montage/assets/sfx/pop.mp3` | Puces 8–14 s | CC0 1.0 (ConarB13) | https://freesound.org/people/ConarB13/sounds/401542 | MP3, 0,24 s |
| `~/workspace/video-montage/assets/sfx/ding-triangle.mp3` | Clôture (optionnel) | CC0 1.0 (cabled_mess) | https://freesound.org/people/cabled_mess/sounds/349503 | MP3, ~1 s |

Crédits de courtoisie prêts dans `~/workspace/video-montage/assets/credits.txt`
(aucun obligatoire : tout est domaine public ou CC0). Volontairement écartés
de cette preuve : les deux clips CC BY 3.0 du stock (vagues Islande,
timelapse ciel) pour garder une preuve sans obligation de crédit, et tout
meme ou média sans licence claire.

## Points d'attention montage

- WebM VP9/Opus : vérifier que FilmCraft les décode nativement (codecs
  propres sans FFmpeg) ; sinon, transcodage FFmpeg en MP4 H.264/AAC avant
  import, et le noter comme limite de la base Craft.
- Grand Canyon 640×360 : ne jamais le mettre plein cadre 1080×1920,
  uniquement en inset sur fond flouté comme prévu au scénario.
- Photo ville nuit 1024×683 : zoom Ken Burns limité (≤ 120 %) pour éviter
  le flou visible en plein cadre vertical ; voile bleu royal par-dessus.
- Musique : ducking sous la voix (-12 dB cible), loudness final visé
  -14 LUFS intégré, true peak ≤ -1 dBTP.
- Voix : ne pas cloner de voix sans consentement ; voix prédéfinie Kokoro
  par défaut pour la preuve.

## Critères d'acceptation de la preuve (QA)

1. Export MP4 H.264 + AAC, 1080×1920, 30 fps, durée 29–31 s (ffprobe).
2. Aucun écran noir non voulu, aucune image gelée > 1 s hors logo final.
3. Sous-titres lisibles, synchronisés à ±0,2 s, dans les zones sûres.
4. Voix intelligible par-dessus la musique, pas de pic > -1 dBTP.
5. Images extraites à 1 s, 5 s, 11 s, 17 s, 23 s, 28 s vérifiées
   visuellement (logo, titres, recadrages, inset).
6. Projet FilmCraft sauvegardé et réouvrable, journal des commandes
   conservé pour rejouer le montage.
7. Rien n'est publié : la vidéo reste locale jusqu'à décision de Nlox.
