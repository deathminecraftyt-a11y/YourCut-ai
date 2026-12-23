# Vague 2 — Agent 05 : FilmCraft timeline / clips / transitions

Date : 2026-12-23. Base : HEAD `3564f4c`. Aucun push, aucun secret.
Skill lu : `yourcut-edit-sync-nlox` (séparation son/clips, musique
exacte speed=1, cuts à la frame, preuve QA chiffrée — cadre des
preuves ci-dessous). Rapport source : `agent-05-filmcraft-montage.md`.

## Zone touchée (disjointe uniquement)

Fichiers partagés NON touchés : `registry*`, `scopes.py`, `server.py`,
manifeste, `PROGRESS*`. Créés seulement :

- `yourcut/mcp/filmcraft_timeline_ops.py` (nouveau module)
- `yourcut/mcp/tests/test_filmcraft_timeline_vague2.py` (nouveau test)
- ce rapport

## Description périmée : constat puis évolution concurrente

Au démarrage (HEAD `3564f4c`, arbre propre pour ces fichiers) :
`yourcut/mcp/server.py:506` affirmait « le rendu local n'applique pas
encore les transitions » et `registry_tools.py:63` « n'incruste pas
encore les titres » — les deux en zone partagée interdite, donc non
corrigés par cet agent. Le texte corrigé véridique est porté par
`TRANSITION_TOOL_DESCRIPTION_FR` dans le nouveau module, avec
`find_stale_descriptions()` comme garde-fou testé.

**Pendant la mission, un autre agent a corrigé `server.py`** (la
phrase transitions a disparu, description xfade en place vers
`server.py:530+`, et `test_transition_keyframe_text.py` interdit
désormais « n'applique pas encore »). Reste au moment de ce rapport :
`registry_tools.py:63` (titres) toujours périmé — à corriger par le
coordinateur/propriétaire de la zone partagée. Ne pas fusionner le
texte de ce module tel quel si celui de `server.py` couvre déjà le
besoin ; garder le garde-fou.

## Manques comblés dans le module disjoint

1. **`timeline_snapshot(doc, timeline_id=None)`** — `timeline_get`
   (core/read_tools) ne renvoyait ni transitions, ni textes, ni
   effets : l'IA ne pouvait pas relire son montage. Le snapshot lit
   le même document bundle et renvoie clips triés + `transitions`
   (2 clips dans la timeline), `effects` (clip dans la timeline),
   `texts`, `counts`, durée ; clés de chemin disque retirées ;
   timeline inconnue / section illisible = refus explicite.
   Branchement dans `timeline_get`/`server` = coordinateur (partagé).
2. **`ripple_trim_operations(state, clip_id, new_duration_ms)`** —
   ripple absent du catalogue core : construit `clip.trim` +
   `clip.move` des suivants de la même piste (autres pistes
   intactes, dit explicitement), applicables en lot atomique par le
   chemin plan approuvé existant. Refus : clip inconnu, durée ≤ 0,
   au-delà de `source_duration_ms`, transition devenue plus longue
   que le plus petit clip.
3. **`roll_trim_operations(state, clip_id, next_clip_id, delta_ms)`**
   — roll absent aussi : déplace le cut, durée totale préservée,
   `source_in` du suivant avancé de `delta × sa vitesse` exact
   (non entier = refus, jamais d'arrondi). Refus : non adjacents,
   pistes différentes, durée résultante ≤ 0, borne média.
4. **`source_span_ms(clip)`** — span source exact (Fraction) :
   durée timeline × vitesse.

## Preuves exécutées (réelles, cette machine, ffmpeg 9.1)

- `python3 -m unittest yourcut.mcp.tests.test_filmcraft_timeline_vague2`
  → **14/14 OK** (6,4 s), dont :
  - **Transition au rendu** : bundle rouge→bleu 2×2 s, crossfade
    0,5 s ; snapshot avant rendu voit la transition ; rendu
    `RenderEngine` : `transitions.rendered=1`, `refused=[]`,
    xfade `fade` ; frame à 1,0 s rouge pur (R>240, B<15), frame au
    cut 2,0 s mélange ~127/127 (delta 25), frame à 3,0 s bleu pur ;
    durée ffprobe 4,0 s ±0,05 (timeline préservée).
  - `dip_to_color` : refus explicite au plan de rendu (warning
    « non rendue », raison « couleur »), jamais silencieux.
  - Trim/vitesse API existante : `clip.trim` + `clip.set_speed`
    5/4 sur 1600 ms → span source exact 2000 ms ; split à vitesse
    5/4 offset source exact (source_in 1200) ; vitesse 8× au-delà
    du média refusée sans mutation (hash d'état inchangé).
    Constat annexe prouvé : splitter un clip portant une transition
    rompt l'adjacence exigée → refus réel ; retirer la transition
    d'abord.
  - Ripple allonge/raccourcit + undo ; roll +500 ms et roll à
    vitesse 3/2 (delta 400 → +600 ms source ; delta 333 refusé).
- Non-régression ciblée : `test_clip_speed_set` +
  `test_clip_trim_move_source_bound` → **15/15 OK** ;
  `test_transition_render` → **11/11 OK** (24,8 s).

## Non prouvé / restant (honnête)

- Module **non branché** au MCP/CLI (branchement = fichiers
  partagés) : ripple/roll/snapshot ne sont pas encore des outils
  `yourcut.*` appelables à distance. À brancher par le coordinateur
  (ex. `clip_ripple_trim`, `clip_roll_trim`, enrichir
  `timeline_get` via `timeline_snapshot`).
- `registry_tools.py:63` toujours périmé (titres) au moment du rapport.
- MCP en ligne / appareil relais : aucun appel distant fait.
- FilmCraft Rust : non touché, non buildé ; le pont MCP reste le
  bundle core + FFmpeg (cf. rapport agent-05 §1).
- Vitesse au rendu vidéo : prouvée ici au niveau API core/span
  exact ; le rendu `setpts`/`atempo` existant n'a pas été re-rendu
  dans cette mission.
- Arbre de travail partagé très actif pendant la mission (autres
  agents sur `server.py`, `read_tools.py`, `operations.py`…) :
  re-vérifier les numéros de ligne avant fusion.
