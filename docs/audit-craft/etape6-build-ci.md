# Étape 6 — Audit build Rust Craft, CI, releases, installeurs

Méthode : skill root-cause-debugger. Problème de départ : « on ne peut pas
compiler YourCut (base Craft) sur la machine Muse ». Reproduction et
élimination d'hypothèses avant toute installation lourde. Aucun push,
aucune installation faite pendant cet audit.

## Reproduction (2026-12-21, machine Muse)

- `rustc --version` → `command not found` ; `cargo --version` → idem ;
  `rustup` absent.
- Présents : `gcc`, `cc`, `clang`. Disque : 94 Go libres. CPU : 4 cœurs.
  RAM : 7,8 Gio au total, presque saturée au moment du test (~260 Mio
  disponibles).
- Code source présent localement (clones d'audit) : filmcraft 64 Mo,
  effectcraft 68 Mo. soundcraft : clone incomplet au moment de l'audit
  (876 Ko, aucun commit) — à re-cloner avant son audit build.

## Hypothèses classées et éliminées

1. **Toolchain Rust absente** — CONFIRMÉE, cause racine immédiate.
   Les workspaces Craft exigent `edition = "2024"` et `rust-version =
   "1.95"` (Cargo.toml filmcraft et effectcraft) : il faut un rustc
   récent, pas celui d'une vieille distribution.
2. **Disque insuffisant** — éliminée : 94 Go libres, les sources font
   ~65 Mo par app.
3. **Linker/compilateur C absent** — éliminée : gcc et clang présents.
4. **RAM insuffisante pour un build complet** — probable en second
   rideau : filmcraft = 30 crates + 3 apps (filmcraft, filmcraft-cli,
   filmcraft-web) + xtask, 1 029 paquets dans Cargo.lock ; effectcraft
   = 30 crates + 3 apps, 987 paquets. Un `cargo build --workspace` en
   release sur 4 cœurs / 7,8 Gio risque l'OOM ou des heures de build.
   À traiter par builds ciblés (`-p filmcraft-cli`), `CARGO_BUILD_JOBS=2`,
   profil dev/check d'abord.
5. **Dépendances système GUI absentes** — probable pour l'app desktop :
   leur CI Linux installe pkg-config, libxkbcommon, libwayland, libx11,
   libxcb, libxcursor, libxrandr, libxi, libfontconfig, libfreetype,
   mesa-vulkan-drivers, libasound2, libvulkan1, et force
   `FILMCRAFT_REQUIRE_GPU=1`. La CLI headless évite l'essentiel.

## Ce que la CI Craft fait déjà (à réutiliser, pas réinventer)

- 16 workflows (filmcraft) / 18 (effectcraft) : ci, ci-macos,
  ci-windows, windows-arm64, freebsd, nix, nightly, nightly-sign,
  release, packaging-lint, sonarcloud, house-rules…
- La CI délègue à des workflows réutilisables partagés :
  `storytold/craft-common-actions/.github/workflows/gate.yml@main`
  (quality gates `cargo xtask ci`, timeout 120 min, cache, craft-fonts
  épinglé par commit) et `release.yml@main` pour les releases.
  Licence de craft-common-actions : non déclarée sur GitHub au
  2026-12-21 — à vérifier avant de copier son code ; l'appeler comme
  workflow réutilisable distant ou s'en inspirer est plus sûr.
- Release : déclenchée par branche `release`, dry-run nightly sur main
  (tous les builds sauf macOS, rien signé), publication du draft →
  images Flatpak OCI sur ghcr.io. Versions lues depuis Cargo.toml.
- `xtask` maison : commandes build, check, test, dist, packages,
  release, testkit.

## Releases et installeurs existants (prouvés)

FilmCraft v0.21.1 / EffectCraft v0.27.0 / SoundCraft v0.21.0 publient,
par app : Linux x86_64/aarch64/riscv64 (tar.gz, AppImage, .deb, .rpm,
.flatpak, .pkg.tar.zst), macOS (dmg universal/aarch64/x86_64), Windows
(msi + portable zip, x64 et arm64), FreeBSD, web (zip WebAssembly),
CLI séparée, SHA256SUMS signés. Le tar.gz Linux FilmCraft contient
`bin/filmcraft` + `bin/filmcraft-cli`, déjà prouvé fonctionnel en
headless sur la machine Muse (748 commandes, MCP stdio).

Signature : secrets Apple (certificat, notarisation), Azure/Windows
(certificat), clé Linux — ce sont des comptes/certificats payants de
l'équipe Craft. **YourCut ne les aura pas** : builds non signés +
SHA256SUMS, comme leur workflow `nightly-unsigned.yml`. Sur macOS/
Windows, l'utilisateur devra accepter un binaire non signé
(Gatekeeper/SmartScreen) tant qu'aucun certificat n'existe.

## Stratégie build gratuit recommandée

1. **GitHub Actions sur le dépôt public YourCut-ai** comme usine
   principale : runners standard gratuits pour les dépôts publics.
   Point de vigilance réel : le 2026-12-20, GitHub Actions refusait de
   démarrer sur le compte (paiements échoués ou limite de dépense,
   constaté sur Quantum Search). Première preuve à faire : un workflow
   minuscule de test sur YourCut-ai avant de promettre la CI.
2. **Réutiliser la structure Craft** : gate CI allégé (check + tests des
   crates touchées), release sur branche/tag, dry-run nightly, caches
   Cargo, matrice réduite au départ : Linux x86_64 d'abord, puis
   Windows/macOS quand le MVP est prouvé. Pas de FreeBSD/riscv64 au début.
3. **Local en secours ciblé** : installer rustup en profil minimal dans
   le workspace (pas système) le jour où il faut compiler, builder
   uniquement `-p filmcraft-cli` en dev, `CARGO_BUILD_JOBS=2`. Jamais de
   build workspace complet en release sur cette machine.
4. **Fallback zéro build** : les binaires officiels Craft (Apache-2.0)
   servent de moteur tant que le fork YourCut n'a pas ses propres
   releases ; c'est déjà prouvé pour FilmCraft.
5. **Installeurs YourCut** : tar.gz + AppImage Linux, zip portable
   Windows, dmg macOS non signé, web WebAssembly pour tablette/
   navigateur, SHA256SUMS systématiques. Signature seulement si un
   certificat gratuit/légal devient possible, jamais d'achat sans accord.

## Cause racine et correction

Cause racine du blocage local : toolchain Rust 1.95 absente, aggravée
par une RAM faible face à ~1 000 dépendances par app. Correction :
ne pas compiler en local par défaut — CI GitHub publique + binaires
officiels en fallback, build local ciblé CLI seulement quand nécessaire.
Preuve de non-régression à produire à l'étape suivante : workflow de
test Actions vert sur YourCut-ai, puis premier build CI de la CLI
YourCut avec artefact téléchargeable et SHA256 vérifié.
