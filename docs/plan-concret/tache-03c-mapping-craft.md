# Tâche 3c — Mapping opérations plan approuvé → CraftCall, gate contenu exact (checkpoint, 2026-12-21)

Suite de `tache-03-approbation.md` + `tache-03b-craft-gate.md` (limite
restante : « le gate lie le niveau, pas le contenu des CraftCall »).
Zone exclusive : nouveau `yourcut/mcp/craft_plan_mapping.py`, gate +
lot produit dans `yourcut/mcp/agent_loop.py`, liaison hash dans la
cible signée (`write_path.py` aperçu/approbation, `deposit_plan`),
tests `test_craft_plan_mapping.py` + mise à jour
`test_craft_gate_product.py`/`test_agent_loop_security.py` (ancien
comportement niveau-seul). **Aucun commit/push.** Ni registre tâche 6
(`registry.py`/`registry_tools.py`/`rules.toml`/`semantic.toml`/
serveur), ni relais tâche 12 (`relay*`) touchés. Arbre préexistant
préservé.

## Mapping exact, sans perte (`craft_plan_mapping.py`)

Appels dérivés déterministiquement des opérations figées du plan
(forme encodée du hash, milli-entiers), via `Registry.build_call`
(allowlist fermée), ordre et multiplicité préservés :

| opération plan | appel(s) Craft |
|---|---|
| `clip.move` | `yourcut.clip_move` / `timeline.move` {clip_id, track_id, at_seconds} |
| `caption.set` | `yourcut.captions_update` / `captions.setText` puis `captions.setTimes` |
| `clip.remove` | `yourcut.clip_delete` / `timeline.delete` (enhanced) |
| `caption.remove` | `yourcut.captions_delete` / `captions.delete` (enhanced) |

Non mappables exactement avec l'allowlist actuelle → refus typé
`craft_mapping_unavailable`, lot entier refusé, **aucune traduction
partielle/perteuse** : `clip.add` (perd clip_id/duration),
`clip.split` (perd new_clip_id), `clip.trim` (delta relatif à l'état
de base absent), `audio.set_gain` (pas de gain-par-clip allowlisté),
`effect.add` (perd kind/intensity), `effect.remove` (aucune commande).
Étendre exige registre tâche 6 et/ou état de base lié au hash.
`caption.set` sur cue absent moteur échoue côté moteur, pas de
création silencieuse. Ids moteur numériques exigés par l'adaptateur
(ex. caption_id) : résolution sémantique côté serveur toujours à
brancher (hors zone).

## Liaison contenu ↔ hash signé

- `operations_hash(opérations encodées)` (canonique, versionné
  mapping v1, validation catalogue fermé, milli-entiers stricts)
  entre dans la `target` du plan : aperçu `write_path`, cible
  reconstruite à l'approbation `write_path`, `deposit_plan`
  (complète une cible sans hash, refuse un hash incohérent au dépôt).
  La cible est signée par l'assertion Ed25519 et affichée dans le
  contenu exact CLI : altérer opérations ou cible après approbation
  casse le hash recalculé (`plan_hash_mismatch`) ou la signature
  (`approval_required`). Ancienne cible sans hash = gate fermé.
- `AgentLoop._verified_expected_craft_calls(ident, registry)` :
  demande plan présente, non rejetée, assertion revérifiée
  (signature/hash/niveau/outil/cible/acteur/expiration), hash des
  opérations == hash signé, dérivation des appels attendus.
  Approbation d'action (undo…) = aucun appel Craft couvert.
  Suppression dans le plan sous approbation `plan` =
  `enhanced_approval_required`.
- Gate `craft_approval_gate(ident, registry)` : niveau suffisant
  **et** empreinte canonique de l'appel (outil, moteur, commande,
  accès, niveau, paramètres appelant et serveur ; 2 == 2.0) égale à
  l'un des appels dérivés. Autre commande/valeur/cible/outil, ou
  paramètre serveur ajouté = `False`, zéro processus.
- Lot produit `execute_craft_calls` : les écritures doivent égaler
  **exactement** la séquence dérivée (ordre + multiplicité ;
  sous-ensemble/doublon/réordonnancement/hors-plan =
  `craft_call_out_of_plan`, `completed=[]`, zéro lancement), avant
  l'adaptateur qui revérifie chaque appel via le gate (défense en
  profondeur). Lectures `none` libres, inchangées. Configuration
  produit invalide refusée avant contrôle de contenu (3b préservé).

## Preuves (tests locaux, unittest, faux `filmcraft-cli`)

- Nouveau `test_craft_plan_mapping` + `test_craft_gate_product`
  mis à jour (plan `clip.move`, appel exact) : **23 tests OK**
  (10 s) — table de mapping, 6 opérations non mappables refusées,
  hash contenu (altération/forme libre/milli), empreinte exacte
  (valeur/cible/outil/paramètre serveur), exécution exacte
  (`timeline.move --save`), hors-plan (temps/clip/piste/doublon),
  séquence captions exacte (sous-ensemble/ordre/doublon refusés,
  argv `setText`→`setTimes`), opérations altérées après signature
  (`plan_hash_mismatch`, ni original ni altéré), cible signée
  altérée, plan `clip.split` approuvé refusé
  `craft_mapping_unavailable`, suppression enhanced (plan refusé /
  enhanced exact exécuté / autre clip refusé), approbation d'action
  ne couvre rien, `apply_plan` toujours fonctionnel avec la cible
  liée (révision 4). Zéro processus lancé sur chaque refus
  (enregistrement du faux CLI vide).
- Régression zone : `test_approval_signed + test_approve_cli +
  test_write_path + test_agent_loop + test_agent_loop_security +
  test_craft_adapter + test_craft_adapter_operations` : 117 tests,
  1 échec initial = ancien test gate niveau-seul à faux appel,
  mis à jour en appels réels dérivés (hors-plan niveau plan refusé)
  et repassé vert ; `test_craft_plan_mapping +
  test_craft_gate_product + test_agent_loop_security` :
  **44 tests OK** (22 s). `py_compile` OK.

## Non vérifié / limites honnêtes

- Mapping partiel assumé (4/10 opérations) : les 6 autres restent
  exécutables par `apply_plan` documentaire, pas par Craft, tant
  que registre/état de base ne permettent pas une traduction exacte.
- `jti` toujours non consommé par le chemin Craft (3b inchangé) :
  le lot exact peut être ré-exécuté pendant la fenêtre de validité
  de l'assertion ; consommation unique = point d'engagement du
  plan. Gate direct via adaptateur : appartenance exacte par appel,
  multiplicité imposée seulement par le lot produit.
- Aucun outil MCP n'expose encore `execute_craft_calls` (registre
  tâche 6 / intégration, hors zone) ; aucun vrai binaire Craft ni
  appareil réel testé, faux CLI uniquement.
- `test_server`/`test_guard` non relancés ici (hors zone, échecs
  connus au checkpoint 03) ; impact du champ `operations_hash`
  dans la cible à revérifier à l'intégration tâche 6/11.
