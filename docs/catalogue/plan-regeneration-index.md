# Plan de régénération INDEX catalogue — après gel (classification, liens, preuves, rollback)

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/plan-regeneration-index.md`. **Plan seulement :
  `INDEX.md` non modifié, aucune régénération appliquée, aucun autre
  fichier touché, aucun commit/push/MCP.**
- Skills : `evidence-based-completion` (totaux = recompte daté,
  non-vérifié explicite), `critic-loop` (§7, passe adversariale).
- Sources relues : `INDEX.md`, `audit-index-v2.md`,
  `plan-index-v3.md`, `qa-plan-index-v3.md`,
  `plan-corrections-index-v3.md`, `index-generator-prototype.md`,
  `checklist-application-catalogue.md` (étape 1 gel),
  `gel-reservation-sim.md`. Ce plan **consolide** plan v3 + ses
  corrections P1/P2 et les étend au corpus actuel ; il ne les
  remplace pas tant que le coordinateur ne l'a pas adopté.

## 0. Verdict et état recompé (instantané périssable)

Recompte lecture seule de cette tâche, **2026-12-21 ~16:55 CET**
(script Python sur `docs/catalogue/*.md`, niveau supérieur) :

| Compteur | INDEX (16:00) | Recompte ~16:55 |
|---|---:|---:|
| `.md` niveau supérieur | 55 | **351 → 354 pendant le recompte** |
| Indexés (cibles uniques liées) | 54 | 54 |
| Orphelins (hors `INDEX.md`) | 0 | **296+** |
| Liens dans `INDEX.md` / cassés | 75 / 0 | 75 / **0** |
| Doublons exacts SHA-256 / H1 en double | 0 / 0 | 0 / 0 |
| Fichiers sans H1 | 0 | **1** (`message-gel-nlox.md`) |
| Hors périmètre | `agents/`, `managers/`, 2 `.py`, `slices-150.json` | `agents/` = 150 JSON, `managers/queue.json` = 1, inchangé |
| Suivi git de `docs/catalogue/` | 0 fichier | **0** (`git ls-files` vide) |

- `INDEX.md` SHA-256 au recompte :
  `3f7a70c62f225f359b2e821c710db1b84b4b824155700f9e676a369c985529c2`
  (identique à celui mesuré par `index-generator-prototype.md` à
  16:24 — l'index n'a pas bougé, le corpus si).
- **Le corpus écrivait encore pendant ce plan** (+3 fichiers en
  quelques minutes, dont `faq-decisions-nlox.md` apparu entre deux
  passes de classification). Aucun total ci-dessus n'est une cible :
  tout se recompte au gel. Régénérer maintenant produirait un index
  périmé à la naissance — c'est la cause racine déjà établie par
  `plan-corrections-index-v3.md` §0.
- **Nouveauté depuis le plan v3** : la table de classification à
  12 sections ne couvre plus que **159/350** documents. Les
  **191 non classés** sont dominés par une famille née après le
  plan : **`*-sim.md` (156)**, plus 13 `*-v2.md` hors prototype et
  ~22 noms de pilotage (`checklist-`, `protocole-`, `rapport-`,
  `release-`, `brief-`, `arbitrage-`, `cartographie-`, `preuve-`…).
  Sans extension de la table (§2), le générateur fail-closed
  refusera — comportement voulu, pas un bug.

## 1. Condition préalable bloquante : le gel

Aucune régénération avant les cinq portes ci-dessous, dans l'ordre
(consolidation de `plan-corrections-index-v3.md` §1.1–1.5,
`checklist-application-catalogue.md` étape 1 et des manifestes
A–D de `gel-reservation-sim.md`) :

1. **Fin de vague annoncée** par le coordinateur ; `INDEX.md`
   attribué en zone exclusive à un seul régénérateur ; pendant la
   régénération, aucun autre agent n'écrit dans `docs/catalogue/`
   (plans/QA/simulations inclus dans le gel, nommés comme zones).
2. **Manifeste d'identité, pas comptage** : manifeste A = une ligne
   `sha256  nom.md` par `*.md` niveau supérieur hors `INDEX.md`,
   trié ; manifeste B ≥ 60 s plus tard, **identique ligne à ligne**
   (un `wc -l` identique ne voit ni modification en place ni
   échange suppression+ajout). Tout écart = abort, re-gel complet,
   aucun rattrapage manuel.
3. **Sauvegarde durable + restauration testée avant écrasement** :
   copie de l'ancien `INDEX.md` dans `docs/catalogue-index/`
   (hors corpus) avec SHA-256, **plus** copie hors VM par le
   coordinateur (commit atomique §5 ou sauvegarde catalogue) ;
   restauration testée vers un fichier hors corpus, hash et diff
   comparés à l'index en place. `/tmp` seul interdit (éphémère).
4. **Artefacts hors corpus** : script, rapport, manifestes et
   sauvegarde vivent hors `docs/catalogue/` (proposition des plans
   antérieurs, à trancher par le coordinateur :
   `scripts/catalogue-index.py` + `docs/catalogue-index/` ; le
   prototype existant vit dans `yourcut/catalogue/index_generator/`,
   dry-run seulement, `--write` refusé — son domicile final et
   l'ajout d'un mode écriture sont une décision, pas un acquis).
   Règle : aucun artefact du processus ne naît dans le corpus,
   sinon « 0 orphelin » est violé par construction. Les documents
   de processus déjà dans le corpus (ce plan inclus) s'indexent
   comme les autres par les règles du §2.
5. **Décisions de classification fermées avant le gel** (§2.3) :
   table étendue, exceptions, motifs thématiques et sort du
   fichier sans H1 tranchés par le coordinateur. Le régénérateur
   n'invente aucune règle en exécutant.

## 2. Classification (un seul domicile par document)

### 2.1 Principes (repris du plan v3 corrigé)

- **Type avant thème** : exactement une ligne de tableau par
  document, dans la section de son type ; thèmes transverses par
  renvois générés en section finale (§3.3), jamais double ligne.
- Tri dans chaque section : nom en minuscules (casefold),
  départage par nom brut ASCII ; compteur de section = lignes de
  la section ; somme = total indexé de l'en-tête. La régénération
  réordonnera les sections actuelles non alphabétiques : diff plus
  gros qu'un ajout d'orphelins, attendu, à annoncer.
- Lignes et H1 générés par script : H1 = premier `# ` hors
  frontmatter YAML et blocs de code clôturés, `|` échappé en `\|`,
  backticks conservés ; lignes = `wc -l`. H1 absent/multiple/
  contenant un lien = abort signalé (cas réel actuel :
  `message-gel-nlox.md`, sans H1 — voir §2.3).
- Pas de section « à classer » : nom hors table = abort + décision
  coordinateur avant publication.

### 2.2 Table étendue proposée (13 sections)

Les 12 sections du plan v3 corrigé sont conservées telles quelles
(§1 catalogue/matrice liste fermée ; §2 synthèses/checkpoints/
audits ; §3 décisions ; §4 `p0-` ; §5 `p1-` ; §6 `integration-` ;
§7 `qa-` ; §8 `plan-` ; §9 prototypes ; §10 `g0-` ; §11 licence
liste fermée ; §12 sauvegarde), avec trois extensions rendues
nécessaires par le corpus actuel :

| Extension | Règle proposée | Effet au recompte |
|---|---|---|
| **§13 Simulations** (nouvelle, en fin pour ne pas renuméroter 1–12) | suffixe `-sim.md`, précédence après `qa-`/`plan-`/`p0-`/`p1-`/`integration-`/`decisions-` (un `qa-*-sim` resterait QA) | 157 documents |
| **§9 élargie aux successeurs** | suffixe `-v2.md` (et `-v3.md` hors règles plus fortes) → §9 quand le H1 déclare un prototype/simulateur durci ; sinon section du document de base | 13 `*-v2` absorbés (ex. `approval-verifier-v2.md`, `registre-outils-v2.md` — H1 « Prototype… » vérifiés par échantillon) |
| **§2 élargie au pilotage** | préfixes `checklist-`, `protocole-`, `rapport-`, `release-`, `brief-`, `arbitrage-`, `cartographie-`, `preuve-`, `manifest-vague-` → §2 renommée « Synthèses, checkpoints, audits et pilotage » ; `faq-decisions-` → §3 | ~22 documents |

Simulation de cette table sur le corpus du recompte (353 fichiers
hors `INDEX.md` à la passe de simulation) : §1:2, §2:35, §3:4,
§4:8, §5:6, §6:8, §7:39, §8:46, §9:39, §10:1, §11:2, §12:5,
§13:157, **1 non classé** (`faq-decisions-nlox.md`, arrivé pendant
la simulation, absorbé par la règle `faq-` ci-dessus). C'est une
preuve de couverture de la table à un instantané, pas les totaux
du futur index.

**Exceptions fermées proposées** (à valider une à une, liste close
au gel ; toute nouvelle exception = décision coordinateur) :
existantes — `validateur-matrice.md`, `renommage-rapports.md` (§9),
`manifest-sauvegarde.md` (§12), listes §1/§11 ; nouvelles —
`ai-tool-golden96.md` (§8, plan de fait), `jti-burned-status.md`,
`jwks-fetch-gate.md`, `notices-bundle-gate.md`,
`queue-manager-wrapper.md`, `tar-safe-extract.md` (§9),
`licence-fr-rtf-brouillon.md` (§11), `message-gel-nlox.md` (§3,
sous réserve du H1, §2.3).

**Précédence complète** (plus fort → plus faible) : listes/
exceptions fermées → `qa-` → `plan-` → `p0-`/`p1-` →
`integration-` → `decisions-`/`faq-` → §2 (synthèses/pilotage) →
`g0-` → `sauvegarde-` → `-sim` → `-prototype`/`-v2`/`-v3`.
Conséquences voulues : `qa-plan-*` en §7, `plan-*-sim` en §8,
`sauvegarde-*-prototype` en §12, `g1-*-prototype` en §9.

### 2.3 Décisions à trancher avant le gel (coordinateur)

1. §13 Simulations en fin d'index (proposé) vs fusion §9/§13
   « Prototypes et simulations » (~196 lignes, une section) vs
   classement des simulations par domaine (rejeté ici : casse
   « type avant thème » et multiplie les jugements).
2. Règle `-v2` : H1-déclaré (proposé) vs liste fermée des 13 noms
   au gel vs section du document de base systématique.
3. `message-gel-nlox.md` sans H1 : ajout d'un H1 par son auteur/
   coordinateur avant le gel (recommandé ; le générateur reste
   fail-closed) vs exception de titre documentée. La régénération
   ne modifie aucun document du corpus.
4. Exceptions fermées nouvelles (§2.2) et motifs thématiques
   (§3.3) : validation explicite, faux positifs tranchés par le
   coordinateur, pas par le script.
5. Domicile final du script et du dossier d'artefacts (§1.4).

### 2.4 Doublons et paires v1/v2

- Recompte : 0 doublon exact, 0 H1 en double. Aucune suppression,
  aucun renommage, aucun déplacement par la régénération.
- Contrôle au gel : SHA-256 + H1 + Jaccard figé (texte entier,
  minuscules, tokens `[^\W_]+` ou `\w+` — **une seule méthode
  écrite dans le script**, référence de contrôle : paire décisions
  v1/v2 à 0,387 ; écart = méthode mal implémentée). Toute paire
  > 0,3 non expliquée par une déclaration de remplacement est
  signalée au coordinateur, jamais tranchée par le régénérateur.
  Le corpus ayant triplé depuis la dernière mesure Jaccard
  complète, de nouvelles paires > 0,3 sont possibles (familles
  `-sim`/`-v2` d'un même sujet) : les prévoir dans le rapport,
  pas les découvrir en bloquant.
- Marquages « remplacé / historique » à porter en section finale
  (la v1 reste indexée) : `decisions-nlox.md` → `-v2` (déjà
  présent), `synthese-integration.md` → `-v2`,
  `g1-processus-prototype.md` → `-v2-prototype` ; ne pas marquer
  périmée une version dont le successeur n'existe pas encore
  (ex. synthèse v3 seulement planifiée). Faux amis : `audit-index-v2.md`,
  `qa-synthese-v2.md` ne sont pas des successeurs. Au gel,
  re-dériver la liste des paires depuis les déclarations dans les
  documents (le corpus compte 17 `*-v2` et 8 `*-v3`), pas recopier
  celle du plan v3.

## 3. Liens

### 3.1 État et périmètre

- Aujourd'hui : 75 liens Markdown dans `INDEX.md`, 54 cibles
  uniques, **0 cassé** ; ce sont les seuls liens Markdown du
  catalogue (le reste cite en `` `code` ``). Les références en code
  introuvables (futurs proposés, chemins externes Craft, mentions
  négatives) **ne sont pas des liens cassés et ne sont pas
  « réparées »** par la régénération ; leur classification reste un
  audit séparé, hors périmètre.
- Le nouvel index ne contient que des liens relatifs vers des
  fichiers du corpus gelé ; aucun lien externe, aucune ancre
  `#…`, aucune image, aucun lien de référence (interdits en v3,
  signalés en erreur par le validateur s'ils apparaissent).
  L'en-tête cite script/rapport/manifeste en code, pas en lien.

### 3.2 Parseur et validation (sur le fichier écrit, relu)

Ordre imposé : retirer blocs de code clôturés et spans de code
inline (double backtick d'abord — les placeholders cités entre
backticks disparaissent sans cas spécial) ; extraire les liens
inline `[texte](cible)` (titre optionnel, chevrons, `%20` décodé) ;
comparer à la casse exacte aux noms du corpus gelé. Distinction :
lignes de tableau = `| [` dans les sections numérotées ; tout
autre lien = renvoi de section finale, compté à part, devant lui
aussi résoudre. Contrôles : 0 lien cassé dans les deux familles ;
cibles uniques de tableau = total gelé − 1 ; 0 orphelin, 0 ligne
en double ; compteurs de sections et somme exacts ; dérive
H1/lignes 0 par recompte des cibles ; ordre de tri vérifié par
section.

### 3.3 Renvois thématiques et renumérotation

- Section finale « Doublons, v1/v2 et lectures ensemble » :
  listes **générées** par table thème → motifs de noms déclarée
  et figée au gel (base des plans antérieurs : approbation
  `approbation|approval|jti|auth|consentement`, licence
  `licence|notices|attribution`, outils `outils|registre|alias|ai-tool`,
  sauvegarde `sauvegarde|manifest`, effets `effect|templates`,
  sécurité avec inclusions fermées ; motifs `verif`/`effet` du
  prototype à confirmer), inclusions/exclusions fermées, contrôle
  d'exhaustivité : tout document matchant un thème y figure
  (diff = 0). Conserver les avertissements existants (noms
  trompeurs `synthese-50agents`/`checkpoint-50agents`, instantanés
  périmés, licence/sécurité éclatées), mis à jour au gel.
- Renumérotation : l'en-tête du nouvel index porte la
  correspondance (ex-§8 éclatée §8/§9, Sécurité 9→10, Licence
  10→11, Sauvegarde 11→12, ex-§12 supprimée, §13 nouvelle).
  Avant écriture, chercher dans le corpus les citations de
  sections de l'index et les classer ; toute citation de l'index
  trouvée est signalée au coordinateur (le prototype a déjà
  détecté des citations `(§9)`/`(§10)` périmées dans l'index
  actuel).

## 4. Procédure d'exécution (après gel, un seul agent)

1. **Dry-run sur le corpus gelé** : classification 100 % sans nom
   en attente, rendu en mémoire/hors corpus, rapport seul,
   `INDEX.md` intact (hash avant/après identique). Tout abort
   (non classé, H1 invalide, paire absente) se règle par décision
   coordinateur, puis nouveau dry-run — jamais d'édition manuelle
   du rendu.
2. **Manifeste B** identique à A (§1.2) ; sauvegarde durable +
   restauration testée (§1.3) déjà prouvées.
3. **Installation atomique** : nouvel index écrit dans un
   temporaire **même système de fichiers** hors corpus, puis
   renommage atomique sur `INDEX.md`. Jamais d'écriture partielle
   en place.
4. **Validation sur fichier relu** (§3.2–3.3) + **manifeste C**
   après écriture : identique à A/B hors `INDEX.md`. Tout écart =
   abort + rollback (§6), aucune tolérance « écart annoncé mais
   accepté ».
5. **Rapport de régénération** hors corpus : instantané daté CET,
   manifestes A/B/C et diffs, sorties du script (classification,
   liens tableau/renvois, dérive, thèmes, renumérotation, Jaccard),
   SHA-256 ancien/nouvel index, diff de totaux (54 → total gelé),
   décisions §2.3 appliquées. Preuves jointes, pas d'affirmation.
6. **Gel tenu jusqu'au commit** si commit il y a (manifeste D ==
   C avant libération) ; sinon libération explicite par le
   coordinateur, journalisée.

## 5. Git (décision coordinateur, jamais d'index seul)

`docs/catalogue/` est entièrement non suivi (0 fichier) : committer
`INDEX.md` seul casserait tous ses liens dans le dépôt. Deux
issues seulement : (a) **commit atomique** de tout
`docs/catalogue/` récursif (`agents/`, `managers/`, `.py`, `.json`
inclus) + script + `docs/catalogue-index/`, après validation des
liens sur l'arbre à committer, staging nominatif (jamais
`git add -A` : centaines de fichiers hors catalogue modifiés),
scan secrets et inventaire des ignorés avant commit, push vérifié
si décidé ; ou (b) **non-commit explicite** tant que le corpus ne
l'est pas, dit dans le rapport. Aucun état intermédiaire
silencieux. Ce plan ne committe ni ne pousse rien.

## 6. Rollback

| Moment | Déclencheur | Geste | Preuve de retour |
|---|---|---|---|
| Avant écriture (dry-run, manifestes A/B) | écart, non classé, H1 invalide | rien à défaire : abort, lever le gel ou re-geler | hash `INDEX.md` inchangé, manifeste joint |
| Après installation atomique, avant validation/commit | validation §3.2 en échec, manifeste C ≠ A | restaurer l'ancien index depuis la copie durable par renommage atomique inverse | SHA-256 restauré = hash d'origine noté au rapport ; re-validation liens 75/0 ou état d'origine |
| Après commit atomique (si §5a) | défaut découvert post-commit | commit de revert du seul lot catalogue (jamais `reset --hard` ni push forcé sans approbation explicite de Nlox) | `git status` propre sur les chemins, hash index = état visé |
| Sauvegarde illisible/absente au moment du rollback | — | **ne pas improviser** : geler, rapporter, régénérer depuis le manifeste + corpus gelé (le rendu est déterministe : mêmes entrées + même horodatage = mêmes octets) | nouveau dry-run comparé au manifeste |

Le rollback ne touche jamais au corpus : la régénération ne
modifie que `INDEX.md`, donc le retour arrière est borné à ce
fichier. C'est l'argument central du plan : **un seul fichier
écrit, un manifeste qui prouve que rien d'autre n'a bougé, une
copie durable testée avant l'écrasement.**

## 7. Critic-loop — failles cherchées dans ce plan

- **§13 de 157 lignes** : section énorme, peu lisible, et elle
  grandira. Assumé comme moindre mal (type avant thème) ; si le
  coordinateur veut des sous-sections par domaine dans §13, c'est
  une décision §2.3.1 à prendre avant le gel, pas un tri du
  régénérateur. Risque symétrique : fusion §9+§13 ≈ 196 lignes.
- **Règle `-v2` par H1** : un H1 trompeur classe mal en silence.
  Mitigation : le dry-run liste chaque classement par H1 pour
  relecture coordinateur ; sinon liste fermée (§2.3.2).
- **Exceptions fermées qui prolifèrent** : 8 nouvelles proposées ;
  si chaque vague en ajoute, la table devient une liste. Garde :
  toute exception récurrente doit devenir une règle de préfixe/
  suffixe au gel suivant, signalée dans le rapport.
- **Gel consultatif** : un agent qui ignore la réservation peut
  écrire ; la garde réelle est le re-hash A=B=C=D, pas un verrou
  FS (`gel-reservation-sim.md`). Un écrivain concurrent pendant
  l'installation atomique fait échouer C : abort + rollback,
  jamais de fusion.
- **Jaccard sur ~350 fichiers** : ~61 000 paires, calcul à
  prévoir dans le dry-run (pas pendant le gel chronométré) ;
  seuil 0,3 indicatif, jamais une suppression.
- **H1 avec `|` ou backticks déséquilibrés** : échappement et
  abort déjà spécifiés ; le corpus actuel n'a été vérifié que
  pour présence/unicité du H1, pas pour ces cas (voir Non vérifié).
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Un
  index commité seul (liens cassés dans le dépôt), un total recopié
  d'un instantané, ou une régénération pendant la vague. Les trois
  sont bloqués par §5, §0/§1.2 et §1.1 respectivement.

## 8. Critère d'acceptation unique

Manifeste identique avant/après (A=B=C, D si commit), classification
100 % sans nom en attente, 0 lien cassé (tableau et renvois),
0 orphelin, 0 ligne en double, dérive H1/lignes 0, sommes de
sections exactes, renvois thématiques exhaustifs (diff 0),
marquages v1/v2 présents, rapport avec sorties réelles joint.
Tout écart = abort + rollback + cause rapportée.

## Non vérifié

- Contenu interne des documents : seuls noms, H1 (présence/
  unicité), liens de l'index, empreintes et compteurs ont été
  recompés ; affirmations métier, H1 à `|`/backticks, Jaccard
  complet sur le corpus actuel et classification des références
  en code introuvables non refaits.
- Le script final, `docs/catalogue-index/` et le mode écriture
  n'existent pas encore : le prototype dry-run (18 tests OK selon
  `index-generator-prototype.md`, non relancés par cette tâche)
  reste à promouvoir par décision coordinateur.
- Fichiers créés après le recompte (~16:55 CET, 354 `.md`) : non
  comptés ; avec ce plan, le corpus gagne un document à indexer
  en §8 (`plan-`) au gel.
- Aucune régénération, aucun gel réel, aucune sauvegarde n'ont été
  appliqués par cette tâche : ce fichier est le plan, pas la preuve
  d'exécution.
