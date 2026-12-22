#!/usr/bin/env bash
# YourCut AI by Quantum — bundle .app + DMG macOS NON SIGNÉ (test).
#
# Entrée : dossier de binaires CI (noms internes ci_binary de
# packaging/identity.json, ou déjà noms visibles yourcut-*), 3 GUI + 3 CLI.
# Sortie : <out>/yourcut-<version>-macos-<arch>-non-signe.dmg
#          + <out>/SHA256SUMS + <out>/NON-SIGNE.txt
#
# AUCUNE signature, AUCUNE notarisation : build de test uniquement.
# Gatekeeper bloquera le premier lancement (Réglages Système > Confidentialité et sécurité > Ouvrir quand même (macOS 15+)).
# Ne jamais présenter cet artefact comme une release publique.
#
# Usage :
#   packaging/macos/build-dmg.sh --artifacts DIR --version X.Y.Z \
#     [--arch arm64|x86_64] [--out DIR] [--force] [--require-macho]
#   packaging/macos/build-dmg.sh --artifacts DIR --version X.Y.Z --app-only
#     (construit seulement YourCut.app dans <out>, testable hors macOS ;
#      sans iconutil, pas d'icône .icns)
set -euo pipefail
umask 022

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ARTIFACTS="" VERSION="" ARCH="arm64" OUT="$ROOT/dist"
FORCE=0 REQUIRE_MACHO=0 APP_ONLY=0

die() { echo "ERREUR DMG YourCut: $*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --artifacts) ARTIFACTS="${2:?--artifacts exige un dossier}"; shift 2 ;;
    --version) VERSION="${2:?--version exige une valeur}"; shift 2 ;;
    --arch) ARCH="${2:?--arch exige une valeur}"; shift 2 ;;
    --out) OUT="${2:?--out exige un dossier}"; shift 2 ;;
    --force) FORCE=1; shift ;;
    --require-macho) REQUIRE_MACHO=1; shift ;;
    --app-only) APP_ONLY=1; shift ;;
    -h|--help) awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "$0"; exit 0 ;;
    *) die "option inconnue: $1 (voir --help)" ;;
  esac
done

[ -n "$ARTIFACTS" ] || die "--artifacts DIR est requis"
[ -d "$ARTIFACTS" ] || die "dossier d'artefacts introuvable: $ARTIFACTS"
case "$VERSION" in
  [0-9]*.[0-9]*.[0-9]*) ;;
  *) die "version invalide: '$VERSION' (X.Y.Z numérique requis, CFBundleShortVersionString)" ;;
esac
case "$VERSION" in *[!0-9.]*) die "version invalide: $VERSION" ;; esac
case "$ARCH" in arm64|x86_64) ;; *) die "arch non supportée: $ARCH (arm64|x86_64)" ;; esac
command -v python3 >/dev/null || die "python3 requis"

# Porte identité : ne jamais emballer un packaging incohérent.
python3 "$ROOT/packaging/validate.py" >/dev/null \
  || die "packaging/validate.py échoue, emballage annulé"

IDENTITY_TSV="$(python3 - "$ROOT/packaging/identity.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("product\t" + d["product"])
for m in d["modules"]:
    print("module\t%s\t%s\t%s" % (m["binary"], m["cli"], m["ci_binary"]))
PY
)"
PRODUCT="$(printf '%s\n' "$IDENTITY_TSV" | awk -F'\t' '$1=="product"{print $2}')"
[ -n "$PRODUCT" ] || die "identity.json illisible"

BUILD_SHA="${BUILD_SHA:-$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo inconnu)}"
case "$BUILD_SHA" in *[!0-9A-Za-z_-]*) BUILD_SHA="inconnu" ;; esac

mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
DMG="$OUT/yourcut-$VERSION-macos-$ARCH-non-signe.dmg"
if [ "$APP_ONLY" != 1 ] && [ -e "$DMG" ] && [ "$FORCE" != 1 ]; then
  die "$DMG existe déjà (--force pour écraser)"
fi
if [ "$APP_ONLY" = 1 ] && [ -e "$OUT/YourCut.app" ] && [ "$FORCE" != 1 ]; then
  die "$OUT/YourCut.app existe déjà (--force pour écraser)"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
APP="$TMP/YourCut.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Helpers" "$APP/Contents/Resources"

# --- Binaires : retrouver (interne CI ou visible), renommer, vérifier ------
stage_binary() { # $1 = nom visible, $2 = nom interne CI, $3 = MacOS (GUI) ou Helpers (CLI privé)
  local visible="$1" internal="$2" dest_dir="${3:-MacOS}" src="" magic
  if [ -e "$ARTIFACTS/$internal" ] && [ -e "$ARTIFACTS/$visible" ]; then
    die "ambigu: $internal et $visible présents tous les deux dans $ARTIFACTS"
  elif [ -e "$ARTIFACTS/$internal" ]; then src="$ARTIFACTS/$internal"
  elif [ -e "$ARTIFACTS/$visible" ]; then src="$ARTIFACTS/$visible"
  else die "binaire manquant: ni $internal ni $visible dans $ARTIFACTS"
  fi
  [ ! -L "$src" ] || die "binaire en lien symbolique refusé: $src"
  [ -s "$src" ] || die "binaire vide: $src"
  if [ "$REQUIRE_MACHO" = 1 ]; then
    magic="$(head -c 4 "$src" | od -An -tx1 | tr -d ' \n')"
    case "$magic" in
      feedfacf|cffaedfe|feedface|cefaedfe|cafebabe|bebafeca) ;;
      *) die "$src n'est pas un Mach-O (magic $magic, --require-macho)" ;;
    esac
  fi
  install -m 0755 "$src" "$APP/Contents/$dest_dir/$visible"
  echo "  $dest_dir/$visible  <- $(basename "$src")"
}

echo "Bundle $PRODUCT $VERSION macos-$ARCH (NON SIGNÉ) depuis $ARTIFACTS"
FIRST_GUI=""
while IFS="$(printf '\t')" read -r kind binary cli ci; do
  [ "$kind" = "module" ] || continue
  stage_binary "$binary" "$ci" MacOS
  # CLI = helper privé hors PATH (P0-2).
  stage_binary "$cli" "$ci-cli" Helpers
  [ -n "$FIRST_GUI" ] || FIRST_GUI="$binary"
done <<EOF
$IDENTITY_TSV
EOF
# CFBundleExecutable = YourCut (voir Info.plist.in) : copie du GUI principal.
install -m 0755 "$APP/Contents/MacOS/$FIRST_GUI" "$APP/Contents/MacOS/YourCut"
echo "  MacOS/YourCut  <- $FIRST_GUI (CFBundleExecutable)"

# --- Info.plist ---------------------------------------------------------------
PLIST_IN="$ROOT/packaging/macos/Info.plist.in"
[ -f "$PLIST_IN" ] || die "packaging/macos/Info.plist.in manquant"
sed -e "s/@VERSION@/$VERSION/g" -e "s/@SHORT_VERSION@/$VERSION/g" \
    -e "s/@BUILD_SHA@/$BUILD_SHA/g" "$PLIST_IN" > "$APP/Contents/Info.plist"
chmod 0644 "$APP/Contents/Info.plist"
if grep -q '@VERSION@\|@SHORT_VERSION@\|@BUILD_SHA@' "$APP/Contents/Info.plist"; then
  die "Info.plist: placeholder non substitué"
fi
if command -v plutil >/dev/null; then
  plutil -lint "$APP/Contents/Info.plist" >/dev/null || die "Info.plist invalide (plutil)"
fi

# --- Icône .icns depuis les PNG du dépôt --------------------------------------
# Grille macOS : ~10 % de marge transparente de chaque côté (artwork ~80 %
# du canevas) ; plein cadre, l'icône paraîtrait énorme dans le Dock.
# pad_icon.py (bibliothèque standard, pas de Pillow requis) réduit et centre.
pad_icon() { # $1 = taille source, $2 = destination
  local png="$ROOT/assets/logo/yourcut-logo-$1.png"
  [ -f "$png" ] || die "icône PNG manquante: assets/logo/yourcut-logo-$1.png"
  python3 "$ROOT/packaging/macos/pad_icon.py" "$png" "$2" --margin 0.10 \
    || die "pad_icon.py a échoué sur assets/logo/yourcut-logo-$1.png"
  chmod 0644 "$2"
}
if command -v iconutil >/dev/null; then
  ICONSET="$TMP/YourCut.iconset"
  mkdir -p "$ICONSET"
  for pair in "16 16x16" "32 16x16@2x" "32 32x32" "64 32x32@2x" \
              "128 128x128" "256 128x128@2x" "256 256x256" \
              "512 256x256@2x" "512 512x512" "1024 512x512@2x"; do
    set -- $pair
    # Tailles répétées (@2x) : ne padder qu'une fois par taille source.
    [ -f "$TMP/padded-$1.png" ] || pad_icon "$1" "$TMP/padded-$1.png"
    install -m 0644 "$TMP/padded-$1.png" "$ICONSET/icon_$2.png"
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/YourCut.icns"
  echo "  Resources/YourCut.icns (iconutil, marge 10 %)"
elif [ "$APP_ONLY" = 1 ]; then
  echo "AVERTISSEMENT: iconutil absent (hors macOS), .app de test sans .icns" >&2
  pad_icon 512 "$APP/Contents/Resources/YourCut.png"
else
  die "iconutil requis pour le DMG (lancer sur macOS, ou --app-only pour tester)"
fi

# --- Licences : jamais un binaire sans ses notices ----------------------------
for f in LICENSE NOTICE THIRD-PARTY.md; do
  [ -s "$ROOT/$f" ] || die "$f manquant ou vide à la racine"
  install -m 0644 "$ROOT/$f" "$APP/Contents/Resources/$f"
done
[ -d "$ROOT/LICENSES" ] || die "dossier LICENSES/ manquant"
if find "$ROOT/LICENSES" -type l | grep -q .; then die "lien symbolique dans LICENSES/ refusé"; fi
# FIFO/device/socket : cp -R pourrait bloquer ou emballer du non-texte.
if find "$ROOT/LICENSES" ! -type f ! -type d | grep -q .; then die "fichier spécial dans LICENSES/ refusé"; fi
cp -R "$ROOT/LICENSES" "$APP/Contents/Resources/LICENSES"
[ -s "$APP/Contents/Resources/LICENSES/Apache-2.0.txt" ] \
  || die "LICENSES/Apache-2.0.txt manquant dans le bundle"
# Arbre entier, pas un sous-ensemble : le comptage embarqué doit égaler
# le dépôt (42 fichiers au 2026-12-22, sous-dossiers inclus), sinon le
# DMG partirait avec des notices manquantes sans que rien ne le dise.
licences_depot="$(find "$ROOT/LICENSES" -type f | wc -l | tr -d ' ')"
licences_embarquees="$(find "$APP/Contents/Resources/LICENSES" -type f | wc -l | tr -d ' ')"
[ "$licences_embarquees" = "$licences_depot" ] && [ "$licences_depot" -gt 0 ] \
  || die "LICENSES/: $licences_embarquees fichiers embarqués, $licences_depot dans le dépôt"
echo "  Resources/LICENSES/ complet ($licences_embarquees/$licences_depot fichiers)"

# --- Avertissement non signé ----------------------------------------------------
write_unsigned_note() { # $1 = chemin du fichier à écrire
  cat > "$1" <<EOF
$PRODUCT $VERSION (macos-$ARCH) — BUILD DE TEST NON SIGNÉ

Cet artefact n'est ni signé ni notarisé par Apple. macOS Gatekeeper
bloquera le premier lancement : Réglages Système > Confidentialité et sécurité > Ouvrir quand même (macOS 15+),
puis confirmer. N'installez que si vous avez récupéré ce fichier depuis
le workflow GitHub Actions "Release test" du dépôt officiel et vérifié
son empreinte SHA256 (fichier SHA256SUMS fourni à côté du DMG).

Licences et notices : YourCut.app/Contents/Resources/
(LICENSE, NOTICE, THIRD-PARTY.md, LICENSES/).
Based on YourCut AI by Quantum, created by Nlox
https://github.com/deathminecraftyt-a11y/YourCut-ai
EOF
  chmod 0644 "$1"
}

if [ "$APP_ONLY" = 1 ]; then
  rm -rf "$OUT/YourCut.app"
  cp -R "$APP" "$OUT/YourCut.app"
  echo "OK .app de test (NON SIGNÉ, pas de DMG): $OUT/YourCut.app"
  exit 0
fi

command -v hdiutil >/dev/null || die "hdiutil requis pour le DMG (lancer sur macOS)"
DMG_ROOT="$TMP/dmg"
mkdir -p "$DMG_ROOT"
cp -R "$APP" "$DMG_ROOT/YourCut.app"
write_unsigned_note "$DMG_ROOT/LISEZ-MOI-NON-SIGNE.txt"
write_unsigned_note "$OUT/NON-SIGNE.txt"

rm -f "$DMG"
hdiutil create -volname "YourCut $VERSION" -srcfolder "$DMG_ROOT" \
  -ov -format UDZO "$DMG" >/dev/null
[ -s "$DMG" ] || die "hdiutil n'a pas produit $DMG"

# --- SHA256 : empreinte du DMG, vérifiée immédiatement -------------------------
sha256_of() { # $1 = fichier ; imprime l'empreinte hexadécimale
  if command -v sha256sum >/dev/null; then sha256sum "$1" | awk '{print $1}'
  else shasum -a 256 "$1" | awk '{print $1}'; fi
}
printf '%s  %s\n' "$(sha256_of "$DMG")" "$(basename "$DMG")" > "$OUT/SHA256SUMS"
chmod 0644 "$OUT/SHA256SUMS"
if command -v sha256sum >/dev/null; then
  (cd "$OUT" && sha256sum -c SHA256SUMS >/dev/null) || die "SHA256SUMS ne se vérifie pas"
else
  (cd "$OUT" && shasum -a 256 -c SHA256SUMS >/dev/null) || die "SHA256SUMS ne se vérifie pas"
fi

echo "OK DMG NON SIGNÉ: $DMG"
echo "OK SHA256: $(awk '{print $1}' "$OUT/SHA256SUMS")  ($OUT/SHA256SUMS, vérifié)"
echo "Rappel: ni signature ni notarisation — Gatekeeper bloquera le 1er lancement."
