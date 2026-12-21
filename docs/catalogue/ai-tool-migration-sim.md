# Migration `ai_tool` dry-run porte B — prototype simulation mémoire

Date : 2026-12-21. Zone exclusive : `yourcut/catalogue/ai_tool_migration_sim/`
+ ce fichier. **Simulation mémoire seulement : aucun JSON source
modifié, aucune matrice régénérée, aucun commit/push, étape 2 non
appliquée.** Sources lues : `ai-tool-golden96.md` (golden nominatif,
source unique G6), `plan-corrections-qa-qa-ai.md` (G2/G3/G6/G7) et
`matrix-builder-v2.md`, rapports `docs/catalogue/agents/agent-*.json`
en lecture seule.

## Ce qui est livré

| Fichier | Rôle |
|---|---|
| `yourcut/catalogue/ai_tool_migration_sim/sim.py` | Simulation fail-closed, rendu gardé G6, rollback, idempotence, CLI dry-run sans option d'écriture |
| `yourcut/catalogue/ai_tool_migration_sim/test_ai_tool_migration_sim.py` | Tests de la zone (13 tests, corpus réel + fixture synthétique) |
| `yourcut/catalogue/ai_tool_migration_sim/__init__.py`, `__main__.py` | Exports et CLI |

API : `simuler_migration(lignes)` retourne un `ResultatSimulation`
(lignes migrées en mémoire, diff de cellules, comptes exacts,
empreintes, `rollback()`, `resume()` JSON). L'entrée n'est jamais
mutée. `restaurer(lignes_migrees)` est le rollback autonome.

## Règles simulées

- **96 lignes golden** : champs appliqués id par id depuis le golden
  généré, comparé au `golden96.json` versionné (divergence = refus
  `golden_perime`). `ai_tool` = premier appel, `ai_tools` ordre du
  raw, catégorie, `ai_tool_calls` schéma F3+G3, `alias_incomplet`
  (11 lignes, étape 2 toujours bloquée), `ai_tool_raw` **verbatim**.
- **1224 lignes canoniques, enrichissement proposé** : catégorie
  `canonique`, `ai_tool` inchangé, `ai_tool_raw` verbatim,
  `ai_tools=[ai_tool]`, un appel aux défauts G3d (`params={}`,
  `param_names=[]`, `required_params=[]`, `free_params=[]`,
  `interpreted_params=[]`, `residual=null`, `outputs=[]`,
  `note=null`, `relation=null`), `alias_incomplet=null`.
- **Refus si les empreintes corpus changent (F8/G7)** : sélection
  regex des non-canoniques et total, sérialisation F8, ids entiers.
  Valeurs attendues `243e8910…c3e5` (96) et `5d3426d6…68f` (1320) ;
  tout écart = `MigrationRefusee("empreinte_corpus")`, aucune
  simulation produite. Refus aussi : sélection regex ≠ ids du
  golden, raw divergent, état partiellement migré, état migré
  divergent du golden, rollback sans `ai_tool_raw`.
- **Rollback** : depuis les seules lignes migrées, `ai_tool` restauré
  depuis `ai_tool_raw`, champs ajoutés retirés, ordre des champs
  d'origine restauré (ajouts insérés après `ai_tool`) — égalité
  exacte prouvée avec l'entrée, ligne par ligne.
- **Idempotence (G3/G7)** : second passage sur l'état migré conforme
  = no-op `deja_migre`, diff vide, lignes identiques ; les empreintes
  sont alors vérifiées sur les `ai_tool_raw`.
- **Rendu matrice simulé (G6)** : cellule « outil IA » = `ai_tools`
  joints par ` + ` si liste non vide de chaînes, sinon `ai_tool`
  (jamais de cellule vide), échappement actuel de `build_matrix.py`
  conservé (`|` → `/`, saut de ligne → espace). Ce n'est **pas** le
  rendu du builder v2 (échappement réversible + colonne
  `created_files`, format entier différent, fail-closed sur les 20
  noms non paddés) : si v2 est adopté, la base de diff change, lot
  séparé à coordonner.

## Résultat exact sur le corpus réel (2026-12-21, lecture seule)

```text
lignes 1320 = 96 golden + 1224 canoniques enrichies (proposé)
appels 1367 = 143 golden + 1224 canoniques ; noms distincts 1165 (90 dans les 96)
alias_incomplet 11 ; catégories annotation 29 / canonique 1224 /
  composite 31 / numerique 2 / parametre 23 / slash 11
lignes multi-noms 42 ; ai_tool (champ) modifié sur exactement 96 lignes
ai_tool_raw verbatim 1320/1320 ; autres champs modifiés 0
diff matrice simulé : borné aux 96 cellules cibles,
  93 textuellement modifiées, 3 cibles inchangées (ids 10, 96, 107),
  0 cellule canonique modifiée
empreintes : 243e8910284725fb06298dc71a495141cf4abe5c417f1f8935f6d64e5fb2c3e5 (96)
             5d3426d6697f90c13a3e8c989ac2e1ae9d2044262f8bab072f7890d7b0a7d68f (1320)
```

## Écart trouvé : 93 cellules textuelles, pas 96 (à corriger en porte A)

Le critère G6 « diff matrice = exactement 96 cellules » suppose que
les 96 cellules changent de texte. Recomptage exécuté : **93**
changent ; les ids **10, 96, 107** ont déjà un raw en forme jointe
exactement égale au rendu migré (`yourcut.project_template_list +
yourcut.project_create_from_template`, etc.), donc leur cellule est
identique avant/après — vérifié aussi dans `MATRICE-1320.md` actuel.
Le diff reste **borné aux 96 cellules cibles** (zéro canonique, zéro
autre colonne), et le champ `ai_tool` change bien sur les 96 lignes.
Correction proposée du critère porte B, par le propriétaire du plan :
« diff borné aux 96 cellules cibles, 93 textuellement modifiées,
3 inchangées nommées (10, 96, 107), 42 multi-noms, zéro autre
colonne » — ou définir explicitement « diff » comme cellules
régénérées. Inventer un marqueur pour forcer 96 contredirait F7/G6
(aucun symbole inventé). Id 856 fait partie des 93 : la fausse valeur
`crf/cqp` disparaît, cellule après = `yourcut.export_encoding_plan`.

## Dry-run et preuves

```bash
python3 -m yourcut.catalogue.ai_tool_migration_sim               # résumé JSON, rien écrit
python3 -m yourcut.catalogue.ai_tool_migration_sim --afficher-diff
python3 -m unittest yourcut.catalogue.ai_tool_migration_sim.test_ai_tool_migration_sim
```

Il n'existe aucune option d'écriture (`--write` rejeté, code 2,
testé). Preuves d'exécution 2026-12-21 : CLI vert avec les comptes
ci-dessus ; tests de la zone 13/13 verts ; non-régression golden
11/11 ; empreintes des sources identiques avant/après (150 rapports,
`MATRICE-1320.md` SHA256 `822684af…`, `golden96.json` inchangé) —
un test compare l'empreinte des sources avant/après simulation+CLI.

## Non vérifié / hors périmètre

- Aucune passe réelle : écriture des JSON, manifeste/archive, lot
  `build_matrix.py` (rendu gardé branché), régénération de la matrice
  et son diff fichier restent la porte B d'exécution, après porte A
  (relecture humaine du golden et correction du critère 93/96).
- Enrichissement des 1224 : **proposé** ici en mémoire, pas approuvé ;
  son écriture réelle changerait le schéma des rapports (8 champs
  actuels → 13), à coordonner avec le validateur/builder v2 dont le
  contrat fermé rejetterait les champs ajoutés en l'état.
- Étape 2 entière inchangée : 11 `alias_incomplet`, arbitrages
  P0-7/P1-9/P1-11, famille bibliothèque 705–725, `kind` en note,
  existence réelle des noms non branchés.
- Renommage des 20 rapports non paddés (builder v2) : non fait, hors
  zone ; la simulation lit les noms tels quels, en lecture seule.
