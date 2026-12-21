# Checkpoint tâche 12d — UI web appairage : Appairer / Pause / Révoquer

Date : 2026-12-21 ~20:10 CET. Zone exclusive : UI web connexion
appairage (`yourcut/web/index.html`, `app.js`, `README.md`,
`tests/test_app_js.mjs`, `tests/test_web.py`,
`docs/captures/ui-appairage-2026-12-21/`, ce document).
**Aucun déploiement, aucun push, aucun appel live** — le MCP Quantum
unique reçoit YourCut en toute dernière étape (décision Nlox).
Suite directe du point 6.3 de `tache-12c-revocation.md`
(« boutons Appairer/Révoquer/Pause… à faire côté UI »).

## 1. Ce qui manquait

- Carte appairage = saisie de code seule ; clic = message « pas
  encore branché » en dur, code laissé dans le champ, aucun état
  d'appareil affiché.
- Aucun bouton Pause ; « Révoquer » ne concernait que la session
  OAuth, pas l'appareil appairé.

## 2. Livré (branché sur le contrat relais préparé 12c)

1. **Machine d'état `createDeviceLink(transport)`** dans `app.js`
   (fonctions pures, testables Node), miroir de `RelayService` :
   `pair()` (garde `already_paired` avant tout réseau, code non
   brûlé), `pause()`/`resume()` (pause locale, appairage conservé),
   `revoke()` honnête (succès/`already_revoked` → effacement ;
   injoignable → `still_paired`/`not_performed`, rien effacé, sauf
   `forceLocal` explicite qui déclare la révocation non faite),
   `status()` sans secret (`paired`, `device_id`, `device_name`,
   `paused`, `revocation: "not_checked"`, `transport_wired`).
2. **Contrat `RELAY_CONTRACT`** : base épinglée sur l'issuer Quantum,
   `POST /yourcut/pair/claim`, `POST /yourcut/device/revoke`
   (12c §3.2), allowlist d'erreurs identique à
   `relay._SERVER_ERROR_CODES` (12c §4), tout autre code assaini en
   `http_error`/`unauthorized`, messages FR sans fuite serveur.
   **`wired: false`** tant que les endpoints n'existent pas côté
   serveur : `buildRelayTransport()` renvoie `null`, zéro appel
   réseau, les boutons répondent `relay_not_wired` honnêtement.
   Jour J : passer `wired` à `true` dans le lot des endpoints
   serveur suffit, rien d'autre à recâbler.
3. **Transport fetch prêt** (prouvé sur faux fetch) : jeton
   d'appareil en en-tête `Authorization` seul (jamais corps/URL/
   journal), `credentials: "omit"`, `redirect: "error"`,
   `cache: "no-store"`, corps d'erreur borné + assaini, réponse
   `claim` validée strictement (device_id/jeton bornés sans espace,
   sinon `invalid_response`, aucun état créé).
4. **Boutons et état honnête** dans la carte « Lier cet appareil » :
   pastille d'état (`○ Non appairé` / `✓ Appairé (révocation non
   vérifiée)` / `⏸ Appairé · en pause locale`), ligne appareil
   (nom + identifiant + pause), **Appairer cet appareil** (actif
   seulement si code de forme valide et non appairé), **Mettre le
   relais en pause / Reprendre** (`aria-pressed`), **Révoquer cet
   appareil** (confirmation en deux temps, distinct de « Révoquer
   cette session »), **Oublier ici seulement** (caché, n'apparaît
   qu'après une révocation non confirmée). Pause/Révoquer désactivés
   tant que non appairé, avec texte expliquant que c'est l'état réel.
5. **Aucun secret** : code effacé du champ dès la tentative, jamais
   journalisé ; jeton d'appareil uniquement dans la fermeture JS
   (mémoire seule, jamais affiché/journalisé/`localStorage`/
   `sessionStorage` — verrouillé par test). Capacités annoncées par
   la PWA : `[]` (les 46 du relais sont celles du backend natif, les
   annoncer ici serait faux).
6. Test Python resserré : l'interdiction générique du mot
   « pairing » (anti faux consentement démo) a été retirée car les
   codes du contrat (`pairing_code_*`) sont légitimes ; les autres
   interdits restent.

## 3. Preuves (sorties réelles, 2026-12-21)

- `node --test yourcut/web/tests/test_app_js.mjs
  yourcut/web/tests/test_service_worker.mjs` → **41 tests OK**
  (dont 8 nouveaux 12d : contrat non branché/zéro transport,
  allowlist, sans-transport honnête, faux serveur
  appairage→pause→révocation sans secret exposé, injoignable→
  `still_paired`→oubli local, déjà-révoqué + codes typés sans
  fuite, réponse mal formée, faux fetch jeton en en-tête seul).
- `python3 yourcut/web/tests/test_web.py` → **35 tests OK**
  (dont `test_appairage_boutons_etat_honnete_12d`).
- Captures locales Playwright (`docs/captures/ui-appairage-2026-12-21/`,
  script + `RAPPORT.md`) : desktop/mobile × clair/sombre, scénario
  joué (saisie code factice → Appairer → note honnête, champ effacé,
  état « Non appairé », Pause/Révoquer désactivés, débordement 0,
  **0 requête externe, 0 erreur console**). Capture mobile claire
  relue visuellement.

## 4. Blocages / reste

1. **Serveur** : endpoints `/yourcut/*` inexistants sur le MCP live
   (12c §6.1) — `wired` reste `false` jusqu'au lot de déploiement
   final ; retest live à étendre comme prévu en 12c §6.2, en
   ajoutant le parcours UI (appairer → pause → reprendre → révoquer
   → état effacé).
2. **Jeton mémoire seule** : recharger la page perd l'appairage
   local sans révoquer côté serveur (dit dans l'UI). Jour J :
   révoquer avant rechargement ou depuis le compte
   (`device_status`/`device_revoke`) ; le coffre système reste la
   voie du backend natif. À décider au déploiement si la PWA doit
   appairer du tout ou seulement piloter l'état du compte.
3. Non vérifié : appareil réel de Nlox, scan QR (toujours
   « bientôt », désactivé), pause serveur (distincte de la pause
   locale, 12c §3.3).
