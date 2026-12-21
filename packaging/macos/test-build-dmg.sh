#!/usr/bin/env bash
# Test du staging .app macOS avec de faux binaires (hors macOS possible).
# Ne prouve ni Mach-O, ni DMG, ni lancement GUI : seulement la structure
# du bundle, la substitution du plist, les licences et les refus.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
ok() { PASS=$((PASS + 1)); echo "ok $PASS - $1"; }
fail() { echo "ÉCHEC test DMG YourCut: $1" >&2; exit 1; }

# Faux binaires aux noms internes CI, lus depuis identity.json.
mkdir -p "$TMP/artifacts" "$TMP/out"
python3 - "$ROOT/packaging/identity.json" "$TMP/artifacts" <<'PY'
import json, os, sys
d = json.load(open(sys.argv[1]))
for m in d["modules"]:
    for name in (m["ci_binary"], m["ci_binary"] + "-cli"):
        p = os.path.join(sys.argv[2], name)
        open(p, "w").write("#!/bin/sh\necho faux binaire de test\n")
        os.chmod(p, 0o755)
PY

bash "$ROOT/packaging/macos/build-dmg.sh" --artifacts "$TMP/artifacts" \
  --version 0.1.0 --arch arm64 --out "$TMP/out" --app-only >/dev/null
APP="$TMP/out/YourCut.app"
[ -d "$APP/Contents/MacOS" ] && [ -d "$APP/Contents/Resources" ] \
  || fail "structure Contents/ absente"
ok "structure YourCut.app/Contents"

for exe in YourCut yourcut-montage yourcut-montage-cli yourcut-effets \
           yourcut-effets-cli yourcut-audio yourcut-audio-cli; do
  [ -x "$APP/Contents/MacOS/$exe" ] || fail "exécutable manquant ou non +x: $exe"
done
ok "7 exécutables renommés en noms visibles (dont CFBundleExecutable)"

grep -q '<string>0.1.0</string>' "$APP/Contents/Info.plist" \
  || fail "version absente du Info.plist"
if grep -q '@VERSION@\|@SHORT_VERSION@\|@BUILD_SHA@' "$APP/Contents/Info.plist"; then
  fail "placeholder restant dans Info.plist"
fi
python3 - "$APP/Contents/Info.plist" <<'PY'
import plistlib, sys
d = plistlib.load(open(sys.argv[1], "rb"))
assert d["CFBundleExecutable"] == "YourCut", d["CFBundleExecutable"]
assert d["CFBundleShortVersionString"] == "0.1.0"
PY
ok "Info.plist substitué et lisible (plistlib)"

[ -s "$APP/Contents/Resources/LICENSE" ] && [ -s "$APP/Contents/Resources/NOTICE" ] \
  && [ -s "$APP/Contents/Resources/LICENSES/Apache-2.0.txt" ] \
  || fail "licences absentes de Resources/"
ok "LICENSE + NOTICE + LICENSES/ dans Resources/"

# Refus : binaire manquant.
mkdir -p "$TMP/partiel" "$TMP/out2"
cp "$TMP/artifacts/"* "$TMP/partiel/"
rm "$TMP/partiel/"*-cli
if bash "$ROOT/packaging/macos/build-dmg.sh" --artifacts "$TMP/partiel" \
     --version 0.1.0 --out "$TMP/out2" --app-only >/dev/null 2>&1; then
  fail "binaire manquant accepté"
fi
[ ! -e "$TMP/out2/YourCut.app" ] || fail ".app partiel laissé après refus"
ok "refus: binaire manquant, aucun .app partiel"

# Refus : version non numérique (plist) et faux binaire sous --require-macho.
if bash "$ROOT/packaging/macos/build-dmg.sh" --artifacts "$TMP/artifacts" \
     --version 0.1.0-test --out "$TMP/out2" --app-only >/dev/null 2>&1; then
  fail "version non numérique acceptée"
fi
ok "refus: version non numérique"
if bash "$ROOT/packaging/macos/build-dmg.sh" --artifacts "$TMP/artifacts" \
     --version 0.1.0 --out "$TMP/out2" --app-only --require-macho >/dev/null 2>&1; then
  fail "faux binaire accepté sous --require-macho"
fi
ok "refus: faux binaires rejetés par --require-macho"

# Refus : écrasement sans --force.
if bash "$ROOT/packaging/macos/build-dmg.sh" --artifacts "$TMP/artifacts" \
     --version 0.1.0 --out "$TMP/out" --app-only >/dev/null 2>&1; then
  fail "écrasement sans --force accepté"
fi
ok "refus: écrasement sans --force"

echo "OK test staging macOS YourCut: $PASS assertions, faux binaires seulement (pas de preuve Mach-O/DMG/GUI)"
