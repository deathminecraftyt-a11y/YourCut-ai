# Alignement queue_manager ↔ catalogue — prototype logique pure

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/queue_alignement/`
  + ce fichier. `docs/catalogue/queue_manager.py`,
  `docs/catalogue/managers/queue.json` et les rapports
  `docs/catalogue/agents/*.json` **non touchés** (lecture seule pour la
  mesure). Aucun commit.
- Nature : logique pure, aucune E/S (vérifié par grep : ni `open`, ni
  `os.*`, ni `Path`/`shutil`/`write` dans `alignement.py`). L'appelant
  fournit l'inventaire et les tranches en mémoire ; la queue régénérée
  est retournée, jamais écrite par le prototype.

## Cause racine (reproduite avant de coder)

`queue_manager.py` ne cherche que `agent-{n:03d}.json` (paddé). Les 20
rapports présents mais non paddés (`agent-18.json`, `agent-22.json`,
`agent-43/44/45`, `agent-51`, `agent-55`, `agent-63`, `agent-86…93`,
`agent-95`, `agent-97/98/99`) lui sont invisibles et comptés
« manquants ». En plus, `managers/queue.json` réel est périmé :
**88 terminés / 62 manquants / 0 invalide**, alors que les 150 rapports
existent et que le contenu de chacun est conforme à sa tranche de
`slices-150.json` (ids exacts, 1 320 ids uniques). Même relancé tel
quel, `queue_manager.py` ne verrait que 130/150 à cause des noms.
L'alignement exige donc d'abord le renommage canonique (prototype
`renommage_rapports`, dry-run), puis une régénération qui refuse toute
ambiguïté au lieu de la miscount silencieusement.

## API

```python
from yourcut.catalogue.queue_alignement import regenerer_queue

resultat = regenerer_queue(inventaire, tranches)
# inventaire : {nom: contenu bytes|str} ou [(nom, contenu), …]
# tranches   : liste au format slices-150.json [{agent, features[{id}]}]
resultat.ok              # False dès le premier refus (fail-closed)
resultat.queue           # dict au format exact de queue_manager.py,
                         # ou None si refus — jamais de queue partielle
resultat.erreurs         # (ErreurAlignement(code, fichier, message), …)
resultat.resume()        # dict JSON : compteurs, queue_sha256, erreurs
resultat.exiger_valide() # la queue, ou lève QueueAlignementRefuseError
```

Format de queue inchangé par rapport à `queue_manager.py` : 10
managers, zones de 15 agents, clés `manager`, `zone_agents`, `done`,
`missing_reassigned_next`, `invalid_to_fix`, `next_task`
(`audit qualité` / `relancer agents manquants/invalides`), puis
`agents_done` / `agents_missing` / `agents_invalid`. Remplacement
direct possible le jour de l'intégration coordonnée.

## Règles (fail-closed)

| Règle | Détail |
|---|---|
| Noms | seuls `agent-NNN.json` paddés sur 3 chiffres, numéros 1–150. Non paddé (`nom_non_padde`, avec le nom attendu dans le message), sur-paddé (`agent-0018`), casse/extension, chemin (`agents/…`, `../…`), hors plage (`agent-000`, `agent-151`) = **refus total**, `queue is None` |
| Doublons | même nom deux fois (`doublon_nom`, représentable via la forme liste de paires), même numéro porté par deux fichiers (`agent-18` + `agent-018` → `doublon_numero` + `nom_non_padde`) = refus |
| Tranches | exactement les agents 1–150 une fois chacun, `features` non vides, ids entiers uniques dans la tranche et globalement (`doublon_id_tranche`) ; référence incohérente = refus, on ne régénère pas sur du sable |
| États légitimes | sémantique `queue_manager.py` conservée : absent = `missing_reassigned_next` dans sa zone ; présent mais JSON illisible / forme inattendue / ids ≠ tranche = `invalid_to_fix` ; ids exactement conformes = `done` |
| Durcissement | un id doit être un `int` : `"5"`, `5.0`, `True` (acceptés par le `int(...)` de `queue_manager.py`) comptent invalide, pas terminé |
| Pureté | entrées non mutées, résultat indépendant de l'ordre de l'inventaire et des tranches, entrées absurdes = erreurs nommées, aucun crash |

## Mesure réelle (2026-12-21, lecture seule)

```text
inventaire réel (150 fichiers)  : ok=False, queue=None,
  20 erreurs nom_non_padde (les 20 noms ci-dessus), aucune autre
simulation en mémoire du renommage canonique (clés agent-18 -> agent-018,
  aucun fichier renommé)        : ok=True, agents_done=150,
  agents_missing=0, agents_invalid=0, 10 managers × 15 done,
  next_task="audit qualité" partout
  queue_sha256 (sérialisation indent=1 comme queue_manager.py) :
  0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385
queue réelle managers/queue.json : 88/62/0 (périmée), SHA-256
  142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7
  identique avant et après la mesure — non touchée
```

Conclusion d'alignement : le catalogue est réellement à **150/150
terminés** côté contenu ; il ne manque que le renommage coordonné des
20 noms, après quoi cette régénération produit la queue 150/150 sans
changer une donnée. Tant que les noms ne sont pas canoniques, le
prototype refuse plutôt que de publier une queue fausse (130 ou 88).

## Tests

```bash
python3 -m unittest yourcut.catalogue.queue_alignement.test_queue_alignement
# 14 tests : 13 fixtures OK, 1 réel skipped
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
  yourcut.catalogue.queue_alignement.test_queue_alignement
# 14 tests OK, dont la mesure réelle ci-dessus (lecture seule,
# hash de managers/queue.json vérifié inchangé)
```

Fixtures : 150/150 et format exact, ordre indifférent, entrées non
mutées, formes de rapport (`[...]`, `features`, `entries`, bytes),
manquant réassigné dans sa zone, 5 invalides types, refus des 20 non
paddés réels un par un, doublons nom/numéro, 9 formes de nom refusées,
contenu non-texte, 6 incohérences de tranches, entrées absurdes.

## Non fait / à coordonner (hors prototype)

- Renommage réel des 20 rapports et régénération/écriture de
  `managers/queue.json` : gestes coordonnés, pas ce prototype.
- Intégration dans `queue_manager.py` (remplacer sa boucle par
  `regenerer_queue` + écriture) : décision d'intégration, format déjà
  compatible.
