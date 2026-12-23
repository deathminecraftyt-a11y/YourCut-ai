# Vague 2 — Agent 15 : plan d'intégration des 8 modules disjoints + revérification Claude

Date : 2026-12-23 (~03:00 CET). Base : HEAD `3564f4c`, arbre sale parallèle
(voir §5, instantané 02:04 UTC). Périmètre respecté : **aucun code partagé
modifié, `PROGRESS-CRAFT-MCP-CLI.md` non modifié, aucun push**. Seul ce
rapport est écrit. Intégrateur unique = parent/coordinateur.

Sources lues : rapports `vague2-agent-01..13` (01, 02, 04, 05, 06, 07, 09,
10, 11, 12, 13 dans `docs/catalogue/agents-20261223/` ; 03 et 08 dans
`docs/catalogue/vague2/`), `PROGRESS-CRAFT-MCP-CLI.md` §3 (et §7 deadline),
plus le code partagé actuel (`registry.py`, `scopes.py`, `registry_tools.py`,
`server.py`, `soundcraft_tools.py`, `core/read_tools.py`,
`core/operations.py`, `cli/main.py`, `docs/mcp-quantum/generer_manifeste.py`)
en lecture seule.

## 0. Verdict d'état (prouvé, pas recopié)

- **0/8 module branché** : `grep` des 8 noms de modules dans `yourcut/` +
  `docs/mcp-quantum/` hors tests = **aucun import**. Ils ne sont appelés que
  par leurs tests disjoints. Aucune capacité nouvelle n'est utilisable par
  une IA via MCP/CLI à ce jour.
- Compteurs actuels concordants (agents 09/10/12 + revérification §6) :
  **83 dispatch locaux** (38 lecture / 45 écriture) = 72 cœur gelé + 11 hors
  cœur ; **90 `yourcut.*` live** (83 + 7 méta) ; guide live **v1.24.0**,
  197 outils. Matrice : **33/1320 prouvées**, inchangée par la vague 2
  (agent 10 : 0 reclassement justifié tant que non branché+prouvé).
- **Contrainte structurante** : le registre est gelé et les budgets hors
  cœur sont **pleins** — `hors_audio` 6/6 (les 6 SoundCraft), `hors_i` 5/5,
  cœur 72 exact (`valider_registre` refuse toute composition ≠ 38+12+19+1+2
  et tout dépassement de cap). Donc le plan par défaut (§2) branche les
  8 modules **dans les outils existants** (kinds d'opérations, catalogues,
  pré-validations, enrichissements de lecture) : compteurs 83/90 inchangés,
  aucun nom nouveau. Toute création d'outil (`audio_midi_notes_list`,
  `text_get`, `clip_ripple_trim`/`clip_roll_trim` proposés par les agents
  03/06/05) exige une **décision Nlox** de relèvement de budget + la chaîne
  complète du §3 — ce n'est pas un simple ajout.

## 1. Les 8 modules et leur surface cible

| # | Module disjoint (test) | Surface cible (outil existant) | Scope / approbation |
|---|---|---|---|
| 01 | `soundcraft_session_ops.py` (`test_soundcraft_session_ops`, 6 tests) | `audio_session_get/create/update`, `audio_bounce_create` via `registry_tools` | read / write renforcée (inchangés) |
| 02 | `soundcraft_mixer_ops.py` (14 tests) | kinds mixer dans `audio_session_update` ; catalogue dans `audio_plugin_list` | write renforcée / read |
| 03 | `soundcraft_midi_ops.py` (7 tests) | 22 kinds MIDI dans `audio_session_update` ; lecture notes pliée dans `audio_session_get` ; ducking dans `audio_ducking_create` | write renforcée / read |
| 04 | `soundcraft_bounce_qa.py` (16 tests) | validation+QA dans `audio_bounce_create` (avant publication d'artefact) | write renforcée |
| 05 | `filmcraft_timeline_ops.py` (14 tests) | snapshot → `timeline_get` ; ripple/roll → `clip_trim` (mode) ou opérations de plan | read / write plan |
| 06 | `filmcraft_text_ops.py` (12 tests) | lecture textes → `timeline_get`/`captions_get` ; pré-validation `text_update`/`keyframe_set`/`captions_update` ; lot captions → `timeline_apply_operations` | read / write plan |
| 07 | `effectcraft_typed_ops.py` (17 tests) | `TYPED_OPS_CATALOG` → `effect_catalog` ; params typés → `effect_add`/`effect_update` | read / write plan |
| 08 | `effectcraft_color_ops.py` (20 tests) | `catalog()` → `effect_catalog`/`color_scope_list` ; grade → `color_update` ; LUT/match → `lut_apply`/`color_match_apply` ; reframe → `effect_add` | read / write plan + renforcée (lut/match) |

Agents 09–13 (pas de module, contraintes d'intégration) : parité CLI
83=83 verrouillée par `test_parite_cli_vague2` (tout ajout d'outil la casse
volontairement) ; matrice sans reclassement ; sécurité négative verte
(29 tests) mais restes P2/P3 en zones partagées ; guide live v1.24.0 exact
mais compteurs connecteur/manifeste périmés et erreurs/pagination en retard
(`truncated`, `job_not_found` absents du guide) ; cloud Render toujours
`waiting_pairing` (0 capacité cloud), docs à « 74 capacités », heartbeat
structurellement `null`, HEAD `/health` = 501.

## 2. Ordre de branchement exact (intégrateur, un lot à la fois)

Règle transverse à chaque étape : schéma publié et handler changent dans le
**même** lot ; jamais de handler sans schéma (l'IA ne peut pas l'appeler),
jamais de schéma sans handler (faux succès). Après chaque étape : tests du
module + tests partagés cités, puis seulement étape suivante.

### Étape 0 — Gel et décisions (avant tout code)
1. Inventorier l'arbre sale (§5) et faire committer/stasher par leurs
   propriétaires les lots parallèles terminés ; ne pas intégrer par-dessus
   un `soundcraft_tools.py`/`registry_tools.py`/`server.py` qui bouge.
2. Trancher les décisions du §4 (défaut recommandé : aucun outil nouveau).
3. Figer la liste des kinds SoundCraft finaux (union session+mixer+midi,
   précédence §2.3) : c'est le contrat que schéma, guide et CLI décriront.

### Étape 1 — Agent 04 `soundcraft_bounce_qa` (pur, plus petit, faux succès)
1. `soundcraft_tools.bounce()` : appeler `validate_bounce_request(params)`
   en entrée, convertir `BounceQaError` → `SoundcraftError` (mêmes
   `code`/`message_fr`). **Attention arbre sale** : le `bounce()` actuel
   refuse déjà stems+preset/normalize — ne pas réintroduire ni dupliquer,
   garder la validation du module comme source unique et retirer le doublon.
2. `registry_tools.execute_write` (branche `audio_bounce_create`) : après
   bounce, `validate_bounce_artifacts(files, work, …)` **avant**
   `_publish_artifact`, et `qa_loudness(...)` dans `measurements`
   (statuts `silent`/`unmeasured` visibles, jamais tus).
3. Re-mesure fichier + `compare_measurements` : brancher dès que l'artefact
   publié est re-mesurable (ffmpeg loudnorm) ; sinon déclarer
   `unmeasured` honnêtement. Mesures par stem : absentes côté moteur,
   ne pas les promettre.
4. Schéma `audio_bounce_create` (`registry_tools.TOOL_SPECS`) : aligner
   bornes/descriptions sur `validate_bounce_request` (plage ≤ 4 h, types
   stricts). Aucun changement registre/scopes/CLI (outil existant).

### Étape 2 — Agent 01 `soundcraft_session_ops` (socle SoundCraft)
1. Décider : module séparé (recommandé, diff relisible) plutôt que fusion
   dans `soundcraft_tools.py` (+980 lignes non commitées en parallèle).
   Si séparé, il importe des helpers privés de `soundcraft_tools`
   (`_run_cli`, `_parse_run_output`, `_num`…) : figer leurs signatures ou
   les promouvoir en API interne nommée, sinon chaque lot parallèle casse
   l'import en silence.
2. `registry_tools` : `_audio_session_get` → `inspect_session_v2(bundle,
   detail/track_id/clip_id)` (schéma `audio_session_get` += `detail`,
   `track_id`, `clip_id` optionnels) ; `audio_session_create` →
   `create_session_v2` ; `_check_write(audio_session_update)` →
   `validate_operations_v2(ops, ctx=load_validation_context(bundle))`
   **avec ctx réel** (sans ctx, l'approbation redevient forme-seule :
   défaut 6 de l'agent 01) ; `execute_write` → `apply_operations_v2(...,
   expected_session_revision=...)` ; `audio_bounce_create` → `bounce_v2`
   qui appelle l'étape 1 (un seul point d'entrée bounce, pas deux).
3. **Rupture à assumer** : `OPERATION_KINDS_V2` (34 kinds) retire
   `undo`/`redo` du lot et ajoute track/clip/fade ops. Le schéma actuel
   annonce `undo, redo` : soit les conserver comme kinds spéciaux hors
   module (historique snapshots existant), soit les retirer de la
   description+guide dans le même lot. Ne pas laisser l'IA les appeler
   pour recevoir un refus non documenté.
4. Schéma `operations[].items` (`registry_tools`, `additionalProperties:
   false`) : ajouter **tous** les champs des nouveaux kinds (`*_s`,
   pan formats, etc.) sinon refus schéma avant handler. Idem description
   des kinds régénérée depuis la liste figée étape 0, pas recopiée à la main.
5. Limite connue à documenter dans la description : pas de référence
   intra-lot aux IDs créés dans le même lot (bus par nom seulement) ;
   `client_ref` reste à faire, ne pas le promettre.

### Étape 3 — Agent 02 `soundcraft_mixer_ops` (précédence des kinds)
1. **Chevauchement réel** : 8 kinds existent dans session V2 **et** mixer
   (`insert_create/update/delete`, `insert_bypass`, `send_create/update/
   delete`, `automation_set`). Dispatch unique dans l'expand de
   `audio_session_update` : **mixer gagne** pour ces 8 (validation la plus
   stricte : allowlist plugins fermée, params bornés, automation bornée),
   session pour le reste ; `strip_update`, `insert_move`,
   `automation_write_range/clear/ducking` = mixer seul. Un seul
   `OPERATION_KINDS` publié = union dédupliquée.
2. `insert_update` exige désormais `plugin_id` : l'intégrateur **doit**
   vérifier qu'il correspond au plugin réellement dans le slot (lecture
   session via ctx) ou le résoudre depuis l'état — sinon bornes du plugin
   déclaré ≠ plugin réel (trou nommé par l'agent 02).
3. `audio_plugin_list` : enrichir la réponse avec `plugin_catalog()`
   (allowlist + bornes) sans casser les champs actuels (32 plugins moteur) ;
   remonter `warnings` du traducteur dans l'aperçu d'approbation.
4. Avant branchement : confirmer par aller-retour moteur la représentation
   toggles/choix (0/1, index) et les lanes `send_<a-j>_pan/_mute`
   (chaîne d'id non relue) — non vérifiés par l'agent 02. Schéma :
   champs mixer ajoutés à `operations[].items`.

### Étape 4 — Agent 03 `soundcraft_midi_ops`
1. Ajouter `MIDI_OPERATION_KINDS` (22) à l'union figée ; déléguer
   expand/validate à `translate_midi_op`/`validate_midi_operations`
   (résolution `asset_paths` comme `clip_import` ; `midi_export` =
   artefact bundle + publication comme le bounce). Borner la taille
   d'approbation : 1 op peut expandre en 512 commandes, lot ≤ 200 ops —
   documenter/plafonner le total de commandes expandues dans l'aperçu.
2. Lecture notes : **défaut sans outil nouveau** = `audio_session_get`
   avec `detail="midi"` (+ `clip_id`) via `translate_midi_read_op` +
   `analyse_midi_notes`. L'outil `audio_midi_notes_list` proposé exige le
   relèvement `hors_audio` 6→7 (§3, décision Nlox).
3. `plan_ducking_windows` → `audio_ducking_create` (fenêtres auto +
   `quiet_change_db` exposé, P0 agent 04 vague 1) ; ne pas confondre
   ducking moteur (`automation_ducking`/`ducking_automation_create`) et
   ducking ffmpeg dans descriptions/guide. `MidiOpError` attrapée comme
   `SoundcraftError` (même forme).

### Étape 5 — Agent 05 `filmcraft_timeline_ops`
1. **Réconcilier d'abord** : l'arbre sale a déjà enrichi
   `core/read_tools.timeline_get` (transitions/effects/texts paginés +
   totaux/`truncated`, spec serveur alignée). Ne pas brancher
   `timeline_snapshot` en doublon : comparer champ par champ, ne garder du
   module que ce qui manque (clips triés + counts + durée, refus timeline
   inconnue/section illisible, retrait clés chemin) et le garde-fou
   `find_stale_descriptions()`. Corriger la description périmée restante
   (`registry_tools` titres, si toujours présente après gel étape 0).
2. Ripple/roll : **défaut sans outil nouveau** = `clip_trim` gagne
   `mode: "trim"|"ripple"|"roll"` (+ `next_clip_id`, `delta_ms` pour roll)
   dans `server.WRITE_TOOL_SPECS` et `server._operations_for` reconstruit
   le lot `clip.trim`+`clip.move`… via `ripple_trim_operations`/
   `roll_trim_operations` sur l'état courant — le hash du plan porte sur
   les opérations reconstruites exactes, comme les autres outils de plan.
   Alternative (décision Nlox) : outils `clip_ripple_trim`/`clip_roll_trim`
   — verbe `trim` hors `VERBES` fermés et cœur plein : exige nouvelle zone
   budget, pas un ajout libre.
3. État requis : `_operations_for` doit lire l'état (comme
   `effect_update` le fait déjà) ; refus du module → `invalid_argument`
   typé, jamais d'arrondi (roll non entier refusé).

### Étape 6 — Agent 06 `filmcraft_text_ops`
1. Lecture : **défaut** = `timeline_get` renvoie déjà les textes bruts ;
   y ajouter la lecture validée/filtrée (`texts_get`/`text_get` du module,
   ids dupliqués refusés) sous un champ nommé (ex. `texts_validated`) ou
   paramètres `text_id/track_id/position` sur `timeline_get`. Outil
   `text_get` séparé = décision budget (§3).
2. Pré-validation dans `server._operations_for` : `text_update` →
   `validate_text_operation` + `check_text_overlaps` (état courant) ;
   `keyframe_set` → `validate_keyframe_operations` (durée clip lue dans
   l'état) ; `captions_update` → `validate_caption_operations` sur
   l'ensemble après upsert. **Schéma d'abord** : `text_update` actuel
   n'expose ni `reveal/pop_*/opacity` — ajouter ces champs à la spec ou la
   validation ne protège rien d'appelable.
3. Lot captions : `captions_artifact_operations` branché comme
   constructeur d'opérations pour `timeline_apply_operations`/
   `plan_preview` (artefact `yourcut.captions/1` → lot `caption.set`
   atomique) ; warnings non bloquants remontés, jamais tus. Export fond
   vert/alpha : décision Nlox, hors lot.

### Étape 7 — Agent 07 `effectcraft_typed_ops`
1. `effect_catalog` (`core/read_tools`) : joindre `TYPED_OPS_CATALOG`
   (bornes/enums/presets générés de `EFFECT_PARAM_SPECS`) aux entrées
   shake/punch/velocity/reframe, en respectant l'annotation
   posable/rendu déjà ajoutée en parallèle et le cas catalogue bundle
   (contrat builtin jamais écrasé par le bundle).
2. `effect_add`/`effect_update` : les params fins passent déjà par
   `_effect_fine_props()` dérivé de `EFFECT_PARAM_SPECS` — vérifier que
   chaque champ typé y figure avec les bonnes bornes ; valider via les
   dataclasses du module dans `_operations_for` (refus hors bornes avant
   plan, pas de défaut `intensity` deviné quand les params typés sont là).
3. `shake_gros` : **non validé par Nlox** — l'exposer seulement en params
   explicites étiquetés local, ne pas l'enregistrer dans `EFFECT_PRESETS`
   core avant son verdict. Limites (punch sans overshoot, velocity sans
   interpolation, focal fixe) écrites dans le catalogue, pas masquées.

### Étape 8 — Agent 08 `effectcraft_color_ops`
1. `catalog()` → `effect_catalog` (section couleur/reframe) et/ou
   `color_scope_list` ; `parse_unified_request` derrière le plan approuvé
   comme validateur d'entrée (clés chemin libres refusées partout).
2. `color_update` : l'arbre sale l'a déjà étendu (brightness/contrast/
   saturation/temperature/tint/gamma + chroma). Réconcilier avec
   `ColorGradeRequest` : un seul contrat publié, paramètres sans
   équivalent timeline ressortis en `gaps` nommés dans la réponse,
   conflit de nom timeline vs Lumetri documenté dans la description
   (pas de renommage : nom gelé).
3. LUT/match : `to_registry_args()` alimente `lut_apply`/
   `color_match_apply` existants (renforcée) ; décider et documenter
   LUT artefact hors timeline (pas d'effet `lut` timeline — le core sale
   le refuse déjà explicitement) vs lien clip↔LUT (non fait).
4. Reframe : modes timeline via `effect_add` (`reframe_fill`/blur),
   modes autonomes (miroir/cover/outpaint) via le parcours artefact
   existant ; `check_outpaint_available()` en préflight **avant**
   approbation, repli `blur_mirror` jamais étiqueté IA.

### Étape 9 — Transverse (une seule fois, après 1–8)
1. **Registre** `yourcut/mcp/registry.py` : inchangé si aucun outil
   nouveau. Sinon §3.
2. **Scopes** `yourcut/mcp/scopes.py` : inchangés si aucun outil nouveau
   (les surfaces réutilisées gardent scope+approbation actuels :
   SoundCraft write = renforcée, plan FilmCraft/EffectCraft = plan).
   Vérifier `TOOL_APPROVAL` dérivé : tout nouvel outil write canonique
   tombe en renforcée sauf inscription dans `_CANONICAL_PLAN_TOOLS`.
3. **Serveur** `yourcut/mcp/server.py` : `CANONICAL_TOOL_SPECS` vient de
   `registry_tools.tool_specs()` (pas de liste à recopier) ; specs base
   dans `WRITE_TOOL_SPECS`/`read_tools.tool_specs()` ; corriger au passage
   le « 77 outils » restant signalé par l'agent 09 si toujours présent.
4. **Manifeste** : régénérer une fois (`generer_manifeste.py` puis
   `--check` vert), jamais éditer `manifeste.json` à la main ; traiter le
   statut déploiement périmé (`not_deployed` vs live 90) et les 7 méta
   hors manifeste dans le même lot (agents 09/10/12), avec le test associé.
5. **CLI** `yourcut/cli/main.py` : catalogue **généré du registre**
   (`command_catalog()`), donc parité automatique si registre juste ;
   seuls les textes d'aide/`skill` et l'exception `music_analyze` sont
   manuels. Documenter les 7 méta sans commande locale (agent 09) ou
   exposer `device/pairing` (décision produit ouverte).
6. **Guide + connecteur + serveur MCP distant** : tout changement de
   schéma/description/kinds exige, dans le même lot de déploiement, guide
   régénéré (bump version), allowlist connecteur et compteurs
   `CONNECTOR.md` alignés (agents 12 : 101/87 périmés), erreurs/pagination
   (`truncated`, `job_not_found`) ajoutées au guide. Le dépôt MCP distant
   n'est pas dans cet arbre : lot séparé coordonné, pas un push YourCut seul.
7. **Relais/appareil** : capacités dérivées de `TOOL_SCOPES` ; redémarrer
   le relais machine après intégration (le processus en marche charge
   l'ancien code — agent 13) et re-prouver le dispatch, sinon le live
   sert l'ancien contrat avec le nouveau guide.

## 3. Si un outil nouveau est décidé (chaîne complète, aucun raccourci)

Pour chaque nom nouveau, dans cet ordre, même lot :
1. `registry.py` : entrée `_HORS` (zone+scope) + `BRANCHES_HORS_COEUR` +
   relèvement `BUDGETS_HORS_COEUR` et cap dans `valider_registre`
   (ex. `hors_audio` 6→7 pour `audio_midi_notes_list`) ; verbe final dans
   `VERBES` ou exception nommée ; anti-doublon/quasi-homonyme verts.
2. `registry_tools.py` : `READ_BRANCHED` ou `WRITE_BRANCHED`/
   `PLAN_WRITE_BRANCHED` + `HORS_COEUR_BRANCHED` + spec `TOOL_SPECS` +
   handler `_<nom>` (lecture) ou `_check_write`/`execute_write` (écriture).
3. `scopes.py` : `_CANONICAL_READ_TOOLS`/`_CANONICAL_WRITE_TOOLS`
   (+ `_CANONICAL_PLAN_TOOLS` si plan) ; `test_scopes` compteur mis à jour.
4. `server.py` : rien à lister (canoniques importés), mais vérifier
   dispatch/approbation et `valider_serveur_reel()`.
5. CLI : automatique via registre ; vérifier groupe/commande et aide.
6. Manifeste régénéré + `--check` ; parité CLI (agent 09) mise à jour en
   un point daté (83→84…) ; guide serveur + allowlist connecteur + bump.
7. Matrice : aucune ligne reclassée sans preuve d'appel réel (§7).

## 4. Décisions à trancher (défaut recommandé entre parenthèses)

1. Outils nouveaux vs pliage dans l'existant (**pliage**, §2 ; sinon Nlox).
2. `undo`/`redo` SoundCraft conservés hors module ou retirés documentés
   (**conservés** : historique snapshots déjà prouvé).
3. Module session séparé vs fusion `soundcraft_tools.py` (**séparé**).
4. `insert_update.plugin_id` : exigé de l'IA vérifié vs résolu serveur
   (**résolu/vérifié serveur** depuis l'état, jamais cru sur parole).
5. Ripple/roll : `clip_trim mode=` vs outils dédiés (**mode**).
6. Lecture textes/notes MIDI : champs sur outil existant vs outils dédiés
   (**champs**).
7. `shake_gros` dans les presets core : **non** avant verdict Nlox.
8. LUT timeline vs artefact : **artefact documenté**, pas de faux effet.
9. Manifeste `deployment.status` réel + 7 méta : à poser au lot transverse.
10. Cloud `waiting_pairing`, docs 74, heartbeat, HEAD 501 (agent 13) :
    hors branchement des 8 modules, à ne pas mélanger au même push.

## 5. Risques de conflit — arbre sale parallèle (instantané 2026-12-23 02:04 UTC)

`git status` : branche `main...origin/main`, **aucun fichier indexé**
(tout est non commité), l'arbre **bougeait pendant cette mission**
(`manifeste.json` modifié puis propre, `yourcut/web/*` et
`render_export_ops.py` apparus entre deux relevés) : re-relever juste avant
d'intégrer, ne jamais intégrer sur un instantané.

Modifiés (22 puis 26 fichiers, ~+2974/−435 lignes au relevé) — zones de
collision directe avec le plan :
- `yourcut/mcp/soundcraft_tools.py` (+980) — étapes 1–4 : signatures des
  helpers importés par le module 01, `bounce()` déjà corrigé, validate
  avec/sans bundle.
- `yourcut/mcp/registry_tools.py` (+342) — specs audio, `_check_write`,
  `execute_write` : toutes les étapes SoundCraft + transverse.
- `yourcut/mcp/server.py` (+179), `yourcut/core/read_tools.py` (+251),
  `yourcut/core/operations.py` (+260), `yourcut/mcp/effect_render.py`,
  `jobs_render.py` (+312), `craft_adapter_operations.py`, `agent_loop.py`
  — étapes 5–8 : `timeline_get`/`effect_catalog`/`color_update` déjà
  partiellement faits en parallèle, risque de doublon sémantique (pas
  seulement textuel) si on branche les modules sans réconcilier.
- `yourcut/cli/main.py` + `yourcut/cli/tests/test_cli.py`,
  `docs/mcp-quantum/generer_manifeste.py` + `README.md` +
  `AUDIT-CRITIC-LOOP.md`, `yourcut/mcp/README.md`, `relay.py`,
  `yourcut/engines/music/analyze.py` (+ test sécurité non suivi),
  tests partagés (`test_registry_tools`, `test_soundcraft_tools`,
  `test_transition_keyframe_text`, `test_read_tools`),
  `yourcut/web/{app.js,index.html,manifest.webmanifest,service-worker.js}`.

Non suivis : les 8 modules + `text_caption_tools.py` +
`render_export_ops.py` (hors périmètre des 8, ne pas embarquer sans lot),
leurs tests + tests vague2 voisins (`test_parite_cli_vague2`,
`test_securite_vague2`, `test_couleur_reframe_vague2`,
`test_effets_22_preuves`, `test_rendu_export_vague2`, …),
`docs/catalogue/PROGRESS-CRAFT-MCP-CLI.md`, `docs/catalogue/agents-20261223/`,
`docs/catalogue/vague2/`, `docs/mcp-quantum/ERREURS-PAGINATION.md`,
`docs/mcp-quantum-yourcut-staged.patch` (patch non suivi : vérifier qu'il
ne double pas un lot déjà appliqué avant tout `git apply`).

Risques nommés : (a) intégrer par-dessus des lots non commités = conflits
et régressions invisibles aux tests des modules (testés sur arbre ~02:40) ;
(b) doublons fonctionnels déjà livrés en parallèle (timeline, couleur,
bounce) présentés comme nouveaux ; (c) schéma distant/guide déployés avant
le handler appareil (ou l'inverse) = refus ou faux succès live ;
(d) relais en marche sur ancien code ; (e) un push unique mélangeant
8 modules + web + cloud = verdict Claude impossible à attribuer par lot.
Mitigation : gel étape 0, un lot = un commit relisible, ordre §2,
preuves §7 entre chaque lot.

## 6. Revérification Claude — protocole de demande (PROGRESS §3)

**Route Nlox** : Claude teste le MCP Quantum **lui-même** (session Claude
de Nlox, il se connecte lui-même ; aucun agent n'automatise cette
connexion). **Indisponible depuis ici** : cet agent n'a ni session Claude
ni navigateur live — aucun verdict Claude n'est donc émis ni inventé dans
ce rapport. La vérification équivalente lecture seule faite ici est au §6.2,
elle ne remplace pas le verdict Claude.

### 6.1 Demande à préparer par lot intégré+déployé (intégrateur)
1. Pack lisible par lot (jamais deux projets mélangés) : manifeste
   inclus/exclu, aucun secret, commandes exactes ci-dessous ; Claude prouve
   la lecture du pack (nombre de fichiers, noms, un détail connu) avant
   transfert complet. Lien/zip non lu = « non lu ».
2. Annoncer le test live à Nlox avant démarrage (il peut vérifier en direct).
3. Séquence minimale demandée à Claude, dans l'ordre : `ecosystem.guide`
   d'abord ; `tools/list` (comptage + présence/absence des noms du lot) ;
   `ecosystem.whoami` (compte/scopes honnêtes) ; `yourcut.status` +
   `yourcut.device_status` (état appareil dit tel quel) ; un appel lecture
   réel du lot ; si le lot l'autorise, un appel écriture avec approbation
   du contenu exact puis relecture du résultat ; un test négatif
   (sans approbation / hors scope / argument invalide → refus propre).
   Commandes par lot : SoundCraft = session get → update (kind nouveau)
   → get relu → bounce + mesures ; FilmCraft = timeline_get → plan_preview
   ripple/roll/texte → approbation → relecture ; EffectCraft =
   effect_catalog → effect_add typé/couleur → rendu/preview relu.
4. Verdict écrit consigné par l'intégrateur dans PROGRESS §6 : accepté /
   accepté avec réserves listées / refusé avec causes. Réserves =
   correctif immédiat ou tâche du lot suivant, jamais note perdue.
   **Aucun lot clos sans ce verdict** ; compteurs/matrice mis à jour
   uniquement sur verdict + preuves.
5. Timebox : stall sans sortie utilisable → bascule tôt (reprise interne),
   pas d'extension silencieuse ; deux échecs de lecture de pack avec
   formats différents → arrêter de reconditionner, faire en interne.

### 6.2 Vérification équivalente faite ici (connecteur, lecture seule)
Via `custom.quantum-mcp` (guide d'abord, aucune écriture), 2026-12-23
~03:03 CET : guide **v1.24.0** ; `tools/list` **197 outils, 90 `yourcut.*`** ;
`ecosystem.whoami` authentifié, scopes effectifs incluant
`quantum:yourcut:read|write` (identifiants non recopiés) ;
`ecosystem.status` guide 1.24.0, services ok ; `yourcut.status` :
`wired_tools: 83`, appareil lié, 2 appareils ; `yourcut.device_status` :
au moins l'appareil « YourCut (machine Muse) » listé `online: false`
(sortie tronquée, second appareil non lu) — **dispatch réel non prouvé
ici**, cohérent avec les agents 12/13. Noms proposés absents du live :
`audio_midi_notes_list`, `text_get`, `clip_ripple_trim`, `clip_roll_trim`
= False (4/4). Schémas live `audio_session_get/update`, `timeline_get`,
`effect_catalog` = ceux d'avant vague 2 (aucun champ des 8 modules).
Conclusion honnête : le live sert le contrat 83/90 actuel ; rien des
8 modules n'y est visible, ce qui confirme §0.

## 7. Checklist de preuves avant push (intégrateur, par lot puis global)

Par lot : ☐ tests du module verts sur l'arbre gelé ; ☐ tests partagés
touchés verts (`test_registry`, `test_registry_tools`, `test_server`,
`test_scopes`, `test_soundcraft_tools`, `test_transition_keyframe_text`,
tests CLI selon lot) ; ☐ aller-retour moteur réel (SoundCraft :
session→update→relecture→bounce mesuré ; pas seulement traduction pure) ;
☐ rendu/preview relu pour FilmCraft/EffectCraft (pixel/mesure, pas appel
accepté) ; ☐ tests négatifs (sans approbation, hors scope, plugin/chemin/
kind inconnu, params hors bornes) ; ☐ schéma publié = handler (appel via
serveur local, pas seulement fonction directe) ; ☐ parité CLI
(`test_parite_cli_vague2`) ; ☐ sécurité (`test_securite_vague2` relancé
après gel des partagés).

Global avant push unique : ☐ `generer_manifeste.py --check` vert ;
☐ `registry.valider_registre()` + `valider_serveur_reel()` sans erreur ;
☐ compteurs annoncés partout concordants (83/90 ou nouveau total prouvé,
grep des anciens 74/77) ; ☐ guide/allowlist/connecteur alignés si schéma
changé, déploiement MCP distant coordonné ; ☐ relais redémarré et dispatch
re-prouvé, état cloud dit tel quel (`waiting_pairing` ≠ en ligne) ;
☐ matrice : reclassements seulement avec preuve d'appel jointe ;
☐ scan secrets + relecture du diff complet (aucun fichier hors lot,
patch non suivi tranché) ; ☐ verdict Claude du lot consigné (§6.1) ;
☐ verdict appareil réel Nlox pour le lot final ; ☐ PROGRESS §6 mis à jour
par l'intégrateur (pas par les agents de zone).

Non vérifié par cet agent : tout branchement (rien n'est branché), verdict
Claude, appareil de Nlox, cloud appairé, rendu Lumetri/outpainting réel,
mesures audio moteur des lots mixer/midi, génération du guide côté serveur
distant. Aucun push, aucune écriture MCP, aucun secret lu.
