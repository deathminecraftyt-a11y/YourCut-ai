# Plan commit — lot séparé `LICENSES/README.md` + `NOTICE` (après notices)

Plan rédigé le 2026-12-21, **non appliqué** : aucun staging, aucun commit,
aucun push, aucun MCP, aucune modification hors de ce fichier. Skills :
`evidence-based-completion`, `critic-loop`. Ce plan n'est pas un avis
juridique ; il ne tranche pas la suffisance des textes, seulement leur
découpage en commit, leurs vérifications et leur rollback.

Prérequis de séquence : le lot notices
(`docs/catalogue/plan-commit-notices.md`, 9 fichiers
`LICENSES/craft/craft-libs-*`) est commité **avant** celui-ci. Sans lui,
ce lot documente des fichiers absents de l'arbre commité.

## 1. État mesuré au moment du plan (preuves, périssables)

- Branche `main`, HEAD `1709a719e73be2a49dd67ceb7f538b074afbe290`,
  **index vide** (0 fichier stagé), arbre très sale (211 fichiers suivis
  modifiés + nombreux non suivis, dont tout `docs/catalogue/` : 0 fichier
  suivi) → staging nominatif obligatoire, jamais `git add -A`, `git add .`
  ni glob.
- Les 2 fichiers du lot, modifiés non stagés (` M`) :

| Fichier | HEAD | Arbre de travail | Diff |
|---|---|---|---|
| `LICENSES/README.md` | 79 lignes, 4 100 o | 127 lignes, 8 084 o, sha256 `08b1a596c87e821cff475740b449f10b5c18b7ba642c92a048a3d5fa6bd62780` | +72 / −24 |
| `NOTICE` | 26 lignes, 1 225 o | 49 lignes, 2 528 o, sha256 `67ae50913c1cd3011588b860eebdcdbc7ac3befad9c7df971181b26d8f46ab7a` | +29 / −6 |
| **Total lot** | — | — | **2 fichiers, +101 / −30** |

- `git diff --check` sur les 2 fichiers : propre (exit 0). LF seuls
  (0 CRLF), LF final présent dans les 2 fichiers.
- Lots voisins modifiés non commités, **hors de ce lot** : `LICENSE`
  (+61/−29), `README.md` (+62/−24), `THIRD-PARTY.md` (+93/−0),
  `scripts/licences.sh` (+85/−1), `.github/workflows/licences.yml`
  (+14/−4). Ne pas les embarquer ici : relectures distinctes.

## 2. Découpage du diff — ce n'est pas un lot « notices seulement »

Passe critique : le diff mélange la fermeture notices et une réécriture
des couches de licence. Hunks mesurés (`git diff -U0`, 7 + 4) :

`LICENSES/README.md` :

1. `@@ -11` + `@@ -15` + `@@ -18` — couche 1 précisée : code Craft
   **d'origine** seulement, option MIT conservée malgré le choix
   Apache-2.0 du projet, modifications Nlox/Quantum exclues de la
   couche 1, revente par d'autres seulement sans matériel YourCut.
2. `@@ -36` (+38 lignes nettes, l.42-79) — **fermeture notices** :
   table app → révision épinglée complète → 9 fichiers (tailles +
   sha256), non-duplication `LICENSE-APACHE` (= `Apache-2.0.txt`,
   10 174 o), procédure au bump de révision, réserve embarquement
   installeur et forks storytold egui/CPAL, `THIRD-PARTY.md` en
   inventaire seul (110/82/55 crates craft-libs).
3. `@@ -48` + `@@ -58` — couche 2 réécrite : « matériel » (code, doc,
   templates, assets, modifications dans fichiers Craft), renvoi
   explicite à `../LICENSE` **v1.1 (2026-12-21)**, mention obligatoire
   pour toute copie redistribuée/hébergée modifiée ou non.
4. `@@ -63` — couche 3 élargie : moteurs/modèles/assets tiers non
   couverts, processus séparés, distribution à côté ou téléchargement
   au premier lancement.

`NOTICE` :

5. `@@ -7` + `@@ -12` — redistribution/hébergement, vente interdite
   seulement si matériel YourCut présent, portions Craft d'origine
   MIT OU Apache-2.0 non restreintes, aucun crédit dans les vidéos,
   renvoi `THIRD-PARTY.md` + `LICENSES/`.
6. `@@ -23` — pointeur `LICENSES/craft/craft-libs-MIT-*.txt` ajouté.
7. `@@ -26` (+18 lignes, addendum 2026-12-21) — option MIT conservée,
   fichiers brand amont (`docs/brand/`) non inclus/distribués,
   craft-libs en dépendances épinglées, 9 fichiers par app/révision,
   Apache non dupliqué byte-identique, présence dépôt ≠ embarquement
   installeur.

Conséquence : intituler ce commit « fermeture notices » serait faux.
C'est un lot **documentation licences** (fermeture notices + alignement
couches 1-3 sur la licence v1.1), à relire comme tel.

## 3. Dépendances — ce qui rend le lot faux s'il part seul

Vérifié par lecture des renvois (`grep` sur les 2 fichiers) :

- **9 notices** (lot précédent) : la table l.55-57 et l'addendum
  `NOTICE` l.41-43 les nomment ; sans le lot notices commité, renvois
  pendants. → ordre imposé : notices d'abord.
- **`LICENSE` v1.1** : `LICENSES/README.md` l.91-92 cite « v1.1,
  2026-12-21 » et décrit son contenu (matériel, hébergement, mention).
  À HEAD, `LICENSE` est encore **v1.0 (2026-12-20)**, limitée au
  « YourCut Code » ; la v1.1 n'existe que dans l'arbre de travail
  (+61/−29 non commité). Pousser ce lot avant le lot `LICENSE`
  publie une description d'une licence absente du dépôt. → le lot
  `LICENSE` doit précéder celui-ci, ou partir dans la même série
  **avant tout push** (voir §4).
- **`docs/catalogue/rapport-copie-notices.md`** : cité l.51 comme
  preuve cmp 9/9, mais `docs/catalogue/` compte 0 fichier suivi.
  Tant qu'un lot catalogue ne le commite pas, le renvoi est pendant
  dans l'arbre commité (le fichier existe localement). Choix
  coordinateur : accepter un renvoi pendant documenté, ou faire
  précéder le lot qui commite le rapport. Ne pas « corriger » le
  texte dans ce lot sans relecture (changerait les sha256 du §1).
- **`THIRD-PARTY.md`** : les comptes 110/82/55 et la mention
  « inventaire généré par `scripts/licences.sh --inventory-only` »
  sont **déjà à HEAD** (vérifié : en-tête et lignes craft-libs
  présents, flag présent dans le script à HEAD). Le diff local
  `THIRD-PARTY.md` (+93) est un autre sujet (embarquement, Python) :
  pas un prérequis de ce lot. Ne pas le confondre.
- Renvois déjà satisfaits à HEAD : `LICENSES/Apache-2.0.txt`,
  `MIT-*.txt`, `craft/*-NOTICE.txt`, `craft/*-ATTRIBUTION.md`,
  `craft/*/NOTICE`, `docs/MODIFICATIONS-CRAFT.md` (existence
  vérifiée ; contenu non relu ici).

## 4. Découpage recommandé (et alternative rejetée)

**Recommandé — 1 commit, les 2 fichiers entiers, dans cet ordre de
série locale :**

1. Lot notices (9 fichiers, plan séparé).
2. Lot `LICENSE` v1.1 (plan/relecture séparés, hors de ce fichier).
3. **Ce lot** : `LICENSES/README.md` + `NOTICE` entiers.
4. Push unique de la série (ou push après chaque lot seulement si
   chaque état intermédiaire poussé est cohérent — ce qui exige
   l'ordre ci-dessus et tranche le renvoi rapport du §3).

Raisons : les hunks couches 1-3 et fermeture notices s'entrelacent
dans les mêmes sections ; un commit entier garde le fichier relu =
fichier commité (sha256 du §1 vérifiables), sans état intermédiaire
jamais relu sur disque.

**Alternative — découpage par hunks (`git add -p`) : rejetée par
défaut.** Séparer « notices seules » (hunks 2, 6 et partie de 7) du
reste créerait des versions intermédiaires des 2 fichiers qui
n'existent pas sur disque, jamais relues entières, avec des sha256
différents de ceux mesurés ; l'addendum `NOTICE` mélange en outre
option MIT, brand et craft-libs dans un seul bloc. Si le coordinateur
l'exige malgré tout : reconstruire chaque état intermédiaire dans un
fichier temporaire, le relire entier, mesurer son sha256, stager par
`git apply --cached` d'un patch relu — jamais `git add -p` interactif
non journalisé — et re-planifier les vérifications du §5 pour chaque
sous-lot. Ce plan ne couvre pas cette variante.

Message de commit proposé (honnête sur le périmètre) :

```
Licences doc: fermeture notices craft-libs + couches alignées v1.1

LICENSES/README.md: table craft-libs par app/révision (9 fichiers,
sha256), Apache non dupliqué, couches 1-3 précisées (origine Craft
MIT OU Apache, matériel YourCut, moteurs séparés).
NOTICE: addendum 2026-12-21, redistribution/hébergement, renvois
THIRD-PARTY.md et LICENSES/.
```

Sans `[skip ci]` par défaut, mais ne pas attendre de preuve CI de ce
lot : le workflow `licences.yml` se déclenche sur des chemins
(`craft/**/Cargo.*`, lui-même…) qui ne couvrent pas
`LICENSES/README.md`/`NOTICE` (début du fichier lu ; liste complète
des chemins non vérifiée ici). La preuve de ce lot est documentaire
(§5), pas CI.

## 5. Vérifications (fail-closed : tout écart = arrêt, pas de retouche)

Avant staging :

```bash
cd ~/workspace/YourCut-ai
git branch --show-current                 # attendu : main
git diff --cached --name-only             # attendu : vide (sinon autre agent, arrêt)
git log --oneline -3                      # lots notices + LICENSE présents
git status --porcelain -- LICENSES/README.md NOTICE   # exactement 2 lignes " M"
sha256sum LICENSES/README.md NOTICE       # = sha256 du §1 (sinon relecture + re-plan)
git diff --numstat -- LICENSES/README.md NOTICE       # 72/24 et 29/6
grep -n "Version 1.1" LICENSE             # v1.1 commité ou stagé dans la série
ls LICENSES/craft/craft-libs-* | wc -l    # 9, et suivis : git ls-files | grep -c craft-libs
```

Assertions de contenu (le texte commité ne doit pas se contredire) :

```bash
grep -n "Reste à ajouter" LICENSES/README.md   # attendu : aucune occurrence
grep -n "v1.1" LICENSES/README.md              # cohérent avec LICENSE commité
# table sha256 = fichiers réels (les 9 hashes du plan notices) :
sha256sum LICENSES/craft/craft-libs-*          # comparer à LICENSES/README.md l.55-57
grep -o "craft-libs-[a-z-]*-[0-9a-f]*\.\(md\|txt\)" NOTICE | sort -u  # motifs, pas chemins
```

Staging nominatif, puis contrôle de l'index (pas du disque) :

```bash
git add -- LICENSES/README.md NOTICE
git diff --cached --name-only             # exactement les 2 fichiers
git diff --cached --stat                  # 2 files changed, 101 insertions(+), 30 deletions(-)
git diff --cached --check                 # propre
git show :LICENSES/README.md | sha256sum  # = 08b1a596… du §1
git show :NOTICE | sha256sum              # = 67ae5091… du §1
```

Si un 3e fichier apparaît ou un hash diverge : dé-stager (§6) et
arrêter ; ne jamais retoucher le texte « pour faire passer » sans
nouvelle relecture complète des 2 fichiers.

Après commit :

```bash
git show --stat HEAD                      # 2 fichiers, +101/−30
git diff HEAD~1 HEAD --name-only          # LICENSES/README.md, NOTICE
git status --porcelain -- LICENSES/README.md NOTICE   # vide
git show HEAD:LICENSES/README.md | sha256sum          # = §1
git show HEAD:NOTICE | sha256sum                      # = §1
```

Porte push (séparée du commit) : ne pousser que si la série notices +
`LICENSE` v1.1 + ce lot est complète sur la branche, et si le sort du
renvoi `rapport-copie-notices.md` (§3) est tranché. Un commit local
cohérent n'est pas une publication ; entre les lots, ne pas
distribuer d'installeur en prétendant la documentation fermée.

## 6. Rollback

- **Stagé seulement** : `git restore --staged -- LICENSES/README.md NOTICE`
  — fichiers conservés sur disque, retour à ` M`.
- **Commité, non poussé** : `git reset --soft HEAD~1` puis
  `git restore --staged -- LICENSES/README.md NOTICE` — aucun contenu
  perdu, les lots notices/`LICENSE` en dessous restent intacts si ce
  commit est bien le dernier (le vérifier par `git log` avant).
- **Poussé** : `git revert <sha-du-commit>` (commit inverse relu ;
  attention : revert de ce lot seul réintroduit « Reste à ajouter »
  alors que les notices existent — ne revert qu'avec le plan de
  remplacement documentaire, ou revert de la série entière dans
  l'ordre inverse).
- **Jamais** `git reset --hard`, `git checkout -- LICENSES/README.md NOTICE`
  ni `git restore` sans `--staged` : l'arbre contient les modifications
  d'autres équipes et le texte relu de ce lot n'existe que là (et dans
  les sha256 ci-dessus, qui ne le reconstruisent pas).

## 7. Limites / non vérifié

- État figé à HEAD `1709a71…`, index vide, sha256 du §1 : si HEAD,
  l'index ou l'un des 2 fichiers bouge d'ici l'exécution (agents
  parallèles), re-mesurer et re-relire avant staging.
- Exactitude juridique des couches 1-3, de l'addendum et de
  l'alignement v1.1 : non tranchée ici (coordinateur/juriste) ; ce
  plan vérifie la cohérence des renvois, pas le droit.
- Affirmations reprises sans re-preuve dans ce plan : cmp 9/9 et
  hashes des notices (rapport copie + plan notices), comptes
  110/82/55 (lus dans `THIRD-PARTY.md` à HEAD, non régénérés),
  non-inclusion des fichiers brand amont, réserve egui/CPAL.
- Embarquement `LICENSE` + `NOTICE` + `LICENSES/` dans un
  installeur/bundle : non prouvé (aucun listing d'artefact) ; ce
  commit ne le prouve pas davantage, le texte le dit lui-même.
- Liste complète des chemins déclencheurs du workflow licences et
  comportement CI réel : non vérifiés (minutes Actions, push hors
  de ce plan).
- Rien n'a été stagé, commité, poussé ni envoyé au MCP par ce plan ;
  seul ce fichier a été écrit.
