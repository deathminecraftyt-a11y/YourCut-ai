#!/usr/bin/env bash
# check-craft-libs.sh — vérifie les revs craft-libs des 3 apps Craft importées.
# Lecture seule. Voir docs/craft-libs/README.md (tâche 41).
#
# Usage :
#   scripts/check-craft-libs.sh [--root DIR] [--strict-aligned] [--expect REV]
#
# Défaut : échec (1) si une app est incohérente en interne (plusieurs revs
# craft-libs dans ses Cargo.toml, ou Cargo.toml != Cargo.lock). La divergence
# entre apps est un avertissement (code 0) tant que l'alignement n'est pas fait.
# --strict-aligned : échec aussi si les 3 apps n'ont pas la même rev.
# --expect REV     : échec si une app n'est pas à REV.
# Code 2 : erreur d'usage ou fichier manquant.
set -u

ROOT=""
STRICT=0
EXPECT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --root) [ $# -ge 2 ] || { echo "ERREUR: --root sans argument" >&2; exit 2; }; ROOT="$2"; shift 2 ;;
    --strict-aligned) STRICT=1; shift ;;
    --expect) [ $# -ge 2 ] || { echo "ERREUR: --expect sans argument" >&2; exit 2; }; EXPECT="$2"; shift 2 ;;
    -h|--help) awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "$0"; exit 0 ;;
    *) echo "ERREUR: option inconnue: $1" >&2; exit 2 ;;
  esac
done
[ -n "$ROOT" ] || ROOT="$(cd "$(dirname "$0")/.." && pwd)"

APPS="filmcraft effectcraft soundcraft"
FAIL=0
ALL_REVS=""

# revs_of <repo> <fichiers...> : revs uniques déclarées (lignes non commentées)
# pour git = "https://github.com/storytold/<repo>[.git]" ... rev = "<hex>"
revs_of() {
  repo="$1"; shift
  grep -h "storytold/$repo" "$@" 2>/dev/null \
    | grep -v '^[[:space:]]*#' \
    | sed -n 's/.*rev[[:space:]]*=[[:space:]]*"\([0-9a-f]\{7,40\}\)".*/\1/p' \
    | sort -u
}
# lock_revs_of <repo> <Cargo.lock> : revs uniques dans les sources du lock
lock_revs_of() {
  grep -oE "storytold/$1(\.git)?\?rev=[0-9a-f]{7,40}#" "$2" \
    | sed 's/.*rev=//; s/#$//' | sort -u
}
count_lines() { if [ -z "$1" ]; then echo 0; else printf '%s\n' "$1" | wc -l | tr -d ' '; fi; }

printf '%-12s %-42s %-8s %-8s %s\n' "APP" "REV CRAFT-LIBS" "DECL." "LOCK" "EGUI / WINIT / CPAL (déclarées)"
for app in $APPS; do
  dir="$ROOT/craft/$app"
  lock="$dir/Cargo.lock"
  if [ ! -d "$dir" ] || [ ! -f "$lock" ]; then
    echo "ERREUR: $dir ou son Cargo.lock introuvable" >&2; exit 2
  fi
  # Tous les Cargo.toml de l'app (hors target/)
  tomls=$(find "$dir" -name Cargo.toml -not -path '*/target/*' | sort)
  [ -n "$tomls" ] || { echo "ERREUR: aucun Cargo.toml sous $dir" >&2; exit 2; }

  decl_revs=$(revs_of "craft-libs" $tomls)
  lock_revs=$(lock_revs_of "craft-libs" "$lock")
  decl_count=$(grep -h 'storytold/craft-libs' $tomls | grep -vc '^[[:space:]]*#')
  lock_count=$(grep -c 'source = "git+https://github.com/storytold/craft-libs?rev=' "$lock")
  egui=$(revs_of "egui" $tomls); winit=$(revs_of "winit" $tomls); cpal=$(revs_of "cpal" $tomls)

  printf '%-12s %-42s %-8s %-8s %s / %s / %s\n' "$app" \
    "$(printf '%s' "$decl_revs" | tr '\n' ' ')" "$decl_count" "$lock_count" \
    "$(printf '%s' "$egui" | cut -c1-12 | tr '\n' ',')" \
    "$(printf '%s' "$winit" | cut -c1-12 | tr '\n' ',')" \
    "$(printf '%s' "$cpal" | cut -c1-12 | tr '\n' ',')"

  if [ "$(count_lines "$decl_revs")" -ne 1 ]; then
    echo "ECHEC $app: $(count_lines "$decl_revs") revs craft-libs déclarées (attendu: 1)" >&2; FAIL=1
  fi
  if [ "$decl_revs" != "$lock_revs" ]; then
    echo "ECHEC $app: Cargo.toml ($decl_revs) != Cargo.lock ($lock_revs)" >&2; FAIL=1
  fi
  if [ -n "$EXPECT" ] && [ "$decl_revs" != "$EXPECT" ]; then
    echo "ECHEC $app: rev $decl_revs != rev attendue $EXPECT" >&2; FAIL=1
  fi
  ALL_REVS="$ALL_REVS
$decl_revs"
done

UNIQUE=$(printf '%s\n' "$ALL_REVS" | sed '/^$/d' | sort -u)
N=$(count_lines "$UNIQUE")
if [ "$N" -eq 1 ]; then
  echo "OK: les 3 apps sont alignées sur craft-libs $UNIQUE"
elif [ "$STRICT" -eq 1 ]; then
  echo "ECHEC: $N revs craft-libs distinctes entre apps (mode --strict-aligned)" >&2; FAIL=1
else
  echo "AVERTISSEMENT: $N revs craft-libs distinctes entre apps (alignement à faire, voir docs/craft-libs/README.md)"
fi

[ "$FAIL" -eq 0 ] && echo "OK: chaque app est cohérente en interne (Cargo.toml == Cargo.lock, 1 rev)"
exit "$FAIL"
