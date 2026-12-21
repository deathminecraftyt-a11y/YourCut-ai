# QA critique — `plan-corrections-index-v3.md` (critic-loop, lecture seule)

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/qa-plan-corrections-index.md`. **`INDEX.md` non
  modifié, `plan-index-v3.md` non modifié, aucun commit.** Lectures :
  `plan-corrections-index-v3.md`, `qa-plan-index-v3.md`,
  `plan-index-v3.md`, `INDEX.md` (lecture seule). Recompte par script
  Python en lecture seule sur `docs/catalogue/*.md` (niveau
  supérieur).
- Verdict : **le plan de corrections ferme l'essentiel des P1/P2 de
  la QA précédente (gel-manifeste, domicile des artefacts, git
  atomique, sauvegarde, table de classement), mais il n'est pas
  exécutable tel quel** : sa méthode Jaccard figée ne reproduit pas
  ses propres valeurs de référence, son exhaustivité thématique par
  motifs laisse passer des documents d'approbation connus, et son
  « critère d'acceptation unique » omet plusieurs de ses propres
  preuves P2. Corrections au §4 avant l'édition de
  `plan-index-v3.md` (§4.1 du plan de corrections).

## 1. Recompte indépendant

Instantané de cette QA : **2026-12-21 16:17:46 CET** (118 `.md`
niveau supérieur ; déjà 122 à 16:18:34 CET, la vague écrit
toujours — aucun total ci-dessous n'est une cible).

| Compteur | Plan de corrections (16:15:21 CET) | Recompte QA 16:17:46 CET |
|---|---:|---:|
| `.md` niveau supérieur | 108 | **118** |
| Indexés / liens / cassés | 54 / 75 / 0 | **54 / 75 / 0** |
| Orphelins (hors `INDEX.md`) | 53 | **63** |
| `qa-` / `plan-` | 25 / 24 | **29 / 30** |
| Doublons SHA-256 / H1 | 0 / 0 | **0 / 0**, aucun fichier sans H1 |
| H1 contenant des backticks | 29 | **34** (0 avec `\|`, 0 avec lien, 0 backtick déséquilibré) |

Confirmations point par point :

- **Arithmétique d'en-tête juste** : 108 = 54 indexés + 53
  orphelins + `INDEX.md` ; la croissance 108 → 111 → 118 → 122
  confirme la cause racine §0 (totaux périssables, pas constantes).
- **Table §2.1 complète sur le corpus réel** : appliquée avec sa
  précédence aux 118 fichiers, elle classe 117/117 documents hors
  `INDEX.md`, 0 nom en attente (§1:2, §2:10, §3:2, §4:8, §5:6,
  §6:7, §7:29, §8:30, §9:18, §10:1, §11:1, §12:3). Les hybrides
  présents (`qa-plan-*`, 13 fichiers) tombent en §7 comme annoncé.
- **Placeholder §3.3** : toujours exactement 2 occurrences
  (`audit-index-v2.md`, `plan-index-v3.md`) — cette QA évite de le
  citer pour ne pas en créer une troisième.
- **§3.4** : la déclaration de `plan-synthese-v3.md` est bien à sa
  ligne 4. **§3.1** (`qa-` 19 à l'instantané du plan) cohérent avec
  la QA précédente.
- **Git §1.3** : `git ls-files docs/catalogue` = 0,
  `?? docs/catalogue/`, non ignoré. Corpus récursif à 16:17:46 CET :
  118 `.md`, 152 `.json`, 2 `.py`, aucun fichier caché — le commit
  atomique récursif décrit bien ce périmètre.
- **Domiciles §1.2** : `scripts/` existe déjà et contient des `.py`
  (`qa-fond.py`, `release-notes.py`) : `scripts/catalogue-index.py`
  y est plausible. `docs/catalogue-index/` n'existe pas encore,
  comme le plan le dit en « Non vérifié ».

## 2. Erreurs factuelles du plan de corrections

1. **Jaccard §2.7 : la méthode figée ne reproduit pas les valeurs
   de référence.** Avec les tokens `[^\W_]+` écrits dans le plan,
   la paire décisions v1/v2 ressort à **0,384** et la suivante
   (`plan-corrections-bde.md` ↔ `qa-integration-bde.md`) à
   **0,086** — pas 0,387 / ≤ 0,082. C'est `\w+` (underscore
   conservé dans les tokens) qui donne 0,387 / 0,082. Le contrôle
   de fermeture du plan (« écart = méthode mal implémentée »)
   échouerait donc sur une implémentation fidèle de son propre
   texte. De plus, « la suivante ≤ 0,082 sur le corpus de la QA »
   n'est pas reproductible sans instantané figé : le corpus a
   grandi depuis, la paire suivante peut changer. Figer `\w+`,
   et soit geler l'instantané de contrôle (hashes), soit ne garder
   que la paire décisions comme référence.
2. **Collation §2.2 : la §3 actuelle est alphabétique.** Le plan
   annonce un réordonnancement en « §2, §3 (v2 avant v1) et §8 ».
   Recompte avec sa propre collation (casefold, départage ASCII) :
   §2 et §8 ne sont pas triées, mais §3 l'est —
   `decisions-nlox-v2.md` avant `decisions-nlox.md` est l'ordre
   alphabétique (`-` < `.`). La QA précédente ne citait que §2 et
   §8 ; le plan de corrections a ajouté §3 à tort. Le diff annoncé
   au coordinateur doit être corrigé en conséquence.
3. **Cause racine §0 sur-généralisée** : « les règles de préfixe
   classent les arrivés sans ambiguïté » ne valait, dans la QA
   précédente, que pour les 8 arrivés observés ; la règle d'origine
   était incomplète (c'est le P2 que §2.1 corrige). Formulation à
   restreindre pour ne pas contredire §2.1.

Non vérifiable rétrospectivement : le recompte §3.2 (972
occurrences / 209 jetons / 62 introuvables à 108 fichiers) ; à 118
fichiers la même famille de méthode donne 1 063 / 217 / 64, tendance
cohérente, mais la regex exacte des jetons entre backticks n'est pas
écrite dans le plan — à nommer si le chiffre est conservé.

## 3. Failles de conception (critic-loop)

### P1 — à corriger avant l'édition du plan

- **Exhaustivité thématique §2.5 trouée.** Les motifs approbation
  (`approbation`, `approval`, `jti`, `auth`, `consentement`) ne
  matchent ni `plan-lot-a1-verificateur.md` (pourtant cité comme
  renvoi approbation par le plan d'origine §3) ni
  `qa-plan-corrections-verifier.md`. Le diff « membres par thème vs
  renvois = 0 » prouve l'exhaustivité par motif, pas
  l'exhaustivité thématique — exactement l'oubli que §2.5 prétend
  attraper. Ajouter `verif` aux motifs (ou une liste d'inclusions
  explicites), et écrire que le contrôle reste par motif : un
  document thématique sans motif dans le nom ne sera pas attrapé.
- **« Critère d'acceptation unique » §1.5 incomplet.** Il omet
  plusieurs preuves que le plan exige ailleurs : ordre de collation
  (§2.2), classification 100 % (§2.1), correspondance de
  renumérotation (§2.6), Jaccard (§2.7), sauvegarde testée (§1.4),
  état git (§1.3), total/date d'en-tête. Et « marquages v1/v2
  présents » n'a pas de contrôle spécifié (grep de noms ? étiquette
  « historique » ?). Un critère unique qui ne liste pas tout
  recrée la contradiction qu'il devait fermer : le compléter ou
  renommer en critère principal + preuves annexes obligatoires.
- **Gel §1.1 : la fenêtre après écriture n'est pas fermée.**
  `INDEX.md` est hors manifeste (hash noté à part, jamais revérifié
  avant écrasement : une modification de l'index par un tiers
  pendant la régénération passerait inaperçue). Surtout, un fichier
  arrivant entre le manifeste d'après-écriture et le commit
  atomique §1.3 serait commité sans être indexé : la « validation
  des liens sur l'arbre à committer » attrape les liens cassés, pas
  les orphelins. Le gel doit tenir jusqu'au commit (ou jusqu'à la
  décision de non-commit), avec re-manifeste au moment du commit.
- **Sauvegarde hors VM §1.4 circulaire en option (b).** « Copie hors
  VM par le coordinateur (commit §1.3 ou sauvegarde existante du
  catalogue) » : si le coordinateur choisit le non-commit §1.3(b)
  et que la sauvegarde existante ne couvre pas un dossier non suivi
  par git, il n'y a aucune copie hors VM — le risque même que §1.4
  devait fermer. Nommer une destination hors VM obligatoire dans
  les deux options, avec hash revérifié là-bas. Le test de
  restauration décrit (copie vers un fichier de test + diff) prouve
  l'intégrité de la copie, pas la restauration réelle (renommage
  sur `INDEX.md`, permissions, liens après retour) : le dire ou
  tester le chemin complet sur une copie du corpus.

### P2 — ambiguïtés qui produiront des écarts d'exécution

- **Section finale : le généré et le manuel se recouvrent.** §2.5
  rend les renvois thématiques générés, mais la section finale
  actuelle contient aussi des avertissements non thématiques
  (noms trompeurs 50/150 agents, instantanés périmés, doublons,
  marquages v1/v2, thème sécurité éclatée — absent des 5 thèmes de
  §2.5). Le plan ne dit pas qui écrit ces parties ni comment elles
  survivent à la génération. Même trou §2.6 : la recherche de
  citations vise le corpus, mais les renvois internes de l'index
  actuel citent « (§10) » licence et « (§9) » sécurité — à
  renuméroter en §11/§10 dans le nouvel index, ce qu'aucune étape
  ne nomme. Et la correspondance d'en-tête « ex-§12 supprimée »
  doit dire où va son contenu (`g1-processus-prototype.md` → §9).
- **Motifs §2.5 : sémantique non spécifiée.** Sous-chaîne ou token ?
  Casse, accents (`effet` français non couvert par `effect`) ?
  Faux positifs « tranchés par le coordinateur » : si le
  coordinateur exclut un match, le diff membres/renvois ne peut
  plus valoir 0 sauf liste d'exclusions encodée dans le script ou
  le plan — non prévue.
- **Hybrides §2.1 restants.** La précédence envoie
  `sauvegarde-*-prototype`, `checkpoint-*-prototype`,
  `decisions-*-prototype` etc. dans leur section de préfixe, pas en
  §9 Prototypes ; seuls `qa-`/`plan-` sont explicités. Voulu ou
  non, à écrire. La table est complète pour le corpus actuel
  (prouvé §1) mais pas pour des arrivés plausibles (`g1-` hors
  prototype, `attribution-*`, `manifest-*`, `registre-*`,
  `notices-*` hors prototype) : ils tombent en abort, ce qui est
  défendable, mais « table complète » doit être qualifiée.
- **Parseur §2.4 / H1 §2.3 : cas limites non tranchés.** Spans de
  code à double backtick (présents dans le plan d'origine), cibles
  en chevrons, définitions de référence : « interdits, signalés en
  erreur » sans méthode de détection. Distinction tableau/renvois
  par préfixe `| [` : si les marquages v1/v2 de la section finale
  sont rendus en tableau, ils seront comptés comme lignes de
  tableau — délimiter par les titres de section, pas seulement par
  le préfixe. H1 : aucun H1, H1 multiples, titre setext, commentaire
  HTML, backtick déséquilibré, `\|` déjà échappé : aucun cas ne
  survient dans le corpus actuel (vérifié), mais le comportement
  (abort ?) n'est pas écrit.
- **Artefacts §1.2 : nommage et zones.** « Noms datés » sans format :
  collision si deux régénérations le même jour, rétention non dite,
  rapport du test à blanc §4.2 sans domicile nommé. Le script, le
  dossier `docs/catalogue-index/` et l'édition de
  `plan-index-v3.md` n'ont pas de zone exclusive attribuée dans
  §4 — dans une vague multi-agents, c'est le risque de collision
  que le reste du plan combat. Le fichier temporaire de génération
  §1.1 doit être sur le même système de fichiers que
  `docs/catalogue/` pour un renommage réellement atomique, avec
  nom et nettoyage en cas d'abort.
- **Test à blanc §4.2 sur corpus mouvant.** Classification et
  Jaccard testés sur le corpus courant pendant la vague peuvent
  échouer par arrivées, pas par bug. Prévoir un instantané-fixture
  (copie figée + sorties attendues) pour le test du script, le gel
  réel restant l'étape §4.3.
- **Commit atomique §1.3 : méthode et périmètre.** « Validation des
  liens sur l'arbre à committer » sans méthode (export de l'arbre
  stagé ? worktree temporaire ?). Committer 272 fichiers dont 152
  JSON est une décision plus large que l'index : le plan ne prévoit
  ni scan de secrets du corpus avant commit (aucun fichier caché
  aujourd'hui, contenu non scanné), ni l'accord explicite du
  coordinateur sur ce périmètre — §4.5 le suppose tranché.

## 4. Corrections demandées au plan de corrections

1. §2.7 : tokens `\w+` (underscore conservé) ; référence Jaccard
   limitée à la paire décisions ou instantané de contrôle figé.
2. §2.2 : réordonnancement §2 et §8 seulement (§3 déjà triée).
3. §2.5 : motif `verif` (ou inclusions explicites) côté
   approbation ; sémantique de matching et liste d'exclusions
   encodée ; sort des avertissements non thématiques et du thème
   sécurité dans la section finale.
4. §1.5 : critère complété avec toutes les preuves P2/§1.3/§1.4 et
   contrôle spécifié des marquages v1/v2.
5. §1.1/§1.3 : hash de l'ancien index revérifié avant écrasement ;
   gel tenu jusqu'au commit avec re-manifeste (orphelins, pas
   seulement liens) ; temporaire même système de fichiers.
6. §1.4 : destination hors VM nommée et obligatoire aussi en
   option non-commit, hash revérifié ; portée exacte du test de
   restauration.
7. §2.6 : renumérotation des renvois internes de l'index et
   destination du contenu ex-§12 dans la correspondance.
8. §4 : zones exclusives pour script, `docs/catalogue-index/` et
   édition du plan ; fixture figée pour le test à blanc ; méthode
   de validation de l'arbre à committer et scan de secrets avant
   commit atomique.

Le reste tient : cause racine, gel-manifeste avec abort strict,
domicile hors corpus, interdiction de l'index seul commité,
table §2.1 (prouvée 117/117 sur le corpus du moment), parseur et
extraction H1 dans leur principe, ordre d'application §4. Une fois
les points ci-dessus intégrés, l'édition de `plan-index-v3.md`
peut se faire — la régénération, elle, attend toujours le gel réel :
à 16:18:34 CET, la vague écrivait encore (122 fichiers).

## Non vérifié

- Contenu interne des documents : seuls noms, H1, liens, empreintes
  et compteurs ont été recompés, comme dans l'audit, le plan, la QA
  précédente et le plan de corrections. Scan de secrets du corpus :
  non fait (noms de fichiers seulement).
- Recompte §3.2 du plan de corrections à son instantané de 108
  fichiers : non reproductible après coup, tendance seulement
  confirmée (§2 ci-dessus).
- Fichiers créés après 16:18:34 CET (122 fichiers) : non comptés ;
  avec cette QA, le corpus passe à au moins 123 fichiers, dont ce
  document à indexer en §7 au gel.
