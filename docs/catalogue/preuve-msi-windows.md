# Preuve MSI Windows — recherche locale (2026-12-21)

Recherche en lecture seule dans le dépôt `~/workspace/YourCut-ai`
(y compris `.cache/`), le 2026-12-21 vers 16:24 CET. Aucun
téléchargement, aucune publication, aucun commit, aucun push.
Aucun hash, nom d'asset réel ni résultat de run n'est inventé ici :
ce qui n'est pas sourcé localement est dit absent.

## Verdict

**La preuve du MSI Windows n'est pas retrouvée localement.** Ni le
fichier `.msi`, ni son empreinte SHA256, ni le run `50809869740`,
ni le nom exact d'un asset Windows réel ne figurent dans les sources
locales relues. Le build MSI est **rapporté prouvé côté
coordinateur** (voir §2), mais cette preuve n'est pas déposée dans
le dépôt ni dans `.cache/` : localement, elle reste à fournir.

## 1. Prouvé localement (fichiers relus, sorties réelles)

### Chaîne de build présente dans le code (indice, pas preuve d'asset)

- `packaging/windows/build-installer.ps1` construit un MSI WiX 5 non
  signé. Nom de sortie **attendu par le script** (ligne 17 et 50) :
  `yourcut-<version>-windows-x86_64-non-signe.msi`, accompagné de
  `SHA256SUMS` et `NON-SIGNE.txt`. Pour la version 0.1.0, le nom
  attendu serait donc `yourcut-0.1.0-windows-x86_64-non-signe.msi` —
  c'est le motif du script, **pas** le nom prouvé d'un asset réel
  publié.
- Le script calcule l'empreinte du MSI avec `Get-FileHash`
  (SHA256), l'écrit dans `SHA256SUMS` au format
  `<hash>  <nom-du-msi>` et la revérifie immédiatement
  (lignes 263-272). Aucune valeur d'empreinte n'est dans le script.
- `.github/workflows/release-test.yml` (lignes 320-330) contient
  l'étape « MSI Windows non signé + SHA256SUMS » qui appelle ce
  script sur le job Windows, puis publie l'artefact Actions
  `yourcut-<version>-windows-x86_64-non-signe` (motif, ligne ~370).
- `packaging/windows/test-build-installer.ps1` dit explicitement
  (lignes 4 et 85) ne prouver « ni MSI, ni WiX, ni lancement GUI » :
  seulement le staging avec de faux exécutables.

### Aucun asset Windows dans le dépôt ni dans `.cache/`

- `find` sur tout le dépôt (hors `.git`) : **aucun fichier `*.msi`**.
- `.cache/installers/` ne contient que `mac/` et `mac2/` (DMG macOS
  + `SHA256SUMS` + `NON-SIGNE.txt`). Aucun dossier Windows.
- `.cache/release-test/` et `.cache/linux-install/` contiennent le
  tarball Linux, le MP4 Shorts et un `SHA256SUMS` de **3 lignes
  seulement** (Linux `99f7d0c3…`, MP4 `9d409f32…`, DMG macOS
  `92fb07fd…`) : **aucune ligne MSI**.
- Les autres `SHA256SUMS` du cache (`ci-artefacts/`, `ci2/`, `ci5/`,
  `installers/mac*/`) ne couvrent que des binaires Linux ou le DMG
  macOS. Aucune empreinte de MSI n'y figure.
- Le listing de `.cache/sauvegarde-catalogue-2026-12-21.tar.gz`
  (noms seuls, sans extraction) ne contient aucun nom en `msi`,
  `windows` ou `sha256`.

### Le run recherché est absent des sources locales

- Recherche de `50809869740` dans tout le dépôt et `.cache/`
  (hors `.git`, `target/`, environnements Python du cache et
  checkouts Cargo) : **aucune occurrence**, ni en texte ni en
  binaire. Confirmé par une seconde recherche limitée aux fichiers
  texte (`.md`, `.json`, `.txt`, `.yml`, `.ps1`, `.sh`) : code de
  retour 1, zéro occurrence.
- Les seuls runs installeurs mentionnés dans `docs/progress.md`
  sont antérieurs et négatifs ou en cours :
  - run `50727452566` : Linux success, Windows/macOS en cours
    (checkpoint ~06:20) ;
  - run `50747143939` : Linux et macOS success, **Windows failure**
    (erreur PowerShell `Count` dans l'étape MSI), correctifs
    `f08ade3` / `56491bd`, nouveau run `50771871277` lancé
    (checkpoint ~10:38, résultat non consigné dans ce fichier) ;
  - run `50792250403` : **annulé** (Linux/mac success, Windows
    cancelled, « MSI reporté »), après la décision de ne plus lancer
    de run GitHub ce mois-ci (14:04).
- `git log` confirme la séquence de correctifs MSI (`eafe0dc`,
  `7c16d33`, `f08ade3`, `56491bd`, `0172595` « retirer Icon
  raccourci/ProgId (WIX0094…) ») puis `1709a71` « CI partie par
  partie… [skip ci] » en tête. Aucun commit ne consigne un MSI
  produit, son empreinte ou un run Windows vert.

### Les documents locaux décrivent encore le MSI comme absent/en debug

- `docs/release-notes-v0.1.0-test.md` (lignes 12 et 55) : Windows
  x86_64 « **absent de cette pré-release** ».
- `docs/release-test-notes.md` : le nom d'asset n'y apparaît que
  sous forme de motif à placeholders
  (`yourcut-<version>-windows-x86_64-non-signe.msi`, lignes 81, 96,
  111) et la section finale dit « installeur Windows (absent de la
  pré-release, MSI en debug) », run CI d'origine non renseigné.
- `docs/catalogue/release-notes-v010-test.md` (brouillon corrigé,
  lignes 6-10, 75-79, 128) dit elle-même que l'empreinte SHA256 du
  MSI « n'est sourcée dans aucun des fichiers locaux relus » et
  reste « à recopier depuis l'asset réel » avant publication. La
  présente recherche confirme ce constat.

## 2. Rapporté par le coordinateur (non prouvé localement)

- Le brouillon `docs/catalogue/release-notes-v010-test.md` affirme :
  « Le build du MSI Windows est prouvé côté coordinateur »
  (lignes 30-31, 75). C'est un **rapport du coordinateur**, pas une
  preuve déposée dans le dépôt : aucun log de run, digest d'asset
  ou fichier MSI local ne l'appuie dans les sources relues.
- Le numéro de run `50809869740` provient de la demande de
  recherche elle-même ; il n'apparaît dans aucun fichier local
  (voir §1). Son résultat, son commit et ses artefacts ne sont donc
  **pas vérifiés ici** — ni confirmés, ni infirmés.

## 3. Absent / non vérifié, explicitement

- Fichier MSI réel (local ou asset de pré-release) : **absent
  localement**, non téléchargé pour cette recherche.
- Nom exact de l'asset Windows réel : **non sourcé** (seul le motif
  attendu du script est connu, §1).
- Empreinte SHA256 du MSI : **absente** de tous les `SHA256SUMS` et
  documents locaux relus.
- Run `50809869740` : **absent** des sources locales ; résultat,
  commit construit et artefacts non vérifiés.
- Taille du MSI, `NON-SIGNE.txt` Windows, dossier `dist/` Windows :
  **absents localement**.
- Installation et lancement du MSI sur un Windows réel (et
  avertissement SmartScreen constaté) : **non vérifiés** dans les
  sources locales ; `docs/catalogue/agents/agent-124.json` et la
  matrice (ligne 1089) classent la compatibilité Windows
  « codée non prouvée » pour cette raison.

## 4. Prochaine action concrète (coordinateur)

Déposer la preuve dans le dépôt, puis seulement mettre à jour les
notes de release : recopier depuis l'asset réel et son
`SHA256SUMS` le nom exact du MSI et son empreinte SHA256, et
consigner le run d'origine (numéro, résultat, commit) dans
`docs/progress.md`. Tant que ce dépôt n'est pas fait, toute mention
du MSI Windows doit rester formulée « build rapporté prouvé côté
coordinateur, empreinte et asset non sourcés localement,
installation Windows réelle non vérifiée ».

## Méthode (sorties réelles, 2026-12-21)

- Lecture de `docs/catalogue/release-notes-v010-test.md` et du skill
  `evidence-based-completion`.
- `find` des fichiers `*.msi` / `SHA256SUMS*` / `*sha256*` sur tout
  le dépôt (hors `.git`) ; listing de `.cache/` et de ses
  sous-dossiers `installers/`, `release-test/`, `release-test2/`,
  `linux-install/` ; lecture des `SHA256SUMS` du cache.
- `grep` de `50809869740`, des motifs `*.msi` et de `MSI` dans
  `docs/`, `packaging/`, `scripts/`, `.github/workflows/`, puis dans
  tout le dépôt et `.cache/` (exclusions ci-dessus).
- Lecture de `docs/progress.md` (lignes 100-140),
  `docs/release-test-notes.md`, `docs/release-notes-v0.1.0-test.md`,
  `packaging/windows/build-installer.ps1`,
  `.github/workflows/release-test.yml` (étape Windows) et
  `git log` (15 derniers commits + recherche MSI/Windows).
