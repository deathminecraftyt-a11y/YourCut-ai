# Plan de clôture managers catalogue — après renommage canonique

- Date : 2026-12-21. Zone exclusive de ce plan : ce fichier uniquement.
- Nature : **plan seul**. Aucun renommage, aucune régénération, aucun
  archivage, aucun commit n'ont été faits par cette tâche ; les fichiers
  réels (`docs/catalogue/agents/*.json`, `docs/catalogue/managers/queue.json`,
  `docs/catalogue/queue_manager.py`, `docs/catalogue/slices-150.json`)
  n'ont été que lus.
- Sources lues : `docs/catalogue/renommage-rapports.md` (prototype
  `yourcut/catalogue/renommage_rapports/`, dry-run fail-closed),
  `docs/catalogue/queue-alignement-prototype.md` (prototype
  `yourcut/catalogue/queue_alignement/`, logique pure),
  `docs/catalogue/queue_manager.py`, `docs/catalogue/managers/queue.json`,
  `docs/catalogue/plan-build-matrix.md` §0.4/§5,
  `docs/catalogue/sauvegarde-archive.md`, `docs/catalogue/checkpoint-git.md`.
- Exécutant futur : un seul agent coordonné, zone réservée, après le
  renommage réel des 20 rapports. Chaque étape ci-dessous a une porte
  (gate) : si elle échoue, on s'arrête, on ne force pas, on rapporte
  l'écart exact (règle preuves : rien n'est « terminé » sans sortie réelle).

## État mesuré le 2026-12-21 (lecture seule, avant renommage)

| Élément | Valeur mesurée |
|---|---|
| Rapports `docs/catalogue/agents/` | **150 fichiers**, numéros 1–150 présents |
| Noms non paddés | **20** : `agent-18`, `agent-22`, `agent-43/44/45`, `agent-51`, `agent-55`, `agent-63`, `agent-86…93`, `agent-95`, `agent-97/98/99` (extension `.json`) |
| Hash des 20 | SHA-256 recalculés ce jour : **identiques** au tableau de `renommage-rapports.md` |
| `managers/queue.json` (périmée) | **88 done / 62 missing / 0 invalid**, SHA-256 `142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7` |
| `slices-150.json` | SHA-256 `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4` |
| `queue_manager.py` | SHA-256 `4418bcd62e6838e47ddf0468cafea5bae485df54e46cd8dcdfab1c7add96eeff` ; ne cherche que `agent-{n:03d}.json` |
| Queue attendue après renommage | **150/150 done, 0 missing, 0 invalid**, 10 managers × 15 done, `next_task="audit qualité"` partout (simulation mémoire du prototype queue) |
| SHA-256 attendu de la queue régénérée | `0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385` (sérialisation `json.dumps(..., ensure_ascii=False, indent=1)`, sans newline final, comme `queue_manager.py`) — valable **si** rapports et slices inchangés |
| Git | HEAD `1709a71` ; `docs/catalogue/` et `yourcut/catalogue/` **entièrement non suivis** (`??`) : git ne montrera ni renommage ni diff de queue tant qu'ils ne sont pas ajoutés sélectivement |

Cause racine rappelée : le contenu est déjà à 150/150 (ids conformes aux
tranches, 1 320 ids uniques) ; seuls les 20 noms non paddés rendent les
rapports invisibles à `queue_manager.py`, et la queue sur disque (88/62)
date d'avant l'arrivée des derniers rapports.

## Étape 0 — Réservation et gel

1. Réserver la zone dans le journal partagé : `docs/catalogue/agents/`,
   `docs/catalogue/managers/`, `docs/catalogue/slices-150.json`.
   Aucun autre agent n'écrit dedans pendant la clôture.
2. Vérifier qu'aucun processus n'écrit dans ces dossiers (agents en cours
   terminés ou mis en pause).
3. Sauvegarde fraîche avant tout geste : l'archive existante
   `.cache/sauvegarde-catalogue-2026-12-21.tar.gz`
   (SHA-256 `e490e2d6e9f31a9723d80ca24b754ac8436e5ffd6960dcaa31e9ff47d50ae966`)
   date de 15:56 CET et ne contient ni ce plan ni les écritures
   postérieures ; en refaire une (même procédure que
   `sauvegarde-archive.md`) ou, au minimum, copier `managers/queue.json`
   et le manifeste de hash de l'étape 1 hors du dossier modifié.
   Rappel : archive sur la même VM ≠ protection contre la perte de VM.

**Porte G0** : zone réservée, gel confirmé, sauvegarde fraîche hashée.
Sinon, ne pas commencer.

## Étape 1 — Baseline avant renommage (si pas encore renommé)

1. Manifeste de hash des 150 rapports :
   `cd docs/catalogue/agents && sha256sum *.json | LC_ALL=C sort`
   → conserver la sortie dans le rapport de clôture (étape 7).
2. Re-planifier sur l'inventaire frais avec le prototype
   (`planifier_renommage`), exiger `plan.ok`, 20 renommages, 130 inchangés,
   0 erreur, `hashes_identiques` vrai. Un plan périmé (hash bougé depuis
   la planification) est refusé par `simuler_renommage` : re-planifier,
   jamais forcer.
3. Tests réels **avant** renommage uniquement (ils assertent l'état
   pré-renommage, voir étape 6) :
   `YOURCUT_CATALOGUE_REEL=1 python3 -m unittest yourcut.catalogue.renommage_rapports.test_renommage_rapports yourcut.catalogue.queue_alignement.test_queue_alignement`

**Porte G1** : manifeste capturé, plan `ok=True` 20/130/0, tests réels verts.

## Étape 2 — Renommage réel (geste coordonné, hors de ce plan)

Exécuté par l'agent réservé à l'étape 0, selon `renommage-rapports.md` :
renommer exactement les 20 sources vers `agent-NNN.json`, rien d'autre.
Aucune cible ne doit exister avant (le prototype refuse toute collision).
Ne pas réécrire les références historiques aux anciens noms dans les
rapports datés (`checkpoint-*.md`, `qa-*.md`, synthèses, prototypes) :
elles décrivent l'état d'alors. Seules d'éventuelles références
opérationnelles (code, scripts) seraient à mettre à jour — à ce jour
`queue_manager.py` cherche déjà les noms paddés, donc aucune.

## Étape 3 — Vérification post-renommage (hash par hash)

1. Inventaire : 150 fichiers, tous matchent `^agent-[0-9]{3}\.json$`,
   numéros 1–150 chacun une fois, les 20 anciennes sources absentes,
   les 20 cibles présentes.
2. `verifier_apres(inventaire_avant, inventaire_apres, plan)` du prototype
   renommage : chaque cible porte le SHA-256 exact de sa source, les 130
   inchangés le leur, rien ne manque ni ne s'ajoute (détecte aussi une
   permutation de contenus, que le seul multiset de hash manquerait).
   À défaut d'inventaire avant conservé : comparer les 20 hash au tableau
   de `renommage-rapports.md` et les 130 au manifeste de l'étape 1.
3. Validateur matrice : doit passer à `ok = True` sans changer une ligne
   de données (attendu par `renommage-rapports.md` et
   `plan-build-matrix.md` §5.1 : 150/150, 1 320/1 320).

**Porte G3** : 150 noms canoniques, hash des 20 = tableau, 130 inchangés,
validateur vert. Tout écart = arrêt + rollback (ci-dessous), pas de
régénération sur un inventaire douteux.

## Étape 4 — Archivage de la queue périmée (avant toute régénération)

La queue 88/62 est une pièce d'historique (état des managers avant
clôture) : elle s'archive, elle ne s'écrase pas sans trace.

1. Re-mesurer `sha256sum docs/catalogue/managers/queue.json`.
   Attendu : `142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7`.
   **Si différent** : quelqu'un a régénéré ou modifié entre-temps —
   arrêter, re-mesurer les compteurs, mettre ce plan à jour avant de
   continuer. Ne jamais archiver en supposant le contenu.
2. Copier (jamais déplacer avant vérification) vers un chemin daté et
   explicite, dans le dépôt pour survivre avec lui :
   `docs/catalogue/managers/archive/queue-2026-12-21-perimee-88-62-0.json`
   avec `cp -n` (refus si la cible existe déjà ; si collision, suffixer
   l'heure, ne pas écraser une archive antérieure).
3. Vérifier la copie : `sha256sum` de l'archive = hash de l'original,
   compteurs relus dans l'archive = 88/62/0. Optionnel : `chmod a-w`
   sur l'archive pour éviter une réécriture accidentelle.
4. Noter dans le rapport de clôture : chemin d'archive, hash, compteurs,
   date/heure, exécutant.

**Porte G4** : archive présente, hash identique à l'original périmé,
original encore en place. La régénération ne commence qu'après G4.

## Étape 5 — Régénération de la queue 150/150

Voie préférée (fail-closed) : le prototype `queue_alignement`, qui refuse
toute ambiguïté (nom non paddé, doublon, tranche incohérente, id non-`int`
comme `"5"`/`5.0`/`True`) au lieu de compter faux en silence, et retourne
le format exact de `queue_manager.py` :

```python
import json, os, pathlib
from yourcut.catalogue.queue_alignement import regenerer_queue

cat = pathlib.Path("docs/catalogue")
inventaire = {p.name: p.read_bytes() for p in sorted((cat / "agents").glob("*.json"))}
tranches = json.loads((cat / "slices-150.json").read_text())
resultat = regenerer_queue(inventaire, tranches)
queue = resultat.exiger_valide()          # lève si refus, jamais de queue partielle
texte = json.dumps(queue, ensure_ascii=False, indent=1)
tmp = cat / "managers" / "queue.json.tmp"
tmp.write_text(texte)
os.replace(tmp, cat / "managers" / "queue.json")   # écriture atomique, même dossier
print(resultat.resume())                  # compteurs + queue_sha256 + erreurs
```

Voie de repli seulement si le prototype est indisponible :
`python3 docs/catalogue/queue_manager.py` (affiche
`{"agents_done": 150, "agents_missing": 0, "agents_invalid": 0}`).
Elle est plus faible (coercion `int(...)` des ids, aucun refus sur nom
ambigu) : dans ce cas, les contrôles de l'étape 6 deviennent obligatoires
un par un, pas optionnels.

**Porte G5** : `ok=True`, aucune erreur, écriture atomique faite, aucun
fichier `.tmp` restant.

## Étape 6 — Vérification finale (preuves à capturer)

1. Compteurs relus depuis le fichier écrit (pas depuis la mémoire) :
   `agents_done=150`, `agents_missing=0`, `agents_invalid=0` ;
   10 managers, zones `[1,15]…[136,150]`, chacun 15 `done`,
   `missing_reassigned_next=[]`, `invalid_to_fix=[]`,
   `next_task="audit qualité"` partout ; union des `done` = 1–150 sans doublon.
2. Hash du fichier : `sha256sum docs/catalogue/managers/queue.json`
   attendu `0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385`
   si rapports/slices inchangés et sérialisation identique. Tout autre
   hash = écart à expliquer ligne par ligne (donnée changée, newline
   final, ordre de clés) avant de déclarer la clôture — pas un détail.
3. Idempotence : régénérer une seconde fois en mémoire, hash identique,
   diff vide avec le fichier sur disque.
4. Non-régression des entrées : hash de `slices-150.json` toujours
   `c3d3b1dc…`, hash des 150 rapports = manifeste étape 1 (aux noms près),
   archive périmée toujours `142778b5…`.
5. Tests synthétiques verts :
   `python3 -m unittest yourcut.catalogue.renommage_rapports.test_renommage_rapports yourcut.catalogue.queue_alignement.test_queue_alignement`
   **Attention** : les tests réels (`YOURCUT_CATALOGUE_REEL=1`) assertent
   l'état pré-renommage (`test_plan_reel_20_renommages_sans_toucher_au_disque`,
   `test_reel_refus_non_paddes_puis_150_sur_150_simule`, hash de la queue
   périmée inchangé). Après renommage + régénération ils **échoueront par
   conception** : les mettre à jour (nouvel état attendu 0 renommage,
   queue 150/150 directe) ou retirer le mode réel, dans le même geste
   coordonné, zones des prototypes à réserver. Ne pas déclarer « tests
   verts » en omettant ce mode.
6. Cohérence croisée si disponible : `build_matrix.py --check` et
   validateur donnent le même verdict 150/150 que la queue
   (`plan-build-matrix.md` §5.4).

**Porte G6** : 150/0/0 relu sur disque, hash conforme ou écart expliqué,
idempotence prouvée, tests (synthétiques + réels mis à jour) verts.

## Étape 7 — Rapport de clôture et suite coordonnée

Rapport durable (fichier séparé à créer par l'exécutant, p. ex.
`docs/catalogue/managers/cloture-2026-12-21.md`, hors zone de ce plan)
contenant : manifeste de hash avant/après, sorties des portes G0–G6,
chemin + hash de l'archive périmée, hash final de la queue, résultats de
tests, écarts éventuels et ce qui n'a pas pu être vérifié.
Puis, décisions séparées du coordinateur (pas dans ce plan) :
commit sélectif (jamais `git add -A` : le dépôt a des centaines de
fichiers modifiés/non suivis hors catalogue ; ajouter nommément
`docs/catalogue/agents/`, `docs/catalogue/managers/`, prototypes et docs
concernés), intégration éventuelle de `regenerer_queue` dans
`queue_manager.py`, mise à jour de `docs/catalogue/INDEX.md` si elle
cite les anciens compteurs.

## Rollback

- Échec avant régénération (G1–G4) : rien n'a été écrasé ; si le
  renommage a eu lieu, renommage inverse des 20 (cible → source) puis
  re-vérification des hash contre le manifeste étape 1.
- Échec après régénération (G5–G6) : restaurer la queue depuis
  l'archive de l'étape 4 (copie + `sha256sum` = `142778b5…`), conserver
  l'archive et la queue fautive renommée en `queue-echec-<heure>.json`
  pour diagnostic ; ne jamais écraser l'archive.
- Dans tous les cas : rapporter l'état exact (fait / bloqué / prochaine
  action), ne pas re-tenter la même étape sans cause racine identifiée.

## Critères de clôture (checklist de l'exécutant)

- [ ] G0 zone réservée, gel, sauvegarde fraîche hashée
- [ ] G1 manifeste 150 hash, plan 20/130/0 `ok=True`, tests réels pré-renommage verts
- [ ] G3 150 noms `agent-NNN.json`, 20 hash = tableau, 130 inchangés, validateur vert
- [ ] G4 archive périmée copiée et hashée (`142778b5…`, 88/62/0) avant régénération
- [ ] G5 régénération fail-closed, écriture atomique, aucun `.tmp`
- [ ] G6 150/0/0 relu sur disque, hash `0185699b…` ou écart expliqué, idempotence, tests verts (réels mis à jour)
- [ ] Rapport de clôture écrit avec toutes les preuves ci-dessus

## Non fait / non vérifié par ce plan

Renommage réel, archivage et régénération non exécutés (plan seul, par
consigne) ; hash attendu de la queue issu de la simulation du prototype,
à confirmer sur le fichier réellement écrit ; tests non relancés par
cette tâche (résultats cités des prototypes) ; commit/push, intégration
dans `queue_manager.py` et mise à jour des tests réels : gestes
coordonnés ultérieurs, zones à réserver séparément.
