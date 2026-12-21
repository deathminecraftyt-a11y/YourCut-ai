# Étape 9 — QA Shorts YourCut AI by Quantum

Préparation de la preuve phase 0 : une vraie vidéo Shorts montée via
FilmCraft, exportée et vérifiée. Ce document fixe les critères **avant** le
rendu, pour que le verdict soit mesuré et pas déclaré.

Skill appliqué : `captions` (sous-titres synchronisés mot à mot, zones sûres
YouTube Shorts). Adaptation YourCut : le skill d'origine livre les captions
en clip séparé fond vert/alpha pour After Effects ; pour la preuve YourCut,
le fichier final doit être **autonome et publiable**, donc captions
incrustées dans l'export, **plus** les livrables séparés (`captions.json`,
SRT, et en option clip alpha/vert) pour rester modifiable.

## 1. Cible technique de l'export phase 0

| Paramètre | Cible | Tolérance / échec |
|---|---|---|
| Format | MP4, H.264, AAC | tout autre codec = échec |
| Résolution | 1080×1920 (9:16) | écart = échec |
| Fréquence | 30 fps constant | fps variable ou ≠ 30 = échec |
| Durée | 20 à 45 s visées | > 60 s ou < 10 s = échec phase 0 |
| Débit vidéo | ≥ 8 Mbit/s | < 5 Mbit/s = avertissement qualité |
| Audio | AAC stéréo 48 kHz | mono ou 44,1 kHz = avertissement |
| Loudness intégré | −14 LUFS ± 1 | hors −16…−12 = échec |
| True peak | ≤ −1 dBTP | > −1 dBTP = échec |
| Première image | image réelle du montage | noir/placeholder = échec |
| Dernière image | image réelle, pas de gel > 0,5 s | gel ou noir final = échec |

## 2. Sous-titres (skill captions)

- **Synchronisation mot à mot** : timings issus de faster-whisper alignés sur
  le script (`words.json`), chaque caption apparaît à l'image où son premier
  mot est prononcé, tient jusqu'à la suivante, sort 0,25 s après le dernier
  mot si pause.
- **2 à 3 mots maximum** par caption ; jamais de coupure au milieu d'une
  phrase, d'un nom propre ou après un mot de liaison ; ponctuation conservée.
- **Style** : blanc, majuscules, Arial Black ou équivalent libre, taille
  **3,2 % de la hauteur** (≈ 61 px à 1920), contour noir, ombre dure
  décalée bas-droite (pas de flou : frange propre si détourage alpha/vert).
- **Position** : centrée horizontalement, milieu des capitales à **71,5 %**
  de la hauteur (≈ y = 1373 px à 1920).
- **Animation** : pop 5 images 0,85 → 1,06 → 1 ; la zone sûre doit tenir
  **au pic 1,06**, pas seulement à taille normale.
- Largeur maximale d'une caption : **68 %** de la largeur (≈ 734 px à 1080) ;
  un mot seul trop long est réduit, jamais débordant.
- Livrables captions : incrustées dans le MP4 final + `captions.json`
  (texte, in/out en secondes) + fichier SRT. Option : clip alpha ProRes
  4444 et/ou fond vert pur #00FF00, même résolution/fps/nombre d'images.

### Contrôles captions automatiques
1. Aucun chevauchement temporel entre captions.
2. Durée d'affichage de chaque caption entre 0,4 s et 3 s.
3. Vitesse de lecture ≤ 20 caractères/seconde par caption.
4. Écart début caption ↔ début du premier mot ≤ 3 images (100 ms à 30 fps).
5. Liste complète relue : aucun nom/phrase coupé, aucune faute vs script.
6. Zéro `WARNING outside the Shorts safe zone` dans le rapport de génération.

## 3. Zones sûres YouTube Shorts

Zones d'interface à garder libres de tout élément important (captions,
titres, visage, produit, logo) :

| Zone | Emprise | En pixels à 1080×1920 |
|---|---|---|
| Barre du haut | haut 8 % | y < 154 |
| Boutons d'action (like, commentaire, partage) | droite 16 % | x > 907 |
| Titre / chaîne / musique | bas 25 % | y > 1440 |

Zone utile résultante : x de 0 à 907, y de 154 à 1440. Les captions à
71,5 % (≈ 1373 px, hauteur d'encre ≈ 69,8–74,0 %) restent au-dessus de la
zone titre et, centrées à ≤ 68 % de largeur, hors des boutons de droite.

### Contrôles zones sûres
1. Mesure automatique de l'encre de chaque caption (boîte englobante réelle,
   au pic du pop) : aucune intersection avec les trois zones.
2. Planche-contact des captions les plus larges avec les zones dessinées en
   rouge (ffmpeg `drawbox` : x=iw*0.84, y=ih*0.75, haut ih*0.08), relue
   visuellement.
3. Même vérification visuelle pour titres, logo Y Nova Cut et tout texte
   incrusté hors captions.

## 4. Audio

- Voix intelligible en premier : musique **duckée** sous la voix
  (au moins −12 dB sous le niveau voix pendant la parole).
- Aucun silence > 0,7 s dans la narration, sauf pause voulue documentée.
- Aucun écrêtage (clipping), true peak ≤ −1 dBTP, loudness −14 LUFS ± 1.
- Pas de bruit de fond audible, pas de clic aux coupes (fondus audio ≥ 5 ms).
- Début : voix ou son présent dès la première seconde (pas d'intro muette).
- Forme d'onde exportée en image dans le dossier de preuve.

## 5. Image et montage

- Aucun écran noir > 3 images, aucune image gelée > 0,5 s hors effet voulu.
- Aucun média offline/placeholder dans l'export (FilmCraft doit rapporter
  `offlineMedia` vide ; sinon échec, pas d'`--allow-offline` en preuve).
- Coupes nettes : pas d'image flash d'un autre plan aux raccords.
- Sujet principal dans la zone utile, pas coupé par les boutons de droite.
- Couleurs cohérentes entre plans, pas de plan surexposé/sous-exposé flagrant.
- Le montage raconte quelque chose de complet : début, milieu, fin lisibles
  sans le son grâce aux captions.

## 6. Contrôles automatiques à exécuter (preuve)

Sur le fichier exporté final, jamais sur un aperçu :

```bash
# Format, durée, résolution, fps, codecs, débits
ffprobe -v error -show_format -show_streams final.mp4

# Nombre d'images exact (comparer au projet)
ffprobe -v error -count_packets -select_streams v:0 \
  -show_entries stream=nb_read_packets final.mp4

# Loudness et true peak
ffmpeg -i final.mp4 -af loudnorm=print_format=json -f null -

# Écrans noirs, images gelées, silences
ffmpeg -i final.mp4 -vf blackdetect=d=0.1:pix_th=0.10 -f null -
ffmpeg -i final.mp4 -vf freezedetect=n=-60dB:d=0.5 -f null -
ffmpeg -i final.mp4 -af silencedetect=noise=-45dB:d=0.7 -f null -

# Planche-contact (1 image/seconde) + zones sûres dessinées
ffmpeg -i final.mp4 -vf "fps=1,scale=270:480,tile=6x8" planche-contact.png
```

Plus : rapport captions (liste + timings + zones), forme d'onde, et
comparaison demandé/obtenu (durée, résolution, fps, codecs).

## 7. Dossier de preuve phase 0

```text
preuve-phase0/
  final.mp4                 export FilmCraft vérifié
  projet.fcproj             projet source (ou export du projet YourCut)
  captions.json + .srt      sous-titres et timings
  rapport-qa.md             mesures ffprobe/loudnorm/détections, verdicts
  planche-contact.png       images extraites, zones sûres dessinées
  waveform.png              forme d'onde audio
  journal-operations.json   actions IA ayant produit le montage
```

## 8. Critères de réussite phase 0 (tous obligatoires)

1. Export produit **par FilmCraft** (CLI/MCP), fichier lisible, cible
   technique du §1 respectée.
2. Captions synchronisées, lisibles, zéro avertissement de zone sûre.
3. Audio : loudness et true peak dans les clous, voix claire, ducking réel.
4. Aucun noir/gel/silence/offline non voulu détecté.
5. Planche-contact relue visuellement : sujet et textes dans la zone utile.
6. Journal des opérations IA joint : on peut refaire le montage depuis lui.
7. Limites honnêtes écrites dans le rapport (ce qui n'a pas été vérifié :
   rendu sur l'appareil de Nlox, publication réelle, etc.).

Un seul critère manquant = phase 0 non terminée, on corrige et on réexporte.
Aucune publication sans l'accord explicite de Nlox.
