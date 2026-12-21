# Prototype exécuteur clôture managers — dry-run shell sûr (tmp seulement)

- Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/cloture_executor_sim/`
  + ce fichier. **Simulation `/tmp` seulement : aucun renommage,
  aucune régénération, aucun archivage réels, aucun commit/push.**
  Garde dure en code : toute racine hors du répertoire temporaire
  système est refusée (`_racine_tmp_sure`), donc le prototype ne peut
  pas toucher le dépôt. Vérifié après coup : `docs/catalogue/managers/`
  ne contient toujours que `queue.json` (pas d'`archive/`).
- Sources : `cloture-managers-v2.md` (simulateur pur G1–G6, ancres
  réelles) et `qa-plan-corrections-qa-cloture.md` (P1-S1..S3, P2-S1..S5),
  relus contre `plan-corrections-qa-cloture.md`. Ce prototype code les
  gestes que la QA trouvait encore en prose ou non gardés, sur une
  fixture synthétique pleine taille (150 rapports, 20 non paddés aux
  mêmes numéros, queue périmée 88/62/0 en mode 0660) créée en tmp.

## Failles QA fermées en code

| Faille | Fermeture prouvée |
|---|---|
| P1-S1 tuple | `plan.renommages == ()` asserté (type tuple vérifié) ; test prouve `() != []` ; le shell généré contient `== ()`, jamais `== []` |
| P1-S2 hash humains | Assertions programmées qui lèvent avant mutation : G4 hash queue asserté **avant** `mkdir` (test : hash faux ⇒ `archive/` jamais créé, en Python **et** en shell exécuté en tmp), hash d'archive après copie, compte sauvegarde asserté (`test "$(tar … \| grep -c …)" = "150"`), hash fautive asserté au rollback. Aucun `sha256sum` d'affichage seul dans le shell généré (test ligne par ligne) |
| P1-S3 gestes en prose | Codés : copies avant-G6 (dossier exclusif, hash journalisés, re-hashés contre le journal au rollback), restauration tests/index atomique par fichier, rapport préexistant **refusé en G0** (tranché ; au rollback, copie restaurée si elle existe, sinon renommage `…-annule-…`), intention + état cible de rollback journalisés **avant** l'étape 1 (ordre asserté dans le journal), extraction tar d'essai gardée (ci-dessous) |
| Tar anti-traversée/symlink | Hash d'archive asserté, **tous** les membres validés avant extraction : `..`, chemin absolu, antislash, hors préfixe, symlink, hardlink, device/fifo, doublon refusés ; extraction manuelle `O_EXCL`, modes forcés 0600/0700 (ni owner ni permissions de l'archive) ; destination exclusive (`lexists`) ; suppression d'essai bornée (tmp, non-symlink, aucun symlink dedans). 6 cas hostiles testés : rien d'extrait |
| P2-S1 manifeste par défaut | Aucun chemin par défaut : placeholder `<…>` et motif `.cache/cloture-managers-*.json` assertés ; fichier régulier non-symlink exigé partout (`lstat`), y compris renommage inverse et sauvegarde G0 (symlink refusé dès G0, avant réservation) |
| P2-S2 fchmod/fsync | `fchmod` avant `fsync` partout ; mode relu juste avant écriture ; rollback restaure le mode **mesuré** de l'archive (0660 prouvé), pas un 0o660 figé. Propriétaire/ACL/xattrs non préservés par `os.replace` : dit ici et en docstring |
| P2-S4 réservation consultative | Réservation atomique simulée : `mkdir` exclusif (un seul gagnant, testé), jeton propriétaire (libération au mauvais jeton refusée), zones + jeton journalisés, libération journalisée avec état final à toute sortie réussie. Orpheline jamais reprise automatiquement : arrêt nommé |
| P2-S5 reprise | Un seul horodatage, jour dérivé (pas deux appels `date`) ; collisions en `lexists` (symlink cassé vu) ; rollback reprenable si `queue.json` déjà absent (testé) ; dossier à la place de la queue refusé avant tout déplacement |

Portes simulées G0–G6 sur la fixture : réservation + sauvegarde tar
hashée au journal + restauration d'essai prouvée (150 agents re-hashés)
→ manifeste exclusif (chemin + SHA journalisés) → renommage
`link`+`unlink` hash asserté par paire → re-hash complet → archivage
queue gardé → re-hash 150 + slices + matrice avant écriture atomique
de la queue (compteurs et hash assertés, mode 0660 préservé, relecture)
→ copies avant-G6 + éditions simulées + `renommages == ()` + rapport
exclusif → libération. Puis rollback complet journalisé : retour exact
prouvé (150 noms/hash d'origine, queue périmée restaurée, tests
restaurés à l'octet, rapport annulé nommé).

## Shell sûr généré

`generer_shell_sur(queue_perimee_sha, queue_attendue_sha, horodatage)`
produit le script dry-run (`set -eu`, assertions `test "$(sha256sum …)"
= …` avant `mkdir`, `test ! -e` + `test ! -L`, compte tar asserté,
tuple `()`), refuse tout hash/horodatage non rempli. Il n'est **pas**
exécuté contre le dépôt ; les tests vérifient `bash -n` et exécutent
le bloc G4 en tmp avec un hash faux : exit ≠ 0 et `archive/` non créé.

## Tests (preuve, 2026-12-21)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest \
  yourcut.catalogue.cloture_executor_sim.test_cloture_executor_sim
# Ran 12 tests — OK
```

12 tests tmp : G0–G6 complet + rollback journalisé (ordre du journal,
retour exact), reprise queue absente, G4 hash faux sans `mkdir`,
G5 contenu bougé à ids inchangés sans écriture, rapport préexistant /
placeholder manifeste / symlink refusés, réservation atomique
(un gagnant, jeton), tar hostile ×6 + tar sain, shell (assertions,
syntaxe, exécution tmp G4), racine hors tmp refusée.

## Non fait / non vérifié

- Exécution réelle G0–G6 sur le dépôt : hors prototype, geste
  coordonné ultérieur. Les ancres réelles restent celles de
  `cloture-managers-v2.md` ; la fixture tmp a ses propres hash.
- Réservation réelle dans `docs/progress.md` partagé, expiration/
  reprise d'orpheline après crash, gel des plans/QA pendant
  l'exécution (P2-S4 restant) : décisions du coordinateur, non simulées.
- FS insensible à la casse / sans hardlinks, ACL/xattrs réels,
  processus écrivains concurrents : non testés.
- Commit/push, intégration `queue_manager.py`, régénération matrice :
  décisions séparées, après clôture prouvée.
