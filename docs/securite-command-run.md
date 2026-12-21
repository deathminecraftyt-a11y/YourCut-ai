# P0 `command_run` brut dans les MCP internes Craft — plan exact de fermeture

Date : 2026-12-21. Périmètre lu (lecture seule) :
`craft/{filmcraft,effectcraft,soundcraft}/crates/automation/` uniquement.
Aucun code modifié par ce document, aucun commit. Méthode : skill
`critic-loop` (passe adversariale en §7).

## 0. Verdict en une phrase

Les trois MCP internes exposent l'exécution **arbitraire** de commandes
moteur (`command_run` / alias), plus des équivalents tout aussi bruts
(batch, `control`/`ui_control` any-method, `run_script`, pilotage UI).
Le confinement fichiers existant (roots) n'est **pas** une allowlist de
commandes : il borne *où* on écrit, pas *quoi* on exécute. Fermeture =
profil **YourCut par défaut, fail-closed, injecté à la construction**,
gate central unique par app sur le chemin d'exécution, outils bruts
retirés de `tools/list` **et** rejetés à `tools/call`, mode amont
permissif réservé à `cfg(test)`/feature non livrée.

Point critique de conception : **ni un flag CLI, ni une variable
d'environnement, ni un champ d'arguments MCP ne peuvent porter
l'allowlist**. Celui qui lance le binaire livré (une IA locale) peut
poser le flag/la variable lui-même. La politique doit donc être
compilée dans le binaire livré (table générée, §3) et le constructeur
par défaut doit être le profil restreint, pour que les appelants hors
zone (CLI `mcp`, `--bridge`, live) soient sûrs **sans changement de
signature**.

## 1. Où c'est exposé, exactement

### 1.1 FilmCraft — `craft/filmcraft/crates/automation/src/server.rs`

| Surface | Lignes | Détail |
|---|---|---|
| Constructeurs | 213-222 | `headless`/`bridge`/`live` : aucun paramètre de politique, `tool_router` complet toujours |
| Exécution centrale | 264-286 | `pub run(id, params)` → `run_on` → `Session::execute` (headless) ou `BridgeClient::execute` (fenêtre). Aucun filtre sur `id` |
| `command_run` | 366-373 | `id`+`params` libres → `self.run(&p.id, …)` |
| `command_batch` | 375-~402 | boucle `run_on(&st.id, …)`, aucun plafond de steps, exécution au fil de l'eau (partiel si échec) |
| `media_import` | 442-449 | chemins absolus libres → `file.import` |
| `ui_click/drag/key/type` | ~540-585 | pilotage fenêtre |
| `ui_control` | 589-596 | **toute** méthode du canal de contrôle (`p.method` libre) |
| Instructions | 677 | annonce `command_run`/`command_batch` au client |
| Long job | 697-716 (`call_tool`) | `command_run` + `file.exportMedia wait:true` court-circuite le routeur → `run_long` (`long_job.rs:47-…`) : **un gate placé seulement dans le handler `command_run` est contourné ici** |
| Confinement | `folders_reply` ~630-640 | `confined: false` explicite : FilmCraft ne tient pas les agents à leurs dossiers |

Autres entrées du même crate : `bridge.rs` `BridgeClient::execute/call`
(pub, ~72-115) envoie `engine.execute` à la fenêtre ; `live.rs`
route vers fenêtre ou headless sans politique. Ce sont des API de
bibliothèque : le gate MCP ne les ferme pas (voir §8).

### 1.2 EffectCraft — `craft/effectcraft/crates/automation/src/`

| Surface | Fichier:lignes | Détail |
|---|---|---|
| `tools::run` | `tools.rs:110-124` | dispatch unique ; seul filtre existant : `UNCONFINED_ONLY` (108) refusé **si** confinement actif |
| `execute_command` (fn) | `tools.rs:218-222` | `command`/`id` + `params` (objet ou chaîne JSON) → `b.exec(id, params)` |
| Alias `execute_command` | `tools.rs:692-706` | catalogue, `bridge_only: false` |
| Alias `command_run` | `tools.rs:1079-1093` | **même fn** `execute_command` : fermer un nom ne ferme pas l'autre |
| `run_script` | `tools.rs:707-721` (+ fn ~285) | JavaScript arbitraire → `script.run` : pire que `command_run` |
| `batch` | `tools.rs:1044-1059`, fn 590-597 | → `engine.batch`, steps libres, références `$N` |
| `command_batch` | `tools.rs:1108-1117`, fn ~1155-1176 | boucle `execute_command` |
| `control` | `tools.rs:1037-1043`, fn 657-661 | toute méthode canal de contrôle |
| `ui_click/drag/key/type/set`, `script_ui` | fn 632-656 | passthrough UI |
| Outils typés à chemins | `open_project`/`save_project`/`render_frame(path)`/`set_property(expression)` | commandes fixes mais paramètres fichiers/expressions libres |
| Dispatch MCP | `server.rs:171-186` | `tools/list` et `tools/call` passent tous deux par `tools::available(is_bridge)` : **un seul point à filtrer** |
| Exécution centrale | `backend.rs:188-215` | `exec` (confinement + `refuse_missing_footage`) → `run` privé (`execute_checked` ou `engine.execute` bridge). Les lookups internes utilisent déjà `run` privé (195-198) : séparation caller/interne déjà amorcée |
| `Backend::control` | `backend.rs:230-239` | méthode libre vers la fenêtre |
| Long job | `long_job.rs:36-66, 84` | `command_run`/`execute_command` + `renderQueue.render` intercepté dans `serve` avant `handle_line`, mais repasse par `guarded("command_run", …)` : un gate dans `tools::run`/`Backend::exec` le couvre, un gate dans `server::request` non |
| Confinement | `confine.rs:59-99` (REFUSED), `check_command_for_target` ~395-… | refuse scripts/plugins/executeFile **si confiné** ; sinon rien. Même confiné, toute commande non listée passe (ex. `file.saveAs` dans les roots, `prefs.set` hors scripting) |
| Live | `agents.rs:165-222` | backends fenêtre/headless construits ici : la politique doit y être propagée, sinon le routage la perd |

### 1.3 SoundCraft — `craft/soundcraft/crates/automation/src/`

Pas de nom `command_run` : l'équivalent s'appelle `execute`.

| Surface | Fichier:lignes | Détail |
|---|---|---|
| Définitions | `mcp.rs:38-~195` (`tool_definitions`) | `execute` 52-60, `batch` 61-68 (plafond 1000, `MAX_BATCH_CALLS` l.10), `ui_set`/`menu_invoke`/`click`/`drag`/`key`, `open/save/import/bounce` à chemins |
| Exécution centrale | `mcp.rs:242-247` | `exec(cmd, params)` → `backend.call("engine.execute", …)`, aucun filtre (seul `file.import_audio` a un contrôle d'args) |
| Dispatch | `mcp.rs:249-322` | `execute` 253-256, `batch` 257-285 (exécution au fil de l'eau), outils typés → `exec` commande fixe, UI → `backend.call("ui.*")` direct |
| `list`/`call` | `mcp.rs:325-336` | `list()` renvoie `tool_definitions()` tel quel |
| Constructeur | `mcp.rs:353-359` | `Server::new(backend)` sans politique |
| Backend headless | `lib.rs:34-41, 76-97` | trait `Backend::call` pub ; `Headless::answer` exécute `engine.execute`/`command` libres (80-90), confinement fichiers seulement (`file_access::confine`, 102-105) |
| Roots | `args.rs:40-50` | `--automation-*-root` : fichiers, pas commandes |

### 1.4 Ce qui n'existe pas aujourd'hui

Aucune notion de profil/scope/allowlist dans les trois crates
automation. Les seuls garde-fous sont : consentement agents (fenêtre),
token canal de contrôle, confinement fichiers (Effect/Sound, optionnel
ou partiel ; Film : non appliqué), arguments d'outil stricts
(top-level seulement, `params` reste libre), annotations MCP
(`destructiveHint` etc. : déclaratif, n'empêche rien).

## 2. Modèle cible

Deux niveaux d'autorisation, à ne pas confondre :

1. **`raw_allowed`** : ids que l'appelant MCP peut choisir lui-même
   via `command_run`/`execute_command`/`execute`/batch. **Profil
   YourCut livré : ensemble vide par défaut** (les outils bruts
   disparaissent), ou sous-ensemble explicite si un besoin produit
   est prouvé. C'est la fermeture du P0.
2. **`typed_allowed`** : ids fixes que les outils typés restants
   invoquent (`command.list`, `project.inspect`, `comp.new` via
   outil dédié, etc.), avec politique de paramètres par commande.
   Un outil typé dont la commande ou les paramètres ne sont pas dans
   la table est retiré/rejeté aussi.

Plus, dans le profil YourCut, retrait+rejet systématique de :
`control`/`ui_control` (any-method), `run_script`, pilotage UI
mutant (`ui_click/drag/key/type/set`, `click/drag/key`,
`menu_invoke`, `script_ui`), et des paramètres chemins libres des
outils typés fichiers (`media_import`, `open/save_project`,
`open/save_session`, `import_audio`, `bounce_mix`,
`render_frame{path}`, `screenshot{path}`, `new_session{template:path}`)
— ces derniers soit retirés, soit chemins confinés aux roots **et**
injectés/validés côté YourCut (jamais un chemin absolu libre venu du
client MCP). Lecture seule conservée : `command_list`/`list_commands`,
`describe_command`, inspections, `agent_folders`, `render_preview`
sans `path`, `ui_inspect`/`ui_elements` (lecture), screenshot inline
sans `path`.

## 3. La politique : forme et source de vérité

Nouveau module par crate : `src/policy.rs` (+ table générée
`src/policy_table.rs`), déclaré dans `lib.rs`. Duplication assumée :
trois workspaces séparés, pas de crate partagée dans la zone ; la
cohérence vient du générateur, pas d'une copie manuelle.

```rust
pub enum McpProfile { YourCut, #[cfg(any(test, feature = "upstream-raw"))] UpstreamDev }
pub struct CommandPolicy { profile: McpProfile } // immuable après construction
impl CommandPolicy {
    pub fn yourcut() -> Self;                       // défaut partout
    pub fn check_raw(&self, id: &str, params: &Value) -> Result<(), PolicyError>;
    pub fn check_typed(&self, id: &str, params: &Value) -> Result<(), PolicyError>;
    pub fn tool_visible(&self, name: &str) -> bool; // list ET call
}
```

Règles de `check_*` (fail-closed, dans cet ordre) :

1. `id` exact, comparaison octet-à-octet avec la table. **Aucune**
   normalisation casse/séparateurs (les ids moteur sont sensibles à
   la casse ; plier crée des alias non audités), rejet si blanc,
   contrôle, ou trim différent.
2. Id absent de la table du niveau demandé → rejet, message générique
   sans énumérer la table (`command not allowed in YourCut profile`).
3. Paramètres : clés autorisées **par commande** dans la table ;
   clé inconnue → rejet (ne pas compter sur le moteur : Film/Sound
   ne rejettent pas les clés inconnues de `params`). Scan récursif :
   toute clé `path`/`*path`/`paths`/`folder`/`url`/`command`/`shell`/
   `force`/`overwrite`/`delete*`/`code`/`expression` imbriquée est
   rejetée sauf si la table l'autorise explicitement pour cette
   commande avec contrainte (root, type, plage). Un id autorisé avec
   un paramètre chemin libre = écriture fichier arbitraire : l'id
   seul ne suffit pas.
4. Récursion batch : `engine.batch` et les steps de
   `command_batch`/`batch` sont pré-validés **tous, avant la
   première exécution** (aujourd'hui Film/Sound exécutent au fil de
   l'eau : un step interdit en position 3 laisserait 1-2 appliqués).
   Batch imbriqué interdit. Références `$N` (Effect) interdites dans
   tout paramètre (la valeur n'existe qu'à l'exécution, donc non
   vérifiable avant — même raisonnement que `confine.rs` pour les
   chemins). Plafond de steps : 1000 partout (aligné Sound, ne casse
   aucun usage connu).
5. Familles toujours interdites en brut, même si la table les
   contenait par erreur (défense en profondeur, test dédié) :
   `script.*`, `scriptui.*`, `ui.*`, `prefs.*`, `*.install*`,
   `library.*`, `file.executeFile`, `help.*`, tout id contenant
   `plugin`/`shortcut`/`download`/`upload`/`publish` en segment.

Source de vérité : la table est **générée** depuis le catalogue
YourCut (hors zone : `yourcut/core/catalog.py` et la sémantique
`policy.raw_command_run=false` déjà en place côté YourCut, cf.
`docs/audit-securite-final.md`), par un script hors zone, sortie
versionnée avec en-tête `généré, ne pas éditer, hash catalogue …`.
CI : régénérer et exiger diff vide. Jamais de lecture de politique
depuis env/flag/args/fichier writable par l'utilisateur : sinon
l'IA locale qui lance le binaire rouvre tout.

Feature `upstream-raw` : déclarée dans chaque `Cargo.toml`
automation, **jamais activée** par le packaging livré ; vérification
release : le binaire livré ne contient pas le profil permissif
(test d'acceptation §6.4). Si le packaging ne peut pas le prouver,
supprimer la feature et ne garder que `cfg(test)`.

## 4. Changements exacts par app

### 4.1 FilmCraft (`server.rs`, `long_job.rs`, `lib.rs`, `Cargo.toml`)

1. `FilmcraftMcp` gagne `policy: CommandPolicy` ; `headless`/`bridge`/
   `live` (213-222) posent `CommandPolicy::yourcut()` — signatures
   inchangées, appelants CLI sûrs par défaut. Ajouter
   `with_policy(...)` uniquement `cfg(any(test, feature="upstream-raw"))`.
2. Scinder l'exécution : `run_on` (270-286) devient privé-interne
   (ids codés en dur : `project.inspect`, `sequence.inspect`,
   `playhead.set` de restauration render, `jobs.list/cancel`) ;
   nouveau `run_caller(id, params)` = `policy.check_raw` puis
   `run_on`. `pub run` (264-267) passe par `run_caller` (c'est une
   API externe : la traiter comme appelant, pas comme interne).
   Outils typés (`command_list`→`command.list`, inspections,
   `media_import`) : `policy.check_typed` avant `run_on`, ou retrait
   pour `media_import` en profil YourCut (§2).
3. `command_run` (371-373) et `command_batch` (380-…) : pré-valider
   tous les steps via `check_raw`, plafond 1000, puis exécuter.
4. `call_tool` (697-716) : gate **avant** la branche long-job
   (705-713) — `check_raw(id, params)` ou rejet ; sinon
   `file.exportMedia wait:true` contourne. `long_job::run_long`
   n'a alors rien à changer (ses `jobs.*` sont internes).
5. `tools/list` : surcharger `list_tools` dans le `ServerHandler`
   pour filtrer `command_run`, `command_batch`, `ui_control`,
   `ui_click/drag/key/type`, `media_import` en profil YourCut
   (vérifier d'abord si rmcp 3.5 expose un retrait de route sur
   `ToolRouter` ; sinon filtre en `list_tools`). Et rejet dans
   `call_tool` pour ces noms **avant** le routeur : listé ou non,
   l'appel échoue. Les deux, pas l'un ou l'autre.
6. `INSTRUCTIONS` (677) : variante YourCut sans mention
   `command_run`/`command_batch`/`ui_*` mutants.
7. `ui()`/`app()` : `ui_inspect`/`ui_elements`/`ui_screenshot`
   (lecture) peuvent rester ; tout le reste rejeté par le gate
   d'outil (point 5), pas seulement caché.

### 4.2 EffectCraft (`tools.rs`, `backend.rs`, `server.rs`, `agents.rs`, `lib.rs`, `Cargo.toml`)

1. `Backend` gagne `policy: CommandPolicy` (défaut YourCut dans
   `headless`/`window`/`bridge`/`live`, `backend.rs:97-120`).
   `agents::live` (`agents.rs:165-222`) propage la politique aux
   backends fenêtre et headless construits dans les closures —
   sinon le routage live retombe sur un backend permissif.
2. `tools::available(bridge)` → `available(bridge, &policy)` :
   filtre `execute_command`, `command_run`, `batch`,
   `command_batch`, `run_script`, `control`, `ui_click/drag/key/
   type/set`, `script_ui` (+ outils fichiers §2) en profil YourCut.
   `server.rs:171-179` utilise déjà `available` pour list **et**
   call : le filtrage y est automatiquement cohérent.
3. Défense en profondeur dans `tools::run` (110-124) : même contrôle
   `policy.tool_visible(name)` avant dispatch — `tools::run` est
   pub et partagé avec les sous-commandes CLI one-shot (doc
   `lib.rs:10-11`) ; le gate MCP seul laisserait la CLI ouverte.
   Étendre `UNCONFINED_ONLY` (108) en liste profil YourCut
   inconditionnelle (le confinement ne doit plus être la condition).
4. `Backend::exec` (188-203) : `check_typed` en tête, avant
   confinement et `refuse_missing_footage` ; `execute_command`
   (218-222) et `batch_tool` (590-597) passent par `check_raw`
   (pré-validation de tous les steps, `$N` interdits, batch
   imbriqué interdit) avant `exec("engine.batch", …)`.
   Les lookups internes continuent via `run` privé (205-215).
5. `Backend::control` (230-239) : en profil YourCut, n'autoriser
   que les méthodes lecture (`ui.inspect`, `ui.elements`,
   `ui.screenshot` inline, `agent.folders`) ; toute autre méthode
   rejetée — ferme `control` même appelé hors catalogue.
6. Long job : rien à changer si les points 3-4 sont faits
   (`long_job.rs:84` repasse par `guarded`→`tools::run`) ; ajouter
   quand même le test §6 qui le prouve.
7. Instructions `server.rs:16` : variante YourCut.

### 4.3 SoundCraft (`mcp.rs`, `lib.rs`, `agents.rs`, `Cargo.toml`)

1. `SoundcraftTools` gagne `policy` ; `Server::new` (353-359) pose
   YourCut par défaut, signature inchangée ; `with_policy` cfg(test/
   feature) seulement. `agents::live` : la politique vit dans le
   serveur MCP, pas dans les backends routés — vérifier qu'aucun
   chemin ne reconstruit un `Server` sans elle.
2. `tool_definitions()` → garder le nom mais renvoyer le profil
   YourCut ; ajouter `tool_definitions_for(&policy)` pour les
   tests amont. `list()` (330-332) utilise la version profil.
   Filtrés en YourCut : `execute`, `batch`, `ui_set`,
   `menu_invoke`, `click`, `drag`, `key` (+ fichiers §2).
3. `call_tool` (249-322) : gate d'outil en tête (rejet même si le
   client appelle un outil non listé), `exec` (242-247) scindé en
   `exec_typed` (check_typed) / chemin brut `check_raw` pour
   `execute`/`batch` avec pré-validation complète des calls avant
   exécution (aujourd'hui 257-285 exécute au fil de l'eau).
4. `Headless::answer` (`lib.rs:76-97`) : `engine.execute`/`command`
   libres restent une porte si un autre appelant que le MCP branche
   ce backend (CLI, canal de contrôle). Dans la zone : ajouter la
   politique à `Headless` (défaut YourCut dans `Headless::new`,
   63-65) et `check_raw` sur l'id avant `engine.execute` (80-90),
   `engine.commands`/`session.inspect` en typed. `Remote` ne peut
   pas gater côté serveur fenêtre (hors zone, §8) : le gate MCP
   (points 2-3) est alors la seule barrière, à documenter comme tel.
5. `INSTRUCTIONS` (`mcp.rs:20-24`) : variante YourCut sans
   `execute`/`batch`.

## 5. Ne pas casser les tests : migration

Principe : les tests amont qui exercent le brut passent explicitement
en profil `UpstreamDev` via un helper de test ; les tests de
comportement typé/lecture restent en profil par défaut. Aucun test
supprimé ni `#[ignore]` (règle Craft AGENTS.md §31) : on change le
profil de construction, pas les assertions.

| Fichier | Ce qui casse en défaut YourCut | Migration |
|---|---|---|
| `filmcraft/.../server/tests.rs` | `Client::start` + `tools_are_titled_and_annotated` (exige `command_run`/`command_batch` listés), `strict_arguments_and_parse_errors` (`command_run playhead.set`, batch), `export_progress_and_cancel` (`command_run file.exportMedia`, `jobs.list`), `headless_commands_and_render`/`rendering_at_a_time…` (`m.run(...)` ids libres) | helper `Client::start_upstream` / `FilmcraftMcp::headless(...).with_policy(upstream)` cfg(test) pour ces tests ; ajouter le pendant YourCut (§6) |
| `effectcraft/.../src/tests.rs` | `server()` helper + quasi tout : `execute_command comp.new/layer.*`, `initialize_and_list_tools` (exige `execute_command`/`run_script` listés), `headless_workflow`, `protocol_errors` | `server()` devient upstream en cfg(test) (un seul endroit, l.9-11) ; nouveau `server_yourcut()` pour les tests §6. Les tests d'intégration `tests/it/*` (harness MCP) : même bascule dans `harness.rs` |
| `effectcraft/.../agents_tests.rs`, `confine` tests | confinement suppose `command_run` disponible confiné | inchangés si profil upstream ; ajouter cas YourCut+confiné (les deux gates se cumulent, aucun ne remplace l'autre) |
| `soundcraft/.../mcp.rs` tests inline | `listed_tools_have_titles…` (égalité `tools.len() == tool_definitions().len()`, annotations execute/batch), `tools_list_advertises_optional_bounce_mix_options` | `reply()` helper en upstream pour ces tests ; pendant YourCut sur la liste filtrée |
| `soundcraft/tests/it/{agent_tasks,agents,automation_roots}.rs` | tâches agent via `execute` probable | bascule helper upstream ; `automation_roots` doit aussi passer en YourCut (roots ≠ allowlist, les deux) |
| `soundcraft/.../lib.rs` tests | `headless_executes_and_inspects` (`engine.execute track.new` direct) | si gate ajouté à `Headless` (§4.3.4) : constructeur de test upstream, ou `track.new` dans la table typed de test — préférer le constructeur, la table livrée ne doit pas grossir pour les tests |

Vérification par crate (commandes Craft habituelles, à lancer par
l'implémenteur, pas ici) : `cargo test -p filmcraft-automation`,
`-p effectcraft-automation`, `-p soundcraft-automation`, plus
clippy/fmt des crates touchées. Un test qui échoue parce qu'il
supposait le brut en profil par défaut est un signal, pas un bruit :
le migrer en upstream explicite, jamais élargir la table livrée.

## 6. Tests d'acceptation à ajouter (preuve de fermeture)

Par app, en profil par défaut (aucun opt-in) :

1. `tools/list` ne contient aucun outil brut/any-method/script/UI
   mutant (§2) ; les instructions ne les mentionnent pas.
2. `tools/call` direct sur chaque nom retiré (y compris alias :
   `execute_command` **et** `command_run` Effect ; `execute` Sound)
   → erreur, et **aucun effet** (état document inchangé, pas de
   fichier créé).
3. Batch mixte `[autorisé, interdit, autorisé]` → rejet total,
   zéro step appliqué (pré-validation). Batch imbriqué, `$N`,
   id avec casse différente, id avec espaces, paramètre `path`
   imbriqué dans un id autorisé → rejet.
4. Long job : `command_run file.exportMedia wait:true` (Film) et
   `renderQueue.render` (Effect) rejetés avant tout démarrage de
   job/fichier partiel.
5. Outils typés lecture toujours fonctionnels (list/inspect/
   render_preview sans path) ; outil typé fichier avec chemin
   absolu libre rejeté ou confiné selon §2.
6. Binaire livré : lancer chaque CLI `mcp` compilée en release
   (sans feature) et rejouer 1-2 en vrai stdio ; vérifier aussi
   `--bridge`/live fenêtre et headless (les trois routages).
7. Table générée : test unitaire policy (familles §3.5 interdites
   même si table corrompue — construire une table de test avec
   `script.run` et prouver le rejet).

## 7. Passe critic-loop (adversariale)

- **« Cacher l'outil suffit »** — non : un client peut appeler un
  nom non listé. D'où list+call+dispatch central, trois couches.
- **Alias oublié** — Effect a deux noms pour la même fn, Sound un
  nom différent, Film un batch et un any-method. La liste §1 est la
  checklist ; tout nouveau `ToolDef`/`#[tool]` doit passer par
  `tool_visible` par défaut (fail-closed : inconnu = invisible en
  YourCut, pas l'inverse).
- **Gate contourné par le long job / le routage live / le bridge** —
  traités §4.1.4, §4.2.1/6, §4.3.1. Le routage qui reconstruit un
  backend sans politique est le bug le plus probable : test 6.6 sur
  les trois routages, pas seulement headless.
- **Allowlist d'ids sans paramètres** — un id bénin + `path`/
  `overwrite` = écriture arbitraire. D'où clés par commande + scan
  récursif (§3.3). Reste un risque résiduel : paramètre sémantique
  dangereux non nommé `path` (ex. nom de preset, expression) —
  la table doit être relue commande par commande, pas générée
  aveuglément depuis les noms.
- **Politique modifiable par l'attaquant** — env/flag/fichier
  rejetés (§0, §3). Feature permissive : si elle peut être activée
  par le packaging par erreur, la supprimer (§3).
- **Batch partiel** — pré-validation totale (§3.4) ; sans elle,
  l'attaquant met l'interdit en dernier.
- **Confinement confondu avec allowlist** — les roots bornent les
  fichiers, pas les commandes (suppression dans les roots, prefs,
  scripts si non confiné). Les deux gates se cumulent.
- **« Chez l'utilisateur, sur son appareil »** — le scénario réel :
  une IA locale (ou un prompt injecté dans une autre IA) lance
  `filmcraft-cli mcp` livré et envoie `command_run file.*`. Après
  ce plan : outil absent, appel rejeté, aucun effet. Ce qui reste
  ouvert est hors zone (§8) et doit être dit, pas masqué.

## 8. Hors zone : ce que ce plan ne ferme pas seul

À traiter par les zones concernées avant release publique (cf.
`docs/audit-securite-final.md` P0-1) ; sans elles, la fermeture MCP
est contournable par les autres portes du même binaire :

1. Sous-commandes CLI `mcp`/`exec`/`run`/`--bridge` des apps
   (`craft/*/apps/*-cli/`) : décider retrait ou même profil YourCut
   par défaut ; `tools::run` partagé (§4.2.3) couvre une partie.
2. Canal de contrôle des fenêtres GUI (`--control`, agents channel) :
   le gate doit aussi exister côté app qui exécute
   (`engine.execute` reçu), sinon un client direct au socket
   loopback avec token contourne le MCP gaté. Effect a déjà
   `Confinement::gate()` (`confine.rs` ~240) comme point d'accroche ;
   Film/Sound : équivalent à créer hors zone.
3. API publiques des crates automation (`BridgeClient::execute`,
   `Backend::exec/control`, `Backend::call` Sound) : utilisables par
   tout code Rust lié ; réduire la visibilité ou gater comme §4.
4. Générateur de table depuis le catalogue YourCut + CI diff (§3),
   et preuve packaging sans feature `upstream-raw` (§6.6).
5. `command_list`/`list_commands` continuent d'énumérer toutes les
   commandes moteur : fuite d'information mineure, mais incohérente
   avec le profil — filtrer la liste sur la table typed+raw, ou
   assumer et documenter.

## 9. Ordre d'implémentation recommandé

1. `policy.rs` + table minimale (typed lecture seule, raw vide) +
   tests unitaires, par crate. 2. Gates centraux (§4) + filtrage
   list/call. 3. Migration tests (§5) en upstream explicite.
4. Tests d'acceptation (§6) en profil par défaut. 5. Générateur
   catalogue + CI. 6. Portes hors zone (§8). 7. Preuve sur binaires
   release (§6.6) avant toute déclaration « P0 fermé ».

Non vérifié ici : comportement des binaires compilés, API exacte de
retrait de route rmcp 3.5, contenu réel du catalogue YourCut (hors
zone), portes CLI/GUI (§8). Ce document est un plan, pas une preuve
de fermeture.

## 10. Implémentation P1 (2026-12-21) — gate opt-in local

Décision appliquée (remplace le « profil compilé sans flag/env » du §0/§3
pour ce lot) : les outils bruts et équivalents sont **désactivés par
défaut** dans les trois MCP Craft, retirés de `tools/list` **et**
rejetés à `tools/call`, sauf opt-in explicite **local** du propriétaire
qui lance le serveur : `YOURCUT_CRAFT_RAW_COMMANDS=1` (valeur exacte
`1`, lue à la construction du serveur/backend) ou
`with_raw_commands(true)` pour le processus embarquant/tests. Un client
MCP ne peut ni poser la variable ni appeler le builder.

| App | Outils gatés | Gate |
|---|---|---|
| FilmCraft | `command_run`, `command_batch`, `ui_click/drag/key/type`, `ui_control` | routes retirées du `ToolRouter` + rejet dans `call_tool` avant la branche long-export |
| EffectCraft | `execute_command`, `command_run`, `batch`, `command_batch`, `run_script`, `control`, `script_ui`, `ui_click/drag/key/type/set` | `tools::available(bridge, raw)` (list+call) + rejet dans `tools::run` (couvre CLI one-shot et long job via `guarded`) |
| SoundCraft | `execute`, `batch`, `ui_set`, `menu_invoke`, `click`, `drag`, `key` | filtre `list()` + rejet en tête de `call_tool` |

Instructions MCP : variante lecture seule sans opt-in (ne promet ni
`command_run` ni pilotage fenêtre). Outils typés d'inspection/rendu
inchangés.

Jamais via Quantum : le MCP Quantum unique n'expose que l'allowlist
sémantique `yourcut.*` (approbation du plan exact) ; `yourcut/mcp/
guard.py` refuse `command_run`/`command_batch` et alias en défense en
profondeur, et ni le packaging ni le relais ne posent
`YOURCUT_CRAFT_RAW_COMMANDS` (à vérifier à chaque release :
`grep -r YOURCUT_CRAFT_RAW_COMMANDS packaging/ scripts/` doit rester
vide hors tests/docs).

Limites connues (reste, §8 toujours valable) : l'opt-in env peut être
posé par tout processus local qui lance le binaire — c'est un choix
propriétaire local documenté, pas une frontière contre une IA locale
ayant déjà l'exécution de code ; les outils typés mutants
(`set_property`, `media_import`, `save_project`, `bounce_mix`…)
restent disponibles sans approbation YourCut ; les API bibliothèque
(`FilmcraftMcp::run`, `Backend::exec/control`, canal de contrôle GUI)
ne sont pas gatées par ce lot ; les tests CLI EffectCraft qui exercent
le brut en sous-processus doivent poser l'opt-in dans leur harnais
(fichier en cours de modification par une autre équipe au 2026-12-21,
non touché ici).
