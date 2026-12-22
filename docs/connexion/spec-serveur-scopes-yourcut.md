# Spec serveur — scopes `quantum:yourcut:*` (à implémenter, NON déployée)

Date : 2026-12-22. Zone : connexion Quantum, scopes YourCut côté
client + spécification serveur. Méthode : skill
`vibe-coding-security-audit` (points 5, 9, 10, 13, 20, 21).
**Aucun déploiement MCP** : décision Nlox, `yourcut.*` entre dans le
MCP Quantum unique en toute dernière étape, quand tout est fini et
prouvé. Ce document est le contrat que le dépôt `quantum-mcp`
devra implémenter et prouver **là-bas** avant toute annonce.

État live prouvé le 2026-12-22 (audit connexion) :
`scopes_supported` du serveur ne contient **aucun**
`quantum:yourcut:*`, `GET /whoami` → 404, aucun `client_id`
officiel YourCut pré-enregistré. Tout ce qui suit est donc
**exigé, pas acquis**.

## 1. Scopes (registre fermé)

| Scope | Sens | Inclut |
|---|---|---|
| `quantum:yourcut:read` | lire projets/timelines/assets/aperçus/QA | — |
| `quantum:yourcut:write` | modifier et rendre | `read` |
| `quantum:full` | tout l'écosystème, YourCut inclus | `read` + `write` |

- Aucun autre scope YourCut au MVP : pas de
  `quantum:yourcut:render|publish|admin`, pas de joker
  `quantum:yourcut:*`. Rendu/publication = `write` + approbation
  renforcée par action (scope ≠ approbation).
- Validation stricte, fail-closed : casse exacte, pas d'espace,
  pas de scope inconnu toléré « au cas où ». Un scope inconnu dans
  une demande refuse la demande entière (`invalid_scope`), jamais
  d'octroi partiel silencieux.
- Source de vérité locale des outils par scope :
  `yourcut/mcp/scopes.py` (`TOOL_SCOPES`, `TOOL_APPROVAL`) —
  le serveur ne doit ni lister ni appeler un outil `yourcut.*`
  hors de cette table, ni rétrograder une écriture en lecture.

## 2. Découverte et enregistrement client

- `/.well-known/oauth-authorization-server` :
  `scopes_supported` ajoute exactement
  `quantum:yourcut:read` et `quantum:yourcut:write` (rien d'autre).
- Client officiel YourCut **pré-enregistré** côté serveur (nom/logo
  réservés, redirect loopback `127.0.0.1` port éphémère en
  correspondance de chemin exacte, liens HTTPS revendiqués sur
  mobile). Son `client_id` public est livré dans l'app ; aucun
  secret client embarqué (client public + PKCE S256).
- Le client officiel ne peut demander que
  `quantum:yourcut:read|write` : toute demande `quantum:full` ou
  d'un autre service avec ce `client_id` est refusée
  (`invalid_scope`), même si l'utilisateur accepterait. Le client
  applique déjà la même allowlist (défense en profondeur, §6) ;
  le serveur reste l'autorité.
- Clients IA tiers (DCR/CIMD) : peuvent demander les scopes
  YourCut comme les autres services, écran de consentement avec
  libellés FR exacts (« YourCut AI — lire vos projets de
  montage » / « … modifier et rendre vos projets de montage »),
  « application non vérifiée » si DCR libre usurpant le nom.

## 3. Consentement et émission

- Écran unique Tout accepter / Tout refuser / Choisir : YourCut =
  un service de plus. Jamais au-delà du demandé ; `write` choisi
  alors que seul `read` est demandé accorde `read` ;
  `quantum:full` demandé puis choix par service n'accorde jamais
  `full` en douce (modèle prouvé : `resolve_consent`).
- Code d'autorisation : usage unique, TTL ≤ 60 s, lié au client,
  au redirect URI exact, au `code_challenge` S256 et aux scopes
  consentis ; réutilisation = révocation de la famille émise.
- `/token` : `scope` renvoyé = scopes accordés exacts (sous-ensemble
  du demandé), `token_type=Bearer`, access ≤ 1 h (cible 15 min),
  refresh roté à chaque usage, réutilisation d'un ancien refresh =
  révocation de la famille + alerte utilisateur.
- Escalade `read → write` : nouveau flux `/authorize` avec nouvel
  écran nommant l'ajout ; jamais d'élargissement par refresh
  (`scope` du grant refresh ⊆ scopes d'origine, sinon
  `invalid_scope`). Réduction possible sans ré-appairage,
  effective immédiatement (outils au-dessus du niveau : ni listés
  ni appelables, plans préparés inapplicables).

## 4. `GET /whoami` (gardien du client natif)

Authentifié Bearer, réponses bornées, erreurs génériques :

```json
200 { "authenticated": true, "email": "…", "role": "user",
      "scopes": ["quantum:yourcut:read"] }
401 { "authenticated": false }
```

- `authenticated` booléen strict ; `role` serveur seulement
  (`admin` jamais déduit d'un e-mail) ; `scopes` = scopes du token
  présenté, liste exacte (le client refuse en bloc si `scopes`
  contient `full`, un autre service, ou plus que le `/token` —
  `write` déplié en `[read, write]` accepté).
- Un token d'un autre service ou expiré/révoqué → 401, aucune
  information de compte dans la réponse.

## 5. Enforcement MCP (quand `yourcut.*` sera branché, dernière étape)

Ordre imposé à chaque appel : **scope → appareil lié → plan →
hash → révision**. Sans le scope : outil absent de `tools/list`,
appel direct refusé `insufficient_scope` nommant le scope manquant
(pas d'oracle sur l'existence des projets d'autrui, point 10/IDOR :
un compte ne lit/modifie jamais les projets d'un autre, appareil
lié au compte requis en plus du scope → `device_not_linked`).
Rate-limit sur `/authorize`, `/token`, `/register`, `/revoke` et
claim d'appairage (point 20) ; erreurs génériques sans stack ni
secret (points 4, 21) ; headers/HSTS de la page d'auth prouvés
(points 17-19).

## 6. Côté client — déjà prouvé localement (2026-12-22)

Allowlist yourcut-only à chaque couche, refus en bloc :
accueil (`accueil.SCOPES_AUTORISES = {read, write}`, défaut
`read` seul), client natif revalidé même en contournant l'accueil
(chaîne unique refusée), réponse `/token` gonflée refusée,
`whoami.scopes` contre-vérifié, enveloppe coffre OS yourcut-only,
`SessionNatif.a_scope` fail-closed (write ⇒ read ; full/autre
service/expirée = faux). Preuve :
`python3 -m unittest yourcut.connexion.tests.test_scopes_yourcut`
→ 9 tests OK ; suite connexion complète et `yourcut.mcp.test_scopes`
à relancer à chaque changement d'allowlist.

La PWA (`yourcut/web/`) exclut encore volontairement
`quantum:yourcut:*` (scope non live) : ne l'ajouter qu'avec le
`client_id` officiel web et la preuve live serveur, en gardant
lecture par défaut et jamais `quantum:full`.

## 7. Vecteurs d'acceptation serveur (à prouver dans `quantum-mcp`)

| # | Cas | Résultat exigé |
|---|---|---|
| 1 | Découverte | `scopes_supported` ⊇ yourcut read+write, aucun autre yourcut |
| 2 | Client officiel demande `quantum:full` ou `quantum:chat:read` | `invalid_scope`, aucun code émis |
| 3 | Demande `quantum:yourcut:admin` / `:*` / casse différente | `invalid_scope`, refus en bloc |
| 4 | Consentement Choisir read alors que write demandé | token `scope=quantum:yourcut:read` seul |
| 5 | `tools/list` sans scope yourcut | 0 outil `yourcut.*` listé |
| 6 | Appel écriture avec read seul | `insufficient_scope` nommant `quantum:yourcut:write` |
| 7 | Appel avec write, sans approbation de plan | refus approbation (scope ≠ approbation) |
| 8 | Refresh avec `scope` élargi | `invalid_scope`, famille inchangée ou révoquée selon politique, jamais élargie |
| 9 | Ancien refresh rejoué après rotation | famille révoquée + alerte |
| 10 | `/whoami` token yourcut / autre service / révoqué | 200+scopes exacts / 401 / 401 |
| 11 | Réduction write→read | outils écriture disparus immédiatement, plan préparé inapplicable |
| 12 | Compte A, projet/appareil du compte B | refus sans oracle (IDOR) |
| 13 | Code rejoué | refus + famille émise révoquée |
| 14 | DCR nommé « YourCut AI » | consentement « application non vérifiée », pas le logo officiel |

Non vérifié (explicite) : tout le côté serveur ci-dessus (hors de
ce dépôt, non déployé), `client_id` officiel, coffres OS réels par
plateforme, flux complet sur appareil réel. Ne jamais déclarer
« connexion YourCut disponible » avant les vecteurs 1-14 prouvés
en live et le feu vert de Nlox pour le branchement MCP.
