# Plan option C — archive + bundle chiffrés hors VM (YourCut AI by Quantum)

Date : 2026-12-21. **Plan uniquement, rien n'est appliqué** : aucun
commit, aucun push, aucun upload, aucun branchement MCP, aucun
chiffrement réel, aucune clé créée, aucun secret demandé ni reçu.
Ce document définit l'option C pour décision de Nlox ; son exécution
exigera un accord explicite distinct, étape par étape.

Sources relues : `plan-sauvegarde-decision.md` (options 0–4, portes
G0–G7), `plan-sauvegarde-hors-vm.md` (A / B1 bundle / B2 tar+patch),
`manifest-sauvegarde.md`, `sauvegarde-archive.md`,
`sauvegarde-restauration.md`. Skills : `evidence-based-completion`
(mesures datées, preuves exigées, non-vérifié explicite) et
`critic-loop` (passe adversariale en §9).

## 1. État mesuré le 2026-12-21 à 16:55 CET (lecture seule)

| Élément | Mesure |
|---|---|
| HEAD local | `1709a719e73be2a49dd67ceb7f538b074afbe290` |
| Fichiers modifiés non commités | **211** |
| Fichiers non suivis (hors ignorés) | **2 072** |
| Entrées `git status --porcelain --untracked-files=all` | **2 283** (= 211 + 2 072) |
| Archive catalogue existante | `.cache/sauvegarde-catalogue-2026-12-21.tar.gz`, 1,2 Mio, **même VM**, catalogue seul (789 fichiers, restauration prouvée le 2026-12-21 à 15:57 CET) |
| Outils de chiffrement sur la VM | `age` **absent**, `7z` **absent**, GnuPG **2.4.4** présent, `openssl` présent |

Conséquences :

- L'arbre bouge encore (2 026 non suivis à 16:53 selon le document de
  décision, 2 072 à 16:55) : **aucun chiffre ci-dessus ne sert à
  exécuter sans gel puis recomptage** (porte C0).
- L'archive existante ne couvre ni les 211 modifiés ni les non suivis
  hors catalogue, et elle vit sur la VM à protéger : ce n'est pas une
  sauvegarde hors VM, chiffrée ou non.
- Un `git bundle` créé maintenant ne contiendrait que l'historique
  déjà commité (HEAD ci-dessus) : **sans commits locaux préalables,
  le bundle ne sauvegarde rien du travail en cours**. C'est le piège
  principal que l'option C doit éviter explicitement.

## 2. Définition de l'option C

L'option C = **deux artefacts complémentaires, chacun chiffré avant
de quitter la VM, déposés hors VM sur stockage privé, sans aucune
publication** (pas de push : le dépôt distant est public, pousser =
publier, cf. document de décision §2).

| Artefact | Contenu | Ce qu'il prouve / permet |
|---|---|---|
| **Archive chiffrée** | Instantané exact de l'arbre figé : fichiers suivis dans leur état disque (modifiés inclus) + non suivis hors ignorés, liste des suppressions, manifeste interne. **Sans `.git/`** (voir §5). | Restauration de l'état exact, y compris ce qui n'est dans aucun commit (captures exclues des lots, fichiers non commitables). |
| **Bundle chiffré** | `git bundle` après commits locaux en lots sur branche `sauvegarde-2026-12-21` (jamais poussée dans cette option). | Historique complet, restauration par `git clone`, diff lot par lot, base de la publication ultérieure si Nlox la décide. |

Pourquoi les deux, et pas un seul :

- Le bundle seul dépend de la qualité des lots : un fichier oublié
  dans les commits est absent du bundle, silencieusement.
- L'archive seule est opaque : pas d'historique, pas de diff, et sa
  restauration repose entièrement sur le manifeste.
- Ensemble, ils se **contrôlent mutuellement** : l'arbre extrait de
  l'archive et l'arbre cloné depuis le bundle doivent coïncider,
  aux exclusions explicites près (§7, preuve P4). Un écart révèle un
  oubli dans les lots ou dans l'archive avant que la VM disparaisse.
- Le chiffrement répond au risque signalé dans les sources : le
  stockage privé (Drive/Dropbox) n'est pas chiffré de bout en bout ;
  un lien de partage mal réglé ou un compte compromis exposerait un
  bundle en clair, secrets éventuels inclus. Chiffré, l'artefact
  exposé reste illisible sans la clé — au prix du risque symétrique :
  **clé perdue = sauvegarde perdue** (§4, §8).

Ce que l'option C n'est pas : ni une publication, ni un déploiement
MCP, ni une intégration à `main`. Elle ferme le risque de perte et
le risque d'exposition du stockage privé ; la publication reste une
décision séparée ultérieure (option 4 / porte G5 du document de
décision).

## 3. Choix de l'outil de chiffrement (décision D1)

Deux routes acceptables ; le reste du plan est identique. Aucune
n'est appliquée ici.

### C-age (recommandée si la garde de clé est possible) — `age`, destinataire X25519

- Nlox génère **hors VM, sur son appareil** une identité `age` ; la
  clé privée ne vient jamais sur la VM, jamais dans le chat, jamais
  sur le même stockage que les artefacts. Seule la clé publique
  (`age1…`, non secrète) est fournie pour chiffrer.
- Avantages : chiffrement sans secret sur la VM ; format simple,
  un seul destinataire, pas d'agent ni de trousseau à gérer.
- Inconvénients : `age` est **absent de la VM** (mesuré §1) — son
  installation future est une étape à part, depuis la source
  officielle, version et empreinte du binaire vérifiées, sur accord
  explicite ; disponibilité d'un outil `age` sur l'appareil de Nlox
  **non vérifiée** ; la preuve de restauration finale exige un
  déchiffrement côté Nlox (§7), la VM ne pouvant pas déchiffrer.
- Forme des commandes (à titre de plan, non exécutées) :
  `age -r <clé-publique-age1…> -o <artefact>.age <artefact>` ;
  déchiffrement par Nlox : `age -d -i <identité> <artefact>.age`.

### C-gpg (repli, outil déjà présent) — GnuPG symétrique

- GnuPG 2.4.4 est présent (mesuré §1) : aucune installation.
  Chiffrement symétrique AES-256, phrase de passe forte choisie et
  conservée par Nlox (gestionnaire de mots de passe + copie papier),
  saisie **interactive uniquement** : jamais dans le chat, jamais en
  argument de commande, jamais en variable d'environnement, jamais
  dans un fichier de la VM.
- Avantages : rien à installer ; déchiffrement possible partout où
  GnuPG existe ; preuve de restauration faisable en session.
- Inconvénients : la phrase de passe transite par la VM au
  chiffrement et à chaque test de déchiffrement ; une phrase faible
  est attaquable hors ligne sans limite d'essais (dérivation S2K) —
  exigence : phrase longue aléatoire, pas un mot de passe réutilisé ;
  paramètres S2K par défaut de la version installée à vérifier au
  moment de l'exécution, pas supposés ici.
- Forme des commandes (plan, non exécutées) :
  `gpg --symmetric --cipher-algo AES256 -o <artefact>.gpg <artefact>`
  (saisie interactive), déchiffrement `gpg -d <artefact>.gpg`.

Écartés : `openssl enc` (dérivation et format fragiles pour cet
usage), chiffrement maison ou code du dépôt (jamais), archive ZIP
« protégée par mot de passe » au format legacy (faible), stockage
Muse à lien expirant comme destination (non durable, déjà écarté
par les sources), asset de release GitHub (public sur ce dépôt).

## 4. Garde de la clé — préalable bloquant (porte C1)

Le chiffrement déplace le risque, il ne le supprime pas. Avant tout
chiffrement réel :

1. **Génération par Nlox seul, hors VM** (identité `age`) ou choix
   de la phrase de passe par Nlox seul (GnuPG). Muse ne voit, ne
   reçoit, ne stocke aucun des deux.
2. **Double conservation hors VM et hors destination** : par ex.
   gestionnaire de mots de passe + copie papier dans un lieu sûr.
   Jamais la clé et les artefacts au même endroit : qui obtient les
   deux obtient tout.
3. **Test de récupération sur fichier factice** : chiffrer un texte
   témoin, le déchiffrer avec la copie de secours de la clé (pas
   l'originale), vérifier le contenu. Sans ce test, la sauvegarde
   réelle ne démarre pas — une clé jamais testée est une clé
   supposée.
4. **Rotation** : si la clé est soupçonnée exposée, les artefacts
   déjà déposés sont considérés lisibles par l'attaquant ; on
   re-chiffre une nouvelle génération avec une nouvelle clé, on
   supprime les anciennes copies (suppression chez le fournisseur
   non prouvable : d'où l'importance du scan secrets en C3, le
   chiffrement n'excuse aucun secret embarqué).
5. Perte de la clé = perte définitive des deux artefacts. Ce risque
   est **assumé par écrit par Nlox** dans sa décision (§10), ou
   l'option C est abandonnée au profit de l'option 2/4 en clair
   privé.

## 5. Périmètre exact des artefacts

### Archive

- Liste de fichiers construite mécaniquement depuis git, jamais à
  la main : fichiers suivis (`git ls-files --cached`) présents sur
  disque dans leur état actuel + non suivis hors ignorés
  (`git ls-files --others --exclude-standard`), liste NUL-séparée
  pour les noms exotiques, tri `LC_ALL=C`.
- Exclusions explicites et journalisées : `.git/` entier (le bundle
  porte l'historique ; `.git/config` peut contenir des URL avec
  identifiants, et l'archive n'a pas à dupliquer 52 Mio), `.cache/`
  (contient l'ancienne archive catalogue — pas d'archive dans
  l'archive), tout ignoré (`target/`, `__pycache__/`, modèles,
  caches) sauf verdict contraire issu du classement des ignorés.
- Le manifeste interne (dans l'archive, donc chiffré avec elle)
  contient : date/heure du gel, HEAD, branche, comptes par
  catégorie, liste des suppressions de fichiers suivis (absents de
  l'archive par construction — sans cette liste, une restauration
  sur clone ressusciterait des fichiers supprimés), liste des
  exclusions, SHA-256 par fichier et agrégés (méthode
  `manifest-sauvegarde.md`), verdicts sur les ignorés, résultat du
  scan secrets (sans valeurs).
- Liens symboliques, modes exécutables, fichiers vides, dossiers
  vides : inventoriés au gel ; l'archive les préserve tels quels
  (tar), le manifeste les compte, la restauration les revérifie.
  Tout sous-module éventuel serait signalé séparément (non vérifié
  ici s'il en existe).
- Captures PNG et binaires : **inclus dans l'archive** (c'est son
  rôle de filet exact), après contrôle visuel (C3) ; leur exclusion
  éventuelle des lots de commits ne les retire pas de l'archive.

### Bundle

- Prérequis : commits locaux en lots sur `sauvegarde-2026-12-21`
  (découpage en 11 lots des sources, portes G3 du document de
  décision : `git diff --cached --stat` relu par lot, compte égal
  au compte annoncé, égalité mécanique stagé/manifeste).
- `git bundle create <bundle> --all` une fois les lots terminés et
  `git status` réduit aux seules exclusions explicites. Un bundle
  créé avant la fin des lots ne vaut rien pour les lots restants.
- Le bundle contient l'historique complet : tout secret commité y
  est définitif, même chiffré (voir rotation §4.4). Scan C3 avant
  le premier commit, pas après.

### Noms et métadonnées

- Noms neutres et datés, jamais écrasés, par ex.
  `yourcut-c-2026-12-21-archive.tar.gz.age` et
  `yourcut-c-2026-12-21.bundle.age` (extension selon D1). Le nom,
  la taille et la date restent visibles chez le fournisseur :
  métadonnées assumées, aucun contenu ni nom de fichier interne
  n'y transparaît.
- Reçu externe (non chiffré, conservable dans le dépôt) : date,
  noms, tailles, SHA-256 **des chiffrés**, destination(s),
  identifiant de fichier chez le fournisseur, outil et version,
  empreinte publique du destinataire (route age) — jamais de hash
  de clair ni de liste de fichiers en clair hors de l'archive.

## 6. Étapes d'exécution (après décision, rien avant)

Chaque porte est prouvée avant la suivante ; un échec arrête la
séquence et se rapporte tel quel, sans contournement silencieux.

- **C0 — Gel.** Pause des agents qui écrivent dans l'arbre ; deux
  mesures `git status --porcelain --untracked-files=all | wc -l`
  identiques à quelques minutes d'intervalle. Sans gel stable,
  aucun compte, aucun hash ne vaut.
- **C1 — Clé prête et testée** (§4 : génération hors VM, double
  conservation, test factice avec la copie de secours). Route age :
  installation vérifiée de l'outil si retenue, sur accord distinct.
- **C2 — Manifeste et ignorés.** Manifeste régénéré sur l'arbre
  figé ; inventaire des fichiers ignorés classé (régénérable /
  archive privée / abandon signé par Nlox). Tout ignoré classé
  « archive privée » est ajouté explicitement à la liste de
  l'archive, avec son hash au manifeste.
- **C3 — Scan secrets et binaires.** Scan du contenu de tout ce qui
  entrera dans l'archive et dans les lots (motifs de clés/tokens,
  rapport sans valeurs), relecture du patch orphelin
  `docs/mcp-quantum-yourcut-staged.patch`, contrôle visuel des
  captures. Tout secret trouvé : retrait avant archivage/commit,
  révocation s'il a circulé. Le chiffrement ne remplace pas ce
  scan : il protège du fournisseur et du lien partagé, pas d'une
  clé future compromise.
- **C4 — Archive en clair éphémère, puis chiffrée.** Création dans
  un dossier temporaire hors dépôt, SHA-256 du clair calculé et
  consigné **dans le manifeste interne**, chiffrement immédiat,
  SHA-256 du chiffré calculé pour le reçu externe. Le clair n'est
  conservé que le temps des preuves locales (C6) puis supprimé ;
  aucune copie en clair ne part hors VM, aucune n'est déposée
  « en attendant ».
- **C5 — Lots locaux et bundle chiffré.** Commits en lots (G3),
  `git bundle create`, `git bundle verify` sur le clair local,
  chiffrement, SHA-256 du chiffré. Aucun push à aucun moment.
- **C6 — Preuves locales avant dépôt** (§7, P1–P4) sur les
  chiffrés produits : déchiffrement d'essai selon la route D1,
  extraction/clone en dossier vierge, comparaison au manifeste et
  croisée archive↔bundle. Un échec ici = on corrige et on
  re-chiffre, rien n'est encore déposé.
- **C7 — Dépôt hors VM, deux copies.** Dépôt des deux chiffrés sur
  **deux destinations privées distinctes** (par ex. Drive et
  Dropbox, comptes distincts si possible), partage vérifié fermé
  (aucun lien public, aucun invité), noms datés jamais écrasés.
  Nombre de cartes d'approbation annoncé avant de commencer
  (dépôts regroupés au maximum). Quotas vérifiés avant dépôt.
- **C8 — Preuves après dépôt** (§7, P5–P7) : re-téléchargement
  depuis chaque destination, SHA-256 des chiffrés re-téléchargés
  égal au reçu, déchiffrement de la copie **re-téléchargée** (pas
  de la locale), restauration complète prouvée. C'est cette porte
  qui ferme le risque ; avant elle, la sauvegarde est « en cours ».
- **C9 — Nettoyage et reçu.** Suppression des clairs temporaires
  (archive, bundle, extractions d'essai) ; reçu externe complété
  et déposé dans le dépôt (document daté) ; cadence de la
  génération suivante décidée ; conservation d'au moins deux
  générations datées, suppression d'une ancienne seulement après
  preuve complète de la nouvelle et accord de Nlox.

## 7. Preuves de restauration exigées

« Sauvegardé » ne se dit qu'avec ces preuves, consignées dans le
reçu (sorties réelles, pas intentions) :

| # | Preuve | Critère d'acceptation |
|---|---|---|
| P1 | Déchiffrement d'essai local | Le chiffré se déchiffre (route age : essai avec identité éphémère de procédure sur fichier factice + chiffrement réel vers la clé publique de Nlox ; route gpg : déchiffrement réel en session interactive) ; SHA-256 du clair retrouvé = SHA-256 consigné au manifeste interne |
| P2 | Archive restaurée | Extraction en dossier vierge (extraction sûre type `tar-safe-extract.md` : aucun chemin absolu/traversant, aucun lien hostile), comptes par catégorie = manifeste, agrégés SHA-256 = manifeste, 0 `__pycache__`/`.pyc` non prévu |
| P3 | Bundle restauré | `git bundle verify` OK, clone depuis le bundle en dossier vierge, HEAD de la branche = hash attendu, `git status` propre dans le clone, comptes = manifeste des lots |
| P4 | Cohérence croisée | Arbre archive vs arbre clone : diff vide aux exclusions explicites près (captures hors lots, ignorés classés, suppressions listées). Tout écart inexpliqué = échec, retour en C4/C5 |
| P5 | Copies distantes intègres | Pour chaque destination : re-téléchargement, taille et SHA-256 du chiffré = reçu externe, partage revérifié fermé après dépôt |
| P6 | Restauration depuis la copie distante | Déchiffrement + P2/P3 refaits sur la copie re-téléchargée. Route age : déchiffrement effectué par Nlox sur son appareil, il communique le SHA-256 du clair (non secret) qui doit égaler le manifeste ; sans ce retour, P6 est **non prouvée** et le reçu le dit |
| P7 | Fonctionnement minimal | Tests ciblés sur l'arbre restauré (au minimum suite Python catalogue), résultat réel consigné ; un échec de test ne invalide pas la sauvegarde mais est rapporté tel quel, jamais masqué |

Limites de preuve assumées : P1 route age ne prouve pas que la clé
privée de Nlox déchiffre l'artefact réel (seul P6 le prouve) ;
aucune preuve ne démontre l'absence de secret dans le contenu
(scan C3 = réduction de risque) ni la suppression effective des
clairs temporaires sur le support de la VM (suppression logique
seulement).

## 8. Risques spécifiques à l'option C

- **Perte de clé** : risque n°1, irréversible, traité en §4
  (double conservation + test factice + acceptation écrite). Sans
  ces trois éléments, ne pas chiffrer.
- **Phrase de passe faible** (route gpg) : attaque hors ligne
  illimitée sur un chiffré récupéré ; phrase longue aléatoire
  obligatoire, jamais réutilisée ailleurs.
- **Clair temporaire sur la VM** : entre C4 et C9, archive et
  bundle en clair existent localement ; fenêtre réduite au minimum,
  dossier temporaire hors dépôt, jamais dans un dossier synchronisé
  ni sauvegardé par un autre mécanisme, suppression en C9. La VM
  reste le point faible pendant l'exécution : l'option C protège
  les copies hors VM, pas la source.
- **Fuite par les journaux** : commandes, sorties d'outils et
  rapports ne doivent contenir ni phrase de passe, ni clé privée,
  ni hash de clair, ni liste de fichiers en clair. La clé publique
  age et les hash de chiffrés sont les seuls éléments publiables
  dans le reçu.
- **Destination unique ou écrasée** : un seul compte, un seul
  fournisseur, ou un nom réutilisé qui écrase la génération
  précédente annulent le bénéfice ; d'où deux destinations, noms
  datés immuables, deux générations conservées (C7/C9).
- **Partage mal réglé** : le chiffrement rend un lien public moins
  grave, pas acceptable ; partage fermé vérifié en C7 et P5.
- **Métadonnées** : fournisseur et quiconque accède au compte voit
  existence, dates et tailles des sauvegardes. Assumé ; noms
  neutres (§5).
- **Outil absent / chaîne d'approvisionnement** (route age) :
  installation depuis la source officielle uniquement, version et
  empreinte vérifiées, jamais un binaire trouvé au hasard ; à
  défaut, route gpg avec l'outil présent.
- **Fausse complétude** : archive sans les ignorés classés, bundle
  avant fin des lots, suppressions non listées, captures oubliées —
  chaque cas est couvert par une porte (C2, C5, §5) et par la
  cohérence croisée P4, qui est la preuve centrale de l'option C.
- **Coût** : 0 € visé (quotas Drive/Dropbox existants, aucun achat,
  aucun Git LFS) ; quotas restants **non vérifiés** ici, à mesurer
  en C7 avant dépôt. Tailles attendues : archive de l'ordre de
  quelques dizaines de Mio (non suivis ~30 Mio au 2026-12-21 selon
  le document de décision), bundle de l'ordre de dizaines de Mio
  (pack actuel 43,8 Mio) — à mesurer au gel, pas à supposer.

## 9. Passe critique (critic-loop)

Failles cherchées activement dans ce plan, et traitement :

- « Chiffré = sauvegardé » — faux : sans P5/P6, on a déposé un
  fichier illisible dont on ignore s'il se déchiffre ; portes C8/P6
  bloquantes, reçu honnête si P6 route age attend le retour de Nlox.
- « Le bundle contient tout » — faux avant les lots, et faux pour
  tout fichier exclu des lots ; archive + P4 comme contre-épreuve.
- « L'archive contient tout » — faux pour `.git/` (assumé, bundle),
  les ignorés non classés (C2), les suppressions (manifeste §5).
- « La clé est en sécurité parce qu'elle n'est pas sur la VM » —
  encore faut-il qu'elle existe en double et fonctionne : test
  factice avec la copie de secours (C1), pas seulement l'originale.
- « Deux destinations = deux copies » — seulement si comptes et
  fournisseurs diffèrent réellement et si aucune synchronisation ne
  propage une suppression de l'une vers l'autre ; à vérifier en C7,
  sinon le reçu dit « copie unique de fait ».
- « Supprimer le clair le fait disparaître » — suppression logique
  sur VM, non prouvable sur le support ; fenêtre minimisée et
  limite écrite en §7 plutôt que promesse d'effacement.
- « Le scan + le chiffrement rendent un secret embarqué bénin » —
  faux en cas de clé compromise ultérieurement (§4.4) ; C3 reste
  bloquant avant C4/C5.
- « `age` est simple donc disponible » — absent de la VM (mesuré),
  disponibilité côté appareil de Nlox non vérifiée ; route gpg en
  repli réel, pas théorique (outil présent, version mesurée).
- Compteurs périssables : l'arbre bougeait pendant la rédaction
  (2 072 non suivis à 16:55) ; tous les chiffres sont datés et à
  recompter après gel C0.
- « Qu'est-ce qui ferait échouer ceci chez Nlox, sur son appareil
  réel ? » — clé générée puis introuvable, phrase de passe oubliée,
  outil de déchiffrement indisponible sur Android/tablette, quota
  plein au dépôt. Réponses du plan : test factice avant réel (C1),
  double conservation (§4), choix D1 conditionné à l'outil
  réellement disponible chez Nlox, quotas mesurés avant dépôt (C7).

## 10. Décision demandée à Nlox

Réponse minimale, copiable en changeant les choix voulus :

```text
Sauvegarde option C (archive + bundle chiffrés hors VM, sans publication) : oui
Outil : age (clé générée par moi hors VM) / gpg (phrase de passe forte)
Destinations privées : Google Drive + Dropbox
Captures PNG : dans l'archive chiffrée, hors lots de commits
Je conserve la clé / phrase de passe en double hors VM, test factice d'abord : oui
```

Sans cette réponse, rien n'est exécuté : ni gel, ni clé, ni
chiffrement, ni dépôt. Le risque de perte de l'arbre non commité
reste entier, comme le risque d'exposition si une copie en clair
partait sur un stockage privé.

## 11. Non vérifié et preuve de non-exécution

Non vérifié dans cette mission (lecture documentaire et mesures git
en lecture seule uniquement) : contenu des 211 diffs et des 2 072
non suivis (aucun scan de contenu exécuté ici, volontairement) ;
classement des fichiers ignorés ; présence de sous-modules, liens
symboliques et modes particuliers dans l'arbre ; quotas et réglages
de partage Drive/Dropbox ; disponibilité d'`age` ou de GnuPG sur
l'appareil de Nlox ; paramètres S2K par défaut de GnuPG 2.4.4 sur
cette VM ; visibilité réelle du dépôt distant ; tout changement
postérieur au 2026-12-21 16:55 CET.

Preuve de non-exécution : cette mission n'a écrit que ce fichier ;
aucun commit, push, upload, branchement MCP ni chiffrement réel
n'a été fait, aucune clé n'a été créée ou demandée.
