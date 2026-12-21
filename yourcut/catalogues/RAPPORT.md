# YourCut vague 5 — catalogue réel filmcraft : rapport

Date : 2026-12-21 (CET). Zone : `yourcut/catalogues/` uniquement.
Aucun commit fait.

## État : génération réelle BLOQUÉE, catalogue NON généré

Le premier listing du dépôt via le shell a déclenché un contrôle de
sécurité d'exécution sur le contenu livré. Consigne reçue : ne pas
exécuter le contenu de ce dépôt (binaire du cache, code du catalogue,
tests, git) sans accord explicite, lecture texte seule autorisée.

Or la tâche exige précisément d'exécuter le binaire réel
`filmcraft-cli` présent dans `.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/`
pour obtenir sa liste de commandes en JSON, puis le générateur
existant `yourcut/core/catalog.py`. Je ne l'ai donc pas fait.

**Question à trancher par Nlox / l'agent parent : autorisez-vous
l'exécution de ce binaire du cache et du générateur catalogue du
dépôt ?** Sans cet accord, aucun catalogue réel, aucun compte réel
et aucun hash ne peuvent être produits honnêtement.

## Ce qui a été lu (texte seul, rien exécuté)

- `yourcut/core/catalog.py` : schéma `yourcut.catalog/1`,
  classification défaut fermé (`interne` sans règle), niveau 0
  `interdit` prioritaire sur toute règle, rétrogradation `garde`
  si paramètre dangereux (chemin libre, `force`, `all`…),
  `read`/`write` par préfixe refusés sans preuve `journal`.
- `yourcut/core/test_catalog.py` : fixture synthétique « 748-like »
  (taille mesurée du registre FilmCraft v0.21.1 selon son en-tête),
  ids représentatifs seulement — ce n'est pas le registre réel.
- `yourcut/core/rules.toml` et `yourcut/core/semantic.toml` :
  allowlist/outils sémantiques curatés, avec l'avertissement explicite
  que l'existence de chaque id dans le binaire reste à vérifier par
  le catalogue généré.
- `.cache/craft/filmcraft-0.21.1-linux-x86_64/bin/` contient bien
  `filmcraft` et `filmcraft-cli` (listing lu, binaires non lancés,
  aucune sortie JSON de commandes préexistante trouvée dans les
  dossiers lus : `.cache/`, `scripts/`, `yourcut/`).

## Livré dans la zone

- `regles-curees-minimales.json` : règles curées minimales au format
  attendu par le générateur (`exact` + `prefixes`).
  - Exactes uniquement, **aucun préfixe** (plus fermé que nécessaire :
    un préfixe `read`/`write` serait de toute façon refusé sans
    champ `journal` prouvé dans le JSON réel).
  - Comptes des règles (pas du catalogue) : **49 ids exacts**
    = 8 `read` + 25 `write` + 16 `garde`, tous préfixés
    `filmcraft:` pour ne classer aucun autre moteur.
  - `file.import` volontairement exclu : segment `import` = niveau 0
    dans `catalog.py`, donc `interdit` malgré son statut « enhanced »
    dans `rules.toml` ; divergence à trancher à l'intégration.
  - EffectCraft / SoundCraft : aucune règle, défaut fermé intégral.
  - Statut **provisoire** inscrit dans le fichier : ids non confrontés
    au registre réel, certains peuvent être absents ou renommés
    (ex. ids sémantiques de `rules.toml`).

## Comptes du catalogue réel : NON VÉRIFIÉS

| Classe | Compte |
|---|---|
| total | inconnu (748 = fixture synthétique, pas une mesure de cette tâche) |
| interdit (niveau 0) | inconnu |
| interne (défaut fermé) | inconnu |
| read / write / garde | inconnus (dépendent des ids réellement présents et de leurs paramètres dangereux) |
| sha256 du catalogue | non produit |

## Prochaine action concrète (après accord d'exécution)

1. Obtenir le JSON des commandes depuis le binaire réel du cache et
   le conserver tel quel dans `yourcut/catalogues/` (source brute).
2. Générer le catalogue avec le générateur existant et
   `regles-curees-minimales.json` ; publier ici les comptes réels,
   le sha256 et la liste des ids curatés absents du registre.
3. Retirer/renommer tout id curaté absent, re-générer, vérifier que
   le niveau 0 reste `interdit` et que tout le reste non curaté est
   `interne`.
4. Aucune allowlist activée tant que cette confrontation n'est pas
   faite ; intégration/commit par l'agent parent uniquement.
