#!/bin/sh
# Lance le relais YourCut toujours actif en arrière-plan (machine
# sans systemd utilisateur ni cron, ex. VM Muse). Idempotent :
# le verrou du daemon refuse un deuxième relais. Voir
# docs/connexion/relais-toujours-actif.md.
set -eu
REPO="$(cd "$(dirname "$0")/.." && pwd)"
STATE="${YOURCUT_RELAY_STATE:-$HOME/.local/state/yourcut-relay}"
ROOT="${YOURCUT_RELAY_ROOT:-$HOME/workspace/yourcut-projects}"
mkdir -p "$STATE" "$ROOT"
cd "$REPO"
# Kokoro (voix) : exporte YOURCUT_KOKORO_PYTHON/_MODEL_DIR seulement si
# provisionné hors dépôt (scripts/provision-kokoro.sh, accord explicite
# de téléchargement requis). Sinon rien n'est posé et les outils voix
# restent engine_unavailable (fail-closed).
if [ -f "$REPO/scripts/kokoro-env.sh" ]; then
  . "$REPO/scripts/kokoro-env.sh"
fi
setsid nohup python3 -m yourcut.mcp.relay_daemon \
  --state-dir "$STATE" --root "$ROOT" \
  supervise --init-if-empty >> "$STATE/relay.log" 2>&1 < /dev/null &
echo "yourcut-relay superviseur lancé (pid $!, logs $STATE/relay.log)"
