# Agent 7/15 — Parité CLI complète YourCut (2026-12-23)

Lecture seule, aucun code modifié, aucun push. Méthode critic-loop :
inventaire par exécution (pas par lecture de doc), puis passe
adversariale sur les compteurs annoncés.

## Verdict en une phrase

La parité **montage** est exacte et prouvée live (83 = 83, écart ∅ dans
les deux sens, scopes identiques) ; les seuls écarts sont les **7 outils
méta MCP sans commande CLI locale**, les **commandes CLI locales sans
outil MCP** (volontaires, documentées), et **3 tests CLI rouges** restés
sur l'ancien compteur 77.

## Surfaces mesurées (preuves)

| Surface | Compteur mesuré | Preuve |
|---|---|---|
| MCP Quantum live `tools/list` | 197 outils, **90 `yourcut.*`** | `client.py list-tools` le 2026-12-23 (connecteur custom.quantum-mcp) |
| MCP live `cli.catalog {project:yourcut}` | **90 commandes** `quantum yourcut <kebab>`, toutes dispatchables | appel live `cli.catalog` |
| CLI locale `command_catalog()` | **83 entrées** (72 cœur + 11 hors-cœur branchés) | exécution Python sur l'arbre de travail |
| Serveur MCP local `tools/list` read+write | **83 outils** (38 read seuls) | `list_tools()` sur racine temporaire |
| Relais `relay.CAPABILITIES` | **83 capacités** (= `scopes.TOOL_SCOPES`) | exécution Python |
| Manifeste `docs/mcp-quantum/manifeste.json` | `tools_exposed: 83` (38 read / 45 write) | lecture du fichier (modifié non commité, voir limites) |
| Registre gelé | 100 entrées = 72 cœur + 11 branchés hors-cœur + 17 candidats | `registry.compteur()` |

Le contexte de mission (81 `yourcut.*` guide v1.23.0, 74 capacités
relais) est **périmé** : le live est en guide v1.24.0, 90 `yourcut.*`
(7 méta + 83 dispatch), relais 83. Ne plus citer 81/74.

## Écart 1 — MCP sans commande CLI locale : 7 méta (exact)

`command_catalog()` ⊂ MCP live, différence exacte :

| Outil MCP live | Commande `quantum yourcut …` (cli.run) | Équivalent CLI locale |
|---|---|---|
| `yourcut.status` | `status` | aucun (`account status` = accueil compte, autre chose) |
| `yourcut.capabilities` | `capabilities` | partiel : `tools list` / `catalog` (surface locale, pas l'appareil lié) |
| `yourcut.device_status` | `device-status` | `yourcut-relay status` (daemon séparé, pas `yourcut …`) |
| `yourcut.pairing_start` | `pairing-start` | aucun (l'appairage local se fait par `yourcut-relay pair`, code lu sur stdin) |
| `yourcut.pairing_status` | `pairing-status` | aucun |
| `yourcut.device_revoke` | `device-revoke` | `yourcut-relay revoke` (daemon séparé) |
| `yourcut.command_status` | `command-status` | aucun (les jobs locaux passent par `job status` / `--wait`) |

Sens inverse : **CLI catalogue sans MCP = ∅**. Les 83 dispatch ont
chacun leur commande des deux côtés : locale `yourcut <groupe> <action>
--args '{}'` (26 groupes) et Quantum `quantum yourcut <groupe-action>`
via `cli.run`. Scopes comparés un par un entre catalogue local et
`cli.catalog` live : **0 différence** ; `read_only` cohérent avec le
scope sur les 90.

Exception de forme, pas de fond : `yourcut.music_analyze` n'a pas de
commande de groupe locale (`music` est réservé par `music analyze
<fichier>`, analyse locale directe) ; la voie annoncée dans le
catalogue est `yourcut call yourcut.music_analyze --args '{}'`,
vérifiée par test. C'est la seule des 83 dans ce cas
(`COMMANDES_RESERVEES`).

## Écart 2 — CLI locale sans outil MCP (volontaire, à assumer)

Commandes propres de `yourcut` (parser `yourcut/cli/main.py`) sans
`yourcut.*` correspondant — toutes locales par conception, aucune ne
doit être promise via MCP :

| Commande(s) | Nature | Pourquoi pas d'outil MCP |
|---|---|---|
| `tools list/show`, `call`, `registry [--check]`, `catalog`, `skill`, `repl`, `session` | harness/introspection | méta-CLI, pas du montage |
| `approve list/show/approve/reject` | approbation humaine locale | hors MCP par sécurité (contenu exact + hash) |
| `community` × 11 (list, journal, installed, counter, preview, publish, show, install, activate, deactivate, uninstall, revoke) | ajouts communautaires locaux | `yourcut.community_*` absent du MCP live (backend non prouvé, dit dans le connecteur) |
| `account status` | accueil compte Quantum | état local honnête, pas un outil |
| `import deposit/list/credits/proof` | dépôt local d'asset par l'utilisateur | geste sélecteur de fichier ; l'IA enregistre ensuite via `yourcut.asset_import` |
| `music analyze <fichier>` | analyse locale directe | doublon d'interface de `yourcut.music_analyze` (fichier local vs asset du projet) |
| `scenes analyze <fichier>` | analyse locale directe | pendant local de `yourcut.asset_scene_list` |
| `sources list/show/check` | catalogue sources libres de droits | registre gelé, budget hors-cœur I plein (commentaire dans le code) |
| `stock sources/search/import/credits`, `stock sfx sources/search/import` | stock Openverse/Wikimedia sans clé | idem, CLI locale seulement (commentaire dans le code) |

Plus deux entry points séparés (`pyproject.toml`) hors CLI `yourcut` :
`yourcut-relay` (pair/status/pause/resume/revoke/run…) et
`yourcut-cloud-relay`. Ce sont eux qui couvrent localement une partie
des 7 méta MCP (voir tableau écart 1), mais sous un autre binaire :
une IA qui ne connaît que `yourcut --help` ne les voit pas.

## Écart 3 — Registre : 17 candidats sans CLI ni MCP (exact)

Ni commande, ni outil, refusés honnêtement `not_registered_yet`
(prouvé par `test_canoniques_refus_honnete_via_cli`, vert) :
`marketplace_item_list`, `plugin_list`, `system_capability_list`,
`integration_account_list`, `collab_member_update`,
`collab_permission_check`, `collab_member_list`, `comment_create`,
`comment_list`, `comment_update`, `share_link_create`,
`share_link_list`, `share_link_revoke`, `collab_lock_acquire`,
`collab_lock_release`, `collab_review_create`, `collab_review_decide`.
Cohérent avec `excluded_not_exposed` du manifeste (mêmes 17).

Statut en retard sur le réel (déjà documenté dans `skill_markdown`) :
`voice_generate`, `render_create`, `export_interchange` sont
`declare_non_branche` au registre mais enregistrés, dans le catalogue
CLI, dans le relais et dans le MCP live. Le compteur registre dit
`branche_reel: 80` alors que 83 sont exposés : ne pas utiliser
`branche_reel` comme compteur de parité.

## Écart 4 — Tests CLI rouges : compteur 77 périmé (prouvé)

`python3 -m unittest yourcut.cli.tests.test_cli` : **23 tests, 3 échecs**,
tous `83 != 77` :

- `test_catalog_72_groupes` (ligne 86)
- `test_catalog_complet_72_plus_1_statuts` (ligne 107)
- `test_one_shot_call_registry_catalog` (ligne 259)

Cause : les 6 outils SoundCraft/DAW (`audio_session_*`,
`audio_plugin_list`, `audio_command_list`, `audio_bounce_create`) ont
porté le catalogue de 77 à 83 sans mettre à jour ces assertions codées
en dur. Le test de parité structurel `test_parite_catalogue_serveur_registre`
(72 + `len(BRANCHES_HORS_COEUR)`) passe, lui : la parité tient, ce sont
les constantes qui mentent. Correction proposée (non faite, lecture
seule) : remplacer `77` par `72 + len(registry.BRANCHES_HORS_COEUR)`
dans les 3 tests, comme le fait déjà le test de parité.

Textes périmés du même lot, à corriger avec : docstring relais
« 77 outils au 2026-12-22 » (`yourcut/mcp/relay.py:18`), noms de tests
`…72…`. Le « cœur 72 » des aides CLI reste exact (c'est le cœur gelé,
pas le total exposé).

## Passe adversariale (critic-loop)

- **« 83 = 83 » peut cacher un échange** : non, comparaison d'ensembles
  nommés dans les deux sens (catalogue local, serveur local, MCP live,
  cli.catalog live, relais) : mêmes 83 noms partout, scopes identiques.
- **Scope par défaut** : CLI locale défaut lecture seule (38 outils
  visibles) contre MCP filtré par scopes du token : une IA en CLI sans
  `--scope quantum:yourcut:write` voit 38/83 — parité de surface, pas
  de visibilité par défaut. Documenté dans l'aide, mais c'est le piège
  n°1 pour une IA qui conclurait « outil absent ».
- **Jobs one-shot** : en CLI locale un job lancé sans `--wait` meurt
  avec le processus ; côté MCP le suivi passe par `command_status`/
  `job_status` sur l'appareil. Même nom d'outil, durée de vie différente.
- **Approbation** : MCP = élicitation dans l'app IA + approbation
  appareil ; CLI = `approve` en processus séparé. Parité d'outils,
  pas de parcours.
- **Arbre de travail sale** : `registry.py`, `registry_tools.py`,
  `scopes.py`, `manifeste.json` etc. modifiés non commités au moment de
  la mesure (autres agents de la vague). Les compteurs locaux reflètent
  cet arbre ; ils concordent avec le live (83/90), donc le risque est
  faible, mais un re-contrôle après commit reste à faire.
- **Non vérifié** : exécution réelle des 83 commandes de groupe une par
  une (seuls `effect catalog` et les refus sont exercés par les tests
  CLI ; le reste est généré du registre, risque faible mais non nul),
  `cli.run` live sur les 90 (seul `cli.catalog` appelé, lecture seule),
  comportement sur l'appareil de Nlox.

## Recommandations (par priorité)

1. Corriger les 3 assertions 77 → formule registre (tests rouges = CI
   Craft déjà fragile, ne pas laisser un rouge connu).
2. Décider des 7 méta côté CLI locale : soit les exposer (`yourcut
   device status`, `yourcut pairing …` délégant au daemon relais),
   soit documenter dans `yourcut --help`/`skill` que statut/appairage/
   révocation vivent dans `yourcut-relay` et le MCP. Aujourd'hui rien
   ne le dit dans l'aide CLI.
3. Mettre à jour les compteurs cités partout (81/74/77 → 90/83/83) :
   docstring relais, contexte de mission, mémoire.
4. Re-mesurer après commit de l'arbre sale (une commande :
   `yourcut catalog --json | wc -l` + `list-tools`).
