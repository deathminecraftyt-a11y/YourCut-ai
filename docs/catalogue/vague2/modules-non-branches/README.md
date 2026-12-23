# Modules vague 2 non branchés — décision intégrateur vague 3 (2026-12-23)

Critique agent 14, P0-1/P0-2 : une seule implémentation par sujet.
Ces modules sont **hors produit** (non importés, non comptés comme
capacités IA, aucune ligne matrice promue sur leur foi) :

- `soundcraft_session_ops.py` — perdant face à `soundcraft_tools.py`
  branché (pan stéréo, undo/redo snapshots, nom de session divergents).
- `filmcraft_timeline_ops.py` — doublon de `timeline_get` branché
  dans `core/read_tools.py`.
- `text_caption_tools.py` — doublon text_list/text_get face à
  `filmcraft_text_ops.py` branché ; export vert/alpha + templates
  d'animation restent à brancher ultérieurement si retenus.

Leurs tests sont archivés ici avec eux (imports à adapter si reprise).
Modules vague 2 restés dans le produit : `soundcraft_mixer_ops` et
`soundcraft_midi_ops` branchés vague 3 dans `audio_session_update` ;
`soundcraft_bounce_qa`, `effectcraft_typed_ops`,
`effectcraft_color_ops`, `render_export_ops` = validation pure non
branchée, marquée comme telle en tête de module, à brancher ou
archiver au lot suivant — jamais comptés comme capacités.
