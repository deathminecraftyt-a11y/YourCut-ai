# YourCut cloud comme Wiki : sans machine, toujours en ligne

Question de Nlox (2026-12-23) : Wiki-AI fonctionne sans machine
personnelle parce que son backend est hébergé (cloud). Possible
avec YourCut ? **Oui** — le relais YourCut est du Python pur
(zéro dépendance) + ffmpeg : il tourne dans un petit conteneur
hébergé gratuit au lieu de la machine Muse. Le téléphone peut
être verrouillé, éteint, absent : c'est le cloud qui répond au
MCP Quantum unique, comme Wiki.

## Ce qui est codé

- `yourcut/mcp/cloud_relay.py` : santé HTTP `GET /health`
  (aucun secret) + supervision du relais existant (poll sortant,
  capacités dérivées de `TOOL_SCOPES` — 85 outils au 2026-12-23,
  40 lecture + 45 écriture (dont les outils audio SoundCraft
  compilés dans le paquet), compte annoncé par l'appareil qui
  fait foi — approbations plan/enhanced inchangées).
- `Dockerfile.cloud` : `python:3.12-slim` + ffmpeg, utilisateur
  non-root, copie du seul paquet `yourcut/` (jamais `craft/`).
- `render.yaml` : blueprint Render Free (service web Docker).
- Appairage par secrets de l'hébergeur uniquement :
  `YOURCUT_PAIRING_CODE` au premier démarrage, puis
  `YOURCUT_DEVICE_ID` + `YOURCUT_DEVICE_TOKEN` (réinjection à
  chaque redéploiement, disque éphémère oblige). Aucun secret
  dans le dépôt, le chat ou les journaux.
- Sans appairage : `waiting_pairing` honnête, aucun faux
  appareil « en ligne » côté MCP.

## État réel au 2026-12-23 (vérifié en lecture seule)

`GET https://yourcut-cloud.onrender.com/health` répond HTTP 200 :
`{"service":"yourcut-cloud","status":"waiting_pairing","paired":false,"device_id":null,"relay_alive":false,"heartbeat_age_s":null,"error":null}`.
Donc aujourd'hui : **0 capacité cloud** — tant que l'appairage n'est
pas fait, aucun outil `yourcut.*` ne répond depuis le cloud, et
`/health` (comme `/`, même payload) ne révèle aucun identifiant
d'appareil (`device_id: null` ; une fois appairé, `device_id` non
secret sera visible publiquement sur cette URL, c'est assumé).

L'appairage restant est un **geste parent/Nlox uniquement** : générer
le code via `yourcut.pairing_start` dans le MCP Quantum, puis le
coller comme secret `YOURCUT_PAIRING_CODE` **dans Render** (jamais
dans le dépôt, le chat ou un rapport) et redéployer aussitôt (code
10 min, usage unique). Aucun agent ne génère ni ne manipule ce code
à sa place.

## Déploiement (gestes restants)

1. Render (compte existant de Nlox) > New > Blueprint > dépôt
   `YourCut-ai` → service `yourcut-cloud` (plan Free).
2. Dans Claude / MCP Quantum : `yourcut.pairing_start` → code
   10 min. Le coller **dans Render** comme secret
   `YOURCUT_PAIRING_CODE`, redéployer immédiatement.
3. Vérifier `https://yourcut-cloud.onrender.com/health`
   (`paired: true`, `relay_alive: true`), puis
   `yourcut.device_status` : « YourCut (cloud) » en ligne.
4. Durcir : récupérer device_id + jeton ? Le jeton ne ressort
   jamais du conteneur par design. Voie durable sans extraction :
   laisser le code d'appairage consommé (usage unique, il ne sert
   plus) — **mais** au prochain redéploiement l'état éphémère est
   perdu et il faudra un nouveau code (nouvel appareil, ancien à
   révoquer). Pour éviter ça : phase 2 ci-dessous.

## Limites honnêtes du gratuit

- **Veille Render Free** : mise en veille après 15 min sans
  trafic HTTP entrant, réveil ~1 min. Un ping externe sur
  `/health` toutes les ~10 min garde le service éveillé.
  750 h gratuites/mois par workspace : un service éveillé 24/7
  consomme 720–744 h, donc presque tout le quota — Quantum Chat
  (même workspace, éveillé seulement à l'usage) doit rester
  sobre, sinon suspension jusqu'au mois suivant.
- **CPU/RAM faibles** (0,1 CPU / 512 Mo en Free) : lectures,
  catalogues, plans, `project_list` OK ; `music_analyze` lent ;
  **rendu vidéo 1080p non garanti** (très lent, risque OOM).
  Le rendu lourd reste sur machine tant qu'un worker plus fort
  n'est pas branché.
- **Disque éphémère** : projets créés dans le cloud perdus au
  redéploiement/redémarrage. Ne pas y mettre l'unique copie
  d'un montage.
- **Deux appareils en ligne** (cloud + machine Muse) annoncent
  les mêmes capacités : le serveur peut dispatcher vers l'un ou
  l'autre. Une fois le cloud prouvé, révoquer/éteindre le relais
  machine pour n'avoir qu'un seul YourCut, comme Wiki.

## Phase 2 (pour le vrai « comme Wiki »)

1. **Persistance** : synchroniser la racine projets vers un
   stockage hébergé gratuit (Supabase Storage du backend Wiki,
   ou bucket équivalent) au démarrage/à chaque écriture, et
   l'identité d'appareil dans les secrets (déjà prévu :
   `YOURCUT_DEVICE_ID/TOKEN`).
2. **Réveil à la demande** : le MCP Quantum ping `/health` du
   cloud quand un outil `yourcut.*` arrive et que l'appareil est
   hors ligne, puis attend le poll (comme le réveil Render de
   Quantum Chat). Supprime le besoin de ping permanent et
   économise les heures gratuites.
3. **Rendu** : file de jobs vers un worker gratuit plus fort
   (ou rendu segmenté basse résolution dans le cloud, final sur
   machine), jamais de faux succès si le rendu échoue.
