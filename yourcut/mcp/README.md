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

Défaut sans `--scope` : lecture seule (38 outils : 16 base +
22 canoniques/hors cœur lecture). Avec write : 83 outils (38 lecture +
45 écriture, dont 34 canoniques branchés sur 34). Un seul serveur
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

- `transition_set` (xfade), `keyframe_set` (scale/x/y/rotation/
  opacity animés, x/y = fraction du canvas ; intensity/gain_db
  refusés dès la pose), `text_update` (titre incrusté) : branchés
  en plan approuvé
  et rendus visuellement par le moteur local (preuves
  `docs/transitions-xfade-2026-12-22/`, `docs/titres-rendu-2026-12-22/`,
  `docs/montage-complet-ia-2026-12-22/`). Effets Short posables par
  plan : shake/punch_zoom/whip/flash/rotation/velocity_curve/
  reframe_fill (source unique `core.operations.EFFECT_KINDS`) ;
  paramètres fins typés et validés par kind (P0-4 :
  shake amplitude_px/frequency_hz/decay/seed + overscan
  proportionnel, punch_zoom peak_pct/decay, velocity_curve
  speed_from/mid/to + curve linear/u/ease_*, reframe_fill
  reframe_mode fill/blur_fill + blur_sigma/focal_x/y ; presets
  recette Nlox `nlox_shake_medium/small`, `nlox_punch_drop/small`,
  `nlox_velocity_u`, `nlox_reframe_blur` ; hors kind/bornes =
  refus, jamais de clamp ; sans paramètre, défauts intensity
  legacy). Preuves `test_effets_types_p0` (pixels de vrais rendus).
  `text_center` non créable (texte non modélisé). `voice_generate`
  sans provisionnement hôte Kokoro → `write_not_available`.
  Publication honnête sans connecteur (P1-10 A, 34/34) :
  `publish_create` prépare un paquet local ZIP approuvé renforcé
  (vidéo + métadonnées + manifest + miniature optionnelle,
  `published=false`, envoi manuel par l'utilisateur) ;
  `publish_metric_get`/`publish_update`/`publish_cancel` refusent
  `connector_unavailable` avant toute approbation. Le cœur d'envoi
  direct est prêt dans `yourcut/mcp/publish_tools.py` (connecteur
  plateforme injecté côté hôte uniquement, step-up
  `yourcut.publish.approve`) mais reste fermé : aucun connecteur
  par défaut, approbation publication fermée hors-ligne
  (assertion Quantum en ligne requise), aucune publication réelle.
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
