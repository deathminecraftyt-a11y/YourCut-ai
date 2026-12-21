# QA critique — `plan-index-v3.md` (critic-loop, lecture seule)

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  `docs/catalogue/qa-plan-index-v3.md`. **`INDEX.md` non modifié,
  aucun autre document modifié, aucun commit.** Recompte par script
  Python en lecture seule sur `docs/catalogue/*.md` (niveau
  supérieur), lectures croisées : `plan-index-v3.md`,
  `audit-index-v2.md`, `INDEX.md`.
- Verdict : **le plan est arithmétiquement juste à son instantané,
  mais pas exécutable tel quel.** Sa condition de gel est trop
  faible, il ne dit pas où vivent le script générateur ni le rapport
  de régénération (récursion d'orphelin), et il ne traite pas le fait
  que tout le catalogue est non suivi par git. Corrections P1 au §4
  avant toute régénération.

## 1. Recompte indépendant (sections, orphelins, liens)

Instantané de cette QA : **2026-12-21 16:14:04 CET**.

| Compteur | Plan (16:11:51 + lui-même) | Recompte QA 16:14:04 CET |
|---|---:|---:|
| `.md` niveau supérieur | 97 | **104** |
| Indexés (cibles uniques liées) | 54 | **54** |
| Orphelins (hors `INDEX.md`) | 42 | **49** |
| Liens dans `INDEX.md` / cassés | 75 / 0 | **75 / 0** |
| Dérive lignes + H1 des 54 lignes | 0 | **0** |

- **Sections d'`INDEX.md`** : les 12 compteurs annoncés égalent les
  lignes de tableau recompées (2/6/2/8/6/7/7/10/1/1/3/1 = 54),
  H1 et lignes (`wc -l`) sans dérive sur les 54. Conforme à
  l'audit et au plan.
- **Affectations du plan** : les 42 orphelins nommés au §2 du plan
  sont 42 noms uniques, tous présents, aucun déjà indexé, aucun en
  double affectation ; la somme des sections v3 proposées fait
  96 = 54 + 42, et la décomposition de l'ancienne §8 + §12
  (Plans 6 + Prototypes 5 = 11) est exacte, y compris les deux
  prototypes sans suffixe (`validateur-matrice.md`,
  `renommage-rapports.md`, H1 vérifiés). **Le plan était exact à
  son instantané.**
- **Déjà périmé, comme il le prédit** : 7 orphelins arrivés depuis
  ses 42 — `plan-corrections-approval-verifier.md`,
  `plan-corrections-cloture-managers.md`,
  `plan-corrections-qa-bde.md`, `plan-corrections-sauvegarde.md`
  (→ §8 Plans par sa règle) et `qa-plan-ai-tool-96.md`,
  `qa-plan-synthese-v3.md`, `qa-spec-normalizer.md` (→ §7 QA).
  Avec la présente QA (→ §7), un gel maintenant donnerait
  105 fichiers / 104 indexés, §7 = 23, §8 = 23, autres sections
  inchangées. Les règles de préfixe du plan classent ces 8 arrivés
  sans ambiguïté : la partie « règles » du plan tient, seuls ses
  totaux vieillissent — exactement son avertissement.
- **Doublons** : 0 SHA-256 en double, 0 H1 en double, aucun fichier
  sans H1, aucun H1 contenant `|` (recompte à 101 fichiers,
  16:13:22 CET). Similarité Jaccard (shingles de 5 mots, minuscules,
  alphanumérique) reproduite à l'identique : paire maximale
  `decisions-nlox-v2.md` ↔ `decisions-nlox.md` à **0,387**,
  suivante `plan-corrections-bde.md` ↔ `qa-integration-bde.md` à
  **0,082**. Le §3 du plan est confirmé.
- **Hors périmètre** : `agents/` = 150 JSON, `managers/` = 1 JSON
  (`queue.json`), conformes. `docs/catalogue/` toujours entièrement
  non suivi par git (0 fichier suivi, `?? docs/catalogue/`).

## 2. Erreurs factuelles du plan (mineures, à corriger)

1. **Préfixe `qa-` mal compté** : le §2 du plan annonce « `plan-`
   18 et `qa-` 18 fichiers au recompte », mais son propre tableau
   donne §7 QA = 7 indexés + 12 orphelins = **19** fichiers `qa-`
   (tous les 19 commencent par `qa-`). Le 18 est le comptage
   d'avant l'arrivée de `qa-ai-tool-mapping.md` (16:11:42 CET),
   non mis à jour quand le total l'a été. Sans conséquence sur les
   affectations, mais c'est le genre d'écart que le plan reproche
   aux autres instantanés.
2. **Chiffre recopié, pas recompé** : le §4 du plan répète
   « 525 occurrences, 14 cibles introuvables » pour les références
   en code — c'est le comptage de l'audit à 81 fichiers. À
   101 fichiers, la même famille de comptage donne **891
   occurrences / 195 jetons uniques** (méthode : jetons entre
   backticks se terminant par `.md`) ; le plan lui-même en contient
   104. Le total exact dépend de la méthode, mais 525 est
   nécessairement périmé à 96 fichiers : contraire à la méthode
   « chaque total est un recompte daté » annoncée en en-tête.
3. **Auto-invalidation du §4** : le plan affirme que les seuls
   liens Markdown du catalogue sont ceux de l'index « plus un faux
   positif » dans l'audit — mais le plan cite lui-même ce
   placeholder entre backticks, donc il en existe désormais deux
   occurrences (trois si cette QA le citait, ce qu'elle évite).
   Le validateur doit ignorer les spans de code, comme le plan le
   dit, mais le comptage « un seul » est faux dès la naissance du
   plan.
4. **Citation décalée d'une ligne** : `plan-synthese-v3.md` déclare
   « ce document est le plan d'écriture de la v3 » à sa **ligne 4**,
   pas ligne 5 comme l'écrit le tableau v1/v2 du plan. Les trois
   autres preuves v1/v2 sont exactes (décisions v2 ligne 3,
   synthèse v2 lignes 4–5, G1 v2 lignes 3–4).

## 3. Failles de conception (critic-loop)

### P1 — à corriger avant exécution

- **Preuve de gel insuffisante.** Deux comptages identiques à 60 s
  + mtime le plus récent inchangé ne détectent ni une modification
  en place (H1/lignes changés pendant la génération, mtime
  préservé ou dans la même seconde), ni un échange suppression +
  ajout à total constant. Le gel doit être un **manifeste SHA-256
  de tous les fichiers** pris avant génération et revérifié après
  écriture : tout hash différent = abort. Le plan connaît déjà
  l'outil (il l'utilise pour les doublons) mais ne l'applique pas
  au gel.
- **Récursion de l'orphelin non traitée.** Le plan exige un rapport
  de régénération avec preuves et SHA-256, et un script générateur,
  sans dire où ils vivent. Un rapport `.md` dans `docs/catalogue/`
  devient orphelin à la naissance et viole le critère « 0
  orphelin » ; un script `.py` y devient hors-périmètre à déclarer.
  Cette QA, l'audit et le plan sont eux-mêmes trois orphelins
  produits par le processus d'indexation. À trancher avant le gel :
  rapport et script hors catalogue (et alors où, pour être
  retrouvés), ou nom du rapport pré-enregistré dans l'index (mais
  son H1/lignes sont inconnus avant écriture).
- **Git : l'index seul serait cassé dans le dépôt.** Le catalogue
  est 100 % non suivi ; le plan prévoit copie de sauvegarde et
  SHA-256, mais rien sur le commit. Si le coordinateur committe
  `INDEX.md` sans les ~104 documents liés, le dépôt contient un
  index dont tous les liens sont cassés. Le plan doit imposer :
  commit atomique index + corpus, ou index non commité tant que le
  corpus ne l'est pas.
- **Sauvegarde `/tmp` éphémère.** La copie de l'ancien index en
  `/tmp/INDEX-avant-v3.md` disparaît au remplacement de VM — risque
  déjà vécu sur ce projet, et ironique vu que
  `plan-sauvegarde-hors-vm.md` existe dans le même catalogue.
  Copie hors VM ou dans un emplacement durable, et restauration
  testée, pas seulement SHA noté.
- **Critère d'acceptation contradictoire.** Le §4.4 autorise un
  écart de mouvement annoncé après écriture, mais le critère final
  exige « 0 orphelin » sans tolérance. Si un fichier arrive pendant
  la génération (probable : +7 en ~2 min pendant cette QA), lequel
  des deux textes gagne ? À trancher : soit abort strict sur
  manifeste différent (recommandé, cohérent avec le gel), soit
  tolérance datée explicite.

### P2 — ambiguïtés qui produiront des écarts d'exécution

- **Règles d'affectation incomplètes.** La règle d'arrivée ne couvre
  que `plan-`, `qa-`, `*-prototype`, `synthese-`, `checkpoint-`,
  `audit-`. Un nouvel arrivant `p0-`, `p1-`, `integration-`,
  `decisions-`, `sauvegarde-`, `manifest-`, `g0-`/`g1-` ou
  `reconciliation-` (pourtant affecté en §2 par jugement, pas par
  règle) tombe dans « signaler au coordinateur » alors que sa
  section est évidente. Compléter la table préfixe → section pour
  les 12 sections, avec **ordre de précédence** explicite pour les
  noms hybrides (`qa-plan-*` → QA avant Plans, `plan-*-prototype`,
  `qa-*-prototype`) et le statut des exceptions par H1
  (`validateur-matrice.md` type) : règle ou liste fermée ?
- **Tri alphabétique non défini.** Quelle collation (ASCII, casse,
  accents) ? `MATRICE-1320.md` avant ou après
  `catalogue-fonctionnalites-1320.md` selon la réponse. Et le plan
  ne signale pas que l'index actuel n'est **pas** alphabétique en
  §2 et §8 : la régénération réordonnera ces sections, diff plus
  gros qu'un simple ajout — à annoncer au coordinateur.
- **Extraction H1 fragile.** « Premier titre `# ` » sans exclusion
  des blocs de code ni du frontmatter ; échappement du seul `|`
  alors que 24 H1 contiennent des backticks (rendus en code dans le
  tableau, à conserver tels quels ou à échapper — à décider). Un
  H1 contenant un lien Markdown casserait la validation des liens.
- **Validateur de liens sous-spécifié.** Le plan ne dit pas comment
  distinguer programmatiquement lignes de tableau et renvois de la
  section finale, ni comment traiter liens de référence, images,
  titres d'URL, ancres, encodage `%20`, casse du système de
  fichiers. « Par script » sans spécification du parseur = chaque
  régénérateur inventera le sien.
- **Renvois thématiques manuels.** La section finale « lectures
  ensemble » est mise à jour à la main depuis l'audit §5, sans
  contrôle d'exhaustivité : c'est là que les oublis se produiront
  (les exemples du plan omettent déjà, par vieillissement,
  `plan-corrections-approval-verifier.md` côté approbation).
  Minimum : vérifier par script que chaque cible de renvoi résout
  (prévu) **et** que chaque document d'un thème déclaré y figure.
- **Renumberotation silencieuse.** Sécurité 9→10, Licence 10→11,
  Sauvegarde 11→12 : tout document citant « §9/§10/§11 de l'index »
  devient faux. Recherche faite : les `§` des autres documents
  renvoient à leurs propres plans, pas à l'index — risque faible
  aujourd'hui, mais le plan ne l'a pas vérifié ; le contrôle doit
  faire partie de la procédure.
- **Seuil Jaccard 0,3 arbitraire et méthode non figée.** La
  tokenisation (minuscules, ponctuation, code inclus ?) n'est pas
  spécifiée ; je reproduis 0,387/0,082 avec une méthode plausible,
  mais un autre régénérateur peut obtenir d'autres valeurs. Figer
  la méthode dans le plan ou accepter que le contrôle soit
  indicatif.

## 4. Corrections demandées au plan (avant régénération)

1. Gel = manifeste SHA-256 complet avant/après, abort sur tout
   écart ; supprimer la tolérance contradictoire du §4.4 ou
   l'assumer comme critère unique.
2. Trancher l'emplacement du script générateur et du rapport
   (hors catalogue, emplacement nommé et durable).
3. Règle git : index et corpus commités ensemble, ou index non
   commité.
4. Sauvegarde de l'ancien index hors `/tmp`, restauration testée.
5. Table complète préfixe → section (12 sections) + précédence des
   hybrides + statut des exceptions H1 ; collation de tri nommée.
6. Corriger les 4 erreurs du §2 ci-dessus (`qa-` 19, références en
   code recompées, placeholder ×2, ligne 4).
7. Spécifier le parseur de liens et l'extraction H1 (blocs de code,
   backticks, `|`).

Le reste du plan tient : sections proposées, affectations,
marquages v1/v2, refus de supprimer les « doublons », validation
par relecture du fichier écrit. Une fois les P1 intégrés, la
régénération peut se faire dès le gel réel de la vague — pas avant :
à 16:14:04 CET, la vague écrivait encore (+7 fichiers depuis le
plan, +1 pendant cette QA).

## Non vérifié

- Contenu interne des documents : seuls noms, H1, lignes, liens,
  empreintes et similarité de surface ont été recompés, ici comme
  dans l'audit et le plan.
- Classification des cibles de références en code introuvables :
  non refaite (hors périmètre, comme dans l'audit).
- Fichiers créés après 16:14:04 CET : non comptés ; avec cette QA,
  le total passe à au moins 105 fichiers / 50 orphelins.
