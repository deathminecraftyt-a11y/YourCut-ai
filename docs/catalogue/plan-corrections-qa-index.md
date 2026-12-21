# Plan de corrections — QA du plan de corrections INDEX v3

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/plan-corrections-qa-index.md`. **`INDEX.md` non
  modifié, `plan-corrections-index-v3.md` non modifié,
  `plan-index-v3.md` non modifié, aucun commit.** Lectures :
  `qa-plan-corrections-index.md` (verdict : plan de corrections non
  exécutable tel quel, 8 corrections demandées au §4) et
  `plan-corrections-index-v3.md`, revérifiés contre `INDEX.md` et
  `plan-index-v3.md` en lecture seule. Méthode : skill
  `root-cause-debugger` — reproduction par recompte, hypothèses
  éliminées, cause racine (§0), correction chez le propriétaire,
  preuve de fermeture et test de non-régression pour chaque point.
- Recompte indépendant de cette tâche (script Python lecture seule,
  instantané **2026-12-21 16:20 CET**, la vague écrit toujours,
  aucun total ci-dessous n'est une cible) : 126 `.md` niveau
  supérieur, 54 indexés / 75 liens / 0 cassé, 71 orphelins hors
  `INDEX.md`, `qa-` 33, `plan-` 33, 0 doublon SHA-256, 0 H1 en
  double, aucun fichier sans H1, 40 H1 avec backticks. Corpus
  récursif : 126 `.md`, 152 `.json`, 2 `.py`, 0 fichier caché,
  4,0 Mo. Table de classement §2.1 du plan de corrections appliquée
  avec sa précédence : **125/125 documents classés, 0 en attente**
  (§1:2, §2:10, §3:2, §4:8, §5:6, §6:7, §7:33, §8:34, §9:18,
  §10:1, §11:1, §12:3). `git ls-files docs/catalogue` = 0,
  `docs/catalogue-index/` n'existe toujours pas, `scripts/` existe
  avec des `.py` (`qa-fond.py`, `release-notes.py`).

## 0. Cause racine (deuxième ordre)

Le plan de corrections avait juste sur la cause de premier ordre
(totaux périssables, gel qui prouve un comptage pas une identité,
artefacts sans domicile). La QA montre le défaut de deuxième ordre,
qui explique ses 8 corrections d'un bloc : **chaque preuve du plan
est plus étroite que l'affirmation qu'elle prétend fermer.**

1. Une valeur de référence Jaccard sans méthode ni instantané figés
   ne prouve pas la méthode — elle la contredit (§1).
2. Un diff « membres par motif vs renvois = 0 » prouve
   l'exhaustivité par motif, pas l'exhaustivité thématique (§3).
3. Un « critère unique » résumé de mémoire omet les preuves écrites
   ailleurs dans le même plan (§4).
4. Un gel qui s'arrête à l'écriture laisse ouverte la fenêtre
   écriture → commit, et une sauvegarde « hors VM » déléguée à une
   option qui peut ne pas exister ne ferme aucun risque (§5, §6).
5. Une section finale « générée » sans propriétaire pour ses
   parties manuelles sera écrasée ou figée à la première
   régénération (§3).

Hypothèses éliminées par le recompte : l'arithmétique et la table
de classement tiennent (125/125 ci-dessus, comme 117/117 dans la
QA) ; ce n'est ni le classement ni les sommes qui divergent, mais
le périmètre des contrôles. Règle de correction unique, à écrire en
tête du plan de corrections amendé : **toute affirmation de
fermeture nomme son contrôle, le périmètre exact de ce contrôle,
son propriétaire et son comportement en échec (abort) ; toute
preuve ajoutée dans le plan est ajoutée au critère §4 dans le même
passage d'édition.** Aucune correction ci-dessous ne recopie un
total plus récent : les chiffres datés servent de reproduction, pas
de cible.

## Vue d'ensemble

| # | Correction QA §4 | Propriétaire de l'édition | Ferme quand |
|---|---|---|---|
| 1 | Jaccard `\w+`, référence figée | Auteur du plan de corrections | §1 ci-dessous intégré, fixture verte |
| 2 | Réordonnancement §2/§8 seulement | Idem | §2 intégré, collation vérifiée par script |
| 3 | Motif `verif`, sémantique, exclusions, section finale | Idem + coordinateur (thèmes) | §3 intégré, diff thématique = 0 sur la formule complète |
| 4 | Critère complété, marquages v1/v2 contrôlés | Idem | §4 intégré, checklist = toutes les preuves |
| 5 | Hash ancien index, gel jusqu'au commit, temporaire même FS | Idem + coordinateur (gel) | §5 intégré, manifestes A–D au rapport |
| 6 | Destination hors VM obligatoire, portée restauration | Coordinateur (destination) | §6 intégré, hash relu hors VM |
| 7 | Renumérotation interne, contenu ex-§12 | Auteur du plan de corrections | §7 intégré, correspondance complète en en-tête |
| 8 | Zones, fixture, validation arbre, scan secrets | Coordinateur (zones, commit) | §9 intégré, export stagé validé |

Ordre d'application (§10) : amender d'abord
`plan-corrections-index-v3.md` selon ce plan, relire contre la
checklist QA §4, **puis seulement** éditer `plan-index-v3.md` en un
passage (étape §4.1 du plan de corrections). Éditer le plan
d'origine directement en laissant le plan de corrections faux
recréerait deux sources divergentes — sauf si le coordinateur
déclare explicitement le plan de corrections remplacé par ce
document, ce qui doit alors être écrit dans les deux fichiers par
leurs propriétaires.

## 1. Jaccard : figer `\w+`, référence = paire décisions seule

**Reproduction (confirmée au recompte).** Shingles de 5 tokens,
texte entier en minuscules : avec les tokens `[^\W_]+` écrits dans
le plan de corrections §2.7, la paire décisions v1/v2 ressort à
**0,384** et la suivante (`plan-corrections-bde.md` ↔
`qa-integration-bde.md`) à **0,086** ; avec `\w+` (underscore
conservé) : **0,387** et **0,082**, les valeurs de référence du
plan. Une implémentation fidèle du texte actuel échouerait donc son
propre contrôle de fermeture. La paire suivante est d'ailleurs
restée la même à 126 fichiers (0,082), mais rien ne le garantit :
sans instantané figé, « la suivante ≤ 0,082 » n'est pas un contrôle,
c'est un souvenir.

**Correction à écrire dans le plan de corrections §2.7 :**

- Tokens : `\w+` Unicode, texte entier, minuscules, shingles de
  5 tokens consécutifs, Jaccard entre ensembles, paires distinctes
  seulement. Préciser l'arrondi d'affichage (3 décimales) et la
  tolérance du contrôle (valeur arrondie égale à la référence).
- Référence de fermeture unique : la paire décisions v1/v2 à
  **0,387**. La « paire suivante » est retirée comme contrôle ;
  elle reste une observation datée. Si le coordinateur veut une
  deuxième référence, elle vit dans la fixture figée (§9), pas sur
  le corpus mouvant.
- Cas limites nommés : document de moins de 5 tokens = ensemble de
  shingles vide, Jaccard indéfini → signalé au coordinateur, jamais
  rendu silencieusement comme 0 ou 1. Seuil de signalement > 0,3
  inchangé, contrôle indicatif, jamais une suppression.
- Si les fichiers décisions changent avant le gel, la référence est
  recalculée et datée au gel ; un écart à corpus inchangé = méthode
  mal implémentée, pas nouveau seuil.

**Preuve / non-régression :** le test de fixture (§9) contient la
paire décisions (copie figée ou valeurs attendues avec hashes) et
un cas synthétique à underscore (`disponible_prouvee_ia` doit rester
un token) qui échoue avec `[^\W_]+` et passe avec `\w+` : c'est ce
cas qui empêche la régression de tokenisation de revenir.

## 2. Collation §2/§8 seulement, et deux formulations à restreindre

**Reproduction.** Collation du plan (casefold, départage ASCII)
appliquée aux 12 sections de l'index actuel : seules **§2 et §8**
ne sont pas triées ; §3 l'est déjà (`decisions-nlox-v2.md` avant
`decisions-nlox.md`, car `-` < `.` en ASCII). Le plan de
corrections §2.2 annonce un réordonnancement « §2, §3 (v2 avant
v1) et §8 » : §3 y est à tort, la QA d'origine ne citait que §2/§8.

**Corrections :**

- §2.2 : réordonnancement annoncé = §2 et §8 de l'index actuel
  seulement. Le diff attendu au coordinateur est corrigé en
  conséquence ; au gel, le script liste les sections effectivement
  réordonnées plutôt que de prédire.
- §0 du plan de corrections : restreindre « les règles de préfixe
  classent les arrivés sans ambiguïté » aux arrivés observés par la
  QA d'origine ; la règle d'origine était incomplète, c'est le P2
  que §2.1 corrige — la formulation actuelle contredit §2.1.
- §3.2 du plan de corrections (972 occurrences / 209 jetons / 62
  introuvables à 108 fichiers) : nommer la regex exacte des jetons
  entre backticks si le chiffre est conservé, sinon le retirer. Le
  chiffre est non reproductible après coup sans la regex ; la QA a
  confirmé la tendance (1 063 / 217 / 64 à 118 fichiers, famille de
  méthode voisine), pas le chiffre.

**Preuve :** script vérifie l'ordre de chaque section selon la
collation (déjà prévu) ; fixture avec la paire v2/v1 de §3 comme
cas « déjà trié, ne pas réordonner ».

## 3. Renvois thématiques : motifs, formule complète, section finale

**Reproduction.** Motifs approbation du plan de corrections §2.5
(`approbation`, `approval`, `jti`, `auth`, `consentement`) : 8
fichiers matchés au recompte, mais ni `plan-lot-a1-verificateur.md`
(cité comme renvoi approbation par le plan d'origine §3) ni
`qa-plan-corrections-verifier.md`. Le motif `verif` matche 6
fichiers, dont 3 nouveaux pour le thème :
`plan-lot-a1-verificateur.md`, `qa-plan-corrections-verifier.md`,
`plan-corrections-qa-verifier.md` (arrivé depuis la QA). Même trou
en français : `effect` ne couvre pas un futur `effet-*`.

**Corrections à écrire dans §2.5 :**

- **Motifs** : approbation += `verif` ; effets/templates += `effet` ;
  **nouveau thème sécurité** (6e thème, aujourd'hui seulement un
  avertissement manuel « sécurité éclatée ») : motifs `securite`,
  `security`, plus inclusions explicites ci-dessous.
- **Sémantique de matching, écrite** : sous-chaîne du nom de
  fichier, après casefold et suppression des diacritiques (NFKD)
  du nom et des motifs — `securite` matche donc aussi un nom
  accentué. Sous-chaîne et pas token : c'est ce qui fait matcher
  `verificateur` et `verifier` par le même motif `verif`.
- **Formule complète, encodée dans le script et déclarée dans le
  plan** : renvois d'un thème = (matchs par motif ∪ inclusions
  explicites) − exclusions explicites. Inclusions et exclusions
  sont des listes fermées, chaque entrée avec sa raison, validées
  par le coordinateur au gel. Exemples d'inclusions sécurité,
  repris de l'avertissement actuel de l'index : `g0-baseline.md`,
  `p0-deux-chemins-mcp.md`, `p0-mlt-processus.md` (aucun motif ne
  les attrape ; `integration-g-securite.md` est attrapé par motif).
  Un faux positif « tranché par le coordinateur » devient une
  exclusion encodée : sans elle, le diff ne peut pas valoir 0, et
  c'est voulu.
- **Portée du contrôle, écrite noir sur blanc** : le diff = 0
  prouve l'exhaustivité par motif + listes, pas l'exhaustivité
  thématique. Un document thématique sans motif ni inclusion ne
  sera pas attrapé par ce contrôle. Mitigation au gel, en alerte
  seulement : le script liste aussi les documents dont le **H1**
  contient un mot de thème sans que le nom matche ; le coordinateur
  dispose chaque alerte (inclusion ou exclusion motivée) avant le
  gel. L'alerte H1 n'est pas une preuve, elle empêche l'oubli
  silencieux du type `plan-lot-a1-verificateur.md`.
- **Preuve** : diff renvois écrits vs formule = 0 par thème, et le
  rapport liste séparément matchs, inclusions, exclusions et
  alertes H1 disposées — une exclusion ne doit pas pouvoir cacher
  un document sans laisser de trace.

**Section finale : généré vs manuel, propriétaires nommés.** La
section « Doublons et documents périmés » actuelle mélange renvois
thématiques et avertissements non thématiques (noms trompeurs
50/150 agents, instantanés périmés, chevauchements QA, plans vs
prototypes complémentaires, marquages v1/v2, faux amis). Le plan ne
dit ni qui les écrit ni comment ils survivent à la génération.
Correction : la section finale est rendue par le script depuis un
**gabarit versionné hors corpus** (recommandé :
`docs/catalogue-index/section-finale.md`, propriétaire
coordinateur, zone §9) contenant les avertissements manuels et des
emplacements pour les listes générées (6 thèmes, marquages v1/v2
§4, constat « aucun doublon exact » avec le total gelé). Règles :
on n'édite jamais la section finale dans `INDEX.md` à la main, on
édite le gabarit ; les liens du gabarit sont validés comme les
autres renvois — si un fichier cité disparaît, la validation échoue
et le gabarit doit être mis à jour avant régénération, pas après.

## 4. Critère d'acceptation : checklist exhaustive, pas résumé

**Reproduction.** Le « critère unique » du plan de corrections §1.5
omet l'ordre de collation (§2.2), la classification 100 % (§2.1),
la renumérotation (§2.6), Jaccard (§2.7), la sauvegarde testée
(§1.4), l'état git (§1.3) et le total/date d'en-tête ; « marquages
v1/v2 présents » n'a aucun contrôle spécifié. Un critère unique qui
ne liste pas tout recrée la contradiction qu'il devait fermer.

**Correction :** remplacer §1.5 par la checklist ci-dessous, seul
texte qui fait foi. Tout écart = abort + restauration (§6) + cause
rapportée ; aucun écart « annoncé mais accepté ». Toute preuve
ajoutée ailleurs dans le plan est ajoutée ici dans le même passage
(règle §0). Dans le tableau, les références § renvoient aux
sections du présent plan, sauf mention explicite du plan de
corrections ou du plan d'origine.

| # | Contrôle | Source dans le plan |
|---|---|---|
| 1 | Manifestes identiques A = B = C (= D si commit), hors `INDEX.md` | §5 |
| 2 | Hash de l'ancien index revérifié juste avant écrasement | §5 |
| 3 | Classification 100 %, 0 nom en attente | §2.1, §8 |
| 4 | 0 lien cassé, tableau et renvois comptés séparément | §2.4, §8 |
| 5 | 0 orphelin, 0 ligne de tableau en double | §1.5 d'origine |
| 6 | Sommes de sections exactes, compteurs de titres exacts | idem |
| 7 | Total et date d'en-tête = manifeste gelé | §2 ci-dessus |
| 8 | Ordre de collation vérifié dans chaque section | §2.2 |
| 9 | Dérive H1/lignes 0 sur relecture du fichier écrit | §2.3 |
| 10 | Renvois thématiques : diff formule complète = 0, alertes H1 disposées | §3 |
| 11 | Marquages v1/v2 présents (contrôle ci-dessous) | §3 du plan d'origine |
| 12 | Recherche de citations de sections jointe, renvois internes renumérotés | §7 |
| 13 | Jaccard : référence décisions conforme, paires > 0,3 expliquées ou signalées | §1 |
| 14 | Sauvegarde durable + copie hors VM hash relu + restauration testée | §6 |
| 15 | Artefacts aux domiciles cités, aucun né dans `docs/catalogue/` | §9 |
| 16 | État git : commit atomique validé sur arbre exporté + scan secrets, ou non-commit explicite | §5, §9 |

**Contrôle des marquages v1/v2, spécifié :** les paires sont des
données structurées du gabarit (§3) — ancien nom, nouveau nom,
étiquette (« remplacé / historique », ou « ne pas marquer périmée »
pour la future v3 de synthèse). Le script vérifie que les deux
fichiers de chaque paire existent dans le corpus gelé, rend les
marquages dans la section finale, puis contrôle sur le fichier
relu que chaque paire y figure avec son étiquette exacte. Un
marquage dont un fichier a disparu = abort signalé, pas suppression
silencieuse du marquage.

## 5. Gel tenu jusqu'au commit, hash de l'ancien index, temporaire

**Reproduction.** Dans le plan de corrections §1.1, `INDEX.md` est
hors manifeste (hash noté à part, jamais revérifié) et le gel
s'arrête après écriture : un tiers modifiant l'index pendant la
régénération, ou un fichier arrivant entre le manifeste
d'après-écriture et le commit atomique §1.3, passerait inaperçu —
la « validation des liens sur l'arbre à committer » attrape les
liens cassés, pas les orphelins.

**Corrections à écrire dans §1.1/§1.3 :**

- **Quatre manifestes** : A et B à ≥ 60 s d'intervalle, identiques
  ligne à ligne ; C après écriture du nouvel index ; **D au moment
  du staging du commit**, si commit il y a. Le gel (aucun agent
  n'écrit dans `docs/catalogue/`) tient de A jusqu'au commit
  effectué, ou jusqu'à la décision de non-commit enregistrée avec
  date et hash du nouvel index. Après un non-commit, les arrivés
  sont les orphelins assumés de la vague suivante, l'index restant
  daté de son instantané.
- **Hash de l'ancien `INDEX.md`** noté au manifeste A et **revérifié
  immédiatement avant le renommage** qui l'écrase ; écart = abort,
  restauration, re-gel complet.
- **Arrivé entre C et le commit** : pas de commit d'un index périmé
  avec un corpus plus récent. Deux issues seulement : abort du
  commit (retour au gel, régénération) ou décision de non-commit
  explicite. Jamais de retouche manuelle de rattrapage.
- **Fichier temporaire sur le même système de fichiers** que
  `docs/catalogue/`, pour un renommage réellement atomique :
  recommandé dans `docs/catalogue/` même, avec un nom non-`.md`
  (ex. `.INDEX.tmp-<pid>`) pour rester hors manifeste et hors
  classement, supprimé en cas d'abort comme en cas de succès, et
  vérifié absent avant tout commit (le périmètre récursif §9 le
  committerait sinon).
- **Preuve** : manifestes A–D et les deux hash d'index (ancien,
  nouveau) joints au rapport ; diff vide hors `INDEX.md` à chaque
  étape.

## 6. Sauvegarde hors VM obligatoire dans les deux options

**Reproduction.** Plan de corrections §1.4 : « copie hors VM par le
coordinateur (commit §1.3 ou sauvegarde existante du catalogue) ».
Si le coordinateur choisit le non-commit §1.3(b) et que la
sauvegarde existante ne couvre pas un dossier non suivi par git, il
n'y a aucune copie hors VM — le risque même que §1.4 devait fermer.
De plus, le commit §1.3 contient le **nouvel** index : il ne peut
pas servir de sauvegarde de l'ancien avant écrasement.

**Corrections à écrire dans §1.4 :**

- **Destination hors VM nommée avant le gel, obligatoire dans les
  deux options** (commit et non-commit), choisie par le
  coordinateur : par exemple copie poussée sur une branche dédiée,
  stockage externe, ou sauvegarde existante **vérifiée** — vérifiée
  veut dire : lister le contenu de l'archive, en extraire
  `INDEX.md`, comparer son SHA-256 à celui en place. Une sauvegarde
  supposée couvrir le catalogue ne compte pas.
- **Hash relu là-bas** : la preuve est le SHA-256 relu depuis la
  destination hors VM, égal à celui de l'index en place, joint au
  rapport. Sans destination nommée et hash relu, l'écrasement est
  interdit et le gel est reporté — ce n'est pas une option.
- **Portée du test de restauration, dite ou étendue** : le test
  actuel (copie vers un fichier de test + diff) prouve l'intégrité
  de la copie, pas la restauration réelle. Recommandé : chemin
  complet sur une copie du corpus hors `docs/catalogue/` —
  écraser l'index de la copie par un leurre, restaurer par
  renommage depuis la sauvegarde, vérifier hash, permissions et
  validation des liens sur l'index restauré, puis nettoyer. Si le
  coordinateur garde le test d'intégrité seul, le plan doit écrire
  que la restauration réelle n'est pas prouvée.

## 7. Renumérotation : renvois internes et contenu de l'ex-§12

**Reproduction.** Les renvois internes de l'index actuel citent
l'ancienne numérotation : licence « (§10) », sécurité « (§9) »,
checkpoints « (§2) », `p1-licence.md` « (§5) »,
`plan-licence-suite.md` « (§8) », `integration-g-securite.md`
« (§6) », P0 « (§4) ». La recherche §2.6 du plan de corrections
vise le corpus, pas ces renvois ; et la correspondance d'en-tête
« ex-§12 supprimée » ne dit pas où va son contenu.

**Corrections à écrire dans §2.6 :**

- **Correspondance complète en en-tête du nouvel index** :
  §1→§1, §2→§2, §3→§3, §4→§4, §5→§5, §6→§6, §7→§7,
  ex-§8 éclatée en §8 Plans / §9 Prototypes, Sécurité §9→§10,
  Licence §10→§11, Sauvegarde §11→§12, **ex-§12 supprimée, son
  contenu `g1-processus-prototype.md` classé en §9** par la règle
  suffixe `-prototype` (avec son marquage v1 historique, §4).
- **Renvois internes rendus par le gabarit** (§3) avec la nouvelle
  numérotation : licence éclatée cite (§5), (§8), (§11) ; sécurité
  éclatée cite (§10), (§6), (§4) ; instantanés périmés cite (§2).
  Contrôle : le script cherche dans la section finale les anciennes
  citations devenues fausses (« (§9) » pour la sécurité, « (§10) »
  pour la licence) et échoue si elles subsistent.
- **Recherche corpus conservée** (§2.6 d'origine) : citations de
  sections classées propres aux documents vs citations de l'index,
  toute citation de l'index signalée au coordinateur avant
  publication, sortie jointe au rapport (checklist §4, point 12).

## 8. Hybrides, qualification de la table, parseur et H1 : cas limites

**Hybrides restants, conséquences à écrire dans §2.1.** La
précédence envoie tout hybride préfixe + `-prototype` dans sa
section de préfixe, pas en §9 : vérifié par cas synthétiques,
`sauvegarde-*-prototype` → §12, `checkpoint-*-prototype` → §2,
`decisions-*-prototype` → §3, et de même `synthese-`,
`integration-`, `p0-`/`p1-`, `g0-` avant le suffixe. Seuls `qa-` et
`plan-` étaient explicités ; la règle générale « type avant
prototype » doit être écrite comme voulue, ou la précédence changée
par décision du coordinateur — pas découverte à l'exécution.

**Qualification de « table complète ».** La table est complète pour
le corpus du moment (125/125 au recompte, 117/117 dans la QA), pas
pour des arrivés plausibles : `g1-*` hors prototype,
`attribution-*`, `manifest-*`, `registre-*`, `notices-*` hors
prototype tombent aujourd'hui en abort (vérifié par cas
synthétiques). C'est défendable — fail-closed — à condition de
l'écrire : tout nom non classé = abort du gel jusqu'à décision du
coordinateur ajoutée à la table ou aux exceptions fermées. On
n'ajoute pas de règles préventives pour ces familles sans décision.

**Parseur §2.4, détections spécifiées.** « Interdits, signalés en
erreur » doit nommer la méthode, testée en fixture (§9) :

- Spans de code à double backtick retirés avant les spans simples
  (présents dans le plan d'origine) ; le placeholder cité entre
  backticks dans l'audit et le plan d'origine — toujours exactement
  2 occurrences, ce document évite de le citer — disparaît alors
  sans cas spécial.
- Après retrait du code : cibles en chevrons, définitions de
  référence, images, ancres, liens externes détectés par motifs
  nommés dans le script ; toute occurrence = erreur listée avec
  numéro de ligne, pas d'interprétation inventée.
- **Distinction tableau/renvois par les titres de section**, pas
  seulement par le préfixe `| [` : lignes de tableau = lignes de
  lien dans les sections numérotées 1–12 ; tout lien de la section
  finale = renvoi, même si un marquage v1/v2 y est rendu en tableau.

**Extraction H1 §2.3, cas limites tranchés** (aucun ne survient dans
le corpus actuel : 0 sans H1, 0 H1 en double au recompte, QA : 0
`\|`, 0 lien, 0 backtick déséquilibré) : aucun H1 ATX hors
frontmatter et blocs clôturés = abort ; H1 multiples = abort listé ;
titre setext non compté comme H1 (donc abort si c'est le seul) ;
commentaires HTML avant le H1 ignorés ; backtick déséquilibré dans
le H1 = abort ; `\|` déjà échappé dans le H1 = abort signalé (pas
de double échappement deviné) ; lien dans le H1 = abort (déjà
prévu). Chaque cas a un fichier de fixture (§9).

## 9. Artefacts, zones exclusives, fixture, commit atomique

**Nommage et rétention des artefacts §1.2.** « Noms datés » sans
format = collision si deux régénérations le même jour. Correction :
horodatage à la seconde + début de hash, par exemple
`INDEX-avant-v3-20261221-162027CET-<sha8>.md`, même schéma pour
manifestes et rapports ; le rapport du test à blanc a un domicile
nommé dans `docs/catalogue-index/` comme les autres. Rétention :
sauvegarde et manifestes conservés au moins jusqu'à validation de
la régénération suivante ; suppression par le coordinateur
seulement, jamais automatique.

**Zones exclusives à attribuer dans §4 du plan de corrections**
(dans une vague multi-agents, une zone non attribuée est le risque
de collision que le reste du plan combat) :

| Zone | Propriétaire | Quand |
|---|---|---|
| `plan-corrections-index-v3.md` (amendement §1–9 ici) | Auteur du plan / coordinateur | Avant tout le reste |
| `plan-index-v3.md` (édition en un passage) | Idem | Après relecture de l'amendement |
| `scripts/catalogue-index.py` + fixture | Régénérateur | Test à blanc, puis gel |
| `docs/catalogue-index/` (gabarit, rapports, manifestes, sauvegarde locale) | Coordinateur (gabarit) / régénérateur (sorties) | Gel |
| Destination hors VM de la sauvegarde | Coordinateur | Avant écrasement |
| `docs/catalogue/INDEX.md` | Régénérateur seul | Au gel uniquement |
| Commit | Coordinateur seul | Après manifeste D |

**Fixture figée pour le test à blanc.** Tester classification,
parseur, H1 et Jaccard sur le corpus courant pendant la vague peut
échouer par arrivées, pas par bug. Correction : instantané-fixture
hors corpus (recommandé `docs/catalogue-index/fixture/`, jamais
dans `docs/catalogue/` où ses `.md` deviendraient orphelins) —
fichiers synthétiques couvrant hybrides (§8), placeholder et spans
de code, H1 avec backticks et `|`, cas limites H1, paire Jaccard à
underscore (§1), motifs `verif`/`effet`, collation v2 avant v1
(§2), renvois en tableau dans la section finale — avec sorties
attendues versionnées. Le test à blanc sur corpus courant devient
informatif (rapport seul) ; **la fixture verte est le prérequis du
gel**, pas l'inverse.

**Commit atomique §1.3 : méthode, périmètre, secrets.** Au recompte,
le périmètre récursif vaut 280 fichiers (126 `.md`, 152 `.json`,
2 `.py`, 0 caché, 4,0 Mo) : committer cela est une décision plus
large que l'index. Corrections :

- **Validation sur l'arbre à committer, méthode nommée** : stager
  exactement les chemins du périmètre, exporter l'arbre stagé vers
  un dossier temporaire (par exemple `git checkout-index` avec
  préfixe), lancer le validateur sur l'`INDEX.md` exporté contre le
  corpus exporté (liens, orphelins, classification), après le
  manifeste D (§5). Valider l'arbre de travail ne prouve rien sur
  l'arbre commité.
- **Scan de secrets avant commit** : noms suspects (fichiers
  cachés, `.env*`, clés), motifs de secrets dans le contenu stagé,
  fichiers binaires ou anormalement gros listés. Aucun fichier caché
  aujourd'hui, mais le contenu n'a jamais été scanné. Tout hit =
  abort du commit, décision du coordinateur ; le régénérateur ne
  rédige ni ne supprime rien dans les documents du corpus sans leur
  propriétaire.
- **Accord explicite du coordinateur sur le périmètre**, avec
  compteurs et taille datés au gel (pas repris d'un instantané
  antérieur), avant le staging. L'étape §4.5 du plan de corrections
  ne doit plus supposer ce périmètre tranché.

## 10. Ordre d'application et preuves de fermeture

1. **Amendement du plan de corrections** par son propriétaire
   (zone §9) : §1–9 ci-dessus intégrés à
   `plan-corrections-index-v3.md`, en un passage, puis relecture
   contre la checklist QA §4 (8 points) et la checklist §4 ici.
2. **Édition de `plan-index-v3.md`** en un passage, incorporant le
   plan de corrections amendé. Aucune régénération avant cette
   édition relue.
3. **Script + fixture** écrits et verts (§9) ; test à blanc sur
   corpus courant à titre informatif, `INDEX.md` intact.
4. **Préparation du gel** : zones annoncées, thèmes/inclusions/
   exclusions figés, alertes H1 disposées, destination hors VM
   nommée, gabarit de section finale relu.
5. **Gel réel** : manifestes A = B, sauvegarde durable + hash relu
   hors VM + restauration testée, génération en temporaire même FS,
   hash ancien index revérifié, renommage, manifeste C, validation
   sur fichier relu contre la checklist §4 complète.
6. **Git** : manifeste D, staging du périmètre approuvé, validation
   sur arbre exporté, scan secrets, commit atomique par le
   coordinateur — ou non-commit explicite enregistré (§5). Jamais
   d'index seul commité, jamais d'état intermédiaire silencieux.

Fermeture par preuves, pas par relecture : fixture verte, manifestes
A–D, hash relu hors VM, sorties du script (classification, liens
tableau/renvois, collation, thèmes formule complète, renumérotation,
Jaccard), test de restauration, validation de l'arbre exporté, scan
secrets, état git. Ce qui tenait dans le plan de corrections —
cause racine de premier ordre, gel-manifeste à abort strict,
domicile hors corpus, interdiction de l'index seul commité, table
§2.1, parseur et extraction H1 dans leur principe, ordre §4 — est
conservé tel quel (verdict QA). La régénération, elle, attend
toujours le gel réel : à 16:20 CET, la vague écrivait encore
(126 fichiers, et ce document portera le corpus à au moins 127,
à indexer en §8 au gel).

## Non vérifié

- Contenu interne des documents : seuls noms, H1, liens, empreintes
  et compteurs ont été recompés, comme dans l'audit, le plan, les
  QA et le plan de corrections. Scan de secrets du corpus : non
  fait (noms et extensions seulement) — c'est le point §9, à faire
  avant tout commit.
- Alertes H1 thématiques (§3) : mécanisme proposé, non exécuté sur
  le corpus actuel ; le nombre d'alertes à disposer au gel est
  inconnu.
- Destination hors VM (§6) et gabarit de section finale (§3) :
  emplacements recommandés, non créés par cette tâche ; le choix
  revient au coordinateur.
- Fichiers créés après 16:20 CET : non comptés.
