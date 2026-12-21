# Tâche 4c — Durabilité coupure électrique du noyau (checkpoint)

Suite de `tache-04-noyau.md` et `tache-04b-crash.md` (kill -9 prouvé,
coupure électrique explicitement non testée). Zone exclusive
`yourcut/core/`. Aucun commit/push.
Nouveau module `yourcut/core/durability.py`, nouveau test
`yourcut/core/tests/test_plan_concret_tache04c_durabilite.py` (20 tests).

Principe : kill -9 ne perd que le processus ; une coupure perd tout ce
qui n'est pas fsyncé — (1) contenu du temporaire **avant**
replace/link/rename, (2) entrée du dossier **après** publication,
(3) entrées des dossiers parents nouvellement créés (chaîne).
`durability` centralise : `fsync_fd` (F_FULLFSYNC macOS si dispo),
`fsync_dir`/`fsync_dir_fd`, `fsync_chain(path, stop)`,
`ensure_dir` (création + fsync des parents, rollback des dossiers
créés si un fsync échoue pour qu'un retry re-fsynce).
Politique d'erreur : un échec E/S réel (EIO…) **propage en erreur
typée du module** — jamais un succès non durable silencieux ; seuls
les « non supporté » (EINVAL/ENOTSUP/EOPNOTSUPP/ENOSYS, Windows pour
les dossiers) sont tolérés, atomicité conservée, durabilité alors
non garantie sur ce support. Issue honnêtement inconnue quand le
fsync échoue après le replace : le nouveau contenu est visible,
l'appelant sait qu'il doit relire (testé pour le maître bundle).

## Reproduction d'abord

Avant correction : **16/16 échecs/erreurs** (fsync réels observés via
`/proc/self/fd`, EIO injecté sur les fsync de dossier). Après :
**20/20 OK** (4 tests adversariaux ajoutés en revue).

## Audit par chemin d'écriture (avant → après)

| Chemin | Avant | Après |
|---|---|---|
| `bundle._atomic_write` (maître) | fsync fichier, replace, fsync dossier **avalé** (EIO = succès) | + fsync racine **et son parent**, EIO → `BundleError` |
| `bundle.create_bundle` | mkdirs sans fsync, `journal.touch()` sans fsync | `ensure_dir` (chaîne créée fsyncée), journal créé O_EXCL + fsync fichier + fsync `history/` |
| `snapshots._atomic_write` (blob/manifeste/head/pointeur) | fsync fichier, replace, fsync dossier avalé ; shard parent jamais fsyncé | chaîne dossier→`history/` ; `_ensure_internal_dirs` fsync `history/`→racine→parent |
| snapshot dédup blob/manifeste | référencé par head sans aucun fsync | fsync chaîne du shard avant le commit head |
| `assets._publish_temp` (link) | **aucun fsync du dossier assets** : registre durable pouvait pointer sur une entrée perdue | fsync `assets/` après link/dédup, **avant** enregistrement ; EIO → `AssetError` |
| `assets._save_locked` (registre) | chmod après fsync, fsync racine avalé | chmod avant fsync, chaîne racine→parent, EIO typé |
| assets init | mkdirs + chmod 0700 sans fsync | `ensure_dir`, chmod confirmé par fsync du dossier |
| `journal` append/truncate | fsync fichier, fsync dossier avalé, parent seul | chaîne `history/`→racine, EIO → `JournalError`, `ensure_dir` à l'ouverture |
| `confinement.open_write` POSIX | fsync fichier, **aucun fsync de dossier** après link/rename ; dossiers créés non confirmés | fsync du fd épinglé après publication + fsync de chaque parent pendant la descente créatrice ; EIO → `ConfinementError(durability_failed)` |
| `confinement` repli non-POSIX | **ni fsync fichier ni dossier** | fsync fichier, replace, chaîne jusqu'à la racine approuvée |
| `migrations._atomic_write_bytes`/backup | copymode après fsync, fsync dossier avalé | copymode avant fsync, EIO → `MigrationError` |
| `migrations._fsync_tree` (staging) | parents avant enfants | enfants avant parents (bottom-up) |
| verrou migration | fsync fichier, entrée non confirmée ; échec = fuite `_ACTIVE_BUNDLES` | fsync parent, nettoyage complet en cas d'échec |
| nettoyage d'erreur migration | journal retiré sans confirmer le rollback : coupure = journal parti, rename perdu, bundle « absent » sans recover possible | fsync parent **avant** retrait du journal ; si échec, journal conservé et `recover_bundle` tranche le cas « rollback fait, phase en retard » par les hashes (`rolled-back`) |
| `catalog --out` | `write_text` direct : tronqué possible, aucun fsync, traceback si E/S | temporaire + fsync + replace + chaîne dossier→parent, erreur → code 2 |
| balayages d'orphelins (bundle/snapshots/assets) | unlink sans fsync | fsync du dossier au mieux (ressuscité = rebalayé/compté, jamais critique) |
| `operations/plan/idempotence/semantic/read_tools` | aucune écriture disque | inchangé (vérifié par grep) |

Déjà corrects avant, conservés : ordre blob→manifeste→head→pointeur,
journal de migration fsyncé avant chaque rename d'échange, fsync
parent après chaque rename, GC snapshot fsync après unlink (devient
typé), contenu toujours fsyncé avant publication partout.

## Preuves

- `python3 -m unittest yourcut.core.tests.test_plan_concret_tache04c_durabilite`
  → **20 tests OK** (observation des vrais `os.fsync` + EIO injecté
  par dossier, ordre link→fsync, chaînes de parents, dédup, repli
  non-POSIX forcé, rollback `ensure_dir`, verrou migration sans
  résidu après EIO, recover phase en retard).
- Non-régression : `python3 -m unittest discover -s yourcut/core/tests -t .`
  → **343 tests OK** (323 de 04/04b + 20 nouveaux, ~39 s) ;
  `yourcut.core.test_migrations` + `test_catalog` → 55 OK ;
  `compileall yourcut/core` OK. Tous les `os.fsync` du noyau sont
  désormais dans `durability.py` (grep).
- Fichiers touchés par cette tâche : `yourcut/core/durability.py`
  (nouveau), `bundle.py`, `snapshots.py`, `assets.py`, `journal.py`,
  `confinement.py`, `migrations.py`, `catalog.py`, nouveau test 04c,
  ce checkpoint. (`idempotence.py`/`plan.py` modifiés dans le working
  tree : préexistant, non touchés ici.)

## Limites coupure électrique (assumées, non prouvées)

- **Aucune vraie coupure rejouée** : pas de VM tuée, pas de disque
  retiré, pas de `dm-flakey`/chaos. La preuve est par construction
  (ordre fsync observé + injection EIO), pas par perte de cache
  réelle. Un test type « écrire, couper la VM sans sync, redémarrer,
  vérifier ancien-ou-nouveau » reste à faire hors de cette machine.
- **Windows** : fsync de dossier impossible en Python stdlib
  (faudrait `CreateFile`+`FlushFileBuffers` ctypes, non testé) →
  no-op documenté ; le fsync fichier vaut `FlushFileBuffers`, donc
  contenu durable, entrées de dossier au bon vouloir NTFS.
- **macOS** : `F_FULLFSYNC` demandé quand disponible, non testé sur
  Mac réel ; repli `fsync` (ne vide pas le cache disque) sinon.
- Support sans fsync de dossier (réseau/cloud/exFAT…) : toléré,
  atomicité conservée, durabilité coupure **non garantie** là.
- Un support qui ment sur ses fsync (cache volatile non protégé)
  reste hors de portée logicielle.
- Frontières de chaîne : on confirme jusqu'à la racine du
  bundle/projet et son parent (snapshots/assets/journal/bundle),
  jusqu'à la racine approuvée (confinement), ou les dossiers
  **créés par nous** (`ensure_dir`). Les ancêtres au-dessus,
  préexistants et choisis par l'appelant, ne sont pas re-fsyncés à
  chaque écriture ; un dossier créé à l'instant par un autre
  programme puis jamais flushé peut encore disparaître avec tout
  son contenu, fsyncs internes compris.
- Fichiers de verrou (`.yourcut.json.lock`, journal.lock…) : entrée
  confirmée par le fsync du dossier de l'écriture suivante quand il
  y en a une ; leur disparition seule après coupure est sans perte
  (recréés, flock libéré par la mort des processus).
- Liens symboliques copiés dans le staging de migration : entrée
  confirmée par le fsync du dossier parent, cible externe non
  fsyncée (pas à nous).
- Coût : quelques fsync de dossier supplémentaires par commit
  (chaînes bornées, profondeur du bundle) ; suite core complète
  ~39 s contre ~23 s pour le seul fichier crash 04b auparavant —
  pas de mesure de latence par opération sur disque réel lent.
