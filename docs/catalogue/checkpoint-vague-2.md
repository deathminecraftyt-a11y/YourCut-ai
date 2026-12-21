# Checkpoint vague 2 catalogue — recompte lecture seule

Instantanés : **2026-12-21 16:10:01 et 16:10:11 CET** (Europe/Brussels,
deux passes identiques), contrôle de mouvement **16:10:26 CET**,
dépôt `~/workspace/YourCut-ai`.
Méthode : comptages `find`/`grep`/`git` uniquement, aucun test relancé,
aucun commit. Seule écriture de cette tâche : ce fichier
(`docs/catalogue/checkpoint-vague-2.md`).

## ⚠️ Arbre en mouvement (signalé, chiffres datés non définitifs)

- `docs/catalogue/*.md` : **87** aux deux passes (16:10:01 / 16:10:11),
  puis **90** à 16:10:26 (**+3 en 15 s** : `plan-ai-tool-96.md`,
  `qa-plan-corrections-bde.md`, `qa-approval-verifier.md` en tête des
  plus récents). La vague écrivait donc encore pendant ce checkpoint.
- Ce fichier lui-même ajoute +1 doc après écriture (total mouvant).
- Référence vague 1 (`checkpoint-vague.md`, 15:59 CET) : 48 docs,
  169 dossiers prototypes, 1 449 `def test_`. En ~11 min :
  **docs 48 → 87/90, dossiers 169 → 182, `def test_` 1 449 → 1 772**.

## Docs — `docs/catalogue/` (16:10:11 CET)

- **`*.md` à la racine : 87** (90 à 16:10:26, voir ci-dessus).
- Récursif : **241 fichiers** = 87 `.md` + 152 `.json` + 2 `.py`
  (`build_matrix.py`, `queue_manager.py`).
- Sous-dossiers : `agents/`, `managers/` (`managers/queue.json`).
- **`agents/` : 150 fichiers `.json`, numéros 1–150 complets,
  0 manquant, 0 doublon** (extraction des numéros vérifiée).
- Plus récents à 16:10:11 (mtime CET) : `plan-synthese-v3.md`
  16:10:01 (35 168 o), `qa-plan-cloture-managers.md` 16:09:46,
  `ai-tool-mapping-prototype.md` 16:09:14, `audit-index-v2.md` 16:09:04,
  `manifest-diff-prototype.md` 16:08:59, `plan-sauvegarde-hors-vm.md`
  16:08:52, `plan-spec-v1.md` 16:08:26.
- `MATRICE-1320.md` : 475 250 o (inchangé depuis la vague 1).

## Prototypes — `yourcut/catalogue/` (16:10:11 CET)

**182 dossiers** (vague 1 : 169), aucun fichier à la racine.
Fichiers : **661 hors `__pycache__`** (1 047 avec, dont 386 fichiers
`__pycache__` — le total 957 de la vague 1 incluait le cache, ne pas
comparer les totaux de fichiers bruts entre vagues).

| Catégorie | Dossiers | Fichiers (hors cache) | `.py` | Fichiers de test | `def test_` |
|---|---|---|---|---|---|
| `agent_001`…`agent_150` | 150 | 537 | 380 | 150 | 1 043 |
| `p0_*` | 8 | 26 | 26 | 8 | 184 |
| `p1_*` | 6 | 33 | 31 | 8 | 148 |
| autres | 18 | 65 | 65 | 18 | 397 |
| **Total** | **182** | **661** | **502** | **184** | **1 772** |

- Agents, p0, p1 : `.py` et `def test_` **inchangés** depuis la vague 1
  (380/1 043, 26/184, 31/148).
- Croissance entièrement dans « autres » : 5 → **18 dossiers**,
  `def test_` 74 → **397** (+323, soit tout le delta 1 449 → 1 772).
  Les 18 : `ai_tool_mapping`, `alias_outils`, `approval_verifier`,
  `ci_gate`, `effect_catalogue`, `g1_processus`, `g1_processus_v2`,
  `jti_store`, `manifest_diff`, `normalisation_imports`,
  `notices_bundle`, `notices_collecteur`, `queue_alignement`,
  `registre_outils`, `renommage_rapports`, `resolution_matrice`,
  `spec_normalizer`, `validateur_matrice`.

## Tests statiques (comptage seul, aucune exécution)

- **1 772 occurrences `def test_`** (regex `^\s*(async )?def test_`
  sur les 502 `.py`), **184 fichiers de test** (`test_*.py`/`*_test.py`).
- Comptage statique ≠ tests verts : aucun test relancé dans cette tâche,
  les totaux « verts » annoncés dans les docs (ex. 311 dans
  `synthese-p0-p1.md`, écart p1 127 annoncés / 148 comptés déjà signalé
  en vague 1) ne sont ni confirmés ni infirmés ici. Les +323 `def test_`
  des 13 nouveaux dossiers « autres » restent à prouver par exécution.

## Git (16:10:11 CET, HEAD inchangé à 16:10:26)

- Branche `main`, HEAD **`1709a719e73be2a49dd67ceb7f538b074afbe290`**
  « CI partie par partie: 9 builds parallèles checkpoints, check
  fail-fast, cache-on-failure [skip ci] », 2026-12-21 13:18:06 +0000.
- Avance/retard vs `origin/main` : `0 0`. Staged : **0**.
- `git status --porcelain=v1` : **257 entrées** = 211 modifiés (` M`)
  + 46 non suivis (`??`, dossiers repliés) — identique aux vagues
  précédentes (15:52 / 15:59).
- `--untracked-files=all` : **1 233 fichiers réels** = 211 modifiés
  + **1 022 non suivis** (899 à 15:52 : +123, la vague catalogue).
- Diff des modifiés : 211 fichiers, +9 492 / −1 492 lignes (inchangé).
- Tout le travail catalogue reste hors git (dossiers non suivis).
- Aucun commit fait par cette tâche ; aucun autre fichier modifié.

## Non vérifié (evidence-based-completion)

- Aucun test relancé : 1 772 est un comptage statique, pas une preuve
  d'exécution ; qualité/contenu des 87–90 docs et 182 dossiers non audités.
- Chiffres déjà périmés à l'écriture : +3 docs entre 16:10:11 et
  16:10:26, vague toujours active — recompter avant tout usage décisionnel.
- Rien vérifié sur appareil réel ni en CI distante ; état distant
  au-delà de `0 0` vs `origin/main` local non rafraîchi (pas de fetch,
  lecture seule).
