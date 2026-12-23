# Agent 12/15 — Texte / captions / templates / titres (MCP + CLI)

Date : 2026-12-23. Lecture seule (aucun code modifié, aucun push ; seule
écriture = ce rapport). Skill lu : `~/workspace/custom-skills/captions/SKILL.md`.
Arbre de travail déjà modifié par d'autres agents à l'arrivée
(`yourcut/mcp/registry*.py`, `scopes.py`, tests…) : non touché, les
constats ci-dessous valent pour l'état lu ce jour.

## Preuves exécutées (CLI locale, racine vide `/tmp/yc-agent12`)

- `python3 -m yourcut.cli --root /tmp/yc-agent12 --json template list`
  → `total: 6`, `source: yourcut.templates-catalogue/1`, `truncated: false`.
  Les 6 : `title-royal-center`, `title-royal-chapter` (title),
  `lower-third-royal-glass`, `lower-third-royal-pill` (lower-third),
  `outro-royal-cta`, `outro-royal-credits` (outro), tous v1.0.0,
  formats 16:9 / 9:16 / 1:1, props fermées (ex. eyebrow/title/subtitle).
- Filtre catégorie prouvé : `template list --args '{"category":"title"}'`
  → `2 ['title-royal-center', 'title-royal-chapter']`.
- `captions get --args '{"project_id":"yc_vide_agent12"}'` sur racine
  vide → refus honnête, exit 1 :
  `{"error":{"code":"yourcut_not_linked","message":"Aucun projet YourCut lié dans la racine locale."}}`
  Aucun faux succès, aucune liste vide inventée.
- Groupes CLI présents : `template {list,render_create}`,
  `captions {generate,get,update}`, `text {update}`.

## Surface MCP de la zone

| Outil | Scope | État lu |
|---|---|---|
| `yourcut.template_list` | read | Catalogue réel validé, filtre `category` enum fermé + `limit` ; catégorie inconnue / limit 0 refusés (tests `test_registry_tools.py`) |
| `yourcut.template_render_create` | write + approbation | PNG **statique** état final publié dans le bundle ; animation ressort **non rendue, déclarée** dans la description |
| `yourcut.captions_get` | read | Lecture des cues du projet ; refus `yourcut_not_linked` sans projet (prouvé ci-dessus) |
| `yourcut.captions_update` | write, plan approuvé | `action=set/remove`, `caption.set/remove`, idempotent, plan_id/hash/revision/idempotency_key exigés |
| `yourcut.captions_generate` | write + approbation | faster-whisper local (`engines/captions`), artefact JSON du bundle, **rien appliqué à la timeline** ; sans provisionnement hôte `YOURCUT_CAPTIONS_PYTHON`/`YOURCUT_CAPTIONS_MODEL_DIR` → refus `engine_unavailable` avant approbation, rien téléchargé |
| `yourcut.text_update` | write, plan approuvé | `action=set/remove`, `text.set/text.remove`, section `texts` du bundle, chevauchement même piste refusé, template/position en enums fermés, texte ≤ 500 |

Alias registre : `template_catalog → template_list`,
`template_render → template_render_create` (`yourcut/mcp/registry.py`).

## Titres : rendu réel, style fermé

`yourcut/mcp/title_render.py` incruste les titres du bundle en ASS/libass
après concat (avant : stockés/validés jamais rendus, perte silencieuse —
corrigé, preuves frames dans `docs/titres-rendu-2026-12-22/`).
Style fermé, aucun libre : centre exact 50 %/50 %, texte blanc royal
82 % sur cartouche verre `#0F172A` 45 %, `top` 12 %, `lower_third` 70 %,
tailles dérivées du template (104 px titre / 60 px lower-third à 1080).
Opt-ins bornés : `reveal: "pop"` (sans fondu, échelle/overshoot/easing
fermés) et `reveal: "word_by_word"` (20 images, opacités bornées).
Refus honnêtes : texte trop long pour la zone sûre, chevauchement même
position, titre hors timeline, injection ASS neutralisée.
Tests dédiés : `test_title_render.py`, `test_title_pop.py`,
`test_tracking_word_text.py`, `test_transition_keyframe_text.py`
(68 tests comptés avec captions/templates, non relancés ici : lecture seule).

## Captions vs skill `captions`

Conforme : `yourcut/captions/captions_job.py` applique le skill —
majuscules, 2-3 mots, ponctuation conservée, jamais à cheval sur
phrase/virgule/pause ni finir sur mot de liaison, milieu des capitales
à 71,5 %, police 3,2 %, largeur max 68 % mesurée sur l'encre réelle au
pic du pop 1,06, zone sûre Shorts (haut 8 %, droite 16 %, bas 25 %),
zéro warning exigé (exit non nul sinon), `--keep` anti-découpage de
nom, recalage offset/échelle/durée cible, quantification frames 30 fps.
Sorties : `words.json`, `captions.json` (ticks, style, QA),
`captions.srt`, `captions.vtt`. Preuve phase 0 du 2026-12-21 :
53 mots, 29 captions, largeur max 67,9 %, zéro warning.
Au rendu projet : sidecar SRT ou incrustation optionnelle selon preset
(`jobs_render.py`, repli honnête « Sous-titres non incrustés » si le
filtre `subtitles` échoue, jamais silencieux).

Écarts avec le skill (à décider, pas des bugs cachés) :
1. **Pas d'export clip séparé fond vert #00FF00 ni ProRes 4444 alpha**
   (le cœur du skill pour After Effects) : YourCut produit
   JSON/SRT/VTT + incrustation/sidecar, aucun `captions_green.mp4` /
   `captions_alpha.mov`, pas de `--key-color` mots-clés jaunes.
2. `captions_generate` ne pose pas les cues sur la timeline : artefact
   seulement, application via `captions_update` cue par cue (plan).
   Pas d'outil « appliquer l'artefact captions en lot ».
3. Côté Craft (`craft_adapter_operations.TextOperation`) : sous-titre
   exécutable (`captions.add`), mais style par piste non émis
   (`captions.setStyle` vise une piste entière — avertissement explicite,
   bon comportement) et titre graphique = écart registre
   (`graphics.newText` refusé sauf reclassification) ; le titre local
   passe par `text_update` + `title_render`, pas par Craft.
   Pas de split/merge/style captions exposés en MCP (existent en
   commandes Craft internes `captions.split/merge/setStyle`).

## Asymétries / manquants relevés

- Pas de `text_get`/`text_list` : on peut créer/retirer un titre mais
  pas relire la section `texts` par un outil dédié (contrairement à
  `captions_get`). Une IA doit passer par l'état projet général.
- `template_render_create` = image fixe ; l'animation des templates
  (entrée/sortie) n'est rendue ni en PNG animé ni en clip, seulement
  déclarée non rendue. Les titres timeline, eux, sont animés (ASS).
- Police Inter absente sur la machine de preuve : repli Arial/sans-serif
  système (déclaré dans `docs/titres-rendu-2026-12-22/README.md`).
- Non vérifié par cet agent : rendu titres/captions sur l'appareil réel
  de Nlox, lisibilité sur vraie vidéo animée, `captions_generate` bout
  en bout avec provisionnement hôte, parité MCP Quantum distant
  (81 `yourcut.*` annoncés) pour ces 6 outils précis.

## Verdict zone

Zone saine et honnête : catalogue fermé prouvé (6), refus typés sans
projet ni moteur, plans approuvés pour toute écriture texte, rendu
titres réel à style fermé, captions conformes au skill sauf l'export
vert/alpha. Priorités suggérées : (1) `text_get`, (2) application en
lot de l'artefact captions, (3) décider vert/alpha si Nlox monte encore
dans After Effects, (4) animation template ou retrait explicite de la
promesse « motion ».
