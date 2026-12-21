# Tâche 6c/13 — Vague 2 canoniques : +7 branchés (2026-12-21)

Suite de `tache-06-outils72.md` (vague 1, 8 lecture) et
`tache-06b-serveur.md` (exposition serveur). Zone exclusive
respectée : `yourcut/mcp/registry.py`,
`yourcut/mcp/registry_tools.py` (adaptateurs),
`yourcut/mcp/server.py`, `yourcut/mcp/scopes.py`, leurs tests
(`test_scopes.py`, `tests/test_registry.py`,
`tests/test_registry_tools.py`, `tests/test_server.py`,
compteur `tests/test_guard.py`), manifeste tâche 12 régénéré,
ce checkpoint. **Aucun commit/push, aucun déploiement MCP Quantum
live** (dernière étape). Approbation/`write_path`/`agent_loop`
(tâche 3), core, moteurs, jobs, relais : non touchés, seulement
appelés.

## Compte exact

Cœur gelé inchangé : **72 = 38 + 12 + 19 + 1 + 2**.

| État | Avant (6b) | Après vague 2 |
|---|---|---|
| Base branchés | 32 | 32 |
| Base déclarés non branchés | 6 | 6 |
| **Canoniques branchés** | **8 / 34** | **15 / 34** (10 lecture + 5 écriture) |
| Canoniques restants (refus honnête, jamais listés) | 26 | **19** (4 lecture + 15 écriture) |
| **Total branché du cœur** | 40 / 72 | **47 / 72** |
| Enregistrés/exposables serveur local | 46 | **53** = 38 + 15 |

`tools/list` par scope (prouvé) : aucun **0** ;
`quantum:yourcut:read` **26** (16 base + 10 canoniques) ;
`quantum:yourcut:write` **53** (26 lecture + 27 écriture) ;
`quantum:full` **53**. Table `scopes.TOOL_SCOPES` : **53**
(26 read / 27 write) ; approbation des 10 lectures = `none`,
des 5 écritures vague 2 = **`enhanced`**. Les 19 restants ne sont
pas dans `TOOL_SCOPES`.

Preuve : `python3 -m yourcut.mcp.registry` → exit 0,
`registre_erreurs: []`, `matrice_ok: true`,
`branche_reel 47` (`branche_base 32`, `branche_canonique 15`),
`canonique_non_enregistre 19`. Durcissement 6b fait :
`valider_serveur_reel` confronte maintenant aussi les specs
canoniques du serveur (parité exacte avec `BRANCHES_CANONIQUES`
+ scope aligné registre).

## Lot branché : 7 sûrs, moteurs réels du dépôt

Choix : seuls les restants adossés à un moteur/store déjà réel et
exécutables sans toucher core/jobs/moteurs. Schémas typés fermés
(`additionalProperties: false`, enums, bornes = bornes moteur).

| Outil | Scope | Moteur réel |
|---|---|---|
| `lut_list` | read | assets `kind=lut` du bundle (présence, taille, hash déclaré) ; aucun catalogue global inventé |
| `lut_diff_get` | read | parseur `.cube` 3D borné nouveau dans l'adaptateur (taille 2..64, ≤ 32 Mio, entrées exactes `size³`, domaine) ; écart moyen/max RGB mesuré, tailles différentes = `comparable: false` honnête |
| `audio_ducking_create` | write enhanced | `engines.ffmpeg.ducking.DuckingMixer` (sidechain + loudnorm mesurée) |
| `audio_dialogue_restore_create` | write enhanced | `engines.ffmpeg.dialogue.DialogueRestorer` (passe-haut, anti-hum 50/60, déclick, afftdn, limiteur) |
| `audio_normalize_create` | write enhanced | loudnorm ffmpeg 2 passes mesurée (LUFS/TP avant/après dans le résultat) |
| `thumbnail_generate` | write enhanced | `mcp.previews.Previews.preview_frame` (PNG, largeur 90..2160, `at_ms` borné à la durée probe) |
| `render_batch_create` | write enhanced | 1..8 items presets fermés validés par `validate_render_params`, jobs render persistants `start_approved` (clé par index), suivi `job_status`/`job_cancel` |

## Écritures : approbation signée tâche 3 uniquement

- `CanonicalTools.call` refuse toute écriture canonique en direct
  (`approval_required`) : aucun contournement possible par
  l'adaptateur.
- Serveur : scope write → garde brute/clés interdites →
  `validate_write_params` (schéma + défauts effectifs remplis +
  contrôles métier : projet, `expected_revision`, assets par id
  confinés au bundle, symlink refusé, hash déclaré vérifié, piste
  audio/vidéo probe, loudness mesurable, lot sans doublon) →
  **aucune demande déposée pour une action impossible** →
  `agent_loop.execute_approved_action` niveau `enhanced` :
  premier appel = demande avec paramètres exacts figés (défauts
  inclus dans le hash), approbation humaine hors MCP signée
  Ed25519 (hash exact), réappel = `execute_write` (re-contrôle
  révision/assets, TOCTOU), jti brûlé avant exécution, rejeu par
  `idempotency_key` = résultat stocké.
- Artefacts audio publiés atomiquement dans `<bundle>/exports/`
  (id déterministe paramètres+hash, sha256, sidecar JSON
  paramètres/mesures) ; miniature PNG idem via previews. Jamais de
  chemin renvoyé. Aucune mutation du document projet (révision
  inchangée) : l'artefact est un export, pas une opération timeline.

## 19 restants : refus typé honnête `tool_not_available` + raison

- **Aucune opération/moteur sûr dans la zone** : `text_update`
  (pas d'objet texte ; captions via base), `clip_speed_set`
  (pas d'opération speed au catalogue fermé), `lut_apply`,
  `color_match_apply`, `template_render_create` (catalogue sans
  rendu), `interchange_import` (export seul existe).
- **Moteur absent** : `color_scope_list`, `audio_meter_list`
  (loudness via `qa_file_check`), `captions_generate`,
  `voice_synthesize` (modèles/consentement non provisionnés).
- **Store/compte absent** : `preset_create`, `preset_delete`,
  `job_priority_set`, `publish_create`, `publish_list`,
  `publish_metric_get`, `publish_update`, `publish_cancel`,
  `publish_metadata_generate`.

Chaque refus testé (19/19, code + raison, scope contrôlé d'abord,
aucune mutation, aucune demande `pending` déposée).

## Manifeste tâche 12 régénéré (cohérent)

`generer-manifest.py` + `--check` OK (132 484 octets) :
**56 exposables patch** = 47 branchés + 6 déclarés non branchés
+ 3 service relais ; lecture **28** (26 + 2 service), écriture
**28** (27 + pairing) ; **19 canoniques non exposés**.
Générateur non modifié. Note propriétaires relais (hors zone) :
`relay.py`/`relay_service.py` dérivent de `TOOL_SCOPES` (53
automatiquement, tests relais verts) mais leurs commentaires
disent encore « 46 » ; l'extension du relais aux écritures
canoniques approuvées reste à traiter avant déploiement tâche 12.

## Preuves (sorties réelles, 2026-12-21)

- `python3 -m unittest yourcut.mcp.test_scopes
  yourcut.mcp.tests.test_registry` : **49 tests OK**.
- `python3 -m unittest yourcut.mcp.tests.test_registry_tools
  yourcut.mcp.tests.test_guard` : **41 tests OK** (180 s), dont
  classe vague 2 (8 tests, bundle + médias synthétiques réels) :
  `lut_list`/`lut_diff_get` (écart RGB exact), écriture directe
  refusée sans artefact, action impossible sans demande, et les
  5 écritures bout en bout via serveur + approbation signée
  `ApprovalInbox` (canal CLI approve, clé appareil isolée en
  test) : artefact WAV/PNG présent, hash vérifié, LUFS sortie
  ≈ cible, rejeu idempotent, lot de 2 jobs distincts annulés.
- `python3 -m unittest yourcut.mcp.tests.test_server` :
  **27 tests OK** (stdio réel : listes 0/26/53/53, 19/19 refus
  typés, écriture canonique sans approbation = demande seule,
  scope lecture refusé).
- `python3 -m unittest yourcut.mcp.tests.test_relay
  yourcut.mcp.tests.test_relay_service` : **31 tests OK**
  (non-régression, fichiers non touchés).
- `python3 -m yourcut.mcp.registry` : exit 0, erreurs `[]`.
- Manifeste : génération + `--check` OK, totaux ci-dessus.
- `py_compile` registre/adaptateurs/serveur/scopes OK.

## Non vérifié / reste

- Aucune exposition MCP Quantum live (par conception) ; relais
  local non étendu explicitement aux 5 écritures (voir note).
- Moteurs prouvés sur médias synthétiques courts seulement ;
  qualité perceptuelle ducking/dialogue/miniature non jugée,
  appareil réel de Nlox non testé. `render_batch_create` : jobs
  démarrés/annulés prouvés, rendus complets du lot non attendus
  (le rendu unitaire est prouvé par la tâche jobs/render) ;
  timeline absente = échec dans le job, comme `render_create`.
- Fenêtres de mesure ducking/dialogue fixées à la première
  seconde (défaut moteur) : mesures déclarées telles quelles.
- Matrice 1320 non promue : aucun statut `disponible_prouvee_ia`
  ajouté par cette tâche (promotion = tâche catalogue).
- Vagues suivantes : 19 restants (opérations core texte/vitesse,
  moteurs scopes/mètres/captions/voix/LUT-apply/color-match/
  template-render, import échange, stores presets/jobs,
  publication compte plateforme).
