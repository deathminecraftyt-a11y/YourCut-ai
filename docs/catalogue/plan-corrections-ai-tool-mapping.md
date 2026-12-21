# Plan de corrections — prototype `ai_tool_mapping` (4 P1 + P2 QA)

- **Date** : 2026-12-21. **Zone exclusive de ce plan** : ce fichier seul.
  Aucun code/JSON modifié, aucun commit par cette tâche.
- **Sources lues** : `docs/catalogue/qa-ai-tool-mapping.md`,
  `docs/catalogue/ai-tool-mapping-prototype.md`, et le code complet
  `yourcut/catalogue/ai_tool_mapping/` (`mapping.py` 352 l.,
  `fixtures_categories.py` 88 l., `test_ai_tool_mapping.py` 99 l.,
  `__init__.py` 14 l.). Skill `root-cause-debugger` appliqué :
  reproduire d'abord, éliminer les hypothèses, corriger à la racine,
  un test de non-régression par défaut, suite complète verte.
- **Reproduction indépendante relancée pour ce plan** (sondes jetables,
  `PYTHONDONTWRITEBYTECODE=1`, aucun fichier conservé) : les 4 P1 et les
  P2 se reproduisent exactement comme décrits par la QA ; suite actuelle
  relancée : `Ran 13 tests … OK` ; corpus réel relu en lecture seule :
  **1320/1320 `ok`**, catégories `simple` 863, `dotted` 361,
  `with_note` 30, `slash_list` 27, `with_params` 23, `semicolon` 8,
  `plus` 4, `slash_suffix` 4, seul code `non_flat_name` ×368 —
  identiques à la QA. Deux précisions trouvées au passage, rattachées
  aux défauts existants (pas de nouveau défaut) : `v=1e999` donne aussi
  `inf` (P1-4, débordement float, pas seulement `nan`/`inf` littéraux),
  et un `raw` liste passe `json.dumps` mais reste mutable par référence
  (P2-API).
- **Périmètre de la future correction** : `mapping.py` (tous les
  défauts), `test_ai_tool_mapping.py` (tests de régression),
  `fixtures_categories.py` (seulement si une note de fixture change par
  la correction d'ordre, P2-5 — à justifier cas par cas),
  `ai-tool-mapping-prototype.md` (alignement documentaire final :
  nouveaux codes, contrat `note`/`raw`/`map_many`).
  Hors périmètre, inchangés : les 1320 JSON `agents/`, la matrice, le
  registre/alias des outils, le MCP. Aucun appelant Python du paquet
  n'existe hors de lui-même dans `yourcut/` (grep relancé pour ce plan) :
  c'est le moment de durcir le contrat, avant que la matrice ou le
  registre ne s'y branchent.
- **Décisions par défaut de ce plan** (à valider par l'intégrateur,
  alternatives notées à chaque défaut) : on **signale** plutôt qu'on ne
  devine — aucun séparateur nouveau promu, aucun paramètre orphelin
  attribué à un outil, aucun suffixe slash restreint sans registre pour
  trancher. `ok` ne change de valeur que pour le reste collé au nom
  d'outil (P1-3b, nom tronqué = canonique faux) ; tout le reste est
  avertissement codé, mapping utilisable.

## Vue d'ensemble

| # | Gravité | Défaut | Cause racine (`mapping.py`) | Correction en une phrase |
|---|---|---|---|---|
| 1 | P1 | Paramètre d'un segment sans outil perdu en silence | `:259,261` : `_parse_params_and_note(head, {}, …)` jette le dict rempli | Paramètre orphelin conservé verbatim en note + code `orphan_param` |
| 2 | P1 | `;` dans une parenthèse : 1ᵉʳ param perdu, 2ᵉ gagne, sans conflit | `:201` tokenise sur `[,\s]+` seulement, `:46` `_PARAM_RE` exclut `;` | Découper aussi sur `;` dans le fragment, conflit signalé, 1ʳᵉ valeur gardée |
| 3 | P1 | Troncature/invention silencieuses, `ok=True`, aucun code | `:263-270` développement slash sans issue ; `:278` queue collée (`-create`) traitée comme note ordinaire | Code `slash_suffix_expanded` + `ToolRef.expanded` ; reste collé au nom → erreur `glued_suffix`, `ok=False` |
| 4 | P1 | `to_dict()` non JSON strict (`NaN`/`Infinity`, `raw` bytes/object) | `:118-130` `_coerce_value` accepte les flottants non finis ; `:97-112` `raw` recopié tel quel | Flottant non fini → chaîne d'origine gardée ; `raw` non-chaîne sérialisé en `repr` dans `to_dict()` |
| 5 | P2 | Note réordonnée, ponctuation retirée, dédup globale, `)` orphelin muet | `:278-282` queue avant parenthèses, `:305-307` notes d'outils avant globales + dédup par texte, `:163-186` `)` orphelin ignoré | Note reconstruite dans l'ordre des segments ; dédup par segment, pas par texte ; `)` orphelin codé ; normalisation documentée |
| 6 | P2 | Démotion silencieuse (virgule, `+` collé, U+00A0, 2ᵉ outil en queue) | `:189-218` mentions collectées sans origine ni issue | Origine de la mention suivie ; mention hors parenthèses → code `mentioned_tool_not_promoted` |
| 7 | P2 | `no_tool_found` classé `with_note`, pas `invalid` | `:309-334` catégorie calculée avant le test `if not tools`, jamais corrigée | Sans outil : `category="invalid"`, `categories=("invalid",)` |
| 8 | P2 | `mentioned_tools` : suffixe slash perdu, pas d'attribution | `:198-199` seul `m.group(1)` gardé, suffixe `group(2)` ignoré | Même développement slash que `tools` (helper partagé), attribution dans le message d'issue (P2-6) |
| 9 | P2 | Conflits de params : `1` vs `true` confondus, codes dupliqués | `:207,298` comparaison `!=` seule (`1 == True`) ; fusion `:295-304` re-signale le conflit intra-segment | Comparaison sensible au type ; conflit déjà signalé non re-signalé à la fusion |
| 10 | P2 | Typage avec perte (`007`→7, `TRUE` chaîne, `Flag=` en note, quoté éclaté) | `:46` clé `[a-z]` seulement ; `:118-130` coercition sans forme canonique ; `:201` split sur espaces | Coercition seulement en forme canonique, clés majuscules acceptées, valeur quotée reconnue |
| 11 | P2 | Refs `get/set` dupliquées indiscernables (mêmes params/note/segment) | `:283-289` une ref par nom développé, aucun marqueur | Champs additifs `ToolRef.expanded` et `ToolRef.segment_index` |
| 12 | P2 | API : `raw` mutable par référence ; `map_many("…")` par caractère, `map_many(None)` lève | `:225,233` `raw=raw` sans copie ; `:350-352` aucune garde d'entrée | Copie défensive du `raw` invalide ; `map_many` refuse chaîne/bytes/non-itérable en `TypeError` explicite |
| 13 | P2 | Dédup `tools` en O(n²) théorique | `:291-294` `if ref.name not in tools` sur liste | Ensemble `seen` en parallèle, ordre gardé |

**Invariants globaux à établir et tester** (ils résument P1-1 à P1-4) :
aucune perte ni invention silencieuse — tout token `clé=valeur` du brut
se retrouve dans `params`, dans `note` ou dans un message d'issue ;
tout outil de `tools` non cité tel quel dans le brut est marqué
`expanded` et codé ; tout outil cité mais non promu est dans
`mentioned_tools` et, hors parenthèses, codé ; `to_dict()` passe
`json.dumps(..., allow_nan=False)` pour **toute** entrée, valide ou
non ; `params` reste la fusion des `tool_refs[].params` (rien dans
`params` qui ne soit dans une ref) ; `canonical == tools[0]` ou `None`.

**Compatibilité corpus réel (garde-fou de chaque lot)** : sur les 1320
`ai_tool` réels, `canonical`, `tools`, `params`, `category` et `ok`
doivent rester **strictement identiques** avant/après. Seuls changements
attendus et à lister dans le rapport de correction : notes réordonnées
(P2-5, au moins le cas réel `asset_probe`), codes nouveaux
`slash_suffix_expanded` sur les 5 formes slash réelles (4 en catégorie
principale + 1 classée `semicolon`), et éventuellement
`mentioned_tool_not_promoted` sur les mentions réelles hors parenthèses
(à mesurer : les 9 mentions réelles ne sont pas toutes parenthésées).
Tout autre diff sur les 1320 = régression, lot refusé.

## P1-1 — Paramètre d'un segment sans outil perdu

### Reproduction (relancée)

```
mode=fullscreen; yourcut.a_x        -> params {} note '' codes () ok True
(mode=fullscreen); yourcut.a_x      -> params {} note '' codes () ok True
```

### Cause racine

Le segment sans outil en tête part en note via
`_parse_params_and_note(head, {}, global_notes, …)` (`:259`, idem
parenthèses `:261`) : la fonction classe correctement `mode=fullscreen`
dans le dict… jeté à l'appel. Le token n'est ni dans `params`, ni dans
`note`, ni codé — contredit « sans rien perdre » du prototype.
Hypothèse éliminée : le découpage `;` est correct (le segment existe,
l'outil suivant est trouvé) ; seule la destination du paramètre est
perdue.

### Correction à la racine (décision par défaut : note + code, pas d'attribution)

- Ne **pas** fusionner le paramètre orphelin dans `params` : il
  n'appartient à aucun outil cité, l'attribuer au suivant serait
  deviner, et cela casserait l'invariant `params` = fusion des refs.
- `_parse_params_and_note` signale les paramètres trouvés dans un
  segment sans outil : token d'origine conservé **verbatim** en note
  (ex. `mode=fullscreen`, pas la valeur coercée — `code=007` orphelin
  doit rester `007`) + issue `orphan_param` nommant la clé et le
  segment. Mécanique au choix de l'implémenteur : paramètre optionnel
  `orphan: list | None` ou retour de la liste des `(clé, token)` ;
  l'appelant outil-en-tête ne change pas de comportement.
- `ok` reste `True` (avertissement) : le mapping de l'outil cité est
  sain, seul le qualificateur global est à trancher par le consommateur.

### Tests de régression

- Les deux formes ci-dessus : `params == {}`, `note` contient
  `mode=fullscreen`, `orphan_param` dans `codes`, `ok` vrai,
  `tools == ("a_x",)`.
- Orphelin + paramètre propre sans conflit inventé :
  `mode=fullscreen; yourcut.a_x (mode=window)` → `params ==
  {"mode": "window"}`, **aucun** `param_conflict`, orphelin en note.
- Orphelin au milieu d'une note libre, ordre gardé :
  `a verifier mode=x; yourcut.a_x` → note contient les deux, dans
  l'ordre.

## P1-2 — `;` dans une parenthèse inverse la règle de conflit

### Reproduction (relancée)

```
yourcut.a_x (kind=audio; kind=image)  -> params {kind: image} note 'kind=audio;' codes ()
yourcut.a_x (kind=audio;kind=image)   -> params {} note 'kind=audio;kind=image' codes ()
```

### Cause racine

Double exclusion : `_split_top_level` ne découpe pas `;` en profondeur
> 0 (correct, `:133-160`), mais `_parse_params_and_note` tokenise le
contenu de la parenthèse sur `[,\s]+` (`:201`) et `_PARAM_RE` exclut
`;` de la valeur (`:46`) : le token `kind=audio;` échoue au regex,
part en note, et `kind=image` gagne — inverse exact de la règle
documentée « première valeur gardée, conflit signalé ». Sans espace,
les deux paramètres sont perdus en note.

### Correction à la racine

- Dans `_parse_params_and_note`, découper aussi le fragment sur `;`
  avant tokenisation (boucle sur `text.split(";")`, chaque morceau
  classé comme aujourd'hui). Les morceaux de note sont rejoints par le
  ` ; ` habituel : une note parenthésée contenant `;` le conserve à la
  reconstruction.
- Ne pas toucher `_split_top_level` : `;` hors parenthèses reste le
  séparateur de segments, `;` dedans devient séparateur de tokens —
  même sémantique des deux côtés, c'est la racine du défaut.
- Vérifier le corpus : aucun `;` parenthésé réel (QA) → diff 1320 nul
  attendu sur ce point.

### Tests de régression

- Les deux formes ci-dessus → `params == {"kind": "audio"}` (première
  gardée), `param_conflict` **exactement une fois**, note vide.
- Sans conflit : `yourcut.a_x (kind=audio; mode=x)` → les deux params.
- Note avec `;` préservée : `yourcut.a_x (propose; a verifier)` →
  note contenant `propose` et `a verifier` séparés par `;`, aucun param.

## P1-3 — Troncature et invention silencieuses

### Reproduction (relancée)

```
yourcut.project-create            -> tools (project,) note '-create' codes () ok True
yourcut.foo/set                   -> tools (foo, foo_set) codes ()
yourcut.foo_bar/baz_qux           -> tools (foo_bar, foo_baz_qux) codes ()
yourcut.effects.glow.apply/set    -> tools (effects.glow.apply, effects.glow.apply_set)
                                     codes (non_flat_name,)   # rien sur l'invention
yourcut.a_x.                      -> tools (a_x,) note '.' codes ()
```

### Cause racine

Deux mécanismes, même famille « le parseur fabrique sans le dire » :
(a) le développement slash (`:263-270`) crée un second outil jamais
cité tel quel, sans issue — un consommateur ne distingue pas outil cité
et outil fabriqué, alors que `non_flat_name` montre que le prototype
sait signaler ; (b) la queue collée au nom (`tail = head[m.end():]`,
`:278`) est classée comme note ordinaire : `project-create` devient
l'outil `project` + note `-create`, canonique faux mais `ok=True`.

### Correction à la racine

- **(a) Développement slash** : garder le développement générique
  (les 5 formes réelles sont voulues ; restreindre aux paires
  `get/set`, `list/install` exigerait le registre pour trancher les
  autres formes — hors périmètre), mais le rendre visible :
  issue `slash_suffix_expanded` par développement, message nommant la
  forme source et l'outil fabriqué (`foo_bar/baz_qux` → `foo_baz_qux`),
  **et** champ additif `ToolRef.expanded: bool = False` (vrai pour la
  seule ref fabriquée), exposé dans `to_dict()`. Le code sert au
  filtrage global, le champ à l'attribution par outil (voir P2-11).
  `ok` reste vrai : avertissement, à valider contre le registre en aval.
- **(b) Reste collé** : si le caractère immédiatement après le match
  `_TOOL_RE` dans `head` n'est ni blanc, ni fin de segment, ni un
  séparateur reconnu déjà consommé (cas visés : `-`, `.`, `/` non
  suivi d'un suffixe valide, `+` collé au nom), émettre l'erreur
  `glued_suffix` et ajouter ce code à `_ERROR_CODES` (`:115`) :
  `ok=False`, le reste collé reste en note, `raw` préservé. Justification
  du passage en erreur (seul changement d'`ok` du plan) : contrairement
  à `non_flat_name` où le nom est complet, ici le canonique est
  tronqué — l'utiliser appellerait le mauvais outil. 0 cas réel.
  Alternative si l'intégrateur refuse le changement d'`ok` :
  avertissement `glued_suffix` seul — mais alors le consommateur doit
  filtrer ce code avant tout usage du canonique, à documenter en gras.
- Extraire le développement en helper `_expand_slash(name, suffix)`
  partagé avec P2-8 (mentions) : une seule règle de fabrication.

### Tests de régression

- `yourcut.workspace_layout_get/set (proposé)` → outils inchangés,
  `slash_suffix_expanded` présent, refs : `expanded` faux puis vrai.
- `foo/set`, `foo_bar/baz_qux`, `effects.glow.apply/set` → code
  présent à chaque fois (le dernier cumule `non_flat_name` +
  `slash_suffix_expanded`).
- `yourcut.project-create`, `yourcut.a_x.`, `yourcut.a_x-foo` →
  `ok` faux, `glued_suffix` présent, reste en note, `raw` inchangé.
- Non-régression : queue séparée par un blanc reste une note sans
  erreur (`yourcut.color_update sections.hsl luma` déjà en fixture).

## P1-4 — `to_dict()` n'est pas du JSON strict hors cas réel

### Reproduction (relancée)

```
yourcut.a_x v=nan   -> params {v: nan} ; json.dumps -> {"v": NaN}  (refusé en strict)
yourcut.a_x v=inf   -> idem Infinity ;  v=1e999 -> inf aussi (débordement)
map_ai_tool(b"yourcut.a_x").to_dict()  -> json.dumps lève TypeError
map_ai_tool(object()).to_dict()        -> idem
```

### Cause racine

`_coerce_value` (`:118-130`) renvoie tout `float(text)` réussi, y
compris non fini (`nan`, `inf`, débordement `1e999`) ; `json.dumps`
les émet en constantes `NaN`/`Infinity` hors RFC 8259. Et `to_dict()`
(`:97-112`) recopie `raw` tel quel : pour une entrée non-chaîne, le
dict hérite d'un objet non sérialisable, contredisant le contrat
« sérialisable JSON » du prototype. Les params des refs passent par la
même coercition : corriger `_coerce_value` corrige les deux niveaux.

### Correction à la racine

- `_coerce_value` : après `float(text)`, ne garder le flottant que si
  `math.isfinite` ; sinon rendre la **chaîne d'origine** (`"nan"`,
  `"1e999"`) — information préservée, JSON valide, pas de valeur
  inventée. Idem pour le sous-débordement `1e-999` → `0.0` : forme non
  canonique, chaîne gardée (voir P2-10).
- `to_dict()` : `raw` sérialisé tel quel si `str`, sinon `repr(raw)`
  (chaîne de debug) ; le champ `raw` de l'objet garde la valeur
  d'origine (copie défensive, P2-12). Documenter : dans le dict, un
  `raw` non-chaîne est une représentation, pas la valeur.
- Oracle de test : `json.dumps(m.to_dict(), allow_nan=False)` doit
  réussir pour toute entrée — c'est lui qui prouve « JSON strict »,
  pas `json.dumps` nu.

### Tests de régression

- `v=nan`, `v=inf`, `v=-inf`, `v=1e999` → param chaîne d'origine,
  `allow_nan=False` passe, `ok` vrai.
- Invalides `None, 42, b"…", object(), ["yourcut.x"], {"ai_tool": 1}` →
  `allow_nan=False` passe pour chacun, `ok` faux, codes inchangés.
- Flottant fini ordinaire inchangé : `ratio=1.5` → `1.5` (float).

## P2-5 — Note : ordre, dédup, parenthèses orphelines

Reproductions relancées : `yourcut.asset_probe (a etendre: x) propose`
→ note `propose ; a etendre: x` (queue avant parenthèse, cas réel) ;
`note libre; yourcut.a_x (propose)` → `propose ; note libre` (global
relégué) ; `(propose))` → note `) ; propose` sans code ; `()` jeté.

Causes : queue parsée avant les groupes (`:278-282`), notes de refs
avant notes globales (`:305`), dédup par texte sur tout le mapping
(`:307` — deux outils distincts avec la même note en perdent une),
`_extract_parentheses` (`:163-186`) ignore `)` à profondeur 0 et les
groupes vides.

Correction : reconstruire la note **dans l'ordre d'apparition** —
suivre une liste ordonnée de `(index_segment, position, texte)` pour
toutes les notes (globales et d'outils) et n'en dédupliquer que les
répétitions issues du même segment développé `get/set` (même
`segment_index`, P2-11), jamais deux segments distincts au texte
identique. `)` orphelin → issue `unbalanced_parentheses` (même code
que l'ouvrante non fermée, message précisant le sens) et caractère
conservé en note à sa place ; `()` vide → même famille de signal ou
silence documenté, au choix, mais pas de note inventée.
Ponctuation (virgules/parenthèses retirées par la tokenisation
`:201`) : **ne pas** promettre le mot pour mot — corriger le document
en « texte restant normalisé (ponctuation `,;()` retirée, ordre
préservé), `raw` fait foi ». Restaurer la ponctuation exigerait un
tokenizer à spans pour un gain faible tant que `raw` est préservé ;
si l'intégrateur la veut, c'est un lot séparé avec ses fixtures.

Tests : les 4 formes ci-dessus (ordre restauré, code présent) ;
`yourcut.a_x (propose); yourcut.b_y (propose)` → note contenant deux
fois `propose` (segments distincts) ; fixture `get/set` → note une
seule fois. Impact corpus : lister les notes réelles dont l'ordre
change (au moins `asset_probe`) dans le rapport de correction.

## P2-6 — Démotion silencieuse d'un second outil

Reproductions relancées : `yourcut.a_x, yourcut.b_y`,
`yourcut.a_x +yourcut.b_y`, `yourcut.a_x\u00a0+\u00a0yourcut.b_y` →
`b_y` en `mentioned_tools`, `ok=True`, aucun code. Cause :
`_parse_params_and_note` collecte les mentions (`:198-199`) sans
origine ; une mention en parenthèse (alias voulu, documenté) et une
mention par séparateur non reconnu sont indiscernables.

Correction : suivre l'origine de chaque mention (parenthèse vs queue/
segment hors parenthèses — le paramètre `mentioned` devient liste de
`(nom, origine, segment)` ou deux listes). Mention **hors
parenthèses** → issue `mentioned_tool_not_promoted` nommant l'outil
et le segment ; mention parenthésée → aucun code (comportement
documenté actuel). **Ne pas** promouvoir virgule/`+` collé/U+00A0 en
séparateurs : signaler, pas deviner (décision par défaut ; promouvoir
U+00A0 seul serait défendable mais change `tools` sur entrée future
sans preuve de besoin). Mesurer sur les 1320 combien de mentions
réelles reçoivent le code et le lister.

Tests : les 3 formes ci-dessus + second outil en queue sans
séparateur (`yourcut.a_x yourcut.b_y`) → code présent, `tools`
inchangé ; alias parenthésé existant → toujours aucun code nouveau.

## P2-7 — Catégorie des échecs `no_tool_found`

Reproductions relancées : `YourCut.project_create`,
`yourcut.2fa_enable`, `texte libre` → `ok=False`, code
`no_tool_found`, mais `category="with_note"`. Cause : catégorie
calculée (`:309-327`) avant l'ajout de l'issue (`:330-334`), jamais
corrigée ; seuls vide/non-chaîne passent par `invalid` (`:221-240`).

Correction : dans le bloc `if not tools`, forcer
`category="invalid"` et `categories=("invalid",)` (la note reste le
texte, `raw` préservé). Contrat résultant, à documenter :
`category == "invalid"` ⇔ aucun outil identifiable ; un mapping
`ok=False` pour `glued_suffix` (P1-3b) garde sa catégorie de forme,
puisqu'un outil a été lu. 0 cas réel, diff corpus nul.

Tests : les 3 formes + vide + non-chaîne → tous `invalid` ;
`yourcut.a_x-foo` → catégorie de forme, `ok` faux.

## P2-8 — `mentioned_tools` appauvri

Reproduction relancée : `yourcut.a_x (alias yourcut.b_y/set)` →
mention `b_y` seul, le `/set` est perdu. Cause : `:198-199` ne garde
que `group(1)`. Correction : appliquer le helper `_expand_slash` de
P1-3 aux mentions (mention développée = `b_y` **et** `b_y_set`, ordre
gardé, dédup existante conservée) ; pas de code
`slash_suffix_expanded` pour une mention (rien n'entre dans `tools`),
mais l'attribution au segment passe par le message de
`mentioned_tool_not_promoted` quand il s'applique (P2-6). Ajouter un
champ d'attribution structuré (`mentioned_refs`) est hors lot sauf
besoin du consommateur — à décider à l'intégration, pas avant.

Tests : forme ci-dessus → `mentioned_tools == ("b_y", "b_y_set")` ;
alias simple existant inchangé.

## P2-9 — Conflits de paramètres : types confondus, codes dupliqués

Reproductions relancées : `yourcut.a_x mode=1 (mode=true)` → aucun
conflit (`1 == True`) ; `yourcut.a_x kind=audio (kind=image);
yourcut.b_y kind=video` → `param_conflict` **deux fois** pour le même
désaccord (intra-segment `:207`, puis fusion `:298`).

Correction : comparaison sensible au type aux deux endroits —
conflit si `type(a) is not type(b) or a != b` (donc `1` vs `1.0`
aussi signalé, première gardée : le type fait partie de la valeur
citée). Dédupliquer les conflits : mémoriser les
`(clé, valeur_gardée, valeur_rejetée)` déjà signalés et ne pas
re-signaler le même à la fusion ; un troisième désaccord distinct sur
la même clé produit bien un second code.

Tests : `mode=1`/`mode=true` et `mode=1`/`mode=1.0` → conflit,
première gardée avec son type ; forme dupliquée ci-dessus → code
exactement une fois ; trois valeurs distinctes → deux codes.

## P2-10 — Typage des valeurs avec perte

Reproduction relancée :
`yourcut.a_x code=007 ratio=1e3 flag=TRUE Flag=true label='a b'` →
`{code: 7, ratio: 1000.0, flag: 'TRUE', label: "'a"}`, note
`Flag=true b'`. Causes : `_coerce_value` sans forme canonique
(`:118-130`), clé `[a-z]` seulement (`:46`), split sur espaces avant
reconnaissance des quotes (`:201`).

Correction (conservatrice, `raw` reste la référence) :

- **Int** : coercer seulement la forme canonique `-?(0|[1-9][0-9]*)` ;
  `007` reste la chaîne `"007"` (un zéro de tête signale un code, pas
  une quantité).
- **Float** : fini (P1-4) et forme décimale/exponentielle ordinaire ;
  `1e3` peut rester `1000.0` **si documenté**, ou chaîne si
  l'intégrateur veut zéro perte — décision à trancher dans le lot,
  test à l'appui dans les deux cas. Par défaut : documenter, ne pas
  changer (aucun float réel dans les 1320).
- **Bool** : accepter `true`/`false` insensible à la casse
  (`TRUE` → `True`) — forme d'écriture, pas perte d'information.
- **Clés** : `[A-Za-z][A-Za-z0-9_]*`, casse préservée (`Flag` ≠
  `flag`, pas de fusion silencieuse).
- **Valeur quotée** : reconnaître `clé='…'` / `clé="…"` (espaces
  inclus) avant le split sur espaces, valeur déquotée dans `params` ;
  quote non fermée → token en note + pas de param inventé.

Impact corpus attendu nul (params réels : 8 clés minuscules, valeurs
`str`/`int` canoniques) — à prouver par le diff 1320.

Tests : chaque forme ci-dessus isolément + `width=1920 draft=true`
existant inchangé.

## P2-11 — Refs développées indiscernables

Cause : `:283-289` crée une ref par nom développé avec mêmes
`params`/`note`/`raw_segment`. Correction additive (aucun champ
existant retiré/renommé) : `ToolRef.expanded: bool = False` (P1-3) et
`ToolRef.segment_index: int = 0` (rang du segment source), exposés
dans `to_dict()`. Contrat documenté : compter des **segments** =
dédupliquer sur `segment_index` ; compter des **outils** = `tools`.
C'est aussi le support de la dédup de note par segment (P2-5).

Tests : `get/set` → deux refs, même `segment_index`, `expanded`
faux/vrai ; `a + b` → indices 0 et 1 ; `to_dict()` contient les deux
champs.

## P2-12 — API : `raw` mutable, `map_many` sans garde

Reproductions relancées : muter la liste passée à `map_ai_tool` mute
`mapping.raw` (contourne le `frozen`) ; `map_many("yourcut.a_x")`
mappe 11 caractères (11 canoniques `None`) ; `map_many(None)` lève
`TypeError` brut. Causes : `raw=raw` sans copie (`:225,233`),
`map_many` sans validation (`:350-352`).

Correction : copie défensive du `raw` non-chaîne à la construction
(`copy.deepcopy`, repli sur la référence si la copie échoue — objet
exotique — en le documentant) ; l'égalité `m.raw == entrée` des tests
existants tient. `map_many` : refuser `str`/`bytes` et non-itérable
par un `TypeError` explicite nommant le type reçu (erreur de
programmation, pas donnée illisible : lever est correct ici) ;
documenter que « ne lève jamais » vaut pour `map_ai_tool` et pour les
**éléments** de `map_many`, pas pour le conteneur.

Tests : mutation après coup sans effet sur `m.raw` (liste et dict) ;
`map_many("…")`, `map_many(b"…")`, `map_many(None)` → `TypeError` ;
`map_many` existant inchangé.

## P2-13 — Performance

RAS sur le réel (≤ 94 car., 1320 mappings ≈ 0,30 s selon la QA).
Seul point : dédup `tools` en O(n²) (`:291-294`) → ensemble `seen`
parallèle, ordre préservé, trois lignes. Pas de plafond de longueur
inventé (tronquer serait perdre) ; si un consommateur veut une borne,
c'est son contrat d'entrée, pas celui du parseur. Pas de test de
performance en suite unitaire (fragile) : sonde manuelle consignée
dans le rapport de correction si le lot touche la boucle.

## Lots d'exécution et ordre

1. **Lot A — P1 (bloquant avant intégration matrice/registre)** :
   P1-1, P1-2, P1-3 (avec `ToolRef.expanded` et le helper
   `_expand_slash`), P1-4. Tests de régression P1 dans
   `test_ai_tool_mapping.py` (nouvelle classe par défaut,
   `subTest` par forme). Critère de sortie : reproductions P1
   inversées, 13 tests existants verts, diff 1320 limité aux codes
   `slash_suffix_expanded` attendus.
2. **Lot B — P2 contrat** : P2-6, P2-7, P2-8, P2-9, P2-10.
   Critère : diff 1320 limité aux codes `mentioned_tool_not_promoted`
   mesurés et listés ; aucun `canonical`/`tools`/`params`/`category`
   réel modifié.
3. **Lot C — P2 fidélité/API** : P2-5, P2-11 (`segment_index`),
   P2-12, P2-13, puis alignement documentaire
   (`ai-tool-mapping-prototype.md` : table des codes complète,
   contrat `note` normalisée, `raw` dans `to_dict`, `map_many`,
   `category == "invalid"`) et fixtures seulement si une note change.
   Critère : notes réelles réordonnées listées une à une.

Chaque lot : un seul commit logique, rapport avec preuves (sortie de
suite, diff 1320), aucun JSON `agents/` touché. Les lots B et C
peuvent fusionner si l'intégrateur préfère, le lot A reste séparé :
c'est lui qui conditionne l'intégration.

## Suite de régression à livrer (récapitulatif)

- Existante : 13 tests, doivent rester verts sans modification sauf
  justification explicite (fixture de note, P2-5).
- Nouvelles classes, une par défaut P1/P2 ci-dessus, formes exactes
  des reproductions QA + formes relancées dans ce plan, en `subTest`.
- Invariants transverses sur un corpus synthétique (toutes les formes
  des reproductions + fixtures) : `raw` préservé,
  `canonical == tools[0]` ou `None`, `params` = fusion des refs,
  `json.dumps(to_dict(), allow_nan=False)` sans exception, tout token
  `clé=valeur` du brut retrouvé dans `params`/`note`/message d'issue.
- Garde-fou corpus réel (sonde de rapport, pas test unitaire couplé
  aux JSON) : avant/après sur les 1320, diff limité aux changements
  attendus listés en tête de plan ; commande et sortie consignées
  dans le rapport de chaque lot.
- Commande de suite :
  `python3 -m unittest yourcut.catalogue.ai_tool_mapping.test_ai_tool_mapping -v`
  depuis la racine du dépôt, exit 0 exigé.

## Non-objectifs / non vérifié

- Validation contre le registre des outils existants/renommés (les
  1154 outils distincts réels, dont les 5 développés slash) : rôle du
  prototype registre/alias, pas de ce parseur ; les codes ajoutés ici
  sont précisément ce qui permettra à ce contrôle d'exister.
- Interprétation du statut proposé/existant dans la note, choix du
  canonique quand l'outil secondaire est cité en premier : inchangés,
  limites assumées du prototype.
- Comportement du consommateur final (matrice/registre/MCP) : non
  intégré, impact aval des nouveaux codes non mesuré — à vérifier au
  branchement, notamment le filtrage de `glued_suffix` si l'alternative
  « avertissement seul » est retenue en P1-3b.
- Fichiers du prototype non suivis par git au moment de la QA et de ce
  plan : les numéros de ligne valent pour l'état du disque du
  2026-12-21, à re-vérifier si le code bouge avant le lot A.
