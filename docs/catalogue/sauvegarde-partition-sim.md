# Simulateur « partition sauvegarde exhaustive » — prototype pur

Rédigé le 2026-12-21. Zone exclusive : `yourcut/catalogue/sauvegarde_partition_sim/`
(code + tests) et ce fichier. **Aucun commit, aucun push, aucun upload, aucun
scan de contenu réel, aucune lecture de secret** : fixtures en mémoire
seulement (chemin, statut porcelain, octets, sha256 fabriqué, mode git).
Sources lues en lecture seule : `plan-sauvegarde-hors-vm.md`,
`plan-corrections-sauvegarde.md`, `plan-corrections-qa-sauvegarde.md`,
`manifest-sauvegarde.md`. Skills : `evidence-based-completion`, `critic-loop`
(passe adversariale ci-dessous).

Ce prototype ne sauvegarde rien. Il code la **logique de preuve** que
l'exécution réelle (gel G0, partition G1, métadonnées, projection G6)
devra appliquer sur l'arbre figé, pour qu'elle soit testable avant le gel.

## Ce qui est codé

`partition_sim.py` (890 lignes, logique pure, zéro E/S) :

- **Chaque chemin exactement une fois.** `partitionner(entrees, regles)`
  classe chaque fixture dans un lot (L1–L11), `EXCLU_PRIVE`, `ABANDON`
  signé, ou une classe ignorée à verdict (`regenerable` avec commande de
  régénération nommée / `tar_exclus` / `abandon_signe` avec décision).
  Domaines disjoints : un ignoré `!!` ne matche que les classes ignorées,
  un chemin porcelain ne matche que lot/exclu/abandon — un ignoré ne peut
  jamais tomber en lot, et un ignoré hors classes à verdict (la classe
  « autre » de la QA P0-C) part en reliquat nommé.
- **RELIQUAT = 0 prouvé ou refus nommé.** Succès ⇒ `preuve` mécanique :
  `somme_classes = total = chemins_uniques`, `reliquat = 0`. Sinon
  `RefusPartition("RELIQUAT_NON_NUL", …)` avec les chemins, le compte et
  le sous-ensemble `ignores_sans_verdict`. Aucun résultat partiel.
- **Classes recouvrantes refusées**, deux fois : structurellement
  (`valider_regles` : motifs préfixe/exact/suffixe qui se recouvrent sans
  exclusion qui les sépare, dans le même domaine) et par chemin (un chemin
  qui matche deux classes). Pas de « première règle qui gagne » : les
  règles par défaut réécrivent le tableau du plan corrigé en prédicats
  disjoints (L7 exclut engines/web/mcp/catalogue, L9/L10 excluent les
  `.png` qui partent en EXCLU-PRIVÉ par type et casse insensible, L11
  exclut les deux scripts licences de L1, `IGN_pycache` exclut
  target/venv/models/.cache). Un motif attrape-tout sans sélecteur est
  refusé (`REGLE_INVALIDE`) : il absorberait le reliquat en silence.
- **Dépôts git imbriqués détectés** : composant `.git` dans le chemin (ou
  l'origine d'un renommage), gitlink mode `160000`, type déclaré
  `depot_git`/`sous_module` ⇒ `DEPOT_GIT_IMBRIQUE`, assignation manuelle.
- **Manifeste deux temps.** Temps 1, `construire_metadonnees_v1` : figé au
  gel — manifeste JSON Lines trié en ordre d'octets (champs `chemin`,
  `statut`, `octets`, `sha256`, `lot`, `mode_git`, `verdict`), comptes,
  `reliquat: 0`, hash canonique des règles, classes ignorées et verdicts,
  décisions. Il ne contient **ni journal ni hash d'artefact futur**, et son
  propre SHA-256 est retourné à part (hors de lui-même, à consigner chez
  Nlox). Route non décidée ou R2 sans accord de publication ⇒
  `DECISION_ROUTE_MANQUANTE` : les métadonnées exécutables exigent la
  décision. Temps 2, journal append-only : chaque événement
  (`gel`, `scan`, `commit_lot`, `bundle`, `tar_exclus`, `upload`,
  `restauration`, `push`…) est chaîné par hash, la genèse est le SHA-256
  du manifeste v1, horodatages monotones, hash d'artefact obligatoire pour
  les événements d'artefact. `verifier_deux_temps` re-prouve v1 + journal
  et refuse un `push` en route R1 (`ROUTE_VIOLEE`).
- **Projection vérifiable** : `(chemin, sha256, mode_git)` des inclus +
  EXCLU-PRIVÉ + ignorés versés au tar ; supprimés, ABANDON, ignorés
  régénérables/abandon-signés et origines de renommage sont des absents
  attendus. `verifier_projection` contre une restauration fixture nomme
  manquants, en trop, divergents (hash **ou mode**) et absents présents.

Refus nommés supplémentaires (fail-closed) : `PERIMETRE_VIDE`,
`ENTREES_INVALIDES` (chemin dangereux, hash mal formé, supprimé avec hash,
lien sans mode 120000…), `DOUBLON_CHEMIN`, `TYPECHANGE_MANUEL`,
`NOM_SENSIBLE_EN_LOT` (par nom seul, `.env.example` excepté),
`DOSSIER_VIDE_EN_LOT`, `SUPPRIME_HORS_LOT`, `ABANDON_SANS_SIGNATURE`,
`CLASSE_IGNOREE_SANS_VERDICT`, `COMPTES_ANNONCES_DIVERGENTS`,
`MANIFESTE_DIVERGENT`, `MANIFESTE_DEUX_TEMPS_VIOLE`, `JOURNAL_DIVERGENT`,
`JOURNAL_INVALIDE`, `PROJECTION_DIVERGENTE`.

## Preuves (exécutées le 2026-12-21)

```
$ python3 -m unittest yourcut.catalogue.sauvegarde_partition_sim.test_sauvegarde_partition_sim
Ran 42 tests in 0.151s
OK
```

(pytest absent de la VM : `No module named pytest` — suite en `unittest`,
compatible pytest si installé.)

Démonstration sur la fixture de test (25 chemins, un par grande classe) :

- preuve : `total = somme_classes = chemins_uniques = 25`, `reliquat = 0`,
  `exactement_une_fois = true` ; comptes : EXCLU_PRIVE 3, L8 3, L1 2,
  L11 2, L2/L3a/L3b/L3c/L4/L5/L6/L7/L9/L10 1 chacun, 5 classes ignorées 1
  chacune.
- `manifeste_sha256 = 37f48172e8635ed0fcfe1f57f7c4ef89dd8b34aa6f4885a617b4d3fe2b22e1eb`
  (25 lignes JSONL), SHA-256 externe de v1
  `e6b480d875b82181fe46b8eb791c034d82b0e85d228e5b5404c340e2f9707837`,
  hash des règles `ea04d71044a1536da65ef22ebd78cf405ece0520e0e7fad1744ee9b18dff30dc`.
- projection : 21 chemins, hash
  `dd3ad5b703b5085cc16a4008404e329a9c936801ae66b2cf1eaab1e4b113c659` ;
  absents attendus : `.venv/…`, `target/…`, le `.pyc`, le supprimé et
  l'origine du renommage.
- journal fixture (gel + bundle) vérifié par `verifier_deux_temps`.

Tests négatifs couverts (chacun exige le code de refus exact) : reliquat
porcelain et ignoré sans verdict, ignoré sous `yourcut/catalogue/`,
recouvrement structurel et par chemin, classe ignorée sans
verdict/justification/commande, ABANDON non signé, `.git` imbriqué et
gitlink, doublon, chemins dangereux, hash mal formé, typechangé, nom
sensible en lot, dossier vide en lot, supprimé hors lot, route absente,
R2 sans accord, v1 altérée / v1 polluée par un journal, événement de
journal altéré / autre manifeste / artefact sans hash / horodatage non
monotone ou illisible, push en R1, périmètre vide, motif attrape-tout,
projection manquante/en trop/divergente en hash et en mode, absent présent
dans la restauration, comptes annoncés divergents, partition incohérente
avec les entrées.

Passe `critic-loop` : la première version laissait passer un périmètre
vide (`RELIQUAT = 0` sur du vide) et un motif attrape-tout absorbant tout ;
les deux sont maintenant refusés et testés, ainsi que les erreurs non
nommées (JSON/date illisibles) et le push en route R1.

## Limites assumées du simulateur

- Les motifs à **composant** (`__pycache__`) sont hors analyse structurelle
  de recouvrement ; seul le contrôle par chemin les rattrape. Un jeu de
  règles futur à composant pourrait donc passer `valider_regles` puis
  échouer à la partition sur un chemin concret — refus nommé dans les
  deux cas, jamais d'absorption.
- Les classes ignorées par défaut ne couvrent que target/venv/pycache/
  models/.cache : sur l'arbre réel, les classes mesurées par la QA
  (`yc-appearance`, `linux-install`, `home-fresh`, `installers`, `audit`,
  `ci*`…) tomberaient en RELIQUAT — c'est le comportement voulu (verdict
  par classe avant G1), pas un oubli.
- Le simulateur ne lit ni statut git, ni disque, ni contenu : l'adaptateur
  réel (porcelain `-z`, ignorés, hashes de blobs, modes) reste à écrire
  au moment du gel, et c'est lui qui devra prouver que ses fixtures sont
  l'arbre figé (égalité blobs = manifeste, P0-A).

## Non vérifié

Upload réel (aucun), décision de Nlox R1 privé / R2 publication (en
attente — le simulateur la refuse absente, il ne la prend pas), destination
Drive/Dropbox et quotas, scan secrets du contenu réel, comportement sur
l'arbre réel (~1 2xx entrées porcelain + ~50,6 k ignorés : jamais scannés
ici), restauration réelle G5–G6, CI. L'archive locale même-VM existante
reste le seul filet et n'est pas une sauvegarde hors VM.
