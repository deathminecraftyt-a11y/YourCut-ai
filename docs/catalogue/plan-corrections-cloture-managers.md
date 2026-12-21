# Plan de corrections — clôture managers catalogue

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  uniquement. **Aucun renommage, aucune régénération, aucun archivage,
  aucun commit n'ont été faits** ; tout a été lu ou simulé en mémoire
  (`PYTHONDONTWRITEBYTECODE=1 python3 -B`, aucun prototype écrivain
  lancé : ni `queue_manager.py`, ni `build_matrix.py`).
- Sources : `qa-plan-cloture-managers.md` (3 P1, 9 P2) et
  `plan-cloture-managers.md`. Méthode : skill `root-cause-debugger`
  (reproduire, cause racine, corriger à la racine, prouver).
- Portée : ce fichier **remplace toute instruction contraire** du plan
  initial. Le reste du plan (faits mesurés, hash attendus, archivage
  avant régénération, pas de `git add -A`, références historiques
  intactes) reste valable. L'exécution reste un geste coordonné unique,
  par un seul agent, zones réservées (G0 ci-dessous).

## 1. Causes racines reproduites (2026-12-21, mémoire seule)

| Faille | Reproduction | Cause racine |
|---|---|---|
| P1-1 | Inventaire simulé renommé, 1 rapport retiré → `ok=True, 149/1/0` ; 1 rapport corrompu → `ok=True, 149/0/1` ; complet → `ok=True, 150/0/0`, SHA `0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385` | `ok` signifie « pas d'ambiguïté », pas « complet » : absent/invalide sont des états légitimes de la queue. La porte G5 jugeait le mauvais prédicat, après l'écriture potentielle. |
| P1-2 | `build_matrix.py` : aucun `argv`, écriture inconditionnelle de `MATRICE-1320.md` (hash actuel `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521`) | `--check` est un critère futur (`plan-build-matrix.md` §5.4), pas une option : l'argument serait ignoré et le fichier réécrit hors zone. Un outil écrivain ne peut pas servir de vérification en lecture seule. |
| P1-3 | Lecture de l'ordre écrit : copie de restauration avant renommage de la queue fautive | L'ordre des gestes détruisait la pièce de diagnostic, et l'état cible du rollback n'était pas nommé (hybride non assumé). |
| P2-1/4/5 | Plan 20/130/0 `ok=True` reproduit ; `agents/` = 150 entrées, 150 fichiers, aucun non-JSON ; `managers/archive/` inexistant | Le geste central n'avait ni porte ni reprise ; `glob("*.json")` est aveugle aux parasites ; l'état « avant » ne vivait qu'en mémoire de session. |
| P2-3 | Validateur en mémoire : avant `ok=False`, 150 fichiers, 1 320 lignes, 20 `nom_non_padde` ; après simulation `ok=True`, 0 erreur. Mais `test_catalogue_reel` tolère ≤20 `nom_non_padde` | Le test réel est vert avant **et** après : il ne prouve pas la clôture. Seule l'assertion directe `rapport.ok` la prouve. |
| P2-2/8 | `cp -n` sur cible existante : exit 0 sans copie (reproduit en `/tmp`) ; `mv -n` sur cible existante : exit 1, source intacte (reproduit en `/tmp`) | `-n` ne suffit pas comme garde : il faut un test d'existence explicite (ou `O_EXCL`) **et** un hash après coup. |

État confirmé inchangé au moment de l'écriture : queue
`142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7`
(88/62/0), `slices-150.json`
`c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4`,
`queue_manager.py`
`4418bcd62e6838e47ddf0468cafea5bae485df54e46cd8dcdfab1c7add96eeff`.

## 2. G0 corrigée — réservation, gel, sauvegarde complète (P2-6)

1. Réserver **toutes** les zones touchées, dès G0, dans le journal
   partagé `docs/progress.md` (entrée datée, exécutant nommé) :
   `docs/catalogue/agents/`, `docs/catalogue/managers/` (archive
   incluse), `docs/catalogue/slices-150.json`,
   `yourcut/catalogue/renommage_rapports/`,
   `yourcut/catalogue/queue_alignement/`,
   `yourcut/catalogue/validateur_matrice/` (mise à jour des tests
   réels, §7), `docs/catalogue/INDEX.md` et le rapport de clôture.
2. Gel : confirmation explicite du coordinateur qu'aucun agent
   n'écrit dans ces zones, plus contrôle en lecture seule
   (`lsof +D docs/catalogue/agents docs/catalogue/managers` si
   disponible). Aucune commande ne prouve l'absence future d'écriture :
   la vraie garde est le **re-hash à chaque porte** (§3–§6) — tout
   écart arrête la clôture.
3. Sauvegarde **complète obligatoire** (l'option « queue + manifeste »
   du plan initial est retirée : elle ne permet pas de restaurer un
   contenu permuté/corrompu). Horodatage Europe/Paris, refus de
   collision, intégrité et hash vérifiés :

   ```bash
   horodatage=$(TZ=Europe/Paris date +%Y%m%d-%H%M%S-%Z)
   archive=".cache/sauvegarde-catalogue-cloture-$horodatage.tar.gz"
   test ! -e "$archive" || { echo "collision: $archive"; exit 1; }
   tar --exclude='__pycache__' --exclude='*/__pycache__' \
     --exclude='*/__pycache__/*' -czf "$archive" \
     docs/catalogue yourcut/catalogue
   gzip -t "$archive" && sha256sum "$archive"
   tar -tzf "$archive" | grep -c 'docs/catalogue/agents/agent-'
   # attendu : 150
   ```

   Même VM ≠ protection contre la perte de VM (rappel inchangé).

**Porte G0** : réservation écrite, gel confirmé, archive fraîche
hashée contenant les 150 rapports. Sinon, ne pas commencer.

## 3. G1 corrigée — manifeste persisté, inventaire total (P2-4, P2-5)

Inventaire = **tout** `iterdir()`, jamais `glob("*.json")` : exactement
150 entrées, toutes fichiers réguliers non-symlinks. Le manifeste
(hash triés **par nom**, plan sérialisé, hash queue/slices/matrice)
est écrit hors zone modifiée, en création exclusive (`"x"`), et son
propre SHA va dans le rapport de clôture :

```python
import hashlib, json, pathlib
from yourcut.catalogue.renommage_rapports import planifier_renommage

cat = pathlib.Path("docs/catalogue")
entrees = sorted((cat / "agents").iterdir())
assert len(entrees) == 150, [p.name for p in entrees]
assert all(p.is_file() and not p.is_symlink() for p in entrees)
inventaire = {p.name: p.read_bytes() for p in entrees}
plan = planifier_renommage(inventaire)
assert plan.ok and len(plan.renommages) == 20 and len(plan.inchanges) == 130
manifeste = {
    "hashes_avant": dict(plan.hashes_avant),          # trié par nom
    "hashes_apres_attendus": dict(plan.hashes_apres_simules),
    "renommages": [r.resume() for r in plan.renommages],
    "queue_avant_sha256": hashlib.sha256(
        (cat / "managers/queue.json").read_bytes()).hexdigest(),
    "slices_sha256": hashlib.sha256(
        (cat / "slices-150.json").read_bytes()).hexdigest(),
    "matrice_sha256": hashlib.sha256(
        (cat / "MATRICE-1320.md").read_bytes()).hexdigest(),
}
sortie = pathlib.Path(".cache/cloture-managers-manifeste.json")
with sortie.open("x", encoding="utf-8") as f:   # refuse d'écraser
    json.dump(manifeste, f, ensure_ascii=False, indent=1, sort_keys=True)
print(hashlib.sha256(sortie.read_bytes()).hexdigest())
```

Si `.cache/cloture-managers-manifeste.json` existe déjà : arrêt,
identifier son origine (clôture précédente ?), ne jamais l'écraser —
suffixer l'horodatage Europe/Paris et noter le chemin retenu.
Tests réels **avant** renommage uniquement, comme au plan initial
(ils assertent l'état pré-renommage) ; y ajouter le validateur en
mémoire (§5) avec l'attendu d'alors : `ok=False`, 20 `nom_non_padde`.

**Porte G1** : manifeste persisté et hashé, plan 20/130/0, tests
réels pré-renommage verts, hash queue/slices = valeurs du §1.

## 4. G2 (nouvelle) — renommage sans écrasement, reprise idempotente (P2-1)

Le renommage n'est pas atomique en bloc : la correction est de rendre
chaque paire **idempotente et reprenable** depuis le manifeste seul
(aucun état de session requis). Geste par paire, sur cette VM Linux :
`os.link(source, cible)` échoue si la cible existe (jamais
d'écrasement, contrairement à `os.rename`/`os.replace`), puis
`os.unlink(source)` ; testé en `/tmp` le 2026-12-21 (collision
refusée, cible intacte ; même inode après link). Re-hash de chaque
source juste avant son geste : le `plan_perime` du prototype ne
protège que la simulation.

```python
import hashlib, json, os, pathlib

cat = pathlib.Path("docs/catalogue")
manifeste = json.loads(pathlib.Path(
    ".cache/cloture-managers-manifeste.json").read_text(encoding="utf-8"))

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def fsync_dir(p):
    fd = os.open(p, os.O_RDONLY); os.fsync(fd); os.close(fd)

for r in manifeste["renommages"]:
    src, dst = cat / "agents" / r["source"], cat / "agents" / r["cible"]
    attendu = r["sha256"]
    s, d = os.path.lexists(src), os.path.lexists(dst)
    if s and not d:
        assert sha(src) == attendu, f"hash source bougé: {src.name}"
        os.link(src, dst)              # FileExistsError = arrêt, jamais d'écrasement
        fsync_dir(src.parent)
        assert sha(dst) == attendu
        os.unlink(src); fsync_dir(src.parent)
    elif d and not s:
        assert sha(dst) == attendu, f"cible déjà là mais hash faux: {dst.name}"
        # déjà fait (reprise) : rien à faire
    elif s and d:
        # crash entre link et unlink : acceptable seulement si même
        # inode et bon hash des deux côtés, sinon arrêt total
        assert os.stat(src).st_ino == os.stat(dst).st_ino
        assert sha(src) == sha(dst) == attendu
        os.unlink(src); fsync_dir(src.parent)
    else:
        raise SystemExit(f"paire absente des deux côtés: {r}")
print("G2: 20 paires en état cible")
```

Reprise après crash à k<20 : relancer le même snippet ; les paires
déjà faites sont reconnues par hash, la paire interrompue par
l'inode partagé, tout autre état arrête. Sur un système de fichiers
insensible à la casse ou sans hardlinks, re-vérifier la sémantique
avant usage (non testé hors cette VM).

**Porte G2** : snippet terminé sans assertion, 20 cibles présentes,
20 sources absentes. Tout écart = arrêt + §8, pas de forçage.

## 5. G3 corrigée — validateur avec commande, assertion directe (P2-3, P2-4)

```python
import hashlib, json, pathlib
from yourcut.catalogue.validateur_matrice import valider_catalogue

cat = pathlib.Path("docs/catalogue")
entrees = sorted((cat / "agents").iterdir())
assert len(entrees) == 150 and all(
    p.is_file() and not p.is_symlink() for p in entrees)
manifeste = json.loads(pathlib.Path(
    ".cache/cloture-managers-manifeste.json").read_text(encoding="utf-8"))
hashes_reels = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in entrees}
assert hashes_reels == manifeste["hashes_apres_attendus"]  # aucun contenu bougé, aucune permutation
rapport = valider_catalogue(
    {p.name: p.read_text(encoding="utf-8") for p in entrees},
    (cat / "slices-150.json").read_text(encoding="utf-8"))
assert rapport.ok and not rapport.erreurs
assert rapport.nb_fichiers == 150 and rapport.nb_lignes == 1320
print("G3: validateur ok, 150 fichiers, 1320 lignes")
```

L'égalité de dict de hash remplace `verifier_apres` quand la session a
changé (elle prouve la même chose : chaque cible porte le hash de sa
source, les 130 inchangés le leur, rien en trop ni manquant).

**Porte G3** : dict de hash égal au manifeste, validateur `ok=True`
0 erreur. Sinon arrêt + §8, aucune régénération sur inventaire douteux.

## 6. G4 corrigée — archivage de la queue périmée (P2-2)

```bash
horodatage=$(TZ=Europe/Paris date +%Y%m%d-%H%M%S-%Z)
mkdir -p docs/catalogue/managers/archive
sha256sum docs/catalogue/managers/queue.json
# attendu : 142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7
# si différent : ARRÊT, re-mesurer, mettre le plan à jour (inchangé)
archive="docs/catalogue/managers/archive/queue-2026-12-21-perimee-88-62-0-$horodatage.json"
test ! -e "$archive" || { echo "collision: $archive"; exit 1; }
cp -n docs/catalogue/managers/queue.json "$archive"
sha256sum "$archive"   # doit égaler le hash ci-dessus ; cp -n seul ne prouve rien (exit 0 silencieux)
```

Le suffixe horodaté (Europe/Paris, avec fuseau) est systématique :
plus de collision à gérer au cas par cas. `chmod a-w` optionnel ;
si l'archive est committée plus tard, git ne retient que le bit
exécutable — elle se committe en mode normal (P2-9).

**Porte G4** : archive présente, hash identique à l'original périmé,
original encore en place, chemin noté pour le rapport.

## 7. G5 corrigée — régénération gardée AVANT écriture (P1-1, P2-8)

Corrections à la racine : compteurs **et** hash exigés avant
`os.replace` (pas après), inventaire `iterdir()` total, encoding
explicite, temporaire en création exclusive, `fsync` fichier +
dossier, nettoyage du temporaire en `finally`, et re-vérification
que la queue en place est toujours celle archivée en G4.

```python
import hashlib, json, os, pathlib, tempfile
from yourcut.catalogue.queue_alignement import regenerer_queue

cat = pathlib.Path("docs/catalogue")
QUEUE_PERIMEE = "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7"
QUEUE_ATTENDUE = "0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385"
cible = cat / "managers" / "queue.json"
assert hashlib.sha256(cible.read_bytes()).hexdigest() == QUEUE_PERIMEE, \
    "queue en place != queue archivée en G4 : arrêt"

entrees = sorted((cat / "agents").iterdir())
assert len(entrees) == 150 and all(
    p.is_file() and not p.is_symlink() for p in entrees)
inventaire = {p.name: p.read_bytes() for p in entrees}
tranches = json.loads((cat / "slices-150.json").read_text(encoding="utf-8"))
resultat = regenerer_queue(inventaire, tranches)
queue = resultat.exiger_valide()       # refus d'ambiguïté : lève, rien d'écrit
# P1-1 : ok ne suffit pas — complétude et hash AVANT toute écriture
assert (queue["agents_done"], queue["agents_missing"],
        queue["agents_invalid"]) == (150, 0, 0), resultat.resume()
assert resultat.queue_sha256() == QUEUE_ATTENDUE, resultat.resume()
texte = json.dumps(queue, ensure_ascii=False, indent=1).encode("utf-8")

fd, tmp = tempfile.mkstemp(dir=cible.parent, prefix="queue.json.", suffix=".tmp")
try:
    with os.fdopen(fd, "wb") as f:
        f.write(texte); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, cible)             # atomique, même dossier
    dfd = os.open(cible.parent, os.O_RDONLY); os.fsync(dfd); os.close(dfd)
finally:
    if os.path.lexists(tmp):
        os.unlink(tmp)
print(resultat.resume())
```

Si le hash diffère de `QUEUE_ATTENDUE` : **ne rien écrire**, expliquer
l'écart (donnée changée depuis le manifeste ?), faire approuver un
nouveau hash attendu par le coordinateur, puis relancer. Jamais
« écrire puis expliquer ».

Voie de repli `queue_manager.py` : elle écrit avant d'afficher ses
compteurs, donc elle ne peut pas être sa propre porte. Elle n'est
autorisée que si la même pré-vérification en mémoire (150/0/0 + hash)
a déjà réussi par un autre moyen et que G4 est faite ; sinon arrêt.
Dans tous les cas, `build_matrix.py` est **interdit pendant la
clôture** (P1-2) : l'étape 6.6 du plan initial est supprimée et
remplacée par le validateur en mémoire (§5) + preuve de non-écriture
(hash de `MATRICE-1320.md` inchangé, §8/G6). Régénérer la matrice,
si voulu, est une tâche séparée après clôture, zone propre.

**Porte G5** : pré-assertions passées, écriture atomique + fsync,
aucun `.tmp` restant, résumé 150/0/0 hash conforme.

## 8. G6 corrigée — preuves, fenêtre rouge bornée (P2-3, P2-7, P2-9)

1. Relecture disque (inchangé du plan initial) : 150/0/0, 10 managers
   × 15, union `done` = 1–150, `next_task="audit qualité"` partout,
   `sha256sum docs/catalogue/managers/queue.json` = `0185699b…`.
2. Idempotence en mémoire (inchangé) et non-régression des entrées :
   hash slices `c3d3b1dc…`, dict de hash rapports = manifeste,
   archive G4 toujours `142778b5…`, **et hash `MATRICE-1320.md`
   toujours `822684af…`** (preuve que P1-2 ne s'est pas produit).
3. Tests : synthétiques des 2 prototypes **+ validateur**, puis
   mise à jour des tests réels dans les zones réservées en G0, puis
   tests réels. Séquence et fenêtre rouge assumées : entre le
   renommage (G2) et la mise à jour des tests réels, ceux-ci
   échouent **par conception** ; cette fenêtre est bornée à la même
   session coordonnée, et aucun « tests verts » n'est déclaré dedans.
   Mises à jour attendues : renommage réel → 0 renommage ; queue
   réelle → 150/150 direct (son échec viendrait de l'assertion
   « 20 refus », pas d'un hash) ; validateur réel → `rapport.ok`
   et 0 erreur (retirer la tolérance ≤20 `nom_non_padde`).

   ```bash
   python3 -m unittest \
     yourcut.catalogue.renommage_rapports.test_renommage_rapports \
     yourcut.catalogue.queue_alignement.test_queue_alignement \
     yourcut.catalogue.validateur_matrice.test_validateur_matrice
   YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
     yourcut.catalogue.renommage_rapports.test_renommage_rapports \
     yourcut.catalogue.queue_alignement.test_queue_alignement \
     yourcut.catalogue.validateur_matrice.test_validateur_matrice
   ```

4. `INDEX.md` : mise à jour **obligatoire** (pas « si elle cite ») —
   elle ne cite ni `plan-cloture-managers.md`, ni la QA, ni ce
   fichier, ni le rapport de clôture (P2-9).
5. Rapport de clôture : manifeste + son SHA, sorties G0–G6, archive
   G4 (chemin/hash), hash final queue, résultats de tests (fenêtre
   rouge incluse), écarts et non-vérifiés. Commit sélectif ensuite,
   décision séparée, jamais `git add -A` (inchangé).

**Porte G6** : 150/0/0 relu, hash conforme, idempotence, matrice
inchangée, tests synthétiques + réels mis à jour verts, index à jour.

## 9. Rollback corrigé — ordre et état cible nommés (P1-3, P2-1)

Principe : **préserver la preuve avant de restaurer**, refus de
collision des deux côtés, et état cible choisi explicitement.

- **Avant G2** : rien n'a été touché ; abandon sans geste.
- **G2 partiel** : préférer la reprise en avant (snippet §4,
  idempotent). Renommage inverse seulement paire par paire, pour les
  paires en état cible seule avec hash conforme, par le même geste
  `link(cible→source)` + `unlink(cible)` ; paire dans tout autre
  état = arrêt et rapport, jamais de forçage.
- **Après G2, avant G5** : deux états nommés au choix du
  coordinateur — (a) inverse des 20 = retour exact à l'avant ;
  (b) noms canoniques + queue périmée 88/62 = état intermédiaire
  assumé, reprise par G4/G5. Le rapport dit lequel.
- **Après G5, échec G6** : ordre imposé, inverse de celui du plan
  initial —

  ```bash
  horodatage=$(TZ=Europe/Paris date +%Y%m%d-%H%M%S-%Z)
  echec="docs/catalogue/managers/queue-echec-$horodatage.json"
  test ! -e "$echec" || { echo "collision: $echec"; exit 1; }
  mv -n docs/catalogue/managers/queue.json "$echec"   # 1. préserver la fautive
  test -e "$echec" && test ! -e docs/catalogue/managers/queue.json
  cp -n "<archive G4>" docs/catalogue/managers/queue.json  # 2. restaurer (cible absente)
  sha256sum docs/catalogue/managers/queue.json "$echec"    # 3. attendu : 142778b5… pour la restaurée
  ```

  Puis état cible, décidé et nommé dans le rapport : **défaut si
  abandon = rollback complet** (inverse des 20, retour exact à
  l'avant) ; hybride (noms canoniques + queue 88/62 restaurée)
  seulement si reprise imminente dans la même coordination, et
  alors il est étiqueté « hybride, clôture non faite », jamais
  présenté comme un état stable. L'archive G4 n'est jamais écrasée,
  la queue fautive est conservée pour diagnostic.
- Dans tous les cas : rapporter fait / bloqué / prochaine action ;
  ne pas re-tenter une étape sans cause racine identifiée.

## 10. Correspondance QA → correction

| QA | Correction |
|---|---|
| P1-1 G5 laisse passer 149/150 | §7 : compteurs 150/0/0 + hash exigés avant `os.replace` ; repli `queue_manager.py` conditionné à la même pré-vérification |
| P1-2 `build_matrix.py --check` écrit | §7 : étape 6.6 supprimée, script interdit pendant la clôture, remplacé par validateur mémoire + hash matrice inchangé en G6 |
| P1-3 rollback détruit la preuve | §9 : préserver → restaurer → hasher ; état cible par défaut = rollback complet, hybride seulement nommé et assumé |
| P2-1 pas de G2, reprise | §4 : porte G2, `link`+`unlink` sans écrasement, re-hash par paire, reprise idempotente depuis le manifeste |
| P2-2 archive sans `mkdir`, `cp -n` silencieux | §6 : `mkdir -p`, horodatage systématique Europe/Paris, test d'existence + hash après copie |
| P2-3 validateur sans commande | §5 : snippet exact, assertion `rapport.ok` ; §8 : validateur ajouté aux tests, tolérance du test réel retirée |
| P2-4 `glob` aveugle aux parasites | §3/§5/§7 : `iterdir()` total, exactement 150 fichiers réguliers non-symlinks |
| P2-5 manifeste non persisté | §3 : manifeste JSON trié par nom hors zone modifiée, création exclusive, SHA dans le rapport |
| P2-6 G0 invérifiable | §2 : journal nommé (`docs/progress.md`), zones complètes réservées, sauvegarde complète obligatoire, re-hash à chaque porte |
| P2-7 séquence tests réels | §8 : fenêtre rouge bornée à la session, aucun « vert » dedans, ordre synthétiques → mise à jour → réels |
| P2-8 durabilité snippet | §7 : UTF-8 explicite, temporaire exclusif, fsync fichier + dossier, `finally` de nettoyage |
| P2-9 INDEX / chmod | §8 : index obligatoire ; §6 : note mode git de l'archive |

## 11. Checklist de l'exécutant (remplace celle du plan initial)

- [ ] G0 zones réservées dans `docs/progress.md`, gel confirmé,
      sauvegarde complète fraîche hashée (150 rapports dedans)
- [ ] G1 manifeste persisté + SHA, plan 20/130/0, tests réels
      pré-renommage verts, hash queue/slices conformes
- [ ] G2 renommage `link`+`unlink` paire par paire, reprise possible
- [ ] G3 dict de hash = manifeste, validateur `ok=True` 0 erreur
- [ ] G4 archive queue périmée horodatée, hash `142778b5…` vérifié
- [ ] G5 pré-assertions 150/0/0 + hash `0185699b…` avant écriture,
      atomique + fsync, aucun `.tmp`
- [ ] G6 relecture disque, idempotence, matrice inchangée
      (`822684af…`), tests (synthétiques + réels mis à jour) verts,
      `INDEX.md` à jour, rapport de clôture écrit

## 12. Non fait / non vérifié par cette tâche

Renommage, archivage, régénération, rollback réels : non exécutés
(consigne). Les snippets des §3–§7 n'ont pas été lancés contre les
fichiers réels ; seuls leurs prédicats ont été reproduits en mémoire
(§1) et le geste `link`/`unlink` testé en `/tmp`. Comportement sur
FS insensible à la casse / sans hardlinks non testé. Restauration
depuis l'archive `.cache` non testée (listing + hash seulement).
Commit/push et régénération de `MATRICE-1320.md` : décisions
séparées, après clôture prouvée.
