# Enveloppe sûre queue_manager — prototype tmp seulement

- Date : 2026-12-21. Zone exclusive :
  `yourcut/catalogue/queue_manager_wrapper/` + ce fichier.
  **Aucun queue réel modifié, `queue_manager.py` ni exécuté ni patché,
  aucun commit/push.** Le hash de `managers/queue.json` réel
  (`142778b5…dc1a7`, périmé 88/62/0) et celui de `queue_manager.py`
  (`4418bcd6…eeff`) sont inchangés après les tests.
- Sources : `audit-queue-manager.md` (défauts 1–8 et plan patch
  minimal), `cloture-managers-v2.md` (SHA de référence), prototype
  pur `yourcut/catalogue/queue_alignement/` (`regenerer_queue`).
  Méthode : skill `root-cause-debugger` — cause racine = noms non
  paddés convertis en faux manquants silencieux + écriture avant
  verdict toujours code 0 ; l'enveloppe corrige ces deux causes à la
  frontière d'E/S, sans tolérer les noms non canoniques (option
  écartée par l'audit).

## Nature : tmp seulement, par construction

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m yourcut.catalogue.queue_manager_wrapper \
  --root <racine-tmp-ou-copie> [--check]
```

- `--root` est **obligatoire, sans valeur par défaut** : aucun chemin
  ne mène par défaut au catalogue réel (sans `--root`, argparse
  sort en code 2).
- La racine réelle `docs/catalogue/` du dépôt, ses parents, ses
  enfants, et tout chemin qui s'y résout par symlink (racine,
  `agents/`, `slices-150.json`, `managers/`, `managers/queue.json`)
  sont refusés nommément : `cible_reelle_interdite`, code 1, rien
  d'écrit. Le branchement sur le vrai `queue_manager.py` reste le
  geste coordonné **post-clôture** du plan de l'audit (retirer alors
  cette garde dans le même geste, avec les tests réels mis à jour).
- Arborescence attendue sous la racine fournie :
  `agents/agent-NNN.json`, `slices-150.json`,
  `managers/queue.json` (cible). `managers/` absent n'est créé
  qu'en mode écriture, après validation complète ; jamais en
  `--check`.

## Comportement

1. **Inventaire total** de `agents/` via `iterdir()`, aucun glob :
   tout fichier régulier (parasites compris) est transmis à
   `regenerer_queue`, qui juge les noms (`nom_non_padde` avec le nom
   attendu, `nom_sur_padde`, `numero_hors_plage`,
   `nom_non_conforme`, `doublon_numero`, …). Sous-répertoire/fifo =
   `entree_non_reguliere`, symlink (entrée, `agents/`, slices,
   `managers/`, queue) = `lien_symbolique_interdit`, `agents/`
   absent = `agents_absent` (distinct de `agents/` vide, état
   légitime 0/150/0). Tranches lues en UTF-8 strict
   (`slices_illisible` / `slices_non_utf8` / `slices_json_invalide`,
   puis validation des tranches par le prototype).
2. **Refus = rien d'écrit, code 1.** Toute la validation
   (inventaire + tranches + état de la cible) précède la moindre
   écriture. Chaque refus est nommé sur stderr, un par ligne :
   `refus: <code> <fichier>: <message>` ; aucun compteur sur stdout.
   La queue préexistante reste inchangée aux octets et au mtime,
   sans résidu temporaire (asserté par les tests).
3. **Succès = écriture atomique, code 0.** Temporaire dans
   `managers/` (`.queue.json.*.tmp`), écriture + `fsync`, mode de
   la queue existante préservé (`fchmod` avant rename ; création
   restrictive 0o600), `os.replace`, `fsync` du répertoire.
   Échec d'écriture = `ecriture_impossible`, cible d'origine
   inchangée, temporaire supprimé, code 1. Compteurs JSON affichés
   **après** écriture (`agents_done/missing/invalid`,
   `queue_sha256`, `check`, `ecrit`).
4. **`--check`** : régénère en mémoire, compare aux octets sur
   disque, n'écrit rien. Conforme = code 0 ; écart =
   `queue_differente` (SHA disque et régénéré nommés), queue
   absente = `queue_absente`, refus d'inventaire identiques au mode
   écriture — toujours code 1, rien d'écrit, `managers/` non créé.
5. **Sérialisation préservée** : `json.dumps(queue,
   ensure_ascii=False, indent=1)` en UTF-8, sans newline final,
   format du prototype à l'identique. Une queue 150/0/0 produite
   par l'enveloppe sur fixture tmp complète a pour SHA-256
   `0185699bea479a36e297c231f3e752439a975c5f570125b0e508cbad3d202385`
   — le SHA de référence mesuré par la clôture managers v2 (G1–G6),
   ici **simulé** sur rapports synthétiques conformes, pas sur le
   catalogue réel. L'enveloppe asserte ce SHA avant écriture dès
   que les compteurs sont 150/0/0 (`serialisation_inattendue`
   sinon, rien d'écrit).
6. **États légitimes conservés** (sémantique `queue_manager.py`) :
   rapport absent = `missing_reassigned_next`, rapport illisible ou
   ids non conformes (y compris `"5"`, `5.0`, `True` refusés comme
   ids par le prototype) = `invalid_to_fix` — écrits avec code 0.
   Seules les anomalies de nom/inventaire/tranches/cible refusent.

API mémoire équivalente, pour les tests et l'intégration future :

```python
from yourcut.catalogue.queue_manager_wrapper import executer, main
code = executer(racine_tmp, check=False)  # 0 écrit/conforme, 1 refus/écart
```

## Tests (fixtures tmp uniquement)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.queue_manager_wrapper.test_queue_manager_wrapper
# 28 tests OK — chaque fixture est un TemporaryDirectory
# (agents/ + slices-150.json + managers/queue.json périmée)
```

Couverture : succès 150/0/0 au SHA `0185699b…2385` exact (octets,
pas de newline, `audit qualité` en UTF-8 non échappé), idempotence,
mode préservé (0o640) et création 0o600 avec `managers/` absent,
états légitimes manquant/invalide/agents vide écrits code 0 ;
refus nommés rien-écrit code 1 (non paddé avec nom attendu,
parasites `README.md`/`agent-151`/`agent-0018`/`.DS_Store`, doublon
paddé+non paddé, sous-répertoire, symlinks entrée/`agents`/slices/
queue, slices absent/non-UTF8/JSON invalide, tranche manquante,
`agents/` absent, cible répertoire, `managers` fichier) avec queue
inchangée aux octets et au mtime et zéro résidu ; `--check`
conforme/périmée/absente/refus ; atomicité sous échec `os.replace`
simulé (cible inchangée, aucun résidu) ; garde tmp (racine réelle,
parents, enfant, symlink vers le réel, `managers` symlink vers le
réel, racine absente/vide/`None`/non-chemin/fichier — hash de la
queue réelle asserté inchangé) ; CLI en sous-processus (succès,
`--check`, refus code 1, sans `--root` code 2).

Non-régression voisins relancée le même jour : `queue_alignement` +
`cloture_managers_v2` + enveloppe = **68 tests OK, 2 réels opt-in
ignorés** (`YOURCUT_CATALOGUE_REEL=1` non posé).

## Non fait / non vérifié

- Branchement dans `docs/catalogue/queue_manager.py`, retrait de la
  garde tmp, exécution sur le catalogue réel : geste coordonné
  post-clôture (renommages + queue 150/0/0 réels d'abord), hors
  prototype. Tant que les 20 noms réels sont non paddés, l'enveloppe
  sur une copie fidèle du réel refuserait nommément les 20
  `nom_non_padde` — c'est le comportement voulu, prouvé sur fixture.
- Concurrence/TOCTOU : pas de verrou ; un écrivain concurrent entre
  inventaire et `os.replace` n'est pas détecté (le replace reste
  atomique, la queue écrite correspond à l'inventaire lu). À traiter
  par l'exécutant de clôture (réservation, re-hash par porte), pas
  par cette enveloppe.
- `fsync` du répertoire : un échec après `os.replace` réussi est
  signalé `fsync_repertoire_impossible` code 1 en disant que la
  queue **est** écrite ; non simulé par les tests (plateforme Linux
  du dépôt : fsync répertoire supporté).
- Commit/push, mise à jour d'`INDEX.md` et des tests réels voisins :
  décisions séparées, au geste de clôture.
