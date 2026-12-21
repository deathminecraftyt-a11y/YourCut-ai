# Simulateur correction statuts prouvées IA — dry-run mémoire 23 → 16

Date : 2026-12-21. Sources : `docs/catalogue/plan-correction-statuts.md`
(lot normatif), `docs/catalogue/qa-prouvees-ia.md` (verdicts),
`docs/catalogue/matrix-builder-v2.md` (golden).
Zone exclusive : `yourcut/catalogue/statuts_correction_sim/` + ce fichier.
**Aucun JSON ni matrice modifié, aucun commit/push** (SHA256 avant/après
identiques, vérifiés par le test réel).

## Nature

Logique pure, aucune E/S. L'appelant fournit les textes JSON bruts des
150 rapports agents (+ `slices-150.json` en option) ; le simulateur
applique le lot **en mémoire seulement** et retourne textes corrigés,
diff simulé, totaux, golden matrice attendu et rollback. Il ne peut ni
écrire un JSON ni régénérer `MATRICE-1320.md` : appliquer le lot reste
la décision du coordinateur, en un seul lot atomique (plan §4).

```python
from yourcut.catalogue.statuts_correction_sim import (
    simuler_correction, rollback, appliquer_inverse,
)

r = simuler_correction(fichiers, tranches_texte)  # {nom: texte brut}
r.ok                    # False dès le moindre écart (fail-closed)
r.fichiers_corriges     # dict complet, seuls 6 fichiers diffèrent ; None si refus
r.changements           # 31 changements (fichier, id, champ, avant, après)
r.diff_unifie           # diff simulé des 6 JSON (31 lignes + / 31 −)
r.totaux_avant / r.totaux_apres
r.golden_avant / r.golden_apres   # builder v2 en mémoire (sha256, octets, statuts)
r.resume()              # dict JSON déterministe, sans les textes complets
rollback(r)             # textes d'origine exacts
appliquer_inverse(r)    # retour arrière depuis les corrigés, via le diff seul
```

## Le lot simulé (plan §3, valeurs « avant » gelées)

- **7 rétrogradations** : 73, 528, 553, 819 → `codee_non_prouvee` ;
  771, 772, 773 → `moteur_separe`. Pour chacune : `status`, mention QA
  **appendue** à `evidence` (preuve moteur conservée), `next_action`
  remplacée par la preuve manquante exacte, `ai_tool` annoté
  `(proposé, inexistant)` ou équivalent (819 : `ai_tool` inchangé,
  l'outil existe, c'est l'appel qui n'est pas prouvé).
- **2 renommages `ai_tool`**, statut inchangé : id 2
  `yourcut.project_open (alias propose…)` → `yourcut.project_get` ;
  id 74 `yourcut.media_missing_report` → `yourcut.qa_report`
  (noms réels branchés : `yourcut/core/read_tools.py` `_HANDLERS`).
- **31 changements de champs** au total : 7 `status` + 8 `ai_tool` +
  7 `evidence` + 9 `next_action`, sur **6 fichiers** :
  `agent-001`, `agent-009`, `agent-060`, `agent-63`, `agent-88`,
  `agent-094` (noms actuels, non paddés pour 63/88).

## Fail-closed (plan §2.2)

Refus en bloc (`ok=False`, `fichiers_corriges=None`, erreurs nommées)
si : cible absente/doublée/dans un autre fichier que le plan,
`status` ou `ai_tool` « avant » différent de la valeur gelée (arbre en
mouvement ou lot déjà appliqué — la simulation n'est donc pas
idempotente, volontairement), JSON/forme invalide, totaux ou ids
restants différents des attendus, ou builder v2 en échec sur le golden.
Aucune correction partielle n'est jamais rendue.

## Résultat sur le catalogue réel (2026-12-21, lecture seule)

```text
totaux avant : disponible_prouvee_ia 23, codee_non_prouvee 850,
               a_creer 316, materiel_cloud_licence 52, moteur_separe 79
totaux après : disponible_prouvee_ia 16, codee_non_prouvee 854,
               a_creer 316, materiel_cloud_licence 52, moteur_separe 82
ids prouvées après : 1, 2, 11, 25, 31, 35, 74, 88, 116, 121,
                     135, 136, 137, 138, 139, 585
diff simulé  : 6 JSON, 31 lignes + / 31 −, 138 lignes de diff unifié
               (agent-001 2/2, agent-009 6/6, agent-060 4/4,
                agent-094 3/3, agent-63 4/4, agent-88 12/12)
golden avant : SHA256 9aae9569c69de70534c7323c0ae1691d23da6e84bb5302d267334358605a5853
               854 899 octets, 1484 lignes (= golden matrix-builder-v2.md)
golden après : SHA256 e6f76beac2a85e28f5b60c9d96ff338d1e75c306fe351698e9863d3c50c4d89c
               856 254 octets, 1484 lignes, statuts 16/854/316/52/82
rollback     : rollback(r) et appliquer_inverse(r) byte-pour-byte
               égaux aux 150 textes d'origine
MATRICE-1320.md : inchangée, SHA256 822684af… avant et après
```

Le golden est calculé par le builder v2 en mémoire, renommage canonique
`agent-NNN.json` en mémoire seulement (20 noms non paddés actuels, plan
§0.4) : c'est le Markdown attendu **si** le coordinateur applique le lot
tel quel puis régénère via le builder v2. Via l'ancien
`build_matrix.py` (troncature 160, plan §4.1), la sortie attendue reste
les totaux 16/854/316/52/82, mais le Markdown différera du golden v2.
Le diff golden avant→après ne touche que le condensé de provenance, les
totaux et les lignes des 9 ids corrigés.

Format préservé : resérialisation `indent=2`, `ensure_ascii=False`,
saut de ligne final présent/absent comme l'original — vérifié
byte-pour-byte identique à l'original sur les 6 fichiers avant
correction, d'où un diff limité aux champs du plan et un rollback
inverse exact sans snapshot (plan §5.4). Revérifié aussi (plan §4.3) :
aucun des 9 ids ne porte de `status` dans les `spec.json` de
`yourcut/catalogue/agent_*/`.

## Tests

```bash
python3 -m unittest yourcut.catalogue.statuts_correction_sim.test_statuts_correction_sim
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
    yourcut.catalogue.statuts_correction_sim.test_statuts_correction_sim
```

10 tests (1 réel optionnel, lecture seule, hash matrice + 6 JSON
vérifiés avant/après) : lot synthétique complet (7+2, 31 changements,
evidence appendue, delta de totaux), diff limité aux 6 JSON et fichier
hors lot intact (même objet texte), rollback + inverse byte-pour-byte,
refus lot déjà appliqué / dérive `status`/`ai_tool` / cible
manquante-double-mauvais fichier / entrées absurdes sans crash / golden
tranches invalides, résumé sérialisable, et golden réel figé
(avant `9aae9569…`, après `e6f76bea…`). Résultat 2026-12-21 : vert dans
les deux modes (10 tests, 1 ignoré sans la variable) ; suite voisine
`matrix_builder_v2` réelle relancée verte (14 tests).

## Hors périmètre / suite (à coordonner)

Application du lot (écriture des 6 JSON + régénération matrice +
mise à jour du golden builder v2 dans le même lot), renommage des
20 fichiers non paddés, et risque conditionnel plan §6 (ids 135–139,
585 : maintien conditionné au recâblage approbation puis suite
`test_agent_loop` au vert ; sinon 16 → 10, ce que ce simulateur ne
préjuge pas). Rien de tout cela n'est fait ici.
