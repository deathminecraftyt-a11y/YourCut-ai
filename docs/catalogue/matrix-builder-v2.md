# Builder matrice v2 — prototype logique pure, fail-closed, sans perte

- Date : 2026-12-21. Base : `docs/catalogue/plan-build-matrix.md`
  (étapes 0 contrat, 2 validation fail-closed, 3 rendu sûr),
  `docs/catalogue/validateur-matrice.md` (même contrat, prototype voisin),
  `docs/catalogue/plan-correction-statuts.md` (lot 23 → 16 **non appliqué**
  à ce jour : le golden ci-dessous reflète l'instantané actuel).
- Zone exclusive : `yourcut/catalogue/matrix_builder_v2/` + ce fichier.
  `build_matrix.py` lu seulement, jamais exécuté ; `MATRICE-1320.md` non
  régénérée (SHA256 inchangé, vérifié par le test réel) ; aucun JSON
  modifié ; aucun commit/push.
- Nature : logique pure, aucune E/S. L'appelant fournit les textes JSON
  bruts ; le builder retourne un Markdown complet **ou** `None` avec
  toutes les erreurs. Il ne peut donc ni écraser une bonne matrice
  (plan §2.5) ni ingérer un fichier à moitié.

## API

```python
from yourcut.catalogue.matrix_builder_v2 import construire_matrice

resultat = construire_matrice(
    fichiers,        # {nom de fichier: texte JSON brut} des rapports agents
    tranches_texte,  # texte JSON brut de slices-150.json
    source_sha256=None,  # optionnel, 64 hex minuscules sinon refus
)                    # défauts : 150 agents, ids 1..1320
resultat.ok               # False dès la première erreur (fail-closed)
resultat.markdown         # str si ok, None sinon — jamais de rendu dégradé
resultat.exiger_valide()  # Markdown ou ConstructionMatriceError (porte le résultat)
resultat.resume()         # dict JSON déterministe : comptes, statuts,
                          # doublons+provenance, ids manquants/en trop,
                          # erreurs nommées, markdown_sha256
```

Chaque `ErreurValidation` porte un `code` stable, un message, et selon le
cas `fichier`, `agent`, `id`, `champ`, `provenance` (toutes les
occurrences d'un doublon, ex. `agent-001.json[0]`, `agent-002.json[2]`).
Toutes les erreurs sont collectées en une passe, triées de façon
déterministe ; aucune entrée fautive ou absurde ne fait planter le builder
(ni `KeyError`, ni crash de tri — plan §2.3/§2.4).

## Contrat validé (plan §0, identique au validateur)

| Règle | Détail |
|---|---|
| Inventaire | exactement 150 fichiers, numéros 1–150, noms canoniques `agent-NNN.json` paddés ; nom non paddé = erreur `nom_non_padde` nommant la forme attendue, fichier jamais ingéré |
| Tranches | 150 agents uniques, features = ids 1–1320 uniques, domaine `N. …`, schéma fermé `{agent, skill, skill2, features}` / `{id, domain, name}` ; tranches fautives ⇒ **rien n'est ingéré** |
| Ids | `int` strict (`type(x) is int`) : `true`, `1.9`, `"7"`, `" 7 "` rejetés sans coercition ; plage 1–1320 ; unicité globale avec provenance ; égalité exacte ids du fichier = tranche de l'agent de son nom |
| Statuts | vocabulaire fermé : `disponible_prouvee_ia`, `codee_non_prouvee`, `a_creer`, `moteur_separe`, `materiel_cloud_licence` ; `en_attente_agent` interdit dans les JSON (`statut_reserve`) |
| Lignes | exactement les 8 champs connus, textes `str` non vides sans espaces de bord, `created_files` liste de `str` non vides sans doublons (vide acceptée : 2 lignes réelles), `name`/`domain` égaux aux tranches |
| JSON | forme unique = liste (`{"features": …}`, `{"entries": …}`, `{}`, `"texte"`, `null` = erreurs explicites, jamais `rows = []` silencieux) ; clés dupliquées et BOM rejetés |
| Ingestion | **tout-ou-rien par fichier** : la moindre erreur dans un rapport rejette ses lignes en bloc (`lignes_ingerees` ne compte que les fichiers sains), les erreurs des autres fichiers restent collectées |

## Rendu sans perte (plan §2.6/§3.16, là où `build_matrix.py` perdait)

- Aucune troncature : `evidence` (max réel 783 car., 996 lignes > 160),
  `next_action` et `ai_tool` complets — fini le `[:160]` silencieux.
- Échappement **réversible** de toutes les cellules (`echapper_cellule` /
  `decoder_cellule` exportés) : `\` → `\\`, `|` → `\|`, CR/LF/TAB →
  `\r`/`\n`/`\t` littéraux. Fini le `|` → `/` destructeur ; le tableau
  reste intact (8 cellules/ligne) et chaque cellule se décode en le champ
  source exact — prouvé exhaustivement sur les 1320 lignes réelles.
- `created_files` complet (5477 entrées réelles, absent de la matrice
  actuelle) : JSON dans la cellule, `[]` explicite si vide.
- Déterminisme : aucun horodatage ; tris explicites (domaines par préfixe
  numérique, lignes par id, totaux par statut, erreurs triées) ; l'ordre
  du mapping d'entrée, des lignes dans un fichier et le formatage JSON ne
  changent pas la sortie. Provenance en en-tête : SHA256 **canoniques**
  (contenu trié) des tranches et des rapports ingérés — sensibles à tout
  changement de contenu, insensibles à l'ordre (un condensé des octets
  bruts cassait le déterminisme sémantique, bug trouvé par les tests).
- Pas de mode `--allow-partial` dans ce prototype : dégradé = refus.
  L'écriture atomique (`tmp` + `os.replace`), `--root`/`--check` et le
  branchement dans `build_matrix.py` restent l'étape d'intégration
  (plan §3.6/§3.13), à coordonner.

## Résultat sur le catalogue réel (2026-12-21, lecture seule)

```text
tel quel            : ok=False, markdown=None, 20 erreurs, toutes nom_non_padde
                      (agent-18, 22, 43, 44, 45, 51, 55, 63, 86–93, 95, 97, 98, 99)
renommage §0.4 en mémoire seulement : ok=True, 1320/1320 lignes ingérées
statuts             : a_creer 316, codee_non_prouvee 850,
                      disponible_prouvee_ia 23, materiel_cloud_licence 52,
                      moteur_separe 79   (lot plan-correction-statuts non appliqué)
created_files       : 5477 entrées rendues, 2 listes vides en []
markdown            : 854 899 octets, 1484 lignes,
                      SHA256 9aae9569c69de70534c7323c0ae1691d23da6e84bb5302d267334358605a5853
MATRICE-1320.md     : inchangée, SHA256 822684af… (= checkpoint plan §1)
```

Le builder est donc **fail-closed sur l'arbre actuel** tant que le
renommage coordonné des 20 fichiers (plan §0.4) n'a pas eu lieu ; aucun
autre écart n'existe. Le golden du test réel fige statuts + hash : le lot
de correction des statuts (23 → 16, totaux 16/854/316/52/82) devra les
mettre à jour explicitement dans le même lot, jamais en silence.

## Tests

```bash
python3 -m unittest yourcut.catalogue.matrix_builder_v2.test_matrix_builder_v2
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
    yourcut.catalogue.matrix_builder_v2.test_matrix_builder_v2
```

14 tests (1 réel optionnel, lecture seule, hash de `MATRICE-1320.md`
vérifié avant/après), fixtures synthétiques 2 agents/4 ids mutées cas par
cas, couvrant les cas T2–T11 du plan adaptés à la logique pure : doublons
inter/intra/tranches avec provenance, noms non paddés/en trop/manquants/
invalides, affectation de tranche, ids coercés/hors plage, statuts hors
vocabulaire et réservé, schéma fermé, formes alternatives, JSON
cassé/clé dupliquée/BOM, tout-ou-rien + collecte complète, entrées
absurdes sans crash, échappement réversible, déterminisme sous ordre
inversé, et golden réel avec décodage exhaustif des 1320 lignes.
Résultat 2026-12-21 : vert dans les deux modes (14 tests, 1 ignoré sans
la variable).

## Hors périmètre / suite (à coordonner)

Renommage des 20 fichiers, branchement `build_matrix.py` (`--root`,
`--check`, écriture atomique, aucune écriture si erreur, codes de sortie),
alignement `queue_manager.py`, application du lot de correction des
statuts puis mise à jour du golden, CI `--check`. Rien de tout cela n'est
fait ici ; ce prototype ne remplace pas encore le générateur en place.
