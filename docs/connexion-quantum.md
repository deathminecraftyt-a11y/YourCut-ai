# Connexion Quantum depuis YourCut — audit sécurité et spécification

Date : 2026-12-21. Méthode : skill `vibe-coding-security-audit`
(27 points, preuves dans le vrai code). Périmètre : la connexion du
compte Quantum **depuis l'application YourCut** (bureau d'abord) —
OAuth PKCE navigateur système, tokens au coffre OS, révocation,
scopes, anti-phishing. Aucun commit dans ce lot ; aucun code touché.

## Verdict honnête

> **Mise à jour 2026-12-22** : le code client existe désormais
> (`yourcut/connexion/client_natif.py`, `coffre_os.py`, `accueil.py`,
> 95 tests OK) mais n'est branché nulle part dans le produit, aucun
> `client_id` officiel n'est pré-enregistré, et le serveur live
> n'expose ni scope `quantum:yourcut:*` ni `/whoami` (404) — preuves
> dans `docs/audit-connexion-release-plateformes-2026-12-22.md`.
> Le verdict ci-dessous date du 2026-12-21, avant ce code.

**Il n'existe aujourd'hui aucun code de connexion Quantum dans
YourCut** : `yourcut/quantum_connection/` est un dossier vide, et un
grep `oauth|pkce|keyring|keychain|refresh_token|access_token` sur
`yourcut/` ne trouve que des listes de clés à expurger
(`core/read_tools.py:83`, `core/bundle.py:74`). Ce document est donc
un audit de conception + les exigences à prouver avant d'écrire la
première ligne, pas un audit de code existant. Ne jamais déclarer
« connexion sécurisée » avant les preuves du §9.

Trois flux à ne pas confondre (la confusion est elle-même un risque) :

| Flux | Qui s'authentifie | État prouvé |
|---|---|---|
| A. App YourCut → compte Quantum (ce document) | l'utilisateur, dans l'app | **à construire** |
| B. Client IA → MCP Quantum unique | l'utilisateur, dans son app IA | existant : OAuth 2.1 + PKCE S256 + DCR, endpoints `/authorize` `/token` `/register` `/revoke` sur `quantum-mcp-nlox.vercel.app`, vérifiés en ligne le 2026-12-20 (connecteur `custom.quantum-mcp`) ; scope `yourcut` **pas encore live** (décision Nlox 2026-12-21 : MCP en toute dernière étape) |
| C. Relais local YourCut → MCP (`yourcut/mcp/relay.py`) | l'appareil, par code d'appairage | code local présent, non déployé ; voir finding P1-1 |

Le flux A réutilise la même page d'auth Quantum unique que B
(directive grand public : un seul MCP, une seule page d'auth) ; il
n'ajoute ni mot de passe YourCut propre, ni inscription propre
(points 6-8 du skill : portés par le compte Quantum).

## Findings (avant implémentation)

### P0 — bloquent la mise en service de la connexion

1. **Aucun stockage de token n'existe, et le seul précédent local est
   mauvais.** Le relais lit son token appareil « depuis
   l'environnement » (`relay.py`, docstring). Une variable
   d'environnement fuit vers tout processus enfant — or l'audit final
   (`docs/audit-securite-final.md` P1-6) prouve que plusieurs moteurs
   héritent encore de l'environnement complet (FFmpeg, scènes,
   silences, MLT). Un token Quantum en variable d'environnement
   finirait donc dans l'environnement de moteurs qui décodent des
   médias non fiables. Exigence §5 : coffre OS uniquement, jamais
   d'environnement, jamais de fichier, et environnement des moteurs
   expurgé (fermer P1-6 avant de brancher A ou C).
2. **Le scope `quantum:yourcut:*` n'est pas live côté serveur** et le
   code serveur d'auth (`quantum-mcp`) n'est pas dans ce dépôt : TTL
   du code d'autorisation, rotation des refresh tokens, détection de
   réutilisation, headers de la page `/authorize` sont **non
   vérifiables ici**. Toute exigence §4-§7 portant sur le serveur est
   à prouver dans le dépôt `quantum-mcp` avant annonce, pas supposée
   acquise parce que le flux B fonctionne pour d'autres services.

### P1 — à fermer dans l'implémentation du flux A

3. **Usurpation de client par DCR.** Le flux B utilise
   l'enregistrement dynamique : n'importe qui peut enregistrer un
   client nommé « YourCut AI » avec un logo copié et envoyer un lien
   d'autorisation à une victime ; l'écran de consentement afficherait
   un nom non vérifié. Pour l'app officielle : client **pré-enregistré
   côté serveur** (ou métadonnées hébergées sur un domaine Quantum
   vérifié, type CIMD), nom/logo affichés seulement pour ce client,
   redirect URIs en correspondance exacte. Le DCR libre reste pour
   les clients IA tiers, avec libellé « application non vérifiée »
   sur l'écran de consentement.
4. **Redirect par schéma personnalisé (`yourcut://`) = hijackable**
   sur bureau : toute app locale peut revendiquer le schéma et
   recevoir le code. PKCE empêche l'échange sans le verifier, mais le
   code intercepté + une fuite du verifier suffisent, et l'UX
   d'erreur devient un vecteur de phishing. Exigence §4 : loopback
   `127.0.0.1` port éphémère sur bureau (RFC 8252), liens HTTPS
   revendiqués (App Links / Universal Links) sur mobile.
5. **Code d'appairage du relais (flux C) non spécifié côté entropie.**
   `relay.claim()` borne le code à 128 caractères mais rien ne fixe
   entropie, expiration, usage unique ni rate-limit côté serveur.
   Un code court devinable = prise de contrôle de l'appareil lié
   (commandes `plan_apply`). Exigences §7.

### P2 — durcissement

6. `YOURCUT_MCP_BASE` permet de repointer le relais vers un autre
   hôte HTTPS (`relay.py:69`) : correct en dev, mais la build livrée
   doit ignorer cette variable ou exiger un opt-in explicite affiché
   dans l'UI — sinon un installeur/piège de support peut rediriger
   token et commandes vers un serveur pirate en TLS valide.
   Le durcissement existant est bon et à conserver : HTTPS imposé,
   redirections refusées (pas de fuite d'`Authorization`),
   réponses bornées, erreurs assainies.
7. Le nom d'appareil (`device_name`) est libre et affiché à
   l'utilisateur lors de l'appairage : un attaquant peut nommer le
   sien comme l'appareil légitime. Afficher en plus une empreinte
   courte dérivée de la clé/token appareil, à comparer des deux
   côtés (§7).

## 4. Flux A exigé — OAuth 2.1 + PKCE, navigateur système

1. **Navigateur système uniquement** (navigateur par défaut de l'OS),
   jamais de WebView embarquée : une WebView peut lire le mot de
   passe saisi, n'affiche pas l'URL réelle, et casse les gestionnaires
   de mots de passe et les passkeys. Aucun champ mot de passe, aucun
   champ « collez votre token/clé » dans l'app YourCut, jamais —
   c'est la règle anti-phishing centrale à enseigner à l'utilisateur :
   *« YourCut ne vous demandera jamais votre mot de passe ni un code
   à coller ; la connexion se fait dans votre navigateur, sur
   `quantum-mcp-nlox.vercel.app`. »*
2. PKCE **S256 obligatoire** (`plain` refusé côté serveur),
   `code_verifier` 43-128 caractères issu d'un CSPRNG, jamais
   journalisé, gardé en mémoire le temps du flux.
3. `state` aléatoire ≥128 bits vérifié au retour (anti-CSRF de
   login), `nonce` si un `id_token` est émis ; validation du
   paramètre `iss` au retour (RFC 9207) pour empêcher le mix-up
   entre serveurs d'autorisation.
4. Redirect loopback : écoute éphémère sur `127.0.0.1` (pas
   `0.0.0.0`, pas le LAN), port aléatoire, un seul échange accepté,
   listener fermé dès le code reçu ou après timeout court (≤5 min),
   page de retour locale minimale sans aucun secret dans l'URL
   affichée ni dans l'historique (le code transite en query :
   l'acceptation doit être immédiate et la page ne doit charger
   aucune ressource externe — pas de fuite par `Referer`).
5. Code d'autorisation : usage unique, TTL ≤60 s côté serveur,
   lié au client, au redirect URI exact et au `code_challenge` ;
   réutilisation d'un code = révocation de tous les tokens émis
   depuis ce code.
6. Échange au `/token` en HTTPS direct, **redirections refusées**
   (même règle que `relay.py`), pas de secret client dans l'app
   (client public : un secret embarqué dans un binaire distribué
   n'est pas un secret), authentification du client par PKCE seul.
7. Avant d'ouvrir le navigateur, l'app affiche en clair : le domaine
   exact qui va s'ouvrir et les scopes demandés en français
   (libellés de `yourcut/mcp/scopes.py` : « YourCut AI — lire vos
   projets de montage » / « … modifier et rendre »). L'utilisateur
   doit pouvoir comparer avec ce que le navigateur affiche.
8. Échec ou annulation : message générique, aucun détail d'erreur
   serveur affiché tel quel (point 21), aucun retry automatique en
   boucle (rate-limit point 20 côté serveur sur `/authorize`,
   `/token`, `/register`, `/revoke`).

## 5. Tokens — coffre OS, jamais ailleurs

- **Access token** : durée courte (≤1 h, cible 15 min), gardé en
  mémoire seulement si possible ; s'il doit persister, coffre OS.
- **Refresh token** : coffre OS uniquement —
  macOS Keychain, Windows Credential Manager (DPAPI), Linux Secret
  Service (libsecret/kwallet), Android Keystore, iOS Keychain.
  Entrée nommée par compte + appareil, accessible seulement à
  l'utilisateur courant, jamais synchronisée par l'app elle-même.
- **Linux sans Secret Service** (session headless, trousseau absent) :
  refuser de persister le refresh token et le dire (« connexion à
  refaire à chaque lancement ») plutôt que retomber sur un fichier
  en clair ou « chiffré » avec une clé dans le même dossier. Un
  repli fichier chiffré par mot de passe utilisateur est acceptable
  seulement s'il est opt-in, documenté, et jamais le défaut silencieux.
- **Jamais** dans : variable d'environnement (finding P0-1), JSON
  projet/bundle, journal, logs, rapports de crash, sauvegardes,
  exports, synchronisation, réponses MCP, environnement des moteurs
  et plugins. `.gitignore` couvre déjà `.env*`, `*.token`,
  `credentials.json` (vérifié) — nécessaire mais pas suffisant :
  le token ne doit pas exister sous forme de fichier du tout.
- **Rotation** : chaque refresh émet un nouveau refresh token et
  invalide l'ancien ; réutilisation d'un ancien = vol présumé →
  révocation de toute la famille de tokens + notification à
  l'utilisateur (à prouver côté serveur, P0-2).
- Envisager des tokens liés à l'émetteur (DPoP) si le serveur le
  supporte un jour ; sinon, la durée courte + rotation + coffre OS
  est le niveau exigé, pas un prétexte pour allonger les durées.

## 6. Scopes — moindre privilège

- L'app demande par défaut **`quantum:yourcut:read` seul** ;
  `write` est demandé en escalade incrémentale au moment où
  l'utilisateur active une fonction qui écrit/rend, avec nouvel
  écran de consentement nommant l'ajout. Jamais `quantum:full`
  depuis l'app YourCut, jamais les scopes d'autres services
  (chat/wiki/search…) : un token volé dans YourCut ne doit pas
  ouvrir les conversations Quantum AI.
- Modèle déjà prouvé localement : `yourcut/mcp/scopes.py` est pur,
  fail-closed (outil inconnu refusé, descripteur qui rétrograde une
  écriture en lecture masqué), consentement jamais au-delà du
  demandé, **scope ≠ approbation** (toute écriture exige en plus
  l'approbation du plan exact, `plan_preview` + hash).
  Preuve du jour : `python3 -m unittest yourcut.mcp.test_scopes`
  → 36 tests OK (2026-12-21).
- L'écran de consentement garde Tout accepter / Tout refuser /
  Choisir, mais « Tout » depuis l'app = seulement ce que l'app a
  demandé (read, ou read+write en escalade), jamais tout
  l'écosystème en douce.

## 7. Révocation et déconnexion

- **Déconnexion dans l'app** : suppression immédiate des entrées du
  coffre OS **et** `POST /revoke` du refresh token (et de l'access
  token s'il est encore valide). Si le réseau est absent : effacement
  local immédiat quand même, révocation serveur mise en file et
  rejouée au retour du réseau — jamais « déconnecté » affiché tant
  que le token vit encore dans le coffre.
- **Côté compte Quantum** : page listant sessions/appareils connectés
  (nom d'appareil, date, scopes, dernière activité) avec révocation
  par appareil ; c'est le recours si l'appareil est perdu. Le token
  du relais (flux C) y figure comme un appareil distinct, révocable
  séparément du token de l'app.
- Changement de mot de passe, reset 2FA, ou détection de
  réutilisation de refresh token (§5) ⇒ révocation de toutes les
  familles de tokens de l'app.
- Un `401`/`invalid_grant` au refresh = session morte : effacer le
  coffre, repasser en « non connecté », proposer la reconnexion —
  jamais de boucle de retry, jamais de repli sur un ancien token.
- **Appairage relais (flux C)** : code ≥128 bits d'entropie ou
  équivalent lisible à usage unique, expiration ≤10 min (aligné
  appairage Search / `wiki.link_start`), rate-limit serveur sur les
  tentatives de claim, confirmation affichant nom + empreinte de
  l'appareil des deux côtés, token appareil stocké haché côté
  serveur, scopé aux seules capacités déclarées, révocable (§7
  ci-dessus) et rotatable sans ré-appairage.

## 8. Anti-phishing — résumé des défenses

| Attaque | Défense exigée |
|---|---|
| Fausse page de login dans l'app / WebView | navigateur système seul, aucun champ mot de passe dans YourCut (§4.1) |
| Lien d'autorisation pirate (client DCR « YourCut AI ») | client officiel pré-enregistré, nom/logo réservés, « non vérifié » pour le DCR libre (P1-3) |
| Domaine ressemblant (`quantum-mcp-…` autre) | domaine exact affiché avant ouverture, à comparer dans le navigateur (§4.7) ; base codée en dur dans la build livrée (P2-6) |
| Hijack du redirect | loopback éphémère bureau / liens HTTPS revendiqués mobile, PKCE S256, `state`, `iss` (§4) |
| Vol du refresh token sur disque | coffre OS, jamais fichier/env/log/bundle (§5), rotation + détection de réutilisation |
| Token exfiltré par un moteur/plugin média | environnement expurgé des processus enfants, token jamais hérité (P0-1) |
| Consentement trompeur (scopes gonflés) | read par défaut, escalade write explicite, libellés FR, jamais `full` (§6) |
| Appareil pirate appairé au relais | code entropique usage unique 10 min, empreinte comparée, révocation par appareil (§7) |
| Support/social engineering (« collez ce code ») | aucun code à coller dans l'app, message utilisateur §4.1 |

## 9. Points du skill (périmètre connexion) et preuves à produire

| # | Point | État 2026-12-21 |
|---|---|---|
| 1 | Clés hors code client | ✅ aucune clé ; ⚠️ aucun secret client à embarquer (§4.6) |
| 2 | `.env` non versionné | ✅ `.gitignore` vérifié (`.env*`, `*.token`, `credentials.json`) |
| 3 | Historique scanné | ⚠️ grep motifs seulement (audit final) ; gitleaks avant public |
| 4 | Secrets en logs/erreurs | ⚠️ conçu (§5) ; test exigé : flux complet, grep des logs |
| 5 | Sessions/tokens signés, expiration, déconnexion | ❌ à construire (§4, §5, §7) ; serveur non vérifiable ici (P0-2) |
| 6-8 | Mots de passe, inscriptions, reset | — portés par le compte Quantum, aucun mot de passe YourCut |
| 9-10 | Admin serveur, IDOR | ⚠️ scopes fail-closed prouvés localement (36 tests) ; IDOR compte à prouver côté serveur |
| 11-16 | BDD, injections, XSS, uploads, CSRF | ⚠️ CSRF login couvert par `state` (§4.3) ; reste hors périmètre connexion |
| 17 | HTTPS partout | ✅ conçu + relais prouvé (HTTPS imposé, redirections refusées) ; HSTS page auth à prouver côté serveur |
| 18-19 | Headers, CORS | ⚠️ page `/authorize` côté serveur, non vérifiable ici |
| 20 | Rate limiting | ❌ exigé sur `/authorize` `/token` `/register` `/revoke` et claim relais (§4.8, §7) |
| 21 | Erreurs génériques | ⚠️ conçu (§4.8) ; relais déjà assaini |
| 22 | Dépendances | ❌ lib coffre OS à choisir et auditer par plateforme avant intégration |
| 23-25 | Paiements/quotas | — sans objet pour la connexion |
| 26 | Données minimales, suppression | ⚠️ token = seule donnée de session ; suppression = révocation + effacement coffre (§7) |
| 27 | Mentions/consentement | ⚠️ libellés FR prêts (`scopes.py`) ; page compte/appareils à construire côté Quantum |

Tests d'acceptation avant toute annonce « connexion disponible » :
flux complet bureau (loopback) sur Windows/macOS/Linux réels ;
`state`/`iss`/PKCE falsifiés refusés ; code rejoué refusé et famille
révoquée ; refresh roté puis ancien rejoué → révocation + alerte ;
déconnexion hors-ligne puis révocation rejouée ; token absent des
logs, du bundle, de l'environnement d'un moteur lancé après
connexion ; Linux sans Secret Service = pas de persistance en clair ;
escalade read→write avec nouvel écran ; révocation depuis la page
compte effective sur l'appareil ; client DCR usurpant le nom affiché
« non vérifié ».

## Non vérifié (explicite)

- Tout le côté serveur (`quantum-mcp`) : TTL/rotation/révocation
  réels, headers et HSTS de `/authorize`, rate-limits, page
  sessions/appareils — hors de ce dépôt, à auditer là-bas.
- Choix et comportement des bibliothèques coffre OS par plateforme
  (aucune n'est intégrée) ; comportement sur tablette/mobile.
- Le flux C n'est pas déployé : entropie/expiration du code
  d'appairage et stockage serveur du token appareil inconnus.
- Aucun test live du scope `quantum:yourcut:*` : il n'est pas en
  ligne, conformément à la décision « MCP en dernier ».
