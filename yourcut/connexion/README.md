# Connexion Quantum — prototype local

Prototype testable de l'interface de connexion Quantum pour YourCut :
modèle d'état, faux backend en mémoire, projection d'interface.
**Aucun réseau réel, aucun secret, Python stdlib uniquement, fail-closed.**

## Fichiers

- `modele.py` — état : compte, registre fermé des services de
  l'écosystème (Quantum AI, Wiki-AI, Quantum Search, YourCut, Quantum
  MCP), scopes autorisés par service, appairage par code (empreinte
  SHA-256 seulement, expiration 10 min, 3 tentatives max, usage unique),
  octrois, révocation, sérialisation stricte sans secret.
- `backend_factice.py` — backend simulé déterministe (`panne=True` pour
  prouver le fail-closed, `octrois_supplementaires` pour simuler un
  backend qui renvoie plus que demandé). Le code factice est dérivé d'un
  compteur : jamais en production.
- `service.py` — orchestration + `vue_interface()` : modèle d'affichage
  de l'écran « Connexion Quantum » (compte, services, scopes accordés,
  actions possibles), sans framework d'UI.
- `tests/test_connexion.py` — tests unittest.

## Règles fail-closed

- Service ou scope inconnu, demande partiellement invalide, backend qui
  renvoie plus que demandé : refus en bloc, aucun octroi partiel.
- Backend injoignable à l'appairage/confirmation : on reste déconnecté.
- Backend injoignable à la révocation : la révocation locale s'applique
  quand même (accès nié) et reste marquée « en attente ».
- Session ou code expirés, octroi révoqué : `a_scope` répond faux.
- Aucun jeton/mot de passe/code en clair dans le modèle, la vue ou la
  sérialisation ; un état restauré avec une clé secrète est refusé.
- Un appairage en cours n'est jamais persisté : redémarrage = déconnecté.

## Lancer les tests

```sh
python3 -m unittest yourcut.connexion.tests.test_connexion -v
```

## Reste à brancher (hors prototype)

Vrai backend Quantum (génération aléatoire du code côté serveur,
consentement, jetons au coffre système — jamais dans ce modèle),
écran UI réel au style Quantum, persistance chiffrée de l'état.

## Accueil natif (premier lancement) — `accueil.py`

Modèle d'état de l'écran d'accueil des apps natives, spec complète
dans `docs/connexion/accueil-natif.md` : quatre états
(`inconnu` / `non_connecte` / `connecte` / `local_sans_compte`),
e-mail suggéré pré-rempli `nloxyt.official@gmail.com` **sans aucun
privilège**, admin seulement si le `whoami` serveur confirme
`role == "admin"`, OAuth dans le navigateur système (intention
`ouvrir_navigateur_systeme`, aucun mot de passe dans l'app),
« Continuer sans compte » toujours disponible, persistance du choix
seul (schéma `yourcut.connexion.accueil/1`, fichier 0600, aucun
secret/rôle/état connecté restaurable).

```sh
python3 -m unittest yourcut.connexion.tests.test_accueil -v
```
