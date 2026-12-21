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
