# Agent 8/15 vague 2 — Texte / captions / templates

Date : 2026-12-23. Arbre partagé : aucun commit/push, aucun fichier
partagé touché (registre gelé, scopes, serveur, CLI,
`registry_tools.py`, `read_tools.py`, `operations.py` étaient déjà
modifiés par d'autres agents — vérifié par `git status` avant et
pendant). Écritures de cet agent, fichiers **neufs** seulement :

- `yourcut/mcp/text_caption_tools.py` (cœur de zone)
- `yourcut/mcp/tests/test_text_caption_tools_vague2.py` (5 tests)
- ce rapport

Base lue : `docs/catalogue/agents-20261223/agent-12-texte-captions.md`.
Contexte honnête inchangé : MCP Quantum unique, 83 dispatch,
matrice 33/1320 prouvée IA. **Rien ci-dessous n'est branché au MCP**
tant que l'intégrateur n'a pas câblé registre/scopes/serveur/CLI :
ne pas annoncer de nouvel outil, dispatch toujours 83.

## Implémenté (dans la zone, prêt à brancher)

### 1. `text_list` / `text_get` — cœur prêt, registre requis

Preuve que le registre est requis (commande réelle) :

```
$ python3 -m yourcut.cli --root /tmp/yc-agent08 --json call yourcut.text_list --args '{"project_id":"yc_vide_agent08"}'
{"error": {"code": "unknown_tool", "message": "Outil hors registre gelé : yourcut.text_list"}}  (exit 1)
$ python3 -m yourcut.cli text --help
usage: yourcut text [-h] [--args ARGS] {update}
```

Donc préparé + signalé intégrateur, comme demandé :
`text_list_from_doc(doc, project_id, track_id/template_id/position,
limit)` et `text_get_from_doc(doc, project_id, text_id)` dans
`text_caption_tools.py`. Lecture pure de la section `texts`,
champs en liste blanche (un champ `chemin_secret` du bundle ne
fuit pas, prouvé par test), tri piste/début/id, pagination
`total/limit/truncated`, filtres en enums fermés, `start_ms/end_ms`
exactes ou `None` si ticks non divisibles (jamais d'arrondi muet),
liste vide = `total: 0` honnête, id absent = refus typé
`text_not_found`. `INTEGRATION_SPECS` dans le module donne les
specs prêtes (scope read, approbation none) pour
`yourcut.text_list` / `yourcut.text_get`.

⚠️ Collision découverte pendant le travail : l'agent 06 a aussi
préparé `texts_get`/`text_get` dans
`yourcut/mcp/filmcraft_text_ops.py` (adossé à
`title_render.parse_bundle_texts`). L'intégrateur doit n'en garder
**qu'un** des deux cœurs pour `text_list/text_get` — le mien apporte
liste blanche + filtres template/position, le sien la validation
par le parseur de rendu. Les deux autres livrables ci-dessous
(export vert/alpha, animation templates) sont sans doublon connu.
Note : `timeline_get` expose déjà `texts` bruts (lot A, agent 02,
non commité) — relecture possible dès maintenant, mais pas l'outil
dédié typé.

### 2. Export captions fond vert / alpha — rendu réel

`render_captions_export(cues, out, mode="green"|"alpha", ...)` +
`build_captions_ass(...)` : style fermé du skill `captions`
(centre des capitales à 71,5 % de la hauteur, police 3,2 %,
contour noir, pop 0,90 → 1,06 → 1,00), mots-clés jaunes optionnels
(mot entier), injection ASS neutralisée, cues chevauchantes
refusées, texte/timing des cues jamais réécrits.

- `green` : fond `#00FF00`, MP4 H.264 yuv420p (incrustation AE).
- `alpha` : ProRes 4444 MOV. Piège prouvé puis corrigé : le filtre
  `ass` sur fond transparent donne alpha 0 partout (texte inclus) ;
  la route livrée rend une matte blanche (même ASS, couleurs
  blanches, contour inclus) + `alphamerge`.

Preuves (commandes réelles, artefacts `/tmp/yc-agent08/proofs/`) :

```
captions_green {... "duration_ms": 2100, "cues": 2, "keywords": ["quantum"], "size_bytes": 35672, "background": "#00FF00", "codec": "h264"}
captions_alpha {... "duration_ms": 2100, "size_bytes": 1196551, "background": "alpha", "codec": "prores_4444"}
ffprobe captions_green.mp4 h264,540,960,yuv420p,63
ffprobe captions_alpha.mov prores,540,960,yuva444p12le,63
```

Pixels relus par test : coin vert pur (R<40, G>200, B<40) ;
alpha coin = 0 et max alpha du texte > 200.

### 3. Animation des 6 templates — rendue

`render_template_animation(template_id, texts, out, fmt, width,
fps, duration_frames, reduced_motion)` : ressorts enter/exit du
template (damping/stiffness/mass, solution analytique
sous-amortie avec overshoot), idle bob, caméra zoom/pan/rotation,
`reduced_motion=True` = fondu seul sans caméra/idle/orbes (comme
déclaré dans chaque template). Durée bornée par le min/max déclaré
du template. MP4 H.264 opaque, en parité avec le PNG statique
(fond plein cadre du template ; **pas** un overlay alpha — limite
déclarée). Réutilise `_template_doc/_template_texts/_parse_color/
_font_path` de `registry_tools` (lecture seule, aucun import
modifié là-bas).

Preuves : les 6 templates rendus à 320×180, ffprobe + diff
frame début/milieu > seuil par test :

```
title-royal-center     h264 105 frames 3500 ms
title-royal-chapter    h264 105 frames 3500 ms
lower-third-royal-glass h264 120 frames 4000 ms
lower-third-royal-pill h264 105 frames 3500 ms
outro-royal-cta        h264 150 frames 5000 ms
outro-royal-credits    h264 150 frames 5000 ms
```

## Commandes réelles par fonctionnalité (existantes)

```
$ python3 -m yourcut.cli --root /tmp/yc-agent08 --json template list
→ total: 6 (title-royal-center/chapter, lower-third-royal-glass/pill,
  outro-royal-cta/credits), source yourcut.templates-catalogue/1, exit 0
$ ... template list --args '{"category":"lower-third"}' → total: 2
$ ... captions get --args '{"project_id":"yc_vide_agent08"}'
→ {"error":{"code":"yourcut_not_linked",...}} exit 1 (refus honnête)
```

Titre ASS prouvé de bout en bout (parse bundle → ASS → ffmpeg →
frame relue) :

```
Dialogue: 0,0:00:00.00,0:00:02.50,YourCutTitle-center,,0,0,0,,{\pos(320,180)\fad(160,160)\fsp3\t(0,240,\fsp0)}Quantum commence
title_frame (640, 360) corner (33, 66, 101) center (28, 43, 75)
ffprobe titre.mp4 h264,640,360,yuv420p,90
```

## Tests

```
python3 -m unittest yourcut.mcp.tests.test_text_caption_tools_vague2 -v
→ Ran 5 tests in 63.855s OK
  (text_list/get, ASS style+mot-clé+injection, export vert+alpha
   pixels, animation 6 templates diff frames, reduced_motion+refus)
python3 -m unittest yourcut.mcp.tests.test_title_render \
  yourcut.mcp.tests.test_title_pop yourcut.templates.test_catalogue
→ Ran 30 tests OK (non-régression zone)
```

## Docstring `text_update` périmée — signalée, non touchée

`yourcut/mcp/registry_tools.py` ~lignes 58-63 dit encore :
« État documentaire branché ; le rendu local n'incruste pas encore
les titres (déclaré, pas un faux succès visuel). » C'est faux
depuis `title_render.py` (titres incrustés en ASS, spec
`text_update` du même fichier le dit déjà). Fichier **partagé et
modifié par un autre agent pendant cette vague** (`git status`
le montre `M`) : non édité ici. Remplacement exact proposé à
l'intégrateur :

> appliquées via plan approuvé comme ``clip_speed_set``. Rendu
> local : titres incrustés en ASS/libass (``title_render``, style
> fermé, reveal pop/mot-par-mot opt-in).

## À brancher par l'intégrateur (rien n'est exposé MCP/CLI)

1. Registre gelé + scopes + serveur + CLI pour `text_list`/
   `text_get` (read) — choisir un seul cœur (agent 06 ou 08).
2. `captions_export_create` (write, approbation renforcée) :
   cues lues dans la section `captions` du bundle (ajouter
   `track_id`), artefact publié dans le bundle comme
   `template_render_create`. Spec prête dans `INTEGRATION_SPECS`.
3. Animation templates : nouvel outil
   `template_animation_create` (write renforcée) **ou** extension
   `template_render_create animated=true` — décision registre.
   Spec prête dans `INTEGRATION_SPECS`.
4. Docstring ci-dessus. Puis dispatch MCP Quantum (83 → +N) et
   matrice à mettre à jour par le coordinateur, pas avant preuve
   de branchement.

## Non vérifié / limites honnêtes

- Aucun branchement MCP/CLI des nouveautés (registre gelé) :
  fonctions prouvées en local seulement.
- Animation templates prouvée à 320 px ; rendu 1080/1920 et
  lisibilité sur l'appareil de Nlox non vérifiés. Police système
  de repli (Inter absente sur cette machine, comme en vague 1).
- Export alpha prouvé en ffprobe/pixels ; import réel dans
  After Effects non testé. Overlay alpha des lower-thirds non
  fait (fond template opaque, déclaré).
- `captions_generate` bout en bout avec provisionnement hôte :
  toujours non vérifié (inchangé vague 1).
