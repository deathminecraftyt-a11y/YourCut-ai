# Vague 2 agent 07 — EffectCraft shake/punch/velocity/reframe typés (2026-12-23)

Skill lu : `motion-design-premium` (caméra vivante visible, punch-in aux
transitions, jamais de tremblement gratuit, overshoot/ressort). Rapport
agent-06 relu : shake/punch/velocity/reframe déjà posables et prouvés
pixel, presets core `nlox_shake_small/medium`, `nlox_punch_drop/small`,
`nlox_velocity_u`, `nlox_reframe_blur` ; manques notés : pas de shake
gros, punch monotone sans overshoot, velocity sans interpolation,
reframe focal fixe. Aucun fichier partagé touché (registry*, scopes,
server, manifeste, PROGRESS, core/*, jobs_render), aucun push.

## Livré (module disjoint nouveau)

- `yourcut/mcp/effectcraft_typed_ops.py`
- `yourcut/mcp/tests/test_effectcraft_typed_ops.py` (17 tests)

### Couche typée complète, sans défaut deviné
Dataclasses gelées `ShakeParams(amplitude_px, frequency_hz, decay, seed=0)`,
`PunchParams(peak_pct, decay)`,
`VelocityParams(speed_from, speed_to, curve="u", speed_mid)`,
`ReframeBlurParams(blur_sigma=24, focal_x=0.5, focal_y=0.5)` (mode figé
`blur_fill` : cette classe ne pose pas le fill crop-zoom).
Tous les champs rendus sont explicites : fini les défauts legacy
`intensity` (shake 8+28×i, punch +45×i %). `velocity curve="u"` exige
`speed_mid` explicite (le core le devinerait), hors `u` il est refusé
(paramètre ignoré = refus, jamais no-op silencieux).

### Refus hors bornes, source unique
Validation déléguée à `core.operations.validate_effect_params`
(`EFFECT_PARAM_SPECS` : shake 0,5–120 px / 1–30 Hz / decay 0–30 /
seed entier 0–999999 ; punch 0,5–150 % / decay 0,5–30 ; velocity
0,125–4 ; reframe sigma 1–100, focal 0–1), relevée en
`EffectTypedError`. Aucune constante recopiée, aucun clamp.
Refusés et testés : hors bornes chaque champ, booléen, chaîne,
NaN/inf, seed flottant, courbe inconnue, intensity hors [0,1],
canvas/durée invalides, shake dont l'overscan dépasserait 1,60× sur
le canvas visé (garde `effect_render` existante, bord révélé refusé).
Bornes exactes acceptées (testées).

### Presets méthode Nlox
`shake_petit` / `shake_moyen` / `punch_drop` / `punch_petit` /
`velocity_u` / `reframe_fond_flou` : valeurs **lues** dans
`EFFECT_PRESETS` core (jamais recopiées — si la recette core change,
les factories suivent), clé `preset` conservée pour la traçabilité
dans l'état approuvé, overrides validés (ex. `shake_moyen(seed=7)`).
`shake_gros` **nouveau** : 18 px (≈1,8× le moyen), 15 Hz, decay 7
(~10 % restant après ~10 frames à 30 fps), overscan ~1,05× en
1080×1920. Honnête : **non validé par Nlox à ce jour** et non
enregistré dans `EFFECT_PRESETS` core — traduit en paramètres
explicites sans clé `preset` (un nom inconnu serait refusé par le
core), `label="nlox_shake_large (local)"` côté appelant seulement.
Dispatcher `preset(name, **overrides)` : nom inconnu ou override hors
champ = refus clair.

### Traduction vers les effets existants vérifiés
- `to_operation(effect_id, clip_id, intensity=0.5)` → opération
  `effect.add` du chemin plan approuvé, validée dès la construction ;
  test appliqué dans `AtomicHistory` (clip + shake gros + velocity U
  + reframe) avec état explicite vérifié.
- `to_filters()` / `to_setpts_filter()` / `to_audio_graph()` /
  `to_graph()` délèguent à `yourcut/mcp/effect_render.py` existant ;
  égalité stricte testée contre les fonctions directes. Aucun nouveau
  rendu, aucune promesse EffectCraft Rust (308 effets toujours hors
  MCP, cf. agent-06).
- `TYPED_OPS_CATALOG` : descriptif généré depuis `EFFECT_PARAM_SPECS`
  (bornes/enums/presets), prêt pour le coordinateur qui branchera
  registry/server/scopes (zones partagées interdites ici).

## Preuves exécutées

- `python3 -m unittest yourcut.mcp.tests.test_effectcraft_typed_ops`
  → **17 tests OK** (1,4 s), dont rendu FFmpeg réel du shake gros
  (testsrc2 360×640, filtres du module : >1000 pixels bougent entre
  frames 0 et 3, 4 coins sans bord noir).
- Non-régression : `test_effets_types_p0` + `test_montage_effect_kinds`
  → **21 tests OK** (15,4 s, rendus pixel existants inclus).

## Non fait / non vérifié (honnête)

- Branchement MCP (registry/scopes/server/manifeste) : interdit à cet
  agent, à faire par le coordinateur avec `TYPED_OPS_CATALOG`.
- `shake_gros` non validé par Nlox (valeurs extrapolées de la
  recette petit/moyen) ; à enregistrer dans `EFFECT_PRESETS` core
  seulement après son verdict.
- Limites agent-06 inchangées : punch sans overshoot/rebond ressort,
  velocity sans interpolation d'images, reframe focal fixe sans suivi,
  shake sans direction/rotation. Ce module les documente, ne les
  masque pas.
- Rendu complet via `jobs_render`/plan approuvé de bout en bout non
  relancé ici (couvert par les tests pixel existants ci-dessus) ;
  appareil réel et MCP déployé non vérifiés.
