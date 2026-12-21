# Étape 2 — Audit motion / keyframes / effets EffectCraft

Agent 2/3, skill `motion-design-premium`. Audit en lecture seule via
`gh api repos/storytold/effectcraft` le 2026-12-21. Aucun code exécuté,
aucun push.

## État vérifié

- **EffectCraft** : copie open source d'After Effects, Rust pur, licence
  **MIT OU Apache-2.0** (badge README ; l'API GitHub rapporte Apache-2.0),
  ~10 011 étoiles, dépôt ~67 Mo, 2 118 fichiers, release **v0.27.0** du
  2026-12-20, push le jour même. Premier commit le 2026-10-01 : très jeune.
- **Alpha assumée** : ~91 % des fonctionnalités suivies existent, mais
  l'équipe estime ~45 % du chemin vers un usage professionnel complet ;
  macOS le plus testé, bugs d'interaction Linux/Windows en correction.
- **308 effets** (3 283 paramètres, 280 en GPU, tous en 32-bit float,
  307 complets / 1 partiel selon `docs/effects.md` généré du registre),
  9 layer styles, 38 blend modes, motion blur, 3D caméras/lumières,
  expressions JavaScript (`wiggle`, `loopOut`, pick-whip), text animators
  avec range selectors, shape layers (trim paths, repeater, wiggle…),
  puppet tools, tracking, SAM 2 / Roto Brush, Lottie import/export,
  import/export AEP, interchange OTIO/EDL/FCPXML via FilmCraft.
- **Keyframes complets** : linear, Bezier, hold, auto/continuous Bezier,
  roving, Easy Ease (F9), Keyframe Velocity, Graph Editor valeur + vitesse
  avec poignées. Temps exact en ticks entiers (254 016 000 000/s), comme
  FilmCraft.
- **Projet JSON lisible** `.ecproj` versionné (schema + savedBy), écriture
  atomique, diff propre en git. Tout est animatable via l'arbre de
  propriétés adressé par chemin (`transform/position`,
  `effects/#1/blurriness`, `masks/#1/feather`) ou `@uid`.
- **Pensé pour les agents** : chaque action est une commande moteur à id
  stable + params JSON, exposée en CLI (`effectcraft-cli exec/get/set/
  render`), canal de contrôle JSON (`effectcraft --control 9877`, token
  par lancement) et **MCP stdio** (`effectcraft-cli mcp`, headless ou
  pont vers la fenêtre ouverte). Dossiers agent confinés lecture/écriture.
- **Architecture en couches strictes** (29 crates, dépendances vers le bas
  seulement, vérifiées par `cargo xtask layers`) : `keyframe` (valeurs
  animées, ease temporel, Bezier spatial, roving, velocity), `effects`
  (registre + implémentations CPU), `text` (shaping, animators,
  selectors), `path` (trim, repeater, zigzag, twist…), `render`
  (compositing, motion blur, mattes), `gpu` (wgpu, vérifié contre CPU),
  `expr` (JavaScript boa), `engine` (Session, undo branché, registre de
  commandes), `automation` (serveur MCP), `ui-egui`, apps desktop/CLI/web
  (wasm32). Aucun FFmpeg : codecs Rust propres (H.264, HEVC, AV1, VP9,
  ProRes 4444 alpha, Opus).

## Apport pour YourCut (lu avec le skill motion-design-premium)

Le skill exige : jamais d'animation linéaire, ressorts avec overshoot
(damping 8–13), entrées décalées (stagger), caméra vivante visible,
densité de mouvement mesurée (aucun plan figé > 0,5 s, événement visuel
toutes les 0,4–0,9 s), transitions qui se recouvrent, storyboard validé
avant rendu, contrôle image par image + mesure avant livraison.

| Exigence du skill | EffectCraft | Verdict |
|---|---|---|
| Entrées non linéaires, overshoot | Keyframes Bezier + Graph Editor vitesse/valeur, Easy Ease, velocity | **Oui**, mais pas de modèle « ressort » natif type Remotion `spring()` : à générer en courbes Bezier ou expressions par nos presets |
| Stagger titre → élément → libellé | Text animators + range selectors, Quick Offset des calques/keys en sous-images | **Oui**, natif |
| Caméra vivante (zoom/pan continus) | Caméras 3D 1/2 nœuds, profondeur de champ, calques 3D, nulls parentés | **Oui**, supérieur à Remotion |
| Mouvement secondaire permanent | Expressions `wiggle`/`loopOut`, shape wiggle, repeater, puppet follow-through, particules/simulation | **Oui**, natif |
| Transitions recouvrantes | Track mattes, blend modes, effets transitions, time remapping | **Oui** |
| 6 styles maison (premium, business, paper, éducation, documentaire, pixel) | Aucun preset maison ; effets grain/glow/roughen disponibles | **À construire** : bibliothèque de presets YourCut (compositions `.ecproj` paramétrables + expressions) |
| 5 catégories de scènes (titre, stat, étapes, avant/après, carte) | Compositions imbriquées, texte, formes, compteurs via expressions | **À construire** en templates `.ecproj` pilotés par props JSON via commandes |
| Storyboard avant rendu | Rendu d'une frame via CLI/MCP, screenshots du canal de contrôle | **Oui**, planche contact à brancher dans notre QA |
| Mesure de densité de mouvement | Rien de natif | **À garder** : notre script de mesure sur les frames rendues |
| Transparence pour poser sur timeline | ProRes 4444 alpha, WebM VP9 alpha, séquences PNG/EXR | **Oui** |
| Lottie web/app | Import/export natifs avec liste d'avertissements | **Bonus** pour Quantum (icônes animées, logo Nova) |

Conclusion motion : EffectCraft peut remplacer Remotion comme moteur
motion de YourCut (licence permissive contre licence propriétaire
Remotion, keyframes/graph editor natifs, MCP intégré), à condition de
porter nos 6 styles et 5 catégories en **presets/templates YourCut** et
de générer les ressorts du skill en courbes/expressions. Manim reste
utile en moteur séparé pour les schémas maths.

## Points d'accroche pour l'intégration

1. **Commandes moteur** : le registre de commandes (`crates/engine`) est
   le point d'accroche principal. Nos outils MCP Quantum `yourcut.*`
   appelleront ces commandes (ids stables, params JSON) plutôt que de
   piloter l'UI. Même patron que FilmCraft : cohérence de la suite.
2. **MCP existant** (`crates/automation`, `effectcraft-cli mcp`) : à
   envelopper derrière le MCP Quantum unique (scopes
   `quantum:yourcut:read|write`, plan_preview + approbation hash), jamais
   exposé tel quel à l'utilisateur final. Réutiliser son confinement de
   dossiers agent pour la sécurité fichiers.
3. **Projet `.ecproj` JSON** : format lisible et diffable, candidat comme
   sous-format « composition motion » du projet YourCut ; notre JSON
   maître référence les compositions EffectCraft par id, le journal
   YourCut enregistre les lots de commandes appliqués.
4. **Crates à reprendre telles quelles** (Apache/MIT) : `keyframe`,
   `effects`, `text`, `path`, `render`, `gpu`, `expr`, `lottie`,
   `interchange`. Ne pas toucher aux couches basses : les modifications
   Quantum vivent dans `ui-egui` (style bleu royal translucide), les
   presets et la couche commandes.
5. **Presets YourCut** : nouveau dossier de templates `.ecproj`
   paramétrés (6 styles × 5 catégories du skill), instanciés par
   commandes avec props JSON (titre, valeur, étapes…), storyboard rendu
   en frames avant export, mesure de densité obligatoire avant livraison.
6. **Expressions** : bibliothèque d'expressions maison (ressort avec
   overshoot, idle bob, glow pulsé, compteur) pour traduire les règles
   du skill sans modifier le moteur.
7. **Plugins/helpers** : effets WASM sandboxés (`crates/plugin`) et
   helpers externes en processus séparés (`crates/helper-host`, ADR 0001)
   = le patron officiel pour brancher nos moteurs GPL/IA sans contaminer
   le code (un helper qui crash est une erreur d'effet, pas un crash).
8. **Interchange** : `crates/interchange` (OTIO/EDL/FCPXML via
   FilmCraft) et `crates/aep` (import/export After Effects) pour ouvrir
   YourCut aux projets existants, avec rapports de pertes.

## Risques et limites

- Alpha jeune (premier commit 2026-10-01, ~45 % prêt pro selon
  l'équipe) : fidélité de rendu en raffinement, tests surtout sur
  petites compositions, Linux/Windows moins testés que macOS. À valider
  par nos propres rendus Shorts avant d'en faire le moteur motion unique.
- Pas de modèle ressort natif : nos presets doivent prouver l'overshoot
  et la densité du skill par mesure, pas par impression.
- Modèles entraînés récents (MobileSAM 40 Mo, MediaPipe 3,8 Mo,
  téléchargements optionnels) : licences et poids à vérifier avant
  redistribution, comme pour tout modèle IA.
- Copie d'interface After Effects : risque juridique Adobe déjà noté au
  plan ; notre style Quantum doit différencier l'interface.
- Rust 1.95+ requis pour builder ; pas de cargo sur la machine Muse au
  2026-12-21, builds à prévoir via CI GitHub Actions ou installation
  rustup.

## Recommandation

Adopter EffectCraft comme **page Effets/Motion de YourCut** sur la base
Craft : fork avec notices, style Quantum dans `ui-egui`, presets maison
du skill motion-design-premium en templates `.ecproj`, commandes moteur
enveloppées par les outils `yourcut.*` du MCP Quantum, QA storyboard +
mesure de densité conservées. Preuve exigée avant intégration complète :
une scène MDP-Stat et une MDP-Titre rendues via EffectCraft headless,
mesure de mouvement aux seuils du skill, comparaison visuelle avec les
rendus Remotion actuels.
