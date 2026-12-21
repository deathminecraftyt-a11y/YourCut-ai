#!/usr/bin/env bash
# QA Shorts YourCut (skill in-this-town-qa-video) : mesures sur le fichier
# final + preuves. Le visionnage entier reste obligatoire (t11-b) ;
# ce script ne publie rien et ne remplace pas le visionnage.
set -uo pipefail
F="${1:?usage: qa-shorts.sh <final.mp4>}"
[ -s "$F" ] || { echo "Fichier absent: $F" >&2; exit 4; }
DIR="$(dirname "$F")/preuve-shorts"; mkdir -p "$DIR"
echo "== SHA-256 =="; sha256sum "$F" | tee "$DIR/sha256.txt"
echo "== ffprobe =="
ffprobe -v error -show_format -show_streams -of json "$F" | tee "$DIR/ffprobe.json"
echo "== noirs / gels / silences =="
ffmpeg -i "$F" -vf "blackdetect=d=0.5:pix_th=0.10,freezedetect=n=-60dB:d=0.5" \
  -af "silencedetect=n=-50dB:d=0.7" -f null - 2>&1 \
  | grep -E "black_|freeze_|silence_" | tee "$DIR/detections.txt" || true
echo "== loudness (cible -14 LUFS ±1, true peak <= -1 dBTP) =="
ffmpeg -i "$F" -af loudnorm=print_format=json -f null - 2>&1 | tail -15 \
  | tee "$DIR/loudnorm.txt"
echo "== planche-contact 1 image/s =="
ffmpeg -y -v error -i "$F" -vf "fps=1,scale=270:480,tile=6x5" -frames:v 1 \
  "$DIR/planche-contact.png" && echo "$DIR/planche-contact.png"
cat > "$DIR/verdict-a-remplir.md" <<'EOF'
Verdict : PRÊT / À CORRIGER
Visionnage entier : téléphone + bureau + sans son + son seul (t11-b)
Voix une seule langue, aucun mot coupé, aucun sous-titre doublé : ?
Sujet agit chaque beat, aucun plan noir/gel involontaire : ?
Mesures : voir ffprobe.json, detections.txt, loudnorm.txt
Non vérifié : rendu sur l'appareil de Nlox, publication réelle
Publication : NON, en attente de l'accord explicite de Nlox
EOF
echo "Preuves dans $DIR — verdict seulement après visionnage entier."
