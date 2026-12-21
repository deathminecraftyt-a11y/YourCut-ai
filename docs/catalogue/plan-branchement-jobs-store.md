# Plan de branchement `jobs_store_sim` vers le produit

Date : 2026-12-21. Zone exclusive de cette mission : ce document.
**Plan uniquement — rien n'est appliqué** : aucun code produit modifié,
aucun commit/push, aucun branchement MCP. L'exécution appartient au
coordinateur, lot par lot (§7), chaque lot prouvé avant le suivant.

## 1. État vérifié (preuves, 2026-12-21)

- Prototype : `yourcut/catalogue/jobs_store_sim/store.py` (SQLite,
  tmp uniquement par garde à l'ouverture), contrat dans
  `docs/catalogue/jobs-store-sim.md`. Revérifié en lecture seule :
  `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
  yourcut.catalogue.jobs_store_sim.tests.test_store` → **22 tests OK**
  (0,42 s). Couvert : idempotence scopée `(project_id, tool, actor)`,
  claim FIFO borné global/par projet, leases/fencing, `uncertain`
  sans renvoi silencieux, reprise redémarrage simulée, purge →
  tombstones, courses en threads à connexions séparées.
- Produit actuel : `yourcut/mcp/jobs.py` `JobManager` **en mémoire**
  (pool de threads borné, idempotence par hash de clé seul,
  annulation coopérative, progression monotone, rétention
  `max_retained=100`, `max_active=16`) ; un redémarrage perd les jobs
  (docstring du module, erreur `job_not_found` explicite). Câblé dans
  `yourcut/mcp/server.py` : `JobManager()` sans argument, seul kind
  par défaut `qa_report`, outils `yourcut.job_start/job_status/
  job_list/job_cancel`. Les kinds à approbation `plan|enhanced` sont
  refusés au démarrage (fail-closed).
- Voisins à ne pas confondre : `jobs_idempotence_v2` (approbation/
  publication `prepared → sending → sent`), `yourcut/core/
  idempotence.py` (écritures projet, scope `(project_id, actor_id)`,
  durabilité par journal), `yourcut/core/migrations.py` (discipline
  de migration : pas à pas, backup, refus si schéma plus récent).
- Aucun magasin SQLite produit n'existe dans `yourcut/` hors
  catalogue (grep `sqlite3` sur `yourcut/mcp` + `yourcut/core` :
  rien) : le branchement introduit la première base produit, ce qui
  impose les décisions du §3 avant tout code.

## 2. Principe : promouvoir, pas brancher tel quel

Le prototype est conçu pour **refuser** de devenir produit par simple
branchement (garde tmp, docstring explicite). Le branchement crée un
module produit neuf (proposition : `yourcut/mcp/jobs_store.py`)
reprenant le contrat prouvé, adapté aux écarts du §4 ; le prototype
reste gelé comme oracle de tests différentiels (§6.1). Aucun import
produit → catalogue, aucun import catalogue → produit.

Invariant non négociable hérité du prototype : **aucun renvoi
silencieux** — un job dont l'effet a pu partir (`uncertain`, lease
expiré ou crash pendant `running` à effet de bord) n'est jamais
re-claimé/requeué/retenté automatiquement ; seule une réconciliation
explicite en sort.

## 3. Décisions à trancher avant le lot 1 (bloquantes)

1. **Scope d'idempotence et acteur stable.** Le prototype scope par
   `(project_id, tool, actor)`, mais l'acteur MCP actuel est éphémère
   (`mcp:session-<hex>`, remplacé au `initialize`) : après
   redémarrage, même clé + même payload = **autre scope = second
   job**, exactement le doublon à éviter. Trancher : (a) acteur
   stable d'installation/compte injecté au serveur, ou (b) scope
   `(project_id, tool)` avec `actor` seulement journalisé. Aligner
   avec `core/idempotence.py` (`(project_id, actor_id)`) ou justifier
   l'écart. Sans cette décision, la persistance est un piège.
2. **Emplacement de la base.** Par racine de bundles servie
   (`<root>/.yourcut-jobs/jobs.sqlite3` ?), par projet (dans le
   bundle), ou dossier de données applicatif par OS. Conséquences :
   sauvegarde/synchronisation du bundle (WAL + sync type Drive =
   corruption possible), partage entre instances, purge à la
   suppression d'un projet. Recommandation à valider : par racine,
   hors bundle synchronisé, permissions `0600`, jamais sur NFS.
3. **Classification `side_effect` et approbation.** Jamais déclarée
   par l'appelant : dérivée du registre de kinds (`register(...)`
   gagne `side_effect`, `max_attempts`, extracteur de `project_id`).
   Les kinds `plan|enhanced` exigent le lien plan approuvé
   (plan_id + hash) stocké dans le job et **revérifié au claim**,
   pas seulement au `job_start` : un job peut attendre en file
   au-delà de l'expiration de l'approbation.
4. **Fusion ou coexistence avec `jobs_idempotence_v2`.** Deux
   magasins = deux vérités sur « l'effet est-il parti ? ». Trancher :
   le store jobs porte l'exécution, `jobs_idempotence_v2` la
   publication, reliés par `job_id`/`plan_id`, avec un seul
   propriétaire de la transition vers `uncertain` ; ou fusion en un
   schéma. Ne pas brancher les deux indépendamment.
5. **Surface de réconciliation.** `reconcile` et `retry` ne doivent
   pas devenir des outils MCP librement appelables par l'agent qui a
   créé le job (auto-absolution). Trancher : UI humaine embarquée /
   CLI opérateur d'abord, outil MCP scopé ensuite si besoin prouvé.
6. **Valeurs de rétention.** Âge de purge des terminaux, rétention
   des tombstones, borne de file (voir §4 : le prototype n'en a
   pas), `max_running` global/par projet vs `max_workers` actuel.

## 4. Écarts prototype → produit à combler (dans le module produit)

- **Garde tmp** remplacée par l'emplacement décidé (§3.2) +
  permissions, refus des chemins réseau/synchronisés si détectables.
- **Version de schéma** : `PRAGMA user_version`, migrations pas à
  pas selon la discipline `core/migrations.py` (fixture de l'ancien
  format + test par migration, refus propre si base plus récente
  que le build, backup via API `sqlite3` backup avant migration,
  jamais de suppression d'une base illisible : fail-closed avec
  message opérateur).
- **Durabilité** : `journal_mode=WAL` + `synchronous=FULL` à
  évaluer (le prototype ne le pose pas), `busy_timeout`, checkpoint
  WAL à la fermeture propre ; comportement disque plein = erreur
  typée, job non créé (pas de demi-écriture).
- **Propriété d'instance** : `confirm_previous_stopped` sur l'honneur
  ne suffit pas. Verrou d'instance (fichier verrouillé OS ou lease
  d'instance en base avec heartbeat) : `recover_on_startup` ne
  s'exécute que si le verrou est acquis ; une seconde instance sur
  la même racine soit refuse de démarrer les workers, soit fonctionne
  en claim partagé prouvé multi-processus (§6.2) — pas un entre-deux.
- **Champs produit absents du prototype** : `progress` monotone,
  `message_fr`, `started_at/finished_at`, `cancel_requested`
  (annulation coopérative d'un `running`, que le prototype refuse),
  marqueur `effect_started_at` posé **avant** l'effet de bord (c'est
  lui qui distingue `failed` certain de `uncertain` à la reprise,
  plus fin que le seul `side_effect` du kind), lien plan/approbation
  (§3.3), `list` paginé scopé.
- **Bornes manquantes** : file bornée (`max_queued`, équivalent de
  `max_active=16` actuel — le prototype accepte des créations sans
  limite, vecteur de saturation disque), taille de base, débit
  d'écriture de progression/heartbeat (throttle : pas un `UPDATE`
  par pourcent ; chaque écriture bump `revision` et contended le
  verrou d'écriture SQLite unique).
- **Compatibilité du contrat MCP** : clé d'idempotence 1..256
  aujourd'hui vs 8..256 prototype (resserrement = rupture pour les
  clients existants : trancher, documenter) ; `request_hash` préfixé
  `sha256:` aujourd'hui vs brut prototype ; nouvel état `uncertain`
  exposé dans `job_status` (les clients doivent le connaître :
  message FR explicite « issue inconnue, ne pas relancer ») ;
  `job_status/job_cancel` aujourd'hui par `job_id` seul, le
  prototype exige le scope — en persistant, un `job_id` deviné ne
  doit pas devenir une sonde inter-projet : scoper ou prouver que
  l'entropie de l'id suffit et le documenter.
- **Sanitisation avant persistance** : le résultat est aujourd'hui
  filtré (clés `path/token/secret/...` refusées) avant publication
  en mémoire ; en base, payload et résultat sont en clair au repos :
  appliquer le même filtre **avant écriture**, interdire tout secret
  dans `params` (déjà refusé par le guard), documenter que la base
  n'est pas chiffrée et contient les paramètres des jobs.
- **Horloge** : leases et purges sur horloge murale ; recul
  d'horloge = leases prolongés/purges faussées. Garde monotone
  minimale (ne jamais reculer `updated_at`, détecter un saut et le
  journaliser) ou limite assumée documentée.

## 5. Migration des données et bascule

- **Pas de données à migrer** : les jobs actuels vivent en mémoire ;
  la bascule ne convertit rien. Le risque n'est pas la conversion,
  c'est la **fenêtre de coexistence** : jobs mémoire en cours au
  moment de l'upgrade = perdus comme aujourd'hui (comportement
  actuel documenté, pas une régression), à annoncer dans les notes
  de version.
- **Phase ombre (recommandée avant bascule)** : flag
  `YOURCUT_JOBS_STORE=shadow` — le `JobManager` mémoire reste
  l'autorité, chaque transition est aussi écrite dans le store ;
  un comparateur hors-ligne vérifie l'équivalence (mêmes rejeux,
  mêmes conflits, aucun `uncertain` orphelin). Durée bornée, puis
  retrait du code ombre. Si l'ombre diverge, on ne bascule pas.
- **Bascule** : flag `YOURCUT_JOBS_STORE=on` (défaut après preuve),
  dispatcher par claim remplaçant le `submit` immédiat du pool :
  `job_start` crée (idempotent) puis réveille le dispatcher ;
  N workers claim → heartbeat → handler → `succeed/fail/
  mark_uncertain` selon `effect_started_at` et le type d'exception.
  `qa_report` (lecture seule, pur) est le premier kind branché ;
  les kinds à effet de bord seulement après §6.3.
- **Schéma v1 figé dès la bascule** : toute évolution ultérieure
  passe par migration pas à pas (§4), jamais par `CREATE TABLE IF
  NOT EXISTS` modifié en place.

## 6. Preuves exigées (evidence-based, par lot)

### 6.1 Équivalence au prototype
- Les 22 tests du prototype portés sur le module produit (adaptés
  aux écarts §4, chaque adaptation listée) + tests différentiels :
  même séquence d'opérations sur sim et produit → mêmes états.
- Tests existants `yourcut/mcp/tests/` (jobs, serveur) verts sans
  affaiblissement ; tout changement de contrat (§4) a son test.

### 6.2 Concurrence réelle (au-delà des threads du prototype)
- **Multi-processus** : N processus claim sur la même base, borne
  `max_running` jamais dépassée, aucun job claimé deux fois, aucune
  erreur `database is locked` non gérée sous charge.
- Deux instances serveur sur la même racine : comportement conforme
  à la décision §4 (refus ou claim partagé), jamais double reprise.
- Créations concurrentes même clé depuis 2 processus → 1 job.
- Charge longue : file pleine, purge en cours, heartbeat/progression
  throttlés — latence de `job_start/job_status` mesurée, pas supposée.

### 6.3 Reprise et crash (le cœur du branchement)
- `kill -9` du serveur pendant un handler **avant** effet →
  reprise `failed`/requeue selon kind ; **après** `effect_started_at`
  → `uncertain`, aucun renvoi, `job_status` l'explique en FR.
- Redémarrage propre avec jobs `queued/running/uncertain/terminaux`
  → états attendus, reprise idempotente (2e démarrage = 0 action).
- Rejeu après redémarrage, même clé/même payload (acteur stable
  §3.1) → même job, `replayed=True`, zéro ré-exécution prouvée par
  compteur d'effets du handler de test.
- Approbation expirée pendant l'attente en file → refus au claim,
  job `failed/approval_expired`, effet jamais parti.
- Base corrompue / tronquée / schéma plus récent / disque plein
  simulé → fail-closed, message opérateur, base intacte.
- Annulation d'un `running` avant/après effet : coopérative,
  aucun résultat partiel publié, état final cohérent avec
  `effect_started_at`.
- Preuve de bout en bout par un **client MCP réel** (pas seulement
  les tests unitaires) : `job_start → job_status → redémarrage
  serveur → job_status → rejeu`, sur Linux puis Windows/macOS
  (verrous de fichier et chemins diffèrent ; le prototype n'est
  prouvé que sous Linux).

## 7. Lots d'exécution proposés (chacun prouvé avant le suivant)

1. **Décisions §3** consignées (scope/acteur, emplacement, fusion
   v2, surface reconcile, rétentions) — aucun code avant.
2. **Module produit** `jobs_store.py` + schéma v1 + migrations +
   tests portés/différentiels (§6.1), non câblé au serveur.
3. **Dispatcher + heartbeat + annulation** dans `jobs.py` derrière
   flag, kind pur `qa_report` seul, preuves §6.2–6.3 (hors effet).
4. **Phase ombre** sur usage réel, comparateur, rapport de divergence.
5. **Bascule** défaut `on`, notes de version (perte des jobs mémoire
   à l'upgrade, nouvel état `uncertain`, clé 8..256 si retenu).
6. **Kinds à effet de bord** un par un, chacun avec sa preuve
   crash-après-effet et sa procédure de réconciliation opérateur.
7. **Retrait** du chemin mémoire et du code ombre, prototype gelé
   archivé selon le plan d'archivage des prototypes.

## 8. Rollback

- **Avant bascule (lots 2–4)** : flag `off` = retour mémoire
  intégral ; la base ombre est jetable (aucune autorité).
- **Après bascule, avant kinds à effet (lot 5)** : flag `off`
  possible mais **les jobs durables `queued/running` deviennent
  orphelins** : procédure = arrêter les claims, laisser finir ou
  annuler les `running`, exporter la liste des `queued` (outil
  opérateur), puis seulement repasser en mémoire. Jamais de
  bascule arrière silencieuse avec file non vide.
- **Après kinds à effet (lot 6)** : pas de rollback vers la mémoire
  sans traitement des `uncertain` en cours (ils exigent
  réconciliation, pas suppression). Rollback = version précédente
  **lisant le même schéma** ; un downgrade de schéma n'existe pas
  (refus propre, §4) : la compatibilité descendante se prépare en
  gardant le schéma v1 lisible par la version N-1 tant que le lot 6
  n'est pas stabilisé.
- **Données** : backup de la base avant chaque migration et avant
  toute procédure de rollback ; la restauration d'un backup ancien
  peut ressusciter des clés purgées (tombstones perdus) — ne
  restaurer qu'avec la liste des jobs créés depuis le backup, ou
  accepter et documenter le risque de rejeu.

## 9. Critic-loop — failles cherchées dans ce plan

- **Acteur éphémère (§3.1)** : faille la plus probable et la plus
  grave ; si elle n'est pas tranchée, tout le reste est décoratif.
- **SQLite = un seul écrivain** : progression + heartbeat + claims
  se sérialisent ; sans throttle (§4), un rendu long qui rapporte
  souvent peut affamer les `job_start`. Mesurer (§6.2), pas espérer.
- **`effect_started_at` repose sur la discipline des handlers** :
  un handler qui produit l'effet avant de poser le marqueur casse
  l'invariant. Mitigation : API handler qui impose l'ordre
  (`ctx.begin_effect()` avant l'appel moteur), revue par kind au
  lot 6, défaut `uncertain` au moindre doute.
- **Base dans un dossier synchronisé** (bundle partagé) : WAL +
  sync = corruption silencieuse ; d'où §3.2 hors bundle, à
  confirmer par test si l'utilisateur déplace la racine.
- **Purge trop agressive** : tombstone expiré = clé réutilisable =
  rejeu possible d'un vieil effet par un client qui réessaie tard ;
  rétentions §3.6 à dimensionner sur le délai de retry réel des
  clients, pas sur la taille de base.
- **Sécurité** : base en clair contenant params/résultats (chemins
  de projet, noms) — permissions `0600`, jamais jointe à un rapport
  de bug sans avertissement ; `job_id` comme sonde (§4) ; reconcile
  réservé à l'opérateur (§3.5).
- **Ce plan ne prouve rien** : il ordonne le travail. Les preuves
  du §6 restent à produire lot par lot ; en particulier
  multi-processus, crash réel et Windows/macOS sont aujourd'hui
  **non vérifiés** (prototype : threads, Linux, redémarrage simulé
  par fermeture/réouverture).

## 10. Limites de cette mission

Plan rédigé depuis le prototype, le `JobManager` actuel et ses
voisins lus le 2026-12-21 ; arbre de travail en mouvement (nombreux
fichiers modifiés/non suivis par d'autres agents) : les références
de fichiers peuvent bouger avant l'exécution. Aucune décision du §3
n'est prise ici — elles appartiennent au coordinateur/Nlox. Aucun
code, commit, push ni branchement MCP n'a été fait.
