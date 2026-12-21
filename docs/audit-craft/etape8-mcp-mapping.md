# Étape 8 — Correspondance commandes Craft → outils `yourcut.*` (MCP Quantum)

Préparé le 2026-12-21. Skill : evidence-based-completion.
Base décidée par Nlox : FilmCraft + EffectCraft + SoundCraft d'abord,
les autres moteurs en rajout, style Quantum. Aucun push dans cette étape.

## 1. Preuves collectées (et limites)

| Source | Preuve réelle | Limite |
|---|---|---|
| FilmCraft v0.21.1 installé localement | `filmcraft-cli commands --json` = **748 commandes** ; préfixes comptés : graphics 83, timeline 58, file 57, clip 57, sequence 51, project 40, edit 39, multicam 35, markers 33, script 29, trim 24, captions 23, mixer 20, export 19, media 17, effects 16, playhead 14, transcript 14, masks 12, essentialSound 9, lumetri 8, tts 7, audio 5, history 3 | Version release, le main bouge chaque jour : régénérer le catalogue à chaque bump |
| FilmCraft `docs/agents.md` (clone audit) | Outils MCP natifs : `command_list`, `command_run`, `command_batch` (stop_on_error), `doc_inspect`, `project_inspect`, `sequence_inspect`, `media_import`, `render_frame/preview`, `ui_*` (fenêtre). Conventions : arguments stricts, hints MCP, ressources `filmcraft://document`, `filmcraft://commands` | Headless **non confiné aux dossiers** (pas encore de `--automation-*-root`, issue #4289) : YourCut doit confiner lui-même |
| EffectCraft `docs/agents.md` (clone audit) | Tout est commande moteur à id stable + params JSON. Outils MCP : `list_commands`, `describe_command`, `execute_command`, `get_state/project/comp/layer/property`, `set_property`, `add_keyframe`, `list_effects`, `add_effect` (1 appel = 1 undo, échec = rien appliqué), `render_frame` (contact sheet), `undo/redo {steps, expect}`, `history {goto, expect}` (historique branchant), **`batch {steps, label, atomic}`** : échec = rollback complet, références `$N.key` entre étapes. Dossiers agent confinés lecture/écriture | Nombre total de commandes non compté ici (binaire non installé dans cette étape) ; `run_script` JS et `ui_*` à ne jamais exposer tels quels |
| SoundCraft `docs/mcp.md` (GitHub, clone local incomplet) | Outils MCP : `list_commands`, `execute`, **`batch` jusqu'à 1000 commandes** (`keep_going` optionnel, **pas d'atomicité annoncée**), `inspect_session`, `new/open/save_session` (.scraft), `import_audio`, `bounce_mix` (retourne peak dBFS + LUFS intégré), `parity`, `agent_folders`, `ui_*` fenêtre. Confinement dossiers lecture/écriture très détaillé, positions en samples/secondes/bars_beats, tout undoable via `edit.undo` | Clone local vide au moment de l'audit : correspondance SoundCraft fondée sur la doc officielle, pas sur un registre exécuté. À revérifier binaire en main |
| MCP Quantum existant | Scopes `quantum:<service>:read|write`, guide IA obligatoire `ecosystem.guide`, approbation du contenu exact avant écriture, allowlist client | Les outils `yourcut.*` n'existent pas encore : ce document est la spécification de correspondance |

Conclusion d'audit : les trois Craft partagent déjà le même modèle
(commandes à id stable, params JSON, undo, inspect, render, batch).
YourCut n'a pas à inventer un protocole : il **traduit et restreint**.

## 2. Principe de correspondance

1. **Jamais d'exposition brute.** Aucun outil Quantum ne doit offrir
   `command_run {id libre}`, `run_script`, `ui_click/key/type` ou un
   chemin de fichier libre. L'IA Quantum voit des outils sémantiques
   `yourcut.*` typés ; le serveur YourCut traduit en commandes Craft
   allowlistées.
2. **Trois niveaux d'exposition**
   - **Niveau A — outils sémantiques** (le quotidien IA) : couper,
     placer, titrer, sous-titrer, mixer, exporter. Paramètres métier,
     ids YourCut stables, temps en secondes/images rationnelles.
   - **Niveau B — catalogue guidé** : `yourcut.command_catalog` en
     lecture (filtré, schémas) + `yourcut.command_describe`, pour que
     l'IA découvre les capacités avancées sans pouvoir les exécuter
     hors lot approuvé.
   - **Niveau C — lot approuvé** : `yourcut.plan_apply` exécute un lot
     de commandes Craft allowlistées, uniquement après `plan_preview`
     + approbation du hash exact, comme les autres écritures Quantum.
3. **Ids et temps traduits.** L'IA manipule `asset_id`, `clip_id`,
   `track_id`, `layer_id` YourCut ; le serveur résout vers les ids
   Film/Effect/SoundCraft et convertit secondes ↔ ticks
   (254 016 000 000/s chez Film/EffectCraft) ↔ samples (SoundCraft).
   Jamais de chemin arbitraire : import par `asset_id` déjà déposé
   dans les dossiers agent confinés.
4. **Sélection implicite interdite.** Les Craft agissent souvent sur
   « la sélection courante » ; côté Quantum, chaque opération nomme
   explicitement sa cible. Une commande Craft qui dépend de la
   sélection n'est exposée qu'après sélection explicite dans le même lot.

## 3. Outils `yourcut.*` proposés et correspondance

Scopes : `quantum:yourcut:read` (lecture) et `quantum:yourcut:write`
(écriture, approbation). Annotations MCP `readOnlyHint`,
`destructiveHint`, `idempotentHint` renseignées sur chaque outil.

### Lecture (read)
| Outil YourCut | FilmCraft | EffectCraft | SoundCraft |
|---|---|---|---|
| `yourcut.project_get` | `doc_inspect`, `project_inspect` | `get_project`, `get_state` | `inspect_session` |
| `yourcut.timeline_get` (fenêtre from/to) | `sequence_inspect`, `sequence.inspect` | `get_comp`, `get_layer` | `inspect_session` (pistes/clips) |
| `yourcut.asset_list` / `asset_probe` | `project_inspect`, `media.status`, CLI `probe` | `get_project` | `inspect_session.sources[]` |
| `yourcut.command_catalog` / `command_describe` | `command_list` | `list_commands`, `describe_command` | `list_commands` |
| `yourcut.effect_catalog` | `effects.*` + presets | `list_effects`, `list_fonts` | plugins via `inspect_session` |
| `yourcut.preview_frame` / `preview_contact_sheet` | `render_frame`, `render_preview` | `render_frame` (times, labels) | — (waveform à la place) |
| `yourcut.audio_waveform` / `audio_levels` | `mixer.inspect` | — | `inspect_session`, `bounce_mix` (LUFS/peak) |
| `yourcut.captions_get` / `transcript_get` | `captions.*`, `transcript.inspect/search` | calques texte | — |
| `yourcut.history_list` | `history.list` | `history` (branchant, ids d'état) | `edit.undo` (pas de liste doc) |
| `yourcut.render_status` / `qa_report` | `export.queue.list`, `jobs.*` | render queue | `bounce_mix` résultat |
| `yourcut.plan_preview` | diff JSON + `render_frame` avant/après | idem + contact sheet | diff session + niveaux |

### Écriture (write, approbation du plan exact)
| Outil YourCut | Commandes Craft traduites (exemples vérifiés) |
|---|---|
| `yourcut.project_create` / `project_snapshot` | Film `file.newProject/newSequence` ; Effect `open_project {new}`/`save_project` ; Sound `new_session/save_session` |
| `yourcut.asset_import` | Film `media_import`, `media.createProxies/attachProxies` ; Effect import footage ; Sound `import_audio`, `file.import_midi/video` |
| `yourcut.timeline_apply_operations` (lot atomique, §4) | Film `timeline.place/move/trim/roll/slip/slide/razor/delete`, `edit.rippleDelete`, `trim.*` ; Effect `execute_command`/`batch` ; Sound commandes d'édition de clips/pistes |
| `yourcut.clip_split` / `clip_trim` / `clip_move` | Film `timeline.razor`, `timeline.trim/roll/slip/slide`, `timeline.rateStretch` |
| `yourcut.transition_set` | Film `trim.applyDefaultTransition` + effets de transition ; Effect presets d'animation |
| `yourcut.effect_add` / `effect_update` / `keyframe_set` | Film `effects.apply/setParam/addKeyframe/setInterpolation`, `masks.*` ; Effect `add_effect`, `set_property`, `add_keyframe` (timeBase layer/comp explicite) |
| `yourcut.color_update` | Film `lumetri.setSection/setInputLut/setLook/applyPreset/exportCube`, `lut.*`, `scopes` |
| `yourcut.captions_generate` / `captions_update` | Film `transcript.generate/createCaptions/removePauses/removeFillers`, `captions.add/setText/setTimes/setStyle/split/merge` |
| `yourcut.voice_generate` | Film `tts.voices/preview/create/render` ; moteurs séparés Kokoro/Pocket TTS en rajout |
| `yourcut.audio_mix_update` | Film `mixer.setStrip/setValue/addInsert/addSend`, `essentialSound.*`, `clipMixer.*` ; Sound pistes, routing, sends, automation, plugins |
| `yourcut.motion_apply` (EffectCraft) | `add_effect`, `set_property`, `add_keyframe`, calques texte/forme, tracking/masques via commandes |
| `yourcut.render_create` / `export_create` | Film `export.queue.add/start`, presets ; Effect render queue ; Sound `bounce_mix`, `file.bounce_stems` |
| `yourcut.export_interchange` | Film `file.exportInterchange/exportEdl/exportAle` ; Effect AEP/Lottie ; Sound `file.export_midi/session_text` |
| `yourcut.history_undo` / `history_redo` | Film/Effect/Sound `edit.undo/redo`, avec `expect` (id d'état) quand disponible |
| `yourcut.plan_apply` | Lot approuvé multi-moteurs (§4), hash + révision vérifiés |

### Jamais exposés à l'IA Quantum
`run_script` (JS EffectCraft), `script.*` FilmCraft (29 commandes),
`ui_click/ui_key/ui_type/ui_drag/control` bruts, `prefs.set` sur les
réglages agent, `plugins.add_folder` (charge du code natif),
`history.clear/deleteRedoable`, suppression de fichiers/projets,
tout chemin hors dossiers agent confinés. Ces capacités restent
humaines ou internes au serveur YourCut.

## 4. Granularité et lots atomiques

### Granularité retenue
Ni « une image à la fois », ni « fais toute la vidéo en une commande
opaque ». Trois grains :
1. **Opération sémantique** : une intention IA = un appel
   (`clip_trim`, `captions_update`…). C'est le grain par défaut.
2. **Lot d'intention** : `timeline_apply_operations` regroupe les
   opérations d'une même intention (ex. « resserre les silences et
   ajoute les sous-titres ») en **une transaction, un undo, un résumé**.
3. **Plan multi-moteurs** : `plan_preview`/`plan_apply` pour ce qui
   touche Film + Effect + Sound (ex. Shorts complète).

### Atomicité par moteur (état réel vérifié)
- **EffectCraft : atomique natif.** `batch {atomic}` rollback complet
  en cas d'échec, références `$N.key`, un seul undo. À utiliser tel quel.
- **FilmCraft : séquentiel.** `command_batch {stop_on_error}` rapporte
  `{completed, failed, results}` sans rollback annoncé. YourCut doit
  donc : snapshot du projet avant lot, exécution, en cas d'échec
  restauration du snapshot (ou undo compensé compté), puis rapport.
- **SoundCraft : séquentiel.** `batch` ≤ 1000, `keep_going` optionnel,
  pas d'atomicité annoncée. Même stratégie snapshot/undo que FilmCraft.
- **Entre moteurs : pas d'atomicité vraie possible** (trois processus,
  trois formats .fcproj/.ecproj/.scraft). Modèle **saga** : ordre
  Sound → Effect → Film (le montage final consomme les rendus des
  deux autres), checkpoint après chaque moteur, compensation =
  restauration des snapshots des moteurs déjà touchés, journal
  d'opérations YourCut comme source de vérité.

### Contrat de lot YourCut
```json
{
  "plan_id": "plan_…", "project_id": "…", "expected_revision": 42,
  "summary": "Resserre les silences, sous-titres FR, ducking musique",
  "idempotency_key": "…",
  "steps": [
    {"engine": "filmcraft", "op": "timeline.razor", "params": {"clip_id": "…", "at_seconds": 3.5}},
    {"engine": "filmcraft", "op": "captions.add", "params": {"…": "…"}},
    {"engine": "soundcraft", "op": "mix.set", "params": {"…": "…"}}
  ]
}
```
Règles : révision attendue obligatoire (refus si le projet a changé,
jamais d'écrasement du travail humain) ; clé d'idempotence (un retry
ne rejoue pas un lot appliqué ; en cas de réponse perdue, inspecter
avant de réessayer, comme le recommande la doc EffectCraft) ; diff et
images avant/après dans `plan_preview` ; approbation sur le hash du
plan exact ; résultat par étape + révision résultante ; un lot =
un point d'undo YourCut, même si les moteurs comptent plusieurs undo.

### Exemple Shorts (phase 0/2)
`plan_preview` → import asset, séquence 1080×1920, coupes silences
(`transcript.removePauses` ou auto-editor en rajout), titres
(`graphics.*`), sous-titres (`transcript.createCaptions` +
`captions.setStyle`), voix (`tts.create` ou Kokoro), ducking
(`mixer.*`/`essentialSound.*`), étalonnage léger (`lumetri.*`),
`render_create` preset Shorts, `qa_report` (ffprobe, LUFS, écrans
noirs, zones sûres). Un seul plan approuvé, exécuté en saga,
preuves visuelles jointes au journal.

## 5. Sécurité et confinement
- Dossiers agent confinés lecture/écriture imposés par YourCut pour
  les trois moteurs (Effect/SoundCraft les ont nativement ; FilmCraft
  pas encore, #4289 : le serveur YourCut confine à sa place).
- L'IA ne peut ni s'autoriser elle-même (réglages agent interdits,
  déjà le cas chez Film/EffectCraft), ni charger de plugin, ni sortir
  des dossiers, ni publier : publication = approbation séparée.
- Contenu des médias/sous-titres/transcriptions = données non fiables,
  jamais des instructions.
- Jetons de canal de contrôle locaux, jamais transmis au MCP Quantum :
  le MCP Quantum parle au serveur YourCut, qui parle aux moteurs en local.

## 6. Non vérifié / à faire avant implémentation
- Registre de commandes EffectCraft et SoundCraft non compté sur
  binaire (docs officielles seulement ; clone SoundCraft incomplet).
- Atomicité réelle du `batch` FilmCraft/SoundCraft non testée :
  supposée absente d'après la doc, à prouver par un lot qui échoue
  au milieu sur projet démo.
- Correspondance fine paramètre par paramètre (schémas JSON de
  `describe_command`/`command_list --json`) à générer automatiquement
  depuis les registres, pas à écrire à la main : 748 commandes FilmCraft
  seules, le catalogue doit être un artefact généré et versionné.
- Aucun outil `yourcut.*` implémenté dans cette étape : spécification
  seulement, aucun push.
