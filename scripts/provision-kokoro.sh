#!/bin/sh
# Provisionnement Kokoro ONNX pour la voix YourCut — hôte uniquement.
#
# AUCUN téléchargement sans accord explicite : sans l'option
# --accord-telechargement-337-mio ce script affiche le plan et refuse
# (code 3) sans rien créer. --dry-run affiche le plan et les commandes
# exactes, sans rien créer non plus.
#
# Après accord : télécharge kokoro-v1.0.onnx (~310 Mio) +
# voices-v1.0.bin (~27 Mio), soit ~337 Mio, depuis la release
# model-files-v1.0 du dépôt thewh1teagle/kokoro-onnx (0 EUR, aucun
# compte, aucune clé), crée le venv durable épinglé (téléchargement pip
# supplémentaire : kokoro-onnx/onnxruntime/etc.), relève les SHA-256 et
# vérifie que les 4 voix du catalogue fermé sont dans les poids.
# Destination durable HORS dépôt (défaut ~/workspace/yourcut-modeles) :
# les poids ne sont jamais bundlés (weights_bundled=False) et une
# destination dans le dépôt est refusée. Pas de variante int8 : le code
# exige les noms exacts ci-dessus.
#
# Ce script ne prouve pas la synthèse : après provisionnement, relancer
# le relais (scripts/yourcut-relay-start.sh détecte l'installation via
# scripts/kokoro-env.sh) puis exécuter la preuve voice_synthesize FR
# (ff_siwis) relue, contre-épreuves comprises.
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${YOURCUT_KOKORO_HOME:-$HOME/workspace/yourcut-modeles}"
MODE="refus"

usage() {
  cat <<'EOF'
Usage : provision-kokoro.sh [--dry-run]
         provision-kokoro.sh --accord-telechargement-337-mio [--dest DIR]

  --dry-run                          plan + commandes, rien n'est créé
  --accord-telechargement-337-mio    accord explicite : télécharge ~337 Mio
                                     de poids + paquets pip épinglés
  --dest DIR                         destination absolue hors dépôt
                                     (défaut : ~/workspace/yourcut-modeles,
                                      ou $YOURCUT_KOKORO_HOME)
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) MODE="dry-run" ;;
    --accord-telechargement-337-mio) MODE="accord" ;;
    --dest)
      [ $# -ge 2 ] || { echo "--dest exige un dossier" >&2; exit 2; }
      DEST="$2"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "option inconnue : $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

case "$DEST" in
  /*) ;;
  *) echo "refus : --dest doit être un chemin absolu ($DEST)" >&2; exit 2 ;;
esac
case "$DEST" in
  "$REPO"|"$REPO"/*)
    echo "refus : destination dans le dépôt ($DEST) ; les poids Kokoro" >&2
    echo "ne sont jamais bundlés, choisir un dossier hors dépôt." >&2
    exit 2 ;;
esac

MODEL_DIR="$DEST/kokoro"
VENV="$DEST/venv-kokoro"

cat <<EOF
Plan Kokoro (voix YourCut, hôte) :
  source   : release model-files-v1.0, dépôt thewh1teagle/kokoro-onnx
  fichiers : kokoro-v1.0.onnx (~310 Mio) + voices-v1.0.bin (~27 Mio)
             = ~337 Mio de poids, 0 EUR, aucun compte, aucune clé
  licences : modèle Kokoro-82M Apache-2.0, wrapper kokoro-onnx MIT ;
             phonémisation eSpeak NG GPL-3.0 (espeakng-loader) :
             usage local, à documenter avant toute distribution
             (docs/licence/modeles.md §2.5)
  venv     : $VENV (pip : kokoro-onnx==0.6.1 onnxruntime==1.32.0
             espeakng-loader==0.2.4 phonemizer==3.6.0
             soundfile==0.14.0 numpy==2.5.5)
  modèles  : $MODEL_DIR (hors dépôt, jamais bundlés)
EOF

if [ "$MODE" = "dry-run" ]; then
  cat <<EOF
Commandes qui seraient exécutées après accord :
  mkdir -p "$MODEL_DIR"
  gh release download model-files-v1.0 --repo thewh1teagle/kokoro-onnx \\
    --pattern 'kokoro-v1.0.onnx' --pattern 'voices-v1.0.bin' --dir <tmp>
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install kokoro-onnx==0.6.1 onnxruntime==1.32.0 \\
    espeakng-loader==0.2.4 phonemizer==3.6.0 soundfile==0.14.0 numpy==2.5.5
  sha256sum "$MODEL_DIR/kokoro-v1.0.onnx" "$MODEL_DIR/voices-v1.0.bin"
Dry-run : rien n'a été téléchargé ni créé.
EOF
  exit 0
fi

if [ "$MODE" != "accord" ]; then
  echo "Refus : aucun téléchargement sans accord explicite." >&2
  echo "Relancer avec --accord-telechargement-337-mio après accord de Nlox," >&2
  echo "ou --dry-run pour voir le plan. Rien n'a été téléchargé ni créé." >&2
  exit 3
fi

command -v gh >/dev/null 2>&1 || {
  echo "gh introuvable : installer GitHub CLI, ou télécharger les 2 mêmes" >&2
  echo "fichiers depuis la page de la release model-files-v1.0 du dépôt" >&2
  echo "thewh1teagle/kokoro-onnx vers $MODEL_DIR, puis relancer." >&2
  exit 1
}

# ~337 Mio de poids + venv pip : exiger 1 Gio libre sur la destination.
PARENT="$(dirname "$DEST")"
while [ ! -d "$PARENT" ]; do PARENT="$(dirname "$PARENT")"; done
AVAIL_KIB="$(df -Pk "$PARENT" | awk 'NR==2 {print $4}')"
if [ "$AVAIL_KIB" -lt 1048576 ]; then
  echo "refus : moins de 1 Gio libre sur $PARENT ($AVAIL_KIB Kio)" >&2
  exit 1
fi

mkdir -p "$MODEL_DIR"
if [ -s "$MODEL_DIR/kokoro-v1.0.onnx" ] && [ -s "$MODEL_DIR/voices-v1.0.bin" ]; then
  echo "Poids déjà présents, téléchargement sauté (SHA-256 relevés ci-dessous)."
else
  # Téléchargement en dossier temporaire puis déplacement : un fichier
  # partiel ne doit jamais passer pour provisionné (kokoro-env.sh).
  TMP_DL="$(mktemp -d "$DEST/.kokoro-dl.XXXXXX")"
  trap 'rm -rf "$TMP_DL"' EXIT INT TERM
  gh release download model-files-v1.0 --repo thewh1teagle/kokoro-onnx \
    --pattern 'kokoro-v1.0.onnx' --pattern 'voices-v1.0.bin' \
    --dir "$TMP_DL"
  [ -s "$TMP_DL/kokoro-v1.0.onnx" ] && [ -s "$TMP_DL/voices-v1.0.bin" ] || {
    echo "téléchargement incomplet : fichiers absents ou vides" >&2; exit 1; }
  mv "$TMP_DL/kokoro-v1.0.onnx" "$MODEL_DIR/kokoro-v1.0.onnx"
  mv "$TMP_DL/voices-v1.0.bin" "$MODEL_DIR/voices-v1.0.bin"
  rm -rf "$TMP_DL"
  trap - EXIT INT TERM
fi

[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install \
  kokoro-onnx==0.6.1 onnxruntime==1.32.0 espeakng-loader==0.2.4 \
  phonemizer==3.6.0 soundfile==0.14.0 numpy==2.5.5

ls -lh "$MODEL_DIR/kokoro-v1.0.onnx" "$MODEL_DIR/voices-v1.0.bin"
sha256sum "$MODEL_DIR/kokoro-v1.0.onnx" "$MODEL_DIR/voices-v1.0.bin"
echo "Consigner tailles + SHA-256 ci-dessus dans docs/licence/modeles.md §2.5."

YOURCUT_KOKORO_MODEL_DIR="$MODEL_DIR" "$VENV/bin/python" - <<'PY'
import os
from kokoro_onnx import Kokoro

model_dir = os.environ["YOURCUT_KOKORO_MODEL_DIR"]
kokoro = Kokoro(
    os.path.join(model_dir, "kokoro-v1.0.onnx"),
    os.path.join(model_dir, "voices-v1.0.bin"),
)
voices = set(kokoro.get_voices())
expected = {"ff_siwis", "af_heart", "am_michael", "am_adam"}
missing = expected - voices
if missing:
    raise SystemExit(f"voix du catalogue absentes des poids : {sorted(missing)}")
print(f"voix présentes : {sorted(expected)} (total poids : {len(voices)})")
PY

cat <<EOF
Provisionné. Relancer le relais pour exposer la voix :
  scripts/yourcut-relay-start.sh
  (détection automatique via scripts/kokoro-env.sh ; équivalent manuel :
   export YOURCUT_KOKORO_PYTHON="$VENV/bin/python"
   export YOURCUT_KOKORO_MODEL_DIR="$MODEL_DIR")
Reste à prouver, pas fait ici : synthèse FR réelle voice_synthesize
(ff_siwis) relue + contre-épreuves (voix hors catalogue refusée,
env retirées -> engine_unavailable).
EOF
