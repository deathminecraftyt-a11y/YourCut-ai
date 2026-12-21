# QA critique — plan de sauvegarde hors VM YourCut

Relecture adversariale (skill `critic-loop`) du 2026-12-21, lecture seule hors ce
fichier. **Aucun upload, aucun commit, aucun push.** Sources relues :
`plan-sauvegarde-hors-vm.md`, `checkpoint-git.md`, `manifest-sauvegarde.md`,
`sauvegarde-archive.md`, `sauvegarde-restauration.md`, plus mesures fraîches
ci-dessous. Aucune valeur de secret n'a été affichée ni copiée.

## Verdict

Le plan identifie le bon risque (tout est local, compteurs qui montent) et la
bonne direction (hybride commits + bundle privé, gel, scan, vérification par
hash). **Mais il n'est pas exécutable tel quel** : trois défauts structurels
(P0-1 à P0-3) font que l'exécution littérale publierait en public ce qu'on
croit mettre à l'abri, perdrait silencieusement les fichiers exclus, et ne
permettrait pas le « merge lot par lot » promis. À corriger avant toute
exécution, pas pendant.

## Preuves fraîches (mesurées pendant cette QA, état toujours mouvant)

- HEAD inchangé : `1709a719e73be2a49dd67ceb7f538b074afbe290`, 211 modifiés
  (+9 492/−1 492), 0 stagé. Non suivis : **1 022** au premier comptage de
  cette QA, total porcelain 1 233 puis **1 235** quelques minutes plus tard
  (`yourcut/catalogue/` 661, `docs/catalogue/` 243). Le plan (16:07) disait
  1 216 : **tous les chiffres du plan, du checkpoint (899) et du manifeste
  (904) sont déjà périmés**, ce que le plan reconnaît mais sans en tirer la
  conséquence P1-4 ci-dessous.
- Workflows actuels (version modifiée, celle qui serait committée au lot 2) :
  `ci-yourcut.yml`, `licences.yml`, `packaging.yml` déclenchent sur
  `push: branches: [main]` + filtres `paths` ; `release-test.yml` et
  `wasm-manuel.yml` sont en `workflow_dispatch` seul.
- Binaires non suivis confirmés : 35 PNG (`docs/captures-linux/` 14,
  `docs/captures-pwa-tablette/` 15, `docs/connexion/` 6) + 1 `.ico` ;
  plus gros fichier 911 321 octets. Aussi : **30 fichiers vides** non suivis,
  4 fichiers exécutables, 0 lien symbolique, aucun nom avec espace/caractère
  spécial, aucun sous-module.
- Scan de motifs à haute confiance sur les 1 233 fichiers modifiés + non
  suivis (comptage seul, aucune valeur lue dans le rapport) : 0 en-tête de
  clé privée, 0 forme de token GitHub, 0 forme `sk-…`, 0 clé AWS, 0
  `Bearer …` long, 0 affectation `api_key/password/… = "…"` littérale.
  En revanche : **16 fichiers contiennent un chemin `/home/…/`** (dont le
  patch orphelin et des scripts de capture), **10 contiennent une forme
  d'e-mail** (dont 1 PNG, probablement coïncidence binaire ou texte rendu),
  1 contient un paramètre d'URL signée (dans un test de politique,
  vraisemblablement un fixture). Ce scan limité **ne prouve pas** l'absence
  de secrets (voir P1-1).

## P0 — bloquants avant exécution

### P0-1. La branche de sauvegarde ne protège de rien : dépôt public = publication

Le plan présente la branche `sauvegarde-2026-12-21` comme une mise « à
l'abri … sans prétendre qu'il est intégré/testé ». Sur un dépôt **public**,
pousser une branche publie exactement autant que pousser `main` : même
visibilité, même indexation, même historique quasi irréversible. La branche
protège `main` de la casse, pas le contenu de la publication. Conséquences
que le plan ne tire pas :

- La décision n° 4 de Nlox (accord de publication) doit précéder **tout**
  push, branche comprise — pas seulement le merge.
- Le découpage en lots ne crée aucune fenêtre de relecture : un seul push
  (garde-fou n° 2 du plan) rend les 11 lots publics **simultanément**, y
  compris le lot 1 « licences » qui ne protège donc pas les lots suivants.
- Si Nlox refuse la publication immédiate, la seule route du plan qui
  sauvegarde sans publier est B1/B2 en stockage privé **seule**, et le push
  devient une étape ultérieure séparée. Le plan doit le dire comme un
  embranchement, pas comme une nuance.

### P0-2. Le bundle B1 ne contient pas les fichiers exclus — contradiction interne

Le plan recommande d'exclure les captures du dépôt et de « les garder dans
l'archive privée B1/B2 seulement ». Or un `git bundle` ne contient que des
**objets git committés** : tout ce qui est exclu des commits (captures PNG,
patch orphelin si non committé, `.cache/sauvegarde-catalogue-2026-12-21.tar.gz`
qui est ignoré par `.gitignore`, tout fichier écarté au scan secrets) est
**absent du bundle**. Exécuté littéralement, l'hybride A + B1 perd
définitivement les captures dès que la VM disparaît, alors que le plan laisse
croire le contraire. Correction exigée : soit un tar privé séparé des exclus
avec sa propre liste et son propre hash, soit une liste d'abandon explicite
signée par la décision n° 3. Même trou pour tout fichier retiré d'un lot au
scan secrets : retiré du commit = retiré du bundle.

### P0-3. « Merge lot par lot » impossible depuis une branche empilée

Les 11 lots sont des commits empilés sur une seule branche. Merger cette
branche dans `main` merge **tout**, d'un coup. Intégrer lot par lot exige des
cherry-picks (ou un rebase interactif), donc de **nouveaux hashes**, des
conflits possibles (les lots ne sont pas indépendants : les workflows du
lot 2 référencent des scripts des lots 1/11, le catalogue du lot 8 dépend de
`yourcut/templates` du lot 7…), et invalide la vérification « hash distant =
hash local » du plan pour la phase d'intégration. Le plan doit décrire la
mécanique réelle (cherry-pick dans l'ordre, tests entre chaque, que faire si
un lot échoue au milieu) ou assumer un merge unique après tests sur la
branche.

## P1 — risques secrets / public / binaires / CI

### P1-1. Scan secrets : méthode non spécifiée, angles morts connus

« Scan du contenu des lots (motifs de clés/tokens) » n'est pas une procédure :
aucun outil nommé (gitleaks/trufflehog/autre), aucun périmètre (diffs seuls ou
fichiers entiers ? les 211 modifiés contiennent aussi du contexte déjà
public), aucun traitement des faux positifs (fixtures de tests : le paramètre
d'URL signée et les e-mails de test trouvés ci-dessus). Angles morts à
couvrir explicitement : secrets encodés (base64, découpés en constantes),
texte rendu dans les 35 PNG (OCR ou relecture visuelle exhaustive — 35
images, pas un échantillon), métadonnées PNG (chunks texte/EXIF non
vérifiés), les 304 JSON de rapports d'agents, le patch orphelin (contient au
moins un chemin `/home/…/`), l'e-mail d'auteur des futurs commits. Le scan
limité de cette QA (0 trouvaille haute confiance) est un signal, pas une
preuve : ne pas le citer comme « scan fait ».

### P1-2. `.gitignore` surestimé par le plan

Le plan écrit « `.gitignore` couvre `.env*` » ; le fichier réel couvre `.env`
et `.env.*` — un `foo.env` ou `prod.env.bak` passerait. De même
`credentials.json` seul (pas `credentials*`), `*.token` seul. Les non suivis
actuels ne contiennent aucun de ces noms (vérifié au checkpoint), mais le gel
+ régénération doit re-vérifier les **noms** sur l'état figé, pas hériter du
constat de 15:52.

### P1-3. Publication : contenu interne et licences, pas seulement des secrets

Pousser publie aussi : 243 fichiers de `docs/catalogue/` (rapports d'agents,
décisions, checkpoints mentionnant des chemins locaux — 16 fichiers avec
`/home/…/`), la matrice et les tranches `agent_*` non intégrées, sous une
licence source-available permanente alors que la base Craft est Apache-2.0
(notices du lot 1 committées dans le même push, cf. P0-1). Le plan traite la
publication comme un risque « secrets » ; c'est aussi une décision
licence/image. La décision n° 4 doit porter sur ce contenu précis, listé,
pas sur « le catalogue » en général.

### P1-4. Les 11 lots ne partitionnent plus l'arbre (et peut-être ne l'ont jamais fait)

Le découpage date du checkpoint de 15:52 (899 non suivis) ; l'arbre en compte
~1 022. Même à périmètre constant, des fichiers ne sont assignés à aucun lot
dans la description reprise : `scripts/stage-linux-tarball.sh` et son test
(modifiés, ni lot 1 ni lot 11 qui ne cite que les 3 scripts non suivis),
`yourcut/qa/` (1 fichier nouveau apparu depuis). Sans preuve mécanique —
union des lots = `git status` figé, lots deux à deux disjoints, contrôle par
script avant le premier commit — l'exécution « partie par partie » laissera
un reliquat non committé qu'on croira sauvegardé. C'est le risque symétrique
du P0-2.

### P1-5. CI : le plan se trompe de déclencheur, et `[skip ci]` est un faux garde-fou

Les trois workflows à déclenchement `push` ne visent que `main` (mesuré
ci-dessus). Pousser la branche de sauvegarde ne déclenche donc **aucune CI** :
le `[skip ci]` proposé est inutile, et surtout la « CI de validation lancée
ensuite, séparément et volontairement » n'existe pas sur la branche sauf
`workflow_dispatch` manuel workflow par workflow (possible, mais le plan ne
le dit pas et les filtres `paths` ne s'appliquent pas au dispatch). À
l'inverse, chaque cherry-pick/merge vers `main` (P0-3) déclenchera les
workflows selon les `paths` touchés — y compris avec les workflows modifiés
du lot 2, jamais exercés avant. Le plan doit : (a) retirer l'argument
« minutes Actions » ou le sourcer (dépôt public, aucun chiffre vérifié dans
le plan ; « minutes restantes » listé en non-vérifié), (b) dire comment les
lots sont testés **avant** `main` (dispatch sur la branche, ou tests locaux
nommés par lot), (c) prévoir l'échec CI sur `main` après intégration partielle.

### P1-6. Binaires : la décision est par dossier, le contenu est mixte

`docs/captures-linux/` (24 fichiers) et `docs/captures-pwa-tablette/`
(20 fichiers) contiennent aussi des rapports `.md`, des logs `.txt` et des
scripts `.cjs` — exclure « les captures » par dossier jette aussi ces preuves
et scripts, les inclure grave 29 PNG dans l'historique. Décision à prendre
par type de fichier, pas par dossier. Ajouter : provenance et contenu du
`.ico` (9 icônes embarquées, non inspectées), métadonnées des PNG (P1-1),
et le fait que les 30 fichiers vides non suivis seront committés tels quels
par un `git add` de zone — complétude des tranches `agent_*` toujours non
vérifiée, le plan le sait mais aucun lot ne prévoit leur tri.

## P2 — preuves, restauration, exploitation

- **Manifeste insuffisant comme référence de vérification.** Il ne couvre que
  le catalogue, exclut lui-même de ses agrégats, et ses comptes sont périmés
  (188 → 243, 596 → 661). La vérification n° 6 du plan (« comptes et hashes =
  manifeste régénéré ») ne prouve donc rien sur les 211 modifiés ni sur les
  zones hors catalogue. Exiger un manifeste d'état figé couvrant **tout**
  l'arbre inclus/exclu, par lot, avec l'hash d'arbre git de chaque commit
  comme preuve principale.
- **Compteur stable ≠ contenu stable.** Deux `wc -l` égaux à quelques minutes
  d'intervalle n'excluent ni réécriture à compte constant ni fichier à moitié
  écrit figé tel quel. Le gel a besoin d'un mécanisme (qui arrête quels
  agents/crons, comment on le prouve) et d'une empreinte de contenu, pas
  d'un compte. Aucun propriétaire ni durée de gel dans le plan.
- **`git ls-remote` prouve une référence, pas une complétude.** Combiné au
  P1-4, un push « vérifié » peut coexister avec un reliquat local jamais
  committé. La preuve de complétude est la partition (P1-4) + `git status`
  propre après commits, avant push.
- **Restauration bundle non testée dans le plan.** `git bundle verify` ne
  prouve pas un clone utilisable ; le clone d'un bundle `--all` démarre sur
  le HEAD du bundle (potentiellement `main` à l'ancien état, pas la branche
  de sauvegarde) — un testeur pressé conclura à tort. Exiger : clone du
  bundle re-téléchargé dans un dossier vierge, checkout explicite de la
  branche, comparaison au manifeste d'état figé. L'archive catalogue
  existante (789 fichiers, restauration prouvée à 15:57) est déjà périmée et
  sur la même VM : ne pas la compter comme filet.
- **B2 patch fragile.** `git diff > modifs.patch` sans `--binary
  --full-index`, liste de non suivis capturée à un instant différent du tar
  (course TOCTOU), dossiers vides perdus, bits exécutables à préserver. Si
  B2 est retenue, procédure exacte à écrire et restauration d'essai exigée
  comme pour B1.
- **Destination privée sous-spécifiée.** Drive/Dropbox : quota non vérifié
  (le plan le dit), mais aussi réglages de partage par défaut du connecteur
  d'upload, chiffrement (pas de bout en bout ; bundle non chiffré contenant
  tout l'historique + le travail non publié), nommage/versioning (écraser la
  sauvegarde précédente ?), et point de défaillance unique (un compte). Le
  plan ne propose ni chiffrement de l'archive ni deuxième copie.
- **Cycle de vie absent.** Que devient la branche de sauvegarde après
  intégration (suppression = perte du filet, conservation = historique
  public permanent des lots non intégrés) ? Procédure si un secret est
  découvert **après** push (révocation d'abord, réécriture d'historique
  ensuite — le plan le mentionne en risque mais pas en procédure) ? Qui
  exécute, qui vérifie, sur quelle machine le test de restauration ?
- **Chiffres cités sans source dans le plan** : limites GitHub « vérifiées par
  recherche web » sans URL ni date de page, « 22 Go » d'arbre et « 43,8 Mio »
  de pack non re-mesurés dans le plan (pack confirmé ici : 43,80 Mio),
  « 0 € » conditionné aux quotas non vérifiés. À sourcer ou à marquer comme
  hypothèses.

## Ce que le plan fait bien (à conserver)

Urgence et cause correctement mesurées ; refus de l'archive naïve de l'arbre
entier ; branche plutôt que `main` direct pour protéger `main` ; un seul push
contre le spam de cartes ; gel avant commit ; scan avant push ; vérification
post-push par clone frais et hashes plutôt que confiance ; décisions
explicitement réservées à Nlox ; non-vérifié listé honnêtement.

## Corrections minimales avant exécution

1. Reformuler en embranchement : publication immédiate acceptée (push
   branche) **ou** sauvegarde privée seule d'abord (B1 + tar des exclus),
   push après relecture. (P0-1, P0-2)
2. Liste exhaustive inclus/exclus sur état figé, partition en lots prouvée
   par script (union = statut, disjoints), reliquat = 0 ou abandon listé.
   (P1-4, P0-2)
3. Mécanique d'intégration réelle (cherry-picks ordonnés + tests par lot, ou
   merge unique assumé) et mode de test avant `main` vu les déclencheurs
   réels. (P0-3, P1-5)
4. Procédure de scan nommée (outil, périmètre, PNG/métadonnées, patch, faux
   positifs) avec rapport « 0 trouvaille ou fichiers listés ». (P1-1)
5. Manifeste d'état figé complet + restauration d'essai du bundle
   re-téléchargé, checkout explicite, avant de dire « sauvegardé ». (P2)

## Non vérifié par cette QA

Contenu sémantique des diffs et des tranches `agent_*` ; secrets encodés ou
rendus en image (scan limité aux motifs ci-dessus, pas d'OCR, pas
d'inspection des métadonnées PNG ni du `.ico`) ; quotas Drive/Dropbox et
réglages de partage ; minutes Actions ; comportement réel de GitHub
(secret scanning/push protection sur ce dépôt, protection de branche) ;
licences du contenu à publier au-delà du constat P1-3 ; tout changement
postérieur aux mesures ci-dessus — les compteurs montaient encore.
