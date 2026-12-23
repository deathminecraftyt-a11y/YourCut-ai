# CLI YourCut AI by Quantum

Harness agent-native local, méthode inspirée de CLI-Anything
(HKUDS, Apache-2.0 ; patterns réimplémentés, aucun code copié).
Backend réel : `yourcut.mcp.server.McpServer` en processus, mêmes
outils typés `yourcut.*` que le MCP Quantum unique à venir.
Jamais de `command_run` brut ni d'outils `ui_*` Craft.

## Installation (entry point console)

```bash
pip install .          # depuis la racine du dépôt
yourcut --version      # yourcut 0.2.0
```

Sans installation, `python3 -m yourcut.cli` depuis le dépôt fait la
même chose. Le paquet (`pyproject.toml`) installe le noyau Python et
la CLI, pas les applications Craft ; le catalogue de prototypes
`yourcut/catalogue` est exclu.

## Commandes

```bash
yourcut --root <bundles> tools list
yourcut --root <bundles> --json call yourcut.effect_catalog --args '{}'
yourcut --root <bundles> --json effect catalog --args '{}'   # groupe généré
yourcut --root <bundles> approve list
yourcut --root <bundles> approve show <id>
yourcut --root <bundles> approve approve <id> --hash sha256:<hash exact>
yourcut --json catalog    # 85 entrées par groupes, parité cli.catalog MCP
yourcut registry --check
yourcut skill             # SKILL.md généré depuis le registre
yourcut repl              # interactif, session persistante
yourcut session           # agent JSONL, session persistante (voir ci-dessous)
yourcut --root <bundles> import deposit <fichier> --project-id <id>
yourcut music analyze <fichier>
yourcut scenes analyze <fichier>  # scènes/meilleurs segments, popup exclu (P2-9)
yourcut asset scene_list --args '{"file":"clip.mp4"}'  # idem via MCP local
yourcut community list    # ajouts communautaires locaux
yourcut account status
```

## Plans persistants one-shot + session pour les jobs

Un plan déposé dans `<root>/.yourcut-mcp/pending/` survit au
processus qui l'a créé (P1-6) : `plan_preview` one-shot →
approbation humaine (`approve`, hash exact) → outil d'écriture
one-shot fonctionnent en **trois processus séparés**, dans la
fenêtre d'expiration du plan (10 min). À la réhydratation, le hash
est recalculé sur l'état courant + opérations relues : fichier
altéré, symlink, expiration, fenêtre forgée et rejeu (autre clé
d'idempotence, copies restaurées) sont refusés. Prouvé par
`yourcut/cli/tests/test_plan_persistant_cli.py` et
`test_cli_e2e.py` (test one-shot trois processus).

Les jobs (rendu/export), eux, vivent **en mémoire du serveur
local** : lancés en one-shot sans `--wait`, ils meurent avec le
processus. La **session** reste la voie confort pour enchaîner
montage + suivi de jobs sur un seul serveur vivant, approbation
humaine en processus séparé pendant qu'elle attend.

```bash
yourcut --root <bundles> --scope quantum:yourcut:read \
        --scope quantum:yourcut:write session
# entrée JSONL, une demande par ligne :
# {"tool": "yourcut.plan_preview", "args": {...}}
#   -> l'humain approuve ailleurs :
#      yourcut --root <bundles> approve approve <plan_id> --hash sha256:<exact>
# {"tool": "yourcut.timeline_apply_operations", "args": {...}}
# {"tool": "yourcut.render_create", "args": {...}, "wait": 600}
# {"command": "tools"|"registry"|"catalog"|"quit"}
# sortie JSONL : {"code": 0|1|2, "payload": {...}}, flushée par ligne ;
# première ligne = session ready + nombre d'outils.
```

`repl` partage le même serveur pour toute la session. Pour un job
one-shot seulement, `--wait <secondes>` attend son état terminal
avant de sortir (délai dépassé : code 1, `wait_timeout`, job annulé
à la fermeture).

## Parité CLI / serveur MCP local / registre (2026-12-23)

- Registre gelé cœur 72 = 38 + 12 + 19 + 1 + 2, plus 13
  hors cœur branchés au manifeste (dont audio SoundCraft) :
  **catalogue CLI 85 entrées**, généré du registre (anti-dérive),
  groupes `yourcut <groupe> <action>` sauf groupes réservés
  (`music`, `import`, …) qui passent par `call`.
- Serveur local en lecture+écriture : **85 outils visibles**
  (40 en lecture, 45 en écriture), soit exactement les entrées
  enregistrées du catalogue. Tout écart futur catalogue/serveur
  est refusé `not_registered_yet`, jamais simulé (test de parité).
- 85 `branche`, 0 `declare_non_branche` au manifeste
  (`docs/mcp-quantum/manifeste.json`) ; `voice_generate` reste
  dépendant du provisionnement Kokoro de l'hôte (refus typé
  sans provisionnement, jamais simulé).
- 17 candidats hors cœur (collab/système/intégration) réservés,
  refusés honnêtement, jamais absorbés dans les 72.
- Scopes au lancement, défaut lecture seule. Écriture : plan →
  approbation humaine sur contenu exact + hash (hors appel IA) →
  apply avec plan_id/plan_hash/expected_revision/idempotency_key ;
  actions renforcées (création, import, rendu, export…) : premier
  appel `approval_required`, réappel après approbation avec
  `approval_request_id`.
- Codes de retour : 0 ok, 1 refus/erreur outil, 2 usage.
- `SKILL.md` généré depuis le registre + specs réelles :
  régénérer avec `yourcut skill > docs/cli/SKILL.md`.

## Non fait / manques connus

- Déploiement `yourcut.*` dans le MCP Quantum unique : **dernière
  étape**, après fin complète prouvée (pas fait ici).
- Jobs inter-processus : toujours en mémoire du serveur (session
  ou `--wait`) ; seuls les plans sont persistants (P1-6 ci-dessus).
- Deux systèmes communautaires coexistent (`yourcut.community`
  exposé ici, `yourcut.communaute` en module séparé non exposé
  dans cette CLI) : unification hors zone CLI.
- Installeurs Craft : packaging séparé, cette CLI n'y est pas
  encore embarquée.
