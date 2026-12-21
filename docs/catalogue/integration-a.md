# Intégration vague A — branchement IA : transitions, keyframes, texte, vitesse

Plan d'implémentation (aucun code dans ce document). Zone : opérations
sémantiques `yourcut.*` du MCP **local** (plan_preview → approbation hors
MCP → apply journalisé). Hors périmètre : déploiement `yourcut.*` dans le
MCP Quantum unique (dernière étape absolue, décision Nlox), rendu Craft,
courbes de vitesse / reverse / freeze (matrice 193-194, 271 : vague
ultérieure), police/couleur/taille libres pour le texte.

## 1. État constaté (lecture du code, 2026-12-21)

| Domaine | Existe déjà | Manque = le branchement |
|---|---|---|
| Transitions | Schéma MCP `yourcut.transition_set` (`server.py:335`, 8 kinds = `DEFAULT_TRANSITION_CATALOG` de `read_tools.py:254`), scope write (`scopes.py:128`), entrée `semantic.toml:162` → `trim.applyDefaultTransition` (`rules.toml:222`), lecture `yourcut.transition_catalog` prouvée | Aucun kind dans `core/operations.py:CATALOG` (10 kinds) → `_NOT_WIRED` (`server.py:523`), refus honnête `write_not_available` testé (`test_agent_loop.py:391`) |
| Keyframes | Schéma `yourcut.keyframe_set` (`server.py:373` : property ∈ opacity/scale/x/y/rotation/gain_db/intensity, interpolation linear/hold/bezier), scope write, bundle valide `effects[].params.<p>.keyframes` ticks triés (`bundle.py:477`), `semantic.toml` cite `effects.addKeyframe` via `effect_update` | Idem : aucun kind catalogue → `_NOT_WIRED` (`server.py:525`). `value` du schéma MCP **non bornée**. Pas d'entrée `yourcut.keyframe_set` dans `semantic.toml` |
| Texte | Sous-titres branchés bout en bout (`caption.set/remove`, `captions_update` dans `_PLAN_TOOLS`), 6 templates titres/lower-third (`yourcut/templates/`, validés) | Aucun texte à l'écran (titre/lower-third) comme entité timeline : ni kind, ni outil MCP, ni section bundle, ni scope |
| Vitesse | Bundle valide `clips[].speed` nombre > 0 ou `{num, den}` (`bundle.py:455`) ; `agent_loop._merge_state_into_doc` préserve le champ existant par deepcopy | Ni kind, ni outil, ni scope ; `derive_state` **ignore** `speed` (un clip à vitesse ≠ 1 serait réécrit sans que le plan le voie : à corriger dans cette vague) |

Chaîne à suivre (modèle `captions_update`, déjà prouvée) :
`core/operations.CATALOG` → `mcp/write_path` (encodage milli, hash de plan)
→ `mcp/agent_loop.derive_state/_merge_state_into_doc` (bundle ⇄ état)
→ `mcp/server._operations_for` + `_PLAN_TOOLS` → `scopes` → `semantic.toml`/`rules.toml`.

Contraintes structurantes :

- État documentaire = `{"clips","captions","effects"}` exactement
  (`operations._validate_state`) : toute nouvelle section casse les
  constructeurs d'état (derive, fixtures de tests, projection write_path).
- Hash de plan sans flottant : `write_path._FLOAT_PARAMS` ne connaît que
  `gain_db`/`intensity` (milli-entiers, 3 décimales max).
- Temps état en ms entiers alignés, bundle en ticks
  (`_ticks_to_ms` refuse plutôt qu'arrondir) : garder cette règle.
- `semantic.py` : un outil write non-local **doit** citer des commandes
  `rules.toml` existantes ; pas d'entrée sémantique sans commande Craft
  vérifiée (voir étape 7).

## 2. Design des opérations (à valider avant codage)

### 2.1 Transitions — `transition.set` / `transition.remove`

- Params : `transition_id`, `from_clip_id`, `to_clip_id`,
  `transition_kind` (enum fermé = les 8 du catalogue lecture, source
  unique à partager), `duration_ms`, `direction` optionnel.
- État : nouvelle section `transitions` (dict par id).
- Invariants finaux (`_validate_state`, pas intermédiaires — un lot peut
  déplacer puis reposer) : clips existants, même `track_id`, adjacents
  (`from.start+from.duration == to.start`), unicité par paire ordonnée,
  `duration_ms ≤ min(durées)`, `cut ⇒ duration_ms == 0`, sinon `> 0`,
  `direction` requis ssi kind ∈ {wipe, slide}, interdit sinon.
- `clip.remove` cascade-supprime les transitions touchant le clip
  (comme les effets aujourd'hui). `clip.split/move/trim` qui casse
  l'adjacence fait échouer le lot entier : l'IA retire/repose la
  transition dans le même lot — comportement à documenter dans le guide IA.
- Bundle : nouvelle section top-level `transitions`
  (`id, from_clip, to_clip, kind, duration_ticks, direction?`),
  préfixe d'id `tr` dans `_ID_PREFIXES`, validation dans `bundle.py`.
  Les anciens builds préservent la section (champs inconnus préservés).

### 2.2 Keyframes — `keyframe.set` / `keyframe.remove`

- Params : `effect_id`, `clip_id`, `property` (enum du schéma actuel),
  `at_ms`, `value`, `interpolation` optionnel (défaut `linear`).
- **Décision** : `at_ms` relatif au début du clip, borné
  `0 ≤ at_ms ≤ clip.duration_ms` (invariant final). Upsert par clé
  naturelle `(effect_id, property, at_ms)` — pas d'id à inventer côté IA,
  schéma MCP actuel inchangé. `clip_id` doit être celui de l'effet
  (anti-confusion/IDOR), sinon `BatchFailed`.
- État : `effects[eid]["keyframes"]` = dict `"<property>@<at_ms>"` →
  `{property, at_ms, value, interpolation}` (pas de 4e section ; cascade
  gratuite avec `effect.remove`/`clip.remove`).
- Bornes de `value` par propriété (table unique core, reflétée serveur) :
  opacity/intensity [0,1], scale [0.01,10], x/y [-2,2] (normalisé),
  rotation [-360,360], gain_db [-60,12]. Précision 3 décimales
  (`value` → `value_milli` dans `_FLOAT_PARAMS`).
- Bundle : `effects[].params.<property>.keyframes[]`
  `{ticks, value_milli, interpolation}` triés par ticks (validation
  existante à étendre : value_milli entier dans les bornes, interpolation
  dans l'enum). `derive_state` refuse honnêtement (`write_not_available`)
  un bundle portant des keyframes non modélisables, comme il le fait déjà
  pour les effets hors catalogue — jamais de perte silencieuse.

### 2.3 Texte à l'écran — `text.set` / `text.remove`, outil `yourcut.text_update`

- Miroir de `captions_update` : `action=set|remove`, `text_id`,
  `track_id`, `start_ms`, `end_ms`, `text` (type `text` existant, ≤ 500),
  `template_id` optionnel (enum = index `yourcut/templates/`, 6 modèles),
  `position` optionnel (enum fermé : `center`, `lower_third`, `top`).
  Ni police, ni couleur, ni taille libres en vague A.
- État : section `texts`. Invariants : `end > start`, pas de
  chevauchement sur une même piste texte (réutiliser le contrôle clips).
- Bundle : section top-level `texts`
  (`id, track, start_ticks, end_ticks, text, template?, position?`),
  préfixe `txt`, validation BCP-47 non requise (≠ captions).
- Nouvel outil ⇒ `scopes.py` (write, approbation plan), `server.py`
  (spec + `_operations_for` + `_PLAN_TOOLS`), `semantic.toml` (étape 7).
  Compteur d'outils MCP : 38 → 40 avec la vitesse.

### 2.4 Vitesse — `clip.set_speed`, outil `yourcut.clip_speed_set`

- Params rationnels exacts : `clip_id`, `speed_num`, `speed_den`
  (entiers 1..1000, ratio dans [1/10, 10]) — aucun flottant dans le plan,
  aligné sur le `{num, den}` du bundle. Schéma MCP idem (pas de `speed: float`).
- État : `clips[cid]["speed_num"/"speed_den"]` (défaut 1/1, toujours
  présents après derive). **Décision** : la durée timeline est recalculée
  `duration_ms' = round_half_up(duration_ms × ancienne / nouvelle)`,
  refus si `< 1 ms` ; pas de ripple (le contrôle de chevauchement final
  rejette le lot si le clip voisin est écrasé — l'IA déplace dans le
  même lot). Le diff de `plan_preview` montre l'ancienne/nouvelle durée.
- Ordre dans un lot : vitesse avant transitions/keyframes qui dépendent
  des durées (documenter ; invariants finaux seulement).
- `derive_state` lit `speed` (nombre → rationnel exact via `Fraction`
  bornée, refus si non représentable en num/den ≤ 1000) ;
  `_merge_state_into_doc` écrit `{num, den}`.

### 2.5 Compatibilité état/journal

- `AtomicHistory.__init__` complète les sections absentes
  (`transitions`/`texts` = {}, `keyframes`/`speed_*` par défaut) pour
  relire les états/journal d'avant la vague ; les anciens kinds restent
  inchangés, les plans en attente d'avant déploiement sont invalidés par
  le hash (acceptable : re-preview).
- Types logiques nouveaux dans `operations._check_value` :
  `transition_kind`, `direction`, `property`, `interpolation`,
  `position`, `template_id`, `ratio_part` ; miroir dans
  `server._LOGICAL_SCHEMAS` (schéma `timeline_apply_operations` généré
  depuis le catalogue).

## 3. Ordre d'implémentation (fichiers, un commit par étape, tests verts)

1. **`yourcut/core/operations.py`** — kinds, types logiques, handlers,
   invariants, cascades, shim de compatibilité d'état.
   Tests : `yourcut/core/tests/test_operations.py` (chaque kind :
   nominal, bornes, invariant final, cascade, rollback de lot mixte,
   undo/redo d'un lot contenant les 4 domaines).
2. **`yourcut/core/bundle.py`** — sections `transitions`/`texts`,
   préfixes `tr`/`txt`, validation keyframes étendue, bornes speed.
   Tests : `yourcut/core/tests/test_bundle.py` (documents valides/invalides
   par section, aller-retour champs inconnus).
3. **`yourcut/mcp/write_path.py`** — `value → value_milli`,
   `project_state_for_plan` (keyframes des effets, sections sans flottant).
   Tests : `yourcut/mcp/tests/test_write_path.py` (encode/decode
   aller-retour des 7 nouveaux kinds, hash stable, refus 4 décimales).
4. **`yourcut/mcp/agent_loop.py`** — `derive_state`/`_merge_state_into_doc`
   pour les 4 domaines + refus honnêtes (keyframes/speed non modélisables).
   Tests : `yourcut/mcp/tests/test_agent_loop.py`.
5. **`yourcut/mcp/server.py`** — specs `text_update`/`clip_speed_set`,
   `_operations_for` (4 domaines), `transition_set`/`keyframe_set`
   sortent de `_NOT_WIRED` vers `_PLAN_TOOLS`, bornes `value`,
   `_LOGICAL_SCHEMAS`, docstring (38 → 40 outils, liste non-branchés).
   Tests : `yourcut/mcp/tests/test_server.py` (compteur 40, schémas),
   `test_agent_loop.py` : retirer transition/keyframe de
   `test_not_wired_tools_honest_refusal`, ajouter le bout-en-bout
   plan_preview → approbation → apply → undo par domaine, assertions sur
   le document bundle réécrit (ticks, `{num,den}`, sections).
6. **`yourcut/mcp/scopes.py`** — `yourcut.text_update`,
   `yourcut.clip_speed_set` en write/plan.
   Tests : `yourcut/mcp/test_scopes.py`.
7. **`yourcut/core/rules.toml` + `semantic.toml`** — vérifier d'abord les
   commandes FilmCraft réelles texte/vitesse dans `craft/filmcraft`
   (ne rien inventer) ; ajouter les `[[command]]` allowlistées puis les
   outils `yourcut.text_update`, `yourcut.clip_speed_set`,
   `yourcut.keyframe_set` (absent aujourd'hui) ; aligner la description
   `transition_set` (paire de clips, pas « transition par défaut »).
   Si aucune commande Craft texte/vitesse n'existe : différer l'entrée
   sémantique et le dire, le branchement MCP local reste valable.
   Tests : `yourcut/core/tests/test_semantic.py`, `test_catalog.py`.
8. **`yourcut/core/read_tools.py`** (optionnel mais recommandé) —
   exposer transitions/texts/speed/keyframes dans `timeline_get` pour que
   l'IA relise ce qu'elle a posé. Tests : `test_read_tools.py`.
9. **Docs** — `docs/guide-ia/06-yourcut-montage.md` (exemples des 4
   domaines, règle adjacence, ordre vitesse→transition), puis seulement
   après preuve : statuts `docs/catalogue/MATRICE-1320.md`
   (ids 192, 200, 288-289, 344-356 partiels, 375-377/386-388 partiels).

## 4. Preuves exigées avant « branché »

```bash
python3 -m unittest yourcut.core.tests.test_operations \
  yourcut.core.tests.test_bundle yourcut.core.tests.test_semantic \
  yourcut.mcp.tests.test_write_path yourcut.mcp.tests.test_agent_loop \
  yourcut.mcp.tests.test_server yourcut.mcp.test_scopes
python3 -m unittest discover -s yourcut -p 'test_*.py'   # non-régression complète
```

- Bout-en-bout MCP réel par domaine (pas seulement unitaire) : lot mixte
  transition+keyframe+texte+vitesse en **un** plan approuvé, bundle
  réécrit relu, undo restaure l'état exact, idempotence rejouée.
- Refus prouvés : transition non adjacente, keyframe hors clip/bornes,
  vitesse écrasant le voisin, texte chevauchant — lot intégralement
  annulé, révision inchangée.
- Non vérifié à déclarer tel quel : rendu visuel des 4 domaines dans
  FilmCraft (le bundle est écrit, le moteur ne l'a pas encore consommé),
  parité des kinds de transition avec `craft/filmcraft` vtransition,
  appareil réel. Aucun statut matrice ne passe à `disponible_prouvee_ia`
  sans le bout-en-bout ci-dessus.

## 5. Décisions à confirmer par le coordinateur/Nlox

1. Adjacence stricte des transitions (rejet du lot) vs tolérance/ripple.
2. `at_ms` keyframe relatif au clip (proposé) vs absolu timeline.
3. Vitesse : recalcul de durée sans ripple (proposé) vs métadonnée seule.
4. Texte : `template_id`+`position` seulement en vague A (proposé).
