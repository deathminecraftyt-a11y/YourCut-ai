# Vérification release v0.1.0-test + préparation prochaine release

Vérifié le 2026-12-22 par extraction réelle des assets publics
(téléchargés depuis la release, hashes recalculés), pas depuis le
dépôt seul. URL :
https://github.com/deathminecraftyt-a11y/YourCut-ai/releases/tag/v0.1.0-test

## Release publique réelle

- Pré-release publique, non brouillon, titre « YourCut AI by Quantum
  0.1.0-test (alpha, non signé) », page relue sans authentification.
- 5 assets, digests GitHub = SHA256 recalculés après téléchargement =
  lignes du `SHA256SUMS` publié (407 octets, SHA256
  `478ac0d18bb2765a4bf4a37905a131a0de182e6f476f8e0c07e652cdcdf9e445`) ;
  `sha256sum -c SHA256SUMS` : 4/4 OK.
  - `yourcut-0.1.0-linux-x86_64.tar.gz` 279 625 707 o,
    `99f7d0c352c2ce70ca298ebb49d5fd96acda8b950b981e5b35847de4a5889217`
  - `yourcut-0.1.0-macos-arm64-non-signe.dmg` 339 792 447 o,
    `92fb07fd62d7cd750863d827eb84fc660c17d427c2ef00b6d86d572009ac868c`
  - `yourcut-0.1.0-windows-x86_64-non-signe.msi` 77 766 656 o,
    `be6c185e02e17123b50148263d3bdbd9a154105942734a116ffb536211b8170e`
  - `yourcut-shorts-phase0.mp4` 29 426 317 o,
    `9d409f3230fc114a9607ce77ae49ee80641af63d0b2aeafac337b80e9d4f2776`

## Contenu réel par extraction (écarts trouvés et corrigés dans les notes)

- **Linux tar.gz** : 3 GUI + 3 CLI dans `bin/`, licences
  `share/doc/yourcut/` (LICENSE+NOTICE+THIRD-PARTY.md+LICENSES/ 17
  fichiers) mais **versions antérieures au dépôt** : hash des 3
  fichiers racine ≠ dépôt, 25 fichiers LICENSES/ actuels absents
  (craft-libs 9, transitives 16), `LICENSES/README.md` différent.
  `scripts/validate-embedded-licenses.py <tar.gz>` : ÉCHEC exit 1
  (détail complet), après correction du validateur qui extrayait
  730 Mo et mourait en ENOSPC sur /tmp 512 Mo (exit 2 trompeur) ;
  il n'extrait plus que le bundle licence.
- **macOS DMG** (APFS extrait) : 3 GUI + 3 CLI dans
  `YourCut.app/Contents/MacOS/`, `Contents/Resources/` = LICENSE
  (3 157 o), NOTICE (1 225 o), LICENSES/ 17 fichiers, icône —
  **pas de THIRD-PARTY.md**, versions antérieures au dépôt.
  Validateur : ÉCHEC exit 2 (bundle introuvable).
- **Windows MSI** (msiextract) : **3 fichiers seulement** —
  `yourcut-montage.exe`, `yourcut-montage-cli.exe`, `NOTICE`
  (1 251 o, antérieur). Ni Effets/Audio, ni LICENSE, ni
  THIRD-PARTY.md, ni LICENSES/. Validateur : ÉCHEC exit 2.
- Les notes publiques affirmaient « les trois applications… leurs
  CLI… documentation des licences » pour l'ensemble : faux pour le
  MSI, incomplet pour les licences. Body corrigé le 2026-12-22
  (body seul, ni tag ni assets touchés, digests inchangés, body
  relu identique à `notes-v0.1.0-test-corrigees-2026-12-22.md`,
  SHA256 `37e20a55185b7fc15419c5b4b8b303b268b0ce4f753cdd4b8758ac9b7a8606f1`,
  `release-notes.py --check` OK).

Cause : ces installeurs datent du 2026-12-21, avant le bundle
licence complet et le fragment WiX Effets/Audio+licences. Le code
actuel les embarque (`packaging/windows/build-installer.ps1`,
`packaging/macos/build-dmg.sh`, `scripts/stage-linux-tarball.sh`) et
`.github/workflows/release-test.yml` contrôle déjà le bundle de
façon **bloquante** après assemblage sur les 3 OS (extraction
tarball / msiexec /a / montage DMG, hash = dépôt, arbre LICENSES/
complet) avant upload d'artefact. Aucune nouvelle release publiée
ici : CI Craft encore rouge/en cours sur main et lancement appareil
réel non vérifié — publier maintenant serait du faux.

## Prochaine release propre — portes obligatoires, dans l'ordre

1. Main vert : CI YourCut + Packaging + Licences + gitleaks sur le
   commit exact à publier (noter le SHA complet).
2. Dispatch manuel « Release test » (version X.Y.Z) ; les 3 jobs
   d'assemblage doivent passer leur contrôle licence bloquant.
3. Télécharger les 3 artefacts `dist/` et consolider SANS collision
   (chaque dist porte `SHA256SUMS` + `NON-SIGNE.txt`) :
   `scripts/consolidate-release-assets.py --out release-assets
   --platform linux=dist-linux --platform windows=dist-windows
   --platform macos=dist-macos`
   → installeurs + `NON-SIGNE-<plateforme>.txt` + UN `SHA256SUMS`
   consolidé (hash recalculés, collision/refus testés par
   `scripts/test-consolidate-release-assets.sh`).
4. Re-vérifier les installeurs consolidés par extraction locale :
   `python3 scripts/validate-embedded-licenses.py <tar.gz|dossier
   extrait MSI/DMG>` doit sortir OK sur les 3 plateformes, et
   lister les 3 GUI + 3 CLI dans chaque installeur.
5. Notes générées depuis les hashes réels consolidés seulement :
   `scripts/release-notes.py --version X.Y.Z-test
   --linux-sha256 … --windows-sha256 … --macos-sha256 …
   --commit <40 hex> --run-url <url du run> --out notes.md`
   puis `--check notes.md`. Sans lancement appareil prouvé, laisser
   « non vérifié » (ne pas passer `--launch-verified`).
6. Publier en pré-release (tag + assets consolidés + notes), puis
   relire la page publique sans authentification, re-télécharger,
   `sha256sum -c SHA256SUMS`, comparer digests GitHub / notes /
   fichier. Ne pas réutiliser le tag v0.1.0-test pour de nouveaux
   binaires.

## Non vérifié (appareil réel)

- Installation et lancement réels : Windows (SmartScreen, MSI),
  macOS arm64 (Gatekeeper, .app), Linux (GUI) — aucun appareil
  réel testé dans cette vérification.
- Signature : aucune, sur les 3 plateformes (dit dans les notes).
