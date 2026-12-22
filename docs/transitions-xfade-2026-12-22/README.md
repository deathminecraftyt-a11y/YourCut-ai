# Transitions xfade rendues — 2026-12-22

## Cause du non-rendu

`yourcut/mcp/jobs_render.py` ne lisait jamais la section
`transitions` du bundle (le modèle posé par `transition.set`) : seul
l'ancien champ `clip.transition_in`/`transition` déclenchait un
warning, et le graphe vidéo était un `concat` en coupe franche.
Les transitions du modèle étaient donc perdues **sans même un
warning**.

## Branchement

- `_plan_transitions` lit la section `transitions`, valide chaque
  entrée contre les segments rendus (adjacence, durée ≤ plus court
  clip, direction, doublon) et produit le compte rendu public.
- `_render_pass1` construit une chaîne `xfade` quand au moins une
  transition est rendable (sinon l'ancien `concat`, inchangé).
- Sémantique : fenêtre **centrée sur le cut** (`offset = cut - d/2`),
  **durée de timeline préservée** — titres, captions et pistes audio
  restent synchrones. Handles = première/dernière frame clonées
  (`tpad` clone, d/2 de chaque côté) ; fondu audio symétrique
  (`afade` sortie/entrée sur les demi-fenêtres).

## Types supportés / refusés honnêtement

| kind modèle | rendu |
|---|---|
| `cut` | coupe franche (voulue) |
| `crossfade` | xfade `fade` |
| `fade_to_black` / `fade_to_white` | xfade `fadeblack` / `fadewhite` |
| `wipe` + direction | xfade `wipe{left,right,up,down}` |
| `slide` + direction | xfade `slide{left,right,up,down}` |
| `zoom` | xfade `zoomin` |
| `dip_to_color` | **refusé** : aucune couleur modélisée dans le bundle, pas de noir inventé |
| kind inconnu, direction absente, clips non adjacents/absents, durée invalide ou > plus court clip, doublon | **refusé** |

Tout refus = coupe franche rendue + warning explicite dans le
résultat du job + entrée `transitions.refused[]` avec `reason_fr`.
Le résultat contient aussi `transitions.items[]` (rendues avec nom
xfade). Les transitions d'une autre timeline sont hors périmètre
du rendu demandé (pas un refus). Le champ legacy
`clip.transition_in` reste signalé en warning, non rendu.

Note direction : mapping nom-pour-nom ; en xfade, `wipeleft` révèle
le nouveau clip depuis la droite (mesuré : au cut, gauche = ancien
clip, droite = nouveau).

## Preuve mesurée (`preuve.py` → `preuve.json` + frames PNG)

Rouge 2 s + bleu 2 s, crossfade 0,5 s, 320×240@30, vrai
`RenderEngine` :

- durée ffprobe : **4,000 s** (timeline préservée, pas 3,5 s) ;
- pixel moyen : t=1,0 s (253,0,0) ; t=1,9 s (177,0,75) ;
  **t=2,0 s, au cut : (127,0,126) = mélange ~50/50** ;
  t=2,1 s (76,0,178) ; t=3,0 s (0,0,254) ;
- `warnings: []`, `transitions.rendered: 1`, xfade `fade`.

Tests : `yourcut/mcp/tests/test_transition_render.py` — 11 tests
(plan/mapping/refus + rendus réels crossfade/wipe/dip_to_color
refusé/3 clips 2 transitions/fondu audio), tous verts le
2026-12-22. Régression : `test_jobs_render_export`,
`test_title_render`, `test_keyframes_render`,
`test_render_effects_pro`, `test_transition_keyframe_text` verts.

Non vérifié : rendu sur l'appareil réel, transitions combinées à
des effets/keyframes lourds sur les mêmes clips, wipe/slide
verticaux en frames (mapping testé, rendu horizontal prouvé).
