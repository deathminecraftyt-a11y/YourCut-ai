# QA critique — plan de corrections de la QA sauvegarde YourCut

Relecture adversariale (skill `critic-loop`) du 2026-12-21, lecture seule hors
ce fichier. **Aucun upload, aucun commit, aucun push, aucune valeur de secret
affichée ni copiée** (config git vérifiée en noms de clés seulement).
Sources relues : `plan-corrections-qa-sauvegarde.md` (le document audité),
`qa-plan-corrections-sauvegarde.md` (la QA qu'il corrige : P0-A/B/C, P1-1 à
P1-8, P2) et `plan-corrections-sauvegarde.md` (le plan à corriger).

## Verdict

Le plan de corrections **couvre, en principe, tous les points de la QA** :
chaque P0/P1/P2 a une section, une cause racine, une correction à écrire dans
le plan, une preuve de fermeture et un test de non-régression. Les mécanismes
centraux sont les bons (instantané figé + égalité blobs/manifeste, 3e artefact
métadonnées, G6 en projection, inventaire des ignorés par classe, préparation
avant gel, portes révisées).

**Mais appliqué littéralement, il réintroduit trois impossibilités du même
type que celles qu'il corrige** : un journal G0–G6 exigé dans un artefact
téléversé à G4 (P0-A ci-dessous), un inventaire des ignorés dont les classes
se recouvrent et dont la somme ne peut pas égaler le total comme spécifié
(P0-B), et un périmètre « tar des exclus » élargi aux classes ignorées sans
l'égalité d'octets ni le scan exigés pour le reste (P0-C). S'ajoutent des
trous d'égalité (mode git, statuts D/R/T), une suppression de l'instantané
avant la preuve de restauration, et une contradiction de séquencement
(décisions P1-7 placées après la préparation qui les exige). À corriger dans
le plan de corrections **avant** que son propriétaire ne l'applique au plan —
sinon on recopie les défauts dans le document qui fait foi.

## Preuves fraîches (mesurées pendant cette QA, état toujours mouvant)

- HEAD inchangé : `1709a719e73be2a49dd67ceb7f538b074afbe290`, 211 modifiés
  (` M`), 0 stagé, 0 stash, 1 branche locale, 1 worktree — conforme au
  document audité. Porcelain `--untracked-files=all` : **1 271** au premier
  comptage de cette QA, **1 278** quelques minutes plus tard (le document
  audité annonçait 1 264 ; ce fichier-ci ajoute +1 en L9 dès son écriture).
  Ignorés : **50 619** puis **50 645** (document audité : 50 570). Les
  compteurs montent toujours ; seuls les mécanismes sont durables, comme le
  document le dit.
- **Classes ignorées du document audité : somme 50 568 pour un total annoncé
  de 50 570** (2 fichiers non rattachés), et surtout classes non disjointes
  telles que spécifiées au §3 : `.cache/yc-appearance` (549) contient 453
  fichiers sous un `target/` ; le total `target/` global mesuré ici est
  ~37 175, pas 36 661 — le 36 661 ne peut donc désigner que le `target/` de
  `craft/`, ce qui n'est écrit nulle part. De même `models/**` recouvre
  `.cache/models` (20) et `__pycache__`/`.pyc` recouvre les venvs et
  `target/`. Sans ordre de priorité, l'« essai à blanc : somme des classes =
  total ignoré » du §3 échoue par construction, ou double-compte.
- Répartition disjointe mesurée ici (premier niveau) : `craft/` 36 717,
  `.cache/` 13 374, `yourcut/` 533, `packaging/` 2. Le détail `.cache/<premier
  niveau>` du document audité est confirmé compte par compte (venvs
  4 925/4 017/2 684, `bench-target` 912, `yc-appearance` 549, etc.).
- **4 dépôts git imbriqués sous `.cache/audit/`** (`.git` présents), alors que
  `git ls-files --others --ignored` ne liste **aucun** chemin `/.git/` :
  l'inventaire par classe fondé sur `ls-files` est aveugle à leur contenu
  (historique, branches, état de travail). Un tar de la classe par dossier les
  embarquerait sans inventaire ni projection ; un tar par liste `ls-files`
  les perdrait en silence.
- `.gitignore` relu : la liste du §4/P1-1 est exacte pour les motifs secrets
  (`*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`,
  `service-account*.json`, `.envrc`, `*.keystore`, `*.jks`, `.npmrc`,
  `.netrc`, poids de modèles, `target/`), mais elle omet `.cache/`, `*.log`,
  `__pycache__/`, `.DS_Store` — dont `*.log`, classe ignorée susceptible de
  contenir des secrets, relevant de P0-C et non nommée.
- Outils : `gitleaks`, `trufflehog`, `detect-secrets`, `pngcheck`, `exiftool`,
  `tesseract`, `age` absents ; `gpg` présent (2.4.4) ; GNU tar 1.35.
  Workflows : les 5 noms annoncés, confirmés.
- Config git locale (noms de clés seulement) : `core.filemode` est défini
  (valeur non lue) — le mode git committé peut donc différer du mode disque
  selon cette valeur, ce qui rend l'égalité de mode du §1.2 indispensable et
  pas seulement l'égalité de blob. Aucun `.gitattributes`, `core.autocrlf`
  non défini, 0 lien symbolique dans le porcelain : conformes au document.

## Couverture de la QA par le plan de corrections

| Point QA | État dans le plan de corrections |
|---|---|
| P0-A gel TOCTOU | **Corrigé en principe** : instantané + égalité blobs + 4 re-preuves ; réserves P1-1 ci-dessous (mode, D/R/T, suppression avant G6) |
| P0-B preuve absente, G6 impossible | **Corrigé en principe** : métadonnées + projection ; mais journal G0–G6 impossible dans l'artefact G4 (P0-A ci-dessous) |
| P0-C ignorés non classés | **Partiel** : classes et verdicts, mais recouvrements, dépôts imbriqués invisibles, tar des ignorés sans égalité d'octets (P0-B/P0-C) |
| P1-1 fait `.gitignore` faux | **Corrigé** (vérifié ici), omissions mineures ci-dessus |
| P1-2 scan flou | **Partiel** : source/seuil/allowlist nommés ; historique « inclus ou exclu par écrit » ne protège pas R2, empreinte d'allowlist collisionnable, exigences PNG/ICO du plan d'origine non reprises (P1-3) |
| P1-3 globs/attrape-tout | **Corrigé en principe** : prédicats + porte extension/dossier ; détection binaire par contenu non spécifiée (P1-4) |
| P1-4 destination/chiffrement | **Partiel** : clé et cartes nommées ; contradiction détention de clé vs test de déchiffrement G6, total de cartes non calculé (P1-5) |
| P1-5 mécanique git/tar | **Partiel** : cas listés ; format manifeste pas « au bit près », extraction tar non sécurisée, placeholder dossiers vides non rattaché à un lot (P1-2/P1-6) |
| P1-6 intégration/CI | **Partiel** : I2 et projection nommés ; vérifier le dispatch peut exiger de dispatcher, patch-id insuffisant, ordre L7/L8 toujours non tranché (P1-6) |
| P1-7 sous-décisions | **Partiel** : liste + défauts ; mais séquencement contradictoire et ABANDON « en bloc » contre « fichier par fichier » (P1-7) |
| P1-8 filet intermédiaire | **Présenté en arbitrage** ; mais le filet hérite du trou P0-C et exige la préparation qu'il devait court-circuiter (P1-7) |
| P2 preuves/exploitation | **Corrigé en principe** ; purge des copies privées après incident détruit la sauvegarde sans séquence de remplacement (P2) |

## P0 — bloquants avant application au plan

### P0-A. Le journal G0–G6 ne peut pas être dans l'artefact téléversé à G4

Le §2.1 exige dans `yourcut-metadonnees-…-v1.tar.gz`, téléversé à G4 avec le
bundle et le tar, le « journal des commandes G0–G6 ». Or G5 (re-téléchargement)
et G6 (restauration, déchiffrement, tests) ont lieu **après** G4 : leur journal
ne peut pas être dans l'artefact v1, pas plus que la preuve d'upload privé, le
résultat du test de déchiffrement ou le verdict du vérificateur. C'est la même
circularité que le document corrige ailleurs (hash propre hors de lui-même,
décisions hors dépôt), déplacée dans le temps. L'exécutant devra soit omettre
en silence, soit produire un v2 des métadonnées après G6 — +1 upload, +1 carte,
un second SHA-256 hors artefact, et une règle de versionnement des métadonnées
absente du plan (le `-v2` du §7/P2 vise la sauvegarde entière). Même défaut en
plus petit : assignations manuelles (§4) et décisions (§7) « consignées dans
les métadonnées » dès G1/préparation, alors que l'artefact n'existe qu'à G4 —
le support intermédiaire (où, protégé comment, survit-il à la VM avant G4 ?)
n'est pas nommé. Correction exigée : métadonnées en deux temps écrits —
v1 à G4 (manifeste, listes, script, scan, décisions, hashes bundle/tar,
journal G0–G4), puis **addendum** post-G6 (journal G5–G6, verdicts, SHA-256 de
v1) téléversé et compté en cartes, ou journal G5–G6 consigné hors artefact
(message à Nlox) avec la même valeur de preuve assumée par écrit.

### P0-B. Inventaire des ignorés : classes recouvrantes, dépôts imbriqués invisibles

Le §3 spécifie le regroupement `target/**`, `.cache/<premier niveau>`,
`__pycache__`/`.pyc`, `models/**`, « autre » — quatre règles qui se recouvrent
(mesuré ci-dessus : 453 fichiers de `yc-appearance` sont sous un `target/` ;
`models` est sous `.cache/` ; les `.pyc` existent dans les venvs). Aucun ordre
de priorité n'est écrit, donc ni la somme des classes, ni le verdict par
classe (un même fichier régénérable via `target/` et « à qualifier » via
`yc-appearance`), ni la porte G1 « 0 classe sans verdict » ne sont définis.
La table de mesures du document a le même défaut : somme 50 568 ≠ 50 570, et
`target/` 36 661 incompatible avec le `target/` global mesuré (~37 175).
S'ajoute l'angle mort des **4 dépôts git imbriqués de `.cache/audit/`** :
invisibles à `ls-files --ignored`, ils ne sont ni comptés, ni classés, ni
projetables en G6 ; selon que le tar prend la classe par dossier ou par liste,
ils sont embarqués sans inventaire (historique d'audit, secrets possibles) ou
perdus sans ABANDON signé. Même famille : dossiers ignorés vides (invisibles à
`ls-files`), fichiers ignorés suivis et propres (dans l'historique, à dire),
règles d'exclusion hors `.gitignore` (`.git/info/exclude`, excludes globaux —
`--exclude-standard` les couvre, mais le plan doit le nommer). Correction
exigée : partition **disjointe** des ignorés par prédicats ordonnés (première
règle qui gagne, comme la partition des lots), somme prouvée = total mesuré,
détection explicite des dépôts imbriqués et des dossiers vides avec verdict
propre, et table de mesures régénérée par ce script — pas à la main.

### P0-C. Les classes ignorées versées au tar échappent à l'égalité d'octets et au scan

Le §3.4 fait entrer les classes « versées au tar » dans la liste et le SHA-256
du tar des exclus, et la projection G6 les couvre « par hash direct ». Mais :
(1) l'inventaire du §3.1 est **par classe** (compte, taille, verdict), pas par
fichier — aucun manifeste par fichier des ignorés, donc rien à comparer au
« hash direct » de G6, et un fichier ajouté/modifié dans une classe déjà
verdictée entre l'inventaire (avant G0) et la création du tar (G4) entre dans
l'archive sans détection : le TOCTOU de P0-A, déplacé dans les ignorés, alors
que les compteurs d'ignorés montent aussi (50 570 → 50 645 pendant cette QA) ;
(2) le scan du §5 opère sur l'instantané figé, qui ne contient que le
périmètre porcelain (inclus + EXCLU-PRIVÉ) — les classes versées au tar
(preuves `yc-appearance`, `audit`, `installers`, captures) ne sont **ni
scannées ni OCRisées** avant archivage privé, alors que ce sont précisément
celles dont le contenu est inconnu ; (3) la projection G6 du §2.3 est définie
sur « inclus + EXCLU-PRIVÉ » seulement — les ignorés du tar n'y figurent pas,
contrairement au §3.4. Correction exigée : manifeste par fichier des classes
versées au tar (chemin, octets, sha256, mode), généré au gel et re-vérifié
avant création du tar comme les lots ; scan (au minimum noms + contenu texte +
métadonnées binaires) de ces classes avant archivage ; projection G6 étendue
explicitement à cet ensemble, collisions de chemins avec le clone traitées
(extraction par-dessus : un chemin du tar ne doit jamais écraser un fichier
committé sans arrêt).

## P1 — risques à traiter avant application

### P1-1. Égalité blobs/manifeste : mode, D/R/T et vie de l'instantané

- L'égalité du §1.2 compare les **hashes de blobs**, pas les modes : un
  `chmod +x` entre manifeste et staging passe l'égalité et committe un mode
  `100755` non scanné ni décidé — d'autant que `core.filemode` est défini
  localement (valeur non lue) et peut faire différer mode disque et mode
  committé. Comparer `(chemin, hash de blob, mode stagé)` à
  `(chemin, hash attendu, mode_git du manifeste)`.
- Pour un supprimé `D`, un renommé `R` (deux chemins) ou un typechangé `T`,
  l'égalité « blobs stagés = manifeste » n'est pas définie : pas de fichier à
  re-hacher, pas de blob stagé pour `D`, hash attendu du nouveau chemin pour
  `R`. Le format manifeste prévoit `D`, pas la porte G3 correspondante.
- La copie de l'instantané n'est pas atomique : un fichier modifié pendant la
  copie donne un hash ≠ manifeste, mais la conduite (arrêt ? nouveau gel ?
  re-copie du seul fichier = instantané non homogène ?) n'est pas écrite.
  Permissions `0700` dans `/tmp` partagé : si les autres agents tournent sous
  le même utilisateur, elles n'isolent rien — le dire, ou choisir un
  emplacement réellement privé. Enfin la **suppression de l'instantané après
  G4** précède G5–G6 : si la restauration échoue (bundle corrompu, tar
  incomplet), la référence scannée a disparu et l'arbre vivant a bougé —
  conserver l'instantané jusqu'à G6 vert, suppression consignée ensuite
  (effacement simple vs copies résiduelles : le dire).

### P1-2. Manifeste « au bit près » qui ne l'est pas, extraction tar non sécurisée

JSON Lines + tri `LC_ALL=C` ne suffit pas : ordre des champs, séparateurs,
`ensure_ascii`/échappement, saut de ligne final, encodage des chemins non
UTF-8, valeurs énumérées de `statut` et `lot` (EXCLU/ABANDON/ignorés ?),
`mode_git` pour un `D`, `octets` d'un lien symbolique et sens de « octets de
la cible » (chaîne du lien ou contenu visé ?), dossiers vides (§6) sans champ
`type` pour les représenter. Deux implémentations honnêtes produisent deux
SHA-256 agrégés différents : la référence de toutes les portes doit être
définie par un exemple octet pour octet ou par le script versionné lui-même
déclaré normatif. Côté tar : `--preserve-permissions` à l'extraction sans
garde-fous (entrées `../`, chemins absolus, lien symbolique puis fichier à
travers, bits setuid, propriétaire) sur un contenu produit par des agents —
extraction dans un dossier vierge avec contrôle de la liste des entrées avant
extraction, `--no-same-owner`, et refus des entrées hors préfixe attendu.
GNU tar ici, tar de la machine de restauration inconnu : le dire.

### P1-3. Scan : historique, empreinte d'allowlist, régressions silencieuses

- « Historique inclus ou exclu **par écrit** » (§5) : exclure par écrit ne
  protège pas la route R2, qui publie l'historique entier dans le bundle
  poussé. Porte exigée : R2 interdite si l'historique (contenus et messages)
  n'a pas été scanné, ou risque assumé nommément par Nlox — pas une mention.
- Empreinte d'allowlist = hash de la trouvaille **redactée** + chemin + règle :
  si la rédaction est un placeholder constant, deux secrets différents au même
  chemin sous la même règle ont la même empreinte — l'allowlist masque le
  second. Définir une empreinte qui distingue sans révéler (hash salé conservé
  hors métadonnées ? position/contexte haché ?) et son compromis, par écrit.
- Le §5 ne reprend pas les exigences du plan d'origine sur les 35 PNG (OCR ou
  relecture visuelle exhaustive) et le `.ico` (provenance) : appliquer les
  corrections ne doit pas les faire disparaître. Dire « conservé » ou les
  remplacer explicitement. Même point pour le patch orphelin relu ligne à
  ligne, devenu simple défaut EXCLU-PRIVÉ au §6/§7.
- Identité auteur/committer « déjà publique » : méthode de preuve non écrite.
  Comparaison mécanique aux identités des commits existants de HEAD, sans
  afficher les valeurs, ou décision Nlox — pas un constat d'exécutant.
- Seuil base64/hex + « compte attendu chiffré avant G2 » : attendu sur quelle
  base ? Un seuil choisi pour tenir le compte est un angle mort chiffré.
  Échantillon de calibration nommé, ou arrêt sur tout dépassement sans
  pré-engagement du seuil.
- Source de téléchargement des outils + SHA-256 du binaire : si le hash vient
  de la même source que le binaire, la vérification ne prouve que la
  cohérence. Source du hash indépendante ou signature, à nommer.

### P1-4. Prédicats de partition : binaire par contenu et cas absorbés restants

La détection binaire « par contenu » n'a ni méthode (magic bytes, octet NUL,
seuil) ni conduite (un texte UTF-16 classé binaire part où ? EXCLU, RELIQUAT,
lot ?) ; un binaire encodé en base64 dans un `.md` reste du texte pour elle.
La porte extension/sous-dossier ne voit pas un fichier sensible nouveau dans
un sous-dossier existant avec une extension existante (absorbé par L7/L10/L11
comme avant) : c'est le scan qui doit l'attraper, le dire pour ne pas
survendre la porte. Un PNG nouveau sous `yourcut/web/**` part en L5 committé
alors qu'un PNG sous `docs/` est EXCLU : le prédicat par chemin réintroduit,
pour les futurs fichiers, l'asymétrie que l'exclusion « par type » corrigeait
— scan métadonnées de tout PNG inclus, ou porte sur tout nouveau binaire
inclus quel que soit le dossier. Les cas limites du §4 (`docs/x.PNG`,
`docs/x.pdf`, `yourcut/nouveau/x.txt`) sont bons ; ajouter `docs/x.png` à la
racine de `docs/`, un fichier racine nouveau, un `.env.example` modifié
(exception du `.gitignore`, committable, peut contenir une vraie valeur).

### P1-5. Chiffrement et destination : clé contre test G6, cartes non totalisées

Si la clé est détenue par Nlox hors VM (défaut recommandé), l'exécutant ne
peut pas faire le « test de déchiffrement inclus dans G6 » sans importer la
clé sur la VM — exposition + nettoyage non écrits — ou sans que Nlox
déchiffre lui-même, ce qui change le vérificateur et la séquence. Trancher :
test par Nlox sur son appareil (preuve plus forte, dépendance assumée) ou clé
d'essai distincte. Quels artefacts sont chiffrés : les 3, y compris les
métadonnées (carte des emplacements de trouvailles, chemins, décisions —
probablement le plus sensible des trois) et le filet intermédiaire ? Le §5
parle au singulier. Noms/tailles/dates restent visibles chez l'hébergeur même
chiffrés : le dire. Cartes d'approbation : le §5 les énumère sans les
totaliser — upload ×3, deuxième copie ×3, filet ×1, addendum métadonnées
(P0-A), re-téléchargements, push R2, dispatch éventuels, et découpage en
parties si un artefact dépasse la limite du connecteur (taille du bundle et
du tar des ignorés inconnues tant que P0-C n'est pas chiffré en octets) :
annoncer un total et un plafond avant G0, contrainte connue de Nlox.
Quota insuffisant découvert à G4 (après gel et commits) : conduite écrite
(artefacts partiels, nommage `-v2`, nouveau gel ou reprise) absente.
Preuve « privé » via connecteur : si le connecteur n'expose ni propriétaire ni
partage, repli écrit (vérification par Nlox dans l'interface) plutôt que
supposition.

### P1-6. Intégration : dispatch, patch-id, ordre L7/L8, conflits non re-scannés

« Vérifier » que `workflow_dispatch` marche sur branche non par défaut et que
les artefacts `upload-artifact` ne publient rien peut exiger de dispatcher
réellement — effets de bord publics avant même la sauvegarde. Source datée ou
test assumé avec son coût, à trancher. Comparaison I2 « par projection ou
patch-id » : patch-id ignore espaces/contexte, ne couvre ni binaires, ni
modes, ni renommages — projection seule, patch-id en appoint nommé comme tel.
Ordre L7/L8 : le document demande de trancher sans proposer le défaut, alors
que le catalogue L8 dépend de zones L7 — défaut à écrire (L7 avant L8, ou
justification inverse) pour ne pas faire attendre le gel. Résolution de
conflit lors d'un merge/cherry-pick sur un `main` avancé : le contenu résultant
n'est plus celui du manifeste scanné — re-scan des fichiers touchés par la
résolution et re-projection après intégration, pas seulement re-tests.
Dossiers vides : un placeholder committé change l'arbre et les tests ; dans
quel lot, avec quel statut au manifeste, décidé par qui — ou tar des dossiers
vides avec restauration écrite. Reprise après interruption : branche à moitié
committée + index partiellement stagé, retour arrière (reset) = opération
destructive à encadrer, et validité du manifeste si l'arbre a bougé pendant
l'interruption.

### P1-7. Séquencement contradictoire et défauts qui décident à la place de Nlox

L'ordre d'application (§Vue d'ensemble) place P1-7 (décisions) après P1-5/P1-6,
mais la préparation avant G0 (§1.4, §5) exige déjà destination, chiffrement,
clé, identité, neutralisations et filet (P1-8) — donc les décisions. Et
« aucune exécution avant P0 + P1-1 à P1-4 écrits ; les autres avant la porte
concernée » fait de P1-7/P1-8 des prérequis de la préparation, pas des étapes
tardives : réordonner explicitement. Le filet intermédiaire hérite des trous
qu'il contourne : diff binaire + tar des non suivis ne contient ni les classes
ignorées (P0-C), ni les métadonnées, et exige chiffrement + destination
décidés avant dépôt — la « rapidité » suppose la préparation faite ; le dire
dans l'arbitrage présenté à Nlox, avec durée de vie et purge du filet une fois
la sauvegarde complète prouvée (sinon copie privée non scannée permanente).
Défauts proposés : ABANDON « en bloc listé » des 30 fichiers vides et ABANDON
« classe par classe » contredisent le « fichier par fichier signé » du plan
d'origine — assumé comme changement de règle par Nlox, ou retour au fichier
par fichier. Neutraliser `/home/…/` et e-mails avant gel modifie le contenu
sauvegardé (fixtures, rapports) : diff relu par qui, tests de référence
mesurés avant ou après neutralisation (§7/P1-8 : référence « avant gel » sur
un arbre qui bouge encore ne correspond pas forcément à l'arbre gelé — la
mesurer sur l'instantané figé, dans l'environnement de restauration déclaré :
venv absent du clone, version Python, dépendances — sinon G6 teste
l'environnement, pas la sauvegarde).

### P1-8. Application des corrections : deux documents, aucune preuve de conformité

Le plan de corrections ne modifie pas le plan ; il instruit « le propriétaire »
de le faire, sans nommer qui applique, ni comment on prouve que le plan amendé
contient chaque correction (checklist de correspondance section QA → section
du plan amendé, relecture du diff par un second agent). Risque : portes
« résumé à recopier » recopiées sans les mécanismes, ou plan et plan de
corrections divergents faisant foi tour à tour. Écrire : un seul document fait
foi après application, l'autre devient archive datée ; essais à blanc des
scripts (partition, inventaire, projection) avec fixtures synthétiques (aucun
vrai secret de test, même factice reconnaissable par les scanners) et lieu de
conservation des scripts versionnés avec les règles qu'ils appliquent.

## P2 — preuves et exploitation

- **Incident après push** : purger les copies privées (bundle, tar,
  métadonnées, corbeilles) détruit la sauvegarde elle-même ; séquence écrite :
  rotation du secret, nouvelle sauvegarde prouvée, puis purge de l'ancienne —
  ou conservation chiffrée assumée. Alerte secret scanning GitHub : qui la
  reçoit, délai, conduite si elle vise un faux positif allowlisté.
- **Push R2 rejeté** par la push protection : repli écrit (R1 déjà prouvée,
  donc pas d'urgence ; ne pas retenter en boucle, ne pas contourner) et effet
  sur le nommage/version des artefacts déjà téléversés.
- **Cycle de vie** : « responsable nommé » sans défaut ni nom ; rétention
  « jusqu'à la sauvegarde suivante prouvée » sans déclencheur daté = rétention
  indéfinie et quota consommé ; règle `-v2` à relier aux cas réels (addendum
  métadonnées, quota, reprise) plutôt qu'à un principe.
- **Chiffres** : la table des classes ignorées du document audité est déjà
  fausse en somme (50 568 ≠ 50 570) et périmée en comptes ; ne publier que des
  chiffres produits par le script d'inventaire, horodatés, ou aucun.
- **Vérificateur** : « limite écrite si même exécutant » est honnête mais
  faible pour G5–G6 ; au minimum restauration depuis un compte/appareil
  distinct de l'upload quand c'est possible, ou test de déchiffrement par
  Nlox (P1-5) comme preuve indépendante partielle.
- **Copies temporaires** : re-téléchargement G5, copie de test G6 (avec
  EXCLU-PRIVÉ dedans), instantané, filet — inventaire unique des copies
  créées par la procédure, permissions et suppression consignée de chacune,
  au lieu de mentions dispersées.

## Ce que le plan de corrections fait bien (à conserver)

Couverture exhaustive de la QA sans point orphelin ; cause racine par P0 avec
hypothèses éliminées ; les deux mécanismes P0-A exigés ensemble (pas l'un ou
l'autre) ; métadonnées comme artefact indissociable et SHA-256 hors de
lui-même ; G6 en projection avec ordre statut-avant-tests et verdicts
intégrité/tests séparés ; préparation avant gel (outils, compte, quota, clé,
cartes) ; défauts proposés pour ne pas faire attendre le gel ; arbitrages
réservés à Nlox nommés comme tels ; mesures fraîches annoncées périssables ;
non-vérifié honnête, y compris « en cours, pas faite » tant que G5–G6 ne sont
pas prouvés à l'exécution.

## Corrections minimales avant application au plan

1. Métadonnées en deux temps : v1 à G4 (journal G0–G4), addendum post-G6
   téléversé et compté en cartes ; support intermédiaire des décisions et
   assignations avant G4 nommé. (P0-A)
2. Partition disjointe des ignorés par prédicats ordonnés, somme prouvée =
   total ; dépôts git imbriqués (4 sous `.cache/audit/`) et dossiers vides
   détectés avec verdict propre ; table régénérée par script. (P0-B)
3. Manifeste par fichier des classes versées au tar, re-vérifié avant
   création du tar ; scan de ces classes avant archivage ; projection G6
   étendue à cet ensemble, collisions avec le clone bloquantes. (P0-C)
4. Égalité G3 sur `(chemin, hash de blob, mode)` ; conduite D/R/T écrite ;
   copie d'instantané non homogène = arrêt ; instantané conservé jusqu'à G6
   vert, puis suppression consignée. (P1-1)
5. Format manifeste normatif au bit près (exemple ou script versionné faisant
   foi) ; extraction tar contrôlée (entrées, préfixe, propriétaire, setuid).
   (P1-2)
6. R2 interdite sans scan d'historique ou risque nommé par Nlox ; empreinte
   d'allowlist non collisionnable ; exigences PNG/ICO et patch orphelin
   reprises explicitement ; preuve d'identité publique mécanique. (P1-3)
7. Détection binaire spécifiée avec conduite ; porte sur tout nouveau binaire
   inclus ; cas limites étendus (`.env.example`, racine, `docs/x.png`). (P1-4)
8. Chiffrement des 3 artefacts + filet tranché ; test de déchiffrement
   compatible avec la détention de clé ; total et plafond de cartes annoncés
   avant G0 ; conduite quota insuffisant à G4. (P1-5)
9. Dispatch vérifié sans effet de bord ou assumé ; projection seule pour I2 ;
   défaut d'ordre L7/L8 écrit ; re-scan des résolutions de conflit ;
   placeholder dossiers vides rattaché à un lot. (P1-6)
10. Séquencement réordonné (décisions et filet avant préparation) ; filet
    présenté avec ses trous (ignorés, métadonnées) et sa purge ; ABANDON en
    bloc assumé par Nlox ou fichier par fichier ; référence de tests mesurée
    sur l'instantané, environnement de restauration déclaré. (P1-7)
11. Propriétaire d'application nommé, checklist QA → plan amendé, un seul
    document faisant foi après application, fixtures synthétiques des essais
    à blanc. (P1-8)

## Non vérifié par cette QA

Contenu sémantique des 211 diffs et des tranches `agent_*` ; secrets encodés
ou rendus en image (aucun scan, OCR ni inspection de métadonnées refaits ici) ;
contenu réel des classes ignorées au-delà des comptes par classe et des
4 dépôts imbriqués comptés (aucun contenu lu) ; valeur de `core.filemode` et
identités git (noms de clés seulement, valeurs non lues) ; quotas, partage et
identité des comptes Drive/Dropbox ; limites du connecteur d'upload
(découpage en parties, preuve de partage) ; comportement réel de GitHub sur ce
dépôt (secret scanning, push protection, `workflow_dispatch` sur branche non
par défaut, visibilité des artefacts Actions) ; complétude des notices Apache
du lot L1 ; tout changement postérieur aux mesures ci-dessus — les compteurs
montaient encore, et ce fichier s'ajoute lui-même au lot L9. Tant que P0-A à
P0-C ci-dessus ne sont pas corrigés dans le plan de corrections, puis appliqués
au plan, puis G5–G6 (et G7 en R2) prouvés à l'exécution, la sauvegarde est
« en cours », pas « faite », et le risque de perte reste entier.
