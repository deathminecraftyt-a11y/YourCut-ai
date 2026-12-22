#!/usr/bin/env bash
# Test local du validateur de licences embarquées (faux artefacts, aucun
# binaire réel): bundle conforme accepté (dossier + tar.gz), fichier
# altéré / manquant / lien symbolique refusés.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fail() { echo "ÉCHEC test licences embarquées: $*" >&2; exit 1; }

make_bundle() {  # $1 = dossier cible (layout macOS Resources/)
  mkdir -p "$1/YourCut.app/Contents/Resources"
  cp LICENSE NOTICE THIRD-PARTY.md "$1/YourCut.app/Contents/Resources/"
  cp -R LICENSES "$1/YourCut.app/Contents/Resources/LICENSES"
}

make_bundle "$TMP/ok"
python3 scripts/validate-embedded-licenses.py "$TMP/ok" >/dev/null \
  || fail "bundle dossier conforme refusé"
tar -czf "$TMP/ok.tar.gz" -C "$TMP/ok" .
python3 scripts/validate-embedded-licenses.py "$TMP/ok.tar.gz" >/dev/null \
  || fail "bundle tar.gz conforme refusé"
echo "ok: bundle conforme accepté (dossier + tar.gz)"

make_bundle "$TMP/alt"
echo "altération" >> "$TMP/alt/YourCut.app/Contents/Resources/LICENSES/Apache-2.0.txt"
python3 scripts/validate-embedded-licenses.py "$TMP/alt" >/dev/null 2>&1 \
  && fail "LICENSES/Apache-2.0.txt altéré accepté"
echo "ok: fichier de licence altéré refusé (sha256)"

make_bundle "$TMP/manque"
rm "$TMP/manque/YourCut.app/Contents/Resources/LICENSES/OFL-Inter.txt"
python3 scripts/validate-embedded-licenses.py "$TMP/manque" >/dev/null 2>&1 \
  && fail "notice craft manquante acceptée"
echo "ok: fichier LICENSES/ manquant refusé"

make_bundle "$TMP/lien"
rm "$TMP/lien/YourCut.app/Contents/Resources/NOTICE"
ln -s "$ROOT/NOTICE" "$TMP/lien/YourCut.app/Contents/Resources/NOTICE"
python3 scripts/validate-embedded-licenses.py "$TMP/lien" >/dev/null 2>&1 \
  && fail "NOTICE en lien symbolique accepté"
echo "ok: lien symbolique refusé"

echo "OK test-validate-embedded-licenses: conforme accepté, altéré/manquant/lien refusés"
