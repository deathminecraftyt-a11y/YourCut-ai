#!/usr/bin/env bash
# Test du générateur de notes de pré-release (scripts/release-notes.py).
# Prouve : notes complètes sans placeholder, plateforme absente dite
# absente (jamais promise), refus propres (empreinte invalide, aucune
# plateforme, version/commit/run invalides, placeholder injecté),
# et --check qui rejette le modèle brut docs/release-test-notes.md
# (le défaut réel de la pré-release v0.1.0-test).
# Ne prouve PAS : installeurs fonctionnels, lancement GUI, publication.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
GEN="$ROOT/scripts/release-notes.py"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
PASS=0
ok() { PASS=$((PASS + 1)); echo "ok $PASS - $1"; }
fail() { echo "ÉCHEC test release-notes: $1" >&2; exit 1; }
assert_contains() { grep -qF "$2" "$1" || fail "$3 (absent: $2)"; }
assert_absent() { ! grep -qF "$2" "$1" || fail "$3 (présent à tort: $2)"; }
expect_refused() {
  local label="$1"; shift
  if "$@" >"$TMP/refused.out" 2>"$TMP/refused.err"; then
    fail "$label : aurait dû être refusé"
  fi
  ok "$label refusé proprement"
}

LINUX_SHA="99f7d0c352c2ce70ca298ebb49d5fd96acda8b950b981e5b35847de4a5889217"
MACOS_SHA="92fb07fd62d7cd750863d827eb84fc660c17d427c2ef00b6d86d572009ac868c"
WIN_SHA="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
# Empreinte réelle du MSI public v0.1.0-test (digest GitHub de l'asset,
# croisée avec le SHA256SUMS publié le 2026-12-21).
REAL_WIN_SHA="be6c185e02e17123b50148263d3bdbd9a154105942734a116ffb536211b8170e"
SHORTS_SHA="9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776"

# --- Cas réel v0.1.0-test : Linux + macOS + Shorts, Windows absent
"$GEN" --version 0.1.0-test \
  --linux-sha256 "$LINUX_SHA" --macos-sha256 "$MACOS_SHA" \
  --extra-asset "yourcut-shorts-phase0.mp4=$SHORTS_SHA" \
  --out "$TMP/notes.md" >/dev/null
assert_contains "$TMP/notes.md" "alpha de test, NON SIGNÉE" "titre alpha non signé"
assert_contains "$TMP/notes.md" "pas une version stable" "pas présenté comme stable"
assert_contains "$TMP/notes.md" "$LINUX_SHA  yourcut-0.1.0-linux-x86_64.tar.gz" "empreinte Linux réelle, asset en version numérique"
assert_contains "$TMP/notes.md" "$MACOS_SHA  yourcut-0.1.0-macos-arm64-non-signe.dmg" "empreinte macOS réelle"
assert_contains "$TMP/notes.md" "$SHORTS_SHA  yourcut-shorts-phase0.mp4" "asset supplémentaire"
assert_contains "$TMP/notes.md" "Windows x86_64** : **absent de cette pré-release" "Windows dit absent"
assert_absent "$TMP/notes.md" ".msi" "aucun MSI promis"
assert_contains "$TMP/notes.md" "Gatekeeper" "avertissement macOS présent"
assert_contains "$TMP/notes.md" "non vérifié" "lancement réel non inventé"
assert_contains "$TMP/notes.md" "non renseigné" "commit/run non inventés"
if grep -qE '<[^<>]*>' "$TMP/notes.md"; then fail "placeholder restant dans les notes générées"; fi
ok "notes v0.1.0-test complètes, honnêtes, sans placeholder"

"$GEN" --check "$TMP/notes.md" >/dev/null || fail "--check rejette les notes générées"
ok "--check accepte les notes générées"

# --- Cas réel complet v0.1.0-test : les 4 assets publics, SHA réels
# (digests GitHub = SHA256SUMS publié, vérifiés le 2026-12-22)
"$GEN" --version 0.1.0-test \
  --linux-sha256 "$LINUX_SHA" --macos-sha256 "$MACOS_SHA" \
  --windows-sha256 "$REAL_WIN_SHA" \
  --extra-asset "yourcut-shorts-phase0.mp4=$SHORTS_SHA" \
  --out "$TMP/notes-reelles.md" >/dev/null
assert_contains "$TMP/notes-reelles.md" "$REAL_WIN_SHA  yourcut-0.1.0-windows-x86_64-non-signe.msi" "empreinte MSI réelle appariée"
assert_contains "$TMP/notes-reelles.md" "SmartScreen" "avertissement Windows du MSI réel"
assert_absent "$TMP/notes-reelles.md" "absent de cette pré-release" "aucune plateforme absente, les 3 existent"
ok "notes réelles v0.1.0-test (3 plateformes + Shorts) sans placeholder"

# Les notes corrigées livrées dans le dépôt passent le même contrôle
"$GEN" --check "$ROOT/docs/release-notes-v0.1.0-test.md" >/dev/null \
  || fail "--check rejette docs/release-notes-v0.1.0-test.md"
ok "--check accepte les notes corrigées livrées (docs/release-notes-v0.1.0-test.md)"

# --- Trois plateformes + preuves complètes
"$GEN" --version 0.2.0 \
  --linux-sha256 "$LINUX_SHA" --windows-sha256 "$WIN_SHA" \
  --macos-sha256 "$MACOS_SHA" \
  --commit 4a5194953d71f648432ca5e51954725ccebdd8d7 \
  --run-url "https://github.com/deathminecraftyt-a11y/YourCut-ai/actions/runs/50747143939" \
  --launch-verified "Linux, poste de test, 2026-12-21" \
  --out "$TMP/notes3.md" >/dev/null
assert_contains "$TMP/notes3.md" "SmartScreen" "avertissement Windows présent"
assert_contains "$TMP/notes3.md" "yourcut-0.2.0-windows-x86_64-non-signe.msi" "MSI annoncé quand fourni"
assert_contains "$TMP/notes3.md" "Lancement réel vérifié : Linux, poste de test, 2026-12-21" "preuve de lancement reprise telle quelle"
assert_absent "$TMP/notes3.md" "absent de cette pré-release" "aucune absence quand tout est fourni"
ok "trois plateformes + preuves complètes"

# --- Refus propres
expect_refused "empreinte trop courte" \
  "$GEN" --version 0.1.0 --linux-sha256 abc123
expect_refused "aucune plateforme" \
  "$GEN" --version 0.1.0
expect_refused "version invalide" \
  "$GEN" --version "derniere" --linux-sha256 "$LINUX_SHA"
expect_refused "commit tronqué" \
  "$GEN" --version 0.1.0 --linux-sha256 "$LINUX_SHA" --commit ee6a4e8
expect_refused "run-url hors GitHub Actions" \
  "$GEN" --version 0.1.0 --linux-sha256 "$LINUX_SHA" --run-url "https://example.com/run/1"
expect_refused "placeholder injecté dans la preuve de lancement" \
  "$GEN" --version 0.1.0 --linux-sha256 "$LINUX_SHA" \
  --launch-verified "<plateforme + appareil + date>"
expect_refused "extra-asset sans empreinte valide" \
  "$GEN" --version 0.1.0 --linux-sha256 "$LINUX_SHA" \
  --extra-asset "yourcut-shorts-phase0.mp4=xyz"
expect_refused "extra-asset en double d'un asset plateforme" \
  "$GEN" --version 0.1.0-test --linux-sha256 "$LINUX_SHA" \
  --extra-asset "yourcut-0.1.0-linux-x86_64.tar.gz=$MACOS_SHA"

# --- --check rejette le modèle brut (défaut réel v0.1.0-test)
expect_refused "--check sur le modèle brut à placeholders" \
  "$GEN" --check "$ROOT/docs/release-test-notes.md"
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256 %s\n' \
  "$LINUX_SHA" > "$TMP/minimal.md"
"$GEN" --check "$TMP/minimal.md" >/dev/null || fail "--check rejette des notes minimales honnêtes"
ok "--check accepte des notes minimales honnêtes sans placeholder"

# --- --check refuse un MSI annoncé sans preuve ni avertissement Windows
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256\n%s  yourcut-0.1.0-linux-x86_64.tar.gz\nWindows : yourcut-0.1.0-windows-x86_64-non-signe.msi\n' \
  "$LINUX_SHA" > "$TMP/msi-sans-empreinte.md"
expect_refused "--check MSI sans empreinte appariée" \
  "$GEN" --check "$TMP/msi-sans-empreinte.md"
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256\n%s  yourcut-0.1.0-windows-x86_64-non-signe.msi\n' \
  "$WIN_SHA" > "$TMP/msi-sans-smartscreen.md"
expect_refused "--check MSI sans SmartScreen/Authenticode/Get-FileHash" \
  "$GEN" --check "$TMP/msi-sans-smartscreen.md"
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256, SmartScreen, pas de certificat Authenticode, Get-FileHash\n%s  yourcut-0.1.0-windows-x86_64-non-signe.msi\n' \
  "$WIN_SHA" > "$TMP/msi-honnete.md"
"$GEN" --check "$TMP/msi-honnete.md" >/dev/null || fail "--check rejette un MSI honnête complet"
ok "--check accepte un MSI non signé avec empreinte + SmartScreen + Get-FileHash"

# --- --check refuse placeholder textuel, asset extra sans SHA, doublons,
# --- et incohérence de version titre/assets
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256 TODO\n%s  yourcut-0.1.0-linux-x86_64.tar.gz\n' \
  "$LINUX_SHA" > "$TMP/todo.md"
expect_refused "--check placeholder textuel TODO" \
  "$GEN" --check "$TMP/todo.md"
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256\n%s  yourcut-0.1.0-linux-x86_64.tar.gz\nAsset : yourcut-shorts-phase0.mp4\n' \
  "$LINUX_SHA" > "$TMP/mp4-sans-sha.md"
expect_refused "--check mp4 annoncé sans empreinte appariée" \
  "$GEN" --check "$TMP/mp4-sans-sha.md"
printf '# Notes\n\nalpha non signé, pas une version stable, SHA256\n%s  yourcut-0.1.0-linux-x86_64.tar.gz\n%s  yourcut-0.1.0-macos-arm64-non-signe.dmg\nGatekeeper, notarisation\n' \
  "$LINUX_SHA" "$LINUX_SHA" > "$TMP/doublon-sha.md"
expect_refused "--check même empreinte pour deux assets" \
  "$GEN" --check "$TMP/doublon-sha.md"
printf '# YourCut AI by Quantum 0.2.0 — alpha de test, NON SIGNÉE\n\nalpha non signé, pas une version stable, SHA256\n%s  yourcut-0.1.0-linux-x86_64.tar.gz\n' \
  "$LINUX_SHA" > "$TMP/version-incoherente.md"
expect_refused "--check titre 0.2.0 avec asset 0.1.0" \
  "$GEN" --check "$TMP/version-incoherente.md"

echo "test-release-notes: $PASS contrôles OK"
