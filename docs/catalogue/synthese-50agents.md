# Synthèse finale — catalogue YourCut 1320 (après l'agent 150)

Snapshot : 2026-12-21 ~15:48 CET. Sources recomptées en lecture seule :
`docs/catalogue/agents/agent-*.json`, `docs/catalogue/slices-150.json`,
`docs/catalogue/MATRICE-1320.md` et la logique de
`docs/catalogue/build_matrix.py` (non ré-exécuté : il réécrirait la matrice,
hors zone exclusive de cette synthèse ; le recomptage indépendant donne
exactement les mêmes totaux que la matrice en place). Aucun commit.

Note de nom : le fichier garde le nom demandé `synthese-50agents.md`, mais
le catalogue a été traité par **150 agents**, pas 50.

## 1. Rapports d'agents : 150/150, aucun manquant

| Contrôle | Résultat exact |
|---|---|
| Fichiers `agents/agent-*.json` | **150** |
| Numéros d'agents couverts | 1 à 150, **0 manquant, 0 doublon** |
| Tranches `slices-150.json` | 150 tranches, agents 1 à 150 |
| Fonctionnalités attendues (slices) | **1320** (ids 1 à 1320, aucun trou) |
| Taille des tranches | 120 agents × 9 + 30 agents × 8 = 1320 |
| Entrées dans les rapports | **1320 ids uniques** |
| Ids de fonctionnalités manquants | **0** |
| Ids en double entre rapports | **0** |
| Ids hors catalogue | **0** |
| Fichiers JSON invalides | **0** |
| Écart taille rapport vs tranche assignée | **0** (chaque rapport couvre exactement sa tranche) |
| Id attribué au mauvais agent (vs slices) | **0** |
| Champs vides (`status`, `evidence`, `ai_tool`, `next_action`) | **0** sur 1320 × 4 |

Anomalie de nommage sans perte : 20 rapports ne sont pas paddés sur
3 chiffres (agents 18, 22, 43, 44, 45, 51, 55, 63, 86, 87, 88, 89, 90,
91, 92, 93, 95, 97, 98, 99 ; ex. `agent-18.json` au lieu de
`agent-018.json`). `build_matrix.py` les lit quand même (glob `agent-*.json`),
donc aucun impact sur la matrice ; à renommer un jour pour l'hygiène,
hors zone ici.

`docs/catalogue/managers/queue.json` est **périmé** : il liste encore des
agents « missing_reassigned_next » (ex. 18, 22, 43-45…) alors que leurs
rapports sont présents et valides. Ne pas s'y fier pour l'état final.

## 2. Totaux par statut (matrice = recomptage, concordants)

`MATRICE-1320.md` : 1320 lignes de données, SHA256 source
`da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc`
(identique au SHA recalculé de `catalogue-fonctionnalites-1320.md`).

| Statut | Nombre | Part |
|---|---:|---:|
| `codee_non_prouvee` | **850** | 64,39 % |
| `a_creer` | **316** | 23,94 % |
| `moteur_separe` | **79** | 5,98 % |
| `materiel_cloud_licence` | **52** | 3,94 % |
| `disponible_prouvee_ia` | **23** | 1,74 % |
| `en_attente_agent` | **0** | 0 % |
| **Total** | **1320** | 100 % |

Lecture honnête : le catalogue est **entièrement classifié** (0 en
attente), mais seulement **23 fonctionnalités (1,74 %)** sont déclarées
disponibles et prouvées pour l'IA. **1166 (88,3 %)** sont codées non
prouvées ou à créer. Les 131 autres (79 + 52) dépendent d'un moteur
séparé ou de matériel/cloud/licence. « Classifié » ne veut donc pas dire
« livré » : la preuve bout en bout (branchement MCP final, QA réelle,
appareil réel) reste le chantier principal, conformément à la règle
« MCP en toute dernière étape ».

Les 23 `disponible_prouvee_ia` : ids 1, 2, 11, 25, 31, 35, 73, 74, 88,
116, 121, 135, 136, 137, 138, 139, 528, 553, 585, 771, 772, 773, 819.

## 3. Détail par domaine (30 domaines)

| Domaine | Total | prouvée IA | codée non prouvée | à créer | moteur séparé | matériel/cloud/licence |
|---|---:|---:|---:|---:|---:|---:|
| 1. Gestion des projets et espace de travail | 40 | 6 | 26 | 7 | 0 | 1 |
| 2. Importation et gestion des médias | 75 | 3 | 46 | 12 | 11 | 3 |
| 3. Montage vidéo et timeline | 85 | 7 | 68 | 10 | 0 | 0 |
| 4. Transformation et manipulation de l'image | 33 | 0 | 29 | 4 | 0 | 0 |
| 5. Effets visuels et filtres | 60 | 0 | 46 | 11 | 2 | 1 |
| 6. Masques, incrustation et composition | 42 | 0 | 32 | 3 | 5 | 2 |
| 7. Animation et motion design | 49 | 0 | 42 | 5 | 2 | 0 |
| 8. Titres, textes et typographie | 41 | 0 | 28 | 12 | 1 | 0 |
| 9. Étalonnage et correction colorimétrique | 55 | 0 | 47 | 6 | 0 | 2 |
| 10. Montage et traitement audio | 76 | 2 | 53 | 13 | 5 | 3 |
| 11. Sous-titres, transcription et traduction | 36 | 1 | 22 | 8 | 5 | 0 |
| 12. Intelligence artificielle intégrée | 76 | 0 | 32 | 20 | 16 | 8 |
| 13. Effets de caméra et traitement cinématographique | 32 | 0 | 19 | 12 | 1 | 0 |
| 14. Génération graphique et ressources créatives | 35 | 0 | 16 | 17 | 0 | 2 |
| 15. Création 3D et effets avancés | 35 | 0 | 15 | 9 | 10 | 1 |
| 16. Formats vidéo et compatibilité | 60 | 4 | 43 | 9 | 3 | 1 |
| 17. Exportation et rendu | 60 | 0 | 46 | 8 | 4 | 2 |
| 18. Publication et réseaux sociaux | 40 | 0 | 29 | 7 | 2 | 2 |
| 19. Collaboration et travail en équipe | 40 | 0 | 34 | 1 | 0 | 5 |
| 20. Performance et optimisation | 30 | 0 | 16 | 9 | 0 | 5 |
| 21. Automatisation et scripting | 25 | 0 | 14 | 3 | 7 | 1 |
| 22. Interface et ergonomie | 30 | 0 | 19 | 10 | 0 | 1 |
| 23. Sécurité et protection des données | 25 | 0 | 15 | 8 | 0 | 2 |
| 24. Accessibilité et compatibilité matérielle | 30 | 0 | 21 | 9 | 0 | 0 |
| 25. Professionnel cinéma/TV/broadcast | 60 | 0 | 24 | 30 | 2 | 4 |
| 26. Vidéo immersive, 360° et VR | 25 | 0 | 0 | 25 | 0 | 0 |
| 27. Gestion avancée des médias et archivage | 30 | 0 | 15 | 15 | 0 | 0 |
| 28. Gestion de la qualité et contrôle automatique | 33 | 0 | 30 | 3 | 0 | 0 |
| 29. Outils de productivité pour les créateurs | 32 | 0 | 13 | 19 | 0 | 0 |
| 30. Fonctionnalités avancées de l'écosystème | 30 | 0 | 10 | 11 | 3 | 6 |
| **Total** | **1320** | **23** | **850** | **316** | **79** | **52** |

Points chauds `a_creer` : domaine 26 (25/25, rien de codé), domaine 25
(30/60), domaine 12 IA intégrée (20/76, plus 16 moteur séparé et
8 matériel/cloud/licence = domaine le plus dépendant de l'extérieur),
domaine 29 (19/32), domaine 14 (17/35), domaine 27 (15/30).

## 4. P0 restants : 6 chantiers, contrats testés, aucun branché

Au snapshot, 6 documents `docs/catalogue/p0-*.md`. Point commun, à ne
pas maquiller : chacun livre un **contrat en logique pure + tests**
(dans `yourcut/catalogue/p0_*/`), et **aucun n'est branché** dans les
zones actives (`yourcut/mcp/`, `yourcut/export/`, `engines/`,
`packaging/`…). Ce sont des P0 *préparés*, pas des P0 *fermés*.

| P0 | Document | Tests annoncés | Reste à faire (résumé du doc) |
|---|---|---:|---|
| Aperçus avant/après + jobs persistants | `p0-apercus-jobs.md` | 19 | Brancher rendu réel avant/après, émission de blocs image MCP, remplacer le JobManager mémoire par le store ; persister l'anti-rejeu ; rétention/purge ; preuve avec vrai client MCP vision |
| Approbation liée à la session Quantum | `p0-approbation-auth.md` | 16 | Assertion signée Ed25519/JWKS à la place des `approver_id` déclaratifs ; émission côté serveur Quantum + step-up ; brancher le vérificateur dans `agent_loop` (chemin réel aujourd'hui mort en `approval_unverified`) ; magasin `jti` durable ; révocation signée |
| Captions burn-in + voix bout en bout | `p0-captions-voix.md` | 26 | Brancher les moteurs réels (faster-whisper, Kokoro/Pocket, FFmpeg) derrière le contrat ; vérification signature consentement à l'étape `consent_gate` ; QA visuelle/audio sur médias réels |
| Pipeline export unique + FFmpeg installeur | `p0-export-pipeline.md` | 15 | Aucune des 7 routes n'est « ready » : aligner fps séquence, débit vs CRF, presets TikTok/Reels/ProRes/aperçu manquants, 6 presets QA manquants, brancher `render_create` MCP, embarquer FFmpeg épinglé (licences) dans l'installeur ; critère de sortie = 7 routes ready + 1 export réel QA par route |
| Templates Quantum Effets non rendus | `p0-templates.md` | 22 méthodes de test comptées dans le fichier (nombre non annoncé dans le doc) | Aucun rendu réel : traduire les 6 JSON en compositions Effets, rendre les 3 formats, frames QA mesurées ; catégories absentes (stat, étapes, avant/après, carte, karaoké, hook Shorts) inchangées |
| MLT : chemins + processus externes | `p0-mlt-processus.md` | 35 | 4 écarts P0 dans `engines/` : `melt` hors lanceur borné (sortie non plafonnée, pas de kill de groupe), timeout `NaN` qui désactive les plafonds, plafonds vérifiés après `communicate()`, chemins au lieu d'`asset_id` ; preuve avec vrai binaire `melt` et Windows/macOS réels |

Total tests P0 : 19 + 16 + 26 + 15 + 35 = **111 annoncés verts** dans
leurs documents, + 22 méthodes comptées pour les templates. Ces tests
sont de la logique pure : ils ne prouvent ni rendu, ni encodage, ni
synthèse, ni session authentifiée réelle.

Ordre de fermeture suggéré par les dépendances des documents eux-mêmes :
approbation-auth et MLT/processus d'abord (sécurité, ils conditionnent
tout branchement MCP), puis export-pipeline (critère de sortie chiffré :
7 routes), aperçus/jobs (l'IA doit voir avant d'approuver),
captions/voix et templates (rendus réels + QA œil/appareil). Exposition
MCP de chaque chantier en dernier, jamais un deuxième MCP.

## 5. Manquants et non-vérifié (explicite)

- **Manquants catalogue : aucun.** 150/150 rapports, 1320/1320 ids,
  0 invalide, 0 doublon, matrice concordante au recomptage.
- **Non vérifié par cette synthèse** : la véracité des statuts déclarés
  par chaque agent (recomptage ≠ ré-audit des preuves), l'exécution des
  tests cités dans les rapports et les P0, l'état du code des zones
  actives qui bouge en parallèle (des documents `p1-*.md` arrivaient
  encore au moment du snapshot ; ils sont hors périmètre P0/catalogue).
- `managers/queue.json` périmé (voir §1) et 20 noms de rapports non
  paddés : hygiène à corriger par le coordinateur, sans perte de données.
- Aucun commit fait par cette synthèse ; seul fichier écrit :
  `docs/catalogue/synthese-50agents.md`.
