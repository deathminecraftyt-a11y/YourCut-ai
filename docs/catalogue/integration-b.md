# Intégration vague B — Couleur : scopes vidéo, LUT, match (MCP YourCut)

Plan d'intégration, 2026-12-21. Zone exclusive de cette tâche : ce fichier.
Tout le reste lu en lecture seule, aucun code touché, aucun commit, aucun
déploiement. Rappel d'ordre en vigueur : `yourcut.*` rejoint le MCP Quantum
unique **en toute dernière étape** (décision Nlox, cf. `docs/progress.md`) ;
la vague B prépare et prouve en local, elle ne déploie rien et ne crée
jamais un second MCP.

Périmètre catalogue : domaine 9 « Étalonnage et correction
colorimétrique », ids 432–475, déjà spécifiés en logique pure par les
agents 050–054 (`yourcut/catalogue/agent_050` … `agent_054`, `spec.json` +
modules testés). La vague B ne réinvente pas ces specs : elle les branche
sur le moteur FilmCraft réel et sur la surface MCP existante.

## 1. Constat ancré dans le code (vérifié le 2026-12-21)

### 1.1 Le moteur couleur existe déjà, l'exposition MCP non

- FilmCraft expose déjà, dans `craft/filmcraft/crates/engine/src/color.rs` :
  `lut.import` / `lut.list` / `lut.remove` / `lut.export`,
  `lumetri.setInputLut`, `lumetri.setLook`, `lumetri.applyMatch`,
  `lumetri.exportCube`, `lumetri.setSection`, `lumetri.presets` /
  `applyPreset`, `sequence.colorSettings`, `clip.interpretFootage`,
  `color.spaces`, `media.colorInfo`.
- Les scopes vidéo existent en nombres pour agents :
  `scopes.read` (`craft/filmcraft/crates/engine/src/scopes.rs`) rend la
  séquence active à un instant et renvoie waveform / parade / histogramme
  (256 bins RGBY) / vectorscope YUV et HLS, niveaux en %, `colorSpace`
  auto/601/709/2100, clamp, colonnes, peaks, échelle. Tests moteur :
  `scopes_tests.rs` (matte couleur, barres, refus d'entrées invalides).
- Le match existe : `lumetri.applyMatch` compare le clip au playhead à une
  image de référence d'un autre plan (`referenceTime` / `referenceFrame` /
  `referenceTimecode`, `faceDetection` = protection tons chair), pose roues
  + lightness + saturation en **un seul pas d'undo**, et renvoie
  `distanceBefore` / `distanceAfter`. Référence dans le clip lui-même =
  refus explicite.
- Les LUT ont deux slots distincts dans l'effet Lumetri
  (`craft/filmcraft/crates/project/src/effect.rs`) : `input_lut` (Basic,
  aucun réglage d'intensité) et `look_lut` (Creative, `look_intensity`
  0–200, défaut 100). Toute spec « intensity 0..1 » doit donc être
  convertie et limitée au slot `look`, ou refusée pour `input`.

### 1.2 La surface MCP actuelle est un sous-ensemble trompeur

- Seul outil couleur MCP : `yourcut.color_update`
  (`yourcut/mcp/server.py`), schéma `effect_id + clip_id + intensity 0..1`
  seulement, implémenté en `effect.add`/`effect.remove` de kind `color`.
  Il ne règle **aucun** paramètre Lumetri (ni température, ni roues, ni HSL).
- Divergence à résorber avant tout branchement : `yourcut/core/semantic.toml`
  décrit `yourcut.color_update` comme « Étalonnage Lumetri » branché sur
  `lumetri.setSection`, et `yourcut/core/rules.toml` autorise
  `clip_id/section/values` — alors que le moteur attend `clip/section/on`
  (bascule de section, pas des valeurs) et que le serveur fait autre chose.
  Trois descriptions, aucun comportement Lumetri réel : c'est le lot B0.
- `yourcut/mcp/scopes.py` = **scopes d'autorisation OAuth**
  (`quantum:yourcut:read/write`), pas les scopes vidéo. Ne jamais nommer
  un outil ou un module « scopes » sans qualificatif dans le MCP :
  `scope_read` pour la vidéo, `scopes.py` reste l'autorisation.
- Noms proposés par l'agent 053 (`yourcut.color.harmonise_shots`, etc.)
  **invalides** : le regex d'outil de `scopes.py` est
  `^yourcut\.[a-z][a-z0-9_]*$` (un seul point). Tous les noms vague B sont
  plats, en `snake_case` : `yourcut.color_match_shots`, pas
  `yourcut.color.match_shots`.
- Sécurité déjà en place à réutiliser, pas à contourner :
  `_FORBIDDEN_ARG_KEYS` du serveur refuse `path`, `command`, `shell`,
  `url`, `approved`… dans les arguments ; `rules.toml` interdit
  `lut.import` en commande libre (chemin libre) ; scope ≠ approbation
  (écriture = plan exact approuvé + hash, `scopes.py`) ; assets adressés
  par `asset_id` opaque, kind `lut` déjà reconnu et borné à 16 Mio avec
  sniff `.cube` (`yourcut/core/assets.py`).
- Trou d'import : le moteur accepte `.cube` **et** `.3dl`
  (`LutFormat::from_path`), mais le sniff d'assets ne reconnaît que
  `.cube`. Un `.3dl` importé par le chemin confiné serait rejeté avant le
  moteur : à trancher en B2 (ajouter le sniff `.3dl` ou déclarer le format
  non supporté côté MCP, jamais un contournement par chemin).

### 1.3 Logiques pures déjà prouvées (à brancher, pas à recopier)

- `agent_052/color_grade.py` : LUT 3D `.cube` parse/write/apply
  trilinéaire, création depuis transformée, `compare_luts`, `shot_match`.
  Preuve relancée le 2026-12-21 : `python3 -m unittest test_color_grade`
  → 7 tests OK.
- `agent_054/scopes_logic.py` : histogramme, waveform, parade,
  vectorscope, `gamut_check`. Preuve relancée : 8 tests OK.
- `agent_050/grade.py` / `agent_051/color_select.py` : validation des
  réglages basic/creative/wheels/HSL aux bornes FilmCraft (specs ids
  432–448, statut honnête `codee_non_prouvee` : validation prouvée,
  écriture moteur non prouvée).
- `agent_053/color_pipeline.py` : pipeline/ACES/HDR (ids 458–466) —
  **hors vague B** sauf `harmonise_shots`/`match_cameras` qui recouvrent
  le match (voir §2, déduplication).

## 2. Décisions de nommage et de surface (à valider par le coordinateur)

Un outil MCP par intention, pas un outil par id catalogue : les 44 ids
432–475 se regroupent en 6 outils, sinon la surface explose et chaque
outil doit être classé dans `scopes.py` (défaut = refus si inconnu).

| Outil MCP (proposé) | Ids catalogue | Moteur FilmCraft | Scope / approbation |
|---|---|---|---|
| `yourcut.scope_read` | 468–471 (+467 gamut en option) | `scopes.read` | read / aucune |
| `yourcut.color_update` (étendu, §3 B0) | 432–448, 474 | `effects.setParam` + `lumetri.setSection` | write / plan |
| `yourcut.lut_list` | 453 (lecture) | `lut.list` + `color.spaces` si besoin | read / aucune |
| `yourcut.lut_apply` | 452, 455 | `lumetri.setInputLut` / `setLook` (+ `look_intensity`) | write / plan |
| `yourcut.lut_compare` | 456 | logique `agent_052.compare_luts` sur assets | read / aucune |
| `yourcut.color_match_shots` | 457 (+458/459 absorbés) | `lumetri.applyMatch` | write / plan |

Déduplications explicites : 452 et 455 sont le même `lut_apply` (slot en
paramètre) ; 458 `harmonise_shots` et 459 `match_cameras` ne créent pas
d'outils séparés en vague B — le match moteur est mono-clip contre une
référence ; l'harmonisation multi-clips sera une boucle côté plan
(un `color_match_shots` par clip, un seul plan approuvé), pas un nouvel
outil. 449 `color_replace`, 450 nœuds, 451 calques, 454 `lut_create`,
460–466 pipeline/ACES/HDR, 472–473 monitoring/calibration, 475 denoise
chroma : **hors vague B** (moteur absent ou écriture de fichier par
chemin libre pour `exportCube`/`lut.export` — voir §5).

## 3. Lots, dans l'ordre (chaque lot prouvé avant le suivant)

### B0 — Réconcilier `color_update` (prérequis, aucun nouvel outil)

1. Aligner les trois descriptions : `semantic.toml`, `rules.toml`
   (`allowed_params` réels du moteur), schéma serveur. Le schéma étendu
   accepte `clip_id` + `sections` validées par `agent_050`/`agent_051`
   (basic/creative/wheels/hsl, bornes FilmCraft), l'ancien
   `intensity` seul reste accepté ou est migré explicitement — pas de
   rupture silencieuse pour les plans déjà approuvés (hash de plan).
2. Écriture via les commandes moteur typées (`effects.setParam` pour les
   valeurs, `lumetri.setSection` pour les bascules), jamais de
   `command_run` brut, jamais de chemin.
3. Preuve : test serveur de bout en bout sur projet synthétique —
   plan_preview → approbation hash → apply → relecture des paramètres
   Lumetri du clip ; refus testés : section inconnue, valeur hors bornes,
   clip inconnu, argument `path`/`approved` injecté.

### B1 — `yourcut.scope_read` (lecture seule, valeur immédiate pour l'IA)

1. Un seul outil miroir de `scopes.read` plutôt que quatre
   (`scope_histogram`…) : mêmes paramètres bornés côté serveur
   (`scopes` enum fermé, `columns` 1–512, `peaks` 1–64, `scale`
   1/32–1, `colorSpace` auto/601/709/2100, instant en ticks/frame/
   timecode), sortie numérique telle quelle + `unit` (`%` ou `pq%`).
   C'est l'outil qui permet à une IA de vérifier un étalonnage sans voir
   l'image ; il se combine avec les aperçus avant/après P0
   (`docs/catalogue/p0-apercus-jobs.md`) sans en dépendre.
2. Classer en read dans `scopes.py` + `semantic.toml` (access read,
   approval none) ; vérifier que `tools/list` sans scope read ne le
   montre pas.
3. Preuve : matte couleur et barres connus → niveaux exacts attendus
   (reprendre les cas de `scopes_tests.rs` côté MCP) ; séquence absente
   et scope inconnu = erreurs typées, jamais de valeurs inventées.
   Attention coût : `scopes.read` rend une image ; borner `scale` par
   défaut à 0,5 et documenter que ce n'est pas un outil à appeler en
   boucle frame par frame.

### B2 — LUT : import confiné, liste, application

1. Import : **jamais** `lut.import` avec un chemin depuis le MCP
   (interdit par `rules.toml`, et `path` est refusé dans les arguments).
   Flux : `yourcut.asset_import` confiné existant (kind `lut`, sniff,
   16 Mio) → résolution interne `asset_id` → fichier du bundle →
   `lut.import` côté moteur avec ce chemin interne, qui ne ressort
   jamais dans une réponse. Trancher le `.3dl` ici (sniff ou refus
   explicite documenté).
2. `yourcut.lut_list` (read) : id bibliothèque, titre, tailles 1D/3D —
   aucun chemin. Les `builtin:` ne sont exposés que si leur liste est
   énumérable et stable ; sinon `lib:` seulement, honnêtement.
3. `yourcut.lut_apply` (write/plan) : `clip_id`, `lut_asset_id` (ou
   `null` pour retirer), `slot: input|look`, `intensity` acceptée
   **uniquement** pour `look` (convertie 0..1 → `look_intensity`
   0–200, défaut 100) et refusée pour `input` plutôt qu'ignorée.
   Bascule de section correspondante (`basic_on`/`creative_on`) incluse
   dans le même plan, sinon la LUT posée mais inactive est un piège.
4. `yourcut.lut_compare` (read) : `compare_luts` d'`agent_052` sur ≥2
   `asset_id`, delta moyen/max ; aucune vignette en vague B.
5. Preuve : `.cube` identité et inversée importées par le flux confiné,
   appliquées en `look` à intensité 0 / 0,5 / 1, vérifiées par
   `scope_read` avant/après sur matte connue (la boucle B1+B2 se prouve
   elle-même) ; LUT malformée et surdimensionnée refusées à l'import ;
   retrait (`null`) prouvé.

### B3 — `yourcut.color_match_shots` (match)

1. Paramètres : `clip_id`, instant de référence (ticks/frame/timecode,
   dans la même séquence — c'est la contrainte moteur actuelle),
   `protect_skin_tones` → `faceDetection`. Pas de `reference_clip_id`
   tant que le moteur ne sait référencer qu'un instant de séquence :
   ne pas promettre dans le schéma ce que le moteur ne fait pas.
   Si l'UX veut « matcher sur ce clip », le serveur traduit en instant
   du clip de référence et le dit dans le plan.
2. Le plan approuvé montre : clip cible, instant de référence,
   protection peau, et — après application seulement — le moteur renvoie
   `distanceBefore/After` + roues/saturation posées. Pas d'aperçu du
   résultat avant approbation en vague B (le moteur applique, il ne
   simule pas) : le dire dans la description de l'outil ; l'aperçu
   avant/après P0 pourra l'encadrer plus tard. Undo en un pas = filet
   de sécurité, à prouver.
3. Preuve : deux mattes/plans synthétiques de couleurs connues →
   distance après < distance avant, valeurs de roues relues sur le clip,
   undo restaure l'état exact ; référence dans le clip cible refusée ;
   `protect_skin_tones` on/off ne casse pas l'appel.

### B4 — Clôture vague B

1. `scopes.py` : classer les 4 nouveaux outils (2 read, 2 write/plan),
   mettre à jour le compteur d'outils dans le docstring et les tests de
   classification (outil inconnu = refus, toujours).
2. `semantic.toml` + `rules.toml` : déclarer chaque commande moteur
   utilisée avec `allowed_params` exacts ; vérifier qu'aucune commande
   interdite (`lut.import` libre, `lut.export`, `lumetri.exportCube`)
   n'est devenue atteignable par un paramètre.
3. Specs catalogue : passer les ids couverts de `codee_non_prouvee` à
   prouvé **uniquement** avec la preuve du lot correspondant ; les ids
   hors vague B gardent leur statut honnête.
4. Guide MCP local (`yourcut/mcp/README.md`) : documenter les 6 outils,
   l'ordre scope_read → color_update/lut_apply/match → scope_read.
   Aucun déploiement Quantum (dernière étape absolue, hors vague B).

## 4. Zones de fichiers pour l'implémentation (proposition au coordinateur)

À réserver une par agent, écritures sérialisées sur les fichiers partagés :

- Serveur + schémas : `yourcut/mcp/server.py`, `yourcut/mcp/scopes.py`
  (+ tests `yourcut/mcp/tests/`, `yourcut/mcp/test_scopes.py`).
- Déclarations : `yourcut/core/semantic.toml`, `yourcut/core/rules.toml`
  (+ `yourcut/core/tests/test_semantic.py`, `test_catalog.py`).
- Validation couleur : réutiliser `agent_050/grade.py`,
  `agent_051/color_select.py`, `agent_052/color_grade.py` — les importer
  ou les promouvoir dans `yourcut/core/`, jamais les recopier.
- Moteur FilmCraft : aucun changement attendu en vague B ; si un manque
  apparaît (ex. référence par clip), le noter comme demande moteur
  séparée plutôt que le contourner côté MCP.

## 5. Hors périmètre vague B (explicitement)

- Export de LUT / `.cube` (`lut.export`, `lumetri.exportCube`,
  id 454) : écriture de fichier par chemin libre côté moteur ; exigera
  le flux d'export confiné + approbation renforcée, comme
  `export_interchange`. Pas en vague B.
- Pipeline ACES/HDR/custom space (460–466), monitoring HDR et
  calibration d'écran (472–473, matériel externe), nœuds/calques
  couleur (450–451), remplacement de couleur (449), denoise (475) :
  specs conservées, moteur ou produit à décider séparément.
- Aucune publication, aucun achat, aucun secret, aucun shell libre,
  aucun `command_run` brut : inchangés.

## 6. Risques et non-vérifié

- Non vérifié à ce stade : exécution réelle des commandes moteur depuis
  le serveur MCP (le pont craft_adapter n'a pas été exercé pour la
  couleur dans cette tâche, lecture seule) ; comportement des LUT
  `builtin:` ; coût de rendu de `scope_read` sur séquence lourde ;
  fidélité du match sur images réelles (prouvé seulement sur le
  principe moteur + logique pure).
- Risque principal : B0 touche un outil déjà approuvable
  (`color_update`) — migration de schéma et de hash de plan à traiter
  comme un changement cassant documenté, pas un détail.
- Risque secondaire : confondre scopes vidéo et scopes d'autorisation
  dans les noms, les docs et les tests ; §1.2 et le nom `scope_read`
  sont là pour ça.
