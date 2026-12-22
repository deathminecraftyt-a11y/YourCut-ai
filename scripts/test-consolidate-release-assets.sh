#!/usr/bin/env bash
# Test de scripts/consolidate-release-assets.py avec de faux installeurs
# (ne prouve aucun binaire réel) : la collision historique — trois dist/
# portant chacun SHA256SUMS + NON-SIGNE.txt — doit produire UN seul
# SHA256SUMS consolidé vérifiable ; hash incohérent et collision de nom
# d'installeur doivent être refusés.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
fail() { echo "ÉCHEC test-consolidate: $*" >&2; exit 1; }

make_dist() { # $1=plateforme $2=nom installeur $3=contenu
  mkdir -p "$tmp/dist-$1"
  printf '%s' "$3" > "$tmp/dist-$1/$2"
  printf 'NON SIGNE %s\n' "$1" > "$tmp/dist-$1/NON-SIGNE.txt"
  (cd "$tmp/dist-$1" && sha256sum "$2" > SHA256SUMS)
}
make_dist linux yourcut-0.2.0-linux-x86_64.tar.gz "faux-tarball-linux"
make_dist windows yourcut-0.2.0-windows-x86_64-non-signe.msi "faux-msi"
make_dist macos yourcut-0.2.0-macos-arm64-non-signe.dmg "faux-dmg"

python3 scripts/consolidate-release-assets.py --out "$tmp/release" \
  --platform linux="$tmp/dist-linux" \
  --platform windows="$tmp/dist-windows" \
  --platform macos="$tmp/dist-macos" >/dev/null \
  || fail "consolidation nominale refusée"
[ "$(find "$tmp/release" -name SHA256SUMS | wc -l)" = 1 ] \
  || fail "SHA256SUMS non unique après consolidation"
for f in NON-SIGNE-linux.txt NON-SIGNE-windows.txt NON-SIGNE-macos.txt; do
  [ -f "$tmp/release/$f" ] || fail "$f absent (collision NON-SIGNE non résolue)"
done
[ ! -e "$tmp/release/NON-SIGNE.txt" ] || fail "NON-SIGNE.txt non renommé subsiste"
(cd "$tmp/release" && sha256sum -c SHA256SUMS >/dev/null) \
  || fail "SHA256SUMS consolidé ne se vérifie pas"
[ "$(wc -l < "$tmp/release/SHA256SUMS")" = 6 ] \
  || fail "SHA256SUMS consolidé: 6 lignes attendues (3 installeurs + 3 notes)"
echo "ok: collision SHA256SUMS/NON-SIGNE résolue, consolidé vérifiable (6 lignes)"

# Hash de plateforme incohérent : refus.
printf 'altéré' >> "$tmp/dist-linux/yourcut-0.2.0-linux-x86_64.tar.gz"
if python3 scripts/consolidate-release-assets.py --out "$tmp/release2" \
     --platform linux="$tmp/dist-linux" 2>/dev/null; then
  fail "installeur altéré accepté malgré SHA256SUMS incohérent"
fi
echo "ok: installeur altéré refusé (hash recalculé != SHA256SUMS plateforme)"

# Collision de nom d'installeur entre plateformes : refus.
make_dist linux2 yourcut-0.2.0-linux-x86_64.tar.gz "autre-contenu"
printf '%s' "faux-tarball-linux" > "$tmp/dist-linux/yourcut-0.2.0-linux-x86_64.tar.gz"
(cd "$tmp/dist-linux" && sha256sum yourcut-0.2.0-linux-x86_64.tar.gz > SHA256SUMS)
if python3 scripts/consolidate-release-assets.py --out "$tmp/release3" \
     --platform linux="$tmp/dist-linux" \
     --platform linux2="$tmp/dist-linux2" 2>/dev/null; then
  fail "collision de nom d'installeur acceptée"
fi
echo "ok: collision de nom d'installeur refusée"
echo "OK test-consolidate-release-assets: nominal + 2 refus prouvés"
