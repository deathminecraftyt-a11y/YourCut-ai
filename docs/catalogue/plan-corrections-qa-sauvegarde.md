# Plan de corrections — QA du plan corrigé de sauvegarde hors VM YourCut

Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier.
**Aucun upload, aucun commit, aucun push, aucune valeur de secret.**
Lecture : `qa-plan-corrections-sauvegarde.md` (verdict : plan corrigé
structurellement bon mais **non exécutable tel quel**, P0-A/B/C + P1-1 à
P1-8 + P2) et `plan-corrections-sauvegarde.md` (le plan à corriger).
Méthode (skill `root-cause-debugger`) : pour chaque P0, reproduction
documentaire, hypothèses éliminées, cause racine, correction à appliquer
**par le propriétaire dans `plan-corrections-sauvegarde.md`**, preuve de
fermeture et test de non-régression. Ce document ne modifie pas le plan
lui-même, ne gèle aucun compte et ne tranche aucune décision de Nlox :
les arbitrages sont nommés, avec le défaut recommandé par la QA ou ici.

## Mesure fraîche (périssable, à refaire au gel)

HEAD inchangé `1709a719e73be2a49dd67ceb7f538b074afbe290`, porcelain
`--untracked-files=all` : **1 264** (211 ` M`, 1 053 `??`), 0 stagé,
0 stash, 1 branche locale (`main`), 1 worktree, aucun nom avec espace.
Ignorés : **50 570** au comptage par classe ci-dessous (50 563 quelques
minutes avant : l'arbre bouge encore pendant la rédaction, et ce
fichier-ci ajoute +1 en L9 dès son écriture). Outils toujours absents :
`gitleaks`, `trufflehog`, `detect-secrets`, `pngcheck`, `exiftool`,
`tesseract`, `age` ; `gpg` présent. Workflows : `ci-yourcut.yml`,
`licences.yml`, `packaging.yml`, `release-test.yml`, `wasm-manuel.yml`.
Classes ignorées mesurées (comptes seuls, aucun contenu lu) :
`target/` 36 661 ; `.cache/venv-captions` 4 925, `venv-kokoro` 4 017,
`venv-scenes` 2 684 ; `__pycache__`/`.pyc` 535 ; `.cache/bench-target`
912, `yc-appearance` 549, `linux-install` 64, `shorts-phase0` 61,
`craft` 42, `home-fresh` 38, `models` 20, `ci-artefacts`/`ci2`/`ci5`
9 chacun, `installers` 6, `bench-cargo-home` 5, `audit` 4,
`release-test` 4, `short-madara` 3, `ci3`/`ci4` 3 chacun,
`release-test2` 2, plus 3 fichiers isolés sous `.cache/` dont
`sauvegarde-catalogue-2026-12-21.tar.gz`.

## Vue d'ensemble

| # | Défaut (QA) | Cause racine | Ferme quand |
|---|---|---|---|
| P0-A | Gel non tenu jusqu'au staging : contenu non scanné committable | G0 prouve un instant, G3 ne contrôle que des comptes ; rien ne lie octets scannés = octets committés | Instantané figé + égalité mécanique blobs stagés = manifeste, gel re-prouvé jusqu'à G4 |
| P0-B | Preuve de sauvegarde dans aucun artefact ; G6 impossible tel qu'écrit | « Consigné » sans lieu ni artefact ; égalité de manifestes demandée entre deux états de statuts différents | 3e artefact métadonnées téléversé, son SHA-256 hors de lui-même, G6 défini en projection |
| P0-C | « Exhaustif » = porcelain seul ; ~50,6 k ignorés non classés | Partition définie sur `git status`, pas sur l'arbre de travail | Inventaire des ignorés par classe, verdict par classe, G1 étendue, 0 classe sans verdict |
| P1-1..8 | `.gitignore` faux, scan flou, globs, chiffrement sans clé, cas git/tar, CI/dispatch, sous-décisions, séquencement | Procédures nommées mais non spécifiées au niveau exécutable | §4–§7 ci-dessous appliqués dans le plan avant G0 |

Ordre d'application : P0-A/B/C d'abord (ils changent les portes), puis
P1-1/P1-3 (faits et règles), P1-2/P1-4 (scan et destination, qui
conditionnent la préparation **avant** gel), P1-5/P1-6 (mécanique),
P1-7 (décisions avec défauts), P1-8 (arbitrage filet intermédiaire),
P2 en dernier. Aucune exécution (G0) avant que les corrections P0 et
P1-1 à P1-4 soient écrites dans le plan ; les autres avant la porte
qu'elles concernent.

## 1. P0-A — Lier octets scannés et octets committés

**Reproduction.** Compteurs mesurés en direct : 1 242 (plan) → 1 247
(simulation) → 1 253 (QA) → 1 264 (ici), HEAD constant. G0 (deux
manifestes identiques à ≥ 5 min) prouve un instant ; entre le scan et
le `git add` d'un lot, une modification à compte constant passe G3
(comptes + `diff --cached --stat` relu) sans avoir été scannée.
Hypothèses éliminées : « le hash d'arbre consigné le révèle » (non,
mesuré après coup, sans référence) ; « les agents sont arrêtés »
(non prouvé après G0, contredit par les compteurs).

**Cause racine** : le plan prouve des **comptes et des instants**, pas
une **identité d'octets** de bout en bout (manifeste → scan → staging
→ commit → bundle).

**Correction à écrire dans le plan** (les deux mécanismes, pas l'un
ou l'autre) :

1. **Instantané figé** : dès le manifeste d'état figé généré, copie du
   périmètre complet (inclus + EXCLU-PRIVÉ) vers un dossier hors dépôt,
   permissions `0700`, sans suivre les liens symboliques, chemins
   relatifs préservés. Le scan (G2) opère **uniquement** sur cet
   instantané — c'est aussi la définition de la « copie exportée »
   floue de P1-2. SHA-256 de chaque fichier copié = manifeste, vérifié
   à la copie ; suppression de l'instantané consignée après G4 (c'est
   une copie de plus d'éventuels secrets, en `/tmp` partagé entre
   agents : durée de vie minimale, jamais téléversée telle quelle).
2. **Égalité blobs = manifeste, par lot, immédiatement avant staging** :
   re-calcul du SHA-256 de chaque fichier du lot dans l'arbre de
   travail et comparaison au manifeste ; staging par liste NUL avec
   `--literal-pathspecs` (P1-5) ; puis égalité mécanique entre les
   blobs stagés (`git ls-files --stage`, hash de blob par chemin) et
   le hash de blob attendu dérivé du contenu du manifeste
   (`git hash-object` sur l'instantané, pas sur l'arbre vivant).
   Tout écart = arrêt, nouveau gel, re-scan du lot concerné — jamais
   de « re-add » silencieux.
3. **Gel tenu et re-prouvé jusqu'à G4 terminé** : manifeste régénéré
   et comparé à la fin de G2, avant G3, après G3 (reste =
   EXCLU-PRIVÉ + ABANDON, en hashes, pas en comptes) et avant la
   création du bundle. Propriétaire du gel et liste des agents/crons
   pausés consignés dans l'artefact métadonnées (P0-B). Durée estimée
   du gel annoncée avant G0 (P1-8).
4. **Préparation avant gel** : installation des outils de scan
   (P1-2), vérification du compte de destination et des quotas
   (P1-4), inventaire des ignorés (P0-C) se font **avant** G0 — rien
   qui écrive dans le dépôt ou attende une carte pendant le gel, sauf
   les commits eux-mêmes.

- **Preuve de fermeture** : le plan nomme l'instantané, l'égalité
  blobs/manifeste par lot et les 4 re-preuves du gel ; un essai à blanc
  sur un lot fictif (fichier modifié entre manifeste et staging)
  fait échouer la porte dans le test du script de partition.
- **Non-régression** : le script échoue si un hash stagé ≠ manifeste,
  si un fichier du lot a changé depuis le gel, ou si le reste après
  G3 contient autre chose qu'EXCLU-PRIVÉ + ABANDON en hashes.

## 2. P0-B — Artefact de métadonnées et G6 en projection

**Reproduction.** Manifeste, listes de partition, script
`/tmp/partition.py`, rapport de scan, allowlist, hashes d'arbre et
décisions sont « consignés » sans lieu ; bundle et tar ne les
contiennent pas. Et « manifeste régénéré sur le clone = manifeste
d'état figé » est littéralement impossible : dans le clone les
fichiers committés sont propres (pas ` M`/`??`), le lot n'est plus
dérivable du statut, les ABANDON sont absents, l'archive `.cache/`
extraite est ignorée donc invisible, les tests G6 créent des
fichiers. Hypothèse éliminée : « l'exécutant adaptera » — adapter
une égalité, c'est l'affaiblir sans le dire.

**Cause racine** : la preuve est pensée comme un journal de
l'exécutant, pas comme un artefact survivant à la VM ; la
comparaison G6 compare deux représentations différentes du même état.

**Correction à écrire dans le plan** :

1. **Troisième artefact, indissociable des deux autres** :
   `yourcut-metadonnees-2026-12-21-v1.tar.gz`, téléversé avec bundle
   et tar des exclus (donc +1 carte d'approbation, comptée en P1-4).
   Contenu minimal : manifeste d'état figé ; listes par lot (NUL) ;
   script de partition **et** version/hash des règles appliquées ;
   rapport de scan + allowlist justifiée ; inventaire des ignorés par
   classe et verdicts (P0-C) ; décisions de Nlox enregistrées
   (route, exclus/abandon, destination, chiffrement — hors dépôt,
   ce qui lève la circularité de P1-7) ; hashes d'arbre par lot ;
   SHA-256 du bundle et du tar des exclus ; journal des commandes
   G0–G6 ; état local hors fichiers re-prouvé (P0-C). Son propre
   SHA-256 est consigné **hors de lui-même** : message à Nlox et/ou
   second emplacement privé — un manifeste ne contient pas son
   propre hash.
2. **Format du manifeste au bit près** (lève aussi P1-5) : JSON Lines,
   une ligne par chemin, tri `LC_ALL=C` sur les octets du chemin ;
   champs `chemin`, `statut`, `octets`, `sha256` (contenu du fichier ;
   pour un lien symbolique, octets de la cible, mode git `120000` ;
   pour un supprimé `D`, `sha256: null`, `octets: 0`), `lot`,
   `mode_git` (`100644`/`100755`/`120000`, pas un booléen).
   SHA-256 agrégé = SHA-256 des octets du fichier manifeste ainsi
   défini. Comparer des **blobs**, pas des fichiers sur disque
   (aucun `.gitattributes`, `core.autocrlf` non défini ici : le hash
   disque peut différer du blob sur une autre machine — le dire).
3. **G6 redéfini en projection** : l'égalité exigée porte sur
   l'ensemble `(chemin, sha256 du contenu, mode_git)` des fichiers
   inclus + EXCLU-PRIVÉ, statut et lot exclus, ABANDON vérifiés
   absents par chemin. Ordre fixé : clone du bundle re-téléchargé →
   checkout explicite de la branche → extraction du tar des exclus →
   **contrôle de projection et `git status` d'abord** (reste attendu :
   EXCLU-PRIVÉ en non suivi, archive `.cache/` éventuelle vérifiée
   par hash direct puisqu'ignorée) → **tests ensuite**, dans une
   copie séparée du clone ou avec nettoyage (`__pycache__` au minimum)
   et re-contrôle de statut après. Hash d'arbre du dernier commit =
   celui de G3, inchangé.
4. **Vérificateur** : « idéalement différent » devient : restauration
   dans un dossier vierge hors dépôt (déjà prévu) + journal complet
   dans les métadonnées ; si le même exécutant fait G5–G6, c'est
   écrit comme limite de la preuve, pas passé sous silence (P2).

- **Preuve de fermeture** : le plan liste le contenu des métadonnées,
  le format du manifeste et la projection G6 ; essai à blanc :
  projection régénérée depuis un clone d'essai local = projection du
  manifeste, avant tout upload réel.
- **Non-régression** : G5 exige 3 SHA-256 recalculés (bundle, tar,
  métadonnées) ; G6 échoue sur tout écart de projection, tout ABANDON
  présent, tout fichier non suivi hors EXCLU-PRIVÉ avant tests.

## 3. P0-C — Classer les ignorés, pas seulement le porcelain

**Reproduction.** ~50,6 k fichiers ignorés mesurés (classes
ci-dessus), hors partition : ni lot, ni EXCLU-PRIVÉ, ni ABANDON, sauf
l'unique archive `.cache/sauvegarde-catalogue-2026-12-21.tar.gz`.
L'essentiel est visiblement régénérable (`target/` 36 661, venvs
11 626, `.pyc` 535, `bench-target` 912), mais `yc-appearance` (549),
`linux-install` (64), `shorts-phase0` (61), `craft` (42),
`home-fresh` (38), `models` (20), `installers` (6), `audit` (4),
les `ci*`/`release-test*` et les scripts isolés ne sont qualifiés
nulle part : preuves de QA, binaires officiels, poids de modèles
re-téléchargeables ou non — inconnu. Hypothèse éliminée : « ignoré =
régénérable » (le commentaire du `.gitignore` dit lui-même « binaires
officiels, clones d'audit, preuves » pour `.cache/`).

**Cause racine** : même que le P0-2 d'origine, déplacée : l'exhaustivité
est définie sur la vue de git, pas sur ce qui disparaît avec la VM.

**Correction à écrire dans le plan** :

1. **Inventaire par classe avant G0** (préparation, §1.4), par script :
   regroupement `target/**`, `.cache/<premier niveau>`,
   `__pycache__`/`.pyc`, `models/**` et extensions de poids,
   « autre » ; par classe : compte, taille totale, verdict. Les noms
   sensibles éventuels se **comptent**, ne s'affichent pas.
2. **Verdict par classe, trois issues seulement** : *régénérable
   justifié* (commande de régénération nommée : build Rust, création
   de venv, compilation Python — pas « c'est du cache ») ; *versé au
   tar des exclus* (preuves, binaires non re-téléchargeables, poids
   de modèles non épinglés) ; *ABANDON signé* par Nlox, classe par
   classe. Toute classe « autre » non vide ou sans verdict bloque G1.
   Défauts proposés à confirmer : `target/`, venvs, `.pyc`,
   `bench-target`, `bench-cargo-home` = régénérables ; `models`
   (20) = régénérable seulement si chaque poids est épinglé SHA-256
   et re-téléchargeable, sinon tar ; `yc-appearance`,
   `linux-install`, `shorts-phase0`, `home-fresh`, `installers`,
   `audit`, `ci*`, `release-test*`, scripts isolés = à qualifier un
   par un avant verdict, tar par défaut si doute.
3. **Porte G1 étendue** : porcelain partitionné (RELIQUAT = 0)
   **et** classes ignorées classées (0 classe sans verdict) **et**
   état local hors fichiers re-prouvé : index vide (0 stagé), stash,
   branches, worktrees, hooks, config git pertinente — valeurs de
   config jamais affichées, présence/absence seulement. Aujourd'hui
   0/0/1/1 ; c'est une porte, pas un acquis.
4. L'inventaire et les verdicts entrent dans l'artefact métadonnées
   (P0-B) ; les classes versées au tar rejoignent sa liste et son
   SHA-256, et la projection G6 les couvre par hash direct.

- **Preuve de fermeture** : table des classes avec verdicts dans le
  plan (comptes datés, périssables) et G1 reformulée ; essai à blanc
  du script d'inventaire : somme des classes = total ignoré mesuré.
- **Non-régression** : G1 échoue si une classe apparaît sans verdict
  entre l'inventaire et le gel, ou si l'état local hors fichiers a
  changé depuis la préparation.

## 4. P1-1 et P1-3 — Faits et règles de partition exacts

- **P1-1** : corriger le fait faux du §Scan point 1. Le `.gitignore`
  réel (non modifié, relu ici) couvre aussi `*.pem`, `*.key`, `*.p12`,
  `*.pfx`, `id_rsa`/`id_rsa.*`, `id_ed25519`/`id_ed25519.*`,
  `service-account*.json`, `.envrc`, `*.keystore`, `*.jks`, `.npmrc`,
  `.netrc`, les poids de modèles et `target/`, en plus de `.env`,
  `.env.*` (avec `!.env.example`), `credentials.json`, `*.token`.
  Les vrais trous à nommer : `foo.env`, `prod.env.bak`,
  `credentials*` hors `credentials.json`. Règle : citer le fichier
  mesuré et sa date, ou ne rien affirmer dessus.
- **P1-3** : règles réécrites en **prédicats exacts** (préfixe de
  chemin + suffixe d'extension insensible à la casse), plus de globs
  ambigus (`docs/**/*.png` peut rater un PNG à la racine de `docs/`
  selon la bibliothèque ; `.PNG` non tranché). Les attrape-tout
  L7/L10/L11 sont bornés par une **porte** : toute extension ou tout
  sous-dossier de premier niveau absent de la liste gelée part en
  RELIQUAT et bloque, au lieu d'être absorbé en silence — RELIQUAT = 0
  prouve la couverture, pas la sûreté. Détection binaire **par
  contenu** (pas seulement par extension) pour tout fichier non texte
  du périmètre inclus. Critère d'assignation manuelle écrit pour les
  cas hors règles (futur `craft/Cargo.toml` partagé, `.gitignore`
  modifié, nouveau fichier racine) : assignation consignée dans les
  métadonnées, jamais par défaut dans un attrape-tout.
- **Preuve** : simulation rejouée avec les prédicats sur l'arbre du
  moment, somme = porcelain du moment, RELIQUAT = 0, et cas limites
  testés dans le script (`docs/x.PNG`, `docs/x.pdf`,
  `yourcut/nouveau/x.txt` → RELIQUAT ou EXCLU, jamais lot silencieux).

## 5. P1-2 et P1-4 — Scan et destination spécifiés avant G0

- **P1-2 scan** : source de téléchargement de `gitleaks` (et
  `pngcheck`/`exiftool`/`tesseract` ou équivalents) nommée, confiance
  dans cette source et droit d'installer tranchés **avant** le gel ;
  version épinglée + SHA-256 du binaire vérifié, consignés dans les
  métadonnées. Export = instantané figé de P0-A (méthode, permissions
  `0700`, nettoyage consigné). Allowlist : empreinte définie (hash de
  la trouvaille redactée + chemin + règle, jamais la valeur), chaque
  entrée justifiée. Base64/hexadécimal : seuil de longueur et compte
  attendu chiffrés avant G2 (avec 307 JSON de rapports et des hashes
  légitimes, « revues une par une » sans seuil est soit énorme, soit
  un angle mort) ; au-delà du compte attendu, arrêt et arbitrage.
  Périmètre explicite : historique déjà dans le bundle (messages de
  commit, anciens contenus) inclus ou exclu **par écrit** ; futurs
  messages de commit des 13 lots relus avant commit ; identité
  auteur **et** committer vérifiées comme publiques ou non (aujourd'hui
  définies, valeurs non lues) — choix de Nlox, défaut proposé :
  identité déjà publique sur le dépôt, sinon pseudonyme décidé avant G3.
- **P1-4 destination** : chiffrement tranché avant G4, pas « proposé » :
  outil (`gpg` présent, `age` absent — défaut proposé : `gpg`
  symétrique ou asymétrique selon détention de clé), **qui détient la
  clé, où, hors VM et hors chat**, et test de déchiffrement inclus
  dans G6 (une archive chiffrée sans clé prouvée est une sauvegarde
  inutile). Compte Drive/Dropbox visé identifié et partage « privé »
  prouvé via le connecteur avant upload ; taille attendue des
  3 artefacts contre quota ; **cartes d'approbation comptées**
  (upload ×3, re-téléchargement, push éventuel R2) et annoncées.
  Deuxième copie : même compte ≠ protection contre perte du compte
  ni suppression synchronisée — le dire ; corbeilles/versions
  Drive/Dropbox conservent les secrets après « suppression », la
  purge fait partie du cycle de vie. Re-téléchargement G5 sur la
  même VM : copie temporaire nettoyée et consignée.
- **Preuve** : section préparation du plan complète avant G0 (outils,
  compte, quota, clé, cartes) ; aucun de ces points découvert pendant
  le gel.

## 6. P1-5 et P1-6 — Mécanique git/tar et intégration

- **P1-5** : statuts `D`/`R`/`T` traités (manifeste §2 : `D` en
  `sha256: null` ; lecture `-z` d'un renommage = deux chemins ;
  typechangé = arrêt et assignation manuelle) ; index partiellement
  stagé par un autre agent = échec de G1 (§3.3). Staging avec
  `--literal-pathspecs` ; tar avec `--null` (cohérent avec les listes
  NUL) et `--preserve-permissions` à l'extraction, limites écrites
  (xattrs/ACL, liens durs non couverts) ; dossiers vides des zones
  incluses listés au manifeste et versés au tar ou recréés par un
  fichier placeholder décidé — sinon ils disparaissent du bundle sans
  trace. Bundle : si `main` local a divergé d'`origin/main`, le bundle
  embarque des commits non publiés — divergence mesurée et consignée
  avant création ; `git bundle verify` lancé dans un dépôt de contrôle
  nommé. Patch orphelin : séquence fixée — appliqué **avant** G0 ou
  jamais pendant la sauvegarde (l'appliquer après le gel invalide
  manifeste, partition et scan) ; défaut : EXCLU-PRIVÉ tel quel.
  EXCLU/ABANDON restés dans l'arbre après intégration : protégés
  d'un futur `git add -A` (déplacés hors dépôt ou `.gitignore` local
  décidé avec Nlox). Reprise après interruption : procédure écrite
  (branche à moitié committée, manifeste encore valide ou nouveau
  gel, nom de branche déjà pris le même jour → suffixe versionné).
- **P1-6** : `workflow_dispatch` sur branche non par défaut et
  visibilité des artefacts `upload-artifact` sur dépôt public :
  **vérifiés, pas supposés**, avant de promettre des tests pré-`main`
  par dispatch ; `release-test.yml` dispatché a des effets de bord
  même avec `contents: read`. « CI verte » nomme les workflows
  réellement déclenchés (filtres `paths` : un merge I1 peut n'en
  déclencher qu'une partie). I2 tranché : push par lot pour CI `main`
  entre cherry-picks (13 pushes, 13 cartes, publication partielle
  assumée) **ou** pas de CI entre lots, tests locaux nommés — pas les
  deux à la fois dans le texte. Comparaison I2 par **projection de
  fichiers du lot ou patch-id**, pas par hash d'arbre (l'arbre après
  cherry-pick sur un `main` qui avance ne peut pas égaler l'arbre du
  lot d'origine). `main` qui avance entre sauvegarde et intégration :
  fast-forward contre merge commit, conflits et re-tests prévus.
  Ordre L7/L8 tranché et justifié (le tableau committe L8 avant L7,
  le texte dit L1 → L11 ; le catalogue L8 dépend de zones L7).
- **Preuve** : chaque cas a une ligne dans le plan ou un « non
  vérifié » explicite ; aucun comportement GitHub supposé sans test
  ou source datée.

## 7. P1-7, P1-8 et P2 — Décisions, séquencement, exploitation

- **P1-7** : les 4 décisions affichées deviennent la liste complète
  des sous-décisions, chacune avec **défaut proposé** pour ne pas
  faire attendre le gel : route R1/R2 (défaut R1) ; exclus/abandon
  (défaut : PNG en archive privée, patch orphelin EXCLU-PRIVÉ,
  archive `.cache/` au tar) ; destination + chiffrement + clé +
  deuxième copie (§5) ; identité auteur/committer (§5) ; tri des
  30 fichiers vides (défaut : `__init__.py`/placeholder voulu gardé,
  reste ABANDON signé en bloc listé) ; tri des 16 fichiers avec
  `/home/…/` et des e-mails (défaut : neutraliser avant gel) ;
  allowlist du scan (§5) ; intégration I1/I2 (défaut I1, décidable
  après). Boucle écrite : neutraliser un fichier change son hash →
  re-G1/re-G2 du lot concerné, ou neutralisation faite **avant** G0
  (défaut recommandé). Décisions enregistrées dans les métadonnées
  (P0-B), pas dans le dépôt (circularité levée). Notices Apache du
  lot L1 vérifiées **avant** R2 (en-têtes par fichier Craft modifié,
  périmètre de la licence source-available sur code dérivé Apache) :
  les committer dans le même push ne répare pas une notice manquante
  dans un autre lot.
- **P1-8** : arbitrage présenté explicitement à Nlox, pas tranché par
  omission : rien n'est hors VM avant G4 dans R1, alors que le risque
  d'origine est la disparition de la VM et que les compteurs montent.
  Option filet intermédiaire : instantané privé chiffré rapide
  (diff binaire + tar des non suivis, procédure B2 durcie du plan)
  déposé **avant** le scan complet, au prix d'une copie privée non
  scannée — chiffrement et destination alors décidés avant ce dépôt.
  Durée estimée du gel et impact sur les agents en cours annoncés.
  Porte tests G6 séparée de la porte intégrité : commande nommée,
  critère = résultat égal à la référence mesurée **avant** gel (pas
  forcément vert), deux verdicts distincts — une suite déjà rouge sur
  l'arbre gelé ne rend pas la sauvegarde « ratée ».
- **P2** : chiffres du plan horodatés ou retirés (la simulation n'est
  pas une preuve) ; relecture `diff --cached --stat` remplacée par
  l'égalité mécanique de P0-A (661 fichiers L8 ne se « relisent »
  pas) ; incident après push étendu à la purge des copies privées
  (bundle, tar, métadonnées, corbeilles/versions) et à l'alerte
  secret scanning GitHub ; push R2 **rejeté** par la push protection
  prévu, sans contournement ; cycle de vie daté (branche locale contre
  distante, rétention jusqu'à la sauvegarde suivante **prouvée**,
  responsable nommé, règle de déclenchement `-v2`) ; coût « 0 € »
  conditionné aux quotas vérifiés et cartes totales estimées (§5).

## Portes révisées (résumé à recopier dans le plan)

- **Préparation (avant G0)** : outils installés et vérifiés, compte/
  quota/partage prouvés, clé de chiffrement détenue hors VM,
  inventaire des ignorés par classe, neutralisations faites,
  décisions de Nlox enregistrées, cartes comptées et annoncées.
- **G0** : gel tenu par propriétaire nommé, deux manifestes identiques
  à ≥ 5 min, instantané figé copié et vérifié en hashes.
- **G1** : RELIQUAT = 0 (prédicats exacts, porte extension/dossier),
  0 classe ignorée sans verdict, état local hors fichiers conforme.
- **G2** : scan sur l'instantané, rapport + allowlist définie,
  historique/messages/identités tranchés, re-preuve du gel.
- **G3** : par lot, hashes re-vérifiés avant staging, blobs stagés =
  manifeste, reste final = EXCLU-PRIVÉ + ABANDON en hashes.
- **G4** : 3 artefacts (bundle, tar des exclus, métadonnées),
  SHA-256 consignés, SHA-256 des métadonnées hors de lui-même,
  upload privé prouvé, gel re-prouvé jusqu'ici.
- **G5** : re-téléchargement des 3 artefacts, 3 SHA-256 égaux,
  déchiffrement prouvé si chiffrement retenu, copies temporaires
  nettoyées.
- **G6** : restauration du bundle re-téléchargé, projection égale
  (chemin + hash + mode), statut contrôlé avant tests, tests dans
  copie séparée avec référence pré-gel, verdict intégrité et verdict
  tests séparés.
- **G7 (R2 seul)** : `ls-remote` = hash local **et** clone frais
  GitHub repassant G6 ; rejet push protection prévu sans contournement.

## Non vérifié par ce plan de corrections

Contenu sémantique des 211 diffs et des tranches `agent_*` ; secrets
encodés ou rendus en image (aucun scan, OCR ni inspection de
métadonnées refaits ici) ; contenu réel des classes ignorées au-delà
des comptes par classe ci-dessus (verdicts proposés, pas prouvés) ;
quotas, partage et identité des comptes Drive/Dropbox ; comportement
réel de GitHub sur ce dépôt (secret scanning, push protection,
protection de branche, `workflow_dispatch` sur branche non par
défaut, visibilité des artefacts Actions) ; complétude des notices
Apache du lot L1 ; tout changement postérieur aux mesures ci-dessus —
les compteurs montaient encore, et ce fichier s'ajoute lui-même au
lot L9. Tant que P0-A/B/C ne sont pas corrigés dans
`plan-corrections-sauvegarde.md`, puis G5–G6 (et G7 en R2) prouvés à
l'exécution, la sauvegarde est « en cours », pas « faite ».
