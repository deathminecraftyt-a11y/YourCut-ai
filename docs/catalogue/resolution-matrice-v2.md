# Résolution matrice v2 — prototype (logique pure, aucun branchement)

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/resolution_matrice_v2/`
+ ce fichier. Sources : `registre-outils-v2.md` (invariants, fail-closed,
discriminants), `resolution-matrice-prototype.md` (v1, catégories et
mesure), `plan-gel-noms-outils.md` §5–§6 (séquence 70/72/85, alias de
migration). Méthode : evidence-based-completion (chiffres exécutés §6).

**Statut honnête** : prototype en mémoire. Aucun branchement
`build_matrix.py`, aucun enregistrement MCP, aucun JSON lu par le paquet
ni modifié (mesure §5 en lecture seule, hors paquet), aucun commit/push.
Aucun scénario, aucun nom et aucune décision Nlox (P0-7, P1-9, P1-10)
n'est gelé ici.

## 1. Ce qui change par rapport à la v1

La v1 classait contre une **liste de noms** canoniques ; la v2 classe
contre des **entrées de registre v2** validées par les invariants
(statut × palier × `registered` × enveloppe, champs obligatoires,
expiration `propose_hors_v2`). Conséquences :

- chaque ligne résolue porte le **statut de sa cible** : citer un
  `canonique_v2` non branché, un `canonique_maturite` ou un
  `propose_hors_v2` spéculatif n'est plus confondu avec citer un outil
  `branche` exposé au MCP ;
- le registre est validé **une seule fois** pour les 1320 lignes
  (la critique O(n) par ligne de `registre-outils-v2.md` §8 ne
  s'applique pas au branchement matrice) ;
- les discriminants jugés sont ceux de la v2, y compris sur les
  arguments fusionnés d'un alias ;
- les inconnus distincts sont **normalisés** (préfixe retiré) et rendus
  avec leurs occurrences, pas seulement comptés.

## 2. Catégories et statuts

| Catégorie | Règle |
|---|---|
| `registre` | nom au registre, statut `branche`/`canonique_v2`/`canonique_maturite`/`propose_hors_v2` ; propose = avertissement `propose_hors_v2_cite` (échéance portée), hérité gelé = `legacy_frozen` |
| `alias` | table séparée unique, cible `branche`/`canonique_*` seulement (jamais propose/deprecie), imposés fusionnés, avertissement `alias_resolved`, jamais dans `mcp_names` |
| `ui_only` | valeur exacte seule, sans préfixe ni arguments |
| `refuse` | texte libre, forme illisible, inconnu (`unknown_tool` + diagnostic + suggestion d'empreinte vers un nom citable/alias, jamais de résolution auto), `deprecie` cité (`deprecated_tool` + remplaçant, même encore `registered`), alias incomplet/conflit, discriminant v2 absent/invalide/renommé, ligne illisible, id dupliqué/non hachable |

Arguments : absents = référence de matrice (un direct à discriminant,
ex. `qa_check`, `asset_import`, passe) ; présents (dict, même vide) =
appel jugé par `validate_call_v2` (`asset_import(kind=…)`,
`template_apply(template_kind=…)`, `color_denoise_update(kind=…)`) ;
un alias est toujours jugé sur imposés + appel fusionnés, donc un
alias vers `asset_import` sans `kind` imposé est refusé
`missing_discriminant` là où la table v1 le laissait passer.
`arguments` n'est jamais rempli sur un refus.

## 3. Fail-closed registre (plus strict que la v1, assumé)

Registre vide/illisible, invariant incohérent, statut inconnu
(`alias`/`ui_only`/`canonique` en entrée compris), propose expiré ou
sans `aujourd_hui` explicite, alias vers propose/deprecie, ombre
d'alias, scénario explicite dépassé/inconnu : **toutes** les lignes
sont refusées `registry_invalid`, `ui_only` compris, avec les codes du
registre dans `erreurs_globales` et le rapport de scénarios toujours
lisible. La v1 classait encore les lignes saines malgré une table
incohérente ; la v2 suit `registre-outils-v2.md` §5 (aucune référence
ne passe sur un registre fantôme). Prix assumé : un propose expiré
ailleurs rend l'audit ligne par ligne aveugle jusqu'à correction du
registre — c'est le comportement de porte voulu, pas un outil
d'exploration. Les entrées de registre doivent être une liste/tuple de
dicts (un générateur d'entrées = `empty_registry`, comme en amont).

## 4. Scénarios 70/72/82/85 — rapportés, aucun gelé

| Scénario | Source | Condition |
|---:|---|---|
| 70 | plan-gel §5 | E strict, sans les 2 outils système/intégration |
| 72 | plan-gel §5 | 70 + `system_capability_list` + `integration_account_list` |
| 82 | plan corrigé/QA via `registre_outils_v2` | écart non tranché : 82 ≠ 72 + 13 |
| 85 | plan-gel §5 | 72 + 13 collaboration, seulement si P1-9 branche le groupe opt-in |

`scenario_report` rend marge et `within` pour les quatre, avec source
et `gele: False`. Un scénario ne contraint que passé explicitement
(`scenario=85` admis comme scénario explicite non gelé — divergence
nommée avec `registre_outils_v2`, qui rejette 85 ; le plan de gel
l'annonce, cette couche le rapporte sans le déclarer acquis).
`scenario` non entier (71, `"72"`, `72.0`, `True`) = `unknown_scenario`.
Le plafond dur 120 reste jugé par le registre v2.

## 5. Mesure réelle 1320 (lecture seule, 2026-12-21)

Les 1320 lignes des 150 rapports `docs/catalogue/agents/agent-*.json`
résolues contre les 60 noms des fixtures P0 écrits en entrées v2
(38 existants `branche` déclaratifs + 22 `canonique_v2`, 15 alias P0 ;
`build_p0_entries_v2()`), aucun fichier écrit :

```
total 1320 = registre 89 + alias 5 + ui_only 0 + refuse 1226
par_statut (citations résolues) : branche 83 + canonique_v2 11
refus : unknown_tool 1108, free_text 94, alias_incomplet 24
ai_tool distincts 1187, alias distincts 4, inconnus distincts 1056
  (somme des occurrences inconnues = 1108), ids doublons 0
alias résolus : project_archive x2, job(s)_set_priority x2, export.mp4 x1
registre : branche 38 + canonique_v2 22, v2_count 60, plafond 60,
  mcp_names 38 ; marges scénarios 70:+10, 72:+12, 82:+22, 85:+25
avertissements lignes : legacy_frozen 24, alias_resolved 5
diagnostics inconnus : verb_not_closed 530, plural_object 69,
  banned_segment 38, value_as_tool 36, banned_abbreviation 16,
  french_segment 7 (problèmes, pas des lignes)
top inconnus : export.render_batch x8, collab.role_check x6,
  export.settings_set x4, hardware_list x4, publish.check_limits x4
```

Lecture honnête : à noms constants, les catégories sont **identiques
à la mesure v1** (89/5/0/1226, inconnus 1108/1056) — la v2 ne
reclasse rien en silence ; elle ajoute le statut (83 citations
`branche` contre 11 `canonique_v2` non branché), les scénarios et les
occurrences d'inconnus. Les 1108 inconnus restent attendus (60 noms au
registre contre 1187 `ai_tool` distincts proposés) ; les 94 texte
libre sont des refus quel que soit le registre futur. `branche` des
fixtures est déclaratif : aucune preuve de branchement MCP réel.

## 6. Preuves exécutées (chiffres exacts)

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.resolution_matrice_v2.test_resolution_matrice_v2
# Ran 24 tests — OK

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
  yourcut.catalogue.resolution_matrice_v2.test_resolution_matrice_v2 \
  yourcut.catalogue.resolution_matrice.test_resolution_matrice \
  yourcut.catalogue.registre_outils_v2.test_registre_outils_v2 \
  yourcut.catalogue.alias_outils.test_alias_outils \
  yourcut.catalogue.registre_outils.test_registre_outils
# Ran 131 tests — OK (24 v2 + 28 résolution v1 + 25 registre v2
#                     + 23 alias + 31 registre v1, inchangés)
```

Couverture v2 : fixtures 20 lignes (7 registre, 3 alias, 1 ui_only,
9 refus) et compteurs exacts, 5 statuts, deprecie registered refusé
avec remplaçant mais présent dans `mcp_names`, propose cité en
avertissement puis expiré bloquant tout, registre vide/illisible ×5
formes, invariant et statuts interdits bloquants, alias vers
propose/deprecie et ombre bloquants, discriminant v2 sur alias
fusionné (absent/invalide/imposé), 11 appels directs discriminants,
inconnus distincts normalisés avec occurrences et suggestion, formes
de lignes/mapping/générateur, id dupliqué/non hachable, scénarios
rapportés sur compteur 83 (marges −13/−11/−1/+2) et explicites sur
compteur 71 (70 dépassé bloquant, 72/82/85 admis, 5 formes inconnues
rejetées), immuabilité. Sondes adversariales exécutées sans exception :
table d'alias illisible (`42`), `ai_tool` liste, arguments chaîne,
texte libre de 20 000 caractères, chaîne d'alias alias→alias bloquée.

## 7. Critic-loop

- « Tout refuser sur registre invalide rend l'audit aveugle. » Vrai et
  assumé (§3) : c'est une porte, pas un explorateur ; les codes
  globaux disent quoi corriger d'abord. Un mode audit classant malgré
  tout serait un autre prototype, à ne pas confondre avec la porte.
- « Un propose cité passe avec un simple avertissement. » Oui, comme
  l'alias résolu et l'hérité gelé : la résolution classe, la porte
  d'appelant décide si les avertissements bloquent. `par_statut` rend
  le nombre de citations propose impossible à manquer.
- « Une référence directe sans arguments contourne les
  discriminants. » C'est la sémantique matrice héritée de la v1
  (citation ≠ appel) ; dès que des arguments existent, même vides, le
  discriminant v2 mord. Un alias, dont les imposés font l'identité,
  est toujours jugé.
- « 85 admis en explicite contredit `registre_outils_v2`. » Divergence
  nommée (§4), pas cachée : deux sources, quatre chiffres rapportés,
  aucun gelé ; l'arbitrage 82 vs 85 reste à Nlox/coordinateur.
- « La table d'alias est construite deux fois » (dans
  `validate_registry_v2` puis ici, qui ne rend pas sa table). Coût
  O(alias), accepté pour un prototype pur ; le branchement réel
  pourra faire rendre la table par le registre.
- Qu'est-ce qui ferait échouer ceci chez l'utilisateur ? Brancher
  cette porte sur un registre JSON rempli à la main sans les
  invariants en amont, ou lire `registre` comme « outil disponible »
  sans regarder `statut` : 11 des 94 citations résolues de la mesure
  visent un `canonique_v2` non branché.

## Non vérifié

- Aucun branchement `build_matrix.py`, aucun registre JSON réel,
  aucun contrôle contre `scopes.py`/`tools/list` du MCP réel, aucun
  enregistrement ; `branche` des fixtures P0 est déclaratif.
- Écart 82 vs 85, décisions P0-7/P1-9/P1-10, énumérations de
  discriminants v2 : arbitrages ouverts, rien gelé ici.
- Mesure §5 valable pour les rapports et fixtures du 2026-12-21 ;
  à refaire si les rapports ou le registre bougent (des agents
  parallèles écrivent dans l'arbre).
- Fichiers hors zone non touchés ; aucun JSON modifié par cette
  tâche ; aucun commit/push.
