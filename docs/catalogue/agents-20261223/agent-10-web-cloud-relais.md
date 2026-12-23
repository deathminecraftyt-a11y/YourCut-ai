# Agent 10/15 — Interface web YourCut + relais/cloud : capacités honnêtes

Date : 2026-12-23, ~02:23–02:30 CET. Zone : `https://yourcut-web.vercel.app`,
relais machine Muse, cloud Render `yourcut-cloud`.
Méthode : skill `browser-qa-audit` appliqué en **lecture seule** — fetch texte
public + inventaire statique du code + statut local sans secret. **Aucun
navigateur live** (interdit pour cet agent) : les contrôles n'ont pas été
exercés au clic, aucune console/réseau de navigateur capturée, aucun rendu
390/768/1280 px vérifié visuellement. Aucun code modifié, aucun push.

## Verdict en une phrase

L'honnêteté de fond est bonne (cloud `waiting_pairing` réel, PWA qui
n'annonce que 4 lectures démo, limites écran verrouillé dites), mais le
**compte de capacités annoncé dans les docs et la mission (74) est faux
partout** : 77 au HEAD commité, **83 annoncées en ce moment par le relais
machine en marche** (code SoundCraft non commité d'un agent parallèle), et
plusieurs libellés web (« démo lecture seule », « seule origine tierce »)
sont périmés par rapport à ce que la PWA fait réellement.

## Preuves recueillies

| Surface | Preuve | Résultat |
|---|---|---|
| Web live | HEAD `/` + fetch texte | HTTP 200, Vercel, HSTS ; premier lancement = vue Connexion (accueil), pas Projets |
| Web live = local | SHA-256 de 6 fichiers (`index.html`, `app.js`, `styles.css`, `service-worker.js`, `manifest.webmanifest`, `demo-projects.json`) | **Identiques** live/local ; SW `yourcut-web-v16` |
| Tests web existants | `python3 yourcut/web/tests/test_web.py` ; `node --test yourcut/web/tests/test_app_js.mjs` | 41/41 OK ; 38/38 OK (dont heartbeat web, exécuteur web, licenceGuard) |
| Cloud Render | `GET https://yourcut-cloud.onrender.com/health` et `/` | HTTP 200 en ~1,1–1,5 s : `{"service":"yourcut-cloud","status":"waiting_pairing","paired":false,"device_id":null,"relay_alive":false,"heartbeat_age_s":null,"error":null}` |
| Relais machine | `relay_daemon status` (sans secret) + journal local + processus | Appairé, non en pause, poll 3 s, racine `~/workspace/yourcut-projects` (1 projet `relais-claude.yourcut`), coffre `file-0600` |
| Journal relais | démarrages 2026-12-23 | 00:41 UTC : `capacités=77` ; **01:23:56 UTC (02:23:56 CET, pendant cette vague) : redémarrage `capacités=83`** |

## Capacités : ce qui est annoncé vs ce qui est vrai

| Appareil | Annoncé (doc/mission) | Réel vérifié | Honnête ? |
|---|---|---|---|
| PWA web (après appairage) | 4 lectures : `project_list`, `project_get`, `timeline_get`, `template_list` | Code `WEB_RELAY_CAPABILITIES` = exactement ces 4, projets démo étiquetés `yourcut-web-demo`, refus typé hors liste, poll 5 s, backoff 60 s, reprise `visibilitychange`/`online`/focus, WakeLock | **Oui** — et la limite « navigateur écran verrouillé suspendu → hors ligne après ~90 s » est dite dans l'UI, le README et `docs/connexion/relais-toujours-actif.md` |
| Relais machine Muse | « 74 capacités » (mission + `relais-toujours-actif.md:24` + `yourcut-cloud-sans-machine.md:15`) | **77** au HEAD `2c08953` (= `TOOL_SCOPES` commité, confirmé par le journal 00:41 UTC et la docstring de `relay.py`) ; **83** dans l'arbre de travail et dans le processus relancé à 02:23:56 CET (38 lecture + 45 écriture) : +6 outils SoundCraft (`audio_session_get/create/update`, `audio_plugin_list`, `audio_command_list`, `audio_bounce_create`) **non commités, non poussés** | **Non** — 74 n'existe nulle part ; 83 dépend d'un arbre sale, un redémarrage depuis un checkout propre retomberait à 77 et le cloud déployé ne connaît pas ces 6 outils |
| Cloud Render `yourcut-cloud` | `waiting_pairing` | Confirmé live ci-dessus : aucun appareil, aucun faux « en ligne », `relay_alive:false` | **Oui** — mais donc **0 capacité cloud aujourd'hui** : tant que l'appairage par secret Render n'est pas fait, le « sans machine » ne répond à aucun outil `yourcut.*` |

Mécanique d'annonce saine en soi : `relay.CAPABILITIES` est dérivée de
`scopes.TOOL_SCOPES` (jamais recopiée), `capability_table()` expose
scope + niveau d'approbation par outil, écritures = plan/enhanced enforced
localement, `plan_apply` inventé refusé, auto-approbation refusée. Le
problème n'est pas le mécanisme, c'est le **chiffre figé dans les docs** et
l'annonce depuis un arbre non commité.

## Inventaire web (statique, 8 vues, 69 boutons / 26 champs / 5 selects)

Navigation unique même DOM, responsive CSS <600 / 600–839 / ≥840 px,
cibles ≥48 px, `safe-area`, `prefers-reduced-motion`, skip-link, libellés
toujours visibles : conforme au README sur le papier (non vérifié au rendu).

1. **Projets** (`#projects`) : recherche, 4 filtres format, réinitialiser,
   grille démo (4 projets, `demo-projects.json` lecture seule).
2. **Montage** (`#timeline`) : aperçu simulé, play/scrub désactivés tant
   qu'aucun projet choisi, pistes/clips/détails en lecture seule.
3. **Modèles** (`#templates`) : filtres catégorie (titres/bandeaux/outros).
4. **Ajouts** (`#community`) : filtres 6 types + **créer/publier un ajout
   sur cet appareil** (localStorage `yourcut-community-mine`).
5. **Ressources** (`#ressources`) : recherche import direct (Openverse /
   Wikimedia), filtres, preuve de licence manuelle, export JSON, copie
   crédits, effacement — preuves en localStorage.
6. **Sons** (`#sfx`) : recherche Freesound CC0 via Openverse, 8 presets,
   catalogue d'audit des sources, preuves locales.
7. **Quantum** (`#connexion`) : accueil premier lancement (créer compte /
   se connecter OAuth PKCE / continuer local), 6 services + scopes
   lecture par défaut, consentement par service, appairage appareil
   (code XXXX-XXXX, pause/révocation), révocation session, journal local,
   fond/verre (3×4×2 réglages persistés).
8. **À propos** (`#about`) : responsive, accessibilité, crédit licence.

Contrôles désactivés au départ, tous expliqués dans l'UI sauf un :
`play-btn`/`scrub` (aucun projet), `accueil-create`/`accueil-signin`/
`oauth-open` (activés par le JS si OAuth configuré + scopes choisis),
`link-continue` (format de code), `link-pause`/`link-revoke`/
`revoke-device` (rien d'appairé — texte explicite « pas un bouton cassé »),
et **`link-scan` « Scanner le QR (bientôt) » : désactivé en permanence,
aucun handler dans `app.js`, explication seulement en `title`** (invisible
au tactile) — seul contrôle inerte de la page.

## Bugs / écarts (page, repro, cause, correction, re-test)

### P0 — Compte de capacités faux et annonce depuis un arbre non commité
- Où : docs connexion (74), relais machine en marche (83), HEAD (77).
- Repro : `relay_daemon status` → `capabilities_count: 83` ;
  `git status` → `scopes.py`, `registry*.py`, `Dockerfile.cloud` modifiés,
  `soundcraft_tools.py` non suivi ; journal relais 02:23:56 CET.
- Cause : chiffre codé en dur dans la prose ; relais relancé depuis
  l'arbre de travail d'un autre agent pendant la vague.
- Correction : ne plus écrire de chiffre figé (ou le générer depuis
  `TOOL_SCOPES` au moment de la doc) ; ne relancer le relais que depuis un
  état commité/poussé, ou assumer et documenter « 83 en cours, non
  déployé ». Décider si les 6 SoundCraft partent dans le même lot cloud
  (le `Dockerfile.cloud` modifié compile `soundcraft-cli`, mais l'image
  Render déployée est encore celle du HEAD, sans SoundCraft).
- Re-test : après commit/push, `status` + journal + `yourcut.device_status`
  donnent le même nombre que les docs.

### P1 — « Seule origine tierce = auth Quantum » : faux
- Où : `yourcut/web/README.md` §Lancer (« la seule origine tierce jamais
  contactée est celle de l'auth Quantum »).
- Repro : `app.js` contacte aussi `api.openverse.org` (Ressources + SFX)
  et `commons.wikimedia.org` (Ressources) sur recherche explicite.
- Cause : README écrit avant les vues Ressources/Sons, jamais relu.
- Correction : lister les 3 origines tierces et leur déclencheur
  (recherche utilisateur explicite, jamais au chargement — à confirmer au
  navigateur live).
- Re-test : grep des hôtes dans `app.js` = liste du README.

### P1 — Libellés « démo lecture seule » périmés
- Où : titre d'onglet/manifest « Projets démo », `brand-sub`
  « Consultation démo · lecture seule », badge permanent « Démo locale ·
  lecture seule » (jamais mis à jour par `app.js`, même connecté/appairé).
- Repro : la PWA publie des ajouts locaux, enregistre des preuves,
  s'appaire et répond à 4 lectures MCP ; le badge dit toujours lecture
  seule. Le `title` du badge nuance, mais il est invisible au tactile.
- Cause : identité de la première version démo conservée pendant que les
  vues se sont ajoutées.
- Correction : badge d'état réel (démo locale / connecté Quantum /
  appareil appairé en ligne) et titre sans « démo » ou assumé partout.
- Re-test : états affichés = états réels dans les 3 situations, au
  navigateur live 390 px.

### P2 — Bouton QR inerte
- Où : `#connexion`, `link-scan` désactivé, `title="Scan QR pas encore
  branché"`, aucun code.
- Correction : brancher le scan ou retirer le bouton jusqu'à ce qu'il
  marche ; au minimum un texte visible, pas un tooltip.
- Re-test : chaque bouton visible produit l'effet promis (règle du skill).

### P2 — En-têtes de sécurité absents sur le site live
- Preuve : réponses Vercel `/`, `/app.js`, `/service-worker.js` : HSTS
  présent, mais **aucun CSP, `X-Content-Type-Options`, `Referrer-Policy`,
  `Permissions-Policy`** ; `Access-Control-Allow-Origin: *` sur les
  statiques (inoffensif ici, mais inutile).
- Cause : `vercel.json` ne définit que des `Cache-Control`.
- Correction : ajouter les en-têtes dans `vercel.json` (CSP compatible
  avec les 3 origines tierces ci-dessus + `backdrop-filter`/orbes inline).
- Re-test : `curl -I` live + page fonctionnelle au navigateur.

### P2 — Santé cloud : `device_id` public et racine = santé
- `cloud_relay.health_payload` publie `device_id` sans auth quand appairé
  (assumé « non secret » dans le code) et `/` renvoie la même santé que
  `/health`. Acceptable si assumé, mais à dire dans la doc cloud : l'URL
  publique révèle l'existence et l'identifiant de l'appareil cloud.
- Limites déjà honnêtes dans la doc : veille Render Free 15 min, quota
  750 h/mois partagé avec Quantum Chat, 0,1 CPU/512 Mo (rendu 1080p non
  garanti), disque éphémère (projets perdus au redéploiement), double
  appareil cloud+machine = dispatch ambigu tant que l'un n'est pas révoqué.

### P3 — Premier lancement : la connexion avant les projets
- Sans choix mémorisé et sans lien profond, l'app s'ouvre sur `#connexion`
  alors que le HTML marque Projets actif : le fetch texte public ne montre
  que la connexion. Choix produit assumé dans le README, mais un visiteur
  (ou un crawler) ne voit ni les projets ni ce que fait YourCut avant
  l'écran de compte ; « Continuer sans compte en local » est la sortie.
  À valider par Nlox, pas un bug technique.

## Ce qui est honnête et prouvé

- Cloud non appairé = `waiting_pairing`, `paired:false`, aucun faux en ligne.
- PWA : 4 capacités lecture démo seulement, étiquetées, limite écran
  verrouillé écrite dans l'UI ; tokens OAuth en mémoire seule, scopes
  lecture par défaut, scope ≠ approbation écrit noir sur blanc.
- Relais : capacités dérivées de la table des scopes, approbations
  plan/enhanced locales, révocation jamais affirmée sans réponse serveur,
  pause ≠ révocation, jeton jamais affiché/journalisé (vérifié dans les
  sorties lues : aucun secret).
- Web live strictement identique au code local (6/6 hashes), tests
  41 + 38 verts, SW v16 réseau-d'abord pour `app.js`/`styles.css`.

## Non vérifié (à faire au navigateur live / appareil réel)

- Clics réels des 69 boutons, erreurs console/réseau, OAuth bout en bout,
  appairage PWA réel + heartbeat vu côté MCP, pause/révocation réelles.
- Rendu 390 / 600–839 / ≥840 px, débordements, thèmes clair/sombre,
  réglages fond/verre persistés après rechargement, installation PWA.
- Recherches Openverse/Wikimedia réelles (CORS, quotas, licences affichées).
- `yourcut.device_status` / `project_list` via le MCP unique (hors zone
  lecture seule de cet agent) ; appairage cloud Render (geste secrets Nlox).
- Les 6 outils SoundCraft annoncés par le relais : exécution réelle non
  testée ici (zone d'un autre agent), seulement leur présence dans
  l'annonce.
