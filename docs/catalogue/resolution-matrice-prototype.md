# Prototype de résolution `ai_tool` de la matrice — registre / alias / `ui_only`

- **Statut** : prototype de logique pure, 2026-12-21, selon les prototypes
  registre (`registre-outils-prototype.md`) et alias
  (`alias-outils-prototype.md`). **Aucun outil enregistré dans le MCP,
  aucun commit, `build_matrix.py`/`server.py` non touchés, aucun rapport
  réécrit.** Les arbitrages §9 du plan registre restent en vigueur.
- **Zone** : `yourcut/catalogue/resolution_matrice/` (`resolution.py`,
  `fixtures.py`, `test_resolution_matrice.py`, `__init__.py`) + ce document.

## Ce qui est implémenté

Chaque ligne de matrice est classée dans exactement une catégorie, sans
E/S (l'appelant fournit les lignes déjà lues) :

| Catégorie | Règle |
|---|---|
| `registre` | nom canonique (nu ou `yourcut.<nom>`) présent au registre fourni : identité. Conformité jugée par `validate_tool_name` du prototype registre : présent mais non conforme (pluriel, valeur déguisée…) = refus ; hérité gelé = avertissement `legacy_frozen` |
| `alias` | ancien nom déclaré dans la table d'alias : résolu par `AliasTable.resolve` vers canonique + arguments imposés fusionnés, avertissement `alias_resolved` (écart à signaler, alias jamais exposé au MCP) |
| `ui_only` | la valeur exacte `ui_only`, sans préfixe ni arguments ; `yourcut.ui_only`, `ui-only`, `UI_ONLY` = refus |
| `refuse` | tout le reste, voir ci-dessous |

Refus (fail-closed, `arguments` jamais rempli sur un refus) :

- **texte libre** `free_text` : espace, slash, parenthèses, `+` (deux
  outils), `=` (paramètre), majuscules, accents, espaces de bord —
  motifs réels de la matrice (`… (proposé)`, `a + b`, `mode=fullscreen`,
  `get/set`). Aucune normalisation silencieuse : la forme stricte
  `^(yourcut\.)?[a-z][a-z0-9]*([_.][a-z0-9]+)*$` est exigée avant tout
  repli de casse/préfixe ; forme illisible sans texte libre =
  `invalid_format` (segment `2d`/`3d` admis, verdict alors inconnu) ;
- **inconnu** `unknown_tool` : nom bien formé absent du registre et des
  alias — aucun outil nouveau n'est créé, l'ensemble canonique est
  immuable. Diagnostic du prototype registre joint (`value_as_tool`,
  `plural_object`, `verb_not_closed`…) et suggestion par empreinte
  normalisée (`jobs_list` → `job_list`) qui ne résout jamais seule ;
  double préfixe `yourcut.yourcut.…` non replié ;
- **alias bloqué** : `alias_incomplet` (ligne incomplète, discriminant
  `phase`/`format` absent — on ne devine pas), `forced_argument_conflict`,
  erreurs de table portant le nom (ombre `alias_shadow` bloque aussi
  l'identité canonique) ;
- **ligne illisible** : `ai_tool` absent/non-chaîne/dict imbriqué façon
  `spec.json` (pas d'extraction silencieuse du champ `name`),
  arguments illisibles ou divergents (`ai_tool_arguments` vs
  `arguments`), `ui_only` avec arguments, id dupliqué
  (`duplicate_row_id`, aucune occurrence n'écrase les autres) ou non
  hachable.

Arguments : absents = référence de matrice (un canonique direct à
discriminant, ex. `qa_check`, passe) ; présents (dict, même vide) =
appel jugé (`missing_discriminant`/`invalid_discriminant` du prototype
registre, conflit avec les imposés de l'alias).

API pure (aucune exception sur entrée illisible, aucune mutation,
copies profondes) : `resolve_matrice(rows, canonical_names=(),
alias_entries=(), alias_table=None)`, `resolve_ai_tool(value, table,
arguments=None)`. Lignes acceptées : dict de matrice (`id`, `ai_tool`,
arguments optionnels, autres champs ignorés), tuple
`(id, ai_tool[, arguments])`, chaîne seule, mapping `{id: ai_tool}`,
générateur. Résultat : `RapportResolution` (`ok` fail-closed, `lignes`
= `LigneResolue`, `erreurs_globales`, `resume()` sérialisable) et
`Compteurs` : `total`, `par_categorie` (somme = total),
`erreurs_par_code`/`avertissements_par_code` (comptent des problèmes,
une ligne peut en porter plusieurs), `par_canonique` (lignes résolues),
`ai_tool_distincts`, `alias_distincts`, `inconnus_distincts`,
`ids_doublons`. Une table incohérente ou un registre divergent de la
table = erreur globale, mais les lignes saines restent classées pour
l'audit ligne par ligne (le branchement réel devra exiger `rapport.ok`).

## Fixtures

`fixtures.py` : 22 lignes contre la table P0 des prototypes (60
canoniques = 38 existants + P0, 15 alias) — 3 registre (dont hérité
gelé), 3 alias (imposés fusionnés), 1 `ui_only`, 15 refus (4
`alias_incomplet`, 3 inconnus, 5 texte libre aux motifs réels, `ui_only`
déguisé, vide, champ absent), compteurs attendus vérifiés par les tests.

## Mesure réelle (lecture seule, 2026-12-21)

Les 1320 lignes des 150 rapports `docs/catalogue/agents/agent-*.json`
lus tels quels et résolus contre la table P0 ci-dessus (aucun fichier
écrit) :

```
total 1320 = registre 89 + alias 5 + ui_only 0 + refuse 1226
refus : unknown_tool 1108, free_text 94, alias_incomplet 24
ai_tool distincts 1187, inconnus distincts 1056, ids doublons 0
alias résolus : project_archive ×2, job(s)_set_priority ×2, export.mp4 ×1
alias_incomplet : qc_montage ×7, compatibility_check ×5, a11y_audit ×4,
  captions_export ×3, render_estimate ×2, checklist ×2, export_subtitles ×1
avertissements : legacy_frozen 24, alias_resolved 5
diagnostics joints aux inconnus : verb_not_closed 530, plural_object 69,
  banned_segment 38, value_as_tool 36, banned_abbreviation 16,
  french_segment 7 (problèmes, pas des lignes)
```

Lecture honnête : les 1108 inconnus sont attendus à ce stade — le
registre des fixtures ne contient que 60 canoniques alors que la matrice
propose 1187 `ai_tool` distincts ; ils deviendront registre, alias ou
`ui_only` au fil des arbitrages §9 et de la complétion de la table
d'alias, pas par création automatique ici. En revanche les 94 texte
libre sont des refus quel que soit le registre futur (réécriture
mécanique des rapports à prévoir), les 24 `alias_incomplet` exigent le
discriminant dans la fonctionnalité d'origine, et `ui_only` n'est
utilisé par aucune ligne.

## Critic-loop — sondes et limites assumées

Sondes adversariales avec tests de non-régression
(`test_critic_loop_sondes` et voisins) : chaîne de 2 000 alias (refusée
par la table, pas de récursion), valeur texte libre de 20 000 caractères,
`ai_tool` dict imbriqué non extrait, chaîne de lignes non itérée par
caractère, id dupliqué/non hachable sans écrasement, arguments
divergents, ombre bloquant l'identité, double préfixe, immuabilité.

Limites assumées :

- Les arguments d'appel inconnus du canonique passent tels quels : le
  schéma complet relève du registre/serveur (même limite que les deux
  prototypes amont).
- Un canonique présent au registre fourni mais rejeté par le lexique du
  prototype registre est refusé ici : si le registre réel adopte un tel
  nom, resynchroniser le prototype registre d'abord.
- La suggestion d'empreinte est unique (premier nom trié de même
  empreinte) et purement indicative.
- Aucune lecture de fichier, aucune réécriture de matrice : le
  branchement dans `build_matrix.py` reste post-arbitrage §9.

## Tests

```
python3 -m unittest yourcut.catalogue.resolution_matrice.test_resolution_matrice -v
# Ran 28 tests — OK
python3 -m unittest yourcut.catalogue.resolution_matrice.test_resolution_matrice \
    yourcut.catalogue.alias_outils.test_alias_outils \
    yourcut.catalogue.registre_outils.test_registre_outils \
    yourcut.catalogue.validateur_matrice.test_validateur_matrice
# Ran 105 tests — OK (skipped=1, préexistant hors zone)
```

Couverture : fixtures et compteurs, identité registre préfixée/nue,
`ui_only` exact, conflit d'argument imposé, discriminants du canonique
direct, texte libre, forme illisible, inconnu sans création avec
suggestion, valeur déguisée, formes de lignes/mapping/générateur, id
dupliqué, registre non conforme, table incohérente, ombre, immuabilité,
sondes critic-loop.

## Non vérifié / suite (hors prototype)

- Branchement dans `docs/catalogue/build_matrix.py`, fichier registre
  unique et table d'alias complète des ~1187 noms proposés : non faits,
  en attente des arbitrages §9.
- Aucun outil n'est branché, enregistré ni testé dans le MCP réel ; la
  mesure ci-dessus vaut pour la table P0 du 2026-12-21, à refaire si le
  registre ou les rapports ont bougé.
