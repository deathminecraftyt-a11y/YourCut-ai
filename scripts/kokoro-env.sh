# shellcheck shell=sh
# Détection d'un Kokoro déjà provisionné par l'hôte, hors dépôt.
#
# À sourcer (`. scripts/kokoro-env.sh`), par exemple depuis
# yourcut-relay-start.sh. Ne télécharge rien, n'installe rien, ne crée
# aucun dossier : exporte YOURCUT_KOKORO_PYTHON et
# YOURCUT_KOKORO_MODEL_DIR seulement si le python du venv durable ET
# les deux poids attendus par yourcut/engines/voice/catalog.py
# (kokoro-v1.0.onnx + voices-v1.0.bin, non vides) sont présents sous
# ${YOURCUT_KOKORO_HOME:-$HOME/workspace/yourcut-modeles}.
# Sinon les variables restent inchangées : les outils voix répondent
# engine_unavailable / write_not_available (fail-closed, aucun faux
# succès). Des variables déjà posées par l'hôte sont respectées ; seule
# la variable manquante est complétée depuis l'emplacement durable.
# Provisionnement : scripts/provision-kokoro.sh (accord explicite de
# téléchargement requis, ~337 Mio).
if [ -z "${YOURCUT_KOKORO_PYTHON:-}" ] || [ -z "${YOURCUT_KOKORO_MODEL_DIR:-}" ]; then
  _yc_kokoro_home="${YOURCUT_KOKORO_HOME:-$HOME/workspace/yourcut-modeles}"
  if [ -x "$_yc_kokoro_home/venv-kokoro/bin/python" ] \
    && [ -s "$_yc_kokoro_home/kokoro/kokoro-v1.0.onnx" ] \
    && [ -s "$_yc_kokoro_home/kokoro/voices-v1.0.bin" ]; then
    YOURCUT_KOKORO_PYTHON="${YOURCUT_KOKORO_PYTHON:-$_yc_kokoro_home/venv-kokoro/bin/python}"
    YOURCUT_KOKORO_MODEL_DIR="${YOURCUT_KOKORO_MODEL_DIR:-$_yc_kokoro_home/kokoro}"
    export YOURCUT_KOKORO_PYTHON YOURCUT_KOKORO_MODEL_DIR
  fi
  unset _yc_kokoro_home
fi
