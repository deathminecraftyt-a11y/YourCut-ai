# Plan de correction des statuts — 23 → 16 `disponible_prouvee_ia`

Date : 2026-12-21 (~16:00 CET). Source : `docs/catalogue/qa-prouvees-ia.md`
(QA adversariale des 23 `disponible_prouvee_ia` : 16 garder dont 2 sous
correction de nom, 7 rétrograder).

**Ce document est un plan, pas une application.** Aucun JSON ni code n'a été
modifié pour le produire, aucun commit. L'exécution appartient au
coordinateur (ou à l'agent qu'il désigne), en un seul lot atomique.

## 1. Résultat attendu

| statut | avant | après | delta |
|---|---:|---:|---:|
| `disponible_prouvee_ia` | 23 | **16** | −7 |
| `codee_non_prouvee` | 850 | **854** | +4 (ids 73, 528, 553, 819) |
| `moteur_separe` | 79 | **82** | +3 (ids 771, 772, 773) |
| `a_creer` | 316 | 316 | 0 |
| `materiel_cloud_licence` | 52 | 52 | 0 |
| **total** | 1320 | 1320 | 0 |

Les 16 ids restants en `disponible_prouvee_ia` :
1, 2, 11, 25, 31, 35, 74, 88, 116, 121, 135, 136, 137, 138, 139, 585.

## 2. Préconditions (arbre en mouvement)

1. Geler/réserver les 6 fichiers JSON du §3 et `docs/catalogue/MATRICE-1320.md`
   le temps du lot : d'autres agents écrivent dans `docs/catalogue/` en
   parallèle, et la matrice est régénérée par script (écriture globale).
2. Relire les valeurs courantes avant d'éditer : les « avant » ci-dessous sont
   l'instantané du 2026-12-21 ~16:00 CET. Si un `status`/`ai_tool` ciblé a
   déjà changé, s'arrêter et re-valider avec le coordinateur au lieu
   d'écraser.
3. Éditer par `id` (pas par numéro de ligne : les fichiers sont des listes
   JSON indentées, l'ordre peut bouger), préserver format/encodage et les
   autres entrées du fichier. Ne pas reformater tout le fichier.

## 3. Les 9 corrections (7 rétrogradations + 2 renommages)

Pour chaque rétrogradation : changer `status`, **appendre** la mention QA à
`evidence` (ne pas effacer la preuve moteur/core existante : elle reste vraie,
elle ne suffit juste pas pour le statut IA), et remplacer `next_action` par la
preuve manquante exacte. Sans ces deux derniers champs, l'entrée redeviendra
candidate à une re-promotion sur la même evidence insuffisante.

### 3.1 Rétrogradations → `codee_non_prouvee` (4)

| id | fichier | `status` avant → après | raison (QA) |
|---:|---|---|---|
| 73 Détection automatique des fichiers | `docs/catalogue/agents/agent-009.json` | `disponible_prouvee_ia` → `codee_non_prouvee` | sniff magic-bytes core non déclenchable par l'IA : `yourcut.asset_import` en `_NOT_WIRED`, `yourcut.asset_probe` relit `kind`/`probe` stockés |
| 528 Normalisation audio | `docs/catalogue/agents/agent-060.json` | idem → `codee_non_prouvee` | `yourcut.audio.normalize` : 0 occurrence ; `loudness_normalize` = entrée catalogue lecture seule, rejetée par `effect_add` ; loudnorm FFmpeg réel mais non exposé IA |
| 553 Mesure LUFS | `docs/catalogue/agents/agent-63.json` | idem → `codee_non_prouvee` | `yourcut.qa_report` ne mesure rien (rapport stocké / « non mesurés ») ; `qa/analyze.py` non branché à un outil MCP |
| 819 Ratio 16:9 | `docs/catalogue/agents/agent-094.json` | idem → `codee_non_prouvee` | aucun appel IA 1920×1080 prouvé (le test MCP crée du 1080×1920 sans asserter les settings relus) |

Champs à écrire, par id :

- **73** — `evidence` += ` ; QA 2026-12-21 (qa-prouvees-ia.md) : rétrogradé, aucune détection déclenchable par l'IA sur fichier nouveau (asset_import _NOT_WIRED, asset_probe relit le stocké)`.
  `next_action` := `Brancher l'import/sniff en MCP (asset_import hors _NOT_WIRED) + test IA sur fichier à extension trompeuse, alors re-promouvoir`.
  `ai_tool` : garder `yourcut.asset_probe` mais annoter `(lecture stockée ; détection non branchée)` pour ne pas laisser croire qu'il détecte.
- **528** — `evidence` += ` ; QA 2026-12-21 : rétrogradé, yourcut.audio.normalize inexistant, aucun outil IA branché`.
  `next_action` := `Brancher un outil IA de normalisation (preset fermé + approbation) + test bout en bout sur asset réel mesuré avant/après, alors re-promouvoir`.
  `ai_tool` : annoter `yourcut.audio.normalize (proposé, inexistant)`.
- **553** — `evidence` += ` ; QA 2026-12-21 : rétrogradé, qa_report ne mesure pas, analyze.py non branché MCP`.
  `next_action` := `Brancher qa/analyze.py derrière un outil IA + test mesurant un LUFS via cet outil, alors re-promouvoir`.
  `ai_tool` : retirer la partie `(existant)` trompeuse → `yourcut.audio_loudness_read (proposé, inexistant)`.
- **819** — `evidence` += ` ; QA 2026-12-21 : rétrogradé, aucun appel IA 1920x1080 asserté`.
  `next_action` := `Test trivial : project_create(width=1920,height=1080) via MCP + project_get assertant settings 16:9, alors re-promouvoir`.
  `ai_tool` inchangé (`yourcut.project_create (width=1920,height=1080)` : l'outil existe, c'est l'appel qui n'est pas prouvé).

### 3.2 Rétrogradations → `moteur_separe` (3)

Fichier unique : `docs/catalogue/agents/agent-88.json`. Raison commune :
`yourcut.export_h264` / `export_hevc` / `export_av1` : 0 occurrence hors
catalogue ; seul outil d'export IA `yourcut.render_create` en `_NOT_WIRED`
(refus typé, rien encodé) ; presets FFmpeg réels et testés = preuve moteur,
pas preuve IA — d'où `moteur_separe` et non `codee_non_prouvee`.

| id | `status` avant → après | `next_action` à écrire |
|---:|---|---|
| 771 H.264 | `disponible_prouvee_ia` → `moteur_separe` | `Brancher render/export en MCP (preset fermé libx264 + approbation) + encodage prouvé via l'outil, ffprobe à l'appui, alors re-promouvoir` |
| 772 H.265 / HEVC | idem → `moteur_separe` | idem avec `libx265/hvc1` (conserver la note brevets HEVC en second membre de phrase) |
| 773 AV1 | idem → `moteur_separe` | idem avec `libsvtav1` (conserver la mesure temps d'encodage en second membre) |

`evidence` += pour les trois :
` ; QA 2026-12-21 (qa-prouvees-ia.md) : rétrogradé moteur_separe, outil d'export IA inexistant, render_create _NOT_WIRED`.
`ai_tool` : annoter `(proposé, inexistant)` sur les trois noms `export_*`.

### 3.3 Renommages `ai_tool` (2, statut inchangé)

Sans ces renommages, la QA impose de rétrograder aussi les ids 2 et 74
(l'équivalent réel prouvé existe, mais le nom déclaré est un alias fantôme).

| id | fichier | `ai_tool` avant | `ai_tool` après |
|---:|---|---|---|
| 2 Ouvrir un projet existant | `docs/catalogue/agents/agent-001.json` | `yourcut.project_open (alias propose de yourcut.project_get)` | `yourcut.project_get` |
| 74 Détection des fichiers manquants | `docs/catalogue/agents/agent-009.json` | `yourcut.media_missing_report` | `yourcut.qa_report` |

Champs associés :

- **2** — `next_action` : retirer « Ajouter alias project_open explicite »
  (l'alias n'est plus la voie retenue) → `QA UI ouverture (lecture IA prouvée via project_get/project_list)`.
  `evidence` inchangée (elle cite déjà `project_get/project_list`).
- **74** — `next_action` : garder l'idée en optionnel explicite →
  `Optionnel : rapport dédié media_missing_report si l'IA doit éviter qa_report complet (statut tenu par qa_report)`.
  `evidence` inchangée (elle cite déjà `qa_report` + `asset_offline`).

## 4. Régénération et documents dérivés

1. Après les 6 JSON : `python3 docs/catalogue/build_matrix.py` régénère
   `docs/catalogue/MATRICE-1320.md` (totaux + lignes). Sortie attendue :
   `{"total": 1320, "classified": 1320, "missing": 0, "invalid_files": [],
   "statuses": {"disponible_prouvee_ia": 16, "codee_non_prouvee": 854,
   "a_creer": 316, "materiel_cloud_licence": 52, "moteur_separe": 82}}`
   (ordre des clés indifférent). Tout écart = arrêter, ne pas corriger la
   matrice à la main.
2. **Ne pas réécrire l'historique** : `checkpoint-50agents.md`,
   `synthese-50agents.md`, `plan-build-matrix.md`, `plan-normalisation.md`,
   `qa-*.md`, `qa-prouvees-ia.md` décrivent l'état « 23 » à leur date ; les
   laisser tels quels. Si le coordinateur veut une trace datée du nouvel
   état, ajouter un checkpoint/erratum nouveau plutôt que modifier les
   anciens chiffres.
3. Aucun autre fichier à toucher : ni code, ni `slices-150.json`, ni les
   `spec.json` de `yourcut/catalogue/agent_*/`. Vérifié le 2026-12-21 par
   parsing : les seuls `status: disponible_prouvee_ia` dans ces `spec.json`
   sont les ids 31 et 35 (`agent_004/spec.json`), tous deux « garder » ;
   aucun des 9 ids corrigés n'y porte de statut. Revérifier ce point avant
   de clore (grep/parsing hors `docs/catalogue/agents/`), l'arbre bougeant
   en parallèle.

## 5. Vérification du lot (preuves, pas intentions)

1. Comptage par parsing JSON (jamais par grep : `evidence` mentionne aussi le
   statut) sur `docs/catalogue/agents/*.json` : totaux du §1 et liste exacte
   des 16 ids restants.
2. `git diff` limité à : 6 JSON (`agent-001`, `agent-009`, `agent-060`,
   `agent-63`, `agent-88`, `agent-094`) + `MATRICE-1320.md`. Dans la matrice,
   seules les lignes des ids 2, 73, 74, 528, 553, 771, 772, 773, 819 et les
   totaux doivent changer (evidence/next_action tronqués à 160 caractères par
   `build_matrix.py` : un changement de texte au-delà peut ne pas apparaître,
   c'est normal).
3. Relecture adversariale (critic-loop) : aucun `ai_tool` des 16 restants ne
   doit être un alias inexistant ; vérifier par grep dans `yourcut/mcp/` +
   `yourcut/core/` les 2 noms renommés (`yourcut.project_get`,
   `yourcut.qa_report` : présents et branchés selon la QA).
4. Rollback si écart : restaurer les 6 JSON + matrice depuis l'état
   pré-lot ; le lot est sans code, donc sans effet de bord runtime.

## 6. Risque conditionnel : les 6 ids « garder » par plan (135–139, 585)

La QA conditionne leur maintien à la suite `test_agent_loop` repassant au
vert sur arbre stabilisé ; sinon ils devront être rétrogradés à leur tour
(16 → 10). L'investigation du §7 prouve la cause des échecs actuels et montre
qu'elle est **hors des fonctionnalités elles-mêmes** (câblage d'approbation
incomplet) : la recommandation est donc d'appliquer le présent plan (23 → 16)
sans attendre, mais de **ne pas re-prouver ni annoncer** les ids 135–139/585
comme verts tant que le chemin plan → approbation → apply n'est pas recâblé
et la suite repassée au vert. Si le coordinateur stabilise l'arbre sans
recâbler l'approbation, rouvrir le verdict de ces 6 ids.

## 7. Investigation : échecs `test_agent_loop` 3/12 `approval_unverified`

Méthode : root-cause-debugger (reproduire, hypothèses éliminées une à une,
premier point de divergence). Lecture seule, tests ciblés relancés avec
`PYTHONDONTWRITEBYTECODE=1`. Numéros de ligne = instantané 2026-12-21
~16:00 CET, arbre en mouvement.

### 7.1 Reproduction (déterministe, pas un flake)

```
python3 -m unittest yourcut.mcp.tests.test_agent_loop -v
→ Ran 12 tests, FAILED (failures=3)
  test_full_loop_preview_cli_approve_apply_undo_redo   (ligne 126)
  test_clip_effect_audio_color_tools_via_plan          (ligne 228)
  test_restart_replay_and_undo_survive                 (ligne 311)
  tous : {'error': {'code': 'approval_unverified',
          'message': "aucun vérificateur d'approbation configuré : refus"}}
```

Même signature que la QA de 15:52. Les 9 autres passent, dont
`test_snapshot_and_project_create_via_approval` (ids 1, 11, 31).

### 7.2 Hypothèses éliminées

- **Flake / environnement / charge** : écartée — 3 échecs identiques,
  déterministes, même code d'erreur, sur deux relances indépendantes
  (QA + présente investigation).
- **Approbation CLI cassée** : écartée — dans les 3 tests, `cli_approve`
  (`python3 -m yourcut.mcp.approve … approve <plan_id>`) retourne 0 avant
  l'échec ; le refus survient à l'appel d'écriture suivant, côté serveur.
- **Fonctionnalités clip/caption cassées** : écartée — l'échec précède toute
  application d'opération (refus d'ingestion de l'approbation) ; les handlers
  core sont prouvés par ailleurs (QA : 52 tests read_tools/operations/assets
  OK) et `test_write_path` passe 26/26 (voir §7.3).
- **Tests périmés seuls** : écartée comme explication complète — la suite
  sœur `test_agent_loop_security` échoue aussi, 5/19 (1 failure + 4 errors),
  avec la même chaîne d'appel ; et le chemin produit réel (serveur MCP →
  `AgentLoop.apply_plan`) emprunte exactement le code qui refuse : ce n'est
  pas qu'un problème de tests, le chemin plan → apply est mort dans l'arbre
  de travail actuel.

### 7.3 Cause racine prouvée : durcissement parallèle non recâblé

Chaîne exacte, premier point de divergence :

1. `yourcut/mcp/write_path.py` (fichier suivi, **modifié non commité**,
   +506/−30 lignes vs HEAD, mtime 2026-12-21 15:23 CET) a reçu un
   durcissement d'approbation : `approve()` exige désormais une **preuve
   signée** (`proof`, HMAC sous `approval_key` ou callback
   `approval_verifier`, `write_path.py:460-467, 859-868, 964-968`) et refuse
   fail-closed `approval_unverified` si ni clé ni vérificateur ne sont
   configurés. À HEAD, `approve(plan_id, plan_hash, *, approver_id)` n'avait
   ni `proof` ni vérificateur (vérifié par `git show HEAD:…/write_path.py`).
2. `yourcut/mcp/agent_loop.py` (**non suivi**, mtime 13:48 CET, donc écrit
   avant le durcissement) n'a pas été adapté : il construit
   `WritePath(journal)` sans `approval_key`/`approval_verifier`
   (`agent_loop.py:731`) et appelle
   `wp.approve(plan_id, plan_hash, approver_id=…, approval_level=…, tool=…)`
   sans `proof` (`agent_loop.py:919-920`). `ApprovalInbox.approve`
   (`agent_loop.py:335-389`) et la CLI `approve.py` ne mintent aucune preuve
   signée : l'approbation locale reste déclarative.
3. Résultat mécanique : toute ingestion d'approbation de plan
   (`_ingest_plan_approval`, `agent_loop.py:877-922`) lève
   `approval_unverified` dès qu'une approbation locale existe. Les 3 tests
   en échec sont exactement ceux qui appliquent un plan approuvé ; les
   actions approuvées sans plan (`execute_approved_action` : snapshot,
   project_create, undo/redo par `approval_request_id`) ne passent pas par
   `WritePath.approve`, d'où leurs succès — ce qui explique le motif 3/12
   et non 12/12.
4. Preuve par contraste : `test_write_path.py` (modifié 15:24 CET, adapté au
   durcissement : `WritePath(…, approval_key=APPROVAL_KEY)` +
   `mint_approval_proof`) passe **26/26**. Le module durci fonctionne quand
   l'appelant est câblé ; seul l'appelant `agent_loop` ne l'est pas.
   Corroboration documentaire : `docs/catalogue/p0-approbation-auth.md:16-20`
   constate déjà « aucun câblage production… le chemin réel échoue donc en
   `approval_unverified` ».

### 7.4 Verdict : arbre parallèle ou régression ?

**Les deux, à des niveaux différents — et c'est prouvé, pas supposé :**

- **Origine : arbre parallèle.** Le durcissement de `write_path.py` (15:23)
  est postérieur à `agent_loop.py`/`test_agent_loop.py` (13:48–13:49) et
  n'est pas commité ; `agent_loop.py`, `approve.py` et leurs tests sont non
  suivis. À HEAD, ni la boucle agent ni le vérificateur n'existent : il n'y a
  **pas de régression committée**.
- **Effet : régression réelle de l'arbre de travail.** Dans l'état actuel,
  tout apply de plan approuvé via MCP/agent_loop est refusé
  `approval_unverified` — fonctionnalité cassée, pas seulement tests rouges.
  Committer l'arbre tel quel en ferait une régression committée.

### 7.5 Correction recommandée (hors périmètre de ce plan, à décider)

Ne **pas** « réparer » en passant une clé HMAC partagée à `agent_loop` ni en
mintant la preuve côté agent : tout détenteur de la clé peut forger une
approbation, ce qui annule le durcissement (cf.
`p0-approbation-auth.md` : assertion signée Ed25519/JWKS côté serveur Quantum,
jamais de HMAC partagé en production, `mint_approval_proof` hors du code
accessible à l'agent). La correction propre est le chantier P0 approbation :
vérificateur injecté dans `AgentLoop`/`WritePath` + émission de la preuve par
le canal humain/serveur, double de test étiqueté pour les suites. En
attendant, l'état fail-closed actuel est sûr (refus net, rien écrit) mais
bloque les écritures par plan — à annoncer comme tel, pas comme « prouvé ».

Critère de clôture : `test_agent_loop` 12/12 **et**
`test_agent_loop_security` 19/19 au vert sur arbre stabilisé, puis
re-preuve des ids 135–139 et 585 (cf. §6).
