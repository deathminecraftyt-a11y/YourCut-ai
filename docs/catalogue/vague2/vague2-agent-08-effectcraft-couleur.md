# Vague 2 — Agent 08 : EffectCraft couleur / LUT / reframe

- Date : 2026-12-23. Base : rapport agent-13
  (`docs/catalogue/agents-20261223/agent-13-couleur-reframe.md`) +
  skill `quantum-royal-glass-style` lus.
- Périmètre respecté : **module disjoint nouveau uniquement**, aucun
  fichier partagé touché (`registry*`, `scopes`, `server`,
  `operations`, manifeste, CLI intacts), aucun push, aucun secret.

## Livré

### `yourcut/mcp/effectcraft_color_ops.py` (nouveau)

Couche validation/traduction reliant les trois îlots du rapport
agent-13, prête à brancher par le coordinateur :

1. **Couleur** — `ColorGradeRequest` : paramètres bornés repris de
   `LUMETRI_PARAMS` réel (18 paramètres, aucun clamp, bool/NaN
   refusés), presets sobres documentés `neutre_plus`/`chaud`/`froid`
   (résolus en explicite, surchargeables, pas de LUT inventée),
   sections Lumetri fermées. Traductions réelles :
   `to_craft_operation()` → `ColorOperation` FilmCraft
   (`lumetri.setSection` + `effects.setParam`) ;
   `to_timeline_effects()` → opérations `effect.add`
   `saturation`/`brightness_contrast` validées par
   `validate_effect_params` du core, tout paramètre sans équivalent
   timeline ressort en `gaps` nommés (jamais jeté en silence).
   `legacy_color_intensity_factors()` dit honnêtement ce que fait le
   curseur timeline `color` (saturation 1+i, contraste 1+0,2i, ni
   désaturation ni refroidissement possibles).
2. **LUT** — `LutApplyRequest` / `ColorMatchRequest` : `asset_id` /
   `lut_asset_id` / `reference_asset_id` opaques seulement,
   `intensity`/`strength` 0..1, `at_ms` borné comme le schéma
   registre (0..86 400 000, entier), asset = référence refusé.
   `to_registry_args()` produit les arguments exacts de
   `yourcut.lut_apply` / `yourcut.color_match_apply`.
3. **Reframe** — `ReframeRequest` unifié, modes fermés
   `timeline_fill` / `timeline_blur_fill` / `blur_mirror` /
   `blur_cover` / `ai_outpaint`. Champ sans effet dans le mode refusé
   (focal hors timeline, cible en timeline, `blur_sigma` en fill,
   preset hors `nlox_reframe_blur`+blur). Traductions réelles :
   `to_timeline_effect()` (effet `reframe_fill` validé core, preset
   résolu), `timeline_filter_graph()` (`reframe_blur_graph`),
   `to_reframe_plan()` (`plan_reframe` autonome, cible 9:16 paire),
   `autonomous_filter_complex()` (`blur_filter_complex`, miroir
   `vflip`/`vstack`), `check_outpaint_available()` = préflight
   `outpaint_status()` **avant approbation**, statut public sans
   aucun chemin de modèle, repli `blur_mirror` jamais étiqueté IA,
   cohérence temporelle déclarée non garantie.
4. **Sécurité d'entrée** — `parse_unified_request()` fermé
   (`kind` ∈ color_grade/lut_apply/color_match/reframe, aucune clé
   inconnue) ; clés `path`/`file`/`url`/`model_path`/`lut_path`…
   refusées partout (`free_path_forbidden`) ; ids refusant `/`, `\`,
   `..`, espaces et extensions média (`.cube`, `.mp4`, `.onnx`…).
   Erreurs typées `EffectcraftColorError` avec `code` stable.
5. **Découvrabilité + style** — `catalog()` expose bornes réelles,
   presets, modes et écarts honnêtes (conflit de nom
   `yourcut.color_update` timeline vs Lumetri, LUT artefact hors
   timeline sans lien clip↔LUT, miroir/outpainting non posables en
   timeline). `ROYAL_GLASS_TOKENS` : bleu royal `#1D4ED8`/`#3B82F6`,
   verre dépoli 12–24 px, WCAG AA+, aucune mascotte/néon — UI des
   panneaux seulement, jamais les pixels vidéo par défaut.

## Preuves (exécutées)

```
python3 -B -m unittest yourcut.mcp.tests.test_effectcraft_color_ops
→ Ran 20 tests in 0.996s — OK
python3 -B -m unittest yourcut.mcp.tests.test_craft_adapter_operations
→ Ran 13 tests — OK (non-régression voisine)
py_compile module + tests → OK
```

Les 20 tests (`yourcut/mcp/tests/test_effectcraft_color_ops.py`,
nouveau) couvrent : refus chemins/fichiers/clés libres, bornes
Lumetri réelles, preset+surcharge, traduction Craft réelle
(`command_id` du preview), traduction timeline revalidée par le core
+ gaps, curseur legacy, args registre LUT/color_match exacts,
reframe preset/focal/graphe timeline, paramètres sans effet,
plan+graphes miroir/cover réels, préflight outpaint sans fuite de
chemin, catalogue, et **rendu FFmpeg réel** du graphe miroir
(160×90 → PNG 180×320 vérifié ffprobe).

## Non vérifié / reste au coordinateur

- Branchement MCP/CLI (fichiers partagés interdits ici) : exposer
  `parse_unified_request`/`catalog` derrière le plan approuvé,
  trancher le conflit de nom `yourcut.color_update`, décider
  effet LUT timeline vs parcours artefact documenté.
- Aucun rendu Lumetri FilmCraft réel ni outpainting MI-GAN exécuté
  (modèle absent dans l'environnement : préflight testé en statut
  injecté + statut réel lu, refus propre).
- Qualité pixel du miroir non jugée au-delà des dimensions rendues ;
  pas de panneau UI créé (tokens seulement).
