# QA adversariale — prototype `ai_tool_mapping`

- **Date / méthode** : 2026-12-21, passe critic-loop (auditeur hostile) :
  lecture de `yourcut/catalogue/ai_tool_mapping/{mapping,fixtures_categories,test_ai_tool_mapping,__init__}.py`
  et de `docs/catalogue/ai-tool-mapping-prototype.md`, tests relancés,
  sondes lecture seule sur les 1320 `ai_tool` réels + sondes synthétiques
  hors distribution. **Aucun JSON/code modifié, aucun commit** (sondes dans
  `/tmp`, `PYTHONDONTWRITEBYTECODE=1`).
- **Verdict** : **valide pour les 1320 valeurs réelles actuelles** (tous les
  chiffres du prototype reproduits à l'identique), **pas encore sûr comme
  parseur général** avant intégration matrice/registre : 4 failles P1
  latentes (perte/invention silencieuses, JSON non strict), aucune déclenchée
  par les données réelles du jour.

## Preuves relancées

- `python3 -m unittest yourcut.catalogue.ai_tool_mapping.test_ai_tool_mapping -v`
  → **13 tests, OK** (0,066 s), exit 0.
- Sondes 1320 (`docs/catalogue/agents/*.json`, 150 fichiers, 1320 chaînes) :
  **1320/1320 `ok`** ; catégories principales `simple` 863, `dotted` 361,
  `with_note` 30, `slash_list` 27, `with_params` 23, `semicolon` 8,
  `plus` 4, `slash_suffix` 4 — **identiques au document**. Toutes catégories
  confondues : `dotted` 368, `with_note` 73, `with_params` 30,
  `slash_suffix` 5 (le 5ᵉ, `project_preferences_get/set …; lecture via …`,
  est classé `semicolon` en principal — nuance absente du document, pas une
  erreur). 27 multi-outils, 30 avec params, 73 avec note, 9 avec mention ;
  seul code émis `non_flat_name` ×368.
- Invariants vérifiés sur les 1320 : `raw` identique à l'entrée,
  `canonical == tools[0]`, `tools` sans doublon, `to_dict()` sérialisable
  JSON, aucun token `clé=valeur` du brut absent de `params`+`note`
  (30 bruts avec `=`), 1136 canoniques distincts / 1154 outils distincts,
  longueur max 94 car., mapping des 1320 en ~0,30 s.
- Les 9 `mentioned_tools` réels sont tous des mentions voulues
  (alias `project_get`, `preset propose format_preset` ×4,
  `propose/existant <outil>`) : aucune démotion accidentelle dans le réel.
  Les 5 `slash_suffix` réels sont tous des formes `get/set` ou
  `list/install` voulues. Params réels : 8 clés, valeurs `str` (25) /
  `int` (10) uniquement.

## P1 — à corriger avant intégration (latent, 0 cas réel)

1. **Perte silencieuse de paramètres d'un segment sans outil.**
   `mode=fullscreen; yourcut.a_x` et `(mode=fullscreen); yourcut.a_x`
   → `params={}`, `note=""`, aucun code : le paramètre disparaît
   (`_parse_params_and_note(head, {}, …)` jette le dict, `mapping.py:264-269`).
   Contredit « sans rien perdre ». Le token devrait aller en note ou en
   avertissement.
2. **Paramètre séparé par `;` dans une parenthèse : premier perdu, second
   gagne, sans conflit.** `yourcut.a_x (kind=audio; kind=image)`
   → `params={kind: image}`, `note="kind=audio;"`, aucun `param_conflict`
   (le `;` n'est pas un séparateur de tokens et `_PARAM_RE` l'exclut).
   Inverse de la règle documentée « première valeur gardée ».
   `(kind=audio;kind=image)` → aucun param, tout en note.
3. **Troncature/invention silencieuse avec `ok=True` et aucun code.**
   `yourcut.project-create` → canonique `project`, note `-create` ;
   `yourcut.foo/set` → invente `foo_set` ; `yourcut.foo_bar/baz_qux` →
   invente `foo_baz_qux` (limite déjà notée dans le document, mais sans
   signal machine) ; `yourcut.effects.glow.apply/set` → invente
   `effects.glow.apply_set`. Le développement slash n'émet **aucun** code
   d'avertissement : un consommateur ne distingue pas outil cité et outil
   fabriqué. Ajouter un code (ex. `slash_suffix_expanded`) et signaler un
   reste collé non séparateur (`-create`, `.` final).
4. **`to_dict()` « sérialisable JSON » faux hors cas réel.**
   `yourcut.a_x v=nan` (ou `inf`) → `json.dumps` produit `NaN`/`Infinity`,
   refusés par un parseur JSON strict ; `raw` non-chaîne `bytes`/`object`
   → `TypeError` dans `json.dumps(m.to_dict())`. Restreindre `_coerce_value`
   aux flottants finis et documenter/sérialiser le `raw` invalide.

## P2 — limites et incohérences

- **Note pas « mot pour mot »** : ordre queue-avant-parenthèses
  (`yourcut.asset_probe (a etendre: …) propose`, cas réel, note réordonnée
  `propose ; a etendre: …`), notes globales reléguées après celles des
  outils (`note libre; yourcut.a_x (propose)` → `propose ; note libre`),
  virgules et parenthèses retirées (`proposes, bloques` → `proposes bloques`),
  notes identiques d'outils distincts dédupliquées globalement (attribution
  préservée dans `tool_refs`), `()` vide jeté, `)` orphelin sans
  avertissement et réordonné (`(propose))` → note `) ; propose`).
  `raw` préservé atténue tout ceci.
- **Démotion silencieuse sans code** : séparateurs non reconnus
  (virgule, `+yourcut.…`, `+` collé, espaces insécables U+00A0) ou second
  outil en queue sans séparateur → outil en `mentioned_tools`, `ok=True`,
  aucun avertissement. Seul `mentioned_tools` le signale.
- **Catégorie incohérente pour l'invalide** : `no_tool_found`
  (`YourCut.project_create`, `yourcut.2fa_enable`, texte libre) →
  `category="with_note"`, alors que vide/non-chaîne → `"invalid"`.
  Un filtre sur `category` raterait ces échecs.
- **`mentioned_tools` appauvri** : suffixe slash perdu
  (`alias yourcut.b_y/set` → mention `b_y` seul), déduplication globale
  sans attribution au segment.
- **Conflits de params** : `mode=1` vs `mode=true` non signalé
  (`1 == True` en Python, types différents confondus) ; codes
  `param_conflict` dupliqués quand conflit intra-segment + inter-outils.
- **Typage des valeurs avec perte** : `007`→7, `1e3`→1000.0, `TRUE` reste
  chaîne (seuls `true/True/false/False` sont booléens), clés majuscules
  (`Flag=true`) partent en note, valeur quotée avec espace éclatée
  (`label='a b'` → `label="'a"`, note `b'`).
- **Refs `get/set` dupliquées** : les deux outils développés portent les
  mêmes `params`/`note`/`raw_segment` — attribution ambiguë, comptage de
  `tool_refs` = double comptage si le consommateur ne déduplique pas
  (sur le réel : 1351 refs = 1351 outils, cohérent).
- **API** : `raw` mutable conservé par référence (muter la liste/dict
  d'origine mute `mapping.raw`, contourne le `frozen`) ;
  `map_many("yourcut.a_x")` mappe caractère par caractère,
  `map_many(None)` lève — « ne lève jamais » ne vaut que pour `map_ai_tool`.
- **Performance** : RAS sur le réel (≤94 car.) ; synthétique 70–200 k car.
  ≈ 0,7–0,8 s, dédup `tools` en O(n²) théorique. Aucune E/S, aucun
  `eval`, regex sans backtracking catastrophique observé.

## Points solides confirmés

Pureté (aucune E/S, entrées non mutées), `params` immuable
(`MappingProxyType`, dataclass `frozen`), mention jamais promue en outil,
conflit intra-segment signalé avec première valeur gardée (hors cas `;`),
parenthèse ouvrante non fermée signalée sans perte, invalides sans
exception avec `raw` préservé, dédup des outils en gardant l'ordre,
fixtures couvrant les 8 catégories (18 cas).

## Non vérifié

- Aucune validation contre le registre des outils existants (hors périmètre
  assumé du prototype) : les 1154 outils distincts ne sont pas confrontés
  aux outils réellement enregistrés/renommés.
- Comportement chez le consommateur final (matrice/registre/MCP) : non
  intégré, donc impact réel des P1/P2 non mesuré en aval.
- Fichiers du prototype et rapports `agents/` non suivis par git au moment
  de la QA (`??` dans `git status`) : la QA porte sur l'état du disque,
  pas sur un commit.
