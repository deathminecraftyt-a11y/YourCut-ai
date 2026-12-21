# Étape 7 — Opérations, journal, undo/redo, snapshots, idempotence

Agent 2/3, skill `critic-loop`. Préparation pour les actions IA sur base
Craft (FilmCraft/EffectCraft/SoundCraft), dans le cadre YourCut AI by
Quantum : MCP Quantum unique, approbation avant écriture, aucun push ici.

## 1. Ce que le code Craft donne déjà (vérifié dans les clones d'audit)

- **FilmCraft** (`crates/engine/src/lib.rs`) : `History` = piles undo/redo
  de snapshots projet entiers (`Arc<Project>`), chaque pas porte label +
  id de la commande d'origine ; `merge_key` replie un geste continu en un
  pas ; `one_undo_step` regroupe un lot en un seul pas ; limite par défaut
  200 pas (`clip_ops/file.rs`) ; `Session::execute(id, params)` est le
  point d'entrée unique des commandes (748 commandes CLI/MCP prouvées) ;
  autosave en anneau + journal de récupération crash
  (`crates/engine/src/autosave.rs`, snapshot débouncé + verrou OS par
  session, reprise proposée au relancement).
- **EffectCraft** (`crates/engine/src/history.rs`) : historique
  **branchant** — undo puis nouvelle action ne détruit pas le futur, il
  devient une `Branch` ; chaque état a un id de session jamais réutilisé ;
  `edit.history.list` expose l'arbre, `goto_history` saute à n'importe
  quel état. C'est le modèle à généraliser à YourCut.
- **SoundCraft** : clone d'audit vide au moment de l'écriture, structure
  d'historique **non vérifiée** ; à confirmer avant de promettre la parité.

Conclusion : on ne réinvente pas l'undo interne. On ajoute **au-dessus**
une couche YourCut : journal durable, transactions IA, idempotence,
révision attendue, snapshots nommés. L'undo Craft reste le mécanisme
d'exécution ; le journal YourCut est la mémoire et la preuve.

## 2. Modèle d'opération IA

Toute écriture IA est un **lot d'opérations** (transaction), jamais une
commande libre :

```json
{
  "op_id": "op_01J…",
  "project_id": "prj_…",
  "actor": {"kind": "ai", "id": "quantum-mcp", "model": "…"},
  "intent": "Couper les silences et ajouter les sous-titres",
  "expected_revision": 42,
  "idempotency_key": "9f2c…(uuid client)",
  "plan_hash": "sha256:…",
  "approved_by": "nlox",
  "operations": [
    {"kind": "clip.split", "target": "clip_17", "at": {"ticks": 254016000000}},
    {"kind": "captions.set", "target": "seq_1", "params": {"…": "…"}}
  ]
}
```

Règles :
- `kind` dans une liste blanche typée, mappée 1:1 vers les commandes Craft
  (`timeline.razor`, `edit.undo`, …) ou vers un moteur séparé. Aucun
  `shell`, `ffmpeg_raw`, `python_eval`.
- Cibles par **id stable** (asset/clip/piste), jamais par chemin ou index.
- Temps en ticks rationnels (FilmCraft : 254 016 000 000 ticks/s), jamais
  en secondes flottantes dans le journal.
- Le lot est **atomique** : tout passe ou rien (rollback sur le snapshot
  pré-lot, `Session::roll_back` existe côté FilmCraft). Un lot = un pas
  d'undo (`one_undo_step`), avec le label = `intent`.

## 3. Révision attendue (concurrence humain ↔ IA)

- Chaque projet porte `revision` (entier monotone) + `state_hash`
  (sha256 du JSON canonique du projet).
- Toute écriture exige `expected_revision` **et** `expected_state_hash`.
  Si l'humain a touché la timeline entre le plan et l'exécution, refus
  `revision_conflict` avec la révision actuelle et un diff résumé ; l'IA
  replanifie, elle n'écrase jamais.
- `plan_preview` fige `(revision, state_hash, plan_hash)` ; l'approbation
  de Nlox porte sur ce triplet. Tout écart à l'exécution = refus.
- Les lectures renvoient toujours la révision, pour que l'IA planifie sur
  un état nommé, pas sur « l'état actuel » flou.

## 4. Idempotence

- `idempotency_key` obligatoire, fournie par l'appelant, unique par
  `(project_id, actor_id)`.
- Table `applied_ops(key, op_id, request_hash, result, revision_after)`.
  Rejeu avec même clé + même `request_hash` → on renvoie le résultat
  stocké, **sans réexécuter**. Même clé + hash différent → refus
  `idempotency_conflict`.
- Rétention : durée de vie du projet (le journal est la source) ; la table
  est un index reconstruisible depuis le journal.
- Cas critique couvert : timeout MCP après exécution réussie → l'IA
  réessaie, obtient le même résultat, pas de double coupe.

## 5. Journal durable (append-only)

Fichier `journal.jsonl` à côté du projet (ou table SQLite locale),
une ligne par événement, jamais réécrite :

```json
{"seq":128,"ts":"2026-12-21T01:10:00Z","type":"op.applied","op_id":"op_…",
 "revision_before":42,"revision_after":43,"state_hash_after":"sha256:…",
 "actor":{…},"intent":"…","plan_hash":"sha256:…","prev_hash":"sha256:…"}
```

- **Chaîne de hash** : chaque ligne contient le hash de la précédente ;
  toute altération du journal est détectable.
- Types : `op.applied`, `op.refused` (conflit, validation), `undo`,
  `redo`, `snapshot.created`, `snapshot.restored`, `render.created`,
  `approval.granted`.
- Le journal ne contient **aucun secret** : ni token Craft, ni clé API,
  ni chemin absolu de média (ids seulement). Les prompts IA y sont
  résumés par `intent`, le détail reste dans le plan approuvé haché.
- Reconstruction : snapshot de base + rejeu des `op.applied` = état
  courant. Test obligatoire de rejeu à chaque migration de schéma.

## 6. Undo/redo pour l'IA

- `yourcut.history_undo` / `history_redo` : mêmes garde-fous que les
  écritures (révision attendue, idempotence, journalisation). Undo n'est
  pas un retour silencieux : c'est un événement `undo` qui crée une
  **nouvelle révision** pointant sur l'état restauré.
- Modèle **branchant** d'EffectCraft généralisé : undo puis nouvelle
  action IA = branche conservée, jamais de futur détruit. L'historique
  exposé à l'IA est l'arbre (`history_list` avec ids d'états stables),
  pas seulement deux piles.
- Undo d'un lot IA = un pas, même si le lot contenait 50 opérations.
- Undo humain et undo IA partagent le même arbre ; chaque pas sait qui
  l'a fait (`actor`). L'IA ne peut pas annuler un pas humain sans
  approbation explicite de ce pas précis.
- Limite mémoire : snapshots `Arc<Project>` partagés (copy-on-write
  Craft) ; au-delà de N pas (défaut 200 comme FilmCraft), les états
  anciens sont déchargés en snapshots disque adressés par hash (§7),
  l'arbre reste navigable, plus lent.

## 7. Snapshots nommés

- `yourcut.project_snapshot(name)` : copie adressée par contenu
  (`snapshots/<state_hash>.yourcut.json` + métadonnées), immuable.
- Créés automatiquement : avant tout lot IA approuvé, avant export,
  avant restauration. Nommés par l'humain/IA pour les jalons
  (« avant étalonnage », « version YouTube »).
- `snapshot.restore` = nouvelle révision + événement journal, jamais
  d'écrasement ; l'état quitté devient une branche.
- Déduplication par hash : deux snapshots identiques = un fichier.
- Rétention réglable, jamais de suppression d'un snapshot référencé par
  le journal sans événement `snapshot.pruned` explicite.

## 8. Crash et reprise

- S'appuyer sur le journal de récupération Craft (snapshot débouncé +
  verrou de session) **plus** le journal YourCut : au relancement, si la
  dernière ligne est `op.applied` sans `state_hash_after` confirmé sur
  disque, on propose la restauration du snapshot pré-lot.
- Écriture du journal : append + `fsync` avant de répondre succès à
  l'IA. Un succès MCP sans ligne de journal durable est interdit.
- Verrou d'écriture par projet (un seul écrivain à la fois, humain ou
  IA) ; les lectures restent libres.

## 9. Critic-loop — failles cherchées et réponses

1. **Double exécution après timeout** → idempotence §4, test de rejeu.
2. **L'humain modifie pendant le plan IA** → révision + hash §3, refus
   propre, jamais d'écrasement.
3. **Lot partiellement appliqué puis crash** → atomicité + snapshot
   pré-lot + journal fsync §8 ; état inconnu = restauration proposée,
   pas de devinette.
4. **Undo IA qui efface du travail humain** → acteur par pas,
   approbation ciblée §6.
5. **Journal qui fuit des secrets/chemins** → ids seulement, intent
   résumé, scan de secrets en test.
6. **Historique qui explose la RAM** (snapshots entiers) → limite de pas
   + décharge disque par hash §6 ; à mesurer sur un vrai projet long,
   pas seulement la démo.
7. **Rejeu non déterministe** (effets aléatoires, générations IA) → le
   journal stocke le **résultat** (ids d'assets générés, paramètres,
   seed) ; le rejeu réutilise, ne régénère pas.
8. **Horloge fausse / fuseaux** → `seq` monotone fait foi, `ts` est
   informatif seulement.
9. **Moteur séparé qui échoue après le lot Craft** (ex. rendu Blender)
   → le lot projet et le job moteur sont deux événements liés par
   `op_id` ; l'échec moteur ne défait pas le montage, il est journalisé
   et rejouable seul.
10. **Sur l'appareil réel de Nlox** (tablette, peu de RAM, coupures) :
    journal et snapshots locaux d'abord, synchronisation ensuite ;
    aucune écriture IA ne dépend du réseau pour être annulable.

Limites assumées : SoundCraft non vérifié (clone vide) ; coût mémoire
des snapshots sur gros projets à mesurer ; le hash d'état exige un JSON
canonique stable entre versions Craft (à verrouiller par tests dorés).

## 10. Ordre d'implémentation proposé

1. `crates/yourcut-journal` : types d'opérations, journal chaîné,
   idempotence, révision/hash. Tests unitaires + rejeu.
2. Branchement sur `Session::execute` FilmCraft : lot = `one_undo_step`,
   rollback sur échec, label = intent.
3. Arbre d'historique branchant porté d'EffectCraft vers le noyau
   commun, ids d'états stables exposés en MCP.
4. Snapshots adressés par hash + autosave Craft reliés.
5. Outils MCP `yourcut.*` : `plan_preview`, `timeline_apply_operations`,
   `history_list/undo/redo`, `project_snapshot`, avec scopes et
   approbation hash du MCP Quantum.
6. Preuves : double envoi idempotent, conflit de révision provoqué,
   crash simulé pendant un lot, undo d'un lot de 50 opérations,
   restauration de snapshot — le tout sur la vidéo Shorts de phase 0.
