# Tâche 4b — Crash réel kill -9 du noyau (checkpoint)

Suite de `tache-04-noyau.md` (fenêtres simulées par `fault_hook`) :
ici un **vrai processus enfant est tué par SIGKILL** (aucun nettoyage,
aucun `finally`) aux fenêtres critiques, puis recover/retry vérifié.
Zone exclusive `yourcut/core/`. Aucun commit/push.
Nouveau fichier `yourcut/core/tests/test_plan_concret_tache04b_crash.py`
(14 tests, dont 7 fenêtres de migration en sous-tests).

Méthode : l'enfant se met en pause déterministe au point visé
(monkeypatch dans l'enfant seul : `os.replace`, `fault_hook`,
`_write_journal`, `copytree`, `_write_head`, hash de copie…), signale
le parent par fichier, le parent envoie SIGKILL et prouve
`returncode == -9`. Le kill et l'état disque sont réels ; seule la
fenêtre est choisie, pas simulée.

## Reproduction d'abord

Avant correction : **6 échecs + 1 erreur** (le 7e, harnais copytree).
L'état commité survivait partout (ancien complet ou nouveau complet,
jamais mixte) — les pertes étaient périphériques mais réelles :

- temporaire maître orphelin après kill avant `os.replace` du save ;
- temporaire blob orphelin après kill pendant `SnapshotStore.commit` ;
- pointeur nommé perdu après kill entre head (point de commit) et
  écriture du pointeur : head v2 commité mais `get_snapshot(nom)` en
  échec ;
- temporaire d'import asset orphelin après kill pendant la copie ;
- fichier asset publié mais non enregistré (kill entre publication et
  enregistrement) invisible pour le quota : des crashs répétés
  remplissaient le disque hors quota ;
- orphelin stocké sans registre (premier import tué après
  publication) également invisible pour le quota.

## Corrections (cause racine → correction)

- **Balayage sous verrou** : tout écrivain tient son verrou pendant
  l'écriture atomique, donc un temporaire présent à l'acquisition est
  forcément orphelin d'un crash. Balayés : `.yourcut.json.*.tmp`
  (`save_bundle`/`create_bundle` sous verrou projet, et
  `migrate_bundle` sous verrou interne pour ne pas le recopier dans
  le nouveau bundle), `.*.tmp-*` sous `history/` (commit/create/
  restore snapshot sous verrou — hors GC, un `gc(dry_run=True)` ne
  supprime toujours rien), `.tmp-*` assets et `.registry-*`
  (registre assets, à chaque accès verrouillé = recover à
  l'ouverture).
- **Pointeur nommé post-head** : head nomme le snapshot commité et le
  manifeste (écrit avant head) prouve le contenu → lecture/liste/
  restore du nom via head si le pointeur est absent
  (`_head_named_info`, vérifie snapshot_id + payload_hash) ;
  réparation persistée au prochain write verrouillé, seulement si le
  pointeur est absent (un pointeur repointé explicitement n'est
  jamais écrasé, un pointeur corrompu reste fail-closed). Effet de
  bord correct : re-commit du même nom avec un autre contenu après
  ce crash est refusé `SnapshotNameExists` au lieu de repointer en
  silence.
- **Quota disque assets** : les octets non référencés sur disque
  (temporaires + fichiers stockés orphelins) comptent dans le quota.
  Un fichier stocké non référencé est balayé si un registre existe
  (import tué entre publication et enregistrement) ; sans registre
  il est conservé (peut être la seule trace d'assets) mais compté.
  Le temporaire de l'import courant est exclu du comptage (c'est
  l'entrant, pas un orphelin — double comptage attrapé par les
  tests), de même l'orphelin de même hash que l'import préflighté.

## Fenêtres kill -9 rejouées (toutes : ancien OU nouveau complet)

- **Save** : avant replace → ancien (rév. 1) lisible, retry OK
  (verrou libéré par la mort du processus), aucun temp restant ;
  après replace → nouveau (rév. 2), save suivant rév. 3.
- **Migration** : phases `journal`, copie staging en cours
  (staging partiel), `staged` → recover `discarded-staging`, ancien
  complet, projet ré-éditable ; fenêtre rename→journal
  `swapped-out` (journal en retard d'un rename, bundle absent),
  `swapped-out`, fenêtre rename→journal `swapped-in`, `swapped-in`
  → recover `completed`, nouveau complet, backup = ancien entier
  intact (média + sentinelle vérifiés). Recover idempotent
  (`none`), aucun résidu journal/verrou/staging. **Kill pendant
  recover lui-même** (après rename staging→bundle, journal encore
  présent) → second recover `completed`, sans perte.
- **Snapshot** : avant head → head/noms anciens, retry du commit
  nommé OK ; après head avant pointeur → head nouveau + nom lisible,
  listé, pointeur réparé au write suivant ; pendant écriture blob
  (temp écrit, replace pas fait) → head ancien, temp balayé au
  commit suivant.
- **Assets / quota temporaire borné** : préflight hash connu →
  refus quota **sans aucune copie** (`_copy_to_temp` piégé pour
  prouver) ; hash inconnu → copie puis refus, temp supprimé, rien
  de stocké ; copie d'un fichier qui grossit → borne = limite du
  kind, temp supprimé ; kill pendant copie de 3 Mio (limite/quota
  4 Mio) → temp orphelin ≤ limite, rien d'enregistré, réouverture
  balaye, retry dans le quota ; kill après publication avant
  enregistrement → orphelin balayé à la réouverture, asset précédent
  intact, retry compté exactement une fois (quota plein ensuite
  refusé) ; orphelin sans registre → compté dans le quota, non
  supprimé à l'aveugle.

## Preuves

- `python3 -m unittest yourcut.core.tests.test_plan_concret_tache04b_crash`
  → **14 tests OK** (~23 s : fsync réels + processus enfants).
- Non-régression : `python3 -m unittest discover -s yourcut/core/tests -t .`
  → **323 tests OK** (309 de la tâche 4 + 14 nouveaux) ;
  `yourcut.core.test_migrations` + `test_catalog` → 55 OK ;
  `compileall yourcut/core` OK.
- Fichiers touchés par cette tâche : `yourcut/core/bundle.py`,
  `migrations.py`, `snapshots.py`, `assets.py`, nouveau test 04b,
  ce checkpoint. (Les autres modifications `yourcut/core/` présentes
  dans le working tree préexistent : tâche 4 / agents concurrents.)

## Non vérifié / limites assumées

- Linux seulement : SIGKILL, flock, noms de temporaires ; Windows/
  macOS (msvcrt, verrous) non rejoués.
- Coupure électrique / perte du cache disque non testée : kill -9
  prouve l'absence de nettoyage applicatif, pas la durabilité fsync
  du matériel (les fsync existent : temp, replace, dossier).
- Fenêtres choisies par pause déterministe dans l'enfant ; un kill à
  un instant arbitraire entre deux instructions n'est pas énuméré
  exhaustivement (les points choisis sont les frontières
  d'atomicité : replace, renames d'échange, head, publication).
- Fichiers inconnus (hors motifs gérés `.tmp-*`/stocké par hash)
  dans `assets/` ou `history/` : ni balayés ni comptés (le GC
  snapshot les rapporte `skipped_unknown`, inchangé).
