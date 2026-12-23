# Agent 13/15 — Couleur / LUT / reframe vertical fond flou / outpainting via MCP

- Date : 2026-12-23 (vague YourCut Craft MCP CLI, demande Nlox)
- Mode : **lecture seule** — aucun code modifié, aucun push. Seul ce rapport est écrit.
- Base lue : `HEAD 2c08953` + arbre de travail **sale** (autres agents en cours :
  `yourcut/mcp/registry.py`, `registry_tools.py`, `scopes.py`, tests MCP,
  `docs/mcp-quantum/manifeste.json`, `soundcraft_tools.py` non suivi…).
  Les constats ci-dessous décrivent l'arbre tel que lu ; revérifier après leur intégration.
- Skill lu : `~/workspace/custom-skills/quantum-royal-glass-style/SKILL.md`
  (bleu royal `#1D4ED8` clair / `#3B82F6` sombre, verre dépoli, WCAG AA+,
  aucune mascotte, aucun néon). Application à cette zone : §7.

## Verdict en une phrase

Le reframe vertical fond flou et la LUT existent et sont prouvés par tests,
mais ils vivent en **trois îlots non reliés** : (1) l'effet timeline MCP
`reframe_fill` (fill/blur_fill, focal, preset) rendu par FFmpeg dans le rendu
timeline, (2) le module autonome `yourcut/reframe` (fond miroir flou supérieur
+ outpainting MI-GAN prouvé) **non branché au MCP ni à la CLI principale**,
(3) la couleur timeline réduite à un seul curseur `intensity`
(saturation/contraste couplés) pendant que la vraie LUT (`lut_apply`,
`color_match_apply`) produit un **artefact séparé hors timeline** et que
l'étalonnage Lumetri complet de FilmCraft n'est exposé que par l'adaptateur
Craft, pas par l'outil MCP `yourcut.color_update`.

---

## 1. État prouvé (ce qui marche, avec preuves)

### 1.1 Reframe timeline via MCP — branché de bout en bout

Chaîne complète, une seule source de vérité :

| Étape | Fichier | Détail |
|---|---|---|
| Catalogue fermé | `yourcut/core/operations.py` `EFFECT_KINDS`, `EFFECT_PARAM_SPECS["reframe_fill"]` | modes `fill`/`blur_fill` seulement ; `blur_sigma` 1–100, `focal_x/focal_y` 0–1 ; refus hors kind / hors bornes, aucun clamp silencieux |
| Preset | `EFFECT_PRESETS["nlox_reframe_blur"]` | `blur_fill`, sigma 24, focal 0,5/0,5 ; résolu en paramètres explicites dans l'état (`_h_effect_add`, `validate_effect_params`) |
| Garde sémantique | `validate_effect_params` | `blur_sigma` sans `blur_fill` = refus explicite (pas de paramètre ignoré) |
| Schéma MCP | `yourcut/mcp/server.py` `_EFFECT_FINE_PROPS`, `_LOGICAL_SCHEMAS`, `_operation_schema()` | `yourcut.effect_add` / `effect_update` exposent preset + paramètres fins ; schéma généré du catalogue core |
| Plan canonique | `yourcut/mcp/write_path.py` `_FLOAT_PARAMS`, `encode_operations`, `project_state_for_plan` | `blur_sigma/focal_x/focal_y` en milli-entiers dans le hash (voir §5 pour les limites) |
| Pont bundle | `yourcut/mcp/agent_loop.py` (dérivation état ↔ bundle, ~l.885 et ~l.1185) | paramètres fins portés, champs d'ancien kind/preset retirés, invalide = écriture refusée |
| Rendu | `yourcut/mcp/jobs_render.py` `_render_pass1` (~l.1487) + `yourcut/mcp/effect_render.py` `reframe_blur_graph` | `blur_fill` : split → fond cover+crop focal+`gblur`+`eq=brightness=-0.08`, avant-plan fit centré, overlay ; `fill` : scale cover + crop `(iw-ow)*focal_x` ; sans effet : fit + pad noir |
| Catalogue lecture | `yourcut/core/read_tools.py` `_FINE_PARAMS["reframe_fill"]` | preset/mode/sigma/focal découvrables par une IA |
| Presets verticaux | `yourcut/export/presets.py` | Shorts/TikTok/Reels 1080×1920 |

Preuve exécutée par cet agent (lecture seule, `PYTHONDONTWRITEBYTECODE=1`) :

```
python3 -B -m unittest yourcut.mcp.tests.test_effets_types_p0.ValidationTest \
  yourcut.mcp.tests.test_effets_types_p0.PlanCanoniquePresetTest \
  yourcut.engines.edit_effects.tests.test_edit_effects
→ Ran 25 tests in 30.823s — OK
```

Le test pixel `test_reframe_fond_flou_sans_letterbox`
(`test_effets_types_p0.py`, source 160×80 rouge|bleu, preset
`nlox_reframe_blur`) prouve coins non noirs + sujet net centré sur un vrai
rendu FFmpeg. Il n'a pas été relancé ici (rendu complet) ; il existe dans la suite.

### 1.2 Module autonome `yourcut/reframe` — meilleur fond flou + outpainting, hors MCP

`yourcut/reframe/core.py` (831 l.), CLI `python3 -m yourcut.reframe`,
README complet. Deux modes 16:9 → 9:16 (cible 9:16 paire forcée) :

- `blur` (défaut) : avant-plan entier centré (1080×608, bandes 656 px),
  `bg_style="mirror"` par défaut (reflet vertical, raccord continu, downscale
  → gblur → upscale lanczos, assombri/désaturé) ou `"cover"` (ancien fond
  zoomé). **Supérieur au `blur_fill` timeline** (pas de couture dure, fond
  moins « zoomé »).
- `ai_outpaint` : MI-GAN 512 Places2 ONNX (28 Mo, MIT code+poids,
  SHA-256 vérifié, téléchargement explicite `--fetch-migan`, jamais
  embarqué/redistribué), avant-plan original recollé exact, init miroir,
  plafond 300 frames, cohérence temporelle **non garantie** (frame par frame).
  Sans modèle/runtime : `OutpaintUnavailable` avant tout fichier, code CLI 3,
  planche « IA indisponible » honnête, repli blur jamais étiqueté IA.
- Preuves livrées : `docs/reframe-2026-12-22/` (fond flou 1080×1920, métriques
  pixel) et `docs/reframe-migan-2026-12-22/` (aperçu MI-GAN 1080×1920, clip IA
  720×1280 12 frames, hashes, licences, candidats écartés Big-LaMa/SD1.5).
  Tests rapportés : 10 OK (rendus FFmpeg réels). Non relancés ici.
- **Non branché** : ni UI, ni CLI principale `yourcut/cli`, ni MCP `yourcut.*`
  (README le dit explicitement). Aucun import de `yourcut.reframe` dans
  `yourcut/mcp/*.py` ni `yourcut/cli/main.py` (vérifié par grep).

### 1.3 LUT / couleur — outils canoniques branchés, mais hors timeline

Registre gelé (`yourcut/mcp/registry.py`, zone B) + adaptateurs
`yourcut/mcp/registry_tools.py`, scopes dans `yourcut/mcp/scopes.py` :

| Outil MCP | Type | Réalité |
|---|---|---|
| `yourcut.lut_list` | lecture | LUT `.cube` assets du bundle seulement (aucun catalogue global inventé) |
| `yourcut.lut_diff_get` | lecture | parseur `.cube` borné `_parse_cube` (3D 2–64, ≤32 Mio, domaine, entrées −1..2 ; 1D refusée explicitement), écart moyen/max |
| `yourcut.color_scope_list` | lecture | scopes mesurés réels (histogramme 32, waveform/parade, vectorscope Cb/Cr, saturation, teintes), échantillon 320 px déclaré |
| `yourcut.lut_apply` | écriture approuvée signée | `ffmpeg lut3d`, `intensity` 0–1 mélangée (`split`+`blend`), artefact MP4/PNG dans le bundle (id+sha256), source intacte (`_apply_cube`) |
| `yourcut.color_match_apply` | écriture approuvée signée | moyenne/écart-type par canal mesurés → LUT affine `.cube` 17³ générée (`_write_affine_cube`) → `lut3d` ; méthode statistique déclarée, pas perceptuelle |
| `yourcut.color_update` | plan approuvé | **seulement** `effect_id/clip_id/intensity` → effet timeline `color` |
| effet timeline `color` | rendu | `eq=saturation=1+intensity:contrast=1+0.2*intensity` (`jobs_render._video_effects`) — un seul curseur, saturation 1→2 et contraste 1→1,2 couplés, impossible de désaturer, d'éclaircir ou de refroidir |

Assets LUT : kind `lut` reconnu partout où il faut (`core/assets.py` sniff
`.cube`, plafond 16 Mio à l'import — noter l'écart avec le parseur 32 Mio,
§5 ; `core/bundle.py`, `mcp/asset_import.py`, CLI import).

### 1.4 FilmCraft (Craft) — le vrai étalonnage existe, pas exposé en MCP timeline

- `craft/filmcraft` : Lumetri complet dans le moteur Rust
  (`crates/engine/src/color.rs`, `crates/project/src/effect.rs`…), sections
  basic/creative/curves/wheels/hsl/vignette, `auto_reframe` saliency
  (`crates/render/src/vfx/temporal.rs`, tests `auto_reframe_follows_the_subject`…).
- Adaptateur Python prêt : `yourcut/mcp/craft_adapter_operations.py`
  `ColorOperation` (`tool="yourcut.color_update"`, `LUMETRI_PARAMS` 18
  paramètres bornés lus du moteur : temperature/tint/exposure/contrast/
  highlights/shadows/whites/blacks/saturation/vibrance/sharpen/faded_film/
  look_intensity/creative_sat/vignette×4), émission
  `lumetri.setSection` + `effects.setParam` par paramètre, précondition
  honnête (effet lumetri présent sur le clip). `ScopesOperation` aussi prêt
  (mais `scopes.read` hors allowlist → aperçu seul, écart typé).
- **Conflit de nom à trancher** : `ColorOperation.tool` vaut
  `yourcut.color_update`, le même nom que l'outil MCP timeline à `intensity`
  seule (`server.py`). Deux sémantiques, un nom : une IA qui lit le guide ne
  peut pas savoir laquelle elle appelle. C'est le point de jonction principal
  de la zone couleur.

### 1.5 CLI

`yourcut/cli/main.py` : parité par construction — groupes générés du registre
(`yourcut <groupe> <action> --args {}`), `call`, `tools list/show`, `catalog`,
`skill`, session JSONL persistante (plan_preview → approve → apply).
Donc `lut_*`, `color_*`, `effect_add` (reframe) sont appelables en CLI dès
qu'ils sont au MCP. En revanche **aucune commande CLI dédiée** couleur/reframe
(pas de `yourcut reframe`, pas de raccourci LUT) et le module
`yourcut.reframe` a sa propre CLI séparée (`python3 -m yourcut.reframe`)
invisible depuis `yourcut --help` / `yourcut catalog`.

---

## 2. Écarts / manquants (par gravité)

### P0 — jonctions qui bloquent une IA de bout en bout

1. **Outpainting et fond miroir invisibles du MCP/CLI principal.**
   Une IA connectée au MCP unique ne peut ni découvrir (`tools/list`,
   `effect_catalog`) ni lancer le meilleur reframe (miroir) ni l'outpainting
   MI-GAN. Le mode timeline `blur_fill` est l'ancien fond « cover ».
   → Brancher `yourcut/reframe` derrière le plan approuvé : soit nouvel effet
   timeline `reframe_fill` enrichi (`bg_style: mirror|cover`, mode
   `ai_outpaint` avec statut modèle), soit outil canonique d'artefact type
   `lut_apply` (asset → artefact 9:16 + aperçu avant/après + mesures).
   Respecter le registre gelé : nom hors cœur à geler proprement, pas d'alias
   sauvage. Le refus `OutpaintUnavailable` doit arriver **avant** la demande
   d'approbation (même patron que captions/voix sans provisionnement).
2. **Couleur timeline = 1 curseur.** Impossible pour une IA de faire un
   étalonnage fin dans la timeline (température, exposition, hautes lumières…)
   ni d'attacher une LUT à un clip : `lut_apply` produit un fichier séparé
   qu'il faut réimporter comme nouvel asset (perte du lien clip↔LUT,
   pas d'intensité modifiable après coup, pas de keyframes couleur).
   → Étendre l'effet `color` en paramètres fins typés (même patron P0-4 que
   shake/reframe : `EFFECT_PARAM_SPECS["color"]`, bornes Lumetri de
   `craft_adapter_operations.LUMETRI_PARAMS`, refus hors kind) **et/ou**
   effet `lut` timeline (`lut_asset_id` + `intensity`) rendu par `lut3d`
   dans `jobs_render`. Trancher le conflit de nom `color_update` (§1.4) :
   soit l'outil MCP adopte les paramètres Lumetri, soit l'adaptateur Craft
   change de nom d'outil.
3. **Pas de mode `fit` ni de fond couleur/dégradé en timeline.**
   `engines/edit_effects.Reframe` connaît `fit` (pad positionné par focal)
   mais le catalogue core ne l'expose pas (`fill|blur_fill` seulement) ;
   sans effet, le rendu fait fit+pad **noir** non paramétrable. Pas de fond
   couleur unie/dégradé (ex. bleu royal Quantum en fond de Short, §7), pas
   de position verticale du sujet en blur (avant-plan toujours centré
   `(H-h)/2`, focal n'agit que sur le fond), pas de safe-zones captions.
   → Ajouter `fit` + `bg_color`/`bg_style` au spec, focal vertical
   d'avant-plan en `blur_fill`.

### P1 — cohérence et découvrabilité

4. **Deux implémentations reframe divergentes** : `engines/edit_effects`
   (`Reframe.filter_complex`, fond cover crop **centré**, labels fixes
   `rf_bg/rf_fg` → collision si deux clips), `mcp/effect_render`
   (`reframe_blur_graph`, crop fond **focal**, labels paramétrés),
   `yourcut/reframe/core` (miroir/cover, géométrie paire). Même nom, trois
   comportements. → Une seule fonction de graphe partagée, les autres
   délèguent ; test de parité pixel.
5. **Catalogue lecture trompeur** : `read_tools.DEFAULT_EFFECT_CATALOG`
   annonce `brightness_contrast`, `saturation`, `crop`, `scale_position`,
   `opacity`, `chroma_key`… qui ne sont **pas** dans `EFFECT_KINDS` donc non
   posables par plan. Une IA qui lit `effect_catalog` croit pouvoir poser
   une saturation ; `effect.add` refusera. → Marquer `posable: false` /
   retirer, ou brancher. Idem `blur` annoncé avec `radius` alors que le
   rendu utilise `intensity*20`.
6. **Pas de presets couleur** : aucun preset d'étalonnage (les presets
   recette Nlox couvrent shake/punch/velocity/reframe, rien en couleur),
   aucune LUT fournie, `lut_list` vide tant que l'utilisateur n'importe pas
   de `.cube`. → 2–3 presets sobres documentés (ex. neutre+, chaud, froid)
   en paramètres fins une fois le P0-2 fait ; ne pas inventer de LUT
   « cinéma » non mesurée.
7. **Scopes non reliés à la décision** : `color_scope_list` mesure, mais
   aucun outil ne propose d'ajustement borné à partir des mesures (boucle
   mesurer → corriger → remesurer à la charge de l'IA, sans garde-fous
   d'écrêtage). L'adaptateur `interpret_scopes` existe côté Craft.
   → Réutiliser ses alertes dans la réponse `color_scope_list`.
8. **CLI** : pas de raccourcis `yourcut reframe …` / `yourcut lut …` ;
   la CLI reframe autonome n'apparaît ni dans `catalog` ni dans le SKILL.md
   généré. → Sous-commande ou mention explicite « hors MCP, module séparé ».

### P2 — finitions

9. `subject_track` + `reframe_fill` : le tracking calcule des offsets avec
   `fill=any(reframe_fill)` mais focal statique et tracking peuvent se
   contredire sans avertissement ; `auto_reframe` FilmCraft (saliency) non
   exposé. Documenter la priorité ou refuser la combinaison ambiguë.
10. Keyframes couleur impossibles (`intensity` refusée dès `keyframe.set`,
    à juste titre tant qu'elle n'est pas rendue animée) : à rouvrir si
    paramètres fins couleur + rendu animé `eq=...:eval=frame`.
11. Aperçu reframe = planche PNG statique ; pas de comparateur interactif,
    pas de scrub, pas de safe-zones (déjà noté dans le README reframe).

---

## 3. Bugs / incohérences relevés en lecture (à vérifier avant correction)

Contexte transmis : « bugs plan_preview reframe focal/preset connus ».
État lu dans l'arbre actuel :

- **Corrigé et testé** : le preset en `plan_preview` cassait le hash canonique
  (flottants non projetés, régression edit Gojo v3) — `_FLOAT_PARAMS`
  (`write_path.py`) couvre `blur_sigma/focal_x/focal_y` et
  `PlanCanoniquePresetTest` passe (relancé ici, OK). Mais le test ne couvre
  que `shake` : **aucun test plan canonique spécifique reframe**
  (preset `nlox_reframe_blur` seul, preset+focal explicite, focal seul en
  `fill`). À ajouter avant de déclarer le bug clos pour reframe.
- **Précision focale** : schéma MCP `focal_x: number 0..1` sans borne de
  précision, mais `write_path._to_milli` refuse >3 décimales dès
  `parse_operations`. Une IA envoyant `focal_x=0.3333` (valide au schéma)
  reçoit un refus `plan_preview` — comportement honnête mais schéma menteur.
  → Publier `multipleOf: 0.001` (ou arrondir en le déclarant) sur
  focal/blur_sigma/intensity dans `_EFFECT_FINE_PROPS` et le catalogue lecture.
- **Preset + surcharge partielle** : `validate_effect_params` fusionne
  preset puis champs explicites, mais l'état stocke `preset` **et** les
  valeurs résolues ; si l'utilisateur change ensuite un champ via
  `effect_update` sans preset, le pont bundle retire les champs absents
  (bon) — en revanche un `effect_update` avec le même preset et un focal
  différent produit un état où `preset=nlox_reframe_blur` ne décrit plus
  les valeurs. Cosmétique mais trompeur pour l'audit. → Retirer `preset`
  de l'état dès qu'une surcharge diverge, ou le documenter comme provenance.
- **`blur_sigma` par défaut fantôme** : `resolve_effect_params` pose
  `blur_sigma=24` même en mode `fill` (défaut legacy) alors que
  `validate_effect_params` refuse `blur_sigma` explicite hors `blur_fill`.
  Le rendu `fill` l'ignore (correct), mais l'état/bundle peut porter un
  sigma sans effet. Mineur, à aligner.
- **Plafond LUT incohérent** : import asset `lut` ≤16 Mio
  (`core/assets.py`) vs parseur `_parse_cube` ≤32 Mio
  (`registry_tools.py`). Une LUT 20 Mio est refusée à l'import mais serait
  acceptée si déjà dans le bundle. → Un seul plafond partagé.
- **`lut_apply` vidéo** : `_apply_cube` réencode en `libx264 crf18
  veryfast yuv420p` et copie l'audio `0:a:0` seulement — perte des autres
  pistes, pas de préservation HDR/10-bit déclarée, pas d'avertissement
  dans la réponse. À déclarer dans `measurements`/description.
- **Fond blur timeline** : `gblur` à pleine résolution 1080×1920 (coûteux)
  là où `yourcut/reframe` downscale avant flou. Perf + qualité de couture
  inférieures au module autonome (cf. P0-1).

Aucun de ces points n'a été reproduit par exécution dans cette vague
(lecture seule) sauf les 25 tests relancés (§1.1) : ce sont des constats de
code, à confirmer par test avant correction.

---

## 4. Proposition d'ordre d'intégration (pour l'agent codeur)

1. Tests plan canonique reframe (preset seul / preset+focal / focal 4
   décimales) + `multipleOf` schéma. Petit, ferme le « bug connu ».
2. Paramètres fins couleur timeline (`EFFECT_PARAM_SPECS["color"]` bornes
   Lumetri) + rendu `eq`/`colorbalance`/`hue` bornés + `color_update`
   enrichi ; trancher le nom avec l'adaptateur Craft. Presets couleur sobres.
3. Effet LUT timeline (`lut_asset_id`+`intensity`, `lut3d` dans
   `jobs_render`, asset confiné hash vérifié) — ou à défaut, documenter
   `lut_apply` → réimport comme parcours officiel dans le guide MCP.
4. Brancher `yourcut/reframe` : `bg_style mirror` dans `reframe_blur_graph`
   d'abord (gain immédiat, aucun modèle), puis outil d'artefact outpainting
   avec statut modèle avant approbation, aperçu avant/après obligatoire,
   plafond frames, `ai_rendered` honnête.
5. `fit` + fond couleur/dégradé + focal vertical avant-plan ; catalogue
   lecture honnête (`posable`) ; CLI `yourcut reframe` ; alertes scopes.

Chaque étape : preuve pixel sur rendu réel (comme
`test_reframe_fond_flou_sans_letterbox`), pas seulement validation.

---

## 5. Style Quantum (skill) — application à cette zone

- **UI seulement, jamais les pixels vidéo par défaut** : le bleu royal
  `#1D4ED8/#3B82F6`, le verre dépoli (`backdrop-filter: blur(12–24px)
  saturate(150–170%)`), les orbes et le ruban concernent les panneaux
  couleur/reframe de l'interface (curseurs, aperçus, planches avant/après),
  clair/sombre, focus visible `2px solid var(--accent)`, WCAG AA+,
  `prefers-reduced-motion`, 390 px sans débordement, aucune mascotte,
  aucun néon violet/rose. Le web actuel est déjà ancré
  (`yourcut/web/styles.css`, `yourcut/theme/quantum.royal.json`,
  `theme-color #1d4ed8`) mais **aucun panneau couleur/LUT/reframe n'existe**
  dans `yourcut/web/` (grep : rien) — à créer dans ce style, pas à côté.
- **Fond de Short** : un fond couleur/dégradé bleu royal translucide est un
  choix d'utilisateur explicite (preset nommé, ex. fond Quantum), jamais le
  défaut silencieux du reframe ; le défaut sûr reste le fond miroir flou
  issu de la source.
- **Planches avant/après** : cadre verre dépoli, libellés lisibles AA+,
  l'information jamais portée par la couleur seule (déjà une règle web),
  mention honnête « IA » / « fond flou » sur l'image elle-même.

---

## 6. Non vérifié / limites de cet audit

- Aucun rendu relancé sauf les 25 tests unitaires cités ; tests pixel
  reframe, LUT (`test_registry_tools`, 33 tests) et reframe autonome
  (10 tests) lus mais non ré-exécutés.
- FilmCraft Rust lu en surface (noms de fichiers/fonctions), pas audité :
  qualité réelle Lumetri/auto_reframe non jugée.
- Arbre sale (autres agents) : `registry.py`/`registry_tools.py`/`scopes.py`
  peuvent bouger sous ce rapport ; les numéros de ligne sont indicatifs.
- Qualité MI-GAN sur vrais clips de Nlox, cohérence temporelle longue,
  vitesse appareil réel : déjà déclarées non prouvées dans
  `docs/reframe-migan-2026-12-22/rapport.json`, non rejugées ici.
- Licence Places2 (données) pour distribution commerciale du modèle :
  réserve connue, décision juridique à Nlox, hors périmètre agent.
