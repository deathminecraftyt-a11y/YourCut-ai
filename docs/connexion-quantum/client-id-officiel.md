# Client_id officiel YourCut pré-enregistré — préparation

Date : 2026-12-22. Zone : préparation seulement. **Rien n'est
enregistré côté serveur, rien n'est activé dans le produit, aucun
secret n'existe ni ne doit exister.** Source machine :
`yourcut/connexion/clients_officiels.py` (+ 11 tests
`test_clients_officiels.py`). Contexte : audit
`docs/connexion-quantum.md` P1-3, audit 2026-12-22 P0-1, décision
Nlox « `yourcut.*` dans le MCP unique en toute dernière étape ».

## Pourquoi pré-enregistrer (et pas le DCR libre)

Le MCP Quantum accepte l'enregistrement dynamique (DCR) pour les
clients IA tiers. Pour l'app officielle, le DCR libre est usurpable :
n'importe qui peut enregistrer un client nommé « YourCut AI » avec un
logo copié et envoyer un lien d'autorisation à une victime. Donc :

- les clients officiels sont **pré-enregistrés côté serveur**
  (`quantum-mcp`), nom/logo affichés seulement pour eux ;
- le DCR libre reste ouvert aux tiers, libellé **« application non
  vérifiée »** sur l'écran de consentement, noms réservés refusés
  ou libellés ;
- **Nlox ne saisit jamais un `client_id`** : c'est de la plomberie.
  L'agent/opérateur enregistre le client côté serveur ; le seul
  geste de Nlox est le consentement sur la page d'auth unique
  (skill `connector_setup_verification`).

## Les deux clients préparés

Clients **publics** : `token_endpoint_auth_method = "none"`, aucun
`client_secret` (un secret dans un binaire/PWA distribué n'est pas
un secret), authentification par **PKCE S256 obligatoire**,
`response_type=code` seul, grants `authorization_code` +
`refresh_token` (rotation, réutilisation = révocation de famille).

| | `yourcut-natif` (proposé) | `yourcut-web` (proposé) |
|---|---|---|
| Type | app bureau native | PWA web |
| Redirect | loopback `http://127.0.0.1:<port éphémère>/oauth/callback`, chemin exact, seul le port varie (RFC 8252 §7.3) | URI HTTPS **exactes**, liste vide tant que l'origine de déploiement n'est pas décidée — aucune URI devinée, aucun wildcard |
| Scopes autorisés | `quantum:yourcut:read`, `quantum:yourcut:write` | `quantum:{chat,wiki,search,hub,releases}:{read,write}` |
| Défaut demandé | `quantum:yourcut:read` seul, `write` en escalade incrémentale | lecture ×5, écriture opt-in par service |
| Jamais | `quantum:full`, scopes d'autres services | `quantum:full`, `quantum:yourcut:*` tant que non live |
| Refresh token | coffre OS uniquement | mémoire seule |

Les `client_id` ci-dessus sont des **propositions** (déjà celles des
tests) : ils ne deviennent officiels que par l'enregistrement
serveur. Le validateur du manifeste refuse tout champ secret même
imbriqué, issuer repointé, PKCE `plain`, grant implicite/mot de
passe, `quantum:full`, redirect wildcard/fragment, loopback autre
que `127.0.0.1` au chemin exact, `client_id` mal formé ou en double.

## Enregistrement côté serveur (le jour venu, dépôt `quantum-mcp`)

Ordre imposé — serveur prouvé **avant** de toucher les clients :

1. Décision explicite de Nlox d'ouvrir la dernière étape MCP.
2. Enregistrer les deux clients avec exactement les champs du
   manifeste (seed/config serveur, pas de DCR) ; réserver les noms
   « YourCut AI », « YourCut AI by Quantum », « YourCut ».
3. Décider l'origine de déploiement de la PWA et figer ses URI de
   redirect exactes dans le manifeste **et** côté serveur, même lot.
4. Exposer `quantum:yourcut:read/write` dans
   `/.well-known/oauth-authorization-server` et `/whoami`
   authentifié `{authenticated, role}`.
5. Prouver, preuves réelles à l'appui (pas « connecté » sur parole) :
   - authorize avec redirect invalide/autre chemin/autre hôte refusé ;
   - PKCE absent ou `plain` refusé, code rejoué refusé ;
   - client DCR nommé « YourCut AI » affiché « non vérifié » ;
   - flux complet natif (loopback) et web, `whoami` confirmé ;
   - refresh roté, ancien rejoué → famille révoquée + alerte ;
   - révocation (`/revoke` + page compte/appareils) effective.
   Cocher alors `preuves_serveur` du manifeste, une par une, avec
   la preuve de chacune.
6. Seulement ensuite, même lot : poser `clientId: "yourcut-web"`
   dans `yourcut/web/app.js`, livrer `yourcut-natif` comme défaut
   natif (la config locale `YOURCUT_OAUTH_CLIENT_ID` devient un
   override de dev, affiché comme tel), mettre à jour les tests qui
   assertent l'inactivité (`clientId: null`) et les README.
7. Test final en compte vierge sur la page d'auth unique, téléphone
   390 px : « Tout accepter » agit et redirige, compte déjà connecté
   reconnu, mauvais mot de passe = erreur générique, un outil lu et
   une écriture approuvée exécutés bout en bout. Dire quelle route a
   fait le travail (MCP ou navigateur), jamais l'une pour l'autre.

## Rollback

Révoquer/désactiver les deux clients côté serveur suffit à couper la
connexion (les tokens émis deviennent inutilisables après révocation
de famille) ; côté produit, remettre `clientId: null` redésactive le
bouton web sans autre changement. Aucun secret à faire tourner :
il n'y en a pas.

## État honnête au 2026-12-22

- Manifeste + validateur + tests : **prêts** (11 tests OK).
- Serveur : clients **non enregistrés**, scopes `quantum:yourcut:*`
  **non live**, `/whoami` **404** (audit du jour) → activation
  refusée par `pret_a_activer()` avec raisons explicites.
- Produit : web `clientId: null`, bouton désactivé ; natif via
  config locale seulement ; aucun appel réseau de connexion.
- En attente de décision : ouverture de la dernière étape MCP,
  origine de déploiement de la PWA.
