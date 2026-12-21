# Plan de sauvegarde hors VM — YourCut (options gratuites, à décider)

Rédigé le 2026-12-21. **Aucun upload, aucun commit, aucun push exécutés par ce plan.**
Sources lues : `checkpoint-git.md` (15:52 CET) et `manifest-sauvegarde.md` (15:54 CET),
plus mesures fraîches ci-dessous. Skill appliquée : `evidence-based-completion`
(preuves chiffrées, non-vérifié explicite).

## État mesuré (pourquoi c'est urgent)

- HEAD = `origin/main` = `1709a719e73be2a49dd67ceb7f538b074afbe290` : **rien** du travail
  actuel n'est commité ni poussé, 0 stagé, 0 stash.
- À 16:07 CET : **1 216 entrées** `git status --porcelain --untracked-files=all`
  (211 modifiés, +9 492/−1 492 lignes ; ~1 005 non suivis). Le compteur **monte en
  direct** (899 non suivis à 15:52 → 904 à 15:54 → ~1 005 à 16:07 ; `yourcut/catalogue/`
  596 → 651, `docs/catalogue/` 183 → 234) : des agents écrivent encore.
- Dépôt distant : `https://github.com/deathminecraftyt-a11y/YourCut-ai.git`, **public**.
- Taille : pack git 43,8 Mio seulement, mais arbre de travail **22 Go** (target/, caches
  ignorés) — une archive naïve du dossier serait un désastre ; ne jamais archiver
  sans exclusions.
- Plus gros fichier non suivi : 892 Ko (capture PNG) ; aucun fichier proche des limites
  GitHub (avertissement 50 Mio, blocage 100 Mio par fichier, push max 2 Go,
  asset de release < 2 Gio — limites GitHub documentées, vérifiées par recherche web
  le 2026-12-21). La taille n'est donc **pas** un obstacle, ni pour les commits ni
  pour une archive (non suivis ≈ 18 Mio à 15:52, hors ignorés).

## Option A — Commits GitHub partie par partie (recommandée)

Reprendre le découpage en 11 lots de `checkpoint-git.md` (licences/racine → CI →
craft par crate → moteurs → web → MCP → divers → catalogue code → docs catalogue →
docs restants → packaging), avec trois garde-fous :

1. **Branche de sauvegarde d'abord** (`sauvegarde-2026-12-21`), pas `main` direct :
   le travail est mis à l'abri hors VM immédiatement, sans prétendre qu'il est
   intégré/testé ; merge vers `main` lot par lot après tests. Alternative si Nlox
   préfère : commits directs sur `main` (autonomie déjà accordée pour YourCut),
   mais alors du code non testé devient la référence publique.
2. **Commits locaux partie par partie, un seul push à la fin** : chaque lot est un
   commit cohérent et testable seul, mais un seul push = une seule carte
   d'approbation (évite le spam de cartes connu) et un seul déclenchement CI
   éventuel. Mettre `[skip ci]` dans le dernier commit si on veut sauvegarder
   sans consommer de minutes Actions ; la CI de validation se lance ensuite,
   séparément et volontairement.
3. **Gel des écritures avant de commencer** : arrêter/mettre en pause les agents
   qui écrivent dans les zones concernées, sinon on committe des fichiers à
   moitié écrits et les comptes du manifeste ne correspondent plus à rien.

Avantages : gratuit, historique diffable et restaurable fichier par fichier,
vérification par hash de commit, aucune copie opaque, restauration = `git clone`.
Inconvénients : **publication** (dépôt public — voir risques), les captures PNG
entrent dans l'historique pour toujours si on les inclut, et un lot cassé
(catalogue `agent_*` ramassé par la collecte de tests) peut casser la CI —
d'où branche séparée + vérification de collecte avant le lot 8.

## Option B — Archive hors VM (tar.gz ou git bundle)

Deux formes, par ordre de qualité :

- **B1. Git bundle** (meilleure forme d'archive) : faire les commits de l'option A
  en local, puis `git bundle create yourcut-2026-12-21.bundle --all`. Un seul
  fichier (~dizaines de Mio), restaurable par `git clone fichier.bundle`,
  historique complet, vérifiable par `git bundle verify`. À déposer sur un
  stockage **privé** déjà connecté (Google Drive ou Dropbox de Nlox, gratuits
  dans les quotas existants — quota restant non vérifié ici).
- **B2. Archive tar.gz du travail non commité** : `git diff > modifs.patch` +
  tar des non suivis (liste `git ls-files --others --exclude-standard`), jamais
  l'arbre entier (22 Go). C'est la procédure de `manifest-sauvegarde.md`,
  étendue aux 211 modifiés qu'elle ne couvre pas.

Avantages : pas de publication publique (si stockage privé), rapide, capture
l'état exact même non testé. Inconvénients : copie opaque (pas de diff, pas de
restauration partielle facile), restauration manuelle en 2 morceaux pour B2,
risque d'oublier les modifiés (le manifeste actuel ne couvre que le catalogue),
et une archive sur le stockage Muse à lien expirant n'est **pas** une sauvegarde
durable — à exclure comme destination unique. Un asset de release GitHub serait
public sur ce dépôt : à exclure aussi pour une sauvegarde non relue.

## Recommandation : hybride A + B1

1. Gel des écritures, régénération du manifeste (comptes + hashes) sur l'état figé.
2. Scan secrets + tri binaires (ci-dessous).
3. Commits locaux en 11 lots sur branche `sauvegarde-2026-12-21`.
4. `git bundle` déposé en privé (Drive/Dropbox) = filet immédiat, avant tout push.
5. Un seul push de la branche ; vérification distante (ci-dessous).
6. Merge vers `main` lot par lot après tests/CI, captures seulement si décidées.

Coût : 0 € dans tous les cas (GitHub gratuit, quotas Drive/Dropbox existants,
aucun Git LFS nécessaire vu les tailles < 1 Mio par fichier).

## Risques secrets (à traiter avant tout push ou upload)

- Le dépôt est **public** : pousser = publier, et l'historique git rend le retrait
  ultérieur difficile (réécriture d'historique + révocation du secret restent
  nécessaires en cas de fuite). Même raisonnement, en plus faible, pour une
  archive : elle fige les secrets éventuels dans un fichier qui circule.
- `.gitignore` couvre `.env*`, `*.pem`, `*.key`, `*.token`, `credentials.json`,
  `service-account*.json`, modèles IA et `target/` — mais **pas** un secret collé
  en dur dans un `.py`, `.json`, `.md` ou le patch orphelin
  `docs/mcp-quantum-yourcut-staged.patch` (contenu non vérifié).
- Aucun nom de fichier sensible parmi les non suivis (vérifié au checkpoint ;
  seul `theme_tokens.py`, nom seulement, contenu non vérifié). Le **contenu**,
  lui, n'a jamais été scanné : c'est le trou principal.
- Avant exécution : scan du contenu des lots (motifs de clés/tokens, sans jamais
  afficher les valeurs trouvées), relecture du `.patch`, et contrôle visuel des
  captures (un écran peut montrer un token, un e-mail, une URL signée).
  Tout secret trouvé = retiré du lot **avant** commit, et révoqué s'il a déjà
  circulé.

## Risques binaires

- 36 fichiers binaires non suivis (35 PNG de captures + `assets/logo/yourcut.ico`),
  chacun < 1 Mio, quelques Mio au total : aucun problème de limite GitHub, mais
  un commit les grave dans l'historique **définitivement** (chaque clone futur
  les télécharge).
- Choix possibles : (a) exclure les captures du dépôt, les garder dans l'archive
  privée B1/B2 seulement — recommandé pour `captures-linux/` et
  `captures-pwa-tablette/` (preuves jetables, régénérables) ; (b) committer
  seulement les captures qui documentent durablement (ex. `docs/connexion/`) ;
  (c) tout committer en connaissance de cause. Git LFS : inutile ici
  (complexité + quota pour < 5 Mio).
- Ne jamais inclure : `target/`, `__pycache__/` (346 `.pyc` régénérables),
  `.cache/`, modèles IA — déjà ignorés, mais une archive tar manuelle doit les
  exclure explicitement (22 Go sinon).

## Étapes de vérification (preuves exigées avant de dire « sauvegardé »)

Avant (état figé) :
1. Écritures concurrentes arrêtées ; `git status --porcelain --untracked-files=all | wc -l`
   stable sur deux mesures à quelques minutes d'intervalle.
2. Manifeste régénéré sur l'état figé (comptes + SHA-256 agrégés, méthode de
   `manifest-sauvegarde.md`) ; les chiffres de 15:54 sont déjà périmés.
3. Scan secrets du contenu : rapport « 0 trouvaille » ou liste des fichiers
   concernés (jamais les valeurs). Liste des binaires incluse/exclue explicitement.
4. Par lot : `git diff --cached --stat` relu, compte de fichiers = compte annoncé,
   aucun fichier hors zone du lot.

Après push (option A) :
5. `git ls-remote origin sauvegarde-2026-12-21` = hash local du dernier commit.
6. Clone frais dans un dossier temporaire hors du dépôt de travail, checkout de la
   branche, puis : comptes de fichiers et hashes agrégés = manifeste régénéré ;
   `git status` propre dans le clone.
7. Tests ciblés sur le clone (au minimum la suite Python catalogue) ; résultat
   réel consigné, pas supposé.

Après archive (option B) :
8. SHA-256 de l'archive calculé avant upload, recalculé après re-téléchargement
   depuis le stockage distant : égalité exigée.
9. `git bundle verify` (B1) ou `tar -tzf | wc -l` = compte attendu (B2), puis
   restauration d'essai dans un clone propre au HEAD et comparaison des hashes
   du manifeste, comme décrit dans `manifest-sauvegarde.md`.

Tant que 5–6 (ou 8–9) ne sont pas prouvés, la sauvegarde est « en cours »,
pas « faite ».

## Décisions demandées à Nlox

1. **Route** : hybride A + B1 recommandé, ou A seule, ou B seule ?
2. **Branche de sauvegarde d'abord** (recommandé) ou commits directs sur `main` ?
3. **Captures PNG** : exclues du dépôt / archive privée seulement (recommandé),
   ou commitées ?
4. **Publication** : le catalogue `agent_*` et les docs partent en public sur
   GitHub dès le push — accord explicite, ou archive privée d'abord et push
   après relecture ?
5. **Destination privée** de l'archive/bundle : Google Drive ou Dropbox ?

Sans réponse, rien n'est exécuté : ce document est un plan, pas une sauvegarde.
Le risque de perte (VM remplacée, `git clean`, reset) reste entier jusqu'à
exécution vérifiée.

## Non vérifié

Contenu des 211 diffs et des ~1 005 non suivis (secrets, complétude des tranches
`agent_*`), état des tests/CI sur cet arbre, quota restant Drive/Dropbox,
minutes Actions restantes, et tout changement postérieur à 16:07 CET
(les compteurs montaient encore pendant la rédaction).
