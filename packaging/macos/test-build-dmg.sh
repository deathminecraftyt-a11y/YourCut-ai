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

for exe in YourCut yourcut-montage yourcut-effets yourcut-audio; do
  [ -x "$APP/Contents/MacOS/$exe" ] || fail "GUI manquant ou non +x: $exe"
done
for exe in yourcut-montage-cli yourcut-effets-cli yourcut-audio-cli; do
  [ -x "$APP/Contents/Helpers/$exe" ] || fail "CLI helper privé manquant: $exe"
  [ ! -e "$APP/Contents/MacOS/$exe" ] || fail "CLI dans Contents/MacOS (PATH): $exe"
done
ok "4 GUI dans Contents/MacOS, 3 CLI helpers privés dans Contents/Helpers"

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
copyright_text = d["NSHumanReadableCopyright"]
assert "Nlox" in copyright_text and "Quantum" in copyright_text, copyright_text
assert "Based on YourCut AI by Quantum, created by Nlox" in copyright_text, copyright_text
exported = [ext for uti in d["UTExportedTypeDeclarations"]
            for ext in uti["UTTypeTagSpecification"]["public.filename-extension"]]
assert exported == ["yourcut"], exported  # fcproj (amont, import-only) non exporté
PY
ok "Info.plist substitué et lisible (plistlib), copyright+crédit, fcproj non exporté"

[ -s "$APP/Contents/Resources/LICENSE" ] && [ -s "$APP/Contents/Resources/NOTICE" ] \
  && [ -s "$APP/Contents/Resources/THIRD-PARTY.md" ] \
  && [ -s "$APP/Contents/Resources/LICENSES/Apache-2.0.txt" ] \
  || fail "licences absentes de Resources/"
# Contenu des 3 fichiers racine : embarqués = dépôt, octet à octet
# (une version périmée de LICENSE/NOTICE ne doit plus passer).
for f in LICENSE NOTICE THIRD-PARTY.md; do
  cmp -s "$ROOT/$f" "$APP/Contents/Resources/$f" \
    || fail "$f embarqué différent de la racine du dépôt"
done
ok "LICENSE + NOTICE + THIRD-PARTY.md embarqués identiques au dépôt (cmp)"
# Arbre LICENSES/ complet : même comptage, même liste relative et même
# contenu fichier par fichier que le dépôt (un craft-libs manquant ou
# périmé doit faire échouer, pas seulement Apache-2.0.txt présent).
( cd "$ROOT/LICENSES" && find . -type f | sort ) > "$TMP/licenses-depot.txt"
( cd "$APP/Contents/Resources/LICENSES" && find . -type f | sort ) \
  > "$TMP/licenses-embarque.txt"
n_depot="$(wc -l < "$TMP/licenses-depot.txt" | tr -d ' ')"
n_embarque="$(wc -l < "$TMP/licenses-embarque.txt" | tr -d ' ')"
[ "$n_embarque" = "$n_depot" ] \
  || fail "LICENSES/: $n_embarque fichiers embarqués, $n_depot dans le dépôt"
diff -u "$TMP/licenses-depot.txt" "$TMP/licenses-embarque.txt" >/dev/null \
  || fail "liste des fichiers LICENSES/ embarqués différente du dépôt"
while IFS= read -r rel; do
  cmp -s "$ROOT/LICENSES/$rel" "$APP/Contents/Resources/LICENSES/$rel" \
    || fail "LICENSES/$rel embarqué différent du dépôt"
done < "$TMP/licenses-depot.txt"
craft_libs="$(ls "$APP/Contents/Resources/LICENSES/craft/"craft-libs-* | wc -l | tr -d ' ')"
[ "$craft_libs" = 9 ] \
  || fail "notices craft-libs: $craft_libs documents embarqués, 9 attendus"
ok "arbre LICENSES/ complet dans Resources/ ($n_embarque/$n_depot fichiers, contenu cmp, 9 craft-libs)"

# Icône : marge macOS 10 % (artwork ~80 %, bande transparente) prouvée sur
# le PNG 512 paddé, et icône présente dans Resources/ (.icns ou .png).
python3 "$ROOT/packaging/macos/pad_icon.py" \
  "$ROOT/assets/logo/yourcut-logo-512.png" "$TMP/padded-512.png" --margin 0.10
python3 - "$ROOT/packaging/macos" "$TMP/padded-512.png" \
  "$APP/Contents/Resources" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from pad_icon import decode_png
w, h, px = decode_png(Path(sys.argv[2]).read_bytes())
assert (w, h) == (512, 512), (w, h)
alpha = [px[i] for i in range(3, len(px), 4)]
m = int(512 * 0.09)  # bande de marge 9 % entièrement transparente
assert all(alpha[y * w + x] == 0 for y in range(h)
           for x in list(range(m)) + list(range(w - m, w))), "marge latérale"
assert all(alpha[y * w + x] == 0 for x in range(w)
           for y in list(range(m)) + list(range(h - m, h))), "marge verticale"
assert alpha[(h // 2) * w + w // 2] == 255, "centre opaque"
xs = [i % w for i, a in enumerate(alpha) if a]  # bbox artwork ~51..461
assert 45 <= min(xs) <= 57 and 455 <= max(xs) <= 467, (min(xs), max(xs))
res = Path(sys.argv[3])
assert (res / "YourCut.icns").is_file() or (res / "YourCut.png").is_file(), \
    "aucune icône dans Resources/"
PY
ok "icône macOS marge 10 % (512, bande transparente, centre opaque)"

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
