#!/usr/bin/env bash
# YourCut AI by Quantum — staging tarball Linux depuis les artefacts CI.
#
# Entrée : dossier d'artefacts CI téléchargés, soit à plat, soit un
# sous-dossier par artefact (structure actions/download-artifact), chaque
# binaire accompagné de son SHA256SUMS. Les binaires portent soit leur nom
# interne CI (ci_binary dans packaging/identity.json), soit déjà leur nom
# visible yourcut-* ; ils sont renommés en noms visibles dans le tarball.
#
# Sortie : <out>/yourcut-<version>-linux-<arch>.tar.gz + .sha256
# Contenu : bin/ (3 GUI, sur le PATH), libexec/yourcut/ (3 CLI helpers
# privés hors PATH, portes Craft brutes fermées), share/applications,
# share/icons/hicolor (SVG + PNG), share/mime, share/metainfo,
# share/doc/yourcut (LICENSE, NOTICE, THIRD-PARTY.md, LICENSES/), SHA256SUMS interne.
# Tar déterministe : tri, propriétaire 0, mtime figé, gzip -n.
#
# Usage :
#   scripts/stage-linux-tarball.sh --artifacts DIR --version X.Y.Z \
#     [--arch x86_64|aarch64] [--out DIR] [--date YYYY-MM-DD] [--force] \
#     [--allow-missing-sha256sums] [--require-elf]
# --require-elf exige un en-tête ELF 64 bits little-endian complet dont
# e_machine correspond à --arch (x86_64=62, aarch64=183) : un binaire
# d'une autre architecture n'est jamais étiqueté à tort.
# Aucune release n'est publiée par ce script : il produit un fichier local.
set -euo pipefail
umask 022

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ARTIFACTS="" VERSION="${VERSION:-}" ARCH="x86_64" OUT="$ROOT/dist"
DATE="" FORCE=0 ALLOW_MISSING_SUMS=0 REQUIRE_ELF=0

die() { echo "ERREUR staging YourCut: $*" >&2; exit 1; }
usage() { awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} {exit}' "$0"; }

while [ $# -gt 0 ]; do
  case "$1" in
    --artifacts) ARTIFACTS="${2:?--artifacts exige un dossier}"; shift 2 ;;
    --version) VERSION="${2:?--version exige une valeur}"; shift 2 ;;
    --arch) ARCH="${2:?--arch exige une valeur}"; shift 2 ;;
    --out) OUT="${2:?--out exige un dossier}"; shift 2 ;;
    --date) DATE="${2:?--date exige YYYY-MM-DD}"; shift 2 ;;
    --force) FORCE=1; shift ;;
    --allow-missing-sha256sums) ALLOW_MISSING_SUMS=1; shift ;;
    --require-elf) REQUIRE_ELF=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "option inconnue: $1 (voir --help)" ;;
  esac
done

[ -n "$ARTIFACTS" ] || die "--artifacts DIR est requis"
[ -d "$ARTIFACTS" ] || die "dossier d'artefacts introuvable: $ARTIFACTS"
[ -n "$VERSION" ] || die "--version X.Y.Z est requis (pas de version devinée)"
# Version sûre pour un nom de fichier : ni slash, ni .., ni espace,
# commence et finit par un alphanumérique (pas de « - » ou « 1.0. »).
case "$VERSION" in
  *[!0-9A-Za-z.+_-]*|.*|*..*|[!0-9A-Za-z]*|*[!0-9A-Za-z]) die "version invalide: $VERSION" ;;
esac
case "$ARCH" in x86_64|aarch64) ;; *) die "arch non supportée: $ARCH (x86_64|aarch64)" ;; esac

# Date/mtime déterministes : --date > SOURCE_DATE_EPOCH > aujourd'hui (UTC).
if [ -z "$DATE" ] && [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
  DATE="$(date -u -d "@$SOURCE_DATE_EPOCH" +%F)" || die "SOURCE_DATE_EPOCH invalide"
fi
[ -n "$DATE" ] || DATE="$(date -u +%F)"
case "$DATE" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) die "date invalide: $DATE" ;; esac
# Aller-retour calendaire : 2026-13-45 ou 2026-02-30 ne doivent jamais
# finir dans le metainfo, même si SOURCE_DATE_EPOCH fournit l'epoch.
[ "$(date -u -d "$DATE" +%F 2>/dev/null)" = "$DATE" ] || die "date calendaire invalide: $DATE"
EPOCH="${SOURCE_DATE_EPOCH:-$(date -u -d "$DATE" +%s 2>/dev/null)}" \
  || die "epoch indérivable de la date: $DATE"
case "$EPOCH" in *[!0-9]*) die "epoch invalide: $EPOCH" ;; esac

command -v python3 >/dev/null || die "python3 requis"
command -v sha256sum >/dev/null || die "sha256sum requis"
tar --version 2>/dev/null | grep -q "GNU tar" || die "GNU tar requis (déterminisme)"

# Porte identité : ne jamais emballer un packaging incohérent.
python3 "$ROOT/packaging/validate.py" >/dev/null || die "packaging/validate.py échoue, staging annulé"

# Identité = source unique des noms (visibles + internes CI).
IDENTITY_TSV="$(python3 - "$ROOT/packaging/identity.json" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
print("app_id\t" + d["app_id"])
print("icon\t" + d["icon"])
print("product\t" + d["product"])
for m in d["modules"]:
    print("module\t%s\t%s\t%s" % (m["binary"], m["cli"], m["ci_binary"]))
PY
)"
APP_ID="$(printf '%s\n' "$IDENTITY_TSV" | awk -F'\t' '$1=="app_id"{print $2}')"
ICON_REL="$(printf '%s\n' "$IDENTITY_TSV" | awk -F'\t' '$1=="icon"{print $2}')"
PRODUCT="$(printf '%s\n' "$IDENTITY_TSV" | awk -F'\t' '$1=="product"{print $2}')"
[ -n "$APP_ID" ] && [ -n "$ICON_REL" ] || die "identity.json illisible"

PKG="yourcut-$VERSION-linux-$ARCH"
mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
TARBALL="$OUT/$PKG.tar.gz"
# Sorties préexistantes : fichier régulier seulement, même avec --force.
# Un lien symbolique .sha256 serait suivi par la redirection (écriture
# dans sa cible) et un dossier avalerait le tarball temporaire via mv.
for out_file in "$TARBALL" "$TARBALL.sha256"; do
  if [ -L "$out_file" ] || { [ -e "$out_file" ] && [ ! -f "$out_file" ]; }; then
    die "sortie préexistante refusée (lien ou non-régulier): $out_file"
  fi
done
if { [ -e "$TARBALL" ] || [ -e "$TARBALL.sha256" ]; } && [ "$FORCE" != 1 ]; then
  die "$TARBALL existe déjà (--force pour écraser)"
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
STAGE="$TMP/$PKG"
mkdir -p "$STAGE/bin" "$STAGE/libexec/yourcut" "$STAGE/share/applications" "$STAGE/share/mime/packages" \
  "$STAGE/share/metainfo" "$STAGE/share/doc/yourcut" \
  "$STAGE/share/icons/hicolor/scalable/apps"

# --- Binaires : retrouver, vérifier SHA256SUMS d'artefact, renommer -------
find_one() { # $1 = nom cherché ; imprime le chemin unique ou rien ; échoue si doublon/lien
  local name="$1" hits count
  hits="$(find "$ARTIFACTS" \( -type f -o -type l \) -name "$name" | sort)"
  [ -n "$hits" ] || return 0
  count="$(printf '%s\n' "$hits" | wc -l)"
  [ "$count" = 1 ] || die "doublon ambigu pour $name: $(printf '%s' "$hits" | tr '\n' ' ')"
  [ ! -L "$hits" ] || die "binaire en lien symbolique refusé: $hits"
  printf '%s\n' "$hits"
}

verify_artifact_sum() { # $1 = chemin binaire, $2 = nom dans SHA256SUMS
  local path="$1" name="$2" sums expected actual
  sums="$(dirname "$path")/SHA256SUMS"
  if [ ! -f "$sums" ]; then
    [ "$ALLOW_MISSING_SUMS" = 1 ] || die "SHA256SUMS absent à côté de $path (--allow-missing-sha256sums pour passer outre)"
    echo "AVERTISSEMENT: SHA256SUMS absent pour $name" >&2; return 0
  fi
  # Entrées acceptées : « nom », « *nom » (binaire) et « ./nom »
  # (sha256sum ./filmcraft). Doublons contradictoires = ambigu, refusé.
  expected="$(awk -v n="$name" '
    { f = $2; sub(/\r$/, "", f); sub(/^\*/, "", f)
      while (substr(f, 1, 2) == "./") f = substr(f, 3)
      if (f == n) print tolower($1) }' "$sums" | sort -u)"
  [ -n "$expected" ] || die "$name absent de $sums"
  [ "$(printf '%s\n' "$expected" | wc -l)" = 1 ] \
    || die "$name en double avec des SHA256 différents dans $sums"
  case "$expected" in *[!0-9a-f]*|'') die "SHA256 malformé pour $name dans $sums" ;; esac
  [ "${#expected}" = 64 ] || die "SHA256 malformé pour $name dans $sums"
  actual="$(sha256sum "$path" | awk '{print $1}')"
  [ "$actual" = "$expected" ] || die "SHA256 incohérent pour $name (artefact corrompu ou remplacé)"
}

# En-tête ELF complet (20 octets min.) : magic, classe 64 bits,
# little-endian, et e_machine == architecture étiquetée du tarball.
verify_elf_arch() { # $1 = chemin, $2 = nom affiché
  local path="$1" name="$2" bytes want_machine
  case "$ARCH" in x86_64) want_machine=62 ;; aarch64) want_machine=183 ;; esac
  bytes="$(head -c 20 "$path" | od -An -tu1 | tr -s ' ' '\n' | grep -v '^$' || true)"
  # shellcheck disable=SC2086 # découpage voulu en octets
  set -- $bytes
  [ "$#" = 20 ] || die "$name: en-tête ELF tronqué ($# octets, --require-elf)"
  [ "$1" = 127 ] && [ "$2" = 69 ] && [ "$3" = 76 ] && [ "$4" = 70 ] \
    || die "$name n'est pas un ELF (--require-elf)"
  [ "$5" = 2 ] || die "$name: ELF non 64 bits (EI_CLASS=$5, --require-elf)"
  [ "$6" = 1 ] || die "$name: ELF non little-endian (EI_DATA=$6, --require-elf)"
  # e_machine : uint16 little-endian aux octets 19-20 (indexés 1).
  local machine=$(( ${19} + ${20} * 256 ))
  [ "$machine" = "$want_machine" ] \
    || die "$name: e_machine=$machine incompatible avec --arch $ARCH (attendu $want_machine)"
}

stage_binary() { # $1 = nom visible, $2 = nom interne CI, $3 = dossier relatif (bin ou libexec/yourcut)
  local visible="$1" internal="$2" dest_dir="${3:-bin}" src="" src_name=""
  local a b
  a="$(find_one "$internal")"; b="$(find_one "$visible")"
  if [ -n "$a" ] && [ -n "$b" ]; then
    die "ambigu: $internal et $visible présents tous les deux"
  elif [ -n "$a" ]; then src="$a"; src_name="$internal"
  elif [ -n "$b" ]; then src="$b"; src_name="$visible"
  else die "binaire manquant: ni $internal ni $visible sous $ARTIFACTS"
  fi
  [ -s "$src" ] || die "binaire vide: $src"
  verify_artifact_sum "$src" "$src_name"
  if [ "$REQUIRE_ELF" = 1 ]; then
    verify_elf_arch "$src" "$src_name"
  fi
  install -m 0755 "$src" "$STAGE/$dest_dir/$visible"
  echo "  $dest_dir/$visible  <- $src_name (SHA256 artefact vérifié)"
}

echo "Staging $PRODUCT $VERSION linux-$ARCH depuis $ARTIFACTS"
while IFS="$(printf '\t')" read -r kind binary cli ci; do
  [ "$kind" = "module" ] || continue
  stage_binary "$binary" "$ci" bin
  # CLI = helper privé hors PATH (P0-2), invoqué par chemin absolu seulement.
  stage_binary "$cli" "$ci-cli" libexec/yourcut
done <<EOF
$IDENTITY_TSV
EOF

# --- Desktop, MIME, AppStream, icônes --------------------------------------
LINUX="$ROOT/packaging/linux"
for f in "$APP_ID.desktop" "$APP_ID.mime.xml" "$APP_ID.metainfo.xml.in"; do
  [ -f "$LINUX/$f" ] || die "fichier packaging manquant: packaging/linux/$f"
done
install -m 0644 "$LINUX/$APP_ID.desktop" "$STAGE/share/applications/$APP_ID.desktop"
install -m 0644 "$LINUX/$APP_ID.mime.xml" "$STAGE/share/mime/packages/$APP_ID.xml"
sed -e "s/@VERSION@/$VERSION/g" -e "s/@DATE@/$DATE/g" \
  "$LINUX/$APP_ID.metainfo.xml.in" > "$STAGE/share/metainfo/$APP_ID.metainfo.xml"
chmod 0644 "$STAGE/share/metainfo/$APP_ID.metainfo.xml"
grep -q '@VERSION@\|@DATE@' "$STAGE/share/metainfo/$APP_ID.metainfo.xml" \
  && die "metainfo: placeholder non substitué"

[ -f "$ROOT/$ICON_REL" ] || die "icône SVG introuvable: $ICON_REL"
install -m 0644 "$ROOT/$ICON_REL" "$STAGE/share/icons/hicolor/scalable/apps/$APP_ID.svg"
icons=1
for size in 16 20 24 32 40 48 64 128 192 256 512 1024; do
  png="$ROOT/assets/logo/yourcut-logo-$size.png"
  if [ -f "$png" ]; then
    install -Dm 0644 "$png" "$STAGE/share/icons/hicolor/${size}x${size}/apps/$APP_ID.png"
    icons=$((icons + 1))
  fi
done
for size in 48 128 256 512; do
  [ -f "$STAGE/share/icons/hicolor/${size}x${size}/apps/$APP_ID.png" ] \
    || die "icône PNG ${size}x${size} manquante (assets/logo/)"
done
echo "  desktop + MIME + metainfo + $icons icônes"

# --- Licences : jamais un binaire sans ses notices --------------------------
for f in LICENSE NOTICE; do
  [ -s "$ROOT/$f" ] || die "$f manquant ou vide à la racine"
  install -m 0644 "$ROOT/$f" "$STAGE/share/doc/yourcut/$f"
done
[ -d "$ROOT/LICENSES" ] || die "dossier LICENSES/ manquant"
if find "$ROOT/LICENSES" -type l | grep -q .; then die "lien symbolique dans LICENSES/ refusé"; fi
# FIFO/device/socket : cp -R pourrait bloquer ou emballer du non-texte.
if find "$ROOT/LICENSES" ! -type f ! -type d | grep -q .; then die "fichier spécial dans LICENSES/ refusé"; fi
cp -R "$ROOT/LICENSES" "$STAGE/share/doc/yourcut/LICENSES"
[ -s "$ROOT/THIRD-PARTY.md" ] || die "THIRD-PARTY.md manquant"
cp "$ROOT/THIRD-PARTY.md" "$STAGE/share/doc/yourcut/THIRD-PARTY.md"
[ -s "$STAGE/share/doc/yourcut/LICENSES/Apache-2.0.txt" ] || die "LICENSES/Apache-2.0.txt manquant"
licences="$(find "$STAGE/share/doc/yourcut" -type f | wc -l)"
echo "  $licences fichiers de licence/notice"

# --- README d'installation + VERSION -----------------------------------------
cat > "$STAGE/README.txt" <<EOF
$PRODUCT $VERSION (linux-$ARCH)

Installation utilisateur (sans sudo) :
  mkdir -p ~/.local/bin ~/.local/libexec/yourcut ~/.local/share
  cp bin/yourcut-montage bin/yourcut-effets bin/yourcut-audio ~/.local/bin/
  cp libexec/yourcut/yourcut-*-cli ~/.local/libexec/yourcut/
  cp -R share/applications share/icons share/mime share/metainfo ~/.local/share/
  update-mime-database ~/.local/share/mime 2>/dev/null || true
  update-desktop-database ~/.local/share/applications 2>/dev/null || true
  gtk-update-icon-cache -q ~/.local/share/icons/hicolor 2>/dev/null || true
Vérifiez que ~/.local/bin est dans votre PATH, puis lancez : yourcut-montage
GUI : yourcut-montage, yourcut-effets, yourcut-audio.
Helpers privés (hors PATH, ne pas ajouter au PATH) : ~/.local/libexec/yourcut/yourcut-*-cli.
Licences et notices : share/doc/yourcut/ (LICENSE, NOTICE, THIRD-PARTY.md, LICENSES/).
Based on YourCut AI by Quantum, created by Nlox
https://github.com/deathminecraftyt-a11y/YourCut-ai
Intégrité : SHA256SUMS couvre chaque fichier de cette archive.
EOF
printf '%s\n' "$VERSION" > "$STAGE/VERSION"
chmod 0644 "$STAGE/README.txt" "$STAGE/VERSION"
find "$STAGE" -type d -exec chmod 0755 {} +
find "$STAGE/share" "$STAGE/README.txt" "$STAGE/VERSION" -type f -exec chmod 0644 {} +

# --- SHA256SUMS interne + tarball déterministe ------------------------------
( cd "$STAGE" && find . -type f ! -name SHA256SUMS -print0 | sort -z \
    | xargs -0 sha256sum > SHA256SUMS && sha256sum -c SHA256SUMS >/dev/null )
chmod 0644 "$STAGE/SHA256SUMS"
files="$(find "$STAGE" -type f | wc -l)"

TMP_TAR="$OUT/.$PKG.tar.gz.tmp.$$"
TMP_SUM="$OUT/.$PKG.tar.gz.sha256.tmp.$$"
trap 'rm -rf "$TMP"; rm -f "$TMP_TAR" "$TMP_SUM"' EXIT
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$EPOCH" \
  -cf - -C "$TMP" "$PKG" | gzip -n > "$TMP_TAR"
# Sidecar préparé avant publication : tarball et .sha256 arrivent par
# rename, jamais de redirection suivant un lien ou laissant un partiel.
( cd "$OUT" && sha256sum "$(basename "$TMP_TAR")" \
    | awk -v n="$PKG.tar.gz" '{print $1 "  " n}' > "$TMP_SUM" )
chmod 0644 "$TMP_TAR" "$TMP_SUM"
mv "$TMP_TAR" "$TARBALL"
mv "$TMP_SUM" "$TARBALL.sha256"
( cd "$OUT" && sha256sum -c "$PKG.tar.gz.sha256" >/dev/null ) \
  || die "SHA256 externe incohérent après publication locale"
trap 'rm -rf "$TMP"' EXIT

echo "OK tarball: $TARBALL"
echo "OK sha256 : $(awk '{print $1}' "$TARBALL.sha256")  ($TARBALL.sha256)"
echo "OK contenu: $files fichiers, 6 binaires renommés, licences incluses"
