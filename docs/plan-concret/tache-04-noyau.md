# Tâche 4/13 — Noyau `yourcut/core/` (checkpoint)

Skill : `root-cause-debugger` (reproduire → cause racine → corriger → non-régression).
Zone exclusive : `yourcut/core/` (bundle, migrations, snapshots, assets, journal).
Aucun commit/push. Modifications préexistantes du noyau préservées
(`confinement.py`, `idempotence.py`, `plan.py`, `tests/test_idempotence.py`,
`tests/test_noyau_durci.py` non touchés par cette tâche).

## Reproduction d'abord

Nouveau fichier `yourcut/core/tests/test_plan_concret_tache04.py` (23 tests).
Avant correction : **21 échecs/erreurs sur 22** (le 23e, garde migration
snapshot/assets/journal, ajouté en revue adversariale). Après : **23/23 OK**.

## Bugs corrigés (cause racine → correction)

### Symlinks ancêtre/dossier
- Racine du bundle/projet/registre elle-même symbolique acceptée partout
  (écriture hors emplacement désigné) → refus typé dans `bundle`
  (create/save/load/register/verify), `snapshots.SnapshotStore`,
  `assets.AssetRegistry`, `journal.Journal` (dossier parent),
  `migrations.migrate_file` (overlay). Les ancêtres **au-dessus** de la
  racine restent le choix de l'appelant (modèle `confinement.py` :
  racine canonique, aucun composant à la racine/en dessous traversé).
- Ancêtre interne symbolique d'un document à migrer
  (`documents/sub -> dehors`) : lecture/écriture hors bundle via staging
  → `_check_no_symlink_components` dans `_prepare_bundle_changes` et
  avant écriture staging.

### Verrous `save_bundle` multi-instance / écritures perdues
- `journal.file_lock` imbriqué même thread = deadlock → réentrance par
  thread (autres threads/processus attendent toujours).
- Fichier de verrou remplacé pendant l'attente : flock sur inode
  orphelin + second écrivain sur le nouvel inode → revérification
  d'inode après acquisition, relâche + réessai.
- Écriture pendant une migration de bundle perdue dans le backup ou
  écrasant le nouveau bundle → garde journal/verrou frère
  (`.<nom>.migration.json/.lock`) dans bundle (load/save/create),
  snapshots, assets, journal (disposition `history/`) ; `migrate_bundle`
  tient le verrou projet interne pendant tout l'échange ;
  `migrate_file` tient le même verrou que `save_bundle` (retiré à la fin
  s'il n'existait pas, aucun résidu).
- Écrivain périmé après échange de bundle à révision égale (migration
  sans bump de révision) → `save_bundle` compare l'inode du maître
  avant/après attente du verrou ; refus `ConflictError` sauf si
  `expected_hash` prouve la base lue.
- `save_bundle(non-dict)` = `AttributeError` → `BundleError` typée.
  Création sur racine/dossier interne non régulier : erreurs typées.

### Manifeste snapshot
- GC supprimait le blob (vieux, dédup) d'un manifeste jeune conservé →
  manifeste pendant ; le blob d'un manifeste jeune est protégé
  (compté `skipped_young`, sémantique des compteurs préservée).
- Pointeur nommé écrit avant `head.json` : crash = nom repointé sans
  commit → head (point de commit) d'abord, pointeur ensuite.
- `metadata`/payload JSON non exact (clés entières, tuples, NaN)
  convertis en silence, manifeste relu ≠ info retournée → validation
  JSON exacte, refus `SnapshotError` typé, rien d'écrit.
- Manifeste relu : champs stricts (ensemble exact), `metadata` non-dict
  masqué par `or {}` → `SnapshotCorrupt`.
- Noms réservés Windows (`con`, `prn`, `aux`, `nul`, `com1`… avec
  extension) et collision de casse (`Base`/`base`, même fichier
  Windows/macOS) → refus.

### Recover pendant migration
- `recover_bundle` pendant une migration du même processus supprimait
  le staging sous le migrateur (`_pid_alive` excluait le pid courant)
  → refus si bundle actif dans `_ACTIVE_BUNDLES` ; autre processus
  vivant déjà refusé par pid.
- Fenêtre de crash entre `os.rename(bundle, backup)` et l'écriture du
  journal `swapped-out` (phase encore `staged`, bundle absent) →
  `RecoveryError` manuelle ; recover tranche désormais par hashes
  ancien/nouveau (`_verify_bundle_state` before/after), pas par la
  phase seule : complétion ou rollback déterministe.
- Journal de migration trafiqué : validation stricte (motifs
  staging/backup exacts, versions entières non-booléennes, hashes
  `{before, after}` hex64, nom de bundle) ; journal/verrou/bundle
  symboliques refusés. `_release_lock` ne supprime plus le verrou
  d'autrui (`token=None`).
- `parse_document` : imbrication profonde = `RecursionError` →
  garde de profondeur 64, `InvalidProjectError` ; `dump_document`
  `TypeError` typée ; version déclarée booléenne refusée.

### Quota assets
- Révoqués exclus du quota alors que le fichier reste sur disque :
  import/révocation en boucle remplissait le disque → quota disque par
  fichier stocké unique du projet, révoqués inclus, dédup par
  `stored_name` (réimport même contenu = 0, y compris après révocation).
- Copie temporaire complète avant refus quota → préflight avant copie
  quand le hash approuvé est connu et le contenu nouveau ; contrôle
  final avant publication dans tous les cas (temp borné par la limite
  du kind, supprimé au refus).
- Registre trafiqué : champ `licence` manquant = `KeyError` à la
  lecture → ensemble de champs exact ; même `stored_name` avec
  taille/format incohérents (sous-déclaration contourant le quota) →
  refus ; clés JSON dupliquées refusées.

### Journal
- `commit(payload=[])` réécrit en `{}` → payload falsy préservé.
- Ligne à clés JSON dupliquées validée par le hash du dict parsé →
  corruption détectée. Payloads copiés en profondeur (append/lecture).

## Preuves

- Base avant tâche : `yourcut/core/tests` 286 OK + `test_migrations` 29 OK.
- Après : `python3 -m unittest discover -s yourcut/core/tests -t .`
  → **309 tests OK** (286 + 23 nouveaux) ;
  `yourcut.core.test_migrations` + `test_catalog` → 55 OK ;
  `compileall yourcut/core` OK.
- Consommateurs hors zone : `yourcut.mcp.tests.test_agent_loop_security`
  OK dans le lot ; `test_connexion_securite_qa` : 1 échec apparu
  **pendant** la tâche (liste `capabilities` du pairing, zone mcp
  modifiée concurremment par d'autres agents, hors périmètre ; vert en
  début de tâche, non causé par le noyau).

## Non vérifié / limites assumées

- Windows/macOS réels non testés (msvcrt, noms réservés, casse) :
  logique posée, preuve Linux seulement.
- Ancêtres au-dessus de la racine choisie par l'appelant non refusés
  (décision documentée ci-dessus) ; un lien planté là relève de
  l'appelant, pas du projet.
- Import asset sans hash approuvé : la copie temporaire (bornée par la
  limite du kind) précède le refus quota final ; seul le cas hash connu
  est préflighté sans copie.
- `migrate_bundle` crée le verrou projet interne s'il n'existait pas
  (même en no-op) : fichier fixture légitime du bundle, pas un résidu
  frère.
- Crash réel (kill -9) pendant l'échange non rejoué ici : fenêtres
  couvertes par fault_hook + simulation de la fenêtre rename/journal.
