# Plan de scan de secrets — avant sauvegarde et publication

> **Statut : PLAN UNIQUEMENT, NON EXÉCUTÉ.**
> Ce document décrit comment scanner YourCut AI avant toute sauvegarde
> (commit, archive, copie partagée) et avant toute publication (push,
> release, artefact téléchargeable, déploiement MCP final).
> Aucun scan réel n'a été lancé pour produire ce plan, aucun secret n'a
> été cherché, lu ou copié, et ce document ne contient aucune valeur de
> secret, réelle ou d'exemple utilisable.
> **Il ne prouve donc ni la présence ni l'absence de secrets dans le dépôt.**

- Date de rédaction : 2026-12-21 (Europe/Brussels)
- Dépôt concerné : `~/workspace/YourCut-ai`
- Zone exclusive de cette tâche : ce fichier uniquement.
  Aucun commit, aucun push, aucun MCP, aucune modification d'autre fichier.

---

## 1. Objectif et principes

Empêcher qu'un secret (clé API, jeton, mot de passe, clé privée de
signature, identifiant de compte de service, chaîne de connexion, etc.)
parte dans une sauvegarde ou une publication, et savoir exactement quoi
faire si un scanner en trouve un.

Principes non négociables :

1. **Scanner avant, pas après.** Un secret publié est un secret compromis,
   même supprimé ensuite : les clones, forks, caches et archives le gardent.
2. **Ne jamais afficher la valeur.** Rapports, journaux, captures et
   messages ne contiennent que des métadonnées expurgées (section 8).
   Un rapport qui contient la valeur devient lui-même un secret à protéger.
3. **Rotation avant nettoyage.** Si un vrai secret est trouvé, on le
   révoque d'abord ; purger l'historique Git ne révoque rien (section 7).
4. **`.gitignore` n'est pas une preuve.** Il empêche l'ajout accidentel,
   il ne dit rien sur l'historique, les artefacts ni les archives manuelles.
5. **Deux outils indépendants** pour les publications importantes :
   un seul moteur de règles rate des formats entiers.
6. **Aucun envoi externe pour « vérifier » un secret** sans accord
   explicite de Nlox : la vérification active contacte le fournisseur
   avec la valeur trouvée, ce qui peut la journaliser côté fournisseur
   et déclencher des alertes.

## 2. État constaté au moment de la rédaction (preuves)

Constats vérifiés par lecture seule le 2026-12-21, sans scan de contenu :

| Constat | Preuve |
|---|---|
| Branche courante : `main`, HEAD `1709a71` (2026-12-21 13:18 UTC) | `git branch --show-current`, `git log -1` |
| 3 991 fichiers suivis par Git | `git ls-files \| wc -l` |
| 2 066 fichiers non suivis et non ignorés | `git ls-files --others --exclude-standard \| wc -l` |
| Arbre de travail très modifié (nombreux `M` et `??`) | `git status --short` |
| Workflows présents : `ci-yourcut.yml`, `licences.yml`, `packaging.yml`, `release-test.yml`, `wasm-manuel.yml` | `ls .github/workflows/` |
| `.gitignore` couvre déjà `.env*` (sauf `.env.example`), `*.pem`, `*.key`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `*.token`, `credentials.json`, `service-account*.json`, `*.keystore`, `*.jks`, `.npmrc`, `.netrc`, `.cache/`, `target/`, modèles IA | lecture de `.gitignore` |
| `gitleaks`, `trufflehog`, `detect-secrets`, `pre-commit` : **absents du PATH** de cette machine | `command -v …` sans résultat |
| Ce fichier n'existait pas avant cette tâche | `ls docs/catalogue/plan-scan-secrets.md` → absent |

Conséquence directe : le périmètre réel à scanner est large
(≈ 6 000 fichiers dans l'arbre, plus l'historique, plus les artefacts),
et l'outillage reste à installer de façon épinglée et vérifiée
(section 4) avant la première exécution.

**Non vérifié** (à ne pas présenter comme acquis) : présence ou absence
de secrets, état des réglages GitHub (secret scanning / push protection),
contenu des artefacts de release déjà publiés, contenu des sauvegardes
ou archives existantes hors dépôt.

## 3. Déclencheurs : quand scanner (gates)

| Gate | Moment | Périmètre minimal | Bloquant ? |
|---|---|---|---|
| G1 — Avant commit | Avant chaque `git commit` (hook pre-commit) | Diff indexé (staged) uniquement | Oui, local |
| G2 — Avant sauvegarde | Avant création d'une archive/copie partagée (zip, tar, dossier copié, envoi à une autre IA) | **L'archive elle-même**, une fois créée, pas seulement l'arbre source | Oui |
| G3 — Avant push | Avant tout push vers GitHub | Commits à pousser + arbre complet si premier push d'une branche | Oui |
| G4 — Avant publication | Avant release, artefact téléchargeable (MSI, DMG, AppImage, tarball…), page de téléchargement, déploiement MCP final | Historique complet + arbre + **artefacts extraits** + notes de release | Oui, double outil |
| G5 — Périodique | Après import de code tiers (Craft, forks), après ajout d'un connecteur/compte, et au moins à chaque vague de publication | Historique complet | Non bloquant, mais tout finding vrai suit la section 7 |
| G6 — Après incident | Après toute suspicion (secret collé dans un chat, capture partagée, log public) | Périmètre de la suspicion + historique | Oui, avant toute nouvelle publication |

Règle d'arrêt : **un finding « vrai secret probable » non résolu bloque
le gate** jusqu'à rotation prouvée ou reclassification documentée en
faux positif (section 6). On ne « passe outre » pas en silence.

## 4. Outils retenus (à installer, non installés à ce jour)

### 4.1 Outil principal : Gitleaks

- Rôle : règles par fournisseur + entropie, scan de l'historique Git,
  de l'arbre et du diff indexé, sortie expurgée, empreintes stables
  (`commit:fichier:règle:ligne`) pour le triage sans valeur.
- Installation : binaire officiel épinglé par version, somme SHA-256 du
  binaire vérifiée contre la release officielle avant usage ; jamais de
  `curl | sh` non vérifié. Consigner version + hash dans le rapport.
- Configuration : fichier `.gitleaks.toml` versionné (à créer lors de
  l'exécution, hors de cette tâche) étendant les règles par défaut,
  avec allowlist minimale et justifiée (section 6).

### 4.2 Outil secondaire : TruffleHog (vérification désactivée par défaut)

- Rôle : détecteurs par fournisseur complémentaires, scan Git et
  système de fichiers, utile en second avis au gate G4.
- **Mode par défaut : `--no-verification`** (aucun contact réseau avec
  les valeurs trouvées). La vérification active (`--only-verified`)
  n'est envisageable que sur accord explicite de Nlox, secret par
  secret, en sachant qu'elle transmet la valeur au fournisseur.
- Même exigence d'épinglage version + hash que Gitleaks.

### 4.3 Filets complémentaires

- **GitHub Secret Scanning + Push Protection** sur le dépôt : à vérifier
  dans les réglages du dépôt (non vérifié à ce jour). C'est un filet
  côté serveur, pas un substitut au scan local : il ne voit ni les
  archives, ni les artefacts, ni ce qui n'est pas poussé.
- **Hook pre-commit** (framework `pre-commit` ou hook Git simple)
  lançant Gitleaks sur le diff indexé (gate G1). Un hook local se
  contourne (`--no-verify`) : il protège des accidents, pas des volontés.
- `detect-secrets` (baseline auditée) : alternative acceptable si
  Gitleaks pose problème, mais ne pas multiplier les baselines :
  un seul système d'allowlist de référence.
- Écartés : `git-secrets` (règles vieillissantes), grep maison de motifs
  (faux sentiment de sécurité, motifs incomplets), scan « par IA » du
  contenu (enverrait le contenu à un tiers et ne serait pas reproductible).

### 4.4 Commandes prévues — À NE PAS EXÉCUTER sans la tâche d'exécution

> Ces commandes sont le plan d'exécution futur. Elles n'ont pas été
> lancées. Avant usage réel : vérifier la syntaxe exacte avec
> `--help` de la version épinglée (les sous-commandes Gitleaks ont
> évolué : `git` / `dir` / `stdin` remplacent l'ancien `detect`),
> et adapter les chemins de rapports hors dépôt.

```text
# G1 — diff indexé (hook pre-commit)
gitleaks git --staged --redact=100 --verbose=false

# G3/G5 — historique complet, rapport expurgé hors dépôt
gitleaks git . --redact=100 --report-format json \
  --report-path <hors-depot>/gitleaks-historique-<date>.json

# G2/G4 — arbre ou artefact extrait (dossier)
gitleaks dir <dossier-a-scanner> --redact=100 --report-format json \
  --report-path <hors-depot>/gitleaks-dir-<date>.json

# G4 — second avis, sans vérification réseau
trufflehog git file://. --no-verification --json \
  > <hors-depot>/trufflehog-git-<date>.json
trufflehog filesystem <artefact-extrait> --no-verification --json \
  > <hors-depot>/trufflehog-fs-<date>.json
```

Points d'attention d'exécution :

- `--redact=100` (ou équivalent de la version épinglée) **obligatoire** ;
  vérifier sur un faux positif connu que la sortie ne contient aucune
  valeur avant de scanner le vrai dépôt.
- Rapports détaillés **hors du dépôt** et hors de toute sauvegarde ;
  seul le résumé expurgé (section 8) peut être versionné.
- Code de sortie non nul = findings : le gate échoue, on trie, on ne
  relance pas en boucle en espérant un autre résultat.
- Limites de taille de fichier du scanner : les relever explicitement
  ou lister les fichiers sautés ; un fichier sauté n'est pas un fichier propre.
- Scan hors ligne : aucun des deux outils ne doit avoir besoin du réseau
  dans le mode retenu ; si un outil tente un appel réseau, arrêter et
  documenter.

## 5. Périmètre de scan

### 5.1 À inclure

1. **Historique Git complet** : toutes les branches et tous les tags
   présents localement, pas seulement `main` ni le dernier commit.
   Un secret supprimé au commit suivant reste dans l'historique.
2. **Arbre de travail** : fichiers suivis **et** non suivis non ignorés
   (2 066 au constat du 2026-12-21) — c'est ce qui part dans une
   sauvegarde manuelle ou un `git add -A` distrait.
3. **Fichiers ignorés sensibles par nom** : inventaire par nom uniquement
   (`.env*`, `*.pem`, `*.key`, `*.token`, `credentials*.json`,
   `*.keystore`, `*.jks`…) pour confirmer qu'ils restent hors sauvegarde ;
   ne pas ouvrir leur contenu pour ce plan.
4. **`.github/workflows/` et `scripts/`** : références à des secrets
   GitHub Actions (noms uniquement, c'est normal), mais aussi tout
   secret écrit en dur par accident dans un YAML ou un script.
5. **Packaging et release** : `packaging/`, scripts d'installeur,
   notes de release, et **chaque artefact publié extrait** dans un
   dossier temporaire (MSI/DMG/AppImage/tarball peuvent embarquer des
   fichiers de configuration, des chemins absolus, voire un `.env`).
6. **Archives de sauvegarde** : scanner l'archive produite (extraite),
   car elle peut contenir des fichiers ignorés que l'arbre source
   « propre » ne montrait pas.
7. **Documentation et captures** : `docs/` y compris `docs/catalogue/`,
   `docs/captures*/` — les captures d'écran peuvent montrer un jeton,
   un e-mail, une URL signée ; prévoir une relecture visuelle/OCR des
   captures destinées à publication (les scanners texte ne lisent pas
   les pixels).
8. **Fixtures et exemples** : données de test, projets de démo,
   `.env.example` — doivent ne contenir que des valeurs factices
   reconnaissables comme telles.
9. **Métadonnées** : EXIF des images publiées, propriétés des PDF,
   chemins absolus dans les binaires (révèlent l'environnement, parfois
   un nom d'utilisateur ou un dossier de secrets).

### 5.2 Hors périmètre (limites assumées, section 9)

- Secrets stockés hors dépôt : coffre Muse, réglages GitHub Actions,
  comptes fournisseurs — leur hygiène relève de leurs propres contrôles.
- Clones, forks et sauvegardes déjà diffusés : un scan local ne les
  rappelle pas ; seule la rotation neutralise un secret déjà parti.
- Secrets chiffrés, obfusqués, découpés en morceaux, encodés de façon
  non standard ou cachés dans un média (stéganographie) : les scanners
  par motifs ne les voient pas de façon fiable.

## 6. Faux positifs : triage et allowlist

Catégories attendues dans ce dépôt (à confirmer lors de l'exécution) :

| Catégorie | Exemple de situation | Disposition |
|---|---|---|
| Hashes et sommes de contrôle | SHA-256 de binaires/modèles épinglés dans le code et la doc | Faux positif, allowlist par empreinte |
| Identifiants publics | Client ID OAuth public, identifiants d'app, UUID de projet | Public par conception ; vérifier qu'il ne s'agit pas du secret associé |
| Clés publiques | Clé publique de vérification de signature/consentement | Public ; la clé privée correspondante, elle, est un vrai secret |
| Valeurs factices de test | Fixtures, `.env.example`, démos | Faux positif si manifestement factice et inutilisable |
| Jetons de session de test | Données générées dans les tests unitaires | Faux positif si éphémère et sans accès réel |
| Chaînes à haute entropie | Données encodées (images base64, polices, assets) | Examiner le contexte ; allowlist ciblée par chemin + règle |
| Mentions documentaires | Ce plan et la doc sécurité parlant de « jeton », « clé API » | Faux positif ; ne jamais y mettre de valeur d'exemple réaliste |

Procédure de triage, pour chaque finding :

1. Lire le contexte **sans copier la valeur** dans un ticket, un chat
   ou un rapport ; travailler sur `fichier:ligne:règle` et l'empreinte.
2. Classer : `vrai secret` / `faux positif` / `incertain`.
   **Incertain = traité comme vrai** jusqu'à preuve du contraire.
3. Faux positif : entrée d'allowlist la plus étroite possible —
   empreinte précise de préférence, sinon chemin + règle ; jamais un
   dossier entier, jamais une règle entière désactivée. Chaque entrée
   porte : justification, date, relecteur, date de réexamen.
4. Vrai secret : section 7 immédiatement, gate bloqué.
5. Relancer le scan après triage : le rapport final doit être à zéro
   finding non classé.

Interdits : allowlister pour « faire passer la CI », élargir une entrée
existante sans relecture, mettre une vraie valeur dans la justification.

## 7. Si un vrai secret est trouvé : rotation et remédiation

Ordre impératif — ne pas inverser les étapes 1 et 4 :

1. **Arrêter la diffusion** : geler le gate en cours (pas de push, pas
   de release, pas d'envoi de l'archive). Ne pas copier la valeur
   ailleurs « pour la garder » ; ne pas la coller dans un chat.
2. **Révoquer / faire tourner le secret chez le fournisseur**
   (console du fournisseur ou coffre) : nouveau secret émis, ancien
   révoqué, sessions et jetons dérivés invalidés. C'est l'étape qui
   neutralise réellement le risque, y compris pour les copies déjà parties.
3. **Vérifier l'usage** : journaux du fournisseur pour détecter un usage
   inconnu de l'ancien secret ; si usage suspect, traiter en incident
   (changer aussi les mots de passe/comptes liés).
4. **Retirer du dépôt** : supprimer le fichier/valeur de l'arbre,
   ajouter le motif au `.gitignore` si absent, remplacer par une
   référence au coffre ou à un secret GitHub Actions (nom uniquement).
5. **Purger l'historique si nécessaire** : réécriture Git
   (`git filter-repo` de préférence, ou BFG) **uniquement sur décision
   explicite de Nlox** — c'est destructeur : tous les hash changent,
   force-push requis, tous les clones et agents parallèles doivent
   re-cloner, coordination obligatoire avec les autres IA qui travaillent
   sur le dépôt. Ne jamais lancer cela en autonomie.
6. **Purger les artefacts** : supprimer/remplacer les releases et
   archives contenant le secret, invalider les caches CI concernés,
   demander la purge des caches côté hébergeur si applicable.
7. **Re-scanner** : historique + arbre + artefacts régénérés, double
   outil, jusqu'à zéro finding non classé.
8. **Consigner l'incident sans valeur** : date, type de secret,
   fournisseur, périmètre d'exposition estimé (depuis quand, où),
   rotation faite le…, purge faite ou non et pourquoi. Aucune valeur,
   aucun extrait.

Cas particulier — clé de signature privée : si une clé de signature
d'installeur/APK a fuité, la rotation casse la continuité de signature
pour les utilisateurs existants ; décision et communication relèvent
de Nlox, le plan se contente de bloquer la publication et d'alerter.

## 8. Preuves à conserver — sans aucune valeur

Pour chaque exécution de gate, produire un résumé versionnable
(expurgé) et garder le rapport détaillé hors dépôt.

Résumé (peut aller dans `docs/catalogue/` ou les notes de release) :

```text
Gate : G4 publication vX.Y.Z
Date/heure (UTC) : …
Commit scanné : <hash> (branche, tags inclus : oui/non)
Outils : gitleaks <version> (binaire SHA-256 <hash>),
         trufflehog <version> (binaire SHA-256 <hash>, --no-verification)
Configuration : .gitleaks.toml <hash du fichier>
Périmètre : historique complet (N commits), arbre (N fichiers),
            artefacts extraits (liste + SHA-256 de chaque artefact)
Commandes : <commandes exactes, sans valeur>
Résultat : code de sortie, N findings, dont N vrais / N faux positifs /
           N incertains ; findings par règle (compteurs uniquement)
Fichiers sautés (taille/type) : liste ou « aucun »
Allowlist : N entrées, dont N nouvelles (justifications dans le fichier de config)
Décision : GO / NO-GO, par qui, le …
Limites de cette exécution : …
```

Règles de preuve :

- **Jamais** de valeur, d'extrait de ligne contenant la valeur, de
  capture d'écran du finding, ni de « début/fin » du secret dans un
  rapport, un commit, un chat ou une note de release.
- Les empreintes de findings (`commit:fichier:règle:ligne`) sont
  acceptables : elles localisent sans révéler.
- Un scan « propre » se prouve par le résumé ci-dessus, pas par
  l'affirmation « aucun secret » : la formulation correcte est
  « aucun finding non classé avec <outils/versions> sur <périmètre> le <date> ».
- Conserver les résumés des gates G4 avec chaque release pour pouvoir
  répondre plus tard « qu'est-ce qui avait été scanné, avec quoi ? ».

## 9. Limites du plan (critic-loop)

Passe adversariale sur ce plan lui-même :

1. **Aucun scan n'a encore eu lieu** : ce plan ne dit rien de l'état
   réel du dépôt. Le premier scan d'historique complet peut révéler
   des findings anciens (import Craft, code tiers) et prendre du temps
   à trier — prévoir ce temps avant une publication urgente.
2. **Motifs ≠ exhaustivité** : un secret au format maison, découpé,
   encodé ou chiffré échappera aux deux outils. Le scan réduit le
   risque, il ne le supprime pas ; l'hygiène (coffre, jamais de secret
   dans le code) reste la défense principale.
3. **Binaires et médias** : installeurs, images, captures, PDF sont
   mal couverts par les scanners texte ; l'extraction d'artefacts et
   la relecture visuelle des captures sont indispensables et restent
   partiellement manuelles.
4. **Arbre très sale** : avec ≈ 2 066 fichiers non suivis et de
   nombreuses modifications non commitées au constat, un scan d'arbre
   photographie un état mouvant ; le résultat ne vaut que pour l'état
   exact scanné (d'où le hash de commit + compteurs dans la preuve).
   Scanner juste avant le gate, pas la veille.
5. **Travail multi-agents** : d'autres IA modifient le dépôt en
   parallèle ; un fichier ajouté après le scan n'est pas couvert.
   Le gate G1 (pre-commit) et le scan du diff à pousser (G3) sont les
   filets qui rattrapent ces ajouts tardifs.
6. **Allowlist qui dérive** : sans réexamen daté, l'allowlist devient
   un trou permanent. D'où justification + date de réexamen par entrée.
7. **Vérification active écartée** : sans elle, un finding reste
   « probable » ; c'est un choix assumé pour ne pas transmettre les
   valeurs à des tiers, compensé par la règle « incertain = vrai ».
8. **Réglages GitHub non vérifiés** : secret scanning / push protection
   restent à confirmer côté serveur lors de l'exécution ; s'ils sont
   inactifs, les activer fait partie de la tâche d'exécution, pas de ce plan.
9. **Sauvegardes existantes** : ce plan couvre les sauvegardes futures ;
   les archives déjà créées/partagées ne sont couvertes que si on les
   re-scanne explicitement (gate G2 appliqué rétroactivement) et, en
   cas de finding, seule la rotation protège.

Question de clôture (critic-loop) : « Qu'est-ce qui ferait échouer ceci
chez Nlox, sur son appareil réel ? » — principalement : un secret collé
dans un fichier de notes ou une capture partagée hors dépôt (hors
périmètre), et un premier scan d'historique repoussé parce qu'il
bloque une publication attendue. Le gate doit donc être lancé tôt,
avant d'être sur le chemin critique d'une release.

## 10. Prochaine étape (hors de cette tâche)

Tâche d'exécution séparée, sur accord de Nlox :

1. Installer Gitleaks + TruffleHog épinglés (version + SHA-256 vérifiés).
2. Créer `.gitleaks.toml` minimal et le hook pre-commit (gate G1).
3. Premier scan historique complet + arbre (G5), triage selon section 6,
   rotation selon section 7 si nécessaire.
4. Vérifier/activer GitHub Secret Scanning + Push Protection.
5. Publier le résumé expurgé (section 8) et brancher les gates G2–G4
   dans la checklist de release.

Aucune de ces étapes n'est réalisée par le présent document.
