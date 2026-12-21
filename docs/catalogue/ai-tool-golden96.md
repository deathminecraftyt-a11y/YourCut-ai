# Golden 96 `ai_tool_calls` — prototype dry-run

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/ai_tool_golden96/`
+ ce fichier. **Aucun JSON source modifié, aucun commit, aucun outil
enregistré, étape 2 non appliquée.** Sources lues :
`plan-ai-tool-96.md` (mapping §3, schéma §2.1),
`plan-corrections-qa-ai-tool-96.md` (F3/F4/F6/F8),
`plan-corrections-qa-qa-ai.md` (G3/G4/G6/G7) et les rapports
`docs/catalogue/agents/agent-*.json` en lecture seule.

> **Régénération 2026-12-21 (golden périmé corrigé)** : le corpus commité
> a bougé depuis le plan — id 2 devenu canonique
> (`yourcut.project_get`), ids 73/528/771/772/773 annotés non canoniques.
> Sélection actuelle = **100 entrées, 146 appels, 93 noms distincts, 11
> alias_incomplet**, catégories 30/11/23/34/2, empreintes
> `96=5c0ce3ea…31014`, `1320=a4d2db66…43716f`. Les chiffres « 96 »
> ci-dessous décrivent l'état initial ; le nom du module est conservé.

## Ce qui est livré

| Fichier | Rôle |
|---|---|
| `yourcut/catalogue/ai_tool_golden96/golden.py` | Table nominative `SPEC` (transcription des tables §3 corrigées, source unique G6), génération dry-run, validation |
| `yourcut/catalogue/ai_tool_golden96/golden96.json` | Golden généré : 96 entrées nominatives |
| `yourcut/catalogue/ai_tool_golden96/test_ai_tool_golden96.py` | Tests de la zone (11 tests) |
| `yourcut/catalogue/ai_tool_golden96/__init__.py`, `__main__.py` | Exports et CLI |

Chaque entrée du golden porte : `id`, `source_file`, `ai_tool_raw`
**verbatim**, `ai_tool` (premier appel expansé, compatibilité),
`ai_tools` (tous les appels, ordre du raw), `ai_tool_category`
(`composite|slash|parametre|annotation|numerique`), `ai_tool_calls`
(appels structurés proposés) et `alias_incomplet` (`null`, ou nature
du blocage + question humaine exacte pour les 11 lignes bloquées à
l'étape 2).

Chaque appel porte tous les champs du schéma F3+G3, défauts inclus
(G3d) : `name`, `params`, `param_names`, `required_params`,
`free_params`, `interpreted_params`, `residual`, `outputs`, `note`,
`relation`. Inclusions validées : `interpreted_params ⊆ clés de
params`, `required_params ∪ free_params ⊆ param_names`, disjonction
des deux qualificateurs.

## Règles appliquées (corrections incluses)

- **Sélection (G7)** : regex syntaxique du plan §1
  (`^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$`) appliquée aux
  valeurs avant migration — pas une liste d'ids figée. Le générateur
  échoue si la sélection ne correspond pas exactement à la table.
- **Empreintes corpus (F8/G7)** : SHA-256 de
  `json.dumps([[id, ai_tool], …] trié par id, separators=(",", ":"),
  ensure_ascii=False).encode("utf-8")`, ids entiers, sans saut de
  ligne final. Reproduites à l'identique : 96 lignes =
  `243e8910284725fb06298dc71a495141cf4abe5c417f1f8935f6d64e5fb2c3e5`,
  1320 lignes =
  `5d3426d6697f90c13a3e8c989ac2e1ae9d2044262f8bab072f7890d7b0a7d68f`.
  Un écart fait échouer la génération (golden périmé, régénérer les
  tables) au lieu de produire un golden faux.
- **`kind` imposé registre (G3a)** : ids 1319/1320, `kind=plugin` /
  `kind=template` en `note` verbatim (« imposé registre : kind=…
  (étape 2) ») sur les deux appels expansés, jamais dans `params` ni
  `interpreted_params` ; le compte reste 35 paires explicites.
- **Qualificateurs (G3b)** : `required_params=["expires_at"]` id 1077,
  `free_params=["width","height"]` id 824 (2e appel, `render_create`),
  `[]` partout ailleurs (id 862 sans qualificateur).
- **Résidus et sorties (F3)** : 444 `residual="hue/sat"`, 445
  `residual="luma"`, 825 `outputs=["vfr/cfr"]` (une chaîne, pas un
  découpage inventé).
- **Interprétés (F3/F6)** : `interpreted_params` non vide exactement
  sur 13 lignes — 441, 442, 443, 444, 445, 448 (`sections`), 801, 802,
  804, 806, 808, 809 (`preset_id`), 827 (`format`) — ensemble comparé,
  pas compté (G6).
- **`alias_incomplet` (F4+G4)** : 11 lignes (28, 34, 107, 553, 820,
  821, 822, 823, 1023, 1077, 1312), chacune avec nature et question
  exacte ; id 34 = extension d'énumération **et** verbes hors liste,
  id 28 discriminant « selon présence d'id » marqué hypothèse, id 553
  deux discriminants (`phase` et `target_type`). L'étape 1 passe sans
  perte ; ces lignes restent bloquées à l'étape 2.
- **Aucune valeur inventée** : `params` garde les chaînes verbatim
  (`vbr1Pass`, `crf|cqp` id 856 avec `param_names=["crf"]`,
  `width`/`height` en chaînes), `param_names` sans valeur (id 108
  `auto_on_import`, pas de `true` inventé), notes verbatim accents et
  orthographe d'origine (`proposé` ids 18–24, `propose` ailleurs).

## Comptes validés (recomptés, pas repris)

96 entrées, **143 appels**, **90 noms distincts**, **11
`alias_incomplet`** ; catégories composite 31 / slash 11 / parametre
23 / annotation 29 / numerique 2 ; 35 paires `clé=valeur` explicites
(hors paramètres interprétés) ; 13 lignes interprétées. Tous les noms
d'appels matchent la regex syntaxique ; les 14 appels non plats sont
la bibliothèque dans les 96 (ids 705, 706, 708–712, 2 appels chacun).

## Dry-run

```bash
python3 -m yourcut.catalogue.ai_tool_golden96           # dry-run, rien écrit
python3 -m yourcut.catalogue.ai_tool_golden96 --write   # réécrit golden96.json (zone seule)
python3 -m unittest yourcut.catalogue.ai_tool_golden96.test_ai_tool_golden96
```

Le dry-run relit les rapports, revérifie empreintes et comptes, et
affiche le résumé JSON. À la passe étape 1 (porte B, G7), le script de
migration comparera sa sortie à ce golden id par id ; tout écart =
échec, sans classifieur de fragments (G3c). Toute modification du
golden exige la même relecture que les tables §3.

## Preuves d'exécution (2026-12-21)

- Génération : `python3 -m yourcut.catalogue.ai_tool_golden96 --write`
  → comptes 96/143/90/11, catégories 31/11/23/29/2, 35 paires
  explicites, 13 lignes interprétées, empreintes ci-dessus.
- Tests de la zone : voir le rapport de tâche (sortie unittest réelle).
- Aucun JSON source modifié : un test compare l'empreinte des 150
  fichiers `agent-*.json` avant/après génération ; le générateur ne
  fait que les lire.

## Non vérifié

- Aucune passe de migration exécutée ni simulée sur les rapports :
  ce golden est l'attendu dry-run, pas le résultat d'une écriture.
- Enrichissement des 1224 lignes canoniques (catégorie `canonique`,
  défauts G3d) : hors périmètre de ce prototype, à la passe.
- Rendu matrice `ai_tools` joints (F7/G6) et lot `build_matrix.py` :
  à la passe, pas ici.
- Étape 2 entière : absorptions registre, arbitrages P0-7/P1-9/P1-11,
  famille bibliothèque 705–725, résolution des 11 `alias_incomplet`,
  existence réelle des noms non branchés — rien n'est tranché ici.
- Relecture humaine du golden ligne par ligne contre les raws :
  faite par transcription des tables §3 + contrôles nominatifs
  scriptés ; la relecture du propriétaire reste la porte A (G7).
