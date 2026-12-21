# Tâche 9c — Contrôle licence bloquant post-assemblage (CI) + tests staging renforcés

Checkpoint 2026-12-21 (soir), suite de `tache-09-licence-ci.md` et
`tache-09b-licences-bundle.md` (trou commun §4 de 9b : le workflow ne
listait pas le contenu des artefacts produits). Aucun commit/push,
aucun run GitHub. Zone exclusive touchée :
`.github/workflows/release-test.yml` + les 3 tests de staging
(`scripts/test-stage-linux-tarball.sh`,
`packaging/macos/test-build-dmg.sh`,
`packaging/windows/test-build-installer.ps1`). Aucun script de staging
modifié. Les 4 fichiers portaient déjà des modifications non
commitées d'autres tâches : préservées, ajouts par-dessus.

## 1. Contrôle bloquant ajouté à `release-test.yml` (job assemblage)

Une étape par OS, juste après la production de l'installeur et avant
Résumé/upload : un échec met le job au rouge et aucun artefact n'est
uploadé. Chaque étape rouvre l'installeur **produit** (pas le staging),
liste ses entrées licence dans le log, puis compare au dépôt :

- **Linux** « Contrôle licence du tarball Linux (bloquant) » :
  exactement 1 `dist/*.tar.gz` exigé, listing `tar -tzf` filtré sur
  `share/doc/yourcut/`, extraction en dossier temporaire,
  `LICENSE`/`NOTICE`/`THIRD-PARTY.md` présents non vides et
  **sha256 = dépôt**, `LICENSES/` : comptage embarqué vs dépôt,
  `diff` des listes relatives, `cmp` de chaque fichier.
- **Windows** « Contrôle licence du MSI Windows (bloquant) » (pwsh) :
  exactement 1 `dist/*.msi`, extraction administrative
  `msiexec /a /qn TARGETDIR=…` (aucune installation, code de sortie
  vérifié), dossier d'installation localisé sans profondeur codée en
  dur (dossier contenant `LICENSE` + `LICENSES\`), listing, présence +
  **hash SHA256 = dépôt** des 3 fichiers racine, `LICENSES/` :
  comptage, liste relative et hash fichier par fichier.
- **macOS** « Contrôle licence du DMG macOS (bloquant) » :
  exactement 1 `dist/*.dmg`, montage `hdiutil attach -nobrowse
  -readonly` (démontage par trap même en échec), bundle
  `YourCut.app/Contents/Resources/`, mêmes contrôles que Linux
  (`shasum -a 256`).

En-tête du workflow et résumé d'étape mis à jour pour annoncer ce
contrôle. Les messages d'échec sont des `::error::` nommant le fichier
et les deux hash/comptages.

## 2. Tests de staging renforcés (les 3 OS, même contrat)

Avant (9b) : présence des 4 éléments + `cmp` de `THIRD-PARTY.md`
seulement ; un `LICENSE`/`NOTICE` périmé ou un fichier craft-libs
manquant passait. Maintenant, dans chaque test :

- `LICENSE` + `NOTICE` + `THIRD-PARTY.md` embarqués **identiques au
  dépôt** (`cmp` Linux/macOS, SHA256 Windows), non vides.
- Arbre `LICENSES/` complet : **comptage** embarqué = dépôt (26
  fichiers à ce jour), **liste relative identique**, **contenu/hash
  fichier par fichier**, et **9 documents craft-libs** exigés
  explicitement.
- Windows en plus : le fragment WiX généré doit contenir `LICENSE` et
  **chaque** fichier de `LICENSES/` (comptage des sources
  `…\LICENSES\…` = dépôt + présence de chaque chemin relatif ;
  `NOTICE` reste porté par le `yourcut.wxs` versionné).

## 3. Preuves locales (sorties réelles, 2026-12-21 soir)

- `bash scripts/test-stage-linux-tarball.sh` → **18 assertions OK**
  (dont nouvelles ok 6 « cmp des 3 fichiers racine » et ok 7 « arbre
  LICENSES/ complet (26/26 fichiers, contenu cmp, 9 craft-libs) »).
- `bash packaging/macos/test-build-dmg.sh` → **10 assertions OK**
  (nouvelles ok 4 et 5, mêmes contrôles ; avertissement iconutil
  absent hors macOS, inchangé).
- `bash scripts/validate-packaging.sh` → OK (porte statique toujours
  verte après les éditions des tests).
- YAML : les 5 workflows parsés OK (PyYAML) ; étapes du job
  assemblage listées dans l'ordre (installeur → contrôle licence →
  résumé → upload, conditions `if:` par plateforme correctes) ;
  `bash -n` OK sur tous les scripts `run:` bash du job et sur les
  2 tests shell. Aucun onglet dans le YAML. `actionlint` absent
  localement, non exécuté.
- **Simulation du contrôle Linux** (script extrait tel quel du YAML) :
  tarball produit par le vrai `stage-linux-tarball.sh` (faux
  binaires) → listing complet des 29 entrées licence, hash des
  3 fichiers racine = dépôt (LICENSE `7bf252de…`, NOTICE
  `f717d889…`, THIRD-PARTY.md `4d2224f9…`), `LICENSES/ 26/26`,
  exit 0. **Négatifs bloqués** : `LICENSE` altéré dans le tarball →
  `::error::LICENSE embarqué différent du dépôt`, exit 1 ; un
  craft-libs retiré → `25 fichiers embarqués, 26 dans le dépôt`,
  exit 1.
- **Simulation du contrôle macOS** (script extrait du YAML,
  `hdiutil` stubé localement : prouve la logique du script, pas le
  vrai montage) : positif 26/26 exit 0 ; craft-libs retiré →
  comptage 25/26, exit 1.

## Non vérifié / reste ouvert

- **Aucun run GitHub lancé** (consigne) : les 3 étapes de contrôle
  n'ont jamais tourné sur les runners. Le contrôle Windows (pwsh +
  `msiexec /a`) n'est ni exécuté ni syntaxiquement vérifié ici
  (`pwsh` absent de cette machine) : relecture manuelle seulement.
  Le test staging Windows renforcé est dans le même cas (à lancer
  sous Windows : `pwsh packaging/windows/test-build-installer.ps1`).
- Vrai montage DMG (`hdiutil` réel) et vraie extraction MSI :
  non prouvés ; à confirmer au prochain assemblage CI (tâche 11),
  où le contrôle bloquant les exercera sur artefacts réels.
- Contenu licence d'un artefact **actuel** toujours non prouvé sur
  les 3 OS tant qu'un assemblage avec ce contrôle n'est pas vert
  (état 9b inchangé pour les artefacts existants).
- Notices transitives par paquet (`cargo about`), `cargo deny`,
  Flatpak/deb/rpm, installation réelle : inchangés, voir 9b §5.
