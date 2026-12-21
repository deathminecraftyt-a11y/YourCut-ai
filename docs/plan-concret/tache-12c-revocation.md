# Checkpoint + spec tâche 12c — Révocation d'appareil serveur et appairage réel préparé

Date : 2026-12-21 ~20:05 CET. Zone exclusive : spec révocation/
appairage (ce document) + zone relais locale (`yourcut/mcp/relay.py`,
`relay_service.py`, nouveau `tests/test_relay_revocation.py`).
**Aucun déploiement, aucun push, aucun outil MCP live appelé** —
décision Nlox : le MCP Quantum unique reçoit YourCut en toute
dernière étape. Le live n'expose toujours aucun `yourcut.*` ; tout ce
qui suit est la préparation prouvée localement + le contrat exact à
implémenter côté serveur le jour du déploiement.

## 1. Ce qui manquait après 12/12b

- 12b a livré le relais complet (46 capacités, approbations, pause
  locale persistée) mais `unpair()` restait local : **aucune
  révocation serveur**, un jeton d'appareil volé/perdu restait valide
  côté serveur pour toujours.
- Pire, côté client : `poll_loop` traitait toute erreur en backoff —
  un appareil révoqué aurait re-pollé indéfiniment avec un jeton mort,
  et les erreurs HTTP serveur remontaient brutes (`HTTPError`).
- Ré-appairer par-dessus un appairage existant aurait laissé l'ancien
  appareil vivant côté serveur (orphelin, jeton encore valide).

## 2. Livré côté client relais (prouvé, §5)

1. **`relay.revoke(device_id, token)`** — `POST /yourcut/device/revoke`
   authentifié par le jeton d'appareil (en-tête `Authorization`
   seul, jamais dans le corps/journal).
2. **Erreurs HTTP typées et assainies** (`relay._post`) : le corps
   d'erreur serveur, borné, n'est relayé que si son code est dans
   l'allowlist du contrat (§4) ; sinon `http_error` (401/403 sans
   code → `unauthorized`). Jamais de message/chemin serveur recopié.
3. **Signal de révocation terminal au poll** : erreur
   `device_revoked`/`device_not_linked` (403/410) **ou** corps 200
   `{"revoked": true}` → aucune commande exécutée (même présente
   dans la réponse), `poll_loop` efface coffre + état local et
   s'arrête au lieu du backoff infini.
4. **`RelayService.revoke()` honnête** : succès serveur →
   `server_revocation: performed` + effacement local ; déjà révoqué/
   inconnu → `already_revoked` + effacement ; serveur injoignable →
   **rien n'est effacé**, `still_paired`/`not_performed`
   (réessayable), sauf `force_local=True` explicite qui efface
   localement en déclarant toujours la révocation non faite. Jamais
   de « révoqué » affirmé sans réponse serveur. `unpair()` inchangé
   (local seul, déclaré tel quel).
5. **Garde anti-orphelin** : `pair()` refuse `already_paired` avant
   tout réseau si un appairage valide existe (code à usage unique
   non brûlé) ; révoquer/désappairer d'abord, explicitement.
6. **`status()`** expose `revocation: "not_checked"` : l'état local
   seul ne prouve jamais « non révoqué ».

## 3. Spec serveur à implémenter au déploiement (MCP Quantum unique)

### 3.1 Outil MCP nouveau : `yourcut.device_revoke`

À ajouter aux 3 outils service du manifeste (`status`,
`device_status`, `pairing_start`) → **4 outils service, 50 exposables**
au manifeste régénéré le jour J (ajouter l'entrée à
`OUTILS_SERVICE` de `generer-manifest.py` dans le même lot ; pas fait
maintenant pour ne pas annoncer un outil inexistant).

- Scope `quantum:yourcut:write`, approbation explicite renforcée
  (même niveau que `pairing_start` au minimum : l'IA ne révoque
  jamais un appareil sans accord humain sur l'appel exact).
- Entrée : `{device_id}` (opaque borné) ou `{}` = tous les appareils
  du compte (confirmation renforcée nommant le nombre).
- Effet atomique : tombstone (§3.3), jeton invalidé, commandes en
  file annulées (`command_expired` pour l'appelant en attente),
  résultats tardifs refusés.
- Sortie honnête : `{status: "revoked", device_id, revoked_at}` ou
  `device_not_linked` si inconnu/déjà révoqué — jamais un succès
  inventé. Idempotent : révoquer deux fois = même état final.
- `yourcut.device_status` (read) liste les appareils du compte :
  `device_id`, nom, appairé le, dernier poll, capacités annoncées,
  `paused`/`revoked` — sans jamais exposer jeton ni hash.

### 3.2 Endpoints appareil (hors MCP, jeton d'appareil en Bearer)

| Endpoint | Corps | Réponses typées |
|---|---|---|
| `POST /yourcut/pair/claim` | `{code, device_name, capabilities}` | 200 `{device_id, device_token}` ; `pairing_code_invalid` 401, `pairing_code_expired`/`pairing_code_used` 410, `pairing_rate_limited` 429 |
| `POST /yourcut/device/poll` | `{device_id, capabilities}` | 200 `{command}`/`{command: null}` ; `device_revoked` 403, `device_not_linked` 404, `device_paused` 409 |
| `POST /yourcut/device/result` | `{device_id, command_id, ok, result}` | 200 ; `device_revoked` 403, `command_not_found`/`command_expired` 410 |
| `POST /yourcut/device/revoke` | `{device_id}` | 200 `{status: "revoked"}` ; `device_revoked` 410 (déjà), `device_not_linked` 404 |

Erreurs au format unique `{"error": {"code": "..."}}` — c'est
exactement ce que le client assainit (§2.2) ; aucun message libre
n'est nécessaire ni relayé.

### 3.3 Tombstone et jetons

- Enregistrement appareil : `device_id`, compte, nom, capacités,
  `paired_at`, `last_poll_at`, `paused`, `revoked_at` (null tant
  qu'actif). Révocation = `revoked_at` posé, **enregistrement
  conservé** (tombstone) pour répondre `device_revoked` plutôt que
  « inconnu » et pour l'audit ; purge seulement après rétention
  décidée (proposition : 90 jours), jamais de réutilisation de
  `device_id`.
- Jeton d'appareil : aléatoire ≥ 256 bits, **hashé côté serveur**
  (SHA-256 + comparaison constante), montré une seule fois au
  `claim`, jamais journalisé ni réaffiché. Côté YourCut : coffre
  système seul (déjà prouvé 12b).
- Toute route appareil vérifie : jeton ↔ `device_id` ↔ compte,
  `revoked_at is null`, sinon refus typé ci-dessus. Un jeton révoqué
  ne peut ni poller, ni poster de résultat, ni se ré-appairer.
- Commandes en file d'un appareil révoqué : annulées immédiatement ;
  commande en cours d'exécution au moment de la révocation : son
  résultat est refusé (`device_revoked`) et l'appelant MCP reçoit
  l'erreur typée — pas de résultat fantôme. L'exécution locale déjà
  faite n'est pas « annulée » rétroactivement (honnêteté : les
  écritures exigeaient déjà une approbation locale exacte).
- Pause ≠ révocation : pause serveur (via `device_status`/compte) =
  aucune commande délivrée, jeton conservé, reprise possible ;
  révocation = définitive, nouvel appairage obligatoire. La pause
  locale 12b reste en plus, indépendante.

### 3.4 Appairage réel (bout en bout, jour J)

1. `yourcut.pairing_start` (write, approbation explicite) émet un
   code à usage unique, **10 min**, lié au compte + scopes accordés,
   stocké hashé côté serveur ; QR optionnel portant le même code
   (jamais un jeton).
2. L'utilisateur tape/scanne le code dans YourCut ; `pair()` refuse
   avant réseau sans coffre système et si déjà appairé (§2.5) —
   le code n'est brûlé que par un `claim` réel.
3. `claim` : code vérifié (existant, non expiré, non utilisé,
   rate-limit par compte/IP : proposition 5 échecs/10 min →
   `pairing_rate_limited`), marqué utilisé atomiquement, appareil
   créé, jeton émis une fois, capacités 46 enregistrées.
4. Confirmation visible des deux côtés : YourCut affiche
   `device_id` + nom ; `yourcut.device_status` montre l'appareil en
   ligne au premier poll. Échec à toute étape = code invalide/
   expiré typé, aucun appareil à moitié créé.
5. Multi-appareils : autorisé (un `device_id` par installation) ;
   le dispatch choisit un appareil en ligne non pausé/non révoqué
   annonçant la capacité, sinon `device_not_linked` honnête.

### 3.5 Audit

Journal serveur (sans secret) : `pairing_started/claimed/failed`,
`device_revoked` (par qui : outil MCP, appareil lui-même, compte),
`device_paused/resumed`, avec horodatage + `device_id`. C'est la
preuve à montrer à Nlox après le premier appairage/révocation réels.

## 4. Codes d'erreur du contrat (allowlist client)

`device_revoked`, `device_not_linked`, `device_paused`,
`pairing_code_invalid`, `pairing_code_expired`, `pairing_code_used`,
`pairing_rate_limited`, `unauthorized`, `forbidden`,
`invalid_argument`, `command_not_found`, `command_expired`.
Tout autre code serveur devient `http_error` côté client : ajouter
un code = le mettre dans cette liste **et** dans
`relay._SERVER_ERROR_CODES` dans le même lot.

## 5. Preuves (sorties réelles, 2026-12-21)

- Nouveau `tests/test_relay_revocation.py` (9 tests, faux serveur
  conforme au contrat §3.2, aucun réseau) : appairage→révocation
  bout en bout (jeton en en-tête seul, coffre+état effacés),
  déjà-révoqué serveur, injoignable→rien effacé puis `force_local`
  honnête, poll révoqué terminal (0 commande exécutée, effacement),
  corps 200 `revoked` commande ignorée, ré-appairage refusé sans
  réseau, codes d'appairage typés sans fuite de message, erreur HTTP
  inconnue assainie en `http_error`, revoke sans appairage honnête.
- `python3 -m unittest test_relay_revocation test_relay
  test_relay_service` → **40 tests OK** (31 avant + 9 nouveaux).
- Manifeste inchangé et cohérent : `generer-manifest.py --check` →
  `OK` (49 exposables = 40+6+3 ; le 4e outil service
  `device_revoke` n'entrera qu'au lot de déploiement, §3.1).

## 6. Blocages / reste — déploiement en dernier (décision Nlox)

1. **Serveur** : rien de §3 n'existe sur le MCP live (aucun
   `yourcut.*`, aucun endpoint `/yourcut/*` prouvé). À implémenter
   dans le patch de déploiement (spec tâche 12 §7), avec tests
   serveur du contrat §3.2/§4 et parité manifeste régénéré (50).
2. **Retest live à étendre** (`retest-list-tools.py`, jour J) :
   `pairing_start` → claim réel → `device_status` en ligne →
   lecture dispatchée → `device_revoke` → poll refusé
   `device_revoked` + effacement local prouvé → ré-appairage.
3. **Interface YourCut** : boutons Appairer/Révoquer/Pause branchés
   sur `pair()/revoke()/pause()` et affichage `device_id` — hors
   zone relais, à faire côté UI (tâche interface) ; le service est
   prêt et testé.
4. Non vérifié : appareil réel, coffre système sur matériel de
   Nlox, expiration/rate-limit serveur, multi-appareils — par
   conception jusqu'au déploiement final.
