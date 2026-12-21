# Audit queue_manager — alignement noms paddés (lecture seule)

- Date : 2026-12-21. Zone exclusive : ce fichier. **Aucun code modifié,
  aucun renommage, aucune régénération, aucun commit/push.**
  `queue_manager.py` n'a **pas été exécuté** (il écrit
  `managers/queue.json`) : sa logique a été rejouée en mémoire, lecture
  seule. Méthode : skill `root-cause-debugger` (reproduire, éliminer les
  hypothèses, cause racine, plan de non-régression).
- Sources : `docs/catalogue/queue_manager.py` (33 lignes, SHA-256
  `4418bcd62e6838e47ddf0468cafea5bae485df54e46cd8dcdfab1c7add96eeff`),
  `queue-alignement-prototype.md`, `cloture-managers-v2.md`,
  `yourcut/catalogue/queue_alignement/`, tests réels voisins.

## Verdict

Le désalignement a **deux causes distinctes, pas une** :

1. **Noms non paddés invisibles** : `queue_manager.py:13` ne cherche que
   `agent-{n:03d}.json`. Les 20 rapports présents sous forme non paddée
   sont comptés « manquants » alors que leur contenu est conforme.
2. **Queue périmée** : `managers/queue.json` sur disque (88/62/0,
   SHA-256 `142778b5…dc1a7`) date d'avant l'arrivée de 42 rapports ;
   même sans le problème de noms, il ne reflète plus le catalogue.

Le contenu, lui, est sain : 150 rapports, ids conformes aux tranches
`slices-150.json` (150 tranches ordonnées 1–150, 1 320 ids, vérifié en
lecture seule ce jour). La clôture (renommage canonique + régénération
fail-closed, déjà simulée G1–G6) suffit ; `queue_manager.py` n'a besoin
d'aucun correctif pour *produire* la bonne queue après renommage, mais
il reste **dangereux à relancer avant** et **muet en cas d'anomalie
après** (voir défauts). Le patch minimal recommandé branche le
prototype `regenerer_queue` à la place de sa boucle, après clôture.

## Reproduction (mémoire, 2026-12-21)

```text
logique queue_manager rejouée sur l'inventaire réel :
  (done=130, missing=20, invalid=0)
  missing = [18, 22, 43, 44, 45, 51, 55, 63, 86, 87, 88, 89, 90, 91,
             92, 93, 95, 97, 98, 99]   ← exactement les 20 non paddés
inventaire réel : 150 fichiers, 130 paddés + 20 non paddés
  (agent-18/22/43/44/45/51/55/63/86…93/95/97/98/99.json)
queue sur disque : 88 done / 62 missing / 0 invalid (périmée)
après renommage simulé des clés : 150 noms paddés présents
queue attendue après clôture : 150/0/0, SHA-256 0185699b…2385
  (cloture-managers-v2.md, mesure G1–G6)
tests synthétiques relancés : queue_alignement + cloture_managers_v2
  = 40 tests OK (2 réels ignorés, opt-in YOURCUT_CATALOGUE_REEL=1)
hash queue.json et queue_manager.py inchangés après l'audit
```

## Hypothèses éliminées

| Hypothèse | Verdict |
|---|---|
| Rapports réellement absents | Non : 150 fichiers présents, les 20 « manquants » existent sous nom non paddé |
| Contenu non conforme (ids ≠ tranches) | Non : 0 invalide dans la simulation, validateur = 20 erreurs toutes `nom_non_padde`, 1 320 ids uniques |
| Tranches incohérentes | Non : `slices-150.json` = 150 tranches, agents 1–150 dans l'ordre, 1 320 ids |
| Queue à jour mais mal lue | Non : 88/62/0 ≠ 130/20/0 simulé ≠ 150/0/0 réel ; elle est simplement ancienne |
| Bug d'arrondi/zone dans les managers | Non : zones 10×15 correctes, les manquants simulés tombent dans les bonnes zones |

Cause racine : **convention de nommage non appliquée à l'écriture des
20 rapports** (producteurs hors `queue_manager`), combinée à un
consommateur qui **ne signale pas** l'anomalie — il la convertit en
« manquant », indiscernable d'une vraie absence. `build_matrix.py:15`
(glob `agent-*.json`) voit ces 20 fichiers : les deux outils divergent
donc silencieusement sur le même arbre.

## Défauts de queue_manager.py (lecture, par gravité)

1. **Faux manquants silencieux** (l.13-15) : tout nom non canonique
   (non paddé, sur-paddé `agent-0018`, casse, extension) = « manquant »,
   sans diagnostic. C'est le défaut qui a produit le désalignement.
2. **Parasites invisibles** : il ne liste jamais `agents/` ; un fichier
   en trop, un doublon `agent-18.json` + `agent-018.json`, un
   `agent-151.json` ne sont ni vus ni signalés. Le prototype refuse ces
   cas (`doublon_numero`, hors plage).
3. **Écriture avant verdict, toujours code retour 0** (l.28-33) : la
   queue est écrasée puis les compteurs affichés ; manquants/invalides
   ne font pas échouer le processus. Un automatisme ne peut pas
   distinguer 150/0/0 de 88/62/0 sans parser la sortie. C'est pourquoi
   le plan de clôture a retiré la voie de repli `queue_manager.py`.
4. **Écriture non atomique** (l.31) : `write_text` direct sur
   `queue.json`, pas de temporaire + `os.replace`, pas de fsync, mode
   non préservé ; un crash en cours d'écriture laisse une queue tronquée.
5. **Coercition d'ids laxiste** (l.19) : `int(r["id"])` accepte `"5"`,
   `5.9` (tronqué en 5) et `True` (1) — vérifié en mémoire. Un rapport
   aux ids typés faux peut être compté « done ». Le prototype exige un
   vrai `int`.
6. **Aucune validation des tranches** : longueur, ordre, doublons
   d'agents/ids supposés ; `zone[0]`/`zone[-1]` (l.23) plantent ou
   mentent si `slices-150.json` change de forme. Zones découpées par
   position, pas par numéro d'agent.
7. **Erreurs avalées** (l.21-22) : `except Exception` → « invalide » sans
   cause (JSON cassé, permission, encodage, forme inattendue confondus).
   `read_text()` sans `encoding="utf-8"` dépend de la locale.
8. **Divers** : `collections` importé inutilisé ; racine par
   `parents[2]` fragile si le script bouge ; symlinks suivis sans
   contrôle (`exists()`/`read_text()`) ; pas de mode `--check` lecture
   seule, donc impossible à tester sans écrire — de fait, **aucun test
   du dépôt n'exécute ni n'importe `queue_manager.py`** (grep
   `test_*.py` : 0 occurrence).

Ce qui est correct et à préserver : format de sortie (10 managers,
zones de 15, clés `done`/`missing_reassigned_next`/`invalid_to_fix`/
`next_task`, compteurs globaux), sérialisation `indent=1` sans newline
final (d'où le SHA attendu `0185699b…`), sémantique absent = réassigné
dans sa zone. Le prototype reproduit ce format à l'identique.

## Impacts tests

Défaut d'abord : les tests réels sont **opt-in**
(`YOURCUT_CATALOGUE_REEL=1`, ignorés en CI par défaut) — un renommage
sans mise à jour passerait donc au vert en CI et ne rougirait que le
jour où quelqu'un lance les réels. À mettre à jour **dans le même geste
coordonné que la clôture** (bloc 2 des plans), pas après coup :

| Test réel | Avant clôture | Après clôture si non mis à jour | Mise à jour requise |
|---|---|---|---|
| `queue_alignement` `test_reel_refus_non_paddes_puis_150_sur_150_simule` | refus 20 `nom_non_padde`, puis 150 simulé | **rouge** : attend `ok=False`, obtient `ok=True` | attendre `ok=True` direct, 150/0/0, `queue_sha256 == 0185699b…`, hash disque = hash régénéré |
| `renommage_rapports` `test_plan_reel_20_renommages…` | 130 inchangés + 20 paires | **rouge** : 150 inchangés, 0 paire | attendre 0 renommage (idempotence post-clôture) ou retirer le test réel |
| `validateur_matrice` `test_catalogue_reel` | tolère ≤20 `nom_non_padde` | **vert mais aveugle** : vert avant et après, ne prouve pas la clôture | resserrer : `rapport.ok` vrai, 0 erreur (retirer la tolérance) |
| `cloture_managers_v2` `test_mesure_reelle_lecture_seule` | simule G1–G6 sur l'état pré-clôture ancré | **rouge par conception** : refus « état différent » (ancres 88/62/0, 20 sources) | archiver comme preuve historique ou re-ancrer sur l'état post ; les 25 synthétiques restent verts |
| `matrix_builder_v2` test réel | 20 `nom_non_padde`, `markdown=None` | **rouge** : produit la matrice | attendre succès 150/1 320 ; vérifier égalité avec `MATRICE-1320.md` régénérée si régénération décidée |
| Tests synthétiques (tous prototypes) | fixtures en mémoire | inchangés, verts (40 relancés ce jour, OK) | aucune ; ajouter la non-régression du patch ci-dessous |

Aucun test ne couvre `queue_manager.py` lui-même : le patch minimal doit
en ajouter (voir plan), sinon le nouvel alignement repose sur le seul
prototype déjà testé — acceptable si le script devient un mince
enveloppeur, à condition de tester l'enveloppe (refus = pas d'écriture
+ code retour ≠ 0 ; succès = octets attendus).

## Plan patch minimal (après clôture prouvée, geste séparé)

Préalable non négociable : clôture réelle G0–G6 exécutée et vérifiée
(20 renommages, queue 150/0/0 au SHA `0185699b…`, archive de la queue
périmée, tests réels mis à jour ci-dessus). **Ne pas patcher avant** :
tant que les noms ne sont pas canoniques, le script actuel relancé
écraserait la queue par un faux 130/20/0.

Option écartée : faire accepter les deux formes de noms à
`queue_manager.py`. Elle perpétue la non-convention, crée l'ambiguïté
doublon (`agent-18` + `agent-018` : lequel gagne ?) et diverge du
validateur et de `matrix_builder_v2`, fail-closed sur les noms
canoniques. La correction est dans les noms, pas dans la tolérance.

Patch recommandé — remplacer la boucle par le prototype, garder le
format et le point d'entrée :

1. `queue_manager.py` devient un enveloppeur d'E/S (~40 lignes) :
   inventaire **total** de `agents/` via `iterdir()` (fichiers réguliers
   non-symlinks, refus sinon), lecture `slices-150.json` en
   `encoding="utf-8"`, appel
   `yourcut.catalogue.queue_alignement.regenerer_queue(inventaire, tranches)`
   (ajout de la racine du dépôt à `sys.path`, déjà calculée l.7).
2. **Refus = rien d'écrit, code retour ≠ 0**, erreurs nommées sur
   stderr (`nom_non_padde` avec le nom attendu, doublons, parasites) :
   l'anomalie redevient visible au lieu d'être comptée « manquant ».
3. Succès : écriture **atomique** (temporaire dans `managers/` +
   `os.replace`, mode préservé), sérialisation inchangée
   (`ensure_ascii=False, indent=1`, sans newline) pour conserver le SHA
   de référence ; compteurs affichés après écriture, code retour 0
   seulement si la régénération est valide (manquants/invalides
   légitimes restent des états de queue, pas des refus — sémantique du
   prototype conservée).
4. Ajouter `--check` : régénère en mémoire, compare aux octets sur
   disque, n'écrit rien, code retour ≠ 0 si écart — rend le script
   testable et utilisable en CI sans effet de bord.
5. Tests de l'enveloppe (nouveau fichier, zone à réserver) : fixture
   temporaire 150 rapports → octets == SHA attendu ; un nom non paddé →
   refus, `queue.json` inchangé au hash, code ≠ 0 ; `--check` sur queue
   périmée → ≠ 0 sans écriture ; idempotence (deux lancers, même SHA).
   Non-régression : suites `queue_alignement`, `cloture_managers_v2`,
   `validateur_matrice` synthétiques + réels mis à jour, toutes vertes.
6. Mettre à jour `INDEX.md` si la description du script y figure, et
   consigner le nouveau SHA de `queue_manager.py` au journal (les
   ancres des plans citent `4418bcd6…` ; après patch, cette ancre est
   historique).

Hors patch minimal (décisions séparées) : régénération de
`MATRICE-1320.md`, branchement du validateur dans `build_matrix.py`,
déplacement du script dans `yourcut/catalogue/`, commit/push.

## Non vérifié

- Exécution réelle de `queue_manager.py` : volontairement non faite
  (elle écrit) ; la simulation mémoire reproduit sa logique ligne à
  ligne sur les noms et contenus réels, mais pas ses effets de bord
  (mode du fichier écrit, comportement sous locale non UTF-8).
- Provenance des 20 noms non paddés (quel producteur les a écrits) :
  non cherchée ici ; sans garde à l'écriture, la récidive reste
  possible — le refus nommé du patch la rendra au moins visible.
- État git : `queue_manager.py`, `agents/` et `managers/queue.json`
  sont non suivis (`??`) au moment de l'audit ; l'alignement disque ne
  dit rien de l'alignement du dépôt commité.
