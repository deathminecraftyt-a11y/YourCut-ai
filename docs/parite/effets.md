# Parité Effets — YourCut (EffectCraft) vs After Effects / Fusion

Agent 2/5, 2026-12-21. Skill lu : `motion-design-premium`.
Zone respectée : ce rapport seul (`docs/parite/effets.md`), aucun commit,
CI/release non touchées, aucun code exécuté (lecture de code et de docs
du dépôt uniquement). Les affirmations d'état ci-dessous citent le
fichier qui les prouve ; ce qui n'a pas été lancé est dit non vérifié.

Échelle d'effort reprise de `docs/roadmap-parite.md` : S = un agent,
quelques heures · M = un agent, 1–3 jours · L = plusieurs agents
coordonnés, ~1 semaine · XL = chantier multi-vagues. Estimations
relatives pour agents IA en zones exclusives, pas des dates.

## Verdict en une phrase

Sur le papier du code, le module Effets est déjà un quasi–After Effects
(308 effets, keyframes/graph editor, expressions, 3D, tracking, roto
IA) ; les vrais écarts prioritaires ne sont pas des effets manquants
mais (1) les templates Quantum non branchés au moteur, (2) l'absence
de compositing nodal type Fusion, (3) l'incompatibilité des plugins
tiers AE/OpenFX, et (4) la fidélité/perf réelle non prouvée sur
surface (alpha amont estimée ~45 % « prêt pro »,
`docs/audit-craft/etape2-effectcraft-architecture.md`).

## État prouvé dans le code

- **308 effets, 3 283 paramètres, 280 GPU, 308 en 32-bit float,
  307 complets / 1 partiel** : registre généré
  `craft/effectcraft/docs/effects.md` (source
  `crates/effects/src/catalog.rs`). Catégories AE complètes : blur,
  couleur (dont OCIO : `crates/effects/src/ocio.rs`, 5 effets OCIO),
  distort, generate, keying (Keylight-like `ec.keying.keylight`),
  matte/roto, noise/grain, simulation/particules, stylize, time,
  transitions, VR, audio, 3D channel (Cryptomatte, EXtractoR…).
- **Animation** : keyframes linear/Bezier/hold/roving, Easy Ease,
  graph editor valeur+vitesse (`crates/ui-egui/src/panels/graph.rs`),
  expressions JavaScript (`crates/expr/`, `wiggle`, `loopOut`),
  text animators + range selectors, shape layers (trim, repeater),
  puppet (`crates/effects/src/puppet/`), motion blur.
- **3D** : caméras/lumières, Classic + Advanced 3D
  (`crates/render/src/three_d/`), modèles glTF/OBJ/STL/FBX, primitives,
  extrusion texte/formes (`crates/model/src/lib.rs`).
- **Tracking/roto IA** : camera tracker, planar/point tracking
  (`crates/track/`), Roto Brush, Object Matte, SAM 2 (`crates/sam2/`,
  `crates/segment/`), face track points.
- **Interchange** : import/export `.aep`/`.aepx` avec rapports de
  pertes (`crates/aep/`, README de la crate), Lottie, PSD/SVG/PDF,
  OTIO/EDL/FCPXML via `crates/interchange/`.
- **Extensibilité** : plugins effets WASM sandboxés ABI 1/2 + API Rust
  v2, bibliothèque de plugins, scripts `.jsx`/ScriptUI panels,
  helpers externes en processus séparé (`crates/plugin/`,
  `crates/helper-host/`, `craft/effectcraft/docs/plugins.md`).
- **Templates moteur** : 8 templates intégrés construits par commandes
  (lower-third, title-card, logo-reveal, kinetic-type, social-square,
  vertical-story, slideshow, text-orbit-3d) avec contrôles Essential
  Graphics (`crates/engine/src/home/templates.rs`), presets
  backgrounds/behaviors/text_animators/transitions
  (`crates/engine/presets/*.json`), Essential Graphics + master
  properties + templates `.ectemplate`
  (`crates/engine/src/cmd/essential.rs`).
- **Pilotable IA** : chaque action est une commande moteur à id stable
  + params JSON, CLI et MCP (`crates/engine/src/cmd/`,
  `crates/automation/`) — le différenciateur YourCut est déjà là.

## Fonctions manquantes prioritaires (prouvées)

### P0 — Templates Quantum décrits mais non rendus (impact 5, effort M)

`yourcut/templates/README.md`, section « Limites honnêtes » : les
6 templates Quantum (2 titres, 2 lower-thirds, 2 outros, JSON bleu
royal validés par `validate_templates.py`) sont des **descriptions** :
« aucun moteur ne les consomme encore dans YourCut, aucun aperçu image
n'a été produit ». C'est le manque n° 1 : le produit vendu à l'IA
(templates prêts à remplir) n'existe pas encore en images.
De plus, face au skill `motion-design-premium` :

- catégories absentes : **stat/chiffre, étapes, avant/après, carte**
  (le skill en définit 5 : titre, stat, étapes, avant/après, carte) ;
  pas de caption karaoké ni de hook Shorts en template Effets ;
- un seul style (bleu royal) contre les 6 styles du skill (premium,
  business, paper, éducation, documentaire, pixel) ;
- pas de modèle « ressort » natif : les templates décrivent
  damping/stiffness, le moteur n'a que Bezier/expressions
  (`crates/keyframe/` ne contient aucun type spring) — à générer en
  courbes/expressions par les presets, comme déjà noté dans
  `docs/audit-craft/etape2-effectcraft-motion.md` ;
- pas de mesure de densité de mouvement branchée (règle du skill :
  aucun plan figé > 0,5 s, événement toutes les 0,4–0,9 s) : rien
  dans `craft/effectcraft/crates/` ne mesure un rendu.

### P0 — Preuve réelle fidélité/perf (impact 5, effort M)

Le registre dit « implemented », pas « identique à AE ni fluide ».
`crates/effects/src/fidelity.rs` fournit la comparaison de frames
(MAE/max), mais aucun corpus de référence AE n'est dans le dépôt
importé, et la GUI Effets n'a pas été lancée/capturée par les audits
(`docs/BILAN-RESTE-A-FAIRE.md` tâche 2/5 : « GUI réelle non
vérifiée »). Tant que 10 compositions réelles (titre, stat, roto,
tracking, particules, 3D, keying…) ne sont pas rendues et mesurées,
la parité reste déclarative. C'est la vague 6 de la roadmap.

### P1 — Pas de compositing nodal (Fusion) (impact 4, effort XL)

Le modèle est une pile de calques bas→haut
(`crates/project/src/layer.rs`, pipeline `crates/render/src/`) ;
le panneau Flowchart (`crates/ui-egui/src/panels/flowchart.rs`) est un
**graphe de lecture** (pan, ouvrir une comp, révéler) : on ne câble
pas de nœuds, pas de branchement libre, pas de merge/matte nodal, pas
de deep compositing (aucun module deep dans `crates/` ; l'export EXR
existe, `crates/export/src/exr_out.rs`, mais sans deep/AOV nodal).
Face à Fusion c'est l'écart structurel n° 1. Deux routes : vue nodale
éditable par-dessus la pile (XL, risque de double modèle) ou moteur
nodal séparé type Natron via `helper-host` (roadmap 10.3, L) —
recommandation : la seconde, le modèle calques reste la source.

### P1 — Plugins tiers AE/OpenFX incompatibles (impact 4, effort L)

`craft/effectcraft/docs/plugins.md` le dit : les plugins AE C/C++
(`.aex`) « can't run (G8) », ABI différente (WASM/Rust seulement) ;
idem OpenFX (standard Fusion/Natron) : aucun hôte OFX dans
`crates/`. Conséquence : l'écosystème payant AE (Trapcode, Element 3D,
Sapphire…) et OFX ne tournera jamais tel quel. Route réaliste : hôte
OpenFX en processus séparé sandboxé via `crates/helper-host/`
(protocole pipe + mémoire partagée déjà là), jamais de `.aex`.
Effort L, à ne lancer qu'après P0.

### P1 — 28 effets sans GPU + 1 effet partiel (impact 3, effort M)

280/308 en GPU (`docs/effects.md`). Les 28 CPU-only incluent des
effets quotidiens lourds : Warp Stabilizer, Roto Brush, Object Matte,
3D Camera Tracker, Puppet, Match Grain, Detail-preserving Upscale,
Face Track/Measurements, Camera-Shake Deblur, Rolling Shutter Repair.
Plusieurs sont des analyses (cache d'analyse,
`crates/effects/src/analysis_cache.rs`) : le gain GPU y est partiel,
à trier effet par effet plutôt qu'en bloc.
Le seul partiel déclaré : **Particle Emitter 3D**
(`ec.sim.ccparticleworld`) — rotation X/Y approchée, Texture Time
limité à Current/Birth avec plafond 120 frames/512 Mio
(`docs/effects.md`, ligne Simulation). Complétion S/M.

### P2 — Formats et compatibilités secondaires

- **USD absent** : `crates/model/src/lib.rs` énumère glTF/OBJ/STL/FBX
  (+ primitives/extrusion), pas d'USD — AE et Fusion importent l'USD.
  Effort M (lecture seule d'abord).
- **`.mogrt` absent** : Essential Graphics existe mais le conteneur
  est `.ectemplate` maison (`crates/engine/src/cmd/essential.rs`) ;
  pas d'import/export du format Premiere/AE. Effort M/L, valeur
  surtout interchange, à décider avec la relecture licence/marque.
- **`.jsxbin` non lu** et scripts Startup à portée isolée, layouts de
  workspace non sauvegardés entre lancements : écarts documentés dans
  `craft/effectcraft/docs/plugins.md`. Effort S chacun, impact faible
  (`.jsxbin` est un encodage non documenté : probablement à laisser).
- **Docs plugins orphelines** : `plugins.md` renvoie vers
  `external-helpers.md` et `publishing-plugins.md`, absents de
  `craft/effectcraft/docs/` (5 fichiers seulement) — liens morts à
  corriger ou pages à réimporter. Effort S.

## Templates Quantum à construire (proposition)

Principe : ne pas inventer un second moteur. Les templates Quantum
deviennent des compositions EffectCraft construites par commandes
(comme les 8 intégrés de `home/templates.rs`), contrôles exposés en
Essential Graphics, props JSON pour l'IA, storyboard rendu avant
export, mesure de densité du skill en QA obligatoire.

| # | Template | Catégorie skill | Props IA | Effort |
|---|---|---|---|---|
| 1 | Titre royal centré/chapitre (brancher les 2 JSON existants) | titre | titre, sous-titre | S |
| 2 | Lower-third verre/pilule (brancher les 2 JSON) | titre | nom, rôle | S |
| 3 | Outro CTA/crédits (brancher les 2 JSON) | titre | texte, CTA | S |
| 4 | Stat royal (compteur ressort + libellé) | stat | valeur, suffixe, libellé | M |
| 5 | Étapes royal (3–5 cartes stagger) | étapes | titre, étapes[] | M |
| 6 | Avant/après royal (balayage + labels) | avant/après | avant, après, média | M |
| 7 | Carte royal (trajet dessiné, sans tuile externe) | carte | départ, arrivée | M |
| 8 | Caption karaoké Shorts (mot à mot, zones sûres 9:16) | — (CapCut) | mots+timings | M |
| 9 | Hook Shorts (accroche 0–2 s, punch-in) | — (CapCut) | accroche | S |
| 10 | Logo reveal Nova Q (marque Quantum, texte/forme seuls) | titre | nom | S |

- **Styles** : bleu royal translucide par défaut (identité YourCut) ;
  les 6 styles du skill en variantes de tokens (palette/typo/ressort),
  pas en templates dupliqués — un template × un style = une prop.
- **Formats** : 16:9, 9:16, 1:1 avec zones sûres déjà validées dans
  `yourcut/templates/` (lower-thirds relevés en portrait).
- **Ressorts** : bibliothèque d'expressions maison (overshoot
  damping 8–13/stiffness 160–220, idle bob, glow pulsé, compteur)
  traduisant le skill sans toucher au moteur ; stagger 3–6 frames.
- **QA par template** : storyboard (frame milieu de scène), rendu
  réel 3 formats, mesure de densité (diff médiane ≥ 0,3, frames
  figées ≤ 25 %, aucun figé ≥ 0,5 s), contraste ≥ 4,5:1, texte
  secondaire ≥ 40 px en 1080p. Aucun template « terminé » sans ces
  preuves (règles du skill).

## Ordre recommandé

| Rang | Chantier | Effort | Impact | Preuve de sortie |
|---|---|---|---|---|
| 1 | Brancher les 6 templates Quantum JSON → comps Effets + storyboard + mesure densité | M | 5 | 6 templates rendus en vidéo réelle 16:9/9:16, mesure aux seuils du skill |
| 2 | Preuve fidélité/perf : 10 comps réelles rendues/mesurées, GUI Effets capturée | M | 5 | Renders + chiffres (temps/frame, MAE si référence), captures datées |
| 3 | Templates stat/étapes/avant-après/carte + caption karaoké + hook (table ci-dessus) | M | 4 | Chaque template rendu + QA densité/contraste |
| 4 | Bibliothèque expressions ressort/idle + variantes 6 styles en tokens | S | 4 | Un template rendu dans les 7 styles, overshoot mesuré |
| 5 | Particle Emitter 3D complet ; tri GPU des 28 CPU-only (analyses exclues) | M | 3 | Registre `docs/effects.md` régénéré : 0 partiel, GPU > 280 |
| 6 | Hôte OpenFX en processus séparé (helper-host), jamais `.aex` | L | 4 | Un plugin OFX libre réel rendu dans un projet, sandbox prouvée |
| 7 | Nodal via moteur séparé (Natron) plutôt que double modèle interne | L | 3 | Graphe nodal réel rendu et intégré au projet YourCut |
| 8 | USD lecture seule ; décision `.mogrt` ; liens docs plugins | M+S | 2 | Modèle USD réel importé/rendu ; docs sans lien mort |

Les rangs 1–4 sont le chemin critique « motion design premium »
utilisable par Nlox et par l'IA ; 5 est de la finition moteur ;
6–8 n'ont de sens qu'une fois le produit prouvé (vagues 6–7 de
`docs/roadmap-parite.md`, dont ce rapport précise la vague 10).

## Non vérifié (explicite)

- Aucun build, lancement GUI, rendu ou test exécuté pour ce rapport
  (consigne : aucun commit, CI/release non touchées) : l'état est lu
  dans le code et les docs du dépôt, pas constaté en fonctionnement.
- Fidélité pixel vs After Effects, performances réelles, stabilité
  Linux/Windows, qualité du tracking/roto sur vidéo réelle : non
  mesurés ici ; les chiffres 91 %/45 % sont les estimations amont
  d'octobre 2026 citées par l'audit, non re-mesurées.
- L'inventaire Fusion est fonctionnel (nodal, OFX, deep, USD) sans
  audit ligne à ligne de Fusion : ce sont les écarts structurels
  visibles depuis le code EffectCraft, pas une comparaison exhaustive.
