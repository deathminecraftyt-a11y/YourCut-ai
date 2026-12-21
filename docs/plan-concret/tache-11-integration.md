# Tâche 11 — Audit intégration + plan de commits (lecture seule, 2026-12-21 ~19:47 CET)

## Verdict : PAS PRÊT pour intégration/push
Aucun commit, aucun push fait par cette tâche. Intégration finale seulement quand tâches 1-10 prouvées.

## Preuves mesurées (commandes réelles)
- `git status -sb` : `main...origin/main [ahead 4]` — 4 commits locaux non poussés
  (cbf1e22 licences, 92754e8 captures hors dépôt, 51081c3 matrice 1320, 2ccca94 docs catalogue, tous `[skip ci]`).
- Diff non commité : **325 fichiers modifiés** (12 248 insertions / 2 022 suppressions), 0 suppression, 0 renommage, 0 stagé.
- **1 605 fichiers non suivis** (16,1 Mo), dont **1 460 dans `yourcut/catalogue/`** (374 dossiers prototypes).
- Marqueurs de conflit (`<<<<<<<`/`=======`/`>>>>>>>`) : **0** dans modifiés + non suivis texte.
- Doublons exacts (SHA-256, .py > 200 o non suivis) : **0 groupe**.
- Tests CI Python rapides relancés localement : `python3 -m unittest yourcut.core.test_catalog yourcut.core.test_migrations yourcut.mcp.test_scopes`
  → **91 tests OK en 10,9 s** (nice -n 10, timeout 180). C'est un indice, pas la preuve complète.
- Machine : 4 cœurs, ~1,7 Go RAM disponible au moment de l'audit (autres agents actifs) → pas de suite complète lancée ici.

## Inventaire du diff par zone (modifiés / non suivis)
| Zone | Modifiés | Non suivis | Nature |
|---|---|---|---|
| craft/filmcraft | 83 | 1 | Rust (.rs/.toml) |
| craft/effectcraft | 78 | 1 | Rust + web |
| craft/soundcraft | 56 | 1 | Rust |
| yourcut/engines | 24 | 26 | Python moteurs |
| yourcut/web | 18 | 1 | JS/CSS/HTML + tests |
| yourcut/mcp | 8 | 22 | Python MCP local (agent_loop, approval, jobs…) |
| yourcut/core | 8 | 0 | Python noyau |
| yourcut/connexion | 5 | 0 | Python |
| docs/catalogue | 9 | 0 | Docs |
| .github/workflows | 5 | 0 | CI/packaging/release |
| packaging/* | 12 | 0 | linux/macos/windows/flatpak |
| racine (LICENSE, NOTICE, README, THIRD-PARTY) | 4+1 | 0 | Licence/identité |
| yourcut/catalogue | 0 | **1 460** | Prototypes agents (1 362 .py, 377 test_*.py) |
| yourcut/cli, pipeline, quantum_connection, wave20, templates, qa, export | ~9 | ~23 | Python |
| docs/* (captures, licence, parite, connexion, cli) | ~2 | ~31 | Docs + 10 PNG captures |
| .tmp-tests | 0 | 24 | **Junk de test — à exclure** |
| assets/logo, docs/*.patch | 0 | 3 | Logo .ico + patchs MCP Quantum |

Extensions modifiées : .rs 118, .toml 85, .py 46, .md 18, .json 12, .js 7, .yml 6, .sh 6, .png 5.

## Conflits / doublons / prototypes non importés (blocages exacts)
1. **Aucun checkpoint tâches 1-10** : `docs/plan-concret/` était vide à l'audit → critère d'entrée de la tâche 11 non rempli.
2. **`yourcut/catalogue/` (1 460 fichiers) non importé** : aucune référence `yourcut.catalogue` dans core/mcp/web/cli (grep vide).
   Ce sont des prototypes/simulateurs par agent. Décision requise avant commit : (a) commit séparé étiqueté prototypes non branchés,
   (b) tri + intégration par vagues (tâche 7), ou (c) exclusion. Ne pas mélanger avec le code produit.
   Idem non référencés depuis core/mcp/web : `yourcut/pipeline/`, `yourcut/quantum_connection/`, `yourcut/wave20/`
   (doublon fonctionnel probable avec `yourcut/connexion/` — trancher lequel est canonique).
3. **Junk à ne jamais committer** : `.tmp-tests/` (24 fichiers, dont `agent-connection.json`, `*.pid`, `secret.png` de test)
   → ajouter `.tmp-tests/` au `.gitignore` (actuellement absent) puis supprimer localement après accord.
4. **Captures** : `docs/captures/` 10 PNG non suivis (~3,4 Mo) alors que la décision P0-1/P1-8 (commit 92754e8)
   met les captures de preuve hors dépôt — vérifier si ce dossier doit aussi être ignoré avant tout `git add`.
5. **Patchs MCP Quantum** : `docs/mcp-quantum-yourcut-staged.patch` (0,19 Mo) + `docs/mcp-quantum-yourcut-preparation.patch`
   appartiennent à la tâche 12 (autre dépôt), pas à un commit YourCut produit ; les garder hors commits ou en docs séparées étiquetées.
6. **4 commits `[skip ci]` en avance** : aucun CI n'a validé ces commits ; le premier push déclenchera CI sur l'ensemble.
7. Secrets : aucun nom de fichier secret hors junk `.tmp-tests` ; `.gitignore` couvre .env/*.pem/*.key/*.token. Scan de contenu non fait (à faire avant push : gitleaks ou équivalent).

## Plan de commits atomiques (ordre, un push final seulement)
Pré-requis : checkpoints 1-10 verts, décisions blocages 2-5 tranchées, `.gitignore` corrigé.
1. `chore(gitignore): .tmp-tests + captures hors dépôt` (seul, d'abord)
2. `licence: LICENSE/NOTICE/THIRD-PARTY/LICENSES + scripts licences` (racine + scripts/check-craft-libs.sh, licences.sh)
3. `craft(filmcraft): …` puis 4. `craft(effectcraft): …` puis 5. `craft(soundcraft): …`
   (un commit par app : .rs+.toml+Cargo.lock ensemble, jamais mélanger les 3 apps)
6. `core: noyau + migrations` 7. `engines: moteurs` 8. `connexion: compte Quantum` (+ quantum_connection si canonique)
9. `mcp local: agent_loop/approval/jobs/registry + tests` (sans déploiement — tâche 12)
10. `web: UI + tests JS` 11. `cli/pipeline/templates/qa/export`
12. `packaging + workflows CI/release` (après le code qu'ils emballent)
13. `docs: catalogue/parite/licence/cli + README` 14. `catalogue prototypes` (si retenu, commit séparé explicite, en dernier)
Chaque commit : `git add <zone>` explicite (jamais `git add -A` vu les 1 605 non suivis), message avec preuves de tests de la zone.

## Tests complets lançables localement sans saturer (séquence)
Machine 4 cœurs / RAM partagée avec les autres agents → séquentiel, `nice -n 10`, un seul à la fois, jamais en parallèle des builds Rust.
1. Python rapide CI (prouvé ci-dessus, ~11 s) : les 3 modules ci-dessus.
2. Python complet hors catalogue : `python3 -m unittest discover -s yourcut -p 'test_*.py'` inclut les 377 tests catalogue —
   préférer par zone : core, mcp, engines, connexion, web, cli, pipeline (62 fichiers test hors catalogue).
   Référence historique docs/progress.md : 426 tests OK en 88,5 s (avant les ajouts actuels, à re-mesurer).
3. JS : tests `yourcut/web/tests/*.mjs` via node (vérifier la commande exacte dans le workflow avant).
4. Rust par app, séquentiel : `cargo test` dans craft/filmcraft, puis effectcraft, puis soundcraft
   (CI prévoit 150 min/app à froid avec cache ; en local, limiter `CARGO_BUILD_JOBS=2`, ne pas lancer si RAM dispo < 2 Go).
5. Statique : `bash scripts/check-craft-libs.sh`, `bash scripts/test-release-notes.sh`,
   `python3 scripts/release-notes.py --check docs/release-notes-v0.1.0-test.md`, `packaging/validate.py`
   (échec connu « marque amont » dans docs/progress.md — à re-vérifier, tâche 9/10).
6. Catalogue prototypes (si retenus) : leurs 377 tests séparément, étiquetés prototypes, jamais bloquants produit.

## Critères release SHA256 (à appliquer, pas encore remplis)
- Tag + notes honnêtes vérifiées par `scripts/release-notes.py --check` ; version cohérente packaging/identity.json.
- Artefacts par OS construits par CI partie par partie (release-test.yml), jamais depuis un arbre sale :
  `git status` propre sur le commit tagué, hash du commit cité dans les notes.
- SHA-256 publié pour chaque artefact (MSI/DMG/tarball/AppImage) + fichier `SHA256SUMS` dans la release ;
  vérification indépendante : re-télécharger un artefact, `sha256sum -c` OK (preuve, pas seulement le hash généré).
- Signature : alpha non signée assumée et écrite dans les notes (pas de prétention contraire).
- Aucun secret, aucun `.tmp-tests`, aucune capture sensible dans les artefacts ; licences/notices incluses (check-craft-libs vert).
- MCP Quantum : hors release YourCut (tâche 12, en dernier).

## Passe critique (critic-loop)
- Exactitude : chiffres mesurés à l'instant T ; les autres tâches écrivent en parallèle → re-mesurer avant tout commit.
- Sécurité : risque principal = `git add -A` embarquant `.tmp-tests/agent-connection.json` et captures ; mitigé par commits par zone + gitignore d'abord.
- Performance : suite Rust complète locale irréaliste sous charge multi-agents ; CI partie par partie reste la preuve build.
- Non vérifié ici : contenu des diffs Rust (118 .rs), scan secrets de contenu, tests complets, état des tâches 1-10 (checkpoints absents).
