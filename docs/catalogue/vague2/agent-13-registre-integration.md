# Agent 13/15 vague 2 — INTÉGRATEUR registre/scopes

Date : 2026-12-23. Base : `main` 3564f4c, arbre partagé sale (lots
parallèles en cours, vérifié par `git status`/`git diff --stat`
avant et pendant : aucun travail concurrent écrasé, éditions
chirurgicales à remplacement exact unique). **Aucun commit/push.**
Rapports lus : agent-01 (SoundCraft P0), agent-02 (timeline),
agent-04 (CLI parité), agent-08 (texte/captions), agent-10
(guide/erreurs, liste de régénérations §5).

## Verdict

Les 5 points sont faits et prouvés en local. **Dispatch local :
83 → 85** (72 cœur gelé + 13 hors cœur branchés), lecture 38 → 40,
écriture 45 inchangée. Le MCP Quantum live reste à 90 `yourcut.*`
(83 + 7 méta, guide v1.24.0) tant que ce lot n'est ni commité ni
déployé avec bump de guide : **ne pas annoncer 85/92 en live.**

## 1. `pan_left`/`pan_right` — schéma `audio_session_update`

`yourcut/mcp/registry_tools.py` : propriétés d'opération
`pan_left`/`pan_right` en `_NUM(-1, 1)` (le handler
`soundcraft_tools` les acceptait déjà, `additionalProperties:
false` les bloquait via MCP) + description `track_mix{…,
pan|pan_left+pan_right,…}` (pan = balance stéréo/panner mono,
exclusifs). Bonus agent 01 §Suites.2, même zone : `_check_write`
passe désormais `bundle=bundle` à `validate_operations` (bus/ids/
plugin inséré refusés avant approbation, pas seulement en pré-vol).

Preuve : `tools show yourcut.audio_session_update` (scope write) →
description avec `pan|pan_left+pan_right` ; test
`test_vague2_pan_left_right_schema` (bornes exactes -1/1).

## 2. `anyOf` `music_analyze` + `asset_scene_list` — registre, shim CLI retiré

`registry_tools.py` : `_input(..., any_of=...)` émet l'`anyOf`
« exactement un de `file` ou `project_id`+`asset_id` » (forme
prouvée par l'agent 04) dans les deux specs ; `_validate` l'applique
aussi côté serveur (`_schema_branch_ok`, sous-ensemble
required/not/anyOf) → refus `invalid_argument` avant tout moteur.
Shim CLI agent 04 **retiré** de `yourcut/cli/main.py`
(`_OUTILS_SOURCE_EXACTEMENT_UNE`, `_ANYOF_SOURCE_EXACTEMENT_UNE`,
`_spec_avec_contraintes_reelles`, import `copy` devenu inutile) :
`tools list/show` annoncent le schéma du serveur tel quel, parité
CLI/MCP locale restaurée sur ces 2 outils.

Preuves : `tools show` des deux outils → `required=[]` + `anyOf`
exact ; `call yourcut.music_analyze --args '{}'` → exit 1,
`invalid_argument`, « exactement un de file ou project_id+asset_id
requis (anyOf du schéma) » ; tests
`test_vague2_anyof_source_exactement_une` (4 formes refusées × 2
outils, aucun `anyOf` inventé sur les 45 autres specs) et
`test_schemas_source_exactement_une_anyof` (CLI, inchangé, vert
sans shim).

## 3. Docstring `text_update` périmée

Remplacée dans `registry_tools.py` (texte agent 08/02) : « Rendu
local : titres incrustés en ASS/libass (`title_render`, style
fermé, reveal pop/mot-par-mot opt-in), relisibles via
`text_list`/`text_get` (hors cœur texte, vague 2) et
`timeline_get` (section texts). »

## 4. `project_list` racine existante vide → liste vide

`yourcut/core/read_tools.py` : `_bundle_dirs(allow_empty=...)` ;
seul `project_list` passe `allow_empty=True` → racine existante
sans bundle = `{"projects": [], "total": 0, "limit": 50,
"truncated": false}`. Racine absente = `yourcut_not_linked`
conservé ; les autres outils (ex. `project_get`) gardent
`yourcut_not_linked` sur racine vide (choix étroit, pas de
changement de sémantique global). Bundle symlink toujours exclu
de la découverte (liste vide, aucun canari lu). Docstring
`relay_daemon.ensure_root` alignée (le bundle démo relais reste
créé pour donner un projet de travail, plus « parce que
not_linked »).

Tests mis à jour : `test_read_tools.test_not_linked_and_invalid_bundle`,
`test_guard.test_legit_read_still_dispatches`,
`test_relay_daemon.test_sans_init_racine_vide_honnete`,
`test_securite` S8 (+ correctif harnais : `yourcut/core` ajouté au
`sys.path` du test, sinon `bundle.py` chargé par fichier ne trouve
pas `audio_only` en top-level et `make_bundle` échouait avant toute
assertion — échec préexistant à HEAD, prouvé puis corrigé dans le
test seulement).

Preuves CLI : `--root <vide existant> call yourcut.project_list`
→ liste vide, exit 0 ; `--root <absent>` → `yourcut_not_linked`,
exit 1.

## 5. `text_list`/`text_get` branchés — UN cœur : `filmcraft_text_ops`

Choix : **`yourcut/mcp/filmcraft_text_ops.py`** (`texts_get`/
`text_get`, validation par le parseur de rendu
`title_render.parse_bundle_texts` : chevauchement même position,
template hors catalogue, opacity hors bornes refusés comme au
rendu ; sortie construite champ par champ, aucun champ bundle ne
fuit). Le cœur `text_caption_tools.text_list_from_doc` (agent 08)
n'est **pas** branché pour ces noms (il reste le cœur
captions-export/animation, non exposé). Pas de filtre
`template_id` (le cœur choisi ne l'offre pas ; filtres réels
`track_id`/`position`, pagination `limit` ≤ 200/`truncated`).

Câblage complet, même lot :
- Registre gelé `registry.py` : nouvelle zone hors cœur
  `hors_texte`, budget `texte: 2` (caps `valider_registre`),
  entrées `text_list`/`text_get` READ `texte-vague2`,
  `BRANCHES_HORS_COEUR` += les deux.
- `registry_tools.py` : `READ_BRANCHED`/`HORS_COEUR_BRANCHED`,
  specs typées fermées (scope read, `readOnlyHint`), handlers
  `_text_list`/`_text_get` via `_find_bundle` (confiné, jamais de
  chemin fourni), erreurs typées (`text_not_found`,
  `project_not_found`, code du parseur).
- `scopes.py` : table des scopes lecture, approbation aucune
  (dérivée) ; relais : capacités dérivées de la table → 85, dont
  `text_list`/`text_get`, sans code relais touché (compteur doc
  `relay.py` aligné).
- CLI : catalogue généré du registre → 85 entrées,
  `yourcut text list --args …` et `call yourcut.text_get`
  prouvés en réel sur bundle fixture.
- Manifeste régénéré (agent 10 §5, lot intégrateur) :
  `generer_manifeste.py` → 85 outils,
  `sha256:d4293a0d655252b7496a896ea1a0f841a362deff3bca516efa7e9b406ed6e0f4`,
  `--check` vert ; en-tête du générateur aligné (85 décrits, 92
  après déploiement, live encore 90).
- Compteurs de tests alignés partout où ils figent l'instantané :
  registre (85/30 hors cœur), scopes (85, 40/45), garde (85),
  serveur (85, ordre des specs), publish (85, 40/85 — corrige aussi
  un 80 déjà périmé), parité CLI vague 2 (85/92, manifeste 85,
  lecture 40), manifeste (85), `BRANCHED` 47 (24 lecture).

Preuves : `tools list` (scope write) = **85**, `text_list`/
`text_get` présents ; `tools show` des deux (scope read, required
exact) ; appels CLI réels ci-dessus ; test
`test_vague2_text_list_get` (filtres, pagination, non-fuite d'un
champ `chemin_secret`, `text_not_found`, `project_not_found`) ;
`valider_registre() == []`, `valider_serveur_reel() == []`.

## Compteurs finaux dispatch (local, prouvés)

| Surface | Compteur |
|---|---|
| Cœur gelé | 72 = 38 + 12 + 19 + 1 + 2 |
| Hors cœur branchés | 13 (I 5 + audio 6 + texte 2) |
| **Dispatch local** | **85** (lecture 40, écriture 45) |
| Canoniques cœur branchés | 34/34 |
| Candidats hors cœur exclus | 17 (K 2 + système 2 + collab 13) |
| Catalogue CLI / scopes / relais / manifeste | 85 / 85 / 85 / 85 (`--check` vert) |
| MCP Quantum live | 90 `yourcut.*` (83 + 7 méta) — **inchangé, non déployé** |
| Après déploiement + bump guide | 92 `yourcut.*` attendus |

Matrice 1 320 : inchangée par ce lot (33 prouvées IA ; aucun
nouveau statut revendiqué sans preuve IA live).

## Tests ciblés exécutés (tous verts sauf mention)

- `test_registry + test_scopes + test_guard + test_read_tools` :
  85 tests OK.
- `test_registry_tools` (6 ciblés : branche=registre, pan, anyOf,
  text_list/get, schéma strict, alias) : OK.
- `test_parite_cli_vague2 + test_manifeste + EnsureRootTests` :
  18 tests OK.
- CLI : `TestCliVague2` (anyOf sans shim, stock, BrokenPipe) +
  2 tests catalogue : 5 OK.
- Serveur stdio : write 85 / full 85 / anti-auto-scope : 3 OK.
- `test_publish_package` : 9 OK. Sécurité S8 : OK (après correctif
  harnais ci-dessus).
- Non relancées en entier (arbre concurrent, lots voisins) :
  suites complètes registry_tools/serveur/CLI/sécurité — à
  relancer par le coordinateur sur arbre stabilisé avant commit.

## Non vérifié / suites honnêtes

- Rien commité/poussé/déployé ; MCP Quantum live, guide, appareil
  de Nlox, relais cloud : non revérifiés dans ce lot. Le bump
  `GUIDE_VERSION` + connecteur Quantum doit accompagner le
  déploiement des 85 (agent 10 §5), sinon le live continuera
  d'annoncer 83 dispatch sans `pan_left`/`anyOf`/`text_*`.
- Descriptions SoundCraft restantes (undo/redo lot seul, send
  −12 dB, `track_input`, `process_apply gain db` — agent 01
  §Suites.3) : non retouchées ici, seul `track_mix`/pan l'a été ;
  à faire avant régénération finale du manifeste au déploiement.
- `audio/history/` dans les exports de bundle (agent 01
  §Suites.4) : décision toujours ouverte.
- Filtre `template_id` sur `text_list` : absent (cœur choisi) ;
  si voulu, l'ajouter au cœur filmcraft, pas un second cœur.
- Le manifeste régénéré embarque aussi les changements de schémas
  des lots parallèles déjà dans l'arbre (dérive agent 10) :
  re-régénérer + `--check` au moment du commit sur arbre figé.
