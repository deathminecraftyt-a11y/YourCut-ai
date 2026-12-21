# Audit alias `animation.2d` / `animation.3d` — recensement et options

Date : 2026-12-21. Zone exclusive de cette mission : ce fichier.
**Aucun JSON, aucun code, aucune donnée modifiés ; aucun commit/push.**
Sources lues : `ai-tool-mapping-v2.md`, `plan-normalisation.md`,
`spec-normalizer-v2.md` (dans `docs/catalogue/`), skill
`root-cause-debugger`. Recensement vérifié en lecture seule sur
`docs/catalogue/` + `yourcut/catalogue/` (grep + lecture JSON).

## 1. Correction d'identifiants (cause racine du désaccord)

La mission et `ai-tool-mapping-v2.md` (§ « Découverte corpus »)
citent les ids **337/338**. C'est une erreur de ce document, prouvée
par les données primaires :

| id | Rapport `agents/agent-039.json` | Statut | Forme |
|---|---|---|---|
| 337 | `yourcut.animation.image` | `a_creer` | canonique, aucun problème |
| 338 | `yourcut.animation.video` | `a_creer` | canonique, aucun problème |
| **342** | `yourcut.animation.2d` | `a_creer` | **segment commençant par un chiffre** |
| **343** | `yourcut.animation.3d` | `moteur_separe` | **segment commençant par un chiffre** |

`plan-normalisation.md` §2.2 cite correctement 342/343, de même que
`MATRICE-1320.md` (lignes 388–389). Toute décision ou migration
ciblant 337/338 toucherait deux outils sains et laisserait les deux
cas réels intacts : **corriger les ids dans `ai-tool-mapping-v2.md`
est requis quelle que soit l'option choisie** (non fait ici, hors
zone exclusive).

Cause racine du problème de fond (élimination d'hypothèses) : ce
n'est ni une perte de données ni un bug de parseur. La famille
`animation.*` de l'agent 039 (`text`, `image`, `video`, `shape`,
`logo`, `character`) a été prolongée par `2d`/`3d` comme segments
frères, alors que la grammaire canonique retenue
(`^yourcut\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$`,
`plan-normalisation.md` §2.2) exige une lettre en tête de chaque
segment. Aucun schéma imposé ni validateur n'a intercepté l'écart à
la production — même cause que les 88 variantes de `spec.json`
(`plan-normalisation.md` §1).

## 2. Occurrences recensées

### 2.1 Données primaires (4 occurrences, 2 outils)

| Emplacement | Valeur |
|---|---|
| `docs/catalogue/agents/agent-039.json:106` | id 342, `ai_tool: yourcut.animation.2d` |
| `docs/catalogue/agents/agent-039.json:120` | id 343, `ai_tool: yourcut.animation.3d` |
| `yourcut/catalogue/agent_039/spec.json:420` | `tools[7].name: yourcut.animation.2d` (« animation calque 2D ») |
| `yourcut/catalogue/agent_039/spec.json:491` | `tools[8].name: yourcut.animation.3d` (« Scene/titre 3D via Blender ») |

Ce sont les **seuls** segments commençant par un chiffre des 1320
`ai_tool` et des noms de spec : les autres formes 2D/3D du corpus
sont déjà en suffixe `_2d`/`_3d` canonique (rapports : ids 216/217
`transform_2d/3d`, 333/334 `element_3d_insert`/`camera_track_3d`,
371/372 `animation.skeleton_2d_fk`/`skeleton_3d_fk`, 394/395
`text.add_text_2d/3d`, 764 `composite_3d`, 766/770
`render_3d_create`/`render_preview_3d`). Aucun `yourcut.animation`
seul, aucun `yourcut.animation_2d/3d` dans les données primaires :
**aucune collision** si renommage.

Point de fragilité : les 9 items de `agent_039/spec.json` n'ont
**aucun `feature_id`** ; le lien spec ↔ ids 342/343 ne tient que par
le nom et l'ordre. Un renommage appliqué à un seul des deux fichiers
casserait ce lien sans qu'aucun contrôle d'id ne le détecte.

### 2.2 Dérivés et prototypes (états divergents selon le lecteur)

| Surface | Traitement actuel de `animation.2d/3d` |
|---|---|
| `MATRICE-1320.md:388-389` | repris verbatim, ids 342/343 |
| Mapping v1 | **tronqué en silence** : canonique `animation` pour les deux, note `.2d`/`.3d`, `ok=True` — les deux outils fusionnent en un faux canonique |
| Mapping v2 (`ai-tool-mapping-v2.md`) | `glued_suffix`, `ok=False`, reste en note ; seuls échecs du corpus (1318/1320 `ok`) ; ids cités faux (337/338, §1) |
| Spec normalizer v2 (`spec-normalizer-v2.md` §1.1, §4) | **2 outils sans nom** sur 1151 (1149 canoniques) : `name: null` marqué `extra.ai_tool_note: "a_trancher"` + `ai_tool_raw` verbatim, idempotent |
| `ai_tool_golden96` (golden.py:378-379, golden96.json) | anticipe déjà `yourcut.animation_2d/3d` comme forme normalisée des ids 342/343 |
| `resolution_matrice` (test:122) | forme **admise** (segment chiffre = bien formé), verdict `unknown_tool` — grammaire déjà divergente des deux prototypes ci-dessus |
| Tests v1/v2 mapping et spec normalizer | cas de non-régression sur `yourcut.animation.2d` (rejet/`a_trancher`) |
| Plans (`plan-normalisation.md` §3.2.5/§4, `plan-spec-v1.md`, `plan-ai-tool-96.md`) | proposition `animation_2d/3d` + alias consigné, **décision humaine requise avant `--apply`** ; `plan-ai-tool-96.md` note en outre l'absence de verbe (`animation_create(mode=2d)` évoqué, non tranché) |

Même catalogue, quatre vérités selon le lecteur (tronqué / rejeté /
sans nom / bien-formé-inconnu) : c'est le symptôme à fermer, pas
seulement les deux noms.

## 3. Options

### Option A — Renommer en `yourcut.animation_2d` / `yourcut.animation_3d`

- **Registre** : deux noms canoniques plats nouveaux, alias
  `animation.2d → animation_2d` consigné (raw préservé via
  `ai_tool_raw` selon `plan-normalisation.md` §3.2). Aucun outil
  publié/prouvé derrière (statuts `a_creer` / `moteur_separe`) :
  coût de renommage minimal **maintenant**, croissant dès exposition
  MCP. Précédent corpus massif pour `_2d`/`_3d` (§2.1).
- **Matrice** : 2 cellules `ai_tool` changent (ids 342/343), diff
  limité et attendu par le contrôle §4.7 du plan ; mapping v2 passe
  à 1320/1320 `ok`, golden96 déjà aligné sans modification.
- **Spec** : `agent_039/spec.json` items 7/8 renommés en même temps
  que le rapport (lien par nom, §2.1) ; normalizer v2 passe à
  1151/1151 noms canoniques, 0 sans nom.
- **Coûts/limites** : sortie de l'espace de noms `animation.*`
  (regroupement perdu, alors que `animation.skeleton_2d_fk` y reste) ;
  nom sans verbe, incohérent avec la convention d'action — un
  renommage préservant l'espace de noms ou ajoutant un verbe serait
  une **autre** décision, absente des plans, non inventée ici.
  Tests de rejet v1/v2 et `resolution_matrice` à mettre à jour
  (le cas réel devient historique, à garder en fixture synthétique).

### Option B — Étendre la grammaire aux segments commençant par un chiffre

- **Registre** : noms inchangés, espace de noms préservé, aucune
  migration de données ni alias. Mais le registre doit alors accepter
  durablement des segments non-identifiants (`2d`, et par précédent
  `4k`, `1080p`…) ; compatibilité des consommateurs MCP/clients avec
  un segment à chiffre initial **non vérifiée** dans les sources.
- **Matrice** : aucune cellule ne change ; en revanche la regex
  canonique de référence (`plan-normalisation.md` §2.2) change, donc
  la définition même des 1224/96 lignes et tout validateur futur.
- **Spec** : regex du normalizer v2 à étendre, les 2 sans-nom
  deviennent canoniques sans toucher aux données ; idempotence et
  balayage 149 spec à re-prouver.
- **Coûts/limites** : modification coordonnée d'au moins quatre
  grammaires (mapping v2 `glued_suffix`, spec normalizer, golden96
  qui anticipe l'inverse, validateur à venir) pour 2 noms ;
  `resolution_matrice` est déjà de ce côté, ce qui montre le risque
  de divergence permanente si chaque prototype tranche seul.
  Le faux canonique v1 `animation` disparaît aussi sous cette option.

## 4. Recommandation (sans décision inventée)

**Recommandation : option A** (`animation_2d`/`animation_3d` +
alias consigné + raw préservé), parce qu'elle est la seule déjà
proposée par les plans, déjà anticipée par golden96, conforme au
précédent `_2d`/`_3d` du corpus, et qu'elle ferme le problème sans
modifier la grammaire partagée par tous les autres outils — au prix
assumé de la sortie de l'espace de noms `animation.*`.

Cette recommandation **ne vaut pas décision** : les plans exigent
une validation humaine explicite avant tout `--apply`
(`plan-normalisation.md` §3.2.5, §4 ; `spec-normalizer-v2.md` §5,
alias « plan §8.1 »). Restent ouverts, quelle que soit l'option :
correction des ids 337/338 → 342/343 dans `ai-tool-mapping-v2.md` ;
alignement de `resolution_matrice` sur la grammaire retenue ;
question du verbe absent ; existence réelle des outils dans le
registre MCP (non confrontée, `plan-normalisation.md` §5) ;
consommateurs externes éventuels des noms actuels (non recensés
hors `docs/catalogue/` + `yourcut/catalogue/`).

## 5. Preuves et non-vérifié

- Preuves : lecture des 3 documents sources ; grep lecture seule
  `animation[._](2d|3d)` sur `docs/catalogue/` + `yourcut/catalogue/` ;
  extraction JSON des ids 335–343 du rapport agent-039 et des 9
  items de `agent_039/spec.json` (aucun `feature_id`) ; balayage des
  formes `2d/3d` des 150 rapports et des spec (seuls 342/343 en
  segment à chiffre). Aucun fichier autre que celui-ci écrit.
- Non vérifié : comportement d'un client MCP réel face à
  `animation.2d` ; registre d'outils existant ; occurrences hors des
  deux dossiers balayés (craft/, historique git, liens externes).
