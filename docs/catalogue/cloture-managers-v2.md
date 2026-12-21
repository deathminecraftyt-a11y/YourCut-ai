# Simulateur clôture managers v2 — dry-run intégral, refus si état différent

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/cloture_managers_v2/`
  + ce fichier. **Aucun renommage, aucune régénération, aucun archivage
  réels, aucun commit/push** : les fichiers réels
  (`docs/catalogue/agents/`, `docs/catalogue/managers/queue.json`,
  `docs/catalogue/slices-150.json`, `docs/catalogue/MATRICE-1320.md`)
  n'ont été que lus, et leur non-mutation est assertée par le test réel.
- Sources : `plan-cloture-managers.md`,
  `plan-corrections-cloture-managers.md`,
  `plan-corrections-qa-cloture.md` (le dernier remplace les instructions
  contraires des précédents), `renommage-rapports.md`,
  `queue-alignement-prototype.md`. Le simulateur compose les trois
  prototypes purs existants (`renommage_rapports`, `queue_alignement`,
  `validateur_matrice`) selon les portes G1–G6 corrigées, en mémoire.
- Nature : logique pure, aucune E/S (prouvé par test AST : imports
  limités à `hashlib/json/re/dataclasses/typing` + prototypes, aucun
  `open/eval/exec`). L'appelant fournit inventaire, slices, queue
  actuelle et matrice en mémoire.

## API

```python
from yourcut.catalogue.cloture_managers_v2 import (
    simuler_cloture, valider_manifeste, diagnostiquer_rollback,
    simuler_rollback_complet, ATTENTES_REELLES,
)

resultat = simuler_cloture(
    inventaire,            # {nom: octets} des 150 rapports, total
    slices_octets,         # octets exacts de slices-150.json
    queue_actuelle_octets, # octets exacts de managers/queue.json
    matrice_octets,        # octets exacts de MATRICE-1320.md
    horodatage_archive="20261221-163000-CET",  # Europe/Brussels, optionnel
)
resultat.ok                  # False dès le premier refus (fail-closed)
resultat.etapes              # trace G1..G6 : ok / refus / non_simulee
resultat.manifeste           # dict du plan G1 corrigé (hash triés par nom)
resultat.manifeste_sha256    # SHA de la sérialisation canonique
resultat.inventaire_apres    # inventaire renommé simulé (mémoire)
resultat.archive_simulee     # copie mémoire de la queue périmée
resultat.chemin_archive      # chemin daté simulé (None sans horodatage)
resultat.queue_simulee       # dict 150/0/0, ou None si refus — jamais partielle
resultat.queue_simulee_octets
resultat.verification        # preuves G6 relues sur les octets simulés
resultat.rollback_simule     # retour exact prouvé en mémoire
resultat.diagnostic_post     # phase diagnostiquée de l'état simulé post
resultat.resume()            # dict JSON (dry_run=True, execute_reel=False)
resultat.exiger_valide()     # lève ClotureRefuseeError (porte le résultat)
```

`valider_manifeste(manifeste, attentes, sha_attendu=...)` applique le
préambule P1-R1 : schéma exact, ancres extérieures (20 numéros mesurés,
formes canoniques `agent-N.json` → `agent-NNN.json` — ni `/` ni `..`
possibles —, hash constants queue/slices/matrice, hash mesurés des 20
sources), cohérence paires ↔ dicts de hash, SHA consigné au journal.
`diagnostiquer_rollback(inventaire_observé, queue_observée_ou_None,
manifeste, archive=...)` classe un état sans rien exécuter (ci-dessous).

## Portes simulées (mapping plans corrigés)

| Porte | Simulation | Refus si |
|---|---|---|
| G1 | formes strictes (octets, inventaire total 150), ancres extérieures, plan de renommage, manifeste construit + auto-validé ancré, validateur « avant » | queue/slices/matrice ≠ ancres mesurées, contenu d'une des 20 sources muté, non paddés ≠ 20 mesurés, parasite/manquant/non-octets, validateur avant ≠ `ok=False` + exactement 20 `nom_non_padde`, 150/1320 |
| G2 | renommage des 20 en mémoire | source encore présente, cible sans le hash de sa source, inchangé muté |
| G3 | `verifier_apres` hash par hash, dict de hash = manifeste, décodage UTF-8 gardé nommé, validateur « après » | permutation de contenus, `rapport.ok` faux, ≠ 150 fichiers / 1320 lignes |
| G4 | archivage simulé : copie mémoire de la queue périmée, chemin daté Europe/Brussels `queue-<jour>-perimee-88-62-0-<horodatage>.json` | compteurs ≠ 88/62/0, managers incohérents avec les compteurs, horodatage mal formé ou heure impossible, copie ≠ ancre |
| G5 | re-validation du manifeste ancré, **re-hash complet des 150 rapports + slices + matrice avant « écriture »** (P1-R2), queue régénérée, compteurs **et** hash des octets assertés avant écriture simulée (P1-1), structure 10×15, idempotence | tout contenu bougé depuis G1/G3, compteurs ≠ 150/0/0, hash ≠ `0185699b…`, structure ≠ zones `[1,15]…[136,150]`, `next_task` ≠ `audit qualité` partout |
| G6 | vérification post simulée : relecture des octets de queue simulés, compteurs/hash, hash après = manifeste, matrice inchangée, rollback complet prouvé en mémoire, diagnostic de l'état post | tout écart ci-dessus, phase diagnostiquée ≠ `apres_g5` |

Un refus arrête la simulation à sa porte : les suivantes sont
`non_simulee` dans la trace, `queue_simulee is None`, jamais de queue
partielle. Les ancres par défaut (`ATTENTES_REELLES`) sont l'état réel
mesuré ; un état différent — y compris déjà renommé, ou un `\n` ajouté
à une des 20 sources à ids inchangés — est refusé, pas absorbé. Les
hash des 130 rapports déjà canoniques ne sont pas ancrés dans les
attentes (aucun plan ne les publie) : ils le deviennent par le
manifeste G1 et son SHA, et le simulateur les re-vérifie à G3/G5/G6 et
dans le rollback.

## Rollback : diagnostic non destructeur + preuve mémoire

`diagnostiquer_rollback` rend une phase, un état cible nommé et des
actions ordonnées toutes `executee=False, destructif=False` :

- `avant_g2_ou_rollback_complet_fait` (20 sources, queue périmée) ;
- `g2_partiel` (k/20 en cible : reprise en avant préférée, ou inverse
  des paires faites, re-hash par paire) ;
- `apres_g2_avant_g5_hybride` (20 cibles, queue périmée : choix nommé
  reprise G4/G5 ou inverse complet, hybride jamais « stable ») ;
- `apres_g5` (20 cibles, queue attendue : en cas d'échec G6, ordre
  imposé préserver la fautive → restaurer l'archive atomiquement →
  restaurer tests/INDEX si bloc 2 → inverse des 20 par défaut →
  libération des zones au journal) ;
- `restauration_interrompue` (queue absente, archive conforme :
  relancer la restauration atomique) ;
- `inconnu_refus` / `manifeste_ou_inventaire_invalide` : paire
  incohérente, les deux noms présents (crash link/unlink possible :
  vérifier l'inode sur disque, que le simulateur ne voit pas),
  contenu muté après manifeste, parasite, queue d'un autre hash —
  arrêt, préserver les preuves, jamais de forçage.

`simuler_rollback_complet` prouve en mémoire le retour exact : inverse
des 20 sur l'inventaire après simulé = `hashes_avant` du manifeste
fichier par fichier, queue restaurée = archive simulée au hash ancré ;
refus si l'inventaire après diffère du manifeste (permutation comprise)
ou si l'archive n'est pas la queue périmée ancrée.

## Mesure réelle (2026-12-21, lecture seule)

```text
ok=True, dry_run=True, execute_reel=False, G1..G6 = ok
manifeste_sha256 : 428d8e9b1586fe14d35ce4cb3b9334851a0f1dcc9885a1831c8992087cfc87dc
renommages simulés : 20 (18, 22, 43, 44, 45, 51, 55, 63, 86..93, 95, 97, 98, 99), 130 inchangés
archive simulée : docs/catalogue/managers/archive/queue-2026-12-21-perimee-88-62-0-20261221-163000-CET.json
  sha256 142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7 (88/62/0)
queue simulée : 150 done / 0 missing / 0 invalid, 10 managers x 15
  sha256 0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385
vérification post simulée : compteurs relus [150,0,0], validateur ok
  150 fichiers / 1320 lignes, hash après = manifeste, slices
  c3d3b1dc…, matrice inchangée 822684af…, idempotence queue vraie
rollback simulé : ok, 150 fichiers au retour exact, queue restaurée 142778b5…
diagnostic post : phase apres_g5, 5 actions ordonnées, aucune exécutée
disque après mesure : noms inchangés, queue inchangée, managers/archive/ toujours absent
```

Le SHA du manifeste ci-dessus est celui de la sérialisation canonique
(`json.dumps(..., ensure_ascii=False, indent=1, sort_keys=True)`, sans
newline final) de l'état mesuré ce jour ; l'exécutant réel devra le
recalculer sur l'inventaire frais de G1 et consigner chemin + SHA au
journal — un écart avec cette valeur signale un état différent depuis
la mesure, donc arrêt et re-mesure, pas ajustement silencieux.

## Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.cloture_managers_v2.test_cloture_managers_v2
# 26 tests : 25 synthétiques OK, 1 réel ignoré
YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.cloture_managers_v2.test_cloture_managers_v2
# 26 tests OK, dont la mesure réelle ci-dessus (lecture seule,
# noms + queue + absence d'archive assertés inchangés)
```

Fixtures synthétiques pleine taille (150 rapports, 1320 ids, mêmes 20
numéros non paddés, queue périmée 88/62/0, attentes ancrées sur la
fixture) : clôture complète et déterminisme ordre-indifférent, refus
état différent (ancres réelles sur fixture, queue/slices/matrice mutés
d'un octet, source mutée à ids inchangés, manquant/parasite/non-octets,
déjà canonique, compteurs périmés faux en G4, horodatage invalide,
hash de queue attendue faux en G5), manifeste ancré (SHA absent/faux,
paire tronquée, source `../../…`, permutation de hash, ancre fausse),
rollback (phases avant/partiel/hybride/après G5/restauration
interrompue/inconnu, parasite, retour exact, archive fausse et
permutation refusées), entrées absurdes sans crash, pureté AST.
Non-régression des prototypes voisins relancée le même jour :
57 tests, OK (3 réels ignorés).

## Non fait / non vérifié

- Exécution réelle G0–G6 : réservation au journal, sauvegarde complète
  + restauration d'essai, manifeste persisté en création exclusive,
  renommage `link`+`unlink`, archivage, écriture atomique de la queue
  (mode 0660 préservé, fsync), mise à jour des tests réels et
  d'`INDEX.md`, rapport de clôture, libération des zones — gestes
  coordonnés ultérieurs, hors simulateur. Le simulateur ne voit ni
  inodes, ni modes, ni symlinks, ni processus écrivains : l'appelant
  réel doit fournir l'inventaire total `iterdir()` (fichiers réguliers
  non-symlinks) comme le test réel, et re-hasher à chaque porte réelle.
- Le chemin d'archive simulé suppose l'horodatage fourni par
  l'appelant ; la collision sur disque (`test ! -e`) reste à l'exécutant.
- Commit/push, intégration dans `queue_manager.py`, régénération de
  `MATRICE-1320.md` : décisions séparées, après clôture prouvée.
