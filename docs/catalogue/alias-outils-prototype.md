# Prototype de la table d'alias des outils — résolution pure ancien → canonique

- **Statut** : prototype de logique pure, 2026-12-21, selon
  `plan-registre-outils.md` §7 et le prototype registre
  (`registre-outils-prototype.md`). **Aucun alias enregistré comme outil
  MCP, aucun commit, `server.py` non touché.** Les arbitrages §9 du plan
  restent en vigueur.
- **Zone** : `yourcut/catalogue/alias_outils/` (`resolution.py`,
  `fixtures_p0.py`, `test_alias_outils.py`, `__init__.py`) + ce document.

## Ce qui est implémenté

Chaque ligne : `ancien nom → outil canonique + arguments imposés`
(ex. `export.mp4 → render_create{container:mp4}`,
`qc_montage → qa_check{kind:edit}`, `jobs_set_priority → job_priority_set`).
Un ancien nom peut être non plat (`export.mp4`, `collab.comment_create`)
ou un mot seul (`checklist`) ; texte libre, slash et paramètres sont
refusés (`invalid_alias_name`), `ui_only` est réservé.

| Règle du plan §7 | Implémentation |
|---|---|
| Alias jamais outil MCP enregistré ; une IA ne voit que les canoniques | `mcp_tool_names(table)` = canoniques seuls ; `validate_mcp_exposure(exposés, table)` et le paramètre `mcp_exposed` du constructeur refusent un alias exposé (`alias_exposed_mcp`), un nom non canonique exposé (`mcp_tool_not_canonical`) et un doublon d'exposition (`duplicate_mcp_tool`) |
| Pas d'ombre | alias portant le nom d'un canonique = `alias_shadow`, résolution refusée des deux côtés |
| Cible canonique directe, jamais d'outil nouveau | cible absente du registre = `alias_target_unknown` ; cible alias = `alias_target_is_alias` (pas de chaîne, arguments imposés à fusionner dans la ligne) ; cycles de toute longueur et boucle sur soi = `alias_cycle` (DFS itératif) ; nom inconnu à la résolution = `unknown_tool`, ensemble canonique immuable |
| `alias_incomplet` bloque, on ne devine pas | ligne marquée incomplète (motif obligatoire, cible `None` admise si la cible même est ambiguë) = avertissement de table + refus de résolution, même si l'appel « précise » ; discriminant requis du canonique (`REQUIRED_DISCRIMINANTS` du prototype registre) ou argument requis déclaré par la ligne, absent après fusion = refus `alias_incomplet` ; valeur hors énumération = `invalid_discriminant` |
| Arguments imposés = identité de l'alias | fusion appel + imposés ; même clé, autre valeur = `forced_argument_conflict` (jamais d'écrasement silencieux, ex. `qc_montage` ne peut pas devenir `kind=loudness`) ; même valeur = OK |
| Table cohérente | doublon d'ancien nom après normalisation (casse/préfixe `yourcut.`) = `duplicate_alias` ; ligne illisible, clé inconnue/typo, argument imposé dupliqué ou mal formé, cible non-chaîne = `invalid_alias_entry` / `invalid_forced_arguments` ; canonique non plat = `invalid_canonical_name` |

API pure (aucune E/S, aucune exception sur entrée illisible, aucune
mutation des entrées — copies profondes) :
`AliasTable(entries, canonical_names, mcp_exposed=())` /
`build_alias_table(...)`, `table.resolve(name, arguments=None)` /
`resolve_alias(table, name, arguments)`, `mcp_tool_names(table)`,
`validate_mcp_exposure(exposed, table)`, `normalize_alias_name`.
Entrées acceptées : `AliasEntry`, dict `{alias, target, arguments,
required_arguments, incomplete_reason}` (alias de clés `ancien`/
`canonique`/`arguments_imposes`…), tuple `(ancien, canonique[,
arguments])`, mapping `{ancien: canonique | {target, arguments}}`.
Résultats : `AliasTable` (`ok`, `errors`/`warnings` =
`AliasIssue(code, message, alias, suggestion)`, `canonical_names`,
`alias_names`, `entries`), `ResolutionResult` (`ok`, `is_alias`,
`canonical_name`, `arguments`, `forced_arguments`, `codes` — `arguments`
n'est rempli que si `ok`, un échec ne rend jamais un appel utilisable par
accident ; succès par alias = avertissement `alias_resolved`, l'écart à
signaler dans la matrice), `ExposureResult`. Une erreur de table bloque
la résolution des alias qu'elle concerne ; les lignes saines de la même
table restent résolubles. Nom canonique résolu = identité.

## Fixtures des 8 P0

`fixtures_p0.py` : les alias sémantiques de
`registre_outils/fixtures_p0.py` écrits en lignes structurées (17 cas de
résolution), canoniques = 38 existants + noms acceptés des P0 +
`publish_list`. Deux lignes volontairement incomplètes :
`render_estimate` (P0.1, taille ou temps — cible ambiguë) et `checklist`
(P0.6, phase absente de l'origine). `captions_export`/`export_subtitles`
(P0.4) exigent `format` de l'appel (srt|vtt non devinable) ;
`qc_montage`/`compatibility_check`/`a11y_audit` (P0.2) imposent `kind`,
la `phase` de `qa_check` doit venir de l'appel. `job_eta_get` (P0.3)
résout vers `render_estimate_time` seul : le champ `eta_ms` déclaré de
`job_status` n'est pas une seconde cible d'alias.

## Critic-loop — sondes et limites assumées

Sondes adversariales exécutées avant livraison, failles corrigées avec
test de non-régression (`test_critic_loop_sondes`) : chaîne de 3 000
alias → `RecursionError` (DFS devenu itératif) ; clé dict typo
(`argumets`) faisant disparaître les arguments imposés en silence →
`invalid_alias_entry` ; argument imposé déclaré deux fois (dernière
valeur gagnante) → `invalid_forced_arguments` ; cible non-chaîne
masquée par un motif d'incomplétude → `invalid_alias_entry`.

Limites assumées :

- Les arguments d'appel inconnus du canonique passent tels quels : le
  schéma complet de l'outil cible relève du registre/serveur, pas d'ici
  (même limite que `validate_call` du prototype registre).
- L'égalité des valeurs en conflit est l'égalité Python (`1 == True`,
  `NaN != NaN`) ; sans conséquence pour des discriminants énumérés.
- Un alias sain reste résoluble dans une table par ailleurs en erreur :
  c'est voulu pour l'audit de matrice (signaler l'écart ligne par ligne),
  mais le branchement réel devra exiger `table.ok` avant tout usage.
- Aucune notion de statut `deprecie`/date d'expiration d'alias : le plan
  §7 prévoit la suppression d'un alias sans usage après réécriture
  mécanique, hors prototype.

## Tests

```
python3 -m unittest yourcut.catalogue.alias_outils.test_alias_outils -v
# Ran 23 tests — OK
python3 -m unittest yourcut.catalogue.alias_outils.test_alias_outils \
    yourcut.catalogue.registre_outils.test_registre_outils
# Ran 54 tests — OK (non-régression du prototype registre)
```

Couverture : fixtures P0 (table valide, 2 incomplets, 17 cas, alias
jamais exposés), exemple §7, identité canonique, conflit d'argument
imposé, discriminant absent/invalide/détourné, inconnu sans création
d'outil, arguments illisibles, incomplet bloquant, immuabilité/copies
profondes, ombre, alias exposé MCP (constructeur et a posteriori),
exposition non canonique/doublon, cycles 2/3/boucle, chaîne refusée,
cible inconnue, doublon normalisé, entrées illisibles sans exception,
formes d'entrée équivalentes, sondes critic-loop.

## Non vérifié / suite (hors prototype)

- Branchement dans `docs/catalogue/build_matrix.py` (résolution des
  `ai_tool` des `spec.json` via cette table, signalement des écarts) et
  fichier registre unique (§8) : non faits, en attente des arbitrages §9.
- Aucun alias n'est branché, enregistré ni testé dans le MCP réel ; la
  réécriture mécanique des `spec.json` reste post-arbitrage, en une passe
  scriptée vérifiée par diff (§7).
- Les canoniques des fixtures reprennent le prototype registre du
  2026-12-21 ; si le registre réel a bougé, resynchroniser.
