# Checkpoint catalogue YourCut — rapports agents et matrice 1320

- Date du checkpoint : 2026-12-21, vers 15:47 CET (14:47 UTC).
- Zone exclusive de ce checkpoint : ce fichier et `MATRICE-1320.md`. Aucun commit effectué.
- Note sur le nom : le fichier demandé s'appelle `checkpoint-50agents.md`, mais le découpage réel constaté dans `slices-150.json` est de **150 agents** pour 1320 fonctionnalités (8 à 9 fonctionnalités par agent).

## Rapports agents : présents / manquants

| Mesure | Nombre |
|---|---:|
| Agents attendus (`slices-150.json`) | 150 |
| Rapports présents (`agents/agent-*.json`) | **150** |
| Rapports manquants | **0** |
| Numéros d'agent en double | 0 |
| Fichiers JSON invalides | 0 |
| Fonctionnalités classées (ids uniques) | **1320 / 1320** |
| Ids de fonctionnalités manquants | 0 |
| Ids de fonctionnalités en double | 0 |
| Ids hors catalogue | 0 |
| Lignes sans statut / preuve / outil IA / prochaine action | 0 / 0 / 0 / 0 |

Déroulé constaté pendant le checkpoint : au premier comptage, 149/150 rapports étaient présents ; seul l'agent **143** manquait (fonctionnalités 1250 à 1258). Son rapport `agent-143.json` est arrivé à 14:47:25 UTC (15:47:25 CET), juste avant la régénération, et est donc inclus dans les chiffres finaux ci-dessus : **150/150, aucun manquant**.

Remarque de forme (sans impact sur la matrice, qui lit `agent-*.json`) : 20 rapports ont un nom non paddé sur 3 chiffres (ex. `agent-18.json`, `agent-99.json`).

## Régénération de la matrice

Commande exécutée (script relu avant exécution : il ne lit que `catalogue-fonctionnalites-1320.md`, `slices-150.json` et `agents/agent-*.json`, et n'écrit que `MATRICE-1320.md`) :

```text
python3 docs/catalogue/build_matrix.py
{"total": 1320, "classified": 1320, "missing": 0, "invalid_files": [], "statuses": {"disponible_prouvee_ia": 23, "codee_non_prouvee": 850, "a_creer": 316, "materiel_cloud_licence": 52, "moteur_separe": 79}}
exit=0
```

- `MATRICE-1320.md` régénérée : 1481 lignes, 475250 octets, 1320 lignes de données vérifiées.
- SHA256 source catalogue : `da0e6fcd74b61e15e3f5b56ee5b54aa3dbf5c39390b45a99ad9ab8a7ce6f0ebc`
- SHA256 matrice régénérée : `822684afb004ce2207759c7788c12490e76e830ae6232ae1e3613ff571e53521`
- Ancienne matrice (14:30 UTC) : 547 fonctionnalités encore `en_attente_agent` ; ce statut a disparu après régénération.

## Totaux par statut (1320 fonctionnalités)

| Statut | Nombre | Part |
|---|---:|---:|
| `codee_non_prouvee` | 850 | 64,39 % |
| `a_creer` | 316 | 23,94 % |
| `moteur_separe` | 79 | 5,98 % |
| `materiel_cloud_licence` | 52 | 3,94 % |
| `disponible_prouvee_ia` | 23 | 1,74 % |
| `en_attente_agent` | 0 | 0 % |
| **Total** | **1320** | **100 %** |

Lecture : la classification est complète (1320/1320), mais seulement 23 fonctionnalités (1,74 %) sont déclarées disponibles et prouvées côté IA ; l'essentiel du travail restant est de prouver l'existant (850 `codee_non_prouvee`) et de créer ce qui manque (316 `a_creer`), plus 79 via moteur séparé et 52 dépendantes de matériel/cloud/licence.

## État Git

Aucun commit effectué, conformément à la consigne. `docs/catalogue/` est entièrement non suivi (`?? docs/catalogue/` dans `git status`), y compris la matrice régénérée et ce checkpoint.
