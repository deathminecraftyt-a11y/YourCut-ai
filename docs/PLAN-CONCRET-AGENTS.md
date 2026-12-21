# Plan concret YourCut — gestion des agents

## Règles
- Montée contrôlée selon fluidité, plafond 19 agents simultanés sauf stabilité prouvée.
- Chaque agent : un skill réel, une zone exclusive, une tâche mesurable, preuves locales.
- Partie par partie avec checkpoints, reprise depuis dernière partie verte.
- Local d'abord, push main seulement quand parfait et testé.
- Aucun achat, aucun secret, aucune commande brute Craft, approbation contenu exact.
- MCP Quantum unique déployé en dernier, Short officiel après.

## Ordre concret
1. Fermer MCP Craft lecture seule dans FilmCraft, EffectCraft, SoundCraft. Preuve : tools/list verrouillé par tests.
2. Connexion compte Quantum réelle : OAuth PKCE natif, whoami, révocation serveur, écrans natifs, retirer email livré.
3. Approbation signée branchée partout, CLI approve avec contenu exact et hash.
4. Noyau : symlinks, verrous, snapshots, assets, migrations sans perte.
5. Moteurs : HLS confiné, MLT borné, run_bounded fini, captions/voix bornées.
6. Brancher 34 outils canoniques restants par vagues, cœur gelé 72.
7. Créer fonctionnalités manquantes prioritaires du catalogue 1320, prouver les codées.
8. Montage complet par IA prouvé bout en bout via CLI et MCP local, aperçus avant/après.
9. Licence, notices, marques, CI vrais tests Rust/Python/JS, notes release.
10. Captures finales clair/sombre, thème clair, français, identité YourCut.
11. Intégration par zones, tests complets, push main parfait, release complète SHA256.
12. Intégrer YourCut + CLI complet dans MCP Quantum unique, guide, déployer, retester live.
13. Short de test officiel QA complète, publication test après MCP.

## Gestion
- 10 gestionnaires dans le plafond : file, attribution immédiate à chaque agent fini, aucun inactif.
- Checkpoint à chaque vague : fait prouvé, non vérifié, blocage exact, reste.
- Réduction immédiate si saturation, timeouts ou crash probable.
