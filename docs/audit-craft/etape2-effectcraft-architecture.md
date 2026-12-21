# Étape 2 · Agent 1/3 — Audit architecture/compositing EffectCraft

Skill : `evidence-based-completion`. Lecture seule, aucun code tiers exécuté,
aucun push. Audit fait le 2026-12-21.

## Preuves de l'état audité

- Dépôt : `storytold/effectcraft`, licence **Apache-2.0** (GitHub) /
  `MIT OR Apache-2.0` dans le workspace (`Cargo.toml`), ~10 011 étoiles,
  dernier push 2026-12-20T14:17Z (`gh api repos/storytold/effectcraft`).
- Clone local `~/workspace/YourCut-ai/.cache/audit/effectcraft` **complet et
  à jour** : HEAD `fac86c57d9bf7a6ec4f546687be173db133785ed` = `main`
  GitHub au moment de l'audit (vérifié par `gh api .../commits/main`).
  68 Mo, 1 377 fichiers Rust, **664 497 lignes Rust** dans `crates/`+`apps/`
  (comptage local `find … | wc -l`).
- Version workspace : **0.27.1**, édition Rust 2024, `rust-version = 1.95`
  (`Cargo.toml`). Aucun build lancé (pas de cargo sur la machine, lecture
  seule demandée) : la compilabilité n'est **pas** prouvée ici.

## Architecture en couches (source : `docs/architecture.md`, relu 2026-10-10)

Pile de petites crates Rust, dépendances uniquement vers le bas, règle
appliquée par `cargo xtask layers` (échec de build si une crate < L5 dépend
d'egui/eframe/winit/rfd/cpal/muda). L0–L4 + UI + web compilent aussi en
`wasm32-unknown-unknown`. Le moteur ne connaît pas l'UI : desktop egui, CLI
et serveur MCP pilotent la même `Session` via le même registre de commandes.

| Couche | Crates | Rôle |
|---|---|---|
| L0 | `geom`, `color`, `time` (= craft-libs `craft-time`) | Transforms, 38 blend modes, Tick entier 254 016 000 000/s |
| L1 | `raster`, `keyframe`, `segment`, `psd`, `path` | Images float prémultipliées, keyframes, modèles roto/visage, PSD, chemins Bézier |
| L2 | `project`, `text`, `effects`, `svg`, `pdf`, `model`, `track` | Document, texte, **306 effets**, vecteurs, 3D glTF/OBJ, tracking |
| L3 | `render`, `media`, `expr`, `export`, `gpu`, `sam2`, `interchange`, `aep`, `lottie`, `plugin`, `helper-host` | Compositing, codecs, expressions JS (boa), encodage, GPU wgpu, SAM 2, échange, `.aep`, plug-ins WASM, helpers externes |
| L4 | `engine`, `script`, `host` | `Session` + historique undo branché + registre de commandes, scripting AE, session câblée |
| L5 | `ui-egui`, `automation` | Interface desktop, serveur MCP |
| L6 | `apps/effectcraft`, `apps/effectcraft-cli`, `apps/effectcraft-web` | Desktop, CLI, navigateur WASM |

Tailles mesurées (lignes Rust) : `ui-egui` 166 494 · `engine` 127 431 ·
`effects` 71 672 · `render` 39 601 · `aep` 37 753 · `gpu` 29 869 ·
`media` 28 342 · `track` 14 373 · `export` 14 038 · `project` 11 594 ·
`automation` 8 163. 913 fichiers contiennent des `#[test]`.

## Compositing (cœur de l'audit)

- **Pipeline** (`docs/architecture.md` §4, `crates/render/src/`) :
  `Renderer::comp_frame(comp, t)` parcourt les calques de bas en haut :
  source (solide, footage, texte, shape, précomp) → masques → effets dans
  l'ordre → layer styles → transform (motion blur en sous-échantillons) →
  track matte → blend dans l'accumulateur. Les adjustment layers appliquent
  leurs effets à l'accumulateur. Fichiers : `pipeline.rs`, `eval.rs`,
  `layers.rs`, `masks.rs`, `passes.rs`, `styles.rs`, `text.rs`, `shapes.rs`,
  `three_d.rs`, `audio.rs` (mixdown), `cache.rs`/`disk_cache.rs`.
- **Effect space** : les effets travaillent dans un espace de coordonnées
  propre au calque (`effect_bounds`, `Buf::rebase` CPU et GPU) ; masques,
  autres calques, frames voisines (`Renderer::layer_input`) et caméra sont
  fournis dans cet espace. Point d'accroche clé pour tout effet YourCut.
- **3D** : Classic 3D par pixel via caméra (lumières, ombres, profondeur de
  champ) et Advanced 3D (`crates/render/src/three_d/`, `crates/model`) :
  scène de triangles, PBR métallique-rugueux, ombres PCF, supersampling 2×2,
  rasteriseur logiciel de référence + chemin GPU wgpu comparé par tests.
  Manquent (documenté) : précomps 3D collapsées, morph targets, strokes extrudés.
- **Cache** : cache par calque clé sur hash des entrées évaluées (transform
  exclue) ; RAM preview du viewer (`crates/ui-egui/src/frames.rs`) avec
  budget mémoire partagé et éviction par coût de recalcul. Effets dépendants
  du temps déclarés dans `effects::TIME_DEPENDENT`, vérifiés par test.
- **GPU** (`crates/gpu`, 29 869 lignes) : compositeur et effets en compute
  shaders wgpu (Metal/Vulkan/D3D12/WebGPU), **vérifié contre le rendu CPU**.
  Le CPU reste la référence : bon pour la QA déterministe YourCut.
- **Couleur** : projets 32 bpc en half-float (`frames::F16Frame`), blend
  modes dans `crates/color` (2 542 lignes). Pas d'OpenColorIO vu dans
  l'arbre : la gestion couleur pro type ACES serait un rajout YourCut.
- **Modèle document** (`crates/project/src/` : `comp.rs`, `layer.rs`,
  `props.rs`, `item.rs`, `render_queue.rs`…) : tout ce qui s'anime est une
  `Property` dans l'arbre `PropGroup` du calque, adressée par chemin
  (`transform/position`, `effects/#1/blurriness`) ou `@uid`. Projet
  `.ecproj` = JSON lisible versionné (`savedBy`, `schema`, écriture atomique
  avec relecture de contrôle), `.ecprojx` = même donnée en XML.
- **Effets** (`crates/effects/src/`, 117 fichiers) : registre + catalogue
  (`catalog.rs`), implémentations CPU par famille (`blur*`, `color*`,
  `distort*`, `generate*`, `channel*`…). Extension prévue : plug-ins
  WebAssembly sandboxés (`crates/plugin`, ABI v1/v2) et helpers externes en
  processus enfant (`crates/helper-host`, protocole pipe + fichier partagé,
  un helper qui crashe = erreur d'effet, pas crash de l'app). **C'est la
  porte propre pour brancher des moteurs séparés sans toucher au cœur.**
- **IA déjà dedans** : `crates/sam2` (SAM 2.1, candle CPU, poids installés
  par l'utilisateur, natif seulement) et `crates/segment` (MobileSAM,
  MediaPipe Face Landmarker, registre de modèles avec licence/URL/SHA-256).
  Précédent utile pour les modèles YourCut : registre + hash + poids externes.

## Liens avec les autres Craft (important pour « tout ajouter »)

- EffectCraft dépend **déjà de FilmCraft en code** : `filmcraft-codecs`,
  `filmcraft-media`, `filmcraft-frame`, `filmcraft-color`, `filmcraft-time`,
  `filmcraft-interchange`, `filmcraft-project`, `filmcraft-geom`, épinglés
  par rev git `0b5bcb0…` dans le `Cargo.toml` racine. Le décodage footage
  (`crates/media`) utilise les codecs Rust purs de FilmCraft ; l'échange
  Premiere (`crates/interchange` : FCP7 XML, FCPXML, OTIO, EDL, AAF, OMF)
  passe par `filmcraft-interchange`. Conséquence monorepo : les trois Craft
  partagent déjà des types (Tick, frame, couleur) via craft-libs et
  FilmCraft ; les forker ensemble évite les conflits de rev.
- Dépendances craft-libs épinglées par rev `a754ce6…` (craft-time, craft-ui
  via docking, craft-zip, craft-exr, craft-lottie, craft-aep…). Toute
  synchro upstream doit bouger ces revs ensemble (commentaire explicite
  dans `Cargo.toml` pour craft-time/media-source/frame/timeline).

## Maturité honnête (leurs propres mesures)

- `docs/target-app-parity.md` (relu 2026-11-15, chiffres du 2026-10-10) :
  largeur fonctionnelle ≈ 91 % d'After Effects 2026, **prêt pour travail
  réel ≈ 45 %**, alpha. `docs/gaps.md` (maj 2026-12-03) liste les manques
  un par un.
- **Incohérence relevée** : la doc parité dit encore « `.aep` ne s'ouvre
  pas » alors que `crates/aep` (37 753 lignes) implémente lecture/écriture
  du conteneur, import et export avec rapports de pertes, et que
  `docs/aep-import.md`/`aep-export.md` existent. La doc parité est en retard
  sur le code ; ne pas citer ses chiffres `.aep` sans re-mesurer.

## Points d'accroche pour YourCut

1. **Base** : reprendre `crates/project` + `render` + `effects` + `engine`
   tels quels (Apache/MIT), notices conservées ; l'UI `ui-egui` est la zone
   du style Quantum (thème dans `crates/ui-egui/src/app/`, `framework.rs`,
   `header.rs` ; trois thèmes et test de contraste existent déjà selon
   `docs/architecture.md`).
2. **Commandes** : tout passe par le registre de `crates/engine/src/cmd/`
   (ids façon menus AE) et `crates/automation` (MCP, 8 163 lignes) :
   correspondance directe vers les outils `yourcut.*` du MCP Quantum,
   sans nouveau canal.
3. **Effets/moteurs rajoutés** : registre d'effets + plug-ins WASM +
   helpers externes en processus séparé = porte pour Blender/Natron/FFmpeg
   sans code GPL dans le cœur.
4. **Projet** : `.ecproj` JSON versionné déjà proche du JSON YourCut visé ;
   décider fusion ou couche de correspondance à l'étape 7.
5. **QA** : rendu CPU de référence + comparaison GPU par tests + 913
   fichiers de tests = base de non-régression pour le fork.

## Non vérifié (explicite)

- Aucun build, aucun lancement, aucun rendu EffectCraft exécuté dans cet
  audit (lecture seule ; cargo absent de la machine). La compilabilité,
  les performances et la fidélité visuelle ne sont pas prouvées ici.
- Les chiffres de parité (91 % / 45 %) sont leurs estimations d'octobre
  2026, non re-mesurées ; l'état `.aep` réel n'a pas été testé.
- Le contenu des crates `ui-egui`/`engine` n'a été lu qu'en structure
  (arbres, docs, en-têtes), pas ligne à ligne : 664 k lignes ne se relisent
  pas en un audit.
- Licences des dépendances tierces du `Cargo.lock` non auditées ici
  (étape 4 agent 3).
- Compatibilité réelle FilmCraft ↔ EffectCraft (rev épinglée vs main
  FilmCraft actuel) non testée.
