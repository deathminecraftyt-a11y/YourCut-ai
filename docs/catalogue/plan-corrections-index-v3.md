# Plan de corrections INDEX v3 — suite à `qa-plan-index-v3.md`

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/plan-corrections-index-v3.md`. **`INDEX.md` non
  modifié, `plan-index-v3.md` non modifié, aucun commit.** Ce document
  est le plan d'application des corrections demandées par la QA
  critique (`qa-plan-index-v3.md` §3–4 : 5 failles P1, 7 ambiguïtés
  P2, 4 erreurs factuelles) : chaque correction nomme son
  **propriétaire**, le texte à changer dans `plan-index-v3.md`, et la
  preuve qui la fermera. Méthode : skill `root-cause-debugger` —
  cause racine d'abord (§0), corrections à la racine ensuite, jamais
  de retouche de symptôme (recopier un total plus récent ne corrige
  rien : il vieillit en ~2 minutes).
- Sources relues : `qa-plan-index-v3.md`, `plan-index-v3.md`,
  `INDEX.md` (lecture seule). Recompte indépendant de cette tâche,
  **2026-12-21 16:15:21 CET** : 108 `.md` niveau supérieur, 54
  indexés, 53 orphelins, 75 liens / 0 cassé, `qa-` 25, `plan-` 24 ;
  à 16:15:55 CET déjà 111 fichiers. La vague écrit toujours : aucun
  total ci-dessous n'est une cible, tous sont des instantanés datés.

## 0. Cause racine (élimination d'hypothèses)

Reproduction du défaut, sur la surface réelle : le plan comptait 97
fichiers à 16:11:51 CET, la QA 104 à 16:14:04 CET, cette tâche 108
puis 111 entre 16:15:21 et 16:15:55 CET. Hypothèses éliminées par la
QA et confirmées ici : l'arithmétique du plan est juste à son
instantané (sections, 42 affectations uniques, 96 = 54 + 42), les
règles de préfixe classent les arrivés sans ambiguïté, aucun doublon
exact ni H1 en double (reconfirmé à 108 fichiers). Le premier point
de divergence n'est donc ni le classement ni les sommes, mais trois
défauts de conception :

1. **Le gel prouve un comptage, pas une identité.** Deux `wc -l`
   identiques ne voient ni modification en place, ni échange
   suppression + ajout. Tout le reste (H1, lignes, liens) peut
   dériver sous un total constant.
2. **Les artefacts du processus n'ont pas de domicile.** Script
   générateur, rapport, sauvegarde et ce plan de corrections
   lui-même naissent orphelins dans le corpus qu'ils indexent :
   le critère « 0 orphelin » est violé par construction.
3. **Des totaux recopiés d'instantanés antérieurs** (`qa-` 18,
   525 références) contredisent la méthode annoncée « chaque total
   est un recompte daté » — symptôme du même défaut : le plan traite
   des nombres périssables comme des constantes.

Corrections P1 (§1) avant toute régénération, P2 (§2) dans le même
passage d'édition du plan, erreurs factuelles (§3) corrigées par
recompte daté ou retrait du chiffre, jamais par recopie.

## 1. P1 — à intégrer au plan avant exécution

### 1.1 Gel = manifeste SHA-256, abort strict (remplace plan §0.2 et §4.4)

**Propriétaire : coordinateur (gel) + régénérateur (manifeste).**

Remplacer la preuve de gel du plan §0.2 par : manifeste complet du
corpus — une ligne `sha256  nom.md` par fichier `*.md` niveau
supérieur **hors `INDEX.md`** (hash de l'ancien index noté à part),
trié par nom — pris deux fois à ≥ 60 s d'intervalle, **identiques
ligne à ligne**, puis revérifié après écriture du nouvel index.
Tout écart (ajout, suppression, hash différent) = **abort** :
restauration de l'ancien index (§1.4), re-gel complet, aucune
retouche manuelle de rattrapage. Supprimer en conséquence la
tolérance du plan §4.4 (« écart annoncé dans le rapport ») : le
critère unique est celui du manifeste, cohérent avec « 0 orphelin »
sans tolérance. Génération hors corpus : le nouvel index est produit
en mémoire ou dans un fichier temporaire **hors `docs/catalogue/`**,
puis installé par renommage atomique ; pendant la régénération,
aucun agent n'écrit dans `docs/catalogue/` (plan §0.1, conservé).
Preuve de fermeture : les deux manifestes et celui d'après écriture
sont joints au rapport (§1.2), diff vide hors `INDEX.md`.

### 1.2 Domicile du script, du rapport, du manifeste (nouveau plan §0.4)

**Propriétaire : coordinateur (emplacements) + régénérateur (script).**

Trancher dans le plan, avant le gel : script générateur/validateur
dans `scripts/catalogue-index.py` (à côté des autres scripts du
dépôt, hors corpus) ; rapport de régénération, manifestes et copie
de sauvegarde dans `docs/catalogue-index/` (nouveau dossier, hors
`docs/catalogue/`, noms datés). L'en-tête du nouvel `INDEX.md` cite
ces chemins en code (pas en lien : le validateur ne valide que des
cibles du catalogue, §2.4). Règle générale à écrire dans le plan :
**aucun artefact du processus d'indexation ne naît dans
`docs/catalogue/`** ; les documents de processus déjà dans le corpus
(audit, plan, QA, ce plan de corrections) sont des documents comme
les autres et s'indexent par les règles du §2.1 (`plan-` → §8,
`qa-` → §7, `audit-` → §2) au gel — ce fichier inclus, sans
traitement spécial. Preuve : `ls docs/catalogue/*.md` inchangé par
la régénération hors `INDEX.md` (manifeste §1.1), script et rapport
retrouvables aux chemins cités dans l'en-tête de l'index.

### 1.3 Git : commit atomique index + corpus, ou pas de commit

**Propriétaire : coordinateur (seul à committer).**

État reconfirmé : `docs/catalogue/` entièrement non suivi
(`git ls-files docs/catalogue` = 0, `?? docs/catalogue/`). Ajouter au
plan §4.5 : il est interdit de committer `INDEX.md` seul (tous ses
liens seraient cassés dans le dépôt). Deux issues seulement :
(a) **commit atomique** de tout `docs/catalogue/` (récursif :
`agents/`, `managers/`, `.py`, `.json` inclus, sinon les références
hors-périmètre de l'en-tête pendent) + `scripts/catalogue-index.py`
+ `docs/catalogue-index/`, après validation des liens sur l'arbre
à committer ; ou (b) index non commité tant que le corpus ne l'est
pas, dit explicitement dans le rapport. Preuve : `git status
--porcelain` vide sur ces chemins après commit, ou mention (b)
dans le rapport ; jamais un état intermédiaire silencieux.

### 1.4 Sauvegarde durable et restauration testée (remplace plan §0.3)

**Propriétaire : régénérateur, copie hors VM : coordinateur.**

La copie `/tmp/INDEX-avant-v3.md` du plan §0.3 est interdite comme
seul emplacement (éphémère au remplacement de VM). Remplacer par :
copie dans `docs/catalogue-index/` (§1.2) avec SHA-256 noté, **plus**
copie hors VM par le coordinateur (commit §1.3 ou sauvegarde
existante du catalogue) avant écrasement. Restauration **testée
avant** écrasement : recopier la sauvegarde vers un fichier de test
hors corpus, comparer SHA-256 et diff avec l'index en place ; un
hash noté sans test ne ferme pas la correction. Preuve : sorties
réelles du test jointes au rapport.

### 1.5 Critère d'acceptation unique (remplace la fin du plan §4)

**Propriétaire : coordinateur (arbitrage) ; application : régénérateur.**

Un seul texte fait foi, à substituer au critère actuel : manifeste
identique avant/après (§1.1), 0 lien cassé, 0 orphelin, 0 ligne en
double, dérive H1/lignes 0, sommes de sections exactes, marquages
v1/v2 du plan §3 présents, renvois thématiques exhaustifs (§2.5).
Tout écart = abort + restauration (§1.4) + cause rapportée ; aucun
écart « annoncé mais accepté ». Preuve : rapport de régénération
avec sorties du script, pas d'affirmation.

## 2. P2 — ambiguïtés à fermer dans le même passage

**Propriétaire commun : auteur du plan / coordinateur (édition de
`plan-index-v3.md`) ; le régénérateur n'invente aucune de ces règles
au moment d'exécuter.**

### 2.1 Table complète préfixe → section, précédence, exceptions fermées

Remplacer la règle d'arrivée du plan §2 par la table des 12 sections
(dérivée de l'index actuel et des affectations du plan §2) :

| § | Section | Règle |
|---|---|---|
| 1 | Catalogue et matrice | liste fermée : `catalogue-fonctionnalites-1320.md`, `MATRICE-1320.md` |
| 2 | Synthèses, checkpoints, audits | `synthese-`, `checkpoint-`, `audit-`, `reconciliation-` |
| 3 | Décisions | `decisions-` |
| 4 | P0 | `p0-` |
| 5 | P1 | `p1-` |
| 6 | Intégration | `integration-` |
| 7 | QA | `qa-` |
| 8 | Plans | `plan-` |
| 9 | Prototypes | suffixe `-prototype` + exceptions fermées ci-dessous |
| 10 | Sécurité | `g0-` |
| 11 | Licence | liste fermée : `attribution-craft-libs.md` |
| 12 | Sauvegarde | `sauvegarde-` + exception fermée `manifest-sauvegarde.md` |

**Ordre de précédence** pour les hybrides, du plus fort au plus
faible : listes/exceptions fermées → `qa-` → `plan-` → `p0-`/`p1-`
→ `integration-` → `decisions-` → §2 → `g0-` → `sauvegarde-` →
suffixe `-prototype`. Conséquences voulues : `qa-plan-*` → §7 (pas
§8), `plan-*-prototype` → §8, `integration-g-securite.md` reste §6,
`p1-licence.md` reste §5 et `plan-licence-suite.md` §8 (type avant
thème), `manifest-diff-prototype.md` → §9, `g1-*-prototype` → §9.
**Exceptions par H1 : liste fermée**, pas jugement du régénérateur :
`validateur-matrice.md` et `renommage-rapports.md` (§9),
`manifest-sauvegarde.md` (§12), plus les listes §1/§11. Toute
nouvelle exception = décision du coordinateur ajoutée à cette liste
dans le plan avant le gel. Tout nom ne rentrant dans aucune règle :
signalé au coordinateur, abort du gel si non tranché (pas de section
« à classer », plan §2 conservé). Preuve : le script classe 100 % du
corpus gelé sans nom en attente, sortie jointe au rapport.

### 2.2 Collation de tri nommée, réordonnancement annoncé

Tri dans chaque section : nom de fichier en **minuscules
(casefold), départage par le nom brut en ASCII**. Donc
`catalogue-fonctionnalites-1320.md` avant `MATRICE-1320.md` (§1),
et l'index actuel n'étant pas alphabétique en §2, §3 (v2 avant v1)
et §8, la régénération **réordonnera** ces sections : l'annoncer au
coordinateur dans le plan — le diff v3 sera plus gros qu'un ajout
d'orphelins, c'est attendu, pas une régression. Preuve : script
vérifie l'ordre de chaque section selon cette collation.

### 2.3 Extraction H1 spécifiée

H1 = premier titre `# ` **hors frontmatter YAML et hors blocs de
code clôturés**. Échapper `|` en `\|` ; conserver les backticks tels
quels (29 H1 en contiennent à 16:15:21 CET, rendus en code dans le
tableau, comportement actuel) ; un H1 contenant un lien Markdown
(0 aujourd'hui) = abort signalé au coordinateur, pas d'échappement
inventé. Lignes = `wc -l`, convention actuelle conservée. Preuve :
dérive H1/lignes 0 sur relecture du fichier écrit (plan §4.3).

### 2.4 Parseur de liens spécifié

Le validateur du script (§1.2) applique, dans cet ordre : retirer
blocs de code clôturés et spans de code inline (le placeholder cité
entre backticks dans l'audit et dans le plan — 2 occurrences,
§3.3 — disparaît alors sans cas spécial) ; extraire les liens
inline `[texte](cible)` avec titre optionnel ; images et liens de
référence = interdits dans l'index v3, signalés en erreur s'ils
apparaissent ; ancres `#…` et liens externes = interdits en v3
(aucun aujourd'hui) ; cible décodée (`%20`) puis comparée **à la
casse exacte** aux noms du corpus. Distinction tableau/renvois :
lignes de tableau = lignes commençant par `| [` dans les sections
numérotées 1–12 ; tout autre lien = renvoi de la section finale,
compté à part, devant lui aussi résoudre. Preuve : 0 cassé sur les
deux familles, compteurs séparés dans le rapport.

### 2.5 Renvois thématiques générés et vérifiés exhaustifs

La section finale « lectures ensemble » n'est plus mise à jour à la
main : le script porte une table **thème → motifs de noms** déclarée
dans le plan et validée par le coordinateur au gel (approbation :
`approbation`, `approval`, `jti`, `auth`, `consentement` ;
licence : `licence`, `notices`, `attribution` ; outils : `outils`,
`registre`, `alias`, `ai-tool` ; sauvegarde : `sauvegarde`,
`manifest` ; effets/templates : `effect`, `templates` — motifs à
figer au gel, faux positifs tranchés par le coordinateur, pas par le
script). Le script génère les listes par motif et vérifie que
chaque document matchant un thème y figure : c'est ce contrôle qui
attrape les arrivés du type
`plan-corrections-approval-verifier.md` (orphelin approbation déjà
présent, omis par les exemples du plan). Preuve : diff membres par
thème vs renvois écrits = 0.

### 2.6 Renumérotation : contrôle et table de correspondance

Avant écriture, le script cherche dans le corpus les citations de
sections de l'index (`§9`–`§12`, « section N de l'index ») et les
classe : citations propres aux documents (cas général, reconfirmé
par la QA) vs citations de l'index. Toute citation de l'index
trouvée = signalée au coordinateur avant publication. L'en-tête du
nouvel index porte la correspondance : ex-§8 éclatée en §8 Plans /
§9 Prototypes, Sécurité 9→10, Licence 10→11, Sauvegarde 11→12,
ex-§12 supprimée. Preuve : sortie de la recherche jointe au rapport.

### 2.7 Jaccard figé

Méthode unique, écrite dans le plan : texte entier du fichier,
minuscules, tokens alphanumériques Unicode (`[^\W_]+`), shingles de
5 tokens consécutifs, Jaccard entre ensembles ; paire > 0,3 non
expliquée par une déclaration de remplacement = signalée au
coordinateur (plan §3 conservé). Références de contrôle : la paire
décisions v1/v2 doit ressortir à 0,387 et la suivante ≤ 0,082 sur
le corpus de la QA ; écart = méthode mal implémentée, pas nouveau
seuil. Le contrôle reste indicatif (surface), jamais une suppression.

## 3. Erreurs factuelles du plan (QA §2) — corrections exactes

**Propriétaire : auteur du plan / coordinateur.**

1. Plan §2, « `qa-` 18 » → **19** à l'instantané du plan (7 indexés
   + 12 orphelins, tous en `qa-`) ; ne pas recopier 19 comme cible :
   au gel, recompte daté (`qa-` = 25 à 16:15:21 CET).
2. Plan §4, « 525 occurrences, 14 cibles introuvables » : chiffre de
   l'audit à 81 fichiers, périmé. Soit recompte daté avec méthode
   nommée, soit retrait du chiffre. Recompte de cette tâche
   (16:15:21 CET, 108 fichiers, jetons entre backticks se terminant
   par `.md`) : **972 occurrences, 209 jetons uniques, 62 cibles
   uniques introuvables par nom de base** — méthode différente de
   celle de l'audit, donc non comparable à 525/14 ; la classification
   des introuvables reste un audit séparé, hors régénération.
3. Plan §4, « plus un faux positif » → **deux occurrences** du
   placeholder entre backticks (`audit-index-v2.md` et
   `plan-index-v3.md` lui-même ; ce plan de corrections évite de le
   citer pour ne pas en créer une troisième). Le parseur §2.4 les
   ignore par construction.
4. Plan §3, tableau v1/v2 : la déclaration de `plan-synthese-v3.md`
   est à sa **ligne 4**, pas ligne 5 (reconfirmé par lecture).

## 4. Ordre d'application et preuves de fermeture

1. **Édition du plan** (coordinateur/auteur, zone
   `plan-index-v3.md`) : §1.1–1.5, §2.1–2.7, §3 ci-dessus, en un
   passage. Aucune régénération avant cette édition relue.
2. **Script** `scripts/catalogue-index.py` écrit et testé à blanc
   sur le corpus courant (classification §2.1, parseur §2.4,
   manifeste §1.1, Jaccard §2.7 contre les valeurs de référence) —
   test à blanc = rapport seul, `INDEX.md` intact.
3. **Gel réel** : fin de vague annoncée, zones exclusives,
   manifestes identiques (§1.1), sauvegarde durable + restauration
   testée (§1.4), motifs thématiques figés (§2.5).
4. **Régénération + validation** sur fichier relu, critère unique
   §1.5 ; rapport, manifestes et sauvegarde dans
   `docs/catalogue-index/` (§1.2).
5. **Git** : commit atomique ou non-commit explicite (§1.3),
   décision du coordinateur, jamais d'index seul commité.

Fermeture par preuves, pas par relecture : manifestes joints,
sorties du script (classification 100 %, 0 lien cassé tableau et
renvois, dérive 0, thèmes exhaustifs, recherche renumérotation),
test de restauration, état git. Ce qui reste du plan d'origine —
sections proposées, affectations, marquages v1/v2, refus de
supprimer les « doublons » — est conservé tel quel (verdict QA).

## Non vérifié

- Contenu interne des documents : seuls noms, H1, liens, empreintes
  et compteurs ont été recompés ici, comme dans l'audit, le plan et
  la QA. Classification des 62 cibles de références en code
  introuvables (§3.2) : non faite, hors périmètre.
- Le script `scripts/catalogue-index.py` et le dossier
  `docs/catalogue-index/` n'existent pas encore : emplacements
  proposés à trancher par le coordinateur (§1.2), rien créé par
  cette tâche hors ce fichier.
- Fichiers créés après 16:15:55 CET (111 fichiers) : non comptés ;
  avec ce plan de corrections, le corpus passe à au moins 112
  fichiers, dont ce document à indexer en §8 au gel.
