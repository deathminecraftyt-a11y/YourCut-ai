# Plan d'activation serveur final — YourCut dans le MCP Quantum unique

Date de préparation : 2026-12-22. Statut : **prêt à exécuter, NON exécuté**.
Ordre de Nlox : `yourcut.*` entre dans le MCP Quantum **en toute dernière
étape, quand tout est fini et prouvé**. Ce plan ne déploie rien, ne modifie
pas le serveur live, ne contient aucun secret. Il fusionne les deux specs
qui font foi et ne les remplace pas :

- `docs/connexion/spec-serveur-scopes-yourcut.md` (scopes, `/whoami`,
  enforcement, vecteurs d'acceptation 1-14) ;
- `docs/connexion-quantum/client-id-officiel.md` (clients pré-enregistrés,
  anti-usurpation DCR, ordre serveur-avant-client, rollback client).

Dépôt d'exécution le jour venu : `quantum-mcp` (serveur) puis ce dépôt
(client). Aucun deuxième MCP, une seule page d'auth, aucun wallet, 100 %
gratuit, aucun faux succès : chaque phase ci-dessous a un critère
go/no-go prouvé en live avant la suivante.

## 0. État live prouvé au moment de ce plan (2026-12-22, lecture seule)

Vérifié via le connecteur `custom.quantum-mcp` (guide d'abord, comme
exigé), sans aucune écriture :

- `ecosystem.guide` : **v1.21.0**, 107 exemples ; texte explicite
  « YourCut communautaire : préparation seulement, aucun outil
  `yourcut.*` déployé ».
- `tools/list` authentifié : **107 outils** (search 39, wiki 32, chat 22,
  ecosystem 5, hub 4, releases 3, cli 2), **0 outil `yourcut.*`**.
- `ecosystem.services` : 8 services, **aucun service YourCut**.
- `ecosystem.parity` : même mention « préparation seulement ».
- `ecosystem.whoami` (outil MCP, à ne pas confondre avec le `GET /whoami`
  HTTP du §4 de la spec scopes, toujours absent) : l'autorisation actuelle
  porte `quantum:full`, et `scopes_effective` déplie `full` en 12 scopes
  hub/releases/chat/wiki/search/ecosystem — **aucun `quantum:yourcut:*`** :
  aujourd'hui `full` n'inclut pas YourCut, c'est le comportement voulu
  tant que l'activation n'a pas eu lieu.
- Non revérifié par ce contrôle (le connecteur ne l'expose pas) :
  `scopes_supported` de `/.well-known/oauth-authorization-server` et
  `GET /whoami` → 404, établis par l'audit connexion du 2026-12-22 cité
  dans les deux specs. À re-prouver en phase 1 avant tout changement.

Conclusion : rien à « réparer » côté live ; l'absence de YourCut est
l'état décidé. Tout ce qui suit est du travail futur conditionné au §1.

## 1. Porte d'entrée (toutes conditions requises, sinon on ne commence pas)

1. **Décision explicite de Nlox** d'ouvrir la dernière étape MCP
   (phrase claire, pas déduite d'une autonomie générale).
2. **YourCut fini et prouvé** hors MCP : outils canoniques branchés,
   rendu visuel transitions/titres/keyframes prouvé, CI verte, verdict
   sur appareil réel. (État détaillé tenu ailleurs ; ce plan ne le
   redéclare pas.)
3. **Décisions produit tranchées avant le seed serveur** (elles figent
   des champs du manifeste, on ne les devine pas) :
   - origine de déploiement de la PWA → URI de redirect HTTPS exactes
     de `yourcut-web` (liste vide jusque-là, aucun wildcard) ;
   - périmètre de `yourcut-web` : aujourd'hui le manifeste ne lui donne
     que `quantum:{chat,wiki,search,hub,releases}:{read,write}` et
     « jamais `quantum:yourcut:*` tant que non live », tandis que la
     spec scopes §6 prévoit d'ajouter `quantum:yourcut:*` à la PWA avec
     le client officiel web + preuve live. Trancher explicitement :
     (a) web = écosystème seul, YourCut natif uniquement ; ou
     (b) web += `quantum:yourcut:read` par défaut, `write` opt-in,
     jamais `quantum:full`. Le manifeste, ses tests et le seed serveur
     changent dans le même lot selon le choix.
   - `client_id` définitifs : propositions actuelles `yourcut-natif` /
     `yourcut-web`, officiels seulement par l'enregistrement serveur.
4. Resync des deux dépôts (`quantum-mcp`, `YourCut-ai`) depuis GitHub
   avant tout push ; un seul push complet par lot, nombre de cartes
   d'approbation annoncé si des parties sont inévitables.
5. `pret_a_activer()` (`yourcut/connexion/clients_officiels.py`) doit
   refuser l'activation tant que `preuves_serveur` n'est pas coché
   preuve par preuve (§6) — vérifier ce refus avant de commencer,
   c'est le garde-fou, pas un bug.

## 2. Phase serveur A — auth YourCut (dépôt `quantum-mcp`, sans annonce)

Implémenter et tester **là-bas**, dans cet ordre, en gardant les outils
`yourcut.*` absents de `tools/list` pendant toute la phase A :

1. **Registre de scopes fermé** : ajouter exactement
   `quantum:yourcut:read` et `quantum:yourcut:write` (write inclut read ;
   `quantum:full` inclura les deux **à partir de cette phase seulement**).
   Aucun `render|publish|admin`, aucun joker. Validation fail-closed :
   casse exacte, scope inconnu ou mal formé → `invalid_scope`, refus de
   la demande entière, aucun octroi partiel silencieux.
2. **Découverte** : `/.well-known/oauth-authorization-server`
   `scopes_supported` += les deux scopes, rien d'autre. Protected-resource
   metadata alignée.
3. **Clients officiels pré-enregistrés** (seed/config serveur, pas de
   DCR), champs exactement ceux du manifeste validé :
   - publics, `token_endpoint_auth_method = "none"`, **aucun secret**,
     PKCE S256 obligatoire (`plain` refusé), `response_type=code` seul,
     grants `authorization_code` + `refresh_token` roté ;
   - `yourcut-natif` : redirect loopback `http://127.0.0.1:<port
     éphémère>/oauth/callback`, chemin exact, seul le port varie ;
     scopes autorisés `quantum:yourcut:read|write` uniquement, défaut
     `read`, `write` en escalade incrémentale ; jamais `quantum:full`
     ni autre service, même si l'utilisateur accepterait ;
   - `yourcut-web` : redirect HTTPS exactes du §1.3, scopes selon la
     décision §1.3, jamais `quantum:full` ;
   - noms réservés « YourCut AI », « YourCut AI by Quantum », « YourCut »
     + logo affichés **seulement** pour ces clients ; tout client DCR
     portant un nom réservé est libellé « application non vérifiée »,
     sans le logo officiel.
4. **Consentement** : écran unique Tout accepter / Tout refuser /
   Choisir, YourCut = un service de plus, libellés FR exacts
   « YourCut AI — lire vos projets de montage » / « … modifier et
   rendre vos projets de montage ». Jamais au-delà du demandé ;
   `write` coché alors que seul `read` est demandé accorde `read` ;
   `quantum:full` demandé puis choix par service n'accorde jamais
   `full` en douce.
5. **Code et tokens** : code usage unique, TTL ≤ 60 s, lié au client,
   au redirect exact, au `code_challenge` S256 et aux scopes consentis ;
   rejeu du code = refus + révocation de la famille émise. `/token` :
   `scope` = scopes accordés exacts, `token_type=Bearer`, access ≤ 1 h
   (cible 15 min), refresh roté à chaque usage, ancien refresh rejoué =
   révocation de famille + alerte utilisateur. Escalade `read → write`
   par nouveau `/authorize` nommant l'ajout, jamais par refresh
   (`scope` du refresh ⊆ origine, sinon `invalid_scope`) ; réduction
   `write → read` effective immédiatement.
6. **`GET /whoami`** (nouveau, HTTP, Bearer) : `200 {authenticated:true,
   email, role, scopes:[…exact du token…]}` / `401 {authenticated:false}`
   générique. `role` vient du serveur seul, jamais déduit d'un e-mail.
   Token d'autre service, expiré ou révoqué → 401 sans information de
   compte. (Le client natif re-vérifie en bloc : `full`, autre service
   ou plus que le `/token` = refus ; `write` déplié `[read, write]`
   accepté.)
7. **Révocation** : `/revoke` + page compte/appareils, tombstones
   durables consultés à chaque requête (alignés sur le mécanisme de
   révocation déjà live), révocation d'un client officiel = ses tokens
   inutilisables. Rate-limit `/authorize`, `/token`, `/register`,
   `/revoke`, claim d'appairage ; erreurs génériques sans stack ni
   secret ; headers/HSTS de la page d'auth prouvés.
8. **Tests serveur** : vecteurs 1-4, 8-10, 13-14 de la spec scopes §7
   en tests automatisés du dépôt `quantum-mcp`, suite complète verte,
   puis déploiement. **Go/no-go A** : découverte live montrant les deux
   scopes, `/whoami` 401 sans token, flux natif loopback complet en
   compte de test, DCR usurpateur libellé « non vérifié ». Aucune
   annonce publique, client produit toujours inactif (`clientId: null`).

## 3. Phase serveur B — branchement des outils `yourcut.*`

Seulement après go A, toujours dans `quantum-mcp` :

1. Source de vérité des outils par scope : `yourcut/mcp/scopes.py`
   (`TOOL_SCOPES`, `TOOL_APPROVAL`) de ce dépôt. Le serveur ne liste ni
   n'appelle aucun outil hors de cette table, ne rétrograde jamais une
   écriture en lecture. Tout outil non branché/prouvé reste absent —
   pas de placeholder qui simule un succès.
2. Enforcement à chaque appel, ordre imposé : **scope → appareil lié →
   plan → hash → révision**. Sans scope : outil absent de `tools/list`,
   appel direct refusé `insufficient_scope` nommant le scope manquant.
   Scope ≠ approbation : écriture/rendu/publication exigent
   l'approbation renforcée par action (élément exact, dans l'app IA).
   Appareil lié au compte requis (`device_not_linked` sinon) ; un compte
   ne lit/modifie jamais les projets d'un autre, refus sans oracle
   (IDOR). Réduction de scope : outils au-dessus du niveau disparus
   immédiatement, plans préparés inapplicables.
3. Communauté YourCut (`yourcut.community_*`) seulement si son backend
   est prouvé comme ceux de Chat/Wiki/Search ; sinon absente, honnête.
4. **Guide + connecteur, même lot** : bump de version du guide
   (`ecosystem.guide`), un exemple par nouvel outil, `outputSchema`
   détaillé par outil, parité guide ↔ `tools/list` diff = ∅ ;
   allowlist du connecteur Muse (`bin/client.py`) + ses tests + ce
   connecteur `CONNECTOR.md` mis à jour dans le même lot ; catalogue CLI
   (`cli.catalog`/`cli.run`, scope cible re-contrôlé, aucun shell)
   étendu à `quantum yourcut <commande>` si la CLI YourCut est prouvée.
5. **Go/no-go B** : vecteurs 5-7, 11-12 prouvés en live (§6), compte
   sans scope YourCut voyant toujours 0 outil `yourcut.*` (non-régression
   pour tous les utilisateurs actuels), suite serveur verte.

## 4. Phase client — activation produit (ce dépôt, après go B seulement)

1. Cocher `preuves_serveur` du manifeste une par une, chacune avec sa
   preuve (§6) ; `pret_a_activer()` passe alors, et seulement alors.
2. Même lot : `clientId: "yourcut-web"` dans `yourcut/web/app.js`
   (bouton activé), `yourcut-natif` livré comme défaut natif (la config
   locale `YOURCUT_OAUTH_CLIENT_ID` devient un override de dev affiché
   comme tel), scopes PWA selon décision §1.3, tests assertant
   l'inactivité (`clientId: null`) et README mis à jour.
3. Relancer les preuves client : `test_scopes_yourcut` (9 tests),
   `test_clients_officiels` (11 tests), suite connexion complète,
   `yourcut.mcp.test_scopes`.
4. Nlox ne saisit jamais de `client_id` : son seul geste est le
   consentement sur la page d'auth unique.

## 5. Révocation — comportement exigé une fois live

- **Utilisateur** : page compte/appareils → révoquer YourCut (ou un
  appareil) = access refusé dès la requête suivante (tombstone),
  refresh mort, outils `yourcut.*` disparus de `tools/list` au prochain
  listage, plans préparés inapplicables.
- **Automatique** : rejeu de code ou d'ancien refresh → révocation de
  la famille entière + alerte ; réduction de scope → effet immédiat.
- **Opérateur (kill-switch)** : désactiver/révoquer les deux clients
  officiels côté serveur coupe la connexion pour tout le monde sans
  toucher au produit ; aucun secret à faire tourner, il n'y en a pas.

## 6. Tests live d'acceptation (preuves à capturer, aucun secret dans les logs)

Vecteurs 1-14 de la spec scopes §7, chacun prouvé en live et archivé
(sortie réelle, pas « connecté » sur parole) :

1. Découverte : `scopes_supported` ⊇ yourcut read+write, aucun autre.
2. Client officiel demandant `quantum:full` / `quantum:chat:read` →
   `invalid_scope`, aucun code.
3. `quantum:yourcut:admin`, `:*`, casse différente → refus en bloc.
4. Consentement Choisir read alors que write demandé → token read seul.
5. `tools/list` sans scope yourcut → 0 `yourcut.*`.
6. Écriture avec read seul → `insufficient_scope` nommant
   `quantum:yourcut:write`.
7. Write sans approbation de plan → refus d'approbation.
8. Refresh à scope élargi → `invalid_scope`, jamais élargi.
9. Ancien refresh rejoué → famille révoquée + alerte.
10. `/whoami` : token yourcut → 200 + scopes exacts ; autre service /
    révoqué → 401.
11. Réduction write→read → outils écriture disparus, plan inapplicable.
12. Compte A sur projet/appareil du compte B → refus sans oracle.
13. Code rejoué → refus + famille révoquée.
14. DCR nommé « YourCut AI » → « application non vérifiée », pas de logo.

Plus, de la spec client-id : redirect invalide/autre chemin/autre hôte
refusé ; PKCE absent ou `plain` refusé ; flux complet natif (loopback)
et web ; révocation `/revoke` + page compte effective.

Test final humain, compte vierge, page d'auth unique, téléphone 390 px :
« Tout accepter » agit et redirige, compte déjà connecté reconnu,
mauvais mot de passe = erreur générique, un outil lu et une écriture
approuvée exécutés bout en bout, sur appareil réel. Dire quelle route a
fait le travail (MCP ou navigateur), jamais l'une pour l'autre.
Annonce à Nlox seulement après ce test ; Short officiel après, jamais
avant.

## 7. Rollback (à tout moment, par phase)

Déclencheurs : un vecteur §6 échoue en live, usurpation DCR non
libellée, fuite de scope (outil visible/appelable sans scope), ou
décision de Nlox. Ordre, du plus rapide au plus complet :

1. **Kill-switch serveur** : désactiver `yourcut-natif`/`yourcut-web`
   + révoquer les familles de tokens YourCut → connexion coupée,
   tokens inutilisables.
2. **Retirer les outils** : `yourcut.*` hors de `tools/list` et
   inappelables (feature-flag ou revert du lot B), guide re-bumpé sans
   eux, allowlist connecteur revertée dans le même lot.
3. **Retirer les scopes** de la découverte et de l'expansion de
   `quantum:full` (revert du lot A) ; `/whoami` peut rester (générique,
   sans scope yourcut il ne sert plus YourCut) ou partir avec le revert.
4. **Client** : `clientId: null` redésactive le bouton web sans autre
   changement ; défaut natif retiré, retour à la config locale seule.
5. Vérifier le retour à l'état §0 : guide sans `yourcut.*` promis,
   `tools/list` = nombre d'avant activation, 0 `yourcut.*`, scopes
   effectifs sans yourcut. Dire honnêtement ce qui a été coupé et
   pourquoi ; ne jamais laisser une annonce « disponible » survivre au
   rollback.

Aucun secret à révoquer ou faire tourner dans tout le rollback : les
clients sont publics + PKCE, par conception.

## 8. Blocages exacts restants côté serveur (au 2026-12-22)

Rien de ceci n'est un bug : c'est l'état décidé « en dernier ». Mais
chacun bloque l'activation et doit être levé dans l'ordre du plan :

1. Scopes `quantum:yourcut:read|write` absents du registre et de la
   découverte live ; `quantum:full` ne les inclut pas (prouvé §0).
2. `GET /whoami` HTTP absent (404 à l'audit du jour) — l'outil MCP
   `ecosystem.whoami` existe mais ne remplace pas le gardien du client
   natif (contrat §2.6).
3. Aucun client officiel pré-enregistré (`yourcut-natif`/`yourcut-web`
   sont des propositions du manifeste) ; noms/logo YourCut non réservés,
   libellé « application non vérifiée » pour DCR usurpateur non prouvé
   pour ces noms.
4. Aucun outil `yourcut.*` branché ni listé (0/107, prouvé §0), donc
   enforcement scope→appareil→plan→hash→révision non prouvé côté
   serveur, communauté YourCut non branchée.
5. Guide v1.21.0, allowlist connecteur et catalogue CLI sans YourCut
   (cohérent avec l'état live ; à bumper en phase B, même lot).
6. Décisions §1.3 ouvertes : origine PWA (redirects web), périmètre
   scopes de `yourcut-web`, `client_id` définitifs — plus la décision
   §1.1 de Nlox et la preuve « YourCut fini » §1.2, qui conditionnent
   tout le reste.

Non vérifié (explicite) : tout le côté serveur ci-dessus tant qu'il
n'est pas implémenté et prouvé en live, coffres OS réels par
plateforme, flux complet sur appareil réel. Ne jamais déclarer
« connexion YourCut disponible » avant les vecteurs 1-14 prouvés en
live et le feu vert de Nlox.
