# Plan — obtenir la preuve MSI Windows réelle (2026-12-21)

Plan seulement : aucun téléchargement, aucun commit/push, aucun MCP
dans l'exécution de ce plan-ci. Il décrit comment passer de l'état
actuel — « build rapporté prouvé côté coordinateur, asset et
empreinte non sourcés localement » (`docs/catalogue/preuve-msi-windows.md`)
— à une preuve complète : asset exact + SHA256 + run d'origine +
installation réelle sur Windows. Rien n'est inventé : tout ce qui
n'est pas encore lu sur la source est marqué « à relever ».

## 0. État de départ (sourcé localement, 2026-12-21)

- Aucun `*.msi`, aucune empreinte MSI, aucune occurrence du run
  `50809869740` dans le dépôt ni `.cache/` (`preuve-msi-windows.md` §1).
  Le numéro de run vient du rapport du coordinateur : **à vérifier**,
  ni confirmé ni infirmé.
- Nom **attendu par le script** (motif, pas asset prouvé) :
  `yourcut-<version>-windows-x86_64-non-signe.msi`
  (`packaging/windows/build-installer.ps1` l.17, l.50), accompagné de
  `SHA256SUMS` + `NON-SIGNE.txt` dans le même `dist/`.
- Artefact Actions **attendu** (motif) :
  `yourcut-<version>-windows-x86_64-non-signe`, rétention **14 jours**
  (`.github/workflows/release-test.yml` l.365-368). Le workflow ne
  publie **aucune** GitHub Release : un asset de pré-release
  `v0.1.0-test`, s'il existe, a été ajouté par une autre route et
  doit être prouvé séparément.
- `docs/release-notes-v0.1.0-test.md` dit encore Windows « absent de
  cette pré-release » : ne pas corriger ces notes avant l'étape 2.
- Trous statiques connus à tester à l'installation
  (`audit-packaging-windows.md`) : association `.yourcut` sans verbe
  d'ouverture, écran de licence WiX sans RTF fr-fr, portée
  `perUserOrMachine` visant `ProgramFiles6432Folder`, `.wixpdb`
  possiblement embarqué dans l'artefact, `SHA256SUMS` possiblement
  en CRLF.

## 1. Étape A — Métadonnées du run (lecture seule, aucun téléchargement d'asset)

But : prouver que le run rapporté existe, est vert, et quel commit
il a construit. Commandes à exécuter par le coordinateur (auth `gh`
déjà en place, dépôt public `deathminecraftyt-a11y/YourCut-ai`) :

```sh
gh run view 50809869740 --repo deathminecraftyt-a11y/YourCut-ai \
  --json databaseId,workflowName,event,status,conclusion,headSha,headBranch,createdAt,updatedAt,url
gh run view 50809869740 --repo deathminecraftyt-a11y/YourCut-ai --json jobs
gh api repos/deathminecraftyt-a11y/YourCut-ai/actions/runs/50809869740/artifacts \
  --jq '.artifacts[] | {name, size_in_bytes, expired, expires_at, digest}'
```

À relever tels quels (copier-coller, jamais retaper de mémoire) :

- `workflowName` (attendu « Release test (installeurs non signés) »),
  `event` (attendu `workflow_dispatch`), `conclusion`, `headSha`
  complet, dates UTC, URL du run.
- Par job : nom, `conclusion`, en particulier le job d'assemblage
  Windows et l'étape « MSI Windows non signé + SHA256SUMS ».
- Artefacts : nom exact, `size_in_bytes`, `expired`, `expires_at`,
  `digest` si l'API le fournit.

Critères d'arrêt :

- Run introuvable / `conclusion` ≠ `success` / job Windows non vert :
  le rapport « MSI prouvé » tombe ; consigner l'état réel, ne pas
  chercher un autre run au hasard (demander au coordinateur).
- Artefact Windows `expired: true` ou `expires_at` passé : la preuve
  par cet artefact est perdue ; il faudra un nouveau run (décision
  coordinateur, minutes Actions) — le dire avant tout le reste.
- `headSha` différent du commit attendu : l'asset, même vert, ne
  prouve pas le code courant ; le noter comme limite.

Preuve à déposer : sorties JSON brutes dans le dossier de preuve
(§5), pas seulement un résumé.

## 2. Étape B — Asset exact de la pré-release (métadonnées d'abord)

```sh
gh release view v0.1.0-test --repo deathminecraftyt-a11y/YourCut-ai \
  --json tagName,isPrerelease,publishedAt,url,assets
gh api repos/deathminecraftyt-a11y/YourCut-ai/releases/tags/v0.1.0-test \
  --jq '.assets[] | {name, size, digest, browser_download_url, created_at, updated_at}'
```

À relever : nom **exact** de l'asset `.msi` (s'il existe), `size` en
octets, `digest` (`sha256:…` fourni par GitHub), dates, et la
présence d'un asset `SHA256SUMS` / `NON-SIGNE.txt` côté Windows.

- Si aucun `.msi` dans la pré-release : c'est un fait, pas un échec
  du plan. La preuve repose alors uniquement sur l'artefact Actions
  de l'étape A, et les notes de release restent exactes telles
  quelles. Ne jamais écrire « asset de release » pour un artefact.
- Si le `.msi` existe : vérifier que son `created_at` est cohérent
  avec le run de l'étape A (même jour, après la fin du run) ; sinon,
  provenance à expliquer avant de lier asset ↔ run.

## 3. Étape C — SHA256 par triple recoupement (téléchargement = étape séparée, sur accord)

Le téléchargement n'a pas lieu dans ce plan ; il est l'étape
suivante, autorisée explicitement, une seule fois, dans un dossier
de preuve hors dépôt (ne pas committer le MSI). Trois valeurs
indépendantes doivent coïncider caractère pour caractère :

1. `digest` GitHub de l'asset (étape B) ou de l'artefact (étape A) ;
2. ligne du `SHA256SUMS` livré à côté du MSI (contenu relu, pas
   résumé) — noter au passage les fins de ligne (CRLF ?) et si
   `sha256sum -c` passe sous Linux ;
3. empreinte recalculée localement sur le fichier téléchargé :

```sh
sha256sum yourcut-<version>-windows-x86_64-non-signe.msi   # Linux
# ou sous Windows : Get-FileHash .\<nom-exact>.msi -Algorithm SHA256
```

- Toute divergence = arrêt : ne pas installer, ne pas « corriger »
  le `SHA256SUMS`, signaler les trois valeurs telles quelles.
- Relever aussi la taille exacte en octets et la comparer à
  `size`/`size_in_bytes` des étapes A/B. La taille « ~75 Mo »
  rapportée par le coordinateur n'est pas une preuve tant qu'elle
  n'est pas relue ici.
- Lister le contenu complet de l'artefact/`dist/` : présence d'un
  `.wixpdb` ou de fichiers hors `SHA256SUMS` = à consigner
  (couverture d'empreinte partielle, cf. audit §7).

## 4. Étape D — Installation réelle sur Windows (la seule preuve qui compte pour l'utilisateur)

Environnement : Windows 10/11 x64 réel ou VM propre avec snapshot
avant installation, compte standard **et** compte admin (la portée
`perUserOrMachine` doit être prouvée dans les deux cas), aucun
YourCut préinstallé. Capturer chaque écran ; journal MSI verbeux :

```powershell
msiexec /i .\<nom-exact>.msi /L*v install-yourcut.log
echo $LASTEXITCODE   # 0 = OK, 3010 = OK + redémarrage requis, autre = échec à consigner
```

Checklist, chaque point = capture ou sortie réelle, pas « vu » :

1. SmartScreen : avertissement constaté (MSI non signé), texte exact
   capturé, chemin « Informations complémentaires → Exécuter quand
   même » fonctionnel.
2. Assistant WiX : écrans capturés, **texte de l'écran de licence
   relevé mot pour mot** (trou RTF fr-fr connu : dire ce qui
   s'affiche réellement), choix du dossier, portée proposée.
3. Fichiers installés listés (`Get-ChildItem -Recurse` du dossier
   d'installation) : 6 exe attendus d'après `packaging/identity.json`
   — `yourcut-montage.exe`, `yourcut-montage-cli.exe`,
   `yourcut-effets.exe`, `yourcut-effets-cli.exe`,
   `yourcut-audio.exe`, `yourcut-audio-cli.exe` — plus `LICENSE`,
   `NOTICE`, `THIRD-PARTY.md`, `NON-SIGNE.txt`, `LICENSES/` ; aucun
   nom interne (`filmcraft`, `effectcraft`, `soundcraft`) visible.
4. Lancement réel : raccourci menu Démarrer → GUI Montage ouverte,
   capture d'écran, icône affichée (raccourci + « Applications
   installées ») ; chaque CLI répond (`--version` ou `--help`,
   sorties copiées).
5. Association `.yourcut` : double-clic sur un fichier de test —
   résultat attendu d'après l'audit : échec ou choix d'application
   (aucun verbe déclaré). Consigner le comportement réel, ne pas le
   masquer.
6. Registre/ARP : entrée « YourCut AI by Quantum », éditeur Quantum,
   version, icône ; clés `App Paths\yourcut-montage.exe` et
   `Software\Quantum\YourCut\InstallDir` présentes (cf. `yourcut.wxs`).
7. Réinstallation même version (upgrade `AllowSameVersionUpgrades`)
   puis désinstallation complète : code de sortie, dossier et
   raccourci retirés, journal `uninstall-yourcut.log`. Tester aussi
   le message de downgrade si une version supérieure fictive est
   disponible, sinon le marquer non vérifié.
8. Répéter 2-4 en portée per-user (compte standard, sans élévation) :
   succès, échec ou redirection — le comportement réel tranche la
   question laissée ouverte par l'audit.

## 5. Dossier de preuve et consignation

Un seul dossier, nommé par run + version, contenant : JSON bruts des
étapes A/B, `SHA256SUMS` relu, les trois empreintes de l'étape C,
journaux `msiexec`, captures numérotées, liste des fichiers
installés, sorties CLI. Puis seulement :

- Mettre à jour `docs/catalogue/preuve-msi-windows.md` (verdict +
  valeurs exactes copiées), `docs/progress.md` (run, commit,
  résultat) et, si l'asset de release existe, les notes
  `v0.1.0-test` (nom exact + empreinte). Aucune de ces mises à jour
  avant que les valeurs soient relues sur la source.
- Formuler le verdict au niveau réellement atteint : « MSI construit
  (run …, vert) » ≠ « asset publié » ≠ « installé et lancé sur
  Windows réel ». Chaque niveau exige son étape ci-dessus.

## 6. Critic-loop — faux verts à exclure

- Un run vert prouve un build, pas une installation : sans l'étape D,
  « installeur fonctionnel » reste interdit.
- Le résumé de job (`$GITHUB_STEP_SUMMARY`) recopie `SHA256SUMS` :
  ce n'est pas une source indépendante de l'empreinte ; seuls le
  `digest` GitHub et le recalcul local le sont.
- Artefact Actions ≠ asset de release : confondre les deux a déjà
  produit des notes fausses dans les deux sens (absent/présent).
- Rétention 14 jours : chaque jour d'attente rapproche l'expiration ;
  vérifier `expires_at` (étape A) **avant** de planifier l'étape D.
- Le test de staging (`test-build-installer.ps1`, faux exe) et
  `validate.py` ne prouvent ni WiX ni le MSI : ne pas les citer
  comme preuve d'installeur.
- Qu'est-ce qui ferait échouer ceci chez l'utilisateur ? SmartScreen
  sans chemin de contournement compris, licence illisible/anglaise à
  l'acceptation, double-clic `.yourcut` mort, installation per-user
  en échec silencieux. L'étape D teste exactement ces quatre points.

## 7. Non vérifié à l'issue de ce plan (explicitement)

- Existence, résultat et commit du run `50809869740` : à relever
  (étape A). Nom exact, taille et SHA256 du MSI : à relever
  (étapes B/C). Aucune valeur n'est affirmée ici.
- Installation, lancement GUI, SmartScreen, désinstallation sur
  Windows réel : non vérifiés (étape D non exécutée).
- Ce plan n'a rien téléchargé, rien installé, rien publié ; il
  s'appuie uniquement sur `preuve-msi-windows.md`,
  `audit-packaging-windows.md`, `packaging/windows/build-installer.ps1`,
  `packaging/windows/yourcut.wxs`, `packaging/identity.json`,
  `.github/workflows/release-test.yml` et
  `docs/release-notes-v0.1.0-test.md` relus le 2026-12-21.
