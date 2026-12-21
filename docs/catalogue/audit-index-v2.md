# Audit INDEX v2 — liens, totaux, orphelins, doublons de thèmes (lecture seule)

- Instantané de recompte : **2026-12-21 16:08:44 CET** (15:08:44 UTC), par script Python en lecture seule sur `docs/catalogue/*.md` (niveau supérieur uniquement).
- Zone exclusive de cette tâche : ce fichier `audit-index-v2.md`. **`INDEX.md` non modifié, aucun autre document modifié, aucun commit.**
- Avertissement de dérive : la vague d'agents parallèles écrit pendant l'audit — 80 `.md` au premier comptage (16:07:50 CET), **81** au recompte de 16:08:44 CET (`plan-spec-v1.md` arrivé entre les deux). Avec le présent fichier, le total passe à **82**, et ce fichier est lui-même orphelin vis-à-vis d'`INDEX.md` tant que l'index n'est pas régénéré. **Recompter avant de citer tout total ci-dessous.**

## Verdict en une ligne

L'arithmétique interne d'`INDEX.md` est **exacte pour son instantané** (54 indexés, 0 lien cassé, lignes et H1 tous justes), mais l'index est **déjà périmé** : **26 documents orphelins** (hors `INDEX.md` lui-même) sont arrivés après son instantané de 16:00 CET, soit un tiers du corpus actuel non indexé.

## 1. Totaux recompés

| Compteur | INDEX.md (16:00 CET) | Recompte 16:08:44 CET | Écart |
|---|---:|---:|---:|
| Documents `.md` indexés (cibles uniques liées) | 54 | 54 | 0 |
| `INDEX.md` lui-même | 1 | 1 | 0 |
| Documents `.md` orphelins (présents, non liés, hors INDEX) | 0 (à l'instantané) | **26** | **+26** |
| Total `.md` niveau supérieur | 55 | **81** (82 avec cet audit) | +26 |
| Liens Markdown dans `INDEX.md` | — | 75 (54 cibles uniques) | — |
| Liens cassés dans `INDEX.md` | — | **0 / 75** | — |
| Hors périmètre présents | `agents/`, `managers/`, `build_matrix.py`, `queue_manager.py`, `slices-150.json` | identiques ; `agents/` = 150 JSON, `managers/` = 1 JSON | conforme |

- Les 75 liens pour 54 cibles s'expliquent par la section « Doublons et documents périmés » d'`INDEX.md` : 20 cibles y sont reliées une 2e fois (`synthese-50agents.md` une 3e fois). Ce sont des renvois voulus, pas des doublons de lignes de tableau.
- `docs/catalogue/` est entièrement non suivi par git (`git status` : `?? docs/catalogue/`, 0 fichier suivi) : aucun de ces documents n'est commité à l'instantané.

## 2. Sections d'INDEX.md : annoncées vs lignes réelles

| Section | Annoncé | Lignes de tableau recompées | État |
|---|---:|---:|---|
| 1. Catalogue et matrice (source) | 2 | 2 | OK |
| 2. Synthèses et checkpoints | 6 | 6 | OK |
| 3. Décisions à trancher (Nlox) | 2 | 2 | OK |
| 4. P0 — contrats bloquants | 8 | 8 | OK |
| 5. P1 — contrats par domaine | 6 | 6 | OK |
| 6. Intégration vagues A–G | 7 | 7 | OK |
| 7. QA du catalogue | 7 | 7 | OK |
| 8. Plans, prototypes, registre et CI | 10 | 10 | OK |
| 9. Sécurité — baseline | 1 | 1 | OK |
| 10. Licence et attribution | 1 | 1 | OK |
| 11. Sauvegarde et restauration | 3 | 3 | OK |
| 12. Arrivés pendant l'inventaire | 1 | 1 | OK |
| **Total** | **54** | **54** | **OK** |

- **Lignes** : pour les 54 documents indexés, le nombre de lignes annoncé égale le recompte (`wc -l`, sauts de ligne) — **0 écart**.
- **Titres H1** : pour les 54 documents indexés, le titre annoncé égale le premier H1 réel du fichier — **0 écart**. Tous les 81 fichiers ont un H1 ; aucun H1 en double exact.

## 3. Liens cassés

- **`INDEX.md` : 0 lien cassé sur 75.** Toutes les cibles existent dans `docs/catalogue/`.
- **Ensemble du catalogue** : les seuls liens Markdown `[...](...)` de tout `docs/catalogue/*.md` sont les 75 d'`INDEX.md` (0 lien externe, 0 ancre seule) — donc **0 lien Markdown cassé dans tout le périmètre**. Les autres documents citent leurs références en `` `code` ``, pas en liens.
- **Références en `` `code` ``** : 525 occurrences de jetons `` `*.md` `` (154 jetons uniques). 14 cibles plausibles sont introuvables telles quelles depuis la racine du dépôt, mais ce ne sont **pas des liens cassés** : fichiers futurs proposés par les plans (ex. `LICENSES/craft/craft-libs-ATTRIBUTION-*.md`, `docs/catalogue/managers/cloture-2026-12-21.md`), chemins externes aux dépôts Craft (ex. `ATTRIBUTION.md`, `docs/effects.md` côté effectcraft), mentions négatives explicites (`synthese-v2.md` signalé absent par `qa-integration-bde.md` ; `integration-g.md` écarté au profit de `integration-g-securite.md` par `synthese-integration.md`), ou raccourcis (`integration-b/c/d.md`). Classification exhaustive des 14 non faite (voir « Non vérifié »).

## 4. Documents orphelins (26, arrivés après l'instantané INDEX)

Classement suggéré d'après nom + H1 (lignes = recompte `wc -l` à 16:08:44 CET) :

### Prototypes (10) — à rattacher à la section 8 ou à une section dédiée

| Document | Lignes | H1 |
|---|---:|---|
| `alias-outils-prototype.md` | 115 | Prototype de la table d'alias des outils — résolution pure ancien → canonique |
| `approval-verifier-prototype.md` | 83 | Prototype vérificateur d'approbation Ed25519/JWKS |
| `effect-catalogue-prototype.md` | 78 | Prototype catalogue d'effets généré — logique pure (intégration D) |
| `g1-processus-v2-prototype.md` | 115 | G1 — Prototype validation processus v2 (corrections QA) |
| `jti-store-prototype.md` | 89 | Prototype — Magasin `jti` d'approbation durable (logique pure) |
| `normalisation-imports-prototype.md` | 170 | Prototype normalisation des imports catalogue — plan dry-run AST |
| `notices-bundle-prototype.md` | 131 | Prototype manifeste notices bundle — entrées par app, dédup par hash |
| `notices-collecteur-prototype.md` | 115 | Prototype collecteur notices — Cargo.lock et cache en lecture seule |
| `queue-alignement-prototype.md` | 107 | Alignement queue_manager ↔ catalogue — prototype logique pure |
| `resolution-matrice-prototype.md` | 155 | Prototype de résolution `ai_tool` de la matrice — registre / alias / `ui_only` |

### Plans (7) — section 8

| Document | Lignes | H1 |
|---|---:|---|
| `plan-agent-loop-approbation.md` | 344 | Plan de recâblage `agent_loop` — approbation signée Ed25519/JWKS |
| `plan-cloture-managers.md` | 240 | Plan de clôture managers catalogue — après renommage canonique |
| `plan-copie-notices.md` | 223 | Plan copie notices craft-libs — coordinateur, par app/révision |
| `plan-corrections-bde.md` | 442 | Plan de corrections B / D / E — suite à `qa-integration-bde.md` |
| `plan-gel-noms-outils.md` | 288 | Plan de gel des noms d'outils — P0-7 (prêt à approuver, aucun enregistrement) |
| `plan-lots-hk.md` | 441 | Plan lots H–K — captions/voix, IA média, collaboration et marketplace `ui_only` |
| `plan-spec-v1.md` | 372 | Plan — `spec.json` canonique v1 (YourCut, catalogue agents) |

### QA (7) — section 7

| Document | Lignes | H1 |
|---|---:|---|
| `qa-effect-catalogue.md` | 232 | QA prototype catalogue d'effets — vérification indépendante |
| `qa-g1-processus.md` | 224 | QA G1 — Prototype processus (`g1_processus/`) |
| `qa-integration-bde.md` | 273 | QA critique — plans d'intégration B / D / E (critic-loop, lecture croisée) |
| `qa-jti-store.md` | 146 | QA — Prototype magasin `jti` (`jti_store`) |
| `qa-renommages-vagues.md` | 215 | QA renommages d'outils — vagues A–D (validation, aucun enregistrement) |
| `qa-synthese-integration.md` | 153 | QA critique — `synthese-integration.md` (critic-loop, lecture seule) |
| `qa-synthese-v2.md` | 253 | QA critique — `synthese-integration-v2.md` (critic-loop, lecture croisée) |

### Synthèse et réconciliation (2) — section 2

| Document | Lignes | H1 |
|---|---:|---|
| `synthese-integration-v2.md` | 564 | Synthèse intégration v2 — ordre corrigé, lots propriétaires, critères de sortie |
| `reconciliation-outils-vagues.md` | 167 | Réconciliation des compteurs d'outils — vagues A–E |

Total orphelins : 10 + 7 + 7 + 2 = **26**. Si l'index est régénéré, les sections 2, 7 et 8 passeraient respectivement à 8, 14 et 27 (ou 17 + 10 si les prototypes gagnent leur propre section), pour un total indexé de 80 (+ cet audit = 81, + `INDEX.md` = 82 fichiers).

## 5. Doublons et chevauchements de thèmes

- **Aucun doublon exact** : les 81 fichiers ont des empreintes SHA-256 toutes différentes ; aucun H1 identique.
- **Quasi-doublon unique** (similarité de contenu par shingles de 5 mots, Jaccard) : `decisions-nlox-v2.md` ↔ `decisions-nlox.md` à **0,387** — attendu et déjà signalé par `INDEX.md` (la v2 « remplace » la v1, en-tête ligne 3). Toutes les autres paires sont ≤ 0,082 (`plan-corrections-bde.md` ↔ `qa-integration-bde.md`, plan qui répond à sa QA) : pas de copie cachée.
- **Paires v1/v2 où la v1 devient historique** (à signaler dans un futur index, comme `decisions-nlox.md`) :
  - `synthese-integration.md` (v1, indexée §2) → `synthese-integration-v2.md` (orpheline) corrige les 8 incohérences de `qa-synthese-integration.md` ; `qa-synthese-v2.md` critique la v2. Lire la v2, garder la v1 comme historique.
  - `g1-processus-prototype.md` (v1, indexée §12) → `g1-processus-v2-prototype.md` (orpheline), « successeur » fermant les six écarts de `qa-g1-processus.md`.
  - `decisions-nlox.md` → `decisions-nlox-v2.md` : déjà traité par `INDEX.md`.
- **Thèmes éclatés en plusieurs documents complémentaires** (pas des doublons, mais à lire ensemble ; comptages d'après nom de fichier + H1, un document peut apparaître dans plusieurs thèmes) :
  - **Outils / registre / alias / renommage (10)** : `plan-registre-outils.md`, `registre-outils-prototype.md`, `alias-outils-prototype.md`, `resolution-matrice-prototype.md`, `plan-gel-noms-outils.md`, `qa-outils-91-150.md`, `qa-renommages-vagues.md`, `reconciliation-outils-vagues.md`, `renommage-rapports.md`, `plan-cloture-managers.md`.
  - **Approbation / auth / jti (8)** : `p0-approbation-auth.md`, `p0-deux-chemins-mcp.md`, `p0-consentement-voix.md`, `p1-connexion.md`, `plan-agent-loop-approbation.md`, `approval-verifier-prototype.md`, `jti-store-prototype.md`, `qa-jti-store.md`.
  - **Licence / notices / attribution (6)** : `p1-licence.md`, `plan-licence-suite.md`, `attribution-craft-libs.md`, `plan-copie-notices.md`, `notices-bundle-prototype.md`, `notices-collecteur-prototype.md` — `INDEX.md` n'en signalait que 3, les 3 nouveaux sont orphelins.
  - **Synthèses d'intégration et leurs QA (4)** : `synthese-integration.md`, `synthese-integration-v2.md`, `qa-synthese-integration.md`, `qa-synthese-v2.md`.
  - **Processus / MLT / G1 (4)** : `p0-mlt-processus.md`, `g1-processus-prototype.md`, `g1-processus-v2-prototype.md`, `qa-g1-processus.md`.
  - **Effets / templates (4)** : `integration-d.md`, `p0-templates.md`, `effect-catalogue-prototype.md`, `qa-effect-catalogue.md`.
  - **Normalisation / imports (3)** : `plan-normalisation.md`, `plan-tests-ci.md`, `normalisation-imports-prototype.md`.
  - **Queue / managers (2)** : `queue-alignement-prototype.md`, `plan-cloture-managers.md` (+ `queue_manager.py` et `managers/queue.json` hors périmètre).
- **Préfixes** (81 fichiers) : `qa-` 14, `plan-` 13, `p0-` 8, `integration-` 7, `p1-` 6, `synthese-` 4, `checkpoint-` 3, `decisions-`/`g1-`/`notices-`/`sauvegarde-` 2 chacun, reste en exemplaires uniques. La croissance récente est concentrée sur `qa-`, `plan-` et `*-prototype` : c'est là que l'index décroche.

## 6. Recommandation (hors zone de cette tâche)

Régénérer `INDEX.md` une fois la vague terminée (pas pendant : +26 documents en ~9 minutes) : ajouter les 26 orphelins (+ cet audit) aux sections suggérées au §4, marquer `synthese-integration.md` et `g1-processus-prototype.md` comme remplacés par leurs v2, et mettre à jour le total (81 indexés attendus à l'instantané, à recompter). Aucune suppression de doublon n'est justifiée : il n'y en a pas.

## Non vérifié

- Exactitude du contenu interne des documents (affirmations, chiffres métier) : seuls liens, totaux, lignes, H1, empreintes et similarité de surface ont été recompés.
- Classification exhaustive des 14 cibles `` `*.md` `` introuvables (échantillons vérifiés par contexte, pas les 14 une à une).
- Fichiers créés ou modifiés après 16:08:44 CET par les agents parallèles : non comptés — le total a déjà bougé une fois pendant cet audit.
- Ancres internes (`#section`) : aucune présente dans les liens Markdown du périmètre, rien à vérifier.
