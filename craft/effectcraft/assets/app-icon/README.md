# YourCut AI by Quantum — icone page Effets

**Y Nova Cut** : Y blanc tranche en diagonale + etincelle Nova blanche,
fond noir arrondi (`rx=112`, viewBox 512). Logo choisi par Nlox le
2026-12-20. Master unique : `assets/logo/yourcut-logo-noir-blanc.svg`
a la racine du depot YourCut-ai ; tous les fichiers ici en sont derives
par redimensionnement (Pillow, LANCZOS depuis le PNG 1024 du kit).

| Fichier | Usage |
|---|---|
| `effectcraft.svg` / `effectcraft-small.svg` | master vectoriel (copie du master YourCut) |
| `effectcraft-1024.png` | rendu 1024 |
| `effectcraft-macos-512.png` | Dock macOS, grille Apple 824/1024 (marge transparente) |
| `effectcraft.icns` | bundle macOS, grille Apple |
| `effectcraft.ico` | Windows, 9 tailles 16/20/24/32/40/48/64/128/256 |
| `hicolor/<n>x<n>/apps/*.png` | Linux 16/24/32/48/64/128/256/512, fenetre 128/256 embarquees |
| `hicolor/scalable/apps/*.svg` | Linux scalable |

Noms de fichiers et APP_ID encore amont (`ai.storyteller.effectcraft`) :
renommage coordonne avec packaging/desktop dans le lot identite, sinon
Linux installe l'icone sous l'ancien nom. Licence : voir LICENSE.txt.
