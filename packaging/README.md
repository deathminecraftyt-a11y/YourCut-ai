# Packaging YourCut AI by Quantum

Identité unique dans `identity.json`, validée par `python3 packaging/validate.py`.

- Produit : **YourCut AI by Quantum**, éditeur Quantum, créateur Nlox.
- APP_ID : `io.github.deathminecraftyt_a11y.YourCut` (dérivé du compte GitHub
  tant que Quantum n'a pas son domaine ; modules `.Montage`, `.Effets`, `.Audio`).
- Binaires visibles : `yourcut-montage`, `yourcut-effets`, `yourcut-audio`
  (+ `-cli`). Les noms de crates internes restent inchangés au début.
- MIME : `application/x-yourcut-project` (`*.yourcut`), `-effects`, `-audio` ;
  anciens formats de projet acceptés en import seulement.
- Linux : `.desktop`, MIME, AppStream, nfpm deb/rpm, Flatpak sans accès aux
  dossiers ni canal de mise à jour amont.
- macOS : `Info.plist.in`, UTI `io.github.deathminecraftyt_a11y.yourcut-project`.
- Windows : WiX `yourcut.wxs`, UpgradeCode propre à YourCut, dossier
  `Quantum/YourCut`, association `.yourcut`.
- Icône : Y Nova Cut blanc sur noir (`assets/logo/`).

Ne jamais réutiliser un APP_ID, UpgradeCode, dossier de profil, canal
nightly ou URL de mise à jour amont. L'attribution légale reste dans
`NOTICE` et l'écran À propos, pas dans le nom du produit.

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
(3 GUI + 3 CLI renommés, SHA256 d'artefact vérifié avant emballage),
`.desktop`, icônes hicolor SVG+PNG, MIME, metainfo AppStream (version/date
substituées), `share/doc/yourcut/` (`LICENSE`, `NOTICE`, `LICENSES/`
complet), `SHA256SUMS` interne, tar déterministe. Refus sans tarball
partiel si binaire manquant/doublon, hash incohérent ou version invalide.
`--require-elf` à utiliser avec de vrais artefacts CI. Ce script ne publie
aucune release.

Test avec faux binaires (ne prouve ni ELF ni GUI) :

```sh
scripts/test-stage-linux-tarball.sh
bash scripts/validate-packaging.sh
```
