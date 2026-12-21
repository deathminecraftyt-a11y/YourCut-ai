# Prototype de mapping `ai_tool` composite → canonique + liste + params + note + raw

- **Statut** : prototype de logique pure, 2026-12-21. **Aucun JSON réel
  modifié, aucun commit, aucun outil MCP enregistré.** Les rapports
  `docs/catalogue/agents/*.json` n'ont été lus qu'en lecture seule pour
  mesurer la couverture (voir Preuves).
- **Zone** : `yourcut/catalogue/ai_tool_mapping/` (`mapping.py`,
  `fixtures_categories.py`, `test_ai_tool_mapping.py`, `__init__.py`) +
  ce document.

## Problème

Le champ `ai_tool` des 1320 fonctionnalités est du texte libre composite :
outil simple, sous-espace pointé (`yourcut.effects.noise.apply`), deux
outils enchaînés (`a + b`, `a / b`, `a; b`), suffixe développé
(`workspace_layout_get/set`), paramètre nu (`mode=fullscreen`) ou
parenthésé (`(kind=audio)`), note de statut (`(proposé)`, `(existant)`),
alias cité en parenthèse (`alias propose de yourcut.project_get`), texte
libre après l'outil (`color_update sections.hsl luma`). Toute matrice ou
registre qui consomme ce champ doit d'abord le décomposer sans rien perdre
ni rien deviner.

## API pure

`map_ai_tool(raw) -> AiToolMapping`, `map_many(values)`. Aucune E/S,
aucune exception sur entrée illisible, entrées jamais mutées, `params`
immuable (`MappingProxyType`), `to_dict()` sérialisable JSON.

| Champ | Contenu |
|---|---|
| `raw` | chaîne d'origine, inchangée (même si invalide) |
| `canonical` | premier outil cité hors parenthèses, sans préfixe `yourcut.` ; `None` si aucun — on ne devine pas |
| `tools` | liste ordonnée des outils cités en tête de segment, suffixes `get/set`/`list/install` développés, doublons retirés |
| `tool_refs` | par outil : `name`, ses `params`, sa `note`, son `raw_segment` (un paramètre du 2ᵉ outil d'un `+` reste rattaché à lui) |
| `params` | fusion des `clé=valeur` nus et parenthésés ; valeurs typées (`1920`→int, `true`→bool, `crf\|cqp` reste chaîne) ; conflit = avertissement `param_conflict`, première valeur gardée, détail dans `tool_refs` |
| `note` | tout le reste, mot pour mot : statut, précisions, segments sans outil, parenthèses non-paramètres |
| `mentioned_tools` | outils cités en parenthèse ou hors tête de segment (`alias propose de…`, `preset propose yourcut.format_preset`) : jamais promus dans `tools` |
| `category` / `categories` | catégorie principale + toutes celles qui s'appliquent |
| `ok` / `issues` | `ok=False` seulement si non-chaîne, vide ou aucun outil (`not_a_string`/`empty`/`no_tool_found`) ; le reste est avertissement (`non_flat_name`, `param_conflict`, `unbalanced_parentheses`) |

Règles de découpe : séparateurs ` + `, ` / `, `;` **hors parenthèses**
seulement — un `+` collé (`sections.hsl+hsl_show_mask`) ou parenthésé
(`part peau + teinte moyenne`) ne découpe pas. Un segment sans outil en
tête part entièrement en note. Un nom pointé est gardé tel quel avec
avertissement `non_flat_name` (sa canonisation relève du registre/alias,
pas d'ici). Le statut proposé/existant reste dans la note : ce prototype
ne l'interprète pas.

## Catégories et fixtures

`fixtures_categories.py` : 18 cas couvrant `simple`, `dotted`, `plus`,
`slash_list`, `slash_suffix`, `semicolon`, `with_params`, `with_note`
(formes relevées dans les rapports réels, plus cas invalides dans les
tests). Catégorie principale = séparateur composite d'abord, puis
suffixe, pointé, paramètres, note, simple.

## Preuves (exécutées le 2026-12-21)

- `python3 -m unittest yourcut.catalogue.ai_tool_mapping.test_ai_tool_mapping`
  → **13 tests, OK** (fixtures par catégorie, alias en parenthèse,
  params par outil, conflit, dédup, parenthèse non fermée, invalides
  sans exception avec `raw` préservé, outil non promu, immuabilité,
  `to_dict` JSON, `map_many`).
- Couverture lecture seule sur les 1320 valeurs réelles
  `docs/catalogue/agents/*.json` : **1320/1320 `ok`**, catégories
  `simple` 863, `dotted` 361, `with_note` 30, `slash_list` 27,
  `with_params` 23, `semicolon` 8, `plus` 4, `slash_suffix` 4 ;
  27 multi-outils, 30 avec params, 73 avec note, 9 avec outil mentionné ;
  seul code émis : `non_flat_name` ×368 (avertissement). Invariants
  vérifiés : `raw` identique à l'entrée, `canonical == tools[0]`.

## Limites assumées / non vérifié

- Le canonique est le **premier** outil cité : si un rapport met l'outil
  secondaire en premier, ce prototype ne peut pas le savoir.
- `get/set` développé par remplacement du dernier segment `_x` :
  correct pour les formes réelles relevées, à confirmer si une forme
  `foo_bar/baz_qux` apparaît.
- Aucune validation contre le registre des outils existants : un nom
  inventé ou renommé passe tel quel (rôle du prototype registre/alias).
- Non intégré à la matrice ni au serveur MCP ; aucun JSON régénéré.
