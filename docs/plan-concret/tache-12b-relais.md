# Checkpoint tâche 12b — Relais local YourCut étendu (préparation, aucun déploiement)

Date : 2026-12-21 ~19:53–20:05 CET. Zone exclusive : `yourcut/mcp/relay*`
(+ tests `test_relay.py`/`test_relay_service.py`), hors approbation
tâche 3 et registre tâche 6 (lus, jamais modifiés ; md5 inchangés).
**Aucun déploiement, aucun push, aucun outil MCP live appelé.**

## Livré

1. **`relay.py` — capacités dérivées, plus de liste manuelle.**
   `CAPABILITIES` = table `scopes.TOOL_SCOPES` (46 outils au
   2026-12-21 après alignement tâche 6 survenu pendant la tâche :
   24 lecture + 22 écriture), annoncées à l'appairage (`claim`) et à
   chaque poll. Aucun `plan_apply` inventé (retiré des capacités ;
   l'exécuteur le refuse toujours `local_approval_required`).
   `RelayError.details` + `_safe_error_details` : les métadonnées
   d'approbation nécessaires au flux distant
   (`approval_request_id`, `approval_level`, `action`,
   `missing_scope`, `missing`/`malformed`) sont postées après
   allowlist stricte (formats bornés) ; tout le reste (message,
   chemin, clé inconnue) est jeté. Brut imbriqué refusé en priorité
   (`raw_command_refused`) même pour une action inconnue.
2. **`relay_service.py` — exécution locale complète et sûre.**
   `LocalExecutor` délègue les 46 outils enregistrés au `McpServer`
   local, seul juge (scopes, schémas, garde brut, approbations) :
   - lectures + `plan_preview` + `job_status/list` : direct ;
   - écritures plan (`timeline_apply_operations`, `clip_*`,
     `effect_*`, `audio_mix_update`, `captions_update`,
     `color_update`) : plan approuvé localement hors MCP exigé par le
     serveur (hash exact, assertion signée tâche 3), sinon refus typés
     `plan_approval_required` (champs manquants relayés) /
     `plan_not_approved` ;
   - actions (`project_create`, `history_undo/redo`,
     `project_snapshot`) et renforcées (`render_create`,
     `export_interchange`) : 1er appel = demande déposée,
     `approval_required` + `approval_request_id` relayé ; exécution
     seulement après approbation locale exacte et réémission ;
   - renforcées non branchées (`asset_import`, `voice_generate`,
     + `transition_set`/`keyframe_set`) : `write_not_available`
     honnête, niveau nommé ;
   - `job_start` kind sensible refusé sans approbation par le
     gestionnaire de jobs ; `job_cancel` direct ;
   - auto-approbation en paramètre (`approved`, `approval_hash`,
     `consent`…) refusée par le relais avant le serveur ;
   - enregistré au registre mais non aligné scopes/serveur :
     `tool_not_exposed` (mécanisme fail-closed ; ensemble vide après
     l'alignement tâche 6 du soir) ; reste : `unsupported_action`.
   Initialize MCP paresseux avec client stable
   `yourcut-relay-quantum` : l'acteur survit aux redémarrages, une
   approbation déposée avant redémarrage reste réémissible.
   `capability_table()` expose action/outil/scope/approbation.
3. **Appairage réel préparé + pause.** `pair()` inchangé côté secret
   (jeton au coffre système seul, refus avant réseau sans coffre),
   capacités 46 annoncées au `claim`. `pause()`/`resume()` persistés
   dans l'état local : `poll_loop` refuse `relay_paused` avant tout
   réseau (y compris pause posée pendant la boucle). `status()`
   expose `paused`, `capabilities`, `capabilities_count` sans secret.
   `unpair()` reste honnête : révocation serveur non effectuée.
4. **Manifeste régénéré** (`docs/plan-concret/tache-12/`) : au début
   de la tâche, alignement incohérent (registre 46 enregistrés vs
   scopes/serveur 38) → `--check` refusé fail-closed, rien régénéré.
   L'agent tâche 6 a aligné scopes+serveur à 46 pendant la tâche ;
   alignement alors cohérent → régénération + `--check` OK :
   **49 exposables** = 40 branchés + 6 déclarés non branchés + 3
   service relais ; 26 lecture / 23 écriture ; 26 canoniques non
   exposés. (Le registre classe toujours `render_create`/
   `export_interchange` en `declare_non_branche` alors que le serveur
   les branche : compteur du manifeste à corriger côté tâche 6.)

## Preuves (sorties réelles, 2026-12-21)

- `python3 -m unittest test_relay test_relay_service test_guard
  test_connexion_securite_qa test_scopes test_registry` :
  **116 tests, 1 échec** — `test_guard.test_tools_list_has_no_raw`
  attend 38 outils en dur, le serveur en liste 46 depuis
  l'alignement tâche 6 (hors zone 12b, à mettre à jour par tâche 6 ;
  aucun brut listé). Tous les tests relais passent, dont :
  - délégation des 46 capacités au serveur local, noms réels ;
  - bout en bout réel (`McpServer` write, clé d'approbation isolée) :
    `project_create` distant → `approval_required` renforcé +
    `approval_request_id`, réémission avant approbation refusée,
    approbation locale du hash exact → exécution unique + rejeu
    idempotent ; `timeline_apply_operations` sans plan →
    `plan_approval_required` + champs ; `voice_generate` →
    `write_not_available` renforcé ;
  - détails d'approbation préservés et assainis (chemin/clé
    malformés jamais postés), pause persistée bloquant le polling
    avant réseau, capacités annoncées au `claim`.
- `generer-manifest.py` puis `--check` → `OK manifeste à jour`
  (49/40/6/3, lecture 26, écriture 23), manifeste 113 710 octets.
- `capability_table()` : 46, approbations none 27 / plan 14 /
  enhanced 5 (`project_create`, `asset_import`, `voice_generate`,
  `render_create`, `export_interchange`).

## Reste / non vérifié

- Aucun appairage réel : le MCP live n'expose toujours aucun
  `yourcut.*` (déploiement = dernière étape, décision Nlox) ; le
  patch serveur doit dispatcher les outils réels (pas `plan_apply`)
  et poster les refus typés ci-dessus tels quels.
- Révocation serveur d'appareil : toujours inexistante (outil MCP à
  créer au déploiement) ; pause et `unpair` locaux seulement.
- `test_guard` (38 en dur) et statut registre de
  `render_create`/`export_interchange` : retombées tâche 6.
- Appareil réel, redémarrage en pleine approbation, scopes read-only
  bout en bout via relais : non vérifiés sur matériel.
