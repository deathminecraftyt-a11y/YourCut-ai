# Porte de décisions copiable — prototype `decision_gate_sim`

Date : 2026-12-21. Logique pure, non câblée : aucun code produit
n'importe ce package, aucun commit/push/MCP n'en découle. Zone :
`yourcut/catalogue/decision_gate_sim/` + ce document.

## But

Parser la réponse attendue par `message-gel-nlox.md` —

```
P0-1 A, P0-7 A, P0-9 A, G-oui
```

— sans jamais inventer une décision, et refuser en bloc toute
formulation ambiguë plutôt que de l'interpréter. Périmètre fermé :

| Décision | Objet (sources) | Options |
|---|---|---|
| `P0-1` | Sauvegarde du travail local | `A` / `B` |
| `P0-7` | Registre canonique + gel des noms + compteur | `A` / `B` |
| `P0-9` | Honnêteté du compteur IA (dépend de P0-7) | `A` / `B` |
| `G` | Gel conservatoire en attendant | `oui` / `non` |

## API

- `parse_decision_reply(text) -> ParseResult` — statut `complete` /
  `partial` / `deferred` / `refused`, choix enregistrés tels quels,
  `missing` et `deferred` explicites, erreurs typées, empreinte
  SHA-256 de la réponse normalisée (audit sans stocker le texte).
- `evaluate_gate(result) -> GateSummary` — bloqueurs dans l'ordre
  canonique, état du gel, `replan_required` pour tout choix `B`
  (règle des sources : non-A = replan du lot touché), dépendance
  P0-9 → P0-7 signalée. **`execution_authorized` vaut toujours
  `False`** : enregistrer un choix n'est ni un ordre d'exécution
  (commit/push P0-1, enregistrement d'outils, MCP), ni une preuve
  d'identité de l'émetteur.
- `format_copiable(result)` — régénère la ligne ; `_` marque ce qui
  n'est pas tranché, et re-parser une ligne à `_` est refusé.

Tolérances d'écriture : ordre libre, casse de l'identifiant, séparateurs
`,`/`;`/saut de ligne, `=`/`:`/`-` avant l'option, tirets typographiques,
bloc de code copié. Une lettre minuscule n'est un choix qu'après un
séparateur explicite (`p0-1=a`) : « P0-1 a été décidé » contient le
verbe « a », pas une option.

## Refus (fail-closed, aucune décision partielle exposée)

| Code | Déclencheur |
|---|---|
| `ambiguous_scope` | « oui aux A », « tout en A », « A partout »… : le périmètre varie selon le document (3 décisions + G dans `message-gel-nlox.md`, 5 dans `brief-decisions-executif.md`, 20 dans `decisions-nlox-v3.md`) |
| `ambiguous_bare_yes` | « oui », « ok », « d'accord » seuls |
| `ambiguous_question` / `_alternative` / `_conditional` / `_uncertainty` / `_negation` | `?`, « ou » / `A/B` / `A et B`, « si » / « sauf », « peut-être »…, « pas » / « non » libre |
| `placeholder_not_filled` | `_` non remplacé |
| `contradictory_decision` | même décision, deux valeurs (`P0-1 A, P0-1 B`) |
| `contradictory_deferral` | « décisions plus tard » + choix P0-* écrits |
| `unknown_decision` | hors périmètre, jamais ignoré : `P0-2`, `P1-9`, `P0-10` (≠ `P0-1`), lot `G1` (≠ gel `G`) |
| `malformed_decision` | option absente/inconnue (`P0-1 C`), `G` sans oui/non |
| `empty_input` / `input_too_long` / `no_decision_found` | vide, > 4 000 caractères (document collé), aucune décision du périmètre |

Doublon strictement identique : toléré avec avertissement
`duplicate_identical:<id>` (aucune ambiguïté de valeur). Report
explicite (« G-oui, décisions plus tard ») : statut `deferred`, les
P0-* sont reportées, pas tranchées ; sans `G`, le gel reste `missing`,
jamais deviné.

## Preuves

```
python3 -m unittest yourcut.catalogue.decision_gate_sim.tests.test_decision_gate
# 36 tests, OK (2026-12-21)
python3 -m yourcut.catalogue.decision_gate_sim.demo
# 9 cas : complète A, complète B/G-non, partielle, gel+report,
# « oui aux A », placeholder, contradictoire, hors périmètre,
# conditionnelle — refus typés et porte affichés
```

Passe critique adversariale incluse dans les tests : `A/B`, `A et B`,
« non G-oui » et le verbe « a » étaient d'abord acceptés en silence ;
ils sont maintenant refusés, avec tests de non-régression.

## Limites assumées

- **Pas une autorisation.** Même `complete` + tout en A ne lance rien :
  l'exécution P0-1 attend un ordre explicite distinct, conformément au
  brief. Le parser ignore d'ailleurs les mots d'exécution (« lance le
  push ») sans les transformer en autorisation.
- **Pas une preuve d'émetteur.** Aucune signature, aucune persistance,
  aucun journal : brancher sur un canal authentifié et un registre
  durable reste à faire et à prouver séparément.
- **Prose stricte.** Le format attendu est la ligne copiable ; une
  phrase négative, conditionnelle ou interrogative autour de choix
  pourtant clairs est refusée. C'est le prix du fail-closed : la
  réponse attendue est de renvoyer la ligne seule.
- **Périmètre figé à 4 décisions.** Les 16 autres décisions de
  `decisions-nlox-v3.md` sont refusées ici (`unknown_decision`), pas
  parsées : une porte plus large serait un autre prototype, avec son
  propre périmètre écrit.
- **Non vérifié** : aucune réponse réelle de Nlox parsée, aucun
  branchement produit/MCP, aucun appareil. Tests purs verts = indice,
  pas preuve sur la surface réelle.
