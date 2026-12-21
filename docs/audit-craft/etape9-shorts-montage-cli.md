# Étape 9 — Agent 2/3 : plan montage Shorts par `filmcraft-cli` headless

Skill appliqué : `video-creator-ai` (cadrage → plans → montage muet → son → voix en dernier → mixage/QA → livraison sans publication).
État vérifié localement le 2026-12-21 : binaire présent et exécutable, `filmcraft-cli 0.21.1`, **748 commandes** listées par `commands`. Aucun montage réel lancé ici : ce document prépare les commandes exactes à tester, dans l'ordre, avec les points de contrôle.

Binaire :

```bash
FC="$HOME/workspace/YourCut-ai/.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/filmcraft-cli"
"$FC" --version
```

## 0. Cadrage Shorts (brief figé avant montage)

- Format : **1080×1920 (9:16), 30 fps**, durée cible 20–35 s, H.264 + AAC.
- Structure : accroche 0–2 s (titre), 3–5 plans coupés net, sous-titres incrustés, musique duckée sous voix, fin propre (pas de filigrane imposé par YourCut).
- Ordre skill : d'abord le montage image muet validé, ensuite musique/SFX, voix en dernier, puis mixage −16 LUFS (Shorts : viser −14 à −16 LUFS, crête ≤ −1,5 dBFS) et QA.
- Médias : chemins absolus, droits vérifiés avant import. Rien n'est publié : livraison du MP4 seulement, après accord.

Dossiers de travail proposés (à créer par l'exécutant, hors dépôt ou dans `.cache/`) :

```bash
WORK="$HOME/workspace/YourCut-ai/.cache/shorts-phase0"
mkdir -p "$WORK/media" "$WORK/out" "$WORK/qa"
PROJ="$WORK/yourcut-shorts-phase0.fcproj"
```

## 1. Probe des médias avant import

```bash
"$FC" probe "$WORK/media/plan1.mp4"
"$FC" probe "$WORK/media/voix.wav"
ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate -show_entries format=duration -of json "$WORK/media/plan1.mp4"
```

Contrôle : durée, résolution, fps, présence audio. Tout média illisible est écarté avant import (l'export signale les médias offline et sort en code 1, sauf `--allow-offline` — ne jamais utiliser cette option pour la preuve).

## 2. Créer le projet et la séquence 9:16

Deux voies équivalentes. Voie script JSONL (recommandée, rejouable et journalisable) :

```bash
cat > "$WORK/01-projet.jsonl" <<'JSONL'
{"id":"file.newProject","params":{"name":"YourCut Shorts phase 0"}}
{"id":"file.newSequence","params":{"name":"Shorts 9:16","width":1080,"height":1920,"fps":30,"sampleRate":48000,"video":4,"audio":3,"mix":"Stereo"}}
JSONL
"$FC" run "$WORK/01-projet.jsonl" --save-as "$PROJ"
"$FC" --project "$PROJ" inspect project
```

Paramètres vérifiés par `describe file.newSequence` : `name`, `width`, `height`, `fps`, `sampleRate`, `video` (pistes), `audio` (pistes), `mix`.
Alternative unitaire : `"$FC" exec file.newSequence name="Shorts 9:16" width=1080 height=1920 fps=30 video=4 audio=3 --save-as "$PROJ"`.

## 3. Import des médias

```bash
"$FC" --project "$PROJ" import "$WORK/media/plan1.mp4" "$WORK/media/plan2.mp4" "$WORK/media/plan3.mp4" "$WORK/media/musique.wav" --save
"$FC" --project "$PROJ" inspect project > "$WORK/qa/inspect-apres-import.json"
```

Équivalent commande moteur : `file.import` avec `{"paths":[...],"bin":...}`.
Point critique : **récupérer les IDs d'items** dans le JSON d'inspect (champs `id`/`item`) avant placement ; ne jamais deviner un ID. Noter la correspondance fichier → itemId dans le journal de montage.

## 4. Placement et coupes (montage muet d'abord)

Placement bout à bout sur V1 (un seul pas d'annulation) :

```bash
cat > "$WORK/02-placement.jsonl" <<'JSONL'
{"id":"timeline.place","params":{"items":[ITEM1,ITEM2,ITEM3],"track":"V1","audioTrack":"A1","seconds":0,"insert":false,"video":true,"audio":true}}
JSONL
"$FC" --project "$PROJ" run "$WORK/02-placement.jsonl" --save
```

Placement fin plan par plan (sourceIn/duration en secondes ou frames) :

```json
{"id":"timeline.place","params":{"item":ITEM1,"track":"V1","audioTrack":"A1","seconds":0,"sourceIn":{"seconds":1.2},"duration":{"seconds":4.5},"insert":false}}
```

Coupes exactes — trois outils, par ordre de préférence :

```bash
# a) Razor sur une piste à un temps donné (ticks obligatoires : 254016000000 ticks/s)
#    ex. coupe à 4,5 s -> 4.5 * 254016000000 = 1143072000000
"$FC" --project "$PROJ" exec timeline.razor time=1143072000000 track=V1 --save

# b) Add Edit toutes pistes au playhead/temps (ticks optionnel)
"$FC" --project "$PROJ" exec sequence.addEditAllTracks '{"time":1143072000000}' --save

# c) Trim d'un clip identifié (delta en frames, mode ripple pour refermer)
"$FC" --project "$PROJ" exec timeline.trim '{"clip":CLIP_ID,"edge":"out","mode":"ripple","deltaFrames":-15,"linked":true}' --save
```

Suppression d'un segment raté sans trou : `edit.rippleDelete` avec `{"clips":[CLIP_ID]}` ; suppression simple : `timeline.delete` avec `{"clips":[CLIP_ID],"ripple":true}`.
Déplacement : `timeline.move` avec `{"moves":[{"clip":CLIP_ID,"track":"V1","time":{"seconds":9.0}}],"insert":true,"linked":true}`.
Remplissage du cadre 9:16 : `clip.fillFrame` (`{"clips":[CLIP_ID]}`) ou `clip.fitToFrame` selon le plan ; vérifier visuellement chaque plan (voir §8).
Transition courte entre plans (optionnel, 6 frames) : `sequence.applyVideoTransition` avec `{"clip":CLIP_ID,"effect":"cross_dissolve","frames":6,"edge":"out","align":"center"}`.

Après chaque lot : `"$FC" --project "$PROJ" inspect sequence > "$WORK/qa/inspect-sequence.json"` et contrôle des durées (`durationFrames`, `startFrame`, `endFrame`).

## 5. Titres et sous-titres

Titre d'accroche (texte graphique sur piste haute, position dans le cadre 1080×1920, zone sûre : éviter les 250 px du bas et 150 px du haut) :

```bash
cat > "$WORK/03-titres.jsonl" <<'JSONL'
{"id":"graphics.newText","params":{"text":"TON TITRE ICI","position":[540,420],"size":92,"seconds":2.5,"track":3,"newClip":true}}
{"id":"graphics.set","params":{"props":{"font":"Inter","font_style":"Bold","align":"center","fill_color":"#ffffff","stroke":true,"stroke_width":6,"background":true,"shadow":true}}}
JSONL
"$FC" --project "$PROJ" run "$WORK/03-titres.jsonl" --save
```

Vérifier le clip graphique créé via `inspect sequence`, puis ajuster avec `graphics.setText` (`{"clip":ID,"text":"..."}`) et `graphics.align` (`{"clip":ID,"align":"hcenter","to":"frame"}`) si besoin. Le paramètre `track` est un index : confirmer l'index réel de la piste titre dans l'inspect avant exécution.

Sous-titres : deux voies.

```bash
# Voie A : importer un SRT/VTT produit par faster-whisper (moteur séparé)
"$FC" --project "$PROJ" exec captions.import "{\"path\":\"$WORK/media/sous-titres.srt\",\"language\":\"fr\"}" --save

# Voie B : piste + segments manuels
cat > "$WORK/04-captions.jsonl" <<'JSONL'
{"id":"captions.newTrack","params":{"format":"Subtitle","name":"FR","language":"fr"}}
{"id":"captions.add","params":{"track":"C1","text":"Première phrase.","seconds":0.2,"durationSeconds":2.4}}
{"id":"captions.add","params":{"track":"C1","text":"Deuxième phrase.","seconds":2.7,"durationSeconds":2.4}}
{"id":"captions.setStyle","params":{"track":"C1","font":"Inter","fontStyle":"SemiBold","size":54,"color":"#ffffff","background":true,"backgroundColor":"#000000aa","align":"center","anchor":"bottom","margin":0.16,"outline":3,"outlineColor":"#000000"}}
JSONL
"$FC" --project "$PROJ" run "$WORK/04-captions.jsonl" --save
"$FC" --project "$PROJ" exec captions.list '{"track":"C1"}'
```

Contrôles : aucun chevauchement, durée ≥ 0,8 s par segment, ≤ ~20 caractères/s, texte sans faute.

## 6. Son : musique, ducking, voix en dernier

```bash
# Musique sur A2, voix sur A1 (après validation du montage muet)
"$FC" --project "$PROJ" import "$WORK/media/voix.wav" --save
# placer via timeline.place item=VOIX track=A1 video=false ; musique track=A2 video=false

# Ducking automatique musique sous voix + loudness
cat > "$WORK/05-son.jsonl" <<'JSONL'
{"id":"essentialSound.setType","params":{"clips":[VOIX_CLIP],"type":"dialogue"}}
{"id":"essentialSound.setType","params":{"clips":[MUSIQUE_CLIP],"type":"music"}}
{"id":"essentialSound.generateDucking","params":{"clips":[MUSIQUE_CLIP]}}
{"id":"essentialSound.autoMatch","params":{"clips":[VOIX_CLIP],"target":-16}}
JSONL
"$FC" --project "$PROJ" run "$WORK/05-son.jsonl" --save
```

Gain manuel si besoin : `clip.audioGain` (`{"clips":[ID],"mode":"set","db":-12}`).
La voix est calée sur les plans avant ce lot ; aucun débordement voix sur le plan suivant.

## 7. Export 9:16

Preset intégré vérifié : **« Social Vertical 1080×1920 »** (H.264 9:16, scaled to fill, 12 Mbps). Alternatives listées : « TikTok 1080×1920 » et « Instagram Reels 1080×1920 » (loudness −14 LUFS).

```bash
"$FC" export --list-presets "Social Vertical"
"$FC" --project "$PROJ" export "$WORK/out/yourcut-shorts-phase0.mp4" --preset "Social Vertical 1080×1920"
```

Export explicite sans preset (contrôle total, sous-titres incrustés) :

```bash
"$FC" --project "$PROJ" exec file.exportMedia "{\"path\":\"$WORK/out/yourcut-shorts-phase0.mp4\",\"format\":\"h264\",\"width\":1080,\"height\":1920,\"fps\":30,\"bitrateKbps\":12000,\"bitrateMode\":\"vbr1Pass\",\"h264Profile\":\"high\",\"audio\":true,\"burnCaptions\":true,\"loudnessLufs\":-16,\"range\":\"entire\",\"wait\":true}"
```

Ne pas ajouter `--allow-offline` : un média offline doit faire échouer l'export (code de sortie 1) et être corrigé, pas masqué.

## 8. QA obligatoire avant livraison

```bash
# 1) Fichier réel : durée, 1080x1920, fps, flux audio
ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate -show_entries format=duration -of default=noprint_wrappers=1 "$WORK/out/yourcut-shorts-phase0.mp4"

# 2) Loudness et crête
ffmpeg -i "$WORK/out/yourcut-shorts-phase0.mp4" -af loudnorm=print_format=json -f null - 2>&1 | tail -20

# 3) Images de contrôle : début, chaque coupe, titre, fin
"$FC" --project "$PROJ" render --seconds 1 --out "$WORK/qa/frame-1s.png"
ffmpeg -y -i "$WORK/out/yourcut-shorts-phase0.mp4" -vf "fps=1/3,scale=270:480,tile=4x3" "$WORK/qa/planche-contact.png"

# 4) Écrans noirs / silences
ffmpeg -i "$WORK/out/yourcut-shorts-phase0.mp4" -vf blackdetect=d=0.4:pix_th=0.10 -af silencedetect=noise=-45dB:d=0.8 -f null - 2>&1 | grep -E 'black_|silence_'
```

Critères d'acceptation : 1080×1920 confirmé, durée = cible ±0,5 s, audio présent, −14 à −16 LUFS, crête ≤ −1,5 dBFS, aucun écran noir non voulu, titres lisibles en zone sûre, sous-titres sans chevauchement, aucun média offline. Dire explicitement ce qui n'a pas été vérifié (ex. écoute réelle non faite).

## 9. Risques et points à confirmer au premier test réel

1. **IDs dynamiques** : items/clips/graphiques doivent être relus via `inspect` après import et après chaque lot ; les scripts ci-dessus utilisent des placeholders (`ITEM1`, `CLIP_ID`…) à remplacer par les IDs réels.
2. **Index de piste titre** (`graphics.newText` param `track`) : à confirmer contre l'inspect (ordre des pistes vidéo).
3. **Ticks** : `timeline.razor` exige `time` en ticks (254 016 000 000/s) ; préférer `timeline.place`/`captions.add` en secondes quand c'est accepté.
4. **Persistance** : chaque invocation headless doit porter `--project` + `--save` (ou `--save-as` à la création), sinon les modifications sont perdues.
5. **Alpha FilmCraft** : stabilité export longue, codecs d'entrée exotiques et performance CPU à mesurer sur le Shorts réel ; garder MLT/FFmpeg en secours si blocage.
6. **Licences** : FilmCraft Apache-2.0 (notices à conserver) ; médias et musique libres de droits uniquement ; voix clonée seulement avec consentement.

## Séquence d'exécution résumée

probe → projet+séquence 9:16 → import → inspect/IDs → placement → coupes/trim → inspect → titres → sous-titres → rendu image de contrôle → musique+ducking → voix → export preset Social Vertical → QA ffprobe/loudness/planche → livraison MP4 sans publication.
