# Renommage des rapports catalogue — prototype dry-run

- Date : 2026-12-21. Base : `docs/catalogue/validateur-matrice.md` (seul
  écart réel : 20 noms non paddés) et `plan-build-matrix.md` §0.4
  (renommage coordonné vers `agent-NNN.json`).
- Zone exclusive : `yourcut/catalogue/renommage_rapports/` + ce fichier.
  Les rapports `docs/catalogue/agents/*.json`, `build_matrix.py`,
  `queue_manager.py` et le validateur **non touchés**. Aucun commit,
  **aucun renommage réel** : ce prototype ne fait que planifier et prouver.
- Nature : logique pure, aucune E/S (vérifié par grep : ni `open`, ni
  `os.*`, ni `rename`/`Path`/`shutil` dans le module). L'appelant fournit
  l'inventaire en mémoire `{nom: octets}`.

## API

```python
from yourcut.catalogue.renommage_rapports import (
    planifier_renommage, simuler_renommage, verifier_apres,
)

plan = planifier_renommage(inventaire)   # défaut : numéros 1–150 complets
plan.ok                    # False dès la première erreur (fail-closed)
plan.renommages            # (Renommage(source, cible, numero, sha256), …)
plan.inchanges             # noms déjà canoniques
plan.resume()              # dict JSON : renommages, hash avant/après
                           # simulés, hashes_identiques, erreurs nommées
plan.exiger_valide()       # lève RenommageRefuseError (porte le plan)

apres = simuler_renommage(inventaire, plan)      # dry-run, en mémoire
rapport = verifier_apres(inventaire, apres, plan)  # preuve hash par hash
```

## Règles (fail-closed, comme le validateur)

| Règle | Détail |
|---|---|
| Plan | seuls les noms `agent-N.json` / `agent-NN.json` (1–2 chiffres) sont proposés vers `agent-NNN.json` ; les 3 chiffres déjà canoniques sont `inchanges` |
| Collisions | cible déjà présente (`agent-18` + `agent-018`), même numéro porté par deux fichiers, deux sources vers une cible, nom en double, variantes de casse (`AGENT-018`) = **refus total** : `renommages == ()`, jamais de plan partiel applicable |
| Inventaire | par défaut exactement les numéros 1–150, chacun une fois (manquant/inattendu = erreur nommée) ; `numeros_attendus=None` ne juge que forme, collisions et plage |
| Formes refusées | chemin (`agents/agent-18.json`, `../…`), casse/extension (`Agent-18.json`, `.JSON`), sur-padding ambigu (`agent-0018.json`), numéro hors plage (`agent-0`, `agent-151`), contenu non-octets, entrées absurdes — erreurs collectées en une passe, aucun crash |
| Hash | SHA-256 de chaque fichier avant et après simulation dans le plan ; invariant interne : même multiset de hash. `simuler_renommage` refuse un inventaire dont les hash ont bougé depuis le plan (`plan_perime`) |
| Vérification après | `verifier_apres` exige, pour un éventuel renommage réel fait par l'appelant : chaque cible porte le SHA-256 exact de sa source, les inchangés le leur, rien ne manque ni ne s'ajoute ; une permutation de contenus (même multiset) est détectée fichier par fichier |

## Résultat sur le catalogue réel (2026-12-21, lecture seule)

```text
ok True — fichiers 150, renommages 20, inchangés 130, erreurs 0
cibles toutes absentes, hashes avant/après simulés identiques
verifier_apres(inventaire, simulation) : ok
dossier docs/catalogue/agents/ inchangé après planification
```

Liste exacte des 20 renommages planifiés, avec le SHA-256 du contenu
(identique avant/après, seul le nom changerait) :

| Source | Cible | SHA-256 |
|---|---|---|
| `agent-18.json` | `agent-018.json` | `fdb0b360d3d582aa48ea9d0ebfbf4728bf836df3130a17474350de6f376ccb83` |
| `agent-22.json` | `agent-022.json` | `a46191c39e9a94266c9a9268461be32cf2712281b0c51e8010fab871f3626cd7` |
| `agent-43.json` | `agent-043.json` | `8c14a1ae3b2b0ff6949aa1a9a7eb8bad0841f3f6b4d49262cb74a53c765aab86` |
| `agent-44.json` | `agent-044.json` | `aa98d11dc26be5d4cf974cecdcf8c293b721d2827513554fbc781976cdf97b45` |
| `agent-45.json` | `agent-045.json` | `372356a2eef45b590482a2113ae5a949bc7febd71d8fca0615e4a6f70a9037d7` |
| `agent-51.json` | `agent-051.json` | `1a8facb4a567f45f93b4fe4a047b0ccf14d811be5743dbe192affe518b6e11d0` |
| `agent-55.json` | `agent-055.json` | `e7081e3718a09734d2f9ece389bccfe3da2e6bbde995acf7bb6378f43dba43a6` |
| `agent-63.json` | `agent-063.json` | `ece0036bd1b60e1ecb1eaba09179cb55ca55626d9c80d51ccc6fb5cea38721b4` |
| `agent-86.json` | `agent-086.json` | `dfa0e5c63ac5e7223fb342c97770c6ddea93b0d424b6d7bf2e29b5090d25f72d` |
| `agent-87.json` | `agent-087.json` | `f6bca853cba6d0b4e68d2c907708c948e342cef7c7ae089256e05bd8cd09215b` |
| `agent-88.json` | `agent-088.json` | `631fc9e24e02631eb244f8010ee90b92fcca7256c4bf6be033dd90ed1de46301` |
| `agent-89.json` | `agent-089.json` | `d040c7f2b254b6acadbe6c73929802456f8414163a941afc09d999b810d216ff` |
| `agent-90.json` | `agent-090.json` | `f6d469023d4a309d6eb75c521a69800f3d6cd08b15b64452d1cf155ab76b757a` |
| `agent-91.json` | `agent-091.json` | `9eb382814a88e542a2488c317c4a8bc4b598db40a70450f00bd323899f8db38d` |
| `agent-92.json` | `agent-092.json` | `b14a796722adca5640d31a634ca92ac7db7ba3f17b152541dbaa1dfe56b2875b` |
| `agent-93.json` | `agent-093.json` | `f9552ad4f59e6e5b528aec89e5710361c349bc9f6f05b64138481f54bb23a3f7` |
| `agent-95.json` | `agent-095.json` | `2d4732d17258684f6410578ad7d775f965b434af920a6d5c80ab18de468fc45a` |
| `agent-97.json` | `agent-097.json` | `af5d0ca1df9f598d7e740655879f3693068a0779393172a53fe30450090fa1bd` |
| `agent-98.json` | `agent-098.json` | `a6b74ee341eec1926bca25bdeca5b2045293411c45c5b3afa8ba1781e393242f` |
| `agent-99.json` | `agent-099.json` | `b8b9978aebbc0b1d3c412464a70964d0904dea1256f57bbedb20abbb8be0084d` |

Après ce renommage (à coordonner, hors prototype), le validateur doit
passer à `ok = True` sans changer une ligne de données, puis
`managers/queue.json` être régénéré (plan §0.4).

## Tests

```bash
python3 -m unittest yourcut.catalogue.renommage_rapports.test_renommage_rapports
YOURCUT_CATALOGUE_REEL=1 python3 -m unittest \
    yourcut.catalogue.renommage_rapports.test_renommage_rapports
```

20 tests, fixtures synthétiques en mémoire (catalogue complet 150 avec les
20 mêmes numéros non paddés que le réel, contenus déterministes) :
liste exacte des 20 renommages, hash avant/après identiques par fichier et
en multiset, simulation pure (entrée non mutée, replanification à vide),
collisions cible/numéro/double/casse refusées avec plan vide, plan périmé
refusé, manquant/inattendu, formes non conformes, collecte de toutes les
erreurs, entrées absurdes sans crash, `verifier_apres` contre contenu
modifié/manquant/en trop/permuté. Le test réel est optionnel
(`YOURCUT_CATALOGUE_REEL=1`), en lecture seule, et prouve en plus que la
liste des noms du dossier est identique avant/après. Résultat 2026-12-21 :
vert dans les deux modes (20 tests, 1 ignoré sans la variable).

Bug trouvé et corrigé pendant les tests (cause racine) : un numéro attendu
invalide (`0`) entrait quand même dans l'ensemble de complétude, qui
appelait ensuite `nom_canonique(0)` et plantait au lieu de rendre un refus
nommé ; corrigé en n'admettant que les numéros valides dans l'ensemble,
cas couvert par `test_parametre_invalide`.

## Hors périmètre / suite (à coordonner)

Exécution réelle des 20 renommages, régénération de `managers/queue.json`,
branchement du validateur dans `build_matrix.py`/`queue_manager.py`.
Rien de tout cela n'est fait ici ; le jour venu, l'exécutant devra
re-planifier sur l'inventaire frais, renommer, puis prouver avec
`verifier_apres` que les hash sont ceux du tableau ci-dessus.
