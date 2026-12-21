# Intégration vague D — effets 308, MCP, motion templates

Plan d'implémentation (aucun code dans ce document). Zone exclusive :
ce fichier ; tout le reste en lecture seule, aucun commit. Périmètre :
exposer les 308 effets EffectCraft et les motion templates à l'IA via
le MCP **local** `yourcut.*` (plan_preview → approbation hors MCP →
apply journalisé), avec rendu prouvé. Hors périmètre : déploiement
`yourcut.*` dans le MCP Quantum unique (dernière étape absolue,
décision Nlox), compositing nodal, plugins `.aex`/OpenFX, GPU réel
(matrice 290-293, 327 : vagues ultérieures / moteur séparé), packs
professionnels curatés (292, après preuve de cette vague).

## 1. État constaté (lecture du code, 2026-12-21)

| Domaine | Existe déjà | Manque = le branchement |
|---|---|---|
| Registre 308 | `craft/effectcraft/docs/effects.md` généré depuis `crates/effects/src/catalog.rs` : 308 effets `ec.<catégorie>.<nom>`, 3 283 paramètres, 280 GPU, 308 en 32-bit float, 307 complets / 1 partiel (`ec.sim.ccparticleworld`). Automation EffectCraft : `list_effects` + `add_effect` (id ou nom, `values` par paramètre, undo atomique, tests `crates/automation/src/tests.rs:817-854`) | Aucun de ces 308 ids n'atteint l'IA YourCut : le catalogue MCP est un autre monde (ci-dessous) |
| Catalogue MCP effets | `yourcut.effect_catalog` (lecture, scope read) sert `DEFAULT_EFFECT_CATALOG` (`yourcut/core/read_tools.py:218`) : **10 effets sémantiques** maison (blur, brightness_contrast, saturation, crop, scale_position, opacity, chroma_key, audio_gain, audio_fade, loudness_normalize), remplaçable par `catalogs/effects.json` du bundle | Pas de génération depuis le registre Craft, pas de recherche/filtre/pagination pensée pour 308 entrées, aucun lien `id sémantique → ec.*` |
| Écriture MCP effets | `yourcut.effect_add`/`effect_update` branchés au plan (`yourcut/mcp/server.py:350-372,1060-1085`, scope write/plan) sur les kinds `effect.add`/`effect.remove` (`yourcut/core/operations.py:294-313`) | Enum fermé de **5 kinds** seulement (`fade_in/fade_out/blur/zoom/color`, `operations.py:55` = `server.py:119`) et un seul paramètre : `intensity` 0..1. Les 3 283 paramètres réels (types, bornes, défauts, enums) sont inexprimables ; `effect_update` = remove+add (perd ordre et keyframes) |
| Pile d'effets | Bundle : `clips[].effects` = liste d'ids ordonnée, section `effects[]` validée (`yourcut/core/bundle.py:244-269,463-468`, préfixe `fx`) ; cascade `clip.remove` → effets supprimés ; logique pile testée en tranche catalogue (`yourcut/catalogue/agent_033/effect_stack.py` : reorder, enabled, preset, multi-clips) | Aucune opération reorder/enabled/preset dans `operations.py` (matrice 283-287 `a_creer`), aucun champ `enabled` au bundle, la logique agent_033 n'est pas intégrée au core |
| Mapping sémantique | `yourcut/core/semantic.toml:172-194` : `effect_add → filmcraft:effects.apply`, `effect_update → filmcraft:effects.setParam/addKeyframe/setInterpolation` | Le mapping vise **FilmCraft**, pas EffectCraft : les 308 effets vivent dans un moteur à calques/compositions, l'état YourCut est un état clips/timeline. Aucun pont clip → calque/comp n'est décrit ni prouvé |
| Motion templates Quantum | 6 templates JSON bleu royal (`yourcut/templates/index.json` : 2 titres, 2 lower-thirds, 2 outros, v1.0.0, validés) ; contrat de rendu pur et testé (`yourcut/catalogue/p0_templates/contract.py`, cf. `docs/catalogue/p0-templates.md` : demande bornée, fingerprint, plan QA, seuils densité/contraste, ressorts) | Aucun moteur ne consomme les JSON, aucune frame produite ; **aucun outil MCP template** (grep `template` vide dans `server.py`/`scopes.py`/`semantic.toml`/`read_tools.py`) : l'IA ne peut ni lister ni demander un template |
| Templates/presets moteur | 8 templates intégrés construits par commandes + Essential Graphics + `.ectemplate` (`craft/effectcraft/crates/engine/src/home/templates.rs`), presets `crates/engine/presets/*.json` (backgrounds, behaviors, text_animators, transitions) | Invisibles côté `yourcut.*` ; catégories motion absentes côté Quantum (stat, étapes, avant/après, carte, caption karaoké, hook Shorts — `docs/parite/effets.md` P0) |

Contraintes structurantes (héritées des vagues A et P0, à ne pas casser) :

- État documentaire `{"clips","captions","effects"}` exactement
  (`operations._validate_state`) ; la vague A y ajoute
  `transitions`/`texts` : coordonner l'ordre d'atterrissage, un seul
  shim de compatibilité d'état pour les deux vagues.
- Hash de plan sans flottant libre : `write_path._FLOAT_PARAMS` ne
  connaît que `gain_db`/`intensity` en milli-entiers. 3 283 paramètres
  ne passeront pas par un champ flottant générique sans règle de
  quantification par type (voir §2.2).
- Temps en ms entiers alignés / bundle en ticks, refus plutôt
  qu'arrondi ; ids opaques alloués par l'hôte, jamais de chemin, d'URL,
  de filtre ou d'expression libre fournis par l'IA.
- `semantic.py` : tout outil write non-local cite des commandes
  `rules.toml` existantes et vérifiées ; pas d'entrée sémantique sans
  commande Craft réelle (voir étape 6).

## 2. Design (à valider avant codage)

### 2.1 Catalogue 308 généré, fermé, interrogeable

- **Source unique générée, jamais recopiée à la main** : un script de
  génération lit le registre EffectCraft (même source que
  `docs/effects.md`, `crates/effects/src/catalog.rs`) et produit un
  artefact versionné côté YourCut (id `ec.*`, nom, catégorie, GPU,
  statut, paramètres : id, type, bornes, défaut, options d'enum).
  Le test de fraîcheur échoue si le registre Craft a bougé sans
  régénération (modèle : `effects_doc_is_current` côté Craft).
- `yourcut.effect_catalog` évolue en lecture seule : filtres
  `category`/`query`/`gpu_only`, pagination bornée, mode compact
  (ids+noms+catégories, comme `list_effects` Craft) puis détail d'un
  effet par id. Réponse bornée en taille : jamais les 308 fiches
  complètes (3 283 paramètres) en un appel.
- Les 10 effets sémantiques actuels deviennent des **alias curatés**
  pointant vers un `ec.*` (ou un mapping moteur explicite), pas un
  catalogue concurrent ; les 5 kinds historiques restent acceptés
  (compatibilité des plans et bundles existants).

### 2.2 Paramètres typés et bornés (le cœur de la vague)

- Chaque paramètre du registre est classé dans un type logique
  fermé : `number` (bornes + quantification milli ou plus fine si le
  registre l'exige, décidée par paramètre), `integer`, `boolean`,
  `enum` (options du registre), `color` (canaux bornés), `point`
  (coordonnées normalisées bornées). Tout paramètre non classable
  (référence de calque, analyse à cache, fichier, expression) rend
  l'effet **non exposable en écriture** dans cette vague : il reste
  listé au catalogue avec un motif de refus honnête, jamais un
  paramètre libre « au cas où ».
- Paliers d'exposition explicites au catalogue :
  **P1** paramètres simples ci-dessus (cible : la majorité des 308) ;
  **P2** paramètres à référence/analyse (keying avancé, tracking,
  roto, stabilisation…) différés avec motif ; **P3** le partiel
  `ec.sim.ccparticleworld` exposé seulement avec ses limites
  déclarées (rotation X/Y approchée, plafond Texture Time).
  Le compte exact P1/P2 est un livrable de l'étape 1, pas une
  estimation de ce plan.
- Opérations : `effect.add` étendu (`effect_kind` = id `ec.*` ou
  alias, `params` = dict borné validé contre le catalogue généré,
  défauts du registre appliqués côté hôte) et nouveau
  `effect.set_params` (mise à jour partielle sans remove+add :
  préserve ordre, enabled et keyframes). `intensity` historique =
  sucre vers le paramètre principal déclaré de l'alias, conservé.
- État : `effects[eid] = {clip_id, effect_kind, params, enabled,
  order implicite par liste du clip}` ; invariants finaux : clip
  existant, kind au catalogue, chaque param connu et dans les
  bornes, aucun param inconnu (échec fermé), doublon d'id refusé.
- Keyframes de paramètres : réutiliser le design vague A
  (`keyframe.set`, `at_ms` relatif au clip, bornes par propriété)
  étendu aux paramètres `ec.*` numériques du palier P1 ; pas de
  second système de keyframes. Ordre d'atterrissage : vague A
  d'abord ou design commun figé avant les deux.

### 2.3 Pile : ordre, activation, presets, multi-clips

- Intégrer la logique déjà testée `agent_033/effect_stack.py` au
  core plutôt que la réécrire : `effect.reorder` (permutation
  complète de la pile du clip, validée comme ensemble exact),
  `effect.set_enabled` (champ `enabled` au bundle, défaut `true`,
  shim de lecture des anciens bundles), preset = document versionné
  (pile sérialisée, licence/origine tracées) applicable à N clips en
  **un** lot atomique (matrice 283-287). Un preset ne contient que
  des ids `ec.*` + params bornés : aucun script, aucune expression.

### 2.4 Pont clip → moteur (décision structurante)

- Le rendu d'un effet `ec.*` suppose une composition/calque
  EffectCraft ; l'état YourCut parle en clips FilmCraft. Le plan
  retient : **comp hôte par clip concerné** (le clip devient le
  calque source, la pile `effects[]` s'applique dans l'ordre,
  sortie réinjectée comme média du clip), construite par commandes
  moteur (`add_effect` automation) côté hôte, jamais par l'IA.
  Alternative écartée sauf preuve contraire : dupliquer les 308
  effets dans FilmCraft/MLT (mapping partiel actuel blur/gain,
  matrice 236) — ingérable et infidèle.
- `semantic.toml` : repointer `effect_add`/`effect_update` vers les
  commandes EffectCraft réelles vérifiées dans `rules.toml`
  (allowlist), ou différer l'entrée sémantique en le disant si la
  commande n'existe pas sous cette forme. Aucun mapping inventé.

### 2.5 Motion templates via MCP

- Deux outils, pas plus : `yourcut.template_catalog` (lecture :
  les 6 Quantum + les 8 moteur, id, catégorie, props éditables
  bornées, formats, durée) et `yourcut.template_render` (write/plan :
  exactement la demande du contrat P0 — `template_id`, `props`
  bornées, `format_id`, `fps`, durée, `reduced_motion`,
  `input_asset_id` optionnel, `output_asset_id` alloué par l'hôte ;
  jamais de chemin/URL/police/couleur libres).
- Branchement moteur : chaque JSON Quantum devient une composition
  EffectCraft construite par commandes (modèle des 8 intégrés de
  `home/templates.rs`), contrôles Essential Graphics = props,
  keyframes de ressort générées depuis `spring_progress` du contrat
  P0 (pas d'easing approximatif), tokens bleu royal
  `#1D4ED8`/`#3B82F6`, zones sûres par format déjà validées dans
  `yourcut/templates/`.
- Sortie soumise à `validate_render_result` du contrat P0
  (fingerprint, géométrie exacte, frames QA planifiées, seuils
  densité/contraste/texte, dispense reduced-motion explicite) :
  un rendu non conforme est un échec nommé, jamais un succès par
  défaut. Le résultat accepté devient un asset du projet,
  insérable comme clip par les opérations existantes.
- Catégories manquantes (stat, étapes, avant/après, carte, caption
  karaoké, hook Shorts, logo reveal) : même contrat, ajoutées une
  par une après les 6 premiers rendus prouvés (ordre
  `docs/parite/effets.md`), pas en bloc spéculatif.

## 3. Ordre d'implémentation (fichiers, un commit par étape, tests verts)

1. **Générateur de catalogue** — script + artefact versionné +
   classification P1/P2/P3 des 308 effets / 3 283 paramètres +
   compte exact par palier. Tests : fraîcheur vs registre Craft,
   308 ids uniques, chaque param classé ou motif de refus.
2. **`yourcut/core/read_tools.py`** — `effect_catalog` filtré/
   paginé/compact + détail par id, alias des 10 sémantiques.
   Tests : `test_read_tools.py` (bornes de réponse, filtres,
   alias résolus).
3. **`yourcut/core/operations.py` + `bundle.py`** — `effect.add`
   étendu, `effect.set_params`, `effect.reorder`,
   `effect.set_enabled`, preset multi-clips (intégration
   agent_033), champ `enabled`, shim anciens bundles.
   Tests : `test_operations.py`, `test_bundle.py` (nominal, bornes
   par type, param inconnu refusé, permutation invalide, rollback
   de lot mixte, undo/redo).
4. **`yourcut/mcp/write_path.py` + `agent_loop.py`** — encodage
   sans flottant des params typés, projection d'état, refus
   honnêtes des effets/params non modélisables (jamais de perte
   silencieuse à la relecture d'un bundle).
   Tests : `test_write_path.py`, `test_agent_loop.py`.
5. **`yourcut/mcp/server.py` + `scopes.py`** — schémas
   `effect_add`/`effect_update` étendus (kind = id catalogue, pas
   un enum MCP de 308 valeurs : validation serveur contre le
   catalogue généré), `template_catalog` (read),
   `template_render` (write/plan). Compteur d'outils mis à jour.
   Tests : `test_server.py`, `test_scopes.py`.
6. **`yourcut/core/rules.toml` + `semantic.toml`** — vérifier les
   commandes EffectCraft réelles (automation `add_effect`,
   `list_effects`, templates/essential) avant toute entrée ;
   repointer ou différer en le disant. Tests : `test_semantic.py`,
   `test_catalog.py`.
7. **Pont moteur + rendu templates** — comp hôte par clip,
   traduction des 6 JSON en compositions, rendu 3 formats,
   extraction frames QA, `validate_render_result`. C'est l'étape
   qui transforme « codé » en « prouvé » ; elle peut exiger le
   binaire Craft construit (à constater, pas à supposer).
8. **Docs** — `docs/guide-ia/06-yourcut-montage.md` (exemples
   effet P1, pile, preset, template), puis seulement après
   preuve : statuts `MATRICE-1320.md` (234-249 partiels,
   280-289, 292 partiel).

## 4. Preuves exigées avant « branché »

```bash
python3 -m unittest yourcut.core.tests.test_operations \
  yourcut.core.tests.test_bundle yourcut.core.tests.test_semantic \
  yourcut.mcp.tests.test_write_path yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_server yourcut.mcp.test_scopes \
  yourcut.catalogue.p0_templates.test_contract
python3 -m unittest discover -s yourcut -p 'test_*.py'   # non-régression complète
```

- **Catalogue** : 308/308 ids présents, compte P1/P2/P3 publié,
  chaque refus d'écriture porte un motif ; un effet P2 demandé en
  écriture est refusé proprement, révision inchangée.
- **Bout-en-bout MCP réel** : lot mixte (ajout de 2 effets P1 de
  catégories différentes + set_params + reorder + disable +
  preset sur 2 clips) en **un** plan approuvé, bundle relu, undo
  restaure l'état exact, idempotence rejouée.
- **Rendu réel, pas déclaratif** : 10 effets de référence rendus
  sur clip réel (blur, couleur, keying, distort, generate, stylize,
  time, transition, noise, simulation — matrice 234) avec frames
  avant/après et temps de rendu mesurés ; les 6 templates rendus
  en vidéo réelle 16:9 et 9:16 passant `validate_render_result`
  (densité, contraste, texte). Sans ces rendus, aucun statut
  matrice ne passe à `disponible_prouvee_ia`.
- **Refus prouvés** : param hors bornes, param inconnu, kind hors
  catalogue, permutation incomplète, prop template trop longue —
  lot intégralement annulé à chaque fois.

## 5. Non vérifié / décisions à confirmer

- Aucun build Craft, rendu ou test exécuté pour ce plan (lecture
  seule) : l'état 308/3 283/280 GPU est celui du registre généré,
  pas une fidélité ni une performance mesurées ; GUI Effets non
  capturée par ce plan.
- Décisions coordinateur/Nlox : (1) comp hôte par clip (proposé)
  vs autre pont ; (2) quantification des paramètres numériques
  (milli par défaut, exceptions listées) ; (3) palier P2 différé
  en bloc (proposé) vs quelques effets d'analyse prioritaires ;
  (4) ordre vague A (keyframes) avant extension aux params `ec.*`.
- Reste hors vague, à ne pas promettre : fidélité pixel vs After
  Effects, GPU réel (293), plugins tiers/OpenFX (290-291), nodal
  (327), packs professionnels (292), déploiement dans le MCP
  Quantum unique (dernière étape absolue).
