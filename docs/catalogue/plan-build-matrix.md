# Plan de durcissement — `docs/catalogue/build_matrix.py`

- Date : 2026-12-21. Périmètre de ce plan : ce fichier uniquement. Aucun code modifié,
  aucun commit, aucun déploiement MCP, `build_matrix.py` et `queue_manager.py` **non
  exécutés** (ils écrivent `MATRICE-1320.md` / `managers/queue.json`).
- Méthode (skill `root-cause-debugger`) : état réel mesuré en lecture seule, puis
  reproduction isolée de chaque mécanisme défaillant sur entrées synthétiques
  (copie de la logique des lignes citées, aucune écriture dans le dépôt).
- Références lignes : `build_matrix.py` actuel, 49 lignes,
  SHA256 `f73651e89b84cfcde676474d36ecbd296d89074099261d96d2984bda0df17e7d`.

## 1. État prouvé au 2026-12-21 (données saines, garde-fous absents)

Mesuré en lecture seule sur l'arbre actuel — le catalogue 150/150 est complet et
cohérent, mais **rien dans le script ne le prouve** : c'est un constat externe.

| Mesure | Résultat |
|---|---|
| Fichiers `agents/agent-*.json` | 150, numéros 1–150 uniques, aucun manquant |
| Noms non paddés sur 3 chiffres | **20** : 18, 22, 43, 44, 45, 51, 55, 63, 86–93, 95, 97, 98, 99 |
| Lignes agents | 1320, ids 1–1320 uniques, 0 doublon, 0 hors plage, 0 manquant |
| Schéma des lignes | 1 seule forme : `{ai_tool, created_files, domain, evidence, id, name, next_action, status}`, tous `id` en `int`, champs texte non vides |
| Statuts | 5 valeurs seulement : `codee_non_prouvee` 850, `a_creer` 316, `moteur_separe` 79, `materiel_cloud_licence` 52, `disponible_prouvee_ia` 23 |
| Concordance `slices-150.json` | 150 agents, 1320 features uniques 1–1320, 30 domaines ; `name`/`domain` des lignes = slices (0 écart) ; chaque fichier contient exactement les ids de sa tranche (0 écart d'affectation) |
| Clés JSON dupliquées / BOM | 0 / 0 |
| `MATRICE-1320.md` | 1320 lignes de données, ids uniques 1–1320, SHA source présent et exact, SHA256 matrice `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521` (= checkpoint) |
| Tests de `build_matrix.py` | **aucun** trouvé dans le dépôt (hors `.cache/`) |

Conséquence : le durcissement peut être fait **sans changer les données** ; toute
validation stricte ci-dessous passe sur l'état actuel, sauf le padding des noms
(20 fichiers) et la question « sans perte » (§2.6).

## 2. Constats prouvés (fichier/ligne, reproduction)

### 2.1 P0 — Doublons écrasés silencieusement, provenance perdue

- `build_matrix.py:20` `entries[int(r["id"])] = r` : un id en double, intra- ou
  inter-fichier, écrase le précédent sans trace. Reproduit : `agent-001.json`
  (`id 1, a_creer`) + `agent-18.json` (`id 1, disponible_prouvee_ia`) →
  résultat `disponible_prouvee_ia`, `invalid=[]`, exit 0 si le reste est complet.
  Même chose pour `slices-150.json` à la ligne 12 (`expected[f["id"]] = …`) :
  une feature dupliquée dans les slices remplace nom/domaine/agent en silence.
- Le gagnant dépend du tri **lexical** ligne 15 (`sorted(glob(...))`) : les noms
  non paddés trient après les paddés et après `agent-100.json`
  (`agent-018 < agent-099 < agent-100 < agent-18 < agent-99`, reproduit).
  En cas de doublon, c'est donc précisément un fichier mal nommé qui gagne.
- Aucune provenance conservée (`entries` ne garde pas le fichier source) :
  impossible de diagnostiquer après coup quel rapport a fourni une ligne.
- Même famille : clés JSON dupliquées dans un objet (`{"id":1,"id":2}`) —
  `json.loads` lignes 8/17 garde la dernière, en silence (0 cas actuel).

### 2.2 P0 — Aucune validation d'inventaire ni d'affectation agent

- Ligne 15 : le glob `agent-*.json` accepte tout nom (`agent-151.json`,
  `agent-x.json`, `agent-001.json` en double de tranche…) et ne vérifie ni le
  nombre de fichiers (150), ni le numéro d'agent du nom, ni que les ids d'un
  fichier sont ceux de sa tranche dans `slices-150.json`. Un fichier surnuméraire
  ne contenant que des doublons est invisible (cf. 2.1) ; un fichier vide
  surnuméraire aussi.
- Divergence déjà réelle avec l'outil voisin : `queue_manager.py:13` cherche
  `agent-{n:03d}.json` (paddé). Les 20 fichiers non paddés y sont donc
  « manquants » à chaque relance, alors que `build_matrix.py` les voit.
  `managers/queue.json` actuel (88 done / 62 missing) est en plus périmé.
  Deux outils, deux définitions de « rapport présent » : cause racine des
  comptages contradictoires déjà notés dans `qa-001-030.md:81-86`,
  `qa-061-090.md:72`, `qa-091-120.md:98-120`.

### 2.3 P0 — Ids non validés : coercition `int()`, hors plage invisibles

- Ligne 20 `int(r["id"])` accepte en silence (reproduit) : `true` → 1,
  `1.9` → 1, `"7"` → 7, `" 7 "` → 7. Un id fautif peut donc **voler la ligne
  d'une autre fonctionnalité** au lieu d'être rejeté.
- Aucun contrôle de plage : ids `0`, `-5`, `1321` sont stockés puis jamais lus
  (boucle `range(1, 1321)` ligne 28) — invisibles dans la matrice, le rapport
  et le code de sortie. Idem côté slices : une feature id > 1320 est ignorée ;
  une feature manquante fait planter ligne 29 (`expected[fid]` → `KeyError`,
  traceback, exit 1, aucun rapport) au lieu d'une erreur propre.
- Le total 1320 est codé en dur lignes 28 et 47, jamais confronté au contenu
  réel de `slices-150.json` (ni 150 agents, ni unicité des agents/features,
  ni format des domaines — ligne 43 `int(d.split('.')[0])` plante sur un
  domaine sans préfixe numérique, reproduit).

### 2.4 P0 — Schéma et statuts non validés

- Ligne 18 : trois formes acceptées sans le dire (liste, `{"features": […]}`,
  `{"entries": […]}`) ; un dict sans ces clés (`{}`, `{"autre": []}`) donne
  `rows = []` **sans erreur** (reproduit) — le fichier paraît valide, ses ids
  ressortent seulement comme « manquants ». À l'inverse `"texte"`, `42`,
  `null`, `[1, 2]` tombent dans `invalid` avec des messages Python bruts.
- Ligne 35 : aucun vocabulaire de statuts. Reproduit : statut absent →
  `inconnu` inventé, `""`, `None`, `42`, `STATUT_INVENTE`, `"a_creer "`
  (espace) passent tous ; pire, un statut non-`str` mélangé aux autres fait
  planter `sorted(statuses.items())` ligne 42 (`TypeError`, reproduit) —
  crash avant écriture, sans rapport. Le vocabulaire réel (5 statuts, §1) et
  le statut synthétique `en_attente_agent` (ligne 33, réservé aux absents)
  ne sont définis nulle part dans le code.
- Lignes 36–38 : `evidence`/`ai_tool`/`next_action` absents → `""` silencieux ;
  non-`str` → `str(...)` (repr de liste/dict dans la matrice) ; vides acceptés.
  `name`/`domain` des lignes ne sont jamais confrontés aux slices (la matrice
  affiche ceux des slices, ligne 41) : une divergence passerait inaperçue.
  `created_files` est ignoré sans le dire (cf. 2.6).

### 2.5 P1 — Ingestion partielle et écriture avant validation (fail-open)

- Lignes 16–22 : si une ligne d'un fichier est fautive, les lignes **avant**
  l'erreur sont conservées, celles **après** sont perdues, le fichier est
  marqué invalide (reproduit : id `"abc"` en 2e position → id 1 gardé, id 2
  perdu). État hybride, ni tout ni rien.
- Ligne 46 : `MATRICE-1320.md` est **toujours réécrite**, même avec des
  manquants/invalides (exit 2 seulement après, ligne 49) : une régénération
  sur sources incomplètes écrase une bonne matrice par une matrice dégradée.
  C'est exactement le risque documenté dans `qa-031-060.md:15,69` (instantané
  périmé depuis, sources restaurées, mais le mécanisme reste).
- Écriture non atomique (`write_text` direct ligne 46) : crash/coupure pendant
  l'écriture = matrice tronquée. Aucun `encoding=`/`newline=` lignes 8, 17, 46 :
  dépend de la locale (accents FR ; risque réel sous Windows/cp1252).
- Provenance incomplète : seul le SHA du catalogue source est émis (ligne 25),
  pas ceux de `slices-150.json` ni des 150 rapports ; impossible de prouver
  de quel instantané d'entrées une matrice vient (agents parallèles écrivant
  pendant la lecture = instantané mixte non détecté).
- Erreurs seulement dans le JSON stdout (lignes 47–48), exit 2 confond
  manquants et invalides, les crashs (lignes 7, 8, 29, 42, 43) sortent en
  traceback exit 1 sans rapport structuré.

### 2.6 P1 — « Sans perte » (lignes 2, 25) est faux en trois endroits

- Troncature silencieuse à 160 caractères lignes 36/38, sans marqueur :
  **996/1320 `evidence`** (max 783 car.) et **161/1320 `next_action`**
  (max 295) sont coupées dans la matrice actuelle ; le texte complet n'est
  récupérable que depuis les JSON.
- `|` remplacé par `/` lignes 36–38, 41 : 38 `evidence` et 1 `ai_tool`
  concernés. Et l'échappement est incomplet : `status` (ligne 41), le `\n`
  dans `ai_tool`/`name`/`domain` ne sont pas neutralisés — un champ fautif
  casse le tableau Markdown (0 cas actuel : 1320 lignes × 7 cellules vérifiées).
- `created_files` (5477 entrées, 1318 lignes non vides) absent de la matrice.

## 3. Correctifs ordonnés

Ordre pensé pour ne jamais casser la matrice actuelle : contrat d'abord,
refactor à sortie identique, validation ensuite, rendu en dernier.
Chaque étape est livrable et vérifiable séparément.

### Étape 0 — Geler le contrat (décisions, aucun code)

1. Vocabulaire fermé des statuts : les 5 de §1 ; `en_attente_agent` réservé
   au script (interdit dans les JSON) ; `inconnu` supprimé.
2. Schéma d'une ligne : les 8 champs de §1, types stricts (`id` int non-bool,
   textes `str` non vides après `strip`, `created_files` liste de `str`),
   champs inconnus = erreur (ou avertissement — trancher).
3. Forme de fichier unique : liste JSON. Les formes `features`/`entries`
   (ligne 18) deviennent des erreurs explicites (0 fichier actuel concerné).
4. Nom canonique `agent-NNN.json` (3 chiffres) : renommer les 20 fichiers
   non paddés (coordination coordinateur ; `docs/catalogue/` est non suivi
   par git à ce jour, donc simple renommage), puis régénérer
   `managers/queue.json` via `queue_manager.py` et vérifier 150/150 des
   deux côtés. Ne pas « tolérer » les deux formes dans le code : une seule
   convention, rejetée sinon.
5. Trancher « sans perte » : soit la matrice cesse de le prétendre
   (en-tête ligne 25 + docstring ligne 2 corrigés, troncature marquée `…`),
   soit elle devient réellement sans perte (pas de troncature, `\|` échappé,
   `created_files` inclus ou compté). Recommandation : matrice lisible
   tronquée **avec marqueur** + JSON comme source de vérité, claim corrigé.

### Étape 1 — Refactor testable à sortie identique

6. Découper en fonctions pures (`load_slices`, `load_agents`, `validate`,
   `render`, `main(argv)`) avec racine/sortie injectables
   (`--root`, `--output`, `--check` = valider sans écrire). Prérequis des
   tests : aujourd'hui tout test exécuterait le script sur le vrai dépôt et
   écraserait la vraie matrice.
7. Test doré avant/après refactor : régénération sur l'état actuel =
   SHA256 `822684af…` inchangé (ou diff expliqué ligne à ligne si l'étape 0.5
   change le rendu).

### Étape 2 — Validation fail-closed (le cœur)

8. Inventaire : regex `^agent-(\d{3})\.json$`, ensemble des numéros =
   agents des slices (1–150) ; tout fichier `agent-*` non conforme, en trop
   ou manquant = erreur nommée.
9. Slices validées d'abord : 150 agents uniques, features = ids 1–1320
   uniques (total dérivé des slices, plus de 1320 en dur sauf assertion
   explicite du contrat), domaines au format `N. …`, `name`/`domain` non vides.
10. Par fichier : JSON strict (clés dupliquées rejetées via
    `object_pairs_hook`, `encoding="utf-8"` explicite, décision BOM :
    rejeter ou `utf-8-sig` — trancher), liste de dicts, schéma §0.2,
    statut dans le vocabulaire, `name`/`domain` égaux aux slices.
11. Ids : type `int` strict (`type(x) is int`, rejette bool/float/str),
    plage 1–1320, **unicité globale avec provenance** (erreur citant les
    deux fichiers et l'id), et égalité exacte avec la tranche de l'agent
    du nom de fichier (ni id d'un autre agent, ni id en trop/manquant).
12. Collecter **toutes** les erreurs (fichier, id, champ, attendu/reçu) au
    lieu du premier échec ou de l'ingestion partielle : un fichier fautif
    est rejeté en bloc, jamais à moitié ingéré (§2.5).
13. **Aucune écriture si erreur** (fail-closed) ; mode dégradé seulement via
    `--allow-partial` explicite, qui marque la matrice comme partielle dans
    son en-tête. Écriture atomique : fichier temporaire + `os.replace`,
    `encoding="utf-8"`, `newline="\n"`.
14. Rapport structuré conservant les clés actuelles (`total`, `classified`,
    `missing`, `invalid_files`, `statuses`) + `errors`, `duplicates`,
    `extra_ids`, `unexpected_files` ; erreurs aussi sur stderr ;
    codes de sortie distincts (0 ok, 2 validation, 1 usage/IO) et plus
    aucun traceback sur entrée fautive.
15. Provenance : en-tête matrice enrichi des SHA256 de `slices-150.json`
    et d'un condensé des 150 rapports (hash de la liste triée
    `nom:sha256`), pour détecter un instantané mixte/périmé.

### Étape 3 — Rendu sûr

16. Échapper toutes les cellules uniformément (`|` → `\|`, CR/LF → espace),
    y compris `status`, `name`, domaine ; troncature avec marqueur `…`
    et longueur annoncée, selon décision §0.5.
17. Tri des domaines robuste (clé validée à l'étape 2.9, plus de crash
    ligne 43) ; totaux triés sur vocabulaire fermé (plus de crash ligne 42).

### Étape 4 — Aligner l'outil voisin et verrouiller

18. `queue_manager.py` : réutiliser le même validateur (module partagé
    `docs/catalogue/_catalogue.py` ou import depuis `build_matrix`) pour
    qu'« agent fait » veuille dire la même chose partout ; régénérer
    `managers/queue.json` (actuellement 88/150, périmé).
19. Branchement CI/pre-commit local : `build_matrix.py --check` doit passer
    avant tout commit touchant `docs/catalogue/` ; régénération de la
    matrice dans le même commit que les JSON sources.

Hors périmètre de ce plan : contenu des classifications (QA statuts/preuves),
déploiement MCP, renommage effectif des 20 fichiers (étape 0.4, à coordonner).

## 4. Tests à ajouter

Emplacement proposé : `docs/catalogue/tests/test_build_matrix.py` (unittest,
fixtures en répertoire temporaire via `--root`, jamais le vrai dépôt).
Chaque test négatif vérifie trois choses : exit ≠ 0, erreur nommant
fichier/id/champ, **matrice préexistante inchangée** (fail-closed §2.5).

| # | Cas | Attendu |
|---|---|---|
| T1 | État actuel copié en fixture (150 fichiers, 1320 lignes) | exit 0, 1320 lignes, totaux §1, SHA doré `822684af…` (ou nouveau golden assumé) |
| T2 | Doublon d'id inter-fichiers ; intra-fichier ; dans les slices | erreur citant id + les deux provenances, aucune écriture |
| T3 | `agent-18.json` non paddé ; `agent-151.json` en trop ; fichier manquant ; `agent-x.json` | erreur d'inventaire nommée (après renommage §0.4) |
| T4 | Id d'un autre agent dans un fichier ; id manquant dans une tranche ; id en trop | erreur d'affectation (égalité de tranche) |
| T5 | Ids `true`, `1.9`, `"7"`, `0`, `-5`, `1321`, absent, `null` | rejet type/plage, aucun vol de ligne |
| T6 | Statuts : inventé, `""`, `None`, `42`, `"a_creer "`, `en_attente_agent` dans un JSON, absent | rejet vocabulaire, pas de crash `sorted` |
| T7 | Schéma : champ manquant/en trop, `evidence` vide/non-str, `created_files` non-liste, ligne non-dict, `name`/`domain` ≠ slices | erreur par champ |
| T8 | Formes `{"features":…}`, `{"entries":…}`, `{}`, `"texte"`, JSON cassé, clé dupliquée, BOM | erreur explicite, pas de `rows=[]` silencieux |
| T9 | Ligne fautive en milieu de fichier | fichier rejeté en bloc (pas d'ingestion partielle), autres erreurs quand même collectées |
| T10 | Slices : agent dupliqué, feature manquante/en trop, domaine sans préfixe numérique | erreur propre, pas de `KeyError`/traceback |
| T11 | Rendu : `\|`, `\n`, `\r` dans chaque champ ; evidence > 160 | tableau intact (7 cellules/ligne), marqueur de troncature |
| T12 | `--check` sur état valide et invalide | aucune écriture dans les deux cas, exit correct |
| T13 | `--allow-partial` avec un agent manquant | matrice écrite mais marquée partielle, `en_attente_agent` comptés, exit 2 |
| T14 | Accents/UTF-8 sous locale C (`LC_ALL=C`) | lecture/écriture correctes (encoding explicite) |
| T15 | Cohérence `queue_manager` sur même fixture (après étape 4) | mêmes agents « faits » des deux côtés, 150/150 |

## 5. Critères d'acceptation du durcissement

1. Sur l'état actuel (après renommage §0.4) : exit 0, 150/150, 1320/1320,
   totaux inchangés (§1), diff de matrice nul ou entièrement expliqué.
2. Chaque cas T2–T10 échoue proprement sans toucher la matrice existante.
3. Plus aucun chemin de code n'écrase un doublon, ne coerce un id, n'accepte
   un statut hors vocabulaire ou n'écrit une matrice dégradée par défaut.
4. `build_matrix.py --check` et `queue_manager.py` donnent le même verdict
   sur le même arbre ; `managers/queue.json` régénéré à 150/150.
5. Le claim « sans perte » est soit vrai, soit retiré des lignes 2 et 25.
