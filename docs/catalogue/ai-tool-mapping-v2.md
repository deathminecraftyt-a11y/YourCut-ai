# Prototype `ai_tool_mapping_v2` — mapping `ai_tool` durci

- **Date / zone** : 2026-12-21. Prototype dans
  `yourcut/catalogue/ai_tool_mapping_v2/` (`mapping.py`,
  `fixtures_categories.py`, `test_ai_tool_mapping_v2.py`, `__init__.py`)
  + ce document. **Aucun autre fichier modifié, aucun JSON touché,
  aucun commit/push** (gate 0 Q6 — baseline git du prototype v1 —
  reste à faire par le propriétaire avant intégration).
- **Sources** : `qa-ai-tool-mapping.md` (4 P1 + P2),
  `plan-corrections-ai-tool-mapping.md` (lots A/B/C),
  `qa-plan-corrections-mapping.md` (Q1–Q7),
  `plan-corrections-qa-mapping.md` (décisions tranchées). Le v2
  implémente **les trois lots A+B+C en un prototype séparé** : la v1
  reste intacte comme référence de comparaison, aucun appelant n'est
  branché. Skill `root-cause-debugger` : défauts v1 reproduits avant
  écriture (orphelin perdu, `;` parenthésé inversé, `project-create`
  tronqué `ok=True`, `v=nan` JSON non strict, note réordonnée,
  démotion muette, `with_note` pour l'invalide, mention slash
  appauvrie, `1`/`true` confondus, `007`→7, quoté éclaté), un test de
  non-régression par défaut.
- **Principe** : signaler plutôt que deviner. Aucune perte ni
  invention silencieuse : tout token `clé=valeur` est dans `params`,
  verbatim en `note`, ou clé+valeur rejetée dans un message de
  conflit ; tout outil fabriqué (slash) ou tronqué (reste collé) est
  codé, dans `tools` **et** dans les mentions ; `raw` verbatim fait
  foi ; `to_dict()` passe `json.dumps(..., allow_nan=False)` pour
  toute entrée.

## Contrat

`map_ai_tool(raw)` ne lève jamais. Champs : `raw`, `canonical`
(premier outil cité, sans `yourcut.`, `None` si aucun — on ne
devine pas), `tools` (ordre, dédup par ensemble), `tool_refs`
(`name`, `params`, `note`, `raw_segment`, `expanded`,
`segment_index`), `params` (fusion des refs, première valeur gardée),
`note`, `category`/`categories`, `mentioned_tools`,
`mentioned_refs` (`name`, `segment_index`, `origin`, `expanded`,
`truncated`), `issues` (`code`, `message`, `segment_index`), `ok`,
`codes`. Codes et origines sont des **constantes exportées**
(`__init__.py`), jamais des chaînes à recopier.

- **Segments** : découpage sur ` + `, ` / `, `;` hors parenthèses,
  segments vides filtrés ; `segment_index` = rang parmi les segments
  non vides, numérotation unique partagée (refs, notes, orphelins,
  mentions). Compter des segments = dédupliquer sur `segment_index` ;
  compter des outils = `tools`. Un outil n'est promu qu'en **tête de
  segment** : `(propose) yourcut.a_x` est une mention
  `no_tool_segment`, `ok=False` (durcissement vs v1, 0 cas réel).
- **Note (spans Q3)** : fragments positionnés `(segment_index,
  offset)`, assemblés dans l'ordre d'apparition réel, y compris
  l'entrelacement intra-segment (`a_x avant (milieu) apres` →
  `avant ; milieu ; apres`). Normalisation exacte : tokens découpés
  sur virgules/blancs et `;` (chaque morceau `;` est un fragment),
  rejoints par un espace dans un fragment et ` ; ` entre fragments ;
  virgules et `;` d'origine retirés, parenthèses de premier niveau
  retirées, parenthèses **imbriquées** et tout autre caractère
  conservés. Deux segments distincts à note identique gardent chacun
  la leur ; le `get/set` d'un segment ne la répète pas ; queue +
  parenthèse de même texte = deux occurrences. `()` vide →
  `empty_parentheses`, aucune note inventée ; `)` orphelin et `(`
  non fermé → `unbalanced_parentheses`, caractère/contenu conservés
  à leur place.
- **Paramètres orphelins (P1-1)** : segment sans outil → token
  **verbatim** en note à sa place + `orphan_param` par token, jamais
  attribué à un outil, aucun `param_conflict` entre orphelins,
  catégorie `with_note` (jamais `with_params`). `mode=fullscreen`
  seul : `tools=()`, `ok=False`, `orphan_param` + `no_tool_found`,
  note `mode=fullscreen`, catégorie `invalid`.
- **`;` parenthésé (P1-2)** : séparateur de tokens dans le fragment,
  même sémantique que hors parenthèses ; première valeur gardée,
  conflit codé.
- **Slash (P1-3a)** : développement conservé mais visible —
  `slash_suffix_expanded` + `ToolRef.expanded=True` sur la seule ref
  fabriquée. Règle unique (`_expand_slash`, mentions incluses) : le
  dernier composant n'est remplacé que s'il est un verbe d'une paire
  contrastée connue (`get/set`, `list/install`, `create/delete`,
  `open/close`, `start/stop`, `enable/disable`, `add/remove`,
  `read/write`, `show/hide`, `lock/unlock`) ; sinon suffixe ajouté
  (`b_y/set` → `b_y_set`, `foo_bar/baz_qux` → `foo_bar_baz_qux`,
  `foo/set` → `foo_set`). Les 5 formes réelles (`get/set`,
  `list/install`) sont inchangées.
- **Reste collé (P1-3b/Q2, liste fermée)** : caractère immédiatement
  après le match (suffixe slash inclus, texte non strippé) dans
  `-`, `.`, `/` ou lettre Unicode → erreur `glued_suffix`,
  `ok=False`, reste en note, catégorie de forme conservée +
  `invalid` dans `categories`. Exemptés : ponctuation de phrase
  `,;:!?#`, `+`, `=`, blanc, fin — `a_x, yourcut.b_y` et
  `a_x+yourcut.b_y` relèvent uniquement de la démotion (avertissement,
  `ok=True`). Mention tronquée → `mentioned_tool_truncated`,
  `truncated=True`, `ok` inchangé.
- **Mentions (P2-6/8, Q7)** : `mentioned_refs` structuré par
  occurrence, `mentioned_tools` dérivé (dédup, exclut les outils
  déjà promus). Origines : `parenthesized` (alias voulu, aucun
  code), `tail` (queue d'un segment à outil → démotion probable,
  `mentioned_tool_not_promoted`), `no_tool_segment` (segment-note
  intentionnel, aucun code). Développement slash d'une mention →
  `mentioned_slash_expanded` (distinct du code `tools`). La valeur
  d'un paramètre (`note=yourcut.b_y`) n'est pas une mention. Mention
  déjà promue exactement : ref enregistrée, aucun code, exclue de
  `mentioned_tools`. Code émis une fois par
  `(code, segment_index, nom, origine)`, refs par occurrence.
- **Conflits (P2-9/Q1)** : comparaison sensible au type
  (`1` vs `true` vs `1.0` = conflit, première gardée avec son type) ;
  dédup par `(segment_index, clé, type+valeur gardée, type+valeur
  rejetée)` aux deux sites (intra-segment et fusion) : le doublon
  `get/set` à la fusion est émis une fois, une citation distincte du
  même triplet dans un autre segment est émise en plus.
- **Grammaire des valeurs (P2-10/Q4, dès ce prototype)** : coercition
  seulement en forme canonique. Bool `true`/`false` insensible à la
  casse ; int `-?(0|[1-9][0-9]*)` sauf `-0` ; float
  `-?(0|[1-9][0-9]*)\.[0-9]+` fini et non sous-débordé. Tout le reste
  reste la **chaîne verbatim** : `007`, `+1`, `1_000`, chiffres
  Unicode, `-0`, `.5`, `5.`, `+1.5`, `1_0.5`, `007.5`, tout exposant
  (`1e3`, `1e999`, `1e-999`), `nan`, `inf`, entier au-delà de la
  limite de conversion Python. Clés `[A-Za-z][A-Za-z0-9_]*`, casse
  préservée (`Flag` ≠ `flag`). Perte documentée restante : arrondi
  binaire d'un décimal ordinaire (`0.1`).
- **Quotes (Q4)** : protègent les **espaces seuls** dans le fragment
  déjà découpé ; valeur déquotée chaîne verbatim, jamais coercée
  (`label='007'` → `"007"`, `label=''` → `""`). Quote non fermée,
  contenu structurel (`,;()`) ou reste collé → `unbalanced_quote`,
  candidat verbatim en note, aucun param inventé. Les formes
  `label='a + b'`, `label='a;b'`, `(label='a (b) c')` sont donc
  codées, pas éclatées en silence ; un tokenizer quote-aware dès le
  découpage structurel reste un lot D séparé, à ouvrir seulement si
  un rapport réel cite une telle valeur (0 cas dans les 1320).
- **Catégories (P2-7/Q8)** : `category="invalid"` ⇔ aucun outil
  identifiable, `categories=("invalid", *forme)` (forme conservée :
  `texte; autre` → `("invalid", "semicolon", "with_note")`) ;
  vide/non-chaîne → `("invalid",)`. Un `glued_suffix` garde sa
  catégorie de forme et reçoit `invalid` dans `categories` : le
  filtre documenté est `ok`, et `invalid in categories` couvre tous
  les `ok=False`.
- **`raw` / `to_dict()` (P1-4/P2-12/Q5)** : copie défensive bornée
  des seuls conteneurs connus (cycles préservés, profondeur ≤ 100,
  au-delà référence gardée), feuilles exotiques par référence, aucun
  `__deepcopy__` arbitraire ; `m.raw is entrée` devient faux pour un
  conteneur, égalité préservée. Dans le dict : `raw` chaîne verbatim
  + `raw_type="str"` ; `None` → `null`/`"NoneType"` ; autre →
  représentation sûre (`<list len=3>` sans contenu pour les
  conteneurs connus, sinon `repr` sous `try/except` plafonné à 200
  caractères avec marqueur) + `raw_type` discriminant. Un `__repr__`
  hostile peut allouer avant le plafond : résidu documenté, la borne
  d'entrée du consommateur est le garde-fou.
- **`map_many`** : refuse `str`/`bytes`/`bytearray`/`Mapping`/`set`/
  `frozenset`/non-itérable par `TypeError` nommant le type ; accepte
  liste/tuple/générateur (consommé une fois). « Ne lève jamais »
  vaut pour `map_ai_tool` et les éléments, pas le conteneur.
- **Bornes / performance** : le parseur ne tronque pas l'entrée
  (tronquer serait perdre) ; dédup `tools` par ensemble, balayage
  quotes consommant (pas de regex gourmande), messages d'issue sans
  segment brut, valeurs plafonnées à 80 caractères. **Borne
  d'entrée du consommateur : refuser un `ai_tool` de plus de 4096
  caractères avant mapping** (proposition Q7 à valider au
  branchement).

## Contrat consommateur (codes → usage)

| Code | Usage |
|---|---|
| `ok=False` (`not_a_string`, `empty`, `no_tool_found`, `glued_suffix`) | `canonical`/`tools` **inutilisables** |
| `slash_suffix_expanded` | ref `expanded=True` pas un outil existant tant que le registre ne l'a pas validée ; ref citée utilisable |
| `orphan_param` | `params` utilisables ; orphelin attribué à aucun outil, à remonter, pas à absorber |
| `mentioned_tool_not_promoted`, `mentioned_tool_truncated`, `mentioned_slash_expanded` | mention ≠ dépendance, ne jamais promouvoir côté consommateur |
| `param_conflict` | première valeur gardée, désaccord à remonter |
| `unbalanced_parentheses`, `empty_parentheses`, `unbalanced_quote` | note/param concerné non fiables, `raw` fait foi |
| `non_flat_name` | nom gardé tel quel, validation registre requise |

Le branchement matrice/registre/MCP devra ajouter un test
consommateur qui filtre selon cette table avant tout usage de
`tools`/`canonical` ; la suite v2 contient un double de filtrage de
démonstration (`test_consommateur_filtre_selon_contrat`), pas du code
de production.

## Preuves

- Suite v2 : `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest
  yourcut.catalogue.ai_tool_mapping_v2.test_ai_tool_mapping_v2`
  → **58 tests, OK** (0,021–0,283 s selon charge). Les 18 fixtures v1
  passent **inchangées** sous v2 (canonical/tools/params/note/
  catégorie identiques). Suite v1 relancée : 13 tests, OK (v1
  intacte).
- **Balayage lecture seule des 1320 `ai_tool` réels**
  (`docs/catalogue/agents/*.json`, 150 fichiers, aucun JSON modifié)
  comparé à la v1. Snapshot v1 au format Q6 (repr Python de
  `(fichier, index, raw, canonical, tools, params typés, category,
  categories, ok, codes, note, mentioned_tools)`) : 1320 lignes,
  230 356 octets, SHA-256
  `29e3190b3d7141a36893e06c60b8469ce7000b6d576f61cebce865b478fceba0`
  — **identique au hash de faisabilité du plan Q6**, extraction
  validée.
- Diffs v1→v2 sur les 1320, chiffres exacts :
  `canonical` **0**, `tools` **0**, `params` (types inclus) **0**,
  `category` **0**, `mentioned_tools` **0** ;
  `note` **1** (réordonnancement voulu :
  `yourcut.asset_probe (a etendre: r_frame_rate + verdict vfr/cfr)
  propose` → `a etendre: … ; propose`) ;
  `codes` **7 lignes** (`slash_suffix_expanded` ×5 sur les formes
  slash réelles, attendues ; `glued_suffix` ×2, voir ci-dessous) ;
  `ok` **2** et `categories` **2** (mêmes 2 lignes).
- État v2 sur le corpus : **1318/1320 `ok`** ; catégories `simple`
  863, `dotted` 361, `with_note` 30, `slash_list` 27, `with_params`
  23, `semicolon` 8, `plus` 4, `slash_suffix` 4 (identiques v1) ;
  codes `non_flat_name` ×368, `slash_suffix_expanded` ×5,
  `glued_suffix` ×2 ; 27 multi-outils, 30 avec params, 73 avec note,
  9 lignes avec mention / 9 `mentioned_refs` (origines
  `no_tool_segment` ×8, `parenthesized` ×1, **aucun**
  `mentioned_tool_not_promoted` sur le réel, comme prévu Q7) ;
  1351 refs dont 5 `expanded` ; 1136 canoniques / 1154 outils
  distincts ; longueur max 94 ; mapping des 1320 en ~0,11 s ;
  `json.dumps(to_dict(), allow_nan=False)` passe sur les 1320.

## Découverte corpus : `animation.2d` / `animation.3d` (décision requise)

Les plans affirmaient « 0 cas réel » pour `glued_suffix`. C'est faux :
`yourcut.animation.2d` (agent-039, id 342) et
`yourcut.animation.3d` (agent-039, id 343) sont tronqués en silence
par la v1 (canonique `animation`, note `.2d`/`.3d`, `ok=True`). Le v2
les signale (`glued_suffix`, `ok=False`, reste en note) conformément
à la liste fermée Q2, sans deviner une grammaire de nom à segment
commençant par un chiffre. **À trancher par l'intégrateur/registre** :
renommer ces outils (ex. `animation_2d`) dans les rapports, ou étendre
explicitement la grammaire des noms pointés — dans les deux cas, pas
de promotion silencieuse. C'est le seul écart au garde-fou corpus
« `ok` identique », et il est un vrai défaut de données, pas une
régression du parseur.

## Non vérifié / hors périmètre

- Validation des 1154 outils distincts (dont 5 développés slash, 9
  mentions, 2 tronqués) contre le registre des outils
  existants/renommés : rôle du prototype registre/alias.
- Comportement du consommateur final (matrice/registre/MCP) : non
  branché ; l'efficacité du « signaler plutôt que deviner » ne sera
  prouvée qu'avec le test consommateur du branchement et la borne
  d'entrée de 4096 caractères validée.
- Gate 0 Q6 non fait par cette tâche (aucun commit autorisé) :
  baseline git du prototype v1 et snapshot conservé hors commit
  restent à faire par le propriétaire ; le hash ci-dessus permet de
  vérifier que l'état disque n'a pas bougé.
- Interprétation du statut proposé/existant dans la note, choix du
  canonique quand l'outil secondaire est cité en premier : inchangés,
  limites assumées.
