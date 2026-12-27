# YourCut Web — PWA statique (téléphone / tablette / bureau)

PWA statique de YourCut AI by Quantum, en **neuf vues** (8 destinations
de navigation + la timeline démo routable par `#timeline`) : **éditeur
unifié 7 modes** réel et local, consultation en **lecture seule** de
projets démo (liste, recherche, filtres, timeline avec pistes et aperçu
de lecture simulé), modèles motion, ajouts, ressources, sons,
**Connexion Quantum** et à propos. Les projets démo vivent dans
[`demo-projects.json`](demo-projects.json), un fichier local ; hors
connexion Quantum explicite, aucune donnée n'est envoyée.

## Éditeur unifié 7 modes (vue Éditeur)

Intégré le 2026-12-26 depuis le candidat testé (noyau `core.js`,
écrans `editor.js`), sans casser OAuth/PWA ni les vues existantes :

- **7 modes, un seul projet** : Montage (central connecté), Animation,
  Sound, Photo & Design, VFX & 3D, **YourCut CapCut**, **YourCut
  Motion**. Bouton **rond flottant déplaçable** pour changer de mode,
  position mémorisée (`localStorage`). Aucun mode IA/MCP ni Export
  séparé : le MCP Quantum unique couvre tout, l'**export est dans
  chaque mode** (WebM de l'aperçu, PNG pour Photo, WAV pour Sound,
  JSON projet, SRT/VTT pour CapCut/Montage).
- **Montage central** : chaque mode ajoute son résultat comme clip
  éditable (titre, texte, début, durée, dupliquer, couper, supprimer)
  sur les pistes V2/V1/A1 ; aperçu canvas, lecture, scrub, formats
  16:9 / 9:16 / 1:1, import média local (vidéo/image/audio).
- **Templates utilisables** : clic → ouverture dans le bon mode →
  modification des paramètres → ajout au Montage → export. Le
  catalogue Modèles existant reste la référence déclarative.
- **Projet sur cet appareil** : `localStorage`
  (`yourcut-unified-project`, validé au chargement) ; aucun envoi,
  aucun token dans l'éditeur. Commandes locales `yourcut.*`
  (`window.YourCutMCP`) : mêmes noms que le MCP Quantum unique,
  exécutées ici dans la page ; le branchement serveur/registre est
  un autre lot.
- **Lot 3 CapCut/Motion (2026-12-27)** : CapCut — cues sous-titres
  éditables (début/fin/texte, génération depuis l'accroche), export
  **SRT/VTT** depuis CapCut et depuis le clip Montage, filtres
  **chaud/froid** réellement rendus, **chroma key** fond vert
  détouré pixel par pixel, **masque** cercle/rectangle/arrondi,
  **sticker animé** ; Motion — **vrais keyframes**
  position/échelle/opacité/rotation avec **courbe par segment**,
  scrub timeline avec marqueurs. Un clip CapCut/Motion du Montage se
  rouvre dans son mode, se modifie, puis s'applique au clip.
  Templates ajoutés : `short-chroma`, `motion-trajectoire`.
- **Provenance honnête** : YourCut CapCut est une **réimplémentation
  propre clean-room** inspirée de **CapCraft**
  (bearcraft-studios/capcraft-android, réimplémentation open source
  de CapCut Android, AGPL-3.0-or-later, qui crédite lui-même
  jub0t/Concat) — **aucun code AGPL lu ni copié**, seuls les
  comportements publics sont repris. YourCut Motion reprend des
  **concepts d'AbsentMotion** (Apache-2.0), aucun code copié.
- Limites honnêtes : l'export vidéo est la capture WebM de l'aperçu
  canvas (pas un rendu FFmpeg des médias importés) ; les modes
  spécialisés sont des écrans web fonctionnels, pas encore les apps
  desktop Craft unifiées ; le projet n'est pas synchronisé au compte
  Quantum.

## Connexion Quantum (vue Quantum)

**Accueil premier lancement** (carte en tête de la vue `#connexion`,
affichée à l'ouverture tant qu'aucun choix n'est mémorisé, sans lien
profond) : **Créer un compte Quantum** / **Se connecter** (même page
d'auth Quantum unique ouverte dans le navigateur, OAuth PKCE,
`login_hint` = e-mail validé, `screen_hint=signup` pour la
création) / **Continuer sans compte en local** (choix mémorisé en
`localStorage`, affichage seul). **Aucun e-mail n'est codé en dur** :
le champ est **vide par défaut** et n'est pré-rempli que depuis la
configuration locale de cet appareil (`yourcut-login-hint` en
`localStorage`, enregistré/effacé selon le champ au départ OAuth).
Cet indice est modifiable/effaçable et n'est **pas un privilège** :
aucun droit local n'en découle, et un rôle administrateur n'est
affiché que s'il est confirmé par la réponse **`whoami`** du
serveur Quantum (`authenticated === true` + `role` exact ; jamais
la réponse `/token`, l'e-mail ou un réglage local — whoami en
échec/absent = aucun rôle, fail-closed).
L'état (connecté à l'écosystème / sans compte local / non connecté)
est affiché sur la carte et dans le badge de la vue.

Écran de connexion au compte Quantum unique via le MCP Quantum unique
(audit : [`docs/connexion-quantum.md`](../../docs/connexion-quantum.md)) :

- Services affichés : **Quantum Chat, Wiki-AI, Quantum Search, Hub skills,
  Releases, YourCut** — le scope `quantum:yourcut:*` est live côté MCP
  unique depuis l'activation du 2026-12-22 (carte YourCut active).
- **OAuth 2.1 + PKCE S256** vers la page d'auth Quantum unique
  (`quantum-mcp-nlox.vercel.app`, base codée en dur), `state` 256 bits,
  `iss` vérifié au retour, aucun mot de passe ni code à coller dans l'app.
- **Scopes lecture par défaut** (`quantum:<service>:read` × 6, YourCut inclus) ; l'écriture
  est un opt-in explicite par service ; jamais `quantum:full`. Un scope
  accordé ne vaut jamais approbation d'écriture.
- **Callback purgé** : dès le retour lu, `code`/`state` sont retirés de
  l'URL (`history.replaceState`) avant l'échange du code.
- **Tokens en mémoire seule** : jamais `localStorage`/`sessionStorage`
  (seuls `state` + `code_verifier` transitent par `sessionStorage`, TTL
  5 min, purgés au retour) ; recharger la page déconnecte. Échange et
  révocation en POST form-encoded, redirections refusées, `no-store`.
- **Révocation** : bouton « Révoquer cette session » → `POST /revoke`
  (refresh puis access, `token_type_hint` RFC 7009) + effacement
  mémoire immédiat, même hors-ligne (la non-confirmation serveur est
  alors dite honnêtement). Expiration et reconnexion révoquent aussi
  au mieux (keepalive) : aucun refresh token orphelin en silence.
- **Durcissement (audit 2026-12-22)** : issuer épinglé exact dans
  `isOAuthConfigured` (une config repointée n'active rien), authorize
  revalidée (redirect https/loopback sans fragment, state/challenge
  43–128), callback à paramètres dupliqués ou code+erreur refusé,
  pending OAuth d'âge 0–5 min seulement (futur forgé refusé), scopes
  demandés revalidés dans `validateTokenResponse`, réponses
  `/token` et `/whoami` bornées à 64 Kio.
- **Appairage appareil (tâche 12d)** : boutons **Appairer / Pause /
  Révoquer cet appareil** branchés sur le contrat relais préparé
  (miroir de `yourcut/mcp/relay_service.py`, contrat
  `docs/plan-concret/tache-12c-revocation.md` §3.2/§4 : mêmes
  endpoints `/yourcut/pair/claim`, `/yourcut/device/poll`,
  `/yourcut/device/result` et `/yourcut/device/revoke`, mêmes
  codes d'erreur assainis, `already_paired` avant réseau, révocation
  jamais affirmée sans réponse serveur, pause locale ≠ révocation,
  état `revocation: not_checked`). `RELAY_CONTRACT.wired` vaut
  `true` depuis l'activation (endpoints serveur live) : le code saisi
  est envoyé une fois au serveur, effacé du champ dès la tentative,
  jamais conservé ; Pause et Révoquer restent désactivés tant
  qu'aucun appareil n'est appairé dans la page. Le jeton d'appareil
  ne vit qu'en mémoire (jamais affiché/journalisé/stocké).
- **Heartbeat web (2026-12-23)** : après appairage, poll toutes les
  5 s (backoff 60 s max, reprise immédiate sur `visibilitychange`
  visible / `online` / focus, WakeLock écran quand visible) :
  l'appareil apparaît **en ligne** côté MCP (dernier poll < 90 s)
  avec les seules capacités web réelles annoncées
  (`project_list`, `project_get`, `timeline_get`, `template_list`,
  projets démo étiquetés `yourcut-web-demo`). Limite honnête : un
  navigateur écran verrouillé peut être suspendu → hors ligne après
  ~90 s ; le toujours-en-ligne fiable est le relais
  `yourcut-relay` sur machine allumée
  (`docs/connexion/relais-toujours-actif.md`).
- **Activation client (2026-12-22, feu vert Nlox)** :
  `QUANTUM_OAUTH.clientId = "yourcut-web"` épinglé (allowlist
  issuer+clientId exacts, scopes `QUANTUM_SCOPE_RE` = 6 services
  read/write, défaut lecture ×6 dont `quantum:yourcut:read`, write
  opt-in, jamais `quantum:full`). Client pré-enregistré côté Quantum
  (DCR libre refusé pour l'app officielle — audit P1-3), redirects
  HTTPS exactes `yourcut-web.vercel.app` /
  `yourcut-web-nlox.vercel.app` (manifeste
  `yourcut/connexion/clients_officiels.py`).

Based on **YourCut AI by Quantum, created by Nlox**.

## Lancer

Un serveur HTTP local suffit (le `file://` bloque la lecture du JSON et le
service worker) :

```sh
cd yourcut/web
python3 -m http.server 8000
# puis ouvrir http://localhost:8000
```

Sur `localhost` ou en HTTPS, la PWA est installable (manifest +
service worker) et fonctionne hors-ligne après la première visite :
tous les fichiers du dossier sont mis en cache. Origines tierces
contactées, **uniquement sur action explicite de l'utilisateur**
(jamais au chargement, jamais mises en cache par le service worker) :

- `quantum-mcp-nlox.vercel.app` : auth Quantum (OAuth PKCE) et relais
  appareil, lors d'une connexion / d'un appairage explicite ;
- `api.openverse.org` : recherche Ressources et Sons (Freesound CC0
  via Openverse), au clic sur Rechercher ;
- `commons.wikimedia.org` : recherche Ressources, au clic.

Les aperçus et le téléchargement d'un asset **choisi** dans ces
résultats peuvent en outre charger le fichier depuis son hôte
d'origine (https uniquement, ex. Wikimedia/Flickr) : c'est pourquoi la
CSP de `vercel.json` autorise `https:` pour `img-src`/`media-src`/
`connect-src`, tout en gardant `script-src 'self'` (aucun script
tiers ni inline), `object-src 'none'` et `frame-ancestors 'none'`,
plus `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`
et `Permissions-Policy` (caméra/micro/géolocalisation/paiement coupés,
`screen-wake-lock` pour cette origine seule — le scan QR, pas encore
branché, exigera de rouvrir `camera` le jour où il marchera). Ces
en-têtes ne sont actifs qu'après déploiement Vercel du `vercel.json`
à jour : vérifier par `curl -I https://yourcut-web.vercel.app/`.

Le badge de la topbar reflète l'état réel (`resolveStateBadge`) :
éditeur local, local sans compte, connecté à Quantum, ou appareil
appairé (en ligne / en pause / heartbeat en cours) — jamais figé
quand la page est connectée ou appairée.

## Responsive — classes de fenêtre Material 3

| Classe | Largeur | Navigation | Grille projets |
|---|---|---|---|
| Compact (téléphone) | < 600 px | Barre du bas, 8 destinations libellées | 1 colonne |
| Medium (tablette portrait, pliable) | 600–839 px | Rail latéral | 2 colonnes |
| Expanded (tablette paysage, bureau) | ≥ 840 px | Drawer permanent avec sections | 3 colonnes, timeline côte à côte |

C'est le **même DOM** dans les trois cas : seul le CSS change
(`styles.css`, requêtes `@media (min-width: 600px)` et `840px`).

## Style et accessibilité

- Style Quantum **bleu royal translucide** (`#1d4ed8` clair / `#3b82f6`
  sombre, surfaces verre `backdrop-filter`, orbes d'arrière-plan),
  aligné sur `yourcut/theme/quantum.royal.json`.
- Thèmes clair et sombre (système par défaut, bascule mémorisée localement).
- Cibles tactiles ≥ 48 px, libellés de navigation toujours visibles,
  lien d'évitement, focus visible, zones sûres (`safe-area-inset`),
  `prefers-reduced-motion` respecté, information jamais portée par la
  couleur seule (les états ont aussi un libellé texte).

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | Coquille : top bar, navigation adaptative, neuf vues (Éditeur 7 modes, projets démo, timeline démo, Modèles, Ajouts, Ressources, Effets sonores, Connexion Quantum, À propos) |
| `core.js` | Noyau éditeur unifié : 7 modes, projet central Montage, templates utilisables, commandes `yourcut.*` locales |
| `editor.js` | Écrans de la vue Éditeur : aperçu canvas, panneau par mode, timeline centrale, bouton rond déplaçable, exports par mode |
| `styles.css` | Tokens royal, verre, responsive 600/840 px |
| `app.js` | Vues démo/catalogues, rendu `textContent` (aucun `innerHTML` de données), routage des vues, thème, installation PWA, OAuth PKCE Quantum (tokens mémoire seule) |
| `demo-projects.json` | Projets et modèles d'exemple (lecture seule) |
| `resources-catalogue.json` | Catalogue sources clips/musique/SFX (licence + statut par source) |
| `sfx-catalogue.json` | Catalogue Effets sonores : sources auditées seulement (Freesound CC0 via Openverse connectable en direct ; verdicts 2026-12-22 : SoundKit CC0 sélection à embarquer avec preuve par fichier, aucun fichier embarqué, Wyzowl/Kenney/plinkfx/Meta Oculus packs optionnels, Mirli moteur externe NC bloqués, OpenShot GPL séparé, Lots of Sounds/API Soundza BYOK, arnofaure/MaterialFoundry/fiehrfly/muses refusés, topics découverte, Pixabay pause) — miroir exact de `yourcut.stock.sfx`, parité testée |
| `manifest.webmanifest` | Manifest PWA (standalone, icônes SVG + PNG 192/512 any et maskable) |
| `service-worker.js` | Cache statique hors-ligne, origines tierces ignorées |
| `icons/` | Icônes Y Nova Cut (master `assets/logo/`, blanc sur noir) : SVG + PNG 192/512 (any/maskable, signe réduit à 79 % en maskable), `apple-touch-icon.png` 180 px, générateur `generate_icons.py` (produit aussi `assets/logo/yourcut.ico`, 9 tailles) |
| `tests/` | Validation HTML/CSS/JSON/JS (voir ci-dessous) |

Les PNG 192/512 px (any + maskable) sont ceux qu'exigent Chrome/Android
pour proposer l'installation ; l'`apple-touch-icon` PNG 180 px couvre iOS,
qui ignore le SVG. Ils sont redessinés depuis la géométrie du master Y Nova Cut
(`assets/logo/yourcut-logo-noir-blanc.svg`) par `icons/generate_icons.py`
(Pillow, aucun asset tiers) : relancer ce script si le master change.

## Tests

Bibliothèque standard uniquement, aucun réseau :

```sh
python3 yourcut/web/tests/test_web.py          # HTML, CSS, JSON, manifest, SW, connexion Quantum, éditeur
node --test yourcut/web/tests/*.mjs            # app.js, service worker, noyau éditeur core.js (Node ≥ 18)
```

Après toute modification d'un fichier mis en cache, incrémenter
`CACHE_NAME` dans `service-worker.js` pour que les clients hors-ligne
récupèrent la nouvelle version.
