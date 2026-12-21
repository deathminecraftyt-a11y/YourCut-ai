# Plan — `spec.json` canonique v1 (YourCut, catalogue agents)

Date : 2026-12-21. **Statut : proposition, rien n'est appliqué.** Ce document
formalise la section `spec.json` de `plan-normalisation.md` (§2.3, §2.4, §3.3,
§3.4, §4) en schéma v1 opposable à un futur script de migration et à un
validateur. Aucun fichier du catalogue n'a été modifié pour le produire, aucun
commit n'est fait ; seul ce fichier est créé.

Périmètre : `yourcut/catalogue/agent_NNN/spec.json` (NNN = 001–150).
Hors périmètre : `p1_connexion/spec.json` et les dossiers `p0_*`/`p1_*`
(schéma étranger), les rapports `docs/catalogue/agents/agent-*.json` (leur
normalisation `ai_tool` est traitée dans `plan-normalisation.md` §3.2), le
contenu sémantique des preuves et l'existence réelle des outils dans le MCP.

## 1. État mesuré (cause racine)

Re-mesuré en lecture seule le 2026-12-21, conforme à `plan-normalisation.md`
§2.3 :

| Mesure | Valeur |
|---|---|
| Dossiers `agent_NNN` | 150, tous paddés |
| `spec.json` présents | 149 — **manquant : `agent_045`** (§5) |
| Variantes de schéma (jeu de clés de tête) | **88** pour 149 fichiers, 68 uniques ; la plus fréquente (`agent, features, note, skills`) ne couvre que 8 fichiers |
| Clés de tête distinctes | 75 ; seule `agent` (int, = numéro du dossier) est partout (149/149) |
| `skills` liste 124 · `skill`+`skill2` chaînes 22 · ni l'un ni l'autre 3 (agents 18, 36, 37) | jamais les deux formes ensemble |
| `tools` 106 (102 listes, 4 dicts indexés par feature_id : 054, 055, 111, 112) · `features` 35 · les deux 1 · ni l'un ni l'autre 9 | |
| Alias jamais co-présents dans un même fichier (revérifié : 0 co-présence pour `note`/`notes`, `rules`/`regles`, `domain`/`domaine`, `ids`/`feature_ids`, `skills`/`skill`) | la fusion d'alias est donc sans ambiguïté aujourd'hui |
| Types instables | `rules` dict 16 / list 29 / str 1 ; `constraints` dict 10 / list 3 ; `notes` str 18 / list 2 ; `tools` list 102 / dict 4 |
| `features[]` | 311 items, 9 variantes (125 int simples, 151 avec `ai_tool` dict, 35 sans `ai_tool`) |
| `tools[]` | 940 items, 49 variantes ; `feature_id` présent 785 |
| Noms d'outils non canoniques | `features[].ai_tool.name` 8/151 (tous agent_051) ; `tools[].name` 79/940 (18 absents — agents 017, 069, nom dans `tool` ; 53 libellés français — vrai outil dans `ai_tool`/`tool` ; 6 annotés — agent_092 ; 2 segments numériques — agent_039) |
| `params` 322 vs `parameters` 531 · `approval` 902 vs `approval_required` (bool) 29 · `status` 188 vs `state` 70 | |

Cause racine : 150 producteurs, aucun schéma imposé ni validateur. La v1
ci-dessous est le contrat ; sans validateur en CI/pré-commit après migration,
les variantes réapparaîtront (`plan-normalisation.md` §4, vigilance finale).

Principe directeur, hérité du plan : **rien n'est jeté**. Toute valeur
d'origine est conservée verbatim (`ai_tool_raw`, `extra{}`), la forme
canonique est ajoutée à côté. En cas d'ambiguïté (alias co-présents, valeurs
contradictoires), le script **échoue** — il n'écrase jamais et ne choisit pas
à la place d'un humain.

## 2. Schéma canonique v1

### 2.1 Enveloppe (clés de tête, ordre d'écriture imposé)

```json
{
  "schema_version": 1,
  "agent": 45,
  "domain": "8. Titres, textes et typographie",
  "skills": ["video-sound-design", "critic-loop"],
  "feature_ids": [388, 389, 390, 391, 392, 393, 394, 395, 396],
  "module": "text_overlays.py",
  "tools": [ { "…": "voir §2.2" } ],
  "notes": [],
  "rules": [],
  "constraints": [],
  "security": [],
  "unverified": [],
  "tests": null,
  "extra": {}
}
```

| Clé | Type v1 | Requis | Règle |
|---|---|---|---|
| `schema_version` | int = `1` | oui | toute autre valeur = rejet par le validateur |
| `agent` | int 1–150 | oui | doit égaler le numéro du dossier `agent_NNN` |
| `domain` | str \| null | oui | `null` si inconnu ou si la source n'avait que `domains` (liste → `extra.domains`, aucun choix arbitraire) |
| `skills` | liste de str | oui | peut être `[]` si irrécupérable (agents 18, 36, 37 : voir §3) ; jamais de doublon, ordre d'origine |
| `feature_ids` | liste d'int | oui | ordre de la slice ; dédupliqué ; croisé avec `slices-150.json` en validation (§6) |
| `module` | str \| null | oui | nom de fichier seul (pas de chemin), `null` si non déterminable sans invention |
| `tools` | liste d'items §2.2 | oui | peut être `[]` (9 agents sans `tools` ni `features`) ; tri déterministe : `feature_id` croissant, `null` en dernier, puis `name` |
| `notes` | liste de str | oui | `[]` si absent à la source |
| `rules` | liste \| dict | oui | nom normalisé, **type d'origine préservé** (dict reste dict) ; seul le cas str → liste à 1 élément |
| `constraints` | liste \| dict | oui | idem `rules` |
| `security` | liste | oui | str source → liste à 1 ; dict source conservé comme élément unique |
| `unverified` | liste | oui | `[]` si absent |
| `tests` | quelconque \| null | oui | valeur d'origine verbatim si présente, sinon `null` |
| `extra` | objet | oui | toutes les clés non canoniques, verbatim (§4) ; `{}` si aucune |

Aucune autre clé de tête n'est admise en v1 : le validateur rejette toute clé
hors de cette liste (elle aurait dû aller dans `extra`).

### 2.2 Item `tools[]`

```json
{
  "feature_id": 388,
  "name": "yourcut.text.add_credits_roll",
  "label_fr": null,
  "description": null,
  "parameters": {},
  "approval": null,
  "engine": null,
  "status": null,
  "ai_tool_raw": "yourcut.text.add_credits_roll",
  "extra": {}
}
```

| Clé | Type v1 | Règle |
|---|---|---|
| `feature_id` | int \| null | `null` si la source ne le donne pas (155 items sur 940) — jamais deviné |
| `name` | str canonique | doit matcher `^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$` ; extraction §3.3 |
| `label_fr` | str \| null | libellé français déplacé depuis `name`/`description_fr` quand il y était |
| `description` | str \| null | verbatim si présente |
| `parameters` | objet \| liste | forme d'origine préservée (dict 381+288, list 150+34 à la source) ; `{}` seulement pour la reconstruction agent_045, avec marqueur §5 |
| `approval` | str \| null | valeur d'origine verbatim ; `approval_required: true/false` → `"required"`/`"none"` + original dans `extra` |
| `engine` | str \| null | depuis `engine` ou alias `moteur` |
| `status` | str \| null | depuis `status` ou alias `state` ; les deux présents et différents = échec |
| `ai_tool_raw` | str | valeur d'origine verbatim du nom d'outil, toujours présente (égale à `name` si déjà canonique) |
| `extra` | objet | toute autre clé de l'item, verbatim |

### 2.3 Sérialisation déterministe

UTF-8, indent 2, clés dans l'ordre du §2.1/§2.2 (pas d'ordre alphabétique),
newline final, aucun tri des listes sauf `tools` (§2.1) et `feature_ids`
(ordre slice). Objectif : diffs relisibles et migration idempotente — un
second passage sur un fichier v1 ne produit aucun diff.

## 3. Alias : table de correspondance complète

### 3.1 Clés de tête

| Source | Occurrences | Cible v1 | Transformation |
|---|---|---|---|
| `skill` + `skill2` (str) | 22 | `skills` | `[skill, skill2]` |
| `skills_lus` / `skills_read` | agents 036, 037 | `skills` | valeur reprise + provenance notée dans `extra` |
| `note` / `notes` / `note_fr` / `notes_fr` | 32 / 20 / 3 / 1 | `notes` | str → liste à 1 ; liste inchangée |
| `rules` / `regles` | 46 / 6 | `rules` | type préservé ; str (agent_024) → liste à 1 |
| `domain` / `domaine` | 44 / 1 | `domain` | verbatim |
| `domains` (liste) | 1 | `extra.domains`, `domain: null` | pas de premier élément choisi arbitrairement |
| `ids` / `feature_ids` | 17 / 2 | `feature_ids` | verbatim, dédupliqué |
| `security` / `security_notes` / `security_note` | 6 / 5 / 1 | `security` | str → liste à 1 ; dict → élément unique |
| `non_verifie` / `not_verified` / `unverified` | 3 / 1 / 1 | `unverified` | str → liste à 1 |
| `constraints` / `contraintes` | — / 9 (dans `ai_tool`) | `constraints` | type préservé |
| `tests` | rares | `tests` | verbatim |

Règle d'échec : si deux alias d'une même cible coexistent dans un fichier
(0 cas aujourd'hui, revérifié §1), ou si la cible canonique coexiste avec un
alias, le script s'arrête sur ce fichier et le rapporte. Aucune fusion
silencieuse, aucun écrasement.

### 3.2 `tools` / `features` → `tools[]` + `feature_ids`

- `tools` dict indexé par id (agents 054, 055, 111, 112) → liste,
  `feature_id` = clé convertie en int ; si l'item porte déjà un
  `feature_id` différent de la clé : échec.
- `features[]` int → alimente `feature_ids` (pas d'item `tools` inventé).
- `features[]` dict → item `tools` : son `ai_tool` dict (151 cas, 6 variantes
  de clés) devient l'item ; `contraintes` → `constraints`, `moteur` →
  `engine`, `description_fr` → `label_fr` (ou `description` si c'est une
  description, à trancher par le script sur le nom de clé seul :
  `description_fr` → `label_fr`, `description` → `description`).
- `features[]` dict sans `ai_tool` (35 cas) → item avec `name` extrait selon
  §3.3 si un nom canonique est présent quelque part dans l'item, sinon
  l'item part en `extra.features_sans_outil` verbatim et `feature_id`
  rejoint `feature_ids` — on n'invente pas de nom d'outil.
- Un même `feature_id` peut légitimement porter plusieurs outils (940 items,
  774 `feature_id` uniques) : pas de déduplication par `feature_id`.
  Déduplication seulement si deux items sont strictement identiques après
  normalisation (et le journal le signale).

### 3.3 Noms d'outils (`name`) et alias d'item

Ordre d'extraction du nom canonique, premier succès retenu, tout le reste
conservé (`ai_tool_raw` + `extra`) :

1. `name` déjà canonique (regex §2.2) → `name`.
2. `name` absent (agents 017, 069) → `name` = `tool`.
3. `name` = libellé français (53 cas) → libellé vers `label_fr`,
   `name` = valeur canonique de `ai_tool` (str) ou `tool`.
4. `name` annoté (agent_092, 6 cas ; agent_051, 8 cas dans
   `features[].ai_tool.name`) → outil canonique extrait, annotation
   verbatim dans `extra.ai_tool_note`, brut dans `ai_tool_raw`.
5. Segment numérique (`yourcut.animation.2d` / `.3d`, agent_039) :
   **décision humaine requise avant migration** — proposition
   `yourcut.animation_2d` / `yourcut.animation_3d` avec alias consigné ici ;
   à défaut de validation, `name` garde la forme brute, le validateur la
   signale en avertissement `a_trancher`, pas en échec bloquant des autres
   fichiers.
6. Aucune forme canonique extractible → échec du fichier, rapporté, jamais
   de nom inventé.

Alias d'item : `params` → `parameters` (322 cas) ; `approval_required`
(bool) → `approval` `"required"`/`"none"` + original dans `extra` (29 cas) ;
`state` → `status` (70 cas, échec si `status` présent et différent) ;
`contraintes` → `constraints`, `moteur` → `engine` (9 cas chacun).
Toute autre clé d'item (49 variantes d'item au total) → `extra` de l'item.

## 4. `extra` : préservation sans perte

- **Contenu** : toute clé de tête non listée au §2.1 et non alias du §3.1
  (~50 clés rares sur 75 : `branched`, `zone`, `style`, `qa`, `commit`,
  `planner`…) part dans `extra` de tête, **verbatim** : même nom, même
  valeur, même type, imbrication intacte. Idem au niveau item.
- **Interdits** : renommer, traduire, tronquer, réordonner les listes
  internes, ou « nettoyer » une valeur dans `extra`. `extra` est un coffre,
  pas une poubelle interprétée.
- **Collision** : si une clé destinée à `extra` y existe déjà (fichier déjà
  partiellement migré), échec — sauf si les valeurs sont profondément
  égales (idempotence).
- **Promotion future** : un second passage humain pourra promouvoir les
  `extra` récurrents en clés canoniques v2 ; la v1 ne promeut rien au-delà
  des alias du §3.
- **Preuve de non-perte** (contrôle §6) : pour chaque fichier,
  `clés d'origine ⊆ clés canoniques produites ∪ alias consommés ∪ extra`,
  et chaque valeur dans `extra` est profondément égale à l'originale.
  `ai_tool_raw` + `extra` suffisent à régénérer l'original (test de
  reconstruction inverse, §6).

## 5. `agent_045` : reconstruction sans invention

Seul dossier sans `spec.json` (contient `text_overlays.py`,
`test_text_overlays.py`, `__pycache__` ; pas d'`__init__.py`). Tout est
reconstructible par transcription, rien n'est inventé :

Sources : slice 45 de `slices-150.json` (skills `video-sound-design` +
`critic-loop`, ids 388–396, domaine « 8. Titres, textes et typographie »),
rapport `docs/catalogue/agents/agent-45.json` (9 lignes, outils déjà
canoniques — revérifié le 2026-12-21), en-tête de `text_overlays.py`
(documente ids 388–396).

| id | `name` (transcrit du rapport) | `status` (transcrit) |
|---|---|---|
| 388 | `yourcut.text.add_credits_roll` | `codee_non_prouvee` |
| 389 | `yourcut.text.add_credits` | `codee_non_prouvee` |
| 390 | `yourcut.text.add_lower_third` | `codee_non_prouvee` |
| 391 | `yourcut.text.add_annotation` | `a_creer` |
| 392 | `yourcut.text.add_speech_bubble` | `a_creer` |
| 393 | `yourcut.text.add_caption` | `codee_non_prouvee` |
| 394 | `yourcut.text.add_text_2d` | `codee_non_prouvee` |
| 395 | `yourcut.text.add_text_3d` | `a_creer` |
| 396 | `yourcut.text.choose_font` | `codee_non_prouvee` |

Règles de reconstruction :

- Enveloppe v1 complète : `agent: 45`, `domain` et `skills` de la slice,
  `feature_ids: [388..396]`, `module: "text_overlays.py"`,
  `notes/rules/constraints/security/unverified: []`, `tests: null`.
- Chaque item : `feature_id`, `name`, `status` transcrits ;
  `label_fr` = nom français de la slice ; `description`, `approval`,
  `engine` = `null` ; `ai_tool_raw` = `name`.
- **Paramètres non inventés** : `parameters: {}` et marqueur
  `extra.parameters_status: "non_specifie"` sur chaque item, jusqu'à ce
  qu'un humain ou le branchement MCP les spécifie.
- Marqueur de tête : `extra.reconstructed: true` +
  `extra.reconstructed_from: ["slices-150.json#45", "agents/agent-45.json",
  "text_overlays.py"]`.
- L'ajout éventuel d'`__init__.py` est une décision séparée, hors de cette
  reconstruction.
- Rollback spécifique : ce fichier étant une création, le rollback le
  supprime (§7) — il n'existait pas dans le manifeste-avant.

## 6. Validation

Trois temps, tous obligatoires ; un seul échec = pas d'écriture (dry-run)
ou rollback (§7). Le script de migration est **dry-run par défaut**,
écriture seulement avec `--apply` (`plan-normalisation.md` §4).

### 6.1 Avant (entrée)

1. Gel : aucun agent n'écrit dans `docs/catalogue/` ni `yourcut/catalogue/`
   pendant la migration ; zones annoncées réservées.
2. Manifeste-avant : `{chemin: sha256, taille}` des 149 spec (+ les 150
   rapports si la migration `ai_tool` est couplée), ensemble des ids par
   agent, multiset des clés de tête, multiset des tokens `yourcut.*`.
   Écrit hors des zones migrées (ex. `docs/catalogue/migration/`).
3. Sauvegarde : archive tar des deux dossiers + sha256 de l'archive,
   vérifiée par relecture. Indispensable : les deux dossiers sont **non
   suivis par git** (`git ls-files` = 0), il n'y a pas de filet git.
4. Dry-run complet : transformations calculées en mémoire ; échec si cible
   existante, alias co-présents, id dupliqué/absent, nom d'outil non
   décomposable (§3.3.6), clé inconnue non routée vers `extra`.
   Diff résumé imprimé et relu avant `--apply`.

### 6.2 Pendant (par fichier)

Écriture dans un temporaire du même dossier → validation JSON + schéma v1
(§2 : clés exactes, types, regex des noms, `agent` = numéro du dossier) →
remplacement atomique (`os.replace`). Un fichier à la fois, journal par
fichier (avant/après sha256, alias consommés, clés parties en `extra`).

### 6.3 Après (invariants, tous doivent passer)

- 150 dossiers `agent_NNN`, **150 `spec.json`** (149 migrés + agent_045
  reconstruit), 0 fichier v0 restant (`schema_version: 1` partout).
- Ids : chaque `feature_ids` correspond à sa slice dans `slices-150.json` ;
  union = ids attendus, aucun doublon inter-agents créé par la migration.
- Non-perte : pour chaque fichier, couverture des clés d'origine (§4),
  valeurs `extra` profondément égales, `ai_tool_raw` égal à la valeur
  d'origine du manifeste, multiset des tokens `yourcut.*` préservé (hors
  alias `animation_2d/3d` si validé et consigné).
- Reconstruction inverse : `ai_tool_raw` + `extra` + table d'alias
  régénèrent l'original — testé sur échantillon et compté sur le total.
- Idempotence : relancer le script en dry-run sur l'arbre migré produit
  0 diff.
- Cohérence lecteurs (si migration couplée aux rapports) :
  `queue_manager.py` → 150 done / 0 missing / 0 invalid ;
  `build_matrix.py` → 1320 classifiées, diff de `MATRICE-1320.md` limité
  aux cellules `ai_tool` normalisées. **Attention** : ces deux scripts
  écrivent (`queue.json`, `MATRICE-1320.md`) — ne les lancer que dans la
  fenêtre de migration, jamais « pour voir ».
- Manifeste-après + journal archivés avec le manifeste-avant.

### 6.4 Validateur permanent

Après migration, le schéma §2 devient un validateur exécutable (CI ou
pré-commit) : clés de tête exactes, types, regex `name`, `agent` = dossier,
`feature_ids` ⊆ slice, `extra` objet. Sans lui, la cause racine (aucun
schéma imposé) recrée les variantes. Le validateur n'est **pas** implémenté
par ce document — c'est l'étape suivante, après décision d'appliquer.

## 7. Rollback

Déclencheurs : tout échec §6.2/§6.3, interruption du script, ou décision
humaine d'abandonner avant clôture.

Procédure, dans l'ordre :

1. Arrêter le script ; ne rien relancer « pour finir » un état à moitié
   migré.
2. Restaurer depuis l'archive tar du §6.1.3 (état exact d'avant, y compris
   l'absence de `agent_045/spec.json` : le fichier créé est supprimé par la
   restauration, pas conservé).
3. Si la migration des rapports était couplée : inverser aussi les 20
   renommages `agent-NNN.json` → noms d'origine (table
   `plan-normalisation.md` §3.1) — l'archive les couvre si elle incluait
   `docs/catalogue/agents/`.
4. Revérifier : sha256 de chaque fichier restauré = manifeste-avant,
   compte de fichiers = avant (149 spec), aucun temporaire résiduel.
   Tant que cette vérification n'est pas verte, le rollback n'est pas
   terminé et le gel (§6.1.1) reste en place.
5. Journaliser la cause d'échec et l'état restauré ; corriger le script ou
   la décision bloquante (ex. alias `animation_2d/3d`) avant toute nouvelle
   tentative — pas de retry à l'identique.

Garanties et limites : le rollback est total tant que manifeste-avant et
archive sont conservés ; il ne dépend pas de git (dossiers non suivis).
Après clôture (§6.3 vert + manifestes archivés), décider explicitement de
suivre ou non les deux dossiers dans git — hors périmètre de la migration.
Conserver archive + manifestes au moins jusqu'à cette décision.

## 8. Décisions humaines requises avant `--apply`

1. Alias `yourcut.animation.2d/.3d` → `animation_2d/3d` (§3.3.5), ou
   maintien en `a_trancher`.
2. `rules`/`constraints` dict : type préservé (recommandation de ce plan)
   ou conversion forcée en liste — la conversion perdrait la structure.
3. `approval` : les valeurs existantes sont reprises verbatim ; fixer
   l'énumération canonique (`required`/`none`/autres) est une décision v1.1,
   pas un prérequis.
4. `__init__.py` pour `agent_045` : oui/non, séparément (§5).
5. Coupler ou non la migration des rapports (`ai_tool`, renommages) à celle
   des spec — les invariants §6.3 couvrent les deux cas.

## 9. Non-vérifié / hors périmètre

- Vérité sémantique des `status`, `evidence`, paramètres : seul le format
  est normalisé, pas le contenu.
- Existence des outils nommés dans le registre MCP YourCut : « canonique »
  = forme du nom, pas existence. Chantier suivant logique.
- Aucun script de migration ni validateur n'existe encore ; les contrôles
  §6 sont spécifiés, pas exécutés. Les comptes §1 et le tableau §5 ont été
  re-mesurés en lecture seule le 2026-12-21 ; le reste reprend les mesures
  de `plan-normalisation.md`.
- Références aux anciens noms hors `docs/` + `yourcut/` + `scripts/` :
  non balayées.
