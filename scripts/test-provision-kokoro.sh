#!/bin/sh
# Tests du provisionnement Kokoro SANS téléchargement : dry-run, refus
# sans accord, destination dans le dépôt refusée, détection env
# fail-closed. Aucun poids réel n'est créé (fichiers factices en /tmp
# pour la seule détection de présence).
set -eu

REPO="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT INT TERM
N=0
ok() { N=$((N + 1)); echo "ok $N - $1"; }

for s in provision-kokoro.sh kokoro-env.sh yourcut-relay-start.sh; do
  sh -n "$REPO/scripts/$s"
done
ok "syntaxe sh des 3 scripts"

OUT="$("$REPO/scripts/provision-kokoro.sh" --dry-run --dest "$TMP/dest")"
[ ! -e "$TMP/dest" ] || { echo "dry-run a créé la destination" >&2; exit 1; }
echo "$OUT" | grep -q "model-files-v1.0" || { echo "tag absent du plan" >&2; exit 1; }
echo "$OUT" | grep -q "kokoro-v1.0.onnx" || { echo "poids absent du plan" >&2; exit 1; }
echo "$OUT" | grep -q "kokoro-onnx==0.6.1" || { echo "versions non épinglées" >&2; exit 1; }
ok "dry-run : plan complet, rien créé, rien téléchargé"

set +e
"$REPO/scripts/provision-kokoro.sh" --dest "$TMP/dest" >/dev/null 2>&1
CODE=$?
set -e
[ "$CODE" -eq 3 ] || { echo "sans accord : code $CODE != 3" >&2; exit 1; }
[ ! -e "$TMP/dest" ] || { echo "refus sans accord a créé la destination" >&2; exit 1; }
ok "sans accord explicite : refus code 3, rien créé"

set +e
"$REPO/scripts/provision-kokoro.sh" --accord-telechargement-337-mio \
  --dest "$REPO/kokoro-dest-test" >/dev/null 2>&1
CODE=$?
set -e
[ "$CODE" -ne 0 ] || { echo "destination dans le dépôt acceptée" >&2; exit 1; }
[ ! -e "$REPO/kokoro-dest-test" ] || { echo "dossier créé dans le dépôt" >&2; exit 1; }
ok "destination dans le dépôt refusée avant tout téléchargement"

# Détection env : rien de provisionné -> aucune variable posée.
(
  unset YOURCUT_KOKORO_PYTHON YOURCUT_KOKORO_MODEL_DIR
  YOURCUT_KOKORO_HOME="$TMP/vide"
  export YOURCUT_KOKORO_HOME
  . "$REPO/scripts/kokoro-env.sh"
  [ -z "${YOURCUT_KOKORO_PYTHON:-}" ] && [ -z "${YOURCUT_KOKORO_MODEL_DIR:-}" ]
) || { echo "env posées sans provisionnement" >&2; exit 1; }
ok "kokoro-env sans poids : fail-closed, aucune env"

# Détection env : installation factice complète -> env exportées.
mkdir -p "$TMP/home/venv-kokoro/bin" "$TMP/home/kokoro"
printf '#!/bin/sh\n' > "$TMP/home/venv-kokoro/bin/python"
chmod +x "$TMP/home/venv-kokoro/bin/python"
printf 'factice\n' > "$TMP/home/kokoro/kokoro-v1.0.onnx"
printf 'factice\n' > "$TMP/home/kokoro/voices-v1.0.bin"
(
  unset YOURCUT_KOKORO_PYTHON YOURCUT_KOKORO_MODEL_DIR
  YOURCUT_KOKORO_HOME="$TMP/home"
  export YOURCUT_KOKORO_HOME
  . "$REPO/scripts/kokoro-env.sh"
  [ "$YOURCUT_KOKORO_PYTHON" = "$TMP/home/venv-kokoro/bin/python" ]
  [ "$YOURCUT_KOKORO_MODEL_DIR" = "$TMP/home/kokoro" ]
) || { echo "env non exportées malgré installation complète" >&2; exit 1; }
ok "kokoro-env provisionné : les 2 env exportées"

# Variables hôte déjà posées : respectées telles quelles.
(
  YOURCUT_KOKORO_PYTHON="/hote/python"
  YOURCUT_KOKORO_MODEL_DIR="/hote/modeles"
  YOURCUT_KOKORO_HOME="$TMP/home"
  export YOURCUT_KOKORO_PYTHON YOURCUT_KOKORO_MODEL_DIR YOURCUT_KOKORO_HOME
  . "$REPO/scripts/kokoro-env.sh"
  [ "$YOURCUT_KOKORO_PYTHON" = "/hote/python" ]
  [ "$YOURCUT_KOKORO_MODEL_DIR" = "/hote/modeles" ]
) || { echo "env hôte écrasées" >&2; exit 1; }
ok "kokoro-env : env hôte préexistantes respectées"

grep -q 'kokoro-env\.sh' "$REPO/scripts/yourcut-relay-start.sh" \
  || { echo "relais ne source pas kokoro-env.sh" >&2; exit 1; }
ok "yourcut-relay-start.sh source kokoro-env.sh"

echo "test-provision-kokoro : $N/$N OK (aucun téléchargement)"
