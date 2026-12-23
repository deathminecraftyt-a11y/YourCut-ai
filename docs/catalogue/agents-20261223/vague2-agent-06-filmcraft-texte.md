# Vague 2 — Agent 06 — FilmCraft titres / keyframes / texte / captions

Date : 2026-12-23. Skill lu : `captions`. Rapport source : agent-12.
Aucun fichier partagé touché (`registry*`, `scopes`, `server`,
manifeste, `PROGRESS`, `core/operations`, `read_tools`,
`jobs_render` — lecture seule pour l'API réelle). Aucun push, aucun
secret. Branchement MCP/CLI = coordinateur.

## Livré (module disjoint nouveau)

- `yourcut/mcp/filmcraft_text_ops.py`
- `yourcut/mcp/tests/test_filmcraft_text_ops.py` — **12/12 OK**
  (`python3 -m unittest yourcut.mcp.tests.test_filmcraft_text_ops`).
  Non-régression voisines : `test_title_render` +
  `test_keyframes_render` **22/22 OK**.

## Manques agent-12 corrigés

1. **Pas de `text_get`** → `texts_get(doc, track_id=, position=,
   limit=)` / `text_get(doc, text_id)` : lecture dédiée typée (ms,
   template, reveal/pop/opacity) validée par le vrai parseur de
   rendu `title_render.parse_bundle_texts` ; ids dupliqués refusés
   (invisibles au parseur), absent = refus `text_not_found`.
   Sans doublon : `timeline_get` (lot A, parallèle) renvoie les
   textes bruts ; ceci est la lecture validée/filtrée demandée.
2. **Pas d'application en lot de l'artefact captions** →
   `captions_artifact_operations(artifact, id_prefix="cap")` :
   artefact réel `yourcut.captions/1` de `captions_job.py` →
   lot `caption.set` atomique (plan approuvé existant, prouvé par
   `AtomicHistory.apply_batch` en test). Refus skill `captions` :
   QA warnings zone sûre, QA overlaps, `safe_zone=false`, encre
   > 68 %, ticks/secondes incohérents (> 1 ms), markup ASS.
   Warnings non bloquants renvoyés, jamais tus : fin sur mot de
   liaison, cue > 3 mots (exception `--keep` à confirmer).
   Conversion ticks→ms arrondie au plus proche, chevauchement
   après conversion refusé.

## Écarts prouvés par exécution (avant code) puis refusés avant plan

Prouvé sur `AtomicHistory` réel : le core acceptait (a) deux
captions chevauchantes, (b) `text.set` avec `opacity=0` +
`pop_scale` + `reveal_frames` sans reveal — puis le rendu refusait
`opacity` hors [0,05 ; 1] et ignorait en silence les champs sans
reveal, (c) 100 keyframes `scale=9` — rendu local max scale 4,
64 points/propriété.

- `validate_text_operation` : `pop_*` exige `reveal="pop"`,
  `reveal_frames` exige `reveal="word_by_word"`, `opacity` exige un
  reveal et ≥ 0,05 (borne rendu) ; reste = validation core réelle.
- `check_text_overlaps` : même piste (core) **et** même position
  autre piste (refus rendu ASS), upsert même id exclu.
- `validate_caption_operations` : ids uniques, aucun chevauchement
  (adjacence OK), markup `{…}`/`-->`/contrôles refusé, lot ≤ 1000.
- `validate_keyframe_operations(points, effect_id, clip_id,
  clip_duration_ms)` : propriété rendue (constante core importée),
  `at_ms` dans le clip, doublon (propriété, at_ms), ≤ 64
  points/propriété, scale ≤ `MAX_RENDER_SCALE` importé de
  `keyframe_render`, champs inconnus refusés. Aucun enum recopié.

## Non fait / à décider (honnête)

- Export clip fond vert #00FF00 / ProRes 4444 alpha + `--key-color`
  (cœur du skill pour After Effects) : non implémenté, décision
  Nlox (agent-12 n°3) — pas un manque de validation.
- Animation `template_render_create` (PNG statique déclaré) et
  split/merge/style captions Craft : hors module disjoint, non
  touchés.
- Branchement MCP/CLI (`yourcut.text_get`, outil d'application en
  lot, pré-validation dans `text_update`/`keyframe_set`) :
  fichiers partagés, à poser par le coordinateur en appelant ce
  module ; tant que ce n'est pas branché, les refus ci-dessus ne
  protègent que les appelants du module.
- Non vérifié : rendu sur l'appareil réel de Nlox, artefact produit
  par un vrai `captions_generate` provisionné (format lu dans
  `captions_job.py`, fixture fidèle au schéma).
