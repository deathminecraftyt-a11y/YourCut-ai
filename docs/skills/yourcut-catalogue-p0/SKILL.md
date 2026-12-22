---
name: yourcut-catalogue-p0
description: Coder et prouver le lot suivant du catalogue YourCut 1320 (statut a_creer, priorité P0 canonique du registre gelé 72) sans doublon avec les autres agents. Utiliser pour « lot suivant », « catalogue à créer », brancher un canonique restant (job_priority_set, publish_*) ou regrouper des ids en double. Ne pas utiliser pour un prototype yourcut/catalogue/*_sim, un Short, ni le déploiement MCP Quantum (dernière étape, décision Nlox).
---

# YourCut — lot catalogue P0 suivant, sans doublon

Un lot = un outil canonique du registre gelé branché de bout en bout
dans le produit local, prouvé par exécution réelle. Un prototype
`yourcut/catalogue/agent_*` ou `*_sim` n'est jamais un lot livré :
0 import produit = pas une fonctionnalité.

## 1. Choisir le lot (anti-doublon d'abord)

```sh
python3 docs/skills/yourcut-catalogue-p0/scripts/select_next_lot.py --repo .
```

- Code 0 : `next_lot` = premier canonique P0 ni revendiqué dans
  l'arbre de travail git ni bloqué. C'est le lot, pas un autre.
- Code 3 : aucun lot libre. Ne pas recoder un lot revendiqué (un
  autre agent le code déjà : le vérifier dans `git diff`), ne pas
  simuler un lot bloqué (ex. `publish_*` sans connecteur plateforme
  injecté par l'hôte = refus honnête, jamais un faux succès).
  Livrer alors le constat + un livrable non conflictuel, ou attendre
  l'intégration.
- Doublons catalogue : plusieurs ids `a_creer` peuvent décrire la
  même fonctionnalité sous des noms proposés différents (ex. 876
  `job_set_priority` + 997 `jobs_set_priority` → un seul canonique
  `job_priority_set`). Le sélecteur les regroupe par signature ;
  un seul branchement les couvre, les alias ne sont jamais exposés.
- Avant d'écrire : `git status --short` + `git diff --stat` sur la
  zone visée. Si les fichiers du lot bougent déjà (autre agent),
  arrêter ce lot, retirer ses propres fragments entrelacés, le dire.

## 2. Coder dans le produit, pas à côté

Ordre de branchement d'un canonique (tous les compteurs bougent
ensemble, sinon les tests de parité échouent) :

1. Moteur/store réel (`yourcut/mcp/jobs.py`, `yourcut/core/…`,
   `yourcut/export/…`) : logique + persistance si l'état survit au
   redémarrage, refus typés honnêtes (jamais un fichier latéral que
   rien ne lit).
2. Adaptateur `yourcut/mcp/registry_tools.py` : schéma typé fermé
   (`additionalProperties: false`, enums fermés, bornes), catégorie
   explicite (lecture / écriture approuvée signée / plan approuvé /
   file de jobs comme `job_cancel`), retrait de `REFUSAL_REASONS`.
3. `yourcut/mcp/registry.py` : ajouter le nom à
   `BRANCHES_CANONIQUES` (compteur 29→30/34…), docstring à jour.
4. `yourcut/mcp/scopes.py` : scope + niveau d'approbation alignés
   (scope ≠ approbation ; réversible local mono-utilisateur =
   comme `job_cancel`, génération/rendu/publication = renforcée).
5. `yourcut/mcp/server.py` : dispatch réel (injecter le gestionnaire
   vivant si besoin), compteurs et commentaires à jour.
6. CLI `yourcut/cli/` si l'outil doit être pilotable hors MCP, et
   docs (`yourcut/mcp/README.md`, `docs/cli/SKILL.md`) : mêmes
   chiffres partout, aucun compteur sans formule.

## 3. Prouver (evidence-based-completion)

- Un test par outil branché, sur le comportement réel, pas sur la
  présence d'une chaîne : ex. priorité = ordre d'exécution mesuré
  avec un worker bloqué, pas seulement le champ persisté.
- Refus prouvés : scope insuffisant, argument brut, état invalide
  (job en cours/terminal), alias jamais listé dans `tools/list`.
- Suites à relancer et citer avec leur sortie réelle :
  `yourcut.mcp.tests.test_registry`, `test_registry_tools`,
  `test_server`, `yourcut.mcp.test_scopes`, tests du moteur touché.
- Matrice : ne passer les ids couverts en `codee_non_prouvee` /
  `disponible_prouvee_ia` qu'après preuve bout en bout via l'outil
  IA local ; régénérer `MATRICE-1320.md` depuis les JSON agents,
  jamais à la main ligne par ligne sans la source.
- Lister explicitement le non-vérifié : appareil réel, binaire
  release, MCP Quantum live (non déployé, dernière étape), compte
  plateforme. Un test vert local n'est pas une preuve produit livré.

## 4. Anti-slop

- Aucun nom d'outil inventé hors registre gelé ; aucune valeur
  (codec, plateforme, priorité) transformée en outil séparé : enum.
- Aucun compteur recopié d'un document daté sans re-mesure sur
  disque (l'arbre bouge pendant les vagues d'agents).
- Aucun secret, aucun achat, aucune publication ; staging nominatif
  par lot, jamais `git add -A` dans un arbre partagé.
