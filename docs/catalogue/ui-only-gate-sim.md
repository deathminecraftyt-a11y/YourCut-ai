# Prototype garde `ui_only` collab/marketplace — simulé, non câblé

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/ui_only_gate_sim/`
(code + tests) et ce fichier. Aucun commit/push, aucun outil enregistré,
aucun `tools/list` réel lu, rien importé par le serveur MCP (vérifié par
`grep` : aucune référence externe au package dans `yourcut/`).
`yourcut.*` dans le MCP Quantum unique reste la toute dernière étape.

Sources relues en lecture seule : `plan-lots-hk.md` (lots J/K, §2
enveloppe, §5 sorties honnêtes), `decisions-nlox-v3.md` (P1-4 cloud,
P1-9 collaboration, P1-10 publication, P1-11 marketplace — **aucune
décision prise**, les A sont des recommandations).

## Ce que le prototype simule

Validateur pur (`gate.py`, bibliothèque standard seule) :

- `GateState` : décisions `p1_9`/`p1_11` (`None`/`"A"`/`"B"`), opt-in
  marketplace, noms gelés, identité, approbation signée, cloud, système
  de signature, sandbox, programme licences, noms collab enregistrés.
  **Défaut = tout fermé.**
- `tool_visibility(tool, state)` : un outil peut-il apparaître dans
  `tools/list` côté IA ?
- `visible_tools(tools, state)` : filtre défensif d'exposition.
- `validate_tools_list(tools, state)` : audit qui **détecte** une fuite
  au lieu de la masquer (doublons et noms invalides refusés aussi).
- `authorize(request, state)` : action d'un acteur (`ai_mcp` /
  `human_ui`), refus codé avec raisons, ne lève jamais sur entrée
  non fiable (mapping à clés fermées accepté).

## Règles encodées

1. **Décision non prise = familles absentes.** `collab_*`, `comment_*`,
   `share_link_*`, `presence_*`, `marketplace_*`, `plugin_*` (avec ou
   sans préfixe `yourcut.`) sont cachés tant que P1-9/P1-11 = `None`.
   En A (`ui_only`) : collaboration et installation restent cachées
   côté IA, même si tous les prérequis techniques sont prêts.
2. **Lectures marketplace sur opt-in seulement.** Liste fermée
   `marketplace_item_list`, `plugin_list` : visibles seulement si
   décision prise (A ou B) **et** `marketplace_opt_in` **et** noms
   gelés. Tout autre nom `marketplace_*`/`plugin_*` hors liste fermée
   lecture/écriture est refusé même en B (`plugin_exec` etc.).
3. **Installation IA = conjonction complète.** P1-11 = B, opt-in, noms
   gelés, signature (système **et** artefact), sandbox, licences
   (programme **et** artefact), identité, approbation signée, présence
   humaine. Deux prérequis sur trois signature/sandbox/licence ne
   suffisent jamais (testé). Installation humaine UI (chemin A) :
   présence humaine + signature + licence de l'artefact ; artefact non
   signé ou licence non vérifiée refusé pour **tout** acteur.
4. **Présence humaine pour partage et publication.**
   `share_link_create` refusé sans `human_present`, pour les deux
   acteurs ; côté IA il exige en plus la porte collab B complète
   (identité, approbation signée, cloud, nom enregistré au gel) ;
   côté humain UI, le live exige cloud + identité (sinon « UI
   construite, live fermé », lot J). `publish_send` exige acteur
   humain UI **et** présence (P1-10 A : l'IA prépare, l'utilisateur
   envoie) ; `publish_prepare` reste ouvert à l'IA.
5. **Aucun nom collab inventé.** En B, seuls les noms explicitement
   passés dans `collab_registered_tools` (gel) peuvent apparaître ;
   ensemble vide par défaut. Le prototype ne fige donc aucun des
   13 noms collab du registre.
6. **Fail-closed sur les entrées.** Booléens stricts (`1`, `"true"`,
   `"yes"` refusés), décisions hors `None/A/B` refusées, clés inconnues
   refusées (`bypass`, `force`…), action/acteur inconnu ou non-`str`
   refusé sans exception, nom non canonique refusé (majuscules,
   espaces, `\n` final — `fullmatch`, pas `$`), liaison action↔outil
   vérifiée (pas d'installation sous un nom de lecture).

## Preuves (exactes, rejouables)

```
$ python3 -m unittest yourcut.catalogue.ui_only_gate_sim.tests.test_gate
.....................................
----------------------------------------------------------------------
Ran 37 tests in 0.004s
OK
$ python3 -m py_compile gate.py __init__.py tests/test_gate.py  # OK
$ grep -rn ui_only_gate_sim --include='*.py' yourcut/ | grep -v ui_only_gate_sim/
# (aucune sortie, exit 1 : aucun câblage produit)
```

37 méthodes de test, négatifs d'abord (chaque prérequis retiré un par
un, décisions pendantes, option A tout-prêt, entrées malformées),
avec `subTest` sur les familles d'outils et les valeurs truthy.

## Critic-loop (passe adversariale, failles trouvées et corrigées)

- Regex `$` acceptant `plugin_list\n` → `fullmatch` + `\Z`, test de
  non-régression.
- `{"action": []}` levait `TypeError` (non hashable) au lieu de
  refuser → contrôle `isinstance(str)` avant appartenance.
- Acteur `human_ui` sans présence pouvait installer/commenter →
  présence humaine exigée pour toute écriture humaine.
- Installation IA B sans identité/approbation signée → ajoutées à la
  conjonction (approbation renforcée).
- Confusion action↔outil (installer via un nom de lecture) → liaison
  stricte quand `tool` est fourni.
- Limites assumées : `human_present` et les booléens d'état sont des
  **attestations simulées**, pas des preuves — au branchement, ils
  doivent être dérivés de l'approbation signée (P0-3) et des
  vérifications réelles signature/sandbox/licences, jamais fournis
  par l'appelant IA. Les `reasons` décrivent l'état des prérequis :
  diagnostic interne, à ne pas exposer à un tiers (oracle, cf. lot J
  révocation sans oracle). Un code déjà exécuté dans le processus
  peut contourner tout validateur pur : hors modèle de menace.

## Non vérifié (explicite)

- **Décisions Nlox P1-9/P1-11 (et P1-4, P1-10) non prises** : le
  prototype encode A et B, il ne tranche rien ; l'opt-in lecture
  marketplace en A reste à confirmer au gel (étape 0).
- **Serveur live non exercé** : aucun `tools/list` réel comparé, aucun
  compteur d'outils recompté, aucune UI collab/marketplace testée sur
  appareil, aucun artefact signé/sandboxé réel installé.
- Signature, sandbox, licences : booléens simulés, aucune vérification
  cryptographique ni isolation réelle ici.
- Les 13 noms collab du registre n'ont pas été relus dans cette tâche
  (seuls les préfixes de famille et `share_link_*` des deux sources) :
  le gel devra fournir la liste exacte à `collab_registered_tools`.
