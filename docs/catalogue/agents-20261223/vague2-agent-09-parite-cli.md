# Vague 2 agent 09 — Parité CLI complète (2026-12-23)

Base : rapport agent-07 (vague 1) + skill critic-loop. Zone respectée :
`yourcut/cli/main.py` et tests CLI **non touchés** (modifiés par
parallèles). Livrés : test disjoint
`yourcut/mcp/tests/test_parite_cli_vague2.py`, ce rapport, et 2
corrections de compteurs hors partagés. Aucun push.

## Verdict

Parité dispatch **exacte et désormais verrouillée par test** :
83 = 83 sur les 6 surfaces locales, scopes identiques outil par
outil, écart ∅ dans les deux sens. Seul écart MCP → CLI locale :
les **7 méta Quantum** (90 = 83 + 7). Le compteur **77 est périmé**
partout où il restait comme attendu ; corrigé hors partagés,
reste 1 occurrence dans un fichier partagé (voir intégrateur).

## Diff prouvé par exécution (pas par lecture de doc)

`python3 -m unittest yourcut.mcp.tests.test_parite_cli_vague2 -v`
→ **8 tests OK** (0,4 s). Surfaces mesurées dans le test :

| Surface | Mesure | Voie d'exécution |
|---|---|---|
| CLI locale | 83 (38 read / 45 write, 26 groupes) | `command_catalog()` + sous-processus `python3 -m yourcut.cli --json catalog` |
| MCP local write | 83 | vrai JSON-RPC `tools/list` en processus (`McpServer.handle`) |
| MCP local read (défaut) | 38 | idem, scope read |
| Manifeste | 83, `tools_exposed: 83`, by_scope 38/45 | `docs/mcp-quantum/manifeste.json` |
| Relais | 83 capacités | `relay.CAPABILITIES` |
| Scopes / registre branché | 83 / 83 | `scopes.TOOL_SCOPES`, `registry.ENTREES[statut=branche]` |

Comparaisons du test : ensembles nommés égaux deux à deux (pas que
les compteurs), aucun doublon, scope par outil identique sur
CLI/manifeste/scopes/`_meta["quantum/scope"]` MCP, `readOnlyHint`
cohérent avec le scope, statut `branche` partout, forme d'usage CLI
réelle, 17 exclus = 17 candidats registre, disjoints des surfaces.

## Écarts exacts

### 1. Méta : 7 outils MCP Quantum sans commande CLI locale

`yourcut.status`, `yourcut.capabilities`, `yourcut.device_status`,
`yourcut.pairing_start`, `yourcut.pairing_status`,
`yourcut.device_revoke`, `yourcut.command_status`
(commandes Quantum : `status`, `capabilities`, `device-status`,
`pairing-start`, `pairing-status`, `device-revoke`,
`command-status`). Le test prouve leur absence des 5 surfaces
locales (CLI, MCP local, manifeste, relais, scopes) et
83 + 7 = 90. Équivalents partiels sous un autre binaire
(`yourcut-relay pair/status/revoke`) : inchangés depuis agent-07,
toujours invisibles depuis `yourcut --help`.

### 2. Compteurs 77 / 83 / 90

- **77** = ancien total avant les 6 SoundCraft hors cœur
  (`audio_session_create/get/update`, `audio_plugin_list`,
  `audio_command_list`, `audio_bounce_create` ; le test vérifie
  83 − 77 = 6 et que ce sont exactement la zone `hors_audio`).
- **83** = 72 cœur gelé + 11 branchés hors cœur. Le test calcule
  `72 + len(registry.BRANCHES_HORS_COEUR)` et fige l'instantané 83
  en un seul endroit daté (pas de 77 codé en dur recréé).
- **90** = 83 dispatch + 7 méta, côté MCP Quantum live seulement
  (agent-07 : guide v1.24.0, 197 outils dont 90 `yourcut.*` ;
  non re-mesuré live par ce lot, aucun appel réseau).

État des 3 tests CLI rouges 83 ≠ 77 d'agent-07 : **déjà corrigés
par l'agent-04 vague 2** (formule registre, voir
`docs/catalogue/vague2/agent-04-cli-parite.md`) — ne pas re-corriger.
Restent leurs noms `test_catalog_72_groupes` /
`test_catalog_complet_72_plus_1_statuts`, trompeurs mais verts.

### 3. Exception de forme unique

`yourcut.music_analyze` : seule des 83 en forme
`yourcut call yourcut.music_analyze --args '{}'` (groupe `music`
réservé par l'analyse locale directe) ; les 82 autres en forme
groupe. Verrouillé par `test_usage_cli_forme_reelle`.

### 4. Manifeste : compteurs justes, statut de déploiement périmé

`counts.tools_exposed: 83` et `branche_reel: 83` sont exacts
(agent-07 notait 80 : résolu). En revanche
`deployment.status: "not_deployed"` + `feature_flag_default: false`
+ guide « à régénérer avant tout déploiement » contredisent le live
90 outils. Non corrigé ici : le manifeste est généré
(`generer_manifeste.py`, modifié par un parallèle pendant ce lot,
qui a aussi mis `docs/mcp-quantum/README.md` à 83/90 en cours de
route — je n'y ai donc pas touché).

## Corrigé par ce lot (hors partagés, preuves)

- `yourcut/mcp/relay.py:18` docstring : « 77 outils au 2026-12-22 :
  35 lecture + 42 écriture » → « 83 outils au 2026-12-23 : 38 + 45 ».
- `yourcut/mcp/README.md:16-18` : défaut read 35 → 38
  (16 base + 22 canoniques/hors cœur), write 77 (35+42) → 83 (38+45).
- Preuve : `grep "77 outils"` sur les deux fichiers + README
  mcp-quantum → aucune occurrence ; test de parité relancé vert
  après correction. Diff limité à ces 2 fichiers (5 lignes).

## Correctifs précis pour l'intégrateur (fichiers partagés)

1. **`yourcut/mcp/server.py:43`** (modifié par parallèle, non
   touché) : « Schémas métier complets pour les 77 outils
   enregistrés » → « les 83 outils ». Dernière occurrence « 77
   outils » du code `yourcut/mcp/`.
2. **`yourcut/cli/main.py`** (propriétaire CLI) : documenter les
   7 méta dans l'aide/`skill` — phrase proposée : « Statut,
   appairage et révocation d'appareil : outils méta du MCP Quantum
   (`yourcut.status`, `yourcut.pairing_start`, …) ou binaire
   `yourcut-relay` ; pas de commande `yourcut` locale. » Ou exposer
   `yourcut device status` / `yourcut pairing …` délégant au
   daemon relais (décision produit, agent-07 reco 2, toujours
   ouverte).
3. **Manifeste** (propriétaire générateur) : passer
   `deployment.status` à l'état live réel et régénérer
   (`generer_manifeste.py --check` vert exigé) ; ne pas éditer le
   JSON à la main.
4. **Tests CLI** (propriétaire CLI, optionnel) : renommer
   `test_catalog_72_groupes` → `test_catalog_groupes_registre` et
   `test_catalog_complet_72_plus_1_statuts` →
   `test_catalog_complet_statuts` pour ne plus annoncer 72 comme
   total.
5. **Après commit de l'arbre sale** : relancer
   `python3 -m unittest yourcut.mcp.tests.test_parite_cli_vague2`
   (rapide, sans réseau) + re-mesurer le live 90 côté Quantum ;
   si un outil entre/sort, le test échoue en nommant la surface
   divergente — mettre à jour manifeste et ce rapport dans le
   même lot.

## Passe adversariale (critic-loop)

- « 83 = 83 » pourrait cacher un échange de noms : non, égalité
  d'ensembles nommés + scopes par outil, sur 6 surfaces.
- Doublons masqués par dict/set : comptés séparément (catalogue,
  manifeste, relais) — aucun.
- Visibilité par défaut : read seul = 38/83, verrouillé par test
  (`test_visibilite_par_scope_defaut`) ; une IA sans scope write
  conclura toujours « outil absent » si elle ne lit pas l'aide.
- Le test fige 83 en instantané daté : à la prochaine croissance il
  échouera volontairement en un point unique, au lieu de laisser
  6 compteurs dériver en silence comme le 77.
- Non vérifié : live Quantum (90, `cli.run` sur les 90), exécution
  réelle des 82 commandes de groupe une par une, appareil de Nlox,
  schémas `anyOf` music/scene côté MCP (signalé par agent-04 au
  propriétaire registre, toujours ouvert).
