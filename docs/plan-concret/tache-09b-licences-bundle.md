# Tâche 9b — Vérification bundle licence dans les installeurs

Checkpoint 2026-12-21 (soir), suite de `tache-09-licence-ci.md`.
Aucun commit/push, aucun run GitHub. Zone exclusive : vérification du
bundle `LICENSE + NOTICE + THIRD-PARTY.md + LICENSES/` (arbre entier)
dans les installeurs Linux/macOS/Windows + inventaire des notices
transitives restantes. Aucun script modifié par cette tâche.

## Verdict court

- **Par construction (scripts actuels) : bundle complet sur les 3 OS.**
  Chaque script de staging copie les 4 éléments et échoue si l'un
  manque ou est vide ; `packaging/validate.py` refuse un script qui ne
  les mentionne pas tous.
- **Sur artefact réel actuel : non prouvé sur aucun des 3 OS.** Le seul
  artefact local inspectable (tarball Linux déjà extrait dans
  `.cache/`) contient bien le bundle, mais dans une version **périmée**
  (voir ci-dessous) : il ne prouve pas le bundle du code actuel.
  DMG présents localement mais non extraits ici ; aucun MSI local.
- **Notices transitives par paquet : toujours absentes** (inventaire
  noms/versions/sources seulement). Détail en fin de fichier.

## 1. Linux — tarball : présent mais périmé (preuve d'artefact partielle)

Artefacts locaux : `.cache/release-test/`, `.cache/release-test2/` et
`.cache/linux-install/yourcut-0.1.0-linux-x86_64.tar.gz`
(279 625 707 octets, 2026-12-21 12:20), déjà extrait sous
`.cache/linux-install/extracted/yourcut-0.1.0-linux-x86_64/`.
Contenu licence constaté dans l'extraction :

- `share/doc/yourcut/LICENSE` (3 157 o), `NOTICE` (1 225 o),
  `THIRD-PARTY.md` (120 833 o) : présents.
- `share/doc/yourcut/LICENSES/` : `Apache-2.0.txt`, 3× `MIT-*.txt`,
  5× `OFL-*.txt`, `README.md` (4 100 o), `craft/` avec 7 fichiers
  (3× ATTRIBUTION, 3× NOTICE, `effectcraft-sam2-NOTICE.txt`).

Écarts vs dépôt actuel, donc artefact **antérieur** au bundle actuel :

- Tailles différentes : dépôt `LICENSE` 5 199 o, `NOTICE` 2 885 o,
  `THIRD-PARTY.md` 124 711 o (vs 3 157 / 1 225 / 120 833 embarqués).
- **Les 9 documents craft-libs sont absents** de l'artefact
  (`LICENSES/craft/craft-libs-{ATTRIBUTION,NOTICE,MIT}-*` : 16 fichiers
  dans le dépôt, 7 dans l'artefact).
- Les 3 CLI sont dans `bin/` dans cet artefact, alors que le staging
  actuel les met en `libexec/yourcut/` (helpers privés P0-2) :
  l'artefact précède aussi ce changement.

Conclusion Linux : le mécanisme d'embarquement a fonctionné sur un
vrai tarball, mais **aucun tarball du code/bundle actuel n'existe
localement** ; à re-prouver sur le prochain assemblage (listing
`tar -tzf` + comparaison des tailles/hash extraits vs dépôt).

Script actuel (`scripts/stage-linux-tarball.sh`, lecture) : installe
`LICENSE`+`NOTICE` dans `share/doc/yourcut/`, `cp -R LICENSES`,
copie `THIRD-PARTY.md`, refuse liens symboliques/fichiers spéciaux
dans `LICENSES/`, exige `LICENSES/Apache-2.0.txt` non vide, porte
`validate.py` avant staging, SHA256SUMS interne couvrant chaque
fichier. Test `scripts/test-stage-linux-tarball.sh` (faux binaires) :
assertions présence des 4 éléments + `cmp` de `THIRD-PARTY.md` +
notices `LICENSES/craft/*NOTICE*`. Limites du test : pas de `cmp` de
`LICENSE`/`NOTICE`, pas de comptage de l'arbre `LICENSES/` vs dépôt
(un fichier craft-libs manquant passerait).

Flatpak (`packaging/flatpak/*.yml`) : installe les 4 éléments dans
`/app/share/doc/yourcut/` depuis un stage `../stage` — contrat
seulement, aucun build/artefact Flatpak prouvé.
deb/rpm (`packaging/linux/nfpm.yaml`) : l'arbre `usr/share/` du stage
doit contenir `doc/yourcut/…`, mais **aucun script de stage nfpm
n'existe** (le fichier le dit lui-même) et `validate.py` ne contrôle
que des mentions dans la description, pas un contenu de paquet.
Aucun .deb/.rpm local.

## 2. macOS — DMG : script complet, artefact non extrait (blocage exact)

Artefacts locaux : `.cache/installers/mac/` (339 692 162 o,
2026-12-21 04:19) et `.cache/installers/mac2/` (339 792 447 o,
08:17), chacun avec `SHA256SUMS` + `NON-SIGNE.txt`. **Non extraits
dans cette tâche** : pas d'outil DMG macOS (`hdiutil`) sur cette
machine Linux, et extraction d'artefacts non effectuée ici. De plus,
leurs dates précèdent le bundle actuel (même raisonnement que Linux :
notices craft-libs et textes actuels postérieurs) — même extraits,
ils ne prouveraient pas le bundle actuel.

Script actuel (`packaging/macos/build-dmg.sh`, lecture) : copie
`LICENSE`, `NOTICE`, `THIRD-PARTY.md` dans
`YourCut.app/Contents/Resources/`, `cp -R LICENSES` au même endroit,
refuse les liens symboliques dans `LICENSES/`, exige
`LICENSES/Apache-2.0.txt`, porte `validate.py`, note non-signée
indiquant l'emplacement des licences. Le DMG contient le `.app`
ainsi construit (`hdiutil create -srcfolder`).
Test `packaging/macos/test-build-dmg.sh` (faux binaires, `--app-only`,
non exécuté ici) : présence non vide des 4 éléments dans
`Resources/` + `cmp` de `THIRD-PARTY.md`. Mêmes limites que Linux
(pas de `cmp` LICENSE/NOTICE, pas de comptage d'arbre), et le test ne
prouve ni DMG ni Mach-O (il le dit lui-même).

À prouver au prochain assemblage macOS : montage du DMG produit,
listing de `YourCut.app/Contents/Resources/` + hash des 3 fichiers
racine vs dépôt + comptage `LICENSES/`.

## 3. Windows — MSI : script complet, aucun artefact local

Aucun `.msi` dans le dépôt/`.cache/` local (le MSI publié
`yourcut-0.1.0-windows-x86_64-non-signe.msi`, 77 766 656 o, sha256
`be6c185e…8170e`, run 50809869740 — voir tâche 9 — n'est pas présent
localement et n'a pas été re-téléchargé ici : aucun run/réseau GitHub
dans cette tâche). Son contenu licence n'est donc **pas prouvé par
extraction**.

Par construction (lecture) : `packaging/windows/build-installer.ps1`
copie `LICENSE`, `NOTICE`, `THIRD-PARTY.md` + `LICENSES/` récursif
dans le staging, exige `LICENSES\Apache-2.0.txt`, puis génère un
fragment WiX avec un `Component` par fichier : `LICENSE`,
`THIRD-PARTY.md`, `NON-SIGNE.txt` et **chaque fichier de `LICENSES/`
récursivement** (arbre `Directory` imbriqué) dans le dossier
d'installation ; `NOTICE` vient du `yourcut.wxs` versionné
(composant `YourCutApp`). Si `wix build` réussit, les 4 éléments
sont donc dans le MSI.
Test `packaging/windows/test-build-installer.ps1` (`-StageOnly`,
faux .exe, à lancer sous Windows, non exécuté ici) : présence des 4
éléments dans le staging ; le fragment n'est asserté que pour
`yourcut-effets.exe`, `yourcut-audio-cli.exe`, `THIRD-PARTY.md` et
`FeatureRef Main` — **pas** pour `LICENSE` ni pour le nombre de
fichiers `LICENSES/` du fragment.

À prouver au prochain assemblage Windows : extraction administrative
du MSI (`msiexec /a`) ou listing WiX, puis mêmes contrôles
(présence + hash + comptage).

## 4. Trou commun : le workflow ne liste pas le contenu des artefacts

`.github/workflows/release-test.yml` (lecture) assemble les 3
installeurs et publie `dist/` avec SHA256, mais **aucune étape ne
liste le contenu interne de l'artefact produit** (pas de `tar -tzf`,
pas de montage DMG, pas d'extraction MSI, pas de contrôle bundle
post-assemblage). Le résumé ne montre que `ls dist` + `SHA256SUMS`.
`packaging/STORES-CHECKLIST.md` (porte A/B) exige pourtant ce listing
par artefact avant distribution. Recommandation (tâche 11, hors zone
ici) : ajouter à l'assemblage de chaque OS un contrôle bloquant
« bundle présent + hash LICENSE/NOTICE/THIRD-PARTY = dépôt +
comptage LICENSES/ », et renforcer les 3 tests de staging de la même
façon (`cmp` des 3 fichiers racine, comptage d'arbre).

`packaging/validate.py` reste une porte statique : présence des
mots `LICENSE/NOTICE/THIRD-PARTY.md/LICENSES` dans les scripts et
tests des 3 OS + manifeste Flatpak ; pour WiX il ne contrôle que la
source `NOTICE` du `.wxs` versionné (le reste est dans le fragment
généré, hors de son champ). Nécessaire, pas suffisant — le fichier
le dit lui-même.

## 5. Notices transitives restantes (inventaire)

État : `THIRD-PARTY.md` = inventaire noms/versions/sources depuis les
`Cargo.lock` (995 + 953 + 825 = 2 773 lignes externes), **sans aucun
texte de licence par paquet**. Restant, par catégorie :

1. **Crates crates.io transitives** (870 + 844 + 755 lignes) : aucun
   copyright/texte par crate embarqué ; génération type
   `cargo about` toujours à faire avant release binaire publique.
   `cargo deny check licenses sources` non exécuté ici (pas de cargo
   local, aucun run lancé) : licences transitives toujours
   « non vérifiées paquet par paquet » tant que `licences.yml` n'est
   pas vert sur le code final intégré (tâche 11).
2. **Forks git storytold épinglés** (sources au lock) :
   craft-libs 110/82/55 crates — notices copiées dans le dépôt
   (9 documents, révisions 52b9746/a754ce6/abe14c9) mais **absentes
   des artefacts locaux actuels** (voir §1) ;
   egui 10/11/11, cpal 1/1/2, winit 1/1/1, craft-ai-integrations
   1/1/1, winprint.rs 2 (FilmCraft), filmcraft git 13 (EffectCraft)
   — pas de copie dédiée de leurs LICENSE/NOTICE dans `LICENSES/` ;
   couverture seulement partielle via les notices Craft amont
   (`LICENSES/README.md` le signale pour egui/CPAL).
3. **Exceptions MPL-2.0 nommées** dans les `deny.toml` :
   `symphonia*`, `option-ext`, `webpki-roots`, `webpki-root-certs`
   (ces deux dernières aussi CDLA-Permissive-2.0 selon version) —
   textes MPL-2.0/CDLA absents de `LICENSES/`, revalidation juriste
   requise avant release publique.
4. **Polices** : 5 textes OFL-1.1 présents dans `LICENSES/` et
   embarqués avec le bundle ; polices embarquées egui couvertes par
   les notices amont seulement, révision à revérifier à chaque sync.
5. **Python sous-titres** (`yourcut/captions/requirements-lock.txt`) :
   non embarqué par les installeurs actuels, licences non vérifiées ;
   `av` (PyAV) embarque FFmpeg (LGPL ou GPL selon wheel) — décision
   explicite requise avant tout bundling.
6. **Moteurs externes** (FFmpeg, MLT/Kdenlive, Blender, Natron,
   Ardour, OBS, Whisper…) : processus séparés, non embarqués ;
   versions/licences à épingler avant toute release qui en embarque.
7. **Modèles IA** : aucun poids embarqué ; notice SAM 2 Apache-2.0
   présente (`LICENSES/craft/effectcraft-sam2-NOTICE.txt`).

## Non vérifié / blocages exacts

- Contenu licence d'un artefact **actuel** : non prouvé sur les 3 OS
  (Linux = artefact périmé inspecté ; macOS = DMG anciens non
  extraits, pas de `hdiutil` ici ; Windows = aucun MSI local).
- Tests de staging des 3 OS : lus, non exécutés dans cette tâche.
- `cargo deny` / `cargo about` : non exécutés (pas de cargo local).
- Flatpak/deb/rpm : aucun artefact, nfpm sans script de stage.
- Installation/lancement réels (MSI Windows, DMG macOS, GUI) :
  inchangés, non vérifiés.
