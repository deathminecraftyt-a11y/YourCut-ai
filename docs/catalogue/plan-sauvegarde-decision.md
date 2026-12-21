# Plan de sauvegarde — document de décision (YourCut AI by Quantum)

Date : 2026-12-21. Pour Nlox. **Ce document ne décide rien et
n'exécute rien** : aucun commit, aucun push, aucun upload, aucun
branchement MCP, aucune autre modification. Il compare les options
pour que tu tranches la décision P0-1 du brief exécutif.

Sources relues intégralement :

- `docs/catalogue/brief-decisions-executif.md` (décision P0-1 :
  A = commits découpés + push vérifié, recommandé ; B = archive
  privée seule, commits plus tard)
- `docs/catalogue/plan-sauvegarde-hors-vm.md` (options A / B1 bundle /
  B2 tar+patch, hybride A+B1 recommandé, risques et vérifications)

Skills appliquées : `evidence-based-completion` (mesures datées,
non-vérifié explicite) et `critic-loop` (passe adversariale en §7).

## 1. État mesuré le 2026-12-21 à 16:53 CET (lecture seule)

| Élément | Mesure |
|---|---|
| HEAD local | `1709a719e73be2a49dd67ceb7f538b074afbe290` (= `origin/main` selon le plan hors VM ; état distant **non re-vérifié en ligne** ici) |
| Fichiers modifiés non commités | **211** (+9 518 / −1 493 lignes) |
| Fichiers non suivis | **2 026** (`git status`) / 2 027 (`git ls-files`) — écart de 1 pendant la mesure même : **des agents écrivaient encore** |
| Stagé / stash | 0 / 0 |
| Non suivis par type | 1 278 `.py`, 381 `.md`, 305 `.json`, 35 `.png`, 13 `.txt`, 1 `.patch`, 1 `.ico`, divers |
| Non suivis par zone | `yourcut/` 1 463, `docs/` 565, `LICENSES/` 9, autres 9 |
| Taille des non suivis | 31 336 967 octets (~30 Mio) ; plus gros fichier 911 321 octets (capture PNG) |
| Binaires non suivis | **36** (35 PNG + `assets/logo/yourcut.ico`), tous < 1 Mio |
| Fichiers ignorés | **50 999**, non classés |
| Pack git | 43,8 Mio ; `.git` 52 Mio |
| Noms de fichiers sensibles parmi les non suivis | aucun (`.env*`, `*.pem`, `*.key`, `*.token`, `credentials*`, `service-account*`, `*secret*`) — **noms seulement, contenu non scanné** |

Conséquences directes :

- Les compteurs des sources sont déjà périmés (brief : ~1 053 non
  suivis ; plan hors VM à 16:07 : ~1 005 ; mesure à 16:53 : 2 026).
  **Aucun chiffre ne doit servir à exécuter sans gel puis recomptage.**
- La taille n'est un obstacle pour aucune option : ~30 Mio de non
  suivis, aucun fichier proche des limites GitHub citées par le plan
  hors VM (avertissement 50 Mio, blocage 100 Mio par fichier).
- Le risque principal reste entier : perte ou remplacement de la VM
  avant sauvegarde vérifiée = perte des 211 modifiés et des ~2 026
  non suivis. Un manifeste vérifie une copie, il ne la reconstruit pas.

## 2. Le point que la décision doit trancher

Sauvegarder et publier sont deux actes différents, mais le dépôt
distant `deathminecraftyt-a11y/YourCut-ai` est **public** (affirmé par
le plan hors VM, non re-vérifié en ligne dans cette mission). Donc :

> **Pousser une branche `sauvegarde-…` sur ce dépôt, c'est publier.**
> Une branche n'est pas un espace privé : tout ce qu'elle contient
> devient lisible par tous, et l'historique git rend le retrait
> ultérieur difficile (réécriture d'historique, et révocation si un
> secret a fuité).

La vraie question P0-1 est donc : **sauvegarde privée d'abord, puis
publication décidée séparément — ou publication immédiate comme moyen
de sauvegarde ?** Les options ci-dessous séparent ces deux actes.

Précision de vocabulaire, car les sources ne nomment pas pareil :

- Le « B » du brief (archive privée seule, **commits plus tard**) ne
  couvre pas tout : c'est la forme faible, proche du B2 du plan.
- Le « B1 » du plan (commits locaux d'abord, puis `git bundle` déposé
  en privé) couvre modifiés + non suivis inclus dans les commits,
  avec historique complet et restauration par `git clone`. Ce n'est
  pas le B du brief.

## 3. Comparaison des options

### Option 0 — Ne rien faire pour l'instant

- Avantage : zéro risque de publication ou de fuite.
- Inconvénient : risque de perte total et croissant (le compteur de
  non suivis a doublé entre 16:07 et 16:53). Rejetée par les deux
  sources ; listée seulement pour que le refus soit explicite.

### Option 1 — Publication seule (P0-1 A du brief, sans filet privé)

Commits découpés en lots, push vérifié sur le remote.

- **1a, branche `sauvegarde-2026-12-21` d'abord (forme du plan hors
  VM)** : le travail est hors VM et diffable, sans prétendre qu'il est
  intégré ou testé ; merge vers `main` lot par lot après tests.
- **1b, commits directs sur `main`** : du code non testé devient la
  référence publique ; un lot cassé (par ex. les prototypes
  `agent_*` ramassés par la collecte de tests) peut casser la CI de
  `main`. Déconseillée tant que les lots ne sont pas prouvés.
- Avantages : gratuit, historique diffable et restaurable fichier par
  fichier, vérification par hash de commit, restauration = clone,
  aucune copie opaque.
- Inconvénients : **publication immédiate et quasi irréversible** du
  catalogue, des docs et des prototypes non relus ; les captures PNG
  incluses entrent dans l'historique pour toujours ; aucun filet si
  un secret passe le scan (il est public dès le push) ; le push peut
  déclencher la CI selon les triggers des workflows (non vérifiés
  ici) et consommer des minutes Actions — le plan hors VM propose
  `[skip ci]` sur le dernier commit, à confirmer contre les triggers
  réels avant exécution.
- Verdict : efficace comme sauvegarde, mais elle force la décision de
  publication en même temps que la sauvegarde. Acceptable seulement
  si tu donnes explicitement l'accord de publier l'état actuel.

### Option 2 — Sauvegarde privée seule, forme forte (B1 du plan)

Commits locaux en lots sur une branche de sauvegarde, puis
`git bundle create` déposé sur un stockage privé déjà connecté
(Google Drive ou Dropbox ; quota restant non vérifié), **sans push**.

- Avantages : aucune publication ; historique complet, restauration
  prouvable par `git bundle verify` + clone d'essai ; capture exacte
  des 211 modifiés et des non suivis inclus ; rapide (~dizaines de
  Mio) ; la décision de publier reste ouverte et réversible.
- Inconvénients : copie unique si un seul stockage (à doubler : deux
  destinations privées, ou versions datées jamais écrasées) ; pas de
  diff en ligne ni de collaboration ; restauration manuelle ; le
  stockage privé n'est pas chiffré de bout en bout par défaut — un
  lien de partage mal réglé ou un compte compromis expose l'archive,
  secrets éventuels inclus. Chiffrer le bundle avant dépôt est
  possible, mais la perte de la clé = perte de la sauvegarde : à ne
  faire que si la clé est conservée hors VM de façon sûre.
- Verdict : sauvegarde réelle et complète, contrairement au B du
  brief, à condition que les commits locaux couvrent tout (voir §5,
  porte G3) et que la restauration soit prouvée (porte G4).

### Option 3 — Sauvegarde privée seule, forme faible (B2 du plan = B du brief)

`git diff > modifs.patch` + archive tar des non suivis, déposée en
privé, commits plus tard.

- Avantages : aucune publication, aucun commit à préparer, rapide.
- Inconvénients : restauration en deux morceaux, fragile (le patch
  peut ne pas s'appliquer proprement sur un HEAD différent ; un
  `git diff` sans `--binary` perd les modifications binaires ;
  suppressions, renommages et modes de fichiers sont mal représentés) ;
  risque d'oublier une catégorie (le manifeste actuel ne couvre que
  le catalogue, pas les 211 modifiés) ; copie opaque, pas d'historique.
  Une archive sur le stockage Muse à lien expirant n'est **pas** une
  sauvegarde durable ; un asset de release GitHub serait public sur ce
  dépôt : les deux sont à exclure comme destination.
- Verdict : filet d'urgence seulement, si les commits sont impossibles
  dans l'immédiat. Ne ferme pas P0-1 à elle seule.

### Option 4 — Hybride séquencé (recommandée) : privé d'abord, publication ensuite et séparément

C'est l'hybride A+B1 du plan hors VM, avec l'ordre rendu explicite et
la publication conditionnée à ton accord distinct :

1. Gel des écritures, manifeste régénéré sur l'arbre figé.
2. Scan secrets + tri des binaires (§4).
3. Commits locaux en lots sur branche `sauvegarde-2026-12-21`.
4. **Bundle déposé en privé et restauration prouvée** → à ce stade,
   le risque de perte est fermé, sans rien avoir publié.
5. **Seulement sur ton accord explicite de publication** : un seul
   push de la branche, vérification distante, puis merge vers `main`
   lot par lot après tests/CI.

- Avantages : le risque de perte est fermé dès l'étape 4, avant toute
  exposition ; si le scan ou une relecture trouve un problème après
  l'étape 4, rien n'est public ; la publication reste une décision
  séparée, prise en connaissance de cause ; coût 0 € (GitHub gratuit,
  quotas Drive/Dropbox existants, aucun Git LFS nécessaire vu les
  tailles < 1 Mio par fichier).
- Inconvénients : deux gestes au lieu d'un (bundle + push) ; tant que
  l'étape 5 n'a pas eu lieu, pas de diff en ligne ; si tu refuses la
  publication durablement, l'option 4 retombe sur l'option 2 et il
  faut alors une seconde copie privée.
- Correspondance avec le brief : c'est P0-1 **A** (commits découpés +
  push vérifié, captures exclues, portes durcies), simplement
  **séquencé** avec un filet privé avant le push. Ce n'est pas le B
  du brief.

## 4. Risques transverses (toutes options)

### Secrets

- `.gitignore` couvre `.env`, `.env.*`, `.envrc`, `*.pem`, `*.key`,
  `*.keystore`, `*.token`, `credentials.json`, `service-account*.json`,
  `target/`, `**/target/`, `models/`, `**/models/`, `.cache/`,
  `__pycache__/`, `*.pyc` (vérifié par lecture du fichier, lignes
  2–42). Il ne couvre **pas** un secret collé en dur dans un `.py`,
  `.json`, `.md` — or les non suivis comptent 1 278 `.py`, 305
  `.json`, 381 `.md`.
- Aucun nom de fichier sensible parmi les non suivis (mesure §1),
  mais le **contenu n'a jamais été scanné** : c'est le trou principal,
  commun aux deux sources. Le patch orphelin
  `docs/mcp-quantum-yourcut-staged.patch` (présent, contenu non
  vérifié) est à relire avant tout lot qui l'inclurait.
- Avant tout commit destiné à sortir de la VM (push **ou** bundle) :
  scan du contenu des lots sur motifs de clés/tokens, rapport en
  « 0 trouvaille » ou liste de fichiers **sans jamais afficher les
  valeurs** ; contrôle visuel des captures (un écran peut montrer un
  token, un e-mail, une URL signée). Tout secret trouvé est retiré du
  lot **avant** commit ; s'il a déjà circulé, il doit être révoqué —
  le retirer du dépôt ne suffit pas.
- Limites du scan à assumer : faux négatifs possibles (secret encodé,
  coupé en morceaux, dans une image sans OCR). Le scan réduit le
  risque, il ne le prouve pas nul — d'où l'intérêt du filet privé
  avant publication (option 4).

### Binaires et captures

- 36 binaires non suivis : 14 PNG `docs/captures-linux/`, 15 PNG
  `docs/captures-pwa-tablette/`, 6 PNG `docs/connexion/captures/`,
  1 ICO `assets/logo/yourcut.ico`. Aucun problème de limite GitHub,
  mais un commit les grave dans l'historique définitivement (chaque
  clone futur les télécharge), et un PNG peut porter des métadonnées
  (texte, EXIF) en plus de ce que l'écran montre.
- Choix possibles : (a) captures exclues du dépôt, gardées dans le
  bundle privé seulement — recommandé pour `captures-linux/` et
  `captures-pwa-tablette/` (preuves régénérables) ; (b) committer
  seulement celles qui documentent durablement (par ex.
  `docs/connexion/`) après contrôle visuel ; (c) tout committer en
  connaissance de cause. Git LFS : inutile ici (< 5 Mio au total).
  L'ICO du logo relève du choix (b) : actif durable, à committer si
  sa provenance/licence est claire (non vérifiée ici).
- Ne jamais inclure, ni dans un commit ni dans une archive manuelle :
  `target/`, `__pycache__/` et `.pyc`, `.cache/`, modèles IA — déjà
  ignorés, mais une archive tar sans exclusions explicites emporterait
  l'arbre entier (22 Go selon le plan hors VM).

### Fichiers ignorés

- 50 999 ignorés non classés. La plupart sont régénérables
  (`target/`, caches, `.pyc`), mais ce n'est pas prouvé pour tous :
  un ignoré peut être irremplaçable (clé locale, modèle, donnée).
  Avant de déclarer la sauvegarde complète, l'inventaire des ignorés
  doit être classé avec verdict par catégorie : régénérable /
  archive privée / abandon signé par toi (porte du brief P0-1 A).
  L'inventaire lui-même reste privé : une liste de chemins peut déjà
  révéler des informations.

### Licence et publication

- Publier (option 1 ou étape 5 de l'option 4) rend le code et les
  docs lisibles sous les termes affichés du dépôt alors que des
  fichiers de licence sont eux-mêmes parmi les 211 modifiés
  (`LICENSE`, `LICENSES/`, `NOTICE`, `THIRD-PARTY.md`) : publier un
  état de licence à moitié mis à jour crée une ambiguïté juridique
  qu'un bundle privé évite. Les notices des bibliothèques Craft
  doivent accompagner toute distribution ; leur présence dans un
  artefact livré n'est pas prouvée (brief, §1). Ce document ne donne
  pas d'avis juridique : la validation de la licence reste à toi.

### CI et coût

- Un push de branche peut déclencher les workflows du dépôt selon
  leurs triggers (non vérifiés ici) : minutes Actions consommées,
  échecs publics possibles sur du code non testé. À vérifier avant
  l'étape 5 ; `[skip ci]` n'est efficace que s'il est porté par le
  commit de tête vu par GitHub, ce qui doit être confirmé, pas supposé.

## 5. Étapes après ta décision (rien ne démarre avant)

Chaque porte doit être prouvée avant de passer à la suivante ; un
échec à une porte arrête la séquence et se rapporte tel quel.

- **G0 — Gel.** Arrêt/pause des agents qui écrivent dans l'arbre ;
  deux mesures `git status --porcelain --untracked-files=all | wc -l`
  identiques à quelques minutes d'intervalle. Sans gel stable, aucun
  compte ne vaut.
- **G1 — Manifeste et inventaire.** Manifeste régénéré sur l'arbre
  figé (comptes + SHA-256 agrégés) ; inventaire des 50 999 ignorés
  classé avec verdicts (régénérable / archive privée / abandon signé).
- **G2 — Scan.** Scan secrets du contenu des lots (rapport sans
  valeurs), relecture du `.patch` orphelin, contrôle visuel des
  captures retenues, liste explicite des binaires inclus/exclus selon
  ton choix. Tout secret trouvé = retrait avant commit, révocation
  s'il a circulé.
- **G3 — Commits locaux.** Lots cohérents (découpage en 11 lots du
  plan hors VM : licences/racine → CI → craft par crate → moteurs →
  web → MCP → divers → catalogue code → docs catalogue → docs
  restants → packaging), sur branche `sauvegarde-2026-12-21` ; par
  lot, `git diff --cached --stat` relu, compte de fichiers égal au
  compte annoncé, aucun fichier hors zone, égalité mécanique entre
  stagé et manifeste. À la fin : `git status` ne montre plus que ce
  qui est explicitement exclu (captures, ignorés classés).
- **G4 — Filet privé prouvé.** `git bundle create` ; SHA-256 calculé ;
  dépôt sur la destination privée choisie (partage vérifié fermé,
  aucun lien public) ; re-téléchargement, SHA-256 recalculé et égal ;
  `git bundle verify` ; clone d'essai hors du dépôt de travail,
  comptes et hashes égaux au manifeste, `git status` propre dans le
  clone. **C'est cette porte qui ferme le risque de perte.** Tant
  qu'elle n'est pas prouvée, la sauvegarde est « en cours », pas faite.
- **G5 — Publication (seulement si tu l'accordes).** Vérification des
  triggers CI et de l'effet `[skip ci]` ; un seul push de la branche
  (une seule carte d'approbation) ; `git ls-remote` égal au hash
  local ; clone frais depuis le distant, comptes/hashes égaux au
  manifeste ; tests ciblés sur le clone, résultat réel consigné.
- **G6 — Intégration.** Merge vers `main` lot par lot après tests/CI
  par lot ; second push explicite incluant registre, renommages et
  copies de licences = sortie d'étape 0 du brief. Aucun lot n'est
  déclaré intégré sur la seule foi d'un push.
- **G7 — Suite.** Bundle daté conservé tel quel (jamais écrasé) ;
  cadence de sauvegarde suivante décidée ; si la publication est
  refusée ou différée durablement, seconde copie privée créée et
  vérifiée comme en G4.

Si tu choisis l'option 2 (privé seul), la séquence s'arrête après G4,
plus la seconde copie de G7. Si tu choisis l'option 1 (publication
seule), G4 est sauté — en acceptant qu'aucun filet privé n'existe si
le push expose quelque chose. L'option 3 ne suit que G0–G2 puis une
archive vérifiée par hash et restauration d'essai, et laisse P0-1
ouvert.

## 6. Décision demandée

Réponse minimale, copiable en changeant les choix voulus :

```
Sauvegarde : hybride (privé d'abord, publication ensuite sur mon accord)
Destination privée : Google Drive / Dropbox
Captures PNG : exclues du dépôt, bundle privé seulement
Branche sauvegarde d'abord, pas main direct : oui
```

Alternatives en une ligne : « privé seul » (option 2, pas de
publication), « publication seule sur branche » (option 1a, j'accorde
la publication de l'état actuel), « archive d'urgence » (option 3).
Sans ta réponse, rien n'est exécuté et le risque de perte reste entier.

## 7. Passe critique (critic-loop) et limites

Failles cherchées activement dans ce document et les sources, et
comment elles sont traitées :

- « Une branche de sauvegarde protège de la publication » — **faux**
  sur un dépôt public ; corrigé en §2, c'est le cœur de la décision.
- « Le B du brief et le B1 du plan sont la même option » — faux ;
  distingués en §2 pour éviter un choix sur un malentendu.
- « Un bundle suffit » — seulement si les commits couvrent tout
  (modifiés + non suivis) et si la restauration est prouvée ; portes
  G3/G4. Un bundle créé avant la fin des lots ne sauvegarde que l'état
  commité à cet instant.
- « Le scan secrets rend la publication sûre » — faux négatifs
  possibles (encodage, images) ; le scan est une réduction de risque,
  d'où le séquencement privé d'abord.
- « Les ignorés sont régénérables » — non prouvé pour 50 999
  fichiers ; classement exigé en G1 avant de dire « complet ».
- « `[skip ci]` évite la CI » — dépend des triggers et du commit de
  tête ; à vérifier en G5, pas supposé.
- « Le stockage privé est sûr » — pas de chiffrement de bout en bout
  par défaut, risque de lien de partage et de compte ; partage fermé
  vérifié en G4, chiffrement optionnel avec risque de clé discuté en
  option 2.
- Compteurs périssables : l'arbre bougeait pendant la rédaction même
  (écart 2 026/2 027 en §1) ; tous les chiffres sont datés et à
  recompter après gel.

Non vérifié dans cette mission (lecture documentaire + mesures git
en lecture seule uniquement) : visibilité réelle du dépôt distant et
état de `origin/main` en ligne ; contenu des 211 diffs et des ~2 026
non suivis (aucun scan de contenu exécuté ici, volontairement) ;
contenu visuel des 35 captures ; provenance de l'ICO ; quotas
Drive/Dropbox et minutes Actions restantes ; triggers CI ; état des
tests sur cet arbre ; validité juridique de la licence ; tout
changement postérieur au 2026-12-21 16:53 CET.

Preuve de non-exécution : cette mission n'a écrit que ce fichier ;
aucun commit, push, upload ou branchement n'a été fait.
