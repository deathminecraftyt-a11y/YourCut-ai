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
- Appairage par secrets de l'hébergeur uniquement, voie
  durable recommandée : appairer d'abord en local dans un état
  dédié, puis poser `YOURCUT_DEVICE_ID` + `YOURCUT_DEVICE_TOKEN`
  dans Render (réinjection à chaque redéploiement, disque
  éphémère oblige) et laisser `YOURCUT_PAIRING_CODE` absent.
  Le code direct dans Render n'est qu'un repli : code de 10 min
  contre un rebuild Docker complet, et jeton créé dans le
  conteneur jamais extractible (nouvel appairage à chaque
  redéploiement). Aucun secret dans le dépôt, le chat ou les
  journaux.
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

L'appairage restant est un **geste Nlox uniquement** : aucun agent
ne génère, ne voit ni ne manipule le code d'appairage ou le jeton.
La séquence exacte (voie durable, sans course contre les 10 min du
code) est ci-dessous ; tant que ses 3 preuves ne sont pas vertes,
l'état annoncé est « secrets posés, en cours de preuve », jamais
« connecté ».

## Déploiement (gestes restants, séquence exacte)

1. Render (compte existant de Nlox) > New > Blueprint > dépôt
   `YourCut-ai` → service `yourcut-cloud` (plan Free). **Déjà
   fait** au 2026-12-23 : le service répond `waiting_pairing`.
2. Précondition sans secret : `/health` répond toujours
   `waiting_pairing` / `paired: false` ; sinon s'arrêter et
   relire l'état réel. Machine contrôlée par Nlox, écran non
   partagé, aucun agent dans la session terminal. État dédié
   cloud (ne pas réutiliser l'état du relais machine : même
   identité pollant des deux côtés), coffre fichier explicite.
3. Appairage local dédié (Nlox seul, dans la fenêtre de 10 min) :
   générer le code via `yourcut.pairing_start` dans le MCP
   Quantum, puis aussitôt, depuis le dépôt `YourCut-ai` :

   ```bash
   read -rsp 'Code appairage: ' CODE; printf '%s\n' "$CODE" | python3 -m yourcut.mcp.relay_daemon --state-dir ~/.local/state/yourcut-cloud-pairing --vault file pair --device-name "YourCut (cloud)"; unset CODE
   ```

   Code lu sur stdin (jamais en argv, visible dans `ps`), masqué
   à la saisie, absent de l'historique shell. En cas d'échec,
   noter le seul `code` d'erreur ; un seul nouvel essai avec un
   code frais, puis arrêt et diagnostic après deux échecs sans
   nouveau diagnostic. Ne jamais lancer `run`/`supervise` depuis
   cet état : cette identité ne doit poller que depuis le cloud.
4. Preuve locale sans secret :
   `python3 -m yourcut.mcp.relay_daemon --state-dir ~/.local/state/yourcut-cloud-pairing --vault file status`
   → `paired: true`, `device_id` non nul (non secret, à
   conserver), `token_in_vault: true`,
   `vault_backend: "file-0600"`, `revocation: "not_checked"`.
5. Injection Render (Nlox seul, sans expiration) : dashboard
   Render → service `yourcut-cloud` → Environment/secrets.
   `YOURCUT_DEVICE_ID` = le `device_id` de l'étape 4.
   `YOURCUT_DEVICE_TOKEN` = contenu du fichier
   `~/.local/state/yourcut-cloud-pairing/device-token`, ouvert
   par Nlox seul dans un éditeur (pas de `cat` : scrollback et
   captures), copié-collé directement dans le champ secret,
   éditeur fermé sans enregistrer, presse-papiers écrasé
   ensuite. Vérifier `YOURCUT_PAIRING_CODE` **absent** (le
   retirer s'il traîne d'un essai antérieur).
   `YOURCUT_DEVICE_NAME` vaut déjà `YourCut (cloud)`.
   Enregistrer, redéployer une fois, attendre la fin : aucune
   course, l'identité adoptée (`adopt_device`) n'expire pas.
6. Preuves dans cet ordre, avant toute annonce « connecté » :
   (a) `GET https://yourcut-cloud.onrender.com/health` →
   `status: "online"`, `paired: true`, `relay_alive: true`,
   `heartbeat_age_s` petit, `device_id` égal à celui de
   l'étape 4, `error: null` ; (b) `yourcut.device_status` via
   le MCP Quantum unique → « YourCut (cloud) » en ligne ;
   (c) une lecture réelle, ex. `yourcut.project_list`, réponse
   réelle (liste même vide). Pour attribuer (c) au cloud sans
   ambiguïté, mettre le relais machine Muse en pause le temps
   du contrôle : les deux appareils annoncent les mêmes
   capacités. Une fois le cloud prouvé, éteindre/révoquer le
   relais machine pour n'avoir qu'un seul YourCut.
7. Nettoyage après preuves vertes (décision Nlox, défaut
   recommandé) : supprimer le fichier local `device-token` et
   l'état dédié en gardant le `device_id` noté ; la copie de
   référence devient le secret Render. Contrepartie : secret
   Render perdu = nouvel appairage et révocation de l'ancien.
   Supprimer le fichier local ne révoque rien côté serveur.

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
