#!/usr/bin/env bash
# YourCut AI by Quantum — export Shorts phase 0, rejouable.
# Règle : aucun export final sans voix présente et placée dans le projet.
# Rien n'est publié par ce script.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CLI="${FILMCRAFT_CLI:-$ROOT/.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/filmcraft-cli}"
PROJET="${SHORTS_PROJET:-$ROOT/.cache/shorts-phase0/yourcut-shorts-phase0.fcproj}"
VOIX="${SHORTS_VOIX:-}"   # fichier voix généré (tâche 13), placé A1 dans le projet
OUT="${SHORTS_OUT:-$ROOT/.cache/shorts-phase0/out/yourcut-shorts-phase0.mp4}"

if [ -z "$VOIX" ] || [ ! -s "$VOIX" ]; then
  echo "ETAT EXACT: voix absente (SHORTS_VOIX='${VOIX:-non défini}')." >&2
  echo "Export final NON lancé. Générer la voix (tâche 13 Kokoro)," >&2
  echo "la placer en A1 + ducking, puis relancer avec SHORTS_VOIX=<fichier>." >&2
  exit 3
fi
[ -x "$CLI" ] || { echo "CLI introuvable: $CLI" >&2; exit 4; }
[ -s "$PROJET" ] || { echo "Projet introuvable: $PROJET" >&2; exit 4; }
mkdir -p "$(dirname "$OUT")"
JSONL="$(mktemp)"; trap 'rm -f "$JSONL"' EXIT
printf '{"id":"file.exportMedia","params":{"path":"%s","format":"h264","width":1080,"height":1920,"fps":30,"bitrateKbps":12000,"bitrateMode":"vbr1Pass","h264Profile":"high","audio":true,"burnCaptions":true,"loudnessLufs":-14,"range":"entire","wait":true}}\n' "$OUT" > "$JSONL"
"$CLI" --project "$PROJET" run "$JSONL"
[ -s "$OUT" ] || { echo "Export sans fichier de sortie: $OUT" >&2; exit 5; }
echo "Export terminé: $OUT"
sha256sum "$OUT"
"$(dirname "$0")/qa-shorts.sh" "$OUT"
