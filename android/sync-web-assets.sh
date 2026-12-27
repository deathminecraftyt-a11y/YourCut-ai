#!/bin/sh
# Rafraîchit les assets web embarqués dans l'APK
# (app/src/main/assets/www) depuis le site YourCut.
#
# Usage :
#   ./sync-web-assets.sh --yes [dossier-source]
#   dossier-source par défaut : ../yourcut/web (relatif à android/)
#
# ATTENTION : cette synchro REMPLACE le snapshot embarqué dans l'APK.
# Ne la lancer que lorsque yourcut/web contient bien l'éditeur unifié
# 7 modes intégré et relu (index.html + core.js + app.js). Le --yes
# explicite est obligatoire pour éviter tout écrasement par accident
# (par exemple pendant qu'un autre chantier modifie yourcut/web).
#
# Exclus de la copie : service-worker.js (inutile et gênant en
# file:///android_asset), tests/, README.md, vercel.json,
# .vercelignore, __pycache__, icons/*.png et icons/generate_icons.py
# (icônes PWA/apple-touch inutiles dans l'APK, l'icône SVG suffit ;
# les PNG binaires ne passent pas non plus dans le push snapshot
# GitHub UTF-8, donc le snapshot versionné = le snapshot de l'APK).
# icon.svg est aussi copié à la racine de www/ : l'ancien snapshot
# 0.2.0 l'avait là, et le push snapshot ne sait pas supprimer de
# fichier, donc on garde le chemin au lieu de laisser un orphelin.
set -eu

cd "$(dirname "$0")"

if [ "${1:-}" != "--yes" ]; then
    echo "Synchro refusée : relancez avec --yes si vous voulez vraiment" >&2
    echo "remplacer le snapshot embarqué dans l'APK par la source web." >&2
    echo "Usage : ./sync-web-assets.sh --yes [dossier-source]" >&2
    exit 1
fi
SRC="${2:-../yourcut/web}"
DST="app/src/main/assets/www"

if [ ! -f "$SRC/index.html" ]; then
    echo "Erreur : $SRC/index.html introuvable." >&2
    exit 1
fi
if [ ! -f "$SRC/core.js" ] || [ ! -f "$SRC/app.js" ]; then
    echo "Erreur : $SRC ne contient pas core.js + app.js." >&2
    echo "Ce n'est pas l'éditeur unifié 7 modes : synchro refusée" >&2
    echo "pour ne pas écraser le snapshot embarqué dans l'APK." >&2
    exit 1
fi

rm -rf "$DST"
mkdir -p "$DST"
cp -R "$SRC"/. "$DST"/
rm -rf "$DST/tests" "$DST/__pycache__"
rm -f "$DST/service-worker.js" "$DST/README.md" "$DST/vercel.json" \
      "$DST/.vercelignore" "$DST"/icons/*.png \
      "$DST/icons/generate_icons.py"
cp "$DST/icons/icon.svg" "$DST/icon.svg"

echo "Assets synchronisés depuis $SRC vers $DST :"
find "$DST" -type f | sort
echo "Pensez à bumper versionCode/versionName dans app/build.gradle"
echo "avant de rebuilder l'APK."
