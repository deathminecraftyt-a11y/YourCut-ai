# Prototype — Garde commit du lot notices (staging exact)

Date : 2026-12-21. Zone exclusive : ce document +
`yourcut/catalogue/notices_commit_gate_sim/` (`gate.py`, `fixtures.py`,
`demo.py`, `__init__.py`, `tests/test_notices_commit_gate.py`).
**Logique pure, aucun git réel, aucun commit/push, aucun MCP** : la
garde ne lit ni le disque, ni l'index git, ni le réseau. Elle reçoit
une liste d'entrées stagées `(chemin, sha256)` fournie par l'appelant
et rend un verdict. Le câblage à un vrai `git diff --cached` (ou hook
pre-commit) n'existe pas ici et reste à faire/prouver séparément.

## Objet

Le lot notices = les 9 fichiers `craft-libs-*` de `LICENSES/craft/`
(3 ATTRIBUTION, 3 MIT, 3 NOTICE — filmcraft/effectcraft/soundcraft),
aujourd'hui présents localement et non suivis par git. Quand ils
seront commités, le commit doit contenir **exactement** ces 9
fichiers, avec **exactement** les hash SHA-256 déclarés dans
`gate.py:DECLARED_LOT` — rien en trop, rien en moins, aucun contenu
modifié en silence. Hash recalculés sur disque le 2026-12-21
(`sha256sum LICENSES/craft/craft-libs-*`), cohérents avec
`PINNED_SHA256` de `notices_bundle_gate` (garde voisine, objet
différent : elle contrôle les listings d'artefacts packagés, celle-ci
contrôle le staging d'un commit).

## Règles contrôlées (`check_staging`)

Accepté ssi les 9 chemins déclarés sont présents, chacun une seule
fois, chacun avec son hash déclaré, et rien d'autre. L'ordre est
indifférent ; l'entrée peut être un mapping ou un itérable de paires
(la forme paires permet de détecter les doublons).

| Code | Déclencheur |
|---|---|
| `EXTRA_FILE` | chemin stagé hors du lot de 9 (y compris un voisin de `LICENSES/craft/`) |
| `MISSING_FILE` | fichier du lot absent du staging |
| `HASH_MISMATCH` | hash bien formé mais différent du déclaré (y compris deux hash du lot permutés) |
| `HASH_MALFORMED` | hash ≠ 64 hex minuscules (majuscules, court, `\n` final, non textuel) |
| `DUPLICATE_PATH` | même chemin stagé deux fois, même avec un autre hash |
| `PATH_NOT_CANONICAL` | absolu, `./`, `../`, `//`, antislash, espaces en bord, `/` final, non-ASCII (lookalike Unicode), vide, bytes |
| `ENTRY_MALFORMED` | entrée qui n'est pas une paire (chemin, hash) |

Principe : **aucune normalisation silencieuse**. Une variante de
casse donne `EXTRA_FILE` + `MISSING_FILE`, un `./` donne
`PATH_NOT_CANONICAL` + `MISSING_FILE` — la garde refuse et explique,
elle ne « corrige » jamais vers un chemin du lot.

## Preuves (2026-12-21)

- `python3 -m unittest yourcut.catalogue.notices_commit_gate_sim.tests.test_notices_commit_gate`
  → **24 tests, OK** (acceptation exact/ordre/mapping/générateur ;
  refus extra, manquant, vide, cumulés, voisin du lot ; hash modifié,
  permutés, majuscules, court, `\n`, non textuel ; casse, `./`,
  8 formes non canoniques, lookalike cyrillique, doublons, entrée
  malformée ; manifeste = 9 fichiers, hash bien formés).
- `python3 -m yourcut.catalogue.notices_commit_gate_sim.demo` →
  1 ACCEPTÉ (staging exact), 7 REFUSÉ avec codes (extra, manquant,
  hash, casse, `./`, doublon, vide).
- Passe critique adversariale : le `$` de regex acceptait un hash
  suivi de `\n` (refusé ensuite en `HASH_MISMATCH`, code trompeur) →
  corrigé en `fullmatch`, test de non-régression ajouté. Chemin en
  `bytes` refusé proprement ; `check_staging(None)` lève `TypeError`
  (erreur d'appelant, pas un verdict).

## Limites assumées / non vérifié

- **Aucun git réel** : extraction du staging depuis l'index
  (`git diff --cached --name-only`, hash des blobs stagés via
  `git ls-files -s` + `git cat-file`), hook pre-commit, et
  comportement sur renommage/suppression stagés ne sont ni codés ni
  prouvés. Le hash attendu ici est celui du **contenu fichier** ;
  l'équivalence avec le blob git (fins de ligne `autocrlf`, filtres
  clean/smudge, `.gitattributes`) n'est pas modélisée — à vérifier au
  câblage, surtout sous Windows.
- Modes de fichier (exécutable, symlink, submodule) non modélisés :
  un symlink au bon chemin avec le « bon » hash fourni par l'appelant
  passerait ; c'est l'extracteur réel qui devra refuser les modes
  ≠ fichier régulier.
- Le manifeste est figé : si un fichier du lot change légitimement
  (nouvelle version Craft), `DECLARED_LOT` doit être mis à jour dans
  le même geste, sinon la garde refuse — comportement voulu, mais la
  procédure de mise à jour n'est pas outillée.
- La garde ne prouve ni que les 9 fichiers sont les bons notices
  (contenu juridique), ni leur embarquement dans les artefacts
  (objet de `notices_bundle_gate`), ni l'état réel du dépôt.
- Aucune référence à `notices_commit_gate_sim` hors de sa zone
  (grep vérifié à la livraison) ; rien n'est câblé au produit, à la
  CI ou au MCP.
