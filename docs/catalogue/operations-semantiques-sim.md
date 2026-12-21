# Prototype `operations_semantiques_sim` — contrat opérations sémantiques A

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/operations_semantiques_sim/`
(`contract.py`, `test_operations_semantiques_sim.py`, `__init__.py`) + ce
document. **Prototype logique pure : aucun code existant modifié, aucun
moteur FilmCraft exercé, aucun MCP enregistré, aucun commit/push.**
Sources lues : `synthese-integration-v3.md` (brouillon, lot A : candidats
`text_update`/`clip_speed_set` +2, `pair_hash` visuel transitions/texte/
vitesse, noms non gelés) et `integration-a.md` (design vague A :
transitions adjacentes, keyframes bornés par propriété, texte
template/position, vitesse rationnelle sans ripple). Skills :
`evidence-based-completion`, `critic-loop`.

## Contrat simulé

4 kinds fermés — `transition` (set/remove), `keyframe` (set/remove),
`texte` (set/remove), `vitesse` (set ; revenir à 1/1 est un set
explicite). Tout paramètre est typé strictement : clés exactes (champ
inconnu ou manquant = refus), enums fermés, **aucun flottant accepté**.

| Domaine | Paramètres typés bornés |
|---|---|
| Temps (partout) | Rationnel `{"num","den"}` en secondes, normalisé (`2/4` ≡ `1/2`, même hash), `den ∈ [1, 10⁶]`, `|num| ≤ 10⁹` ; jamais de flottant |
| `transition.set` | `from_clip_id`/`to_clip_id` connus, même piste, adjacents exacts, paire ordonnée unique ; `transition_kind` ∈ liste fermée sim (8 : cut/fondu/wipe/slide/zoom/flou/dip_noir/dip_blanc) ; `duration` rationnelle, `cut ⇒ 0`, sinon `> 0` et `≤ min(durées)` ; `direction` requise ssi wipe/slide, interdite sinon |
| `keyframe.set` | `effect_id` connu **et** sur le `clip_id` déclaré ; `property` ∈ opacity/intensity/scale/x/y/rotation/gain_db ; `at` rationnel relatif au clip, `0 ≤ at ≤ durée` (invariant final) ; `value_milli` entier borné par propriété (opacity/intensity [0,1000], scale [10,10000], x/y [−2000,2000], rotation [−360000,360000], gain_db [−60000,12000]) ; `interpolation` ∈ linear/hold/bezier ; clé naturelle `effet|propriété|at` (upsert) |
| `texte.set` | `track_id`, `start`/`duration` rationnels (`duration > 0`), `text` 1–500 caractères sans contrôle (sauf `\n`), `position` ∈ center/lower_third/top, `template_id` optionnel ∈ liste fermée sim (titre/lower_third/carton) ; pas de chevauchement sur la même piste texte ; ni police, ni couleur, ni taille libres |
| `vitesse.set` | `clip_id` connu ; `speed_num`/`speed_den` entiers [1,1000], ratio ∈ [1/10, 10] ; durée timeline recalculée en rationnel **exact** (`durée × ancienne/nouvelle`, aucun arrondi, aucun ripple) ; chevauchement du voisin ou keyframe devenu hors clip = refus du lot |

- **IDs stables** : format fermé par rôle (`clip_…`, `fx_…`, `tr_…`,
  `txt_…`, `track_…`, minuscules/underscore). `transition_id`/`text_id`
  omis ⇒ dérivés par SHA-256 du contenu canonique (`tr_<16 hex>`) ;
  id d'opération `op_<16 hex>` = hash de l'opération canonique.
  Même entrée ⇒ mêmes ids et mêmes hashes, sans aléa ni horloge.
- **Aperçu avant/après obligatoire** : `plan(state, ops)` ne mute rien
  et rend un `Preview` (snapshots avant/après, diff par section/id,
  `before_hash`/`after_hash`, `preview_hash` liant hashes + op_ids +
  diff). `apply_preview` exige le `preview_hash` exact présenté et un
  état courant égal à l'avant ; aperçu absent (`apercu_obligatoire`),
  divergent, périmé (`etat_divergent`) ou muté après calcul = refus.
  Lot sans changement visible = refus (`aucun_changement`) : rien à
  approuver. C'est l'équivalent logique du `pair_hash` visuel du lot A,
  sans image — l'image avant/après reste le contrat `preview_contract_sim`.
- **Lot atomique** : invariants vérifiés sur l'état **final** du lot
  (adjacence, chevauchements clips/textes, keyframes dans le clip après
  recalcul vitesse) ; tout refus laisse l'état d'origine inchangé
  (vérifié par hash dans chaque test négatif). Lot borné à 100 opérations.
- **Undo journal rejouable** : `Journal.record_apply` journalise
  opérations canoniques + op_ids + hashes avant/après + `preview_hash`
  + snapshot avant. `undo()` restaure l'état exact, `redo()`
  ré-applique par re-plan, `replay(initial, journal.export())`
  reconstruit l'état final en re-vérifiant chaque maillon (seq,
  before_hash, snapshot avant, preview_hash, op_ids, after_hash) ;
  journal altéré = `journal_divergent`.

## Refus typés, jamais de clamp

Codes stables (`OperationRefusal.code`), prouvés un par un :
`parametre_non_fini` (NaN/±infini, où qu'ils soient dans l'opération),
`type_invalide` (flottant fini, booléen comme entier, texte vide/contrôle),
`duree_negative`, `duree_nulle`, `temps_negatif`, `denominateur_nul`,
`clip_inconnu`, `effet_inconnu`, `clip_incoherent` (effet hors du clip
déclaré), `transition_inconnue`/`texte_inconnu`/`keyframe_inconnu`,
`hors_bornes` (**refus sans clamp** : opacity 1001 milli ne devient pas
1000, vitesse 11/1 ne devient pas 10/1, état inchangé),
`kind_inconnu`, `action_inconnue` (dont `vitesse.remove`),
`parametre_inconnu`/`parametre_manquant`, `id_invalide`, `id_duplique`,
`id_collision`, `transition_non_adjacente`, `transition_dupliquee`,
`chevauchement`, `lot_vide`, `aucun_changement`, `apercu_obligatoire`,
`apercu_divergent`, `etat_divergent`, `journal_vide`, `journal_divergent`.

## Preuves exactes (2026-12-21)

```bash
python3 -m unittest yourcut.catalogue.operations_semantiques_sim.test_operations_semantiques_sim
# Ran 31 tests in 0.235s — OK
python3 -m py_compile yourcut/catalogue/operations_semantiques_sim/*.py  # OK
```

- Lot mixte 4 kinds en un aperçu : diff
  `[clips/clip_c, transitions/tr_428af67ead5ab72d,
  keyframes/fx_opacite|opacity|1/3, texts/txt_fa743c4e467d1429]`,
  `preview_hash=6b9655ef…f4e65e`, vitesse 3/2 sur 10 s ⇒ durée exacte
  `20/3` s, retour à 1/1 ⇒ `10/1` exact.
- Déterminisme : deux constructions indépendantes ⇒ mêmes op_ids,
  même `preview_hash`, même `after_hash` ; `2/4` ≡ `1/2` même hash.
- Journal : 2 lots, undo ×2 ⇒ hash initial exact, redo ×2 ⇒ hash final
  exact, `replay(export)` ⇒ snapshot identique ; altérations seq/
  preview_hash/after_hash/opération/snapshot avant ⇒ refus.
- Passe critique : 2 échecs initiaux corrigés à la racine
  (`vitesse.remove` levait `KeyError` ⇒ refus typé ; rejeu d'un
  `preview_hash` altéré rendait `apercu_divergent` ⇒
  `journal_divergent`), plus intégrité d'aperçu muté après calcul et
  snapshot avant du journal re-vérifié au rejeu (tests ajoutés).
- `git status` limité à la zone : seul
  `yourcut/catalogue/operations_semantiques_sim/` (+ ce document) est
  nouveau ; aucun commit, aucun push.

## Non-vérifiés / limites assumées

- **Moteur FilmCraft réel non exercé** : parité des 8 kinds de
  transition avec `vtransition`, des 3 templates sim avec les 6
  templates titres réels, et consommation du bundle par le moteur
  restent à prouver côté Craft. Les enums sim ne sont **pas** le
  catalogue réel.
- Aucun branchement : ni `core/operations.py`, ni bundle/ticks, ni
  `write_path`/hash de plan produit, ni serveur MCP, ni scopes, ni
  `semantic.toml` ; les noms d'outils du lot A restent des candidats
  non gelés (synthèse v3, P0-7/P1-1 non tranchés).
- Temps en secondes rationnelles ici, ms entiers/ticks dans le produit
  (plan A) : la conversion exacte et ses refus d'alignement sont à
  définir à l'intégration, pas simulés.
- Aperçu = diff logique avant/après, pas d'image rendue ; le couplage
  avec `preview_contract_sim` (paire d'images, livraison serveur) est
  hors périmètre.
- État initial sans vitesse ≠ 1 ni transitions/textes préexistants
  constructibles directement (ils naissent par opérations) ; persistance
  du journal, concurrence multi-agents et idempotence réseau non simulées.
- Décisions ouvertes du plan A non tranchées ici (adjacence stricte et
  `at` relatif et recalcul sans ripple et texte template/position sont
  les options *proposées* du plan, adoptées pour la simulation).
