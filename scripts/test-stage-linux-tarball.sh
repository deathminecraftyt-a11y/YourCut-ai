#!/usr/bin/env bash
# Test du staging Linux avec de FAUX binaires (scripts shell).
# Prouve : renommage noms internes CI -> yourcut-*, vérification des
# SHA256SUMS d'artefacts, contenu (desktop/icônes/MIME/metainfo/licences),
# permissions, SHA256 interne + externe, déterminisme, et refus propres
# (manquant, hash corrompu, doublon, version invalide, non-ELF, écrasement).
# Ne prouve PAS : vrais binaires ELF, lancement GUI, installation réelle.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$ROOT/scripts/stage-linux-tarball.sh"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
ok() { PASS=$((PASS + 1)); echo "ok $PASS - $1"; }
fail() { echo "ÉCHEC test staging: $1" >&2; exit 1; }
assert_file() { [ -f "$1" ] || fail "fichier absent: $1"; }
assert_exec() { [ -x "$1" ] || fail "non exécutable: $1"; }

# Noms internes CI lus depuis identity.json (jamais codés en dur ici).
mapfile -t MODULES < <(python3 - "$ROOT/packaging/identity.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print(d["app_id"])
for m in d["modules"]:
    print("%s %s %s" % (m["binary"], m["cli"], m["ci_binary"]))
PY
)
APP_ID="${MODULES[0]}"

# --- Faux artefacts CI : un sous-dossier par artefact, comme download-artifact
ART="$TMP/artifacts"
for line in "${MODULES[@]:1}"; do
  read -r _binary _cli ci <<<"$line"
  mkdir -p "$ART/$ci-linux-x86_64"
  for name in "$ci" "$ci-cli"; do
    printf '#!/bin/sh\necho "faux binaire %s"\n' "$name" > "$ART/$ci-linux-x86_64/$name"
    chmod +x "$ART/$ci-linux-x86_64/$name"
  done
  ( cd "$ART/$ci-linux-x86_64" && sha256sum "$ci" "$ci-cli" > SHA256SUMS )
done

OUT="$TMP/out"
"$STAGE" --artifacts "$ART" --version 0.0.0-test --date 2026-12-21 --out "$OUT" > "$TMP/run1.log"
TARBALL="$OUT/yourcut-0.0.0-test-linux-x86_64.tar.gz"
assert_file "$TARBALL"; assert_file "$TARBALL.sha256"
ok "tarball + sidecar .sha256 produits"
( cd "$OUT" && sha256sum -c "yourcut-0.0.0-test-linux-x86_64.tar.gz.sha256" >/dev/null ) \
  || fail "sha256 externe incohérent"
ok "SHA256 externe vérifié"

mkdir -p "$TMP/extract"
tar -xzf "$TARBALL" -C "$TMP/extract"
PKG="$TMP/extract/yourcut-0.0.0-test-linux-x86_64"
for line in "${MODULES[@]:1}"; do
  read -r binary cli ci <<<"$line"
  assert_exec "$PKG/bin/$binary"; assert_exec "$PKG/libexec/yourcut/$cli"
  [ ! -e "$PKG/bin/$cli" ] || fail "CLI sur le PATH (bin/): $cli, helper privé exigé"
  [ ! -e "$PKG/bin/$ci" ] && [ ! -e "$PKG/bin/$ci-cli" ] \
    || fail "nom interne CI visible dans bin/: $ci"
done
ok "3 GUI dans bin/, 3 CLI helpers privés dans libexec/yourcut/, aucun nom interne"
[ "$("$PKG/libexec/yourcut/yourcut-montage-cli")" != "" ] || fail "faux CLI muet"
ok "faux CLI extrait exécutable"

assert_file "$PKG/share/applications/$APP_ID.desktop"
grep -q "^Exec=yourcut-montage" "$PKG/share/applications/$APP_ID.desktop" || fail "desktop Exec"
assert_file "$PKG/share/icons/hicolor/scalable/apps/$APP_ID.svg"
for size in 48 128 256 512; do
  assert_file "$PKG/share/icons/hicolor/${size}x${size}/apps/$APP_ID.png"
done
assert_file "$PKG/share/mime/packages/$APP_ID.xml"
assert_file "$PKG/share/metainfo/$APP_ID.metainfo.xml"
grep -q 'version="0.0.0-test" date="2026-12-21"' "$PKG/share/metainfo/$APP_ID.metainfo.xml" \
  || fail "metainfo version/date non substituées"
ok "desktop, icônes SVG+PNG, MIME, metainfo substituée"

assert_file "$PKG/share/doc/yourcut/LICENSE"
assert_file "$PKG/share/doc/yourcut/NOTICE"
assert_file "$PKG/share/doc/yourcut/THIRD-PARTY.md"
# Hash/contenu des 3 fichiers racine : embarqués = dépôt, octet à octet
# (une version périmée de LICENSE/NOTICE ne doit plus passer).
for f in LICENSE NOTICE THIRD-PARTY.md; do
  [ -s "$PKG/share/doc/yourcut/$f" ] || fail "$f embarqué vide"
  cmp -s "$ROOT/$f" "$PKG/share/doc/yourcut/$f" \
    || fail "$f embarqué différent de la racine du dépôt"
done
ok "LICENSE + NOTICE + THIRD-PARTY.md embarqués identiques au dépôt (cmp)"
grep -qi 'alpha' "$PKG/share/metainfo/$APP_ID.metainfo.xml" \
  || fail "metainfo sans mention alpha"
if grep -q 'Montage vidéo complet' "$PKG/share/metainfo/$APP_ID.metainfo.xml"; then
  fail "metainfo surpromet (complet)"
fi
assert_file "$PKG/share/doc/yourcut/LICENSES/Apache-2.0.txt"
ls "$PKG/share/doc/yourcut/LICENSES/craft/"*NOTICE* >/dev/null \
  || fail "notices amont absentes de LICENSES/craft/"
# Arbre LICENSES/ complet : même comptage, même liste relative et même
# contenu fichier par fichier que le dépôt (un craft-libs manquant ou
# périmé doit faire échouer, pas seulement Apache-2.0.txt présent).
( cd "$ROOT/LICENSES" && find . -type f | sort ) > "$TMP/licenses-depot.txt"
( cd "$PKG/share/doc/yourcut/LICENSES" && find . -type f | sort ) \
  > "$TMP/licenses-embarque.txt"
n_depot="$(wc -l < "$TMP/licenses-depot.txt" | tr -d ' ')"
n_embarque="$(wc -l < "$TMP/licenses-embarque.txt" | tr -d ' ')"
[ "$n_embarque" = "$n_depot" ] \
  || fail "LICENSES/: $n_embarque fichiers embarqués, $n_depot dans le dépôt"
diff -u "$TMP/licenses-depot.txt" "$TMP/licenses-embarque.txt" >/dev/null \
  || fail "liste des fichiers LICENSES/ embarqués différente du dépôt"
while IFS= read -r rel; do
  cmp -s "$ROOT/LICENSES/$rel" "$PKG/share/doc/yourcut/LICENSES/$rel" \
    || fail "LICENSES/$rel embarqué différent du dépôt"
done < "$TMP/licenses-depot.txt"
craft_libs="$(ls "$PKG/share/doc/yourcut/LICENSES/craft/"craft-libs-* | wc -l | tr -d ' ')"
[ "$craft_libs" = 9 ] \
  || fail "notices craft-libs: $craft_libs documents embarqués, 9 attendus"
ok "arbre LICENSES/ complet ($n_embarque/$n_depot fichiers, contenu cmp, 9 craft-libs)"
assert_file "$PKG/README.txt"; assert_file "$PKG/VERSION"
ok "licences + THIRD-PARTY + notices amont + README + VERSION inclus, metainfo alpha"

( cd "$PKG" && sha256sum -c SHA256SUMS >/dev/null ) || fail "SHA256SUMS interne incohérent"
ok "SHA256SUMS interne vérifié ($(wc -l < "$PKG/SHA256SUMS") fichiers)"

# Déterminisme : même entrée + même date => tarball identique octet à octet.
OUT2="$TMP/out2"
"$STAGE" --artifacts "$ART" --version 0.0.0-test --date 2026-12-21 --out "$OUT2" >/dev/null
cmp "$TARBALL" "$OUT2/yourcut-0.0.0-test-linux-x86_64.tar.gz" || fail "tarball non déterministe"
ok "déterminisme (2 runs identiques)"

# Entrée déjà renommée à plat (future CI) acceptée.
FLAT="$TMP/flat"; mkdir -p "$FLAT"
for line in "${MODULES[@]:1}"; do
  read -r binary cli _ci <<<"$line"
  for name in "$binary" "$cli"; do
    printf '#!/bin/sh\necho faux %s\n' "$name" > "$FLAT/$name"; chmod +x "$FLAT/$name"
  done
done
( cd "$FLAT" && sha256sum yourcut-* > SHA256SUMS )
"$STAGE" --artifacts "$FLAT" --version 0.0.0-test --date 2026-12-21 --out "$TMP/out3" >/dev/null
assert_file "$TMP/out3/yourcut-0.0.0-test-linux-x86_64.tar.gz"
ok "artefacts déjà renommés à plat acceptés"

# --- Refus propres : aucun tarball partiel ----------------------------------
expect_fail() { # $1 = libellé, reste = commande
  local label="$1"; shift
  if "$@" >"$TMP/neg.log" 2>&1; then fail "$label: aurait dû échouer"; fi
  ok "refus: $label"
}
MISSING="$TMP/missing"; cp -R "$ART" "$MISSING"
read -r _b _c first_ci <<<"${MODULES[1]}"
rm "$MISSING/$first_ci-linux-x86_64/$first_ci-cli"
expect_fail "binaire manquant" \
  "$STAGE" --artifacts "$MISSING" --version 0.0.0-test --out "$TMP/out-missing"
[ ! -e "$TMP/out-missing/yourcut-0.0.0-test-linux-x86_64.tar.gz" ] \
  || fail "tarball partiel laissé après échec (manquant)"

CORRUPT="$TMP/corrupt"; cp -R "$ART" "$CORRUPT"
echo "altéré" >> "$CORRUPT/$first_ci-linux-x86_64/$first_ci"
expect_fail "SHA256 d'artefact corrompu" \
  "$STAGE" --artifacts "$CORRUPT" --version 0.0.0-test --out "$TMP/out-corrupt"

DUP="$TMP/dup"; cp -R "$ART" "$DUP"; mkdir -p "$DUP/autre"
cp "$ART/$first_ci-linux-x86_64/$first_ci" "$DUP/autre/$first_ci"
expect_fail "doublon ambigu" \
  "$STAGE" --artifacts "$DUP" --version 0.0.0-test --out "$TMP/out-dup"

expect_fail "version invalide (traversal)" \
  "$STAGE" --artifacts "$ART" --version "../evil" --out "$TMP/out-evil"
expect_fail "faux binaires rejetés par --require-elf" \
  "$STAGE" --artifacts "$ART" --version 0.0.0-test --out "$TMP/out-elf" --require-elf
expect_fail "écrasement sans --force" \
  "$STAGE" --artifacts "$ART" --version 0.0.0-test --date 2026-12-21 --out "$OUT"
expect_fail "dossier d'artefacts absent" \
  "$STAGE" --artifacts "$TMP/inexistant" --version 0.0.0-test --out "$TMP/out-none"

echo "OK test staging YourCut: $PASS assertions, faux binaires seulement (pas de preuve ELF/GUI)"
