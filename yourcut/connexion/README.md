# Connexion Quantum

Modèle d'état + accueil natif + **client OAuth PKCE réel**
(`client_natif.py`) pour YourCut. **Python stdlib uniquement,
fail-closed, aucun mot de passe dans l'app, aucun e-mail livré.**
Scopes : l'app ne demande/accepte/persiste que
`quantum:yourcut:read|write` (défaut read seul ; `quantum:full`
et les autres services refusés en bloc à chaque couche) — contrat
client + spec serveur (activation 2026-12-22) :
`docs/connexion/spec-serveur-scopes-yourcut.md`, tests
`tests/test_scopes_yourcut.py`.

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
- `coffre_os.py` — coffre OS du refresh token (tâche 2b, voir plus bas).
- `tests/` — tests unittest (connexion, accueil, client natif, coffre).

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

## Compte unique : file de preuves (L23)

Isolation A/B côté client préparée et testée en local
(`tests/test_isolation_ab.py` : changement de compte sans héritage,
renouvellement sur un autre compte refusé+révoqué) ; la file de
preuves réelles (compte frais, A/B live, 390 px, déliaison,
révocation mesurée) et les décisions D8 non tranchées sont dans
`docs/connexion/file-preuves-compte-unique.md`. Rien n'y est prouvé
en live par le harnais local.

## Reste à brancher (hors prototype)

Vrai backend Quantum (client officiel, whoami/refresh live —
voir « Non vérifié » plus bas), écrans Rust `craft/` sur le
contrat `docs/connexion/contrat-ecrans-natifs-rust.md`.

## Accueil natif (premier lancement) — `accueil.py`

Modèle d'état de l'écran d'accueil des apps natives, spec complète
dans `docs/connexion/accueil-natif.md` : quatre états
(`inconnu` / `non_connecte` / `connecte` / `local_sans_compte`),
**aucun e-mail livré en dur dans le produit** : le pré-remplissage
ne vient que d'une config locale de l'appareil
(`YOURCUT_PREFILL_EMAIL`, choix persisté, saisie), vide par défaut,
**sans aucun privilège**. Admin seulement si le `whoami` serveur
confirme `role == "admin"` (rôle serveur seulement, jamais un
e-mail local), et `whoami` n'est accepté qu'après un flux OAuth
complet dans le processus. OAuth 2.1 + PKCE S256 dans le navigateur
système vers l'issuer Quantum unique épinglé (`/authorize`, state à
usage unique, `iss` vérifié s'il est présent, client pré-enregistré
requis en config locale sinon refus), intention
`ouvrir_navigateur_systeme`, aucun mot de passe dans l'app,
« Continuer sans compte » toujours disponible, persistance du choix
seul (schéma `yourcut.connexion.accueil/1`, fichier 0600, aucun
secret/rôle/état connecté restaurable).

```sh
python3 -m unittest yourcut.connexion.tests.test_accueil -v
```

## Client natif réel — `client_natif.py` (tâche 2/13, 2026-12-21)

Chaîne complète : intention PKCE S256 de l'accueil → navigateur
système → retour loopback éphémère `127.0.0.1` → échange du code
au `/token` de l'issuer épinglé (redirections refusées, réponses
bornées 64 Kio, `token_type=Bearer`, expiration bornée, scopes
accordés ⊆ demandés sinon refus en bloc) → **`whoami` authentifié
gardien** : seule une réponse 200 `authenticated: true` crée la
session et seul son `role` serveur peut donner l'admin (rôle dans
`/token`, e-mail local, fichier restauré : ignorés). Échec whoami
= pas de session, tokens révoqués au mieux puis effacés.
Révocation : effacement local immédiat, puis `POST /revoke`
(refresh puis access), résultat honnête `serveur_confirme`.
Access token **mémoire seule** (repr expurgée, jamais journalisé
ni en variable d'environnement). **Refresh token branché au coffre
OS** (`coffre_os.py`, tâche 2b) : Trousseau macOS (`security`,
secret par stdin), Credential Manager Windows (`ctypes`), Secret
Service Linux (`secret-tool`, secret par stdin) — fail-closed,
**aucun repli fichier/env** : coffre indisponible/en échec ou
aucun refresh émis = session abandonnée et tokens révoqués.
Branché par défaut dans `connecter_via_navigateur` ; sans coffre
fourni (tests/bibliothèque), mémoire seule explicite
(`refresh_persiste=False`). Restauration au lancement
(`restaurer_session`) : grant `refresh_token` depuis le coffre,
rotation ré-enregistrée, whoami gardien — le coffre seul ne
connecte jamais ; échec = enveloppe effacée, jamais rejouée.
Renouvellement (`renouveler`) et révocation effacent aussi le
coffre, résultat honnête (`coffre_efface`, `serveur_confirme`).
Enveloppe coffre JSON strict v1 (service `yourcut-quantum-oauth`,
compte = `client_id`), interopérable avec le futur Rust — spec
d'accroches écrans natifs : `docs/connexion/contrat-ecrans-natifs-rust.md`
(Android Keystore = accroche Rust, pas de backend Python).
Transport et coffre injectables : les tests ne font aucun réseau
(sauf le loopback local du test d'écoute) et n'écrivent dans
aucun vrai trousseau.

```sh
python3 -m unittest discover -s yourcut/connexion/tests -v
```

Durcissement audit 2026-12-22 : transport sans proxy
d'environnement (`ProxyHandler({})` — Bearer/refresh en TLS direct
vers l'issuer épinglé seulement), échange/refresh revalidés dans le
client (scopes allowlist — `quantum:full` refusé même en contournant
l'accueil —, `client_id`/`redirect_uri`/`resource` épinglés),
`whoami` borné (e-mail/rôle mal formés écartés, connecté sans
privilège), révocation avec `token_type_hint`, loopback à `Host`
exact (un tiers ne brûle pas le retour unique), timeout de
connexion anti-slowloris, méthodes non-GET refusées, requêtes
parasites bornées à 20.

Activation client (2026-12-22, feu vert Nlox) : défaut officiel
`yourcut-natif` (`CLIENT_ID_OFFICIEL`, scopes allowlist
`quantum:yourcut:read|write`, défaut read ; config locale
`YOURCUT_OAUTH_CLIENT_ID` = override dev/test seulement) et web
`clientId: "yourcut-web"` épinglé, périmètre (b) 6 services lecture
par défaut. Clients pré-enregistrés côté serveur dans le même lot
que scopes/outils `yourcut.*` ; preuves live du déploiement à cocher
une à une dans `clients_officiels.py` (`preuves_serveur`). Non
vérifié ici : coffres OS réels par plateforme (Windows/macOS/Linux
avec Secret Service, Android Keystore via Rust), écrans Rust
`craft/` (spec seulement, hors zone), flux navigateur complet sur
appareil réel.
