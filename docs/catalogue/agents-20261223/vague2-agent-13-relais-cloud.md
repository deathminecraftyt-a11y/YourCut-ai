# Vague 2 agent-13 — Relais/cloud : capacités honnêtes (re-sonde)

Date : 2026-12-23, 02:52–02:56 CET. Base : rapport agent-10
(`agent-10-web-cloud-relais.md`) + skill `browser-qa-audit` appliqué en
**lecture seule** : sondes HTTP GET/HEAD publiques, `status` local sans
secret, inventaire statique. **Aucun navigateur live** : aucun clic,
console, rendu 390/768/1280 px vérifié ici. Aucun fichier partagé
modifié, aucun push, aucun secret lu/affiché (device_id masqué).
HEAD local au moment des sondes : `3564f4c`.

## Verdict

Depuis l'agent-10, le chiffre machine est devenu vrai au niveau du
code commité (**83 = `TOOL_SCOPES` au HEAD**, 38 lecture + 45 écriture),
mais **rien n'a bougé côté cloud** : Render est toujours
`waiting_pairing`, donc **0 capacité cloud réelle**, et les docs
connexion annoncent toujours **74**. Deux écarts nouveaux trouvés :
`heartbeat_age_s` ne peut pas se renseigner pendant un fonctionnement
normal, et la santé cloud répond **501 à HEAD** (vérifié live).

## État réel sondé (2026-12-23 ~02:53 CET)

| Surface | Sonde | Résultat |
|---|---|---|
| Cloud Render | `GET https://yourcut-cloud.onrender.com/health` et `/` | 200 en ~0,6–0,9 s : `{"service":"yourcut-cloud","status":"waiting_pairing","paired":false,"device_id":null,"relay_alive":false,"heartbeat_age_s":null,"error":null}` — identique sur `/` |
| Cloud Render | `GET /inconnu-vague2-13` ; `HEAD /health` et `HEAD /` | **404** (bon) ; **501 Not Implemented** (handler `do_GET` seul) |
| Cloud local (machine Muse) | processus `cloud_relay` PID 27930 depuis 00:55 UTC, écoute `0.0.0.0:18760` ; `GET 127.0.0.1:18760/health` | Même `waiting_pairing` non appairé. Ce n'est **pas** Render : un conteneur cloud local orphelin (parent 1) tourne depuis ~1 h sans appairage — à éteindre ou assumer, il ne sert aucune capacité |
| Relais machine | `relay_daemon status` (filtré, sans secret) | `paired:true, paused:false, revocation:"not_checked", vault_backend:"file-0600", token_in_vault:true, capabilities_count:83`, racine `~/workspace/yourcut-projects` (1 projet `relais-claude.yourcut`) |
| Relais machine | processus + journal | Superviseur depuis 00:41 UTC, enfant `run` relancé **01:27:33 UTC** (`capacités=83`, poll 3 s) après le redémarrage 01:23:56 UTC vu par l'agent-10 ; aucun `heartbeat.json` dans le dossier d'état (voir écart P1) |
| Web live | SHA-256 de 6 fichiers vs `yourcut/web/` local | **Identiques 6/6** (`index.html`, `app.js`, `styles.css`, `service-worker.js` v16, `manifest.webmanifest`, `demo-projects.json`) ; en-têtes `/` : HSTS présent, toujours aucun CSP/`X-Content-Type-Options`/`Referrer-Policy`/`Permissions-Policy`, `Access-Control-Allow-Origin: *` |
| Tests existants | `python3 -m unittest yourcut.mcp.tests.test_cloud_relay yourcut.mcp.tests.test_relay_daemon` | **14/14 OK** (pytest absent de la machine) |

## Capacités annoncées vs prouvées

| Appareil | Annoncé | Réel vérifié | Honnête ? |
|---|---|---|---|
| Relais machine | 83 (statut, journal, `yourcut/mcp/README.md`, manifeste) ; **74** dans `docs/connexion/relais-toujours-actif.md:24`, `yourcut-cloud-sans-machine.md:15` et 2 commentaires de `yourcut/web/app.js` (« 74 branchées », « ses 74 actions ») | `relay.CAPABILITIES` dérivée de `TOOL_SCOPES` sans doublon : **83** (38 read / 45 write ; approbations : 42 none, 16 plan, 25 enhanced). Au HEAD `3564f4c` les scopes committés donnent déjà 83 — l'écart « 83 non commité » de l'agent-10 est résorbé pour les **noms** | **Partiellement** : mécanisme sain, mais docs à 74 fausses, et **annoncé ≠ prouvé** : cette sonde n'a exécuté aucun des 83 outils ; l'exécution réelle reste celle rapportée par les autres lots (lecture prouvée, écritures sous approbation) |
| Relais machine (code chargé) | 83 capacités du moteur local | L'enfant `run` a chargé le code à 01:27 UTC ; `registry_tools.py`, `server.py`, `soundcraft_tools.py`, `relay.py` ont été modifiés dans l'arbre à 01:41–01:48 UTC (agents parallèles vague 2). Les **noms** annoncés restent 83 (scopes inchangés), mais les **implémentations** servies sont celles d'avant ces modifications | À dire : tant que le relais n'est pas relancé depuis un état commité, « 83 » décrit la table des scopes, pas le code exact qui répond |
| Cloud Render | « sans machine, toujours en ligne », 74 capacités (doc) | `waiting_pairing`, `paired:false`, `relay_alive:false` : **aucun appareil, 0 capacité servie**. Le `Dockerfile.cloud` commité compile bien SoundCraft depuis `craft/soundcraft` (la doc qui dit « copie du seul paquet `yourcut/`, jamais `craft/` » est périmée), mais l'image déployée n'est pas prouvée égale au HEAD et, non appairée, ne répond à aucun `yourcut.*` | **Santé honnête, promesse non tenue** : aucun faux « en ligne », mais le « comme Wiki » n'existe pas encore ; il manque le geste d'appairage par secret Render (Nlox) |
| PWA web | 4 lectures démo après appairage | Code inchangé et live = local : `WEB_RELAY_CAPABILITIES = [project_list, project_get, timeline_get, template_list]`, refus typé hors liste, poll 5 s/backoff 60 s, reprise `visibilitychange`/`online`/focus, WakeLock visible. Badge « Démo locale · lecture seule » et « seule origine tierce » du README toujours périmés (3 origines dans `app.js` : `quantum-mcp-nlox.vercel.app`, `api.openverse.org`, `commons.wikimedia.org`) — écarts agent-10 non corrigés | **Oui pour les capacités**, non pour les libellés |

## Écran verrouillé : honnête, inchangé

- PWA : la limite est écrite dans l'UI (« verrouillé peut être
  suspendu (hors ligne après ~90 s) »), le README et
  `relais-toujours-actif.md` ; WakeLock ne vaut que visible, jeton en
  mémoire seule perdu au rechargement. Aucune promesse de fond
  téléphone — correct.
- Relais machine toujours allumée : la seule voie « en ligne » prouvée
  localement (appairé, non en pause, poll 3 s). **Non prouvé ici** :
  la vue serveur (`yourcut.device_status` via le MCP unique, hors
  zone) et la révocation (`revocation:"not_checked"` assumé par
  `status` — honnête, ne pas le lire comme « non révoqué »).
- Cloud : téléphone éteint possible **seulement après appairage** ;
  aujourd'hui ce serait faux de le promettre. Limites Render Free
  (veille 15 min sans ping, 750 h/mois partagées, 0,1 CPU/512 Mo,
  disque éphémère, double appareil cloud+machine ambigu) restent
  écrites dans la doc — honnêtes.

## Écarts (par priorité)

### P1 — `heartbeat_age_s` structurellement null en fonctionnement normal
`relay_daemon` n'écrit `heartbeat.json` qu'au **retour** de
`poll_loop` (erreur typée ou `max_cycles`) ; en boucle normale sans
borne il ne revient jamais, donc le fichier n'existe pas (vérifié :
absent sur la machine malgré un relais vivant) et la santé cloud
affichera `heartbeat_age_s: null` même appairée et en ligne.
`status:"online"` repose alors uniquement sur `relay_alive`
(processus fils vivant), pas sur un poll récent : un relais fils
vivant mais bloqué réseau resterait « online ». Correction : écrire
le heartbeat à chaque cycle de poll (ou toutes les ~30 s) côté
daemon, et/ou faire dépendre `online` d'un âge < 90 s. Re-test :
test disjoint ci-dessous (expectedFailure) + `/health` appairé.

### P1 — Docs à 74 capacités (et Dockerfile décrit à l'envers)
`relais-toujours-actif.md:24`, `yourcut-cloud-sans-machine.md:15`,
commentaires `app.js` : 74 au lieu de 83 ; la doc cloud dit aussi
« copie du seul paquet `yourcut/` (jamais `craft/`) » alors que
`Dockerfile.cloud` copie et compile `craft/soundcraft`. Correction :
ne plus figer de chiffre en prose (ou générer depuis `TOOL_SCOPES`)
et aligner la description du Dockerfile. Re-test : grep `74 capacités`
= 0 ; test disjoint expectedFailure.

### P2 — Santé cloud : HEAD = 501
Vérifié live et en local : `HEAD /health` → 501 (pas de `do_HEAD`).
Render et la plupart des pingers utilisent GET (le `healthCheckPath`
fonctionne), mais un pinger HEAD conclurait « mort ». Correction :
`do_HEAD` = en-têtes de `do_GET` sans corps. Re-test : `curl -I`
live = 200 ; test disjoint expectedFailure.

### P2 — Cloud local orphelin sur `0.0.0.0:18760`
Un `cloud_relay` non appairé écoute sur toutes les interfaces de la
machine Muse depuis 00:55 UTC. Risque faible (GET santé seul, aucun
secret, `device_id` seulement si appairé), mais surface inutile et
source de confusion avec Render. Correction : l'éteindre ou le
documenter ; lier à `127.0.0.1` en local.

### P3 — Repris agent-10, non corrigés, non re-audités au clic
Badge « Démo locale · lecture seule » permanent, README « seule
origine tierce », bouton QR inerte, en-têtes de sécurité web absents,
premier lancement sur Connexion, `device_id` public dans `/health`
quand appairé. Voir le rapport agent-10 pour repro/corrections.

## Test disjoint ajouté

`test_vague2_agent13_relais_cloud.py` (même dossier, aucun fichier
partagé touché) — **7 tests, OK, 3 expectedFailure** (les écarts
P1/P2 ci-dessus, qui deviendront « unexpected success » une fois
corrigés) :

```bash
python3 docs/catalogue/agents-20261223/test_vague2_agent13_relais_cloud.py
# Ran 7 tests — OK (expected failures=3)
```

Il verrouille : capacités dérivées des scopes sans doublon, compte
83 = 38/45, 4 lectures web + texte écran verrouillé présent,
`waiting_pairing` sans faux en ligne.

## Non vérifié

- Vue serveur MCP (`device_status`, dispatch réel des 83, appairage
  PWA réel, pause/révocation réelles) : hors zone lecture seule.
- Exécution des 83 outils par le processus relais en marche (code
  chargé à 01:27 UTC, arbre modifié depuis) et image Render déployée
  vs HEAD.
- Clics/console/rendus du web (navigateur live interdit ici) ;
  recherches Openverse/Wikimedia réelles ; installation PWA.
- Appairage cloud Render : geste secrets de Nlox, non fait.
