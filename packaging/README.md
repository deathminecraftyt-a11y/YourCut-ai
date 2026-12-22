# Packaging YourCut AI by Quantum

Identité unique dans `identity.json`, validée par `python3 packaging/validate.py`.

- Produit : **YourCut AI by Quantum**, éditeur Quantum, créateur Nlox.
- APP_ID : `io.github.deathminecraftyt_a11y.YourCut` (dérivé du compte GitHub
  tant que Quantum n'a pas son domaine ; modules `.Montage`, `.Effets`, `.Audio`).
- Binaires visibles (PATH) : `yourcut-montage`, `yourcut-effets`,
  `yourcut-audio`. Les `-cli` sont des **helpers privés hors PATH**
  (P0-2, portes Craft brutes fermées) : `libexec/yourcut/` (Linux/Flatpak),
  `Contents/Helpers/` (macOS), `helpers\` (Windows), invoqués par chemin
  absolu par le relais YourCut approuvé seulement.
- MIME : `application/x-yourcut-project` (`*.yourcut`), `-effects`, `-audio` ;
  anciens formats de projet acceptés en import seulement.
- Linux : `.desktop`, MIME (metainfo AppStream alpha honnête : 3 GUI
  déclarés, CLI helpers privés non annoncés, release `development`, aucune capture maquette), nfpm deb/rpm,
  Flatpak à accès fichiers limité aux dossiers média xdg
  (videos/music/pictures, jamais home/host), sans canal de mise à jour amont.
- macOS : `Info.plist.in`, UTI `io.github.deathminecraftyt_a11y.yourcut-project`.
- Windows : WiX `yourcut.wxs`, UpgradeCode propre à YourCut, dossier
  `Quantum/YourCut`, association `.yourcut`.
- Icône : Y Nova Cut blanc sur noir (`assets/logo/`).

Ne jamais réutiliser un APP_ID, UpgradeCode, dossier de profil, canal
nightly ou URL de mise à jour amont. L'attribution légale reste dans
`NOTICE` et l'écran À propos, pas dans le nom du produit.

## Bundle licence — tous OS, sans exception

Chaque installeur installe `LICENSE` + `NOTICE` + `THIRD-PARTY.md` +
`LICENSES/` (arbre entier), lisibles hors-ligne : tarball Linux et Flatpak
dans `share/doc/yourcut/` (`/app/share/doc/yourcut/` en Flatpak), deb/rpm
dans `/usr/share/doc/yourcut/`, macOS dans `YourCut.app/Contents/Resources/`,
Windows dans le dossier d'installation. `packaging/validate.py` refuse un
script d'installeur sans ce bundle ; la preuve finale reste le listing de
l'artefact réel, contrôlable en local et hors-ligne sur tout artefact
extrait (dossier, tarball, zip — Linux/macOS/Windows) :

```sh
python3 scripts/validate-embedded-licenses.py <artefact-extrait-ou-tar.gz>
scripts/test-validate-embedded-licenses.sh   # faux artefacts, cas négatifs
```

Portes stores et état honnête par canal :
[`STORES-CHECKLIST.md`](STORES-CHECKLIST.md).

## Tarball Linux depuis les artefacts CI

`ci_binary` dans `identity.json` = nom interne de chaque binaire dans les
artefacts CI ; le staging le renomme en nom visible `yourcut-*`, jamais
l'inverse. Après téléchargement des 3 artefacts Linux (un sous-dossier par
artefact, chacun avec son `SHA256SUMS`, ou binaires déjà renommés à plat) :

```sh
scripts/stage-linux-tarball.sh --artifacts <dossier-artefacts> \
  --version X.Y.Z [--arch x86_64] [--out dist] [--require-elf]
```

Produit `dist/yourcut-X.Y.Z-linux-x86_64.tar.gz` (+ `.sha256`) : `bin/`
(3 GUI) + `libexec/yourcut/` (3 CLI helpers privés hors PATH), SHA256
d'artefact vérifié avant emballage,
`.desktop`, icônes hicolor SVG+PNG, MIME, metainfo AppStream (version/date
substituées), `share/doc/yourcut/` (`LICENSE`, `NOTICE`, `THIRD-PARTY.md`,
`LICENSES/` complet), `SHA256SUMS` interne, tar déterministe. Refus sans tarball
partiel si binaire manquant/doublon, hash incohérent ou version invalide.
`--require-elf` à utiliser avec de vrais artefacts CI. Ce script ne publie
aucune release.

Test avec faux binaires (ne prouve ni ELF ni GUI) :

```sh
scripts/test-stage-linux-tarball.sh
bash scripts/validate-packaging.sh
```

## Portes Craft brutes (P0-2)

Le MCP Craft livré n'expose ni `command_run`/`command_batch`, ni
`execute`/`execute_command`/`batch`, ni `run_script`/`control`/`ui_*`
mutants : absents de `tools/list`, rejetés à `tools/call`, **aucun
opt-in** (ni env, ni flag, ni feature packaging). Preuve sur binaires
réels : `scripts/test-craft-raw-doors.sh <cli> [<cli>...]` (pose
l'ancien opt-in env et exige qu'il reste sans effet).
