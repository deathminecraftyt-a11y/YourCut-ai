# Agent 4/15 vague 2 — CLI parité (2026-12-23)

Base : main `3564f4c`, CLI locale 83 outils. Zone exclusive respectée :
`yourcut/cli/main.py` + `yourcut/cli/tests/test_cli.py` seulement
(+ ce rapport). Aucun commit/push. SoundCraft/timeline/effets/registre
partagé non touchés. Matrice inchangée par ce lot (33/1320, aucun
outil ajouté).

## Corrigé (preuves par exécution)

### 1. Trois tests CLI rouges 83 != 77 → formule registre

`77` codé en dur remplacé par `72 + len(registry.BRANCHES_HORS_COEUR)`
aux 4 assertions des 3 tests (`test_catalog_72_groupes`,
`test_catalog_complet_72_plus_1_statuts` ×2,
`test_one_shot_call_registry_catalog`) : le compteur suit désormais le
registre, comme le test de parité structurel. Avant : 23 tests,
3 échecs `83 != 77`. Après : voir suite ci-dessous.
`yourcut --json catalog` → `83 entrees`.

### 2. BrokenPipeError quand la sortie est pipée vers `head`

Avant : `yourcut --json catalog | head -c 200` →
`Exception ignored … BrokenPipeError: [Errno 32] Broken pipe` sur
stderr. Après : `main()` est un wrapper autour de `_main()` qui
intercepte `BrokenPipeError`, flush explicite, redirige stdout vers
`/dev/null` (le flush de fin d'interpréteur ne réémet rien), code de
retour **141** (128 + SIGPIPE), aucun traceback. Vaut pour la console
`yourcut`, `python3 -m yourcut.cli`, les mains déléguées
(approve/stock) et les sessions.

Preuves :

- `tools list` lecture+écriture (232 952 octets) `| head -c 100` →
  statuts pipe `141 0`, stderr 0 octet.
- `catalog --json | head -c 100` → stderr 0 octet ; code 0 ou 141
  selon la course (19 630 octets tiennent dans le tampon du pipe,
  l'écriture peut finir avant la fermeture de `head`) — jamais de
  traceback dans les deux cas.
- `--help | head -c 10` et `stock --help | head -c 10` → silencieux.
- Test de non-régression `test_broken_pipe_code_141_sans_traceback`
  (unitaire déterministe stdout cassé + subprocess réel > tampon).

### 3. Schémas `music_analyze` / `asset_scene_list` : `anyOf` exposé (CLI)

Le handler exige exactement un de `file` ou `project_id`+`asset_id`,
le schéma du registre partagé annonce `required: []`. La couche CLI
(`CliSession.list_tools`, donc `tools list` et `tools show`) expose
maintenant la contrainte réelle, sans muter le spec du serveur
(deepcopy, et aucun `anyOf` inventé sur les autres outils — vérifié
sur `project_list`) :

```json
"anyOf": [
  {"required": ["file"],
   "not": {"anyOf": [{"required": ["project_id"]},
                     {"required": ["asset_id"]}]}},
  {"required": ["project_id", "asset_id"],
   "not": {"required": ["file"]}}]
```

Preuves : `tools show yourcut.music_analyze` et
`tools show yourcut.asset_scene_list` → `required= []` +
l'`anyOf` ci-dessus ; `call <outil> --args '{}'` → code 1,
`invalid_argument`, « exactement un de file ou project_id+asset_id
requis » (schéma et handler alignés). Test :
`test_schemas_source_exactement_une_anyof`.

**Signalé au propriétaire du registre partagé (non touché, zone
interdite)** : porter le même `anyOf` dans
`yourcut/mcp/registry_tools.py` (`_spec("music_analyze", …)` ~l.945,
`_spec("asset_scene_list", …)` ~l.1048 ; `_input()` ne sait pas
émettre d'`anyOf`, à étendre) pour que le MCP local et le MCP Quantum
annoncent la même contrainte. En attendant, la parité schéma
CLI/MCP diverge sur ces 2 outils — assumé et documenté dans le code,
la CLI dit le vrai. Quand le registre émettra l'`anyOf`, la couche
CLI le détecte (`"anyOf" in schema`) et n'ajoute rien : suppression
du shim possible alors.

### 4. `stock --help` : aide réelle déléguée

Avant : argparse interceptait `--help` avant le REMAINDER,
`stock --help` n'affichait que « stock_args — Sous-commande stock
(voir stock --help) » (circulaire). Après : délégation généralisée
(`_help_delegation`, ex-approve) vers `yourcut.stock.cli.main` :

- `stock --help` → `usage: yourcut-stock … {sources,search,import,credits,sfx}`
  avec descriptions, code 0 ; `stock -h` idem.
- `stock search --help` → aide search (`--kind …`), inchangé.
- `stock sources` → JSON sources, code 0 (pas de régression).
- `approve --help` → aide approve, inchangé (régression vérifiée).
- Test : `test_stock_help_delegue_aide_reelle`.

## Non corrigé — hors zone, signalé

### `project_list` racine vide → liste vide au lieu de `yourcut_not_linked`

Mesuré avant/après (inchangé par ce lot, code hors zone CLI) :

```
yourcut --root <dossier vide> --json call yourcut.project_list --args '{}'
→ code 1, {"error": {"code": "yourcut_not_linked",
   "message": "Aucun projet YourCut lié dans la racine locale."}}
```

La décision vit dans `yourcut/core/read_tools.py`
(`ReadTools._bundle_dirs` lève `yourcut_not_linked` si aucun bundle,
racine absente **ou** vide) — hors zone CLI. Je n'ai **pas**
intercepté dans la CLI : le même outil répondrait liste vide en CLI
et `yourcut_not_linked` en MCP/relais, ce qui casserait la parité
83 = 83 de la vague 1. À faire par le propriétaire core, en une fois
pour toutes les surfaces : distinguer racine existante sans bundle
(→ `{"projects": [], "total": 0, …}`) de racine absente (→
`yourcut_not_linked` conservé), et mettre à jour les tests qui
figent l'ancien comportement (`yourcut/core/tests/test_read_tools.py`
~l.273-277, `test_securite.py` ~l.737, `test_relay_daemon.py` ~l.59)
ainsi que le relais qui crée un bundle démo précisément parce que
`project_list` sans bundle répond `yourcut_not_linked`
(`yourcut/mcp/relay_daemon.py` ~l.130). Décision produit à confirmer :
« appareil lié, zéro projet » vs « pas lié » n'est pas qu'un détail
d'implémentation pour le MCP Quantum.

## Suite tests CLI ciblée (preuves)

```
python3 -m unittest yourcut.cli.tests.test_cli \
  yourcut.cli.tests.test_cli_e2e \
  yourcut.cli.tests.test_plan_persistant_cli
→ Ran 32 tests in 63.8s — OK
```

(dont 3 nouveaux tests vague 2 ; `test_cli` seul relancé après la
dernière retouche : 26 tests OK.) Note d'exécution : pendant la
vague, un autre agent a brièvement cassé l'import de
`yourcut/mcp/server.py` (`KeyError: 'blur_radius'`, hors zone) —
les suites e2e/plan ont échoué à ce moment-là puis sont repassées
vertes une fois son lot stabilisé ; aucun rapport avec ce lot CLI.

## Non vérifié

- MCP Quantum live (schémas `anyOf` côté serveur : voir signalement
  registre ; `project_list` live sur appareil non lié).
- `BrokenPipeError` sur stderr fermé (usage argparse pipé) : seul
  stdout est couvert, c'est le cas `| head` demandé.
- Appareil de Nlox.
