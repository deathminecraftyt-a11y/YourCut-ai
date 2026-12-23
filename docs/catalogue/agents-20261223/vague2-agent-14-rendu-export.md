# Vague 2 agent 14 — Rendu / export / voice (vérification + module disjoint)

Date : 2026-12-23 · Aucun push, aucune publication, aucun secret.
Base : rapport agent-11 vague 1 + rapport vague 2 agent 7
(`docs/catalogue/vague2/agent-07-rendu-export.md`), skill
`root-cause-debugger` (reproduire → hypothèses → cause racine → preuve).
**Partagés non touchés** : `jobs_render.py`, `registry_tools.py`,
`server.py` déjà modifiés en parallèle (diff combiné 715+/118− au
moment de l'audit) — lus seulement. `test_rendu_export_vague2.py`
(parallèle) lu et exécuté, **non écrasé**.

## État exact prouvé (local, ce jour)

- `tools/list` serveur local : scope read = 38 outils, 5 de la zone ;
  scope write = **83 outils, 14/14 de la zone** (render_create,
  render_batch_create, render_status, render_estimate_size/time,
  export_preview, export_interchange, interchange_import, preset_list,
  preset_create, preset_delete, template_render_create, voice_generate,
  voice_synthesize). L'« absence » agent-11 §2 = effet scope, confirmé.
- Registre : `compteur()` = branche_reel 83, branche_base 38,
  declare_non_branche **0** (reco agent-11 §7.1 déjà faite hors zone).
- Presets : catalogue fermé 7 + alias + `user-*` rendables (résolution
  store avant approbation et dans le job), export_preview aligné —
  prouvé par test réel 180×320 (ci-dessous).
- Batch : rollback partiel + `priority`/`memory_budget_mb` par item —
  prouvé, **mais faux succès résiduel** (§ Manque clair).
- Interchange : export OTIO/EDL/FCPXML/SRT/VTT + rapport de pertes ;
  import OTIO/EDL/FCPXML avec `apply=true` (nouvelle timeline,
  révision +1, tout-ou-rien sur médias) — prouvé en OTIO. Pas
  d'import SRT/VTT, captions importées non appliquées (perte déclarée).
- Voice : **doublon toujours non tranché** — `voice_generate` (base,
  voice_id pattern libre, résultat nom de fichier) et
  `voice_synthesize` (H, enum fermé 4 voix, artefact bundle
  id+sha256), même Kokoro prédéfini, aucun clonage. Aucun
  `YOURCUT_KOKORO_*` sur cette machine : refus honnêtes documentés des
  deux côtés, voix jamais générée ici.

## Preuves exécutées par moi

- `python3 -m unittest yourcut.mcp.tests.test_rendu_export_vague2`
  → **9/9 OK** (7,7 s) : rendu réel preset utilisateur, user-* inconnu
  refusé avant approbation (`preset_not_found`), export_preview alias
  + user-*, rollback batch (échec item 1 → job 0 annulé, priority/
  budget transmis), batch user-*, interchange apply (révision 3→4,
  clip asset/track/durée exacts), média absent refusé avant
  approbation, export OTIO fichier réel, refus voix documentés.
- `python3 -m unittest yourcut.mcp.tests.test_jobs_render_export`
  → **7/7 OK** (5,1 s).
- `docs.mcp-quantum.test_manifeste` → **7/8, 1 échec dérive**
  (`test_manifeste_a_jour_sans_derive`) : specs vague 2 non encore
  régénérées dans le manifeste — intégrateur, après merge des zones.
- Reproduction du faux succès rollback (script jetable, bundle
  fixture) : starter en échec à l'item 1, canceller renvoyant
  `{"status": "succeeded"}` → erreur actuelle
  `render_batch_partial_failure` disant « annulés (rollback) :
  ['job_done'] » alors que le job a réussi. Cause racine :
  `registry_tools.execute_write` compte « annulé » tout canceller qui
  ne lève pas, en ignorant son retour ; or `JobManager.cancel`
  (`jobs.py:1100`) renvoie le job terminal tel quel.

## Manque clair → module disjoint créé (non branché)

- `yourcut/mcp/render_export_ops.py` (nouveau, pur, aucun import des
  partagés) :
  - `rollback_started_jobs(started_ids, canceller)` : classe chaque
    job `cancelled` (statut prouvé) / `cancel_requested` /
    `already_terminal` (succeeded/failed, **non annulé**) /
    `cancel_failed` (absent, exception, retour None/False) ;
  - `format_batch_partial_failure(...)` : message FR honnête par
    catégorie ;
  - `VOICE_DOUBLON` + `map_voice_generate_to_synthesize(args)` :
    conversion exacte vers le canonique recommandé
    `voice_synthesize`, refus explicites (voix hors enum fermé,
    `output_name` sans équivalent, langue incompatible) au lieu de
    pertes silencieuses.
- `yourcut/mcp/tests/test_render_export_ops.py` (nouveau) :
  **7/7 OK** (0,001 s), dont la reproduction du job déjà réussi.
- **Non branché** : aucun fichier partagé modifié par moi, le faux
  succès existe toujours dans le chemin serveur tant que
  l'intégrateur n'a pas câblé le module.

## Correctifs intégrateur (par priorité)

1. **Rollback honnête** : dans `registry_tools.execute_write`
   (branche `render_batch_create`), remplacer la boucle
   canceller/message par `rollback_started_jobs` +
   `format_batch_partial_failure` de `render_export_ops` ; adapter
   l'attente du test parallèle `test_batch_rollback_echec_partiel`
   (son canceller `cancelled.append` renvoie `None` → classé
   `cancel_failed` ; utiliser un canceller renvoyant
   `{"status": "cancelled"}` pour prouver l'annulation).
2. **Manifeste MCP Quantum** : régénérer après merge de toutes les
   zones vague 2, re-vérifier `test_manifeste` 8/8, puis
   `tools/list` live du MCP déployé en scope write + appareil en
   ligne (non vérifié ici, local seulement).
3. **Doublon voix** : trancher (recommandation : garder
   `voice_synthesize`, déprécier `voice_generate` via
   `map_voice_generate_to_synthesize` ou retrait registre) —
   décision produit/registre, pas faite ici. Provisionner Kokoro
   (`YOURCUT_KOKORO_PYTHON` + `YOURCUT_KOKORO_MODEL_DIR` avec
   `kokoro-v1.0.onnx` + `voices-v1.0.bin`) sur l'appareil cible ou
   annoncer la voix non disponible dans le guide.
4. **Interchange** : exercer apply EDL et FCPXML (même chemin après
   parse, non prouvés), round-trip export→import→apply, import
   SRT/VTT si parité voulue, ouverture Premiere/Resolve/Final Cut
   (non prouvée).
5. **Presets/batch** : preset user-* supprimé entre approbation et
   job (refus lu dans le code, non exécuté) ; échec réel de
   `JobManager.start_approved` au k-ième item en conditions serveur
   (rollback prouvé seulement avec starter injecté).

## Non vérifié

MCP Quantum déployé, appareil YourCut réel/relais, Kokoro réel,
interchange EDL/FCPXML apply + round-trip + logiciels tiers, batch
en échec serveur réel, matrice 1320 (aucun compteur touché par moi).
