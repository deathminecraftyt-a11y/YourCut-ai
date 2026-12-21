# Accueil natif YourCut — système (premier lancement)

> Zone Agent 2 (système accueil natif), 2026-12-21. Périmètre :
> `docs/connexion/accueil-natif.md` + `yourcut/connexion/accueil.py`
> (+ tests). `craft/` et `yourcut/web/` **non touchés** (lecture
> seule pour les accroches §6). Aucun commit. Specs sœurs :
> `docs/connexion/systeme.md`, `interface.md`, `securite-qa.md`,
> `docs/connexion-quantum.md` (audit OAuth).

## 1. Ce qui est livré (modèle testé, pas encore l'écran natif)

`yourcut/connexion/accueil.py` — modèle d'état Python stdlib, aucun
réseau, fail-closed, réutilisant `DonneeInvalide` /
`TransitionInterdite` de `yourcut/connexion/modele.py`. Il étend le
prototype existant (appairage/scopes) sans le modifier. C'est le
contrat que les trois apps natives (Montage/Effets/Audio) porteront
en Rust ; **aucun écran natif n'est implémenté dans ce lot**.

## 2. Les quatre états

| État | Sens | Écran d'accueil |
|---|---|---|
| `inconnu` | premier lancement, aucun choix (ou choix illisible/corrompu) | affiché, bloquant |
| `non_connecte` | choix « compte Quantum », aucune session prouvée (attente navigateur incluse : drapeau `en_attente_navigateur`, pas un 5e état) | affiché, bloquant |
| `connecte` | session prouvée par le serveur via `whoami` (§4) | masqué |
| `local_sans_compte` | « Continuer sans compte », tout reste sur l'appareil | masqué |

Transitions (toute autre = `TransitionInterdite`) :
`inconnu → local` (`continuer_sans_compte`),
`inconnu|local|non_connecte → non_connecte + attente`
(`demarrer_connexion`), `attente → non_connecte`
(`annuler_connexion`, `echec_navigateur`, `recevoir_retour_oauth`),
`non_connecte → connecte` (**uniquement** `confirmer_whoami`),
`connecte → non_connecte` (`deconnecter`, choix compte conservé),
`* → inconnu` (`oublier_choix`). Depuis `connecte`, passer en local
ou re-démarrer une connexion est refusé (déconnecter d'abord).
Depuis `local`, un `whoami` reçu sans connexion démarrée est refusé.

## 3. E-mail pré-rempli — config locale seulement, aucun privilège

- **Aucun e-mail n'est livré dans le produit** (corrigé le
  2026-12-21, tâche 2/13 : l'ancien e-mail suggéré codé en dur a
  été retiré du code et de cette doc). Le champ est **vide par
  défaut** ; pré-remplissage uniquement depuis la config locale de
  l'appareil (`YOURCUT_PREFILL_EMAIL`, choix persisté en `0600`,
  saisie de l'utilisateur), modifiable/effaçable
  (`modifier_email_prefill`, normalisé, validé).
- Aide de saisie seulement : ne connecte pas, ne donne ni rôle ni
  scope ni admin — ni tapé localement, ni renvoyé par le serveur
  avec un rôle `user` (testé). Part seulement en `login_hint`.

## 4. Admin : seulement si le serveur confirme (`whoami`)

- `est_admin` est une propriété **dérivée, jamais stockée** :
  vrai uniquement si `etat == connecte` **et**
  `role_serveur == "admin"` (exact, casse comprise).
- `confirmer_whoami(payload)` est la seule porte vers `connecte`.
  Payload attendu : `{"authenticated": true, "email": …, "role": …}`.
  `authenticated` absent/faux/non-booléen, payload mal formé,
  rôle absent/inconnu/`Admin`/`superadmin` → reste `non_connecte`
  ou connecté **non-admin**, aucun rôle inventé (fail-closed).
- Le retour OAuth seul (`recevoir_retour_oauth`) ne connecte pas :
  il passe en « Vérification du compte en cours… » et `whoami`
  décide. Un clic, un e-mail, un fichier local ne connectent
  jamais.
- Non vérifié : le vrai endpoint `whoami` côté serveur Quantum
  (forme exacte du payload, champ `role`) n'existe pas encore dans
  ce dépôt ; `ecosystem.whoami` du MCP unique ne renvoie aujourd'hui
  ni nom ni e-mail (`docs/connexion/systeme.md` §3/§7). Le contrat
  ci-dessus est donc à confirmer côté serveur avant branchement.

## 5. OAuth navigateur système + client natif + persistance

- `demarrer_connexion()` produit l'intention
  `ouvrir_navigateur_systeme` : URL `/authorize` de l'issuer
  épinglé, **PKCE S256**, `state` usage unique, `redirect_uri`
  https ou http loopback, scopes moindre privilège
  (`quantum:yourcut:read` par défaut, `quantum:full`/admin
  refusés), `login_hint` local seulement. Sans client
  pré-enregistré en config locale (`YOURCUT_OAUTH_CLIENT_ID`),
  refus fermé. Navigateur **système** uniquement, jamais de
  WebView, aucun champ mot de passe/code/jeton dans l'app.
- `yourcut/connexion/client_natif.py` (tâche 2/13) exécute la
  chaîne : listener loopback éphémère `127.0.0.1`, échange du
  code au `/token` (redirections refusées, réponse bornée,
  scopes accordés ⊆ demandés), **`whoami` authentifié gardien**
  (échec/non authentifié = pas de session, tokens révoqués au
  mieux), révocation `POST /revoke` avec effacement local
  immédiat. Tokens **mémoire seule** : coffre OS pas encore
  branché, donc pas de persistance du refresh token.
- « Continuer sans compte » toujours proposé ; depuis `local`,
  se connecter reste disponible.
- Persistance du choix **sans secret** : schéma
  `yourcut.connexion.accueil/1`, clés
  `{schema, choix, email_prefill}`, écriture atomique `0600`,
  fichier corrompu/trafiqué → premier lancement. Choix `compte`
  restauré = `non_connecte` : connecté/admin jamais restaurables.

## 6. Accroches natives Montage / Effets / Audio (lues, non touchées)

Portage Rust à faire par les équipes `craft/` : même machine à
états, mêmes textes FR (`vue_accueil()`), style bleu royal
translucide existant de chaque app.

### Montage — FilmCraft (le plus avancé : panneau compte déjà là)

- État : ajouter le champ accueil à côté de
  `quantum_account: QuantumAccount` dans
  `craft/filmcraft/crates/ui-egui/src/state.rs:703`
  (défaut `state.rs:934`) ; fusionner avec l'enum existant de
  `crates/ui-egui/src/panels/quantum_account.rs` (`SignedOut` /
  `WaitingBrowser` / `SignedIn` / `ConfirmRevoke`, `begin_sign_in`,
  `cancel_waiting`, `signed_in`, `confirm_revoke`, `AUTH_URL`) en y
  ajoutant `inconnu` et `local_sans_compte` + `role` serveur.
  Attention : `signed_in()` actuel accepte compte+scopes sans
  `whoami` — le brancher uniquement sur la réponse serveur.
- Écran bloquant : dans `crates/ui-egui/src/app/frame.rs`, le
  `match app.ui.mode` (`state::Mode::Home => panels::home::show(app,
  ui)`, `panels/home.rs:264`) : afficher l'accueil avant `home`
  tant que `afficher_ecran_accueil`, sans casser
  `FilmcraftApp::show_home_without_project` (`app.rs:178`).
- Réglages : page déjà routée, `panels/settings.rs:925`
  (`"quantumAccount" => super::quantum_account::show(...)`) —
  y ajouter « Continuer sans compte » / « Oublier mon choix ».
- Navigateur système : `crates/ui-egui/src/links.rs:64`
  `links::open(app, ctx, url)` (déjà utilisé par
  `quantum_account::show`, échec → dialogue avec l'adresse).
- Persistance choix : à côté de `preferences.json`
  (`crates/engine/src/settings.rs`, `autosave::Preferences`),
  fichier séparé `accueil.json` 0600, jamais dans le draft prefs.

### Effets — EffectCraft

- Écran : `crates/ui-egui/src/dock_ui.rs` `dock_area()` — quand
  `app.ui.start_screen` (`state.rs:863`, défaut `false`
  `state.rs:957`), `panels::home::show(self, &mut child, body)`
  (`panels/home.rs:210`, rail `rail_ui` + `home_page`) couvre
  l'espace : insérer l'accueil avant ce `home::show`, ou comme
  onglet du rail à côté de Home/Templates/Learn.
- Réglages : `panels/settings.rs:22` `open(app, page)` /
  `settings.rs:1128` `show(app, ctx, t)` — nouvelle page
  « Compte Quantum » sur le modèle FilmCraft (aucun
  `quantum_account.rs` n'existe encore côté Effets).
- Navigateur système : pas de `links.rs` ; le précédent est
  `ctx.open_url(egui::OpenUrl::new_tab(url))`
  (`panels/settings.rs:639`, `app/frame.rs:234` sur
  `Event::OpenUrl`) — à encapsuler avec le même échec honnête
  (adresse affichée) que FilmCraft `links::open`.
- État/persistance : champ dans `state.rs` à côté de
  `start_screen` ; choix persisté avec les prefs moteur
  (`effectcraft_engine::prefs::Prefs`, lu par `panels/home.rs:43`
  `recent_entries`), fichier séparé sans secret.

### Audio — SoundCraft (pas d'écran d'accueil existant)

- Écran : aucun `home` ; l'entrée est `SoundApp::ui`
  (`crates/ui-egui/src/app.rs:336`) → `ui_pass`, qui dessine
  `edit_window::show`/`mix_window::show` puis les fenêtres
  (`windows::show(self, &ctx)` `app.rs:454`,
  `preferences::show` `app.rs:455`). Accroche : fenêtre modale
  d'accueil dessinée dans `ui_pass` avant `windows::show`, sur le
  modèle de `panels/windows.rs:12` `show(app, ctx)` /
  `panels/about.rs:4` `about(app, ctx)` (déclaré
  `panels.rs:9`, appelé `panels.rs:100`).
- Réglages : `crates/ui-egui/src/preferences.rs:799`
  `show(app, ctx)` (`PreferencesState` `preferences.rs:238`) —
  section « Compte Quantum » y, même contrat.
- Navigateur système : précédent `ctx.open_url(...)` dans
  `updates_ui.rs:140` (`Action::OpenUrl`) — même encapsulation
  honnête à prévoir.
- État/persistance : champ dans `UiState` (`state.rs`) ; le choix
  suit le cycle existant `load_prefs`/`save_prefs`/`prefs_path`
  de `apps/soundcraft/src/main.rs:128-151` (respecter
  `SOUNDCRAFT_NO_PREFS` : ni lecture ni écriture), fichier séparé
  sans secret.

Commun aux trois : aucun mot de passe dans l'app, domaine d'auth
affiché avant ouverture, « Continuer sans compte » toujours
visible, admin affiché seulement après `whoami` serveur, jetons au
coffre OS (`yourcut/mcp/system_vault.py`, cf. `systeme.md` §4),
jamais dans les prefs ni le fichier de choix.

## 7. Preuves (exécutées le 2026-12-21, skill evidence-based-completion)

- `python3 -m unittest yourcut.connexion.tests.test_accueil -v`
  → **21 tests OK** (premier lancement/e-mail suggéré sans
  privilège, intention navigateur système, retour OAuth ≠ connecté,
  whoami admin/user/rôles invalides/non-authentifié, local,
  déconnexion, persistance aller-retour 0600, fichier trafiqué/
  corrompu → `inconnu`, vue sans champ secret).
- `python3 -m unittest yourcut.connexion.tests.test_connexion
  yourcut.connexion.tests.test_accueil` → **42 tests OK** (aucune
  régression du prototype appairage existant).
- `python3 -m unittest discover -s yourcut/connexion/tests`
  → 58 tests, **1 échec** : le test agent 3 « aucun e-mail en dur »
  (§3, conflit à arbitrer — pas masqué, pas contourné).

## 8. Non-vérifié / en attente (honnête)

- Aucun écran natif Montage/Effets/Audio implémenté ni capturé
  (accroches §6 seulement, `craft/` hors zone) ; aucun test sur
  l'appareil de Nlox.
- Aucune connexion réelle : client OAuth non pré-enregistré,
  endpoint `whoami` + champ `role` à confirmer côté serveur
  Quantum, PKCE/loopback/coffre OS non branchés à ce modèle.
- Arbitrage e-mail suggéré en dur vs test agent 3 (§3) en attente
  du parent/Nlox.
- Textes FR de `vue_accueil()` non relus par Nlox ; i18n natif
  (`.tsv`/catalogues des apps) non touché.
