# Plan de normalisation du catalogue YourCut — inventaire et migration sans perte

Date d'inventaire : 2026-12-21. **Lecture seule** : aucun renommage, aucune
modification de données, aucun commit n'ont été faits pour produire ce plan.
Seul ce fichier a été créé. Tous les comptes ci-dessous ont été mesurés par
script sur l'arbre actuel (`docs/catalogue/` + `yourcut/catalogue/`), pas repris
d'un rapport antérieur.

## 1. Cause racine (élimination d'hypothèses)

- Les 150 rapports existent, les 1320 ids sont complets et uniques : ce n'est
  **pas** une perte de données, c'est une divergence de conventions entre
  producteurs (150 agents, aucun schéma imposé ni validateur).
- `docs/catalogue/queue_manager.py:13` cherche `agent-{n:03d}.json` (paddé) :
  les 20 rapports non paddés y sont donc vus « manquants » et réattribués,
  alors que `docs/catalogue/build_matrix.py` lit `agent-*.json` (tolérant) et
  voit les 1320 lignes. Même catalogue, deux vérités selon le lecteur.
- `queue.json` actuel (88 done / 62 missing) est un instantané périmé, pas
  l'état réel : en relisant les fichiers, les ids de chaque rapport
  correspondent exactement à sa slice dans `slices-150.json` pour **150/150**
  agents. Après renommage, `queue_manager.py` doit donc afficher 150 done /
  0 missing / 0 invalid — c'est le test de non-régression principal.
- `docs/catalogue/` et `yourcut/catalogue/` sont **non suivis par git**
  (`git ls-files` = 0 pour les deux, `git status` = `??`). Il n'y a donc ni
  historique ni filet : la migration doit commencer par un manifeste SHA-256
  et une sauvegarde, et un renommage est un simple `mv` (pas de `git mv`).

## 2. Inventaire exact

### 2.1 Rapports agents — `docs/catalogue/agents/`

| Mesure | Valeur vérifiée |
|---|---|
| Fichiers | 150 (agents 1–150, aucun manquant, aucun doublon de numéro) |
| Noms paddés `agent-NNN.json` | 130 |
| **Noms non paddés** | **20** (liste §3.1), aucune cible paddée n'existe déjà → zéro collision |
| Lignes totales | 1320 (120 fichiers × 9 lignes + 30 × 8) |
| ids | 1–1320, uniques, sans trou ; chaque rapport = sa slice `slices-150.json` |
| Schéma des lignes | **1 seule variante** : `id, domain, name, status, evidence, ai_tool, next_action, created_files` (types homogènes : `id` int, `created_files` liste, reste str) |
| Statuts | `codee_non_prouvee` 850, `a_creer` 316, `moteur_separe` 79, `materiel_cloud_licence` 52, `disponible_prouvee_ia` 23 |
| Références textuelles aux 20 anciens noms | 167 occurrences dans `docs/`+`yourcut/`+`scripts/` : 133 dans `created_files` des rapports concernés eux-mêmes, 34 externes (rapports QA/checkpoint/synthèse datés, 1 commentaire dans `yourcut/catalogue/agent_089/video_codecs.py`) |

### 2.2 `ai_tool` dans les rapports (1320 lignes)

Définition canonique retenue : un seul outil,
`^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$`.

| Classe | Lignes |
|---|---|
| Canonique | 1224 (1091 valeurs distinctes ; réutilisations légitimes, ex. `yourcut.qa_report` ×16, `yourcut.render_create` ×13) |
| **Non canonique / composite** | **96 lignes, 96 valeurs distinctes, 19 fichiers** |
| Total distinct | 1187 valeurs |

Décomposition des 96 (catégories exclusives, par priorité) :

| Catégorie | Lignes | Exemples (id) |
|---|---|---|
| Composite ≥ 2 outils nommés (`+`, `/`, `;`, alias) | 31 | id 10 `…template_list + …create_from_template` ; id 1007 (4 outils) ; id 2 alias proposé |
| Outil unique + annotation entre parenthèses | 29 | id 19 `(proposé)`, id 25 `(existant)`, id 33 `(propose, bloque sans compte)` |
| Outil + paramètre `clé=valeur` | 23 | id 21–24 `workspace_mode_set mode=…`, id 118–120 `track_add (kind=…)`, id 819 `project_create (width=1920,height=1080)` |
| Slash `get/set` ou suffixe relatif | 11 | id 18 `workspace_layout_get/set`, id 705 `library.templates.list / .apply` |
| Segment numérique | 2 | id 342 `yourcut.animation.2d`, id 343 `yourcut.animation.3d` |

Marqueurs (chevauchants) : espace 94, parenthèse 76, slash 34, `=` 30,
virgule 24, `;` 8, `+` 7. Aucune valeur sans préfixe `yourcut.`.
Fichiers les plus touchés : agent-003, agent-004, agent-094, agent-150,
agent-90, agent-98 (9 lignes chacun), agent-51 (8), agent-081 (7).
Tokens `yourcut.*` par ligne non canonique : 1 token ×65, 2 ×28, 3 ×2, 4 ×1.

### 2.3 `spec.json` — `yourcut/catalogue/agent_*/spec.json`

| Mesure | Valeur vérifiée |
|---|---|
| Dossiers `agent_NNN` | 150, tous paddés |
| **Sans `spec.json`** | **1 : `agent_045`** (contient `text_overlays.py`, `test_text_overlays.py`, `__pycache__` ; pas d'`__init__.py`) |
| spec.json agents | 149 (+1 hors agents : `p1_connexion/spec.json`, schéma étranger, à exclure de cette normalisation) |
| **Variantes de schéma (jeu de clés de tête)** | **88 variantes** pour 149 fichiers ; 68 variantes n'apparaissent qu'une fois ; la plus fréquente (`agent, features, note, skills`) ne couvre que 8 fichiers |
| Clés de tête distinctes | 75 ; seule `agent` (int, = numéro du dossier) est présente partout (149/149) |
| `skills` (liste) 124 · `skill`+`skill2` (str) 22 · ni l'un ni l'autre 3 (agents 18, 36, 37) | jamais les deux formes ensemble |
| `tools` présent 106 (102 listes + 4 dicts indexés par feature_id : agents 054, 055, 111, 112) · `features` présent 35 · les deux 1 · ni l'un ni l'autre 9 (36, 88, 103, 106, 129, 136, 142, 146, 150) | |
| Alias de clés (jamais co-présents dans un même fichier) | `note` 32 / `notes` 20 / `note_fr` 3 / `notes_fr` 1 ; `rules` 46 / `regles` 6 ; `domain` 44 / `domaine` 1 / `domains` 1 ; `ids` 17 / `feature_ids` 2 ; `security` 6 / `security_notes` 5 / `security_note` 1 ; `non_verifie` 3 / `not_verified` 1 / `unverified` 1 |
| Types instables pour une même clé | `rules` dict 16 / list 29 / str 1 ; `constraints` dict 10 / list 3 ; `notes` str 18 / list 2 ; `tools` list 102 / dict 4 |
| `features[]` | 311 items, 9 variantes d'item (125 simples int, 151 avec `ai_tool` **dict**, 35 sans `ai_tool`) ; ids couverts 311, de 27 à 1276 |
| `tools[]` | 940 items (905 en listes + 35 en dicts), 49 variantes d'item ; `feature_id` présent 785 (774 uniques) |
| `ai_tool` profond dans les spec | 186 occurrences : 151 dicts `{name, parameters, approval, engine, …}` (6 variantes de clés ; alias FR `contraintes`/`moteur` ×9) dans `features[]`, 35 chaînes toutes canoniques dans `tools[]` |
| Noms d'outils non canoniques dans les spec | `features[].ai_tool.name` : 8/151 (tous agent_051, ex. `yourcut.color_update sections.hsl (propose)`) ; `tools[].name` : 79/940, dont 18 absents (agents 017, 069 : le nom est dans `tool`), 53 libellés français de fonctionnalité (agents 016, 024, 029, 032, 095, 119 : le vrai outil est dans `ai_tool`/`tool`), 6 annotés (agent_092), 2 segments numériques (agent_039) |
| `params` vs `parameters` | `params` 322 items (dict 288 / list 34), `parameters` 531 (dict 381 / list 150) ; `approval` 902 vs `approval_required` (bool) 29 ; `status` 188 vs `state` 70 |

### 2.4 `agent_045` — reconstructible sans invention

- Slice 45 (`slices-150.json`) : skills `video-sound-design` + `critic-loop`,
  ids 388–396, domaine « 8. Titres, textes et typographie ».
- Rapport `agent-45.json` : 9 lignes, outils déjà canoniques
  (`yourcut.text.add_credits_roll`, `add_credits`, `add_lower_third`,
  `add_annotation`, `add_speech_bubble`, `add_caption`, `add_text_2d`,
  `add_text_3d`, `choose_font`), statuts par ligne, `created_files` pointant
  sur `text_overlays.py` + son test.
- Le module existe et documente ids 388–396. Il ne manque que le `spec.json`
  (et éventuellement `__init__.py`, présent chez la plupart des voisins).
  Reconstruction = transcription slice + rapport, marquée
  `"reconstructed": true`, paramètres **non inventés**
  (`parameters: {}`, `parameters_status: "non_specifie"`).

## 3. Plan de normalisation sans perte

Principe directeur : **rien n'est jeté**. Toute valeur d'origine est conservée
verbatim (`ai_tool_raw`, `extra{}` pour les clés inconnues), la forme canonique
est ajoutée à côté. La migration est réversible tant que le manifeste
avant/après (§4) est conservé.

### 3.1 Renommages (20, zéro collision vérifiée)

`agent-18→agent-018`, `agent-22→agent-022`, `agent-43→agent-043`,
`agent-44→agent-044`, `agent-45→agent-045`, `agent-51→agent-051`,
`agent-55→agent-055`, `agent-63→agent-063`, `agent-86→agent-086`,
`agent-87→agent-087`, `agent-88→agent-088`, `agent-89→agent-089`,
`agent-90→agent-090`, `agent-91→agent-091`, `agent-92→agent-092`,
`agent-93→agent-093`, `agent-95→agent-095`, `agent-97→agent-097`,
`agent-98→agent-098`, `agent-99→agent-099` (tous dans `docs/catalogue/agents/`).

- Étape A (renommage seul) : contenu inchangé → SHA-256 de chaque fichier
  **identique avant/après**, seul le chemin change dans le manifeste.
- Étape B (pointeurs vivants) : mettre à jour les 133 occurrences dans
  `created_files` des 20 rapports (auto-références) ; SHA changent alors de
  façon contrôlée, diff limité à ces chaînes (vérifié par diff textuel).
- Les 34 mentions externes sont dans des rapports datés (QA, checkpoint,
  synthèse) : les laisser comme instantanés historiques, la table ci-dessus
  sert de correspondance. Ne pas réécrire l'historique.

### 3.2 Mapping `ai_tool` (rapports : 96 lignes ; spec : 8 noms)

Chaque ligne garde ses 8 champs et gagne :

```json
"ai_tool": "<premier outil canonique>",
"ai_tools": ["<tous les outils canoniques, ordre d'origine>"],
"ai_tool_params": {"mode": "fullscreen"},
"ai_tool_note": "proposé",
"ai_tool_raw": "<valeur d'origine verbatim>"
```

Règles par catégorie (§2.2) :

1. **Composite** (31) : découper sur `+`, `/`, `;` au niveau supérieur ;
   chaque token `yourcut.*` → un élément de `ai_tools` ; les mentions
   « alias proposé de », « existant », « lecture via » → `ai_tool_note`
   (la relation alias/existant n'est pas perdue, elle n'est juste plus
   encodée dans le nom).
2. **Annotation** (29) : outil → `ai_tool`, texte entre parenthèses →
   `ai_tool_note` verbatim (inclut `bloque sans compte`, `preset … a creer` :
   information de statut à ne pas jeter).
3. **Paramètre** (23) : `clé=valeur` → `ai_tool_params` (valeurs gardées en
   chaînes ; `width=1920,height=1080` → deux entrées ; `bitrate_mode=crf|cqp`
   gardé tel quel, à trancher humainement, pas par le script).
4. **Slash get/set et suffixe relatif** (11) : expansion explicite,
   `workspace_layout_get/set` → `[workspace_layout_get, workspace_layout_set]`,
   `library.templates.list / .apply` → `[library.templates.list,
   library.templates.apply]` (préfixe reconstruit, raw conservé).
5. **Segment numérique** (2) : décision à valider avant migration —
   proposition `yourcut.animation.2d → yourcut.animation_2d` (idem 3d),
   appliquée aussi dans `agent_039/spec.json`, avec alias consigné ici ;
   à défaut de validation, garder raw et marquer `ai_tool_note: "a_trancher"`.

Les 1224 lignes déjà canoniques gagnent `ai_tools: [ai_tool]` et
`ai_tool_raw` identique, pour un schéma uniforme — ou, variante plus légère,
seules les 96 lignes sont enrichies et le lecteur traite l'absence de
`ai_tools` comme `[ai_tool]`. **Recommandation : enrichir les 1320**, schéma
unique, vérification triviale.

### 3.3 Schéma canonique `spec.json` (149 + 1 reconstruit)

Enveloppe unique, clés inconnues préservées dans `extra` :

```json
{
  "schema_version": 1,
  "agent": 45,
  "domain": "8. Titres, textes et typographie",
  "skills": ["video-sound-design", "critic-loop"],
  "feature_ids": [388, 389],
  "module": "text_overlays.py",
  "tools": [{
    "feature_id": 388,
    "name": "yourcut.text.add_credits_roll",
    "label_fr": null,
    "description": null,
    "parameters": {},
    "approval": null,
    "engine": null,
    "status": null,
    "ai_tool_raw": "…",
    "extra": {}
  }],
  "notes": [], "rules": [], "constraints": [], "security": [],
  "tests": null, "extra": {}
}
```

Correspondances (toutes sans perte, alias jamais co-présents → pas de fusion
ambiguë ; en cas de co-présence future, échec du script, pas d'écrasement) :

- `skill`+`skill2` → `skills: [skill, skill2]` ; `skills_lus`/`skills_read`
  (agents 036/037, les 2 des 3 sans skills) → `skills` + note dans `extra`.
- `note`/`notes`/`note_fr`/`notes_fr` → `notes: [...]` (str → liste à 1).
- `rules`/`regles` → `rules: [...]` (dict → liste d'items `clé: valeur` ?
  non : dict conservé tel quel dans `rules` si dict, liste si liste —
  normaliser le **nom**, pas forcer le type là où le contenu diffère ;
  idem `constraints`). Seul le cas `rules` str (agent_024) → liste à 1.
- `domain`/`domaine` → `domain` ; `domains` (liste) → `domain` = premier ?
  non : `domains` → `extra.domains` + `domain: null`, pas de choix arbitraire.
- `ids`/`feature_ids` → `feature_ids`.
- `security`/`security_notes`/`security_note` → `security: [...]`.
- `non_verifie`/`not_verified`/`unverified` → `unverified: [...]`.
- `tools` dict indexé par id (4 fichiers) → liste, `feature_id` = clé (int).
- `features[]` int → `feature_ids` ; `features[]` dict → item de `tools`
  (son `ai_tool` dict devient l'item, `name` normalisé §3.2, alias FR
  `contraintes`→`constraints`, `moteur`→`engine`, `description_fr` conservé).
- `tools[]` : `params` → `parameters` ; `approval_required: bool` →
  `approval: "required"/"none"` + original dans `extra` ; `state` → `status`
  (si les deux, échec) ; libellé français dans `name` → `label_fr`, et
  `name` prend la valeur canonique de `ai_tool`/`tool` ; `name` absent
  (agents 017/069) → `name` = `tool`.
- Toute autre clé de tête (75 clés au total, dont ~50 rares : `branched`,
  `zone`, `style`, `qa`, `commit`, `planner`…) → `extra` verbatim.
  Aucune clé n'est supprimée ; un second passage humain pourra promouvoir
  les `extra` récurrents.

### 3.4 `agent_045/spec.json`

Créé au schéma canonique depuis slice 45 + rapport agent-045 + en-tête de
`text_overlays.py` (§2.4), `"reconstructed": true` dans `extra`, aucun
paramètre inventé. Décider séparément de l'ajout d'`__init__.py`.

## 4. Script de migration proposé (pseudo-étapes sûres)

Un seul script, idempotent, **dry-run par défaut**, écriture seulement avec
`--apply`. Aucune étape ne modifie un fichier avant que toutes les
vérifications d'entrée passent.

```
1. GEL        refuser si un processus agent écrit dans docs/catalogue ou
              yourcut/catalogue (zones réservées) ; annoncer le gel.
2. MANIFESTE  avant = {chemin: sha256, taille} pour les 150 rapports +
              149 spec ; ids_rapports = ensemble des 1320 ids ;
              ids_par_agent ; multiset des tokens yourcut.* des ai_tool ;
              multiset des clés de tête des spec. Écrire manifeste-avant.json
              HORS des zones migrées (ex. docs/catalogue/migration/).
3. SAUVEGARDE archive tar des deux dossiers (non suivis par git !) + sha256
              de l'archive, vérifiée par relecture.
4. DRY-RUN    calculer renommages (20), transformations (96 lignes,
              149 spec, 1 création) ; échouer si : cible existante, alias
              co-présents, id dupliqué/absent, ai_tool non décomposable,
              clé inconnue non routée vers extra. Imprimer le diff résumé.
5. RENOMMER   mv des 20 fichiers ; vérifier sha256 inchangés (étape A §3.1).
6. TRANSFORMER écrire chaque fichier transformé dans un temporaire du même
              dossier, valider JSON + schéma canonique, puis remplacement
              atomique (os.replace). Un fichier à la fois, journal par fichier.
7. VÉRIFIER   après = manifeste ; contrôles obligatoires, tous doivent passer :
              - 150 rapports paddés, 0 non paddé ; 150 spec agent_* ;
              - ids = 1..1320, uniques, ids_par_agent inchangés ;
              - chaque ai_tool_raw == valeur d'origine du manifeste ;
                multiset des tokens yourcut.* préservé (hors alias 2d/3d
                validé, consigné) ; 1320 ai_tool canoniques (regex §2.2) ;
              - pour chaque spec : union(clés canoniques, extra) ⊇ clés
                d'origine, valeurs extra égales verbatim ;
              - reconstruction inverse possible : raw + extra suffisent à
                régénérer l'original (test sur échantillon + compte total) ;
              - queue_manager.py → 150 done / 0 missing / 0 invalid ;
              - build_matrix.py → 1320 classifiées, 0 manquante, et diff de
                MATRICE-1320.md limité aux 96 cellules ai_tool normalisées.
8. ROLLBACK   si un contrôle échoue : restaurer depuis l'archive de l'étape 3,
              revérifier les sha256 du manifeste-avant, ne rien laisser
              à moitié migré.
9. CLÔTURE    manifeste-après.json + journal ; proposer le commit (les deux
              dossiers étant non suivis, décider explicitement de les suivre
              ou non — hors périmètre de la migration elle-même).
```

Points de vigilance :

- Ne jamais lancer `queue_manager.py`/`build_matrix.py` « pour voir » avant
  la migration sans noter qu'ils **écrivent** (`queue.json`, `MATRICE-1320.md`).
- `p1_connexion/spec.json` et les dossiers `p0_*`/`p1_*` sont hors périmètre :
  schéma différent, ne pas les faire entrer dans le schéma agent.
- Les décisions humaines requises avant `--apply` : alias `animation_2d/3d`
  (§3.2.5), `bitrate_mode=crf|cqp` (id 856), enrichir 1320 lignes ou 96
  (§3.2, recommandation : 1320), `__init__.py` pour agent_045.
- Après migration, ajouter un validateur (regex noms + schéma + ids) en CI
  ou en pré-commit, sinon les 150 prochains agents recréeront 88 variantes :
  la cause racine est l'absence de schéma imposé, pas les agents.

## 5. Non-vérifié / hors périmètre

- Contenu sémantique des preuves (`evidence`) et vérité des statuts : non
  audités ici, seul le format l'a été.
- Existence réelle des 1091 outils canoniques distincts dans le MCP YourCut
  (registre d'outils) : non confrontée ; « canonique » ici = forme du nom,
  pas existence. C'est le chantier suivant logique.
- Références aux anciens noms hors `docs/`+`yourcut/`+`scripts/` (craft/,
  historique git, liens externes) : non balayées.
