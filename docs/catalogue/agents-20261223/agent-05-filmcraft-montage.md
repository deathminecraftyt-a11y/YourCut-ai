# Agent 05/15 — FilmCraft montage : timeline, clips, trim, vitesse, transitions au rendu

Date : 2026-12-23. Lecture seule, aucun code modifié, aucun push.
Base auditée : `~/workspace/YourCut-ai` HEAD `2c08953`, **arbre de travail sale**
(modifications d'autres agents en cours : `yourcut/mcp/registry*.py`, `scopes.py`,
`docs/mcp-quantum/manifeste.json`, nouveau `soundcraft_tools.py`…). Les constats
ci-dessous portent sur le code présent sur disque au moment de l'audit.

## Verdict en une phrase

Le montage de base est **utilisable via MCP** (bundle Python `yourcut/core` +
rendu FFmpeg `yourcut/mcp/jobs_render.py`, **pas** le moteur FilmCraft Rust), et
**les transitions SONT appliquées au rendu local depuis le commit `601e5ba`
(2026-12-22)** — prouvé par tests relancés ce jour. L'affirmation inverse vient
d'une **description d'outil périmée** dans le serveur MCP lui-même (voir §3).
Ce qui n'est pas prouvé ici : le comportement du MCP **en ligne** (74 capacités
annoncées) et de l'appareil relais.

## 1. Architecture réelle (important pour ne pas se tromper de zone)

- Le chemin MCP montage n'exécute **pas** FilmCraft : `yourcut/mcp/server.py`
  et `registry_tools.py` n'importent pas `craft_adapter`. Les écritures passent
  par les opérations typées `yourcut/core/operations.py` (catalogue fermé de
  17 opérations) sur le bundle du projet, le rendu par FFmpeg
  (`jobs_render.RenderEngine`, importé par `server.py:113`).
- FilmCraft natif (`craft/filmcraft`) possède pourtant tout : commandes
  `sequence.applyVideoTransition` / `applyAudioTransition` / `setTransition` /
  `removeTransition` (`crates/engine/src/commands.rs:2934-2960`), modèle
  d'alignement (`crates/edit/src/transitions.rs`), rendu de transitions
  (`crates/render/src/transitions/` : dissolve, wipe, motion, mosaic…),
  trim/roll/slip/ripple (`crates/engine/src/trim.rs`, `rolls.rs`, `slip.rs`,
  `ripple_delete_tests.rs`…). **Rien de tout cela n'est exposé au MCP** :
  `craft_adapter.CraftAdapter` n'est appelé que par
  `agent_loop.execute_craft_calls` (interne, gate signé), aucun outil MCP ne le
  dispatche, et `command_run` brut est explicitement refusé
  (`registry_tools.py:95`, `cli/main.py:10`). La CLI YourCut
  (`tools list/show`, `call`, groupes d'outils) expose les mêmes outils typés
  que le MCP, pas les commandes FilmCraft.
- Conséquence : deux modèles de timeline coexistent (bundle YourCut vs projet
  FilmCraft) sans pont MCP entre eux. Un montage fait dans l'app FilmCraft
  n'est pas lisible/modifiable par les outils `yourcut.*` audités ici, et
  inversement.

## 2. Utilisable via MCP : oui/non par fonction

Toute écriture exige un **plan approuvé hors MCP** (`plan_preview` avec les
opérations exactes + approbation humaine, puis `plan_id/plan_hash/
expected_revision/idempotency_key`) ; `render_create` exige une approbation
renforcée par `approval_request_id`. « Oui » = fonctionnel avec cette friction,
pas autonome.

| Fonction | Outil MCP | Oui/Non | Preuve / limite |
|---|---|---|---|
| Lire la timeline | `timeline_get` | **Oui, partiel** | Clips triés, pistes comptées, durée (`core/read_tools.py:464`). **Ne renvoie ni transitions, ni textes, ni effets** : l'IA ne peut pas relire une transition posée. |
| Catalogue transitions | `transition_catalog` | Oui | 8 kinds : `cut, crossfade, fade_to_black, fade_to_white, dip_to_color, wipe, slide, zoom` (`core/operations.py` TRANSITION_KINDS, vérifié par import). |
| Ajouter un clip | `timeline_apply_operations` (`clip.add`) | Oui, pas d'outil dédié | `clip_id/track_id/asset_id/start_ms/duration_ms` + `source_in_ms`, `source_duration_ms`, `speed_num/den`, `audio_only`. L'asset doit d'abord être importé (`asset_import`, dépôt confiné, sha256 exact). |
| Retirer un clip | `timeline_apply_operations` (`clip.remove`) | Oui, pas d'outil dédié | Retire aussi ses effets et transitions touchantes ; aucun média touché. |
| Couper (split) | `clip_split` | Oui | Offset source exact, y compris à vitesse ≠ 1 (testé) ; offset non entier refusé sans mutation. |
| Trim | `clip_trim` | Oui | `start_ms/duration_ms/source_in_ms/source_duration_ms` ; borne source refusée au-delà si posée. **Pas de ripple/roll/slip/slide** : trim d'un clip ne décale pas les voisins. |
| Déplacer | `clip_move` | Oui | `track_id + start_ms`. Chevauchement vidéo = rendu refusé (voir ci-dessous). |
| Vitesse constante | `clip_speed_set` | Oui | Ratio rationnel exact borné [1/8, 8], durée timeline inchangée, span source = durée × vitesse ; rendu `setpts`/`atempo` (`jobs_render.py:1486,2244`). |
| Rampe de vitesse | `effect_add` kind `velocity_curve` | Oui (effet) | `speed_from/to/mid`, courbe ; rendu segmenté dédié (`effect_render.velocity_*`). Pas un outil vitesse dédié. |
| Poser une transition | `transition_set` | Oui | Upsert par `transition_id`, deux clips adjacents même piste, direction requise ssi wipe/slide, `cut` ⇒ 0 ms, durée ≤ plus petit clip. |
| Retirer une transition | `timeline_apply_operations` (`transition.remove`) | Oui, pas d'outil dédié | Présent dans le schéma d'opérations généré (vérifié par import de `_operation_schema`). |
| **Transition appliquée au rendu** | `render_create` | **Oui (local, prouvé)** | xfade FFmpeg, fenêtre centrée sur le cut, durée de timeline préservée, handles = frames clonées, fondu audio symétrique (`jobs_render.py:17-23,976+,1573`). Types rendus : crossfade→`fade`, fade_to_black/white, wipe/slide+direction, zoom→`zoomin`, cut. **Refusés honnêtement** (coupe franche + warning + `transitions.refused[]`) : `dip_to_color` (aucune couleur modélisée), kind inconnu, clips non adjacents, durée invalide/doublon. |
| Transition audio dédiée (constant_power…) | — | **Non** | Aucun kind audio dans le modèle core ; seul le fondu audio symétrique automatique accompagne la transition vidéo. Les kinds audio existent côté FilmCraft/craft_adapter_operations mais non branchés MCP. |
| Créer piste / timeline | — | **Non** | Aucun `track_create`/`timeline_create` montage (le `track_create` présent est SoundCraft audio). Les pistes sont celles du bundle initial ; convention rendu : piste commençant par `A` = audio, sinon vidéo (`jobs_render.py:923`). |
| Superposition vidéo (2 pistes vidéo, PiP, opacité composée) | — | **Non** | Rendu séquentiel mono-flux vidéo ; chevauchement = erreur `render_not_supported` explicite (`jobs_render.py:940-947`). Trous = noir+silence. |
| Reverse, freeze frame, multicam, nesting | — | **Non** | Absents du catalogue core (17 opérations) et des effets (13 kinds). Existent côté FilmCraft natif, non exposés. |
| Undo/redo, snapshot | `history_undo/redo`, `project_snapshot` | Oui | Approbation renforcée. |
| Rendu complet | `render_create` + `job_status` | Oui | Presets fermés, loudnorm 2 passes, QA ffprobe/décodage/loudness, artefact publié après QA, id+hash sans chemin. Max 500 clips, 7200 s. |

## 3. Le point « transitions enregistrées mais non appliquées » : tranché localement

- Cause historique documentée : `jobs_render.py` ne lisait pas la section
  `transitions` du bundle, graphe en `concat` coupe franche, perte silencieuse
  (`docs/transitions-xfade-2026-12-22/README.md`).
- Corrigé le 2026-12-22, commit `601e5ba` « rendus titres/keyframes/transitions
  xfade branchés » ; preuve mesurée archivée (`preuve.json` : rouge+bleu,
  crossfade 0,5 s, pixel au cut (127,0,126) ≈ 50/50, durée 4,000 s préservée).
- **Mais la description MCP de `transition_set` dit toujours le contraire** :
  « le rendu local n'applique pas encore les transitions »
  (`yourcut/mcp/server.py:505-506`). Même famille de texte périmé pour
  `text_update` dans `registry_tools.py:62-63` (« le rendu local n'incruste pas
  encore les titres ») alors que la spec du même fichier dit l'inverse plus bas.
  Une IA qui lit `tools/list` conclura donc — à tort — que les transitions ne
  sont pas rendues. C'est le correctif n°1, trivial et sans risque.
- Si le MCP **en ligne** ne les applique toujours pas, causes possibles non
  vérifiées ici : version déployée antérieure à `601e5ba`, appareil relais
  hors ligne/ancienne version, `dip_to_color` ou champ legacy
  `clip.transition_in` (explicitement non rendu, warning), clips non adjacents.
  Le `Dockerfile.cloud` copie `yourcut/` et installe ffmpeg : un relais cloud
  reconstruit depuis le HEAD actuel inclurait le xfade.

## 4. Preuves exécutées pendant cet audit (2026-12-23, machine Muse, ffmpeg 9.1)

- `python3 -m unittest yourcut.mcp.tests.test_transition_render` :
  **11/11 OK** (24,6 s) — rendus réels crossfade/wipe, refus dip_to_color,
  3 clips/2 transitions, fondu audio, preuve par pixels.
- `test_clip_speed_set` + `test_clip_trim_move_source_bound` : **15/15 OK**
  (5,4 s) — boucle plan approuvé complète, bornes, undo/redo.
- Import direct du catalogue : 17 opérations, 8 kinds de transition, schéma
  MCP généré aligné (dont `transition.remove`).
- Réserve honnête : le lancement combiné des 3 fichiers a produit **1 échec**
  (`yourcut-approve` usage, `id` manquant) alors que chaque fichier passe seul ;
  interférence entre tests ou modifications concurrentes d'autres agents dans
  l'arbre sale pendant l'audit — non investigué (lecture seule).

## 5. Manques priorisés (pour les agents codeurs, pas faits ici)

1. **P0 — Descriptions d'outils périmées** (`server.py:506`, `registry_tools.py:62`) :
   une IA distante croit les transitions/titres non rendus. Aligner sur le réel
   + test qui interdit « n'applique pas encore » quand le rendu existe.
2. **P0 — `timeline_get` aveugle** : renvoyer `transitions`, `texts`, `effects`
   (sections du bundle) pour que l'IA vérifie son montage sans rendre.
3. **P1 — Vérifier le déployé en ligne** : version du relais/cloud ≥ `601e5ba`,
   test bout en bout MCP distant (poser crossfade → render → frame au cut
   mélangée). Non fait ici : aucun appel MCP distant dans cette mission.
4. **P1 — `dip_to_color`** : ajouter un paramètre couleur au modèle ou retirer
   le kind du catalogue exposé (actuellement posable mais jamais rendu).
5. **P1 — Outils dédiés manquants** : `clip_add`, `clip_remove`,
   `transition_remove` n'existent qu'en opérations brutes dans
   `timeline_apply_operations` (découvrabilité faible pour une IA) ; la
   description du schéma d'opérations (`server.py:317`) omet d'ailleurs
   transition/text/keyframe alors que le schéma les contient.
6. **P2 — Montage pro absent du modèle MCP** : ripple/roll/slip, création de
   pistes/timelines, superposition vidéo/PiP, transitions audio typées,
   reverse/freeze/multicam/nesting. Tout existe dans FilmCraft Rust : décider
   entre étendre le modèle bundle ou brancher réellement `craft_adapter`
   (allowlist déjà écrite dans `craft_adapter_operations.py`, transition typée
   en attente d'allowlist) — aujourd'hui c'est du code mort côté MCP.
7. **P2 — Handles de transition** : fenêtre centrée sur frames clonées, pas de
   vrai média au-delà du cut ; un crossfade sur mouvement figera les bords.
   Documenté, mais à dire dans la description de l'outil.

## 6. Non vérifié explicitement

- MCP en ligne (74 capacités annoncées ; le manifeste local sur disque, en cours
  de modification par d'autres agents, en compte 83) : aucun appel distant fait.
- Rendu sur l'appareil réel de Nlox, transitions combinées à effets/keyframes
  lourds sur les mêmes clips, wipe/slide verticaux en frames.
- FilmCraft natif : lu en source seulement, aucun build/test Rust lancé.
- CLI YourCut : lue en source, non exécutée (les tests MCP couvrent le même
  chemin d'outils).
