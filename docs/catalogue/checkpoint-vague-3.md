# Checkpoint vague 3 catalogue — recompte lecture seule

Passes horodatées (Europe/Brussels) : **passe 1 commencée
2026-12-21 16:25:16 CET**, **passe 2 16:26:08–16:26:09 CET**,
contrôle **passe 3 16:26:14 CET**, dépôt `~/workspace/YourCut-ai`.
Méthode : lecture plain-file / comptages du système de fichiers et
scans texte statiques uniquement ; aucun test exécuté, aucun import du
code du dépôt, aucun commit/push. Seule écriture de cette tâche : ce
fichier (`docs/catalogue/checkpoint-vague-3.md`), qui ajoute lui-même
+1 `.md` aux compteurs ci-dessous après écriture.

## ⚠️ Arbre en mouvement (chiffres datés, non définitifs)

La vague écrivait pendant le checkpoint, preuves entre passes :

| Compteur | Passe 1 (16:25:16) | Passe 2 (16:26:08) | Passe 3 (16:26:14) |
|---|---:|---:|---:|
| `docs/catalogue/` récursif | 298 | 303 | 303 |
| dossiers `yourcut/catalogue/` | 197 | 198 | 198 |
| fichiers prototypes hors `__pycache__` | 709 | 718 | 718 |
| fichiers `__pycache__` | 394 | 398 | — |

- Fichiers modifiés à la seconde même des passes, ex. passe 2 :
  `docs/catalogue/notices-bundle-gate.md` et
  `plan-corrections-qa-synthese-v3.md` à 16:26:07,
  `yourcut/catalogue/ai_tool_mapping_v2/{mapping.py,
  test_ai_tool_mapping_v2.py}` à 16:26:08.
- Référence vague 2 (`checkpoint-vague-2.md`, 16:10:11 CET) :
  87 `.md` racine, 182 dossiers, 1 772 `def test_`. En ~16 min :
  **`.md` racine 87 → 149, dossiers 182 → 198,
  `def test_` 1 772 → 2 157** (méthode passe 2/3 ci-dessous).
- Recompter avant tout usage décisionnel ; ces chiffres sont déjà
  périmés à l'écriture.

## Docs — `docs/catalogue/` (passe 2, 16:26:08 CET)

- **Racine : 152 fichiers = 149 `.md` + 1 `.json`
  (`slices-150.json`) + 2 `.py`** (`build_matrix.py`,
  `queue_manager.py`).
- **Récursif : 303 fichiers = 149 `.md` + 152 `.json` + 2 `.py`.**
- Sous-dossiers : `agents/` (150 fichiers), `managers/`
  (1 fichier, `queue.json`).
- **Rapports agents : 150/150** — `agents/agent-001.json` …
  `agent-150.json`, numéros 1–150 complets, **0 manquant**
  (extraction des numéros vérifiée aux passes 1 et 2 ; aucun autre
  `agent-*.json`/`agent_*.json` dans le dépôt à la passe 1).
- Plus récents à la passe 2 (mtime CET) : `notices-bundle-gate.md`
  16:26:07 (5 387 o), `plan-corrections-qa-synthese-v3.md` 16:26:07
  (37 310 o), `cloture-managers-v2.md` 16:26:03,
  `index-generator-prototype.md` 16:25:40, `preuve-msi-windows.md`
  16:25:20, `registre-outils-v2.md` 16:25:19.

## Matrice 1320 (passes 1 et 2, inchangée)

- `MATRICE-1320.md` : **475 250 o, 1 481 lignes**, mtime
  2026-12-21 15:47:35 CET, sha256
  `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521`
  (identique aux deux passes, et taille inchangée depuis les
  vagues 1–2).
- `catalogue-fonctionnalites-1320.md` (passe 1) : 43 914 o,
  1 427 lignes, sha256
  `da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc`.
- `INDEX.md` (passe 1) : 10 529 o, sha256
  `3f7a70c62f225f359b2e821c710db1b84b4b824155700f9e676a369c985529c2`,
  mtime 16:00:41 — donc antérieur à une grande partie de la vague 3,
  à régénérer avant de s'y fier.

## Prototypes — `yourcut/catalogue/` (passe 2, 16:26:08 CET)

**198 dossiers**, 718 fichiers hors `__pycache__`
(558 `.py` + 151 `.json` + 9 `.md`), 398 fichiers `__pycache__`.

| Catégorie | Dossiers | Fichiers (hors cache) | `.py` | Fichiers de test | `def test_` |
|---|---:|---:|---:|---:|---:|
| `agent_001`…`agent_150` | 150 | 537 | 380 | 150 | 1 043 |
| `p0_*` | 8 | 26 | 26 | 8 | 184 |
| `p1_*` | 6 | 33 | 31 | 8 | 148 |
| autres | 34 | 122 | 121 | 33 | 782 |
| **Total** | **198** | **718** | **558** | **199** | **2 157** |

- Agents, p0, p1 : dossiers, `.py` et `def test_` **inchangés depuis
  la vague 2** (380/1 043, 26/184, 31/148). Toute la croissance est
  dans « autres » : 18 → **34 dossiers**, `def test_` 397 → **782**.
- Les 34 « autres » : `ai_tool_golden96`, `ai_tool_mapping`,
  `ai_tool_mapping_v2`, `alias_outils`, `approval_policy`,
  `approval_scopes`, `approval_verifier`, `approval_verifier_v2`,
  `ci_gate`, `cloture_managers_v2`, `effect_catalogue`,
  `effect_catalogue_v2`, `g1_processus`, `g1_processus_v2`,
  `index_generator`, `jobs_idempotence_v2`, `jti_store`,
  `jti_store_v2`, `manifest_diff`, `matrix_builder_v2`,
  `normalisation_imports`, `normalisation_imports_v2`,
  `notices_bundle`, `notices_bundle_gate`, `notices_collecteur`,
  `queue_alignement`, `registre_outils`, `registre_outils_v2`,
  `renommage_rapports`, `resolution_matrice`, `spec_normalizer`,
  `spec_normalizer_v2`, `statuts_correction_sim`,
  `validateur_matrice`.

## Tests statiques (comptage seul, aucune exécution)

- **2 157 occurrences `def test_`** (regex `^\s*(async )?def test_`
  sur les 558 `.py`, passes 2 et 3 identiques), **199 fichiers de
  test** (`test_*.py`/`*_test.py`). Passe 1, méthode plus étroite
  (`def test_` non-async dans les seuls `test_*.py`, 197 fichiers) :
  2 116 — ne pas comparer les deux méthodes entre elles.
- Comptage statique ≠ tests verts : aucun test relancé dans cette
  tâche (lecture seule). Les totaux « verts » annoncés dans les docs
  de la vague ne sont ni confirmés ni infirmés ici ; les +385
  `def test_` des 16 nouveaux dossiers « autres » depuis la vague 2
  restent à prouver par exécution.

## Notices copiées (passe 2, hashes recalculés)

- **9/9 fichiers craft-libs présents** dans `LICENSES/craft/`
  (`craft-libs-{ATTRIBUTION,NOTICE,MIT}-<app>-<rév.>` pour
  filmcraft `52b9746`, effectcraft `a754ce6`, soundcraft `abe14c9`),
  tailles et sha256 **conformes** à `rapport-copie-notices.md` :
  ATTRIBUTION filmcraft 54 345 o `07f8e3bf…dcd33`, effectcraft et
  soundcraft 53 810 o `4165837a…c20e` ; NOTICE ×3 46 793 o
  `03c6852f…8f54` ; MIT ×3 1 102 o `2f42c0ca…6d26`.
- `LICENSES/` : 26 fichiers au total, dont 16 dans `LICENSES/craft/`
  (7 préexistants + 9 copiés) ; `LICENSES/Apache-2.0.txt` 10 174 o,
  sha256 `0d542e0c…94594`, non dupliqué (aucun autre fichier Apache
  sous `LICENSES/`).
- Fermeture documentaire en place : `NOTICE` 2 528 o, sha256
  `67ae5091…ab7a` (mtime 16:23:36) et `LICENSES/README.md` 8 084 o,
  sha256 `08b1a596…2780` (mtime 16:23:30) — identiques aux hashes
  post-édition de `rapport-fermeture-notices.md`.
- **Non prouvé ici** : embarquement des 9 fichiers dans un
  installeur/bundle livré (aucun listing d'artefact), réserves forks
  storytold egui/CPAL et relecture juridique toujours ouvertes
  selon les rapports sources.

## Décisions v3 (`decisions-nlox-v3.md`, lu en entier)

- Fichier : 15 803 o, 285 lignes, sha256
  `8a7a0f0399f465cd9017c82d2445f1ac63c2a0b1d6ff26d5f0cef68ced08ba7e`,
  mtime 16:22:25 CET (inchangé entre passes 1 et 2).
- **20 décisions, aucune prise** : 9 P0 (P0-1 sauvegarde, P0-7
  registre/gel des noms/compteur, P0-9 honnêteté compteur IA — ordre
  immédiat P0-1 → P0-7 → P0-9 — puis P0-2 portes CLI/MCP, P0-3
  approbation signée, P0-8 OAuth, P0-4 consentement voix, P0-5
  export CRF/Mbps, P0-6 FFmpeg/licences) et 11 P1 (P1-1…P1-11).
  Les options A sont des recommandations des sources, réponse
  copiable « oui aux A » fournie dans le fichier.
- Conflit de compteurs d'outils signalé en tête : « 72 » = trois
  compositions différentes (70 ; 70→72 ; 72 exact cœur, ≤ 91 avec
  collaboration) ; « 82 » absent des sources, à ne pas utiliser sans
  formule. Écarts annexes : cible maturité ~103 vs ~102, noms
  hérités gelés 7 vs 15.
- Déjà décidé, non redemandé : `yourcut.*` dans le MCP Quantum
  unique en toute dernière étape, aucun achat sans accord, style
  bleu royal translucide. Sans P0-1 : aucun codage dans l'arbre
  (règle R0), lecture/prototype seulement.

## Git — HEAD lu en plain-file, staged/porcelain NON re-mesurés

- `.git/HEAD` = `ref: refs/heads/main` ;
  `.git/refs/heads/main` =
  **`1709a719e73be2a49dd67ceb7f538b074afbe290`** (passes 1 et 2,
  identique aux vagues précédentes ; le `packed-refs` porte un
  ancien `2bd81667…`, la ref libre fait foi).
- **Staged / porcelain frais : non vérifiés dans cette tâche.**
  Un avis système d'exécution a interdit de lancer des commandes
  git (même `status`) dans ce dépôt pendant cette tâche ; la
  lecture plain-file ci-dessus est tout ce qui a été fait côté git.
  À re-mesurer par le coordinateur avant tout gel/commit.
- Derniers chiffres connus, **datés et périssables, non confirmés
  ici** : vague 2 à 16:10:11 CET — staged 0, porcelain 257 entrées
  (211 modifiés + 46 non suivis repliés), 1 022 non suivis en
  `--untracked-files=all`, avance/retard `0 0` vs `origin/main`
  local ; `decisions-nlox-v3.md` (mtime 16:22:25) cite de son côté
  HEAD `1709a719…`, 211 modifiés, 1 053 non suivis, 0 stagé,
  ~50 600 ignorés non classés. L'écart 1 022 → 1 053 illustre
  l'arbre en mouvement ; tout le travail catalogue reste hors git.
- Aucun commit/push fait par cette tâche ; aucun autre fichier
  modifié par elle.

## Non vérifié (evidence-based-completion)

- Aucun test exécuté, aucun code importé : 2 157 est un comptage
  statique, pas une preuve d'exécution ; qualité/contenu des
  149 docs et 198 dossiers non audités.
- Staged/porcelain/ignorés frais non mesurés (avis système ci-dessus)
  ; état distant non rafraîchi (pas de fetch).
- Chiffres déjà périmés à l'écriture (arbre en mouvement, +5 docs et
  +1 dossier entre les passes 1 et 2) ; rien vérifié sur appareil
  réel, en CI distante, ni dans un artefact livré (notices).
- Décisions v3 : consolidation documentaire relue, aucune décision
  de Nlox enregistrée dans le fichier à 16:26 CET.
