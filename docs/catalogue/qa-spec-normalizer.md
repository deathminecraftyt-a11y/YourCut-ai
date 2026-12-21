# QA — prototype `spec_normalizer` (critic-loop)

Date : 2026-12-21. Périmètre relu : `yourcut/catalogue/spec_normalizer/`
(`normalizer.py` 494 l., `test_spec_normalizer.py` 320 l., `__init__.py`),
`docs/catalogue/spec-normalizer-prototype.md`,
`docs/catalogue/plan-spec-v1.md`. Méthode : relecture adversariale
(skill critic-loop : exactitude, cas limites, sécurité, performance,
cohérence avec la demande), relance des tests, balayage lecture seule
des spec réels, sondes en mémoire sur entrées synthétiques hostiles.
**Aucun spec, aucun code, aucun test modifié ; aucun commit.** Seul ce
rapport est écrit (zone exclusive `docs/catalogue/qa-spec-normalizer.md`).

## Verdict

**Prototype sain sur les données réelles, pas encore opposable comme
migration v1.** Toutes les preuves annoncées dans
`spec-normalizer-prototype.md` se reproduisent exactement (voir §1).
En revanche : (a) des entrées synthétiques plausibles perdent des
données en silence, contre le principe directeur « rien n'est jeté »
(P1-1) ; (b) le prototype implémente `plan-normalisation.md` §3.3,
alors que `plan-spec-v1.md` formalise un schéma **différent sur
plusieurs points mesurables** (P1-2) — avant tout `--apply`, il faut
trancher lequel des deux documents fait foi, ou aligner l'autre.
Aucun des deux P1 ne touche les 149 spec réels actuels : le risque est
pour la migration et les entrées futures, pas pour l'état présent.

## 1. Preuves relancées (reproduites à l'identique)

```
$ PYTHONDONTWRITEBYTECODE=1 python3 -m unittest \
    yourcut.catalogue.spec_normalizer.test_spec_normalizer -v
Ran 24 tests in 0.005s — OK        (doc : 24 tests, 0.013s)
```

Balayage lecture seule indépendant (script jetable en mémoire,
hashes SHA-256 des 149 fichiers avant/après) :

```
specs=149 ok=149 echecs=0 outils=1151 noms_canoniques=1149
sans_nom=2 (agent_039 yourcut.animation.2d / .3d) non_idempotents=[]
variantes=88 cles_racine=75 agent manquant=[45]
extra racine : 48 clés distinctes (branched ×6, qa ×4, zone ×3…)
extra outil  : 31 clés distinctes (returns ×76, feature_domain ×53,
               description_fr ×44, security ×35…)
hashes inchangés avant/après : True
agent_045/spec.json existe : False
reconstruction 045 depuis slice+rapport réels : ids 388–396, 9 outils,
  skills [video-sound-design, critic-loop], domaine slice, point fixe
empreinte globale : 80f20dbeb4fd0f174f67422b6d747b37b054463844551be740d0a6d154f4be2c
```

L'empreinte de la doc se reproduit comme SHA-256 des lignes
`<sha256>  <chemin relatif à la racine du dépôt>\n` triées — méthode
non écrite dans la doc prototype (P3-1), retrouvée par essais.
Comptages complémentaires mesurés au passage : `parameters: null`
sur 105/1151 outils, `security` dict en sortie sur 1 fichier
(agent_041), `description_fr` en `extra` d'outil sur 44 items,
`contraintes` à la racine sur 0 fichier, `tools` déjà triés par
`feature_id` croissant dans les 149 sorties, combinaisons
`features[]` réelles strictement exclusives (`ai_tool` dict ×151,
`tools` liste ×26, `tool` dict ×9, aucun mélange, aucun dict sans
l'une de ces clés).

Sécurité / performance : `normalizer.py` n'importe que `copy` et
`re` ; aucun `open`/`Path`/`subprocess`/`socket`/`eval`/`os.`/`sys.`
(grep négatif) — « logique pure, aucune I/O » confirmé. Regex
canonique sans backtracking catastrophique plausible (segments
séparés par `.`). Balayage complet < 1 s. Aucun secret, aucun chemin
d'écriture. Le seul contact disque de la suite de tests est le garde
d'absence de `agent_045/spec.json`, conforme à son commentaire.

## 2. P1 — à corriger ou trancher avant migration

### P1-1. Pertes silencieuses dans `features[]` et `feature` booléen

`_tools_from_features` (`normalizer.py:268-283`) est une chaîne
`if/elif` sur la **forme** de `ai_tool`/`tool`/`tools`, et les trois
clés sont exclues des métadonnées préservées (l. 264-266). Toute
combinaison ou forme hors des 4 branches voit sa valeur disparaître
sans erreur ni `extra` — sondes exécutées, toutes « OK » avec perte :

| Entrée synthétique | Perdu en silence |
|---|---|
| `features[{id, ai_tool:{name:yourcut.a}, tool:"yourcut.b"}]` | `tool` entier |
| `features[{id, ai_tool:{…}, tools:[{name:yourcut.b}]}]` | `tools` entier |
| `features[{id, tool:"yourcut.b"}]` (chaîne, pas dict) | l'outil ; item `name: null` |
| `features[{id, ai_tool:["yourcut.b"]}]` | `ai_tool` entier |
| `features[{id, tools:{…}, ai_tool:"yourcut.b"}]` | `tools` dict |
| `tools[{feature:true, name:yourcut.x}]` | `feature` (bool passe le contrôle `isinstance(int)` l. 136, puis `_is_int` l. 140 l'exclut des alias d'id, et la clé est « connue » donc pas d'`extra`) |

Impact réel aujourd'hui : **nul** (combinaisons réelles exclusives,
mesuré §1). Mais c'est exactement le mode de défaillance que le plan
interdit (« échec explicite, jamais d'écrasement ») et qu'un futur
producteur de spec déclencherait sans signal. Correctif attendu :
toute clé `ai_tool`/`tool`/`tools` présente mais non consommée =
`SpecConflictError` ou routage `extra` verbatim ; `feature` booléen
= `SpecError` (comme `feature` float, déjà rejeté). Tests à ajouter
pour chaque ligne du tableau.

### P1-2. Le prototype ne satisfait pas `plan-spec-v1.md` tel qu'écrit

Le prototype cite `plan-normalisation.md` §3.3 et documente 5 écarts
raisonnés par rapport à **cet** exemple. `plan-spec-v1.md` (même
date) tranche différemment sur des points que la doc prototype ne
signale pas comme écarts. Si plan-spec-v1 fait foi, la sortie
actuelle serait rejetée par son propre validateur (§6.4) :

| Point | `plan-spec-v1.md` | Prototype (mesuré) |
|---|---|---|
| `name` | str canonique obligatoire (§2.2) ; segment numérique = forme brute gardée + avertissement `a_trancher` (§3.3.5) ; rien d'extractible = échec du fichier (§3.3.6) | `name: null` (2 items réels agent_039, + tout libellé seul / feature sans outil) |
| `parameters` | objet ou liste (§2.2), `{}` seulement pour agent_045 | `null` quand non spécifié (105 items réels) — écart n°2 documenté vs ancien plan, non réconcilié |
| `security` | liste ; dict source → élément unique `[dict]` (§2.1, §3.1) | dict conservé tel quel (1 fichier réel) — écart n°5 idem |
| `description_fr` (outil) | → `label_fr` (§3.2) | → `extra.description_fr` (44 items réels) ; un test verrouille même ce comportement (`test_cles_inconnues_verbatim`) |
| feature sans outil | item verbatim en `extra.features_sans_outil`, pas d'item `tools` inventé (§3.2) | item `tools` avec `name: null, ai_tool_raw: null` (0 cas réel : les 35 « sans ai_tool » du plan portent `tools`/`tool`) |
| `ai_tool_raw` | str toujours présente (§2.2) | `null` possible (feature sans outil) |
| `constraints` d'item | absent de l'item §2.2 (les `contraintes` d'`ai_tool` visent la racine §3.1) | clé d'item ajoutée — écart n°4 documenté |
| tri `tools` | déterministe imposé : `feature_id` croissant, `null` en dernier, puis `name` (§2.1) | ordre d'origine préservé (sonde : `[9, 2, null]` ressort tel quel ; réel déjà trié, donc invisible au balayage) |
| doublons d'outils | déduplication si strictement identiques + journal (§3.2) | doublons conservés (sonde OK) |
| collision `extra` | échec **sauf valeurs profondément égales** (§4) | échec même à valeurs égales (sonde `zone:"a"` + `extra:{zone:"a"}` → conflit) — plus strict que le plan, gênera un fichier partiellement migré |
| agent_045 `extra` | `reconstructed: true` **+ `reconstructed_from: [...]`** (§5) | `reconstructed_from` absent |
| agent_045 `tests` | `null` (§5) | `"test_text_overlays.py"` en dur (`normalizer.py:488`), non mentionné dans la doc prototype |
| agent_045 `label_fr` | nom français **de la slice** (§5) | `row.get("name")` du rapport (l. 463) — identiques sur les données réelles (vérifié), divergence non détectée si les sources diffèrent (sonde) |

Ce n'est pas un défaut d'exécution : chaque choix du prototype est
défendable et plusieurs sont mieux argumentés que le plan (ex.
`parameters: null` vs `{}`). Le défaut est l'absence de réconciliation
écrite entre les deux documents du même jour. Décision requise avant
l'applicateur : soit plan-spec-v1 est amendé pour adopter les écarts
du prototype (et les lignes non documentées ci-dessus y sont
ajoutées), soit le prototype est aligné sur plan-spec-v1. En l'état,
un validateur écrit depuis plan-spec-v1 rejetterait la sortie du
normaliseur sur au moins 105 + 44 + 2 + 1 items réels.

## 3. P2 — robustesse / validation laxiste (sondes exécutées)

Aucun ne touche les données réelles ; tous contredisent un type ou
une borne du schéma v1 et passeraient en silence dans une migration :

- **Bornes non contrôlées** : `agent` 0 / 151 / -1 / 999 acceptés
  (plan : int 1–150, = numéro du dossier — le normaliseur ne connaît
  pas le dossier, mais la borne 1–150 est contrôlable) ;
  `schema_version: true` et `1.0` acceptés (`True == 1 == 1.0`,
  l. 333) alors que le plan exige l'int `1` et le rejet du reste.
- **Types non contrôlés** : `module` dict ou `"../evil.py"` acceptés
  (plan : nom de fichier seul ou null — à surveiller si un lecteur
  joint ce champ à un chemin) ; `notes: [1, null]` accepté (plan :
  liste de str) ; `approval: 1`, `status: []`, `engine: {}`,
  `ai_tool_raw: 123` acceptés verbatim ; `skills: ["a","a"]`
  doublon conservé (plan : jamais de doublon).
- **`contraintes` à la racine** → `extra.contraintes`,
  `constraints: []` (0 cas réel ; le tableau §3.1 du plan la liste
  pourtant comme alias racine, avec la mention « dans ai_tool » —
  ambiguïté à lever dans la réconciliation P1-2).
- **Clés de `tools` dict** : `int(key)` (l. 302) accepte `"01"`,
  `" +2 "`, et `"01"` + `"1"` produisent deux outils de même
  `feature_id` sans conflit. JSON réel : clés propres, risque faible.
- **Nom annoté** : séparateur tabulation non reconnu
  (`"yourcut.x\tnote"` → `name: null` + `a_trancher`, alors que
  l'outil est extractible ; `partition(" ")` l. 117). Deux candidats
  annotés du même outil (`name`/`tool` avec notes différentes) →
  conflit `extra['ai_tool_note'] déjà présent`, message qui ne dit
  pas que ce sont deux annotations divergentes.
- **Incohérence null** : `approval: null` + `approval_required`
  co-présents = accepté, alors que `params: null` + `parameters: {}`
  et `status: null` + `state` = conflit. La doc annonce « conflit si
  alias co-présents, même à valeurs égales » sans l'exception null
  d'`approval`.
- **Profondeur** : `extra` imbriqué ~2000 niveaux → `RecursionError`
  brute (copie profonde), pas `SpecError`. Entrée locale de
  confiance, mais un applicateur qui attrape `SpecError` planterait
  sans journal propre.
- **`reconstruct_agent_045` fragile hors chemin heureux** (l. 445-446) :
  ligne de rapport en double id = écrasée en silence par le dict
  `rows` (la dernière gagne, aucune divergence levée — perte, même
  famille que P1-1) ; id absent slice/rapport = `KeyError` brute,
  pas `SpecError` ; slice en forme `skills: [...]` (au lieu de
  `skill`/`skill2`) = skills perdus, `[]` en sortie ; `features: []`
  + rapport vide = spec 045 vide accepté ; domaine pris sur la
  première feature sans vérifier l'homogénéité ni le `domain` du
  rapport. Sur les sources réelles : tout est cohérent (vérifié §1).

## 4. P3 — documentation / tests

- **P3-1.** Méthode de l'empreinte globale non écrite dans la doc
  prototype (retrouvée §1) : sans elle, la preuve n'est pas
  rejouable par un tiers. Ajouter la commande exacte.
- **P3-2.** « 48 clés distinctes préservées » inclut 2 clés
  **générées** par le normaliseur (`skills_source` ×2, `domains` ×1
  routée) : le compte de clés d'origine préservées est 46. Détail,
  mais la formulation sur-vend légèrement la préservation.
- **P3-3.** Couverture de tests : les 24 tests couvrent bien alias,
  conflits annoncés (8 racine + 6 outil, vérifié dans le code de
  test), idempotence sur un cas riche, non-mutation. Manquent :
  toutes les sondes P1-1/P2 ci-dessus, `description_fr`,
  `contraintes` racine, tri `tools`, collision `extra` à valeurs
  égales, reconstruction avec sources divergentes (label/domaine/
  doublon), et un test d'idempotence sur les formes `outils` dict /
  `security` dict / segment numérique (l'idempotence réelle est
  prouvée par balayage, pas par la suite — si un spec réel change,
  rien ne le signalera en CI).
- **P3-4.** La doc prototype référence `plan-normalisation.md`
  §3.3/§2.3/§2.4/§3.4/§3.2.5 mais jamais `plan-spec-v1.md` : un
  lecteur ne peut pas savoir lequel fait foi (voir P1-2).

## 5. Ce qui est confirmé bon

- Idempotence réelle 149/149, non-mutation et copie profonde
  (test + balayage), conflits d'alias en échec explicite y compris
  à valeurs égales, `extra` verbatim racine et outil, nom annoté
  agent_051, segment numérique sans alias inventé, `domains` sans
  choix arbitraire, reconstruction 045 sans paramètre inventé et
  marquée, garde d'absence du fichier réel.
- Les 3 cas réels trouvés par le balayage d'origine (`feature`
  chaîne ×71, `security` dict, bug d'idempotence `name: null`) sont
  bien gérés et testés.
- Aucune I/O, aucune dépendance, surface d'export minimale
  (`__init__.py` : 5 noms).

## 6. Recommandations, par ordre

1. **Trancher P1-2** (document qui fait foi) et écrire la
   réconciliation dans les deux docs ; c'est un prérequis de
   l'applicateur et du validateur, pas du prototype.
2. **Corriger P1-1** (pertes silencieuses `features[]` +
   `feature` booléen) avec tests — c'est le seul écart au principe
   « rien n'est jeté » qui soit un bug, pas un choix.
3. Durcir `reconstruct_agent_045` : doublons d'id en conflit,
   `KeyError` → `SpecError`, divergence label/domaine slice vs
   rapport en conflit, `reconstructed_from` selon la décision n°1.
4. Bornes/types P2 selon le schéma retenu (au minimum `agent`
   1–150, `schema_version` int strict, `module` str sans chemin).
5. Ajouter la commande d'empreinte à la doc et les tests P3-3.

Non vérifié (hors périmètre, inchangé) : existence des 1149 noms
canoniques dans le MCP, applicateur/manifeste/rollback du plan §4,
`p1_connexion/spec.json` exclu, décisions humaines `animation_2d/3d`
et promotion des clés `extra` récurrentes.
