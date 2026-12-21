# QA critique — plan corrigé de sauvegarde hors VM YourCut

Relecture adversariale (skill `critic-loop`) du 2026-12-21, lecture seule hors ce
fichier. **Aucun upload, aucun commit, aucun push.** Sources relues :
`plan-corrections-sauvegarde.md` (le plan corrigé), `qa-plan-sauvegarde-hors-vm.md`
(la QA initiale, 3 P0 / P1-1 à P1-6 / P2) et `plan-sauvegarde-hors-vm.md` (le plan
initial), plus mesures fraîches ci-dessous. Aucune valeur de secret n'a été
affichée ni copiée ; l'identité git n'a été vérifiée qu'en présence/absence.

## Verdict

Le plan corrigé **ferme correctement, en principe, les 3 P0 et l'essentiel des
P1/P2 de la QA initiale** : embranchement R1/R2 avant tout push, tar des exclus
indissociable du bundle, mécanique d'intégration réelle (I1/I2), partition par
règles avec RELIQUAT = 0 prouvé par script, scan nommé, portes G0–G7,
restauration d'essai du bundle re-téléchargé avec checkout explicite. C'est un
vrai progrès structurel.

**Mais il n'est pas encore exécutable tel quel** : trois défauts nouveaux ou
résiduels (P0-A à P0-C ci-dessous) font que l'exécution littérale peut encore
committer du contenu non scanné, produire une « preuve » de restauration
invérifiable après perte de la VM, et laisser hors périmètre tout ce qui est
ignoré par git. À corriger dans le plan avant G0, pas pendant l'exécution.

## Preuves fraîches (mesurées pendant cette QA, état toujours mouvant)

- HEAD inchangé : `1709a719e73be2a49dd67ceb7f538b074afbe290`, 211 modifiés
  (` M`), 0 stagé, 0 stash, 1 seule branche locale (`main`), 1 seul worktree.
  Porcelain `--untracked-files=all` : **1 250** au premier comptage de cette
  QA, **1 253** quelques minutes plus tard (1 042 non suivis) — les compteurs
  montent donc encore pendant la relecture, et ce fichier-ci ajoutera +1 en
  L9 dès son écriture. Les chiffres du plan corrigé (1 242, puis simulation
  1 247) sont déjà périmés, comme il l'annonce.
- **Re-simulation indépendante des règles de partition** sur l'arbre réel à
  1 253 entrées : EXCLU-PRIVÉ 36, L1 7, L2 5, L3 51/43/40, L4 28, L5 19,
  L6 18, L7 25, L8 661, L9 261 (contre 255 dans la simulation du plan),
  L10 39, L11 20 — somme 1 253, **RELIQUAT = 0**. Les règles partitionnent
  bien l'arbre actuel ; c'est le point fort du plan, vérifié.
- Statuts présents : uniquement ` M` et `??` (aucun supprimé, renommé,
  typechangé à ce jour). Aucun nom avec espace, tabulation, retour à la ligne
  ou caractère de glob ; chemin le plus long 80 caractères ; 0 collision de
  casse ; 30 fichiers vides et 11 exécutables confirmés ; seuls binaires par
  extension : 40 PNG (35 sous `docs/`, 5 icônes `yourcut/web/icons/`) + 1
  `.ico` ; les 2 fichiers sans extension sont `LICENSE` et `NOTICE`.
- **Fichiers ignorés : 50 513** (`git ls-files --others --ignored
  --exclude-standard`), hors porcelain donc hors partition : `craft/` 36 604
  (100 % sous des `target/`), `.cache/` 13 374 (venvs ~11 625, `bench-target`
  912, `yc-appearance` 549, `linux-install` 64, `shorts-phase0` 61, `craft`
  42, `home-fresh` 38, `models` 20, archive de sauvegarde incluse),
  `yourcut/` 533 (100 % `.pyc`), `packaging/` 2 (`.pyc`). La quasi-totalité
  semble régénérable, mais le plan ne le démontre que pour un seul fichier
  (l'archive `.cache/…tar.gz`) — voir P0-C.
- Workflows confirmés : `ci-yourcut.yml`, `licences.yml`, `packaging.yml` sur
  `push: branches: [main]` ; `release-test.yml` et `wasm-manuel.yml` en
  `workflow_dispatch` seul ; les 5 déclarent `permissions: contents: read`
  et certains téléversent des artefacts Actions (`upload-artifact`).
- Outils absents de la VM (vérifié par `command -v`) : `gitleaks`,
  `trufflehog`, `detect-secrets`, `pngcheck`, `exiftool`, `tesseract`,
  `age` ; `gpg` est présent. Le scan du plan exige donc des installations,
  pas seulement une exécution.
- `user.name` et `user.email` git sont définis (valeurs non lues) ;
  `commit.gpgsign` et `core.autocrlf` non définis ; aucun `.gitattributes`
  à la racine ; `.gitignore` non modifié par rapport à HEAD.

## Couverture de la QA initiale par le plan corrigé

| Point QA initiale | État dans le plan corrigé |
|---|---|
| P0-1 branche publique = publication | **Fermé** : R1/R2, accord sur manifeste, avant tout push |
| P0-2 bundle sans les exclus | **Fermé en principe** : tar des exclus + registres EXCLU/ABANDON ; mais voir P0-C (ignorés) |
| P0-3 merge lot par lot impossible | **Fermé** : I1 merge unique / I2 cherry-picks + table de hashes ; réserves P1-6 |
| P1-1 scan non spécifié | **Partiel** : procédure nommée, mais outil absent, export et allowlist flous (P1-2) |
| P1-2 `.gitignore` surestimé | **Partiel, avec erreur** : voir P1-1 |
| P1-3 publication contenu/licences | **Partiel** : accord sur liste, mais complétude des notices non vérifiée (P1-7) |
| P1-4 partition incomplète | **Fermé sur le porcelain** (re-vérifié RELIQUAT = 0) ; ignorés hors champ (P0-C) |
| P1-5 CI / `[skip ci]` | **Fermé** pour les déclencheurs ; réserves dispatch (P1-6) |
| P1-6 binaires par dossier | **Fermé** : exclusion par type ; réserves glob/extension (P1-3) |
| P2 manifeste, gel, ls-remote, restauration, B2, destination, cycle de vie, chiffres sans source | **Partiel** : portes G0–G7 réelles, mais preuve non durable (P0-B), gel TOCTOU (P0-A), chiffrement/clé non tranchés (P1-4) |

## P0 — bloquants avant exécution

### P0-A. Le gel ne tient pas jusqu'au staging : contenu non scanné committable

G0 prouve deux manifestes identiques à ≥ 5 minutes d'intervalle, mais rien ne
prouve que le gel **tient ensuite** pendant le scan (installation d'outils,
OCR/relecture de 35 PNG, tri des `/home/…/`) puis les 13 commits. Or les
compteurs montent encore en direct (1 250 → 1 253 pendant cette QA ; L9
255 → 261 depuis la simulation du plan) : des agents écrivent dans la zone
même du plan. Pire, G3 ne contrôle que des **comptes** (porcelain décroît du
compte du lot, `diff --cached --stat` relu) : un fichier modifié entre le
manifeste/scan et son `git add`, à compte constant, entre dans le commit
**sans avoir été scanné**, et le hash d'arbre consigné ne le révèle pas
puisqu'il est mesuré après coup. Même course pour la copie exportée du scan
(§Scan point 2) : la méthode d'export n'est pas définie, donc rien ne garantit
que la copie scannée = l'arbre committé. Correction exigée : soit un instantané
figé (copie de l'arbre inclus/exclu, ou worktree dédié) sur lequel scan et
commits opèrent, soit re-vérification du SHA-256 de chaque fichier du lot
**immédiatement avant** son staging et comparaison des hashes de blobs stagés
au manifeste, avec arrêt sur tout écart ; gel maintenu et re-prouvé jusqu'à
l'upload G4 terminé, pas seulement à G0.

### P0-B. La preuve de sauvegarde n'est dans aucun artefact, et G6 est impossible tel qu'écrit

Le manifeste d'état figé, les listes de partition, le script de partition
(`/tmp/partition.py`, hors dépôt), le rapport de scan, l'allowlist, les hashes
d'arbre par lot et les décisions signées sont « consignés » — mais le plan ne
dit **ni où, ni dans quel artefact**. Le bundle contient les commits, le tar
contient les exclus : ni l'un ni l'autre ne contient le manifeste auquel G6
compare la restauration. Si la VM disparaît, on récupère bundle + tar sans la
référence qui prouve qu'ils sont complets ; la sauvegarde serait restaurable
mais **inprouvable**, exactement ce que les portes G5–G6 veulent éviter.
S'ajoute une impossibilité littérale : « manifeste régénéré sur le clone =
manifeste d'état figé » ne peut pas tenir, car dans le clone les fichiers
committés sont propres (statut vide, pas ` M`/`??`), le lot de chaque fichier
n'est plus dérivable du statut, les ABANDON sont absents, l'archive `.cache/`
extraite est ignorée donc invisible au statut, et les tests G6 créent des
fichiers (`__pycache__` au minimum). L'exécutant devra improviser l'égalité —
donc l'affaiblir. Correction exigée : un **artefact de métadonnées** séparé
(manifeste, listes, script + version des règles, rapport de scan, décisions,
hashes d'arbre) téléversé avec les deux autres, son propre SHA-256 consigné
hors de lui-même (le manifeste ne peut pas contenir son propre hash) ; et une
définition exacte de la comparaison G6 en **projection** (chemin + SHA-256 du
contenu + mode git, statut exclu), ordre des contrôles fixé (statut du clone
avant les tests, ou nettoyage après).

### P0-C. « Exhaustif » ne couvre que le porcelain : 50 513 fichiers ignorés non classés

La partition est exhaustive sur `git status`, pas sur l'arbre de travail.
Les 50 513 fichiers ignorés mesurés ci-dessus ne sont ni dans un lot, ni dans
EXCLU-PRIVÉ, ni dans ABANDON — sauf l'unique archive `.cache/…tar.gz`
inventoriée à part. L'essentiel est visiblement régénérable (`target/`,
venvs, `.pyc` : ~49 700 fichiers), mais `.cache/` contient aussi des dossiers
dont le plan ne dit rien (`yc-appearance`, `linux-install`, `shorts-phase0`,
`home-fresh`, `models`, clones d'audit et preuves selon le commentaire du
`.gitignore`) : preuves de QA, binaires officiels ou poids de modèles
re-téléchargeables ou non, on ne sait pas. Exécuté littéralement, le plan
déclarerait « sauvegardé » un état dont une partie non classée disparaît avec
la VM — le P0-2 d'origine, déplacé des exclus vers les ignorés. Même angle
mort, en plus petit : l'état local non committé hors fichiers (config git,
hooks, index partiellement stagé par un autre agent) n'est ni inventorié ni
mis en porte, alors qu'il est à 0 aujourd'hui et peut changer. Correction
exigée : inventaire des ignorés **par classe** (dossier de premier niveau
sous `.cache/`, `target/`, `__pycache__`, modèles) avec verdict par classe —
régénérable justifié, versé au tar des exclus, ou ABANDON signé — et porte
G1 étendue : porcelain partitionné **et** classes ignorées classées, 0 classe
sans verdict. Les noms sensibles éventuels dans les ignorés se comptent, ne
s'affichent pas.

## P1 — risques à traiter dans le plan avant G0

### P1-1. Le plan corrigé se trompe sur le `.gitignore` réel

§Scan point 1 affirme que le `.gitignore` réel « ne couvre que `.env`,
`.env.*`, `credentials.json`, `*.token` ». C'est faux sur l'arbre actuel
(fichier non modifié) : il couvre aussi `*.pem`, `*.key`, `*.p12`, `*.pfx`,
`id_rsa*`, `id_ed25519*`, `service-account*.json`, `.envrc`, `*.keystore`,
`*.jks`, `.npmrc`, `.netrc`, les poids de modèles et `target/`. Les vrais
trous subsistent (`foo.env`, `prod.env.bak`, `credentials*` hors
`credentials.json`), mais une QA qui corrige un plan en introduisant un fait
faux affaiblit toutes ses autres mesures. Re-mesurer et citer le fichier, ou
ne rien affirmer dessus.

### P1-2. Scan : outil absent, export flou, historique non scanné

`gitleaks`, `pngcheck`/`exiftool` et `tesseract` sont absents : « version
épinglée, binaire vérifié par SHA-256 » suppose une source de téléchargement,
une confiance dans cette source et un droit d'installer — aucun n'est nommé,
et l'installation pendant le gel contredit P0-A. La « copie exportée du
périmètre inclus » n'a ni méthode (dotfiles ? fichiers supprimés ? liens ?),
ni permissions, ni nettoyage (une copie de plus des secrets éventuels, dans
`/tmp` partagé entre agents). L'allowlist « par empreinte de trouvaille » ne
définit pas l'empreinte. Les « longues chaînes base64/hexadécimales revues une
par une » n'ont ni seuil ni compte attendu — avec 307 JSON de rapports et des
hashes légitimes partout, c'est soit un travail énorme non chiffré, soit un
angle mort déguisé. Enfin le scan ne couvre que le périmètre nouveau : ni
l'historique déjà dans le bundle (messages de commit, anciens contenus), ni
les futurs messages de commit des 13 lots, ni l'identité committer (seul
l'e-mail d'auteur est mentionné ; `user.name`/`user.email` sont définis,
valeurs non vérifiées comme publiques ou non).

### P1-3. Règles de partition : sémantique de glob et attrape-tout silencieux

Les règles sont écrites en globs (`docs/**/*.png`, `LICENSES/**`) sans
langage d'implémentation : selon la bibliothèque, `docs/**/*.png` peut exiger
un sous-dossier et rater un PNG à la racine de `docs/` (qui partirait en L10,
committé), et la casse (`.PNG`) n'est pas tranchée. Les attrape-tout L7
(`yourcut/**`), L10 (`docs/**` non-PNG) et L11 absorbent silencieusement tout
nouveau sous-dossier, toute nouvelle extension, tout binaire futur
(`docs/rapport.pdf`, `yourcut/nouveau/secret.txt`) : RELIQUAT = 0 prouve la
couverture, pas la sûreté. Le tri des binaires par extension ne voit pas un
binaire sans extension ou renommé. Correction : règles définies en prédicats
exacts (préfixe + suffixe insensible à la casse), porte sur toute extension ou
tout sous-dossier de premier niveau absent de la liste gelée, et détection de
type par contenu pour les fichiers non texte. À l'inverse, les cas non
couverts tombent en RELIQUAT et bloquent — c'est bien, mais le critère
d'assignation manuelle (ex. futur `craft/Cargo.toml` partagé, `.gitignore`
modifié, fichier racine nouveau) n'est pas écrit.

### P1-4. Destination privée : chiffrement sans clé, compte sans preuve

Le chiffrement est « proposé » sans outil (`age` absent, `gpg` présent), sans
gestion de clé : une archive chiffrée dont la clé reste sur la VM, ou est
perdue, est une sauvegarde inutile ; une clé transmise par le chat est
interdite. Qui détient la clé, où, et le test de déchiffrement font partie de
G6 ou non ? De même, « réglages de partage vérifiés (privé par défaut prouvé) »
ne dit ni comment on le prouve via le connecteur, ni quel compte Drive/Dropbox
est visé (identité à vérifier avant upload), ni la taille du bundle attendu
face au quota, ni le nombre de cartes d'approbation (upload ×2 ou ×3 avec les
métadonnées P0-B, re-téléchargement, push éventuel). La deuxième copie sur le
même compte ne protège ni de la perte du compte ni d'une suppression
synchronisée ; les corbeilles/versions Drive/Dropbox conservent les secrets
après « suppression » — le cycle de vie doit le dire. Le re-téléchargement G5
sur la même VM crée une copie de plus à nettoyer.

### P1-5. Mécanique git et tar : cas non traités

- Statuts `D`/`R`/`T` (supprimé, renommé, typechangé) : absents aujourd'hui,
  possibles au gel ; le manifeste (`octets`, `sha256`) est indéfini pour un
  fichier supprimé, et la lecture `-z` d'un renommage consomme deux chemins.
  Idem index partiellement stagé par un autre agent avant G0.
- Staging par `--pathspec-from-file` sans `--literal-pathspecs` : un chemin
  commençant par `:` ou contenant des caractères de glob serait interprété
  comme motif (aucun aujourd'hui, mesuré ; le script doit quand même être
  sûr). `tar -T liste` sans `--null` contredit les listes NUL du reste du
  plan ; modes « préservés » à l'extraction exigent
  `--preserve-permissions` et ne couvrent ni xattrs/ACL, ni liens durs, ni
  dossiers vides (git ne les conserve pas non plus : un dossier vide voulu
  dans une zone incluse disparaît du bundle sans être dans le tar).
- Manifeste TSV : un chemin avec tabulation/retour à la ligne casse le format
  (aucun aujourd'hui) ; le SHA-256 agrégé n'est pas défini au bit près
  (encodage, fin de ligne, champ `mode exécutable` booléen contre mode git
  `100644/100755/120000`, lien symbolique = cible ou contenu ?) ; sans
  `.gitattributes` et avec `core.autocrlf` non défini ici, le hash du fichier
  sur disque peut différer du blob committé sur une autre machine — comparer
  des blobs, pas des fichiers, ou le dire.
- Bundle `sauvegarde-2026-12-21 main` : si `main` local a divergé
  d'`origin/main` au moment de l'exécution, le bundle embarque des commits
  non publiés sans le signaler ; autres branches/stash/worktrees/hooks/config
  ne sont pas dans le bundle (à 0/1 aujourd'hui, à re-prouver en porte).
  `git bundle verify` exige un contexte de dépôt : où est-il lancé ?
- Le patch orphelin « appliqué puis supprimé » modifierait des fichiers suivis
  **après** le gel et invaliderait manifeste, partition et scan : la séquence
  (avant G0, ou jamais) doit être fixée. Les EXCLU/ABANDON restés dans l'arbre
  après intégration restent à portée d'un futur `git add -A` d'un autre agent.
- Interruption en cours de lots (VM, carte refusée, conflit) : aucune
  procédure de reprise/idempotence — branche à moitié committée, manifeste
  encore valide ou nouveau gel, nom de branche déjà pris le même jour.

### P1-6. Intégration et CI : dispatch et cherry-picks sous-spécifiés

Tester avant `main` par `workflow_dispatch` sur la branche suppose que GitHub
le permette pour un workflow dont la version modifiée n'est pas sur la branche
par défaut, et que les artefacts `upload-artifact` produits sur dépôt public
ne publient rien de sensible — les deux sont à vérifier, pas à supposer ;
`release-test.yml` dispatché à la main a des effets de bord (artefacts) même
avec `contents: read`. Les filtres `paths` font qu'un merge I1 peut ne
déclencher qu'une partie des workflows : « CI verte » doit nommer lesquels ont
réellement tourné. I2 implique en pratique un push par lot pour obtenir la CI
`main` entre chaque cherry-pick (13 pushes, 13 cartes, publication partielle
assumée ?) ou alors la CI entre lots n'existe pas — le plan ne tranche pas, et
la comparaison « hashes d'arbre par lot » y est fausse telle quelle : l'arbre
après cherry-pick sur un `main` qui avance ne peut pas égaler l'arbre du lot
d'origine ; comparer par projection de fichiers du lot ou patch-id. Enfin
`main` peut avancer entre la sauvegarde et l'intégration (autres agents) :
fast-forward contre merge commit, conflits et re-tests ne sont pas prévus ;
l'ordre de commit L1 → L11 contredit l'ordre du tableau (L8 avant L7) alors
que le catalogue (L8) dépend de zones L7 — trancher et justifier.

### P1-7. Décisions de Nlox : circularité et sous-décisions cachées

L'accord R2 porte sur le manifeste, mais enregistrer la décision dans le dépôt
modifie le manifeste, et l'enregistrer hors dépôt renvoie à P0-B (où ?). Les
4 décisions affichées en cachent au moins cinq autres : chiffrement et
détention de clé, deuxième copie, identité d'auteur/committer des commits,
tri des 30 fichiers vides, tri des 16 fichiers avec `/home/…/` et des e-mails
(neutraliser un fichier change son hash et relance G1/G2 — la boucle n'est pas
décrite), allowlist du scan. Sans défauts proposés pour chacune, la charge de
décision est sous-estimée et le gel attendra. La complétude des notices
Apache du lot L1 (en-têtes par fichier Craft modifié, périmètre exact de la
licence source-available sur du code dérivé Apache) reste non vérifiée : les
committer dans le même push ne répare pas une notice manquante dans un autre
lot.

### P1-8. Séquencement : rien hors VM avant la fin d'une longue chaîne

R1 enchaîne gel, partition, installation d'outils, scan exhaustif, 13 commits,
bundle, upload, re-téléchargement, restauration — et **rien** n'est hors VM
avant G4, alors que le risque d'origine est la disparition de la VM et que les
compteurs montent pendant qu'on délibère. Le plan ne donne ni durée estimée du
gel (impact sur les agents en cours), ni filet intermédiaire : un instantané
privé chiffré rapide (diff binaire + tar des non suivis, procédure B2 durcie
du plan) déposé avant le scan complet réduirait la fenêtre de perte, au prix
d'une copie privée non scannée — arbitrage à présenter explicitement à Nlox
plutôt qu'à trancher par omission. De même, la porte tests G6 mélange
intégrité de la sauvegarde et qualité du code : si la suite catalogue est déjà
rouge sur l'arbre gelé, la sauvegarde est-elle « ratée » ? Nommer la commande,
le critère (résultat = référence mesurée avant gel, pas forcément vert) et
séparer les deux verdicts.

## P2 — preuves et exploitation

- **Chiffres du plan incohérents entre eux** : mesure 1 242 puis simulation
  1 247 sans horodatage de la simulation ; L9 250 → 251 annoncé, 255 simulé,
  261 mesuré ici. Le plan dit que seuls les règles sont durables — alors ne
  pas présenter la simulation comme une preuve, ou l'horodater.
- **Relecture humaine irréaliste** : `git diff --cached --stat` « relu » pour
  L8 (661 fichiers) et L9 (261) ne prouve rien ; exiger l'égalité mécanique
  liste stagée = liste du lot et hashes de blobs = manifeste.
- **Vérificateur indépendant seulement « idéalement »** : même VM, même
  compte, même exécutant pour G5–G6 affaiblit la preuve ; au minimum,
  restauration dans un dossier vierge hors dépôt (déjà prévu) et journal des
  commandes conservé dans l'artefact de métadonnées.
- **Incident après push** : la procédure oublie de purger aussi les copies
  privées (bundle, tar, métadonnées, corbeilles Drive/Dropbox) et de traiter
  l'alerte secret scanning GitHub si elle se déclenche ; un push R2 peut aussi
  être **rejeté** par la push protection — prévoir ce cas sans contournement.
- **Cycle de vie** : suppression de la branche locale contre distante,
  rétention des artefacts « jusqu'à la sauvegarde suivante » sans date ni
  responsable, nommage `-v2` sans règle de déclenchement.
- **Coût et cartes** : « 0 € » conditionné aux quotas non vérifiés et aux
  installations d'outils ; nombre total de cartes d'approbation non estimé,
  alors que c'est une contrainte connue de Nlox.

## Ce que le plan corrigé fait bien (à conserver)

Embranchement R1/R2 avant tout push ; tar des exclus indissociable du bundle ;
registres EXCLU-PRIVÉ/ABANDON/RELIQUAT avec RELIQUAT = 0 (re-vérifié ici sur
1 253 entrées) ; exclusion des PNG par type et non par dossier ; scan nommé
avec angles morts explicites et valeurs jamais affichées ; portes G0–G7 dans
le bon ordre ; restauration d'essai du bundle **re-téléchargé** avec checkout
explicite ; mécanique I1/I2 réelle ; `[skip ci]` et l'argument minutes Actions
retirés ; décisions réservées à Nlox ; non-vérifié honnête.

## Corrections minimales avant exécution

1. Instantané figé ou re-vérification SHA-256 par lot immédiatement avant
   staging + égalité blobs stagés = manifeste ; gel tenu et re-prouvé jusqu'à
   G4 terminé. (P0-A)
2. Artefact de métadonnées téléversé avec bundle et tar (manifeste, listes,
   script et version des règles, rapport de scan, décisions, hashes d'arbre),
   SHA-256 propre consigné hors de lui ; comparaison G6 définie en projection
   chemin + hash + mode, statut exclu, ordre statut/tests fixé. (P0-B)
3. Inventaire des ignorés par classe avec verdict par classe (régénérable
   justifié / tar des exclus / ABANDON signé) intégré à la porte G1 ; état
   local hors fichiers (config, hooks, index, stash, branches, worktrees)
   re-prouvé en porte. (P0-C)
4. Corriger le fait `.gitignore`, définir les règles en prédicats exacts,
   porte sur nouvelle extension/sous-dossier, détection binaire par contenu.
   (P1-1, P1-3)
5. Scan : source et confiance des outils, méthode d'export et nettoyage,
   empreinte d'allowlist, seuil base64/hex chiffré, historique et messages de
   commit inclus ou exclus explicitement, identité auteur **et** committer.
   (P1-2)
6. Destination : outil de chiffrement et détention de clé décidés avant G4,
   compte et partage prouvés, taille contre quota, cartes comptées, purge des
   corbeilles/versions au cycle de vie. (P1-4)
7. Cas git/tar : statuts D/R/T, `--literal-pathspecs`, `tar --null` et
   `--preserve-permissions`, dossiers vides, format du manifeste au bit près,
   séquence du patch orphelin, reprise après interruption. (P1-5)
8. Intégration : dispatch sur branche et artefacts publics vérifiés, workflows
   réellement déclenchés nommés, I2 tranché sur push-par-lot ou non,
   comparaison par projection/patch-id, `main` qui avance, ordre L7/L8.
   (P1-6)
9. Sous-décisions listées avec défauts proposés ; boucle
   neutralisation → re-G1/re-G2 décrite ; notices L1 vérifiées avant R2.
   (P1-7)
10. Filet intermédiaire chiffré avant scan complet présenté en arbitrage,
    durée de gel estimée, porte tests séparée de la porte intégrité avec
    commande et référence nommées. (P1-8)

## Non vérifié par cette QA

Contenu sémantique des 211 diffs et des tranches `agent_*` ; secrets encodés
ou rendus en image (aucun scan de contenu refait ici, aucun OCR, aucune
inspection de métadonnées PNG/`.ico`) ; contenu réel des classes ignorées
au-delà des comptes par dossier/extension ci-dessus ; quotas, partage et
identité des comptes Drive/Dropbox ; comportement réel de GitHub sur ce dépôt
(secret scanning, push protection, protection de branche, `workflow_dispatch`
sur branche non par défaut, visibilité des artefacts Actions) ; licences du
contenu au-delà du constat P1-7 ; tout changement postérieur aux mesures
ci-dessus — les compteurs montaient encore, et ce fichier s'ajoute lui-même
au lot L9. Tant que P0-A à P0-C ne sont pas corrigés dans le plan, puis
G5–G6 (et G7 en R2) prouvés à l'exécution, la sauvegarde est « en cours »,
pas « faite », et le risque de perte reste entier.
