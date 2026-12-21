# Tâche 3/13 — Approbation signée (checkpoint, 2026-12-21)

Zone : `yourcut/mcp/write_path.py`, `approval*` (`approval.py`, `approve.py`),
câblage `agent_loop.py`, CLI `approve` (`yourcut/cli` → `yourcut.mcp.approve`),
+ gate CraftAdapter (exigence explicite « aucune auto-approbation »).
Aucun commit/push. Arbre préexistant préservé.

## État trouvé (déjà en place, vérifié dans le code)
- Assertion Ed25519 hors-ligne (`yourcut/mcp/approval.py`) : clé appareil
  hors racine (`0600`, créée par le geste humain), épingle publique seule
  dans la racine, scopes fermés publication/clonage, TTL ≤ 600 s borné par
  l'expiration de la demande, `jti` anti-rejeu durable append-only fsync,
  fail-closed si épingle/clé/registre absent ou corrompu.
- `write_path.py` : aucun vérificateur configuré = refus
  (`approval_unverified`) ; claims liés plan/hash/projet/niveau/outil/
  acteur/cible, expiration et `jti` vérifiés, rejeu refusé.
- `agent_loop.py` : WritePath construit avec le vérificateur signé sous
  épingle (jamais la graine) ; plan et action revérifiés par
  `ApprovalInbox.verify_signed` avant engagement ; approbateur = session
  locale dérivée, jamais un paramètre, jamais l'acteur.
- CLI approve : affiche le contenu exact figé + hash avant signature,
  exige `--hash` exact hors terminal interactif (sinon refus), résumé IA
  étiqueté hors hash. `yourcut.cli approve` délègue à cette CLI.

## Trous corrigés dans cette tâche
1. **Auto-approbation CraftAdapter** : `_revalidate` reconstruisait
   l'appel avec `approved=True, enhanced_approval=True` en dur — tout
   descripteur d'écriture forgé passait. Corrigé : toute écriture (et
   tout appel plan/enhanced) exige `approval_gate` injecté retournant
   exactement `True` pour cet appel ; absent/False/exception/non-True =
   refus `approval_required`/`enhanced_approval_required`, zéro
   processus lancé. Lectures `none` sans gate.
   `AgentLoop.craft_approval_gate(ident)` fournit le gate signé :
   revérifie l'assertion Ed25519 (signature, hash, niveau, expiration,
   rejet) à chaque appel, niveau enhanced jamais couvert par plan.
2. **Anti-rejeu action après crash** : le `jti` d'action était brûlé
   après exécution — un crash entre exécution et consommation rendait
   l'assertion rejouable avec une autre clé d'idempotence. Corrigé :
   `jti` consommé durablement avant l'exécuteur (point d'engagement,
   fail-closed) ; échec ensuite = nouvelle demande à ré-approuver ;
   retry même clé = résultat stocké, sans ré-exécution.

## Preuves (tests locaux, unittest)
- Zone approbation : `test_approval_signed + test_approve_cli +
  test_write_path + test_agent_loop + test_agent_loop_security +
  cli.test_cli` → **87 tests OK** (37 s).
- Craft : `test_craft_adapter + test_craft_adapter_operations` →
  **40 tests OK**, dont 7 nouveaux `NoAutoApproval` (sans gate, enhanced
  sans gate, gate False/exception/non-True, descripteur forgé, lecture
  sans gate, gate reçoit l'appel exact, execute_many sans gate = rien
  lancé) et harnais de test passé en gate explicite.
- Nouveaux tests agent_loop : jti brûlé avant exécuteur (échec puis
  rejeu refusé `approval_replay`, exécuteur appelé 1 fois) ; gate Craft
  signé (avant approbation False, plan True, enhanced False, inconnu
  False, après rejet False).

## Non vérifié / hors zone
- `test_server + test_guard` : 2 échecs au dernier run
  (`test_nested_raw_args_never_executed`, `test_tools_list_has_no_raw`,
  codes `unsupported_action` vs `raw_command_refused`) — fichiers hors
  zone, arbre modifié en parallèle par d'autres tâches ; non corrigés
  ici, à revérifier après intégration.
- CraftAdapter n'est encore appelé par aucun chemin produit (aucun
  appelant hors tests) : le gate est prêt et fail-closed, le branchement
  produit devra injecter `craft_approval_gate`.
- Assertion en ligne Quantum (step-up) pour publication/clonage : scopes
  toujours fermés hors-ligne, inchangé.
- Pas de test sur appareil réel ni GUI ; CLI et boucle testées en local.
