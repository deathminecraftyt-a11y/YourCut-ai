# Plan gel / archivage des prototypes non canoniques — YourCut AI by Quantum

- Date : **2026-12-21 16:54 CET**. Statut : **proposition, rien n'est exécuté**.
- Source : `docs/catalogue/cartographie-prototypes-integration.md` (271 lignes,
  instantané 16:52–16:53 CET). Ce plan en est la suite opérationnelle demandée ;
  il ne doit engendrer **aucun** `qa-plan-*`, `plan-corrections-*`, `synthese-*`
  ni `checkpoint-*` (règle anti-boucle de la cartographie §2.5 et §5.1).
- Périmètre de cette tâche : **ce seul fichier**. Aucun prototype déplacé,
  renommé, marqué ou supprimé ; aucun commit, push ni déploiement MCP.
- Principe directeur : **geler en place d'abord, archiver physiquement
  seulement si une gêne mesurée le justifie, ne jamais supprimer** sans
  décision explicite de Nlox (cartographie §2.4).

## 1. Mesures fraîches (16:54 CET, lecture seule, arbre en mouvement)

| Mesure | Cartographie 16:53 | Ici 16:54 CET |
|---|---:|---:|
| Dossiers prototypes `yourcut/catalogue/` (1er niveau) | 365 | **368** |
| Fichiers `.py` sous `yourcut/catalogue/` | 1 224 | **1 261** |
| Fichiers `test_*.py` sous `yourcut/catalogue/` | 362 | **370** |
| `.md` au 1er niveau de `docs/catalogue/` | 329 | **338** |
| Imports `yourcut.catalogue` hors `yourcut/catalogue/` | 0 | **0** |
| Dernier commit | `1709a71` | `1709a71` (inchangé) |
| Fichiers `git status --porcelain` | 266 | 266 |

Dérive confirmée : +3 dossiers, +37 `.py`, +9 `.md` en ~1 minute. **Tout
compteur de ce plan est périmé dès sa lecture** : le manifeste (§5) doit être
généré par script au moment du gel, jamais recopié d'un document.
Aucun dossier d'archive n'existe encore (`docs/archive*`, `archive*`,
`yourcut/catalogue/_archive*` : absents au 16:54 CET).

Fait décisif inchangé : **0 import** des prototypes par le code réel. Geler un
prototype ne casse donc aucun appelant produit connu ; le seul risque de
rupture est interne (collecte de tests, liens documentaires, imports entre
prototypes — non mesurés ici, voir §9).

## 2. Définitions (quatre statuts, pas plus)

| Statut | Sens | Effet |
|---|---|---|
| **Canonique** | Prototype retenu pour intégration dans un module réel existant | Seul à recevoir du travail ; sortie = import réel + test bout en bout |
| **Gelé** | Non canonique, conservé **en place**, ne pas étendre | Sorti des plans/QA futurs ; réactivation possible par simple changement de statut au manifeste |
| **Archivé** | Gelé **et** déplacé hors du chemin actif, après validation (§6) | N'existe qu'après la phase 3 ; jamais un préalable au gel |
| **Réservoir** | Matière première à puiser, pas un module (`agent_001`…`agent_150`) | Gelé en bloc ; extraction ponctuelle vers un canonique, sans réveiller le dossier |

« Absorbé » n'est pas un statut : c'est une raison de gel (la fonction vit
désormais dans le canonique ou le module cible). « Supprimé » n'existe pas
dans ce plan.

## 3. Critères de classement (arbre de décision, dans l'ordre)

Appliquer à chaque dossier `yourcut/catalogue/*` et, symétriquement, à chaque
document `docs/catalogue/*.md` :

1. **Importé par le code réel ?** (grep `yourcut.catalogue` hors catalogue)
   Oui → canonique de fait, hors gel. *Aujourd'hui : aucun.*
2. **Doublon de version ?** Une `*_v2`/`*_v3` de même base existe → la plus
   récente est canonique candidate, l'ancienne est gelée.
   **Exception bloquante** : si la v1 est plus grosse que la v2
   (`normalisation_imports` 1 431 > 1 040 lignes, `registre_outils`
   1 038 > 999, cartographie §3), le gel de la v1 exige un **diff de contenu**
   prouvant que rien d'utile n'est perdu, ou le portage préalable du surplus.
3. **Recoupe un module réel existant ?** (`yourcut/mcp/approve.py`,
   `core/journal.py`, `core/idempotence.py`, `core/catalog.py`, `qa/`,
   `export/`, `connexion/`, `captions/`, `engines/silences/`…)
   → intégration par **fusion** dans ce module ; le prototype devient gelé
   « absorbé » une fois la fusion prouvée, jamais un module parallèle.
4. **Variante d'une fonction déjà couverte par un canonique ?**
   (policy/scopes/resolver/verifier, notices ×3, queue ×3, cloture ×3,
   publish ×3, loudness ×3…) → gelé, devient section/étape du canonique.
5. **Spéculatif sans appelant ni moteur ?** Génération média sans moteur ni
   licence choisis, analyse sans consommateur, garde-fous sans surface
   d'appel → gelé « en attente de moteur/appelant », pas étendu.
6. **`agent_NNN` ou rapport par agent ?** → réservoir, gelé en bloc.
7. **Document de méta-revue ?** (`plan-corrections-*`, `qa-plan-*`,
   `synthese-*`, `checkpoint-*`, anciennes versions `*-prototype.md` doublées
   d'un `*-v2.md`, `decisions-nlox.md`/`-v2`, `synthese-integration.md`/`-v2`)
   → gelé documentaire : seule la dernière version reste lisible/référencée.
8. **Aucun des cas ci-dessus et fonction unique non couverte** → canonique
   candidate, à confirmer par famille (§4) avant tout travail.

Raisons de gel normalisées (champ `raison` du manifeste) :
`doublon-version`, `absorbe-canonique`, `absorbe-module-reel`, `variante`,
`speculatif-sans-moteur`, `reservoir-agent`, `meta-revue`,
`outillage-matrice` (a servi à produire la matrice 1320 figée),
`cosmetique-avant-socle` (QC cosmétique avant le socle commun `qa/`).

## 4. Classement initial par famille (repris de la cartographie §4)

À confirmer ligne à ligne dans le manifeste ; ce tableau ne gèle rien par
lui-même.

| Famille | Canonique(s) | À geler (exemples, non exhaustif) |
|---|---|---|
| Sécurité / approbation | `approval_verifier_v2` (+ `approval_policy`, `approval_scopes` en données), `jti_store_v2` | `approval_verifier` v1, `approval_chain_sim`, `approval_cas_sim`, `approval_resolver_sim`, `agent_loop_approval_sim`, `p0_approbation`, `jti_store` v1 ; spéculatifs : `ed25519_core_sim`, `crypto_copies_gate_sim`, `claim_send_sim`, `gel_reservation_sim`, `plan_expire_sim` |
| Catalogue / normalisation | `ai_tool_mapping_v2` + `ai_tool_golden96`, `spec_normalizer_v2`, `effect_catalogue_v2` | Toutes les v1 du §3 cartographie, `matrix_builder_v2`, `resolution_matrice(_v2)`, `validateur_matrice(_v2)` (outillage matrice), `renommage_rapports`, `statuts_correction_sim`, `ai_tool_migration_sim`, `spec_migration_sim`, `animation_alias_sim` |
| Média / QC | Aucun des 24 `*_qc_sim` seul : socle commun futur dans `yourcut/qa/`, règles portées par lots (priorité `container_qc`, `av_sync_qc`, `black_freeze_qc`, `loudness_dynamics_qc`) | QC cosmétiques avant socle (`text_density`, `effect_density`, `loop_seam`, `thumbnail_qc`…), 4 `color_*_sim` comme modules séparés, `logo/text/object_detect` (moteur séparé probable) |
| Audio | `audio_analyze_sim` + `loudness_dynamics_qc_sim`, `silence_cut_sim`/`scenes_silences_sim`, `voice_consent_v3_sim` devant `voix_tts_sim` | `qa_loudness_sim` (doublon), `audio_event_sim`, `audio_automation_sim`, `music_structure_sim`, `p0_voix`/`p1_audio` comme modules |
| IA génération | `transcription_contract_sim`, `captions_burnin/translate`, `auto_edit_plan_sim` (absorbe `broll_plan`, `storyboard`, `pacing_analysis`, `highlights`) | `image/video/music/sfx/broll_generate_sim` comme modules séparés, `emotion_analyze`, `hook_analysis`, `script_redundancy`, `video_summary`, `miniature` |
| Packaging / release | `ci_gate_v2`, `notices_collecteur` seul, `jobs_idempotence_v2` → `core/idempotence.py`, `export_route_sim` + `batch_export_sim` → `export/`, `windows_staging_sim` seul | `ci_gate` v1, `g1_processus` v1, `notices_bundle(_gate)`, `queue_alignement`, `queue_manager_wrapper`, `jobs_peek`, `cloture_*`, `sequence_cloture`, `sauvegarde_partition`, `integration_gate`, `ui_only_gate`, `theme_clair_gate`, `accessibilite_gate` comme modules, `p0_*/p1_*` absorbés |
| Connexion | `jti_store_v2` + `connexion_revocation_sim` → `connexion/` (local seulement, MCP en dernière étape, décision Nlox) | `jti_store` v1, `jti_burned_status`, `claim_send_sim`, `scopes_toolslist_sim`, `p0_mcp`, `p1_connexion` comme modules |
| Réservoir | — | `agent_001`…`agent_150` en bloc, `docs/catalogue/agents/` (150 JSON), `qa-0xx-0xx.md` par tranches |
| Documents | Dernière version de chaque série (`decisions-nlox-v3.md`, `synthese-integration-v3.md`, `*-v2.md`…) | Versions antérieures et méta-revues (§3 critère 7) ; `INDEX.md` périmé (54 annoncés vs 338 mesurés) : régénérer par script ou geler, ne pas maintenir à la main |

Ne jamais geler par erreur : les canoniques ci-dessus, `ai_tool_golden96`
(jeu de référence), `voice_consent_v3_sim` (garde-fou), les notices/licences
Craft et tout fichier de licence, la matrice 1320 et le catalogue 150/150.

## 5. Manifeste (la pièce centrale — à générer, pas à écrire à la main)

Le gel est **déclaratif** : un seul manifeste fait foi, on ne touche pas aux
368 dossiers pour les marquer un par un (un `README` par dossier = 368
fichiers de plus et une nouvelle boucle).

- Emplacement proposé (à créer lors de l'exécution, **pas dans cette tâche**) :
  `docs/catalogue/manifeste-gel-prototypes.json`, généré par un script
  d'inventaire versionné, régénérable à l'identique (tri stable, pas de
  date dans les lignes inchangées pour éviter le bruit de diff).
- Un enregistrement par dossier prototype **et** par document gelé.
  Couverture exigée : 100 % des dossiers classés, aucun « inconnu ».

```json
{
  "chemin": "yourcut/catalogue/approval_verifier",
  "type": "prototype",
  "famille": "securite-approbation",
  "statut": "gele",
  "raison": "doublon-version",
  "remplace_par": "yourcut/catalogue/approval_verifier_v2",
  "cible_integration": "yourcut/mcp/approve.py",
  "diff_requis_avant_gel": false,
  "fichiers": 4,
  "lignes_py": 365,
  "sha256_arbre": "<hash des chemins+contenus, calculé à la génération>",
  "date_gel": "2026-12-21",
  "decision": "<référence : cartographie §4.1 / validation Nlox>",
  "rollback": "statut -> canonique-candidat (aucun déplacement à défaire)"
}
```

Champs obligatoires : `chemin`, `type` (`prototype`|`document`), `famille`,
`statut` (`canonique`|`gele`|`archive`|`reservoir`), `raison`,
`remplace_par` (ou `null`), `cible_integration` (ou `null`),
`diff_requis_avant_gel`, `fichiers`, `lignes_py`, `sha256_arbre`,
`date_gel`, `decision`, `rollback`. Le `sha256_arbre` sert de preuve
d'identité avant/après tout déplacement éventuel et détecte toute
modification d'un prototype gelé (un gelé qui change = alerte, pas un drame).

Exemples de lignes attendues pour les 11 paires v1/v2 (cartographie §3) :
9 gels `doublon-version` directs (`ai_tool_mapping`, `approval_verifier`,
`ci_gate`, `effect_catalogue`, `g1_processus`, `jti_store`,
`resolution_matrice`, `spec_normalizer`, `validateur_matrice`) et
**2 gels conditionnels** `diff_requis_avant_gel: true`
(`normalisation_imports`, `registre_outils`) — tant que le diff n'est pas
fait et consigné, ces deux v1 restent `canonique-candidat`, pas gelées.

## 6. Phases d'exécution (futures, chacune sur validation explicite)

### Phase 0 — Gel déclaratif (aucun déplacement, réversible en une ligne)
1. Générer le manifeste par script sur un instantané figé (noter heure,
   compteurs, `HEAD`).
2. Classer chaque ligne selon §3–§4 ; les 2 diffs conditionnels d'abord.
3. Faire valider le manifeste (coordinateur, puis Nlox pour le principe).
4. À partir de là : aucun nouveau prototype dans une famille gelée, aucun
   nouveau document de méta-revue ; tout travail va au canonique ou au
   module cible. Preuve : manifeste commité (commit futur, hors cette
   tâche) + compteur « dossiers non classés = 0 ».

### Phase 1 — Intégration des canoniques (le vrai but du gel)
Ordre de la cartographie §5 : approbation (`approval_verifier_v2` →
`mcp/agent_loop.py`), socle QC `qa/`, mapping outils → `core/catalog.py`,
packaging (`ci_gate_v2`, notices), connexion locale, captions.
Chaque intégration prouvée (import réel + test bout en bout) fait passer le
prototype source en gelé `absorbe-module-reel` au manifeste. Le compteur
« imports `yourcut.catalogue` hors catalogue » passe de 0 à ≥ 1, ou le code
est absorbé : dans les deux cas le prototype cesse d'être un chantier.

### Phase 2 — Marquage léger (optionnel, seulement si confusion constatée)
Un pointeur unique depuis `docs/catalogue/INDEX.md` régénéré vers le
manifeste. Pas de bandeau dans chaque fichier, pas de renommage en
`_gele_*` (casserait les imports internes et l'historique pour zéro gain).

### Phase 3 — Archivage physique (optionnel, décision Nlox requise)
Seulement si une gêne est **mesurée** (collecte de tests trop lente,
recherche polluée, taille du dépôt) — pas par esthétique.
Préconditions cumulatives :
- arbre git propre ou checkpoint commité (aujourd'hui 266 fichiers en
  attente : **déplacer quoi que ce soit maintenant rendrait le rollback
  ambigu**, voir §7) ;
- manifeste phase 0 validé et à jour, `sha256_arbre` calculés ;
- grep des références internes (imports entre prototypes, liens `.md`,
  chemins en dur dans scripts/CI) pour chaque lot déplacé ;
- destination proposée : `archive/prototypes-catalogue/<famille>/<nom>/`
  à la racine du dépôt, **hors package importable** (pour que la collecte
  de tests et les imports cessent de les voir), documents vers
  `archive/docs-catalogue/` ; licences et notices suivent leurs fichiers ;
- déplacement par **lots d'une famille**, `git mv` (historique préservé),
  un commit par lot, jamais mélangé à du code produit ;
- après chaque lot : vérification `sha256_arbre` identique, grep de
  références cassées = 0, collecte de tests du reste du dépôt inchangée
  hors prototypes archivés, manifeste mis à jour (`statut: archive`,
  nouveau `chemin`, ancien chemin conservé dans `chemin_origine`).

### Phase 4 — Suppression
**Hors plan.** Ne s'envisage, famille par famille, qu'après archivage,
intégration prouvée du canonique et décision explicite de Nlox. Le
réservoir `agent_NNN` et les documents de méta-revue sont les seuls
candidats plausibles à terme ; les prototypes gelés restent la trace des
choix écartés.

## 7. Rollback

| Situation | Retour arrière | Preuve du retour |
|---|---|---|
| Gel déclaratif (phase 0–2) | Changer `statut` au manifeste (`gele` → `canonique-candidat`) ; rien d'autre à défaire puisque rien n'a bougé | Diff du manifeste limité à la ligne concernée |
| Canonique intégré décevant | Dégeler la v1/variante (`decision` consignée), reprendre l'intégration depuis elle ; le code déjà fusionné reste, on ne « désintègre » pas à l'aveugle | Test bout en bout du chemin repris |
| Déplacement non commité (phase 3 en cours) | `git mv` inverse du lot, ou `git restore` des chemins du lot — jamais `git reset --hard` global (266 fichiers étrangers au lot pourraient être perdus) | `git status` du lot vide, `sha256_arbre` inchangé |
| Déplacement commité | `git revert <commit-du-lot>` (un commit par lot = un revert propre), puis manifeste remis à `gele` | Revert commité, références grep = 0 cassée, collecte de tests revenue à l'état d'avant lot |
| Manifeste faux (mauvais classement) | Corriger la ligne + `decision` ; si un déplacement en a découlé, traiter comme ci-dessus | Ligne corrigée, raison du reclassement consignée |

Règle d'or : **tant que l'arbre n'est pas propre, on ne déplace rien** — le
rollback ci-dessus suppose qu'on sait distinguer les fichiers du lot de tout
le reste.

## 8. Critères de sortie et preuves (evidence-based)

Le gel est « fait » quand, sur un instantané daté :
- manifeste généré couvrant 100 % des dossiers/documents, 0 non classé,
  les 2 diffs conditionnels tranchés et consignés ;
- aucun nouveau dossier prototype ni document de méta-revue créé après la
  date de gel (vérifiable par `git log --diff-filter=A` sur les chemins) ;
- chaque famille a exactement un canonique par fonction (§4) ;
- les intégrations phase 1 avancent avec preuves (import réel, test bout en
  bout), pas avec de nouveaux prototypes.
L'archivage physique, s'il a lieu, est « fait » lot par lot avec :
`sha256_arbre` avant = après, 0 référence cassée, collecte de tests
comparée avant/après, manifeste à jour, commit du lot identifiable pour
revert. Aucun de ces points n'est rempli par le présent document : c'est un
plan, pas une exécution.

## 9. Passe critique (critic-loop) — failles et limites assumées

- **Arbre en mouvement** : +3 dossiers pendant la rédaction de la source,
  compteurs déjà faux ; 266 fichiers non commités. Tout classement figé
  sans génération scriptée au moment du gel serait faux. → Manifeste
  généré, jamais recopié (§5) ; phase 3 bloquée tant que l'arbre n'est pas
  propre (§6–§7).
- **Classification par noms** (héritée de la cartographie) : deux prototypes
  de noms différents peuvent dupliquer la même logique, un `_v2` peut ne
  pas couvrir sa v1. Seuls 2 cas sont signalés par la taille ; d'autres
  peuvent exister sans signal. → Le diff conditionnel devrait être étendu
  par échantillon aux 9 autres paires avant gel définitif, et le gel reste
  réversible (§7) précisément pour absorber ces erreurs.
- **Imports internes non mesurés** : seul l'import depuis le code réel est
  prouvé nul ; les imports prototype → prototype et les chemins en dur
  (scripts, CI, docs) ne le sont pas. Un déplacement phase 3 sans ce grep
  casserait la collecte de tests silencieusement. → Précondition explicite
  phase 3.
- **Le gel déclaratif peut être ignoré** : sans garde-fou, de nouveaux
  agents continueront de créer des `_sim`. Mitigation proposée (future,
  hors tâche) : contrôle CI simple refusant tout nouveau dossier sous
  `yourcut/catalogue/` absent du manifeste — à valider, car il peut gêner
  le travail parallèle en cours.
- **Risque de boucle documentaire** : ce plan est lui-même un `plan-*.md`
  de plus (338 `.md` mesurés). Il n'a de valeur que s'il est le dernier de
  sa lignée : pas de QA de ce plan, pas de plan de corrections ; les
  désaccords se règlent en corrigeant le manifeste.
- **« Canonique » ≠ prouvé** : aucun test exécuté ici ni dans la source ;
  les tailles en lignes sont un indice d'itération, pas une preuve de
  qualité. Un canonique peut échouer à l'intégration — d'où le dégel
  prévu au rollback plutôt qu'une suppression.
- **Familles qui se recouvrent** : les comptes par famille ne s'additionnent
  pas ; le manifeste tranche par une famille principale par ligne.
- Non vérifié : contenu des prototypes, tests, imports internes, liens
  documentaires, taille disque, comportement de la collecte pytest,
  avis de Nlox sur gel-en-place vs archivage physique.

## 10. Décisions à valider (coordinateur / Nlox)

1. Principe : gel en place déclaratif (phase 0) dès maintenant ?
2. Archivage physique (phase 3) : jamais, plus tard si gêne mesurée, ou
   objectif assumé ? Destination `archive/` à la racine acceptée ?
3. Sort du réservoir `agent_001`…`agent_150` et des 150 JSON
   `docs/catalogue/agents/` : gel en bloc confirmé ?
4. Garde-fou CI anti-nouveau-prototype (§9) : oui/non, et à partir de quand ?
5. Les 2 diffs conditionnels (`normalisation_imports`, `registre_outils`) :
   qui les fait, avant ou pendant la génération du manifeste ?
