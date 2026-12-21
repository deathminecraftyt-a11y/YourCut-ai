# Audit packaging Windows — statique (2026-12-21)

Audit en lecture seule de `packaging/windows/` (3 fichiers),
`.github/workflows/release-test.yml` et `docs/catalogue/preuve-msi-windows.md`,
avec vérifications statiques ciblées des chemins référencés
(`assets/logo/yourcut.ico`, `LICENSE`, `NOTICE`, `LICENSES/`,
`packaging/identity.json`, `packaging/validate.py`). Aucun build lancé,
aucun téléchargement, aucun MSI produit ni inspecté, aucun commit/push.
Seul fichier écrit : le présent audit.

## Verdict

La chaîne est cohérente sur le papier (staging renommé, licences
embarquées, WiX 5, SHA256SUMS, non signé assumé partout), mais trois
trous fonctionnels sont visibles statiquement : **l'association
`.yourcut` n'a aucun verbe d'ouverture**, **aucune licence RTF fr-fr
n'alimente l'écran de licence WiX**, et **le test de staging peut
être vert sans rien prouver du MSI** (faux `.exe` de 4 octets acceptés,
sortie avant WiX/icône, test non câblé en CI). Conformément à
`preuve-msi-windows.md`, aucun asset MSI ni empreinte n'est sourcé
localement : tout ce qui suit est un audit de code, pas une preuve
d'installeur fonctionnel.

## 1. WiX (`yourcut.wxs` + `build-installer.ps1`)

Prouvé statiquement :

- `Package` : nom/éditeur cohérents avec `identity.json`, `UpgradeCode`
  `25AD1DE0-…` identique à `windows_upgrade_code` (contrôlé par
  `packaging/validate.py`), `MajorUpgrade` avec message de downgrade
  en français, `MediaTemplate EmbedCab`, ARP (icône, URL about/help/update).
- Build : `wix build yourcut.wxs yourcut-extra.wxs -arch x64
  -ext WixToolset.UI.wixext -d Version/BinDir/IconPath`
  (`build-installer.ps1` l.254-257), fragment généré rattachant les
  modules Effets/Audio + licences au `Feature Main` par `FeatureRef`.
- Non signé assumé et répété : script, `NON-SIGNE.txt`, workflow
  (SmartScreen annoncé). Aucun `signtool` — conforme au périmètre test.

Risques / trous :

- **Épinglage conditionnel** : WiX 5.0.2 et `WixToolset.UI.wixext/5.0.2`
  ne sont installés (en `--global`, donc avec téléchargement réseau)
  que s'ils sont absents (l.233-248). Un `wix` préinstallé d'une autre
  version, ou une extension UI déjà présente d'une autre version, est
  accepté tel quel : build non reproductible selon la machine.
- **`Scope="perUserOrMachine"` + `ProgramFiles6432Folder` +
  `WixUI_InstallDir`** : cette UI n'a pas de page de choix de portée
  (contrairement à `WixUI_Advanced`). Le comportement réel d'une
  installation per-user visant Program Files (élévation ? échec ?
  redirection ?) n'est pas démontrable statiquement — à prouver sur
  Windows réel, les deux portées.
- **Pas de `-pdbtype none`** : `wix build` génère par défaut un
  `.wixpdb` à côté du MSI ; le workflow uploade tout `dist/`
  (l.362-368), donc le pdb partirait dans l'artefact sans être couvert
  par `SHA256SUMS`. À confirmer sur un artefact réel.
- **Hypothèse d'ordre des modules** : le `.wxs` versionné code en dur
  `yourcut-montage.exe`/`-cli` + `NOTICE` ; le script met tous les
  modules sauf le premier de `identity.json` dans le fragment
  (l.94-104). Si l'ordre de `identity.json` change, doublon ou oubli
  silencieux. `validate.py` ne contrôle que `binaries[0]`, pas
  l'égalité avec « montage ».
- Version : le workflow accepte des formes que le script rejette
  ensuite (`1..3` passe les `case` du job validate, échoue sur
  `^\d+\.\d+\.\d+$` l.42) — échec tardif, pas faux vert. Les bornes
  MSI (255.255.65535) ne sont contrôlées nulle part.

## 2. Association `.yourcut`

- Présente mais **incomplète** : `ProgId YourCut.Project` +
  `Extension yourcut` + `ContentType application/x-yourcut-project`
  (`yourcut.wxs` l.32-34), **sans aucun `Verb`** : aucune commande
  `shell\open\command` vers `yourcut-montage.exe "%1"` n'est déclarée.
  Statiquement, le double-clic sur un `.yourcut` n'a donc pas de
  commande d'ouverture à exécuter. C'est le trou n°1.
- **Pas d'icône de ProgId** (retirée après WIX0094, cf.
  `preuve-msi-windows.md`) : les fichiers `.yourcut` s'afficheront
  avec une icône générique.
- **Extensions sœurs absentes** : `identity.json` déclare aussi
  `*.yourcut-effets` et `*.yourcut-audio` ; aucune association Windows
  pour elles (ni ProgId, ni ContentType).
- Aucun contrôle ne garde ce point : `validate.py` ne lit ni `ProgId`
  ni `Extension` dans le `.wxs` (seulement UpgradeCode, Name,
  Manufacturer et 3 `File Source`).

## 3. Licence RTF fr-fr

- **Absente** : aucun fichier `.rtf` dans tout le dépôt (hors
  `.git`/`.cache`/`target`), aucun `WixUILicenseRtf`, aucun
  `-culture fr-fr` dans l'appel `wix build`, aucune mention
  `fr-fr`/`culture` dans `packaging/` ni le workflow.
- Seul marqueur français : `Language="1036"` sur le `Package`
  (l.3), qui déclare la langue du package, pas la culture de l'UI ni
  le texte de licence. `WixUI_InstallDir` comporte un écran
  d'acceptation de licence : le texte qui s'y affichera n'est sourcé
  nulle part dans le dépôt (défaut de l'extension UI, vraisemblablement
  anglais/placeholder) — en tout cas **pas la licence YourCut en
  français**. Pour un produit dont la licence est le cœur (no-sale
  permanent), l'utilisateur accepterait un texte qui n'est pas elle.
- Correctif attendu : générer un `licence-fr.rtf` depuis `LICENSE`
  (ou version FR), `WixVariable WixUILicenseRtf`, et
  `-culture fr-fr` au build ; ajouter un contrôle dans `validate.py`.

## 4. NOTICE et bundle licences

Prouvé statiquement :

- `NOTICE` existe à la racine (2 528 octets), porte le crédit exact
  « Based on YourCut AI by Quantum, created by Nlox. » et l'interdiction
  de vente ; il est installé par le composant principal du `.wxs`
  (`File YourCutNotice`, `KeyPath="no"`, clé = l'exe montage).
- `LICENSE` (5 199 octets), `THIRD-PARTY.md`, `NON-SIGNE.txt` et
  `LICENSES/` récursif (Apache-2.0, MIT des 3 Craft, OFL…) partent
  dans le fragment généré, un `Component Guid="*"` par fichier,
  arbre `LICENSES/` reconstruit en `Directory` imbriqués. Le script
  refuse si `LICENSE`/`NOTICE`/`THIRD-PARTY.md` manquent ou sont vides
  et si `LICENSES/Apache-2.0.txt` est absent du staging.
- `NON-SIGNE.txt` installé contient aussi le crédit exact.

Limites :

- `validate.py` ne vérifie que la **présence des chaînes**
  `LICENSE`/`NOTICE`/`THIRD-PARTY.md`/`LICENSES` dans les scripts
  (son propre commentaire le dit : nécessaire, pas suffisant). Le
  contenu réellement installé ne sera prouvé que par l'inspection
  d'un MSI réel.
- Sous-dossiers vides de `LICENSES/` : déclarés en `Directory` sans
  composant ni `CreateFolder`, ils ne seront pas créés à l'installation
  (mineur, mais écart staging ↔ installé).
- `LICENSE` installé est en anglais et n'est pas le texte présenté à
  l'écran d'acceptation (voir §3) : écart présentation ↔ contenu.

## 5. Icônes

Prouvé statiquement (parsing de l'en-tête ICO, pas d'ouverture d'image) :

- `assets/logo/yourcut.ico` : 19 939 octets, 9 entrées PNG 32 bpp aux
  tailles 16/20/24/32/40/48/64/128/256 — conforme à l'annonce du
  script (l.250) et contrôlé taille par taille par `validate.py`.
  Ce n'est pas le `favicon.ico` (3 tailles), bon choix.
- `Icon Id="YourCutIcon.ico"` + `ARPPRODUCTICON` : icône correcte dans
  « Applications installées ». Chemin passé par `-d IconPath`, refus
  si absent — mais **après** le point de sortie `-StageOnly` (l.251-252
  vs l.226) : un staging vert ne prouve pas l'icône.
- Raccourci menu Démarrer : `Advertise="yes"` sans attribut `Icon` ;
  il héritera de l'icône embarquée dans `yourcut-montage.exe`.
  L'embarquement d'une icône dans les exe Craft (des `.ico` existent
  sous `craft/*/assets/app-icon/`) n'a pas été vérifié ici : **non
  prouvé** que le raccourci et l'exe affichent le logo YourCut plutôt
  que l'icône amont ou générique.
- Pas d'icône de ProgId (voir §2), pas de raccourci Bureau (choix
  acceptable, à assumer), pas d'écran de fin avec lancement de l'app.

## 6. Staging : risques de faux vert

Le test se présente honnêtement (« Ne prouve ni MSI, ni WiX, ni
lancement GUI », `test-build-installer.ps1` l.4-5), mais la chaîne
autour peut quand même produire du vert trompeur :

1. **Contrôle binaire minimal** : `Stage-Binary` n'exige que non-vide
   + magic `MZ` (l.84-88). Le test le démontre : 6 faux exe de
   4 octets (`4D 5A 90 00`) passent le staging complet. Aucune
   vérification d'architecture (x64), de taille plausible, ni
   d'exécution — contrairement au job build du workflow qui lance
   chaque CLI (`--version`/`--help`) et à l'assemblage qui relance
   `filmcraft-cli`. Un exe x86 ou tronqué passerait le staging et ne
   casserait qu'à l'installation/lancement.
2. **`-StageOnly` sort avant tout ce qui peut casser** (l.226-230) :
   ni présence WiX/extension, ni icône, ni compilation du `.wxs`
   versionné (le test ne parse que le fragment généré, en XML), ni
   RTF/culture. Vert staging ≠ MSI constructible.
3. **Porte `validate.py` contournable** : si `python` est absent, le
   script se contente d'un `Write-Warning` et emballe quand même
   (l.56-62). En CI Windows, `python` existe en principe, mais la
   porte « ne jamais emballer un packaging incohérent » n'est pas
   fail-closed.
4. **Test non câblé en CI** : `test-build-installer.ps1` n'est appelé
   par aucun workflow (seule mention : la liste de chaînes de
   `validate.py`). Le job validate ne lance que
   `scripts/validate-packaging.sh`. Le staging Windows n'est donc
   exercé que manuellement, sous Windows.
5. **Assertions partielles** : le test vérifie 6 exe renommés,
   LICENSE/NOTICE/THIRD-PARTY/LICENSES-Apache présents dans le staging
   et 3 sources du fragment (`yourcut-effets.exe`,
   `yourcut-audio-cli.exe`, `THIRD-PARTY.md`) + `FeatureRef Main`.
   Il ne vérifie pas les nœuds `LICENSE`/`NON-SIGNE.txt` du fragment,
   ni le nombre de fichiers `LICENSES/` rattachés, ni l'unicité des
   `Component Id`, ni que le fragment + `.wxs` compilent ensemble.
6. Points sains à conserver : refus si nom interne et nom visible
   coexistent (ambiguïté), refus version non numérique et binaire
   manquant testés, staging conservé en cas d'échec `wix build`
   (diagnostic), supprimé seulement après succès complet.

## 7. SHA256SUMS

Prouvé statiquement :

- Après build, empreinte du MSI par `Get-FileHash` SHA256, minuscules,
  ligne `<hash>  <nom-du-msi>` (deux espaces, format `sha256sum`),
  écrite dans `dist/SHA256SUMS` (l.264-266) ; refus si MSI absent/vide.
- En amont, le workflow vérifie le `SHA256SUMS` de chaque app avant
  aplatissement (`sha256sum -c`, l.279) : la chaîne d'intégrité
  build → assemblage est réelle. Le résumé du job affiche le
  `SHA256SUMS` final (l.349-357), artefact retenu 14 jours.

Limites :

- **La « revérification » ne relit pas le fichier** : le script
  re-hache le MSI et compare à la variable (l.267-268), il ne parse
  pas `SHA256SUMS`. Une écriture tronquée/encodée de travers passerait.
- **Fins de ligne** : `Set-Content -Encoding ASCII` sous pwsh écrit en
  CRLF ; un `sha256sum -c` sous Linux lirait alors un nom de fichier
  suffixé `\r` et échouerait. Non vérifié sur artefact réel — à
  tester, et le cas échéant écrire en LF explicite.
- **Couverture partielle** : seul le MSI est haché. `NON-SIGNE.txt`
  (et un éventuel `.wixpdb`, §1) partent dans l'artefact sans
  empreinte. Acceptable si assumé, mais l'utilisateur ne peut vérifier
  que le MSI.
- Aucune empreinte n'est consignée dans le dépôt : conforme au constat
  de `preuve-msi-windows.md` (asset et hash à recopier depuis
  l'artefact réel, toujours en attente).

## 8. Non vérifié, explicitement

- Aucun MSI réel inspecté (absent localement) : contenu installé,
  tables MSI, `.wixpdb` présent ou non, texte de l'écran de licence,
  comportement per-user/per-machine, SmartScreen constaté.
- Installation, désinstallation, upgrade même version, double-clic
  `.yourcut`, icônes affichées (raccourci, exe, ARP, ProgId) sur un
  Windows réel : **non vérifiés**.
- Icône embarquée dans les exe Craft : non vérifiée.
- CRLF de `SHA256SUMS` et son `sha256sum -c` sous Linux : non vérifiés.
- Run `50809869740` et asset Windows de la pré-release : hors de cet
  audit, toujours non sourcés localement (voir preuve dédiée).

## 9. Corrections recommandées, par priorité

1. **P1 — Association** : ajouter `<Verb Id="open" Command="Ouvrir"
   TargetFile="YourCutExe" Argument="&quot;%1&quot;" />` (ou équivalent
   WiX 5) au ProgId, icône de ProgId via un `Icon` dédié sans
   retomber dans WIX0094, et décider pour `.yourcut-effets` /
   `.yourcut-audio`. Garde dans `validate.py` (ProgId + Verb présents).
2. **P1 — Licence fr-fr** : RTF français généré depuis `LICENSE`,
   `WixUILicenseRtf`, `-culture fr-fr` au `wix build`, garde
   `validate.py`.
3. **P2 — Faux vert staging** : fail-closed si `python` absent ;
   contrôle PE minimal (machine x64 dans l'en-tête) en plus du magic
   MZ ; câbler `test-build-installer.ps1` dans le job validate ou un
   job Windows léger ; assertions fragment complètes (LICENSE,
   NON-SIGNE, compte LICENSES).
4. **P2 — Reproductibilité** : exiger WiX/extension 5.0.2 même si
   présents (vérifier `wix --version`), `-pdbtype none` ou exclure le
   pdb de l'upload.
5. **P3 — SHA256SUMS** : écrire en LF, revérifier en relisant le
   fichier, décider de hacher aussi `NON-SIGNE.txt`.

## Méthode

Lecture intégrale de `packaging/windows/build-installer.ps1`,
`yourcut.wxs`, `test-build-installer.ps1`,
`.github/workflows/release-test.yml`,
`docs/catalogue/preuve-msi-windows.md` et du skill
`evidence-based-completion` ; `grep` statiques (RTF, culture, ProgId,
Verb, pdb, appels du test) ; parsing Python de l'en-tête des `.ico` ;
`ls`/`head` de `LICENSE`/`NOTICE`/`LICENSES/` ; lecture ciblée de
`packaging/identity.json` et des sections Windows/icône de
`packaging/validate.py`. Aucun build, aucun téléchargement, aucune
écriture hors du présent fichier.
