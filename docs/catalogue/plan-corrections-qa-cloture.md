# Plan de corrections QA — clôture managers catalogue (P1-R1/R2, P2-R1..R9)

- Date : 2026-12-21. Zone exclusive de cette tâche : ce fichier
  uniquement. **Aucun renommage, aucune régénération, aucun archivage,
  aucun commit.** Lecture seule et simulation mémoire
  (`PYTHONDONTWRITEBYTECODE=1 python3 -B`) ; ni `queue_manager.py` ni
  `build_matrix.py` lancés.
- Sources : `qa-plan-corrections-cloture.md` (2 P1 résiduelles,
  P2-R1..P2-R9) et `plan-corrections-cloture-managers.md` (plan
  corrigé, portes G0–G6). Méthode : skill `root-cause-debugger`
  (reproduire, cause racine, corriger à la racine, prouver).
- Portée : ce fichier **remplace toute instruction contraire** du plan
  de corrections, qui remplace lui-même le plan initial. Tout le reste
  du plan de corrections (faits, hash, `link`+`unlink`, archivage avant
  régénération, pas de `git add -A`) reste valable. L'exécution reste
  un geste coordonné unique, un seul agent, zones réservées (§3).

## 1. Causes racines reproduites (2026-12-21, lecture seule)

État revérifié inchangé : queue
`142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7`,
slices `c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4`,
matrice `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521`,
150 entrées dans `agents/`, 20 noms non paddés (18, 22, 43, 44, 45,
51, 55, 63, 86, 87, 88, 89, 90, 91, 92, 93, 95, 97, 98, 99 — liste
`NON_PADDES_REELS` des tests réels, relue), `queue.json` en mode
`0660`, `managers/archive/` inexistant, `.cache/` présent mais non
garanti entre sessions, `INDEX.md` ne cite toujours ni plan, ni QA,
ni corrections, ni rapport.

| Faille | Reproduction | Cause racine |
|---|---|---|
| P1-R1 | `cat/"agents"/"../../managers/queue.json"` joint hors de `agents/` ; une boucle sur 19 paires tronquées termine sans assertion ; le `print` G2 affirme « 20 paires » en dur | Le manifeste, pièce de reprise sans session, n'était validé par aucun snippet : ni schéma, ni ancrage externe. La confiance reposait sur le fichier même qu'on reprend. |
| P1-R2 | Simulation renommée + un `\n` ajouté à `agent-001.json` (ids inchangés) : queue toujours `ok=True`, 150/0/0, **même SHA** `0185699b…`, alors que le hash du rapport a changé | Le hash de queue ne couvre que les ids/compteurs, pas les contenus. G5 jugeait un prédicat qui ne voit pas la mutation ; la promesse « re-hash à chaque porte » (§2/§10 du plan) n'était pas tenue par le snippet. |
| P2-R4 (partiel) | `sha256(texte écrit) == queue_sha256() == 0185699b…` vérifié en mémoire | L'égalité tient aujourd'hui mais n'était pas assertée sur les octets écrits ; le mode `0600` de `mkstemp` écraserait le `0660` mesuré sans mention. |
| P2-R5 | Tests réels relus : renommage attend 130 inchangés + 20 paires ; queue attend refus 20 `nom_non_padde` puis simulation ; validateur tolère ≤20 `nom_non_padde` et lit par `glob("agent-*.json")` | Les éditions post-clôture n'étaient pas spécifiées et le bloc de commandes enchaînait synthétiques et réels sans marquer la mise à jour : copié-collé, il produit un rouge indiscernable d'un échec. |

## 2. P1-R1 — manifeste validé et ancré avant tout usage (G2/G3/G5)

Correction à la racine : aucun snippet ne lit le manifeste sans le
valider contre des ancres **extérieures** au manifeste — la liste des
20 numéros mesurée, les hash constants queue/slices/matrice du §1, et
le SHA du manifeste consigné dans `docs/progress.md` dès G1 (§3).
Le préambule ci-dessous est collé **en tête de chaque snippet**
G2, G3, G5 (et du renommage inverse §7) ; il ne crée aucun fichier.

Deux variables sont remplies par l'exécutant depuis l'entrée G0/G1 du
journal (§3) avant chaque porte, jamais devinées : le chemin exact du
manifeste (suffixé si collision en G1 — les snippets ne lisent plus
jamais un chemin par défaut) et son SHA attendu. Un placeholder non
rempli arrête le snippet.

```python
import hashlib, json, pathlib, re

# Remplir depuis docs/progress.md (entrée G1), jamais deviner :
CHEMIN_MANIFESTE = pathlib.Path(".cache/cloture-managers-manifeste.json")
SHA_MANIFESTE_ATTENDU = "<sha256 consigné en G1 dans docs/progress.md>"
assert re.fullmatch(r"[0-9a-f]{64}", SHA_MANIFESTE_ATTENDU), \
    "SHA du manifeste non rempli depuis le journal : arrêt"

NON_PADDES = [18, 22, 43, 44, 45, 51, 55, 63, 86, 87,
              88, 89, 90, 91, 92, 93, 95, 97, 98, 99]
QUEUE_PERIMEE = "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7"
SLICES_SHA = "c3d3b1dc99fda2f88e87f41e5e25a69404070f42de4aa3d0f7f84c0f5f0887f4"
MATRICE_SHA = "822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521"

def charger_manifeste_valide():
    brut = CHEMIN_MANIFESTE.read_bytes()
    assert hashlib.sha256(brut).hexdigest() == SHA_MANIFESTE_ATTENDU, \
        "manifeste != SHA consigné en G1 : arrêt, ne pas reprendre dessus"
    m = json.loads(brut.decode("utf-8"))
    assert set(m) == {"hashes_avant", "hashes_apres_attendus", "renommages",
                      "queue_avant_sha256", "slices_sha256", "matrice_sha256"}
    # Ancres externes : les hash du manifeste doivent égaler les constantes
    # mesurées, pas seulement être cohérents entre eux.
    assert m["queue_avant_sha256"] == QUEUE_PERIMEE
    assert m["slices_sha256"] == SLICES_SHA
    assert m["matrice_sha256"] == MATRICE_SHA
    paires = m["renommages"]
    assert len(paires) == 20, f"{len(paires)} paires, 20 attendues"
    sources, cibles = [], []
    for r in paires:
        assert set(r) == {"source", "cible", "numero", "sha256"}
        n = r["numero"]
        assert isinstance(n, int) and n in NON_PADDES
        # Forme canonique exacte : ni "/", ni "..", ni zéro de tête possible.
        assert r["source"] == f"agent-{n}.json", r
        assert r["cible"] == f"agent-{n:03d}.json", r
        assert re.fullmatch(r"[0-9a-f]{64}", r["sha256"]), r
        sources.append(r["source"]); cibles.append(r["cible"])
    assert len(set(sources)) == len(set(cibles)) == 20
    assert not set(sources) & set(cibles)
    assert sorted(r["numero"] for r in paires) == NON_PADDES
    avant, apres = m["hashes_avant"], m["hashes_apres_attendus"]
    canoniques = {f"agent-{n:03d}.json" for n in range(1, 151)}
    assert set(apres) == canoniques and len(avant) == 150
    assert set(avant) == (canoniques - set(cibles)) | set(sources)
    for nom, h in list(avant.items()) + list(apres.items()):
        assert re.fullmatch(r"[0-9a-f]{64}", h), nom
    for r in paires:  # cohérence paires <-> dicts
        assert avant[r["source"]] == apres[r["cible"]] == r["sha256"]
    for nom in canoniques - set(cibles):  # 130 inchangés identiques
        assert avant[nom] == apres[nom], nom
    return m

manifeste = charger_manifeste_valide()
```

Conséquences par porte :

- **G2** : le snippet du plan (§4) commence par ce préambule ; son
  `print` final est remplacé par des assertions : exactement 150
  entrées `iterdir()` fichiers réguliers non-symlinks, les 20 cibles
  présentes avec hash conforme, les 20 sources absentes, et les 130
  inchangés re-hashés égaux à `hashes_avant`. « 20 paires » n'est plus
  affirmé en dur.
- **G3** : même préambule ; l'égalité `hashes_reels ==
  hashes_apres_attendus` compare désormais à un manifeste ancré, donc
  une altération cohérente du manifeste est détectée par le SHA du
  journal avant comparaison. Décodage UTF-8 gardé (P2-R8) : chaque
  rapport est décodé individuellement et un `UnicodeDecodeError`
  arrête en nommant le fichier, au lieu d'une trace nue.
- **G5** : même préambule + §4 ci-dessous.
- Si un hash constant du §1 a légitimement changé avant l'exécution
  (donnée modifiée depuis la mesure) : arrêt, re-mesure, mise à jour
  des trois plans et re-approbation du coordinateur — jamais
  d'ajustement silencieux des constantes dans le snippet.

## 3. G0/G1 corrigées — zones complètes, chemins nommés, libération (P2-R2, P2-R3)

Réservation G0 dans `docs/progress.md` (entrée datée, exécutant
nommé), liste **exhaustive** — remplace celle du plan §2 :

`docs/catalogue/agents/`, `docs/catalogue/managers/` (archive
incluse), `docs/catalogue/slices-150.json`,
`docs/catalogue/MATRICE-1320.md` (lecture seule, hash de porte),
`docs/catalogue/queue_manager.py` et `docs/catalogue/build_matrix.py`
(interdits pendant la clôture — la réservation lie les autres agents,
pas seulement l'exécutant), `yourcut/catalogue/renommage_rapports/`,
`yourcut/catalogue/queue_alignement/`,
`yourcut/catalogue/validateur_matrice/`, `docs/catalogue/INDEX.md`,
`docs/progress.md` lui-même, `.cache/cloture-managers-*` et
`.cache/sauvegarde-catalogue-cloture-*`, et le rapport de clôture au
chemin **nommé en G0** : `docs/catalogue/managers/cloture-<date
d'exécution AAAA-MM-JJ>.md`, avec `test ! -e` avant réservation
(collision = suffixe horodaté noté au journal).

- `mkdir -p .cache` en tête de G0 et de G1 (il peut être nettoyé entre
  sessions) ; tout horodatage en **Europe/Brussels** (fuseau de
  l'utilisateur ; remplace Europe/Paris partout, y compris G4 et le
  rollback — même décalage, étiquette cohérente).
- **G1** : dès le manifeste écrit en création exclusive, consigner
  dans l'entrée G0 du journal son **chemin exact** (suffixé si
  collision) et son **SHA-256** — c'est l'ancre du §2, disponible
  pendant toute la reprise, pas seulement dans le rapport final.
  Le chemin consigné est la seule source des snippets G2/G3/G5.
- **Libération des zones (P2-R2)** : toute sortie écrit une entrée de
  clôture de réservation dans `docs/progress.md`, datée, avec l'état
  final nommé : succès G6, abandon avant G2, rollback complet, ou
  hybride assumé. L'entrée liste les artefacts `.cache` conservés
  (manifeste, sauvegarde, copies §6) ou supprimés, et leur date de
  suppression prévue. « Avant G2 : rien n'a été touché » est faux et
  retiré : l'abandon avant G2 laisse l'entrée de réservation,
  l'archive `.cache`, le manifeste et éventuellement
  `managers/archive/` vide — l'entrée de libération les nomme, et
  `archive/` n'est retiré (`rmdir`, jamais récursif) que s'il est
  vide et a été créé par cette clôture.

## 4. P1-R2 + P2-R4 — G5 re-hashe tout, avant écriture, mode préservé

Le snippet G5 du plan (§7) est remplacé par celui-ci : préambule §2,
re-hash complet des 150 rapports, slices, matrice, validateur
`ok=True`, hash des **octets écrits** asserté, mode de la queue
préservé (`mkstemp` crée en `0600`, la queue mesurée est en `0660` :
`os.fchmod` au mode relu avant `os.replace`), et classification des
échecs. La voie de repli `queue_manager.py` est **retirée** : si le
prototype `queue_alignement` est indisponible, arrêt — un écrivain
non atomique sans encoding ni fsync ne peut pas être la porte de
secours d'une porte atomique.

```python
# Préambule §2 collé ici (charger_manifeste_valide, constantes).
import os, stat, tempfile
from yourcut.catalogue.queue_alignement import regenerer_queue
from yourcut.catalogue.validateur_matrice import valider_catalogue

cat = pathlib.Path("docs/catalogue")
QUEUE_ATTENDUE = "0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385"
cible = cat / "managers" / "queue.json"
assert hashlib.sha256(cible.read_bytes()).hexdigest() == QUEUE_PERIMEE, \
    "queue en place != queue archivée en G4 : arrêt"
mode_avant = stat.S_IMODE(cible.stat().st_mode)

entrees = sorted((cat / "agents").iterdir())
assert len(entrees) == 150 and all(
    p.is_file() and not p.is_symlink() for p in entrees)
inventaire = {p.name: p.read_bytes() for p in entrees}
# P1-R2 : re-hash complet AVANT écriture — le hash de queue seul ne
# voit pas un contenu modifié à ids inchangés (reproduit §1).
hashes_reels = {nom: hashlib.sha256(c).hexdigest()
                for nom, c in inventaire.items()}
assert hashes_reels == manifeste["hashes_apres_attendus"], \
    "contenu de rapport bougé depuis G3 : arrêt, rien d'écrit"
assert hashlib.sha256((cat / "slices-150.json").read_bytes()).hexdigest() \
    == manifeste["slices_sha256"]
assert hashlib.sha256((cat / "MATRICE-1320.md").read_bytes()).hexdigest() \
    == manifeste["matrice_sha256"]
textes = {}
for nom, contenu in inventaire.items():
    try:
        textes[nom] = contenu.decode("utf-8")
    except UnicodeDecodeError:
        raise SystemExit(f"rapport non-UTF-8 : {nom} — arrêt")
rapport = valider_catalogue(
    textes, (cat / "slices-150.json").read_text(encoding="utf-8"))
assert rapport.ok and not rapport.erreurs
assert rapport.nb_fichiers == 150 and rapport.nb_lignes == 1320

tranches = json.loads((cat / "slices-150.json").read_text(encoding="utf-8"))
resultat = regenerer_queue(inventaire, tranches)
queue = resultat.exiger_valide()
assert (queue["agents_done"], queue["agents_missing"],
        queue["agents_invalid"]) == (150, 0, 0), resultat.resume()
assert resultat.queue_sha256() == QUEUE_ATTENDUE, resultat.resume()
texte = json.dumps(queue, ensure_ascii=False, indent=1).encode("utf-8")
assert hashlib.sha256(texte).hexdigest() == QUEUE_ATTENDUE  # octets écrits

fd, tmp = tempfile.mkstemp(dir=cible.parent, prefix="queue.json.", suffix=".tmp")
try:
    with os.fdopen(fd, "wb") as f:
        f.write(texte); f.flush(); os.fsync(f.fileno())
        os.fchmod(f.fileno(), mode_avant)   # pas de 0660 -> 0600 silencieux
    os.replace(tmp, cible)                  # atomique, même dossier
    # À partir d'ici la queue EST en place : un échec de fsync dossier
    # est un « après G5 » (§7), pas un G5 non fait. Ne pas relancer G5.
    dfd = os.open(cible.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
finally:
    if os.path.lexists(tmp):
        os.unlink(tmp)
assert hashlib.sha256(cible.read_bytes()).hexdigest() == QUEUE_ATTENDUE
print(resultat.resume())
```

- **Temporaire orphelin** (crash entre `mkstemp` et `finally`) : un
  `managers/queue.json.*.tmp` trouvé à la reprise n'est jamais
  supprimé à l'aveugle. L'identifier (nom, mtime, hash, taille),
  le consigner au journal, vérifier que `queue.json` en place est
  soit la périmée `142778b5…` (G5 non fait, reprise G5) soit
  l'attendue `0185699b…` (G5 fait, reprise G6), puis seulement
  supprimer le temporaire nommé. Tout autre hash de `queue.json` =
  arrêt + §7.
- **Porte G5** : pré-assertions complètes passées (manifeste ancré,
  150 hash, slices, matrice, validateur, 150/0/0, hash octets),
  écriture atomique + fsync, mode préservé, aucun `.tmp`, relecture
  disque conforme.

## 5. G4 corrigée — contrôle avant mutation, date dynamique (P2-R8)

Ordre inversé par rapport au plan §6 : le hash de la queue en place
est vérifié **avant** tout `mkdir` (une porte qui arrête ne doit rien
muter), et le nom d'archive porte la date d'exécution réelle, pas un
`2026-12-21` figé.

```bash
set -eu
sha256sum docs/catalogue/managers/queue.json
# attendu : 142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7
# si différent : ARRÊT avant toute mutation, re-mesurer, mettre les plans à jour
horodatage=$(TZ=Europe/Brussels date +%Y%m%d-%H%M%S-%Z)
jour=$(TZ=Europe/Brussels date +%Y-%m-%d)
mkdir -p docs/catalogue/managers/archive
archive="docs/catalogue/managers/archive/queue-$jour-perimee-88-62-0-$horodatage.json"
test ! -e "$archive" || { echo "collision: $archive"; exit 1; }
cp -n docs/catalogue/managers/queue.json "$archive"
sha256sum "$archive"   # doit égaler 142778b5… ; cp -n seul ne prouve rien
```

## 6. G6 corrigée — séquence de tests non ambiguë, éditions exactes (P2-R5)

Trois blocs séparés, dans cet ordre, avec arrêt explicite entre le
bloc 1 et le bloc 3. `-B` + `PYTHONDONTWRITEBYTECODE=1` partout :
aucun `__pycache__` écrit dans les zones réservées. Même règle pour
les tests réels **pré-renommage** de G1, dont la commande est
réénoncée ici (le plan ne la citait pas) : bloc 3 tel quel, avant G2,
avec en plus le validateur en mémoire attendu `ok=False`, exactement
20 erreurs `nom_non_padde`, 150 fichiers, 1 320 lignes (snippet §5 du
plan, assertion inversée et décodage gardé §2).

```bash
# BLOC 1 — tests synthétiques (après G5, avant toute édition de test)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.renommage_rapports.test_renommage_rapports \
  yourcut.catalogue.queue_alignement.test_queue_alignement \
  yourcut.catalogue.validateur_matrice.test_validateur_matrice
# === STOP : ne pas enchaîner. Faire les éditions du bloc 2, puis bloc 3. ===
```

**Bloc 2 — copies de sauvegarde puis éditions exactes.** Avant
d'éditer, copier les 3 fichiers de test, `INDEX.md` et (s'il existe
déjà) le rapport de clôture dans
`.cache/cloture-managers-avant-g6-<horodatage Europe/Brussels>/`
(création exclusive, hash de chaque copie consigné au journal) :
c'est la matière du rollback post-G6 (§7, P2-R1), sans dépendre de
l'extraction de l'archive G0. Éditions, et seulement celles-ci :

- `renommage_rapports/test_renommage_rapports.py`,
  `test_plan_reel_20_renommages_sans_toucher_au_disque` →
  renommé `test_plan_reel_canonique_sans_toucher_au_disque` :
  `len(plan.inchanges) == 150`, `plan.renommages == []`, noms =
  `agent-001.json`…`agent-150.json` ; boucle sur les 20 paires et
  `simuler_renommage`/`verifier_apres` retirés du test réel (ils
  restent couverts par les synthétiques) ; assertion « dossier
  inchangé » conservée.
- `queue_alignement/test_queue_alignement.py`,
  `test_reel_refus_non_paddes_puis_150_sur_150_simule` →
  `test_reel_150_sur_150_direct` : refus des 20 et simulation en
  mémoire retirés ; `regenerer_queue` sur l'inventaire réel donne
  directement `ok`, 150/0/0 ; assertion « queue réelle intacte »
  (hash avant/après) conservée.
- `validateur_matrice/test_validateur_matrice.py`, `test_catalogue_reel` :
  lecture par `iterdir()` total (exactement 150 entrées, fichiers
  réguliers non-symlinks) au lieu de `glob("agent-*.json")` aveugle
  aux parasites ; tolérance retirée : `rapport.ok` vrai,
  `rapport.erreurs == ()` ; compteurs, statuts et ids inchangés.

```bash
# BLOC 3 — tests réels mis à jour (après bloc 2 uniquement)
YOURCUT_CATALOGUE_REEL=1 PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.renommage_rapports.test_renommage_rapports \
  yourcut.catalogue.queue_alignement.test_queue_alignement \
  yourcut.catalogue.validateur_matrice.test_validateur_matrice
```

La fenêtre rouge (G2 → bloc 2) reste bornée à la session coordonnée ;
un rouge du bloc 3 avant bloc 2 n'est plus possible par copié-collé,
les blocs étant séparés par le STOP.

## 7. Rollback corrigé — complet après G6, gardé, atomique (P2-R1, P2-R6)

Principe inchangé : préserver la preuve avant de restaurer, état
cible nommé. Corrections : enchaînement gardé (`set -eu`, chaque
étape assertée avant la suivante — un `mv` raté ne peut plus être
masqué par un `cp -n` en exit 0), restauration **atomique** (jamais
de `cp` direct sur `queue.json` : temporaire exclusif + fsync +
`os.replace` + hash relu), renommage inverse en snippet, et
restauration des tests/index/rapport après G6.

- **Avant G2** : abandon avec entrée de libération (§3), pas « sans
  geste ».
- **G2 partiel / après G2 avant G5** : inchangé du plan §9 (reprise
  en avant préférée ; inverse paire par paire ; états nommés), avec
  le snippet inverse ci-dessous au lieu d'une description.
- **Après G5, échec G6, ou après G6** : ordre imposé —
  1. préserver la queue fautive (`mv -n` gardé, assertions d'existence
     des deux côtés) ;
  2. restaurer la queue périmée depuis l'archive G4 par le snippet
     atomique ci-dessous (hash relu `142778b5…`) ;
  3. si le bloc 2 de G6 a eu lieu : restaurer les 3 tests et
     `INDEX.md` depuis `.cache/cloture-managers-avant-g6-*/` (chaque
     copie re-hashée contre le journal avant restauration, même
     geste atomique par fichier) ; le rapport de clôture n'est pas
     supprimé : il est renommé `…-annule-<horodatage>.md` ou marqué
     « clôture défaite » en tête, jamais laissé annonçant une
     clôture défaite ;
  4. état cible décidé et nommé (défaut abandon = rollback complet :
     inverse des 20) ; entrée de libération au journal (§3).
  Sans l'étape 3, le rollback « complet » laissait tests et index sur
  l'état canonique contre un catalogue restauré non paddé : rouge
  permanent et index mensonger (P2-R1).
- **Crash pendant la restauration** : la queue restaurée étant
  écrite par `os.replace`, un crash laisse soit l'absence de
  `queue.json` (étape 1 faite, étape 2 non), soit la queue complète
  hashée — jamais une queue tronquée que `cp -n` refuserait ensuite
  d'écraser. Reprise : re-vérifier le hash en place, relancer
  l'étape manquante ; une queue tronquée héritée d'un ancien `cp`
  est préservée comme fautive (étape 1) puis restaurée (étape 2).

```bash
set -eu
horodatage=$(TZ=Europe/Brussels date +%Y%m%d-%H%M%S-%Z)
echec="docs/catalogue/managers/queue-echec-$horodatage.json"
test ! -e "$echec" || { echo "collision: $echec"; exit 1; }
mv -n docs/catalogue/managers/queue.json "$echec"   # 1. préserver la fautive
test -e "$echec" && test ! -e docs/catalogue/managers/queue.json
sha256sum "$echec"   # consigner avant de restaurer
```

```python
# 2. Restauration atomique depuis l'archive G4 (chemin noté au journal).
import hashlib, os, pathlib, tempfile

ARCHIVE_G4 = pathlib.Path("<archive G4 consignée au journal>")
cible = pathlib.Path("docs/catalogue/managers/queue.json")
assert not os.path.lexists(cible), "cible présente : étape 1 non faite, arrêt"
contenu = ARCHIVE_G4.read_bytes()
assert hashlib.sha256(contenu).hexdigest() == \
    "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7"
fd, tmp = tempfile.mkstemp(dir=cible.parent, prefix="queue.json.", suffix=".tmp")
try:
    with os.fdopen(fd, "wb") as f:
        f.write(contenu); f.flush(); os.fsync(f.fileno())
        os.fchmod(f.fileno(), 0o660)
    os.replace(tmp, cible)
    dfd = os.open(cible.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
finally:
    if os.path.lexists(tmp):
        os.unlink(tmp)
assert hashlib.sha256(cible.read_bytes()).hexdigest() == \
    "142778b54bab3e07fbf4be65639e809f26f29fe6f6d8d0a27e7a14d84b9dc1a7"
print("queue périmée restaurée, hash conforme")
```

```python
# Renommage inverse (rollback complet) : préambule §2 collé ici,
# puis le geste §4 du plan, sources et cibles échangées.
import os

cat = pathlib.Path("docs/catalogue")
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def fsync_dir(p):
    fd = os.open(p, os.O_RDONLY); os.fsync(fd); os.close(fd)

for r in manifeste["renommages"]:
    src, dst = cat / "agents" / r["cible"], cat / "agents" / r["source"]
    attendu = r["sha256"]
    s, d = os.path.lexists(src), os.path.lexists(dst)
    if s and not d:
        assert sha(src) == attendu
        os.link(src, dst); fsync_dir(src.parent)
        assert sha(dst) == attendu
        os.unlink(src); fsync_dir(src.parent)
    elif d and not s:
        assert sha(dst) == attendu  # déjà inversée (reprise)
    elif s and d:
        assert os.stat(src).st_ino == os.stat(dst).st_ino
        assert sha(src) == sha(dst) == attendu
        os.unlink(src); fsync_dir(src.parent)
    else:
        raise SystemExit(f"paire absente des deux côtés: {r}")
entrees = sorted((cat / "agents").iterdir())
assert len(entrees) == 150
hashes = {p.name: sha(p) for p in entrees}
assert hashes == manifeste["hashes_avant"], "retour avant non exact"
print("rollback complet : 150 noms et hash d'origine restaurés")
```

## 8. Sauvegarde G0 — restauration gardée et prouvée en G0 (P2-R7)

L'archive complète reste obligatoire ; elle cesse d'être une
protection de référence non testée : sa restauration est **prouvée
en G0**, en zone d'essai, avant de commencer.

1. Après création et hash de l'archive (plan §2, horodatage
   Europe/Brussels, `mkdir -p .cache` d'abord) : extraction d'essai
   dans `.cache/cloture-managers-restauration-essai-<horodatage>/`
   (création exclusive, jamais par-dessus l'arbre réel), puis
   vérification : 150 rapports présents, hash des 150 = inventaire
   G1 `hashes_avant` (ou, en G0 avant G1, hash recalculés du disque
   gelé), queue/slices/matrice = constantes §1. Échec = porte G0
   non passée, ne pas commencer. Le dossier d'essai est supprimé ou
   conservé selon l'entrée de libération (§3).
2. Restauration réelle, si nécessaire : extraction en zone d'essai
   comme ci-dessus, re-hash complet contre le manifeste ancré (§2),
   puis copie **sélective et nommée** des seuls chemins à restaurer
   (jamais d'extraction totale sur l'arbre : elle écraserait les
   éditions G6 et l'index sans les nommer), chaque fichier par le
   geste atomique du §7, refus si le fichier en place diffère à la
   fois de l'archive et de l'état attendu consigné (arrêt et
   rapport, pas d'écrasement), re-hash après copie.
3. L'archive G0 ne contient ni le manifeste G1 (`.cache/`, hors
   archive) ni l'entrée journal (`docs/progress.md`, hors
   `docs/catalogue`) : une restauration sélective ne peut donc pas
   effacer la trace de la clôture en cours. Le manifeste et le
   journal survivent à toute restauration et restent les ancres.

## 9. Correspondance QA → correction (remplace le §10 du plan)

| QA | Correction |
|---|---|
| P1-R1 manifeste cru sur parole | §2 : validation schéma + ancres externes (20 numéros, constantes, SHA consigné au journal dès G1) en tête de G2/G3/G5/inverse ; chemin du manifeste lu au journal, jamais par défaut ; assertions finales G2 (150, 20, 130 re-hashés) |
| P1-R2 re-hash promis non tenu en G5 | §4 : G5 re-hashe les 150 rapports, slices, matrice, validateur `ok=True`, avant écriture ; la promesse « re-hash à chaque porte » est tenue par les snippets, pas seulement énoncée |
| P2-R1 rollback incomplet après G6 | §6 bloc 2 (copies avant-g6 hashées) + §7 étape 3 (tests/index restaurés, rapport annulé nommé) |
| P2-R2 pas de libération, abandon faux | §3 : entrée de libération à toute sortie, artefacts nommés, `rmdir` conditionnel |
| P2-R3 chemins non réservables | §3 : zones exhaustives (progress, `.cache/cloture-managers-*`, matrice, scripts interdits), rapport nommé daté, `mkdir -p .cache`, chemin manifeste unique consigné |
| P2-R4 G5 mode/hash/ambiguïtés | §4 : mode préservé, hash des octets écrits asserté, fsync post-replace classé « après G5 », temporaire orphelin identifié avant suppression, repli `queue_manager.py` retiré |
| P2-R5 tests ambigus | §6 : 3 blocs séparés par STOP, `-B`, éditions exactes des 3 tests réels, commande pré-renommage et validateur « avant » réénoncés |
| P2-R6 rollback shell sans garde | §7 : `set -eu`, assertions entre étapes, restauration atomique, snippet inverse, reprise après crash décrite |
| P2-R7 sauvegarde sans restauration | §8 : extraction d'essai prouvée en G0, restauration sélective gardée, manifeste/journal hors archive |
| P2-R8 détails G3/G4 | §2 (décodage nommé), §5 (hash avant `mkdir`, date dynamique, Europe/Brussels) |
| P2-R9 sur-affirmations §10 | Le présent tableau ne décrit que les snippets ci-dessus ; « zones complètes » = liste §3, « re-hash à chaque porte » = §2+§4 |

Les fermetures déjà acquises (QA §4 : P1-1..P1-3, P2-1..P2-9 du plan
de corrections) restent valables telles quelles.

## 10. Checklist de l'exécutant (remplace celle du plan)

- [ ] G0 zones exhaustives (§3) réservées dans `docs/progress.md`,
      rapport nommé, gel confirmé, `mkdir -p .cache`, sauvegarde
      complète hashée **et restauration d'essai prouvée** (§8)
- [ ] G1 manifeste persisté ; chemin exact + SHA consignés au journal ;
      plan 20/130/0 ; tests réels pré-renommage verts (bloc 3, §6) ;
      validateur « avant » `ok=False`, 20 `nom_non_padde`
- [ ] G2 préambule §2 (manifeste ancré) + renommage `link`+`unlink`,
      assertions finales 150/20/130 re-hashés
- [ ] G3 préambule §2, dict de hash = manifeste, validateur
      `ok=True` 0 erreur, décodage gardé
- [ ] G4 hash queue vérifié avant `mkdir`, archive datée
      Europe/Brussels, hash `142778b5…` après copie
- [ ] G5 préambule §2, re-hash 150 + slices + matrice + validateur,
      150/0/0 + hash octets `0185699b…` avant écriture, atomique,
      mode préservé, aucun `.tmp`, relecture conforme
- [ ] G6 relecture disque, idempotence, matrice inchangée ; bloc 1
      synthétiques → STOP → copies avant-g6 + éditions exactes →
      bloc 3 réels verts ; `INDEX.md` à jour ; rapport écrit
- [ ] Sortie (succès, abandon ou rollback) : entrée de libération des
      zones au journal, état final nommé, artefacts `.cache` listés

## 11. Non fait / non vérifié par cette tâche

Renommage, archivage, régénération, rollback, restauration réels :
non exécutés (consigne). Snippets écrivains (§4, §7) non lancés
contre les fichiers réels ; seuls prédicats et reproductions §1 ont
été vérifiés en mémoire, et la syntaxe des blocs Python est contrôlée
par `ast.parse` après écriture. Comportement sur FS insensible à la
casse / sans hardlinks non testé (inchangé). Extraction d'essai §8
non exécutée ici : elle fait partie de la porte G0 de l'exécution.
Commit/push et régénération de `MATRICE-1320.md` : décisions
séparées, après clôture prouvée.
