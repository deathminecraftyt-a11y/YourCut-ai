# Index — docs/catalogue/ (YourCut)

- Instantané : **2026-12-21 16:00 CET** — **54 documents `.md`** indexés ci-dessous (+ ce fichier `INDEX.md` = 55).
- Périmètre : `docs/catalogue/*.md` uniquement (liens relatifs). Hors périmètre mais présents : `agents/`, `managers/`, `build_matrix.py`, `queue_manager.py`, `slices-150.json`.
- Avertissement : vague d'agents en cours pendant l'inventaire (51 fichiers au premier comptage, 53 à l'écriture) — recompter avant de citer ce total.
- Aucun autre document modifié par cet index ; aucun commit.
- Correction 2026-12-24 (cycle 29) : la ligne `MATRICE-1320.md` ci-dessous est à jour après régénération avec la réserve 44+8 en tête de matrice ; le reste de cet index reste l'instantané 2026-12-21 (54 documents), alors que `docs/catalogue/*.md` comptait 381 fichiers au recomptage du cycle 29 — régénération complète de l'INDEX toujours à faire, recompter avant de citer.

## 1. Catalogue et matrice (source) (2)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [catalogue-fonctionnalites-1320.md](catalogue-fonctionnalites-1320.md) | Catalogue des fonctionnalités des logiciels de montage vidéo | 1427 |
| [MATRICE-1320.md](MATRICE-1320.md) | Matrice de couverture YourCut — 1323 fonctionnalités | 1494 |

## 2. Synthèses et checkpoints (instantanés datés) (6)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [synthese-50agents.md](synthese-50agents.md) | Synthèse finale — catalogue YourCut 1320 (après l'agent 150) | 152 |
| [synthese-p0-p1.md](synthese-p0-p1.md) | Synthèse P0/P1 catalogue — livrés, branchés ou non, reste exact, ordre d'intégration | 269 |
| [synthese-integration.md](synthese-integration.md) | Synthèse intégration A–G — ordre global, dépendances, outils cible, bloquants | 281 |
| [checkpoint-50agents.md](checkpoint-50agents.md) | Checkpoint catalogue YourCut — rapports agents et matrice 1320 | 57 |
| [checkpoint-vague.md](checkpoint-vague.md) | Checkpoint vague catalogue — final (lecture seule) | 89 |
| [checkpoint-git.md](checkpoint-git.md) | Checkpoint git YourCut — 2026-12-21 15:52 CET (14:52 UTC) | 146 |

## 3. Décisions à trancher (Nlox) (2)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [decisions-nlox-v2.md](decisions-nlox-v2.md) | Décisions à trancher par Nlox — YourCut (v2) | 483 |
| [decisions-nlox.md](decisions-nlox.md) | Décisions à trancher par Nlox — YourCut | 287 |

## 4. P0 — contrats bloquants (8)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [p0-apercus-jobs.md](p0-apercus-jobs.md) | P0 — Aperçus image avant/après pour l'IA + jobs persistants | 95 |
| [p0-approbation-auth.md](p0-approbation-auth.md) | P0 — Approbations : lier l'identité à la session Quantum authentifiée | 166 |
| [p0-captions-voix.md](p0-captions-voix.md) | P0 — Captions burn-in + voix : runner bout en bout IA | 195 |
| [p0-consentement-voix.md](p0-consentement-voix.md) | P0 — Consentement vocal non authentifié (audit Notion) | 142 |
| [p0-deux-chemins-mcp.md](p0-deux-chemins-mcp.md) | P0 — Deux chemins MCP, garanties différentes : la CLI Craft contourne l'approbation | 241 |
| [p0-export-pipeline.md](p0-export-pipeline.md) | P0 — Pipeline export unique : preset → moteur → QA → MCP (+ FFmpeg installeur) | 191 |
| [p0-mlt-processus.md](p0-mlt-processus.md) | P0 — MLT : chemins de ressources non confinés + processus externes (env / plafonds) | 191 |
| [p0-templates.md](p0-templates.md) | P0 — Templates Quantum Effets non rendus : contrat de rendu | 114 |

## 5. P1 — contrats par domaine (6)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [p1-audio.md](p1-audio.md) | P1 audio — sidechain natif, restauration dialogue, transcription branchée | 166 |
| [p1-connexion.md](p1-connexion.md) | P1 connexion — révocation serveur, pont d'approbation, appairage QR | 141 |
| [p1-couleur.md](p1-couleur.md) | P1 — Couleur : ACES/OCIO, scopes, qualifier (contrat) | 131 |
| [p1-ia-media.md](p1-ia-media.md) | P1 — IA média : traduction captions, B-roll, fond IA, upscale | 105 |
| [p1-interface.md](p1-interface.md) | P1 Interface — thème clair Montage, FR actif, identité : plan de correction prouvé pixel | 157 |
| [p1-licence.md](p1-licence.md) | P1 — Licence / notices : inventaire par crate, THIRD-PARTY installeurs, metainfo honnête | 186 |

## 6. Intégration vagues A–G (7)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [integration-a.md](integration-a.md) | Intégration vague A — branchement IA : transitions, keyframes, texte, vitesse | 202 |
| [integration-b.md](integration-b.md) | Intégration vague B — Couleur : scopes vidéo, LUT, match (MCP YourCut) | 261 |
| [integration-c.md](integration-c.md) | Intégration vague C — Audio MCP : ducking, meters, restauration | 208 |
| [integration-d.md](integration-d.md) | Intégration vague D — effets 308, MCP, motion templates | 238 |
| [integration-e.md](integration-e.md) | Intégration vague E — Export / Publication / QA (plan, lecture seule) | 242 |
| [integration-f.md](integration-f.md) | Vague F — Plan d'intégration interface / connexion / native | 249 |
| [integration-g-securite.md](integration-g-securite.md) | Intégration G — Sécurité : ordre d'implémentation fichier par fichier | 435 |

## 7. QA du catalogue (7)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [qa-001-030.md](qa-001-030.md) | QA qualité catalogue YourCut — agents 1 à 30 | 113 |
| [qa-031-060.md](qa-031-060.md) | QA qualité catalogue YourCut — agents 31 à 60 (JSON, ids, statuts) | 113 |
| [qa-061-090.md](qa-061-090.md) | QA qualité catalogue YourCut — agents 61 à 90 | 165 |
| [qa-091-120.md](qa-091-120.md) | QA qualité catalogue YourCut — agents 91 à 120 | 133 |
| [qa-121-150.md](qa-121-150.md) | QA qualité catalogue YourCut — agents 121 à 150 | 98 |
| [qa-outils-91-150.md](qa-outils-91-150.md) | QA doublons et conflits de noms d'outils IA — catalogue YourCut, agents 91 à 150 | 240 |
| [qa-prouvees-ia.md](qa-prouvees-ia.md) | QA des 23 `disponible_prouvee_ia` — garder ou rétrograder | 98 |

## 8. Plans, prototypes, registre et CI (10)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [plan-build-matrix.md](plan-build-matrix.md) | Plan de durcissement — `docs/catalogue/build_matrix.py` | 262 |
| [plan-correction-statuts.md](plan-correction-statuts.md) | Plan de correction des statuts — 23 → 16 `disponible_prouvee_ia` | 266 |
| [plan-licence-suite.md](plan-licence-suite.md) | Plan licence suite P1 — actions coordinateur ordonnées | 399 |
| [plan-normalisation.md](plan-normalisation.md) | Plan de normalisation du catalogue YourCut — inventaire et migration sans perte | 300 |
| [plan-registre-outils.md](plan-registre-outils.md) | Plan du registre canonique des outils `yourcut.*` | 392 |
| [plan-tests-ci.md](plan-tests-ci.md) | Plan exact — normalisation imports/packages du catalogue + CI `unittest discover` | 279 |
| [registre-outils-prototype.md](registre-outils-prototype.md) | Prototype du registre canonique des outils — validation pure des noms | 85 |
| [validateur-matrice.md](validateur-matrice.md) | Validateur catalogue fail-closed — prototype | 98 |
| [ci-gate-prototype.md](ci-gate-prototype.md) | Prototype garde CI catalogue — comptages AST, plancher 1300 | 122 |
| [renommage-rapports.md](renommage-rapports.md) | Renommage des rapports catalogue — prototype dry-run | 115 |

## 9. Sécurité — baseline (1)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [g0-baseline.md](g0-baseline.md) | G0 — Baseline sécurité (re-vérification avant correctifs) | 244 |

## 10. Licence et attribution (1)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [attribution-craft-libs.md](attribution-craft-libs.md) | ATTRIBUTION.md craft-libs — 3 révisions épinglées, hashes différents | 131 |

## 11. Sauvegarde et restauration (3)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [manifest-sauvegarde.md](manifest-sauvegarde.md) | Manifeste de sauvegarde vérifiable — catalogue YourCut | 136 |
| [sauvegarde-archive.md](sauvegarde-archive.md) | Sauvegarde locale du catalogue YourCut — archive tar.gz | 83 |
| [sauvegarde-restauration.md](sauvegarde-restauration.md) | Test de restauration — archive catalogue YourCut | 88 |

## 12. Arrivés pendant l'inventaire (à classer) (1)

| Document | Titre (H1) | Lignes |
|---|---|---:|
| [g1-processus-prototype.md](g1-processus-prototype.md) | G1 — Prototype validation processus (logique pure) | 182 |

## Doublons et documents périmés / à ne pas utiliser tels quels

- **Aucun doublon exact** : les 54 fichiers ont des empreintes SHA-256 toutes différentes (vérifié à l'instantané).
- **[decisions-nlox.md](decisions-nlox.md) (v1) — remplacé** : [decisions-nlox-v2.md](decisions-nlox-v2.md) déclare ligne 3 « Remplace `decisions-nlox.md` (v1) ». Garder la v1 comme historique, trancher sur la v2.
- **Chevauchements QA (pas des doublons)** : [qa-091-120.md](qa-091-120.md) + [qa-121-150.md](qa-121-150.md) contrôlent JSON/ids/statuts, tandis que [qa-outils-91-150.md](qa-outils-91-150.md) contrôle les noms d'outils `ai_tool` sur la même tranche 91–150.
- **Noms trompeurs** : [synthese-50agents.md](synthese-50agents.md) et [checkpoint-50agents.md](checkpoint-50agents.md) couvrent en fait les 150 agents (titre/contenu), pas 50.
- **Instantanés périmés dès la vague suivante** : checkpoints et synthèses (§2) figent des comptages — ex. [checkpoint-vague.md](checkpoint-vague.md) annonce « 48 avant ce checkpoint » alors que l'inventaire en compte 54. Même remarque pour `managers/queue.json`, signalé périmé par [synthese-50agents.md](synthese-50agents.md) et [plan-normalisation.md](plan-normalisation.md).
- **Plans vs prototypes (complémentaires, pas doublons)** : [plan-registre-outils.md](plan-registre-outils.md) ↔ [registre-outils-prototype.md](registre-outils-prototype.md) ; [plan-build-matrix.md](plan-build-matrix.md) ↔ [validateur-matrice.md](validateur-matrice.md) ↔ [ci-gate-prototype.md](ci-gate-prototype.md) ↔ [renommage-rapports.md](renommage-rapports.md).
- **Licence éclatée en 3 endroits** : [p1-licence.md](p1-licence.md) (§5), [plan-licence-suite.md](plan-licence-suite.md) (§8, suite ordonnée) et [attribution-craft-libs.md](attribution-craft-libs.md) (§10) — lire les trois ensemble.
- **Sécurité éclatée** : [g0-baseline.md](g0-baseline.md) (§9), [integration-g-securite.md](integration-g-securite.md) (§6) et les P0 approbation/deux-chemins/MLT/consentement (§4).

## Non vérifié

- Contenu de chaque document non relu intégralement : classement d'après nom de fichier + titre H1 ; exactitude des affirmations internes non revérifiée.
- Fichiers créés après l'instantané par les agents parallèles : non indexés — recompter `docs/catalogue/*.md` avant usage.
