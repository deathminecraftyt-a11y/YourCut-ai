# P0 — Deux chemins MCP, garanties différentes : la CLI Craft contourne l'approbation

Date : 2026-12-21. Audit lecture seule hors zone exclusive
(`docs/catalogue/p0-deux-chemins-mcp.md` + `yourcut/catalogue/p0_mcp/`).
Aucun code `craft/` ni `yourcut/mcp/` touché, aucun commit.
Complète `docs/securite-command-run.md` (fermeture du brut *dans* les MCP
Craft, §10 implémenté en opt-in) et son §8 « portes hors zone » : ce
document tranche ces portes. Politique cible exécutable :
`yourcut/catalogue/p0_mcp/policy.py` (logique pure, oracle de test,
24 tests verts — §7).

## 0. Verdict

YourCut promet, côté MCP unique, une garantie forte : scope
`quantum:yourcut:*`, outils sémantiques typés `yourcut.*` traduits par
allowlist fermée, **approbation humaine du plan exact** (hash, usage
unique, approbateur ≠ acteur) avant toute écriture, approbation renforcée
pour import/rendu/voix/export. Mais le même produit livre, sur le PATH de
l'utilisateur, trois CLI Craft (`yourcut-montage-cli`, `yourcut-effets-cli`,
`yourcut-audio-cli`) dont les sous-commandes `exec`/`run`/`script`/`mcp`
exécutent des commandes moteur libres **sans scope, sans plan, sans
approbation, sans allowlist sémantique**. Toute IA locale ayant un shell
(ou un prompt injecté dans une telle IA) contourne donc intégralement la
garantie MCP en lançant le binaire livré. Tant que ces portes existent en
l'état, la phrase « toute écriture IA exige l'approbation du plan exact »
est fausse pour le produit livré ; elle n'est vraie que pour le seul
canal MCP unique.

Fermeture = **unification** (une seule surface IA publique), **restriction**
(profil compilé dans les binaires livrés : allowlist, jamais de brut, pas
d'opt-in posable par le lanceur) et **isolation packaging** en défense en
profondeur seulement (CLI hors PATH/helper privé) — jamais comme frontière
à elle seule (§4).

## 1. Les deux chemins, preuves

### 1.1 Chemin A — MCP unique YourCut (garantie forte)

| Garantie | Preuve |
|---|---|
| Outils typés `yourcut.*` seulement, brut refusé en défense en profondeur (alias, casse, clés imbriquées) | `yourcut/mcp/guard.py:1-40` |
| Scope ≠ approbation ; `quantum:full` ne vaut jamais approbation | `yourcut/mcp/scopes.py:1-24` |
| Écriture = plan exact approuvé hors MCP (hash, 10 min, usage unique, approbateur ≠ acteur, aucun outil MCP n'approuve) | `yourcut/mcp/README.md:26-48`, `yourcut/mcp/approve.py:1-24` |
| Traduction vers Craft par allowlist sémantique (32 outils, accès/approbation par commande, écriture sans approbation impossible à déclarer) | `yourcut/core/semantic.toml`, `yourcut/core/semantic.py:255-304,437-441` |
| Adaptateur : revalidation à l'exécution, argv sans shell, stdin fermé, jamais `mcp`/`script`/`--bridge`, confinement racines, env expurgé, timeout dur | `yourcut/mcp/craft_adapter.py:8-44` |
| Guide IA : `command_run` et équivalents interdits absolus, contournement par un autre serveur/script interdit | `docs/guide-ia/06-yourcut-montage.md:93-115` |

### 1.2 Chemin B — MCP internes + CLI Craft livrées (garantie faible à nulle)

MCP internes : le brut (`command_run`/`execute_command`/`execute`/`batch`/
`run_script`/`ui_*`/`control`…) est désormais **désactivé par défaut**,
retiré de `tools/list` et rejeté à `tools/call`, sauf opt-in local
`YOURCUT_CRAFT_RAW_COMMANDS=1` (`docs/securite-command-run.md` §10).
Restent ouverts, de l'aveu même du §10 : les **outils typés mutants**
(`set_property`, `media_import`, `save_project`, `bounce_mix`…) sans
approbation YourCut, les API bibliothèque, le canal de contrôle GUI — et
l'opt-in est posable par tout processus local qui lance le binaire.

CLI livrées : aucun gate équivalent. `exec <id libre>` appelle directement
le backend, hors du gate MCP :

| Porte | Preuve | Effet |
|---|---|---|
| Film `exec <id> [params]` | `craft/filmcraft/apps/filmcraft-cli/src/main.rs:421,485-494` (`b.exec(id, params)`) | commande moteur libre + `--save` |
| Film `run <script.jsonl\|->` | `main.rs:422,508-538` | lot de commandes libres, stdin accepté |
| Film `mcp [--bridge\|--headless\|--project]` | `main.rs:427,672-706` | MCP interne ; headless/projet sans interrupteur agents |
| Effect `exec <id> [--params json]` | `craft/effectcraft/apps/effectcraft-cli/src/main.rs:746-760` (`b.exec(&id, params)`) | idem |
| Effect `run <id> [<json>]… [--commands FILE\|-]` | `main.rs:761-830` | lot libre, fichier/stdin |
| Effect `script` | `main.rs:588,744` | script moteur |
| Effect `mcp` | `main.rs:892-915` | MCP interne ; `--headless`/projet sans interrupteur |
| Sound `run --cmd '<id>=<json>'` (répétable) | `craft/soundcraft/apps/soundcraft-cli/src/args.rs:53,135-145` | commandes libres en ordre + save/bounce |
| Sound `script <fichier>`, `mcp` | `args.rs:54,58,149-160` | idem |
| Packaging : les 3 CLI sont des binaires produit nommés, installés (tarball, Flatpak `/app/bin`, DMG, MSI) | `packaging/identity.json:34,42,50` ; `packaging/flatpak/…yml:30-34` ; `scripts/stage-linux-tarball.sh:193,256` | découvrables sur le PATH, documentées « CLI headless » |

L'interrupteur « Settings › AI agents » ne ferme que le routage vers la
fenêtre ouverte (`live`) ; les modes headless/projet et `exec`/`run`/
`script` n'en dépendent pas. Il ne vaut de toute façon pas approbation :
c'est un consentement global et permanent, pas un oui sur un plan exact.

### 1.3 Pourquoi l'adaptateur ne suffit pas

L'adaptateur YourCut utilise lui-même `exec`/`run` comme transport
(`craft_adapter.py:20-24`) : on ne peut donc pas simplement supprimer ces
sous-commandes sans casser le chemin A. Mais l'adaptateur est un
*transport interne* ; rien n'empêche aujourd'hui un autre processus
d'appeler le même transport sans passer par l'allowlist, le confinement
ni l'approbation. La frontière doit donc vivre **dans le binaire livré**
(profil compilé) ou dans son **absence du produit public** (helper privé
+ profil compilé), pas dans la politesse du client.

## 2. Modèle de menace honnête (ce qui peut être promis)

| Acteur | Garantie tenable |
|---|---|
| IA confinée au MCP unique (Quantum MCP distant, client MCP sans shell) | **Forte** : scope + allowlist + plan exact, si seul `yourcut.*` est exposé. C'est la garantie à annoncer. |
| IA locale avec shell, même utilisateur OS | **Aucune garantie d'approbation absolue** : elle peut éditer les fichiers projet directement. Objectif réaliste : ne pas lui offrir de porte *produit* plus puissante que le MCP (pas de brut livré), journaliser, détecter la divergence (`bundle_diverged`), et ne jamais annoncer la garantie forte pour ce cas. |
| Humain utilisant sa CLI | Usage légitime à préserver en forme typée ; l'humain n'a pas à s'approuver lui-même. La restriction vise le brut et le pilotage IA, pas l'usage humain direct. |
| Prompt injecté (sous-titre, média, page) dans une IA locale | Même cible que l'IA locale : le brut livré transforme une injection en écriture moteur arbitraire ; sans brut livré, il reste le shell de l'IA hôte, hors produit. |

Conséquence rédactionnelle : toute doc/guide qui affirme l'approbation
universelle doit la borner au canal MCP unique tant que §5 n'est pas
livré et prouvé sur binaires.

## 3. Politique cible (figée dans `policy.py`)

1. **Une seule surface IA publique** : `yourcut.*` via le MCP unique.
   Lecture = scope lecture ; écriture = scope écriture **et** plan exact
   approuvé (hash canonique : projet, révision de base, état de base,
   opérations normalisées, commandes moteur résolues côté serveur ;
   résumé IA hors hash et étiqueté) ; renforcée = approbation distincte
   nommée en plus ; approbateur ≠ acteur ; expiration 10 min ; usage
   unique ; révision déplacée = refus, jamais d'écriture partielle.
2. **Brut interdit dans tout binaire livré**, sur toute surface
   (`command_run`/`execute_command`/`execute`/`batch`, `exec`/`run` à id
   libre, `script`/`run_script`, `ui_*`/`control` any-method, `prefs.*`,
   shell) — quels que soient scope, plan approuvé (son hash ne couvre pas
   des paramètres bruts), interrupteur agents ou variable d'environnement.
   Le brut ne survit qu'en build dev/test **non livré** (`cfg(test)` ou
   feature absente des artefacts, prouvée en CI).
3. **Surfaces Craft restantes** (MCP internes, CLI, canal GUI) : soit
   retirées du produit livré, soit restreintes au profil compilé —
   allowlist sémantique générée depuis `semantic.toml`/`rules.toml`
   (id **et** clés de paramètres par commande, scan récursif des clés
   brutes), écriture seulement si l'approbation du plan exact a eu lieu
   en amont, confinement racines cumulé (il borne où, pas quoi).
   Aucune politique ne vient d'un flag, d'une variable d'environnement ou
   d'un argument MCP : le lanceur les poserait lui-même. L'opt-in
   `YOURCUT_CRAFT_RAW_COMMANDS` du §10 doit donc disparaître des binaires
   livrés (ou n'exister qu'en build non livré) ; en attendant, le
   packaging ne le pose jamais (grep CI, §5.4).
4. **Adaptateur interne** : transport, pas API. Appelable par le seul
   code YourCut, revalidation allowlist + confinement + approbation amont
   à chaque exécution (déjà le cas, §1.1) ; jamais exposé comme outil.
5. **CLI humaine typée** : conservée (`inspect`, `probe`, `commands`
   filtré sur l'allowlist, rendus/exports typés). `commands`/`describe`
   ne doivent plus énumérer les commandes hors allowlist (fuite
   d'information + mode d'emploi du contournement).
6. **Fail-closed partout** : surface/action/acteur inconnus = refus ;
   nouvel outil Craft = invisible/refusé en profil livré par défaut ;
   batch pré-validé en entier avant toute exécution (pas de partiel).

## 4. Options écartées

- **Isolation packaging seule** (CLI renommée en helper privé hors PATH) :
  réduit la découvrabilité, ne crée aucune frontière contre un processus
  du même utilisateur qui connaît/cherche le chemin. Acceptable en défense
  en profondeur (§5.3), **rejetée comme correctif P0 unique** —
  `audit_shipped_manifest` la classe `warning`, pas `conforme`.
- **Opt-in env/flag comme frontière** : posable par le lanceur, donc par
  l'IA locale qu'on prétend borner. C'est le compromis §10 actuel ; il
  protège contre un client MCP distant, pas contre le contournement CLI.
- **Jeton d'approbation lu par la CLI dans un fichier 0600** : un processus
  du même utilisateur lit le fichier. Utile contre un client MCP confiné,
  illusoire contre un shell local ; ne pas le vendre comme frontière.
- **Cacher les outils de `tools/list`** : un client appelle un nom non
  listé. List + call + dispatch central, trois couches (déjà §10).
- **Documenter l'interdit dans le guide IA** : nécessaire, insuffisant ;
  un prompt injecté ne lit pas le guide. Le guide décrit, le binaire borne.

## 5. Plan exact de fermeture (zones propriétaires, ordre)

### 5.1 Restriction compilée — crates automation + CLI (zone `craft/`)
1. Profil YourCut par défaut, fail-closed, injecté à la construction dans
   les 3 crates automation (plan détaillé : `securite-command-run.md`
   §3-§4) : table générée depuis le catalogue sémantique, gate central
   unique par app couvrant MCP, long jobs, bridge, live et one-shot CLI.
2. CLI : `exec`/`run`/`script`/`mcp` des binaires livrés passent par le
   même gate (id + clés de paramètres allowlistés, batch pré-validé) ou
   sont retirés ; `script` et l'id libre disparaissent du livré.
   L'adaptateur continue de fonctionner : ses appels sont déjà
   allowlistés/confinés/approuvés en amont.
3. Outils typés mutants des MCP internes : même exigence que le chemin A
   (approbation plan exact amont) ou retrait du livré ; pas de troisième
   régime « typé donc libre ».
4. Canal de contrôle GUI : gate côté app qui exécute `engine.execute`,
   pas seulement côté client MCP ; token jamais hérité par l'adaptateur
   (déjà expurgé, §1.1).
5. Retirer `YOURCUT_CRAFT_RAW_COMMANDS` des builds livrés (dev/test
   uniquement) ; tests amont migrés en profil explicite non livré.

### 5.2 Unification — surface IA (zones `yourcut/mcp/`, guide)
6. Le MCP unique reste la seule surface annoncée aux IA ; aucun guide,
   README ou page de connexion ne présente `*-cli mcp`/`exec` comme voie
   IA. Vérifier `docs/guide-ia/`, `docs/connexion/`, README produit.
7. Toute capacité Craft utile aux IA passe par un outil `yourcut.*`
   typé ajouté à l'allowlist (avec son niveau d'approbation), jamais par
   réouverture d'une porte Craft.

### 5.3 Isolation packaging — défense en profondeur (zone `packaging/`)
8. CLI retirées du PATH public ou reléguées en helper privé invoqué par
   l'adaptateur (libexec/ressources d'app), noms non documentés comme API.
   Mettre à jour `identity.json`, Flatpak, tarball, DMG, MSI et leurs
   tests, qui exigent aujourd'hui les 3 `*-cli`.
9. Manifeste des binaires livrés + sous-commandes passé à
   `audit_shipped_manifest` en CI : `raw_cli_on_path`/`raw_cli_shipped`/
   `raw_opt_in_in_packaging` = échec ; `private_helper_residual` =
   avertissement assumé tant que 5.1 n'est pas prouvé.

### 5.4 Preuves avant de déclarer le P0 fermé
10. Sur **binaires release** (pas seulement tests unitaires) : `tools/list`
    des 3 MCP sans brut ni mutant libre ; appels bruts rejetés (alias,
    casse, batch avec interdit en dernier, long job) ; `exec`/`run`/
    `script` à id libre rejetés ou absents ; opt-in env sans effet ;
    `grep -r YOURCUT_CRAFT_RAW_COMMANDS packaging/ scripts/` vide hors
    tests/docs ; manifeste packaging conforme (§5.3.9).
11. Non-régression chemin A : boucle complète plan → approbation CLI →
    écriture via adaptateur sur les 3 moteurs, confinement et refus
    `bundle_diverged` inchangés.
12. Docs réalignées : garantie annoncée bornée au canal MCP unique (§2),
    guide IA sans voie Craft, notes de release sans « CLI headless »
    présentée comme surface IA.

## 6. Décisions à prendre (Nlox / coordinateur)

- CLI humaine : garder une CLI typée publique (inspect/probe/rendu) ou
  tout reléguer en helper privé ? La politique pure autorise la première
  pour l'humain, refuse son pilotage IA sans plan.
- MCP internes Craft : retrait complet du livré (plus simple, plus sûr)
  ou profil restreint conservé pour compatibilité amont ? Le retrait
  rend 5.1.3 sans objet.
- Calendrier : le P0 bloque toute annonce publique de la garantie
  d'approbation et le branchement `yourcut.*` dans le MCP Quantum unique
  (dernière étape déjà décidée) tant que 5.4 n'est pas prouvé.

## 7. Preuve locale de ce lot

```text
python3 -m unittest yourcut.catalogue.p0_mcp.test_policy -v
→ Ran 24 tests in 0.006s — OK
```

Couverture : surface IA unique, scope ≠ approbation, auto-approbation et
renforcée refusées, brut refusé sur les 11 surfaces non-GUI même avec
scope full + plan + interrupteur + opt-in, contournement CLI/MCP Craft
sans plan refusé (7 portes), adaptateur interne borné, fail-closed,
audit packaging (PATH P0, opt-in P0, helper privé warning, conforme vide).

Non vérifié ici (explicite) : comportement des binaires compilés,
existence réelle des gates §10 sur artefact release, canal GUI et API
bibliothèque (lecture seule, hors zone), packaging effectif des
installeurs. Ce document est un audit + plan, pas une preuve de fermeture.
