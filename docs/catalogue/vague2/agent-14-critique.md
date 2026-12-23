# Agent 14/15 vague 2 — Critique adversariale (lecture + tests seulement)

Date : 2026-12-23, fenêtre d'observation **02:03–02:08 UTC** (03:03–03:08 CET).
Base : HEAD `3564f4c`, arbre partagé **en mouvement pendant la critique**
(21 fichiers modifiés au départ → 44 + 81 entrées `git status` à la fin ;
l'intégrateur corrigeait en direct). Aucun code produit modifié par cet
agent, aucun commit, aucun secret lu. Rapports relus :
`docs/catalogue/vague2/agent-01..10` + diff complet + modules non suivis.

⚠️ Conséquence méthodologique : plusieurs constats ci-dessous ont été
**corrigés pendant l'observation** (section « Corrigés en direct »). Les
P0/P1/P2 restants sont ceux encore vrais à 02:08 UTC, revérifiés par
commande juste avant rédaction. Tout chiffre « 83 outils » des rapports
01–10 est déjà périmé : **85 outils** à 02:08 (text_list/text_get
branchés par l'intégrateur), manifeste régénéré `--check` vert.

## Verdict

Le travail branché (lots A/B, SoundCraft typé, rendu/export, couleur,
sécurité music_analyze) tient globalement : suites ciblées vertes,
refus honnêtes réels. Les risques sont à l'**intégration** : deux
vagues parallèles ont produit des implémentations concurrentes des
mêmes sujets avec des sémantiques divergentes, ~4 300 lignes de modules
disjoints non branchés côtoient le code branché sans marqueur
machine-lisible, et trois failles d'approbation/vérité subsistent dans
le code branché (preset utilisateur mutable après approbation, batch
« annulés » non prouvés, interchange « rien écrit » faux).

## P0 — bloquant intégration

### P0-1. Deux implémentations SoundCraft P0 divergentes dans le même arbre
- `yourcut/mcp/soundcraft_tools.py` (branché, rapport agent-01) vs
  `yourcut/mcp/soundcraft_session_ops.py:1-60` (1 126 l., 0 import
  produit). Sémantiques **incompatibles** :
  - pan stéréo `-0.5` → `[-1.0, 0.0]` (tools, agent-01 §2) vs
    `[-1.0, 0.5]` (session_ops docstring l.17) ;
  - undo/redo : snapshots `audio/history/` + ops `undo`/`redo`
    (tools) vs **retrait** des ops undo/redo + snapshot avant
    `replace` seulement (session_ops l.22-25) ;
  - nom de session : `session.pointer.json` (tools:247) vs
    `session.meta.json`/`display_name` (session_ops l.26-29).
- Même pattern ailleurs : `filmcraft_timeline_ops.py:1-25` duplique
  `timeline_get` relisible déjà branché dans `core/read_tools.py` et
  affirme encore « server.py dit que le rendu n'applique pas les
  transitions » (faux depuis le lot agent-02) ;
  `effectcraft_color_ops.py:1-20` affirme « color = un seul curseur »
  (faux depuis agent-09, ses `gaps` temperature/tint/gamma sont
  périmés, agent-09 l'avait signalé) ; `text_caption_tools.py`
  (787 l.) doublon de `filmcraft_text_ops.py` pour text_list/get
  (l'intégrateur a choisi filmcraft, registry_tools.py:1153-1155,
  mais le perdant reste dans l'arbre sans marqueur d'abandon).
- **Correctif exact** : avant tout commit, l'intégrateur choisit UNE
  implémentation par sujet et supprime (ou déplace hors `yourcut/mcp/`
  vers `docs/catalogue/`) les perdantes :
  `soundcraft_session_ops.py`, `filmcraft_timeline_ops.py`,
  `text_caption_tools.py` (partie text_list/get ; export vert/alpha +
  animation templates à conserver si branchés), et réconcilie
  `effectcraft_color_ops` gaps. Ne jamais brancher session_ops par
  « remplacement » sans re-prouver pan/undo/nom : les tests des deux
  côtés passent avec des attentes opposées, donc « tests verts » ne
  tranche rien.

### P0-2. Modules disjoints non branchés présentables comme livrés
À 02:08 UTC, 0 import produit (grep) pour :
`effectcraft_color_ops` (632 l.), `effectcraft_typed_ops` (409),
`filmcraft_timeline_ops` (336), `soundcraft_bounce_qa` (434),
`soundcraft_midi_ops` (887), `soundcraft_mixer_ops` (689),
`soundcraft_session_ops` (1 126) = **4 513 lignes** + leurs tests.
Leurs docstrings disent honnêtement « prêt à brancher », mais rien
dans le code (ni `__all__` d'état, ni registre) n'empêche un rapport
de synthèse de les compter comme capacités IA. C'est exactement le
faux succès que la matrice 33/1320 interdit.
- **Correctif exact** : soit brancher (registre+scopes+serveur+CLI+
  manifeste+guide, même lot), soit exclure du commit produit. Dans
  les deux cas, ne promouvoir aucune ligne matrice sur la foi de ces
  modules. `soundcraft_midi_ops`/`mixer_ops`/`bounce_qa` sont des
  candidats légitimes au branchement (pas de doublon branché) ;
  les autres sont des doublons (P0-1).

## P1 — faux succès / approbation / sécurité

### P1-1. Preset utilisateur : l'approbation ne lie pas le contenu
`render_create`/`render_batch_create` approuvent `preset_id=user-*`
(serveur server.py:~1916, registry_tools `_check_user_preset_exists`),
mais le job re-résout le store à l'exécution
(`jobs_render.py:728 resolve_render_preset(self.root, ...)`).
Entre approbation et job, `preset_delete`+`preset_create` (ou édition
du store) sous le même id change dimensions/débit/loudness rendus
**sans nouvelle approbation**. De plus `resolve_render_preset`
(jobs_render.py:176-215) ne borne rien : contre-preuve exécutée,
store avec `width=100000,height=100000,video_bitrate_mbps=99999` →
résolu tel quel (`DeliveryPreset.__post_init__`,
`yourcut/export/presets.py:48-58`, ne borne ni dimensions ni débit ni
codec) ; doublons d'id dans le store : le premier gagne en silence.
`_dimensions` (jobs_render.py:975-985) renvoie les dimensions du
preset sans plafond (le schéma borne width/height explicites à 7680,
pas ceux du preset).
- **Correctif exact** : (a) figer dans les params approuvés le preset
  résolu (ou son sha256) et vérifier l'égalité dans le job, refus
  `preset_changed_since_approval` sinon ; (b) borner dans
  `resolve_render_preset` : width/height ∈ [16,7680] pairs,
  bitrates/loudness dans les bornes de `preset_create`, codec ∈
  catalogue, id dupliqué → `preset_store_corrupt`.

### P1-2. Batch : « annulés (rollback) » affirmé sans preuve
`registry_tools.py` execute_write render_batch_create (~l.2200) :
`render_canceller(job_id)` est appelé et le job est compté
`cancelled` **quel que soit le retour**. Or `JobManager.cancel`
(jobs.py:1100) est coopératif : job `running` → « Annulation
demandée… », job terminal → renvoyé tel quel (peut être `succeeded`).
Contre-preuve exécutée (starter en échec à l'item 1, canceller
renvoyant `status=succeeded`) : message produit =
« annulés (rollback) : ['job_0'] ; annulation impossible à vérifier :
aucun » — faux. Le test agent-07 prouve le rollback avec un starter
injecté, pas l'annulation réelle d'un job running.
- **Correctif exact** : inspecter le retour du canceller ;
  `cancelled` seulement si `status == "cancelled"`, sinon
  `cancel_requested`/`already_terminal` listés séparément dans le
  message `render_batch_partial_failure`.

### P1-3. Interchange apply : « rien écrit » faux + clips non bornés
- Ordre d'exécution registry_tools.py:2481-2515 : l'artefact est
  **publié dans le bundle** (`_publish_artifact`, l.2490) avant
  `_apply_interchange` (l.2507). Si l'apply échoue, l'erreur dit
  « Application refusée, rien écrit » (`_apply_interchange`,
  ~l.1880) alors que `exports/art_*.json` + sidecar existent.
- `_interchange_apply_plan` (~l.1725) ne valide que `duration_ms>0`
  et la correspondance média. Contre-preuve exécutée : plan accepté
  avec `start_ms=-5000`, `source_in_ms=-2000`, `speed=inf`, et deux
  pistes nommées `V1` (une vidéo, une audio) → clips négatifs et
  piste dupliquée transmis à `save_bundle` (qui refuse peut-être,
  mais alors P1-3a s'applique ; non prouvé par agent-07, apply testé
  seulement en OTIO propre).
- **Correctif exact** : valider dans `_interchange_apply_plan` :
  `start_ms>=0`, `source_in_ms>=0`, `0<speed<=16` fini, noms de
  piste uniques et cohérents avec kind ; appliquer AVANT de publier
  l'artefact, ou corriger le message (« artefact publié, timeline
  non appliquée »).

### P1-4. Manifeste régénéré mais mensonger sur le déploiement
À 02:08 : `generer_manifeste.py --check` vert, 85 outils, ancienne
description transitions disparue, pan_left présent — mais
`docs/mcp-quantum/manifeste.json:76` dit toujours
`"status": "not_deployed"` alors que YourCut est déployé (guide
v1.24.0). Le générateur porte le commentaire « PÉRIMÉ » mais émet
quand même la fausse valeur ; tout consommateur du manifeste lira
« non déployé ». De plus le manifeste local (85) diverge du live
(83 dispatch + guide v1.24.0) jusqu'à redéploiement + bump guide :
ne pas annoncer text_list/text_get comme utilisables par une IA
avant preuve live (tools/list distant).
- **Correctif exact** : poser le statut réel dans le générateur dans
  le même lot que la régénération (déjà listé ERREURS-PAGINATION
  §5.2, non fait), bump GUIDE_VERSION + connecteur + preuve live
  avant toute annonce.

### P1-5. Descriptions/docstrings encore fausses dans le code branché
- `registry_tools.py:45-48` : preset_create « le rendu reste au
  catalogue fermé » — faux depuis agent-07 (user-* rendables).
  Même phrase l.4152 (note d'un autre outil, à vérifier).
- `relay.py:18-20` : « manifeste régénéré et `--check` vert » —
  était faux pendant l'essentiel de la vague (dérive prouvée
  02:03, exit 1), vrai seulement depuis la régénération de
  l'intégrateur ; la docstring ne doit pas affirmer un état
  d'exécution.
- `effect_add`/`effect_update` (server.py:566-575) : schéma = union
  de tous les paramètres fins (51 propriétés) + enum de tous les
  presets, sans contrainte par kind. Contre-preuves : le core refuse
  (`blur`+`gain_db`, `blur`+preset velocity) mais seulement au
  plan_preview ; le schéma publié promet des combinaisons refusées.
  Idem `color_update` : `intensity` requis alors qu'avec un
  paramètre fin elle est **ignorée** (contre-preuve :
  `resolve_effect_params('color',1.0,{'temperature':0})` ==
  `intensity=0` ; description server.py:~631 ne le dit pas).
- **Correctif exact** : corriger les deux docstrings ; ajouter à la
  description effect_add « paramètres fins valides uniquement pour
  le kind qui les déclare (voir effect_catalog), refus au
  plan_preview sinon » ; color_update : « intensity ignorée si un
  paramètre fin est fourni » ou rendre intensity optionnelle.

## P2 — robustesse / tests qui ne prouvent pas assez

### P2-1. Tests instables sous arbre partagé (prouvé, pas théorique)
- `test_read_tools`+`test_music_analyze_securite` : 4 échecs / 6
  runs (`test_not_linked_and_invalid_bundle` l.363) pendant que
  l'intégrateur landait le correctif project_list ; vert ensuite.
  Les « suites vertes » des rapports 01–10 valent pour un instant
  d'un arbre que 15 agents modifiaient : à re-prouver sur arbre
  figé avant commit.
- `test_registry_tools`+`test_transition_keyframe_text` : 1 erreur
  `OSError: Directory not empty: '.yourcut-mcp'` au teardown sur
  2 runs (job écrivant pendant le cleanup TemporaryDirectory),
  43 tests OK au second run. Flakiness réelle à corriger (attendre
  les jobs / ignorer le cleanup), sinon CI rouge intermittente.

### P2-2. Harnais 83 (agent-06) : « ok » surévalué sur 3 outils
74 ok + 9 refus honnêtes, mais comptés ok : `publish_create`
(paquet local seulement, aucune publication), `render_batch_create`
(jobs morts avec le processus one-shot, achèvement non prouvé),
`job_cancel` (job déjà terminé). Le rapport le dit, mais le titre
« 83/83 » invite à la surlecture. Aucune ligne matrice ne doit être
promue sur ces trois preuves. Le harnais reste valable comme preuve
de dispatch + approbations.

### P2-3. timeline_get : sanitisation par nom de clé seulement
`core/read_tools.py:178-187 _sanitize` retire les clés
path/token/secret… mais laisse les **valeurs** : contre-preuve,
`{"params":{"note":"/home/.../secret.txt ...","nested":{"label":
"/etc/passwd"}}}` ressort tel quel dans effects/texts. Les textes
sont renvoyés au niveau projet (pas de timeline_id) : une IA lisant
la timeline A voit les textes de B (limite déclarée agent-02, mais
à rappeler dans la description de l'outil, absente).
- **Correctif** : filtrer aussi les valeurs ressemblant à des
  chemins absolus, ou whitelist de champs comme text_caption_tools ;
  mentionner « textes = section projet » dans la description.

### P2-4. SoundCraft history/pointer : symlinks non refusés
`soundcraft_tools.py:312-342` : `_history_files` suit les symlinks
(`is_file()`), `_history_push` copie la session (symlink possible
vers hors bundle) dans l'historique, `_history_restore` copie le
snapshot (symlink possible) sur la session après inspect moteur.
Bundle importé/partagé hostile = lecture/écriture hors racine via
`audio/` symlinké. Même famille : collision de noms sanitisés
(`Mix/Test` vs `Mix-Test` → même fichier, create_session l.445-457
écrase puis supprime l'ancien).
- **Correctif** : refuser symlink sur `audio/`, session, history et
  snapshots (comme music_analyze), suffixer le fichier session par
  un hash court du nom exact.

### P2-5. Divers vérifiés
- `multipleOf: 0.001` (server.py `_effect_fine_props`) : honnête
  vis-à-vis du plan milli-entier, mais les validateurs JSON Schema
  externes rejettent parfois 0.29 (flottant) ; à tester côté client
  MCP réel avant de le promettre.
- CLI `anyOf` : le shim agent-04 et le registre intégrateur
  coexistent encore dans l'arbre ; vérifier que le shim est retiré
  (le commentaire registry_tools.py:236-239 dit qu'il l'est) pour
  éviter double source.
- Matrice : MD 33 vs JSON 10 prouvées, 57 écarts (agent-06 §3) —
  toujours non réconciliés ; `test_registry` verrouille l'ancien
  JSON. Ne pas régénérer le MD depuis le JSON (perte de preuves).

## Corrigés en direct pendant la critique (ne pas re-signaler)
Vérifiés faux à 02:03, vrais à 02:08, par l'intégrateur :
1. Manifeste en dérive (`--check` exit 1, ancienne description
   transitions, 83 outils) → régénéré, vert, 85 outils.
2. `pan_left`/`pan_right` absents du schéma MCP → présents
   (registry_tools.py:1271) + description pan/undo à jour.
3. `anyOf` music_analyze/asset_scene_list CLI seulement → dans les
   specs MCP (registry_tools.py:240-246).
4. `validate_operations` sans bundle (approbation demandée pour
   track_input matériel/bus fantôme — contre-preuve exécutée :
   acceptés avant approbation) → `bundle=bundle`
   (registry_tools.py:2235).
5. `project_list` racine vide → `yourcut_not_linked` → liste vide
   `total:0`, racine absente garde le refus (read_tools.py:457-520).
6. text_list/text_get `unknown_tool` → branchés (85 outils), cœur
   filmcraft choisi explicitement.

## Preuves exécutées par cet agent
- `generer_manifeste.py --check` : exit 1 (02:03) puis OK 85 outils
  sha256:d4293a0d… (02:08) ; `not_deployed` toujours présent l.76.
- Sondes schéma : effect_add 51 props, preset enum complet,
  color_update required inclut intensity, pan_left absent puis
  présent, anyOf absent puis présent.
- Contre-preuves core : preset/param d'un autre kind refusés au
  core ; intensity color ignorée avec param fin.
- Contre-preuves SoundCraft : track_input « Microphone USB »,
  send bus fantôme, insert_update params 999 acceptés par
  `validate_operations` sans bundle (avant correctif intégrateur).
- Contre-preuves interchange/preset/batch/sanitize : voir P1-1..3,
  P2-3 (sorties citées).
- Suites ciblées (mémoire serrée, séquentiel) :
  `test_parite_cli_vague2`+`test_securite_vague2` 37 OK (0,26 s —
  noter : très léger, surtout refus/mock, pas de rendu) ;
  `test_rendu_export_vague2`+`test_couleur_reframe_vague2` 16 OK
  (25 s, rendus réels) ; `test_registry_tools`+
  `test_transition_keyframe_text` 43 OK au 2e run (1 erreur
  teardown au 1er) ; `test_read_tools`+
  `test_music_analyze_securite` 24 OK après stabilisation
  (4 échecs/6 pendant le landing intégrateur).
- Imports produit des 9 modules disjoints : grep (P0-2).

## Non vérifié
- MCP Quantum live (guide/tools/list distants, déploiement du
  manifeste 85), appareil de Nlox, relais/cloud, Windows/macOS.
- Suite complète du repo (arbre en mouvement + mémoire) ; SoundCraft
  moteur réel non relancé ici (preuves agent-01 relues, pas rejouées).
- Les modules disjoints P0-2 : lus en docstring + grep d'imports,
  pas audités ligne à ligne (ils ne sont pas branchés ; audit
  complet seulement si l'intégrateur décide de les brancher).
- État après 02:08 UTC : l'intégrateur continuait ; revérifier
  P1-1..P1-5 avant commit, certains ont pu être corrigés depuis.
