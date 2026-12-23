# Agent 7/15 vague 2 — Rendu / export

Date : 2026-12-23 · Aucun commit/push, aucune publication, aucun secret.
Base : rapport agent-11 vague 1 (`agents-20261223/agent-11-rendu-export.md`),
HEAD `3564f4c` (les 3 `declare_non_branche` déjà passés `branche` par ce
commit : `compteur()` = branche_base 38, declare_non_branche 0,
branche_reel 83 — reco §7.1 de l'agent 11 déjà faite hors de ma zone).

## Arbre partagé (signalé)

Au démarrage, `yourcut/mcp/jobs_render.py` et `yourcut/mcp/server.py`
étaient **déjà modifiés par d'autres agents** (effets lot B dans
jobs_render : blur/brightness/saturation/crop/scale_position/opacity/
chroma_key/loudness/audio_gain/audio_fade + refus flux manquant).
Conformément à la consigne : vérifié, complété par hunks **disjoints**
(presets/validation/résolution dans jobs_render ; spec render_create,
existence user-*, starter/canceller batch, message voix dans server.py),
rien écrasé. `registry_tools.py` n'était pas modifié : zone principale.
Pendant mon travail d'autres agents ont continué (registry/README/relay/
effect_render… modifiés) : je n'y ai pas touché.

Fichiers touchés par moi :
- `yourcut/mcp/jobs_render.py` (hunks presets, disjoints du lot B)
- `yourcut/mcp/registry_tools.py` (batch, interchange, export_preview, voix)
- `yourcut/mcp/server.py` (hunks disjoints)
- `yourcut/mcp/tests/test_rendu_export_vague2.py` (nouveau, 9 tests)
- `yourcut/mcp/tests/test_registry_tools.py` (1 attente compteur 35→38,
  échec préexistant au HEAD `3564f4c`, corrigée et signalée ici)
- ce rapport.

## Corrections prouvées

### 1. Presets utilisateur rendables (agent 11 §4, reco §7.3)
- `jobs_render.resolve_render_preset(root, id)` : catalogue fermé, alias,
  ou store `user-*` (mêmes bornes que le store estimate : 100 max, pas de
  symlink, validation `DeliveryPreset`). Refus typés `preset_not_found` /
  `preset_store_corrupt` / `invalid_argument`.
- `validate_render_params` accepte `user-*` borné ; `RenderEngine.render`
  résout via le store (dimensions/débit/loudness du preset utilisateur
  réellement appliqués, CRF recommandé sur l'objet résolu).
- Schémas publiés alignés par pattern unique `RENDER_PRESET_PATTERN`
  (catalogue + 4 alias + `user-*`) : `render_create`,
  `render_batch_create`, et `export_preview` (qui refusait aussi les
  alias valides au rendu — incohérence §4 fermée).
- Existence `user-*` vérifiée **avant** demande d'approbation
  (render_create côté serveur, batch côté `_check_write`), et re-résolue
  dans le job (TOCTOU : preset supprimé entre approbation et job =
  `preset_not_found` dans le job, rien rendu).

### 2. Batch sans rollback (agent 11 §3, reco §7.4)
- Tous les items validés (preset user-* résolu) avant le premier
  démarrage.
- Échec au k-ième démarrage : annulation best-effort des jobs déjà
  démarrés via `render_canceller` (branché sur `JobManager.cancel` côté
  serveur), erreur typée `render_batch_partial_failure` listant jobs
  démarrés / annulés / annulation impossible à vérifier. Plus d'orphelins
  muets.
- Parité render_create : `priority` (-10..10, transmise au démarreur,
  hors params du job) et `memory_budget_mb` par item.

### 3. Interchange applicable (agent 11 §5, reco §7.5)
- Nouveau paramètre `apply` (défaut `false`, comportement historique
  inchangé : artefact seul, `applied_to_project_timeline: false`).
- `apply=true` : sous la **même approbation renforcée** portant sur
  `apply=true`, la timeline importée est ajoutée comme **nouvelle
  timeline** du projet (existantes intactes), écriture par
  `core.bundle.save_bundle` (révision +1, `parent_revision_hash`,
  validation complète ; conflit/document invalide = rien écrit,
  `interchange_apply_failed`).
- Tout-ou-rien vérifié avant approbation et re-vérifié à l'exécution :
  chaque média doit correspondre à un asset existant (id, chemin relatif
  exact, ou nom de fichier unique) ; sinon `interchange_media_unmatched`
  listant les médias absents/ambigus, rien appliqué. Durée nulle refusée.
- Résultat : `applied_to_project_timeline: true`,
  `applied_timeline_id`, `applied_clip_count`, `result_revision`.
  Captions importées non appliquées : perte déclarée dans `losses`.
  Rendre ensuite : `render_create` avec `timeline_id` = id appliqué.

### 4. Voix morte sans Kokoro (agent 11 §6, reco §7.6 — partie honnête)
Aucun Kokoro sur cette machine (`YOURCUT_KOKORO_*` absents) et aucun
téléchargement fait. Refus typés conservés, messages rendus
actionnables et identiques des deux côtés :
- `voice_synthesize` → `engine_unavailable` avant approbation, nommant
  `YOURCUT_KOKORO_PYTHON` (python avec kokoro-onnx) +
  `YOURCUT_KOKORO_MODEL_DIR` (dossier contenant `kokoro-v1.0.onnx` +
  `voices-v1.0.bin`), relance du serveur, rien téléchargé.
- `voice_generate` → `write_not_available`, même provisionnement
  documenté + alternative `voice_synthesize` (artefact bundle).
Le doublon voice_generate/voice_synthesize n'est **pas** tranché ici
(décision produit/registre, hors zone ; les deux refusent honnêtement).

## Preuves (commandes réelles)

Tests nouveaux : `python3 -m unittest
yourcut.mcp.tests.test_rendu_export_vague2` → **9/9 OK** (19 s) :
rendu réel preset utilisateur via serveur+approbation (fichier MP4,
180×320), user-* inconnu refusé avant approbation, export_preview alias
+ user-*, rollback batch (starter en échec à l'item 1 → job 0 annulé,
priority/budget transmis), batch user-*, interchange apply (nouvelle
timeline, révision 3→4, clip asset/track/durée exacts), média absent
refusé avant approbation (révision inchangée), export OTIO fichier réel,
refus voix documentés des deux outils.

CLI réelle (bundle fixture `/tmp/yc-v2-agent7`, scope write, approbation
par `yourcut.mcp.approve`) :
- `preset create` user-cli-petit (180×320) → créé ; `export preview`
  dessus → params valides + preset résolu.
- `render create` preset `user-cli-petit` `--wait 180` → `succeeded`,
  artefact `render_39754b2c0bc54b33bb7c48a0.mp4`, 124 143 octets,
  180×320, sha256 `1da13667…`.
- `render batch_create` 2 items (user-cli-petit priority 3 +
  memory_budget_mb 512 ; apercu-rapide) → total 2, priorités [3, 0]
  (jobs one-shot : meurent avec le processus CLI, sémantique connue —
  suivi via `session`).
- `export interchange` otio → `exp_bfd3031842bb79cc41cd6f04.otio`,
  3 019 octets, loss_report présent.
- `voice synthesize` → exit 1 `engine_unavailable` documenté ;
  `voice generate` → exit 1 `write_not_available` documenté.

Régressions : `test_registry_tools` + `test_jobs_render_export` =
40 tests, 1 échec préexistant au HEAD (compteur branche_base 38 vs
attente 35, commit `3564f4c`) corrigé dans le test, re-vérifié OK
(test unitaire ciblé). Le reste vert.

## Non vérifiés / suites hors zone

- **Manifeste MCP Quantum** : `docs/mcp-quantum/test_manifeste.py`
  échoue (1/8, dérive) — specs modifiées par plusieurs agents vague 2
  dont les miennes (descriptions/pattern/apply). Régénération =
  agent intégration après merge, comme les autres rapports vague 2.
- MCP Quantum déployé (tools/list live, scopes du compte), appareil
  YourCut réel, relais : non vérifiés ici (local seulement).
- Kokoro réel provisionné : voix jamais générée ici ; seul le refus
  honnête est prouvé. Provisionnement = geste hôte documenté ci-dessus.
- Interchange : apply prouvé en OTIO sur asset existant ; EDL/FCPXML
  apply non exercés (même chemin de code après parse), round-trip
  export→import→apply non fait, ouverture Premiere/Resolve/Final Cut
  non prouvée, import SRT/VTT toujours absent (export seulement).
- Batch : rollback prouvé avec starter injecté en échec ; échec réel
  de `JobManager.start_approved` au k-ième item en conditions serveur
  non reproduit. Annulation d'un job déjà `running` = coopérative
  (le rendu peut finir avant l'annulation ; déclaré dans le message).
- Preset utilisateur supprimé entre approbation et exécution du job :
  refus lu dans le code (`resolve_render_preset` dans `render`),
  non exécuté.
- Matrice 1320 : aucun compteur touché par moi (33/1320 inchangé de
  mon fait) ; les lignes rendu/export/presets/interchange applicables
  sont à requalifier par l'agent matrice/intégration avec ces preuves.
