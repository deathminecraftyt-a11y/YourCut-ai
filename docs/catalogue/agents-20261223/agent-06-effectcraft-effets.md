# Agent 6/15 — EffectCraft / effets MCP (lecture seule, 2026-12-23)

Skill lu : `motion-design-premium` (ressorts/overshoot, caméra vivante visible,
événement visuel 0,4–0,9 s, mesure avant livraison). Aucun code modifié, aucun push.
État du dépôt audité : commit `2c08953` (2026-12-23 00:55 UTC).

## Verdict en une phrase

Le catalogue MCP annonce **22 effets**, mais seuls **13 sont posables** par une IA
(`yourcut.effect_add`/`effect_update`, plan approuvé) et rendus par le moteur local
FFmpeg ; **9 entrées du catalogue sont un piège** (annoncées, refusées à la pose),
et les **308 effets EffectCraft** (Rust) ne sont **pas** exposés à l'IA par ce
catalogue — le seul pont déclaré, `yourcut.motion_apply`, n'est pas branché au
serveur MCP.

## Sources vérifiées

- Catalogue : `yourcut/core/read_tools.py` `DEFAULT_EFFECT_CATALOG` (l. 248-302),
  servi par `yourcut.effect_catalog` ; un bundle peut le remplacer via
  `catalogs/effects.json` (donc un bundle peut annoncer n'importe quoi — voir manques).
- Pose : `yourcut/core/operations.py` `EFFECT_KINDS` (l. 104-113, 13 kinds),
  `EFFECT_PARAM_SPECS`/`EFFECT_PRESETS` (l. 119-157), opération `effect.add`
  (l. 385-399) ; schéma MCP `yourcut/mcp/server.py` `effect_add`/`effect_update`
  (l. 523-543), enum = mêmes 13 kinds.
- Rendu : `yourcut/mcp/jobs_render.py` `_video_effects` (l. 2127-2222),
  chaîne de base velocity/reframe (l. 1480-1506), audio (l. 2225-2267) ;
  `yourcut/mcp/effect_render.py` (shake/punch/velocity/reframe typés),
  `keyframe_render.py`, `title_render.py`.
- EffectCraft Rust : `craft/effectcraft/docs/effects.md` + `README.md` :
  **308 effets, 3 283 paramètres, 280 GPU, 307 « implemented », 1 partial**
  (`ec.sim.ccparticleworld`). Adaptateur : `yourcut/mcp/craft_adapter.py`
  (sous-processus `effectcraft-cli exec`, allowlist, gate d'approbation).
- Preuve exécutée par cet agent (lecture seule) :
  `python3 -m unittest yourcut.mcp.tests.test_montage_effect_kinds
  yourcut.mcp.tests.test_render_effects_pro` → **7 tests OK** ;
  comptage programmé : catalogue 22, posables 13, non posables 9 (liste ci-dessous),
  aucun posable hors catalogue.

## Les 22 effets du catalogue, un par un

Légende preuve : **Pixel** = test de rendu réel avec assertion sur les frames
(FFmpeg, skip si absent) ; **Chaîne** = test sur la chaîne de filtres seulement ;
**Code** = branche de rendu présente, aucun test pixel dédié trouvé dans
`yourcut/mcp/tests/` ; **Refusé** = `effect.add` rejette le kind.

### Posables et rendus (13)

| Effet | MCP | Rendu réel | Preuve | Limites / écarts catalogue |
|---|---|---|---|---|
| `fade_in` | oui, intensity | `fade` vidéo + `afade` audio, durée 0,2+1,8×intensity (≤ dur/2) | Code | Pas de durée explicite posable ; fondu linéaire (skill : jamais d'animation linéaire — acceptable pour un fondu, pas pour un mouvement) |
| `fade_out` | oui, intensity | idem, calé en fin de clip | Code | idem |
| `zoom` | oui, intensity | zoom **statique** 1+0,5×intensity, crop centre | Code | Aucun zoom animé par l'effet lui-même ; l'animé passe par keyframe `scale` (et alors l'effet zoom est ignoré, l. 2132). Pas de point focal |
| `color` | oui, intensity (+ `yourcut.color_update`) | `eq` saturation 1+i, contraste 1+0,2i | Code | Un seul bouton : pas de luminosité/teinte/température/LUT posables |
| `shake` | oui, typé : preset `nlox_shake_medium/small`, amplitude_px 0,5-120, frequency_hz 1-30, decay 0-30, seed | overscan proportionnel + crop sin/cos déterministe (seed), refus si overscan > 1,60× | **Pixel** (`test_effets_types_p0.test_shake_preset_bouge_sans_bord_noir`) | Le meilleur de la zone. Manque : direction/axe, shake rotationnel, courbe autre qu'exp |
| `punch_zoom` | oui, typé : preset `nlox_punch_drop/small`, peak_pct 0,5-150, decay 0,5-30 | scale eval=frame 1+pic·exp(-decay·t), crop centre | **Pixel** (`test_punch_pic_puis_retour`) | Pas d'overshoot/rebond (skill : pop 0,3→1,15→1) : décroissance monotone, pas de point focal |
| `rotation` | oui, intensity seule | rotate angle·exp(-4t), overscan 1,14×, fond noir | Chaîne (`test_render_effects_pro`) | `angle_deg` lu au rendu mais **non posable** (absent des specs) : en pratique ±6° selon intensity ≥/< 0,5, decay figé. Coins noirs possibles si angle fort via bundle |
| `velocity_curve` | oui, typé : preset `nlox_velocity_u`, speed_from/mid/to 0,125-4, curve linear/u/ease_in/ease_out/ease_in_out | setpts inverse quadratique exacte par segment (8 segments), audio segmenté atempo | **Pixel** (`test_velocity_u_duree_preservee_centre_lent`) | Pas d'interpolation d'images (ralenti = frames répétées), pas de courbe libre multi-points, `speed_mid` seulement en `u` |
| `flash` | oui, intensity… ignorée | `eq brightness=0,22·exp(-18t)` **figé** | Chaîne | **Intensity sans effet** : ni amplitude, ni durée, ni couleur réglables. À corriger ou documenter |
| `whip` | oui, intensity… ignorée | crop décalé 90 px·exp(-12t) + gblur sigma 5, **figés** | Chaîne | **Intensity sans effet**, pas de direction (gauche/droite/vertical), pas de motion blur directionnel réel |
| `reframe_fill` | oui, typé : preset `nlox_reframe_blur`, mode fill/blur_fill, blur_sigma, focal_x/y | fill = scale+crop focal ; blur_fill = graphe split fond flou + sujet fit | **Pixel** (`test_reframe_fond_flou_sans_letterbox`) | Focal fixe (pas de suivi animé hors subject_track), pas de fond couleur/dégradé |
| `subject_track` | kind posable, **mais seed non posable** | passe tracking (template matching), crop recentré ; refus honnête sans seed | **Pixel** (`test_tracking_word_text` : centroïde mesuré, e2e) | `seed_x/y/w/h` seulement via params du bundle, refusés par `effect.add` (specs vides) et absents du catalogue → une IA MCP seule ne peut pas le rendre utile. Incompatible velocity/vitesse ≠ 1, ≤ 60 s/clip, pas de modèle visage |
| `blur` | oui, intensity | `gblur sigma=intensity×20` | Code | Catalogue annonce `radius` 0-100 : **paramètre trompeur**, la pose n'accepte que intensity. Pas de flou directionnel/radial/tilt-shift |

### Annoncés au catalogue mais NON posables (9) — refusés par `effect.add`

Une IA qui lit `effect_catalog` puis tente `effect_add` reçoit un refus
« effet inconnu ». Équivalents partiels existants entre parenthèses.

| Effet catalogue | Params annoncés | Réalité MCP |
|---|---|---|
| `brightness_contrast` | brightness, contrast | Non posable (seul `color` saturation/contraste couplés) |
| `saturation` | amount 0-3 | Non posable (via `color`, couplée au contraste, jamais < 1 : pas de désaturation) |
| `crop` | left/top/right/bottom | Non posable (reframe_fill focal seulement, pas de crop libre) |
| `scale_position` | scale, x, y | Non posable en effet ; keyframes `scale`/`x`/`y` sur un effet existant (voir ci-dessous) |
| `opacity` | amount | Non posable en effet ; keyframe `opacity` seulement |
| `chroma_key` | similarity, blend | **Aucun équivalent MCP** : pas d'incrustation fond vert posable/rendue dans la chaîne locale |
| `audio_gain` | gain_db | Non posable en effet ; `yourcut.audio_mix_update` (gain par clip) oui |
| `audio_fade` | in_ticks, out_ticks | Non posable ; seuls les fades couplés à `fade_in`/`fade_out` existent |
| `loudness_normalize` | target_lufs | Non posable par clip ; loudnorm deux passes au niveau du preset d'export (`render_create`) |

## Keyframes (hors catalogue, mais dans la zone)

- Pose : `yourcut.keyframe_set` → `keyframe.set` (upsert effect_id+property+at_ms,
  interpolation linear/hold/bezier, valeur 3 décimales max).
- Propriétés **rendues** : `opacity`, `scale`, `x`, `y`, `rotation`
  (`KEYFRAME_RENDERED_PROPERTIES`) ; `intensity` et `gain_db` sont **refusées dès
  la pose** (honnête, pas de no-op silencieux).
- Preuve **Pixel** : `test_keyframes_render` (zoom/rotation/opacity frames,
  combiné, hors-zone refusé), `test_effets_types_p0.test_keyframes_xy_deplacent_le_marqueur`.
- Manques : pas de keyframe sur les paramètres fins (amplitude shake, peak punch,
  blur, saturation), pas de poignées bezier réglables (courbe figée), pas
  d'easing nommé type ressort/overshoot du skill motion (linear/hold/bezier
  seulement), keyframe attachée à un effet (il faut créer un effet porteur,
  ex. zoom intensity 0, pour animer x/y — détour non documenté au catalogue).

## Texte (hors catalogue, mais dans la zone)

- `text_center` : rendu par le moteur (drawtext) mais **volontairement non
  créable** par `effect.add` (texte non modélisé, serait un no-op) — prouvé par
  `test_montage_effect_kinds.test_text_center_non_creable`. Preuve chaîne seulement.
- Voie officielle : `text.set` (templates fermés `title-royal-*`,
  `lower-third-royal-*`, `outro-royal-*` ; positions center/lower_third/top ;
  reveal mot-par-mot opt-in ; reveal `pop` avec pop_frames/pop_scale/
  pop_overshoot/pop_easing).
- Preuve **Pixel** : `test_title_render` (positions, cartouche translucide,
  hors-fenêtre), `test_title_pop` (première frame pop vs fondu, overshoot mesuré,
  e2e), `test_tracking_word_text` (mot-par-mot, pixels croissants).
- Manques : ni police, ni couleur, ni taille libres (choix assumé, templates
  fermés) ; pas d'animation par lettre, pas de tracking/kerning animé au-delà du
  mot-par-mot, pas de texte sur trajectoire, pas de SFX texte synchronisé intégré
  (technique Nlox notée hors moteur).

## EffectCraft Rust : le gros écart

- Le moteur compte **308 effets** type After Effects (3 283 params, GPU, float)
  dans `craft/effectcraft/crates/effects/` (+ crates `keyframe`, `text`,
  `automation`, `expr`…). **Aucun n'est dans `effect_catalog`** et aucun n'est
  posable via `effect_add` : l'IA MCP ne voit que les 13 kinds FFmpeg ci-dessus.
- Pont déclaré : `yourcut.motion_apply` dans `yourcut/core/semantic.toml`
  (commandes effectcraft `add_effect`/`set_property`/`add_keyframe`, approval
  plan). Recherche dans `yourcut/mcp/*.py` : **aucun branchement serveur**
  (seulement semantic.toml + test sémantique + specs catalogue « à brancher »).
  L'adaptateur Craft (`craft_adapter.py`) sait exécuter `effectcraft-cli exec`
  en allowlist avec gate, mais rien ne l'appelle pour les effets depuis le MCP.
- Donc : ne pas présenter « 308 effets EffectCraft » comme utilisables par une
  IA via le MCP YourCut aujourd'hui. C'est un moteur séparé, utilisable en CLI
  locale directe, pas encore un catalogue IA.
- Risque catalogue bundle : `catalogs/effects.json` peut remplacer le catalogue
  servi sans validation contre `EFFECT_KINDS` → une IA peut se voir annoncer des
  effets impossibles (déjà le cas avec les 9 ci-dessus en builtin).

## Manques prioritaires (pour les agents codeurs, pas fait ici)

1. **Catalogue honnête** : retirer ou marquer `posable: false` les 9 entrées
   refusées ; aligner les params annoncés sur les specs réelles (`blur.radius`
   → intensity ; ajouter `seed_x/y/w/h` à `subject_track` ou le marquer
   bundle-only). Idéal : générer le catalogue depuis `EFFECT_KINDS` +
   `EFFECT_PARAM_SPECS` (source unique, comme pont/MCP/rendu déjà alignés).
2. **Flash/whip/rotation** : brancher intensity (et direction pour whip,
   `angle_deg`+decay pour rotation) ou documenter « figé » au catalogue.
3. **Subject_track posable de bout en bout** : seed typé dans `effect.add`
   (bornes 0-1) + catalogue, sinon l'effet est inutilisable en MCP pur.
4. **Brancher `motion_apply`** (ou décider de ne pas l'exposer) : catalogue
   EffectCraft fermé et borné (sous-ensemble des 308, params validés), preuve
   pixel par effet exposé, jamais les 308 d'un coup sans test.
5. **Motion premium** : easing ressort/overshoot nommé pour keyframes et punch,
   keyframes sur paramètres fins, zoom/punch à point focal, whip directionnel
   avec vrai motion blur — les écarts actuels vs le skill (animation linéaire/
   monotone, caméra statique pour `zoom`).
6. **Tests pixel manquants** : fade_in/out, blur, zoom, color, rotation, flash,
   whip (aujourd'hui code ou chaîne seulement) ; un test par kind posable avec
   assertion frame, comme shake/punch/velocity/reframe.
7. **Chroma key + désaturation + crop libre + audio_fade par clip** : aucun
   équivalent MCP, à créer si la matrice les promet.

## Non vérifié

- Rendu réel lancé par cet agent : non (lecture seule ; seuls 2 fichiers de
  tests unitaires/chaîne exécutés, 7/7 OK). Les preuves « Pixel » ci-dessus sont
  des tests existants lus dans le code, pas ré-exécutés ici (FFmpeg requis).
- CI GitHub du jour, comportement sur appareil réel, MCP déployé (relais/cloud)
  vs serveur local : hors zone, non vérifiés.
- Les 308 effets EffectCraft un par un : comptage et statut lus dans
  `docs/effects.md` généré du registre ; aucun rendu Rust exécuté.
