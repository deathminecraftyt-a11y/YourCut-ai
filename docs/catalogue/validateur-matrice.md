# Validateur catalogue fail-closed — prototype

- Date : 2026-12-21. Base : `docs/catalogue/plan-build-matrix.md` (étapes 0
  contrat gelé et 2 validation fail-closed ; méthode `root-cause-debugger`).
- Zone exclusive : `yourcut/catalogue/validateur_matrice/` + ce fichier.
  `build_matrix.py`, `queue_manager.py`, les rapports `agents/*.json`,
  `slices-150.json` et `MATRICE-1320.md` **non touchés, non exécutés**.
  Aucun commit.
- Nature : logique pure, aucune E/S. L'appelant fournit les textes JSON
  bruts ; le validateur ne lit ni n'écrit rien, donc il ne peut ni écraser
  une bonne matrice ni ingérer un fichier à moitié (plan §2.5).

## API

```python
from yourcut.catalogue.validateur_matrice import valider_catalogue

rapport = valider_catalogue(
    fichiers,        # {nom de fichier: texte JSON brut} des rapports agents
    tranches_texte,  # texte JSON brut de slices-150.json
)                    # défauts : 150 agents, ids 1..1320
rapport.ok           # False dès la première erreur (fail-closed)
rapport.exiger_valide()   # lève ValidationCatalogueError (porte le rapport)
rapport.resume()     # dict sérialisable JSON : comptes, statuts, doublons,
                     # ids manquants/en trop, erreurs nommées
```

Chaque `ErreurValidation` porte un `code` stable, un message, et selon le
cas `fichier`, `agent`, `id`, `champ`, `provenance` (toutes les occurrences
d'un doublon, ex. `agent-001.json[0]`, `agent-002.json[2]`). Toutes les
erreurs sont collectées en une passe ; aucune donnée fautive ne fait
planter le validateur (ni `KeyError`, ni crash de tri — plan §2.3/§2.4).

## Contrat validé

| Règle | Détail |
|---|---|
| Inventaire | exactement 150 fichiers, numéros 1–150 uniques, noms canoniques `agent-NNN.json` paddés sur 3 chiffres ; nom non paddé (`agent-18.json`) ou non conforme = erreur signalée nommément, avec la forme attendue |
| Tranches | 150 agents uniques, features = ids 1–1320 uniques, domaine au format `N. …`, `name`/`domain` non vides |
| Ids | `int` strict (`type(x) is int`) : `true`, `1.9`, `"7"`, `" 7 "` rejetés sans coercition ; plage 1–1320 ; unicité globale avec provenance ; égalité exacte entre les ids d'un fichier et la tranche de l'agent de son nom |
| Statuts | vocabulaire fermé : `disponible_prouvee_ia`, `codee_non_prouvee`, `a_creer`, `moteur_separe`, `materiel_cloud_licence` ; `en_attente_agent` interdit dans les JSON (réservé au générateur) |
| Lignes | exactement les 8 champs connus (manquant ou inconnu = erreur), textes `str` non vides sans espaces de bord, `created_files` liste de `str` non vides (liste vide acceptée : 2 lignes réelles), `name`/`domain` égaux aux tranches |
| JSON | forme unique = liste (`{"features": …}`, `{"entries": …}`, `{}`, `"texte"`, `null` = erreurs explicites, jamais `rows = []` silencieux) ; clés dupliquées et BOM rejetés ; fichier illisible rejeté en bloc |

Décisions tranchées par ce prototype (plan §0, à confirmer au branchement) :
champs inconnus = erreur (schéma fermé) ; BOM = rejet ; espaces de bord
dans un champ texte = erreur ; `created_files` vide = accepté.

## Résultat sur le catalogue réel (2026-12-21, lecture seule)

```text
ok False — fichiers 150, tranches 150, lignes 1320
statuts : a_creer 316, codee_non_prouvee 850, disponible_prouvee_ia 23,
          materiel_cloud_licence 52, moteur_separe 79
ids manquants : aucun — doublons : aucun
erreurs : 20, toutes nom_non_padde
```

Seul écart réel, déjà connu du plan (§1, §0.4) : les 20 fichiers non
paddés `agent-18`, `22`, `43`, `44`, `45`, `51`, `55`, `63`, `86`–`93`,
`95`, `97`, `98`, `99` (`.json`). Le validateur est donc **fail-closed sur
l'état actuel** (`ok = False`) tant que le renommage coordonné du plan §0.4
n'a pas eu lieu ; aucun autre écart (ids, statuts, champs, affectations,
concordance tranches) n'est trouvé. Après renommage, le même appel doit
donner `ok = True` sans changer une ligne de données.

## Tests

```bash
python3 -m unittest yourcut.catalogue.validateur_matrice.test_validateur_matrice
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
    yourcut.catalogue.validateur_matrice.test_validateur_matrice
```

23 tests, fixtures synthétiques (petit catalogue 2 agents/4 ids muté cas
par cas + catalogue synthétique pleine taille 150/1320 aux paramètres par
défaut), couvrant les cas T2–T10 du plan adaptés à la logique pure :
doublons inter/intra/tranches avec provenance, noms non paddés/en
trop/manquants/invalides, affectation de tranche, ids coercés/hors
plage/absents, statuts hors vocabulaire, schéma fermé, champs vides,
formes alternatives, JSON cassé/clé dupliquée/BOM, collecte de toutes les
erreurs, entrées absurdes sans crash. Le test réel est optionnel
(`YOURCUT_CATALOGUE_REEL=1`), léger et en lecture seule ; il prouve les
comptes ci-dessus et qu'aucune erreur autre que les ≤ 20 noms non paddés
n'existe. Résultat 2026-12-21 : vert dans les deux modes (23 tests,
1 ignoré sans la variable).

Bug trouvé et corrigé pendant les tests (cause racine) : le JSON `null`
était confondu avec un échec de parsing (retour `None` des deux côtés),
donc aucune erreur de forme n'était émise ; corrigé par une sentinelle
`_ECHEC_PARSING` distincte, cas couvert par le test des formes.

## Hors périmètre / suite (plan §3, à coordonner)

Branchement dans `build_matrix.py` (refactor `--root`/`--check`, écriture
atomique, aucune écriture si erreur, provenance SHA), renommage des 20
fichiers, alignement `queue_manager.py` sur ce même validateur, rendu sûr
et claim « sans perte ». Rien de tout cela n'est fait ici.
