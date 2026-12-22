# MCP local YourCut — boucle agent IA

Serveur MCP **local** (stdio, aucun réseau) : une IA connectée peut
lire un bundle, préparer un montage, et l'appliquer **après
approbation humaine hors MCP**. Le déploiement `yourcut.*` dans le
MCP Quantum unique reste la toute dernière étape (décision Nlox) :
rien ici ne déploie quoi que ce soit.

## Lancer

```text
python3 -m yourcut.mcp.server --root <dossier des bundles> \
    --scope quantum:yourcut:write
```

Défaut sans `--scope` : lecture seule (30 outils : 16 base +
14 canoniques lecture). Avec write : 69 outils (30 lecture +
39 écriture, dont 30 canoniques branchés sur 34). Un seul serveur
par racine à la fois (journal local par projet).

## La boucle agent

1. **Lire** : `project_list`, `timeline_get`, `captions_get`,
   `asset_list`, `qa_report`…
2. **Préparer** : `plan_preview {project_id, expected_revision,
   operations, summary_fr}` → diff + `plan_id`/`plan_hash`, zéro
   mutation. Les opérations sont typées (`clip.split`,
   `caption.set`, `effect.add`, `audio.set_gain`…), temps en ms.
3. **Approbation humaine hors MCP** : l'utilisateur voit la demande
   et approuve dans YourCut ou via la CLI locale :

   ```text
   python3 -m yourcut.mcp.approve --root <dossier> list
   python3 -m yourcut.mcp.approve --root <dossier> show <plan_id>
   python3 -m yourcut.mcp.approve --root <dossier> approve <plan_id> --hash sha256:<hash exact affiché par show>
   python3 -m yourcut.mcp.approve --root <dossier> reject <plan_id>
   ```

   Aucun outil MCP n'approuve ; l'approbateur doit différer de
   l'acteur IA ; l'approbation est liée au hash exact, à usage
   unique, expire avec le plan (10 min). `approve` affiche toujours
   le contenu figé complet (opérations/diff ou paramètres, cible,
   niveau, expiration) et exige la confirmation de son hash exact :
   `--hash` hors terminal, saisie du hash au terminal interactif.
   Sans hash confirmé ou hash différent : refus, rien n'est signé
   (fail-closed, anti-approbation à l'aveugle et anti-TOCTOU).
4. **Appliquer** : outil d'écriture (`captions_update`,
   `clip_split`, `timeline_apply_operations`…) avec les paramètres
   métier + `plan_id`, `plan_hash`, `expected_revision`,
   `idempotency_key`. Réessayer avant approbation ne consomme rien.
   Application journalisée, idempotente (rejeu = même résultat),
   bundle réécrit atomiquement, révision +1.
5. **Undo/redo/snapshot/création de projet** : même canal — premier
   appel = `approval_required` + `approval_request_id`, approbation
   CLI, réappel avec ce `approval_request_id` et la même
   `idempotency_key`.

## Jobs longs

`job_start {kind, params, idempotency_key, priority?}` →
`job_status {job_id}` (progression 0..1, message FR, priorité +
position de file, résultat ou erreur typée) →
`job_priority_set {job_id, priority}` (entier -10..10, job en file
seulement, réordonne réellement l'exécution, FIFO à priorité égale,
persisté ; depuis la CLI pendant que le serveur vit, le changement
est relu par le propriétaire avant le prochain job) →
`job_cancel {job_id}` (coopératif, aucun résultat partiel).
Kinds branchés : `qa_report {project_id}` et `render` (approbation
renforcée : refusé en `job_start` direct, démarré uniquement par
`render_create` approuvé — paramètres exacts figés dans la demande,
CRF recommandé du preset ou `crf` borné, loudnorm deux passes, QA
loudness/débit/décodage, aperçu avant/après, artefact publié dans
`<bundle>/exports/` après QA structurelle, rapport relu par
`qa_report`). `export_interchange` (OTIO/EDL/FCPXML/SRT/VTT +
rapport de pertes) passe par la même approbation renforcée, en
synchrone. Les jobs ne contournent jamais l'approbation. Store
persistant `<root>/.yourcut-mcp/jobs.json` (écriture atomique à
chaque transition) : au redémarrage l'historique et l'idempotence
sont relus, un job interrompu devient `failed/job_interrupted`
sans résultat partiel, jamais relancé en silence ; store corrompu
mis en quarantaine et signalé (`store_warning_fr`).

## État local

`<root>/.yourcut-mcp/` : `pending/` (demandes), `approvals/`,
`rejections/`, `journals/<project_id>.jsonl` (journal d'écriture
chaîné par hash), `actions/` (résultats idempotents), `jobs.json`
(store de jobs persistant). Fichiers en 0600. Le bundle reste la source visible ; si le bundle change hors
de la boucle, l'écriture est refusée (`bundle_diverged`) plutôt
qu'écrasée.

## Limites honnêtes (refus typés, jamais de faux succès)

- `transition_set`, `keyframe_set`, `text_update` : branchés en
  plan approuvé (état documentaire porté par le bundle) ; le rendu
  local ne les applique pas encore visuellement. `voice_generate`
  sans provisionnement hôte Kokoro → `write_not_available`.
  4 canoniques restent non branchés (publish_create/metric_get/
  update/cancel) → `tool_not_available` avec raison exacte. Leur
  cœur est prêt dans `yourcut/mcp/publish_tools.py` (connecteur
  plateforme injecté côté hôte uniquement, scopes figés dans
  `scopes.PUBLISH_TOOL_SCOPES`, écritures en approbation renforcée
  step-up `yourcut.publish.approve`) mais les deux portes restent
  fermées : aucun connecteur par défaut, approbation publication
  fermée hors-ligne (assertion Quantum en ligne requise). Les
  lister avant l'ouverture des deux portes serait une survente.
- Rendu : superposition vidéo multi-pistes refusée
  (`render_not_supported`), transitions déclarées signalées en
  `warnings` (coupe franche), effets hors catalogue refusés.
  L'avant de l'aperçu avant/après est le premier asset vidéo
  source, pas une composition de référence.
- Écriture refusée si le bundle a plusieurs timelines avec clips,
  plusieurs pistes captions avec cues, des effets hors catalogue,
  ou des temps non alignés sur la milliseconde (jamais arrondis).
- `source_in_ticks` est porté de bout en bout (split = offset
  source exact, vitesse rationnelle incluse).
- Non vérifié : GUI d'approbation, appareil réel, moteur voix,
  ouverture des exports d'échange dans Premiere/Resolve/Final Cut,
  qualité visuelle comparée (pas de VMAF).
