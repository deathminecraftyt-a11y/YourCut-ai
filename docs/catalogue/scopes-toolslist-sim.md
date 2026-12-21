# Prototype cohérence scopes × tools/list — simulation

Date : 2026-12-21. Sources lues en lecture seule :
`plan-gel-noms-outils.md` (38 outils actuels, paliers conditionnels
50/72/85, plafond dur 120, 9 alias de migration jamais exposés,
`publish_metric_get` singulier) et `approval-scopes-prototype.md`
(scopes réels `quantum:yourcut:read`/`write`, `quantum:full` jamais
requis, `enhanced` = niveau d'approbation orthogonal, jamais un
scope). Skills : `evidence-based-completion`, `critic-loop`.

**Prototype logique pure, non câblé** : aucun fichier produit touché,
aucun outil enregistré au MCP, aucun commit/push. Grep vérifié :
0 import de `scopes_toolslist_sim` hors de sa zone, et le prototype
n'importe ni `yourcut.mcp` ni `yourcut.core` (test d'isolation inclus).

## Livré (zone exclusive)

- `yourcut/catalogue/scopes_toolslist_sim/coherence.py`
- `yourcut/catalogue/scopes_toolslist_sim/__init__.py`
- `yourcut/catalogue/scopes_toolslist_sim/tests/test_coherence.py` — 31 tests
- ce document

## Contrat du validateur simulé

`validate_coherence(decls, scope_table, tools_list, aliases=None,
declared_scopes=(read, write), ceiling=120)` croise quatre ensembles
injectés : registre déclaré (nom, effet, branché ou non, approbation),
table des scopes requis, `tools/list` simulée, table d'alias. Il ne
mute aucune entrée, ne lève jamais sur une donnée invalide
(fail-closed, erreurs codées `code:détail`) et retourne toujours le
compteur (listés, uniques, plafond, restant, dépassement, lectures,
écritures, couverture par scope), même en cas de refus.

Invariants, un par exigence de la tâche :

1. **Tout outil listé a un scope** — sinon `listed_without_scope` ;
   scope utilisé mais non déclaré : `undeclared_scope`.
2. **Tout scope couvre ≥ 1 outil** — scope déclaré sans outil listé :
   `orphan_scope` ; entrée de scope visant un inconnu, un alias ou un
   outil non listé : `scoped_unknown_tool` / `alias_scoped` /
   `scoped_but_unlisted` (pas de promesse fantôme).
3. **Lecture ≠ écriture** — effet `read` ⇔ scope `read` + approbation
   `none` ; effet `write` ⇔ scope `write` + approbation ≥ `plan`.
   Écarts : `effect_scope_mismatch` (les deux sens),
   `read_with_approval`, `write_without_approval`.
4. **`enhanced` jamais implicite** — niveau d'approbation seulement,
   exige `approval_explicit=True` par outil (`enhanced_implicit`
   sinon, y compris valeur truthy non booléenne) ; refusé comme scope
   requis ou déclaré (`enhanced_is_not_a_scope`) ; `quantum:full`
   jamais requis (`full_scope_required`).
5. **Alias jamais exposé dans tools/list** — forme nue ou préfixée
   (`alias_exposed`), pas d'ombre sur un canonique (`alias_shadow`),
   pas de chaîne (`alias_chain`), cible canonique déclarée exigée
   (`alias_target_unknown`), cible future non branchée admise.
6. **Inconnu / non branché absent de la liste** — les lister est
   refusé (`unknown_tool_listed`, `unwired_tool_listed`) : la liste ne
   promet que du branché.
7. **Plafond de noms avec compteur** — plafond injecté (défaut dur
   120 du plan-gel §5), compté en noms uniques ; dépassement
   `ceiling_exceeded` avec `over_by`/`remaining` exacts ; plafond
   invalide (0, négatif, booléen, chaîne) refusé, jamais deviné.

Décision assumée : un outil branché, absent de la liste et sans scope
n'est pas refusé (déploiement par vagues, aucune promesse) ; il est
compté dans `wired_unlisted_count`. Dès qu'il reçoit un scope sans
être listé, c'est refusé (invariant 2).

## Fixtures

`simulated_current_38()` : les 38 actuels **simulés** — noms
synthétiques `yourcut.simulated_tool_NN_get/_update`, 19 lectures /
19 écritures dont 4 `enhanced` explicites (répartition simulée, pas
mesurée : les noms réels des 38 n'ont pas été relus dans `scopes.py`
pour cette tâche). S'y ajoutent les 9 canoniques futurs du plan-gel
(8 A–D + `publish_metric_get` singulier) déclarés **non branchés**,
absents de la liste et des scopes, et les 9 alias du plan-gel §6
(`publish_metrics_get → publish_metric_get` compris), jamais exposés.
Résultat mesuré : `ok`, compteur 38/120, restant 82, couverture
read 19 / write 19 ; 38 reste sous chaque palier conditionnel injecté
50 (restant 12), 72 (34), 85 (47) — paliers testés comme plafonds,
pas comme promesses.

Variantes refusées couvertes par les tests négatifs (mutation d'une
copie de la fixture, code d'erreur exigé) : listé sans scope, scope
orphelin, scope non déclaré, scope sur non-listé/inconnu/alias,
lecture↔scope write et écriture↔scope read, lecture avec approbation,
écriture sans approbation, `enhanced` implicite / comme scope requis /
comme scope déclaré, `full` requis, alias exposé préfixé et nu, alias
ombre/chaîne/cible inconnue, inconnu listé, non branché listé
(`publish_metric_get`), plafond dépassé à 37 (compteur exact),
plafonds invalides, doublon listé (listés 39, uniques 38), formes
invalides (casse, non-str, liste vide, scope étranger), non-mutation
des entrées.

## Critic-loop

- **« La fixture prouve le serveur réel. »** Non, et c'est écrit :
  noms et répartition synthétiques ; elle prouve la mécanique au
  compteur 38. La resync sur `scopes.py`/`tools/list` réels reste à
  faire avant tout branchement (plan-gel §9.9).
- **« Un branché non listé devrait être refusé. »** Refuser casserait
  le déploiement par vagues ; le risque réel est la promesse (listé
  ou scoppé sans branchement), qui est refusée. Le compteur
  `wired_unlisted_count` rend l'écart visible au lieu de le taire.
- **« Le plafond par défaut 120 tranche le palier. »** Non : 120 est
  le plafond dur déjà écrit au plan-gel ; le palier annoncé
  (50/70/72/85) reste une décision, d'où le plafond en paramètre.
- **« `enhanced` explicite suffit. »** Le validateur ne connaît pas
  les scopes accordés ni le résolveur par appel : qu'un scope accordé
  ne vaille jamais approbation relève du prototype approval_scopes
  (`authorize_dry_run`), pas de cette cohérence statique.
- **Qu'est-ce qui ferait échouer ceci chez l'utilisateur ?** Brancher
  ce validateur tel quel sur le registre réel sans resync : les 15
  noms hérités gelés non conformes (plan-gel §9.1) passeraient ici
  (la conformité des noms relève du prototype registre, pas d'ici),
  et un écart réel liste/scopes serait découvert au branchement, pas
  avant. Mitigation : resync + ce validateur en CI du registre quand
  le fichier unique existera.

## Preuves

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.scopes_toolslist_sim.tests.test_coherence -v
# Ran 31 tests in 0.029s — OK

grep -rn "scopes_toolslist_sim" --include="*.py" yourcut/ \
  | grep -v "yourcut/catalogue/scopes_toolslist_sim/"
# (aucun résultat — 0 import hors zone)

git status --short -- yourcut/catalogue/scopes_toolslist_sim \
  docs/catalogue/scopes-toolslist-sim.md
# ?? yourcut/catalogue/scopes_toolslist_sim/   (doc créée ensuite, même zone)
```

## Non vérifié / décisions restantes

- **Enregistrement MCP réel non exercé** : ni `tools/list` du serveur,
  ni `scopes.py`/`TOOL_SCOPES`/`TOOL_APPROVAL`, ni consentement, ni
  résolveur d'approbation par appel. Aucun outil enregistré, aucun
  nom gelé par ce prototype ; le MCP `yourcut.*` ne rejoint le MCP
  Quantum unique qu'en toute dernière étape, quand tout sera fini.
- **Décisions de palier non tranchées** : 72 avec les 2 outils
  système/intégration ou 70 honnête, P1-9 collaboration (85 ou
  `ui_only`), P1-10 publication, P1-11 marketplace, approbation P0-7
  elle-même (plan-gel §9). Le validateur accepte chaque plafond en
  paramètre sans en choisir un.
- Base 38 et répartition lecture/écriture simulées, pas resynchronisées
  sur le serveur réel ; descriptions d'outils et choix IA entre
  quasi-homonymes non testables sans branchement.
- Conformité des noms (verbe final, singulier, `restore` archives
  seulement) hors périmètre : prototype registre du plan-gel §4/§8.
