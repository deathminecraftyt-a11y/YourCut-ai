# Vague 2 — Agent 09/15 : couleur / LUT / reframe

- Date : 2026-12-23. Base : `docs/catalogue/agents-20261223/agent-13-couleur-reframe.md`.
- Arbre partagé sale (autres agents) : éditions additives ciblées uniquement,
  aucun commit/push, aucun secret. Fichiers touchés : `yourcut/core/operations.py`,
  `yourcut/core/read_tools.py`, `yourcut/mcp/server.py`, `yourcut/mcp/effect_render.py`,
  `yourcut/mcp/jobs_render.py`, `yourcut/mcp/craft_adapter_operations.py` (doc),
  nouveau `yourcut/mcp/tests/test_couleur_reframe_vague2.py`.
  **Registre gelé non touché** (`registry.py`/`scopes.py` intacts) : aucun nouvel
  outil, les paramètres passent par les outils existants `effect_add`/`color_update`.

## Avant (mesuré par commande)

```
reframe_fill bg_style=mirror  → REFUS champs inconnus=['bg_style']
color temperature=0.5         → REFUS champs inconnus=['temperature']
color saturation_amount=0.0   → REFUS paramètre non valide pour color (autorisés: aucun)
color_update props            → clip_id, effect_id, intensity (+ plan) seulement
```

## Livré

### 1. Reframe fond miroir bout en bout (module supérieur branché timeline)
- `EFFECT_PARAM_SPECS["reframe_fill"]` += `bg_style ∈ {cover, mirror}` ;
  garde : `bg_style` sans `blur_fill` = refus explicite. Défaut `cover`
  (rendus/preset `nlox_reframe_blur` existants inchangés — changer le preset
  casserait le rejeu des journaux approuvés, donc opt-in explicite).
- Schéma MCP dérivé automatiquement (`effect_add`/`effect_update`), types
  logiques `bg_style`/`gamma` ajoutés à `_LOGICAL_SCHEMAS` (le serveur
  refusait de démarrer sans, par conception), catalogue lecture aligné.
- Rendu `effect_render.reframe_blur_graph(..., src_width, src_height)` :
  miroir = reflet vertical haut/bas + vstack + flou quart de résolution
  (repris de `yourcut.reframe`), avant-plan aux dimensions exactes des
  bandes ; `jobs_render` passe les dimensions source du segment. Géométrie
  sans bandes haut/bas ou avant-plan non pleine largeur → repli cover
  documenté. Cover aussi passé en flou quart de résolution (perf agent-13 §3).
- Outpainting MI-GAN : **non branché** (reste module autonome) — voir non-vérifiés.

### 2. Couleur timeline étendue (plus un seul curseur)
- `EFFECT_PARAM_SPECS["color"]` : `brightness`/`contrast` (-1..1),
  `saturation_amount` (0..3), `temperature` (-1 froid..+1 chaud),
  `tint` (-1 vert..+1 magenta), `gamma` (0,1..3). Un paramètre fin rend
  les autres neutres ; sans paramètre fin, défaut legacy intensity
  inchangé (saturation 1+i, contraste 1+0,2i).
- `yourcut.color_update` expose ces paramètres (schéma + handler, avec
  conservation des paramètres existants si aucun fourni, comme
  `effect_update`). Rendu `effect_render.color_filters` : `eq` +
  `colorbalance` ombres/médiums/hautes lumières.
- Schéma honnête : `multipleOf: 0.001` sur les paramètres fins numériques
  (le plan canonique encode en milli-entiers et refuse >3 décimales ;
  le schéma promettait un `number` libre, constat agent-13 §3).

### 3. LUT timeline : refus honnête guidé (pas de faux branchement)
- Poser un effet `lut`/`lut_apply`/`color_lut` refuse désormais avec le
  parcours réel : `yourcut.lut_apply` (artefact MP4/PNG depuis asset `.cube`,
  intensity 0..1) puis réimport, ou effet `color` timeline. Raison du
  non-branchement : un `lut_asset_id` timeline exige un type de paramètre
  chaîne hors du système de specs (numérique/enum), la résolution d'asset
  confiné au rendu et un mélange d'intensité en graphe — chantier registre
  partagé, à décider par le coordinateur. Le parcours artefact existant
  est prouvé (`test_lut_apply`, `test_lut_list_et_diff` verts).

### 4. Conflit de nom `color_update` : tranché par documentation, pas renommage
- `ColorOperation.tool = "yourcut.color_update"` dispatché vers FilmCraft
  (`lumetri.setSection`) via l'allowlist du registre sémantique par
  (outil, moteur, commande) : renommer casserait le chemin exécutable
  (test `test_lumetri_values_never_silently_dropped`). Docstring ajoutée
  désambiguïsant : serveur MCP = timeline locale (unités signées, FFmpeg) ;
  adaptateur Craft = Lumetri FilmCraft (échelle -100..100). La
  désambiguïsation est le moteur cible, jamais le seul nom.

## Preuves (commandes réelles)

- Nouveau `test_couleur_reframe_vague2` : **7 tests OK** (23,4 s) —
  validation/gardes, schéma MCP + catalogue, plan canonique
  (encode + projection milli), pixels de vrais rendus bundle FFmpeg.
- Mesures pixel (source 320×180 bande blanche en haut, cible 180×320,
  couture y=110) : juste au-dessus de la couture (y=104) **cover R=0,
  miroir R=136** (raccord continu), sujet net y=118 R=255 les deux.
- Couleur : gris 0x808080 + `temperature=1` → RGB **(149,128,107)** ;
  rouge + `saturation_amount=0` → **(73,75,72)** (gris, impossible avant) ;
  legacy `intensity=0` sans paramètre → rouge inchangé.
- CLI réelle : `yourcut --scope quantum:yourcut:write effect add --args
  '{...,"bg_style":"mirror"}'` et `color update --args
  '{...,"temperature":0.8,"saturation_amount":0.0}'` passent la validation
  des champs et s'arrêtent à la porte `plan_approval_required` (comportement
  voulu, aucun champ inconnu). `yourcut catalog` liste `color update`.
- Non-régression : `test_effets_types_p0` Validation+PlanCanonique+PontEtSchema
  8 OK ; pixel `test_reframe_fond_flou_sans_letterbox` OK ;
  `test_read_tools` OK (17 avec le pixel) ; `test_craft_adapter_operations`
  13 OK ; `test_lut_apply` + `test_lut_list_et_diff` OK.

## Coordination

- Agent 08 vague2 a livré en parallèle `effectcraft_color_ops.py` (module
  disjoint, traduction Lumetri → timeline avec `gaps` nommés). Complémentaire :
  ici le branchement timeline réel. Attention coordinateur : ses `gaps`
  « sans équivalent timeline » pour temperature/tint/gamma sont désormais
  périmés côté timeline locale.
- `brightness_contrast`/`saturation` du lot B (agent 03) coexistent avec les
  paramètres fins de `color` (mêmes noms/bornes) : `color_update` est le
  chemin étalonnage unifié, les kinds séparés restent posables.

## Non vérifiés / restants

- Outpainting MI-GAN toujours invisible MCP/CLI principal (outil d'artefact
  à geler au registre : décision coordinateur/Nlox, statut modèle avant
  approbation). Idem mode `fit` + fond couleur/dégradé timeline.
- LUT attachée à un clip (lien clip↔LUT, intensité modifiable) : non fait,
  refus guidé en place (voir §3).
- Plan complet plan_preview → approbation humaine → apply → render via CLI
  sur un vrai projet : non exécuté ici (porte d'approbation prouvée,
  plan canonique prouvé en test, rendu bundle prouvé en test).
- Qualité visuelle miroir sur vrais clips de Nlox, 1080×1920 réel, appareil :
  non testés (mesures sur sources synthétiques 180×320/160×160).
- Presets couleur sobres (neutre+/chaud/froid) : non ajoutés côté timeline
  (agent 08 les a côté traduction Lumetri) ; keyframes couleur toujours
  refusées à la pose.
- Suite complète du dépôt non relancée (arbre partagé en mouvement) :
  seules les suites de la zone ci-dessus.
