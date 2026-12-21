# Plan corrections packaging Windows (2026-12-21)

Plan d'exécution, aucun code modifié ici. Sources :
`audit-packaging-windows.md` (audit statique), `preuve-msi-windows.md`
(preuve MSI absente localement), `notices-bundle-gate.md` (garde
prototype non câblée). Méthode : skill `root-cause-debugger` — pour
chaque chantier : reproduire d'abord, hypothèses classées, correction
à la racine, test de non-régression, preuve sur la surface réelle.
Un chantier sans reproduction n'est pas « corrigé ».

## Ordre d'exécution et dépendances

1. **P1-A Association `.yourcut`** (Verb + icône ProgId) — indépendant.
2. **P1-B Licence RTF fr-fr** — indépendant, mais touche le même
   `yourcut.wxs` que P1-A : sérialiser les écritures sur ce fichier,
   un seul auteur à la fois, relecture croisée avant build.
3. **P1-C Staging faux vert** — avant tout nouveau build de preuve :
   sans lui, un vert ne prouve rien.
4. **P1-D WiX reproductible + pdb** — avant le build de preuve, sinon
   l'artefact prouvé n'est pas reproductible.
5. **P1-E SHA256SUMS CRLF** — avec P1-D, même script
   `build-installer.ps1` : un seul passage, tests groupés.
6. **P1-F Preuves Windows réel** — en dernier, sur l'artefact produit
   après A→E. Aucune preuve antérieure (run rapporté, staging) ne
   dispense de F.

Règle transverse : chaque chantier livre (a) la reproduction du
défaut avant correction, (b) la correction minimale à la racine,
(c) un garde-fou automatisé qui aurait attrapé le défaut
(`packaging/validate.py` ou test), (d) la preuve après correction.
Pas de build/téléchargement/commit/push sans l'autorisation du
coordinateur (minutes GitHub Actions épuisées, cf. mémoire projet).

---

## P1-A — Association `.yourcut` : Verb + icône ProgId

**Cause racine (audit §2)** : `ProgId YourCut.Project` + `Extension`
déclarés sans aucun `Verb` → pas de `shell\open\command`, double-clic
sans commande. Icône ProgId retirée après WIX0094 (commit `0172595`)
sans remplacement. Extensions sœurs `.yourcut-effets`/`.yourcut-audio`
déclarées dans `identity.json`, non associées. `validate.py` ne lit
ni ProgId ni Extension : aucun garde-fou.

**Reproduire d'abord** : sur Windows réel ou VM, installer le MSI
actuel, double-cliquer un `.yourcut` témoin, noter le comportement
exact (sélecteur d'app ? erreur ? rien) et l'icône affichée. Sans
Windows disponible, reproduction statique minimale : grep `Verb`
absent du `.wxs` + dump des tables MSI si un MSI est fourni — mais
étiqueter « reproduction statique, pas comportementale ».

**Hypothèses à éliminer pour WIX0094** (avant de remettre une icône) :
1. Icône ProgId pointant un `Icon` non déclaré / Id dupliqué avec
   `YourCutIcon.ico` (ARP) — vérifier l'historique du commit.
2. Chemin d'icône relatif non résolu au build (variable `IconPath`
   non utilisée pour le ProgId).
3. Format `.ico` refusé (peu probable : 9 tailles PNG 32 bpp validées
   par `validate.py`, audit §5).

**Correction à la racine** (fichier : `packaging/windows/yourcut.wxs`) :
- Ajouter au ProgId : `<Verb Id="open" Command="Ouvrir"
  TargetFile="YourCutExe" Argument="&quot;%1&quot;" />` (ou
  équivalent WiX 5 vérifié contre la doc de la version épinglée).
- Icône ProgId via un `Icon` dédié (Id distinct de l'ARP), cause
  WIX0094 comprise et consignée — pas de contournement aveugle.
- Décision explicite (coordinateur) pour `.yourcut-effets` et
  `.yourcut-audio` : associer (ProgId + Verb + icône chacun) ou
  exclure en le documentant dans `identity.json`/notes. Pas de
  silence.
- Garde-fou : `validate.py` exige ProgId + Verb `open` + icône pour
  chaque extension déclarée associée ; test négatif (retirer le Verb
  d'une copie → refus).

**Acceptation** : double-clic `.yourcut` ouvre le projet dans
`yourcut-montage.exe` sur Windows réel (preuve P1-F), icône YourCut
visible dans l'Explorateur, désinstallation retire l'association,
upgrade ne la casse pas. Non prouvé tant que F n'a pas tourné.

## P1-B — Licence RTF fr-fr

**Cause racine (audit §3)** : aucun `.rtf`, aucun `WixUILicenseRtf`,
aucun `-culture fr-fr` ; seul `Language="1036"` sur le `Package`.
L'écran d'acceptation de `WixUI_InstallDir` afficherait donc un texte
par défaut de l'extension UI, pas la licence YourCut (no-sale
permanent, cœur du produit) — écart présentation ↔ `LICENSE` installé
(en anglais).

**Reproduire** : lancer l'installeur actuel jusqu'à l'écran de
licence, capturer le texte affiché (ou, à défaut de Windows, prouver
statiquement l'absence de RTF/culture — déjà fait par l'audit,
à re-vérifier après correction).

**Correction à la racine** :
- Générer `packaging/windows/licence-fr.rtf` depuis le texte français
  de la licence (source unique : ne pas maintenir deux textes qui
  divergent ; si `LICENSE` reste la source anglaise, décider quelle
  version fait foi et le dire dans le RTF et les notes).
- `WixVariable WixUILicenseRtf` pointant ce fichier ; `-culture
  fr-fr` dans l'appel `wix build` (`build-installer.ps1`).
- Vérifier que le reste de l'UI suit la culture (boutons, messages,
  message de downgrade déjà en français) — pas seulement la licence.
- Garde-fou `validate.py` : RTF présent, non vide, contient le crédit
  « Based on YourCut AI by Quantum, created by Nlox. » et
  l'interdiction de vente ; `-culture fr-fr` présent dans le script.
  Test négatif : RTF absent → refus.

**Acceptation** : capture de l'écran de licence en français sur
Windows réel (P1-F), texte identique à la source déclarée, case
d'acceptation fonctionnelle. Cohérence avec `LICENSE`/`NOTICE`
installés vérifiée par la garde notices (voir P1-F).

## P1-C — Staging faux vert

**Cause racine (audit §6)** : quatre faiblesses qui se cumulent —
contrôle binaire = non-vide + magic `MZ` (6 faux exe de 4 octets
passent), `-StageOnly` sort avant WiX/icône/compilation du `.wxs`,
porte `validate.py` contournable si `python` absent (warning seul),
test non câblé en CI et assertions partielles.

**Reproduire** : lancer `test-build-installer.ps1` actuel et montrer
le vert avec faux exe ; montrer le staging vert avec icône absente ;
montrer le passage sans `python`. Ces trois verts sont le bug.

**Correction à la racine** (`build-installer.ps1`,
`test-build-installer.ps1`, workflow) :
1. Fail-closed : `python` absent → échec, pas warning.
2. Contrôle PE minimal dans `Stage-Binary` : en-tête PE parsé,
   machine x64 (`0x8664`) exigée, taille plausible ; le faux exe de
   4 octets doit être refusé (nouveau test négatif). L'exécution
   `--version` reste au job build, ne pas la dupliquer sans raison.
3. `-StageOnly` vérifie aussi : présence icône (9 tailles), présence
   RTF fr-fr (P1-B), parsing XML du `.wxs` versionné **et** du
   fragment, unicité des `Component Id`, compte des fichiers
   `LICENSES/` rattachés = compte du staging, nœuds `LICENSE` et
   `NON-SIGNE.txt` présents dans le fragment.
4. Câbler `test-build-installer.ps1` en CI (job validate ou job
   Windows léger) — décision coût minutes GitHub à valider par le
   coordinateur ; en attendant, le lancer manuellement et consigner.
5. Conserver les points sains : refus ambiguïté nom interne/visible,
   staging conservé après échec `wix build`.

**Acceptation** : les trois reproductions ci-dessus échouent
maintenant avec des messages clairs ; le staging avec vrais binaires
reste vert ; tests négatifs ajoutés couvrent chaque refus nouveau.
Étiquette honnête maintenue : staging vert ≠ MSI prouvé.

## P1-D — WiX reproductible + pdb

**Cause racine (audit §1)** : épinglage conditionnel — WiX 5.0.2 et
`WixToolset.UI.wixext/5.0.2` installés seulement si absents ; un
`wix` préinstallé d'autre version est accepté tel quel. Pas de
`-pdbtype none` : un `.wixpdb` peut partir dans l'artefact
(`dist/` uploadé en bloc), hors `SHA256SUMS`.

**Reproduire** : `wix --version` sur la machine de build vs 5.0.2 ;
lister `dist/` d'un build réel et chercher `*.wixpdb` (absent
localement aujourd'hui : à constater au premier build, pas à supposer).

**Correction à la racine** (`build-installer.ps1`, workflow) :
- Exiger la version exacte : vérifier `wix --version` et la version
  de l'extension UI ; version différente → échec explicite (ou
  installation épinglée forcée), jamais acceptation silencieuse.
  Consigner les versions utilisées dans le log du job.
- `-pdbtype none` au `wix build`, **ou** exclusion du pdb de
  l'upload + décision documentée. Préférence : `none`, artefact =
  MSI + SHA256SUMS + NON-SIGNE.txt, rien d'autre.
- Bonus même passage si coût nul : bornes version MSI
  (255.255.65535) contrôlées tôt, aligner les `case` du workflow sur
  le regex du script (échec tardif actuel, audit §1) ; hypothèse
  d'ordre `identity.json` gardée par `validate.py`
  (`binaries[0]` = montage, pas seulement présent).

**Acceptation** : deux builds sur machines/états différents avec
versions consignées identiques ; `dist/` sans pdb ; un `wix` de
mauvaise version fait échouer le build avant compilation.

## P1-E — SHA256SUMS CRLF

**Cause racine (audit §7)** : `Set-Content -Encoding ASCII` sous pwsh
écrit en CRLF ; `sha256sum -c` sous Linux lirait un nom suffixé `\r`
et échouerait. De plus la « revérification » re-hache le MSI sans
relire le fichier : une écriture tronquée/mal encodée passerait.
Couverture : seul le MSI est haché, `NON-SIGNE.txt` non.

**Reproduire** : sur un `SHA256SUMS` produit par le script actuel,
`file`/`od -c` pour constater CRLF, puis `sha256sum -c` sous Linux
sur le MSI correspondant. Si aucun artefact réel n'est disponible,
reproduire l'écriture seule dans un dossier temporaire (même
commande, fichier témoin) — étiqueter comme reproduction d'écriture,
pas d'artefact.

**Correction à la racine** (`build-installer.ps1`) :
- Écriture LF explicite (pas de dépendance au défaut pwsh), format
  `<hash>  <nom>` inchangé.
- Revérification en **relisant** `SHA256SUMS` : parser la ligne,
  comparer hash et nom au MSI présent ; échec si illisible.
- Décision documentée : hacher aussi `NON-SIGNE.txt` ou assumer
  « seul le MSI est vérifiable » dans les notes de release.
- Garde-fou : test qui écrit puis relit et vérifie l'absence de `\r`.

**Acceptation** : `sha256sum -c SHA256SUMS` vert sous Linux sur
l'artefact réel téléchargé (P1-F), fichier en LF prouvé par `od -c`
ou équivalent consigné.

## P1-F — Preuves Windows réel

**Cause racine (preuve-msi-windows.md)** : aucun MSI, aucune
empreinte, aucun run sourcé localement ; build « rapporté prouvé
côté coordinateur », installation Windows réelle jamais vérifiée.
Les documents locaux décrivent encore le MSI comme absent/en debug.
Tant que F n'est pas fait, formulation obligatoire : « build rapporté
prouvé côté coordinateur, empreinte et asset non sourcés localement,
installation Windows réelle non vérifiée ».

**Protocole** (après A→E, sur l'artefact du build corrigé) :
1. **Artefact** : nom exact du MSI, taille, SHA256 recopiés depuis
   l'asset réel et son `SHA256SUMS` (vérifié par `sha256sum -c`
   sous Linux, P1-E) ; run d'origine (numéro, résultat, commit)
   consigné dans `docs/progress.md`. Aucun hash inventé ni recopié
   d'un rapport sans l'asset.
2. **Contenu** : listing du MSI installé/extrait passé à la garde
   notices (`notices-bundle-gate.md`, canal `windows-msi`) : 13
   chemins sous préfixe unique + hashes des 10 épinglés. C'est le
   câblage réel de la garde, jusqu'ici prototype sur fixtures.
   Échec = refus de distribution, pas avertissement.
3. **Installation** : Windows réel (ou VM déclarée comme telle),
   les deux portées (`perUserOrMachine` + Program Files +
   `WixUI_InstallDir`, audit §1 : élévation/échec/redirection à
   constater, pas à supposer), SmartScreen constaté et capturé
   (non signé assumé), écran licence fr-fr capturé (P1-B).
4. **Fonctionnel** : lancement GUI, raccourci Démarrer (icône réelle
   de l'exe, audit §5 non prouvé), icône ARP, double-clic
   `.yourcut` (P1-A) + icône ProgId, extensions sœurs selon décision.
5. **Cycle de vie** : upgrade même version, downgrade (message FR),
   désinstallation propre (association retirée, pas de résidu),
   réinstallation.
6. **Consignation** : résultats datés, captures, versions Windows et
   WiX, dans un rapport de preuve ; mise à jour **ensuite seulement**
   des notes de release (`release-notes-v0.1.0-test.md` dit encore
   Windows absent) et de la matrice (compatibilité Windows « codée
   non prouvée » → prouvée, ou écart consigné).

**Acceptation** : chaque point ci-dessus a une sortie réelle
(capture, log, hash) ou est explicitement listé non vérifié. Un
point en échec rouvre le chantier correspondant (A→E) par cause
racine, pas par rustine dans le rapport.

## Hors périmètre / décisions coordinateur

- Signature de code : hors périmètre test, non signé assumé partout.
- Raccourci Bureau, écran de fin avec lancement : choix à assumer ou
  ajouter, pas des bugs.
- Câblage CI du test staging et tout nouveau run GitHub : coût
  minutes, décision coordinateur.
- Suffisance juridique du bundle notices et version de licence
  faisant foi (FR vs EN) : coordinateur/juriste, pas ce plan.
- Aucun commit/push/build/téléchargement dans le cadre du présent
  plan ; chaque chantier s'exécute sur autorisation, zones de
  fichiers réservées dans le journal partagé.
