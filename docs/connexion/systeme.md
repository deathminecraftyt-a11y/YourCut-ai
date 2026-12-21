# Connexion YourCut à tout Quantum — système

> Zone : backend/connexion. État prouvé le **2026-12-21** (voir §7).
> Règle de Nlox : **un seul MCP, un seul compte Quantum, une seule page
> d'auth**. YourCut ne crée aucun deuxième serveur à connecter, aucun
> second compte, aucun jeton à copier. Le déploiement des outils
> `yourcut.*` dans le MCP unique est la **toute dernière étape**, quand
> tout le reste est fini et prouvé : ce document décrit la préparation
> locale et le blocage exact actuel, pas une fonctionnalité live.

## 1. Architecture

```text
IA (Muse, ChatGPT, …)
  │  OAuth 2.1 + PKCE S256, enregistrement dynamique (DCR),
  │  une seule page d'auth Quantum : Tout accepter / Choisir / Tout refuser
  ▼
MCP Quantum UNIQUE  https://quantum-mcp-nlox.vercel.app/mcp
  │  scopes quantum:yourcut:read | quantum:yourcut:write (préparés)
  │  dispatch des commandes yourcut.* vers l'appareil lié du compte
  ▼  polling SORTANT uniquement (aucun port entrant sur l'appareil)
Backend local YourCut (sur l'appareil de l'utilisateur)
  yourcut/mcp/relay.py          transport appairage/poll/résultat durci
  yourcut/mcp/relay_service.py  appairage, état, boucle, exécuteur local
  yourcut/mcp/system_vault.py   jeton d'appareil dans le coffre de l'OS
  yourcut/mcp/server.py         outils locaux (lecture, plan, écriture)
  yourcut/mcp/scopes.py         scopes + consentement + approbations
```

Les projets, médias et rendus restent sur l'appareil. Le MCP unique ne
fait que router ; sans appareil lié, la réponse honnête est
`yourcut_not_linked` / `device_not_linked`, jamais un projet inventé.

## 2. Authentification : un seul compte Quantum

- Resource : `https://quantum-mcp-nlox.vercel.app/mcp`
- Authorize / Token / Register / Revoke : même hôte
  (`/authorize`, `/token`, `/register`, `/revoke`), méthode `none`,
  PKCE S256, DCR : **aucun client ID à demander à l'utilisateur**.
- Connexion = compte Quantum existant (+ 2FA) sur la page d'auth unique
  qui connecte tout l'écosystème (Chat, Wiki-AI, Search, hub, releases,
  et YourCut quand il sera déployé). Pas de liaison service par service.
- Démarrage obligatoire de toute IA, dans l'ordre :
  `ecosystem.guide` → `tools/list` (fait foi, filtré par scopes) →
  `ecosystem.services` → `ecosystem.status` → `ecosystem.parity` →
  `ecosystem.whoami`. Un outil absent de `tools/list` n'existe pas pour
  la session : le dire, ne pas l'inventer, ne pas contourner.

## 3. Scopes YourCut (préparés, pas encore live)

```text
quantum:yourcut:read    lire projets/timelines/assets/aperçus/QA
quantum:yourcut:write   modifier et rendre — inclut read
quantum:full            inclut yourcut (après déploiement seulement)
```

- Implémentation locale : `yourcut/mcp/scopes.py` (38 outils classés :
  16 lecture, `plan_preview` en write malgré `readOnlyHint=true`,
  22 écriture/jobs ; outil inconnu = refusé ; `tools/list` filtré).
- Consentement : Tout accepter / Tout refuser / Choisir, libellés FR
  « YourCut AI — lire vos projets de montage » /
  « … modifier et rendre vos projets de montage », jamais au-delà des
  scopes demandés.
- **Scope ≠ approbation** : même `write`/`full` accordé, chaque
  écriture exige l'approbation explicite du plan exact (hash, usage
  unique, approbateur ≠ acteur IA) ; import/rendu/voix/export/création
  exigent une approbation renforcée distincte.
- Côté serveur MCP, le patch préparé
  `docs/mcp-quantum-yourcut-preparation.patch` ajoute `yourcut` à
  l'énumération des services et 12 outils (`status`, `device_status`,
  `pairing_start`, 7 lectures, `plan_preview`, `plan_apply`). Il n'est
  **pas déployé** (décision Nlox 2026-12-21 : préparation locale
  seulement) et son format d'opérations diffère du format local (§6).

## 4. Jetons : coffre système, jamais chat/code/fichier

Deux jetons distincts, deux coffres distincts :

| Jeton | Détenteur | Stockage |
|---|---|---|
| OAuth MCP (scopes) | le client IA | coffre du client (ex. coffre Muse `custom.quantum-mcp`, surrogate limité à l'hôte MCP) |
| Appareil YourCut | le backend local | **coffre de l'OS** via `yourcut/mcp/system_vault.py` |

Coffre OS (`system_vault.py`, stdlib uniquement) :

- Windows : Credential Manager (`CredWriteW/CredReadW/CredDeleteW`).
- macOS : Trousseau (CLI `security`, secret par stdin, jamais argv).
- Linux : Secret Service (`secret-tool`/libsecret, secret par stdin).
- **Fail-closed** : pas de coffre → `vault_unavailable`, aucun repli
  fichier clair / variable d'environnement / journal. L'appairage
  vérifie le coffre **avant** l'appel réseau pour ne pas brûler le
  code à usage unique.
- Le fichier d'état local (`quantum-connection.json`, 0600) ne contient
  que le `device_id` non secret, l'URL du MCP et la date d'appairage.
- Aucun secret dans les erreurs, `repr`, argv de processus ou rapports.

## 5. Appairage et relais local

1. L'utilisateur approuve `yourcut.pairing_start` (écriture) dans son
   IA connectée au MCP unique ; le serveur émet un code/QR à usage
   unique (10 min dans le patch préparé).
2. L'utilisateur tape/scanne le code dans YourCut et confirme le compte
   sur l'appareil. `RelayService.pair(code)` échange le code
   (`POST /yourcut/pair/claim`) contre `device_id` + jeton d'appareil ;
   le jeton part au coffre OS, seul `{status, device_id}` est renvoyé.
3. `RelayService.poll_loop(execute)` : polling sortant
   (`POST /yourcut/device/poll` → exécution locale →
   `POST /yourcut/device/result`), backoff exponentiel plafonné en cas
   d'erreur réseau, jeton relu du coffre à chaque cycle.
4. Durcissement du transport (`relay.py`, déjà en place) : base HTTPS
   imposée (http seulement en boucle locale), redirections refusées
   (sinon `Authorization` fuiterait vers l'hôte de destination),
   réponses bornées à 8 Mio et validées, aucune exécution sans
   `command_id` corrélable (anti double-exécution), allowlist
   d'actions (command_run/shell/ui_* et alias refusés avant
   l'exécuteur), codes d'erreur assainis avant envoi.
5. `unpair()` oublie l'appareil localement (coffre + état) et le dit :
   `server_revocation: not_performed_local_only`. La révocation serveur
   exigera l'outil MCP dédié, à ajouter au lot de déploiement.

Exécution locale (`LocalExecutor`) : les 7 lectures du relais et
`plan_preview` sont déléguées au `McpServer` local existant (scopes,
validations, journal, approbations inchangés). **`plan_apply` distant
est refusé** (`local_approval_required`, rien n'est exécuté) : le
`approved=true` + `approval_hash` déclarés par l'IA distante ne valent
pas l'approbation humaine locale hors MCP. C'est volontaire et
fail-closed jusqu'au pont du §6.

## 6. Écarts à réconcilier avant le déploiement final

1. **Approbation distante ↔ locale** : concevoir l'écran YourCut qui
   affiche le plan distant exact et recueille l'approbation sur
   l'appareil (ou prouver un équivalent), puis seulement autoriser
   `plan_apply` dans `LocalExecutor`. Ne jamais accepter un booléen
   `approved` venu du réseau comme preuve.
2. **Format d'opérations** : patch serveur = verbes plats
   (`clip_trim`, champs plats) ; local = opérations typées
   (`{"op": "clip.trim", "params": {...}}`, temps entiers). Choisir un
   format canonique unique, convertir au bord avec tests, ou aligner le
   patch sur le format local. Pas de traduction silencieuse.
3. **Surface d'outils** : 12 outils côté patch serveur vs 38 côté local.
   Décider la surface publique finale (lecture complète ? jobs ?
   aperçus ?) et aligner guide, allowlist client, scopes et parité dans
   le même lot.
4. **Révocation appareil** côté serveur + statut `device_status` réel.
5. **Coffres réels** : Windows/macOS/Linux testés sur appareils réels
   (ici : logique testée avec runner simulé ; cette VM Linux n'a pas
   `secret-tool`, donc `vault_backend: null` prouvé en réel, §7).

## 7. Preuves du 2026-12-21 (lecture seule, connexion réelle)

Connexion réelle au MCP unique via le connecteur Muse
(`custom.quantum-mcp`, jeton au coffre, aucun secret affiché),
ordre obligatoire respecté :

| Étape | Résultat |
|---|---|
| `ecosystem.guide` | OK, version **1.8.0**, 0 mention YourCut |
| `tools/list` | **71 outils**, **0 outil `yourcut.*`** |
| `ecosystem.services` | 8 services, aucun service YourCut |
| `ecosystem.status` | guide 1.8.0 ; Wiki/Search/releases/optimus OK ; Quantum Chat `TimeoutError` (8 s) au moment du contrôle |
| `ecosystem.parity` | OK, 0 mention YourCut |
| `ecosystem.whoami` | `authenticated: true`, identité `mcp_token_only` (pont Chat `UPSTREAM_UNREACHABLE`, aucun nom/e-mail inventé) ; scopes effectifs = hub/releases/chat/wiki/search/ecosystem + `quantum:full`, **aucun scope yourcut même avec `full`** ; Wiki lié, Search non lié |

**Blocage exact** : le MCP live ne déploie ni les outils `yourcut.*`,
ni les scopes `quantum:yourcut:*`, ni le service YourCut. C'est
l'état voulu (préparation locale seulement, déploiement en toute
dernière étape). L'appairage réel est donc impossible aujourd'hui
côté serveur ; tout le reste de la chaîne locale est prêt et testé.

Preuves locales (même jour, aucun commit) :

- `python3 -m unittest yourcut.mcp.tests.test_system_vault
  yourcut.mcp.tests.test_relay_service yourcut.mcp.tests.test_relay
  yourcut.mcp.test_scopes` → **63 tests OK** (16 nouveaux : coffre
  Linux/macOS simulés, secret jamais en argv, fail-closed sans coffre,
  appairage jeton-au-coffre-seul, code non brûlé sans coffre, boucle
  bornée/backoff, `plan_apply` distant refusé sans exécution).
- Intégration vrai `McpServer` local + `LocalExecutor` sur bundle de
  démonstration : `project_list` → 1 projet (`yc_demo`, révision 42) ;
  `plan_apply` → refus `local_approval_required` ; racine vide →
  `yourcut_not_linked` honnête propagé tel quel.
- `RelayService.status()` sur cette VM : `paired: false`,
  `vault_backend: null` (pas de `secret-tool`), fail-closed réel.

## 8. Non vérifié

- Appairage réel bout-en-bout (impossible tant que `yourcut.*` n'est
  pas déployé ; à prouver au lot final : pairing, lecture distante,
  plan, approbation sur appareil, application, undo, révocation).
- Coffres Windows (ctypes) et macOS (`security`) sur appareils réels ;
  Secret Service Linux avec vrai trousseau déverrouillé.
- Interface YourCut d'appairage/approbation (code QR, écran compte,
  affichage du plan distant) : hors zone backend/connexion.
- Comportement du serveur MCP sous charge de polling, expiration/
  rotation du jeton d'appareil, multi-appareils par compte.
- Quantum Chat injoignable au contrôle `ecosystem.status`/`whoami`
  ci-dessus (timeout amont) : identité de compte non vérifiée par ce
  chemin, seulement l'authentification du jeton MCP.

## 9. Lot de déploiement final (quand tout sera fini)

1. Réconcilier §6 (approbation, format d'opérations, surface d'outils).
2. Appliquer le patch serveur (scopes, 12+ outils, guide, parité,
   services) dans le repo `quantum-mcp`, tests serveur verts.
3. Déployer, puis prouver en lecture : guide nouvelle version,
   `tools/list` avec `yourcut.*`, scopes effectifs, `yourcut.status`
   = `device_not_linked` avant appairage.
4. Appairer un vrai appareil YourCut, prouver lecture distante, puis
   plan → approbation sur appareil → application → relecture/QA/undo.
5. Mettre à jour connecteur Muse (allowlist + guide) et ce document
   avec les preuves. Aucune étape avant la décision explicite de Nlox.
